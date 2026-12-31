"""Which activities have the traits that make automation worth studying.

:func:`screen_automation` lists, for each activity, what the log shows for and
against. There is no score: a frequent activity that takes a second has
nothing to give, however regular it is, and a sum would hide that. What the
log cannot show (judgement, paper, exceptions settled by telephone) is in
:data:`TO_ASK`, and decides more often than the traits.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence

from ..util.frames import CalendarLike, LogLike

FOR, AGAINST, NEITHER, UNKNOWN = ("for", "against", "neither",
                                  "cannot_be_judged")

#: Fewer executions than this, and the traits of an activity say nothing.
MIN_EXECUTIONS = 30
# The limits: (for, against). Between the two, neither.
#: Executions per case of the log.
VOLUME = (0.5, 0.05)
#: Of the recorded work: the most that automating it could save.
EFFORT = (0.05, 0.01)
#: Spread of the work time: interquartile range over the median.
SPREAD = (0.5, 1.5)
#: Share of the cases performing it that do it again.
AGAIN = (0.02, 0.20)
#: Share of its executions followed by the most common next step.
NEXT = (0.95, 0.70)
#: Work of this many seconds or less, at the median: a machine may do it now.
INSTANT_S = 2.0

TO_ASK = (
    "Does it need judgement, or do written rules settle every case?",
    "Does it use paper, a telephone call or a system that has no interface?",
    "What happens with the exceptions, and who handles them?",
    "Is it a control that a person has to perform?",
)


@dataclass(frozen=True)
class AutomationTrait:
    #: ``volume``, ``effort``, ``regularity``, ``repetition`` or ``next_step``
    name: str
    verdict: str
    #: What the verdict is about; ``None`` when the log cannot give it.
    value: Optional[float]


@dataclass(frozen=True)
class AutomationCandidate:
    activity: str
    executions: int
    cases: int
    #: The recorded work of the executions with a readable start
    #: (``timed`` of them), in seconds; ``None`` when none has one.
    total_s: Optional[float]
    #: ``None`` with fewer than :data:`MIN_EXECUTIONS` timed executions.
    median_s: Optional[float]
    #: ``total_s`` over the recorded work of all the activities.
    share_of_work: Optional[float]
    performers: Optional[int]
    cost: Optional[float]
    #: Work so short that it may be automatic already.
    instant: bool
    traits: List[AutomationTrait] = field(default_factory=list)
    #: Executions with a readable start: what ``total_s`` is the sum of.
    timed: int = 0

    def count(self, verdict: str) -> int:
        return sum(t.verdict == verdict for t in self.traits)


@dataclass(frozen=True)
class AutomationScreening:
    cases: int
    #: Recorded work of all the activities, in seconds.
    work_s: Optional[float]
    #: The most recorded work first; the most executions without start times.
    candidates: List[AutomationCandidate]
    #: Performed too few times to be judged.
    rare: List[str]
    #: Executions without a readable start, in a log that has start times:
    #: their work is in no total.
    untimed: int = 0


def _judge(value: Optional[float], limits: Any) -> str:
    if value is None or value != value:
        return UNKNOWN
    good, bad = limits
    if good > bad:
        return FOR if value >= good else AGAINST if value < bad else NEITHER
    return FOR if value <= good else AGAINST if value >= bad else NEITHER


def _effort(share: Optional[float], own: int, others: int) -> str:
    """The verdict on a share of *all* the work, when some of it is not
    recorded. Executions of the activity that are not timed can only raise
    its share, those of the other activities can only lower it, and by any
    amount: a verdict that such work could reverse is not given."""
    verdict = _judge(share, EFFORT)
    if own and others:
        return UNKNOWN
    if own and verdict != FOR or others and verdict != AGAINST:
        return UNKNOWN
    return verdict


def screen_automation(log_df: LogLike, *, cost_columns: Any = None,
                      performer_attributes: Sequence[str] = (
                          "org:resource",),
                      calendar: CalendarLike = None,
                      case_id_col: str = "case:concept:name",
                      ) -> AutomationScreening:
    """The traits of each activity performed :data:`MIN_EXECUTIONS` times or
    more. The work of an activity counts the events with a readable start:
    ``total_s`` and ``share_of_work`` are of these (``timed`` of them), and
    ``untimed`` counts the others in the whole log. The total is then the
    least that the activity takes; its share is of the recorded work, not of
    all the work, so the ``effort`` verdict is ``cannot_be_judged`` where
    work that is not recorded could reverse it. The median and the
    regularity need :data:`MIN_EXECUTIONS` timed executions.

    Each trait says ``for``, ``against``, ``neither`` or ``cannot_be_judged``;
    the limits are the constants of :mod:`pm4py_ucm.algo.automation`. There is
    no score. Durations are in seconds; ``share_of_work`` is of the recorded
    work of all the activities (``work_s``). What needs start times is
    ``None`` without them, and ``cost`` without a cost column.
    :data:`~pm4py_ucm.algo.automation.TO_ASK` is what the log cannot show.
    ``ValueError`` when two different case ids are the same once written as
    text.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    import pandas as pd

    from ..util.frames import as_dataframe, case_ids_as_text
    log_df = as_dataframe(log_df)

    from ..util.timing import calendar_from, event_seconds
    from .cost import event_costs, resolve_cost_columns
    calendar = calendar_from(calendar)
    log = log_df.reset_index(drop=True)
    end = pd.to_datetime(log["time:timestamp"], errors="coerce", utc=True)
    d = pd.DataFrame({"case": case_ids_as_text(log[case_id_col]),
                      "act": log["concept:name"].astype(str), "t": end})
    d["work"] = float("nan")
    if "start_timestamp" in log.columns:
        start = pd.to_datetime(log["start_timestamp"], errors="coerce",
                               utc=True)
        d["work"] = pd.Series(event_seconds(start, end, calendar, frame=log),
                              index=d.index).where(start <= end)
    cols = resolve_cost_columns(log, cost_columns) if cost_columns else []
    d["cost"] = event_costs(log, cols)
    who = next((a for a in performer_attributes if a in log.columns
                and log[a].notna().any()), None)
    d["who"] = log[who] if who else None
    d = d.sort_values(["case", "t"], kind="stable")
    # The end of a case is a next step too.
    d["next"] = d.groupby("case", sort=False)["act"].shift(-1)
    d["next"] = d["next"].where(d["next"].notna(), "")
    n_cases = int(d["case"].nunique())
    work = float(d["work"].sum()) if d["work"].notna().any() else None
    untimed = int(d["work"].isna().sum()) if work is not None else 0
    out, rare = [], []
    for act, g in d.groupby("act"):
        n, cases = len(g), int(g["case"].nunique())
        if n < MIN_EXECUTIONS:
            rare.append(str(act))
            continue
        times = g["work"].dropna()
        # The regularity needs a sample; what was measured is a fact
        # whatever its size, and a missing start does not hide the rest.
        timed = len(times) >= MIN_EXECUTIONS
        median = float(times.median()) if timed else None
        total = float(times.sum()) if len(times) else None
        spread = None
        if median:
            spread = float(times.quantile(.75) - times.quantile(.25)) / median
        elif timed:
            spread = 0.0 if times.quantile(.75) == 0 else None
        share = total / work if total is not None and work else (
            None if work is None or total is None else 0.0)
        again = float((g.groupby("case").size() > 1).mean())
        follows = float(g["next"].value_counts(normalize=True).iloc[0])
        values = (("volume", n / n_cases, VOLUME), ("effort", share, EFFORT),
                  ("regularity", spread, SPREAD), ("repetition", again, AGAIN),
                  ("next_step", follows, NEXT))
        out.append(AutomationCandidate(
            activity=str(act), executions=n, cases=cases, total_s=total,
            median_s=median, share_of_work=share,
            performers=int(g["who"].nunique()) if who else None,
            cost=float(g["cost"].sum()) if g["cost"].notna().any() else None,
            instant=median is not None and median <= INSTANT_S,
            traits=[AutomationTrait(
                name, _effort(v, n - len(times), untimed - n + len(times))
                if name == "effort"
                else _judge(v, limits), v) for name, v, limits in values],
            timed=len(times)))
    out.sort(key=lambda c: (-(c.total_s or 0.0), -c.executions, c.activity))
    return AutomationScreening(n_cases, work, out, sorted(rare), untimed)
