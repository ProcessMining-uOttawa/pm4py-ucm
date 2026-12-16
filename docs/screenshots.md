# Screenshots

The web app's screenshots live in `web/` as `PM4Py-UCM-<Name>.png`. All of
them except `PM4Py-UCM-Family.png` are made by one command,
[`tools/screenshots.py`](../tools/screenshots.py), so a release only needs
that command run again.

## Regenerating them

```
python tools/screenshots.py                  # every shot
python tools/screenshots.py costs filter     # some of them
python tools/screenshots.py --list           # their names
```

The tool starts the V7 app on a free port, opens it in Microsoft Edge
(Playwright's `msedge` channel; `--channel chromium` uses Playwright's own
build) at 1280 × 800 CSS pixels and twice the pixel density, and writes
each picture at **2560 × 1600**. It stops the app at the end.

- **The version shown** is the package's without its pre-release suffix
  (0.10.0rc7 is shown as 0.10.0), so a release candidate's banner and
  badge stay out of the pictures of the release. `--version` sets another.
- **Every shot is reproducible.** Each one opens a bundled sample, most of
  them as a project the tool builds with the settings the shot needs: the
  notation, the overlay metrics, a time window, the cost columns, the view.
  Nothing depends on what an earlier shot left behind.
- **Do not edit the app while it runs.** The V7 launcher reloads the
  library and the app's modules when one of their files changes, and the
  reload resets the version shown to the package's own (the banner and
  badge of a release candidate come back) and can upset the shot in
  progress. Edit the documentation, not `pm4py_ucm/` or `web/`.
- **While writing a shot**, `--serve` starts the app alone and prints its
  address; pass it to later runs as `--url` so each run skips the start-up.
  A failing shot leaves a picture of the page in the system's temporary
  folder (`screenshot-<name>.png`) and the others still run.

Needs Playwright (`pip install playwright`), Microsoft Edge, and for the
notebook shot `nbconvert` and a `python3` Jupyter kernel. The notebook is
generated from a session, run top to bottom with nbconvert, and rendered
as JupyterLab shows it.

## What each shows and where it is used

Most shots use the insurance claims sample (`ClaimsPaymentLog`), which is
also the tutorial's. BPMN comes first and most often; the Use Case Map
notation has its own shots.

| File | Shot | What it shows | Used in |
|---|---|---|---|
| `PM4Py-UCM-Model.png` | `model` | The Model view: the claims model in BPMN, lanes per role, the default heat-map (activities by service time, paths by the cases walking them) | both READMEs, start page, `bpmn_export.md`, `pm4py_ucm_tutorial.ipynb` |
| `PM4Py-UCM-Model-UCM.png` | `model-ucm` | The same model as a Use Case Map | both READMEs, start page |
| `PM4Py-UCM-Filter.png` | `filter` | *Filter the log…*, Time window tab: November to January chosen, cases inside the window | both READMEs, start page |
| `PM4Py-UCM-Costs.png` | `costs` | The BPMN model coloured by cost: activities by total cost, branches by the cost of the cases taking them | both READMEs, start page, `costs_tutorial.ipynb` |
| `PM4Py-UCM-NextSteps.png` | `next-steps` | The Next steps window: the journey and four suggestions with their evidence | both READMEs, start page, `next_steps.md` |
| `PM4Py-UCM-Scenarios.png` | `scenarios` | The Scenarios view after a synthesis: the variants table and its measures | both READMEs |
| `PM4Py-UCM-Simulation.png` | `simulation` | The Simulation tab: what a scenario walked, in green on the Use Case Map | both READMEs, start page, `scenario_simulation.md`, `scenario_synthesis_tutorial.ipynb` |
| `PM4Py-UCM-Compare.png` | `compare` | The Family view's Compare tab: the Email and Manual channels as two BPMN models | both READMEs, start page, `model_families.md`, `model_families_tutorial.ipynb` |
| `PM4Py-UCM-Handover.png` | `handover` | The Organisation view's hand-over network (Procure-to-Pay, by role) | both READMEs, start page |
| `PM4Py-UCM-Dashboard.png` | `dashboard` | The Dashboards view: the Overview dashboard suggested from the log | both READMEs, start page, `dashboards.md`, `dashboards_tutorial.ipynb` |
| `PM4Py-UCM-Notebook.png` | `notebook` | A notebook exported from a session (Save…), run: the mining cell and the BPMN model it drew | both READMEs, start page, `code_export.md`, `sessions_tutorial.ipynb` |
| `PM4Py-UCM-Tutorial.png` | `tutorial` | The tutorial window: the missions by stage | both READMEs, start page, `tutorial.md` |
| `PM4Py-UCM-Family.png` | — | A family of models in one grid. An older capture, kept: the Family view's grid has not changed | both READMEs, start page |

The main README links the pictures by their address on `main`
(`https://raw.githubusercontent.com/ProcessMining-uOttawa/pm4py-ucm/main/web/…`),
so it shows them on PyPI too; `web/README.md`, the pages in `docs/` and
the demo notebooks (in `demo/`, each under its introduction) use relative
paths.

## The start page's gallery

The start page shows the screenshots as a gallery, *What you can do*,
three to a row. Its list is `_START_GALLERY` in
[`web/ucm_app/constants.py`](../web/ucm_app/constants.py): each entry names
a file, a **crop box** (left, top, right, bottom, as fractions of the
picture), a title, a line and where the feature is. The crop keeps what a
picture is about, so check the crops whenever the pictures are made again:
a moved toolbar or a taller window changes what a box holds. An entry
whose file is missing is left out.

## Adding a shot

1. Write a function `s_<name>(page, url, tmp)` in `tools/screenshots.py`:
   open a sample or a project (`claims_project` or `p2p_project` with the
   settings the shot needs), get to the state, and call `shot(page,
   "<Name>")`. Wait for the app with `idle(page)`; scroll with
   `scroll_to(page, locator, top=…)` (the window's top 60 px are the
   app's header).
2. Add it to `SHOTS`, in the order a reader meets the features.
3. Run it with `--serve` and `--url` until it looks right, then once
   without, for the release version.
4. Use it: the READMEs, the docs page of its feature, and the gallery if
   it shows something a newcomer should see. Add it to the table above.
