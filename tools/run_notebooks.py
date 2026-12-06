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
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"


#: A local absolute path in an output (a warning's file name, a traceback):
#: a Windows user folder, or a Unix home.
LOCAL_PATH = re.compile(
    r"[A-Za-z]:(?:\\\\|\\|/)Users(?:\\\\|\\|/)[^\\/\"\s]+"
    r"|/(?:home|Users)/[^/\"\s]+")


def scrub(path: Path) -> int:
    """Replace local absolute paths in the notebook's outputs: this checkout
    becomes ``<repo>``, any other user folder ``~``. Returns how many were
    replaced. The outputs are committed and published; a user name or a
    machine's layout has no place in them."""
    nb = json.loads(path.read_text(encoding="utf-8"))
    roots = sorted({str(ROOT), str(ROOT).replace("\\", "\\\\"),
                    ROOT.as_posix()}, key=len, reverse=True)
    n = 0

    def clean(text: str) -> str:
        nonlocal n
        for r in roots:
            if r in text:
                n += text.count(r)
                text = text.replace(r, "<repo>")
        text, k = LOCAL_PATH.subn("~", text)
        n += k
        return text

    for cell in nb.get("cells", []):
        for out in cell.get("outputs", []) or []:
            for key in ("text", "traceback"):
                if key in out:
                    v = out[key]
                    out[key] = ([clean(x) for x in v] if isinstance(v, list)
                                else clean(v))
            for mime, v in (out.get("data") or {}).items():
                if mime.startswith("text/"):
                    out["data"][mime] = ([clean(x) for x in v]
                                         if isinstance(v, list) else clean(v))
    if n:
        path.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    return n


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
        if not check:
            scrub(path)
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
    ap.add_argument("--scrub-only", action="store_true",
                    help="only remove local paths from the committed "
                         "outputs; run nothing")
    ap.add_argument("--timeout", type=int, default=1800,
                    help="seconds per cell (default 1800)")
    args = ap.parse_args(argv)
    books = [p for p in sorted(DEMO.glob("*.ipynb"))
             if not p.name.startswith(".")
             and (not args.only or any(o in p.name for o in args.only))]
    if not books:
        print("no notebook matches")
        return 1
    if args.scrub_only:
        for p in books:
            print(f"{p.name}: {scrub(p)} local path(s) removed")
        return 0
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
