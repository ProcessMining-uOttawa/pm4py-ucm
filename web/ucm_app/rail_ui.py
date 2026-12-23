"""The rail (the sidebar; out of the app script with #313): the log's
card and its buttons, the mining settings, the performers and costs, the
clock, the performance overlay, and the foot.

The rail is where a run's settings are read from their widgets. The app
script calls :func:`rail` once per run and binds what it returns under
the names its code has always used: every view, the mining and the Save
window read those. The rail reads nothing else of the script, so this
module imports without the app. Nothing is kept in a module variable.
"""
from __future__ import annotations

from typing import Any, List, NamedTuple, Optional, Tuple
import json as _json

from pm4py_ucm.util import privacy as _privacy_lib
import streamlit as st

from ucm_app import calwin as _calwin
from ucm_app import costwin as _costwin
from ucm_app import decomp as _decomp
from ucm_app import filterwin as _fw
from ucm_app import windows as _win
from ucm_app.calendar_ui import _calwin_describe
from ucm_app.calwin import KEY as _CAL_KEY
from ucm_app.columns_ui import _RES_CUSTOM_DEFAULT
from ucm_app.columns_ui import _RES_OPTS
from ucm_app.constants import _LOGO_PATH
from ucm_app.constants import _RES_BUILTIN
from ucm_app.constants import _RES_OTHER
from ucm_app.constants import _TABLE_KINDS
from ucm_app.constants import _performer_for_log
from ucm_app.costmodel_ui import _active_cost_model
from ucm_app.costmodel_ui import _cm_effective_columns
from ucm_app.decomp_ui import _decomp_choice_changed
from ucm_app.decomp_ui import _decomp_edit
from ucm_app.decomp_ui import _decomp_ops_reset
from ucm_app.logdata import _load_log_df
from ucm_app.logdata import _log_is_interval
from ucm_app.logdata import _privacy_mapping
from ucm_app.logio import _html_escape_min
from ucm_app.mining import _cost_column_options
from ucm_app.mining import _prune_spec
from ucm_app.overlay_ui import _HEAT_SCOPES
from ucm_app.projects_ui import _open_dialog
from ucm_app.overlay_ui import _open_overlay_window
from ucm_app.state import _seed_choice
from ucm_app.state import _sticky
from ucm_app.state import _sticky_get
from ucm_app.state import _sticky_save
from ucm_app.ui import _image


class Inputs(NamedTuple):
    """What the rail needs of the script."""
    #: the library's version, for the rail's head
    version: str
    #: the kind of pre-release, or nothing
    prerelease: Any


class Rail(NamedTuple):
    """What a run's rail settled: the settings read from its widgets, and
    the places it left for the script to fill later in the run (the log's
    card, the filters' summary, the split)."""
    cost_detected: List[str]    # the cost columns found in the log
    #: The log's columns (a frozenset), or None when they cannot be read.
    log_cols: Any
    min_support_disabled: bool
    prune_drop: bool    # drop the cases of a pruned path
    #: A place the script fills later in the run.
    rail_card: Any
    #: A place the script fills later in the run.
    split_slot: Any
    #: A place the script fills later in the run.
    transforms_slot: Any
    #: A place the script fills later in the run: under the card.
    quality_slot: Any
    clock: str    # "wall" or "working"
    clock_calendar_json: str    # the calendar on the working clock, else ""
    cost_columns: Tuple[str, ...]    # as priced: the cost model's column too
    cost_model_dict: Any    # the committed cost model, or nothing
    currency: str
    decomposition_preset: str    # the Decomposition box
    log_cost_columns: Tuple[str, ...]    # the log's own
    min_support: float
    noise_threshold: float
    notation: str    # "UCM" or "BPMN"
    #: As applied, less what needs the replay when it did not run.
    overlay_edges: Tuple[str, ...]
    overlay_edges_picked: Tuple[str, ...]    # as applied
    overlay_heat_scope: str
    overlay_heatmap: bool
    overlay_heatmap_global: bool
    #: As applied, less what needs the replay when it did not run.
    overlay_nodes: Tuple[str, ...]
    overlay_nodes_picked: Tuple[str, ...]    # as applied
    prune_spec_wanted: Tuple    # the pruning asked for
    replay_enabled: bool
    resource_attribute: str    # the performer attribute, "" for none


#: The foot of the rail. The docs are on `next` until 0.10 is released.
_DOCS_NEXT_URL = ("https://github.com/ProcessMining-uOttawa/pm4py-ucm/"
                  "blob/next/docs")


# The footer's offer of the corresponding source (AGPL section 13, for the
# code adapted from PM4Py): ucm_app/source_offer.py decides where it points
# and how sure it is; the licence link follows the same revision.
from ucm_app import source_offer as _source_offer  # noqa: E402

_SOURCE = _source_offer.find()


def _footer_html(offer: "_source_offer.SourceOffer") -> str:
    """The foot of the rail for a source offer: the as-is line with the
    licence of that revision, the privacy and accessibility pages, and the
    source link with its caveat when the offer is not fully verified."""
    from html import escape
    note = f" ({escape(offer.note)})" if offer.note else ""
    return (
        '<div class="pm-foot">Research software, provided as is, without '
        f'warranty (<a href="{escape(offer.licence_url, quote=True)}" '
        'target="_blank" rel="noopener">GPL-3.0</a>).<br>'
        f'<a href="{_DOCS_NEXT_URL}/privacy.md" target="_blank" '
        'rel="noopener">Privacy</a> · '
        f'<a href="{_DOCS_NEXT_URL}/accessibility.md" target="_blank" '
        'rel="noopener">Accessibility</a> · '
        f'<a href="{escape(offer.url, quote=True)}" target="_blank" '
        f'rel="noopener">Source code and licences</a>{note}</div>')


_RAIL_FOOTER_HTML = _footer_html(_SOURCE)


def _rail(inputs: "Inputs") -> "Rail":
    """The rail, as the script drew it; what the script reads of it."""
    (_version, _PRERELEASE) = inputs
    with st.sidebar:
        # Brand at the top of the rail — the app's name (→ repo), the version
        # actually running (→ that release's notes), and the attribution. The
        # design carries the identity here rather than in a main-area title.
        _repo_url = "https://github.com/ProcessMining-uOttawa/pm4py-ucm"
        _release_url = f"{_repo_url}/releases/tag/v{_version}"
        if _LOGO_PATH.is_file():
            # Compact brand mark, centred by placing it in the middle of three
            # columns (st.image has no align option, and a fixed-width image
            # otherwise hugs the rail's left edge). The 1:2:1 split renders the
            # logo at ~half the rail width (~120 px).
            _lc = st.columns([1, 2, 1])
            with _lc[1]:
                # Through _image: st.image writes no text alternative.
                _image(_LOGO_PATH.read_bytes(), "PM4Py-UCM")
        else:  # fallback to the wordmark if the asset is missing
            st.markdown(
                f'<div class="pm-brand">'
                f'<a href="{_repo_url}" target="_blank" rel="noopener">'
                f'PM4Py-UCM</a></div>', unsafe_allow_html=True,
            )
        st.markdown(
            f'<div class="pm-byline" style="text-align:center">'
            f'<a href="{_release_url}" target="_blank" rel="noopener">'
            f'v{_html_escape_min(_version)}</a>. '
            f'<a href="https://damyot.github.io/" target="_blank" '
            f'rel="noopener">Daniel Amyot</a>, uOttawa, 2026</div>',
            unsafe_allow_html=True,
        )
        if _PRERELEASE:
            st.markdown(
                f'<div style="text-align:center"><span class="pm-pre" '
                f'title="A {_PRERELEASE} of the next version: features and '
                f'saved projects may still change.">Pre-release · '
                f'{_PRERELEASE}</span></div>', unsafe_allow_html=True)
        # The deployment's inductive miner, when it is the fast one (chosen
        # once by ucm_app/miner_choice.py before the rail is drawn): said
        # under the version, where a visitor of the staging app looks.
        from pm4py_ucm.algo.discovery import miner as _miner
        if _miner.fast_miner_active():
            st.markdown(
                '<div style="text-align:center"><span class="pm-pre" '
                'title="This deployment mines with pm4py-ucm\'s fast inductive '
                'miner, which returns the same process trees as PM4Py\'s.">'
                'Fast inductive miner</span></div>', unsafe_allow_html=True)
        # The log card (V7, #187): what is open. Filled in further down, once
        # the log is read and mined; until then it says no log is open.
        _rail_card = st.empty()
        _rail_card.markdown(
            '<div class="pm-log pm-log--empty"><div class="pm-log__name">'
            'No log open</div><div class="pm-log__meta">Open a sample, your own '
            'log or a saved project.</div></div>', unsafe_allow_html=True)
        # Data quality (#348): what reading the log did to it, right under
        # its card. Filled once the log is read and this run's facts are in.
        _quality_slot = st.container()
        # Open… (#188): samples, your own log and saved projects in one window.
        # Save… joins it with #189.
        _rail_open, _rail_save = st.columns(2)
        if _rail_open.button("Open…", icon=":material/folder_open:",
                             type="primary", width="stretch", key="open_btn",
                             help="Open a bundled sample, your own log or a "
                                  "saved project.") or st.session_state.pop(
                                      "_open_requested", False):
            _open_dialog()
        # Save… (#189): the window needs the whole session's settings, which are
        # gathered at the end of the rail, so the click only asks for it here.
        _rail_save.button(
            "Save…", icon=":material/save:", width="stretch", key="save_btn",
            disabled="log_bytes" not in st.session_state,
            on_click=lambda: st.session_state.update(_save_requested=True),
            help="Save the project, share it with its log, export a Python "
                 "pipeline or the filtered log.")
        # Log columns, performers & costs… (#191): what the log's attributes
        # mean. Like Save…, the click asks for the window, drawn once the log's
        # columns are known.
        st.button(
            "Log columns & costs…", icon=":material/table_chart:",
            width="stretch", key="cols_btn",
            disabled="log_bytes" not in st.session_state,
            on_click=lambda: st.session_state.update(_cols_requested=True),
            help="Which column holds what, who performs the activities (the "
                 "map's components), and the cost columns.")
        # Cost model… (#175 stage 1): rates, fixed costs, working hours. Drawn,
        # like the columns window, once the log is read.
        _cm_now = st.session_state.get(_costwin.KEY)
        st.button(
            "Cost model (on)…" if _costwin.active(st.session_state)
            else "Cost model…", icon=":material/payments:",
            width="stretch", key="cm_btn",
            disabled="log_bytes" not in st.session_state,
            on_click=lambda: st.session_state.update(_cm_requested=True),
            help="Hourly rates per role and resource, fixed costs per activity "
                 "and working hours: what each event costs. "
                 + (_costwin.describe(_cm_now) + "." if _cm_now else
                    "None yet: costs come from the log's own columns."))
        # Business calendar… (#175 stage 2) and the app-wide clock: one switch
        # for every duration the app measures.
        _cal_now = st.session_state.get(_CAL_KEY)
        st.button(
            "Business calendar…", icon=":material/calendar_month:",
            width="stretch", key="cal_btn",
            disabled="log_bytes" not in st.session_state,
            on_click=lambda: st.session_state.update(_cal_requested=True),
            help="Working time per weekday, holidays and a time zone. "
                 + (_calwin_describe(_cal_now) if _cal_now else
                    "None yet: durations count every hour."))
        if _cal_now:
            st.session_state.setdefault(_calwin.CLOCK_KEY, "wall")
            st.segmented_control(
                "Durations", list(_calwin.CLOCKS), key="cfg_clock",
                format_func=lambda c: _calwin.CLOCKS[c], required=True,
                width="stretch",
                help="Every duration in the app (the Model, Family, "
                     "Organisation and Dashboards views), measured around the "
                     "clock or in the business calendar's working time "
                     "(shown in work-h). Dates, and the log filters, stay on "
                     "the calendar.")
        # Slot for the two pre-mining transforms (activity rename + log
        # filters): log-level windows, so they sit under the card, in the order
        # they apply. They are *rendered* later — they need the loaded log,
        # which the log-source section provides further down — and a container
        # reserves the position now.
        _transforms_slot = st.container()
        st.header(":material/conversion_path: Inductive miner")
        st.session_state.setdefault("cfg_noise", 0.2)   # default; a project overrides
        noise_threshold = st.slider(
            "Noise threshold", min_value=0.0, max_value=1.0,
            step=0.05, key="cfg_noise",
            help=(
                "IMf threshold. 0.0 = classic Inductive Miner. "
                "0.2 is a common practical default."
            ),
        )

        # One control that both discloses the section and switches it on: shut
        # and off, or open and on (as the V6 Log filters section was).
        # The three settings are only rendered while it is open, and Streamlit
        # drops the state of a widget it does not render, so they are mirrored
        # with _sticky: closing the section and opening it again brings back
        # the thresholds that were set.
        st.session_state.setdefault("cfg_prune_on", False)
        _prune_on = st.checkbox(
            ":material/content_cut: Infrequent paths", key="cfg_prune_on",
            help="Remove from the mined model the paths few cases take. "
                 "Opening this shows the thresholds; closing it switches the "
                 "removal off and remembers them. It applies to every view "
                 "(Model, Scenarios, Family, Compare, Dashboards).",
        )
        _prune_share_pct, _prune_min_cases = 0, 0
        _prune_drop = bool(_sticky_get("cfg_prune_drop", False))
        if _prune_on:
            _sticky("cfg_prune_share", lambda: 0)
            _prune_share_pct = st.slider(
                "Minimum branch share (%)", min_value=0, max_value=50, step=1,
                key="cfg_prune_share",
                help=(
                    "Removes from the mined model every branch taken less often "
                    "than this at its decision point: a branch of a choice, a "
                    "rarely taken skip, or a rarely taken repeat of a loop. Forks "
                    "and joins left with one branch disappear, and so does an "
                    "optional parallel branch that is almost never taken. The most "
                    "frequent branch of a choice is always kept. 0 = off.\n\n"
                    "Unlike the noise threshold, this acts on the finished model, "
                    "using how often the log actually walks each branch, so the "
                    "structure of what remains does not change. In a split model "
                    "and in the Family view, every model is judged on "
                    "its own cases."
                ),
            )
            _sticky_save("cfg_prune_share")
            _sticky("cfg_prune_cases", lambda: 0)
            _prune_min_cases = st.number_input(
                "Minimum cases per branch", min_value=0, step=1,
                key="cfg_prune_cases",
                help=(
                    "Also removes a branch that fewer than this many cases take, "
                    "whatever its share. Useful against a branch that is half of "
                    "a decision only a handful of cases ever reach. 0 = off."
                ),
            )
            _sticky_save("cfg_prune_cases")
            _sticky("cfg_prune_drop", lambda: False)
            _prune_drop = st.checkbox(
                "Drop the cases on removed paths", key="cfg_prune_drop",
                disabled=not (_prune_min_cases or _prune_share_pct),
                help=(
                    "What happens to the cases that took a removed path.\n\n"
                    "**Off (keep):** they stay in the log. They no longer fit the "
                    "model exactly, which the fit note reports, and their counts "
                    "land on the closest remaining path.\n\n"
                    "**On (drop):** they are left out, as a log filter would do. "
                    "The removal then makes no remaining case non-fitting, "
                    "percentages add up over them, and the counts, times, "
                    "scenarios and dashboards all describe that smaller set."
                ),
            )
            _sticky_save("cfg_prune_drop")
            if not (_prune_min_cases or _prune_share_pct):
                st.caption("Set a threshold above to remove paths.")

        prune_spec_wanted = _prune_spec(_prune_min_cases, _prune_share_pct,
                                        _prune_drop)

        st.subheader(":material/call_split: Decomposition")
        _ss = st.session_state
        # Custom opens the *Custom decomposition* window (#193); ✎ opens it
        # from any choice, starting from that choice's sizes. off, auto and the pre-sets need no window. The
        # selectbox's value is remembered under _decomp_choice_last, so choosing
        # Custom and then cancelling the window puts the old choice back.
        _seed_choice("cfg_decomp_preset", _decomp.OPTIONS, "auto")
        _dc_box, _dc_edit = st.columns([5, 1], vertical_alignment="bottom")
        decomposition_preset = _dc_box.selectbox(
            "Decomposition",
            options=_decomp.OPTIONS,
            key="cfg_decomp_preset",
            on_change=_decomp_choice_changed,
            disabled="log_bytes" not in _ss,
            help=(
                "Splits the Model tab's UCM into a root map + plug-ins. "
                "**auto** fits the map size to the mined tree's shape; a "
                "**Pre-set** pins fixed max/min activities per map; "
                "**Custom** opens a window to set them by hand, with a preview "
                "of the maps. The Scenarios view builds its model with the "
                "same setting: scenarios and their OR-fork conditions are "
                "attached to the plug-in maps too."
            ),
        )
        _dc_edit.button(
            ":material/edit:", key="decomp_edit_btn",
            disabled="log_bytes" not in _ss,
            on_click=_decomp_edit,
            help="Set the map sizes by hand (Custom), starting from the "
                 "current choice. Cancel keeps the current choice.")
        _ss["_decomp_choice_last"] = decomposition_preset
        # The four operator rules left the app (always on); a loaded project
        # that turns one off is honoured, and says so here.
        _ops_off = _decomp.ops_off(_ss)
        if decomposition_preset != "off" and _ops_off:
            st.caption(
                ":material/info: This project keeps "
                + ", ".join(_decomp.OP_WORDS[k] for k in _ops_off)
                + " inline (no plug-in for them).")
            st.button("Cut on every operator again", key="decomp_ops_reset",
                      type="tertiary", on_click=_decomp_ops_reset)
        candidate_spec = _decomp.candidate(_ss, decomposition_preset)
        if "applied_decomp" not in st.session_state:
            st.session_state["applied_decomp"] = candidate_spec
        if (candidate_spec != st.session_state["applied_decomp"]
                and not _win.is_open(st.session_state, "decomp")):
            # While the Custom window is open, its Apply is the apply step.
            # Applying must NOT st.rerun(): a rerun aborts the script
            # before every widget below this point (the rest of the
            # sidebar — resource attribute, overlays, the Notation radio —
            # and the whole main body) is instantiated, and Streamlit
            # DROPS the state of widgets skipped in a run. That is what
            # silently flipped the Notation radio back to UCM whenever a
            # decomposition change was applied. Updating the session value
            # and falling through lets THIS run continue with the new
            # spec; the button disappears by itself on the next run.
            if st.button("Apply changes", type="primary"):
                st.session_state["applied_decomp"] = candidate_spec
            else:
                st.warning("Decomposition has unapplied changes.")
        # Filled further down, once the log and its filters are known: the
        # split's choices are the log's own case attributes.
        _split_slot = st.container()

        # Performers and costs: set in the *Log columns, performers & costs…*
        # window (#191). Here, the committed values the rest of the run uses.
        _ss = st.session_state
        if _ss.get("cfg_resource_choice") not in _RES_OPTS:
            _ss["cfg_resource_choice"] = _RES_BUILTIN[0]
        # The log's own columns: the performer is seeded from them once per log
        # and the log card ticks the performer only when the log carries it.
        _log_cols: Optional[frozenset] = None
        if "log_bytes" in _ss and (_ss.get("log_kind") not in _TABLE_KINDS
                                   or _ss.get("applied_csv_columns") is not None):
            try:
                _log_cols = frozenset(str(c) for c in _load_log_df(
                    _ss["log_bytes"], _ss.get("log_kind", ""),
                    _ss.get("applied_csv_columns"), _ss.get("log_hash", "")
                ).columns)
            except Exception:
                _log_cols = None
        _perf_key = f"performer_seeded::{_ss.get('log_hash')}"
        if _log_cols is not None and _perf_key not in _ss:
            # Seed once per log, unless a project restore set the choice: a
            # built-in performer the log lacks (org:role on a log with only a
            # resource column) gave a map with no components and an empty
            # Organisation view, so take the other built-in when the log has it.
            _ss[_perf_key] = True
            _alt = _performer_for_log(_ss["cfg_resource_choice"], _log_cols,
                                      _RES_BUILTIN)
            if _alt:
                _ss["cfg_resource_choice"] = _alt
        resource_choice = _ss["cfg_resource_choice"]
        if resource_choice == _RES_OTHER:
            resource_attribute = str(_ss.get("cfg_resource_custom",
                                             _RES_CUSTOM_DEFAULT))
        elif resource_choice == "(none)":
            resource_attribute = ""
        else:
            resource_attribute = resource_choice
        _min_support_disabled = not resource_attribute.strip()
        _ss.setdefault("cfg_min_support", 0.0)
        min_support = float(_ss["cfg_min_support"])

        # ---- Costs (stage 0 of cost analysis, issue #175): the log's own cost
        # columns, summed per event. Their choice is seeded per log from the
        # numeric columns named like a cost; a project keeps the choice.
        cost_columns: Tuple[str, ...] = ()
        _cost_opts: List[str] = []
        _cost_detected: List[str] = []
        _cost_ready = ("log_bytes" in _ss and (
            _ss.get("log_kind") not in _TABLE_KINDS
            or _ss.get("applied_csv_columns") is not None))
        if _cost_ready:
            try:
                _cost_opts, _cost_detected = _cost_column_options(
                    _ss["log_bytes"], _ss.get("log_kind", ""),
                    _ss.get("applied_csv_columns"), (), _ss.get("log_hash", ""))
            except Exception:
                _cost_opts, _cost_detected = [], []
            _cost_hash_key = f"cost_cols_seeded::{_ss.get('log_hash')}"
            if _cost_hash_key not in _ss:
                # Seed once per log: the detected columns, unless a project
                # restore already set the choice.
                _ss[_cost_hash_key] = True
                if "cfg_cost_cols" not in _ss:
                    _ss["cfg_cost_cols"] = list(_cost_detected)
            # A restored or stale choice may name columns this log lacks.
            _ss["cfg_cost_cols"] = [c for c in _ss.get("cfg_cost_cols", []) or []
                                    if c in _cost_opts]
            cost_columns = tuple(_ss["cfg_cost_cols"])
        _ss.setdefault("cfg_currency", "")
        _ss.setdefault("cfg_privacy_min_group", _privacy_lib.MIN_GROUP)
        currency = str(_ss["cfg_currency"]).strip()
        # ---- The cost model (stage 1, #175): rates the user enters, in the
        # *Cost model…* window. When it prices the events, every cost consumer
        # reads its column (alone, or after the log's own: "both"); the
        # project still saves the log's own choice (``log_cost_columns``).
        log_cost_columns = cost_columns
        # ---- The clock (#175 stage 2): durations around the clock, or in the
        # business calendar's working time. ``clock_calendar_json`` is the
        # calendar the mining functions take on the working clock ("" = wall).
        clock = _calwin.clock(_ss)
        clock_calendar_json = _calwin.clock_json(_ss)
        if clock_calendar_json:
            # Behind the Privacy step the views see pseudonyms and shifted
            # dates: calendars per role and resource name the pseudonyms, and
            # the holidays move with the dates (translate_calendar).
            _priv = _fw.coerce_privacy(
                dict(_ss.get(_fw.COMMITTED) or {}).get("pseudonymise"))
            # Not without a log: the run that lets the Open window go draws
            # the rail with the log held aside (see "Opening a log, in two
            # steps"), and nothing is computed in it.
            if _priv and "log_bytes" in _ss:
                from pm4py_ucm.util.privacy import translate_calendar
                _pmap = _privacy_mapping(
                    _ss["log_bytes"], _ss.get("log_kind", ""),
                    _ss.get("applied_csv_columns"), _priv, _ss.get("log_hash", ""))
                clock_calendar_json = _json.dumps(translate_calendar(
                    _json.loads(clock_calendar_json), _pmap), sort_keys=True)
        cost_model_dict = _active_cost_model()
        if cost_model_dict:
            cost_columns = _cm_effective_columns(log_cost_columns,
                                                 cost_model_dict)

        from pm4py_ucm.algo.performance import (
            COST_EDGE_METRICS as _COST_EDGE_METRICS,
            COST_METRICS as _COST_METRICS,
        )
        # Pre-select overlay metrics that fit the log: a time metric — service
        # time (median_time) when the log has two timestamps, otherwise the
        # sojourn time, which works on a single one — plus the replay-based
        # traversal count, and for edges a branch's share of its fork plus the
        # same count. The traversal metrics are the defaults because they
        # CONSERVE: an activity's count equals the count on its own edges, and
        # a fork's branches sum to its inflow. The event-count and
        # directly-follows metrics measure different things (executions, and
        # adjacency in the trace), so on a model with concurrency or silent
        # skips they disagree with each other — see docs/metrics.md.
        # Seeded per log (keyed on its hash) so a newly loaded log gets the
        # defaults that suit it, while the user's own picks persist within a log.
        _ov_hash = st.session_state.get("log_hash", "nolog")
        _interval = bool(st.session_state.get("log_bytes") is not None
                         and _log_is_interval(
                             st.session_state["log_bytes"],
                             st.session_state.get("log_kind", ""),
                             st.session_state.get("applied_csv_columns"),
                             _ov_hash))
        _node_key = f"overlay_nodes::{_ov_hash}"
        _edge_key = f"overlay_edges::{_ov_hash}"

        def _default_nodes(interval):
            # Time metric first (so the heat-map emphasises time — red — by
            # default), traversal count second.
            return ["median_time" if interval else "sojourn_median_time",
                    "traversal_frequency"]

        # A CSV becomes an interval log when its mapping is applied, which is
        # after these defaults were first seeded (and can change again later).
        # Follow it, but only while the selection is still the untouched default.
        _seeded_key = f"overlay_seeded_interval::{_ov_hash}"
        _seeded = st.session_state.setdefault(_seeded_key, _interval)
        if _seeded != _interval:
            st.session_state[_seeded_key] = _interval
            _napp = f"overlay_nodes_applied::{_ov_hash}"
            if (st.session_state.get(_node_key) == _default_nodes(_seeded)
                    and st.session_state.get(_napp, _default_nodes(_seeded))
                    == _default_nodes(_seeded)):
                st.session_state[_node_key] = _default_nodes(_interval)
                if _napp in st.session_state:
                    st.session_state[_napp] = _default_nodes(_interval)
        if _node_key not in st.session_state:
            st.session_state[_node_key] = _default_nodes(_interval)
        if _edge_key not in st.session_state:
            st.session_state[_edge_key] = [
                "traversal_frequency", "traversal_percentage"]
        # The cost metrics are offered only while the log has cost columns,
        # judged once the log is read (_cost_ready): the run that lets the
        # Open window go has no log yet, and stripping there dropped a
        # resumed project's cost overlay.
        _no_costs = _cost_ready and not cost_columns
        if _no_costs and st.session_state.get(_node_key):
            st.session_state[_node_key] = [
                m for m in st.session_state[_node_key] if m not in _COST_METRICS]
        if _no_costs and st.session_state.get(_edge_key):
            st.session_state[_edge_key] = [
                m for m in st.session_state[_edge_key]
                if m not in _COST_EDGE_METRICS]
        # Applied values (what mining + rendering use), set by the Performance
        # overlay… window's Apply (#192). Seeded from the defaults above, or from
        # what a resumed project set, on first use.
        _applied_node_key = f"overlay_nodes_applied::{_ov_hash}"
        _applied_edge_key = f"overlay_edges_applied::{_ov_hash}"
        st.session_state.setdefault(_applied_node_key,
                                    list(st.session_state[_node_key])[:2])
        st.session_state.setdefault(_applied_edge_key,
                                    list(st.session_state[_edge_key])[:2])
        if _no_costs:
            st.session_state[_applied_node_key] = [
                m for m in st.session_state[_applied_node_key]
                if m not in _COST_METRICS]
            st.session_state[_applied_edge_key] = [
                m for m in st.session_state[_applied_edge_key]
                if m not in _COST_EDGE_METRICS]
        overlay_nodes = tuple(st.session_state[_applied_node_key])
        overlay_edges = tuple(st.session_state[_applied_edge_key])

        # Replay opt-out. The traversal counts are the only metrics that
        # conserve, but they are also the only ones that need the log
        # replayed on the model — minutes on a large log, and there is no way
        # to interrupt it once a mine starts. So the choice is made before the
        # run (in the window), rather than offered as a cancel button that
        # Streamlit could not honour anyway.
        _replay_key = f"overlay_replay::{_ov_hash}"
        st.session_state.setdefault(_replay_key, True)
        replay_enabled = bool(st.session_state[_replay_key])
        # What the user actually picked, kept apart from what gets rendered: a
        # saved project must record the choice, not the fallback it degraded to,
        # or switching replay back on after a resume would silently come back
        # with event-based counts.
        overlay_nodes_picked, overlay_edges_picked = overlay_nodes, overlay_edges
        if not replay_enabled:
            # Swap each replay count for its event-based counterpart so the
            # overlay still says something, and leave out the replay metrics
            # that have none (branch costs): the opt-out means no replay.
            from pm4py_ucm.algo.performance import without_replay
            overlay_nodes = tuple(without_replay(overlay_nodes))
            overlay_edges = tuple(without_replay(overlay_edges))

        # Heat-map emphasis: colour + thickness on activities/edges by the FIRST
        # applied metric of each layer (①). One-shot: the first time an overlay
        # is active for this log and the heat-map hasn't been touched, default it
        # ON with the per-family-member scale. Later changes stick.
        _hm_key = f"overlay_heatmap::{_ov_hash}"
        if _hm_key not in st.session_state and (overlay_nodes or overlay_edges):
            st.session_state[_hm_key] = True
            st.session_state[f"overlay_heat_scope::{_ov_hash}"] = \
                "Per family member (across its maps)"
        overlay_heatmap = bool(st.session_state.get(_hm_key, False))
        _scope_key = f"overlay_heat_scope::{_ov_hash}"
        if st.session_state.get(_scope_key) not in _HEAT_SCOPES:
            st.session_state[_scope_key] = _HEAT_SCOPES[0]
        _heat_scope = st.session_state[_scope_key]
        overlay_heat_scope = (
            "global" if _heat_scope.startswith("Per family member")
            else "family" if _heat_scope.startswith("Global")
            else "local")
        # Single-model views (Model, and each Compare cell on its own) only
        # distinguish local vs whole-model; a family-wide scale needs the cells, so
        # "family" degenerates to whole-model here and is realised as a true
        # cross-cell span inside the Family / Compare renders below.
        overlay_heatmap_global = overlay_heat_scope in ("global", "family")
        if st.button("Performance overlay…", icon=":material/speed:",
                     width="stretch", key="overlay_btn",
                     disabled="log_bytes" not in st.session_state,
                     help="The metrics printed on the map (① drives the "
                          "heat-map), the heat-map and its scale, and the "
                          "replay.") or st.session_state.pop(
                              "_overlay_requested", False):
            _open_overlay_window(_ov_hash, bool(cost_columns))

        # The notation switch is in the Model view's toolbar (V7, #197): only the
        # diagrams use it, and GRL views will not. It is a sticky main-area
        # widget, so its value is read here, before any view, and survives the
        # views that do not draw it (Family, Compare and Scenarios render in the
        # notation chosen there).
        _sticky("cfg_notation", lambda: "BPMN", options=["UCM", "BPMN"])
        _sticky_save("cfg_notation")
        notation = st.session_state["cfg_notation"]

        # The foot of the rail, with or without a log: what the tool is offered
        # as (the licence's own terms), and where the privacy and accessibility
        # pages are.
        st.markdown(_RAIL_FOOTER_HTML, unsafe_allow_html=True)
    return Rail(cost_detected=_cost_detected, log_cols=_log_cols,
        min_support_disabled=_min_support_disabled, prune_drop=_prune_drop,
        rail_card=_rail_card, split_slot=_split_slot,
        transforms_slot=_transforms_slot, quality_slot=_quality_slot,
        clock=clock,
        clock_calendar_json=clock_calendar_json, cost_columns=cost_columns,
        cost_model_dict=cost_model_dict, currency=currency,
        decomposition_preset=decomposition_preset,
        log_cost_columns=log_cost_columns, min_support=min_support,
        noise_threshold=noise_threshold, notation=notation,
        overlay_edges=overlay_edges,
        overlay_edges_picked=overlay_edges_picked,
        overlay_heat_scope=overlay_heat_scope,
        overlay_heatmap=overlay_heatmap,
        overlay_heatmap_global=overlay_heatmap_global,
        overlay_nodes=overlay_nodes,
        overlay_nodes_picked=overlay_nodes_picked,
        prune_spec_wanted=prune_spec_wanted, replay_enabled=replay_enabled,
        resource_attribute=resource_attribute)


# ---- what the app script uses --------------------------------------------------
rail = _rail
