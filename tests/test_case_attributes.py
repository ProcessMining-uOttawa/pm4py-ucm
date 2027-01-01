"""The shared projection of case attributes (#383, from #379): which value a
case has, as written, with one spelling and in groups, and whether it is
missing, set after the first event or one of several."""
from __future__ import annotations

import pandas as pd
import pytest

pytest.importorskip("pm4py")

from pm4py_ucm.algo import case_attributes as C  # noqa: E402
from pm4py_ucm.algo.cohorts import (  # noqa: E402
    case_values, cases_by_value, cases_without_value)
from pm4py_ucm.algo.discovery.families.partition import (  # noqa: E402
    partition_log)
from pm4py_ucm.project import compute  # noqa: E402


def log_of(cases):
    """``{case: [site of each event]}``, two or more events an hour apart."""
    t0 = pd.Timestamp("2026-01-05", tz="UTC")
    return pd.DataFrame([
        {"case:concept:name": case, "concept:name": f"Step {i}",
         "time:timestamp": t0 + pd.Timedelta(hours=i), "site": site}
        for case, sites in cases.items() for i, site in enumerate(sites)])


def sites():
    """The example of #379 with a hundred cases of A, so that the one case with
    two values is under the 1 % that an attribute may have, and three more:

    ========  ===============  ===========  =======  =======
    cases     events           source       value    several
    ========  ===============  ===========  =======  =======
    a000-a099 A, A             first event  A        no
    b00-b11   B, B             first event  B        no
    b12-b19   none, B          later event  B        no
    n0        none, none       missing      none     no
    s0        a, A             first event  A        no (two spellings)
    m0        A, B             first event  A        yes
    ========  ===============  ===========  =======  =======
    """
    cases = {f"a{i:03}": ["A", "A"] for i in range(100)}
    cases.update({f"b{i:02}": ["B", "B"] for i in range(12)})
    cases.update({f"b{i:02}": [None, "B"] for i in range(12, 20)})
    cases.update({"n0": [None, None], "s0": ["a", "A"], "m0": ["A", "B"]})
    return log_of(cases)


def test_where_the_value_of_each_case_comes_from():
    got = C.project_case_attribute(sites(), "site")
    assert (got.name, got.kind, got.cases) == ("site", "enumeration", 123)
    assert got.late == [f"b{i:02}" for i in range(12, 20)]
    assert got.missing == ["n0"]
    assert got.with_several == ["m0"]
    assert got.source["s0"] == got.source["m0"] == C.FIRST_EVENT
    # As written, and with the spelling of most cases: 101 write A, one a.
    assert (got.written["s0"], got.value["s0"]) == ("a", "A")
    assert got.value["m0"] == "A" and pd.isna(got.value["n0"])
    by = got.by_value()
    assert {v: len(ids) for v, ids in by.items()} == {"A": 102, "B": 20}
    assert set(by["B"]) == {f"b{i:02}" for i in range(20)}


def test_the_split_counts_the_same_cases():
    """The numbers that a split reports are those of the projection."""
    log = sites()
    got = C.project_case_attribute(log, "site")
    axis, = partition_log(log, ["site"]).attributes
    assert (axis.late_cases, axis.mixed_cases, axis.total_cases) == (
        len(got.late), len(got.with_several), got.cases) == (8, 1, 123)


def test_the_comparison_of_groups_reads_it():
    log = sites()
    got = C.project_case_attribute(log, "site")
    for grouped in (False, True):
        values = case_values(log, "site", grouped=grouped)
        assert cases_by_value(values) == got.by_value(grouped)
        assert cases_without_value(values) == got.missing


def test_rare_values_are_one_group_and_numbers_are_ranges():
    cases = {f"c{i:02}": [f"site {i % 12}"] * 2 for i in range(60)}
    cases.update({f"c{i:02}": ["site 0"] * 2 for i in range(60, 90)})
    log = log_of(cases)
    log["amount"] = log["case:concept:name"].str[1:].astype(int) * 10
    site = C.project_case_attribute(log, "site")
    assert site.value.nunique() == 12
    assert "Other" in set(site.group) and site.group["c00"] == "site 0"
    amount = C.project_case_attribute(log, "amount")
    assert amount.kind == "integer"
    assert amount.written["c07"] == 70
    # Ninety amounts in a few ranges, every case in one.
    assert 1 < amount.group.nunique() < 10 and amount.group.notna().all()


def amounts():
    """108 cases with an amount of 2, 3 or 4 (35 each), and three more:
    one that writes 2 two ways, one whose amount is no number, one without."""
    rows = {f"c{i}": [str(i % 3 + 2)] * 2 for i in range(105)}
    rows.update({"other-spelling": ["2.0", "2"],
                 "unparsed": ["pending", "pending"],
                 "none": [None, None]})
    return log_of(rows).rename(columns={"site": "amount"}), list(rows)


def test_a_number_has_one_spelling_and_what_is_no_number_is_kept():
    log, _ids = amounts()
    got = C.project_case_attribute(log, "amount")
    assert got.kind == "integer"
    assert (got.written["other-spelling"], got.value["other-spelling"]) == (
        "2.0", "2")
    assert not got.several["other-spelling"]
    two = got.by_value()["2"]
    assert len(two) == 36 and "other-spelling" in two
    assert set(two) == set(got.by_value(grouped=True)["2.0"])
    # "pending" is a value, as written, in no group; no value is neither.
    assert (got.written["unparsed"], got.value["unparsed"]) == (
        "pending", "pending")
    assert got.by_value()["pending"] == ["unparsed"]
    assert pd.isna(got.group["unparsed"])
    assert (got.missing, got.unusable) == (["none"], ["unparsed"])
    assert got.without_group == ["unparsed", "none"]


@pytest.mark.parametrize("written, key", [
    ("2", "2"), ("2.0", "2"), (" 2e0 ", "2"), (2, "2"), (2.0, "2"),
    ("0.10", "0.1"), (2.5, "2.5"), ("12345678901234567891",
                                    "12345678901234567891"),
    ("pending", None), (None, None), ("nan", None), (True, None)])
def test_one_way_to_write_a_number(written, key):
    assert C.number_key(written) == key


def test_each_count_selects_the_cases_it_counted():
    """What ``compare_cohorts`` counts as without value, the MCP server's
    ``without_value`` selects; and 2 or 2.0 are the same 36 cases."""
    import pm4py_ucm
    from pm4py_ucm.mcp import server
    log, ids = amounts()
    got = C.project_case_attribute(log, "amount")
    compared = pm4py_ucm.compare_cohorts(log, ids[:54], ids[54:], by="amount")
    chosen, label = server._without_value(log, "amount")
    assert compared.without_value == len(chosen) == 2
    assert chosen == sorted(got.without_group) == sorted(
        cases_without_value(case_values(log, "amount")))
    assert "1 with a value that is not a number, 1 with none" in label
    two = sorted(got.by_value()["2"])
    for value in ("2", "2.0", "2.00"):
        assert server._with_value(log, "amount", value, None)[0] == two
    assert server._with_value(log, "amount", "pending", None)[0] == [
        "unparsed"]
    # With each value apart, "pending" is a value: only "none" has none.
    assert cases_without_value(
        case_values(log, "amount", grouped=False)) == got.missing


def test_what_is_refused():
    log = sites()
    with pytest.raises(ValueError, match="site"):
        C.project_case_attribute(log, "country")
    ids = log["case:concept:name"].astype(object)
    ids[0:2], ids[2:4] = 1, "1"
    log["case:concept:name"] = ids
    with pytest.raises(ValueError, match="same once written"):
        C.project_case_attribute(log, "site")


def test_a_project_reads_the_same_projection():
    log = sites()
    ready = compute.AnalysedLog(log)
    got = compute.case_attribute(ready, "site")
    assert got.by_value() == C.project_case_attribute(log, "site").by_value()
