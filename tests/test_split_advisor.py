"""The split advisor (issue #167): a union of unrelated processes is
flagged with the attribute that separates them; a process with variants
is not; a shared vocabulary routed differently is a family."""
import os
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from pm4py_ucm.algo.discovery.families.split_advisor import (
    SplitCandidate, suggest_split, suggest_splits)

_T0 = pd.Timestamp("2026-01-01")
_ROOT = Path(__file__).resolve().parent.parent


def _cases(service, acts, n, offset=0):
    rows = []
    for k in range(n):
        cid = f"{service}-{k + offset}"
        for i, a in enumerate(acts):
            rows.append({"case:concept:name": cid, "concept:name": a,
                         "case:service": service,
                         "case:channel": "web" if k % 2 == 0 else "desk",
                         "time:timestamp": _T0 + pd.Timedelta(hours=i + 24 * k)})
    return rows


def _mixture():
    """Three services with disjoint vocabularies, one channel attribute
    that every service shares."""
    return pd.DataFrame(
        _cases("passport", ["Apply", "Verify identity", "Print", "Deliver"], 12)
        + _cases("tax", ["File", "Assess", "Notify", "Pay"], 10)
        + _cases("permit", ["Request", "Inspect", "Approve", "Issue"], 8))


def _variants():
    """One process, two segments that share every activity but route
    differently: a family, not a mixture."""
    fast = ["Register", "Check", "Close"]
    slow = ["Register", "Check", "Review", "Check", "Close"]
    return pd.DataFrame(_cases("gold", fast, 15) + _cases("basic", slow, 15, 100))


def test_a_union_of_processes_is_flagged_on_the_separating_attribute():
    s = suggest_split(_mixture())
    assert isinstance(s, SplitCandidate)
    assert s.label == "service" and s.verdict == "split"
    assert s.n_values == 3 and s.exclusive_share == 1.0
    assert abs(s.vocabulary_share - 1 / 3) < 1e-9
    assert s.cases_per_value == {"passport": 12, "tax": 10, "permit": 8}
    assert "3 separate processes" in s.rationale and "100%" in s.rationale
    row = s.to_row()
    assert row["verdict"] == "split" and row["exclusive_activities_%"] == 100.0


def test_a_shared_attribute_of_the_same_log_is_not_a_split():
    ranked = suggest_splits(_mixture())
    by = {c.label: c for c in ranked}
    assert [c.label for c in ranked][0] == "service"
    assert by["channel"].verdict != "split"
    assert by["channel"].exclusive_share == 0.0


def test_variants_of_one_process_are_split_or_family_never_separate():
    """Two segments sharing every activity but routed differently: worth
    a split (side by side) or a family (compared), never 'separate
    processes'."""
    by = {c.label: c for c in suggest_splits(_variants())}
    seg = by["service"]
    assert seg.verdict == "split or family" and seg.exclusive_share < 0.5
    assert "route them" in seg.rationale
    assert suggest_split(_variants()).label == "service"


def test_no_categorical_attribute_means_no_suggestion():
    df = _mixture().drop(columns=["case:service", "case:channel"])
    assert suggest_splits(df) == [] and suggest_split(df) is None


def _sample(name):
    p = _ROOT / "web" / "samples" / name
    if not p.exists():
        pytest.skip(f"{name} not bundled")
    pm4py = pytest.importorskip("pm4py")
    if name.endswith(".zip"):
        with zipfile.ZipFile(p) as z:
            inner = [n for n in z.namelist() if n.endswith(".xes")][0]
            target = _ROOT / "demo" / inner
            if not target.exists():
                z.extract(inner, _ROOT / "demo")
            return pm4py.read_xes(str(target))
    if name.endswith(".csv"):
        return pd.read_csv(p)
    return pm4py.read_xes(str(p))


def test_the_claims_sample_has_no_candidate():
    """Every attribute of the claims sample shares the activities and
    behaves alike: nothing to split on."""
    log = _sample("ClaimsPaymentLog.zip")
    assert suggest_split(log) is None
    assert all(c.verdict == "weak" for c in suggest_splits(log))


def test_devlog_offers_primary_intent():
    """The maintainer's reference: primary_intent routes the devlog's
    activities differently enough to be a split (or family) candidate."""
    log = pd.read_csv(_ROOT / "web" / "samples" / "devlog.csv")
    log["time:timestamp"] = pd.to_datetime(log["time:timestamp"], utc=True,
                                           format="mixed")
    best = suggest_split(log)
    assert best is not None and best.verdict == "split or family"
    # Among the window's top three distinct candidates: the advisor's
    # divergence breaks ties by case order, so pandas versions swap
    # primary_intent and concern for first place (0.26 vs 0.25).
    top = [c.label for c in suggest_splits(log)
           if c.verdict != "weak" and not c.similar_to][:3]
    assert "primary_intent" in top, top


def test_the_citizen_journeys_sample_splits_by_service():
    """The issue's reference log: 55 government services in one file, one
    case per service instance, 437 activities. The split advisor must
    name ``service`` as separate processes."""
    log = _sample("CitizenJourneys.xes.gz")
    s = suggest_split(log)
    assert s is not None and s.verdict == "split"
    assert s.label == "service" and s.n_values == 55
    assert s.exclusive_share >= 0.8 and s.divergence >= 0.7


def test_a_duplicate_attribute_is_marked_not_suggested_twice():
    """An attribute that partitions the cases like a better-ranked one
    (the Sepsis log's diagnostic flags) is marked similar to it, demoted,
    and never the suggestion."""
    df = _variants()
    df["case:tier"] = df["case:service"].map({"gold": "premium", "basic": "standard"})
    ranked = suggest_splits(df)
    by = {c.label: c for c in ranked}
    first, second = ("service", "tier") if ranked[0].label == "service" else ("tier", "service")
    assert by[first].similar_to is None
    assert by[second].similar_to == first
    assert "partitions the cases much like" in by[second].rationale
    assert ranked.index(by[second]) > ranked.index(by[first])
    assert suggest_split(df).label == first
    assert by[second].to_row()["similar_to"] == first
