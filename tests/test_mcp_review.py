"""What the review of the lean server found (2026-12-27), and stays fixed."""
from __future__ import annotations

import base64
import gzip
import json
import re
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("mcp")

from pm4py_ucm.mcp.policy import Policy  # noqa: E402
from tests.test_mcp_server import needs_dot  # noqa: E402

T0 = pd.Timestamp("2024-01-01 08:00", tz="UTC")


def _csv(folder, rows, name="log.csv"):
    pd.DataFrame(rows).to_csv(folder / name, index=False)


def _session(folder, steps, pictures=False, **policy):
    import anyio
    from mcp import Client
    from mcp.client import advertise

    from pm4py_ucm.mcp.server import build_server

    async def main():
        app = build_server(Policy.create(folder, **{
            "allow": "export-log", **policy}), wait_s=60)
        ext = [advertise("io.modelcontextprotocol/ui", {
            "mimeTypes": ["text/html;profile=mcp-app"]})] if pictures else None
        async with Client(app, extensions=ext) as client:
            async def call(tool, **arguments):
                r = await client.call_tool(tool, arguments)
                assert not r.is_error, r.content[0].text
                return r.structured_content if not pictures else r
            return await steps(call, client)
    return anyio.run(main)


COLUMNS = {"case": "case", "activity": "activity", "timestamp": "end",
           "start": "start", "resource": "who"}


def _two_sites(extra=()):
    rows = []
    for site, hours in (("A", 1), ("B", 10)):
        for c in range(10):
            t = T0 + pd.Timedelta(days=c)
            for act, h in (("Start", 0), ("Review", hours)):
                rows.append({"case": f"{site}{c}", "activity": act,
                             "start": t, "end": t + pd.Timedelta(hours=h),
                             "site": site, "who": f"Dr Name{c}"})
    return rows + list(extra)


def _review(svg):
    return re.findall(r"<title>Review\n([^\n]*)\n([^\n]*)", svg)


@needs_dot
def test_each_part_of_a_split_model_has_its_own_figures(tmp_path):
    _csv(tmp_path, _two_sites())

    async def steps(call, _client):
        p = (await call("open_log", path="log.csv", columns=COLUMNS))[
            "project"]
        whole = await call("discover_model", project=p)
        await call("update_settings", project=p,
                   changes={"split_attribute": "site"})
        split = await call("discover_model", project=p)
        return split, [Path((await call(
            "export_files", result=m["result"], files=["svg", "bpmn"]))[
                "folder"]) for m in (whole, split)]
    split, folders = _session(tmp_path, steps)
    assert split["cases"] == split["cases_fitting"] == 20
    whole, parts = [_review((f / "model.svg").read_text("utf-8"))
                    for f in folders]
    assert [w[0] for w in whole] == ["20 executions · in 20 cases"]
    assert [p[0] for p in parts] == ["10 executions · in 10 cases"] * 2
    assert sorted(re.search(r"median ([\d.]+h)", p[1])[1]
                  for p in parts) == ["1.0h", "10.0h"]
    assert "5.5h" not in (folders[1] / "model.bpmn").read_text("utf-8")
    shown = json.loads((folders[1] / "manifest.json").read_text("utf-8"))
    assert shown["overlay"]["overlay_heatmap_scope"] == "global"
    # The file says by itself what its figures are.
    assert "median service time" in re.sub(
        r"</text><text[^>]*>", " ",
        (folders[1] / "model.svg").read_text("utf-8"))


def test_the_figures_of_a_split_are_those_of_the_library(tmp_path):
    """The project's code against the public function the web app calls."""
    import pm4py_ucm
    from pm4py_ucm.project import compute
    from pm4py_ucm.project.registry import defaults
    rows = _two_sites()
    # A path only one case of A takes, and a case without a site.
    rows += [{**r, "case": "A99", "activity": a}
             for r, a in zip(rows[:2], ("Start", "Rare"))]
    rows += [{**r, "case": "X1", "site": None} for r in rows[:2]]
    log = pd.DataFrame([{
        "case:concept:name": r["case"], "concept:name": r["activity"],
        "start_timestamp": r["start"], "time:timestamp": r["end"],
        "case:site": r["site"], "org:resource": r["who"]} for r in rows])
    nodes = ["median_time", "traversal_frequency"]
    edges = ["traversal_frequency"]
    for prune in ({}, {"prune_min_cases": 2, "prune_drop_cases": True}):
        config = {**defaults(), "split_attribute": "case:site", **prune}
        got = compute.split_model(compute.AnalysedLog(log), config)
        got.annotate(nodes, edges)
        params = compute.resource_parameters(config)
        want = pm4py_ucm.discover_ucm_by_attribute(
            log, "case:site", node_metrics=nodes, edge_metrics=edges,
            noise_threshold=config["noise_threshold"], parameters=params,
            decomposition=compute.decomposition(config),
            prune={"min_cases": 2, "min_share": config["prune_min_share"],
                   "drop_cases": True} if prune else None)

        def figures(ucm):
            return [[(n.name, sorted((md.name, md.value) for md in n.metadata))
                     for n in m.nodes] for m in ucm.maps]
        assert figures(got.ucm) == figures(want)
        assert ("A99" in set(got.mined.log["case:concept:name"])) \
            == (not prune)
        fit = got.fit()
        assert fit["total_cases"] == sum(
            c.n_cases for c in got.family.cells)


@needs_dot
@pytest.mark.parametrize("protected", [False, True])
def test_performers_are_hidden_everywhere_or_nowhere(tmp_path, protected):
    _csv(tmp_path, _two_sites())

    async def steps(call, _client):
        r = await call("open_log", path="log.csv", columns=COLUMNS)
        p = r.structured_content["project"]
        m = (await call("discover_model", project=p)).structured_content
        shown = await call("show_picture", result=m["result"])
        return shown, (await call(
            "export_files", result=m["result"],
            files=["svg", "jucm"])).structured_content
    shown, files = _session(tmp_path, steps, pictures=True,
                            protected=protected)
    sent = gzip.decompress(base64.b64decode(
        shown.meta["pm4py-ucm/picture"]["svg"]))
    # A protected server names no folder of the machine.
    assert Path(files["folder"]).is_absolute() is not protected
    assert sent == (tmp_path / shown.structured_content["file"]).read_bytes()
    for data in [sent] + [(tmp_path / f).read_bytes()
                          for f in files["files"]]:
        assert not protected or b"Dr Name" not in data
    assert (b"Dr Name" in sent) is not protected
    assert ("files: pseudonyms" if protected else "files: as in the log") in files["note"]


@needs_dot
def test_one_picture_whatever_happens_to_it(tmp_path):
    import anyio
    _csv(tmp_path, _two_sites())

    async def steps(call, _client):
        p = (await call("open_log", path="log.csv", columns=COLUMNS))[
            "project"]
        m = (await call("discover_model", project=p))["result"]
        files = []

        async def one():
            files.append((await call("show_picture", result=m))["file"])
        async with anyio.create_task_group() as tg:
            for _ in range(4):
                tg.start_soon(one)
        first = Path(files[0])
        good = first.read_bytes()
        first.write_bytes(good.replace(b"Review", b"Forged"))
        again = Path((await call("show_picture", result=m))["file"])
        return set(files), good, first, again
    files, good, first, again = _session(tmp_path, steps)
    assert len(files) == 1
    assert again != first and again.read_bytes() == good
    assert b"Forged" in first.read_bytes()      # not ours to write over


def _values(n, column, value, name="v.csv"):
    return [{"case": c, "activity": a, "end": T0 + pd.Timedelta(hours=c * 9 + i),
             "start": None, "who": None, column: value(c) if i else None}
            for c in range(n) for i, a in enumerate(("In", "Test"))]


@pytest.mark.parametrize("column, value, n, median, left_out", [
    ("CRP", lambda c: 10.5 + c, 40, 30.0, 0),
    ("Rare", lambda c: 10.5 + c, 12, None, 0),              # few cases
    ("Badge", lambda c: 100 + c, 40, 120.0, 0),             # a short number
    ("Platelets", lambda c: 200000 + c, 40, 200000.0, 0),   # a high one
    ("Flag", lambda c: str(c % 2), 40, 0.5, 0),             # a code
    ("Ratio", lambda c: float("inf") if c == 3 else c, 40, 20.0, 1),
    ("Mixed", lambda c: "lost" if c == 3 else c, 40, 20.0, 1)])
def test_a_number_is_only_counted_until_the_user_says_what_it_is(
        tmp_path, column, value, n, median, left_out):
    """Whatever its name and its values are: neither tells a measurement from
    a badge."""
    _csv(tmp_path, _values(n, column, value))
    said_so = {"measurements": {"columns": [{
        "column": column, "unit": "mg/L", "counts_once_per": "case"}]}}

    async def steps(call, _client):
        p = (await call("open_log", path="log.csv", columns={
            k: v for k, v in COLUMNS.items() if k not in ("start", "resource")
        }))["project"]
        out = [await call("describe_log", project=p)]
        if not protected:
            await call("update_settings", project=p, changes=said_so)
            out.append(await call("describe_log", project=p))
        return out
    protected = False
    before, after = _session(tmp_path, steps)
    row, = [c for c in before["other_columns"] if c["column"] == column]
    assert row["cases_with_a_value"] == n and row["distinct_values"]
    assert [row[k] for k in ("unit", "p5", "median", "p95")] == [None] * 4
    row, = [c for c in after["other_columns"] if c["column"] == column]
    assert (row["unit"], row["each_counts"]) == ("mg/L", "case")
    assert row["median"] == median and row["not_numbers"] == left_out
    protected = True
    [said] = _session(tmp_path, steps, protected=True)
    assert all(c["median"] is None for c in said["other_columns"])


def test_a_measurement_is_one_column_and_not_its_namesake():
    """``reading`` of the events and ``case:reading`` are two columns."""
    from types import SimpleNamespace

    from pm4py_ucm.mcp import analysis
    from pm4py_ucm.mcp import settings as S
    log = pd.DataFrame([{
        "case:concept:name": str(c), "concept:name": a,
        "time:timestamp": T0 + pd.Timedelta(hours=c * 9 + i),
        "case:reading": 900 + c, "reading": 5 + i}
        for c in range(20) for i, a in enumerate("AB")])

    def units(*columns, log=log):
        config = {**S.start_config(), "measurements": {"columns": [
            {"column": c, "unit": "mg", "counts_once_per": "event"}
            for c in columns]}}
        wrong = [p for p in S.problems(config, log) if "measurements" in p]
        said = analysis.describe(SimpleNamespace(
            id="p-12345678", revision=1, log=log), config,
            lambda v, *_: str(v))
        return wrong, {**{a.attribute: a.median for a in said.attributes},
                       **{c.column: c.median for c in said.other_columns}}
    assert units("reading") == ([], {"case:reading": None, "reading": 5.5})
    assert units("case:reading") == ([], {
        "case:reading": 910.0, "reading": None})
    assert units("reading", "case:reading")[0] == []
    # A short form, where only one column can be meant.
    alone = log.drop(columns="reading")
    assert units("reading", log=alone) == ([], {"case:reading": 910.0})
    assert "twice" in units("reading", "case:reading", log=alone)[0][0]


def test_the_same_rule_for_the_attributes_of_a_case(tmp_path):
    """Those of two values are read as booleans, and 0 and 1 are a code."""
    rows = [{**r, "code": int(r["case"][1:]) % 2, "ward": 4 + c % 3,
             "urgent": str(c // 2 % 2 == 0), "fee cost": 5}
            for c, r in enumerate(_two_sites())]
    first = {r["case"]: r for r in reversed(rows)}
    rows = [{**r, **{k: first[r["case"]][k] for k in (
        "code", "ward", "urgent")}} for r in rows]
    _csv(tmp_path, rows)

    async def steps(call, client):
        p = (await call("open_log", path="log.csv", columns=COLUMNS))[
            "project"]
        said = [await call("describe_log", project=p)]
        wrong = [await client.call_tool("update_settings", {
            "project": p, "changes": {"measurements": {"columns": [
                {"column": c, "unit": "$", "counts_once_per": "event"}]}}})
            for c in ("fee cost", "org:resource", "nothing", "site")]
        await call("update_settings", project=p, changes={
            "measurements": {"columns": [{
                "column": "ward", "unit": "beds",
                "counts_once_per": "case"}]}})
        return [*said, await call("describe_log", project=p)], [
            w.content[0].text for w in wrong if w.is_error]
    (before, after), wrong = _session(tmp_path, steps)
    seen = {a["attribute"].removeprefix("case:"): a
            for a in before["attributes"]}
    for name in ("code", "ward"):
        assert seen[name]["holds_numbers"] and seen[name]["distinct_values"]
        assert not seen[name]["frequent_values"], name
        assert seen[name]["median"] is None
    assert seen["urgent"]["frequent_values"] and seen["site"][
        "frequent_values"]
    assert len(wrong) == 4 and "is a cost" in wrong[0]
    ward, = [a for a in after["attributes"] if a["attribute"].endswith("ward")]
    assert ward["unit"] == "beds" and ward["median"] and ward["p95"]


def test_a_column_that_follows_the_routes_is_not_explained_away():
    from pm4py_ucm.mcp.analysis import _order_notes
    rows = [{"case:concept:name": str(c), "concept:name": f"a{i}",
             "time:timestamp": T0 + pd.Timedelta(hours=c * 20 + i)}
            for c in range(30) for i in range(c % 10 + 1)]
    kinds = pd.DataFrame({"case:pathway": [f"P{c % 10}" for c in range(30)]},
                         index=[str(c) for c in range(30)])
    note, = [n for n in _order_notes(pd.DataFrame(rows), kinds, str)
             if "pathway" in n]
    assert "may be a kind of case" in note and "ask" in note
    assert "not a fact" not in note


def test_what_the_list_accepts_the_server_accepts(tmp_path):
    """Null for each argument that can be left out, and the full schemas."""
    import jsonschema
    _csv(tmp_path, _two_sites())

    async def steps(call, client):
        p = (await call("open_log", path="log.csv", columns=COLUMNS))[
            "project"]
        listed = {t.name: t.input_schema for t in (
            await client.list_tools()).tools}
        full = json.loads((await client.read_resource(
            "pm4py-ucm://tools")).contents[0].text)
        await call("get_settings", project=p, formats=None)
        await call("update_settings", project=p, reset=None, changes={
            "target": None, "decomposition": "auto"})
        return listed, full
    listed, full = _session(tmp_path, steps)
    assert set(listed) == set(full)
    assert all(f["output"] for n, f in full.items() if n != "show_picture")
    nulls = 0
    for name, schema in listed.items():
        whole = full[name]["input"]
        for arg, form in whole["properties"].items():
            if {"type": "null"} in form.get("anyOf", ()):
                nulls += 1
                for s in (schema, whole):
                    jsonschema.validate(None, {
                        **s["properties"][arg], "$defs": s.get("$defs", {})})
    assert nulls > 10
    changes = listed["update_settings"]
    body = changes["properties"]["changes"]
    jsonschema.validate({"target": None, "decomposition": "off"}, body)
    for wrong in ({"target": 3}, {"decomposition": "sometimes"}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(wrong, body)


def test_the_log_in_a_project_has_the_limit_of_the_server():
    from pm4py_ucm.project.bundle import read_bundle, write_bundle
    from pm4py_ucm.project.io import load
    from pm4py_ucm.project.schema import ProjectError
    data = write_bundle("{}", "log.csv", b"0" * 4096)
    assert len(data) < 1024
    assert len(read_bundle(data, 4096)[2]) == 4096
    for read in (read_bundle, load):
        with pytest.raises(ProjectError, match="too large"):
            read(data, 1024)


@needs_dot
def test_the_legend_is_under_the_whole_picture():
    """One map or several: nothing is cut, nor covered by the legend."""
    import xml.etree.ElementTree as ET

    from pm4py_ucm.mcp.exports import with_legend
    from pm4py_ucm.visualization.ucm.svg import svg_dimensions
    before = ('<?xml version="1.0"?>\n<svg width="300pt" height="200pt"\n '
              'viewBox="0.00 0.00 300.00 200.00" '
              'xmlns="http://www.w3.org/2000/svg"><g/></svg>')
    after = with_legend(before, "One. Two & three.")
    w, h = svg_dimensions(after)
    page = ET.fromstring(after)
    inner = page.find("{http://www.w3.org/2000/svg}svg")
    # The same units as the page: a point is not one of them.
    assert (inner.get("width"), inner.get("height")) == ("300.00", "200.00")
    assert inner.get("viewBox") == "0.00 0.00 300.00 200.00"
    lines = page.findall("{http://www.w3.org/2000/svg}text")
    assert all(200 < float(t.get("y")) < h for t in lines) and w == 300
    assert " ".join(t.text for t in lines) == "One. Two & three."


def test_one_case_does_not_decide_what_a_measurement_is_like():
    """19 cases measured once at 12, and one a thousand times at 998.7."""
    from pm4py_ucm.mcp.analysis import _spread
    cases = pd.Series([f"c{i}" for i in range(19)] + ["often"] * 1000)
    values = pd.Series([12.0] * 19 + [998.7] * 999 + [5.0])
    said = {"unit": "mg/L", "counts_once_per": "case"}
    got = _spread(said, values, cases)
    assert [got[k] for k in ("p5", "median", "p95")] == [12.0, 12.0, 61.0]
    got = _spread({**said, "counts_once_per": "event"}, values, cases)
    assert got["median"] == 1000.0      # each value counts: 998.7


SPLIT_BY_PEOPLE = [
    ("who", ("Dr Alice", "Dr Bob"), "org:resource", None),
    ("Assigned To", ("Dr Alice", "Dr Bob"), "Assigned To", "Assigned To"),
    ("who", ("Dr O'Neil & <Co>", "\u00c9lodie"), "org:resource", None)]


@needs_dot
@pytest.mark.parametrize("notation", ["bpmn", "ucm"])
@pytest.mark.parametrize("column, people, split, attribute", SPLIT_BY_PEOPLE)
def test_a_model_split_by_performer_names_them(
        tmp_path, column, people, split, attribute, notation):
    import html
    rows = []
    for k, name in enumerate(people):
        for c in range(10):
            for i, act in enumerate(("In", "Review")):
                t = T0 + pd.Timedelta(days=c, hours=3 * i)
                rows.append({"case": f"{k}-{c}", "activity": act, "start": t,
                             "end": t + pd.Timedelta(hours=1 + k),
                             column: name})
    _csv(tmp_path, rows)
    columns = {k: v for k, v in COLUMNS.items()
               if k != "resource" or column == "who"}
    changes = {"split_attribute": split, "notation": notation}
    if attribute:
        changes["resource_attribute"] = attribute

    async def steps(call, _client):
        p = (await call("open_log", path="log.csv", columns=columns))[
            "project"]
        await call("update_settings", project=p, changes=changes)
        m = (await call("discover_model", project=p))["result"]
        shown = Path((await call("show_picture", result=m))["file"])
        files = await call("export_files", result=m, files=["jucm"])
        return shown.read_text("utf-8"), Path(files["folder"])
    shown, folder = _session(tmp_path, steps)
    named = html.unescape(shown).replace("\xa0", " ")
    assert all(name in named for name in people)
    assert "Resource 1" not in named
    # The model itself keeps its names and its guards.
    jucm = (folder / "model.jucm").read_text("utf-8")
    assert jucm.count("==") == 2 and "Resource 1" not in jucm


@needs_dot
@pytest.mark.parametrize("ids", [("Dr Alice", "Dr Bob"), (821793, 821794)])
def test_two_performer_columns_are_two_people_in_the_picture(tmp_path, ids):
    rows = []
    for c in range(12):
        for i, act in enumerate(("In", "Review")):
            t = T0 + pd.Timedelta(days=c, hours=i)
            rows.append({"case": str(c), "activity": act, "start": t,
                         "end": t + pd.Timedelta(hours=1),
                         "who": None if i else ids[0],
                         "Backup": ids[1] if i else None})
    _csv(tmp_path, rows)

    async def steps(call, _client):
        p = (await call("open_log", path="log.csv", columns=COLUMNS))[
            "project"]
        await call("update_settings", project=p, changes={
            "resource_attribute": "org:resource, Backup"})
        m = (await call("discover_model", project=p))["result"]
        return Path((await call("show_picture", result=m))["file"]
                    ).read_text("utf-8")
    svg = _session(tmp_path, steps)
    assert all(str(i) in svg.replace("\xa0", " ") for i in ids)


@pytest.mark.parametrize("given", [
    ["activity", "patient_id"], '["activity"]', "activity", [], 3,
    '{"case": "Case ID", "activity": "Activity", "timestamp": "When"}'])
def test_columns_that_are_not_an_object(tmp_path, given):
    """As a small model sent them, again and again: the names in the table
    decide, and the answer says so."""
    pd.DataFrame({"Case ID": ["a", "a", "b"], "Activity": ["X", "Y", "X"],
                  "Complete Timestamp": ["2024-01-20", "2024-01-21",
                                         "2024-01-22"],
                  "When": ["2024-02-20", "2024-02-21", "2024-02-22"]}).to_csv(
        tmp_path / "log.csv", index=False)
    pd.DataFrame({"who": ["a"], "what": ["X"], "when": ["2024-01-20"]}).to_csv(
        tmp_path / "other.csv", index=False)

    async def steps(call, client):
        plain = await call("open_log", path="log.csv")
        got = await call("open_log", path="log.csv", columns=given)
        r = await client.call_tool("open_log", {
            "path": "other.csv", "columns": given})
        return plain, got, r.is_error, r.content[0].text
    plain, got, wrong, text = _session(tmp_path, steps)
    names = {"case": "Case ID", "activity": "Activity",
             "timestamp": "Complete Timestamp"}
    assert plain["columns_used"] == names
    assert not any("was ignored" in n for n in plain["quality_notes"])
    if str(given).startswith("{"):      # the text of an object is read
        assert got["columns_used"] == {**names, "timestamp": "When"}
        assert "'Case ID'" in text
    else:
        assert got["columns_used"] == names
        assert got["project"] == plain["project"]
        assert "was ignored" in got["quality_notes"][0]
        assert "fields case, activity and timestamp" in text
        assert "who, what, when" in text
    assert wrong
