"""Names of activities, columns and files on a protected server (#382): what
nobody approved is in no answer, error, picture or file."""
from __future__ import annotations

import base64
import gzip
import io
import itertools
import json
import re
import subprocess
import sys
import zipfile

import pandas as pd
import pytest

pytest.importorskip("pm4py")
pytest.importorskip("mcp")

from pm4py_ucm.mcp import cli  # noqa: E402
from pm4py_ucm.mcp.policy import Policy, PolicyError  # noqa: E402
from pm4py_ucm.util import approved_names as N  # noqa: E402
from tests.test_mcp_server import needs_dot  # noqa: E402

T0 = pd.Timestamp("2024-01-01 08:00", tz="UTC")
#: In every name that is not approved.
SECRET = re.compile("dupont|z[ée]no|zeno", re.I)
LONG = "Second reading by Dr Zénon Dupont " + "é" * 120
REVIEW = "Review by Dr Dupont"
NAMES = [("activity", "Intake", "Intake"),
         ("activity", REVIEW, "Specialist review"),
         ("column", "Site", "Site")]


def _names(folder, rows=NAMES, name="names.csv"):
    file = folder / name
    pd.DataFrame(rows, columns=["what", "name", "new_name"]).to_csv(
        file, index=False, encoding="utf-8-sig")
    return file


@pytest.fixture
def work(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    rows = []
    for c in range(24):
        steps = ["Intake", REVIEW, LONG if c % 3 else LONG + " (again)",
                 "Close file"]
        if c % 4 == 0:
            steps.remove(REVIEW)
        for i, act in enumerate(steps):
            t = T0 + pd.Timedelta(days=c, hours=3 * i)
            rows.append({
                "Dossier Dupont": f"Dupont-{c}", "Action de Zénon": act,
                "Fin Dupont": t + pd.Timedelta(hours=1), "Debut Dupont": t,
                "Fonction": "Clerk of Dupont" if i else "Desk",
                "Qui": f"Zénon {c % 3}",
                "Site": "Dupont clinic" if c % 2 else "North",
                "lifecycle:transition":
                    "complete" if c % 5 else "checked by Dupont",
                "Note Dupont": 7 + c, "cost of Dupont": 5})
    pd.DataFrame(rows).to_csv(folder / "Dupont claims.csv", index=False)
    return folder


COLUMNS = {"case": "Dossier Dupont", "activity": "Action de Zénon",
           "timestamp": "Fin Dupont", "start": "Debut Dupont",
           "role": "Fonction", "resource": "Qui"}


def session(folder, steps, pictures=False, **policy):
    import anyio
    from mcp import Client
    from mcp.client import advertise

    from pm4py_ucm.mcp.server import build_server

    async def main():
        app = build_server(Policy.create(folder, **{
            "allow": "export-log", "protected": True, **policy}), wait_s=60)
        ext = [advertise("io.modelcontextprotocol/ui", {
            "mimeTypes": ["text/html;profile=mcp-app"]})] if pictures else None
        async with Client(app, extensions=ext) as client:
            said = []

            async def call(tool, _fails=False, **arguments):
                r = await client.call_tool(tool, arguments)
                text = r.model_dump_json()
                said.append((tool, text))
                assert bool(r.is_error) is _fails, text[:600]
                return r.content[0].text if _fails else r.structured_content
            out = await steps(call, client)
            return out, said
    return anyio.run(main)


def _all_of(data: bytes, name: str) -> str:
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return "\n".join([*z.namelist(), *(
                z.read(n).decode("utf-8") for n in z.namelist())])
    return data.decode("utf-8")


def _written(folder):
    """Every file and folder made there, by name and by contents."""
    for f in sorted(folder.rglob("*")):
        yield f.relative_to(folder).as_posix(), (
            _all_of(f.read_bytes(), f.name) if f.is_file() else "")


def _nobody(texts):
    for where, text in texts:
        for t in (where, text, text.encode().decode("unicode_escape", "ignore")):
            hit = SECRET.search(t)
            assert not hit, f"{where}: {t[max(0, hit.start() - 80):][:200]}"


async def _open(call, client):
    """The mapping, from the columns that a first refusal lists."""
    text = await call("open_log", True, path="Dupont claims.csv")
    assert "Column 1" in text and "Site" in text
    return await call("open_log", path="Dupont claims.csv", columns={
        "case": "Column 1", "activity": "Column 2", "timestamp": "Column 3",
        "start": "Column 4", "role": "Column 5", "resource": "Column 6"})


@needs_dot
def test_no_unapproved_name_goes_out(work, tmp_path):
    out = tmp_path / "out"
    out.mkdir()

    async def steps(call, client):
        log = await _open(call, client)
        p = log["project"]
        about = await call("describe_log", project=p)
        s = await call("synthesize_scenarios", project=p, noise_threshold=0.0)
        r = s["result"]
        a, b = [x["name"] for x in s["scenarios"][:2]]
        both = (await call("compare_scenarios", result=r, scenario_a=a,
                           scenario_b=b))["result"]
        await call("list_scenarios", result=r, with_routes=True)
        await call("scenario_coverage", result=r)
        for source in (p, r):
            await call("find_hotspots", source=source)
        await call("compare_cohorts", source=p,
                   a={"attribute": "Site", "value": "Site 1"},
                   b={"attribute": "Site", "value": "Site 2"})
        await call("compare_periods", source=p, change_date="2024-01-12")
        await call("analyse_workload", source=p)
        await call("screen_automation", source=p)
        await call("update_settings", project=p,
                   changes={"split_attribute": "Site"})
        m = (await call("discover_model", project=p))["result"]
        for result in (r, both, m):
            await call("show_picture", result=result)
        await call("export_files", result=r, files=[
            "jucm", "bpmn", "svg", "python", "notebook"])
        await call("export_files", result=both, files=["svg", "python"])
        await call("export_files", result=m, files=["jucm", "svg"])
        await call("save_project", project=p)
        await call("save_project", project=p, include_log=True)
        await call("get_settings", project=p, formats=["filter_spec"])
        listed = await client.list_tools()
        for prompt in (await client.list_prompts()).prompts:
            await client.get_prompt(prompt.name, {"log": "a.csv"})
        return log, about, listed.model_dump_json()
    (log, about, listed), said = session(
        work, steps, pictures=True, names=_names(tmp_path), write_to=out)
    pictures = [json.loads(t)["_meta"] if "_meta" in json.loads(t) else
                json.loads(t)["meta"] for tool, t in said
                if tool == "show_picture"]
    svgs = [("a picture", gzip.decompress(base64.b64decode(
        m["pm4py-ucm/picture"]["svg"])).decode("utf-8")) for m in pictures]
    files = list(_written(out))
    assert len(svgs) == 3 and len(files) > 12
    _nobody([*said, *svgs, *files, ("the list", listed)])

    # What was approved is there, and the rest has numbers.
    names = {a["activity"] for a in about["activities"]}
    assert names == {"Intake", "Specialist review", "Activity 1", "Activity 2",
                     "Activity 3"}
    assert log["log"].startswith("log-") and "3 activities" in log[
        "quality_notes"][0]
    assert any("Specialist review" in t for _n, t in svgs)
    assert {a["attribute"].removeprefix("case:")
            for a in about["attributes"]} >= {"Site"}
    # The list that links old and new names is in no file.
    assert not any("new_name" in t and "Specialist review," in t
                   for _n, t in files)


def test_the_program_reads_the_original_log(work, tmp_path):
    """It gives the same model, with the names file beside it."""
    async def steps(call, client):
        p = (await _open(call, client))["project"]
        r = (await call("discover_model", project=p))["result"]
        return await call("export_files", result=r, files=["jucm", "python"])
    out, _said = session(work, steps, names=_names(tmp_path))
    folder = work / out["folder"]
    _names(folder)
    done = subprocess.run(
        [sys.executable, "pipeline.py", str(work / "Dupont claims.csv")],
        cwd=folder, capture_output=True, text=True, timeout=100,
        encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stderr[-2000:]

    def names(file):
        text = file.read_text("utf-8")
        return sorted(re.findall(r'<respDefs? [^>]*name="([^"]*)"', text)
                      or re.findall(r'<responsibilities [^>]*name="([^"]*)"',
                                    text))
    mine = names(folder / "model.jucm")
    assert mine and names(folder / "pm4py_ucm_output" / "model.jucm") == mine
    (folder / "names.csv").unlink()
    done = subprocess.run(
        [sys.executable, "pipeline.py", str(work / "Dupont claims.csv")],
        cwd=folder, capture_output=True, text=True, timeout=100)
    assert done.returncode, "without the names file it must not go on"


def _project(work, **config):
    """A project that someone saved without protection."""
    async def steps(call, _client):
        p = (await call("open_log", path="Dupont claims.csv",
                        columns=COLUMNS))["project"]
        return await call("save_project", project=p)
    out, _said = session(work, steps, protected=False)
    from pathlib import Path
    doc = json.loads(Path(out["files"][0]).read_text("utf-8"))
    doc["config"].update(config)
    file = work / "Projet Dupont.ucmproj.json"
    file.write_text(json.dumps(doc), "utf-8")
    return file.name


#: Settings that hold a name, each as a project stores it.
PLANTED = {
    "filter_spec": [
        ["attr_expr", 'attr("Site") == "Dupont clinic"'],
        ["exclude_activities", ["Dupont's own"]],
        ["rename_map", [["Close file", "Close for Dupont"]]],
        ["require_activities", [REVIEW]],
        ["time_from", "Dupont"], ["of a newer Dupont", 1]],
    "currency": "Dupont $", "scenario_group_name": "Zénon",
    "resource_attribute": "Dupont", "split_attribute": "Dupont",
    "cost_columns": ["Dupont"], "family_attrs": ["Dupont"],
    "family_include_values": [["Site", ["Dupont clinic"]]],
    "simulation_a": "Dupont", "simulation_scenarios": ["Dupont"],
    "compare_a": "Dupont", "active_view": "Dupont",
    "overlay_nodes": ["Dupont"], "decomposition": [["Dupont", 1]],
    "target": {"hours": 5, "final_activities": ["Dupont"]},
    "dependencies": {"rows": [["Close file", ["Dupont"], None]],
                     "confirmed_by": "Dupont"},
    "route_rules": {"rules": [{
        "name": "Dupont's rule", "status": "required",
        "activities": ["Intake", REVIEW], "others": True,
        "without_before": [], "reason": "Dupont", "decided_by": "Dupont",
        "date": "Dupont"}]},
    "cost_model": {"rows": [["activity", "Dupont", None, 3, None, None],
                            ["activity", REVIEW, None, 3, None, None]],
                   "resource_column": "Dupont"},
    "permissions": {"rows": [["Dupont", "role", "Dupont"]],
                    "checked": ["Dupont"]},
    "csv_columns": ["Dupont"], "a_newer_setting_of_Dupont": "Dupont"}


@pytest.mark.parametrize("what", [*PLANTED, "all of them"])
def test_no_setting_of_a_project_brings_a_name(work, tmp_path, what):
    from pm4py_ucm.mcp.approved import approved_settings
    from pm4py_ucm.mcp.settings import start_config
    log = pd.DataFrame({
        "case:concept:name": ["1"] * 5, "concept:name": [
            "Intake", REVIEW, LONG, LONG + "!", "Close file"],
        "case:Site": "North", "Note Dupont": 1})
    _log, shown = N.approved_log(log, N.read_names(
        _names(tmp_path).read_bytes()))
    planted = PLANTED if what == "all of them" else {what: PLANTED[what]}
    got, lost = approved_settings(
        {**start_config(), **planted}, shown, translate=True)
    text = json.dumps(got, ensure_ascii=False)
    # The people of permissions and rates have a rule of their own.
    from pm4py_ucm.project.privacy import without_people
    assert not SECRET.search(json.dumps(without_people(got)[0],
                                        ensure_ascii=False)), text
    assert not SECRET.search(" ".join(lost))
    assert lost or what in ("csv_columns", "route_rules")
    if "filter_spec" in planted:        # an approved name is translated
        assert ["require_activities", ["Specialist review"]] in got[
            "filter_spec"]
    # What is not a name stays as it is.
    same, lost = approved_settings(start_config(), shown, translate=False)
    assert same == start_config() and not lost


#: Settings with a text in each place that can hold one.
_WEEK = {"0": [["09:00", "17:00"]]}
_CALENDAR = {"week": _WEEK, "holidays": [["2026-01-06", "2026-01-06", "q"]],
             "timezone": "UTC", "role_column": "q", "resource_column": "q",
             "shifts": {"q": {"week": _WEEK, "holidays": []}},
             "assign": [["resource", "q", "q"], ["role", "q", "q"]]}
RICH = {
    "filter_spec": [
        ["rename_map", [["Intake", "Intake"]]], ["attr_expr", 'attr("x")=="q"'],
        *([k, ["q"]] for k in (
            "start_activities", "end_activities", "require_activities",
            "forbid_activities", "exclude_activities")),
        ["time_from", "2024-01-01"], ["time_to", "2025-01-01"],
        ["require_mode", "any"],
        ["collapse_repeats", [["q"], None, "first", ["q"]]],
        ["variant_cap", [1, 2, [["attr_expr", 'attr("x")=="q"']]]],
        ["pseudonymise", [["cases", True], ["attributes", [["q", "drop"]]]]]],
    "business_calendar": _CALENDAR,
    "cost_model": {
        "rows": [["default", "q", 2, None, None, None],
                 ["resource", "q", 10, None, None, None],
                 ["role", "q", 3, None, None, None],
                 ["activity", "Intake", None, 1, None, None]],
        "source": "model", "currency": "EUR", "role_column": "q",
        "resource_column": "q", "hours": "24/7", "working_hours": _CALENDAR},
    "dependencies": {"confirmed_by": "q", "rows": [["Intake", ["q"], None]]},
    "route_rules": {"rules": [{
        "name": "q", "status": "permitted", "activities": ["Intake"],
        "others": True, "without_before": [], "reason": "q",
        "decided_by": "q", "date": "q"}]},
    "target": {"hours": 1, "final_activities": ["Intake"]},
    "permissions": {"rows": [["Intake", "resource", "q", True],
                             ["Intake", "role", "q", True]],
                    "checked": ["Intake"]},
    "measurements": {"columns": [{"column": "q", "unit": "mg",
                                  "counts_once_per": "case"}]},
    "family_include_values": [["Site", ["q"]]]}


def _places(value, path=()):
    """Every value and table, and a key that nobody knows."""
    if path:
        yield path
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _places(v, (*path, k))
        yield (*path, "+")
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            yield from _places(v, (*path, i))


def _put(value, path, text):
    if not path:
        return text
    out = json.loads(json.dumps(value))
    at = out
    for p in path[:-1]:
        at = at[p]
    at["of Dupont" if path[-1] == "+" else path[-1]] = text
    return out


def _settings():
    from pm4py_ucm.project.registry import REGISTRY
    return [s.id for s in REGISTRY]


@pytest.mark.parametrize("setting", _settings())
def test_a_name_in_any_text_of_any_setting_stays_here(setting):
    """In turn, in each place of each setting, as a text and inside a list or
    a table where none belongs: a new setting is covered too."""
    from types import SimpleNamespace

    from pm4py_ucm.mcp import exports as E
    from pm4py_ucm.mcp import settings as S
    from pm4py_ucm.mcp.approved import approved_settings
    from pm4py_ucm.project import compute
    from pm4py_ucm.project.io import load
    from pm4py_ucm.project.registry import REGISTRY
    from pm4py_ucm.project.schema import LogRef, ProjectDoc
    log, shown = N.approved_log(pd.DataFrame({
        "case:concept:name": ["1", "1", "2"],
        "concept:name": ["Intake", REVIEW, "Intake"],
        "time:timestamp": pd.date_range("2024-01-01", periods=3, tz="UTC"),
        "org:resource": ["q", "r", "q"], "org:role": "q",
        "case:Site": ["N", "N", "S"]}), _read(
            f"what,name,new_name\nactivity,Intake,Intake\nactivity,{REVIEW},"
            f"Specialist review\ncolumn,Site,Site\n"))
    base = S.start_config()
    s, = [s for s in REGISTRY if s.id == setting]
    value = RICH.get(setting, base.get(setting))
    if value in (None, []):
        value = {list: ["q"], dict: {}}.get(s.type, "")
    tried = 0
    for path, text in itertools.product(
            _places(json.loads(json.dumps(value))),
            ("Dupont", ["Dupont"], {"Dupont": 1})):
        config = {**base, setting: _put(value, path, text)}
        try:
            if S.checked_stored(config, quote=False):
                continue                    # refused when it is opened
        except Exception as exc:
            raise AssertionError((setting, path, text)) from exc
        tried += 1
        config, lost = approved_settings(
            compute.complete(config), shown, translate=True)
        config = S.protect(config, log)
        doc = ProjectDoc(LogRef("upload", "log.csv", "csv", ""), config)
        out = [*lost, json.dumps(S.shown(config, protected=True),
                                 default=str),
               json.dumps(E.without_people(doc)[0].to_dict(), default=str),
               json.dumps(load(E.bundle(SimpleNamespace(
                   log=log, doc=doc, shown=shown), doc, protected=True))[
                       0].to_dict(), default=str)]
        assert not any("Dupont" in t for t in out), (setting, path)
    if setting in ("cost_model", "business_calendar", "filter_spec"):
        assert tried > 3


def test_rates_and_calendars_lose_nothing_else():
    """What the library writes of them is known here, key by key."""
    from pm4py_ucm import BusinessCalendar
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.mcp.approved import approved_settings
    from pm4py_ucm.mcp.settings import start_config
    calendar = BusinessCalendar.from_dict({
        **_CALENDAR, "process_holidays": False, "role_column": "org:role",
        "resource_column": "org:resource"})
    model = {**CostModel(rows=[("resource", "q", 10)], source="both",
                         working_hours=calendar, currency="CAD").to_dict(),
             "hours": "calendar"}
    _out, shown = N.approved_log(_log("A"), None)
    config = {**start_config(), "cost_model": model,
              "business_calendar": calendar.to_dict()}
    for translate in (True, False):
        assert approved_settings(config, shown, translate=translate
                                 ) == (config, [])
    old = {"days": [0, 1], "start": "09:00", "end": "17:00"}
    config["cost_model"] = {**model, "working_hours": old}
    assert approved_settings(config, shown, translate=True) == (config, [])


def test_a_wrong_currency_alone_is_left_out():
    from pm4py_ucm.mcp.approved import approved_settings
    from pm4py_ucm.mcp.settings import start_config
    _out, shown = N.approved_log(_log("A"), None)
    rows = [["default", "", 2, None, None, None]]
    for said, kept in (("Dr Rowan", False), ("ZOE", False), ("CAD", True),
                       ("$", True), ("", True), ("€", True), ("C$", True),
                       (["Dr Rowan"], False), ({"Dr Rowan": 1}, False),
                       (7, False), ("!?", False), ("--", False)):
        model = {"rows": rows, "source": "model", "currency": said}
        got, lost = approved_settings(
            {**start_config(), "cost_model": model}, shown, translate=True)
        assert got["cost_model"]["rows"] == rows
        assert got["cost_model"].get("currency", "") == (said if kept else "")
        assert lost == ([] if kept else ["cost_model.currency"])


def test_a_project_and_a_failed_opening_name_nobody(work, tmp_path):
    file = _project(work, **{k: v for k, v in PLANTED.items() if k not in (
        "permissions", "decomposition", "overlay_nodes")})
    broken = _project(work, split_attribute={"Dupont": 1})
    (work / broken).rename(work / "broken.ucmproj.json")
    file = _project(work, filter_spec=PLANTED["filter_spec"][:4],
                    route_rules=PLANTED["route_rules"], currency="Dupont")
    (work / "bad Dupont.csv").write_text("Dupont;b\n1;2\n", "utf-8")
    (work / "Dupont.txt.pdf").write_text("x", "utf-8")
    columns = {"case": "Column 1", "activity": "Column 2",
               "timestamp": "Column 5"}

    async def steps(call, client):
        got = await call("open_project", path=file,
                         log_path="Dupont claims.csv")
        p = got["project"]
        for args in (
                {"path": "broken.ucmproj.json",
                 "log_path": "Dupont claims.csv"},
                {"path": file}, {"path": file, "log_path": "bad Dupont.csv"}):
            await call("open_project", True, **args)
        for args in ({"path": "bad Dupont.csv"}, {"path": "Dupont.txt.pdf"},
                     {"path": "no Dupont.csv"}, {"path": "../names.csv"},
                     {"path": "Dupont claims.csv", "columns": columns},
                     {"path": "Dupont claims.csv", "columns": {
                         **columns, "activity": "Dupont"}}):
            await call("open_log", True, **args)
        # Typed since: it would go to files, and is not repeated.
        for change in ({"filter_spec": {"exclude_activities": ["Dupont"]}},
                       {"filter_spec": {"rename_map": {"Intake": "Dupont"}}},
                       {"split_attribute": "Dupont"}, {"currency": "Dupont"},
                       {"measurements": {"columns": [{
                           "column": "Site", "unit": "Dupont",
                           "counts_once_per": "case"}]}}):
            await call("update_settings", True, project=p, changes=change)
        await call("compare_cohorts", True, source=p,
                   a={"performs": "Dupont"}, b={"performs": "Intake"})
        await call("save_project", project=p)
        return got
    out = tmp_path / "out"
    out.mkdir()
    got, said = session(work, steps, names=_names(tmp_path), write_to=out)
    _nobody([*said, *_written(out)])
    assert got["settings"]["route_rules"]["rules"][0]["activities"] == [
        "Intake", "Specialist review"]
    assert "filter_spec.attr_expr" in got["warnings"][1]


def test_a_bundle_opens_under_the_same_names(work, tmp_path):
    names = _names(tmp_path)

    async def first(call, client):
        p = (await _open(call, client))["project"]
        about = await call("describe_log", project=p)
        return about, await call("save_project", project=p, include_log=True)
    (about, saved), _ = session(work, first, names=names)

    async def again(call, _client):
        p = (await call("open_project", path=saved["files"][0]))["project"]
        return await call("describe_log", project=p)
    for given in (names, None):
        other, said = session(work, again, names=given)
        _nobody(said)
        if given:
            assert {a["activity"]: a["events"] for a in other["activities"]
                    } == {a["activity"]: a["events"]
                          for a in about["activities"]}


def test_a_redrawn_model_brings_no_name(work, tmp_path):
    async def steps(call, client):
        p = (await _open(call, client))["project"]
        await call("update_settings", project=p,
                   changes={"noise_threshold": 0.0})
        r = (await call("discover_model", project=p))["result"]
        out = await call("export_files", result=r, files=["jucm"])
        file = next(f for f in out["files"] if f.endswith(".jucm"))
        text = (work / file).read_text("utf-8")
        # A label is written on two lines.
        text, n = re.subn(r"Specialist(&#xD;)?&#xA;review", "Dupont decides",
                          text)
        assert n
        (work / "by Dupont.jucm").write_text(text, "utf-8")
        await call("update_settings", project=p, changes={"route_rules": {
            "rules": [{"name": "keep", "status": "required",
                       "activities": ["Intake", "Specialist review"]}]}})
        return await call("check_redesign", source=r, path="by Dupont.jucm")
    got, said = session(work, steps, names=_names(tmp_path))
    _nobody(said)
    assert got["activities_added"] == ["New activity 1"]


def test_without_protection_the_file_gives_names_and_hides_none(work, tmp_path):
    names = _names(tmp_path)

    async def steps(call, _client):
        p = (await call("open_log", path="Dupont claims.csv",
                        columns=COLUMNS))["project"]
        about = await call("describe_log", project=p)
        return about, await call("save_project", project=p, include_log=True)
    (about, saved), _ = session(work, steps, names=names, protected=False)
    seen = {a["activity"] for a in about["activities"]}
    assert "Specialist review" in seen and "Close file" in seen
    assert REVIEW not in seen
    from pathlib import Path
    file = Path(saved["files"][0])
    assert REVIEW not in _all_of(file.read_bytes(), file.name)


# -- the names file ----------------------------------------------------------

def _read(text, encoding="utf-8"):
    return N.read_names(text.encode(encoding))


@pytest.mark.parametrize("text, said", [
    ("", "empty"), ("a,b\n1,2\n", "one column called name"),
    ("name,new_name\nDupont,A\nDupont,B\n", "row 3"),
    ("name,new_name\nDupont,A\nZeno,A\n", "rows 2 and 3"),
    ("name,new_name,merge\nDupont,A,yes\nZeno,A,\n", "write yes"),
    ("name,new_name,merge\nDupont,Close,yes\nZeno,close,yes\n",
     "look the same"),
    ("name,new_name\nDupont,Cafe\u0301\nZeno,Caf\u00e9\n", "look the same"),
    ("name,new_name\nDupont,A B\nZeno,a  b\n", "look the same"),
    (f"name,new_name\nDupont,{'x' * 121}\n", "120"),
    ("name,new_name\nDupont,\"A\nB\"\n", "line break"),
    ("name,new_name\nDupont,A\u200bB\n", "invisible"),
    ("name,new_name\n,A\n", "no name"),
    ("what,name,new_name\nperson,Dupont,A\n", "activity or column"),
    ("what,name,new_name\ncolumn,Dupont,A\ncolumn,Zeno,a\n", "two columns"),
    ("what,name,new_name\ncolumn,Dupont,org:role\n", "cannot have")])
def test_a_wrong_file_is_refused_without_its_names(tmp_path, text, said):
    with pytest.raises(N.NamesError) as exc:
        _read(text)
    assert said in str(exc.value) and not SECRET.search(str(exc.value))
    file = tmp_path / "n.csv"
    file.write_text(text, "utf-8", newline="")
    with pytest.raises(PolicyError):
        Policy.create(tmp_path, names=file)


def test_files_as_excel_writes_them():
    for text, encoding in (("name;new_name\nÉtape;Step\n", "utf-8-sig"),
                           ("name;new_name\r\nÉtape;Step\r\n", "cp1252"),
                           ("name\tnew_name\nÉtape\tStep\n", "utf-16")):
        assert dict(_read(text, encoding).activities) == {"Étape": "Step"}


def _log(*activities):
    return pd.DataFrame({
        "case:concept:name": [str(i) for i in range(len(activities))],
        "concept:name": list(activities)})


def test_only_names_with_a_yes_of_their_own_are_merged():
    names = _read("name,new_name,merge\nA,Review,yes\nB,Review,yes\n")
    out, shown = N.approved_log(_log("A", "B", "Review"), names)
    assert list(out["concept:name"]) == ["Review", "Review", "Activity 1"]
    assert shown.merged == 1
    with pytest.raises(N.NamesError):
        N.approved_log(_log("A", "B", "Review"), names, strict=False)
    # The log that was saved after the merge opens as it is.
    saved = _log("Review", "Review", "Activity 1")
    for strict in (True, False):
        out, shown = N.approved_log(saved, names, strict=strict)
        assert list(out["concept:name"]) == list(saved["concept:name"])
    # Asked for by all three.
    names = _read("name,new_name,merge\nA,Review,yes\nB,Review,yes\n"
                  "Review,Review,yes\n")
    out, _ = N.approved_log(_log("A", "B", "Review"), names)
    assert set(out["concept:name"]) == {"Review"}


@pytest.mark.parametrize("what", ["activity", "column"])
@pytest.mark.parametrize("rows", [
    "{0},A,B\n{0},B,C\n", "{0},A,B\n{0},B,A\n", "{0},B,C\n{0},A,B\n",
    "{0},A,B\n{0},B,\n"])
def test_a_new_name_is_not_the_old_name_of_another(what, rows):
    with pytest.raises(N.NamesError, match="rows 2 and 3|rows 3 and 2"):
        _read("what,name,new_name\n" + rows.format(what))


def test_an_old_name_that_became_the_name_of_another_is_not_guessed():
    """B has no row, and A is now called B: a filter on B can mean either."""
    from pm4py_ucm.mcp.approved import approved_settings
    from pm4py_ucm.mcp.settings import start_config
    log = _log("A", "B").assign(**{"case:X": 1, "case:Y": 2})
    _out, shown = N.approved_log(log, _read(
        "what,name,new_name\nactivity,A,B\ncolumn,X,Y\n"))
    for change in ({"filter_spec": [["require_activities", ["B"]]]},
                   {"split_attribute": "case:Y"}):
        got, lost = approved_settings(
            {**start_config(), **change}, shown, translate=True)
        assert lost and not got[next(iter(change))]
        # What the assistant types is a name it was told.
        _got, lost = approved_settings(
            {**start_config(), **change}, shown, translate=False)
        assert not lost


@pytest.mark.parametrize("condition, cases", [
    # A is now B, and the original B is Activity 1. Site has the values A and
    # B, which are no activities and keep their names.
    ('count("A") > 0', [1, 0]), ('count("B") > 0', None),
    ('contains("C")', [0, 1]), ('time_between("A", "B") > 0', None),
    ('starts_with("A", "C")', [1, 0]), ('starts_with("A", "B")', None),
    ('timestamp("B") > 0', None), ('not ends_with("B")', None),
    ('attr("Site") == "B"', [0, 1]), ('"B" == attr("Site")', [0, 1]),
    ('contains("A") and attr("Site") != "B"', [1, 0]),
    # A value that nobody approved: not what an activity of that name became.
    ('attr("Site") == "A"', None),
    ('has_value("Size")', [1, 1]), ('attr("Size") > 1', [0, 1]),
    ('has_value("Unit")', None), ('attr("Unit") > 1', None)])
def test_a_stored_condition_keeps_its_cases_or_is_left_out(condition, cases):
    """The cases of the project, or a warning: never other ones."""
    from pm4py_ucm.algo.dashboards import predicate_case_ids
    from pm4py_ucm.mcp.approved import approved_settings
    from pm4py_ucm.mcp.settings import start_config
    raw = pd.DataFrame({
        "case:concept:name": ["0", "0", "1", "1"],
        "concept:name": ["A", "D", "B", "C"],
        "time:timestamp": pd.date_range("2024-01-01", periods=4, tz="UTC"),
        "case:Site": ["A", "A", "B", "B"], "case:Size": [1, 1, 2, 2],
        "case:Unit": [3, 3, 1, 1]})
    log, shown = N.approved_log(raw, _read(
        "what,name,new_name\nactivity,A,B\ncolumn,Site,Site\n"
        "column,Size,Unit\n"))
    got, lost = approved_settings(
        {**start_config(), "filter_spec": [["attr_expr", condition]]}, shown,
        translate=True)
    if cases is None:
        assert not got["filter_spec"] and lost == ["filter_spec.attr_expr"]
        return
    assert not lost
    ids = [str(i) for i, kept in enumerate(cases) if kept]
    assert sorted(predicate_case_ids(raw, condition)) == ids
    assert sorted(predicate_case_ids(
        log, got["filter_spec"][0][1])) == ids


def test_a_log_saved_under_its_names_opens_as_it_is():
    """Each small file, on each small log: once more changes nothing."""
    words = ("Activity 1", "Activity 2", "Column 1", "Column 2", "Review")
    logs = [_log(*acts).assign(**dict.fromkeys(cols, 1))
            for acts, cols in ((("Activity 1", "Other", "Other"),
                                ("case:Column 1", "Other")),
                               (("Other", "Else"), ("Other", "Else")),
                               (("Activity 2", "Review", "Other"),
                                ("Column 2", "Review", "Other")))]
    tried = 0
    for rows in itertools.chain(
            itertools.product(words, words),
            itertools.product(words, words, ("Other",), words)):
        table = "".join(f"{what},{a},{b}\n" for a, b in zip(
            rows[::2], rows[1::2]) for what in ("activity", "column"))
        try:
            names = _read("what,name,new_name\n" + table)
        except N.NamesError:
            continue
        for log in logs:
            first, _ = N.approved_log(log, names)
            again, shown = N.approved_log(first, names)
            tried += 1
            assert list(again["concept:name"]) == list(
                first["concept:name"]), table
            assert list(again.columns) == list(first.columns), table
    assert tried > 100


@pytest.mark.parametrize("step", [False, True])
def test_only_a_privacy_step_changes_the_values(step):
    """A log saved for its names alone keeps everything else."""
    from types import SimpleNamespace

    from pm4py_ucm.mcp import exports as E
    from pm4py_ucm.mcp.settings import start_config
    from pm4py_ucm.project.io import load
    from pm4py_ucm.project.schema import LogRef, ProjectDoc
    raw = _log("A", "A").assign(**{
        "lifecycle:transition": ["triaged", "complete"],
        "org:resource": "Dupont", "case:Site": "North",
        "time:timestamp": pd.Timestamp("2024-01-01", tz="UTC")})
    log, shown = N.approved_log(raw, _read("name,new_name\nA,Review\n"),
                                strict=False)
    config = start_config()
    if step:
        config["filter_spec"] = [["pseudonymise", [
            ["cases", True], ["resources", True]]]]
    doc = ProjectDoc(LogRef("upload", "log.csv", "csv", ""), config)
    _doc, (_name, data) = load(E.bundle(SimpleNamespace(
        log=log, doc=doc, shown=shown), doc, protected=False))
    out = pd.read_csv(io.BytesIO(data), dtype=str)
    assert set(out["concept:name"]) == {"Review"}
    if step:
        assert not {"triaged", "Dupont"} & set(out.to_numpy().ravel())
    else:
        same = [c for c in log if c != "time:timestamp"]
        assert out[same].equals(log[same].astype(str))


def test_numbers_are_stable_and_nothing_is_merged_unasked():
    names = _read("name,new_name,merge\nA,Done,yes\nB,Done,yes\nC,Activity 1,"
                  "\nD,\nZ,Zed,\n")
    log = _log("X", "Y", "Y", "A", "B", "C", "D", "Done")
    out, shown = N.approved_log(log, names)
    # Activity 1 is taken; Y is the most frequent of the others.
    assert list(out["concept:name"]) == [
        "Activity 3", "Activity 2", "Activity 2", "Done", "Done",
        "Activity 1", "Activity 4", "Activity 5"]
    assert (shown.activities_replaced, shown.not_in_log, names.undecided
            ) == (4, 1, 1)
    # Asked once, a second opening gives the same.
    again, _ = N.approved_log(out, names)
    assert list(again["concept:name"]) == list(out["concept:name"])


def test_an_approved_name_is_not_given_to_another_activity():
    names = _read("name,new_name\nReview by X,Review\n")
    out, _ = N.approved_log(_log("Review by X", "Review", "review"), names)
    assert out["concept:name"].nunique() == 3
    assert out["concept:name"][0] == "Review"
    with pytest.raises(N.NamesError):
        N.approved_log(_log("Review by X", "Review"), names, strict=False)
    # Two that differ by capitals alone stay what they are.
    out, _ = N.approved_log(_log("Pay", "pay"), names, strict=False)
    assert list(out["concept:name"]) == ["Pay", "pay"]


def test_missing_and_numeric_activities():
    out, _ = N.approved_log(_log("5", None, 5, 7), _read(
        "name,new_name\n5,Five\n"))
    assert list(out["concept:name"].fillna("-")) == [
        "Five", "-", "Five", "Activity 1"]


def test_the_command_lists_the_names_to_look_at(work, tmp_path, capsys):
    file = tmp_path / "todo.csv"
    log = pd.read_csv(work / "Dupont claims.csv").rename(columns={
        "Dossier Dupont": "case", "Action de Zénon": "activity",
        "Fin Dupont": "timestamp", "Qui": "resource"})
    log["resource"] = "Zénon Dupont"
    log.to_csv(work / "log.csv", index=False)
    args = ["--workdir", str(work), "--list-names", "log.csv", str(file)]
    assert cli.main(args) == 0
    rows = pd.read_csv(file, keep_default_na=False, encoding="utf-8-sig")
    assert "performer" in rows["look_at"][0]
    assert not rows["new_name"].any()
    assert REVIEW in set(rows["name"]) and "Site" in set(rows["name"])
    # As it is, it approves nothing; and it is not written over.
    names = N.read_names(file.read_bytes())
    assert not names.activities and names.undecided == len(rows)
    assert cli.main(args) == 2
    assert not SECRET.search(capsys.readouterr().err)
