#!/usr/bin/env python
"""Regenerate ``tests/README.md`` — a per-file map of the test suite.

The table's three data columns come from three sources that stay in sync
with the code by construction:

* **Tests** — the number of items pytest *collects* from each file
  (parametrised cases counted individually), via ``pytest --collect-only``.
  So the totals here always match ``pytest``.
* **Purpose** — the first sentence of each test module's docstring, read
  with :mod:`ast` (no import, so this runs even without the test
  dependencies installed for collection to succeed).
* **Area** — a small curated grouping below. A new ``test_*.py`` with no
  entry lands under *Other*, which is the cue to add it here.

Usage::

    python tests/gen_readme.py         # rewrites tests/README.md
    python tests/gen_readme.py --check  # exit 1 if it would change

Run it after adding or removing tests; CI does not enforce it, so it is a
maintenance convenience, not a gate.
"""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
README = TESTS_DIR / "README.md"

#: File -> area. Order here is the order sections appear in the README.
AREAS: dict[str, list[str]] = {
    "Object model & jUCMNav I/O": [
        "test_obj.py",
        "test_validate.py",
        "test_export_import.py",
        "test_stub_bindings.py",
        "test_name_wrap.py",
    ],
    "Discovery & conversion": [
        "test_conversion.py",
        "test_decomposition.py",
        "test_choice_signature.py",
        "test_boolean_detection.py",
        "test_numeric_string_typing.py",
        "test_expression_minimizer.py",
    ],
    "Resources & performers": [
        "test_resources.py",
    ],
    "Scenario synthesis": [
        "test_scenario_synthesis.py",
    ],
    "Scenario simulation & coverage": [
        "test_scenario_traversal.py",
        "test_scenario_coverage.py",
    ],
    "Model families": [
        "test_family.py",
        "test_family_stats.py",
        "test_partition_advisor.py",
    ],
    "Performance & metrics": [
        "test_performance.py",
        "test_traversal.py",
        "test_metric_validation.py",
    ],
    "Cost screening & log reduction": [
        "test_complexity.py",
        "test_replay_budget.py",
        "test_quick_reductions.py",
    ],
    "Log import & filtering": [
        "test_csv_timestamp_mapping.py",
        "test_upload_edge_cases.py",
        "test_xes_gz_upload.py",
        "test_variant_log_filter.py",
    ],
    "BPMN 2.0 export": [
        "test_bpmn_export.py",
    ],
    "Layout": [
        "test_layout.py",
        "test_graphviz_layout.py",
        "test_routing_points.py",
    ],
    "Visualization": [
        "test_visualization.py",
        "test_ucm_svg.py",
        "test_svg_viewer_scroll.py",
        "test_heatmap.py",
    ],
    "Dashboards": [
        "test_dashboards.py",
        "test_dashboard_suggestions.py",
    ],
    "Sessions (save / share / resume)": [
        "test_sessions.py",
        "test_sessions_registry.py",
        "test_sessions_codegen.py",
    ],
    "Browser journeys": [
        "browser/test_journeys_playwright.py",
        "browser/test_journeys_safari.py",
    ],
    "Progress / infrastructure": [
        "test_progress.py",
        "test_release_consistency.py",
        "test_architecture_layers.py",
        "test_docs_pages.py",
    ],
}


def _area_of(filename: str) -> str:
    for area, files in AREAS.items():
        if filename in files:
            return area
    return "Other"


def collect_counts() -> Counter[str]:
    """``{filename: n_collected}`` from ``pytest --collect-only``."""
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(TESTS_DIR),
         "--collect-only", "-q"],
        capture_output=True, text=True,
    )
    if proc.returncode not in (0, 5):  # 5 = no tests collected
        sys.stderr.write(proc.stdout + proc.stderr)
        raise SystemExit(
            f"pytest --collect-only failed (exit {proc.returncode}); "
            "install the test dependencies (`pip install -e .[dev]`)."
        )
    counts: Counter[str] = Counter()
    for line in proc.stdout.splitlines():
        m = re.match(r"(?:.*?/)?((?:[\w-]+/)*test_[\w-]+\.py)::", line.strip().replace("\\", "/"))
        if m:
            counts[m.group(1)] += 1
    if not counts:
        raise SystemExit("no tests collected — is pytest finding the suite?")
    return counts


def first_sentence(path: Path) -> str:
    """The first sentence of a module's docstring, whitespace-collapsed."""
    doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8")))
    if not doc:
        return "_(no module docstring)_"
    flat = " ".join(doc.strip().split())
    # Drop reStructuredText inline-role prefixes (``:mod:`x``` -> ```x```)
    # so the sentence reads as plain Markdown.
    flat = re.sub(r":[a-z]+:(?=`)", "", flat)
    m = re.search(r"\.(?:\s|$)", flat)
    sentence = flat[: m.end()].strip() if m else flat
    return sentence.rstrip(".") + "."


def build_markdown(counts: Counter[str]) -> str:
    files = sorted(counts)
    total = sum(counts.values())

    # Group by area, preserving the AREAS order, then Other last.
    order = list(AREAS) + ["Other"]
    by_area: dict[str, list[str]] = {a: [] for a in order}
    for f in files:
        by_area[_area_of(f)].append(f)

    lines = [
        "# Test suite",
        "",
        f"**{total} tests** across **{len(files)} modules**, grouped by area "
        "below. Counts are pytest-collected items (parametrised cases counted "
        "individually), so they match `pytest` exactly.",
        "",
        "> Regenerate this file with `python tests/gen_readme.py` after adding "
        "or removing tests. Purposes are the first sentence of each module's "
        "docstring; edit the docstring, not this table.",
        "",
        "| Area | Module | Purpose | Tests |",
        "| --- | --- | --- | ---: |",
    ]

    for area in order:
        area_files = by_area[area]
        if not area_files:
            continue
        subtotal = sum(counts[f] for f in area_files)
        first = True
        for f in area_files:
            area_cell = f"**{area}**" if first else ""
            purpose = first_sentence(TESTS_DIR / f).replace("|", "\\|")
            lines.append(
                f"| {area_cell} | [`{f}`]({f}) | {purpose} | {counts[f]} |"
            )
            first = False
        # An area subtotal only earns its row when the area has >1 file.
        if len(area_files) > 1:
            lines.append(f"| | _{area} subtotal_ | | **{subtotal}** |")

    lines.append(f"| | **Total** | | **{total}** |")
    lines.append("")
    lines.append(
        "See the repository [`README.md`](../README.md#testing) for how to "
        "run the suite, and [`docs/metrics.md`](../docs/metrics.md) for the "
        "metric definitions the validation tests enforce."
    )
    lines.append("")
    lines.extend(PARITY_SECTION)
    return "\n".join(lines)


#: How the parity corpus works and how to add to it (#265). Static text,
#: kept here because this file writes the whole README.
PARITY_SECTION = [
    "## The parity corpus",
    "",
    "[`test_parity.py`](test_parity.py) computes each tiny project of "
    "[`parity/corpus.py`](parity/corpus.py) three ways and holds them to "
    "one another: the V7 app (Streamlit's test harness), the bundle the "
    "app saves reopened in a fresh app, and the Python pipeline the app "
    "exports, run in a subprocess. It compares the filtered log, the "
    "mined `.jucm`, the dashboards' fact table and targets, the settings "
    "after an immediate re-save, and what the bundle and the script "
    "disclose. [`parity/run.py`](parity/run.py) is the three runners.",
    "",
    "It is **off by default** (about three minutes: the app is started "
    "twice per fixture). Run it with `PM4PY_UCM_PARITY_TESTS=1 pytest "
    "tests/test_parity.py`. CI runs it before a release, in "
    "`parity.yml`: by hand, on a pull request labelled `parity`, and "
    "when a release is published.",
    "",
    "**To add a fixture**, when a defect shows the three disagreeing, or a "
    "new setting crosses the app, a project file and the exported script:",
    "",
    "1. In `parity/corpus.py`, write a function that returns a `Fixture` "
    "and decorate it with `@fixture`. Build the log in the function (a "
    "dozen cases at most: the app is started twice per fixture); nothing "
    "is read from disk.",
    "2. Give it the settings under test in `config`, by parameter id (see "
    "`web/sessions/registry.py`). Dashboards go in `dashboards`, with "
    "`active_view` set to `Dashboards`.",
    "3. If a resumed bundle is *meant* to hold a setting differently, name "
    "it in `differs` with the reason; if the log is pseudonymised, list "
    "the original values in `secrets`; if the exported script is meant to "
    "contain one of them, say why in `script_holds`. The test fails on "
    "any difference that is not written down, and on a written-down one "
    "that is no longer there.",
    "4. Run `PM4PY_UCM_PARITY_TESTS=1 pytest tests/test_parity.py -k <the function's name with "
    "dashes>`. A failure is either a mistake in the fixture or a real "
    "disagreement: fix the code, not the comparison.",
    "",
    "Differences that hold for every fixture are in `corpus.KNOWN`, each "
    "with its reason. Not covered: the family's models and the scenario "
    "synthesis (the app computes them only on a click in their view).",
    "",
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="exit non-zero if README.md is out of date")
    args = ap.parse_args()

    markdown = build_markdown(collect_counts())

    if args.check:
        current = README.read_text(encoding="utf-8") if README.exists() else ""
        if current != markdown:
            sys.stderr.write(
                "tests/README.md is out of date — run "
                "`python tests/gen_readme.py`.\n")
            return 1
        return 0

    README.write_text(markdown, encoding="utf-8")
    print(f"wrote {README} ({markdown.count(chr(10))} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
