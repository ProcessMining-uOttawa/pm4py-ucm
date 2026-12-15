"""The Cost model… window (#175 stage 1; out of the app script with
#312), beside its pure helpers in ``costwin.py``: the rates per role,
resource and activity, their working hours, a suggestion from the log and
a check of what the model would price.

The script opens it and reads the committed model (``cfg_cost_model``)
through the small functions at the top. Nothing of the script is read, and
nothing is kept in a module variable.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from typing import Dict
from typing import Optional
from typing import Tuple
import json as _json

import streamlit as st

from ucm_app import costwin as _costwin
from ucm_app import windows as _win
from ucm_app.calwin import KEY as _CAL_KEY
from ucm_app.hosting import _CACHE_TTL
from ucm_app.logdata import _load_log_df
from ucm_app.logio import _safe_download_name


def _active_cost_model() -> Optional[Dict[str, Any]]:
    return _costwin.active(st.session_state)


def _cm_effective_columns(log_cols, model) -> Tuple[str, ...]:
    return _costwin.effective_columns(tuple(log_cols), model)


def _cm_in_spec(spec, model) -> Tuple:
    return _costwin.in_spec(spec, model, st.session_state.get(_CAL_KEY))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cm_inventory(log_bytes: bytes, log_kind: str, csv_columns,
                  rename_spec: Tuple, role_col: str, res_col: str,
                  _file_hash: str):
    """Roles, resources and activities of the (unfiltered) log, with their
    events: what the window's tables list."""
    from pm4py_ucm.algo.cost_model import CostModel, rate_table
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    perf = rate_table(df, CostModel(role_column=role_col,
                                    resource_column=res_col))
    acts = _costwin.activity_inventory(df, dict(rename_spec))
    return perf, acts, "start_timestamp" in df.columns


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cm_check(log_bytes: bytes, log_kind: str, csv_columns, model_json: str,
              rename_spec: Tuple, own_cols: Tuple, _file_hash: str):
    """The model's total over the whole log and, with cost columns, the
    check against them."""
    from pm4py_ucm.algo.cost_model import (MODEL_COST_COLUMN, CostModel,
                                           apply_cost_model, check_cost_model)
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    model = CostModel.from_dict(_json.loads(model_json))
    rm = dict(rename_spec)
    # As the app will price: a model priced in the log keeps the log's
    # prices (a shared bundle whose dates were shifted).
    total = float(apply_cost_model(df, model, rename_map=rm)[
        MODEL_COST_COLUMN].sum())
    check = (check_cost_model(df, model, list(own_cols), rename_map=rm)
             if own_cols else None)
    return total, check


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cm_suggest(log_bytes: bytes, log_kind: str, csv_columns, own_cols: Tuple,
                working_json: str, role_col: str, res_col: str,
                _file_hash: str):
    """Rates read back from the log's own cost columns (as row lists)."""
    from pm4py_ucm.algo.cost_model import suggest_rates
    from pm4py_ucm.util.timing import calendar_from
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    wh = _json.loads(working_json)
    return [r.as_list() for r in suggest_rates(
        df, list(own_cols),
        working_hours=calendar_from(wh),
        role_column=role_col, resource_column=res_col)]


def _cm_seed(model: Optional[Dict[str, Any]]) -> None:
    """Seed the window's widgets from ``model`` (the committed one when it
    opens; a suggested or loaded one later) under a new generation."""
    ss = st.session_state
    m = dict(model or {})
    # The model as last seeded: the window's draft of ``cfg_cost_model``.
    ss[_win.draft_key("cm", "cfg_cost_model")] = m
    # Retire data-editor results after their draft has been read.
    previous = int(ss.get("_cm_gen", 0))
    for field in ("roles", "res", "act"):
        ss.pop(f"_cm_{field}_df_{previous}", None)
    ss["_cm_gen"] = previous + 1
    ss["_cm_rows"] = [list(r) for r in m.get("rows") or ()]
    g = ss["_cm_gen"]
    ss[f"cm_source_{g}"] = _costwin.SOURCE_LABELS[m.get("source", "model")]
    ss[f"cm_hours_{g}"] = _costwin.HOURS_LABELS[_costwin.hours_of(m)]
    ss[f"cm_rc_{g}"] = m.get("role_column") or "org:role"
    ss[f"cm_sc_{g}"] = m.get("resource_column") or "org:resource"
    ss[f"cm_default_{g}"] = next(
        (float(r[2]) for r in ss["_cm_rows"] if r[0] == "default"
         and r[2] is not None and not r[5]), 0.0)


def _open_cost_model_window() -> None:
    """Seed the window from the committed model (a new one is priced by
    the model alone) and open it."""
    ss = st.session_state
    _cm_seed(ss.get(_costwin.KEY) or {"source": "model"})
    ss["cm_currency"] = str(ss.get("cfg_currency", ""))
    _cost_model_window()


def _cm_draft(source_label, hours_label, g) -> Dict[str, Any]:
    """The model the window's widgets describe (raises ValueError). Its
    ``hours`` is "24/7" or "calendar"; with the calendar, ``working_hours``
    carries the business calendar in force (the one the app's spec will
    inject), so the check and Suggest count as the model will."""
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import calendar_from
    ss = st.session_state
    source = {v: k for k, v in _costwin.SOURCE_LABELS.items()}[source_label]
    hours = {v: k for k, v in _costwin.HOURS_LABELS.items()}[hours_label]
    wh = None
    if hours == "calendar":
        seeded = ss.get(_win.draft_key("cm", "cfg_cost_model")) or {}
        wh = calendar_from(ss.get(_CAL_KEY) or seeded.get("working_hours"))
        if wh is None:
            raise ValueError("No business calendar yet: set one in "
                             "Business calendar…, or count around the "
                             "clock.")
    rows = _costwin.rows_from_frames(
        ss.get(f"cm_default_{g}"), ss.get(f"_cm_roles_df_{g}"),
        ss.get(f"_cm_res_df_{g}"), ss.get(f"_cm_act_df_{g}"),
        keep=_costwin.dated_defaults(ss.get("_cm_rows") or ()))
    model = CostModel(rows=rows, working_hours=wh,
                      currency=str(ss.get("cm_currency", "")).strip(),
                      source=source,
                      role_column=str(ss.get(f"cm_rc_{g}") or "org:role"),
                      resource_column=str(ss.get(f"cm_sc_{g}")
                                          or "org:resource"))
    out = model.to_dict()
    out["hours"] = hours
    # A shared bundle's model keeps its shipped prices as long as nothing
    # that prices is changed; opening the window and pressing Apply used to
    # drop the flag and re-price the shifted log.
    seeded = ss.get(_win.draft_key("cm", "cfg_cost_model")) or {}
    if seeded.get("priced_in_log") and _costwin.same_pricing(seeded, out):
        out["priced_in_log"] = True
    return out


@st.dialog("Cost model", width="large")
def _cost_model_window():
    from pm4py_ucm.algo.cost_model import CostModel
    ss = st.session_state
    g = int(ss.get("_cm_gen", 1))
    lb, lk, fh = ss["log_bytes"], ss["log_kind"], ss["log_hash"]
    csvc = ss.get("applied_csv_columns")
    own = tuple(ss.get("cfg_cost_cols") or ())
    rename_spec = tuple(sorted((ss.get("rename_map_applied") or {}).items()))
    try:
        cols = [str(c) for c in _load_log_df(lb, lk, csvc, fh).columns]
    except Exception:
        cols = []
    attr_opts = [c for c in cols if not c.startswith("case:")
                 and c not in ("concept:name", "time:timestamp",
                               "start_timestamp")]

    st.caption("cost of an event = **fixed cost** of its activity + "
               "**hourly rate** of its performer × its **hours**. Each "
               "event is priced with its own performer, as the log records "
               "it, not the one the map draws per activity.")
    c1, c2 = st.columns([3, 1])
    source_label = c1.segmented_control(
        "Where costs come from", list(_costwin.SOURCE_LABELS.values()),
        key=f"cm_source_{g}", required=True,
        help="Log columns: the log's own cost columns only (this model is "
             "kept, unused). Cost model: the rates below alone. Both, "
             "added: the log's columns plus the model (e.g. fixed costs the "
             "log lacks).")
    c2.text_input("Currency", max_chars=12, key="cm_currency",
                  help="Shown after cost figures (e.g. CAD). Display only.")
    if source_label != _costwin.SOURCE_LABELS["model"] and not own:
        st.caption(":material/info: No cost column is chosen for this log "
                   "(Log columns & costs…), so only the model can price it.")

    h1, h2 = st.columns([2, 3], vertical_alignment="center")
    hours_label = h1.radio("Hours", list(_costwin.HOURS_LABELS.values()),
                           key=f"cm_hours_{g}",
                           help="How an event's time (end − start) is "
                                "counted: every hour, or only the working "
                                "time of the business calendar (working "
                                "ranges, weekends, holidays).")
    _cal_now = ss.get(_CAL_KEY)
    with h2:
        if _cal_now:
            st.caption(":material/calendar_month: Business calendar: "
                       + _costwin.describe_calendar(_cal_now) + ".")
        else:
            st.caption(":material/calendar_month: No business calendar yet.")
        if st.button("Business calendar…", key=f"cm_to_cal_{g}",
                     icon=":material/calendar_month:"):
            ss["_cal_requested"] = True
            st.rerun()

    with st.expander("Columns the rates are read from", expanded=False):
        k1, k2 = st.columns(2)
        k1.selectbox("Role column", attr_opts or ["org:role"],
                     key=f"cm_rc_{g}", accept_new_options=True)
        k2.selectbox("Resource column", attr_opts or ["org:resource"],
                     key=f"cm_sc_{g}", accept_new_options=True)
    rc = str(ss.get(f"cm_rc_{g}") or "org:role")
    sc = str(ss.get(f"cm_sc_{g}") or "org:resource")
    try:
        perf, acts, interval = _cm_inventory(lb, lk, csvc, rename_spec, rc,
                                             sc, fh)
    except Exception as exc:
        st.error(f"The log could not be read: {exc}")
        return
    rows = ss.get("_cm_rows") or []

    tab_r, tab_a, tab_f = st.tabs([":material/badge: Hourly rates",
                                   ":material/task_alt: Activities",
                                   ":material/upload_file: CSV"])
    with tab_r:
        d1, d2 = st.columns([1, 3], vertical_alignment="bottom")
        d1.number_input("Default rate /h", min_value=0.0, step=1.0,
                        key=f"cm_default_{g}",
                        help="For events whose resource and role have no "
                             "rate.")
        if _costwin.dated_defaults_text(rows):
            d1.caption(_costwin.dated_defaults_text(rows))
        can_suggest = bool(own) and interval
        if d2.button(f"Suggest from {', '.join(own)}" if own
                     else "Suggest from the log's costs",
                     icon=":material/auto_fix_high:", key=f"cm_suggest_{g}",
                     disabled=not can_suggest,
                     help="Reads each resource's hourly rate back from the "
                          "log's cost columns (median cost ÷ hours, with the "
                          "hours counted as chosen above); a role takes the "
                          "rate most of its events have. Needs start "
                          "timestamps and a cost column."):
            try:
                cur = _cm_draft(source_label, hours_label, g)
            except ValueError as exc:
                st.error(str(exc))
            else:
                got = _cm_suggest(lb, lk, csvc, own,
                                  _json.dumps(cur.get("working_hours")),
                                  rc, sc, fh)
                if not got:
                    st.warning("No rate could be read back: no event has "
                               "both a cost and a duration.")
                else:
                    keep = [r for r in cur["rows"]
                            if r[0] not in ("role", "resource")
                            and not (r[0] == "default" and not r[5])]
                    cur["rows"] = got + keep
                    _cm_seed(cur)
                    st.rerun(scope="fragment")
        roles_in = _costwin.performer_frame("role", perf, rows)
        res_in = _costwin.performer_frame("resource", perf, rows)
        rate_col = st.column_config.NumberColumn("Rate /h", min_value=0.0,
                                                 format="%.2f")
        from_col = st.column_config.DateColumn(
            "From", help="Optional: the rate applies to events from this "
                         "date on. Add a row with the same name and a later "
                         "date when a rate changes.")
        events_col = st.column_config.NumberColumn("Events", disabled=True)
        st.markdown(f"**Roles** · `{rc}`")
        ss[f"_cm_roles_df_{g}"] = st.data_editor(
            roles_in, key=f"cm_roles_{g}", num_rows="dynamic",
            hide_index=True, width="stretch",
            height=min(280, 38 + 35 * (len(roles_in) + 1)),
            column_config={"Rate /h": rate_col, "From": from_col,
                           "Events": events_col},
            disabled=["Events"])
        st.markdown(f"**Resources** · `{sc}` (a resource's own rate wins "
                    "over its role's; leave it blank to use the role's)")
        ss[f"_cm_res_df_{g}"] = st.data_editor(
            res_in, key=f"cm_res_{g}", num_rows="dynamic", hide_index=True,
            width="stretch",
            height=min(280, 38 + 35 * (len(res_in) + 1)),
            column_config={"Rate /h": rate_col, "From": from_col,
                           "Events": events_col},
            disabled=["Role", "Events"])
    with tab_a:
        st.caption("A **fixed cost** per execution, and a **working time** "
                   "that replaces the measured hours of the activity's "
                   "events (the time someone actually spends on it). "
                   + ("Measured hours are end − start, around the clock."
                      if interval else
                      "This log has no start times: without a working time "
                      "an activity costs its fixed part only."))
        act_in = _costwin.activity_frame(acts, rows)
        ss[f"_cm_act_df_{g}"] = st.data_editor(
            act_in, key=f"cm_acts_{g}", num_rows="dynamic", hide_index=True,
            width="stretch",
            height=min(380, 38 + 35 * (len(act_in) + 1)),
            column_config={
                "Fixed cost": st.column_config.NumberColumn(min_value=0.0,
                                                            format="%.2f"),
                "Working time (h)": st.column_config.NumberColumn(
                    min_value=0.0, format="%.2f"),
                "From": from_col,
                "Events": events_col,
                "Measured (h, median)": st.column_config.NumberColumn(
                    disabled=True, format="%.2f")},
            disabled=["Events", "Measured (h, median)"])

    problem = None
    try:
        draft = _cm_draft(source_label, hours_label, g)
    except ValueError as exc:
        draft, problem = None, str(exc)

    with tab_f:
        st.caption("One file for the whole rate table: a row per default, "
                   "role, resource or activity entry (`kind,name,"
                   "rate_per_hour,fixed_cost,working_hours,valid_from`). "
                   "Where costs come from, the hours and the currency stay "
                   "with the project.")
        f1, f2 = st.columns(2)
        if draft is not None:
            f1.download_button(
                "Save rates as CSV", CostModel.from_dict(draft).to_csv(),
                file_name=_safe_download_name(
                    f"{Path(str(ss.get('log_name', 'log'))).stem}_rates",
                    "") + ".csv",
                mime="text/csv", icon=":material/download:",
                key=f"cm_dl_{g}", width="stretch")
        up = f2.file_uploader("Load rates from CSV", type=["csv"],
                              key=f"cm_up_{g}")
        if up is not None:
            try:
                loaded = CostModel.rows_from_csv(up.getvalue())
            except ValueError as exc:
                st.error(f"That CSV could not be read: {exc}")
            else:
                base = dict(draft or {"source": "model"})
                base["rows"] = [r.as_list() for r in loaded]
                _cm_seed(base)
                st.toast(f"Loaded {len(loaded)} rate entr"
                         f"{'y' if len(loaded) == 1 else 'ies'}.",
                         icon=":material/upload_file:")
                st.rerun(scope="fragment")

    # The check: what the model makes of the whole log, against the log's
    # own costs when it has some.
    if problem:
        st.error(problem)
    elif draft is not None:
        cur = str(ss.get("cm_currency", "")).strip()
        try:
            total, check = _cm_check(lb, lk, csvc,
                                     _json.dumps(draft, sort_keys=True),
                                     rename_spec, own, fh)
        except Exception as exc:
            st.warning(f"The model could not be evaluated: {exc}")
        else:
            from pm4py_ucm.algo.cost import format_cost
            msg = (f"The model prices the whole log at "
                   f"**{format_cost(total, cur)}**.")
            if draft.get("priced_in_log"):
                msg += (" These prices came with the shared log: they were "
                        "computed before its dates were shifted.")
            else:
                _shipped = ss.get(_win.draft_key("cm", "cfg_cost_model")) \
                    or {}
                if _shipped.get("priced_in_log"):
                    try:
                        _was, _ = _cm_check(
                            lb, lk, csvc, _json.dumps(_shipped,
                                                      sort_keys=True),
                            rename_spec, (), fh)
                    except Exception:
                        _was = None
                    if _was is not None:
                        msg += (" Applying re-prices the shared log on its "
                                "shifted dates; the prices it came with "
                                f"total **{format_cost(_was, cur)}**.")
            if check and check["events"]:
                share = check["agree"] / check["events"]
                gap = (check["model_total"] / check["log_total"] - 1
                       if check["log_total"] else None)
                msg += (f" Against {', '.join(check['columns'])}: "
                        f"{check['agree']:,} of {check['events']:,} events "
                        f"({share:.0%}) agree; total "
                        f"{format_cost(check['model_total'], cur)} against "
                        f"{format_cost(check['log_total'], cur)} in the log"
                        + (f" ({gap:+.1%})." if gap is not None else "."))
                (st.success if gap is not None and abs(gap) < 0.02
                 else st.info)(msg, icon=":material/fact_check:")
            else:
                st.info(msg, icon=":material/calculate:")

    st.divider()
    b_gap, b_cancel, b_apply = st.columns([3, 1, 1.2])
    if b_cancel.button("Cancel", width="stretch", key="cm_cancel"):
        st.rerun()
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="cm_apply", disabled=draft is None):
        empty = not draft["rows"] and draft["source"] == "log"
        if draft.get("hours") == "calendar" and not ss.get(_CAL_KEY):
            # A stage-1 model's own working hours become the business
            # calendar the app (and its durations) can then use too.
            _win.commit(ss, _CAL_KEY, draft["working_hours"])
        ss[_win.draft_key("cm", "cfg_cost_model")] = draft
        _win.commit(ss, _costwin.KEY, None if empty else draft)
        ss.pop(_win.draft_key("cm", "cfg_cost_model"), None)
        _win.commit(ss, "cfg_currency", str(ss.get("cm_currency", "")).strip())
        st.rerun()
