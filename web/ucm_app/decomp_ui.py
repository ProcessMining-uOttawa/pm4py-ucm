"""The Custom decomposition window (#193; out of the app script with
#312), beside its pure helpers in ``decomp.py``: the thresholds and the
operators a model is cut into maps with, previewed on the mined tree.

The script draws the window just before mining and keeps the Decomposition
box in the rail; the box's callbacks are here. Nothing of the script is
read, and nothing is kept in a module variable.
"""
from __future__ import annotations

import streamlit as st

from ucm_app import decomp as _decomp
from ucm_app import guide_ui as _guideui
from ucm_app import windows as _win
from ucm_app.ui import _image


def _decomp_open(revert_to: str = "Custom") -> None:
    _decomp.open_window(st.session_state, revert_to)


def _decomp_choice_changed() -> None:
    ss = st.session_state
    if ss.get("cfg_decomp_preset") == "Custom":
        _decomp_open(ss.get("_decomp_choice_last", "auto"))


def _decomp_cancel() -> None:
    ss = st.session_state
    _win.close(ss, "decomp", _decomp.WINDOW_DEFAULTS)
    ss.pop("_decomp_requested", None)
    back = ss.pop("_decomp_revert", None)
    if back in _decomp.OPTIONS:
        ss["cfg_decomp_preset"] = back


def _decomp_ops_reset() -> None:
    for k in _decomp.OPS:
        _win.commit(st.session_state, f"decomp_{k}", True)


def _decomp_start_from(mx: int, mn: int) -> None:
    ss = st.session_state
    ss[_win.draft_key("decomp", _decomp.MX)] = int(mx)
    ss[_win.draft_key("decomp", _decomp.MN)] = int(mn)
    ss[_win.draft_key("decomp", _decomp.BR)] = _decomp.BALANCE


def _decomp_edit() -> None:
    """✎, whatever the box shows: the Custom window, starting from the
    current choice (a pre-set's sizes; Custom's own; otherwise the last
    Custom values). Cancel puts the current choice back."""
    ss = st.session_state
    cur = ss.get("cfg_decomp_preset", "auto")
    _decomp_open(cur if cur in _decomp.OPTIONS else "auto")
    if cur in _decomp.PRESETS:
        _decomp_start_from(*_decomp.PRESETS[cur])
    ss["cfg_decomp_preset"] = "Custom"


def _decomp_draft_ops_on() -> None:
    for k in _decomp.OPS:
        st.session_state[_win.draft_key("decomp", f"decomp_{k}")] = True


@st.dialog("Custom decomposition", width="large", on_dismiss=_decomp_cancel)
def _decomp_window(tree, split_on: bool) -> None:
    from pm4py_ucm.objects.ucm.conversion.decomposition import (
        plan_outline, suggest_decomposition)
    ss = st.session_state
    dk = lambda k: _win.draft_key("decomp", k)  # noqa: E731
    if not _win.is_open(ss, "decomp"):          # a stale request
        _win.open_drafts(ss, "decomp", _decomp.WINDOW_DEFAULTS)
    n_acts = 0
    auto = None
    if tree is not None:
        auto = suggest_decomposition(tree)
        n_acts = int(sum(o["activities"] for o in plan_outline(tree, {
            "on_root_sequence": False, "on_parallel": False,
            "on_alternative": False, "on_loop": False})))
    # Slider ranges follow the log, so a draft out of range (a project
    # saved on a bigger log) is clamped before the slider is drawn.
    mx_hi = max(40, n_acts, int(ss[dk(_decomp.MX)]))
    mn_hi = max(20, int(ss[dk(_decomp.MN)]))
    ss[dk(_decomp.MX)] = min(max(2, int(ss[dk(_decomp.MX)])), mx_hi)
    ss[dk(_decomp.MN)] = min(max(1, int(ss[dk(_decomp.MN)])), mn_hi)
    st.caption("The size of the maps the Model and Scenarios views cut the "
               "process into. *off*, *auto* and the pre-sets need no window."
               + (f" This log has {n_acts} activities in its mined process."
                  if n_acts else ""))
    c_set, c_prev = st.columns([1, 1.1], gap="large")
    with c_set:
        st.slider("Largest map: at most this many activities", 2, mx_hi,
                  step=1, key=dk(_decomp.MX))
        st.caption("A bigger map is cut at its largest sub-process.")
        st.slider("Smallest plug-in: at least this many activities", 1,
                  mn_hi, step=1, key=dk(_decomp.MN))
        st.caption("Smaller pieces stay inline, on the map that holds them.")
        st.slider("Balance", 0.0, 1.0, step=0.05, key=dk(_decomp.BR))
        st.caption("A parallel or sequence branch needs this share of its "
                   "parent's activities to become a plug-in.")
        st.markdown("**Start from** :gray[largest / smallest]")
        b_auto, b_6, b_8 = st.columns(3)
        if auto is not None:
            b_auto.button(
                f"auto {auto['max_leaves_per_map']} / "
                f"{auto['min_leaves_to_decompose']}",
                key="decomp_from_auto", width="stretch",
                on_click=_decomp_start_from,
                args=(auto["max_leaves_per_map"],
                      auto["min_leaves_to_decompose"]),
                help="The sizes auto fits to this log's mined process.")
        b_6.button("small 6 / 3", key="decomp_from_6", width="stretch",
                   on_click=_decomp_start_from, args=(6, 3))
        b_8.button("larger 8 / 4", key="decomp_from_8", width="stretch",
                   on_click=_decomp_start_from, args=(8, 4))
        off = [k for k in _decomp.OPS if not ss[dk(f"decomp_{k}")]]
        if off:
            st.info("The loaded project keeps "
                    + ", ".join(_decomp.OP_WORDS[k] for k in off)
                    + " inline (no plug-in for them); this is honoured.",
                    icon=":material/info:")
            st.button("Cut on every operator again", type="tertiary",
                      key="decomp_ops_on", on_click=_decomp_draft_ops_on)
    rules = {k: bool(ss[dk(f"decomp_{k}")]) for k in _decomp.OPS}
    spec = _decomp.spec_of(rules, {
        "max_leaves_per_map": int(ss[dk(_decomp.MX)]),
        "min_leaves_to_decompose": int(ss[dk(_decomp.MN)]),
        "balance_ratio": float(ss[dk(_decomp.BR)])})
    with c_prev:
        st.markdown("**Preview**")
        if tree is None:
            st.caption("The preview needs the mined process; it appears "
                       "once the log is mined.")
        else:
            outline = plan_outline(tree, dict(spec))
            svg = _decomp.outline_svg(outline)
            if svg is not None:
                _image(svg, "Outline of the maps this decomposition "
                            "gives")
            else:
                with st.container(height=260):
                    st.markdown(_decomp.outline_lines(outline))
            st.success(_decomp.summary(outline))
            cap = int(ss[dk(_decomp.MX)])
            over = [o for o in outline if o["activities"] > cap]
            if over:
                st.caption(
                    f"{len(over)} map{'s' if len(over) != 1 else ''} keep"
                    f"{'' if len(over) != 1 else 's'} more than {cap} "
                    "activities: no sub-process left inside is as big as "
                    "the smallest plug-in.")
            if split_on:
                st.caption("Shown for the whole log; with *Split by "
                           "attribute* on, each value's model is cut with "
                           "the same settings.")

    st.divider()
    _, b_cancel, b_apply = st.columns([3, 1, 1.2])
    if b_cancel.button("Cancel", width="stretch", key="decomp_cancel"):
        _decomp_cancel()
        st.rerun()
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="decomp_apply"):
        _win.apply(ss, "decomp", _decomp.WINDOW_DEFAULTS)
        ss.pop("_decomp_revert", None)
        ss["applied_decomp"] = _decomp.candidate(ss, "Custom")
        st.rerun()
    _guideui.inline("decomp", here="decomp")
