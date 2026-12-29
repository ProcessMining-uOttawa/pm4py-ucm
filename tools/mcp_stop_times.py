"""How long the MCP server takes to stop a job and to answer the next one, and
the most memory it took (#380).

    python tools/mcp_stop_times.py            # another process is ready
    python tools/mcp_stop_times.py --cold     # one has to be loaded

The job stopped is in a step that lets no other thread run, the worst case. Run
it again beside a local language model to see what that changes."""
from __future__ import annotations

import argparse
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from pm4py_ucm.mcp import engine, jobs  # noqa: E402
from pm4py_ucm.mcp.limits import MB, Limits  # noqa: E402
from pm4py_ucm.mcp.policy import Policy  # noqa: E402
from tests.test_mcp_limits import _PLANT, _Faults  # noqa: E402


def _until(what, seconds: float = 120) -> None:
    end = time.monotonic() + seconds
    while not what():
        if time.monotonic() > end:
            raise SystemExit("it took too long")
        time.sleep(0.005)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cold", action="store_true")
    p.add_argument("--rounds", type=int, default=5)
    args = p.parse_args()
    jobs.SPARE_AFTER_S = 0
    with tempfile.TemporaryDirectory() as td:
        planted, work = Path(td) / "planted", Path(td) / "work"
        planted.mkdir()
        work.mkdir()
        (planted / "sitecustomize.py").write_text(_PLANT)
        faults = _Faults(planted)
        os.environ.update(FAULTS=str(faults.file), PYTHONPATH=os.pathsep.join(
            [str(planted), *sys.path]))
        start = pd.Timestamp("2024-01-01", tz="UTC")
        pd.DataFrame([{"case": c, "activity": a, "timestamp": start
                       + pd.Timedelta(hours=9 * c + i)}
                      for c in range(500) for i, a in enumerate("ABCDEF")]
                     ).to_csv(work / "log.csv", index=False)
        limits = Limits(spare=not args.cold)
        policy = Policy.create(work)
        queue = jobs.Jobs(lambda: engine.ProcessEngine(policy, limits), limits)

        def ask(tool: str, **arguments):
            job = queue.submit(tool, arguments, False)
            _until(lambda: job.finished)
            if job.error:
                raise job.error
            return job.answer.structured_content
        t = time.monotonic()
        project = ask("open_log", path="log.csv")["project"]
        print(f"first answer: {time.monotonic() - t:.1f} s")
        stops, nexts = [], []
        for _ in range(args.rounds):
            faults.now("mine-busy")
            job = queue.submit("discover_model", {"project": project}, False)
            _until(faults.begun.exists)
            if not args.cold:
                # Loaded: its first word is there to be read.
                _until(lambda: queue._spare is not None
                       and not queue._spare._in.empty())
            faults.now()
            t = time.monotonic()
            queue.cancel(job)
            _until(lambda: job.finished)
            stops.append(time.monotonic() - t)
            ask("describe_log", project=project)
            nexts.append(time.monotonic() - t)
        queue.close()
        for what, took in (("stopped", stops), ("next answer", nexts)):
            took.sort()
            print(f"{what}: median {statistics.median(took):.2f} s, 95th "
                  f"percentile {took[round(0.95 * (len(took) - 1))]:.2f} s, "
                  f"of {len(took)}")
        print(f"peak of the process that computes: {queue.peak / MB:.0f} MB")


if __name__ == "__main__":
    main()
