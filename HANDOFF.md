# Handoff — after 0.10.3: 0.11.0rc1 on `next`, the decision record (#387) begun

## State on arrival (2027-01-02)

**There will be no 0.10.4** (the maintainer's decision, 2027-01-02): all that
`main` holds since 0.10.3 goes out in 0.11.0. **0.11.0rc1 is a GitHub
pre-release on `next`**, not on PyPI, which the staging app
(`pm4py-ucm-next`) shows. `main` stays at 0.10.3, since the main app follows
it. `HANDOFF.md` on `next` says how a candidate is cut; merge `main` into
`next` before each further one (done last after #407).

**In progress: the decision record, milestone A of #387**, on
`feat/387-decision-record`. Next after it: the Improve page (#384), then the
trial (#385).

- **What it is.** `pm4py_ucm/project/decision_record.py`:
  `make_decision_record` compares one or more changes (`compare_changes`)
  and keeps the answer with what it rests on, as JSON with a version
  (`to_json`) and as a page without scripts (`to_html`).
  `read_decision_record` refuses a file altered, cut or of a later version;
  `decision_record_changes` says what changed since (the record itself is
  never rewritten); `log_fingerprint` is the digest of the events. The MCP
  tool is `export_decision_record`. Tests: `tests/test_decision_record.py`,
  and in `tests/test_mcp_improve.py` the server against plain Python.
- **What a record may hold.** Totals and two examples: never a case id or a
  date of a case. Text typed by a person (names of proposals and rules, who
  confirmed or decided, reasons, the selection, the next action, the log's
  name) only with `with_text`; a protected server never keeps it. **A new
  field that can hold typed text goes behind `with_text`**, and into the
  list of secrets of `test_without_permission_no_case_id_no_name_and_no_text`.
- **The module is in `project`, not `algo`**, so that it may read the
  package version; it imports no Streamlit and no MCP.
- **The list of tools has a size limit** (`tests/test_mcp_lean.py`, 42,000
  characters; raising it is a decision). The new tool did not fit. The
  changes of `export_change_picture`, and the proposals and the group of
  `export_decision_record`, are now listed by a pointer to `estimate_change`
  and `compare_changes` (`_AS_ELSEWHERE` in `mcp/lean.py`). **The maintainer
  has not yet said whether he prefers that or a higher limit.**
- **Not built in milestone A:** the web app does not write the record yet
  (no Improve page, #384; it will call the same function); the page has the
  picture of two cases, not the picture of the routes; rules keep their
  three statuses (*not decided yet* and what an approval covers are for B).

Before 0.11.0:

- the basic conditions of #164 for an experimental release are met: the
  maintainer used the merged MCP server in Claude Desktop, in LM Studio Bionic
  and in ChatGPT, through OpenAI's tunnel (`docs/mcp_server.md` §10). The date
  of the release is the maintainer's choice;
- publishing starts the macOS jobs, among them the first run of
  `mcp/engine.py` there.

**Unreleased, on `main`: the Python API of the improvement analyses (#383,
closed 2027-01-02; PRs #399 to #402).** What the MCP server computes is now
callable from Python, and the three interfaces are held together by tests.

- **The names.** 22 functions and their result classes are imported from
  `pm4py_ucm`, and all are listed in `pm4py_ucm.EXPERIMENTAL` (58 names,
  with those of the decision record):
  they may still change. `docs/improvement.md` describes them and
  `demo/improvement_tutorial.ipynb` runs each one. **When they stop being
  experimental is not decided**; #383 proposed after the trial of #385.
- **A new or changed function** needs its line in `SIGNATURES` and `FIELDS`
  (`tests/test_improvement_api.py`, `..._more.py`), in `OPERATIONS`
  (`tests/test_mcp_capabilities.py`: status, MCP tool, web module, notebook),
  and a cell in a notebook.
- **Which value a case has is computed in one place**:
  `algo/case_attributes.py` (`project_case_attributes`), reached through
  `compute.case_attributes`. The web app, the MCP server and `cohorts` read
  it; `SHARED` in `tests/test_mcp_capabilities.py` names the readers, and
  `OWN_READING` the modules that still read the log themselves: that list
  may only shrink. `tests/test_case_attributes.py` compares the case IDs that
  the web app and the server choose. For a number, `value` is a key built
  from the decimal digits, so that `10`, `10.0` and `1e1` are one value;
  text in a numeric attribute is kept as written, and its cases are in
  `without_group`.
- **The filter tells spellings apart** (`A` is not `a`), as PM4Py does: the
  maintainer's decision, 2027-01-02. A split, families and the MCP server
  merge them. Known gap, pinned by a test: the filter cannot choose alone the
  cases whose numeric attribute holds text; the server can.
- **Unknown is never zero.** An event without a readable time gives an
  unknown wait, a period without a readable start is shown by its end only,
  and a stub with several plug-ins makes a route *unknown*, with the run and
  the reason, not impossible.
- **Three checks run in CI for the first time.** *Installed package*
  (`tools/installed_probe.py`): the wheel in three environments, without
  extras, with `pm4py`, with `mcp`. The last step of *V7 app starts*: the
  two tests that need Streamlit and `mcp` together. *Parity corpus* (label
  `parity`): it now fails unless it counts `EXPECTED` of
  `tests/parity/corpus.py`, (125 passed, 46 skipped); **change that pair
  when a parity test is added**.
- **Left open**, for the maintainer: a forbidden route through one plug-in
  of several is reported as inconclusive (it was a failure);
  `compare_cohorts` keeps one count of cases without a value; the effort
  verdict puts no upper bound on unknown work. The projection itself is not
  a public name.

**Unreleased, on `main`: a fix that users of split models need.** In 0.10.3
and before, every scenario of a split model (*Split by attribute*) took the
first value's branch when it was run. The guards sat one arc after the fork,
past the bend that the layout adds, where the scenario engine does not look
(seen in ours; jUCMNav itself was not tried). They are now on the arcs that
leave the fork (#377, `assemble_split`; `tests/test_split_routes.py`).
**Lift a guard with `_pull_condition_onto_direct_arc` whenever it is set
before `_insert_routing_for_map`.** `.jucm` files of split models exported before
are to be exported again. The same PR gives a log's own value "Unknown" or
"Other" its own guard, apart from the missing and the rare ones, and draws
names from the log as text: one written as Graphviz markup could become a
link in the SVG. #376 removed two defects of the conversion from process
trees (an unreachable map, arcs beside silent steps).

**Unreleased: a project could open on the default Overview instead of its
own dashboards** (seen as a WebKit journey failing in CI, 2026-12-29; all
engines can). Streamlit's page sends every component answer of one tick as
ONE request, with the fragment id of the **first** (`scheduleFlush`; it only
warns in the console). The values of the others reach the session, but their
fragments do not run. On opening a project the recent-projects and the
dashboards bridges mount together and often answer together (3 of 4 opens
traced in WebKit on Windows): the dashboards bridge's "written" was then
never acknowledged. That did no harm when the board was drawn after the
write; when it was drawn before, nothing drew it again, and Save held no
dashboards until the next run. Now the fragments of the other two bridges
take that answer too (`projects_ui._take_waiting_dashboards_answer`).
**A fragment must not count on running when its component answers**: a new
bridge calls that function, and one whose answer needs a run of the app must
be taken by the others the same way. Left open: a click on a widget of
another fragment in that same tick still wins; the app's next run catches
up. The journey
`test_a_project_s_board_shows_when_two_bridges_answer_at_once` forces the
order in every engine. To trace such a case, log `AppSession.request_rerun`
(fragment id, widget values) and the bridge's calls on the server; patch
`CustomComponent.__call__`, and never import a bridge before Streamlit runs
(its page is then a 404, which looks like this very bug). Playwright's
WebKit on Windows crashed on a second page in one browser and with several
browsers at once: one browser per attempt.

**0.10.3 is released** (tag `v0.10.3`, on PyPI since 2026-12-24). A patch
release at the maintainer's choice, although it drops Python 3.10: the
changelog opens with that. It is the version the ICPM 2027 demo paper will
cite, with a new Zenodo package to follow. It gathers:

- **#364, the Safari failure.** `st.stop()` dropped a rerun that waited for
  the start page to finish drawing, so a file dropped too early was uploaded
  but never read. `ui._end_run()` replaces it everywhere; never call
  `st.stop` in `web/ucm_app` (`tests/test_end_run.py`). `StopException` is
  internal to Streamlit: watch that test when Streamlit moves. The cause was
  reproduced in Edge on a slowed page; for Safari it is likely, not proven.
- **#366, XES dates.** PM4Py's fast writer (`r4pm`, optional) reads every
  timestamp as nanoseconds, and pandas 3 keeps microseconds: dates of 1970.
  Every XES export goes through `pm4py_ucm/util/xes_export.py` (a test
  refuses a direct `pm4py.write_xes`). It also handles Arrow timestamps,
  dates without a time, and dates after 2262. **Test an export by reading the
  file back**, with `r4pm` installed: stopping before the writer hid the
  `Date(20457)` case. A step of the `fast-miner` CI job does it.
- **#367, Python 3.11 or later.** One CI job is pinned to pandas 2 (3.11) and
  one to pandas 3 (3.13).
- **The choice of miner.** The exported script mines through `mine_tree`, the
  library's selector, and the web app clears an earlier choice, so a change
  of `PM4PY_UCM_MINER` counts from the next run.

**The MCP server (#164) is in no release.** Stages 1 and 1.5 are on `main`
(#370, #371), with clicks and hover in the comparison picture (#372), stage 2,
the first release's tools (#373), and stage 3, `estimate_change` (#374) and the
other tools for improvements (#375). The **lean server** (#377) came from the
maintainer's first real use, and #393 from the first trial with a small local
model. `docs/mcp_server.md` §15 says what comes next, and §19 what three papers
change in the plan (#394, nothing built); the trial with users is still to do.
What to know:

- **The tool list is read again at each step of an assistant.**
  `mcp/lean.py` cuts it from 98,000 to 39,000 characters, and
  `tests/test_mcp_lean.py` caps it. `pm4py-ucm://tools` has the full schemas.
  The list has **no `$ref`** (`inlined`): Bionic 1.2.9 refuses the call itself
  with "Invalid URL" when an argument is described by one.
- **What a small model sends as `columns`** is often a list of names that it
  made up, again and again. The listed schema therefore gives `columns` no
  type, and `logs.object_of_columns` and `logs.may_ignore` decide: ignored only
  if it cannot mean other columns, refused otherwise, before an open project is
  looked for. On a protected server they compare with the shown names only,
  or a refusal would confirm a hidden one. **Put nothing in quotes in an error
  meant as advice**: `--protected` replaces quoted text that is not approved.
- **A new name for a column goes last** in `COLUMN_CANDIDATES`
  (`project/tables.py`) and in `_LATER_NAMES`. Put first, it changes what is
  read from files that worked. When it competes with another name, the server
  asks and the web app keeps its choice and warns.
- **`show_picture`** draws in the chat where the client has MCP Apps
  (`mcp/documents/picture.html`), and always writes the SVG and gives its
  path, since a client may show nothing. `checked_svg` accepts only what our
  renderers write: a new style or attribute in a renderer must be added there
  and in the page. **Look at a drawn SVG** after changing what is around it:
  a clipped legend passed every test.
- **A split model** is mined, pruned, replayed and measured per value, by
  `compute.split_model` and `assembly.annotate_split`, as in the web app.
- **Where it computes** (#380): the command answers from a light process and
  computes in another (`mcp/worker.py`), one job at a time. `jobs.py` decides
  (queue, time, memory, whether a job may record), `engine.py` starts and ends
  the process. A tool is written as before: `J.step("reading ...")` says what it
  does, and **its first word chooses the time limit** (`limits.kind_of`);
  `J.commit()` goes just before a change that others see, with nothing after it
  that is long or can fail: a new project is made with `store.new_project` and
  opened with `store.keep`. A tool that changes settings is added to
  `jobs._changes`. A project can lose its
  log to free memory: get it with `store.project`, never from `_projects`.
  Tests of the tools run in a thread, so that they can patch;
  `tests/test_mcp_limits.py` runs the real process and plants its faults with a
  `sitecustomize`. Stop times are in `docs/mcp_server.md` §8, for Windows and
  Linux: 1.1 s, and the next answer within 3 s only if a second process is
  ready. **The process starts with `OPENBLAS_NUM_THREADS=1`**: OpenBLAS
  otherwise reserves some 3 GB on 16 processors, which Windows counts against
  the limit. Leave that variable unset when measuring memory, or the
  measurement hides it. Time that the computer sleeps counts in the limits
  (seen when a test run was suspended overnight; not fixed).
- **What it may write** (#381): nothing by
  default; `--allow export` or `export-log` is an option of the command. A tool
  that writes calls `policy.check` first and creates files only through
  `write_folder` (`mcp/policy.py`), and is added to `WRITERS` in
  `tests/test_mcp_write_levels.py`. Tests start the server with `export-log`.
  Exports are staged in a private folder and renamed. The CI job *MCP file
  tests (macOS)* runs the half for Linux and macOS there. It is in
  `safari.yml` and runs for releases only, as the maintainer wants: macOS runs
  are few. `mcp/engine.py` has never run on macOS so far.
- **Performers are named everywhere unless `--protected`** (the maintainer's
  decision, 2026-12-27). The numbering as *Resource 1* is gone.
  What it shows and writes
  of settings goes through `without_people` (`project/privacy.py`): a setting
  that can name someone is handled there, or in `_translate_people` for a
  project saved with its log. Say what a file reveals with `exports.named` and
  `settings_may_name_people`, never from the flag. An error about a stored
  setting is worded by `checked_stored(quote=False)` there: a validator's own
  text can hold a name.
- **Names of activities and columns** (#382): `util/approved_names.py` applies the
  names file as the log is read, so nothing computed later knows the old names.
  Settings go through the list of `mcp/approved.py`, setting by setting, and
  one without a rule there is left out. Every result needs `shown`,
  `column_numbers` and `names_given`, which have no default: one that forgot
  them wrote the old column names in a program. `tests/test_mcp_approved_names.py`
  plants a name everywhere and reads every answer, picture and file: **add new
  tools and files there.** A new setting of the server also needs its line in
  `web/sessions/registry.py`, without which the web app cannot save a project.
- **Whether a project uses its cost model** is `costing.active`, and nothing
  else: `CostModel` alone takes a missing `source` as "model".
- **A change to the privacy step needs a test that reopens the project** and
  compares costs, not only names (`tests/test_mcp_saved_projects.py`).
- **Parity tests skip silently** without `PM4PY_UCM_PARITY_TESTS=1` and an
  importable `mcp`.
- `web/sessions/*` and the readers and filters of the app are now shims over
  `pm4py_ucm/project/`. **Fix the library's module, not the shim.**
- `project/compute.py` is the server's; the app has its own cached functions.
  `tests/test_parity.py` holds the app, the script and the server together.
- A new setting needs its `mcp` and `about` in `project/registry.py`. A new
  public name needs a line in `tests/test_mcp_capabilities.py`. A changed tool
  is recorded with `PM4PY_UCM_RECORD_MCP=1`.
- The settings `target`, `dependencies`, `route_rules` and `measurements` have no control in the app. It
  carries them (`CARRIED` in `web/sessions/registry.py`) until it shows them.
- `algo/redesign.py` searches the whole model, so "impossible" is a proof
  within the paths. Anything it does not understand must add a *doubt*, which
  turns that answer into *unknown*. `tests/test_redesign.py` compares it with
  the language of process trees; keep that test when touching the search.
- After editing `docs/metrics.md`, copy it to `pm4py_ucm/mcp/documents/`.

**Fast mining as the default** was measured on 2026-12-24: mining is about
15 s of the 25 minutes of test time, so CI would not get faster.

- **PyPI: 0.10.2** came before (tag `v0.10.2`, 849ef67; #360 and #362 through
  #363). Fitness and counts can rise on large models since then.
- **Run the demo notebooks one after another.** Two of them empty
  `demo/output` when they start, which breaks another that is running.
- **Open issues.** #164 is the umbrella of the MCP server. Before it leaves
  *experimental*: #385 (small local models, then the trial), and an
  installation from the released package on a clean machine. #379 to #382 are
  closed, and #383 (Python API) too. On their own: #384 (an Improve page), #386
  (command line, a trial), #387 (decision record), #396 (memory and stop times
  beside a local model, split from #380: it needs a computer with more than
  16 GB, or a smaller model). The conditions are in the issues, and
  `docs/mcp_server.md` says what is built. Older ideas: #158, #159, #163, #166.
- **Which value a case has** (the maintainer's decision, 2026-12-27).
  Grouping uses the first value that is set (`detect_case_attributes`).
  Mined conditions and `explain_waiting` use the first event only
  (`late_values=False`), so that nothing is explained by what was recorded
  after it. A measurement taken once per case is now an attribute too, and
  `describe_log` lists it in both places. `tests/test_late_case_values.py`.
  Spellings are merged by one rule: `same_value_keys` to tell whether a case
  has several values, `one_spelling` to name a value. Use them, not
  `groupby().first()` or `nunique()`, wherever a group is said to be that of a
  split; `tests/test_same_groups.py` compares the case IDs. Dashboards and
  filters keep the log's spelling on purpose: saved filters name it.
  `has_value` is in the formula engine twice, Python and JavaScript.
- **A browser test that gives a file to the Open window** goes through
  `_open_file` (`tests/browser/test_journeys_playwright.py`). In WebKit a
  file given while the window is being drawn was listed but not read; the
  test now waits, and gives it again. The app itself is unchanged.
- **A new PM4Py release turns the fast miner and the fast aligner off**
  until it is checked. To add one: read the upstream diff, install it with
  `pip install --no-deps --target DIR pm4py==X`, put DIR first on
  `PYTHONPATH`, add X to both `TESTED_PM4PY_VERSIONS` tuples and to the
  `fast-miner` matrix in `tests.yml`, then run its five test files and
  `tools/fast_miner_check.py --pm4py-tests`. Done for 2.7.23.18
  (2026-12-23), whose diff leaves the miner and the tree aligner alone.
- **Upstream:** process-intelligence-solutions/pm4py#581 waits for the
  maintainer to start PM4Py's CLA process.
- **A reply to the user who tested an RC** waits for the maintainer to
  send it: `qa-reports/2026-12-16-reply-to-user-0.10.0.md` (untracked, like
  all of `qa-reports/`).
- The deployed app picks up a release when Streamlit Cloud redeploys from
  `main` (the maintainer handles deployments).

**In 0.10.2: the optional fast inductive miner, plus faster replay and
repair** (PR #362, branch `feat/fast-miner`). It is a pm4py-ucm-owned miner
that matched the ordered PM4Py trees tested. Full BPI 2012 and 2017
discovery ran about 10–15× faster in one Linux comparison at noise 0
and 0.2. Small logs may see little benefit.
- **Code:** `pm4py_ucm/algo/discovery/inductive_fast/` (laid out and
  written in PM4Py's style, so its changes can be offered upstream) and
  `algo/discovery/miner.py`, the selection. The five call sites (UCM,
  `api.py`, families, complexity, `web/ucm_app/mining.py`) go through
  `miner.discover_process_tree`.
- **Stock is the default** in the library and on the main app.
  `PM4PY_UCM_MINER=fast` (environment), `set_tree_miner`, or
  `parameters={"discovery_parameters": {"miner": "fast"}}` turn the fast
  miner on. The web app also reads `PM4PY_UCM_MINER` from its Streamlit
  secrets (their export to the environment is not documented), and **on
  Streamlit Cloud a deployment of a branch other than `main` uses the fast
  miner by default** (`web/ucm_app/miner_choice.py`), so the staging app has
  it with no setting; `PM4PY_UCM_MINER=stock` turns it off there. The rail
  then shows a "Fast inductive miner" badge under the version (confirmed on
  pm4py-ucm-next, 2026-12-16). Treat the web choice as deployment-wide. Restart the app
  and clear cached results when switching for a controlled comparison.
  Do not use the process-wide setter as a per-session preference.
- **Gated** to the PM4Py releases in `TESTED_PM4PY_VERSIONS` (2.7.23.17 and 2.7.23.18);
  on any other it falls back to stock with a warning. The app's
  `pm4py>=2.7` resolves to the newest release, so a new PM4Py release turns
  the fast miner off until it is checked and added.
- **Checks:** `tests/test_fast_inductive.py`, and the opt-in
  `tools/fast_miner_check.py --pm4py-tests <pm4py checkout>/tests --seeds 0 5`
  (PM4Py's own test logs and its receipt hash-seed test).
- **Background and the maintainer's decisions** (both miners coexist;
  results go to the PM4Py team as suggestions; a paper is possible):
  `qa-reports/im-performance-2026-12-16/README.md` (untracked).
- **Codex's review rounds are applied unchanged:** the follow-up
  (`after-claude.patch`, NaN labels, checker validation, native enum,
  lazy loading) and the Python delta (`python-only.patch`, SHA-256
  8600e676…: loop forced-body predicate, direct sequence projection on
  ordered full graphs, full-graph reuse). After them the package was
  black-formatted at 79 columns (PM4Py's style) and the three new helpers got
  reST docstrings. The upstream check: `tests/test_fast_inductive_pm4py_ports.py`
  plus Codex's harness (71 of PM4Py's tests pass with the miner routed to
  the fast one; it needs `pulp[cbc]`, POT and pyemd).
- **Licensing (the maintainer accepted Codex's recommendations):** the
  four files that adapt PM4Py code (`inductive_fast/algorithm.py`,
  `cuts.py`, `fall_through.py`, `variants.py`) are AGPL-3.0-or-later with
  PM4Py's notice and a dated modification notice. `dfg.py`, `__init__.py`
  and `miner.py` are GPL-3.0-or-later. The ported PM4Py test and
  `tools/fast_miner_check.py` are AGPL-3.0-only (PM4Py's tests carry no
  "or later" grant). `THIRD_PARTY_NOTICES.md` is the provenance record;
  `LICENSES/` holds the full texts; pyproject uses the PEP 639 expression
  `GPL-3.0-or-later AND AGPL-3.0-or-later` with `license-files`
  (setuptools ≥ 77; the GPL classifier is gone, as PEP 639 requires). The
  rail footer's source link comes from `web/ucm_app/source_offer.py`
  (states published / local-changes / unpublished / unknown, or the
  deployment's `PM4PY_UCM_SOURCE_URL`; tested in `tests/test_source_offer.py`).
  Before pointing the staging app at a branch, push it and run
  `python tools/check_source_offer.py --open --compare` in a clean checkout
  of it. The CI job `fast-miner` pins PM4Py 2.7.23.17 and 2.7.23.18 with
  `PM4PY_UCM_REQUIRE_FAST_MINER=1`; bump it with `TESTED_PM4PY_VERSIONS`.
  **Open rights questions for the maintainer:** see the analysis README,
  round 4.
- **Also in PR #362 (cba6bc3): faster replay
  and alignment repair** (CHANGELOG "Changed — replay and repair").
  - Replay: pm4py-ucm's own `choice_signature` backtracker. A suffix-alphabet
    bound, failure memos, a label index on wide XORs and a per-sequence
    projection cache. The budget counts work done, so a cache hit is free.
    **The maintainer accepted the work-based budget; do not go back to
    exact charging.** Searches that used to run out now finish. On the
    MITOS journeys, 564 of 675 "non-fitting" variants fit (each checked
    against PM4Py's aligner).
  - Repair: `pm4py_ucm/algo/_alignment_snapshot.py` is a read-only tree
    snapshot with cached hashes. `pm4py_ucm/algo/tree_alignment_fast/` is
    an AGPL port of PM4Py's process-tree aligner with in-place state
    updates and indexed open and closed sets. It is gated on PM4Py
    2.7.23.17 and 2.7.23.18. A tree the snapshot refuses goes to PM4Py's aligner, and
    the thread-local index is released after each batch. The port matches
    PM4Py move for move, including PM4Py's known non-optimal case: 20,400
    random cases, a further 1,200 deep ones, and Codex's audit of 180,210
    lookups. It is about 8× faster. On the 548-leaf MITOS model, 54
    journeys are repaired instead of 2.
  - Evidence (untracked): `qa-reports/2026-12-17-tree-aligner/README.md`.
    Full suite on cba6bc3: 3,359 passed; PR CI green.
  - **Open, the maintainer's call (Codex advised against both):** raise
    `REPAIR_BUDGET_MAX`, or rewrite the aligner state with integer keys
    (about 2× more, at a guess).
  - **Staging was not yet serving cba6bc3 on 2026-12-17, 13:15.** Its
    source link still named b54a68d. It needs a reboot (⋮ → Reboot app)
    to pull the branch tip. Check the source link's commit afterwards.
- **Not done:** no notebook cell yet (the miner choice is not a top-level
  name, so the coverage test does not require one); the app-side reuse of
  the prepared log across noise levels is a separate PR still to do; PM4Py's
  CLA (needed before any upstream contribution) is neither read nor signed.

**From here on there is one line again.** Work branches from `main`; the
"two lines" text below is history. **`next` was deleted** after the
release (its last tip, 3a9826d, is in `main`).

**The second Streamlit Cloud app is a staging copy** (the maintainer's
decision, 2026-12-16). It used to follow `next`; it is kept only to preview
a coming release before it reaches the main app. When there is such work,
put it on a branch, push it, and ask the maintainer to deploy the staging
app from that branch. **Streamlit Community Cloud cannot change an app's
branch any more** (it identifies an app by repository, branch and main
file): he deletes the staging app (⋮ → Delete) and creates it again (Create
app → repository, branch, main file `web/streamlit_app_v7.py`, App URL
`pm4py-ucm-next`, which is free again at once). He does this himself.
Between releases it has nothing to show, and its address is published
nowhere. The README's
Overviews links point at the published site again (github.io), which the
docs workflow rebuilds from `main`.

**Streamlit 1.68 is the floor** (2026-12-16, the maintainer's decision):
`web/requirements.txt` says `streamlit>=1.68,<2`, and the maintainer's
machine runs 1.68 too. The traps below that mention AppTest 1.57 are
history; do not add code for 1.57.

**ruff and mypy run in the release check** (2026-12-16; at release only,
not in CI, the maintainer's choice): `tools/release_check.py` fails on any
ruff finding (`ruff check .`, rules F and E9 in `[tool.ruff]`) or mypy
error (`mypy`, `[tool.mypy]`: `pm4py_ucm`). The library passes both; keep
it so: run `ruff check .` and `mypy` before a pull request that touches
the library. The test of the release check sets
`PM4PY_UCM_RELEASE_CHECK_SKIP_STATIC=1` so the suite does not run them.

**Remaking the screenshots:** `python tools/screenshots.py`
(docs/screenshots.md); never edit `web/` or `pm4py_ucm/` while it runs.


## History: the `next` branch while V7 was built (now in `main`)

**Two lines.** `main` is the 0.9 line: the live deployment
(https://pm4py-ucm.streamlit.app/, V6 through the shim) and 0.9.x patches.
`next` is the V7 line (umbrella #195; the plan, the decisions and the order
of issues #187–#200 are there). Merge `main` into `next` after each 0.9.x
release, never the other way; a fix to `web/streamlit_app_v6.py` must be
ported to `web/ucm_app/` by hand. 0.10 ships as PyPI pre-releases from
`next` (see the release skill). The maintainer creates the second Streamlit
Cloud app (branch `next`, main file `web/streamlit_app_v7.py`).

**What #196 (PR #201) put in place.**
- `web/streamlit_app_v7.py` runs `web/ucm_app/app.py` with `runpy` on every
  rerun. V6 was *moved* into the package: `constants`, `logio`, `tables`,
  `logdata`, `mining`, `state`, `ui` hold the helpers verbatim; `app.py` is
  the UI script. (Marker lines and `tests/app_source.py`, which rebuilt the
  source as one text for tests that cut slices of it, were retired by
  #315: tests import the module, or read its file through
  `tests/ucm_sources.py`.)
- Siblings that import each other (`logio` ↔ `tables`, `mining` ↔
  `logdata`) keep those imports at the **end** of the module.
- `ucm_app.windows` is the draft / apply pattern for every modal window:
  `open_drafts` on the button click (never inside the dialog), widgets keyed
  `draft_key("<window>", "cfg_…")` with no `value=`, `buttons(...)` for
  Apply / Cancel. The Split window uses it. The drift guard reads the
  `draft_key(...)` calls, so a window's settings stay guarded.
- Project schema **v2**; v1 (V6) files are refused with a message
  (`sessions.schema.UNSUPPORTED`) — the maintainer's decision, no migration.
- Browser journeys (`tests/browser`, docs/browser_testing.md): CI job
  `browsers` runs Chromium, Firefox and WebKit on every PR; `safari.yml`
  runs the real Safari (label a PR `safari`, or on a published release).
  Locally: `PM4PY_UCM_BROWSER_TESTS=1 BROWSER=chromium
  BROWSER_CHANNEL=msedge pytest tests/browser`.
- `tools/layout_check.py <url> --channel msedge` captures every view at
  1440 / 1024 / 390 px. Playwright's bundled Chromium is not installed on
  the maintainer's machine; use `--channel msedge`.
- `tools/cache_audit.py web/ucm_app` audits the package.
- Project settings are declarative (#174): a `Param` names its widget key
  and `bind` (`key` / `sticky` / `slot`), and `sessions.gather_bound` /
  `restore_bound` carry 21 of the 38 parameters; the other 17 stay
  `bind="custom"` with hand-written code in the app (docs/sessions.md §5,
  §17). `WIDGET_PARAMS` is derived from the registry.

- The views are a registry (`ucm_app/views.py`, #187): name, icon, group.
  The bar at the top of the main area is drawn from it (a segmented
  control per group; two dropdowns below 640 px). The open view is the
  plain session key `view`, never a widget key; `goto_view` requests are
  consumed by `views.apply_request` before the bar. Edits to a module under
  `ucm_app/` other than `app.py` need a server restart (it is imported once,
  `app.py` is re-run).

- Logs and projects open through the **Open…** window (#188, `_open_dialog`
  in `app.py`), at the top of the rail and on the empty page; the
  main-area "Resume a saved project" / "Log source & columns" expanders are
  gone. A project is applied at the TOP of the next run (`pending_project`
  with the log's bytes, even for the log already open): applying it after the
  sidebar is drawn raises, since the sidebar's widget keys can no longer be
  written. A table opens through the window's column step (#188 part 2);
  its main-area "<format> columns" expander stays for later edits. Recent
  projects live in the browser (`web/recent_bridge`). The view bar ignores a
  value equal to what it last showed (`viewbar_shown`): after a restore the
  browser may resend the old value as if clicked.

- Saving is the **Save…** window (#189, `_save_window`), next to Open…: one
  name for every file, three cards (settings, bundle, Python pipeline) and
  the filtered-log export (moved out of the Model view). The rail's Save…
  only sets `_save_requested`; the window is drawn at the END of the rail,
  after the project's settings are gathered (that gather still runs every
  run, as the drift guards expect). The bundle is built only while the window
  is open.

- **Log columns & costs…** (#191, `_columns_window`) replaces the rail's
  Performers and Costs expanders: same keys (`cfg_resource_choice`,
  `cfg_resource_custom`, `cfg_min_support`, `cfg_cost_cols`,
  `cfg_currency`), now plain committed values edited through drafts. A
  performer attribute that is neither org:role nor org:resource is stored as
  "Other..." + its name, as before. The performer table is
  `logdata._performer_candidates`. A table's columns use `_column_mapper`,
  shared with the Open window; the main-area mapping panel only shows while a
  mapping waits for Apply.

- **Performance overlay…** (#192, `_overlay_window`) replaces the rail
  expander; same keys (`overlay_{nodes,edges}[_applied]::<hash>`,
  `overlay_heatmap::`, `overlay_heat_scope::`, `overlay_replay::`), order
  stored as before (first = ① = heat-map). Trap found here: a widget whose
  options or labels change is a NEW widget to Streamlit and loses its value,
  so the chips have fixed labels (no ① badge on them) and the folded
  statistics are a separate chip row.

- **Custom decomposition** (#193, `_decomp_window`; pure helpers in
  `ucm_app/decomp.py`): Custom in the Decomposition box (its `on_change`) or
  ✎ seeds drafts and sets `_decomp_requested`; the window is drawn just
  before mining (so a mining failure cannot keep it shut) and previews with
  `decomposition.plan_outline` on the cached `_model_tree`. Its Apply sets
  `applied_decomp` itself; Cancel / Escape (`on_dismiss`) puts back the
  choice the box had (`_decomp_revert`). `decomp_custom_{mx,mn,br}` and
  `decomp_on_*` are now plain committed keys (no widget); the operator
  checkboxes are gone, a project that turns one off is honoured with a note.

- **Organisation view** (#198, `_organisation_view`): the hand-over
  section moved out of the Model view (which keeps a pointer button) into
  tabs Hand-over network · Performers · Rates & calendar (the cost model,
  read-only, with its Edit button; see below).
  Opening the view sets `ho_mined::<hash>` (it is the request to mine).
  Click-to-highlight lives in `_SVG_VIEWER_TEMPLATE` (anchors
  `#pm-performer-…`, classes from `handover_graph(node_urls=True)`); the
  performers table is `pm4py_ucm.performer_profile` via the cached
  `mining._performer_profile`, which reuses `_handover_network`, as the
  dashboards do, so all three agree. Pass cached functions their arguments
  spelled out: `tools/cache_audit.py` cannot see through `*args`.

- **Cost model** (#175 stage 1, `_cost_model_window`, pure helpers in
  `ucm_app/costwin.py`, library `pm4py_ucm.algo.cost_model` +
  `util.timing.WorkingHours`). The committed model is the plain dict
  `cfg_cost_model` (registry `cost_model`, bind `key`). It reaches every
  cost consumer through **one** door: when its source is `model`/`both`,
  the app adds `("cost_model", <json>)` to the filter spec it computes with
  (`filter_spec`; the saved one is `filter_spec_saved`), and
  `_apply_log_filters` prices the events FIRST (before the privacy step,
  since rates name real performers), writing column `cost:model`;
  `cost_columns` then names that column (`log_cost_columns` is what the
  project saves). The exported script mirrors it (`COST_MODEL`,
  `cost_model_active()`, `cost_columns()`). The window's widgets are keyed
  `cm_*_<gen>`; Suggest and a CSV load re-seed under a new generation. Its
  working-hours widgets are always drawn (greyed at 24/7): Streamlit
  forgets an undrawn widget's value. With privacy on, the window still
  lists real names (it reads the raw log), and a bundle translates the
  model's names to pseudonyms (`sessions.privacy._translate_cost_model`).

- **Business calendar** (#175 stage 2, part 1; `_calendar_window`, pure
  helpers `ucm_app/calwin.py`, library `util.timing.BusinessCalendar`).
  Committed dict `cfg_calendar` (registry `business_calendar`) and the
  rail's switch `cfg_clock` (registry `clock`, drawn only with a
  calendar). `clock_calendar_json` (the calendar on the working clock,
  else "") is the extra cache-key argument of `_mine`, `_mine_split`,
  `_mine_family`, `_handover_network`, `_performer_profile`;
  `_cost_params(cost_columns, calendar_json)` hands it on. Every duration
  is a difference of `calendar.clock(t)` values (working seconds since a
  Monday), so the formulas did not change, only their timestamps. The
  dashboards (part 2, #175) read `wdt`/`wsdt` built by `build_fact_table(
  calendar=…)`: `engine._dur_dt` / `_sdt(durations=True)` in Python, `t.ddt`
  / `sdtDurOf` in JS; `fmt(…, working)` / module flag `WORKING` (set by
  `decodePayload`) print `work-h`. Dates and endpoint order keep `dt`.
  The cost model now stores `hours` ("24/7"/"calendar");
  `costwin.priced` injects the calendar in force into the spec.
  Calendars per role and resource (#175, after part 2): the window's
  *Calendars per role and resource* expander (`_cal_people`; tables
  `_cal_sh/_ro/_rs_*_{g}`, all read by `_cal_current(g)`, which every
  re-seed uses so a preset or a holiday load keeps them). The calendar
  dict gains `shifts` / `assign` (and `process_holidays` when false);
  only an event's own time moves (`timing.event_seconds`: overlay service,
  cost hours, `performer_profile`, the dashboards' `wsvc` buffer).
  Privacy: the app translates the computing calendar
  (`clock_calendar_json`) with `_privacy_mapping`, bundles via
  `sessions.privacy`, the export keeps `PRIVACY_MAPPING` for `calendar()`.
  Cost along the model (#175, last item): `performance._BranchCostIndex`
  climbs from an arc's `_tree_python_id` to the child of its fork's tree
  node and sums the activities' `cost_total` there (duplicate labels
  shared by leaf traversals); edge metrics `cost_branch_*`
  (`COST_EDGE_METRICS` ⊂ `TRAVERSAL_METRICS`, so they trigger the
  replay), the overlay window's edge *Cost* chip row. Per scenario:
  `_scenario_cost_table` (cached on the synthesis fingerprint; scenarios
  zip with `clustering.variants` in order) and `_scenario_cost_panel`
  under the Simulation tab's coverage/compare figures.

- **Family = Family + Compare** (#199): one view, the attribute row
  (`family_attr1/2` + Suggest popover) above `st.tabs(..., key="family_tab",
  on_change="rerun")` — lazy tabs: only the open one runs (`tab.open`).
  `family_tab` is sticky (NOT_PERSISTED). `views.ALIASES` maps an old
  "Compare" to Family + `_view_tab::Family`. `family_attrs_mined` records
  the attributes a family was mined with; Compare/Report say so when the
  pickers moved on. Report tab = the interactive report + the old
  Downloads block.

- **Scenarios tabs** (#200): settings + *Synthesize* + an **Export**
  popover (`_scn_exp_c`, filled at the END of the view so it sees the
  Simulation's selection) above lazy `st.tabs(key="scn_tab")` — Scenarios ·
  Conditions · Simulation. The filtered log moved from the Simulation into
  Export; `_sim_selection` reads the sticky `sim_*` mirrors so it works
  with the Simulation tab closed. A/B pickers share `_AB_PICK_CSS` with
  Family's Compare (`--pm-a` / `--pm-b` tokens lift them on dark).

- **Filter the log… window** (#190, `_filter_window`; pure parts in
  `ucm_app/filterwin.py`): committed filters = plain dict
  `flt_committed` (+ `_activity_cap`, `_variant_cap`, `rename_map_applied`
  as before) → `filterwin.build_spec` → `filter_spec` (same shape as V6).
  The rail button seeds a draft (`_fw_draft`, plain dict); every widget is
  seeded from it (`_fw_seed`) and writes back via on_change/on_click
  CALLBACKS — a button handled in the body runs after the summary at the
  top, which then shows stale counts. Tabs are buttons (`_fw.TAB`), not
  st.tabs. `before(spec, stage)` = a tab's population; the apply order in
  `_apply_log_filters`/codegen was changed so the time window is stage 4
  (before cycle time, variants); then (follow-up) ƒ moved to stage 1,
  before activities, and variant_cap to stage 5, with the ranks — tab
  order = apply order, held by tests/test_filter_window.py
  (`test_tabs_follow_the_order_filters_apply_in` parses both
  `_apply_log_filters` and codegen). ƒ `starts_with` / `ends_with` are
  variadic (FUNCTIONS arity -1) in formula.py AND dash-engine.js. Restore: `_apply_filter_spec_to_state` →
  `filterwin.coerce`; the old `flt_*` widget keys and `log_filter_on` are
  gone. `st.html` strips SVG — the mode pictures go through `st.image`.

- **Cleaning tab** (#185): `pm4py_ucm.util.case_filters` (public),
  stage 1 in `filterwin.ORDER` (before ƒ), keys start/end_activities,
  length_range, require_activities (+require_mode), forbid_activities.
  Since #184 the case filters are stage 2 and every later stage moved up
  by one.
- **Next steps** (#194): `ucm_app/guide.py` (pure: STAGES, STAGE_DONE,
  RULES, suggest, journey, log_facts, VIEW_FEATURES, LEARN); app side =
  `_guide_facts` (reads cached `_guide_log_facts` + session state),
  `guide_ui.do` (sets, filter tab, `_<window>_requested` flag, `goto_view`),
  `guide_ui.dialog` drawn after the Save dialog. Every window now also opens
  from a `_<name>_requested` flag (open, save, cols, filter, rename,
  overlay, split; decomp via `_decomp_open`). Session-only state:
  `_guide_views_seen`, `_guide_saved_fp`/`_guide_cfg_fp` (unsaved
  changes), `_guide_split_verdict` (set when the split window opens).
  Explain is "done" only by visiting Scenarios/Organisation/Dashboards (the
  heat-map is on by default). `tools/guide_journey_ucm.py` generates the
  journey UCM from the table. Docs: docs/next_steps.md.
  Follow-up: `Rule.where` + `guide.contexts`/`context_cards` drive the
  `guide_ui.inline(ctx, here=)` panel (end of each window body; under every
  view's title, where this run's facts are stored in `_guide_facts_last`
  for the windows of the next run). `suggest` picks distinct destinations
  first. `_context_facts` = the contextual numbers. Start page =
  `_start_page` (samples via `_start_open_sample`, gallery crops of
  web/PM4Py-UCM-*.png at 16:9). docs table = `guide_journey_ucm.py --docs`
  (test-held).
- **Size guards and static text** (#311): `tests/test_app_size.py` holds a
  ceiling on `app.py`'s lines (`APP_LINES`, to lower after each
  extraction; the test also fails when it is more than 200 above the
  script), the count of `globals()`, the list of functions over 150
  lines (`LONG_FUNCTIONS`, with reasons; an entry that is no longer long
  must be taken off), no module importing the script, no module changing
  its own module-level value (`MODULE_STATE`), and that no test reads a
  rebuilt source or a marker line is back (#315).
  The SVG viewer's page and the main style sheet are
  `ucm_app/assets/svg_viewer.html` and `app.css`, read by
  `assets.text(name)` on their modification time (no restart needed
  after editing one); tests read the files, not the script.
- **The Organisation view** (#313, the pilot view):
  `ucm_app/organisation_ui.py`, `view(Inputs)`. `Inputs` is a NamedTuple
  of ten fields (the shared record `log`, then nine of its own) the
  script fills where it used to call the function; the view unpacks it
  into the names its code used, so the body is the script's, unchanged. The viewer (`_svg_viewer`, with its notes) and
  `_fmt_cost_v` / `_fmt_duration_s` moved to `ui.py`, so a view needs
  nothing of the script to draw a model. After the second checkpoint of
  #305 (decided 2026-12-14): the six fields every view repeats are one
  record, `inputs.OpenLog` (log bytes, kind, columns, hash, name, filter),
  built once by the script (`_log_here`) and held as `log` by `guide.Run`
  and by each view's own `Inputs`. Nothing else goes in it: a test holds
  its six fields. A view's own needs go in its own record.
- **The Filters window** (#312): `ucm_app/filterwin_ui.py`, 36
  definitions moved under their names (`window`, `open_drafts`,
  `min_group`, `privacy_switch`, `formula_reference` for the script). It
  already took what it needs as one mapping (`ctx`), so no host record.
  `_image` moved to `ui.py`; `_RES_BUILTIN` / `_RES_OTHER` to
  constants.py. Its cached functions are plain imports from `logdata`
  (no test replaces them; look one up at call time if a test must).
  `tests/test_v7_windows.py` draws a window alone on the 37-case log.
  **Session keys are one page now, `docs/session_keys.md`**, with what
  each value is about: add a moved feature's keys there.
- **Next steps' interface** (#312, first step): `ucm_app/guide_ui.py`
  holds `guide_ui.inline`, `guide_ui.do`, `_guide_card`, `_guide_grid`,
  `guide_ui.dialog` under their names; the script uses `inline` and
  `dialog`, and `do` is there for a test and for the tutorial's
  interface; `_guide_facts(run)` stays in the script (it
  calls a cached function defined there). `decomp.open_window(state,
  revert_to)` is what opens the decomposition window (the script's
  `_decomp_open` calls it); `_SAVE_OPEN` is in constants.py. A window
  that moves out next imports `guide_ui.inline` directly.
- **The Dashboards view** (#313, the first view that was script
  body): `ucm_app/dashboards_ui.py`, `view(Inputs)` **returns the fact
  table**, and the script binds it where it used to compute it:
  `_ft = _dashui.view(...)`, the name the parity corpus reads from the
  script's globals. The pattern for a script-body view: what later code
  or a harness reads becomes the return value, bound in the script under
  its old name; nothing is put in session state for a test. Its
  statements are the script's in the script's order (compared with
  `ast.unparse`), with three differences: the heat-map of a pinned model
  is handed in (`model_heat=_model_heat_kwargs()`, which reads the
  script's globals), the family's report is a function the script hands
  over (`_dash_family_report`, called where the block was, so a table
  that cannot be built still stops the view before any report), and
  `return _ft`. The cached `_fact_table`, `_dashboard_suggestions`,
  `_dashboard_html_cached`, `_behaviour_clustering` and
  `_DEFAULT_DASHBOARD_SPECS` moved with it (nothing else used them);
  their marker is where the *Dashboards (cached)* section was. The view's
  body keeps the script's four-space indentation on purpose: its
  *About these numbers* text is an f-string with lines at column 0, so
  `textwrap.dedent` / `indent` cannot be used on a block that holds one.
  The parity harness now forgets `p_doc`, `p_jucm`, `p_log`, `p_facts`
  before each run. **The cached page's key must hold every input of the
  table** (`table_inputs`; the table itself is not hashed): a review of
  #333 found the page of another name, currency or column mapping
  served from the cache while `_ft` was right, so parity passed. Where
  a Python result is shown through another cache, test what the page
  holds, without clearing the cache between two renders
  (`_page` in tests/test_v7_windows.py). `pending_pin` is dropped when
  another log is accepted and when a project is restored. Next by size: Model, Scenarios, Family; each assigns
  far more names than Dashboards did, so do the inventory first.
- **A wait is never negative** (2026-12-15, the maintainer's decision
  after a user's report; it replaces the recorded rule "reported
  negative, not clamped"): an overlap is a wait of 0 in
  `performance.compute_performance_stats` (edge waits),
  `handover.discover_handover` (edge delays, as the per-case figures
  already did) and the dashboards' `actWaiting` in **both** engines
  (`engine.py`, `dash-engine.js`: change one, change the other; the JS
  parity test holds them). The count of overlaps is kept beside the
  statistic (`pair_overlaps`, `HandoverEdge.overlaps`,
  `HandoverNetwork.overlaps`). Order is still by completion time.
  Next steps has two data notes for it: the card *Activities overlap in
  a case* (stage *explain*, so that a note with nothing to do never
  holds the journey back: a stage is "next" while one of its cards
  applies) and the repeats card's "same time as the event before" count.
  A fuller data-quality report (what the reader dropped or changed) is
  #348: the *Data quality* expander under the log's card
  (`ucm_app/quality_ui.py`; the notes are the library's
  `util/data_quality.py`, which the exported pipeline prints too). The
  raw table is profiled inside `_read_log_for_scenarios(..., profile)`,
  before `_format_csv_df` changes it; `logdata._read_log_and_profile`
  caches both, `_load_log_df` is now a plain wrapper over it. A remedy
  is the button of a Next steps card of context `quality`
  (`guide.PANELS`); the overlap count is `overlap_successions` for both. From the recheck of the same day: **what overlaps is
  read from the instants, the delay from the clock** (a closed period
  maps two instants to one working second); **an event without a usable
  start gives no wait** anywhere (hand-over fell back to the completion;
  only a log with no start column measures completion to completion);
  the `overlaps` fields are **last** in `HandoverEdge` and
  `HandoverNetwork`, which are public and can be built by position;
  `to_rows(overlaps=True)` is opt-in. `tests/test_wait_overlaps.py`.
  The dashboards keep a case's start as unsigned 32-bit seconds only
  when every start fits (1970 to 2106), else as exact numbers
  (`contract.build_fact_table`); a single case longer than 136 years is
  still out of range.
- **Release review of 15 December 2026** (Codex, files in
  `qa-reports/2026-12-15-assessment-345/`; "keep the refactoring, hold
  the release"): seven findings, all fixed on `fix/release-gate`. The
  maintainer's decisions: **a protected bundle carries no dashboard**
  (`sessions.privacy.pseudonymised_bundle` sets none; `left_out` counts
  them and the rates or shifts for people not in the log, which
  `_limit_people` drops; the Save window says both); and the privacy
  step is described as protecting a file, with the exported filtered log
  as the way to work on protected data (Save window, `docs/privacy.md`).
  He will ask for another review before any release. What to carry:
  - **After a protected log, the session's cost model and calendar are
    not carried to the next log** (`_accept_log_bytes`, when the
    committed filters hold the privacy step and the bytes differ); the
    script says so once (`_protected_settings_dropped`). The control:
    without the step they follow. Not covered: the same bytes, a step
    switched off before opening, the recent projects. Codex warned
    against clearing preferences in general: this is the narrow case.
  - **Protected data has its own set of dashboards** (#353, after two
    rechecks; a filter for a real *Resource 1* selected the cases of
    whoever got that pseudonym). `filterwin.dashboards_key(file_hash,
    committed, csv_columns)` is the file's hash without the step, and
    `<hash>-p<mark>` with it (the mark: the step's settings and the
    column mapping). The script computes it once (`_dash_key`) and it is
    the **one** identity of the dashboards in a run: the bridge, the
    page's `storageKey` (handed to the view as `Inputs.dashboards_key`)
    and a project's restore. **Never use `file_hash` for dashboards
    again.** The bridge marks the snapshot it keeps for Save with that
    key (`dashboards["key"]`); with the step on,
    `_stash_pending_dashboards` restores only dashboards carrying the
    same key, and the project's notes say when they were left out.
    **An imported definition is checked too** (the recheck of f9ccaae):
    the dashboards view hands the page `definition_scope` =
    `filterwin.definition_scope(key)` (an opaque `v1:` digest) only when
    the key is not the file's hash; *Save definition* writes it as
    `dataScope`, *Load definition* compares it **before** changing
    anything and refuses, in a modal, a file from other data in both
    directions (unmarked on protected, marked on the original, another
    mapping). Unprotected definitions stay portable. Journey
    `test_a_definition_loads_only_on_the_data_it_was_made_on`. Not built,
    by decision: rebinding an old filter to pseudonyms. Dashboards made
    with the step on before #352 are still under the file's hash.
  - **Each was two valid things in sequence, or a log beside another
    part of the same download.** `tests/test_v7_sharing.py` reads a
    bundle as the recipient gets it, every member, and opens one project
    after another in one session. A new thing that travels in a bundle
    gets a marker test there.
  - **A live widget wins over what a restore seeds** (`state._sticky`).
    A restore that means "nothing chosen" must remove the widget's key
    and its `_keep::` mirror: `_apply_project_config` does it for the
    Family pickers, `_accept_log_bytes` for a new log.
  - **A session key that keeps something prepared must hold every input
    of what prepared it**: the Save window's `logexp::` key lacked the
    kind and the mapping. Third time after the dashboards' page and the
    family's fingerprint.
  - `_accept_log_bytes` returns early only for the same bytes **under
    the same name**.
  - Not done from that review: a browser journey of two mappings with
    real downloads (Codex's `browser345.py` has one); the A → B
    transition matrix of every state group; the per-tab cut of Family;
    a memory bound for large grids; the newcomer study.
- **The last issues before 0.10.0** (2026-12-15, branch
  `release/0.10-last-issues`, reviewed by Codex in four rounds from
  bundles, then pushed as PR #354 into `next`; built in parallel
  worktrees, merged and tested once). **2026-12-16, the documentation
  pass before the release:** Codex's last fix (a blank performer is
  missing in discovery, hand-over and data quality:
  `names.performer_present`); a real bug found while making the
  screenshots (a project's cost overlay was dropped by the two-step
  open, `rail_ui`; test in `test_v7_projects`); `tools/screenshots.py`
  remakes every screenshot (`docs/screenshots.md`; do not edit `web/` or
  `pm4py_ucm/` while it runs: the launcher's reload resets the version
  shown); the start page's gallery is `constants._START_GALLERY`; both
  READMEs, tests/README (generated), session keys, a new
  `docs/maintaining.md`, the architecture page and the goal model are
  current; `web/streamlit_app.py` now runs V7 (the cut-over's switch,
  effective when this reaches `main`). Then fixed: the suggested
  *Bottlenecks* dashboard squeezed three KPI tiles into slivers at
  1280 px (a widget's saved span of 4 beat the two-column rule of the
  < 900 px frame; `dash-ui.js` `_fitSpan` caps it; browser journey
  `test_a_widget_saved_four_wide_fits_a_two_column_grid`). Earlier rounds:
  - **#351, conditions in plain language**:
    `scenarios.plain_language.describe_condition(expr, specs)` reuses the
    minimiser's DNF parser; the synthesis keeps `group._attribute_specs`
    (names, `scale_factor`, raw enum values), the condition report has a
    column `in_words`, the Conditions tab a sticky toggle
    `scn_cond_words` (not persisted). Variant and loop-counter
    conditions are said not to be rules. **Not written into the `.jucm`**
    (byte stability; the maintainer may want it as a description).
  - **#350, a hand-over on the model**: `ucm_app/handover_model.py`
    (picker in the Hand-over network tab, chip on the Model view; key
    `ho_on_model`, dropped by Clear, a new log, a restore, or with a
    note when the pair is gone; since Codex's review, bound to an
    identity scope `ho_model_scope` = file, privacy settings, column
    mapping and performer attribute, cleared with a note when it
    changes, picker values are `(from, to)` tuples), library
    `performance.pairs_on_model` and `model_to_svg(highlight_pairs=…)`
    (the coverage channel, so the heat-map is off meanwhile). SVG only;
    PNG, BPMN, dashboards draw the plain model; no counts on stubs; a
    pair behind a dynamic stub is not placed. **The overlay's grey count
    stays beside the orange hand-off count** (maintainer, 2026-12-15:
    context).
  - **#349, authorisation check**: library `algo/authorisation.py`
    (`Permissions`, `suggest_permissions` at 5 %, `check_authorisation`
    → `AuthorisationResult`); semantics: permitted by the event's role
    or an explicit resource row; no role and no resource row is
    *undetermined*, not a violation. **Since Codex's review of dafd43e**:
    the committed value is `{"rows": [[activity, kind, name, permitted]],
    "checked": [activity, …]}` (+ `left_out`); an activity is checked
    when it is in `checked`, even with no ticked row (then every
    determinate event is a violation); the window has a *Permitted* tick
    and a *Share* column (the maintainer's bug: he ticked the delete
    boxes); a protected column's names are translated only through the
    mapping (`mapping.attrs["protected"]`, which since Codex's review of
    a2435fc names the role/resource columns asked for even when the log
    lacks them; typed keys by column and pseudonym in
    `attrs["keys_by_alias"]`, so 42.0 and "42.0" stay two people in
    memory, not through a mapping CSV), an unmatched name is dropped,
    never matched to a pseudonym; a blank or space-only role/resource is
    missing (`names.name_key` gives `None`); rates and shifts in a
    protected bundle use the same typed lookup; the Organisation tabs are
    keyed (`org_tab`) so Apply returns to *Authorisation*; sharing drops grant rows of absent people but keeps
    coverage; labels are kept exactly; a result with nothing judged is
    not a pass. Window `authorisation_ui.py` + `authwin.py`, committed
    `cfg_permissions` (param `permissions`), Organisation tab
    *Authorisation*, protected bundle translation (`translate_permissions`,
    `_limit_people`), dropped after a protected log, exported
    `PERMISSIONS` + `run_authorisation`. **Not built**: the mark on the
    model, the dashboard metric, separation of duties, a rail button.
  - **#346, share a completed tutorial**: `tutorial_present.share_card_svg`
    (1200 × 630, rasterised in the browser by `share_png_island`, no new
    dependency), `share_links` (Bluesky intent with text; LinkedIn
    `share-offsite` with the repository's address only: not in
    LinkedIn's current docs, the plugin's form), `completed` /
    `completed_at` against the catalogue of the moment; local date from
    `st.context.timezone`. Not tried: Safari/Firefox canvas export.
  - #348 and #337: see their paragraphs above. Since Codex's review,
    **one timestamp policy** for the app and the exported script,
    `pm4py_ucm/util/timestamps.read_timestamps` (numbers are Excel serials
    or epochs, day-first only for text, a column is accepted when at
    least one and half of its present values read); start rows are
    paired with completions per case and activity; and **every reader of
    a performer or cost setting uses `util.names.attribute_names`**
    (commas separate names: `Assigned To` is one column).
  - #351 since the review: counters come from the synthesis's inventory
    (`group._loop_counters`), only supported literals are paraphrased.
    #346: badges in stage order, the card with the logo, two share texts
    (Bluesky ≤ 300 characters; a longer one to copy).
- **#315 done** (2026-12-16, branch `maint/315-session-keys-and-slicing`):
  the 16 source-slicing test files import the modules or read their files
  (`tests/ucm_sources.py`); those that need Streamlit skip without it and
  run in CI's `v7-app` job; `tests/app_source.py` and the 27 marker lines
  are gone. The keys page has an audit of the keys that describe a log
  (each names its log, is dropped when another is taken, or is seeded
  before use), and a window's drafts and working tables are now dropped
  when another log is taken (`projects_log._forget_window_work`). The
  aliases are gone (`tutorial_ui.facts`, `guide_ui.inline`, … are the
  functions themselves; `tutorial.WHY`/`TIP_MISSIONS` retired). The start
  page is `start_ui.py`, the cost screen and replay gate `gate_ui.py`
  (`screen_and_gate(Inputs) -> Gate`). `app.py` is about 1,630 lines.
  Codex reviewed PR #357 (`qa-reports/2026-12-16-review-357/`): three
  older defects fixed in it, each with a test that fails on the old code
  (`tests/test_v7_session_scope.py`, and a browser journey): the
  previous log's filters dropped in `_accept_log_bytes` before the rail
  and the bridge read them (the dashboards said "protected" beside a raw
  export), plus a recheck of the dashboards key before the view; the
  gate's identities include the mapping (`gate_ui.screen_fingerprint`,
  `replay_fingerprint`); the family's merge option reset on another log.
  The protected branch now drops only committed values; the working
  copies go by `_forget_window_work`. No test runs package source as
  text any more (`test_app_size.py` checks it).
  Left, by choice: cutting up the long functions (the list in
  `tests/test_app_size.py`), merging the three `projects_*` modules (no
  longer forced apart, but each is coherent), and the log reading and
  column mapping still in the script.
- **One record for what a cached result depends on** is now the pattern
  in two places: `family_id.Base` (#337) and `dashboards_ui.TableKey`.
  Both exist because a cache that does not hash its big argument was
  keyed by a hand-written list that missed inputs. Each has a test that
  holds the record to the parameters of the function that computes.
- **Opening, saving and restoring are modules** (#314, 2026-12-15):
  `projects_ui.py` (the Open… window and its steps for a table, a wide
  table and a project; the recent projects; the Save… window, its export
  check and the filtered log's export; the two bridges' fragments),
  `projects_log.py` (`_accept_log_bytes`, `_normalise_log`, the two
  fingerprints) and `projects_restore.py` (`_apply_filter_spec_to_state`,
  `_apply_project_config`, `_stash_pending_dashboards`). `bridges.py`
  holds the guarded imports of `sessions` and of the two bridges, with
  their `_…_OK` flags. `app.py` is 2,218 lines. What to know:
  - **Three modules, not one, because of where tests cut the source.**
    A module's body goes back whole at its marker. The restore tests cut
    from `_sticky_seed` (in `state.py`) to `_stash_pending_dashboards`;
    the upload tests cut from `_accept_log_bytes` to the state helpers'
    heading. So taking a log sits before the state marker, the restore
    right after it, and the windows further down. One module would have
    put a dialog's decorator inside a stretch that is run with a stub for
    `st`. When `tests/app_source.py` goes (#315), the three can be one.
  - **The Save window is handed its run's context** (`_save_dialog(...,
    ctx=...)`: the filter, the mapping, the cases the pruning dropped).
    It was a dictionary at the script's top level, filled before the
    window opened: in a module that would be every session's.
  - `_accept_log_bytes` is the one place where what describes the log
    before is dropped (filters, caps, family, Filters draft, pin, the
    rail's first-choice flags, the split). Add a new such key there.
  - Tests that read the Save window or the Open steps as text read
    `projects_ui.py`; those that read the restore read
    `projects_restore.py`.
- **The windows and the rail are modules** (#312 and #313, 2026-12-15):
  `overlay_ui.py`, `decomp_ui.py`, `rename_ui.py`, `split_ui.py`,
  `columns_ui.py` (with the column and wide-table mappers),
  `costmodel_ui.py`, `calendar_ui.py`, and `rail_ui.py`. `app.py` is
  3,564 lines: imports, the tokens and style, the Open… and Save…
  windows with project restore (#314), the start page, the call of the
  rail, the log's reading and mapping, the filters, the cost screen, the
  replay gate, the mining, the log card and view bar, and the five view
  calls. What to know:
  - **No window read a script variable**: each took what it needs as
    arguments, so there is no record. A window's functions and constants
    moved as they are and the script imports back the names it calls
    (`from ucm_app.overlay_ui import (…)`).
  - **The rail returns what the script reads of it.**
    `rail_ui.rail(Inputs) -> Rail`: the `with st.sidebar:` block, moved
    whole, and a record of the 27 names it assigns that anything later
    reads; the script unpacks it at once under the names its code uses
    (`_rail_now`). **A setting added to the rail that the script, a view
    or the Save window must read is a new field of `Rail` and a new name
    in that unpacking**: a test holds the two to each other. A name the
    script only reads through `globals()` (`_view_heat_args`,
    `_model_heat_kwargs` read `overlay_*` so) must be in the unpacking
    too. Every field is assigned on every path through the block; keep
    it so, or the `return` raises where the script went on.
  - **Two placements exist for the tests that cut the source**:
    `_seed_csv_state` is in `state.py` (the restore tests cut from
    `_sticky_seed` to `_stash_pending_dashboards` and need it there),
    and the columns module's marker is at the window's section, not
    where its first function was. The rule: a module's marker never goes
    inside a stretch a test cuts out and runs.
  - **A choice kept for the session with a "done" flag kept per log is
    a trap** (the review of #339–#341): `cfg_cost_cols` and the performer
    choice are the session's, `cost_cols_seeded::<hash>` and
    `performer_seeded::<hash>` say a log had its first rail. Taking
    another log cleared the choice and not the flag of the log taken, so
    a log opened again skipped its first choices. `_accept_log_bytes`
    drops both flags for the log it takes. `tests/test_v7_rail.py` opens
    one log after another in one session and reads what the script holds
    after the rail (`HARNESS`: the script's globals, and a button that
    takes a log as the Open window does); it also sets settings to values
    of their own and reads them back, which the test of the record's
    field names cannot do.
  - The calendar and cost model windows seed their tables under a new
    number at each opening (`_cal_gen`, `_cm_gen`); the seeding drops the
    number before. The last draft still stays after the window closes:
    to decide in #315.
  - Tools, untracked, in `qa-reports/2026-12-14-move-tools/`:
    `funcs.py` (what each function left in the script reads of it),
    `move_funcs.py` + `cfg_w_*.py`, `verify_funcs.py`, `move_rail.py`.
  - **Still reading script variables**, so not movable as they are:
    `_save_window` and `_save_log_export` (`_save_ctx`), the start page
    (`_tut_host`), `_replay_cost` (seven), `_dash_family_report` (two).
- **Every view is a module** (#313, done 2026-12-14): `model_ui.py`,
  `scenarios_ui.py`, `family_ui.py`, after `organisation_ui.py` and
  `dashboards_ui.py`. Each has `Inputs` (`log: OpenLog` first, then its
  own fields) and `view(inputs)`; the script's `if _view == "…":` block
  is the call. `app.py` is 6,108 lines: imports, the script's own cached
  functions, the windows still to move (#312), the rail, the mining, and
  the five calls. What to know:
  - **The bodies are the script's, unchanged**, compared by `ast.unparse`
    (Scenarios 17 statements, Model 36, Family 4). A value the block read
    from the script is a field unpacked at the top of the function under
    the name the code used. Where the block *called* a script function
    that reads the script's globals (`_model_heat_kwargs`,
    `_view_heat_args`), the function itself is the field, under its own
    name, so it is still called where the block called it.
  - **What moved with each view** is what nothing else used: the
    synthesis and simulation with Scenarios; the family's mining,
    renderings and report with Family (the script imports back
    `_build_family_report` for the dashboards and
    `_detect_family_attributes` for Next steps). Shared by two views and
    now in `ui.py`: `_ProgressUI`, `_AB_PICK_CSS`, the heat-map palettes'
    names and words (`_HEAT_PALETTE_LABELS`, `_heat_palette_now`,
    `_heat_colour_words`).
  - **The mining stays in the script**: every view reads `mined`. The
    Model view only draws it.
  - **A module's marker is at its call site**, never where a moved
    function was: `tests/app_source.py` puts the whole module back at the
    marker, and a test that cuts the source between two functions
    (`_read_log_for_scenarios` … `_load_log_df`) took all of
    `scenarios_ui.py` in when the marker stood where `_synthesize` had
    been. (Dashboards' marker predates this and sits in a harmless
    place.)
  - **A block that becomes a function can raise where the script did
    not**: a name read before the block assigns it found the script's
    earlier value at module level and is an UnboundLocalError in a
    function. Checked for the three (none). The tools are kept,
    untracked, in `qa-reports/2026-12-14-move-tools/`: `inventory.py`
    (what a block reads and leaves behind), `deps.py` (who else uses a
    script function), `move_view.py` with one configuration per view,
    `verify_move.py` (the comparison), `check_unbound.py`. They will
    serve for the windows.
  - **A kept family has two guards, and both must name every input**
    (the review of #334–#336): the script's `_family_base_fp` runs on
    every view and drops `family_result`; the Cells tab's `_family_fp`
    adds the attributes and runs only when that tab is drawn. The base
    lacked the cost columns and the calendar (the Dashboards' session
    report showed a stale family); the tab's lacked the replay (a second
    family got the first one's kept drawings, since the renderers trust
    the fingerprint and do not hash the family). A project restore drops
    the family, its fingerprint and `family_attrs_mined`, even on the
    same bytes. **Since #337 the two are one record**:
    `family_id.Base` (every mining input but the partition), built once
    a run by the script (`_family_base`) and handed to the view; the
    script's guard is `family_id.base_fingerprint(base)`, the Cells tab's
    is `family_id.fingerprint(base, Partition(...))`. **A new mining
    input is a new field of `Base`**; `tests/test_family_id.py` fails a
    parameter added to `_mine_family` until it is placed, checks that
    each field changes the identity, and that no drawing setting
    (notation, heat-map, palette, currency) is in it: those belong to
    the renderings' own cache keys, and in the identity they would force
    a re-mining. `tests/test_v7_family.py` goes from the Family view to
    the Dashboards and back; a tab tested alone would have shown none of
    the five.
  - **The Family view is one function per tab** (the last box of #337):
    `_family_view` draws the title, the attribute row and the tabs, and
    calls `_cells_tab(CellsTab)`, `_compare_tab(CompareTab)` or
    `_report_tab(ReportTab)` for the open one. Each record holds
    `log: OpenLog` (its `log_name` already ``log`` when the log has
    none) and what that tab reads of the view, unpacked at the top under
    the names the code used; the bodies are the tabs' own, compared by
    `ast.unparse` (15, 2 and 2 statements; no name read before it is
    assigned). Nothing a tab assigns is read after it: the tabs share
    only `st.session_state` (`family_result`, `family_fp`). **A value a
    tab newly reads of the view is a new field of that tab's record.**
    `tests/test_v7_family.py` goes Cells, Compare, Report and back on
    one mined family. The three are still on the long-function list.
  - Also from that review, done in #338: `_detect_family_attributes` is
    in `logdata.py`, Pillow's pixel limit is raised in `mining.py` only,
    and a test watches the synthesis being handed the decomposition.
  - Tests that read a view's code out of the script read its module now
    (`test_views.py`, `test_accessibility.py`).
  - **Left as it is, to do next in each view:** all three are listed
    long functions; cut each into one function per tab (Family's is done,
    #337, above), then use the record's names instead of unpacking. No view is drawn alone in a test yet
    except Organisation and Dashboards: the other three need a mined
    model or a family, and are tested through the real app
    (`tests/test_v7_projects.py`).
- **Review of #327–#331** (Codex, 2026-12-14; files in
  `qa-reports/2026-12-14-review-327-331/`): no regression from the five
  moves; seven older defects fixed on top of them (changelog). What to
  carry forward:
  - **A card under a view's title acts in its button's callback**
    (`guide_ui._leave_and_do`): the rail's widgets are drawn before the
    view, so a card that sets one (Decomposition → Custom) cannot do it
    in the body. A card inside a window still acts in the body and
    reruns, after the window's `on_leave` (Filters passes its Cancel).
    A window that moves out and keeps a draft passes its own.
  - **A test that draws a panel alone cannot see the widgets the app
    drew before it.** The decomposition card's isolated test passed for
    two weeks while the real route raised. One test through the real app
    per route that sets a widget's key.
  - **The Time tab's mode is in the filters only with dates**; without,
    it is the draft's `mode` (a preference). Both reset routes go
    through `_clear_dates`.
  - **`FILTERS` in tests/test_v7_windows.py draws the window on every
    run**, so it cannot show that a draft was removed; `ONE_OPENING`
    draws it from its opening to its Apply or Cancel. After a dialog
    closes, AppTest (1.57) cannot draw its widgets again in the same
    session: reopen in a fresh one that holds what was committed. In the
    full app under AppTest 1.57, a button *inside* a window is handled
    only if the run draws the window, and the app does not: test such a
    button in the isolated harness.
  - Guards added: relative imports of the script, mutable default
    arguments, `log: OpenLog` by annotation. The module-state check is a
    heuristic and says so.
  - Not done, by choice: full keyboard navigation of the performer
    picker; cutting the Organisation view into one renderer per tab (the
    next change to that view); call-time lookup of the Filters window's
    cached functions (plain imports stay the default).
  - **Before moving a script-body view**, the review's checklist: list
    the names the block assigns that are read later (also outside
    `app.py`: parity reads `_proj_doc`, `mined`, `_filtered_log_df`,
    `log_bytes`, `log_kind`, `csv_columns`, `filter_spec`, `file_hash`,
    `_ft`; the project tests read `_proj_doc`), return what the script
    must keep and bind it there under the same name, and make the
    harness clear what it read before each run so that a value from the
    run before cannot pass for this run's.
- **Tutorial** (#293, parts #294-#301; docs/tutorial.md): `ucm_app/tutorial.py`
  (pure: MISSIONS, CASE_FILES, checks, the learner's state and events, the
  progress file, summary, CSV, the journey and badge SVGs; since #308 it
  only gathers the names of `tutorial_catalogue`, `tutorial_facts`,
  `tutorial_engine`, `tutorial_progress` and `tutorial_present`, flat
  siblings so that every scan of `ucm_app/*.py` still sees them, and a
  mission's `why` and `tips` are in its own entry). Since #309 the
  functions named below as the app side are in `ucm_app/tutorial_ui.py`
  under the same `_tut_*` names; the script calls `_tutui.tick`,
  `.facts`, `.strip`, `.dialog`, `.button`, `.invitation`, `.start`,
  `.state` and hands over `_tut_host` (`tutorial_ui.Host`: open_sample,
  sample_label, guide_facts, picture, theme). That module looks the
  cached functions up on `logdata` / `mining` at each call, so a test can
  replace them, and calls them by their own names, so the cache audit
  still reads the calls. `curriculum/topics.toml` (#307, a pilot: one
  topic, hand-over) links missions and notebook exercises;
  `tools/curriculum.py --check` and tests/test_curriculum.py hold its
  references, docs/curriculum.md explains it. Since #310 every mission
  and exercise is in a topic, `curriculum/capabilities.toml` gives each
  capability a teaching disposition, and every `guide.RULES` id and
  `guide.VIEW_FEATURE_IDS` entry must be a source of one: a new card or
  feature line fails `tests/test_curriculum.py` until registered
  (`deferred` with a reason is fine). After any edit:
  `python tools/curriculum.py --docs` (the index is test-held).
  The case file `case_clock` (working time) was the trial of #305's first
  checkpoint: a mission is one entry in `tutorial_catalogue.py`, a new
  observation goes in `tutorial_facts.py` (and one argument in
  `tutorial_ui.facts`), a window a button opens must be in
  `guide.WINDOWS`, a question answers nothing on empty facts, and its
  journey goes in `ORDER`; `app.py` and the engine did not change.
  The tick runs before the view: a fact a view computes during its
  own run is not there for the strip above it in that run (the hand-over
  lists were not, and the case file was stuck on Skip); `_tut_lists`
  therefore mines the network itself when the view shown is
  Organisation. A journey that reaches a view through an earlier mission
  hides this: test a mission from a fresh page too.
  The window takes the host only (`dialog(host)`):
  facts are computed once a run, for the tick. A test can draw the window
  alone from a script with a host of lambdas (`WINDOW` in
  tests/test_v7_tutorial.py); in AppTest draw it on every run, since the
  run a click starts must draw the dialog again for its button to be
  handled. The bridge's stale-render mark is per tab (sessionStorage),
  the progress and the reset token per browser. App side:
  `tutorial_ui.facts` (= `_guide_facts` + cached `logdata._tutorial_log_facts`;
  since #306 it only gathers the inputs of the pure `tutorial.facts`,
  after `_tut_note_view` and `_tut_arm_dashboards` recorded what the
  run records: docs/tutorial.md, *The order of a run* and the table of
  session keys, to which every part of #305 adds its keys; since #317
  `_guide_facts(run)` and `tutorial_ui.facts(run)` take `guide.Run`, the record
  the script builds just before the view bar (`_run_here`, completed with
  the dashboards after it) and `guide.facts` is pure: a new fact that
  needs a script variable gets a field there, never `globals()`; the
  split advisor's verdict is kept with what it ran on, `(filter, log hash,
  columns)` (`guide.population`), and `_guide_facts_for` says what
  `_guide_facts_last` is about: session state that describes a log must
  say which log, filter and columns; a window drawn before the run's
  facts exist reads the facts of the run before),
  `tutorial_ui.tick` once per run just BEFORE the view bar (so the purple button
  counts a mission this run completed; the dashboards count is read from
  the session there, since the rail's gather comes later), `tutorial_ui.strip`
  under the view's title and at the top of the start page, `tutorial_ui.dialog`
  (opened from `_tut_requested`, after the Save and Next steps windows:
  one dialog at a time; `on_dismiss="rerun"`, and a load or a reset inside
  reruns the window only, `scope="fragment"`: an app rerun closes it),
  `tutorial_ui.invitation` on the start page. State = the plain dict `_tut` in
  the session, copied (as the text of a progress file) to the browser by
  `web/tutorial_bridge` (key `pm4py-ucm:tutorial:v1`; a fragment drawn at
  the END of `tutorial_ui.tick` so it stores what the run found; it answers once
  per page load and only when the browser holds unread progress, #282)
  and to the project as the top-level key `tutorial` (`ProjectDoc.extra`,
  not the config: the drift guards and the parity corpus are untouched),
  added by `_save_window` only when *Include my tutorial progress* is
  ticked (off by default: it names a learner; so Recent holds none
  either). The window draws its own bridge instance
  (`tutorial_bridge_window`): a load or reset inside is written at once.
  After the release review of 2026-12-12: a mission counts only on the
  sample itself (`_tut_sample_label` compares bytes, `_tut_wide_hash`
  for the converted wide sample; fact `sample`); `tutorial_ui.start` never
  replaces an open log (the strip warns and offers it); fit questions
  read the replay's `fit_total`/`fit_cases`, and the ranked lists leave
  out the dropped cases and are computed only while a mission with
  questions runs; `tutorial.solved` re-checks a kept answer against
  today's facts; events carry an `id`; a reset rotates the uploader's
  key (`_tut_upload_n`); `performers_hidden` for the privacy mission;
  `WHY` + `praise` + `retry` for the feedback (Daniel: no flat "No",
  congratulate, say why it matters); the complete-cases mission (moot on
  this log) became `variants`.
  A project's progress is adopted only by a session with none or by the
  same learner (`tutorial.adopt`). The launcher watches `tutorial_bridge`
  too. Tokens `--pm-tut-*` (purple, light and dark); keys start with
  `tut_` (`tut_main_*` filled, `tut_go_*` / `tut_small_*` outlined,
  `tut_ans_*` answers, `tut_m_<id>` the window's missions, `tut_count`).
  The window's tab labels are fixed: a label that changes is a new tab
  and the window jumps back to the first. The default notation is BPMN,
  so the notation mission asks for UCM. A question's options come from
  the same ranking as its right answer; a tie for the first place asks
  nothing. The hand-over questions read the Organisation view's network,
  only once that view was opened. `TIP_MISSIONS` links start-page tips to
  missions. The current view counts as seen in `tutorial_ui.facts`
  (the guide notes it after the tick). **Check again** in the strip
  (`_tut_check`) bumps `dash_bridge_nonce`: the dashboards bridge reads
  the browser only when its arguments change, and its fragment reruns the
  app once when the count differs from `_tut_recheck`. Journeys:
  `tests/browser/test_tutorial_missions_playwright.py` plays all 24 in one
  session (`ORDER`, held to the catalogue; `PM4PY_UCM_TUT_FROM` to start
  at one), plus five in `test_journeys_playwright.py`. CI installs the
  newest Streamlit allowed (1.68 in December 2026, 1.57 locally): find
  widgets by role and `.st-key-*`, never `data-baseweb`. Never click an
  answer while the app runs (after a filter it is mining): the click
  restarts the run and is lost.
- **Privacy** (#186): `pm4py_ucm.util.privacy` (public `pseudonymise`),
  spec key `pseudonymise` = sorted pairs (attributes, case_jitter, cases,
  resources, roles, seed, time_shift; seed kept only with case_jitter > 0,
  drawn by the app with `secrets` when first needed), ORDER 0 and applied BEFORE the rename; first tab.
  The committed spec is in PSEUDONYM space: switching the step restates the
  ƒ condition and time window (`filterwin.carry_filters`, app
  `_privacy_switch`). The variant cap's base drops the key (its base is
  applied to the already-pseudonymised log). Bundle with the step on =
  `sessions.privacy.pseudonymised_bundle` (CSV with std column names, spec
  minus the step). Leak test `tests/test_privacy_leaks.py` (uses the DOT
  source of the hand-over graph — rendering it with Graphviz on Windows
  took minutes). Docs: docs/privacy.md.
- **Repeated events** (#184): `pm4py_ucm.util.repeats` (`collapse_repeats`,
  `repeat_summary`, public), spec key `collapse_repeats = (activities |
  None, within_s | None, "first"|"last"|"merge", sum_columns)` — the cost
  columns in force when it was set are stored in the spec, so the export
  sums the same ones. Stage `filterwin.REPEATS_STAGE` = 1, right after the
  rename; drawn at the top of the Cleaning tab (whose stage is now 2:
  a tab's stage is that of its LAST filters). Trap: a widget seeded with
  `_fw_seed` in a run that does NOT draw it (here: the toggle was off)
  came back with no selection — seed in the run that draws it.
- **Opening in two steps**: a closed st.dialog stays on screen (greyed)
  until the NEXT run ends. `_close_open_window(name)` sets `_opening`; the
  next run holds `log_bytes` aside so the page draws as "no log" (the
  rail's widgets still render — a run that skips a widget makes Streamlit
  DROP its value: noise went to 0.0 and decomposition to "off" when that
  run stopped before the sidebar), shows "Opening…", and a
  `st.fragment(run_every=0.3)` reruns the app. Then `_read_new_log` shows a
  Reading status. Don't add an early st.stop() before the sidebar.
- **ƒ reference**: `formula.REFERENCE` rendered by `_fw_formula_reference`
  (Cases tab + Dashboards view); a test checks it, dash-engine.js and
  dash-ui.js name every FUNCTIONS entry.

- **View bar in green**: `views.CSS` restyles the active segment
  (`stBaseButton-segmented_controlActive`) from the `--pm-view-*` tokens in
  `_TOKENS_LIGHT/_DARK`. `views.py` is an imported module: a dev server
  must be restarted to pick up a change to it (app.py reruns).

**0.10.0a1** (2026-12-02): `next` carries version `0.10.0a1` — a GitHub
pre-release only, **not on PyPI** (the maintainer's choice: the Streamlit
app installs the checkout with `-e .`, so it needs no PyPI build). The
second Streamlit Cloud app follows `next` (main file
`web/streamlit_app_v7.py`; the maintainer creates and owns it). While the
version is a pre-release (`constants._prerelease_kind`) the app says so:
"(pre-release)" in the tab title, an amber rail badge, and a strip above
the view bar linking to the stable app. Bump to `0.10.0a2` / `b1` / `rc1`
in the same three places (pyproject, `__version__`,
`codegen.GENERATOR_VERSION`); the label disappears at `0.10.0`.

**0.10.0a2** (2026-12-03): the second GitHub pre-release on `next`, again
**not on PyPI**: Privacy (#186), 🧭 Next steps with the start page and
the per-view/per-window panels (#194, PRs #223–#225). Trap seen while
cutting it: PRs that branch before a pre-release and merge after it add
their CHANGELOG lines under the *dated* pre-release section (their anchor
lines moved there); before cutting, check `[Unreleased]` is not empty and
move what merged after the last tag into the new section. Creating the
GitHub release can start `publish.yml`, whose upload waits at the `pypi`
gate: for these pre-releases, do not approve it (cancel the run).

**V7 launcher and concurrent sessions** (after 0.10.0a2): every browser
session runs `web/streamlit_app_v7.py` in its own thread over one
`sys.modules`. The #222 refresh dropped the `ucm_app` modules whenever one
was unstamped — i.e. while another session was still importing them —
giving `KeyError: 'ucm_app'` when two sessions started together. Now: only
a *stamped* module can be stale, a purge waits (20 s at most) until no
other run is active, and the shared state is a module in `sys.modules`
(`_ucm_launcher_state`), since the launcher's globals are rebuilt on every
run. `tests/test_v7_launcher.py` drives it with a fake package.

**0.10.0a3** (2026-12-04): the third GitHub pre-release on `next`, again
**not on PyPI**: the launcher fix (#227), the fixes from the V6→V7 parity
audit (#228), the registry-driven Python export (#204, PR #229), wide logs
converted on open with a saved layout (#183, PR #230) and the start page's
"Did you know?" tips, read from the guide's catalogue (`web/ucm_app/tips.py`,
PR #231).

**0.10.0a4** (2026-12-04): the fourth GitHub pre-release on `next`, again
**not on PyPI**, fixes only: the QA pass (#233: audit, mutation testing,
a black-box review), six input-boundary bugs from an external review of
0.10.0a3 (#234: CSV case ids read as text, wide-table name clashes, mixed
time zones and sub-second stamps, repeated index labels in performer
statistics, a fact table with a missing case id), and the launcher. The
second deployment had shown "Running pm4py-ucm 0.10.0a2" under the a3
app: `web/streamlit_app_v7.py` refreshed only `ucm_app` after a pull, so
the server kept the library it had first imported. It now watches
`ucm_app`, `pm4py_ucm` and `sessions` (`_PKGS`) and drops them together;
a state left by a launcher with other roots (`state.roots`) is purged
once, so no reboot is needed for the change itself. Left open from that
review: the V6-project refusal in `web/sessions/schema.py` names the main
hosted URL (wrong once that URL serves V7), `publish.yml` has no test
gate, and CI never starts V7.

**0.10.0rc1** (2026-12-05): the release candidate, a GitHub pre-release on
`next`, again **not on PyPI**. Since a4: the three items left open above
are closed (PR #236: the refusal names no hosted address, `publish.yml`
has a `test` job the upload waits for, and the `v7-app` CI job installs
`web/requirements.txt` and runs `tests/test_v7_smoke.py` through
Streamlit's test harness); the view bar is green again on Streamlit 1.68,
whose segmented control is a different element from 1.57's (`views.CSS`
styles both; not checked in a browser when merged); `--check-targets` in
the exported script and `check_targets` in the dashboards package (#165,
PR #237); `complexity.screen_split` / `estimate_replay_split` and the V7
gate and replay prompt per value under a split (#167, PR #238). Issues
closed on `next` are closed by hand: `Closes #n` only fires on `main`.
To test on the second deployment before the cut-over: upload and column
mapping, a wide table through to the model, scenario simulation,
dashboards, project save and reopen, model download, a split model, and
a browser session left open across an update. Still as they were: CSV
case ids `NA` / `null` are read as missing (pandas' list is per file),
and the V6 app is not maintained. Next: the 0.10.0 cut-over (merge `next`
into `main`, point the main app at V7, update both READMEs, deprecate
V6, release on PyPI; closes #195).

**0.10.0rc2** (2026-12-06): the second release candidate, a GitHub
pre-release on `next`, again **not on PyPI**. **The cut-over waits until
after 2026-12-13**: 0.9.7 and the main app stay live and unchanged while
the ICPM demo paper is under review, and more 0.10 features may land on
`next` before it. Since rc1:

- **Privacy** (PR #240): every `st.cache_data` of the V7 app shares one
  expiry, `_CACHE_TTL` from `web/ucm_app/hosting.py` (2 h on Streamlit
  Community Cloud, none locally, `PM4PY_UCM_CACHE_TTL_MINUTES` on any
  deployment), and each log uploader says where the log goes. A test that
  executes a slice of the app's source must put `_CACHE_TTL` in its
  namespace; a new cache without `ttl=_CACHE_TTL` fails
  `tests/test_hosted_privacy.py`.
- **Accessibility** (PR #241): `docs/accessibility.md` holds the audit
  (axe-core and a keyboard pass), a comparison with commercial tools, what
  is left and the statement, which is to be revised whenever a fix lands.
  Dashboards have palettes (`data-palette`, `heat(u, dark, palette)`,
  saved as the registry's `palette`); the model's heat-map has palettes
  (`classic.HEAT_PALETTES`, carried as `"kind@palette"` in the heat
  tuple's flag, app key `cfg_heat_palette`, registry parameter
  `overlay_heat_palette`). The term is "colour-deficiency safe". Light
  theme `primaryColor` is the garnet (`.streamlit/config.toml`,
  `[theme.light]`); the app must be started from the repository root for
  it to apply. The rail ends with the as-is line and links to the privacy
  and accessibility pages.

Left open by choice: activities and edges that explain themselves from
the keyboard. Decided against (2026-12-10, #268): the model as a table. Not
tested: a screen reader, the dark theme, Streamlit 1.68, a project saved
with a palette and reopened in a browser. The BPMN file, the hand-over
network and the session report keep the standard colours. To look at on
the second deployment: the garnet buttons, the upload notice, the palette
selects (dashboard header; *Performance overlay…*), and the foot of the
rail.

**0.10.0rc3** (2026-12-07): the third release candidate, a GitHub
pre-release on `next`, **not on PyPI**. It completes **cost analysis**
(issue #175, closed): the cost model (PR #244), the business calendar and
the working clock (#245), the dashboards on it (#246), calendars per role
and resource (#247), and what branches and scenarios cost (#248). And the
**notebooks** (PR #249):

- `demo/costs_tutorial.ipynb` is new; every public function of
  `pm4py_ucm` is shown in some notebook except the three `view_*`
  (desktop viewer), and all six notebooks were re-run on this version.
- `tests/test_notebook_coverage.py` guards it: a public name no notebook's
  code shows fails CI unless excused (the excuse list may only shrink), as
  does a notebook missing from the READMEs, committed without outputs, or
  carrying a local path in an output.
- `tools/run_notebooks.py` executes them against the checkout (this
  checkout first on the import path, outputs written back and scrubbed;
  `--check`, `--scrub-only`). The release skill runs it before every
  release and pre-release. The guard catches a missing *name*, not a
  missing *feature*: read the changelog against the notebooks too.
- Trap met while writing notebooks from shell heredocs: a `"\n"` inside
  generated cell source became a real newline twice. Build cells in a
  `.py` file (Write tool) or with `chr(92)`.

`tools/release_check.py` now sorts pre-release tags properly (`a` < `b`
< `rc` < the release); it used to call `v0.10.0a4` the latest tag.

**0.10.0rc4** (2026-12-08): the fourth release candidate, a GitHub
pre-release on `next`, **not on PyPI**. Fixes and browser tests only, from
four rounds of external review (Codex) after rc3: PRs #251, #252, #253,
#255, and the browser journeys (#254). The reports and the reviewers'
hand-offs are untracked in the main checkout's `qa-reports/`. What changed
for a user is at the top of the changelog section. Things to know:

- **Opening a project resets what it does not set** (`restore_bound` and
  `_apply_project_config`): a setting absent or null in the file goes back
  to its default. `tests/test_v7_projects.py` (Streamlit's AppTest, run in
  the `v7-app` CI job) opens projects in a row in the real app and reads
  what Save would write; a guard there lists every value the Save gather
  reads straight from session state and checks the restore seeds it.
- **Each open action gets its own `project_loaded_id`**, the input of the
  dashboards' restore token; V7 never set it before, and two projects on
  one log shared a token (the second one's dashboards were never written).
- **Table logs**: `_format_keeping_ids` (nested inside
  `tables._format_csv_df`, because tests rebuild the loader from slices
  cut between `def` names) hands the identifier columns to pm4py as
  categories so `001` / `2026` are not parsed as dates; the case column is
  re-read with `keep_default_na=False` (pandas 3.1 applies NA tokens
  before converters); activity, role and resource are read as text; the
  mapped source columns of case, activity and timestamp are dropped. The
  exported reader mirrors all of it.
- **Privacy**: identify identifiers by the mapping, never by equal values
  (round 3's equality rule leaked numeric ids and broke drop/keep; round 4
  removed it). A date-shifted bundle with a cost model ships its prices
  (`CostModel.priced_in_log`) and needs `original_log=`; the calendar's
  holidays move with the whole-log shift (`translate_calendar`), per-case
  jitter makes working time a close approximation (the Privacy tab says
  so).
- **Working clock**: elapsed seconds across DST, counted from a fixed
  anchor (`_DST_ANCHOR`), fractions of a second kept.
- **Simulator**: dynamic stubs run every plug-in whose precondition holds
  and rejoin on the exits taken (`_Join`); jUCMNav 10.0.8 runs only the
  first, and is to follow (JUCMNAV/jUCMNavPlus#32). The headless jUCMNav
  run is in `jUCMNav2026/jUCMNavPlus` (`mvn -B -o verify -pl
  seg.jUCMNav,seg.jUCMNav.tests -Dtest=X -DfailIfNoTests=false`).
- **Browser journeys** (`tests/browser`, docs/browser_testing.md): job
  `browsers` (Chromium in new headless mode, Firefox, WebKit) on every PR;
  `safari.yml` runs the real Safari on a macOS runner (by hand, on a PR
  labelled `safari`, on a published release). Safari's driver cannot
  upload through a file input (the request leaves the file out: 400
  "Expected 1 file, but got 0"), so the test drops the file from the page.
  The maintainer has no Mac or iOS device: CI is the only Safari.
- `tests/conftest.py`: in CI, a test skipped for want of node fails.
- Traps met: `pyflakes` is the linter installed here (flake8 and ruff are
  not, and a `flake8 && ...` guard skipped the check silently); patch
  scripts with backslashes must be written with the Write tool, not shell
  heredocs; every `st.cache_data` needs `ttl=_CACHE_TTL`; the generated
  script's helpers are a non-raw string (escape `\\x1f`).

**State after rc4** (2026-12-08): `next` is at 0.10.0rc4 with no open
pull request; `main` is at 0.9.7 and untouched since its release. PyPI
has 0.9.7; every 0.10 tag is a GitHub pre-release whose publish run was
cancelled. The non-functional items of the last assessment (security
reporting route, accessibility of the narrow screen and of diagrams,
tutorials, benchmarks, small-cohort policy, parity corpus) are for a
separate session (the reviewer's `issues.csv`, 26 candidates). Open
issues as after rc3. Next: the cut-over after 2026-12-13 (merge `next`
into `main`, point the main app at V7, update both READMEs, deprecate V6,
release 0.10.0 on PyPI). Nothing is to be merged into `main`, published
to PyPI or pointed at V7 before that date.

**State after rc7** (2026-12-13): `next` is at 0.10.0rc7, a GitHub
pre-release; `main` is at 0.9.7 and untouched; PyPI has 0.9.7. rc7 is rc6
plus #292 (the launcher refreshes the bridges after an update) and #303,
the **in-app tutorial** (#293; its section is further up). #303 went
through three review rounds by Codex on 2026-12-12, all answered in the
changelog; the maintainer's intention is that the tutorial is **not for
marking**, and review points that assume grading are declined
(docs/tutorial.md says so). The same PR made the Organisation and
Scenarios tables sort times and costs as numbers (they were text: a
number shown in a table stays a number, formatted with a Styler), and
changed the Next steps card *Look at the cases that do not fit* (below
95 % of fitting cases, opens the Model view; `guide.FIT_TARGET`, shared
with the tutorial). Traps learned: a bridge drawn directly in a dialog
hides the whole dialog (the CSS hides the block around a bridge frame:
wrap it in `st.container()`); a keyed widget in a dialog keeps its value
after the dialog closes while it draws clear when reopened (give each
opening its own key, `_save_open_n`); two instances of one bridge, or
two tabs, can write stale state back (renders are ordered per session,
and a reset is shared by the tabs through `sessionStorage`); never run
the suites while editing files (27 false failures). Not checked: the
tutorial's browser storage on the hosted deployment, and the balloons
timing (changed by reasoning). Next: the cut-over, due after 2026-12-13.

**State after rc6** (2026-12-10): `next` is at 0.10.0rc6, a GitHub
pre-release; `main` is at 0.9.7 and untouched; PyPI has 0.9.7. rc6 is rc5
plus five pull requests: #285 (three fixes to the export check, from a
review of rc5), #286 (#268 decided against, in `docs/accessibility.md`),
#288 (both overviews refreshed), #289 (**#282 fixed**, below) and #290
(the Overviews links of the README go through a previewer until the
cut-over: put them back then, see the note further down). No issue of the
non-functional assessment is open. Next: the cut-over after 2026-12-13.

**#282, a click lost just after a page appears** (fixed in #289). The
browser sent the click and, in the same instant, a whole-app rerun request
from one of the two invisible bridges reporting its value (recent projects
after the start page shows, dashboards after a model shows). Streamlit's
`runner.fastReruns` (default on; `AppSession.request_rerun`) stops the
runner that holds the click, before its callback, and starts a new one
from the second request only. Found with a probe on CI WebKit: 60 fresh
sessions, one click each, every websocket frame decoded with
`streamlit.proto` (9 stuck before, 0 after). What holds now, and must keep
holding: a bridge with nothing to report sends nothing (`have`), both
bridges are fragments, the recent fragment asks for the whole app when it
finds `_opening` set, and the dashboards snapshot is this log's or nothing
(`_dash_snapshot_fh`). Traps: fragments alone were not enough (Streamlit's
page merges a click and a fragment's answer made in the same tick into one
fragment-scoped request); a fragment adds an empty layout block that must
be hidden with the frame; **any component that sets its value on its own,
on mount or on a timer, can cost a click**. Left open: a browser that
already holds recent projects or dashboards still gets one answer after
the page shows, and a click on a button other than a log opener in that
same tick can still be lost. The journeys keep their retries. The real
Safari did not run on #289 (no macOS runner was assigned, twice; the
maintainer suspects the macOS budget is spent): if the Safari job of a
release is cancelled with no step run, that is why.

**State after rc5** (2026-12-10): `next` is at 0.10.0rc5, a GitHub
pre-release; `main` is at 0.9.7 and untouched; PyPI has 0.9.7. rc5 is
rc4 plus twelve pull requests (#272–#283): the non-functional assessment
of rc3 (issues #259–#271), the review of the result at 65b4089 (below),
and what they turned up. **#268**, the model as a table, was closed as
not planned on 2026-12-10 (the reasoning is in `docs/accessibility.md`
§5: do not reopen it as "the one accessibility gap left" without new
arguments). Open then: **#282** (a WebKit session that ignores clicks on
the start page), fixed in rc6, above.
First runs to check after this release: `constraints.yml` (the asset on
the release) and the Safari journeys with the retry added in #274 and
#281. Both overviews in `docs/` were refreshed for rc5 on 2026-12-10 (the
architecture page shows `parity.yml`, `constraints.yml`, the benchmark and
the export check; the goal model drops the papers and presentations,
uses the four jUCMNav contribution labels, is laid out wider, and its
graphs are interactive; every box of the architecture diagrams links to
its source). Next:
the cut-over after 2026-12-13, as stated for rc4; nothing is to be merged
into `main`, published to PyPI or pointed at V7 before that date.
**At the cut-over**, put the two Overviews links of `README.md` back to
`https://processmining-uottawa.github.io/pm4py-ucm/architecture/` and
`.../goals/` and drop the previewer sentence there and in
`docs/README.md`: since 2026-12-10 they point at htmlpreview.github.io, which
shows the pages of `next`, because the docs workflow publishes from
`main` only.

**Review of 0.10.0rc5** (2026-12-10, three probes, all valid; the file
is in `qa-reports/2026-12-10-rc5-followup/`). Two were side effects of the
round before, worth remembering as a pair: making a single value "a group,
not free text" silenced a lone sentence at k = 1 (now `_reads_like_prose`),
and dropping rows without a case id from group support also dropped
their values from the inventory (now `reindex(shipped, fill_value=0)`).
**A fix to one rule of `export_check` needs the other rules' tests run on
the same tiny inputs.** The third: `_bundle_check_memo` is keyed by the
bundle's hash, the threshold, the cost columns AND the privacy settings.

**Review of `next` at 65b4089** (2026-12-10; the reviewer's files are in
`qa-reports/`, untracked). Thirteen of fourteen findings fixed, see the
changelog. What to carry forward:
- **A source column keeps its name only if the mapping writes it**
  (`written` in `tables._format_csv_df`, mirrored in the exported
  reader): "canonical name" alone is not a reason to keep a mapped
  source column. The parity fixture `case_id_under_another_columns_name`
  holds app, bundle and script to it.
- **Describe a file from the frame it is written from.** The bundle's
  check read the privacy step's output, not the bundle's log
  (`sessions.privacy.bundle_log` is that frame now; the Save window keeps
  the report for the bundle at hand in `_bundle_check_memo`, keyed by the
  bundle's hash).
- **A kept-open Save… must give way to any window opened later in the
  run**: today that is only the guide (`_guide_requested`, checked just
  before the Save draw site). A new window drawn after that site needs
  the same line.
- `export_check`: settings that omit a flag take `pseudonymise`'s
  defaults; rows without a case id support no group; `n_cases` counts
  cases.
- **Declined:** branch-relative notebook links in the README (PyPI
  renders it).
- **Open, cause unknown:** the WebKit session that ignores clicks on the
  start page (#282). The journeys' reload after three lost clicks
  is a workaround, not a fix; the reviewer asks that a fix be verified
  without it.
- The reviewer's tests read files with the platform's default encoding
  and one reads `proto.title` of a dialog: on Windows / Streamlit 1.57
  three of them fail for those reasons, not for the code (`PYTHONUTF8=1`
  clears two).

**The diagram in the first screen** (2026-12-09, #269). The Model
view's paragraph lives in `_VIEW_ABOUT["Model"]`, shown as the help of the
counts line (`st.markdown(html, help=…)` after a raw HTML block prints a
literal `:help[]`, so the heading itself cannot carry it). The mining
status is drawn in `_mine_status_slot` (an `st.empty()`) and cleared on
success. `_fit_note` has a one-line form for the usual case. The phone
rule for the toolbar sits BEFORE the `@container (max-width: 760px)`
block: `tests/test_accessibility.py` slices from that block and refuses a
`display: none` in it. `test_the_diagram_starts_in_the_first_screen`
(browser journeys) measures the diagram frame's top at three sizes; to
measure by hand, the same lines in a temporary test print the numbers.

**Notes beside a comparison** (2026-12-09, #263).
`ucm_app/compare.py` (`comparison_notes`, pure): the Compare tab shows
its lines under the cards, a side with fewer cases than `_min_group()`
(the project's *Smallest group*, shared with the export check) and the
working clock. Said only when it applies: the maintainer declined a
standing disclaimer in the footer earlier. The inventory found case
counts already shown everywhere else; a segmented dashboard widget shows
them in its tooltips only. To exercise the Compare tab in AppTest: a
project with `family_attrs` and `active_view` "Family" auto-mines the
family on the second run, then set `family_tab` to the Compare label
(`tests/test_v7_projects.py`).

**Pinned actions and a constraints file** (2026-12-09, #270). Workflow
actions are pinned by commit with the tag in a comment; to update one,
resolve the new tag (`gh api repos/<owner>/<repo>/commits/<tag> -q .sha`)
and change both. `constraints.yml` runs on a published release (attaches
`constraints-<version>.txt`) and by hand (artifact only). It could not be
run before its first release: check the asset on the release after it is
published, and read the run if it is missing.

**Exercises in the notebooks** (2026-12-09, #267). Seventeen, as cells
whose ids start with `ex-<notebook>-<n>`: `-q` (markdown, the answer in a
`<details>` block), `-setup` (the tiny log, visible), `-answer` (code,
`jupyter.source_hidden` and the tag `answer`: it asserts the answer, so
`tools/run_notebooks.py` fails when a change alters one). Their variables
are prefixed (`ex1`, `ex_two`, …) so that they shadow nothing the
notebook uses. The maintainer asked for: more in the main tutorial, on
decomposition, performers, hand-over, filtering and pruning; answers in a
collapsed cell; no open questions. Facts the exercises rest on, checked
against the code: a duration target is in days; hand-overs are counted
along the model, not along each case's order; `min_support` leaves an
activity unbound rather than giving it to the nearest performer.
`tests/test_notebook_coverage.py` holds the cells' structure.

**The benchmark** (2026-12-09, #266). `tools/benchmark.py`: synthetic
logs by shape (`SHAPES`), each run in a fresh process (`--worker`), the
stages being the generated pipeline's own functions plus
`export_check` and `pseudonymised_bundle`; rows to a CSV, `--baseline`
for ratios. Reference: `docs/benchmark-reference.csv`, described in
`docs/miner_performance.md` §7. Run-to-run noise on the maintainer's
machine: up to 30 % on a stage, so do not read small ratios.
`tests/test_benchmark_tool.py` holds the tool (one 30-case run), not the
figures. It measures no concurrency, no Streamlit overhead and no energy.

**The parity corpus** (2026-12-09, #265). `tests/test_parity.py` +
`tests/parity/` (`corpus.py` the fixtures, `run.py` the three runners):
each fixture through the app (AppTest running `app.py` with `runpy`, its
globals read for the filtered log, `mined["jucm"]` and `_ft`), through the
bundle the app's Save window offers (captured by patching
`download_button`, both the `DeltaGenerator` method and `st.`'s own bound
copy), and through the generated script (its own `read_log`,
`apply_log_filters`, `run_model`, `run_dashboards`, in a subprocess with
`PYTHONPATH` on the checkout). When a boundary bug is fixed, add its
fixture there. Three mutations were tried and caught (script seed,
script day-first, prices not frozen in a bundle). Found by it and left
as written-down differences (`corpus.KNOWN`): the
behavioural-variant attribute (always in the app, on demand in the
script), and representation only (timestamp resolution per reader,
string dtype, case order of a bundle's log). It also found the
dashboard page's log name differing (file name in the app, stem in the
script): the maintainer chose the stem, and `_fact_table` now passes it.
The corpus is **off by default** (`PM4PY_UCM_PARITY_TESTS=1`, about three
minutes) and runs in `parity.yml` before a release (by hand, label
`parity`, on a published release), by the maintainer's decision. Not covered: family models
and scenario synthesis (computed on a click in their views).

**The Save… window stays open** (2026-12-09, PR #274). `_SAVE_OPEN`
(`_save_open`) is set by `_save_dialog` and cleared by Close, by
`_save_dismissed` (the dialog's `on_dismiss`) and by a guide button that
leaves the window (`guide_ui.inline`); the draw site reopens the window
while it is set. If another window was already opened in that run,
Streamlit raises on the second one: `_save_dialog(requested=False)` drops
the flag and swallows that one error. The other windows are still drawn
only in the run that asks for them. Trap: after a button whose handler
calls `st.rerun()` inside a dialog, AppTest keeps a stale copy of the
dialog and the next `run()` raises on its widgets: check session state
and end the test there.

**Non-functional assessment, triaged** (2026-12-09). The 27 candidates
became issues #259–#271; the institutional ones (deployment profile,
retention rehearsal, concurrency, governance) and the studies with people
were left out by decision. Done: #259–#262 (PR #272: SECURITY.md and
private vulnerability reporting, the narrow toolbar's names, picture
alternatives, README route, sample questions) and **#264, the export
check** (`pm4py_ucm.util.privacy.export_check`, cached as
`logdata._export_check`, shown by `_export_check_line` /
`_export_check_details` in `_save_window`). The maintainer's scope for
privacy: exporting a log after pseudonymising and filtering it, not
end-to-end handling of a raw log. His decisions on the check: it is opt-in
(the Save window's toggle, session key `_export_check_on`, off by default,
nothing computed until then; the exported script runs it only behind the
privacy step); it only informs (no gate on a download); k is the project setting
`privacy_min_group` (`cfg_privacy_min_group`, edited in the Privacy tab
through the filter window's draft, `_FW_MIN_GROUP`; not in the filter spec,
so changing it re-mines nothing); the bundle keeps the whole log behind the
privacy step and its check says so; combinations of attributes are not
checked in this version. Treatments are read from the settings, never from
values (the lesson of #255). Open: #263 (a caveat for small groups in the
app), #265 parity corpus, #266 benchmark, #267 tutorials, #268 model as a
table, #269, #270, #271. Trap: two golden tests ran the generated script
against whichever `pm4py_ucm` was installed; they now set `PYTHONPATH` to
the checkout (`_THIS_CHECKOUT`).

**Two overviews in `docs/`, and two guards** (2026-12-09, PR #257, merged
into `next` as f09e952; the maintainer asked for HTML pages, not Markdown,
and kept the GRL figures drawn by the generator rather than jUCMNav's
image export, whose layout he finds worse):

- `docs/architecture/index.html` is a dated overview of the whole system in
  six diagrams (context, the library's five layers, the flow of a log
  through them, the V7 app, the dashboards' two engines, delivery) plus a
  status table that compares the code with the recorded intent.
  `tools/architecture_page.py` generates it from a diagram specification
  (boxes, groups and labelled edges on a grid, in the script itself) and
  writes each figure as a standalone SVG under `figures/`. A refactoring is
  reflected by editing the specification and re-running; `--check` says
  whether a regeneration is needed. The page names the commits it
  describes in `STATE` at the top of the script: update them, and the
  status table, when the picture changes, in particular at the cut-over.
- `docs/goals/PM4Py-UCM-goals.jucm` is a GRL model of the project's goals:
  five actors (maintainer and researcher, process analyst, developer and
  modeller, development team, the system), 104 intentional elements
  decomposed AND/OR, 193 links, six GRL graphs, one evaluation strategy
  for the status at 0.10.0rc4 (built 100, partial 50, planned 0, tabled
  -25). **The `.jucm` is the source of truth**: edit it in jUCMNav (it
  loads in jUCMNav 10; checked headless), then run `tools/goals_page.py`,
  which renders `docs/goals/index.html` and the figures from the
  coordinates stored in the file, so moving nodes in jUCMNav moves them on
  the page. The generator relies on two conventions inside the file: an
  element's `description` ends with `(Explicit goal.)` or `(Implicit
  goal.)`, preceded by `Source: ...` and, for a task, `Status: built |
  partial | planned | tabled.`; and the first strategy is the status
  strategy. Keep them when adding an element. The pm4py-ucm importer does
  not read the GRL part; the script parses the XML itself.
- `tests/test_architecture_layers.py` computes the package's import graph
  with `ast` and freezes the **ten imports that run against the layer
  order** facade > algo > visualization > objects > util, in three groups:
  layout and the BPMN exporter borrowing from rendering (by design),
  rendering reading analysis results (`svg` and `handover` import
  `algo.performance`, `algo.cost`, `algo.handover`), and three modules
  importing the facade from below (`families.report`, the BPMN exporter,
  `complexity`). A new upward import fails the suite until it is removed
  or added to the list and explained on the architecture page.
- `tests/test_docs_pages.py` checks the goal model the way jUCMNav reads it
  (unique ids, `nextGlobalID` = max + 1, every `//@...` reference
  resolving, each link listed on both of its elements) and runs both
  generators with `--check`, so a stale page fails CI. Trap met on the way:
  an escaped quote inside an f-string expression is a syntax error on
  Python 3.10 and 3.11 and only fails in those CI jobs.
- `docs.yml` copies both folders into the Pages artifact beside the pdoc
  output, so they are served at `/architecture/` and `/goals/` under the
  documentation site; GitHub shows HTML files as source in a tree view,
  which is why the READMEs link to the Pages addresses. Those addresses
  resolve only once this reaches `main`, since `docs.yml` builds from
  `main`. `docs/README.md` gained the "Overview" kind and an Overviews
  section; `CONTRIBUTING.md` has the two new rules.
- `tests/gen_readme.py` now handles tests in subfolders (`tests/browser`
  had broken it, so `tests/README.md` had not been regenerated since PR
  #254); run it after adding a test, as before.
- **Revision of 2026-12-10** (the maintainer's review of the first
  version): the goal model describes the tool only, papers and
  presentations are out of its scope; contributions use the four jUCMNav
  labels (Make ++, Help +, Hurt -, Break --), never SomePositive or
  SomeNegative; the drawing follows jUCMNav's notation (cloud, rounded
  rectangle, hexagon; a bar at the child end of a decomposition and the
  AND / OR word once per parent; the contribution label at the
  arrowhead); the graphs were widened (205 px columns, 170 px rows, the
  rows ordered by a barycentre pass) and every element sits inside its
  own actor's boundary; the figures are interactive (click an element to
  see what it is directly linked to, hover for its description; the same
  script is embedded in the standalone SVGs). In the architecture
  diagrams every box is a link that opens the module, document, workflow
  or site it stands for in a new tab. The maintainer prefers the
  generator's GRL figures to jUCMNav's image export (worse layout), and
  HTML pages to Markdown for these overviews.
---

**0.9.7 is released.** Two features and one sidebar change: the
**split advisor** (issue #167; PR #181 — `suggest_splits` /
`suggest_split`, verdicts *split* / *split or family* / *weak* with a
rationale and a *similar to* mark on near-duplicate attributes), offered
in the app behind a **Split by attribute…** button that opens a modal
window — the first sidebar section moved to a window, at the
maintainer's request to relieve the rail — with the choice opening on
the top candidate (the Family view's First attribute likewise defaults
to the partition advisor's top suggestion); the model's **hover text**
(PR #180 — every annotated element explains itself: counts, time, cost
with the currency, performers; components, forks and stubs too; the
app's viewer draws the box styled); a new bundled log,
**CitizenJourneys** (one case per service instance across 55 Greek
services, the split's reference); left-aligned sidebar buttons; and a
fix to the partition advisor, which failed on pandas 2.3 on any real
log. It ships at patch level at the maintainer's request; the changelog
section opens with the one visible change (the split control).

Before it, 0.9.6 added stage 0 of **cost analysis** (issue #175; PRs
#176, #177, #178): the costs a log already carries, read from its own
columns and aggregated everywhere the package aggregates time — the
overlay's eight `cost_*` metrics with a brown heat-map ramp, the
dashboards' `caseCost` / `actCost` and a proposed *Costs* dashboard, cost
per case per cell and per execution per activity in the family statistics
(the Compare view and the HTML report), the cost of the work received in
the hand-over network (table, hover text, and a three-way edge colouring
by count / delay / cost per hand-off that replaces the heat-map switch),
*Costs by performer* in the Model view, and a *Costs* sidebar section
whose two registry parameters ride projects and the export. The same
release carries the **SVG viewer's wheel fix for desktop Chrome** (PR
#176), the **two drift guards** for project settings (PR #173) and the
**hand-over section in projects and exports** (PR #172). It ships at
patch level at the maintainer's request; the changelog section opens with
the two things that change for an existing user (default edge colour,
`handover_colour` replacing `handover_heatmap`).

Before it, 0.9.5 added two features from the November 2026 tool
comparison, both in the library and the web app: **event logs as Excel
workbooks and Parquet files** (issue #162, PR #168) and the **hand-over
of work between performers** (issue #161, PR #169: the network, counted
along the replayed model with self-loops folded; its section in the Model
view, mined on request and pinnable; six per-case `handover*` dashboard
metrics, the `slowest hand-over` case axis and a proposed *Hand-over of
work* dashboard; a pin that names its dashboard). PR #170 added the
screenshot and the tutorial sections.

Before it, 0.9.4 added the **removal of infrequent paths**
(`prune_infrequent_paths`, and the web app's *Infrequent paths* section:
PR #156), in one model, a split model and a family, with the choice of
keeping or dropping the cases concerned. It also changes how non-fitting
cases are aligned (on the process tree, with PM4Py's tree aligner) and
scales the alignment budget of split and family models to their size. It
ships at patch level at the maintainer's request although it adds a
public function and changes traversal numbers on poorly fitting models;
the changelog section opens with the upgrade notes.

Before it, 0.9.3 added the **split model** (one model per value of
a case attribute, under a root map with one stub per value, issue #152),
the **CSV start timestamp** (a CSV can be an interval log, #153), a
**Graphviz fallback** for maps `dot` cannot lay out, *Add all* in the
suggestion gallery (PR #151) and the SVG viewer's scroll/zoom change
(PR #150). It ships at patch level at the maintainer's request although it
adds a public function and changes two behaviours; the changelog section
opens with the upgrade notes.

Before it, 0.9.2 was a samples release (PR #148): the bundled
`devlog` sample now covers **two development periods** (410 cases, with a
`case:period` attribute), and two CSV samples are added, **Procure-to-Pay**
and **RefundProcess**. No library or app behaviour changes.

Before it, 0.9.1 was a correction release: a **documentation
audit** of every prose file against the code (PR #145), and the **fixes
for the code defects that audit found** (PR #146). The one with reach is
that **case duration now has a single definition**, earliest start to
latest completion, in the dashboards, the partition advisor, the family
statistics and the app's cycle-time filter. It ships at patch level at the
maintainer's request although it changes numbers users see; the changelog
section opens with the upgrade notes.

Before it, 0.9.0 made the Dashboards view start itself: **dashboards
suggested from the log**, an **Activity axis**, a per-activity **rework
rate**, the concurrency-aware **behavioural variants** as a segment axis,
and **value axes** on the charts (PRs #139–#141). It was a minor release
because it **dropped Python 3.9** and claimed 3.13 and 3.14. Design and
rules in [`docs/dashboard_suggestions.md`](docs/dashboard_suggestions.md).

Before it, 0.8.5 added the standard **BPMN 2.0 export**: design in
[`docs/bpmn_export.md`](docs/bpmn_export.md) (PR #133), all five stages of
its plan in one PR (#134), shipped at patch level at the maintainer's
request because nothing that existed changes behaviour. Before it, 0.8.4 was
a file-loading hardening patch (PRs #127, #130, #131: two upload crashes from
the deployed app, five more from auditing the loaders, and a guarded first
parse), and 0.8.0–0.8.3 delivered scenario simulation, coverage and A/B comparison
(stages 1–5 of [`docs/scenario_simulation.md`](docs/scenario_simulation.md)),
the validation gates, the variant-filtered log export, and the release
tooling described below.

## What 0.9.7 did: the split advisor and the Split-by-attribute window (issue #167; PR #181)

The maintainer wanted #167's suggestion **user-triggered**, not shown on
upload, and took it as the first step of moving sidebar sections into
modal windows (the rail is crowded). `families/split_advisor.py`:
`suggest_splits` (per categorical case attribute: exclusive-activity
share, vocabulary per value, the advisor's divergence; verdict split /
family / weak with thresholds `SPLIT_EXCLUSIVE_SHARE` 0.5,
`FAMILY_EXCLUSIVE_SHARE` 0.25, `FAMILY_DIVERGENCE` 0.15) and
`suggest_split` (first non-weak verdict or None); exported through the
API. The verdicts were reworked at the maintainer's request after a
first cut set the bar too high: *split* (separate vocabularies),
*split or family* (shared vocabulary routed differently — devlog's
`primary_intent`, Sepsis' `SIRSCriteria2OrMore`, the cancer log's
`Source`; both a split and a family make sense), *weak*. A second
round added **redundancy**: the Sepsis log's diagnostic flags all got
the same verdict, so a non-weak candidate whose partition a
better-ranked one determines (`_determined_by` = I(c;d)/H(c) ≥
`REDUNDANCY` 0.6 — asymmetric on purpose: the advisor's min-entropy
coefficient had marked the cancer log's 20-valued Cancer Diagnosis as a
duplicate of a boolean it determines) is marked `similar_to`, demoted,
and kept out of the window's suggestion box; the table shows the score
so candidates sharing a verdict still read as a gradient (the cancer log
has 18 distinct non-weak attributes: its ten activities encode the
outcomes those booleans record, so they all route behaviour — genuine,
not an artefact). The bundled-log list puts ClaimsPaymentLog first. **Found by CI's
Python 3.10 job (pandas 2.3)**: the partition advisor's `_variant_codes`
mapped tuples through a dict, which pandas 2.3 turns into a MultiIndex
and fails on traces of different lengths — fixed with a callable map
(the Family view's advisor was broken on any real log there); and the
advisor's variant ranking breaks ties by case order, so its figures
differ slightly across pandas versions (devlog: `primary_intent` 0.26
vs `concern` 0.25 swap first place) — the test checks the top three.
In the app the sidebar selectbox `cfg_split_attr` is gone: the choice is
a plain session key (still `_sticky`-mirrored, so the drift guard keeps
its mapping and a project restore seeds it), set by a `st.dialog` opened
from a `Split by attribute…` button in `_split_slot`; the dialog's own
selectbox is `cfg_split_dlg_pick`, listed in `NOT_PERSISTED`, seeded from
the committed value on every open and committed on *Apply*. The
suggestions are a cached `_split_suggestions` computed on open. **The
`journey_log.xes.gz` the maintainer had locally was never in the
repository** (a `.git/info/exclude` entry) and was a citizens' log (cases
= citizens, services = activities). It is replaced by the committed
`web/samples/CitizenJourneys.xes.gz`, converted from the generator's
`journeygen_2000c_seed1.zip` (cases = service instances, 437 activities,
55 services as `case:service`): the issue's reference log, flagged
*split* by `service`. Its 437 activities trip the cost screen, which
still ignores the split — the per-value cost screen from the issue is
the next step.

## What 0.9.7 did: hover text on the model (PR #180)

The maintainer hovered an activity and got "PM4PyDiscovery": graphviz
writes the graph name into the ``<g class="graph">`` wrapper's ``<title>``,
and a browser shows the nearest ancestor title when an element has none —
every element, since `_inject_tooltips` drops the internal names. Now
`svg.perf_tooltips(ucm)` builds a compact multi-line box per annotated
node and arc from the `perf_<metric>` / `perf_branch<i>_<metric>` metadata
(counts, four time aggregates — service, else sojourn — four cost
aggregates; arcs: traversals + share or directly-follows count, four
waiting-time aggregates), `model_to_svg` merges it under any coverage
line, and `_GRAPH_TITLE_RE` drops the graph title. Newlines in a
``<title>`` render as line breaks in Chrome's native tooltip.

Then, at the maintainer's request, the box grew into the picture's way
of explaining itself (order: name, counts, time, cost, who): the
**performer** line on activities (`perf_performer` /
`perf_other_performers`, from a per-activity performer distribution the
performance pass now computes — `compute_performance_stats(...,
resource_attribute=)`, `PerformanceStats.performers_by_activity` /
`.performers`; the app and the exported script pass the sidebar's
attribute in `parameters`), **components** (`perf_events` / `perf_cases`
/ `perf_activities` / `perf_cost` on `ComponentRef`, written by
`_annotate_performers`; `_strip_perf` strips `cont_refs` too; the SVG
key is `cluster_c<id(cr)>`), **forks** (branch split from the arcs'
counts), **stubs** (`_stub_hover`: a static stub sums its plug-in's
activities' totals — not a span, which the replay does not keep — and
walks from the plug-in's start point to the first counted element for
the cases entering; a dynamic one splits by those entry counts), arcs
that **say why** a waiting time is missing (several pairs merged → mean
and total only; nothing before the arc), and `cost (CAD):` labels
(`model_to_svg(currency=)`, threaded through the app's three SVG
renderers, the report's images and the exported script). The app's
viewer draws the box itself (`#pm-tip`: the `<title>`s become
`data-pm-tip`; first line bold, "category:" bold italic) — a native
tooltip cannot be styled, and the downloaded SVG keeps its `<title>`s.
Tests: `tests/test_hover_text.py`, on a log with artificial `▶ start` /
`■ end` activities (no sojourn for a case's first event; a zero one for
the last).

## What 0.9.6 did: cost analysis, stage 0 (issue #175; PRs #176, #177, #178)

The costs a log already carries, read from its own columns; no rates, no
calendar (stages 1 and 2 of the issue, which holds the plan and the
reading of Apromore's and IBM's features). `pm4py_ucm/algo/cost.py`:
`detect_cost_columns` (numeric columns named like a cost),
`resolve_cost_columns`, `event_costs` (the **sum** per event; no column
set → `NaN`, never 0), `cost_stats`, `cost_by`, `format_cost`. One
number, then every consumer aggregates it as it aggregates time:

- overlay `cost_{mean,median,min,max,std,p90,p95,total}` (`COST_METRICS`,
  event-weighted; `annotate_performance(parameters={"cost_columns": …})`;
  the family assembly forwards `cell_parameters["cost_columns"]` to its
  two overlay calls, so the split model gets them too);
- dashboards: a per-event `cost` buffer (`build_fact_table(cost_columns=,
  currency=)`, `FactTable.cost` / `.currency`, payload `log.cost` /
  `log.currency`), result type `cost` (unit sentinel `"cost"`, two
  decimals with separators in both engines — JS uses
  `toLocaleString("en-US")`), metrics `caseCost` / `actCost` with
  `needsCost` availability, and a seventh proposed dashboard, *Costs*;
- `CellStats.cost` (per-case cost aggregates per cell) and the
  overlay's `cost_*` entries in `CellStats.activity` (through
  `compute_performance_stats(cost_columns=)` on timestamped logs, by hand
  on the frequency-only branch); `FamilyStats.has_cost` / `.currency`
  (`compute_family_stats(parameters={"cost_columns": …, "currency": …})`),
  `process_frame()` cost columns, `to_dict()` `hasCost` / `currency` /
  cell `cost`; the report's `fmtCost`, cost `ACT_METRICS`, `PROC_COLS`
  and A/B cards, `family_report_html(currency=)` (the app passes its
  sidebar label, so `_build_family_report` is cached on it too); the
  Compare view's cards, ranking columns and activity metric kind
  `"cost"`. The maintainer noticed the gap on first use: stage 0 had
  computed the per-cell cost and shown it nowhere;
- `HandoverEdge.cost` (the receiving events' costs), `PerformerStats.cost`,
  `HandoverNetwork.costed`; `to_rows` adds `received_cost` only then. In
  the app that column is *Cost of work received*, placed after the
  delays and formatted with the currency, and `handover_svg(currency=)`
  puts the costs in the node and edge hover text (the maintainer saw the
  raw `received_cost` column at the table's far right and read it as
  "nothing available" — a raw column is not a feature). Then, at his
  request, the picture's boolean heat-map became a three-way
  `colour_by` (`"count"` blue / `"delay"` red / `"cost"` brown, the
  classic variant's ramps, `COLOUR_BY` in `visualization/handover.py`),
  colouring cost by `HandoverEdge.cost_per_handover` (the total only
  repeats the width); registry `handover_colour` replaced
  `handover_heatmap` (restore still reads the boolean), export
  `HANDOVER_COLOUR`, radio `ho_colour` with `colour_options(net)` so
  "cost" is only offered on a costed network.
- App: a *Costs* sidebar section (`cfg_cost_cols` multiselect seeded once
  per log from the detection, clamped to the log's columns on every run;
  `cfg_currency`), threaded as `cost_columns` / `currency` through
  `_mine`, `_mine_split`, `_mine_family`, `_handover_network`,
  `_fact_table`, `_dashboard_suggestions`; the overlay menu offers the
  cost metrics only with columns; a *Costs by performer* expander under
  the Model view's counts. Registry params `cost_columns` (None = not
  chosen yet) and `currency`; export constants `COST_COLUMNS` /
  `CURRENCY` and `cost_params()`.
- Definitions: `docs/metrics.md` §11; tests `tests/test_cost.py` (hand
  computed, JS parity included).

## What 0.9.6 did: two drift guards for project settings (PR #173)

The maintainer asked how to stop the recurring gap (a new app widget
that never becomes a registry parameter, so projects and exports miss
it). `tests/test_session_param_drift.py` looks from the widget side: it
scans the app for `key="cfg_…"` widgets, `_sticky("…")` keys and
`def _…_flag(` session flags and fails unless each is in
`registry.WIDGET_PARAMS` (widget key → parameter id) or
`registry.NOT_PERSISTED` (with a reason); and it runs the sliced
`_apply_project_config` on `FULL_VALUES` and fails for any parameter
that leaves no trace (`_TRACES` in the test says where each restore
writes). **Rules this imposes**: a settings control must use a `cfg_`
key or `_sticky`, or the guard cannot see it; a new parameter needs a
`_TRACES` entry. The slice runs with permissive globals (`_Globals`),
whose `__missing__` must raise for builtin names or `tuple` and friends
become mocks. The medium-term fix the maintainer may still want: carry
the widget key on `Param` and make gather and restore generic.

## What 0.9.6 did: the SVG viewer hands the wheel to the page itself (PR #176)

The maintainer's long-standing "cannot scroll to the bottom of the view
in Chrome" (never reproducible in the desktop app's Chromium or in Edge)
was found by driving his own Chrome 158 through the extension: Chrome
**latches** a wheel gesture to the scroller it starts on and *drops*,
rather than chains, the part that scroller cannot take. The viewer's
stage was scrollable by six pixels (the claims diagram at fit width is
624 px tall in a 618 px stage), so every gesture that began over the
diagram moved it six pixels and died; a gesture starting with the stage
already at its end chained fine, which is why wheel tests in the
built-in browser passed. The 0.9.3 fix (PR #150: let the plain wheel
through to the browser) was therefore necessary but not sufficient. The
listener now keeps a running target for the stage (Chrome scrolls
smoothly, so `scrollTop` lags the queued ticks — a listener reading it
saw room on every tick and forwarded nothing) and, for the remainder,
cancels the event and `scrollBy`s the iframe's nearest scrollable
ancestor, found by walking up from `window.frameElement`.
`tests/test_svg_viewer_scroll.py` pins the new contract and rejects both
earlier listeners. The Dashboards island was not checked for the same
latch; its page is sized to its content, so it should have no inner
scroller to latch to.

## What 0.9.6 did: the hand-over section in projects and exports (PR #172)

The maintainer's first use of 0.9.5 (2026-11-28, evening): a project
saved after mining the network reloaded fine (the pinned dashboard widget
made the dashboards mine it again), but the exported notebook had no
hand-over step and the Model view's section came back un-mined. Three
registry parameters now carry the section (`handover_mined`,
`handover_heatmap`, `handover_min_count`; gathered from the session flag
and the two sticky mirrors, restored the same way), and the export gained
`run_handover` → `handover.svg` / `handover.csv` with those settings, a
notebook cell 3b, and `HANDOVER_*` constants. The dashboards' pinned
network is now the whole network in the app too (it followed the Model
view's threshold before; the exported page never did). **Trap found while
checking the round trip in the app**: `_sticky_get` preferred the
`_keep::` mirror, which the owning view's `_sticky_save` writes *after*
the sidebar's gather in the same run, so a settings file saved right
after a click carried the previous value; it now prefers the live widget
key when present. Checked in the app: mine, set the threshold to 68 and
the heat-map on, save settings, reload the page, load the file: the
section comes back mined with both settings.

## What 0.9.5 did: hand-over of work between performers (issue #161, PR #169)

Built in one session (2026-11-28), on a branch from `main` beside the
Excel / Parquet import (PR #168); the maintainer drove the design through
four rounds of feedback but did not review the code. His two decisions, taken before the work started:
**self-loops are folded** into the performer's node, and hand-offs are
**counted along the replayed model**, not between consecutive events.

- `pm4py_ucm/algo/handover.py`: `discover_handover(log,
  resource_attribute, tree=, mode=, traversal= | repaired_paths=)` →
  `HandoverNetwork` (`performers`, `edges`, coverage and totals;
  `top_edges`, `to_rows`, `performer_rows`). Public through
  `pm4py_ucm.discover_handover` / `view_handover` / `save_vis_handover`.
  Renderer in `pm4py_ucm/visualization/handover.py` (`handover_graph`,
  `handover_svg`): nodes coloured by `component_color`, edge width by
  count, `heatmap=True` colours edges by median delay, hover text through
  `svg._inject_tooltips`. Definitions in `docs/metrics.md` §10; tests in
  `tests/test_handover.py` (hand-computed logs; `mode="trace"` agrees
  with PM4Py's network).
- **How "along the model" is computed.** Each distinct sequence is
  replayed once more with `coarsen_loops=choice_signature.KEEP_REDO`, a
  new option that keeps the `redo` fragments in a `LOOP_FINE` (the
  default fine signature drops them, so the loop's events could not be
  mapped back to positions). `_order_of` walks that signature over the
  trace positions and collects the covering pairs of the induced partial
  order: a sequence joins its children's last and first positions, a
  parallel block projects the window onto each branch by label (exact
  under disjoint sibling alphabets, the replay's own assumption), a
  silent fragment is transparent. A non-fitting sequence uses its aligned
  path (`TraversalStats.repaired_paths`) replayed the same way, matched to
  the trace by LCS: path positions without an event are model moves, and
  a pair touching one is `unattributed`. The second replay costs about
  what the first did (it is the same search); on the claims sample the
  whole network takes a few seconds.
- **App**: a *Hand-over of work* section in the Model view between the
  download row and the event-log export, **mined on request** (a button
  sets `ho_mined::<hash>` in session state; the maintainer's instruction,
  2026-11-28) and **pinnable to the dashboard** (`viz: "handover"`, the
  model's own pin mechanism: `pending_pin`, a pinned widget the engines
  skip and the composer never opens; transport `handover_svg` →
  `handoverSvg`, with a Hand-over section in the session report).
  `_handover_net_for_dashboard` supplies the network when the flag is
  set or the bridge's `dashboards_snapshot` names a `handover` widget or
  metric (`_handover_wanted`), so a resumed project with a pinned network
  mines it without a visit to the Model view; the Dashboards view offers
  the mining button otherwise. **Third commit** (the maintainer's asks of
  2026-11-28, afternoon): the network's per-case figures
  (`HandoverNetwork.case_stats`) become five fact-table columns
  (`build_fact_table(handover=)`), six `handover*` catalog metrics with
  `needsHandover` availability, a sixth proposed dashboard
  (`suggest._handover`), and `pending_pin.dashboard` so a pin names its
  dashboard (both popovers get a *Pin to* selector fed by the bridge
  snapshot). **Fourth commit** (his feedback): the network's SVG has an
  opaque white canvas (the dashboard card's dark theme showed through),
  and the case attribute `slowest hand-over` (`CaseHandover.slowest_pair`,
  buffer `ho_slow`, `contract.SLOWEST_HANDOVER_ATTRIBUTE`) lets the
  proposed dashboard say which hand-over holds most cases longest, what
  it costs, since when and for whom (four widgets, placed before the
  descriptive ones because ten reach the page). Design note:
  `docs/handover_dashboard.md`. `_handover_network` is cached
  on the mine's inputs plus a fingerprint of `mined["repaired_paths"]`,
  which `_mine` now keeps (the aligned paths, so no second alignment).
  With the replay off there are no paths and non-fitting cases are
  reported as not counted. Not shown on a split model (the network is
  mined on the whole-log tree) or without a resource attribute. The
  heat-map checkbox and the min-count slider are `_sticky`. The SVG goes
  through `_svg_viewer`, so it has its own height slider.
- **Checked in the running app** on the claims sample (org:role): 10
  performers, 53,488 hand-offs, 19,038 kept, 2,440 unattributed over all
  5,600 cases (4,990 fitting, 610 on their closest path); the network
  draws with coloured nodes and weighted edges, the table lists the pairs
  with median and P90 delays, the heat-map recolours the edges.
  **Not built / not checked**: clicking a performer to highlight its
  component on the map (the issue's wish; the two SVGs live in separate
  `st.iframe` islands, so it needs a bridge like the dashboards one),
  hand-off counts in the family statistics (the issue's optional item),
  the downloads, a project save/resume of the two sticky widgets (they
  are not registry parameters, so they are not saved), and the Cloud.
- **Not deterministic on a poorly fitting model**, for the same reason as
  the pruning counts: the aligned paths depend on the alignment budget.
## What 0.9.5 did: event logs as Excel workbooks and Parquet files (issue #162, PR #168)

Built in one session (2026-11-28) from the issue's own brief; the code
was not reviewed by the maintainer.

- **The app reads `.xlsx` / `.xlsm` / `.xls` and `.parquet`**, zipped or
  not, through the same mapping panel as a CSV. `log_kind` gained the
  values `xlsx` and `parquet`; every `log_kind == "csv"` test in
  `streamlit_app_v6.py` became `log_kind in _TABLE_KINDS`. One reader,
  `_read_table_bytes(log_bytes, log_kind, sheet, nrows, usecols)`,
  replaces the direct `_read_csv_bytes` calls of the panel, the mapping
  check and the mine; `_csv_columns` became `_table_columns(log_bytes,
  log_kind, sheet, hash)`, and `_csv_dayfirst_ambiguous`,
  `_csv_mapping_problem` and `_csv_late_starts` take the kind. The engines
  are **optional extras** (`pm4py-ucm[excel]` = openpyxl,
  `pm4py-ucm[parquet]` = pyarrow, both in `dev` and in
  `web/requirements.txt`); a missing one is reported by name in the panel.
- **The worksheet rides the mapping as its optional eighth element**
  (`_csv_mapping_tuple(..., sheet=)`, `_csv_sheet`), present only for a
  workbook with several sheets, the sixth and seventh then always present.
  So it is cached, saved and exported with no new plumbing. The panel
  shows a *Worksheet* selectbox (key `csv_sheet`) when there are several;
  changing it reseeds the column selectors (`csv_seeded_for_hash` is now
  `"<hash>:<sheet>"`) and drops a mapping applied on another sheet.
  `_format_csv_df` still takes seven arguments: callers pass
  `*csv_columns[:7]`.
- **A zip around one table file is unwrapped on upload** by
  `_zip_table_member` in `_accept_log_bytes`, like a `.csv.gz`: the
  session, the project and the bundle then hold the inner file under its
  own name. A zip around an XES stays wrapped (`log_kind == "zip"`). The
  exported script's `read_log` accepts the zip as well.
- **Excel dates**: a datetime column goes to pm4py untouched (naive
  datetimes land on the UTC clock, as for any CSV); a numeric column
  below `_EXCEL_SERIAL_MAX` (300 000) is an Excel serial day count from
  1899-12-30, above it an epoch as before. The day-first check returns
  False on a datetime or numeric column.
- **`web/sessions/codegen.py`**: the emitted `read_log` gained
  `_read_table` (CSV sniffing moved there, Excel by `sheet_name`, Parquet)
  and `_numeric_stamps`; `tests/test_sessions_codegen.py` runs it on a
  two-sheet workbook, a Parquet, serial dates and a zipped Parquet, and
  compares it with the app's `_format_csv_df` on the same workbook.
- Tests: `tests/test_table_formats.py` (RefundProcess as CSV, workbook and
  Parquet give the same formatted log and the same process tree; kinds on
  upload; sheet selection; serial dates; the engine messages).
  Suite: 1673 passed.
- **Checked in the running app** (2026-11-28): a two-sheet workbook
  (Notes, Events) shows the picker, reseeds the columns on switching to
  Events and mines to 32 activities / 1,338 cases / 9,032 events / 446
  variants / 9 maps, with "sheet: Events" in the *Read from* caption; a
  zipped Parquet of the same log unwraps, auto-picks and mines to the
  same numbers; a single-sheet workbook shows no picker. **Not checked
  there**: saving and resuming a project with a worksheet (the restore
  path seeds `csv_sheet` from the eighth element; covered by reasoning
  and the tuple tests only), the `.xls` legacy format (needs `xlrd`,
  which is not installed and not an extra), and the Cloud deployment,
  which needs the new `web/requirements.txt` lines on its next build.

## What 0.9.4 did: removing infrequent paths (PR #156)

Built in one session (2026-11-16 and 17) from the maintainer's request and
several rounds of his decisions; the code has not been reviewed beyond
that.

- `pm4py_ucm/algo/pruning.py` and `pm4py_ucm.prune_infrequent_paths`
  prune the **process tree** from the traversal counts; the conversion is
  untouched. Design, decisions and the not-built list are in
  [`docs/infrequent_paths.md`](docs/infrequent_paths.md); tests in
  `tests/test_pruning.py`.
- The V6 app has the sidebar's **Infrequent paths** controls. The pruned
  tree comes from `_model_tree`, which every single-tree consumer now
  calls instead of `_log_and_tree` (Model, parse table, Scenarios,
  behavioural variants). `_pruned_tree` is the cached step; it replays the
  *unpruned* tree through the shared `_parse_table(…, prune_spec=())`.
  `_model_tree` is deliberately uncached so the log is not stored once per
  slider position.
- **Keep or drop is an option** (the maintainer's decision, 2026-11-16):
  `drop_cases` in the library, the *Drop the cases on removed paths*
  checkbox in the app. `prune_spec` is `()` or `(min_cases, min_share,
  drop)`. With drop on, `_model_tree` returns the log without the dropped
  cases (their ids are the third element of `_pruned_tree`'s result), and
  `_fact_table` filters the dashboards' frame the same way.
- **Split models and families are pruned too** (same decision): the
  family miner takes `prune=`, each cell judged on its own cases, and
  `_mine_split` / `_mine_family` pass the sidebar's settings. With drop
  on, the cells and `family.log_df` lose the dropped cases; the app's
  download-only assemblies re-attach the log through
  `_attach_family_log`, which removes them again.
- The sidebar section is a disclosure checkbox (`cfg_prune_on`), like
  *Log filters*, at the maintainer's request: its three widgets render
  only while it is open, so they use the `_sticky` mirror, and a project
  restore writes both the widget keys and the mirror.
  Checked in the running app by saving and loading real project files:
  saved open, the file holds the thresholds; saved closed, it holds 0;
  loading the first into a closed section opens it with its values, and
  loading the second into an open section closes it.
- The unpruned tree's parse table is pre-built with progress **once per
  log + filter + noise threshold in a session** (`_prune_warm_fp`), not on
  every rerun: as a cache hit it still unpickles the whole table. Measured
  on the claims sample a rerun costs about 0.6 s with or without pruning,
  so this is a precaution for large logs.
- **The maintainer's slow refresh after changing the diagram height**
  (his journey log: 10,004 cases, 4,474 variants, split on an 11-value
  attribute, 2% and 5 cases) was measured with temporary timing markers.
  A height change costs about 0.4 s server-side while the mine is cached,
  eight times out of eight, with identical mining arguments. The split
  mine itself costs about 150 s with pruning and 92 s without. So a slow
  refresh there is a re-mine, and nothing in a height change triggers
  one; the likely trigger is the cache being invalidated by the code
  edits and server restarts of this session (Streamlit re-runs a cached
  function whose source changed). Not proven.
- **Pruning with repaired counts is not deterministic.** On that log the
  same settings removed 173 paths in one mine and 172 in the next,
  because the alignment repair is bounded by wall-clock time and the
  repaired counts feed the thresholds. Open: prune from fitting cases
  only, or give the repair a budget that does not depend on the clock.
  (After the aligner change below: 166 and 169. Fewer cells exhaust the
  budget, so it is rarer, not gone.)
- **Where a split's time goes, and the aligner change.** The maintainer
  asked why "Assembling the split model" was slow. Profiled on that log:
  mining the 11 trees takes 3 s; the rest was alignment repair, about
  64 s in the pruning pass and about 57 s again in the assembly's replay.
  The pruning decision itself costs nothing measurable. The Petri-net A*
  aligned 2 to 18 sequences per cell before its 10 s budget ran out (each
  hit the 1 s per-sequence cap). `_aligned_paths` now searches the tree
  with PM4Py's `search_graph_pt` (30 to 95 ms per sequence, all aligned
  in most cells), keeps the Petri search as `_aligned_paths_petri` for
  non-PM4Py trees, and bounds a single sequence through a deadline-aware
  stand-in for `heapq` in PM4Py's module (`_HeapqWithDeadline`), since
  that search has no time limit of its own. The pruning pass's alignments
  are reused in the next replay (`repair_hints`). Result on that log with
  pruning: about 146 s to about 110 s, uncounted cases about 1,520 to
  about 470. **This changes traversal numbers on any poorly fitting
  model**, pruning or not; the changelog says so. What is left is real
  search time: two cells still exhaust the 10 s budget. Going further
  means parallel alignment across processes, not tried here.
- **The budget scales with each model** in families and splits (the
  maintainer's choice over a fixed 15 s, 2026-11-17):
  `scaled_repair_budget`, one second per 50 distinct sequences, 10 s to
  60 s. It is the formula the app already used for a single model, with
  the maintainer's lower ceiling (60 s, not 120 s; same day). The app's
  pruning pass (`_pruned_tree`) calls the same function. `_mine`'s own
  replay of a single model keeps its released 120 s ceiling: it was not
  part of that decision. Measured on that log with pruning, two runs each
  (the largest model gets 26 s, so the ceiling plays no part in them):

  | Budget per model | Total | Uncounted | Paths removed |
  |---|---|---|---|
  | 10 s fixed | about 110 s | about 470 | 166, 169 |
  | 15 s fixed | 118 s | 304, 321 | 162, 162 |
  | 30 s fixed | about 155 s | 21, 42 | 158, 158 |
  | scaled | about 134 s | 92, 95 | 165, 164 |

  The scaled one still leaves 4 of 22 replays short: cells of 400 to 800
  sequences stay at the 10 s floor and need about 15 s, because a
  non-fitting sequence costs 30 to 95 ms here, not the 20 ms the slope
  assumes. `REPAIR_SEQUENCES_PER_SECOND = 25` would cover them; not
  changed without the maintainer's say, since it lengthens every large
  mine.
- Three registry parameters (`prune_min_cases`, `prune_min_share`,
  `prune_drop_cases`), restored in `_apply_project_config`, emitted by the
  code export (`prune_tree`, `prune_arg`).
- Checked in the running app on the claims sample at 10%: two rare repeats
  go; kept, the fit note moves from 89% to 83% with 341 cases affected;
  dropped, the log card reads 5,259 cases and the fit is back to 89%;
  split by Channel, 6 paths go in 3 models; a Broker family loses 17 paths
  in 8 models and 386 cases, and Compare shows the same note. In drop
  mode the Scenarios view reads 88.6% fitness with 598 non-conforming
  cases, the dashboards compute over 5,259 cases, and the event-log export
  holds 5,259 cases.
- The Model view's event-log export leaves the dropped cases out
  (`mined["dropped_case_ids"]`). The Family view's coverage preview is
  computed before mining and only says that pruning will change it. The
  replay prompts name what the replay is for (`_replay_what`), so they no
  longer say "metrics" when only pruning asked for it; **those prompts
  were not seen in the app**, since they only appear on a log whose replay
  is slow.

## State on arrival

- `main` carries 0.9.7. **Check the tag and PyPI
  before assuming it is live**: `git tag --sort=-v:refname | head -1` and
  `pip index versions pm4py-ucm`. The upload waits at the `pypi`
  environment gate for the maintainer's approval, so `main` can read
  0.9.7 while PyPI still serves 0.9.6.
- 0.9.7 holds PRs #180 and #181 (see the two "What 0.9.7 did" sections).
  Open from issue #167: the cost screen and replay estimate per value
  under a split (the CitizenJourneys sample's 437 activities trip the
  screen even though no service has more than a few dozen).
- 0.9.6 holds PRs #172, #173, #176, #177 and #178 (see the four "What
  0.9.6 did" sections). Cost stages 1 (rates) and 2 (calendar) remain
  open in issue #175; issue #174 (a declarative gather) remains open.
- 0.9.5 holds PRs #168, #169 and #170 (see the two "What 0.9.5 did"
  sections). The two feature PRs were merged the same day; the second
  needed a merge of `main` to resolve `CHANGELOG.md` and `HANDOFF.md`,
  both resolved by keeping both sides.
- 0.9.4 holds PR #156 (see "What 0.9.4 did").
- 0.9.3 holds PRs #150, #151 and #154 (see "What 0.9.3 did").
- 0.9.2 holds the sample logs (PR #148) and a `.gitattributes` that pins
  `tests/fixtures/*.jucm` to LF.
- 0.9.1 holds the `docs/` index (PR #143), the documentation audit
  (PR #145) and the fixes for the code defects it reported (PR #146).
- All three version sites read **0.9.7** and are kept in lock-step by a test:
  `pyproject.toml`, `pm4py_ucm/__init__.py`, `web/sessions/codegen.py`
  (`GENERATOR_VERSION`).
- `CHANGELOG.md`'s `[Unreleased]` is empty.
- **Not built, from issue #161**: clicking a performer to highlight its
  component on the map (the two SVGs live in separate `st.iframe`
  islands; the network's nodes already carry `#pm-performer-<name>`
  anchors), hand-off counts in the family statistics. Not checked: the
  Cloud deployment (it needs `openpyxl` and `pyarrow` from
  `web/requirements.txt` on its next build), `.xls` (needs `xlrd`, not an
  extra), a project save/resume of a worksheet mapping.
- **The fixes were checked in the running app** on the claims sample
  before the release: average case duration 15.1 d, service time of
  *Register Claim* 3.5 h, a histogram and a box plot under a per-case
  target with their axes in days, a segmented per-case widget in `%`, the
  reworded Decomposition help, and the cycle-time filter (band 0–10 keeps
  560 of 5,600 cases). **Not checked there**: the load note for a project
  saved by a newer app, which needs such a file to be uploaded.
- **[`docs/README.md`](docs/README.md) indexes the documents** (PR #143):
  each by the question it answers, its kind (contract, design note,
  measurements, proposal), whether it is built, and the test that holds it
  to the code. A new document gets a status line under its title and a row
  there. `sessions.md` and `scenario_simulation.md` had kept "not yet
  implemented" headers since before they shipped; a design note's status
  line is prose, so nothing guards it — update it in the PR that ships the
  feature.
- Suite: **1695 passed, 0 failed** in the main checkout (~3 min; one
  test needs the untracked `demo/ClaimsPaymentLog.xes` and is skipped in a
  fresh worktree); CI green on Python 3.10–3.14. `requires-python` is
  `>=3.10`. The JS-engine parity tests need `node`.
- **Checked in the running app before the release**, on a 55-service
  mixed log (77,551 events, 431 activities): the split by `service` (55
  stubs with their case counts, 176 maps at threshold 0.20); saving a
  split project and resuming it in a fresh session; the highlighted model
  in the Scenarios view at threshold 0, drawn through the Graphviz
  fallback; the Family view offering the 55-value attribute; the
  late-start warning; *Add all* in the gallery. **Not checked there**: the
  PNG and BPMN downloads of a split model.
- `demo/pm4py_ucm_tutorial.ipynb` (new 1.3 Parquet round trip, 4.3 the
  hand-over network) and `demo/dashboards_tutorial.ipynb` (new section 10,
  the hand-over on the dashboard; later sections renumbered) were
  **re-executed** for 0.9.5 with `jupyter nbconvert --execute --inplace`
  from `demo/`. `sessions_tutorial.ipynb` and
  `model_families_tutorial.ipynb` were last re-executed for 0.9.3; the
  scenario notebook earlier still.
- **The web screenshot `web/PM4Py-UCM-Handover.png`** is the
  maintainer's own capture (dark theme, 800 px wide), supplied in chat;
  the other screenshots are his too.
- **One deployment.** https://pm4py-ucm.streamlit.app/ serves V6 through the
  `streamlit_app.py` shim. The second deployment
  (`pm4py-ucm-scenarios`, which served the frozen V2) has been **deleted** —
  the SAM 2026 paper that required it was accepted and its final version
  points at the main app. That URL now 404s; do not link it.

## What 0.9.3 did (PRs #150, #151, #154)

- **The split model.** `discover_ucm_by_attribute(log, attribute)` =
  `discover_ucm_family` on that attribute (every value kept: no `Other`,
  `min_cases=1`, up to 200 values) + `assemble_split`
  (`pm4py_ucm/algo/discovery/families/assembly.py`,
  `assemble_ucm_family(mode="split")`). The root map is converted from a
  *synthetic* choice over the cells' own trees, each intercepted as a
  static stub, so it gets the ordinary provenance tags, simplification
  and routing. Its counts come from the partition, handed to the overlay
  pass as the traversal statistics of that synthetic choice; the
  event-based `frequency` / `percentage` are mapped to their traversal
  twins there, because on the root they are the same number.
- **Why it exists** (issue #152, measured on the mixed log): at threshold
  0 the single tree's root is a 28-way choice, not 55, because 72 step
  names are shared across services; per service the models have 3 to 31
  activities. Decomposition cuts along the mined tree and cannot recover
  the service boundary.
- **Decisions the maintainer made**: the split lives in the Model view,
  not the Family view; **no plug-in is shared across stubs** (precise
  overlays matter more than compactness), so there is no dedup even
  between identical values; the Scenarios view keeps working on the
  single whole-log model ("not now" to per-value scenarios); families
  accept an attribute with up to **60** values
  (`DEFAULT_MAX_ENUM_CARDINALITY`) while the app's *Max values per
  attribute* stays capped at 20.
- **App.** *Split by attribute* is rendered into a sidebar slot left
  under the decomposition controls and filled after the log filters are
  known (its choices are the filtered log's case attributes), through
  `_sticky`. `_mine_split` replaces `_mine` when it is set; the shared
  parse table and the replay estimate are skipped, since each case is
  replayed on its own value's model. Registry param `split_attribute`.
- **CSV start timestamp.** `csv_columns` gained an optional **seventh**
  element (the start column; the sixth, day-first, is then always
  present). Build the tuple with `_csv_mapping_tuple`, read the start
  with `_csv_start_col`. `_format_csv_df` parses the start before
  `format_dataframe` (so it travels with its rows), puts it on the
  completions' clock afterwards, and **drops an unmapped
  `start_timestamp` column**: the mapping is authoritative. The exported
  script's `read_log` mirrors all of it.
- **The overlay default follows the mapping.** A CSV becomes an interval
  log only when its mapping is applied, after the overlay defaults were
  seeded; `overlay_seeded_interval::<hash>` records what they were seeded
  under and swaps `sojourn_median_time` / `median_time` only while the
  selection is still the untouched default.
- **Graphviz fallback** (`pm4py_ucm/visualization/ucm/dot.py`). `dot`
  fails with `Error: trouble in init_rank` on a large map whose path
  keeps re-entering the same component clusters (8.0.3 and 15.1.0 alike;
  the graph is valid). It still writes a complete-looking picture, which
  is garbage: overlapping, empty component boxes. `pipe` / `render` retry
  with the component clusters as plain subgraphs and a note in the
  picture. Every pipe and render in the package and the app goes through
  them.
- **V2, V3, V5 are untested and unmaintained** (see "Web app versions").

Traps this release taught:

- **Editing `streamlit_app_v6.py` under a running app breaks it** with a
  `TokenError` from `inspect.getsource` inside `st.cache_data`: the server
  runs the bytecode it compiled, with the old line numbers, and reads the
  function source from the file on disk. Restart the app; it is not a bug.
- **A non-zero exit from `dot` does not mean no output.** The SVG was
  complete and wrong. Do not salvage stdout from a failed layout.
- **The warning inside *Log source & columns* is invisible once the
  mapping is applied**, because the expander collapses. Anything the user
  must keep seeing belongs in the main area too; the late-start count is
  repeated in the "Read from" caption for that reason.
- **The cost screen still judges the whole log when a split is on**: 431
  activities trips it although no value has more than 31. Unfixed.
- **`@@case_index` and a numeric id column are offered as family
  attributes** (binned into ranges). Pre-existing, visible on any CSV.
- **A stash pop after a fast-forward leaves the files staged** and the
  stash in place. `git restore --staged .`, then drop the stash by hand.
- **Driving the app with a hidden window**: `find` + a ref click still
  works for selectboxes; a slider needs synthetic `ArrowLeft` keydowns on
  its thumb; a download can be captured by patching
  `HTMLAnchorElement.prototype.click` and fetching the `/media/` URL; a
  file upload by assigning a `DataTransfer` to the uploader's input.

## What 0.9.2 did: sample logs (PR #148)

- **`web/samples/devlog.csv` is now the two-period log** from
  pm4py-ucm-devmining (`results_period2/devlog_all.csv`): 410 cases,
  12,053 events, `case:period` 1 or 2. The Devlog rows in
  [`docs/miner_performance.md`](docs/miner_performance.md) were measured on
  the earlier 285-case file and were **not re-run**; a note there says so.
- **A CSV sample must auto-detect its columns.** *Load sample* seeds the
  mapping from `_CSV_AUTOPICK`, by exact header name, then by **position**
  (case, activity, timestamp = columns 0, 1, 2). RefundProcess's original
  headers (`Order Nr., Status, Employee, Complete Timestamp`) matched
  nothing, so the timestamp landed on the employee column. The bundled copy
  has standard headers and ISO dates. `tests/test_bundled_csv_samples.py`
  pins the mapping of each CSV sample and fails if a new one is not
  registered there.
- **Byte-compared fixtures need LF.** A fresh Windows worktree checked
  `tests/fixtures/*.jucm` out as CRLF and two `RegressionGuardTests`
  failed; the long-lived main checkout never showed it. `.gitattributes`
  now pins them. A new byte-compared fixture of another type needs a line
  there too.
- **Not checked:** the tutorial notebooks' stored outputs against the new
  devlog sample, and the new samples in the running app.

## What 0.9.1 did: the documentation audit (PR #145)

Every prose file was checked against the code, corrected, and filled in:
the root README, `web/`, `demo/` and `tests/` READMEs, all of `docs/`, the
docstrings the audit found stale, and a new
[`CONTRIBUTING.md`](CONTRIBUTING.md). What it taught:

- **Design notes had kept describing the design, not the code.**
  `sessions.md` documented a `Param` with `get`/`apply` callables, a
  `PERSIST_IGNORE` list and a `pm4py_ucm/algo/sessions/` package, none of
  which were ever built; `code_export.md` claimed byte-identity with the
  GUI. Each built feature's document now describes it as built, and opens
  with a status line. Section numbers were kept, because tests, code
  comments and other documents cite them.
- **The README stated defaults the library does not have.** The inductive
  miner's `noise_threshold` is PM4Py's `0.0` (the *app* starts at `0.2`),
  and performer mining is **on** by default. Several of the README's
  numbers (18 scenarios, the coverage figures) only reproduce on a tree
  mined at `0.2`; the snippets now say so.
- **PM4Py is distributed under AGPL-3.0**, not GPL; the README no longer
  says the licences match. The maintainer should confirm the wording.
- The sample log has **78,126 events**, not "~90 K".
- `CONTRIBUTING.md` is now in the link guard
  (`tests/test_release_consistency.py`).

## What 0.9.1 did: the audit's code defects, fixed (PR #146)

The audit listed defects it deliberately left alone. PR #146 fixed them,
each with a test that failed first. What is worth knowing:

- **One definition of case duration: earliest start to latest
  completion.** The maintainer settled the audit's open question
  ("Dashboard should also use earliest start to latest completion", then
  the same for the partition advisor). It lives in
  `pm4py_ucm/util/timing.py`: `case_durations` serves the family
  statistics and the advisor; `build_fact_table` applies the same rule to
  its integer seconds, because the case start is also the origin of the
  delta encoding. `TestOneCaseDuration` holds the three together, on a
  hand-computed log and on the claims sample (15.07 d from all three; the
  dashboards and the advisor used to give 14.92 d).
- **`actService` was the same defect.** With the case start at the first
  *completion*, a first event's start lay "before the case" and was
  marked missing. Moving the case start to the earliest start fixes both;
  the engines did not change, since `duration` is the case's last offset
  and everything else is a difference of offsets. The time axes, the date
  filter and the series metrics read the case start, so on an interval
  log they now place a case by its earliest start.
- **A broken start counts from its completion** (missing, unparseable, or
  after its own completion) in all three callers. The family statistics
  used to take `min(start)` as it came; on a clean log nothing changes.
- **The app's cycle-time filter follows too** (the maintainer's "yes,
  align it"). `_apply_log_filters` in `streamlit_app_v6.py` and its copy
  in `web/sessions/codegen.py` call `case_durations`; the two must stay in
  step, and `test_cycle_time_filter_measures_…` runs both. The sort is
  now stable, so tied cases keep their order in the log. The ƒ predicate's
  `duration()` already agreed: it goes through the dashboards' fact table.
- **`per_case` is one decision, taken once.** `_share_mode(target)` /
  `shareMode(target)` (target on *and* mode `per_case`) is asked in
  `compute_widget`, which sets the widget's `unit` to `%` for every
  shape. Before, only `_kpi` switched, and it did so even with the target
  off. A segmented widget's own `value` is now the overall share, which
  is what its scorecard row compares with the share goal.
- **`discover_scenarios` consumes `discovery_parameters` itself**, because
  it pins the tree before calling `discover_ucm_inductive`; left in
  `params` they reach that function beside a `process_tree` and are
  reported as ignored.
- **A distribution has its own unit.** A `hist` or `box` result carries
  `valueUnit` beside `unit`, because under a per-case target the headline
  is a share while the bins are still the metric's values; `dash-ui.js`
  reads it through `distUnit(w)`. The UI has no DOM test: the engines'
  field is checked through parity, the UI's use of it only by a source
  assertion.
- **A custom case-id column is only partly supported in families.**
  Mining, statistics and the combined assembly's frequency/time overlay
  now follow `ModelFamily.case_id_col`. The default tree miner, the
  replay-based traversal counts and the umbrella's path scenarios still
  assume `case:concept:name`. Nobody has asked for more; rename the
  column first.
- **`TestJsParity` did not catch either dashboard defect**, because both
  engines were wrong in the same way and its fixture is not an interval
  log. `TestJsParityOnAnIntervalLog` now covers service and waiting time.
  Parity proves agreement, not correctness: a metric also needs a
  hand-computed expectation.
- **A fresh worktree on Windows fails two tests that are not broken.**
  With `core.autocrlf=true`, `tests/fixtures/regression_no_decomp.jucm`
  is checked out with CRLF and `RegressionGuardTests` compares bytes.
  Strip the carriage returns in the working copy (the index is LF, so
  nothing is committed) or the suite reports 2 failures.

## What 0.9.0 added

All in `pm4py_ucm/algo/dashboards/` and the app's Dashboards view; mining,
scenarios, families and the exporters are untouched.

- **`suggest.py` — `suggest_dashboards(table)`.** Profiles the fact table
  and returns whole dashboards (Overview, Bottlenecks, Rework and flow,
  Segments, Behavioural variants), each widget with a `why`. Deterministic,
  no LLM. Each dashboard opens with KPIs that *name* what matters and
  follows with a bar or heatmap of *everything*. A suggestion is a list of
  ordinary widget specs, computed in Python and shipped in the page config
  (`dashboard_html(suggestions=…)`): the island only shows it, so there is
  no JS twin and nothing to keep in parity.
- **App.** A log's first dashboard is seeded from the Overview
  (`_dashboard_suggestions`, cached on `_fact_table`'s own arguments); the
  green **✦ Suggest** button opens the gallery; *Add* creates a new named
  dashboard or fills an empty one, and never replaces a built one.
- **Activity axis** (`ACTIVITY_AXIS = "activity"`, both engines). Varies a
  per-activity metric's own `activity` parameter instead of partitioning
  cases; returns the same shape as any segmented widget. Not in
  `segment_axes` (the filter picker enumerates that); the composer offers
  it, disabled for metrics that are not per activity.
- **`actRework`** — share of the cases *performing* an activity that
  perform it more than once. `docs/metrics.md` §2 sets it against
  `actRepeats` and the overlay's `repeat_frequency`.
- **Behavioural variants.** `build_fact_table(behaviour=clustering)` adds
  the case attribute `behavioural variant` (`BEHAVIOUR_ATTRIBUTE`), so it
  segments and filters with **no engine code of its own**. Ids are the
  clustering's (`v3` here is `v3` in the scenario reports). The app supplies
  it from the shared replay table (`_behaviour_clustering`), only when the
  replay was not skipped; the fact-table cache is keyed on the noise
  threshold for that reason. An exported script rebuilds it when a
  dashboard names the axis.
- **Value axes** (`axisTicks` in `dash-ui.js`, rendering only) on bars,
  lines and histograms; bars are now proportional from zero.
- **Tests**: `tests/test_dashboard_suggestions.py` (every rule, plus "every
  suggestion computes, binds and satisfies the viz guards" in both
  engines); Activity-axis, `actRework`, behavioural-variant and value-axis
  classes in `tests/test_dashboards.py`, with parity specs.
- **Python**: 3.9 dropped (`ubuntu-latest` moved to 26.04, which has no 3.9
  build); 3.13 and 3.14 claimed.

Decisions the maintainer made or accepted, so they are not re-litigated:
`actRework`'s denominator is the cases performing the activity; suggested
targets are prefilled at today's value and switched **off**; suggestions
hold up to 10 widgets; tier 2 goes through an **external** LLM and an
exported brief, not an in-tool provider.

Traps this release taught:

- **The composer's formula validator rewrites `spec.params` for every
  metric.** Reading an edited widget's params after it restored nothing, so
  every parameterised widget reopened on the log's default activities and
  saved them back. Found only by opening a suggested widget in the editor.
  The same pass restored only `hist`/`box` as a chart shape. Both fixed;
  both would have been invisible to the suite, which has no DOM harness.
- **Directly-follows cannot tell concurrency from choice.** `a ∥ b` shows
  `a → b` and `b → a`, and whatever precedes them appears to choose. The
  suggestion rule separates the two by *cases*: a loop's two directions
  share their cases, concurrency's barely overlap (`_interleaved`). It is
  still a heuristic; the mined model knows its forks exactly.
- **An axis chosen from the log's shape can be empty for one widget.** The
  strongest attribute gave "sojourn of Check by channel" one bar, because
  only one channel performs Check. Every suggested chart is computed once
  and kept only if it draws (`_draws`).
- **A count displays as a whole number**, so an average of 0.3 repeats
  reads "0". That is why `actRework` exists and why case counts use the ƒ
  formula `1` summed.
- **A case-constant `org:resource` is detected as a case attribute too**,
  duplicating the `resource` axis. The proposer skips it.
- **Bars were scaled to `max(1, largest value)`**, so any bar chart of
  sub-day durations was flat. Nobody had noticed without an axis to read.
- **The app caches the dashboard HTML** (`st.cache_data`), and the bundle
  is read inside that cached function: after editing `dash-ui.js` or the
  CSS, restart the server, or the page keeps the old assets.
- **A hidden app window stops the browser pane from drawing**: screenshots
  and coordinate clicks time out. DOM reads and clicks through
  `javascript_tool` still work, including inside the island's iframe.
- **Inline Python in a Bash heredoc loses a level of backslashes** — a
  `\\n` written into a test file arrived as a real newline and broke the
  file. Write patch scripts with the Write tool and run them.
- **`ubuntu-latest` is not a fixed image.** It moved to 26.04 between two
  PRs and took Python 3.9 with it. To trial a new Python, use the
  non-blocking `experimental` job described in a comment in `tests.yml`.

## What 0.8.5 added

The BPMN 2.0 export, library and app. The library API gained `write_bpmn`,
`convert_to_bpmn_xml` and `write_bpmn_family`; nothing else changed.

- **`pm4py_ucm/objects/ucm/exporter/variants/bpmn.py`** is its own XML
  writer (pm4py's BPMN object has no lanes, call activities or extension
  elements). One pool; **components are lanes**, nested through
  `childLaneSet`, tiling the pool from the swim-lane layout; unbound nodes
  join the nearest lane. Node centres transfer 1:1; routing points become
  waypoints; `routing="orthogonal"` elbows them.
- **Stubs**: default `stubs="call"` (static stub → `callActivity` to the
  plug-in's own process, one process and diagram per map; dynamic stub →
  collapsed sub-process with **inclusive** gateways over the plug-ins,
  binding preconditions as guards). `stubs="inline"` nests each plug-in as
  a collapsed sub-process with its own plane; only root maps become
  processes; a plug-in bound twice is written twice with distinct ids.
- **Metrics** as `<ucm:metric>` extension elements (`urn:pm4py-ucm:bpmn:1.0`),
  overlay text as flow labels, heat-map as BPMN-in-Color + `bioc`
  attributes reusing the classic renderer's ramps; `sizes="canonical"`
  scales the layout uniformly to standard shape sizes; `data="objects"`
  for scenario variables and definitions.
- **App**: Model view *Prepare BPMN… / Download BPMN*, Family view *BPMN 2.0
  (.zip)*, both through `st.cache_data` wrappers that re-read the cached
  `.jucm`, silence the re-layout warning, and pass `_APP_BPMN_OPTIONS =
  {"stubs": "inline"}` (pinned by `AppDownloadTests`).
- **Tests**: `tests/test_bpmn_export.py` (60), every export validated
  against the OMG XSD vendored under `tests/data/bpmn-xsd` (`lxml` dev
  dependency; skipped without it); `tests/README.md` has a "BPMN 2.0 export"
  area. Docs: README section, web/demo READMEs, tutorial §7.1,
  `demo/mine_and_export.py --bpmn`.

Traps this release taught:

- **bpmn.io cannot follow a call activity**, and its demo modeler has no
  diagram switcher: with the library default every composite activity was a
  dead end there. Verifying "in bpmn-js" through the API (`viewer.open(id)`)
  hid that; check what a user can click. Hence the app's inline mode.
- **pm4py's `read_bpmn` crashes on `callActivity`** (`'str' object has no
  attribute 'add_in_arc'`). Round-trip tests use stub-free or inline models.
- **Graphviz clusters are not lane-compatible.** The graphviz layouter puts
  sibling components side by side; lanes must stack. The exporter detects
  that and re-lays out with the swim-lane layouter (`UserWarning`), which
  every app export triggers, so the app silences it and its help text says
  the picture may differ.
- **Graphviz 15.1 on Windows spends ~0.85 s per `dot` call enumerating fonts
  through Pango** before the first lookup; 8.0.3 takes 0.06 s. With one call
  per map for layout and one for the picture, the local app felt many times
  slower than Streamlit Cloud (Debian Graphviz 2.42). The maintainer's
  machine now lists `Graphviz8\bin` before `Graphviz\bin` in the machine
  PATH. If a local run is mysteriously slow, time `dot -Tdot` on a two-node
  graph first.

## What 0.8.4 added

All of it is in the web app's upload path; the library is untouched.

- **The CSV import owns its timestamp.** `pm4py.format_dataframe` converts
  text columns inside a silent `try/except: pass` and never converts numeric
  ones, so a timestamp it could not read reached the miner as strings and
  died deep in pm4py ("the dataframe should (at least) contain a column of
  type date") — redacted on Streamlit Cloud. `_format_csv_df` now parses the
  mapped column itself (ISO-8601 strictly, then `mixed`, then integer epochs)
  and names the column in a `ValueError` when nothing reads. The mapping panel
  runs that formatter on the first 5000 rows on **Apply** and refuses an
  unminable mapping with the reason shown.
- **Every XES read goes through `_plain_xes_bytes`**, which unwraps zip and
  gzip by magic bytes. The temp file pm4py reads is always called `log.xes`,
  and pm4py picks its reader by extension, so a `.xes.gz` used to go to the
  XML parser (`NoTopLevelLog`). Finder's `__MACOSX/._x` twins are skipped.
- **Every CSV read goes through `_read_csv_bytes`**, which sniffs encoding
  (BOM, UTF-8, UTF-16, cp1252) and delimiter (`,` `;` tab `|`). A `.csv.gz`
  is inflated in `_accept_log_bytes` and judged by content.
- **Day-first dates** are a switch in the mapping panel, carried as an
  optional **sixth element of `csv_columns`** (only present when on, so
  five-element projects compare equal). Unpack sites use `csv_columns[:5]`.
  The exported script honours it.
- **The cost screen's `_screen_log` call is guarded.** It is the first full
  parse of any upload; a reader failure is now a *Could not read …* message
  with a hint per file kind, then `st.stop()`.

Traps this release taught:

- **dateutil applies `dayfirst` to ISO dates too**: `2024-06-03` becomes 6
  March. Parse ISO8601 strictly first and only hand the remainder to `mixed`
  (`_parse_stamps`). The ambiguity detector compares the two readings on a
  sample and must never flag ISO logs.
- **pm4py's `check_pandas_dataframe_columns` has two different messages** for
  a bad timestamp. "the timestamp column should be of type datetime" means
  some *other* column parsed as a date; "should (at least) contain a column of
  type date" means none did. The second is the one a lone unparsed timestamp
  produces.
- **Code emitted into the exported script is a template**: `"\n"` and `b"\xef"`
  escapes inside `web/sessions/codegen.py`'s reader body become literal
  characters in the generated file and break it. Use `chr(10)` /
  `codecs.BOM_UTF8`; `tests/test_sessions_codegen.py` compiles the output.
- **The Cloud's pm4py could not be pinned down** from the traceback (its
  `pandas_utils.py` differs by one line from every 2.7.18–2.7.23.8 release
  tried); the fix covers the failure mode regardless of cause. "Manage app"
  logs would name the build if it ever matters.

## What 0.8.1 added

Structural validation is wired into **every** generation path — conversion,
discovery, synthesis, family mining and family assembly — not just the
exporters, so a malformed model can no longer be observed downstream. Each
takes `validate=True` by default and raises otherwise; see the upgrade note in
the changelog.

`filter_log_by_variants` cuts a log down to chosen behavioural variants, which
is how a noisy log is cleaned without a threshold: a case that did not replay
belongs to no variant, so selecting every variant already drops it. Exposed in
the app's Simulation section and in exported scripts.

Two fixes came from using the app rather than from tests. Coverage keys were
unstable across copies of a model, because element ids are allocated lazily —
and `compare()` silently returned a plausible wrong answer where `coverage()`
refused. And nine widgets both took a default and had their key restored, which
warned on every project load and hid a latent crash on a stale option value.

## What 0.8.0 delivered

The simulator runs a UCM's scenarios the way jUCMNav does and reports the same
problem kinds; coverage and A/B comparison turn the results into numbers and
colours; the web app's Scenarios view has a **Simulation** section with both
highlight modes; the selection is saved with a project and reproduced by an
exported script (`run_simulation()`).

Landed alongside: a synthesis bug that produced structurally invalid models
(#108), `validate_ucm()` / `check_ucm()` with the `.jucm` exporters gating on
them, the A/B colours, and the Elements/Paths coverage split (#109).

## Web app versions

**Everything older than V6 is deprecated, untested and unmaintained** — V5,
V3 and V2 alike (maintainer's decision, 2026-11-16). The files stay in the
repository and each renders a notice on start-up, but no test parses them
and nothing has to be kept working in them: a new registry `Param` is
gathered in V6 only, which breaks V5's Save button, and that is accepted.
New work goes in V6.

The frozen-V2 rule is **over**. Nothing needs to stay byte-stable for it any
more. (`.jucm` byte-stability for jUCMNav interop is a separate, still-live
goal — do not confuse the two.)

## Releasing

Use the **`release` skill** (`.claude/skills/release/SKILL.md`) — it performs
the cut and stops at the two gates that need a human, the `pypi` approval and
anything a check reports.

Start with `python tools/release_check.py <version>`: version sites, changelog
state, branch and tree, whether the tag is free **by version order** (a lexical
sort puts `v0.7.10` before `v0.7.5`), whether `publish.yml` is present at
HEAD — without it the release-triggered run is created *silently not at all* —
and the Bandit scan, which fails the gate on any medium/high finding (the scan
had not run between 2026-07-14 and 0.8.5 because nothing made it run).

The cross-cutting claims are guarded by `tests/test_release_consistency.py`
rather than by a checklist: a superseded app described as deployed, a retired
deployment left linked, a broken local link, an app the shim does not run. That
split is deliberate — an audit of this repo found that **everything with an
executable guard held, and everything that was prose drifted**. What still
needs judgement (HANDOFF, the notebooks, the screenshots the maintainer
captures by hand) is listed in the skill.

## Traps, and what they cost

Carried forward because each one bit during development:

- **Persisted option values are identifiers, not labels.** `_VIEWS` entries and
  `simulation_mode` store `"Model"` / `"coverage"`; the icons and words come
  from each widget's `format_func`. A label in a saved file breaks the day the
  wording changes. This rule has now been learned three times.
- **Selections are recorded by name, not rank or index.** A rank is relative to
  a population and any other setting moves that population.
- **A cache key must be determined by what is hashed.** A ``_``-prefixed
  parameter is excluded from the key; if the hashed ones do not determine it,
  the cache serves a result computed for different inputs, silently. Run
  `python tools/cache_audit.py web/streamlit_app_v6.py` — the suite does.
- **A cached function may not touch an element created outside it.** Streamlit
  records every element an `@st.cache_data` function writes so it can replay
  them on a hit; a child element created on an *external* block replays into a
  block that no longer exists and raises `CacheReplayClosureError`. The first
  call always works, so this only shows up on the second. `status.update(
  label=…)` mutates the status itself and is safe; `status.progress(…)` is not.
  Documented in `_ProgressUI`, broken anyway by the 0.8.0 family-grid progress,
  and now enforced by a test.
- **Streamlit owns widget state and may discard it on a rerun that changes
  nothing**, and drops the state of any keyed widget not rendered this run. A
  main-area widget that must survive leaving its view needs the `_sticky`
  mirror; anything that must survive at all belongs in a plain session entry
  the app owns.
- **graphviz ignores `tooltip=` unless the element also has a `URL`.** Hover
  text is injected by rewriting the `<title>` graphviz always emits.
- **Verify in the app, not only in tests.** After changing the A/B colours the
  suite was green while the selectors still read "A (red)" / "B (blue)".
- **Check a regression test actually fails without the fix.** Two tests were
  tautological on first draft — one ended in `or True`, another compared a set
  with itself.
- **Point drift guards at the app people actually run.** The "every registry
  parameter is saved and restored" tests parsed V5 long after V6 replaced it.
- **Graphviz does not render one source to the same bytes twice.** 8.0.3
  on Windows emits a graph's clusters in a varying order, and their
  `clustN` ids follow. A test comparing two renders byte for byte failed
  two runs in three on the maintainer's machine while CI stayed green; it
  held up the 0.9.4 release until the comparison was made order-insensitive
  (`_drawing` in `tests/test_dot_fallback.py`).
- **Merging two PRs that both edit `CHANGELOG.md` under `[Unreleased]`
  conflicts**, however disjoint the code is.
- Docs-only merges can skip CI with `[skip ci]` in the **merge commit** subject
  (`gh pr merge --subject`). It skips every workflow for that push, including
  the pdoc deploy.
- **A script run from outside the repository imports the installed
  `pm4py_ucm`, not the worktree's.** The editable install points at the
  main checkout, which is on `main`. A render script in a scratch folder
  drew the old colours until it was run with `PYTHONPATH` set to the
  worktree; pytest and the V7 launcher put the right folder first by
  themselves.
- **Every `st.cache_data` takes `ttl=_CACHE_TTL`** (rc2). A test that
  executes a slice of the app's source needs `_CACHE_TTL` in its
  namespace, or the slice fails with a `NameError` at the first decorator.
- **The app's theme colour comes from `.streamlit/config.toml` in the
  folder Streamlit is started from.** Started elsewhere, the app runs but
  keeps Streamlit's red.
- **Scanning the app for accessibility**: axe-core injected through
  Playwright with `channel="msedge"` (Playwright's own browsers are not
  installed on the maintainer's machine), into the page *and every
  frame*; the model viewer and the dashboards are frames, and a scan of
  the page alone reports nothing about them.
- **Windows may refuse to delete a removed worktree's folder**
  ("Permission denied") although git has dropped it. The folder is left
  empty; `rmdir` clears it later.
- **This repository does not allow GitHub auto-merge** ("Auto merge is not
  allowed for this repository"). To merge once CI is green, chain it:
  `gh pr checks <n> --watch --fail-fast && gh pr merge <n> --merge
  --delete-branch`, run in the background.

## Testing the web app

Read `docs/miner_performance.md` for the measurement harness, and note the
mechanics that cost hours:

- `form_input` does not drive Streamlit selectboxes; click the combobox open,
  then click the `[role="option"]`. Synthetic `.click()` on a checkbox input is
  also ignored — use the element ref.
- **Never read the DOM mid-render.** A partial page looked exactly like a
  missing sidebar, and later showed a *previous* render's numbers.
- **Log to a file and read the server log.** A rerun clears the UI, so a
  Streamlit exception that aborts a rerun is invisible to UI-based
  instrumentation.
- The browser pane starts narrow, and Streamlit auto-collapses the sidebar
  below ~768px — the view radio then does not exist. Resize to ≥1280 wide.
- To read the rendered model, the SVG is inside the viewer iframe:
  `iframe.contentDocument`, not its `srcdoc`.

A synthetic log with ~2,700 variants over 80 activities trips both screening
thresholds and cycles in seconds. **Shape matters**: to reproduce the
variant-cap bug the rare activities had to carry the sequence distinctions.

## Confidential logs

Several logs used in the measurements are confidential and must not enter the
repo. The sample picker reads `web/samples/` with no path override, so: add
`web/samples/_tmp_*` to `.git/info/exclude` **before** copying anything in —
that file is local and untracked — then delete both the file and the rule
afterwards and confirm with `git status`. The IRCC log lives at
`C:\Users\jucmn\Downloads\ircc_uOttawa.csv` (274 activities, 7,734 cases, 543k
events; ~10 min to mine after reduction).

## Open items, by value

A. **The documentation audit's code findings are closed.** The defects
   are fixed (PR #146, see "the audit's code defects, fixed"); what the fixes
   turned up was put to the maintainer, who decided (2026-11-13):
   - **A project from a newer schema is re-saved with this app's
     `schema_version`** (`ProjectDoc.to_dict` always writes the current
     one). *Accepted as it is*: very few projects have been saved. Revisit
     only if the schema ever reaches version 2.
   - **A custom case-id column in families is partly supported**: mining,
     statistics and the combined assembly's overlay follow
     `ModelFamily.case_id_col`; the default tree miner, the traversal
     counts and the path scenarios assume `case:concept:name`. *Left like
     this by decision*; rename the column first.
   - The comments in `dash-ui.js` and `dash-report.js` that named
     `components.html` now say "the embedding iframe".
   - The histogram / box plot axis under a per-case target is fixed
     (`valueUnit`).

B. **One decision is the maintainer's.** `docs/ai_insights.md` §3 specifies
   an *in-tool* LLM provider seam; the stance settled for dashboards is an
   *external* LLM fed an exported brief (`dashboard_suggestions.md` §3).
   The two documents now flag the conflict instead of hiding it.

000. **Accessibility, next steps** (`docs/accessibility.md` §5; the
   maintainer chose not to build the first two for rc2):
   - ~~The model as a table or an outline.~~ Decided against on
     2026-12-10 (#268): faithful is not readable at the size of real
     maps, readable is not faithful. `docs/accessibility.md` §5 has the
     reasoning; the statement names the tables that exist instead.
   - **Activities and edges focusable in the viewer**, with their
     explanation on focus, and the dynamic-stub picker from the keyboard.
     Today only stub links take the focus.
   - The heat-map palette in the BPMN file and the hand-over network, and
     the dashboard palette in the session report and in the exported
     script's `--check-targets` page.
   - A screen-reader pass, the dark theme, Streamlit 1.68, and reordering
     dashboard widgets without dragging: none was tested.
   - Whether the hosted research app counts as a university website under
     Ontario's AODA is a question for the university, not for the code.

00. **Split model, next steps** (none built):
   - **Scenarios per value.** The Scenarios view and simulation assume one
     tree; on a mixed log they run on the unreadable whole-log model. The
     maintainer said "not now".
   - ~~The cost screen and the replay estimate ignore the split.~~ Done
     in 0.10.0rc1 (#167, PR #238): `complexity.screen_split` and
     `estimate_replay_split`, used by the V7 gate and replay prompt.
   - **The decomposition cap is not hard.** `_enforce_cap` only cuts
     subtrees at or above `min_leaves_to_decompose`, and a wide operator
     with only leaf children has nothing to cut: on the mixed log "auto"
     (cap 31) leaves a root with 141 responsibilities. Relaxing the floor
     changes existing outputs; grouping a wide choice's children would
     split one tree choice across two forks, which traversal counts and
     scenario synthesis both key on. Left for the maintainer to decide.
   - **A mixture warning**: nothing tells the user a log looks like a
     mixture and that splitting would help.

0. **Dashboards, next steps** (all designed in
   `docs/dashboard_suggestions.md`, none built):
   - **Tier 2 — definitions from an external LLM.** Export a brief
     (`describe_log`), and make **⬆ Load** validate and repair what comes
     back. The validating loader is useful on its own and comes first.
   - **Tier 3 — dashboards from a GRL goal model.** Blocked on the GRL
     metamodel (`goal_insights.md` P0) and on binding an indicator to a
     metric.
   - **Anchor decision points to the mined model's OR-forks** instead of
     the directly-follows heuristic.
   - **Activity-axis cost on large logs is unmeasured.** The metric runs
     once per activity in the browser; IRCC (274 activities, 543k events)
     is the case to time.
   - **A duration of exactly one hour can read "1.0 h" in Python and
     "60.0 m" in the browser**: the engines sum floats in different orders
     and the unit boundary sits on the last bit. Cosmetic, pre-existing.

1. **The five README screenshots show a UI that no longer exists.**
   `web/PM4Py-UCM-*.png` were captured at **v0.5.2**: the tabbed layout, a
   "Decomposition (Model tab only)" heading, no left rail, no cost screen, no
   Simulation. They are three releases and a redesign out of date, and there is
   no shot of the Scenarios view's Simulation section at all. 0.9.0 made
   the Dashboards shot staler still: value axes on every chart, the green
   Suggest button, heatmaps.

   The maintainer captures these by hand, and that is the arrangement — but
   note **an agent cannot do it**: the browser pane caps a screenshot at
   ~800×525 (region crop is unsupported, and the emulated viewport is
   downscaled), against 2525×1277 for the current files, and it cannot write
   the captured image to disk at all. Driving the app into the right state for
   each shot is the part an agent *can* do.

2. **Stale `.jucm` artifacts.** Any `.jucm` exported before #108 is likely
   malformed; `family_umbrella.jucm` carried the defect across 14 maps.
   Anything archived is worth regenerating.
3. **The default noise threshold of 0.20.** A clinical log fits zero cases at
   it. Still unresolved, and still the oldest open question here.
4. **`demo/model_families_tutorial.ipynb` writes ~2 MB of embedded SVG.** Fine,
   but the notebook grew from 909 KB when it moved to vector output.

Struck from this list at 0.8.0: V5's "Notation (Model tab)" label. V5 is
deprecated now, so cosmetic work on it would contradict the no-new-work rule.
