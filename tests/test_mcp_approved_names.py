"""Names of activities, columns and files on a protected server (#382): what
nobody approved is in no answer, error, picture or file."""
from __future__ import annotations

import base64
import gzip
import io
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


def test_numbers_are_stable_and_nothing_is_merged_unasked():
    names = _read("name,new_name,merge\nA,Done,yes\nB,Done,yes\nC,Activity 1,"
                  "\nD,\nZ,Zed,\n")
    log = _log("X", "Y", "Y", "A", "B", "C", "D", "Done")
    out, shown = N.approved_log(log, names)
    # Activity 1 is taken; Y is the most frequent of the others.
    assert list(out["concept:name"]) == [
        "Activity 3", "Activity 2", "Activity 2", "Done", "Done",
        "Activity 1", "Activity 4", "Done"]
    assert (shown.activities_replaced, shown.not_in_log, names.undecided
            ) == (3, 1, 1)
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
