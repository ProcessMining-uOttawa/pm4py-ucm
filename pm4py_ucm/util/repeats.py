"""Collapse repeated events (#184): runs of the same activity in a case.

Many logs record the same activity several times in a row for reasons that
are not process behaviour: a form saved three times, a status written on
every poll, a double click logged twice within a second. In a mined UCM
these become self-loops on responsibilities and inflate the frequencies and
the rework figures (``repeat_frequency``, the dashboards' ``actRework``).

A **run** is a maximal sequence of consecutive events of one activity in a
case (in timestamp order). An event continues the run of the event before
it when

* both have the same activity, and that activity is in scope
  (``activities``; ``None`` = every activity);
* it does not overlap the previous one: on an interval log (a
  ``start_timestamp`` column), an event that starts before the previous one
  completes is concurrency, not a repeat;
* when ``within`` is given, the gap from the previous event's completion to
  this event's start (its timestamp on an atomic log) is at most ``within``
  seconds — so real rework hours later is kept.

Each run is then collapsed to one event: its ``"first"``, its ``"last"``,
or a ``"merge"`` — the first event's row (its resource and attributes),
starting when the first started and completing when the last completed,
with the columns named in ``agg`` aggregated over the run (``"sum"`` for
cost columns, typically). On a log without start timestamps a merged event
has the last event's timestamp: there is no column to hold the span.

Everything is vectorised (run ids from a shifted comparison and a cumulative
sum, one ``groupby`` per aggregated column), never a loop over cases.

Idea credited to the authors of logprep4pm (``keepFirstEvent``,
``keepLastEvent``, ``MergeSameEventRows``,
``deleteDuplicateEventRowsDelta``).
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional

__all__ = ["collapse_repeats", "repeat_summary", "KEEP_MODES"]

_CASE, _ACT, _TS, _START = ("case:concept:name", "concept:name",
                            "time:timestamp", "start_timestamp")

#: The ``keep`` values, with a short gloss each.
KEEP_MODES = {
    "first": "keep the first event of each run",
    "last": "keep the last event of each run",
    "merge": "merge each run into one event spanning it",
}

_AGGS = ("sum", "first", "last", "min", "max", "mean")


def _runs(log_df, activities, within, case_id_col, activity_col,
          timestamp_col, start_timestamp_col):
    """``(order, run)``: the row positions in case/timestamp order, and the
    run id of each of those rows (consecutive integers from 0)."""
    import numpy as np
    import pandas as pd

    n = len(log_df)
    if n == 0:
        return np.arange(0), np.arange(0)

    def _ns(col):
        """Nanoseconds since the epoch (UTC for a naive column) and the
        missing-value mask, whatever the column's dtype or time zone."""
        t = pd.to_datetime(log_df[col].reset_index(drop=True), utc=True)
        miss = t.isna().to_numpy()
        # Explicit unit: pandas may hold the column in us or s, not ns.
        t = t.fillna(pd.Timestamp(0, tz="UTC")).astype("datetime64[ns, UTC]")
        return t.astype("int64").to_numpy(), miss

    done, _ = _ns(timestamp_col)
    # Stable: events with the same timestamp keep their order in the log.
    keys = pd.DataFrame({"c": log_df[case_id_col].to_numpy(), "t": done,
                         "i": np.arange(n)})
    keys = keys.sort_values(["c", "t", "i"], kind="stable")
    order = keys["i"].to_numpy()
    case = keys["c"].to_numpy()
    act = log_df[activity_col].to_numpy()[order]
    done = done[order]
    has_start = (start_timestamp_col is not None
                 and start_timestamp_col in log_df.columns)
    if has_start:
        begin, miss = _ns(start_timestamp_col)
        begin, miss = begin[order], miss[order]
        # A missing start is an instantaneous event.
        begin = np.where(miss, done, begin)
    else:
        begin = done

    cont = np.zeros(n, dtype=bool)
    cont[1:] = (case[1:] == case[:-1]) & (act[1:] == act[:-1])
    if activities is not None:
        scope = set(activities)
        cont &= pd.Series(act).isin(scope).to_numpy()
    if has_start:
        cont[1:] &= begin[1:] >= done[:-1]           # no overlap
    if within is not None:
        gap = np.zeros(n, dtype="float64")
        gap[1:] = (begin[1:] - done[:-1]) / 1e9
        cont &= gap <= float(within)
    run = np.cumsum(~cont) - 1
    return order, run


def collapse_repeats(log_df, activities: Optional[Iterable[str]] = None,
                     within: Optional[float] = None, keep: str = "first",
                     agg: Optional[Mapping[str, str]] = None, *,
                     case_id_col: str = _CASE, activity_col: str = _ACT,
                     timestamp_col: str = _TS,
                     start_timestamp_col: Optional[str] = _START):
    """Collapse every run of repeated events to one event.

    ``activities``: the activities whose runs collapse (``None`` = all).
    ``within``: the largest gap, in seconds, between two events of a run
    (``None`` = any gap). ``keep``: ``"first"``, ``"last"`` or ``"merge"``.
    ``agg``: for ``"merge"``, a column → ``"sum"`` / ``"first"`` /
    ``"last"`` / ``"min"`` / ``"max"`` / ``"mean"`` map; unlisted columns
    keep the first event's value. Rows keep their order in ``log_df``; the
    index of a kept row is that of the event it came from (the first of the
    run for a merge).
    """
    if keep not in KEEP_MODES:
        raise ValueError(f"keep must be one of {sorted(KEEP_MODES)}, "
                         f"not {keep!r}")
    for col, how in (agg or {}).items():
        if how not in _AGGS:
            raise ValueError(f"agg[{col!r}] must be one of {_AGGS}, "
                             f"not {how!r}")
    import numpy as np
    import pandas as pd

    order, run = _runs(log_df, activities, within, case_id_col, activity_col,
                       timestamp_col, start_timestamp_col)
    n = len(order)
    if n == 0 or run[-1] == n - 1:          # no run longer than one event
        return log_df
    first = np.ones(n, dtype=bool)
    first[1:] = run[1:] != run[:-1]
    last = np.ones(n, dtype=bool)
    last[:-1] = run[:-1] != run[1:]
    pick = last if keep == "last" else first
    kept_pos = np.sort(order[pick])          # positions in log_df's order
    out = log_df.iloc[kept_pos]
    if keep != "merge":
        return out

    out = out.copy()
    # The run of each row of ``log_df``, and of each kept row.
    run_of_pos = np.empty(n, dtype=run.dtype)
    run_of_pos[order] = run
    kept_runs = run_of_pos[kept_pos]

    def _per_run(col, how):
        v = log_df[col].reset_index(drop=True)
        if how in ("sum", "mean") and not pd.api.types.is_numeric_dtype(v):
            v = pd.to_numeric(v, errors="coerce")   # costs read as text
        s = v.groupby(run_of_pos)
        r = s.sum(min_count=1) if how == "sum" else getattr(s, how)()
        # A run of missing values stays missing under "sum" (not 0).
        # ``.array``: positional (``log_df`` may repeat index labels) and
        # dtype-preserving (a time zone survives).
        return r.reindex(kept_runs).array

    out[timestamp_col] = _per_run(timestamp_col, "max")
    if start_timestamp_col and start_timestamp_col in log_df.columns:
        out[start_timestamp_col] = _per_run(start_timestamp_col, "min")
    skip = {case_id_col, activity_col, timestamp_col, start_timestamp_col}
    for col, how in (agg or {}).items():
        if col in log_df.columns and col not in skip and how != "first":
            out[col] = _per_run(col, how)
    return out


def repeat_summary(log_df, activities: Optional[Iterable[str]] = None,
                   within: Optional[float] = None, *,
                   case_id_col: str = _CASE, activity_col: str = _ACT,
                   timestamp_col: str = _TS,
                   start_timestamp_col: Optional[str] = _START):
    """What :func:`collapse_repeats` would remove, per activity: a
    ``DataFrame`` indexed by activity with ``runs`` (runs of two or more
    events), ``events_removed`` and ``cases``, most events removed first.
    Empty when nothing repeats. ``.attrs["cases"]`` holds the number of
    distinct cases affected (a case can repeat several activities)."""
    import numpy as np
    import pandas as pd

    order, run = _runs(log_df, activities, within, case_id_col, activity_col,
                       timestamp_col, start_timestamp_col)
    cols = ["runs", "events_removed", "cases"]
    if len(order) == 0:
        out = pd.DataFrame(columns=cols)
        out.attrs["cases"] = 0
        return out
    extra = np.zeros(len(order), dtype=bool)
    extra[1:] = run[1:] == run[:-1]            # an event that continues a run
    if not extra.any():
        out = pd.DataFrame(columns=cols)
        out.attrs["cases"] = 0
        return out
    ev = pd.DataFrame({
        "act": log_df[activity_col].to_numpy()[order][extra],
        "case": log_df[case_id_col].to_numpy()[order][extra],
        "run": run[extra]})
    g = ev.groupby("act", sort=False)
    out = pd.DataFrame({"runs": g["run"].nunique(),
                        "events_removed": g.size(),
                        "cases": g["case"].nunique()})
    out = out.sort_values(["events_removed", "runs"], ascending=False,
                          kind="stable")
    out.index.name = activity_col
    out.attrs["cases"] = int(ev["case"].nunique())
    return out
