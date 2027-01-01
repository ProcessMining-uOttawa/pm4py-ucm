"""Work arriving, waiting and being done over time, by role or by activity.

An event is a piece of work. It *arrives* when the step before it ends (for
the first of a case, when it starts), *starts*, and *ends*. At any time, what
has arrived and not started is waiting, and what has started and not ended is
in progress. :func:`analyse_workload` counts these by day, week or month.

A log only has the work that was done. What was still waiting when it stops is
not in it, so the last periods show less waiting than there was; they are
marked (:attr:`WorkloadSeries.unsure_from`). The work of a role is what its
members did, which is not all that they are employed for: this says when work
piles up, not how busy people are.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple

from ..util.frames import CalendarLike, LogLike

GROWS, FALLS, STEADY, UNKNOWN = ("grows", "falls", "steady",
                                 "cannot_be_judged")
PERIODS = ("day", "week", "month")
#: Fewer whole periods than this, and no trend is told.
MIN_PERIODS = 8
#: Kendall's tau of the waiting work over the periods, and its p-value.
TREND = 0.5
P_MAX = 0.01
#: The waiting at the end over that at the start, for a trend to matter.
LEAST_GROWTH = 1.5


@dataclass(frozen=True)
class WorkloadPeriod:
    """One period. ``waiting`` and ``in_progress`` are at its end."""

    begins: Any
    arrived: int
    started: int
    ended: int
    waiting: int
    in_progress: int
    #: Recorded work that ended in the period, in seconds. ``None`` when the
    #: log has no start times, or when one of these events has none
    #: (``untimed``): its work is not known, which is not zero.
    work_s: Optional[float]
    #: Distinct performers with work that ended in it.
    performers: Optional[int]
    #: Events that ended in the period without a readable start, in a log
    #: that has start times. They count as waiting until their end.
    untimed: int = 0
    #: Of ``waiting``, the events without a readable start: they may have
    #: been in progress already.
    waiting_untimed: int = 0


@dataclass(frozen=True)
class WorkloadSeries:
    name: str
    events: int
    trend: str
    #: Median and 90th percentile wait of its work, in seconds. In a log
    #: with start times, of the events that have one; ``None`` if none has.
    median_wait_s: Optional[float]
    p90_wait_s: Optional[float]
    slices: List[WorkloadPeriod] = field(default_factory=list)
    #: The first period in which work still waiting may be missing, from the
    #: 90th percentile of the waits; ``None`` if none is.
    unsure_from: Any = None
    #: Events without a readable start, in a log that has start times: no
    #: wait and no work is measured for them.
    untimed: int = 0

    @property
    def peak(self) -> Optional[WorkloadPeriod]:
        return max(self.slices, key=lambda s: s.waiting, default=None)


@dataclass(frozen=True)
class Workload:
    every: str                          # of PERIODS
    #: The column of the groups; empty for activities.
    attribute: str
    #: The most work waiting at its peak first.
    loads: List[WorkloadSeries]
    #: Events with a readable end and no value of the attribute.
    without_value: int
    #: Without start times, waiting includes the work, and nothing is in
    #: progress.
    interval: bool


def _every(span_days: float) -> str:
    return "day" if span_days <= 45 else "week" if span_days <= 730 \
        else "month"


def _trend(waiting: Sequence[int]) -> str:
    from scipy.stats import kendalltau
    if len(waiting) < MIN_PERIODS:
        return UNKNOWN
    if len(set(waiting)) < 2:
        return STEADY
    got = kendalltau(range(len(waiting)), waiting)
    tau, p = float(got[0]), float(got[1])
    third = max(1, len(waiting) // 3)
    first = sum(waiting[:third]) / third
    last = sum(waiting[-third:]) / third
    if p > P_MAX or abs(tau) < TREND or max(first, last) < \
            LEAST_GROWTH * max(1.0, min(first, last)):
        return STEADY
    return GROWS if tau > 0 else FALLS


def analyse_workload(log_df: LogLike, *, by: Optional[str] = "org:role",
                     every: Optional[str] = None,
                     calendar: CalendarLike = None,
                     timezone: str = "UTC",
                     performer: str = "org:resource",
                     case_id_col: str = "case:concept:name") -> Workload:
    """Count the work of each value of ``by`` (each activity if ``None``) over
    time. ``every`` is one of :data:`PERIODS`, chosen from the length of the
    log by default. ``calendar`` counts waits and work in its working time;
    the periods stay those of the wall clock, in ``timezone``.

    Counts are of events, each a piece of work. ``waiting`` and
    ``in_progress`` are at the end of a period; ``work_s`` and the waits are
    in seconds, and ``None`` where the log has no start times. In a log that
    has them, an event without a readable start has no measured wait or work:
    it is counted as waiting until its end, ``untimed`` says how many there
    are (``waiting_untimed``, among those waiting at the end of a period),
    and ``work_s`` is ``None`` for a period in which one ended. From
    ``unsure_from`` on, work that was still waiting when the log stops may be
    missing. ``ValueError`` when ``by`` has no values.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    import numpy as np
    import pandas as pd

    from ..util.frames import as_dataframe
    log_df = as_dataframe(log_df)

    from ..util.timing import calendar_from, event_seconds, seconds_between
    if every is not None and every not in PERIODS:
        raise ValueError(f"every must be one of {', '.join(PERIODS)}")
    if by is not None and (by not in log_df.columns
                           or not log_df[by].notna().any()):
        raise ValueError(f"The log has no values in {by!r}.")
    calendar = calendar_from(calendar)
    log = log_df.reset_index(drop=True)
    end = pd.to_datetime(log["time:timestamp"], errors="coerce", utc=True)
    interval = "start_timestamp" in log.columns
    start = end
    if interval:
        given = pd.to_datetime(log["start_timestamp"], errors="coerce",
                               utc=True)
        timed = given <= end
        interval = bool(timed.any())
        start = given.where(timed, end)
    d = pd.DataFrame({
        "case": log[case_id_col], "start": start, "end": end,
        "g": log[by] if by else log["concept:name"],
        "who": log[performer] if performer in log.columns else None,
        "work": event_seconds(start, end, calendar, frame=log)
        if interval else np.nan})
    # Where the start is not known, neither is how the time before the end
    # divides into waiting and work.
    d["timed"] = timed if interval else True
    d.loc[~d["timed"], "work"] = np.nan
    d = d.dropna(subset=["end"])
    d = d.sort_values(["case", "end"], kind="stable")
    before = d.groupby("case", sort=False)["end"].shift()
    # Begun before the step before it ended: it waited for nothing.
    d["arrived"] = before.where(before <= d["start"], d["start"])
    d["wait"] = seconds_between(d["arrived"], d["start"], calendar)
    d.loc[~d["timed"], "wait"] = np.nan
    without = int(d["g"].isna().sum())
    d = d.dropna(subset=["g"])
    lo, hi = d["arrived"].min(), d["end"].max()
    every = every or _every((hi - lo).total_seconds() / 86400)
    code = {"day": "D", "week": "W-SUN", "month": "M"}[every]
    first = lo.tz_convert(timezone).tz_localize(None).to_period(code)
    last = hi.tz_convert(timezone).tz_localize(None).to_period(code)
    begins = pd.period_range(first, last, freq=code)
    edges = pd.DatetimeIndex(
        [b.start_time for b in begins] + [begins[-1].end_time.ceil("D")]
    ).tz_localize(timezone, ambiguous=True, nonexistent="shift_forward")
    cuts = edges.tz_convert("UTC").tz_localize(None).to_numpy(
        dtype="datetime64[ns]")

    def bins(times: Any) -> Any:
        at = times.dt.tz_localize(None).to_numpy(dtype="datetime64[ns]")
        return np.searchsorted(cuts, at, side="right") - 1

    n = len(begins)
    loads = []
    for name, g in d.groupby(d["g"].astype(str)):
        a, s, e = (np.bincount(bins(g[k]), minlength=n)[:n]
                   for k in ("arrived", "start", "end"))
        waiting, doing = np.cumsum(a) - np.cumsum(s), \
            np.cumsum(s) - np.cumsum(e)
        at = bins(g["end"])
        work = np.bincount(at, weights=g["work"].fillna(0).to_numpy(),
                           minlength=n)
        blind = np.bincount(at, weights=(~g["timed"]).to_numpy(dtype=float),
                            minlength=n)
        dark = g[~g["timed"]]
        unsure_wait = np.cumsum(np.bincount(
            bins(dark["arrived"]), minlength=n)[:n]) - np.cumsum(
            np.bincount(bins(dark["end"]), minlength=n)[:n])
        people = g["who"].groupby(at).nunique()
        slices = [WorkloadPeriod(
            edges[i], int(a[i]), int(s[i]), int(e[i]), int(waiting[i]),
            int(doing[i]),
            float(work[i]) if interval and not blind[i] else None,
            int(people.get(i, 0)) if g["who"].notna().any() else None,
            int(blind[i]), int(unsure_wait[i]))
            for i in range(n)]
        wall = (g["start"] - g["arrived"]).dt.total_seconds()
        unsure = hi - pd.Timedelta(seconds=float(wall.quantile(.9)))
        k = int(np.searchsorted(
            cuts, np.datetime64(unsure.tz_localize(None).to_datetime64(),
                                "ns"), side="right")) - 1
        # Whole periods, and complete ones, for the trend.
        inside = [x.waiting for x in slices[1:max(1, min(k, n - 1))]]
        waits = g["wait"].dropna()
        loads.append(WorkloadSeries(
            name=str(name), events=len(g), trend=_trend(inside),
            median_wait_s=float(waits.median()) if len(waits) else None,
            p90_wait_s=float(waits.quantile(.9)) if len(waits) else None,
            slices=slices, unsure_from=edges[k] if k < n else None,
            untimed=int((~g["timed"]).sum())))
    loads.sort(key=lambda x: (-(x.peak.waiting if x.peak else 0), x.name))
    return Workload(every, by or "", loads, without, interval)


def busiest_periods(load: WorkloadSeries, top: int = 3,
                    ) -> List[WorkloadPeriod]:
    """The ``top`` periods with the most work waiting, in time order.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    ranked: Sequence[Tuple[int, WorkloadPeriod]] = sorted(
        enumerate(load.slices), key=lambda x: (-x[1].waiting, x[0]))[:top]
    return [s for _i, s in sorted(ranked, key=lambda x: x[0])]
