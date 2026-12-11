# The in-app tutorial

The web app (V7) has a tutorial of its own: short **missions** and longer
**case files** on the bundled insurance claims sample, each checked by the
app. It is for a newcomer who does not want to start with Python and the
notebooks. Umbrella issue: #293.

It is separate from 🧭 Next steps. Next steps suggests what to do on *your*
log; the tutorial teaches on *one* log, the claims sample (and its wide
version, `ClaimsWide`, for the table conversion). It has its own button
(purple, beside Next steps), its own window and its own state. Purple is
the tutorial's colour and is used by nothing else in the app.

## For a learner

- **Start page**: the card *Prefer to learn by doing?* opens the tutorial.
  Nothing forces it.
- **Tutorial window**: the six stages of the journey (Open, Prepare, Mine,
  Explain, Compare, Share), three missions each, then the case files. Take
  them in any order.
- **A running mission** shows in a purple strip above the view: what to
  do, what the app has detected, and a question with a few answers to
  choose from. *Collapse* folds it to one line; *Skip* goes to the next
  mission; *Leave the tutorial* closes it and keeps your log as it is.
- **My journey** (second tab of the window): the tutorial drawn as a Use
  Case Map, six badges, and the files below.

Starting a mission opens the claims sample when another log is open; the
window says so before you click.

### Keeping your progress

Progress lives in the browser session: it is gone when the page is
reloaded. Three downloads under *My journey* keep it:

| File | What it is |
|---|---|
| **Progress file** | What is done, and the events. Load it later, or in another browser, with *Load a progress file…*; loading adds to what is already done. |
| **Summary** (HTML) | A readable page: counts per stage, badges, and one row per completed mission with its start, its end and its answers. Print it to PDF from the browser. |
| **Activity log** (CSV) | One row per event, with its time. |

The progress file is lightly scrambled (compressed, then base64) so that it
is not edited by accident. This is **not** a security feature: nothing is
signed or verified.

### The activity log as an event log

Columns: `learner`, `mission`, `stage`, `event`, `timestamp`, `detail`.
The events are `opened`, `detected` (the app saw the state the mission asks
for), `answered` (with the choice, right or wrong), `show_me` (the
mission's button was used), `skipped`, `left` and `completed`. The learner
id is random; a name is optional and only printed on the summary. Times are
those of the computer running the app, in UTC.

Logs collected from a class, concatenated, open in PM4Py-UCM through the
column mapping, with `learner` as the case and `timestamp` as the time:

- activity = `mission` gives the learning paths;
- activity = `event` shows behaviour inside the missions (retries, leaving).

## For a maintainer

The catalogue is data in [`web/ucm_app/tutorial.py`](../web/ucm_app/tutorial.py),
a module without Streamlit, like `guide.py`:

- a `Mission` has a stage, an instruction, an optional button (a
  `guide.Action`: a view and/or a window), an optional **state check**
  (`done`, a predicate on the facts) and optional `Question`s;
- a `Question` returns its options and the right one **from the facts**.
  Nothing is typed in: the activity numbers come from
  `compute_performance_stats`, the source of the Performance overlay, on
  the log as the filters leave it;
- a mission is complete when its state holds and its questions are
  answered right.

The facts are those of Next steps (`_guide_facts` in `app.py`) plus the
ranked lists of `tutorial.log_facts`, cached per filter
(`logdata._tutorial_log_facts`).

To add a mission, add a row to `MISSIONS` or `CASE_FILES`.
[`tests/test_tutorial.py`](../tests/test_tutorial.py) then checks, on the
bundled sample, that its state can be reached, that each question has
exactly one right answer among two to four options, and that its button
names a real view or window.

In `app.py`: `_tut_tick` (once per run, before the view bar: detection and
completion), `_tut_strip` (the mission above the view; an ordinary
container, no overlay and no component), `_tut_dialog` (the window) and
`_tut_invitation` (the start page).

## Not built yet

- Progress kept in the browser's storage and in the saved project: for now
  it is session-only, and the progress file is the way to keep it.
- Three more case files (hand-overs, one process or several, the wide
  table as a case).
- Browser journeys that play *every* mission (#302): one journey plays one
  mission.
