"""The MCP server (#164, ``docs/mcp_server.md``): its tools through the SDK's
client, in process and over standard input and output, its folders, and what
its answers and files must never contain."""
from __future__ import annotations

import gzip
import json
import os
import subprocess
import sys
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
    write_new,
)

ROOT = Path(__file__).resolve().parents[1]

needs_sdk = pytest.mark.skipif(
    cli.missing_requirement() is not None,
    reason="the MCP SDK is not installed (extra [mcp])")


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
        app = build_server(Policy.create(workdir, kwargs.pop("read", ()),
                                         **kwargs.pop("policy", {})),
                           Store(**kwargs))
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
        "eligible": 4, "assigned": 4, "unassigned": 0, "undetermined": 0,
        "in_scenarios_not_shown": 0}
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
    assert {"python", "pm4py", "pandas"} <= set(manifest["versions"])
    assert manifest["miner"] == {"asked": "stock", "used": "stock"}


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
                ("open_log", dict(path="broken.xes"))):
            error, _s, text = await call(tool, **args)
            assert error, (tool, args)
            out.append(text)
        return out
    texts = session(workdir, steps)
    for text, wanted in zip(texts, (
            "open_log", "synthesize_scenarios", "No scenario 'v7'",
            "two different", "less than or equal to 1", "XES logs only",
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
    assert set(tools) == {"open_log", "synthesize_scenarios",
                          "compare_scenarios", "export_files"}
    for name, tool in tools.items():
        assert tool.annotations.read_only_hint is (name != "export_files")
        assert tool.output_schema, name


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
    ran = []
    real = miner.discover_process_tree
    monkeypatch.setattr(
        miner, "discover_process_tree",
        lambda log, miner=None, **k: ran.append(miner) or real(
            log, miner=miner, **k))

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


def test_the_settings_are_the_web_apps_defaults():
    """A project must mean the same in the server and in the app."""
    pytest.importorskip("mcp")
    if str(ROOT / "web") not in sys.path:
        sys.path.insert(0, str(ROOT / "web"))
    from sessions.registry import defaults

    from pm4py_ucm.mcp.store import DEFAULT_SETTINGS
    app = defaults()
    assert DEFAULT_SETTINGS == {k: app[k] for k in DEFAULT_SETTINGS}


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
    policy = Policy.create(tmp_path)
    first, second = policy.new_folder("a/../b"), policy.new_folder("a/../b")
    assert first.parent == second.parent == tmp_path.resolve()
    assert first != second
    write_new(first, "m.jucm", b"one")
    with pytest.raises(FileExistsError):
        write_new(first, "m.jucm", b"two")
    assert [p.name for p in first.iterdir()] == ["m.jucm"]
    assert (first / "m.jucm").read_bytes() == b"one"


def test_a_failed_export_leaves_nothing_behind(tmp_path):
    policy = Policy.create(tmp_path)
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


@needs_sdk
def test_over_stdio_every_line_is_a_message(workdir):
    """A real client process pair, with a library that prints: the whole of
    standard output, read to the end, is protocol."""
    def message(method, params, id=None):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        return json.dumps(body if id is None else {**body, "id": id}) + "\n"
    proc = subprocess.Popen(
        [sys.executable, "-c", _NOISY, "--workdir", str(workdir)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        proc.stdin.write(message("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"}}, 1))
        proc.stdin.flush()
        first = proc.stdout.readline()
        proc.stdin.write(message("notifications/initialized", {}))
        proc.stdin.write(message("tools/call", {
            "name": "open_log", "arguments": {"path": "routes.xes"}}, 2))
        proc.stdin.flush()
        second = proc.stdout.readline()
        rest, err = proc.communicate(timeout=60)
    finally:
        proc.kill()
    lines = [first, second] + rest.splitlines()
    messages = [json.loads(line) for line in lines if line.strip()]
    answer = next((m for m in messages if m.get("id") == 2), None)
    assert answer, (messages, err[-3000:])
    assert answer["result"]["structuredContent"]["cases"] == 4
    assert "a library printed this" in err
    assert "goes to your assistant's model provider" in err
