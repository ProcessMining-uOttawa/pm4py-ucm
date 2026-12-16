# Session keys and their owners

What the web app keeps in the session (`st.session_state`), key by key:
who may write it, who reads it, how long it lives and what resets it.
Part of the maintainability plan (#305): every pull request that adds a
key, or moves a feature out of the app script, adds the keys it touches
here. For 0.10.0 the page was checked against every key literal the
modules of `web/ucm_app/` write; no test holds it to the code, so a new
key reaches this page only through its pull request.

A key is **owned** by the code that may write it. The modules of
`web/ucm_app/` are imported once and shared by every session, so nothing
of a session is kept in a module variable
(`tests/test_app_size.py` holds that): it is all here.

The **About** column says what a value describes. A value about a log must
say which log, and which filter and columns when it depends on them, or be
dropped when they change: two defects of 0.10 were values that outlived
the log they described (#319).

All keys are per browser session. A key is saved in a project only where
the last column says so.

## Families of keys

Some keys follow a pattern; they are described once here, not in every
table.

| Pattern | What it is | Where it is defined |
| --- | --- | --- |
| `cfg_*` | A project setting: a widget key or a plain key mapped to a parameter of [`web/sessions/registry.py`](../web/sessions/registry.py) (`REGISTRY`, with `WIDGET_PARAMS` derived from it). Saved in a project and restored from one; the drift guard (`tests/test_session_param_drift.py`) fails on a `cfg_*` widget that is neither mapped there nor listed in `NOT_PERSISTED` with a reason. The tables below name a `cfg_*` key only where its lifetime is not simply "the session, saved in a project". | [`docs/sessions.md`](sessions.md) §5 and §17 |
| `NOT_PERSISTED` keys | Display choices kept for the session and never saved: `model_svg_height`, `family_tab`, `org_tab`, `scn_tab`, `scn_cond_words`; and `cfg_prune_on`, derived on restore. | `registry.NOT_PERSISTED` |
| `_keep::<key>` | The mirror of a sticky widget (`state._sticky`): Streamlit drops a widget's key when the widget is not drawn (another view), and the mirror keeps the value until it is drawn again. Written by `_sticky`, `_sticky_save` and `_sticky_seed`, and by a Next steps card that sets a sticky setting (`guide_ui`). | [`state.py`](../web/ucm_app/state.py) |
| `_draft::<window>::<key>` | A modal window's draft of a committed setting (`windows.draft_key`): seeded by `windows.open_drafts` on the button's click, committed by Apply, dropped by Cancel, and dropped with every window's working tables (`_cm_*`, `_cal_*`, `_auth_*` but their generation counters and open requests) when another log is taken (`projects_log._forget_window_work`, #315). | [`windows.py`](../web/ucm_app/windows.py) |
| `_<window>_requested` | One run's request to open a window, set by a button, a Next steps card (`guide_ui`, `ss[f"_{act.window}_requested"]`) or a mission's button (`tutorial_ui`), and removed by the script when it opens the window. The windows: `open`, `cols`, `filter`, `rename`, `split`, `decomp`, `overlay`, `cm`, `cal`, `auth`, `save`; and `_guide_requested`, `_tut_requested` for Next steps and the tutorial. | the script (`app.py`), `rail_ui.py` |
| `_view_tab::<view>` | The tab a view should open on, when an old view name (`views.ALIASES`) is asked for: written by `views.current`, removed by the view that reads it (Family, Scenarios). One run. | [`views.py`](../web/ucm_app/views.py) |
| `_project_restore` | The restore slot: the values of a project just opened for widgets that pass a `value=` (`state._rv` pops each one the first time its widget draws). | `projects_restore.py`, `state.py` |

Widget keys that hold nothing beyond the widget's own value (buttons,
`tut_go_*`, `dq_*`, `open_upload::<n>` and the like) are not listed.

## Keys that describe a log (audit, #315)

A value about a log must not outlive it: two defects came from that
(#319, the split advisor's verdict; the facts kept for the Next steps
panels). Every key whose *About* column names a log was checked in
December 2026 and does one of three things: it **names its log** (a hash
or a fingerprint in the key or the value, checked before use: the
tutorial's `_tut_views`, `_dq_for`, `synth_fp`, `family_fp`,
`replay_choice`, `ho_model_scope`, …), it is **dropped when another log is
taken** (`projects_log._accept_log_bytes`: the filters, the caps, the
rename map, the family's settings and result, the cost columns, the
column mapping, and since #315 every window's draft and working tables),
or it is **seeded again before every use** (a window's draft at its
opening). The performer choice (`cfg_resource_choice`) is the one kept on
purpose: it follows from one log to the next, and the rail checks it
against the new log's columns. A new key that describes a log takes one
of the three, and says which in its row.

## The tutorial

The `_tut_*` functions named here are in
[`tutorial_ui.py`](../web/ucm_app/tutorial_ui.py); see
[tutorial.md](tutorial.md).

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `_tut` | the session | The learner's progress and the running mission: a plain dict (`tutorial.new_state`). | `tutorial_ui.state` (created on first use), the callbacks of the strip and the window through the functions of `tutorial.py`, `tutorial_ui.tick`, the tutorial bridge (the browser's copy, once per page load). | Every `_tut_*` function; `_save_window` (the *Include my tutorial progress* box). | The session. Replaced by a new state on *Reset my progress…*, here or in another tab of the browser. |
| `_tut_views` | a log (keyed by its hash) | The views seen, per log: `{log hash: set of view names}`. | `_tut_note_view` only. | `tutorial_ui.facts` (the fact `views_seen`). | The session; never reset, a reset of the progress included. Another log has its own set. |
| `_tut_saved_hash` | a log (it is the hash) | The hash of the log whose project was last saved here. | `_remember_saved` (a project download's callback). | `tutorial_ui.facts` (the fact `ever_saved`). | The session; never reset. It stops counting when another log is opened, since it is compared with the open log's hash. |
| `_tut_dash` | a log (it names the hash) | The dashboard mission's baseline: `{"log", "armed", "before"}`. | `_tut_arm_dashboards` only (the rule is `tutorial.dashboard_baseline`). | The same function (the fact `dashboards_before`). | From the first run of the dashboard mission. Removed when that mission starts (`tutorial_ui.start`); started again on another log. Left in place, unread, when the mission ends. |
| `_tut_facts_last` | a run | The facts of the last tick. | `tutorial_ui.tick` only, on every run. | `tutorial_ui.strip`, `_tut_answer`. | Replaced on every run. |
| `_tut_requested` | a run | The Tutorial window is asked for. | `_tut_ask` (the button, the strip, the invitation). | The script, which opens the window, one window at a time. | One run: removed when read. |
| `_tut_pending` (`PENDING`) | a run | The progress an opened project carried, as text. | The script, when a project is applied. | `tutorial_ui.tick`, which takes it in. | Until the next tick. |
| `_tut_check`, `_tut_recheck` (`RECHECK`) | a run | *Check again* was clicked; the dashboards count the app knew then. | `_tut_check`; `tutorial_ui.tick`. | `tutorial_ui.tick`; the dashboards bridge, which runs the app once more when the count differs. | One run; the second until the bridge answers. |
| `_tut_just_done`, `_tut_new_badge`, `_tut_celebrate` | the session | The mission this run completed, the badge it earned, and when (for the balloons). | `tutorial_ui.tick`. | `tutorial_ui.strip`. | Until another mission starts, is left, or the progress is reset; the time for four seconds. |
| `_tut_collapsed` | the session | The strip is folded. | The strip's own button; `tutorial_ui.start` unfolds it. | `tutorial_ui.strip`. | The session. |
| `_tut_browser_read` | the session | This browser's copy was read (once per page load). | The tutorial bridge's fragment and the window's own bridge. | The same. | The session. |
| `_tut_clear`, `_tut_reset_ack` | the session | A reset made here, to clear this browser's copy; a reset made in another tab, already followed. | *Reset my progress…*; `_tut_other_tab_reset`. | The bridges. | The session; replaced at each reset. |
| `_tut_sid`, `_tut_rev`, `_tut_rev_for` | the session | The order of this session's bridge renders: its id and a number that grows when what is to be kept changes. | `_tut_bridge_rev` only. | The bridges, so that a stale render writes nothing back. | The session. |
| `_tut_upload_n`, `_tut_loaded`, `_tut_loaded_n` | the session | The uploader's generation (a reset gives a new, empty one), the file last loaded and what it added. | The window. | The window. | The session; the two last are removed by a reset. |
| `tut_name` | the session | The learner's name as typed: a widget key. | The window's text input. | The window. | Removed after a load or a reset, so that the input shows the state's name. |
| `_tut_wide_hash` | a log (it is the hash) | The log the wide sample was converted to in this session. | The script, at the conversion. | `_tut_sample_label` (in the script). | Removed when another table is converted. |
| `dash_bridge_nonce` | the session | Asks the dashboards bridge to read the browser again. Owned by the dashboards. | Here, `_tut_check` and `tutorial_ui.start` (the dashboard mission) add one to it. | The dashboards bridge. | The session. |
| `dashboards_snapshot` | a log (`_dash_snapshot_fh` names it) | The browser's dashboards for the open log, as a project stores them. | The dashboards bridge (`_run_dashboards_bridge`): owned there, not by the tutorial. | Here, `tutorial_ui.facts`, for a count before the view bar; elsewhere the Save… window, Next steps and the hand-over dashboards. | Set to nothing when another log opens, until the bridge answers for it. |

The share section of *My journey* (#346) adds no key: what it shows is
computed from `_tut` at each drawing, its two link buttons
(`tut_go_bluesky`, `tut_go_linkedin`) keep nothing, and the learner's time
zone is read from `st.context` each time.

## Next steps

See [next_steps.md](next_steps.md); the interface is
[`guide_ui.py`](../web/ucm_app/guide_ui.py).

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `_guide_views_seen` | the session | The views shown in this session, on any log: a set. | The script, once the view bar is drawn. | `_guide_facts` (the fact `views_seen`). | The session; never reset, another log included. |
| `_guide_ever_saved` | the session | A project was saved or opened here. | `_remember_project` (a project download's callback; the Open window when it opens a project). | `_guide_facts` (the facts `ever_saved`, `saved`). | The session; never reset. |
| `_guide_saved_fp` | the settings | The fingerprint of the settings when that happened. | `_remember_project`. | `_guide_facts` (the fact `saved`). | Replaced at each save or opening. |
| `_guide_cfg_fp` | the settings | The fingerprint of the settings as they are. | The script, after gathering the project's settings. | `_remember_project`, `_guide_facts`. | Replaced on every run with a log. |
| `_guide_split_verdict` | a log with its filter and columns (it names them) | The split advisor's first suggestion: `(attribute, verdict, what it ran on)`, the last being the filter, the log's hash and its column mapping (`guide.population`). | The script, when the Split window opens; removed there when the advisor suggests nothing or fails. | `_guide_facts` (the fact `split_verdict`) and the Split window's panel, both through `guide.verdict_for`: only while the filter, the log and the columns are those it ran on. | Kept in the session, but silent once the filter, the log or the columns change; replaced when the advisor runs again. |
| `_guide_facts_last` | a log with its filter and columns | The facts computed under the view's title. | The script, on every run with a log. | `guide_ui.inline` (the panels of the views and of the windows). | Replaced on every run with a log; a run without one leaves the last in place. Removed, with `_guide_facts_for`, by a run whose facts cannot be computed. |
| `_guide_facts_for` | a log with its filter and columns (it is their name) | What those facts are about: the filter, the log's hash and its column mapping (`guide.population`). | The script, with `_guide_facts_last`. | `guide_ui.inline`. A panel shows nothing when the open log is another one (a window drawn in the run that opens a log). The Split window's panel also wants the same filter and columns, and shows the verdict of the run it opens in: the advisor has just run, and the kept facts are those of the run before. | As `_guide_facts_last`. |
| `_guide_requested` | a run | The Next steps window is asked for. | The 🧭 button beside the view bar. | The script, which opens the window (the Save window first, when both are asked for). | One run: removed when read. |
| `_guide_stage` | the session | The stage page the window shows (`"now"` or a stage id). | The 🧭 button (back to `"now"`); the window's stage buttons. | `guide_ui`, the window. | The session. |
| `_tip` | the session | The start page's "Did you know?" line (`tips.pick()`). | The start page, when the kept tip is not one of `tips.all_tips()`. | The start page; `tutorial.mission_for_tip`, for the button to its mission. | The session: one tip per session, not per rerun. |

## Data quality

The expander under the log's card (#348),
[`quality_ui.py`](../web/ucm_app/quality_ui.py). The notes themselves are
not kept in the session: they come from the cached
`logdata._data_quality`, keyed on the log's bytes, its kind, the whole
column mapping and the performer attribute. Its buttons (`dq_<code>`,
`dq_card_<rule>`) hold nothing; a remedy's button sets what the Next
steps card it borrows sets (`guide_ui._leave_and_do`), and the columns
button sets `_cols_requested`.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `_dq_seen` | a log (it holds hashes) | The hashes of the logs whose report was shown in this session: a set. | `quality_ui.expanded_for` only. | The same. | The session; never reset. |
| `_dq_for` | a log (it is the hash) | The log the report was last drawn for. | `quality_ui.expanded_for` only. | The same, to tell a new visit from a rerun. | Replaced when the report is drawn for another log. |
| `_dq_expanded` | the visit to the log in `_dq_for` | Whether the report opens: true on the first visit to a log in the session, false when it is opened again. | `quality_ui.expanded_for` only. | `quality_ui.panel`. | As `_dq_for`. |

## The Filters window

[`filterwin_ui.py`](../web/ucm_app/filterwin_ui.py) (#312), beside its
logic in `filterwin.py`.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `flt_committed` (`filterwin.COMMITTED`) | a log (`_filter_log_fh` names it) | The filters in force: a plain dict, the window's tabs as keys. | `_filter_apply` (the window's Apply), a project being opened, the Privacy switch. | The script, which builds `filter_spec` from it; the window, to seed its draft; a project being saved. | Dropped when another log opens. Saved in a project, as `filter_spec`. |
| `_filter_log_fh` | the session | The hash of the log the committed filters are for. | The script, on each run with a log. | The script. | Replaced when another log opens. |
| `_fw_draft` (`filterwin.DRAFT`) | a log, while the window is open | The window's draft: `filters`, the two one-click reductions and the smallest group. | `_filter_open`, then every widget of the window through its callback. | The window. | Removed by Apply, Cancel and closing the window; by a Next steps card that leaves the window for another one or for a view (`guide_ui.inline(on_leave=…)`: a rerun asked by the program is not a dismissal, so nothing else would); and when another log opens. A card for another tab of the same window keeps it. |
| `_fw_tab` (`filterwin.TAB`) | the session | The open tab of the window. | The window's tab buttons; a Next steps card or a mission that opens a tab. | The window. | The session. |
| `_activity_cap`, `_variant_cap` | a log (they name its activities and cases) | The two one-click reductions. | The reduction buttons; Apply; a project being opened. | The script, for `filter_spec`; the window. | Dropped when another log opens. Saved in a project. |
| `cfg_privacy_min_group` | the settings | The export check's smallest group. | Apply (the Privacy tab edits a draft of it); a project being opened. | `min_group()`, for the export check and the notes beside a comparison. | The session. Saved in a project. |
| `fw_*` (`_FW_WIDGETS`) | the window, while it is open | The window's widgets: each is seeded from the draft before it is drawn. | The widgets. | Their callbacks, which write the draft. | Dropped by Reset, Cancel, Apply and each opening, so that the next draw seeds them again. |
| `_filter_requested` | a run | The window is asked for (a Next steps card, a mission's button). | `guide_ui.do`, `tutorial_ui._tut_go`. | The script, which opens the window. | One run: removed when read. |

## The Organisation view

[`organisation_ui.py`](../web/ucm_app/organisation_ui.py) (#313). The view's three sticky widgets (`ho_colour`, what colours the hand-offs; `ho_min`, the smallest hand-over drawn; `org_tab`, the open tab, so Apply in a window comes back to it) are kept by `state._sticky` under those keys, across views.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `ho_mined::<log hash>` (`mining._handover_flag`) | a log (the key carries its hash) | The hand-over network was asked for on this log. | The Organisation view, when it draws; the Dashboards view's *Mine the hand-over network* button; a project being opened. | The tutorial's tick (the hand-over lists), the dashboards (the hand-over metrics). | The session; a project that does not ask for it removes it. Saved in a project, as `handover_mined`. |
| `_cm_requested` | a run | The Cost model window is asked for (the *Rates & calendar* tab's button, the rail). | That button; the rail's button; a Next steps card. | The script, which opens the window. | One run: removed when read. |
| `ho_on_model` (`handover_model.KEY`) | an identity scope (`ho_model_scope`) with its filter (the names are the network's: pseudonyms with the privacy step on) | The hand-over shown on the model (#350): `{"from": performer, "to": performer}`. | *Show on the model* in the *Hand-over network* tab. | The Model view (`handover_model.chip`), which looks the pair up in the network mined as here. | Dropped by *Clear*; by the picker or the chip (`handover_model._sync`), with a note inviting a fresh choice, when the identity scope changes (the privacy step on or off or set otherwise, another column mapping or sheet, another performer attribute): the same name may then be someone else; by the Model view, with a note, when the pair is not in the network any more (another filter, a split model); when another log opens (`_accept_log_bytes`) and on project restore. Kept under ordinary filters. Not saved in a project. |
| `ho_model_pick` (`handover_model.PICK`) | an identity scope with its filter | The pair chosen in the picker, as a tuple `(from, to)` (not its text, so a name holding the arrow cannot make two pairs one). | The picker (a widget). | *Show on the model*. | Dropped with `ho_on_model` when the identity scope changes; set again from `ho_on_model`, else the busiest pair, when it is not a pair of the network shown. |
| `ho_model_scope` (`handover_model.SCOPE`) | the open log | The identity scope the two keys above were made in (`handover_model.scope`): a digest of `filterwin.dashboards_key` (the file's hash, and with the privacy step on its settings and the column mapping, #353), the column mapping (its sheet included) and the performer attribute. | The picker and the chip (`handover_model._sync`), each time they are drawn, from the open log (`handover_model.scope_of`). | `_sync`, the next time. | The session; replaced whenever the picker or the chip is drawn. |
| `goto_view` | a run | The view asked for. | Here, *Show on the model* and the pin. | `views.apply_request`, before the bar. | One run: removed when read. |
| `cfg_permissions` (`authwin.KEY`) | the settings (they name activities, roles and people) | The authorisation check's permissions (#349): a plain dict `{"rows": [[activity, "role" \| "resource", name, permitted], …], "checked": [activity, …]}` (and `left_out`, the rows a protected bundle left out), or nothing: Apply commits nothing only when the table is empty (cleared on purpose); an activity whose rows are all gone stays in `checked`. Committed with its `_keep::` mirror. | The Authorisation window's Apply; a project being opened. | The *Authorisation* tab (`authorisation_ui.authorisation_tab`), the window, a project being saved. | The session, from one log to the next, except after a protected log (`_accept_log_bytes` drops it with the cost model). Saved in a project, as `permissions`; a protected bundle translates its names and drops the people the log does not hold. |
| `_auth_requested` | a run | The Authorisation window is asked for (the *Authorisation* tab's button). | That button. | The script, which opens the window. | One run: removed when read. |
| `_draft::auth::cfg_permissions` (`authorisation_ui._DRAFT`) | the window, while it is open | The table as last seeded (on opening, Suggest, Clear, a CSV load), in the committed dict's form; the edited table itself is the data editor's (`auth_tbl_<gen>`, read back into `_auth_df_<gen>` with its *Permitted* and read-only *Share* columns). | `_auth_seed`. | The window, which draws its table from it. | Removed by Apply and Cancel; left after the window is closed otherwise; seeded again at each opening; dropped when another log is taken (#315). |
| `_auth_gen`, `auth_*_<gen>`, `_auth_df_<gen>` | the window | The table's generation (a new one at each seeding, so the data editor starts from the seeded rows), its widgets and the edited table. | `_auth_seed`; the widgets. | The window. | The previous generation's table is dropped at each seeding. |
| `_auth_msg` | a run | What a CSV load said. | The uploader's callback. | The window. | Removed when shown. |

## The Dashboards view

[`dashboards_ui.py`](../web/ucm_app/dashboards_ui.py) (#313), with the four cached functions only it uses. The dashboards are kept in the browser under one key per run, `filterwin.dashboards_key`: the file's hash, or another key while the privacy step is on, so that protected data has its own set (#353). The view owns no key of its own: the dashboards themselves live in the browser, and the bridge that copies them (`_run_dashboards_bridge`, `dashboards_snapshot`, `dash_bridge_nonce`, in the script) is listed with the tutorial above.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `ho_mined::<log hash>` | a log | See the Organisation view. | Here, the *Mine the hand-over network* button. | Here, through `mining._handover_net_for_dashboard`. | See the Organisation view. |
| `pending_pin` | the open log in this project | A widget to pin to a dashboard: a fresh id, the widget, the dashboard's name. | The Model and Organisation views' pin buttons. | Here: spliced into the cached page, outside its cache key. The page skips an id it has applied. | Replaced on the next pin. Cleared on a log change or project restore. |
| `_dash_gen` | the session | How many times a project's dashboards were written to the browser. | The dashboards bridge. | Here: appended to the page so that it loads again once per restore. | The session. |
| `family_result`, `family_fp` | a log (dropped when another opens) | The mined family. | The Family view. | The script's `_dash_family_report`, which the view calls for the session report's Family section. | See the Family view. |
| `_dash_restored_token` | a project opened | The restore token the dashboards bridge last confirmed as written to the browser. | `projects_ui` (the bridge's fragment), once per token. | The same, so that the confirmation bumps `_dash_gen` and reruns only once. | Replaced by the next project's token. |

## The Scenarios view

[`scenarios_ui.py`](../web/ucm_app/scenarios_ui.py) (#313), with the synthesis and the simulation. Its settings are sticky widgets (`cfg_scn_*`, kept by `state._sticky`, saved in a project); the Simulation tab's choices are the sticky `sim_*`, which the Export menu reads with the tab closed (`_sim_selection`).

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `synth_result` | a log with its filter, its columns and the synthesis settings (`synth_fp` names them) | The last synthesis: the model with its scenarios, the tables, the counts. | The view, on *Synthesize scenarios*. | The view (its tabs and the Export menu). | Removed by the view as soon as `synth_fp` is not the fingerprint of what is on screen: another log, filter or setting. |
| `synth_fp` | the same | The fingerprint of what `synth_result` was computed from. | The view, with `synth_result`. | The view. | Replaced by the next synthesis. |
| `scn_tab` | the session | The open tab. | `st.tabs`; a project being opened; an old view name (`views.ALIASES`). | The view. | The session (sticky, not saved). |
| `scn_cond_words` | the session | Whether the Conditions tab shows the mined guards in plain language (#351) or as formulas. | The toggle. | The Conditions tab. | The session (sticky, not saved). |
| `sim_mode`, `sim_cov_picks`, `sim_a`, `sim_b` | the settings (they name scenarios of the synthesis) | The Simulation tab's mode, the scenarios picked for coverage, and the two of an A/B comparison. | The tab's widgets (sticky); a project being opened. | The tab; the Export menu (`_sim_selection`), with the tab closed. | The session. Saved in a project (`simulation_*`). |
| `sim_sublog_for` | the synthesis and the variants picked | What *Prepare the filtered log…* was clicked for: `(synth_fp, picks)`. | That button. | The Export menu, which offers the download only while the synthesis and the picks are those. | The session; silent once either changes. |

## The Model view

[`model_ui.py`](../web/ucm_app/model_ui.py) (#313). The view draws; the script mines (`mined`, read by every view) and hands the result over. Its toolbar's notation and height are sticky widgets (`cfg_notation`, `model_svg_height`). The files behind *Prepare PNG…* and *Prepare BPMN…* are built on the click and kept in the session under a key that names what they show (below); *.jucm with scenarios…* is kept by the cached functions of `mining.py`.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `pending_pin` | the open log in this project | See the Dashboards view. | Here, *Pin ▦*. | The Dashboards view. | See the Dashboards view. |
| `goto_view` | a run | The view asked for. | Here, the pointer to the Organisation view and the pin; Next steps; the tutorial. | `views.apply_request`, before the bar. | One run: removed when read. |
| `model_png::<log hash>::<notation>::<heat-map>`, `model_bpmn::<log hash>::<heat-map>` | a log, a notation and a heat-map setting (the key names them) | The PNG or BPMN file prepared, as bytes. | *Prepare PNG…*, *Prepare BPMN…*. | The download button that replaces the prepare button. | The session; another notation or heat-map setting asks for a new one, which arms the button again. |
| `ho_on_model` | an identity scope with its filter | See the Organisation view. | The Organisation view. | Here, the chip above the diagram and the highlight drawn (`mining._render_svg_cached(highlight_pairs=…)`); *Clear* removes it. | See the Organisation view. |

## The Family view

[`family_ui.py`](../web/ucm_app/family_ui.py) (#313), with the family's mining, renderings and report. The attribute pickers and the open tab are sticky widgets (`family_attr1`, `family_attr2`, `family_tab`); the Compare tab's two cells and the cell pickers are widgets of the view.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `family_result` | a log with its filter and the family's settings (`family_fp` names them) | The mined family, its statistics and what it was mined with. | The view's Cells tab, on its button, and once on its own for a project that holds a family (`_family_auto_mine`, set by the script when a project is opened). | The view's tabs; the script's `_dash_family_report` (the session report's Family section). | Dropped on project restore or when another log opens (`_accept_log_bytes`); by the script when the family's base changes (`family_base_fp`: the log, the filter, the mining settings, the replay, the pruning, cost columns and effective calendar), on any view; and by the Cells tab when its own fingerprint, which adds the attributes and their values, is no longer the one kept. Both fingerprints are derived from one record, `family_id.Base` (#337). |
| `family_fp` | the same | The fingerprint of what `family_result` was mined from. | The Cells tab, with `family_result`. | The view; the cached report and renderings, as their key. | Cleared on project restore or log change, or by Cells when settings change. The script keeps it across base changes to explain why re-mining is needed. |
| `family_base_fp` | the session | The fingerprint of what any family of this log would be mined from, the attributes apart. | The script, on every run with a log. | The script. | Replaced on every run. |
| `family_attrs_mined` | the mined family | The attributes it was mined with. | The Cells tab, with `family_result`. | The view, to say so when the pickers have moved on. | Replaced by the next mining. Cleared on project restore. |
| `cfg_family_attrs`, `cfg_family_include_values`, `cfg_family_dedup`, `cfg_family_min_cases`, `cfg_family_max_values`, `cfg_family_bins` | the settings (the first two name a log's attributes and values) | The family's settings, as a project saves them. | The view's widgets; a project being opened (`projects_restore`, so that an immediate re-save keeps them before the view is drawn). | A project being saved; the view. | The session; the first two, with the attribute pickers (`family_attr1`, `family_attr2`, `family_values_*` and their `_keep::` mirrors), are dropped when another log is taken. Saved in a project. |
| `cmp_cell_a`, `cmp_cell_b` | the mined family (they name two of its cells) | The Compare tab's two cells. | The tab's pickers; a project being opened. | The Compare tab. | The session. Saved in a project (`compare_a`, `compare_b`). |
| `family_dedup::<family fp>` | the mined family | *Merge behaviourally identical plug-ins*: a checkbox keyed by the family's fingerprint. | The checkbox; seeded from `_pending_family_dedup`. | The Report and downloads. | The session; a new family has a new key. |
| `_pending_family_dedup` | a project opened | The project's `family_dedup`, waiting for the checkbox above (its key is known only once the family is mined). | `projects_restore`. | The Family view, which seeds the checkbox and removes it. | Removed when read, and when another log is taken (Codex's review of #357, with `cfg_family_dedup`). |
| `family_dl::<family fp>` | the mined family | The model files were asked for (*Prepare…*): they are built only on request. | The button. | The view. | The session; a re-mined family has a new key, so the files are asked for again. |

## The rail

[`rail_ui.py`](../web/ucm_app/rail_ui.py) (#313). The rail's settings are widget keys saved in a project (`cfg_*`, the registry's parameters); what it settles for a run is returned to the script in one record, `Rail`, not kept in the session. Listed here: the keys that are about a log, and the ones that tell a log's first rail from its later ones.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `cfg_cost_cols` | the session (its value names a log's columns) | The cost columns in use. | The rail, on a log's first run (the columns it detects); the columns window; a project being opened. | The rail. | Dropped when another log is taken (`_accept_log_bytes`). Saved in a project. |
| `cost_cols_seeded::<log hash>` | a log | The rail gave this log its detected cost columns. | The rail. | The rail, to do it once. | Dropped for the log that is taken, so that a log opened again is given its columns again. |
| `cfg_resource_choice`, `cfg_resource_custom` | the session (their value names a log's attribute) | The performer attribute. | The columns window; the rail, on a log's first run, when the kept choice is not in the log; a project being opened. | The rail. | The session. Saved in a project. |
| `performer_seeded::<log hash>` | a log | The rail checked the performer choice against this log. | The rail. | The rail, to do it once. | Dropped for the log that is taken. |
| `cfg_split_attr` (and its `_keep::` mirror) | the session (its value names a log's attribute) | The attribute the model is split by (sticky). | The Split window's Apply; a Next steps card; a project being opened. | The script, as `split_attribute`; the Filters window. | Dropped when another log is taken. Saved in a project, as `split_attribute`. |
| `applied_decomp` | the settings | The decomposition in force, as the mining takes it. | The rail; the decomposition window's Apply; a project being opened. | The script, as `decomposition_spec`. | The session. Saved in a project. |

**A choice kept for the session beside a flag kept per log is a pair to check whenever one of them is reset**: the two flags above went on saying "done" for a log whose choice had been cleared by the opening of another.

## The Business calendar and Cost model windows

[`calendar_ui.py`](../web/ucm_app/calendar_ui.py) and [`costmodel_ui.py`](../web/ucm_app/costmodel_ui.py) (#312). Each opening seeds the window's widgets and tables under a new number, so that they start from the draft and not from what an earlier opening left.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `cfg_calendar` (`calwin.KEY`), `cfg_clock` | the settings | The committed calendar; whether durations count working time. | The calendar window's Apply and Remove; the rail's clock switch; a project being opened. | The rail (`clock`, `clock_calendar_json`), the cost model. | The session. Saved in a project. |
| `cfg_cost_model` (`costwin.KEY`) | the settings (its rates may name a log's performers) | The committed cost model. | The cost model window's Apply; a project being opened. | The rail; the filter spec, which prices the events. | The session; dropped, with `cfg_calendar` and `cfg_clock`, when another log is taken after a protected one. Saved in a project. |
| `cfg_currency` | the settings | The currency the costs are shown in. | The cost model window's Apply (from `cm_currency`); the Open window's column step (`_open_post`); a project being opened. | The rail; the cost tables. | The session. Saved in a project. |
| `cm_currency`, `_cm_rows` | the cost model window | The window's currency field, and its rates as rows, seeded from the committed model. | `_cm_seed`; the field. | The window; Apply commits them. | Seeded again at each opening; dropped after a protected log. |
| `_cal_gen`, `_cm_gen` | the session | The number of the window's current seeding. | `_cal_seed`, `_cm_seed`: each opening, and each re-seed inside the window (a preset, holidays added, a file loaded, Suggest). | The window, for its widgets' keys. | The session. |
| `_cal_<table>_in_<n>`, `_cal_<table>_df_<n>`, `_cal_cols_<n>`, `_cm_<table>_df_<n>` | the window's seeding number `n` | The tables the window's editors start from, and what they hold. | The seeding; the editors. | `_cal_current`, `_cm_draft`. | Those of the seeding before are dropped by the next one. **The last ones stay after the window closes, and after another log is opened**: to decide (#315). |
| the windows' drafts (`windows.draft_key("cal", …)`, `("cm", …)`) | the window, while it is open | The draft of the committed value. | The seeding. | The window. | As the tables above. |

## Opening, saving and restoring

[`projects_ui.py`](../web/ucm_app/projects_ui.py), [`projects_log.py`](../web/ucm_app/projects_log.py), [`projects_restore.py`](../web/ucm_app/projects_restore.py) (#314).

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `log_bytes`, `log_name`, `log_kind`, `log_hash` | the open log | The log, and its identity. | `_accept_log_bytes` only. | Everything. | Replaced when another log is taken. That function is also where what described the log before is dropped: the filters and caps, the family, a Filters draft, a pin, the split, the cost columns and the two flags of the rail. |
| `_protected_settings_dropped` | a run | Which of the cost model and the calendar were not carried over from a protected log. | `_accept_log_bytes`. | The script, which says so once. | One run: removed when read. |
| `pending_project` | a run | A project to apply, with its log's bytes. | The Open window; a recent project; the start page's samples. | The script, at the top of the next run, before any widget is drawn. | One run: removed when applied. |
| `project_loaded_id` | an opening | A new identifier for each project opened. | The script, when it applies a project. | The dashboards' restore token (`_stash_pending_dashboards`), so that two projects on one log each write their dashboards. | Replaced by the next project. |
| `_opening` | a run | The Open window has just closed: draw the page as "no log" once, so that the closed window leaves the screen. | `_close_open_window`. | The script; the recent projects' fragment. | One run. |
| `_save_requested` | a run | The Save window is asked for. | The rail's Save… button; a Next steps card; the window itself, to come back after a re-mining. | The script, after the project is gathered. | One run: removed when read. |
| `_save_open` (`constants._SAVE_OPEN`), `_save_open_n` | the session | The Save window is to stay open across runs; the number of its opening (its tutorial box is a new widget each time). | `_save_dialog`. | The script, which opens the window again while it is set. | Removed by Close, by dismissing the window, and by a Next steps card that leaves it. |
| `_export_check_on` | the session | The export check is switched on in the Save window. | Its toggle. | The Save window. | The session. Off by default. |
| `save_export_check` | the Save window | The export check's toggle (a widget), seeded from `_export_check_on` because Streamlit drops it while the window is closed. | The toggle. | Its callback, which copies it to `_export_check_on`. | Dropped by Streamlit when the window closes. |
| `save_name`, `_save_name_keep`, `_save_name_for` | the open log | The name used for every file of the Save window (a widget), the same kept in a plain key while the window is closed, and the `(log hash, log name)` it was set for. | The window. | The window. | The name goes back to the log's own when another log is open (`_save_name_for` differs). |
| `_bundle_check_memo` | a bundle | The export check's last report, with what it was computed on (the bundle's hash, the smallest group, the cost columns, the privacy settings). | `projects_ui`, after a check. | The same, to skip a check already made. | Replaced by the next check. |
| `project_notes` | a project opened | What applying it said (another log than the one it was saved with, a newer schema, dashboards not restored…). | The script, when it applies a project. | The script, which shows them above the views. | Removed when another log is taken, unless a project is in flight. |
| `project_uploader_nonce` | the session | The generation of the Open window's uploaders (`open_upload::<n>`, `open_proj_log::<n>`). | `_accept_log_bytes`, outside a project: a new generation, so that the same file can be uploaded again. | The Open window. | The session. |
| `recent_add`, `recent_clear`, `recent_items` | the browser's *Recent* list | An entry to add, a token asking to clear the list, and the list as the browser last gave it (newest first). | `projects_ui` (a save or an opening queues `recent_add`; *Clear this list* sets `recent_clear`); the recent bridge (`recent_items`). | The recent bridge; the Open window. | The first two until the bridge confirms them; the list is replaced at each answer. |

## The Open window and the column mapping

The Open window ([`projects_ui.py`](../web/ucm_app/projects_ui.py), with the
column step in [`columns_ui.py`](../web/ucm_app/columns_ui.py), #188) and the
column mapping panel of a table (CSV, Excel, Parquet) in the script.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `_open_step` | the window, while it is open | Which step it shows: `"project"`, `"columns"` (a table's mapping) or `"wide"` (the wide-table conversion). | The window; the start page (a table dropped on it). | The window. | Removed by `_close_open_window`, with the two below. |
| `_open_log`, `_open_project` | the window, while it is open | The file chosen and not yet opened: `{"name", "data"}`. | The window; the start page; a recent project. | The window's steps. | As `_open_step`. |
| `open_sample` | the session | The bundled sample picked in the window (a widget). | The picker. | The window. | The session. |
| `_open_post` | a run | Settings the column step chose for the rail (`cfg_cost_cols`, `cfg_currency`, the seeded flag), applied at the top of the next run, before the rail draws them. | The column step's *Open*. | The script. | One run: removed when applied. |
| `_opening_armed` | a run | The timer of the "Opening…" page has fired once. | The fragment `_continue_opening`. | The same. | One run. |
| `_read_fh` | the open log | The hash of the log last read, with progress shown, by `_read_new_log`. | `_read_new_log`. | The script, which reads a newly opened log visibly once. | Replaced by the next log read. |
| `applied_csv_columns` | a table log | The column mapping in force (`csv_columns`: case, activity, timestamp, role, resource, day-first, start, sheet). | *Apply column mapping*; the Open window's column step and a project (`state._seed_csv_state`). | Everything that reads the log. | Dropped when another log is taken, when another sheet is chosen, and when the mapping cannot be mined (with `csv_mapping_error`). Saved in a project, as `csv_columns`. |
| `csv_case`, `csv_activity`, `csv_timestamp`, `csv_role`, `csv_resource`, `csv_start`, `csv_dayfirst`, `csv_sheet` | a table log | The mapping panel's widgets (`constants._CSV_AUTOPICK`). | The widgets; seeded from the columns (`_seed_csv_selectors`) or from an applied mapping (`_seed_csv_state`). | The panel, which builds the candidate mapping from them. | Dropped when another table is taken. |
| `csv_seeded_for_hash` | a table log and its sheet | `"<hash>:<sheet>"`: the panel was seeded for them. | The panel; `_seed_csv_state`. | The panel, to seed once. | Dropped when another log is taken. |
| `csv_mapping_error` | a table log (it names the hash) | Why the applied mapping cannot be mined. | The script, which un-applies the mapping and reruns. | The panel, beside the selectors. | Removed by the next mapping that can be mined. |

## Mining and the replay

The script ([`app.py`](../web/ucm_app/app.py)): the pre-mining screen and the
replay.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `mine_ok_fp` | a log as read (its kind and column mapping, worksheet included), with its filter and split: `gate_ui.screen_fingerprint` | A large log was mined as it is, on the screen's *Mine* button. | That button. | The screen, which does not ask again for the same fingerprint. | The session; another filter or log asks again. |
| `replay_choice` | the screen's identity and the noise threshold (`fp`, `gate_ui.replay_fingerprint`) | `{"fp", "choice"}`: run the replay now (`"go"`) or leave it off (`"drop"`). | The replay estimate's buttons. | The script, which replays or not. | Silent once the fingerprint changes. |
| `auto_metrics_off` | the session | *Skip replay-based metrics for this log* (a widget of the screen): a standing "no" to the replay. | The checkbox; *Run the replay now* clears it. | The script. | The session. |
| `_prune_warm_fp` | a log with its filter and noise threshold | The unpruned replay was run once, with progress, for the infrequent-paths pruning. | The script. | The script, to run it once. | Replaced when the fingerprint changes. |

## The Performance overlay, Rename and Custom decomposition windows

The overlay window is in [`overlay_ui.py`](../web/ucm_app/overlay_ui.py); the
rename window in [`rename_ui.py`](../web/ucm_app/rename_ui.py); the
decomposition window in [`decomp_ui.py`](../web/ucm_app/decomp_ui.py) with
its logic in `decomp.py`.

| Key | About | Holds | Written by | Read by | Lifetime, and what resets it |
| --- | --- | --- | --- | --- | --- |
| `overlay_nodes::<h>`, `overlay_edges::<h>`, `overlay_nodes_applied::<h>`, `overlay_edges_applied::<h>`, `overlay_heatmap::<h>`, `overlay_heat_scope::<h>`, `overlay_replay::<h>` | a log (`h` is its hash) | The overlay applied to that log: the metrics on activities and edges (staged and applied, together), the heat-map, its scale, the replay. | The window's Apply; a project being opened. | The Model view; a project being saved (`overlay_*` parameters). | The session; each log has its own. Saved in a project. |
| `cfg_heat_palette` | the settings | The heat-map's palette (colour-deficiency safe or standard). | The window's Apply; a project being opened. | The Model view; the window. | The session. Saved in a project, as `overlay_heat_palette`. |
| `ovl_heatmap`, `ovl_scope`, `ovl_palette`, `ovl_replay`, `ovl_all_stats`, `ovl_pick::<side>::<group>`, `ovl_order::<side>` | the window, while it is open | The window's widgets and the order of the picks (① drives the heat-map). | `_open_overlay_window`, which seeds them from the applied overlay; the widgets. | The window. | Seeded again at each opening. |
| `rename_map_applied` | a log (it names its activities) | The activity renames in force: `{original: new}`. | The rename window's Apply; a project being opened. | The script, for `filter_spec`; the cost model and authorisation windows, which read names after renaming. | Dropped when another log is taken and on project restore. Saved in a project, in `filter_spec`. |
| `rename_open_id` | the session | The number of the rename window's opening: its editor gets a fresh key each time. | The script, when the window opens. | The window. | The session. |
| `_decomp_revert` | the window, while it is open | The decomposition choice to go back to on Cancel. | `decomp.open_window`. | `_decomp_cancel`. | Removed by Cancel and Apply. |
| `_decomp_choice_last` | the settings | The decomposition chosen before *Custom*, so that choosing Custom and cancelling goes back to it. | The rail, on every run. | `_decomp_choice_changed`. | Replaced on every run. |

