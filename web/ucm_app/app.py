"""PM4Py-UCM web front-end — **V7** (in development on the ``next`` branch).

V7 is the redesign tracked in issue #195: modal windows for the rich,
rarely-changed settings, a grouped view bar, an Organisation view, a merged
Family view and a "Next steps" guide. It starts as V6's behaviour, moved into
the ``ucm_app`` package so that the redesign issues can work on separate
modules instead of one 9,000-line script (#196):

* ``app.py`` (this file) — the UI script: sidebar, views, project gather and
  restore. Run through ``web/streamlit_app_v7.py``, which re-executes it on
  every Streamlit rerun.
* ``constants`` — bundled samples, column auto-pick rules, table kinds.
* ``logio`` — reading logs: samples, zips, CSV / Excel / Parquet, mapping.
* ``tables`` — a mapped table turned into a pm4py event log.
* ``logdata`` — the loaded log as a DataFrame, screening, pre-mining filters
  and log exports.
* ``mining`` — the cached miner, pruning, hand-over, splits and renders.
* ``state`` — session-state helpers (restore slots, sticky widgets).
* ``windows`` — the shared draft / apply pattern for modal windows.
* ``ui`` — small rendering helpers (the iframe seam).

Everything else about the views is described in V6's docstring
(``web/streamlit_app_v6.py``), which stays on this branch as the frozen
reference until V7 replaces it.

Run locally:

    streamlit run web/streamlit_app_v7.py
"""
from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import html
import io
import json as _json
import os
import re
import tempfile
import time
import traceback
import uuid
import warnings
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import pandas as pd
import secrets
import streamlit as st

# Make the in-repo package win over any environment-installed copy.
# The main-file shim launches this app with ``sys.path[0]`` set to the
# ``web/`` directory, so a bare ``import pm4py_ucm`` would resolve to a
# site-packages install. On Streamlit Cloud the app *code* is pulled on
# every push but the virtualenv is only rebuilt when requirements
# change, so that install can lag the checkout by several releases
# (missing new APIs / metrics). Prepending the repo root guarantees the
# app always imports the current checkout's ``pm4py_ucm``.
import sys as _sys
_REPO_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)

import pm4py
import pm4py_ucm
from pm4py_ucm.util import privacy as _privacy_lib
from pm4py_ucm.algo import complexity as _complexity
from pm4py_ucm.algo.discovery.scenarios import reports as _reports
from pm4py_ucm.algo.discovery.scenarios import synthesis as _scenarios
from pm4py_ucm.algo.discovery.variants import clustering as _clustering_mod
from pm4py_ucm.visualization.ucm import visualizer as _visualizer
from pm4py_ucm.visualization.ucm import stacked as _stacked
from pm4py_ucm.visualization.ucm import dot as _dotmod
from pm4py_ucm.visualization.ucm import svg as _svgmod

# (Pillow's pixel limit for large composites is raised in one place,
# ucm_app/mining.py, which every module that draws one imports.)

# V7: helpers moved out of the script (#196).
from ucm_app import assets as _assets
from ucm_app import views as _views
from ucm_app import windows as _win
from ucm_app import decomp as _decomp
from ucm_app import filterwin as _fw
from ucm_app import filterwin_ui as _filterui
from ucm_app import guide as _guide
from ucm_app import inputs as _inputs
from ucm_app import guide_ui as _guideui
from ucm_app import dashboards_ui as _dashui
from ucm_app import organisation_ui as _orgui
from ucm_app import quality_ui as _dqui
from ucm_app.projects_ui import (  # noqa: F401
    _close_open_window,
    _open_dialog,
    _read_new_log,
    _run_dashboards_bridge,
    _run_recent_bridge,
    _sample_paths,
    _save_dialog,
)
from ucm_app.projects_restore import (  # noqa: F401
    _NEWER_PROJECT_NOTE,
    _apply_filter_spec_to_state,
    _apply_project_config,
    _stash_pending_dashboards,
)
from ucm_app.projects_log import (  # noqa: F401
    _accept_log_bytes,
    _log_fingerprint,
    _normalise_log,
    _sample_fingerprint,
)
from ucm_app import family_id as _famid
from ucm_app.logdata import _detect_family_attributes  # noqa: F401,E402
from ucm_app import rail_ui as _railui
from ucm_app.calendar_ui import (  # noqa: F401
    _calwin_describe,
    _open_calendar_window,
)
from ucm_app.costmodel_ui import (  # noqa: F401
    _active_cost_model,
    _cm_effective_columns,
    _cm_in_spec,
    _cm_inventory,
    _open_cost_model_window,
)
from ucm_app.authorisation_ui import (  # noqa: F401
    _open_authorisation_window,
)
from ucm_app.columns_ui import (  # noqa: F401
    _RES_CUSTOM_DEFAULT,
    _RES_OPTS,
    _column_mapper,
    _go_wide,
    _md_text,
    _open_columns_window,
    _sample_has_layout,
    _wide_mapper,
)
from ucm_app.split_ui import (  # noqa: F401
    _SPLIT_WINDOW,
    _split_dialog,
)
from ucm_app.rename_ui import (  # noqa: F401
    _rename_dialog,
)
from ucm_app.decomp_ui import (  # noqa: F401
    _decomp_choice_changed,
    _decomp_edit,
    _decomp_ops_reset,
    _decomp_window,
)
from ucm_app.overlay_ui import (  # noqa: F401
    _HEAT_SCOPES,
    _open_overlay_window,
)
from ucm_app import family_ui as _famui
from ucm_app.family_ui import (  # noqa: F401
    _build_family_report,
)
from ucm_app import model_ui as _modelui
from ucm_app import handover_model as _homodel
from ucm_app.ui import (  # noqa: F401
    _HEAT_PALETTE_LABELS,
    _HEAT_PALETTE_WORDS,
    _heat_palette_now,
    _heat_colour_words,
)
from ucm_app import scenarios_ui as _scnui
from ucm_app.ui import (  # noqa: F401
    _ProgressUI,
    _AB_PICK_CSS,
)
from ucm_app import wide as _wide
from ucm_app import tips as _tips
from ucm_app import tutorial as _tut
from ucm_app import tutorial_ui as _tutui
from ucm_app import costwin as _costwin
from ucm_app import calwin as _calwin
from ucm_app import compare as _compare
from pm4py_ucm.util.wide import (  # noqa: E402
    layout_missing_columns as _wide_missing,
    milestone_activity as _wide_activity,
)
from ucm_app.ui import (  # noqa: F401
    _fmt_cost_v,
    _fmt_duration_s,
    _image,
    _svg_viewer,
    _embed_html,
)
from ucm_app.hosting import (  # noqa: F401
    _CACHE_TTL,
    _CACHE_TTL_MINUTES,
    _running_on_streamlit_cloud,
    _upload_privacy_note,
)
from ucm_app.constants import (  # noqa: F401
    _BRIDGES_INLINE,
    _RES_BUILTIN,
    _RES_OTHER,
    _SAVE_OPEN,
    _CSV_AUTOPICK,
    _DISPLAY_WIDTH_PX,
    _LOGO_PATH,
    _LOG_SUFFIXES,
    _NONE_OPT,
    _SAMPLE_DESCRIPTIONS,
    _SAMPLE_FEATURES,
    _SAMPLES_DIR,
    _WEB_DIR,
    _SIM_MODES,
    _STABLE_APP_URL,
    _TABLE_KINDS,
    _performer_for_log,
    _performer_in_log,
    _prerelease_kind,
)
from ucm_app.logio import (  # noqa: F401
    _arg_fingerprint,
    _autopick_column,
    _csv_dayfirst_ambiguous,
    _csv_late_starts,
    _csv_mapping_problem,
    _csv_mapping_tuple,
    _csv_sheet,
    _csv_start_caption,
    _csv_start_col,
    _excel_sheets,
    _html_escape_min,
    _list_samples,
    _read_table_bytes,
    _safe_download_name,
    _seed_csv_selectors,
    _table_columns,
    _table_kind_of,
    _zip_table_member,
)
from ucm_app.state import (  # noqa: F401
    _rv,
    _seed_choice,
    _seed_csv_state,
    _sticky,
    _sticky_get,
    _sticky_save,
    _sticky_seed,
)
from ucm_app.mining import (  # noqa: F401
    _family_prune_summary,
    _SPLIT_MAX_VALUES,
    _bpmn_cached,
    _cost_by_performer,
    _cost_column_options,
    _cost_params,
    _family_bpmn_zip,
    _fit_note,
    _handover_flag,
    _handover_net_for_dashboard,
    _handover_network,
    _performer_profile,
    _handover_svg_for_dashboard,
    _mine,
    _mine_split,
    _model_tree,
    _parse_table,
    _pin_target_picker,
    _prune_arg,
    _prune_note,
    _prune_spec,
    _prune_summary,
    _pruned_tree,
    _render_cached,
    _render_svg_cached,
    _split_attributes,
    _split_suggestions,
    _wants_traversal,
    _without_traversal,
    _without_cases,
)
from ucm_app.tables import (  # noqa: F401
    _TABLE_LABELS,
)
from ucm_app.logdata import _export_check  # noqa: E402
from ucm_app.logdata import (  # noqa: F401
    _activity_names,
    _as_hashable,
    _activity_counts,
    _case_attribute_info,
    _endpoint_counts,
    _trace_length_stats,
    _repeat_stats,
    _guide_log_facts,
    _tutorial_log_facts,
    _privacy_mapping,
    _privacy_columns,
    _case_start_histogram,
    _duration_percentiles,
    _filter_counts,
    _filter_summary,
    _filtered_log_df,
    _filtered_log_export,
    _load_log_df,
    _performer_candidates,
    _log_filter_options,
    _log_is_interval,
    _parse_rename_upload,
    _ranked_activities,
    _replay_estimate,
    _screen_log,
    _screen_split,
    _replay_estimate_split,
    _variant_filter_options,
    _variant_log_export,
)


# (ui — moved to ucm_app/ui.py)

# (constants — moved to ucm_app/constants.py)

# (logio — moved to ucm_app/logio.py)

# (mining — moved to ucm_app/mining.py)

# ---------------------------------------------------------------------------
# Scenario synthesis (cached)
# ---------------------------------------------------------------------------

# (tables — moved to ucm_app/tables.py)


# ---------------------------------------------------------------------------
# Model families (cached)
# ---------------------------------------------------------------------------

# (logdata — moved to ucm_app/logdata.py)

# (dashboards_ui — moved to ucm_app/dashboards_ui.py)


def _view_heat_args():
    """The heat-map render kwargs (``heatmap`` / ``node_metric`` /
    ``edge_metric`` / ``heat_scope``) from the current sidebar overlay state,
    for the Family and Compare render helpers. Reads the sidebar globals
    defensively so it is safe before they are assigned."""
    g = globals()
    nodes = g.get("overlay_nodes") or ()
    edges = g.get("overlay_edges") or ()
    return dict(
        heatmap=bool(g.get("overlay_heatmap")),
        node_metric=nodes[0] if nodes else None,
        edge_metric=edges[0] if edges else None,
        heat_scope=g.get("overlay_heat_scope", "local"),
    )


def _model_heat_kwargs():
    """Heat-map kwargs for a *single-model* SVG render (``model_to_svg`` via
    :func:`_render_svg_cached`), from the sidebar overlay state. Shared by the
    Model view and the Dashboards pinned-model widget so a pinned model renders
    with the same heat-map as the Model view (the perf sub-lines already ride in
    the ``.jucm`` metadata; this carries the render-time colour/thickness).
    Reads the sidebar globals defensively."""
    g = globals()
    nodes = g.get("overlay_nodes") or ()
    edges = g.get("overlay_edges") or ()
    return dict(
        heatmap=bool(g.get("overlay_heatmap")),
        node_metric=nodes[0] if nodes else None,
        edge_metric=edges[0] if edges else None,
        heatmap_global=bool(g.get("overlay_heatmap_global")),
        heat_palette=_heat_palette_now(),
    )


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

# The rail is this app's primary navigation, not an optional settings
# drawer — it must never open collapsed, whatever the viewport.
#: Set while the package version is a pre-release (0.10.0a1, …): the app
#: then says so in the tab title, in the rail and at the top of the page.
_PRERELEASE = _prerelease_kind(getattr(pm4py_ucm, "__version__", ""))
st.set_page_config(
    page_title="PM4Py-UCM" + (" (pre-release)" if _PRERELEASE else ""),
    page_icon=str(_LOGO_PATH) if _LOGO_PATH.is_file() else None,
    layout="wide", initial_sidebar_state="expanded",
)

# Which theme Streamlit is actually rendering. Asking Streamlit beats
# reading the OS preference: the app can be set to dark on a light
# machine (or pinned in config.toml), and then the OS is the wrong
# answer. Guarded because st.context.theme is young API surface — a
# missing attribute must not take the app down, and light is what the
# design specifies.
def _active_theme() -> str:
    try:
        t = getattr(st.context, "theme", None)
        if t is not None and getattr(t, "type", None) in ("light", "dark"):
            return t.type
    except Exception:
        pass
    return "light"


_theme = _active_theme()
_dark = _theme == "dark"

# The workspace shell's paper/garnet surface, applied to Streamlit's own
# chrome. Only tokens and spacing — no structural overrides, which are
# what break on a Streamlit upgrade. The rail is the real sidebar; the
# view list below is the rail's VIEWS section.
#
# The tokens FOLLOW the active theme rather than forcing the light ones.
# Forcing them is not a cosmetic slip: Streamlit keeps its near-white
# text in dark mode, so a hard-coded paper background renders white text
# on white — 1.01:1, invisible. Every surface set here has to move with
# the theme that owns the text on top of it.
_TOKENS_LIGHT = """
        --pm-paper:#faf9f7; --pm-rail:#f1efeb; --pm-border:#e2dfd8;
        --pm-ink:#1c1b1a; --pm-muted:#6b665e; --pm-faint:#6e6960;
        --pm-garnet:#8f001a; --pm-garnet-hover:#6e0014;
        --pm-card:#ffffff; --pm-chip-bg:#f3e6e8; --pm-chip-fg:#8f001a;
        --pm-chip-n-bg:#efece7; --pm-chip-n-fg:#57534b;
        --pm-hover:#e9e6e0;
        --pm-a:#145a32; --pm-b:#c2680a;
        --pm-view-bg:#e3f1e7; --pm-view-fg:#1e6b3a; --pm-view-bd:#2e8b57;
        --pm-pre-bg:#fff4d6; --pm-pre-fg:#6b4200; --pm-pre-bd:#e0a800;
        --pm-guide-bg:#ffcf33; --pm-guide-fg:#3d2a00; --pm-guide-bd:#d9a400;
        --pm-guide-hover:#ffd95c;
        --pm-tut-bg:#f5effc; --pm-tut-mid:#e4d6f5; --pm-tut-fg:#4a2380;
        --pm-tut-bd:#6b36a8; --pm-tut-fill:#6b36a8; --pm-tut-on:#ffffff;
"""
# Garnet lifts to #ff6b81 on dark for the same reason it does in the
# island: #8f001a on a dark surface is 1.6:1.
_TOKENS_DARK = """
        --pm-paper:#14161b; --pm-rail:#1b1e24; --pm-border:#333842;
        --pm-ink:#f0eee9; --pm-muted:#a5a099; --pm-faint:#837e77;
        --pm-garnet:#ff6b81; --pm-garnet-hover:#ff8a9c;
        --pm-card:#1f232b; --pm-chip-bg:#3a1f26; --pm-chip-fg:#ff8095;
        --pm-chip-n-bg:#2a2f39; --pm-chip-n-fg:#c9c4bb;
        --pm-hover:#2a2f39;
        --pm-a:#5fcf8a; --pm-b:#f0a050;
        --pm-view-bg:#1c3a29; --pm-view-fg:#7fdca0; --pm-view-bd:#3fa66a;
        --pm-pre-bg:#33270b; --pm-pre-fg:#ffd27a; --pm-pre-bd:#a77a12;
        --pm-guide-bg:#f2c230; --pm-guide-fg:#1f1600; --pm-guide-bd:#ffd95c;
        --pm-guide-hover:#ffd95c;
        --pm-tut-bg:#2a1f3d; --pm-tut-mid:#3b2a5a; --pm-tut-fg:#d9c2ff;
        --pm-tut-bd:#b58cf0; --pm-tut-fill:#b58cf0; --pm-tut-on:#1a0f2e;
"""

st.markdown(
    """
    <style>
      :root {"""
    + (_TOKENS_DARK if _dark else _TOKENS_LIGHT)
    + "\n      }\n" + _assets.text("app.css") + "    </style>\n    ",
    unsafe_allow_html=True,
)

# Show the ACTUAL running package version (not the latest GitHub
# release): the deployment imports the checkout's ``pm4py_ucm``, so this
# reflects exactly what is executing — and surfaces immediately if the
# environment ever serves a stale build. Links to that version's release
# notes (the version constant is bumped in the release commit, so the
# ``v<version>`` tag exists for any published version).
_version = getattr(pm4py_ucm, "__version__", "unknown")
_version_text = (
    f"Running [pm4py-ucm {_version}]"
    "(https://github.com/ProcessMining-uOttawa/pm4py-ucm/releases/tag/"
    f"v{_version})"
)

#: Said among a project's notes when its dashboards were left out.
_DASH_NOT_RESTORED = (
    "the project's dashboards were not restored: the privacy step is on, "
    "and they were made on other data (their filters could select the "
    "wrong cases here)")

# Projects (web/sessions/) and the two browser bridges, each guarded: see
# ucm_app/bridges.py.
from ucm_app.bridges import (  # noqa: E402,F401
    _BRIDGE_OK,
    _RECENT_OK,
    _SESSIONS_OK,
    _recent,
    _sessions,
    _sync_dashboards,
)


# Why the two bridges are fragments (#282). A bridge answers from the browser
# a moment after it is drawn, and the answer asks for a rerun. Asked of the
# whole app, that request stops a run that has just been requested and has
# not started (Streamlit's fast reruns: the newer request replaces the
# older one), and a click sent in the same instant is lost with it: its
# callback never runs. This happened about once in ten page loads in WebKit,
# whose frames mount late, for a sample clicked as soon as the start page
# showed. A fragment's request is queued behind a pending run instead, and
# nothing here needs the whole app to run again: both bridges keep what
# they learn in the session, read by the windows when they open.
#
# That leaves the browser's side: Streamlit's page merges a click and an
# answer made in the same tick into ONE request, the fragment's, so the
# click's callback runs and the app does not. Two guards: a bridge with
# nothing to say sends nothing (``have``; a new browser sends none at all),
# and a fragment that finds a log waiting to open asks for the app.
#: Set while the app itself is drawing the bridges (not a fragment's run).
# (`_BRIDGES_INLINE`, in ucm_app/constants.py)


# (projects_log — moved to ucm_app/projects_log.py)


# (state helpers — moved to ucm_app/state.py)

# (projects_restore — moved to ucm_app/projects_restore.py)


# Settings the Open window's column step chose for sidebar widgets (cost
# columns, currency), applied here, before the sidebar draws them.
for _k, _v in (st.session_state.pop("_open_post", None) or {}).items():
    st.session_state[_k] = _v


# A bundle or sample project attaches its log and applies immediately, here at
# the top; a settings-only file for an *uploaded* log waits for that upload and
# is applied just after the log source below.
if "pending_project" in st.session_state:
    _pp = st.session_state["pending_project"]
    _pbytes = _pp.get("log_bytes")
    if _pbytes is None and _pp.get("log_source") == "sample":
        for _sp in _list_samples():
            if _sp.name == _pp.get("log_name"):
                _pbytes = _sp.read_bytes()
                break
    if _pbytes is not None:
        _accept_log_bytes(_pp.get("log_name") or "log.xes", _pbytes)
        _notes = _apply_project_config(
            _pp.get("config", {}), st.session_state["log_hash"],
            _pp.get("csv_columns"))
        if (_pp.get("expected_sha")
                and _pp["expected_sha"] != st.session_state["log_hash"]):
            _notes.insert(0, "the log differs from the one this project "
                          "was saved with — settings were applied anyway.")
        if _pp.get("newer_schema"):
            _notes.insert(0, _NEWER_PROJECT_NOTE)
        st.session_state["project_notes"] = _notes
        # One id per open action, kept while its reruns follow: the
        # dashboards' restore token is built from it, and the bridge skips a
        # token it has applied before. V7 never set it, so every project on
        # the same log shared one token and the second one's dashboards were
        # never written (the first project's were saved into it).
        import uuid as _uuid
        st.session_state["project_loaded_id"] = _uuid.uuid4().hex
        if not _stash_pending_dashboards(
                _pp.get("dashboards"),
                _fw.dashboards_key(
                    st.session_state["log_hash"],
                    st.session_state.get(_fw.COMMITTED),
                    st.session_state.get("applied_csv_columns")),
                log_hash=st.session_state["log_hash"]):
            st.session_state["project_notes"] = list(
                st.session_state.get("project_notes") or []) + [
                    _DASH_NOT_RESTORED]
        if isinstance(_pp.get("tutorial"), str):
            # The tutorial's progress saved with the project (#299): taken
            # in by the tutorial's next tick.
            st.session_state[_tutui.PENDING] = _pp["tutorial"]
        st.session_state.pop("pending_project", None)
        st.rerun()


# Sidebar — miner config (the decomposition applies to the Model view and,
# through _synthesize, to the model the Scenarios view attaches scenarios to).

# ---- Open… window (V7, #188) -----------------------------------------------
# One window to open a bundled sample, your own log or a saved project. It
# replaces the main area's "Resume a saved project" and "Log source &
# columns" expanders; a table's column mapping still follows in the main area
# (it moves into this window in a later step of #188).

# Upload-size policy — see .streamlit/config.toml. The server-side cap is
# 1 GB; on Streamlit Community Cloud we additionally enforce a 75 MB
# app-level limit to keep a single upload from DoS'ing a public demo. Local
# (and self-hosted) runs get the full 1 GB.


# (projects_ui — moved to ucm_app/projects_ui.py)


# ---- Save… window (V7, #189) -----------------------------------------------
# The project as files (settings, bundle, Python pipeline) and the filtered
# event log, under one name. Opened from the rail's Save… button; drawn at the
# end of the rail, where the session's settings have been gathered.

#: Set while the Save… window is open. A window is drawn only in a run
#: that calls it, and the app starts runs by itself (the dashboards bridge
#: acknowledging a write, just after a project is opened): without this the
#: window closed under the user's hand. Cleared by Close, by Escape or ✕
#: (``_save_dismissed``) and by a guide button that leaves the window.


# ---- 🧭 Next steps (#194) ------------------------------------------------------
# The rules are a table in ucm_app/guide.py and the window, the panels and
# the cards' buttons are ucm_app/guide_ui.py (#312); here, the facts they
# read (all already computed by this run, or cached: nothing costly happens
# when the window opens).
# (guide_ui — moved to ucm_app/guide_ui.py)

def _guide_facts(run: "_guide.Run") -> Dict[str, Any]:
    """The facts for the rules (``guide.facts``, which is pure): the
    filtered log's shape (cached per filter), what the script holds at
    this point of the run (``run``) and what this session has done."""
    ss = st.session_state
    try:
        attrs = tuple((r["attribute"], r["distinct"]) for r in
                      _detect_family_attributes(
                          run.log.log_bytes, run.log.log_kind, run.log.csv_columns,
                          run.log.filter_spec or (), run.log.log_hash))
    except Exception:
        attrs = ()
    try:
        log_facts = dict(_guide_log_facts(
            run.log.log_bytes, run.log.log_kind, run.log.csv_columns,
            run.log.filter_spec or (), run.log.log_hash, attrs,
            tuple(run.cost_columns or ())))
    except Exception:
        log_facts = {"has_log": True}
    return _guide.facts(
        log_facts, filter_spec=run.log.filter_spec, mined=run.mined,
        dashboards=_guide.dashboards_in(run.dash_snapshot),
        split_attr=run.split_attribute,
        split_verdict=ss.get("_guide_split_verdict"),
        population=run.population,
        performer_attr=run.resource_attribute,
        overlay_heat=run.overlay_heatmap, cost_columns=run.cost_columns,
        cost_candidates=run.cost_candidates,
        cost_model=_costwin.active(ss), prune_on=ss.get("cfg_prune_on"),
        notation=run.notation, log_name=run.log.log_name,
        views_seen=ss.get("_guide_views_seen"),
        ever_saved=ss.get("_guide_ever_saved"),
        saved_fingerprint=ss.get("_guide_saved_fp"),
        config_fingerprint=ss.get("_guide_cfg_fp"))


# ---- The start page (#194 follow-up): what the tool can do, before a log ----

#: The samples the start page offers, in order: the question each one
#: answers (#262), then what it shows off.
_START_SAMPLES = (
    ("ClaimsPaymentLog", "Insurance claims",
     "Where do claims wait, and what does each path cost?",
     "5,600 claims with roles, performers, costs and start times: every "
     "view has something to show."),
    ("RefundProcess", "Customer refunds",
     "Do the three channels handle a refund the same way?",
     "Three channels and back-to-back repeats: cleaning, then a family of "
     "models per channel."),
    ("Procure-to-Pay", "Procure to pay",
     "How long is the work itself, and who hands over to whom?",
     "Purchasing with start and complete times, roles and resources: "
     "service times and hand-overs."),
)

#: The gallery: (screenshot in web/, crop box as fractions (left, top,
#: right, bottom) — the screenshots show a whole earlier interface, the
#: crop keeps what they are about —, title, what it shows, view).
_START_GALLERY = (
    ("PM4Py-UCM-Model.png", (0.19, 0.37, 0.96, 0.89),
     "A Use Case Map, mined",
     "Maps, stubs and responsibilities from the log; a heat-map of times or "
     "costs; export to jUCMNav or BPMN.", "Model"),
    ("PM4Py-UCM-Scenarios.png", (0.18, 0.02, 1.0, 0.68), "Scenarios",
     "Executable scenarios, conditions mined on the forks, and the cases "
     "that do not fit.", "Scenarios"),
    ("PM4Py-UCM-Simulation.png", (0.17, 0.38, 0.96, 0.99), "Simulation",
     "Cases replayed or simulated through the model.", "Scenarios"),
    ("PM4Py-UCM-Family.png", (0.5, 0.0, 1.0, 1.0), "A family of models",
     "One model per value of an attribute, side by side.", "Family"),
    ("PM4Py-UCM-Compare.png", (0.17, 0.0, 1.0, 0.72), "Compare",
     "What differs between two members: activities, paths, times.",
     "Family"),
    ("PM4Py-UCM-Handover.png", (0.0, 0.0, 0.95, 0.6), "Hand-over of work",
     "Who hands work to whom, with what delay and cost.", "Organisation"),
    ("PM4Py-UCM-Dashboard.png", (0.19, 0.08, 0.98, 0.95), "Dashboards",
     "Suggested from the log, or your own charts and ƒ metrics.",
     "Dashboards"),
)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _thumbnail(path: str, crop=(0.0, 0.0, 1.0, 1.0),
               width: int = 720) -> bytes:
    """A screenshot cropped to its subject and scaled down for the gallery
    (the originals are up to 2560 px wide)."""
    from PIL import Image
    im = Image.open(path)
    l, t, r, b = crop
    im = im.crop((round(l * im.width), round(t * im.height),
                  round(r * im.width), round(b * im.height)))
    # One shape for every card (16:9): keep the top of a tall crop, the
    # middle of a wide one.
    h = round(im.width * 9 / 16)
    if im.height > h:
        im = im.crop((0, 0, im.width, h))
    else:
        w = round(im.height * 16 / 9)
        x = (im.width - w) // 2
        im = im.crop((x, 0, x + w, im.height))
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)),
                       Image.LANCZOS)
    buf = io.BytesIO()
    im.convert("RGB").save(buf, format="JPEG", quality=85)
    return buf.getvalue()


# ---- The tutorial (#293) -------------------------------------------------------
# Its interface is ucm_app/tutorial_ui.py (#309): the facts the missions
# read, the purple button, the window, the mission strip above the view and
# the start page's invitation. Here: what it asks of the app (`_tut_host`).
# (tutorial_ui — moved to ucm_app/tutorial_ui.py)

def _tut_sample_label() -> str:
    """The bundled sample the open log IS ("" for any other log): same
    name and same bytes, as the project's own test, or the event log the
    wide sample was converted to in this session. A log that only shares
    a sample's name is not the sample."""
    ss = st.session_state
    if "log_bytes" not in ss:
        return ""
    name, fh = ss.get("log_name"), ss.get("log_hash")
    if fh and ss.get("_tut_wide_hash") == fh:
        return _tut.WIDE
    for label, path in _sample_paths().items():
        try:
            if path.name == name and _sample_fingerprint(
                    str(path), path.stat().st_mtime) == fh:
                return label
        except OSError:
            continue
    return ""


def _start_open_sample(label: str) -> None:
    """A sample card's button: an event log opens at once; a table goes to
    the Open window's column step."""
    path = _sample_paths().get(label)
    if path is None:
        return
    name, data = path.name, path.read_bytes()
    ss = st.session_state
    if _sample_has_layout(name):
        _go_wide(name, data)
        ss["_open_requested"] = True
    elif _normalise_log(name, data)[2] in _TABLE_KINDS:
        ss["_open_log"] = {"name": name, "data": data}
        ss["_open_step"] = "columns"
        ss["_open_requested"] = True
    else:
        _accept_log_bytes(name, data)
        _close_open_window(name)


#: What the tutorial's interface asks of this script (`tutorial_ui.Host`).
_tut_host = _tutui.Host(
    open_sample=_start_open_sample, sample_label=_tut_sample_label,
    guide_facts=_guide_facts, picture=_image, theme=_theme)


def _did_you_know() -> None:
    """One feature, at random: drawn once per session (not at every rerun),
    from the guide's own catalogue (ucm_app.tips)."""
    ss = st.session_state
    if ss.get("_tip") not in _tips.all_tips():
        ss["_tip"] = _tips.pick()
    # Inline colour, not a callout box: highlighted, no taller than a line.
    # The label is in the page's ink: Streamlit's orange text on its orange
    # background reads 3 : 1.
    st.markdown(f":orange-background[:material/lightbulb: "
                f"**Did you know?** {ss['_tip']}]")
    # A tip whose feature has a mission links to it (#297).
    m = _tut.mission_for_tip(ss["_tip"])
    if m is not None and not _tut.is_done(
            _tutui.state(create=False) or {}, m.id):
        st.button(f"Try it in the tutorial: {m.title}", key="tut_go_tip",
                  icon=":material/school:", type="tertiary",
                  on_click=_tutui.start, args=(m.id, _tut_host),
                  help=f"A mission of about {m.minutes} min on the claims "
                       "sample, checked by the app.")


def _start_page() -> None:
    _tutui.tick(_tutui.facts(_tut_host))
    _tutui.strip(st.session_state.get("_tut_facts_last") or {}, _tut_host)
    st.markdown("## See how your process really runs")
    st.markdown(
        "PM4Py-UCM mines a **Use Case Map** from an event log: who does "
        "what, in which order, with which alternatives — then explains it "
        "with times, costs, scenarios, families of models and dashboards, "
        "and exports it to jUCMNav, BPMN or a Python pipeline.")
    _did_you_know()
    available = _sample_paths()
    st.markdown("#### Try a sample")
    cols = st.columns(len(_START_SAMPLES))
    for i, (col, (label, title, question, blurb)) in enumerate(
            zip(cols, _START_SAMPLES)):
        with col.container(border=True, height="stretch"):
            st.markdown(f"**{title}**")
            st.markdown(f"*{question}*")
            st.caption(blurb)
            tags = _SAMPLE_FEATURES.get(label) or ()
            if tags:
                st.markdown(" ".join(f":gray-badge[{t}]" for t in tags))
            st.button("Open", key=f"start_open_{label}",
                      icon=":material/play_arrow:",
                      type="primary" if i == 0 else "secondary",
                      disabled=label not in available,
                      on_click=_start_open_sample, args=(label,))
    c_own, _gap = st.columns([1, 3])
    if c_own.button("Open your own log…", icon=":material/folder_open:",
                    key="open_btn_main", width="stretch",
                    help="XES, CSV, Excel or Parquet, or a saved project."):
        _open_dialog()
    _tutui.invitation()

    st.markdown("#### What you can do")
    shots = [g for g in _START_GALLERY if (_WEB_DIR / g[0]).exists()]
    for row in range(0, len(shots), 3):
        cols = st.columns(3)
        for col, (fname, crop, title, blurb, view) in zip(
                cols, shots[row:row + 3]):
            with col.container(border=True, height="stretch"):
                # Decorative: the title and the line below describe it.
                _image(_thumbnail(str(_WEB_DIR / fname), crop))
                st.markdown(f"**{title}** :gray-badge[{view}]")
                st.caption(blurb)

    st.markdown("#### The journey")
    st.caption("The **🧭 Next steps** button suggests what to do next at "
               "every stage, from your log's own numbers.")
    # The stage names only, as a strip that wraps on a narrow window (six
    # columns of text did not fit a phone); each one's line on hover.
    chips = " <i>›</i> ".join(
        f'<span title="{_html_escape_min(_guide.STAGE_BLURB.get(sid, ""))}">'
        f"{_html_escape_min(label)}</span>" for sid, label in _guide.STAGES)
    st.html(
        "<style>.pm-start-journey{display:flex;flex-wrap:wrap;gap:8px;"
        "align-items:center}.pm-start-journey span{padding:4px 14px;"
        "border-radius:14px;border:1px solid var(--pm-view-bd,#2e8b57);"
        "color:var(--pm-view-fg,#1e6b3a);font-weight:600;cursor:help}"
        ".pm-start-journey i{font-style:normal;"
        "color:var(--pm-muted,#999)}</style>"
        f'<div class="pm-start-journey">{chips}</div>')
    if st.session_state.pop("_tut_requested", False):
        _tutui.dialog(_tut_host)


# (What the log export needs from the run that opens the window, the
# filters, the mapping and the cases the infrequent paths dropped, is
# handed to it: ``_save_dialog(..., ctx=...)``.)


# ---- Log columns, performers & costs… window (V7, #191) --------------------
# (columns_ui — moved to ucm_app/columns_ui.py)


# ---- Business calendar… window (#175 stage 2) ------------------------------
# Working ranges per weekday, holidays and a time zone. The committed
# calendar is a plain dict in ``cfg_calendar`` (registry
# ``business_calendar``); the app-wide clock switch ``cfg_clock`` (rail)
# says whether durations are measured in its working time. Widgets are
# keyed ``cal_*_<gen>``; a preset or a CSV load re-seeds them under a new
# generation.
_CAL_KEY = _calwin.KEY


# (calendar_ui — moved to ucm_app/calendar_ui.py)


# ---- Cost model… window (#175 stage 1) ------------------------------------
# Hourly rates per role and resource, fixed costs and working times per
# activity, and how hours count (24/7 or a working-hours preset). The
# committed model is a plain dict in ``cfg_cost_model`` (the registry's
# ``cost_model``); the window keeps its draft in ``cm_*`` widget keys,
# re-keyed by a generation counter whenever Suggest or a CSV load replaces
# the tables.


# (costmodel_ui — moved to ucm_app/costmodel_ui.py)
# (authorisation_ui — moved to ucm_app/authorisation_ui.py)


# ---- Performance overlay… window (V7, #192) --------------------------------
# (overlay_ui — moved to ucm_app/overlay_ui.py)


# ---- Custom decomposition window (#193) -----------------------------------
# Choosing Custom in the rail's Decomposition box (or its ✎) seeds the
# window's drafts and asks for the window; it is drawn at the end of the
# rail, once the mined tree its preview needs is known. Apply commits the
# drafts AND applies the spec (the window is the apply step for Custom);
# Cancel, or closing the window, puts back the choice the box had before.

# (decomp_ui — moved to ucm_app/decomp_ui.py)


# ---- Opening a log, in two steps ---------------------------------------------
# A closed st.dialog stays on screen, greyed, until the run that follows it
# ends — and that run is the long one (reading, profiling, mining), so its
# progress boxes sat hidden behind the dead window and the app looked
# frozen. So the run right after a choice draws the page as it is with no
# log open — the rail's widgets included, which is cheap and keeps their
# values (a run that skips a widget makes Streamlit drop its value) — says
# what is opening, and ends, which removes the window. A fragment timer then
# starts the real run, whose progress is in view. The log is only held
# aside for that one run (see the "Open a log to begin" block).
_opening_name = st.session_state.pop("_opening", None)
_opening_held = None
if _opening_name and "log_bytes" in st.session_state:
    _opening_held = st.session_state.pop("log_bytes")


# ---- Reading a newly opened log, visibly -----------------------------------


if ("log_bytes" in st.session_state
        and st.session_state.get("_read_fh") != st.session_state.get("log_hash")
        and (st.session_state.get("log_kind") not in _TABLE_KINDS
             or st.session_state.get("applied_csv_columns") is not None)):
    try:
        _read_new_log()
    except Exception:
        # Reading errors are reported where the log is used, with context.
        pass


# The rail is ucm_app/rail_ui.py (#313); here, what the script hands it
# and, under the names the script's code uses, what it settled.
# (rail_ui — moved to ucm_app/rail_ui.py)

_rail_now = _railui.rail(_railui.Inputs(version=_version,
        prerelease=_PRERELEASE))
(_cost_detected, _log_cols, _min_support_disabled, _prune_drop, _rail_card,
        _split_slot, _transforms_slot, _quality_slot, clock,
        clock_calendar_json,
        cost_columns, cost_model_dict, currency, decomposition_preset,
        log_cost_columns, min_support, noise_threshold, notation,
        overlay_edges, overlay_edges_picked, overlay_heat_scope,
        overlay_heatmap, overlay_heatmap_global, overlay_nodes,
        overlay_nodes_picked, prune_spec_wanted, replay_enabled,
        resource_attribute) = _rail_now
_ss = st.session_state
# Said once, on the page of the log just taken (see _accept_log_bytes).
_dropped_settings = _ss.pop("_protected_settings_dropped", None)
if _dropped_settings:
    _what = " and ".join(
        {"cfg_cost_model": "the cost model",
         "cfg_calendar": "the business calendar",
         "cfg_permissions": "the permissions"}[k]
        for k in _dropped_settings)
    _were = len(_dropped_settings) > 1 or "cfg_permissions" in _dropped_settings
    st.info(f"The log before this one was protected by the privacy step, so "
            f"{_what} set for it {'were' if _were else 'was'} not carried "
            "over: rates, shifts and permissions name people. Set them again "
            "for this log if you need them.", icon=":material/shield_person:")


# ---- View bar (V7, #187) ----------------------------------------------------
# The views are the app's main navigation, so they sit at the top of the main
# area, always visible (the sidebar collapses on a narrow window). The slot
# is reserved here and filled once a log is loaded, just before the views.
# A pre-release says so above it, on every page, with the way back to the
# stable app.
if _PRERELEASE:
    st.markdown(
        f'<div class="pm-pre-strip"><b>Pre-release</b> pm4py-ucm '
        f'{_html_escape_min(_version)} ({_PRERELEASE}): features and '
        f'saved projects may still change. Stable version: '
        f'<a href="{_STABLE_APP_URL}" target="_blank" '
        f'rel="noopener">pm4py-ucm.streamlit.app</a>.</div>',
        unsafe_allow_html=True)
_viewbar_slot = st.container()
if _RECENT_OK:
    st.session_state[_BRIDGES_INLINE] = True
    try:
        _run_recent_bridge()
    except Exception:  # a bridge hiccup must never break the app
        pass
    finally:
        st.session_state.pop(_BRIDGES_INLINE, None)
# ---- Log source ------------------------------------------------------------
samples = _list_samples()

# What a resumed project could not apply as saved, until another log opens.
for _n in st.session_state.get("project_notes", []):
    st.caption(f":material/info: Project: {_n}")

if _opening_held is not None:
    # The first of the two opening steps (see "Opening a log, in two
    # steps"): give the log back, say what is opening, and end this run.
    st.session_state["log_bytes"] = _opening_held
    st.info(f"Opening **{_opening_name}**…", icon=":material/hourglass_top:")

    @st.fragment(run_every=0.3)
    def _continue_opening():
        # The inline call (this run) arms it; the first timer tick reruns
        # the app, where the fragment is not drawn again.
        if st.session_state.pop("_opening_armed", False):
            st.rerun()
        st.session_state["_opening_armed"] = True

    _continue_opening()
    st.stop()

if "log_bytes" not in st.session_state:
    # The start page (#194 follow-up): samples, what the tool can do, the
    # journey. The rail may be collapsed (a phone), so the way in is here
    # too.
    _start_page()
    st.stop()

log_bytes = st.session_state["log_bytes"]
log_name = st.session_state["log_name"]
log_kind = st.session_state["log_kind"]
file_hash = st.session_state["log_hash"]
# The card names the open log at once; its counts follow once it is mined
# (a table first needs its columns).
_rail_card.markdown(
    f'<div class="pm-log"><div class="pm-log__name">'
    f'{_html_escape_min(log_name)}</div><div class="pm-log__meta">'
    f'{"Set its columns to read it." if log_kind in _TABLE_KINDS else "Reading…"}'
    f'</div><div class="pm-log__chips"><span class="pm-log__chip">'
    f'{_html_escape_min(log_kind.upper())}</span></div></div>',
    unsafe_allow_html=True)
style = notation.lower()

# A settings-only project (saved for an uploaded log) is applied once a log is
# loaded — the bundle/sample case was already handled at the top of the run.
if "pending_project" in st.session_state:
    _pp = st.session_state.pop("pending_project")
    _notes = _apply_project_config(
        _pp.get("config", {}), file_hash, _pp.get("csv_columns"))
    if not _stash_pending_dashboards(
            _pp.get("dashboards"),
            _fw.dashboards_key(file_hash, st.session_state.get(_fw.COMMITTED),
                               st.session_state.get("applied_csv_columns")),
            log_hash=file_hash):
        _notes.append(_DASH_NOT_RESTORED)
    if isinstance(_pp.get("tutorial"), str):
        st.session_state[_tutui.PENDING] = _pp["tutorial"]
    if _pp.get("expected_sha") and _pp["expected_sha"] != file_hash:
        _notes.insert(0, "the loaded log differs from the one this project "
                      "was saved with — settings were applied anyway.")
    if _pp.get("newer_schema"):
        _notes.insert(0, _NEWER_PROJECT_NOTE)
    st.session_state["project_notes"] = _notes
    st.rerun()

# Dashboards bridge (docs/sessions.md §11): exchange the Dashboards island's
# localStorage with Python. Rendered here in the MAIN area — always mounted,
# unlike the sidebar (which unmounts when collapsed) — so a saved project always
# captures the current dashboards and a resume always writes them back. It keeps
# ``dashboards_snapshot`` in session_state, which the sidebar's Save UI reads;
# the component itself is invisible (zero height).
# The key the dashboards are kept under: the file's hash, or another key
# while the privacy step is on (ucm_app.filterwin.dashboards_key): the
# protected data has its own set.
_dash_key = _fw.dashboards_key(
    file_hash, st.session_state.get(_fw.COMMITTED),
    st.session_state.get("applied_csv_columns"))
if _BRIDGE_OK:
    try:
        _run_dashboards_bridge(_dash_key)
    except Exception:  # a bridge hiccup must never break the app
        pass

# ---- CSV column mapping ----------------------------------------------------
csv_columns: Optional[Tuple[str, str, str, str, str]] = None
_late = 0       # starts after their completion; set below for a CSV
if log_kind in _TABLE_KINDS:
    # Columns are chosen in the Open… window and changed in *Log columns,
    # performers & costs…* (#188, #191). This panel is the fallback: shown,
    # open, only while a mapping waits for Apply (e.g. a rejected one);
    # otherwise its widgets still run, in a container the CSS hides, since
    # the code below reads them. Widgets are added through the handle.
    if st.session_state.get("applied_csv_columns") is None:
        _src_exp = st.expander(f"{_TABLE_LABELS[log_kind]} columns",
                               expanded=True, icon=":material/table:")
    else:
        _src_exp = st.container(key="csv_panel_hidden")
    _sheet = ""
    if log_kind == "xlsx":
        try:
            _sheets = _excel_sheets(log_bytes, file_hash)
        except Exception as _sheet_exc:
            _src_exp.error(f"Could not open the workbook: {_sheet_exc}")
            st.stop()
        if len(_sheets) > 1:
            # One sheet is read by position and recorded as nothing; with
            # several the chosen name rides the mapping (eighth element).
            if st.session_state.get("csv_sheet") not in _sheets:
                st.session_state["csv_sheet"] = _sheets[0]
            _sheet = _src_exp.selectbox(
                "Worksheet", options=_sheets, key="csv_sheet",
                help="The workbook has several sheets; the event log is "
                     "read from this one.")
    try:
        columns = _table_columns(log_bytes, log_kind, _sheet, file_hash)
    except Exception as _cols_exc:
        _src_exp.error(f"Could not read the columns: {_cols_exc}")
        st.stop()
    if not columns:
        _src_exp.error(
            f"Could not read columns from the uploaded {_TABLE_LABELS[log_kind]}.")
        st.stop()
    _seed_key = f"{file_hash}:{_sheet}"
    if st.session_state.get("csv_seeded_for_hash") != _seed_key:
        _seed_csv_selectors(columns)
        st.session_state["csv_seeded_for_hash"] = _seed_key
        # A mapping applied on another sheet names that sheet's columns.
        if _csv_sheet(st.session_state.get("applied_csv_columns")) != _sheet:
            st.session_state.pop("applied_csv_columns", None)
    cc1, cc2, cc3 = _src_exp.columns(3)
    case_col = cc1.selectbox("Case id column", options=columns, key="csv_case")
    activity_col = cc2.selectbox("Activity column", options=columns, key="csv_activity")
    ts_col = cc3.selectbox("Timestamp column", options=columns, key="csv_timestamp")
    cc4, cc5, cc6 = _src_exp.columns(3)
    role_col = cc4.selectbox(
        "Role column (optional)",
        options=[_NONE_OPT] + columns, key="csv_role",
    )
    resource_col = cc5.selectbox(
        "Resource column (optional)",
        options=[_NONE_OPT] + columns, key="csv_resource",
    )
    # A mapping saved before this selector existed leaves its key unset.
    if st.session_state.get("csv_start") not in [_NONE_OPT] + columns:
        st.session_state["csv_start"] = _NONE_OPT
    start_col = cc6.selectbox(
        "Start timestamp column (optional)",
        options=[_NONE_OPT] + columns, key="csv_start",
        help="When each event started, if the file has it. The Timestamp "
             "column is then read as the completion, and the log becomes "
             "an interval log: service and waiting times are available. "
             "Leave at (none) for a log with one time per event.")
    _dayfirst = _src_exp.checkbox(
        "Day-first dates (dd/mm/yyyy)", key="csv_dayfirst",
        help="Read 03/06/2024 as 3 June rather than 6 March. Only matters "
             "for slash- or dot-separated dates; ISO dates (2024-06-03) "
             "read the same either way.")
    if not _dayfirst and ts_col and _csv_dayfirst_ambiguous(
            log_bytes, log_kind, _sheet, ts_col, file_hash):
        _src_exp.warning(
            f"Dates in `{ts_col}` are ambiguous (e.g. 03/06/2024) and are "
            "being read **month-first**. If this log was written day-first, "
            "tick *Day-first dates* — otherwise the order of events inside "
            "a case may be wrong.", icon=":material/event:")
    # Day-first and the start timestamp ride an optional tail, so a 5-tuple
    # saved by an older project still reads as unchanged.
    candidate_csv_columns = _csv_mapping_tuple(
        case_col, activity_col, ts_col,
        "" if role_col == _NONE_OPT else role_col,
        "" if resource_col == _NONE_OPT else resource_col,
        _dayfirst,
        "" if start_col == _NONE_OPT else start_col,
        _sheet,
    )
    # Auto-detection runs once per file hash, so a hand-picked (or mistaken)
    # choice sticks for that file and re-loading it will not undo it. Offered
    # before the branch below, which stops the script while a mapping is
    # still unapplied — the state a bad selection leaves you in.
    if _src_exp.button("↺ Reset to auto-detected columns",
                       key="reset_csv_map",
                       help="Re-run column auto-detection for this file and "
                            "discard the current selection."):
        st.session_state.pop("csv_seeded_for_hash", None)
        st.session_state.pop("applied_csv_columns", None)
        st.rerun()

    applied_csv_columns = st.session_state.get("applied_csv_columns")
    if applied_csv_columns is None:
        # A mapping that was applied and then rejected (see below) is
        # explained here, beside the selectors that need changing.
        _bad = st.session_state.get("csv_mapping_error")
        if _bad and _bad[0] == file_hash:
            _src_exp.error(f"That column mapping cannot be mined: {_bad[1]}")
        _src_exp.info("Review the column mapping above, then click "
                      "**Apply column mapping** to start mining.")
        if _src_exp.button("Apply column mapping", type="primary",
                           key="apply_csv_initial"):
            st.session_state["applied_csv_columns"] = candidate_csv_columns
            st.rerun()
        st.stop()
    elif applied_csv_columns != candidate_csv_columns:
        _src_exp.warning("Column mapping has unapplied changes.")
        if _src_exp.button("Apply column mapping", type="primary",
                           key="apply_csv_update"):
            st.session_state["applied_csv_columns"] = candidate_csv_columns
            st.rerun()
    csv_columns = st.session_state["applied_csv_columns"]
    # Reject a mapping that cannot be mined *here*, before any of the
    # pre-mining screens (cost screen, replay estimate) hit it unguarded.
    # Un-apply it and rerun so the panel reopens with the reason shown.
    _problem = _csv_mapping_problem(log_bytes, log_kind, csv_columns,
                                    file_hash)
    if _problem:
        st.session_state["csv_mapping_error"] = (file_hash, _problem)
        st.session_state.pop("applied_csv_columns", None)
        st.rerun()
    st.session_state.pop("csv_mapping_error", None)
    _late, _checked = _csv_late_starts(log_bytes, log_kind, csv_columns,
                                       file_hash)
    if _late:
        _src_exp.warning(
            f"In {_late:,} of the first {_checked:,} rows the start "
            f"(`{_csv_start_col(csv_columns)}`) is after the completion "
            f"(`{csv_columns[2]}`). Those events are kept; their service "
            "time counts from the completion, as for a missing start.",
            icon=":material/schedule:")

effective_min_support = 0.0 if _min_support_disabled else min_support

# The Log columns, performers & costs… window, when the rail asked for it.
if st.session_state.pop("_cols_requested", False):
    try:
        _cands = _performer_candidates(log_bytes, log_kind, csv_columns,
                                       file_hash)
    except Exception:
        _cands = []
    _open_columns_window(_cands)
# The Cost model… window (#175 stage 1), when the rail, the columns window
# or the Organisation view asked for it.
elif st.session_state.pop("_cm_requested", False):
    _open_cost_model_window()
elif st.session_state.pop("_cal_requested", False):
    _open_calendar_window()
elif st.session_state.pop("_auth_requested", False):
    _open_authorisation_window()
decomposition_spec = st.session_state["applied_decomp"]

# ---- Log filters (applied before mining the model + scenarios) -------------
# Edited in the Filter the log… window (V7, #190; see _filterui.window).
# Rendered here, after the CSV mapping is resolved, so the choices can be read
# from the (unfiltered) log. The result — a hashable ``filter_spec`` — feeds
# _mine and _synthesize through _log_and_tree, so changing a filter re-mines
# and the Model and Scenarios views share the same filtered log. Sub-widgets
# are keyed per log so a new log starts unfiltered rather than carrying stale
# activity/variant selections whose options no longer exist.
filter_spec: Tuple = ()
# (n_activities, n_cases, n_events) of the FULL log, for the Model view's
# now/total metrics — only computed when filtering is on (the log is parsed
# for the filter options anyway); None means "no filter, so now == total".
_filter_totals = None


# (rename_ui — moved to ucm_app/rename_ui.py)


# ---- Filter the log… (V7, #190) --------------------------------------------
# The window is ucm_app/filterwin_ui.py (#312), beside its logic in
# ucm_app/filterwin.py; the script opens it with what it knows of the log.
# (filterwin_ui — moved to ucm_app/filterwin_ui.py)

with _transforms_slot:
    # ---- Activity rename (a pre-mining transform; edited in a modal) ------
    # The committed map (from the dialog's Apply) drives mining. It folds into
    # the one hashable ``filter_spec`` and so rides that plumbing to every
    # view + export.
    rename_map: Dict[str, str] = dict(
        st.session_state.get("rename_map_applied", {}))
    try:
        _orig_acts = sorted(_activity_names(
            log_bytes, log_kind, csv_columns, file_hash))
    except Exception:
        _orig_acts = []
    _rn_label = (f"Rename activities ({len(rename_map)})"
                 if rename_map else "Rename activities…")
    if _orig_acts and (st.button(_rn_label, width="stretch",
                                 key="open_rename", icon=":material/edit:")
                       or st.session_state.pop("_rename_requested", False)):
        # A fresh editor key per open (seeded from the applied map), so a
        # prior open's cell edits never linger under the new one.
        st.session_state["rename_open_id"] = (
            st.session_state.get("rename_open_id", 0) + 1)
        _rename_dialog(
            _orig_acts, rename_map, st.session_state["rename_open_id"])
    if rename_map:
        st.caption(
            f"{len(rename_map)} activit"
            f"{'y' if len(rename_map) == 1 else 'ies'} renamed before mining.")
    _rename_spec = tuple(sorted(rename_map.items()))

    # ---- Log filters (V7, #190): the Filter the log… window ---------------
    # The committed filters are a plain session dict (``_fw.COMMITTED``);
    # with the rename and the two one-click reductions they make the one
    # hashable ``filter_spec`` every view is mined from.
    _ss = st.session_state
    # A filter tuned to one log's activity ranks means nothing on the next,
    # so loading a different log starts unfiltered (a project restore binds
    # its filters to the log it opens, see _apply_filter_spec_to_state).
    if _ss.get("_filter_log_fh") != file_hash:
        _ss["_filter_log_fh"] = file_hash
        _ss.pop(_fw.COMMITTED, None)
    filter_spec = _fw.build_spec(rename_map, _ss.get("_activity_cap"),
                                 _ss.get("_variant_cap"),
                                 _ss.get(_fw.COMMITTED))
    # The hand-over shown on the model (#350) names performers: bound to
    # the data's identities (log, mapping, privacy step, performer
    # attribute), dropped with a note when they change.
    _homodel.sync_scope(_homodel.scope(
        file_hash, _ss.get(_fw.COMMITTED), csv_columns, resource_attribute))
    # What a project saves; the computing spec below may also carry the
    # cost model, which prices the events first (#175 stage 1) and so
    # belongs in every cache key the filtered log goes through.
    filter_spec_saved = filter_spec
    if cost_model_dict:
        filter_spec = _cm_in_spec(filter_spec, cost_model_dict)
    _n_flt = _fw.n_filters(filter_spec)
    _privacy = dict(filter_spec).get("pseudonymise") or ()
    try:
        (_f_acts, _f_dmin, _f_dmax,
         _f_ncases, _f_nev) = _log_filter_options(
            log_bytes, log_kind, csv_columns, _rename_spec, file_hash,
            _privacy)
    except Exception:
        _f_acts, _f_dmin, _f_dmax, _f_ncases, _f_nev = [], None, None, 0, 0
    if _n_flt:
        _filter_totals = (len(_f_acts), _f_ncases, _f_nev)
    if st.button(f"Filter the log ({_n_flt})" if _n_flt
                 else "Filter the log…", key="open_filters",
                 icon=":material/filter_alt:", width="stretch",
                 help="Pre-filter the log before mining: activities, case "
                      "attributes, a time window, cycle time, variants. "
                      "Global: every view and export works on the filtered "
                      "log.") or _ss.pop("_filter_requested", False):
        _filterui.open_drafts()
        _filterui.window({
            "log_bytes": log_bytes, "log_kind": log_kind,
            "csv_columns": csv_columns, "file_hash": file_hash,
            "rename_map": rename_map, "log_name": log_name,
            "base_spec": _fw.build_spec(rename_map, None, None, None),
            "n_acts": len(_f_acts), "activities": tuple(_f_acts),
            "dmin": _f_dmin, "dmax": _f_dmax, "privacy": _privacy,
        })

# ---- Split by attribute (Model view) ----------------------------------------
# A button in the sidebar slot under the decomposition controls that opens
# a modal: the split advisor's suggestions with their rationale (computed
# on open, never on upload — the maintainer's choice), and the pick. The
# committed choice lives in the plain session key ``cfg_split_attr`` (no
# widget carries it any more), mirrored sticky so a project restore seeds
# it before this point and a run that stops early keeps it.
_split_choices = _split_attributes(log_bytes, log_kind, csv_columns,
                                   filter_spec, file_hash)
_split_opts = [_NONE_OPT] + list(_split_choices)
_sticky("cfg_split_attr", lambda: _NONE_OPT, options=_split_opts)
_sticky_save("cfg_split_attr")
_split_pick = st.session_state.get("cfg_split_attr", _NONE_OPT)
split_attribute: Optional[str] = (
    None if _split_pick == _NONE_OPT else _split_pick)


# (split_ui — moved to ucm_app/split_ui.py)


_split_label = (f"Split by: {_split_pick} ({_split_choices[_split_pick]} values)"
                if split_attribute else "Split by attribute…")
if _split_slot.button(_split_label, width="stretch", key="open_split",
                      icon=":material/call_split:",
                      help="One model per value of a case attribute, for a "
                           "log that mixes several processes. Opens a window "
                           "with the advisor's suggestions and the choice.",
                      disabled=not _split_choices) or (
        _split_choices and st.session_state.pop("_split_requested", False)):
    try:
        _split_rows = _split_suggestions(log_bytes, log_kind, csv_columns,
                                         filter_spec, file_hash)
    except Exception:
        _split_rows = []
    # The advisor's top verdict, for 🧭 Next steps (it ran on this click).
    # Kept with what it ran on: said only for this filter, this log and
    # these columns (`guide.verdict_for`).
    _split_about = _guide.population(filter_spec, file_hash, csv_columns)
    if _split_rows:
        st.session_state["_guide_split_verdict"] = (
            _split_rows[0]["attribute"], _split_rows[0]["verdict"],
            _split_about)
    else:
        st.session_state.pop("_guide_split_verdict", None)
    # Seed the dialog's pick on every open: the committed choice, or — with
    # none set — the advisor's top distinct candidate, so Apply alone
    # takes the suggestion (the maintainer's request).
    _seed = _split_pick
    if _seed == _NONE_OPT:
        for _r in _split_rows:
            if _r["verdict"] == "weak" or _r["similar_to"]:
                continue
            _hit = next((k for k in _split_choices
                         if k == _r["attribute"] or k == f"case:{_r['attribute']}"),
                        None)
            if _hit:
                _seed = _hit
            break
    _win.open_drafts(st.session_state, "split", _SPLIT_WINDOW,
                     seed={"cfg_split_attr": _seed})
    _split_dialog(_split_choices, _seed, _split_rows, _split_about)

# ---- Cost screen: do not spend minutes on a log without asking -------------
# Runs before mining because that is the only moment the choice is still
# open. On a log with a large alphabet or near-unique cases the miner can
# run for minutes, or not finish: one 543k-event log with 274 activities
# did not complete in 900s. The screen is a single pass and its verdict is
# a *reason*, not an ETA — the statistics that rank logs correctly cannot
# time them (docs/miner_performance.md).
try:
    _profile, _risk = _screen_log(log_bytes, log_kind, csv_columns,
                                  filter_spec, file_hash)
except Exception as _read_exc:
    # This is the FIRST full parse of the upload. Anything the readers
    # cannot digest — an encoding, a delimiter, a mis-mapped column, a
    # damaged archive, an XES that is not one — surfaced here as a raw
    # traceback (redacted on Streamlit Cloud). Say what went wrong and
    # where to look, and stop before the views try the same parse again.
    _hints = {
        "csv": "Check the **CSV columns** mapping above (case, activity and "
               "timestamp), and that the file is a delimited text table. "
               "Comma, semicolon, tab and pipe delimiters and UTF-8 / "
               "UTF-16 / Windows-1252 encodings are detected automatically.",
        "xlsx": "Check the **Excel workbook columns** mapping above (case, "
                "activity and timestamp) and the worksheet. The sheet must "
                "be a table with one header row; dates may be Excel dates, "
                "text or serial numbers.",
        "parquet": "Check the **Parquet columns** mapping above (case, "
                   "activity and timestamp). The file must be a flat table "
                   "readable by pyarrow.",
        "zip": "The zip must hold one `.xes` or `.xes.gz` file (folders and "
               "Mac `__MACOSX` entries are ignored).",
        "xes": "The file must be an XES event log — plain `.xes`, `.xes.gz` "
               "or zipped. A CSV renamed `.xes`, or a truncated download, "
               "cannot be read.",
    }
    st.error(
        f"**Could not read `{_html_escape_min(log_name)}`.** "
        f"{type(_read_exc).__name__}: {_read_exc}\n\n"
        f"{_hints.get(log_kind, '')}",
        icon=":material/error:")
    with st.expander("Show technical details"):
        st.code(traceback.format_exc(), language="text")
    st.stop()
# Consent is keyed to the log and the filters — the two things the screen
# actually measures. The noise threshold is deliberately NOT part of it:
# it changes the mined tree, not the log's size or alphabet, so re-asking
# after every threshold nudge would send an already-consented user back to
# the gate instead of re-mining the log they already approved.
# The split attribute is part of it too: a split model is screened per
# value (#167), which is a different question with a different answer.
_screen_fp = _arg_fingerprint(file_hash, filter_spec, split_attribute or "")

# Under a split each value is mined on its own, so each value is screened
# on its own: a log of 55 unrelated services trips the whole-log screen on
# its alphabet although no service does. The whole-log profile still
# feeds the counts and the mapping check below.
_split_screen = None
if split_attribute:
    try:
        _split_screen = _screen_split(log_bytes, log_kind, csv_columns,
                                      filter_spec, split_attribute, file_hash)
    except Exception:
        _split_screen = None        # screened as a whole log instead
_gate_risk = _split_screen.risk if _split_screen is not None else _risk

# activities == cases == variants means every case is one distinct symbol:
# the tell-tale of an activity column pointing at the case id. Checked here
# rather than inside the gate below, because the gate is skipped once the
# user has consented to mine this log — which is exactly when a mis-mapped
# log would otherwise sail through showing plausible, wrong counts and no
# warning at all. The column selectors are seeded once per file hash, so a
# wrong choice is sticky for that file and re-loading it will not reset it.
_degenerate = (_profile.cases > 1
               and _profile.activities == _profile.cases
               == _profile.seq_variants)
if _degenerate:
    _cols_txt = ""
    if log_kind in _TABLE_KINDS and csv_columns:
        _cols_txt = (f" Currently reading case from `{csv_columns[0]}`, "
                     f"activity from `{csv_columns[1]}`.")
    st.error(
        f"**All three of activities, cases and sequences are "
        f"{_profile.cases:,}.** That almost always means the *activity "
        f"column is mapped to the case id* — each case then looks like a "
        f"unique one-step sequence, and every count below is wrong."
        f"{_cols_txt} Fix it in **Log columns & costs…** in the rail.",
        icon=":material/error:",
    )

if _gate_risk.high and st.session_state.get("mine_ok_fp") != _screen_fp:
    st.subheader("Mine a Use Case Map model")
    _full = _profile
    if filter_spec:
        _full, _ = _screen_log(log_bytes, log_kind, csv_columns, (),
                               file_hash)

    def _of_total(now: int, total: int) -> str:
        if not filter_spec or total == now:
            return f"{now:,}"
        return f"{now:,} / {total:,}"

    g1, g2, g3, g4, g5, g6 = st.columns(6)
    g1.metric("Activities", _of_total(_profile.activities, _full.activities),
              help="Kept / original when a log filter is active.")
    g2.metric("Cases", _of_total(_profile.cases, _full.cases))
    g3.metric("Events", _of_total(_profile.events, _full.events))
    g4.metric("Variants",
              _of_total(_profile.seq_variants, _full.seq_variants),
              help="Distinct activity sequences — what drives mining cost.")
    # Nothing is mined yet, so these two have no value to report.
    g5.metric("Maps", "—")
    g6.metric("Nodes", "—")

    if filter_spec:
        st.caption(
            f"Filtered log keeps {_profile.cases / max(_full.cases, 1):.0%} "
            f"of cases and "
            f"{_profile.activities / max(_full.activities, 1):.0%} of "
            "activities.")

    # Which columns these counts were read from. Shown because every number
    # on this panel is only as good as the mapping, and a wrong mapping is
    # otherwise invisible -- it produces plausible-looking counts.
    if log_kind in _TABLE_KINDS and csv_columns:
        st.caption(
            f"Read from — case: `{csv_columns[0]}` · "
            f"activity: `{csv_columns[1]}` · timestamp: `{csv_columns[2]}`"
            f"{_csv_start_caption(csv_columns, _late)}. "
            "Change these in **Log columns & costs…** in the rail."
        )

    # (The degenerate-mapping check runs above, outside this gate, so it is
    # not silenced once the user has consented to mine this log.)
    st.warning(_gate_risk.reason, icon=":material/hourglass_top:")
    if _split_screen is not None:
        # Which values, and how large: the counts above are the whole
        # log's, and the reductions below work on the whole log too.
        _big = _split_screen.high_values
        st.dataframe(
            pd.DataFrame([
                {split_attribute: v,
                 "Cases": _split_screen.profiles[v].cases,
                 "Activities": _split_screen.profiles[v].activities,
                 "Variants": _split_screen.profiles[v].seq_variants}
                for v in sorted(
                    _big, key=lambda v: -_split_screen.profiles[v].activities)
            ]), hide_index=True, width="stretch",
            height=min(38 + 35 * len(_big), 250))
        st.caption(
            f"The model is split by `{split_attribute}`: one model per "
            f"value, so each value is checked on its own. "
            f"{len(_big):,} of {len(_split_screen.profiles):,} values are "
            "over the limits"
            + ("." if len(_big) == len(_split_screen.profiles)
               else "; the others mine quickly."))
    st.markdown(
        "**Reducing the log is the only remedy that keeps the model "
        "usable.** Faster miner settings exist, but on logs like this one "
        "they return a model with every activity and no control flow, "
        "which leaves nothing to cluster or synthesize scenarios from. "
        "Use **Filter the log…** in the sidebar:\n\n"
        "* **Activities by frequency rank** — drops rare activities. They "
        "disappear from the model entirely, and the alphabet shrinks.\n"
        "* **Trace variants by frequency rank** — keeps every activity but "
        "drops rare behaviour. This is usually the bigger win, because the "
        "number of distinct sequences is what drives the cost.\n\n"
        "The counts above update as you filter, so you can see what a "
        "reduction buys before committing to it."
    )

    # One-click reductions for the two conditions that trip the screen. They
    # write into the log filters (shown in the Filter the log… window) rather than a private
    # setting, so the choice is visible where filters live, survives a
    # refresh, and travels with an exported project.
    def _quick_filter(**spec) -> None:
        # Merge onto the filters already in force, never replace them. Two
        # reasons, and the second is not obvious: the variant slider's key
        # embeds a fingerprint of the *upstream* filters, so seeding it from
        # a spec that omits an active activity filter writes the value under
        # a key the live widget never reads — the variant reduction silently
        # does nothing, and the activity one is dropped from the spec that
        # gets re-seeded. Applying "keep 50 activities" then "keep 2000
        # variants" is exactly that case, and it reverted the alphabet.
        merged = {k: v for k, v in (tuple(p) for p in (filter_spec or ()))}
        merged.update(spec)
        pr: Dict[str, Any] = {}
        # ONE RULE FOR BOTH REDUCTIONS, and every bug in this gate came from
        # breaking it: a one-click reduction records *what it selected* in a
        # plain session entry, and never lives in a widget.
        #
        # Two independent reasons, each of which bit once:
        #   * a rank range is relative to a population, and any other filter
        #     moves that population — re-reading "the top 2,000 variants"
        #     after an activity reduction selected every remaining variant,
        #     so the cases it had dropped came back;
        #   * Streamlit owns widget state and may discard it on a rerun that
        #     changes nothing — answering the replay prompt was enough to
        #     reset the activity slider to its full range, which put the
        #     whole alphabet back.
        # Session entries we own are immune to the second, and naming the
        # selection is immune to the first.
        if "variant_ranks" in spec:
            _lo, _hi = spec["variant_ranks"]
            # ``base`` is this click's other filters, minus the rename
            # (already applied before it) and minus any earlier cap (so it
            # cannot nest).
            _base = tuple(sorted(
                (k, v) for k, v in merged.items()
                if k not in ("variant_ranks", "variant_cap", "rename_map")))
            st.session_state["_variant_cap"] = (int(_lo), int(_hi), _base)
        if "activity_ranks" in spec:
            _lo, _hi = spec["activity_ranks"]
            # Ranked on the log the gate is quoting — i.e. with the filters
            # already in force, including a variant reduction applied a
            # moment ago ("the 50 most frequent activities of 224").
            _ranked = _ranked_activities(
                log_bytes, log_kind, csv_columns,
                tuple(sorted(
                    (k, v) for k, v in merged.items()
                    if k != "activity_ranks")),
                file_hash)
            st.session_state["_activity_cap"] = tuple(_ranked[_lo - 1:_hi])
        # The click's own rank range became a cap above; every other filter
        # already in force stays committed as it was (an activity rank range
        # survives a variant reduction, and the other way round).
        for _done in spec:
            merged.pop(_done, None)
        _seed = {k: v for k, v in merged.items()
                 if k not in ("variant_cap", "activity_cap")}
        _apply_filter_spec_to_state(tuple(sorted(_seed.items())), file_hash,
                                    pr)
        # Deliberately NOT consenting to mine here. The re-run re-screens the
        # reduced log: if it now passes both thresholds the gate does not
        # appear and mining just proceeds, and if the *other* condition is
        # still tripped the gate returns to offer that one too.
        st.rerun()

    _quick: List = []
    if _profile.seq_variants > 2500:
        _quick.append((
            f"Keep the 2,000 most frequent variants "
            f"(of {_profile.seq_variants:,})",
            dict(variant_ranks=(1, 2000)),
        ))
    if _profile.activities > 60:
        _quick.append((
            f"Keep the 50 most frequent activities "
            f"(of {_profile.activities:,})",
            dict(activity_ranks=(1, 50)),
        ))
    st.checkbox(
        "Skip replay-based metrics for this log",
        key="auto_metrics_off",
        help="Coverage and traversal counts require replaying the log "
             "against the mined model, which is a second cost on top of "
             "mining. Leave this on for a first look; the metrics can be "
             "turned back on afterwards.",
    )

    # Every way forward on one row, all weighted the same: the reductions
    # are not lesser options than mining as-is, and on a log this size they
    # are usually the better one. A grey secondary button beside a primary
    # would say the opposite.
    _acts = _quick + [(("Mine using my filters"), None)]
    _cols = st.columns(len(_acts))
    for _i, (_label, _spec) in enumerate(_acts):
        _help = ("Apply this to the log filters (Filter the log… in the "
                 "sidebar), then re-check the log." if _spec else
                 "Mine the log as currently filtered — open Filter the log… "
                 "in the sidebar first if you want to reduce it further.")
        # Key on what the button *does*, never on its position. The row's
        # membership changes between renders — once a reduction is applied
        # its button drops out — so an index key silently re-points at a
        # different action, and the click that follows is attributed to
        # whatever now occupies that slot rather than to the button pressed.
        _key = ("gate_mine" if _spec is None
                else "gate_quick_" + "_".join(sorted(_spec)))
        if _cols[_i].button(_label, key=_key, type="primary",
                            width="stretch", help=_help):
            if _spec is None:
                st.session_state["mine_ok_fp"] = _screen_fp
                st.rerun()
            _quick_filter(**_spec)

    if len(_quick) > 1:
        st.caption(
            "Both reductions apply here. Either one re-checks the log "
            "afterwards, so you can apply the second as well before mining.")
    elif _quick:
        st.caption(
            "The reduction appears in **Filter the log…** (sidebar), and "
            "mining starts once the log is under the thresholds.")
    st.stop()

# ---- Replay gate: metrics cost a second pass over the log ------------------
# The model itself is cheap once mined; the replay-based metrics (coverage,
# traversal counts) are a separate pass that on a big log dominates
# everything. Unlike mining, its cost *can* be measured — replay is close
# to linear in cases — so this probes rather than guesses, and only asks
# when the answer is "this will take a while". Most logs finish inside the
# 5s probe and are never interrupted.
# Removing infrequent paths needs the same replay (of the unpruned tree) to
# know how often each branch is walked, so it goes through the same gate. The
# estimate below times that unpruned tree, which is the costly one.
_metrics_wanted = _wants_traversal(overlay_nodes, overlay_edges)
_replay_wanted = _metrics_wanted or bool(prune_spec_wanted)
# What the replay is for, named in the prompts below so a user who only
# asked to remove infrequent paths is not told about "metrics".
_replay_needs = []
if _metrics_wanted:
    _replay_needs.append("the replay-based metrics (coverage, traversal "
                         "counts)")
if prune_spec_wanted:
    _replay_needs.append("the removal of infrequent paths")
_replay_what = " and ".join(_replay_needs)
_replay_what_single = (len(_replay_needs) == 1 and not _metrics_wanted)
_replay_fp = _arg_fingerprint(file_hash, filter_spec, noise_threshold,
                              split_attribute or "")


def _replay_cost() -> Dict[str, Any]:
    """The replay's measured cost: on the whole-log model, or, for a
    split model, per value on that value's own model (#167)."""
    if split_attribute:
        return _replay_estimate_split(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            split_attribute, file_hash)
    return _replay_estimate(log_bytes, log_kind, csv_columns,
                            noise_threshold, filter_spec, file_hash)


_replay_state = st.session_state.get("replay_choice")
_replay_choice = (_replay_state.get("choice")
                  if isinstance(_replay_state, dict)
                  and _replay_state.get("fp") == _replay_fp else None)
# The pre-mining screen's opt-out is a standing "no" until revisited here.
if _replay_choice is None and st.session_state.get("auto_metrics_off"):
    _replay_choice = "drop"
_replay_ok = False

if _replay_wanted:
    if _replay_choice == "go":
        _replay_ok = True
    elif _replay_choice in ("drop", "postpone"):
        # (C) Metrics were switched off, and a metric now needs them. Remind
        # with the estimate rather than silently showing empty counts.
        _est = _replay_cost()
        _c1, _c2 = st.columns([3, 2])
        _c1.info(
            f"{_replay_what[0].upper() + _replay_what[1:]} "
            f"{'is' if _replay_what_single else 'are'} off for this log: "
            f"{'it needs' if _replay_what_single else 'they need'} a replay "
            "of the log on the model, which should take about "
            f"**{_est['estimated_total_s']:.0f}s**.",
            icon=":material/query_stats:")
        if _c2.button("Run the replay now", key="replay_now",
                      width="stretch"):
            st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                 "choice": "go"}
            st.session_state["auto_metrics_off"] = False
            st.rerun()
        if _c2.button("Leave it off", key="replay_leave_off",
                      width="stretch"):
            st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                 "choice": "drop"}
            st.rerun()
    else:
        # (B) Undecided: measure before asking. A completed probe means the
        # real run is about as quick, so it proceeds without interrupting.
        _est = _replay_cost()
        if _est["complete"]:
            _replay_ok = True
            st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                 "choice": "go"}
        else:
            _mins = _est["estimated_total_s"] / 60.0
            _pretty = (f"{_est['estimated_total_s']:.0f} seconds"
                       if _mins < 1.5 else f"about {_mins:.0f} minutes")
            st.warning(
                f"Replaying this log on "
                f"{'the models of the split' if split_attribute else 'the model'}"
                f" is estimated to take **{_pretty}** "
                f"(measured on {_est['sampled_cases']:,} of "
                f"{_est['total_cases']:,} cases). Roughly "
                f"{_est['noise_rate'] * 100:.0f}% of the sampled cases did "
                "not fit the model. The model below is already mined — the "
                f"replay is only needed for {_replay_what}. Time metrics "
                "such as sojourn are read straight from the log and are "
                "computed either way.",
                icon=":material/timer:")
            _b1, _b2, _b3 = st.columns(3)
            if _b1.button("Run the replay", width="stretch",
                          key="replay_go"):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "go"}
                st.rerun()
            if _b2.button("Skip the replay", width="stretch",
                          key="replay_drop",
                          help="Leave out what needs it (the replay-based "
                               "metrics, the removal of infrequent paths). "
                               "The model, scenarios and exports all still "
                               "work."):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "drop"}
                st.rerun()
            if _b3.button("Not now", width="stretch", key="replay_later",
                          help="Skip for the moment. You will be asked "
                               "again when something needs the replay."):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "postpone"}
                st.rerun()

# The pruning actually in force: it needs the replay. A split model and the
# Family / Compare models are pruned too, each from its own cases.
prune_spec: Tuple = prune_spec_wanted if _replay_ok else ()

# ---- Custom decomposition window (#193) --------------------------------------
# Drawn here, before mining, so a mining failure cannot keep it shut; its
# preview cuts the same (cached) tree the Model view mines.
if st.session_state.pop("_decomp_requested", False):
    try:
        _, _decomp_tree = _model_tree(log_bytes, log_kind, csv_columns,
                                      noise_threshold, filter_spec,
                                      file_hash, prune_spec)
    except Exception:
        _decomp_tree = None
    _decomp_window(_decomp_tree, bool(split_attribute))

# ---- Mine UCM (for Model tab) ----------------------------------------------
# The status box shows the phases while they run. Once mining is done it
# says only "Done." and costs a line above every view (#269): it is
# cleared. A failure leaves it, with the error below.
_mine_status_slot = st.empty()
try:
    with _mine_status_slot.status("Mining UCM...", expanded=True) as status:
        if (prune_spec and not split_attribute
                and st.session_state.get("_prune_warm_fp") != _replay_fp):
            # The unpruned tree's replay, with progress: _pruned_tree needs
            # it and, being cached, cannot report progress itself. Once per
            # log + filter + noise threshold in a session, not on every
            # rerun: even as a cache hit this call unpickles the whole parse
            # table, which grows with the log, only to throw it away.
            status.update(label="Replaying the log to measure each path...")
            _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                         filter_spec, file_hash,
                         _progress=_ProgressUI(status), prune_spec=())
            st.session_state["_prune_warm_fp"] = _replay_fp
        # The replay table is shared with the Scenarios view: both need
        # the same parses, and on a big log that is the dominant cost.
        # Built only when something will actually consume it.
        _shared_parses = (
            _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                         filter_spec, file_hash,
                         _progress=_ProgressUI(status),
                         prune_spec=prune_spec)
            if _replay_ok and _metrics_wanted and not split_attribute
            else None
        )
        if split_attribute:
            # The split miner replays whenever a replay-based metric is
            # asked for; with the replay declined, they are not asked for.
            _split_nodes, _split_edges = (
                (overlay_nodes, overlay_edges) if _replay_ok
                else _without_traversal(overlay_nodes, overlay_edges))
            mined = _mine_split(
                log_bytes, log_kind, csv_columns, split_attribute,
                decomposition_spec, resource_attribute,
                effective_min_support, noise_threshold,
                _split_nodes, _split_edges,
                file_hash, filter_spec,
                _status=status,
                _progress=_ProgressUI(status),
                prune_spec=prune_spec,
                cost_columns=cost_columns,
                calendar_json=clock_calendar_json,
            )
        else:
            mined = _mine(
                log_bytes, log_kind, csv_columns,
                decomposition_spec, resource_attribute,
                effective_min_support, noise_threshold,
                overlay_nodes, overlay_edges,
                file_hash, filter_spec,
                compute_traversal=_replay_ok,
                _status=status,
                _parses=_shared_parses,
                _progress=_ProgressUI(status),
                prune_spec=prune_spec,
                cost_columns=cost_columns,
                calendar_json=clock_calendar_json,
            )
        status.update(label="Done.", state="complete")
    _mine_status_slot.empty()
except Exception as exc:
    st.error(f"Mining failed: {type(exc).__name__}: {exc}")
    with st.expander("Show technical details"):
        st.code(traceback.format_exc(), language="text")
    st.stop()

# ---- Family staleness, hoisted out of the Family view ----------------------
# V3 rendered every tab body on every rerun, so the Family tab's
# staleness check ran even while you were looking at Compare. V4 renders
# one view at a time, so the half of that check which depends on
# always-rendered sidebar settings has to run out here — otherwise
# changing the noise threshold while on Compare would leave it showing a
# family mined with the old one.
#
# Only that half: the family-specific settings (attributes, min cases,
# bins) live inside the Family view and cannot change while you are
# elsewhere, so the Family view keeps its own full-fingerprint check.
# ``family_fp`` is deliberately left in place — the Family view compares
# against it to tell "settings changed, re-mine" apart from "nothing
# mined yet".
# One record of everything a family is mined from but its partition
# (ucm_app/family_id.py, #337): this guard and the Cells tab's own
# fingerprint are both derived from it, so that neither can lack an input
# the other has. A new mining input is a new field there.
_family_base = _famid.Base(
    log_hash=file_hash, log_kind=log_kind, csv_columns=csv_columns,
    filter_spec=filter_spec, noise_threshold=noise_threshold,
    decomposition_spec=decomposition_spec, prune_spec=prune_spec,
    resource_attribute=resource_attribute,
    min_support=effective_min_support, overlay_nodes=overlay_nodes,
    overlay_edges=overlay_edges, replay=_replay_ok,
    cost_columns=cost_columns, calendar_json=clock_calendar_json)
_family_base_fp = _famid.base_fingerprint(_family_base)
if st.session_state.get("family_base_fp") not in (None, _family_base_fp):
    st.session_state.pop("family_result", None)
st.session_state["family_base_fp"] = _family_base_fp

# ---- The log card and the view bar (V7, #187) ------------------------------
_n_attrs = 0
try:
    _n_attrs = len(_detect_family_attributes(
        log_bytes, log_kind, csv_columns, filter_spec, file_hash))
except Exception:
    # Attribute detection is best-effort context for the log card; a log
    # without usable case attributes is normal, and a failure here must
    # never stop the app from rendering.
    pass
# Active filters, not counting a rename (it changes names, not cases).
_n_filters = len([_p for _p in _filter_summary(
    tuple((k, v) for k, v in filter_spec if k != "rename_map")).split(", ")
    if _p])
_chips = f'<span class="pm-log__chip">{_html_escape_min(log_kind.upper())}</span>'
if resource_attribute:
    if _log_cols is None or _performer_in_log(resource_attribute, _log_cols):
        _chips += (f'<span class="pm-log__chip">'
                   f'{_html_escape_min(resource_attribute)} ✓</span>')
    else:
        _chips += ('<span class="pm-log__chip pm-log__chip--flt" title="No '
                   'event carries this attribute, so the map has no '
                   'performers: pick another in Log columns &amp; costs…">'
                   f'{_html_escape_min(resource_attribute)} ✗</span>')
_chips += (f'<span class="pm-log__chip pm-log__chip--n">{_n_attrs} case '
           f'attr{"s" if _n_attrs != 1 else ""}</span>')
if dict(filter_spec).get("pseudonymise"):
    _chips += ('<span class="pm-log__chip pm-log__chip--flt" title="Case IDs, '
               'people and chosen attributes show as pseudonyms (Filter the '
               'log… › Privacy)">pseudonymised</span>')
if _n_filters:
    _chips += (f'<span class="pm-log__chip pm-log__chip--flt">{_n_filters} '
               f'filter{"s" if _n_filters != 1 else ""} on</span>')
_rail_card.markdown(
    f'<div class="pm-log">'
    f'<div class="pm-log__name">{_html_escape_min(log_name)}</div>'
    f'<div class="pm-log__meta">{mined["n_cases"]:,} cases &nbsp;·&nbsp; '
    f'{mined["n_events"]:,} events &nbsp;·&nbsp; '
    f'{mined["n_activities"]:,} activities</div>'
    f'<div class="pm-log__chips">{_chips}</div>'
    f'</div>',
    unsafe_allow_html=True,
)

# A view switch requested from elsewhere in the page (Pin to a dashboard,
# an Export menu entry) arrives as `goto_view`, set on the previous run.
_views.apply_request(st.session_state)
def _guide_button(layout: str) -> None:
    """🧭 Next steps, as the view bar's last group (#194)."""
    with st.container(horizontal=True, gap="small",
                      key=f"guide_pair_{layout}"):
        st.button("Next steps", icon="🧭", key=f"guide_btn_{layout}",
                  width="stretch" if layout == "narrow" else "content",
                  on_click=lambda: st.session_state.update(
                      _guide_requested=True, _guide_stage="now"),
                  help="What to try next, from this log and what you have "
                       "done so far. Suggests only: nothing changes until "
                       "you click.")
        _tutui.button(layout)


# The tutorial (#293): check the running mission before the bar is drawn,
# so its button counts a mission completed by this run.
# What the script holds here, for the facts of the tutorial and of Next
# steps (#317): said once, by name, rather than read from the script's
# globals wherever a fact is computed. The dashboards are gathered further
# down, after the view bar; the record is completed there.
_log_here = _inputs.OpenLog(
    log_bytes=log_bytes, log_kind=log_kind, csv_columns=csv_columns,
    log_hash=file_hash, log_name=log_name, filter_spec=filter_spec)
_run_here = _guide.Run(
    log=_log_here,
    mined=mined, noise_threshold=noise_threshold, prune_spec=prune_spec,
    resource_attribute=resource_attribute, cost_columns=cost_columns,
    cost_candidates=tuple(_cost_detected or ()),
    clock_calendar_json=clock_calendar_json,
    split_attribute=split_attribute, overlay_heatmap=overlay_heatmap,
    notation=notation)
try:
    _tutui.tick(_tutui.facts(_tut_host, _run_here))
except Exception:  # the tutorial must never break the app
    pass
with _viewbar_slot:
    _view = _views.render_bar(guide=_guide_button)
st.session_state.setdefault("_guide_views_seen", set()).add(_view)

with st.sidebar:
    # ---- The project: the whole session's settings (docs/sessions.md) -----
    # Gathered on every run (the drift guards read this gather), into the
    # registry-validated config; the Save… window (#189) offers it as files.
    # The dashboards snapshot is produced by the bridge in the main area (always
    # mounted); the Save UI just reads it.
    _dash_snapshot = (st.session_state.get("dashboards_snapshot")
                      if _BRIDGE_OK else None)
    _run_here = _run_here._replace(dash_snapshot=_dash_snapshot)
    _proj_doc = _proj_error = None
    try:
        # Every parameter bound to one widget in the registry is read
        # generically (live key, sticky mirror, pending restore slot; #174);
        # the dict below is the custom remainder.
        _proj_values = {
            **_sessions.gather_bound(
                st.session_state, st.session_state.get("_project_restore")),
            "decomposition": decomposition_spec,
            # What the controls ask for, not what is in force: a replay the
            # user declined must not erase the setting from the project.
            "prune_min_cases": int(prune_spec_wanted[0]
                                   if prune_spec_wanted else 0),
            "prune_min_share": float(prune_spec_wanted[1]
                                     if prune_spec_wanted else 0.0),
            # The checkbox itself, so it survives both thresholds at 0.
            "prune_drop_cases": bool(_prune_drop),
            "resource_attribute": resource_attribute,
            # Mined this session (a flag keyed by the log).
            "handover_mined": bool(st.session_state.get(
                _handover_flag(file_hash))),
            # The cost columns as chosen (an empty list is "none").
            "cost_columns": list(log_cost_columns),
            # The picks, not the replay-off fallbacks — see the comment at
            # the opt-out checkbox.
            "overlay_nodes": list(overlay_nodes_picked),
            "overlay_edges": list(overlay_edges_picked),
            "overlay_replay": bool(replay_enabled),
            "overlay_heatmap": bool(overlay_heatmap),
            "overlay_heatmap_scope": overlay_heat_scope,
            "overlay_heat_palette": _heat_palette_now(),
            "filter_spec": filter_spec_saved,
            "csv_columns": list(csv_columns) if csv_columns else None,
            "family_attrs": list(st.session_state.get("cfg_family_attrs", [])),
            "family_include_values": st.session_state.get(
                "cfg_family_include_values"),
            "family_dedup": bool(st.session_state.get(
                "cfg_family_dedup", False)),
        }
        # A sample only if it IS the sample: same name and same bytes. An
        # upload that happens to share a sample's file name stays an upload
        # (a settings-only resume would otherwise attach the sample).
        _proj_source = ("sample"
                        if any(p.name == log_name
                               and _sample_fingerprint(
                                   str(p), p.stat().st_mtime) == file_hash
                               for p in samples)
                        else "upload")
        _proj_doc = _sessions.ProjectDoc(
            log=_sessions.LogRef(
                source=_proj_source, name=log_name, kind=log_kind,
                sha256=file_hash,
                csv_columns=list(csv_columns) if csv_columns else None),
            config=_sessions.collect(_proj_values),
            dashboards=_dash_snapshot,
            # The tutorial's progress is added in the Save… window, and
            # only when its box is ticked (#299).
            app_version=_version)
    except Exception as _proj_exc:  # never let this break the rail
        _proj_error = _proj_exc
    _save_ctx = dict(filter_spec=filter_spec, csv_columns=csv_columns,
                     dropped=tuple(mined.get("dropped_case_ids") or ()))
    _save_asked = st.session_state.pop("_save_requested", False)
    if st.session_state.get("_guide_requested") and not _save_asked:
        # Next steps is opened just below, in this run: a Save… window
        # that is only being kept open gives way to it (Streamlit shows
        # one window at a time, and the second call raises).
        st.session_state.pop(_SAVE_OPEN, None)
    if _save_asked or st.session_state.get(_SAVE_OPEN):
        if _proj_doc is None:
            st.session_state.pop(_SAVE_OPEN, None)
            st.warning(f"Project save unavailable: {_proj_error}")
        else:
            _save_dialog(_proj_doc, _dash_snapshot, requested=_save_asked,
                         ctx=_save_ctx)
    # 🧭 Next steps (#194): the project's fingerprint says what is unsaved.
    try:
        st.session_state["_guide_cfg_fp"] = _arg_fingerprint(
            _json.dumps(_proj_doc.config, sort_keys=True, default=str)
            if _proj_doc is not None else "")
    except Exception:
        pass
    if st.session_state.pop("_guide_requested", False):
        st.session_state.pop("_tut_requested", None)
        _guideui.dialog(_guide_facts(_run_here), _view)
    elif st.session_state.pop("_tut_requested", False) and not (
            _save_asked or st.session_state.get(_SAVE_OPEN)):
        _tutui.dialog(_tut_host)

# ---- Views -----------------------------------------------------------------
# What a view is for sits behind the "?" of its first line (#269): as a
# paragraph under the heading it pushed the Model view's diagram off the
# first screen.
_VIEW_ABOUT = {
    "Model": (
        "Inductive-mine a Use Case Map (UCM) from the loaded event log, "
        "preview it in UCM or BPMN notation (click a stub to navigate its "
        "sub-maps), and download the vector SVG, a raster PNG, or the "
        "jUCMNav `.jucm`. Synthesize executable scenarios and mine "
        "attribute-partitioned model families in the other views. "
        f"{_version_text} — by [Daniel Amyot](https://damyot.github.io/), "
        "University of Ottawa, Canada."),
}
st.markdown(
    f'<div class="pm-viewhead">{_view}</div>', unsafe_allow_html=True,
)
# 🧭 Next steps (#194): this run's facts — read by the window, by the
# panel under each view's title and by the panels in the windows (on the
# next run, since those are drawn before this point).
try:
    st.session_state["_guide_facts_last"] = _guide_facts(_run_here)
    st.session_state["_guide_facts_for"] = _run_here.population
except Exception:
    # No facts for this run: the panels show nothing rather than the
    # advice of an earlier run on the same log.
    st.session_state.pop("_guide_facts_last", None)
    st.session_state.pop("_guide_facts_for", None)
# Data quality (#348), under the log's card, with this run's facts.
_dqui.draw(_quality_slot, _log_here, resource_attribute)
# The tutorial's mission, when one is running (#296): above the view.
try:
    _tutui.strip(st.session_state.get("_tut_facts_last") or {}, _tut_host)
except Exception:  # the tutorial must never break a view
    pass
_guideui.inline(_view, here=_view)

# ===== Model view ==========================================================
# The mined model: its counts, the toolbar, the diagram and the downloads.
# The view is ucm_app/model_ui.py (#313); here, what the script hands it.
# The mining itself stays above: every view reads its result.
# (model_ui — moved to ucm_app/model_ui.py)

if _view == "Model":
    _modelui.view(_modelui.Inputs(
        log=_log_here,
        mined=mined, about=_VIEW_ABOUT, filter_totals=_filter_totals,
        late_starts=_late, resource_attribute=resource_attribute,
        split_attribute=split_attribute, cost_columns=cost_columns,
        currency=currency, clock=clock, prune_spec=prune_spec,
        prune_spec_wanted=prune_spec_wanted, replay_enabled=replay_enabled,
        decomposition_preset=decomposition_preset, notation=notation,
        style=style, overlay_nodes=overlay_nodes, overlay_edges=overlay_edges,
        overlay_heatmap=overlay_heatmap,
        overlay_heatmap_global=overlay_heatmap_global,
        model_heat=_model_heat_kwargs,
        handover=lambda: _homodel.network(
            _log_here, mined, noise_threshold, prune_spec, resource_attribute,
            cost_columns, clock_calendar_json)))


# ===== Scenarios view =====================================================
# Scenarios synthesized from the variants, their conditions and their
# simulation. The view, the synthesis and the simulation are
# ucm_app/scenarios_ui.py (#313); here, what the script hands it.
# (scenarios_ui — moved to ucm_app/scenarios_ui.py)

if _view == "Scenarios":
    _scnui.view(_scnui.Inputs(
        log=_log_here,
        mined=mined, noise_threshold=noise_threshold, prune_spec=prune_spec,
        resource_attribute=resource_attribute,
        effective_min_support=effective_min_support, cost_columns=cost_columns,
        currency=currency, decomposition_preset=decomposition_preset,
        decomposition_spec=decomposition_spec, split_attribute=split_attribute,
        style=style, overlay_heatmap=overlay_heatmap))


# ===== Family view ========================================================
# One model per value of one or two case attributes: the cells, a
# comparison of two, the report. The view, the family's mining and its
# renderings are ucm_app/family_ui.py (#313); here, what the script hands it.
# (family_ui — moved to ucm_app/family_ui.py)

if _view == "Family":
    _famui.view(_famui.Inputs(
        log=_log_here,
        noise_threshold=noise_threshold, prune_spec=prune_spec,
        replay_ok=_replay_ok, resource_attribute=resource_attribute,
        effective_min_support=effective_min_support,
        decomposition_spec=decomposition_spec, cost_columns=cost_columns,
        currency=currency, clock_calendar_json=clock_calendar_json,
        notation=notation, style=style, overlay_nodes=overlay_nodes,
        overlay_edges=overlay_edges, overlay_heatmap=overlay_heatmap,
        overlay_heat_scope=overlay_heat_scope, view_heat_args=_view_heat_args,
        family_base=_family_base))

# ===== Organisation view (#198) ============================================
# Who does the work and who hands it to whom. The view is
# ucm_app/organisation_ui.py (#313, the first view to leave the script);
# here, what the script hands it.
# (organisation_ui — moved to ucm_app/organisation_ui.py)

if _view == "Organisation":
    _orgui.view(_orgui.Inputs(
        log=_log_here,
        mined=mined, noise_threshold=noise_threshold, prune_spec=prune_spec,
        resource_attribute=resource_attribute, cost_columns=cost_columns,
        log_cost_columns=log_cost_columns, currency=currency,
        clock_calendar_json=clock_calendar_json,
        split_attribute=split_attribute))

# ===== Dashboards view =====================================================
# Widgets over the filtered log, computed in the browser. The view and its
# cached functions are ucm_app/dashboards_ui.py (#313, the first view that
# was script body); here, what the script hands it and what it keeps: the
# fact table the page was built from (``_ft``, read by the parity corpus).


def _dash_family_report() -> str:
    """The mined family's statistics report for the session report's
    Family section, "" when no family is mined for this log."""
    # Fold the mined family's statistics report into the session report as
    # a Family section (only when a family has been mined for this log).
    # The report is a self-contained HTML doc (families/report.py); the
    # client-built session report embeds it whole in an <iframe>. Cached
    # per (family, style) via _build_family_report.
    _family_report_html = ""
    _fam = st.session_state.get("family_result")
    if _fam and _fam.get("stats") is not None:
        _fr_bytes, _fr_err = _build_family_report(
            st.session_state.get("family_fp", ""), style,
            _fam["family"], _fam["stats"], currency=currency,
            **_view_heat_args(),
        )
        if _fr_bytes is not None:
            _family_report_html = _fr_bytes.decode("utf-8")
    return _family_report_html


if _view == "Dashboards":
    _ft = _dashui.view(_dashui.Inputs(
        log=_log_here,
        mined=mined, noise_threshold=noise_threshold, prune_spec=prune_spec,
        resource_attribute=resource_attribute, cost_columns=cost_columns,
        currency=currency, clock_calendar_json=clock_calendar_json,
        split_attribute=split_attribute, replay_ok=_replay_ok,
        theme=_theme, model_heat=_model_heat_kwargs(),
        family_report=_dash_family_report, dashboards_key=_dash_key))
