# Test suite

**3075 tests** across **110 modules**, grouped by area below. Counts are pytest-collected items (parametrised cases counted individually), so they match `pytest` exactly.

> Regenerate this file with `python tests/gen_readme.py` after adding or removing tests. Purposes are the first sentence of each module's docstring; edit the docstring, not this table.

| Area | Module | Purpose | Tests |
| --- | --- | --- | ---: |
| **Object model & jUCMNav I/O** | [`test_export_import.py`](test_export_import.py) | Tests for the jUCMNav-compatible XMI exporter and importer. | 34 |
|  | [`test_name_wrap.py`](test_name_wrap.py) | Tests for the multi-line name-wrapping helper and its integration with the exporter (issue 2 of the visual-improvements series). | 10 |
|  | [`test_obj.py`](test_obj.py) | Unit tests for the UCM object model. | 7 |
|  | [`test_stub_bindings.py`](test_stub_bindings.py) | Tests for stub plug-in binding round-trip. | 15 |
|  | [`test_validate.py`](test_validate.py) | Structural well-formedness of a UCM. | 39 |
| | _Object model & jUCMNav I/O subtotal_ | | **105** |
| **Discovery & conversion** | [`test_boolean_detection.py`](test_boolean_detection.py) | Case-insensitive boolean type detection in decision mining (issue #6). | 12 |
|  | [`test_choice_signature.py`](test_choice_signature.py) | Smoke tests for the concurrency-aware choice signature. | 20 |
|  | [`test_conversion.py`](test_conversion.py) | Tests for the process tree → UCM converter. | 7 |
|  | [`test_decomposition.py`](test_decomposition.py) | Tests for hierarchical decomposition of process trees into multi-map UCMs. | 42 |
|  | [`test_expression_minimizer.py`](test_expression_minimizer.py) | Unit tests for the boolean simplifier used on data-driven OR-fork conditions. | 17 |
|  | [`test_numeric_string_typing.py`](test_numeric_string_typing.py) | Numeric attributes serialised as strings must type as integers. | 25 |
| | _Discovery & conversion subtotal_ | | **123** |
| **Resources & performers** | [`test_resources.py`](test_resources.py) | Tests for resource mining and performer binding. | 22 |
| **Scenario synthesis** | [`test_scenario_synthesis.py`](test_scenario_synthesis.py) | End-to-end smoke tests for variant clustering + scenario synthesis. | 64 |
| **Scenario simulation & coverage** | [`test_scenario_coverage.py`](test_scenario_coverage.py) | Coverage over a set of scenarios, and the A/B comparison. | 29 |
|  | [`test_scenario_traversal.py`](test_scenario_traversal.py) | Offline simulation of jUCMNav's scenario traversal. | 56 |
| | _Scenario simulation & coverage subtotal_ | | **85** |
| **Model families** | [`test_family.py`](test_family.py) | Tests for attribute-based model families. | 53 |
|  | [`test_family_stats.py`](test_family_stats.py) | Tests for the family statistics layer and the HTML report. | 35 |
|  | [`test_partition_advisor.py`](test_partition_advisor.py) | Tests for the deterministic partition advisor (docs/ai_insights.md §4.1b). | 11 |
| | _Model families subtotal_ | | **99** |
| **Performance & metrics** | [`test_metric_validation.py`](test_metric_validation.py) | Metric-correctness validation suite. | 53 |
|  | [`test_performance.py`](test_performance.py) | Tests for the performance overlay (frequencies / times on activities and edges): stats computation, segment-based annotation, visualizer output, and .jucm round-trip of the metadata. | 17 |
|  | [`test_traversal.py`](test_traversal.py) | Tests for replay-based traversal counting. | 31 |
| | _Performance & metrics subtotal_ | | **101** |
| **Cost screening & log reduction** | [`test_complexity.py`](test_complexity.py) | Tests for the discovery/replay cost screening in ``algo.complexity``. | 19 |
|  | [`test_quick_reductions.py`](test_quick_reductions.py) | V6's one-click reductions record what they selected, and hold. | 12 |
|  | [`test_replay_budget.py`](test_replay_budget.py) | Tests for telling a truncated replay apart from a trace that cannot fit. | 7 |
| | _Cost screening & log reduction subtotal_ | | **38** |
| **Log import & filtering** | [`test_csv_timestamp_mapping.py`](test_csv_timestamp_mapping.py) | The CSV import must hand pm4py a real datetime timestamp column. | 8 |
|  | [`test_upload_edge_cases.py`](test_upload_edge_cases.py) | Upload edge cases the readers used to crash or silently misread. | 64 |
|  | [`test_variant_log_filter.py`](test_variant_log_filter.py) | Selecting an event log down to chosen behavioural variants. | 11 |
|  | [`test_xes_gz_upload.py`](test_xes_gz_upload.py) | An uploaded ``.xes.gz`` (bare, or inside a zip) must reach pm4py inflated. | 6 |
| | _Log import & filtering subtotal_ | | **89** |
| **BPMN 2.0 export** | [`test_bpmn_export.py`](test_bpmn_export.py) | Tests for the BPMN 2.0 exporter (``docs/bpmn_export.md``). | 60 |
| **Layout** | [`test_graphviz_layout.py`](test_graphviz_layout.py) | Tests for the graphviz-based layouter. | 8 |
|  | [`test_layout.py`](test_layout.py) | Tests for the compact left-to-right auto-layouter. | 15 |
|  | [`test_routing_points.py`](test_routing_points.py) | Tests for the routing-empty-points pass (issue 4). | 7 |
| | _Layout subtotal_ | | **30** |
| **Visualization** | [`test_heatmap.py`](test_heatmap.py) | Tests for the performance heat-map (render-time emphasis) in `pm4py_ucm.visualization.ucm.variants.classic`. | 19 |
|  | [`test_svg_viewer_scroll.py`](test_svg_viewer_scroll.py) | The inline SVG viewer must not trap the mouse wheel. | 11 |
|  | [`test_ucm_svg.py`](test_ucm_svg.py) | Tests for inline-SVG rendering of UCM models (`pm4py_ucm.visualization.ucm.svg`). | 17 |
|  | [`test_visualization.py`](test_visualization.py) | Tests for the graphviz-based UCM visualiser. | 35 |
| | _Visualization subtotal_ | | **82** |
| **Dashboards** | [`test_dashboard_suggestions.py`](test_dashboard_suggestions.py) | Tests for dashboard suggestions (``docs/dashboard_suggestions.md`` §2). | 100 |
|  | [`test_dashboards.py`](test_dashboards.py) | Tests for user-defined dashboards: the client contract, the metric engine, and the parity of the Python engine with its JS counterpart. | 598 |
| | _Dashboards subtotal_ | | **698** |
| **Sessions (save / share / resume)** | [`test_sessions.py`](test_sessions.py) | Tests for the project save/share/resume core (``web/sessions``). | 29 |
|  | [`test_sessions_codegen.py`](test_sessions_codegen.py) | Tests for the Python code exporter (``web/sessions/codegen.py``). | 78 |
|  | [`test_sessions_registry.py`](test_sessions_registry.py) | Tests for the Session Parameter Registry (``web/sessions/registry.py``). | 17 |
| | _Sessions (save / share / resume) subtotal_ | | **124** |
| **Browser journeys** | [`browser/test_journeys_playwright.py`](browser/test_journeys_playwright.py) | The browser journeys in Playwright's engines: Chromium, Firefox, WebKit. | 15 |
|  | [`browser/test_journeys_safari.py`](browser/test_journeys_safari.py) | The browser journeys in the real Safari (macOS), through Selenium and ``safaridriver``. | 2 |
| | _Browser journeys subtotal_ | | **17** |
| **Progress / infrastructure** | [`test_architecture_layers.py`](test_architecture_layers.py) | The package's layering stays what ``docs/architecture/index.html`` says it is. | 2 |
|  | [`test_docs_pages.py`](test_docs_pages.py) | The two generated overviews in ``docs/`` are well formed and up to date. | 3 |
|  | [`test_progress.py`](test_progress.py) | Tests for the progress-reporting layer and the vectorized DataFrame resource miner. | 15 |
|  | [`test_release_consistency.py`](test_release_consistency.py) | Drift guards for the things a release has to keep true. | 11 |
| | _Progress / infrastructure subtotal_ | | **31** |
| **Other** | [`browser/test_tutorial_missions_playwright.py`](browser/test_tutorial_missions_playwright.py) | Every mission and case file of the tutorial, played in a browser (#302). | 26 |
|  | [`test_accessibility.py`](test_accessibility.py) | Accessibility changes that followed the audit (docs/accessibility.md). | 34 |
|  | [`test_app_size.py`](test_app_size.py) | Guards on the size and shape of the web app's code (#311, part of #305). | 8 |
|  | [`test_benchmark_tool.py`](test_benchmark_tool.py) | tools/benchmark.py (#266): its synthetic logs have the shapes they claim, its comparison with a baseline reads right, and one tiny run goes from the log to the bundle. | 7 |
|  | [`test_bundled_csv_samples.py`](test_bundled_csv_samples.py) | The CSV logs bundled in ``web/samples`` must mine straight after *Load sample*: the column auto-detection has to land on the case, activity and timestamp columns without the user touching the mapping. | 3 |
|  | [`test_business_calendar.py`](test_business_calendar.py) | The business calendar — stage 2 of cost analysis (issue #175). | 45 |
|  | [`test_case_filters.py`](test_case_filters.py) | Cleaning filters (#185): complete cases, trace length, cases with or without activities — public helpers, and the effect on a log cut by a window. | 6 |
|  | [`test_compare_notes.py`](test_compare_notes.py) | What the Compare view says beside its figures (#263): a side with few cases is named with its number, and durations with their clock. | 7 |
|  | [`test_cost.py`](test_cost.py) | Cost analysis, stage 0 (issue #175): costs the log already carries. | 17 |
|  | [`test_cost_along_model.py`](test_cost_along_model.py) | Cost along the model and per scenario (issue #175). | 10 |
|  | [`test_cost_details.py`](test_cost_details.py) | Edge cases of the cost module (docs/metrics.md §11) the main suite in ``test_cost.py`` does not reach: which columns are proposed as costs, the no-cost Series, and ``cost_by`` on events that lack a cost or an attribute. | 10 |
|  | [`test_cost_model.py`](test_cost_model.py) | The cost model — stage 1 of cost analysis (issue #175). | 60 |
|  | [`test_curriculum.py`](test_curriculum.py) | The curriculum catalogue (#307): ``curriculum/topics.toml`` links the in-app missions and the notebook exercises that teach one topic. | 69 |
|  | [`test_dashboards_working_clock.py`](test_dashboards_working_clock.py) | The dashboards on the working clock (issue #175, stage 2, part 2). | 8 |
|  | [`test_decomp_window.py`](test_decomp_window.py) | The rail's Decomposition setting and its *Custom decomposition* window (``web/ucm_app/decomp.py``, #193): the spec each choice yields, the project restore (operator rules honoured though they left the app), and the preview. | 9 |
|  | [`test_dot_fallback.py`](test_dot_fallback.py) | A map Graphviz cannot lay out with its component boxes is drawn without them, rather than not at all. | 6 |
|  | [`test_endpoint_functions.py`](test_endpoint_functions.py) | ƒ ``starts_with`` / ``ends_with``: which activity a case starts or ends with, ties and interval logs included. | 12 |
|  | [`test_export_check.py`](test_export_check.py) | The export check (#264): what a log about to be shared would show its recipient, and what in it could still point to a person. | 22 |
|  | [`test_filter_window.py`](test_filter_window.py) | The *Filter the log…* window (#190): its pure helpers, the five time-window modes, and the order the filters apply in. | 33 |
|  | [`test_guide.py`](test_guide.py) | 🧭 Next steps (#194): the rule table, the ordering, and the rules on the bundled samples (ClaimsPaymentLog, CitizenJourneys, Procure-to-Pay). | 22 |
|  | [`test_guide_facts.py`](test_guide_facts.py) | The facts the Next steps rules read, as a table (#317). | 42 |
|  | [`test_handover.py`](test_handover.py) | Hand-over of work between performers (issue #161). | 18 |
|  | [`test_handover_replay_details.py`](test_handover_replay_details.py) | Hand-over replay internals: the partial order of a parse, the LCS alignment of a repaired path, reading the log, and the counters of `discover_handover` (docs/metrics.md §10). | 24 |
|  | [`test_handover_tables.py`](test_handover_tables.py) | Hand-over network: the result objects and the tables built from them. | 30 |
|  | [`test_hosted_privacy.py`](test_hosted_privacy.py) | What a shared deployment does with an uploaded log. | 23 |
|  | [`test_hover_text.py`](test_hover_text.py) | The model's hover text (``svg.perf_tooltips``): what an activity, an arc, a fork, a component and a stub say on hover, built from the overlay's ``perf_*`` metadata. | 14 |
|  | [`test_input_edge_cases.py`](test_input_edge_cases.py) | Ordinary inputs that gave silently wrong results (external review of 0.10.0a3). | 13 |
|  | [`test_notebook_coverage.py`](test_notebook_coverage.py) | The demo notebooks keep up with the public API. | 8 |
|  | [`test_open_window.py`](test_open_window.py) | The Open… window's data: sample tags and the Recent list (V7, #188). | 4 |
|  | [`test_overlay_labels.py`](test_overlay_labels.py) | The overlay's display text: edge and node labels, the "x% of N" share, and the performer lines of the hover text. | 13 |
|  | [`test_overlay_text_details.py`](test_overlay_text_details.py) | The overlay's display text, detail by detail: durations and costs, the node and edge labels, the ``perf_<metric>`` metadata values, the performer lines, and a component's lines in the hover text. | 42 |
|  | [`test_overlay_window.py`](test_overlay_window.py) | The Performance overlay window's metric groups (V7, #192). | 3 |
|  | [`test_parity.py`](test_parity.py) | The parity corpus (#265): each tiny project computed three ways — the V7 app, the bundle it saves reopened in a fresh app, and the Python pipeline it exports — must give the same filtered log, the same model and the same dashboard figures. | 141 |
|  | [`test_performance_details.py`](test_performance_details.py) | Details of the performance statistics and their annotation on the model. | 45 |
|  | [`test_performer_candidates.py`](test_performer_candidates.py) | The performer recommendation of the Log columns window (V7, #191). | 3 |
|  | [`test_performer_default.py`](test_performer_default.py) | The performer a new log starts with (V7 audit, 2026-12-03): a built-in the log lacks gives way to the other built-in, and the log card ticks the performer only when the log carries it. | 5 |
|  | [`test_prerelease.py`](test_prerelease.py) | The app labels itself a pre-release exactly while the version says so. | 10 |
|  | [`test_privacy.py`](test_privacy.py) | Pseudonymisation (#186): the library function and the helpers that carry filters across the switch. | 15 |
|  | [`test_privacy_leaks.py`](test_privacy_leaks.py) | No original case ID or resource name leaves a pseudonymised session (#186): every export made from it — the .jucm, BPMN, the family HTML report, the hand-over network, the variants report, the dashboards' payload (what the browser and an LLM brief see), the bundle and the Python script — is searched for them. | 6 |
|  | [`test_pruning.py`](test_pruning.py) | Tests for pruning infrequent paths from a process tree. | 35 |
|  | [`test_registry_binding.py`](test_registry_binding.py) | The registry's widget bindings and its generic gather / restore (#174). | 9 |
|  | [`test_release_check.py`](test_release_check.py) | tools/release_check.py sorts tags in version order. | 1 |
|  | [`test_repeats.py`](test_repeats.py) | Collapse repeated events (#184): the library function, its summary, the filter-window spec, and the app / exported-script pipelines. | 12 |
|  | [`test_role_calendars.py`](test_role_calendars.py) | Calendars per role and resource (issue #175, after stage 2). | 30 |
|  | [`test_session_param_drift.py`](test_session_param_drift.py) | Two drift guards for the app's project settings (``docs/sessions.md`` §17). | 6 |
|  | [`test_split_advisor.py`](test_split_advisor.py) | The split advisor (issue #167): a union of unrelated processes is flagged with the attribute that separates them; a process with variants is not; a shared vocabulary routed differently is a family. | 8 |
|  | [`test_split_assembly.py`](test_split_assembly.py) | One model split along a case attribute (#152). | 13 |
|  | [`test_table_formats.py`](test_table_formats.py) | Event logs as Excel workbooks and Parquet files (issue #162). | 12 |
|  | [`test_tips.py`](test_tips.py) | The start page's "Did you know?" line: tips drawn from the guide. | 4 |
|  | [`test_traversal_details.py`](test_traversal_details.py) | Details of traversal counting the main suite (``test_traversal.py``) leaves open: the bounds on alignment repair (docs/metrics.md §9.4) on a clock that does not move, the order sequences are aligned in, the fallback to the Petri-net search, the reuse of parse tables and repair hints, the ``"auto"`` budget, and loops with one or three children. | 28 |
|  | [`test_tutorial.py`](test_tutorial.py) | The in-app tutorial (#293): the catalogue of missions (#294, #298), the learner's state and events (#301), the progress file (#300) and the journey pictures (#299), on the bundled claims sample. | 58 |
|  | [`test_tutorial_facts.py`](test_tutorial_facts.py) | The facts the tutorial's missions read, as a table (#306). | 70 |
|  | [`test_v7_guide_facts.py`](test_v7_guide_facts.py) | The Next steps facts in the real V7 app (Streamlit's test harness, #317). | 25 |
|  | [`test_v7_launcher.py`](test_v7_launcher.py) | The V7 launcher's module refresh (web/streamlit_app_v7.py): a source change drops the cached helpers, but never while another session's run is importing or using them (the ``KeyError: 'ucm_app'`` race). | 8 |
|  | [`test_v7_projects.py`](test_v7_projects.py) | Opening projects in the real V7 app (Streamlit's test harness). | 22 |
|  | [`test_v7_smoke.py`](test_v7_smoke.py) | The V7 web app starts (web/streamlit_app_v7.py). | 11 |
|  | [`test_v7_tutorial.py`](test_v7_tutorial.py) | The tutorial's facts in the real V7 app (Streamlit's test harness, #306). | 26 |
|  | [`test_v7_windows.py`](test_v7_windows.py) | The app's windows and views drawn by themselves (Streamlit's test harness, #312 and #313). | 8 |
|  | [`test_views.py`](test_views.py) | The view registry behind the V7 view bar (``web/ucm_app/views.py``, #187). | 12 |
|  | [`test_wide_logs.py`](test_wide_logs.py) | Wide logs (#183): one row per case, a timestamp column per milestone. | 18 |
|  | [`test_wide_open.py`](test_wide_open.py) | The Open window's wide layout (#183): its pure helpers and the sample. | 6 |
|  | [`test_windows.py`](test_windows.py) | The V7 window pattern (``web/ucm_app/windows.py``, #196): drafts seeded on open, committed on Apply, dropped on Cancel — tested on a plain dict, as the module is written to be. | 11 |
|  | [`test_workflows.py`](test_workflows.py) | The CI workflows name every action by commit (#270). | 1 |
| | _Other subtotal_ | | **1307** |
| | **Total** | | **3075** |

See the repository [`README.md`](../README.md#testing) for how to run the suite, and [`docs/metrics.md`](../docs/metrics.md) for the metric definitions the validation tests enforce.

## The parity corpus

[`test_parity.py`](test_parity.py) computes each tiny project of [`parity/corpus.py`](parity/corpus.py) three ways and holds them to one another: the V7 app (Streamlit's test harness), the bundle the app saves reopened in a fresh app, and the Python pipeline the app exports, run in a subprocess. It compares the filtered log, the mined `.jucm`, the dashboards' fact table and targets, the settings after an immediate re-save, and what the bundle and the script disclose. [`parity/run.py`](parity/run.py) is the three runners.

It is **off by default** (about three minutes: the app is started twice per fixture). Run it with `PM4PY_UCM_PARITY_TESTS=1 pytest tests/test_parity.py`. CI runs it before a release, in `parity.yml`: by hand, on a pull request labelled `parity`, and when a release is published.

**To add a fixture**, when a defect shows the three disagreeing, or a new setting crosses the app, a project file and the exported script:

1. In `parity/corpus.py`, write a function that returns a `Fixture` and decorate it with `@fixture`. Build the log in the function (a dozen cases at most: the app is started twice per fixture); nothing is read from disk.
2. Give it the settings under test in `config`, by parameter id (see `web/sessions/registry.py`). Dashboards go in `dashboards`, with `active_view` set to `Dashboards`.
3. If a resumed bundle is *meant* to hold a setting differently, name it in `differs` with the reason; if the log is pseudonymised, list the original values in `secrets`; if the exported script is meant to contain one of them, say why in `script_holds`. The test fails on any difference that is not written down, and on a written-down one that is no longer there.
4. Run `PM4PY_UCM_PARITY_TESTS=1 pytest tests/test_parity.py -k <the function's name with dashes>`. A failure is either a mistake in the fixture or a real disagreement: fix the code, not the comparison.

Differences that hold for every fixture are in `corpus.KNOWN`, each with its reason. Not covered: the family's models and the scenario synthesis (the app computes them only on a click in their view).
