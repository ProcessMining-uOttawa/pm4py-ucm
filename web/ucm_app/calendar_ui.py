"""The Business calendar… window (#175 stage 2; out of the app script
with #312), beside its pure helpers in ``calwin.py``: the working week,
the holidays, and the calendars per role and resource.

The script opens it and reads the committed calendar (``cfg_calendar``).
Nothing of the script is read, and nothing is kept in a module variable.
"""
from __future__ import annotations

from typing import Any
from typing import Dict
import datetime as _dt
import json as _json

import streamlit as st

from ucm_app import calwin as _calwin
from ucm_app import costwin as _costwin
from ucm_app import windows as _win
from ucm_app.calwin import KEY as _CAL_KEY
from ucm_app.costmodel_ui import _cm_inventory
from ucm_app.hosting import _CACHE_TTL
from ucm_app.logdata import _load_log_df


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cal_preview(log_bytes: bytes, log_kind: str, csv_columns,
                 calendar_json: str, _file_hash: str):
    """The median case duration around the clock and in working time, on
    the (unfiltered) log: what the calendar changes, at a glance."""
    from pm4py_ucm.util.timing import calendar_from, case_durations
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if "time:timestamp" not in df.columns:
        return None
    start = "start_timestamp" if "start_timestamp" in df.columns else None
    wall = case_durations(df, start_timestamp_col=start).median()
    work = case_durations(df, start_timestamp_col=start,
                          calendar=calendar_from(calendar_json)).median()
    return float(wall), float(work)


def _cal_seed(calendar) -> None:
    ss = st.session_state
    # These frames are ordinary session entries, not widget state.
    previous = int(ss.get("_cal_gen", 0))
    for field in ("week", "hol", "sh", "ro", "rs"):
        for kind in ("in", "df"):
            ss.pop(f"_cal_{field}_{kind}_{previous}", None)
    ss.pop(f"_cal_cols_{previous}", None)
    ss["_cal_gen"] = previous + 1
    g = ss["_cal_gen"]
    # The calendar as last seeded: the window's draft of ``cfg_calendar``.
    ss[_win.draft_key("cal", "cfg_calendar")] = dict(calendar or {})
    ss[f"_cal_week_in_{g}"] = _calwin.week_frame(calendar)
    ss[f"_cal_hol_in_{g}"] = _calwin.holiday_frame(calendar)
    ss[f"cal_tz_{g}"] = (dict(calendar or {}).get("timezone") or "")
    ss[f"cal_ph_{g}"] = dict(calendar or {}).get("process_holidays",
                                                 True) is not False
    # Calendars per role and resource, and who follows which, read from
    # the columns the calendar names (kept when the window rebuilds it).
    ss[f"_cal_cols_{g}"] = (_calwin.assign_column("role", calendar),
                            _calwin.assign_column("resource", calendar))
    inventory = _cal_inventory(*ss[f"_cal_cols_{g}"])
    ss[f"_cal_sh_in_{g}"] = _calwin.shift_frame(calendar)
    ss[f"_cal_ro_in_{g}"] = _calwin.assign_frame("role", inventory, calendar)
    ss[f"_cal_rs_in_{g}"] = _calwin.assign_frame("resource", inventory,
                                                 calendar)


def _cal_inventory(role_column: str = "org:role",
                   resource_column: str = "org:resource"):
    """The log's roles and resources with their events (the cost model's
    inventory), for the assignment tables; ``[]`` without a log. Read from
    the columns the calendar assigns by."""
    ss = st.session_state
    if not ss.get("log_bytes"):
        return []
    try:
        return _cm_inventory(ss["log_bytes"], ss.get("log_kind", ""),
                             ss.get("applied_csv_columns"), (), role_column,
                             resource_column, ss.get("log_hash", ""))[0]
    except Exception:
        return []


def _cal_current(g: int) -> Dict[str, Any]:
    """The calendar every table of the window describes, as last drawn
    (raises ValueError)."""
    ss = st.session_state
    return _calwin.calendar_from_frames(
        ss.get(f"_cal_week_df_{g}"), ss.get(f"_cal_hol_df_{g}"),
        ss.get(f"cal_tz_{g}", ""),
        shifts=ss.get(f"_cal_sh_df_{g}", ss.get(f"_cal_sh_in_{g}")),
        roles=ss.get(f"_cal_ro_df_{g}", ss.get(f"_cal_ro_in_{g}")),
        resources=ss.get(f"_cal_rs_df_{g}", ss.get(f"_cal_rs_in_{g}")),
        process_holidays=bool(ss.get(f"cal_ph_{g}", True)),
        role_column=(ss.get(f"_cal_cols_{g}") or (None, None))[0],
        resource_column=(ss.get(f"_cal_cols_{g}") or (None, None))[1])


_SHIFT_KEYS = ("shifts", "assign", "role_column", "resource_column",
               "process_holidays")


def _cal_people(g: int) -> None:
    """Calendars per role and resource (#175): named weekly patterns and
    who follows which. An event's own time counts on its performer's."""
    from pm4py_ucm.util.timing import shifts_from_csv, shifts_to_csv
    ss = st.session_state
    n_sh = len(ss.get(f"_cal_sh_in_{g}", ()))
    with st.expander("Calendars per role and resource",
                     expanded=bool(n_sh), icon=":material/badge:"):
        st.caption(
            "For people who work other hours than the process (shifts in "
            "a hospital open around the clock, part-time staff). An "
            "event's **own time** (its service time, and the hours a cost "
            "model charges) counts on its resource's calendar, else its "
            "role's, else the calendar above; **waiting and case "
            "durations** stay on the calendar above.")
        ss[f"_cal_sh_df_{g}"] = st.data_editor(
            ss[f"_cal_sh_in_{g}"], key=f"cal_sh_{g}", hide_index=True,
            width="stretch", num_rows="dynamic",
            column_config={
                "Name": st.column_config.TextColumn(
                    help="What the role and resource tables below call "
                         "it, such as Night shift."),
                "Working time": st.column_config.TextColumn(
                    width="large",
                    help="Days then ranges, groups separated by ;  — "
                         "Mon–Fri 07:00-15:00; Sat 08:00-12:00. Every "
                         "day 19:00-24:00, 00:00-07:00 is a night shift; "
                         "24/7 is all the time."),
                "Off on holidays": st.column_config.CheckboxColumn(
                    default=True,
                    help="Untick for people who work on the holidays as "
                         "on any other day.")})
        names = sorted({str(n).strip()
                        for n in ss[f"_cal_sh_df_{g}"]["Name"].tolist()
                        if isinstance(n, str) and n.strip()})
        pick = st.column_config.SelectboxColumn(
            "Calendar", options=names,
            help="Blank: the calendar above.")
        r1, r2 = st.columns([2, 3])
        with r1:
            st.markdown("**Roles**")
            ro = ss[f"_cal_ro_in_{g}"]
            if len(ro):
                ss[f"_cal_ro_df_{g}"] = st.data_editor(
                    ro, key=f"cal_ro_{g}", hide_index=True,
                    width="stretch", num_rows="fixed", height=240,
                    disabled=["Name", "Events"],
                    column_config={"Name": "Role", "Calendar": pick})
            else:
                st.caption("The log names no roles (org:role).")
        with r2:
            st.markdown("**Resources** (win over their role)")
            rs = ss[f"_cal_rs_in_{g}"]
            if len(rs):
                ss[f"_cal_rs_df_{g}"] = st.data_editor(
                    rs, key=f"cal_rs_{g}", hide_index=True,
                    width="stretch", num_rows="fixed", height=240,
                    disabled=["Name", "Role", "Events"],
                    column_config={"Name": "Resource", "Calendar": pick})
            else:
                st.caption("The log names no resources (org:resource).")
        c1, c2 = st.columns(2)
        try:
            cur = _cal_current(g)
        except ValueError:
            cur = None
        if cur is not None and cur.get("shifts"):
            c1.download_button(
                "Save as CSV", shifts_to_csv(cur),
                file_name="calendars.csv", mime="text/csv",
                icon=":material/download:", key=f"cal_sh_dl_{g}",
                width="stretch",
                help="One row per calendar (kind calendar), then one per "
                     "role or resource that follows one.")
        up = c2.file_uploader("Load from CSV", type=["csv"],
                              key=f"cal_sh_up_{g}",
                              help="kind,name,calendar,working_time,"
                                   "holidays: replaces the calendars and "
                                   "who follows which.")
        if up is not None:
            try:
                shifts, assign = shifts_from_csv(up.getvalue())
                base = dict(_cal_current_base(g))
                base.update({"shifts": shifts, "assign": assign})
                from pm4py_ucm.util.timing import BusinessCalendar
                base = BusinessCalendar.from_dict(base).to_dict()
            except ValueError as exc:
                st.error(f"That CSV could not be read: {exc}")
            else:
                _cal_seed(base)
                st.toast(f"Loaded {len(shifts)} calendar"
                         f"{'' if len(shifts) == 1 else 's'} for "
                         f"{len(assign)} role"
                         f"{'' if len(assign) == 1 else 's'} and "
                         f"resource{'' if len(assign) == 1 else 's'}.",
                         icon=":material/upload_file:")
                st.rerun(scope="fragment")


def _cal_current_base(g: int) -> Dict[str, Any]:
    """The week, holidays and time zone the window shows, without the
    calendars per role and resource (a default week when they do not
    read)."""
    from pm4py_ucm.util.timing import BusinessCalendar
    ss = st.session_state
    try:
        return _calwin.calendar_from_frames(
            ss.get(f"_cal_week_df_{g}"), ss.get(f"_cal_hol_df_{g}"),
            ss.get(f"cal_tz_{g}", ""),
            process_holidays=bool(ss.get(f"cal_ph_{g}", True)))
    except ValueError:
        return BusinessCalendar().to_dict()


def _open_calendar_window() -> None:
    ss = st.session_state
    _cal_seed(ss.get(_CAL_KEY))
    _calendar_window()


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cal_log_years(log_bytes: bytes, log_kind: str, csv_columns,
                   _file_hash: str):
    """The first and last years of the (unfiltered) log, or None."""
    from pm4py_ucm.util.timing import log_years
    try:
        return log_years(_load_log_df(log_bytes, log_kind, csv_columns,
                                      _file_hash))
    except ValueError:
        return None


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cal_countries():
    from pm4py_ucm.util.timing import holiday_countries
    return holiday_countries()


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cal_regions(country: str):
    from pm4py_ucm.util.timing import holiday_regions
    return holiday_regions(country)


def _cal_public_holidays(g: int) -> None:
    """Public holidays of a country (and region) for the log's years,
    added to the table as ordinary, editable rows."""
    from pm4py_ucm.util.timing import merge_holidays, public_holidays
    ss = st.session_state
    years = _cal_log_years(ss["log_bytes"], ss["log_kind"],
                           ss.get("applied_csv_columns"), ss["log_hash"])
    with st.expander("Add public holidays", expanded=False,
                     icon=":material/public:"):
        countries = _cal_countries()
        names = dict(countries)
        country = st.selectbox(
            "Country", [c for c, _ in countries], index=None,
            key=f"cal_country_{g}", placeholder="Choose a country",
            format_func=lambda c: f"{names.get(c, c)} ({c})")
        region = None
        if country:
            regions = _cal_regions(country)
            if regions:
                rnames = dict(regions)
                region = st.selectbox(
                    "Region", [""] + [r for r, _ in regions],
                    key=f"cal_region_{country}_{g}",
                    format_func=lambda r: ("Whole country (national holidays)"
                                           if not r else
                                           f"{rnames.get(r, r)} ({r})"),
                    help="A state or province adds its own holidays to the "
                         "national ones.") or None
        y1, y2 = st.columns(2)
        lo, hi = years or (_dt.date.today().year, _dt.date.today().year)
        if lo < 1900 or hi > 2100:
            st.caption(f"The log spans {lo}–{hi}. Automatic holidays cover "
                       "1900–2100. Enter other dates in the Holidays table.")
            if hi < 1900 or lo > 2100:
                return
            lo, hi = max(1900, lo), min(2100, hi)
        y1.number_input("From year", 1900, 2100, value=lo, step=1,
                        key=f"cal_y1_{g}")
        y2.number_input("To year", 1900, 2100, value=hi, step=1,
                        key=f"cal_y2_{g}")
        st.caption("Years selected by default"
                   + (f" ({lo}–{hi})." if years else "."))
        if st.button("Add them", key=f"cal_add_hol_{g}",
                     icon=":material/add:", disabled=not country):
            first, last = sorted((int(ss[f"cal_y1_{g}"]),
                                  int(ss[f"cal_y2_{g}"])))
            try:
                got = public_holidays(country, region, years=(first, last))
                cur = _cal_current(g)
            except Exception as exc:
                st.error(f"The holidays could not be added: {exc}")
                return
            before = len(cur.get("holidays") or ())
            cur["holidays"] = [list(h) for h in merge_holidays(
                cur.get("holidays"), got)]
            _cal_seed(cur)
            # Keep the choice for the next region or year range.
            g2 = ss["_cal_gen"]
            ss[f"cal_country_{g2}"] = country
            ss[f"cal_region_{country}_{g2}"] = region or ""
            st.toast(f"Added {len(cur['holidays']) - before} holiday"
                     f"{'' if len(cur['holidays']) - before == 1 else 's'} "
                     f"({names.get(country, country)}"
                     + (f", {region}" if region else "")
                     + f", {first}–{last}).", icon=":material/public:")
            st.rerun(scope="fragment")


@st.dialog("Business calendar", width="large")
def _calendar_window():
    from pm4py_ucm.util.timing import (CALENDAR_PRESETS, BusinessCalendar,
                                       holidays_from_csv, holidays_to_csv)
    ss = st.session_state
    g = int(ss.get("_cal_gen", 1))
    had = bool(ss.get(_CAL_KEY))
    st.caption("When work happens: working time per weekday, holidays and "
               "a time zone. Durations count only this time when the rail's "
               "clock says *Working time*, and a cost model on working time "
               "charges only it.")
    p1, p2 = st.columns([3, 1], vertical_alignment="bottom")
    preset = p1.selectbox("Start from a preset", list(CALENDAR_PRESETS),
                          key=f"cal_preset_{g}")
    if p2.button("Use it", key=f"cal_use_{g}", width="stretch",
                 help="Replaces the week below; holidays and the time zone "
                      "stay."):
        try:
            cur = _cal_current(g)
        except ValueError:
            cur = {}
        cal = BusinessCalendar.preset(
            preset, holidays=[tuple(h) for h in cur.get("holidays") or ()],
            timezone=cur.get("timezone")).to_dict()
        cal.update({k: cur[k] for k in _SHIFT_KEYS if k in cur})
        _cal_seed(cal)
        st.rerun(scope="fragment")

    w1, w2 = st.columns([3, 2])
    with w1:
        st.markdown("**Week**")
        ss[f"_cal_week_df_{g}"] = st.data_editor(
            ss[f"_cal_week_in_{g}"], key=f"cal_week_{g}", hide_index=True,
            width="stretch", num_rows="fixed", disabled=["Day"],
            column_config={"Working time": st.column_config.TextColumn(
                help="Ranges such as 09:00-12:00, 13:00-17:00; blank = "
                     "not worked. An overnight shift is two ranges on two "
                     "days.")})
        st.text_input("Time zone", key=f"cal_tz_{g}",
                      placeholder="the log's clock",
                      help="An IANA name such as Australia/Sydney: zoned "
                           "timestamps are converted to it first. Empty: "
                           "the log's own clock (UTC for zoned times).")
    with w2:
        st.markdown("**Holidays** (no work on these days)")
        ss[f"_cal_hol_df_{g}"] = st.data_editor(
            ss[f"_cal_hol_in_{g}"], key=f"cal_hol_{g}", hide_index=True,
            width="stretch", num_rows="dynamic", height=280,
            column_config={
                "From": st.column_config.DateColumn(required=False),
                "To": st.column_config.DateColumn(
                    help="Optional: the last day of a closure."),
                "Name": st.column_config.TextColumn()})
        st.checkbox("The process stops on these days", key=f"cal_ph_{g}",
                    help="Untick when the process runs through the "
                         "holidays (a hospital) and only some people are "
                         "off: their calendars, below, keep Off on "
                         "holidays.")
        _cal_public_holidays(g)

    _cal_people(g)

    problem = None
    try:
        draft = _cal_current(g)
    except ValueError as exc:
        draft, problem = None, str(exc)

    with st.expander("Holidays as CSV (first,last,name)", expanded=False):
        f1, f2 = st.columns(2)
        if draft is not None:
            f1.download_button(
                "Save holidays as CSV",
                holidays_to_csv(draft.get("holidays") or ()),
                file_name="holidays.csv", mime="text/csv",
                icon=":material/download:", key=f"cal_dl_{g}",
                width="stretch")
        up = f2.file_uploader("Load holidays from CSV", type=["csv"],
                              key=f"cal_up_{g}")
        if up is not None:
            try:
                loaded = holidays_from_csv(up.getvalue())
            except ValueError as exc:
                st.error(f"That CSV could not be read: {exc}")
            else:
                base = dict(draft or _cal_current_base(g))
                base["holidays"] = [list(h) for h in loaded]
                _cal_seed(base)
                st.toast(f"Loaded {len(loaded)} holiday"
                         f"{'' if len(loaded) == 1 else 's'}.",
                         icon=":material/upload_file:")
                st.rerun(scope="fragment")

    if problem:
        st.error(problem[:1].upper() + problem[1:] + ".")
    elif draft is not None:
        cal = BusinessCalendar.from_dict(draft)
        msg = (f"**{cal.describe()}** · {cal.weekly_hours():g} working "
               f"hours a week" + (" for the process." if cal.shifts else "."))
        try:
            prev = _cal_preview(ss["log_bytes"], ss["log_kind"],
                                ss.get("applied_csv_columns"),
                                _json.dumps(draft, sort_keys=True),
                                ss["log_hash"])
        except Exception:
            prev = None
        if prev and prev[0] == prev[0]:
            from pm4py_ucm.algo.performance import _format_duration
            msg += (f" Median case duration: "
                    f"{_format_duration(prev[0])} around the clock, "
                    f"{_format_duration(prev[1], True)} in working time.")
        st.info(msg, icon=":material/calendar_month:")

    st.divider()
    b_rm, b_gap, b_cancel, b_apply = st.columns([1.4, 1.6, 1, 1.2])
    if had and b_rm.button("Remove the calendar", key="cal_remove",
                           help="Back to the wall clock everywhere."):
        _win.commit(ss, _CAL_KEY, None)
        _win.commit(ss, _calwin.CLOCK_KEY, "wall")
        ss.pop(_win.draft_key("cal", "cfg_calendar"), None)
        st.rerun()
    if b_cancel.button("Cancel", width="stretch", key="cal_cancel"):
        st.rerun()
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="cal_apply", disabled=draft is None):
        ss[_win.draft_key("cal", "cfg_calendar")] = draft
        _win.commit(ss, _CAL_KEY, draft)
        if not had:
            # A new calendar is there to be used: the clock switches to it
            # (the rail's switch turns it back).
            _win.commit(ss, _calwin.CLOCK_KEY, "working")
        ss.pop(_win.draft_key("cal", "cfg_calendar"), None)
        st.rerun()


def _calwin_describe(calendar) -> str:
    return _costwin.describe_calendar(calendar) + "."
