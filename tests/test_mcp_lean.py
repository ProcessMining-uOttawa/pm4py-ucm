"""What the server costs an assistant at each step, and the picture it shows
in the chat instead of letting the assistant draw one."""
from __future__ import annotations

import base64
import gzip
import json
from pathlib import Path

import pytest

pytest.importorskip("pm4py")
pytest.importorskip("mcp")

from pm4py_ucm.mcp.policy import Policy  # noqa: E402

from .test_mcp_server import (  # noqa: E402,F401
    _compared, needs_dot, session, workdir, xes)

UI = "io.modelcontextprotocol/ui"
PAGE = "text/html;profile=mcp-app"


def _listed(folder):
    async def steps(_call, client):
        return client.instructions, (await client.list_tools()).tools
    return session(folder, steps)


def test_the_list_of_tools_stays_short(workdir):  # noqa: F811
    """It is read again at every step. Raising the limit is a decision."""
    said, tools = _listed(workdir)
    size = len(said) + sum(len(json.dumps(t.model_dump(
        by_alias=True, exclude_none=True), separators=(",", ":")))
        for t in tools)
    assert size < 42_000, size


def test_descriptions_are_sent_without_the_indentation_of_the_code():
    """Python 3.13 removes it from docstrings; earlier versions do not."""
    import asyncio

    from pm4py_ucm.mcp.lean import LeanServer
    server = LeanServer("t")

    def tool() -> str:
        return ""
    tool.__doc__ = "One.\n\n        Two.\n        "
    server.tool()(tool)
    assert asyncio.run(server.list_tools())[0].description == "One.\n\nTwo."


def test_the_schemas_listed_refer_to_nothing(workdir):  # noqa: F811
    """LM Studio 1.2.9 refused every open_log that gave its columns, with
    "Invalid URL", because of a $ref."""
    tools = {t.name: t.input_schema for t in _listed(workdir)[1]}
    for name, schema in tools.items():
        said = json.dumps(schema)
        assert "$ref" not in said and "$defs" not in said, name
    columns = tools["open_log"]["properties"]["columns"]
    assert "type" not in columns, "a list has to reach the server"
    assert columns["required"] == ["case", "activity", "timestamp"]
    assert "sheet" in columns["properties"]
    assert columns["description"].startswith("For a table")


def test_a_definition_is_written_where_it_is_used():
    from pm4py_ucm.mcp.lean import inlined
    one = {"type": "object", "properties": {"$ref": {"$ref": "#/$defs/B"}}}
    assert inlined({
        "$defs": {"A": one, "B": {"enum": ["x"], "description": "b"}},
        "properties": {
            "a": {"type": "array", "items": {"$ref": "#/$defs/A"}},
            "b": {"$ref": "#/$defs/B", "description": "nearer"},
            "c": {"default": {"$ref": "data"}}}}) == {
        "properties": {
            "a": {"type": "array", "items": {"type": "object", "properties": {
                "$ref": {"enum": ["x"], "description": "b"}}}},
            "b": {"enum": ["x"], "description": "nearer"},
            "c": {"default": {"$ref": "data"}}}}


def test_shorter_keeps_names_values_and_real_choices():
    from pm4py_ucm.mcp.lean import shorter
    assert shorter({
        "title": "Args", "type": "object", "required": ["title"],
        "properties": {
            "title": {"title": "Title", "type": "string"},
            "one": {"anyOf": [{"type": "integer"}, {"type": "null"}],
                    "default": None, "description": "d"},
            "two": {"anyOf": [{"type": "integer"}, {"type": "string"},
                              {"type": "null"}], "default": None},
            "needed": {"anyOf": [{"type": "integer"}, {"type": "null"}],
                       "default": 3},
        }}) == {
        "type": "object", "required": ["title"], "properties": {
            "title": {"type": "string"},
            "one": {"type": ["integer", "null"], "description": "d"},
            "two": {"anyOf": [{"type": "integer"}, {"type": "string"},
                              {"type": "null"}]},
            "needed": {"anyOf": [{"type": "integer"}, {"type": "null"}],
                       "default": 3}}}


def test_the_form_of_a_setting_is_given_when_asked(workdir):  # noqa: F811
    from pm4py_ucm.mcp import settings as S

    async def steps(call, client):
        tool = {t.name: t for t in (await client.list_tools()).tools}[
            "update_settings"]
        _e, log, _t = await call("open_log", path="routes.xes")
        p = log["project"]
        _e, plain, _t = await call("get_settings", project=p)
        _e, asked, _t = await call("get_settings", project=p,
                                   formats=list(S.STRUCTURED))
        wrong = await call("update_settings", project=p, changes={
            "filter_spec": {"exclude": ["x"]}})
        return tool, plain, asked, wrong
    tool, plain, asked, wrong = session(workdir, steps)
    listed = json.dumps(tool.input_schema)
    for name in S.STRUCTURED:
        assert name in listed and f'[\\"{name}\\"]' in listed
    assert plain["formats"] == {}
    assert set(asked["formats"]) == set(S.STRUCTURED)
    text = json.dumps(asked["formats"]["filter_spec"])
    assert "exclude_activities" in text and "CostRow" not in text
    assert "CostRow" in asked["formats"]["cost_model"]["$defs"]
    assert wrong[0] and "exclude" in wrong[2]       # still checked in full


def _shown(folder, pictures):
    import anyio
    from mcp import Client
    from mcp.client import advertise

    from pm4py_ucm.mcp.server import build_server

    async def main():
        app = build_server(Policy.create(folder, allow="export-log"), wait_s=60)
        async with Client(app, extensions=[
                advertise(UI, {"mimeTypes": [PAGE]})] if pictures
                else None) as client:
            async def call(tool, **arguments):
                r = await client.call_tool(tool, arguments)
                return bool(r.is_error), r.structured_content, r
            _log, scn, cmp = await _compared(call)
            tool = {t.name: t for t in (await client.list_tools()).tools}[
                "show_picture"]
            page = (await client.read_resource(
                tool.meta["ui"]["resourceUri"])).contents[0]
            return tool, page, [
                (await call("show_picture", result=r["result"]))[2]
                for r in (scn, cmp)]
    return anyio.run(main)


@needs_dot
def test_a_picture_goes_to_the_page_and_not_to_the_model(
        workdir):  # noqa: F811
    _tool, page, answers = _shown(workdir, True)
    assert page.mime_type == PAGE
    assert "pm4py-ucm/picture" in page.text
    for r in answers:
        assert not r.is_error and r.structured_content["shown"]
        sent = r.meta["pm4py-ucm/picture"]
        assert gzip.decompress(base64.b64decode(sent["svg"])).startswith(
            b"<svg")
        assert "drawn by PM4Py-UCM" in sent["caption"]
        assert "routes.xes" in sent["caption"]
        told = r.content[0].text + json.dumps(r.structured_content)
        assert "<svg" not in told and len(r.content[0].text) < 1200
    files = [Path(r.structured_content["file"]) for r in answers]
    assert [f.name for f in files] == ["model.svg", "comparison.svg"]
    for r, file in zip(answers, files):
        assert sorted(p.name for p in file.parent.iterdir()) == [
            file.name, "manifest.json"] or file.name == "model.svg"
        assert file.read_bytes() == gzip.decompress(base64.b64decode(
            r.meta["pm4py-ucm/picture"]["svg"]))


@needs_dot
def test_a_picture_is_written_once(workdir):  # noqa: F811
    async def steps(call, _client):
        _e, log, _t = await call("open_log", path="routes.xes")
        _e, made, _t = await call("discover_model", project=log["project"])
        one, two = [(await call("show_picture", result=made["result"]))[1]
                    for _ in range(2)]
        Path(one["file"]).unlink()
        three = (await call("show_picture", result=made["result"]))[1]
        return one["file"], two["file"], three["file"]
    one, two, three = session(workdir, steps)
    assert one == two and not Path(one).exists() and Path(three).is_file()


def test_the_server_starts_without_loading_pm4py():
    """An assistant gives a server about ten seconds to answer; PM4Py takes
    half of that to load, and waits for the first tool."""
    import subprocess
    import sys
    code = ("import sys\n"
            "from pm4py_ucm.mcp.policy import Policy\n"
            "from pm4py_ucm.mcp.server import build_server\n"
            "build_server(Policy.create('.'))\n"
            "print('pm4py' in sys.modules, 'matplotlib' in sys.modules)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True,
                          text=True, cwd=Path(__file__).parents[1])
    assert done.stdout.split() == ["False", "False"], done.stderr[-2000:]


@needs_dot
def test_without_pictures_it_gives_the_file(
        workdir):  # noqa: F811
    _tool, _page, answers = _shown(workdir, False)
    for r in answers:
        assert not r.is_error and not r.structured_content["shown"]
        assert "pm4py-ucm/picture" not in (r.meta or {})
        assert "cannot show" in r.structured_content["note"]
        assert Path(r.structured_content["file"]).is_file()


def test_the_rules_an_assistant_is_given(workdir):  # noqa: F811
    said = _listed(workdir)[0]
    assert "Do not search the web" in said
    assert "Never draw a process diagram yourself" in said


# ---- The model as the web app draws it, and the whole of a log -------------

LAB = """case,activity,time,CRP,Note,Rank
""" + "".join(
    f"{c},Register,2024-01-{1 + c:02d} 08:00:00,,,{r}\n"
    f"{c},CRP,2024-01-{1 + c:02d} 09:00:00,{10 * c + 5},free text {c},{r}\n"
    f"{c},{'Release' if c % 2 else 'Admit'},2024-01-{1 + c:02d} 09:00:00,,,{r}\n"
    for c in range(12) for r in [1 + c % 2])


def test_the_description_covers_what_filters_cannot_use(tmp_path):
    (tmp_path / "lab.csv").write_text(LAB, "utf-8")

    async def steps(call, _client):
        _e, log, _t = await call("open_log", path="lab.csv", columns={
            "case": "case", "activity": "activity", "timestamp": "time"})
        return (await call("describe_log", project=log["project"]))[1]
    said = session(tmp_path, steps)
    other = {c["column"].removeprefix("case:"): c
             for c in said["other_columns"]}
    crp = other["CRP"]
    assert crp["events_with_a_value"] == crp["cases_with_a_value"] == 12
    assert crp["recorded_with"] == ["CRP (12)"]
    # Measured once per case, it can also serve to compare the cases.
    assert "CRP" in {a["attribute"] for a in said["attributes"]}
    assert crp["median"] is None                # of too few cases
    assert other["Note"]["distinct_values"] == 12
    assert "free text" not in json.dumps(said)
    notes = " ".join(said["quality_notes"])
    assert "24 events in 12 cases have the same time" in notes
    assert "100% of the times are a whole minute" in notes
    assert "CRP: the name of an activity and of a column" in notes


def _exports(folder, arguments, changes=None):
    async def steps(call, _client):
        _e, log, _t = await call("open_log", path="routes.xes")
        if changes:
            assert not (await call("update_settings", project=log["project"],
                                   changes=changes))[0]
        _e, made, _t = await call("discover_model", project=log["project"])
        out = await call("export_files", result=made["result"], **arguments)
        assert not out[0], out[2]
        return out[1]
    return session(folder, steps)


@needs_dot
def test_the_model_has_the_overlay_the_web_app_starts_with(
        workdir):  # noqa: F811
    from pm4py_ucm.mcp.exports import overlay, overlay_at_start
    from pm4py_ucm.mcp.settings import start_config
    said = _exports(workdir, {"files": ["svg", "python"]})
    folder = Path(said["folder"])
    svg = (folder / "model.svg").read_text("utf-8")
    assert "<title>" in svg and "100%" in svg       # hover, and arc labels
    assert "median" in said["note"] and "Darker steps" in said["note"]
    program = (folder / "pipeline.py").read_text("utf-8")
    assert "OVERLAY_HEATMAP = True" in program
    assert "traversal_percentage" in program

    import pandas as pd
    plain = pd.DataFrame({"concept:name": ["a"]})
    timed = plain.assign(start_timestamp=0)
    start = overlay_at_start(plain)
    assert start == {
        "overlay_nodes": ["sojourn_median_time", "traversal_frequency"],
        "overlay_edges": ["traversal_frequency", "traversal_percentage"],
        "overlay_heatmap": True, "overlay_heatmap_scope": "global"}
    assert overlay_at_start(timed)["overlay_nodes"][0] == "median_time"
    config = {**start_config(), **start}
    assert overlay(config, False) == start
    # A project keeps its own, and one that was emptied stays empty.
    own = {**config, "overlay_nodes": ["frequency", "cost_mean"],
           "overlay_edges": []}
    assert overlay(own, True)["overlay_nodes"] == ["frequency", "cost_mean"]
    assert overlay(own, False)["overlay_nodes"] == ["frequency"]
    none = overlay({**config, "overlay_nodes": [], "overlay_edges": []},
                   True)
    assert none["overlay_nodes"] == none["overlay_edges"] == []
    # With the replay off, no count that needs one.
    assert "traversal" not in json.dumps(
        overlay({**config, "overlay_replay": False}, False))


def test_the_web_app_still_starts_with_that_overlay():
    """The defaults live in the app's rail; the server repeats them."""
    rail = (Path(__file__).parents[1] / "web/ucm_app/rail_ui.py").read_text(
        "utf-8")
    for part in ('["median_time" if interval else "sojourn_median_time",',
                 '"traversal_frequency", "traversal_percentage"]',
                 '"Per family member (across its maps)"'):
        assert part in rail


@needs_dot
def test_one_picture_is_one_file(workdir):  # noqa: F811
    said = _exports(workdir, {"files": ["svg"]})
    assert sorted(p.name for p in Path(said["folder"]).iterdir()) == [
        "manifest.json", "model.svg"]
