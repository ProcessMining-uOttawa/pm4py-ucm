# Pseudonymising a log before sharing (#186)

PM4Py-UCM makes analyses easy to share: bundles with the log inside, `.jucm`
and BPMN files, the family report, dashboards and their brief for an
external LLM, the hand-over network, the Python export. Most of them carry
identifying data from the log: case IDs (claim, patient or citizen
numbers), the names of the people who did the work (and, through the
hand-over and cost views, how each of them performs), and case attributes
that may be personal.

**Pseudonymisation is not anonymisation.** It replaces names with numbers.
A rare path, a small group or an exact duration can still point to a
person, so the people you share with must still be trusted with the data.

## In the app

*Filter the log… › Privacy*, the first tab:

| Setting | Becomes | Numbered by |
|---|---|---|
| Case IDs (on) | `Case 1 … Case n` | when the case starts (its earliest start, after any per-case shift), ties in log order |
| Resources (on) | `Resource 1 …` (`org:resource`) | events, busiest first |
| Roles (off) | `Role 1 …` (`org:role`) | events, most first |
| Each other attribute | *keep*, *drop*, *pseudonymise* (`<name> 1 …` by frequency) or *bin* (numbers into five quantile ranges) | — |
| Shift dates (off) | every date column moved by a whole number of weeks, so the first event falls in the week of 3 January 2000 | — |
| …and each case by ± N weeks (0 = off) | each case moved, on top of that, by its own random whole number of weeks between −N and +N | — |

The cost columns are always kept. A column used by a split, the family or a
custom performer attribute can be pseudonymised but not dropped or binned.
A performer column of your own (not `org:resource`) is pseudonymised from
the attribute table.

**Why a per-case shift.** The whole-log shift moves every case by the
same amount: anyone who knows the real date of one case can undo it for
all of them. With a per-case shift, each case moves by its own random whole
number of weeks in [−N, N], every event of the case by the same amount, so
its order, durations, waiting times, weekdays and times of day are
unchanged, and so is everything measured inside a case (the model,
overlays, families, hand-overs, cycle times). Cases are then numbered by
their **shifted** start, so *Case 1 … n* does not reveal the original
order. The shifts are drawn with a seed chosen when the option is turned
on and kept in the settings, so the same settings give the same shifts; a
bundle carries only the shifted log, never the seed. Each case's shift is
in the mapping (`(case shift)` rows).

What it blurs, by design: anything that compares cases over calendar time —
arrivals and throughput per week or month, trends and seasonality,
workload (cases in progress at the same time), and what the time window
selects (it keeps its dates and selects by shifted dates). The log's span
grows by up to 2N weeks.

The step applies **first, on the whole log**, before the rename and every
other filter, so the numbering never depends on another filter and every
view, export and bundle shows only pseudonyms. Shifting dates keeps every
duration, ordering and weekday: the whole-log shift changes no metric,
and the per-case shift only those that compare cases over calendar time.

**Working time and the business calendar.** On the working clock, the
calendar's holidays move with the dates, by the whole-log shift (in the
app, the exported pipeline and a shared bundle's calendar), so a holiday
still closes the days it closed and working time is measured as before.
The only difference left is daylight saving: its changes fall on other
dates in the shifted year, which can move an hour of working time around
a change. **With a per-case shift**, each case moves further by its own
weeks, which one calendar cannot follow: working-time measures are then a
close approximation, because the holidays no longer line up exactly with
every case (the Privacy tab says so). Turn the per-case shift off for exact
working time. Costs are not affected: they are priced before the shift.

The values the other filters name are restated when the step is switched
on, changed or off: an ƒ condition comparing a pseudonymised attribute
(`attr("Channel") == "Web"` → `attr("Channel") == "Channel 2"`) and the time
window's bounds when dates move.

**The mapping** (original → pseudonym, CSV) is a download in the Privacy
tab, for you to re-identify findings. It is never put in a project, a
bundle or an export.

**Save… › Bundle**: *Pseudonymise cases, people and chosen attributes
first* turns the step on (case IDs and resources) and re-mines. When the
step is on, the bundle ships the **pseudonymised log** (as
`<name>-pseudonymised.csv`, before every other filter, so the filters still
work when it is reopened) and a project whose filters no longer contain the
privacy step, never the original log. A settings-only project keeps the
privacy step, to be reapplied to your own copy of the log.

A table's mapped columns are not kept twice: the case id, activity and
timestamp are read into the standard columns and their source columns
(`Ticket`, `Action`, `Done`) are dropped, in CSV, Excel and Parquet alike,
by the app and the exported pipeline. So the original case id never
travels beside its pseudonym. Every other column follows its own action:
two attributes that happen to hold the same values are still two (a
dropped one stays dropped, a kept one is not rewritten). A family's value
selection is stored in pseudonyms, label by label.

A **cost model and business calendar** in the bundle name the pseudonyms
too: the rates, the calendars per role and resource, and the model's own
copy of the calendar. When the step **shifts the dates**, the model's
prices are computed on the original log and shipped in the shared log (its
`cost:model` column, the model marked `priced_in_log`): pricing the shifted
events again would read other dated rates, holidays and daylight-saving
changes, and the same event would cost something else. The recipient sees
the rates, and the **Cost model…** window shows the shipped total; Apply
without a change keeps those prices, and a change re-prices the shared log
on its shifted dates (the window says so, with both totals).

The **exported Python pipeline** is for whoever holds the original log: it
reads that log and pseudonymises it itself, and it prices the events first,
so a cost model or calendar naming people appears in it with their **real
names** (and rates). Share the bundle, not the script, with anyone who
should not see them.

The pseudonyms are deterministic for a given log and settings, so a project
reopened on the same log gets the same names. They are numbered, never
derived from the original value: a short hash of a claim number or a name
can be brute-forced back.

## In Python

```python
import pm4py_ucm

log, mapping = pm4py_ucm.pseudonymise(
    df, cases=True, resources=True, roles=False,
    attributes={"case:Name": "drop", "Channel": "pseudonymise",
                "amount": "bin"},
    time_shift=True, case_jitter=4, seed=20261203)
mapping.attrs["weeks"]          # the whole-log shift, e.g. -1183
mapping[mapping.column == "(case shift)"]   # each case's own shift
```

`pm4py_ucm.util.privacy.translate_formula(expr, mapping)` and
`shift_time_text(text, weeks)` restate an ƒ condition and a date. The
exported Python pipeline applies the same step from its `FILTER_SPEC`.

A test (`tests/test_privacy_leaks.py`) pseudonymises the claims sample and
searches every export for an original case ID or resource name: the
`.jucm`, BPMN, family report, hand-over network, dashboards payload, bundle
(with a cost model and calendar naming people) and Python script (without
them: see above).

Idea credited to the authors of logprep4pm (`anonymizeCaseIDs`, inspired in
their words by Disco).

## Where an uploaded log goes

Pseudonymising in the app happens **after** the upload: the server has
already received the original log. So where the app runs matters.

| Where the app runs | What happens to the log |
|---|---|
| **Your own machine** (`streamlit run web/streamlit_app_v7.py`) | It never leaves the machine. Results stay cached until the app stops. |
| **The public app** (Streamlit Community Cloud) | It is sent to a server in the United States, run by Streamlit (Snowflake), not by the authors. It is held in memory, and in temporary files deleted as soon as they are read. It is not stored, logged or sent anywhere else, and the app has no usage tracking. What is computed from it **expires after 2 hours**. |
| **A server of your own** | As the public app, on your server; you set the expiry (below). |

The window that takes a log says which of the three applies.

What the expiry does and does not do:

- Every cached result (the parsed log, the models, the statistics)
  carries the same expiry, counted from when it was computed. After it,
  the result is no longer served, and its memory is freed the next time
  the app computes something of the same kind. A deployment nobody uses
  is put to sleep by the host, which frees everything.
- The log of an **open** session stays with that session until its
  browser tab is closed. A session left open longer than the expiry keeps
  working; the app recomputes what expired.
- Results are shared between visitors only by content: another visitor
  gets yours only by uploading the very same file.
- Recent projects and dashboards are kept in **your browser**
  (`localStorage`), as settings without the log.

Set `PM4PY_UCM_CACHE_TTL_MINUTES` to choose the expiry on any deployment
(`0` = never). Without it: 120 minutes on Streamlit Community Cloud,
never elsewhere. A value that is not a finite, non-negative number
(`soon`, `-5`, `nan`, `Infinity`, `1e999`) is ignored: the deployment
keeps its default, so a typo never keeps logs forever on the public app.

**For personal or confidential data, do not use the public app.** Run the
app locally, or pseudonymise with `pm4py_ucm.pseudonymise` (below, under
*In Python*) and upload the result. If you analyse data about people,
the duties of the law you are under (a legal basis, a notice to the people
concerned, limits on monitoring employees, agreements for transfers
abroad) are yours: the tool cannot meet them for you, and this page is
not legal advice.
