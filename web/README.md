# pm4py-ucm web front-end

A [Streamlit](https://streamlit.io) front-end for the `pm4py-ucm` package,
deployed at <https://pm4py-ucm.streamlit.app/>. Open an event log (XES,
CSV, Excel or Parquet, or a wide table with one row per case), mine a
process model and show it in **BPMN** or as a **Use Case Map**, then
synthesize and simulate executable **scenarios**, compare **model
families**, look at who hands work to whom in the **organisation**, put
costs and working time on everything, and build interactive
**dashboards** — downloading `.jucm`, standard **BPMN 2.0**, CSV, SVG/PNG,
self-contained HTML and a runnable Python pipeline along the way.

This page describes **V7**, the app since release 0.10.0:
[`streamlit_app_v7.py`](streamlit_app_v7.py), with its code in the
[`ucm_app/`](ucm_app) package. [`streamlit_app.py`](streamlit_app.py), the
deployment's main file, is a shim that runs it. Every older app,
`streamlit_app_v6.py` included, is deprecated — see
[Deprecated app versions](#deprecated-app-versions).

![The Model view: the insurance claims model in BPMN notation, a root map and its plug-in maps, the roles as coloured lanes, activities shaded by service time and arcs thickened by the cases walking them; the toolbar (Notation, Height, Export, Pin) above it and the rail on the left](PM4Py-UCM-Model.png)

- [Run locally](#run-locally)
- [A short tour](#a-short-tour)
- [Using the app](#using-the-app): [open a log](#1--pick-or-upload-a-log) ·
  [columns](#2--column-mapping-csv-excel-and-parquet-uploads) ·
  [cost screen](#3--the-cost-screen) · [the rail](#4--the-rail) ·
  [Model](#5--model) · [Scenarios](#6--scenarios) · [Family](#7--family) ·
  [Organisation](#8--organisation) · [Dashboards](#9--dashboards) ·
  [projects](#10--save-share--resume-a-project) ·
  [Next steps and the tutorial](#11--next-steps-and-the-tutorial)
- [Deploy to Streamlit Community Cloud](#deploy-to-streamlit-community-cloud)
- [Robustness & security notes](#robustness--security-notes)
- [Deprecated app versions](#deprecated-app-versions)
- [Layout](#layout)

## Run locally

Requires Python 3.11+ and the [Graphviz](https://graphviz.org/download/) `dot`
binary on `PATH` (the layouter shells out to it).

From the repo root:

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS/Linux

pip install -r web/requirements.txt
streamlit run web/streamlit_app_v7.py
```

Streamlit opens `http://localhost:8501`.

`web/requirements.txt` holds what the app needs beyond the package:
`streamlit` (1.68 or later, below 2), `pm4py` (an optional extra of the
package, so it is listed explicitly), `openpyxl` and `pyarrow` (the Excel
and Parquet readers) and `-e .`, the package itself with its core
dependencies. `-e .` resolves against pip's working directory — the repo
root, both locally and on Streamlit Cloud — so a change to the library is
picked up on the next rerun (locally) or deploy (on the Cloud). The
launcher reloads the `ucm_app` modules, the library and the bridges when
their source changes, so an update needs no reboot.

## A short tour

The page has three parts.

- **The view bar**, at the top of the main area, groups the views. Under
  **Process (UCM)**: **Model**, **Scenarios** (tabs *Scenarios*,
  *Conditions*, *Simulation*), **Family** (tabs *Cells*, *Compare*,
  *Report*) and **Organisation** (tabs *Hand-over network*, *Performers*,
  *Rates & calendar*, *Authorisation*). Under **Analytics**:
  **Dashboards**. Under **Guide**: the amber **🧭 Next steps** button and
  the purple **Tutorial** button. On a phone the bar becomes two
  dropdowns, group then view. A saved project or link that names the old
  *Compare* view opens the Family view on its Compare tab.
- **The rail** (the sidebar) holds what applies to every view, top to
  bottom: the log's card with its **Data quality** expander; **Open…** and
  **Save…**; **Log columns & costs…**, **Cost model…** and **Business
  calendar…** (with the *Durations* switch, around the clock or working
  time, once a calendar is set); **Rename activities…** and **Filter the
  log…**; the inductive miner's noise threshold and **Infrequent paths**;
  **Decomposition** and **Split by attribute…**; **Performance overlay…**.
- **Windows.** Every button whose label ends in "…" opens a window over a
  *draft* of its settings: nothing changes until **Apply** (*Apply &
  re-mine* in the filter window), and *Cancel* or closing the window drops
  the draft.

Every setting of the rail is global: the views, their exports, the saved
project and the exported Python script all work on the same renamed,
filtered log with the same miner settings.

The same model as a Use Case Map, with components for the roles and the
heat-map on responsibilities and paths:

![The same claims model drawn as a Use Case Map: role components as rectangles, responsibilities as crosses, OR-forks as dots, with the same heat-map on responsibilities and paths](PM4Py-UCM-Model-UCM.png)

## Using the app

### 1 · Pick or upload a log

**Open…** (at the top of the rail, and on the start page) opens one window
for everything that can be opened:

- **From your computer** — drop a log or a saved project; the window
  recognises which. Logs:
  - **`.xes`** / **`.xes.gz`** — opened directly.
  - **`.csv`** / **`.tsv`** (or either gzipped) — the window asks for the
    columns next (step 2).
  - **`.xlsx`** / **`.xlsm`** / **`.xls`** — an Excel workbook, read with
    `openpyxl`; the same column step, with a **Worksheet** picker when the
    workbook has several sheets. Dates may be Excel dates, text or serial
    numbers.
  - **`.parquet`** — read with `pyarrow`; the same column step.
  - **`.zip`** — holding one `.xes` / `.xes.gz` (opened directly), or one
    `.csv`, `.xlsx` or `.parquet` (unwrapped and mapped like the bare
    file). Folders and Mac `__MACOSX` entries are ignored.

  Projects: `.ucmproj.json` (settings) or `.ucmproj.zip` (a bundle with
  its log), see step 10. Under the drop zone the window says where an
  uploaded log goes, lists the **recent projects** kept in this browser,
  and offers **Convert a wide table (one row per case)…**.
- **Bundled samples** — whatever is in [`web/samples/`](samples), each
  with a line on what it is, its size and what it shows: claims payment,
  issue tracking, procure-to-pay (start and complete timestamps), a refund
  process, a developer-activity log, `CitizenJourneys` (55 government
  services in one log, the split advisor's reference) and `ClaimsWide` (a
  wide table to convert). Drop a `.xes`, `.xes.gz`, `.zip`, `.csv`,
  `.xlsx` or `.parquet` file in that folder and it appears on the next
  start, named after the file.

The Excel and Parquet readers are optional extras of the package
(`pip install pm4py-ucm[excel]`, `pm4py-ucm[parquet]`); they are listed in
[`requirements.txt`](requirements.txt), so the deployed app has both.
Without one, opening that format says which package to install.

The upload cap is **1 GB when running locally** and **75 MB on the public
Community Cloud deployment**. The server layer allows 1 GB everywhere
([`.streamlit/config.toml`](../.streamlit/config.toml)); the app enforces
the tighter 75 MB when it detects Community Cloud. A self-hosted deployment
gets the 1 GB ceiling.

After you choose, the window closes at once and the page says what is
opening; a **Reading …** box names each step (parsing, profiling) and the
counts it found, and mining shows its own progress. Once read, the log's
bytes are cached for the session, so changing a setting re-uses them.

**Wide tables.** A table with one row per case and a timestamp column per
milestone (`received_at`, `approved_at`, …) is converted into an event log
when it is opened: pick the case column and the milestone columns in
order, each with an optional resource and start column. The layout can be
saved as `<log>.wide.json` and loaded again with the file. The window also
notices a table that looks wide and offers the conversion. The library
side is `pm4py_ucm.wide_to_long` (see the main README).

### 2 · Column mapping (CSV, Excel and Parquet uploads)

For a table, the Open window shows a preview with each column's role in
its header, and these choices (later edited in **Log columns & costs…**):

| Field | Required? | Notes |
|---|---|---|
| Case id | ✓ | Trace identifier, kept as written (only an empty cell is missing). |
| Activity | ✓ | Event name. |
| Timestamp | ✓ | ISO-8601, most other date formats, integer epochs, Excel dates, or Excel serial day numbers. With a start timestamp mapped, this is the completion. |
| Role (optional) | — | Read as `org:role` for performer mining. |
| Resource (optional) | — | Read as `org:resource` for performer mining. |
| Start timestamp (optional) | — | When each event started. Makes the log an **interval log**, so service and waiting times are available. |
| Cost columns (optional) | — | Numeric columns holding a cost per event; their sum is the event's cost. Columns named like a cost are picked for you. |
| Day-first dates | — | Read `03/06/2024` as 3 June, not 6 March. ISO dates and numeric stamps are unaffected. |

Sensible defaults are auto-detected from common column names
(`case:concept:name`, `concept:name`, `time:timestamp`, `org:role`,
`Resource`, `Assignee`, `start_timestamp`, …). A timestamp column in which
fewer than half of the values read as dates is refused, naming the column;
so is a start column that does not read, or a pair where most starts are
after their completion (the two columns swapped). A few late starts are
kept, with a warning: those events count from their completion. Every
other column stays in the log as an attribute, for filters, families and
splits. The file may be comma-, semicolon-, tab- or pipe-delimited, in
UTF-8 (with or without BOM), UTF-16 or Windows-1252.

**Log columns & costs…** in the rail reopens the columns, and adds the
**performers** — which event attribute names who executes each activity
(`org:role`, `org:resource`, another attribute, or a comma-separated
fallback list; or none), with a **Min support** below which an activity is
left unbound — and the **cost columns**. The performers become the
components of the map and the nodes of the hand-over network.

#### Data quality

Under the log's card in the rail, the **Data quality** expander says what
reading the log did to it, one line per note with its count: rows left
out and why, values kept or changed (case ids kept as text, time zones,
day-first or month-first dates, late starts), columns read under the
standard names, and what the log holds (duplicate rows, start and end
rows, repeats, overlaps, events without a performer). It opens the first
time a log is opened in the session; where a filter is the remedy, a note
has the button of the Next steps card that applies it. Every note is
described in [`docs/data_quality.md`](../docs/data_quality.md).

### 3 · The cost screen

On a log with a large alphabet or near-unique cases the miner can run for
minutes, or not finish. The app screens the log **before** mining and, when
it looks expensive, stops to say so rather than spending the time silently.
Most logs pass the screen and never see it.

The verdict is a **reason, not an ETA** — the statistics that rank logs
correctly cannot time them. The panel shows activities / cases / events /
variants (as *kept / original* once a filter is on) and what tripped the
screen. Reducing the log is the only remedy that keeps the model usable;
faster miner settings return a flower model with every activity and no
control flow, which leaves nothing to cluster or synthesize from.

The screen offers two one-click reductions next to **Mine using my
filters**:

* **Keep the 2,000 most frequent variants** — drops rare *behaviour*,
  keeping every activity. Usually the bigger win.
* **Keep the 50 most frequent activities** — drops rare *activities*.

Both apply, in either order, and each re-checks the log afterwards. Each
appears in **Filter the log…** with its own *Remove* button and travels in
a saved project. Each is recorded as **what it selected** (the cases, or
the activities), not as "top N by rank", so a later filter can never
silently widen it.

**The replay gate.** The replay-based metrics (coverage, traversal counts)
are a second pass that on a big log dominates everything. Unlike mining,
that cost *can* be measured, so the app probes rather than guesses; when
the probe does not finish you are told the estimate and can compute the
metrics, drop them, or defer. **Skip replay-based metrics for this log**
makes that choice up front. With *Split by attribute…* set, the screen and
the estimate are per value.

### 4 · The rail

#### Filter the log…

**Filter the log…** opens a window over a *draft* of the filters: nothing
is re-mined until **Apply & re-mine** (*Cancel* drops the draft, *Reset
all* clears it). The button shows how many filters are on.

![The Filter the log window on its Time window tab: a histogram of case starts per week with the chosen window in red, the From and To dates, and the five ways a case can count as in the window](PM4Py-UCM-Filter.png)

At the top, a **live summary** of what the draft keeps — cases, events,
activities and variants, each against the whole log. Below, one tab per
kind of filter, **in the order they apply**, each with a badge counting
its filters:

- **Privacy** — pseudonymise case IDs, resources, roles and chosen
  attributes, and optionally shift the dates, before anything else; see
  [`docs/privacy.md`](../docs/privacy.md). It protects the log a bundle
  carries and the settings that name its people; it is not
  anonymisation.
- **Cleaning** — **Repeated events** (collapse runs of the same activity
  in a case into the first, the last or one merged event), then whole
  cases judged as recorded: **Complete cases** (start and end activities),
  **Trace length**, and **Cases with / without an activity**.
- **Cases (ƒ)** — a predicate over the case in the
  [ƒ language](#the-ƒ-custom-formula-language), e.g.
  `attr("Channel") == "Web" and duration() > 5`, or `starts_with("A")` /
  `ends_with("Y", "Z")`. It applies before the Activities tab, so excluding
  an activity there does not change what `contains` or `duration()` say.
  The tab lists the log's attributes with their values or ranges and
  offers examples built from the log. An expression that cannot select
  anything (an attribute the log lacks, a value never taken) is an error
  to fix, never an empty log.
- **Activities** — a cumulative curve of the events kept by the most
  frequent activities, a rank slider, a search with *Exclude matches* /
  *Keep only matches*, and a table to untick activities, with a *why out*
  column. The one-click activity reduction appears here.
- **Time window** — *From* / *To* over a histogram of case starts, and
  which cases count as in the window: *Inside*, *Touching* (the default),
  *First event in*, *Last event in*, or *Trim to the window*.
- **Cycle time** — a percentile band over each case's end-to-end duration,
  with the durations it keeps.
- **Variants** — a rank band over the trace variants, with a *top variants
  covering (% of cases)* box. The one-click variant reduction appears
  here.

The rename comes first, then the tabs in that order. A test holds the
window, the app and the exported Python script to that one order. The
Model view's counts then read **selected / total**.

#### Rename activities…

Relabel or merge activities before the miner runs (give two activities the
same new name to merge them). The map can be seeded from a CSV / JSON file
(a header line `original,new` or `old,new` is skipped) and exported as
JSON.

#### Inductive miner — noise threshold

The IMf (*Inductive Miner — infrequent*) threshold. `0.0` keeps every
observed behaviour (perfect fitness, often noisy diagrams); higher values
filter out rare behaviour. **0.2 is the default**; a useful range is
roughly 0.1–0.4.

#### Infrequent paths

Tick **Infrequent paths** to remove from the mined model the branches few
cases take: **Minimum branch share (%)** at the decision point, **Minimum
cases per branch**, and **Drop the cases on removed paths** (off: they stay
and count as not fitting; on: they are left out of every count, scenario,
dashboard and export). Forks and joins left with one branch disappear; the
most frequent branch of a choice is always kept. In a split model and in
the Family view each model is judged on its own cases. Details in
[`docs/infrequent_paths.md`](../docs/infrequent_paths.md).

#### Decomposition

- **off** — single flat map.
- **auto** (default) — a root map plus plug-in maps, with the map size
  fitted to the mined tree's shape (`suggest_decomposition`).
- **Pre-set: Max=8/Min=4** and **Pre-set: Max=6/Min=3** — fixed sizes.
- **Custom** — opens the **Custom decomposition** window (the ✎ beside the
  box reopens it): *Largest map*, *Smallest plug-in* and *Balance*
  sliders, *Start from* buttons, and a preview of the maps with their
  activity counts.

Every mode decomposes on every operator kind; a saved project that turns
an operator rule off is honoured, with a note and a button to cut on every
operator again. See the main README's
[Hierarchical decomposition](../README.md#hierarchical-decomposition)
section for what each key does.

#### Split by attribute…

For a log that mixes several processes, such as many services in one
file. The window shows the **split advisor**'s verdict and, under *Every
candidate*, each categorical case attribute with the evidence that it
separates different processes (activities exclusive to one value, the
vocabulary a value uses, control-flow divergence; verdicts *split*, *split
or family* or *weak*). The advisor runs only when the window opens. With
an attribute picked, the Model view mines **one model per value** under a
root map with one stub per value; the button then reads *Split by:
attribute (n values)*. The Scenarios view keeps the single model of the
whole log. On the bundled **CitizenJourneys** log the advisor names
`service` as 55 separate processes.

#### Performance overlay…

The window picks up to two activity metrics and two edge metrics
(traversal counts, frequency, coverage, service / waiting / sojourn times,
an OR-fork branch's share, costs, a branch's cost …), shown as a small
grey sub-line, with a preview. Every available metric is written to the
`.jucm` as jUCMNav metadata, whichever two are shown.

*Which count?* `traversal_frequency` / `traversal_percentage` count how
often the log **walks the model**, by replaying the log on the mined
process tree, so they **add up**: an activity's count equals the count on
its own edges, every branch of a parallel fork carries the fork's inflow,
and a choice's branches sum to it. `frequency` counts events and
directly-follows pairs, which on a model with parallel or skipped branches
is much smaller than the real flow. Untick **Replay the log for traversal
counts** to fall back to the cheap event-based counts on a log where the
replay is too slow. See [`docs/metrics.md` §9](../docs/metrics.md).

**Heat-map emphasis** colours and thickens activities and edges by the
first metric of each layer: a **time** metric drives a red ramp, a
**cost** metric a brown one, any other a blue one. The **scale** is
*Local (per map)*, *Per family member (across its maps)* (the default) or
*Global (across family members)*. **Heat-map colours** picks the
palette: *Standard*, *Colour-deficiency safe* (one yellow-to-navy ramp
that reads with the common colour-vision deficiencies and in greyscale)
or *Greyscale*. The heat-map is a render-time overlay — the SVG and PNG
match it, the `.jucm` is unchanged — and its settings travel with a
project.

#### Costs, the cost model and the business calendar

- **Cost columns** (in *Log columns & costs…*) — costs the log already
  carries.
- **Cost model…** — hourly rates per role and per resource (a resource's
  own rate wins, a default covers the rest), a fixed cost per activity,
  rates that change from a date, and working hours; *Suggest* reads rates
  back from the log's cost columns and checks them. The table saves to
  and loads from CSV. Costs come from the columns, the model, or both.
- **Business calendar…** — working time per weekday, holidays (public
  holiday lists or your own), a time zone, and calendars per role or
  resource. With a calendar set, the rail's **Durations** switch measures
  every duration of the app — Model, Family, Organisation and Dashboards —
  around the clock or in **working time** (shown in work-h). Dates and the
  log filters stay on the calendar.

Costs then appear on the model (`cost_*` activity metrics, and branch
costs on edges: per case, in total and as a share), under the diagram as
**Costs by performer**, in the Simulation tab (what each scenario's cases
cost, and B against A), in the family statistics, in the hand-over
network, and in the dashboards (`caseCost`, `actCost`). Definitions in
[`docs/metrics.md` §11](../docs/metrics.md); a runnable walkthrough is
[`demo/costs_tutorial.ipynb`](../demo/costs_tutorial.ipynb).

![A BPMN model of the claims sample coloured by cost: activities and arcs on the brown cost ramp, priced by a cost model of hourly rates per role](PM4Py-UCM-Costs.png)

### 5 · Model

Once mining completes, the **Model** view shows a metrics row
(activities, cases, events and variants — selected/total when filtered —
plus maps and nodes), how many cases the model explains exactly (e.g.
"4,990 of 5,600 cases (89 %)"; below 70 % it suggests a lower noise
threshold), and the diagram as a **vector SVG** in a zoom / pan viewer:
Ctrl + scroll (or pinch, or the − / + / Fit buttons) to zoom, drag to pan.
On a decomposed model **click a stub** to open its plug-in map (a dynamic
stub offers a picker of its plug-ins), and a plug-in's **end point** to go
back to its parent. Every element carries hover text: what it is and its
numbers.

The **toolbar** above the diagram:

- **Notation** — **BPMN** (the default: activity boxes, gateway diamonds,
  BPMN start and end events, components as swim-lanes) or **UCM** (Z.151 /
  jUCMNav: start point, responsibilities, AND bars, OR dots, stubs as
  diamonds). Switching re-renders but does not re-mine.
- **Height** — the diagram window's height.
- **Export** — *Download SVG*; *Prepare PNG…* then *Download PNG*;
  *Download .jucm* (the model in jUCMNav's XMI format, without scenarios);
  *Prepare BPMN…* then *Download BPMN* — a standard **BPMN 2.0** file with
  diagram interchange, for bpmn.io, Camunda Modeler or `pm4py.read_bpmn`:
  components become lanes, each composite activity a collapsed sub-process
  you can drill into, and the heat-map rides along as colours (mapping in
  [`docs/bpmn_export.md`](../docs/bpmn_export.md)). The Python script and
  notebook, the project and the filtered event log are in **Save…**
  (step 10).
- **Pin** — adds the live model to a dashboard as a zoom / pan widget that
  follows a re-mine; **Pin to** picks an existing dashboard or creates
  one.

Under the diagram, **Costs by performer** lists, when the log has costs,
each performer's total, share, and mean, median and P90 cost per
execution.

**One hand-over on the model.** *Show on the model*, in the Organisation
view, takes one hand-over (a pair of performers) to the Model view: the
activities handing over and receiving, and the arcs between them, are
drawn in dark orange with the hand-offs that walk each arc, and the rest
of the model is dimmed. A chip above the diagram says what is shown
(*Clear* removes it). The heat-map is off meanwhile; the highlight is in
the on-screen SVG and its SVG download only, and is not saved in a
project.

### 6 · Scenarios

Choose a **condition strategy** — *variant* (lossless; every OR-fork
guarded by `variant_id == v_i`) or *data-driven* (a decision tree per fork
turns case attributes into a business-readable rule) — a scenario-group
name, the per-variant loop-iteration cap and, for data-driven mode, the
tree depth, then click **Synthesize scenarios**. Three tabs follow, and
only the open one runs:

* **Scenarios** — headline metrics (variants, sequence variants,
  compression, fitness, scenarios) and the variants table.

  ![The Scenarios view: headline metrics of the synthesized scenarios and the table of concurrency-aware variants with their case counts](PM4Py-UCM-Scenarios.png)

* **Conditions** — per-fork accuracy and the guard on each branch, **in
  plain language** (*when the Amount is above 5,000.00 and the channel is
  Web*), with a switch back to the formula. The sentence is a
  deterministic rendering, not a language model, and is not written into
  the `.jucm`.
* **Simulation** — runs each scenario the way jUCMNav does (a token per
  start point, an OR-fork taking the branch whose guard holds, an AND-fork
  spawning a token per arm, an AND-join waiting for all) and reports the
  problems jUCMNav would list. Two highlights over the model: **Coverage**
  of any set of scenarios (*Elements* and *Paths* against the whole model)
  and **Compare A vs B** (only A dark green, only B dark orange, both
  purple), with what the scenarios' cases cost when the log has costs.
  The heat-map is suspended while a highlight is on. Semantics in
  [`docs/scenario_simulation.md`](../docs/scenario_simulation.md).

  ![The Scenarios view's Simulation tab: the elements and paths one mined scenario walked, painted in green on the claims Use Case Map](PM4Py-UCM-Simulation.png)

One **Export** menu holds every download: the `.jucm` with the synthesized
`<scenarioGroups>` (*Prepare .jucm…* first), `variants.csv`,
`case_variant_map.csv`, (data-driven) `condition_mining.csv` (with an
`in_words` column), and the **filtered log** of the Simulation's selection
— cases that replayed as noise belong to no variant and drop out, which
makes this a way to clean a log. The highlight and its scenarios are saved
with a project and reproduced by an exported script; scenarios are
remembered by name.

Scenarios are synthesized on the **single model of the whole log**, with
the rail's decomposition. When the Model view is split by an attribute,
this view says so and uses the unsplit model.

### 7 · Family

The attribute choice — first and second attribute, and **💡 Suggest
attributes** — sits once above three tabs that share it:

- **Cells** — pick **1–2 case attributes** (a categorical one is offered
  with at most 60 values); a **coverage heatmap** previews the cell sizes
  *before* mining, with per-value filters, a minimum number of cases per
  cell, a cap on values per attribute (the rest merge into *Other*) and
  quantile bins for numeric attributes. Mining gives one model per
  combination, as a **grid** of SVG models.

  ![The Family view's Cells tab: one model per value of a case attribute, side by side in a grid, each with its case count](PM4Py-UCM-Family.png)

- **Compare** — rank the members on a heat-mapped statistics table
  (cases, durations incl. total, events per case, variants, rework, cost),
  then pick two (A green, B orange) and see them **side by side**: the two
  models, delta cards, per-activity and per-edge Δ tables, aligned OR-fork
  branch shares, and a one-line **verdict** (*alike*, or what differs). A
  side with few cases is named.

  ![The Family view's Compare tab: the claims process for the Email and the Manual channels, as two BPMN models side by side with their case counts](PM4Py-UCM-Compare.png)

- **Report** — **Prepare downloads** builds, on request, the per-cell
  `.zip`, the combined `.jucm`, the dynamic-stub **umbrella** `.jucm`, the
  grid as SVG and PNG, the self-contained **interactive HTML statistics
  report**, and a **BPMN 2.0 `.zip`** (one `.bpmn` per cell plus the
  umbrella).

**💡 Suggest attributes** ranks the case attributes by **discriminative
power** — how much the process changes across their values (control-flow
divergence and case-duration effect, discounting identifiers and
near-constant fields). It is deterministic (`pm4py_ucm.rank_partition_attributes`).
See [`docs/model_families.md`](../docs/model_families.md).

### 8 · Organisation

Who does the work, and who hands it to whom. The view needs a performer
attribute (**Log columns & costs…**) and is not shown on a split model.

- **Hand-over network** — who hands work to whom, how often, in how many
  cases, and with what delay (median and P90), as a network of the
  performers (coloured like their components on the model, edge width by
  count) and a table, with SVG and CSV downloads. Hand-offs are counted
  **along the replayed model**, so the counts add up with the traversal
  counts; a performer handing work to itself is folded into its node
  ("keeps"). **Colour hand-offs by** the number of hand-offs, the median
  delay or, with costs, the cost of the work received per hand-off; *Show
  hand-offs from* hides the rare edges; clicking a performer dims the rest.
  Overlapping activities wait 0, and the view says how many hand-offs
  overlap. **Show on the model** sends one hand-over to the Model view
  (step 5); **Pin** adds the network to a dashboard, and ✦ Suggest then
  proposes a *Hand-over of work* dashboard with six hand-over metrics per
  case. Definitions in
  [`docs/metrics.md` §10](../docs/metrics.md#10-hand-over-of-work-performer-network)
  and [`docs/handover_dashboard.md`](../docs/handover_dashboard.md).

  ![The Organisation view's hand-over network for the Procure-to-Pay sample: roles as nodes, arrows thickened and darkened by the number of hand-offs, above the colour and threshold controls](PM4Py-UCM-Handover.png)

- **Performers** — per performer: the people behind it, its events, cases
  and activities, its cost, its median service time and whom it hands work
  to most (`pm4py_ucm.performer_profile`).
- **Rates & calendar** — where the costs come from (the log's columns, the
  cost model, or both) and the rates in force, with a button that opens
  **Cost model…**; holidays and calendars per role are set in **Business
  calendar…**.
- **Authorisation** — which roles, or which named people, may perform each
  activity, checked against who did it. **Set up permissions…** opens the
  *Authorisation* window: a row per role or person with a **Permitted**
  box and the share of the activity's events it performs; *Suggest* lists
  every pair the log holds, ticked above a threshold (5 % by default). The
  tab then counts the events and cases that break a permission, per
  activity, role, resource and case, with the violating events as CSV. An
  activity not in the table is not checked; an event with no role is
  *undetermined*, not a violation. The table saves to and loads from CSV
  and travels in a project. Rules in
  [`docs/metrics.md` §12](../docs/metrics.md).

### 9 · Dashboards

An embedded, self-contained dashboard island over the log's per-case
**fact table** — and the *same artifact* the HTML export writes, so what
you build on screen is exactly what you ship. It is computed in the browser,
and the widgets you add are stored in the browser too, per log; they reach
the server only when you save a project (step 10). With the privacy step
on, the protected data has its own set of dashboards.

![The Dashboards view: the Overview dashboard suggested from the claims log, with median and P90 case duration, rework rate and events per case above a case-duration histogram](PM4Py-UCM-Dashboard.png)

**Start from a suggestion.** A log's first dashboard opens on an
**Overview** chosen for that log, and **✦ Suggest** opens a gallery of
further dashboards the log supports — *Bottlenecks*, *Rework and flow*,
*Segments*, *Costs*, *Behavioural variants*, *Hand-over of work* when they
apply — each widget with the sentence and the number that justify it.
**Add** creates a new named dashboard; **Add all** adds every suggestion
you do not have yet and skips the ones you do. Suggested KPIs carry a
target prefilled with today's value but switched off. The rules are in
[`docs/dashboard_suggestions.md`](../docs/dashboard_suggestions.md).

**Every activity at once.** For a per-activity metric (sojourn, service,
waiting, frequency, presence, repeats, rework rate, cost) the segment
pickers offer **Activity (every one)**: one bar per activity, or with a
second axis a heatmap of activity × month, × attribute or × behavioural
variant.

**Build a widget.** Pick a metric from the catalog (or write your own in
the [ƒ formula language](#the-ƒ-custom-formula-language)), choose an
**aggregation**, add per-widget or dashboard-level **filters** (including a
**date range**), and **segment** by up to two axes. A live preview draws the
real widget as you compose it.

| Segmentation | Shapes offered |
| --- | --- |
| no axes | **KPI card**, **histogram** or **box plot** — plus a **gauge** when the widget has a target |
| one axis | **bar**; a **line** on a time axis; a **pie / donut** when the aggregation is a `sum` |
| two axes | a **heatmap table** |

**Targets and the scorecard.** A segmented target rolls up to one state,
its row **expands to the segments that breached it**, and clicking one
filters the whole dashboard to that segment. **Arrange** by dragging a
widget's grip or corner. A log can hold several **named dashboards**, and
the palette can be *Default colours*, *Colour-deficiency safe* or *High
contrast*.

**Take it with you.** **⬇ Export** (this dashboard as one self-contained
interactive HTML file), **⬇ Export all** (every dashboard in one file),
**⬇ Session report** (scorecard, dashboards, the model and a Family
section), and **⬇ Save / ⬆ Load** of a dashboard's *definition* as a small
JSON, reloadable on another log (widgets naming what the target log lacks
are reported up front).

The metric definitions and the engine's rounding and weighting decisions
are in [`docs/dashboards.md`](../docs/dashboards.md); a runnable
walkthrough is
[`demo/dashboards_tutorial.ipynb`](../demo/dashboards_tutorial.ipynb).

#### The ƒ custom-formula language

When the catalog doesn't name what you want to measure, write it as a
**custom formula**: a per-case expression, optionally narrowed by a
`where` clause, that the dashboard then aggregates (avg / median / share /
…) exactly like any built-in metric. Choose **ƒ Custom formula…** in the
widget composer's metric list; a live chip validates as you type and shows
the inferred result type. The same language is the **Cases (ƒ)** tab of
*Filter the log…*.

**Functions** — each returns one number per case:

| Function | Returns |
| --- | --- |
| `duration()` | case length, in days |
| `contains("act")` | `1` if the case contains activity *act*, else `0` |
| `count("act")` | how many times *act* occurs in the case |
| `time_between("a", "b")` | days from the first *a* to the first *b* after it; null if that never happens |
| `timestamp("act")` | epoch seconds of the first *act*; null if absent |
| `starts_with("a", "b", …)` | `1` if the case starts with any of the activities (the one at its earliest start; every one on a tie), else `0` |
| `ends_with("y", "z", …)` | `1` if the case ends with any of the activities (at its latest completion), else `0` |
| `attr("name")` | a **numeric** case attribute; null if absent or non-numeric. For a categorical one use the equality form `attr("name") == "value"` (or `!=`), which yields `1` / `0` |
| `has_value("name")` | `1` if the case has a value of the attribute, else `0`; `not has_value("name")` is the cases without one, which no comparison matches |

**Operators**, from lowest to highest precedence: the trailing `where` <
`or` < `and` < `not` < comparisons (`==` `!=` `>` `>=` `<` `<=`) < `+` `-`
< `*` `/` < unary `-`. Group with `(` … `)`. A comparison or a logical
yields `1` / `0`, so it reads as a percentage after aggregation.

**`where`** — a trailing `where <predicate>` keeps only the cases the
predicate holds for and sets the rest to null (which aggregation drops), so
`duration() where contains("Appeal")` measures duration over appealed
cases only.

**Examples**:

| Formula | Measures |
| --- | --- |
| `duration() where attr("Claim_Value") > 500` | case duration, over claims above 500 |
| `contains("Appeal")` | share of cases that were appealed → *percent* |
| `ends_with("Reject Claim", "Withdraw")` | share of cases ending in a rejection or a withdrawal |
| `duration() where starts_with("Online Claim")` | case duration, for cases opened online |
| `count("Rework") / count("Assess")` | rework ratio per case |
| `time_between("Register", "Pay") where attr("Claim_Value") > 1000` | register → pay days, high-value claims only |

**One value type, and no `eval`.** Every expression evaluates, per case, to
a **number or null**. A string only ever *names* an activity or attribute
inside a call, or the value in a categorical equality. The text is parsed
to an explicit syntax tree and never handed to a language `eval`, so the
only operations are the ones above, over the only data the fact table
holds — nothing you type can reach the host. `null` propagates through
arithmetic and comparison and is dropped by aggregation.

**Result type** is inferred from the expression and picks the unit and the
aggregations offered: a comparison, a logical, or a bare `contains()` is a
0/1 indicator → **percent**; anything mentioning a time function →
**time**; otherwise → **count**.

The canonical specification, with the full grammar, is the module docstring
of [`formula.py`](../pm4py_ucm/algo/dashboards/formula.py); see
[`docs/dashboards.md`](../docs/dashboards.md) for how it fits the rest of
the engine.

### 10 · Save, share & resume a project

**Save…** in the rail opens one window with three cards and the data:

- **Settings only** → `<log>.ucmproj.json` — the *configuration* (miner
  settings, column mapping with the worksheet, renaming, filters,
  performers, costs, calendar, permissions, overlays, decomposition, the
  split attribute, family and scenario settings, the Simulation highlight,
  the open view and your dashboards). Small, and carries **no event data**.
  Reopens on the same log.
- **Bundle (log inside)** → `<log>.ucmproj.zip` — everything above **plus
  the event log**: self-contained, anyone can reopen it with **Open…**.
  With the privacy step on it ships the **pseudonymised** log, leaves out
  the dashboards and any setting naming someone the log does not hold, and
  says so before the download. **Include my tutorial progress** is off by
  default.
- **Python pipeline** → `<log>_pipeline.zip` — the session as a runnable
  **script** (`.py`, with a command line) and a **Jupyter notebook**
  (`.ipynb`, laid out as a tutorial that runs each step inline), over the
  public `pm4py_ucm` API: reading the log, the rename and filters, mining,
  decomposition, performers, costs and calendar, the overlay and the model
  export, with check-boxes for the **scenario**, **family** and
  **dashboards** pipelines. It is a deterministic template emitter, no
  LLM: see [`docs/code_export.md`](../docs/code_export.md). With
  `PM4PY_UCM_MINER=fast` in its environment it mines with the optional fast
  inductive miner, which returns the same model sooner on a large log.
- **Data** — the **filtered event log** as XES or CSV. On request, the
  **export check** says what a file with event data contains, and what in
  it could identify someone.

![A Jupyter notebook exported from a session and run: the end of the mining cell, its output line, and the mined BPMN model drawn inline with its heat-map](PM4Py-UCM-Notebook.png)

Resume either from **Open…**: a bundle brings its own log; a settings file
re-uses the open log or asks for it (matched by hash, with a warning on a
mismatch). Only *inputs* are stored — the model, scenarios, family,
reports and dashboards **recompute** on load, so project files stay small
and never go stale against a change in how a model is mined. Opening a
project replaces the one before. Projects saved by V6 (schema v1) are
refused with a message. The design (a single parameter registry, drift
guards on both the save and restore sides, a versioned schema) is in
[`docs/sessions.md`](../docs/sessions.md), and
[`demo/sessions_tutorial.ipynb`](../demo/sessions_tutorial.ipynb) walks
through the underlying `web/sessions` API.

### 11 · Next steps and the tutorial

**🧭 Next steps** (the amber button of the view bar's Guide group) opens a
window that suggests what to try next, from this log and what you have
done: the journey (Open › Prepare › Mine › Explain › Compare › Share), up
to four cards each with its **evidence** in the log's own numbers and a
button that opens the view or window it is about, and the open view's
other features. Every view and window ends with a collapsed *🧭 Next steps
here* panel. It suggests only: nothing changes until you click. The rules
are a table, described in [`docs/next_steps.md`](../docs/next_steps.md).

![The Next steps window: the journey's stages across the top and the suggested cards, each with its evidence and a button](PM4Py-UCM-NextSteps.png)

The **Tutorial** (the purple button beside it, and a card on the start
page) teaches on the bundled claims sample: 18 short missions over the six
stages and seven longer case files, each checked by the app, with a
question whose answer is computed from the log. A running mission shows in
a strip above the view; a wrong answer gets a clue and another go. **My
journey** draws the tutorial as a Use Case Map with seven badges; progress
is kept in the browser and in a **progress file**, with a summary and an
activity log that opens as an event log. Once every mission is done, *My
journey* offers a **share card** (an image with no name on it) and buttons
that open Bluesky's and LinkedIn's compose pages; the app itself posts
nothing. See [`docs/tutorial.md`](../docs/tutorial.md). The start page
also shows a **Did you know?** tip about one feature.

![The Tutorial window: progress, the next mission to start, and the missions grouped by the six stages of the journey](PM4Py-UCM-Tutorial.png)

## Deploy to Streamlit Community Cloud

1. Push this repo to GitHub.
2. At <https://share.streamlit.io>, "New app" → pick the repo and branch.
3. Set **Main file path** to `web/streamlit_app.py` (the shim) or
   `web/streamlit_app_v7.py`. Streamlit Cloud picks up
   `web/requirements.txt` automatically (it sits next to the main file).
   Pointing a deployment at one of the deprecated apps still works, but it
   renders their deprecation notice to every visitor.
4. **`packages.txt` (apt packages) MUST be at the repo root** — Streamlit
   Cloud's apt-install phase only reads from the root, not from the main
   file's directory. The root `packages.txt` in this repo installs the
   `graphviz` apt package, which provides the `dot` binary the layouter
   shells out to.
5. Deploy.

Updates are a `git push` to the tracked branch.

## Robustness & security notes

Installing the app for a team, on a server of your own? Read
[`docs/deployment.md`](../docs/deployment.md) first: the app has no
sign-in and does not separate users. Its cache of computed results expires
after 2 hours on Streamlit Community Cloud and never by default elsewhere;
`PM4PY_UCM_CACHE_TTL_MINUTES` sets it on any deployment.

The app is designed for a low-traffic public demo (Streamlit Community
Cloud or similar). A few hardening points worth knowing:

- The upload cap is two-tier — 1 GB locally, 75 MB on Community Cloud (see
  [step 1](#1--pick-or-upload-a-log)), and each uploader says where the
  log goes.
- The Pillow decompression-bomb guard is raised to **1 billion pixels**
  rather than disabled.
- CSV reading uses `low_memory=False`, so columns with mid-file dtype
  changes are not misread. Excel and Parquet files are read by pandas'
  `openpyxl` / `pyarrow` engines, which evaluate no formulas and run no
  macros.
- ZIP archives (sample logs and user uploads) are scanned defensively —
  entries with `..` or absolute paths are skipped.
- Downloaded file names are sanitised (only `[A-Za-z0-9._-]` survives).
- Mining failures show a one-line error inline plus an expandable
  technical-details panel, not a raw traceback.
- A ƒ formula (dashboard metric or log filter) is parsed to a syntax tree
  and never evaluated as code.
- The mining function is cached on the log bytes and settings, so
  switching notation or re-mining identical inputs is instant.
- Accessibility: the app was checked against WCAG 2.1 AA; findings and
  fixes are in [`docs/accessibility.md`](../docs/accessibility.md).

If you deploy publicly and care deeply about XML safety, also review
PM4Py's XES parser — it relies on `lxml` under the hood; XXE / billion-
laughs hardening upstream is the right place for those concerns rather
than this Streamlit layer.

## Deprecated app versions

**Every app before V7 is deprecated, untested and unmaintained.** The files
are kept for the record and each renders a notice at the top when started,
but nothing guards them any more: they receive no fixes or features, and
parts of them can stop working as the library and the session registry
move on. V7 does not open their project files.

| App | File | Status |
|---|---|---|
| **V7** | `streamlit_app_v7.py` (+ `ucm_app/`) | The current app, since 0.10.0; what `streamlit_app.py` runs |
| V6 | `streamlit_app_v6.py` | Deprecated. The 0.9 app: one script, sidebar settings, cost screen, Simulation |
| V5 | `streamlit_app_v5.py` | Deprecated. Workspace shell + Dashboards; no cost screen, no Simulation |
| V3 | `streamlit_app_v3.py` | Deprecated. The four-tab app, a strict subset of V5 |
| V2 | `streamlit_app_v2.py` | Deprecated. Model + scenarios only |
| V4, V1 | — | Removed; in git history |

V2 was once frozen for a paper under review that pointed at a second
deployment (`pm4py-ucm-scenarios`). The paper was accepted, that deployment
was deleted, and V2 is deprecated on the same terms as the rest. The
version-by-version history is in the [changelog](../CHANGELOG.md).

## Layout

From `git ls-files`; one line per file, from its docstring.

```
packages.txt                     # apt: graphviz (Streamlit Cloud reads this at the repo root)
.streamlit/config.toml           # upload-size cap, telemetry off
web/
  streamlit_app.py               # the deployment's main file: a shim that runs the current app
  streamlit_app_v7.py            # V7 launcher: runs ucm_app/app.py on every rerun, reloads changed modules
  streamlit_app_v6.py            # V6 — DEPRECATED
  streamlit_app_v5.py            # V5 — DEPRECATED
  streamlit_app_v3.py            # V3 — DEPRECATED
  streamlit_app_v2.py            # V2 — DEPRECATED
  requirements.txt               # streamlit + pm4py + openpyxl + pyarrow + `-e .` (the package itself)
  README.md                      # this file
  PM4Py-UCM-*.png                # screenshots used in the READMEs (tools/screenshots.py)
  assets/logo.png                # the logo (rail, README)
  assets/logo-240.png            # the logo at 240 px, for the tutorial's share card
  samples/                       # bundled sample logs, listed in the Open window
  dashboards_bridge/             # component that reads the dashboards back from the browser on save
  recent_bridge/                 # recent projects kept in this browser
  tutorial_bridge/               # the tutorial's progress kept in this browser
  sessions/                      # save / share / resume and the Python export (docs/sessions.md)
    registry.py                  #   the session parameter registry: what a project stores
    schema.py                    #   project-file schema
    io.py                        #   serialise / parse the settings JSON and the bundle zip
    bundle.py                    #   a bundle: project.json plus the event log
    privacy.py                   #   a bundle that ships a pseudonymised log
    dashboards.py                #   versioned envelope for the dashboards in a project
    migrate.py                   #   schema migrations
    codegen.py                   #   a runnable Python script and notebook from a project
  ucm_app/                       # the V7 app, as a package
    __init__.py                  #   the package (see app.py for the map)
    app.py                       #   the UI script: rail, view bar, views, project gather and restore
    assets.py                    #   static text sent to the browser, kept in assets/
    assets/app.css               #   the app's style sheet
    assets/svg_viewer.html       #   the zoom / pan SVG viewer's page
    bridges.py                   #   the optional packages beside the app: sessions and the bridges
    constants.py                 #   bundled samples, column auto-pick rules, table kinds
    hosting.py                   #   where the app runs: upload cap, cache expiry
    inputs.py                    #   what the app script hands to the modules that draw for it
    state.py                     #   session-state helpers: restore slots, seeded choices, sticky widgets
    ui.py                        #   small rendering helpers shared by every view
    views.py                     #   the view registry and the view bar
    windows.py                   #   the draft / apply pattern every window uses
    # reading and preparing the log
    logio.py                     #   reading logs: samples, zips, CSV / Excel / Parquet, column mapping
    tables.py                    #   a mapped table turned into a pm4py event log
    wide.py                      #   wide logs in the Open window: pure helpers
    logdata.py                   #   the log as a DataFrame, screening, pre-mining filters, log exports
    filterwin.py                 #   Filter the log…: the pure parts (tabs, order, spec)
    filterwin_ui.py              #   Filter the log…: the window
    rename_ui.py                 #   Rename activities…
    quality_ui.py                #   the Data quality expander under the log's card
    columns_ui.py                #   Log columns & costs…, and the column steps of the Open window
    # mining and the rail
    mining.py                    #   the cached miner, pruning, hand-over, splits, SVG / PNG / BPMN renders
    rail_ui.py                   #   the rail: log card, buttons, miner settings, overlay, foot
    decomp.py                    #   the Decomposition setting and its Custom choices
    decomp_ui.py                 #   the Custom decomposition window
    split_ui.py                  #   Split by attribute…, with the advisor's suggestions
    overlay_ui.py                #   Performance overlay…: metrics, heat-map, palette, preview
    costwin.py                   #   Cost model…: pure helpers
    costmodel_ui.py              #   Cost model…: rates, working hours, suggestion and check
    calwin.py                    #   Business calendar…: pure helpers, the clock
    calendar_ui.py               #   Business calendar…: working week, holidays, calendars per role
    authwin.py                   #   Authorisation…: pure helpers
    authorisation_ui.py          #   the Authorisation window and the Organisation view's tab
    # the views
    model_ui.py                  #   the Model view: counts, fit, toolbar, diagram, downloads
    handover_model.py            #   one hand-over shown on the model
    scenarios_ui.py              #   the Scenarios view: synthesis, conditions, simulation
    family_ui.py                 #   the Family view: Cells, Compare, Report
    family_id.py                 #   what a mined family is mined from, said once
    compare.py                   #   what to read beside a comparison of two groups
    organisation_ui.py           #   the Organisation view: hand-over, performers, rates, authorisation
    dashboards_ui.py             #   the Dashboards view: fact table, suggestions, the island
    # projects
    projects_ui.py               #   Open… and Save… windows, recent projects
    projects_log.py              #   taking a log into the session: resets, unwrapping, fingerprint
    projects_restore.py          #   applying a project to the session
    # guidance
    guide.py                     #   🧭 Next steps: rules, stages and facts
    guide_ui.py                  #   🧭 Next steps: the window and the per-view panels
    tips.py                      #   the start page's "Did you know?" line
    tutorial.py                  #   the in-app tutorial: missions and case files
    tutorial_catalogue.py        #   the missions and case files as data
    tutorial_engine.py           #   the learner's state and what happens to it
    tutorial_facts.py            #   the facts the missions read
    tutorial_present.py          #   activity log, summary, badges, journey, share card
    tutorial_progress.py         #   the progress file
    tutorial_ui.py               #   the purple button, the mission strip, the Tutorial window
```
