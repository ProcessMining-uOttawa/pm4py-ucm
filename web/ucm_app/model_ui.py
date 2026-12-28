"""The Model view (out of the app script with #313): the mined model's
counts, what its replay covers, the toolbar, the diagram and its
downloads.

The app script mines the model, since every view reads it; this module
draws it. The script calls :func:`view` with an :class:`Inputs`: what it
holds of the log, the model and the settings when the view is drawn. The
view reads nothing else of the script, so this module imports without the
app. Nothing is kept in a module variable.
"""
from __future__ import annotations

import base64
import traceback
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping, NamedTuple, Optional, Tuple

import pandas as pd
import streamlit as st

from pm4py_ucm.util.names import attribute_names as _attribute_names

from ucm_app import costwin as _costwin
from ucm_app import handover_model as _homodel
from ucm_app.calwin import KEY as _CAL_KEY
from ucm_app.constants import _DISPLAY_WIDTH_PX, _TABLE_KINDS
from ucm_app.inputs import OpenLog
from ucm_app.logdata import _filter_summary, _screen_log
from ucm_app.logio import (
    _arg_fingerprint, _csv_start_caption, _safe_download_name)
from ucm_app.mining import (
    _bpmn_cached,
    _cost_by_performer,
    _fit_note,
    _pin_target_picker,
    _prune_note,
    _render_cached,
    _render_svg_cached,
    _wants_traversal,
)
from ucm_app.split_ui import value_note
from ucm_app.state import _sticky, _sticky_save
from ucm_app.ui import _end_run, _heat_colour_words, _svg_viewer


class Inputs(NamedTuple):
    """What the Model view needs of the script: the open log with the
    filter in force (the record every view shares), this run's model, and
    the settings it was mined and is drawn with."""
    log: OpenLog
    mined: Mapping[str, Any]    # this run's mining result
    #: The paragraph shown as the help of the counts line, by view.
    about: Mapping[str, str]
    #: Activities, cases and events before the filter; None without one.
    filter_totals: Optional[Tuple]
    #: Start timestamps later than their completion, for the mapping's caption.
    late_starts: Any
    resource_attribute: str    # the performer attribute
    split_attribute: Optional[str]
    cost_columns: Tuple[str, ...]    # as priced
    currency: str
    clock: str    # working, on the working clock
    prune_spec: Tuple    # the pruning in force
    prune_spec_wanted: Tuple    # the pruning asked for
    replay_enabled: bool
    decomposition_preset: Any    # the Decomposition box
    notation: str    # as the toolbar names it
    style: str    # the notation drawn
    overlay_nodes: Tuple
    overlay_edges: Tuple
    overlay_heatmap: Any    # the heat-map switch
    overlay_heatmap_global: Any
    #: The heat-map a model is drawn with, read when the diagram is.
    model_heat: Callable[[], Mapping[str, Any]]
    #: The Organisation view's hand-over network, read only when a
    #: hand-over is to be shown on the model (#350).
    handover: Callable[[], Any]


def _model_view(inputs: "Inputs") -> None:
    """The view, as the script drew it."""
    # What the script handed in, under the names the view's code uses.
    (log_bytes, log_kind, csv_columns, file_hash, log_name,
     filter_spec) = inputs.log
    log_name = log_name or "log"
    (_, mined, _VIEW_ABOUT, _filter_totals, _late, resource_attribute,
     split_attribute, cost_columns, currency, clock, prune_spec,
     prune_spec_wanted, replay_enabled, decomposition_preset, notation,
     style, overlay_nodes, overlay_edges, overlay_heatmap,
     overlay_heatmap_global, _model_heat_kwargs, _handover) = inputs
    # Activities / cases / events read "selected / total" when a log filter
    # is active (so the effect of a filter is visible at a glance), and just
    # the count otherwise. Notation and decomposition are in the diagram
    # caption below, so the row now spends its width on these counts.
    def _now_total(now: int, idx: int) -> str:
        if _filter_totals is not None:
            return f"{now:,} / {_filter_totals[idx]:,}"
        return f"{now:,}"

    # Sequence variants stay on the row after mining. They are the number
    # that explains the cost the screen warned about, so dropping them the
    # moment mining finishes hides the one figure a user would check when
    # deciding whether to filter and re-mine. Cached, so this is free.
    _post_profile, _ = _screen_log(log_bytes, log_kind, csv_columns,
                                   filter_spec, file_hash)

    # One compact line (V7, #197): the counts that matter, so the diagram
    # starts higher on the page. Activities / cases / events read
    # "selected / total" when a log filter is active; variants are what
    # drives mining cost.
    st.markdown(
        f"**{_now_total(mined['n_activities'], 0)}** activities · "
        f"**{_now_total(mined['n_cases'], 1)}** cases · "
        f"**{_now_total(mined['n_events'], 2)}** events · "
        f"**{_post_profile.seq_variants:,}** variants · "
        f"**{mined['n_maps']}** map{'s' if mined['n_maps'] != 1 else ''} · "
        f"**{mined['n_nodes']}** nodes",
        help=_VIEW_ABOUT["Model"] + "\n\n"
             "**The counts.** Selected / total when a log filter is active. "
             "Variants are the distinct activity sequences in the log being "
             "mined — what drives mining cost; filter the log to bring them "
             "down.")

    # Every count above is only as good as the column mapping, and a wrong
    # mapping yields plausible numbers rather than an error — so keep the
    # mapping visible here, not only on the pre-mining screen.
    if log_kind in _TABLE_KINDS and csv_columns:
        st.caption(
            f"Read from — case: `{csv_columns[0]}` · "
            f"activity: `{csv_columns[1]}` · timestamp: `{csv_columns[2]}`"
            f"{_csv_start_caption(csv_columns, _late)}."
        )

    # The cost picture from the log's own cost columns: what each performer
    # (component) costs, beside the overlay's per-activity cost_* metrics.
    if cost_columns and resource_attribute.strip() and not split_attribute:
        _cost_attr = (_attribute_names(resource_attribute) or [""])[0]
        try:
            _cost_rows = _cost_by_performer(
                log_bytes, log_kind, csv_columns, filter_spec, file_hash,
                cost_columns, _cost_attr)
        except Exception:
            _cost_rows = {}
        if _cost_rows:
            _cost_total = sum(v["total"] for v in _cost_rows.values())
            # The summary line names the top performers, so the collapsed
            # section already answers "who costs most" (#197).
            _cost_top = sorted(_cost_rows.items(),
                               key=lambda kv: -kv[1]["total"])[:2]
            _cost_top_txt = ", ".join(
                f"{k} {v['share']:.0%}" for k, v in _cost_top)
            with st.expander(
                    f"Costs by performer — {_cost_total:,.2f}"
                    f"{' ' + currency if currency else ''} in all"
                    + (f" · top: {_cost_top_txt}" if _cost_top_txt else ""),
                    expanded=False, icon=":material/payments:"):
                st.caption(
                    f"The sum of `{'`, `'.join(cost_columns)}` per event, by "
                    f"`{_cost_attr}`. Share = the performer's part of the "
                    "log's total cost; the per-event figures are the mean, "
                    "median and P90 cost of one execution.")
                _cost_df = pd.DataFrame([
                    {"Performer": k, "Total": v["total"], "Share": v["share"],
                     "Events": v["n"], "Cases": v["cases"],
                     "Mean per event": v["mean"], "Median": v["median"],
                     "P90": v["p90"]}
                    for k, v in sorted(_cost_rows.items(),
                                       key=lambda kv: -kv[1]["total"])])
                st.dataframe(
                    _cost_df.style.format({
                        "Total": "{:,.2f}", "Mean per event": "{:,.2f}",
                        "Median": "{:,.2f}", "P90": "{:,.2f}",
                        "Share": "{:.1%}"}),
                    hide_index=True, width="stretch",
                    height=min(400, 38 + 35 * len(_cost_df)))

    # What the replay-based counts describe. Shown right under the counts
    # they qualify, so the coverage is read together with the numbers.
    _split_info = mined.get("split")
    if _split_info:
        st.caption(
            f"Split by `{_split_info['attribute']}`: "
            f"{_split_info['values']:,} values, one model each, mined from "
            "its own cases. The root map has one stub per value, with its "
            "number of cases; click a stub to open that value's model. "
            f"Largest map: {_split_info['largest_map']:,} elements. "
            "Change it under **Decomposition** in the sidebar."
            )
        value_note(_split_info.get("note"), _split_info.get("mixed"))
    _fit_note(mined.get("fit"))
    _prune_note(mined.get("prune"))
    if prune_spec_wanted and not prune_spec:
        st.caption(
            ":material/content_cut: **Infrequent paths** are not removed "
            "while the replay is off: finding them needs the replay "
            "offered above.")

    # ---- Toolbar (V7, #197): notation, height, then Export ▾ and Pin -------
    # Above the diagram, in one row. The Export and Pin menus are filled
    # further down, once the SVG exists; Streamlit lets a later block write
    # into a column created here. Zoom and Fit stay inside the viewer, on
    # the diagram itself: the viewer is a one-way iframe, so a Streamlit
    # button there would cost a rerun per click.
    # In a keyed container, so the CSS above can drop the buttons' words
    # (keeping their icons) when the toolbar is narrow.
    _tb_not, _tb_height, _tb_gap, _tb_export, _tb_pin = st.container(
        key="model_toolbar").columns(
        [2.4, 1.3, 1.7, 1.4, 1.2], vertical_alignment="center")
    # The diagram window's height: sticky, so it survives a visit to
    # another view (a display preference, not saved in projects).
    _sticky("model_svg_height", lambda: 620)
    with _tb_height.popover("Height", icon=":material/height:",
                            width="stretch", help="Diagram height"):
        st.slider(
            "Diagram height (px)", min_value=320, max_value=1600, step=40,
            key="model_svg_height",
            help="Make the diagram window taller or shorter.")
    _sticky_save("model_svg_height")
    # Not keyed to cfg_notation: a main-area radio bound to a key that was
    # seeded before it first rendered came up on its first option (UCM)
    # instead of the seeded BPMN. It shows the committed value and commits a
    # change itself (one extra, cached rerun).
    _not_opts = ["UCM", "BPMN"]
    _not_pick = _tb_not.radio(
        "Notation", options=_not_opts, index=_not_opts.index(notation),
        key=f"model_notation_{notation}", horizontal=True,
        label_visibility="collapsed",
        help="Draw the model as a Use Case Map or in BPMN. The Family, "
             "Compare and Scenarios views use the same choice.")
    if _not_pick != notation:
        st.session_state["cfg_notation"] = _not_pick
        _sticky_save("cfg_notation")
        st.rerun()

    # SVG is the default on-screen render: vector, crisp at any zoom, with
    # selectable text, and cheap (0.1–0.4 s even for a decomposed stack).
    # PNG is no longer rendered proactively — it is a download prepared on
    # demand below.
    # Heat-map render settings, shared by the SVG (on-screen + download) and
    # the PNG so all three agree. Only drives anything when the checkbox is on
    # and the relevant overlay layer has a metric.
    _heat_kwargs = _model_heat_kwargs()
    # One hand-over shown on the model (#350): its chip, and what the
    # renderer highlights.
    _ho_hl = _homodel.chip(_handover, mined["jucm"], split_attribute,
                           _homodel.scope_of(inputs.log, resource_attribute))
    _hl_kwargs = ({"highlight_pairs": _ho_hl[0], "highlight_title": _ho_hl[1]}
                  if _ho_hl else {})
    _heat_tag = (
        f"h{int(bool(overlay_heatmap))}g{int(bool(overlay_heatmap_global))}"
        f"{_heat_kwargs['node_metric'] or ''}{_heat_kwargs['edge_metric'] or ''}"
    )
    try:
        with st.spinner(f"Rendering {notation} diagram..."):
            _svg = _render_svg_cached(mined["jucm"], style, currency=currency,
                                      **_heat_kwargs, **_hl_kwargs)
        _svg_err = None
    except Exception as _exc:
        _svg = None
        _svg_err = f"{type(_exc).__name__}: {_exc}"

    if _svg is not None:
        _svg_viewer(_svg, height=int(st.session_state["model_svg_height"]),
                    resizable=False,
                    label=(f"{notation} process model of {log_name}: "
                           f"{mined['n_activities']} activities, "
                           f"{mined['n_maps']} map"
                           f"{'s' if mined['n_maps'] != 1 else ''}"))
        _heat_caption = ""
        if overlay_heatmap and (overlay_nodes or overlay_edges) \
                and not _ho_hl:
            _heat_bits = []
            if overlay_nodes:
                _heat_bits.append(f"activities by **{overlay_nodes[0]}**")
            if overlay_edges:
                _heat_bits.append(f"edges by **{overlay_edges[0]}**")
            _heat_caption = (
                " Heat-map on: " + " and ".join(_heat_bits)
                + (" (whole-model scale; " if overlay_heatmap_global
                   else " (per-diagram scale; ")
                + _heat_colour_words(
                    overlay_nodes[0] if overlay_nodes else None,
                    overlay_edges[0] if overlay_edges else None)
                + ", darker/thicker = higher)."
            )
        # Name the measure. A number on a diagram is ambiguous until you
        # say what it counts, and "cases walking this path" reads very
        # differently from "times these two events were adjacent".
        _count_caption = ""
        if _wants_traversal(overlay_nodes, overlay_edges):
            _count_caption = (
                " Counts = **cases walking this path**, replayed on the "
                "model."
            )
        elif not replay_enabled:
            _count_caption = (
                " **Replay is off**, so these are observed event and "
                "directly-follows counts — cheap, but they do not add up "
                "where the model has parallel branches or silent skips. "
                "Re-enable *Replay the log for traversal counts* for "
                "numbers that conserve."
            )
        elif "frequency" in overlay_edges:
            _count_caption = (
                " Edge counts = **directly-follows** pairs (how often the "
                "two activities were adjacent in a trace), which under "
                "concurrency is smaller than the flow — switch the edge "
                "metric to `traversal_frequency` for counts that add up."
            )
        st.caption(
            f"Mined model ({notation}, "
            f"decomposition={decomposition_preset}) — vector SVG; "
            "Ctrl + scroll (or pinch, or the − / + buttons) to zoom, drag "
            "to pan; Fit resets. Export it as SVG, PNG, .jucm or BPMN "
            "from the toolbar above." + _count_caption + _heat_caption
            + ((" Times are **working time** (work-h) of the business "
                "calendar: " + _costwin.describe_calendar(
                    st.session_state.get(_CAL_KEY)) + ".")
               if clock == "working" else "")
        )
    else:
        # SVG failed for some reason — fall back to a PNG so the model is
        # still visible, and say why.
        try:
            _png_fallback = _render_cached(mined["jucm"], style, **_heat_kwargs)
            st.markdown(
                f'<img src="data:image/png;base64,'
                f'{base64.b64encode(_png_fallback).decode("ascii")}" '
                f'width="{_DISPLAY_WIDTH_PX}" '
                f'style="max-width:100%; height:auto; cursor: zoom-in;" '
                f'data-opentab="1" alt="Mined {notation} model" />',
                unsafe_allow_html=True,
            )
            st.caption(f"SVG render failed ({_svg_err}); showing PNG.")
        except Exception as exc:
            st.error(f"Render failed: {type(exc).__name__}: {exc}")
            with st.expander("Show technical details"):
                st.code(traceback.format_exc(), language="text")
            _end_run()

    _svg_ok = _svg is not None
    # Every download in one Export menu, in the toolbar above the diagram.
    # A "Prepare…" press reruns the app, which closes the menu; reopening it
    # shows the ready download.
    _exp_pop = _tb_export.popover("Export", icon=":material/download:",
                                  width="stretch",
                                  help="Export the map (SVG, PNG, .jucm, "
                                       "BPMN)")
    d1 = d2 = d3 = d4 = _exp_pop

    # Download SVG.
    d1.download_button(
        "Download SVG",
        data=_svg.encode("utf-8") if _svg_ok else b"",
        file_name=_safe_download_name(Path(log_name).stem, ".svg"),
        mime="image/svg+xml",
        disabled=not _svg_ok,
        key="model_svg_download", width="stretch",
        help="Vector — crisp at any zoom, with selectable text.",
    )

    # Download PNG — rendered ONLY when asked, since SVG is the default
    # display. First press renders (with a spinner) and stashes it; the
    # button then becomes the actual download. Keyed by model + notation
    # so switching either re-arms it.
    _png_key = f"model_png::{file_hash}::{style}::{_heat_tag}"
    with d2:
        if _png_key in st.session_state:
            st.download_button(
                "Download PNG", data=st.session_state[_png_key],
                file_name=_safe_download_name(Path(log_name).stem, ".png"),
                mime="image/png", key="model_png_download", width="stretch",
            )
        elif st.button("Prepare PNG…", key="model_png_prepare", width="stretch",
                       help="Render a raster PNG to download (SVG is the "
                            "default; PNG is generated only when you ask)."):
            with st.spinner(f"Rendering {notation} PNG..."):
                try:
                    st.session_state[_png_key] = _render_cached(
                        mined["jucm"], style, **_heat_kwargs)
                except Exception as exc:
                    st.warning(f"PNG render failed: {exc}")
            st.rerun()

    d3.download_button(
        "Download .jucm (no scenarios)", data=mined["jucm"],
        file_name=_safe_download_name(Path(log_name).stem, ".jucm"),
        mime="application/xml", width="stretch",
    )
    # With scenarios: they are synthesised in the Scenarios view, with its
    # own settings, and downloaded there — this only takes you to it (a
    # result kept from an earlier run may not match today's settings, so
    # it is not offered here).
    if d3.button(".jucm with scenarios…", key="model_jucm_scn",
                 icon=":material/arrow_forward:", width="stretch",
                 help="Opens the Scenarios view, where the scenarios are "
                      "synthesised and the .jucm with them is "
                      "downloaded."):
        st.session_state["goto_view"] = "Scenarios"
        st.rerun()
    # BPMN 2.0 — built on request (a press, then the download), keyed like
    # the PNG so a heat-map or model change re-arms it.
    _bpmn_key = f"model_bpmn::{file_hash}::{_heat_tag}"
    with d4:
        if _bpmn_key in st.session_state:
            st.download_button(
                "Download BPMN", data=st.session_state[_bpmn_key],
                file_name=_safe_download_name(Path(log_name).stem, ".bpmn"),
                mime="application/xml", key="model_bpmn_download", width="stretch",
                help="Standard BPMN 2.0 XML with diagram interchange — "
                     "opens in bpmn.io, Camunda Modeler or pm4py. Composite "
                     "activities are collapsed sub-processes: drill into "
                     "them in the viewer. Components become lanes, so the "
                     "maps are laid out in horizontal swim-lanes (the "
                     "on-screen picture may differ). Carries the active "
                     "heat-map as colours.",
            )
        elif st.button("Prepare BPMN…", key="model_bpmn_prepare", width="stretch",
                       help="Export the model as a standard BPMN 2.0 file "
                            "(components as lanes, composite activities as "
                            "drill-down sub-processes, heat-map as "
                            "colours)."):
            with st.spinner("Exporting BPMN 2.0..."):
                try:
                    st.session_state[_bpmn_key] = _bpmn_cached(
                        mined["jucm"], **{k: v for k, v in _heat_kwargs.items()
                                          if k != "heat_palette"})
                except Exception as exc:
                    st.warning(f"BPMN export failed: {exc}")
            st.rerun()
    with _tb_pin.popover("Pin", icon=":material/dashboard:",
                         width="stretch", help="Pin the map to a dashboard"):
        st.caption(
            "Adds the model to the Dashboards view as a widget. The pin "
            "is live: it renders whatever the model currently is, so it "
            "follows a re-mine rather than freezing today's picture."
        )
        # Default name carries the active filters, so a pinned filtered
        # model is not mistaken for the full one on the dashboard. Keyed on
        # the filter config so the default refreshes when the filters change
        # (a manual edit still sticks for a given filter config).
        _pin_default = f"Mined model — {Path(log_name).stem}"
        _pin_fsum = _filter_summary(filter_spec)
        if _pin_fsum:
            _pin_default += f" (filtered: {_pin_fsum})"
        _pin_title = st.text_input(
            "Widget title", value=_pin_default,
            key=f"pin_title_{_arg_fingerprint(filter_spec)}",
        )
        _pin_target = _pin_target_picker("pin_target_model", "Process model")
        if st.button("Pin ▦", type="primary", key="pin_go"):
            # The island cannot be reached directly — the iframe embedding
            # is one-way — so the request travels in its config on the next
            # rerun. The id must be fresh per click: the config is re-sent
            # on every rerun, and the island skips ids it has applied.
            st.session_state["pending_pin"] = {
                "id": uuid.uuid4().hex,
                "spec": {
                    "id": f"pin-{uuid.uuid4().hex[:8]}",
                    "title": _pin_title or "Mined model",
                    # A model widget carries no measurement of its own;
                    # the metric is required by the spec shape, and the
                    # renderer short-circuits before computing it.
                    "metric": "duration",
                    "viz": "model",
                },
                "dashboard": _pin_target,
            }
            st.session_state["goto_view"] = "Dashboards"
            st.rerun()

    # ---- Hand-over of work: moved to the Organisation view (#198) --------
    st.markdown("**Hand-over of work**")
    _org_c1, _org_c2 = st.columns([3, 1], vertical_alignment="center")
    _org_c1.caption(
        "Who hands work to whom, the hand-over network and each "
        "performer's profile are in the **Organisation** view.")
    if _org_c2.button("Organisation", icon=":material/apartment:",
                      key="goto_org", width="stretch"):
        st.session_state["goto_view"] = "Organisation"
        st.rerun()


# ---- what the app script uses --------------------------------------------------
view = _model_view
