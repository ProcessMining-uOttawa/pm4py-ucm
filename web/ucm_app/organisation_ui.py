"""The Organisation view (#198; the first view to leave the app script,
#313): who does the work and who hands it to whom. The hand-over network,
the performers at a glance, the rates and calendar in force, and the
authorisation check (#349, ``authorisation_ui.py``).

The app script calls :func:`view` with an :class:`Inputs`: what it holds
of the log, the model and the settings when the view is drawn. The view
reads nothing else of the script, so this module imports without the app.
Nothing is kept in a module variable.
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Mapping, NamedTuple, Optional, Tuple

import pandas as pd
import streamlit as st

from ucm_app import costwin as _costwin
from ucm_app import handover_model as _homodel
from ucm_app.inputs import OpenLog
from ucm_app.state import _sticky, _sticky_save
from ucm_app import mining as _mining
from ucm_app.logio import _arg_fingerprint, _safe_download_name
from ucm_app.mining import _handover_flag, _pin_target_picker
from ucm_app.ui import _fmt_cost_v, _fmt_duration_s, _svg_viewer


class Inputs(NamedTuple):
    """What the Organisation view needs of the script: the open log with
    the filter in force (the record every view shares), this run's model
    and the settings it was mined with."""
    log: OpenLog
    mined: Mapping[str, Any]            # this run's mining result
    noise_threshold: float
    prune_spec: Tuple
    resource_attribute: str             # the performer attribute
    cost_columns: Tuple[str, ...]       # as priced (the cost model's too)
    log_cost_columns: Tuple[str, ...]   # the log's own
    currency: str
    clock_calendar_json: str
    split_attribute: Optional[str]


def _organisation_view(inputs: "Inputs") -> None:
    # What the script handed in, under the names the view's code uses.
    (log_bytes, log_kind, csv_columns, file_hash, log_name,
     filter_spec) = inputs.log
    log_name = log_name or "log"
    (_, mined, noise_threshold, prune_spec, resource_attribute,
     cost_columns, log_cost_columns, currency, clock_calendar_json,
     split_attribute) = inputs
    # Looked up at each call, by their own names: a test may replace them,
    # and tools/cache_audit.py reads calls by name.
    _handover_network = _mining._handover_network
    _performer_profile = _mining._performer_profile
    st.subheader("Who does the work")
    st.caption(
        "Who hands work to whom, how often, with what delay and at "
        "what cost" + (f" · performers = `{resource_attribute}`"
           if resource_attribute.strip() else "") + ".")
    if not resource_attribute.strip():
        st.info("This view needs a performer attribute: choose one in "
                "**Log columns & costs…** in the sidebar (for example "
                "`org:role` or `org:resource`).",
                icon=":material/group_off:")
        return
    if split_attribute:
        st.info("Not available on a split model: the hand-over network is "
                "mined on the single whole-log model. Turn *Split by "
                "attribute* off to see it.", icon=":material/call_split:")
        return
    # Opening the view is the request to mine (the Model view's button
    # was the request before): a second replay of every distinct sequence
    # is not free on a large log, and most sessions never come here.
    st.session_state[_handover_flag(file_hash)] = True
    _ho_paths = mined.get("repaired_paths")
    _ho_fp = _arg_fingerprint(sorted(_ho_paths.items())
                              if _ho_paths else None)
    try:
        _ho_net = _handover_network(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, resource_attribute, _ho_fp, _ho_paths, file_hash,
            cost_columns, clock_calendar_json)
    except Exception as _ho_exc:
        st.warning(f"The hand-over network could not be mined: {_ho_exc}")
        return
    if not _ho_net.performers:
        st.info(f"No event carries `{resource_attribute}`, so there are no "
                "performers to hand work between.")
        return

    # Keyed and sticky, so a rerun (Apply in a window) keeps the open tab.
    _org_labels = [":material/hub: Hand-over network",
                   ":material/badge: Performers",
                   ":material/calendar_month: Rates & calendar",
                   ":material/verified_user: Authorisation"]
    _sticky("org_tab", lambda: _org_labels[0], options=_org_labels)
    _org_tabs = st.tabs(_org_labels, key="org_tab", on_change="rerun")
    _sticky_save("org_tab")

    # ---- Hand-over network ------------------------------------------------
    with _org_tabs[0]:
        if _ho_net.unexplained_cases:
            st.warning(
                f"Hand-over counts cover {_ho_net.counted_cases:,} of "
                f"{_ho_net.total_cases:,} cases. The missing cases could "
                "change which hand-over ranks first."
                + (" If prompted, choose **Run the replay** to include "
                   "cases that can be aligned." if _ho_paths is None else ""))
        h1, h2, h3, h4 = st.columns(4)
        h1.metric("Performers", f"{len(_ho_net.performers):,}")
        h2.metric("Hand-offs", f"{_ho_net.handovers:,}",
                  help="Work passed between two different performers, "
                       "counted on every model edge a case walks.")
        h3.metric("Kept", f"{_ho_net.kept:,}",
                  help="Edges where the same performer did both "
                       "activities. Folded into the performer's node "
                       "rather than drawn as a loop.")
        h4.metric("Unattributed", f"{_ho_net.unattributed:,}",
                  help="Edges where one side has no performer: the "
                       "event lacks the attribute, or the activity was "
                       "inserted by the alignment of a non-fitting case.")
        from pm4py_ucm.visualization.handover import (
            COLOUR_BY_LABELS, colour_options, handover_svg)
        # Controls above the diagram (Daniel, 2026-12-02): the network
        # gets the full width.
        _ho_c1, _ho_c2 = st.columns([1.3, 1], gap="large")
        with _ho_c1:
            _ho_opts = colour_options(_ho_net)
            _sticky("ho_colour", lambda: "count", options=_ho_opts)
            _ho_colour = st.radio(
                "Colour edges by", _ho_opts, key="ho_colour",
                format_func=lambda k: COLOUR_BY_LABELS[k], horizontal=True,
                help="Edge width always follows the number of hand-offs; "
                     "the colour ramp, pale to dark on this diagram's own "
                     "scale, shows that count (blue), the median delay "
                     "(red) or the cost of the work received per hand-off "
                     "(brown, with cost columns) — the model heat-map's "
                     "colours.")
            _sticky_save("ho_colour")
        with _ho_c2:
            _ho_counts = sorted((e.count for e in _ho_net.edges.values()),
                                reverse=True)
            _ho_max = _ho_counts[0] if _ho_counts else 1
            _sticky("ho_min", lambda: 1, options=None)
            if st.session_state.get("ho_min", 1) > max(_ho_max, 1):
                st.session_state["ho_min"] = 1
            _ho_min = st.slider(
                "Show hand-offs from", min_value=1,
                max_value=max(_ho_max, 2), key="ho_min",
                help="Edges with fewer hand-offs than this are not drawn; "
                     "the numbers above and the tables still count them.")
            _sticky_save("ho_min")
            _ho_shown = sum(1 for c in _ho_counts if c >= _ho_min)
            st.caption(f"{_ho_min:,} or more · {_ho_shown} of "
                       f"{len(_ho_counts)} edges")
        st.caption(":material/touch_app: Click a performer to highlight "
                   "its in- and out-flow; click it again, or the "
                   "background, to show everything.")
        try:
            _ho_svg = handover_svg(_ho_net, colour_by=_ho_colour,
                                   min_count=_ho_min, currency=currency,
                                   node_urls=True)
        except Exception as _ho_exc:
            _ho_svg = None
            st.warning(f"Could not draw the network: {_ho_exc}")
        if _ho_svg:
            _svg_viewer(_ho_svg, height=560, key="handover_svg",
                        resizable=False, label="Hand-over network")
        if getattr(_ho_net, "overlaps", 0):
            st.caption(
                f":material/layers: In {_ho_net.overlaps:,} of "
                f"{_ho_net.handovers:,} hand-offs the receiver had already "
                "started before the hand-over (activities overlap): their "
                "delay counts as 0.")
        st.caption(
            "Edges are hand-offs between different performers, counted "
            "along the replayed model for "
            f"{_ho_net.counted_cases:,} of {_ho_net.total_cases:,} cases "
            f"({_ho_net.fitting_cases:,} fitting"
            + (f", {_ho_net.repaired_cases:,} on their closest path"
               if _ho_net.repaired_cases else "")
            + (f"; {_ho_net.unexplained_cases:,} not counted"
               if _ho_net.unexplained_cases else "")
            + "); a performer's work kept to itself is folded into its "
            "node. Width follows the number of hand-offs"
            + {"count": ", and so does the blue.",
               "delay": "; red = median delay.",
               "cost": "; brown = cost of the work received per "
                       "hand-off."}[_ho_colour]
            + (" Delays run from the handing event's completion to the "
               "receiving event's start." if _ho_net.interval else
               " Delays run between the two events' completions.")
            + " Hover a node or an edge for its numbers.")
        # One hand-over shown on the model (#350).
        _homodel.picker(_ho_net,
                        _homodel.scope_of(inputs.log, resource_attribute))
        _ho_rows = _ho_net.to_rows()
        _ho_df = pd.DataFrame(_ho_rows) if _ho_rows else None
        if _ho_df is not None:
            with st.expander("Hand-offs table", icon=":material/table:"):
                _ho_show = _ho_df.rename(columns={
                    "from": "From", "to": "To", "handovers": "Hand-offs",
                    "cases": "Cases", "median_delay_s": "Median delay",
                    "p90_delay_s": "P90 delay", "mean_delay_s": "Mean delay",
                    "activity_pairs": "Mostly via",
                    "received_cost": "Cost of work received",
                    "cost_per_handover": "Cost per hand-off"})
                # The delays and costs stay numbers, shown through a
                # format: as text, a click on a header sorted them as
                # words ("7.6m" above "45.6m").
                _ho_fmt = {_c: _fmt_duration_s for _c in
                           ("Median delay", "P90 delay", "Mean delay")}
                if "Cost of work received" in _ho_show.columns:
                    # Next to the delays, so a slow AND expensive
                    # hand-over stands out.
                    _cols = list(_ho_show.columns)
                    for _cc in ("Cost per hand-off", "Cost of work received"):
                        _ho_fmt[_cc] = lambda v: _fmt_cost_v(v, currency)
                        _cols.insert(_cols.index("Mean delay") + 1,
                                     _cols.pop(_cols.index(_cc)))
                    _ho_show = _ho_show[_cols]
                st.dataframe(
                    _ho_show.style.format(_ho_fmt, na_rep="—"),
                    hide_index=True, width="stretch",
                    column_config={
                        "From": st.column_config.Column(width="medium"),
                        "To": st.column_config.Column(width="medium")},
                    height=min(400, 38 + 35 * len(_ho_show)))
        _ho_stem = _safe_download_name(f"{Path(log_name).stem}_handover", "")
        hd1, hd2, hd3 = st.columns(3)
        if _ho_svg:
            hd1.download_button(
                "Network SVG", data=_ho_svg.encode("utf-8"),
                file_name=f"{_ho_stem}.svg", mime="image/svg+xml",
                key="ho_dl_svg", width="stretch",
                icon=":material/download:")
        if _ho_df is not None:
            hd2.download_button(
                "Hand-offs CSV",
                data=_ho_df.to_csv(index=False).encode("utf-8"),
                file_name=f"{_ho_stem}.csv", mime="text/csv",
                key="ho_dl_csv", width="stretch",
                icon=":material/download:")
        with hd3.popover("Pin to dashboard ▦", width="stretch"):
            st.caption(
                "Adds the hand-over network to the Dashboards view as a "
                "widget. The pin is live: it shows the whole network as "
                "currently mined, coloured as here.")
            _ho_pin_title = st.text_input(
                "Widget title",
                value=f"Hand-over of work — {Path(log_name).stem}",
                key=f"ho_pin_title_{_arg_fingerprint(filter_spec)}")
            _ho_target = _pin_target_picker(
                "pin_target_handover", "Hand-over of work")
            if st.button("Pin ▦", type="primary", key="ho_pin_go"):
                st.session_state["pending_pin"] = {
                    "id": uuid.uuid4().hex,
                    "spec": {
                        "id": f"pin-{uuid.uuid4().hex[:8]}",
                        "title": _ho_pin_title or "Hand-over of work",
                        "metric": "duration",
                        "viz": "handover",
                    },
                    "dashboard": _ho_target,
                }
                st.session_state["goto_view"] = "Dashboards"
                st.rerun()

    # ---- Performers at a glance ---------------------------------------------
    with _org_tabs[1]:
        try:
            _prof = _performer_profile(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, resource_attribute, _ho_fp, _ho_paths, file_hash,
            cost_columns, clock_calendar_json)
        except Exception as _prof_exc:
            _prof = []
            st.warning(f"Could not profile the performers: {_prof_exc}")
        if _prof:
            _pdf = pd.DataFrame(_prof)
            _p_show = pd.DataFrame({
                f"Performer ({resource_attribute})": _pdf["performer"],
                "People": _pdf["people"],
                "Events": _pdf["events"],
                "Cases": _pdf["cases"],
                "Activities": _pdf["activities"],
            })
            _p_cfg = {
                "Events": st.column_config.NumberColumn(format="localized"),
                "Cases": st.column_config.NumberColumn(format="localized"),
                "People": st.column_config.NumberColumn(
                    format="localized",
                    help="Distinct `org:resource` values among the "
                         "performer's events (blank when the performers "
                         "are the resources themselves)."),
                "Activities": st.column_config.NumberColumn(
                    format="localized",
                    help="Distinct activities the performer executed."),
            }
            if _ho_net.costed:
                _p_show["Cost"] = _pdf["cost"].fillna(0.0)
                _p_cfg["Cost"] = st.column_config.ProgressColumn(
                    format="%,.0f" + (f" {currency}" if currency else ""),
                    min_value=0.0,
                    max_value=float(max(_p_show["Cost"].max(), 1.0)),
                    help="The cost of the performer's own events (the "
                         "log's cost columns).")
            if _pdf["median_service_s"].notna().any():
                # Seconds, shown through a format (see the hand-offs).
                _p_show["Median service"] = _pdf["median_service_s"]
                _p_cfg["Median service"] = st.column_config.Column(
                    help="Median start-to-completion time of the "
                         "performer's events.")
            _p_show["Hands work to most"] = [
                f"{r['hands_to']} ({r['hands_to_count']:,})"
                if r["hands_to"] else "—" for r in _prof]
            _p_cfg["Hands work to most"] = st.column_config.TextColumn(
                help="The performer it hands work to most often, and how "
                     "often, counted as in the network.")
            st.dataframe(
                _p_show.style.format(
                    {"Median service": _fmt_duration_s}, na_rep="—")
                if "Median service" in _p_show.columns else _p_show,
                hide_index=True, width="stretch",
                         column_config=_p_cfg,
                         height=min(520, 38 + 35 * len(_p_show)))
            _busiest = max(_ho_net.edges.values(), key=lambda e: e.count,
                           default=None)
            _facts = [f"**{_prof[0]['performer']}** has the most events "
                      f"({_prof[0]['events']:,})"]
            if _ho_net.costed:
                _top_cost = max(_prof, key=lambda r: r["cost"] or 0.0)
                _facts.append(f"**{_top_cost['performer']}** the highest "
                              f"cost ({_fmt_cost_v(_top_cost['cost'], currency)})")
            if _busiest is not None:
                _facts.append(f"the busiest hand-off is **{_busiest.source} "
                              f"→ {_busiest.target}** "
                              f"({_busiest.count:,})")
            st.caption("; ".join(_facts) + ".")
            st.download_button(
                "Performers CSV",
                data=_pdf.to_csv(index=False).encode("utf-8"),
                file_name=_safe_download_name(
                    f"{Path(log_name).stem}_performers", "") + ".csv",
                mime="text/csv", key="org_dl_perf",
                icon=":material/download:")

    # ---- Rates & calendar (#175 stage 1; the calendar is stage 2) -----------
    with _org_tabs[2]:
        _org_rates_tab(log_cost_columns)

    # ---- Authorisation (#349) -------------------------------------------------
    with _org_tabs[3]:
        from ucm_app.authorisation_ui import authorisation_tab
        authorisation_tab(inputs.log)


def _org_rates_tab(log_cost_columns) -> None:
    """The cost model at a glance (read-only) and the way to edit it."""
    ss = st.session_state
    model = ss.get(_costwin.KEY)
    on = _costwin.active(ss)
    if on:
        st.markdown("**Costs come from the cost model** "
                    + ("added to the log's own columns"
                       if on["source"] == "both" else "")
                    + f" · {_costwin.describe(on)}")
    elif model:
        st.markdown("**A cost model is set but unused**: costs come from the "
                    "log's own columns (its source is *Log columns*).")
    else:
        st.markdown("**No cost model yet.** " + (
            "Costs come from the log's own columns: "
            + ", ".join(f"`{c}`" for c in log_cost_columns) + "."
            if log_cost_columns else "This log carries no cost column."))
        st.caption("Enter hourly rates per role or resource, fixed costs per "
                   "activity and working hours, and every cost figure in the "
                   "app (the overlay, the dashboards, the families, the "
                   "hand-over network) follows them.")
    if model:
        rows = [list(r) for r in model.get("rows") or ()]
        if rows:
            st.dataframe(pd.DataFrame([{
                "Kind": r[0], "Name": r[1] or "(everybody else)",
                "Rate /h": r[2], "Fixed cost": r[3],
                "Working time (h)": r[4], "From": r[5] or ""}
                for r in rows]), hide_index=True, width="stretch",
                height=min(360, 38 + 35 * len(rows)))
    st.button("Edit the cost model…" if model else "Set up a cost model…",
              icon=":material/payments:", key="org_cm_btn",
              type="primary" if not model else "secondary",
              on_click=lambda: st.session_state.update(_cm_requested=True))
    st.caption(":material/calendar_month: Set holidays and calendars per "
               "role or resource in Business calendar… in the sidebar.")


# ---- what the app script uses --------------------------------------------------
view = _organisation_view
