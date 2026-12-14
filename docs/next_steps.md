# 🧭 Next steps (#194)

An amber **Next steps** button, the view bar's **Guide** group (under the
two view dropdowns on a narrow window), opens a window that suggests what
to try next:

- **the journey** — Suggested now › Open › Prepare › Mine › Explain ›
  Compare › Share; a stage shows ✓ once done, the first one not done is
  highlighted. **Click a stage** to see all of its steps: those suggested
  now (with their evidence), those done (and what was done), and the others
  with when they become useful — each with its button, so every step can be
  entered again and every feature found;
- **suggested now** — up to four cards, each with a title, one sentence,
  its **evidence** (why it is shown, in this log's own numbers) and a
  button that opens the view or window it is about;
- **in this view you can also** — the open view's other features;
- **learn** — the walkthrough, the metrics, privacy.

**In every view and window** a collapsed amber panel, *🧭 Next steps
here*, lists that place's cards: those that apply now with their evidence
and button, then the others in one line each (done, or when they become
useful). In a window, a card for another tab of the same window switches
tab in place; one that opens another window or view leaves this one.

**Before a log is open**, the start page shows three samples to open in
one click (Insurance claims, Customer refunds, Procure to pay), a gallery
of what the tool does (real screenshots, cropped to their subject), and the
journey.

**Evidence from this log.** Cards quote what the run has already computed
or what one cached pass over the filtered log gives: the slowest activity
and its median service (or waiting) time, the share of cases that redo an
activity, the activity that costs most, the share of the most common path
and how many paths cover 80%, the strongest hand-off between two
performers, the busiest performer, the attribute value that changes the
cycle time most (e.g. *Email* cases 2.3× slower than *Online*), the span of
the log and its cycle-time outliers. The four suggested cards go to four
different places when they can (variety first, then order).

Plain rules, no AI: deterministic, and every card says why it is there.
The guide never acts by itself: nothing changes until a button is
clicked. Opening the window computes nothing new; it reads what the app
already has (the filtered log's shape, cached per filter; the mined model's
fit and size; which views were opened; what was saved). The split advisor
runs only from its own window; the guide uses its verdict once it has run.

## Changing what it suggests

Everything is in one table, `web/ucm_app/guide.py`:

| To change | Edit |
|---|---|
| the order of the journey | `STAGES` |
| when a stage counts as done | `STAGE_DONE` (a stage with no card to offer also counts as done) |
| a card's text, condition or button | its row in `RULES`: `title`, `why`, `when` (returns the evidence, or `None`), `action` (`view`, `window`, filter `tab`, settings to `set`), `condition` (a few words, for the model and for "Suggested when"), `done` (what was done, for the stage page), `where` (the other views and windows whose panel shows it) |
| the numbers the cards quote | `log_facts` / `_context_facts` (one pass over the filtered log, cached per filter) |
| the order of the cards | the order of the rows: cards of the stages not done come first, in stage order, then in table order |
| the granularity | add, split or merge rows |
| a threshold | the named constants above the rules (`MANY_ACTIVITIES = 30`, `VARIANT_RATIO = 0.2`, …) |
| the view features, the links | `VIEW_FEATURES`, `LEARN` |

`tests/test_guide.py` checks the table (every action lands on a real view,
window or filter tab; every rule can fire; the rows follow the stages) and
the rules on ClaimsPaymentLog, CitizenJourneys and Procure-to-Pay.

## The interface

The Streamlit side is one module,
[`guide_ui.py`](../web/ucm_app/guide_ui.py) (#312): `dialog(facts, view)`
is the window, `inline(ctx, here)` the panel a view or a window ends with,
and `do(rule_id, facts)` what a card's button does (set what the rule
sets, then ask for its view and window, which open on the next run). The
script hands the window this run's facts; the panel reads those kept from
the run before. The module keeps nothing of a session in a module
variable, and can be drawn by itself from a few lines
(`GUIDE_UI` in [`tests/test_v7_guide_facts.py`](../tests/test_v7_guide_facts.py)).
Every window of the app ends with `inline`, which is why this interface
left the script before the windows do.

## Where the facts come from

The facts are a pure function, `guide.facts`: it takes the log's shape
(`guide.log_facts`, cached per filter), what the run holds and what the
session keeps as named arguments, and returns the mapping the rules read.
It reads no session and no script variable
([`tests/test_guide_facts.py`](../tests/test_guide_facts.py)).

The app script says what it holds once, in a record, `guide.Run`: the
log, the filter in force, this run's model and the settings it was mined
with. `_guide_facts(run)` in `app.py` calls the two cached functions with
it, adds what the session keeps, and calls `guide.facts`. A run computes
the facts at up to three places, and each sees what the script holds
there:

| Where | For | What it sees |
| --- | --- | --- |
| Just before the view bar, in `_tut_facts` | the tutorial's tick | The model of this run. Not the dashboards, which the script gathers after the bar (`dash_snapshot` is empty in the record there; the tutorial counts them from the session). Not the view this run shows, which Next steps notes once the bar is drawn. |
| After the project's settings are gathered | the Next steps window, when asked for | The record completed with the dashboards, and the view shown. |
| Under the view's title | the panel of the view, and the panels in the windows of the **next** run (`_guide_facts_last`) | The same. |

The tutorial reads these facts and adds its own
([tutorial.md](tutorial.md), *The order of a run*). The two share
observations, not rules: a project saved or opened counts as saved here,
while the tutorial's Save mission wants a download of this log's project.

### Session keys

Who owns each key of the session these facts touch, in the form of the
table in [tutorial.md](tutorial.md) (both are parts of one table, to be
reviewed as a whole in #315). All are per browser session; none is saved
in a project.

| Key | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- |
| `_guide_views_seen` | The views shown in this session, on any log: a set. | The script, once the view bar is drawn. | `_guide_facts` (the fact `views_seen`). | The session; never reset, another log included. |
| `_guide_ever_saved` | A project was saved or opened here. | `_remember_project` (a project download's callback; the Open window when it opens a project). | `_guide_facts` (the facts `ever_saved`, `saved`). | The session; never reset. |
| `_guide_saved_fp` | The fingerprint of the settings when that happened. | `_remember_project`. | `_guide_facts` (the fact `saved`). | Replaced at each save or opening. |
| `_guide_cfg_fp` | The fingerprint of the settings as they are. | The script, after gathering the project's settings. | `_remember_project`, `_guide_facts`. | Replaced on every run with a log. |
| `_guide_split_verdict` | The split advisor's first suggestion: `(attribute, verdict, what it ran on)`, the last being the filter, the log's hash and its column mapping (`guide.population`). | The script, when the Split window opens; removed there when the advisor suggests nothing or fails. | `_guide_facts` (the fact `split_verdict`) and the Split window's panel, both through `guide.verdict_for`: only while the filter, the log and the columns are those it ran on. | Kept in the session, but silent once the filter, the log or the columns change; replaced when the advisor runs again. |
| `_guide_facts_last` | The facts computed under the view's title. | The script, on every run with a log. | `_guide_inline` (the panels of the views and of the windows). | Replaced on every run with a log; a run without one leaves the last in place. |
| `_guide_facts_for` | What those facts are about: the filter, the log's hash and its column mapping (`guide.population`). | The script, with `_guide_facts_last`. | `_guide_inline`. A panel shows nothing when the open log is another one (a window drawn in the run that opens a log). The Split window's panel also wants the same filter and columns, and shows the verdict of the run it opens in: the advisor has just run, and the kept facts are those of the run before. | As `_guide_facts_last`. |

## The journey as a Use Case Map

```
python tools/guide_journey_ucm.py design/194-next-steps
```

generates the journey from the same table: a root map (Open › Analyse ›
Share), an *Analyse* loop of the four analysis stages (a finding sends you
back to the filters), and one plug-in map per stage whose OR-fork has a
branch per card, labelled with the rule's condition. It writes a `.jucm`
for jUCMNav and one SVG per map, so the model always shows what the app
does.

## The rules

Generated from `RULES` (`python tools/guide_journey_ucm.py --docs` prints this table); a test checks every card is listed.

| Stage | Card | Suggested when | Opens | Also shown in |
|---|---|---|---|---|
| Open | Open a log | no log open | Open… |  |
| Open | Map the table's columns | table log, columns not mapped | Open… |  |
| Prepare | Keep complete cases | 1-30% of cases start or end rarely | Filter the log… › Cleaning |  |
| Prepare | Collapse repeated events | an activity repeats in a row | Filter the log… › Cleaning |  |
| Prepare | Merge near-duplicate activities | near-duplicate activity names | Rename activities… | Filter the log… |
| Prepare | Focus on the main activities | more than 30 activities | Filter the log… › Activities | Model |
| Prepare | Keep the main variants | variants > 20% of cases | Filter the log… › Variants | Scenarios |
| Prepare | Look at one period | the log spans more than 18 months | Filter the log… › Time window | Dashboards |
| Prepare | Set the extreme cases aside | slowest 5% > 5× the median | Filter the log… › Cycle time | Dashboards, Model |
| Prepare | Focus on one segment | case attributes, no ƒ condition | Filter the log… › Cases (ƒ) | Dashboards |
| Mine | Mine the map | not mined yet | Model |  |
| Mine | Drop infrequent paths | map > 80 elements | Model | Custom decomposition |
| Mine | Split the map into sub-maps | one map > 60 elements | Custom decomposition | Model |
| Mine | Show who does what | performers in the log, none on the map | Log columns & costs… | Model, Organisation |
| Mine | Use the cost columns | cost-like columns, none used | Log columns & costs… | Model, Organisation, Dashboards |
| Mine | Price the work with hourly rates | performers and durations, no cost | Cost model… | Model, Organisation, Dashboards |
| Mine | See it in BPMN | a model is mined | Model |  |
| Mine | See it as a Use Case Map | the model is shown in BPMN | Model |  |
| Explain | Look at the cases that do not fit | fewer than 95% of the cases fit | Model |  |
| Explain | See where the time goes | heat-map off | Performance overlay… | Model |
| Explain | Price the process | cost columns mapped | Organisation | Model, Performance overlay…, Log columns & costs… |
| Explain | Who hands work to whom | several performers | Organisation | Model |
| Explain | Find the rework | 5% of cases redo an activity | Performance overlay… | Model, Dashboards |
| Explain | Read the main paths | a model is mined | Scenarios |  |
| Explain | Start from a suggested dashboard | no dashboard yet | Dashboards | Model |
| Explain | Add and arrange widgets | a model is mined, Dashboards visited | Dashboards |  |
| Explain | Set targets | a dashboard exists | Dashboards |  |
| Explain | Pin a view to a dashboard | a model is mined | Model | Dashboards, Organisation |
| Explain | Explain the choices | case attributes | Scenarios |  |
| Explain | Find the costly step | one activity > 25% of the cost | Performance overlay… | Model, Organisation |
| Explain | The strongest hand-off | hand-offs between performers | Organisation |  |
| Explain | Each performer's profile | several performers | Organisation |  |
| Explain | Replay or simulate | a model is mined | Scenarios |  |
| Explain | Measure what matters to you | a model is mined | Dashboards |  |
| Explain | Refine the filters | fitness < 80%, no filter | Filter the log… › Variants | Scenarios |
| Compare | A value that changes everything | one value 1.5× slower than another | Family | Dashboards, Model, Split by attribute… |
| Compare | Ask the split advisor | a case attribute with 2-12 values | Split by attribute… | Model, Family |
| Compare | Split by attribute | advisor: split | Split by attribute… | Model, Family |
| Compare | Compare a family of models | advisor: one process, variations | Family | Split by attribute…, Model |
| Compare | Share the family as a report | Family view visited | Family |  |
| Compare | Compare two members | Family view visited | Family |  |
| Share | Pseudonymise before sharing | people named, privacy off | Filter the log… › Privacy | Save… |
| Share | Save your work | unsaved changes | Save… |  |
| Share | Export the model | saved | Save… | Model |
| Share | Redo it in Python | a model is mined | Save… |  |
| Share | Send it with its log | a model is mined, never saved | Save… |  |
