# MCP server — design, and what is built

**Status:** stages 1, 1.5, 2 and 3 of §15 are built (`pm4py_ucm/mcp/`), and in
no release yet. The trial with users is still to do, and stages 4 and 5 are
design. Issue
[#164](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/164),
written 2026-12-23 and revised four times: the same day, after a review by
Codex; on 2026-12-24, after a second one, of stage 1 and of this plan (§16);
and twice on 2026-12-25, to help people find improvements (§5), then after a
third review and a research note by Codex (§17). Three papers were read on
2026-12-30 (§12, §19). To try it, see
[Using what is built](#using-what-is-built).

This document describes what is built, and why. **What is planned, and when it
is done, is in the issues**: [#380](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/380) (stop long work,
bound time and memory),
[#381](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/381) (what the server
may write), [#382](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/382) (names in
labels, and numbers),
[#385](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/385) (small local
models, then the trial), and on their own
[#383](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/383) (Python API),
[#384](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/384) (a page without an
assistant), [#386](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/386)
(command line) and
[#387](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/387) (decision record).

Related documents: [`sessions.md`](sessions.md) (the project document this
design reuses), [`code_export.md`](code_export.md) (the Python export),
[`privacy.md`](privacy.md), [`ai_insights.md`](ai_insights.md) (the rule that
a language model never sources a number), [`deployment.md`](deployment.md).

## Using what is built

**The server is experimental**: its tools and answers may change until the
first supported release (§15). It is in no release yet: 0.10.3 on PyPI does
not have it. From a checkout of the repository, with Python 3.11 or later, in an environment of its own:

```bash
python -m pip install ".[mcp]"
pm4py-ucm-mcp --workdir C:/Users/me/process-mining --allow export
```

The assistant starts the command itself, so give the full path of the one in
that environment (`Scripts\pm4py-ucm-mcp.exe` on Windows, `bin/pm4py-ucm-mcp`
elsewhere). In a client that reads an `mcpServers` list:

```json
{
  "mcpServers": {
    "pm4py-ucm": {
      "command": "C:/path/to/environment/Scripts/pm4py-ucm-mcp.exe",
      "args": ["--workdir", "C:/Users/me/process-mining",
               "--allow", "export"]
    }
  }
}
```

**Without `--allow`, the server writes no file.** It answers, and shows
pictures in clients that can display them. Leave the option out if that is all
you need.

Put a log in that folder, or name its folder with `--read`, then ask for
example:

- *"Open ClaimsPaymentLog.zip and tell me where the time goes. Why do cases
  wait there?"*
- *"Find its scenarios, compare the third with the first, and make me a picture
  I can send."*
- *"Do the claims that loop take longer, at each level of complexity?"*
- *"Cases should end within 15 days. Of these two changes, which one brings more
  of them on time? Draw one that gains and one that does not."*
- *"We changed the approval on 15 December. Did it help, and did the wait move
  elsewhere?"*
- *"Whose work piles up, and since when?"*
- *"I edited the model in jUCMNav. Is the direct route for small claims still
  possible, and can anything be paid before it is approved?"*
- *"Save this as a project I can open in the web app, with a Python script."*

| Tool | Returns |
|---|---|
| `open_log` | The project's handle, the log's size, the columns used, and whether mining may be slow. XES, CSV, Excel or Parquet, also gzipped or as the one log of a `.zip`. If a table's columns or the order of its dates are unclear, it lists them and asks |
| `open_project`, `save_project` | Opens or writes a project of the web app: the settings alone, or a bundle with the log. Settings the server does not use, and dashboards, are kept and named |
| `describe_log` | Activities, variants, performers' columns, case attributes, durations and data-quality notes |
| `get_settings`, `update_settings` | The settings of the web app: noise, filters, renaming, costs, calendar, clock, decomposition, privacy and so on. A change is accepted as a whole or not at all |
| `discover_model` | A model without scenarios: its size, its maps, the cases that fit it |
| `synthesize_scenarios`, `list_scenarios` | The scenarios, their cases and durations, and the cases in none; then all of them, by cases or by median duration, in pages, with their routes if asked |
| `compare_scenarios` | For two scenarios: cases, medians, cost per case, B minus A, the activities only one performs or repeats more, and the repetitions observed in the log |
| `scenario_coverage` | The share of the cases and of the model's elements that chosen scenarios cover, and the activities they never reach |
| `show_picture` | Shows the model or a comparison in the chat, drawn by PM4Py-UCM (clients with MCP Apps), and writes it as an SVG file if files are allowed |
| `find_hotspots` | Where waiting, work, cost, repetitions, volume and hand-over delays concentrate, one ranking for each. With a target, also where late cases pass the deadline |
| `explain_waiting` | For one wait: which usual reasons the log supports, which it does not, and what is left to ask |
| `compare_cohorts` | Two groups of cases (a scenario, an attribute's value, the cases that perform or repeat an activity, those started in a period), overall and within each value of another attribute |
| `estimate_change` | What a change you state would do to the cases: a wait capped, an activity faster, removed or done fewer times. Cases that become on time, gain less or nothing, and the time saved. A range until you confirm what the steps wait for. For all cases or a group |
| `compare_changes` | Two to six proposals, each alone and all together, on the same cases. Says which is ahead only when that is sure, and otherwise what to ask first |
| `export_change_picture` | An SVG page: a case that finishes earlier with the change and one that does not, step by step, with what holds the second |
| `export_decision_record` | For someone who approves a change: the comparison of one to six changes with what it rests on, as a page to read and as JSON. No case ID, and no text typed by a person unless the user allows it |
| `compare_periods` | Cases started before and after a date: durations, waits, work and activities that changed, those that did not, other kinds of cases, and whether things were already moving |
| `analyse_workload` | By day, week or month, and by role or activity: work arriving, done and waiting, whether what waits grows, and its peaks |
| `screen_automation` | For each activity: what speaks for and against studying its automation, and the questions the log cannot answer |
| `check_redesign` | Whether a `.jucm` edited in jUCMNav still allows the routes you require and none that you forbid, with a run that shows each failure |
| `export_files` | A new folder with `manifest.json` and what was asked for: `.jucm` (the default), BPMN 2.0, SVG, PNG, the Python script or the notebook. The pictures need Graphviz |
| `get_result`, `cancel_job` | Collects or stops slow work |

A new project starts with the settings the web app starts with. A large model
is therefore decomposed: a root map and smaller ones that fit its size. The
noise threshold is 0.2, so the model may leave some cases out, and the answers
count them.

| Option of the command | Effect |
|---|---|
| `--read FOLDER` | One more folder to read from |
| `--allow LEVEL` | What may be written. `analyse` (the default): nothing. `export`: the files you ask for. `export-log`: also a file that contains the log |
| `--write-to FOLDER` | Write there, and not in the working folder. It adds no folder to read from: for that, name it in `--read` too |
| `--protected` | Case IDs, performers, roles and text attributes become pseudonyms as soon as a log is opened, in answers and in files; numbers become ranges, other dates are left out, costs and event times stay (§11). No tool can switch it off |
| `--names FILE` | A table of the names of activities and columns that may be shown, and under which name (§11). With `--protected`, any other gets a number. No tool opens this file |
| `--list-names LOG FILE` | Starts no server: writes the names of a log to a new file, to fill in for `--names` |
| `--max-log-mb N` | The largest log accepted, once decompressed |

**Local does not mean private.** The log is read and computed on this
machine, but what the tools answer goes to the assistant's model provider. An
exported file can reach it too, if the assistant may read files. The server
leaves out case IDs, and nothing else: **the names of performers**, roles, the
values of case attributes, activity labels, the log's file name and the path of
an exported folder are kept as they are, and any of them can name someone
(§11). If that matters, start it with `--protected`, which hides performers,
roles and the text of attributes, and gives a number to the names of activities,
columns and logs. A file of approved names (`--names`) keeps the answers
readable.

### What it costs, and what it shows

An assistant reads the list of the tools and the instructions again at each of
its steps, so their length is paid many times in one conversation. A session on
the sepsis log (2026-12-27) used 6.5 million tokens in 32 requests, 97 % of
them context read again, half of it instructions. Most of these were the
assistant's own. This server's part was measured at 98,000 characters, and is
now 39,000:

- the forms of the answers are not listed (half of the total). The answers name
  their fields, and are sent as structured content as before;
- `update_settings` names the fields of the structured settings. Their whole
  forms come from `get_settings` with `formats`. What is given is checked as
  strictly as before;
- the titles and nulls that Pydantic writes are left out;
- each definition is written where it is used, without `$ref`. This costs 1 %
  more, and is for LM Studio: version 1.2.9 refuses each call that gives an
  argument described by a reference, with "Invalid URL" and before the server
  sees it. `open_log` with its columns was one of them.

`tests/test_mcp_lean.py` holds the total under 42,000 characters. The same
request on the same log then took 0.64 million tokens in 5 requests, 8 % of
them for this server by the assistant's own estimate.

In that session the assistant also drew its own BPMN diagram, although it had
exported the real one, and searched the web for the origin of the log.
`show_picture` now shows the picture computed here in the chat, in clients that
support MCP Apps. The picture travels in `_meta`, which the protocol does not
intend for the model. It is also written as an SVG file, whose path the
assistant gives, because the server cannot know whether a chat displays it.
The instructions ask the assistant to stay with the log, not to draw
diagrams, not to read exported files back, and not to do more than was asked.
They also ask it to write only the files the user names, a PNG only on
request, and not to read the log by other means.

The model is drawn as the web app draws it. A log that is opened gets the
overlay and the heat-map the app starts with, written in its project, so that
one emptied there stays empty. All the other figures show on pointing, and the
file has its legend under the picture. With `split_attribute`, each part is
mined, replayed and measured from the cases of its own value
(`compute.split_model`), as in the app.

`describe_log` also covers the columns no filter uses, such as the measurements
of events, and says when events of a case share a time, when times look
rounded, and when a column has one value for each sequence. **Of numbers it
only gives counts** (values, missing ones, distinct ones), because neither the
name nor the values of a column tell a measurement from a badge number. That
holds for the attributes of the cases too, codes of 0 and 1 included. The user
says which columns are measurements, with the setting `measurements`: the
column, its unit, and whether each case or each event counts once. It is that
very column: `reading` is not `case:reading` when the log has both. The answer
then gives three percentiles to two digits, for 20 cases or more, and how many
values were not numbers. When cases count, each gives the median of its own
values, so that one patient measured a thousand times does not decide. A cost is
no measurement: it has settings of its own. On a protected server the setting is
refused.

**What a picture can hold.** Names from the log are written as text, whatever
they contain. Before an SVG is written or sent, `exports.checked_svg` refuses
one with a program, a link to elsewhere, an instruction before the drawing, a
style of its own, or an element the renderers do not use, and the page in the
chat checks again. Pictures name the performers, as the answers and the files
do; with `--protected`, all of them have pseudonyms, and an activity whose name
was not approved has a number. The picture in `_meta` still goes to the assistant's
application, which may keep it.

The full schemas of the tools, with the forms of their answers, are in the
resource `pm4py-ucm://tools`.

**The columns of `open_log`.** Small models send a list of names that they made
up, and send it again when it is refused. The list of the tools therefore gives
no type for `columns`, so that the call reaches the server, although the full
schema says object or null. An object is checked as strictly as before, also
when it is sent as a text. Something else is ignored, with a note in the answer,
only if it cannot have meant other columns. It is refused, with what to send, if
it looks like a damaged object, names a column that would not be used, or if the
workbook has several worksheets.

*Case ID*, *Activity name* and *activity_name* are recognised since 0.10.4. When
one of them stands beside another name for the same thing, such as *Case*, the
server asks which one is meant. The web app keeps the one it chose before and
warns.

These are instructions, not barriers: a server cannot stop an assistant from
using its other tools. Turn off web search in the conversation to be sure.

## 1. What it is for

The Model Context Protocol (MCP) lets an AI assistant call a program's
functions. With a PM4Py-UCM server, a user can ask their own assistant to
mine a log, compare two scenarios and export the `.jucm`. **The library
computes every figure; the assistant chooses what to ask and explains the
answer.** The server itself calls no language model.

The question it should answer first:

> Which common route takes longer, what steps differ, and can I show the
> evidence to the process owner?

A generic miner can list frequent traces. PM4Py-UCM can group the different
orders of concurrent work into one scenario, show the choices in a model, and
hand a reviewer scenarios they can run in jUCMNav, without any assistant.

The question that comes right after it, and often before it, is about what to
do:

> Where should I look first, why is it slow there, and what would a change be
> worth?

The plan was revised on 2026-12-25 for this second question (§5, *From hot
spots to recommendations*).

Goals, in order:

1. **An analyst's assistant.** The common tasks of the web app, by
   conversation, on the user's own machine.
2. **Help in finding improvements.** Where time, money and effort go, what
   explains it, and what a change could bring, each with its evidence.
3. **Reproducible work.** Whatever the assistant concluded can be opened in
   the web app, or exported as a Python script.
4. **Reach.** People who work through an assistant can find PM4Py-UCM there.

Not goals:

- **General PM4Py features** (Petri nets, object-centric logs, alignments as
  such). Other servers cover them (§12), and a user can run both.
- **Deciding.** The server returns evidence, estimates and their limits. The
  assistant words a recommendation, and people decide.
- **Running code.** No tool executes Python or a shell command, and the
  exported script is written, never run.
- **A hosted service.** It is outside #164 (§10).

**The picture came before more tools.** The person who has to act on a
comparison, the process owner, often uses neither an assistant nor a modelling
tool. So stage 1.5 made a picture they can open in a browser (§5).

## 2. Decisions

Taken by the maintainer on 2026-12-23:

| Question | Decision |
|---|---|
| What is an MCP session? | A PM4Py-UCM **project**: the document the web app saves and opens |
| Is `export_python` in the first version? | Yes, in the first release; the demonstration before it (§15) does without |
| Is a hosted (HTTP) version in scope? | No, local only |
| Are performer names shown to the assistant? | Yes, unless the server is started with `--protected` (2026-12-27; hidden by default before) |
| May the server write files? | Not unless the user allows it when starting it: `--allow` (2026-12-27) |
| What comes after the demonstration? | A picture for the process owner, a way to browse the scenarios, and a trial with a few people. Then the first supported release (2026-12-24) |
| How are models drawn and exported? | Decomposed by default, as the web app starts; pictures in BPMN by default (2026-12-24) |
| May a shared picture name performers? | Yes, as in the web app: a log that must not name people is anonymised before it is opened (2026-12-25) |
| Are improvements in scope? | Yes. Hot spots and the reasons for waiting join the first release; estimates of a change follow (2026-12-25) |
| Is all the project code moved before anything else? | No. A thin demonstration comes first, and code moves as each feature needs it (after Codex's review of this document) |

## 3. The session is a project

The public API is not a good set of tools as it stands. It has 65 public
functions, and most take an in-memory log, tree or model, or an open-ended
`parameters` dictionary. An assistant cannot pass the first and guesses at
the second.

A project already solves this. It is a log reference plus 44 named settings
(`web/sessions/registry.py`), and everything else is recomputed from them.
So the tools do two kinds of thing:

- **change the settings** of a project;
- **ask for a result**, computed from the current settings and kept under its
  own ID (§7).

What this gives:

- **One vocabulary** for the web app, the exported script and the assistant.
- **Hand-over in both directions.** A project saved by the assistant opens in
  the web app, and the assistant can open one the user prepared there.
- **`export_python` with little new code**, because the exporter already
  works from a project.
- **Short conversations.** The assistant changes one setting instead of
  restating a whole call.

The alternative was one stateless tool per API function. It needs no
refactoring, but it has none of these properties.

## 4. The library must own the project code

**Done**, but for the computation of families and dashboards, which stays in
the app until a tool needs it. The rest of this section is the reasoning.

The wheel ships `pm4py_ucm*` only. The project format, log reading, the
filters and the Python export were under `web/`, so an installed server could
not reach them. Copying them would add one more implementation to hold
together; the parity corpus (`tests/test_parity.py`) exists because the
present ones have drifted apart before.

They moved into a package `pm4py_ucm.project`, which the web app then uses too.
**Each part moved when a feature needed it**, so that a result was visible
before the large refactoring:

| New module | Comes from | Work | Needed by (§15) |
|---|---|---|---|
| `schema`, `migrate` | `web/sessions/` | Moved | Demonstration (done) |
| `logs` | `ucm_app/logio.py`, `ucm_app/tables.py`, parts of `logdata.py` | Moved, as `logs` (XES) and `tables` (CSV, Excel, Parquet). The app keeps its caching and its column selectors | XES for the demonstration, tables for the first release (done) |
| `registry` | `web/sessions/registry.py` | Split (below) | First release (done) |
| `bundle`, `io`, `codegen`, `privacy`, `dashboards` | `web/sessions/` | Moved. None imports Streamlit | First release (done) |
| `filters` | `_apply_log_filters` and its helpers in `ucm_app/logdata.py` | Moved, with the resolution of costs in `costing` | First release (done) |
| `compute` | the bodies of `_mine` and similar in `ucm_app/mining.py` | Written for the server: the log analysed, the tree, the model, the scenarios. The app does not call it yet; the parity corpus holds the two together | First release (done); families and dashboards later |

`discover_scenarios` needs no extraction: it is public, and returns both the
model and the assignment of cases to scenarios.

**Unsupported settings are never ignored in silence.** Every setting that
changes the analysed log or the model is applied. Those of features the server
does not have, such as families, are kept in the project, and `open_project`
names them. A setting with an invalid value is refused. A filter silently
dropped would give a wrong answer that looks right.

**Caching stays with the caller.** The app keeps thin `@st.cache_data`
wrappers around the moved functions, with the cache keys they have today.

**The registry is split.** A `Param` now describes both a setting and the
Streamlit widget that edits it. The library keeps the setting (id, category,
default, export, and the additions of §6). A table in `web/sessions` keeps the
widget key, the `bind` and the conversions, by setting id. A test requires
the two to cover the same ids.

**Compatibility.** `web/sessions` keeps re-exporting the moved names, so the
app and the many tests that import from it keep working. The project file
does not change: same format, same schema version.

`pm4py_ucm.project` is a documented submodule. It is not added to the
top-level `__all__`, which stays the API for analysis.

The exported script still inlines its own `read_log` and `apply_log_filters`.
It could call the library instead, which would remove a copy, but the script
would then need a newer library. That is a separate decision (§15).

## 5. Tools

Few tools, each matching something a user would ask for. A tool that computes
returns a result ID (§7).

The tools marked *later* are design. The others are built.

| Tool | What it does | Stage |
|---|---|---|
| `open_log` | Reads a log, starts a project, returns its handle, its profile and the cost screen. If a table's columns are unclear, returns the candidates instead of guessing | demonstration |
| `synthesize_scenarios` | The scenarios, their share of cases, their durations and conditions | demonstration |
| `compare_scenarios` | What differs between two: steps, cases, durations | demonstration |
| `list_scenarios` | The scenarios of a result, sorted by cases or by median duration, filtered and in pages, without mining again | 1.5 |
| `export_files` | Writes the files of one result: `.jucm`; the comparison picture (SVG) from stage 1.5; from the first release also BPMN 2.0, PNG, the Python script and the notebook | demonstration |
| `open_project`, `save_project` | Opens or writes a settings file or a bundle | first release |
| `describe_log` | Activities, variants, attributes, data-quality notes | first release |
| `get_settings`, `update_settings` | Reads or changes the settings | first release |
| `discover_model` | Mines the model without scenarios; its size, fit and main figures | first release |
| `scenario_coverage` | What chosen scenarios cover of the model | first release |
| `find_hotspots` | Where time, cost, rework and volume concentrate: activities, waits between two activities, hand-overs and components, ranked | first release |
| `explain_waiting` | For one wait: which of the usual reasons the log supports, and which it does not | first release |
| `get_result`, `cancel_job` | Collects or stops slow work (§8) | first release |
| `suggest_split`, `mine_family` | Attributes worth splitting on; a model per value, with the HTML report | later |
| `compare_cohorts` | Whether a gap between two groups of cases, such as two scenarios or the cases with and without a loop, persists within each value of an attribute (below) | first release |
| `estimate_change` | For one stated change: the cases that would finish on time, those that gain less or nothing, and the time or cost saved, with its assumptions | improve |
| `compare_changes` | Several proposals on the same cases, and what decides between them | improve |
| `export_change_picture` | A case that gains and one that does not, before and after, as a page to share | improve |
| `export_decision_record` | The record of a comparison of changes: evidence, assumptions and limits in one file (#387, milestone A) | improve |
| `compare_periods` | The same figures before and after a date | improve |
| `check_redesign` | Whether a changed model still allows the scenarios its owner requires, and allows none of those they forbid | improve |
| `screen_automation` | Activities with the traits that make automation worth studying, and those that speak against it | improve |
| `analyse_workload` | Work arriving, waiting and in progress over time, by role | improve |
| `analyse_handover` | The hand-over of work between performers, in detail; the slowest ones are already in `find_hotspots` | later |
| `suggest_dashboards`, `export_dashboards` | Proposed dashboards and their HTML file | later |

### What a comparison returns

Each kind of evidence is separate, with its own unit and denominator:

| Question | Source | Stated with it |
|---|---|---|
| How common? | The cases assigned to each scenario | Cases eligible, assigned, unassigned, and in scenarios not shown. The total they are a share of |
| How long? | `case_durations`, grouped by scenario inside the server | Median and number of valid cases for each; the difference, B minus A, in seconds. A case without times is *unavailable*, not zero |
| What differs? | `traverse_all` and `compare` on the same model | Steps only in A, only in B, in both; replay problems; loop limits |
| How much of the model? | Coverage | Named *share of model elements*, never mixed with the share of cases |
| What did it cost? | The project's cost columns or model | Currency, and the cases without a price |

**A difference is not a cause.** On the claims sample, scenario 3 performs two
activities that scenario 1 lacks, *Amend Assessment* and *Request Customer
Info*, yet its median duration is shorter: 15.1 days against 15.9 (§13). The tool descriptions tell the assistant not to
present an extra step as the reason for a delay, nor to multiply a median
difference into savings.

**Repetition, in the model and in the log.** Stage 1 says how often a scenario
repeats a step *when it is run*, where a loop stops at its limit. How often
the cases really repeated it is another figure, counted in the log. It is
returned under another name, and the two are never merged.

### Browsing the scenarios

The answer of `synthesize_scenarios` lists the most frequent scenarios. On the
claims sample, the one with the longest median is sixteenth, with 8 cases
(§13), so "which route is the slowest?" cannot be answered from that list.
`list_scenarios` takes a result ID, an order (cases or median duration), a
minimum number of cases and a page. It reads the stored result, so the names
and figures are those already given; a comparison's ID works too. It always returns the number of cases
beside a duration: a median over 8 cases is weak evidence, and the tool's
description says so. A scenario is marked as *weak evidence* when its median is over fewer
than 10 cases, or over less than half of its cases, and `min_measured_cases`
leaves such scenarios out. Those without a duration come last; ties keep the
order by cases.

### The comparison picture

`export_files` gains one argument, `files`: a list such as `["svg", "jucm"]`.
Without it, the call does what it does today. One list is easier for an
assistant to fill in correctly than a format, a notation and a view that must
agree. The picture needs a comparison; for another result, the error says to
call `compare_scenarios`. The answer gives the path of the file, never its
markup.

It is one self-contained SVG file, in the style of BPMN, that must be
understood without the conversation. It is a picture: someone who has to edit
or exchange a BPMN model needs the BPMN 2.0 export, which comes with the first
release.


| Part | Content |
|---|---|
| Heading | The question in words, and the names of A and B |
| Figures | For A and B: cases, share of eligible cases, cases with a duration, median. B minus A, and which one took longer |
| Where they differ | In words, map by map |
| Maps | The model **decomposed by default**: the root map, then the maps with a difference, then the others. Each has a number, which the sub-process that stands for it repeats with the number of differences inside |
| On pointing | At a step, a path, a choice, a sub-process or a role: the web app's hover text, for the cases of A, those of B and the whole log |
| On clicking | A sub-process goes to its map, and the end point of a map goes back up, as in the web app. The list of where they differ leads to each map |
| Legend | A, B, both, neither: by colour and by a badge or line pattern, readable in greyscale and colour-deficiency safe |
| What is left out | Cases in no scenario, cases in other scenarios, steps repeated a different number of times, loop limit, incomplete runs |
| Reading | Durations are observed; the highlighted path is a run of the model; a difference is not a cause |

**Why decomposed.** On the claims sample, a flat map is about seven times
wider than tall and cannot be read on a page. Decomposed, the same model is
a root map and five smaller ones, and every difference between scenarios 3
and 1 is on the root map. The scenarios and figures are the same (tested).
A small model stays on one map.

It is built in the library, `algo.scenario_picture`, so that the web
app can offer the same file. The web app's own comparison drawing was tried
first and lacked four things:

- **Colours.** The purple of *both* is close to that of two lanes, and a
  sub-process that neither scenario runs is filled with a green close to that
  of *only A*. Here lanes and sub-processes are neutral, and only the
  differences have a colour.
- **Loop controls.** Steps named `decrement_Loop_...` were drawn. They exist to
  run the scenarios and mean nothing to a process owner. They are left out by
  what they are, not by their name: a real activity called *decrement stock*
  stays. The guard of a loop goes too, unless a run took its bypass. The paths
  around them are joined.
- **Links between maps.** The app's page moves its panels when a link is
  clicked. In this file the links are plain ones to a map lower or higher on
  the page, which any browser follows, and its Back button undoes.
- **Context.** Heading, figures, legend and limits.

**Marks come from the complete runs.** The answer of `compare_scenarios` lists
at most 40 steps a side; the picture marks every one, and the manifest lists
them all, map by map (`differences_by_map`). Steps are counted apart from
paths: a map where only the path differs says so. If a run was incomplete, its
consequences are marked *only A?*, its repetitions *or more*, and a warning
explains it. An activity that the other scenario performs at another place is
marked *only A, at this place*, so that nobody reads that it is skipped.

**Marks and figures say different things.** A mark says what one run of the
model does, and a run repeats a loop at most a set number of times. The hover
text says what the cases of the log did: in scenario 3 of the claims sample,
*Amend Assessment* was performed 525 times in 402 of its 523 cases. It
comes from `algo.scenario_figures`, which computes the app's figures on a part of the
cases. Where the replay shows that a scenario's cases never pass, the text says
so instead of giving the figures of that activity elsewhere. This detail is
lost where an SVG is only an image, as in a slide or on paper; the marks, the
words and the main figures are on the page itself.

**Graphviz is needed** for this file only. `open_log` says whether it is
there. Without it, the comparison and the `.jucm` still work, and the error
says how to install it. If both files were asked for, neither is written, and
the error says how to ask for the `.jucm` alone.

**Self-contained.** No script, event handler, `foreignObject`, outside
reference or file path; labels are escaped. No case ID and no name of the
log's file. Activity labels, roles and performers are there, as in the app: a
log that must not name people is anonymised before it is opened, and the
answer says that these can identify someone (§11).

**`compare_cohorts`** answers the natural next question: does the gap persist
by claim type? The two groups of cases stay fixed and are compared within each
value. Mining again per value would change what A and B mean; that is a model
family, a different analysis. It is
`pm4py_ucm.algo.cohorts`; the web app does not show it yet.

### From hot spots to recommendations

Fourteen questions a manager or an analyst could ask, and what each needs. The
answers marked ● were worked out on the claims sample on 2026-12-25: rough
figures, on a log that looks simulated. They show what kind of answer is
useful, and no more. Those of questions 1, 2 and 3 are now the server's own; the
others come from a throwaway script. The rest have no worked answer.

| # | Question | What a useful answer looks like | Needs |
|---|---|---|---|
| 1 | Where does the time go? | ● 88 % of the recorded time is waiting. 59 % of that is between *Approve Funding* and *Prepare for Funding*, 13 days at the median | `find_hotspots` |
| 2 | Why do cases wait there? | ● The wait grows with the number of cases already in front of the step, almost in step with it: the log supports a lack of capacity. Performers, batches and the type of case do not explain it. Working hours cannot be judged without a calendar. (The throwaway script had not looked at the queue, and suggested a holding rule instead) | `explain_waiting` |
| 3 | Where does the money go? | ● *Approve Claim*, 24 % of the recorded cost | `find_hotspots`, with costs |
| 4 | Who is overloaded, and when? | ● The work waiting for the Funding Officers grows from 16 to more than 400 pieces in six months, while about as much is done each week as arrives | `analyse_workload` |
| 5 | Should this rework loop go? | ● 31 % of the cases take it, yet their median duration is that of the others (15.8 and 15.9 days). Removing it may save effort; the log does not suggest shorter claims | `compare_cohorts` |
| 6 | What if that wait never exceeded two days? | ● The median of the funded claims goes from 15.1 to between 4.0 and 15.1 days. It is 4.0 only if every later step needed this one and would move up with it, which nobody has confirmed. It is not 11 days saved on each claim | `estimate_change` |
| 7 | What could be automated? | ● *Verify Claim* is frequent, short (about 30 seconds) and never repeated: a candidate by its traits, with almost nothing to gain in time | `screen_automation` |
| 8 | Do complex cases need a route of their own? | ● Approval takes about two hours at each complexity level, and costs 72 a claim at the high one against 50 at the low one | `compare_cohorts`, with costs |
| 9 | Can these two approvals be merged? | ● One person already does both in 19 % of the funded claims: a saving, or a breach of the separation of duties, which the log cannot tell | The authorisation check of the library, extended to *not the same person* |
| 10 | Which product first? | ● Pet claims are the slowest (18.8 days), but there are 89 of them; the wait of question 1 affects far more cases | `compare_cohorts`, then families |
| 11 | Which cases will miss the target? | Where most late cases are when the deadline passes | `find_hotspots` with a target; a prediction is not planned |
| 12 | Did the change work? | The wait fell, and did not move to the next step | `compare_periods` |
| 13 | We can speed up one step. Would more cases finish on time? | How many cross the deadline, how many gain without crossing it, how many gain nothing because another step holds them, and one example of each | `estimate_change` with a target |
| 14 | What must the new process keep? | The rare route that its owner requires is still possible, and paying before the approval still is not | `check_redesign` |

Questions 5 and 7 are the reason for the rules below: the advice that comes
to mind first would be wrong, or worth little.

**Three kinds of statement, kept apart.** Every answer of these tools labels
what it returns:

1. *Observed*: counted or measured in the log, with the cases it covers.
2. *Estimated*: computed from an assumption, which is stated beside it.
3. *To check*: what the log cannot tell, as questions for the people who do
   the work.

This is the rule of [`ai_insights.md`](ai_insights.md) §2: figures come from
the library only, and an explanation is a hypothesis until someone confirms
it. The tools never return the word *recommendation*. The assistant words one,
and the tool descriptions ask it to give all three parts.

**`find_hotspots`.** One ranked list for each measure, never a combined score:
a day and a dollar have no common unit, and weights would hide a judgement.

- Measures: total and median waiting, total service time, cost, repetitions,
  volume. Each with its share of the total and the number of cases.
- Totals rank, since a long wait in few cases matters less than a moderate one
  in all. The median and the 90th percentile are beside them.
- Definitions are those of [`metrics.md`](metrics.md). Waits between
  concurrent activities overlap, so their sum is not the time that a case
  lasts, and the answer says so.
- A measure that the log cannot give (no start times, no costs, no resources)
  is named as missing, with what it would take.
- Each place has the ID of its element, so that it can be shown on a map.
- A wait is between two steps that follow each other in the log. That does not
  show that the second needed the first, and the answer says so.
- For repetitions, the cases that repeat an activity are counted apart from all
  those that perform it.

**`explain_waiting`.** For one wait, a list of reasons and what the log says
for or against each:

| Reason | What is looked at |
|---|---|
| Calendar | The part of the wait outside working hours, when the project has a calendar |
| Batches | Many starts close together after long gaps; starts on certain days or hours |
| Capacity | Waits that grow with the open work in front of the step |
| One performer | Waits that differ by performer or role |
| Case attributes | Waits that differ by type of case |
| Outside the log | None of the above explains it: a rule, a third party or a missing event |

A reason is *supported*, *not supported* or *cannot be judged*. The last row
is never *supported*: it is what remains to ask.

*Supported* means that the pattern is there, and not that nothing else leaves
it: waits that grow with the queue fit a lack of capacity, and also a common
release rule. Four limits, from the review of 2026-12-25 (§17):

- an overlap counts as a wait of 0 in the figures, as in the hot spots, and is
  counted apart; reasons are looked for among the others;
- without start times, no reason is judged: slow work leaves the same pattern
  as a queue. Differences between performers or kinds of cases are still told,
  as differences in the time between two completions;
- a case that waits there several times is judged on its first wait, for every
  reason, since its waits are not independent, and at least 30 cases are needed.
  The totals, and the queue that a case finds, still come from every wait;
- where nothing varies, nothing is judged.

**`estimate_change`.** Arithmetic on the observed cases, not a simulation. It
takes one change, or several together: a wait capped at a length, an activity
made faster or removed, a loop limited to a number of rounds. The assumptions
come with the answer, the first being that nothing else changes: no queue
forms elsewhere and no quality is lost. A simulation that handles queues is
another project.

- **Cases first.** With a target (a deadline for the whole case), the answer
  counts the cases that go from late to on time, those that gain without
  crossing, those that gain nothing, and those that cannot be evaluated, such as
  unfinished ones. The last are counted apart, never as successes.
- **Two totals, never one.** The time saved at the step, and the time saved at
  the end. With two steps in parallel, the slower one decides, and the
  difference between the totals is what the other absorbs.
- **What depends on what is confirmed, not guessed.** One step following
  another in the log does not show that it needed it. The user states which
  steps a step waits for, and any date before which it cannot happen; this is
  kept in the project, with who confirmed it. The model may *propose* these,
  since it shows what runs in parallel, but does not confirm them.
- **Without that confirmation, bounds and no estimate.** Each case is scheduled
  twice, as late and as early as what is missing allows. Whatever is confirmed
  later must give an answer within that range.
- **Together, not added.** Two changes can bring more than the sum of each
  alone, since each may be held back by the other. They are computed together.
- **An example that gains, and one that does not**, by scenario. The assistant is
  asked to give both.

A worked case serves as the known answer. A hundred claims need a verification
and an authorization, done in parallel from day 0; the deadline is day 5.
Verification ends on day 6. Authorization ends on day 4 for 40 claims, on day
8 for 35 and on day 5 for 25.

| Change | Days saved at the steps | Days saved at the end | Late to on time | No gain |
|---|---|---|---|---|
| Verification two days faster | 200 | 105 | 65 | 35 |
| Authorization two days faster | 200 | 70 | 0 | 65 |
| Both | 400 | 200 | 65 | 0 |
| Any of them, when nothing is released before day 9 | 200 or 400 | 0 | 0 | 100 |

As built (`pm4py_ucm.algo.estimate`):

- A step keeps the delay it had after the last thing it waited for. A step
  said to wait for nothing in the process stays where it is.
- The target and the dependencies are two settings of the project, `target`
  and `dependencies`. A result computed before they were given can be used with
  them, as long as the other settings of the project are the same. The web app
  keeps them and does not show them yet.
- `confirmed_by` is a role, as the user gives it. Left empty, the dependencies
  are proposals and the answer stays a range. The server cannot tell whether
  the assistant asked: its instructions say that it must.
- The statement is checked against each case, on the wall clock even when
  durations are in working time: two steps that overlap after closing hours do
  overlap. Where a step began before what it is said to wait for had ended,
  that case has a range, and the answer names the two steps. So does a case
  where the step needed comes only later, unless it serves a next round of a
  loop. One that the case never performs is ignored.
- A step that nothing is known of may have waited for any step begun before it,
  or for a date. Its earliest schedule takes the best of these, its latest one
  does not move. No step moves before the start of its case. In the worked case
  this gives 0 to 105 days for the faster verification, and only *Fund* to ask
  about: an authorization of eight days began with its case, so nothing makes
  that case end sooner.
- A later step without a start time, or with one after its end, gives a range
  too: no statement can be checked there. The case is not left out, since logs
  that record some steps as moments would then have nothing to evaluate.
- When the *first* event of a case has no start time, the case began at an
  unknown time. What it gains at the end is still known, but its duration is at
  least the recorded one, so it is never counted as surely on time; removing
  that event cannot be evaluated. If the target means "from the first record",
  the user says so (`starts_when_recorded`). A log without any start time is
  read that way. A later step without a start is taken to have begun within its
  case. Durations that only describe the log, here and in the other tools, stay
  those recorded.
- Steps at one instant are put in the order that their statements allow. When
  each needs another, or several could come first, the order is unknown. If it
  matters to the change, the case is counted apart (*circular*).
- A case is finished when one of its last steps is among `final_activities`; of
  several that end together, any will do. A case that the change leaves without
  such an end is counted apart (*endpoint_removed*): what would then end it is
  for the user to say.
- When no case can be evaluated, the answer is *not_evaluated*, with empty
  figures rather than zeros.
- The time saved at a removed step whose own wait is not known counts that wait
  from the event before it. The answer says for how many cases.
- The cost saved is the recorded cost of the executions removed. When one of
  them has none, no total is given; the answer says how many, and what the
  others cost. A row with several cost columns counts as priced from the first
  one filled. A faster activity is not priced again.
- A capped wait is a cut of the wait *observed*: what it has beyond the cap. It
  is not a limit on the new schedule, where the wait can be longer if the first
  step moves and something else holds the second. The answer counts the cases
  where that happens, or may.
- A capped wait looks at the event just before. When two events end together,
  that is the order of the rows.
- Without start times, a wait includes the work of the next step, and an
  activity cannot be made faster.

**`compare_changes`.** A proposal must not look better because its hard cases
dropped out, so every figure is of the cases that can be evaluated in all the
proposals. They are compared on the cases brought on time, or without a target
on the time gained at the end. One is *ahead* only when its worst end is better
than the best end of the others. If none is, the tool supposes that every step
waits for what the model suggests, takes these suppositions away one at a time,
and names those that change the choice. That part is labelled as a supposition,
and serves to choose what to ask.

**`export_change_picture`.** Two cases on a time scale, each step before and
after. One finishes earlier. The other saves time at a step and still ends when
it did; what holds it is named. Each is the case nearest to the middle of those
like it, a short one if there is. Only exact estimates are drawn, so the
dependencies have to be confirmed. It gives no case ID and no date.

**`export_decision_record`.** The comparison of `compare_changes`, kept with
what it rests on, for someone who did not do the analysis
([#387](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/387), milestone A). It
writes `decision-record.html`, a page that needs no script and fetches nothing,
and `decision-record.json`, with a version and every figure in seconds. The
record holds the cases and the last day of the log, the target, the changes,
what the steps were said to wait for, the results on the cases evaluated in
every change, one case that gains and one that does not with their picture,
the limits, the rules on routes of the project, and the check that could
still change the conclusion, with whether it was made. Each statement is
marked as *observed*, *computed from an assumption*, *approved* or *unknown*;
an unknown is written as such, never as zero.

It holds totals and two examples only: no case ID and no date of a case.
Without `include_text`, which the user has to allow, it also holds no text
typed by a person: the proposals are *Change 1*, *Change 2*, and who
confirmed or decided is *someone not named here*. A protected server never
keeps that text. Names of activities are those the server shows. The record
is not changed afterwards: the library says what has changed since
(`decision_record_changes`), and refuses a file that was altered or comes from
a later version. The fingerprint of the log in it is no anonymisation, since
two records of the same events share it.

In the list of tools, the changes of `export_change_picture` and the
proposals and the group of `export_decision_record` are given by a pointer to
`estimate_change` and `compare_changes`, which list their form: the list is
read at every step and has a size limit (`tests/test_mcp_lean.py`). The
arguments are checked against the full forms all the same.

**`check_redesign`.** An estimate says what a change could bring; this says what
it must not break. A mined scenario shows that something happened. Whether it
*must* stay possible is a decision of the process owner.

1. **Decide.** The owner states each rule: a route that is *required*,
   *permitted* or *forbidden*, with the reason, their role and the date. A route
   is a list of activities in order, either the whole route of a case or a part
   of it. `without_before` says what is missing: *Pay* without *Approve* before
   it. The route need not be in the log. `list_scenarios` gives those that are.
   The assistant records these rules and never makes them; one without
   `decided_by` is told as a proposal. They are kept in the project
   (`route_rules`).
2. **Check.** The changed model is a `.jucm`, edited in jUCMNav from the
   exported one. Everything that its paths allow is searched: choices, parallel
   branches, loops and stubs. The present model is searched too. Activities are
   matched by their names, or through a list of those renamed.
3. **Report**, for each: *passes*, *fails*, *inconclusive* or, for a permitted
   route, *not judged*. A failure comes with a run that shows it. The scenarios
   stored in the changed file are run as well.

The search is complete, so *impossible* is certain, as far as the paths go. The
answer is *unknown*, and the rule inconclusive, when the search meets an
element it does not know, several start points, a
map that no stub leads to, or its limit (200,000 situations), and when a required activity is not in the
model: a new name and a step removed look the same. A step named in
`without_before` that the changed model lacks is not in doubt: a control that
was removed is what such a rule is for. A stub with several plug-in maps may
run them together, and the search enters one at a time: a route found only
through one of them is unknown too, and the run is given.

**Conditions are not evaluated.** A route found can still be closed by the
conditions of the choices it takes, which come with it. The check covers the
order and the choice of activities. Rules about who does what belong to the
authorisation check, and those about time to `estimate_change`. It is not
conformance checking (#159), which compares a log with a model. Turning the
approved scenarios into abstract tests, as Boulet, Amyot and Stepien did from
UCM scenarios ([2015](https://doi.org/10.1007/978-3-319-24912-4_14)), is a
possible sequel, not planned here.

**`compare_periods`.** Two periods of the same log, around a date the user
gives. Two separate logs are not supported. Cases are assigned by their start.

- An open case counts as lasting at least as long as it was seen
  (Kaplan-Meier). A case of the earlier period still open on the date is
  treated in the same way, up to that date. How a case ends has to be known:
  `final_activities` in the target. Without it, recent cases look short, and
  the answer says so.
- Durations are compared with a log-rank test; the first wait and the first
  work of each case with a rank test; the share of cases that perform an
  activity with a chi-square test. A change is told when it is clear
  (p ≤ 0.01, corrected for the number of places looked at) and large enough:
  10 % of the median and a Cliff's delta of 0.33 for a step, 10 points for a
  share. With fewer than 30 cases on a side, it *cannot be judged*.
- The two halves of the earlier period are compared too. A trend that began
  before the date is not an effect of it.
- The whole route is covered, so that a wait that moved is seen. An attribute
  whose mix of cases changed is named (Cramér's V of 0.2 or more), to compare
  within it.

**`screen_automation`.** It lists traits and gives no score: volume, share of
the recorded work, regularity of the service time, repetitions, and how often
the same step follows. With each come the performers, the cost and the total
work, which is the most that could be saved at the step. An activity that takes
two seconds or less may be automatic already. The log does not show judgement,
paper or exceptions handled by telephone, and the answer says that these have
to be asked.

**`analyse_workload`.** A piece of work arrives when the step before it ends,
and waits until it starts. The tool counts what arrives, starts and ends in each
period, and what waits at its end. *Grows* needs at least eight whole periods, a
clear trend (Kendall's tau of 0.5) and half as much again at the end as at the
start. The log only has work that was done, so the last periods show less
waiting than there was: the answer says from when. It does not know how many
people were available, and does not call anyone busy.

**Late cases.** With a target, `find_hotspots` also says where each late case
was when the deadline passed: at a step, or waiting between two. The time can
have been lost before.

**Where they are built.** In the library first, like every figure:
`pm4py_ucm.algo.hotspots`, `waiting` and `cohorts` exist, and the server uses
them. So do `estimate`, `proposals`, `change_picture`, `periods`, `automation`,
`workload` and `redesign`. The web app does not show any of them yet.

### Rules for all tools

- **Summaries, not data.** A result holds counts, the leading rows of a table
  and the number left out. Large outputs go to a file, and the result gives
  its path. No tool returns raw events or case IDs.
- **Typed results.** Each tool declares an output schema, with units in its
  field names or descriptions, and returns the same content as text for older
  clients.
- **Reading and writing are separate.** Only `export_files` and
  `save_project` write files a user will keep. The others are annotated
  read-only. A picture inside an answer is optional and under a size limit;
  the claims model at normal size is about 480,000 characters once encoded.
- **Errors say what to do next**: "No open project `p-3f9a1c2e`. Call `open_log`
  first." They must be raised as the SDK's `ToolError`: the text of any other
  exception is withheld from the assistant (§13). Unexpected exceptions stay
  withheld, since their text can quote the log.

## 6. Following the API as it evolves

Three ways to keep the tools in step were considered:

| Option | For | Against |
|---|---|---|
| Generate tools from the API at start-up | No upkeep | Too many tools, unclear to an assistant; a refactoring changes what users see |
| Write everything by hand | The best tools | Drifts silently |
| **Hand-written tools, generated settings, guarded by tests** (chosen) | Good tools, and drift fails CI | A new capability needs a decision |

**What updates by itself: settings.** The argument of `update_settings` is
generated from the registry. This works with the SDK, and a wrong name or
value is refused with a message the assistant can act on (§13). For
this each `Param` has two more fields:

- a schema: type, allowed values, limits and a one-sentence description. The
  structured settings (filters, cost model, calendar, permissions) get real
  nested schemas, not a free dictionary with a document beside it;
- `mcp`: `Exposed()` or `NotExposed("why")`, in the same style as the
  existing `export` / `NotExported`. The open view and the family's Compare
  selections are `NotExposed`. So is the scenario pair (`simulation_a`,
  `simulation_b`): it belongs to a comparison, whose export writes it.

The same validation applies to a project that is opened. In an update, an
absent setting is unchanged, and `reset` lists those to return to their
default. A new setting is available to assistants once its fields are filled,
and a test fails until they are.

**What fails CI until someone decides: capabilities.** Three tests:

1. **Capability map.** Each name in `pm4py_ucm.__all__`, and each submodule
   function the server uses, is listed as exposed by a tool, used internally,
   or private, with a reason. Unlike the notebook coverage list, this one may
   grow: a helper can rightly stay private.
2. **Snapshot.** The names of the tools, of their arguments and of the fields
   of their answers are kept as a JSON file (`tests/data/mcp_tools.json`) and
   compared. The wording of a description may change freely.
3. **Known answers.** Each capability has a small log whose results are known.
   This catches what a snapshot cannot: the same signature with a changed
   meaning, unit or denominator.

**Not automatic, on purpose:** how a new capability is presented to an
assistant, and whether it may see new data or files. An addition to the
library never exposes anything by itself.

**Compatibility promise.** The server has the version of the package. Within
a minor version, tools and settings are added but not renamed or removed.
Some clients cache the tool listing, so the release notes will say when to
reconnect.

## 7. State

Since the 2026-07-28 revision, MCP has no protocol sessions. A server that
needs state between calls returns a **handle** and receives it back as an
ordinary argument.

- **Projects.** The handle is opaque: `p-3f9a1c2e`. A readable one, made from
  the file's name, could tell that name in a later answer about another log. A
  project belongs to one file: a copy of the log under another name is another
  project.
- **Revisions.** Every change of settings is checked as a whole and gives a new
  revision, once the computation that needed it has succeeded. `update_settings` may name the revision it expects, and is refused
  if the project has moved on.
- **Results.** A project says how to compute, not what was asked: two
  comparisons can share the same settings. So each computation gets a **result
  ID** and never changes. It records the project and its revision, the log's
  hash, the effective settings, what was asked, and the versions of PM4Py-UCM,
  PM4Py and the other packages that computed it, and the miner used.
- **Scenarios are named within a result.** After mining again, the same name
  may mean other cases. A comparison takes the result ID and two scenarios
  of it.
- **Exports name a result.** The files are those of that result, even if the
  settings have changed since; the answer then says so.
- **Cache.** Results are kept in memory, and the least recently used go first.
  An evicted result gives an error that says why, and how to compute it again. A
  project or a result that a waiting job names is never let go.
- **Restart of the server.** Nothing resumes by itself. The user saves the project and opens
  it again. A project file stores the log's name and hash, not its path, so
  `open_project` takes the path of the log and refuses one whose hash
  differs, unless told to use it as a new log.

**What an export promises.** It reproduces the selected analysis, not the
conversation that led to it. For a comparison, the exported script:

- finds the scenarios, and names both of the pair;
- stops if either is missing when it runs;
- computes their cases and durations, and writes them to `comparison.json`.

A small manifest beside the files records the result's details, the counts of
cases left out, and what the script does and does not reproduce. The project
format does not change.

## 8. Slow work

Most sample logs are mined in seconds; a large one can take minutes. MCP has a
Tasks extension for this, but the Python SDK does not implement it as of
2.4.1. So:

1. **Warn first.** `open_log` returns the cost screen, with the reductions it
   suggests.
2. **Report progress**, where the library offers a `progress_callback`.
3. **Hand back a job.** If a result is not ready after 40 seconds, the tool
   answers with a job handle, as an error that says it is not a failure: a
   typed answer has no room for *not yet*. `get_result(job)` waits again, as
   long, or returns the result. The wait must be shorter than the clients' own
   time-outs; 40 seconds is a guess to be measured. Opening a log counts
   as slow work too. Asking the same thing again finds the same job.

**Where it runs.** In a process of its own (`mcp/worker.py`), which has loaded
PM4Py and stays from one job to the next. The server itself computes nothing: it
has the queue, the clock and the last word (`mcp/jobs.py`), and keeps answering
meanwhile. Jobs run **one at a time**, in the order in which they were asked;
every tool but `get_result` and `cancel_job` is one. Importing PM4Py takes about
9 seconds with a warm disk and took 24 with a cold one, so the process is
started at the first call, and the server is ready before that.

**States.** *queued*, *running*, *cancelling* (it was asked to stop and still
runs), *cancelled*, *done*, *failed*, *timed_out*. The answer gives the seconds
waited and run apart.

**Stopping.** `cancel_job` asks first. A job that reports progress stops there,
and everything else stays. One that does not within a second is ended with its
process, and so is Graphviz. Then:

- projects keep their handles, revisions and settings: the server has them, and
  the log is read again from its file when it is next needed. If that file has
  changed since, the project is refused;
- **results that were in memory are lost.** The answer names them, and so does
  any later call that uses one. Files already written stay;
- another process takes over. While a job lasts more than 10 seconds, a second
  one is loaded to be ready for this, unless the preset for small machines is
  used.

| Measured in a step that lets no other thread run: median (95th percentile) | Windows 11 | Linux |
|---|---|---|
| Stopped, another process being ready | 1.1 s (1.2 s) | 1.1 s (1.1 s) |
| The next job answered, log read again (500 cases) | 1.6 s (1.6 s) | 1.3 s (1.3 s) |
| The next job answered, when a process must be loaded | 10.0 s (11.6 s) | 4.2 s (4.2 s) |

Of 20 stops for the first two lines and 8 for the third. One of the seconds is
the time given to stop by itself. Windows: a laptop with 16 GB, on 2026-12-29.
Linux: the slower of two GitHub runners with 4 processors, 16 GB and Ubuntu
26.04, on 2026-12-30. The two systems ran on different machines, so the columns
do not compare them. `tools/mcp_stop_times.py` measures it again, for instance
beside a local language model, which has not been done.

**One moment decides.** Before a job records a result, changes a setting or
gives files their final name, its process asks the server. If the job was
stopped by then, or its time is over, the answer is no and nothing is kept. If
not, it can no longer be cancelled. What a tool says of its change is computed
before it asks, so that only the change itself is left to do. A job reads the settings when its turn comes, and no other runs
beside it, so a late one never changes a newer revision. So:

- *A cancel is repeated*: the same answer, and nothing more happens.
- *A project is closed* to open others: not while a job waits that names it, or
  one of its results, when the other is recorded. What is asked after that moment
  comes after the change, and is told that the project was closed. There can so
  be more logs or results than the limit while jobs wait for them. The least
  recently used go once these are done, but not one that was just opened.
- *The client drops a call*: the job goes on. Asking the same thing again finds
  it, unless it writes files, or a job that changes the settings of the project
  was asked in between.
- *The client leaves, or the server stops*: waiting jobs are dropped and the
  running one is ended. One that is recording has 5 seconds to finish.
- *The process ends by itself*: the job fails, saying so, and the next gets a new
  one. If that happens while files get their final name, the answer says that
  they may be there.
- *The time is over while a job records*: if it answers, the answer is given. If
  not, it is ended, and the answer says what is known of its files.

**Limits**, set by the command and not by the assistant:

| Option | Default | Kind |
|---|---|---|
| `--time-limit read=SECONDS` | 600: opening and decompressing a log | enforced |
| `--time-limit mine=SECONDS` | 1800 | enforced |
| `--time-limit replay=SECONDS` | 1800: replaying cases, running scenarios | enforced |
| `--time-limit draw=SECONDS` | 300, Graphviz included | enforced |
| `--time-limit write=SECONDS` | 120 | enforced |
| `--time-limit analyse=SECONDS` | 900: everything else | enforced |
| `--max-memory-mb` | half of the machine's memory | Windows refuses more to the process and what it starts. Linux and macOS: measured twice a second, and ended when above, so it can be exceeded for a moment |
| `--max-waiting` | 8 jobs | enforced: one more is refused, with the handles of the others |
| logs and results kept | 5 and 20 | enforced, but for those that a waiting job needs |
| `--preset 16gb` | off | 4096 MB, 4 waiting, 2 logs, 8 results, no second process. Any option given goes first |

- A limit adds up the steps of one kind in one job. The queue does not count, nor
  does loading the process. 0 means no limit.
- **A time-out is not the replay budget.** The budget gives a valid answer with
  some cases not judged. A time-out gives an error that says it is not a result,
  and which option allows more.
- The memory is that of all the processes together: 100 MB are set aside for the
  server and 250 for a second process. These two are estimates and are not
  enforced. Between two jobs, above 60 % of the rest, the least recently used
  results are let go, then the logs, which are read again when needed: never
  those that a waiting job names, nor the last one. The answers of finished jobs
  are kept, 20 at most and 64 MB together, pictures included. That counts the
  characters of their texts: they take somewhat more. A larger one is refused.
- A process that loads, or waits as the second one, is not measured yet.
- Measured on Windows: 40 scenario requests in turn on two logs of 12,000 cases,
  with 1024 MB allowed, peaked at 394 MB without growing. With 640 MB, where
  results had to be let go and the logs read again each time, 31 requests peaked
  at 375 MB. With `--preset 16gb`, a log of 85,000 events peaked at 532 MB.
- OpenBLAS, which numpy loads, reserves memory for each processor: 3 GB for 16
  of them on Windows, which counts what is reserved. The process is therefore
  started with `OPENBLAS_NUM_THREADS=1`, unless that variable is already set.
- The peak with a local language model at work is still unknown. On a computer
  with 15 GB, a model of 3.4 GB used up the memory by itself, without this
  server, and gave no answer to compare with.

**Files** are written aside and get their name in one step (§11). If the process
is ended before that, the server removes the private folder, but only the very
files that the process said it made. If it was ended between making one and saying
which it is, that one is left, and the answer names the folder. Its temporary
files are in a folder of its own. It uses no other, does not start without it,
and removes it only if it is still the same one.

If the server itself is ended by force, the process sees it, removes both folders
in the same way and ends. It cannot while a step lets no other thread run: on
Linux and macOS it then does so after that step. Windows ends it at once, so an
unfinished `.ucm-` folder and that of the temporary files can stay there.

**What the server prints.** The program that starts it can keep its standard
error. With `--protected`, only the kind of an unexpected error goes there, with
the tool and the job. What the libraries and Graphviz print is dropped, once they
are loaded: no log is read before that. Otherwise all of it is shown.

A program that builds the server itself (`build_server`) gets a thread, unless it
passes `separate=True`: a job then stops only where it reports progress.

## 9. Documents and prompts

**Resources**, which the assistant can read when it needs them:

- [`metrics.md`](metrics.md), so that numbers are explained by their real
  definitions;
- the schemas of the structured settings (filters, cost model, calendar,
  permissions);
- a one-page guide to reading a Use Case Map.

A copy of the definitions is in the package, with a test that it is current. Not every assistant reads resources by itself, so tool results also
carry the short definition of each figure they return.

**Prompts**, offered as commands in assistants that support them. Three to
start: *first look at a log*, *compare two scenarios*, *prepare a model for
jUCMNav*. They are shortcuts: everything also works by asking in plain words.

## 10. Installation and deployment

| Route | For whom | When |
|---|---|---|
| `uvx --from "pm4py-ucm[mcp]" pm4py-ucm-mcp`, or `pip install` | Anyone who can edit an assistant's configuration | first release |
| `.mcpb` bundle, one click in Claude Desktop | Analysts | after the first release |
| Streamable HTTP on a server | A team or the public | not in #164 |

```json
{
  "mcpServers": {
    "pm4py-ucm": {
      "command": "uvx",
      "args": ["--from", "pm4py-ucm[mcp]", "pm4py-ucm-mcp",
               "--workdir", "C:/Users/me/process-mining"]
    }
  }
}
```

- **The extra.** `mcp = ["mcp>=2.4,<3", "pm4py>=2.7"]`. Without it the command
  says what to install and stops. The rest of the package is unaffected.
- **SDK version 2.** Version 1 is in maintenance, and its server class was
  renamed. There is no reason to start on it.
- **Miner.** The fast inductive miner is used if the user has turned it on, as
  elsewhere. Nothing here depends on it. The manifest names the miner asked
  for, the one that ran, and why they differ if they do, beside the versions
  of the packages that computed the result.
- **Graphviz.** Pictures need the `dot` program, which neither route
  installs. The `.jucm` and BPMN exports work without it (checked). The
  server looks for it at start-up, says so in `open_log`, and refuses only
  pictures. The first `.mcpb` bundle does without it.
- **Updates.** `uvx` keeps using the version it has cached. The README will
  show how to refresh it, and how to fix a version for reproducible work.
- **Which assistants.** The maintainer used the server in Claude Desktop, in LM
  Studio Bionic 1.2.9 with a 4B model, and in ChatGPT 6.2 through a tunnel
  (below), all on Windows, on 2026-12-30, each time with many of the tools:
  mining, analysis, pictures and recommendations. Claude and ChatGPT showed the
  interactive picture in the chat, with its information and controls. Bionic
  opened the plain SVG file separately, without them. The README has a table.
  What each does with prompts, resources and time-outs was not noted. The
  documented example uses tools alone, so that it works everywhere.
- **ChatGPT** does not start a local server itself. OpenAI's [Secure MCP
  Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
  brings its calls to one: a program on the same computer, `tunnel-client`,
  starts `pm4py-ucm-mcp` and fetches the calls from OpenAI. It only makes
  outgoing connections, and the server gets no public address.

  ```bash
  tunnel-client init --profile pm4py-ucm --tunnel-id tunnel_... --mcp-command "pm4py-ucm-mcp --workdir C:/Users/me/process-mining"
  tunnel-client doctor --profile pm4py-ucm --explain
  tunnel-client run --profile pm4py-ucm
  ```

  The key goes in the environment variable `CONTROL_PLANE_API_KEY`: a key of
  OpenAI's platform (`sk-...`, not the ID of the tunnel) with *Tunnels: Read +
  Use*. In ChatGPT, the server is then added with *Tunnel* as its connection.
  Give the full path of `pm4py-ucm-mcp` if it is not on the `PATH`.
  - ChatGPT reaches the server only while `tunnel-client run` is running.
  - **The server has no sign-in of its own.** Those who may use the tunnel, in
    the OpenAI organizations and ChatGPT workspaces that it is linked to, can
    ask it about every log in its folders. Give it a folder with those logs
    only, and stop the tunnel after use.
  - What the tools answer goes to OpenAI, as with any assistant (§11).
  - Another kind of tunnel, with a public address, would let anyone who has the
    address use the server. Do not use one without a sign-in in front of it.
- **Hosting later.** It would need sign-in, separation between users, quotas
  and a way to upload logs. The web app has none of these either (see
  [`deployment.md`](deployment.md)). The licences (GPL and AGPL) would have to
  be reviewed for the actual service and its modifications.

## 11. Privacy and safety

This is what the server does today. The limits on time, memory and waiting work
are in §8.

**Local does not mean private.** The log stays on the machine, but whatever a
tool returns goes to the assistant's model provider. Many assistants can also
read files on the machine, so **an exported file can reach the provider too**.
The README and the start-up message must say both in plain sentences.

The user sets the limits **when starting the server**. They are not tool
arguments, so an assistant cannot change them, nor can text inside a log that
tries to persuade it. They apply to opened projects as well: a project cannot
relax them.

| Option | Default | Effect |
|---|---|---|
| `--workdir` | required | The only folder read, unless `--read` adds others, and the one written to, if files are allowed |
| `--allow` | `analyse` | What may be written: see below |
| `--write-to` | the working folder | The only folder written to. It is not one more folder to read from; if it is inside one of those, it can be read. The server reads back only the pictures it wrote, to see that they are unchanged |
| `--read` | none | More folders to read logs from |
| `--protected` | off | The privacy step of [`privacy.md`](privacy.md) applies to every log when it is opened, and cannot be switched off. Names that nobody approved get a number |
| `--names` | none | The names of activities and columns that may be shown: see below |
| `--time-limit`, `--max-memory-mb`, `--max-waiting`, `--preset` | see §8 | How much the server may compute and hold |

`--show-performers`, from before 2026-12-27, is accepted and does nothing.

| `--allow` | The server may |
|---|---|
| `analyse` | Read, answer, and show pictures in the chat. No file is left; private temporary ones are removed |
| `export` | Also write the models, pictures, programs, settings and evidence that are asked for |
| `export-log` | Also write a project with its log. The answer says that it is the whole log and not only the filtered cases |

- **What the level does.** Tools that are not allowed are not listed. Calling
  one all the same is refused before anything is computed, with the option that
  allows it, and refused again where files are created (`mcp/policy.py`). The
  answers of `open_log` and `get_settings` tell the level in `may_write`. A
  client that cannot show pictures gets none in `analyse`, but how to allow
  files. One that says it can and shows nothing is told of in the answer.
- **What the user allows is a kind of file**, until the server stops, and not
  each file. The server cannot tell whether the user asked for one: that is for
  the assistant, and for its own requests for permission.
- **What the server does not control.** The assistant, its provider, and other
  programs. An assistant with other tools can read and write files by itself.
  One that says *the user agreed* proves nothing: only the command counts.
- **Names of activities, columns and logs** (#382). They are settled as the log
  is read, before anything is computed (`util/approved_names.py`), so that
  models, pictures and files can only hold approved ones.
  - With `--protected`, a name that `--names` does not approve becomes a
    number: *Activity 1* is the most frequent of them, *Column 1* the first
    column (*Cost column 1* if its name says cost). The same log and file always
    give the same numbers, and another log can give others: they are no
    identifiers. Without `--protected`, the file gives new names, and
    those it does not list stay.
  - The names of the standard (`org:role`) and the usual ones of the columns
    that make a log (`case`, `timestamp`) need no approval.
  - A row approved twice, two names that look alike (capitals, accents written
    in two ways, spaces), a merge without `yes` on each row, or a new name that
    is the old name of another row that changes, stop the server or the opening.
    An activity without a row never joins a merge. The error gives the rows of the file and quotes nothing.
  - The assistant is told how many names were replaced, merged or not found, and
    never which.
  - The log is called `log-` and six characters of its fingerprint, and folders
    are given relative to the one written to.
  - A project made elsewhere is translated to the approved names when it is
    opened. What still holds an unknown text is left out, and the answer says in
    which settings. A change that holds one is refused. What is allowed is
    listed, setting by setting, in `mcp/approved.py`: a new setting is left out
    until it has its rule.
  - An error can quote what it could not find. On its way out, any quoted text
    that is not approved becomes *(a name)*.
  - An exported program reads the original log. It holds no old name: columns
    are given by number, and it asks for the names file beside it, as
    `names.csv`.
  - In a redrawn model, the activities that the log does not have are
    *New activity 1* and so on. Its conditions and scenario names are not shown.
- **States of events.** A `lifecycle:transition` that is not of the XES standard
  is a text that someone typed: the privacy step always replaces it, here and in
  the web app.
- **What this does not cover.** The dates and times of events, the paths of the
  cases, and small groups: see [`privacy.md`](privacy.md). Nor what the user
  types in the chat, which the assistant already has. A project saved without
  its log by a protected server opens again there, with the same log and names
  file, and not in the web app, where the log has its old names.
- **Case IDs in models.** Scenario synthesis writes up to ten case IDs into
  each scenario's description, and the `.jucm` keeps them: all 24 scenarios of
  the claims sample had some (§13). The library gets an option to leave them
  out when the description is composed, and the server always uses it. The
  library's default does not change, since the IDs help an analyst who works
  alone. A script exported by the server uses the option too.
- **Performers** have their real names in answers, in pictures and in files,
  unless the project has a privacy step that hides them. The names therefore
  reach the assistant's provider. The answer about a file, and its manifest,
  say how performers and roles are written in it (as in the log, pseudonyms,
  ranges, left out), over every column that a setting reads them from; for a
  file with the log, case IDs too. With `--protected` they are never as in the
  log. An ordinary privacy step changes the log and not the settings: rates in
  a manifest or a program keep the names they were typed with, and the answer
  and the manifest (`settings_may_name_people`) say so.
- **Settings that name people**, with `--protected`. Rates, shifts and
  permissions are typed against the real names of performers and roles. The
  server uses the rates and the shifts, but its answers only count them, and
  its files leave them out, whichever column they name and whether or not they
  are used. The names of holidays and shifts, who approved something and why,
  dashboards, and what this version does not know in a project are left out
  too. A program that needs such rates is refused. For answers and for settings
  alone, `without_people` does this (`project/privacy.py`). A project saved
  with its log follows the same rules, but keeps the rates and shifts that have
  a pseudonym in it, under that pseudonym (`_translate_people`).
- **Costs of a project saved with its log** are those it had. Where the
  protected log cannot give them again, since a column of performers was left
  out or put in ranges, or the dates moved, each event keeps its price in a
  column (`cost:model`). The shifts of people who cannot be told apart any more
  are not kept: working time is then counted on the calendar of the process.
  A privacy step that itself drops or changes `cost:model` goes first: neither
  the prices nor the cost model are shared, and the answer says so.
- **Rates and shifts keep their person** in a project saved with its log. A
  CSV reader makes a 7 of the text `007`, so their names are written as they
  will be read back, and a row for somebody whom the log does not have is left
  out if it would then match someone else. Where two people become one, or a
  name is lost, nothing is saved, and the answer names the column to
  pseudonymise (`NamesLost`). With `--protected` such columns always have
  pseudonyms.
- **What `--protected` does to the other columns.** Text becomes pseudonyms,
  numbers become ranges, and dates are left out. A column of performers or
  roles gets pseudonyms even if it holds numbers. True or false values stay.
  The columns used as costs keep their amounts, and anything in them that is
  not a number is left out. A column without any amount is refused as a cost.
  Event times are kept unless the project shifts them.
- **A project that cannot be opened**, with `--protected`: the answer says
  which setting is wrong, and in which row, but quotes nothing of it.
  With or without `--protected`, a table whose dates cannot be read is refused
  without quoting its values.
- **Saving.** `save_project` writes the settings without the log. A bundle,
  which contains the log, must be asked for, and the answer says that it holds
  the whole log and not only the filtered cases. With `--protected`, a bundle
  is always the pseudonymised one the web app already makes.
- **What this does not cover.** A person's name in an activity label or in
  another case attribute would still be shown. `--protected` covers the
  attributes, not the activity labels. Nor does it cover the log's file name
  and the folders' names, which appear in answers and in the manifest. A rare
  path can still point to someone. This is pseudonymisation, not
  anonymisation. A filter of a project, the values chosen for a split and the
  labels given to things are free text as well, and can name someone: this is
  left to [#382](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/382).
- **Files.** Paths are resolved, links and Windows junctions included, before
  being checked against the allowed folders. Each export is prepared in a
  private folder (`.ucm-…`, closed to other users on Linux and macOS), which
  then takes its final name in one step. So a failure of the server or a full
  disk leaves no partial export, and an export **never overwrites** a file, even
  one that another program creates at the last moment; no argument changes
  that. On Linux and macOS an empty folder reserves the name just before, and
  another empty folder put there would be replaced. After a failure, only files
  that are still private and still the server's own are removed. If the server
  is stopped by force, a private or an empty folder can stay, and can be
  deleted. The folder is opened to other users, as any new one, only once it
  has its final name; where its rights cannot be set, it stays closed. If the
  check after that step fails, the answer gives the place of the files and does
  not report an export.
- **Where files go.** The server checks that the folder is still the one it
  started with, and that the private folder is still in it, before each file
  and before and after the final step. A link or a junction in its place
  receives nothing. Windows does not let the folder be moved meanwhile. Linux
  and macOS do, to a program with the same rights as the user: if that happens
  between a check and the next step, a file can be written where that program
  moved the folder. The server then removes its files, or says that it cannot
  tell where they are, and does not report an export. It also compares the
  files with what it wrote before the final step, and lists them after it. A
  program with the user's rights can still change them between two checks, as
  it can at any time later.
- **Text from the log is data.** Labels are length-limited and returned in
  data fields, never mixed into instructions.
- **Limits.** Size of an answer, size of a log once decompressed (1 GB unless
  `--max-log-mb` says otherwise), and those of §8 on time, memory, waiting work,
  logs and results. A limit protects the machine from a large log. It is no
  protection from a program that wants to harm it; quotas for several
  users belong to a hosted version.
- **No network and no shell** during analysis. Graphviz is the only program
  started. Installing with `uvx` does use the network.

## 12. Related work

**[`pm4py-mcp`](https://github.com/azizketata/pm4py-mcp)** (M. A. Ketata,
AGPL-3.0-or-later) wraps PM4Py itself. Its README announces 67 tools. It was
published in seven releases on 23–24 April 2026, with none since. The
[piwheels page](https://www.piwheels.org/project/pm4py-mcp/) is the same
package, rebuilt for Raspberry Pi. We read its main files, not all of them.

| Taken as an idea | Done differently |
|---|---|
| Handles for logs and models | Its handles expire one hour after creation, even in use; ours do not (§7) |
| Summaries plus files, small pictures in the answer | It accepts any absolute path; we restrict folders (§11) |
| Ready-made prompts | We found nothing there that follows PM4Py's changes; see §6 |
| Tests that start the real server | |

No code is taken from it, and we do not depend on it: it requires version 1 of
the SDK. If code is ever copied, its AGPL notice comes with it, recorded in
`THIRD_PARTY_NOTICES.md`. Users can run both servers and exchange files.

**Microsoft** documents a
[process mining server](https://learn.microsoft.com/en-us/power-automate/process-mining-mcp-server-reference)
with 38 tools for Power Automate. Two of its ideas are used here: a tool that
collects the result of slow work, and reference documents for structured
inputs.

**Three papers** were read for this plan on 2026-12-30 (§19): by Codex,
then in full for this section, from the publisher's pages. They are on
Crossref with these authors and titles. The copies read had the text
without the tables and figures.

| Paper | What it is | Taken as an idea | Done differently |
|---|---|---|---|
| Ostapowicz, Romanowski, Żbikowski, Gawrysiak (2026), [*MCP4PM*](https://doi.org/10.1007/978-981-92-1769-4_4) | An MCP server over a database (ICSOC 2025 Workshops): it finds the schema, writes SQL from a question and calls PM4Py. Its evaluation is four scenarios in Claude Desktop and Cursor, one of which writes a notebook, and an n8n workflow that opens a Jira ticket, run once on the historical log. No users, no small model, no monitoring of new data | One of its questions as a task of the trial (§15): the number of applications by *loan goal* and requested amount, in three bands (zero, 1k to 10k, 10k to 100k), the rest left out. Its interactive sessions used 15 % of the cases of BPI 2017, since the whole log exceeded a response timeout that could not be set: a task of the trial checks what ours does then | No SQL and no database (§11); a chosen list of questions instead of free queries; slow work is collected later (§8), on all the cases, or the answer says how many it covers |
| Claude, A. (2026), [*Supporting Hypothesis Testing in Object-Centric Process Mining*](https://doi.org/10.1007/978-3-032-27997-2_25) | A doctoral proposal (CAiSE 2026). Rules watch the log of tool calls for a check that may have been left out, such as a finding confirmed without testing another explanation; a language model then words a question about it, never the answer. Planned: analysts with and without experience, with and without the questions, and a task four weeks later without help. *Empirical work has not yet begun*, and that some failures cannot be seen in the calls alone is among its risks | One question that could change the conclusion, asked at the right moment (§19) | The question comes from the result and the settings, not from the calls: a sequence of calls shows what was asked, not what the analyst already knows. It is worded from a template, with no call to a model. No transcript is kept, nobody's expertise is guessed, and there is no object-centric log |
| Pieters, Martin, Jans (2026), [*A New Perspective on Process Mining Visualizations*](https://doi.org/10.1007/s12599-026-01031-y) | 427 visualizations and 107 tasks coded in 74 published case studies. Charts are 47 % of them and networks 45 %; maps serve control flow, and charts a wider range of tasks. Comparisons appear for control flow only, and tasks that prescribe are the rarest | A view is chosen for a task. A map beside a chart, to find a delay and then follow it | It reports what case studies print, and its authors say that this is no recommendation: they measured neither how well a task was done nor the decisions. The trial and the study of #387 ask that. Comparing two changes against a deadline is a kind of task that those reports seldom show |

## 13. What was checked

Before stage 1, with throwaway scripts. What stage 1 itself guarantees is in
its tests (`tests/test_mcp_server.py`, `tests/test_scenario_evidence.py`).

With `mcp` 2.4.1 on Python 3.13 and Windows, on the claims sample (78,126
events, 5,600 cases):

| Question | Result |
|---|---|
| Does state survive between calls over stdio? | Yes; a log opened in one call was mined in the next |
| How long do the steps take? | Start-up 2.6 s; opening the log 10.3 s, PM4Py's import included; mining and drawing 1.3 s |
| Can a quick call be answered during a slow one? | Yes; 0.2 s during a 3-second computation |
| Does progress reach the client? | Yes |
| Can `update_settings` be generated from the registry? | Yes, tried on three settings. Unknown names and wrong values are refused with a clear message |
| Does a stray `print` harm the connection? | **Yes.** It enters the message stream and is read as an invalid message |
| Can that be prevented? | Yes. The SDK already sends other output to standard error while it serves. What leaked was text left in Python's own buffer and written at shutdown. The command makes standard output line-buffered, and a test with a library that prints fails without that line |
| Do error messages reach the assistant? | **Only those raised as `ToolError`.** Another exception gives "Error executing tool …" with no reason |
| Do exports work without Graphviz? | `.jucm` and BPMN yes, PNG and SVG no |

The demonstration's analysis, called directly in Python, without a server and
without Graphviz:

| Step | Result |
|---|---|
| Synthesize scenarios (default settings) | 0.8 s; 24 scenarios; all 5,600 cases assigned |
| Compare scenario 3 with scenario 1 | 0.07 s; 22 elements of the model only in 3, none only in 1, 114 in both. Most are connections and gateways, not activities |
| Median duration | 15.1 days (523 cases) against 15.9 days (1,157 cases) |
| Case IDs in the exported `.jucm` | **In all 24 scenario descriptions** |

These used no noise threshold. The server uses the web app's default, 0.2.
Run again on 2026-12-24 with it, the same log gives:

| | |
|---|---|
| Scenarios | 18, for 4,990 of 5,600 cases (89.1 %) |
| Cases in no scenario | 610, all of them not fitting, none undetermined |
| Scenario 3 (A) | 523 cases, median 15.1 days |
| Scenario 1 (B) | 1,157 cases, median 15.9 days |
| B minus A | +19.3 hours |
| Activities only in A | *Amend Assessment*, *Request Customer Info* |
| Activities only in B | None |
| Maps in the exported `.jucm` | 6, the root map holding every difference between the two; one map of 97 nodes without decomposition, with the same scenarios and figures |
| Activities in both | 14; when the scenarios are run, *Close Assessment_Human* is performed three times in A and once in B |

Two things to keep in mind when showing it. The pair covers 1,680 cases, 30 %
of the log. And the scenario with the longest median, 18.0 days, is the
sixteenth by frequency, with 8 cases: a list of the ten most frequent does not
show it.

Stage 1, run from the installed wheel in a new environment with neither
Streamlit nor Graphviz: the four calls
succeed from a folder whose name has a space, with no stray line in the
protocol. Opening the log is the slow step, since it loads PM4Py; finding the
scenarios takes about 2 s.

Stage 2, on the same log, through the SDK's client (2026-12-25):

| Question | Result |
|---|---|
| Where does the time go? | *Approve Funding* to *Prepare for Funding*: 59 % of the waiting, 13 days at the median |
| Why? | Capacity *supported*; batches, performers and case attributes *not supported*; the calendar *cannot be judged* |
| Where does the money go? | *Approve Claim*, 24 % of the cost |
| Does the exported script give the same comparison? | Yes: 523 and 1,157 cases, and B minus A of 69,623.943 s |
| Does a saved comparison reopen in the web app? | Yes, on a small log: the same pair, cases and costs once the scenarios are synthesized (`tests/test_parity.py`) |

**`estimate_change`** (2026-12-25). It gives the table of §5, and a range for
each row when the dependencies are not confirmed. On the claims sample, with
the wait of question 1 capped at two days, 2,911 of the 5,600 claims change.
The median of the 3,604 funded claims goes from 15.15 to 3.95 days if each
later step waits for the one before it, the same figure as by subtracting the
excess wait from each claim. Without that, the answer is between 3.95 and
15.15 days. An answer takes about 3 seconds. No user or assistant has tried it.

The rest of stage 3, on the same log, through the SDK's client (2026-12-25):

| Question | Result |
|---|---|
| Whose work piles up? | That of the Funding Officers (436 pieces waiting in the week of 6 March 2023) and of Customer Service (244). The Claims Managers' is steady |
| Did something change on 15 December 2022, a date taken at random? | Cases last longer, and were *already getting longer before*. Three waits grew, and the other 78 places show no clear difference |
| What could be automated? | *Approve Claim* has the most recorded work (20 %), a high volume and no repetition, but very irregular durations. *Inform Customer* has 14 %, and always leads to the same step |
| A wait capped at two days, or approvals twice as fast? | None is ahead for sure. If the model is right about what steps wait for, the capped wait saves 35 times more, and five activities can settle it |
| Are the ten most common scenarios still possible in the exported `.jucm`, and is a payment before its approval impossible? | Yes, for all eleven rules, in 0.2 s; the 18 scenarios of the file also run |

`compare_changes` took 31 s, the others under 2 s. What these figures mean for
the claims process has not been looked at by someone who knows it.

Not checked: other platforms, how each assistant handles long calls or
resources, the `.mcpb` bundle, and very large logs.

## 14. Tests

- **Installed wheel**, in a clean environment without the repository: the
  server starts, lists its tools, and exports a `.jucm` with neither Streamlit
  nor Graphviz. Also with a path containing spaces.
- **In process**, for speed: every tool, its errors and its limits, with the
  SDK's client connected directly to the server.
- **Over stdio**, a few: the claims demonstration, and a library that prints.
- **With the separate process** (`tests/test_mcp_limits.py`): steps that never
  end, let no other thread run, take all the memory or end the process, planted
  in it. Graphviz replaced by a program that hangs. The process lost before,
  while and just after files get their name.
- **Known answers** (§6). Among them:
  - B and C in parallel: A-B-C-D and A-C-B-D are one scenario;
  - A cases of 2 and 4 hours, B cases of 5 and 7: medians 3 and 6 hours, B
    minus A 10,800 seconds, and the sign flips when the pair is reversed;
  - a noisy, filtered log whose counts add up, and a log with a single
    scenario, where no pair is invented.
  - the hundred claims of §5 for `estimate_change`, and 200 random schedules
    whose estimate is the schedule computed again with the change;
  - for `compare_periods`, logs with a wait that fell, one that moved, a drift
    that began before, another mix of cases, and none of these: then nothing is
    found, also when the log stops with many cases open;
  - for `check_redesign`, every sequence of up to four activities on six
    process trees, against the traces of the tree, flat and decomposed. The same on
    5,600 random trees, once: no disagreement in 117,000 checks.
- **The comparison picture** (stage 1.5). Reversing A and B swaps the marks
  and the sign, and nothing else. Its figures are those of the manifest, and
  drawing it does not mine again. A log with a loop and a real activity called
  *decrement stock* keeps the activity and loses the control. Repeated labels
  are marked at the right place. A decomposed and a flat model give the same
  marks. Missing times and roles are said to be missing. No marker value of
  the privacy test, script or outside reference is in the file. It opens
  offline in Chromium and WebKit. By hand: printed in greyscale, and placed
  in a slide.
- **Pointing and clicking.** The replay's counts agree with the model runs on
  which elements each of six claims scenarios passes (196 elements each). In
  Chromium, Firefox and WebKit, a click on a sub-process shows its map and a
  click on its end point goes back.
- **Browsing** (stage 1.5). Each order and page against known answers, with
  ties and missing durations; the same names and figures as the first answer.
- **Results and exports.** A pair other than the first two, in reverse order,
  exported, run as a script and reopened in the web app, gives the same cases
  and figures. An old result stays unchanged after the settings change. A
  cancelled job leaves no file.
- **Parity.** From the first release, the server is another route in the
  parity corpus: the same project gives the same filtered log and model as the
  app and the exported script.
- **Drift.** The registry, capability map and snapshot tests of §6.
- **Privacy.** Recognisable marker values in case IDs, resources, labels, file
  names and extra attributes, searched for in answers, errors, pictures' text,
  `.jucm` descriptions, scripts and bundles, for each start-up option.
- **Files.** Paths outside the allowed folders, links leading out of them, and
  existing names.
- **With a real assistant**, by hand before a release: tutorial exercises,
  whose answers are already checked, put as questions. If possible, a few
  analysts do the same task with the web app and with an assistant: time to a
  correct answer, and whether they can say what a percentage is a share of.

## 15. Stages and open points

| Stage | Contents | Done when |
|---|---|---|
| **1. Demonstration** (built, reviewed by Codex; scenarios 3 and 1 were run in jUCMNav by the maintainer, on the flat export and on the decomposed one) | Open the claims log, synthesize scenarios, compare two, export the `.jucm`. Moves only the project schema and the XES reader. Includes the option to leave case IDs out, result IDs, folder limits, and the `print` and error handling | An SDK client does it with the installed wheel, and a reviewer inspects both scenarios in jUCMNav |
| **1.5. A picture to share** (built; trial to do) | The comparison picture and `list_scenarios` (§5). Then the trial below | Given only the picture, a process owner who does not know UCM can say which scenario is slower and by how much, where the two differ, which cases are left out, and that the longer duration is not explained by the picture |
| **2. First release** (built; in no release yet, and tried by no assistant's user), in this order | (a) Project open and save, Python export. (b) `find_hotspots`, with costs and hand-overs where the log has them, then `explain_waiting`. (c) The comparison within fixed groups, and repetition observed in the log. (d) Settings, filters, tables, model, coverage, BPMN 2.0 export, slow work, privacy options, resources, prompts, README section | A comparison made by an assistant reopens in the web app and reruns as a script with the same figures. Asked where the time goes, an assistant names the largest wait of a log whose answer is known, and does not give a cause that the log does not support |
| **3. Improve** (built, before the trial by the maintainer's choice) | `estimate_change` with a target, `compare_changes`, `export_change_picture`, `compare_periods`, `screen_automation`, `analyse_workload`, `check_redesign` | On logs made with a known problem and a known change, each finds them; and on logs without, it finds nothing. `estimate_change` gives the table of §5, and only bounds when the dependencies are not confirmed. `check_redesign` finds a required scenario that a change removed and a forbidden one that it made possible, and a process owner agrees with its report |
| **4. Later features**, one at a time | Families, dashboards, hand-over in detail, the check of *not the same person*. Each moves the computation it needs | Its known-answer and parity tests pass |
| **5. Easier access** | `.mcpb` bundle, tried by people who do not program. Perhaps the interactive model inside the conversation, through the MCP Apps extension | A user without Python installs it and analyses the sample |

**Merging.** Stage 1 is to be merged as *experimental*, the maintainer having run
the decomposed export in jUCMNav (2026-12-24). The README, the command and the changelog
say so. The compatibility promise of §6 starts with the first release: until
then, names and answers may change.

**The trial.** It now comes in steps, tracked in
[#385](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/385): a first look at a
small local model on logs that are not sensitive; then the first question of
the page without an assistant ([#384](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/384))
and the minimal record of a decision
([#387](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/387)); then people, who
do the same tasks with that page and with an assistant. What follows is the
part about pictures and answers, which still holds.

Three to five people, analysts and process owners. It was to
come before stage 2, which the maintainer chose to build first
(2026-12-25). An analyst asks for the comparison in their own words; a
process owner gets only the picture. We note the time taken, the wrong
statements before any help, and what they ask for next. One reviewer gets the
claims picture; another gets one where the slower scenario does *less*, and
the differences are only in a sub-process. Three to five people can show what
is misread, not how many would use it.

The trial also tells whether people want help with improvements more than
comparisons. Before anyone sees the server, each says what they would ask about
the claims process. Then they get prepared answers to questions 1, 2, 5 and 6
of §5, and say what they would do next. We note whether they
take an estimate for a promise, or an unexplained wait for a cause. We also ask
process owners which routes a change must keep: whether they can answer from
the scenarios decides if `check_redesign` is worth keeping. If nobody
asks where to look, the tools of stage 3 are to be reconsidered. Prepare the answers with
the server: the first answer written by hand to question 2 missed the queue.

Two questions decide later work: do they need cases compared with a **service
target** (late or not), and is the picture enough, or do they want a **one-page
briefing** with text around it? The target is built, for `estimate_change`,
`compare_changes`, `compare_periods` and `find_hotspots`. A minimal briefing,
the record of one decision, is now planned before the trial
([#387](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/387)).

Four additions come from the papers of §12, and are tracked in #385 and #387
(decisions in §19):

- **Counts by named bands**, for the local model: the number of cases by loan
  goal and by amount bands that the question names, with a simple figure.
  The paper's bands are zero, 1k to 10k and 10k to 100k, the rest left
  out: the last two meet at 10,000, so the task says where it goes, or the
  model is expected to ask.
  The log is small and synthetic, with several events for a case, an amount
  exactly on a boundary, missing amounts and amounts outside every band. The
  expected table is counted by hand. Saying clearly that the tools cannot
  group this way is a correct answer.
- **One slow task**, large enough to leave the call (§8). A fluent answer
  about fewer cases than asked, which does not say so, fails.
- **Two matched tasks on groups of cases**, for people: in one, comparing cases
  of the same kind changes the conclusion, and in the other it does not.
- **The record alone**, for someone who did not do the analysis: which of the
  two changes of §5 is better supported, why the same 200 case-days saved at a
  step bring 65 cases on time or none, and when the order is not known.

**The issue.** [#164](https://github.com/ProcessMining-uOttawa/pm4py-ucm/issues/164) is the
umbrella. It gives three steps: a trial from the repository, an experimental
release and a supported one, with the conditions of each. Families and
dashboards are among its later ideas.

One thing differs from §5 in stage 1. The
steps of a comparison are activities, each with the ID of its element in the
`.jucm`; the connections and other technical elements are not listed.

Open points, none of which blocks the next stage:

1. **The exported script.** Should it call `pm4py_ucm.project` instead of
   inlining its own reader and filters (§4)? Inlining stays until this is
   decided.
2. **Conformance (#159) and the dashboard brief (#163).** Both would make good
   tools. If they are built first, they join the list in §5.
3. **The same option in the web app.** Should its `.jucm` export also offer to
   leave case IDs out when the privacy step is off (§11)?

Settled since: performers are named unless the log is protected (§11). A route is written as a list of activities (`check_redesign`).
Steps in parallel can be given in any order that the model allows.

## 16. The second review

Codex reviewed stage 1 and this plan on 2026-12-24. Its findings in the code
are fixed (see the tests). Of its proposals for the plan:

| Proposal | Decision |
|---|---|
| A shareable BPMN picture before the settings editor | Adopted as stage 1.5 |
| That picture flat at first, nested later | Changed: decomposed from the start (§5) |
| Browse all scenarios without mining again | Adopted, stage 1.5 |
| A trial with users | Adopted, before stage 2 |
| Merge as experimental, keep #164 open | Adopted |
| Compare within fixed groups before the settings editor | Adopted, after project save and Python export |
| Rework observed in the log | Adopted, stage 2 |
| Format, notation and view arguments | Simplified to one list of files |
| Ranking by missed service targets; one-page briefing | Asked in the trial. Targets were planned for stage 3 on 2026-12-25 |
| UCM notation, performance and cost pictures | Later, each as its own picture and never mixed with the comparison's colours |
| Conformance with an approved BPMN model | Stays in #159 |

## 17. The third review

Codex reviewed stage 2 on 2026-12-25, after its tools were built, with 11
findings on what the figures rest on. All were reproduced and fixed
(`tests/test_decision_evidence.py`). Three fixes differ from its patch:

| Proposal | Decision |
|---|---|
| Judge no reason when any case waits twice at the place | Changed: each case is judged on its first wait. Otherwise one case that comes back would silence a log of thousands |
| Say nothing without start times | Changed: no verdict, but the differences are told, for what they are |
| Select a group by an exact value only | Changed: an exact value first, then a range that `compare_cohorts` has shown |

A research note on decisions about process changes came with it. It has not
been tested with people, and its account of the literature was not checked
here. What it changed in stage 3:

| Proposal | Decision |
|---|---|
| Count the cases helped, partly helped, not helped and unknown, against a deadline | Adopted in `estimate_change` |
| Decline an estimate when dependencies are not confirmed | Changed: bounds instead, from nothing to the time saved at the step |
| Its example of two parallel prerequisites | Adopted as the known answer |
| Scenarios approved by the owner, as tests of a redesign | Adopted as `check_redesign` |
| Generation of tests in TDL | Not planned |
| A controlled study of decisions made with and without the tools | A research project of its own, outside #164 |

## 18. The fourth review

Codex reviewed stage 2 again, and `estimate_change`, on 2026-12-25. Its two
findings on stage 2 were reproduced and fixed:

| Finding | Decision |
|---|---|
| A rare-value group shown as *Other* could not be selected again when the log has a value of that name: the smaller group was taken without a word | The group of the rare values gets a name that the log does not have. A frequent value called "Other" is also no longer merged with the rare ones |
| The calendar and the batches were still judged on every wait, so one case that comes back three times decided for thirty | Judged on the first wait of each case. The share over every wait is told beside it. When cases wait only on coming back, nothing is judged |

Its eight findings on `estimate_change` were reproduced and fixed too
(`tests/test_estimate.py`). A random test now confirms statements one step at a
time, over loops, overlaps, ties, removals and missing starts, and checks that
each answer stays within the one before it.

| Finding | Decision |
|---|---|
| The upper bound could leave out the confirmed answer, after two steps removed | Changed: the earliest and latest schedules, instead of its ceiling. The range is narrower and still holds every confirmed answer |
| A step needed and still running was taken as absent | Fixed, for every execution and not only the first |
| Working time hid an overlap | Fixed: order is read on the wall clock |
| A missing or wrong start gave a definite answer | Changed: a range, where its patch leaves the case out |
| Removing the final step counted as a success | Fixed. A final step repeated less often still ends the case |
| A removed execution without a price counted as zero | Fixed, with the number missing and the cost of the others |
| Two case ids alike as text were one case | Refused, as in the comparison of groups |
| No case evaluated looked like an estimate of zero | A separate kind of answer |

Four of its suggestions add something, and were built afterwards: estimate
within a group of cases (`group`); put proposals and their combination side by
side on the same cases, and say which unconfirmed dependency could change the
choice (`compare_changes`); and give a page to share with one case that gains
and one that does not (`export_change_picture`).

### Recheck of 2026-12-26

| Finding | Decision |
|---|---|
| A value too long to show is shortened, and the short form can be another value of the log: selecting it took the other cases without a word | `compare_cohorts` gives each value a `value_ref`, and `describe_log` gives one where it shortens. It stands for those very cases, so other filters make it invalid instead of changing what it means. A shown value still selects its cases when only one value can be meant, and is refused when two can |
| The first event of a case had no start time, and the case was still said to become on time for sure | Never for sure, unless the user says that cases begin when they are recorded. Its proposal, with a setting to keep the other reading |
| Steps at one instant that need each other: the order of the rows decided, and a statement more could widen the range | Ordered as the statements allow; else the case is counted apart when the order matters |
| A capped wait can be longer than the cap once other steps move | Said to be a cut of the observed wait, with the number of cases that end above the cap |

It also suggests to report every contradiction between the statements and the
log, even one that changes nothing in the estimate. Not done: today the answer
only names those that matter to the change asked about.

## 19. Three papers

Codex read the three papers of §12 on 2026-12-30 and compared them with the
plan, the server and the dashboards. It ran nothing, and reproduced none of the
papers' demonstrations. Its account of the papers was then checked against
their text, and holds. Most of what it proposes sharpens work already
planned in #383 to #387. Nothing is built yet.

| Proposal | Decision |
|---|---|
| On the Improve page, the picture of the routes beside the comparison of the two changes: the picture and its figures from one result, and a short table where no picture can be shown | Adopted in #384. The page already compared the changes with a case that gains and one that does not (`export_change_picture`); what is new is that both come from one result, and the table |
| The record holds totals and approved examples, never the payload of a dashboard, which has a fact for each case and may hold a sample | Adopted in #387. A figure taken from a dashboard is checked against all the chosen cases first |
| Give the record alone to a second reader, with three questions on the example of the hundred claims | Adopted in #387, as the wording of its condition for the trial |
| A comparison before and after a change with the hand-over marked on the map; arrivals, completions and open work over time | Not built as views. `compare_periods` and `analyse_workload` answer both in figures. They are candidate tasks for the trial, which tells whether a picture is missed |
| One question that could overturn the conclusion, from a template and without a call to a model; not asked again once answered, and it can be set aside | Adopted where it is nearly there: `compare_changes` already names the unconfirmed dependency that could change the choice, and the page of #384 asks it first. For groups of cases (*does the gap persist for cases of the same kind?*), tried in the trial with two matched tasks before anything is built. One way to choose that question for every tool waits for the trial |
| If the gap persists within each kind of case, say that it survives this check, not that the loop causes it | Already the rule (§5): a difference is not a cause |
| No transcript kept, no guess at the user's expertise, no object-centric import | Agreed. None was planned |
| A task after MCP4PM's question on loan amounts, with a table counted by hand | Adopted in #385 |
| A count of cases by approved attributes and bands that the user states, if that task keeps coming back | Not now. If the trial shows the need: on the shared projection of case attributes (#383), keeping the coarsening of a protected log even where it makes the grouping impossible. No SQL |
| A slow task on the 16 GB machine: is the result collected, is a timeout or a cancellation reported as one, and how many cases does the answer cover | Adopted in #385. Faults of the client, limits of the separate process and the coverage of the replay are counted apart |
| In the later study, a prompt for the evidence against a conclusion as a factor of its own, with the same data and views on both sides | Added to the research backlog of #387. Its conditions C and D already hold the evidence constant |
| The exported script recomputes a decision from its inputs, settings and assumptions, at full precision | Noted in #383, for when someone asks for repeatable analyses |
| Monitoring: show `--check-targets` of the exported pipeline ([`code_export.md`](code_export.md)) and its JSON first; a read-only database source only for a named partner and schema | No change. Tickets, approvals and a database source are not planned |
