"""The Authorisation… window and the Organisation view's *Authorisation*
tab (issue #349), beside their pure helpers in ``authwin.py``.

Who may perform each activity (a role, or a named resource), entered in a
table, suggested from the log or loaded from a CSV; and the check of every
event against it. The committed permissions are the plain dict
``cfg_permissions`` (registry ``permissions``, bind ``key``), saved in the
project. The script opens the window when ``_auth_requested`` is set.

Like the cost model's window, the window reads the raw log (as renamed):
with the privacy step on it lists the real names, which the permissions
are typed against; the check translates them to the pseudonyms the
filtered log holds (``authwin.for_log``). Nothing of the script is read,
and nothing is kept in a module variable.
"""
from __future__ import annotations

import json as _json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import pandas as pd
import streamlit as st

from ucm_app import authwin as _authwin
from ucm_app import windows as _win
from ucm_app.hosting import _CACHE_TTL
from ucm_app.inputs import OpenLog
from ucm_app.logdata import _filtered_log_df, _load_log_df, _privacy_mapping
from ucm_app.logio import _safe_download_name

# Spelled out: the drift guard reads draft_key("<window>", "cfg_…") calls.
_DRAFT = _win.draft_key("auth", "cfg_permissions")


# ---- cached computations ------------------------------------------------------

@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _auth_inventory(log_bytes: bytes, log_kind: str, csv_columns,
                    rename_spec: Tuple, _file_hash: str):
    """The (unfiltered) log's activities as renamed, roles and resources:
    what the window's table offers."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    return _authwin.inventory(df, dict(rename_spec))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _auth_suggest(log_bytes: bytes, log_kind: str, csv_columns,
                  rename_spec: Tuple, threshold_pct: float, kind: str,
                  _file_hash: str):
    """The permissions read from the (unfiltered) log at a threshold."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    return _authwin.suggested(df, threshold_pct, dict(rename_spec), kind)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _auth_preview(log_bytes: bytes, log_kind: str, csv_columns,
                  rename_spec: Tuple, perms_json: str, _file_hash: str):
    """The check of a draft on the whole (unfiltered, renamed) log: the
    window's preview counts."""
    from pm4py_ucm.algo.authorisation import check_authorisation
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    rm = dict(rename_spec)
    if rm:
        df = df.assign(**{"concept:name": df["concept:name"].map(
            lambda a: rm.get(a, a))})
    r = check_authorisation(df, _json.loads(perms_json))
    return r.counts, r.unknown_activities, r.notes


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _auth_check(log_bytes: bytes, log_kind: str, csv_columns,
                filter_spec: Tuple, perms_json: str, _file_hash: str):
    """The check on the log the views show (the filters in force; behind
    the privacy step, the permissions in pseudonyms)."""
    from pm4py_ucm.algo.authorisation import check_authorisation
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    priv = dict(filter_spec or ()).get("pseudonymise")
    mapping = (_privacy_mapping(log_bytes, log_kind, csv_columns, priv,
                                _file_hash) if priv else None)
    perms = _authwin.for_log(_json.loads(perms_json), mapping)
    return check_authorisation(df, perms)


# ---- the window ---------------------------------------------------------------

def _auth_seed(perms: Optional[Dict[str, Any]]) -> None:
    """Seed the window's table from ``perms`` under a new generation (the
    data editor keeps its own edits under its key, so a new table needs a
    new key)."""
    ss = st.session_state
    ss[_DRAFT] = {"rows": _authwin.rows_of(perms)}
    previous = int(ss.get("_auth_gen", 0))
    ss.pop(f"_auth_df_{previous}", None)
    ss["_auth_gen"] = previous + 1
    g = ss["_auth_gen"]
    ss.setdefault(f"auth_thr_{g}", float(ss.get(
        f"auth_thr_{previous}", _authwin.DEFAULT_THRESHOLD_PCT)))


def _open_authorisation_window() -> None:
    """Seed the window from the committed permissions and open it."""
    _auth_seed(st.session_state.get(_authwin.KEY))
    _authorisation_window()


@st.dialog("Authorisation", width="large")
def _authorisation_window():
    from pm4py_ucm.algo.authorisation import Permissions
    ss = st.session_state
    g = int(ss.get("_auth_gen", 1))
    lb, lk, fh = ss["log_bytes"], ss["log_kind"], ss["log_hash"]
    csvc = ss.get("applied_csv_columns")
    rename_spec = tuple(sorted((ss.get("rename_map_applied") or {}).items()))
    seeded = ss.get(_DRAFT) or {}
    st.caption(
        "Who may perform each activity. An event is **permitted** when its "
        "role, or its resource, has a row for its activity (a resource row "
        "adds a named person beside the roles). An activity with no row is "
        "**not checked**. An event with no role, and no row for its "
        "resource, is **undetermined**, not a violation. A resource with "
        "several roles is judged by the role recorded on each event.")
    try:
        inv = _auth_inventory(lb, lk, csvc, rename_spec, fh)
    except Exception as exc:
        st.error(f"The log could not be read: {exc}")
        return
    if not inv["roles"]:
        st.caption(":material/info: This log has no `org:role` column: "
                   "only resource rows can grant a permission, and Suggest "
                   "reads resources.")

    s1, s2, s3 = st.columns([1.2, 1.4, 1.4], vertical_alignment="bottom")
    s1.number_input("Threshold (%)", min_value=0.0, max_value=100.0,
                    step=1.0, key=f"auth_thr_{g}",
                    help="Suggest keeps, for each activity, the roles that "
                         "perform at least this share of its events. 5 % "
                         "keeps every role that does the work as a matter "
                         "of course and leaves out the odd exception, which "
                         "is what the check is there to show.")
    kind = "role" if inv["roles"] else "resource"

    # Callbacks, not buttons handled in the body: they run before the
    # window is drawn again, so the table is seeded under its new key
    # before anything reads it (the Filters window's lesson, #190).
    def _suggest():
        _auth_seed(_auth_suggest(lb, lk, csvc, rename_spec,
                                 float(ss.get(f"auth_thr_{g}") or 0.0),
                                 kind, fh))

    s2.button(f"Suggest {kind}s from the log",
              icon=":material/auto_fix_high:", key=f"auth_suggest_{g}",
              width="stretch", on_click=_suggest,
              help="Replaces the table with what the log does at the "
                   "threshold.")
    s3.button("Clear the table", icon=":material/delete_sweep:",
              key=f"auth_clear_{g}", width="stretch",
              on_click=lambda: _auth_seed(None))
    g = int(ss.get("_auth_gen", 1))
    seeded = ss.get(_DRAFT) or {}

    table_in = _authwin.frame(seeded)
    ss[f"_auth_df_{g}"] = st.data_editor(
        table_in, key=f"auth_tbl_{g}", num_rows="dynamic", hide_index=True,
        width="stretch", height=min(420, 38 + 35 * (len(table_in) + 1)),
        column_config={
            "Activity": st.column_config.SelectboxColumn(
                options=_authwin.activity_options(inv, seeded),
                required=True, width="medium"),
            "Kind": st.column_config.SelectboxColumn(
                options=["role", "resource"], default="role", required=True,
                width="small"),
            "Name": st.column_config.SelectboxColumn(
                options=_authwin.name_options(inv, seeded), required=True,
                width="medium",
                help="A role (org:role) or a resource (org:resource)."),
        })

    problem, draft = None, None
    try:
        draft = _authwin.from_frame(ss.get(f"_auth_df_{g}"))
    except ValueError as exc:
        problem = str(exc)

    with st.expander("CSV: save or load the table",
                     icon=":material/upload_file:"):
        st.caption("One row per permission: `activity,kind,name`, with kind "
                   "`role` or `resource`. Loading replaces the table.")
        f1, f2 = st.columns(2)
        if draft is not None:
            f1.download_button(
                "Save permissions as CSV",
                Permissions.from_dict(draft).to_csv(),
                file_name=_safe_download_name(
                    f"{Path(str(ss.get('log_name', 'log'))).stem}"
                    "_permissions", "") + ".csv",
                mime="text/csv", icon=":material/download:",
                key=f"auth_dl_{g}", width="stretch")
        def _load(key=f"auth_up_{g}"):
            up = ss.get(key)
            if up is None:
                return
            try:
                loaded = Permissions.from_csv(up.getvalue())
            except ValueError as exc:
                ss["_auth_msg"] = f"That CSV could not be read: {exc}"
            else:
                _auth_seed(loaded.to_dict())
                ss["_auth_msg"] = (f"Loaded {len(loaded)} permission"
                                   f"{'' if len(loaded) == 1 else 's'}.")

        f2.file_uploader("Load permissions from CSV", type=["csv"],
                         key=f"auth_up_{g}", on_change=_load)
        msg = ss.pop("_auth_msg", None)
        if msg:
            (st.error if msg.startswith("That CSV") else st.success)(msg)

    if problem:
        st.error(problem)
    elif draft is not None and draft["rows"]:
        try:
            counts, unknown, notes = _auth_preview(
                lb, lk, csvc, rename_spec, _authwin.as_json(draft), fh)
        except Exception as exc:
            st.warning(f"The permissions could not be checked: {exc}")
        else:
            msg = (f"On the whole log: **{counts['violations']:,}** of "
                   f"{counts['checked']:,} checked events violate a "
                   f"permission, in {counts['cases_with_violation']:,} of "
                   f"{counts['cases']:,} cases")
            if counts["undetermined"]:
                msg += f"; {counts['undetermined']:,} undetermined"
            if counts["unchecked"]:
                msg += (f"; {counts['unchecked']:,} events of activities "
                        "without permissions not checked")
            st.info(msg + "." + "".join(" " + n for n in notes),
                    icon=":material/fact_check:")
            if unknown:
                st.caption(":material/help: Not in this log: "
                           + ", ".join(f"`{a}`" for a in unknown) + ".")

    st.divider()
    _gap, b_cancel, b_apply = st.columns([3, 1, 1.2])
    if b_cancel.button("Cancel", width="stretch", key="auth_cancel"):
        ss.pop(_DRAFT, None)
        st.rerun()
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="auth_apply", disabled=draft is None):
        _win.commit(ss, _authwin.KEY, draft if draft["rows"] else None)
        ss.pop(_DRAFT, None)
        st.rerun()


# ---- the Organisation view's tab ------------------------------------------------

def _fmt_share(v) -> str:
    return "—" if v is None or pd.isna(v) else f"{float(v):.1%}"


def authorisation_tab(log: OpenLog) -> None:
    """The check on the log the views show, and the way to edit the
    permissions."""
    ss = st.session_state
    (log_bytes, log_kind, csv_columns, file_hash, log_name,
     filter_spec) = log
    perms = _authwin.active(ss)
    st.button("Edit permissions…" if perms else "Set up permissions…",
              icon=":material/verified_user:", key="org_auth_btn",
              type="secondary" if perms else "primary",
              on_click=lambda: st.session_state.update(_auth_requested=True))
    if not perms:
        st.markdown("**No permissions yet.** Say which roles (or which "
                    "people) may perform each activity, and every event "
                    "performed by someone else is flagged here.")
        st.caption("Suggest reads a first table from the log: the roles "
                   "that perform each activity in at least 5 % of its "
                   "events. Separation of duties (two activities of a case "
                   "that one person must not both do) is not checked.")
        return
    st.caption(_authwin.describe(perms) + ".")
    try:
        r = _auth_check(log_bytes, log_kind, csv_columns, filter_spec,
                        _authwin.as_json(perms), file_hash)
    except Exception as exc:
        st.warning(f"The check could not run: {exc}")
        return
    c = r.counts
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Checked events", f"{c['checked']:,}",
              help="Events of an activity that has at least one "
                   "permission.")
    m2.metric("Violations", f"{c['violations']:,}",
              f"{r.violation_share:.1%} of checked", delta_color="off",
              help="Events whose role, and whose resource, have no "
                   "permission for the activity.")
    m3.metric("Cases with a violation", f"{c['cases_with_violation']:,}",
              f"{r.case_share:.1%} of {c['cases']:,}", delta_color="off")
    m4.metric("Undetermined", f"{c['undetermined']:,}",
              help="Events of a checked activity with no role, whose "
                   "resource has no permission either: not counted as "
                   "violations.")
    m5.metric("Not checked", f"{c['unchecked']:,}",
              help="Events of activities without any permission.")
    for note in r.notes:
        st.caption(":material/info: " + note)
    if r.unchecked_activities:
        st.caption(":material/visibility_off: Not checked (no permission): "
                   + ", ".join(f"`{a}`" for a in r.unchecked_activities[:12])
                   + (f" and {len(r.unchecked_activities) - 12} more"
                      if len(r.unchecked_activities) > 12 else "") + ".")
    if r.unknown_activities:
        st.caption(":material/help: Permissions for activities not in this "
                   "log (as filtered): "
                   + ", ".join(f"`{a}`" for a in r.unknown_activities) + ".")
    if not c["violations"]:
        st.success("No event breaks a permission.",
                   icon=":material/verified_user:")
    share_cfg = {"share": st.column_config.NumberColumn(
        "Share", format="percent",
        help="Violations over the checked events of the row.")}
    t_act, t_role, t_res, t_case, t_ev = st.tabs([
        "Per activity", "Per role", "Per resource", "Per case",
        f"Violating events ({c['violations']:,})"])
    for tab, frame in ((t_act, r.by_activity), (t_role, r.by_role),
                       (t_res, r.by_resource)):
        with tab:
            st.dataframe(frame, hide_index=True, width="stretch",
                         column_config=share_cfg,
                         height=min(420, 38 + 35 * max(len(frame), 1)))
    with t_case:
        st.dataframe(r.by_case, hide_index=True, width="stretch",
                     height=min(420, 38 + 35 * max(len(r.by_case), 1)))
    stem = _safe_download_name(f"{Path(log_name or 'log').stem}_violations",
                               "")
    with t_ev:
        st.dataframe(r.violations.head(5000), hide_index=True,
                     width="stretch",
                     height=min(420, 38 + 35 * max(len(r.violations), 1)))
        if len(r.violations) > 5000:
            st.caption(f"The first 5,000 of {len(r.violations):,}; the CSV "
                       "has them all.")
        st.download_button(
            "Violating events CSV",
            data=r.violations.to_csv(index=False).encode("utf-8"),
            file_name=f"{stem}.csv", mime="text/csv", key="org_auth_dl",
            icon=":material/download:")
