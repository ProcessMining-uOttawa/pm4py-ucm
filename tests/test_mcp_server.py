"""The MCP server (#164, ``docs/mcp_server.md``): its tools through the SDK's
client, in process and over standard input and output, its folders, and what
its answers and files must never contain."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("pm4py")

from pm4py_ucm.mcp import cli  # noqa: E402
from pm4py_ucm.mcp.policy import (  # noqa: E402
    Policy,
    PolicyError,
    write_folder,
)

ROOT = Path(__file__).resolve().parents[1]

needs_sdk = pytest.mark.skipif(
    cli.missing_requirement() is not None,
    reason="the MCP SDK is not installed (extra [mcp])")


@pytest.fixture(autouse=True)
def stock_miner(monkeypatch):
    """The answers do not depend on the miner this machine has chosen."""
    from pm4py_ucm.algo.discovery import miner
    monkeypatch.delenv(miner.MINER_ENV_VAR, raising=False)
    monkeypatch.setattr(miner, "_selected", None)


# ---- A log whose answers are known ----------------------------------------

def _rows():
    routes = [("SECRETCASE-1", ["Register", "Check", "Close"], 2),
              ("SECRETCASE-2", ["Register", "Check", "Close"], 4),
              ("SECRETCASE-3", ["Register", "Review", "Close"], 5),
              ("SECRETCASE-4", ["Register", "Review", "Close"], 7)]
    for n, (case, acts, hours) in enumerate(routes):
        start = pd.Timestamp("2026-03-02 08:00", tz="UTC") + pd.Timedelta(
            days=n)
        for i, act in enumerate(acts):
            yield {"case:concept:name": case, "concept:name": act,
                   "org:resource": "SECRETNAME Zoe", "org:role": "Adjuster",
                   "case:note": "SECRETNOTE",
                   "time:timestamp": start + pd.Timedelta(
                       hours=hours * i / 2)}


def write_log(rows, path) -> None:
    import pm4py
    log = pd.DataFrame(rows)
    # PM4Py's writer takes the numbers of a microsecond column (pandas 3's
    # default) for nanoseconds, and writes dates in 1970.
    log["time:timestamp"] = log["time:timestamp"].dt.as_unit("ns")
    pm4py.write_xes(log, str(path))


@pytest.fixture(scope="module")
def xes(tmp_path_factory) -> bytes:
    path = tmp_path_factory.mktemp("log") / "routes.xes"
    write_log(_rows(), path)
    return path.read_bytes()


@pytest.fixture
def workdir(tmp_path, xes) -> Path:
    folder = tmp_path / "work folder"          # a space, on purpose
    folder.mkdir()
    (folder / "routes.xes").write_bytes(xes)
    return folder


def session(workdir, steps, **kwargs):
    """Run ``steps(call)`` with a client connected to a server in process.
    ``call(tool, **arguments)`` returns ``(is_error, structured, text)``."""
    import anyio
    from mcp import Client

    from pm4py_ucm.mcp.server import build_server
    from pm4py_ucm.mcp.store import Store

    async def main():
        policy = Policy.create(workdir, kwargs.pop("read", ()), **{
            "allow": "export-log", **kwargs.pop("policy", {})})
        app = build_server(policy, wait_s=kwargs.pop("wait_s", 60),
                           store=Store(**kwargs))
        async with Client(app) as client:
            async def call(tool, **arguments):
                r = await client.call_tool(tool, arguments)
                return (bool(r.is_error), r.structured_content,
                        "".join(getattr(b, "text", "") for b in r.content))
            return await steps(call, client)
    return anyio.run(main)


async def _compared(call, **synthesis):
    _e, log, _t = await call("open_log", path="routes.xes")
    _e, scn, _t = await call("synthesize_scenarios", project=log["project"],
                             **synthesis)
    names = {s["duration"]["median_seconds"]: s["name"]
             for s in scn["scenarios"]}
    _e, cmp, _t = await call(
        "compare_scenarios", result=scn["result"], scenario_a=names[10_800],
        scenario_b=names[21_600])
    return log, scn, cmp


# ---- The tools -------------------------------------------------------------

@needs_sdk
def test_the_demonstration_gives_the_known_answers(workdir):
    async def steps(call, _client):
        log, scn, cmp = await _compared(call)
        _e, out, _t = await call("export_files", result=cmp["result"])
        return log, scn, cmp, out
    log, scn, cmp, out = session(workdir, steps)
    assert (log["events"], log["cases"], log["activities"]) == (12, 4, 4)
    assert scn["cases"] == {
        "eligible": 4, "assigned": 4, "unassigned": 0, "not_fitting": 0,
        "undetermined": 0, "in_scenarios_not_shown": 0}
    assert cmp["cases"] == scn["cases"]
    assert (cmp["noise_threshold"], cmp["max_loop_iterations"]) == (0.2, 2)
    assert cmp["traversal_complete"] and not cmp["steps_repeated_differently"]
    assert [s["share_of_eligible_cases"] for s in scn["scenarios"]] == [.5, .5]
    assert cmp["b_minus_a_median_seconds"] == 10_800
    assert [s["activity"] for s in cmp["steps_only_in_a"]] == ["Check"]
    assert [s["activity"] for s in cmp["steps_only_in_b"]] == ["Review"]
    assert cmp["shared_step_count"] == 2
    assert out["current"] is True

    # The export is the model of that comparison, with both scenarios.
    folder = Path(out["folder"])
    assert folder.parent == workdir.resolve()
    assert sorted(p.name for p in folder.iterdir()) == [
        "manifest.json", "scenarios.jucm"]
    import pm4py_ucm
    ucm = pm4py_ucm.read_ucm(str(folder / "scenarios.jucm"))
    names = {s.name for g in ucm.scenario_groups for s in g.scenarios}
    assert {cmp["a"]["name"], cmp["b"]["name"]} <= names
    manifest = json.loads((folder / "manifest.json").read_text("utf-8"))
    assert manifest["arguments"] == {"scenario_a": cmp["a"]["name"],
                                     "scenario_b": cmp["b"]["name"]}
    assert manifest["comparison"]["b_minus_a_median_seconds"] == 10_800
    assert manifest["settings"]["noise_threshold"] == 0.2
    assert manifest["versions"]["pm4py_ucm"] == pm4py_ucm.__version__
    assert {"python", "pm4py", "pandas", "mcp", "pm4py_ucm_code"} <= set(manifest["versions"])
    assert manifest["miner"] == {"asked": "stock", "used": "stock"}
    assert [(s["name"], s["cases"], s["median_seconds"])
            for s in manifest["scenarios"]] == [
        (s["name"], s["cases"], s["duration"]["median_seconds"])
        for s in scn["scenarios"]]


@needs_sdk
def test_a_result_does_not_change_when_the_settings_do(workdir):
    async def steps(call, _client):
        log, first, cmp = await _compared(call)
        _e, second, _t = await call(
            "synthesize_scenarios", project=log["project"],
            noise_threshold=0.0)
        _e, same, _t = await call(
            "synthesize_scenarios", project=log["project"],
            noise_threshold=0.0)
        _e, old, _t = await call("export_files", result=cmp["result"])
        _e, again, _t = await call("export_files", result=cmp["result"])
        return first, second, same, old, again
    first, second, same, old, again = session(workdir, steps)
    assert (first["revision"], second["revision"]) == (1, 2)
    assert same["revision"] == 2 and same["result"] != second["result"]
    assert old["current"] is False
    manifest = json.loads(Path(old["files"][1]).read_text("utf-8"))
    assert manifest["revision"] == 1
    assert manifest["settings"]["noise_threshold"] == 0.2
    # A second export goes beside the first, never over it.
    assert again["folder"] == old["folder"] + "-2"
    assert Path(old["files"][0]).read_bytes() == Path(
        again["files"][0]).read_bytes()


@needs_sdk
def test_nothing_answered_or_exported_names_a_case_or_a_person(workdir):
    async def steps(call, client):
        texts = [t.model_dump_json() for t in
                 (await client.list_tools()).tools]
        log, scn, cmp = await _compared(call)
        texts += [json.dumps(x) for x in (log, scn, cmp)]
        _e, out, text = await call("export_files", result=cmp["result"])
        texts.append(text)
        for tool, args in (
                ("compare_scenarios", dict(result=scn["result"],
                                           scenario_a="v9", scenario_b="v1")),
                ("synthesize_scenarios", dict(project="gone")),
                ("open_log", dict(path="missing.xes"))):
            error, _s, text = await call(tool, **args)
            assert error
            texts.append(text)
        return texts, out
    texts, out = session(workdir, steps)
    texts += [Path(f).read_text("utf-8") for f in out["files"]]
    assert all("SECRET" not in t for t in texts)
    assert "Adjuster" in texts[-2], "roles are kept, in the model"


@needs_sdk
def test_errors_reach_the_assistant_and_say_what_to_do(workdir):
    (workdir / "table.csv").write_text("a,b\n1,2\n")
    (workdir / "log.txt.bak").write_text("SECRETTEXT")
    (workdir / "broken.xes").write_text("<log>SECRETTEXT")

    async def steps(call, _client):
        _l, scn, cmp = await _compared(call)
        name = cmp["a"]["name"]
        out = []
        for tool, args in (
                ("synthesize_scenarios", dict(project="nope")),
                ("compare_scenarios", dict(result="nope", scenario_a="v1",
                                           scenario_b="v2")),
                ("compare_scenarios", dict(result=scn["result"],
                                           scenario_a="v7", scenario_b="v1")),
                ("compare_scenarios", dict(result=scn["result"],
                                           scenario_a=name,
                                           scenario_b=name.split("_")[0])),
                ("synthesize_scenarios", dict(project=scn["project"],
                                              noise_threshold=7)),
                ("open_log", dict(path="table.csv")),
                ("open_log", dict(path="log.txt.bak")),
                ("open_log", dict(path="broken.xes"))):
            error, _s, text = await call(tool, **args)
            assert error, (tool, args)
            out.append(text)
        return out
    texts = session(workdir, steps)
    for text, wanted in zip(texts, (
            "open_log", "Compute it again", "No scenario 'v7'",
            "two different", "less than or equal to 1", "`columns`",
            "Not a log",
            "could not be read")):
        assert wanted in text
    assert "SECRETTEXT" not in texts[-1]


@needs_sdk
def test_a_log_with_one_scenario_gives_no_pair(tmp_path):
    write_log([r for r in _rows() if r["concept:name"] not in
               ("Check", "Review")], tmp_path / "one.xes")

    async def steps(call, _client):
        _e, p, _t = await call("open_log", path="one.xes")
        _e, scn, _t = await call("synthesize_scenarios", project=p["project"])
        error, _s, text = await call("compare_scenarios", result=scn["result"],
                                     scenario_a="v1", scenario_b="v2")
        return scn, error, text
    scn, error, text = session(tmp_path, steps)
    assert scn["scenario_count"] == 1
    assert error and "It has 1" in text


@needs_sdk
def test_the_same_file_is_opened_once_and_old_handles_say_so(workdir, xes):
    (workdir / "copy.xes.gz").write_bytes(gzip.compress(xes + b"\n"))
    with zipfile.ZipFile(workdir / "third.zip", "w") as zf:
        zf.writestr("inner.xes", xes + b"\n\n")

    async def steps(call, _client):
        a = (await call("open_log", path="routes.xes"))[1]
        b = (await call("open_log", path=str(workdir / "routes.xes")))[1]
        r1 = (await call("synthesize_scenarios", project=a["project"]))[1]
        r2 = (await call("synthesize_scenarios", project=a["project"]))[1]
        gone = await call("export_files", result=r1["result"])
        kept = await call("export_files", result=r2["result"])
        c = (await call("open_log", path="copy.xes.gz"))[1]
        d = (await call("open_log", path="third.zip"))[1]
        old = await call("synthesize_scenarios", project=a["project"])
        return a, b, c, d, gone, kept, old
    a, b, c, d, gone, kept, old = session(workdir, steps, max_projects=2,
                                          max_results=1)
    assert a["project"] == b["project"]
    assert c["cases"] == d["cases"] == 4
    assert (c["closed_projects"], d["closed_projects"]) == ([], [a["project"]])
    assert gone[0] and "newer results replaced it" in gone[2]
    assert not kept[0]
    assert old[0] and "open_log" in old[2]


@needs_sdk
def test_labels_are_shortened_and_kept_on_one_line():
    from pm4py_ucm.mcp.server import clip
    assert clip("a\nb\x00c") == "a b c"
    assert len(clip("x" * 500)) == 120 and clip("x" * 500).endswith("…")


@needs_sdk
def test_only_the_export_is_annotated_as_writing(workdir):
    async def steps(_call, client):
        return (await client.list_tools()).tools
    tools = {t.name: t for t in session(workdir, steps)}
    assert len(tools) == 25
    changing = {"show_picture", "export_files", "export_change_picture", "save_project", "update_settings",
                "cancel_job"}
    for name, tool in tools.items():
        assert tool.annotations.read_only_hint is (name not in changing)
        assert tool.annotations.destructive_hint is not True
        assert tool.output_schema is None, name    # paid at each step


@pytest.mark.parametrize("checked", [True, False])
@needs_sdk
def test_a_result_names_the_miner_that_ran(workdir, monkeypatch, checked):
    """Asking for the fast miner is not using it: on a PM4Py it was not
    checked on, PM4Py's own runs, and the manifest says so."""
    from pm4py_ucm.algo.discovery import miner
    monkeypatch.setenv(miner.MINER_ENV_VAR, "fast")
    if checked and not miner.fast_miner_active():
        pytest.skip("the fast miner was not checked on this PM4Py")
    if not checked:
        monkeypatch.setattr(miner, "fast_miner_active", lambda *a: False)
    # Watched where each miner starts, not where it is chosen.
    import pm4py

    from pm4py_ucm.algo.discovery.inductive_fast import algorithm
    ran = []

    def watch(module, name):
        real = module.discover_process_tree_inductive
        monkeypatch.setattr(
            module, "discover_process_tree_inductive",
            lambda *a, **k: ran.append(name) or real(*a, **k))
    watch(pm4py, "stock")
    watch(algorithm, "fast")

    async def steps(call, _client):
        _e, opened, _t = await call("open_log", path="routes.xes")
        _e, got, _t = await call("synthesize_scenarios",
                                 project=opened["project"])
        return await call("export_files", result=got["result"])
    error, out, text = session(workdir, steps)
    assert not error, text
    said = json.loads((Path(out["folder"]) / "manifest.json").read_text(
        encoding="utf-8"))["miner"]
    assert ran == [said["used"]] == ["fast" if checked else "stock"]
    assert said["asked"] == "fast" and ("reason" in said) is not checked


@needs_sdk
def test_multiprocessing_falls_back_to_the_stock_miner(monkeypatch):
    from pm4py.util import constants

    from pm4py_ucm.algo.discovery import miner
    from pm4py_ucm.mcp.server import _miner
    monkeypatch.setenv(miner.MINER_ENV_VAR, "fast")
    monkeypatch.setattr(miner, "fast_miner_active", lambda *a: True)
    monkeypatch.setattr(constants, "ENABLE_MULTIPROCESSING_DEFAULT", True)
    said = _miner()
    assert (said["asked"], said["used"]) == ("fast", "stock")
    assert "multiprocessing" in said["reason"]


# ---- Stage 1.5: a picture to share, and every scenario listed -------------

needs_dot = pytest.mark.skipif(shutil.which("dot") is None,
                               reason="needs Graphviz")


@needs_sdk
@needs_dot
def test_the_picture_agrees_with_the_answer_and_the_manifest(
        workdir, monkeypatch):
    import pm4py_ucm

    async def steps(call, _client):
        log, scn, cmp = await _compared(call)

        def again(*_a, **_k):
            raise AssertionError("the log was mined again")
        with monkeypatch.context() as patch:
            patch.setattr(pm4py_ucm, "discover_scenarios", again)
            patch.setattr(pm4py_ucm, "traverse_all", again)
            out = (await call("export_files", result=cmp["result"],
                              files=["svg", "jucm"]))[1]
            alone = (await call("export_files", result=cmp["result"],
                                files=["svg"]))[1]
        return log, cmp, out, alone
    log, cmp, out, alone = session(workdir, steps)
    assert log["pictures_available"]
    assert [Path(f).name for f in out["files"]] == [
        "comparison.svg", "scenarios.jucm", "manifest.json"]
    assert [Path(f).name for f in alone["files"]] == [
        "comparison.svg", "manifest.json"]
    svg = Path(out["files"][0]).read_text("utf-8")
    manifest = json.loads(Path(out["files"][2]).read_text("utf-8"))
    for name, said in manifest["files"].items():
        data = (Path(out["folder"]) / name).read_bytes()
        assert said["sha256"] == hashlib.sha256(data).hexdigest()
    assert set(manifest["files"]) == {"comparison.svg", "scenarios.jucm"}
    # The names of the log's file and folder are not in the picture.
    assert "routes" not in svg and workdir.name not in svg
    assert "SECRET" not in svg and cmp["result"] in svg
    assert "B took longer: its median is 3.0 hours" in svg
    # Pointing at a step gives the figures of each group of cases.
    for side in ("a", "b"):
        assert (f"Scenario {side.upper()} ({cmp[side]['cases']:,} case") in svg
    assert " of the log\n" in svg and "executions" in svg
    assert "pointing at a step" in out["note"]
    marked = {(s["activity"], s["difference"])
              for m in manifest["differences_by_map"] for s in m["steps"]}
    assert marked == (
        {(s["activity"], "only_in_a") for s in cmp["steps_only_in_a"]}
        | {(s["activity"], "only_in_b") for s in cmp["steps_only_in_b"]})
    for activity, _kind in marked:
        assert activity in svg
    exclusive = [s for m in manifest["differences_by_map"]
                 for s in m["steps"] if s["difference"].startswith("only")]
    assert exclusive and all(
        s["also_elsewhere_in_other"] is False for s in exclusive)
    assert cmp["a"]["weak_evidence"] and cmp["b"]["weak_evidence"]


@needs_sdk
def test_a_picture_that_cannot_be_made_writes_nothing(workdir, monkeypatch):
    from pm4py_ucm.mcp import server

    async def steps(call, _client):
        _log, scn, cmp = await _compared(call)
        early = await call("compare_scenarios", result="r-gone",
                           scenario_a="v1", scenario_b="v2")
        monkeypatch.setattr(server, "_can_draw", lambda: False)
        both = await call("export_files", result=cmp["result"],
                          files=["svg", "jucm"])
        none = await call("export_files", result=cmp["result"], files=[])
        before = sorted(p.name for p in workdir.iterdir())
        model = await call("export_files", result=cmp["result"],
                           files=["jucm"])
        log = await call("open_log", path="routes.xes")
        return early, both, none, before, model, log
    early, both, none, before, model, log = session(workdir, steps)
    assert early[0] and "Compute it again" in early[2]
    assert both[0] and "Graphviz" in both[2] and '["jucm"]' in both[2]
    assert none[0]
    assert before == ["routes.xes"], "no folder is left behind"
    assert not model[0] and log[1]["pictures_available"] is False


@needs_sdk
def test_every_scenario_is_listed_in_the_order_asked(tmp_path, monkeypatch):
    """Five routes: cases, and hours each took (None: no readable time)."""
    routes = {"P": [5, 5, 5, 5], "Q": [9, 9, 9], "R": [1, 1],
              "S": [9, 9], "T": [None]}
    rows, n = [], 0
    for step, hours in routes.items():
        for h in hours:
            n += 1
            start = pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(days=n)
            for i, act in enumerate(("Open", step, "End")):
                rows.append({
                    "case:concept:name": f"SECRET-{n}", "concept:name": act,
                    "org:role": "Clerk", "org:resource": "SECRET",
                    "time:timestamp": start + pd.Timedelta(
                        hours=(h or 0) * i / 2)})
    write_log(rows, tmp_path / "five.xes")
    from pm4py_ucm.algo import scenario_evidence as ev
    real = ev.scenario_durations

    def without_t(groups, log, **more):
        return {k: (ev.DurationSummary(d.cases, 0, None)
                    if d.median_s == 0 else d)
                for k, d in real(groups, log, **more).items()}
    monkeypatch.setattr(ev, "scenario_durations", without_t)

    async def steps(call, _client):
        log = (await call("open_log", path="five.xes"))[1]
        scn = (await call("synthesize_scenarios", project=log["project"],
                          noise_threshold=0, show=2))[1]
        names = [s["name"] for s in scn["scenarios"]]
        cmp = (await call("compare_scenarios", result=scn["result"],
                          scenario_a=names[0], scenario_b=names[1]))[1]

        async def listed(result=scn["result"], **k):
            return await call("list_scenarios", result=result, **k)
        return scn, {
            "cases": await listed(), "few": await listed(order="fewest_cases"),
            "slow": await listed(order="longest_median"),
            "fast": await listed(order="shortest_median"),
            "min": await listed(min_cases=3),
            "fair": await listed(order="longest_median",
                                 min_measured_cases=3),
            "page": await listed(order="longest_median", page=2, page_size=2),
            "beyond": await listed(page=9),
            "pair": await listed(result=cmp["result"]),
            "none": await listed(min_cases=99)}
    scn, got = session(tmp_path, steps)

    def order(key):
        return "".join(s["name"][-1] for s in got[key][1]["scenarios"])
    first = order("cases")
    assert first[:2] == "PQ" and set(first[2:4]) == {"R", "S"}
    assert first[4] == "T"
    # Q before S: the same median, more cases. T has no time: always last.
    assert order("slow") == "QSPRT" and order("fast") == "RPQST"
    assert order("few")[0] == "T" and order("few")[-1] == "P"
    assert order("min") == "PQ" and order("fair") == "QP"
    assert order("page") == "PR" and got["page"][1]["pages"] == 3
    assert got["beyond"][0] and "3" not in got["beyond"][2].split("has")[0]
    assert got["pair"][1]["scenarios"] == got["cases"][1]["scenarios"]
    assert got["none"][1]["matching"] == 0 and not got["none"][0]
    rows = got["cases"][1]["scenarios"]
    assert [r["rank_by_cases"] for r in rows] == [1, 2, 3, 4, 5]
    assert all(r["weak_evidence"] for r in rows)
    for given, row in zip(scn["scenarios"], rows):
        assert given == {k: row[k] for k in given}
    assert got["page"][1]["cases"]["in_scenarios_not_shown"] == 6
    assert "SECRET" not in json.dumps([g[1] for g in got.values()])


# ---- Codex's review of stage 1 (2026-12-24) --------------------------------

@needs_sdk
def test_a_copy_under_another_name_does_not_name_the_first(workdir, xes):
    (workdir / "PRIVATE-314.xes").write_bytes(xes)

    async def steps(call, _client):
        a = (await call("open_log", path="PRIVATE-314.xes"))[1]
        b = (await call("open_log", path="routes.xes"))[1]
        scn = (await call("synthesize_scenarios", project=b["project"]))[1]
        out = (await call("export_files", result=scn["result"]))[1]
        c = (await call("open_log", path="PRIVATE-314.xes"))[1]
        (workdir / "more.xes").write_bytes(xes)
        d = (await call("open_log", path="more.xes"))[1]
        return a, b, scn, out, c, d
    a, b, scn, out, c, d = session(workdir, steps, max_projects=2)
    assert a["project"] == c["project"] != b["project"]
    manifest = (Path(out["folder"]) / "manifest.json").read_text("utf-8")
    assert d["closed_projects"] == [b["project"]]
    assert "private" not in (json.dumps([b, scn, out, d]) + manifest).lower()


@needs_sdk
def test_a_failed_mining_changes_nothing(workdir, monkeypatch):
    from pm4py_ucm.mcp import analysis, server

    async def steps(call, _client):
        log, scn, _cmp = await _compared(call)

        def fail(*_args):
            raise server.ToolError("no model")
        with monkeypatch.context() as patch:
            patch.setattr(analysis, "synthesize", fail)
            error, _s, _t = await call(
                "synthesize_scenarios", project=log["project"],
                noise_threshold=0.9)
        assert error
        out = (await call("export_files", result=scn["result"]))[1]
        again = (await call("synthesize_scenarios",
                            project=log["project"]))[1]
        return scn, out, again
    scn, out, again = session(workdir, steps)
    assert out["current"] and again["revision"] == scn["revision"]


@needs_sdk
def test_a_zip_with_several_logs_is_refused(workdir, xes):
    with zipfile.ZipFile(workdir / "months.zip", "w") as zf:
        zf.writestr("__MACOSX/._jan.xes", b"metadata")
        zf.writestr("jan.xes", xes)
        zf.writestr("feb.xes.gz", gzip.compress(xes))
    with zipfile.ZipFile(workdir / "mac.zip", "w") as zf:
        zf.writestr("__MACOSX/._jan.xes", b"metadata")
        zf.writestr("jan.xes", xes)

    async def steps(call, _client):
        return [await call("open_log", path=p)
                for p in ("months.zip", "mac.zip")]
    several, one = session(workdir, steps)
    assert several[0] and "several XES logs" in several[2]
    assert "jan" not in several[2]
    assert not one[0] and one[1]["cases"] == 4


@needs_sdk
@pytest.mark.parametrize("cases, undetermined, threshold, said, advised", [
    (4, 4, 0.2, "inconclusive for 4 of 4", False),
    (4, 1, 0.0, "Confirmed non-fits: 3", False),
    (4, 0, 0.0, "None of the 4 cases fit", False),
    (4, 0, 0.2, "None of the 4 cases fit", True),
    (0, 0, 0.2, "No cases", False)])
def test_no_scenario_says_why(cases, undetermined, threshold, said, advised):
    """Cases whose replay ran out of budget are not said to misfit, and a
    lower threshold is advised only where there is one."""
    from pm4py_ucm.algo.discovery.variants.clustering import ClusteringResult
    from pm4py_ucm.mcp import server
    ids = [f"SECRET-{i}" for i in range(cases)]
    text = str(server._no_scenario(ClusteringResult(
        [], ids, cases, cases, ids[:undetermined]), threshold))
    assert said in text and "SECRET" not in text
    assert ("lower noise_threshold" in text) is advised


def test_a_partial_file_of_another_program_is_left_alone(tmp_path):
    policy = Policy.create(tmp_path, allow="export")
    with policy.new_folder("r") as folder:
        other = folder.path / "manifest.json.part"
        other.write_bytes(b"not ours")
        with pytest.raises(FileExistsError):
            folder.write("manifest.json", b"new")
    assert other.read_bytes() == b"not ours"


@needs_sdk
def test_scenarios_not_shown_are_in_the_manifest(workdir):
    async def steps(call, _client):
        log = (await call("open_log", path="routes.xes"))[1]
        scn = (await call("synthesize_scenarios", project=log["project"],
                          show=1))[1]
        return scn, (await call("export_files", result=scn["result"]))[1]
    scn, out = session(workdir, steps)
    assert len(scn["scenarios"]) == 1 and scn["scenario_count"] == 2
    assert scn["cases"]["in_scenarios_not_shown"] == 2
    manifest = json.loads(Path(out["files"][1]).read_text("utf-8"))
    assert len(manifest["scenarios"]) == 2
    assert manifest["arguments"] == {"show": 1}


def test_a_refused_path_names_no_folder(tmp_path):
    folder = tmp_path / "Jane Doe"
    folder.mkdir()
    with pytest.raises(PolicyError) as err:
        Policy.create(folder).input_file("missing.xes")
    assert "Jane" not in str(err.value)


@pytest.mark.parametrize("found", ["1.29.0", "2.3.9", "3.0.0"])
def test_the_command_refuses_another_generation_of_the_sdk(
        monkeypatch, capsys, tmp_path, found):
    monkeypatch.setattr(cli.importlib.util, "find_spec", lambda name: name)
    monkeypatch.setattr(cli.importlib.metadata, "version", lambda n: found)
    assert cli.main(["--workdir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert found in err and "mcp>=2.4,<3" in err


def test_the_sdk_versions_are_those_of_the_extra():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'mcp = ["mcp>=2.4,<3"' in text
    assert (cli.SDK_MIN, cli.SDK_BELOW) == ((2, 4), (3,))


def test_the_settings_are_the_web_apps_defaults():
    """A project must mean the same in the server and in the app."""
    pytest.importorskip("mcp")
    if str(ROOT / "web") not in sys.path:
        sys.path.insert(0, str(ROOT / "web"))
    from sessions.registry import defaults
    from ucm_app import decomp

    from pm4py_ucm.mcp.settings import start_config
    start = start_config()
    # The app starts on "auto"; the registry says what a file without the
    # setting means, which is "off".
    app = {**defaults(),
           "decomposition": [list(p) for p in decomp.candidate({}, "auto")]}
    assert start == app
    # A project saved by the server opens in the app with the same choice.
    assert decomp.restore({}, start["decomposition"]) == "auto"
    rail = (ROOT / "web/ucm_app/rail_ui.py").read_text(encoding="utf-8")
    assert '_seed_choice("cfg_decomp_preset", _decomp.OPTIONS, "auto")' in rail


@needs_sdk
def test_a_large_model_is_exported_as_several_maps(workdir):
    """Decomposed by default, with the same scenarios and evidence as one
    flat map, and a file that is read back whole."""
    import pm4py_ucm
    from pm4py_ucm.algo import scenario_evidence as ev
    from pm4py_ucm.mcp import analysis, server
    from pm4py_ucm.mcp.settings import start_config
    from pm4py_ucm.mcp.store import Project
    from pm4py_ucm.project.logs import read_xes
    log = read_xes((ROOT / "web/samples/ClaimsPaymentLog.zip").read_bytes(),
                   "zip")
    got = {}
    for name, spec in (("flat", "off"),
                       ("maps", start_config()["decomposition"])):
        model = analysis.synthesize(
            Project("p", None, log, None, ""),
            {**start_config(), "decomposition": spec}, server._miner())
        names = list(model.durations)
        cmp = ev.compare_scenarios(
            model.ucm, model.traversals[names[2]], model.traversals[names[0]],
            model.durations)
        assert cmp.problems == []
        assert not any(t.problems for t in model.traversals.values())
        path = workdir / f"{name}.jucm"
        path.write_bytes(model.jucm)
        got[name] = (
            len(pm4py_ucm.read_ucm(str(path)).maps), model.durations,
            [[s.activity for s in steps] for steps in (cmp.a_only, cmp.b_only)],
            sorted(s.activity for s in cmp.both), cmp.b_minus_a_s,
            [(s.activity, s.visits_a, s.visits_b) for s in cmp.repeated])
    assert got["flat"][0] == 1 and got["maps"][0] == 6
    assert got["flat"][1:] == got["maps"][1:]


# ---- Folders ---------------------------------------------------------------

def test_only_files_of_the_allowed_folders_are_read(tmp_path):
    work, extra, other = (tmp_path / n for n in ("work", "extra", "other"))
    for folder in (work, extra, other):
        folder.mkdir()
        (folder / f"{folder.name}.xes").write_text("x")
    policy = Policy.create(work, [extra])
    assert policy.input_file("work.xes") == (work / "work.xes").resolve()
    assert policy.input_file("extra.xes") == (extra / "extra.xes").resolve()
    messages = set()
    for bad in (str(other / "other.xes"), str(other / "absent.xes"),
                "../other/other.xes", str(work), "", "\0"):
        with pytest.raises(PolicyError) as err:
            policy.input_file(bad)
        messages.add(str(err.value))
    assert len(messages) == 1, "a refusal must not tell what exists"


def test_a_link_out_of_the_folder_is_not_followed(tmp_path):
    work, other = tmp_path / "work", tmp_path / "other"
    work.mkdir()
    other.mkdir()
    (other / "log.xes").write_text("x")
    if sys.platform == "win32":        # a junction needs no privilege
        subprocess.run(["cmd", "/c", "mklink", "/J", str(work / "in"),
                        str(other)], check=True, capture_output=True)
    else:
        os.symlink(other, work / "in", target_is_directory=True)
    assert (work / "in" / "log.xes").is_file()
    with pytest.raises(PolicyError):
        Policy.create(work).input_file("in/log.xes")


def test_files_are_written_whole_and_never_over_another(tmp_path):
    policy = Policy.create(tmp_path, allow="export")
    with policy.new_folder("a/../b") as one, policy.new_folder(
            "a/../b") as two:
        first = one.path
        assert first.parent == two.path.parent == tmp_path.resolve()
        assert first != two.path
        one.write("m.jucm", b"one")
        with pytest.raises(FileExistsError):
            one.write("m.jucm", b"two")
        with pytest.raises(ValueError):
            one.write("../m.jucm", b"two")
    assert [p.name for p in first.iterdir()] == ["m.jucm"]
    assert (first / "m.jucm").read_bytes() == b"one"


def test_a_failed_export_leaves_nothing_behind(tmp_path):
    policy = Policy.create(tmp_path, allow="export")
    with pytest.raises(TypeError):
        write_folder(policy, "out", {"a.jucm": b"x", "b.json": None})
    assert list(tmp_path.iterdir()) == []


@needs_sdk
def test_a_log_that_inflates_past_the_limit_is_refused(workdir, xes):
    (workdir / "big.xes.gz").write_bytes(gzip.compress(xes))
    with zipfile.ZipFile(workdir / "big.zip", "w",
                         zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.xes", xes)

    async def steps(call, _client):
        return [await call("open_log", path=p)
                for p in ("big.xes.gz", "big.zip")]
    limit = len(xes) - 1
    assert (workdir / "big.zip").stat().st_size < limit
    for error, _s, text in session(workdir, steps,
                                   policy={"max_log_bytes": limit}):
        assert error and "larger than" in text


# ---- The command -----------------------------------------------------------

def test_the_command_explains_what_is_missing(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli.importlib.util, "find_spec", lambda name: None)
    assert cli.main(["--workdir", str(tmp_path)]) == 2
    assert 'pip install "pm4py-ucm[mcp]"' in capsys.readouterr().err


@needs_sdk
def test_the_command_refuses_a_missing_folder(capsys, tmp_path):
    assert cli.main(["--workdir", str(tmp_path / "none")]) == 2
    out = capsys.readouterr()
    assert "does not exist" in out.err and out.out == ""


#: The command, with a library function that prints as libraries do.
_NOISY = """
import sys
from pm4py_ucm.algo import complexity
from pm4py_ucm.mcp import cli
real = complexity.profile_log
def noisy(*args, **kwargs):
    print("a library printed this")
    return real(*args, **kwargs)
complexity.profile_log = noisy
sys.exit(cli.main(sys.argv[1:]))
"""


class _Process:
    """A client of the real command, whose every wait has a deadline."""

    def __init__(self, workdir, seconds=150):
        self.deadline = time.monotonic() + seconds
        self.proc = subprocess.Popen(
            [sys.executable, "-c", _NOISY, "--workdir", str(workdir),
             "--allow", "export"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.lines: "queue.Queue" = queue.Queue()
        self.errors, self.ids = [], 0
        # Both pipes are emptied all along: a full one would block the server.
        self.threads = [
            threading.Thread(target=self._read_out, daemon=True),
            threading.Thread(target=lambda: self.errors.extend(
                self.proc.stderr), daemon=True)]
        for thread in self.threads:
            thread.start()

    def _read_out(self):
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def _next(self):
        line = self.lines.get(timeout=max(
            0.1, self.deadline - time.monotonic()))
        assert line is not None, "".join(self.errors)[-3000:]
        return json.loads(line)         # every line must be a message

    def send(self, method, params, wait=True):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if wait:
            self.ids += 1
            body["id"] = self.ids
        self.proc.stdin.write(json.dumps(body) + "\n")
        self.proc.stdin.flush()
        while wait:
            message = self._next()
            if message.get("id") == self.ids:
                return message["result"]

    def call(self, tool, **arguments):
        got = self.send("tools/call", {"name": tool, "arguments": arguments})
        assert not got.get("isError"), got
        return got["structuredContent"]

    def close(self):
        """End the server, and check what it still had to say."""
        self.proc.stdin.close()
        self.proc.wait(timeout=max(0.1, self.deadline - time.monotonic()))
        for thread in self.threads:
            thread.join(timeout=10)
        while (line := self.lines.get(timeout=1)) is not None:
            assert not line.strip() or json.loads(line)
        return "".join(self.errors)


@needs_sdk
def test_the_whole_demonstration_over_stdio(workdir):
    """The real command, with a library that prints: all four tools answer,
    and the whole of standard output, read to the end, is protocol."""
    server = _Process(workdir)
    try:
        server.send("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"}})
        server.send("notifications/initialized", {}, wait=False)
        log = server.call("open_log", path="routes.xes")
        scn = server.call("synthesize_scenarios", project=log["project"])
        a, b = (s["name"] for s in scn["scenarios"])
        cmp = server.call("compare_scenarios", result=scn["result"],
                          scenario_a=a, scenario_b=b)
        out = server.call("export_files", result=cmp["result"])
        err = server.close()
    finally:
        server.proc.kill()
    folder = Path(out["folder"])
    manifest = json.loads((folder / "manifest.json").read_text("utf-8"))
    jucm = (folder / "scenarios.jucm").read_bytes()
    assert manifest["files"]["scenarios.jucm"]["sha256"] == hashlib.sha256(
        jucm).hexdigest()
    assert manifest["arguments"] == {"scenario_a": a, "scenario_b": b}
    delta = (cmp["b"]["duration"]["median_seconds"]
             - cmp["a"]["duration"]["median_seconds"])
    assert manifest["comparison"]["b_minus_a_median_seconds"] == delta
    assert abs(delta) == 10_800
    assert b"SECRET" not in jucm and "SECRET" not in json.dumps(
        [log, scn, cmp, out, manifest])
    assert "a library printed this" in err
    assert "goes to your assistant's model provider" in err
