"""The shared projection of case attributes (#383, from #379): which value a
case has, as written, with one spelling and in groups, and whether it is
missing, set after the first event or one of several."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("pm4py")

ROOT = Path(__file__).resolve().parent.parent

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
    ("-0.50", "-0.5"), ("0", "0"), ("-0.0", "0"), ("100", "100"),
    ("1e2", "100"), ("1.5e-3", "0.0015"), ("2.00", "2"),
    ("pending", None), (None, None), ("nan", None), (True, None)])
def test_one_way_to_write_a_number(written, key):
    assert C.number_key(written) == key


def test_the_digits_written_count_whatever_the_decimal_context():
    """With a precision of four digits, ``normalize`` makes 12.341 and
    12.342 one number; so does the usual one for numbers of thirty."""
    import decimal
    long = ["1.23456789012345678901234567891",
            "1.23456789012345678901234567892"]
    assert len(set(map(C.number_key, long))) == 2
    cases = {f"a{i}": ["12.341"] * 2 for i in range(40)}
    cases.update({f"b{i}": ["12.342"] * 2 for i in range(40)})
    cases.update({f"c{i}": ["13.0"] * 2 for i in range(40)})
    cases.update({"d0": ["13.00", "1.3e1"]})
    log = log_of(cases).rename(columns={"site": "amount"})
    usual = case_values(log, "amount", grouped=False)
    with decimal.localcontext() as context:
        context.prec = 4
        narrow = case_values(log, "amount", grouped=False)
        assert C.number_key("12.341") != C.number_key("12.342")
    for values in (usual, narrow):
        assert {v: len(ids) for v, ids in cases_by_value(values).items()
                } == {"12.341": 40, "12.342": 40, "13": 41}


def test_where_a_value_comes_from_is_asked_for():
    """A list of attributes is made without origins: asking for them says
    so, and with them the cases are given."""
    log = sites()
    plain = compute.case_attributes(log)["site"]
    for ask in ("late", "with_several"):
        with pytest.raises(ValueError, match="without origins"):
            getattr(plain, ask)
    full = compute.case_attributes(log, origins=True)["site"]
    assert full.with_several == ["m0"]
    assert full.late == [f"b{i:02}" for i in range(12, 20)]


def test_a_value_that_the_server_describes_selects_the_cases_it_counts(
        tmp_path):
    """What ``describe_log`` lists for an attribute is the projection: the
    count beside a value is the number of cases that the value selects."""
    pytest.importorskip("mcp")
    from tests.test_mcp_review import _session
    log, _ids = amounts()
    log.to_csv(tmp_path / "log.csv", index=False)
    got = C.project_case_attribute(log, "amount")

    async def steps(call, _client):
        p = (await call("open_log", path="log.csv", columns={
            "case": "case:concept:name", "activity": "concept:name",
            "timestamp": "time:timestamp"}))["project"]
        said = await call("describe_log", project=p)
        [row] = [a for a in said["attributes"] if a["attribute"] == "amount"]
        chosen = {}
        for listed in row["frequent_values"]:
            answer = await call(
                "compare_cohorts", source=p,
                a={"attribute": "amount", "value": listed["value"]},
                b={"attribute": "amount", "without_value": True})
            chosen[listed["value"]] = answer["overall"]["a"]["cases"]
        return row, chosen
    row, chosen = _session(tmp_path, steps)
    assert row["distinct_values"] == got.distinct == 4
    assert row["cases_with_a_value"] == 107
    listed = {v["value"]: v["cases"] for v in row["frequent_values"]}
    assert listed == chosen == {"2": 36, "3": 35, "4": 35}
    [two] = [v for v in row["frequent_values"] if v["value"] == "2"]
    assert two["also_written"] == ["2.0"]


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


def _web_and_server(monkeypatch, log):
    """What the web app and the MCP server choose on ``log``: the app's
    filter, its split, its lists of attributes, and the server's groups."""
    pytest.importorskip("streamlit")
    pytest.importorskip("mcp")
    # The app's package is in web/, which nothing else here needs: these
    # tests must pass when run alone.
    monkeypatch.syspath_prepend(str(ROOT / "web"))
    from pm4py_ucm.mcp import server
    from pm4py_ucm.project.filters import apply_log_filters
    from ucm_app import logdata, mining
    for module in (mining, logdata):
        monkeypatch.setattr(module, "_filtered_log_df", lambda *_a: log)
    nothing = (b"fixture", "xes", None, (), "fixture")

    def kept(formula):
        left = apply_log_filters(log, (("attr_expr", formula),))
        return sorted(set(left["case:concept:name"].astype(str)))

    def cells(attribute):
        part = partition_log(log, [attribute], max_values_per_attribute=200)
        return {c.values[0].label: sorted(c.case_ids) for c in part.cells}

    def chosen(attribute, value):
        return server._with_value(log, attribute, value, None)[0]

    def without(attribute):
        return server._without_value(log, attribute)[0]

    listed = {
        "filter": {r["name"]: r for r in
                   logdata._case_attribute_info.__wrapped__(*nothing)},
        "family": {r["attribute"]: r for r in
                   logdata._detect_family_attributes.__wrapped__(*nothing)},
        "split": mining._split_attributes.__wrapped__(*nothing)}
    return kept, cells, chosen, without, listed


def test_the_web_app_and_the_server_choose_the_same_cases(monkeypatch):
    """The acceptance check of #383, on a number: the cases with an amount
    of two, those without a usable one, and the one that is no number."""
    log, _ids = amounts()
    kept, cells, chosen, without, listed = _web_and_server(monkeypatch, log)
    got = compute.case_attribute(compute.AnalysedLog(log), "amount")
    two = sorted(got.ids_of("2.0"))
    assert len(two) == 36 and "other-spelling" in two
    assert kept('attr("amount") == 2') == two
    assert kept('attr("amount") == "2.0"') == two
    assert cells("amount")["2"] == two
    assert chosen("amount", "2") == chosen("amount", "2.0") == two
    # No usable value: none at all, or one that is no number.
    none = sorted(got.without_group)
    assert none == ["none", "unparsed"]
    assert kept('not has_value("amount")') == none
    assert cells("amount")["Unknown"] == none
    assert without("amount") == none
    # What is no number is chosen by its text in the server. The filter
    # compares a number with numbers only: it has no way to choose it alone.
    assert chosen("amount", "pending") == got.unusable == ["unparsed"]
    assert kept('attr("amount") == "pending"') == []
    # The lists of the app are counts of the same projection.
    assert listed["family"]["amount"]["distinct"] == got.distinct == 4
    assert listed["filter"]["amount"]["type"] == got.kind == "integer"
    assert "amount" not in listed["split"]      # a number with several values


def test_the_web_app_and_the_server_on_two_spellings(monkeypatch):
    """A split and the server take ``A`` and ``a`` as one value; a filter
    tells them apart, and its window lists each with the cases it keeps."""
    log = sites()
    kept, cells, chosen, without, listed = _web_and_server(monkeypatch, log)
    got = compute.case_attribute(compute.AnalysedLog(log), "site")
    a = sorted(got.ids_of("a"))
    assert len(a) == 102 and "s0" in a
    assert cells("site")["A"] == chosen("site", "A") == chosen(
        "site", "a") == a
    assert cells("site")["Unknown"] == without("site") == got.missing
    assert kept('not has_value("site")') == got.missing
    for text, n in (("A", 101), ("a", 1), ("B", 20)):
        assert kept(f'attr("site") == "{text}"') == sorted(
            got.ids_written(text))
        assert (text, n) in listed["filter"]["site"]["values"]
    assert listed["filter"]["site"]["values"] == tuple(
        got.counts(as_written=True))
    assert listed["split"] == {"site": got.distinct} == {"site": 2}
    assert listed["family"]["site"]["distinct"] == 2


def test_the_list_of_attributes_is_each_projection():
    log = sites()
    log["amount"] = log["case:concept:name"].map(len)
    every = C.project_case_attributes(log, origins=False)
    assert sorted(every) == ["amount", "site"]
    one = C.project_case_attribute(log, "site")
    assert every["site"].by_value() == one.by_value()
    assert every["site"].source is None and one.source is not None
    assert every["site"].missing == one.missing == ["n0"]
    with pytest.raises(ValueError, match="without origins"):
        every["site"].late
    assert compute.case_attributes(log).keys() == every.keys()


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
