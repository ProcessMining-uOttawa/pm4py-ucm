# Contributing to pm4py-ucm

How to set up, what to run before opening a pull request, and the rules the
suite enforces so you meet them on purpose rather than in CI.

## Set up

```bash
git clone https://github.com/ProcessMining-uOttawa/pm4py-ucm.git
cd pm4py-ucm
pip install -e ".[dev]"
```

Python 3.10 or later. The `dev` extra brings pytest, PM4Py, matplotlib,
Bandit, lxml, openpyxl and pyarrow (and `tomli` on Python 3.10). You also need the **Graphviz `dot` binary** on your `PATH`
(`apt install graphviz`, `brew install graphviz`, or the Windows installer):
the Python `graphviz` package is only a wrapper around it.

To run the web app locally:

```bash
pip install -r web/requirements.txt
streamlit run web/streamlit_app_v7.py
```

`web/streamlit_app_v7.py` runs V7, the app all new work goes into; its
code is the package `web/ucm_app/`. `web/streamlit_app.py` is the shim the
main deployment points at, and names the version it serves.

## Where things live

| Directory | What it holds |
|---|---|
| `pm4py_ucm/` | The library. `objects/` is the UCM object model with its importers and exporters, `algo/` the discovery, scenario, family, performance and dashboard algorithms, `visualization/` the renderers, `api.py` the public functions. The [README's module layout](README.md#module-layout) has the full tree. |
| `web/` | The Streamlit app ([`web/README.md`](web/README.md)). `ucm_app/` is the V7 app, one module per view, window and concern, run by `streamlit_app_v7.py`; `sessions/` saves, restores and exports projects; `streamlit_app.py` is the shim of the main deployment; `streamlit_app_v6.py` and the earlier versions receive no new features. |
| `tests/` | The suite ([`tests/README.md`](tests/README.md): how to run it, the opt-in suites, the guards, CI, and every file by area). `tests/browser/` holds the browser journeys, `tests/parity/` the parity corpus. |
| `curriculum/` | `topics.toml` links the tutorial's missions and the notebook exercises; `capabilities.toml` says how each capability is taught ([`docs/curriculum.md`](docs/curriculum.md)). |
| `docs/` | Specifications and design notes ([`docs/README.md`](docs/README.md) indexes them). |
| `demo/` | Tutorial notebooks and two sample logs ([`demo/README.md`](demo/README.md)). |
| `examples/` | Three short scripts: a UCM built by hand, inductive mining, scenario synthesis. |
| `tools/` | `release_check.py` (is the tree ready to release?), `cache_audit.py` (is the app's caching sound?), `run_notebooks.py` (runs the demo notebooks), `benchmark.py` (times a whole task on synthetic logs of several shapes; opt-in), `screenshots.py` (takes the app's screenshots, [`docs/screenshots.md`](docs/screenshots.md)), `layout_check.py` (captures every view at three widths), `guide_journey_ucm.py` (the Next steps journey as a UCM), `curriculum.py` (checks the curriculum and writes its index), `make_wide_sample.py` (writes the wide sample `ClaimsWide.csv`), and the two generators of the overviews in `docs/`, `architecture_page.py` and `goals_page.py`. |

## Before you open a pull request

```bash
W=$(pwd -W)                                  # Git Bash on Windows; elsewhere W=$PWD and ':' below
export PYTHONPATH="$W;$W/web;$W/tests"       # the tests import ucm_app, sessions and the helpers in tests/
python -m pytest -q tests                    # several minutes
python tests/gen_readme.py                   # if you added or removed tests
python tools/cache_audit.py web/ucm_app      # the suite runs it too; quicker on its own
python tools/run_notebooks.py --check        # if you changed the public API or a notebook
bandit -r pm4py_ucm web -ll                  # no medium or high finding
ruff check .                                 # unused or undefined names, syntax ([tool.ruff])
mypy                                         # the library's types ([tool.mypy])
```

Bandit, ruff and mypy run at release (`tools/release_check.py`), not in CI:
run them before a pull request that touches the library or the app.

The browser journeys and the parity corpus are opt-in; how to run them,
and what each CI workflow runs, is in [`tests/README.md`](tests/README.md)
and [`docs/browser_testing.md`](docs/browser_testing.md). CI runs the suite
on every Python version the package claims (the matrix in
[`.github/workflows/tests.yml`](.github/workflows/tests.yml)), the web app
in Streamlit's test harness, and the browser journeys in three engines, on
every pull request to `main` and `next`.

Then:

- **Add a changelog entry** under `## [Unreleased]` in
  [`CHANGELOG.md`](CHANGELOG.md), in the *Added* / *Changed* / *Fixed*
  section that fits. Say what a user will notice, and flag any change of
  behaviour as an upgrade note.
- **Add a test that fails without your change.** For a bug fix, check that it
  really does fail first.
- **Update the documentation the change makes wrong**, in the same pull
  request. The table below says where.
- **Answer the template's learner question**: *what does this change for a
  learner?* Name the learning objectives, missions, notebooks, Next steps
  cards and sample logs it affects, or say "None" with the reason. A new
  thing a person can do with the tool goes in
  `curriculum/capabilities.toml` with a teaching disposition; the steps
  are in [`docs/maintaining.md`](docs/maintaining.md).

## Rules the suite enforces

Each of these exists because it went wrong once.

| If you… | then… | Enforced by |
|---|---|---|
| change a metric's definition | update [`docs/metrics.md`](docs/metrics.md); its hand-computed expectations are the contract | `tests/test_metric_validation.py` |
| change the dashboard engine | change **both** engines: `algo/dashboards/engine.py` and `assets/dash-engine.js` must agree on every widget | `TestJsParity` in `tests/test_dashboards.py` |
| add a setting to the app | follow the checklist in [`docs/sessions.md`](docs/sessions.md) §17 (a stable `key=`, a `Param` in `web/sessions/registry.py`, the gather, the restore), or list a display choice in `NOT_PERSISTED` with its reason; otherwise the setting is lost from saved projects | `tests/test_sessions_registry.py`, `tests/test_session_param_drift.py` |
| add a key to `st.session_state` | add it to [`docs/session_keys.md`](docs/session_keys.md) with its owner and lifetime, and drop it where what it describes changes (another log, a protected log) | no test: the reviewer |
| add a parameter to an `@st.cache_data` function | make sure the hashed parameters determine the result; a `_`-prefixed parameter is left out of the cache key | `tools/cache_audit.py`, run on `web/ucm_app` by the suite (`tests/test_sessions_registry.py`) |
| bump the version | change all three sites together: `pyproject.toml`, `pm4py_ucm/__init__.py`, `GENERATOR_VERSION` in `web/sessions/codegen.py` | `tests/test_sessions_codegen.py` (the last two), `tools/release_check.py` (all three) |
| add a public name to `pm4py_ucm` | show it in a code cell of a notebook in `demo/`, or list it in the test with the reason; run the notebook (`python tools/run_notebooks.py <name>`) | `tests/test_notebook_coverage.py` |
| add, move or rename a document | keep every local link resolving, and list a new document in [`docs/README.md`](docs/README.md) | `tests/test_release_consistency.py` |
| add a package or an import that runs against the layer order (facade > algo > visualization > objects > util) | either remove it, or list it in the test and explain it in `docs/architecture` | `tests/test_architecture_layers.py` |
| change the diagram specification in `tools/architecture_page.py` or the goal model `docs/goals/PM4Py-UCM-goals.jucm` | regenerate the page (`python tools/architecture_page.py`, `python tools/goals_page.py`) | `tests/test_docs_pages.py` |
| link a repository file from the root `README.md` | use an absolute `https://github.com/…/blob/main/…` URL: PyPI renders that file and cannot follow relative links | `tests/test_release_consistency.py` |
| rename or remove a tutorial mission or a notebook exercise | edit the topic that names it in `curriculum/topics.toml` ([`docs/curriculum.md`](docs/curriculum.md)); when you change what one teaches, look at the other side of its links | `tests/test_curriculum.py`, for a link that points at nothing |
| add a mission, a notebook exercise, a Next steps card or a line of a view's features | put the mission or exercise in a topic (`curriculum/topics.toml`); name the card or line as a source of a capability with its teaching disposition (`curriculum/capabilities.toml`); then `python tools/curriculum.py --docs` | `tests/test_curriculum.py` |
| add code to the web app | put it in a module of `web/ucm_app/`, not in `app.py`: the script has a ceiling in lines, a function over 150 lines is a listed exception, a module keeps no session's state in a module variable and never imports the script, a test imports the module that holds the code (or reads its file through `tests/ucm_sources.py`), never a slice of the source, and Pillow's pixel limit is raised only in `mining.py`; raising a guard needs its reason in the pull request | `tests/test_app_size.py` |
| add or remove a test | regenerate `tests/README.md` with `python tests/gen_readme.py`; never edit it by hand | `python tests/gen_readme.py --check` |

Two rules no test can enforce:

- **Confidential event logs never enter the repository**, including as
  fixtures, notebook outputs or screenshots. Measurements on such logs are
  reported as aggregate counts under neutral labels.
- **The screenshots in `web/PM4Py-UCM-*.png` are made by
  `python tools/screenshots.py`** from the bundled samples
  ([`docs/screenshots.md`](docs/screenshots.md)). If your change alters
  the interface visibly, say so in the pull request; the maintainer
  regenerates them before a release.

## Compatibility to preserve

- **`.jucm` files must open in jUCMNav.** The exporter's output is kept
  stable so that a file mined today loads in the editor; see
  [Compatibility with jUCMNav](README.md#compatibility-with-jucmnav).
- **The Python API in `pm4py_ucm.__all__` is public.** Changing the
  behaviour of an existing name needs an upgrade note and at least a minor
  version.
- **Saved projects keep loading.** A change to what a project stores needs a
  migration in `web/sessions/migrate.py`. The one exception was decided
  for V7: projects of schema v1 (V6) are refused with a message
  (`sessions.schema.UNSUPPORTED`).

## Security

Report a vulnerability privately, not in a public issue:
[`SECURITY.md`](SECURITY.md) says how.

## Releasing

Releases are cut by the maintainer. The procedure is written down in
[`.claude/skills/release/SKILL.md`](.claude/skills/release/SKILL.md), and
`python tools/release_check.py <version>` reports whether the tree is ready.

## Licence

By contributing you agree that your contribution is licensed under the
project's licence, [GPL-3.0-or-later](LICENSE).

The exception is a contribution to a file whose header says
`SPDX-License-Identifier: AGPL-3.0-or-later` or `AGPL-3.0-only`: these adapt
PM4Py code ([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)), and a change
to them is licensed under that file's terms. Keep the upstream notice in
such a file and add a dated line saying what you changed. Code copied or
closely adapted from another project needs an entry in
`THIRD_PARTY_NOTICES.md` and that project's notices, whatever its licence.
