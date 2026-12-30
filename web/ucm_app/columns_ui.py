"""The Log columns & costs… window (#191) and the two mappers a table
goes through (out of the app script with #312): which column is the case,
the activity, the timestamps, the performer and the costs; and, for a wide
table, which columns are milestones.

The column mapper is shared by this window and by the Open window's column
step, which stays in the script with the wide mapper's step (#314). Every
function takes what it needs as arguments; nothing of the script is read,
and nothing is kept in a module variable.
"""
from __future__ import annotations

from typing import Dict
from typing import List
from typing import Optional
import hashlib
import json as _json

from pm4py_ucm.util.wide import layout_missing_columns as _wide_missing
from pm4py_ucm.util.wide import milestone_activity as _wide_activity
import pandas as pd
import pm4py_ucm
import streamlit as st

from pm4py_ucm.project import tables as _tables
from ucm_app import costwin as _costwin
from ucm_app import guide_ui as _guideui
from ucm_app import wide as _wide
from ucm_app import windows as _win
from ucm_app.constants import _CSV_AUTOPICK
from ucm_app.constants import _NONE_OPT
from ucm_app.constants import _RES_BUILTIN
from ucm_app.constants import _RES_OTHER
from ucm_app.constants import _SAMPLES_DIR
from ucm_app.constants import _TABLE_KINDS
from ucm_app.hosting import _CACHE_TTL
from ucm_app.logdata import _load_log_df
from ucm_app.logio import _autopick_column
from ucm_app.logio import _csv_dayfirst_ambiguous
from ucm_app.logio import _csv_late_starts
from ucm_app.logio import _csv_mapping_problem
from ucm_app.logio import _csv_mapping_tuple
from ucm_app.logio import _csv_sheet
from ucm_app.logio import _csv_start_col
from ucm_app.logio import _excel_sheets
from ucm_app.logio import _list_samples
from ucm_app.logio import _read_table_bytes
from ucm_app.logio import _table_columns
from ucm_app.mining import _cost_column_options
from ucm_app.state import _seed_csv_state
from ucm_app.tables import _TABLE_LABELS


#: The performer attribute's fixed choices (a project stores the attribute;
#: ``cfg_resource_choice`` is one of these, with any other attribute as
#: "Other..." and its name in ``cfg_resource_custom``).
_RES_OPTS = _RES_BUILTIN + [_RES_OTHER, "(none)"]


_RES_CUSTOM_DEFAULT = "org:role, org:resource, org:group"


#: The column step's roles, in dropdown order. "Other" columns stay in the
#: log as attributes, as they always have.
_ROLE_CASE, _ROLE_ACT, _ROLE_TS = "Case id", "Activity", "Timestamp (complete)"


_ROLE_START, _ROLE_ROLE, _ROLE_RES = "Start timestamp", "Role", "Resource"


_ROLE_COST, _ROLE_OTHER = "Cost — summed per event", "Other (kept as attribute)"


_COLUMN_ROLES = [_ROLE_OTHER, _ROLE_CASE, _ROLE_ACT, _ROLE_TS, _ROLE_START,
                 _ROLE_ROLE, _ROLE_RES, _ROLE_COST]


#: The roles picked one column each in the column step, and whether
#: "(none)" is allowed.
_PICK_ROLES = [(_ROLE_CASE, False), (_ROLE_ACT, False), (_ROLE_TS, False),
               (_ROLE_START, True), (_ROLE_ROLE, True), (_ROLE_RES, True)]


#: The auto-pick's widget keys, in the order of _CSV_AUTOPICK, as roles.
_AUTOPICK_ROLE = {"csv_case": _ROLE_CASE, "csv_activity": _ROLE_ACT,
                  "csv_timestamp": _ROLE_TS, "csv_start": _ROLE_START,
                  "csv_role": _ROLE_ROLE, "csv_resource": _ROLE_RES}


def _guess_roles(columns) -> Dict[str, str]:
    """Each column's role as the mapping panel's auto-pick guesses it."""
    roles = {c: _ROLE_OTHER for c in columns}
    taken = set()
    for i, (key, cands, with_none) in enumerate(_CSV_AUTOPICK):
        pick = _autopick_column(columns, cands, include_none=with_none,
                                fallback_index=i)
        if pick != _NONE_OPT and pick not in taken:
            roles[pick] = _AUTOPICK_ROLE[key]
            taken.add(pick)
    return roles


def _say_competing(columns, picks) -> None:
    """Warn when another column could be the case or the activity too."""
    competing = _tables.competing_columns(columns)
    for key, role in (("csv_case", _ROLE_CASE), ("csv_activity", _ROLE_ACT)):
        named = competing.get(key, [])
        if picks.get(role) in named:
            others = ", ".join(f"`{c}`" for c in named if c != picks[role])
            st.markdown(f":orange[:material/warning:] **{role}** is read from "
                        f"`{picks[role]}`; {others} could be it too.")


def _column_mapper(payload: bytes, kind: str, fh: str, prefix: str,
                   seed=None, check_title: str = "Check before opening"):
    """Say what a table's columns mean: the worksheet, one dropdown per role,
    the cost columns, a preview whose headers name each column's role, the
    date order, and a check. Shared by the Open window's column step and the
    *Log columns, performers & costs* window (#188, #191).

    ``prefix`` keeps each window's widgets apart; ``seed`` is
    ``{"mapping": csv_columns, "costs": [...]}`` to start from an applied
    mapping (else the headers are guessed, once per file and sheet). Returns
    ``{"ok", "mapping", "costs", "sheet"}``, or ``None`` when the file cannot
    be read.
    """
    ss = st.session_state

    def k(name):
        return f"{prefix}::{fh}::{name}"

    seed = seed or {}
    seed_map = seed.get("mapping")
    sheet = ""
    if kind == "xlsx":
        try:
            sheets = _excel_sheets(payload, fh)
        except Exception as exc:
            st.error(f"Could not open the workbook: {exc}")
            return None
        if len(sheets) > 1:
            if ss.get(k("sheet")) not in sheets:
                ss[k("sheet")] = (_csv_sheet(seed_map) if seed_map
                                  and _csv_sheet(seed_map) in sheets
                                  else sheets[0])
            sheet = st.selectbox("Worksheet", sheets, key=k("sheet"),
                                 help="The event log is read from this sheet.")
    try:
        columns = _table_columns(payload, kind, sheet, fh)
        preview = _read_table_bytes(payload, kind, sheet, nrows=6)
    except Exception as exc:
        st.error(f"Could not read the columns: {exc}")
        return None
    if not columns:
        st.error(f"No columns found in this {_TABLE_LABELS[kind]}.")
        return None

    # Pick by role, not by column (#188): six dropdowns and one cost list,
    # however many attribute columns the file has; every column no role
    # names stays in the log as an attribute.
    def pick_key(role):
        return k(f"pick::{sheet}::{role}")
    cost_key, dayfirst_key = k(f"costs::{sheet}"), k(f"dayfirst::{sheet}")
    seeded = k(f"seeded::{sheet}")
    if not ss.get(seeded):
        if seed_map and (_csv_sheet(seed_map) or "") == sheet:
            g = {_ROLE_CASE: seed_map[0], _ROLE_ACT: seed_map[1],
                 _ROLE_TS: seed_map[2], _ROLE_ROLE: seed_map[3],
                 _ROLE_RES: seed_map[4],
                 _ROLE_START: _csv_start_col(seed_map) or ""}
            cost_seed = [c for c in (seed.get("costs") or []) if c in columns]
            dayfirst = bool(seed_map[5]) if len(seed_map) > 5 else False
        else:
            guess = _guess_roles(columns)
            g = {r: next((c for c, x in guess.items() if x == r), "")
                 for r in _COLUMN_ROLES}
            try:
                # Columns named like a cost, read with the guessed mapping.
                _, cost_guess = _cost_column_options(
                    payload, kind, _csv_mapping_tuple(
                        g[_ROLE_CASE], g[_ROLE_ACT], g[_ROLE_TS],
                        g[_ROLE_ROLE], g[_ROLE_RES], False, g[_ROLE_START],
                        sheet), (), fh)
            except Exception:
                cost_guess = []
            cost_seed = [c for c in columns
                         if c in cost_guess and guess[c] == _ROLE_OTHER]
            dayfirst = False
        for role, optional in _PICK_ROLES:
            val = g.get(role) or ""
            ss[pick_key(role)] = (val if val in columns else
                                  (_NONE_OPT if optional else columns[0]))
        ss[cost_key] = cost_seed
        ss[dayfirst_key] = dayfirst
        ss[seeded] = True
    st.caption("Which column holds what. Every other column stays in the log "
               "as an attribute (for filters, families and splits).")
    for row in (_PICK_ROLES[:3], _PICK_ROLES[3:]):
        for cell, (role, optional) in zip(st.columns(3), row):
            cell.selectbox(role, ([_NONE_OPT] if optional else []) + columns,
                           key=pick_key(role))
    costs = st.multiselect(
        _ROLE_COST, columns, key=cost_key,
        help="Numeric columns that hold a cost per event; their sum is the "
             "event's cost. Columns named like a cost are picked for you.")
    picks = {role: ss[pick_key(role)] for role, _ in _PICK_ROLES
             if ss[pick_key(role)] != _NONE_OPT}

    # The preview names each column's role in its header, above the data.
    header: Dict[str, List[str]] = {}
    for role, col in picks.items():
        header.setdefault(col, []).append(role)
    for col in costs:
        header.setdefault(col, []).append("Cost")
    st.dataframe(
        preview, hide_index=True, width="stretch", height=250,
        column_config={col: st.column_config.Column(
            label=f"{' + '.join(rs)} · {col}") for col, rs in header.items()})
    clashes = [c for c, rs in header.items() if len(rs) > 1]
    dayfirst = st.checkbox(
        "Day-first dates (dd/mm/yyyy)", key=dayfirst_key,
        help="Read 03/06/2024 as 3 June rather than 6 March. ISO dates "
             "(2024-06-03) read the same either way.")

    # The check.
    def one(role):
        return [picks[role]] if role in picks else []
    problems = [f"`{c}` is chosen for two roles ({' and '.join(header[c])})"
                for c in clashes]
    for role in (_ROLE_CASE, _ROLE_ACT, _ROLE_TS):
        n = len(one(role))
        if n != 1:
            problems.append(f"choose exactly one **{role}** column "
                            f"({n} now)")
    mapping = None
    ok = False
    pick = {r: (one(r) or [""])[0] for r in _COLUMN_ROLES}
    if not problems:
        mapping = _csv_mapping_tuple(
            pick[_ROLE_CASE], pick[_ROLE_ACT], pick[_ROLE_TS],
            pick[_ROLE_ROLE], pick[_ROLE_RES], dayfirst, pick[_ROLE_START],
            sheet)
        bad = _csv_mapping_problem(payload, kind, mapping, fh)
        if bad:
            problems.append(bad)
    with st.container(border=True):
        st.markdown(f"**:material/fact_check: {check_title}**")
        if problems:
            for msg in problems:
                st.markdown(f":red[:material/close:] {msg}")
        else:
            try:
                df = _load_log_df(payload, kind, mapping, fh)
                st.markdown(
                    f":green[:material/check:] **{df['case:concept:name'].nunique():,}"
                    f"** cases · **{len(df):,}** events · "
                    f"**{df['concept:name'].nunique():,}** activities")
                for col, label in (("org:role", "role"),
                                   ("org:resource", "resource")):
                    if col in df.columns:
                        miss = float(df[col].isna().mean())
                        if miss:
                            st.markdown(f":orange[:material/warning:] "
                                        f"{miss:.0%} of events have no "
                                        f"{label}.")
                if not seed_map:
                    _say_competing(columns, picks)
                late, checked = _csv_late_starts(payload, kind, mapping, fh)
                if late:
                    st.markdown(f":orange[:material/schedule:] In {late:,} "
                                f"of the first {checked:,} rows the start is "
                                "after the completion.")
                elif pick[_ROLE_START]:
                    st.markdown(":green[:material/check:] starts never after "
                                "completions")
                if (not dayfirst and _csv_dayfirst_ambiguous(
                        payload, kind, sheet, pick[_ROLE_TS], fh)):
                    st.markdown(":orange[:material/event:] the dates are "
                                "ambiguous (e.g. 03/06/2024) and read "
                                "month-first: tick *Day-first dates* if this "
                                "log was written day-first.")
                if costs:
                    num = [c for c in costs
                           if pd.api.types.is_numeric_dtype(preview[c])]
                    if len(num) < len(costs):
                        st.markdown(":orange[:material/warning:] not a "
                                    "number, ignored as a cost: "
                                    + ", ".join(f"`{c}`" for c in costs
                                                if c not in num))
                    costs = num
                ok = True
            except Exception as exc:
                st.markdown(f":red[:material/close:] could not read the log "
                            f"this way: {exc}")
    return {"ok": ok, "mapping": mapping, "costs": list(costs),
            "sheet": sheet}


@st.cache_data(show_spinner=False, max_entries=8, ttl=_CACHE_TTL)
def _wide_convert(payload: bytes, kind: str, sheet: str, layout_text: str,
                  _fh: str):
    """A wide table converted with a layout (#183): the event log as CSV
    bytes, the conversion report, the first cases' events (the preview) and
    the number of activities. Cached per file and layout."""
    lay = _json.loads(layout_text)
    df = _read_table_bytes(payload, kind, sheet, text_cols=(lay["case"],))
    log, rep = pm4py_ucm.wide_to_long(
        df, lay["case"], lay["milestones"], dayfirst=lay["dayfirst"],
        return_report=True)
    first = log["case:concept:name"].drop_duplicates().head(3)
    return (_wide.to_csv_bytes(log), rep,
            log[log["case:concept:name"].isin(first)],
            int(log["concept:name"].nunique()))


def _wide_mapper(payload: bytes, kind: str, fh: str, name: str):
    """The column step for a wide table (#183): the case column, the
    milestone columns (each an activity, with an optional resource and
    start column), a saved layout to load or save, a preview and a check.
    Returns ``{"ok", "csv", "name", "mapping", "costs"}`` (the converted
    log), or ``None`` when the file cannot be read."""
    ss = st.session_state

    def k(n):
        return f"wide::{fh}::{n}"

    sheet = ""
    if kind == "xlsx":
        try:
            sheets = _excel_sheets(payload, fh)
        except Exception as exc:
            st.error(f"Could not open the workbook: {exc}")
            return None
        if len(sheets) > 1:
            if ss.get(k("sheet")) not in sheets:
                ss[k("sheet")] = sheets[0]
            sheet = st.selectbox("Worksheet", sheets, key=k("sheet"),
                                 help="The cases are read from this sheet.")
    try:
        columns = [str(c) for c in _table_columns(payload, kind, sheet, fh)]
        head = _read_table_bytes(payload, kind, sheet, nrows=200)
    except Exception as exc:
        st.error(f"Could not read the columns: {exc}")
        return None
    if len(columns) < 2:
        st.error("A wide table needs a case column and at least one "
                 "milestone column.")
        return None
    dates = _wide.timestamp_columns(head)

    # A saved layout, applied before the widgets it sets are drawn.
    lay_name = _wide.layout_file_name(name)

    def apply_layout(raw: bytes, label: str) -> bool:
        """Set the widgets below from a saved layout; False when it does
        not fit this table (the message says why)."""
        try:
            lay = pm4py_ucm.wide_layout_from_dict(
                _json.loads(raw.decode("utf-8-sig")))
        except Exception as exc:
            ss[k("layout_msg")] = ("error", f"`{label}` is not a saved "
                                            f"layout: {exc}")
            return False
        missing = _wide_missing(lay, columns)
        if lay["sheet"] and lay["sheet"] != sheet:
            ss[k("layout_msg")] = (
                "warn", f"`{label}` is for the worksheet "
                f"**{_md_text(lay['sheet'])}**: choose it above.")
            return False
        if missing:
            ss[k("layout_msg")] = (
                "error", f"`{label}` names columns this table does not "
                "have: " + ", ".join(f"`{c}`" for c in missing))
            return False
        ss[k("case")] = lay["case"]
        ss[k("ms")] = [m["column"] for m in lay["milestones"]]
        ss[k("saved")] = {m["column"]: m for m in lay["milestones"]}
        ss[k("dayfirst")] = bool(lay["dayfirst"])
        ss[k("ed_n")] = ss.get(k("ed_n"), 0) + 1
        ss[k("layout_msg")] = ("ok", f"Layout `{label}` applied.")
        return True

    # A bundled sample may come with its layout beside it: one click.
    sample_lay = _SAMPLES_DIR / lay_name
    if _sample_has_layout(name, payload) and not ss.get(k("sample_lay_done")):
        if st.button(f"Use the layout saved with this sample ({lay_name})",
                     icon=":material/auto_fix_high:", key=k("sample_lay")):
            ss[k("sample_lay_done")] = True
            apply_layout(sample_lay.read_bytes(), lay_name)
            st.rerun(scope="fragment")
    up = st.file_uploader(
        f"Load a saved layout ({lay_name})", type=["json"],
        key=k("layout_up"),
        help="A layout saved from this window for a file like this one: "
             "its case column, milestones, activity names and date order.")
    if up is not None and ss.get(k("layout_done")) != up.file_id:
        if apply_layout(up.getvalue(), up.name):
            ss[k("layout_done")] = up.file_id
    msg = ss.get(k("layout_msg"))
    if msg:
        icon = {"ok": ":green[:material/check:]",
                "warn": ":orange[:material/warning:]",
                "error": ":red[:material/close:]"}[msg[0]]
        st.markdown(f"{icon} {msg[1]}")

    st.caption("One row per case: pick the case column, then tick the "
               "milestones — each timestamp column becomes an activity, "
               "and an empty cell is no event. Every other column stays as "
               "a case attribute.")
    if ss.get(k("case")) not in columns:
        ss[k("case")] = _wide.case_guess(columns, head, dates)
    case = st.selectbox("Case id", columns, key=k("case"))
    options = ([c for c in dates if c != case]
               + [c for c in columns if c not in dates and c != case])
    ss[k("ms")] = [c for c in ss.get(k("ms"), []) if c in options]
    ms = st.multiselect(
        "Milestones (in order)", options, key=k("ms"),
        help="The columns holding when each case reached a milestone. "
             "Columns that read as dates are listed first. The order you "
             "pick them in breaks ties between equal times.")
    saved = ss.get(k("saved"), {})
    if ms:
        other = [_NONE_OPT] + [c for c in columns
                               if c != case and c not in ms]
        rows = _wide.milestone_rows(ms, saved)
        for r in rows:
            for f in ("resource", "start"):
                r[f] = r[f] if r[f] in other else _NONE_OPT
        ed_key = k("ed::{}::{}".format(
            ss.get(k("ed_n"), 0),
            hashlib.sha256("\x1f".join(ms).encode()).hexdigest()[:8]))
        edited = st.data_editor(
            pd.DataFrame(rows), key=ed_key, hide_index=True,
            num_rows="fixed", width="stretch",
            column_config={
                "column": st.column_config.TextColumn(
                    "Milestone column", disabled=True),
                "activity": st.column_config.TextColumn(
                    "Activity", required=True,
                    help="The activity's name in the log"),
                "resource": st.column_config.SelectboxColumn(
                    "Who (resource column)", options=other,
                    help="Optional: the column naming who reached this "
                         "milestone (performers, hand-over)"),
                "start": st.column_config.SelectboxColumn(
                    "Start column", options=other,
                    help="Optional: when this activity started, for a "
                         "service time"),
            })
        saved = {r["column"]: {
            "column": r["column"],
            "activity": (str(r["activity"]).strip()
                         if r["activity"] is not None else ""),
            "resource": None if r["resource"] in (None, _NONE_OPT)
            else r["resource"],
            "start": None if r["start"] in (None, _NONE_OPT) else r["start"],
        } for r in edited.to_dict("records")}
        ss[k("saved")] = {**ss.get(k("saved"), {}), **saved}
    ss.setdefault(k("dayfirst"), False)
    dayfirst = st.checkbox(
        "Day-first dates (dd/mm/yyyy)", key=k("dayfirst"),
        help="Read 03/06/2024 as 3 June rather than 6 March.")

    problems = []
    if not ms:
        problems.append("tick at least one **milestone** column")
    milestones = [saved[c] for c in ms if c in saved]
    for m in milestones:
        if not m["activity"]:
            m["activity"] = _wide_activity(m["column"])
    layout = (pm4py_ucm.wide_layout(case, milestones, dayfirst=dayfirst,
                                    sheet=sheet) if milestones else None)
    out = {"ok": False, "csv": None, "name": _wide.converted_name(name),
           "mapping": None, "costs": []}
    with st.container(border=True):
        st.markdown("**:material/fact_check: Check before opening**")
        if problems:
            for p in problems:
                st.markdown(f":red[:material/close:] {p}")
        else:
            try:
                csv, rep, first, n_act = _wide_convert(
                    payload, kind, sheet, _wide.layout_json(layout), fh)
            except Exception as exc:
                st.markdown(f":red[:material/close:] could not convert the "
                            f"table this way: {exc}")
                csv = None
            if csv is not None and not rep["events"]:
                st.markdown(":red[:material/close:] no milestone cell reads "
                            "as a date: no events.")
            elif csv is not None:
                st.markdown(
                    f":green[:material/check:] **{rep['cases']:,}** cases · "
                    f"**{rep['events']:,}** events · **{n_act:,}** "
                    "activities")
                if rep["skipped"]:
                    st.markdown(f":grey[:material/remove:] {rep['skipped']:,} "
                                "empty milestone cells: no event there "
                                "(skipped milestones).")
                for col, n in rep["unparsed"].items():
                    st.markdown(f":orange[:material/warning:] `{col}`: "
                                f"{n:,} cells that are not dates, left out.")
                if rep["tied_cases"]:
                    st.markdown(
                        f":orange[:material/drag_handle:] "
                        f"{rep['tied_cases']:,} cases have two milestones "
                        "at the same time: their order follows the order "
                        "of the milestones above.")
                st.caption("The first cases, as events:")
                st.dataframe(first, hide_index=True, width="stretch",
                             height=min(250, 36 + 35 * len(first)))
                out.update(ok=True, csv=csv,
                           mapping=_wide.long_mapping(rep, milestones))
    if layout is not None:
        c_lay, c_csv = st.columns(2)
        c_lay.download_button(
            "Save this layout", _wide.layout_json(layout).encode("utf-8"),
            file_name=lay_name, mime="application/json",
            icon=":material/save:", width="stretch", key=k("lay_dl"),
            help="To load it the next time you open a file like this one.")
        if out["ok"]:
            c_csv.download_button(
                "Download the converted log", out["csv"],
                file_name=out["name"], mime="text/csv",
                icon=":material/download:", width="stretch", key=k("csv_dl"),
                help="The event log the app opens: keep it with a project "
                     "or an exported script, which refer to this file.")
    return out


def _go_wide(name: Optional[str] = None, data: Optional[bytes] = None):
    """Move the Open window to its wide-table step (#183), holding a table
    when one is given (else the step asks for it)."""
    ss = st.session_state
    if data is not None:
        ss["_open_log"] = {"name": name, "data": data}
    else:
        ss.pop("_open_log", None)
    ss["_open_step"] = "wide"


def _sample_has_layout(name: str, data: Optional[bytes] = None) -> bool:
    """Whether this is a bundled sample with its wide layout beside it (a
    wide table). With ``data``, the file must also BE that sample, not
    another one of the same name."""
    if not (_SAMPLES_DIR / _wide.layout_file_name(name)).is_file():
        return False
    path = next((p for p in _list_samples() if p.name == name), None)
    return path is not None and (data is None or path.read_bytes() == data)


def _md_text(text: str) -> str:
    """Plain text made safe inside st.markdown (no emphasis, links, …)."""
    out = str(text)
    for ch in "\\`*_[]<>#|~$":
        out = out.replace(ch, "\\" + ch)
    return out


#: The settings this window edits, with their defaults (draft / apply).
_COLS_WINDOW = {"cfg_resource_choice": "org:role",
                "cfg_resource_custom": _RES_CUSTOM_DEFAULT,
                "cfg_min_support": 0.0, "cfg_cost_cols": [],
                "cfg_currency": ""}


def _open_columns_window(candidates) -> None:
    """Seed the window's drafts from the committed settings and open it."""
    ss = st.session_state
    seed = {}
    # An "Other..." attribute that is one of the candidates is shown as
    # itself in the performer box.
    names = [c["attribute"] for c in candidates]
    if (ss.get("cfg_resource_choice") == _RES_OTHER
            and str(ss.get("cfg_resource_custom", "")).strip() in names):
        seed["cfg_resource_choice"] = str(ss["cfg_resource_custom"]).strip()
    _win.open_drafts(ss, "columns", _COLS_WINDOW, seed=seed)
    # The column table starts from the applied mapping each time it opens.
    for key in [k for k in ss if str(k).startswith("cols::")]:
        ss.pop(key, None)
    _columns_window(candidates)


def _performer_note(row) -> str:
    """The candidates table's verdict for one attribute (plain text)."""
    if row["case_level"]:
        return "case-level — constant within a case: not a performer"
    if row["recommended"]:
        return (f"✓ recommended — one value per activity for "
                f"{row['clean']:.0%} of the activities: a clean component "
                "per value")
    if row["per_activity"] > 1.5:
        return ("individuals — several per activity: busy maps, use with "
                "Min support")
    return (f"one value per activity for {row['clean']:.0%} of the "
            "activities")


@st.dialog("Log columns, performers & costs", width="large")
def _columns_window(candidates):
    ss = st.session_state
    kind, fh = ss["log_kind"], ss["log_hash"]
    table = kind in _TABLE_KINDS
    st.caption("What the log's attributes mean. Apply changes them all at "
               "once" + (", and re-reads the log when its columns change."
                         if table else "."))

    got = None
    if table:
        st.markdown("**:material/table: Columns**")
        got = _column_mapper(
            ss["log_bytes"], kind, fh, "cols",
            seed={"mapping": ss.get("applied_csv_columns"),
                  "costs": ss.get("cfg_cost_cols") or []},
            check_title="Check")
        if got is None:
            return

    st.markdown("**:material/group: Performers — who executes the "
                "activities (the map's components)**")
    if candidates:
        st.dataframe(
            pd.DataFrame([{
                "Event attribute": r["attribute"],
                "Values": r["values"],
                "Per activity": f"{r['per_activity']:g} (median)",
                "Recommendation": _performer_note(r),
            } for r in candidates]),
            hide_index=True, width="stretch",
            height=min(320, 38 + 35 * len(candidates)))
        st.caption("Only event-level attributes are candidates (no `case:` "
                   "attributes, numbers, dates or identifiers), ranked by how "
                   "cleanly they assign each activity to one performer.")
    else:
        st.caption("This log has no event-level attribute that could name a "
                   "performer.")
    opts = list(dict.fromkeys(
        [r["attribute"] for r in candidates if not r["case_level"]]
        + _RES_BUILTIN + [_RES_OTHER, "(none)"]))
    rec = next((r["attribute"] for r in candidates if r["recommended"]), None)
    choice_key = _win.draft_key("columns", "cfg_resource_choice")
    if ss.get(choice_key) not in opts:
        ss[choice_key] = _RES_BUILTIN[0]
    p1, p2 = st.columns(2)
    choice = p1.selectbox(
        "Performer attribute", opts, key=choice_key,
        format_func=lambda o: f"{o} (recommended)" if o == rec else o,
        help="The attribute whose values become the map's components. "
             "Other... takes one or more names, comma-separated.")
    if choice == _RES_OTHER:
        p1.text_input("Custom attribute(s)",
                      key=_win.draft_key("columns", "cfg_resource_custom"))
    p2.slider("Min support", min_value=0.0, max_value=1.0, step=0.05,
              key=_win.draft_key("columns", "cfg_min_support"),
              disabled=choice == "(none)",
              help="A performer is drawn for an activity only when it "
                   "carries at least this share of the activity's events.")

    st.markdown("**:material/payments: Costs**")
    c1, c2 = st.columns([3, 1])
    if table:
        c1.caption("Cost columns are chosen in the column table above "
                   "(*Cost — summed per event*).")
    elif _cost_options_for_window():
        c1.multiselect(
            "Cost columns (summed per event)", _cost_options_for_window(),
            key=_win.draft_key("columns", "cfg_cost_cols"),
            help="Numeric columns that hold a cost per event; their sum is "
                 "the event's cost.")
    else:
        c1.caption("This log has no numeric column to read a cost from.")
    c2.text_input("Currency", max_chars=12,
                  key=_win.draft_key("columns", "cfg_currency"),
                  help="Shown after cost figures (e.g. CAD). Display only.")
    m1, m2 = st.columns([3, 1], vertical_alignment="center")
    m1.caption("**Rates instead?** Hourly rates per role or resource, a "
               "fixed cost per activity and working hours price the events "
               "in the *Cost model…* window. " + (
                   "On: " + _costwin.describe(ss.get(_costwin.KEY)) + "."
                   if _costwin.active(ss) else ""))
    if m2.button("Cost model…", icon=":material/payments:",
                 key="cols_to_cm", width="stretch"):
        _win.close(ss, "columns", _COLS_WINDOW)
        ss["_cm_requested"] = True
        st.rerun()

    st.divider()
    b_gap, b_cancel, b_apply = st.columns([3, 1, 1.2])
    if b_cancel.button("Cancel", width="stretch", key="cols_cancel"):
        _win.close(ss, "columns", _COLS_WINDOW)
        st.rerun()
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="cols_apply", disabled=bool(got) and not got["ok"]):
        d = _win.drafts(ss, "columns", _COLS_WINDOW)
        pick = d.get("cfg_resource_choice", _RES_BUILTIN[0])
        if pick not in _RES_OPTS:
            # A candidate attribute: stored as "Other..." with its name.
            d["cfg_resource_choice"] = _RES_OTHER
            d["cfg_resource_custom"] = pick
        if got:
            d["cfg_cost_cols"] = list(got["costs"])
        for key, value in d.items():
            _win.commit(ss, key, value)
        _win.close(ss, "columns", _COLS_WINDOW)
        if got and tuple(got["mapping"]) != tuple(
                ss.get("applied_csv_columns") or ()):
            # New columns: the log is read again from them.
            _seed_csv_state(got["mapping"], fh)
        st.rerun()
    _guideui.inline("cols", here="cols")


def _cost_options_for_window() -> List[str]:
    """The log's numeric columns (an XES log's cost choices)."""
    ss = st.session_state
    try:
        return list(_cost_column_options(
            ss["log_bytes"], ss["log_kind"], ss.get("applied_csv_columns"),
            (), ss["log_hash"])[0])
    except Exception:
        return []
