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
        "test_pruning.py",
        "test_split_assembly.py",
        "test_progress.py",
    ],
    "Log import, data quality & filtering": [
        "test_csv_timestamp_mapping.py",
        "test_upload_edge_cases.py",
        "test_xes_gz_upload.py",
        "test_xes_export.py",
        "test_table_formats.py",
        "test_wide_logs.py",
        "test_bundled_csv_samples.py",
        "test_data_quality.py",
        "test_variant_log_filter.py",
        "test_case_filters.py",
        "test_repeats.py",
        "test_endpoint_functions.py",
    ],
    "Performers, hand-over & authorisation": [
        "test_resources.py",
        "test_performer_candidates.py",
        "test_performer_default.py",
        "test_performer_names.py",
        "test_handover.py",
        "test_handover_tables.py",
        "test_handover_replay_details.py",
        "test_handover_on_model.py",
        "test_authorisation.py",
        "test_authwin.py",
        "test_authorisation_sessions.py",
    ],
    "Performance, metrics & replay": [
        "test_performance.py",
        "test_performance_details.py",
        "test_traversal.py",
        "test_traversal_details.py",
        "test_metric_validation.py",
        "test_wait_overlaps.py",
        "test_overlay_labels.py",
        "test_overlay_text_details.py",
        "test_hover_text.py",
    ],
    "Costs & calendars": [
        "test_cost.py",
        "test_cost_details.py",
        "test_cost_model.py",
        "test_cost_along_model.py",
        "test_business_calendar.py",
        "test_role_calendars.py",
    ],
    "Cost screening & log reduction": [
        "test_complexity.py",
        "test_replay_budget.py",
        "test_quick_reductions.py",
    ],
    "Scenarios (synthesis, simulation, coverage)": [
        "test_scenario_synthesis.py",
        "test_scenario_traversal.py",
        "test_scenario_coverage.py",
        "test_scenario_evidence.py",
        "test_hotspots.py",
        "test_cohorts.py",
        "test_decision_evidence.py",
        "test_estimate.py",
        "test_mcp_estimate.py",
        "test_proposals.py",
        "test_improvement_api.py",
        "test_improvement_api_more.py",
        "test_periods.py",
        "test_improve_screens.py",
        "test_redesign.py",
        "test_change_picture.py",
        "test_decision_record.py",
        "test_mcp_improve.py",
        "test_comparison_picture.py",
        "test_plain_conditions.py",
    ],
    "Model families & comparison": [
        "test_family.py",
        "test_family_stats.py",
        "test_family_id.py",
        "test_partition_advisor.py",
        "test_split_advisor.py",
        "test_compare_notes.py",
    ],
    "BPMN 2.0 export": [
        "test_bpmn_export.py",
    ],
    "Layout & visualization": [
        "test_layout.py",
        "test_graphviz_layout.py",
        "test_routing_points.py",
        "test_dot_fallback.py",
        "test_visualization.py",
        "test_ucm_svg.py",
        "test_svg_viewer_scroll.py",
        "test_heatmap.py",
    ],
    "Dashboards": [
        "test_dashboards.py",
        "test_dashboards_working_clock.py",
        "test_dashboard_suggestions.py",
    ],
    "Projects: save, share, resume, export": [
        "test_sessions.py",
        "test_sessions_registry.py",
        "test_registry_binding.py",
        "test_session_param_drift.py",
        "test_sessions_codegen.py",
    ],
    "MCP server": [
        "test_mcp_server.py",
        "test_mcp_first_release.py",
        "test_mcp_capabilities.py",
    ],
    "Privacy & hosting": [
        "test_privacy.py",
        "test_privacy_leaks.py",
        "test_export_check.py",
        "test_hosted_privacy.py",
        "test_accessibility.py",
    ],
    "Web app modules (no Streamlit)": [
        "test_views.py",
        "test_windows.py",
        "test_open_window.py",
        "test_wide_open.py",
        "test_filter_window.py",
        "test_overlay_window.py",
        "test_decomp_window.py",
        "test_guide.py",
        "test_guide_facts.py",
        "test_tips.py",
        "test_prerelease.py",
    ],
    "Web app in Streamlit's test harness": [
        "test_v7_smoke.py",
        "test_v7_launcher.py",
        "test_v7_projects.py",
        "test_v7_windows.py",
        "test_v7_rail.py",
        "test_v7_family.py",
        "test_v7_sharing.py",
        "test_v7_handover_on_model.py",
        "test_v7_data_quality.py",
        "test_v7_guide_facts.py",
        "test_v7_tutorial.py",
    ],
    "Tutorial, curriculum & notebooks": [
        "test_tutorial.py",
        "test_tutorial_facts.py",
        "test_curriculum.py",
        "test_notebook_coverage.py",
    ],
    "Regressions from external reviews and rechecks": [
        "test_input_edge_cases.py",
        "test_review_round3.py",
        "test_blank_performers.py",
        "test_custom_columns_protected.py",
        "test_protected_bundle.py",
    ],
    "Parity corpus & benchmark (opt-in / tooling)": [
        "test_parity.py",
        "test_benchmark_tool.py",
    ],
    "Browser journeys (opt-in)": [
        "browser/test_comparison_picture_playwright.py",
        "browser/test_journeys_playwright.py",
        "browser/test_journeys_safari.py",
        "browser/test_tutorial_missions_playwright.py",
    ],
    "Guards: code shape, docs, release": [
        "test_app_size.py",
        "test_architecture_layers.py",
        "test_docs_pages.py",
        "test_release_consistency.py",
        "test_release_check.py",
        "test_workflows.py",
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
        f"**{total} tests** in **{len(files)} modules** (pytest-collected "
        "items, parametrised cases counted one by one, opt-in suites "
        "included as collected). The prose below is written by "
        "`tests/gen_readme.py`, the table from the suite itself: regenerate "
        "this file with `python tests/gen_readme.py` after adding or "
        "removing tests, and edit a module's docstring, not its row.",
        "",
    ]
    lines.extend(HEAD_SECTIONS)
    lines += [
        "## The modules, by area",
        "",
        "Each module's purpose is the first sentence of its docstring. A new "
        "`test_*.py` that `AREAS` in `tests/gen_readme.py` does not place "
        "lands under *Other*: add it there.",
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
        "[`docs/metrics.md`](../docs/metrics.md) holds the metric "
        "definitions the validation tests enforce."
    )
    lines.append("")
    lines.extend(PARITY_SECTION)
    return "\n".join(lines)


#: How to run the suite, what is opt-in, the guards, the patterns and CI.
#: Static text, kept here because this file writes the whole README.
HEAD_SECTIONS = [
    "## Running it",
    "",
    "Install the package with its test extra (`pip install -e \".[dev]\"`) "
    "and the Graphviz `dot` binary; the tests that start the web app also "
    "need `pip install -r web/requirements.txt`. `PYTHONPATH` must hold "
    "the repository, `web` (for `ucm_app` and `sessions`) and `tests` (for "
    "the shared helpers such as `ucm_sources`). From the repository's "
    "root, in Git Bash on Windows:",
    "",
    "```bash",
    "W=$(pwd -W); PYTHONPATH=\"$W;$W/web;$W/tests\" python -m pytest -q tests",
    "```",
    "",
    "On Linux or macOS the separator is `:` "
    "(`PYTHONPATH=\"$PWD:$PWD/web:$PWD/tests\"`). Add `-p no:cacheprovider` "
    "to leave no `.pytest_cache` behind. The tests that compare the "
    "dashboards' JavaScript engine with the Python one need `node`; "
    "without it they skip, except under `CI`, where `tests/conftest.py` "
    "turns that skip into a failure.",
    "",
    "## Opt-in suites",
    "",
    "| Suite | How to run it | What it costs |",
    "| --- | --- | --- |",
    "| Browser journeys ([`browser/`](browser), "
    "[`docs/browser_testing.md`](../docs/browser_testing.md)) | "
    "`PM4PY_UCM_BROWSER_TESTS=1 BROWSER=chromium pytest tests/browser`; "
    "`BROWSER` is `chromium`, `firefox` or `webkit` (Playwright), or "
    "`safari` (Selenium, macOS); `BROWSER_CHANNEL=msedge` (or `chrome`) "
    "uses an installed browser; `PM4PY_UCM_TUT_FROM=<mission id>` plays "
    "the tutorial's missions from one on | Minutes per engine; starts the "
    "app on a free port |",
    "| Parity corpus ([`test_parity.py`](test_parity.py), below) | "
    "`PM4PY_UCM_PARITY_TESTS=1 pytest tests/test_parity.py` | About three "
    "minutes |",
    "| The demo notebooks | `python tools/run_notebooks.py` (all, written "
    "back with fresh outputs), `python tools/run_notebooks.py costs` (by "
    "name), `--check` (run copies, leave `demo/` alone); needs "
    "`nbconvert` | Minutes; run before every release and pre-release |",
    "| Benchmark | `python tools/benchmark.py` (`--list`, `--shapes`, "
    "`--baseline <csv>`, `--quality`); "
    "[`docs/miner_performance.md`](../docs/miner_performance.md) §7 | "
    "Minutes; the figures belong to the machine, up to 30 % noise per "
    "stage |",
    "",
    "[`test_benchmark_tool.py`](test_benchmark_tool.py) runs in the "
    "ordinary suite: it checks the benchmark's logs and its comparison, "
    "not the timings.",
    "",
    "## Guards",
    "",
    "Tests that hold a rule of the code base rather than a behaviour. Each "
    "exists because the rule was broken once.",
    "",
    "| Guard | What it holds |",
    "| --- | --- |",
    "| [`test_app_size.py`](test_app_size.py) | The app script "
    "`web/ucm_app/app.py` stays under its ceiling (`APP_LINES`); a "
    "function over 150 lines is a listed exception; no module imports the "
    "script, keeps a session's state in a module variable or has a mutable "
    "default; no new test reads the rebuilt source (`SOURCE_SLICING` may "
    "only shrink); the shared record `inputs.OpenLog` keeps its six "
    "fields; **Pillow's pixel limit is raised in one module, `mining.py`**, "
    "and every module that opens an image with Pillow imports from it. "
    "Raising a number needs its reason in the pull request. |",
    "| [`test_notebook_coverage.py`](test_notebook_coverage.py) | Every "
    "name `pm4py_ucm` exports appears in a code cell of a notebook in "
    "`demo/`, or is listed with its reason; every code cell has run; no "
    "local path in the outputs; each notebook has its exercises (at least "
    "two, seven in the main one), each in three cells "
    "`ex-…-q` / `-setup` / `-answer`. |",
    "| [`test_curriculum.py`](test_curriculum.py) | "
    "`curriculum/topics.toml` and `curriculum/capabilities.toml` are sound "
    "(`tools/curriculum.py --check`), every Next steps card and view "
    "feature is a source of a capability, and each `equivalent` link is "
    "checked on both sides. |",
    "| [`test_session_param_drift.py`](test_session_param_drift.py), "
    "[`test_sessions_registry.py`](test_sessions_registry.py) | Every "
    "settings widget of the app is a parameter of "
    "`web/sessions/registry.py` or is in `NOT_PERSISTED` with a reason, "
    "and every parameter is gathered, restored and exported "
    "([`docs/sessions.md`](../docs/sessions.md) §17). No test holds "
    "[`docs/session_keys.md`](../docs/session_keys.md) to the code. |",
    "| [`test_docs_pages.py`](test_docs_pages.py) | The architecture and "
    "goal pages in `docs/` are up to date with their sources "
    "(`tools/architecture_page.py --check`, `tools/goals_page.py "
    "--check`), and the goal model reads in jUCMNav. |",
    "| [`test_architecture_layers.py`](test_architecture_layers.py) | The "
    "package's imports point down its five layers; the ten known "
    "exceptions are frozen. |",
    "| [`test_release_consistency.py`](test_release_consistency.py) | "
    "Every local link in the docs and READMEs resolves; the root README has no relative link; the docs name "
    "no removed session parameter; `tools/release_check.py` and "
    "`tools/cache_audit.py` are present and run. "
    "[`test_sessions_registry.py`](test_sessions_registry.py) runs "
    "`tools/cache_audit.py` on the V7 package, `web/ucm_app` (by hand: "
    "`python tools/cache_audit.py web/ucm_app`). |",
    "| Version sites | The exported script names `pm4py_ucm.__version__` "
    "([`test_sessions_codegen.py`](test_sessions_codegen.py)); "
    "`pyproject.toml` against it is checked by "
    "`tools/release_check.py`, not by the suite. |",
    "| [`test_workflows.py`](test_workflows.py) | Every action in "
    "`.github/workflows` is pinned by commit. |",
    "",
    "## Testing the web app",
    "",
    "Most of the app lives in modules of `web/ucm_app/` that import "
    "without Streamlit, or with it but without running the script: test "
    "them directly (`test_views.py`, `test_windows.py`, `test_guide.py`, "
    "`test_tutorial.py`…), with a plain dict standing in for "
    "`st.session_state` where they take one.",
    "",
    "The `test_v7_*.py` modules run the real app in Streamlit's test "
    "harness (`streamlit.testing.v1.AppTest` on `web/streamlit_app_v7.py`): "
    "they open a sample, click, and read what the script holds afterwards. "
    "They need the app's requirements; CI runs them in the `v7-app` job. "
    "Use this for anything that only goes wrong between two runs or two "
    "views.",
    "",
    "A test imports the module that holds the code it checks; a test that "
    "needs the app's own text reads the package's files through "
    "[`ucm_sources.py`](ucm_sources.py) (`definition(name)` finds a "
    "function in the module that holds it). The source is never rebuilt "
    "or cut into slices any more (#315; `test_app_size.py` keeps it so). "
    "A test that imports an app module skips without Streamlit, and is "
    "listed in CI's `v7-app` job, which has it.",
    "",
    "## Regressions from external reviews",
    "",
    "A review that finds defects leaves its smallest examples as tests, in "
    "a file named after it, so that the finding stays found: "
    "[`test_input_edge_cases.py`](test_input_edge_cases.py) (review of "
    "0.10.0a3), [`test_review_round3.py`](test_review_round3.py), "
    "[`test_blank_performers.py`](test_blank_performers.py) (Codex's "
    "rounds 3 and 4), "
    "[`test_custom_columns_protected.py`](test_custom_columns_protected.py), "
    "[`test_protected_bundle.py`](test_protected_bundle.py) and "
    "[`test_wait_overlaps.py`](test_wait_overlaps.py) (the recheck of 15 "
    "December 2026), and, in the harness, "
    "[`test_v7_sharing.py`](test_v7_sharing.py) and "
    "[`test_v7_rail.py`](test_v7_rail.py). A defect where the app, a "
    "resumed bundle and the exported script disagree also gets a parity "
    "fixture (below).",
    "",
    "## In CI",
    "",
    "| Workflow | Job | When | What it runs |",
    "| --- | --- | --- | --- |",
    "| [`tests.yml`](../.github/workflows/tests.yml) | `test` | Every push "
    "and pull request to `main` and `next` | The whole suite on Python "
    "3.11 to 3.14, and on 3.11 with pandas 2, with "
    "`pip install -e \".[dev]\"` (no Streamlit: the "
    "harness modules skip there) |",
    "| | `v7-app` | The same | The `test_v7_*.py` modules and a few others, "
    "with `web/requirements.txt` |",
    "| | `browsers` | The same | `tests/browser` in Chromium, Firefox and "
    "WebKit (Playwright) |",
    "| [`safari.yml`](../.github/workflows/safari.yml) | `safari` | By "
    "hand, on a pull request labelled `safari`, on a published release | "
    "`tests/browser` in the real Safari (macOS) |",
    "| [`parity.yml`](../.github/workflows/parity.yml) | `parity` | By "
    "hand, on a pull request labelled `parity`, on a published release | "
    "The parity corpus |",
    "| [`constraints.yml`](../.github/workflows/constraints.yml) | "
    "`constraints` | By hand, on a published release | The app's start-up "
    "tests on the versions `web/requirements.txt` resolves to; attaches "
    "`pip freeze` to the release |",
    "| [`publish.yml`](../.github/workflows/publish.yml) | `test`, "
    "`build`, `publish` | By hand (TestPyPI or PyPI), on a published "
    "release | The whole suite on the release commit, then the upload |",
    "| [`docs.yml`](../.github/workflows/docs.yml) | `build`, `deploy` | "
    "Every push to `main` | The API reference and the overview pages to "
    "GitHub Pages; no tests |",
    "",
]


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
