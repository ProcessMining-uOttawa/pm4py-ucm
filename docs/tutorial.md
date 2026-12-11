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
  Explain, Compare, Share), three missions each, then six case files. Take
  them in any order.
- **A "Did you know?" tip** on the start page links to the mission that
  lets you try its feature, when there is one.
- **A running mission** shows in a purple strip above the view: what to
  do, what the app has detected, and a question with a few answers to
  choose from. *Collapse* folds it to one line; *Skip* goes to the next
  mission; *Leave the tutorial* closes it and keeps your log as it is.
- **My journey** (second tab of the window): the tutorial drawn as a Use
  Case Map, six badges, and the files below.

Starting a mission opens the claims sample when another log is open; the
window says so before you click.

The app checks a mission whenever it runs, which is at every click. What
happens inside a view without a click reaching the app (a dashboard added
in the Dashboards view) is seen at the next one: **Check again**, in the
strip, is that click.

### Keeping your progress

Progress is kept in three places:

- **this browser** (`localStorage`): it is still there after a page reload
  or on a later visit with the same browser;
- **a saved project**: the settings file or the bundle carries it. Opening
  a project brings its progress back when the session has none of its own,
  or when the same learner saved it; somebody else's project does not
  change yours;
- **a progress file**, for another browser or computer.

*Reset my progress…* forgets it in the session and in the browser, not in
files already saved. Three downloads are under *My journey*:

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

### The case files

| Case file | Features |
|---|---|
| The slow claims | Performance overlay, heat-map, rework |
| The claims that do not fit | Scenarios, non-fitting cases |
| What does a claim cost? | Log columns & costs, costs by performer |
| Who waits for whom? | Organisation, hand-over network, delays |
| One process or several? | Split advisor, Split by attribute, Family |
| A table that is not a log | Convert a wide table (`ClaimsWide`) |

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
(`logdata._tutorial_log_facts`), and those of `tutorial.handover_facts`,
read from the network the Organisation view draws once that view was
opened.

The browser's copy goes through `web/tutorial_bridge`, a third invisible
component like the recent-projects bridge. It answers once per page load,
and only when the browser holds progress the app has not read (#282); a
write is never acknowledged. In a project, the progress is the text of a
progress file under the top-level key `tutorial`.

`tutorial.TIP_MISSIONS` links a start-page tip to a mission, by the tip's
source in `tips.sources()`; a test holds both ends to what exists.

To add a mission, add a row to `MISSIONS` or `CASE_FILES`.
[`tests/test_tutorial.py`](../tests/test_tutorial.py) then checks, on the
bundled sample, that its state can be reached, that each question has
exactly one right answer among two to four options, and that its button
names a real view or window.

[`tests/browser/test_tutorial_missions_playwright.py`](../tests/browser/test_tutorial_missions_playwright.py)
plays every mission in a browser (#302), and fails when the catalogue has
a mission without a journey: add its steps to `ORDER` there.

In `app.py`: `_tut_tick` (once per run, before the view bar: detection and
completion), `_tut_strip` (the mission above the view; an ordinary
container, no overlay and no component), `_tut_dialog` (the window) and
`_tut_invitation` (the start page).

## Not built yet

- After a page reload, the count on the start page's card shows at the
  first click, not before: the browser's answer does not run the whole
  app again (#282).
