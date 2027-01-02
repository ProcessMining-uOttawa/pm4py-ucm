# Changelog

All notable changes to **pm4py-ucm** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **A decision record, experimental** (#387, milestone A):
  `make_decision_record` compares one or more changes and keeps the answer
  with what it rests on, for someone who approves a change: the cases, the
  target, the changes, what the steps were said to wait for, the results,
  one case that gains and one that does not, the limits, and the check that
  could still change the conclusion. Each statement is marked as observed,
  computed from an assumption, approved or unknown. `DecisionRecord.to_json()`
  is a document with a version; `to_html()` is a page that needs no script and
  fetches nothing. The record holds no case id and, unless `with_text` allows
  it, no text typed by a person. `read_decision_record` refuses a file that
  was altered or comes from a later version, `decision_record_changes` says
  what has changed since a record was made, and `log_fingerprint` is the
  digest of the events that a record keeps. The MCP server has the tool
  `export_decision_record`, which writes both forms. See
  `docs/improvement.md` §13 and the notebook `improvement_tutorial.ipynb`.
- **The MCP server lists two arguments by a pointer.** The changes of
  `export_change_picture` are listed as "in the form of estimate_change's
  changes", where their whole form was repeated: the list of tools is read
  at every step. The arguments are checked as before.
- **The improvement analyses are functions of `pm4py_ucm`, experimental**
  (#383, first part): `find_hotspots`, `find_late_places`,
  `explain_waiting`, `estimate_change`, `compare_changes` and
  `propose_dependencies`, with `CapWait`, `Faster`, `AtMostTimes`, `Needs`,
  `Dependencies` and `Proposal` to state a change, and their results
  (`Hotspots`, `HotspotRanking`, `HotspotPlace`, `LatePlaces`,
  `WaitingExplanation`, `WaitingReason`, `Estimate`, `ChangeComparison`,
  `ProposalChoice`, `ProposalOutcome`). They
  are the analyses behind the MCP server's tools of the same names, at full
  precision, and need neither the MCP SDK nor Streamlit. They take a table
  or a PM4Py `EventLog`. `pm4py_ucm.EXPERIMENTAL` lists the names that may
  still change. See `docs/improvement.md` and the new notebook
  `demo/improvement_tutorial.ipynb`, with two exercises. Five result types
  have new names in `pm4py_ucm.algo`, where they were not public: `Place`,
  `Ranking`, `Reason`, `Outcome`, `Choice` and `Comparison` are now
  `HotspotPlace`, `HotspotRanking`, `WaitingReason`, `ProposalOutcome`,
  `ProposalChoice` and `ChangeComparison`.
- **The other improvement analyses are public too, experimental** (#383):
  `compare_cohorts` (with `cases_with`, `case_values`, `cases_by_value` and
  `cases_without_value` to choose the cases), `compare_periods`,
  `analyse_workload` and `busiest_periods`, `screen_automation`,
  `check_redesign` and `find_route` with `RouteRule`, and
  `draw_change_picture`, with their results. As the first ones, they take a
  table or a PM4Py `EventLog`, give full precision and need neither the MCP
  SDK nor Streamlit. In `pm4py_ucm.algo`, where they were not public,
  `change_picture` is now `draw_change_picture`, `busiest` is
  `busiest_periods`, and the result types have the names exported: `Side`,
  `Gap`, `Period`, `StepChange`, `MixChange`, `Slice`, `Load`, `Screening`,
  `Candidate`, `Trait`, `Found`, `RuleResult` and `Shown` are `CohortSide`,
  `CohortGap`, `PeriodSummary`, `PeriodStepChange`, `PeriodMixChange`,
  `WorkloadPeriod`, `WorkloadSeries`, `AutomationScreening`,
  `AutomationCandidate`, `AutomationTrait`, `RouteFound`, `RouteRuleResult`
  and `ChangePictureCase`. `compare_periods` refuses a target that is not a
  number.
- **What a review of these functions found** (#383), which the MCP server's
  answers had too. `find_late_places` puts a late case in the step under way
  when the deadline passes (the one begun first, of several), where it could
  name a wait between two other steps. In `estimate_change`, a need that a
  case did not perform no longer turns a known gain into a range, and a role
  made of spaces confirms nothing, however the statement was built. A number
  that is missing or infinite (a time, a share, a cap, a target) is refused.
  Hand-overs of which none can be timed are *missing* in `find_hotspots`,
  not a total of 0. `compare_changes` reports no tie when no case is
  evaluated in every proposal. Reading a PM4Py `EventLog` no longer writes
  the attributes of its traces into its events.
- **One projection of case attributes** (#383, from #379):
  `pm4py_ucm.algo.case_attributes.project_case_attribute` gives the value
  of each case as written, with one spelling and in groups, and says
  whether it is missing, set after the first event or one of several.
  `case_values` and the MCP server's groups by value read it, and
  `pm4py_ucm.project.compute.case_attribute` is the operation for a
  project. Not exported from `pm4py_ucm` yet. A number has one spelling
  there (`2` for `2` and `2.0`), so that a value chosen either way is the
  same cases; in a numeric attribute, a value that is no number is kept as
  written, apart from the cases without a value (`unusable`, `missing`), and
  the server's `without_value` selects the cases that `compare_cohorts`
  counts as such (`without_group`: both).
- **The web app reads that projection** (#383):
  `pm4py_ucm.project.compute.case_attributes` gives every attribute of a
  log from one reading, and the attributes offered for a split, for a
  family and in the filter window are its counts. A test compares the case
  ids that the app's filter, its split and the MCP server choose for an
  amount of two, for no usable value and for two spellings. A filter still
  tells spellings apart, and its window lists each spelling with the cases
  that it keeps; it cannot choose alone the cases whose amount is no
  number, which the server can.
- **What a review of that projection found** (#383). `describe_log` counts
  the values of an attribute on the projection: the number beside a value
  is the number of cases that a group by that value selects (35 was listed
  for an amount of `2` that selects 36). A number keeps every digit that is
  written, whatever the precision of the `decimal` context in force: two
  numbers that differ in their fifth digit, or in their thirtieth, stay two
  values. Asking a projection made without origins for its cases with
  several values says so, as for its late ones.
- **What a second review found** (#383), in the analyses made public and in
  the MCP server's answers. `check_redesign` and `find_route` no longer take
  a case that stops in a plug-in map whose end leads nowhere as a complete
  route: the answer is unknown. A `RouteRule` with an activity both in its
  route, before the last, and in `without_before` is refused.
  `compare_periods` counts the cases started per week over the time
  observed (from `since`, or the first case, to the change; from the change
  to the last event), and the work of a step on the calendar of who did it,
  as the hot spots do. In a log with start times, an event without one no
  longer counts as a wait of all the time before its end and as work of 0 s
  in `analyse_workload`: it has neither, `untimed` counts such events, and
  `work_s` is unknown for a period in which one ended. `screen_automation`
  keeps the total and the share of the executions that are timed (`timed`
  of them) when some are not, where it gave nothing and ranked the activity
  last; the effort verdict, which is about all the work, is not given where
  executions without a start (`untimed`) could reverse it. The MCP answers
  carry the same coverage (`timed_executions`, `start_unknown`,
  `waiting_with_start_unknown`). `cases_with`, `case_values` and `screen_automation` refuse two case
  ids that are the same once written as text. `find_late_places` orders
  steps begun outside working hours by their recorded times. The picture of
  a change says "hours", not "working hours", with an empty calendar.
  `typing.get_type_hints` works on every public function, on Python 3.14
  too, and the package has a `py.typed` marker.
- **Checks that the interfaces stay together** (#383), for maintainers.
  The capability tests hold one list of the improvement functions: the
  status of each, the MCP tool that offers it, where the web app does, and
  the notebook that shows it; and the files that call a shared project
  operation, with those that still read the case attributes by themselves,
  a list that only shrinks. A CI job builds the wheel and checks it in
  three environments (`tools/installed_probe.py`): without extras, with
  `pm4py` and with `mcp`, where the server is built, lists its tools and
  answers on a log. The job that has Streamlit also installs the MCP SDK
  and runs the two tests that compare the cases chosen by the web app and
  by the server, which were skipped everywhere on CI: both must pass. Where the parity corpus is required
  (`parity.yml`), a corpus that is skipped or that lost tests fails: the
  number of its tests is recorded. A new test of that corpus saves a
  project from the MCP server, opens and saves it in the web app, and reads
  it back in the server: the target, the dependencies and the route rules
  are kept.
- **What a fourth review found** (#383). `check_redesign` and `find_route`
  no longer take a run through one plug-in map of a stub that has several as
  a route of the model, which may run them together: the answer is unknown,
  with the run found, and the rule inconclusive, required or forbidden. A
  route that avoids such a stub keeps its answer. `compare_periods` reads a
  start column with nothing readable in it as no start column: the waits
  between steps are there again, and include the work that follows.
  `draw_change_picture` draws a step without a start as a diamond at its
  end, and no longer says that it ran from its end to its end. In the MCP
  server, each period of `most_waiting` says how much of its waiting work
  has no start time (`waiting_with_start_unknown`), as the listed periods
  do: the peaks can be earlier than those.
- **A step can be said to wait for its own previous execution** (#383), in
  `estimate_change` and in the MCP server's dependencies: an activity among
  its own needs. The first execution then waits for the others only. Before,
  it was reported as contradicting the statement, and the case got a range.
- **An MCP server for AI assistants, experimental** (#164, stages 1 and 2):
  the command `pm4py-ucm-mcp --workdir FOLDER`, with the extra `[mcp]`. An
  assistant can open a log (XES, CSV, Excel, Parquet) or a project of the web
  app, change its settings, find and compare scenarios, look for hot spots and
  for what explains a wait, compare groups of cases, and export the `.jucm`,
  BPMN 2.0, pictures, or a Python script or notebook that gives the same
  figures. It leaves out case IDs, and `--protected` works on pseudonyms only.
  Otherwise the names of performers, roles, attribute values, activity labels
  and file names are kept. Slow work is
  handed back and collected later. See `docs/mcp_server.md`.
- **The MCP server writes no file unless the user allows it** (#381), with
  `--allow export`, or `--allow export-log` for a file that contains the log.
  Without them it shows its pictures in the chat only. `--write-to` names
  another folder for the files. A failure leaves no partial export, and no file
  is replaced. The answer and the manifest say whether performers and roles
  are named in it.
- **The MCP server stops slow work at once, and has limits** (#380). It computes
  in a separate process, which can be ended with the Graphviz it started.
  `cancel_job` no longer waits for the end of a step. Projects keep their
  handles and settings; the results that were in memory are lost if the process
  had to be ended, and the answer names them. New options: `--time-limit`,
  `--max-memory-mb` (half of the machine's by default), `--max-waiting`, and
  `--preset 16gb`. A job can also be *queued*, *cancelling* or *timed_out*, and
  says how long it waited and ran.
- **Names of activities and columns can be protected** (#382). An activity such
  as *Review by Dr. X* names someone, and the privacy step did not cover it.
  - MCP server: with `--protected`, a name that nobody approved becomes a number
    before the assistant sees anything, and so does the name of the log. The new
    option `--names FILE` gives the approved names, and `--list-names LOG FILE`
    writes a list to fill in. No exported file links old and new names.
  - MCP server: numeric columns are only counted, until the user says which are
    measurements, in which unit, and whether cases or events count (new setting
    `measurements`). Before, a badge number under an unusual name could pass.
  - Web app: with the privacy step on, *Save…* lists the names of activities and
    columns that the files hold, those to look at first at the top. The
    pseudonymised bundle has the new names of renamed activities only: until
    now, its settings gave the old ones beside them.
- **The privacy step replaces a typed `lifecycle:transition`.** Only the
  transitions of the XES standard are kept. Another text there, such as *Checked
  by Dr. X*, was left in the shared log.
- **Sharing a pseudonymised project respects a hidden price.** A log that came
  with the prices of a cost model (`cost:model`) can be shared again without
  them: neither the prices nor the cost model are then in the bundle, and the
  window says so. The Privacy tab has a new action, *keep numbers only*, for a
  column of amounts in which someone typed a word. Costs
  and shifts stay with the same person for identifiers such as `007`; where a
  CSV file would make two people one, the window says which column to
  pseudonymise instead of giving a bundle. The export check says when prices
  were changed.
- **The MCP server costs less and shows its own pictures** (#164): the list of
  its tools and its instructions, read again at each step of an assistant, went
  from 98,000 to 39,000 characters. `get_settings` gives the form of a
  structured setting when asked (`formats`). The new tool `show_picture` shows
  the model or a comparison in the chat, in clients with MCP Apps. The
  instructions ask the assistant to stay with the log and not to draw diagrams
  itself. The model is drawn with the overlay and heat-map the web app starts
  with, each part of a split model with the figures of its own cases, and
  `describe_log` covers every column and the limits of the times.
- **Where the time and the money go**: `pm4py_ucm.algo.hotspots` ranks waits,
  work, cost, repetitions, volume and hand-overs, each on its own.
  `pm4py_ucm.algo.waiting` says, for one wait, which usual reasons the log
  supports, which it does not, and which it cannot tell.
  `pm4py_ucm.algo.cohorts` compares two groups of cases, also within each value
  of an attribute, and counts the repetitions observed in the log. The web app
  does not show these yet.
- **What a change would do to the cases observed** (#164, stage 3):
  `pm4py_ucm.algo.estimate` caps a wait, makes an activity faster, or removes
  or limits activities, one or several together. It counts the cases that go
  from late to on time, gain less or gain nothing, and gives the time saved at
  the steps and at the end apart. The gain is estimated only where someone
  confirmed what the later steps wait for; elsewhere it is a range. A case
  whose first event has no start time is never counted as surely on time,
  unless the target says that cases begin when they are recorded. The MCP
  server has it as `estimate_change`. A project has two new settings for it,
  `target` and `dependencies`. The web app keeps them in the project and does
  not show them yet.
- **Choosing, checking and following up an improvement** (#164, stage 3), as
  library modules and as tools of the MCP server. The web app does not show
  them yet.
  - `algo.proposals` (`compare_changes`): several changes, alone and together,
    on the same cases. It names one as ahead only if that holds whatever is
    still to be confirmed, and otherwise says what to ask first.
  - `algo.change_picture` (`export_change_picture`): an SVG of one case that a
    change helps and of one that it does not, before and after.
  - `algo.periods` (`compare_periods`): the cases started before and after a
    date. Open cases are counted as such, and changes under way before the
    date, waits that moved and other kinds of cases are told.
  - `algo.automation` (`screen_automation`): what speaks for and against
    automating each activity, without a score.
  - `algo.workload` (`analyse_workload`): work arriving, waiting and done, by
    period and by role or activity.
  - `algo.redesign` (`check_redesign`): whether a changed `.jucm` still allows
    the routes that are required, and none that is forbidden. The rules are a
    new project setting, `route_rules`.
  - `find_hotspots` says where late cases pass the deadline, `estimate_change`
    takes a group of cases, a group can be a period, and `list_scenarios` can
    give the route of each scenario.
- **Two scenarios compared, on one page** (#164, stage 1.5). A self-contained
  BPMN-style SVG for someone who has no modelling tool: cases, medians, where the
  two differ, the maps with the differences marked by colour, line and words,
  and the cases left out. Pointing at a step, a path, a choice or a role shows
  its statistics for each scenario and for the whole log; clicking a
  sub-process goes to its map, and clicking an end point goes back.
  `export_files` of the MCP server writes it with
  `files=["svg"]`; in Python it is
  `pm4py_ucm.algo.scenario_picture.comparison_svg`. Needs Graphviz.
- **`pm4py_ucm.algo.scenario_figures`**: the hover text of the Model view for
  some of the cases, such as those of one scenario.
- **`list_scenarios`** in the MCP server: every scenario of a result, by cases
  or by median duration, without mining again.
- **Scenarios that name no case.** `discover_scenarios(...,
  describe_case_ids=False)` leaves the case IDs out of the scenarios'
  descriptions, and so out of the `.jucm`. The default still lists up to ten
  per scenario.
- **`pm4py_ucm.algo.scenario_evidence`**: two scenarios of a model compared,
  with cases, durations and steps kept apart and each count beside what it is
  a share of.
- **A split or a family by having a value or not.** An attribute with one
  value, missing in some cases, can now be chosen (#379). Before, it was
  refused as telling nothing. The filter language and the dashboards' formulas
  have `has_value("name")`, and the MCP server can compare the cases
  `without_value` with others.

### Changed

- **Waiting times on scenario models.** The statistics of an arc now look past
  the loop counters that scenario synthesis adds, which used to hide them.
- **The project code is in the library**, as `pm4py_ucm.project`: the document
  and its settings, log reading, filters, bundles, and the Python export. The
  web app uses it from there; the modules of `web/sessions` still work, and
  project files do not change.

### Fixed

- **Web app: a project opens on its own dashboards.** It could open on the
  default Overview, and stay there, when the browser drew the board before the
  project's dashboards were written to it and two invisible parts of the page
  answered at the same instant.
- **A pseudonymised project could cost something else once reopened**, when the
  column of performers that the rates name was dropped or put in ranges. The
  project now keeps the prices, as it did when dates move. The web app has the
  same correction.
- **Each drawing of a model left an empty `.gv` file** in the system's temporary
  folder.
- **The scenarios of a model split by an attribute all took the first value's
  branch.** The condition of each branch was one arc too far from the fork,
  where a scenario does not read it. A `.jucm` file already exported is not
  repaired: export it again. The figures on the maps were right.
- **A value called "Unknown" or "Other" in the log** shared its condition with
  the group of the missing or the rare values. Where the log has such a value,
  the group is now "Unknown (missing)" or "Other (rare values)".
- **A case whose first event has no value for an attribute** was put in
  *Unknown* by the split and by model families, even when its later events had
  the value, while the split's suggestions counted it under that value. Cases
  are now grouped by the first value that is set, also in dashboards, the
  attribute filter and comparisons of groups, so **groups can change for such
  logs**, and an attribute recorded only later in the case can now be chosen.
  Mined branch conditions still use the first event only. The web app and the
  MCP server say how many cases took a later value, or have several.
- **Spellings of a value are one value in more places.** The split put `A` and
  `a` together, but its suggestions, the family's, and the comparison of groups
  counted them apart, and an attribute was refused when single cases had both.
  Dashboards and filters still tell spellings apart.
- **Web app: the Organisation view says when its hand-over counts leave
  cases out.** While the replay waits to be confirmed, or was skipped, the
  network counts only the cases that fit the model, and its ranking can
  differ: on the claims sample, 4,990 of 5,600 cases. A warning above the
  figures now says how many cases are counted. The app asks for that
  confirmation when its timed estimate of the replay exceeds ten seconds,
  so a slow machine asks where a fast one does not.
- **Columns called *Case ID*, *Activity name* or *activity_name*** are
  recognised when a log is opened, by the MCP server and in the web app. When
  one of these names competes with another column, the server asks and the
  web app warns.
- **Web app: the Tutorial button is level with Next steps.** In the view
  bar it sat 4 px higher than its neighbour.
- **Booleans written `1` and `0` as text, or with spaces,** were recognised, and
  then all put in *Unknown* by a split or a family.
- **Rare values without an *Other* group** (`other_bucket=False`) went to
  *Unknown*, with the cases that have no value. They are now left out, as
  documented.
- **A name from the log could be a link in a picture**: a role, a map or an
  activity named as Graphviz markup, between `<` and `>`, was drawn as markup,
  with its links. Every name is now drawn as text, backslashes included.
- **Anonymising a column with an infinite number** failed. Such a value is left
  out, like a missing one.
- **An activity named like a loop counter.** If the log had an activity called
  exactly `decrement_Loop_<name>`, the scenarios' loop counter was attached to
  it: the loop then ran too few times, in the traversal and in the `.jucm`.
  The counter now takes another name. A file already saved is not repaired:
  export it again.
- **An extra, unreachable map in decomposed models.** When the size cap moved a
  part of the model that already held a sub-map, such as a loop in the body of
  another loop, the inner sub-map was built twice and no stub led to the second
  copy (`loop C 2`). It is now built once. Models without such a copy do not
  change.
- **Silent steps inside a sequence** of a hand-written process tree, such as
  `->('A', tau, 'B')`, no longer raise "structurally invalid UCM". The step is
  left out. Next to a stub or a fork nothing was raised, but the model kept an
  arc to a deleted point. Mined trees have no such steps.

## [0.10.3] — 2026-12-24

**Before you upgrade: Python 3.11 or later is required.** On Python 3.10, pip
keeps installing 0.10.2. Models, metrics and project files are the same as in
0.10.2.

### Fixed

- **XES downloads could carry dates in January 1970.** Durations in the
  downloaded log were then 1,000 times too short. It happened when PM4Py's
  fast XES package (`r4pm`) was installed and the log's timestamps were not
  in nanoseconds: a CSV read with pandas 3, for example. The web app's two
  log downloads and the exported script's `simulation_log.xes` now keep the
  dates, and write a date without a time at midnight instead of as
  `Date(20457)`. CSV downloads and the models themselves were never affected.
- **Web app: a file dropped in a window while the page behind it was still
  being drawn could be ignored.** The file was listed, but the window went on
  as if there were none (*Open sample* instead of *Open project*). Any other
  choice made in a window in that moment could be lost the same way. It was
  seen on slow machines, in the Safari browser test. The app no longer uses
  `st.stop`, which discards what was waiting for the run to end.
- **The exported Python script ignored the choice of miner.** With
  `PM4PY_UCM_MINER=fast` it still mined with PM4Py's miner, so a large log
  could take much longer than in the app. The trees were the same.
- **Web app: a change of miner now takes effect without a restart.** Setting
  `PM4PY_UCM_MINER=stock` on a running staging app left the fast miner on.

### Changed

- **Python 3.11 or later is required.** Python 3.10 reached end of life in
  October 2026. On 3.10, pip keeps installing 0.10.2, the last version that
  supports it. pandas 2 is still supported and tested.

### Added — for maintainers

- **CI checks both pandas 2 and pandas 3**, one job pinned to each, and the
  XES export with PM4Py's fast writer installed.

## [0.10.2] — 2026-12-23

**Before you upgrade: fitness and traversal counts can rise on large
models.** Replays that used to stop at the search budget can now finish, and
many of them turn out to fit. Models whose replay never ran out of budget
give the same results as before. There is no switch back to the old budget
accounting; pin `pm4py-ucm==0.10.1` to reproduce earlier figures. Details
are under "Changed — replay and repair". Discovered models do not change:
the fast miner is optional and off by default.

### Added

- **An optional fast inductive miner** (`pm4py_ucm.algo.discovery.inductive_fast`).
  It matched PM4Py's ordered process trees in the IM and IMf comparisons.
  At zero noise, discovery on the full BPI Challenge 2017 log took 57.4 s
  with PM4Py and 4.0 s with the fast miner in one Linux run. Gains vary
  with the log and settings. Small logs can take about the same time.
  - **It is off by default.** Turn it on with `parameters={"discovery_parameters": {"miner": "fast"}}`,
    with `pm4py_ucm.algo.discovery.miner.set_tree_miner("fast")`, or for a
    deployment with the environment variable `PM4PY_UCM_MINER=fast`. The web
    app also reads it from its Streamlit secrets, and on Streamlit Cloud a
    deployment of a branch other than `main` (the staging app) uses the fast
    miner unless the variable says `stock`. The main app keeps PM4Py's miner.
    The web app's rail shows a "Fast inductive miner" badge when it is on.
  - **It extends PM4Py's own classes** (its documented extension point) and
    does not modify PM4Py: a direct call to
    `pm4py.discover_process_tree_inductive` still runs PM4Py's miner.
  - **It runs only on checked PM4Py releases** (2.7.23.17 and 2.7.23.18 for now). On any
    other release it falls back to PM4Py's miner with a warning. It also
    falls back for a directly-follows graph and for PM4Py's multiprocessing.
  - **Checks:** identical ordered trees on random logs for IM and IMf with
    PM4Py's switches, and on the bundled samples; identical `.jucm` after ignoring
    export timestamps on two samples;
    PM4Py's own XOR tie test. `tools/fast_miner_check.py` compares the two
    miners on PM4Py's test logs and the BPI Challenges, under several hash
    seeds.

### Changed — replay and repair

- **The replay is much faster on large models, and finds fits it used to
  miss.** The backtracking replay behind fitness, scenarios and the
  traversal counts no longer tries a sequence split that leaves the later
  children an activity none of them can produce. It remembers a failed
  remainder of a sequence or a loop instead of searching it again, keeps a
  parallel branch's parse of a projection while it replays one sequence,
  and finds a choice's candidate branches through an index by activity.
  Each of these skips only searches that are bound to fail or repeat, so a
  search that finishes returns the same first fit as before; it now spends
  less of its 200,000-state budget. Each distinct sequence is replayed on
  its own allowance, so its result does not depend on which other
  sequences the log holds or in which order. **A search that used to run
  out of budget may now finish**, with a fit or with a definite misfit. On
  a journey log split by region, a 258-variant model had 83 non-fitting
  variants, 80 of them truncated searches: 72 of those 80 now fit. On the
  whole log (1,559 variants), 675 searches were truncated and 40 were
  definite misfits; now 564 of the 675 fit, 13 remain truncated and 138
  variants are definite misfits. Those 564 had been sent to alignment
  repair instead; fitness and the counts on such models rise accordingly.
  A sample of the recovered fits aligns at cost 0 with PM4Py's own
  aligner. Replaying the 258-variant model in both signature modes took 21
  minutes before and 14 s now. On models whose replay never ran out of
  budget the results are identical (checked on the bundled samples at
  noise 0 and 0.2: up to 8 times faster on the larger ones, level on the
  smallest). A budget cut short is still reported as such, never as a
  misfit.
- **Alignment repair is 3 to 6 times faster.** PM4Py's tree aligner hashes
  a node's whole subtree on every state lookup. The repair now aligns on a
  read-only snapshot of the tree that computes those hashes once, keeping
  PM4Py's candidate order, so the alignments are move for move the same.
  Only on the checked PM4Py releases (2.7.23.17 and 2.7.23.18), and only on plain trees;
  anything else uses PM4Py's aligner as is. Within the same time budget,
  fewer cases are left unaligned.
- **Alignment repair is practical on large models.** On those trees the
  repair now runs a port of PM4Py's tree aligner (AGPL, in
  `pm4py_ucm/algo/tree_alignment_fast/`) that updates the model state in
  place instead of copying all of it at every step, and finds a search
  state seen before through an index instead of comparing it with every
  open and closed one. The alignments are PM4Py's, move for move: zero
  differences among completed pairs on PM4Py's own cases, random trees and
  the non-fitting journeys below, including the case where PM4Py's
  alignment is not optimal. A tree the snapshot refuses goes to PM4Py's
  aligner. On the 548-leaf
  model of a 1,559-variant journey log, aligning its 151 non-fitting
  journeys took 11 minutes (6 stopped at 20 s) and now takes 93 s (none
  stopped); a journey is 8 times faster at the median. Within the automatic
  repair budget, 54 of those journeys are now repaired instead of 2. Region
  models of that log: 5 to 7 times faster. Same release and tree conditions as the
  snapshot above.
- **Reading a log for the replay** groups a DataFrame by position when the
  case IDs are strings, instead of building a sub-frame per case.

### Changed — licensing

- **The package's licence is now `GPL-3.0-or-later AND AGPL-3.0-or-later`.**
  pm4py-ucm stays GPL-3.0-or-later; the fast inductive miner's files that
  adapt PM4Py code stay under PM4Py's AGPL-3.0-or-later, as their headers
  say. `THIRD_PARTY_NOTICES.md` lists them with the upstream commit,
  notices, modification dates and what was changed, and credits the
  algorithms and the Rust implementation (Promenade) whose ideas informed
  the design; no Promenade code is included. The complete GPLv3 and AGPLv3
  texts are in `LICENSES/`, and the wheel and source distribution carry
  them (PEP 639 metadata; building now needs setuptools 77 or later).
- **The web app's footer links to "Source code and licences"** and to the
  licence of the same revision (`web/ucm_app/source_offer.py`). The link is
  the checkout's commit, with a caveat when a tracked or untracked source
  file differs from it or when no remote branch has it; the release tag,
  flagged as unverified, when there is no git; or the deployment's own
  `PM4PY_UCM_SOURCE_URL`. Before publishing a deployment, run
  `python tools/check_source_offer.py --open --compare` to verify that the
  link supplies the corresponding source of the deployed build.

### Added — for maintainers

- **A CI job pins PM4Py 2.7.23.17 and 2.7.23.18** for the parity tests of
  the fast miner and the tree aligner, and sets
  `PM4PY_UCM_REQUIRE_FAST_MINER`, so that a PM4Py update cannot quietly
  turn them into skips. The parity tests skip themselves on an unchecked
  PM4Py before importing its private classes; the selection tests
  (`tests/test_miner_selection.py`) run on any release.
- **ruff and mypy in the release check.** `tools/release_check.py` runs
  `ruff check .` (pyflakes and syntax errors; `[tool.ruff]` in
  pyproject.toml) and `mypy` on the library (`[tool.mypy]`) beside Bandit;
  any finding fails the gate. They run at release, not in CI. Both are in
  the `dev` extra. The library now passes both: 105 ruff findings fixed
  (unused imports and variables, a dead second copy of `apply_layout`, an
  unused per-call computation in the dashboards' formula engine) and 162
  mypy errors fixed by correcting annotations, with no `# type: ignore`
  added.

### Fixed

- **`case_durations(..., calendar={})` raised** (or `calendar=""`): an
  empty calendar, which `calendar_from` reads as no calendar, now means
  the wall clock instead of an `AttributeError`. Found by mypy.

## [0.10.1] — 2026-12-16

A patch release: a correction to the dashboards' privacy message, three
other fixes to what a session keeps when another log is opened, and
maintenance inside the web app.

**Before upgrading:**

- **The web app needs Streamlit 1.68 or later** (it accepted 1.57).
  `pip install --upgrade pm4py-ucm` and the deployed app are unaffected:
  they already used the newest 1.x. Only an environment pinned to
  Streamlit 1.57–1.67 must upgrade it.
- **If you exported dashboards with 0.10.0 right after switching from a
  protected project to another log, check the file before sharing it.**
  The page could say "The privacy step is on" while the export, correctly
  for that log, held its original names (first fix below).

### Changed — the web app needs Streamlit 1.68 or later

- **`web/requirements.txt` asks for `streamlit>=1.68,<2`** (it was 1.57).
  1.68 is what CI and the release's constraints file test, and what a
  fresh install or the deployment gets. 1.57 drew the view bar and parts
  of the page with other markup, and its test harness behaved
  differently; nothing tested it, and keeping it cost workarounds. The
  view bar's 1.57 selectors are gone, and a sharing test that skipped its
  check on 1.68 now runs it.

### Changed — inside the web app, nothing visible (#315)

- **No test cuts slices out of a rebuilt app source any more.** The
  sixteen test files that did import the module holding the code, or read
  its file through `tests/ucm_sources.py`; those that need Streamlit skip
  without it and run in CI's `v7-app` job. `tests/app_source.py` and the
  marker lines it needed in `app.py` are gone, and a guard keeps it so.
- **The app script is about 1,630 lines** (2,245 before): the start page
  is `ucm_app/start_ui.py`, the cost screen and the replay gate
  `ucm_app/gate_ui.py`.
- **No aliases left**: the tutorial's and the guide's functions are
  called by their own names (`tutorial_ui.facts`, `guide_ui.inline`, …),
  and `tutorial.WHY` and `tutorial.TIP_MISSIONS` are retired (the
  missions carry both).
- **The session keys that describe a log were audited**
  (`docs/session_keys.md`): each names its log, is dropped when another
  log is taken, or is seeded again before use.

### Fixed

- **The dashboards promised pseudonyms for a raw log.** Opening a raw log
  from the Dashboards view of a protected project kept the project's
  filters for that run: the page said "The privacy step is on" and used
  the protected set of dashboards, while *Export* wrote the raw log's
  names, as it should for that log. Opening another log now drops the
  previous log's filters before anything reads them (a project brings its
  own), and the Dashboards view checks its key against the run's filters
  before drawing (Codex's review of #357). If you exported dashboards
  right after switching from a protected project to another log with
  0.10.0, check the file before sharing it.
- **The mining consent and the replay choice survived another column
  mapping.** The cost screen's *Mine* and the replay decision were kept
  for the same file under another mapping or worksheet, which can change
  every trace. Both now include how the log is read.
- **The family's merge option followed a raw log.** The *Merge
  behaviourally identical plug-ins* choice of a project carried over to
  the next log opened; it is now reset with the other family settings.
- **A window's draft outlived its log.** The drafts and working tables of
  the cost model, calendar and permissions windows (and every other
  window's draft) stayed in the session after another log was opened.
  They were seeded again at the next opening, so nothing showed, but the
  session kept the previous log's rates and names. They are now dropped
  when another log is taken; the committed settings follow as before.

## [0.10.0] — 2026-12-16

**The release of web app V7.** 0.10.0 is everything since 0.9.7: this
section and the seven release candidates below it (rc1 to rc7, each a
GitHub pre-release, none on PyPI). The main app at
`pm4py-ucm.streamlit.app` now serves V7.

**Before upgrading from 0.9.7**, what a user will notice:

- **A new web app.** A view bar (Model, Scenarios, Family, Organisation,
  Dashboards; Next steps and the Tutorial) and a rail of windows that
  apply when asked (*Open…*, *Save…*, *Log columns & costs…*, *Cost
  model…*, *Business calendar…*, *Filter the log…*, *Performance
  overlay…*) replace V6's sidebar. BPMN is the default notation. V6 and
  the older apps stay in `web/` but are deprecated.
- **Projects saved by the 0.9 app are not opened**: open the log again
  and set it up (the app says so). Projects saved by a 0.10 release
  candidate open.
- **Some numbers change**, each written up in its section: a wait is
  never negative (an overlap counts as 0), the working clock counts
  elapsed time across daylight-saving changes, table logs keep case ids
  as written, and opening a project resets what it leaves out. The
  *Before upgrading* notes of rc3 to rc7 list the rest.
- **New since 0.9.7**, in short: costs from a cost model and a business
  calendar with a working clock, an authorisation check, a data-quality
  report, the hand-over of work drawn on the model, mined conditions in
  plain language, Next steps, an in-app tutorial with a share card,
  wide tables (one row per case), and a privacy step that pseudonymises
  a log before it is shared.

What follows was added since rc7.

### Added — a data-quality report when a log is opened (#348)

- **Data quality, under the log's card.** What reading the log did to it,
  one line per note with its count: rows left out for want of a case id,
  an activity or a readable timestamp; case ids kept as text; timestamps
  in several time zones; dates such as 03/06/2024 read month-first or
  day-first; starts after their completion or missing; fractions of a
  second; columns read under the standard names, and file columns of a
  standard name that the mapping drops or replaces. Then what the log
  holds: rows that repeat an earlier row exactly, an activity's start
  recorded as a row of its own beside a completion of the same activity
  in the same case (a start with no such completion is said apart, with
  nothing offered to merge it), back-to-back repeats, overlapping
  activities, and events without a performer when a performer attribute
  is chosen (several attributes separated by commas, as in the
  performer setting, so a column named `Assigned To` is one). The expander opens the first time a log is opened in the
  session and stays available afterwards; with nothing to report it says
  the log was read as is (requested by a user of a release candidate).
  Where a filter is the remedy, the note has the button of the Next steps
  card that applies it; *Keep complete cases* and *Merge near-duplicate
  activities* follow the notes when they apply. The counts are taken
  while the log is read, on the whole log, and cached with it.
- **`pm4py_ucm.profile_table`, `pm4py_ucm.data_quality_report` and
  `pm4py_ucm.format_data_quality`**: the same report in Python. The
  exported pipeline prints it after reading the log (`read_log(...,
  report=[...])`), and its notebook shows it under *Load the event log*.
  Without `report` it skips the raw profile: the report costs about a
  third more time to read a log with long, mostly unique timestamps
  (`tools/benchmark.py --quality`, and its new `long-stamps` shape). The
  tutorial notebook has an exercise on it.

### Fixed — the exported pipeline reads timestamps as the app does

- **A table whose timestamps pm4py cannot parse in one go** (time zones
  mixed, or day-first stamps with fractions of a second) made the
  exported pipeline stop with "the dataframe should (at least) contain a
  column of type date", where the app read it. The pipeline now parses
  such a column as the app does, and leaves out the rows whose time
  cannot be read.
- **One policy for both readers** (`pm4py_ucm.util.timestamps`), from a
  review of the above: the pipeline dropped every stamp it could not
  read, where the app refuses a column in which fewer than half of the
  values read as dates, so a rerun on a changed file could quietly
  analyse a third of its events; it now refuses the mapping, naming the
  column, as the app does, for the start column too. The app, with
  *Day-first dates* ticked, read **numeric** stamps (epochs, Excel serial
  days) as text and lost them all; day-first now changes ambiguous text
  dates only. With day-first ticked the app also kept a column where
  most stamps did not read; it is refused like any other. Both readers
  give the same events and notes on every pair of eight kinds of stamp
  (`tests/test_csv_timestamp_mapping.py`).
- **The hand-over network read a performer attribute with a space in its
  name** (`Assigned To`) as two missing attributes and found no
  performers. Attributes are separated by commas, as in the app's
  performer setting; a whitespace-separated list still reads when its
  names are columns of the log.

### Changed — a wait is never negative

- **When two activities overlap in a case, the wait between them is 0.**
  On a log with start timestamps, an activity that started before the one
  before it had ended used to have a *negative* waiting time, kept on
  purpose as information. Averaged with real waits it made a delay look
  shorter than it is, and nothing said why (reported by a user of a
  release candidate). Such a wait now counts as 0, everywhere a wait is
  measured: the model's edge waits, the hand-over network's delays, and
  the dashboards' waiting time, in the app and in the exported script.
  The information is kept as a count: `PerformanceStats.pair_overlaps`,
  `HandoverEdge.overlaps` and `HandoverNetwork.overlaps`; the
  Organisation view says how many hand-offs overlap, and Next steps has
  a card, *Activities overlap in a case*, under the Model view. Order is
  unchanged: of two overlapping activities the one that ends first comes
  first. **Figures change** for logs with overlaps: means and totals of
  waits go up, minima are 0 at least. `docs/metrics.md` is updated.
  What overlaps is read from the two instants, whatever clock the delay
  is counted on (a calendar closed that day gave both the same working
  second, and the overlap was not counted). An event **without a usable
  start** gives no wait: the hand-over network measured to its completion
  instead, or took a start later than its own end, and reported a delay
  that was never observed; the hand-off is still counted. A mean wait is
  over every transition measured, overlaps included as 0. A saved
  dashboard or a target on waiting time is computed with the new rule
  from this version on; a page exported earlier keeps the old one.
- **Next steps says when a repeat is probably a duplicate row.** The
  card *Collapse repeated events* now also shows under the Model view,
  where the self-loop is seen, and says how many of the repeats carry
  the same time as the event before them (a row written twice, or a
  start row and an end row), which is not rework.

### Added — the mined conditions in plain language (#351)

- The **Conditions** tab of the Scenarios view says each guard mined per
  OR-fork as a sentence: `Amount > 500000 && Channel == Web` reads *when
  the Amount is above 5,000.00 and the channel is Web*. Names are the
  log's (without `case:`), numbers are at their own scale (an amount
  with cents is mined as a whole number a hundred times larger), values
  are as written before they were made model identifiers; ranges, lists
  of values and negations have phrasings of their own. A switch goes
  back to the formula, and `condition_mining.csv` carries both (new
  column `in_words`). A deterministic rendering, no language model.
  A condition on the variant (`variant_id == v3`) is said not to be a
  rule about the case's data. The sentence is not written into the
  `.jucm`.

### Fixed

- **A dashboard widget saved wider than the grid squeezed the others to
  slivers.** On a page narrow enough for the two-column grid (the
  dashboards frame is narrower than 900 px in a 1280 px window), a widget
  saved four columns wide, as the suggested heatmaps are, made the grid
  add columns and left the real ones a few pixels wide: the suggested
  *Bottlenecks* dashboard showed three of its numbers as slivers. A
  widget's width is now capped at the grid's columns, and follows the
  page across the breakpoint.
- **A saved project's cost overlay came back without its cost
  metrics.** Opening a project draws the page once before the log is
  read, and in that run the rail saw no cost columns and dropped the
  cost metrics from the overlay for good. They are now judged once the
  log is read. Found while making the 0.10.0 screenshots.
- **A blank performer was a name in discovery and hand-over.** A role
  or resource that is empty or only spaces is now missing everywhere, as
  the authorisation check, the costs and the privacy step already read
  it: the mined model no longer has a component named with spaces, the
  hand-over network falls back to the next performer attribute, the
  data-quality report counts the event as having no performer, and a
  missing value in a list of traces no longer raises.
- **A log opened after a protected one took its rates and calendar
  along.** The cost model and the business calendar belong to the
  session and name people. Opening the exported filtered log in the same
  session, as the Save window advises, gave the next project the first
  one's rates and shifts, with every original name. After a protected
  log they are no longer carried over, and the page says so. Without the
  privacy step, settings follow from one log to the next as before.
  Found by a recheck of the release fixes.
- **A dashboard made on the original log could report on the wrong
  person once the privacy step was on.** Dashboards were kept per file,
  whatever the filter: a saved filter for a performer really named
  *Resource 1* selected, on the protected data, the cases of whoever had
  been given that pseudonym, with a plausible figure and no sign of it;
  and exported pages carried the names typed on the original log.
  **The protected data now has its own set of dashboards.** With the
  step on, the view opens on a new set and says so; yours are kept and
  come back when the step is off. A project opened with the step on
  restores only dashboards that were saved from that same protected
  data. **A definition file loaded in the page (*Load definition*) is
  checked the same way**: on protected data it loads only if it was
  saved on that same protected data, and a definition from the original
  log, an older file, or another mapping leaves the dashboard as it was
  and says why (it reported a successful load, then selected River's
  cases for a filter on *Resource 1*). Without the privacy step,
  definitions load on any log as before. Found by three rechecks of the
  release fixes (#353).
- **A dashboard date filter missed cases before 1970 or after 2106**: a
  case's start was kept in a form that wraps around outside those years.
- **A start a fraction of a second after its own end** (a rounding in
  the source system) was taken as valid by the dashboards, which count
  in whole seconds: the event then showed a service time of 0 and a wait
  as long as the gap before it. It is checked before rounding, as the
  model and the hand-over network already did.
- The hand-over network is computed about as fast as before the change
  of the waits (the comparison of instants was made per event through
  pandas; it is on plain arrays).
- **A protected bundle could still name people** (a release review of
  15 December 2026; reproduced with made-up data, in one session):
  - a dashboard's filter kept a performer's real name in the bundle's
    project file, beside a log that no longer had it. **A protected
    bundle now carries no dashboard**; the Save window says so before
    the download, and yours stay in your browser;
  - a rate or a shift assignment for someone who is not in the log was
    written as it was. Such entries are left out, and counted in the
    Save window.
  The Save window and `docs/privacy.md` now also say what the step is
  for: it protects the log a bundle carries and the settings that name
  its people; to work on protected data, export the filtered log and
  open that file.
- **The filtered log prepared in Save… could be another mapping's.**
  With the same file opened twice under two column mappings in one
  session, the second opening was offered the XES and CSV prepared for
  the first, in which a column since chosen as the case id was an
  ordinary attribute, unprotected. The files are prepared again for each
  mapping.
- **A project opened after another on the same log could keep the first
  one's family.** A project that restricts a family to some values
  followed by one that names none mined the first one's values; another
  attribute was saved as the first one's. Taking another log left the
  previous family's attribute and values to be saved with it.
- **The same content under another file name** kept the first name, in
  the project and as the default name of what Save writes.
- `pm4py_ucm.pseudonymise` no longer fails on a categorical column cut
  down to some of its rows, nor on binning a nullable number column that
  holds one value.
- **Tutorial:** a mission played again keeps the day it was first
  completed; loading an older progress file no longer changes the
  summary's dates.
- **A log opened again in the same session lost its costs, and could
  be given a performer it does not have.** After a second log, going
  back to the first left its cost columns out (the Model view showed no
  cost) and kept the second log's performer attribute, even when the
  first log has no such attribute. A log taken again is now given its
  first choices again; what a project sets still comes after. Found by
  a review of #339–#341; older than those changes.
- **A rename mapping file's header.** The Rename window says a header
  line is skipped. `original,new` was read as a mapping, so an activity
  named *original* was renamed; and every line whose first name was
  *Old* was dropped, a real one included. The first line is skipped when
  it is `original,new` or `old,new` (in any case), and nothing else is.
- **The Business calendar window did not open on a log dated before
  1900 or after 2100**: the holidays' year boxes stopped the whole
  window, the working week with it. The boxes offer the years the log
  shares with 1900–2100, and the window says so.
- The Business calendar and Cost model windows no longer keep the
  tables of their earlier openings in the session.
- **A family mined again could be drawn as the one before.** With
  traversal figures on the model, a family mined with the replay and
  then again with the replay dropped showed the first family's grid: the
  two had the same identity for the kept drawings. The replay is part of
  it now. Found by a review of #334–#336; older than those changes.
- **The session report could show a family's old costs and times.** A
  family mined with a cost column, or on the clock's time, stayed in the
  Dashboards' session report after the column was removed or the working
  clock switched on. Such a family is now set aside until it is mined
  again, as after any other change to what it is mined from.
- **A family from the project opened before.** Opening another project
  on the same log, one that defines no family, left the first project's
  family in the Dashboards' session report. A project now starts without
  one, and mines its own.
- **The family's report inside the session report had no currency.**
- The Model view, the Scenarios view after a synthesis and the Family
  view's Compare tab now draw a log that has no name.

- **The Dashboards page could show the figures of a table it was not
  built from.** The page is kept between runs, and what identified it
  left out part of what its figures depend on. The same file opened
  under another name showed the first name, in another person's session
  too on a shared server; a change of currency, or of the column a time
  is read from, left the earlier figures on the page while everything
  else in the app had moved on. Found by a review of #333; present since
  the dashboards.
- **A widget pinned to a dashboard could be created in the next
  project.** A pin made in the Model or the Organisation view waited for
  the Dashboards page, and went on waiting when another log or project
  was opened, whose dashboards then gained the widget. It is dropped
  when another log is accepted and when a project is opened. Found by
  the same review.
- **A time window could be applied with the mode chosen before.** In
  **Filter the log…**, *Time*: after a range was set and then removed
  (*Whole log*, or the two dates put back by hand), a mode picked next
  was shown as chosen, but the next range took the earlier mode. A
  window meant as *First event in the window* could be applied as
  *Touching the window*, and keep cases that started before it. The
  mode shown is now the mode applied. Found by a review of #327–#331;
  present since the window (0.10.0a2).
- **Next steps under the Model view: *Decomposition…* stopped on an
  error.** The card's button raised a Streamlit exception and no window
  opened. The cards under a view's title now act before the page is
  drawn again. Found by the same review; present since those panels
  (0.10.0a2).
- **Dates entered in the wrong order** (a *To* before the *From*) were
  read as the range between them, while the two boxes and the chart went
  on showing them crossed. The boxes now show the range used.
- **The day a case starts on could be missing from the Time tab.** With
  start timestamps, an activity begun late one day and completed the
  next made the case start a day before the earliest date offered; on a
  log of one such day the tab said there was no window to choose.
- **Enter on a performer of the hand-over network did nothing.** A
  click highlighted the performer's hand-offs, the keyboard did not: the
  viewer read the pointer's position, which a key press has not.
- **A Filters draft could outlive its window.** A Next steps card that
  opened another window from inside **Filter the log…** left the
  unapplied changes in the session, where they stayed when another log
  was opened (they were never applied to it). They are dropped, as the
  window says, and so is any draft when another log opens.
- The Organisation view's *Rates & calendar* tab said holidays and
  calendars per role were to come; it now points to **Business
  calendar…**. The hand-over network is announced under its own name
  rather than as "Process model diagram".

- **Opening another log could stop the app on an error.** With a
  business calendar on *Working time* and the Privacy step on, choosing
  another log or project in **Open…** left the page on
  `KeyError: log_bytes`. Found by the browser journeys once a mission set
  a calendar; present since calendars met the Privacy step (0.10.0rc3).
- **The case file *Who waits for whom?* could not ask its first
  question.** Started before the Organisation view had been opened, it
  detected the view and then said *The app cannot ask this on the log as
  it is now*, leaving only Skip, until something else ran the app again.
  The question is now asked as soon as the view opens. Reported by the
  maintainer; present since the tutorial (0.10.0rc7).
- **A reset of the tutorial's progress could come back.** With the app
  open in two tabs of one browser, progress reset in one tab could be
  written back by that same tab after the other tab had drawn its page.
  The browser's copy is no longer overwritten by a page drawn before the
  reset. Found by a review of #322; present since the tutorial
  (0.10.0rc7).
- **Continue in the Tutorial window started the mission again.** The
  answers already given to a case file were forgotten and the activity
  log gained a second opening; for the dashboard mission the count of
  dashboards was taken again. Continue now carries on. A mission's own
  tile in the list still starts it again. Found by the same review;
  present since 0.10.0rc7.
- **The split advisor's suggestion was reported for the wrong log.** After
  the advisor had run on one log, opening another log in the same session
  left Next steps saying *The advisor ran: …* with the first log's
  attribute, and the tutorial's case file *One process or several?*
  accepted that attribute as the answer, even on a log that has no such
  attribute. The suggestion is now kept with what it ran on (the filter,
  the log and its column mapping) and is said only for that; a window
  opened in the run that opens another log no longer shows the last log's
  panel. The Split window's own panel says what the advisor has just
  found: it used to show the result of the run before, so the first
  opening still said *Ask the split advisor*, and an opening after a
  filter changed named the earlier attribute. Found by reviews of #318
  and #320; present since Next steps (0.10.0a2).

### Added

- **One hand-over shown on the model** (#350, from a user's feedback on a
  release candidate). The Organisation view's *Hand-over network* tab
  has a picker of the pairs of performers, most hand-offs first, and a
  button *Show on the model*: the Model view then draws the activities
  handing over and receiving, and the arcs between them, in dark orange,
  with the number of hand-offs on each arc, and dims the rest. A chip
  above the diagram says what is shown, with *Clear*. On a model cut into
  several maps each map shows its part and the stubs leading to one stay
  in view; there is no count on the stubs. The heat-map is off while a
  hand-over is shown. The highlight is in the on-screen SVG and its SVG
  download; the PNG and BPMN downloads and the dashboards draw the plain
  model. Each arc's number is the hand-offs that walk it; one walking
  several arcs is counted on each, so the chip's total is not their sum.
  It is dropped when another log is opened, and with a note when the pair
  is no longer in the network after a filter change. A name is not an
  identity (with the privacy step on, *Resource 1* is a pseudonym, and
  the original log may hold someone so named): the selection and the
  picker are bound to the data's identities (the log, its sheet and
  column mapping, the privacy step's settings, the performer attribute),
  and a change of any of them, the privacy step turned on or off
  included, clears the hand-over with a note inviting a fresh choice;
  ordinary filters keep it. The picker's choices are the pairs
  themselves, so a name holding the arrow cannot merge two (Codex's
  review). It is not saved in a project. In the library:
  `pm4py_ucm.algo.performance.pairs_on_model` (which arcs and activities
  some activity pairs run on) and `model_to_svg(highlight_pairs=…)`.

- **Share a completed tutorial on LinkedIn or Bluesky** (#346). Once
  every mission of the catalogue is done, *My journey* offers an image to
  download (a PNG of 1200 × 630 pixels: the journey with every mission
  ticked, the seven badges, the version, the day of completion in the
  browser's time zone, the number of missions, and the addresses of the
  hosted app and of the repository), two buttons that open Bluesky's and
  LinkedIn's own compose pages in a new tab, and a longer text to copy
  for LinkedIn and any other network. The image (with the app's logo)
  says the tutorial was *completed* and carries no name. Bluesky gets a
  short text within its 300 characters (a free, open-source process
  mining tool; Use Case Maps or BPMN models; scenarios, costs and
  hand-overs) and both addresses; LinkedIn takes only an address, the
  repository's (a better preview than the hosted app's), and the longer
  text, which lists what sets the tool apart, is pasted. Neither site
  attaches an image from a link: the text beside the buttons says to
  attach the downloaded one. The image is made in the browser; the app
  posts nothing and sends nothing. A mission added in a later version
  hides the section until it is done too.
- **A seventh case file in the tutorial, *Working days or calendar
  days?***: put the durations on a business calendar, work out the
  working hours of a step that spans a weekend, and read what the slowest
  activity takes on the working clock. The *Detective* badge now asks for
  seven case files. A trial for the first checkpoint of #305: what adding
  a mission costs.
- **An authorisation check: who may do what, against who did it** (#349,
  from a user's feedback). Say which roles, or which named people, may
  perform each activity, and every event performed by someone else is
  flagged. The Organisation view has a new tab, *Authorisation*: how many
  events and cases break a permission, tables per activity, role,
  resource and case, and the violating events (with a CSV). The
  *Authorisation…* window edits the table, a row per role or person with
  a **Permitted** box and the read-only **share** of the activity's
  events it performs; *Suggest* lists every pair the log holds, ticked
  when the share reaches 5 % (or another threshold) and unticked below,
  so the rare ones show as violations, the exceptions the table lists
  (the preview counts them, and the activities not checked). The table
  saves or loads as a CSV (`activity,kind,name,permitted`; a CSV without
  `permitted` permits every row). The rules: an event is permitted when
  its role, or its resource, has a ticked row for its activity; every
  activity in the table is checked, ticked or not, and one with no ticked
  row flags every event with a role; an activity not in the table is not
  checked; an event with no role (and no ticked row for its resource) is
  *undetermined*, not a violation, and a result with nothing judged says
  so rather than show a success; a person with several roles is judged by
  the role on each event; activities are compared exactly as written. The
  permissions are saved in the project with the list of checked
  activities. Behind the privacy step a name on a protected column is
  translated only through the mapping, by its typed value: a permission
  for someone the log does not hold matches no one (it cannot grant
  whoever got that pseudonym) and is never written out; in a protected
  bundle it is left out, its activity stays checked, and both the Save
  window and the recipient are told. A role or resource column the step
  is asked to hide counts as protected even when the log lacks it, and a
  blank or space-only role or resource is missing (undetermined, no
  pseudonym). The `permitted` column takes true/false words, 1 or 0;
  any other number is refused with its line. The Organisation view keeps
  its open tab, so Apply in the window comes back to *Authorisation*. The exported script carries them as
  `PERMISSIONS` and prints the check. In the library: `Permissions`,
  `suggest_permissions`, `performer_shares` and `check_authorisation`
  (`docs/metrics.md` §12). Not yet: a mark on the model's activities, a
  dashboard metric, and separation of duties.

### Added — for maintainers

- **The screenshots are made by a script** (`tools/screenshots.py`,
  `docs/screenshots.md`): twelve shots of the app at 2560 × 1600, each
  from a bundled sample or a project the script builds, for the READMEs,
  the start page's gallery and the docs pages. They are new for 0.10.0,
  BPMN first, with new ones for the time-window filter, costs, Next
  steps, the exported notebook and the tutorial. The start page's
  gallery moved to `ucm_app/constants.py`.
- **The documentation describes 0.10.0**: both READMEs (the view bar,
  the rail, the windows, the directory trees), the tests' guide
  (generated by `tests/gen_readme.py`), the session keys, a new
  `docs/maintaining.md` (how to add a mission, an exercise, a capability,
  a Next steps rule or tip, and how to remake the screenshots), the
  architecture page and the GRL goal model.
- **`web/streamlit_app.py` runs V7**, the cut-over's switch of the main
  deployment; V6 is deprecated like the older apps.

- **The curriculum covers everything** (#310): every mission and every
  notebook exercise is in a topic (17 topics), and a register,
  `curriculum/capabilities.toml`, gives each of 59 capabilities a
  teaching disposition: in the app, in a notebook, in both, in a
  document, deferred or of no educational impact. A Next steps card or a
  view feature that no capability names fails the suite. The index is
  `docs/curriculum_topics.md`; a pull-request template asks what a change
  does for a learner.

- **A curriculum catalogue**, `curriculum/topics.toml`: topics that link
  the in-app missions and the notebook exercises teaching the same
  subject, so that a change to one is a reason to look at the other. A
  pilot with one topic, *Hand-over of work*; `tools/curriculum.py --check`
  and the suite report a link that no longer points at anything, and say
  what to fix. Nothing in the app or the library reads it
  (`docs/curriculum.md`, #307).

### Changed — inside the web app, nothing visible (#305)

- The facts the tutorial's missions read are a function of their own,
  `ucm_app.tutorial.facts`, with named inputs; the app script keeps what a
  run records (the view shown, the dashboard mission's baseline) as
  separate steps. `docs/tutorial.md` gains the order of a run and the
  start of a table of session keys and their owners (#306).
- The facts the Next steps rules read are `ucm_app.guide.facts`, with
  named inputs. The app script says what it holds once per run, in a
  record (`guide.Run`), and neither Next steps nor the tutorial reads
  the script's global variables any more (#317).
- The tutorial's module is five: the catalogue, the facts, the engine,
  the progress file and what is shown of a learner's progress.
  `from ucm_app import tutorial` reaches everything as before. A mission's
  "why it matters" text and the tips that lead to it are part of its
  entry (#308).
- The SVG viewer's page and the app's style sheet are files
  (`web/ucm_app/assets/`), read when they change, and `app.py` is 590
  lines shorter (11,338). `tests/test_app_size.py` holds what the plan
  has gained: a ceiling on the script's length, no new `globals()`, a
  list of the functions over 150 lines, no module importing the script,
  no session state in a module variable, and no new test reading the
  rebuilt source (#311).
- The interface of Next steps (its window, the panel under each view and
  in each window, a card's button) is `ucm_app/guide_ui.py`, the first
  step of #312: every window ends with that panel, so it had to leave
  the script before the windows can. `app.py` is 11,158 lines.
- The Filter the log… window is `ucm_app/filterwin_ui.py`, beside its
  logic (#312); `app.py` is 9,945 lines. The session's keys and their
  owners are one page, `docs/session_keys.md`, which says of each value
  what it is about.
- The Organisation view is `ucm_app/organisation_ui.py`, the first view
  to leave the script (#313): it is handed what it needs in a record and
  imports without the app. The model viewer's function moved to `ui.py`.
  `app.py` is 9,538 lines. The open log and the filter in force, which
  every view needs, are one small record (`inputs.OpenLog`) that the
  facts' record and the view's record both hold.
- The Dashboards view is `ucm_app/dashboards_ui.py`, with its four
  cached functions: the first view that was part of the script's body
  rather than a function. It returns the fact table its page was built
  from, which the script keeps under the name it had. `app.py` is 9,201
  lines (#313).
- The Scenarios view is `ucm_app/scenarios_ui.py`, with the synthesis,
  the simulation and their cached helpers, which nothing else used.
  `app.py` is 8,304 lines (#313).
- The Model view is `ucm_app/model_ui.py`: the counts, the notes on the
  replay, the toolbar, the diagram and its downloads. The mining stays
  in the script, since every view reads its result. The heat-map
  palettes' names are in `ui.py`. `app.py` is 7,910 lines (#313).
- The Family view is `ucm_app/family_ui.py`, with the family's mining,
  its renderings, its report and their cached helpers. With it every
  view is a module that is handed what it needs: `app.py` is 6,108
  lines, less than half of what it was at 0.10.0rc7 (#313).
- Four windows left the script, each to a module of its own beside its
  logic: Performance overlay… (`overlay_ui.py`), Custom decomposition
  (`decomp_ui.py`), Rename activities… (`rename_ui.py`) and Split by
  attribute… (`split_ui.py`). None read anything of the script: they
  already took what they needed as arguments. `app.py` is 5,503 lines
  (#312).
- So did the three larger ones: Log columns & costs… with the column
  and wide-table mappers (`columns_ui.py`), Cost model…
  (`costmodel_ui.py`) and Business calendar… (`calendar_ui.py`).
  `app.py` is 4,063 lines. The Open… and Save… windows wait for #314.
- The rail (the sidebar) is `ucm_app/rail_ui.py`: it reads a run's
  settings from their widgets and returns them, with the three places
  the script fills later, in one record. `app.py` is 3,564 lines (#313).
- Small things from the reviews of those changes (#338): the attributes
  a log can be split on are found by a function of `logdata.py`, which
  Next steps, the log's card and the Family view share; Pillow's pixel
  limit is raised in one module; tests hold that the synthesis is handed
  the decomposition in force and that a pin does not follow to another
  log.
- What a mined family is mined from is said once
  (`ucm_app/family_id.py`): the guard that sets a stale family aside on
  every view and the Family view's own fingerprint are derived from the
  same record, where each had its own list and each lacked an input the
  other had. A parameter added to the mining fails a test until it is in
  that record (#337).
- The Family view is cut into one function per tab: Cells, Compare and
  Report are each handed a record of what they read (the open log and
  the view's settings), their code unchanged. The view itself draws the
  title, the attribute row and the tabs. A test goes from one tab to the
  next and back on one mined family (#337).
- Opening and saving left the script (#314): the Open… and Save…
  windows with their steps and the export check (`projects_ui.py`),
  taking a log into the session (`projects_log.py`), and applying a
  project (`projects_restore.py`). The guarded imports of `sessions` and
  of the two browser bridges are `bridges.py`. `web/sessions` is as it
  was, without Streamlit. `app.py` is 2,218 lines.
- Leftovers and suggestions from the reviews (#315, in part): the
  dashboards' page is keyed on one record of every input of its table
  (`dashboards_ui.TableKey`), held to that function's parameters by a
  test; the rail's returned record is typed and the rail opens the Open
  window itself; a tutorial helper that nothing called is gone; and
  `docs/session_keys.md` gains the rail, the calendar and cost model
  windows, and opening, saving and restoring.
- The tutorial's interface (the button, the strip, the window, the
  invitation and the tick) left the app script for
  `ucm_app/tutorial_ui.py`; the script hands it what it needs in a small
  record. `app.py` is about 700 lines shorter (#309).

## [0.10.0rc7] — 2026-12-13 (release candidate)

The seventh release candidate of 0.10, a pre-release on `next`: rc6 plus
the launcher fix for the deployed app (#292) and the in-app tutorial
(#293, PR #303).

### Added — a tutorial inside the web app (#293)

- **Tutorial**, a purple button beside Next steps and a card on the start
  page: 18 short missions over the six stages of the journey and six
  case files, all on the insurance claims sample. A running mission shows
  in a strip above the view, with what the app has detected and a
  question with predefined answers; the right answer is computed from the
  log, by the function the Performance overlay uses. Nothing forces the
  tutorial, and it is separate from Next steps (#294 to #298).
- **My journey**: the tutorial drawn as a Use Case Map, and seven badges
  (#299).
- **Progress file**, to carry progress to another browser or a later
  visit; a readable **summary**; and an **activity log** (CSV) of
  timestamped events that opens as an event log (#300, #301).
- **Progress is kept** in the browser (it survives a page reload), and in
  a saved project when *Include my tutorial progress* is ticked in Save…
  (off by default: it names a learner). *Reset my progress…* forgets it
  in both the session and the browser. A project's progress is taken only
  by a session that has none, or by the learner who saved it (#299).
- **Kind feedback**: a wrong answer gets a clue and another go; a
  completed mission is congratulated, with what the app saw, what was
  answered, why the feature matters and the badge earned.
- Review of the tutorial before the release (2026-12-12), all fixed:
  the count of fitting cases was wrong once infrequent paths had dropped
  cases (it mixed the log's count with the replay's); a mission never
  replaces an open log by itself any more, and counts only on the sample
  itself; a load or a reset in the window is written to the browser at
  once (and a bridge left behind cannot write old progress back), and
  a file left in the uploader is not loaded again after a
  reset; *Pseudonymise the performers* wants the performers hidden, not
  only the case IDs; an answer is asked again when the log changed under
  it; two identical attempts in one second stay two through a merge. The
  mission on start and end activities, which changed nothing on this
  log, gives way to **Keep the main variants**.
- Recheck (same day), all fixed: a Save window opened again after a save
  with *Include my tutorial progress* ticked showed the box clear and
  still put the progress in its first download; *Save the project*
  counted a project that was opened; a wrong answer could become right
  when the log changed; *Keep the main variants* took any variant filter;
  *Start a dashboard* completed on a dashboard made earlier (it wants
  one more); a loaded name was lost; a badge was announced again on a
  replay; the Compare stage had no badge (**Comparer**). The family
  question names the attribute ("Which product group's cases…"). The
  case file *The claims that do not fit* sends to the Model view, where
  its answer is, and the Scenarios mission no longer promises the cases
  that do not fit.

- Second recheck: a reset made in one tab was undone by another tab of
  the same browser that still held the progress (the tabs now agree on
  the last reset); the family question read "product_group group's" on
  the claims sample.

### Changed — Next steps: the cases that do not fit

- The card *Look at the cases that do not fit* sent to the Scenarios
  view, which only counts those cases. It now shows while fewer than
  95 % of the cases fit, opens the Model view, advises lowering the
  noise threshold, and is done at 95 % or more. On the claims sample,
  *Read the main paths* takes its former place among the suggestions.

### Fixed — tables sorted times and costs as text

- In the Organisation view (*Performers* and *Hand-offs table*) and in
  the Scenarios view's cost tables, a click on a time or cost header
  sorted the values as words ("7.6m" above "45.6m", "960" above
  "8,110"). They are numbers again, shown through a format. The
  hand-offs table's *From* and *To* are wide enough for the role names.
- A **"Did you know?" tip** whose feature has a mission links to that
  mission (#297).
- **Check again**, in the mission strip, for a step done inside a view
  (a dashboard added in the Dashboards view reaches the app at the next
  click). A mission that asks for a view is detected on arriving there,
  not one click later.
- A browser journey plays **every mission and case file** (#302). The
  journeys find Streamlit's widgets by role: they failed in CI only,
  where a newer Streamlit draws tabs and radios differently.
- `docs/tutorial.md` describes it, for learners and for maintainers.

### Fixed — the deployed app after an update (0.10.0rc6)

- On a deployment that updates in place (Streamlit Community Cloud after
  a pull), every page failed with a `TypeError` from the recent-projects
  bridge once rc6 arrived: the launcher refreshed the app, the library and
  `sessions` after a pull, but kept the two bridges as first imported, and
  rc6 had given their functions a new argument. The launcher now watches
  every package under `web/`, and a test holds its list to the folder. A
  server started fresh was not affected.

## [0.10.0rc6] — 2026-12-10 (release candidate)

The sixth release candidate of 0.10, a pre-release on `next` and not on
PyPI: rc5 plus one fix a user can meet, three corrections to the export
check that rc5 introduced, and documentation.

**What you may notice.** A click made just as the start page or a model
appears is no longer lost (#282): in rc5 and before, a sample clicked the
instant the page showed sometimes did nothing, most often in Safari and
other WebKit browsers. Nothing else changes in how the app or the library
behaves, and projects saved with rc5 open as they did.

**Not checked for this release.** The journeys in the real Safari did not
run on the fix (#289): GitHub assigned no macOS runner, twice. The same
journeys pass in Playwright's WebKit.

### Documentation

- The two overviews in `docs/` are refreshed for 0.10.0rc5. The
  architecture page shows the parity and constraints workflows, the
  benchmark and the export check, and every box in its diagrams now links
  to the module, document, workflow or site it stands for. The goal model
  describes the tool only (papers and presentations are out of scope),
  uses jUCMNav's four contribution labels and notation, is laid out wider,
  and its graphs are interactive: clicking an element highlights what it
  is directly linked to, hovering shows its description.
- `docs/accessibility.md`: the model as a table or an outline is **decided
  against**, with the reasoning (#268): a text form faithful to a real map
  is no easier to follow than the picture, and a readable one is not the
  model. It leaves the list of what is left; the statement says that the
  picture has no text alternative and none is planned, and names the
  tables that carry the model's figures.

### Fixed — a click lost just after a page appears (#282)

- A click sent in the same instant as one of the app's two invisible
  bridges answering (the recent-projects list, a moment after the start
  page shows; the dashboards store, a moment after a model shows) did
  nothing: the bridge's answer asked for a rerun of the whole app, and
  Streamlit's fast reruns replaced the click's run, not yet started, with
  that one, so the click's callback never ran. About one start-page load
  in ten in WebKit, whose frames mount late; rarer elsewhere.
- A bridge with nothing to say now says nothing: no recent project, or no
  dashboard for the open log, which is every new browser. When it does
  answer, it asks for its own fragment, which waits behind a pending run.
  The saved dashboards are also dropped from the session when another log
  opens, where they stayed until the bridge answered for the new one.
- A browser journey opens a sample on one click, with no second try, and
  fails if a bridge answers in a new browser or if the page asks for a
  rerun of the whole app on its own.

### Fixed — the export check, from a review of 0.10.0rc5

- **A single free-text note was reported as nothing.** rc5 made a column
  with one value a small group rather than free text; with the smallest
  group at 1, a log of one case with one note then had no finding at all.
  A lone value that reads like a sentence (three words or more) is free
  text, whatever the threshold; a lone label is still a group.
- **Values on rows without a case id dropped out of the column table.**
  Such a row supports no group (rc5), but it ships: its values count
  among the column's distinct values, and a value only such rows hold is
  reported as held by no case.
- **The bundle's report could be the previous settings' report.** Two
  privacy settings can write the same bundle byte for byte (case ids that
  already read *Case 1*); the Save window kept its report by the bundle's
  content alone and showed the first settings' treatments for the second.

## [0.10.0rc5] — 2026-12-10 (release candidate)

The fifth release candidate, a GitHub pre-release on `next`, **not on
PyPI**. It answers an external non-functional assessment of rc3 (security,
privacy, accessibility, learnability, performance, first impressions,
ethics, maintainability): what belonged in the repository was built, and
an external review of the result was fixed before this candidate.

**Before upgrading**, behaviour a user may notice:

- **Save… can say what a file contains** (the export check), when asked:
  it is off by default and never holds a download back.
- **The Save… window stays open** until it is closed; it used to vanish
  when the app refreshed itself just after a project was opened.
- **The Model view shows its diagram sooner**: the view's introduction is
  behind the **?** of the counts line, and the "Done." box is gone once
  mining has finished.
- **The dashboard page names the log without its extension** (`claims`,
  not `claims.csv`), as the exported pipeline always did.
- **Tables**: a column used as the case id, the activity or the timestamp
  is no longer also kept under a name such as `org:resource` unless a
  resource (role, start) was mapped to it. Such a file loses a column
  that held a copy of its case ids.
- **In Python**, `pseudonymise(…, time_shift=True)` now shifts event
  timestamps held as text (it left them, silently), and raises when they
  are not dates.
- **Compare** adds a line under its figures when a side has few cases.

For maintainers: workflow actions are pinned by commit; each release gets
`constraints-<version>.txt`; the parity corpus and the Safari journeys
run on a release pull request labelled `parity` and `safari`.

### Fixed — an external review of `next` at 65b4089

Thirteen of its fourteen findings, each with a test that fails on the code
before it. Two concern what leaves with a shared log:

- **A mapped case id could leave under another column's name.** A table
  whose case id sits in a column headed `org:resource` (or `org:role`,
  `start_timestamp`), with nothing mapped to that role, kept the column
  as if it were the resource: the export and the bundle carried the
  original ids beside *Case 1, Case 2*. The loader and the exported
  pipeline now keep a source column under its own name only when the
  mapping writes that name.
- **The bundle's export check listed a log the bundle does not hold.**
  With a cost model behind a date shift the bundle's log has the frozen
  prices in a column (`cost:model`); the check was computed before that
  column was added. It is now read from the log the bundle writes
  (`sessions.privacy.bundle_log`).

In the export check and `pseudonymise`:

- `pseudonymise(…, time_shift=True)` left event timestamps held as
  **text** where they were while the mapping, and the check, said they
  had moved. They are read as dates first and shifted; text that is not
  a date raises a `ValueError` naming the column.
- Settings that leave a flag out (`{"time_shift": True}`) are read with
  `pseudonymise`'s own defaults, cases and resources on: they were
  reported as original.
- A finding's `n_cases` is the number of cases, not of values (three notes
  in two cases said three).
- An event without a case id no longer counts as a case holding its
  values: one known case and one such row made a group of two.
- A column with a single value is a small group, not free text.
- Rare paths are compared as sequences: a path A, B and a single activity
  whose name held the internal separator were one variant.

Elsewhere:

- **A kept Save… window could block Next steps**: when the guide was
  asked for while Save… was being kept open, Streamlit refused the second
  window. Save… now gives way to it, as it did to the windows drawn
  before it.
- The rail's logo has a text alternative; the guard now refuses any
  `.image(` call in the app, not only `st.image(`.
- `tools/benchmark.py --baseline` no longer compares two different jobs:
  rows whose log differs from the baseline's (another `--scale` or clock)
  are marked and left out of `--max-ratio`.
- The parity corpus checks the **value** of a setting that is meant to
  differ in a bundle (the other filters kept, the standard column names,
  the same rates with frozen prices), not only that it differs; it has a
  fixture for the mapped case id, and checks the filtered log for
  original values in the app and in the exported pipeline.
- Two tutorial answers no longer overstate: real logs *often* have rare
  paths, and a cost model without a calendar charges the nights and
  weekends *inside an event's own interval*, never the time between two
  events.

Not changed: the README's notebook links stay absolute (`blob/main`).
PyPI renders this README and cannot resolve relative links; they point at
the released line, and at the same notebooks once `next` is merged.

Not fixed: in WebKit, a click that opens a sample is sometimes ignored
and the session then ignores every later one (the review reproduced it in
WebKitGTK, one fresh session in five, with the app idle). The cause is
not known; the browser journeys reload the page after three lost clicks.

### Changed — the diagram in the first screen (#269)

- **The Model view's diagram starts higher.** On the claims sample its top
  edge moved from 772 to 520 px on a 1440 × 900 window, from 952 to 677 px
  on a 1024 × 768 laptop (it was below the fold) and from 1,321 to 762 px
  on a 390 × 844 phone (also below). Four things made room:
  - the view's title and introductory paragraph are behind the **?** of
    the counts line, with the explanation of the counts;
  - the mining status box is cleared once mining is done (it said only
    "Done."); it stays while mining runs and when it fails;
  - the sentence on how many cases fit the model keeps its first two
    statements on one line, the consequence behind its **?** (the longer
    forms, when cases are not counted or the fit is low, are unchanged);
  - on a phone the Model toolbar stays on one row (its buttons are icons
    at that width) instead of four stacked rows.
- The pre-release notice is shorter.
- A browser journey holds it: at the three sizes the diagram begins inside
  the window.

### Added — what to read beside a comparison (#263)

- **Compare** names a side that has few cases: when a member has fewer
  cases than the project's *Smallest group* (5 unless changed), one line
  under the figures says which side, with its number of cases, and that a
  mean over so few moves a lot with one case. It says nothing when both
  sides are large enough. With durations on the working clock, one line
  names the clock.
- Where case counts already were, for the record: the *Cases* card and
  `n=` under each picture in Compare, the *Cases* column of the
  Organisation tables, `n_cases` in the family report, and the tooltip of
  each bar or cell of a segmented dashboard widget.

### Changed — reproducible builds (#270)

- Every action in the CI workflows is named by commit, with its tag in a
  comment (`actions/checkout@<sha> # v5`): a tag can be moved by its
  owner, a commit cannot. `tests/test_workflows.py` keeps it so.
- Each release (and pre-release) gets `constraints-<version>.txt` attached
  by the new `constraints.yml` workflow: `pip freeze` of what the
  deployment installs, after the app's start-up tests passed on that set,
  headed by the Python and Graphviz versions of the build. `pip install
  -c constraints-<version>.txt -r web/requirements.txt` reproduces it.

### Added — running your own instance (#271)

- `docs/deployment.md`: for whoever installs the web app for a team. What
  the app does not provide (sign-in, separation between users or teams,
  TLS, quotas, an audit log, storage), what it keeps and where (the
  session, the cache shared by the process, the visitor's browser), the
  settings an operator has (`PM4PY_UCM_CACHE_TTL_MINUTES`, the upload
  size) and their defaults on a private server (no expiry, 1 GB), and what
  is the operator's to decide. Linked from `docs/privacy.md`,
  `docs/README.md` and `web/README.md`.

### Added — exercises in the tutorials (#267)

- Seventeen exercises across the six demo notebooks: seven in the main
  tutorial (filtering events or cases, what is left after pseudonymising,
  predicting a model, pruning an infrequent path, who performs an
  activity, hand-overs along the model, when a model splits into maps) and
  two in each of the others (scenarios, families, dashboards, costs and
  calendars, sessions). Each is a prediction on a log of a few cases built
  in the cell, with the explanation folded under *Answer* and a collapsed
  cell that computes the answer and asserts it, so a change that alters an
  answer fails the notebook run.
- Each notebook opens with *Before you start*: what it needs, its sample,
  the first output to expect, and what to do when `dot` is missing or
  Jupyter was started from another folder.

### Added — a repeatable benchmark (#266)

- `tools/benchmark.py` times a whole task (open, the privacy step and a
  filter, the export check, the model with its replay-based counts and
  pictures, the pseudonymised bundle) on synthetic logs of three shapes:
  few variants, many variants, forty attribute columns. One CSV row per
  shape, state (cold, warm) and stage: wall time, process CPU time, peak
  memory, the log's size and the versions. `--baseline <csv>` prints each
  row's ratio to an earlier run on the same machine, `--max-ratio` turns
  it into an exit code. Opt-in: neither the suite nor CI runs the
  measurement. `docs/miner_performance.md` §7 has one machine's figures
  (`docs/benchmark-reference.csv`) and how far two runs of the same code
  differ.

### Tests — the parity corpus (#265)

- `tests/test_parity.py` computes thirteen tiny synthetic projects three
  ways (the V7 app, the bundle it saves reopened in a fresh app, the Python
  pipeline it exports) and holds them to one another: the filtered log, the
  mined `.jucm` byte for byte, the dashboards' fact table and targets, the
  settings after an immediate re-save, and what the bundle and the script
  disclose. The fixtures (`tests/parity/corpus.py`) cover mapped case ids
  in CSV, Excel and Parquet, dates with offsets and day-first, the privacy
  step with a whole-log and a per-case shift, a cost model with dated
  rates, prices frozen behind a date shift, a business calendar on the
  working clock, a dashboard with a target and a family value selection.
  What is meant to differ is written in the corpus with its reason, and
  the test fails on anything else. Off by default (about three minutes):
  `PM4PY_UCM_PARITY_TESTS=1`; CI runs it before a release (`parity.yml`:
  by hand, on a pull request labelled `parity`, when a release is
  published), like the Safari journeys. `tests/README.md` says how to add
  a fixture.
- The dashboards name the log by its file's stem (`claims`, not
  `claims.csv`), in the app as in the exported pipeline: the corpus found
  the two pages headed differently.

### Fixed

- **The Save… window could close by itself.** A window is drawn only in a
  run that calls it, and the app starts runs of its own (the dashboards
  bridge acknowledging a write, just after a project is opened): Save…
  opened in that moment vanished. It now stays until **Close**, Escape or
  ✕, or a *Next steps* button that leads elsewhere; if a run opens another
  window, Save… gives way to it. Dismissing it with Escape or ✕ now reruns
  the app once. Found through a browser journey that failed once in
  Firefox; that journey's download step also retries now.

### Added — the export check (#264)

- **Save… can say what a file with event data contains**, and what in it
  could still point to a person. **Off by default**: a toggle in the
  window turns it on for the session, and nothing is computed until then.
  One line on the bundle's card and on the
  filtered log's card, and *Export check: what these files contain* with,
  for each file, every column (treatment, case or event level, distinct
  values, one value as the recipient sees it) and the findings, each with
  its remedy: original case IDs or resource names, exact dates, free
  text, exact numbers, values shared by fewer than **k** cases, and (as
  notes) rare variants and a whole-log date shift. It informs: no download
  waits for it. Treatments are read from the privacy settings, never
  guessed from values. It looks at one column at a time (combinations of
  attributes are not checked; documented).
- The bundle's check runs on what the bundle carries, the whole log behind
  the privacy step, and says when cases the other filters leave out are
  inside.
- *Filter the log… › Privacy*: **Smallest group (export check)**, the k
  above, 5 by default, saved in the project (`privacy_min_group`).
  Changing it re-mines nothing.
- `pm4py_ucm.export_check(log, privacy, min_group, cost_columns=…)` returns
  the column table and the findings (`ExportCheck`, `Finding` in
  `pm4py_ucm.util.privacy`). The exported pipeline calls it on the filtered
  log, prints the findings and writes `export_check.csv`
  (`PRIVACY_MIN_GROUP`), only when the project has the privacy step.
- `docs/privacy.md`: the export check, and a table of what each
  downloadable file contains.

### Fixed

- **Model toolbar, narrow: Height, Export and Pin had no accessible name**
  (#260). Below 760 px the toolbar keeps the icons and drops the words,
  which would wrap one letter per line; the words were removed with
  `display: none`, which also removed the buttons' names for a screen
  reader. They are now hidden from sight only. A browser journey checks,
  at 1440, 900 and 320 px, that each button is named and that no label
  takes more than one line.
- **Pictures drawn by the app have a text alternative** (#260): the start
  page's gallery (decorative, described by the text beside it), the overlay
  preview, the decomposition outline and the time-mode cards. `st.image`
  writes an `<img>` without `alt`.
- The README announced five tutorials and listed six (#261).

### Added

- `SECURITY.md`: supported versions and how to report a vulnerability
  privately (#259).
- `demo/README.md`, *Where to start*: a short first route through the main
  tutorial, and a task index over the six notebooks (#261).
- Start page: each sample states the question it answers (#262).
- `docs/metrics.md` §4.1, *Reading a comparison between groups*: how many
  cases, what kind of cases, which clock (#263).

- Two generated overviews in `docs/`, served with the API reference on
  GitHub Pages: `docs/architecture/` (six diagrams of the packages, the web
  app and the external systems, with a dated status table; generated by
  `tools/architecture_page.py` from a diagram specification) and
  `docs/goals/` (the project's goals as a GRL model, `PM4Py-UCM-goals.jucm`,
  that jUCMNav opens; `tools/goals_page.py` renders the page and its figures
  from the file's own coordinates). Two tests hold them in place:
  `test_architecture_layers.py` freezes the ten imports that run against the
  package's layer order, and `test_docs_pages.py` fails when a page is stale
  or the goal model is inconsistent for jUCMNav.

## [0.10.0rc4] — 2026-12-08 (release candidate)

The fourth release candidate, a GitHub pre-release on `next`, **not on
PyPI**. Fixes only (and browser tests): four rounds of external review
(Codex) after rc3, every fix with a test that fails on the code before it.

**Before upgrading**, behaviour a user may notice:

- **Opening a project replaces the one before**: a setting the new project
  leaves out or sets to null goes back to its default (it used to keep the
  previous project's value).
- **The working clock counts elapsed time** across daylight-saving changes
  and keeps fractions of a second; behind the privacy step's date shift the
  calendar's holidays move with the dates.
- **Table logs**: the case id is kept as written (only an empty cell is
  missing: a case named `NA` is a case), the activity, role and resource
  are read as text (`007` and `7` are two performers), and the mapped
  source columns of the case id, activity and timestamp are no longer kept
  beside the standard columns (an ƒ condition naming such a source column
  must name the standard one).
- **Shared bundles with shifted dates ship their prices**
  (`CostModel.priced_in_log`), computed on the original log;
  `sessions.privacy.pseudonymised_bundle` then needs `original_log=`.
- **Dynamic stubs** run every plug-in whose precondition holds and rejoin
  them on the exits taken; jUCMNav runs only the first
  (JUCMNAV/jUCMNavPlus#32).

### Added

- **Browser journeys** (`tests/browser`, docs/browser_testing.md): the app in
  Chromium, Firefox and WebKit on every PR (CI job `browsers`), and in the
  real Safari on a macOS runner before a release (`safari.yml`): the model
  viewer from the keyboard, and two projects through the browser's storage,
  a reload, an upload and a download.

### Fixed

#### Round 1: the rc3 review

Found by an external review of 0.10.0rc3 (Codex: tests written from the
docs, then probes from the code); each has a test that fails on rc3.

- **Simulator, dynamic stubs with several exits.** Plug-ins entered
  together that left on *different* exit arcs stalled the run: the join
  counted every plug-in bound to an exit, not the exit each one took, so
  neither continuation ran and both end points were reported unreached.
  The join now follows the exits actually taken.
- **Cost model, suggested rates.** A worker who works in two roles was
  charged another worker's rate in their second role (the role vote used
  each person's usual role only); a numeric performer (42) never found the
  row `"42"` suggested for it and cost 0; an event of exactly one minute
  was left out although the rule says "at least a minute". One spelling of
  a performer's name (`util.names.name_key`) is now shared by the rate
  table, the suggestions, the rate editor and the calendars.
- **Calendars per role and resource:** a missing performer in a nullable
  text column (`pd.NA`) raised "boolean value of NA is ambiguous" instead
  of falling back to the role's calendar.
- **Working clock across daylight saving.** Durations on a calendar with a
  time zone dropped the UTC offset: a 24/7 calendar in Paris measured the
  spring-change hour as two hours and the autumn one as none (and an
  interval inside the repeated hour as negative). The clock now counts
  elapsed working seconds (docs/metrics.md §11.5).
- **Branch costs on a log that cost nothing:** the total and per-case cost
  (both 0) were dropped with the undefined share; only the share is.
- **Exported pipeline.** A dashboard widget whose *title* mentioned
  "behavioural variant" made every scheduled `--check-targets` run mine a
  process tree; only an axis or filter on the variants does now. The
  exported dashboards page opens on the project's active dashboard and in
  its saved colour palette (it opened the first one, in the default
  palette).
- **Targets on the working clock:** the goal read "≤ 0.0416667 d" beside
  an actual of "2.0 work-h"; it is written in working hours too, in the
  scheduled check and in the browser, which also printed it with 17 digits.
- **Case ids that look missing:** a CSV case named `NA`, `null` or `N/A`
  was dropped by the app and by the exported reader (pandas' default
  missing-value tokens). Only an empty cell is a missing case id now.
- **Hosted expiry:** `PM4PY_UCM_CACHE_TTL_MINUTES=Infinity` (or `1e999`)
  was accepted as an infinite expiry; it now falls back to the default.

#### Round 2: projects, shared bundles and exported Python (PR #252)

A second external review (Codex), of `next` after PR #251, on projects,
shared bundles and the exported Python. Each fix has a test that fails on
9ed3be2.

- **Opening project B kept project A's settings.** A setting B left out or
  set to null (cost model, calendar, renames, family, overlay picks, …)
  kept A's value, and the next Save wrote it back. Opening a project now
  resets what it does not set (docs/sessions.md §8).
- **Family values lost on an immediate re-save:** saved before the Family
  view was opened, the value selection became null.
- **An upload named like a sample** (`RefundProcess.csv`) was saved as the
  sample, so a settings-only resume attached the bundled file.
- **A shared bundle named a real person** in the cost model's own copy of
  the calendar.
- **A shared bundle with shifted dates cost something else:** reopened,
  the shifted events met other dated rates, holidays and clock changes
  (35 became 10). The prices are now computed on the original log and
  shipped with it (`CostModel.priced_in_log`; docs/privacy.md).
- **Dated default rates** dropped by the Cost model window (two March
  hours at 50/h priced 20 instead of 100); the rates CSV rounded numbers
  to six digits (12345.67 → 12345.70).
- **The calendar window reset a custom assignment column** (`employee_id`)
  to `org:resource`, so the shifts matched nobody.
- **Working clock:** the daylight-saving correction of 0.10.0rc3's fixes
  depended on which instants were evaluated together; two open hours at New
  Year read one when the spring change day was a holiday.
- **Exported Python:** the replay opt-out still replayed the log when a
  branch-cost metric was picked (the app too); a gzipped CSV was sniffed
  compressed; a filter *value* spelled `attr:behavioural variant` made the
  monitor mine a tree.
- **Case ids that look like years** (`001`, `002` or `1999`, `2026`) were
  parsed as dates by `pm4py.format_dataframe`, in the app and the exported
  reader. The case, activity, role and resource columns now stay text.

#### Round 3: shared files, project switching and readers (PR #253)

A third external review (Codex), of `next` after PR #252. Each fix has a
test that fails on 1bc4e49.

- **A shared log carried the original case id beside its pseudonym**: a
  mapped table kept its source column (`Ticket`). The loader (app and
  exported pipeline) now drops the source columns of the case id, activity
  and timestamp, in CSV, Excel and Parquet. (A first fix gave any column
  whose values equalled an identifier the same pseudonyms: it missed
  numeric ids from Excel and Parquet, brought a dropped attribute back and
  rewrote a kept one that merely had equal values. It is gone.)
- **A shared project kept the family's original labels**: the value
  selection is a list per attribute, and it was looked up as one string.
- **A second project on the same log restored the first one's
  dashboards**: V7 never set the id the restore token is built from, so
  both shared one token and the browser skipped the second write.
- **Performers 007 and 7 shared one rate**: the activity, role and
  resource columns of a CSV are read as text (app and exported reader).
- **The umbrella option was lost on an immediate re-save.**
- **The Cost model window re-priced a shared, date-shifted log** (showed
  10 for 35), and Apply without an edit dropped the shipped prices.
- **The exported reader rejected a zip holding a `.xes.gz`**, and picked a
  Mac resource-fork entry listed before the log.
- **The working clock cut each instant to whole seconds** (0.2 s read 1 s).
- **Working time after the privacy step's date shift** was measured against
  the calendar's holidays on their original dates, so a one-hour event on a
  holiday read 0 before the shift and 1 work-h after. The holidays now move
  with the whole-log shift (app, exported pipeline, shared bundle). Under a
  per-case shift working time is a close approximation, since the holidays
  cannot line up with every case; the Privacy tab says so.

#### Round 4: the release assessment (PR #255)

- **Privacy decided by the mapping, not by equal values.** Round 3's rule
  (a column whose values equal an identifier's is a copy of it) missed
  numeric ids in Excel and Parquet, brought a dropped attribute back and
  rewrote a kept one that merely had equal values. It is gone: the loader
  drops the mapped source columns instead (see round 3's first item).

## [0.10.0rc3] — 2026-12-07 (release candidate)

### Added

- **Business calendar** (issue #175, stage 2, first part): working ranges
  per weekday (a lunch break is two ranges), holidays (dates or closures,
  typed or loaded from a `first,last,name` CSV, and saved to one; or the
  **public holidays of a country and region** for the years the log
  spans, from the `holidays` package, now a dependency) and a time zone,
  with presets. One app-wide switch in the rail, *Durations:
  Around the clock / Working time*, measures every duration of the Model,
  Family and Organisation views in working time, written in `work-h`
  (hours; never days, since a working day is not 24 hours) and said in
  the Model caption. A cost model counts its hours around the clock or on
  the calendar (its own working-hours preset of stage 1 becomes the
  calendar). Library: `pm4py_ucm.util.timing.BusinessCalendar`
  (`clock`, `worked_seconds`, presets), `calendar=` on
  `compute_performance_stats` / `annotate_performance` (parameters),
  `case_durations`, `compute_family_stats`, `discover_handover`,
  `performer_profile`; projects carry `business_calendar` and `clock`, the
  exported script `BUSINESS_CALENDAR` / `CLOCK`.
- **Dashboards on the working clock** (issue #175, stage 2, second part):
  with the switch on *Working time*, every duration metric of the
  dashboards (case duration, time between activities, service, waiting
  and sojourn times, edge times, hand-over delays, and `duration()` in ƒ)
  counts the business calendar's working time and reads in `work-h`,
  axes included; dates and the time axes stay on the calendar. The fact
  table carries two more buffers, `wdt` / `wsdt` (`build_fact_table(
  calendar=…)`), and the JavaScript engine reads them as the Python one
  does.
- **Calendars per role and resource** (issue #175): in *Business
  calendar…*, named weekly patterns (a night shift is
  `Every day 19:00-24:00, 00:00-07:00`; `24/7` is all the time), each off
  on the holidays or not, and which role or resource follows which (a
  resource wins over its role). An event's own time, its service time and
  the hours a cost model charges, counts on its performer's calendar;
  waiting and case durations stay on the process calendar, which may now
  run through the holidays (*The process stops on these days*). Saved and
  loaded as one CSV; carried by projects, shared bundles (translated to
  the pseudonyms behind the Privacy step) and the exported script.
  Library: `BusinessCalendar(shifts=, assign=, process_holidays=)`,
  `event_seconds`, `parse_week` / `format_week`, `shifts_to_csv` /
  `shifts_from_csv`, `pm4py_ucm.util.privacy.translate_calendar`; the
  dashboards' `wsvc` buffer.
- **Cost along the model and per scenario** (issue #175): three edge
  metrics in *Performance overlay…* (Cost, on edges) price each branch
  of a choice, a parallel fork (marked `∥`) or a loop: the work on that
  branch per case that took it (per round on a rework loop, with the
  rounds), in total, and as a share of all cost, coloured by the cost
  heat-map. They need costs and the replay. In the Scenarios view the
  Simulation tab says what each scenario's cases cost, and *Compare A
  vs B* gives B against A per case and the activities that make the
  difference; the exported script writes the same as
  `scenario_costs.csv` and `simulation_compare_costs.csv`. Library:
  `COST_EDGE_METRICS` (`cost_branch_case`, `cost_branch_total`,
  `cost_branch_share`), `scenario_cases`, `scenario_costs`,
  `compare_scenario_costs`.

- **Cost model** (issue #175, stage 1): hourly rates per role and per
  resource (a resource's own rate wins, a default rate covers the rest),
  a fixed cost and an optional working time per activity, and rates that
  change from a date. `cost(event) = fixed + rate × hours`, each event
  priced with its own performer. Hours are end − start, either around the
  clock or only inside a **working-hours preset** (Monday to Friday
  09:00–17:00 by default, chosen days and times, an optional time zone;
  no holidays yet). Costs come from the log's columns, the model, or both
  added. Library: `pm4py_ucm.algo.cost_model` (`CostModel`,
  `apply_cost_model`, `suggest_rates`, `check_cost_model`, `rate_table`)
  and `pm4py_ucm.util.timing.WorkingHours` / `worked_seconds`. Web app: a
  **Cost model…** window (rail, the columns window, the Organisation
  view's *Rates & calendar* tab) with editable rate tables, *Suggest*
  (rates read back from the log's cost columns), a check against them,
  and the rate table saved to and loaded from **CSV**. Projects carry it
  as `cost_model`, the exported script as `COST_MODEL`; a 🧭 card offers
  it when the log has performers and durations but no cost.

### Documentation

- **Costs and business calendars tutorial** (`demo/costs_tutorial.ipynb`):
  the log's cost columns, a cost model read back from the log and saved
  as CSV, a business calendar with public holidays and the working clock,
  calendars per role and resource, and what branches and scenarios cost.
  The main tutorial gains repeated events and pseudonymising a log; the
  families tutorial, which attribute is worth a split (`suggest_splits`).
  Every public function of `pm4py_ucm` is now shown in a notebook (the
  case filters, wide tables, pruning, model validation, the performer
  profile, fitted decomposition, BPMN as a string or per family member,
  the attribute ranker, scenario checks and variant sub-logs), except the
  three `view_*` functions, which open a desktop viewer. Every notebook
  re-run on this version.
- **Notebooks kept in step**: `tests/test_notebook_coverage.py` fails when
  a public name of `pm4py_ucm` appears in no demo notebook and is not
  excused, when a notebook is missing from the READMEs or committed
  without its outputs; `tools/run_notebooks.py` executes them all, and the
  release skill runs it before every release and pre-release.

### Fixed

- `CostModel.rows_from_csv` reads a `pathlib.Path`, as `to_csv` writes
  one.
- `tools/release_check.py` sorts pre-release tags in version order (`a` <
  `b` < `rc` < the release); it reported `v0.10.0a4` as the latest tag
  after `v0.10.0rc2` existed.

## [0.10.0rc2] — 2026-12-06 (release candidate)

The second release candidate of **0.10.0**, web app **V7**. Since
0.10.0rc1: what a shared deployment does with an uploaded log (results
expire, and the app says where the log goes), and accessibility (an audit
against WCAG 2.1 AA, colour palettes for the dashboards and the model's
heat-map, text contrast, names). In the light theme the app's primary
colour is now the garnet. Not published on PyPI (`pip install pm4py-ucm`
still installs 0.9.7); a GitHub pre-release marks the tag.

### Added

- **Accessibility audit and statement** (`docs/accessibility.md`): the V7
  app scanned with axe-core and walked with the keyboard against WCAG 2.1
  AA, the findings split between the app and Streamlit, a comparison with
  commercial process mining tools, the first fixes, and a draft statement.
- **A line at the foot of the rail**: research software, provided as is,
  without warranty, with links to the licence, the privacy page and the
  accessibility page.
- **Colour palettes for dashboards**: *Default*, *Colour-deficiency safe*
  (blue, amber and vermilion in place of green and red, a blue ramp for
  the charts) and *High contrast* (black and white, strong borders),
  chosen in the dashboard header, in both themes, saved with the
  dashboards and so with the project, and carried into the exported
  pages. In Python: `dashboard_html(..., palette="cvd")`.
- **Colour palettes for the model's heat-map**, in *Performance
  overlay…*: *Standard* (red, blue, brown), *Colour-deficiency safe* (one
  yellow-to-navy ramp for every kind of metric) and *Greyscale*. Applies
  to the Model view, its SVG and PNG, the Family grid and Compare, is
  saved with the project and used by the exported script. In Python:
  `model_to_svg(..., heat_palette="cvd")`, `classic.HEAT_PALETTES`. The
  BPMN file and the hand-over network keep the standard colours.
- **The model picture has a name**: the viewer's frame, picture and
  scrollable area are labelled with what the picture shows; the area
  takes the keyboard focus (arrow keys scroll, + and − zoom, 0 fits),
  and a stub link shows its explanation when it takes the focus.

### Changed

- **Text contrast** (WCAG 1.4.3): the small grey text of the app and of
  the dashboards (3.7 : 1 and 2.8 : 1 on white) is now at least 4.5 : 1,
  as are the *at risk* label and the model viewer's zoom buttons. In the
  light theme the primary colour is the garnet `#8f001a` in place of
  Streamlit's red, on which white text read 3.3 : 1.
- **Dashboard details**: the widget tools are at least 24 px targets,
  and the dashboard, notation and palette selects have names.
- **A shared deployment no longer keeps an uploaded log without end.**
  Every cached result of the web app held the log and what was computed
  from it in the server's memory until the app restarted. On Streamlit
  Community Cloud they now expire after 2 hours; a local run keeps them,
  as before. `PM4PY_UCM_CACHE_TTL_MINUTES` sets the expiry on any
  deployment (`0` = never).
- **The Open… window says where the log goes.** Under each place a log is
  dropped: on the public app, that it is sent to a server in the United
  States, held in memory, and how long results stay, with the advice to
  run locally or pseudonymise first for personal data; locally, that it
  stays on the machine. `docs/privacy.md` has a new section, *Where an
  uploaded log goes*.

## [0.10.0rc1] — 2026-12-05 (release candidate)

The release candidate of **0.10.0**, web app **V7**. Since 0.10.0a4: the
exported script as a monitor of dashboard targets, split models screened
and timed per value, and the last fixes before V7 replaces V6. Not
published on PyPI (`pip install pm4py-ucm` still installs 0.9.7); a
GitHub pre-release marks the tag.

### Added

- **Target checks for scheduled monitoring** (#165). A script exported
  from a project with dashboards takes `--check-targets`: it checks every
  switched-on target against the log, prints one row per target and exits
  **0** when all are met, **1** when one is missed, **2** when it could
  not check (including when no target is switched on). `--fail-on warn`
  also fails on a target at risk, `--json PATH` writes the result for
  other tools, and `--since DATE` keeps the cases that start on or after
  a date. The model is not mined; `dashboards.html` is still written. In
  Python: `check_targets(dashboards, table)`, `targets_exit_code` and
  `targets_report` in `pm4py_ucm.algo.dashboards`. `docs/code_export.md`
  §11, with cron and GitHub Actions examples.

### Fixed

- Web app V7: the open view in the view bar was **red** again, not green,
  on a deployment running a recent Streamlit. The green was attached to
  the markup Streamlit 1.57 gives a segmented control; by 1.68 an option
  is a different element and the rule matched nothing. Both markups are
  styled now.
- A V6 project opened in V7 was refused with a message pointing to
  `pm4py-ucm.streamlit.app` for the 0.9 app, the address that serves V7
  once 0.10.0 is out. The message now says to open the project's log and
  set it up again.

### Changed

- **A split model is screened and timed per value** (#167). With *Split
  by attribute* set, the check before mining looks at each value's cases
  on their own, as they are mined: a log of many unrelated processes no
  longer stops at the gate for its 400 activities when no value has more
  than 30, and when a value is large on its own the gate names it. The
  replay prompt measures the replay a split runs (each case on its
  value's model); before, a split skipped the prompt and always replayed,
  whatever it cost. Declining the replay now also holds for a split. In
  Python: `complexity.screen_split(df, attribute)` and
  `complexity.estimate_replay_split(df, attribute, ...)`.
- CI starts the V7 app: a `v7-app` job installs `web/requirements.txt`
  (the newest Streamlit 1.x, as a rebuilt deployment gets) and runs
  `tests/test_v7_smoke.py` through Streamlit's test harness: the start
  page, the version in the rail, a bundled sample mined into the Model
  view, and each other view opened once. Until now no CI job executed
  the app.
- `publish.yml` runs the test suite on the release commit, and the upload
  waits for it as well as for the build.

## [0.10.0a4] — 2026-12-04 (pre-release)

The fourth pre-release of web app **V7**, fixes only: the bugs found by
the QA pass (audit, mutation testing) and by an external review of
0.10.0a3, and a deployment that kept running the previous library after
an update. Not published on PyPI (`pip install pm4py-ucm` still installs
0.9.7); a GitHub pre-release marks the tag.

### Fixed

- Web app V7 deployment: after an update the app kept running the
  **previous library**. The launcher refreshed the app's own modules
  (`ucm_app`) when their files changed, but `pm4py_ucm` and `sessions`
  stayed as first imported until the server was rebooted. The rail then
  read "Running pm4py-ucm 0.10.0a2" under the 0.10.0a3 app, truthfully:
  none of the library's 0.10.0a3 changes were running. The launcher now
  watches all three packages and drops them together, and a server
  started by the earlier launcher refreshes once on its first run.
- CSV import: the case column is read as text. Left to pandas, the ids
  `001` and `1` were both read as the integer 1, so two cases were mined
  as **one**, with a trace neither had. The web app's mining, family and
  mapping-check paths, the wide-table reader and the exported Python
  script (`read_log`) all read it this way now. Excel and Parquet files
  carry their own types and are read as before.
- `wide_to_long`: a table with a column named `case:concept:name`,
  `concept:name` or `time:timestamp` (or `start_timestamp` /
  `org:resource` when a milestone names a start / a resource) **replaced**
  the chosen case id, activity or timestamp with that column's values.
  The conversion now refuses the table with a `ValueError` naming the
  column.
- `wide_to_long`: a milestone column mixing UTC offsets (`+01:00` and
  `+02:00`), or mixing stamps with and without an offset, raised pandas'
  "Mixed timezones detected". Every stamp with an offset or zone is now
  converted to UTC and one without is kept as written. **Changed:** a
  typed timezone-aware column (Excel, Parquet, a DataFrame) used to keep
  its local wall time while the same value as text was converted to UTC;
  both are converted now.
- Wide logs in the web app: the converted log was written with whole
  seconds, so two milestones less than a second apart became a tie and
  lost their elapsed time before mining. Fractions of a second are kept
  when the log has any.
- `compute_performance_stats`: on a log whose index labels repeat (two
  logs put together with `pd.concat`), each performer's `cases` and `cost`
  included every other event with the same label (two events costing 5
  and 10 gave 30 to each performer). The index no longer matters.
- `build_fact_table`: an event with no case id raised numpy's "'list'
  argument must have no negative elements". Such events are dropped and
  counted in `FactTable.dropped_events`, like events without a timestamp.
  The web app was not affected: its import leaves them out.
- Model overlays on interval logs: an event whose start is after its own
  completion no longer gives a **negative service time**, and an edge
  whose successor has no valid start no longer reads its waiting time as
  0 (`total_time` 0 with every other statistic missing). Such an event
  now gives no service or waiting sample, as in the dashboards and
  `util.timing`; it still counts in every frequency. A segment spanning
  several directly-follows pairs weights its mean by the pairs' waiting
  samples (`PerformanceStats.pair_time_samples`). `docs/metrics.md` §2,
  §3, §7.
- Scenario simulation: a dynamic stub that enters several plug-ins (every
  one whose precondition holds) now continues the parent path **once**,
  when all of them have returned, as Z.151 and the BPMN export's inclusive
  join specify. Before, each returning plug-in resumed the path on its
  own, so everything after the stub ran once per plug-in, with no problem
  reported. Generated families were not affected (their preconditions are
  exclusive). `docs/scenario_simulation.md`, The simulator.
- Hover text: a performer with exactly 0.5% of an activity's events read
  **0%** (Python rounds half to even); any non-zero share now reads at
  least `<1%`. Found by mutation testing, with new tests for the overlay's
  edge and node labels, the `x% of N` share and the performer lines
  (`tests/test_overlay_labels.py`).
- Overlay durations change unit on the value as printed: 59.6 s read
  "60s", 3599 s "60.0m", 86399 s "24.0h" and 499.99 days "500.0d"; they
  now read "1.0m", "1.0h", "1.0d" and "1.4y".
- A component's hover lines (share of cases, events and cost) read a
  small non-zero share as "0%" / "0.0%"; it now reads "<1%" / "<0.1%", as
  the performer lines do.
- AND-fork branches: when a sibling branch spans several directly-follows
  pairs (and so has no case count, `metrics.md` §3.2), the fork's inflow
  case count was summed over the other branches only and understated
  (5 for a branch all 10 cases ran). It is now left out.
- Tests from mutation testing (mutmut) on `algo/cost.py`,
  `algo/traversal.py`, `algo/handover.py` and `algo/performance.py`: every
  surviving mutant that an input can tell apart from the original is now
  killed (`tests/test_cost_details.py`, `test_traversal_details.py`,
  `test_handover_tables.py`, `test_handover_replay_details.py`,
  `test_overlay_text_details.py`, `test_performance_details.py`).
- Documentation gaps found by an external black-box review (Codex) of
  0.10.0a3: `PruneResult.affected_cases` is an `(at_least, at_most)` pair,
  not a count; exported `<ucm:metric>` values are the overlay's rounded
  display text (`bpmn_export.md` §7); jUCMNav's hit-count ceiling must
  exceed the peak (`required_max_hit_count` returns peak + 1); how the loop
  cap applies per variant; `_op="OR"` metadata for inclusive gateways;
  variant numbering ties and the `ValueError` for an unknown name; the
  `validate=` bypass per exporter (`write_ucm` takes it in `parameters`);
  tied timestamps on interval logs; family spelling ties, explicit
  bin-edge closedness and exact-label lookup; the KPI `state` strings and
  unrounded scoring; a README section for `wide_to_long` and wide
  layouts; the V7 pre-release in `web/README.md`; the Save window's
  pseudonymise box (`sessions.md`).

## [0.10.0a3] — 2026-12-04 (pre-release)

The third pre-release of web app **V7**: wide logs, the fixes from the
audit before 0.10.0, a Python export written from the parameter registry,
and a "Did you know?" line on the start page. Not published on PyPI
(`pip install pm4py-ucm` still installs 0.9.7); a GitHub pre-release marks
the tag.

### Added

- Start page: a **"Did you know?"** line under the introduction names one
  feature at random (drawn once per session). The tips are read from the
  Next-steps guide's own catalogue (every card and every view line, plus a
  short list in `web/ucm_app/tips.py` for features the guide does not name),
  so a new feature registered in the guide becomes a tip with no extra list
  to keep.
- Wide logs (#183): `wide_to_long(df, case_col, milestones, dayfirst=False,
  return_report=False)` turns a table with one row per case and a timestamp
  column per milestone into an event log. Each milestone is an activity
  (named from its header, `approved_at` -> `approved`, or as given), with an
  optional resource column and start column (an interval event); an empty
  cell is no event; every other column is a case attribute; ties keep the
  milestone order and are counted; cells that are not dates are reported.
  `wide_layout(...)` / `wide_layout_from_dict(...)` save and read the layout
  as JSON. Vectorised (one frame per milestone column). Idea credited to the
  logprep4pm authors.
- Web app V7: wide tables have their own entry in the Open window,
  **Convert a wide table (one row per case)…**, so opening an ordinary log
  is unchanged. Its step takes the table, the case column, the milestones in
  order, a table of activity names, resource and start columns, and shows a
  check (cases, events, skipped milestones, ties, unreadable cells) and the
  first cases as events. The table is **converted when it is opened**: the
  app then holds the event log, named `<log>_events.csv`, as if it had been
  uploaded, so every view, project and export works unchanged. **Save this
  layout** downloads `<log>.wide.json`; **Load a saved layout** applies it
  to the next file like it, and a bundled sample with a layout beside it
  goes to this step and offers its layout in one click. **Download the
  converted log** keeps the event log a settings-only project or an exported
  script refers to. A table that looks wide (several date columns, nothing
  named like an activity) dropped through the normal route gets a one-line
  hint in the column step, with a button to convert it instead.
- Sample `ClaimsWide` (400 claims, a column per milestone, with its
  `ClaimsWide.wide.json`), generated by `tools/make_wide_sample.py`.

### Fixed

- Web app V7: the launcher (`web/streamlit_app_v7.py`) no longer breaks a
  session when another one starts at the same time (`KeyError:
  'ucm_app'`). Its refresh of the helper modules after a source change now
  ignores modules a run is still importing and waits until no other run is
  using them; its state is shared by every session.
- Web app V7, from the audit before 0.10.0:
  - A log with a resource column but no role (the *Customer refunds*
    sample) now opens with `org:resource` as its performer. It opened with
    `org:role`, which it lacks, so the map had no components and the
    Organisation view was empty. A project's own choice is kept.
  - The log card ticks the performer only when the log carries it; a
    missing one shows with a ✗ and a hint.
  - Dashboards: the *ƒ reference* button no longer wraps onto three lines
    at 1024 px.
  - The *Split by attribute…* window reads Cancel, then Apply, like every
    other window.
- Python export: on a split model the script now says the hand-over
  network is not available there, instead of "not mined in the session".

### Changed

- Python / notebook export (#204): the script's CONFIG block is written from
  the parameter registry. Each `Param` carries an `export` (`Export`:
  section, literal, comment; or `NotExported` with the reason), so adding a
  setting no longer needs a hand-written CONFIG line in
  `web/sessions/codegen.py`, only the pipeline line that uses it. Generated
  scripts and notebooks are unchanged byte for byte. The drift guard derives
  from the registry: every parameter decides its export, and every exported
  constant must be used by the pipeline. The hand-over and cost parameters
  moved up the registry, next to the performer, which also changes the key
  order inside a saved project's `config` (not its meaning).
- Web app V7: the start page's journey is a strip of the six stage names
  (each one's description on hover) that wraps on a narrow window, instead
  of six columns of text.

## [0.10.0a2] — 2026-12-03 (pre-release)

The second pre-release of web app **V7**: privacy before sharing, and a
guide on every page. Not published on PyPI (`pip install pm4py-ucm` still
installs 0.9.7); a GitHub pre-release marks the tag.

### Added

- `pseudonymise(log, cases=True, resources=True, roles=False,
  attributes={...}, time_shift=False, case_jitter=0, seed=None)` (#186,
  `util.privacy`): numbered pseudonyms (`Case 1…` by case start,
  `Resource 1…` busiest first, `Role 1…`, `<attribute> 1…`), attributes
  kept, dropped, pseudonymised or binned, dates moved by whole weeks
  (durations and weekdays unchanged), optionally each case by its own
  random ±N weeks on top (cases then numbered by their shifted start);
  returns the log and the mapping. Deterministic, never hash-based.
  `translate_formula` / `shift_time_text` restate ƒ conditions and dates.
  See `docs/privacy.md`. Idea credited to the logprep4pm authors.

### Changed

- Web app V7 (#186): a **Privacy** tab, first in *Filter the log…*:
  pseudonymise case IDs, resources, roles and chosen attributes, shift
  dates by whole weeks and, optionally, each case by its own random ±N
  weeks (with a note on what that blurs), applied first on the whole log,
  with the mapping as a download (never saved anywhere). Filters naming
  pseudonymised values (ƒ, time window) are restated. *Save… › Bundle*
  gets a working *Pseudonymise first* box, and a bundle saved with the
  step on ships the pseudonymised log, never the original or the mapping.
  A *pseudonymised* chip on the log card. A test searches every export
  for an original case ID or resource name.
- Web app V7 (#194): **🧭 Next steps.**
  - An amber *Next steps* button forms the view bar's **Guide** group on
    every view (full width under the view dropdowns on a narrow window).
    Its window shows the journey (Open › Prepare › Mine › Explain ›
    Compare › Share; click a stage for all of its steps — suggested now,
    done, or when they become useful), up to four suggested cards going to
    different places, each with its evidence and a button that opens the
    right view, window or filter tab, the open view's other features, and
    links to learn more.
  - A collapsed **🧭 Next steps here** panel under every view's title and
    in every window lists that place's cards, its own features first (the
    Dashboards view starts with ✦ Suggest and + Add widget).
  - 45 plain rules in one table (`web/ucm_app/guide.py`), their evidence
    quoting this log: the slowest activity, rework, the costly step, the
    main paths, the strongest hand-off, the attribute value that slows
    cases most, cycle-time outliers, the log's span. The notation card
    offers the one not shown. Order, wording, thresholds and granularity
    change by editing the table; `tools/guide_journey_ucm.py` draws the
    journey as a Use Case Map from it and prints the rule table of
    `docs/next_steps.md` (held by a test).
- Web app V7 (#194): a **start page** before a log is open: three samples
  in one click, a gallery of what the tool does (real screenshots), and
  the journey.
- Web app V7: the **Custom decomposition** preview draws a narrow tree
  (one map per level) centred on a full-width canvas at the box size of a
  wide tree, and long labels in capitals fit their boxes; the ✎ next to
  *Decomposition* is always enabled and opens the Custom window from the
  current choice (Cancel keeps that choice).

## [0.10.0a1] — 2026-12-02 (pre-release)

The first pre-release of the 0.10 line: web app **V7**, from the `next`
branch, deployed as its own Streamlit app for testing. Not published on
PyPI (`pip install pm4py-ucm` still installs 0.9.7); a GitHub pre-release
marks the tag. The app labels itself a pre-release — "(pre-release)" in
the browser tab, an amber badge in the rail, and a strip at the top of
every page linking to the stable app — exactly while the package version
is an alpha, beta, release candidate or development version.

### Added

- `decomposition.plan_outline(tree, decomposition)`: the maps a
  decomposition would make (name, depth, parent, activities on the map,
  plug-ins), without building the UCM — a cheap preview.
- `performer_profile(net, log)`: one row per performer of a hand-over
  network — people behind it, events, cases, activities, cost, median
  service time, and whom it hands work to most.
- `handover_graph(node_urls=True)` also marks nodes and edges with SVG
  classes (`pm-perf pm-<id>`, `pm-from-<id> pm-to-<id>`), so a viewer can
  highlight one performer's hand-offs.
- `FamilyStats.pair_verdict(a, b)`: whether two family members are alike
  (same activities, OR-fork shares and median durations close) or what
  differs, in one line.
- `pm4py_ucm.util.timing.filter_time_window(log, time_from, time_to, mode)`
  with five modes (`TIME_MODES`): pm4py's `traces_contained`,
  `traces_intersecting` and `events` (trim), and new `case_started` /
  `case_completed` (select on a case's start or end); `case_bounds(log)`
  gives each case's start and end as `case_durations` defines them.
- ƒ functions **`starts_with("A", "B", …)`** and **`ends_with("Y", "Z", …)`**:
  1 when the case starts (at its earliest start) or ends (at its latest
  completion) with any of the activities, ties included — in the log
  filter, the dashboards' custom metrics (Python and the browser engine,
  held together by the parity test) and the exported script.
  `pm4py_ucm.util.timing.endpoint_activities(log, last=)` counts the cases
  starting / ending with each activity by the same rule.
- Case-level cleaning filters (#185) in `pm4py_ucm` (`util.case_filters`):
  `filter_endpoints(log, start_activities, end_activities)` (complete
  cases), `filter_trace_length(log, lo, hi)`, `filter_cases_with(log,
  activities, how="any"|"all")` and `filter_cases_without(log,
  activities)` — whole cases, on the case as recorded, ties included.
  Ideas credited to the logprep4pm authors.
- `collapse_repeats(log, activities=None, within=None, keep="first"|"last"|
  "merge", agg=None)` (#184, `util.repeats`): runs of the same activity in
  a case collapse to their first or last event, or merge into one (first
  event's performer and attributes, first start to last completion, the
  columns in `agg` aggregated — e.g. costs summed). `within` keeps
  repeats more than *n* seconds apart; on an interval log overlapping
  events are concurrency, not a repeat. Vectorised (no loop over cases).
  `repeat_summary(log, …)` says what it would remove, per activity.
  Ideas credited to the logprep4pm authors.
- `formula.REFERENCE`: the ƒ language at a glance (every function, the
  operators, examples), shown in the app and held complete by a test.
- `predicate_problems(ast, activities=, attributes=)` (dashboards formula):
  why an ƒ predicate cannot select what it says on a given log — an
  unknown activity or attribute, a value the attribute never takes, a
  number compared with a categorical attribute. The log filter refuses
  such a predicate instead of keeping no case.

### Changed

- Web app V7 (#193): **Custom** in the Decomposition box opens a
  *Custom decomposition* window (plain-language sliders, *Start from*
  buttons, a preview of the map tree and a summary line); ✎ reopens it.
  The *Advanced decomposition* expander and its four operator checkboxes
  are gone (always on); projects that turn one off still load and are
  honoured, with a note.
- Web app V7 (#198): a new **Organisation** view (Process group) holds the
  hand-over network, moved from the Model view (click a performer to
  highlight its in- and out-flow; *Show hand-offs from* with "k of n
  edges"), a **Performers** table, and a **Rates & calendar** tab reserved
  for #175. Opening the view mines the network. The Model view keeps
  performers as components, the cost overlays and *Costs by performer*.
- Web app V7 (#199): **Family and Compare are one view.** The attribute
  choice (with *💡 Suggest attributes*) sits above three tabs — Cells,
  Compare, Report — rendered lazily; A/B pickers coloured green/orange
  with case counts and a one-line verdict; the report and the model files
  in Report. `active_view: "Compare"` opens Family on its Compare tab.
- Web app V7 (#200): the **Scenarios view has three tabs** — Scenarios
  (metrics and variants), Conditions (condition mining per OR-fork),
  Simulation (coverage / compare A vs B, pickers framed green/orange) —
  rendered lazily, and **one Export menu** for the `.jucm`, the variant
  CSVs and the Simulation's filtered log. The technical description moves
  to a *Technical details* expander.
- Web app V7: the **open view is shown in green** in the view bar (light
  and dark themes), so it no longer competes with the red of the primary
  buttons.
- Web app V7 (#190): the sidebar's *Log filters* section is replaced by a
  **Filter the log…** window: a live summary of what the draft keeps
  (cases with a bar, events, activities, variants), tabs in the order the
  filters apply (Activities · Cases (ƒ) · Time window · Cycle time ·
  Variants) with per-tab badges, *Reset all*, and **Apply & re-mine** —
  nothing is mined before. Activities scale to hundreds (cumulative curve,
  search with *Exclude / Keep only matches*, a table that never lists them
  all at once); the time window has From / To over a histogram of case
  starts and five modes with pictures (three new: *first event in*,
  *last event in*, *trim to* the window). The one-click reductions appear
  as removable rows in their tabs. The Cases (ƒ) tab lists the case
  attributes with their values or range, offers examples built from the
  log, and refuses an expression that would keep no case (unknown
  attribute or value) with an error to fix. Saved projects keep their
  filters and time mode; the Python export mirrors the new modes.
- Web app V7 (#185): a **Cleaning** tab, first in *Filter the log…*:
  complete cases (start / end activities with case counts), trace length,
  and cases with / without activities, each saying how many cases it keeps;
  carried by projects and the Python export.
- Web app V7 (#184): **Repeated events** at the top of the Cleaning tab:
  collapse runs of one activity (first, last or merged, the cost columns
  summed), optionally only within *n* seconds and only for chosen
  activities, with the events and cases it removes and a per-activity
  table. Applied right after the rename, before every other filter;
  carried by projects and the Python export.
- Web app V7: **opening a log shows progress.** The Open window closes at
  once ("Opening …"), a *Reading …* box names the parsing and profiling
  steps and the counts found, then mining shows its own progress. Before,
  the closed window stayed on screen, greyed, over the whole first run.
- Web app V7: an **ƒ reference** (functions, operators, examples, a link to
  the full description) in the filter window's Cases tab and in the
  Dashboards view.
- **The filters apply in the order of the window's tabs**, in the app and
  in exported scripts: rename → Cleaning (repeated events first) → Cases (ƒ) → Activities → Time window →
  Cycle time → Variants (one-click reduction, then ranks); a test holds
  the tabs, the app and the export to it. Three things moved:
  - the **time window** now applies before cycle time and variants (it
    used to come last, so a variant rank range was chosen on the windowed
    log but applied to the unwindowed one);
  - the **ƒ filter** now applies before the activity filters, so it reads
    each case as recorded (excluding an activity no longer changes what
    `contains` / `count` / `duration()` see);
  - the **one-click variant reduction** applies with the variant ranks,
    where the window shows it, instead of first (its selection is still
    made on the log as it stood when it was clicked).

  A saved project combining these filters can keep a different set of
  cases than before.

## [0.9.7] — 2026-11-29

Ships at patch level at the maintainer's request although it adds
features. One thing changes for an existing user of the web app: the
sidebar's **Split by attribute** selectbox is now a **button that opens
a window** (the split advisor's suggestions and the choice); the project
parameter `split_attribute`, saved projects and the exported script are
unchanged. Nothing in the library changes behaviour.

### Added

- **Split advisor** (issue #167): `suggest_splits(log)` /
  `suggest_split(log)` say whether a log mixes several processes and
  along which case attribute they come apart — the share of activities
  exclusive to one value, the vocabulary a value uses, the control-flow
  divergence, and a verdict (*split* / *split or family* / *weak*) with
  a rationale, and a *similar to* mark on an attribute that partitions
  the cases like a better-ranked one; deterministic, no mining. In the
  app, the sidebar's **Split
  by attribute** selectbox becomes a **button that opens a window**: the
  advisor's verdict, every candidate's evidence, and the choice — the
  advisor runs only when the window is opened, never on upload, and the
  button reads *Split by: attribute (n values)* while a split is set.
  The project parameter `split_attribute` is unchanged. Definitions in
  `docs/model_families.md` ("When to split").
- **A new bundled log, CitizenJourneys**: 2000 citizens using 55 Greek
  government services (synthetic, from the MITOS register), one case per
  service instance, 437 activities — the log a split by `service` is
  made for, and the split advisor's reference.
- The sidebar's buttons (Rename activities…, Advanced decomposition,
  Split by attribute…) are left-aligned like its section headers.

- **Hover text on the model.** Every annotated element shows the
  overlay's numbers on hover, in a compact multi-line box in one order —
  name, counts, time, cost, who: an activity's executions, repeats
  (rework) and cases, its service time (sojourn time without start
  timestamps) and, with cost columns, its cost labelled with the currency
  — each as mean, median, P90 and total — and its **performers** (the
  modal one's share, and the others); an arc's traversals and branch
  share (or directly-follows count) and its waiting time, saying when it
  combines several activity pairs or has nothing before it; a **fork**'s
  branch split; a **component**'s events, cases, the activities it owns
  and also performs elsewhere, and its cost share; a **stub**'s plug-in
  (activities, cases entering, time and cost inside, per case) or, when
  dynamic, how the cases split between its plug-ins. The app's viewer
  draws the box itself, name in bold and categories in bold italic. The
  performer lines come from the sidebar's resource attribute, passed to
  `annotate_performance` as `resource_attribute` (the exported script
  passes it too). A scenario highlight's line comes first. The graph's
  own name (`PM4PyDiscovery`), which browsers showed wherever an element
  had no text of its own, is no longer written into the SVG.
  Definitions in `docs/metrics.md` §10.x.

### Fixed

- **The partition advisor failed on pandas 2.3** (Python 3.10
  environments) on any log whose traces differ in length: it mapped the
  variant tuples through a dict, which that pandas turns into a
  MultiIndex. The Family view's suggestions and the new split advisor
  both go through it; it now maps with a callable.
- The `.jucm` writer and reader carry metadata on component references,
  which the component hover text needs after the app's round trip.

## [0.9.6] — 2026-11-29

Ships at patch level at the maintainer's request although it adds a
feature set. Two things change for an existing user: the **hand-over
network's edges are coloured by default** (a blue ramp on the hand-off
count, where they were grey), with the former *Heat-map on delay* switch
now one of three options under *Colour hand-offs by*; and the project
parameter `handover_heatmap` is **replaced by `handover_colour`**
(`"count"` / `"delay"` / `"cost"`) — a project saved with the boolean
is still read, `true` restoring as `"delay"`. `handover_svg(heatmap=True)`
keeps working as `colour_by="delay"`.

### Added

- **Cost analysis, stage 0: the costs a log already carries** (issue
  #175). The sidebar's new **Costs** section names the log's cost
  columns (numeric columns named like a cost are proposed; their sum is
  the event's cost) and a currency label. From that one number: the
  overlay's `cost_*` activity metrics (the eight aggregates of the time
  metrics: mean, median, min, max, std, p90, p95, total) (`annotate_performance(...,
  parameters={"cost_columns": …})`), the dashboards' `caseCost` /
  `actCost` metrics and a proposed **Costs** dashboard
  (`build_fact_table(cost_columns=…, currency=…)`), a cost per cell in
  the family statistics (`compute_family_stats(parameters={"cost_columns":
  …})`), the cost of the work received in the hand-over network
  (`discover_handover(cost_columns=…)`; shown in the Model view's
  hand-over table next to the delays, in all and per hand-off, and in
  the network's hover text, `handover_svg(currency=…)`), the cost metrics of each
  activity per cell for the **Compare** view's activity comparison and
  the family report (with cost per case in the ranking table and the
  A/B cards; `parameters={"currency": …}` labels them), and a *Costs
  by performer* table in the Model view. `pm4py_ucm.algo.cost` holds the column
  detection and the per-event sum; definitions in `docs/metrics.md`
  §11. No rates and no calendar yet (stages 1 and 2).
- **The hand-over network's edges are coloured by a three-way choice**
  (`handover_graph(colour_by=…)`): the number of hand-offs (blue, the
  width's own number), the median delay (red) or the cost of the work
  received per hand-off (brown) — the model heat-map's three ramps, so a
  colour means the same in both views. The *Heat-map on delay* switch
  becomes **Colour hand-offs by**; `heatmap=True` still means `"delay"`,
  and a project saved with the boolean `handover_heatmap` restores as
  `handover_colour: "delay"` (the new registry parameter).
- **Two drift guards for project settings** (`tests/test_session_param_drift.py`):
  every settings widget in the app must be mapped to a registry parameter
  (`registry.WIDGET_PARAMS`) or listed as deliberately not persisted
  (`registry.NOT_PERSISTED`), and every parameter must leave a trace when a
  project is restored. The hand-over section's settings, missing from
  projects and exports in 0.9.5, would have failed both.

### Fixed

- **The hand-over section travels with the project and the export.** A
  project now records whether the hand-over network was mined and its
  picture's edge colouring and "hide hand-offs below" threshold
  (`handover_mined`, `handover_colour`, `handover_min_count`); resuming
  it mines the network again and restores the picture. The exported
  script and notebook gain a `run_handover` step that writes
  `handover.svg` (with those settings) and `handover.csv`; before, only a
  dashboard that pinned the network made the export mine it. A pinned
  network on a dashboard is the whole network, as the export's was.
- **A settings file saved right after changing a sticky main-area widget
  recorded the previous value** (the hand-over heat-map, the Family
  view's options): the sidebar's gather read the widget's mirror, which
  the view refreshes later in the same run. It now reads the live widget
  value when the widget is rendered and the mirror otherwise.
- **The page no longer sticks under the diagram in Chrome.** Desktop
  Chrome latches a wheel gesture to the scroller it starts on and drops
  what that scroller cannot take, so with the pointer over a diagram
  only slightly taller than its window the page would not scroll on
  (the download row, the hand-over section and the export stayed out of
  reach until the pointer left the diagram). The viewer now hands the
  remainder of the gesture to the page itself.

## [0.9.5] — 2026-11-28

Two features from the November 2026 tool comparison. Nothing that existed
changes behaviour; the release ships at patch level at the maintainer's
request.

### Added

- **Hand-over of work between performers** (issue #161).
  `discover_handover(log, resource_attribute, tree=…)` returns a
  `HandoverNetwork`: for each ordered pair of performers the number of
  hand-offs, the number of cases, and the mean, median, P90, min and max
  delay, plus per-performer totals. Hand-offs are counted **along the
  replayed model** (on every model edge a case walks, so they conserve
  with the traversal counts; non-fitting cases along their aligned path)
  and a performer handing work to itself is **folded into its node**
  (`kept`), the maintainer's two decisions; `mode="trace"` gives the
  consecutive-events count that agrees with PM4Py's network.
  `view_handover` / `save_vis_handover` draw the network (nodes coloured
  like the UCM's components, edge width by count, optional heat-map on
  delay, hover text in SVG). The web app's Model view gets a **Hand-over
  of work** section, mined on request, with the network, a table, SVG /
  CSV downloads and **Pin to dashboard**: a pinned `handover` widget shows
  the live network in the Dashboards view and the session report (the
  exported script mines it for the page when a dashboard pins it).
  Definitions in `docs/metrics.md` §10.
- **Hand-over metrics and a Hand-over of work dashboard.**
  `build_fact_table(handover=net)` adds the network's per-case figures
  as five columns, read by six new catalog metrics (`handovers`,
  `handoverKept`, `handoverPerformers`, `handoverSingle`,
  `handoverMaxDelay`, `handoverTotalDelay`; unavailable, with the reason,
  until the network is mined), and the case attribute **`slowest
  hand-over`** (the performer pair of the case's longest hand-over
  delay), a segment axis and filter like any other. `suggest_dashboards`
  proposes a sixth dashboard, *Hand-over of work*, when the table carries
  them: after the headline numbers, which hand-over holds most cases
  longest, what each costs, since when and for whom. Design in
  `docs/handover_dashboard.md`.
- **A pin chooses its dashboard.** *Pin to dashboard* (model and network)
  has a *Pin to* selector: an existing dashboard, or a new one the pin
  creates and opens (`pending_pin.dashboard`).
- `choice_signature.replay(..., coarsen_loops=KEEP_REDO)` keeps the
  `redo` fragments in a fine loop signature.
- **Event logs as Excel workbooks and Parquet files** (issue #162). The
  web app's uploader accepts `.xlsx` / `.xlsm` / `.xls` and `.parquet`,
  each zipped or not, and a zip around one `.csv`; they go through the
  CSV column-mapping panel (auto-pick, day-first switch, start timestamp,
  mapping check). A workbook with several sheets gets a **Worksheet**
  picker, recorded in the project as the optional eighth element of
  `csv_columns`. Excel dates are read as dates, Excel serial day numbers
  are converted. The exported script reads the same file the same way.
  The readers are optional extras: `pm4py-ucm[excel]` (openpyxl) and
  `pm4py-ucm[parquet]` (pyarrow); the app says which one is missing.

## [0.9.4] — 2026-11-17

**Upgrade notes.** This is a patch release that adds a feature and changes
numbers you may see:

- **Traversal counts change on a model that fits its log poorly.** The
  cases that do not fit are now aligned on the process tree itself, which
  reaches far more of them inside the same time budget: more cases are
  counted on their nearest path, fewer are left uncounted, and the
  traversal metrics and the "counted on their closest path" figure rise
  accordingly. A model that fits its log well shows the same numbers as
  before. There is no switch back to the previous search for a PM4Py
  tree.
- **Split and family models may take longer on a large cell**, and count
  more of it: the alignment budget of each model now scales with its
  number of distinct activity sequences (10 s to 60 s) instead of a fixed
  10 s.
- **The replay prompts of the web app are reworded** ("Run the replay",
  "Skip the replay"), since the replay now serves the removal of
  infrequent paths as well as the metrics.

### Changed

- **Non-fitting cases are aligned on the process tree itself**, with
  PM4Py's tree aligner, instead of on the Petri net converted from it. On
  a tree with wide parallel blocks the net-based search spent its time
  budget on a handful of sequences; the tree search aligns each in tens
  of milliseconds. **Numbers change where a model does not fit its log
  well**: far more cases are counted on their nearest path and far fewer
  are left uncounted, so traversal counts and the "counted on their
  closest path" figure rise. Measured on an 11-model split of a
  10,004-case log: uncounted cases went from about 1,520 to about 470,
  while the whole run went from about 146 s to about 110 s. Both searches
  are optimal; they may pick different paths among equally near ones. The
  net-based search remains the fallback for a tree that is not a PM4Py
  `ProcessTree`.
- **Family and split models scale the alignment budget to each model**
  (one second per 50 distinct activity sequences, between 10 s and 60 s)
  instead of a fixed 10 s per model, in the pruning pass and in the
  replay. Small models are unaffected; large ones get the time they need.
  On the same log: about 134 s in all, about 93 cases uncounted.
  `compute_traversal_stats` itself keeps its fixed defaults; pass
  `max_repair_seconds="auto"` to get the scaled budget
  (`scaled_repair_budget`).
- A split model reports the replay of each value's cases as its own
  progress stage, instead of sitting on "Assembling the split model" for
  the whole of it.

### Added

- `compute_traversal_stats(..., repair_hints=...)` and
  `TraversalStats.repaired_paths`: the nearest paths found on a tree can
  be reused on a tree pruned from it. The family and split assemblies and
  the web app do this after a pruning, so a non-fitting sequence is
  aligned once, not twice.

- **Removing infrequent paths.** `pm4py_ucm.prune_infrequent_paths(tree,
  log, min_cases=…, min_share=…)` removes from a process tree the branches
  few cases take: a branch of a choice (a silent skip included) or the
  repeat of a loop, judged by the number of cases walking it and by its
  share at its decision point, both read from the replay-based traversal
  counts. Forks and joins left with one branch disappear, and so does an
  optional parallel branch that is almost never taken. It returns the
  pruned copy, the list of what was removed and the exact number of cases
  that walked a removed path; convert it with `convert_to_ucm` as usual.
  Those cases are kept by default (they no longer fit the model);
  `drop_cases=True` returns the log without them as `result.log`. Design
  and decisions in [`docs/infrequent_paths.md`](docs/infrequent_paths.md).
- **Pruning in families and split models.** `discover_ucm_family` and
  `discover_ucm_by_attribute` take `prune={"min_cases": …, "min_share": …,
  "drop_cases": …}` and prune every cell's tree from that cell's own
  cases. `FamilyCell.prune` / `pruned_cases` and
  `ModelFamily.pruned_cases` / `pruned_case_ids` report it.
- `TraversalStats` records, per distinct activity sequence, its number of
  cases (`sequence_cases`) and the tree nodes it walks (`sequence_nodes`).
- **Web app: *Infrequent paths* controls** in the sidebar, a section that
  opens and switches on with one checkbox, as *Log filters* does (*Minimum
  branch share (%)*, *Minimum cases per branch*, *Drop the cases on
  removed paths*). Every view uses them: the Model, Scenarios and Dashboards
  views, a split model, and the Family and Compare views, where each model
  is judged on its own cases. The Model, Family and Compare views say what
  was removed. Saved with a project (`prune_min_cases`, `prune_min_share`,
  `prune_drop_cases`) and reproduced by the exported script.

## [0.9.3] — 2026-11-16

**Upgrade notes.** This is a patch release that changes two things you may
see, and adds a public function:

- **A CSV's column mapping now decides whether it is an interval log**
  (web app). A CSV with a column literally named `start_timestamp` used to
  reach the dashboards and the family statistics as an interval log
  without being mapped. That column is now auto-detected as the *Start
  timestamp*; with the selector at *(none)* it is dropped. A project saved
  earlier on such a file loads with no start mapped: pick the column and
  apply the mapping to get the service times back.
- **`max_enum_cardinality` defaults to 60, not 40**, in
  `discover_ucm_family`, `partition_log` and `detect_case_attributes`. A
  string attribute with 41 to 60 distinct values is now offered as a
  partition attribute, where naming it used to raise. Pass
  `max_enum_cardinality=40` to keep the old limit.
- The bundled `Procure-to-Pay` sample loads as an interval log, so its
  default overlay is the service time (`median_time`), not the sojourn
  time.
- The V2, V3 and V5 web apps are no longer tested or maintained.

### Added

- **Dashboards: *Add all* in the suggestion gallery.** The gallery behind
  **✦ Suggest** gets one button that adds every suggested dashboard not
  already present, in the gallery's order, and shows the first one added.
  It never makes a duplicate: the Overview a log opens on is skipped, as is
  anything added before, so a second press adds nothing, and the button is
  disabled with a line saying so once nothing is left. Cards whose
  suggestion is present read **✓ added** and offer **Add again** (the
  numbered copy *Add* always made). A dashboard that came from a suggestion
  now carries that suggestion's key, so it is still recognised after being
  renamed or edited; **Clear** and **⬆ Load** drop the mark. Dashboard sets
  saved earlier carry no marks and are matched by name, or by the Overview's
  original widget ids. See `docs/dashboard_suggestions.md` §2.4.
- **A CSV can be loaded as an interval log** (#153). The web app's column
  mapping has an optional **Start timestamp column**, auto-detected from
  `start_timestamp`, `Start Timestamp`, `start_time` or `start`. It is
  parsed like the completion timestamp (ISO, other formats, epochs, the
  day-first switch) and gives the log a `start_timestamp`, so service and
  waiting times, in the overlays, the family statistics and the dashboards,
  are available for a CSV as they are for an XES. The mapping is saved with
  a project (an optional seventh element of `csv_columns`; older projects
  load unchanged) and reproduced by an exported script. A start column that
  does not read as dates, or a pair that looks swapped, is refused on
  **Apply**; a few starts after their completion are kept with a warning.
- The completion timestamp is also auto-detected from `Complete Timestamp`,
  `end_timestamp`, `end_time` and `end`.
- **One model split along a case attribute** (#152), for a log that mixes
  several processes (many services, products or case types in one file).
  Mined as one, such a log gives maps that follow no real boundary whatever
  the decomposition: step names shared between unrelated processes tie them
  together. `discover_ucm_by_attribute(log, attribute)` mines one model per
  value, each from its own cases, and puts them under a root map with an
  OR-fork and **one static stub per value**, guarded by
  `attribute == value`. `decomposition` applies within each value. Nothing
  is merged and no plug-in is shared, even between values that behave
  alike, so each map's overlay is computed from exactly its own cases; the
  root map shows the number of cases per value, with no replay needed.
  Also available as `assemble_ucm_family(family, mode="split")`.
- **Web app: *Split by attribute*** under Decomposition in the sidebar. It
  offers the log's categorical case attributes with up to 200 values and
  applies to the Model view and its downloads; the Scenarios view keeps
  working on the single model. Saved with a project (`split_attribute`)
  and reproduced by an exported script.

### Changed

- **Zooming a model diagram is now Ctrl + wheel** (Cmd on macOS; a trackpad
  pinch works too), or the new **− / + / Fit** buttons in the viewer's top
  right corner. Dragging still pans. The diagrams embedded in the
  Dashboards view and in exported reports are separate viewers and still
  zoom on a plain wheel.
- **The V2, V3 and V5 web apps are no longer tested or maintained.** They
  were already deprecated; the files remain, but nothing guards them and
  parts of them may stop working (V5's *Save project* does, as of this
  release's new session setting).
- **A family can be partitioned on an attribute with up to 60 values**
  (was 40): `max_enum_cardinality` now defaults to 60. The web app's
  *Max values per attribute* still tops out at 20, so on a wide attribute
  the most frequent values are kept and the rest merge into `Other`.
- **The bundled `Procure-to-Pay` sample now loads as an interval log**: its
  `Start Timestamp` column is picked up by the auto-detection.
- **A CSV's column mapping decides whether it is an interval log.** A column
  literally named `start_timestamp` used to reach the dashboards and the
  family statistics unparsed and unannounced, while the Model view treated
  the log as single-timestamp. It is now auto-detected as the start
  timestamp; with the selector at *(none)* the column is dropped. A project
  saved earlier on such a file loads with no start mapped: pick the column
  and apply to get the service times back.

### Fixed

- **The mouse wheel no longer gets stuck on a model diagram.** In the web
  app's SVG viewer (Model, Scenarios, Family and Compare views) every wheel
  notch over the diagram zoomed it and was withheld from the browser, so
  nothing scrolled. The viewer is usually as tall as the window — 620 px by
  default, up to 1600 px on the *Diagram height* slider — which left no
  wheel route to the lower part of the diagram or to the download / export
  / pin row under it; only the page's own scrollbar still worked. A plain
  wheel now scrolls the diagram and, at its end, carries on down the page.
  Touch scrolling passes through the viewer the same way (not tested on a
  touch device).
- **A map Graphviz cannot lay out with its component boxes is drawn
  without them, instead of not at all.** On a large map whose path keeps
  re-entering the same components, `dot` fails with `Error: trouble in
  init_rank` (Graphviz 8.0.3 and 15.1.0 alike). Every picture (SVG, PNG,
  stacked, family grid) now retries that map with the components as plain
  subgraphs and says so at the bottom of the picture. Found on the root
  map of a 55-process log mined at noise threshold 0.
- The Scenarios view's highlighted model blamed a missing Graphviz for any
  rendering failure. It now reports what Graphviz said.

## [0.9.2] — 2026-11-14

### Added

- **Two more bundled sample logs**, both CSV, in `web/samples/`:
  `Procure-to-Pay` (608 cases, 9,119 events, 24 activities, with start and
  complete timestamps, roles and resources) and `RefundProcess` (1,338
  cases, 9,032 events, 32 activities, with a `Channel` case attribute to
  partition on). Their columns are auto-detected, so *Load sample* mines
  them without touching the column mapping.

### Changed

- **`devlog` sample log now covers two development periods.** The bundled
  `web/samples/devlog.csv` grows from 285 cases / 8,739 events (v0.2.0 →
  v0.7.4) to 410 cases / 12,053 events (through v0.9.1), with a new
  `case:period` attribute (1 or 2) to partition or filter on, and
  `agent_model` now spanning six model versions. The first 285 cases are
  unchanged. Source: `results_period2/devlog_all.csv` in
  [pm4py-ucm-devmining](https://github.com/damyot/pm4py-ucm-devmining).

### Fixed

- **Two regression tests failed on a fresh Windows checkout.** With
  `core.autocrlf=true`, git wrote `tests/fixtures/*.jucm` with CRLF line
  endings, and `RegressionGuardTests` in `tests/test_decomposition.py`
  compares the exporter's output with a fixture byte for byte. A
  `.gitattributes` now pins those fixtures to LF. Development only: no
  packaged code changes.

## [0.9.1] — 2026-11-13

> **Upgrade notes.** This is a patch release that changes numbers you
> see, because the numbers were wrong or inconsistent.
> - **Case duration is longer on dashboards for interval logs.** On a log
>   with start timestamps, a case now starts when its earliest event
>   *starts*, not when its first event completes, so `duration` includes
>   the first activity's own duration: on the bundled claims sample the
>   mean goes from 14.92 d to 15.07 d, which is what the family report
>   always showed. Targets set on case duration are scored against the
>   longer figure. A case is also placed on the time axes, in the date
>   filter and in the arrival counts by that earlier start, so one that
>   straddles a period boundary can move to the earlier period. Logs
>   without start timestamps are unaffected, and so is every time measured
>   between two events (`timeBetween`, `edgeTime`, sojourn, waiting).
> - **The partition advisor measures case duration the same way**, so on
>   an interval log an attribute's duration effect size, and with it the
>   ranking of `rank_partition_attributes`, can shift slightly. The
>   attribute scores behind the suggested dashboards follow the dashboard
>   duration and shift likewise.
> - **The app's cycle-time filter ranks cases by the same duration.** On
>   an interval log the percentile band of the Model view's log filter
>   can therefore keep slightly different cases than before, including in
>   a saved project that stores such a band and in a script generated
>   from it.
> - **Service time on dashboards now includes each case's first event.**
>   On an interval log, `actService` (and the suggested "avg service"
>   KPI) used to leave out any event that started before its case's first
>   completion — in practice the first event of almost every case. An
>   activity that opens cases therefore reads higher than before: on the
>   bundled claims sample, service time of *Register Claim* goes from
>   0.0 d (3 cases) to 0.15 d (all 5,600).
> - **A widget with a per-case target and a segment axis now reports
>   shares in `%`**, like the unsegmented KPI always did: each bar and
>   cell was already the share of cases meeting the target, but was
>   printed with the metric's unit ("44.2 d" for 44.2%). The widget's own
>   value (and its scorecard row) is now the overall share rather than
>   the metric's aggregate.
> - `discover_scenarios` no longer warns that `discovery_parameters` is
>   ignored: it uses them. A call that passed a noise threshold there and
>   got an unfiltered tree now gets the filtered one.

### Added

- **An index for `docs/`** ([`docs/README.md`](docs/README.md)): every
  document by the question it answers, what kind it is (contract, design
  note, measurements, proposal), whether it is built, and the test that
  holds it to the code. The status lines of `sessions.md` and
  `scenario_simulation.md` no longer say "not yet implemented" for features
  that shipped in 0.7.1 and 0.8.0.
- **`CONTRIBUTING.md`**: set-up, what to run before a pull request, and the
  rules the suite enforces, each with the test that enforces it.
- **README: a Dashboards section** for the Python API (`build_fact_table`,
  `suggest_dashboards`, `compute_widget`, `write_dashboard`), and coverage of
  the replay-based traversal counts, `rank_partition_attributes`,
  `view_ucm_family` and `suggest_loop_iterations`.

- **`discover_ucm_family(..., max_enum_cardinality=…,
  numeric_coercion_threshold=…)`**: the two attribute-typing settings of
  `partition_log`, whose documentation already told users to pass the
  latter (above `1.0` keeps a column of numeric strings categorical).
- **`compute_family_stats(family, coarsen_loops=False)`** counts
  behavioural variants without collapsing loop iterations to `{0, 1, ≥2}`.
- **`ModelFamily.case_id_col`** records the case-id column the family was
  mined with; `compute_family_stats` defaults to it.
- **`pm4py_ucm.util.timing.case_durations(log_df, …)`**: per-case duration
  in seconds, the definition every part of the package now shares.
  `rank_partition_attributes` takes a `start_timestamp_col`.
- **The app says when a project was saved by a newer version** (in the
  load notes), since settings it does not know were not applied.
  `ProjectDoc.from_newer_app` carries the fact.

### Fixed

Code defects reported by the documentation audit, each now held by a test.

- **Case duration had two definitions on interval logs.** The family
  statistics measured earliest start to latest completion; the
  dashboards, the partition advisor and the app's cycle-time log filter
  (with the script generated from it) measured first to last completion.
  All now use the first, defined once in `pm4py_ucm.util.timing` and held
  together by tests. See the upgrade notes.
- **Dashboards: `actService` dropped the first event of almost every
  case.** A start timestamp earlier than the case start was treated as
  invalid, but the case start was the first *completion*, so a first
  event with any duration started before it. With the case start now the
  earliest start, no valid start precedes it. See the upgrade note.
- **Dashboards: a per-case target on a segmented widget printed shares
  with the metric's unit**, in both engines. The widget's `unit` is now
  `%` for every shape, including the Activity axis. Also, a target that
  is switched off but remembers its per-case mode no longer turns a KPI's
  unit into `%`.
- **Dashboards: a histogram or box plot under a per-case target labelled
  its axis in `%`.** The headline of such a widget is a share, but its
  bins and quartiles are the metric's values ("3.0%–8.0%" for 3 to 8
  days). Both engines now report the distribution's own unit
  (`valueUnit`) and the charts use it.
- **`discover_scenarios` ignored `parameters["discovery_parameters"]`**
  (and warned that it did), so a noise threshold needed a pre-mined
  `process_tree`. It is forwarded to the inductive miner, as in
  `discover_ucm_inductive`.
- **Combined family assembly with a performance overlay raised `KeyError`
  for a log whose case-id column is not `case:concept:name`**, even
  though the family had been mined with `case_id_col=…`.
- **Saved projects: a file from a newer schema had a stray
  `_newer_schema` key written into it** on the next save. Nothing read
  it. It is no longer written, and is dropped from files that carry it.
- **Codespaces: the dev container installed Streamlit and nothing else.**
  It looked for a root `requirements.txt`; the file is
  `web/requirements.txt`.
- **App: the Decomposition help said the Scenarios view "always runs
  flat".** It builds its model with the sidebar's decomposition, and has
  since decomposed models became fully supported by the synthesizer.

### Changed

- **Documentation audit.** Every prose file was checked against the code.
  No behaviour changed; these statements did:
  - The inductive miner's `noise_threshold` defaults to PM4Py's `0.0`, not
    `0.2` (that is the web app's starting value), and **performer mining is
    on by default**. The README's scenario, coverage and log-cleaning
    examples now mine at `0.2` explicitly, which is what their numbers were
    computed on.
  - PM4Py is distributed under **AGPL-3.0**; the README no longer says its
    licence matches this package's GPL-3.0-or-later.
  - The test command is `pytest`, on Python 3.10–3.14.
  - `docs/sessions.md` and `docs/code_export.md` describe what was built
    (a declarative `Param`, the bundle keeping the original log bytes, the
    six-step checklist for adding a setting) rather than the original
    design; `docs/scenario_simulation.md` is rewritten as built;
    `docs/bpmn_export.md`'s options, namespace and family export are
    corrected.
  - `docs/metrics.md`: every overlay metric is written to the `.jucm`;
    multi-pair segments, AND-fork branches and the replay parameters are
    specified. `docs/dashboards.md` gains the widget-spec and filter
    tables, result types, target fields and a Python API section, and no
    longer says formulas cannot compare a categorical attribute.
  - `docs/model_families.md`: the library does not annotate per-cell models
    by itself, the report embeds SVG and has six views, and
    `rank_partition_attributes` is documented.
  - `web/README.md` is reorganised in the order a user meets the app, with
    the controls' real labels and defaults; `demo/README.md` describes all
    five notebooks and gives the sample logs' exact sizes
    (`ClaimsPaymentLog`: 78,126 events, not "~90 K").
  - Docstrings rendered in the API reference that named files, views or
    functions which no longer exist.

## [0.9.0] — 2026-11-13

> **Upgrade notes.**
> - **Python 3.10 or later is required.** Python 3.9 is no longer
>   supported; on 3.9, pip keeps installing 0.8.5. Python 3.13 and 3.14 are
>   now supported.
> - **Dashboard bar charts are drawn differently.** Bars are proportional
>   from zero to a labelled value axis. They used to start from an 8% floor,
>   so the same data now draws shorter small bars; the numbers are
>   unchanged.
> - **A log's first dashboard opens on a proposed Overview** rather than
>   the fixed six-widget starter. Dashboards already saved in the browser
>   or in a project are untouched.
>
> Everything else is additive: no existing API changed its behaviour.

### Added

- **Dashboard suggestions.** `suggest_dashboards(table)` (in
  `pm4py_ucm.algo.dashboards`) proposes whole dashboards from the log
  itself: an **Overview**, and — when the log supports them —
  **Bottlenecks** (the activities holding the most elapsed time, the
  slowest transitions, waiting vs service on an interval log), **Rework and
  flow** (repeated activities, outcomes, branch probabilities at decision
  points) and **Segments** (the case attributes the partition advisor
  scores highest, resources, variants). Every widget carries a `why`: the
  sentence, with the number from this log, that justifies it. Deterministic,
  no LLM. Design and rules in `docs/dashboard_suggestions.md`, which also
  specifies the two proposed follow-ups (definitions written by an external
  LLM from an exported brief; dashboards from a GRL goal model).
- **Web app: ✦ Suggest.** The Dashboards view opens a log's first dashboard
  on the proposed Overview instead of a fixed six-widget starter, and a
  green **✦ Suggest** button (also shown on an empty dashboard) lists the
  proposals with their reasons; **Add** creates a new named dashboard, or
  fills the current one when it is empty. Existing dashboards are never
  replaced. Suggested KPIs come with a target prefilled at today's value
  and switched **off**.
- `dashboard_html(..., suggestions=…)` carries the proposals to the page;
  read-only exports and the session report drop them.
- **Dashboards: an Activity axis.** A widget on a per-activity metric
  (sojourn, service, waiting, frequency, presence, repeats) can now take
  **Activity (every one)** as a row or column axis: one bar per activity,
  or — with a second axis — an activity × month / attribute heatmap.
  Clicking a bar or row filters to the cases containing that activity.
  Implemented in both engines and pinned by the parity suite. The
  suggestions use it so each dashboard shows the whole picture after its
  headline KPIs: the process footprint, sojourn by activity, and
  activity × period / attribute heatmaps.
- **Dashboards: a per-activity rework metric.** `actRework` (*Activity
  rework rate*) is the share of the cases performing an activity that
  perform it more than once; cases that skip the activity are not in the
  denominator. With the Activity axis it gives *rework by activity* and an
  activity × month heatmap, both now part of the suggested *Rework and
  flow* dashboard.
- **Dashboards: behavioural variants.** `build_fact_table(...,
  behaviour=clustering)` adds each case's concurrency-aware variant as the
  case attribute `behavioural variant`, so dashboards can segment and
  filter by behaviour instead of by raw activity sequence (ClaimsPaymentLog:
  164 sequences, 18 behavioural variants). Ids match the scenario reports;
  tooltips show each variant's partial-order expression. The app supplies
  it from the replay the Model view already ran, **✦ Suggest** proposes a
  *Behavioural variants* dashboard when it is present, and an exported
  script rebuilds it when a dashboard uses it.

- **Dashboards: value axes.** Bar charts, line charts and histograms now
  show a value axis with round ticks and gridlines, so a chart can be read
  without hovering each point. Durations are labelled in the unit that
  keeps the ticks round (`0 m … 60 m` rather than fractions of a day). A
  line chart's first and last labels moved inside the plot, where they line
  up with it.

### Changed

- **Python 3.9 is no longer supported; 3.13 and 3.14 are.**
  `requires-python` is now `>=3.10`. Python 3.9 reached end of life in
  October 2025 and GitHub's current runner image no longer provides it, so
  it could not be tested. The suite runs on 3.10–3.14. **Upgrade note:** on Python 3.9, pip keeps installing the last
  release that supported it (0.8.5). Because this drops a supported
  version, the next release should be a minor bump, not a patch.

### Security

- **The Bandit scan is part of the release gate.** `tools/release_check.py`
  runs `bandit -r pm4py_ucm web` and fails on any medium- or high-severity
  finding; the scan had not run since 2026-07-14. The one finding it would
  have reported, the `eval` in the scenario-traversal guard evaluator, is
  now documented in place: the expression is compiled through a closed
  grammar first. That grammar also gained one fix — tokens are joined with
  spaces, so `* *` can no longer fuse into Python's `**` (a guard like
  `9 ** 9 ** 9` in an untrusted `.jucm` was a memory bomb), nor `< <` into a
  shift; such guards now raise `ExpressionError`.

### Fixed

- **Bar charts of sub-day durations were flat.** Bar heights were scaled to
  the largest value *or 1*, whichever was greater, so a chart whose values
  were all below one day (or below 1 of anything) drew every bar near its
  minimum height. Bars are now proportional from zero to the axis top.
- **Editing a dashboard widget reset its activities.** Reopening any widget
  whose metric takes parameters (time between two activities, sojourn,
  branch probability, …) showed the log's default activities instead of the
  widget's own, and saving wrote those defaults back. The composer read the
  saved parameters after its formula validator had already overwritten
  them.
- **Editing a line, pie or gauge widget turned it into the first shape
  offered** (a line became bars). Only histogram and box plot were restored
  on edit; every saved shape is now, subject to the same guards as before.
- **The PyPI project page showed no screenshots.** `README.md` doubles as the
  long description, and PyPI has no repository behind it, so its relative
  image paths and links were broken there. Images now point at
  `raw.githubusercontent.com` and links at `github.com/.../blob/main`; a
  release guard refuses a relative target in the root README and still
  checks that every absolute repository URL names a real file.

## [0.8.5] — 2026-11-10

### Added

- **BPMN 2.0 export.** `pm4py_ucm.write_bpmn(ucm, path)` and
  `convert_to_bpmn_xml(ucm)` write a UCM as standard BPMN 2.0 XML with
  diagram interchange, openable in bpmn.io, Camunda Modeler and
  `pm4py.read_bpmn`. The whole model is one pool whose **lanes are the
  components** (nested through `childLaneSet`, tiling the pool from the
  swim-lane layout); responsibilities become tasks, OR/AND forks and joins
  exclusive/parallel gateways, routing points waypoints; a **static stub is
  a call activity** to its plug-in's process (one process and one diagram
  per map) and a **dynamic stub a collapsed sub-process** choosing
  inclusively among its plug-ins, with the binding preconditions as
  guards. Node centres transfer 1:1 from the UCM coordinates. Performance
  metadata travels as `<ucm:metric>` extension elements on tasks and
  flows, and the selected edge overlay text becomes the flow's label
  (`annotate="edges"`, default; `"all"` adds text annotations under
  tasks). `heatmap_node=` / `heatmap_edge=` colour tasks and flows by a
  metric with the PNG heat-map's ramps, written as OMG *BPMN in Color*
  attributes and their bpmn.io `bioc` twins; `sizes="canonical"` draws
  standard 100 × 80 / 50 × 50 / 36 × 36 shapes and scales the layout
  uniformly so nothing overlaps. `write_bpmn_family(family, path,
  assembled=…)` writes one `.bpmn` per cell plus the assembled family, on
  one family-wide heat-map scale with `family_scale=True`.
  `stubs="inline"` nests every plug-in under its stub as a collapsed
  sub-process with its own diagram (no call activities, so pm4py's reader
  reads the file); `data="objects"` writes scenario variables as data
  objects and scenario definitions as documentation; `routing="orthogonal"`
  draws elbowed flows. The mapping and its decisions are in
  `docs/bpmn_export.md`.
- **BPMN downloads in the web app.** The Model view has a *Prepare BPMN…* /
  *Download BPMN* pair beside the `.jucm` download, carrying the active
  heat-map as colours; the Family view's Downloads row has *BPMN 2.0
  (.zip)* with one file per cell plus `family_umbrella.bpmn`. Components
  become lanes, so these exports are laid out in horizontal swim-lanes and
  may differ from the on-screen graphviz picture. The app exports with
  `stubs="inline"`, so composite activities are collapsed sub-processes
  that bpmn.io drills into (a call activity's process is unreachable
  there).
  Tests validate every export against the OMG BPMN 2.0 schema (vendored
  under `tests/data/bpmn-xsd`; `lxml` is now a dev dependency).

## [0.8.4] — 2026-09-17

### Fixed

- **Five more upload edge cases, found by auditing the loaders after the two
  crashes below.** A `;`- or tab-delimited CSV (European Excel) read as one
  column; a cp1252 or UTF-16 CSV raised `UnicodeDecodeError`; a `.csv.gz`
  was routed to the XES parser by its name; a Finder-made zip's
  `__MACOSX/._log.xes` twin was picked instead of the log; and `03/06/2024`
  was read month-first with no warning. Every CSV read now sniffs the
  encoding (BOM, UTF-8, UTF-16, Windows-1252) and the delimiter; a `.gz` is
  inflated and judged by its content; Mac resource-fork entries are skipped;
  and the mapping panel has a **Day-first dates** switch, with a warning when
  the timestamp column parses both ways (ISO dates never trigger it, and are
  never re-read day-first). The switch travels as an optional sixth element
  of the saved column mapping, so older projects load unchanged, and the
  exported script honours it.
- **The first parse of an upload is now guarded.** Anything the readers
  cannot digest used to surface from the cost screen as a raw traceback
  (redacted on Streamlit Cloud). It is now a *Could not read …* message with
  the reason and a hint for the file kind, and the run stops there.
- **Uploading a `.xes.gz` failed with a bare `NoTopLevelLog`.** The app
  writes an upload to a temp file called `log.xes` and pm4py picks its reader
  by that extension, so the gzip bytes went straight to the XML parser. The
  same happened to a `.xes.gz` entry inside a zip. All XES read paths now go
  through one helper that detects zip and gzip wrappers by their magic bytes
  and unwraps both.
- **A CSV whose timestamp pm4py could not parse crashed the app at its first
  mine** — on Streamlit Cloud as a redacted "the dataframe should (at least)
  contain a column of type date", with no hint that the column mapping was
  the cause. Seen on the bundled `devlog.csv` (ISO-8601 stamps with `T` and
  `Z`) after a session on another CSV. `pm4py.format_dataframe` converts text
  columns inside a silent `try/except: pass` and never converts numeric
  ones, so an unparsed timestamp reached the miner as strings. The CSV
  import now parses the mapped timestamp itself (ISO-8601, then pandas'
  per-element parser, then integer epochs by magnitude), drops rows that do
  not read, and when nothing in the column reads as a date names the column
  in a `ValueError`. That check also runs on the first rows the moment a
  mapping is applied: a mapping that cannot be mined is un-applied and the
  reason shown in the **Log source & columns** panel, instead of the
  pre-mining screens hitting it unguarded.

### Changed

- **The README's Module layout was three subsystems out of date.** Nothing it
  listed had been removed, but eighteen modules were missing — the whole
  `algo/dashboards/` layer, the 0.8.0 simulator and coverage
  (`scenario_traversal.py`, `scenario_coverage.py`), structural validation
  (`validate.py`), the SVG renderer, the graphviz layouter, the shared replay
  table and the partition advisor. Rewritten against the real tree; leaf
  directories are still summarised in one line, as before.
- Both READMEs now describe the **Simulation** section — `web/README.md` never
  mentioned it at all — and carry a **scenario-execution screenshot** beside it.
- **All six view screenshots are current.** The previous five were captured at
  v0.5.2: the tabbed layout, no left rail, no cost screen, no Simulation. They
  now show V6 as it ships, and there is a shot of the Simulation section for
  the first time. The link guard skips HTML comments, so a placeholder can name
  an image it is waiting for without being read as a broken link.


## [0.8.3] — 2026-08-27

### Added

- **A systematic release mechanism, split by what can be checked.** An audit of
  what drifted in this repo versus what did not gave an unambiguous answer:
  everything with an executable guard held — the version sites, the session
  registry's gather and restore, the filter keys — while everything that was
  prose drifted, including the root README calling V5 the deployed app for
  weeks after V6 shipped. So the mechanical claims became checks, and only what
  genuinely needs judgement became a procedure.

  - `tests/test_release_consistency.py` — a superseded app described as
    deployed, a retired deployment still linked, a broken local link, an app
    the shim does not run, documentation naming a session parameter that no
    longer exists. Each rule was verified against a real past mistake, and
    each was confirmed to fail when that mistake is reintroduced.
  - `tools/release_check.py` — one command reporting readiness: version sites,
    changelog state, tree and branch, whether the tag is free *by version
    order*, and whether `publish.yml` is present at HEAD.
  - `.claude/skills/release/SKILL.md` — the cut itself, stopping at the `pypi`
    gate. `.gitignore` now admits `.claude/skills/` so the procedure travels
    with the repo.

  Three plausible rules were **discarded** during the audit because the project
  does not promise them: exhaustive registry documentation (§5 of
  `docs/sessions.md` is an example list, and says so), current version pins in
  the notebooks (theirs are historical "As of …" notes), and regenerated
  screenshots (captured by hand, deliberately). A guard encoding a rule nobody
  made is worse than none.

  The V6-specific deprecation check moved here and now derives the current app
  from the shim, so it follows the next major app version instead of quietly
  guarding a file nobody runs.

- **`tools/cache_audit.py`** — a static audit of the web app for the ways
  `@st.cache_data` goes wrong, run as part of the suite. It checks the two
  faults this project has actually shipped: a cached function drawing into a
  block created outside it (loud, but only on the *second* call), and a call
  site letting a cache-key parameter fall back to its default (silent). Both
  were invisible to the rest of the suite, and both took a user report to find.
  The third fault it documents — values keyed on object identity or lazily
  allocated state, which differ across the cache's pickle boundary — cannot be
  found statically, so it is written down for the reviewer instead.

### Fixed

- **Every rendered diagram leaked Python memory addresses.** graphviz writes
  its own object name into each `<title>` — `n140234…` for a node,
  `cluster_c140236…` for a component cluster — and each embeds `id()` of a
  Python object. Browsers show a `<title>` on hover, and the SVG is embedded
  verbatim in exported dashboards and session reports, so the address travelled
  with the file.

  0.8.0 rewrote the titles it had hover text for, which covered the
  coverage-painted path and was where the claim "stopped every diagram exposing
  memory addresses on hover" came from. It did not: a plain Model-view render
  kept **109** of them on `ClaimsPaymentLog`, and `cluster_*` titles survived on
  both paths (**21** even with coverage). Titles holding one of graphviz's
  internal names are now dropped outright — there is nothing in them for a
  reader — while titles carrying real hover text are untouched.

- **The dashboard's cache key did not include the log filter.** Its own
  docstring argued the key was sound because `storage_key` identifies the log,
  but that is the file's hash, while the fact table it caches is built from the
  *filtered* log. No collision could be constructed — `model_svg`, also in the
  key, happens to vary with the data through the mined structure and the
  performer colours — but a key should not rest on another argument's
  incidental correlation. `filter_spec` is now part of it.


## [0.8.2] — 2026-08-27

### Fixed

- **Viewing a model family twice raised `CacheReplayClosureError`.** The family
  grid's per-cell progress, added in 0.8.0, created an `st.progress` bar as a
  child of the caller's `st.status` block and drove it from inside
  `_render_family_grid_svg`, which is `@st.cache_data`. Streamlit records every
  element a cached function touches so it can replay them on a cache hit — and
  a child element created on an *external* block replays into a block that no
  longer exists. The first render worked; every later one with the same family
  and notation failed, so simply leaving the Family view and coming back broke
  it.

  The rule was already written down in `_ProgressUI`'s docstring, which exists
  precisely because the long-running miners hit this: mutating the status's own
  label replays safely, creating a child element on it does not. The grid
  progress now follows that rule, and reports `N of M cells (P%)` in the label
  instead of a bar. A test enforces it — a callback passed into a cached
  function may only call `.update(...)`.


## [0.8.1] — 2026-08-26

> **Upgrading from 0.8.0 — one behaviour change.** Conversion, discovery,
> synthesis and family mining/assembly now **raise `ValueError`** on a
> structurally invalid model instead of returning it. Nothing known produces
> one — the suite, every bundled sample across three noise thresholds and both
> decomposition modes, and 1,200 random process-tree conversions all pass — so
> in practice this turns a silent fault into a loud one rather than breaking
> working code. If it ever fires it is a bug in this library, not in your log;
> `validate=False` on any of those entry points restores the old behaviour.
> Kept in a patch release deliberately: the change is a guard, not a new
> contract.

### Added

- **Export the event log filtered to chosen variants.**
  `pm4py_ucm.filter_log_by_variants(log, clustering, names)` returns the log
  reduced to the cases belonging to the named behavioural variants, with the
  original columns and row order, so it re-mines exactly like the log it came
  from. Variant ids (`"v1"`) and synthesized scenario names
  (`"v1_QuickAssessment"`) are interchangeable, because they are two spellings
  of the same cluster; `resolve_variant_names` exposes that lookup alone.

  This is a way to **clean a noisy log without a threshold**: a case that did
  not replay on the tree is noise and belongs to no variant, so selecting every
  variant already removes it. On `ClaimsPaymentLog` at noise 0.2, keeping all
  18 variants drops exactly the 610 non-replaying cases of 5,600.

  An unrecognised name raises rather than being skipped — silently dropping one
  would silently shrink the exported log — and so does an empty selection.

  **Exported scripts and notebooks write it too**, as `simulation_log.csv` and
  `simulation_log.xes`, from the same selection that drives the highlight —
  `run_scenarios` now returns the clustering alongside the model so
  `run_simulation` has the case-to-variant mapping. Verified by running a
  generated script end to end: the same two variants give 2,271 cases /
  32,908 events there and in the app.

  In the app it is the **Export the log for the selected variants** panel in
  the Scenarios view's Simulation section: the picker that chooses what to
  highlight also chooses what to keep, with XES and CSV downloads and a
  cases/events count against the full log. It works in both highlight modes,
  and is built only when asked, since serializing XES is not free.

### Fixed

- **Loading a project warned about widgets "created with a default value but
  also had its value set via the Session State API".** Reported for
  `cfg_decomp_preset`; an audit found **nine** widgets in that state, of which
  only the first to render was visible. A restored project writes those keys
  directly, so any widget also passing its own `index=` / `value=` triggers
  Streamlit's check.

  The warning was only a warning — session_state wins, so settings did
  restore — but it fired on every load and marked a real ambiguity about which
  value was in force. The affected widgets (decomposition preset and its
  boundary-rule toggles, notation, resource attribute, heat-map scale,
  condition strategy) now take their defaults *through* session_state and pass
  none themselves; the defaults are unchanged.

  `_seed_choice` also **clamps**: a stored value no longer among a widget's
  options falls back to the default instead of making Streamlit raise. That
  was a latent crash — a project saved with `data-driven` loaded on a machine
  without scikit-learn, where that option is not offered, would have taken the
  app down rather than degrading.

  A test now enforces the rule statically: no widget whose key the restore
  path writes may pass its own default.

- **Scenario coverage and A/B comparison could measure against the wrong
  numbering of the same model.** Reported from the app: an A/B comparison
  appeared to work, then coverage of a single scenario failed with
  `628 visited element(s) are not in this model`.

  Element ids are allocated **lazily** — an element carries `None` until
  something reads `.id`, then takes the next value from its container's
  counter — so the `(type, id)` key that traversal and coverage share depended
  on *which pass touched the model first, and in what order*. Traversal
  allocates in traversal order, `model_elements` in map order. Across
  Streamlit's cache, which pickles on the way in and out, those are two
  separate copies, and the keys then agree on almost nothing.

  `UCM.assign_path_ids()` pins the allocation order, and both entry points
  call it before reading any id, so any copy of a model numbers its elements
  identically. Nothing is renumbered: an id already set — from an imported
  `.jucm`, or an earlier allocation — is left alone, and maps are left out
  deliberately so a later export writes what it wrote before.

- **`compare()` did not detect the mismatch that `coverage()` refused**, which
  is why the A/B view looked like it worked. Every stray key still counted
  towards A-only / B-only / both, while `neither` swelled with elements both
  scenarios had in fact walked — on the claims log, 183 of 216 elements were
  reported as walked by neither when the true figure was 77 — and the diagram
  came out largely uncoloured, because the render bindings could not resolve
  the keys. A plausible wrong answer is worse than a refusal; both entry
  points now perform the same check, and its message names the likely cause.

### Changed

- **Structural validation is now wired into generation, not just export.**
  `convert_to_ucm`, `discover_ucm_inductive` and `synthesize_scenarios` (and
  therefore `discover_scenarios`) check the model they produced and raise
  `ValueError` if it breaks jUCMNav's arity rules. Each takes
  `validate=True` by default; pass `False` to opt out.

  Export already refused a malformed model, but that is the **last** moment
  the fault can be caught and a caller who never exports walks straight past
  it — a malformed UCM renders and even traverses without complaint. Checking
  where the model is built turns the class of fault that produced the 0.8.0
  loop-guard bug from *detectable* into *unobservable downstream*.

  The two gates fail for different reasons and say so. A generation failure is
  a bug in this library — the model was built here, from a process tree, so no
  input can be at fault — and the message says so and asks for a report. An
  export failure need not be: jUCMNav accepts files this check rejects, so a
  model imported from elsewhere may be malformed through nobody's fault, and
  round-tripping it stays possible.

  **Synthesis carries its own gate** rather than relying on
  `discover_scenarios`. It is the step that *mutates* an already-sound model,
  and callers reach it directly — the web app builds the UCM and calls
  `synthesize_scenarios` itself, so gating only the convenience wrapper would
  have left the library's main consumer unguarded.

  This is a **behaviour change**: code that previously received a malformed
  model now gets an exception. Nothing known produces one — the full suite
  passes with the gates live, as do every bundled sample across three noise
  thresholds and both decomposition modes, and 1,200 random process-tree
  conversions.

- **Model families are gated too**, closing the last generation path.
  `discover_ucm_family` checks each cell as it is mined (naming the cell if
  one fails), and `assemble_ucm_family` checks the finished container in both
  modes. Both take `validate=True` by default.

  Families mattered most: `family_umbrella.jucm` is where the 0.8.0 loop-guard
  defect spread across fourteen maps at once, and the umbrella's own machinery
  — variation points, pass-through `skip` plug-ins, path-scenario synthesis —
  splices structure of its own.

  **Assembly is checked once, on the completed model**, not per map or per
  step. Mid-assembly a stub is legitimately arity-invalid until its plug-in
  bindings are wired, so only the finished container is a fair subject; a
  test pins the single call.

  **Nothing is checked on the render path.** Cells are validated once, at mine
  time; the grid renderer re-reads models that were already checked, so
  drawing the family grid — the expensive step, seconds to tens of seconds,
  and the one repeated on every redraw — pays nothing. A test asserts this by
  making the validator raise if the renderer calls it.

  Measured on `ClaimsPaymentLog` partitioned by `Country`: validating every
  cell takes 0.8–1.6 ms against 806–863 ms of mining (0.1–0.2%), and the
  umbrella 0.8–1.0 ms against 1.35–1.45 s of assembly (0.06%). End to end the
  difference is below this benchmark's noise floor — several runs come out
  *faster* with the gates on.

  Verified structurally sound before gating, not after: every assembly mode
  (`combined`, `umbrella`, `skeleton=False`, `path_scenarios=False`,
  `dedup=False`) on both flat and decomposed families reports zero problems
  today, so the gate refuses nothing that used to work.

## [0.8.0] — 2026-08-25

### Added


- **The `.jucm` exporters refuse a structurally malformed model.** Both
  entry points gate on `validate_ucm()` — `serialize_to_string()` as well as
  `apply()`, since the family writer serialises to a string rather than a
  path. Export is the right place for the check: a malformed model
  serialises, renders and traverses without complaint, so the fault
  otherwise surfaces only when a human opens the file in jUCMNav and sees a
  responsibility with two incoming path segments. Nothing is written when
  the check fails, so there is no half-valid file to open.

  Pass `parameters={"validate": False}` (or `validate=False` to
  `serialize_to_string`) to write anyway. That is not decoration: jUCMNav
  accepts files this check rejects, so a model imported from elsewhere may
  be malformed through no fault of this library, and round-tripping it must
  stay possible.
- `pm4py_ucm.validate_ucm()` / `check_ucm()` — structural well-formedness
  of a UCM, checking the in/out path-segment arity of every node kind
  against jUCMNav's metamodel. Nothing enforced this before, which is how
  the bug above survived: a malformed model serialises, renders and even
  traverses, so the error only surfaced when a human opened the `.jucm` and
  noticed the picture was wrong. Deliberately structural only — whether a
  model deadlocks or selects exactly one branch is
  `scenario_traversal`'s job, and that can only be trusted on a model that
  is sound to begin with.

- The jUCMNav scenario simulator (`pm4py_ucm.algo.scenario_traversal`) is
  now public API, exported from `pm4py_ucm`. It has existed since 0.7.x but
  was reachable only by importing the module directly.
- A **Simulation** section at the bottom of the web app's Scenarios view.
  It runs every synthesised scenario the way jUCMNav does and reports what
  jUCMNav's Problems view would; **Coverage** mode highlights what a
  selected set of scenarios walked, with the percentage of the whole model
  and a per-element-kind breakdown; **Compare A vs B** highlights one
  scenario dark green, the other dark orange and what both walked purple,
  with the three-way counts and an agreement figure. Every element is hoverable. The
  performance heat-map is suspended while a highlight is on, with a notice
  saying so — it defaults on whenever overlay metrics are picked, so it
  would otherwise appear to vanish unexplained.
- The Simulation highlight is **saved with a project and reproduced by an
  exported script.** Four new session parameters — `simulation_mode`,
  `simulation_scenarios`, `simulation_a`, `simulation_b` — resume the
  Scenarios view into the mode and selection it was saved in, from any view
  (the widgets live in the main area, so they save and restore through the
  durable sticky mirror). The mode is stored as an identifier, not the
  radio's words, so the wording can change without invalidating saved files;
  the scenarios are stored by name, so a re-mine that drops one degrades to
  the defaults rather than highlighting a different scenario.
- Exported Python scripts and notebooks now carry **`run_simulation()`**,
  chained onto the scenario synthesis. It replays the scenarios on the model
  it just built and writes `simulation.svg` — the same highlight the app
  showed — plus `simulation_coverage.csv` (covered / total per element kind)
  or `simulation_compare.csv` (the A-only / B-only / both / neither
  partition), reporting on stdout any scenario the saved selection named that
  this run no longer has.
- Scenario **coverage** and **A/B comparison**
  (`pm4py_ucm.algo.scenario_coverage`, exported as `coverage`, `compare`,
  `Coverage`, `Comparison`): what fraction of the whole model a set of
  scenarios walks, which elements it never touched, a per-element-kind
  breakdown, and for two scenarios the A-only / B-only / both partition
  with a Jaccard agreement. `coverage_render()` and `comparison_render()`
  turn either into colours and hover text for the diagram; the renderer
  drops the performance heat-map while a coverage highlight is on, since
  the two compete for the same colour channel.
- Diagram elements carry meaningful **hover text**. graphviz emits a
  `<title>` holding its internal object name on every node and edge — a
  memory address, shown on hover — and honours its own `tooltip=` only on
  elements that also have a link. A coverage render now rewrites those
  titles, so every element says what it is and whether these scenarios
  walked it, and none exposes an address.
- The scenario simulator traverses **stubs**, so a decomposed model — a root
  map plus plug-ins, which is what `decomposition="auto"` produces — can be
  simulated at all. A token entering a stub is handed to the bound plug-in's
  start point, and a plug-in end point is a *return*: the path resumes on the
  stub's out-arc, so a scenario's coverage spans every map it walked. On
  `ClaimsPaymentLog` mined with decomposition, all 24 scenarios now run clean
  where before every one of them reported `unsupported_node` and stopped
  after a single responsibility. A static stub bound to several plug-ins, a
  dynamic stub with no true precondition, and the two binding ambiguities
  that only hand-authored models can produce are all reported rather than
  guessed.
- `ScenarioTraversalResult.visits` records the net hit count of every
  element a scenario entered — connections as well as nodes — keyed by
  `(type name, model id)` so the record can be compared across runs,
  serialised, and matched against a rendered diagram. `.visited` is the
  subset that actually executed (blocking decrements, so a recorded element
  can sit at zero and must not count as covered), and `.visit_labels`
  carries a label per key. This is the basis of the coverage highlighting
  and A/B comparison planned for 0.8.0 — see
  [`docs/scenario_simulation.md`](docs/scenario_simulation.md).

### Deprecated

- **Every web app older than V6 is deprecated.** V6 is the app under
  development and the one `streamlit_app.py` shims for
  https://pm4py-ucm.streamlit.app/; V5, V3 and V2 are kept runnable so older
  results stay reproducible, but they receive no new features. Each says so
  in its module docstring and renders a notice at the top when started.
  Concretely the line is drawn at persistence: they still *save* every
  session parameter — each keeps a gather covering the whole registry, so
  `collect()` accepts it and their Save button works — but only V6 *restores*
  the newer ones.

- **V2 is no longer frozen, and its deployment is retired.** V2 had been
  byte-for-byte unchangeable, and the one app rendering no deprecation
  notice, because a second deployment
  (https://pm4py-ucm-scenarios.streamlit.app/) served it to the reviewers of
  a paper under review, and a banner would have changed what they saw. That
  paper has been accepted and its final version points at the main app, so
  the freeze is lifted, that deployment has been deleted, and V2 joins V3 and
  V5 as plainly deprecated. There is one deployment now,
  https://pm4py-ucm.streamlit.app/, serving V6. The V2 badge is gone from the
  README.

### Changed


- The **hierarchical decomposition** reference caught up with the code. It
  named two entry points taking `decomposition=`; there are four
  (`discover_ucm_inductive`, `convert_to_ucm`, `discover_scenarios`,
  `discover_ucm_family`), all reading it identically. The shape fit made by
  `suggest_decomposition` is now stated in full — both clamps
  (cap into 6–40, floor into 3–12 and never above cap−1), the `level="fine"`
  variant, and the 8/4 fallback for an empty tree — rather than just the two
  formulas, and the `ValueError` on an unrecognised spec is documented
  alongside the one on unknown dict keys. The parameter table itself was
  already correct.
- The A/B comparison uses **dark green / dark orange / purple** instead of
  red / blue / purple. The pair separates by lightness as well as hue (a
  44-point luma gap), so it survives a greyscale printout and does not lean
  on the red-green axis; red also read badly next to the performance
  heat-map's own red ramp.
- Scenario coverage reports **Elements** (path nodes) and **Paths** (the
  segments between them) separately rather than as one percentage. A run
  can walk every node and still miss segments — an alternative carrying no
  responsibility is a segment and nothing else — so the split says whether
  what is left uncovered is real behaviour or just empty paths. On
  `ClaimsPaymentLog` with every scenario: elements 100%, paths 97.3%. The
  redundant "never walked" count is gone.
- **Documentation caught up with the simulator.** The root README gains a
  *Scenario simulation, coverage and A/B comparison* section (running the
  scenarios, the elements/paths split, the A/B partition, painting either onto
  the diagram) with numbers measured on `ClaimsPaymentLog`, and its
  Structural-validation cross-reference — which pointed at the cost screen —
  now resolves. `scenario_synthesis_tutorial.ipynb` gains a matching §10 that
  runs, measures and renders; `sessions_tutorial.ipynb` shows the
  identifiers-not-labels rule in a runnable gather; the main tutorial notes the
  new write-time validation and links the other four. Every README and
  notebook that still called V5 the deployed app now says V6.
- The Family view's grid render reports progress per cell
  (`Rendering family grid (BPMN) — 4 of 8 cells: Direct`) instead of a mute
  spinner. Each cell is its own graphviz run, so on a family with many
  members there was no way to tell whether anything was happening.

### Fixed


- **The session drift guards were checking the wrong app.** The tests that
  enforce "every registry parameter is both saved and restored" still parsed
  `streamlit_app_v5.py`, which V6 superseded as the deployed app — so the
  contract was being enforced against a file nobody runs. They now parse V6.
  V5 keeps a gather of the registry defaults for the newer ids, with its own
  test, because `collect()` refuses a gather missing a registered id and V5's
  Save button would otherwise raise.
- `_simulate_scenarios` in the web app carried `@st.cache_data` twice.

- **Scenario synthesis produced structurally invalid models.** Emitting
  loop conditions splices a `LoopEntryGuard` OR-fork whose bypass arc
  (`counter <= 0`) has to land somewhere, and only two landing sites were
  handled specially. Every other one — a responsibility, an AND-fork, an
  empty point — received the arc **directly**, giving it a second incoming
  path segment. jUCMNav's metamodel allows a responsibility exactly one,
  so those models were not UCMs: on `ClaimsPaymentLog` at noise 0.0, two
  responsibilities and an AND-fork each ended up with two. They still
  exported, rendered and traversed, which is why it went unnoticed. The
  bypass now merges through an `OrJoin` — the construct that exists for
  alternatives — unless the target already admits several inputs.

  This does not change scenario coverage: the bypass arcs are only walked
  when a loop runs zero times, and no variant mined from that log does, so
  they were unwalked before the fix and remain so after. They now hang off
  a legal join.

## [0.7.12] — 2026-08-25

**V6 is now the deployed app.** `streamlit_app.py` shims it, so
https://pm4py-ucm.streamlit.app/ serves the pre-mining cost screen that
0.7.11 added but did not deploy. The rest of the release is the sidebar
polish and two fixes that had to land first.

### Changed

- The deployment serves **V6** instead of V5: `streamlit_app.py` runs
  `streamlit_app_v6.py`. Everything V5 did is still there — V6 is a strict
  superset — plus the cost screen, its two one-click log reductions, and the
  replay gate.
- The web app's sidebar carries icons throughout — Material Symbols
  (`:material/…:`), matching the icons the cost screen already uses,
  inheriting the text colour so they work in both themes, and rendering
  identically on every platform. The five views are iconed too (`route`,
  `movie`, `groups`, `balance`, `insights`) via the radio's `format_func`,
  so the stored value stays `"Model"` / `"Scenarios"` / … and a project
  saved with an `active_view` still resumes.
- **Advanced — boundary rules & sizes** is renamed **Advanced decomposition**,
  and **Notation (Model tab)** is now just **Notation** — the app has views,
  not tabs.
- **Views** and **Notation** are now section subheaders rather than a
  hand-rolled uppercase rail caption and a widget label respectively, so
  every sidebar section is styled alike.

### Fixed

- Loading an event log no longer leaves the previously resumed project
  showing as selected. Streamlit keeps a `file_uploader`'s file attached
  until the widget is rebuilt, so after resuming a project and then loading
  a different log, the **Resume a saved project** panel went on naming the
  old project — and showing its notes — beside a log that project knows
  nothing about. The panel now clears when a different log arrives, but not
  while a project is still in flight (a bundle's own log, or the log a
  settings-only project is waiting for), and re-loading the same project
  afterwards works rather than being silently ignored.

## [0.7.11] — 2026-08-17

The theme is knowing what a log will cost before spending time on it, and
being honest about which reported numbers are measurements and which are
time limits.

### Added

- `pm4py_ucm.algo.complexity`: `profile_log()`, `screen_mining()` and
  `estimate_replay()`. Mining cost can be ranked but not timed, so the
  screen returns a reason rather than a duration; replay is close to linear
  in cases, so it is measured with a time-boxed probe and extrapolated
  (within 0.79x–1.39x on every log tested).
- `discovery_parameters` on `discover_ucm_inductive()`, forwarded to
  `pm4py.discover_process_tree_inductive`. This exposes `noise_threshold`,
  previously unreachable — every caller mined the tree itself and injected
  it — and the `activity_key` / `timestamp_key` / `case_id_key` overrides
  for logs that are not XES-named.
- `max_replay_states` on `clustering.cluster()`, and `stats` on
  `choice_signature.replay()`. A truncated search and a trace the tree
  cannot produce both return `NOFIT`; they are now distinguishable, and the
  truncated ones surface as `ClusteringResult.budget_exhausted_case_ids`.
- Web front-end **V6**: screens a log's cost before mining, offers one-click
  reductions (keep the 2000 most frequent variants / the 50 most frequent
  activities), and gates the replay-based metrics behind a measured
  estimate. **Not deployed** — `streamlit_app.py` still shims V5.
- `docs/miner_performance.md`: the measurements across twelve logs behind
  all of the above.

### Changed

- `scikit-learn` is now a runtime dependency. The data-driven encoding has
  always imported it but it was declared nowhere, so an install from an
  index produced a package whose data-driven path raised, and CI silently
  skipped the ten tests guarded by `importorskip`.

### Fixed

- V6's two one-click reductions from the cost screen now hold. Both follow
  one rule: **a one-click reduction records what it selected, and never lives
  in a widget.** They travel as `variant_cap` (the *cases* the variant
  reduction selected, on the log as it stood when clicked) and `activity_cap`
  (the activity *names*). Each shows in the sidebar's **Log filters** with its
  own *Remove* button, rides through a saved project, and is applied
  identically by an exported script.

  That rule replaces two encodings that each lost a reduction silently:

  - A **rank range is relative to a population**, and any other filter moves
    it. Applying the variant reduction first and the activity one second
    re-read "keep the top 2,000" against a log that now had fewer than 2,000
    distinct sequences, selecting all of them — the screen then passed and the
    model and replay-based metrics were computed over every case, 7,233
    instead of the 2,010 chosen.
  - **Streamlit owns widget state** and may discard it on a rerun that changes
    nothing. Answering the replay prompt — even just dropping the metrics —
    reset the activity slider to its full range, putting the whole alphabet
    back: on a 274-activity log the model reverted from 50 activities to 224
    and the cost screen reappeared.
- The jUCMNav stub-binding reference fixture is checked in. Its path pointed
  at a sandbox upload that never existed in this checkout, so three tests
  had skipped since they were written; the suite now reports no skips.

### Notes

- No miner setting is a fast path: `disable_fallthroughs=True` and PM4Py's
  DFG-based IMd return structurally identical flower models on every log
  measured, and `multi_processing=True` exhausted system memory on a
  274-activity log. V6 therefore offers log reduction and never a flag.

## [0.7.10] — 2026-08-01

Two changes to the data-driven path, one about speed and reproducibility
and one about what the miner can see at all. Together they mean a log
whose decisive attribute is a number written as text — BPI Challenge
2012's `case:AMOUNT_REQ` is the canonical case — now yields a model
instead of a warning, and mining the same log twice yields the same
model.

**If you have saved projects or exported scripts**, one migration note
applies, and only if your log has a case attribute that is numeric but
serialised as a string *and* has few enough distinct values to have been
an enumeration before. Such a column is now an `integer`, so a family
axis over it is binned into ranges rather than listing discrete values,
and the `include_values` picks stored in a saved project (or emitted as
`FAMILY_INCLUDE_VALUES` into an exported script or notebook) name labels
that no longer exist on that axis. The consequence is a partition
narrower than the one you saved, or — when none of the stored picks
match — a `ValueError` listing the values now available. Re-pick the
values in the Family view and save again. No column in any log we test
against is affected; `numeric_coercion_threshold` above `1.0` restores
the previous typing wholesale if you need the old behaviour while you
migrate.

### Fixed

- **A numeric case attribute serialised as a string is now typed as a
  number, not discarded as a high-cardinality string.** Attribute typing
  in `extract_case_features` consulted the column's *dtype*, so a log
  that wrote its amounts as text fell through to the string branch and,
  if it carried more distinct values than `max_enum_cardinality`, was
  dropped. On `BPI_Challenge_2012.xes` that column is
  `case:AMOUNT_REQ` — perfectly case-constant, 631 distinct values, and
  exactly the variable one would expect to govern a loan application.
  Dropping it left the log with no usable attribute at all, and
  data-driven OR-fork mining abandoned it with "No case-constant
  attributes met the type / cardinality filters".

  Object columns are now coerced with `pandas.to_numeric` before the
  enumeration branch is considered, and typed as numerics when at least
  `numeric_coercion_threshold` of their non-null values parse (default
  `0.99`, exposed on `extract_case_features`, `detect_case_attributes`,
  and `partition_log`). Values that do not parse become `NaN`, which the
  feature encoder already tolerates, so a mostly-numeric column with a
  few `"N/A"` markers stays usable instead of being dropped whole.

  The threshold is strict because the case it guards against is a
  *structured* non-numeric minority rather than a stray marker. A
  clinical log we type records treatment as `"1"`/`"2"`/`"3"` with
  combination therapies written `"2,3"` and `"1,2,3"` — 97.7% numeric.
  Coercing it reclassified six patients' combination therapy as missing
  data, which in a family partition files them under `Unknown` instead
  of giving them their own cell. Columns whose only non-numeric value is
  a single `"na"` or `"?"` sit at 99.6% and stay numeric, as intended.

  Columns naming an *entity* rather than a quantity are never coerced,
  however numeric they look: `org:resource`, `org:group`, `org:role`,
  and `concept:instance` (see `IDENTIFIER_COLUMNS`, matched after
  stripping any `case:` prefix, case-insensitively). Their digits are
  labels, so ordering them or splitting on `org_resource <= 250` is
  meaningless; on `RoadTraffic.xes`, coercion turned `org:resource` into
  a four-range family axis. They remain enumerations when their
  cardinality is low enough. The exclusion governs only the coercion
  path, so a natively-numeric column of the same name types as it always
  did.

  Typing therefore follows the values rather than the declared type, and
  **cardinality no longer overrides it**: a string column of three
  distinct numbers is an `integer`, exactly as an `int64` column of the
  same three values already was. A column that used to classify as a
  low-cardinality enumeration *and* is cleanly numeric now classifies as
  an integer — which changes its guards from `attr == V` equalities to
  `attr <= T` / `attr > T` comparisons, and, in `partition_log`, changes
  such an axis from discrete values to binned ranges when it holds more
  distinct values than the requested `bins`. A saved Web-tool family
  configuration that filtered on the old enumeration labels will no
  longer match: `include_values` naming values that are now range labels
  silently narrows the partition, or raises if it selects none of them.
  Pass `numeric_coercion_threshold` above `1.0` to restore dtype-only
  typing. Genuinely non-numeric strings are unaffected.

  Across the seven logs of our evaluation the net effect is now purely
  additive: `case:AMOUNT_REQ` on BPI 2012, and `Household factor score`
  and `Smoking History` on a clinical log — each previously dropped
  whole, the latter two over a single `"na"` / `"?"`. No column on any
  of the seven changes away from the type it already had.

- **Mining the same log twice now mines the same conditions.** It did
  not: two runs of identical code on `ClaimsPaymentLog` guarded a branch
  with `Broker == Citadel_Insurance` in one and
  `Broker == Greenline_Insurance_Services` in the other, at identical
  accuracy, and ordered the scenarios' `<initializations>` differently
  too. `pm4py.read_xes` does not fix the frame's column order between
  runs, and `extract_case_features` walked it — so the URN variables
  were created in that order, and so were the one-hot feature columns
  the decision tree sees, which is what settles a tie between two
  equally-informative splits. The candidate columns are now ordered by
  name, and the training rows by case ID rather than by whatever order
  the caller collected them in. The mined model is a function of the
  log's content and nothing else. Where a tie previously fell one way or
  the other by luck, it now falls consistently — so a re-mined model may
  differ from a particular past run, and will not differ again.

### Changed

- **The data-driven condition strategy walks the log once, not once per
  case.** Deciding which branch a case took at a given XOR is a question
  about its activity sequence alone, so every case carrying the same
  sequence has the same answer. Two things followed from taking that
  seriously:

  - the labelling pass behind `condition_strategy="data-driven"` replays
    each **distinct sequence** once and fans the result out over the
    cases sharing it — on `RoadTraffic`, 231 replays where there were
    150 370;
  - it reads the cases from the `ParseTable` clustering already built
    instead of re-deriving them with its own `groupby`. Turning that
    561 000-row frame into cases costs ~27 s, more than replaying its
    distinct sequences does, and it had been happening twice.

  `discover_scenarios` therefore builds one table and gives it to both
  consumers; `synthesize_scenarios` accepts it via a new `parses=`
  argument, and the V5 app hands over its session-wide one. As a
  side-effect the labelling and the clustering can no longer disagree
  about a case's sequence: both read the same normalised view, where
  re-grouping the frame took events in row order and clustering took
  them in timestamp order.

  End-to-end `discover_scenarios(..., condition_strategy="data-driven")`,
  measured against 0.7.9 with the log's column order pinned so the two
  runs are comparable:

  | log | noise | before | after |
  | --- | --- | --- | --- |
  | `ClaimsPaymentLog` | 0.0 | 6.2 s | 5.4 s |
  | `ClaimsPaymentLog` | 0.2 | 4.4 s | 2.3 s |
  | `RoadTraffic` | 0.0 | 113.4 s | 44.4 s |
  | `RoadTraffic` | 0.2 | 99.3 s | 41.7 s |

  Output is unchanged, and checked to be: on both logs at both noise
  thresholds the case-to-branch mapping handed to the decision miner is
  identical case for case (1.18 M labels on `RoadTraffic` alone), as are
  every mined tree, every arc condition, and the `.jucm` itself.

## [0.7.9] — 2026-08-01

Executable scenarios you can trust, and frequency counts that conserve —
at a cost you can see and control. Every scenario `pm4py-ucm` writes now
runs to completion in jUCMNav, and together they walk every path of the
model the variants cover. Along the way a replay bug turned up that had
been **inflating reported fitness**, so some numbers legitimately change.

### Added


- **Scenarios are now planned for path coverage.** The goal: if the
  mined variants cover the log's cases, the generated scenario
  definitions should collectively walk every path of the UCM. Two things
  stood in the way, and both are now decided up front by a planner
  rather than improvised per fork:
  - **loops are sized from the tree's structure, not just the log.** A
    body containing a 4-way choice cannot demonstrate all four branches
    in 2 iterations, whatever the conditions say. New
    `suggest_loop_iterations(tree)` computes the minimum from the shape
    alone — a choice needs the *sum* of its branches (one iteration goes
    down one branch), a sequence needs the *max* (its children share an
    iteration), a nested loop needs 1 (its own counter covers what is
    inside it), and a choice on the *redo* path needs one more than in
    the body (redo runs once fewer than the body). Each scenario's
    counter is the larger of what its variant observed — still capped by
    `max_loop_iterations` — and what coverage requires, so the cap trims
    a loop that merely ran often but never one that has to run to stay
    honest;
  - **branches get an explicit schedule.** Each choice hands every
    branch a contiguous, non-empty slice of its variant's iterations,
    sized from that branch's own subtree first and only then shared out
    by observed frequency. Proportional rounding could collapse a rare
    branch to an empty range; and a nested choice — evaluated only on
    the iterations where its parent branch is taken — now has its ranges
    carved out of *those* iterations rather than the whole run.
  Multi-way choices inside loops are handled like any other, removing
  the old `true / false / false / …` fallback that made every branch but
  the first unreachable.

  Measured over the three bundled samples and a real clinical log, at
  two noise thresholds, decomposed and flat: every scenario runs to
  completion, and the scenarios collectively reach **every activity that
  appears in a case the variants cover** — on the clinical log (was 6 of
  10), `ClaimsPaymentLog` (was 24 of 25), `IssueTrackerSyntheticLog`,
  and `devlog`, whose tree has 17 loops nested 15 deep. On `devlog` the
  four activities still unreached occur *only* in cases that do not fit
  the model, so no variant represents them — that is the honest boundary
  of the guarantee, whose premise is "if the variants cover the cases".

  The remaining unreached *arcs* are loop-**bypass** paths — the
  0-iteration case — which no case in these logs exhibits.

  `pm4py_ucm.suggest_loop_iterations(tree)` is public, so a caller can
  see how long the generated scenarios will be to step through before
  generating them. Walked through in
  `demo/scenario_synthesis_tutorial.ipynb` §5.1.

### Changed


- **The replay is optional, and says what it costs.** The traversal
  metrics are the only ones that conserve, but they are also the only
  ones that need the log replayed on the model — minutes on a log with
  thousands of distinct variants, and Streamlit cannot interrupt a mine
  once it starts. The Performance overlay therefore offers **Replay the
  log for traversal counts** (on by default), decided *before* the run.
  Switching it off falls back to the observed event and
  directly-follows counts, and the diagram caption says so plainly:
  cheap, but they do not add up where the model has parallel branches or
  silent skips.

  The counts are never estimated from a *partial* replay. A
  half-finished pass would bias them toward whichever variants happened
  to come first and would understate how much of the log the model
  explains — an error that looks like a modelling problem rather than a
  measurement one. Skipping is honest; guessing is not.

- **The log is replayed once per session, not once per view.** Variant
  clustering (Scenarios) and traversal counting (Model) need *exactly*
  the same parses, and replay is the most expensive step in the package
  — on BPI Challenge 2012 at `noise_threshold=0.0` it is **24 minutes**
  for 4 366 distinct sequences, against 39 seconds to mine the tree
  itself. They each replayed independently, so looking at both views
  paid it twice.

  New `algo.discovery.variants.parses` holds the single pass: replay
  each distinct activity sequence once, keep everything either consumer
  needs, and hand the same `ParseTable` to both. `cluster()` and
  `compute_traversal_stats()` accept it via a `parses=` argument and
  replay nothing themselves; the web app builds it once per
  log + noise + filters and shares it across the two views.

  The table also carries the **normalised log**, which turned out to
  matter as much: converting a DataFrame into per-case sequences costs
  1.6 s on the 5 600-case claims log — twenty times what replaying its
  164 distinct sequences costs — and every consumer needed it. Sharing
  both more than halves the work even on logs where replay is cheap
  (claims: 328 replays → 164, and 2.2× faster end to end).

### Changed — Web app (V5)


- **The Model view reports replay progress**, the way the Scenarios view
  already did. Computing the traversal metrics is the longest phase of a
  mine on a large log, and it showed only a static "Replaying the log on
  the model…" — with no count and no estimate there was no way to tell a
  slow run from a hung one. It now reads `Replaying variants — 250/4366 ·
  about 29 min left`, and the alignment stage names its own budget
  (`Aligning unfitted variants (≤10s)`) so a phase that stops early
  doesn't look like one that stalled.

### Fixed


- **Alignment repair could take hours; it is now bounded.** Computing the
  traversal metrics aligns each non-fitting case to its nearest path
  through the model, and that alignment's cost turns out to be not merely
  high but *unpredictable* — it follows the model's loops and choices, not
  the trace's length. On a 2 455-case GitHub-SDLC log the same model
  aligned a 12-event sequence in 0.05 s and a 10-event one in **26 s**, so
  no length threshold makes it safe; its 893 non-fitting sequences
  projected to roughly **ten hours**, which made the default overlay
  unusable on that log.

  The repair phase now has a wall-clock budget — `max_repair_seconds`
  overall (default 10 s) and `max_repair_seconds_per_sequence` for any one
  sequence (default 1 s) — enforced by `pm4py-ucm` rather than delegated,
  since pm4py's own whole-log time parameter does not reliably stop a
  batch. Sequences are attempted in order of how many **cases** carry
  them, so a budget that cannot cover everything is spent where it buys
  the most coverage, and anything left unaligned is reported in
  `unexplained_cases` rather than silently attributed. Pass `None` to
  either limit for the previous unbounded behaviour, or `repair=False` to
  skip alignment.

  That log now completes in about 10 s with coverage rising from 51 %
  (fitting cases only) to 63 %. The bundled samples never reach the
  budget — their alignments are milliseconds — so their numbers are
  unchanged.


- **Synthesised scenarios deadlocked in jUCMNav when the model had a
  loop.** Two independent defects, both reported on a real clinical log
  where all four scenarios failed — as an infinite loop, a blocked
  AND-join, or a scenario that never reached its end point:
  - the **loop counter was decremented by a responsibility inside a
    choice**. The synthesizer attached the `counter = counter - 1`
    expression to the first responsibility reachable from the LoopJoin,
    assuming it "runs once per body iteration" — true only when nothing
    can bypass it. With a body like `X(A, →(…))` that responsibility sits
    in one branch, so iterations taking the other left the counter
    untouched, the redo condition stayed true, and the traversal spun
    forever. The site is now required to **dominate** the loop body;
    otherwise a dedicated decrement node is spliced directly after the
    LoopJoin, where nothing can bypass it (that fallback already
    existed for tau-only bodies).
  - a **branch inside a loop body could never fire**. The inside-loop
    XOR conditions partition the counter as `(lower, upper]` with
    `upper` starting at the counter's initial value, so they assume the
    counter still reads that value the first time a body choice is
    evaluated. Decrementing at the top of the body shifted every
    evaluation down by one and left the topmost range unreachable — the
    branch that should fire on the first iteration never fired, and its
    activity appeared in no scenario at all. The decrement now sits at
    the **end** of the body, immediately before the LoopFork: the one
    position that is both unavoidable and after the body's choices. It
    is always a dedicated node, so a modeller's own activity is no
    longer decorated with bookkeeping either.
  - the **loop-entry guard raised an AND-join's arity**. Its bypass arc
    was wired straight to the post-loop node; when that node is an
    AND-join — which fires only once *every* incoming arc has delivered
    — a 2-branch parallel suddenly needed 3 tokens and could never
    complete. The bypass and the loop exit are alternatives, so they now
    merge through an OrJoin, leaving the join's arity unchanged. (Only
    the loop's own incoming arc is re-routed; folding in the other
    predecessors would collapse the parallelism itself. The equivalent
    problem for a Stub target was already handled.)
- **Concurrency-aware replay could return a wrong parse.** A parallel
  block replays each child against a *projection* of the window — a
  fresh list whose positions are their own coordinate space — but the
  parse memo is keyed on `(subtree, start, end)` with no list identity
  in it. Sharing the enclosing trace's memo across that boundary let the
  parse of one window answer for a different one whenever two
  projections of the same subtree had the same length and different
  content. Observed on a real log: a choice reporting one branch taken
  twice and its sibling never, for a trace containing one event of each.
  Each projection now gets its own memo. This affected anything reading
  a replay's branch counts — scenario synthesis and, since 0.7.8, the
  traversal metrics.
- **Traversal counts are now exact under nested loops.** A loop entered
  more than once runs a different number of body iterations each time,
  and the replay recorded only the *maximum* per node — correct for
  sizing a scenario's loop counter, but an over-count when used as an
  execution count (an outer loop running twice around an inner one that
  ran 3 then 1 iterations reported 6 body executions instead of 4).
  `replay()` gained a `loop_total_counts` output carrying the total over
  all visits, alongside the existing max, and `traversal_frequency` uses
  it. With both fixes, every activity's traversal count now equals its
  observed event count across the fitting cases of both bundled sample
  logs, at every noise threshold.
- **A saved project no longer loses the metrics you picked when the replay
  is switched off.** Turning off *Replay the log for traversal counts*
  swaps each traversal metric for its event-based counterpart so the
  diagram still says something — a render-time substitution, with the
  pickers deliberately left alone so the toggle stays reversible. But the
  project gather read the substituted lists rather than the picks, so
  saving wrote `frequency` where you had chosen `traversal_frequency`, and
  the choice was gone for good: resuming and switching the replay back on
  returned counts that do not conserve. The picks are now stored as
  picked, and the opt-out is stored beside them as a new `overlay_replay`
  setting, so a resumed project restores both. The exported Python script
  carries the pair too — an `OVERLAY_REPLAY` constant resolving the same
  fallback at run time — which means the script reproduces exactly what
  the session showed, and flipping that one constant back on recovers the
  conserving counts without re-picking any metric.
- **Exported notebooks are valid at the format version they declare.** The
  generated `.ipynb` announced nbformat 4.5, which requires every cell to
  carry an `id`, and supplied none. Jupyter has been quietly patching them
  in while warning that it will become a hard error — and
  `nbformat.validate()` only warns, which is why the notebook's own
  validity test never objected. Cells now carry positional ids, so the
  notebook is well-formed and two exports of the same project remain
  byte-identical.

## [0.7.8] — 2026-07-31

Frequency numbers that **conserve**. Counting events and counting
directly-follows pairs answer two different questions, and on a model
with concurrency or silent skips they contradict each other — an activity
with 257 executions could show an outgoing edge of 40, and a branch whose
alternative was a silent skip reported 100 %. The overlay now counts how
often the log *walks the model*, and says how much of the log that
covers.

### Added

- **Replay-based traversal counts — frequency numbers that conserve.** A
  frequency overlay used to read two different things off the log: an
  activity's number was its *event count*, an edge's number a
  *directly-follows count*. On a model with concurrency those disagree
  badly, because a directly-follows pair only exists when two events are
  **adjacent in the trace** — on a parallel block the event that actually
  follows an activity usually belongs to a sibling branch, so the
  traversal is counted nowhere. A silent skip is worse: it produces no
  event, so a choice whose alternative is "do nothing" reported **100 %**
  for the branch that happens to be observable. On a 258-case clinical
  log that meant an activity with 257 executions whose only outgoing edge
  read `40`, a fork with 197 inflow whose choice split `25`/`4`, and a
  death branch at `100 %` where the true figure is `25 %`.

  New `pm4py_ucm.compute_traversal_stats(tree, log)` counts how often the
  log **walks the model** instead, by replaying it on the process tree
  the model was built from. The counts conserve by construction: an
  activity's count equals the count on its own edges, every branch of a
  parallel fork carries the fork's inflow, and the branches of a choice
  sum to it. New `traversal_frequency` (activities and edges) and
  `traversal_percentage` (fork branches) overlay metrics, passed to
  `annotate_performance(..., traversal=..., tree=...)`. The existing
  event-count and directly-follows metrics are unchanged and still
  available. See the new §9 of [`docs/metrics.md`](docs/metrics.md).

  Non-fitting cases are aligned to their nearest path through the model
  so the counts cover the whole log (`repair=False` counts only exact
  fits). Either way `TraversalStats` reports coverage — a model mined
  with a noise threshold explains only part of its log, and the numbers
  say so rather than quietly describing a sub-log.

- **Partition advisor (Family view) — deterministic, no LLM.** A new
  **💡 Suggested attributes** table ranks the log's case attributes by
  *discriminative power* — control-flow divergence (normalised mutual
  information between the attribute and the trace variant) plus case-duration
  effect size, discounting identifiers and near-constant fields — so choosing
  *which* attribute to build a family on is a guided recommendation rather than a
  guess. When nothing scores high it says so. New public
  `pm4py_ucm.rank_partition_attributes(log)` returning ranked `AttributeScore`s.
  (This is the deterministic half of the AI-insights §4.1 "partition &
  decomposition advisor"; the optional LLM sense-check is a separate later
  layer. See `docs/ai_insights.md`.)
- **`devlog` sample log** — a real developer-activity CSV (285 cases, rich case
  attributes) bundled alongside the two synthetic samples; CSV files are now
  accepted as sample logs.

### Fixed

- **AND-fork edge frequencies.** On a parallel (`+`) fork, every case that
  reaches the fork runs *every* branch, so a branch's traversal frequency is the
  fork's inflow — not the interleaving-dependent directly-follows count, which
  split the inflow across branches (e.g. `8` + `197` = `205`) and contradicted
  the branch activities' own frequencies. Each AND-fork branch now reads the
  inflow, consistent with its activity. (An XOR whose alternative is a silent
  *skip to the end of the process* still can't show the skipped cases — those
  produce no directly-follows pair — a separate, deeper limitation.)

### Changed

- **Concurrency-aware variant clustering replays once per distinct
  activity sequence** instead of once per case. A trace's parse depends
  only on its sequence, so cases sharing one were doing identical work —
  and the waste was worst on non-fitting traces, which only give up after
  exhausting the backtracking budget. On the bundled claims log this cuts
  5,600 replays to 164 (34× fewer, ~1.8× faster end to end); on a
  258-case clinical log, 258 to 111. Output is unchanged — same variants,
  same case ordering, same noise bucket.

### Changed — Web app (V5)

- **The performance overlay now leads with the traversal counts, and says
  what they cover.** The diagram caption names the measure ("Counts =
  cases walking this path, replayed on the model"), a note under the
  metrics row reports how much of the log the model explains ("4,990 of
  5,600 cases (89 %) fit this model exactly") and what happened to the
  rest, and branch shares carry the base they divide (`25% of 258`) so a
  percentage can't be read against the wrong denominator. When fit drops
  below 70 % the note becomes a warning pointing at the noise threshold —
  the setting that actually changes it. Selecting the directly-follows
  metric instead is still supported and says so in the caption.
- **Sub-maps are navigable both ways.** A stub / composite activity already links
  *down* to its plug-in map; now each plug-in map's **end point links back up to
  its parent map** (UCM and BPMN), so a decomposed model is no longer one-way.
- **Sample logs carry a one-line description** in the picker.
- **Useful defaults out of the box.** The Model tab now opens in **BPMN**
  notation — the notation most readers already know — with UCM one click away
  (the library's own `style=` default is unchanged); decomposition now defaults
  to **auto** (shape-fitted) instead of off; the activity overlay leads with the **time**
  metric (median service/sojourn time) then frequency; and the first time an
  overlay is active the **heat-map emphasis** turns on automatically with the
  **Per family member** scale. Each remains freely changeable and the choice
  sticks.

## [0.7.7] — 2026-07-31

Shape-fitted decomposition: `"auto"` now scales its map-size parameters to the
process-tree shape instead of fixed magic numbers, and the Model-view control is
reworked (off / auto / two pre-sets / Custom).

### Changed

- **Decomposition `"auto"` now fits its parameters to the process-tree shape**
  instead of fixed magic numbers. New `pm4py_ucm.suggest_decomposition(tree)`
  scales `max_leaves_per_map` (≈ 1.5·√N) and `min_leaves_to_decompose` (≈ 0.15·N)
  with the tree's activity-leaf count N, so a small model stays flat and a large
  one splits into readable, not-too-many maps. A decomposition dict may carry the
  `"auto"` sentinel for either size dimension; it is resolved against the tree in
  `apply()`, so the app, the exported pipeline, and every family cell decompose
  identically.

### Changed — Web app (V5)

- **Decomposition control reworked.** The dropdown is now **off / auto /
  Pre-set: Max=8/Min=4 / Pre-set: Max=6/Min=3 / Custom** — `auto` fits the map
  size to the tree shape, the pre-sets pin fixed dimensions, and **Custom** sets
  `max_leaves_per_map` / `min_leaves_to_decompose` / `balance_ratio` by hand. All
  modes decompose on every operator kind; the four `on_*` toggles (all on) live
  under **Advanced — boundary rules & sizes**, where the size inputs are editable
  under Custom and shown as a caption for `auto` / the pre-sets. All of these —
  sizes and toggles — round-trip through save/resume and the exported pipeline.

## [0.7.6] — 2026-07-30

An attribute-based log filter written in the ƒ metric language (which gained
categorical equality to support it), and a collapsible log-source section.

### Added

- **The ƒ custom-formula language gained categorical equality.** Alongside its
  numeric/temporal expressions, a formula can now compare a categorical case
  attribute to a value: `attr("Channel") == "Web"` (and `!=`), matched against
  the attribute's value dictionary and yielding a per-case `1`/`0`/null. A
  quoted value is legal only as one side of such an `==`/`!=`; anywhere else it
  is an error. Mirrored in both the Python evaluator and `dash-engine.js`
  (pinned by the parity test), so dashboard metrics get it too.

### Added — Web app (V5)

- **Attribute-based log filter.** A new **Attribute filter (ƒ)** box under **Log
  filters** keeps the cases whose per-case ƒ predicate is true — the same
  grammar as a custom dashboard metric, e.g. `attr("Channel") == "Web"`,
  `attr("amount") > 500 and duration() < 30`. It rides in `filter_spec` as
  `attr_expr`, so it round-trips through save/resume and the exported Python
  pipeline like every other filter. (New public helper
  `pm4py_ucm.algo.dashboards.predicate_case_ids`.)

### Changed — Web app (V5)

- **The log-source picker and CSV column mapping are now collapsible.** They
  live in one **📁 Log source & columns** expander that auto-opens while there
  is no usable log (or a CSV whose columns still need Apply) and collapses once
  mining can proceed, reclaiming the vertical space they used to take on every
  view.

## [0.7.5] — 2026-07-28

Two bug fixes: model families no longer hang while computing statistics on logs
with long traces, and a CSV whose role/resource column is named `concept:name`
now mines.

### Fixed

- **Model families no longer hang while computing statistics on logs with long
  traces.** The concurrency-aware replay behind the per-cell variant/fitness
  statistics memoises its sub-parses, but memo hits skipped the
  `max_replay_states` budget — so the un-memoised sequence/loop backtracking
  could revisit the same sub-problems exponentially often and spin forever on a
  200+-event trace (the Family tab froze partway through "Computing family
  statistics"). Every replay entry now charges the budget, so a trace that
  can't be parsed within it is reported as noise, exactly as a budget-exhausted
  parse already was.

### Fixed — Web app (V5)

- **A CSV whose role/resource column is literally named `concept:name` now
  mines.** The chosen role/resource columns are mapped to `org:role` /
  `org:resource` *before* `pm4py.format_dataframe` instead of after: because
  `format_dataframe` writes the canonical `concept:name` activity column by
  dropping any same-named column, a role column named `concept:name` was being
  overwritten by the activity copy and then renamed away — leaving no activity
  column, so mining failed with "the specified activity column is not contained
  in the dataframe". The same fix is applied to the exported Python pipeline's
  `read_log`.

## [0.7.4] — 2026-07-22

Export the whole session — model, scenarios, model-family **and** dashboards — as
a runnable `.py` + tutorial `.ipynb` in one download, with vector `.svg` beside
every `.png` and the performance heat-map carried into the exported artifacts;
plus fixes so the exported scenario variant count matches the app and the Family
view's settings survive save/resume.

### Added — Web app (V5)

- **The Python export can now include the dashboards.** Alongside the model,
  scenarios and family, the *Export as Python* control emits a `run_dashboards`
  step that rebuilds the fact table over the same filtered log and renders **all
  saved dashboards into one** self-contained interactive HTML file — a read-only
  header switcher moves between them (via `build_fact_table` +
  `write_dashboard`, which gained `dashboards=` / `active=` for this). A
  **pinned-model** widget is populated: when — and only when — a dashboard pins
  the model, the mined model is embedded as SVG for both notations (with the
  heat-map), so it renders instead of showing a grey box.
- **The pipeline exports vector `.svg` alongside every `.png`.** `run_model`
  writes `model.svg` and `run_family` writes `family_grid.svg`, both carrying the
  heat-map like their PNGs (`save_vis_ucm_family` now forwards the heat-map to
  its `.svg` export too).

### Fixed — Web app (V5)

- **The exported pipeline's scenarios now match the app's variant count.** The
  generated `run_scenarios` let `discover_scenarios` re-mine its own process
  tree at `noise_threshold=0` (a perfect fit), so every trace the app had
  treated as noise resurfaced as an extra variant (e.g. 11 instead of the app's
  9 on ClaimsPaymentLog). It now pins the **same noise-thresholded tree** the
  Model view and the app's Scenarios view cluster on.
- **Resuming a project no longer drops the Family view's First/Second attribute
  or Min/Max/Bins.** Those are main-area widgets, whose `session_state` Streamlit
  discards while another view is active — so restoring into the raw widget key
  was garbage-collected before the Family tab was ever opened (attributes reset
  to the first one), and saving from another view captured the widget defaults
  instead of the user's sizes. Both sides now go through the durable sticky
  mirror (`_sticky_seed` on restore, `_sticky_get` on save), so the family
  configuration round-trips — and the exported Python code sees the real values.

### Changed — Web app (V5)

- **The exported Jupyter notebook is now an interactive tutorial.** Instead of
  defining every function and calling a single `run()` in the last cell, the
  `.ipynb` defines each stage and **immediately runs it**, showing the
  intermediate result inline — the loaded log, the case counts before/after
  filtering, the mined model image, the variants table, the family grid and the
  dashboard files — so it reads like a personalised walkthrough. The `.py` script
  keeps its function-plus-`run()` structure for automation. The model and family
  previews now show the exported **SVG** (crisp and scalable) when it exists,
  falling back to the PNG.
- **One export button.** *Export as Python* is now a single **⬇ Export Python
  (.py + .ipynb)** download that bundles both flavours in a zip, with the
  scenario / family / dashboards options all pre-selected. (The `web/sessions`
  API keeps the two separate `generate_script` / `generate_notebook` entry
  points.)

## [0.7.3] — 2026-07-21

Export a session as a runnable Python pipeline, a cycle-time log filter, the
performance heat-map extended across the Family/Compare views and every exported
artifact, and a batch of dashboard and save/resume fixes.

### Fixed — Web app (V5)

- **Low-cardinality numeric case attributes are offered as discrete levels in
  dashboards, not quantile ranges.** A whole-number attribute with fewer than
  10 distinct values (e.g. a 1–5 rating) now gets one bin per level — so
  dashboard **filters and segments** offer the individual levels (`1`, `2`, `3`,
  `4`, `5`) instead of merged ranges like `1–2 / 2–3 / 4–5` — *regardless of the
  requested bin count*. The attribute stays numeric, so the ƒ-formula `attr(…)`
  still reads its value. Columns with ≥ 10 distinct values are still quantile-
  binned.
- **Saving/resuming a project no longer drops the family de-dup setting**, and
  a CI guard now keeps the *restore* side of save/resume from drifting. The
  "merge behaviourally identical plug-ins" checkbox is keyed by the family
  fingerprint (unknown until the family is mined), so a loaded project only
  *noted* it instead of restoring it; it now hands the value off to the
  checkbox when it renders. More importantly, two static drift guards were
  added: one asserts every registry parameter is referenced where a loaded
  project is applied (`_apply_project_config`), and one asserts the reverse-map
  restores every `filter_spec` key the transform reads (so a new pre-mining
  filter like the cycle-time band can't be saved-but-not-restored). The
  existing guard already covered the *save* side; the restore side was
  unguarded.
- **A model pinned to a dashboard keeps its performance heat-map.** The
  Dashboards pinned-model widget rendered its SVG without the overlay's
  heat-map settings, so the colour/thickness emphasis vanished on the pinned
  copy (the metric sub-lines, which ride in the `.jucm`, were unaffected). It
  now renders with the same heat-map kwargs as the Model view (shared
  `_model_heat_kwargs()` helper), so a pinned model matches what you pinned.
- **The performance heat-map now applies to the Family and Compare views**, not
  only the Model view. Selecting *Heat-map emphasis* colours and thickens the
  activities/edges of every family cell and of the two compared members, using
  the same first-of-each-layer overlay metric. It **survives changing the
  compared processes** (each Compare cell re-renders with the heat-map), and now
  also reaches the **family grid PNG download, the Compare-cell PNG, and the
  interactive HTML report** — so every rendering of a family carries it.

### Changed — Web app (V5)

- **Heat-map scale is now three-way**, each with an inline caption and a `?`
  explaining it:
  - **Local (per map)** — every map on its own min/max (each sub-map of a
    decomposed model highlights its own hotspots);
  - **Per family member (across its maps)** — each Family/Compare member scaled
    to its own range, pooled over all of its (decomposed) maps, so a colour is
    comparable *within* a member (the whole model in the single-model Model
    view);
  - **Global (across family members)** — every member against **one shared
    range**, so a colour means the same thing in every member and the cells are
    directly comparable.

  The persisted setting is `overlay_heatmap_scope` (`"local"` / `"global"` /
  `"family"` — `"global"` = per-member, `"family"` = across-members); the old
  boolean `overlay_heatmap_global` is migrated on load. New:
  `classic.heat_span(models, …)` computes a shared cross-member span,
  `model_to_svg` / `family_grid.render_svg` accept explicit `node_span` /
  `edge_span` overrides, and `write_family_report` gained a `heat=` kwarg that
  carries the heat-map onto the report's embedded per-cell images.

### Added — Web app (V5)

- **Cycle-time filter.** A new two-handled **Cycle-time percentile (case
  duration)** slider in the sidebar's **Log filters** keeps cases by their
  end-to-end cycle time (last − first event): `0` = fastest, `100` = slowest.
  Drag the left handle in to drop the fastest cases, the right handle in to drop
  the slowest, or pick a middle band (e.g. `0–10` keeps the fastest 10%,
  `90–100` the slowest 10%). Like every log filter it is global — every view and
  export mines the filtered log — and it round-trips through a saved project.
- **Export the analysis as a runnable Python pipeline.** A new **Export as
  Python** control in the sidebar's **Project** group emits a plain-Python
  script (`.py`) — or a Jupyter notebook (`.ipynb`) — that reproduces the
  current session over the public `pm4py_ucm` API: log loading, the pre-mining
  rename + filters, inductive mining with the session's parameters,
  decomposition, performers, the performance overlay, and the model export.
  Optional check-boxes add the **scenario-synthesis** and **model-family**
  pipelines. Because a project stores only *inputs* and every artifact
  recomputes, the emitted script is a **faithful, deterministic replay** —
  running it reproduces the same `.jucm`. The generated pipeline also **carries
  the pre-mining cycle-time filter** and **reproduces the performance heat-map**
  in its exported artifacts — the model PNG, the family grid PNG, and the
  interactive HTML report's embedded images — matching what the user saw. Turns
  a GUI exploration into an automatable, version-controllable pipeline and
  doubles as a personalised tutorial. Deterministic (no LLM) — a template
  emitter over the session parameter registry. See
  [`docs/code_export.md`](docs/code_export.md).

### Internal

- New Streamlit-free `web/sessions/codegen.py` (`generate_script` /
  `generate_notebook`) with a golden test asserting the emitted script's `.jucm`
  is byte-identical (modulo the exporter's wall-clock timestamp) to a direct
  public-API pipeline, plus a drift guard that every registry parameter is
  handled or intentionally ignored.

## [0.7.2] — 2026-07-19

**A Model-view performance heat-map**, plus fixes to the save/resume and
dashboard views. The heat-map colours and thickens activities and edges by a
chosen metric so bottlenecks read at a glance; its on/off and scale settings
travel with a saved project like every other overlay setting.

### Added — Web app (V5)

- **Performance heat-map** — an optional Model-view emphasis (a checkbox in the
  Performance-overlay group) that colours and thickens activities and edges by
  the value of the **first** selected metric of each layer. A time metric drives
  a **red** ramp, any other a **blue** one; lighter/thinner = lower,
  darker/thicker = higher. A **scale** control chooses **local** (each diagram
  on its own min/max — every sub-map highlights its own hotspots) or **global**
  (every map against the whole model's min/max, so a value reads the same
  everywhere); they coincide when the model isn't decomposed. In **BPMN** the
  activity box is tinted (a pale value-scaled wash) under a stronger, thickened
  contour; in **UCM** the responsibility marker itself colours and **grows**
  with the value (a small marker was hard to spot), and the already-thick UCM
  paths use a lower thickness ceiling. A path keeps one colour and thickness
  across its routing points (empty points) up to the next real node, so a
  segment reads as a single line. It is a render-time overlay of the existing
  `perf_<metric>` metadata — the on-screen SVG and the SVG / PNG downloads all
  agree, and the `.jucm` is unchanged. No metric on a layer → that layer is
  unchanged.
- **Overlay metrics apply on a button.** Picking overlay metrics re-annotates
  the model, so the activity / edge selections now stage behind an **Apply
  metric changes** button rather than re-mining after each single pick.

### Changed — Web app (V5)

- **BPMN decomposed activities (sub-processes) are now pastel green** with a
  green contour (was pink), reading as a distinct, calmer sub-process colour.

### Fixed — Web app (V5)

- **The Family and Compare view settings no longer reset when you navigate
  away and back.** Their config widgets live in the main area, and Streamlit
  discards the state of any widget not rendered on a run (sidebar widgets are
  immune because they always render), so leaving the Family tab reset the
  attribute, the max-values / min-cases / bins, and the value filters to their
  defaults. Those widgets are now made *sticky* (mirrored into a persistent
  key), so a selection survives view switches — independent of save/resume.
- **Pinned process-model widgets on a dashboard now have scrollbars.** The
  model widget (and the session report's model section) is sized in real
  pixels inside a scrollable box, so zooming grows native scrollbars that
  track the diagram — a model larger than the card can now be scrolled, not
  only dragged.

## [0.7.1] — 2026-07-19

**Save, share and resume a whole analysis session.** A configured session —
log reference, CSV mapping, renaming, filters, performers, overlays,
decomposition, family and scenario settings, the open view, **and the
Dashboards** — round-trips through a project file, so an analysis can be put
down and picked back up, or handed to a colleague.

### Added — Web app (V5)

- **Save a project** from the sidebar's **Project** group, as either a small
  **settings file** (`<log>.ucmproj.json`, configuration only — email-able, no
  event data) or a self-contained **project bundle** (`<log>.ucmproj.zip`,
  configuration + the event log). (#63)
- **Resume a project** from the **log-source** area: a bundle brings its own
  log; a settings file re-uses the current log or re-requests it, warning on a
  hash mismatch. Every restored setting re-seeds its widget, and the caches
  recompute the model, scenarios, family and reports from the restored
  configuration. (#64)
- **Dashboards travel with a project.** A small, versioned, build-free
  bidirectional component bridges the browser-island dashboards back to the
  host on save and restores them on resume, so a saved project carries every
  dashboard you built (widgets, targets, segments, the pinned model). (#65)

### Fixed — Web app (V5)

- **The Family and Compare tabs now reproduce on resume.** Unlike the Model and
  Dashboards views, the Family view mines only on demand, so a resumed project
  used to show its restored attributes but no mined family — leaving Compare
  (which reads the family) empty. Opening the Family tab after a load now
  **re-mines the family automatically once**, and Compare's process pair is
  restored best-effort. (#66)

### Internal

- A **Session Parameter Registry** (`web/sessions/`) is the single source of
  truth for what a project persists, with a CI drift guard that fails if a keyed
  configuration widget is neither registered nor explicitly ignored — so
  persistence keeps working as the app grows. Streamlit-free and unit-tested.
  (#62, #63)
- Replaced the deprecated `use_container_width` with `width="stretch"` for
  Streamlit 1.57. (#60)

See [`docs/sessions.md`](docs/sessions.md) for the full design.

## [0.7.0] — 2026-07-18

**Global log filtering and activity renaming across the whole web app**, a
downloadable filtered log, and project branding. The Streamlit front-end is
now **V5** (`web/streamlit_app_v5.py`); the deployment shim
(`web/streamlit_app.py`) runs it, so https://pm4py-ucm.streamlit.app/ serves
V5. V4/V3 are strict subsets and remain in git history.

### Added — Web app (V5)

- **A pre-mining log filter**, global to every view and export. Keep
  **activities** or **trace-variants** by frequency rank with two-handled
  range sliders (most / least / a middle band), **exclude** named activities
  (listed alphabetically), and restrict the **date window** (cases
  *intersecting* or *fully inside*). The Model view's Activities / Cases /
  Events metrics read *selected / total* while a filter is active.
  (#47, #50, #51, #52)
- **A "top variants by case coverage (%)" box** kept in sync with the variant
  rank slider — type a percentage and the slider snaps so the top variants
  cover at least that share of cases, and vice-versa. Recomputed on the
  activity/date-filtered log. (#52, #53)
- **The filtered event log is downloadable** as its own asset in **XES** and
  **CSV**, from the Model view; the filename carries the active filter
  description. (#52, #53)
- **Activity renaming** — a real *pre-mining* transform that relabels (and can
  **merge**) activities before mining, so the new names flow to **every view
  and every export**, including the exported log and the `.jucm`. Edited in a
  modal dialog (with an **Apply** button, so edits re-mine only when you ask),
  seeded from a **CSV/JSON** map upload, and **exportable as JSON** in the same
  format the loader accepts. (#55, #57, #58)
- **The global filter now also drives the Family, Compare and Dashboards
  views** (and their exports), not just Model and Scenarios. (#54)
- **Project logo** — the app's sidebar brand and browser-tab favicon, the
  README header, and the generated API-docs site. (#56, #58)
- **Resizable model viewers** — a diagram-height slider on the Model, Family
  and Compare SVG viewers; a pinned model's default name carries the active
  filter. (#48)

### Changed

- **The sidebar is decluttered** — the less-used groups (performers,
  performance overlay, log filters) collapse into expanders. (#50)
- The family **"merge behaviourally identical plug-ins"** option defaults off
  and moved to the Prepare-downloads section (it only shapes the umbrella
  `.jucm`). (#49, #51)
- The Streamlit app is now **V5**; `streamlit run web/streamlit_app_v5.py`.

### Fixed

- **CSV logs no longer crash the filter** with `ArrowNotImplementedError:
  Function 'unique' has no kernel matching input types (list<item: string>)`.
  `pm4py.format_dataframe` gave a CSV import's activity columns the arrow-backed
  `string` dtype, which broke the variant aggregation; the log is now coerced
  to plain `object` strings so CSV behaves like XES everywhere. (#53)
- **Family re-mine no longer raises `CacheReplayClosureError`** (a cached miner
  drew a progress bar as a child of the caller's `st.status` block). (#49)
- **The rename dialog reliably captures an in-progress cell edit** on Apply
  (the editor now lives in an `st.form`), and a mapping upload now reports a
  clear error for a malformed file and a warning for names that don't match any
  activity in the log (case-sensitive), instead of failing silently. (#58)

### Docs

- The end-to-end tutorial notebook gains **filtering** and **renaming**
  sections (the code equivalent of the web app's pre-mining transforms).
- READMEs (main, `web/`, `tests/`, `demo/`) refreshed for **0.7.0 / V5**.

## [0.6.5] — 2026-07-18

Model-view viewer and overlay refinements.

### Fixed

- **The inline model viewer's scrollbars now track the zoom and the diagram
  size.** It previously zoomed with a CSS transform inside a clipped stage,
  so the scrollbars reflected neither; the diagram is now sized in real
  pixels inside a scrolling stage. The wheel zooms toward the cursor,
  dragging pans, and a stub click scrolls to its plug-in. Applies to the
  Model, Family, and Compare viewers.
- **No more double scrollbars.** The host iframe's own scrollbars are
  suppressed, so only the viewer's inner pair shows (the outer pair used to
  overlap and hide the useful inner one).

### Added

- **The performance overlay pre-selects sensible metrics.** Activities open
  on `frequency` plus a time metric — service time (`median_time`) when the
  log has two timestamps, otherwise sojourn time (`sojourn_median_time`) —
  and edges on `percentage` + `frequency`. Chosen per log; change any of them.

## [0.6.4] — 2026-07-17

Refinements to the web front-end: a zoomable pinned model, faster mining
when settings change, and download files built only when you ask for them.

### Added

- **A pinned model widget is now zoomable.** A model pinned to a dashboard
  used to be a flat image; it now behaves like the Model view and the
  session report — scroll to zoom, drag to pan, click a stub to jump to its
  sub-map — preferring the crisp inline SVG and framing the whole model to
  the card on open.
- **One "Prepare downloads" button per view.** The Family and Scenarios
  views no longer build their download files up front. The per-cell zip,
  the combined and umbrella `.jucm`, the grid PNG and the interactive
  report (Family), and the synthesized `.jucm` (Scenarios) are built only
  when you ask, on a single button — so mining or synthesizing just to look
  at the result stays fast.

### Changed

- **Changing the decomposition no longer re-mines the process tree.** The
  Model and Scenarios views share one cache for the parsed log and the
  inductive tree, keyed on the log and the noise threshold alone — so
  toggling the decomposition (or, for scenarios, the strategy / loop
  settings) reuses the tree and rebuilds only the tree→UCM conversion. This
  dominates the cost on complex logs.
- **Mining a model family is markedly faster.** The download-only umbrella
  and combined assemblies — the bulk of a family mine — are deferred to the
  new "Prepare downloads" button, so browsing the grid no longer pays for
  artifacts it may never use. The umbrella's variation-point counts moved
  next to its download, where the umbrella that produces them is built.

## [0.6.3] — 2026-07-17

Three more ways to draw a widget. Each is a new *rendering* of a figure
the engine already computes, so none of them changes a number.

### Added

- **Line charts** — the ordered series a bar draws, as a line with
  hoverable points. Offered for a series metric (WIP, arrival rate) and
  for a one-axis segmentation **over a time axis**: a line says the order
  means something, which it does not on a categorical axis.
- **Gauges** — a KPI against its target as a dial: a value arc coloured by
  target state and a tick at the goal. Offered only when the widget has a
  target — without one there is nothing to read the value against.
- **Pie / donut charts** — each segment's share of the total, drawn as a
  donut with the total in the hole and a legend. Offered only when the
  aggregation is `sum`, the one case where slices add to a whole; the tail
  past eight slices folds into one *Other* slice and says so.
- **`sum` is offered for time metrics**, not just counts — a total
  duration ("28,928 case-days") is a real quantity, and it is what a pie
  needs. Still off `rate`, where a sum of rates means nothing.

### Changed

- The composer's **Chart picker is context-aware**: it offers only the
  visualisations that say something true about the current metric and
  segmentation, and disappears when there is no choice to make.

## [0.6.2] — 2026-07-17

Finishes the dashboards UI: the composer picks a visualisation by
thumbnail, a breached target says which segments broke it, and a log can
hold several named dashboards — exportable together as one file.

### Added

- **Multiple named dashboards** — a log can hold several, switched from a
  header dropdown with **New / Rename / Delete**. Each keeps its own
  widgets and filters; the whole set persists per log in the browser. (The
  switcher lives in the Dashboards view rather than the app rail because
  the embedded island owns its own state — the host cannot read it back.)
- **Export all dashboards in one file** — ⬇ Export all bundles every
  dashboard into a single self-contained, offline HTML file whose header
  switcher moves between them, read-only.
- **Scorecard breach drill-down** — a segmented target's scorecard row
  expands to the segments that broke it (worst first); clicking one filters
  the whole dashboard to that segment.
- **Viz thumbnail picker** — the composer's Chart row is now clickable
  tiles, each a small glyph of the visualisation, instead of a dropdown.

## [0.6.1] — 2026-07-16

A dashboards-refinement release on top of 0.6.0: new distribution and
save/load features, direct-manipulation of the widget grid, the migration
off Streamlit's deprecated HTML-embedding API, and a browsable API
reference.

### Added

- **Histogram and box-plot widgets** — an unsegmented per-case metric can
  now show its whole distribution instead of a single aggregate. New
  `histogram` / `box_stats` engine functions (mirrored Python↔JS): a
  histogram of equal-width bins, or one bar per value for a small
  whole-number metric; and a Tukey box plot (five-number summary,
  1.5·IQR whiskers, outliers). Chosen in the composer's **Chart** row,
  which also previews the live distribution.
- **Date-range filter** — the filter picker gains a "Date range" option
  with two date inputs seeded from the log's span, producing the engine's
  existing `date` filter.
- **Save / Load dashboard definitions** — download a dashboard's recipe
  (name, widgets, filters) as a small JSON file and reload it, on the same
  or another log. A cross-log **binding report** names any widget that
  references activities or attributes the target log lacks.
- **Drag to reorder and drag to resize widgets** — a grip drags a widget
  to a new position; a corner handle resizes its grid span, persisted per
  widget so it travels with a saved / exported dashboard. Replaces the
  ◄/► step buttons.

### Changed

- **Island embedding migrated from the deprecated `st.components.v1.html`
  to `st.iframe`** in the V4 app (Dashboards island, SVG model viewer,
  open-image-in-tab) — behaviourally identical (same `srcdoc` sandbox).
  `web/requirements.txt` now pins `streamlit>=1.57,<2`.

### Fixed

- Histogram / box-plot widgets are no longer **clipped** on the dashboard:
  they span like the other charts and the chart fills its card, so the
  baseline and axis labels stay visible.

### Documentation

- **API reference** built with [pdoc](https://pdoc.dev) and published to
  **GitHub Pages** (<https://processmining-uottawa.github.io/pm4py-ucm/>)
  on each push to `main`, via a new `docs` workflow.
- **`tests/README.md`** — a per-file map of the test suite, regenerable
  with `tests/gen_readme.py`.
- READMEs: corrected the deployed-app references from V3 to **V4**, and
  added a full description of the **ƒ custom-formula grammar** to the web
  README.

## [0.6.0] — 2026-07-16

The dashboards release: user-defined interactive dashboards over a log,
first-class SVG model rendering with navigable stubs, and the redesigned
**V4** workspace app — now the deployed default.

### Added — Dashboards

- **User-defined dashboards** (`pm4py_ucm.algo.dashboards`): a per-case
  **fact table** (`build_fact_table`), a **metric catalog**, and
  `compute_widget` — KPIs, one-axis bars, and two-axis tables — with
  dashboard- and widget-level **filters**, **segmentation** axes,
  **targets**, and a **scorecard**. The compute engine exists twice
  (Python here, JS in `assets/dash-engine.js`) and is held byte-for-byte
  in step by a parity test.
- **The ƒ custom-formula language** (`compile_formula`) — a tiny, closed,
  no-`eval` per-case expression grammar (`duration()`, `contains(act)`,
  `count(act)`, `time_between(a, b)`, `timestamp(act)`, `attr(name)`,
  arithmetic / comparison / `and`/`or`/`not`, optional `where` clause)
  for metrics the catalog does not name.
- **Self-contained interactive HTML export** (`dashboard_html` /
  `write_dashboard`) — the same artifact the app's Dashboards view
  renders, so app and export cannot drift. Includes a multi-section
  **session report** (scorecard + dashboards + the process model as SVG +
  a **Family** section embedding the family statistics report), a reader
  filter bar that recomputes everything, and a "Pin to dashboard" path
  from the Model view.
- **Dashboards tutorial** (`demo/dashboards_tutorial.ipynb`) and the
  semantic contract [`docs/dashboards.md`](docs/dashboards.md).

### Added — SVG rendering

- **First-class SVG export**: `save_vis_ucm(ucm, "x.svg")` and
  `save_vis_ucm_family(family, "grid.svg")` now render vector SVG
  (single-map or the full stacked / 2-D-grid composite), not just PNG.
- **Navigable stub hyperlinks**: a stub / decomposed sub-process links to
  its plug-in map — a single-plug-in stub jumps straight there, a dynamic
  (multi-binding) stub opens a **picker** listing each plug-in with its
  precondition. Panel/menu ids are namespaced per member, so a link never
  jumps across a family.
- SVG is the default on-screen render in the V4 app (Model, Compare,
  Family); the family **grid** and the family **HTML report** cell models
  are SVG (crisp, selectable, smaller).

### Added — Web app (V4) and deployment

- **`streamlit_app_v4.py`** — a left-rail workspace shell over the full
  V3 capability, theme-aware (light/dark), plus the new **Dashboards**
  view. **`web/streamlit_app.py` (the deployment's main-file shim) now
  runs V4**, so https://pm4py-ucm.streamlit.app/ serves it. V3 and V1
  remain in git history; the frozen **V2** scenarios app is untouched.
- Pinned `streamlit>=1.32,<2` so a Cloud rebuild cannot pull a release
  that removes the (deprecated) `st.components.v1.html` the islands use
  before the `st.iframe` migration lands (tracked in #19).

### Added — tutorials

- The discovery tutorial gains an **SVG** section (render, navigate,
  export); the families tutorial gains **pairwise comparison** and the
  interactive HTML report; the scenario tutorial now covers both OR-fork
  encodings in depth — **variant-driven** and **data-driven /
  decision-mining** with the per-fork accuracy report — plus a real-log
  capstone (absorbing and replacing the former empirical companion).

### Changed

- **Discrete integer columns get one bin per value.** When an integer
  attribute has at most the requested number of distinct whole-number
  values (e.g. priority levels 1–5), each value is its own bin instead of
  quantile ranges that merged or split them. Fixed in both the family
  partitioner and the dashboards contract.
- **Adaptive time units**: dashboard widgets and the session report show a
  short duration in the largest legible unit (`2.4 h`, `43 m`, `9 s`)
  rather than `0.0 d`.
- Dashboard activity-time metrics are **case-weighted** (documented
  decision; the model performance overlays stay event-weighted).

### Fixed

- **Stub-click navigation** in the SVG viewers actually navigates —
  `setPointerCapture` was retargeting the click off the anchor; resolved
  by hit-testing the click coordinates. Applies to the Model / Compare /
  Family viewers, the session-report model section, and the family
  report's lightbox.
- V4 lost the app name and the Model view's explanation; both restored
  (rail brand → repo, version → release, author byline), and the dead
  top band of the main area reclaimed.

### Security

- **The `.jucm` importer refuses DTDs / `<!DOCTYPE>` before parsing**
  (`_forbid_dtd`), so untrusted `.jucm` input can no longer trigger XML
  entity-expansion ("billion laughs") denial-of-service through stdlib
  `ElementTree` — a zero-dependency alternative to `defusedxml`. (XES
  event-log parsing is delegated to PM4Py.)
- Marked the component-colour `hashlib.md5` as `usedforsecurity=False`
  (it only maps a name to a palette index — non-cryptographic).
- Added `bandit` to the `[dev]` extra for a local static scan
  (`bandit -r pm4py_ucm web -ll`); the medium/high baseline is clean.

### Fixed (web app)

- **The header caption shows the running `pm4py_ucm.__version__`**
  instead of the latest GitHub release, so it reflects the build that is
  actually executing (and surfaces any environment/code mismatch at a
  glance).
- **The deployed app now always imports the current checkout's
  `pm4py_ucm`.** Launched via its main-file shim, the app's
  `sys.path[0]` was the `web/` directory, so `import pm4py_ucm`
  resolved to a site-packages copy — which on Streamlit Cloud lags the
  git checkout (the app code is pulled on every push, but the venv is
  only rebuilt when `requirements.txt` changes). The app now prepends the
  repo root to `sys.path` before importing, so it uses the checkout's
  package code.

## [0.5.2] — 2026-07-14

### Added (web app)

- **Double-click a family model to open it in a new browser tab** — the
  same zoom-in behaviour the Model tab already offers, now on the
  Family tab's grid *and* the Compare tab's two side-by-side cell
  models (an atomic `data-opentab` opt-in plus the shared delegated
  double-click handler; the Family grid also gets an "Open grid in new
  tab" button as a fallback).

### Added (metrics — validation + new statistics)

- **Metric-validation suite** (`tests/test_metric_validation.py`) and a
  **semantic contract** ([`docs/metrics.md`](docs/metrics.md)) defining
  every activity/edge/process/choice metric precisely (units, timestamp
  semantics, aggregation rules, and the deliberate edge-case decisions —
  negative waiting on overlapping intervals, ties, single-event cases,
  and the wall-clock/no-working-calendar caveat). The suite validates
  against four independent oracles (hand-computed distinct-value
  fixtures, algebraic invariants, metamorphic transforms, simulation
  ground truth) and reconciles frequencies, waiting times
  (mean/median/min/max/**stdev**), start/end activities and case
  durations against pm4py exactly. Verdict: the existing metrics were
  already correct.
- **New comparative metrics**, all additive: **rework / repetition**
  (activity `repeat_frequency`, process rework rate + mean repeats),
  **relative frequency** (activity & edge), **start / end activity
  distributions**, **edge case-frequency** (distinct cases per
  handover), and **P90 / P95 percentiles + sample std** on activity
  service, sojourn, edge waiting and case duration.
- Every metric is now selectable in the **performance-overlay menus**
  and written to the **`.jucm` as `perf_<metric>` metadata**, and is
  surfaced in the **interactive HTML report** and the web app's
  **Compare** tab (new columns, cards, and metric selectors). The
  `.jucm` diagram overlay stays byte-stable (only the ≤2 selected
  metrics are drawn).

### Changed

- **Variant partial-order expressions read cleaner** (#11, display
  only): a loop that ran once renders `A^1`, and a single-token loop
  body drops its parentheses (`Test Fix^>=2` instead of
  `(Test Fix)^>=2`); a parallel of a single activity with a skipped
  branch (`A || tau ≡ A`) drops its wrapper, while multi-branch
  parallels and `[A]` choices keep their brackets. Variant clustering,
  counts and fitness are unchanged. A new README table explains the
  notation.

### Fixed

- **Case-insensitive boolean type detection** in data-driven decision
  mining (#6): a case-constant column of mixed-case boolean strings
  (`"True"` / `"FALSE"` / `"TRUE"`) now classifies as a jUCMNav
  **boolean** variable — emitting `x == true` / `x == false` and
  enabling the expression minimizer's complement rule — instead of a
  two-value enumeration. Clean lowercase / native-bool / `0-1` columns
  classify exactly as before (byte-stable exports).

### Changed (web deployments)

- The original model-only **V1 app is retired**: `web/streamlit_app.py`
  is now a shim that runs `streamlit_app_v3.py`, so the primary
  Streamlit Cloud deployment (https://pm4py-ucm.streamlit.app/) serves
  the full V3 app — Model, Scenarios, Family, and Compare tabs —
  without touching its main-file setting. V1's last version remains in
  git history (up to v0.5.1).
- **`web/streamlit_app_v2.py` is restored to the real, frozen V2 app**
  (model + scenarios, byte-for-byte from the last pre-model-family
  state, plus a freeze notice): it had been turned into a V3 shim at
  v0.5.0, but https://pm4py-ucm-scenarios.streamlit.app/ must keep
  serving V2 exactly as referenced by a paper under review. Do not
  modernise that file; new features go to `streamlit_app_v3.py`.

## [0.5.1] — 2026-07-14

### Fixed (performance — resource mining on DataFrames)

- **Resource mining is no longer the hidden cost of "converting" a
  large log.** The DataFrame path of the performer miner iterated the
  log **per row** (`iterrows`); on a 617k-event log that took ~84
  seconds — twice per mine (performer binding + component
  vocabulary), several minutes on Streamlit Cloud — *even when the
  log had no performer attribute at all*, and it ran under the web
  app's "Converting process tree to UCM" label (the actual tree→UCM
  conversion takes milliseconds). The DataFrame path is now fully
  vectorized with an O(1) short-circuit when no priority attribute
  exists as a column: the same 617k-event mine dropped from ~84 s to
  under a second. Semantics are equivalence-tested against the
  per-event path (strategies, priority fall-through, empty/NaN
  handling, bucket ordering — which drives exported component IDs).
  The family pipeline benefits everywhere it mines resources per
  cell.

### Added (progress reporting)

- **`progress_callback(stage, done, total)`** — every genuinely long
  pipeline loop now accepts an optional callback (see
  `pm4py_ucm.util.progress`): variant replay
  (`discover_scenarios` / `clustering.cluster`), per-cell family
  mining (`discover_ucm_family`), umbrella assembly (plug-in
  materialisation and per-cell path-scenario replay,
  `assemble_ucm_family`), and family statistics
  (`compute_family_stats`). Callbacks fire at stage start, completion,
  and throttled intervals (~200/stage), so a repainting UI cannot slow
  the work down; the default `None` costs nothing and output is
  unchanged.
- **Web app: real progress bars.** The Model, Scenarios, and Family
  mining runs now show a progress bar with counts and a
  remaining-time estimate ("Replaying cases — 41,200/84,187 · about
  40s left") inside the status box, driven by the callbacks above.
  Phase labels were made honest: the label that read "Converting
  process tree to UCM" while resource mining ran now says so.
- **Sojourn times as overlay metrics** — `sojourn_mean_time` /
  `sojourn_median_time` / `sojourn_total_time` (time since the case's
  previous event) join `NODE_METRICS`: selectable in the web app's
  performance-overlay sidebar, rendered as `soj avg 2.1d` under
  activity names, and exported as `perf_sojourn_*` metadata lines.
  They work on any timestamped log — the activity-level time overlay
  for single-timestamp logs, matching the Compare tab's statistics.
- **Web app header** — the title is simply *PM4Py-UCM*; the caption
  states the repository's **latest published release** (queried from
  the GitHub API, cached an hour, with an always-valid
  `releases/latest` fallback when offline) and the author. The Model
  tab gained an **"Open image in new tab"** button so complex models
  can be zoomed in a full browser tab (base64 → Blob URL behind a
  plain `target="_blank"` anchor — ordinary link navigation, immune
  to popup blockers). **Double-clicking the model image does the
  same** (zoom-in cursor + tooltip hint; a delegated listener in the
  page's own JS realm survives Streamlit reruns and always opens the
  image's current render).

### Fixed (web app)

- **Applying a decomposition change no longer resets the sidebar.**
  The "Apply changes" button called `st.rerun()`, which aborts the
  script before the widgets below it are instantiated — and Streamlit
  drops the state of widgets skipped in a run. The Notation radio
  silently flipped back to UCM (the diagram re-rendered as UCM while
  the user had selected BPMN), and the resource-attribute, min-support
  and overlay selections were reset the same way. Applying now
  updates the session value and lets the run continue — no rerun, no
  state loss. Reproduced and verified fixed with a headless
  `streamlit.testing.v1.AppTest` flow.

## [0.5.0] — 2026-07-12

Web tool generation **V3** (V2 was the app before the family
features).

### Added (family statistics reports)

- **`compute_family_stats`** — comparative statistics for every cell
  of a mined family, computed once at mine time (no DataFrames kept):
  **process** level (cases, events, events/case, case-duration
  min/mean/median/max and *total*, behavioural variant counts, replay
  fitness), **activity** level (frequency, case coverage, *sojourn*
  time since the case's previous event — available for
  single-timestamp logs — and service-time min/mean/median/max/total
  on interval logs), **edge** level (directly-follows pairs with
  traversal frequency and waiting-time min/mean/median/max/total;
  completion→start on interval logs, completion→completion otherwise
  — labeled as such), and **choice** level: OR-fork branch counts
  *aligned across cells* through the family's skeleton merge, with
  context naming, inside-loop flagging, and "not reached" distinct
  from zero. pandas helpers (`process_frame`, `activity_frame`,
  `edge_frame`, `choice_share_frame`) and a JSON-ready `to_dict`.
- **`write_family_report`** — a **self-contained interactive HTML
  report** (embedded JSON + base64 model images + vanilla JS, no
  external assets, deterministic output, GitHub-linked V3 branding):
  sortable heat-mapped Overview, pairwise Compare (delta cards,
  model images side by side with zoom and open-in-new-tab, activity
  and edge delta/ratio tables on a diverging scale, aligned choice
  bars), Activities and Edges matrices, Choices as 100% stacked bars
  with n everywhere, and a model gallery. Colorblind-safe palettes;
  embedded images render at 192 dpi, never downscale below a 96-dpi
  readability floor, and are palette-quantized to stay small.
- **Web app (V3): Compare tab** — heat-mapped family ranking table,
  A/B pickers with delta metric cards, side-by-side cell models,
  activity/edge delta tables, per-choice branch-share expanders, and
  the HTML report as a download (also offered on the Family tab).
  `web/streamlit_app_v2.py` became `web/streamlit_app_v3.py`; the old
  path remains as a shim for existing deployments.
- **Case-insensitive attribute-value categories** in partitioning:
  raw values differing only in letter case (`F`/`f`) are one value,
  displayed as the log's most frequent spelling (all spellings kept
  on `PartitionValue.raw_values`); the `include_values` filter
  matches case-insensitively and booleans classify in any case. Opt
  out with `ignore_value_case=False`.

### Changed

- `compute_performance_stats` gains min/max service times, per-pair
  min/max waiting times, and per-activity sojourn times — extra
  entries only; overlay/metadata output is byte-stable.
- Durations of 500 days and more display in years; heat-mapped table
  text color is chosen by background luminance (readable in dark
  themes); family-grid **member** separators are thick dark lines and
  member labels are drawn rotated at a larger size.

## [0.4.0] — 2026-07-11

### Added (model families — attribute-partitioned discovery)

- **`discover_ucm_family`** — partition an event log by the values of
  1–2 case-level attributes (e.g. cancer type × age group) and mine
  one UCM per combination. Enumeration attributes partition by value
  (low-count values merge into an *Other* bucket past a cardinality
  cap); booleans by true/false; numeric attributes are binned into
  quantile or user-supplied ranges; missing values go to an *Unknown*
  bucket; combinations below `min_cases` are skipped but recorded.
  The existing `decomposition` argument applies per cell, so families
  can be flat or decomposed. New package
  `pm4py_ucm.algo.discovery.families` (partition / family / algorithm
  / assembly modules).
- **`write_ucm_family`** — one `.jucm` per cell plus a
  `family_summary.csv`, as a zip archive or a directory.
- **`assemble_ucm_family(mode="combined")`** — every cell model in a
  single URN spec as independent root maps, built in **one shared
  container**: one ID counter and shared responsibility/component
  definitions (the same activity is one definition referenced from
  many maps), so repeated runs export byte-identically.
- **`assemble_ucm_family(mode="umbrella")`** — one overarching model
  whose root map is the **shared skeleton** of the cell processes,
  computed by anti-unifying the per-cell process trees: identical
  subtrees are shared verbatim; sequences share their longest common
  prefix/suffix of children (equal-length remainders merge
  position-wise into several localized variation points); loops merge
  on (do, redo); anything else that differs becomes a variation point
  wholesale. Each variation point is a **dynamic stub** whose
  plug-ins are the distinct variant sub-maps, guarded by
  preconditions over enumeration/boolean scenario variables derived
  from the partition attributes; a cell whose process skips a
  variation point gets a pass-through `skip` plug-in. Behaviourally
  identical variants share one plug-in whose selection condition is
  factored over the attribute domains (full cover drops an attribute
  entirely). One `ScenarioDef` (strategy) per combination initialises
  the variables so jUCMNav's traversal selects the matching plug-in
  at every stub. When nothing is shared at the root — or with
  `skeleton=False` — this degenerates to the plain
  `start → dynamic stub → end` umbrella with whole cell models as
  plug-ins. This is the first producer of `Stub.dynamic`,
  multi-binding stubs, and `PluginBinding.precondition` — machinery
  the exporter/importer already round-tripped.
- **Per-cell path scenarios in the umbrella** (default,
  `path_scenarios=True`). Each cell's sub-log is replayed on the
  cell's *configured tree* (the merged skeleton with each variation
  point substituted by the cell's variant subtree — assembled from
  the same node objects the maps were converted from, so replay
  results correlate back to the UCM's OR-forks). One executable
  scenario per (combination × behavioural variant, capped by
  `max_variants_per_cell`): it initialises the attribute variables
  (plug-in selection at dynamic stubs), a `family_variant`
  enumeration value (branch selection at outside-loop OR-forks), and
  per-loop iteration counters. Loop scaffolding (entry guards,
  decrements, exit conditions) is wired once per conversion unit.
  **Inside-loop two-way XORs** get combined `family_variant` +
  loop-counter range conditions (branches distributed across
  iterations by observed per-variant proportions — the single-model
  synthesizer's mechanism, parameterised by variable name and fed
  canonically re-keyed data); enclosing loops are detected on the
  *configured* trees so a loop in the shared skeleton still governs
  an XOR inside a variant plug-in. Conditions land on the arc
  **directly leaving** the fork (`_pull_condition_onto_direct_arc`)
  — the only arc jUCMNav's traversal evaluates (an earlier revision
  put them on the routing bend's outbound arc, where they were
  ignored). On the ClaimsPayment Country umbrella every OR-fork
  branch arc (92/92) now carries a real condition. Uncovered
  variants are noted on the scenario group; inside-loop XORs with
  more than two branches fall back to a deterministic split. New
  module `pm4py_ucm.algo.discovery.families.scenarios`.
- **Value filtering** — `discover_ucm_family(...,
  include_values={attribute: [labels]})` (and `partition_log`)
  restricts an attribute to the listed values; other cases are
  dropped. The web app's Family tab gains per-attribute value
  multiselects (options from the live partition axes, including
  `Other`/`Unknown`), with the coverage preview honouring the filter.
- **Evocative variant plug-in names** — variation-point plug-ins are
  named with the attribute values they cover
  (`Register Claim [AUS | NZL]`) instead of bare ` 2`/` 3` suffixes.
- **Resource variation counts as variation** (umbrella + combined).
  Each `FamilyCell` keeps its own mined `{activity: performer}`
  mapping, and the umbrella's merge keys include the performer of
  every activity in a subtree — so the same activity performed by
  different actors in different cells becomes a variation point even
  under identical control flow (disable with
  `resource_variation=False`). Variant plug-ins (and, in combined
  mode, each cell's maps) bind their cells' performers **visually**
  (`RespRef.cont_ref`); the shared `Responsibility.performer`
  definitions are set only for activities the whole family agrees on.
  A family whose cells are identical in both control flow and
  performers now emits a warning instead of silently producing a
  stub-less umbrella.
- **`save_vis_ucm_family` / `view_ucm_family`** — grid rendering: a
  vertical stack for one attribute, a rows × columns matrix for two,
  with per-cell `n (%)` captions and grayed placeholders for skipped
  combinations (`pm4py_ucm.visualization.ucm.family_grid`).
- **Converter `container` parameter** —
  `from_process_tree.apply` / `decomposition.apply` can now build into
  an existing `UCM` container (post-processing scoped to the new maps;
  derived plug-in names deduplicated against existing maps).
- **Web app (V2): Family tab** — 1–2 attribute pickers over the
  detected case-constant attributes, partition policy controls, a
  pre-mining case-coverage table, and downloads for the per-cell zip,
  combined `.jucm`, umbrella `.jucm`, and grid PNG.

### Added (performance overlays)

- **`annotate_performance(ucm, log, node_metrics=…, edge_metrics=…)`**
  — overlay frequencies and times on the model
  (`pm4py_ucm.algo.performance`). Activity metrics: `frequency`
  (executions), `case_coverage`, and `mean/median/total_time` service
  times for interval logs (`start_timestamp` column). Edge metrics:
  directly-follows `frequency`, `percentage` (an OR-fork branch's
  share of the fork's traversals), and `mean/median/total_time`
  waiting times. Edge statistics are attributed via
  activity-to-activity *segments* (walked through bends/joins; arcs
  crossing another fork or a stub are left unannotated rather than
  guessed), with one annotation on each segment's first arc. The
  overlay lives in two metadata layers: `perf_<metric>` entries —
  **every** available metric, one per line, on RespRefs **and
  connections**, independent of the display selection (jUCMNav lists
  them line by line in the properties view) — and `_perf`, the
  display string for the selected metrics, rendered by the classic
  visualizer as a small gray line under activity names and on edges
  (both UCM and BPMN styles). The exporter writes `<metadata>` on
  nodes and connections and the importer parses both (including
  jUCMNav's own `_hits`), so overlays survive the export→reimport
  path the web app renders through; metadata-free models export
  byte-identically to before. Segment resolution walks **through
  static single-binding stubs** (via the plug-in binding), so
  decomposed models get edge statistics across stub boundaries;
  dynamic/multi-binding stubs stop the walk. Re-annotation replaces
  the previous overlay.
- **Web app**: a "Performance overlay" sidebar section — pick up to
  two activity metrics and two edge metrics; applied to the Model
  tab and to every family cell (grid rendering + per-cell `.jucm`),
  each cell annotated from its own sub-log.
- **`demo/model_families_tutorial.ipynb`** — executed end-to-end on
  `ClaimsPaymentLog`: attribute detection, partition preview,
  per-cell mining, grid rendering, per-cell/combined/umbrella
  exports, path scenarios, and performance overlays (rendered,
  exported as metadata, and used programmatically).
- **Family assemblies annotated too**: `assemble_ucm_family(...,
  node_metrics=…, edge_metrics=…)` overlays the combined model (each
  cell's maps from that cell's sub-log) and the umbrella (shared
  skeleton from the whole family log, each variant plug-in from its
  covering cells' sub-log) — so the Family tab's combined and
  umbrella `.jucm` downloads carry the metadata as well.
  `annotate_performance` gained a `maps=` parameter to scope
  annotation to a subset of a model's maps.

### Added (rendering resolution)

- **`dpi` parameter on the classic graphviz renderer** — layout is
  computed in points, so a higher DPI scales the whole drawing (text
  included) proportionally. Omitted by default, keeping existing
  output byte-identical. The stacked composite's title strips now
  scale with the requested DPI too.
- **Adaptive family-grid resolution.** The grid renderer aims for
  ``target_dpi`` (default 192 — twice graphviz's 96, so exported text
  is actually readable) and enforces a ``max_total_pixels`` budget
  (default 150M) in two stages: a probe-based DPI choice before
  rendering, and exact post-render enforcement that uniformly
  downscales the supersampled panels when panel-shape variance makes
  the projection undershoot. 96 dpi is a hard readability floor — a
  very large family exceeds the budget (with a warning) rather than
  becoming unreadable. Explicit ``dpi`` bypasses both stages. The
  effective DPI is recorded in the PNG metadata
  (``pm4py_ucm_dpi`` text chunk + physical-dimension header). The
  destructive ``max_panel_width`` downscaling that previously crushed
  wide panels to 1600 px is now **off by default**.
- **Web app**: the Family tab embeds a downscaled preview of the grid
  (≤2200 px wide) and serves the full-resolution render through the
  Grid PNG download, so huge exports don't strain the browser.

### Fixed (performance overlays — jUCMNav validity and coverage)

- **`<metadata>` on connections made jUCMNav reject the file**
  (`FeatureNotFoundException: Feature 'metadata' not found`) —
  NodeConnection has no metadata feature in jUCMNav's metamodel.
  Edge annotations now live on the arc's **source node** under
  branch-indexed keys (`_perf_branch<i>` display,
  `perf_branch<i>_<metric>` per metric, for the node's i-th outgoing
  arc); the visualizer and the export/reimport round trip read them
  from there, and connections are emitted exactly as before. A
  regression test asserts connections never carry metadata children.
- **Most OR-fork branches had no edge statistics** because segment
  resolution refused to walk backward through joins (and most forks
  sit right after one). Resolution is now set-based: backward walks
  fan out through joins, forward walks through forks, and the edge's
  statistics are the aggregate of the directly-follows pairs over
  the two activity sets (frequencies/totals add, means are
  frequency-weighted; medians are kept only for single-pair
  segments). On the flat claims model, annotated segments went from
  30 to 47 — including arcs directly after joins.

### Fixed (exporter — multi-binding stubs)

- **Dynamic stubs with several plug-in bindings exported broken
  back-references.** The shared entry/exit arcs of a multi-binding
  stub must list *every* binding's ``<in>``/``<out>`` in their
  ``inBindings``/``outBindings`` attributes (space-separated XPaths,
  as jUCMNav writes them), but the exporter's lookup tables were
  single-valued and kept only the last binding — so jUCMNav could not
  wire the bindings to their plug-in maps. The tables
  (``connection_to_in``/``connection_to_out`` and the plug-in
  start/end companions) are now one-to-many. Single-binding output is
  byte-identical to before.

### Fixed (expression minimizer)

- `X == true` / `X == false` are now recognised as complementary
  literals (they only ever denote boolean variables in this package),
  so `(P && X == true) || (P && X == false)` collapses to `P`. The
  complement-pair merge also checks both directions, restoring
  symmetry for `X != true` vs `X == true`.

## [0.3.2] — 2026-05-20

### Changed (docs)

- **Demo notebook refreshed for the v0.3.x decomposition changes.**
  Section 6 (Hierarchical decomposition) now covers the four boundary
  rules (`on_root_sequence`, `on_parallel`, `on_alternative`,
  `on_loop`) with a runnable cell each on `ClaimsPaymentLog`. A new
  6.4 demonstrates `on_alternative` (six maps: root + five
  alternative plug-ins), and a new 6.8 demonstrates the root-loop
  wrap fix on a hand-built loop-root tree. The auto-preset wording
  is updated from "three rules" to "four rules"; the §4.2 footnote
  is refreshed to match the IssueTracker log actually used in
  sections 0-5; the §10 wrap-up bullets list `on_alternative` and
  the root-loop wrap. Notebook re-executed end-to-end so every cell
  carries fresh outputs.
- **README polished.** Fixed a malformed Streamlit-app badge (was
  missing the leading `[` of the image tag), and added a "Three
  ways to get started" block right after the quick-start snippet
  pointing readers at the tutorial notebook, the web app, and the
  reference docs below.

## [0.3.1] — 2026-05-20

### Fixed (resource mining — silent attribute override)

- **`resource_attribute="org:role"` and `resource_attribute="org:resource"`
  produced identical component vocabularies on logs that carried both
  XES attributes.** Root cause was an enum-aliasing collapse in
  `pm4py_ucm.algo.discovery.resources.algorithm.Variants`: both
  `ACTIVITY_ATTRIBUTE` and `ROLE_THEN_RESOURCE` had the same value
  (the `activity_attribute` module), so `enum.Enum` silently made the
  second an alias for the first. The guard
  `if variant is Variants.ROLE_THEN_RESOURCE` then fired on *every*
  call to `apply()` / `distinct_components()` and injected the
  role-first `attribute_priority = ["org:role", "org:resource",
  "org:group"]` list — which overrode the user's
  `attribute="org:resource"` because the priority list takes
  precedence in the underlying variant.

  Fix: give the two `Variants` members distinct string values and
  resolve to the backend module via a separate
  `_VARIANT_BACKENDS` lookup table. The variant identity check
  in `apply()` / `distinct_components()` now works correctly,
  so the role-first priority is only injected when the caller
  explicitly asks for the `ROLE_THEN_RESOURCE` variant.

  Three regression tests in `tests/test_resources.py` lock in the
  fix: same log, two attributes, distinct vocabularies; distinct
  activity bindings; and the enum members are now distinct
  identities. Visible effect: on `ClaimsPaymentLog.zip`,
  `resource_attribute="org:resource"` now produces 58 components
  vs `"org:role"`'s 10 (previously both produced 10).

## [0.3.0] — 2026-05-20

### Added (decomposition)

- **`on_alternative` boundary rule.** Each branch of an `×` (XOR) or
  `∨` (OR) operator becomes its own plug-in map (symmetric to
  `on_parallel`). The OR-fork / OR-join stays on the parent map; the
  alternative bodies move into per-branch plug-ins. Included in
  `AUTO_DEFAULTS` and `AGGRESSIVE_DEFAULTS` as `True`. Exposed in the
  web app's Decomposition - advanced expander as a checkbox.

### Changed (decomposition)

- **Cap-induced cuts under `×` / `∨` use the same first-to-last
  naming recipe as parallel branches** instead of the dull
  `"sub <first-label>"` fallback. Stub names now read e.g.
  `"alpha to delta"` rather than `"sub alpha"`.

### Fixed (decomposition)

- **Loop at the *root* of the tree is now extracted under `on_loop`.**
  When the outermost operator of the input tree is `*` and `on_loop`
  is enabled, the tree is wrapped in a synthetic single-child
  sequence so the loop becomes a cut candidate. The root map gets a
  single stub pointing to the loop plug-in (instead of having the
  full loop machinery — OrFork / OrJoin / body — drawn inline, which
  was the prior behaviour). When `on_loop` is off, behaviour is
  unchanged (the loop renders inline).

### Notes

- Bumped to a **minor version** (0.2.x → 0.3.0) because the
  decomposition `auto` / `aggressive` presets now extract XOR/OR
  branches by default — output of `discover_ucm_inductive(log,
  decomposition="auto")` on logs with alternative paths will differ
  from earlier releases (more, smaller plug-in maps). The `"off"`
  path is unchanged and byte-stable with all prior releases.

## [0.2.1] — 2026-05-17

### Added (web v1.5)

- **Bundled sample logs.** A new *Sample log* tab in the upload area
  lets users pick a pre-bundled XES (zipped) without having to find
  their own event log. Two ship out of the box
  (`IssueTrackerSyntheticLog.zip`, `ClaimsPaymentLog.zip`); drop more
  files into `web/samples/` to extend the list — they're picked up
  automatically on next start.
- **ZIP archives are first-class inputs.** The file uploader accepts
  `.zip` alongside `.xes` / `.xes.gz` / `.csv`. The miner extracts
  the first `.xes` / `.xes.gz` entry inside, with zip-slip protection
  (entries with `..` or absolute paths are rejected).
- **Per-phase mining progress.** A multi-step `st.status` panel
  reports the current phase (*Reading CSV* → *Formatting events* →
  *Discovering process tree* → *Converting to UCM* → *Writing
  .jucm*), so a 100k+ event log no longer looks hung during the
  multi-minute inductive-miner step.

### Changed (hardening for public deployment)

- **`.streamlit/config.toml`** caps `maxUploadSize` at 75 MB and turns
  off Streamlit's usage telemetry.
- **Pillow's decompression-bomb guard** is now raised to 1 billion
  pixels (was disabled) — keeps protection while still permitting
  realistic mined UCMs.
- **Download filenames are sanitised** to `[A-Za-z0-9._-]`.
- **Mining failures** surface a clean one-line error inline plus an
  expandable *Show technical details* panel, instead of dumping a
  raw traceback to the page.
- **CSV reads use `low_memory=False`** so columns with mid-file dtype
  changes no longer trigger `DtypeWarning` or downstream type
  confusion (root cause of an earlier "import hangs" report).

### Fixed (web bugs)

- **Notation switch no longer flashes "Mining UCM..."** The
  `st.status` panel was created unconditionally around the cached
  `_mine` call and rendered briefly even on instant cache hits.
  An arg-fingerprint check now detects guaranteed cache hits before
  the call and skips the status panel entirely; only genuine
  cache misses surface a status panel / spinner.
- **Role / Resource column selectors no longer reset unexpectedly.**
  The per-rerun "defensive" `_seed_csv_selectors(only_invalid=True)`
  pass was replaced by a strict per-file-hash seeding gate — the
  CSV section seeds the selectors exactly once per uploaded file
  and never overwrites them afterwards. A safety net reseeds an
  individual key only if its stored value is no longer a valid
  option for the current file.
- **Decomposition Apply no longer requires re-confirming the CSV
  column mapping.** Once a column mapping has been applied, pending
  edits to the selectors show a warning + remine button but do not
  block other settings from triggering a remine — mining continues
  against the last-applied column mapping.
- **"Apply column mapping" now reliably starts mining.** The bug
  where the post-click rerun looped back to the *Click Apply…*
  prompt (because `st.file_uploader` returns the same UploadedFile
  on every rerun, and the unconditional reset in the
  `if uploaded is not None:` block fired afterward) is fixed by
  hashing the bytes and only resetting state on a genuinely new
  file.

### Added (inductive miner)

- **Noise-threshold slider** in the sidebar exposes the IMf
  (Inductive Miner — infrequent) threshold. Default 0.2 (the common
  practical default in PM4Py tutorials), range 0.0 – 1.0. The web
  layer pre-mines the process tree with the chosen threshold and
  hands it to `discover_ucm_inductive` via `parameters["process_tree"]`
  — no changes to the package's public API.

### Changed (UX)

- **Updated app caption** to mention CSV alongside XES and the
  sample-log option: "Mine a Use Case Map model from an XES or CSV
  event log and export it to jUCMNav, or to PNG files with BPMN or
  UCM views. Choose an existing log or upload your own."

## [0.2.0] — 2026-05-17

### Added (web front-end)

- **Streamlit web interface** in `web/`. Upload an XES (`.xes` /
  `.xes.gz`) or CSV event log, tune the inductive miner / decomposition /
  performer settings interactively, preview the mined UCM in either UCM
  or BPMN notation, and download the rendered PNG plus the `.jucm` file.
  Mining and rendering are cached separately so toggling notation
  re-renders without re-mining; decomposition advanced overrides and CSV
  column mappings are buffered behind explicit "Apply" buttons so the
  user can stage multiple changes before triggering a remine. Ships with
  Streamlit Community Cloud deployment files (`web/requirements.txt`,
  `web/packages.txt`). See [`web/README.md`](web/README.md) for the full
  walkthrough.

### Changed (UCM-only PNG polish)

- **Thicker UCM paths and contours.** Path penwidth raised from
  graphviz's default `1.0` to `2.6` for the UCM style only — matches
  jUCMNav's heavier line weight and reads more clearly through the
  responsibility-marker squares. Component-cluster border raised to
  `3.0` pt for actors / `2.2` pt otherwise; stub diamond contour
  raised to `2.5` pt. BPMN style keeps the lighter defaults.
- **Bold responsibility and stub labels.** UCM-style `RespRef` and
  `Stub` names render with graphviz HTML `<B>…</B>` labels so they
  stand out from path-line decorations. BPMN style unchanged.
- **Component-reference label sizes tuned.** Bold (`Helvetica-Bold`)
  cluster labels in both styles, sized at `DEFAULT_FONT_SIZE + 3`
  for UCM and `+4` for BPMN.

- **Thicker UCM paths.** Graph-level `penwidth` raised from
  graphviz's default `1.0` to `1.8` for the UCM style only —
  matches jUCMNav's heavier line weight and reads more clearly
  through the responsibility-marker squares. BPMN keeps the
  default 1.0 pt line.
- **Larger, bolder component labels in UCM.** Cluster label
  fontsize bumped from `DEFAULT_FONT_SIZE + 1` to
  `DEFAULT_FONT_SIZE + 5` for the UCM style only; Helvetica-Bold
  unchanged. BPMN keeps the more restrained `+1` pt.

### Fixed (UCM RespRef marker — continuous path)

- The UCM `RespRef` marker is now a small filled **black square
  node** rather than a graphviz `box`-arrowhead glyph. The previous
  approach (invisible point + `arrowhead=box` on incoming edges)
  left a visible white-space gap between the line and the marker
  because `splines=spline` routes around the (still-present) node
  bbox and graphviz places arrowheads with a small offset from
  the target. With a real square node and `arrowhead=none` on the
  edges that touch it, adjacent path segments now meet at the
  square's bbox boundary and the line reads as uninterrupted
  through the marker. The activity name still floats as an
  `xlabel`; BPMN style unchanged.

### Fixed (PNG arrow direction + DirectionArrow rendering)

- **`splines=curved` reverted to `splines=spline`**. The curved
  variant routed rank-back edges (e.g. the redo branch of a loop)
  with their arrowhead at the wrong end — the UCM `box` marker and
  BPMN normal arrowhead would land on the empty point upstream of
  the OR-join instead of on the OR-join itself. `splines=spline`
  (graphviz's b-spline routing around nodes) keeps direction
  consistent.
- **`DirectionArrow` nodes now render as edge-coloured pixels in
  PNG**, identical to `EmptyPoint`. When a `.jucm` produced by
  this exporter is re-imported, the two empty points before a
  loop's OR-join come back as `DirectionArrow` objects (per the
  exporter's promotion rule). Rendering them as the previous
  `rarrow` shape produced large duplicate arrow glyphs on top of
  the path lines, which already carry their own arrowheads.
  Edges into DirectionArrows also drop their arrowhead (matching
  the EmptyPoint treatment), so re-imported models look the same
  as the originals.

### Changed (UCM × marker + label placement)

- **PNG**: the × glyph that used to float above the path as plaintext
  has been replaced by a graphviz `box` arrowhead drawn at the end
  of every edge entering a RespRef. The marker now sits *on* the
  path line instead of as separate text floating above it. The
  RespRef node itself is invisible (`shape=point` with transparent
  colours); the activity name floats as an `xlabel`, both for
  bound and unbound RespRefs. BPMN style is unchanged.
- **PNG**: wider graphviz spacing (`nodesep` 0.40 → 0.75, `ranksep`
  0.55 → 1.00) so external (`xlabel`) names have room to breathe
  instead of overlapping adjacent paths and component boxes.
- **`.jucm`** label-placement heuristic is now bidirectional and
  more aggressive. For every unbound `RespRef` / `Stub`, the
  exporter counts neighbours in a tight column directly above
  *and* below the symbol (within ±80 px x and ±80 px y, up from
  the previous ±35 / ±60). The label is then placed on the
  quieter side: `deltaY=-55` for below (was -20), or `deltaY=+40`
  to push it further above when below is more crowded. Default
  (no override) only fires when both sides are clear.

### Changed (UCM colour + line crossing + arrow visibility)

- **Per-component colours in `.jucm`.** Each `<components>` definition
  now carries `lineColor`, `fillColor` and `filled="true"` attributes
  with the same hashed pastel palette the PNG visualizer uses —
  RGB-triplet format (`r,g,b` decimal) matching jUCMNav's
  convention. Example:
  `<components name="Claims Administrator" id="145" lineColor="0,64,128" fillColor="160,255,255" filled="true" contRefs="42"/>`.
  Colour is attached at the URN-level definition (not per
  ComponentRef) so every reference to the same actor inherits the
  same colour. The hash function moved to
  `pm4py_ucm.objects.ucm.util.component_colors.component_color()` and
  is shared between the exporter and the visualizer.
- **Path lines visually cross the × glyph** in PNG. Edges with a
  UCM-style `RespRef` target now also set `headclip=false`; edges
  with a `RespRef` source set `tailclip=false`. Both segments extend
  to the bbox centroid, so the two halves meet at the × instead of
  a few pixels away. `_BPMN_STYLES` unchanged.
- **Visible arrows into OR-joins / OR-forks** in PNG. The graph-level
  `arrowsize` raised from `0.7` to `1.0` (graphviz default) so
  arrowheads at the tiny OR-join dots stay legible, and an explicit
  `dir=forward` ensures back-edges (e.g. the redo branch of a loop)
  always draw their arrowhead at the *target* side even when
  graphviz routes the curve "backwards" in rank space.

### Changed (UCM PNG polish)

- **Per-component pastel colours.** Component-cluster fill and border
  are now chosen deterministically from a 12-entry professional
  pastel palette via MD5 hash of the component's name, so the same
  team gets the same colour across every map in one render and
  across runs. Actors keep the bold outline that distinguishes them
  but draw from the same hashed palette.
- **Bold component names** in the PNG (cluster labels switched to
  `Helvetica-Bold`). The `.jucm` is untouched — jUCMNav's own font
  settings stay in charge there.
- **Continuous path line through the × glyph.** UCM-style edges that
  terminate at a `RespRef` now drop their arrowhead, so the path
  reads as an unbroken line crossing the × marker rather than
  arrowing into a box and arrowing out again. BPMN style is
  unchanged (its boxed activities are valid flow destinations).
- **Smoother edges** via `splines=curved` on the graphviz top-level
  graph (was `splines=spline`). Produces softer bezier-style
  routing.

### Changed (UCM label placement)

- **PNG (UCM style)**: unbound `RespRef` and `Stub` elements now use
  graphviz's external `xlabel` for their name (with `forcelabels=true`
  on the graph) so the activity label floats next to the symbol
  rather than sitting on the path line. RespRefs/Stubs *inside* a
  ComponentRef cluster keep the compact inline label — the cluster
  already gives them clear space.
- **PNG (UCM style)**: component-cluster labels are pinned to the
  top-left (`labeljust=l, labelloc=t`) so the name stays away from
  path lines crossing through the middle of the rectangle.
- **`.jucm` exporter**: unbound `RespRef` and `Stub` labels get a
  positive `deltaY` (placing them below the symbol) when the model
  has a sibling element directly above — typically a parallel branch
  one row up. Bound elements and elements whose "above" region is
  clear keep the default `<label/>` so jUCMNav renders the name in
  its standard position above the symbol. ComponentRef labels are
  untouched: jUCMNav's default already places them at the top-left.

### Added

- **Hierarchical decomposition.** A new `decomposition=` keyword argument
  on `discover_ucm_inductive(...)` and `convert_to_ucm(...)` splits the
  result into a *root* UCM map plus *plug-in* (sub-)maps connected by
  UCM `Stub` nodes via the existing `PluginBinding` machinery (no model
  changes required). Three combinable boundary rules drive the split:
  - `on_root_sequence` — each top-level `->` child becomes a plug-in.
  - `on_parallel` — each `+` branch becomes a plug-in.
  - `on_loop` — each `*` operator's entire expansion becomes a plug-in.

  Layered safety parameters: `max_leaves_per_map` (hard cap on any
  single map's leaf count, recursively enforced), `min_leaves_to_decompose`
  (floor — small subtrees stay inlined), and `balance_ratio` (sibling
  share threshold — prevents a tiny child of a dominant sibling from
  being pulled into its own near-empty plug-in).

  Accepts `None` / `"off"` (default — single map, byte-stable with
  pre-change exports), `"auto"`, `"aggressive"`, or a dict that merges
  with the `"auto"` defaults. Unknown keys raise `ValueError`.
- **Stacked PNG rendering.** When a UCM contains multiple maps,
  `view_ucm(ucm)` and `save_vis_ucm(ucm, ...)` render every map
  vertically stacked into a single PNG — root map at the top, plug-in
  maps below in pre-order DFS, each panel carrying a title strip with
  its name and separated by a thin horizontal rule. The composite is
  produced via Pillow.
- **Map filter for visualisation.** Both visualisation entry points
  accept a `map="name"` kwarg to render exactly one map's panel — the
  existing single-map UX, scoped to a named plug-in.
- **Stub captions.** Bound stubs gain a small `→ <plug-in name>`
  external label in both the UCM and BPMN styles so the reader can
  follow each stub to its plug-in map.

### Changed

- `Pillow>=10` is now a runtime dependency (used for the stacked PNG
  composite). It is small and pure-Python.
- The process-tree converter's internal `_attach` now writes into an
  explicit `UCMmap` argument rather than the URN container's default
  map. The visible single-map behaviour is unchanged and byte-stable
  against pre-change exports (verified by a pinned `.jucm` fixture).
- **PNG background defaults to white** instead of transparent.
  Multi-map composites previously produced black-on-white panels when
  Pillow converted transparent regions to RGB. Pass
  `parameters={"bgcolor": "transparent"}` to the visualizer to opt
  back in; the composite now alpha-blends correctly in that case too.
- **Edge branch-condition labels are hidden by default** in the PNG
  visualizer. Synthetic conditions emitted by the process-tree
  converter (`redo`, `exit`, `branch0`…) carry no domain information
  for the reader and clutter the diagram. The `.jucm` export still
  carries them — jUCMNav users can rename or delete them there. Pass
  `parameters={"show_conditions": True}` to the visualizer to render
  them in the PNG.

### Fixed

- Plug-in maps now receive auto-layout coordinates in the exported
  `.jucm`. The graphviz layouter was previously called with a fixed
  `map_index=0`, leaving every plug-in map's nodes at the origin.
- `discover_ucm_inductive` now accepts a string path to an XES file
  (already advertised by the docstring); the path is materialised via
  `pm4py.read_xes` before being passed to the inductive miner and the
  resource miner.
- **ComponentRef propagation through Stubs.** When decomposition
  pushed every RespRef into plug-in maps, parent maps ended up with
  only Stubs and no ComponentRefs — jUCMNav then drew the root with
  no actor context. Each bound stub now surfaces its plug-in's
  components on its parent map (transitively, through nested stubs);
  when the plug-in uses exactly one component, the parent-side stub
  is drawn inside that component's rectangle.
- **Resource discovery is now on by default** in
  `discover_ucm_inductive`. When the log carries any of the standard
  XES "who" attributes (`org:resource` / `org:role` / `org:group`),
  components are generated even when the caller doesn't pass
  `resource_attribute` explicitly. Pass `resource_attribute=False` to
  opt out, or pass a specific attribute name to override the fallback
  list.
- **Wrapped labels rendered with single line spacing** in the PNG.
  The shared name-wrap helper joins lines with `\r\n` to match
  jUCMNav's encoding, but graphviz interprets `\r` and `\n` as two
  line breaks, double-spacing every wrapped label. The visualizer
  now normalises to `\n` before rendering.

### Changed (visualization)

- **6-word cap** on derived plug-in / stub names. Long
  ``first to last`` sequences are truncated to the first 6
  whitespace-separated words so stub captions stay readable.
- **No more ``→ <plugin-name>`` caption** under bound Stubs. The
  stub's own name is sufficient context; the arrow caption added
  clutter, especially in stacked multi-map PNGs.
- **Bold, slightly larger font for map names.** The stacked-PNG
  title strips load a bold TrueType variant and use 18pt (was
  16pt); cluster labels in multi-map single-Digraph mode use
  `Helvetica-Bold` at +3pt over the node-label size.
- **BPMN end point redesigned.** The previous styling was a thick-
  bordered black filled circle, visually identical to the start
  point. The end point is now a thick-bordered *white-filled*
  circle with a small black bullet in the centre — the BPMN
  Terminate End Event look.
- **BPMN stub gains the ``⊞`` decomposition marker** below the
  name, matching the BPMN sub-process convention. The UCM style
  continues to rely on the diamond shape alone.

## [0.1.0] — 2026-05-13

Initial public release.

### Added

- **Object model** mirroring the jUCMNav metamodel — `UCM` container with
  `Responsibility`, `ComponentElement`, `UCMmap`, the full `PathNode`
  hierarchy (`StartPoint`, `EndPoint`, `RespRef`, `OrFork`, `OrJoin`,
  `AndFork`, `AndJoin`, `Stub`, `WaitingPlace`, `Timer`, `Connect`,
  `DirectionArrow`, `FailurePoint`, `Anything`, `EmptyPoint`),
  `NodeConnection`, `ComponentRef`, `PluginBinding` (with `InBinding` /
  `OutBinding`), and a `Condition` value-object.
- **Process-tree → UCM converter** producing standard UCM shapes for
  sequence, XOR, parallel, and loop operators, followed by an empty-point
  simplification pass.
- **jUCMNav `.jucm` exporter and importer** — XMI 2.0 emit/parse with
  byte-stable round-trip against jUCMNav's own output, including
  bidirectional `respRefs` / `contRefs` back-references, anonymous
  `NodeConnection` XPath fragments, and full plug-in binding fidelity
  (`parentStub`, `inBindings`, `outBindings`).
- **Inductive UCM discovery** — `discover_ucm_inductive(log)` mines a
  UCM from an event log end-to-end.
- **Resource mining** — discovers `{activity: performer}` from an event
  log's `org:resource` / `org:role` / `org:group` attributes; binds
  responsibilities to component definitions both semantically
  (`Responsibility.performer`) and visually (`RespRef.cont_ref →
  ComponentRef`). Configurable aggregation (`mode`, `first`, `unbound`,
  `all`) and attribute priority.
- **Component vocabulary discovery** — separately surfaces every actor
  seen in the log, so URN-level component definitions exist for actors
  with no per-activity majority binding.
- **Swim-lane layout** — each top-level component gets an exclusive
  horizontal Y-band; nested children inhabit sub-bands of their parent's
  band. Non-overlap and containment are geometric guarantees, not
  constraint-satisfaction problems.
- **Two layout engines** — a built-in Sugiyama-style layouter and a
  graphviz-based layouter that uses the same engine as the PNG
  rendering, so `.jucm` files lay out in jUCMNav the way they look in
  the PNG. Graphviz-based is the default; falls back transparently when
  the graphviz binary is unavailable.
- **Two PNG styles** — `style="ucm"` (filled circle starts, perpendicular
  bar ends, × responsibilities, bars for AND-fork/join, dots for
  OR-fork/join, diamonds reserved for stubs) and `style="bpmn"`
  (activity boxes, gateway diamonds with `X`/`+`, thick-border end
  events).
- **Multi-line label rendering** in `.jucm` exports via `wrap_name()`,
  preserved as unbroken logical names on import.
- **Routing empty points** inserted around forks and joins for smoother
  edges and more layout flexibility (idempotent).
- **High-level API** — `read_ucm`, `write_ucm`, `discover_ucm_inductive`,
  `convert_to_ucm`, `view_ucm`, `save_vis_ucm`, `discover_components`,
  `bind_performers`.
- **Demo** — synthetic 1000-event issue-tracker XES log plus a one-shot
  `mine_and_export.py` script that runs the full pipeline.
- **Test suite** — 108 tests across object model, conversion, export /
  import, visualization, layout, graphviz layout, resources, name
  wrapping, routing points, and stub bindings. Three tests skip
  gracefully when the graphviz binary is unavailable.

### Performance

- O(1) membership checks in `UCMmap` (parallel `set`s next to ordered
  lists) and a linear-pass `simplify_empty_points` eliminate quadratic
  hot spots; the full NASA Java-instrumentation pipeline (78,772 events
  / 2,616 distinct activities) drops from 6.8s to 1.0s end-to-end.

### Notes

This release was developed across four engineering sessions; see
`project-history.md` (if shipped separately) for the development arc
and design decisions in retrospect.

[0.3.2]: https://github.com/ProcessMining-uOttawa/pm4py-ucm/releases/tag/v0.3.2
[0.3.1]: https://github.com/ProcessMining-uOttawa/pm4py-ucm/releases/tag/v0.3.1
[0.3.0]: https://github.com/ProcessMining-uOttawa/pm4py-ucm/releases/tag/v0.3.0
[0.2.1]: https://github.com/ProcessMining-uOttawa/pm4py-ucm/releases/tag/v0.2.1
[0.2.0]: https://github.com/ProcessMining-uOttawa/pm4py-ucm/releases/tag/v0.2.0
[0.1.0]: https://github.com/ProcessMining-uOttawa/pm4py-ucm/releases/tag/v0.1.0
