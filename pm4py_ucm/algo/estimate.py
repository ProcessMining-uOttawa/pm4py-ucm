"""What a stated change would do to the cases observed: arithmetic on their
own times, not a simulation (``docs/mcp_server.md`` §5).

:func:`estimate_change` moves each case's steps earlier, as far as what each
step waits for allows, and counts the cases that would then finish on time,
gain less, or gain nothing. Everything else stays as observed: a step keeps
the delay it had after the last thing it waited for, no queue forms or empties
elsewhere, and quality is not looked at.

**What a step waits for is stated, not guessed** (:class:`Dependencies`). One
step following another in the log does not show that it needed it. Where a
step after the change has no confirmed dependency, has no start time, or began
before what it is said to need, the case is scheduled twice, as early and as
late as what is missing allows, and both gains are returned. Whatever is
confirmed later falls between them. :func:`propose_dependencies` reads
candidates from a process tree, for someone who knows the process to confirm.

**A case whose first event has no start time began at an unknown time.** What
it gains at the end may still be known, but not whether it was late: its
duration is at least the recorded one, and nothing is counted as surely on
time. Say that cases begin when their first event is recorded
(``starts_when_recorded``) if that is how the target is meant. In a log
without any start time, it is taken so.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import (
    Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple, Union)

from ..util.frames import CalendarLike, LogLike

#: Seconds below which two instants are the same.
_EPS = 1e-6

# What becomes of a case. With a target, the first is the one to look for.
BECOMES_ON_TIME = "becomes_on_time"
STILL_LATE = "gains_still_late"
WAS_ON_TIME = "gains_was_on_time"
#: Gains, when there is no target to compare with.
GAINS = "gains"
NO_GAIN = "no_gain"
#: Only known to lie between two values: what a step waits for is not known.
BOUNDED = "bounded"
UNFINISHED = "unfinished"
UNREADABLE = "unreadable"
#: The change removes the step that says the case is finished.
ENDPOINT_REMOVED = "endpoint_removed"
#: Steps at one instant are each said to need another of them, and which came
#: first would change the answer.
CIRCULAR = "circular"
OUTCOMES = (BECOMES_ON_TIME, STILL_LATE, WAS_ON_TIME, GAINS, NO_GAIN, BOUNDED,
            UNFINISHED, UNREADABLE, ENDPOINT_REMOVED, CIRCULAR)
#: Nothing is known of these, so no total includes them.
NOT_EVALUATED = (UNFINISHED, UNREADABLE, ENDPOINT_REMOVED, CIRCULAR)

#: What holds a step that waits for a time and not for another step.
RELEASE = "(not before its time)"


@dataclass(frozen=True)
class CapWait:
    """What the wait observed between ``source`` and ``target``, right after
    it, has beyond ``seconds`` is cut. It is a cut of the wait observed, not a
    promise about the new one: when ``source`` ends earlier and something else
    holds ``target``, the new wait can be longer (``Estimate.over_cap``)."""

    source: str
    target: str
    seconds: float


@dataclass(frozen=True)
class Faster:
    """``activity`` takes ``seconds`` less (never less than nothing), or a
    ``share`` of its time less (0 to 1)."""

    activity: str
    seconds: float = 0.0
    share: float = 0.0


@dataclass(frozen=True)
class AtMostTimes:
    """Each of ``activities`` is performed at most ``times`` times in a case:
    0 removes it, 1 removes the repetitions. The wait before a removed step
    goes with it."""

    activities: Tuple[str, ...]
    times: int = 0


Change = Union[CapWait, Faster, AtMostTimes]


@dataclass(frozen=True)
class Needs:
    """What one activity waits for."""

    #: Activities whose last execution before it must have ended. Those a case
    #: did not perform are ignored. Empty: it waits for nothing in the
    #: process, and stays where it is. The activity itself may be among
    #: them: an execution then waits for the one before it, and the first
    #: for the others only.
    activities: Tuple[str, ...] = ()
    #: Nor before this long after the case began.
    not_before_s: Optional[float] = None


@dataclass(frozen=True)
class Dependencies:
    """What the steps of a process wait for, and who says so."""

    needs: Mapping[str, Needs] = field(default_factory=dict)
    #: The role of who confirmed them. Without it they are proposals, and
    #: nothing is estimated from them. Spaces around it are dropped, so that
    #: a role made of spaces is none.
    confirmed_by: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "confirmed_by",
                           str(self.confirmed_by or "").strip())

    @classmethod
    def from_dict(cls, d: Optional[Mapping[str, Any]]) -> "Dependencies":
        """From what a project stores: ``{"confirmed_by": …, "rows":
        [[activity, [needed, …], hours or None], …]}``."""
        if not d:
            return cls()
        needs: Dict[str, Needs] = {}
        for activity, needed, hours in d.get("rows") or ():
            if str(activity) in needs:
                raise ValueError(f"{activity!r} is given twice")
            needs[str(activity)] = Needs(
                tuple(str(n) for n in needed),
                None if hours is None else 3600.0 * float(hours))
        return cls(needs, str(d.get("confirmed_by") or "").strip())

    def to_dict(self) -> Dict[str, Any]:
        return {"confirmed_by": self.confirmed_by, "rows": [
            [a, list(n.activities),
             None if n.not_before_s is None else n.not_before_s / 3600]
            for a, n in self.needs.items()]}


@dataclass(frozen=True)
class Estimate:
    """What :func:`estimate_change` returns. Every pair is (least, most): the
    two are equal when every case could be estimated."""

    #: One row per case, by case id: ``outcome``, ``before_s``, ``saved_s``
    #: (at the steps changed), ``gain_least_s``, ``gain_most_s`` (at the
    #: end), ``step`` and ``held_by`` (what absorbs the rest), ``touched``,
    #: ``removed`` and ``unpriced`` (executions), ``cost`` (of those
    #: removed that have one), ``start_known``, and with a target
    #: ``crosses`` and ``may_cross``: becomes on time surely, or perhaps.
    cases: Any
    #: Cases by outcome, those of :data:`OUTCOMES` that occur.
    outcomes: Mapping[str, int]
    #: Cases that the change does not touch (within ``no_gain``).
    untouched: int
    evaluated: int
    saved_s: float
    gain_s: Tuple[float, float]
    median_before_s: Optional[float]
    #: With the most gained, then the least: again (least, most).
    median_after_s: Tuple[Optional[float], Optional[float]]
    #: With a target: cases surely late before, and those that become on
    #: time. A case whose start is not known may have been late too.
    late_before: Optional[int]
    becomes_on_time: Optional[Tuple[int, int]]
    #: ``(step, what it still waits for, cases)``, the most frequent first.
    held: List[Tuple[str, str, int]]
    #: Activities with no confirmed dependency, where a case has a range for
    #: that: ``(name, cases)``.
    unconfirmed: List[Tuple[str, int]]
    #: The same for those whose start the log does not give: no statement can
    #: be checked there.
    no_start: List[Tuple[str, int]]
    #: ``(step, needed, cases)`` where the step began before the other
    #: ended: the statement does not hold there.
    contradicted: List[Tuple[str, str, int]]
    #: Executions removed, and those of them without a recorded cost.
    removed: int
    unpriced: int
    #: Recorded cost of the executions removed; ``None`` when there is none to
    #: give, or when it is not known for all.
    cost_saved: Optional[float]
    #: The part of it that is recorded, when some have none.
    cost_recorded: Optional[float]
    #: Cases where the wait before a removed step, within ``saved_s``, was
    #: counted from the event before it, since what it waited for is not
    #: known.
    saved_assumed: int
    #: Whether steps have start times. Without them, a wait includes the work
    #: of the step that follows.
    interval: bool
    #: Evaluated cases whose first event has no start: they lasted at least
    #: ``before_s``. Then, of them, those not surely late.
    start_unknown: int = 0
    maybe_late: int = 0
    #: ``(activities that need each other at one instant, cases)`` where that
    #: leaves the case out.
    circular: List[Tuple[Tuple[str, ...], int]] = field(default_factory=list)
    #: Cases where a wait that was to be capped is, or may be, longer than the
    #: cap once the rest has moved.
    over_cap: int = 0


def propose_dependencies(tree: Any) -> Dict[str, Tuple[str, ...]]:
    """``{activity: what comes just before it}`` in a process tree. In
    parallel branches, neither waits for the other. Candidates only: the tree
    was mined from the order of events, which is not a reason.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    out: Dict[str, List[str]] = {}

    def walk(node: Any, before: Tuple[str, ...]) -> Tuple[str, ...]:
        kids = list(node.children or ())
        if not kids:
            if node.label is None:
                return before
            known = out.setdefault(str(node.label), [])
            known += [b for b in before if b not in known]
            return (str(node.label),)
        kind = str(getattr(node.operator, "name", node.operator)).upper()
        if kind == "SEQUENCE":
            for k in kids:
                before = walk(k, before)
            return before
        if kind == "LOOP":
            done = walk(kids[0], before)
            again = done
            for k in kids[1:]:
                again = walk(k, again)
            walk(kids[0], again)            # what the next round waits for
            return done
        return tuple(dict.fromkeys(x for k in kids for x in walk(k, before)))
    walk(tree, ())
    return {k: tuple(v) for k, v in out.items()}


@dataclass
class _Case:
    """The events of one case in the order they ended, in seconds of the
    clock."""

    acts: List[str]
    start: List[float]
    end: List[float]
    #: Whether the start is known. If not, it is taken as the end.
    timed: List[bool]
    #: ``NaN`` where the log gives none.
    cost: List[float]
    #: The same instants on the wall clock: working time puts a whole night
    #: at one instant, and what overlapped there no longer seems to.
    began_at: List[Any]
    ended_at: List[Any]

    @property
    def start_known(self) -> bool:
        """Whether the case begins, as recorded, with the start of a step: not
        with the end of one whose start is missing."""
        first = min(self.began_at)
        return all(t or b != first
                   for t, b in zip(self.timed, self.began_at))


@dataclass
class _Outcome:
    saved: float = 0.0
    least: float = 0.0
    most: float = 0.0
    touched: bool = False
    #: Set when the case cannot be evaluated: :data:`UNREADABLE` or
    #: :data:`ENDPOINT_REMOVED`.
    lost: str = ""
    held: Optional[Tuple[str, str]] = None
    #: Cost of each execution removed.
    removed: List[float] = field(default_factory=list)
    #: The wait before a removed step was counted from the event before it.
    assumed: bool = False
    unconfirmed: Set[str] = field(default_factory=set)
    no_start: Set[str] = field(default_factory=set)
    contradicted: Set[Tuple[str, str]] = field(default_factory=set)
    circular: Tuple[str, ...] = ()
    over_cap: bool = False
    #: For each event: its earliest and latest end with the changes, how long
    #: it then takes, and whether it is removed.
    early: List[float] = field(default_factory=list)
    late: List[float] = field(default_factory=list)
    takes: List[float] = field(default_factory=list)
    gone: List[bool] = field(default_factory=list)


def _in_order(c: _Case, needs: Mapping[str, Needs], interval: bool,
              ) -> Tuple[List[List[int]], Set[int]]:
    """The events by their start, so that what a step waited for comes before
    it. Those that take no time at one instant make a group, in which any could
    have waited for any other: there, what is needed comes first, whatever the
    order of the rows. Rounds of a loop at one instant start with the step that
    has what it needs from before. If none has, or several, the order cannot be
    told: these events are returned too."""
    left = sorted(range(len(c.acts)),
                  key=lambda i: (c.began_at[i], c.ended_at[i], i))
    out: List[List[int]] = []
    doubt: Set[int] = set()
    while left:
        at = (c.began_at[left[0]], c.ended_at[left[0]])
        n = 1
        while n < len(left) and at[0] == at[1] and at == (
                c.began_at[left[n]], c.ended_at[left[n]]):
            n += 1
        here, left = left[:n], left[n:]
        done = {c.acts[i] for g in out for i in g if c.ended_at[i] <= at[0]}
        out.append([])
        while here:
            names = Counter(c.acts[i] for i in here)

            def missing(i: int) -> Set[str]:
                need = needs.get(c.acts[i])
                return {x for x in (need.activities if need else ())
                        if x != c.acts[i] and names[x]}
            free = [i for i in here if not missing(i)]
            if not free:
                # A step without a start time is not checked against its
                # statement anyway.
                free = [i for i in here if interval and not c.timed[i]]
            if not free:
                free = [i for i in here if missing(i) <= done]
                if len({c.acts[i] for i in free}) != 1:
                    doubt.update(here)
                    out[-1] += here
                    break
            here.remove(free[0])
            out[-1].append(free[0])
            done.add(c.acts[free[0]])
    return out, doubt


def _waited_for(c: _Case, needs: Mapping[str, Needs], order: Sequence[int],
                interval: bool, start_known: bool) -> Tuple[List[Optional[List[int]]],
                                         List[List[str]]]:
    """For each event, the events it waited for, or ``None`` when that is not
    known; and what contradicts the statement in this case."""
    n = len(c.acts)
    place = {i: p for p, i in enumerate(order)}
    of: Dict[str, List[int]] = {}
    for i in order:
        of.setdefault(c.acts[i], []).append(i)
    known: List[Optional[List[int]]] = [None] * n
    clash: List[List[str]] = [[] for _ in range(n)]
    for i, a in enumerate(c.acts):
        need = needs.get(a)
        if need is None or interval and not c.timed[i]:
            continue
        needed: List[int] = []
        for x in need.activities:
            others = [j for j in of.get(x, ()) if j != i]
            done = [j for j in others if place[j] < place[i]
                    and c.ended_at[j] <= c.began_at[i]]
            if done:
                needed.append(max(done, key=lambda j: (c.ended_at[j],
                                                       place[j])))
            after = [j for j in others if c.ended_at[j] > c.began_at[i]]
            if any(c.began_at[j] <= c.began_at[i] for j in after):
                clash[i].append(x)                      # it was running
            elif after and not done and x != a:
                # Only later. In a loop, it serves the next round; else this
                # step did not wait for it. Its own next execution is no such
                # case: the first one has no earlier one to wait for.
                served = place[after[0]] < place[of[a][-1]]
                if not served or interval and not c.timed[after[0]]:
                    clash[i].append(x)
        if need.not_before_s is not None and start_known and \
                c.start[i] < min(c.start) + need.not_before_s - _EPS:
            clash[i].append(RELEASE)
        # What the case did not perform is ignored, and a first execution has
        # no earlier one of its own kind: if nothing else is stated, the step
        # waits for nothing, as one with no statement of activities does.
        if not clash[i] and (needed or all(
                x == a or x not in of for x in need.activities)):
            known[i] = needed
    return known, clash


def _cuts(c: _Case, changes: Sequence[Change], interval: bool,
          ) -> Optional[Tuple[List[bool], List[float], List[float]]]:
    """The events removed, and the time cut from the wait before each and from
    its work. ``None`` when a time that is needed is missing."""
    n = len(c.acts)
    removed = [False] * n
    cut_wait, cut_work = [0.0] * n, [0.0] * n
    for ch in changes:
        if isinstance(ch, AtMostTimes):
            seen: Counter = Counter()
            for i, a in enumerate(c.acts):
                if a in ch.activities:
                    seen[a] += 1
                    removed[i] = removed[i] or seen[a] > ch.times
    for ch in changes:
        if isinstance(ch, CapWait):
            for i in range(1, n):
                if (c.acts[i - 1], c.acts[i]) != (ch.source, ch.target) \
                        or removed[i] or removed[i - 1]:
                    continue
                if interval and not c.timed[i]:
                    return None
                cut_wait[i] = max(cut_wait[i], c.start[i] - c.end[i - 1]
                                  - ch.seconds)
        elif isinstance(ch, Faster):
            for i, a in enumerate(c.acts):
                if a != ch.activity or removed[i]:
                    continue
                if not c.timed[i]:
                    return None
                work = c.end[i] - c.start[i]
                left = work - cut_work[i]
                cut_work[i] += min(left, ch.seconds + ch.share * left)
    return removed, cut_wait, cut_work


def _ends_with(c: _Case, final: Set[str], among: Sequence[int]) -> bool:
    """Whether one of the last events ``among`` those of the case is final. Of
    several that end together, any will do."""
    if not among:
        return False
    last = max(c.ended_at[i] for i in among)
    return not final or any(c.acts[i] in final and c.ended_at[i] == last
                            for i in among)


def _reschedule(c: _Case, changes: Sequence[Change],
                needs: Mapping[str, Needs], interval: bool,
                final: Set[str], start_known: bool = True) -> _Outcome:
    """The case with the changes, twice: as early and as late as what is not
    known allows. A step that nothing is known of may have waited for any step
    begun before it, or for a date; the two schedules hold every such case, and
    are the same when all is known. Unless ``start_known``, so does what waits
    for a time since the case began, and a removed step that waited for nothing
    else may have begun at any time."""
    out = _Outcome()
    cuts = _cuts(c, changes, interval)
    if cuts is None:
        out.lost = UNREADABLE
        return out
    removed, cut_wait, cut_work = cuts
    n = len(c.acts)
    if not any(removed[i] or cut_wait[i] > _EPS or cut_work[i] > _EPS
               for i in range(n)):
        return out
    out.touched = True
    stay = [i for i in range(n) if not removed[i]]
    if not _ends_with(c, final, stay):
        out.lost = ENDPOINT_REMOVED
        return out
    out.removed = [c.cost[i] for i in range(n) if removed[i]]
    groups, doubt = _in_order(c, needs, interval)
    order = [i for g in groups for i in g]
    waits_for, clash = _waited_for(c, needs, order, interval, start_known)
    adrift: Set[int] = set()
    if not start_known:
        adrift = {i for i, before in enumerate(waits_for)
                  if before is not None and (
                      needs[c.acts[i]].not_before_s is not None
                      or removed[i] and not before)}
    for i in doubt | adrift:
        waits_for[i] = None

    began, last = min(c.start), max(c.end)
    early, late = list(c.end), list(c.end)

    def lowest(i: int) -> float:
        need = needs.get(c.acts[i])
        if not start_known and waits_for[i] != []:
            return -math.inf
        if need is None or need.not_before_s is None or RELEASE in clash[i]:
            return began
        return began + need.not_before_s

    def place(i: int, moved: float) -> None:
        """``moved``: the most that a step it may have waited for gains."""
        before, least = waits_for[i], lowest(i)
        left = c.end[i] - c.start[i] - cut_work[i]
        if before is not None:
            wait = c.start[i] - max([c.end[j] for j in before] + [least])
            for end in (early, late):
                now = max([end[j] for j in before] + [least])
                end[i] = now if removed[i] else (
                    now + max(0.0, wait - cut_wait[i]) + left)
        elif removed[i]:
            early[i], late[i] = least, c.start[i]
        else:
            early[i] = max(least, c.start[i] - cut_wait[i] - moved) + left
            late[i] = c.start[i] + left

    moved = 0.0
    for g in groups:
        # At one instant, a gain can pass from any to any: as many rounds.
        for _ in g:
            was = [early[i] for i in g]
            for i in g:
                place(i, max([moved] + [c.end[j] - early[j]
                                        for j in g if j != i]))
            if was == [early[i] for i in g]:
                break
        moved = max([moved] + [c.end[i] - early[i] for i in g])
    out.least = max(0.0, last - max(late[i] for i in stay))
    out.most = max(out.least, last - max(early[i] for i in stay))
    if any(late[i] - early[i] > _EPS for i in doubt):
        out.lost = CIRCULAR
        out.circular = tuple(sorted({c.acts[i] for i in doubt}))
        return out
    if math.isinf(out.most):
        out.lost = UNREADABLE       # how long a removed step took
        return out
    for i in order:
        a, before = c.acts[i], waits_for[i]
        out.saved += cut_wait[i] + cut_work[i]
        if removed[i]:
            since = (max([c.end[j] for j in before] + [lowest(i)])
                     if before is not None else c.end[i - 1] if i else began)
            out.saved += c.end[i] - min(since, c.start[i])
            out.assumed = out.assumed or before is None
        if before is None and late[i] - early[i] > _EPS:
            out.contradicted.update((a, x) for x in clash[i])
            if interval and not c.timed[i]:
                out.no_start.add(a)
            elif not clash[i] and i not in adrift:
                out.unconfirmed.add(a)
    out.early, out.late, out.gone = early, late, removed
    out.takes = [c.end[i] - c.start[i] - cut_work[i] for i in range(n)]
    out.over_cap = any(
        end[i] - out.takes[i] - end[i - 1] > ch.seconds + _EPS
        for ch in changes if isinstance(ch, CapWait) for i in range(1, n)
        if (c.acts[i - 1], c.acts[i]) == (ch.source, ch.target)
        and not removed[i] and not removed[i - 1] for end in (early, late))
    if out.most - out.least > _EPS:
        return out
    # What is not known changes nothing here: there is nothing to ask.
    out.unconfirmed, out.no_start = set(), set()
    out.held = _held(c, order, waits_for, needs, removed, cut_wait, cut_work,
                     early, late)
    if out.held is None and out.least < out.saved - _EPS:
        out.held = ("the end of the case",
                    c.acts[max(stay, key=lambda k: late[k])])
    return out


def _held(c: _Case, order: Sequence[int],
          waits_for: Sequence[Optional[List[int]]],
          needs: Mapping[str, Needs], removed: Sequence[bool],
          cut_wait: Sequence[float], cut_work: Sequence[float],
          early: Sequence[float], late: Sequence[float],
          ) -> Optional[Tuple[str, str]]:
    """The first step that gains less than what it waited for, or than its own
    wait was cut, and what holds it."""
    for i in order:
        before = waits_for[i]
        need = needs.get(c.acts[i])
        release = (None if need is None or need.not_before_s is None
                   else min(c.start) + need.not_before_s)
        if before is None or removed[i] or not before and release is None \
                or any(late[j] - early[j] > _EPS for j in before):
            continue
        begins = late[i] - (c.end[i] - c.start[i] - cut_work[i])
        gained = max([c.end[j] - late[j] for j in before] or [0.0])
        if begins > c.start[i] - cut_wait[i] - gained + _EPS:
            holds = [(late[j], c.acts[j]) for j in before]
            if release is not None:
                holds.append((release, RELEASE))
            return c.acts[i], max(holds, key=lambda x: x[0])[1]
    return None


def _cases(log_df: Any, calendar: Any, case_id_col: str,
           cost_columns: Any) -> Tuple[Dict[str, Optional[_Case]], bool]:
    """Every case by its id as text; ``None`` for one with an unreadable
    time."""
    import pandas as pd

    from ..util.timing import clock_seconds
    from .cost import event_costs
    frame = log_df.reset_index(drop=True)
    ids = frame[case_id_col]
    if ids.isna().any():
        raise ValueError("Some events have no case id.")
    if ids.nunique() != ids.astype(str).nunique():
        raise ValueError("Two different case ids are the same once written "
                         "as text.")
    end = pd.to_datetime(frame["time:timestamp"], errors="coerce", utc=True)
    interval = "start_timestamp" in frame.columns
    start = end
    timed = pd.Series(False, index=frame.index)
    if interval:
        given = pd.to_datetime(frame["start_timestamp"], errors="coerce",
                               utc=True)
        timed = given <= end
        start = given.where(timed, end)
    flat = pd.DataFrame({
        "case": ids.astype(str), "t": end, "b": start,
        "act": frame["concept:name"].astype(str),
        "s": clock_seconds(start, calendar), "e": clock_seconds(end, calendar),
        "timed": timed, "cost": event_costs(frame, list(cost_columns)),
    }).sort_values(["case", "t"], kind="stable")
    out: Dict[str, Optional[_Case]] = {}
    for case, g in flat.groupby("case", sort=False):
        out[str(case)] = None if g["e"].isna().any() else _Case(
            g["act"].tolist(), g["s"].tolist(), g["e"].tolist(),
            g["timed"].tolist(), g["cost"].tolist(), g["b"].tolist(),
            g["t"].tolist())
    return out, interval


def _number(value: Any, what: str) -> None:
    """A missing or infinite number would pass every comparison below."""
    try:
        fine = math.isfinite(value)
    except TypeError:
        fine = False
    if not fine:
        raise ValueError(f"{what} needs a number, not {value!r}.")


def _check(changes: Sequence[Change], here: Set[str], timed: bool) -> None:
    if not changes:
        raise ValueError("No change is given.")
    for ch in changes:
        if isinstance(ch, Faster):
            _number(ch.seconds, "The time that an activity takes less")
            _number(ch.share, "The share that an activity takes less")
        elif isinstance(ch, CapWait):
            _number(ch.seconds, "The cap of a wait")
        else:
            _number(ch.times, "The number of times")
        names = ((ch.source, ch.target) if isinstance(ch, CapWait) else
                 (ch.activity,) if isinstance(ch, Faster) else ch.activities)
        for name in names:
            if name not in here:
                raise ValueError(f"No activity {name!r} in the log.")
        if isinstance(ch, Faster):
            if not 0 <= ch.share <= 1 or ch.seconds < 0 or not (
                    ch.share or ch.seconds):
                raise ValueError("Faster needs a time or a share (0 to 1).")
            if not timed:
                raise ValueError(
                    "The log has no start times, so how long an activity "
                    "takes is not known. A wait can be capped: it then "
                    "includes the work of the step that follows.")
        elif isinstance(ch, CapWait) and ch.seconds < 0:
            raise ValueError("A wait cannot be capped below zero.")
        elif isinstance(ch, AtMostTimes) and ch.times < 0:
            raise ValueError("times cannot be negative.")


@dataclass
class _Ready:
    """A log read once, for several estimates."""

    cases: Dict[str, Optional[_Case]]
    interval: bool
    here: Set[str]
    timed: bool


def _ready(log_df: Any, cost_columns: Any, calendar: Any,
           case_id_col: str) -> _Ready:
    from ..util.frames import as_dataframe
    from ..util.timing import calendar_from
    log_df = as_dataframe(log_df)
    from .cost import resolve_cost_columns
    columns = (resolve_cost_columns(log_df, cost_columns) if cost_columns
               else [])
    cases, interval = _cases(log_df, calendar_from(calendar), case_id_col,
                             columns)
    known = [c for c in cases.values() if c]
    return _Ready(cases, interval, {a for c in known for a in c.acts},
                  any(any(c.timed) for c in known))


def estimate_change(log_df: LogLike, changes: Sequence[Change], *,
                    dependencies: Optional[Dependencies] = None,
                    target_s: Optional[float] = None,
                    final_activities: Sequence[str] = (),
                    starts_when_recorded: bool = False,
                    cost_columns: Any = None, calendar: CalendarLike = None,
                    case_id_col: str = "case:concept:name") -> Estimate:
    """Apply ``changes``, together, to every case of the log.

    ``target_s`` is the longest a case should last. A case is finished when it
    ends with one of ``final_activities`` (of several steps that end together
    at the last, any will do); without them, every case counts as finished. A
    case that the change leaves without such an end is not evaluated.
    ``starts_when_recorded``: a case begins when its first event is recorded,
    even if that event has no start time (see the module). With ``calendar``,
    every duration, given or returned, is in its working time.
    ``ValueError`` says what cannot be computed.

    Durations are in seconds. The totals are over the cases evaluated
    (``Estimate.evaluated``); the others are counted by outcome and are in no
    total. A cost that is not known for every execution removed is ``None``,
    never a sum of the part that is recorded.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    return _estimate(
        _ready(log_df, cost_columns, calendar, case_id_col), changes,
        dependencies.needs if dependencies and dependencies.confirmed_by
        else {}, target_s, final_activities, starts_when_recorded)


def _estimate(log: _Ready, changes: Sequence[Change],
              confirmed: Mapping[str, Needs], target_s: Optional[float],
              final_activities: Sequence[str],
              starts_when_recorded: bool = False) -> Estimate:
    import pandas as pd

    _check(changes, log.here, log.timed)
    if target_s is not None:
        _number(target_s, "The target")
    for need in confirmed.values():
        if need.not_before_s is not None:
            _number(need.not_before_s, "The time before which a step does "
                                       "not begin")
    final = set(map(str, final_activities))
    rows: List[Dict[str, Any]] = []
    held: Counter = Counter()
    unconfirmed: Counter = Counter()
    contradicted: Counter = Counter()
    no_start: Counter = Counter()
    circular: Counter = Counter()
    over_cap = 0
    prices: List[float] = []
    untouched = assumed = 0
    for case, c in log.cases.items():
        row: Dict[str, Any] = {
            "case": case, "outcome": UNREADABLE, "before_s": None,
            "saved_s": 0.0, "gain_least_s": 0.0, "gain_most_s": 0.0,
            "step": None, "held_by": None, "touched": False, "removed": 0,
            "unpriced": 0, "cost": 0.0, "start_known": True,
            "crosses": False, "may_cross": False}
        rows.append(row)
        if c is None:
            continue
        before = max(c.end) - min(c.start)
        row["before_s"] = before
        known_start = starts_when_recorded or not log.timed or c.start_known
        row["start_known"] = known_start
        if not _ends_with(c, final, range(len(c.acts))):
            row["outcome"] = UNFINISHED
            continue
        got = _reschedule(c, changes, confirmed, log.interval, final,
                          known_start)
        if got.lost:
            row["outcome"] = got.lost
            if got.circular:
                circular[got.circular] += 1
            continue
        over_cap += got.over_cap
        untouched += not got.touched
        assumed += got.assumed
        prices += got.removed
        no_start.update(got.no_start)
        unconfirmed.update(got.unconfirmed)
        contradicted.update(got.contradicted)
        prices_here = [p for p in got.removed if not math.isnan(p)]
        row.update(saved_s=got.saved, gain_least_s=got.least,
                   gain_most_s=got.most, touched=got.touched,
                   removed=len(got.removed), cost=sum(prices_here),
                   unpriced=len(got.removed) - len(prices_here))
        if got.held:
            held[got.held] += 1
            row["step"], row["held_by"] = got.held
        if target_s is not None:
            # Of an unknown start, only that the case lasted at least this.
            late = target_s + _EPS
            row["may_cross"] = got.most > _EPS and before - got.most <= late \
                and (before > late or not known_start)
            row["crosses"] = (known_start and before > late
                              and before - got.least <= late)
        if got.most - got.least > _EPS:
            row["outcome"] = BOUNDED
        elif got.least <= _EPS:
            row["outcome"] = NO_GAIN
        elif target_s is None:
            row["outcome"] = GAINS
        elif row["may_cross"] and not row["crosses"]:
            row["outcome"] = BOUNDED
        elif before <= target_s + _EPS:
            row["outcome"] = WAS_ON_TIME
        else:
            row["outcome"] = (BECOMES_ON_TIME if before - got.least
                              <= target_s + _EPS else STILL_LATE)
    table = pd.DataFrame(rows).set_index("case")
    known = table[~table["outcome"].isin(NOT_EVALUATED)]
    n = len(known)
    was = known["before_s"].astype(float)
    counts = table["outcome"].value_counts()

    def median(s: Any) -> Optional[float]:
        return float(s.median()) if n else None

    adrift = ~known["start_known"].astype(bool)
    priced = [p for p in prices if not math.isnan(p)]
    recorded = sum(priced) if priced else None
    return Estimate(
        cases=table,
        outcomes={o: int(counts[o]) for o in OUTCOMES if o in counts},
        untouched=untouched, evaluated=n,
        saved_s=float(known["saved_s"].sum()),
        gain_s=(float(known["gain_least_s"].sum()),
                float(known["gain_most_s"].sum())),
        median_before_s=median(was),
        median_after_s=(median(was - known["gain_most_s"]),
                        median(was - known["gain_least_s"])),
        late_before=(None if target_s is None
                     else int((was > target_s + _EPS).sum())),
        becomes_on_time=(None if target_s is None else (
            int(known["crosses"].sum()), int(known["may_cross"].sum()))),
        start_unknown=int(adrift.sum()),
        maybe_late=(0 if target_s is None
                    else int((adrift & (was <= target_s + _EPS)).sum())),
        circular=circular.most_common(), over_cap=over_cap,
        held=[(a, b, n) for (a, b), n in held.most_common()],
        unconfirmed=unconfirmed.most_common(),
        contradicted=[(a, b, n) for (a, b), n
                      in contradicted.most_common()],
        no_start=no_start.most_common(), removed=len(prices),
        unpriced=len(prices) - len(priced), saved_assumed=assumed,
        cost_saved=recorded if len(priced) == len(prices) else None,
        cost_recorded=recorded, interval=log.interval)
