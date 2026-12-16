# The in-app tutorial

The web app (V7) has a tutorial of its own: short **missions** and longer
**case files** on the bundled insurance claims sample, each checked by the
app. It is for a newcomer who does not want to start with Python and the
notebooks. Umbrella issue: #293.

![The tutorial window: missions grouped by the six stages of the journey, with the next one to start at the top](../web/PM4Py-UCM-Tutorial.png)

It is separate from 🧭 Next steps. Next steps suggests what to do on *your*
log; the tutorial teaches on *one* log, the claims sample (and its wide
version, `ClaimsWide`, for the table conversion). It has its own button
(purple, beside Next steps), its own window and its own state. Purple is
the tutorial's colour and is used by nothing else in the app.

To run it on your computer, from the repository:

```
python -m streamlit run web/streamlit_app_v7.py
```

## For a learner

- **Start page**: the card *Prefer to learn by doing?* opens the tutorial.
  Nothing forces it.
- **Tutorial window**: the six stages of the journey (Open, Prepare, Mine,
  Explain, Compare, Share), three missions each, then seven case files. Take
  them in any order.
- **A "Did you know?" tip** on the start page links to the mission that
  lets you try its feature, when there is one.
- **A running mission** shows in a purple strip above the view: what to
  do, what the app has detected, and a question with a few answers to
  choose from. A wrong answer gets a clue and another go. *Collapse* folds
  it to one line; *Skip* goes to the next mission; *Leave the tutorial*
  closes it and keeps your log as it is.
- **A completed mission** is congratulated: the strip says what the app
  saw and what you answered, why the feature matters, and where you stand
  in the stage. A stage finished earns a badge.
- **My journey** (second tab of the window): the tutorial drawn as a Use
  Case Map, seven badges (one per stage, one for the case files), and
  the files below.
- **Share that you completed it** (in *My journey*, once every mission is
  done): an image for a post, two buttons for Bluesky and LinkedIn, and
  the text to copy. See *Sharing a completed tutorial* below.

With no log open, starting a mission opens the claims sample. A log that
is open is **never replaced by itself**, whichever way the mission starts
(the window, *Skip*, *Next*): the strip names the open log, says to save
your work first, and offers **Open the claims sample**. Until then nothing
is checked: a mission counts only on the sample itself (the same bytes),
not on a log that shares its name. Three missions have you open a log
yourself and never open one for you: *Open the claims sample*, *Convert
the wide claims table* and the case file *A table that is not a log*.

Some missions want more than a state: *Keep the main variants* wants the
most frequent ones (from rank 1), *Start a dashboard* one more dashboard
than there was when the mission started, *Save the project* a download of
this log's project (a project opened does not count), and a view counts
as seen on the sample, not on another log.

A question is answered on the log as it is now. A wrong answer stays
wrong, whatever the log becomes. An answer given before a
filter changed the numbers is asked again. With *Drop the cases on removed
paths*, the counts of cases that fit are those of the cases the map was
mined on, as the line above the map gives them.

The app checks a mission whenever it runs, which is at every click. What
happens inside a view without a click reaching the app (a dashboard added
in the Dashboards view) is seen at the next one: **Check again**, in the
strip, is that click.

### Keeping your progress

Progress is kept in three places:

- **this browser** (`localStorage`): it is still there after a page reload
  or on a later visit with the same browser;
- **a saved project, when you ask for it**: *Include my tutorial progress*
  in **Save…** is off by default. Ticked, the settings file and the bundle
  (pseudonymised or not) carry your random learner id, the name you may
  have typed, the missions done and their timestamped history. Opening
  such a project brings its progress back when the session has none of
  its own (which then carries on under that learner id), or when the same
  learner saved it; somebody else's project does not change yours. Leave
  the box unticked for a project you hand out to a class or submit;
- **a progress file**, for another browser or computer.

What the window loads, resets or names is written to the browser at once,
before the window says so. A reset reaches the other tabs of the same
browser: a tab that still showed the progress forgets it at its next
click, and does not write it back. *Reset my progress…* forgets it in the session
and in the browser, not in files already saved, nor in a project of the
browser's *Recent* list that was saved with the box ticked (*Clear this
list*, in **Open…**, removes those). Three downloads are under *My
journey*:

| File | What it is |
|---|---|
| **Progress file** | What is done, and the events. Load it later, or in another browser, with *Load a progress file…*; loading adds to what is already done. |
| **Summary** (HTML) | A readable page: counts per stage, badges, and one row per completed mission with its start, its end, and how many answers it took and how many were wrong. The answers themselves are in the activity log. Print it to PDF from the browser. |
| **Activity log** (CSV) | One row per event, with its time. |

The progress file is lightly scrambled (compressed, then base64) so that it
is not edited by accident. This is **not** a security feature: nothing is
signed or verified.

### Sharing a completed tutorial

When every mission of the catalogue is done, *My journey* shows a section
to say so on LinkedIn, Bluesky or any other network (#346). "Every
mission" is the catalogue as it is at that moment, not a fixed number: a
mission added in a later version hides the section until it is done too.
There is no partial version.

- **The image** (PNG, 1200 × 630 pixels, the size of a link preview): the
  tool's logo (`web/assets/logo-240.png`, a committed small copy, so that
  drawing the card needs no Pillow), the journey with every mission
  ticked, the seven badges, the tool's name,
  the version that ran, the day of completion, the number of missions and
  the two addresses (the hosted app and the GitHub repository). It says
  the tutorial was *completed*, nothing more, and carries no name: who did
  it is said by the person who posts it. The day is that of the last
  mission's first completion, in the browser's time zone.
- **Share on Bluesky** opens Bluesky's own compose page in a new tab,
  with a short text filled in (`https://bsky.app/intent/compose?text=…`):
  the tutorial completed, what the tool is (a free, open-source process
  mining tool; Use Case Maps or BPMN models; scenarios, costs and
  hand-overs) and both addresses, within Bluesky's 300 characters.
- **Share on LinkedIn** opens LinkedIn's own share page in a new tab
  (`https://www.linkedin.com/sharing/share-offsite/?url=…`). It takes one
  address, and builds the preview from that page's title, description
  and picture. It is given the repository's address: its preview is a
  picture chosen for it, while the hosted app's is a screenshot taken by
  the host, of a page that may be asleep. LinkedIn takes no text from a
  link: paste the longer text into the post.
- **The longer text**, under the buttons, with a button to copy it, for
  LinkedIn and any other network: the same, with what sets the tool
  apart (mined decision rules and simulation, families of models, costs
  on a business calendar, hand-overs, offline dashboards, a Python
  script that repeats the analysis, the privacy step). Both texts are
  `share_text(state)` and `share_text(state, long=True)`.

Neither site attaches an image given in a link: download the image, then
attach it to the post. The app posts nothing and sends nothing: it draws
the image in the browser (the card is an SVG, made a PNG on a canvas) and
builds two links. No account, token or API.

### The activity log as an event log

Columns: `learner`, `mission`, `stage`, `event`, `timestamp`, `detail`.
The events are `opened`, `detected` (the app saw the state the mission asks
for), `answered` (with the choice, right or wrong), `show_me` (the
mission's button was used), `skipped`, `left` and `completed`. The learner
id is random; a name is optional, printed on the summary and kept with
the progress (in the browser, in a progress file, and in a project saved
with the box ticked). Like everything typed in the app, it is processed by
the server that runs the app. Times are
those of the computer running the app, in UTC. Every event has an id of
its own, so that two identical attempts in the same second stay two when
files are merged, and loading a file twice adds nothing.

Logs collected from a class, concatenated, open in PM4Py-UCM through the
column mapping, with `learner` as the case and `timestamp` as the time:

- activity = `mission` gives the learning paths;
- activity = `event` shows behaviour inside the missions (retries, leaving).

### The case files

| Case file | Features |
|---|---|
| The slow claims | Performance overlay, heat-map, rework |
| The claims that do not fit | Model, fit, non-fitting cases |
| What does a claim cost? | Log columns & costs, costs by performer |
| Who waits for whom? | Organisation, hand-over network, delays |
| One process or several? | Split advisor, Split by attribute, Family |
| Working days or calendar days? | Business calendar, Durations on Working time |
| A table that is not a log | Convert a wide table (`ClaimsWide`) |

## For a maintainer

The tutorial's code has no Streamlit in it, like `guide.py`. It is
imported under one name, `from ucm_app import tutorial`, and lives in five
modules, each importing only from those before it:

| Module | Holds |
| --- | --- |
| [`tutorial_catalogue.py`](../web/ucm_app/tutorial_catalogue.py) | The missions and case files as data, with their questions and state checks. |
| [`tutorial_facts.py`](../web/ucm_app/tutorial_facts.py) | The facts they read: the ranked lists, and what a run observed. |
| [`tutorial_engine.py`](../web/ucm_app/tutorial_engine.py) | The learner's state and its events: start, answer, skip, leave, completion. |
| [`tutorial_progress.py`](../web/ucm_app/tutorial_progress.py) | The progress file, merging, and adoption from a project or the browser. |
| [`tutorial_present.py`](../web/ucm_app/tutorial_present.py) | The activity log, the summary, the badges, the two pictures, and the card and links to share a completed tutorial. |

[`tutorial.py`](../web/ucm_app/tutorial.py) gathers their names. The app
calls everything through it, so a test that replaces a function on
`tutorial` replaces it for the app; the five modules call one another
directly.

The catalogue is data:

- a `Mission` has a stage, an instruction, an optional button (a
  `guide.Action`: a view and/or a window), an optional **state check**
  (`done`, a predicate on the facts) and optional `Question`s;
- a `Question` returns its options and the right one **from the facts**.
  Nothing is typed in: the activity numbers come from
  `compute_performance_stats`, the source of the Performance overlay, on
  the log as the filters leave it;
- a mission is complete when its state holds **on its own sample**
  (`on_log`: the fact `sample`, which the app sets by comparing bytes) and
  its questions are answered right **on the facts as they are now**
  (`solved` compares the choice kept with today's right answer);
- a mission's `why` says why the feature matters (shown on completion; a
  test wants one for every mission), and its `tips` name the start-page
  tips that lead to it.

The facts (`tutorial.facts`, see *The order of a run* below) are those of
Next steps (`_guide_facts` in `app.py`) plus the
replay's own counts (`fit_total`, `fit_cases`: not the log's case count,
which is larger once infrequent paths dropped cases), whether the privacy
step hides the performer attribute (`performers_hidden`), the ranked lists
of `tutorial.log_facts`, cached per filter and without the dropped cases
(`logdata._tutorial_log_facts`), and those of `tutorial.handover_facts`,
read from the network the Organisation view draws: once that view was
opened, and in the run that shows it (the view mines the network further
down the page than the mission's strip, so the tick asks for it first). The ranked lists are computed only while a mission with questions
is running.

Two instances of the bridge can be on a page, and Streamlit may render
one again with the arguments it had. Each render carries the session's id
and a number that only grows, and the bridge ignores a render older than
the last one it acted on. That mark is kept per tab (`sessionStorage`):
kept for the whole browser, a render in another tab replaced it, and an
old render of the first tab could then write back progress that tab had
reset. The progress and the reset token stay shared by the tabs.

The browser's copy goes through `web/tutorial_bridge`, a third invisible
component like the recent-projects bridge. It answers once per page load,
and only when the browser holds progress the app has not read (#282); a
write is never acknowledged. The Tutorial window draws a second instance
of it, so that a load or a reset inside the window is written without
waiting for the window to close. In a project, the progress is the text of
a progress file under the top-level key `tutorial`, added by the Save…
window when its box is ticked.

A start-page tip leads to the mission that names it in `tips`, by the
tip's source in `tips.sources()`; several tips may lead to one mission.
`tutorial.TIP_MISSIONS` and `tutorial.WHY` are read from the missions; a
test holds both ends of a link to what exists.

To add a mission, add one entry to `MISSIONS` or `CASE_FILES` in
`tutorial_catalogue.py`: everything about it is in that entry (its badge
follows from its stage). The full checklist, with the facts, the
curriculum, the browser journey and the documents, is in
[maintaining.md](maintaining.md#add-a-mission-or-a-case-file).
[`tests/test_tutorial.py`](../tests/test_tutorial.py) then checks, on the
bundled sample, that its state can be reached, that each question has
exactly one right answer among two to four options, and that its button
names a real view or window.

[`tests/browser/test_tutorial_missions_playwright.py`](../tests/browser/test_tutorial_missions_playwright.py)
plays every mission in a browser (#302), and fails when the catalogue has
a mission without a journey: add its steps to `ORDER` there.

### The interface

The Streamlit side is one module,
[`tutorial_ui.py`](../web/ucm_app/tutorial_ui.py) (#309). The app script
uses the eight names at its end and nothing else:

| Name | What it does |
| --- | --- |
| `facts(host, run)` | The facts of this run (see *The order of a run*). |
| `tick(facts)` | Once per run, before the view bar: detection and completion, then the browser's copy. |
| `button(layout)` | The purple button beside Next steps. |
| `strip(facts, host)` | The mission above the view: an ordinary container, no overlay and no component. |
| `dialog(host)` | The window. |
| `invitation()` | The card on the start page. |
| `start(mission_id, host)` | Start a mission (the start page's tip button). |
| `state(create)` | The learner's state in the session. |

and two session keys it sets or reads for the tutorial, `PENDING` and
`RECHECK`.

The module does not import the app script. What it asks of the app is a
`tutorial_ui.Host`, built by the script once per run: `open_sample`,
`sample_label`, `guide_facts`, `picture` and `theme`. A button's callback
that needs one of them receives the host in its arguments.

The module is imported once and shared by every session, like every
module beside the script. Nothing of a learner is kept in it: all state is
in the session (the table below). A journey with two browser contexts at
once holds this
([`test_two_learners_at_once_do_not_see_each_other`](../tests/browser/test_journeys_playwright.py)).

A mission may also be named by a topic of the curriculum
([curriculum.md](curriculum.md)), which links it to the notebook exercises
on the same subject; renaming or removing it then fails the suite until
the topic is edited.

One part of a mission is not in its entry: the three missions whose first
step is opening a log are listed in `tutorial.OPENS_ITS_LOG`, so that
starting one does not open the claims sample.

### The order of a run

The facts are a pure function, `tutorial.facts`: it takes what a run
observed as named arguments and returns the mapping the missions read.
It reads no session and no script variable, so it is imported and tested
on its own ([`tests/test_tutorial_facts.py`](../tests/test_tutorial_facts.py)).
`tutorial_ui.facts(host, run)` in `tutorial_ui.py` gathers its arguments: from
the session, from the host (the sample, the Next steps facts) and from
`run`, the record in which the script says what it holds at that
point (`guide.Run`; see [next_steps.md](next_steps.md), *Where the facts
come from*). No fact is read from the script's global variables. A run
goes in this order, written `_tutui.tick(_tutui.facts(...))` in the script,
once on the start page (no log, no record) and once just before the view
bar:

1. **The facts.** `tutorial_ui.facts` returns `{"has_log": False}` with no log,
   and two facts only when Next steps' facts cannot be read; in both cases
   nothing is recorded. Otherwise it:
   1. records the view this run shows (`_tut_note_view`), so that a
      mission asking for a view sees it in the run that shows it;
   2. counts the dashboards and, while the dashboard mission runs, keeps
      its baseline (`_tut_arm_dashboards`, the rule being
      `tutorial.dashboard_baseline`);
   3. computes the ranked lists, and the hand-over lists under their own
      conditions, only when `tutorial.wants_lists` says a mission with
      questions is running (`_tut_lists`; both are cached);
   4. calls `tutorial.facts`.
2. **The tick.** `tutorial_ui.tick` keeps the facts for the strip and the answer
   buttons, then takes in the progress an opened project carried
   (`tutorial.adopt`), evaluates the running mission (`tutorial.refresh`),
   and writes the browser's copy.
3. **The strip**, drawn from the facts the tick kept.

The facts are therefore computed on the session as the run found it,
before a project's progress is taken in. A progress file names no running
mission, so a fresh session that opens a project has none in that run or
the next, and asks for no list; a learner who reopens their own project
while a mission runs keeps that mission and its lists. This is the order
0.10.0rc7 had, held by
[`tests/test_v7_tutorial.py`](../tests/test_v7_tutorial.py); changing it
is a change of behaviour, to be made on its own.

The facts are computed once in a run, for the tick. The Tutorial window
reads the learner's state, not the facts, and opening it computes nothing
(a test counts the calls).

**Continue** in the window carries on with the running mission as it
stands: its answers, its events and, for the dashboard mission, its
baseline. A mission's own tile in the list starts it again, which is a new
attempt.

### Session keys

The keys of the session the tutorial touches, with their owners, are in
[session_keys.md](session_keys.md), beside those of the rest of the app.

## Not for marking

The tutorial is for learning, not for marking. The progress file is not
signed, the checks can be satisfied in more than one way, and nothing
stops a learner from trying every answer. The summary and the activity
log say what was done; they are not evidence of who did it, and the
image to share says the tutorial was *completed*, not that anyone was
assessed. A mission
that leaves the catalogue is dropped from the files that hold it
(*Keep the complete cases*, in previews of 0.10 only, gave way to *Keep
the main variants*).

## Not built yet

- After a page reload, the count on the start page's card shows at the
  first click, not before: the browser's answer does not run the whole
  app again (#282).
