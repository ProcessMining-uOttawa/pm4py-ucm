# ruff: noqa: F811 - fixtures of the other file
"""The first release of the MCP server (#164, ``docs/mcp_server.md`` §15,
stage 2): projects, settings, tables, hot spots, groups of cases, exported
programs, slow work and the privacy options, through the SDK's client."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("pm4py")

from tests.test_mcp_server import (  # noqa: E402,F401
    ROOT,
    _compared,
    needs_dot,
    needs_sdk,
    session,
    stock_miner,
    workdir,
    write_log,
    xes,
)

pytestmark = needs_sdk
H = 3600


# ---- A process with a known problem ---------------------------------------

def _claims(n=60):
    """Every case waits two days for *Pay*, whoever does it and whatever its
    kind; *Check* is done twice by every third case and is what costs."""
    rows = []
    for i in range(n):
        t = pd.Timestamp("2026-03-02 08:00", tz="UTC") + pd.Timedelta(
            hours=7 * i)
        steps = ["File", "Check"] + (["Check"] if i % 3 == 0 else []) + ["Pay"]
        for act in steps:
            t += pd.Timedelta(hours=48 + (i * 7) % 5 if act == "Pay" else 1)
            begin, t = t, t + pd.Timedelta(minutes=30)
            rows.append({
                "case:concept:name": f"SECRETCASE-{i:03}",
                "concept:name": act, "start_timestamp": begin,
                "time:timestamp": t,
                "org:resource": f"SECRETNAME-{(i * 7) % 4}",
                "org:role": "Payer" if act == "Pay" else "Clerk",
                "case:Kind": "Car" if i % 2 else "Home",
                "case:Handler": f"Team {i % 2}",
                "Cost": 90.0 if act == "Check" else 10.0})
    return rows


@pytest.fixture(scope="module")
def claims_csv() -> bytes:
    return pd.DataFrame(_claims()).rename(columns={
        "case:concept:name": "Case", "concept:name": "Activity",
        "time:timestamp": "End", "start_timestamp": "Start",
        "org:resource": "Resource", "org:role": "Role", "case:Kind": "Kind",
        "case:Handler": "Handler"}).to_csv(index=False).encode()


@pytest.fixture
def claims(tmp_path, claims_csv) -> Path:
    (tmp_path / "claims.csv").write_bytes(claims_csv)
    return tmp_path


def ok(got):
    assert not got[0], got[2]
    return got[1]


def _measures(answer):
    return {m["measure"]: m for m in answer["measures"]}


def test_the_largest_wait_is_named_and_no_cause_invented(claims):
    async def steps(call, _client):
        log = ok(await call("open_log", path="claims.csv"))
        scn = ok(await call("synthesize_scenarios", project=log["project"]))
        plain = ok(await call("find_hotspots", source=log["project"]))
        found = ok(await call("find_hotspots", source=scn["result"], top=1))
        one = ok(await call("find_hotspots", source=scn["result"],
                            scenario="v1"))
        why = ok(await call(
            "explain_waiting", source=scn["result"], from_activity="Check",
            to_activity="Pay"))
        return log, scn, plain, found, one, why
    log, scn, plain, found, one, why = session(claims, steps)
    assert log["columns_used"]["start"] == "Start"
    first = {k: m["places"][0] for k, m in _measures(found).items()
             if m["places"]}
    assert first["waiting_time"]["place"] == "Check -> Pay"
    assert 48 * H <= first["waiting_time"]["median"] <= 52 * H
    assert first["waiting_time"]["share_of_total"] > .9
    assert len(first["waiting_time"]["element_ids"]) >= 2
    assert first["cost"]["place"] == "Check"
    assert first["cost"]["total"] == 80 * 90
    assert first["repetitions"] | {"element_ids": []} | {
        "place": "Check", "total": 20.0} == first["repetitions"] | {
        "element_ids": []}
    assert first["handover_delay"]["place"] == "Clerk -> Payer"
    assert not any(m["missing"] for m in found["measures"])
    # The same figures without a model, but for the elements.
    assert [p["total"] for p in _measures(plain)["waiting_time"]["places"]][
        0] == first["waiting_time"]["total"]
    assert one["cases"] == scn["scenarios"][0]["cases"]
    # Nothing in this log explains the wait, and the answer says so.
    assert {r["reason"]: r["verdict"] for r in why["reasons"]
            if r["verdict"] == "supported"} == {}
    assert "none of the usual reasons" in why["to_ask"][0]
    assert not why["includes_the_next_steps_work"]
    assert "SECRETCASE" not in json.dumps([log, scn, plain, found, one, why])


def test_a_measure_the_log_lacks_is_named_with_what_it_needs(workdir):
    async def steps(call, _client):
        log = ok(await call("open_log", path="routes.xes"))
        return ok(await call("find_hotspots", source=log["project"]))
    got = _measures(session(workdir, steps))
    assert "start" in got["service_time"]["missing"]
    assert "cost column" in got["cost"]["missing"]
    assert got["cost"]["total"] is None and not got["cost"]["places"]
    assert not got["waiting_time"]["missing"]


def test_two_groups_are_compared_within_each_kind(claims):
    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        loop = ok(await call(
            "compare_cohorts", source=p, within="Kind",
            a={"performs": "Check", "at_least_times": 2}))
        errors = [await call("compare_cohorts", source=p, a=a, b=b)
                  for a, b in (
            ({"performs": "File"}, {"performs": "Pay"}),
            ({"performs": "Fly"}, None),
            ({"performs": "Pay", "attribute": "Kind"}, None),
            ({"attribute": "Kind", "value": "Boat"}, None),
            ({"scenario": "v1"}, None),
            ({"performs": "File"}, None))]
        errors.append(await call("compare_cohorts", source=p, within="Nope",
                                 a={"performs": "Check",
                                    "at_least_times": 2}))
        return loop, errors
    loop, errors = session(claims, steps)
    assert (loop["overall"]["a"]["cases"], loop["overall"]["b"]["cases"]) == (
        20, 40)
    # One more Check of 90, in an hour and a half.
    assert loop["overall"]["b_minus_a_cost_per_case"] == -90
    assert {v["value"] for v in loop["values"]} == {"Car", "Home"}
    assert all(v["enough_cases"] for v in loop["values"])
    for (error, _s, text), wanted in zip(errors, (
            "share 60 cases", "No activity 'Fly'", "exactly one", "Car",
            "synthesize_scenarios", "no case", "describe_log")):
        assert error and wanted in text, text


def test_a_group_is_chosen_by_an_exact_value_or_by_a_range_shown(claims):
    df = pd.read_csv(claims / "claims.csv")
    df["Age"] = df["Case"].str[-3:].astype(int) % 12 + 30
    df.to_csv(claims / "ages.csv", index=False)

    async def steps(call, _client):
        p = ok(await call("open_log", path="ages.csv"))["project"]
        loop = ok(await call("compare_cohorts", source=p, within="Age",
                             a={"performs": "Check", "at_least_times": 2}))
        shown = loop["values"][0]
        whole = shown["a"]["cases"] + shown["b"]["cases"]
        return shown["value"], whole, [ok(await call(
            "compare_cohorts", source=p, a={"attribute": "Age", "value": a},
            b={"attribute": "Age", "value": b}))
            for a, b in (("30", "31"), (shown["value"], "41"))
            if a != b]
    label, whole, (exact, ranged) = session(claims, steps)
    assert exact["overall"]["a"]["cases"] == 5 and "(" in label
    assert ranged["overall"]["a"]["cases"] == whole > 5
    assert exact["overall"]["a"]["priced_cases"] == 5


# ---- Tables ----------------------------------------------------------------

def test_an_unclear_table_is_asked_about_and_not_guessed(tmp_path):
    rows = [("T1", "Open", "03/04/2026 08:00"), ("T1", "Close",
                                                 "05/04/2026 08:00")]
    pd.DataFrame(rows, columns=["Ticket", "Step", "When"]).to_csv(
        tmp_path / "odd.csv", index=False)
    pd.DataFrame(rows, columns=["case", "activity", "timestamp"]).to_csv(
        tmp_path / "dates.csv", index=False)
    named = {"case": "Ticket", "activity": "Step", "timestamp": "When"}

    async def steps(call, _client):
        p = ok(await call("open_log", path="odd.csv",
                          columns={**named, "day_first": True}))
        d = ok(await call("describe_log", project=p["project"]))
        us = ok(await call("open_log", path="odd.csv", columns=named))
        return ([await call("open_log", path="odd.csv"),
                 await call("open_log", path="dates.csv"),
                 await call("open_log", path="odd.csv",
                            columns={**named, "case": "Nope"})], p, d, us)
    (unclear, dates, absent), p, d, us = session(tmp_path, steps)
    assert unclear[0] and "Ticket, Step, When" in unclear[2]
    assert dates[0] and "day first" in dates[2]
    assert absent[0] and "'Nope'" in absent[2]
    assert p["columns_used"] == {**named, "day_first": "yes"}
    assert d["first_event_utc"] == "2026-04-03 08:00:00"
    # The same file read otherwise is another project.
    assert us["project"] != p["project"]


@pytest.mark.parametrize("suffix", ["xlsx", "parquet", "csv.gz", "zip"])
def test_every_kind_of_table_gives_the_same_log(claims, claims_csv, suffix):
    import gzip
    import io
    import zipfile
    df = pd.read_csv(io.BytesIO(claims_csv))
    target = claims / f"other.{suffix}"
    if suffix == "xlsx":
        pytest.importorskip("openpyxl")
        df.to_excel(target, index=False)
    elif suffix == "parquet":
        pytest.importorskip("pyarrow")
        df.to_parquet(target)
    elif suffix == "csv.gz":
        target.write_bytes(gzip.compress(claims_csv))
    else:
        with zipfile.ZipFile(target, "w") as zf:
            zf.writestr("inside.csv", claims_csv)

    async def steps(call, _client):
        out = []
        for name in ("claims.csv", target.name):
            log = ok(await call("open_log", path=name))
            again = ok(await call("open_log", path=name))
            assert again["project"] == log["project"]
            out.append(ok(await call("describe_log", project=log["project"])))
        return out
    a, b = session(claims, steps)
    assert {k: v for k, v in a.items() if k not in (
        "project", "quality_notes")} == {k: v for k, v in b.items() if k not in
                                         ("project", "quality_notes")}


def test_what_an_unreadable_table_says_quotes_no_value(tmp_path):
    pd.DataFrame({"case": ["SECRET-1", "SECRET-2"], "activity": ["a", "b"],
                  "timestamp": ["SECRET x", "SECRET y"]}).to_csv(
        tmp_path / "bad.csv", index=False)

    async def steps(call, _client):
        return await call("open_log", path="bad.csv")
    error, _s, text = session(tmp_path, steps)
    assert error and "timestamp" in text and "SECRET" not in text


# ---- Settings --------------------------------------------------------------

def test_settings_change_together_or_not_at_all(claims):
    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        start = ok(await call("get_settings", project=p))

        async def change(**k):
            return await call("update_settings", project=p, **k)
        bad = [await change(changes=c) for c in (
            {"noise_threshold": 0.1, "filter_spec": {
                "exclude_activities": ["Chekc"]}},
            {"clock": "working"}, {"noise": 1}, {"noise_threshold": 4},
            {"filter_spec": {"require_activities": ["Pay"],
                             "forbid_activities": ["Pay"]}},
            {"filter_spec": {"attr_expr": "attr("}},
            {"business_calendar": {"week": "Someday 9-5"}},
            {"split_attribute": "Nope"})]
        same = ok(await call("get_settings", project=p))
        good = ok(await change(changes={
            "filter_spec": {"attr_expr": 'attr("Kind") == "Car"'},
            "cost_model": {"rows": [{"kind": "role", "name": "Clerk",
                                     "rate_per_hour": 10}]},
            "currency": "$"}, expected_revision=1))
        late = await change(changes={"noise_threshold": 0},
                            expected_revision=1)
        hot = ok(await call("find_hotspots", source=p))
        back = ok(await change(reset=["filter_spec", "cost_model"]))
        return start, bad, same, good, late, hot, back
    start, bad, same, good, late, hot, back = session(claims, steps)
    assert start["settings"]["cost_columns"] == ["Cost"]
    for (error, _s, text), wanted in zip(bad, (
            "Chekc", "business_calendar", "noise", "less than", "no case",
            "attr_expr", "Someday", "Kind")):
        assert error and wanted in text, (wanted, text)
    assert same == start
    assert (good["revision"], good["cases_analysed"]) == (2, 30)
    assert late[0] and "revision 2" in late[2]
    cost = _measures(hot)["cost"]
    # Clerk: 30 File and 40 Check of half an hour, at 10 an hour.
    assert (cost["unit"], cost["total"]) == ("$", 350)
    assert back["cases_analysed"] == 60 and back["revision"] == 3
    assert back["settings"]["cost_model"] is None


def test_a_working_clock_is_named_and_counted(claims):
    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        ok(await call("update_settings", project=p, changes={
            "business_calendar": {"week": "Mon-Sun 08:00-20:00"},
            "clock": "working"}))
        scn = ok(await call("synthesize_scenarios", project=p))
        cmp = ok(await call("compare_scenarios", result=scn["result"],
                            scenario_a="v1", scenario_b="v2"))
        return scn, cmp, ok(await call("find_hotspots", source=p))
    scn, cmp, hot = session(claims, steps)
    assert scn["clock"] == cmp["clock"] == hot["clock"] == "working"
    wait = _measures(hot)["waiting_time"]["places"][0]
    assert 20 * H < wait["median"] < 30 * H, "half of the 48 hours"


# ---- From an assistant to the web app and to Python ------------------------

def _run(folder: Path, log: Path):
    proc = subprocess.run(
        [sys.executable, "pipeline.py", str(log)], cwd=folder, text=True,
        capture_output=True, encoding="utf-8", timeout=300, env={
            **os.environ, "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8"})
    return proc


def test_a_comparison_reruns_as_a_script_with_the_same_figures(claims):
    """The second scenario against the first, on a filtered log."""
    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        ok(await call("update_settings", project=p, changes={
            "filter_spec": {"attr_expr": 'attr("Kind") == "Car"'}}))
        scn = ok(await call("synthesize_scenarios", project=p))
        cmp = ok(await call("compare_scenarios", result=scn["result"],
                            scenario_a="v2", scenario_b="v1"))
        ok(await call("update_settings", project=p, reset=["filter_spec"]))
        out = ok(await call("export_files", result=cmp["result"],
                            files=["python", "notebook"]))
        saved = ok(await call("save_project", result=cmp["result"],
                              include_log=True))
        return cmp, out, saved
    cmp, out, saved = session(claims, steps)
    folder = Path(out["folder"])
    source = (folder / "pipeline.py").read_text("utf-8")
    assert "SECRETCASE" not in source and "describe_case_ids=False" in source
    json.loads((folder / "pipeline.ipynb").read_text("utf-8"))
    proc = _run(folder, claims / "claims.csv")
    assert proc.returncode == 0, proc.stderr[-2000:]
    got = json.loads((folder / "pm4py_ucm_output" / "comparison.json"
                      ).read_text("utf-8"))
    assert (got["a"], got["b"]) == (cmp["a"]["name"], cmp["b"]["name"])
    assert got["cases"] == {k: cmp["cases"][k] for k in got["cases"]}
    for side in "ab":
        assert got[f"cases_{side}"] == cmp[side]["cases"]
        assert got[f"median_seconds_{side}"] == pytest.approx(
            cmp[side]["duration"]["median_seconds"], abs=.001)
        assert got[f"steps_only_in_{side}"] == [
            s["activity"] for s in cmp[f"steps_only_in_{side}"]]
    jucm = (folder / "pm4py_ucm_output" / "scenarios.jucm").read_text("utf-8")
    assert "SECRETCASE" not in jucm

    # A pair that is not there stops the program.
    (folder / "pipeline.py").write_text(source.replace(
        cmp["a"]["name"], "v7_Gone"), encoding="utf-8")
    proc = _run(folder, claims / "claims.csv")
    assert proc.returncode != 0 and "v7_Gone" in proc.stderr

    # The bundle opens here again, on the same pair and settings.
    from pm4py_ucm.project.io import load
    doc, (name, data) = load(Path(saved["files"][0]).read_bytes())
    assert (doc.config["simulation_mode"], doc.config["simulation_a"],
            doc.config["simulation_b"]) == (
        "compare", cmp["a"]["name"], cmp["b"]["name"])
    assert name == "claims.csv" and data == (claims / name).read_bytes()

    async def again(call, _client):
        p = ok(await call("open_project", path=str(saved["files"][0])))
        scn = ok(await call("synthesize_scenarios", project=p["project"]))
        return p, ok(await call("compare_scenarios", result=scn["result"],
                                scenario_a="v2", scenario_b="v1"))
    p, reopened = session(claims, again)
    assert p["cases_analysed"] == 30
    assert reopened | {"result": "", "scenarios_result": ""} == cmp | {
        "result": "", "scenarios_result": ""}


def test_a_project_keeps_what_the_server_does_not_use(claims, claims_csv):
    from pm4py_ucm.project.io import load, save_settings
    from pm4py_ucm.project.schema import LogRef, ProjectDoc
    doc = ProjectDoc(
        LogRef("upload", "claims.csv", "csv", "", [
            "Case", "Activity", "End", "Role", "Resource", False, "Start"]),
        {"noise_threshold": 0.3, "family_attrs": ["Kind"],
         "from_the_future": 7}, dashboards={"registry": {"dashboards": [
             {"id": "d", "name": "Mine"}]}}, extra={"other": 1})
    (claims / "p.ucmproj.json").write_bytes(save_settings(doc))
    (claims / "broken.json").write_text("{}")
    bad = ProjectDoc(doc.log, {"noise_threshold": "high"})
    (claims / "bad.ucmproj.json").write_bytes(save_settings(bad))

    async def steps(call, _client):
        p = ok(await call("open_project", path="p.ucmproj.json",
                          log_path="claims.csv"))
        ok(await call("update_settings", project=p["project"],
                      changes={"noise_threshold": 0.1}))
        s = ok(await call("save_project", project=p["project"]))
        errors = [await call("open_project", **k) for k in (
            {"path": "p.ucmproj.json"}, {"path": "broken.json"},
            {"path": "bad.ucmproj.json", "log_path": "claims.csv"})]
        # The saved one names the log it was made on.
        (claims / "other.csv").write_bytes(claims_csv + b"\n")
        other = dict(path=s["files"][0], log_path="other.csv")
        errors.append(await call("open_project", **other))
        return p, s, errors, ok(await call(
            "open_project", **other, accept_other_log=True))
    p, s, errors, forced = session(claims, steps)
    assert p["settings"]["noise_threshold"] == 0.3
    assert {k["setting"] for k in p["kept_not_used"]} == {
        "family_attrs", "from_the_future"}
    assert p["dashboards_kept"] == 1
    saved, inside = load(Path(s["files"][0]).read_bytes())
    assert inside is None and not s["contains_log"]
    assert (saved.config["noise_threshold"], saved.config["family_attrs"],
            saved.config["from_the_future"]) == (0.1, ["Kind"], 7)
    assert saved.dashboards == doc.dashboards and saved.extra["other"] == 1
    assert saved.config["cost_columns"] == ["Cost"], "nothing left to detect"
    for (error, _s, text), wanted in zip(errors, (
            "log_path", "Not a PM4Py-UCM project", "noise_threshold",
            "accept_other_log")):
        assert error and wanted in text, text
    assert forced["cases_in_log"] == 60


@needs_dot
def test_every_kind_of_file_is_written(claims):
    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        m = ok(await call("discover_model", project=p))
        s = ok(await call("synthesize_scenarios", project=p))
        kinds = ["svg", "png", "jucm", "bpmn", "python", "notebook"]
        return m, [ok(await call("export_files", result=r["result"],
                                 files=kinds)) for r in (m, s)], [
            await call("list_scenarios", result=m["result"]),
            await call("compare_scenarios", result=m["result"],
                       scenario_a="v1", scenario_b="v2")]
    m, (model, scenarios), errors = session(claims, steps)
    assert (m["activities_in_model"], m["cases"]) == (3, 60)
    assert m["cases_fitting"] == 60 and not m["activities_left_out"]
    assert all(e and "no scenarios" in t for e, _s, t in errors)
    names = [Path(f).name for f in model["files"]]
    assert names == ["model.svg", "model.png", "model.jucm", "model.bpmn",
                     "pipeline.py", "pipeline.ipynb", "manifest.json"]
    folder = Path(model["folder"])
    assert (folder / "model.png").read_bytes().startswith(b"\x89PNG")
    assert "definitions" in (folder / "model.bpmn").read_text("utf-8")[:900]
    svg = (folder / "model.svg").read_text("utf-8")
    assert "Check" in svg and "SECRETCASE" not in svg
    manifest = json.loads((folder / "manifest.json").read_text("utf-8"))
    assert "scenarios" not in manifest and "python" in manifest
    assert (Path(scenarios["folder"]) / "scenarios.jucm").exists()


def test_the_model_says_what_scenarios_leave_unseen(claims):
    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        s = ok(await call("synthesize_scenarios", project=p))
        return (ok(await call("scenario_coverage", result=s["result"])),
                ok(await call("scenario_coverage", result=s["result"],
                              scenarios=["v1"])))
    every, one = session(claims, steps)
    assert (every["cases"], every["share_of_eligible_cases"]) == (60, 1)
    assert one["cases"] == 40
    assert one["share_of_model_elements"] < every["share_of_model_elements"]
    assert not every["activities_not_reached"]


# ---- Slow work --------------------------------------------------------------

def _held(monkeypatch):
    """Mining that waits until it is let go, and says when it began."""
    from pm4py_ucm.mcp import analysis, jobs
    begun, go = threading.Event(), threading.Event()
    real = analysis.synthesize

    def slow(*args):
        jobs.step("mining the model")
        begun.set()
        assert go.wait(30)
        jobs.step("replaying the cases")
        return real(*args)
    monkeypatch.setattr(analysis, "synthesize", slow)
    return begun, go


def _job(text):
    import re
    return re.search(r"j-[0-9a-f]{8}", text).group()


def test_slow_work_is_handed_back_and_collected(claims, monkeypatch):
    _begun, go = _held(monkeypatch)

    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        first = await call("synthesize_scenarios", project=p)
        second = await call("synthesize_scenarios", project=p)
        waiting = ok(await call("get_result", job=_job(first[2])))
        go.set()
        done = waiting
        for _ in range(60):
            if done["status"] != "running":
                break
            done = ok(await call("get_result", job=_job(first[2])))
        files = ok(await call("export_files",
                              result=done["answer"]["result"]))
        return first, second, waiting, done, files, await call(
            "get_result", job="j-nothing")
    first, second, waiting, done, files, none = session(
        claims, steps, wait_s=1.5)
    assert first[0] and "not a failure" in first[2]
    assert _job(first[2]) == _job(second[2]), "asked again, not done again"
    assert waiting["status"] == "running"
    assert waiting["progress"] == "mining the model"
    assert done["status"] == "done" and done["answer"]["scenario_count"] == 2
    assert files["current"] and none[0] and "Call the tool again" in none[2]


def test_a_cancelled_job_changes_nothing(claims, monkeypatch):
    from pm4py_ucm.mcp import exports
    begun, go = _held(monkeypatch)
    writing, write = threading.Event(), threading.Event()
    real = exports.manifest

    def slow(*args, **kwargs):
        writing.set()
        assert write.wait(30)
        return real(*args, **kwargs)

    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        job = _job((await call("synthesize_scenarios", project=p,
                               noise_threshold=0.9))[2])
        stopping = ok(await call("cancel_job", job=job))
        go.set()
        stopped = ok(await call("get_result", job=job))
        kept = ok(await call("get_settings", project=p))
        s = ok(await call("synthesize_scenarios", project=p))
        monkeypatch.setattr(exports, "manifest", slow)
        job = _job((await call("export_files", result=s["result"]))[2])
        ok(await call("cancel_job", job=job))
        write.set()
        gone = ok(await call("get_result", job=job))
        late = ok(await call("cancel_job", job=job))
        return stopping, stopped, kept, gone, late
    stopping, stopped, kept, gone, late = session(claims, steps, wait_s=3)
    assert begun.is_set() and "busy" in stopping["note"]
    assert stopped["status"] == gone["status"] == "cancelled"
    assert stopped["answer"] is None and "already" in late["note"]
    assert kept["revision"] == 1
    assert kept["settings"]["noise_threshold"] == 0.2
    assert [f.name for f in claims.iterdir()] == ["claims.csv"]


def test_progress_reaches_the_client(claims):
    async def steps(call, client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        seen = []

        async def heard(progress, total, message):
            seen.append((progress, message))
        from pm4py_ucm.mcp import analysis, jobs
        real = analysis.discover

        def slow(*args):
            import time
            jobs.step("mining the model")
            time.sleep(1.2)
            return real(*args)
        analysis.discover = slow
        try:
            await client.call_tool("discover_model", {"project": p},
                                   progress_callback=heard)
        finally:
            analysis.discover = real
        return seen
    seen = session(claims, steps)
    assert "mining the model" in [m for _p, m in seen]
    assert [p for p, _m in seen] == sorted({p for p, _m in seen})


# ---- What the user allows when starting the server --------------------------

async def _everything(call, client):
    """Every answer, error and text file of a session on the claims."""
    log = ok(await call("open_log", path="claims.csv"))
    p = log["project"]
    ok(await call("update_settings", project=p, changes={
        "resource_attribute": "org:resource"}))
    s = ok(await call("synthesize_scenarios", project=p))
    c = ok(await call("compare_scenarios", result=s["result"],
                      scenario_a="v1", scenario_b="v2"))
    answers = [log, s, c]
    for tool, args in (
            ("describe_log", dict(project=p)),
            ("get_settings", dict(project=p)),
            ("find_hotspots", dict(source=s["result"], top=20)),
            ("explain_waiting", dict(source=p, from_activity="Check",
                                     to_activity="Pay"))):
        answers.append(ok(await call(tool, **args)))
    texts = [(await call("compare_cohorts", source=p, a={
        "attribute": "org:resource", "value": "x"}))[2]]
    out = ok(await call("export_files", result=c["result"],
                        files=["jucm", "bpmn", "python", "notebook"]))
    bundle = ok(await call("save_project", project=p, include_log=True))
    return answers, texts, out, bundle


def _unzipped(path):
    import zipfile
    with zipfile.ZipFile(path) as zf:
        return "".join(zf.read(n).decode("utf-8", "replace")
                       for n in zf.namelist())


def test_performers_have_their_names_and_cases_no_id(claims):
    answers, texts, out, bundle = session(claims, _everything)
    said = json.dumps(answers) + "".join(texts)
    assert "SECRETCASE" not in said and "SECRETNAME" in said
    assert "Resource 1" not in said
    for f in out["files"]:
        assert "SECRETCASE" not in Path(f).read_text("utf-8")
    assert "performers in the files: as in the log" in out["note"]
    assert "whole log" in bundle["note"] and "names" in bundle["note"]
    assert "SECRETCASE" in _unzipped(bundle["files"][0]), "as asked"


def test_a_protected_server_answers_and_writes_pseudonyms_only(claims):
    names = claims.parent / f"{claims.name}-names.csv"
    log = pd.read_csv(claims / "claims.csv")
    names.write_text("name,new_name\n" + "".join(
        f"{a},{a}\n" for a in log["Activity"].unique()), "utf-8")
    answers, texts, out, bundle = session(claims, _everything, policy={
        "protected": True, "names": names})
    said = json.dumps(answers) + "".join(texts)
    written = "".join(
        (claims / f).read_text("utf-8") for f in out["files"])
    for text in (said, written, _unzipped(claims / bundle["files"][0])):
        assert "SECRET" not in text and "Clerk" not in text
        assert "Car" not in text.replace("Carry", ""), "an attribute's value"
    assert "pseudonyms" in bundle["note"]

    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        off = ok(await call("update_settings", project=p, changes={
            "filter_spec": {"pseudonymise": {
                "cases": False, "resources": False,
                "attributes": {"case:Column 1": "drop"},
                "time_shift": True}}}))
        reset = ok(await call("update_settings", project=p,
                              reset=["filter_spec"]))
        return off, reset, ok(await call("find_hotspots", source=p))
    off, reset, hot = session(claims, steps, policy={"protected": True})
    for got in (off, reset):
        step = got["settings"]["filter_spec"]["pseudonymise"]
        assert step["cases"] and step["resources"] and step["roles"]
    assert off["settings"]["filter_spec"]["pseudonymise"]["time_shift"]
    # The figures do not change.
    assert _measures(hot)["cost"]["places"][0]["total"] == 80 * 90


def test_the_options_reach_the_policy(monkeypatch, tmp_path):
    from pm4py_ucm.mcp import cli, server
    got = []

    class App:
        def run(self, _transport):
            pass
    monkeypatch.setattr(server, "build_server",
                        lambda policy, limits, separate: got.append(
                            policy) or App())
    assert cli.main(["--workdir", str(tmp_path)]) == 0
    # An option of before, which a configuration may still have.
    assert cli.main(["--workdir", str(tmp_path), "--protected",
                     "--show-performers"]) == 0
    other = tmp_path / "out"
    other.mkdir()
    assert cli.main(["--workdir", str(tmp_path), "--allow", "export",
                     "--write-to", str(other)]) == 0
    assert [(p.protected, p.allow, p.output) for p in got] == [
        (False, "analyse", tmp_path.resolve()),
        (True, "analyse", tmp_path.resolve()),
        (False, "export", other.resolve())]
    with pytest.raises(SystemExit):
        cli.main(["--workdir", str(tmp_path), "--allow", "everything"])


# ---- Nothing drifts unseen --------------------------------------------------

def test_every_setting_says_what_the_server_does_with_it():
    from pm4py_ucm.mcp import settings as S
    from pm4py_ucm.project.registry import REGISTRY, Exposed, NotExposed
    for s in REGISTRY:
        assert isinstance(s.mcp, (Exposed, NotExposed)), s.id
        if isinstance(s.mcp, Exposed):
            assert s.about and "  " not in s.about, s.id
            assert "- " not in s.about, f"{s.id}: a broken word"
    assert set(S.Changes.model_fields) == {s.id for s in S.exposed()}
    assert not S.checked_stored(S.start_config())
    assert not S.kept(S.start_config())


def test_every_filter_of_the_library_has_its_place():
    """A filter added to ``apply_log_filters`` is offered, or excused."""
    import inspect
    import re

    from pm4py_ucm.mcp import settings as S
    from pm4py_ucm.project import filters
    read = set(re.findall(r'spec\.get\("(\w+)"\)',
                          inspect.getsource(filters.apply_log_filters)))
    assert read
    # The price of events, which the settings of costs give.
    assert read - {"cost_model"} <= set(S.Filters.model_fields) | set(
        S.CARRIED)


SNAPSHOT = ROOT / "tests" / "data" / "mcp_tools.json"


def test_the_tools_are_those_recorded(workdir):
    """A changed name, argument or answer is a decision: record it with
    ``PM4PY_UCM_RECORD_MCP=1`` and say it in the changelog."""
    from pm4py_ucm.mcp.policy import Policy
    from pm4py_ucm.mcp.server import build_server
    # The answers as the server makes them: the list leaves their forms out.
    app = build_server(Policy.create(workdir, allow="export-log"))
    answers = {t.name: t.output_schema for t in app._tool_manager.list_tools()}

    async def steps(_call, client):
        return (await client.list_tools()).tools
    tools = {t.name: {
        "arguments": sorted((t.input_schema or {}).get("properties", {})),
        "required": sorted((t.input_schema or {}).get("required", [])),
        "answer": sorted((answers[t.name] or {}).get("properties", {})),
    } for t in session(workdir, steps)}
    text = json.dumps(tools, indent=1, sort_keys=True) + "\n"
    if os.environ.get("PM4PY_UCM_RECORD_MCP") == "1":
        SNAPSHOT.write_text(text, encoding="utf-8", newline="\n")
    assert json.loads(SNAPSHOT.read_text("utf-8")) == tools


def test_the_documents_and_prompts_are_there(workdir):
    async def steps(_call, client):
        docs = {}
        for r in (await client.list_resources()).resources:
            got = await client.read_resource(str(r.uri))
            docs[str(r.uri)] = got.contents[0].text
        prompts = (await client.list_prompts()).prompts
        texts = [(await client.get_prompt(q.name, {"log": "claims.zip"}))
                 .messages[0].content.text for q in prompts]
        return docs, texts
    docs, texts = session(workdir, steps)
    assert set(docs) == {"pm4py-ucm://metrics", "pm4py-ucm://reading-a-map",
                         "pm4py-ucm://tools", "pm4py-ucm://settings", "ui://pm4py-ucm/picture.html"}
    assert "filter_spec" in json.loads(docs["pm4py-ucm://settings"])[
        "properties"]
    assert len(texts) == 3 and all("'claims.zip'" in t for t in texts)


def test_the_packaged_definitions_are_those_of_the_docs():
    """``cp docs/metrics.md pm4py_ucm/mcp/documents/``"""
    assert (ROOT / "pm4py_ucm/mcp/documents/metrics.md").read_text(
        "utf-8") == (ROOT / "docs/metrics.md").read_text("utf-8")


def _sites(folder, sites):
    """One case per item of ``sites``, alternately in two halves."""
    t = pd.Timestamp("2026-03-02", tz="UTC")
    pd.DataFrame([
        {"Case": i, "Activity": a, "End": t + pd.Timedelta(hours=i + h),
         "case:Site": s, "case:Half": "x" if i % 2 else "y"}
        for i, s in enumerate(sites) for a, h in (("A", 0), ("B", 2))
    ]).to_csv(folder / "log.csv", index=False)


def test_a_group_as_shown_can_be_given_back(tmp_path):
    """The log has a site called Other, and rare sites grouped under a name:
    each group shown selects its own cases again."""
    sites = [str(i) for i in range(8) for _ in range(20)]
    sites += ["Other"] * 5 + ["R"] * 8 + ["S"] * 9
    _sites(tmp_path, sites)

    async def steps(call, _client):
        p = ok(await call("open_log", path="log.csv"))["project"]
        halves = [{"attribute": "Half", "value": v} for v in "xy"]
        shown = ok(await call("compare_cohorts", source=p, a=halves[0],
                              b=halves[1], within="Site"))["values"]
        sizes = {g["value"]: g["a"]["cases"] + g["b"]["cases"] for g in shown}
        again = {}
        for v in sizes:
            other = {"attribute": "Site", "value": "1" if v == "0" else "0"}
            again[v] = ok(await call(
                "compare_cohorts", source=p, b=other,
                a={"attribute": "Site", "value": v}))["overall"]["a"]["cases"]
        return sizes, again
    sizes, again = session(tmp_path, steps)
    assert again == sizes and sizes["Other (rare values)"] == 22


HALVES = {"a": {"attribute": "Half", "value": "y"},
          "b": {"attribute": "Half", "value": "x"}}


def test_two_values_that_look_the_same_are_not_mixed_up(tmp_path):
    """A long site is shown shortened, which is the whole name of another:
    each group shown selects its own cases, and the name alone is refused."""
    short, long, plain = "x" * 119 + "…", "x" * 119 + "-long", "z" * 130
    _sites(tmp_path, [long] * 20 + [short] * 10 + [plain] * 12 + ["Q"] * 8)

    async def steps(call, _client):
        p = ok(await call("open_log", path="log.csv"))["project"]
        shown = ok(await call("compare_cohorts", source=p, within="Site",
                              **HALVES))["values"]
        rows = [a for a in ok(await call("describe_log", project=p))[
            "attributes"] if a["attribute"].endswith("Site")][0]["frequent_values"]

        async def pick(**kw):
            return await call("compare_cohorts", source=p,
                              a={"attribute": "Site", **kw},
                              b={"attribute": "Site", "value": "Q"})
        again = [ok(await pick(value_ref=g.get("value_ref", "")))["overall"]["a"][
            "cases"] for g in shown if g["value"] != "Q"]
        listed = [ok(await pick(value_ref=r.get("value_ref", "")))["overall"]["a"][
            "cases"] for r in rows if r.get("value_ref", "")]
        by_name = ok(await pick(value=plain[:119] + "…"))
        errors = [await pick(value=short), await pick(value_ref="g-0"),
                  await pick(), await pick(value="Q", value_ref="g-0"),
                  await call("compare_cohorts", source=p,
                             a={"performs": "A", "value": "Q"})]
        # A filter changes which cases a value has.
        ok(await call("update_settings", project=p, changes={
            "filter_spec": {
                "attr_expr": 'attr("Half") == "x"'}}))
        errors.append(await pick(value_ref=shown[0]["value_ref"]))
        return shown, rows, again, listed, by_name, errors
    shown, rows, again, listed, by_name, errors = session(tmp_path, steps)
    assert [g["value"] for g in shown].count(short) == 2
    assert again == [20, 12, 10] and listed == [20, 12]
    assert [r["value"] for r in rows if not r.get("value_ref", "")] == [short, "Q"]
    assert by_name["overall"]["a"]["cases"] == 12
    for (error, _s, text), wanted in zip(errors, (
            "2 values of Site", "Call compare_cohorts", "value or value_ref",
            "value or value_ref", "go with attribute", "other filters")):
        assert error and wanted in text, text
