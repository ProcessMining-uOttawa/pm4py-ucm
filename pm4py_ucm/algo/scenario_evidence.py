"""The evidence behind "scenario B takes longer than scenario A".

Joins what the scenario pipeline already computes into one comparison whose
parts are kept apart, each with its own unit and denominator:

* how many of the log's cases each scenario stands for
  (:func:`case_assignment`);
* how long those cases took (:func:`scenario_durations`, on
  :func:`pm4py_ucm.util.timing.case_durations`);
* which steps of the model only one of the two performs, and which one
  repeats more often when it is run (:func:`compare_scenarios`, on
  :func:`.scenario_coverage.compare`).

A difference found here is not a cause: a scenario with an extra step can
be the faster of the two.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence

from ..objects.ucm.obj import UCM
from ..util.timing import case_durations
from . import scenario_coverage as _coverage

#: Prefix of the responsibilities the scenario synthesis adds to count loop
#: iterations: model plumbing, not steps of the process.
TECHNICAL_PREFIX = "decrement_"
#: The fork it adds to a loop, which skips the loop when it runs zero times.
LOOP_ENTRY_GUARD = "LoopEntryGuard"


@dataclass(frozen=True)
class CaseAssignment:
    """Where the log's cases went when they were grouped into scenarios."""

    #: Cases of the log that was mined (after any filter).
    eligible: int
    #: Cases that one of the scenarios stands for.
    assigned: int
    #: Cases the model cannot replay, so no scenario stands for them.
    unassigned: int
    #: Of the unassigned, those whose replay ran out of budget: not judged,
    #: rather than refuted.
    undetermined: int


#: A median over fewer measured cases is weak evidence.
FEW_CASES = 10


@dataclass(frozen=True)
class DurationSummary:
    """How long the cases of one group took."""

    cases: int
    #: The cases with a readable duration: what the median is taken over.
    measured: int
    #: ``None`` when no case could be measured, which is not zero.
    median_s: Optional[float]

    @property
    def weakness(self) -> str:
        """Why the median is weak evidence, in a few words; empty if it is
        not. The one rule for every answer and picture that quotes it."""
        if not self.measured:
            return "no case with times"
        if self.measured < FEW_CASES:
            return "few cases"
        if 2 * self.measured < self.cases:
            return "under half of the cases"
        return ""


@dataclass(frozen=True)
class Step:
    """One activity at one place of the model."""

    activity: str
    #: The ``id`` of its element in the ``.jucm``.
    element_id: int
    #: The other scenario performs the same activity at another place.
    elsewhere_in_other: bool = False


@dataclass(frozen=True)
class RepeatedStep:
    """A step both scenarios perform, a different number of times.

    The counts are those of running the two scenarios on the model, whose
    loops stop at the synthesis' ``max_loop_iterations``. They are not how
    often the cases of the log repeated it."""

    activity: str
    element_id: int
    visits_a: int
    visits_b: int


@dataclass(frozen=True)
class ScenarioComparison:
    """Two scenarios of one model, A and B, compared."""

    a: str
    b: str
    a_duration: DurationSummary
    b_duration: DurationSummary
    #: Median of B minus median of A, in seconds; ``None`` if either is.
    b_minus_a_s: Optional[float]
    a_only: List[Step] = field(default_factory=list)
    b_only: List[Step] = field(default_factory=list)
    both: List[Step] = field(default_factory=list)
    #: What the traversal of either scenario stumbled on, in words. If there
    #: is any, a step missing from one side may only not have been reached.
    problems: List[str] = field(default_factory=list)
    #: Of ``both``, the steps one of the two performs more often.
    repeated: List[RepeatedStep] = field(default_factory=list)


def case_assignment(clustering) -> CaseAssignment:
    """The :class:`CaseAssignment` of a clustering result."""
    unassigned = len(clustering.noise_case_ids)
    return CaseAssignment(
        eligible=int(clustering.total_cases),
        assigned=sum(len(v.case_ids) for v in clustering.variants),
        unassigned=unassigned,
        undetermined=len(clustering.budget_exhausted_case_ids),
    )


def scenario_durations(groups: Mapping[str, Sequence[str]], log_df, *,
                       case_id_col: str = "case:concept:name",
                       calendar=None) -> Dict[str, DurationSummary]:
    """How long the cases of each scenario took, start to end.

    ``groups`` maps a scenario's name to its case ids
    (:func:`pm4py_ucm.algo.cost.scenario_cases`). A case with no readable
    duration counts in ``cases`` and not in ``measured``. With ``calendar``,
    only its working time counts.
    """
    durations = case_durations(log_df, case_id_col, calendar=calendar)
    by_case = {str(k): v for k, v in durations.items()}
    if len(by_case) != len(durations):
        raise ValueError(
            "Two case ids of the log are the same once written as text (1 "
            "and '1', for example). Assign distinct text IDs before grouping.")
    import pandas as pd

    out: Dict[str, DurationSummary] = {}
    for name, ids in groups.items():
        values = pd.Series([by_case.get(str(i)) for i in ids],
                           dtype="float64").dropna()
        out[str(name)] = DurationSummary(
            cases=len(ids), measured=len(values),
            median_s=float(values.median()) if len(values) else None)
    return out


def is_loop_control(element: Any) -> bool:
    """Whether the scenario synthesis added this element to count or guard a
    loop: it is not part of the process.

    Told by what it is, not by its name alone. An activity of the log may be
    called ``decrement_stock``; only the synthesis gives a responsibility an
    expression as well."""
    if isinstance(element, UCM.RespRef):
        definition = element.resp_def
        return bool(definition is not None and definition.expression
                    and definition.name.startswith(TECHNICAL_PREFIX))
    return (isinstance(element, UCM.OrFork)
            and element.name == LOOP_ENTRY_GUARD)


def _steps(result, ucm: UCM) -> "Dict[int, tuple[str, int]]":
    """``{element id: (activity, visits)}`` of the steps ``result``
    performed, in the order it first reached them, without the loop
    counters' plumbing."""
    elements = _coverage.model_elements(ucm)
    visited = result.visited
    out: "Dict[int, tuple[str, int]]" = {}
    for key, visits in result.visits.items():
        el = elements.get(key)
        if key not in visited or not isinstance(el, UCM.RespRef):
            continue
        definition = el.resp_def
        name = definition.name if definition is not None else el.name
        if is_loop_control(el):
            continue
        out[key[1]] = (name, int(visits))
    return out


def compare_scenarios(ucm: UCM, result_a: Any, result_b: Any,
                      durations: Mapping[str, DurationSummary],
                      ) -> ScenarioComparison:
    """Compare two scenarios of one model.

    ``result_a`` and ``result_b`` are results of
    :func:`pm4py_ucm.traverse_all` on ``ucm`` itself: results that name
    elements it lacks are refused (:func:`.scenario_coverage.compare`), but
    those of another model with the same ids would pass;
    ``durations`` comes from :func:`scenario_durations`.
    """
    # Refuses results of another model, which would read as a finding.
    _coverage.compare(ucm, result_a, result_b)
    steps_a, steps_b = _steps(result_a, ucm), _steps(result_b, ucm)
    names_a = {n for n, _v in steps_a.values()}
    names_b = {n for n, _v in steps_b.values()}
    da, db = durations[result_a.scenario], durations[result_b.scenario]
    delta = (None if da.median_s is None or db.median_s is None
             else db.median_s - da.median_s)
    return ScenarioComparison(
        a=result_a.scenario, b=result_b.scenario,
        a_duration=da, b_duration=db, b_minus_a_s=delta,
        a_only=[Step(n, i, n in names_b) for i, (n, _v) in steps_a.items()
                if i not in steps_b],
        b_only=[Step(n, i, n in names_a) for i, (n, _v) in steps_b.items()
                if i not in steps_a],
        both=[Step(n, i) for i, (n, _v) in steps_a.items() if i in steps_b],
        repeated=[RepeatedStep(n, i, v, steps_b[i][1])
                  for i, (n, v) in steps_a.items()
                  if i in steps_b and v != steps_b[i][1]],
        problems=[f"{r.scenario}: {p.kind} at {p.node_type} {p.node_name}"
                  for r in (result_a, result_b) for p in r.problems],
    )


@dataclass(frozen=True)
class MapDifference:
    """What differs between two scenarios on one map of the model."""

    #: Its place in ``ucm.maps``; the root map is 0.
    index: int
    name: str
    a_only: List[Step]
    b_only: List[Step]
    repeated: List[RepeatedStep]
    #: Steps that differ in the maps under this one, at any depth.
    inside: int
    #: The paths differ here although no step does.
    routing_only: bool

    @property
    def steps(self) -> int:
        """Steps that differ on the map itself."""
        return len(self.a_only) + len(self.b_only) + len(self.repeated)

    @property
    def differs(self) -> bool:
        return bool(self.steps or self.routing_only)


def child_maps(ucm: UCM, stub: Any) -> List[int]:
    """The places in ``ucm.maps`` of the maps a stub stands for."""
    index = {id(m): i for i, m in enumerate(ucm.maps)}
    found = [index[id(b.plugin)] for b in stub.bindings
             if id(b.plugin) in index]
    return list(dict.fromkeys(found))


def differences_by_map(ucm: UCM, comparison: ScenarioComparison,
                       result_a: Any, result_b: Any) -> List[MapDifference]:
    """Every difference of ``comparison``, on the map where it is.

    None is left out, however many there are. One entry per map of the
    model, in the model's order, the maps without a difference included."""
    visited_a, visited_b = set(result_a.visited), set(result_b.visited)
    placed: Dict[int, int] = {}
    routing: List[bool] = []
    below: List[List[int]] = []
    for i, m in enumerate(ucm.maps):
        for node in m.nodes:
            if isinstance(node, UCM.RespRef):
                placed[node.id] = i
        keys = {(type(e).__name__, int(e.id))
                for e in [*m.nodes, *m.connections]}
        routing.append(bool(keys & (visited_a ^ visited_b)))
        below.append([c for n in m.nodes if isinstance(n, UCM.Stub)
                      for c in child_maps(ucm, n)])

    def here(items: Sequence[Any], i: int) -> List[Any]:
        return [s for s in items if placed.get(s.element_id) == i]

    own = [(here(comparison.a_only, i), here(comparison.b_only, i),
            here(comparison.repeated, i)) for i in range(len(ucm.maps))]
    count = [sum(map(len, parts)) for parts in own]

    def under(i: int) -> "set[int]":
        seen: "set[int]" = set()
        todo = list(below[i])
        while todo:
            c = todo.pop()
            if c not in seen and c != i:
                seen.add(c)
                todo.extend(below[c])
        return seen

    return [MapDifference(
        i, ucm.maps[i].name or f"Map {i + 1}", *own[i],
        inside=sum(count[c] for c in under(i)),
        routing_only=routing[i] and not count[i])
        for i in range(len(ucm.maps))]
