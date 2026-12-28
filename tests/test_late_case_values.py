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


# ---- Known against missing, and what is said of the values ------------------

@pytest.mark.parametrize("value, typed", [
    ("A", "enumeration"), (True, "boolean"), ("true", "boolean"),
    (3, "integer")])
def test_cases_with_the_value_against_cases_without(value, typed, tmp_path):
    import pm4py_ucm
    from pm4py_ucm.algo.scenario_traversal import traverse_all
    cases = {f"k{k}": ("PQ", (value, value)) for k in range(4)}
    cases.update({f"n{k}": ("XY", (None, None)) for k in range(3)})
    log = _log(cases)
    label = str(value).lower() if typed == "boolean" else str(value)
    ucm, family = pm4py_ucm.discover_ucm_by_attribute(
        log, "case:site", return_family=True)
    assert family.attributes[0].spec.type == typed
    assert {c.label: c.n_cases for c in family.cells} == {
        label: 4, "Unknown": 3}
    pm4py_ucm.write_ucm(ucm, str(tmp_path / "m.jucm"))
    for model in (ucm, pm4py_ucm.read_ucm(str(tmp_path / "m.jucm"))):
        assert {r.scenario: (r.ok, list(r.responsibilities))
                for r in traverse_all(model)} == {
            label: (True, ["P", "Q"]), "Unknown": (True, ["X", "Y"])}


def test_one_value_everywhere_still_divides_nothing():
    log = _log({f"c{k}": ("PQ", "AA") for k in range(5)})
    with pytest.raises(ValueError, match="nothing to partition on"):
        partition_log(log, ["case:site"])


def test_one_value_is_offered_only_where_cases_are_partitioned():
    log = _log({"a": ("PQ", "AA"), "b": ("PQ", (None, None))})
    assert detect_case_attributes(log, single_values=True)[0]
    assert detect_case_attributes(log)[0] == {}
    assert suggest_splits(log) == []


def test_the_partition_counts_the_late_and_the_mixed_cases(late):
    axis = partition_log(late, ["case:site"], min_cases=1).attributes[0]
    assert (axis.late_cases, axis.mixed_cases) == (8, 0)
    assert axis.value_note == (
        "site: of the 40 cases of the log, before any is left out, 8 have no "
        "value on the first event and take the first one recorded after it.")
    cases = {f"c{k:03}": ("PQ", "AB"[k % 2] * 2) for k in range(400)}
    cases.update(spelled=("PQ", "aA"), late=("PQR", (None, "B", "A")), both=("PQ", "AB"),
                 none=("PQ", (None, None)))
    axis = partition_log(_log(cases), ["case:site"],
                         min_cases=1).attributes[0]
    # "a" and "A" are one value here, as on the axis.
    assert (axis.late_cases, axis.mixed_cases) == (1, 2)
    assert "2 have different values and take" in axis.value_note


@pytest.mark.parametrize("first, expected", [("A", 0), (None, 1)])
def test_events_without_a_case_id_are_counted_as_the_split_does(
        first, expected):
    log = _log({"a": ("PQ", "AA"), "b": ("PQ", "BB"), "x": ("PQ", (first, "A"))})
    log["case:concept:name"] = log["case:concept:name"].where(
        log["case:concept:name"] != "x")
    part = partition_log(log, ["case:site"], min_cases=1)
    assert {c.label: c.n_cases for c in part.cells} == {"A": 2, "B": 1}
    assert part.attributes[0].late_cases == expected


def test_nothing_is_said_when_every_case_has_one_value(late):
    whole = late.assign(**{"case:site": late["case:site"].bfill()})
    assert partition_log(whole, ["case:site"]).attributes[0].value_note == ""


# ---- A split whose figures were calculated by hand --------------------------

#: site: (cases, hours of the review, its cost)
SITES = {"A": (10, 1, 10.0), "B": (10, 10, 100.0), "C": (1, 20, 7.0),
         None: (2, 3, 5.0)}


def _sites():
    monday = pd.Timestamp("2026-01-05 09:00", tz="UTC")
    rows = []
    for site, (n, hours, cost) in SITES.items():
        for k in range(n):
            t = monday + pd.Timedelta(weeks=k)
            for act, h, c in (("Start", 0, 0.0), ("Review", hours, cost)):
                rows.append({
                    "case:concept:name": f"{site}{k}", "concept:name": act,
                    "start_timestamp": t, "case:site": site,
                    "time:timestamp": t + pd.Timedelta(hours=h),
                    "cost:total": c})
    # One case of A takes a path of its own.
    for act in ("Start", "Rare"):
        rows.append({"case:concept:name": "A-rare", "concept:name": act,
                     "start_timestamp": monday, "time:timestamp": monday,
                     "case:site": "A", "cost:total": 0.0})
    return pd.DataFrame(rows)


@pytest.mark.parametrize("drop", [False, True])
@pytest.mark.parametrize("working, hours", [
    (False, {"A": 1, "B": 10, "C": 20, "Unknown": 3}),
    # Nine to five: ten hours from nine hold eight, and so do twenty.
    (True, {"A": 1, "B": 8, "C": 8, "Unknown": 3})])
def test_each_part_has_its_own_figures(drop, working, hours):
    import pm4py_ucm
    from pm4py_ucm.objects.ucm.obj import UCM
    from pm4py_ucm.util.timing import BusinessCalendar
    parameters = {"cost_columns": ["cost:total"], "resource_attribute": False}
    if working:
        parameters["calendar"] = BusinessCalendar()
    ucm, family = pm4py_ucm.discover_ucm_by_attribute(
        _sites(), "case:site", return_family=True, parameters=parameters,
        node_metrics=["frequency", "median_time", "cost_total"],
        prune={"min_cases": 2, "drop_cases": True} if drop else None)
    # Pruning removes a branch, so the one case of C keeps its model.
    assert [(c.label, c.n_cases) for c in family.cells] == [
        ("A", 10 if drop else 11), ("B", 10), ("C", 1), ("Unknown", 2)]
    figures = {}
    for m in ucm.maps[1:]:
        for n in m.nodes:
            if isinstance(n, UCM.RespRef) and n.resp_def.name == "Review":
                here = {d.name: d.value for d in n.metadata}
                figures[m.name] = [
                    float(here[f"perf_{k}"].split("h")[0].split(" ")[0]
                          .replace(",", ""))
                    for k in ("frequency", "median_time", "cost_total")]
    assert figures == {
        "A": [10, hours["A"], 100], "B": [10, hours["B"], 1000],
        "C": [1, hours["C"], 7], "Unknown": [2, hours["Unknown"], 10]}


# ---- What the interfaces say ------------------------------------------------

def test_the_server_says_which_cases_were_given_a_later_value(
        late, tmp_path):
    pytest.importorskip("mcp")
    from tests.test_mcp_review import _session
    late.to_csv(tmp_path / "log.csv", index=False)

    async def steps(call, _client):
        p = (await call("open_log", path="log.csv", columns={
            "case": "case:concept:name", "activity": "concept:name",
            "timestamp": "time:timestamp"}))["project"]
        await call("update_settings", project=p,
                   changes={"split_attribute": "site"})
        return await call("discover_model", project=p)
    said = _session(tmp_path, steps)
    assert "8 have no value on the first event" in said["note"]


def test_the_web_app_offers_one_value_against_none(monkeypatch):
    pytest.importorskip("streamlit")
    from ucm_app import logdata, mining
    from ucm_app.split_ui import split_size
    log = _log({"a": ("PQ", "AA"), "b": ("PQ", (None, None))})
    for module in (mining, logdata):
        monkeypatch.setattr(module, "_filtered_log_df", lambda *_a: log)
    nothing = (b"one-or-none", "xes", None, (), "one-or-none")
    assert mining._split_attributes.__wrapped__(*nothing) == {"case:site": 1}
    rows = logdata._detect_family_attributes.__wrapped__(*nothing)
    assert [(r["attribute"], r["distinct"], r["missing_pct"])
            for r in rows] == [("case:site", 1, 50.0)]
    # A number too, when it is there or not; not when it says how much.
    for values, offered in ((1, None), {"case:site": 1}), ((1, 2), {}):
        some = _log({c: ("PQ", (v, v)) for c, v in zip("ab", values)})
        monkeypatch.setattr(mining, "_filtered_log_df", lambda *_a: some)
        assert mining._split_attributes.__wrapped__(*nothing) == offered
    assert split_size(1) == "with or without a value"
    assert split_size(4) == "4 values"
