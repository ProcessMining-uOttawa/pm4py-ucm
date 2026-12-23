# SPDX-License-Identifier: AGPL-3.0-only
#
# The receipt check (RECEIPT_SCRIPT, RECEIPT_TRANSITIONS, RECEIPT_LABELS)
# adapts PM4Py's test_receipt_imf_is_independent_of_hash_seed, PM4Py
# 2.7.23.17 (git commit 035cf45457d4b6f66d0324111a2350a6fd52ae06),
# tests/inductive_test.py, by Process Intelligence Solutions GmbH, distributed
# under the GNU Affero General Public License version 3. Adapted on
# 2026-12-16 to call pm4py-ucm's fast miner. See THIRD_PARTY_NOTICES.md.
"""Check the fast inductive miner against PM4Py's on large logs.

    python tools/fast_miner_check.py --pm4py-tests PATH/TO/pm4py/tests
    python tools/fast_miner_check.py LOG.xes.gz LOG.csv ... --out results.csv
    python tools/fast_miner_check.py --pm4py-tests PATH --seeds 0 5

Opt-in, like ``tools/benchmark.py``: the suite's ``tests/test_fast_inductive.py``
covers small logs; this covers the large ones, which are not in the
repository.

**What it checks.** For every log and every setting (noise 0, noise 0.2,
noise 0.2 without fall-throughs: the three settings of PM4Py's own
hash-seed test), ``pm4py.discover_process_tree_inductive`` and
``pm4py_ucm``'s fast miner must return the same ordered process tree. It
prints and writes one row per log and setting: size, both times, the
speed-up, ``same``, and a short hash of the tree. The exit status is 1 if any
tree differs.

**PM4Py's test logs.** ``--pm4py-tests`` takes the ``tests`` folder of a
PM4Py checkout (``git clone --depth 1 --branch release --filter=blob:none
--sparse https://github.com/process-intelligence-solutions/pm4py`` then
``git sparse-checkout set tests``): every XES log in ``input_data`` and
``compressed_input_data`` is compared. With it, PM4Py's own
``test_receipt_imf_is_independent_of_hash_seed`` is replayed on the fast
miner too: same trees under each ``--seeds`` value, and PM4Py's expected
transition counts (74, 69, 38) once the trees are converted to Petri nets.

**Seeds.** ``--seeds`` reruns the whole comparison in a fresh process per
``PYTHONHASHSEED`` value and checks that the tree hashes agree.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SETTINGS = [
    ("noise 0", dict(noise_threshold=0.0)),
    ("noise 0.2", dict(noise_threshold=0.2)),
    ("noise 0.2, no fall-throughs",
     dict(noise_threshold=0.2, disable_fallthroughs=True)),
]
RECEIPT_TRANSITIONS = [74, 69, 38]
RECEIPT_LABELS = (
    "T11 Create document X request unlicensed",
    "T12 Check document X request unlicensed",
    "T13 Adjust document X request unlicensed",
    "T14 Determine document X request unlicensed",
)


def signature(tree):
    return (str(tree.operator), tree.label,
            tuple(signature(c) for c in tree.children))


def tree_hash(tree) -> str:
    return hashlib.sha256(repr(signature(tree)).encode()).hexdigest()[:12]


def pm4py_test_logs(tests_dir: Path) -> list:
    logs = []
    for sub in ("input_data", "compressed_input_data"):
        folder = tests_dir / sub
        if folder.is_dir():
            logs += sorted(p for p in folder.iterdir()
                           if p.name.endswith((".xes", ".xes.gz")))
    return logs


def read_log(path: Path):
    import pandas as pd
    import pm4py
    if path.suffix == ".csv":
        df = pd.read_csv(path)
        return pm4py.format_dataframe(df)
    return pm4py.read_xes(str(path), show_progress_bar=False)


def compare(paths: list, out_rows: list) -> bool:
    import pm4py
    from pm4py.util.compression import util as comut
    from pm4py_ucm.algo.discovery.inductive_fast import algorithm as fast
    if not fast.is_supported():
        print(f"Cannot benchmark PM4Py {fast.pm4py_version()}: fast would fall back to stock.")
        return False
    all_same = True
    for path in paths:
        try:
            log = read_log(path)
            uvcl = comut.get_variants(comut.project_univariate(log))
        except Exception as exc:  # a log PM4Py itself cannot mine
            print(f"{path.name}: skipped ({type(exc).__name__}: {exc})",
                  flush=True)
            continue
        size = dict(events=len(log), variants=len(uvcl),
                    activities=len(comut.get_alphabet(uvcl)))
        for label, kwargs in SETTINGS:
            t0 = time.perf_counter()
            try:
                want = pm4py.discover_process_tree_inductive(log, **kwargs)
            except Exception as exc:  # PM4Py itself cannot mine this log
                print(f"{path.name},{label}: skipped, PM4Py fails "
                      f"({type(exc).__name__}: {exc})", flush=True)
                continue
            t1 = time.perf_counter()
            got = fast.discover_process_tree_inductive(log, **kwargs)
            t2 = time.perf_counter()
            same = signature(got) == signature(want)
            all_same &= same
            row = dict(log=path.name, setting=label, **size,
                       stock_s=round(t1 - t0, 3), fast_s=round(t2 - t1, 3),
                       speedup=round((t1 - t0) / max(t2 - t1, 1e-9), 2),
                       same=same, tree=tree_hash(want))
            out_rows.append(row)
            print(",".join(str(v) for v in row.values()), flush=True)
    return all_same and bool(out_rows)


RECEIPT_SCRIPT = """
import json, sys, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, sys.argv[2])
import pm4py
from pm4py.objects.conversion.process_tree import converter
from pm4py_ucm.algo.discovery.inductive_fast import algorithm as fast
log = pm4py.read_xes(sys.argv[1], show_progress_bar=False)
out = []
for threshold, disabled in [(0.0, False), (0.2, False), (0.2, True)]:
    tree = fast.discover_process_tree_inductive(
        log, noise_threshold=threshold, disable_fallthroughs=disabled)
    net, _, _ = converter.apply(tree)
    out.append({"tree": str(tree), "transitions": len(net.transitions),
                "labels": sorted(t.label for t in net.transitions
                                 if t.label is not None)})
print(json.dumps(out))
"""


def receipt_check(tests_dir: Path, seeds: list) -> bool:
    receipt = tests_dir / "input_data" / "receipt.xes"
    if not receipt.is_file():
        print("receipt.xes not found: PM4Py's hash-seed test skipped")
        return True
    models = []
    for seed in seeds:
        result = subprocess.run(
            [sys.executable, "-c", RECEIPT_SCRIPT, str(receipt), str(ROOT)],
            env={**os.environ, "PYTHONHASHSEED": str(seed)},
            capture_output=True, text=True, check=True, timeout=600)
        models.append(json.loads(result.stdout.strip().splitlines()[-1]))
    ok = all(m == models[0] for m in models)
    ok &= [m["transitions"] for m in models[0]] == RECEIPT_TRANSITIONS
    ok &= all(label in m["labels"] for m in models[0]
              for label in RECEIPT_LABELS)
    print(f"PM4Py's receipt hash-seed test on the fast miner "
          f"(seeds {seeds}): {'passed' if ok else 'FAILED'}", flush=True)
    return ok


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("logs", nargs="*", type=Path)
    parser.add_argument("--pm4py-tests", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--seeds", nargs="*", type=int, default=[])
    parser.add_argument("--_child", action="store_true",
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    warnings.filterwarnings("ignore")

    paths = list(args.logs)
    if args.pm4py_tests:
        paths += pm4py_test_logs(args.pm4py_tests)
    if not paths:
        parser.error("no log: give paths or --pm4py-tests")

    if any(not p.is_file() for p in paths):
        parser.error("one or more log paths do not exist")
    if len({p.name for p in paths}) != len(paths):
        parser.error("log basenames must be unique for cross-seed comparisons")
    if args.pm4py_tests and not pm4py_test_logs(args.pm4py_tests):
        parser.error("no PM4Py test logs found")
    if args.seeds and not args._child:
        hashes = {}
        ok = True
        for seed in args.seeds:
            out = Path(f"fast_miner_check_seed{seed}.csv").resolve()
            cmd = [sys.executable, __file__, *map(str, args.logs),
                   "--out", str(out), "--_child"]
            if args.pm4py_tests:
                cmd += ["--pm4py-tests", str(args.pm4py_tests)]
            print(f"== PYTHONHASHSEED={seed}", flush=True)
            proc = subprocess.run(
                cmd, env={**os.environ, "PYTHONHASHSEED": str(seed)})
            if proc.returncode != 0:
                return 1
            with open(out, newline="", encoding="utf-8") as f:
                hashes[seed] = {(r["log"], r["setting"]): r["tree"]
                                for r in csv.DictReader(f)}
        first = hashes[args.seeds[0]]
        stable = all(h == first for h in hashes.values())
        print(f"trees identical across seeds {args.seeds}: {stable}")
        if args.pm4py_tests:
            ok &= receipt_check(args.pm4py_tests, args.seeds)
        return 0 if ok and stable else 1

    import pm4py
    print(f"pm4py {pm4py.__version__}, PYTHONHASHSEED="
          f"{os.environ.get('PYTHONHASHSEED', '(random)')}", flush=True)
    print("log,setting,events,variants,activities,stock_s,fast_s,speedup,"
          "same,tree", flush=True)
    rows: list = []
    ok = compare(paths, rows)
    if len(rows) != len(paths) * len(SETTINGS):
        print(f"Compared {len(rows)} of {len(paths) * len(SETTINGS)} requested settings.")
        # Reject partial explicit checks. The upstream corpus includes
        # malformed fixtures, so count and report its skips separately.
        explicit = {path.name for path in args.logs}
        ok &= sum(r["log"] in explicit for r in rows) == len(explicit) * len(SETTINGS)
    if args.out and rows:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    if args.pm4py_tests and not args._child:
        ok &= receipt_check(args.pm4py_tests, [0, 5])
    print("all compared trees identical" if ok else "comparison failed", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
