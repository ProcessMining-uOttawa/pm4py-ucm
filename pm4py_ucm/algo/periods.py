"""Before and after a date: did the cases change, and where?

:func:`compare_periods` puts each case in the period in which it *started*.
Two things would make almost any date look like an improvement, and are dealt
with:

* **Cases not finished yet.** The long cases of a recent period are still
  open, so the finished ones are the short ones. An open case counts as
  lasting *at least* as long as it was seen (the Kaplan-Meier estimate), and
  so does a case of the earlier period still open at the change, which says
  nothing of how long it would have lasted without it.
* **Something already moving.** The first and second halves of the earlier
  period are compared in the same way.

A difference is told when it is clear and large enough to matter; the
thresholds are below. It is a difference in time, not the effect of what
happened on that date: :attr:`PeriodComparison.mix` says whether the cases
themselves are of other kinds.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple

from ..util.frames import CalendarLike, LogLike

LONGER, SHORTER = "longer", "shorter"
MORE, LESS = "more_cases", "fewer_cases"
SAME = "no_clear_difference"
UNKNOWN = "cannot_be_judged"

#: Fewer cases seen to their end than this, on either side: no judgement.
MIN_CASES = 30
#: Largest probability that chance alone gives as much.
P_MAX = 0.01
#: Smallest change of a median that is told, as a share of the smaller one.
LEAST_CHANGE = 0.10
#: Smallest Cliff's delta (0: same, 1: apart) for a step.
LEAST_SHIFT = 0.33
#: Smallest change of the share of cases that perform an activity.
LEAST_SHARE = 0.10
#: Smallest Cramer's V for the mix of an attribute to have changed.
LEAST_MIX = 0.20


@dataclass(frozen=True)
class PeriodSummary:
    cases: int
    #: Seen from start to end within the period of observation.
    finished: int
    #: Still open at its end: they last at least as long as they were seen.
    open: int
    #: Kaplan-Meier. ``None`` when less than half are known to have ended.
    median_s: Optional[float]
    #: With a target: the share of cases that end within it. ``None`` when no
    #: case was followed that long.
    within_target: Optional[float]
    #: Cases started per week of the period: from ``since``, or else the
    #: first case started, to the change; and from the change to the last
    #: event of the log.
    per_week: Optional[float]


@dataclass(frozen=True)
class PeriodStepChange:
    """A wait (two activities), the work on an activity, or how many cases
    perform it."""

    kind: str                       # "wait", "work" or "share"
    name: Tuple[str, ...]
    #: Cases measured in each period: the first time in each case.
    n: Tuple[int, int]
    #: Medians in seconds, or shares of the cases.
    before: Optional[float]
    after: Optional[float]
    verdict: str
    #: Seconds per case of the period, every time counted.
    per_case: Optional[Tuple[float, float]] = None


@dataclass(frozen=True)
class PeriodMixChange:
    attribute: str
    strength: float
    #: ``(value, share before, share after)``, the largest changes first.
    values: List[Tuple[str, float, float]]


@dataclass(frozen=True)
class PeriodComparison:
    change: Any
    before: PeriodSummary
    after: PeriodSummary
    verdict: str
    p: Optional[float]
    #: The second half of the earlier period against its first.
    already: str
    #: Cases started before the change and still open then: both ways of
    #: working may have handled them.
    across: int
    #: Every step that can be judged, those that changed first.
    steps: List[PeriodStepChange] = field(default_factory=list)
    #: Attributes whose mix of cases changed, the most first; and how many
    #: were looked at.
    mix: List[PeriodMixChange] = field(default_factory=list)
    attributes: int = 0
    interval: bool = True


def kaplan_meier(seconds: Any, ended: Any) -> Tuple[Any, Any]:
    """``(times, share still open after each)`` for cases that lasted
    ``seconds``, or at least that when not ``ended``."""
    import numpy as np
    seconds = np.asarray(seconds, dtype=float)
    ended = np.asarray(ended, dtype=bool)
    times = np.unique(seconds[ended])
    left = np.array([(seconds >= t).sum() for t in times], dtype=float)
    gone = np.array([(seconds[ended] == t).sum() for t in times], dtype=float)
    return times, np.cumprod(1 - gone / left) if len(times) else times


def _median(times: Any, still: Any) -> Optional[float]:
    import numpy as np
    at = np.nonzero(still <= 0.5 + 1e-12)[0]
    if not len(at):
        return None
    i = int(at[0])
    # As the usual median of an even number: midway when exactly half ended.
    if abs(still[i] - 0.5) < 1e-12 and i + 1 < len(times):
        return float((times[i] + times[i + 1]) / 2)
    return float(times[i])


def log_rank(a: Tuple[Any, Any], b: Tuple[Any, Any]) -> Optional[float]:
    """The probability that two groups of ``(seconds, ended)`` differ this
    much by chance."""
    import numpy as np
    from scipy.stats import chi2
    (sa, ea), (sb, eb) = ((np.asarray(s, dtype=float), np.asarray(e, bool))
                          for s, e in (a, b))
    times = np.unique(np.concatenate([sa[ea], sb[eb]]))
    if not len(times):
        return None

    def at(s: Any, e: Any) -> Tuple[Any, Any]:
        order, gone = np.sort(s), np.sort(s[e])
        return (len(s) - np.searchsorted(order, times, side="left"),
                np.searchsorted(gone, times, side="right")
                - np.searchsorted(gone, times, side="left"))
    na, da = at(sa, ea)
    nb, db = at(sb, eb)
    n, d = (na + nb).astype(float), (da + db).astype(float)
    seen = float((da - d * na / n).sum())
    many = n > 1
    spread = float(((d * (na / n) * (nb / n) * (n - d))[many]
                    / (n - 1)[many]).sum())
    if spread <= 0:
        return None
    return float(chi2.sf(seen ** 2 / spread, 1))


def _direction(before: Optional[float], after: Optional[float],
               p: Optional[float]) -> str:
    if before is None or after is None or p is None:
        return UNKNOWN
    change = after - before
    if p > P_MAX or abs(change) <= LEAST_CHANGE * min(before, after) \
            or not change:
        return SAME
    return LONGER if change > 0 else SHORTER


def _compared(a: Any, b: Any) -> Tuple[Optional[float], str]:
    """Two frames of ``s`` (seconds) and ``ended``."""
    if min(int(a["ended"].sum()), int(b["ended"].sum())) < MIN_CASES:
        return None, UNKNOWN
    p = log_rank((a["s"], a["ended"]), (b["s"], b["ended"]))
    ma, mb = (_median(*kaplan_meier(d["s"], d["ended"])) for d in (a, b))
    if ma == mb and p is None:
        return None, SAME
    return p, _direction(ma, mb, p)


def _period(d: Any, target_s: Optional[float], weeks: float) -> PeriodSummary:
    times, still = kaplan_meier(d["s"], d["ended"])
    within = None
    if target_s is not None and len(d):
        reached = times <= target_s + 1e-6
        if float(d["s"].max()) >= target_s - 1e-6 or bool(d["ended"].all()):
            within = 1 - (float(still[reached][-1]) if reached.any() else 1.0)
    return PeriodSummary(cases=len(d), finished=int(d["ended"].sum()),
                  open=int((~d["ended"]).sum()),
                  median_s=_median(times, still), within_target=within,
                  per_week=len(d) / weeks if weeks > 0 else None)


def _shift(a: Any, b: Any) -> Tuple[float, float]:
    """Cliff's delta of ``b`` over ``a``, and its p-value (Mann-Whitney)."""
    from scipy.stats import mannwhitneyu
    got = mannwhitneyu(b, a, alternative="two-sided")
    return 2 * float(got[0]) / (len(a) * len(b)) - 1, float(got[1])


def _steps(events: Any, sides: Any, interval: bool) -> List[PeriodStepChange]:
    from scipy.stats import chi2_contingency
    n = [len(s) for s in sides]
    of = [events[events["case"].isin(s)] for s in sides]
    found: List[Tuple[PeriodStepChange, Optional[float], float]] = []

    def times(kind: str, keys: List[str], value: str) -> None:
        tables = [d[d[value].notna()] for d in of]
        seen = [dict(list(t.groupby(keys, sort=False))) if len(t) else {}
                for t in tables]
        for key in seen[0].keys() & seen[1].keys():
            a, b = seen[0][key], seen[1][key]
            fa, fb = (g.drop_duplicates("case")[value] for g in (a, b))
            name = key if isinstance(key, tuple) else (key,)
            change = PeriodStepChange(
                kind, tuple(map(str, name)), (len(fa), len(fb)),
                float(fa.median()), float(fb.median()), UNKNOWN,
                (float(a[value].sum()) / n[0], float(b[value].sum()) / n[1]))
            if min(len(fa), len(fb)) < MIN_CASES:
                found.append((change, None, 0.0))
                continue
            delta, p = _shift(fa.to_numpy(), fb.to_numpy())
            found.append((change, p, delta))
    times("wait", ["before", "act"], "wait")
    if interval:
        times("work", ["act"], "work")
    having = [d.drop_duplicates(["case", "act"])["act"].value_counts()
              for d in of]
    for act in sorted(set(having[0].index) | set(having[1].index)):
        k = [int(h.get(act, 0)) for h in having]
        shares = [k[i] / n[i] for i in (0, 1)]
        change = PeriodStepChange("share", (str(act),), (k[0], k[1]),
                                  shares[0], shares[1], UNKNOWN)
        if min(n) < MIN_CASES:
            found.append((change, None, 0.0))
            continue
        table = [[k[0], n[0] - k[0]], [k[1], n[1] - k[1]]]
        chance = 1.0 if sum(k) in (0, sum(n)) else float(
            chi2_contingency(table)[1])
        found.append((change, chance, shares[1] - shares[0]))
    # Many places are looked at: chance gets as many attempts.
    tried = sum(p is not None for _c, p, _d in found)
    out = []
    for c, p, size in found:
        verdict = c.verdict
        if p is not None:
            clear = p * tried <= P_MAX
            assert c.before is not None and c.after is not None
            if c.kind == "share":
                verdict = (SAME if not clear or abs(size) < LEAST_SHARE
                           else MORE if size > 0 else LESS)
            else:
                verdict = (SAME if not clear or abs(size) < LEAST_SHIFT else
                           _direction(c.before, c.after, 0.0))
        out.append(PeriodStepChange(c.kind, c.name, c.n, c.before, c.after,
                                    verdict, c.per_case))

    def weight(c: PeriodStepChange) -> float:
        if c.per_case is not None:
            return -abs(c.per_case[1] - c.per_case[0])
        assert c.before is not None and c.after is not None
        return -abs(c.after - c.before)
    out.sort(key=lambda c: (c.verdict in (SAME, UNKNOWN), c.kind == "share",
                            weight(c), c.name))
    return out


def _mix(log_df: Any, sides: Any, case_id_col: str,
         ) -> Tuple[List[PeriodMixChange], int]:
    import warnings

    import numpy as np
    import pandas as pd
    from scipy.stats import chi2_contingency

    from .discovery.families.advisor import _bucket
    from .discovery.families.partition import detect_case_attributes
    if min(map(len, sides)) < MIN_CASES:
        return [], 0
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*case-constant attr.*")
        specs, raw = detect_case_attributes(log_df, case_id_col=case_id_col)
    found, tried = [], 0
    for spec in (specs or {}).values():
        col = spec.source_name
        if raw is None or col.startswith("@@") or col not in raw.columns:
            continue
        values = _bucket(raw[col], spec.type)
        values.index = values.index.astype(str)
        parts = [values.reindex(sorted(s)).dropna().map(str) for s in sides]
        if min(map(len, parts)) < MIN_CASES:
            continue
        table = pd.DataFrame({i: p.value_counts() for i, p in
                              enumerate(parts)}).fillna(0)
        if len(table) < 2:
            continue
        tried += 1
        chi, p = chi2_contingency(table.to_numpy())[:2]
        v = float(np.sqrt(chi / table.to_numpy().sum()))
        shares = table / table.sum()
        rows = sorted(((str(k), float(r[0]), float(r[1]))
                       for k, r in shares.iterrows()),
                      key=lambda r: (-abs(r[2] - r[1]), r[0]))
        found.append((float(p), PeriodMixChange(str(col), v, rows)))
    return sorted((m for p, m in found
                   if p * tried <= P_MAX and m.strength >= LEAST_MIX),
                  key=lambda m: (-m.strength, m.attribute)), tried


def compare_periods(log_df: LogLike, change: Any, *, since: Any = None,
                    target_s: Optional[float] = None,
                    final_activities: Sequence[str] = (),
                    calendar: CalendarLike = None,
                    case_id_col: str = "case:concept:name",
                    ) -> PeriodComparison:
    """Compare the cases started before ``change`` (from ``since``, if given)
    with those started from it on.

    A case is finished when one of its last steps is among
    ``final_activities``; without them every case counts as finished when it
    is last seen, and recent long cases then look short. With ``calendar``,
    durations are in its working time. ``ValueError`` when a period has no
    case.

    ``change`` and ``since`` are dates or instants (anything pandas reads;
    without a time zone, UTC). Durations are in seconds. A median is ``None``
    when less than half of the cases are known to have ended, and
    ``within_target`` (a share of the period's cases, from 0 to 1) when no
    case was followed as long as ``target_s``. ``per_week`` counts the
    cases started over the weeks observed: from ``since`` (the first case
    started, without it) to ``change``, and from ``change`` to the last
    event of the log. The work of a step is on the calendar of who did it,
    as in :func:`~pm4py_ucm.algo.hotspots.find_hotspots`; waits and case
    durations on that of the process. A verdict is about a
    difference in time, not about what the date did.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    import pandas as pd

    from ..util.frames import as_dataframe
    from .estimate import _number
    log_df = as_dataframe(log_df)
    if target_s is not None:
        _number(target_s, "The target")

    from ..util.timing import (
        _endpoint_mask, calendar_from, case_bounds, clock_seconds,
        event_seconds)
    calendar = calendar_from(calendar)
    at = pd.to_datetime(change, utc=True)
    log = log_df.reset_index(drop=True)
    ids = log[case_id_col].astype(str)
    if ids.nunique() != log[case_id_col].nunique():
        raise ValueError("Two different case ids are the same once written "
                         "as text.")
    start, end = case_bounds(log, case_id_col, case=ids)
    cases = pd.DataFrame({"start": start, "end": end}).dropna()
    if since is not None:
        cases = cases[cases["start"] >= pd.to_datetime(since, utc=True)]
    final = set(map(str, final_activities))
    cases["ended"] = True
    if final:
        last = log[_endpoint_mask(log, True, case_id_col).to_numpy()]
        done = set(last.loc[last["concept:name"].astype(str).isin(final),
                            case_id_col].astype(str))
        cases["ended"] = cases.index.isin(done)
    early = cases["start"] < at
    if not early.any() or early.all():
        raise ValueError("One of the two periods has no case.")
    seen_until = pd.Series(end.max(), index=cases.index).where(~early, at)
    across = int((early & ((cases["end"] > at) | ~cases["ended"])).sum())
    cases["ended"] &= cases["end"] <= seen_until
    until = cases["end"].where(cases["ended"], seen_until)
    cases["s"] = clock_seconds(until, calendar) - clock_seconds(
        cases["start"], calendar)
    a, b = cases[early], cases[~early]
    week = 7 * 86400.0
    p, verdict = _compared(a, b)
    middle = a["start"].sort_values().iloc[len(a) // 2]
    _p, already = _compared(a[a["start"] < middle], a[a["start"] >= middle])

    interval = "start_timestamp" in log.columns
    stop = pd.to_datetime(log["time:timestamp"], errors="coerce", utc=True)
    go = stop
    if interval:
        go = pd.to_datetime(log["start_timestamp"], errors="coerce", utc=True)
        go = go.where(go <= stop)
        # A start column with nothing readable is no start column: the
        # waits then include the work that follows, as without it.
        if not go.notna().any():
            interval, go = False, stop
    # The work of a step is counted on the calendar of who did it, as for
    # the hot spots; waits and case durations on that of the process.
    work = pd.Series(event_seconds(go, stop, calendar, frame=log),
                     index=log.index).where(go.notna())
    events = pd.DataFrame({
        "case": ids, "act": log["concept:name"].astype(str), "t": stop,
        "work": work,
        "go": clock_seconds(go, calendar), "stop": clock_seconds(
            stop, calendar)}).sort_values(["case", "t"], kind="stable")
    by = events.groupby("case", sort=False)
    events["before"] = by["act"].shift()
    events["wait"] = (events["go"] - by["stop"].shift()).clip(lower=0)
    sides = [set(a.index), set(b.index)]
    mix, tried = _mix(log_df, sides, case_id_col)
    return PeriodComparison(
        change=at,
        before=_period(a, target_s, (at - (
            a["start"].min() if since is None else pd.to_datetime(
                since, utc=True))).total_seconds() / week),
        after=_period(b, target_s, (end.max() - at).total_seconds() / week),
        verdict=verdict, p=p, already=already, across=across,
        steps=_steps(events, sides, interval), mix=mix, attributes=tried,
        interval=interval)
