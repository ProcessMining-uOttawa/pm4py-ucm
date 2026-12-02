"""When a case starts, and how long it lasts — defined once.

**Case duration is earliest start to latest completion.** On an interval
log (one carrying a start-timestamp column) a case starts at the earliest
moment any of its events started, so the first activity's own duration is
part of the case. On a single-timestamp log an event starts when it
completes, and the definition reduces to first event to last event.

An event whose start timestamp is missing, does not parse, or lies after
its own completion counts from its completion: a broken start must neither
stretch a case nor drop it.

Three callers share this definition and must keep agreeing:

* the family statistics (:mod:`pm4py_ucm.algo.discovery.families.stats`)
  and the partition advisor
  (:mod:`pm4py_ucm.algo.discovery.families.advisor`), through
  :func:`case_durations`;
* the dashboards' fact table
  (:func:`pm4py_ucm.algo.dashboards.contract.build_fact_table`), which
  applies the same rule to the integer epoch seconds it stores, because the
  case start is also the origin of its delta encoding. Its ``duration``
  metric can therefore differ from :func:`case_durations` by the rounding of
  two timestamps to the second, and by nothing else.

``tests/test_metric_validation.py`` holds the three to one another.
"""
from __future__ import annotations

from typing import Optional

__all__ = ["case_durations", "case_bounds", "filter_time_window", "TIME_MODES",
           "endpoint_activities"]


def case_durations(
    log_df,
    case_id_col: str = "case:concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: Optional[str] = "start_timestamp",
    *,
    case=None,
):
    """Per-case duration in **seconds**: earliest start to latest
    completion (see the module docstring).

    Returns a ``pandas.Series`` indexed by case id, in order of first
    appearance. A case none of whose completion timestamps parse has
    ``NaN``.

    ``start_timestamp_col`` may be ``None`` or absent from ``log_df``: the
    log is then a single-timestamp one. ``case`` overrides the grouping key
    (a Series aligned with ``log_df``), for a caller that normalises case
    ids.
    """
    first, last = case_bounds(log_df, case_id_col, timestamp_col,
                              start_timestamp_col, case=case)
    return (last - first).dt.total_seconds()


def case_bounds(
    log_df,
    case_id_col: str = "case:concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: Optional[str] = "start_timestamp",
    *,
    case=None,
):
    """Per-case ``(start, end)`` as two UTC ``pandas.Series`` indexed by case
    id: the earliest start and the latest completion (see the module
    docstring), the two ends :func:`case_durations` subtracts."""
    import pandas as pd

    end = pd.to_datetime(log_df[timestamp_col], utc=True, errors="coerce")
    begin = end
    if start_timestamp_col and start_timestamp_col in log_df.columns:
        start = pd.to_datetime(
            log_df[start_timestamp_col], utc=True, errors="coerce")
        # NaT fails the comparison, so a missing start falls back as well.
        begin = start.where(start <= end, end)
    key = log_df[case_id_col] if case is None else case
    return (begin.groupby(key, sort=False).min(),
            end.groupby(key, sort=False).max())


#: The ways a case can count as "in" a time window, by the identifier a
#: filter spec stores. The first two and the last are pm4py's own modes of
#: ``filter_time_range``; the started / completed ones select on a case's
#: start or end as :func:`case_bounds` defines them.
TIME_MODES = (
    "traces_contained",      # starts and ends inside
    "traces_intersecting",   # any overlap
    "case_started",          # first event inside, may end after
    "case_completed",        # last event inside, may start before (the
                             # last RECORDED event: not proof it finished)
    "events",                # trim: keep only the events inside
)


def filter_time_window(log_df, time_from, time_to,
                       mode: str = "traces_intersecting", *,
                       case_id_col: str = "case:concept:name",
                       timestamp_col: str = "time:timestamp",
                       start_timestamp_col: Optional[str] = "start_timestamp"):
    """Keep the part of ``log_df`` inside ``[time_from, time_to]``.

    ``time_from`` / ``time_to`` are ``"%Y-%m-%d %H:%M:%S"`` strings (read as
    UTC) or ``None`` for the log's own first / last timestamp. ``mode`` is
    one of :data:`TIME_MODES`.
    """
    import pandas as pd
    import pm4py

    if mode not in TIME_MODES:
        raise ValueError(f"unknown time-window mode {mode!r}; "
                         f"expected one of {', '.join(TIME_MODES)}")
    ts = pd.to_datetime(log_df[timestamp_col], utc=True, errors="coerce")
    lo = time_from or ts.min().strftime("%Y-%m-%d %H:%M:%S")
    hi = time_to or ts.max().strftime("%Y-%m-%d %H:%M:%S")
    if mode in ("traces_contained", "traces_intersecting", "events"):
        return pm4py.filter_time_range(log_df, lo, hi, mode=mode,
                                       timestamp_key=timestamp_col,
                                       case_id_key=case_id_col)
    lo_t, hi_t = pd.Timestamp(lo, tz="UTC"), pd.Timestamp(hi, tz="UTC")
    first, last = case_bounds(log_df, case_id_col, timestamp_col,
                              start_timestamp_col)
    pick = first if mode == "case_started" else last
    keep = pick.index[(pick >= lo_t) & (pick <= hi_t)]
    return log_df[log_df[case_id_col].isin(set(keep))]


def endpoint_activities(
    log_df,
    last: bool = False,
    case_id_col: str = "case:concept:name",
    activity_col: str = "concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: Optional[str] = "start_timestamp",
):
    """How many cases start (``last`` False) or end (``last`` True) with
    each activity: a ``pandas.Series`` of case counts, most frequent first.

    A case starts with the activity (or activities, on a tie) at its
    earliest start and ends with the one(s) at its latest completion — the
    rule of :func:`case_bounds`, and of the ƒ ``starts_with`` /
    ``ends_with`` functions. A case whose first instant is shared by two
    activities counts for both, so the counts can sum to more than the
    number of cases.
    """
    at = log_df[_endpoint_mask(log_df, last, case_id_col, timestamp_col,
                               start_timestamp_col).to_numpy()]
    return (at.drop_duplicates([case_id_col, activity_col])[activity_col]
            .value_counts())


def _endpoint_mask(log_df, last, case_id_col="case:concept:name",
                   timestamp_col="time:timestamp",
                   start_timestamp_col="start_timestamp"):
    """Boolean Series: the events at their case's earliest start
    (``last`` False) or latest completion (``last`` True), ties included."""
    import pandas as pd

    end = pd.to_datetime(log_df[timestamp_col], utc=True, errors="coerce")
    when = end
    if not last and start_timestamp_col and start_timestamp_col in log_df.columns:
        start = pd.to_datetime(
            log_df[start_timestamp_col], utc=True, errors="coerce")
        when = start.where(start <= end, end)
    edge = when.groupby(log_df[case_id_col]).transform(
        "max" if last else "min")
    return when == edge
