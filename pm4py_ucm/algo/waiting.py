"""Why cases wait at one place: which usual reasons the log supports.

:func:`explain_waiting` takes the successions of two activities and looks at
the reasons an analyst would think of first. Each gets one of three answers:

* ``supported``: the pattern the reason would leave is in the log, clearly;
* ``not_supported``: the log had enough to show it, and does not;
* ``cannot_be_judged``: too few waits, a missing column, or a faint pattern.

Without start times nothing is judged: the time between two completions holds
the work of the second step, and slow work looks like a queue. A case that
waits here several times is judged on its first wait, since the waits of one
case are not independent; the totals, and the queue that a case finds, still
come from every wait.

``supported`` is not a proof. Long waits and long queues go together when a
step lacks capacity, and also when something else holds the cases and makes
the queue; the text of each reason says what else would look the same. What
is outside the log (a rule, a third party, an event nobody recorded) is never
``supported``: it is what remains to be asked, and
:attr:`WaitingExplanation.to_ask` words it.

The thresholds are below, in one place. They ask for a *large* effect, since
with thousands of cases a tiny one is significant and explains nothing.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..util.frames import CalendarLike, LogLike

SUPPORTED = "supported"
NOT_SUPPORTED = "not_supported"
UNKNOWN = "cannot_be_judged"

#: Fewer cases that waited than this, and nothing is judged.
MIN_WAITS = 30
#: Smallest group (a performer, a value of an attribute) that is compared.
MIN_GROUP = 5
#: Share of the spread of the waits that groups account for (epsilon squared,
#: on ranks): from the first on, supported; up to the second, not supported.
GROUP_EFFECT = (0.14, 0.04)
#: The same for the correlation (Spearman) with the open work.
QUEUE_EFFECT = (0.4, 0.2)
#: Largest probability that chance alone gives as much.
P_MAX = 0.01
#: Starts in batches happen within this part of the time that the arrivals
#: spread over.
BATCH_ACTIVE = 0.5
#: Without a calendar, quiet times shorter than this may be a night or a
#: week-end.
CLOSING_S = 4 * 86400.0


@dataclass(frozen=True)
class WaitingReason:
    """One usual reason, and what the log says about it."""

    #: ``calendar``, ``batches``, ``capacity``, ``performer`` or
    #: ``case_attributes``.
    name: str
    verdict: str
    #: One or two sentences: what was found, and what else looks the same.
    finding: str
    #: The figures behind it.
    figures: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class WaitingExplanation:
    source: str
    target: str
    #: Successions of the two activities, and those with readable times. As
    #: everywhere (``docs/metrics.md`` §3), a step that began before the first
    #: one ended waited 0; ``overlaps`` counts these. The reasons are looked
    #: for among the others.
    occurrences: int
    waits: int
    cases: int
    median_s: Optional[float]
    p90_s: Optional[float]
    total_s: Optional[float]
    #: Whether a wait ends at the *start* of the next step. If not, it
    #: includes that step's work.
    interval: bool
    reasons: List[WaitingReason] = field(default_factory=list)
    #: What the log cannot tell, for the people who do the work.
    to_ask: List[str] = field(default_factory=list)
    overlaps: int = 0


def _successions(log_df: Any, source: str, target: str,
                 case_id_col: str) -> Tuple[Any, int, bool]:
    """The readable waits between ``source`` and ``target``: one row each, with
    the instants it began and ended (negative for an overlap); how many
    successions; interval log or not."""
    import pandas as pd

    frame = log_df.reset_index(drop=True)
    end = pd.to_datetime(frame["time:timestamp"], errors="coerce", utc=True)
    interval = "start_timestamp" in frame.columns
    begin = end
    if interval:
        # A missing start is a missing wait, even when all are: the column
        # says that the times it does not give are not the completions.
        start = pd.to_datetime(frame["start_timestamp"], errors="coerce",
                               utc=True)
        begin = start.where(start <= end)
    ordered = frame.assign(_end=end, _begin=begin).sort_values(
        [case_id_col, "time:timestamp"], kind="stable")
    by_case = ordered.groupby(case_id_col, sort=False)
    before = by_case["concept:name"].shift()
    arrived = by_case["_end"].shift()
    here = ((before.astype(str) == source) & before.notna()
            & (ordered["concept:name"].astype(str) == target))
    rows = ordered[here].assign(arrived=arrived[here])
    rows = rows.assign(started=rows["_begin"])
    rows["wait"] = (rows["started"] - rows["arrived"]).dt.total_seconds()
    return rows[rows["wait"].notna()], int(here.sum()), interval


def _groups_effect(waits: Any, groups: Any) -> Optional[Dict[str, Any]]:
    """How much of the spread of ``waits`` the ``groups`` account for
    (Kruskal-Wallis on the groups of :data:`MIN_GROUP` or more): the effect
    from 0 to 1, its p-value and each group's median. ``None`` if fewer than
    two groups can be compared."""
    import pandas as pd
    from scipy.stats import chi2

    d = pd.DataFrame({"w": waits.to_numpy(), "g": groups.to_numpy()}).dropna()
    sizes = d["g"].value_counts()
    d = d[d["g"].isin(sizes[sizes >= MIN_GROUP].index)]
    k, n = d["g"].nunique(), len(d)
    if k < 2 or n < MIN_WAITS:
        return None
    ranks = d["w"].rank()
    spread = float(((ranks - ranks.mean()) ** 2).sum())
    if spread <= 0:                                     # all the same
        h = 0.0
    else:
        g = ranks.groupby(d["g"])
        between = float((g.size() * (g.mean() - ranks.mean()) ** 2).sum())
        h = (n - 1) * between / spread
    medians = d.groupby("g")["w"].median().sort_values()
    return {"effect": max(0.0, (h - k + 1) / (n - k)) if n > k else 0.0,
            "p": float(chi2.sf(h, k - 1)), "groups": int(k),
            "compared": int(n),
            "shortest": (str(medians.index[0]), float(medians.iloc[0])),
            "longest": (str(medians.index[-1]), float(medians.iloc[-1]))}


def _judge(effect: float, p: float, limits: Tuple[float, float]) -> str:
    if effect >= limits[0] and p <= P_MAX:
        return SUPPORTED
    return NOT_SUPPORTED if effect <= limits[1] else UNKNOWN


def _pct(x: float) -> str:
    return f"{100 * x:.0f} %"


def _calendar(rows: Any, calendar: Any, every: Any) -> WaitingReason:
    """``rows`` are judged, one per case; ``every`` wait gives the share of
    the total, told beside it when it is another."""
    if calendar is None:
        return WaitingReason("calendar", UNKNOWN,
                      "The project has no business calendar, so the part of "
                      "the wait outside working hours is not known.")
    from ..util.timing import seconds_between
    lo, hi = rows["arrived"].min(), rows["started"].max()
    import pandas as pd
    span = (hi - lo).total_seconds()
    open_ = float(seconds_between(pd.Series([lo]), pd.Series([hi]),
                                  calendar)[0])
    closed = _closed_share(rows, calendar)
    whole = _closed_share(every, calendar)
    usual = 1 - open_ / span if span else 0.0
    # A long wait holds nights and week-ends in the proportion any long time
    # does. That says nothing; more than that proportion does.
    more = (closed - usual) / (1 - usual) if usual < 1 else 0.0
    verdict = (SUPPORTED if closed >= 0.5 and more >= 0.4
               else NOT_SUPPORTED if more <= 0.2 else UNKNOWN)
    return WaitingReason(
        "calendar", verdict,
        f"{_pct(closed)} of this waiting is outside working hours; "
        f"{_pct(usual)} of any period is."
        + (" Work that arrives late in the day or week waits for the next "
           "opening." if verdict == SUPPORTED
           else " Closing hours alone do not account for the wait."
           if verdict == NOT_SUPPORTED else "")
        + (f" This is judged on the first wait of each case; with the later "
           f"ones, {_pct(whole)} is outside." if len(every) > len(rows)
           else ""),
        {"share_outside_hours": closed, "share_of_any_period": usual,
         "share_outside_hours_all_waits": whole})


def _closed_share(rows: Any, calendar: Any) -> float:
    """The share of the waits of ``rows`` that is outside working hours."""
    import numpy as np

    from ..util.timing import seconds_between
    wall = float(rows["wait"].sum())
    inside = float(np.nansum(np.maximum(0.0, seconds_between(
        rows["arrived"], rows["started"], calendar))))
    return 1 - inside / wall if wall else 0.0


def _active(instants: Any, quiet: float) -> Tuple[float, Any]:
    """The part of the time in which ``instants`` (sorted seconds) happen,
    when gaps of ``quiet`` or more are taken out; and the size of the group
    each belongs to."""
    import numpy as np
    gaps = np.diff(instants)
    span = float(instants[-1] - instants[0])
    cut = gaps >= quiet
    group = np.concatenate([[0], np.cumsum(cut)])
    sizes = np.bincount(group)[group]
    return (1 - float(gaps[cut].sum()) / span if span else 1.0), sizes


def _batches(rows: Any, calendar: Any) -> WaitingReason:
    import numpy as np

    from ..util.timing import clock_seconds
    arrived = np.sort(np.asarray(clock_seconds(rows["arrived"], calendar),
                                 dtype=float))
    started = np.sort(np.asarray(clock_seconds(rows["started"], calendar),
                                 dtype=float))
    clock = np.asarray(clock_seconds(rows["started"], calendar), dtype=float) \
        - np.asarray(clock_seconds(rows["arrived"], calendar), dtype=float)
    half = float(np.median(clock)) / 2
    if half <= 0:
        return WaitingReason("batches", NOT_SUPPORTED,
                      "Most of these waits are zero on this clock.")
    in_active, _ = _active(arrived, half)
    out_active, sizes = _active(started, half)
    grouped = float((sizes >= 3).mean())
    gaps = np.diff(started)
    gaps = gaps[gaps >= half]
    quiet = float(np.median(gaps)) if len(gaps) else 0.0
    figures = {"starts_in_groups_of_3_or_more": grouped,
               "median_quiet_time_s": quiet,
               "median_group": float(np.median(sizes)),
               "time_with_starts": out_active, "time_with_arrivals": in_active}
    if grouped < 0.6 or out_active > BATCH_ACTIVE * in_active:
        return WaitingReason("batches", NOT_SUPPORTED,
                      "The starts are spread much as the arrivals are.",
                      figures)
    if calendar is None and quiet < CLOSING_S:
        return WaitingReason(
            "batches", UNKNOWN,
            "The starts come in groups, but the quiet times between them are "
            "short enough to be nights or week-ends. A business calendar "
            "would tell.", figures)
    return WaitingReason(
        "batches", SUPPORTED,
        f"The starts come in groups (of {np.median(sizes):.0f} at the "
        f"median) after quiet times of {quiet / 86400:.1f} days, while the "
        "arrivals are more even: the step may be done in batches.", figures)


def _capacity(rows: Any, once: Any = slice(None)) -> WaitingReason:
    """``rows`` make the queue; ``once`` (a mask) are those judged."""
    import numpy as np
    from scipy.stats import spearmanr
    arrived = rows["arrived"].map(lambda t: t.timestamp()).to_numpy(float)
    started = rows["started"].map(lambda t: t.timestamp()).to_numpy(float)
    # Cases waiting here when this one arrives: arrived before, not started.
    # One that starts as it arrives never queued, and must not be counted as
    # leaving the queue either.
    queued = started > arrived
    ahead = (np.searchsorted(np.sort(arrived[queued]), arrived, side="left")
             - np.searchsorted(np.sort(started[queued]), arrived,
                               side="right"))[once]
    waits = rows["wait"].to_numpy(float)[once]
    figures: Dict[str, Any] = {"median_ahead": float(np.median(ahead))}
    if not ahead.any():
        return WaitingReason("capacity", NOT_SUPPORTED,
                      "No case found another one waiting there.", figures)
    if len(np.unique(ahead)) < 3 or len(np.unique(waits)) < 3:
        return WaitingReason("capacity", UNKNOWN,
                      "The number of cases waiting there hardly changes, or "
                      "the wait does not: there is nothing to compare.",
                      figures)
    got = spearmanr(ahead, waits)
    rho, p = float(got[0]), float(got[1])
    figures.update(correlation=rho, p=p)
    verdict = _judge(rho, p, QUEUE_EFFECT)
    text = {
        SUPPORTED: "Cases wait longer when more of them are already waiting "
                   "there. That fits a step without enough capacity, and "
                   "also something else that holds every case for a time.",
        NOT_SUPPORTED: "Cases do not wait longer when more of them are "
                       "already waiting there.",
        UNKNOWN: "Cases wait somewhat longer when more of them are already "
                 "waiting there: too faint to conclude.",
    }[verdict]
    return WaitingReason("capacity", verdict, text, figures)


def _performer(rows: Any, attributes: Sequence[str]) -> WaitingReason:
    found: List[Tuple[str, Dict[str, Any]]] = []
    present, single = [], []
    for a in attributes:
        if a not in rows.columns or rows[a].notna().sum() == 0:
            continue
        present.append(a)
        if rows[a].nunique() == 1:
            single.append(a)
        got = _groups_effect(rows["wait"], rows[a].astype("object"))
        if got:
            found.append((a, got))
    if not present:
        return WaitingReason("performer", UNKNOWN,
                      "The log does not say who performed the step.")
    if not found:
        return WaitingReason(
            "performer", UNKNOWN,
            "A single performer does this step, so there is nobody to "
            "compare with." if len(single) == len(present) else
            "Too few waits per performer to compare them.")
    a, best = max(found, key=lambda x: x[1]["effect"])
    verdict = _judge(best["effect"], best["p"], GROUP_EFFECT)
    text = {
        SUPPORTED: "The wait differs with who performs the next step. It may "
                   "be the person or role, or the kind of case they are "
                   "given.",
        NOT_SUPPORTED: f"The {best['groups']} performers compared show "
                       "similar waits.",
        UNKNOWN: "The wait differs somewhat with who performs the next step: "
                 "too faint to conclude.",
    }[verdict]
    return WaitingReason("performer", verdict, text, {"attribute": a, **best})


def _case_attributes(rows: Any, log_df: Any, case_id_col: str,
                     skip: Sequence[str]) -> WaitingReason:
    import warnings

    from .discovery.families.advisor import _bucket
    from .discovery.families.partition import detect_case_attributes
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*case-constant attr.*")
        # A value recorded after the wait cannot be a reason for it.
        specs, raw = detect_case_attributes(log_df, case_id_col=case_id_col,
                                            late_values=False)
    found: List[Tuple[str, Dict[str, Any]]] = []
    for spec in (specs or {}).values():
        col = spec.source_name
        if raw is None or col not in raw.columns or col.startswith("@@") \
                or col in skip:
            continue
        values = _bucket(raw[col], spec.type)
        got = _groups_effect(rows["wait"], rows[case_id_col].map(
            dict(zip(values.index, values))).astype("object"))
        if got:
            found.append((col, got))
    if not found:
        return WaitingReason("case_attributes", UNKNOWN,
                      "No attribute of the cases can be compared here.")
    found.sort(key=lambda x: (-x[1]["effect"], x[0]))
    # Several attributes are tried: chance gets as many attempts.
    a, best = found[0]
    verdict = _judge(best["effect"], min(1.0, best["p"] * len(found)),
                     GROUP_EFFECT)
    text = {
        SUPPORTED: f"The wait differs with {a}. The kind of case may explain "
                   "it, or something that goes with it.",
        NOT_SUPPORTED: f"None of the {len(found)} attributes compared "
                       "separates long waits from short ones.",
        UNKNOWN: f"The wait differs somewhat with {a}: too faint to conclude.",
    }[verdict]
    return WaitingReason("case_attributes", verdict, text, {
        "attribute": a, "attributes_compared": len(found), **best})


#: Said of the reasons that cannot be looked at from completions alone.
NO_START = ("The log has no start times: the time between two completions "
            "includes the work, and slow work leaves the same pattern.")


def _unclear(reason: WaitingReason) -> WaitingReason:
    """A comparison of groups on a log without starts: its figures are true
    of the time between completions, and say nothing of a wait."""
    if "effect" not in reason.figures:
        return reason
    found = {
        SUPPORTED: "The time between the two completions differs with "
                   f"{reason.figures['attribute']}",
        NOT_SUPPORTED: "The time between the two completions is similar in "
                       "the groups compared",
        UNKNOWN: "The time between the two completions differs somewhat with "
                 f"{reason.figures['attribute']}"}[reason.verdict]
    return WaitingReason(reason.name, UNKNOWN,
                  f"{found}. It includes the work of the second step, so this "
                  "does not tell why cases wait.", reason.figures)


def explain_waiting(log_df: LogLike, source: str, target: str, *,
                    calendar: CalendarLike = None,
                    performer_attributes: Sequence[str] = (
                        "org:resource", "org:role"),
                    case_id_col: str = "case:concept:name",
                    ) -> WaitingExplanation:
    """Look for the usual reasons of the wait from ``source`` to ``target``.

    The wait is that of ``docs/metrics.md`` §3, for the cases where
    ``target`` comes right after ``source``; ``ValueError`` when none does.
    Durations are given on the wall clock. ``calendar`` serves the calendar
    reason, and tells batches from closing hours.

    ``median_s``, ``p90_s`` and ``total_s`` are in seconds and ``None`` when
    no wait can be read; the thresholds behind each verdict are the constants
    of :mod:`pm4py_ucm.algo.waiting`. A share in a reason's ``figures`` is of
    the waits judged, the first of each case.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    from ..util.frames import as_dataframe
    from ..util.timing import calendar_from
    log_df = as_dataframe(log_df)
    calendar = calendar_from(calendar)
    rows, occurrences, interval = _successions(
        log_df, source, target, case_id_col)
    if not occurrences:
        raise ValueError(f"{target!r} never comes right after {source!r}.")
    waits = rows["wait"].clip(lower=0)
    n = len(waits)
    waited = rows[rows["wait"] >= 0]
    once = ~waited[case_id_col].duplicated().to_numpy()
    first = waited[once]

    def by_group() -> List[WaitingReason]:
        return [_performer(first, performer_attributes),
                _case_attributes(first, log_df, case_id_col,
                                 performer_attributes)]
    if len(first) < MIN_WAITS:
        few = (f"Only {len(first)} cases waited here: at least {MIN_WAITS} "
               "are needed to judge.")
        reasons = [WaitingReason(name, UNKNOWN, few) for name in (
            "calendar", "batches", "capacity", "performer",
            "case_attributes")]
    elif not interval:
        reasons = [WaitingReason(name, UNKNOWN, NO_START) for name in (
            "calendar", "batches", "capacity")]
        reasons += [_unclear(r) for r in by_group()]
    elif math.isclose(float(waited["wait"].max()), 0.0, abs_tol=1e-9):
        reasons = []
    elif math.isclose(float(first["wait"].max()), 0.0, abs_tol=1e-9):
        again = ("No case waited here the first time, only when it came "
                 "back: that is too few cases, or too few times, to judge.")
        reasons = [WaitingReason(name, UNKNOWN, again) for name in (
            "calendar", "batches", "capacity", "performer",
            "case_attributes")]
    else:
        reasons = [_calendar(first, calendar, waited),
                   _batches(first, calendar),
                   _capacity(waited, once), *by_group()]
    ask = [f"Is there a rule or an agreed delay between {source!r} and "
           f"{target!r}?",
           "Does the case wait for someone outside the process, such as a "
           "customer or another organisation?",
           "Is something done in between that no system records?"]
    if not interval:
        ask.insert(0, f"When does the work of {target!r} start? The log "
                      "gives its end only.")
    elif reasons and all(r.verdict == UNKNOWN for r in reasons):
        pass
    elif not any(r.verdict == SUPPORTED for r in reasons):
        ask.insert(0, "The log supports none of the usual reasons: what do "
                      "the people who do this step say holds it?")
    return WaitingExplanation(
        source=source, target=target, occurrences=occurrences, waits=n,
        cases=int(rows[case_id_col].nunique()),
        median_s=float(waits.median()) if n else None,
        p90_s=float(waits.quantile(0.9)) if n else None,
        total_s=float(waits.sum()) if n else None, interval=interval,
        reasons=reasons, to_ask=ask if reasons else [],
        overlaps=n - len(waited))
