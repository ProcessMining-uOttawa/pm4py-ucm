# Test suite

**4552 tests** in **179 modules** (pytest-collected items, parametrised cases counted one by one, opt-in suites included as collected). The prose below is written by `tests/gen_readme.py`, the table from the suite itself: regenerate this file with `python tests/gen_readme.py` after adding or removing tests, and edit a module's docstring, not its row.

## Running it

Install the package with its test extra (`pip install -e ".[dev]"`) and the Graphviz `dot` binary; the tests that start the web app also need `pip install -r web/requirements.txt`. `PYTHONPATH` must hold the repository, `web` (for `ucm_app` and `sessions`) and `tests` (for the shared helpers such as `ucm_sources`). From the repository's root, in Git Bash on Windows:

```bash
W=$(pwd -W); PYTHONPATH="$W;$W/web;$W/tests" python -m pytest -q tests
```

On Linux or macOS the separator is `:` (`PYTHONPATH="$PWD:$PWD/web:$PWD/tests"`). Add `-p no:cacheprovider` to leave no `.pytest_cache` behind. The tests that compare the dashboards' JavaScript engine with the Python one need `node`; without it they skip, except under `CI`, where `tests/conftest.py` turns that skip into a failure.

## Opt-in suites

| Suite | How to run it | What it costs |
| --- | --- | --- |
| Browser journeys ([`browser/`](browser), [`docs/browser_testing.md`](../docs/browser_testing.md)) | `PM4PY_UCM_BROWSER_TESTS=1 BROWSER=chromium pytest tests/browser`; `BROWSER` is `chromium`, `firefox` or `webkit` (Playwright), or `safari` (Selenium, macOS); `BROWSER_CHANNEL=msedge` (or `chrome`) uses an installed browser; `PM4PY_UCM_TUT_FROM=<mission id>` plays the tutorial's missions from one on | Minutes per engine; starts the app on a free port |
| Parity corpus ([`test_parity.py`](test_parity.py), below) | `PM4PY_UCM_PARITY_TESTS=1 pytest tests/test_parity.py` | About three minutes |
| The demo notebooks | `python tools/run_notebooks.py` (all, written back with fresh outputs), `python tools/run_notebooks.py costs` (by name), `--check` (run copies, leave `demo/` alone); needs `nbconvert` | Minutes; run before every release and pre-release |
| Benchmark | `python tools/benchmark.py` (`--list`, `--shapes`, `--baseline <csv>`, `--quality`); [`docs/miner_performance.md`](../docs/miner_performance.md) §7 | Minutes; the figures belong to the machine, up to 30 % noise per stage |

[`test_benchmark_tool.py`](test_benchmark_tool.py) runs in the ordinary suite: it checks the benchmark's logs and its comparison, not the timings.

## Guards

Tests that hold a rule of the code base rather than a behaviour. Each exists because the rule was broken once.

| Guard | What it holds |
| --- | --- |
| [`test_app_size.py`](test_app_size.py) | The app script `web/ucm_app/app.py` stays under its ceiling (`APP_LINES`); a function over 150 lines is a listed exception; no module imports the script, keeps a session's state in a module variable or has a mutable default; no new test reads the rebuilt source (`SOURCE_SLICING` may only shrink); the shared record `inputs.OpenLog` keeps its six fields; **Pillow's pixel limit is raised in one module, `mining.py`**, and every module that opens an image with Pillow imports from it. Raising a number needs its reason in the pull request. |
| [`test_notebook_coverage.py`](test_notebook_coverage.py) | Every name `pm4py_ucm` exports appears in a code cell of a notebook in `demo/`, or is listed with its reason; every code cell has run; no local path in the outputs; each notebook has its exercises (at least two, seven in the main one), each in three cells `ex-…-q` / `-setup` / `-answer`. |
| [`test_curriculum.py`](test_curriculum.py) | `curriculum/topics.toml` and `curriculum/capabilities.toml` are sound (`tools/curriculum.py --check`), every Next steps card and view feature is a source of a capability, and each `equivalent` link is checked on both sides. |
| [`test_session_param_drift.py`](test_session_param_drift.py), [`test_sessions_registry.py`](test_sessions_registry.py) | Every settings widget of the app is a parameter of `web/sessions/registry.py` or is in `NOT_PERSISTED` with a reason, and every parameter is gathered, restored and exported ([`docs/sessions.md`](../docs/sessions.md) §17). No test holds [`docs/session_keys.md`](../docs/session_keys.md) to the code. |
| [`test_docs_pages.py`](test_docs_pages.py) | The architecture and goal pages in `docs/` are up to date with their sources (`tools/architecture_page.py --check`, `tools/goals_page.py --check`), and the goal model reads in jUCMNav. |
| [`test_architecture_layers.py`](test_architecture_layers.py) | The package's imports point down its five layers; the ten known exceptions are frozen. |
| [`test_release_consistency.py`](test_release_consistency.py) | Every local link in the docs and READMEs resolves; the root README has no relative link; the docs name no removed session parameter; `tools/release_check.py` and `tools/cache_audit.py` are present and run. [`test_sessions_registry.py`](test_sessions_registry.py) runs `tools/cache_audit.py` on the V7 package, `web/ucm_app` (by hand: `python tools/cache_audit.py web/ucm_app`). |
| Version sites | The exported script names `pm4py_ucm.__version__` ([`test_sessions_codegen.py`](test_sessions_codegen.py)); `pyproject.toml` against it is checked by `tools/release_check.py`, not by the suite. |
| [`test_workflows.py`](test_workflows.py) | Every action in `.github/workflows` is pinned by commit. |

## Testing the web app

Most of the app lives in modules of `web/ucm_app/` that import without Streamlit, or with it but without running the script: test them directly (`test_views.py`, `test_windows.py`, `test_guide.py`, `test_tutorial.py`…), with a plain dict standing in for `st.session_state` where they take one.

The `test_v7_*.py` modules run the real app in Streamlit's test harness (`streamlit.testing.v1.AppTest` on `web/streamlit_app_v7.py`): they open a sample, click, and read what the script holds afterwards. They need the app's requirements; CI runs them in the `v7-app` job. Use this for anything that only goes wrong between two runs or two views.

A test imports the module that holds the code it checks; a test that needs the app's own text reads the package's files through [`ucm_sources.py`](ucm_sources.py) (`definition(name)` finds a function in the module that holds it). The source is never rebuilt or cut into slices any more (#315; `test_app_size.py` keeps it so). A test that imports an app module skips without Streamlit, and is listed in CI's `v7-app` job, which has it.

## Regressions from external reviews

A review that finds defects leaves its smallest examples as tests, in a file named after it, so that the finding stays found: [`test_input_edge_cases.py`](test_input_edge_cases.py) (review of 0.10.0a3), [`test_review_round3.py`](test_review_round3.py), [`test_blank_performers.py`](test_blank_performers.py) (Codex's rounds 3 and 4), [`test_custom_columns_protected.py`](test_custom_columns_protected.py), [`test_protected_bundle.py`](test_protected_bundle.py) and [`test_wait_overlaps.py`](test_wait_overlaps.py) (the recheck of 15 December 2026), and, in the harness, [`test_v7_sharing.py`](test_v7_sharing.py) and [`test_v7_rail.py`](test_v7_rail.py). A defect where the app, a resumed bundle and the exported script disagree also gets a parity fixture (below).

## In CI

| Workflow | Job | When | What it runs |
| --- | --- | --- | --- |
| [`tests.yml`](../.github/workflows/tests.yml) | `test` | Every push and pull request to `main` and `next` | The whole suite on Python 3.11 to 3.14, and on 3.11 with pandas 2, with `pip install -e ".[dev]"` (no Streamlit: the harness modules skip there) |
| | `v7-app` | The same | The `test_v7_*.py` modules and a few others, with `web/requirements.txt` |
| | `browsers` | The same | `tests/browser` in Chromium, Firefox and WebKit (Playwright) |
| [`safari.yml`](../.github/workflows/safari.yml) | `safari` | By hand, on a pull request labelled `safari`, on a published release | `tests/browser` in the real Safari (macOS) |
| [`parity.yml`](../.github/workflows/parity.yml) | `parity` | By hand, on a pull request labelled `parity`, on a published release | The parity corpus |
| [`constraints.yml`](../.github/workflows/constraints.yml) | `constraints` | By hand, on a published release | The app's start-up tests on the versions `web/requirements.txt` resolves to; attaches `pip freeze` to the release |
| [`publish.yml`](../.github/workflows/publish.yml) | `test`, `build`, `publish` | By hand (TestPyPI or PyPI), on a published release | The whole suite on the release commit, then the upload |
| [`docs.yml`](../.github/workflows/docs.yml) | `build`, `deploy` | Every push to `main` | The API reference and the overview pages to GitHub Pages; no tests |

## The modules, by area

Each module's purpose is the first sentence of its docstring. A new `test_*.py` that `AREAS` in `tests/gen_readme.py` does not place lands under *Other*: add it there.

| Area | Module | Purpose | Tests |
| --- | --- | --- | ---: |
| **Object model & jUCMNav I/O** | [`test_export_import.py`](test_export_import.py) | Tests for the jUCMNav-compatible XMI exporter and importer. | 34 |
|  | [`test_name_wrap.py`](test_name_wrap.py) | Tests for the multi-line name-wrapping helper and its integration with the exporter (issue 2 of the visual-improvements series). | 10 |
|  | [`test_obj.py`](test_obj.py) | Unit tests for the UCM object model. | 7 |
|  | [`test_stub_bindings.py`](test_stub_bindings.py) | Tests for stub plug-in binding round-trip. | 15 |
|  | [`test_validate.py`](test_validate.py) | Structural well-formedness of a UCM. | 39 |
| | _Object model & jUCMNav I/O subtotal_ | | **105** |
| **Discovery & conversion** | [`test_boolean_detection.py`](test_boolean_detection.py) | Case-insensitive boolean type detection in decision mining (issue #6). | 12 |
|  | [`test_choice_signature.py`](test_choice_signature.py) | Smoke tests for the concurrency-aware choice signature. | 27 |
|  | [`test_conversion.py`](test_conversion.py) | Tests for the process tree → UCM converter. | 7 |
|  | [`test_decomposition.py`](test_decomposition.py) | Tests for hierarchical decomposition of process trees into multi-map UCMs. | 42 |
|  | [`test_expression_minimizer.py`](test_expression_minimizer.py) | Unit tests for the boolean simplifier used on data-driven OR-fork conditions. | 17 |
|  | [`test_numeric_string_typing.py`](test_numeric_string_typing.py) | Numeric attributes serialised as strings must type as integers. | 25 |
|  | [`test_progress.py`](test_progress.py) | Tests for the progress-reporting layer and the vectorized DataFrame resource miner. | 15 |
|  | [`test_pruning.py`](test_pruning.py) | Tests for pruning infrequent paths from a process tree. | 35 |
|  | [`test_split_assembly.py`](test_split_assembly.py) | One model split along a case attribute (#152). | 13 |
| | _Discovery & conversion subtotal_ | | **193** |
| **Log import, data quality & filtering** | [`test_bundled_csv_samples.py`](test_bundled_csv_samples.py) | The CSV logs bundled in ``web/samples`` must mine straight after *Load sample*: the column auto-detection has to land on the case, activity and timestamp columns without the user touching the mapping. | 3 |
|  | [`test_case_filters.py`](test_case_filters.py) | Cleaning filters (#185): complete cases, trace length, cases with or without activities — public helpers, and the effect on a log cut by a window. | 6 |
|  | [`test_csv_timestamp_mapping.py`](test_csv_timestamp_mapping.py) | The CSV import must hand pm4py a real datetime timestamp column. | 13 |
|  | [`test_data_quality.py`](test_data_quality.py) | The data-quality report (#348): what reading a log left out or changed, and what the log holds, one note per kind with its count. | 18 |
|  | [`test_endpoint_functions.py`](test_endpoint_functions.py) | ƒ ``starts_with`` / ``ends_with``: which activity a case starts or ends with, ties and interval logs included. | 12 |
|  | [`test_repeats.py`](test_repeats.py) | Collapse repeated events (#184): the library function, its summary, the filter-window spec, and the app / exported-script pipelines. | 12 |
|  | [`test_table_formats.py`](test_table_formats.py) | Event logs as Excel workbooks and Parquet files (issue #162). | 12 |
|  | [`test_upload_edge_cases.py`](test_upload_edge_cases.py) | Upload edge cases the readers used to crash or silently misread. | 64 |
|  | [`test_variant_log_filter.py`](test_variant_log_filter.py) | Selecting an event log down to chosen behavioural variants. | 11 |
|  | [`test_wide_logs.py`](test_wide_logs.py) | Wide logs (#183): one row per case, a timestamp column per milestone. | 18 |
|  | [`test_xes_export.py`](test_xes_export.py) | A log exported as XES keeps its dates, whatever the unit of its timestamps (pandas 3 parses them in microseconds, and PM4Py's fast writer reads nanoseconds: the downloads had dates in January 1970). | 30 |
|  | [`test_xes_gz_upload.py`](test_xes_gz_upload.py) | An uploaded ``.xes.gz`` (bare, or inside a zip) must reach pm4py inflated. | 6 |
| | _Log import, data quality & filtering subtotal_ | | **205** |
| **Performers, hand-over & authorisation** | [`test_authorisation.py`](test_authorisation.py) | The authorisation check (#349): each rule the maintainer decided, on a log small enough to count by hand. | 21 |
|  | [`test_authorisation_sessions.py`](test_authorisation_sessions.py) | The authorisation check (#349) in a project: the registry parameter, the protected bundle's translation, and the exported script. | 13 |
|  | [`test_authwin.py`](test_authwin.py) | The Authorisation… window's pure helpers (#349), without Streamlit. | 10 |
|  | [`test_handover.py`](test_handover.py) | Hand-over of work between performers (issue #161). | 18 |
|  | [`test_handover_on_model.py`](test_handover_on_model.py) | One hand-over shown on the model (#350): which activities and arcs a pair of performers' hand-offs run on, the count on each arc, and the SVG that highlights them with the rest dimmed. | 9 |
|  | [`test_handover_replay_details.py`](test_handover_replay_details.py) | Hand-over replay internals: the partial order of a parse, the LCS alignment of a repaired path, reading the log, and the counters of `discover_handover` (docs/metrics.md §10). | 24 |
|  | [`test_handover_tables.py`](test_handover_tables.py) | Hand-over network: the result objects and the tables built from them. | 31 |
|  | [`test_performer_candidates.py`](test_performer_candidates.py) | The performer recommendation of the Log columns window (V7, #191). | 3 |
|  | [`test_performer_default.py`](test_performer_default.py) | The performer a new log starts with (V7 audit, 2026-12-03): a built-in the log lacks gives way to the other built-in, and the log card ticks the performer only when the log carries it. | 5 |
|  | [`test_performer_names.py`](test_performer_names.py) | A performer or cost column whose name holds a space (``Assigned To``) is one attribute everywhere the setting is read (Codex's review of dafd43e; the data-quality report and the hand-over were fixed first). | 3 |
|  | [`test_resources.py`](test_resources.py) | Tests for resource mining and performer binding. | 22 |
| | _Performers, hand-over & authorisation subtotal_ | | **159** |
| **Performance, metrics & replay** | [`test_hover_text.py`](test_hover_text.py) | The model's hover text (``svg.perf_tooltips``): what an activity, an arc, a fork, a component and a stub say on hover, built from the overlay's ``perf_*`` metadata. | 14 |
|  | [`test_metric_validation.py`](test_metric_validation.py) | Metric-correctness validation suite. | 54 |
|  | [`test_overlay_labels.py`](test_overlay_labels.py) | The overlay's display text: edge and node labels, the "x% of N" share, and the performer lines of the hover text. | 13 |
|  | [`test_overlay_text_details.py`](test_overlay_text_details.py) | The overlay's display text, detail by detail: durations and costs, the node and edge labels, the ``perf_<metric>`` metadata values, the performer lines, and a component's lines in the hover text. | 42 |
|  | [`test_performance.py`](test_performance.py) | Tests for the performance overlay (frequencies / times on activities and edges): stats computation, segment-based annotation, visualizer output, and .jucm round-trip of the metadata. | 17 |
|  | [`test_performance_details.py`](test_performance_details.py) | Details of the performance statistics and their annotation on the model. | 45 |
|  | [`test_traversal.py`](test_traversal.py) | Tests for replay-based traversal counting. | 31 |
|  | [`test_traversal_details.py`](test_traversal_details.py) | Details of traversal counting the main suite (``test_traversal.py``) leaves open: the bounds on alignment repair (docs/metrics.md §9.4) on a clock that does not move, the order sequences are aligned in, the fallback to the Petri-net search, the reuse of parse tables and repair hints, the ``"auto"`` budget, and loops with one or three children. | 28 |
|  | [`test_wait_overlaps.py`](test_wait_overlaps.py) | A wait between two activities of a case: 0 when they overlap, nothing when it cannot be measured (the recheck of 15 December 2026). | 28 |
| | _Performance, metrics & replay subtotal_ | | **272** |
| **Costs & calendars** | [`test_business_calendar.py`](test_business_calendar.py) | The business calendar — stage 2 of cost analysis (issue #175). | 46 |
|  | [`test_cost.py`](test_cost.py) | Cost analysis, stage 0 (issue #175): costs the log already carries. | 17 |
|  | [`test_cost_along_model.py`](test_cost_along_model.py) | Cost along the model and per scenario (issue #175). | 10 |
|  | [`test_cost_details.py`](test_cost_details.py) | Edge cases of the cost module (docs/metrics.md §11) the main suite in ``test_cost.py`` does not reach: which columns are proposed as costs, the no-cost Series, and ``cost_by`` on events that lack a cost or an attribute. | 10 |
|  | [`test_cost_model.py`](test_cost_model.py) | The cost model — stage 1 of cost analysis (issue #175). | 60 |
|  | [`test_role_calendars.py`](test_role_calendars.py) | Calendars per role and resource (issue #175, after stage 2). | 30 |
| | _Costs & calendars subtotal_ | | **173** |
| **Cost screening & log reduction** | [`test_complexity.py`](test_complexity.py) | Tests for the discovery/replay cost screening in ``algo.complexity``. | 19 |
|  | [`test_quick_reductions.py`](test_quick_reductions.py) | V6's one-click reductions record what they selected, and hold. | 12 |
|  | [`test_replay_budget.py`](test_replay_budget.py) | Tests for telling a truncated replay apart from a trace that cannot fit. | 7 |
| | _Cost screening & log reduction subtotal_ | | **38** |
| **Scenarios (synthesis, simulation, coverage)** | [`test_change_picture.py`](test_change_picture.py) | The picture of a case that gains and one that does not. | 4 |
|  | [`test_cohorts.py`](test_cohorts.py) | Two groups of cases within each kind of case, and what they really repeated (``algo.cohorts``), on logs whose answer is built in. | 5 |
|  | [`test_comparison_picture.py`](test_comparison_picture.py) | The comparison of two scenarios as one page (``algo. | 39 |
|  | [`test_decision_evidence.py`](test_decision_evidence.py) | What the figures of hot spots, waits and groups rest on: overlaps, missing starts, repeated cases, coverage, prices (from an external review of the MCP server, 2026-12-25, #373). | 17 |
|  | [`test_decision_record.py`](test_decision_record.py) | The decision record (#387, milestone A): what a comparison of changes rests on, as JSON and as a page, on the worked case of the design. | 26 |
|  | [`test_estimate.py`](test_estimate.py) | What a change would do (``pm4py_ucm.algo.estimate``), on cases worked out by hand and against an independent schedule. | 37 |
|  | [`test_hotspots.py`](test_hotspots.py) | Where the time goes and why cases wait (``algo.hotspots``, ``algo.waiting``), on small logs whose answer is built in. | 14 |
|  | [`test_improve_screens.py`](test_improve_screens.py) | ``screen_automation``, ``analyse_workload`` and the places where cases become late, on logs made with a known answer. | 8 |
|  | [`test_improvement_api.py`](test_improvement_api.py) | The improvement analyses as public names of ``pm4py_ucm`` (#383): hot spots, waits, and what a change would do. | 23 |
|  | [`test_improvement_api_more.py`](test_improvement_api_more.py) | The other improvement analyses as public names of ``pm4py_ucm`` (#383): groups of cases, periods, workload, automation, a changed model, and the picture of a change. | 32 |
|  | [`test_mcp_estimate.py`](test_mcp_estimate.py) | ``estimate_change`` through the SDK's client: the worked case of ``docs/mcp_server.md`` §5, and what a project keeps of it. | 5 |
|  | [`test_mcp_improve.py`](test_mcp_improve.py) | The tools about improving a process through the SDK's client: choosing a change, before and after a date, automation, workload and a redesign. | 11 |
|  | [`test_periods.py`](test_periods.py) | Before and after a date (``pm4py_ucm.algo.periods``), on logs made with a known change, and on logs without one. | 13 |
|  | [`test_plain_conditions.py`](test_plain_conditions.py) | The mined OR-fork conditions in plain language (issue #351). | 18 |
|  | [`test_proposals.py`](test_proposals.py) | Proposals side by side (``pm4py_ucm.algo.proposals``). | 5 |
|  | [`test_redesign.py`](test_redesign.py) | ``check_redesign``: the routes a model allows, against the language of the process tree it was made from, and rules on a changed model. | 20 |
|  | [`test_scenario_coverage.py`](test_scenario_coverage.py) | Coverage over a set of scenarios, and the A/B comparison. | 29 |
|  | [`test_scenario_evidence.py`](test_scenario_evidence.py) | What a comparison of two scenarios rests on (``algo.scenario_evidence``), on logs small enough to know the answers, and scenario descriptions that name no case. | 13 |
|  | [`test_scenario_synthesis.py`](test_scenario_synthesis.py) | End-to-end smoke tests for variant clustering + scenario synthesis. | 64 |
|  | [`test_scenario_traversal.py`](test_scenario_traversal.py) | Offline simulation of jUCMNav's scenario traversal. | 56 |
| | _Scenarios (synthesis, simulation, coverage) subtotal_ | | **439** |
| **Model families & comparison** | [`test_compare_notes.py`](test_compare_notes.py) | What the Compare view says beside its figures (#263): a side with few cases is named with its number, and durations with their clock. | 7 |
|  | [`test_family.py`](test_family.py) | Tests for attribute-based model families. | 53 |
|  | [`test_family_id.py`](test_family_id.py) | One identity for a mined family (#337). | 23 |
|  | [`test_family_stats.py`](test_family_stats.py) | Tests for the family statistics layer and the HTML report. | 35 |
|  | [`test_partition_advisor.py`](test_partition_advisor.py) | Tests for the deterministic partition advisor (docs/ai_insights.md §4.1b). | 11 |
|  | [`test_split_advisor.py`](test_split_advisor.py) | The split advisor (issue #167): a union of unrelated processes is flagged with the attribute that separates them; a process with variants is not; a shared vocabulary routed differently is a family. | 8 |
| | _Model families & comparison subtotal_ | | **137** |
| **BPMN 2.0 export** | [`test_bpmn_export.py`](test_bpmn_export.py) | Tests for the BPMN 2.0 exporter (``docs/bpmn_export.md``). | 60 |
| **Layout & visualization** | [`test_dot_fallback.py`](test_dot_fallback.py) | A map Graphviz cannot lay out with its component boxes is drawn without them, rather than not at all. | 6 |
|  | [`test_graphviz_layout.py`](test_graphviz_layout.py) | Tests for the graphviz-based layouter. | 8 |
|  | [`test_heatmap.py`](test_heatmap.py) | Tests for the performance heat-map (render-time emphasis) in `pm4py_ucm.visualization.ucm.variants.classic`. | 19 |
|  | [`test_layout.py`](test_layout.py) | Tests for the compact left-to-right auto-layouter. | 15 |
|  | [`test_routing_points.py`](test_routing_points.py) | Tests for the routing-empty-points pass (issue 4). | 7 |
|  | [`test_svg_viewer_scroll.py`](test_svg_viewer_scroll.py) | The inline SVG viewer must not trap the mouse wheel. | 12 |
|  | [`test_ucm_svg.py`](test_ucm_svg.py) | Tests for inline-SVG rendering of UCM models (`pm4py_ucm.visualization.ucm.svg`). | 17 |
|  | [`test_visualization.py`](test_visualization.py) | Tests for the graphviz-based UCM visualiser. | 35 |
| | _Layout & visualization subtotal_ | | **119** |
| **Dashboards** | [`test_dashboard_suggestions.py`](test_dashboard_suggestions.py) | Tests for dashboard suggestions (``docs/dashboard_suggestions.md`` §2). | 100 |
|  | [`test_dashboards.py`](test_dashboards.py) | Tests for user-defined dashboards: the client contract, the metric engine, and the parity of the Python engine with its JS counterpart. | 624 |
|  | [`test_dashboards_working_clock.py`](test_dashboards_working_clock.py) | The dashboards on the working clock (issue #175, stage 2, part 2). | 8 |
| | _Dashboards subtotal_ | | **732** |
| **Projects: save, share, resume, export** | [`test_registry_binding.py`](test_registry_binding.py) | The registry's widget bindings and its generic gather / restore (#174). | 9 |
|  | [`test_session_param_drift.py`](test_session_param_drift.py) | Two drift guards for the app's project settings (``docs/sessions.md`` §17). | 6 |
|  | [`test_sessions.py`](test_sessions.py) | Tests for the project save/share/resume core (``web/sessions``). | 29 |
|  | [`test_sessions_codegen.py`](test_sessions_codegen.py) | Tests for the Python code exporter (``web/sessions/codegen.py``). | 79 |
|  | [`test_sessions_registry.py`](test_sessions_registry.py) | Tests for the Session Parameter Registry (``web/sessions/registry.py``). | 17 |
| | _Projects: save, share, resume, export subtotal_ | | **140** |
| **MCP server** | [`test_mcp_capabilities.py`](test_mcp_capabilities.py) | Every public name of the library has a decision about the MCP server (``docs/mcp_server.md`` §6): a tool gives it, or a reason says why not. | 5 |
|  | [`test_mcp_first_release.py`](test_mcp_first_release.py) | The first release of the MCP server (#164, ``docs/mcp_server.md`` §15, stage 2): projects, settings, tables, hot spots, groups of cases, exported programs, slow work and the privacy options, through the SDK's client. | 29 |
|  | [`test_mcp_server.py`](test_mcp_server.py) | The MCP server (#164, ``docs/mcp_server.md``): its tools through the SDK's client, in process and over standard input and output, its folders, and what its answers and files must never contain. | 38 |
| | _MCP server subtotal_ | | **72** |
| **Privacy & hosting** | [`test_accessibility.py`](test_accessibility.py) | Accessibility changes that followed the audit (docs/accessibility.md). | 34 |
|  | [`test_export_check.py`](test_export_check.py) | The export check (#264): what a log about to be shared would show its recipient, and what in it could still point to a person. | 22 |
|  | [`test_hosted_privacy.py`](test_hosted_privacy.py) | What a shared deployment does with an uploaded log. | 23 |
|  | [`test_privacy.py`](test_privacy.py) | Pseudonymisation (#186): the library function and the helpers that carry filters across the switch. | 19 |
|  | [`test_privacy_leaks.py`](test_privacy_leaks.py) | No original case ID or resource name leaves a pseudonymised session (#186): every export made from it — the .jucm, BPMN, the family HTML report, the hand-over network, the variants report, the dashboards' payload (what the browser and an LLM brief see), the bundle and the Python script — is searched for them. | 8 |
| | _Privacy & hosting subtotal_ | | **106** |
| **Web app modules (no Streamlit)** | [`test_decomp_window.py`](test_decomp_window.py) | The rail's Decomposition setting and its *Custom decomposition* window (``web/ucm_app/decomp.py``, #193): the spec each choice yields, the project restore (operator rules honoured though they left the app), and the preview. | 9 |
|  | [`test_filter_window.py`](test_filter_window.py) | The *Filter the log…* window (#190): its pure helpers, the five time-window modes, and the order the filters apply in. | 35 |
|  | [`test_guide.py`](test_guide.py) | 🧭 Next steps (#194): the rule table, the ordering, and the rules on the bundled samples (ClaimsPaymentLog, CitizenJourneys, Procure-to-Pay). | 24 |
|  | [`test_guide_facts.py`](test_guide_facts.py) | The facts the Next steps rules read, as a table (#317). | 42 |
|  | [`test_open_window.py`](test_open_window.py) | The Open… window's data: sample tags and the Recent list (V7, #188). | 4 |
|  | [`test_overlay_window.py`](test_overlay_window.py) | The Performance overlay window's metric groups (V7, #192). | 3 |
|  | [`test_prerelease.py`](test_prerelease.py) | The app labels itself a pre-release exactly while the version says so. | 10 |
|  | [`test_tips.py`](test_tips.py) | The start page's "Did you know?" line: tips drawn from the guide. | 4 |
|  | [`test_views.py`](test_views.py) | The view registry behind the V7 view bar (``web/ucm_app/views.py``, #187). | 12 |
|  | [`test_wide_open.py`](test_wide_open.py) | The Open window's wide layout (#183): its pure helpers and the sample. | 6 |
|  | [`test_windows.py`](test_windows.py) | The V7 window pattern (``web/ucm_app/windows.py``, #196): drafts seeded on open, committed on Apply, dropped on Cancel — tested on a plain dict, as the module is written to be. | 11 |
| | _Web app modules (no Streamlit) subtotal_ | | **160** |
| **Web app in Streamlit's test harness** | [`test_v7_data_quality.py`](test_v7_data_quality.py) | The *Data quality* expander under the log's card, in the real V7 app (Streamlit's test harness, #348). | 3 |
|  | [`test_v7_family.py`](test_v7_family.py) | A mined family between the Family view, the Dashboards and a project (Streamlit's test harness; the review of #334-#336). | 12 |
|  | [`test_v7_guide_facts.py`](test_v7_guide_facts.py) | The Next steps facts in the real V7 app (Streamlit's test harness, #317). | 30 |
|  | [`test_v7_handover_on_model.py`](test_v7_handover_on_model.py) | One hand-over shown on the model, through the app (#350; Streamlit's test harness). | 9 |
|  | [`test_v7_launcher.py`](test_v7_launcher.py) | The V7 launcher's module refresh (web/streamlit_app_v7.py): a source change drops the cached helpers, but never while another session's run is importing or using them (the ``KeyError: 'ucm_app'`` race). | 8 |
|  | [`test_v7_projects.py`](test_v7_projects.py) | Opening projects in the real V7 app (Streamlit's test harness). | 30 |
|  | [`test_v7_rail.py`](test_v7_rail.py) | The rail between one log and the next, and three of the windows it opens (Streamlit's test harness; the review of #339-#341). | 15 |
|  | [`test_v7_sharing.py`](test_v7_sharing.py) | What a saved project carries, and what one project leaves to the next (Streamlit's test harness; the release review of 15 December 2026). | 19 |
|  | [`test_v7_smoke.py`](test_v7_smoke.py) | The V7 web app starts (web/streamlit_app_v7.py). | 12 |
|  | [`test_v7_tutorial.py`](test_v7_tutorial.py) | The tutorial's facts in the real V7 app (Streamlit's test harness, #306). | 28 |
|  | [`test_v7_windows.py`](test_v7_windows.py) | The app's windows and views drawn by themselves (Streamlit's test harness, #312 and #313). | 55 |
| | _Web app in Streamlit's test harness subtotal_ | | **221** |
| **Tutorial, curriculum & notebooks** | [`test_curriculum.py`](test_curriculum.py) | The curriculum catalogue (#307): ``curriculum/topics.toml`` links the in-app missions and the notebook exercises that teach one topic. | 68 |
|  | [`test_notebook_coverage.py`](test_notebook_coverage.py) | The demo notebooks keep up with the public API. | 8 |
|  | [`test_tutorial.py`](test_tutorial.py) | The in-app tutorial (#293): the catalogue of missions (#294, #298), the learner's state and events (#301), the progress file (#300) and the journey pictures (#299), on the bundled claims sample. | 67 |
|  | [`test_tutorial_facts.py`](test_tutorial_facts.py) | The facts the tutorial's missions read, as a table (#306). | 70 |
| | _Tutorial, curriculum & notebooks subtotal_ | | **213** |
| **Regressions from external reviews and rechecks** | [`test_blank_performers.py`](test_blank_performers.py) | Codex, round 4 (a13e5ff): a blank or space-only performer is missing in discovery, hand-over and the data-quality report too, and pd.NA in a list of traces does not raise. | 7 |
|  | [`test_custom_columns_protected.py`](test_custom_columns_protected.py) | Custom role/resource names through real protected project bytes. | 8 |
|  | [`test_input_edge_cases.py`](test_input_edge_cases.py) | Ordinary inputs that gave silently wrong results (external review of 0.10.0a3). | 13 |
|  | [`test_protected_bundle.py`](test_protected_bundle.py) | A protected bundle, reopened: what it names and what it costs (the recheck of 15 December 2026). | 5 |
|  | [`test_review_round3.py`](test_review_round3.py) | Regression examples from Codex's review of a2435fc (round 3): typed identities through the privacy step, a protected column the log lacks, blank performers, lifecycle starts with no completion, rates and shifts in a protected project, and the permitted flag's accepted values. | 21 |
| | _Regressions from external reviews and rechecks subtotal_ | | **54** |
| **Parity corpus & benchmark (opt-in / tooling)** | [`test_benchmark_tool.py`](test_benchmark_tool.py) | tools/benchmark.py (#266): its synthetic logs have the shapes they claim, its comparison with a baseline reads right, and one tiny run goes from the log to the bundle. | 7 |
|  | [`test_parity.py`](test_parity.py) | The parity corpus (#265): each tiny project computed in several ways — the V7 app, the bundle it saves reopened in a fresh app, the Python pipeline it exports and the MCP server (#164) — must give the same filtered log, the same model and the same dashboard figures. | 171 |
| | _Parity corpus & benchmark (opt-in / tooling) subtotal_ | | **178** |
| **Browser journeys (opt-in)** | [`browser/test_comparison_picture_playwright.py`](browser/test_comparison_picture_playwright.py) | The comparison picture is a file that people open by itself. | 1 |
|  | [`browser/test_journeys_playwright.py`](browser/test_journeys_playwright.py) | The browser journeys in Playwright's engines: Chromium, Firefox, WebKit. | 27 |
|  | [`browser/test_journeys_safari.py`](browser/test_journeys_safari.py) | The browser journeys in the real Safari (macOS), through Selenium and ``safaridriver``. | 2 |
|  | [`browser/test_tutorial_missions_playwright.py`](browser/test_tutorial_missions_playwright.py) | Every mission and case file of the tutorial, played in a browser (#302). | 26 |
| | _Browser journeys (opt-in) subtotal_ | | **56** |
| **Guards: code shape, docs, release** | [`test_app_size.py`](test_app_size.py) | Guards on the size and shape of the web app's code (#311, part of #305). | 14 |
|  | [`test_architecture_layers.py`](test_architecture_layers.py) | The package's layering stays what ``docs/architecture/index.html`` says it is. | 2 |
|  | [`test_docs_pages.py`](test_docs_pages.py) | The two generated overviews in ``docs/`` are well formed and up to date. | 3 |
|  | [`test_release_check.py`](test_release_check.py) | tools/release_check.py sorts tags in version order. | 1 |
|  | [`test_release_consistency.py`](test_release_consistency.py) | Drift guards for the things a release has to keep true. | 11 |
|  | [`test_workflows.py`](test_workflows.py) | The CI workflows name every action by commit (#270). | 1 |
| | _Guards: code shape, docs, release subtotal_ | | **32** |
| **Other** | [`test_alignment_snapshot_pm4py_ports.py`](test_alignment_snapshot_pm4py_ports.py) | PM4Py's process-tree alignment cases, run on the alignment snapshot. | 9 |
|  | [`test_case_attributes.py`](test_case_attributes.py) | The shared projection of case attributes (#383, from #379): which value a case has, as written, with one spelling and in groups, and whether it is missing, set after the first event or one of several. | 33 |
|  | [`test_competing_columns.py`](test_competing_columns.py) | The web app says when another column could be the case or the activity. | 1 |
|  | [`test_conversion_leftovers.py`](test_conversion_leftovers.py) | Nothing is left behind by the process tree conversion. | 8 |
|  | [`test_dashboards_answer.py`](test_dashboards_answer.py) | The dashboards bridge's answer, when it reaches the app in the run of another bridge's fragment (Streamlit's page sends the answers of one tick as one request, for the first one's fragment). | 6 |
|  | [`test_end_run.py`](test_end_run.py) | Ending a run early keeps a request that is waiting for it to end. | 2 |
|  | [`test_fast_inductive.py`](test_fast_inductive.py) | The fast inductive miner returns PM4Py's process trees, and is optional. | 42 |
|  | [`test_fast_inductive_pm4py_ports.py`](test_fast_inductive_pm4py_ports.py) | PM4Py's own inductive-miner tests, run on the fast miner. | 2 |
|  | [`test_installed_probe.py`](test_installed_probe.py) | The probe of the installed package (``tools/installed_probe.py``, #383) and the count of the parity corpus (``tests/conftest.py``): what makes CI fail when the package, or the corpus, is not whole. | 9 |
|  | [`test_late_case_values.py`](test_late_case_values.py) | Which value a case has when its first event has none. | 25 |
|  | [`test_mcp_approved_names.py`](test_mcp_approved_names.py) | Names of activities, columns and files on a protected server (#382): what nobody approved is in no answer, error, picture or file. | 127 |
|  | [`test_mcp_columns.py`](test_mcp_columns.py) | What ``open_log`` makes of the columns it is given, and of names that could each be the case or the activity. | 20 |
|  | [`test_mcp_lean.py`](test_mcp_lean.py) | What the server costs an assistant at each step, and the picture it shows in the chat instead of letting the assistant draw one. | 15 |
|  | [`test_mcp_limits.py`](test_mcp_limits.py) | Work that is stopped, takes too long or takes too much (#380, ``docs/mcp_server.md`` §8), with the real process that computes. | 50 |
|  | [`test_mcp_names_on_reopening.py`](test_mcp_names_on_reopening.py) | Rates and shifts keep their person when a shared project is reopened, and refusals quote no value of the log (#381). | 23 |
|  | [`test_mcp_names_review.py`](test_mcp_names_review.py) | What the review of the approved names found (#382), and stays fixed. | 10 |
|  | [`test_mcp_review.py`](test_mcp_review.py) | What the review of the lean server found (2026-12-27), and stays fixed. | 33 |
|  | [`test_mcp_saved_projects.py`](test_mcp_saved_projects.py) | What a project saved by the MCP server costs once it is reopened, whom it names, and what is said of it (#381). | 60 |
|  | [`test_mcp_shared_data.py`](test_mcp_shared_data.py) | What a shared project gives away, and what an export leaves on disk (#381). | 28 |
|  | [`test_mcp_write_levels.py`](test_mcp_write_levels.py) | What the MCP server may write (#381): nothing by default, the files asked for with ``--allow export``, and the log with ``--allow export-log``. | 61 |
|  | [`test_miner_selection.py`](test_miner_selection.py) | The choice of inductive miner: stock by default, and how to choose. | 5 |
|  | [`test_replay_acceleration.py`](test_replay_acceleration.py) | Compatibility checks for replay input preparation and tree repair. | 11 |
|  | [`test_same_groups.py`](test_same_groups.py) | A value of a case attribute stands for the same cases in every tool: the split, the advisors, the comparison of groups, the dashboards and the server (#379, second review). | 24 |
|  | [`test_source_offer.py`](test_source_offer.py) | The web app's offer of its corresponding source, in every state. | 14 |
|  | [`test_split_routes.py`](test_split_routes.py) | A split model run as scenarios: each value takes its own branch, and the groups the split makes are not mixed up with values of the log. | 6 |
|  | [`test_svg_safety.py`](test_svg_safety.py) | Names from a log are text in every picture: never markup, nor a link. | 28 |
|  | [`test_tree_alignment_fast.py`](test_tree_alignment_fast.py) | pm4py-ucm's port of PM4Py's tree aligner returns PM4Py's alignments. | 11 |
|  | [`test_v7_session_scope.py`](test_v7_session_scope.py) | Codex's review of #357 (2026-12-16): what a session keeps must follow the log and the mapping it was made on. | 5 |
|  | [`test_v7_window_work.py`](test_v7_window_work.py) | A window's draft and its working tables do not outlive the log they were made on (#315): taking another log drops them, and keeps the committed settings, the generation counters and the requests to open a window. | 3 |
|  | [`test_web_miner_choice.py`](test_web_miner_choice.py) | How the web app chooses its inductive miner (``ucm_app/miner_choice.py``). | 17 |
| | _Other subtotal_ | | **688** |
| | **Total** | | **4552** |

[`docs/metrics.md`](../docs/metrics.md) holds the metric definitions the validation tests enforce.

## The parity corpus

[`test_parity.py`](test_parity.py) computes each tiny project of [`parity/corpus.py`](parity/corpus.py) three ways and holds them to one another: the V7 app (Streamlit's test harness), the bundle the app saves reopened in a fresh app, and the Python pipeline the app exports, run in a subprocess. It compares the filtered log, the mined `.jucm`, the dashboards' fact table and targets, the settings after an immediate re-save, and what the bundle and the script disclose. [`parity/run.py`](parity/run.py) is the three runners.

It is **off by default** (about three minutes: the app is started twice per fixture). Run it with `PM4PY_UCM_PARITY_TESTS=1 pytest tests/test_parity.py`. CI runs it before a release, in `parity.yml`: by hand, on a pull request labelled `parity`, and when a release is published.

**To add a fixture**, when a defect shows the three disagreeing, or a new setting crosses the app, a project file and the exported script:

1. In `parity/corpus.py`, write a function that returns a `Fixture` and decorate it with `@fixture`. Build the log in the function (a dozen cases at most: the app is started twice per fixture); nothing is read from disk.
2. Give it the settings under test in `config`, by parameter id (see `web/sessions/registry.py`). Dashboards go in `dashboards`, with `active_view` set to `Dashboards`.
3. If a resumed bundle is *meant* to hold a setting differently, name it in `differs` with the reason; if the log is pseudonymised, list the original values in `secrets`; if the exported script is meant to contain one of them, say why in `script_holds`. The test fails on any difference that is not written down, and on a written-down one that is no longer there.
4. Run `PM4PY_UCM_PARITY_TESTS=1 pytest tests/test_parity.py -k <the function's name with dashes>`. A failure is either a mistake in the fixture or a real disagreement: fix the code, not the comparison.

Differences that hold for every fixture are in `corpus.KNOWN`, each with its reason. Not covered: the family's models and the scenario synthesis (the app computes them only on a click in their view).
