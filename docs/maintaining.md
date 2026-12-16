# Maintaining the teaching material

Guide (V7, 0.10.0). Step by step, how to change what PM4Py-UCM teaches and
shows a newcomer: the in-app tutorial's missions and case files, the
notebook exercises, the curriculum that links them, the Next steps cards
and "Did you know?" tips, and the screenshots. What each piece *is* is
described in [tutorial.md](tutorial.md), [curriculum.md](curriculum.md)
and [next_steps.md](next_steps.md); this page is the checklist.

Every command below runs from the repository's root with the suite's
`PYTHONPATH` (see [`tests/README.md`](../tests/README.md)). In Git Bash on
Windows:

```bash
W=$(pwd -W); export PYTHONPATH="$W;$W/web;$W/tests"
```

A module of `web/ucm_app/` other than `app.py` is imported once by a
running app: restart the server after editing one.

## Add a mission or a case file

The tutorial's code is pure (no Streamlit) and split in five modules, each
importing only from those before it; [`tutorial.py`](../web/ucm_app/tutorial.py)
gathers their names, and the interface is
[`tutorial_ui.py`](../web/ucm_app/tutorial_ui.py).

1. **Write the entry** in
   [`tutorial_catalogue.py`](../web/ucm_app/tutorial_catalogue.py): a
   `Mission` in `MISSIONS` (one of the six stages of `guide.STAGES`) or in
   `CASE_FILES` (`stage=CASE`, with a `story` and its `features`). Give it
   an `id` that is never reused, a `title`, a `goal`, `minutes`, and:
   - `action`: a `guide.Action` naming the view and/or window its button
     opens;
   - `done`: the state check, a function of the facts that returns a short
     sentence saying what the app detected, or `None` while the state is
     not reached (reuse the `_d_*` helpers beside it);
   - `questions`: `Question`s whose `choices(facts)` return the options
     and the right one **computed from the facts**, never typed in (two to
     four options, exactly one right), with a `hint` for a wrong answer;
   - `why`: why the feature matters, shown on completion (a test wants
     one);
   - `tips`: the sources (`tips.sources()`) of the start-page tips that
     should lead to it, if any.
   Its badge follows from its stage (`tutorial_present.BADGE_STAGE`); the
   window, *My journey*, the summary and the share card are drawn from the
   catalogue, so nothing else lists it. A mission whose first step is
   opening a log itself goes in `OPENS_ITS_LOG` too, so that starting it
   does not open the claims sample.
2. **A fact the questions need and the run does not give yet**: add it to
   `facts()` in [`tutorial_facts.py`](../web/ucm_app/tutorial_facts.py)
   as a named argument (ranked lists go in `log_facts`, hand-over lists in
   `handover_facts`), and gather it in `tutorial_ui.facts` in `tutorial_ui.py`
   from the session, the host or the run record (`guide.Run`), never from
   a global of the script. Add a row to the table of
   [`tests/test_tutorial_facts.py`](../tests/test_tutorial_facts.py). A
   fact the Next steps rules already compute is there already.
3. **The engine and the progress file need nothing**:
   [`tutorial_engine.py`](../web/ucm_app/tutorial_engine.py) works on any
   mission id, and [`tutorial_progress.py`](../web/ucm_app/tutorial_progress.py)
   keeps whatever ids the state holds (a mission removed from the
   catalogue is dropped from the files that held it). Touch them only for
   a new kind of event (`tutorial_engine.EVENTS`) or a new file format,
   and say so in [tutorial.md](tutorial.md).
4. **A new public name** of one of the five modules goes in `__all__` of
   `tutorial.py`, which is how the app and the tests reach it.
5. **Curriculum**: name the mission's id in a topic of
   [`curriculum/topics.toml`](../curriculum/topics.toml) (or add a topic),
   and if it teaches a capability that was `deferred`, change that
   capability's disposition in
   [`curriculum/capabilities.toml`](../curriculum/capabilities.toml). Then
   `python tools/curriculum.py --docs` (see below).
6. **Tests**: `python -m pytest -q tests/test_tutorial.py
   tests/test_tutorial_facts.py tests/test_curriculum.py`.
   `test_tutorial.py` checks, on the bundled sample, that the state can be
   reached, that each question has one right answer and that the button
   names a real view or window; add a test of meaning (an answer worked
   out by hand) when the question computes something new. Then add the
   mission's steps to `ORDER` in
   [`tests/browser/test_tutorial_missions_playwright.py`](../tests/browser/test_tutorial_missions_playwright.py)
   (a test fails while a mission has no journey) and play it:
   `PM4PY_UCM_BROWSER_TESTS=1 BROWSER=chromium BROWSER_CHANNEL=msedge
   PM4PY_UCM_TUT_FROM=<id> python -m pytest tests/browser/test_tutorial_missions_playwright.py`.
7. **Documents**: a case file gets its row in the table of
   [tutorial.md](tutorial.md) (*The case files*); the counts there ("three
   missions each, then seven case files") change with the catalogue. Add
   a changelog entry, and answer the pull request's learner question.

Look at *My journey* and the share card once in the app after adding a
mission: the card (1200 × 630 pixels) draws the whole journey, and a
stage with more rows than the others makes it taller.

**Renaming or removing** a mission: the curriculum test fails and names
the topic to edit; progress files and projects that hold the old id drop
it. Remove its `ORDER` entry in the browser test too.

## Add a notebook exercise

1. In the notebook in `demo/`, add **three cells** with ids that share a
   stem, `ex-<notebook>-<n>`:
   - `ex-…-q`, Markdown: the question, headed `#### ✎ Exercise <n> — …`,
     with the answer folded in `<details><summary><b>Answer</b> (try
     first)</summary> … </details>`;
   - `ex-…-setup`, code: the tiny log or inputs, and a comment saying what
     to call;
   - `ex-…-answer`, code: `assert`s on the answer, with the cell's source
     hidden (`"metadata": {"jupyter": {"source_hidden": true}}`, tag
     `answer`).
   No open questions: every exercise has an answer that a cell asserts.
2. **Run the notebooks** so the new cells have outputs:
   `python tools/run_notebooks.py <part of the notebook's name>` (written
   back in place; `--check` runs copies and leaves `demo/` alone). It
   scrubs local paths from the outputs. Needs `nbconvert` and `dot`.
3. **The notebook gate**,
   [`tests/test_notebook_coverage.py`](../tests/test_notebook_coverage.py):
   each notebook keeps at least two exercises (the main tutorial seven),
   each exercise its three cells, the answer hidden and run, every code
   cell run, cell ids unique, no local path in the outputs; and every
   name `pm4py_ucm` exports appears in some notebook's code cell or is
   listed in the test with its reason. A new public function therefore
   needs a notebook cell in the same pull request.
4. **Curriculum**: link the exercise from a topic by its question cell:
   a `[[topic.notebook]]` entry with `path`, `cell = "ex-…-q"` and a
   `relationship` (`equivalent`, `complementary`, `extension` or
   `environment-specific`; see [curriculum.md](curriculum.md)). An
   `equivalent` link needs a check in `EQUIVALENT_CHECKS` of
   `tests/test_curriculum.py` that reads both sides. Then
   `python tools/curriculum.py --docs`.

## Register a capability or a topic

1. Edit [`curriculum/capabilities.toml`](../curriculum/capabilities.toml)
   (a `[[capability]]`: `id`, `title`, `sources`, `disposition`, and
   `topics`, `doc` or `reason` as the disposition requires; the comment
   at the top of the file is the reference) or
   [`curriculum/topics.toml`](../curriculum/topics.toml) (a `[[topic]]`
   with `id`, `title`, `objectives`, optional `prerequisites`, `missions`
   and `[[topic.notebook]]` links).
2. `python tools/curriculum.py --check`: each problem is one sentence that
   names what to change.
3. `python tools/curriculum.py --docs` rewrites
   [curriculum_topics.md](curriculum_topics.md). Never edit that file by
   hand: `tests/test_curriculum.py` fails when it is not the index of the
   two files.

## Add a Next steps card or a "Did you know?" tip

Everything is data in [`guide.py`](../web/ucm_app/guide.py)
([next_steps.md](next_steps.md), *Changing what it suggests*).

1. **A card**: a `Rule` row in `RULES`, in the stage it belongs to (its
   position is its priority there): `id`, `stage`, `title`, `why`, `when`
   (returns the evidence in the log's own numbers, or `None`), `action`,
   `condition` (a few words, for the journey model), and optionally `done`
   and `where`. A threshold goes in a named constant above the rules.
   **A line of a view's features**: an entry in `VIEW_FEATURES`, with its
   id in `VIEW_FEATURE_IDS`.
2. **The tip comes by itself**: [`tips.py`](../web/ucm_app/tips.py) reads
   every card (except those in `SKIP_RULES`) and every view line. Add a
   sentence to `tips.EXTRA` only for a feature with no card and no line.
   A tip that should lead to a mission is named in that mission's `tips`.
3. **Curriculum**: name the card (`rule:<id>`) or the line
   (`view:<View>/<id>`) as a source of a capability with its disposition;
   the curriculum test fails until you do. Then
   `python tools/curriculum.py --docs`.
4. **Tests**: `python -m pytest -q tests/test_guide.py
   tests/test_guide_facts.py tests/test_tips.py tests/test_curriculum.py`
   (every action lands on a real view, window or filter tab; every rule
   can fire on a bundled sample; each tip is one short line).
5. Optionally regenerate the journey model:
   `python tools/guide_journey_ucm.py <out dir>` writes a `.jucm` and one
   SVG per map.

## Regenerate the screenshots

The PNGs `web/PM4Py-UCM-*.png` are used by the READMEs, the start page and
the docs; [screenshots.md](screenshots.md) says what each one shows and
where it is used.

1. `python tools/screenshots.py --list` names the shots.
2. `python tools/screenshots.py` takes them all (or name some:
   `python tools/screenshots.py model costs`). It starts the V7 app on a
   free port, opens bundled samples or projects built from them, and
   writes each shot at 1280 × 800 CSS pixels and twice the density, so
   every PNG is 2560 × 1600. It drives Microsoft Edge
   (`--channel msedge`, the default; `--channel chromium` for
   Playwright's build). `--url http://localhost:<port>` uses an app that
   is already running (`--serve` starts one and prints its address);
   `--version` sets the version the app reports (by default the
   package's, without a pre-release suffix).
3. `PM4Py-UCM-Family.png` is not made by the tool: it is an older capture,
   still current.
4. Look at every image before committing it. No confidential log may
   appear in one.

## Change the share card's logo

The card of a completed tutorial embeds `web/assets/logo-240.png`
(`tutorial_present.LOGO_PATH`), a committed 240-pixel copy of the logo,
read as bytes: the app does not resize it, so it needs no Pillow. To
change it, replace that file with a PNG of the same size.
