"""Where a process spends its time, its money and its work.

:func:`find_hotspots` ranks the places of a process, once for each measure:

==================  =======================================================
``waiting_time``    between two activities that follow one another
``service_time``    of an activity
``cost``            of an activity
``repetitions``     executions of an activity beyond the first in its case
``volume``          executions of an activity
``handover_delay``  between two performers, along the replayed model
``performer_time``  service time of a performer (a role, by default)
==================  =======================================================

The measures are never combined: a day and a dollar have no common unit, and
weights would hide a judgement. A measure the log cannot give is returned as
missing, with what it would take, rather than left out.

Totals rank, because a long wait in few cases can matter less than a moderate
one in all of them. The figures are those of ``docs/metrics.md``, computed by
:func:`~pm4py_ucm.algo.performance.compute_performance_stats` and
:func:`~pm4py_ucm.algo.handover.discover_handover`. Everything here is
*observed*: a hot spot is a place to look at, neither a cause nor a saving.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..objects.ucm.obj import UCM
from . import performance as _performance

#: The measures, in the order they are returned.
MEASURES = ("waiting_time", "service_time", "cost", "repetitions", "volume",
            "handover_delay", "performer_time")

#: The unit of each measure's ``value``.
UNITS = {"waiting_time": "seconds", "service_time": "seconds",
         "cost": "cost", "repetitions": "executions", "volume": "executions",
         "handover_delay": "seconds", "performer_time": "seconds"}


@dataclass(frozen=True)
class HotspotPlace:
    """One place of the process, for one measure."""

    #: The activity or performer; for a wait or a hand-over, both ends.
    name: Tuple[str, ...]
    #: The total, which ranks.
    value: float
    #: Of the measure's total (0 to 1).
    share: float
    #: Executions, successions or hand-overs counted.
    occurrences: int
    #: Distinct cases with at least one of them.
    cases: int
    #: Per occurrence; ``None`` for a measure that is a count.
    median: Optional[float] = None
    p90: Optional[float] = None
    #: Occurrences whose next step began before this one ended: they waited
    #: for nothing and count as 0.
    overlaps: int = 0
    #: ``id`` of the elements of the model, when one was given: the places of
    #: the activity, or of both activities of a wait.
    elements: Tuple[int, ...] = ()
    #: Of a repetition: the cases that repeat the activity. ``cases`` are all
    #: those that perform it.
    repeating_cases: Optional[int] = None


@dataclass(frozen=True)
class HotspotRanking:
    """The places of one measure, largest total first."""

    measure: str
    places: List[HotspotPlace] = field(default_factory=list)
    #: The sum over every place, which the shares are of.
    total: float = 0.0
    #: What the log lacks for this measure; empty when it was computed.
    missing: str = ""

    @property
    def unit(self) -> str:
        return UNITS[self.measure]


@dataclass(frozen=True)
class Hotspots:
    """What :func:`find_hotspots` returns."""

    cases: int
    events: int
    #: ``"wall"`` or ``"working"`` (a business calendar's time).
    clock: str
    #: Whether the log has a column of starts. Without one, a wait includes
    #: the work of the step that follows; where it has no value, there is no
    #: wait to measure.
    interval: bool
    #: One per measure of :data:`MEASURES`, in its order.
    rankings: Mapping[str, HotspotRanking] = field(default_factory=dict)


def _ranking(measure: str, rows: Sequence[Dict[str, Any]],
             missing: str) -> HotspotRanking:
    rows = [r for r in rows if r["value"] and r["value"] > 0]
    total = float(sum(r["value"] for r in rows))
    if missing and not rows:
        return HotspotRanking(measure, missing=missing)
    places = [HotspotPlace(share=r["value"] / total, **r) for r in rows]
    places.sort(key=lambda p: (-p.value, p.name))
    return HotspotRanking(measure, places, total)


def _element_ids(ucm: Optional[UCM]) -> Dict[str, Tuple[int, ...]]:
    from .scenario_evidence import is_loop_control
    out: Dict[str, List[int]] = {}
    for m in (ucm.maps if ucm is not None else ()):
        for n in m.nodes:
            if isinstance(n, UCM.RespRef) and not is_loop_control(n):
                name = n.resp_def.name if n.resp_def is not None else n.name
                out.setdefault(name, []).append(int(n.id))
    return {k: tuple(v) for k, v in out.items()}


def _performer_time(log_df: Any, attribute: str, calendar: Any,
                    case_id_col: str) -> List[Dict[str, Any]]:
    import pandas as pd

    from ..util.timing import event_seconds
    log_df = log_df.reset_index(drop=True)
    end = pd.to_datetime(log_df["time:timestamp"], errors="coerce", utc=True)
    start = pd.to_datetime(log_df["start_timestamp"], errors="coerce",
                           utc=True)
    seconds = pd.Series(event_seconds(start, end, calendar, frame=log_df),
                        index=log_df.index).where(start <= end)
    frame = pd.DataFrame({"who": log_df[attribute], "s": seconds,
                          "case": log_df[case_id_col]}).dropna()
    return [{"name": (str(who),), "value": float(g["s"].sum()),
             "occurrences": len(g), "cases": int(g["case"].nunique()),
             "median": float(g["s"].median()),
             "p90": float(g["s"].quantile(0.9))}
            for who, g in frame.groupby(frame["who"].astype(str))]


def find_hotspots(log_df: Any, *, ucm: Optional[UCM] = None, tree: Any = None,
                  cost_columns: Any = None,
                  resource_attribute: Optional[str] = "org:role",
                  calendar: Any = None, traversal: Any = None,
                  case_id_col: str = "case:concept:name") -> Hotspots:
    """Rank the places of the process that ``log_df`` records.

    ``ucm`` is the model whose element ids the places are given, and ``tree``
    the process tree it was made from: the hand-overs are counted along it
    (``traversal``, if one was computed, is reused), and between consecutive
    events without it. ``cost_columns`` are read as
    :func:`~pm4py_ucm.algo.cost.resolve_cost_columns` does; ``calendar``
    counts every duration in its working time.

    Durations are in seconds, on the clock that ``Hotspots.clock`` names, and
    a cost in the unit of the log's cost columns. Each place's ``share`` is of
    its measure's ``total``, the sum over every place of that measure; the
    measures are never added to one another. A measure that the log cannot
    give has no places and says why in ``missing``: it is unknown, not zero.
    Nothing is rounded.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    from ..util.frames import as_dataframe
    from ..util.timing import calendar_from

    log_df = as_dataframe(log_df)
    calendar = calendar_from(calendar)
    stats = _performance.compute_performance_stats(
        log_df, case_id_col=case_id_col, cost_columns=cost_columns,
        resource_attribute=False, calendar=calendar)
    where = _element_ids(ucm)
    interval = "start_timestamp" in log_df.columns
    worked = any("total_time" in e for e in stats.activity.values())
    no_wait = "" if not interval or not stats.pairs or any(
        "total_time" in e for e in stats.pairs.values()) else (
        "The log has a column of start times, but none that can be read for "
        "a step that follows another.")

    def activities(key: str, median: str = "", p90: str = "",
                   ) -> List[Dict[str, Any]]:
        return [{"name": (a,), "value": float(e.get(key, 0.0)),
                 "occurrences": int(e["frequency"]),
                 "cases": int(e["case_coverage"]),
                 "median": e.get(median), "p90": e.get(p90),
                 "elements": where.get(a, ())}
                for a, e in stats.activity.items()]

    waits = [{"name": pair, "value": float(e.get("total_time", 0.0)),
              "occurrences": int(e["frequency"]),
              "cases": int(e["case_frequency"]),
              "median": e.get("median_time"), "p90": e.get("p90_time"),
              "overlaps": stats.pair_overlaps.get(pair, 0),
              "elements": tuple(dict.fromkeys(
                  where.get(pair[0], ()) + where.get(pair[1], ())))}
             for pair, e in stats.pairs.items()]

    who = (resource_attribute if resource_attribute
           and resource_attribute in log_df.columns
           and log_df[resource_attribute].notna().any() else None)
    no_who = ("The log does not say who performed each event"
              + (f" (no values in {resource_attribute})."
                 if resource_attribute else "."))
    handovers: List[Dict[str, Any]] = []
    people: List[Dict[str, Any]] = []
    if who:
        from .handover import discover_handover
        net = discover_handover(
            log_df, [who], tree=tree, mode="model" if tree else "trace",
            traversal=traversal, calendar=calendar, case_id_col=case_id_col)
        handovers = [{"name": pair, "value": float(e.total_delay or 0.0),
                      "occurrences": e.count, "cases": e.cases,
                      "median": e.median_delay, "p90": e.p90_delay,
                      "overlaps": e.overlaps}
                     for pair, e in net.edges.items()]
        if worked:
            people = _performer_time(log_df, who, calendar, case_id_col)

    no_start = ("The events have one timestamp each: the time spent working "
                "on a step needs its start as well.")
    if interval:
        no_start = "No event has both a readable start and an end after it."
    repeats = activities("repeat_frequency")
    counts = log_df.groupby([log_df["concept:name"].astype(str),
                             log_df[case_id_col]], observed=True).size()
    again = counts[counts > 1].groupby(level=0).size()
    for r in repeats:
        r["repeating_cases"] = int(again.get(r["name"][0], 0))
    rows: Dict[str, Tuple[List[Dict[str, Any]], str]] = {
        "waiting_time": (waits, no_wait),
        "service_time": (activities("total_time", "median_time", "p90_time"),
                         "" if worked else no_start),
        "cost": (activities("cost_total", "cost_median", "cost_p90"),
                 "" if any("cost_total" in e for e in stats.activity.values())
                 else "No cost in the log: it needs a cost column, or a cost "
                      "model with the project."),
        "repetitions": (repeats, ""),
        "volume": (activities("frequency"), ""),
        "handover_delay": (handovers, "" if who else no_who),
        "performer_time": (people, no_who if not who
                           else "" if worked else no_start),
    }
    return Hotspots(
        cases=stats.total_cases, events=stats.n_events, clock=stats.clock,
        interval=interval,
        rankings={m: _ranking(m, *rows[m]) for m in MEASURES})


@dataclass(frozen=True)
class LatePlaces:
    """Where the cases that end late pass the deadline."""

    #: Finished cases, and those of them that end after the deadline.
    finished: int
    late: int
    #: Cases not finished, and those of them past it already.
    unfinished: int
    unfinished_late: int
    #: ``(place, cases)``, the most cases first. A place is an activity (the
    #: deadline passed while it was worked on) or two (while waiting between
    #: them).
    places: List[Tuple[Tuple[str, ...], int]] = field(default_factory=list)


def find_late_places(log_df: Any, target_s: float, *,
                     final_activities: Sequence[str] = (),
                     calendar: Any = None,
                     case_id_col: str = "case:concept:name") -> LatePlaces:
    """Where each case that lasts longer than ``target_s`` passes that time.

    It is the place where a case is when it becomes late, not what made it
    late: the time may have been lost before. A case is finished as in
    :func:`~pm4py_ucm.algo.estimate.estimate_change`. Without start times, the
    work of a step is part of the wait before it.

    ``target_s`` is in seconds, of working time with ``calendar``. A case
    with an unreadable time is in none of the counts.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    from collections import Counter

    from ..util.frames import as_dataframe
    from ..util.timing import calendar_from
    log_df = as_dataframe(log_df)
    from .estimate import _cases, _ends_with
    cases, interval = _cases(log_df, calendar_from(calendar), case_id_col, ())
    final = set(map(str, final_activities))
    counts = {"finished": 0, "late": 0, "unfinished": 0, "unfinished_late": 0}
    places: Counter = Counter()
    for c in cases.values():
        if c is None:
            continue
        due = min(c.start) + target_s + 1e-6
        done = _ends_with(c, final, range(len(c.acts)))
        counts["finished" if done else "unfinished"] += 1
        if max(c.end) <= due:
            continue
        counts["late" if done else "unfinished_late"] += 1
        if not done:
            continue
        i = next(i for i, e in enumerate(c.end) if e > due)
        waited = i and (c.start[i] > due or not interval or not c.timed[i])
        places[(c.acts[i - 1], c.acts[i]) if waited else (c.acts[i],)] += 1
    return LatePlaces(places=sorted(places.items(),
                                    key=lambda x: (-x[1], x[0])), **counts)
