"""Time a whole analysis, from opening a log to saving a bundle, on
synthetic logs of several shapes (#266).

    python tools/benchmark.py                       # every default shape
    python tools/benchmark.py --shapes tiny wide    # some of them
    python tools/benchmark.py --scale 4             # four times the cases
    python tools/benchmark.py --shapes long-stamps --quality   # with the report
    python tools/benchmark.py --baseline docs/benchmark-reference.csv
    python tools/benchmark.py --list

Opt-in: nothing runs it but you (it is not part of the test suite's
measurements, and CI machines are too noisy to compare with).

**What is timed.** One task, the one a user does before sharing a log,
in the stages a user waits for:

========  ================================================================
stage     what runs
========  ================================================================
import    Python imports pandas, PM4Py and pm4py-ucm (cold run only)
open      the log file is read and its columns mapped
filter    the privacy step (cases, resources, a date shift) and a variant
          filter
check     the export check on the filtered log
model     the inductive miner, the UCM, its overlays (with the replay that
          the conserving counts need), ``.jucm``, PNG, SVG
save      the pseudonymised bundle (the whole log behind the privacy step)
total     all of the above
========  ================================================================

The stages are the functions of the Python pipeline the app exports for
that project (``read_log``, ``apply_log_filters``, ``run_model``), which
the parity corpus (``tests/test_parity.py``) holds to the app itself: the
figures are the app's work without Streamlit's own overhead, its caches
or a browser.

**Shapes.** Cost does not follow size alone: the miner follows the number
of distinct variants, the readers and the privacy step the number of
columns. Each shape stresses one of them (see ``SHAPES``).

**Cold and warm.** Each shape runs in a fresh Python process. ``cold`` is
the first pass in that process, imports included; ``warm`` is the median
of the next ``--repeat`` passes over the same file.

**Data quality.** ``--quality`` reads the log as the app does, with its
data-quality report (#348): the raw table is profiled and the notes are
taken, in the ``open`` stage. Without it the exported reader skips both,
as a script that does not ask for the report does. The ``long-stamps``
shape, with long and mostly unique timestamp strings, is the one where
that profile costs most.

**Columns of the result** (one row per shape, state and stage):
``wall_s`` elapsed seconds; ``cpu_s`` CPU seconds of the Python process
(Graphviz' ``dot`` runs as a child and is not in it); ``peak_rss_mb`` the
process's peak resident memory when the stage ended (a high-water mark:
it never goes down within a run); then the log's size (``events``,
``cases``, ``variants``, ``activities``, ``attributes``), the ``clock``,
``quality`` (``on`` with ``--quality``) and the versions. Compare runs made on **one machine** only.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: name -> (cases, variety, extra attribute columns, what it stresses).
SHAPES = {
    "tiny": (300, "few", 2, "a smoke run: seconds, nothing to conclude"),
    "few-variants": (5000, "few", 2,
                     "many cases on a handful of paths: readers and "
                     "per-event work"),
    "many-variants": (5000, "many", 2,
                      "the same cases on hundreds of paths: the miner"),
    "wide": (5000, "few", 40,
             "the same cases with forty attribute columns: readers, the "
             "privacy step, the export check"),
    "long-stamps": (5000, "few", 2,
                    "the few-variants log with long, mostly unique "
                    "timestamps (seconds, microseconds, a zone): the "
                    "timestamp reading, and the data-quality profile with "
                    "--quality"),
}
#: Shapes whose timestamps are written long: 2025-01-06T09:00:12.345678+01:00.
LONG_STAMPS = {"long-stamps"}
DEFAULT_SHAPES = ("few-variants", "many-variants", "wide")
STAGES = ("import", "open", "filter", "check", "model", "save", "total")
#: What makes two rows the same job: compared before their times are.
WORKLOAD = ("events", "cases", "variants", "activities", "attributes",
            "clock", "quality")
FIELDS = ("shape", "state", "stage", "wall_s", "cpu_s", "peak_rss_mb",
          "events", "cases", "variants", "activities", "attributes",
          "clock", "quality", "repeat", "python", "platform", "cpus", "pm4py_ucm",
          "pm4py", "pandas", "numpy", "graphviz", "date")

#: The log's columns as the Open window would map them: case, activity,
#: timestamp, role, resource, day-first, start.
COLUMNS = ["case", "activity", "end", "role", "resource", False, "start"]
LOG_NAME = "benchmark.csv"


# ---- the synthetic log -------------------------------------------------------

def make_log(path: Path, cases: int, variety: str, width: int,
             seed: int = 266, long_stamps: bool = False) -> None:
    """Write a synthetic claims-like log, deterministic for its arguments.

    ``few``: one order for the three checks, a rare extra step, no rework
    (a handful of variants). ``many``: the checks in any order, three
    optional steps, up to three rounds of rework, two endings (hundreds).
    ``width`` adds that many case attributes, half text, half numbers.
    ``long_stamps`` writes each time to the microsecond with a zone, so
    nearly every timestamp string is a value of its own.
    """
    rng = random.Random(seed)
    many = variety == "many"
    roles = {"Register": "Clerk", "Triage": "Clerk", "Assess": "Adjuster",
             "Verify": "Adjuster", "Price": "Adjuster",
             "Request info": "Clerk", "Receive info": "Clerk",
             "Second opinion": "Expert", "Audit": "Expert",
             "Approve": "Manager", "Reject": "Manager", "Pay": "Clerk",
             "Notify": "Clerk", "Close": "Clerk"}
    people = {r: [f"{r} {i}" for i in range(1, 6)] for r in set(roles.values())}
    extra = [f"attr_{i:02d}" for i in range(width)]
    t0 = datetime(2025, 1, 6, 9, 0)

    def stamp(t):
        if not long_stamps:
            return t.strftime("%Y-%m-%d %H:%M")
        t = t.replace(second=rng.randint(0, 59),
                      microsecond=rng.randint(0, 999999))
        return t.strftime("%Y-%m-%dT%H:%M:%S.%f") + "+01:00"
    with path.open("w", newline="", encoding="utf-8") as fh:
        out = csv.writer(fh)
        out.writerow(["case", "activity", "start", "end", "role", "resource",
                      "channel", "region", "amount"] + extra)
        for c in range(cases):
            checks = ["Assess", "Verify", "Price"]
            acts = ["Register"]
            if many:
                rng.shuffle(checks)
                if rng.random() < 0.5:
                    acts.append("Triage")
                acts += checks
                for _ in range(rng.choice((0, 0, 1, 1, 2, 3))):
                    acts += ["Request info", "Receive info"]
                if rng.random() < 0.3:
                    acts.append("Second opinion")
                if rng.random() < 0.2:
                    acts.append("Audit")
            else:
                acts += checks
                if rng.random() < 0.02:
                    acts.append("Second opinion")
            if rng.random() < 0.8:
                acts += ["Approve", "Pay"]
            else:
                acts += ["Reject", "Notify"]
            acts.append("Close")
            case_attrs = [rng.choice(("Web", "Phone", "Branch")),
                          f"Region {rng.randint(1, 5)}",
                          round(rng.lognormvariate(6.5, 0.8), 2)]
            for i in range(width):
                case_attrs.append(f"v{rng.randint(1, 12)}" if i % 2 == 0
                                  else rng.randint(0, 500))
            t = t0 + timedelta(minutes=rng.randint(0, 60 * 24 * 300))
            for act in acts:
                start = t + timedelta(minutes=rng.randint(5, 600))
                end = start + timedelta(minutes=rng.randint(2, 180))
                t = end
                role = roles[act]
                out.writerow(
                    [f"CLM-{100000 + c}", act,
                     stamp(start), stamp(end), role,
                     rng.choice(people[role])] + case_attrs)


def project(clock: str):
    """The project every shape is run with: the privacy step and a variant
    filter, frequencies and times on the model, and with ``clock`` =
    ``working`` a Monday-to-Friday calendar."""
    sys.path.insert(0, str(ROOT / "web"))
    from sessions import LogRef, ProjectDoc
    config = {
        "noise_threshold": 0.2,
        "overlay_nodes": ["traversal_frequency", "sojourn_mean_time"],
        "overlay_edges": ["traversal_frequency"],
        "filter_spec": [
            ["pseudonymise", [["attributes", []], ["case_jitter", 0],
                              ["cases", True], ["resources", True],
                              ["roles", False], ["seed", 0],
                              ["time_shift", True]]],
            ["variant_ranks", [1, 300]]],
    }
    if clock == "working":
        from pm4py_ucm.util.timing import BusinessCalendar
        config["business_calendar"] = BusinessCalendar(
            week={d: "09:00-17:00" for d in range(5)}).to_dict()
        config["clock"] = "working"
    return ProjectDoc(LogRef("upload", LOG_NAME, "csv", "", list(COLUMNS)),
                      config)


# ---- measuring ---------------------------------------------------------------

def peak_rss_mb() -> float:
    """The process's peak resident memory so far, in MiB."""
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak / (1024 * 1024 if sys.platform == "darwin" else 1024)
    except ImportError:                              # Windows
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD),
                        ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        info = Counters()
        info.cb = ctypes.sizeof(Counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(
                kernel.GetCurrentProcess(), ctypes.byref(info), info.cb):
            return float("nan")
        return info.PeakWorkingSetSize / (1024 * 1024)


def worker(here: Path, repeat: int, quality: bool = False) -> None:
    """Run the stages in this (fresh) process: once cold, then ``repeat``
    times warm. One JSON object per measured stage on stdout. With
    ``quality`` the log is read with its data-quality report."""
    wall0, cpu0 = time.perf_counter(), time.process_time()
    import runpy

    import pandas as pd  # noqa: F401
    import pm4py  # noqa: F401

    import pm4py_ucm
    sys.path.insert(0, str(ROOT / "web"))
    from sessions import ProjectDoc
    from sessions.privacy import pseudonymised_bundle
    ns = runpy.run_path(str(here / "pipeline.py"), run_name="pipeline")
    ns["OUT_DIR"].mkdir(parents=True, exist_ok=True)
    doc = ProjectDoc.from_dict(json.loads(
        (here / "project.json").read_text(encoding="utf-8")))
    spec = dict(ns["FILTER_SPEC"])
    privacy = spec["pseudonymise"]
    keep: dict = {}

    def emit(state, stage, wall, cpu):
        print(json.dumps({"state": state, "stage": stage, "wall_s": wall,
                          "cpu_s": cpu, "peak_rss_mb": peak_rss_mb()}),
              flush=True)

    emit("cold", "import", time.perf_counter() - wall0,
         time.process_time() - cpu0)

    def open_():
        notes = [] if quality else None
        keep["raw"] = ns["read_log"](str(here / LOG_NAME), report=notes)
        keep["notes"] = notes

    def filter_():
        keep["log"] = ns["apply_log_filters"](keep["raw"], ns["FILTER_SPEC"])

    def check():
        keep["report"] = pm4py_ucm.export_check(keep["log"], privacy)

    def model():
        ns["run_model"](keep["log"])

    def save():
        opts = dict(privacy)
        behind = ns["apply_log_filters"](
            keep["raw"], {"pseudonymise": privacy})
        mapping = pm4py_ucm.pseudonymise(
            keep["raw"], cases=bool(opts.get("cases")),
            resources=bool(opts.get("resources")),
            roles=bool(opts.get("roles")),
            attributes=dict(opts.get("attributes") or ()),
            time_shift=bool(opts.get("time_shift")),
            case_jitter=int(opts.get("case_jitter") or 0),
            seed=int(opts.get("seed") or 0))[1]
        keep["bundle"] = pseudonymised_bundle(
            doc, behind, mapping, LOG_NAME, original_log=keep["raw"])

    steps = (("open", open_), ("filter", filter_), ("check", check),
             ("model", model), ("save", save))
    for n in range(1 + repeat):
        state = "cold" if n == 0 else "warm"
        total_wall = wall0 if n == 0 else time.perf_counter()
        total_cpu = cpu0 if n == 0 else time.process_time()
        for stage, fn in steps:
            w, c = time.perf_counter(), time.process_time()
            fn()
            emit(state, stage, time.perf_counter() - w,
                 time.process_time() - c)
        emit(state, "total", time.perf_counter() - total_wall,
             time.process_time() - total_cpu)
    raw = keep["raw"]
    order = raw.sort_values("time:timestamp", kind="stable")
    variants = order.groupby("case:concept:name", sort=False)[
        "concept:name"].agg("\x1f".join).nunique()
    core = {"case:concept:name", "concept:name", "time:timestamp",
            "start_timestamp", "org:resource", "org:role",
            "lifecycle:transition", "@@index", "@@case_index"}
    print(json.dumps({"log": {
        "events": int(len(raw)),
        "cases": int(raw["case:concept:name"].nunique()),
        "variants": int(variants),
        "activities": int(raw["concept:name"].nunique()),
        "attributes": int(len([c for c in raw.columns if c not in core])),
        "bundle_bytes": len(keep["bundle"]),
        "findings": len(keep["report"].findings)}}), flush=True)


def environment() -> dict:
    from importlib import metadata

    def version(package):
        try:
            return metadata.version(package)
        except metadata.PackageNotFoundError:
            return ""
    try:
        dot = subprocess.run(["dot", "-V"], capture_output=True, text=True)
        graphviz = (dot.stderr or dot.stdout).strip().replace(
            "dot - graphviz version ", "")
    except OSError:
        graphviz = ""
    sys.path.insert(0, str(ROOT))
    import pm4py_ucm
    return {"python": platform.python_version(),
            "platform": f"{platform.system()} {platform.machine()}",
            "cpus": os.cpu_count() or 0,
            "pm4py_ucm": pm4py_ucm.__version__, "pm4py": version("pm4py"),
            "pandas": version("pandas"), "numpy": version("numpy"),
            "graphviz": graphviz,
            "date": datetime.now().strftime("%Y-%m-%d")}


def run_shape(name: str, scale: float, repeat: int, clock: str,
              keep: Path = None, quality: bool = False) -> list:
    """Generate ``name``'s log and project, run them in a fresh process,
    and return the rows (cold, and the median of the warm passes)."""
    cases, variety, width, _about = SHAPES[name]
    cases = max(10, int(round(cases * scale)))
    sys.path.insert(0, str(ROOT / "web"))
    from sessions import generate_script
    with tempfile.TemporaryDirectory() as tmp:
        here = Path(keep) / name if keep else Path(tmp)
        here.mkdir(parents=True, exist_ok=True)
        make_log(here / LOG_NAME, cases, variety, width,
                 long_stamps=name in LONG_STAMPS)
        doc = project(clock)
        (here / "project.json").write_text(
            json.dumps(doc.to_dict()), encoding="utf-8")
        (here / "pipeline.py").write_text(generate_script(
            doc, out_dir=str(here / "out"), include_scenarios=False,
            include_family=False, include_dashboards=False),
            encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--worker",
             str(here), "--repeat", str(repeat)]
            + (["--quality"] if quality else []),
            capture_output=True, text=True, encoding="utf-8", cwd=str(here),
            env=dict(os.environ, PYTHONPATH=str(ROOT),
                     PYTHONIOENCODING="utf-8"))
    if proc.returncode != 0:
        raise RuntimeError(f"{name}: the run failed\n{proc.stderr[-3000:]}")
    measured, log = [], {}
    for line in proc.stdout.splitlines():
        if not line.startswith("{"):
            continue
        item = json.loads(line)
        if "log" in item:
            log = item["log"]
        else:
            measured.append(item)
    rows = []
    for state in ("cold", "warm"):
        for stage in STAGES:
            got = [m for m in measured
                   if m["state"] == state and m["stage"] == stage]
            if not got:
                continue
            rows.append({
                "shape": name, "state": state, "stage": stage,
                "wall_s": round(statistics.median(
                    m["wall_s"] for m in got), 3),
                "cpu_s": round(statistics.median(
                    m["cpu_s"] for m in got), 3),
                "peak_rss_mb": round(max(
                    m["peak_rss_mb"] for m in got), 1),
                "repeat": len(got), "clock": clock,
                "quality": "on" if quality else "off",
                **{k: log.get(k, "") for k in (
                    "events", "cases", "variants", "activities",
                    "attributes")}})
    return rows


# ---- reporting ---------------------------------------------------------------

def write_csv(path: Path, rows: list) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        out = csv.DictWriter(fh, fieldnames=FIELDS)
        out.writeheader()
        out.writerows(rows)


def read_csv(path: Path) -> list:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def table(rows: list) -> str:
    """The totals and the stages, one line per shape and state."""
    lines = []
    by = {}
    for r in rows:
        by.setdefault((r["shape"], r["state"]), {})[r["stage"]] = r
    head = (f"{'shape':<15}{'state':<6}" + "".join(
        f"{s:>8}" for s in STAGES) + f"{'peak MiB':>10}")
    lines.append(head)
    for (shape, state), stages in by.items():
        any_row = next(iter(stages.values()))
        if state == "cold":
            lines.append(
                f"  {shape}: {int(any_row['events']):,} events, "
                f"{int(any_row['cases']):,} cases, "
                f"{int(any_row['variants']):,} variants, "
                f"{any_row['attributes']} attributes")
        cells = "".join(
            f"{float(stages[s]['wall_s']):>8.2f}" if s in stages
            else f"{'':>8}" for s in STAGES)
        peak = max(float(r["peak_rss_mb"]) for r in stages.values())
        lines.append(f"{shape:<15}{state:<6}{cells}{peak:>10.0f}")
    return "\n".join(lines)


def compare(rows: list, baseline: list, max_ratio: float = None):
    """``(text, worst)``: each row against the baseline's row of the same
    shape, state and stage, as ratios (1.00 = the same; 2.00 = twice the
    time or the memory). Stages under 50 ms in both are left out: their
    ratio is noise. A row whose log is not the baseline's (another
    ``--scale``, another clock) is shown as a different workload and
    counts for nothing: twice the cases is not a slowdown."""
    base = {(b["shape"], b["state"], b["stage"]): b for b in baseline}
    unlike = set()
    lines = [f"{'shape':<15}{'state':<6}{'stage':<8}{'wall s':>9}"
             f"{'was':>9}{'ratio':>7}{'cpu':>7}{'memory':>8}"]
    worst = 0.0
    for r in rows:
        b = base.get((r["shape"], r["state"], r["stage"]))
        if b is None:
            continue
        now, was = float(r["wall_s"]), float(b["wall_s"])
        if max(now, was) < 0.05:
            continue

        def ratio(key):
            x, y = float(r[key]), float(b[key])
            return x / y if y > 0 else float("nan")
        wall = ratio("wall_s")
        flag = ""
        other = [k for k in WORKLOAD
                 if k in r and k in b and str(r[k]) != str(b[k])]
        if other:
            unlike.add((r["shape"], ", ".join(
                f"{k} {b[k]} -> {r[k]}" for k in other)))
            flag = "  (different workload: not compared)"
        elif r["stage"] != "import":
            worst = max(worst, wall)
            if max_ratio and wall > max_ratio:
                flag = "  <-- slower"
        lines.append(
            f"{r['shape']:<15}{r['state']:<6}{r['stage']:<8}{now:>9.2f}"
            f"{was:>9.2f}{wall:>7.2f}{ratio('cpu_s'):>7.2f}"
            f"{ratio('peak_rss_mb'):>8.2f}{flag}")
    for shape, what in sorted(unlike):
        lines.append("")
        lines.append(
            f"{shape}: not the baseline's workload ({what}). Its ratios "
            "compare two different jobs and are left out of --max-ratio; "
            "run both with the same --scale and --clock.")
    differs = [k for k in ("platform", "python", "pm4py", "pandas", "cpus")
               if rows and baseline and str(rows[0].get(k)) != str(
                   baseline[0].get(k))]
    if differs:
        lines.append("")
        lines.append(
            "Not the same environment as the baseline ("
            + ", ".join(f"{k}: {baseline[0].get(k)} -> {rows[0].get(k)}"
                        for k in differs)
            + "): the ratios compare machines or versions, not the code.")
    return "\n".join(lines), worst


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Time a whole analysis on synthetic logs of several "
                    "shapes (see the module's docstring).")
    ap.add_argument("--shapes", nargs="+", default=list(DEFAULT_SHAPES),
                    choices=sorted(SHAPES), metavar="SHAPE",
                    help="shapes to run (default: %(default)s)")
    ap.add_argument("--scale", type=float, default=1.0,
                    help="multiply every shape's number of cases")
    ap.add_argument("--repeat", type=int, default=3,
                    help="warm passes per shape; their median is reported "
                         "(default: %(default)s)")
    ap.add_argument("--clock", choices=("wall", "working"), default="wall",
                    help="measure durations around the clock, or on a "
                         "Monday-to-Friday calendar")
    ap.add_argument("--out", default="benchmark.csv",
                    help="where to write the rows (default: %(default)s)")
    ap.add_argument("--baseline", help="a CSV from an earlier run on this "
                                       "machine: print each row's ratio to it")
    ap.add_argument("--max-ratio", type=float,
                    help="with --baseline: exit 1 when a stage's wall time "
                         "is more than this many times the baseline's")
    ap.add_argument("--quality", action="store_true",
                    help="read the log with its data-quality report, as "
                         "the app does (timed in the open stage)")
    ap.add_argument("--keep", help="keep each shape's log, project and "
                                   "outputs in this folder")
    ap.add_argument("--list", action="store_true",
                    help="list the shapes and exit")
    ap.add_argument("--worker", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.worker:
        worker(Path(args.worker), args.repeat, args.quality)
        return 0
    if args.list:
        for name, (cases, variety, width, about) in SHAPES.items():
            star = "*" if name in DEFAULT_SHAPES else " "
            print(f"{star} {name:<15}{cases:>7,} cases, {variety} variants, "
                  f"{width} extra attributes: {about}")
        print("(* run by default)")
        return 0
    env = environment()
    rows = []
    for name in args.shapes:
        print(f"[benchmark] {name} ...", file=sys.stderr, flush=True)
        rows += [{**r, **env} for r in run_shape(
            name, args.scale, max(0, args.repeat), args.clock, args.keep,
            args.quality)]
    write_csv(Path(args.out), rows)
    print(table(rows))
    print(f"\nWall seconds per stage; {args.out} has CPU time, memory and "
          f"the versions ({env['platform']}, Python {env['python']}, "
          f"PM4Py {env['pm4py']}, pandas {env['pandas']}).")
    if args.baseline:
        text, worst = compare(rows, read_csv(Path(args.baseline)),
                              args.max_ratio)
        print(f"\nAgainst {args.baseline}:\n{text}")
        if args.max_ratio and worst > args.max_ratio:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
