---
name: release
description: Cut a pm4py-ucm release end to end — check readiness, bump the three version sites, date the changelog, open and merge the PR, tag, publish to PyPI, and refresh HANDOFF. Use when asked to cut, ship, or publish a release, or to prepare one.
---

# Cutting a pm4py-ucm release

Perform the steps. Stop at the two gates that need a human: **the `pypi`
environment approval**, and **anything a check reports**. Never work around a
failing check — the checks exist because each of these went wrong once.

The mechanical facts are guarded by tests, not by this file. If a guard and
this document disagree, the guard is right and this document is stale.

## 1. Decide the number, and say so

Patch for a fix, minor for a feature. If the release contains a **behaviour
change**, say so plainly to the maintainer before cutting, and if it still goes
out at patch level, put an upgrade note at the very top of the changelog
section naming what changed and how to opt out. 0.8.1 shipped this way: the
validation gates began raising where they used to return.

## 2. Readiness

```bash
python tools/release_check.py <version>
```

It reports the version sites, the changelog state, the branch and tree, whether
the tag is free (**by version order** — a lexical sort puts `v0.7.10` before
`v0.7.5` and will tell you a taken tag is free), whether
`.github/workflows/publish.yml` is present at HEAD, and the **Bandit scan**
(`bandit -r pm4py_ucm web -ll`): a medium- or high-severity finding fails the
gate; fix it or document it with a justified `# nosec`, never by lowering the
threshold. It also runs **ruff** (`ruff check .`: unused or undefined names,
redefinitions, syntax; rules in `[tool.ruff]`) and **mypy** on the library
(`[tool.mypy]`): any finding fails the gate. These three run here, at release,
not in CI on every pull request (the maintainer's choice). It changes nothing.

Then the suite, which carries the drift guards:

```bash
python -m pytest tests/ -q
```

`tests/test_release_consistency.py` is the one that matters here: it fails if a
superseded app is still called deployed, if a retired deployment is linked, if
a local link is broken, or if the app the shim runs is not the one the READMEs
name. Fix what it reports — do not skip it.

`tests/test_notebook_coverage.py` fails if a public name of `pm4py_ucm`
appears in no demo notebook and is not excused in its lists, if a notebook
is missing from the READMEs, or if one was committed without its outputs.

Then **run every demo notebook** against the branch, for pre-releases too:

```bash
python tools/run_notebooks.py
```

It executes each notebook from `demo/` with this checkout first on the
import path and writes the fresh outputs back (`--check` runs copies
instead). A failing notebook stops the release like any other check: fix
the notebook or the code, re-run, and commit the refreshed notebooks with
the release. It takes several minutes; run it in the background.

Then **run the parity corpus** (the app, a resumed bundle and the exported
Python on the same tiny projects; off by default, about three minutes):

```bash
PM4PY_UCM_PARITY_TESTS=1 python -m pytest tests/test_parity.py -q
```

CI runs it too, in `parity.yml`: label the release PR `parity` (with
`safari`), and it runs again when the release is published. A failure is
a real disagreement between the three, or a difference that must be
written down in `tests/parity/corpus.py` with its reason.

## 3. Bump, on a release branch

`git checkout -b release/<version>`, then **two** sites, kept in lock-step by a
test:

- `pyproject.toml` → `version`
- `pm4py_ucm/__init__.py` → `__version__`

Retitle `## [Unreleased]` to `## [<version>] — <date>` and open a fresh empty
`## [Unreleased]` above it.

## 4. What the release also has to keep true

The guards cover the mechanical claims. These need judgement, so check them by
hand and only touch what the release actually changed:

- **HANDOFF.md** — rewrite the state-on-arrival block and what the release
  added. Carry forward any trap the release taught; that file is where the next
  session starts.
- **The READMEs** (root, `web/`, `demo/`, `tests/`) — only if the release
  changed what they describe. The guards catch a *wrong* claim, not a *missing*
  one.
- **Save/resume** — a new session parameter needs a `Setting` in
  `pm4py_ucm/project/registry.py` (and its widget in
  `web/sessions/registry.py`), a gather and a restore in the app, and a mention
  in `docs/sessions.md` if it is worth an example. Tests enforce the first
  three; §5 of that document is an example list, not a catalogue, so not every
  parameter belongs there.
- **The notebooks in `demo/`** — §2 runs them and the coverage guard
  catches a public name none shows; neither catches a *feature* a notebook
  should tell (a new metric, a new option of a shown call). Read the
  changelog's `[Unreleased]` section against the notebooks and add what a
  reader would miss; prefer shrinking `NOT_YET_DEMONSTRATED` in
  `tests/test_notebook_coverage.py` to growing it. Version numbers inside
  them are usually historical ("As of pm4py-ucm 0.3.1"), and are correct as
  they stand.
- **Screenshots in `web/*.png`** — made by `python tools/screenshots.py`
  (docs/screenshots.md), which shows the release's version without a
  pre-release suffix. If the release changed the UI visibly, *say so and
  ask* whether to remake them; never edit `web/` or `pm4py_ucm/` while the
  tool runs.

## 5. PR, and merge

Open the PR, wait for CI on every Python in the `tests.yml` matrix, merge. Two notes:

- The `pull_request` trigger has been running minutes late on this repo. If no
  run appears, `gh workflow run tests.yml --ref <branch>` dispatches one.
- Two PRs that both edit `CHANGELOG.md` under `[Unreleased]` **conflict**,
  however unrelated their code. Merge one, then rebase the other.

## 6. Tag and publish

```bash
gh release create v<version> --target main --title "..." --notes-file -
```

`--target main`, not a sha. Write notes that lead with anything a reader must
know before upgrading, then what changed.

Creating the release triggers `publish.yml`. The build job runs, then the
upload **waits at the `pypi` environment gate** — a required-reviewer
checkpoint.

> **Gate.** Approving it publishes to PyPI, which is public and effectively
> irreversible. Only approve when the maintainer has asked for the release; if
> there is any doubt, stop and say the run is waiting.

## 7. Verify it is actually live

```bash
pip index versions pm4py-ucm
pip install "pm4py-ucm==<version>" --dry-run --ignore-installed --no-cache-dir
```

**`--no-cache-dir` matters**, and expect a lag: the upload succeeds and the
simple index shows the files while pip's resolver still reports "no matching
distribution" for a minute or two. A stale local index has produced that error
for a release that was already live — twice. Poll until it resolves rather than
reporting the release on the strength of the upload alone.

A published release (a pre-release too) also starts `constraints.yml`,
which attaches `constraints-<version>.txt` to it: the versions the app was
tested with. Check it is there, whatever happens at the gate:

```bash
gh release view v<version> --json assets -q '.assets[].name'
```

## 8. Afterwards

Streamlit Community Cloud redeploys from `main` on its own; the maintainer
handles deployments and does not want reminders. Delete the merged branches.

## One line, and a staging app

Since 0.10.0 (the V7 cut-over) there is one line: releases are cut from
`main` as above, and `next` was deleted. A pre-release (`0.11.0a1`, …;
`pip install pm4py-ucm` ignores it unless asked with `--pre`) follows the
same steps with `gh release create v<version> --target main --prerelease
…`, or from a feature branch with `--target <branch>` when it must not
reach `main` yet. The second Streamlit Cloud app is a **staging copy**:
to preview a coming release there, push its branch and ask the maintainer
to point the staging app at it (main file `web/streamlit_app_v7.py`).
