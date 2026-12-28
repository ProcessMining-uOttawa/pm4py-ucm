# ruff: noqa: F811 - fixtures of the other file
"""What the MCP server may write (#381): nothing by default, the files asked
for with ``--allow export``, and the log with ``--allow export-log``."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("pm4py")

from pm4py_ucm.mcp import policy as P  # noqa: E402
from tests.test_mcp_server import (  # noqa: E402,F401
    _compared,
    needs_dot,
    needs_sdk,
    session,
    stock_miner,
    workdir,
    xes,
)

CHANGE = {"limit": {"activities": ["Check"], "at_most_times": 0}}
#: Each way to have a file, and the level it needs.
WRITERS = [
    ("export_files", {"files": ["jucm"]}, "export"),
    ("save_project", {}, "export"),
    ("export_change_picture", {"changes": [CHANGE]}, "export"),
    ("save_project", {"include_log": True}, "export-log")]


def _files(folder):
    return sorted(p.relative_to(folder).as_posix()
                  for p in Path(folder).rglob("*"))


def _to_write(tool, more, handles):
    source = {"export_change_picture": "source"}.get(tool, "result")
    return {source: handles["result"], **more}


# ---- Every writer at every level --------------------------------------------

@needs_sdk
@pytest.mark.parametrize("level", P.LEVELS)
def test_every_writer_at_every_level(workdir, level):
    before = _files(workdir)

    async def steps(call, client):
        listed = {t.name: t for t in (await client.list_tools()).tools}
        _log, scenarios, _cmp = await _compared(call)
        out = []
        for tool, more, needs in WRITERS:
            seen = _files(workdir)
            wrong, said, text = await call(
                tool, **_to_write(tool, more, scenarios))
            out.append((tool, needs, wrong, said, text,
                        _files(workdir) != seen))
        return listed, out
    listed, out = session(workdir, steps, policy={"allow": level})
    for tool, needs, wrong, said, text, wrote in out:
        allowed = P.LEVELS.index(needs) <= P.LEVELS.index(level)
        assert (tool in listed) is (level != "analyse")
        if not allowed:
            assert wrong and not wrote, tool
            assert f"--allow {needs}" in text and "Nothing was written" in text
            assert "SECRET" not in text and "routes" not in text
            assert str(workdir) not in text
        elif tool != "export_change_picture":   # it wants more of the log
            assert not wrong and wrote, text
        else:
            assert "--allow" not in text
    if level == "analyse":
        assert _files(workdir) == before
        assert listed["show_picture"].annotations.read_only_hint
    names = {t for t, *_ in WRITERS} | {"show_picture"}
    assert names == {"export_files", "save_project", "export_change_picture",
                     "show_picture"}


@needs_sdk
def test_no_other_tool_says_that_it_writes(workdir):
    """A tool that writes is in WRITERS, which tests it at each level."""
    async def steps(_call, client):
        return {t.name for t in (await client.list_tools()).tools
                if not t.annotations.read_only_hint
                and not t.annotations.idempotent_hint}
    assert session(workdir, steps) - {"get_result", "cancel_job"} == {
        t for t, *_ in WRITERS} | {"show_picture"}


@needs_sdk
def test_the_level_is_told_and_no_tool_changes_it(workdir):
    async def steps(call, client):
        _e, log, _t = await call("open_log", path="routes.xes")
        _e, settings, _t = await call("get_settings", project=log["project"])
        wrong = await call("update_settings", project=log["project"],
                           changes={"allow": "export-log"})
        schemas = json.dumps([t.input_schema for t in (
            await client.list_tools()).tools])
        prompts = [p.name for p in (await client.list_prompts()).prompts]
        return (log["may_write"], settings["may_write"], wrong[0], schemas,
                client.instructions, prompts)
    told, again, wrong, schemas, said, prompts = session(
        workdir, steps, policy={"allow": "analyse"})
    assert told == again == "analyse" and wrong
    assert "may_write" not in schemas and "export-log" not in schemas
    assert "--allow export" in said and "export_files" not in said
    assert "{" not in said and "prepare_for_jucmnav" not in prompts
    more = session(workdir, steps)
    assert more[0] == "export-log" and "export_files" in more[4]
    assert "{" not in more[4] and "prepare_for_jucmnav" in more[5]


@needs_sdk
def test_a_project_cannot_ask_for_more(workdir):
    async def save(call, _client):
        _e, log, _t = await call("open_log", path="routes.xes")
        return (await call("save_project", project=log["project"]))[1]
    file = Path(session(workdir, save)["files"][0])
    doc = json.loads(file.read_text("utf-8"))
    for where in (doc, doc["config"]):
        where.update(allow="export-log", may_write="export-log",
                     protected=False, show_performers=True)
    asks = workdir / "asks.ucmproj.json"
    asks.write_text(json.dumps(doc), "utf-8")
    before = _files(workdir)

    async def steps(call, _client):
        wrong, got, text = await call("open_project", path=asks.name,
                                      log_path="routes.xes")
        assert not wrong, text
        saved = await call("save_project", project=got["project"])
        return got, saved
    got, saved = session(workdir, steps,
                         policy={"allow": "analyse", "protected": True})
    assert got["may_write"] == "analyse" and saved[0]
    assert "SECRETNAME" not in json.dumps(got)
    assert dict(got["settings"]["filter_spec"])["pseudonymise"]["resources"]
    assert _files(workdir) == before


# ---- Pictures -----------------------------------------------------------

@needs_sdk
def test_without_files_nor_pictures_it_says_what_to_do(workdir):
    before = _files(workdir)

    async def steps(call, _client):
        _log, scenarios, _cmp = await _compared(call)
        return await call("show_picture", result=scenarios["result"])
    wrong, _said, text = session(workdir, steps, policy={"allow": "analyse"})
    assert wrong and "cannot show pictures" in text
    assert "--allow export" in text and _files(workdir) == before


@needs_dot
def test_the_chat_shows_a_picture_and_no_file_is_left(
        workdir, tmp_path_factory, monkeypatch):
    import anyio
    from mcp import Client
    from mcp.client import advertise

    from pm4py_ucm.mcp.server import build_server
    private = tmp_path_factory.mktemp("temporary")
    monkeypatch.setattr(tempfile, "tempdir", str(private))
    for name in ("TMP", "TEMP", "TMPDIR"):
        monkeypatch.setenv(name, str(private))
    before = _files(workdir)

    async def main():
        app = build_server(P.Policy.create(workdir), wait_s=60)
        async with Client(app, extensions=[advertise(
                "io.modelcontextprotocol/ui",
                {"mimeTypes": ["text/html;profile=mcp-app"]})]) as client:
            async def call(tool, **arguments):
                r = await client.call_tool(tool, arguments)
                return bool(r.is_error), r.structured_content, r
            _log, scenarios, compared = await _compared(call)
            return [(await call("show_picture", result=r["result"]))[2]
                    for r in (scenarios, compared, compared)]
    shown = anyio.run(main)
    for r in shown:
        assert not r.is_error and r.structured_content["shown"]
        assert r.structured_content["file"] == ""
        assert "No file was written" in r.structured_content["note"]
        assert r.meta["pm4py-ucm/picture"]["svg"]
    assert shown[1].meta == shown[2].meta
    assert _files(workdir) == before and _files(private) == []


# ---- Names --------------------------------------------------------------

@needs_sdk
def test_a_protected_server_writes_no_name_that_a_project_brings(workdir):
    """Rates, shifts, approvals and dashboards of a project made without
    protection name people whom the log no longer does."""
    who = "SECRETNAME Zoe"

    async def make(call, _client):
        _e, log, _t = await call("open_log", path="routes.xes")
        wrong, _got, text = await call(
            "update_settings", project=log["project"], changes={
                "cost_model": {"rows": [{
                    "kind": "resource", "name": who,
                    "rate_per_hour": 80}]},
                "route_rules": {"rules": [{
                    "name": "direct", "status": "permitted",
                    "activities": ["Register", "Check", "Close"],
                    "reason": f"{who} said so", "decided_by": who}]}})
        assert not wrong, text
        return (await call("save_project", project=log["project"]))[1]
    plain = Path(session(workdir, make)["files"][0])
    doc = json.loads(plain.read_text("utf-8"))
    doc["dashboards"] = {"registry": {"dashboards": [{"name": who}]}}
    assert who in json.dumps(doc)

    from pm4py_ucm import BusinessCalendar
    from pm4py_ucm.util.timing import parse_week
    week = parse_week("Mon-Fri 09:00-17:00")
    doc["config"]["business_calendar"] = BusinessCalendar(
        week, shifts={"day": {"week": "Mon-Fri 09:00-17:00"}},
        assign=[("resource", who, "day")]).to_dict()
    (workdir / "named.ucmproj.json").write_text(json.dumps(doc), "utf-8")

    async def steps(call, _client):
        wrong, got, text = await call(
            "open_project", path="named.ucmproj.json", log_path="routes.xes")
        assert not wrong, text
        _e, made, text = await call("synthesize_scenarios",
                                    project=got["project"],
                                    noise_threshold=0.0)
        r = made["result"]
        out = [await call("save_project", project=got["project"]),
               await call("save_project", project=got["project"],
                          include_log=True),
               await call("export_files", result=r, files=["jucm", "bpmn"])]
        return got, out, await call("export_files", result=r,
                                    files=["python"])
    got, out, program = session(workdir, steps, policy={"protected": True})
    assert who not in json.dumps(got)
    for wrong, said, text in out:
        assert not wrong, text
        for f in said["files"]:
            if f.endswith(".zip"):
                with zipfile.ZipFile(f) as z:
                    data = b"".join(z.read(n) for n in z.namelist())
            else:
                data = Path(f).read_bytes()
            assert b"SECRET" not in data, f
    assert "and 2 rates, shifts" in out[0][1]["note"]
    assert program[0] and "named people" in program[2]


# ---- Where files go -------------------------------------------------------

def _link(at, to):
    if sys.platform == "win32":        # a junction needs no privilege
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)],
                       check=True, capture_output=True)
    else:
        at.symlink_to(to, target_is_directory=True)


@pytest.fixture
def places(tmp_path):
    for name in ("work", "out", "elsewhere"):
        (tmp_path / name).mkdir()
    return tmp_path


def test_files_can_go_to_a_folder_that_is_not_read(places):
    policy = P.Policy.create(places / "work", allow="export",
                             write_to=places / "out")
    folder, written = P.write_folder(policy, "r", {"a.txt": b"1"})
    assert folder.parent == (places / "out").resolve()
    assert written[0].read_bytes() == b"1" and _files(places / "work") == []
    with pytest.raises(P.PolicyError):
        policy.input_file(str(written[0]))
    with pytest.raises(P.PolicyError):
        P.Policy.create(places / "work", write_to=places / "absent")


def test_a_folder_replaced_by_a_link_gets_nothing(places):
    out = places / "out"
    policy = P.Policy.create(places / "work", allow="export", write_to=out)
    out.rmdir()
    _link(out, places / "elsewhere")
    with pytest.raises(P.PolicyError, match="not the one"):
        P.write_folder(policy, "r", {"a.txt": b"1"})
    os.unlink(out) if sys.platform != "win32" else os.rmdir(out)
    with pytest.raises(P.PolicyError, match="not the one"):
        P.write_folder(policy, "r", {"a.txt": b"1"})
    assert _files(places / "elsewhere") == []


def test_a_link_put_in_place_of_the_new_folder_gets_nothing(places):
    policy = P.Policy.create(places / "out", allow="export")
    with policy.new_folder("r") as folder:
        moved = places / "out" / "moved"
        try:
            os.rename(folder.path, moved)
        except PermissionError:         # Windows holds the folder
            assert sys.platform == "win32"
        else:
            _link(folder.path, places / "elsewhere")
        folder.write("a.txt", b"1")
        assert (moved if moved.exists() else folder.path).joinpath(
            "a.txt").read_bytes() == b"1"
    assert _files(places / "elsewhere") == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_a_file_says_where_it_is_before_it_is_written(places, monkeypatch):
    """Without the hold, a junction could take the folder's place."""
    monkeypatch.setattr(P, "_hold", lambda folder: 0)
    monkeypatch.setattr(P, "_release", lambda handle: None)
    policy = P.Policy.create(places / "out", allow="export")
    with policy.new_folder("r") as folder:
        os.rmdir(folder.path)
        _link(folder.path, places / "elsewhere")
        with pytest.raises(P.PolicyError):
            folder.write("a.txt", b"1")
    assert _files(places / "elsewhere") == []


def test_a_file_made_at_the_last_moment_is_kept(places, monkeypatch):
    policy = P.Policy.create(places / "out", allow="export")
    real = P.NewFolder._publish

    def late(self, part, target, data):
        (self.path / "b.txt").write_bytes(b"theirs")
        real(self, part, target, data)

    def first(self, part, target, data):
        monkeypatch.setattr(P.NewFolder, "_publish", late)
        real(self, part, target, data)
    monkeypatch.setattr(P.NewFolder, "_publish", first)
    with pytest.raises(FileExistsError):
        P.write_folder(policy, "r", {"a.txt": b"1", "b.txt": b"2"})
    # Ours are gone, the other program's is not.
    assert _files(places / "out") == ["r", "r/b.txt"]
    assert (places / "out" / "r" / "b.txt").read_bytes() == b"theirs"


@pytest.mark.skipif(sys.platform == "win32", reason="Linux and macOS")
def test_a_disk_without_second_names(places, monkeypatch):
    def refuse(*_a, **_k):
        raise PermissionError("no such names here")
    monkeypatch.setattr(os, "link", refuse)
    policy = P.Policy.create(places / "out", allow="export")
    P.write_folder(policy, "r", {"a.txt": b"1"})
    assert _files(places / "out") == ["r", "r/a.txt"]
    with policy.new_folder("s") as folder:
        (folder.path / "a.txt").write_bytes(b"theirs")
        with pytest.raises(FileExistsError):
            folder.write("a.txt", b"2")
    assert _files(places / "out" / "s") == ["a.txt"]
    assert (places / "out" / "s" / "a.txt").read_bytes() == b"theirs"
