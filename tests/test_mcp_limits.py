"""Work that is stopped, takes too long or takes too much (#380,
``docs/mcp_server.md`` §8), with the real process that computes.

What it does wrong is planted in it by a ``sitecustomize`` module, which reads
a file each time, so that a test can change it while the process runs."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("pm4py")
pytest.importorskip("mcp")

from pm4py_ucm.mcp import cli, engine as E, jobs as J  # noqa: E402
from pm4py_ucm.mcp import policy as P  # noqa: E402
from pm4py_ucm.mcp.limits import (  # noqa: E402
    MB, PRESETS, SECONDS, Limits, kind_of, physical_memory)
from pm4py_ucm.mcp.store import NotFound, Store  # noqa: E402
from tests.test_mcp_server import needs_dot  # noqa: E402

#: Each fault is one line of the file named by FAULTS.
_PLANT = '''
import os, sys
if os.environ.get("FAULTS") and "-c" not in sys.argv:
    def told():
        try:
            return open(os.environ["FAULTS"]).read().split()
        except OSError:
            return []
    def before(module, name, act):
        real = getattr(module, name)
        def patched(*args, **kwargs):
            act(told())
            return real(*args, **kwargs)
        setattr(module, name, patched)
    def fault(where):
        def act(now):
            if where + "-busy" in now:
                open(os.environ["FAULTS"] + ".begun", "w").close()
                sum(range(10 ** 12))        # no other thread runs either
            if where + "-die" in now:
                os._exit(3)
            if where + "-eat" in now:
                kept = []
                while True:
                    kept.append(b"x" * (50 << 20))
        return act
    import pm4py_ucm.mcp.analysis as analysis
    import pm4py_ucm.mcp.exports as exports
    import pm4py_ucm.mcp.policy as policy
    import pm4py_ucm.visualization.ucm.dot as dot
    before(analysis, "mine", fault("mine"))
    before(analysis, "describe", fault("describe"))
    before(exports, "manifest", fault("manifest"))
    before(policy.NewFolder, "_holds", fault("written"))
    after = policy.NewFolder._rename
    def rename(self, name):
        done = after(self, name)
        fault("renamed")(told())
        return done
    policy.NewFolder._rename = rename
    real = dot.pipe
    def pipe(gviz, format):
        import subprocess
        if "dot-hangs" in told():
            open(os.environ["FAULTS"] + ".begun", "w").close()
            subprocess.run([sys.executable, "-c",
                            "import time; time.sleep(600)"], check=True)
        return real(gviz, format)
    dot.pipe = pipe
'''


class _Faults:
    def __init__(self, folder: Path) -> None:
        self.file = folder / "faults.txt"
        self.begun = Path(f"{self.file}.begun")

    def now(self, *faults: str) -> None:
        self.begun.unlink(missing_ok=True)
        self.file.write_text(" ".join(faults))


@pytest.fixture
def faults(tmp_path, monkeypatch) -> _Faults:
    planted = tmp_path / "planted"
    planted.mkdir()
    (planted / "sitecustomize.py").write_text(_PLANT)
    found = _Faults(planted)
    monkeypatch.setattr(tempfile, "tempdir", str(planted))
    monkeypatch.setenv("FAULTS", str(found.file))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(
        [str(planted), *sys.path]))
    return found


@pytest.fixture
def work(tmp_path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    t0 = pd.Timestamp("2024-01-01", tz="UTC")
    pd.DataFrame([
        {"case": f"c{c}", "activity": a,
         "timestamp": t0 + pd.Timedelta(hours=c * 9 + i)}
        for c in range(20)
        for i, a in enumerate(("In", "Check", "Out") if c % 2
                              else ("In", "Out"))
    ]).to_csv(folder / "log.csv", index=False)
    return folder


def session(folder, steps, *, allow="export", **limits):
    import anyio
    from mcp import Client

    from pm4py_ucm.mcp.server import build_server

    async def main():
        app = build_server(
            P.Policy.create(folder, allow=allow), wait_s=1,
            limits=Limits(**{"memory_mb": 2048, "spare": False}).with_(
                **limits), separate=True)
        async with Client(app) as client:
            async def once(tool, arguments):
                r = await client.call_tool(tool, arguments)
                return bool(r.is_error), r.structured_content, "".join(
                    getattr(b, "text", "") for b in r.content)

            async def call(tool, fails=False, **arguments):
                """The answer, collected later if it is slow."""
                wrong, said, text = await once(tool, arguments)
                if wrong and "Still working" in text:
                    found = {"job": re.search(r"j-[0-9a-f]{8}", text).group()}
                    end = time.monotonic() + 90
                    while not wrong or "Still working" in text:
                        assert time.monotonic() < end, text
                        wrong, said, text = await once("get_result", found)
                        if not wrong and said["status"] == "done":
                            said = said["answer"]
                            break
                assert wrong is fails, text
                return text if fails else said

            async def job(tool, **arguments):
                """Start work that is slow, and give its job."""
                _wrong, _said, text = await once(tool, arguments)
                return re.search(r"Still working.*(j-[0-9a-f]{8})",
                                 text).group(1)
            return await steps(call, job)
    out = anyio.run(main)
    assert not list(Path(tempfile.gettempdir()).glob("pm4py-ucm-mcp-*")), (
        "its temporary files are left")
    return out


async def _until(what, seconds=30.0):
    import anyio
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "it did not happen"
        await anyio.sleep(0.02)


def _files(folder):
    return sorted(f.relative_to(folder).as_posix() for f in folder.rglob("*")
                  if f.suffix != ".csv")


def test_a_job_stops_in_the_middle_of_a_step(work, faults):
    """A step that lets nothing else run is ended with its process. The
    projects go on, with their settings, and the answer names what is lost."""
    async def steps(call, job):
        p = (await call("open_log", path="log.csv"))["project"]
        await call("update_settings", project=p, changes={
            "noise_threshold": 0.1})
        r = (await call("synthesize_scenarios", project=p))["result"]
        before = await call("export_files", result=r, files=["jucm"])
        faults.now("mine-busy")
        found = await job("discover_model", project=p)
        await _until(faults.begun.exists)
        faults.now()
        t = time.monotonic()
        said = await call("cancel_job", job=found)
        stopped_after = time.monotonic() - t
        again = await call("cancel_job", job=found)
        after = await call("get_result", job=found)
        kept = await call("get_settings", project=p)
        gone = await call("export_files", True, result=r)
        new = await call("synthesize_scenarios", project=p)
        return (said, again, after, stopped_after, kept, gone, new, r, p,
                before)
    said, again, after, seconds, kept, gone, new, r, p, before = session(
        work, steps)
    assert said["status"] == after["status"] == again["status"] == "cancelled"
    assert r in said["note"] and "already stopped" in again["note"]
    assert seconds < 5
    assert kept["revision"] == 2
    assert kept["settings"]["noise_threshold"] == 0.1
    assert r in gone and "was ended" in gone
    assert new["project"] == p and new["result"] != r
    assert all(Path(f).exists() for f in before["files"])


@pytest.mark.parametrize("fault, says", [
    ("describe-busy", "analyse=SECONDS"), ("describe-die", "unexpectedly")])
def test_a_step_that_never_ends_and_a_process_that_dies(work, faults, fault,
                                                        says):
    async def steps(call, job):
        p = (await call("open_log", path="log.csv"))["project"]
        faults.now(fault)
        text = await call("describe_log", True, project=p)
        faults.now()
        return text, await call("describe_log", project=p)
    text, after = session(work, steps, seconds={"analyse": 2})
    assert says in text and after["activities"]
    assert "not a result" in text or "Nothing was kept" in text


@needs_dot
def test_a_graphviz_that_hangs_is_ended_alone(work, faults):
    """The results stay, and the next drawing works."""
    async def steps(call, job):
        p = (await call("open_log", path="log.csv"))["project"]
        r = (await call("discover_model", project=p))["result"]
        faults.now("dot-hangs")
        text = await call("export_files", True, result=r, files=["svg"])
        faults.now()
        return text, _files(work), await call(
            "export_files", result=r, files=["svg"])
    text, left, after = session(work, steps, seconds={"draw": 2})
    assert "draw=SECONDS" in text and left == []
    assert "was ended" not in text, "the process stayed, with its results"
    assert len(after["files"]) == 2


@pytest.mark.parametrize("fault, written", [
    ("manifest-die", False), ("written-die", False), ("renamed-die", True)])
def test_a_process_lost_while_it_writes(work, faults, fault, written):
    """Nothing private is left. Files that already had their name stay whole,
    and are said to be perhaps there."""
    async def steps(call, job):
        p = (await call("open_log", path="log.csv"))["project"]
        r = (await call("discover_model", project=p))["result"]
        faults.now(fault)
        text = await call("export_files", True, result=r)
        faults.now()
        return text, _files(work)
    text, left = session(work, steps)
    assert not any(".ucm-" in f for f in left)
    assert bool(left) is written
    if written:
        assert "may have been written" in text and len(left) == 3
    else:
        assert "Nothing was kept" in text


def test_a_cancel_while_files_are_written(work, faults):
    async def steps(call, job):
        p = (await call("open_log", path="log.csv"))["project"]
        r = (await call("discover_model", project=p))["result"]
        faults.now("written-busy")
        found = await job("export_files", result=r)
        await _until(faults.begun.exists)
        inside = _files(work)
        said = await call("cancel_job", job=found)
        faults.now()
        return inside, said, _files(work)
    inside, said, left = session(work, steps)
    assert len(inside) == 3 and all(f.startswith(".ucm-") for f in inside)
    assert said["status"] == "cancelled" and left == []


def test_too_much_memory_ends_the_work_only(work, faults):
    async def steps(call, job):
        p = (await call("open_log", path="log.csv"))["project"]
        faults.now("describe-eat")
        text = await call("describe_log", True, project=p)
        faults.now()
        return text, await call("describe_log", project=p)
    text, after = session(work, steps, memory_mb=1024)
    assert "--max-memory-mb" in text and after["activities"]


def test_results_go_first_and_logs_are_read_again(work, faults):
    """With less memory than the libraries take, only the last result stays,
    and the projects go on all the same."""
    (work / "other.csv").write_bytes((work / "log.csv").read_bytes())

    async def steps(call, job):
        ps = [(await call("open_log", path=f))["project"]
              for f in ("log.csv", "other.csv")]
        r = [(await call("discover_model", project=p))["result"]
             for p in ps * 2]
        return await call("export_files", True, result=r[0]), await call(
            "export_files", result=r[-1])
    text, last = session(work, steps, memory_mb=480)
    assert "free memory" in text and last["files"]


def test_the_queue_is_bounded_and_keeps_its_order(work, faults):
    import anyio

    async def steps(call, job):
        p = (await call("open_log", path="log.csv"))["project"]
        faults.now("mine-busy")
        jobs = [await job("discover_model", project=p)]
        same = await job("discover_model", project=p)
        for n in (0.3, 0.4):
            jobs.append(await job("synthesize_scenarios", project=p,
                                  noise_threshold=n))
        full = await call("describe_log", True, project=p)
        waits = await call("get_result", job=jobs[2])
        dropped = await call("cancel_job", job=jobs[1])
        faults.now()
        await call("cancel_job", job=jobs[0])
        for _ in range(60):
            last = await call("get_result", job=jobs[2])
            if last["status"] == "done":
                break
            await anyio.sleep(0.1)
        return jobs, same, full, waits, dropped, last
    jobs, same, full, waits, dropped, last = session(
        work, steps, waiting=2)
    assert same == jobs[0], "asked again, not done again"
    assert "2 already wait" in full and jobs[0] in full
    assert waits["status"] == "queued" and "after 2 others" in waits["progress"]
    assert waits["seconds_run"] == 0 and waits["seconds_waited"] > 0
    assert dropped["status"] == "cancelled"
    assert last["answer"]["noise_threshold"] == 0.4


def test_the_client_that_leaves_ends_everything(work, faults):
    """Also a step that lets nothing else run."""
    async def steps(call, job):
        p = (await call("open_log", path="log.csv"))["project"]
        faults.now("mine-busy")
        await job("discover_model", project=p)
        await _until(faults.begun.exists)
    t = time.monotonic()
    session(work, steps)
    assert time.monotonic() - t < 60


def test_a_log_that_changed_is_not_read_again_unseen(work, faults):
    async def steps(call, job):
        p = (await call("open_log", path="log.csv"))["project"]
        faults.now("describe-die")
        await call("describe_log", True, project=p)
        faults.now()
        with open(work / "log.csv", "a") as fh:
            fh.write("c99,In,2024-03-01T00:00:00Z\n")
        return [await call("describe_log", True, project=p) for _ in "12"]
    first, then = session(work, steps)
    assert "changed, moved or removed" in first
    assert "not the same any more" in then


# -- one moment decides ------------------------------------------------------

class _Engine:
    """An engine that says what the test tells it to."""
    can_end, ready, peak = True, True, 0

    def __init__(self, *says, on=None):
        self.says, self.files, self.sent = list(says), E.Files(), []
        self.on = on or (lambda message: None)
        self.killed = False

    def receive(self, seconds):
        if self.killed:
            return ("lost",)
        if not self.says:
            time.sleep(min(seconds, 0.01))
            return None
        message = self.says.pop(0)
        return message() if callable(message) else message

    def send(self, message):
        self.sent.append(message)
        self.on(message)

    def memory(self):
        return 0

    def hit_the_limit(self, _limit):
        return False

    def kill(self):
        self.killed = True
        return True

    def close(self):
        pass


def _run(engine, *, seconds=None, **limits):
    made = [engine]
    jobs = J.Jobs(lambda: made.pop() if made else _Engine(),
                  Limits(spare=False).with_(seconds=seconds, **limits))
    return jobs, jobs.submit("synthesize_scenarios", {"project": "p-1"},
                             False)


def _ends(job):
    end = time.monotonic() + 10
    while not job.finished:
        assert time.monotonic() < end
        time.sleep(0.005)
    return job


STATE = ((), (), {})


@pytest.mark.parametrize("when, status", [
    ("before", J.CANCELLED), ("asked", J.CANCELLED), ("after", J.DONE)])
def test_a_cancel_at_the_moment_a_job_ends(when, status):
    """Before the job may record, it leaves nothing; after, it is done, even
    if its answer is still on its way."""
    held = []

    def cancel():
        held.append(jobs.cancel(job))
        return None
    engine = _Engine()
    order = {"before": [cancel, ("commit",)],
             "asked": [("commit",), cancel],
             "after": [("commit",), cancel]}[when]
    if when == "asked":         # no commit was asked: a tool that only reads
        order = [cancel]
    import threading
    ready = threading.Event()
    engine.says = [lambda: ready.wait(5) and None, *order,
                   ("answer", "ok", "the answer", STATE)]
    jobs, job = _run(engine)
    ready.set()
    _ends(job)
    assert job.status == status and held == [status == J.CANCELLED]
    assert job.answer == ("the answer" if status == J.DONE else None)
    if when == "before":
        assert ("grant", False) in engine.sent


def test_time_in_the_queue_does_not_count_and_kinds_add_up():
    """Two short steps of one kind are too long together; another kind has
    its own time."""
    def wait():
        time.sleep(0.15)
    jobs, job = _run(_Engine(
        ("step", "mining the model", 0, 0), wait,
        ("step", "drawing the model", 0, 0), wait,
        ("step", "mining the model", 0, 0), wait, wait), seconds={"mine": .3})
    assert _ends(job).status == J.TIMED_OUT
    assert "mine=SECONDS" in str(job.error) and job.answer is None
    jobs, job = _run(_Engine(
        ("step", "mining the model", 0, 0), wait,
        ("step", "drawing the model", 0, 0), wait, wait,
        ("answer", "ok", "x", STATE)), seconds={"mine": .3})
    assert _ends(job).status == J.DONE


def test_a_time_out_while_recording_does_not_say_that_nothing_happened():
    engine = _Engine(("file", "folder", ".ucm-0123456789ab", (1, 2)),
                     ("commit",))
    jobs = J.Jobs(lambda: engine, Limits(spare=False).with_(
        seconds={"analyse": .2}), clean=lambda files: P.MISSING)
    job = _ends(jobs.submit("export_files", {}, False))
    assert job.status == J.FAILED and "may have been written" in str(job.error)


def test_an_engine_that_comes_while_all_is_closed_is_ended():
    """The first was lost, and its replacement is being started when the client
    leaves."""
    import threading
    first, second = _Engine(("lost",)), _Engine()
    starting, closing = threading.Event(), threading.Event()

    def start():
        if first.killed:
            starting.set()
            assert closing.wait(5)
            return second
        return first
    jobs = J.Jobs(start, Limits(spare=False))
    job = jobs.submit("describe_log", {}, False)
    assert starting.wait(5) and job.finished
    leaving = threading.Thread(target=jobs.close)
    leaving.start()
    while not jobs._closing:
        time.sleep(.005)
    closing.set()
    leaving.join(10)
    assert second.killed and jobs._spare is None


def test_a_server_where_nothing_may_wait_still_works():
    go = []
    jobs, job = _run(_Engine(lambda: engine_waits()),
                     waiting=0)

    def engine_waits():
        while not go:
            time.sleep(.005)
        return ("answer", "ok", "x", STATE)
    with pytest.raises(J.Busy, match="another job runs"):
        jobs.submit("describe_log", {}, False)
    go.append(1)
    assert _ends(job).status == J.DONE


def test_an_engine_that_never_starts_is_said(monkeypatch):
    def broken():
        engine = _Engine(("lost",))
        engine.ready = False
        return engine
    jobs = J.Jobs(broken, Limits(spare=False))
    for _ in range(2):
        job = _ends(jobs.submit("open_log", {}, False))
        assert "could not be started" in str(job.error)


# -- what is kept ------------------------------------------------------------

def test_what_a_job_needs_is_not_let_go(monkeypatch):
    from pm4py_ucm.mcp import memory
    left = {"now": 100}
    monkeypatch.setattr(memory, "freed", lambda: left["now"])
    store = Store(2, 3, keep_bytes=50)

    def add():
        return store.add_result(
            kind="model", project_id="p", revision=1, log=None, log_sha256="",
            settings={}, versions={}, model=None, shown=None,
            column_numbers=None, names_given=False).id
    a, b, c = add(), add(), add()
    store.needed = {a}
    d = add()
    assert store.state()[1] == (a, c, d), "b was older than none but a"
    with pytest.raises(NotFound, match="newer results replaced it"):
        store.result(b)
    store.make_room({c})
    assert store.state()[1] == (c, d), "the last one stays"
    with pytest.raises(NotFound, match="free memory"):
        store.result(a)
    left["now"] = 10
    store.make_room(set())
    assert store.state()[1] == (c, d)


def test_a_private_folder_is_removed_only_if_it_is_the_very_one(tmp_path):
    policy = P.Policy.create(tmp_path, allow="export")
    told = E.Files()

    def make():
        old, P.tell = P.tell, told.note
        try:
            folder = P.NewFolder(policy)
            folder.write("a.txt", b"1")
            folder.close()
        finally:
            P.tell = old
        return tmp_path / told.folder

    def clean():
        return P.remove_private(policy, told.folder, told.which, told.names)
    path = make()
    assert clean() == P.REMOVED and not path.exists()
    assert clean() == P.MISSING
    path = make()
    (path / "theirs.txt").write_text("keep")
    assert clean() == P.LEFT
    assert [f.name for f in path.iterdir()] == ["theirs.txt"]
    path = make()                       # made, and lost before it said so
    told.names["a.txt"] = None
    assert clean() == P.LEFT and (path / "a.txt").exists()
    (path / "a.txt").write_bytes(b"")
    assert clean() == P.REMOVED
    path = make()
    told.which = (0, 0)
    assert clean() == P.LEFT and (path / "a.txt").exists()
    assert P.remove_private(policy, "..", None, {}) == P.LEFT


# -- the options -------------------------------------------------------------

def _limits(*more):
    return cli.limits_of(cli.parser().parse_args(["--workdir", ".", *more]))


def test_the_options_give_the_limits(capsys):
    usual = _limits()
    assert usual == Limits() and usual.seconds == SECONDS
    assert physical_memory() and usual.memory_mb >= 1024
    small = _limits("--preset", "16gb", "--time-limit", "mine=5",
                    "--time-limit", "draw=0", "--max-waiting", "0")
    assert small.memory_mb == PRESETS["16gb"]["memory_mb"]
    assert (small.waiting, small.spare) == (0, False)
    assert small.seconds == {**SECONDS, "mine": 5, "draw": 0}
    assert small.keep_bytes < small.worker_bytes < small.memory_mb * MB
    for wrong in (["--time-limit", "mine"], ["--time-limit", "nap=3"],
                  ["--time-limit", "mine=-1"], ["--max-memory-mb", "10"],
                  ["--time-limit", "mine=nan"], ["--preset", "8gb"]):
        with pytest.raises(SystemExit):
            _limits(*wrong)


def test_every_step_has_a_kind_of_work():
    """A new message whose first word is not known gets the general limit:
    that has to be meant."""
    source = "".join(f.read_text("utf-8") for f in (
        Path(P.__file__).parent).glob("*.py"))
    said = set(re.findall(r'(?:\bstep|_progress)\(\s*"([^"]+)"', source))
    assert len(said) > 12
    assert {m for m in said if kind_of(m) == "analyse"} == {
        "comparing the scenarios", "comparing the two periods",
        "comparing the groups", "looking at each activity",
        "counting the work of each period", "searching the routes of the model",
        "applying each proposal to each case",
        "applying the change to each case", "ranking the places",
        "checking the reasons", "filtering the log", "describing the log"}
