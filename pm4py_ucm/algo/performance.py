"""Performance overlays: frequency and time metrics on a UCM.

Computes per-activity and per-edge statistics from the event log and
attaches them to the model as ``_perf`` metadata, which the classic
visualizer renders as a small gray annotation under activity names and
on edges, and the exporter writes as jUCMNav ``<metadata>`` entries
(visible in the editor's properties view).

Available metrics
-----------------

Activities (:data:`NODE_METRICS`):

* ``traversal_frequency`` — how many times the *model* walks through
  this activity, from replaying the log on the process tree (see
  :mod:`pm4py_ucm.algo.traversal`). Unlike the event-based metrics
  below this one **conserves**: it equals the count on the activity's
  own incoming and outgoing edges. Requires ``traversal`` + ``tree``;
* ``frequency`` — number of executions (events);
* ``case_coverage`` — number of cases containing the activity;
* ``relative_frequency`` — share of all events;
* ``repeat_frequency`` — repeat executions (``frequency −
  case_coverage``), a rework indicator;
* ``mean_time`` / ``median_time`` / ``min_time`` / ``max_time`` /
  ``std_time`` / ``p90_time`` / ``p95_time`` / ``total_time`` —
  activity service time. Only derivable from *interval* logs (a
  ``start_timestamp`` column alongside the completion timestamp);
  silently omitted for single-timestamp logs;
* ``sojourn_*`` (same eight aggregates) — time since the case's
  *previous* event (≈ waiting + service attributed to the activity).
  Derivable from any timestamped log, so single-timestamp logs get
  activity-level time overlays too;
* ``cost_mean`` / ``cost_median`` / ``cost_min`` / ``cost_max`` /
  ``cost_std`` / ``cost_p90`` / ``cost_p95`` / ``cost_total`` — the cost
  of an execution of the activity (the same eight aggregates as the time
  metrics), from the log's own cost columns (:mod:`pm4py_ucm.algo.cost`;
  pass ``cost_columns`` in ``parameters``). Event-weighted like the time
  metrics. Absent when no cost column is given.

Edges (:data:`EDGE_METRICS`):

* ``traversal_frequency`` — how many times the log walks this edge,
  from replaying it on the process tree. This is the metric to prefer
  on any model with concurrency or silent skips: the directly-follows
  count below measures event adjacency, which a parallel branch or a
  ``tau`` skip breaks (an activity with 257 executions can show an
  outgoing directly-follows count of 40 because the event that
  actually follows it belongs to a sibling branch). Requires
  ``traversal`` + ``tree``;
* ``traversal_percentage`` — the branch's share of its fork's
  traversals, rendered with the base it is a share *of* (``25% of
  258``) so a bare percentage can't mislead. Branches of one fork sum
  to 100 %. Only on arcs leaving an OR-fork;
* ``frequency`` — traversals of the activity-to-activity segment the
  edge belongs to (directly-follows count);
* ``case_frequency`` — distinct cases traversing the segment (single-
  pair segments only);
* ``relative_frequency`` — the segment's share of all directly-follows
  traversals (single-pair segments only);
* ``percentage`` — the segment's share of its OR-fork's outgoing
  traversals (only on arcs leaving an OR-fork);
* ``mean_time`` / ``median_time`` / ``min_time`` / ``max_time`` /
  ``std_time`` / ``p90_time`` / ``p95_time`` / ``total_time`` — waiting
  time between the segment's two activities (completion to completion
  for single-timestamp logs; completion to start for interval logs).
  ``min``/``max`` combine across a multi-pair segment; the
  distribution-shape aggregates (median, std, percentiles) are kept
  only for single-pair segments;
* ``cost_branch_case`` / ``cost_branch_total`` / ``cost_branch_share`` —
  on the arcs leaving a choice, a parallel fork or a loop: the cost of
  the work on that branch per case that took it (per round for a loop's
  redo path, with the rounds per looping case), in total, and as a share
  of the log's cost. Need the log's costs and ``traversal`` + ``tree``
  (:data:`COST_EDGE_METRICS`; see ``docs/metrics.md`` §11.7).

Edge statistics are attributed via *segments*: every arc is walked
backwards and forwards through routing bends, empty points and joins to
the nearest activity on each side; the annotation lands on the
segment's first arc (leaving the activity or the fork). Arcs whose
segment is ambiguous (crosses another fork or a stub) are left
unannotated rather than guessed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import (
    TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Set, Tuple, cast,
)

from ..objects.ucm.obj import UCM

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .traversal import TraversalStats


#: Metadata key carrying the rendered overlay text.
PERF_KEY = "_perf"

NODE_METRICS = (
    "traversal_frequency",
    "frequency", "case_coverage", "relative_frequency", "repeat_frequency",
    "mean_time", "median_time", "min_time", "max_time",
    "std_time", "p90_time", "p95_time", "total_time",
    "sojourn_mean_time", "sojourn_median_time",
    "sojourn_min_time", "sojourn_max_time",
    "sojourn_std_time", "sojourn_p90_time", "sojourn_p95_time",
    "sojourn_total_time",
    "cost_mean", "cost_median", "cost_min", "cost_max",
    "cost_std", "cost_p90", "cost_p95", "cost_total",
)
#: The activity metrics read from the log's cost columns.
COST_METRICS = frozenset(
    {"cost_mean", "cost_median", "cost_min", "cost_max",
     "cost_std", "cost_p90", "cost_p95", "cost_total"})
EDGE_METRICS = (
    "traversal_frequency", "traversal_percentage",
    "frequency", "case_frequency", "relative_frequency", "percentage",
    "mean_time", "median_time", "min_time", "max_time",
    "std_time", "p90_time", "p95_time", "total_time",
    "cost_branch_case", "cost_branch_total", "cost_branch_share",
)
#: The edge metrics that price a branch of the model (issue #175): on the
#: arcs leaving a choice, a parallel fork or a loop, the cost of the work
#: on that branch. They need the log's costs AND the replay.
COST_EDGE_METRICS = frozenset(
    {"cost_branch_case", "cost_branch_total", "cost_branch_share"})

#: Metrics computed by replaying the log on the process tree rather than
#: by counting events / directly-follows pairs. They require
#: ``traversal`` + ``tree`` to be passed to :func:`annotate_performance`;
#: without them these metrics are simply absent.
TRAVERSAL_METRICS = frozenset(
    {"traversal_frequency", "traversal_percentage"}) | COST_EDGE_METRICS

#: The event-based counterpart of a replay metric, where one exists.
REPLAY_FALLBACK = {"traversal_frequency": "frequency",
                   "traversal_percentage": "percentage"}


def without_replay(metrics):
    """``metrics`` as they can be shown with the replay switched off: each
    replay count becomes its event-based counterpart
    (:data:`REPLAY_FALLBACK`), and a replay metric without one (the branch
    costs) is left out, order kept, duplicates dropped. The web app and the
    exported pipeline both use it, so an opt-out means no replay at all."""
    out = (REPLAY_FALLBACK.get(m, m) for m in metrics or ())
    return list(dict.fromkeys(m for m in out if m not in TRAVERSAL_METRICS))


@dataclass
class PerformanceStats:
    """Log statistics keyed by activity name and activity pair."""

    #: The clock every ``*_time`` value is measured on: ``"wall"`` (around
    #: the clock) or ``"working"`` (a business calendar's working time,
    #: issue #175 stage 2). Labels say which.
    clock: str = "wall"

    #: ``{activity: {"frequency", "case_coverage", "mean_time",
    #: "median_time", "min_time", "max_time", "total_time",
    #: "sojourn_mean_time", ...}}``. The plain ``*_time`` entries are
    #: service times, only derivable from interval logs; the
    #: ``sojourn_*_time`` entries are the time since the case's
    #: **previous event** (completion to completion ≈ waiting +
    #: service), derivable from any timestamped log. The extra keys
    #: feed the family statistics reports; they are not part of
    #: :data:`NODE_METRICS`, so the overlay/metadata output is
    #: unchanged by their presence.
    activity: Dict[str, Dict[str, float]] = field(default_factory=dict)
    #: ``{(a, b): {"frequency", "case_frequency", "relative_frequency",
    #: "mean_time", "median_time", "min_time", "max_time",
    #: "total_time", "std_time", "p90_time", "p95_time"}}`` for
    #: directly-follows pairs — waiting times (completion → start for
    #: interval logs, completion → completion otherwise).
    pairs: Dict[Tuple[str, str], Dict[str, float]] = field(
        default_factory=dict)
    total_cases: int = 0
    #: Total events in the log (denominator of activity
    #: ``relative_frequency``).
    n_events: int = 0
    #: ``{activity: n_cases}`` — cases whose **first** event is that
    #: activity. Values sum to :attr:`total_cases`.
    start_activities: Dict[str, int] = field(default_factory=dict)
    #: ``{activity: n_cases}`` — cases whose **last** event is that
    #: activity. Values sum to :attr:`total_cases`.
    end_activities: Dict[str, int] = field(default_factory=dict)
    #: ``{activity: {performer: events}}`` — who performed the activity,
    #: most often first; present only when a resource attribute was
    #: resolved (``resource_attribute``). Feeds the hover text's
    #: performer line: the modal performer's share and the others.
    performers_by_activity: Dict[str, Dict[str, int]] = field(
        default_factory=dict)
    #: ``{performer: {"events", "cases", "activities", "cost"}}`` — a
    #: performer's part in the log (``activities`` is the sorted list of
    #: activity names it performed; ``cost`` the cost of its events, or
    #: ``None`` without cost columns). Feeds a component's hover text.
    performers: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    #: ``{(a, b): n}`` — how many of a pair's occurrences have a waiting
    #: time (on an interval log, those whose successor has a valid start;
    #: ≤ the pair's ``frequency``). Weights the mean of a segment that
    #: spans several pairs. A pair missing here counts all its occurrences.
    pair_time_samples: Dict[Tuple[str, str], int] = field(
        default_factory=dict)
    #: ``{(a, b): n}`` — how many of a pair's successions overlap: ``b``
    #: started before ``a`` completed (an interval log). Their wait counts
    #: as 0 in the pair's statistics; pairs without any are absent.
    pair_overlaps: Dict[Tuple[str, str], int] = field(default_factory=dict)


def compute_performance_stats(
    log_df,
    *,
    case_id_col: str = "case:concept:name",
    activity_col: str = "concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: str = "start_timestamp",
    cost_columns=None,
    resource_attribute=None,
    calendar=None,
) -> PerformanceStats:
    """Compute :class:`PerformanceStats` from an event-log DataFrame.

    ``calendar`` (a :class:`~pm4py_ucm.util.timing.BusinessCalendar`, its
    dict, or ``None``) counts every time metric in working time only: the
    service, waiting and sojourn times are then differences of the two
    instants' working clocks (:func:`~pm4py_ucm.util.timing.clock_seconds`),
    and :attr:`PerformanceStats.clock` is ``"working"``. When the calendar
    gives roles or resources calendars of their own, the service time (an
    event's own time) is counted on its performer's calendar
    (:func:`~pm4py_ucm.util.timing.event_seconds`); waiting and sojourn
    times stay on the process calendar.

    ``cost_columns`` (a sequence of column names, or a string) adds the
    ``cost_*`` activity metrics from the sum of those columns per event
    (:func:`pm4py_ucm.algo.cost.event_costs`); ``None`` adds none.

    ``resource_attribute`` names the performer column (a string, or a
    priority list of columns, the first set value winning, as the
    resource miner reads them); ``None`` looks for ``org:resource``,
    ``org:role`` then ``org:group``; ``False`` reads none. When one is
    found, :attr:`PerformanceStats.performers_by_activity` and
    :attr:`PerformanceStats.performers` are filled.
    """
    import pandas as pd

    # Events are matched by index label below (performers to their cases
    # and costs). Labels that repeat, as after ``pd.concat`` of two logs,
    # would match each event with every other event of the same label.
    if not log_df.index.is_unique:
        log_df = log_df.reset_index(drop=True)

    from ..util.timing import calendar_from, clock_seconds
    calendar = calendar_from(calendar)

    def _clk(ts):
        """Seconds on the chosen clock, aligned with ``ts``."""
        return pd.Series(clock_seconds(ts, calendar), index=ts.index)

    n_events = int(len(log_df))
    stats = PerformanceStats(
        total_cases=int(log_df[case_id_col].nunique()),
        n_events=n_events,
        clock="working" if calendar is not None else "wall",
    )

    activities = log_df[activity_col].astype(str)
    freq = activities.value_counts()
    coverage = log_df.groupby(activities)[case_id_col].nunique()
    for name in freq.index:
        f = int(freq[name])
        cov = int(coverage.get(name, 0))
        stats.activity[str(name)] = {
            "frequency": f,
            "case_coverage": cov,
            # Share of all events (0..1).
            "relative_frequency": f / n_events if n_events else 0.0,
            # Repeat executions = events beyond the first per case, so a
            # rework indicator: Σ_case max(0, count_in_case − 1).
            "repeat_frequency": f - cov,
        }

    # Start / end activity distributions (per case first / last event).
    ordered_by_case = log_df.sort_values([case_id_col, timestamp_col])
    grp_act = ordered_by_case.groupby(case_id_col, sort=False)[activity_col]
    stats.start_activities = {
        str(a): int(n)
        for a, n in grp_act.first().astype(str).value_counts().items()
    }
    stats.end_activities = {
        str(a): int(n)
        for a, n in grp_act.last().astype(str).value_counts().items()
    }

    # Activity service time — interval logs only.
    has_intervals = (
        start_timestamp_col in log_df.columns
        and timestamp_col in log_df.columns
    )
    if has_intervals:
        _end = pd.to_datetime(log_df[timestamp_col])
        _start = pd.to_datetime(log_df[start_timestamp_col], errors="coerce")
        if _start.isna().all():
            _start = _end.where(_end.isna())
        # A start that is missing or after its own completion is not a
        # start (pm4py_ucm.util.timing; the dashboards' service time):
        # that event gives no service sample rather than a negative one.
        # An event's own time: on its performer's calendar when the
        # business calendar gives roles or resources one of their own.
        from ..util.timing import event_seconds
        duration = pd.Series(event_seconds(_start, _end, calendar,
                                           frame=log_df),
                             index=log_df.index).where(_start <= _end)
        grouped = duration.groupby(activities)
        timed = grouped.count()
        timed = set(str(a) for a, n in timed.items() if n > 0)
        for name, entry in (
                ("mean", grouped.mean()),
                ("median", grouped.median()),
                ("min", grouped.min()),
                ("max", grouped.max()),
                ("total", grouped.sum()),
                ("std", grouped.std()),         # sample std (ddof=1)
                ("p90", grouped.quantile(0.9)),  # linear interpolation
                ("p95", grouped.quantile(0.95))):
            for act, value in entry.items():
                # ``timed``: the sum of no samples is 0, not a total.
                if (str(act) in stats.activity and str(act) in timed
                        and value == value):
                    stats.activity[str(act)][f"{name}_time"] = float(value)

    # Cost of an execution, from the log's own cost columns.
    if cost_columns:
        from .cost import cost_stats as _cost_stats
        from .cost import event_costs as _event_costs
        from .cost import resolve_cost_columns as _resolve_cost
        _cols = _resolve_cost(log_df, cost_columns)
        if _cols:
            _cost = _event_costs(log_df, _cols)
            for act, g in _cost.groupby(activities):
                entry = stats.activity.get(str(act))
                agg = _cost_stats(g)
                if entry is None or not agg:
                    continue
                for key in ("mean", "median", "min", "max", "std",
                            "p90", "p95", "total"):
                    if key in agg:
                        entry[f"cost_{key}"] = agg[key]

    # Who performs what: the per-activity performer distribution and
    # each performer's part in the log (events, cases, activities, cost).
    _res_priority = _resource_priority(resource_attribute)
    if _res_priority:
        from .discovery.resources.variants.activity_attribute import (
            _dataframe_values)
        _acts, _perfs = _dataframe_values(log_df, _res_priority, activity_col)
        if _acts is not None and len(_acts):
            _pairs = pd.DataFrame({"act": _acts.values, "perf": _perfs.values},
                                  index=_acts.index)
            counts = _pairs.groupby(["act", "perf"]).size()
            for (a, p), n in counts.items():
                stats.performers_by_activity.setdefault(str(a), {})[str(p)] = int(n)
            for a, d in stats.performers_by_activity.items():
                stats.performers_by_activity[a] = dict(
                    sorted(d.items(), key=lambda kv: (-kv[1], kv[0])))
            _cases = log_df.loc[_pairs.index, case_id_col].astype(str)
            _costv = None
            if cost_columns:
                from .cost import event_costs as _ec
                from .cost import resolve_cost_columns as _rc
                _cc = _rc(log_df, cost_columns)
                if _cc:
                    _costv = _ec(log_df, _cc).loc[_pairs.index]
            for p, g in _pairs.groupby("perf"):
                entry = {
                    "events": int(len(g)),
                    "cases": int(_cases.loc[g.index].nunique()),
                    "activities": sorted(set(g["act"].astype(str))),
                    "cost": None,
                }
                if _costv is not None:
                    c = _costv.loc[g.index].dropna()
                    entry["cost"] = float(c.sum()) if len(c) else None
                stats.performers[str(p)] = entry

    # Directly-follows pairs with waiting time (completion of the
    # first to start — or completion — of the second).
    ordered = log_df.sort_values([case_id_col, timestamp_col])
    case = ordered[case_id_col]
    act = ordered[activity_col].astype(str)
    end_ts = pd.to_datetime(ordered[timestamp_col])
    if has_intervals:
        # The successor's start, when it is one (see the service time
        # above); otherwise the pair has no waiting sample.
        _st = pd.to_datetime(ordered[start_timestamp_col], errors="coerce")
        if _st.isna().all():
            _st = end_ts.where(end_ts.isna())
        next_start = _st.where(_st <= end_ts).shift(-1)
    else:
        next_start = end_ts.shift(-1)
    same_case = case.eq(case.shift(-1))
    # A successor that started before its predecessor completed (two
    # activities overlapping in a case) has waited for nothing: its wait
    # is 0, never a negative number that would shorten the mean of the
    # real waits. How many successions of an edge overlap is kept beside
    # the statistics (``pair_overlaps``), so the fact is not lost.
    _gap = pd.Series((_clk(next_start) - _clk(end_ts)).to_numpy(),
                     index=ordered.index, dtype="float64")
    pdf = pd.DataFrame({
        "a": act,
        "b": act.shift(-1),
        "case": case.values,
        "delta": _gap.clip(lower=0).to_numpy(),
        # A closed shift can map distinct instants to one clock tick.
        "overlap": (next_start < end_ts).to_numpy(),
    })[same_case.values]
    total_pairs = int(len(pdf))
    for (a, b), g in pdf.groupby(["a", "b"], sort=True):
        d = g["delta"].dropna()
        entry = {
            "frequency": int(len(g)),
            # Distinct cases traversing this handover (≤ frequency); the
            # gap between the two quantifies rework on the edge.
            "case_frequency": int(g["case"].nunique()),
            "relative_frequency": len(g) / total_pairs if total_pairs else 0.0,
        }
        if len(d):
            entry.update({
                "mean_time": float(d.mean()),
                "median_time": float(d.median()),
                "min_time": float(d.min()),
                "max_time": float(d.max()),
                "total_time": float(d.sum()),
                "p90_time": float(d.quantile(0.9)),
                "p95_time": float(d.quantile(0.95)),
            })
        if len(d) > 1:
            entry["std_time"] = float(d.std())  # sample std (ddof=1)
        stats.pairs[(str(a), str(b))] = entry
        stats.pair_time_samples[(str(a), str(b))] = int(len(d))
        _over = int(g["overlap"].sum())
        if _over:
            stats.pair_overlaps[(str(a), str(b))] = _over

    # Per-activity SOJOURN time: completion minus the case's previous
    # completion (≈ waiting + service attributed to the activity).
    # Unlike service times this needs no start_timestamp, so
    # single-timestamp logs get activity-level time statistics too.
    # A case's first event has no predecessor and is excluded.
    sojourn = pd.DataFrame({
        "act": act,
        "delta": (_clk(end_ts) - _clk(end_ts).shift(1)).to_numpy(),
    })[case.eq(case.shift(1)).values]
    for name, g in sojourn.groupby("act", sort=True):
        entry = stats.activity.get(str(name))
        if entry is None:
            continue
        d = g["delta"]
        entry["sojourn_mean_time"] = float(d.mean())
        entry["sojourn_median_time"] = float(d.median())
        entry["sojourn_min_time"] = float(d.min())
        entry["sojourn_max_time"] = float(d.max())
        entry["sojourn_total_time"] = float(d.sum())
        entry["sojourn_p90_time"] = float(d.quantile(0.9))
        entry["sojourn_p95_time"] = float(d.quantile(0.95))
        if len(g) > 1:
            entry["sojourn_std_time"] = float(d.std())  # sample (ddof=1)
    return stats


#: Where a performer is read from when the caller names no attribute —
#: the resource miner's own default order.
DEFAULT_RESOURCE_PRIORITY = ("org:resource", "org:role", "org:group")


def _resource_priority(resource_attribute) -> List[str]:
    """``resource_attribute`` as the priority list of columns to read a
    performer from: ``None`` → the default order; ``False`` / ``""`` →
    none; a string → that column; a sequence → as given."""
    if resource_attribute is None:
        return list(DEFAULT_RESOURCE_PRIORITY)
    if resource_attribute is False or resource_attribute == "":
        return []
    if isinstance(resource_attribute, str):
        return [resource_attribute]
    return [str(a) for a in resource_attribute if str(a)]


# ---------------------------------------------------------------------------
# Display formatting
# ---------------------------------------------------------------------------

#: The unit a working-time duration is written in (always hours: a
#: working "day" is not 24 hours, so days would mislead).
WORKING_UNIT = "work-h"


def _format_duration(seconds: Optional[float],
                     working: bool = False) -> Optional[str]:
    if seconds is None or seconds != seconds:
        return None
    s = abs(float(seconds))
    sign = "-" if seconds < 0 else ""
    if working:
        h = s / 3600
        return (f"{sign}{h:.1f} {WORKING_UNIT}" if round(h, 1) >= 1
                else f"{sign}{h:.2f} {WORKING_UNIT}")
    # Each unit is chosen on the value as it will print, so a value just
    # under a boundary does not read as the boundary in the smaller unit
    # (59.6 s is "1.0m", not "60s"; 3599 s is "1.0h", not "60.0m").
    if round(s) < 60:
        return f"{sign}{s:.0f}s"
    if round(s / 60, 1) < 60:
        return f"{sign}{s / 60:.1f}m"
    if round(s / 3600, 1) < 24:
        return f"{sign}{s / 3600:.1f}h"
    days = s / 86400
    if round(days, 1) >= 500:
        return f"{sign}{days / 365.25:.1f}y"
    return f"{sign}{days:.1f}d"


_TIME_PREFIX = {"mean_time": "avg", "median_time": "med",
                "min_time": "min", "max_time": "max",
                "std_time": "sd", "p90_time": "p90", "p95_time": "p95",
                "total_time": "sum",
                "sojourn_mean_time": "soj avg",
                "sojourn_median_time": "soj med",
                "sojourn_min_time": "soj min",
                "sojourn_max_time": "soj max",
                "sojourn_std_time": "soj sd",
                "sojourn_p90_time": "soj p90",
                "sojourn_p95_time": "soj p95",
                "sojourn_total_time": "soj sum"}

_COST_PREFIX = {"cost_mean": "cost avg", "cost_median": "cost med",
                "cost_min": "cost min", "cost_max": "cost max",
                "cost_std": "cost sd", "cost_p90": "cost p90",
                "cost_p95": "cost p95", "cost_total": "cost sum"}


def _format_cost(value: Optional[float]) -> Optional[str]:
    if value is None or value != value:
        return None
    return f"{value:,.2f}"


def _branch_cost_text(metric: str, entry: Dict[str, Any]) -> str:
    """``310.00 per case`` / ``120.00 per round · 1.4 rounds`` /
    ``48,000.00 on the branch`` / ``9% of cost`` (:func:`_edge_text`
    marks a parallel branch ``∥`` once, so it is not read as an
    alternative)."""
    kind = entry.get("_cost_branch_kind")
    mark = ""
    if metric == "cost_branch_share":
        return f"{mark}{entry[metric] * 100:.0f}% of cost"
    if metric == "cost_branch_total":
        return f"{mark}{_format_cost(entry[metric])} on the branch"
    if kind == "loop":
        rounds = entry.get("_cost_branch_rounds")
        tail = f" · {rounds:.1f} rounds" if rounds else ""
        return f"{_format_cost(entry[metric])} per round{tail}"
    return f"{mark}{_format_cost(entry[metric])} per case"


def _traversal_percentage_text(entry: Dict[str, float]) -> Optional[str]:
    """``25% of 258`` — a share always carries the base it divides.

    A bare percentage is what made a silent skip read as ``100%``: the
    denominator was 4 observed handovers, not the 258 cases a reader
    assumes."""
    if "traversal_frequency" not in entry:
        return None
    total = entry.get("traversal_total")
    if not total:
        return None
    share = entry["traversal_frequency"] / total
    return f"{share * 100:.0f}% of {int(total)}"


def _node_text(entry: Dict[str, float],
               metrics: Sequence[str], working: bool = False) -> Optional[str]:
    parts: List[str] = []
    for m in metrics:
        if m == "traversal_frequency" and "traversal_frequency" in entry:
            parts.append(f"n={int(entry['traversal_frequency'])}")
        elif m == "frequency":
            parts.append(f"n={entry['frequency']}")
        elif m == "case_coverage":
            parts.append(f"{entry['case_coverage']} cases")
        elif m == "relative_frequency" and "relative_frequency" in entry:
            parts.append(f"{entry['relative_frequency'] * 100:.0f}%")
        elif m == "repeat_frequency" and "repeat_frequency" in entry:
            parts.append(f"rpt {int(entry['repeat_frequency'])}")
        elif m in _TIME_PREFIX and m in entry:
            text = _format_duration(entry.get(m), working)
            if text:
                parts.append(f"{_TIME_PREFIX[m]} {text}")
        elif m in _COST_PREFIX and m in entry:
            text = _format_cost(entry.get(m))
            if text:
                parts.append(f"{_COST_PREFIX[m]} {text}")
    return " · ".join(parts) or None


def _edge_text(entry: Dict[str, float], metrics: Sequence[str],
               percentage: Optional[float],
               working: bool = False) -> Optional[str]:
    parts: List[str] = []
    for m in metrics:
        if m == "traversal_frequency" and "traversal_frequency" in entry:
            parts.append(str(int(entry["traversal_frequency"])))
        elif m == "traversal_percentage":
            text = _traversal_percentage_text(entry)
            if text:
                parts.append(text)
        elif m == "frequency" and "frequency" in entry:
            parts.append(str(int(entry["frequency"])))
        elif m == "case_frequency" and "case_frequency" in entry:
            parts.append(f"{int(entry['case_frequency'])}c")
        elif m == "relative_frequency" and "relative_frequency" in entry:
            parts.append(f"{entry['relative_frequency'] * 100:.0f}%")
        elif m == "percentage" and percentage is not None:
            parts.append(f"{percentage * 100:.0f}%")
        elif m in COST_EDGE_METRICS and m in entry:
            parts.append(_branch_cost_text(m, entry))
        elif m in _TIME_PREFIX and m in entry:
            text = _format_duration(entry.get(m), working)
            if text:
                parts.append(f"{_TIME_PREFIX[m]} {text}")
    text = " · ".join(parts)
    if text and entry.get("_cost_branch_kind") == "parallel" and any(
            m in COST_EDGE_METRICS and m in entry for m in metrics):
        text = "∥ " + text
    return text or None


# ---------------------------------------------------------------------------
# Segment resolution
# ---------------------------------------------------------------------------

_ROUTING_TYPES = (UCM.EmptyPoint, UCM.DirectionArrow)


class _SegmentResolver:
    """Collects the activities reachable on each side of an arc.

    The walks are transparent to routing bends, empty points, joins
    (backward: **all** predecessor branches are explored), forks
    (forward: **all** outgoing branches are explored), and static
    single-binding stubs (the walk follows the plug-in binding into
    and out of the sub-map, so decomposed models get edge statistics
    across stub boundaries). Dynamic / multi-binding stubs stop that
    branch of the walk. The loop counters that scenario synthesis adds are
    walked through too.

    The result is a *set* of activities per side; the edge's
    statistics are the aggregate of the directly-follows pairs over
    the two sets — this is what lets an OR-fork that sits right after
    a join (the common case) still receive branch statistics."""

    def __init__(self, ucm: UCM) -> None:
        # The counters of a scenario model are steps no case performed.
        from .scenario_evidence import is_loop_control
        self._is_loop_control = is_loop_control
        # Plug-in boundary indexes: which binding a plug-in
        # StartPoint / EndPoint belongs to.
        self._start_binding: Dict[int, Any] = {}
        self._end_binding: Dict[int, Any] = {}
        for m in ucm.maps:
            for n in m.nodes:
                if not isinstance(n, UCM.Stub):
                    continue
                for b in n.bindings:
                    for ib in b.in_bindings:
                        if ib.start_point is not None:
                            self._start_binding[id(ib.start_point)] = b
                    for ob in b.out_bindings:
                        if ob.end_point is not None:
                            self._end_binding[id(ob.end_point)] = b

    @staticmethod
    def _static_binding(stub: "UCM.Stub"):
        if stub.dynamic or len(stub.bindings) != 1:
            return None
        return stub.bindings[0]

    def next_activities(self, arc: "UCM.NodeConnection") -> set:
        """Activities reachable forward of ``arc`` before any other
        activity is executed."""
        out: set = set()
        seen: set = set()
        stack = [arc.target]
        while stack:
            node = stack.pop()
            if id(node) in seen:
                continue
            seen.add(id(node))
            if (isinstance(node, UCM.RespRef)
                    and not self._is_loop_control(node)):
                out.add(node.resp_def.name if node.resp_def else node.name)
                continue
            if isinstance(node, UCM.Stub):
                binding = self._static_binding(node)
                if binding is not None and binding.in_bindings:
                    stack.append(binding.in_bindings[0].start_point)
                continue
            if isinstance(node, UCM.EndPoint):
                binding = self._end_binding.get(id(node))
                if binding is not None and len(binding.out_bindings) == 1:
                    exit_arc = binding.out_bindings[0].stub_exit
                    if exit_arc is not None:
                        stack.append(exit_arc.target)
                continue  # a real (root) end point
            # StartPoints reached forward only via stub-follow;
            # forks fan out; joins pass through.
            stack.extend(s.target for s in node.succ_connections)
        return out

    def prev_activities(self, arc: "UCM.NodeConnection") -> set:
        """Activities reachable backward of ``arc`` (symmetric)."""
        out: set = set()
        seen: set = set()
        stack = [arc.source]
        while stack:
            node = stack.pop()
            if id(node) in seen:
                continue
            seen.add(id(node))
            if (isinstance(node, UCM.RespRef)
                    and not self._is_loop_control(node)):
                out.add(node.resp_def.name if node.resp_def else node.name)
                continue
            if isinstance(node, UCM.Stub):
                binding = self._static_binding(node)
                if binding is not None and binding.out_bindings:
                    stack.append(binding.out_bindings[0].end_point)
                continue
            if isinstance(node, UCM.StartPoint):
                binding = self._start_binding.get(id(node))
                if binding is not None and len(binding.in_bindings) == 1:
                    entry_arc = binding.in_bindings[0].stub_entry
                    if entry_arc is not None:
                        stack.append(entry_arc.source)
                continue  # a real (root) start point
            # EndPoints reached backward only via stub-follow;
            # joins fan out; forks pass through.
            stack.extend(p.source for p in node.pred_connections)
        return out


def _aggregate_pair_stats(
    stats: PerformanceStats, prevs: set, nexts: set,
) -> Optional[Dict[str, float]]:
    """Combine the directly-follows statistics of every observed
    ``(prev, next)`` pair. Frequencies and totals add; the mean is
    frequency-weighted; the median is only kept when the segment is a
    single unambiguous pair (medians do not combine)."""
    keys = [(a, b) for a in sorted(prevs) for b in sorted(nexts)
            if (a, b) in stats.pairs]
    entries = [stats.pairs[k] for k in keys]
    if not entries:
        return None
    frequency = sum(e["frequency"] for e in entries)
    out: Dict[str, float] = {"frequency": frequency}
    # Times come from the occurrences that have one: a pair whose
    # successor had no valid start carries none (and its frequency
    # must not dilute the mean).
    timed = [(e, stats.pair_time_samples.get(k, e["frequency"]))
             for k, e in zip(keys, entries) if "mean_time" in e]
    timed = [(e, n) for e, n in timed if n > 0]
    if timed:
        samples = sum(n for _, n in timed)
        out.update({
            "mean_time": sum(e["mean_time"] * n for e, n in timed) / samples,
            "total_time": sum(e["total_time"] for e, _ in timed),
            # min and max combine across pairs; the distribution-shape
            # metrics (median, std, percentiles) do not.
            "min_time": min(e["min_time"] for e, _ in timed),
            "max_time": max(e["max_time"] for e, _ in timed),
        })
    if len(entries) == 1:
        # A single unambiguous pair — carry its exact statistics.
        e = entries[0]
        for k in ("median_time", "std_time", "p90_time", "p95_time",
                  "case_frequency", "relative_frequency"):
            if k in e:
                out[k] = e[k]
    return out


@dataclass
class PairsOnModel:
    """Where some activity pairs run on a drawn model (#350: one
    hand-over between two performers, shown on the Model view).

    Every element is keyed by ``id(element)`` of the :class:`UCM` it was
    computed on, ready for the classic renderer."""

    #: Arc → how many of the pairs' occurrences walk it: the sum, over the
    #: pairs ``(a, b)`` whose ``a`` reaches the arc and whose ``b`` it
    #: reaches through routing nodes only (the arc is on the segment from
    #: ``a`` to ``b``).
    arcs: Dict[int, int] = field(default_factory=dict)
    #: The arcs that carry the count on the picture: every highlighted arc
    #: but one that only continues the arc before it through a plain bend
    #: (an empty point or a direction arrow with one arc in and one out),
    #: whose count is that arc's.
    labelled: Set[int] = field(default_factory=set)
    #: The activities handing over and receiving (on a highlighted arc).
    activities: Set[int] = field(default_factory=set)
    #: Every node kept in view: the activities, the routing nodes and stubs
    #: on the highlighted arcs, and the stubs that lead to a map holding
    #: one (no count on those).
    nodes: Set[int] = field(default_factory=set)
    #: Indexes of the maps with a highlighted arc, in the model's order.
    maps: List[int] = field(default_factory=list)
    #: The pairs found on some arc, and those found on none (behind a
    #: dynamic stub, or no longer in the model), with their counts.
    placed: Dict[Tuple[str, str], int] = field(default_factory=dict)
    unplaced: Dict[Tuple[str, str], int] = field(default_factory=dict)

    @property
    def count(self) -> int:
        """The occurrences of the pairs placed on the model."""
        return sum(self.placed.values())


def _is_bend(node) -> bool:
    return (isinstance(node, _ROUTING_TYPES)
            and len(node.pred_connections) == 1
            and len(node.succ_connections) == 1)


def pairs_on_model(ucm: UCM, pairs) -> PairsOnModel:
    """The arcs, activities and maps of ``ucm`` that the activity pairs
    ``pairs`` (``{(activity, activity): count}``, as
    :attr:`pm4py_ucm.HandoverEdge.activity_pairs`) run on.

    An arc carries the pair ``(a, b)`` when ``a`` is among the activities
    just before it and ``b`` among those just after it, walking through
    routing nodes, forks, joins and static stubs as the edge statistics do
    (:class:`_SegmentResolver`): it is then on a segment of the model from
    ``a`` to ``b``. Each arc counts the occurrences of every pair it
    carries, so an arc shared by two pairs (the arc after a join both
    reach) shows their sum."""
    want = {(str(a), str(b)): int(n) for (a, b), n in dict(pairs).items()
            if n}
    out = PairsOnModel()
    if not want:
        return out
    resolver = _SegmentResolver(ucm)
    seen_pairs: Set[Tuple[str, str]] = set()
    for i, m in enumerate(ucm.maps):
        for c in m.connections:
            prevs = resolver.prev_activities(c)
            if not prevs:
                continue
            nexts = resolver.next_activities(c)
            on = [p for p in want if p[0] in prevs and p[1] in nexts]
            if not on:
                continue
            seen_pairs.update(on)
            out.arcs[id(c)] = sum(want[p] for p in on)
            if not _is_bend(c.source):
                out.labelled.add(id(c))
            for node in (c.source, c.target):
                out.nodes.add(id(node))
                if isinstance(node, UCM.RespRef):
                    out.activities.add(id(node))
            if i not in out.maps:
                out.maps.append(i)
    out.placed = {p: n for p, n in want.items() if p in seen_pairs}
    out.unplaced = {p: n for p, n in want.items() if p not in seen_pairs}
    # The stubs that lead to a map with a highlighted arc, up to the root,
    # so the way down to it stays in view.
    lit = {id(ucm.maps[i]) for i in out.maps}
    grew = True
    while grew:
        grew = False
        for m in ucm.maps:
            for n in m.nodes:
                if (isinstance(n, UCM.Stub) and id(n) not in out.nodes
                        and any(id(b.plugin) in lit for b in n.bindings)):
                    out.nodes.add(id(n))
                    if id(m) not in lit:
                        lit.add(id(m))
                        grew = True
    return out


# ---------------------------------------------------------------------------
# Annotation
# ---------------------------------------------------------------------------

def _is_perf_metadata(name: str) -> bool:
    return (name == PERF_KEY or name.startswith(PERF_KEY + "_")
            or name.startswith("perf_"))


def _strip_perf(maps) -> None:
    for m in maps:
        for n in m.nodes:
            n._metadata = [md for md in n.metadata
                           if not _is_perf_metadata(md.name)]
        for c in m.connections:
            c._metadata = [md for md in c.metadata
                           if not _is_perf_metadata(md.name)]
        for cr in getattr(m, "cont_refs", []):
            cr._metadata = [md for md in cr.metadata
                            if not _is_perf_metadata(md.name)]


def _share_text(part: float, whole: float, decimals: int = 0) -> str:
    """``part / whole`` as a percentage with ``decimals`` places, where a
    non-zero share that would print as zero reads ``<1%`` / ``<0.1%``:
    something that happened never reads as 0%. (Python rounds half to
    even, so exactly 0.5% would print as "0%" without this.)"""
    share = part / whole * 100 if whole else 0.0
    text = f"{share:.{decimals}f}%"
    if share > 0 and float(text[:-1]) == 0:
        return f"<{10 ** -decimals:g}%"
    return text


def _performer_lines(dist: Dict[str, int]) -> Tuple[Optional[str], Optional[str]]:
    """``("Claims Manager 51% (1,975 of 3,867)", "3 others: Funding Officer
    30%, System 12%, Ann 7%")`` from an activity's performer distribution
    (most frequent first); the second is ``None`` for a single performer,
    and names at most three of the others."""
    if not dist:
        return None, None
    total = sum(dist.values())
    items = list(dist.items())

    def pct(c: int) -> str:
        return _share_text(c, total)

    top, n = items[0]
    first = f"{top} {pct(n)} ({n:,} of {total:,})" if total else top
    others = items[1:]
    if not others:
        return first, None
    named = ", ".join(f"{p} {pct(c)}" for p, c in others[:3])
    if len(others) > 3:
        named += f", +{len(others) - 3} more"
    word = "other" if len(others) == 1 else "others"
    return first, f"{len(others)} {word}: {named}"


def _annotate_performers(target_maps, stats: "PerformanceStats") -> None:
    """The performer lines on every RespRef, and a component's part in the
    log on every ComponentRef that stands for a performer — as
    ``perf_*`` metadata, like every other number the hover text reads."""
    if not stats.performers_by_activity:
        return
    owned: Dict[str, set] = {}
    for m in target_maps:
        for n in m.nodes:
            if not isinstance(n, UCM.RespRef) or n.resp_def is None:
                continue
            dist = stats.performers_by_activity.get(n.resp_def.name)
            first, others = _performer_lines(dist or {})
            if first:
                n.add_metadata("perf_performer", first)
            if others:
                n.add_metadata("perf_other_performers", others)
            cr = getattr(n, "cont_ref", None)
            if cr is not None and getattr(cr, "cont_def", None) is not None:
                owned.setdefault(cr.cont_def.name, set()).add(n.resp_def.name)
    total_events = stats.n_events or 0
    total_cost = sum((p["cost"] or 0.0) for p in stats.performers.values())
    for m in target_maps:
        for cr in getattr(m, "cont_refs", []):
            name = cr.cont_def.name if getattr(cr, "cont_def", None) else cr.name
            p = stats.performers.get(name)
            if not p:
                continue
            share = (f" ({_share_text(p['events'], total_events, 1)} of the "
                     f"log's events)" if total_events else "")
            cr.add_metadata("perf_events", f"{p['events']:,}{share}")
            cases_share = (f" ({_share_text(p['cases'], stats.total_cases)})"
                           if stats.total_cases else "")
            cr.add_metadata("perf_cases", f"{p['cases']:,} cases{cases_share}")
            own = owned.get(name, set())
            elsewhere = [a for a in p["activities"] if a not in own]
            text = f"owns {len(own)} activit{'y' if len(own) == 1 else 'ies'}"
            if elsewhere:
                text += (f" · also performs {len(elsewhere)} other"
                         f"{'' if len(elsewhere) == 1 else 's'}"
                         f" ({', '.join(elsewhere[:3])}"
                         f"{', …' if len(elsewhere) > 3 else ''})")
            cr.add_metadata("perf_activities", text)
            if p["cost"] is not None:
                cost_share = (f" ({_share_text(p['cost'], total_cost, 1)} of the "
                              f"log's cost)" if total_cost else "")
                cr.add_metadata("perf_cost", f"{_format_cost(p['cost'])}{cost_share}")


def _metric_value(metric: str, entry: Dict[str, float],
                  percentage: Optional[float] = None,
                  working: bool = False) -> Optional[str]:
    """One metric as a human-readable metadata value."""
    if metric in ("frequency", "case_coverage", "repeat_frequency",
                  "case_frequency", "traversal_frequency") and metric in entry:
        return str(int(entry[metric]))
    if metric == "traversal_percentage":
        return _traversal_percentage_text(entry)
    if metric == "relative_frequency" and "relative_frequency" in entry:
        return f"{entry['relative_frequency'] * 100:.1f}%"
    if metric == "percentage":
        return f"{percentage * 100:.0f}%" if percentage is not None else None
    if metric in _TIME_PREFIX and metric in entry:
        return _format_duration(entry.get(metric), working)
    if metric in _COST_PREFIX and metric in entry:
        return _format_cost(entry.get(metric))
    if metric == "cost_branch_share" and metric in entry:
        return f"{entry[metric] * 100:.1f}%"
    if metric in ("cost_branch_case", "cost_branch_total") and metric in entry:
        return _format_cost(entry.get(metric))
    return None


class _TraversalIndex:
    """Resolves replay-based counts onto UCM elements.

    Every node and connection the process-tree converter emits records
    the ``id()`` of the subtree it came from; the counts are keyed by
    that subtree's stable integer id. This class joins the two. It is
    inert (every lookup returns ``None``) when either half is missing,
    which is what keeps the traversal metrics purely additive.
    """

    def __init__(self, stats: Optional["TraversalStats"], tree) -> None:
        self._stats = stats
        self._node_ids: Dict[int, int] = {}
        if stats is not None and tree is not None:
            from .discovery.variants.choice_signature import assign_node_ids
            self._node_ids = assign_node_ids(tree)

    @property
    def active(self) -> bool:
        return bool(self._node_ids) and self._stats is not None

    def count(self, element) -> Optional[int]:
        """Traversals of the tree node ``element`` was built from."""
        if not self.active:
            return None
        # A missing or unknown id is a miss, not an error.
        py_id: Any = getattr(element, "_tree_python_id", None)
        nid = self._node_ids.get(py_id)
        if nid is None:
            return None
        # self.active: the stats are there
        return cast("TraversalStats", self._stats).node_counts.get(nid)

    def augment(self, entry: Dict[str, float], element,
                total: Optional[int] = None) -> Dict[str, float]:
        """Return ``entry`` plus this element's traversal count.

        ``total`` is the denominator a share is taken of — the fork's own
        traversals for a branch arc. The input is never mutated: entries
        come from the shared statistics and are reused across elements.
        """
        value = self.count(element)
        if value is None:
            return entry
        out = dict(entry)
        out["traversal_frequency"] = value
        if total:
            out["traversal_total"] = total
        return out


class _BranchCostIndex:
    """Prices the branches of the model (issue #175): the cost of the work
    on each branch of a choice, a parallel fork or a loop's redo path.

    A branch is a child subtree of the fork's tree node; its cost is the
    cost of the log's events of the activities in it (an activity that
    appears at several leaves is shared out by their traversal counts).
    The cases that took it, and a loop's rounds, come from the replay.
    Inert without traversal, tree or costs."""

    def __init__(self, stats: "PerformanceStats",
                 traversal: Optional["TraversalStats"], tree) -> None:
        self._ok = False
        if traversal is None or tree is None:
            return
        costs = cast(Dict[str, float],  # the Nones are filtered out
                     {a: e.get("cost_total")
                      for a, e in stats.activity.items()
                      if e.get("cost_total") is not None})
        if not costs:
            return
        from .discovery.variants.choice_signature import assign_node_ids
        self._ids = assign_node_ids(tree)
        self._t = traversal
        self._by_py: Dict[int, Any] = {}
        self._parent: Dict[int, Any] = {}
        leaves: Dict[str, List[Any]] = {}
        stack = [tree]
        while stack:
            node = stack.pop()
            self._by_py[id(node)] = node
            kids = list(getattr(node, "children", None) or [])
            for k in kids:
                self._parent[id(k)] = node
                stack.append(k)
            label = getattr(node, "label", None)
            if not kids and label is not None:
                leaves.setdefault(str(label), []).append(node)
        # Each leaf's share of its activity's cost.
        self._leaf_cost: Dict[int, float] = {}
        for label, nodes in leaves.items():
            total = costs.get(label)
            if total is None:
                continue
            # an unknown subtree (id None) counts 0
            counts = [traversal.node_counts.get(cast(Any, self._ids.get(id(n))),
                                                0)
                      for n in nodes]
            denom = sum(counts)
            for n, c in zip(nodes, counts):
                self._leaf_cost[id(n)] = (
                    total * c / denom if denom else total / len(nodes))
        self._total = float(sum(costs.values()))
        # Zero is an observed cost (metrics §11.1): a free branch still has
        # a total and a per-case cost of 0. Only the share needs a positive
        # whole, so only it is left out of a log that cost nothing.
        self._ok = True
        self._cache: Dict[int, float] = {}

    def _cost(self, node) -> float:
        key = id(node)
        if key not in self._cache:
            kids = list(getattr(node, "children", None) or [])
            self._cache[key] = (sum(self._cost(k) for k in kids) if kids
                                else self._leaf_cost.get(key, 0.0))
        return self._cache[key]

    def entry(self, connection) -> Optional[Dict[str, Any]]:
        """The branch-cost fields of an arc leaving a fork, or None."""
        if not self._ok:
            return None
        fork_py: Any = getattr(connection.source, "_tree_python_id", None)
        node_py: Any = getattr(connection, "_tree_python_id", None)
        fork = self._by_py.get(fork_py)
        node = self._by_py.get(node_py)
        if fork is None or node is None or node is fork:
            return None
        # Climb from the arc's own subtree to the fork's child.
        while id(node) in self._parent and self._parent[id(node)] is not fork:
            node = self._parent[id(node)]
        if self._parent.get(id(node)) is not fork:
            return None
        op = _tree_op(fork)
        kids = list(cast(Any, fork).children)  # fork is not None (above)
        nid: Any = self._ids.get(id(node))   # None: no counts below
        cases = self._t.node_cases.get(nid) or 0
        walks = self._t.node_counts.get(nid) or 0
        cost = self._cost(node)
        out: Dict[str, Any] = {"cost_branch_total": cost}
        if self._total > 0:
            out["cost_branch_share"] = cost / self._total
        if op == "*":
            if kids.index(node) != 1 or not walks:
                return None
            out["_cost_branch_kind"] = "loop"
            out["cost_branch_case"] = cost / walks
            out["_cost_branch_rounds"] = walks / cases if cases else None
        else:
            if not cases:
                return None
            out["_cost_branch_kind"] = ("parallel" if op in ("+", "o")
                                        else "choice")
            out["cost_branch_case"] = cost / cases
        return out


def _tree_op(node) -> Optional[str]:
    op = getattr(node, "operator", None)
    return getattr(op, "value", op) if op is not None else None


def _add_metric_metadata(element, metrics: Sequence[str],
                         entry: Dict[str, float],
                         percentage: Optional[float] = None,
                         working: bool = False) -> None:
    """Every available metric as its own ``perf_<metric>`` metadata
    entry — one per line in jUCMNav's properties view."""
    for metric in metrics:
        value = _metric_value(metric, entry, percentage, working)
        if value is not None:
            element.add_metadata(f"perf_{metric}", value)


def annotate_performance(
    ucm: UCM,
    log=None,
    node_metrics: Sequence[str] = ("frequency",),
    edge_metrics: Sequence[str] = ("frequency",),
    stats: Optional[PerformanceStats] = None,
    parameters: Optional[Dict[str, Any]] = None,
    maps: Optional[Sequence["UCM.UCMmap"]] = None,
    traversal: Optional["TraversalStats"] = None,
    tree=None,
) -> UCM:
    """Attach performance overlay metadata to ``ucm`` from ``log``.

    ``node_metrics`` / ``edge_metrics`` pick what is shown (up to two
    each keeps the diagram readable — see :data:`NODE_METRICS` /
    :data:`EDGE_METRICS`; pass empty sequences to disable a layer).

    ``traversal`` (a :class:`~pm4py_ucm.algo.traversal.TraversalStats`)
    together with the ``tree`` the model was built from enables the
    :data:`TRAVERSAL_METRICS` — replay-based counts that conserve across
    the model, and the only ones that can measure a silent skip. Both
    are needed: the counts are keyed by process-tree node, and ``tree``
    resolves the provenance each UCM element carries. Without them those
    metrics are simply absent and everything else is unchanged.

    Two metadata layers are attached to RespRefs and connections:

    * ``perf_<metric>`` — **every** available metric, one entry per
      line, independent of the display selection; the ``.jucm``
      exporter writes them so jUCMNav's properties view lists them
      line by line;
    * ``_perf`` — the display string for the *selected* metrics,
      rendered by the classic visualizer as a small gray annotation
      under activity names and on edges.

    ``maps`` restricts annotation (and the replace-on-reannotate
    stripping) to a subset of the model's maps — used by the family
    assemblers, where different maps carry statistics from different
    sub-logs. Re-annotating replaces any previous overlay on the
    touched maps. Returns ``ucm``."""
    for metric in node_metrics:
        if metric not in NODE_METRICS:
            raise ValueError(f"Unknown node metric {metric!r}; "
                             f"expected one of {NODE_METRICS}")
    for metric in edge_metrics:
        if metric not in EDGE_METRICS:
            raise ValueError(f"Unknown edge metric {metric!r}; "
                             f"expected one of {EDGE_METRICS}")

    if stats is None:
        if log is None:
            raise ValueError("annotate_performance needs a log or stats")
        params = dict(parameters or {})
        stats = compute_performance_stats(
            log,
            case_id_col=params.get("case_id_col", "case:concept:name"),
            activity_col=params.get("activity_col", "concept:name"),
            timestamp_col=params.get("timestamp_col", "time:timestamp"),
            start_timestamp_col=params.get(
                "start_timestamp_col", "start_timestamp"),
            cost_columns=params.get("cost_columns"),
            resource_attribute=params.get("resource_attribute"),
            calendar=params.get("calendar"),
        )
    working = stats.clock == "working"

    target_maps = list(maps) if maps is not None else list(ucm.maps)
    _strip_perf(target_maps)
    resolver = _SegmentResolver(ucm)
    traversals = _TraversalIndex(traversal, tree)
    branch_costs = _BranchCostIndex(stats, traversal, tree)
    _annotate_performers(target_maps, stats)

    for m in target_maps:
        for n in m.nodes:
            if not isinstance(n, UCM.RespRef) or n.resp_def is None:
                continue
            entry = stats.activity.get(n.resp_def.name)
            if not entry:
                continue
            entry = traversals.augment(entry, n)
            # Every available metric as its own metadata line; the
            # display overlay carries only the selected ones.
            _add_metric_metadata(n, NODE_METRICS, entry, working=working)
            if node_metrics:
                text = _node_text(entry, node_metrics, working)
                if text:
                    n.add_metadata(PERF_KEY, text)

        for c in m.connections:
            # One annotation per segment: on its first arc. jUCMNav's
            # metamodel has no metadata on connections, so the edge
            # annotation lives on the arc's SOURCE node under a
            # branch-indexed key (``_perf_branch<i>`` for the i-th
            # outgoing arc) — the visualizer and the .jucm round-trip
            # both read it from there.
            if isinstance(c.source, _ROUTING_TYPES):
                continue
            prevs = resolver.prev_activities(c)
            entry = _aggregate_pair_stats(
                stats, prevs, resolver.next_activities(c),
            ) if prevs else None
            bc = (branch_costs.entry(c)
                  if isinstance(c.source, (UCM.OrFork, UCM.AndFork))
                  else None)
            if entry is None and bc is not None:
                entry = {}
            if entry is None:
                # No directly-follows evidence for this arc. Replay still
                # has something to say — indeed this is exactly the case
                # that matters most, since a silent skip produces no
                # directly-follows pair at all and so used to be left
                # blank. Carry on with an empty entry when a traversal
                # count is available, and skip as before when not.
                if traversals.count(c) is None:
                    continue
                entry = {}
            percentage = None
            if isinstance(c.source, UCM.OrFork):
                total: float = 0
                for sibling in c.source.succ_connections:
                    s_entry = _aggregate_pair_stats(
                        stats, prevs, resolver.next_activities(sibling),
                    )
                    if s_entry:
                        total += s_entry["frequency"]
                if total and "frequency" in entry:
                    percentage = entry["frequency"] / total
            elif isinstance(c.source, UCM.AndFork):
                # Every case reaching an AND-fork traverses EVERY branch, so a
                # branch's traversal frequency is the fork's *inflow*, not this
                # branch's own directly-follows count — which only reflects
                # which branch happened to interleave first (so the counts split
                # the inflow, e.g. 8 + 197 = 205, and contradict the branch
                # activities' frequencies). The inflow is that sum over the
                # branches; each branch's count of distinct cases likewise sums
                # (a case appears in exactly one branch's directly-follows pair
                # — whichever it ran first). Overriding only the counts leaves
                # the branch's own waiting-time stats intact.
                inflow_f: float = 0
                inflow_c: float = 0
                cases_known = True
                for sibling in c.source.succ_connections:
                    s_entry = _aggregate_pair_stats(
                        stats, prevs, resolver.next_activities(sibling),
                    )
                    if s_entry:
                        inflow_f += s_entry["frequency"]
                        if "case_frequency" in s_entry:
                            inflow_c += s_entry["case_frequency"]
                        else:
                            # A multi-pair sibling has no case count
                            # (§3.2), so the inflow's cannot be summed.
                            cases_known = False
                if inflow_f:
                    entry = dict(entry)
                    entry["frequency"] = inflow_f
                    if "case_frequency" in entry:
                        if cases_known:
                            entry["case_frequency"] = inflow_c
                        else:
                            del entry["case_frequency"]
            # A branch's share is taken of its fork's own traversals, so
            # the branches of one choice always sum to 100 %.
            entry = traversals.augment(
                entry, c,
                total=(traversals.count(c.source)
                       if isinstance(c.source, UCM.OrFork) else None),
            )
            if bc:
                entry = {**entry, **bc}
            try:
                branch = c.source.succ_connections.index(c)
            except ValueError:
                continue
            for metric in EDGE_METRICS:
                value = _metric_value(metric, entry, percentage, working)
                if value is not None:
                    c.source.add_metadata(
                        f"perf_branch{branch}_{metric}", value,
                    )
            if edge_metrics:
                text = _edge_text(entry, edge_metrics, percentage, working)
                if text:
                    c.source.add_metadata(
                        f"{PERF_KEY}_branch{branch}", text,
                    )
    return ucm
