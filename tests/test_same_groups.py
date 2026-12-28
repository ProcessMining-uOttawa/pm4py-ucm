"""A value of a case attribute stands for the same cases in every tool: the
split, the advisors, the comparison of groups, the dashboards and the
server (#379, second review)."""
from __future__ import annotations

import pandas as pd
import pytest

from pm4py_ucm.algo.cohorts import (
    case_values, cases_by_value, cases_without_value)
from pm4py_ucm.algo.dashboards.engine import predicate_case_ids
from pm4py_ucm.algo.discovery.families import suggest_splits
from pm4py_ucm.algo.discovery.families.advisor import (
    rank_partition_attributes)
from pm4py_ucm.algo.discovery.families.partition import (
    detect_case_attributes, partition_log)

T0 = pd.Timestamp("2026-01-01", tz="UTC")


def _log(cases, column="site"):
    return pd.DataFrame([
        {"case:concept:name": c, "concept:name": str(i), column: v,
         "time:timestamp": T0 + pd.Timedelta(hours=i)}
        for c, values in cases.items() for i, v in enumerate(values)])


def _cells(log, **kw):
    return {c.label: set(c.case_ids)
            for c in partition_log(log, ["site"], **kw).cells}


LOGS = {
    "spellings": {"a": "AA", "a2": "aa", "b": "BB", "m": [None] * 2},
    "words": {"a": ["TRUE"] * 2, "b": ["true"] * 2, "c": [" false "] * 2,
              "m": [None] * 2},
    "digits": {"a": ["1"] * 2, "b": ["0"] * 2, "m": [None] * 2},
    "native": {"a": [True] * 2, "b": [False] * 2, "m": [None] * 2},
    "whole": {"a": [1] * 2, "b": [0] * 2, "m": [None] * 2},
    "late": {"a": "AA", "a2": [None, "a"], "b": "BB", "m": [None] * 2},
    "one value": {"a": "AA", "a2": "aa", "m": [None] * 2},
    "one flag": {"a": ["true"] * 2, "m": [None] * 2},
    "one number": {"a": [1] * 2, "m": [None] * 2},
}


@pytest.mark.parametrize("name", LOGS)
def test_a_group_has_the_same_cases_everywhere(name):
    log = _log(LOGS[name])
    cells = _cells(log)
    assert cells.pop("Unknown") == {"m"}
    groups = {frozenset(ids) for ids in cells.values()}
    assert set().union(*groups) == set(LOGS[name]) - {"m"}
    for grouped in (True, False):
        values = case_values(log, "site", grouped=grouped)
        assert {frozenset(v) for v in cases_by_value(values).values()
                } == groups
        assert cases_without_value(values) == ["m"]
    assert set(predicate_case_ids(log, 'has_value("site")')) == (
        set(LOGS[name]) - {"m"})
    assert set(predicate_case_ids(log, 'not has_value("site")')) == {"m"}
    # The advisors count the same cases, and do not suggest one value.
    advised = suggest_splits(log)
    if len(groups) == 1:
        assert advised == []
    else:
        assert sorted(advised[0].cases_per_value.values()) == sorted(
            map(len, groups))
        assert rank_partition_attributes(log)[0].n_values == len(groups)


def test_without_an_unknown_group_only_missing_values_are_dropped():
    for name in ("words", "digits", "native", "whole"):
        got = partition_log(_log(LOGS[name]), ["site"], unknown_bucket=False)
        assert (got.covered_cases, got.dropped_cases) == (
            len(LOGS[name]) - 1, 1)


@pytest.mark.parametrize("other, unknown, cells, dropped", [
    (True, True, {"A": {"a"}, "Other": {"b", "c"}, "Unknown": {"m"}}, 0),
    (False, True, {"A": {"a"}, "Unknown": {"m"}}, 2),
    (True, False, {"A": {"a"}, "Other": {"b", "c"}}, 1),
    (False, False, {"A": {"a"}}, 3)])
def test_a_rare_value_is_never_a_missing_one(other, unknown, cells, dropped):
    log = _log({"a": "AA", "b": "BB", "c": "CC", "m": [None] * 2})
    got = partition_log(log, ["site"], max_values_per_attribute=2,
                        other_bucket=other, unknown_bucket=unknown)
    assert {c.label: set(c.case_ids) for c in got.cells} == cells
    assert got.dropped_cases == dropped
    assert got.covered_cases + dropped == got.total_cases == 4


# ---- When does a case have several values? ----------------------------------

@pytest.mark.parametrize("values, column", [
    (("A", "a"), "site"), (("1", "TRUE"), "flag"), (("7", "7.0"), "level")])
def test_two_spellings_of_a_value_are_one(values, column):
    others = {"site": "BB", "flag": ["0"] * 2, "level": ["9"] * 2}[column]
    log = _log({"x": values, "y": others}, column)
    axis = partition_log(log, [column]).attributes[0]
    assert (axis.mixed_cases, axis.value_note) == (0, "")
    # Mined conditions read the values as they are written, as before.
    assert detect_case_attributes(log, late_values=False)[0] == {}


def test_letters_can_be_told_apart_but_not_the_forms_of_a_boolean():
    with pytest.raises(ValueError, match="No usable"):
        partition_log(_log({"x": "Aa", "y": "BB"}), ["site"],
                      ignore_value_case=False)
    log = _log({"x": ["TRUE", "true"], "y": ["false"] * 2})
    assert len(partition_log(log, ["site"],
                             ignore_value_case=False).cells) == 2


@pytest.mark.parametrize("mixed, usable", [(1, True), (2, False)])
def test_one_case_in_a_hundred_may_have_different_values(mixed, usable):
    cases = {f"m{k}": "AB" for k in range(mixed)}
    cases.update({f"c{k}": "AB"[k % 2] * 2 for k in range(100 - mixed)})
    if usable:
        axis = partition_log(_log(cases), ["site"]).attributes[0]
        assert axis.mixed_cases == mixed
    else:
        with pytest.raises(ValueError, match="No usable"):
            partition_log(_log(cases), ["site"])


def test_the_note_says_what_its_counts_are_a_part_of():
    cases = {f"c{k}": "AB"[k % 2] * 2 for k in range(200)}
    cases.update(mixed="AB", late=[None, "A"])
    got = partition_log(_log(cases), ["site"],
                        include_values={"site": ["B"]})
    assert got.covered_cases == 100
    assert got.attributes[0].value_note == (
        "site: of the 202 cases of the log, before any is left out, 1 has no "
        "value on the first event and takes the first one recorded after it; "
        "1 has different values and takes the first one.")


# ---- The dashboards keep the log's spelling ---------------------------------

def test_a_filter_tells_spellings_apart():
    log = _log(LOGS["spellings"])
    assert set(predicate_case_ids(log, 'attr("site") == "A"')) == {"a"}


def test_an_unknown_attribute_has_no_answer():
    from pm4py_ucm.algo.dashboards.formula import parse, unknown_names
    log = _log(LOGS["spellings"])
    for text in ('has_value("ward")', 'not has_value("ward")'):
        assert list(predicate_case_ids(log, text)) == []
        assert unknown_names(parse(text), [], ["site"]) == ["attr:ward"]


# ---- The server -------------------------------------------------------------

def test_the_server_compares_the_cases_with_a_value_and_without(tmp_path):
    pytest.importorskip("mcp")
    from tests.test_mcp_review import _session
    cases = {f"a{k}": "AA" if k % 2 else "aa" for k in range(11)}
    cases.update({f"m{k}": [None] * 2 for k in range(9)})
    _log(cases).to_csv(tmp_path / "log.csv", index=False)

    async def steps(call, client):
        p = (await call("open_log", path="log.csv", columns={
            "case": "case:concept:name", "activity": "concept:name",
            "timestamp": "time:timestamp"}))["project"]
        said = await call("describe_log", project=p)
        with_or_without = await call(
            "compare_cohorts", source=p,
            a={"attribute": "site", "value": "a"},
            b={"attribute": "site", "without_value": True})
        both = await client.call_tool("compare_cohorts", {
            "source": p, "a": {"attribute": "site", "value": "A",
                               "without_value": True},
            "b": {"attribute": "site", "without_value": True}})
        assert both.is_error
        await call("update_settings", project=p,
                   changes={"split_attribute": "site"})
        model = await call("discover_model", project=p)
        return said, with_or_without, model
    said, got, model = _session(tmp_path, steps)
    [site] = [a for a in said["attributes"] if a["attribute"] == "site"]
    assert (site["distinct_values"], site["cases_with_a_value"]) == (1, 11)
    assert site["frequent_values"] == [
        {"value": "a", "cases": 11, "also_written": ["A"]}]
    text = str(got)
    assert "'cases': 11" in text and "'cases': 9" in text
    assert "no value of site" in text
    assert model["cases"] == 20
