"""Several changes to choose from, on the same cases.

:func:`compare_changes` estimates each proposal
(:mod:`pm4py_ucm.algo.estimate`) and all of them together, on the cases that
can be evaluated in every one: a proposal must not look better because its
hard cases dropped out. It says which one is ahead only when that holds
whatever remains to be confirmed. Otherwise it says which missing statements
the choice hangs on, by supposing that the others are as the model suggests.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..util.frames import CalendarLike, LogLike
from . import estimate as E

#: The name of the proposal that joins the others.
TOGETHER = "all together"
#: Statements looked at one by one for what the choice hangs on.
MAX_TRIED = 8


@dataclass(frozen=True)
class Proposal:
    """Changes made together, under a name of their own."""

    name: str
    changes: Tuple[E.Change, ...]


@dataclass(frozen=True)
class ProposalOutcome:
    """One proposal on the shared cases. Pairs are (least, most)."""

    name: str
    gain_s: Tuple[float, float]
    #: With a target: the cases that become on time, and by how much the
    #: cases exceed it in all, once changed.
    becomes_on_time: Optional[Tuple[int, int]]
    excess_after_s: Optional[Tuple[float, float]]
    median_after_s: Tuple[Optional[float], Optional[float]]
    #: Cases that gain nothing: the change does not reach them, or something
    #: else holds them.
    untouched: int
    held: int
    #: Cases with a range only.
    ranged: int
    removed: int
    unpriced: int
    #: Recorded cost of the executions removed; ``None`` when none has one,
    #: or not all.
    cost_saved: Optional[float]


@dataclass(frozen=True)
class ProposalChoice:
    """Which proposal is ahead, on cases brought on time or, without a
    target, on time gained at the end."""

    outcomes: List[ProposalOutcome]
    #: Empty when none is ahead for sure.
    ahead: str
    #: The figures are exact, and equal at the top. Never when no case is
    #: evaluated in every proposal: there is then nothing to compare.
    tied: bool = False


@dataclass(frozen=True)
class ChangeComparison:
    """What :func:`compare_changes` returns."""

    cases: int
    #: Evaluated in every proposal: what every figure here is of.
    shared: int
    late_before: Optional[int]
    excess_before_s: Optional[float]
    median_before_s: Optional[float]
    #: What the choice rests on: ``on_time`` or ``gain``.
    measure: str
    observed: ProposalChoice
    #: The same if the statements proposed were all true. Not a finding.
    supposed: Optional[ProposalChoice]
    #: Of the statements to confirm, those that alone keep the choice open
    #: when the others are as proposed.
    decides: List[str]
    #: Activities with nothing confirmed: ``(name, cases)``, over the
    #: proposals.
    unconfirmed: List[Tuple[str, int]]
    #: Shared cases whose first event has no start: they lasted at least what
    #: is recorded, so that whether they were late is not always known.
    start_unknown: int = 0
    #: Each proposal on its own cases.
    estimates: Mapping[str, E.Estimate] = field(default_factory=dict)


def _on(shared: Any, name: str, got: E.Estimate,
        target_s: Optional[float]) -> ProposalOutcome:
    t = got.cases.loc[shared]
    was = t["before_s"].astype(float)
    after = {k: was - t[f"gain_{k}_s"] for k in ("least", "most")}
    late = {k: (v - (target_s or 0.0)).clip(lower=0) for k, v in after.items()}
    nothing = t["outcome"] == E.NO_GAIN
    removed, unpriced = int(t["removed"].sum()), int(t["unpriced"].sum())
    n = len(t)
    return ProposalOutcome(
        name=name,
        gain_s=(float(t["gain_least_s"].sum()), float(t["gain_most_s"].sum())),
        becomes_on_time=None if target_s is None else (
            int(t["crosses"].sum()), int(t["may_cross"].sum())),
        excess_after_s=None if target_s is None else (
            float(late["most"].sum()), float(late["least"].sum())),
        median_after_s=(float(after["most"].median()) if n else None,
                        float(after["least"].median()) if n else None),
        untouched=int((nothing & ~t["touched"].astype(bool)).sum()),
        held=int((nothing & t["touched"].astype(bool)).sum()),
        ranged=int((t["outcome"] == E.BOUNDED).sum()),
        removed=removed, unpriced=unpriced,
        cost_saved=(float(t["cost"].sum()) if removed and not unpriced
                    else None))


def _choose(outcomes: List[ProposalOutcome], measure: str,
            shared: int) -> ProposalChoice:
    if not shared:              # nothing to compare: none ahead, none equal
        return ProposalChoice(outcomes, "")
    of: Dict[str, Tuple[float, float]] = {
        o.name: (o.becomes_on_time or (0, 0)) if measure == "on_time"
        else o.gain_s for o in outcomes if o.name != TOGETHER}
    ahead = [a for a, (least, _m) in of.items() if all(
        least > most + 1e-6 for b, (_l, most) in of.items() if b != a)]
    top = max(least for least, _m in of.values())
    first = [v for v in of.values() if v[1] >= top - 1e-6]
    return ProposalChoice(outcomes, ahead[0] if ahead and len(of) > 1 else "",
                  tied=len(first) > 1 and all(
                      m - l <= 1e-6 and abs(l - top) <= 1e-6
                      for l, m in first))


def compare_changes(log_df: LogLike, proposals: Sequence[Proposal], *,
                    dependencies: Optional[E.Dependencies] = None,
                    proposed: Optional[Mapping[str, Sequence[str]]] = None,
                    target_s: Optional[float] = None,
                    final_activities: Sequence[str] = (),
                    starts_when_recorded: bool = False,
                    together: bool = True, cost_columns: Any = None,
                    calendar: CalendarLike = None,
                    case_id_col: str = "case:concept:name",
                    ) -> ChangeComparison:
    """Estimate each of ``proposals``, and all ``together``, on the same
    cases.

    ``proposed`` is what the steps might wait for
    (:func:`~pm4py_ucm.algo.estimate.propose_dependencies`): nobody confirmed
    it, and it only serves to find which statements matter. The rest is as in
    :func:`~pm4py_ucm.algo.estimate.estimate_change`.

    Every figure of a :class:`ProposalOutcome` is of the ``shared`` cases,
    those evaluated in every proposal; ``estimates`` holds each proposal on
    its own cases. ``ahead`` is empty when no proposal is ahead whatever
    remains to be confirmed, and when no case is shared.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    names = [p.name for p in proposals]
    if len(names) < 2:
        raise ValueError("Give at least two proposals to compare.")
    if len(set(names)) < len(names) or TOGETHER in names:
        raise ValueError(f"Each proposal needs a name of its own, other than "
                         f"{TOGETHER!r}.")
    log = E._ready(log_df, cost_columns, calendar, case_id_col)
    every = list(proposals)
    if together:
        every.append(Proposal(TOGETHER, tuple(
            c for p in proposals for c in p.changes)))
    confirmed = dict(dependencies.needs) if dependencies \
        and dependencies.confirmed_by else {}
    measure = "gain" if target_s is None else "on_time"

    def run(needs: Mapping[str, E.Needs], which: Sequence[Proposal],
            ) -> Dict[str, E.Estimate]:
        return {p.name: E._estimate(
            log, p.changes, needs, target_s, final_activities,
            starts_when_recorded) for p in which}

    def shared_by(got: Mapping[str, E.Estimate]) -> Any:
        keep = None
        for e in got.values():
            here = e.cases.index[~e.cases["outcome"].isin(E.NOT_EVALUATED)]
            keep = here if keep is None else keep.intersection(here)
        return keep

    def choice(got: Mapping[str, E.Estimate]) -> ProposalChoice:
        return _choose([_on(shared, n, e, target_s) for n, e in got.items()],
                       measure, len(shared))
    estimates = run(confirmed, every)
    shared = shared_by(estimates)
    observed = choice(estimates)
    missing: Dict[str, int] = {}
    for e in estimates.values():
        for a, n in e.unconfirmed:
            missing[a] = max(n, missing.get(a, 0))
    order = sorted(missing, key=lambda a: (-missing[a], a))

    supposed, decides = None, []
    if order and proposed:
        full = {**{a: E.Needs(tuple(map(str, b)))
                   for a, b in proposed.items()}, **confirmed}
        supposed = choice(run(full, every))
        if (supposed.ahead or supposed.tied) and not observed.ahead:
            for a in [a for a in order if a in proposed][:MAX_TRIED]:
                left = {k: v for k, v in full.items() if k != a}
                then = choice(run(left, proposals))
                if (then.ahead, then.tied) != (supposed.ahead, supposed.tied):
                    decides.append(a)
    any_of = next(iter(estimates.values())).cases.loc[shared]
    was = any_of["before_s"].astype(float)
    return ChangeComparison(
        cases=len(log.cases), shared=len(shared),
        late_before=None if target_s is None else int(
            (was > target_s + 1e-6).sum()),
        excess_before_s=None if target_s is None else float(
            (was - target_s).clip(lower=0).sum()),
        median_before_s=float(was.median()) if len(was) else None,
        measure=measure, observed=observed, supposed=supposed,
        decides=decides, unconfirmed=[(a, missing[a]) for a in order],
        start_unknown=int((~any_of["start_known"].astype(bool)).sum()),
        estimates=estimates)
