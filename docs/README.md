# pm4py-ucm documentation

The narrative documents behind `pm4py-ucm`: what each number means, how each
feature is built, and why it was built that way. For installation, a quick
start and the API tour, read the [root README](../README.md); for runnable
walk-throughs, the notebooks in [`demo/`](../demo/README.md).

The documents here are of five kinds, and it helps to know which one you are
reading. Each says which it is under its title.

- **Contract** — a specification the code is held to. A test fails when the
  code and the document disagree, so it describes what the package does
  *now*.
- **Guide** — how to use a feature, with its options and limitations.
- **Design note** — how a built feature works and why it was shaped that
  way: the decisions, the alternatives rejected, what changed between the
  design and the code. Where it and the code differ on a detail, the code
  and the [changelog](../CHANGELOG.md) are right.
- **Measurements** — a dated study. True for the versions and logs it names.
- **Proposal** — direction for something not built yet, or built only in
  part; it says which part.
- **Overview** — a dated picture of the whole, generated from a source the
  tests keep it in step with: the architecture page from a diagram
  specification, the goal model page from a GRL file.

## Where to look

| If you want to know… | Read |
|---|---|
| what a number on a model, report or dashboard means, exactly | [`metrics.md`](metrics.md) |
| how to define a dashboard widget, or what the engine computes for it | [`dashboards.md`](dashboards.md) |
| why a dashboard was proposed for your log, and what the rules are | [`dashboard_suggestions.md`](dashboard_suggestions.md) |
| how to compare a process across case attributes | [`model_families.md`](model_families.md) |
| how the hand-over of work reaches a dashboard, and where a pin lands | [`handover_dashboard.md`](handover_dashboard.md) |
| how to simplify a model by removing the paths few cases take | [`infrequent_paths.md`](infrequent_paths.md) |
| how a UCM becomes a BPMN 2.0 diagram, element by element | [`bpmn_export.md`](bpmn_export.md) |
| why a log is slow to mine or replay, and what actually helps | [`miner_performance.md`](miner_performance.md) |
| whether a change made the whole task slower, on your machine | [`miner_performance.md` §7](miner_performance.md) and `tools/benchmark.py` |
| what scenario simulation, coverage and A/B comparison do | [`scenario_simulation.md`](scenario_simulation.md) |
| what a saved project contains, or how to add a setting to the app | [`sessions.md`](sessions.md) |
| how the app turns a session into a Python script or notebook | [`code_export.md`](code_export.md) |
| how to share a log or project without its case IDs and people's names | [`privacy.md`](privacy.md) |
| what to provide yourself when you install the app for a team | [`deployment.md`](deployment.md) |
| what reading a log left out or changed, and the notes of the Data quality expander | [`data_quality.md`](data_quality.md) |
| what 🧭 Next steps suggests, and how to change its rules | [`next_steps.md`](next_steps.md) |
| the in-app tutorial: its missions, the progress file and the activity log | [`tutorial.md`](tutorial.md) |
| which missions and notebook exercises teach one topic, and how to keep them in step | [`curriculum.md`](curriculum.md) |
| how to add a mission, a notebook exercise, a capability, a Next steps card or a tip, or regenerate the screenshots | [`maintaining.md`](maintaining.md) |
| what each screenshot shows, where it is used, how to regenerate it | [`screenshots.md`](screenshots.md) |
| what the web app keeps in the session, key by key | [`session_keys.md`](session_keys.md) |
| how the app is tested in Chromium, Firefox, WebKit and Safari | [`browser_testing.md`](browser_testing.md) |
| how the test suite is organised and run | [`tests/README.md`](../tests/README.md) |
| how the Python object model fits together | [the class diagram](#the-ucm-class-diagram) |
| how the packages, the web app and the external systems fit together, and where the design drifts | [`architecture/`](architecture/index.html) |
| what the project is for, who wants what, and how each feature helps or hurts those goals | [`goals/`](goals/index.html) |
| where the project is heading on AI and goal models | [`ai_insights.md`](ai_insights.md), [`goal_insights.md`](goal_insights.md) |
| where a process loses time, why cases wait, and what a change would do, from Python | [`improvement.md`](improvement.md) |
| how an AI assistant can use the library through an MCP server | [`mcp_server.md`](mcp_server.md) |

## The documents

### Metrics and dashboards

| Document | Kind | What it covers | Held to by |
|---|---|---|---|
| [`metrics.md`](metrics.md) | Contract | Every activity, edge, process, replay and traversal metric, and the hand-over of work between performers: its definition, its denominator, the order of aggregation, and the semantics decisions (what counts as rework, how concurrency is treated, how a hand-off is counted along the model). | [`test_metric_validation.py`](../tests/test_metric_validation.py), with hand-computed expectations; [`test_handover.py`](../tests/test_handover.py) for §10 |
| [`dashboards.md`](dashboards.md) | Contract | The per-case fact table, the metric catalog and the ƒ formula language, segmentation (including the Activity axis and behavioural variants), chart types and their guards, targets, and the widget spec a dashboard file is made of. | [`test_dashboards.py`](../tests/test_dashboards.py), including Python–JavaScript engine parity |
| [`dashboard_suggestions.md`](dashboard_suggestions.md) | Design note + proposal | How whole dashboards are proposed from the log alone (tier 1, built), and the designs for having an external LLM write a dashboard definition (tier 2) and deriving one from a goal model (tier 3). | [`test_dashboard_suggestions.py`](../tests/test_dashboard_suggestions.py) for tier 1 |
| [`handover_dashboard.md`](handover_dashboard.md) | Design note (built in 0.9.5) | The hand-over of work on a dashboard: the six per-case metrics and their columns, when the network is mined for the dashboards, the proposed Hand-over of work dashboard, and the `dashboard` target of a pin. | [`test_dashboards.py`](../tests/test_dashboards.py) (`TestHandoverColumns`) |

Notebook: [`dashboards_tutorial.ipynb`](../demo/dashboards_tutorial.ipynb).

### Improvement

| Document | Kind | What it covers | Held to by |
|---|---|---|---|
| [`improvement.md`](improvement.md) | Guide (experimental, #383) | The improvement analyses as functions of `pm4py_ucm`: hot spots and where late cases pass a deadline, which usual reasons for a wait the log supports, what a stated change would do to the cases observed given what each step waits for, several changes side by side, two groups of cases, two periods, work over time, the traits for automation, the routes of a changed model, and the picture of a change; units, what each share is of, what is unknown, and what the figures do not show. | [`test_improvement_api.py`](../tests/test_improvement_api.py) and [`test_improvement_api_more.py`](../tests/test_improvement_api_more.py), with answers worked out by hand |

Notebook: [`improvement_tutorial.ipynb`](../demo/improvement_tutorial.ipynb).

### Models

| Document | Kind | What it covers | Held to by |
|---|---|---|---|
| [`model_families.md`](model_families.md) | Guide | Partitioning a log by one or two case attributes and mining one model per combination; the overarching model with dynamic stubs; performance overlays; the family statistics report; known limitations. | [`test_family.py`](../tests/test_family.py), [`test_family_stats.py`](../tests/test_family_stats.py), [`test_performance.py`](../tests/test_performance.py) |
| [`infrequent_paths.md`](infrequent_paths.md) | Design note (built in 0.9.4) | Removing the branches few cases take from the mined process tree, by a minimum number of cases and a minimum local share: what counts as a decision point, why parallel branches are only removed indirectly, the clean-up that makes forks and joins disappear, keeping or dropping the cases concerned, families and split models, and what the web app does with it. | [`test_pruning.py`](../tests/test_pruning.py) |
| [`bpmn_export.md`](bpmn_export.md) | Design note (built in 0.8.5) | The UCM → BPMN 2.0 element mapping, components as one pool with nested lanes, how the layout is carried over, performance annotations, families, and the decisions taken (call activities, inclusive gateways, no task typing). | [`test_bpmn_export.py`](../tests/test_bpmn_export.py), against the OMG schema |
| [`scenario_simulation.md`](scenario_simulation.md) | Design note (built in 0.8.0) | Running a UCM's scenarios the way jUCMNav does, highlighting what a scenario covers, comparing two scenarios, and exporting the log for the selected variants; the simulator's API, the decisions, and the measurements taken while it was built. | [`test_scenario_traversal.py`](../tests/test_scenario_traversal.py), [`test_scenario_coverage.py`](../tests/test_scenario_coverage.py) |
| [`miner_performance.md`](miner_performance.md) | Measurements (2026-08-15) | What mining and replay cost across twelve logs, why there is no faster path that preserves the model, why `multi_processing=True` does not help, how to estimate a run before committing to it, and what the package and the app adopted from it. §7: timing a whole task with `tools/benchmark.py`. | [`test_complexity.py`](../tests/test_complexity.py), for the screening code only |
| [`benchmark-reference.csv`](benchmark-reference.csv) | Measurements (2026-12-09, 0.10.0rc4) | The reference run of `tools/benchmark.py` on the maintainer's machine, for `--baseline`. | [`test_benchmark_tool.py`](../tests/test_benchmark_tool.py), for the tool only |

Notebooks: [`pm4py_ucm_tutorial.ipynb`](../demo/pm4py_ucm_tutorial.ipynb),
[`model_families_tutorial.ipynb`](../demo/model_families_tutorial.ipynb),
[`scenario_synthesis_tutorial.ipynb`](../demo/scenario_synthesis_tutorial.ipynb).

### The web app

| Document | Kind | What it covers | Held to by |
|---|---|---|---|
| [`sessions.md`](sessions.md) | Design note (built in 0.7.1) | Saving, sharing and resuming a project: the session parameter registry, the drift guard that stops a new setting being silently dropped, file formats, migration, and the dashboards bridge. §17 is the checklist for adding a setting. | [`test_sessions.py`](../tests/test_sessions.py), [`test_sessions_registry.py`](../tests/test_sessions_registry.py) |
| [`privacy.md`](privacy.md) | Guide (V7, #186) | Pseudonymising case IDs, resources, roles and attributes, and shifting dates, before sharing: what is numbered how, the order it applies in, what a bundle ships, why it is not anonymisation. | [`test_privacy.py`](../tests/test_privacy.py), [`test_privacy_leaks.py`](../tests/test_privacy_leaks.py) |
| [`deployment.md`](deployment.md) | Guide (V7, #271) | Running the web app on a server of your own: what it does not provide (sign-in, separation between users, TLS, quotas, an audit log), what it keeps and where (the session, the shared cache, the browser), the settings an operator has (cache expiry, upload size), and what is the operator's to decide. | None: a statement of limits, checked by reading `web/ucm_app/hosting.py` and `.streamlit/config.toml` |
| [`accessibility.md`](accessibility.md) | Audit and statement (V7) | The web app against WCAG 2.1 AA: what an axe-core scan and a keyboard pass found, what is ours and what is Streamlit's, a comparison with commercial tools, the first fixes, and a draft statement. | [`test_v7_smoke.py`](../tests/test_v7_smoke.py) (the rail's link) |
| [`data_quality.md`](data_quality.md) | Guide (V7, #348) | The Data quality expander under the log's card and `pm4py_ucm.data_quality_report`: each note, what it counts, its remedy, and how the counts are taken while the log is read. | [`test_data_quality.py`](../tests/test_data_quality.py), [`test_v7_data_quality.py`](../tests/test_v7_data_quality.py) |
| [`next_steps.md`](next_steps.md) | Guide (V7, #194) | The 🧭 Next steps window: the journey, the rule table (stages, conditions, evidence, actions), how to change order, wording, thresholds and granularity, and the journey drawn as a Use Case Map from the same table. | [`test_guide.py`](../tests/test_guide.py) |
| [`tutorial.md`](tutorial.md) | Tutorial (V7, #293) | The in-app tutorial: missions and case files on the claims sample, the purple strip, My journey, the badges, the card and texts to share a completed tutorial, the progress file, the summary and the activity log as an event log; how the code is organised. | [`test_tutorial.py`](../tests/test_tutorial.py), [`test_tutorial_facts.py`](../tests/test_tutorial_facts.py), [`test_v7_tutorial.py`](../tests/test_v7_tutorial.py) |
| [`curriculum.md`](curriculum.md) | Guide (#307, #310) | The curriculum: topics that link the in-app missions and the notebook exercises, the register of capabilities with a teaching disposition each, the shape of an exercise, the three kinds of check, and what to do when a mission, an exercise or a feature changes. | [`test_curriculum.py`](../tests/test_curriculum.py), [`test_notebook_coverage.py`](../tests/test_notebook_coverage.py) |
| [`curriculum_topics.md`](curriculum_topics.md) | Index (generated) | The topics with what teaches each, and the capabilities by how they are taught, those not taught yet included. Written by `python tools/curriculum.py --docs`; never edited by hand. | [`test_curriculum.py`](../tests/test_curriculum.py) fails when it is stale |
| [`maintaining.md`](maintaining.md) | Guide (0.10.0) | Step by step: adding a mission or a case file, a notebook exercise, a capability or a topic, a Next steps card or a tip; regenerating the screenshots; the share card's logo. | The tests each step names |
| [`screenshots.md`](screenshots.md) | Guide (0.10.0) | What each screenshot in `web/PM4Py-UCM-*.png` shows, where it is used, and how to regenerate it with `tools/screenshots.py`. | None |
| [`browser_testing.md`](browser_testing.md) | Guide (V7) | The browser journeys (`tests/browser`): what they do, how to run them locally, the CI jobs for Chromium, Firefox, WebKit and the real Safari, and the checks before a release. | The journeys themselves |
| [`session_keys.md`](session_keys.md) | Reference (#305) | What the web app keeps in the session, key by key: owner, readers, lifetime, what resets it, and what each value is about; the families of keys (`cfg_*`, `_keep::`, `_draft::`, window requests). Checked against the code for 0.10.0. | None: kept up to date by the pull request that adds a key |
| [`code_export.md`](code_export.md) | Design note (built in 0.7.3; the optional LLM comment pass is not) | Exporting a session as a runnable Python script or notebook: the registry → code mapping and the property that the script reproduces what the app showed. | [`test_sessions_codegen.py`](../tests/test_sessions_codegen.py) |

Notebook: [`sessions_tutorial.ipynb`](../demo/sessions_tutorial.ipynb). The
app itself is described in [`web/README.md`](../web/README.md).

### Proposals

| Document | Kind | What it covers |
|---|---|---|
| [`ai_insights.md`](ai_insights.md) | Proposal, partly built | LLM-assisted analysis and recommendations, the grounding contract (the LLM never sources a number) and a provider-agnostic, local-first seam that the newer external-LLM route in `dashboard_suggestions.md` §3 has not been reconciled with. The two deterministic parts have shipped: the decomposition auto-tuner (`suggest_decomposition`, 0.7.7) and the partition advisor (`rank_partition_attributes`, 0.7.8). No LLM capability is built. |
| [`goal_insights.md`](goal_insights.md) | Proposal, not built | Synthesising a GRL goal model from the mined UCM and its metrics — indicators, softgoals, contribution links, per-cohort strategies, traceable to the UCM — with optional LLM naming specified in `ai_insights.md`. |
| [`mcp_server.md`](mcp_server.md) | Proposal, partly built (#164) | A local MCP server, so that an AI assistant can use the library: how to run it, a session as a saved project, the tools, how they follow the API, privacy limits and the stages. Built: logs and projects, settings, scenarios and their comparison, hot spots, the reasons for waiting, groups of cases, and the exports. Planned: estimates of a change, the check of a changed model, periods, families and dashboards. |

## Overviews

Two generated HTML pages, dated, each with its figures as standalone SVG
files. GitHub shows their source in a tree view; read them from the
published site (<https://processmining-uottawa.github.io/pm4py-ucm/architecture/>
and <https://processmining-uottawa.github.io/pm4py-ucm/goals/>, rebuilt
with the API reference on each push to `main`) or open the files locally.

| Page | Source | What it covers | Held to by |
|---|---|---|---|
| [`architecture/index.html`](architecture/index.html) | [`tools/architecture_page.py`](../tools/architecture_page.py), a diagram specification | Six diagrams: the system among its users and neighbours, the library's five layers, the flow of a log through them, the web app, the dashboards' two engines, and how the code is tested and shipped; every box links to its source; a status table comparing the code with the recorded intent. | [`test_architecture_layers.py`](../tests/test_architecture_layers.py) freezes the imports that run against the layer order; [`test_docs_pages.py`](../tests/test_docs_pages.py) fails when the page is stale |
| [`goals/index.html`](goals/index.html) | [`goals/PM4Py-UCM-goals.jucm`](goals/PM4Py-UCM-goals.jucm), a GRL model edited in jUCMNav, rendered by [`tools/goals_page.py`](../tools/goals_page.py) | The goals of the maintainer, the analysts, the developers, the development team and the system, decomposed AND/OR, with every feature and design choice rated for how it helps or hurts them; six interactive GRL graphs (click an element to see its neighbours), a contribution matrix, a catalogue with sources. The tool only: papers and presentations are out of scope. | [`test_docs_pages.py`](../tests/test_docs_pages.py): the model is consistent for jUCMNav and the page is up to date |

To update either, edit its source and run the generator (`python
tools/architecture_page.py`, `python tools/goals_page.py`); `--check` says
whether a regeneration is needed. The goal page draws its graphs from the
coordinates stored in the `.jucm`, so rearranging a graph in jUCMNav is
enough to change the figure.

## The UCM class diagram

The Python object model in one picture — definitions and references, maps,
path nodes, components, stubs and their bindings, variables and scenarios:

- [`ucm_class_diagram.svg`](ucm_class_diagram.svg) — vector, paper-ready
- [`ucm_class_diagram.png`](ucm_class_diagram.png) — preview
- [`ucm_class_diagram.puml`](ucm_class_diagram.puml) — PlantUML source, to
  re-render or extend

## API reference

The API reference is generated from the docstrings, not kept here. It is
published at <https://processmining-uottawa.github.io/pm4py-ucm/> and
redeployed on each push to `main`. To build it locally:

```bash
pip install pdoc
pdoc pm4py_ucm pm4py_ucm.algo pm4py_ucm.api pm4py_ucm.objects pm4py_ucm.util pm4py_ucm.visualization -o docs/api
```

Then open `docs/api/index.html`. The output directory is git-ignored.

## Adding or changing a document

- **Open with what it is.** A status line under the title — contract, design
  note, measurements or proposal, and whether it is built — saves the reader
  from finding out halfway down. Update it when the feature ships.
- **Links are checked.** `tests/test_release_consistency.py` fails on a local
  link or image that does not resolve, in every `docs/*.md` and in the
  READMEs. Relative links are fine here; only the root README needs absolute
  GitHub URLs, because PyPI renders it.
- **List it.** Add the document to the tables above and to the
  *Documentation* section of the root README.
- **Keep confidential logs out.** Measurements on non-public logs appear as
  aggregate counts under neutral labels, as in `miner_performance.md`.
