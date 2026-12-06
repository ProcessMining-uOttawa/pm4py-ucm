"""Execute every demo notebook against this checkout, in place.

    python tools/run_notebooks.py            # all of demo/*.ipynb
    python tools/run_notebooks.py costs      # names containing "costs"
    python tools/run_notebooks.py --check    # run copies; leave demo/ as is

The release gate (``.claude/skills/release/SKILL.md``): the notebooks are
committed with their outputs, so they must still run on the code being
released. Each one runs from ``demo/`` with this checkout first on the
import path (an editable install of another checkout would otherwise win),
and is written back with its fresh outputs unless ``--check``. Exits 1 if
any notebook fails, naming it and the error. Needs ``nbconvert`` and the
Graphviz ``dot`` binary.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"


def run(path: Path, check: bool, timeout: int) -> tuple[bool, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    target = path
    if check:
        target = DEMO / f".check_{path.name}"
        target.write_bytes(path.read_bytes())
    cmd = [sys.executable, "-m", "jupyter", "nbconvert", "--to", "notebook",
           "--execute", "--inplace",
           f"--ExecutePreprocessor.timeout={timeout}", target.name]
    try:
        proc = subprocess.run(cmd, cwd=DEMO, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
    finally:
        if check:
            target.unlink(missing_ok=True)
    if proc.returncode == 0:
        return True, ""
    err = [ln for ln in proc.stderr.splitlines()
           if "Error" in ln or "error" in ln]
    return False, (err[-1] if err else proc.stderr[-400:]).strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("only", nargs="*", help="run notebooks whose name "
                    "contains one of these")
    ap.add_argument("--check", action="store_true",
                    help="run copies and leave the committed notebooks as "
                         "they are")
    ap.add_argument("--timeout", type=int, default=1800,
                    help="seconds per cell (default 1800)")
    args = ap.parse_args(argv)
    books = [p for p in sorted(DEMO.glob("*.ipynb"))
             if not p.name.startswith(".")
             and (not args.only or any(o in p.name for o in args.only))]
    if not books:
        print("no notebook matches")
        return 1
    failed = []
    for p in books:
        t0 = time.time()
        ok, err = run(p, args.check, args.timeout)
        print(f"{'ok  ' if ok else 'FAIL'} {p.name} ({time.time() - t0:.0f} s)"
              + (f"\n     {err}" if err else ""), flush=True)
        if not ok:
            failed.append(p.name)
    print(f"\n{len(books) - len(failed)} of {len(books)} notebooks ran"
          + (f"; failed: {', '.join(failed)}" if failed else "."))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
