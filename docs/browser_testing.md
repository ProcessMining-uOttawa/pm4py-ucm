# Testing the web app in browsers

The app runs in the browser, and browsers differ: the JavaScript engine,
CSS and SVG layout, storage rules (what an iframe may keep in
`localStorage`), fonts and downloads. The dashboards and recent projects
live in `localStorage`, written from Streamlit component iframes, so the
storage rules matter most.

## The journeys

`tests/browser` drives the real app (started on a free local port) in
three files:

- [`test_journeys_playwright.py`](../tests/browser/test_journeys_playwright.py),
  about twenty journeys in Playwright's engines. The first two were the
  model viewer from the keyboard (the model is an SVG with an accessible
  name, its region takes focus, `+` enlarges it and `0` restores it) and
  two projects through storage, a reload, an upload and a download (open
  project A, Save, reload, open project B on the same log, Save: the
  settings carry B's dashboard, not A's). The others each hold a defect
  that only a browser showed: one click opening a sample with no bridge
  rerunning the app, toolbar buttons at every width, the tutorial (a
  mission started and completed, a question answered wrong then right, a
  progress file with a reload and a reset, a load and a reset kept while
  the window is open, a mission that leaves an open log alone, progress in
  a project only when its box is ticked, resets across tabs, two learners
  at once), Next steps cards inside windows, a log opened again keeping
  its performer and costs, and the privacy step (dashboards of the
  original log not shown on protected data, a dashboard definition loading
  only on its own data, a permission given to a pseudonym).
- [`test_journeys_safari.py`](../tests/browser/test_journeys_safari.py),
  the first two journeys in the real Safari, through Selenium.
- [`test_tutorial_missions_playwright.py`](../tests/browser/test_tutorial_missions_playwright.py),
  which plays **every mission and case file** of the tutorial in one
  browser session, one test per mission ([`tutorial.md`](tutorial.md)). A
  test holds its list, `ORDER`, to the catalogue: a new mission fails
  until its steps are added there ([`maintaining.md`](maintaining.md)).
  `PM4PY_UCM_TUT_FROM=<mission id>` plays from one mission on, for working
  on a single journey.

A failing journey leaves a screenshot and the server's log in
`browser-artifacts/` (or `BROWSER_ARTIFACTS`); CI uploads that folder.

**Selectors.** Find Streamlit's widgets by role (`get_by_role("tab")`,
`"radio"`, `"slider"`) and by the app's own keys (`.st-key-…`), not by
Streamlit's markup: CI installs the latest Streamlit the requirements
allow, and between 1.57 and 1.68 tabs, radios and sliders stopped being
Base Web elements (`data-baseweb` selectors then found nothing, in CI
only).

They are off by default. To run them, with the suite's `PYTHONPATH`
([`tests/README.md`](../tests/README.md)) and the app's requirements
(`pip install -r web/requirements.txt playwright`), in Git Bash:

```bash
PM4PY_UCM_BROWSER_TESTS=1 BROWSER=chromium BROWSER_CHANNEL=msedge python -m pytest tests/browser -v
```

or in PowerShell:

```powershell
$env:PM4PY_UCM_BROWSER_TESTS = "1"; $env:BROWSER = "chromium"; $env:BROWSER_CHANNEL = "msedge"; python -m pytest tests/browser -v
```

`BROWSER` is `chromium`, `firefox` or `webkit` (Playwright's builds,
`python -m playwright install <engine>`) or `safari` (macOS only, with
`pip install selenium` and `sudo safaridriver --enable` once).
`BROWSER_CHANNEL` (`msedge`, `chrome`) uses an installed browser instead of
Playwright's Chromium; on the maintainer's machine Playwright's Chromium is
not installed, so `msedge` is the one to use.

## In CI

| Where | Engines | When |
|---|---|---|
| `tests.yml`, job `browsers` | Chromium, Firefox, WebKit (Playwright, Ubuntu) | every push and PR to `main` / `next` |
| `safari.yml` | the real Safari (Selenium + `safaridriver`, macOS) | by hand, on a PR labelled `safari`, and when a release is published |

**WebKit is not Safari.** Playwright's WebKit is a build of the engine: it
catches engine differences in JavaScript, CSS and SVG, cheaply, on every
PR. It does not have Safari's storage partitioning, its fonts or its
download handling, and Playwright cannot drive Safari itself. That is
`safari.yml`'s job. In Safari the download is caught as the `<a download>`
Streamlit clicks and fetched in the page, which gives the same bytes
without Safari's "allow downloads?" prompt.

**Uploads in Safari's automation.** A file attached to the upload field
by `safaridriver` reaches the page but is left out of the request Safari
sends: Streamlit answers 400 "Expected 1 file, but got 0". The same file
dropped on the uploader from the page is accepted, so the Safari test
uploads that way. This is an automation limit, not something Safari users
meet (found in CI on Safari 27.2, December 2026).

**"No Open project button" (fixed after 0.10.2).** The Safari journey failed
on and off with the dropped file listed and the button still *Open sample*.
The app was at fault, not Safari or the test: the drop came while the start
page was still being drawn behind the window, and `st.stop` at the end of
that page discarded the window's waiting rerun. Reproduced in Edge, by
slowing the start page below the window. The app ends its runs with
`ui._end_run` instead; do not use `st.stop` in `web/ucm_app`
(`tests/test_end_run.py` checks).

**iOS.** Every browser on an iPhone or iPad uses WebKit, so iOS users are
Safari users whatever icon they tap. No job covers iOS; check the app on a
real device (or a device cloud) before a release.

**Edge and Chrome** share the engine; a difference between them is
usually a setting: Edge's tracking prevention (it can block storage in
iframes), an extension, the page zoom or default fonts, the theme, or an
older version.

## Before a release

1. The `browsers` job is green on the release PR.
2. Label the release PR `safari` (or run `safari.yml` by hand) and check
   it is green.
   Label it `parity` too (or run `parity.yml` by hand): the parity corpus
   (`tests/test_parity.py`, see `tests/README.md`) is not a browser test,
   but it is kept for the same moment, being slow.
3. Open the app on an iPhone or iPad: a sample, the model, a dashboard.
