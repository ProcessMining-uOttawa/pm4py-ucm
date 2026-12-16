"""The Performance overlay… window (#192; out of the app script with
#312): which statistics the model shows on its activities and edges, the
heat-map and its palette, with a preview.

The script opens it (``_open_overlay_window``) and reads what it commits
from the session. Every function takes what it needs as arguments; nothing
of the script is read, and nothing is kept in a module variable.
"""
from __future__ import annotations

from typing import List
from typing import Optional

import streamlit as st

from ucm_app import guide_ui as _guideui
from ucm_app.ui import _HEAT_PALETTE_LABELS
from ucm_app.ui import _HEAT_PALETTE_WORDS
from ucm_app.ui import _heat_colour_words
from ucm_app.ui import _heat_palette_now
from ucm_app.ui import _image


#: The heat-map scale's choices (their labels are what a project restores).
_HEAT_SCOPES = ["Local (per map)", "Per family member (across its maps)",
                "Global (across family members)"]


_HEAT_SCOPE_NOTES = ["each map on its own min/max",
                     "each family member across its maps",
                     "one range across all family members"]


_STATS = ["median", "mean", "total", "p90", "p95", "max"]


_STATS_TAIL = ["min", "std"]


#: The metric chips, grouped by kind, most-used statistics first. Each group
#: is (label, shown, folded): the folded tail appears with *All statistics*.
_OVERLAY_GROUPS = {
    "nodes": [
        ("Frequency", ["traversal_frequency", "frequency", "case_coverage",
                       "relative_frequency", "repeat_frequency"], []),
        ("Service time", [f"{x}_time" for x in _STATS],
         [f"{x}_time" for x in _STATS_TAIL]),
        ("Sojourn time", [f"sojourn_{x}_time" for x in _STATS[:3]],
         [f"sojourn_{x}_time" for x in _STATS[3:] + _STATS_TAIL]),
        ("Cost", [f"cost_{x}" for x in _STATS[:3]],
         [f"cost_{x}" for x in _STATS[3:] + _STATS_TAIL]),
    ],
    "edges": [
        ("Frequency", ["traversal_frequency", "traversal_percentage",
                       "frequency", "case_frequency", "relative_frequency",
                       "percentage"], []),
        ("Time", [f"{x}_time" for x in _STATS],
         [f"{x}_time" for x in _STATS_TAIL]),
        # What a branch costs (#175): on the arcs leaving a choice, a
        # parallel fork or a loop; needs the replay.
        ("Cost", ["cost_branch_case", "cost_branch_total",
                  "cost_branch_share"], []),
    ],
}


def _ovl_key(side: str, group: str) -> str:
    return f"ovl_pick::{side}::{group}"


def _open_overlay_window(h: str, has_costs: bool) -> None:
    """Seed the window from the applied overlay and open it."""
    ss = st.session_state
    for side in ("nodes", "edges"):
        applied = list(ss.get(f"overlay_{side}_applied::{h}") or [])
        for label, shown, folded in _OVERLAY_GROUPS[side]:
            ss[_ovl_key(side, label)] = [m for m in shown if m in applied]
            ss[_ovl_key(side, label) + "::more"] = [m for m in folded
                                                    if m in applied]
        ss[f"ovl_order::{side}"] = applied[:2]
    tails = {m for g in _OVERLAY_GROUPS.values() for _, _, f in g for m in f}
    ss["ovl_all_stats"] = any(
        m in tails for side in ("nodes", "edges")
        for m in ss.get(f"overlay_{side}_applied::{h}") or [])
    ss["ovl_heatmap"] = bool(ss.get(f"overlay_heatmap::{h}", False))
    ss["ovl_scope"] = ss.get(f"overlay_heat_scope::{h}", _HEAT_SCOPES[0])
    ss["ovl_palette"] = _heat_palette_now()
    ss["ovl_replay"] = bool(ss.get(f"overlay_replay::{h}", True))
    _overlay_window(h, has_costs)


def _ovl_picked(side: str) -> List[str]:
    """The side's picks, in chip order."""
    ss = st.session_state
    return [m for label, _, folded in _OVERLAY_GROUPS[side]
            for key in (_ovl_key(side, label),
                        _ovl_key(side, label) + "::more")
            for m in ss.get(key) or []]


def _ovl_chosen(side: str) -> List[str]:
    """The side's picks in the order they were picked: ① first. The order
    is kept in ``ovl_order::<side>`` (a plain value, not a widget)."""
    ss = st.session_state
    picked = _ovl_picked(side)
    order = [m for m in ss.get(f"ovl_order::{side}") or [] if m in picked]
    order += [m for m in picked if m not in order]
    ss[f"ovl_order::{side}"] = order
    return order


def _ovl_limit(side: str, key: str) -> None:
    """A chip row's callback: a third pick on a side is undone (the other
    chips are also greyed out and unclickable once two are picked)."""
    ss = st.session_state
    order = list(ss.get(f"ovl_order::{side}") or [])
    mine = list(ss.get(key) or [])
    elsewhere = [m for m in _ovl_picked(side) if m not in mine]
    room = 2 - len(elsewhere)
    old = [m for m in mine if m in order]
    new = [m for m in mine if m not in order]
    if len(old) + len(new) > room:
        ss[key] = old + new[:max(0, room - len(old))]
    _ovl_chosen(side)          # record the pick order now


def _ovl_swap(side: str) -> None:
    ss = st.session_state
    ss[f"ovl_order::{side}"] = list(reversed(_ovl_chosen(side)))


def _ovl_chip_css(side: str, chosen: List[str], has_costs: bool,
                  palette: str = "standard") -> str:
    """Colour the picked chips: ① in its heat-map colour (the chosen
    palette's), ② in grey; once two are picked, the other chips are greyed
    out and unclickable. Chips are styled by position, so their labels
    never change (a widget whose labels change is a new widget to Streamlit
    and loses its picks)."""
    rules = []
    for i, (label, shown, folded) in enumerate(_OVERLAY_GROUPS[side]):
        if label == "Cost" and not has_costs:
            continue
        for suffix, opts in (("", shown), ("_more", folded)):
            box = f".st-key-ovl_c_{side}_{i}{suffix}"
            for rank, metric in enumerate(chosen[:2]):
                if metric not in opts:
                    continue
                nth = opts.index(metric) + 1
                if rank == 0:
                    colour = _heat_colour(metric, palette)
                    rules.append(
                        f"{box} button:nth-of-type({nth}){{background:{colour}"
                        f" !important;border-color:{colour} !important;"
                        "color:#fff !important}")
                else:
                    rules.append(
                        f"{box} button:nth-of-type({nth}){{background:#d5d9de"
                        " !important;border-color:#aab1ba !important;"
                        "color:#333 !important}")
            if len(chosen) >= 2:
                rules.append(
                    f"{box} button[kind='pills']{{opacity:.4;"
                    "pointer-events:none}")
    return "\n".join(rules)


def _heat_colour(metric: Optional[str], palette: str = "standard") -> str:
    """The dark end of a metric's heat-map ramp, for the window's picks and
    preview: red, brown or blue by kind of metric in the standard palette,
    the one ramp's dark end in the others."""
    if not metric:
        return "#9aa3ad"
    from pm4py_ucm.visualization.ucm.variants import classic as _cl
    if palette in _HEAT_PALETTE_WORDS:
        return _cl._heat_color(1.0, _cl.heat_kind(metric, "@" + palette))
    return {"time": "#c0392b", "cost": "#8b5a2b"}.get(_cl.heat_kind(metric),
                                                      "#2b6cb0")


def _overlay_preview_svg(node: Optional[str], edge: Optional[str],
                         heat: bool, palette: str = "standard") -> str:
    """A tiny map drawn the way the choice will draw the real one: ① of each
    side colours (and, for edges, thickens) when the heat-map is on, in the
    chosen palette."""
    from pm4py_ucm.visualization.ucm.variants import classic as _cl
    alt = palette in _HEAT_PALETTE_WORDS
    nc, ec = _heat_colour(node, palette), _heat_colour(edge, palette)
    grey = "#9aa3ad"

    def fill(level):           # 0..1 → a tint of the node colour
        if not heat or not node:
            return "#f7f4ee"
        if alt:                # the renderer's own fill ramp
            return _cl._heat_fill_color(
                level, _cl.heat_kind(node, "@" + palette))
        return {0.2: "#fbe9e7", 0.6: "#f3b8ae", 1.0: "#e57368"}[level] \
            if nc == "#c0392b" else (
            {0.2: "#e8f0fa", 0.6: "#b6cdee", 1.0: "#6f9bd8"}[level]
            if nc == "#2b6cb0" else
            {0.2: "#f3ebe3", 0.6: "#d9bfa3", 1.0: "#b58a5e"}[level])

    def stroke(w, level):
        if not (heat and edge):
            return grey, 2
        if alt:                # the ramp runs light to dark with the value
            return _cl._heat_color(
                level, _cl.heat_kind(edge, "@" + palette)), w
        return ec, w

    e_main, w_main = stroke(6, 1.0)
    e_hi, w_hi = stroke(5, 0.8)
    e_lo, w_lo = stroke(1.5, 0.1)
    # An activity's contour takes the ramp too, under an alternative palette.
    box = (lambda level: _cl._heat_color(
        level, _cl.heat_kind(node, "@" + palette))) \
        if alt and heat and node else (lambda level: "#555")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 150" width="360" height="150" role="img"
  aria-label="Preview of the overlay" style="background:#fbfaf7;border:1px solid #e6e1d8;border-radius:8px">
  <path d="M28 75 H108" stroke="{e_main}" stroke-width="{w_main}" fill="none"/>
  <path d="M158 75 C190 75 190 35 222 35" stroke="{e_hi}" stroke-width="{w_hi}" fill="none"/>
  <path d="M158 75 C190 75 190 115 222 115" stroke="{e_lo}" stroke-width="{w_lo}" fill="none"/>
  <path d="M272 35 C300 35 300 75 322 75 M272 115 C300 115 300 75 322 75"
        stroke="{grey}" stroke-width="2" fill="none"/>
  <circle cx="22" cy="75" r="7" fill="#333"/>
  <path d="M322 63 L338 75 L322 87 Z" fill="#333"/>
  <rect x="108" y="62" width="50" height="26" rx="5" fill="{fill(0.2)}" stroke="{box(0.2)}"/>
  <text x="133" y="79" font-size="9" text-anchor="middle" font-family="sans-serif">Register</text>
  <rect x="222" y="22" width="50" height="26" rx="5" fill="{fill(1.0)}" stroke="{box(1.0)}" stroke-width="{2 if alt and heat and node else 1}"/>
  <text x="247" y="39" font-size="9" text-anchor="middle" font-family="sans-serif">Assess</text>
  <rect x="222" y="102" width="50" height="26" rx="5" fill="{fill(0.6)}" stroke="{box(0.6)}"/>
  <text x="247" y="119" font-size="9" text-anchor="middle" font-family="sans-serif">Quick</text>
</svg>"""


@st.dialog("Performance overlay", width="large")
def _overlay_window(h: str, has_costs: bool):
    ss = st.session_state
    st.caption("Pick up to 2 per side. The first one (**①**, in its colour) "
               "drives the heat-map and is printed first; the second "
               "(**②**, in grey) is printed beside it. Most-used statistics "
               "come first.")
    show_all = st.toggle("All statistics (min, std and the rarer ones)",
                         key="ovl_all_stats")
    c_nodes, c_edges, c_prev = st.columns([1.1, 1, 1], gap="medium")
    chosen = {}
    # The palette being chosen in this window (its select is drawn below,
    # but its value is known from the start of the run): the picks and the
    # preview are drawn in it, so the colours match what the model will show.
    _ovl_pal = ss.get("ovl_palette", "standard")
    if _ovl_pal not in _HEAT_PALETTE_LABELS:
        _ovl_pal = "standard"
    for col, side, title in ((c_nodes, "nodes", "On activities"),
                             (c_edges, "edges", "On edges")):
        with col:
            st.markdown(f"**{title}** :gray[pick up to 2]")
            for label, shown, folded in _OVERLAY_GROUPS[side]:
                if label == "Cost" and not has_costs:
                    continue
                key = _ovl_key(side, label)
                i = [g[0] for g in _OVERLAY_GROUPS[side]].index(label)
                # Fixed options and labels: a widget whose options change
                # is a new widget to Streamlit, which resets its picks. So
                # ① and ② are shown by colour (CSS by position), and the
                # folded statistics are a second row of their own.
                with st.container(key=f"ovl_c_{side}_{i}"):
                    st.pills(label, shown, selection_mode="multi", key=key,
                             on_change=_ovl_limit, args=(side, key))
                if folded and (show_all or ss.get(key + "::more")):
                    with st.container(key=f"ovl_c_{side}_{i}_more"):
                        st.pills(f"{label}: more", folded,
                                 selection_mode="multi", key=key + "::more",
                                 label_visibility="collapsed",
                                 on_change=_ovl_limit,
                                 args=(side, key + "::more"))
            picks = _ovl_chosen(side)
            if len(picks) == 2:
                s1, s2 = st.columns([4, 1], vertical_alignment="center")
                s1.caption(f"① **{picks[0]}** drives the heat-map · "
                           f"② {picks[1]}")
                s2.button(":material/swap_horiz:", key=f"ovl_swap_{side}",
                          on_click=_ovl_swap, args=(side,),
                          help="Swap ① and ②.")
            elif picks:
                st.caption(f"① **{picks[0]}** drives the heat-map.")
            st.html(f"<style>{_ovl_chip_css(side, picks, has_costs, _ovl_pal)}"
                    "</style>")
            chosen[side] = picks[:2]
    with c_prev:
        st.markdown("**Preview**")
        heat = st.checkbox("Heat-map emphasis", key="ovl_heatmap")
        n1 = (chosen["nodes"] or [None])[0] if chosen["nodes"] else None
        e1 = (chosen["edges"] or [None])[0] if chosen["edges"] else None
        # As an <img>: st.html drops an <svg>.
        _image(_overlay_preview_svg(n1, e1, heat, _ovl_pal),
               "Preview of the overlay on a three-activity model")
        if heat and (n1 or e1):
            st.caption(" · ".join(x for x in (
                f"activities: ① {n1}" if n1 else "",
                f"edges: ① {e1}, thicker = higher" if e1 else "") if x)
                + f" ({_heat_colour_words(n1, e1, ss.get('ovl_palette'))}).")
        st.selectbox(
            "Heat-map colours", list(_HEAT_PALETTE_LABELS),
            format_func=_HEAT_PALETTE_LABELS.get, key="ovl_palette",
            disabled=not heat,
            help="Standard uses one colour per kind of metric: red for "
                 "times, blue for counts, brown for costs. The other two "
                 "use a single ramp for every kind, which does not depend "
                 "on telling those colours apart: yellow to navy reads "
                 "with the common colour-vision deficiencies and in a "
                 "greyscale print, greyscale is the plainest. Thickness "
                 "carries the value in all three. The picks and the "
                 "sketch above take the chosen colours. Kept for the "
                 "session and saved "
                 "with the project; the BPMN file keeps the standard "
                 "colours.")
        family = bool(ss.get("family_result"))
        st.radio(
            "Heat-map scale", _HEAT_SCOPES, key="ovl_scope",
            disabled=not heat,
            captions=[n + ("" if family or i == 0 else " · needs a family")
                      for i, n in enumerate(_HEAT_SCOPE_NOTES)],
            help="In the single-model Model view the last two are the whole "
                 "model; they differ in the Family view.")
        st.checkbox(
            "Replay the log for traversal counts", key="ovl_replay",
            help="The traversal metrics count how often the log walks the "
                 "model, which makes the numbers add up, but need a full "
                 "replay (minutes on a large log). Off, they fall back to "
                 "observed event and directly-follows counts, and the "
                 "edges' Cost metrics (what a branch costs) show nothing.")

    st.divider()
    b_gap, b_cancel, b_apply = st.columns([3, 1, 1.2])
    if b_cancel.button("Cancel", width="stretch", key="ovl_cancel"):
        st.rerun()
    ok = chosen["nodes"] is not None and chosen["edges"] is not None
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="ovl_apply", disabled=not ok):
        for side in ("nodes", "edges"):
            # Staged and applied together: the project restore and the
            # per-log defaults read the staged copy.
            ss[f"overlay_{side}::{h}"] = list(chosen[side])
            ss[f"overlay_{side}_applied::{h}"] = list(chosen[side])
        ss[f"overlay_heatmap::{h}"] = bool(ss["ovl_heatmap"])
        ss[f"overlay_heat_scope::{h}"] = ss["ovl_scope"]
        ss["cfg_heat_palette"] = ss.get("ovl_palette", "standard")
        ss[f"overlay_replay::{h}"] = bool(ss["ovl_replay"])
        st.rerun()
    _guideui.inline("overlay", here="overlay")
