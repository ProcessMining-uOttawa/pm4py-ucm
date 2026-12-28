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
  value. Mine one model per value (the bundled CitizenJourneys log, by
  ``service``).
* ``"split or family"`` — the values share their activities but route
  them differently (divergence at least :data:`ROUTING_DIVERGENCE`): a
  split shows one model per
  value side by side, a **model family** compares them — both are worth
  it (devlog by ``primary_intent``, Sepsis by ``SIRSCriteria2OrMore``).
* ``"weak"`` — neither: splitting would reproduce similar models (the
  claims sample on every attribute).

The bar is deliberately low: a user who opens the advisor wants a
candidate, and the rationale says how strong it is.

**Redundant attributes.** A log often carries several attributes that
partition the cases alike — the Sepsis log's diagnostic flags all follow
the same few admission patterns. Each would earn the same verdict on its
own, which reads as "every attribute is recommended". A candidate whose
partition is mostly determined by a better-ranked one (uncertainty
coefficient at least :data:`REDUNDANCY`) is marked ``similar_to`` that
attribute, says so in its rationale and ranks below the distinct ones;
the app's suggestion box lists only the distinct candidates.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .partition import detect_case_attributes, one_spelling

#: An attribute whose values keep at least this share of the activities
#: to themselves separates the log into different processes.
SPLIT_EXCLUSIVE_SHARE = 0.5
#: The partition advisor's divergence from which shared-vocabulary values
#: are said to route their activities differently.
ROUTING_DIVERGENCE = 0.15
#: A candidate whose partition of the cases is determined to this degree
#: by a better-ranked candidate (``I(c; d) / H(c)``, the share of the
#: candidate's own entropy the other explains) is a duplicate of it, not
#: a second suggestion.
REDUNDANCY = 0.6


def _determined_by(c, d) -> float:
    """``I(c; d) / H(c)`` for two aligned categorical Series: 0 when ``d``
    says nothing about ``c``, 1 when ``d`` fixes ``c``. Asymmetric on
    purpose — a boolean is fixed by a 20-valued attribute far more than
    the reverse, and only the reverse makes the latter a duplicate."""
    import math

    import pandas as pd

    both = pd.DataFrame({"c": c, "d": d}).dropna()
    n = len(both)
    if n == 0:
        return 0.0

    def entropy(counts) -> float:
        return -sum((k / n) * math.log(k / n) for k in counts if k)

    h_c = entropy(both["c"].value_counts().values)
    if h_c <= 0:
        return 1.0
    h_cd = 0.0
    for _, g in both.groupby("d"):
        m = len(g)
        h_cd += (m / n) * -sum((k / m) * math.log(k / m)
                               for k in g["c"].value_counts().values if k)
    return max(0.0, min(1.0, (h_c - h_cd) / h_c))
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
    verdict: str            #: ``"split"`` / ``"split or family"`` / ``"weak"``
    rationale: str          #: one sentence a user can act on
    score: float            #: rank key, best first
    #: ``{value: cases}`` for the largest values (at most ten).
    cases_per_value: Dict[str, int] = field(default_factory=dict)
    #: The better-ranked attribute this one partitions the cases like
    #: (``None`` for a distinct candidate).
    similar_to: Optional[str] = None

    def to_row(self) -> Dict[str, Any]:
        """A flat dict for a table."""
        return {
            "attribute": self.label,
            "values": self.n_values,
            "coverage_%": round(self.coverage * 100, 1),
            "exclusive_activities_%": round(self.exclusive_share * 100, 1),
            "vocabulary_per_value_%": round(self.vocabulary_share * 100, 1),
            "control_flow": round(self.divergence, 3),
            "score": round(self.score, 3),
            "verdict": self.verdict,
            "similar_to": self.similar_to or "",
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

    # The control-flow divergence, computed here with the partition
    # advisor's own primitives (bucketed attribute vs. capped variant
    # code), so the number is the advisor's and nothing is swallowed.
    from .advisor import (_bucket, _uncertainty_coefficient, _variant_codes,
                          rank_partition_attributes)

    # One string case id keys everything below (the detector's per-case
    # table and the variant codes index cases differently across pandas
    # versions; aligning on it raised on pandas 2.3).
    case_ids = log_df[case_id_col].astype(str)
    keyed = log_df.assign(**{case_id_col: case_ids})
    variant = _variant_codes(keyed, case_id_col, activity_col, timestamp_col)
    variant = variant[~variant.index.duplicated()]
    # The partition advisor's divergence, by name, so the window and the
    # Family view quote the same number — called on the log as given, as
    # the Family view calls it (its variant ranking breaks ties by case
    # order, so the case id's type changes the figure); an attribute it
    # did not score gets the same measure computed here.
    advised: Dict[str, float] = {
        s.name: float(s.divergence)
        for s in rank_partition_attributes(
            log_df, case_id_col=case_id_col, activity_col=activity_col,
            timestamp_col=timestamp_col, start_timestamp_col=start_timestamp_col)}

    activities = log_df[activity_col].astype(str)
    alphabet = set(activities.unique())
    n_alpha = len(alphabet)
    out: List[SplitCandidate] = []
    partitions: Dict[str, Any] = {}
    for spec in specs.values():
        col = spec.source_name
        if spec.type not in ("enumeration", "boolean") or col.startswith("@@"):
            continue
        if col not in log_df.columns:
            continue
        # The case's value, as the split gives it: the first one that is
        # set, and one spelling for each.
        values = one_spelling(per_case[col], spec.type)
        values.index = values.index.astype(str)
        values = values[~values.index.duplicated()]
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
        div = advised.get(col)
        if div is None:
            aligned = values.reindex(variant.index)
            div = float(_uncertainty_coefficient(_bucket(aligned, spec.type),
                                                 variant))
        cases_per_value = {str(k): int(v) for k, v in
                           present.value_counts().head(10).items()}
        partitions[col] = values.astype(str)

        if exclusive_share >= SPLIT_EXCLUSIVE_SHARE:
            verdict = "split"
            rationale = (f"looks like {n_values} separate processes: "
                         f"{exclusive_share:.0%} of the activities occur under "
                         f"a single value, and a value uses only "
                         f"{vocabulary_share:.0%} of the vocabulary on average")
            # Among separate-process candidates, the one that determines
            # the trace best is the process identifier (service before the
            # ministry that owns it, before the channel it is served on).
            score = 1.0 + 0.7 * div + 0.3 * exclusive_share
        elif div >= ROUTING_DIVERGENCE:
            verdict = "split or family"
            strength = ("strongly" if div >= 0.4 else
                        "clearly" if div >= 0.25 else "somewhat")
            rationale = (f"the {n_values} values share {1 - exclusive_share:.0%} "
                         f"of the activities but route them {strength} "
                         f"differently (control-flow divergence {div:.0%}): a "
                         f"split shows one model per value, a family compares "
                         f"them")
            score = div + 0.25 * exclusive_share
        else:
            verdict = "weak"
            rationale = (f"the values share {1 - exclusive_share:.0%} of the "
                         f"activities and behave alike (divergence {div:.0%}): "
                         f"a split would give similar models")
            score = max(div, exclusive_share) * 0.5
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
    # Duplicates: a non-weak candidate determined by a better-ranked
    # distinct one is marked and demoted below the distinct ones.
    if True:
        distinct: List[SplitCandidate] = []
        for c in out:
            if c.verdict == "weak":
                continue
            for d in distinct:
                try:
                    u = _determined_by(partitions[c.attribute],
                                       partitions[d.attribute])
                except Exception:
                    u = 0.0
                if u >= REDUNDANCY:
                    c.similar_to = d.label
                    c.rationale += (f"; partitions the cases much like "
                                    f"{d.label} ({u:.0%} determined by it)")
                    c.score = round(c.score * 0.5, 4)
                    break
            else:
                distinct.append(c)
        out.sort(key=lambda c: (-c.score, c.label))
    return out


def suggest_split(log_df, **kwargs) -> Optional[SplitCandidate]:
    """The best attribute to split the log on — the first distinct
    candidate whose verdict is not ``"weak"`` — or ``None`` when every
    attribute would give similar models."""
    for c in suggest_splits(log_df, **kwargs):
        if c.verdict != "weak" and not c.similar_to:
            return c
    return None
