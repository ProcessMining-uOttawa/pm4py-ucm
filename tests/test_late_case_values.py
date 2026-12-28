"""Which value a case has when its first event has none.

Cases are grouped (splits, families, dashboards, comparisons) by the first
value that is set. A mined condition, and a reason for a wait, use the first
event only: a value recorded later may not have been known by then.
"""
import pandas as pd
import pytest

from pm4py_ucm.algo.cohorts import case_values
from pm4py_ucm.algo.dashboards import predicate_case_ids
from pm4py_ucm.algo.discovery.families import suggest_splits
from pm4py_ucm.algo.discovery.families.partition import (
    detect_case_attributes, partition_log)
from pm4py_ucm.algo.discovery.scenarios.decision_mining import (
    extract_case_features)


def _log(cases, column="case:site"):
    """``{case: (activities, value on each event)}`` as a log."""
    start = pd.Timestamp("2026-01-05", tz="UTC")
    return pd.DataFrame([
        {"case:concept:name": case, "concept:name": a, column: v,
         "time:timestamp": start + pd.Timedelta(days=n, hours=i)}
        for n, (case, (acts, values)) in enumerate(cases.items())
        for i, (a, v) in enumerate(zip(acts, values))])


@pytest.fixture
def late():
    """20 cases of A and 20 of B; 8 of B have no site on the first event."""
    cases = {f"a{k:02}": ("PQR", "AAA") for k in range(20)}
    cases.update({f"b{k:02}": ("XYZ", (None if k < 8 else "B", "B", "B"))
                  for k in range(20)})
    return _log(cases)


def _groups(log, **options):
    cells = partition_log(log, ["case:site"], min_cases=1, **options).cells
    return {c.label: sorted(c.case_ids) for c in cells}


def test_the_split_counts_the_cases_the_advisor_announced(late):
    announced = suggest_splits(late)[0].cases_per_value
    made = {k: len(v) for k, v in _groups(late).items()}
    assert made == announced == {"A": 20, "B": 20}


def test_every_grouping_reads_the_same_value(late):
    b = {f"b{k:02}" for k in range(20)}
    values = case_values(late, "site")
    assert set(values.index[values == "B"]) == b
    assert set(predicate_case_ids(late, 'attr("site") == "B"')) == b


def test_the_split_model_holds_the_late_cases(late):
    from pm4py_ucm import discover_ucm_by_attribute
    got = discover_ucm_by_attribute(late, "case:site")
    model = got[0] if isinstance(got, tuple) else got
    assert {"X", "Y", "Z"} <= {r.name for r in model.responsibilities}
    assert not any("Unknown" in m.name for m in model.maps)


def test_a_value_missing_everywhere_is_still_unknown(late):
    none = _log({"n0": ("PQR", (None, None, None))})
    log = pd.concat([late, none], ignore_index=True)
    assert _groups(log)["Unknown"] == ["n0"]


def test_the_first_value_set_counts_when_a_case_has_several():
    """Up to one case in a hundred may have two values."""
    cases = {f"c{k:03}": ("PQ", "AA" if k % 2 else "BB") for k in range(198)}
    cases["late"] = ("PQR", (None, "B", "A"))
    cases["both"] = ("PQ", "AB")
    log = _log(cases)
    got = _groups(log)
    assert "late" in got["B"] and "both" in got["A"]


def test_numbers_and_booleans_are_filled_too():
    cases = {f"c{k}": ("PQ", (None if k % 3 == 0 else float(k), float(k)))
             for k in range(12)}
    _, raw = detect_case_attributes(_log(cases, "amount"))
    assert raw["amount"].tolist() == [float(k) for k in range(12)]
    cases = {f"c{k}": ("PQ", (None if k < 3 else k % 2 == 0, k % 2 == 0))
             for k in range(12)}
    specs, raw = detect_case_attributes(_log(cases, "urgent"))
    assert [s.type for s in specs.values()] == ["boolean"]
    assert raw["urgent"].tolist() == [k % 2 == 0 for k in range(12)]


def test_a_mined_condition_keeps_to_the_first_event(late):
    raw = extract_case_features(late)[3]
    assert int(raw["case:site"].isna().sum()) == 8


def test_an_attribute_recorded_later_explains_no_condition_and_no_wait():
    """The outcome is on the last event: cases can be split on it, but it
    cannot be why they waited, nor why they took a branch."""
    from pm4py_ucm.algo.waiting import explain_waiting
    start = pd.Timestamp("2026-01-05", tz="UTC")
    rows = []
    for k in range(60):
        slow = k % 2 == 0
        t = start + pd.Timedelta(days=k)
        for a, h, v in (("P", 0, None), ("Q", 90 if slow else 2, None),
                        ("R", 91, "bad" if slow else "good")):
            at = t + pd.Timedelta(hours=h)
            rows.append({"case:concept:name": f"c{k:02}", "concept:name": a,
                         "start_timestamp": at, "time:timestamp": at,
                         "outcome": v})
    log = pd.DataFrame(rows)
    assert {c.label for c in partition_log(
        log, ["outcome"], min_cases=1).cells} == {"bad", "good"}
    with pytest.warns(UserWarning):
        assert extract_case_features(log)[1] == {}
    reasons = {r.name: r for r in explain_waiting(log, "P", "Q").reasons}
    assert reasons["case_attributes"].figures.get("attribute") != "outcome"


def test_a_log_without_gaps_is_read_as_before(late):
    whole = late.assign(**{"case:site": late["case:site"].bfill(),
                           "level": 3})
    whole["level"] = whole.groupby("case:concept:name").ngroup() % 7
    before = detect_case_attributes(whole, late_values=False)[1]
    after = detect_case_attributes(whole)[1]
    pd.testing.assert_frame_equal(before, after)
