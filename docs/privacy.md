# Pseudonymising a log before sharing (#186)

PM4Py-UCM makes analyses easy to share: bundles with the log inside, `.jucm`
and BPMN files, the family report, dashboards, the hand-over network,
the Python export. Most of them carry
identifying data from the log: case IDs (claim, patient or citizen
numbers), the names of the people who did the work (and, through the
hand-over and cost views, how each of them performs), and case attributes
that may be personal.

**Pseudonymisation is not anonymisation.** It replaces names with numbers.
A rare path, a small group or an exact duration can still point to a
person, so the people you share with must still be trusted with the data.

## What is hidden, and what is not

In short, for whoever has to decide whether a file can be given to someone:

| In the log | With the privacy step of the web app | With a protected assistant (`--protected`) |
|---|---|---|
| Case numbers (patient, claim, citizen) | Replaced by *Case 1, Case 2…* | Replaced |
| Names of the staff | Replaced by *Resource 1…* | Replaced |
| Roles, services, sites and other text | Kept, unless you choose otherwise | Replaced, or left out |
| **Names of activities** (*Review by Dr. X*) | **Kept.** The Save window lists them for you to read | Replaced by a number, unless you approved them |
| **Names of columns** | **Kept.** Listed too | Replaced by a number, unless you approved them |
| Numbers (age, dose, result) | Kept, unless you choose otherwise | Put in ranges. A number that stands for a member of the staff is replaced like a name |
| Costs | Kept, unless you choose otherwise | **Kept exactly** |
| Yes or no (*urgent: True*) | Kept, unless you choose otherwise | **Kept** |
| The state of an event (`lifecycle:transition`) | The words of the standard are kept (*start*, *complete*). Any other text is replaced | The same |
| Dates and times of the events | Kept, unless you ask to shift them | **Kept** |
| The path of each case, and how long it took | **Kept** | **Kept** |

**What can still point to someone.** The last two rows above all. If one patient had
surgery twice in a week, whoever knows that finds the case, and then sees all
the rest of it: when it began, where it went, how long it waited. The same goes
for the only case of a small service, for a very long stay, and for two answers
that differ by one case. Removing names does not change this, and neither does
a minimum number of cases. *Protected* means that names are replaced. It does
not mean that nobody can be recognised.

### The names of activities and columns (#382)

**In the web app.** While the privacy step is on, *Save…* lists the names of
the activities and columns that the shared files can hold (those of the whole
log: a filtered file can hold fewer). Those that share a word
with the name of a performer come first, then the activities of fewer than five
cases. These are reasons to look, not proofs, and a name without either can
still name someone. *Rename activities…* changes them. The bundle and the
filtered log then hold the new names only: the bundle's log is already renamed,
and the list that gives the old names beside the new ones is not in it. The
*Settings only* file and the Python pipeline do hold that list, since they are
applied to your own copy of the log. Do not share these two.

**For an assistant.** The names have to be settled before the assistant sees
anything, so they are in a file that is given when the server starts:

1. `pm4py-ucm-mcp --workdir FOLDER --list-names LOG names.csv` writes the names
   of a log to a new file, those to look at first at the top. It starts no
   server and sends nothing anywhere.
2. In the column `new_name`, write the name to show. Write the same name again
   to approve it as it is. Leave it empty if you do not approve it.
3. Start the server with `--protected --names names.csv`.

Keep that file to yourself: it is the only place that links old and new names.
No tool of the server opens it, and no exported file repeats it. Two activities
can only get the same new name if both rows have `yes` in the column `merge`,
because merging them changes the model. An activity that already has that name
is not merged with them unless it has such a row too: a protected server gives
it a number, and any other refuses to open the log. A new name cannot be the old
name of another row that changes.

A number never takes a name that is in the names file: a log saved under its
new names opens again with the same ones. The numbers belong to one log and one
names file. In next month's log,
*Activity 3* can be another activity: do not compare two logs by these numbers.

## In the app

*Filter the log… › Privacy*, the first tab:

| Setting | Becomes | Numbered by |
|---|---|---|
| Case IDs (on) | `Case 1 … Case n` | when the case starts (its earliest start, after any per-case shift), ties in log order |
| Resources (on) | `Resource 1 …` (`org:resource`) | events, busiest first |
| Roles (off) | `Role 1 …` (`org:role`) | events, most first |
| Each other attribute | *keep*, *drop*, *pseudonymise* (`<name> 1 …` by frequency), *bin* (numbers into five quantile ranges) or *keep numbers only* (amounts as they are; a word among them, which can be a name, is left out) | — |
| Shift dates (off) | every date column moved by a whole number of weeks, so the first event falls in the week of 3 January 2000 | — |
| …and each case by ± N weeks (0 = off) | each case moved, on top of that, by its own random whole number of weeks between −N and +N | — |

The numbers of the cost columns are always kept. A cost column that also holds
text is listed, for *keep numbers only*. A column used by a split, the family or
a custom performer attribute can be pseudonymised but not dropped, binned or
reduced to its numbers. A performer column of your own (not `org:resource`) is
pseudonymised from the attribute table.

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

**What a protected bundle leaves out.** Two things, both said in the
Save window before the download:

- **Your dashboards.** A dashboard's filters and segments hold values
  typed against the original log (a performer's name, a case id). Kept as
  they are, they would put those values back beside a log that no longer
  has them, and would match nothing; rewritten blindly they could be
  wrong, since *Resource 1* may be a pseudonym or a real name. So a
  protected bundle carries no dashboard. Yours stay in your browser, and
  an ordinary bundle carries them as before.
- **Rates and shift assignments for people who are not in the log.** A
  rate sheet shared by a team, a shift for someone who has left: a name
  that matches no one in the protected log has no pseudonym to become,
  and is not written. The window says how many. A role or an attribute
  you chose to keep is kept under its own name.

**The step protects a file, not a way of working.** It covers the log the
bundle carries and the settings that name its people. It does not vouch
for everything a project can hold, today or after a later feature. To
hand protected data on, the surer file is the filtered log itself
(**Save… › Filtered event log**, with the step on).

**Opening that file in the same session.** A cost model and a business
calendar belong to the session, not to a log, and name people. When a log
is taken after a protected one, they are **not carried over**: the new
log starts without them, and the page says so. (With the privacy step
off, they follow from one log to the next, as before; a project always
sets its own.) This holds when the step is still on and the new file's
content differs: check the settings yourself after switching the step off
or reopening the same file. Dashboards are kept in the browser per file
content, whatever its name: a file you opened before finds its own again.

**Dashboards while the step is on.** The protected data has **a set of
dashboards of its own**. A dashboard holds values typed against the data
it was made on: a filter `resource is River`, a segment, a title. Shown
on the protected log, such a filter would select nothing, or worse the
wrong people: if someone is really called *Resource 1*, a filter for that
name would select whoever was given that pseudonym. So with the step on,
the Dashboards view opens on a new set (it starts from the proposed
Overview) and says so; the dashboards you made on the original log are
not shown, are kept, and come back when the step is off. Other privacy
settings, or another column mapping, are another set again. What *Export
HTML*, *Export all*, the session report and *Save definition* write is
the set on screen.

A project opened with the step on restores its dashboards only if they
were saved from that same protected data; otherwise they are left out and
the project's notes say so. A value you type yourself into a dashboard
made on protected data (a title, a note) is of course written as typed.

**A definition file belongs to its data too.** *Save definition* on
protected data writes a mark of that data into the file (opaque: it names
neither the file nor the privacy settings). *Load definition* applies a
file only on the data it was made on: a definition saved on the original
log, an older file without a mark, or one made under another privacy
mapping or column mapping leaves the dashboard as it was and says why;
so does a protected definition loaded on the original log. Build the
dashboard again on the data in front of you. Without the privacy step,
definitions stay portable from one log to another, as before. The mark
guards against a mix-up; it proves nothing about who made the file.

A **cost model and business calendar** in the bundle name the pseudonyms
too: the rates, the calendars per role and resource, and the model's own
copy of the calendar. When the step **shifts the dates**, the model's
prices are computed on the original log and shipped in the shared log (its
`cost:model` column, the model marked `priced_in_log`): pricing the shifted
events again would read other dated rates, holidays and daylight-saving
changes, and the same event would cost something else. The same is done
whenever pricing the shared log again gives other amounts, as when a
performers' column that the rates name was dropped or put in ranges. If the
step itself drops or changes `cost:model`, as when a log that came with prices
is shared again without them, that choice goes first: neither the prices nor
the cost model are in the bundle, and the window says so. A column that keeps its names and holds some that a CSV
file does not tell apart, such as `007` and `7`, stops the bundle if a rate or a
shift depends on them: pseudonymise that column. The recipient sees
the rates, and the **Cost model…** window shows the shipped total; Apply
without a change keeps those prices, and a change re-prices the shared log
on its shifted dates (the window says so, with both totals).

The **permissions** of the authorisation check name the pseudonyms the
same way (roles too when the step hides them). On a protected column a
name is translated **only through the mapping**, by its typed value (a
numeric `42.0` is the person `42`): a permission for someone the
protected log does not hold is left out, never written under its own name
and never taken for a pseudonym (a real `Resource 1` would otherwise
grant whoever got that pseudonym). Its activity **stays checked**, so the
recipient's check can find more violations than the sender's: the Save
window counts those rows (with the rates and shifts) and names the
activities left with no one permitted, and the shipped permissions carry
the count (`left_out`), which the recipient's *Authorisation* tab and
window state. The Organisation tab and the exported pipeline follow the
same rule (`metrics.md` §12.4); the pipeline's
`authorisation_by_activity.csv` lists only the pseudonyms. A role or
resource column the privacy step is asked to hide counts as protected even
when the log lacks it (another column mapping, say), so a permission
naming someone in it is left out as well. A blank or space-only role or
resource is a missing one: it gets no pseudonym, and its events are
undetermined rather than violations.

The typed value is known while the session holds the mapping. A mapping
read back from its CSV file has only text, so a column holding both the
number `42.0` and the text `"42.0"` reads both as the person `42`; the
app never reads the file back, and a log read from CSV has only text.

The **exported Python pipeline** is for whoever holds the original log: it
reads that log and pseudonymises it itself, and it prices the events first,
so a cost model or calendar naming people appears in it with their **real
names** (and rates). Share the bundle, not the script, with anyone who
should not see them.

The pseudonyms are deterministic for a given log and settings, so a project
reopened on the same log gets the same names. They are numbered, never
derived from the original value: a short hash of a claim number or a name
can be brute-forced back.

## The export check (#264)

Before a log leaves, **Save…** can say what the file contains and what
in it could still point to a person. It is **off by default**: turn on
*Export check: list what the bundle and the filtered log contain* in the
window (it stays on for the session). Until then nothing is read or
computed for it, and no other view ever runs it. On, it reads the log the
file carries once (about a second on the 78,000-event claims sample;
cached). The bundle's card and the filtered
log's card then each carry one line (*Export check: 1 thing to look at, 2
notes*); *Export check: what these files contain*, below them, has the
detail for each: every column with its **treatment** (original,
pseudonymised, kept, binned, shifted, dropped), whether it is a case or
an event attribute, its number of distinct values and one value as the
recipient will see it, then the findings, each with its remedy.

| Finding | When | Level |
|---|---|---|
| Original identifiers | case IDs or `org:resource` not pseudonymised | to look at |
| Dates | left exact | to look at |
| | moved by the whole-log shift only (one known date undoes it) | note |
| Free text | a kept text column where more than half the values belong to a single case; with a single value, one that reads like a sentence (three words or more) | to look at |
| Exact numbers | the same for a kept numeric column (an amount) | to look at |
| Small groups | values of an attribute, a resource or a role shared by fewer than **k** cases | to look at |
| Rare paths | variants followed by fewer than **k** cases | note: usual in a real log |

**k** is *Smallest group (export check)* in *Filter the log… › Privacy*,
5 unless changed, saved in the project. Changing it changes what is
flagged, never the log, and re-mines nothing.

What the check is and is not:

- It **informs**. No download waits for it and nothing is changed for
  you: each finding names where to act (the Privacy step, a filter).
- A column's treatment is **read from the privacy settings**, never
  guessed from its values: case IDs that happen to read *Case 1* are
  reported as original unless the step says it pseudonymised them. In
  Python, settings that leave a flag out take `pseudonymise`'s defaults
  (cases and resources on).
- The bundle's check is read from **the log the bundle writes**,
  including the column of frozen prices when a cost model sits behind a
  date shift.
- An event without a case id is counted in the events and in no group.
- It looks at **one column at a time**. A case that is alone on a
  *combination* of attributes (the only Web claim from region 4 above
  900) is not found. Neither is a person recognisable from an exact
  duration.
- Roles left as they are are not reported as identifiers (they are often
  fine to share); a role held by few cases is a small group.
- The cost columns are listed and not examined.

**The bundle and the filtered log are two different files.** The bundle
carries the whole log behind the privacy step, **before** the other
filters (so they still work when it is reopened): cases the filters leave
out are inside, and the check of the bundle runs on that whole log and
says so. The XES and CSV of *Filtered event log* carry the log after
every filter and after the infrequent-path pruning. To share only the
filtered cases, send the filtered log.

### What each file contains

| File | Event data | Names of people | Else |
|---|---|---|---|
| Settings only (`.ucmproj.json`) | none | those a cost model or a calendar names, and values a filter names | every setting, with the old names of renamed activities; the privacy step, to reapply to your own copy of the log |
| Any project file, with *Include my tutorial progress* ticked | as above | as above, plus the learner's optional name | plus the tutorial's progress: a random learner id, the missions done and their timestamped history |
| Bundle, privacy off | the log as you opened it | as in the log | the settings |
| Bundle, privacy on | the whole pseudonymised log, before the other filters, with its activities already renamed | pseudonyms, in the log and in the cost model and calendars | the settings without the privacy step and without the list of renamed activities; never the mapping |
| Filtered event log (XES, CSV) | the log after every filter and the pruning; pseudonymised when the step is on | as the step leaves them | nothing |
| Mapping (`.csv`, Privacy tab) | none | **original → pseudonym**, for every pseudonymised value | each case's date shift. Keep it to yourself |
| Python pipeline (`.py`, `.ipynb`) | none: it reads the original log | **real** names and rates of a cost model or a calendar | every setting |
| Model files (`.jucm`, BPMN, SVG, PNG) | none per case: counts, times and costs per element | performers as the model shows them (pseudonyms when the step is on) | activity names |
| Hand-over network (SVG, CSV) | none per case: counts and delays per pair | performers, as above | |
| Dashboard page (`.html`) | every case's events and case attributes, encoded for the page, **without case IDs**; and the definitions of the dashboards on screen (filters, segments, titles), as written | performers in the data, as above; with the step on, the dashboards are the protected data's own set, so their definitions were written on pseudonyms | the dashboards |
| Family report (`.html`) | none per case: statistics and variants per member | none | the attribute values that name the members |

A page that carries every case (the dashboard page) can show small
groups through its own filters: the export check does not cover it.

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

```python
report = pm4py_ucm.export_check(
    log, {"cases": True, "resources": True, "time_shift": True},
    min_group=5, cost_columns=["Cost"])
report.columns        # column, treatment, level, distinct, sample
report.findings       # Finding(kind, column, message, remedy, level, ...)
print(report.to_text())
```

`export_check` takes the log **as it will be written** and the settings
that were applied to it (the keyword arguments of `pseudonymise`, or
`None`). The exported pipeline calls it on the filtered log and writes
`export_check.csv` (`PRIVACY_MIN_GROUP` is the smallest group), only when
its `FILTER_SPEC` has the privacy step.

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
| **A server of your own** | As the public app, on your server; you set the expiry (below). The app has no sign-in and does not separate users: [`deployment.md`](deployment.md) says what is yours to provide. |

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
  (`localStorage`), as settings without the log. So is the tutorial's
  progress: the missions done, your own tutorial events with their
  times, and the name you may have typed for the summary. A saved project
  carries that progress only when *Include my tutorial progress* is ticked
  in **Save…** (off by default): the settings file and the bundle, also a
  pseudonymised one, then hold the learner id, that name and the history.
  It says who did the tutorial, not anything about the log.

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
