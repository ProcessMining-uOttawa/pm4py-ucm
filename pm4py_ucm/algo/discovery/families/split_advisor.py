"""Split advisor — does this log mix several processes, and along which
case attribute would they come apart? (issue #167)

A log that bundles unrelated processes — many public services in one
file, several products handled by different procedures — mines into one
unreadable map: a root choice over fragments that cut across the real
boundaries. The remedy since 0.9.3 is the **split model**
(:func:`~pm4py_ucm.api.discover_ucm_by_attribute`): one model per value of
a case attribute, under a root map with one stub per value. This module
says *whether* a log is such a mixture and *which* attribute separates
it, deterministically and without mining, so the web app can offer the
split with a rationale when the user asks for one.

The evidence, per candidate attribute (a case-constant, categorical
attribute with two or more values):

* **exclusive activities** — the share of the log's activities that occur
  under **one value only**. Separate processes have separate vocabularies:
  on a log of 55 services most activities belong to one service. A
  process with variants shares its vocabulary across values.
* **vocabulary per value** — how much of the alphabet an average value
  uses (small when the values are different processes).
* **control-flow divergence** — the partition advisor's normalised mutual
  information between the attribute and the trace variant
  (:func:`~.advisor.rank_partition_attributes`), for the attributes that
  share a vocabulary but route it differently.

The verdict per attribute:

* ``"split"`` — the values are (nearly) separate processes: at least
  :data:`SPLIT_EXCLUSIVE_SHARE` of the activities are exclusive to one
  value. Mine one model per value.
* ``"family"`` — the values share most activities but behave
  differently (divergence at least :data:`FAMILY_DIVERGENCE`): a
  **model family** compares them better than a split, which would only
  repeat one skeleton.
* ``"weak"`` — neither: splitting would reproduce similar models.

Thresholds are deliberately simple and documented; the reference cases
are a union of unrelated processes (flagged) and the bundled claims,
devlog and IssueTracker logs (not flagged).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .partition import detect_case_attributes

#: An attribute whose values keep at least this share of the activities
#: to themselves separates the log into different processes.
SPLIT_EXCLUSIVE_SHARE = 0.5
#: Below this share of exclusive activities the values share a
#: vocabulary; with enough control-flow divergence that is a family.
FAMILY_EXCLUSIVE_SHARE = 0.25
#: The partition advisor's divergence from which shared-vocabulary values
#: are said to behave differently.
FAMILY_DIVERGENCE = 0.15
#: Categorical attributes with more values than this are not offered (the
#: app's own cap for the split control).
DEFAULT_MAX_VALUES = 200


@dataclass
class SplitCandidate:
    """One case attribute the log could be split on, with its evidence."""

    attribute: str          #: source column, e.g. ``"case:service"``
    label: str              #: display name (without a ``case:`` prefix)
    n_values: int           #: distinct values (cases with a value)
    coverage: float         #: fraction of cases that have a value
    n_activities: int       #: the log's activities (the alphabet)
    exclusive_share: float  #: activities occurring under one value only
    vocabulary_share: float  #: mean share of the alphabet a value uses
    divergence: float       #: control-flow divergence (advisor), 0..1
    verdict: str            #: ``"split"`` / ``"family"`` / ``"weak"``
    rationale: str          #: one sentence a user can act on
    score: float            #: rank key, best first
    #: ``{value: cases}`` for the largest values (at most ten).
    cases_per_value: Dict[str, int] = field(default_factory=dict)

    def to_row(self) -> Dict[str, Any]:
        """A flat dict for a table."""
        return {
            "attribute": self.label,
            "values": self.n_values,
            "coverage_%": round(self.coverage * 100, 1),
            "exclusive_activities_%": round(self.exclusive_share * 100, 1),
            "vocabulary_per_value_%": round(self.vocabulary_share * 100, 1),
            "control_flow": round(self.divergence, 3),
            "verdict": self.verdict,
            "rationale": self.rationale,
        }


def suggest_splits(
    log_df,
    *,
    case_id_col: str = "case:concept:name",
    activity_col: str = "concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: str = "start_timestamp",
    max_values: int = DEFAULT_MAX_VALUES,
) -> List[SplitCandidate]:
    """Every attribute the log could be split on, best first, with the
    evidence and a verdict (see the module docstring). ``[]`` when the log
    has no categorical case attribute with two or more values."""
    import warnings

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*case-constant attributes.*")
        specs, per_case = detect_case_attributes(
            log_df, case_id_col=case_id_col, max_enum_cardinality=max_values)
    if not specs or per_case is None or per_case.empty:
        return []

    # The advisor's divergence, for the shared-vocabulary verdict. Its own
    # detection buckets attributes; we only read the score by name.
    divergence: Dict[str, float] = {}
    try:
        from .advisor import rank_partition_attributes
        for s in rank_partition_attributes(
                log_df, case_id_col=case_id_col, activity_col=activity_col,
                timestamp_col=timestamp_col,
                start_timestamp_col=start_timestamp_col):
            divergence[s.name] = float(s.divergence)
    except Exception:  # pragma: no cover - the advisor is optional here
        divergence = {}

    activities = log_df[activity_col].astype(str)
    alphabet = set(activities.unique())
    n_alpha = len(alphabet)
    case_ids = log_df[case_id_col].astype(str)
    n_cases = int(case_ids.nunique())
    out: List[SplitCandidate] = []
    for spec in specs.values():
        col = spec.source_name
        if spec.type not in ("enumeration", "boolean") or col.startswith("@@"):
            continue
        if col not in per_case.columns:
            continue
        values = per_case[col]
        present = values.dropna()
        n_values = int(present.nunique())
        if n_values < 2 or n_values > max_values:
            continue
        coverage = float(len(present) / len(values)) if len(values) else 0.0
        # The value of each event's case (per_case is indexed by case id).
        by_case = present.astype(str)
        by_case.index = by_case.index.astype(str)
        event_value = case_ids.map(by_case)
        keep = event_value.notna()
        if not keep.any():
            continue
        sets = {str(v): set(a) for v, a in
                activities[keep].groupby(event_value[keep]).unique().items()}
        counts: Dict[str, int] = {}
        for s in sets.values():
            for a in s:
                counts[a] = counts.get(a, 0) + 1
        exclusive = sum(1 for a, c in counts.items() if c == 1)
        exclusive_share = exclusive / n_alpha if n_alpha else 0.0
        vocabulary_share = (sum(len(s) for s in sets.values())
                            / (len(sets) * n_alpha)) if sets and n_alpha else 0.0
        div = divergence.get(col, 0.0)
        cases_per_value = {str(k): int(v) for k, v in
                           present.value_counts().head(10).items()}

        if exclusive_share >= SPLIT_EXCLUSIVE_SHARE:
            verdict = "split"
            rationale = (f"looks like {n_values} separate processes: "
                         f"{exclusive_share:.0%} of the activities occur under "
                         f"a single value, and a value uses only "
                         f"{vocabulary_share:.0%} of the vocabulary on average")
            score = 1.0 + exclusive_share
        elif exclusive_share <= FAMILY_EXCLUSIVE_SHARE and div >= FAMILY_DIVERGENCE:
            verdict = "family"
            rationale = (f"the values share {1 - exclusive_share:.0%} of the "
                         f"activities but route them differently (control-flow "
                         f"divergence {div:.0%}): a model family compares them; "
                         f"a split would repeat one skeleton")
            score = 0.5 + div
        else:
            verdict = "weak"
            rationale = (f"the values share {1 - exclusive_share:.0%} of the "
                         f"activities and behave alike (divergence {div:.0%}): "
                         f"a split would give similar models")
            score = exclusive_share * 0.5 + div * 0.25
        if coverage < 0.8:
            rationale += f"; only {coverage:.0%} of the cases have a value"
            score *= 0.75
        out.append(SplitCandidate(
            attribute=col,
            label=col[len("case:"):] if col.startswith("case:") else col,
            n_values=n_values, coverage=coverage, n_activities=n_alpha,
            exclusive_share=exclusive_share, vocabulary_share=vocabulary_share,
            divergence=div, verdict=verdict, rationale=rationale,
            score=round(score, 4), cases_per_value=cases_per_value))
    out.sort(key=lambda c: (-c.score, c.label))
    return out


def suggest_split(log_df, **kwargs) -> Optional[SplitCandidate]:
    """The attribute to split the log on, or ``None`` when no attribute
    separates it into different processes (a family-like or weak
    attribute is not a split suggestion)."""
    for c in suggest_splits(log_df, **kwargs):
        if c.verdict == "split":
            return c
    return None
