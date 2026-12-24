# Python code export from a session

**Status:** design note, built (0.7.3, dashboards in 0.7.4, simulation in
0.8.0; `web/sessions/codegen.py`, exposed in the app's **Save…** window as
*Python pipeline*; before V7, the **Project** group's *Export as Python*). The emitter, the scenario, simulation, family and
dashboards pipelines, the `.py` and `.ipynb` flavours and the reproduction
tests all ship. Not built: the optional LLM comment pass (§7).

![A Jupyter notebook exported from a session and run: the mining cell's code, its output line, and the mined BPMN model with its heat-map drawn inline](../web/PM4Py-UCM-Notebook.png)

## 1. Thesis

A GUI analysis is a black box; a script is a white box. pm4py-ucm already
stores a session as a **config-only declarative spec** — the session
parameter registry (`web/sessions/registry.py`, see
[`sessions.md`](sessions.md) §5) plus the `ProjectDoc`, where *only inputs
are stored and every derived artifact recomputes*. That spec **is** the
pipeline. So code export is a **deterministic template emitter** that walks the
registry and emits public-API calls — **no LLM in the core** (an LLM-authored
pipeline would be non-reproducible, the opposite of the goal).

Because `config-vs-derived` is enforced, the exported script is a **faithful
replay**: run it and it reproduces the *same* `.jucm` / report / dashboard
the GUI produced — not an approximation (§8 says exactly what is tested).

## 2. Business value

1. **Reproducibility & auditability** — "show me exactly how you got this" is
   mandatory in regulated / academic work. The script is the provenance record,
   and the registry guarantees it is complete.
2. **Operationalisation** — turn a one-off exploration into a scheduled job:
   re-run monthly on fresh data, regenerate dashboards/reports. The
   "graduate from GUI to pipeline" maturation path.
3. **Handoff & version control** — ship a colleague a script, not a click-path;
   diff two analyses; code-review a pipeline.
4. **Personalised tutorial** — the emitted script is the best teaching artifact:
   the library API by example, on the user's own log and choices. It extends the
   project's notebook pedagogy automatically.
5. **Extensibility escape hatch** — once in Python over a public, pip-installable
   API, the user can add custom metrics or wire into any data stack. The GUI
   ceiling stops being an adoption blocker.

## 3. Originality

- Most GUI analytics tools export **nothing**, or a **proprietary/opaque**
  config (Celonis PQL; KNIME/Alteryx workflow formats). Emitting **plain,
  runnable Python over a public API** is portable with **zero lock-in**, and it
  drops straight into the broader PM4Py ecosystem.
- The registry makes it a **deterministic replay**, which is stronger than
  "export approximates what you did."

## 4. The mapping (registry → code)

Nearly 1:1 with the public API (`pm4py_ucm.__all__`). Every value becomes an
upper-case constant in the script's `CONFIG` block (`NOISE_THRESHOLD`,
`FILTER_SPEC`, …), which is the part a user edits. The block is written
from the registry (#204): each `Param`'s `export` gives its section
(`core`, or `scenarios` / `family`, written only with that step), the
Python literal of its value and the comment above it, in registry order;
`NotExported("why")` leaves a parameter out. The pipeline code that *uses*
the constants is hand-written, below:

| Session config | Emitted code |
|---|---|
| `LogRef` (name, kind, CSV columns) | `DEFAULT_LOG`, `LOG_KIND`, `CSV_COLUMNS` and an inlined `read_log(...)` — XES, zipped XES or CSV, sniffing encoding and delimiter as the app does. `read_log(..., report=notes)` fills `notes` with the data-quality report of the reading (`pm4py_ucm.profile_table` on the raw table, then `pm4py_ucm.data_quality_report`, #348), and `run()` prints it with `format_data_quality`: the notes of the app's *Data quality* expander |
| `filter_spec` (incl. `rename_map`, `attr_expr`) | inlined `apply_log_filters(log, FILTER_SPEC)` (see §6a) |
| `split_attribute` | when set, `run_model` calls `discover_ucm_by_attribute(log, SPLIT_ATTRIBUTE, …)` instead of mining one tree |
| `noise_threshold`, `notation`, `decomposition` | `mine_tree(log)`: the inductive miner chosen with `PM4PY_UCM_MINER`, at `noise_threshold=…`; then `discover_ucm_inductive(log, parameters={"process_tree": tree, …}, decomposition=…)`; `notation` is the `style=` of every render |
| `resource_attribute`, `min_support` | an inlined `resource_params()` that builds the `resource_attribute` / `resource_parameters` keys passed in `parameters` |
| `overlay_nodes`, `overlay_edges`, `overlay_replay`, `overlay_heatmap*` | `annotate_performance(...)` (+ heat-map render args). When a `traversal_*` metric is selected the script first calls `compute_traversal_stats(tree, log)` and passes it — the emitted `wants_traversal()` helper gates that, so a session without those metrics pays nothing. |
| `cost_columns`, `currency` | `COST_COLUMNS` / `CURRENCY` and an inlined `cost_params()`, passed as `parameters` to `annotate_performance`, `compute_family_stats` and the split miner, as `cost_columns=` to `discover_handover`, and as `cost_columns=` / `currency=` to `build_fact_table` |
| `business_calendar`, `clock` | `BUSINESS_CALENDAR` / `CLOCK` and an inlined `calendar()` (the calendar when `CLOCK` is `"working"`): `cost_params()` hands it to the overlay, the family statistics and the split miner, `run_handover` to `discover_handover`, and `priced_cost_model()` gives it to a `COST_MODEL` on working time |
| `cost_model` | `COST_MODEL` (a dict, or `None`): `apply_log_filters` prices the events with it first (`apply_cost_model`, column `cost:model`), and `cost_columns()` / `cost_params()` hand the consumers that column, alone or after `COST_COLUMNS`, as its `source` says |
| `privacy_min_group` | `PRIVACY_MIN_GROUP` and `write_export_check(log)`: `pm4py_ucm.export_check` on the filtered log, the findings printed and the column table in `export_check.csv`; skipped unless `FILTER_SPEC` has the privacy step |
| `handover_*` | `run_handover(log)`: `discover_handover(log, RESOURCE_ATTRIBUTE, tree=…)` on the same noise-thresholded, pruned tree, then `handover_svg(net, colour_by=HANDOVER_COLOUR, min_count=HANDOVER_MIN_COUNT)` into `handover.svg` and the pairs into `handover.csv`; skipped unless `HANDOVER_MINED` (the session mined it), and on a split model (as in the app). A dashboard that pins the network or reads a `handover*` metric mines it again for the page inside `run_dashboards`, whole. |
| `family_*` | `discover_ucm_family(...)`, `write_ucm_family`, `save_vis_ucm_family`, `assemble_ucm_family`, `compute_family_stats`, `write_family_report` |
| `scenario_*` | `discover_scenarios(...)` on the same noise-thresholded tree + `write_variants_report` / `write_case_variant_map` / `write_condition_mining_report` |
| `simulation_*` | `traverse_all(ucm_s)` + `coverage(...)` / `compare(...)`, rendered through `coverage_render` / `comparison_render` into `simulation.svg` plus a summary CSV — **and** `filter_log_by_variants(...)` into `simulation_log.csv` / `.xes`, the log cut down to the selected variants, because in the app the same picker chooses what to highlight and what to keep. Emitted only with the scenarios section, since it replays the scenarios that section synthesizes. |
| `ProjectDoc.dashboards` | a `DASHBOARDS` constant + `run_dashboards(log, ucm)` (see §6b) |
| `active_view`, `compare_*` | not emitted — view state with no effect on the pipeline. `csv_columns` is emitted from the `LogRef`. |

## 5. Architecture

- A **Streamlit-free emitter** at `web/sessions/codegen.py`, unit-testable like
  the rest of `web/sessions/` — input is a `ProjectDoc`, output is a `str`:
  `generate_script(doc, *, out_dir="pm4py_ucm_output", include_scenarios=False,
  include_family=None, include_dashboards=None)`, and `generate_notebook(...)`
  with the same arguments.
- Ordered **blocks** (header → imports → config → helpers → model → scenarios
  → simulation → family → dashboards → `run` → `__main__`). Family and
  dashboards default to *auto* (on when the session picked family attributes
  / carries dashboards); scenarios are opt-in at the API, because a scenario
  re-mine is costly and a session carries scenario settings even when the
  view was never used. The app's three check-boxes default to on; a section
  the session did not use is a no-op at run time.
- **Two output flavours**: a `.py` script and a `.ipynb` notebook (same
  blocks, wrapped differently) — the notebook doubles as the personalised
  tutorial.
- **Parameterised entry point**: `run(log_path=DEFAULT_LOG)` plus an
  `argparse` main — `python pipeline.py [log] [--out DIR]` — so the pipeline
  is directly automatable on a new log, with the session's log as the default.
- **Deterministic**: the same project always emits the same text. The
  `GENERATOR_VERSION` written in the header is held equal to the package
  version by a test.

## 6. What the emitter had to carry

Two things the emitter needs live in the app, not the library.

**(a) Filters + rename — inlined.** `_apply_log_filters` (and the rename map
inside `filter_spec`) live in the Streamlit app. The alternative was a shared
helper that both the app and the generated script import; it would either
couple the library to a web concern or make the script import from `web`. So
the emitter inlines faithful copies of `read_log`, `apply_rename`,
`apply_log_filters`, `resource_params` and `_coerce_str_object` into the
generated script, which is therefore **self-contained and portable** — it
needs only `pandas` / `pm4py` / `pm4py_ucm` on the path, nothing from this
repo. **Drift is guarded two ways:** the golden test (§8), and a dedicated
test that parses the app's `_apply_log_filters` for the `filter_spec` keys it
reads and asserts every one appears in the emitted transform — so a new app
filter can't be silently dropped from generated scripts. (This caught exactly
that: the **cycle-time percentile** filter `duration_pct`, added to the app
after the exporter, was not in the inlined copy; it is now mirrored.)

**The heat-map is reproduced in the exported artifacts.** The emitter emits
`OVERLAY_HEATMAP` / `OVERLAY_HEATMAP_SCOPE` and inlines `model_heat_params()` /
`report_heat()` helpers (mirroring the app's `_model_heat_kwargs` /
`_heat_classic_kwargs` / `_heat_svg_kwargs`, including the shared cross-member
span for the `"family"` scale), which thread the colour/thickness into
`save_vis_ucm` (model PNG), `save_vis_ucm_family` (grid PNG) and
`write_family_report` (the HTML report's embedded per-cell images, through
its `heat=` argument) — so an exported analysis looks like what the user
saw. The performance **sub-lines** are carried regardless (they ride in the
`.jucm` metadata via `annotate_performance`).

**The replay opt-out travels with the metrics, and stays a live switch.**
`OVERLAY_NODES` / `OVERLAY_EDGES` hold the metrics the session *picked*;
`OVERLAY_REPLAY` holds whether it allowed the traversal replay. An inlined
`_effective_overlays()` resolves the pair at **run time** into the
`NODE_METRICS` / `EDGE_METRICS` the pipeline annotates with, swapping each
traversal metric for its event-based counterpart when the replay is off —
exactly the substitution the app makes at render time, so the script
reproduces what the user saw and `wants_traversal()` correctly skips the
replay. Resolving late rather than baking the fallback into the emitted
constants is deliberate: flipping `OVERLAY_REPLAY = True` in the generated
script recovers the conserving counts without re-picking any metric, which
is the sort of edit the export exists to make possible.

**(b) Dashboards — no new module was needed.** The dashboards engine is a
reusable library package (`pm4py_ucm.algo.dashboards`) that exposes
`build_fact_table` + `write_dashboard`; only the interactive *builder* lives
in the app. And a project already **carries its dashboard specs**
(`ProjectDoc.dashboards`, the versioned island-registry envelope). So the
emitter unwraps the specs at emit time into a `DASHBOARDS` data constant, and
emits `run_dashboards(log, ucm)` that builds the fact table over the same
filtered log and calls `write_dashboard(...)` **once** with the whole registry
(`dashboards=` / `active=`) → **one** self-contained interactive
`dashboards.html` whose read-only header switcher moves between the
dashboards. The page opens on the dashboard the project left active, in the
reader's colour palette it saved (`DASHBOARDS_ACTIVE`, `DASHBOARDS_PALETTE`),
as the app's own *Export* does. When a dashboard segments or filters by
behavioural variant (a segment axis, the *field* of a widget or dashboard
filter equal to `attr:behavioural variant`, or a formula's
`attr("behavioural variant")`; titles and filter values do not count), the
script first clusters
the log on the same noise-thresholded tree, so its `v1`, `v2`, … are the
app's. That and a pruning that drops cases are the only reasons the
dashboards, and so `--check-targets`, mine a tree; a pinned hand-over network
mines its own. The mined UCM is rendered to SVG for both
notations (with the heat-map) and passed as `renders` / `model_svg` **only
when a dashboard actually pins the model**, so a pinned-model widget shows the
model instead of a grey box and nothing is embedded for dashboards that don't
display it.

Every raster artifact is also written as **vector `.svg`**: `run_model` writes
`model.svg` next to `model.png`, and `run_family` writes `family_grid.svg` next
to `family_grid.png` (with the heat-map).

**The notebook is an interactive tutorial, not a single `run()`.** The `.py`
keeps the function-plus-`run()` structure (good for automation); the `.ipynb`
instead defines each stage and **immediately invokes it**, showing the
intermediate result inline — the loaded log (`.head()`), the case counts before
and after filtering, the mined model image, the variants table, the family grid,
the dashboard file list — so the notebook reads like a personalised walkthrough.
It is emitted as nbformat 4.5 JSON by hand, cell ids included: 4.5 requires them,
and Jupyter's habit of patching a missing one in is documented to end. The ids
are **positional**, not random, so exporting the same project twice still yields
byte-identical files.

## 7. What is not built

- **LLM-generated docstrings/comments** for the emitted script. If added, it
  stays optional and outside the emitter, which must remain deterministic.
  How an LLM would be involved at all is the stance question recorded in
  [`ai_insights.md`](ai_insights.md) §3.
- **A shared transform helper** in place of the inlined copy (§6a). The
  inlined copy is guarded, so this is a matter of tidiness, not correctness.

## 8. Testing — the golden property

Two layers (`tests/test_sessions_codegen.py`):

1. **Structure, fast.** The emitted script compiles, is deterministic (same
   input, same text), carries each config value, and emits each optional
   section only when asked. The notebook is valid nbformat 4.5 with stable
   cell ids.
2. **Golden.** Build a `ProjectDoc` for a bundled sample + config, emit the
   script, run it in a subprocess, and assert its `model.jucm` equals what
   the same public-API pipeline produces directly — byte for byte once the
   exporter's wall-clock `created` / `modified` stamps are neutralised. A
   second golden test does the same for the simulation partition.

Drift guards, derived from the registry (#204): every `Param` has an
`export` — an `Export`, or `NotExported` with a reason (today `csv_columns`,
emitted from the `LogRef`; `compare_a`, `compare_b`; `active_view`) — so
the emitter can't silently fall behind a new setting; every exported
constant is in the CONFIG block *and* used by the pipeline code below it (a
constant nobody reads is a bug); scenario and family constants appear only
with their step. And the emitted transform must cover every filter key the
app reads (§6a).

What the golden test does **not** do is drive the Streamlit app: it compares
against the public-API calls the app makes, and the inlined-transform guard
covers the part of the app's pipeline that is not public API.

## 9. UI

**Python pipeline** is the third card of the **Save…** window (V7, #189),
beside *Settings only* and *Bundle* — the same `_proj_values` gather feeds the
emitter. Three check-boxes (scenario synthesis, model family, dashboards; all
on by default) choose the sections, and one button downloads
`<name>_pipeline.zip` holding both `<name>_pipeline.py` and
`<name>_pipeline.ipynb`, where `<name>` is the window's name field (the log's
name until changed).

## 10. Questions settled during the build

- **Log handling in the emitted script:** it references the session's log by
  file name (`DEFAULT_LOG`) and takes any path on the command line; it does
  not read a project bundle.
- **`.py` vs `.ipynb`:** both, in one zip — the script for automation, the
  notebook as the tutorial.
- **Shared transform helper:** not adopted; the transform is inlined (§6a).

## 11. Monitoring: the script as a target check (#165)

A script exported from a project that carries dashboards can check their
**targets** instead of doing the full run, and say the result in its exit
code. Any scheduler can then run it on the latest log and raise the alarm
itself: no server and no alerting service in the tool.

```
python pipeline.py latest.xes --check-targets
python pipeline.py latest.csv --check-targets --fail-on warn --json targets.json
python pipeline.py latest.csv --check-targets --since 2026-11-01
```

| Option | Meaning |
|---|---|
| `--check-targets` | Check every target that is switched on in the saved dashboards; print one row per target (dashboard, widget, goal, actual, state). |
| `--fail-on warn\|breach` | `breach` (the default) fails on a **missed** target; `warn` also on one **at risk**. |
| `--json PATH` | Also write the result as JSON. |
| `--since DATE` | Only the cases whose first event is on or after `DATE` (UTC when it names no zone): a rolling window over a growing log. |

| Exit code | Meaning |
|---|---|
| `0` | Every target is met (or, without `--fail-on warn`, at worst at risk). |
| `1` | A target is missed (with `--fail-on warn`: missed or at risk). |
| `2` | The check could not be done: a bad command line, an unreadable log, no case left after `--since`, or **no target switched on**. A monitor that measured nothing does not report success. |

What it does and does not do:

- The log goes through the project's own filters and renames, then the
  dashboards' fact table is built as in a full run, so the numbers are the
  dashboards' numbers.
- **The model is not mined.** `dashboards.html` is still written to the
  output folder (`--out`), so a failed check leaves the page that shows
  why; a widget that pins the model shows its placeholder there.
- A segmented widget counts as its **worst segment**: one country over
  its limit fails the check even when the overall figure is fine.
- A target with nothing to measure (no case passes the widget's filter)
  reads `NO VALUE` and does not fail the check.
- `--fail-on`, `--json` and `--since` without `--check-targets` are a
  usage error, not a full run that ignores them.
- The notebook flavour has no such cell; call the library function below.

The JSON:

```json
{
  "log": "latest.csv", "since": null, "cases": 4, "events": 8,
  "fail_on": "breach", "worst_state": "missed", "exit_code": 1,
  "targets": [
    {"dashboard": "Service", "dashboard_id": "d1", "id": "w1",
     "title": "Case duration", "goal": "≤ 6 d", "actual": "5.3 d",
     "value": 5.25, "state": "met", "nCases": 4}
  ]
}
```

`state` is `met`, `risk` or `missed`, or `null` for a target with no value.

**In a notebook or another script**, the same check is three functions of
`pm4py_ucm.algo.dashboards`:

```python
from pm4py_ucm.algo.dashboards import (
    build_fact_table, check_targets, targets_exit_code, targets_report)

table = build_fact_table(log_df)
rows, worst = check_targets(dashboards, table)   # dashboards: [{id, name, specs, filters}]
print(targets_report(rows))
code = targets_exit_code(worst, fail_on="breach")   # 0 or 1
```

**cron**, every morning at six, with a mail on failure:

```
0 6 * * *  cd /srv/claims && python pipeline.py export/latest.csv --check-targets --json targets.json || mail -s "Claims targets" ops@example.org < targets.json
```

**GitHub Actions**, on a schedule; the job fails when a target is missed:

```yaml
on:
  schedule:
    - cron: "0 6 * * 1-5"
jobs:
  targets:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with: {python-version: "3.12"}
      - run: pip install "pm4py-ucm[pm4py]"
      - run: python pipeline.py data/latest.csv --check-targets --json targets.json
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: targets
          path: |
            targets.json
            pm4py_ucm_output/dashboards.html
```

Both examples are illustrations: they were written from the options above
and have not been run on a scheduler.
