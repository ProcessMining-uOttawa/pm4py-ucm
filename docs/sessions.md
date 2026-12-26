# Sessions & projects — save, share, resume

**Status:** design note, built (0.7.1; `web/sessions/`; in V7 the app's
**Open…** and **Save…** windows, before them the **Project** group in the
rail). It describes the feature as it stands and why it was
shaped this way. The registry (§5), its drift guards (§6) and the maintenance
checklist (§17) are held to the code by `tests/test_sessions_registry.py`.

**Why this design leans hard on structure:** PM4Py-UCM's web app evolves
quickly — new settings, views and widgets land often. A naïve "gather the
current settings into a dict" would rot within a release: every new setting a
contributor forgets to add would silently vanish from saved projects. The
whole design below exists to make persistence **the default, enforced by a
single registry and a CI guard**, so that resuming a session keeps working as
the app grows.

---

## 1. Goals

- **Resume** an analysis later (same machine, same or a re-supplied log)
  without redoing the setup: log, CSV mapping, renaming, filters, performers,
  performance overlays, decomposition, family attributes, dashboards.
- **Share** a configured analysis with a colleague as a single file.
- Serve *resume* and *share* equally (a deliberate project decision).
- **Be maintainable as the app evolves** — adding a setting must not silently
  break resume, and old project files must keep opening in new app versions.

## 2. Non-goals

- **Do not store derived artifacts** (mined UCMs, scenarios, families,
  reports, filtered-log exports). They are a pure function of *config + log*
  and are already cached (`@st.cache_data`, keyed by `_arg_fingerprint`). A
  project stores *inputs*; opening it recomputes outputs. This keeps project
  files tiny and immune to changes in how a model is mined.
- No server-side/cloud project store (Streamlit Community Cloud has no
  persistent server storage). Everything is file-based.
- No execution of code from a project file — project files are **pure data**
  (JSON), never pickle. See §12.

## 3. The core principle: config vs data vs derived

| Tier | Examples | In a project? |
|------|----------|---------------|
| **Config** (the manual effort) | CSV mapping, rename map, filter spec, performers, overlays, decomposition, miner settings, notation, family attrs, dashboards | **stored** |
| **Log** | the XES/CSV bytes | **referenced** (settings file) or **bundled** (project file) |
| **Derived** | UCM, scenarios, family, reports | **never stored** — recomputed |

Resume = *re-apply config + re-attach log*; the caches repopulate.

## 4. Design tenets (how we stay future-proof)

1. **Single source of truth: a Session Parameter Registry.** Every persistable
   setting is declared once (§5). The app's gather and its restore are both
   checked against that list — never two hand-written lists that can drift.
2. **CI drift guard.** Tests fail if the app saves a setting the registry does
   not know, omits one it does, or never restores one (§6). Adding a setting
   *forces* the work to be finished.
3. **Logical ids, not internal keys.** The file stores stable logical ids
   (e.g. `noise_threshold`), decoupled from Streamlit widget keys (which are
   often log-scoped like `flt_arank::<hash>`). Renaming an internal key never
   breaks the file format.
4. **Versioned schema + migrations.** Files carry `schema_version`; a chain of
   tiny migration functions upgrades old files (§10).
5. **Preserve the unknown.** Unrecognised keys are round-tripped by the
   document layer, not dropped (§10).
6. **Graceful degradation.** A setting that no longer applies (e.g. a rename
   for an activity absent from the re-supplied log) is skipped with a note,
   never a crash (§8).
7. **Isolation.** The file format lives in one Streamlit-free package (§13),
   not sprinkled through the app. The app gathers values, calls the package,
   and seeds its own widgets on load.

## 5. The Session Parameter Registry

Each persistable setting is one declarative entry in
`web/sessions/registry.py`:

```python
@dataclass(frozen=True)
class Param:
    id: str               # stable logical id, the file key
    category: str         # "miner" | "transform" | "performers" | "overlay"
                          # | "csv" | "scenarios" | "simulation" | "family"
                          # | "compare" | "view"
    default: Any = None   # value when absent from a file
    widget: str = None    # session key of the widget that edits it
    bind: str = "custom"  # "key" | "sticky" | "slot" | "custom" (§7)
    to_widget: Callable = None    # project value -> widget value (restore)
    from_widget: Callable = None  # widget value -> project value (save)
    widgets: tuple = ()   # other controls feeding a custom parameter
```

Most settings are one widget, so their `Param` says which widget and how a
restore reaches it (issue #174):

```python
Param("family_bins", "family", 4, "cfg_family_bins", "sticky", _int, _int),
```

`bind` follows the widget kinds of §7: `"key"` writes the widget key (a
sidebar widget that passes no `value=`); `"sticky"` writes the `_keep::`
mirror and drops the live key (a main-area widget wrapped in `_sticky`);
`"slot"` writes the one-shot restore slot read by `_rv`, and drops the key
and the mirror (a widget that passes `value=`). `to_widget` may reject a
value (return `None` or raise `ValueError` / `TypeError`), which leaves the
widget at its default: the Simulation mode rejects anything but its two
identifiers, and an empty A/B pick is ignored.

Two Streamlit-free functions carry every bound parameter, on a plain state
mapping: `gather_bound(state, slot)` reads the live key, else the mirror,
else a restore slot not yet consumed, else the default; and
`restore_bound(cfg, state, slot)` writes the way `bind` says. The app's
gather (`_proj_values`) splices `gather_bound` in and adds the **custom**
parameters by hand; `collect(values)` returns the JSON-safe `config` block
and **raises `KeyError`** on an id that is not registered or a registered
id that is missing. Restoring is the app's
`_apply_project_config(cfg, file_hash, csv_columns)`, which calls
`restore_bound` and then seeds the custom parameters.

The custom parameters (`bind="custom"`) are those that need more than one
key: `decomposition` (a dropdown plus Custom fields), the three
`prune_*` (a toggle derived from two thresholds, a percentage on screen),
`resource_attribute` (a choice plus a free-text field), `handover_mined`
(a flag keyed by the log), `cost_columns` (clamped to the log), the five
`overlay_*` (keyed by the log, staged and applied copies), `filter_spec`,
`csv_columns`, and the three Family ones (`family_attrs`,
`family_include_values`, `family_dedup`). They keep their `widget` so the
widget guard (§17) can map their controls.

`param_ids()` lists the ids, `defaults()` gives the `{id: default}`
mapping, and `bound()` the bound parameters.

Example entries — **not a catalogue**; the registry is the list:

- `noise_threshold` (default 0.2), `min_support`, `notation`
  (`"ucm"` | `"bpmn"`), `active_view`.
- `decomposition` — the resolved `applied_decomp` spec (the string `"off"` or
  a sorted list of `[key, value]` pairs), already serialisable. On load the
  dimensions are mapped back to the dropdown choice (auto, a pre-set, or
  Custom with its fields seeded).
- `resource_attribute` — the performers string.
- `overlay_nodes` / `overlay_edges` — the two multiselect lists, stored as the
  user **picked** them. When `overlay_replay` is off the app renders the
  event-based fallbacks instead, but the picks are what gets persisted, so
  turning the replay back on after a resume restores the conserving counts
  rather than silently keeping the fallbacks.
- `overlay_replay` — whether the traversal metrics may replay the log on the
  model (default `True`). The exported script carries it as `OVERLAY_REPLAY`
  and resolves the same fallback at runtime.
- `overlay_heatmap` / `overlay_heatmap_scope` — the heat-map's on/off and its
  scale (`"local"` / `"global"` / `"family"`). A project written before the
  3-way scale carried a boolean `overlay_heatmap_global`, mapped on load.
- `split_attribute` — the case attribute the Model view's model is split
  along (one stub per value, each bound to the model of that value's
  cases), or `null` for one model of the whole log.
- `prune_min_cases` / `prune_min_share` / `prune_drop_cases` — the
  **Infrequent paths** controls: a branch of a mined tree is removed when
  fewer cases than the first walk it, or when its share of its decision
  point is below the second (a fraction: `0.05` is 5%). Both `0` is off.
  The third says what happens to the cases that walked a removed path:
  `false` keeps them in the log, `true` drops them. The exported script
  carries them as `PRUNE_MIN_CASES` / `PRUNE_MIN_SHARE` /
  `PRUNE_DROP_CASES`. See [`infrequent_paths.md`](infrequent_paths.md).
- `cost_columns` / `currency` — the **Costs** section: the log's cost
  columns as chosen (`null` in a project saved before the user touched
  them, which lets the detection run; `[]` is none) and the currency
  label. The exported script carries them as `COST_COLUMNS` / `CURRENCY`.
- `cost_model` — the **Cost model…** window (#175 stage 1): `null`, or
  `CostModel.to_dict()`: `source` (`"log"`, `"model"` or `"both"`),
  `currency`, `role_column`, `resource_column`, `working_hours` (`null` =
  24/7, else `days` 0–6, `start`, `end`, `timezone`) and `rows`, each
  `[kind, name, rate_per_hour, fixed_cost, working_hours, valid_from]`,
  the rate CSV's columns. The filter spec never carries it (the app adds
  it to the spec it computes with, not to the one it saves). A bundle
  with pseudonymised performers carries the model with their pseudonyms.
  The exported script carries it as `COST_MODEL`. Its `hours` is `"24/7"`
  or `"calendar"` (priced on `business_calendar`; a stage-1 model with
  its own `working_hours` and no `hours` reads as `"calendar"`).
- `business_calendar` / `clock` — the **Business calendar…** window and
  the rail's *Durations* switch (#175 stage 2): `null` or
  `BusinessCalendar.to_dict()` (`week` {weekday: [[start, end], …]},
  `holidays` [[first, last, name], …], `timezone`; with calendars per
  role and resource also `shifts` {name: {week, holidays}}, `assign`
  [[role|resource, name, calendar], …], `role_column`, `resource_column`;
  `process_holidays` only when false), and `"wall"` or `"working"`. The exported script carries them as `BUSINESS_CALENDAR` /
  `CLOCK`.
- `permissions` — the **Authorisation…** window (#349): `null`, or
  `Permissions.to_dict()`: `{"rows": [[activity, kind, name, permitted],
  …], "checked": [activity, …]}` with `kind` `"role"` or `"resource"`
  and `permitted` the row's box; `checked` lists every activity of the
  table, and stays when its last row goes. A project written before
  these (rows of three, no `checked`) loads with every row permitted and
  its rows' activities checked. A bundle with pseudonymised performers
  carries them with their pseudonyms, leaves out the rows that name
  someone the protected log does not hold (counted with the rates in the
  Save window), keeps their activities checked and records the count as
  `left_out`. The exported script carries them as `PERMISSIONS`. See
  [`metrics.md` §12](metrics.md).
- `target` / `dependencies` — what an estimate of the MCP server needs and
  the log does not say ([`mcp_server.md`](mcp_server.md) §5): `null`, or
  `{"hours": …, "final_activities": […]}` and `{"confirmed_by": …, "rows":
  [[activity, [what it waits for], hours or null], …]}`. No control of the
  app edits them: it carries them from the project it opened to the one it
  saves, and forgets them with the log. A bundle with pseudonyms keeps
  that they were confirmed, and not by whom.
- `route_rules` — the routes that a redesign must keep, may keep or must
  never allow ([`mcp_server.md`](mcp_server.md) §5): `null`, or `{"rules":
  [{"name": …, "status": "required", "permitted" or "forbidden",
  "activities": […], "others": …, "without_before": […], "reason": …,
  "decided_by": …, "date": …}]}`. Carried like the two above. A bundle with
  pseudonyms drops the reasons and who decided.
- `privacy_min_group` — the export check's smallest group (5): values and
  variants shared by fewer cases are flagged in **Save…**
  ([`privacy.md`](privacy.md)). Not a filter: it changes no result.
- `handover_mined` / `handover_colour` / `handover_min_count` — the
  **Organisation** view's hand-over network (the Model view's section before
  V7): whether the network was
  mined in the session (a resumed project with `true` mines it again
  without a click), what its edges are coloured by (`"count"`, `"delay"`
  or `"cost"`; a project saved by the earlier boolean `handover_heatmap`
  is still read, `true` meaning `"delay"`) and the "show hand-offs
  from" threshold. The two picture settings are sticky main-area widgets
  (§7), restored through their mirrors. The exported script carries them
  as `HANDOVER_MINED` / `HANDOVER_HEATMAP` / `HANDOVER_MIN_COUNT` and
  reproduces the picture in `run_handover`; a dashboard's pinned network
  is the whole network, since the threshold is a reading aid of the
  picture, not a property of the network.
- `csv_columns` — the column mapping of a table log (CSV, Excel or Parquet:
  case, activity, timestamp, role, resource, and an optional tail: a sixth
  day-first flag, a seventh naming the start-timestamp column, in which
  case the sixth is always present, and an eighth naming the worksheet of
  an Excel workbook with several sheets, in which case the sixth and
  seventh are always present; older projects saved five, six or seven). It
  is also recorded on the log reference (§9).
- `filter_spec` — the **semantic** filter spec, a list of `[key, value]`
  pairs (`activity_ranks`, `exclude_activities`, `attr_expr`, `duration_pct`,
  `variant_ranks`, `variant_cap`, `activity_cap`, `time_from`, `time_to`,
  `time_mode`, `rename_map`). Storing the semantic spec (not raw widget
  positions) is robust; `_apply_filter_spec_to_state` restores it — since
  V7 (#190) into the *Filter the log…* window's committed filters
  (`flt_committed`, a plain session dict, through `filterwin.coerce`), the
  rename map and the two caps. Note `rename_map` lives here. `time_mode` is
  one of `pm4py_ucm.util.timing.TIME_MODES`: `traces_contained`,
  `traces_intersecting` (the default), and since #190 `case_started`,
  `case_completed` and `events` (trim); an unknown value falls back to the
  default.

  `variant_cap` and `activity_cap` are V6's two **one-click reductions** from
  the cost screen, and both follow one rule: *a one-click reduction records
  what it selected, and never lives in a widget.* `variant_cap` is `(lo, hi,
  base_spec)` — the **cases** that variants `lo…hi` selected on the log
  filtered by `base_spec`, the spec in force when it was clicked.
  `activity_cap` is a tuple of activity **names**.

  Neither is stored as a rank range, for two independent reasons that each
  caused a bug. A rank range is relative to a population, and any other filter
  moves that population — re-reading "the top 2,000 variants" after an
  activity reduction selected every remaining variant, restoring the cases it
  had dropped. And Streamlit owns widget state and may discard it on a rerun
  that changes nothing — answering the replay prompt was enough to reset the
  activity slider to its full range, restoring the whole alphabet. Session
  entries the app owns are immune to the second; naming the selection is
  immune to the first.

  `attr_expr` is a ƒ-language predicate string (the same grammar as a custom
  dashboard metric) that keeps the cases it evaluates true for — e.g.
  `attr("Channel") == "Web" and duration() > 5`.
- `family_attrs`, `family_min_cases`, `family_max_values`, `family_bins`,
  `family_include_values`, `family_dedup` — the Family view. Restoring
  `family_attrs` also flags a one-shot auto-mine, because that view mines
  only on a button click and Compare reads the mined family.
- `scenario_strategy` (`variant` | `data-driven`), `scenario_group_name`,
  `scenario_max_loop_iterations`, `scenario_decision_tree_max_depth` — the
  four synthesis controls, so a saved run reproduces the same variants and
  `.jucm`.
- `simulation_mode`, `simulation_scenarios` (the Coverage multiselect),
  `simulation_a` / `simulation_b` (Compare mode) — the Scenarios view's
  highlight, so a resumed project comes back showing what it showed.
  Two rules apply and both were learned the hard way. The **mode is an
  identifier** (`"coverage"` / `"compare"`), never the radio's words — the
  labels come from `_SIM_MODES` through `format_func`, exactly as `active_view`
  does; a label in a file breaks the day the wording changes. And the
  scenarios are stored **by name, not by index**, because a re-mine can rename
  or drop one: the A/B selectboxes clamp an unknown name to their default and
  the Coverage picks are filtered, so a stale selection degrades instead of
  silently highlighting a different scenario. All four are main-area widgets
  in a view that is usually *not* the active one on load, so they are
  `bind="sticky"`: saved from, and restored into, the `_keep::` mirror (§7).
- `compare_a` / `compare_b` — the two selected family members (Process A /
  Process B), stored by cell label. These reference *family cells*, so they
  only mean anything once the family is re-mined; they are applied
  best-effort after family mining, and a cell that no longer exists falls
  back to the default (§8).

**Dashboards are not a registry entry.** They live in the browser island's
`localStorage`, not in `st.session_state`, so they travel in their own
top-level `dashboards` block through the bridge of §11.

**Adding a setting later = add one `Param`, gather it, restore it.** That is
the whole maintenance cost (§17), and §6 makes forgetting a step a test
failure.

## 6. CI drift guard

Adding a setting without finishing the job turns CI red, so the contributor
decides consciously. This is the single most important line of defence
against drift. `collect()` enforces it at run time (an unknown or missing id
raises), and three static guards in `tests/test_sessions_registry.py` keep
both *directions* honest by parsing the deployed app without running it:

* the **save** side — the app's `_proj_values` gather dict must splice in
  `gather_bound` and hold exactly the custom ids by hand (a bound id gathered
  twice fails too);
* the **restore** side — `_apply_project_config` must call `restore_bound`,
  and every custom id must be referenced there, so a Param can't be saved
  yet silently never restored;
* the **filter sub-keys** — the reverse-map `_apply_filter_spec_to_state` must
  restore every key the transform `_apply_log_filters` reads (these live *inside*
  `filter_spec`, so the registry guard alone would miss a new one — e.g. the
  cycle-time `duration_pct` band).

The same file spells out one value per id (`FULL_VALUES`), so a change to the
persisted set is a conscious edit there too;
`tests/test_registry_binding.py` restores and gathers that full project
through the generic path and back through a file; and
`tests/test_release_consistency.py` fails when this document or
[`code_export.md`](code_export.md) names a parameter that has been removed.

The design proposed a different guard — scan every keyed widget and require
it to be registered or on an ignore-list. What was built checks the gather
and the restore instead: there is no ignore-list, and a widget that is never
gathered is simply not persisted.

## 7. Stable widget keys and sticky widgets

A widget's state can only be seeded on load if it has a stable `key=`, so
every persisted widget has one (`cfg_noise`, `cfg_notation`,
`cfg_decomp_preset`, …; log-scoped ones embed the file hash, e.g.
`overlay_nodes::<hash>`).

Two Streamlit behaviours shape how values are read and seeded:

- **Main-area widgets lose their state when their view is not rendered.**
  The Family, Compare and Simulation controls therefore keep a durable
  `_keep::<key>` mirror (`_sticky`). The gather reads it when the live key
  is gone — the Save UI is in the sidebar and runs on every view — and a
  restore writes it (and drops any live key), because the raw widget key
  would be discarded before the view is ever opened. For a bound parameter
  that is `bind="sticky"` (§5); custom code uses `_sticky_get` and
  `_sticky_seed`.
- **A widget that passes `value=` / `index=` cannot also have its key
  pre-set.** Those restore through a one-shot slot (`_project_restore`, read
  with `_rv`), consumed the first time the widget renders: `bind="slot"`.
  The restore also drops the key and any mirror left by an earlier project,
  which would otherwise win over the slot, and a save made before the
  widget renders reads the slot.

## 8. Load / resume flow (rehydration)

Streamlit renders top-to-bottom, so a widget's value must be in
`st.session_state` **before** it instantiates. The app defers the work to the
top of the next run:

1. **Load** (`sessions.load(bytes)`, which tells a bundle from a settings
   file by the zip magic) parses and migrates the file and stores it as
   `st.session_state["pending_project"]`, then reruns.
2. At the **top** of the run, a pending project that has its log — a bundle's
   own, or a bundled sample named by the file — attaches it, runs
   `_apply_project_config`, queues the dashboards for the bridge (§11), and
   reruns once more so widgets render pre-filled.
3. **Log matching.** A settings-only project for an uploaded log waits: the
   app asks for the log and applies the project once one is loaded. If its
   hash differs from the recorded `sha256` the project is applied anyway,
   with a note. Activity-name-scoped settings (rename, exclude) degrade
   gracefully — renaming uses `get(name, name)`, filters intersect with what
   exists.

Anything only partially applied is reported as a note under **Resume a saved
project**. Loading a different log afterwards retires the resumed project
(its notes and the uploader's selection).

**Opening a project replaces the one before.** Every setting the new file
leaves out, or sets to `null`, goes back to its default: the bound
parameters (`sessions.restore_bound` clears their keys), the filters, the
renames and the one-click reductions, the overlay picks, the family
attributes and their value selection, and the hand-over flag. Before the
PR #251 follow-up these were skipped, so a project without a cost model
opened after one with a model kept that model, and the next Save wrote it
back. `cost_columns` keeps its two meanings: `null` runs the detection
again, `[]` is an explicit "none". The family value selection is also
seeded where Save reads it (`cfg_family_include_values`, and the umbrella
option `cfg_family_dedup`), so saving before the Family view is opened
keeps them; a test lists every value Save reads straight from the session
and checks the restore sets it. Each open action gets its own
`project_loaded_id`, which the dashboards' restore token is built from
(§11): two projects on the same log used to share one token, and the
browser bridge skipped the second one's dashboards as already written. `tests/test_v7_projects.py` opens two
projects in a row in the real app and reads what Save would write.

## 9. File formats & schema

Two artifacts, one schema:

- **Settings file** — `<name>.ucmproj.json`. Small, email-able,
  privacy-preserving (no data).
- **Project bundle** — `<name>.ucmproj.zip` = `project.json` +
  `log/<original file name>`. Self-contained, one-click resume/share. The log
  is stored as the **original bytes** (XES, CSV, Excel, Parquet or a zipped
  XES, with `log.kind` recording which — a zipped or gzipped table is
  unwrapped on upload, so the bundle holds the table itself); the zip's own
  DEFLATE does the compression, so there is no separate gzip step.

`project.json` (the version 1 layout, as the V6 app wrote it; V7 writes
`schema_version` 2 and refuses version 1, see §10; a V7 file may also hold
a top-level `tutorial` string, the learner's progress, when the Save…
window's box was ticked):

```jsonc
{
  "format": "pm4py-ucm-project",
  "schema_version": 1,
  "app_version": "0.9.0",          // informational; never used to gate loading
  "created_utc": "",               // reserved; the app leaves it empty
  "log": {
    "source": "sample" | "upload",
    "name": "ClaimsPaymentLog.xes",
    "kind": "xes" | "csv" | "xlsx" | "parquet" | "zip",
    "sha256": "…",                  // matches the app's file_hash
    "csv_columns": ["case", "activity", "timestamp", "role", "resource"]
  },
  "config": { /* registry id -> JSON value; unknown ids preserved */ },
  "dashboards": { /* {"version", "registry"} — see §11; omitted if none */ }
}
```

`log.source` says whether the log is one of the app's bundled samples (which
a settings file can then re-attach by name) or an upload. A log is saved as
a sample only when it has a sample's name **and** its bytes: an upload that
happens to be called `RefundProcess.csv` stays an upload, or a settings-only
resume would attach the bundled sample instead of asking for the user's
file. `sha256` lets a settings file recognise the right log.

## 10. Versioning, migration & compatibility

- **`schema_version`** is an integer bumped only on a breaking change to the
  on-disk shape. Loading runs an ordered chain of migration functions
  (`pm4py_ucm/project/migrate.py`, `{from_version: fn}`) up to the current
  version; each is a tiny pure function. **Since 0.10.0 (web app V7,
  #196) the schema is at version 2 and version 1 — every V6 project — is
  refused** with a message (`schema.UNSUPPORTED`) instead of migrated: V7
  regroups settings while it is rebuilt, and the maintainer chose not to
  carry V6 projects across. A file
  from a *newer* schema still loads (its unknown keys are preserved);
  `ProjectDoc.from_newer_app` is then true and the app says so in its load
  notes, since settings it does not know were not applied.
- **Additive changes need no migration.** A new id falls back to its default
  in an old file. The one renamed setting, `overlay_heatmap_global` →
  `overlay_heatmap_scope`, is read by `_apply_project_config` when the new id
  is absent, rather than by a schema migration.
- **Never gate on `app_version`.** It is informational (and useful in bug
  reports). Compatibility is governed by `schema_version` + graceful
  degradation, so any app version opens any project it understands.
- **Forward compatibility by preservation.** `ProjectDoc` keeps unknown
  top-level keys (in `extra`) and unknown `config` keys, and writes them back
  when the same document is serialised again. This holds for the document
  layer (`loads` → `dumps`); the app's **Save** builds a fresh document from
  the live session, so it does not carry forward keys from a file loaded
  earlier that this app version does not know.
- **Backward compatibility by defaults.** Missing keys fall back to the
  widget default, which matches the registry default.
- The dashboards block is versioned on its own (`BRIDGE_VERSION`), and
  `unwrap_registry` also accepts a bare registry without the envelope.

## 11. Dashboards — the bridge

Dashboards live in the browser island and persist to `localStorage`; the
ordinary Python↔island embedding is one-way (Python → island). To include
dashboards in a project there is a **small, versioned bridge**, reusing the
existing dashboard-spec contract so the app and the export can't drift. If
the bridge is unavailable the project simply omits dashboards, which remain
saveable via their own HTML/session-report export.

The bridge is `web/dashboards_bridge/` — a *declared* Streamlit component
(one hand-written static `frontend/index.html`, no build step, no new
dependency). Because it is served from the app's own origin it
shares the island's `localStorage`, so it reads the island's registry
(`pm4py-ucm:dash:{file_hash}:set`) straight back to Python on **save**, and
writes a resumed project's registry there on **load** (idempotently, once per
restore token). The versioned envelope — `{"version", "registry"}` — lives in
`web/sessions/dashboards.py` (`wrap_registry` / `unwrap_registry`, Streamlit-
free and unit-tested). The component renders invisibly in the **main** area
(not the sidebar, which unmounts when collapsed) so save-capture and
restore-write are always live. One wrinkle it handles: Streamlit keeps an
unchanged island iframe across reruns, so after a same-log restore the app
bumps a *restore generation* appended to the island HTML, forcing a single
reload so the on-screen dashboards refresh without the user navigating away.
Edits made in the island do not trigger a Streamlit rerun on their own, so
the Project group has a **Refresh dashboards from browser** button and says
how many dashboards and widgets the save will carry.

## 12. Security & privacy

- **Data, not code.** Project files are JSON (and the log bytes in a
  bundle). Never pickle, never `eval`. Loading checks the `format` marker and
  the presence of a `log` section, and ignores anything it doesn't recognise.
- **Bundle limits.** `read_bundle` rejects a non-zip, a zip without
  `project.json` or without a log under `log/`, a member path that escapes
  the archive (zip-slip), a `project.json` over 32 MiB and an embedded log
  that would inflate past 2 GiB. The log then goes through the same loader as
  an upload.
- **Sharing hygiene.** A settings file carries *no* event data — the
  recommended way to share when the log is sensitive. The bundle *does* carry
  the log, and the Save button's help says so plainly so a user doesn't hand
  off data by accident.

## 13. Module layout

All of it lives in `web/sessions/` — beside the app rather than in the
published library, and with no Streamlit import, so it is testable headless.
`schema.py` and `migrate.py` now come from the library's `pm4py_ucm/project/`,
which the MCP server uses too, and are re-exported here:

- `registry.py` — the `Param` list (the source of truth), `collect`,
  `param_ids`, `defaults`.
- `schema.py` — `ProjectDoc`, `LogRef`, `ProjectError`, `SCHEMA_VERSION`,
  `FORMAT`.
- `io.py` — `dumps`, `loads`, `save_settings`, `save_bundle`, `load`.
- `bundle.py` — the zip container and its safety checks.
- `migrate.py` — the migration chain.
- `dashboards.py` — the versioned envelope for the dashboards block.
- `codegen.py` — the Python exporter ([`code_export.md`](code_export.md)).

The app holds what is necessarily Streamlit's: gathering widget values,
seeding them on load, and the UI.

## 14. Testing strategy (this feature must be tested to stay alive)

- **Round-trip** (`tests/test_sessions.py`): a document survives `dumps` →
  `loads` and a bundle survives `save_bundle` → `load`, unknown keys
  included; a full gather survives `collect` → project file → `loads`.
- **Drift guards (§6):** the gather, the restore and the filter sub-keys.
- **Sticky restore:** a value saved from, or restored before, a view that is
  not open survives (family settings, simulation selection), and a restored
  scenario that no longer exists is dropped.
- **Bundle safety:** non-zip, missing `project.json` and zip-slip inputs are
  rejected.
- **Compatibility:** a file with a future `schema_version` still loads; the
  dashboards envelope is tolerant of a bare registry.

There is no stored fixture per historical `schema_version` yet, because
there has only been one.

## 15. UX surface

Saving is the **Save…** window (V7, #189), beside **Open…** in the rail.
One name (the log's until changed) names every file:

- **Settings only** → `<name>.ucmproj.json`.
- **Bundle (log inside)** → `<name>.ucmproj.zip`, the one to share; it ships
  the data. *Pseudonymise cases, people and chosen attributes first*
  ships the pseudonymised log instead (#186, [`privacy.md`](privacy.md)).
- **Python pipeline** — see [`code_export.md`](code_export.md).
- **Data**: the filtered event log (the log the model was mined from) as XES
  or CSV, built on request. Model files stay in the Model view's Export menu.

The bundle is built only while the window is open (it used to be rebuilt on
every rerun). The project's settings are still gathered on every run, at the
end of the rail, which is where the window is drawn.

Loading is the **Open…** window (V7, #188), at the top of the rail and on
the empty page: one drop zone takes a log or either project file and tells
them apart (a zip is a project bundle when it holds `project.json`). A
bundle opens with its log. A settings file names the log it was saved on, so
the window then offers the bundled sample or the open log when either is
that file (matched by fingerprint), or asks for the log; a different file is
accepted with a warning. Anything only partially applied is listed at the
top of the page.

A table (CSV, Excel, Parquet) continues in the same window with a **column
step**: one dropdown per role (case id, activity, timestamp, start, role,
resource) and a list of cost columns (*summed per event*), so the step
stays the same size however many attribute columns a file has; every other
column stays an attribute. A preview names each column's role in its
header. Then date order, currency, and a check before opening (cases,
events, activities, late starts, missing performers). Its result is the same
`csv_columns` mapping a project stores, plus the cost columns and currency.

**Recent in this browser** lists the last eight projects saved or opened
here (`web/recent_bridge`, `localStorage` key `pm4py-ucm:recent:v1`): their
settings file only, never a log, and never sent to the server except when
reopened. One whose log is a bundled sample with the saved fingerprint
reopens in one click; otherwise the window asks for the log.

## 16. What is not built

- **Browser auto-save** of the config to `localStorage`, so a refresh would
  restore the last session without a file. It could never include the log
  (`localStorage` is limited to about 5 MB).
- **Shareable project links** with data. Out of scope until there is
  persistent server storage.

## 17. Maintenance checklist — "I added a setting, now what?"

Two tests make the first step of this list impossible to forget
([`test_session_param_drift.py`](../tests/test_session_param_drift.py)):
the **widget guard** scans the app for every `key="cfg_…"` widget,
`_sticky("…")` key and `_…_flag(` session flag and fails unless it is in
`registry.WIDGET_PARAMS` (mapped to its parameter) or in
`registry.NOT_PERSISTED` (with a reason); the **restore guard** runs
`_apply_project_config` on a project that sets every parameter and fails
for any parameter that leaves no trace in session state. Together with
the gather and code-export guards (§6) they close the loop: a new widget
must name its parameter, the parameter must be gathered, restored and
exported. Use a `cfg_` key (or `_sticky`) for every settings control, or
the first guard cannot see it.

For a setting edited by one widget — the usual case:

1. Give the widget a stable `key=` (and wrap it in `_sticky` if it is a
   main-area widget of a view that is not always rendered — §7).
2. Add one `Param` to `web/sessions/registry.py` naming that key and its
   `bind` (`"key"`, `"sticky"` or `"slot"`, §5), with `to_widget` /
   `from_widget` if the widget shows something other than the stored value,
   and its `export`: `Export(...)` (section, literal, comment) writes its
   constant into the exported script's CONFIG block, `NotExported("why")`
   leaves it out (#204). The generic gather, restore and CONFIG block now
   carry it; there is no app code to write. The only line left is the one
   in the exported pipeline that *uses* the constant
   (`web/sessions/codegen.py`, [`code_export.md`](code_export.md)): the
   export guard fails until something does.
3. Add a value for it to `FULL_VALUES` in `tests/test_sessions_registry.py`,
   and run the tests — the drift guards tell you if you missed a step.

A setting that needs more than one key is `bind="custom"` (keep its
`widget` for the guard): gather it in the app's `_proj_values` dict and
restore it in `_apply_project_config` by hand. A new key *inside*
`filter_spec` goes in `filterwin.coerce` (which the restore calls) and in
the window, and needs no `Param`.

A setting that should *not* persist needs nothing: leave it out of the
registry and the gather.

That is the entire recurring cost. Everything else — files, migrations,
sharing, dashboards — keeps working unchanged.

## 18. Questions settled during the build

- **Filter widgets on load:** only the semantic `filter_spec` is stored, and
  the filters are restored from it — one source of truth (since #190 the
  window's draft is seeded from the restored, committed filters).
- **Bundle log format:** the original bytes are preserved and `log.kind`
  records the format; nothing is re-emitted as XES.
- **Compare cells:** stored by label; a label that no longer exists falls
  back to the default cell.
