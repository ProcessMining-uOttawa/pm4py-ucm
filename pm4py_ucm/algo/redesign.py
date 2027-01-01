"""Does a changed model still allow the routes its owner requires, and none of
those they forbid?

A :class:`RouteRule` is what someone who answers for the process decided about
one route. :func:`check_redesign` looks for that route in the present model and
in the changed one, by searching everything the paths of the map allow:
choices, parallel branches, loops and stubs. The search is complete, so a route
that is not found is *impossible* in the model, unless a limit was reached or
the map has an element that the search does not know, which gives *unknown*.

**Conditions are not evaluated.** A route that is possible here may still be
closed by the conditions of the choices it takes. They are returned with it,
to be read. A route that is impossible here is so whatever the conditions say.

The check is about the order and the choice of activities. Who does what is
the matter of :mod:`pm4py_ucm.algo.authorisation`, and time that of
:mod:`pm4py_ucm.algo.estimate`.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import (
    Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple)

from ..objects.ucm.obj import UCM
from .scenario_evidence import LOOP_ENTRY_GUARD, is_loop_control

REQUIRED, PERMITTED, FORBIDDEN = "required", "permitted", "forbidden"
STATUSES = (REQUIRED, PERMITTED, FORBIDDEN)

POSSIBLE, IMPOSSIBLE, UNKNOWN = "possible", "impossible", "unknown"
#: What becomes of a rule. *Permitted* routes are looked at, never judged.
PASSES, FAILS, INCONCLUSIVE, NOT_JUDGED = (
    "passes", "fails", "inconclusive", "not_judged")

#: Situations looked at for one route before giving up.
MAX_STATES = 200_000
#: Stubs inside stubs, before giving up on that path.
MAX_DEPTH = 25


@dataclass(frozen=True)
class RouteRule:
    """What the owner of the process decided about a route."""

    name: str
    status: str
    #: In their order. Steps in parallel can be given in any order that the
    #: model allows.
    activities: Tuple[str, ...]
    #: Whether other activities may come before, between and after them.
    #: Without, this is the whole route of a case.
    others: bool = False
    #: Activities that have not been performed when the last of
    #: ``activities`` is: *Pay* with ``("Approve",)`` is paying before any
    #: approval.
    without_before: Tuple[str, ...] = ()
    reason: str = ""
    #: The role of who decided. Empty: a proposal, not a decision.
    decided_by: str = ""
    date: str = ""

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        if not self.activities:
            raise ValueError("A route needs at least one activity.")
        if self.without_before and not self.others:
            raise ValueError("without_before needs others: a whole route "
                             "says already what is not in it.")
        both = [a for a in self.activities[:-1] if a in self.without_before]
        if both:
            raise ValueError(
                f"{both[0]!r} is in the route before its last activity and "
                f"in without_before: no case can do both.")

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "RouteRule":
        return cls(
            str(d["name"]), str(d["status"]),
            tuple(map(str, d["activities"])), bool(d.get("others", False)),
            tuple(map(str, d.get("without_before") or ())),
            str(d.get("reason") or ""), str(d.get("decided_by") or "").strip(),
            str(d.get("date") or ""))

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "status": self.status,
                "activities": list(self.activities), "others": self.others,
                "without_before": list(self.without_before),
                "reason": self.reason, "decided_by": self.decided_by,
                "date": self.date}


@dataclass(frozen=True)
class RouteFound:
    """What one model says of a route."""

    answer: str
    #: A shortest run that shows it: its activities, and the conditions of the
    #: choices it takes.
    run: List[str] = field(default_factory=list)
    conditions: List[str] = field(default_factory=list)
    #: Why the answer is unknown, or what it rests on.
    why: str = ""


@dataclass(frozen=True)
class RouteRuleResult:
    rule: RouteRule
    verdict: str
    #: ``None`` when no present model was given.
    present: Optional[RouteFound]
    changed: RouteFound


@dataclass(frozen=True)
class RedesignCheck:
    results: List[RouteRuleResult]
    #: Activities of one model only.
    removed: List[str]
    added: List[str]
    #: Scenarios stored in the changed model that no longer run to their end:
    #: ``(scenario, problem)``.
    broken_scenarios: List[Tuple[str, str]]
    scenarios_run: int


@dataclass(frozen=True)
class _Move:
    takes: Tuple[Any, ...]
    gives: Tuple[Any, ...]
    label: Optional[str] = None
    condition: str = ""
    #: Why a run that makes this move may not be one of the model.
    doubt: str = ""


class _Net:
    """The paths of a map as moves of tokens. A place is a connection, or a
    start point about to begin, within the stubs entered to get there."""

    def __init__(self, ucm: UCM) -> None:
        self.ucm = ucm
        self.moves: Dict[Any, List[_Move]] = {}
        self._made: set = set()
        #: What makes "not found" less than "impossible".
        self.doubts: Dict[str, None] = {}
        plugins = {id(b.plugin) for m in ucm.maps for n in m.nodes
                   if isinstance(n, UCM.Stub) for b in n.bindings}
        # A case begins in the first map that is in no stub. Another such map
        # may be a leftover, or a second way to begin: what is only there is
        # neither possible for sure nor impossible.
        roots = [m for m in ucm.maps if id(m) not in plugins
                 and any(isinstance(n, UCM.StartPoint) for n in m.nodes)]
        self.starts = [((), n) for m in roots[:1] for n in m.nodes
                       if isinstance(n, UCM.StartPoint)]
        linked = [_content(m) for m in ucm.maps if id(m) in plugins]
        for m in roots[1:]:
            # A copy of a map in use, which the decomposition can leave.
            if _content(m) and _content(m) not in linked:
                self.doubt(f"no stub leads to the map {m.name!r}, which was "
                           f"not searched")
        if len(self.starts) > 1:
            self.doubt("the model has several start points: whether they "
                       "begin together is not known")
        for start in self.starts:
            self._reach(start)

    def doubt(self, text: str) -> None:
        self.doubts[text] = None

    def _reach(self, place: Any) -> None:
        """Make the moves of the node that ``place`` leads to."""
        todo = [place]
        while todo:
            ctx, at = todo.pop()
            if (ctx, id(at)) in self._made:
                continue
            self._made.add((ctx, id(at)))
            for move in self._of(ctx, at):
                made = _Move(tuple(map(self.key, move.takes)),
                             tuple(map(self.key, move.gives)), move.label,
                             move.condition, move.doubt)
                # Under one of its places: the others are checked then.
                self.moves.setdefault(made.takes[0], []).append(made)
                todo += move.gives

    @staticmethod
    def key(place: Any) -> Any:
        ctx, at = place
        return (tuple(id(s) for s in ctx), id(at))

    def _of(self, ctx: Tuple[Any, ...], at: Any) -> List[_Move]:
        node = at if isinstance(at, UCM.StartPoint) else at.target
        here = ((ctx, at),)
        out = [(ctx, c) for c in node.succ_connections]
        if isinstance(node, UCM.EndPoint):
            back: List[Any] = []
            if ctx:
                for b in ctx[-1].bindings:
                    back += [(ctx[:-1], o.stub_exit) for o in b.out_bindings
                             if o.end_point is node and o.stub_exit is not None]
                if not back:
                    # The case stays there: it does not end, so no route
                    # that has to run to its end is shown through here.
                    self.doubt(f"an end of the map in {_named(ctx[-1])} leads "
                               f"nowhere")
                    return []
            return [_Move(here, (b,)) for b in dict.fromkeys(back)] or \
                [_Move(here, ())]
        if isinstance(node, UCM.Stub):
            return self._stub(ctx, node, at)
        if isinstance(node, UCM.AndJoin):
            # Made from any of its arcs; it takes them all.
            return [_Move(tuple((ctx, c) for c in node.pred_connections),
                          tuple(out))] if at is node.pred_connections[0] \
                else []
        if isinstance(node, (UCM.OrFork, UCM.Timer)):
            guard = node.name == LOOP_ENTRY_GUARD and is_loop_control(node)
            return [_Move(here, ((x, c),), condition=_condition(c))
                    for x, c in out if not (
                        guard and c.condition is not None
                        and c.condition.label == "bypass")]
        if isinstance(node, (UCM.Connect, UCM.FailurePoint, UCM.Anything)) \
                or not out:
            self.doubt(f"{type(node).__name__} {node.effective_name!r} is "
                       f"not understood" if out else
                       f"the path stops at {node.effective_name!r}, which is "
                       f"not an end point")
            return []
        label = None
        if isinstance(node, UCM.RespRef) and not is_loop_control(node):
            label = _label(node)
        return [_Move(here, tuple(out), label)]

    def _stub(self, ctx: Tuple[Any, ...], stub: Any, at: Any) -> List[_Move]:
        if len(ctx) >= MAX_DEPTH:
            self.doubt("stubs within stubs go too deep")
            return []
        # A dynamic stub runs every plug-in map whose condition holds, and
        # conditions are not evaluated: a run through one of them alone may
        # not be a run of the model.
        alone = ""
        if len(stub.bindings) > 1:
            alone = (f"{_named(stub)} has several plug-in maps, which may "
                     f"run together: only one at a time was tried")
            self.doubt(alone)
        out = []
        for b in stub.bindings:
            entries = [i for i in b.in_bindings if i.start_point is not None]
            exact = [i for i in entries if i.stub_entry is at]
            for i in exact or (entries if len(stub.pred_connections) == 1
                               else []):
                out.append(_Move(
                    ((ctx, at),), ((ctx + (stub,), i.start_point),),
                    condition=getattr(b.precondition, "expression", "") or "",
                    doubt=alone))
        if not out:
            self.doubt(f"{_named(stub)} leads to no map")
        return out


def _content(ucm_map: Any) -> List[str]:
    """What a map does, without its order."""
    return sorted(_named(n) if isinstance(n, UCM.Stub) else _label(n)
                  for n in ucm_map.nodes
                  if isinstance(n, (UCM.RespRef, UCM.Stub)))


def _named(stub: Any) -> str:
    return f"the stub {stub.effective_name!r}"


def _label(node: Any) -> str:
    return str(node.resp_def.name if node.resp_def is not None else node.name)


def _condition(connection: Any) -> str:
    c = connection.condition
    text = (c.expression or c.label or "") if c is not None else ""
    return "" if text.strip().lower() in ("", "true") else text


def activities_of(ucm: UCM) -> List[str]:
    """The activities of a model, without the controls of its loops."""
    return sorted({_label(n) for m in ucm.maps for n in m.nodes
                   if isinstance(n, UCM.RespRef) and not is_loop_control(n)})


def _step(rule: RouteRule, at: int, label: str) -> Optional[int]:
    """How far in the route after ``label``; ``None`` when it breaks it."""
    if at == len(rule.activities):
        return at if rule.others else None
    if label == rule.activities[at]:
        return at + 1
    # The earliest match leaves the least before the last activity: if any
    # run has the route, this one does.
    return at if rule.others and label not in rule.without_before else None


def find_route(ucm: UCM, rule: RouteRule, *, max_states: int = MAX_STATES,
               stop: Optional[Callable[[], None]] = None,
               _net: Optional[_Net] = None) -> RouteFound:
    """Look for a run of ``ucm`` that takes the route of ``rule``, from start
    to end; for a forbidden part of a route, up to that part. ``stop`` is
    called now and then, and may raise to give up.

    The answer is ``possible``, with a shortest run that shows it and the
    conditions of the choices it takes (which are not evaluated);
    ``impossible``; or ``unknown``, with why. A run that enters one plug-in
    map of a stub that has several is not enough for ``possible``: the model
    may run them together, which is not searched, so the answer is
    ``unknown`` and ``run`` is what was found.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    net = _net or _Net(ucm)
    if not net.starts:
        return RouteFound(UNKNOWN, why="the model has no start point")
    unsure = any(m.doubt for ms in net.moves.values() for m in ms)
    goal, came, cut = _search(net, rule, max_states, stop, sure=unsure)
    if goal is None and unsure and not cut:
        goal, came, cut = _search(net, rule, max_states, stop, sure=False)
    else:
        unsure = False
    if goal is None:
        if cut:
            return RouteFound(UNKNOWN, why=f"the search stopped after "
                                      f"{max_states:,} situations")
        doubts = "; ".join(net.doubts)
        return RouteFound(UNKNOWN if doubts else IMPOSSIBLE, why=doubts)
    run: List[str] = []
    conditions: List[str] = []
    doubts_met: Dict[str, None] = {}
    here: Any = goal
    while here is not None:
        here, by = came[here]
        if by is not None and by.label is not None:
            run.append(by.label)
        if by is not None and by.condition:
            conditions.append(by.condition)
        if by is not None and by.doubt:
            doubts_met[by.doubt] = None
    return RouteFound(UNKNOWN if unsure else POSSIBLE, run[::-1],
                      list(dict.fromkeys(conditions[::-1])),
                      "; ".join(doubts_met))


def _search(net: _Net, rule: RouteRule, max_states: int,
            stop: Optional[Callable[[], None]], sure: bool) -> Tuple[
                Any, Dict[Any, Tuple[Any, Optional[_Move]]], bool]:
    """The first situation in which the route is taken, how each one was
    reached, and whether the search was cut short. ``sure`` leaves out the
    moves that may not be runs of the model."""
    starts = tuple(sorted(_Net.key(s) for s in net.starts))
    waiting = frozenset(starts) if len(starts) > 1 else frozenset()
    first = (starts, 0)
    came: Dict[Any, Tuple[Any, Optional[_Move]]] = {first: (None, None)}
    todo = deque([first])
    goal = None
    while todo and goal is None:
        state = todo.popleft()
        marking, at = state
        if stop is not None and len(came) % 500 == 0:
            stop()
        for move in _enabled(net, marking):
            if sure and move.doubt:
                continue
            then = at
            if move.label is not None:
                got = _step(rule, at, move.label)
                if got is None:
                    continue
                then = got
            left = list(marking)
            for p in move.takes:
                left.remove(p)
            new = (tuple(sorted(left + list(move.gives))), then)
            if new in came:
                continue
            came[new] = (state, move)
            # What is forbidden has happened, whether the case ends or not.
            if then == len(rule.activities) and (
                    rule.status == FORBIDDEN and rule.others
                    or not set(new[0]) - waiting):
                goal = new
                break
            todo.append(new)
        if len(came) > max_states:
            break
    return goal, came, goal is None and bool(todo)


def _enabled(net: _Net, marking: Tuple[Any, ...]) -> List[_Move]:
    out: Dict[int, _Move] = {}
    have: FrozenSet[Any] = frozenset(marking)
    for place in have:
        for move in net.moves.get(place, ()):
            if have.issuperset(move.takes):
                out.setdefault(id(move), move)
    return list(out.values())


def _verdict(rule: RouteRule, found: RouteFound) -> str:
    if rule.status == PERMITTED:
        return NOT_JUDGED
    if found.answer == UNKNOWN:
        return INCONCLUSIVE
    return PASSES if (found.answer == POSSIBLE) == (
        rule.status == REQUIRED) else FAILS


def check_redesign(changed: UCM, rules: Sequence[RouteRule], *,
                   present: Optional[UCM] = None,
                   renamed: Optional[Mapping[str, str]] = None,
                   max_states: int = MAX_STATES,
                   stop: Optional[Callable[[], None]] = None,
                   ) -> RedesignCheck:
    """Check ``changed`` against ``rules``, and say what ``present`` (the model
    as it is) answers to the same.

    Activities are matched by their name. ``renamed`` gives the new name of
    those that have another one in ``changed``. A route with an activity that
    the changed model does not have is *inconclusive*, since a new name and a
    step removed look the same, except where it is one of
    ``without_before``: a removed control is what such a rule is for.

    A required route that is possible *passes*, a forbidden one that is
    possible *fails*, and conversely; *inconclusive* when the search could
    not tell; a permitted route is *not judged*. ``broken_scenarios`` are the
    scenarios stored in ``changed`` that no longer run to their end.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    from . import scenario_traversal as _runs
    renamed = dict(renamed or {})
    nets = {id(m): _Net(m) for m in (changed, present) if m is not None}
    have = {id(m): set(activities_of(m)) for m in (changed, present)
            if m is not None}
    missing = [n for n in renamed.values() if n not in have[id(changed)]]
    if missing:
        raise ValueError(f"The changed model has no activity {missing[0]!r}.")

    def look(model: UCM, rule: RouteRule) -> RouteFound:
        lacks = [a for a in dict.fromkeys(rule.activities)
                 if a not in have[id(model)]]
        if lacks:
            return RouteFound(UNKNOWN, why="not in this model, by that name: "
                                      + ", ".join(lacks))
        found = find_route(model, rule, max_states=max_states, stop=stop,
                           _net=nets[id(model)])
        gone = [a for a in rule.without_before if a not in have[id(model)]]
        if gone and found.answer == POSSIBLE:
            return RouteFound(found.answer, found.run, found.conditions,
                         "this model does not have " + ", ".join(gone))
        return found
    results = []
    for rule in rules:
        def new(names: Sequence[str]) -> Tuple[str, ...]:
            return tuple(renamed.get(a, a) for a in names)
        there = RouteRule(rule.name, rule.status, new(rule.activities),
                          rule.others, new(rule.without_before), rule.reason,
                          rule.decided_by, rule.date)
        found = look(changed, there)
        results.append(RouteRuleResult(
            rule, _verdict(rule, found),
            look(present, rule) if present is not None else None, found))
    broken, ran = [], 0
    try:
        for r in _runs.traverse_all(changed):
            ran += 1
            if r.problems:
                p = r.problems[0]
                broken.append((r.scenario, f"{p.kind} at {p.node_type} "
                                           f"{p.node_name}".strip()))
    except _runs.NoScenariosError:
        pass
    old = {renamed.get(a, a) for a in have[id(present)]} \
        if present is not None else have[id(changed)]
    return RedesignCheck(results, sorted(old - have[id(changed)]),
                         sorted(have[id(changed)] - old), broken, ran)
