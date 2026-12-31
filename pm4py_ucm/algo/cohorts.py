"""Two groups of cases compared, overall and within each kind of case.

"Claims that go through the loop take longer" can be true only because the
loop is taken by travel claims, which are long anyway. :func:`compare_cohorts`
keeps the two groups as they are and compares them again among the cases that
share a value of an attribute. It says whether the gap *persists* there, which
is evidence that the attribute does not explain it, and no more: another
attribute, or something the log lacks, still may.

Mining again for each value would change what the groups mean; that is a model
family (:mod:`pm4py_ucm.algo.discovery.families`), a different analysis.

:func:`observed_repetitions` counts how often the cases of a group really
performed an activity, which is not how often a scenario repeats it when it is
run on the model.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from ..util.frames import (
    CalendarLike, LogLike, as_dataframe, case_ids_as_text)
from .scenario_evidence import DurationSummary

#: A gap smaller than this share of the smaller median is no gap.
SAME_WITHIN = 0.05


@dataclass(frozen=True)
class CohortSide:
    """One group, or the part of it with one value."""

    cases: int
    #: Cases with a readable duration, which the median is over.
    measured: int
    median_s: Optional[float]
    #: Total cost over all the cases, as the scenarios' costs are; ``None``
    #: when none of them has a price.
    cost_per_case: Optional[float] = None
    #: Cases with a price for at least one event.
    priced: int = 0


@dataclass(frozen=True)
class CohortGap:
    """The two groups among the cases with one value (or all of them)."""

    value: str
    a: CohortSide
    b: CohortSide

    @property
    def b_minus_a_s(self) -> Optional[float]:
        if self.a.median_s is None or self.b.median_s is None:
            return None
        return self.b.median_s - self.a.median_s

    @property
    def b_minus_a_cost(self) -> Optional[float]:
        if self.a.cost_per_case is None or self.b.cost_per_case is None:
            return None
        return self.b.cost_per_case - self.a.cost_per_case

    @property
    def comparable(self) -> bool:
        """Enough measured cases on both sides to read the difference: the
        rule of the scenarios
        (:attr:`~pm4py_ucm.algo.scenario_evidence.DurationSummary.weakness`)."""
        return not any(DurationSummary(s.cases, s.measured, s.median_s).weakness
                       for s in (self.a, self.b))

    @property
    def direction(self) -> int:
        """1 if B's median is longer, -1 if shorter, 0 if about the same."""
        d = self.b_minus_a_s
        if d is None or self.a.median_s is None or self.b.median_s is None:
            return 0
        least = min(self.a.median_s, self.b.median_s)
        if abs(d) <= SAME_WITHIN * least:
            return 0
        return 1 if d > 0 else -1


@dataclass(frozen=True)
class CohortComparison:
    overall: CohortGap
    #: The attribute compared within, and one gap for each of its values,
    #: the most frequent first; empty without an attribute.
    by: str = ""
    within: List[CohortGap] = field(default_factory=list)
    #: Cases of either group without a value of the attribute.
    without_value: int = 0
    #: ``persists``, ``reverses`` or ``disappears`` (in every value that can
    #: be compared), ``varies``, ``no_gap`` (none overall), or
    #: ``cannot_be_judged``. Empty without an attribute.
    verdict: str = ""
    #: ``{value: value_ref}`` of every case of the log with that value, those
    #: in neither group included.
    refs: Mapping[str, str] = field(default_factory=dict)


def _direction_verdict(overall: CohortGap, within: Sequence[CohortGap]) -> str:
    if not overall.comparable:
        return "cannot_be_judged"
    signs = [g.direction for g in within if g.comparable]
    if len(signs) < 2:
        return "cannot_be_judged"
    if overall.direction == 0:
        return "no_gap" if not any(signs) else "varies"
    if all(s == overall.direction for s in signs):
        return "persists"
    if not any(signs):
        return "disappears"
    if all(s == -overall.direction for s in signs):
        return "reverses"
    return "varies"


def case_values(log_df: LogLike, attribute: str,
                case_id_col: str = "case:concept:name", *,
                grouped: bool = True) -> Any:
    """Each case's value of a case attribute, in groups that can be compared:
    ranges for a number with many values, *Other* for rare ones (*Other (rare
    values)* where the log has an "Other" of its own); or, with
    ``grouped=False``, each value apart. Spellings of one value are one value,
    called by the most frequent of them, as in a split. A case without a value
    has none here either (:func:`cases_without_value`). A Series by case id,
    as text; two different ids that read the same are refused.
    ``ValueError`` names the attributes there are.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    import warnings

    log_df = as_dataframe(log_df)

    from .discovery.families.advisor import _bucket
    from .discovery.families.partition import (
        _resolve_spec, detect_case_attributes, one_spelling)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*case-constant attr.*")
        specs, raw = detect_case_attributes(
            log_df, case_id_col=case_id_col, single_values=True)
    spec = _resolve_spec(attribute, specs)
    assert raw is not None
    values = raw[spec.source_name]
    values = _bucket(values, spec.type) if grouped else (
        one_spelling(values, spec.type).copy())
    values.index = values.index.astype(str)
    if not values.index.is_unique:
        raise ValueError("Two different case ids are the same once written "
                         "as text.")
    return values


def value_ref(cases: Iterable[Any]) -> str:
    """A short name for the cases with one value of an attribute. It stands for
    these very cases: a value can be too long to show, two can look the
    same once shortened, and the cases of a range or of the rare values change
    with the filters."""
    import hashlib
    import json
    text = json.dumps(sorted(map(str, cases)))
    return "g-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def cases_by_value(values: Any) -> Dict[str, List[str]]:
    """``{value: case ids}`` from :func:`case_values`, as texts.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    known = values.dropna()
    return {str(v): [str(c) for c in g.index]
            for v, g in known.groupby(known.map(str), sort=False)}


def cases_without_value(values: Any) -> List[str]:
    """The cases that have no value in :func:`case_values`.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    return [str(c) for c in values.index[values.isna()]]


def cases_with(log_df: LogLike, activity: str, *, times: int = 1,
               case_id_col: str = "case:concept:name") -> List[str]:
    """The cases that perform ``activity`` at least ``times`` times: their
    ids, as texts. ``ValueError`` when two different ids are the same once
    written as text.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    log_df = as_dataframe(log_df)
    # Checked on the whole log: an id is ambiguous whatever it performs.
    ids = case_ids_as_text(log_df[case_id_col])
    # By position: two rows of a table can have the same index label.
    here = (log_df["concept:name"].astype(str) == activity).to_numpy()
    n = ids[here].value_counts()
    return [str(c) for c in n[n >= times].index]


def compare_cohorts(log_df: LogLike, a: Iterable[Any], b: Iterable[Any], *,
                    by: Optional[str] = None, cost_columns: Any = None,
                    calendar: CalendarLike = None,
                    case_id_col: str = "case:concept:name",
                    ) -> CohortComparison:
    """Compare the cases ``a`` with the cases ``b``: medians of the case
    duration, costs per case, and with ``by`` the same within each value of that
    case attribute. The groups must not share a case, and case ids are compared
    as text, so two that read the same are refused (``ValueError``).

    Medians are in seconds, of working time with ``calendar``, over the cases
    with a readable duration (``measured``), and ``None`` when there is none.
    ``cost_per_case`` is the total cost over all the cases of the side, and
    ``None`` when none has a price. A case of neither group is in no figure.
    The verdict is about the direction of the gap in the values that can be
    compared: that it persists says that the attribute does not explain it,
    not what does.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    import pandas as pd

    log_df = as_dataframe(log_df)

    from ..util.timing import case_durations
    from .cost import event_costs, resolve_cost_columns

    set_a, set_b = {str(c) for c in a}, {str(c) for c in b}
    if set_a & set_b:
        raise ValueError(f"The two groups share {len(set_a & set_b)} cases.")
    duration = case_durations(log_df, case_id_col, calendar=calendar)
    duration.index = duration.index.astype(str)
    if not duration.index.is_unique:
        raise ValueError("Two different case ids are the same once written "
                         "as text.")
    cols = resolve_cost_columns(log_df, cost_columns) if cost_columns else []
    cost = None
    if cols:
        cost = event_costs(log_df, cols).groupby(
            log_df[case_id_col].astype(str)).sum(min_count=1)
    frame = pd.DataFrame({"s": duration})
    frame["side"] = ["a" if c in set_a else "b" if c in set_b else ""
                     for c in frame.index]
    frame["cost"] = cost.reindex(frame.index) if cost is not None else None
    frame = frame[frame["side"] != ""]

    def side(d: Any) -> CohortSide:
        got = d["s"].dropna()
        price = pd.to_numeric(d["cost"], errors="coerce").dropna()
        return CohortSide(len(d), len(got),
                    float(got.median()) if len(got) else None,
                    float(price.sum()) / len(d) if len(price) else None,
                    len(price))

    def gap(value: str, d: Any) -> CohortGap:
        return CohortGap(value, side(d[d["side"] == "a"]),
                         side(d[d["side"] == "b"]))

    overall = gap("", frame)
    if not by:
        return CohortComparison(overall)
    values = case_values(log_df, by, case_id_col)
    frame["value"] = values.reindex(frame.index)
    known = frame[frame["value"].notna()]
    order = known["value"].map(str).value_counts()
    within = [gap(v, known[known["value"].map(str) == v])
              for v in sorted(order.index, key=lambda v: (-order[v], v))]
    return CohortComparison(
        overall, by, within, without_value=len(frame) - len(known),
        verdict=_direction_verdict(overall, within),
        refs={v: value_ref(ids)
              for v, ids in cases_by_value(values).items()})


@dataclass(frozen=True)
class Repetition:
    """How often the cases of a group performed one activity."""

    activity: str
    #: Mean executions per case of the group, those without it included.
    per_case: float
    #: Share of the group's cases that performed it more than once.
    repeating: float
    #: Most executions in one case.
    most: int


def observed_repetitions(groups: Mapping[str, Iterable[Any]], log_df: Any,
                         case_id_col: str = "case:concept:name",
                         ) -> Dict[str, Dict[str, Repetition]]:
    """``{group: {activity: Repetition}}``, counted in the log."""
    import pandas as pd

    frame = pd.DataFrame({"case": log_df[case_id_col].astype(str).to_numpy(),
                          "act": log_df["concept:name"].astype(str).to_numpy()})
    counts = frame.groupby(["case", "act"]).size().reset_index(name="n")
    out: Dict[str, Dict[str, Repetition]] = {}
    for name, ids in groups.items():
        cases = {str(c) for c in ids}
        here = counts[counts["case"].isin(cases)]
        n = len(cases) or 1
        rows: List[Tuple[str, Any]] = list(here.groupby("act")["n"])
        out[str(name)] = {str(act): Repetition(
            str(act), float(g.sum()) / n, float((g > 1).sum()) / n,
            int(g.max())) for act, g in rows}
    return out
