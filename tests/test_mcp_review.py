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
        app = build_server(Policy.create(folder, **policy), wait_s=60)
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
def test_performers_are_numbered_in_the_chat_and_named_in_the_file(tmp_path):
    _csv(tmp_path, _two_sites())

    async def steps(call, _client):
        r = await call("open_log", path="log.csv", columns=COLUMNS)
        p = r.structured_content["project"]
        out = []
        m = (await call("discover_model", project=p)).structured_content
        for _ in range(2):          # the export between them names people
            shown = await call("show_picture", result=m["result"])
            files = await call("export_files", result=m["result"],
                               files=["svg"])
            out.append((shown, files.structured_content))
        return out
    for shown, files in _session(tmp_path, steps, pictures=True):
        sent = gzip.decompress(base64.b64decode(
            shown.meta["pm4py-ucm/picture"]["svg"]))
        assert sent == Path(shown.structured_content["file"]).read_bytes()
        assert b"Dr Name" not in sent and b"Resource 1" in sent
        assert "numbered" in shown.structured_content["note"]
        named = Path(files["folder"], "model.svg").read_bytes()
        assert b"Dr Name" in named and b"Resource 1" not in named
    shown, _files = _session(tmp_path, steps, pictures=True,
                             show_performers=True)[0]
    assert b"Dr Name" in Path(shown.structured_content["file"]).read_bytes()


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


@pytest.mark.parametrize("column, value, n, shown", [
    ("CRP", lambda c: 10.5 + c, 40, True),
    ("Rare", lambda c: 10.5 + c, 12, False),            # few cases
    ("EmployeeNumber", lambda c: 821 + c / 7, 40, False),
    ("patient_id", lambda c: 5.5 + c, 40, False),
    ("Badge", lambda c: 821793 + c, 40, False),         # numbers that name
    ("Badge no", lambda c: 100 + c, 40, False),
    ("Dossier", lambda c: 100 + c, 40, False),
    ("Flag", lambda c: str(c % 2), 40, False),          # a code
    ("Ratio", lambda c: float("inf") if c == 3 else c / 7, 40, False),
    ("Remark", lambda c: f"told to {c}", 40, False)])
def test_no_number_that_can_name_someone(tmp_path, column, value, n, shown):
    _csv(tmp_path, _values(n, column, value))

    async def steps(call, _client):
        p = (await call("open_log", path="log.csv", columns={
            k: v for k, v in COLUMNS.items() if k not in ("start", "resource")
        }))["project"]
        return await call("describe_log", project=p)
    said = _session(tmp_path, steps)
    row, = [c for c in said["other_columns"] if c["column"] == column]
    assert row["cases_with_a_value"] == n
    assert (row["median"] is not None) == shown
    if shown:
        assert row["median"] == 30.0            # 30.0 of 10.5 to 49.5
    protected = _session(tmp_path, steps, protected=True)
    assert all(c["median"] is None for c in protected["other_columns"])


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
    body = {**changes["$defs"]["Changes"], "$defs": changes["$defs"]}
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
    assert _spread("CRP", values, cases) == [12.0, 12.0, 61.0]


SPLIT_BY_PEOPLE = [
    ("who", ("Dr Alice", "Dr Bob"), "org:resource", None),
    ("Assigned To", ("Dr Alice", "Dr Bob"), "Assigned To", "Assigned To"),
    ("who", ("Dr O'Neil & <Co>", "\u00c9lodie"), "org:resource", None)]


@needs_dot
@pytest.mark.parametrize("notation", ["bpmn", "ucm"])
@pytest.mark.parametrize("column, people, split, attribute", SPLIT_BY_PEOPLE)
def test_a_model_split_by_performer_numbers_them(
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
        shown = []
        for _ in range(2):          # the export between them names people
            shown.append(Path((await call("show_picture", result=m))["file"]))
            shown[-1] = shown[-1].read_text("utf-8")
            files = await call("export_files", result=m,
                               files=["svg", "jucm"])
        return shown, Path(files["folder"])
    shown, folder = _session(tmp_path, steps)
    named = html.unescape((folder / "model.svg").read_text("utf-8"))
    for name in people:
        assert name in named
        for svg in shown:
            assert name not in html.unescape(svg).replace("\xa0", " ")
            assert name.split()[-1] not in html.unescape(svg)
    assert "Resource 1" in shown[0] and "Resource 2" in shown[0]
    assert "Resource 1" not in named
    # The model itself keeps its names and its guards.
    jucm = (folder / "model.jucm").read_text("utf-8")
    assert jucm.count("==") == 2 and "Resource 1" not in jucm


def _performers(rows, columns, **config):
    from pm4py_ucm.mcp.analysis import Performers
    from pm4py_ucm.project.registry import defaults
    return Performers(pd.DataFrame(rows, columns=columns), {
        **defaults(), **config}, False)


def test_a_number_is_one_person_in_every_column():
    people = _performers(
        [("Ann", None, "Team"), ("Ann", "Cy", "Team"), (None, "Bob", None),
         ("Dee", "Ann", None), (None, "Bob", None)],
        ["org:resource", "Backup", "org:group"],
        resource_attribute="org:resource, Backup")
    names = {n: people.name("org:resource", n)
             for n in ("Ann", "Bob", "Cy", "Dee", "Team")}
    assert names == {"Ann": "Resource 1", "Dee": "Resource 2",
                     "Bob": "Resource 3", "Cy": "Resource 4",
                     "Team": "Resource 5"}
    assert all(people.name("Backup", n) == r for n, r in names.items())
    # The same number, read as text, as a whole or as a float.
    people = _performers([(42.0,), (7.0,), (None,), (42.0,)],
                         ["org:resource"], resource_attribute="org:resource")
    assert {people.name("org:resource", v) for v in (42, 42.0, "42")} \
        == {"Resource 1"}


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
    assert "Resource 1" in svg and "Resource 2" in svg
    assert not any(str(i) in svg for i in ids)


def test_the_names_are_back_after_a_picture_that_failed(tmp_path):
    from types import SimpleNamespace

    from pm4py_ucm.mcp import exports
    from pm4py_ucm.mcp.analysis import Performers
    from pm4py_ucm.project import compute
    from pm4py_ucm.project.registry import defaults
    log = pd.DataFrame([{
        "case:concept:name": f"{n}{c}", "concept:name": a, "org:resource": n,
        "time:timestamp": T0 + pd.Timedelta(hours=9 * c + i)}
        for n in ("Ann", "Bob") for c in range(5)
        for i, a in enumerate(("In", "Ann"))])     # an activity named so too
    config = {**defaults(), "split_attribute": "org:resource",
              "resource_attribute": "org:resource"}
    split = compute.split_model(compute.AnalysedLog(log), config)
    result = SimpleNamespace(settings=config, model=SimpleNamespace(
        ucm=split.ucm, split=split, mined=split.mined))

    def words():
        return [(m.name, [n.name for n in m.nodes],
                 [r.cont_def.name for r in m.cont_refs if r.cont_def],
                 [(c.condition.label, c.condition.expression)
                  for c in m.connections if c.condition])
                for m in split.ucm.maps]
    before = words()
    with pytest.raises(RuntimeError):
        with exports._renamed(result, Performers(log, config, False)):
            during = words()
            raise RuntimeError
    assert words() == before
    assert [m[0] for m in during[1:]] == ["Resource 1", "Resource 2"]
    assert "Bob" not in str(during)
    # What the case did is not who did it: an activity keeps its name.
    assert all("Ann" in m[1] for m in during[1:])
