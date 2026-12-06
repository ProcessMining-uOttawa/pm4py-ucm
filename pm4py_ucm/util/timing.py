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


# ---------------------------------------------------------------------------
# Working hours (issue #175, stage 1): the simple preset of the cost model.
# Stage 2's business calendar (holidays, several ranges a day, per-role
# calendars) will replace this with a richer object behind the same
# function, ``worked_seconds``.
# ---------------------------------------------------------------------------

_DAY_S = 86400
#: Weekday names, Monday first (``datetime.weekday()`` order).
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _clock_seconds(text) -> int:
    """``"09:00"`` / ``"17:30"`` / ``"24:00"`` → seconds since midnight."""
    s = str(text).strip()
    parts = s.split(":")
    if not 1 <= len(parts) <= 2:
        raise ValueError(f"not a time of day: {text!r} (use HH:MM)")
    h = int(parts[0])
    m = int(parts[1]) if len(parts) == 2 else 0
    if not (0 <= h <= 24 and 0 <= m < 60) or (h == 24 and m):
        raise ValueError(f"not a time of day: {text!r} (use HH:MM)")
    return h * 3600 + m * 60


class WorkingHours:
    """One working window a day on chosen weekdays — the cost model's
    simple preset (Monday to Friday, 09:00–17:00 by default).

    Times are read on the log's own clock: a time-zone-aware timestamp is
    first converted to ``timezone`` when one is given (an IANA name such as
    ``"Australia/Sydney"``), else to UTC; a naive timestamp is taken as it
    is. No holidays, one window a day: the business calendar of stage 2
    adds those.
    """

    __slots__ = ("days", "start", "end", "timezone")

    def __init__(self, days=(0, 1, 2, 3, 4), start: str = "09:00",
                 end: str = "17:00", timezone: Optional[str] = None):
        ds = sorted({int(d) for d in days})
        if not ds or any(d < 0 or d > 6 for d in ds):
            raise ValueError("working days must be a non-empty subset of "
                             "0 (Monday) … 6 (Sunday)")
        a, b = _clock_seconds(start), _clock_seconds(end)
        if b <= a:
            raise ValueError(f"the working day must end after it starts "
                             f"({start}–{end}); overnight shifts come with "
                             f"the business calendar")
        self.days = tuple(ds)
        self.start = f"{a // 3600:02d}:{a % 3600 // 60:02d}"
        self.end = f"{b // 3600:02d}:{b % 3600 // 60:02d}"
        self.timezone = timezone or None

    # -- plain data ---------------------------------------------------------
    def to_dict(self) -> dict:
        return {"days": list(self.days), "start": self.start, "end": self.end,
                "timezone": self.timezone}

    @classmethod
    def from_dict(cls, d) -> "WorkingHours":
        d = dict(d or {})
        return cls(d.get("days", (0, 1, 2, 3, 4)), d.get("start", "09:00"),
                   d.get("end", "17:00"), d.get("timezone"))

    def __eq__(self, other):
        return (isinstance(other, WorkingHours)
                and self.to_dict() == other.to_dict())

    def __repr__(self):
        days = ",".join(WEEKDAYS[d] for d in self.days)
        tz = f", {self.timezone}" if self.timezone else ""
        return f"WorkingHours({days} {self.start}–{self.end}{tz})"

    def describe(self) -> str:
        """``"Mon–Fri 09:00–17:00"`` (a run of days is shown as a range)."""
        d = self.days
        if len(d) > 2 and list(d) == list(range(d[0], d[-1] + 1)):
            days = f"{WEEKDAYS[d[0]]}–{WEEKDAYS[d[-1]]}"
        else:
            days = ", ".join(WEEKDAYS[i] for i in d)
        tz = f" ({self.timezone})" if self.timezone else ""
        return f"{days} {self.start}–{self.end}{tz}"

    # -- arithmetic ---------------------------------------------------------
    def _cumulative(self, ts):
        """Worked seconds from a fixed Monday 00:00 to each instant of the
        datetime Series ``ts`` (float; NaN where ``ts`` is missing)."""
        import numpy as np
        import pandas as pd

        t = pd.to_datetime(ts, errors="coerce")
        if getattr(t.dt, "tz", None) is not None:
            t = t.dt.tz_convert(self.timezone or "UTC").dt.tz_localize(None)
        ns = t.to_numpy(dtype="datetime64[ns]")
        missing = np.isnat(ns)
        # 1970-01-05 was a Monday: count whole days from there.
        sec = (ns - np.datetime64("1970-01-05T00:00:00", "ns")) \
            .astype("timedelta64[s]").astype("float64")
        day = np.floor(sec / _DAY_S)
        into = sec - day * _DAY_S
        weekday = np.mod(day, 7).astype("int64")
        weeks = np.floor(day / 7)
        a, b = _clock_seconds(self.start), _clock_seconds(self.end)
        span = float(b - a)
        working = np.zeros(7, dtype=bool)
        working[list(self.days)] = True
        before = np.concatenate([[0], np.cumsum(working)])[:7]  # days before
        out = (weeks * len(self.days) * span
               + before[weekday] * span
               + np.where(working[weekday], np.clip(into - a, 0, span), 0.0))
        out[missing] = np.nan
        return out

    def worked_seconds(self, start, end):
        """Working seconds between each ``start`` and ``end`` (two datetime
        Series of one length, or scalars): the part of ``[start, end]``
        inside the working windows. ``NaN`` where either is missing; ``0``
        where ``end`` precedes ``start``."""
        import numpy as np
        import pandas as pd

        scalar = not hasattr(start, "__len__") or isinstance(start, str)
        s = pd.Series([start] if scalar else list(start)) \
            if not isinstance(start, pd.Series) else start
        e = pd.Series([end] if scalar else list(end)) \
            if not isinstance(end, pd.Series) else end
        out = self._cumulative(e.reset_index(drop=True)) \
            - self._cumulative(s.reset_index(drop=True))
        out = np.where(np.isnan(out), np.nan, np.maximum(out, 0.0))
        return float(out[0]) if scalar else out


def worked_seconds(start, end, working_hours: Optional[WorkingHours] = None):
    """Seconds between ``start`` and ``end``: wall-clock (24/7) without
    ``working_hours``, else only those inside the working windows.

    The one place durations meet a calendar (issue #175): the cost model's
    hours go through here, and stage 2's business calendar will plug in
    behind the same signature."""
    import numpy as np
    import pandas as pd

    if working_hours is not None:
        return working_hours.worked_seconds(start, end)
    s = pd.to_datetime(pd.Series(start), errors="coerce").reset_index(drop=True)
    e = pd.to_datetime(pd.Series(end), errors="coerce").reset_index(drop=True)
    d = (e - s).dt.total_seconds().to_numpy(dtype="float64")
    return np.where(np.isnan(d), np.nan, np.maximum(d, 0.0))


__all__ += ["WorkingHours", "worked_seconds", "WEEKDAYS"]
