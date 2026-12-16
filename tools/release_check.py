"""Is this tree ready to cut a release?

    python tools/release_check.py            # report
    python tools/release_check.py 0.8.3      # report, checked against a target

Reports the state of everything a release has to get right, in one place, so
the cut starts from a green board instead of from memory. Every check here
either passed silently for a dozen releases or cost real time when it failed:

* the three version sites agreeing (a test enforces this; shown for context);
* the changelog carrying an ``[Unreleased]`` section with something in it;
* the tag not already existing, compared by **version** order — a lexical
  sort puts ``v0.7.10`` before ``v0.7.5`` and would say the tag is free when
  it is not;
* the tag's commit containing ``.github/workflows/publish.yml``, without which
  the release-triggered run is created *silently not at all*;
* a clean tree on ``main``, so the tag lands on what was reviewed;
* the static security scan (``bandit -r pm4py_ucm web -ll``) reporting no
  medium- or high-severity finding, so every release carries the scan the
  README documents instead of relying on someone remembering it;
* ``ruff check`` (pyflakes and syntax errors, ``[tool.ruff]`` in
  pyproject.toml) and ``mypy`` on the library (``[tool.mypy]``) reporting
  nothing. They run here, at release, not in CI on every pull request
  (the maintainer's choice: CI is slow enough).

It does not run the test suite — that is the slow part and CI does it — and it
does not touch anything. Exit code 0 means ready.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OK, WARN, BAD = "ok  ", "warn", "FAIL"


def sh(*args: str) -> str:
    try:
        return subprocess.run(args, cwd=ROOT, capture_output=True,
                              text=True, check=False).stdout.strip()
    except OSError:
        return ""


def version_sites() -> dict:
    out = {}
    for path, pattern in (
        ("pyproject.toml", r'^version\s*=\s*"([^"]+)"'),
        ("pm4py_ucm/__init__.py", r'^__version__\s*=\s*"([^"]+)"'),
        ("web/sessions/codegen.py", r'^GENERATOR_VERSION\s*=\s*"([^"]+)"'),
    ):
        text = (ROOT / path).read_text(encoding="utf-8")
        m = re.search(pattern, text, re.M)
        out[path] = m.group(1) if m else None
    return out


def version_key(tag: str):
    """Sort key in version order, pre-releases included: ``a`` < ``b`` <
    ``rc`` < the release (``v0.10.0a4`` < ``v0.10.0rc2`` < ``v0.10.0``),
    and ``v0.7.10`` after ``v0.7.5``. A tag that is not a version sorts
    first."""
    m = re.match(r"v?(\d+(?:\.\d+)*)(?:(a|b|rc)(\d+))?$", tag.strip())
    if not m:
        return ((-1,), -1, 0)
    nums = tuple(int(p) for p in m.group(1).split("."))
    stage = {"a": 0, "b": 1, "rc": 2}.get(m.group(2) or "", 3)
    return (nums, stage, int(m.group(3) or 0))


def bandit_scan() -> tuple:
    """Run the documented scan and summarise it as a (status, detail) row.

    Medium/high findings fail the gate; a missing ``bandit`` is a warning
    (``pip install -e .[dev]``) rather than a failure, so the tool still
    reports on a machine without the dev extras. Low findings are the
    accepted baseline the README describes and are only counted."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "bandit", "-r", "pm4py_ucm", "web",
             "-q", "-f", "json"],
            capture_output=True, text=True, cwd=ROOT)
    except OSError as exc:  # pragma: no cover - no python?
        return WARN, f"could not run bandit: {exc}"
    if "No module named bandit" in proc.stderr:
        return WARN, "bandit not installed — pip install -e .[dev]"
    try:
        import json
        results = json.loads(proc.stdout).get("results", [])
    except ValueError:
        return BAD, "bandit produced no report: " + proc.stderr.strip()[-200:]
    by_sev = {}
    for r in results:
        by_sev[r["issue_severity"]] = by_sev.get(r["issue_severity"], 0) + 1
    serious = [r for r in results
               if r["issue_severity"] in ("MEDIUM", "HIGH")]
    low = by_sev.get("LOW", 0)
    if serious:
        where = "; ".join(
            f"{r['test_id']} {Path(r['filename']).as_posix()}:{r['line_number']}"
            for r in serious[:5])
        return BAD, (f"{len(serious)} medium/high finding(s): {where}"
                     + (" …" if len(serious) > 5 else ""))
    return OK, f"no medium/high finding ({low} low, the accepted baseline)"


def _tool_missing(proc, module: str) -> bool:
    return f"No module named {module}" in (proc.stderr or "")


def ruff_check() -> tuple:
    """``ruff check .`` with the project's rules: unused or undefined names,
    redefinitions, syntax. Any finding fails the gate."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "ruff", "check", ".", "--no-cache",
             "--output-format", "concise", "--quiet"],
            capture_output=True, text=True, cwd=ROOT)
    except OSError as exc:  # pragma: no cover
        return WARN, f"could not run ruff: {exc}"
    if _tool_missing(proc, "ruff"):
        return WARN, "ruff not installed — pip install -e .[dev]"
    findings = [l for l in proc.stdout.splitlines() if l.strip()]
    if proc.returncode == 0:
        return OK, "no finding"
    head = "; ".join(findings[:3])
    return BAD, (f"{len(findings)} finding(s): {head}"
                 + (" …" if len(findings) > 3 else ""))


def mypy_check() -> tuple:
    """``mypy`` on the library (``[tool.mypy]`` in pyproject.toml). Any
    error fails the gate."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "mypy", "--no-error-summary"],
            capture_output=True, text=True, cwd=ROOT)
    except OSError as exc:  # pragma: no cover
        return WARN, f"could not run mypy: {exc}"
    if _tool_missing(proc, "mypy"):
        return WARN, "mypy not installed — pip install -e .[dev]"
    errors = [l for l in proc.stdout.splitlines() if ": error:" in l]
    if proc.returncode == 0 and not errors:
        return OK, "no error in pm4py_ucm"
    head = "; ".join(e.split(": error:")[0] for e in errors[:3])
    return BAD, (f"{len(errors)} error(s): {head}"
                 + (" …" if len(errors) > 3 else "")
                 + ("" if errors else " " + proc.stderr.strip()[-200:]))


def main() -> int:
    target = sys.argv[1] if len(sys.argv) > 1 else None
    rows, ready = [], True

    # --- version sites -------------------------------------------------
    sites = version_sites()
    versions = set(sites.values())
    if len(versions) == 1 and None not in versions:
        current = versions.pop()
        rows.append((OK, "version sites", f"all three at {current}"))
    else:
        current = None
        ready = False
        rows.append((BAD, "version sites", f"disagree: {sites}"))

    if target and current and target != current:
        ready = False
        rows.append((BAD, "target version",
                     f"asked for {target}, sites say {current} — bump first"))
    elif target:
        rows.append((OK, "target version", f"{target} matches the sites"))

    # --- changelog -----------------------------------------------------
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    if "## [Unreleased]" not in changelog:
        ready = False
        rows.append((BAD, "changelog", "no [Unreleased] section"))
    else:
        after = changelog.split("## [Unreleased]", 1)[1]
        body = after.split("\n## ", 1)[0].strip()
        if body:
            rows.append((OK, "changelog",
                         f"[Unreleased] has {len(body.splitlines())} lines to "
                         f"retitle"))
        else:
            rows.append((WARN, "changelog",
                         "[Unreleased] is empty — nothing to release?"))
        if current and f"## [{current}]" in changelog:
            rows.append((WARN, "changelog",
                         f"[{current}] already dated — already cut?"))

    # --- git state ------------------------------------------------------
    branch = sh("git", "rev-parse", "--abbrev-ref", "HEAD")
    rows.append((OK if branch == "main" else WARN, "branch",
                 branch or "unknown"))
    dirty = sh("git", "status", "--porcelain")
    if dirty:
        ready = False
        rows.append((BAD, "working tree",
                     f"{len(dirty.splitlines())} uncommitted change(s)"))
    else:
        rows.append((OK, "working tree", "clean"))

    # --- the tag --------------------------------------------------------
    remote = sh("git", "ls-remote", "--tags", "origin")
    tags = sorted({re.sub(r".*refs/tags/", "", l).replace("^{}", "")
                   for l in remote.splitlines() if "refs/tags/" in l},
                  key=version_key)
    latest = tags[-1] if tags else "(none)"
    rows.append((OK, "latest tag", f"{latest}   (version-sorted, not lexical)"))
    if current:
        want = f"v{current}"
        if want in tags:
            ready = False
            rows.append((BAD, "tag free", f"{want} already exists"))
        else:
            rows.append((OK, "tag free", f"{want} is available"))

    # --- the static security scan ---------------------------------------
    status, detail = bandit_scan()
    if status == BAD:
        ready = False
    rows.append((status, "bandit", detail))
    # The suite's own check of this tool skips the two (they belong to the
    # release, not to every CI run); a release never sets this.
    skip_static = os.environ.get("PM4PY_UCM_RELEASE_CHECK_SKIP_STATIC") == "1"
    for key, check in (("ruff", ruff_check), ("mypy", mypy_check)):
        status, detail = ((WARN, "skipped (PM4PY_UCM_RELEASE_CHECK_SKIP_STATIC)")
                          if skip_static else check())
        if status == BAD:
            ready = False
        rows.append((status, key, detail))

    # --- the publish workflow must be in the tagged commit --------------
    wf = sh("git", "show", "HEAD:.github/workflows/publish.yml")
    if wf:
        rows.append((OK, "publish.yml", "present at HEAD"))
    else:
        ready = False
        rows.append((BAD, "publish.yml",
                     "absent at HEAD — the release run is created silently "
                     "not at all"))

    width = max(len(k) for _, k, _ in rows)
    print()
    for status, key, detail in rows:
        print(f"  [{status}] {key:<{width}}  {detail}")
    print()
    print("READY to cut" if ready else "NOT ready — fix the FAILs above")
    print("(the drift guards live in tests/test_release_consistency.py; "
          "run the suite too)")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
