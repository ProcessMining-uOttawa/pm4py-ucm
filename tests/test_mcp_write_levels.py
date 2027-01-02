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
    ("export_decision_record", {"proposals": [
        {"name": "no check", "changes": [CHANGE]}]}, "export"),
    ("save_project", {"include_log": True}, "export-log")]


def _files(folder):
    return sorted(p.relative_to(folder).as_posix()
                  for p in Path(folder).rglob("*"))


def _to_write(tool, more, handles):
    source = {"export_change_picture": "source",
              "export_decision_record": "source"}.get(tool, "result")
    return {source: handles["result"], **more}


# ---- Every writer at every level --------------------------------------------

@needs_sdk
@pytest.mark.parametrize("level", P.LEVELS)
def test_every_writer_at_every_level(workdir, level):
    before = _files(workdir)

    async def steps(call, client):
        listed = {t.name: t for t in (await client.list_tools()).tools}
        log, scenarios, _cmp = await _compared(call)
        wrong, _got, text = await call(
            "update_settings", project=log["project"],
            changes={"dependencies": {"confirmed_by": "the owner", "steps": [
                {"activity": "Check", "waits_for": ["Register"]},
                {"activity": "Close", "waits_for": ["Check"]}]}})
        assert not wrong, text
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
        else:
            assert not wrong and wrote, text
    if level == "analyse":
        assert _files(workdir) == before
        assert listed["show_picture"].annotations.read_only_hint
    names = {t for t, *_ in WRITERS} | {"show_picture"}
    assert names == {"export_files", "save_project", "export_change_picture",
                     "export_decision_record", "show_picture"}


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


@needs_sdk
def test_a_project_cannot_ask_for_the_log(workdir):
    async def save(call, _client):
        _e, log, _t = await call("open_log", path="routes.xes")
        return (await call("save_project", project=log["project"],
                           include_log=True))[1]
    file = Path(session(workdir, save)["files"][0])

    async def steps(call, _client):
        _e, got, _t = await call("open_project",
                                 path=str(file.relative_to(workdir.resolve())))
        return await call("save_project", project=got["project"],
                          include_log=True)
    before = _files(workdir)
    wrong, _said, text = session(workdir, steps, policy={"allow": "export"})
    assert wrong and "--allow export-log" in text
    assert _files(workdir) == before


@needs_sdk
@pytest.mark.parametrize("level", P.LEVELS)
def test_a_handle_that_is_gone_writes_nothing(workdir, level):
    before = _files(workdir)

    async def steps(call, _client):
        return [(needs, await call(tool, **_to_write(
            tool, more, {"result": "r-gone"}))) for tool, more, needs in WRITERS]
    for needs, (wrong, _said, text) in session(
            workdir, steps, policy={"allow": level}):
        allowed = P.LEVELS.index(needs) <= P.LEVELS.index(level)
        assert wrong and (f"--allow {needs}" in text) is not allowed
    assert _files(workdir) == before


@needs_sdk
@pytest.mark.parametrize("step", ["_create", "_before", "_rename"])
def test_a_full_disk_is_said_and_leaves_nothing(workdir, monkeypatch, step):
    before = _files(workdir)

    async def steps(call, _client):
        _log, scenarios, _cmp = await _compared(call)

        def full(_folder):
            raise OSError(28, "No space left")
        _during(monkeypatch, step, full)
        return await call("export_files", result=scenarios["result"],
                          files=["jucm"])
    wrong, _said, text = session(workdir, steps)
    assert wrong and "could not be written" in text
    assert str(workdir) not in text and _files(workdir) == before


# ---- Pictures -----------------------------------------------------------

@needs_dot
@pytest.mark.parametrize("level", P.LEVELS[1:])
def test_a_picture_is_a_file_where_files_are_allowed(workdir, level):
    async def steps(call, _client):
        _log, scenarios, _cmp = await _compared(call)
        return await call("show_picture", result=scenarios["result"])
    wrong, said, text = session(workdir, steps, policy={"allow": level})
    assert not wrong and Path(said["file"]).is_file(), text
    assert "performers in the files: as in the log" in said["note"]


@needs_sdk
def test_without_files_nor_pictures_it_says_what_to_do(workdir):
    before = _files(workdir)

    async def steps(call, _client):
        _log, scenarios, _cmp = await _compared(call)
        return await call("show_picture", result=scenarios["result"])
    wrong, _said, text = session(workdir, steps, policy={"allow": "analyse"})
    assert wrong and "cannot show pictures" in text and "again" in text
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
def _approve(workdir, *activities):
    file = workdir.parent / f"{workdir.name}-names.csv"
    file.write_text("name,new_name\n" + "".join(
        f"{a},{a}\n" for a in activities), "utf-8")
    return file


def test_a_protected_server_writes_no_name_that_a_project_brings(workdir):
    """Rates, shifts, approvals and dashboards of a project made without
    protection name people whom the log no longer does."""
    who = "SECRETNAME Zoe"
    names = _approve(workdir, "Register", "Check", "Close")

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
    got, out, program = session(workdir, steps, policy={
        "protected": True, "names": names})
    assert who not in json.dumps(got)
    for wrong, said, text in out:
        assert not wrong, text
        for f in said["files"]:
            if f.endswith(".zip"):
                with zipfile.ZipFile(workdir / f) as z:
                    data = b"".join(z.read(n) for n in z.namelist())
            else:
                data = (workdir / f).read_bytes()
            assert b"SECRET" not in data, f
    assert "and 2 rates, shifts" in out[0][1]["note"]
    assert program[0] and "named people" in program[2]


HOW = "Alice SECRET"


def _small_log(role="Clerk"):
    import pandas as pd
    t = pd.Timestamp("2026-01-05 09:00", tz="UTC")
    return pd.DataFrame({
        "case:concept:name": ["SECRETCASE"] * 2, "concept:name": ["A", "B"],
        "time:timestamp": [t, t + pd.Timedelta("1h")],
        "org:resource": [HOW] * 2, "org:role": [role] * 2})


def _config(log, step=None, **values):
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.project import compute
    config = compute.complete({})
    if "cost_model" in values:
        values["cost_model"] = {
            **CostModel.from_dict(values["cost_model"]).to_dict(),
            **{k: v for k, v in values["cost_model"].items()
               if k == "working_hours"}}
    config.update(values)
    if step is not None:
        config["filter_spec"] = [["pseudonymise", [
            [k, step.get(k, False)] for k in ("cases", "resources", "roles")]
            + [["attributes", []]]]]
    return compute.resolved(config, log)


def _zip_of(log, config, protected):
    import io
    from types import SimpleNamespace

    from pm4py_ucm.mcp import exports
    from pm4py_ucm.project.schema import LogRef, ProjectDoc
    doc = ProjectDoc(config=config, log=LogRef(
        source="upload", name="l.csv", kind="csv", sha256=""))
    data = exports.bundle(SimpleNamespace(
        log=log, doc=doc, shown=None,
        file=log.to_csv(index=False).encode()), doc,
        protected=protected)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n).decode("utf-8") for n in z.namelist()}


WEEK = {"0": [["09:00", "17:00"]]}
NAMED = {
    "a role in the performers' column": {"cost_model": {
        "rows": [["role", HOW, 10]], "role_column": "org:resource"}},
    "a role": {"cost_model": {"rows": [["role", HOW, 10]]}},
    "a column that is gone": {"cost_model": {
        "rows": [["resource", HOW, 10]], "resource_column": "former"}},
    "a model not in use": {"cost_model": {
        "rows": [["resource", HOW, 10], ["role", HOW, 10]], "source": "log",
        "role_column": "gone", "resource_column": "former"}},
    "a calendar": {"business_calendar": {
        "week": WEEK, "holidays": [["2026-01-06", "2026-01-06", HOW]],
        "shifts": {HOW: {"week": WEEK}, HOW + " 2": {"week": WEEK}},
        "assign": [["resource", HOW, HOW], ["role", HOW, HOW]],
        "resource_column": "former"}},
    "a calendar inside a cost model": {"cost_model": {
        "rows": [], "working_hours": {
            "week": WEEK, "holidays": [], "shifts": {HOW: {"week": WEEK}},
            "assign": [["resource", HOW, HOW]],
            "resource_column": "former"}}},
    "permissions": {"permissions": {"rows": [["A", "resource", HOW],
                                             ["A", "role", HOW]]}},
    "approvals": {"dependencies": {"confirmed_by": HOW, "rows": [["B", ["A"], None]]},
                  "route_rules": {"rules": [{
                      "name": "x", "status": "permitted",
                      "activities": ["A"], "decided_by": HOW,
                      "reason": HOW, "date": HOW}]}},
    "an unknown setting": {"of_a_newer_version": HOW}}


@needs_sdk
@pytest.mark.parametrize("what", NAMED)
def test_no_setting_of_a_protected_server_names_people(what):
    """Whichever column a rate or a shift names, there or not, used or
    not."""
    from pm4py_ucm.mcp import settings as S
    from pm4py_ucm.project.privacy import without_people
    log = _small_log()
    config = _config(log, **NAMED[what])
    assert not S.checked_stored(config) and HOW in json.dumps(config)
    config = S.protect(config, log)
    assert HOW not in json.dumps(S.shown(config, protected=True))
    assert HOW not in json.dumps(without_people(config)[0])
    for name, text in _zip_of(log, config, True).items():
        assert HOW not in text, name


@needs_sdk
def test_rates_still_count_on_a_protected_server():
    """They are hidden, not lost: in the server, and in the project that is
    saved with its log, on the pseudonym."""
    from pm4py_ucm.mcp import settings as S
    log = _small_log()
    config = S.protect(_config(log, cost_model={"rows": [
        ["resource", HOW, 10], ["resource", "someone else", 10],
        ["role", "Clerk", 5], ["activity", "A", None, 1]]}), log)
    assert len(config["cost_model"]["rows"]) == 4
    seen = S.shown(config, protected=True)["cost_model"]
    assert (seen["rates_of_individual_performers"],
            seen["rates_of_roles"], len(seen["rows"])) == (2, 1, 1)
    assert len(S.shown(config, protected=False)["cost_model"]["rows"]) == 4
    rows = json.loads(_zip_of(log, config, True)["project.json"])[
        "config"]["cost_model"]["rows"]
    assert [r[:2] for r in rows] == [
        ["resource", "Resource 1"], ["role", "Role 1"], ["activity", "A"]]


@needs_sdk
def test_the_three_answers_with_settings_name_nobody(workdir):
    policy = {"protected": True, "names": _approve(workdir, "Check")}
    rates = {"cost_model": {"rows": [
        {"kind": "role", "name": HOW, "rate_per_hour": 9}]},
        "route_rules": {"rules": [{
            "name": "direct", "status": "permitted", "activities": ["Check"],
            "decided_by": HOW, "reason": HOW}]}}

    async def steps(call, _client):
        _e, log, _t = await call("open_log", path="routes.xes")
        p = log["project"]
        changed = await call("update_settings", project=p, changes=rates)
        got = await call("get_settings", project=p)
        saved = await call("save_project", project=p)
        return changed, got, saved
    async def plain(call, _client):
        _e, log, _t = await call("open_log", path="routes.xes")
        await call("update_settings", project=log["project"], changes=rates)
        return (await call("save_project", project=log["project"]))[1]
    file = Path(session(workdir, plain)["files"][0])
    assert HOW in file.read_text("utf-8")

    async def reopened(call, _client):
        return await call("open_project", log_path="routes.xes",
                          path=str(file.relative_to(workdir.resolve())))
    answers = [*session(workdir, steps, policy=policy),
               session(workdir, reopened, policy=policy)]
    for wrong, _said, text in answers:
        assert not wrong and HOW not in text, text
    for _w, said, _t in (answers[0], answers[1], answers[3]):
        assert said["settings"]["cost_model"]["rates_of_roles"] == 1
        # That somebody decided is kept: it changes what is concluded.
        assert said["settings"]["route_rules"]["rules"][0]["decided_by"]


REAL, HIDDEN = "as in the log", "pseudonyms"


@needs_sdk
@pytest.mark.parametrize("step, expected", [
    (None, (REAL, REAL, REAL)), ({}, (REAL, REAL, REAL)),
    ({"cases": True}, (HIDDEN, REAL, REAL)),
    ({"resources": True}, (REAL, HIDDEN, REAL)),
    ({"cases": True, "resources": True}, (HIDDEN, HIDDEN, REAL)),
    ({"cases": True, "resources": True, "roles": True}, (HIDDEN,) * 3)])
def test_what_is_said_of_names_is_what_the_file_holds(step, expected):
    from pm4py_ucm.mcp import exports
    log = _small_log()
    config = _config(log, step)
    who = exports.named(config, log.columns)
    assert tuple(who.values()) == expected
    data = "".join(text for name, text in _zip_of(log, config, False).items()
                   if name != "project.json")
    for value, said in zip(("SECRETCASE", HOW, "Clerk"), expected):
        assert (value in data) is (said == REAL)


@needs_sdk
def test_another_column_of_performers_counts(workdir):
    from pm4py_ucm.mcp import exports
    log = _small_log().assign(handler=HOW)
    config = _config(log, {"resources": True}, resource_attribute="handler")
    assert exports.named(config, log.columns)["performers"] == exports.PARTLY


@needs_sdk
def test_a_project_with_its_own_privacy_step_is_described_as_such(workdir):
    """Without --protected: what a file is said to hold follows the step."""
    def step(cases, resources):
        return {"filter_spec": {"pseudonymise": {
            "cases": cases, "resources": resources, "roles": False}}}

    async def steps(call, _client):
        _e, log, _t = await call("open_log", path="routes.xes")
        p, out = log["project"], []
        for asked in ((False, False), (False, True)):
            wrong, _g, text = await call("update_settings", project=p,
                                         changes=step(*asked))
            assert not wrong, text
            _e, made, text = await call("discover_model", project=p)
            out.append([await call("save_project", project=p,
                                   include_log=True),
                        await call("export_files", result=made["result"],
                                   files=["jucm"])])
        return out
    for (saved, files), said in zip(session(workdir, steps), (REAL, HIDDEN)):
        assert not saved[0] and not files[0]
        assert "whole log" in saved[1]["note"]
        assert f"names of performers: {said}" in saved[1]["note"]
        assert "Case ids: as in the log" in saved[1]["note"]
        assert f"performers in the files: {said}" in files[1]["note"]
        manifest = json.loads(next(
            Path(f) for f in files[1]["files"]
            if f.endswith("manifest.json")).read_text("utf-8"))
        assert manifest["performers"] == said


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


def test_a_link_with_the_number_of_the_old_folder_gets_nothing(places):
    """Linux gives a new link the number of the folder just removed."""
    import dataclasses
    out = places / "out"
    policy = P.Policy.create(places / "work", allow="export", write_to=out)
    out.rmdir()
    _link(out, places / "elsewhere")
    policy = dataclasses.replace(policy, output_id=P._identity(out))
    with pytest.raises(P.PolicyError, match="not the one"):
        P.write_folder(policy, "r", {"a.txt": b"1"})
    assert _files(places / "elsewhere") == []


def _during(monkeypatch, step, act, *, call=1):
    """Do ``act(folder)`` just before the ``call``-th time of ``step``."""
    real, seen = getattr(P.NewFolder, step), []

    def patched(self, *args):
        seen.append(1)
        if len(seen) == call:
            act(self)
        return real(self, *args)
    monkeypatch.setattr(P.NewFolder, step, patched)


TWO = {"a.txt": b"1", "b.txt": b"2"}


@pytest.fixture
def out(places):
    return P.Policy.create(places / "out", allow="export")


@pytest.mark.parametrize("step", ["_create", "_rename"])
@pytest.mark.parametrize("link", [False, True])
def test_a_folder_moved_away_is_not_an_export(out, places, monkeypatch,
                                              step, link):
    """Moved out of the folder written to, by a program with the user's
    rights: what the server had written is taken back."""
    def move(folder):
        try:
            os.rename(folder.path, places / "elsewhere" / "taken")
        except PermissionError:         # Windows holds the folder
            assert sys.platform == "win32"
            return
        if link:
            _link(folder.path, places / "elsewhere")
    # Before the check that comes ahead of the step.
    _during(monkeypatch, "_check", move, call=3 if step == "_create" else 4)
    if sys.platform == "win32":
        P.write_folder(out, "r", TWO)
        assert _files(places / "out") == ["r", "r/a.txt", "r/b.txt"]
        assert _files(places / "elsewhere") == []
        return
    with pytest.raises(P.PolicyError, match="could not be removed"):
        P.write_folder(out, "r", TWO)
    assert _files(places / "elsewhere") == ["taken"]
    assert not (places / "out" / "r").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Linux and macOS")
def test_a_folder_moved_at_the_end_is_not_reported_as_written(
        out, places, monkeypatch):
    real = P.NewFolder._rename

    def moved(self, name):
        done = real(self, name)
        os.rename(places / "out" / name, places / "elsewhere" / name)
        return done
    monkeypatch.setattr(P.NewFolder, "_rename", moved)
    with pytest.raises(P.PolicyError, match="cannot say where"):
        P.write_folder(out, "r", TWO)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_a_file_says_where_it_is_before_it_is_written(
        out, places, monkeypatch):
    """Without the hold, a junction could take the folder's place."""
    def swap(folder):
        P._k32.CloseHandle(folder._handle)
        folder._handle = None
        os.rmdir(folder.path)
        _link(folder.path, places / "elsewhere")
        monkeypatch.setattr(P.NewFolder, "_check", lambda *_a: None)
    _during(monkeypatch, "_create", swap)
    with pytest.raises(P.PolicyError):
        P.write_folder(out, "r", {"a.txt": b"1"})
    assert all(p.stat().st_size == 0
               for p in (places / "elsewhere").iterdir())


@pytest.mark.parametrize("theirs", ["folder", "full folder", "file", "link"])
def test_a_name_taken_at_the_last_moment_is_kept(out, places, monkeypatch,
                                                 theirs):
    target = places / "out" / "r"

    def take(_folder):
        if theirs == "file":
            target.write_bytes(b"theirs")
        elif theirs == "link":
            _link(target, places / "elsewhere")
        else:
            target.mkdir()
            if theirs == "full folder":
                (target / "a.txt").write_bytes(b"theirs")
    _during(monkeypatch, "_rename", take)
    folder, files = P.write_folder(out, "r", TWO)
    assert folder.name == "r-2" and [f.read_bytes() for f in files] == [
        b"1", b"2"]
    assert _files(places / "elsewhere") == []
    if theirs == "file":
        assert target.read_bytes() == b"theirs"
    elif theirs == "full folder":
        assert (target / "a.txt").read_bytes() == b"theirs"
        assert _files(target) == ["a.txt"]


@pytest.mark.skipif(sys.platform == "win32", reason="Linux and macOS")
@pytest.mark.parametrize("theirs", ["full", "file"])
def test_a_folder_taken_between_two_calls_is_kept(out, places, monkeypatch,
                                                  theirs):
    """The name is claimed with an empty folder first: whoever puts something
    there, or takes it, keeps it."""
    target, real, seen = places / "out" / "r", os.rename, []

    def rename(src, dst, **where):
        if not seen:
            seen.append(1)
            if theirs == "file":
                target.rmdir()
                target.write_bytes(b"theirs")
            else:
                (target / "x").write_bytes(b"theirs")
        return real(src, dst, **where)
    monkeypatch.setattr(os, "rename", rename)
    folder, _f = P.write_folder(out, "r", TWO)
    assert folder.name == "r-2"
    kept = target if theirs == "file" else target / "x"
    assert kept.read_bytes() == b"theirs"


def test_nothing_of_another_program_is_deleted(out, places, monkeypatch):
    """Another program replaces one of our files and adds one, while they are
    private: both of its files are kept, ours goes, nothing is exported."""
    def meddle(folder):
        os.replace(folder.path / "a.txt", places / "elsewhere" / "ours")
        (folder.path / "a.txt").write_bytes(b"theirs")
        (folder.path / "c.txt").write_bytes(b"theirs")
    _during(monkeypatch, "_found", meddle)
    with pytest.raises(P.PolicyError, match="unfinished folder") as said:
        P.write_folder(out, "r", TWO)
    left = [p for p in (places / "out").iterdir()]
    assert len(left) == 1 and left[0].name in str(said.value)
    assert _files(left[0]) == ["a.txt", "c.txt"]
    assert {(left[0] / n).read_bytes() for n in _files(left[0])} == {
        b"theirs"}


def test_a_file_edited_before_the_end_stops_the_export(
        out, places, monkeypatch):
    """The same file, with other contents."""
    _during(monkeypatch, "_found", lambda folder: (
        folder.path / "a.txt").write_bytes(b"x"))
    with pytest.raises(P.PolicyError, match="another program changed"):
        P.write_folder(out, "r", TWO)
    assert _files(places / "out") == []


def test_a_file_removed_at_the_last_moment_is_said(out, places, monkeypatch):
    _during(monkeypatch, "_rename", lambda folder: (
        folder.path / "a.txt").unlink())
    with pytest.raises(P.PolicyError, match="changed or") as said:
        P.write_folder(out, "r", TWO)
    assert str(places / "out" / "r") in str(said.value)
    assert _files(places / "out") == ["r", "r/b.txt"]   # not taken back


@pytest.mark.skipif(sys.platform == "win32", reason="Linux and macOS")
def test_a_folder_whose_rights_cannot_change_stays_closed(
        out, monkeypatch):
    def refuse(*_a):
        raise PermissionError("no rights here")
    monkeypatch.setattr(os, "fchmod", refuse)
    folder, files = P.write_folder(out, "r", TWO)
    assert files[0].read_bytes() == b"1"
    assert folder.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("step", ["_create", "_before", "_rename"])
def test_a_failure_leaves_nothing(out, places, monkeypatch, step):
    def fail(_folder):
        raise OSError("disk full")
    _during(monkeypatch, step, fail, call=1 if step == "_rename" else 2)
    with pytest.raises(OSError, match="disk full"):
        P.write_folder(out, "r", TWO)
    assert _files(places / "out") == []


@pytest.mark.skipif(sys.platform == "win32", reason="Linux and macOS")
def test_nobody_else_can_enter_before_the_end(out, places, monkeypatch):
    seen = []
    _during(monkeypatch, "_rename", lambda f: seen.append(
        f.path.stat().st_mode & 0o777))
    folder, _files_ = P.write_folder(out, "r", TWO)
    (places / "out" / "plain").mkdir()
    assert seen == [0o700]
    assert folder.stat().st_mode == (places / "out" / "plain").stat().st_mode


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_a_scanner_that_reads_a_file_only_delays_the_export(
        out, monkeypatch):
    import threading
    opened = []

    def scan(folder):
        opened.append(open(folder.path / "a.txt", "rb"))
        threading.Timer(0.4, opened[0].close).start()
    _during(monkeypatch, "_rename", scan)
    folder, files = P.write_folder(out, "r", TWO)
    assert folder.name == "r" and files[0].read_bytes() == b"1"
