"""Calendars per role and resource (issue #175, after stage 2).

A business calendar may name extra weekly calendars ("shifts") and say
which role or resource follows which. An event's OWN time (its service
time, the hours a cost model charges) is then counted on its performer's
calendar: the resource's, else its role's, else the process calendar.
Waiting and case durations stay on the process calendar.

Hand-computed hospital example, Monday 2024-01-08 and a holiday on
Tuesday 2024-01-09. The process runs around the clock and through the
holiday. *Day* is Mon–Fri 09:00–17:00, off on holidays; *Night* is every
day 19:00–07:00, working through them. Nurses follow Night; Ann, a nurse,
follows Day (a resource wins over its role); Cy, a clerk, follows the
process calendar.

====  ===  ======  ==========================  ======  =========
case  act  who     start → end                 wall    own time
====  ===  ======  ==========================  ======  =========
1     A    Ann     Mon 08:00 → Mon 18:00        10 h    8 h (Day)
1     B    Bob     Mon 18:00 → Tue 08:00        14 h   12 h (Night)
2     A    Cy      Tue 10:00 → Tue 12:00         2 h    2 h (24/7)
2     B    Ann     Tue 13:00 → Wed 11:00        22 h    2 h (Day, Tue off)
====  ===  ======  ==========================  ======  =========

Waiting before B: 0 h in case 1, 1 h in case 2 (the process calendar).
"""
import json

import pandas as pd
import pytest

from pm4py_ucm.util.timing import (BusinessCalendar, event_seconds,
                                   format_week, parse_week, shifts_from_csv,
                                   shifts_to_csv)

H = 3600.0
DAY_H = 1 / 24          # an hour in the dashboards' day unit

SHIFTS = {"Day": {"week": "Mon–Fri 09:00-17:00", "holidays": True},
          "Night": {"week": "Every day 19:00-24:00, 00:00-07:00",
                    "holidays": False}}
ASSIGN = [("role", "Nurse", "Night"), ("resource", "Ann", "Day")]
HOLIDAY = [("2024-01-09", None, "Test day")]


def _cal(process_holidays=False, **kw):
    return BusinessCalendar.preset("Every day 24 h", holidays=HOLIDAY,
                                   shifts=SHIFTS, assign=ASSIGN,
                                   process_holidays=process_holidays, **kw)


def _log():
    rows = [
        ("1", "A", "Ann", "Nurse", "2024-01-08 08:00", "2024-01-08 18:00"),
        ("1", "B", "Bob", "Nurse", "2024-01-08 18:00", "2024-01-09 08:00"),
        ("2", "A", "Cy", "Clerk", "2024-01-09 10:00", "2024-01-09 12:00"),
        ("2", "B", "Ann", "Nurse", "2024-01-09 13:00", "2024-01-10 11:00"),
    ]
    df = pd.DataFrame(rows, columns=["case:concept:name", "concept:name",
                                     "org:resource", "org:role",
                                     "start_timestamp", "time:timestamp"])
    for c in ("start_timestamp", "time:timestamp"):
        df[c] = pd.to_datetime(df[c])
    return df


# -- the week as one line ----------------------------------------------------

def test_week_text_round_trip():
    wk = parse_week("Mon–Fri 07:00-15:00; Sat, Sun 08:00-12:00")
    assert wk[0] == (("07:00", "15:00"),) and wk[6] == (("08:00", "12:00"),)
    assert format_week(wk) == "Mon–Fri 07:00–15:00; Sat, Sun 08:00–12:00"
    assert parse_week(format_week(wk)) == wk
    assert parse_week("24/7") == {d: (("00:00", "24:00"),) for d in range(7)}
    night = parse_week("Every day 19:00-24:00, 00:00-07:00")
    assert format_week(night) == "Every day 00:00–07:00, 19:00–24:00"
    # A run of days that wraps round the week end.
    assert sorted(parse_week("Fri-Mon 9-17")) == [0, 4, 5, 6]


@pytest.mark.parametrize("text", ["09:00-17:00", "Mon–Fry 9-17",
                                  "Mon 9-12; Mon 11-13", "Mon 17-9"])
def test_week_text_errors(text):
    with pytest.raises(ValueError):
        parse_week(text)


# -- the calendar ------------------------------------------------------------

def test_plain_calendar_dict_is_unchanged():
    """A calendar without per-performer calendars writes stage 2's dict,
    so saved projects and the caches keyed on it stay as they were."""
    assert set(BusinessCalendar().to_dict()) == {"week", "holidays",
                                                 "timezone"}


def test_dict_round_trip_and_describe():
    cal = _cal()
    d = json.loads(json.dumps(cal.to_dict()))
    assert BusinessCalendar.from_dict(d) == cal
    assert d["process_holidays"] is False
    assert d["assign"] == [["resource", "Ann", "Day"],
                           ["role", "Nurse", "Night"]]
    assert cal.describe() == (
        "Every day 00:00–24:00 · 1 holiday (the process runs through "
        "them) · 2 calendars for 1 role and 1 resource")


@pytest.mark.parametrize("assign, message", [
    ([("role", "Nurse", "Evening")], "unknown calendar"),
    ([("team", "Nurse", "Night")], "role or a resource"),
    ([("role", "Nurse", "Night"), ("role", "Nurse", "Day")], "two calendars"),
])
def test_bad_assignments(assign, message):
    with pytest.raises(ValueError, match=message):
        BusinessCalendar(shifts=SHIFTS, assign=assign)


def test_own_time_by_hand():
    df = _log()
    cal = _cal()
    assert list(cal.calendar_names(df)) == ["Day", "Night", "", "Day"]
    own = event_seconds(df["start_timestamp"], df["time:timestamp"], cal,
                        frame=df) / H
    assert list(own) == pytest.approx([8, 12, 2, 2])
    # Without the frame, or without a calendar: the process clock / wall.
    assert list(event_seconds(df["start_timestamp"], df["time:timestamp"],
                              cal) / H) == pytest.approx([10, 14, 2, 22])
    assert list(event_seconds(df["start_timestamp"], df["time:timestamp"])
                / H) == pytest.approx([10, 14, 2, 22])


def test_process_holidays_switch():
    """When the process stops on the holiday, Cy's event (on the process
    calendar) counts nothing; the night shift works through it."""
    df = _log()
    cal = _cal(process_holidays=True)
    own = event_seconds(df["start_timestamp"], df["time:timestamp"], cal,
                        frame=df) / H
    assert list(own) == pytest.approx([8, 12, 0, 2])


# -- every place an event's own time is read ---------------------------------

def test_overlay_service_and_waiting():
    from pm4py_ucm.algo.performance import compute_performance_stats
    stats = compute_performance_stats(_log(), calendar=_cal())
    assert stats.clock == "working"
    assert stats.activity["A"]["mean_time"] == pytest.approx(5 * H)
    assert stats.activity["B"]["mean_time"] == pytest.approx(7 * H)
    assert stats.activity["B"]["total_time"] == pytest.approx(14 * H)


def test_case_durations_stay_on_the_process_calendar():
    from pm4py_ucm.util.timing import case_durations
    d = case_durations(_log(), start_timestamp_col="start_timestamp",
                       calendar=_cal())
    assert dict(d / H) == pytest.approx({"1": 24, "2": 25})


def test_cost_hours_follow_the_performer():
    from pm4py_ucm.algo.cost_model import CostModel
    model = CostModel.from_dict({
        "rows": [["default", "", 10.0, None, None, None]],
        "working_hours": _cal().to_dict()})
    assert list(model.event_costs(_log())) == pytest.approx([80, 120, 20, 20])


def test_performer_profile_service():
    from pm4py_ucm.algo.handover import discover_handover, performer_profile
    df = _log()
    cal = _cal()
    net = discover_handover(df, "org:resource", mode="trace",
                            calendar=cal)
    rows = {r["performer"]: r for r in performer_profile(net, df,
                                                         calendar=cal)}
    assert rows["Ann"]["median_service_s"] == pytest.approx(5 * H)
    assert rows["Bob"]["median_service_s"] == pytest.approx(12 * H)
    assert rows["Cy"]["median_service_s"] == pytest.approx(2 * H)


def test_dashboards_service_and_waiting():
    from pm4py_ucm.algo.dashboards import build_fact_table
    from pm4py_ucm.algo.dashboards.engine import per_case_values
    t = build_fact_table(_log(), calendar=_cal())
    assert "wsvc" in t.buffers
    plain = build_fact_table(_log(), calendar=BusinessCalendar.preset(
        "Every day 24 h"))
    assert "wsvc" not in plain.buffers

    def cases(values):
        return dict(zip(t.case_ids, values))

    assert cases(per_case_values(t, "actService", {"activity": "B"})) == \
        pytest.approx({"1": 12 * DAY_H, "2": 2 * DAY_H})
    assert cases(per_case_values(t, "actService", {"activity": "A"})) == \
        pytest.approx({"1": 8 * DAY_H, "2": 2 * DAY_H})
    assert cases(per_case_values(t, "actWaiting", {"activity": "B"})) == \
        pytest.approx({"1": 0, "2": DAY_H})
    assert cases(per_case_values(t, "duration")) == \
        pytest.approx({"1": 24 * DAY_H, "2": 25 * DAY_H})


SPECS = [
    {"id": "a", "metric": "actService", "viz": "kpi", "agg": "avg",
     "params": {"activity": "B"}},
    {"id": "b", "metric": "actService", "viz": "bar", "agg": "avg",
     "params": {"activity": "A"}, "segment": {"rows": "resource"}},
    {"id": "c", "metric": "actWaiting", "viz": "kpi", "agg": "avg",
     "params": {"activity": "B"}},
    {"id": "d", "metric": "duration", "viz": "kpi", "agg": "avg"},
]


def test_dashboards_js_parity(tmp_path):
    from tests.test_dashboards import _run_js
    from pm4py_ucm.algo.dashboards import catalog_json, compute_widget
    from pm4py_ucm.algo.dashboards import build_fact_table
    t = build_fact_table(_log(), calendar=_cal())
    js = _run_js(t.to_payload(), SPECS, [[]],
                 catalog_json(interval_log=True), tmp_path)
    for spec, out in zip(SPECS, js):
        assert "error" not in out, (spec["id"], out.get("error"))
        py = compute_widget(spec, t)
        assert out["value"] == pytest.approx(py["value"]), spec["id"]
        assert out["text"] == py["text"], spec["id"]
        if "series" in py:
            assert [(s["label"], s["value"]) for s in out["series"]] == \
                [(s["label"], pytest.approx(s["value"]))
                 for s in py["series"]], spec["id"]


# -- CSV, privacy, the window's tables ---------------------------------------

def test_csv_round_trip():
    text = shifts_to_csv(_cal())
    assert text.splitlines()[0] == "kind,name,calendar,working_time,holidays"
    shifts, assign = shifts_from_csv(text.encode("utf-8-sig"))
    again = BusinessCalendar.preset("Every day 24 h", holidays=HOLIDAY,
                                    shifts=shifts, assign=assign,
                                    process_holidays=False)
    assert again == _cal()


def test_csv_errors_name_the_line():
    with pytest.raises(ValueError, match="line 2"):
        shifts_from_csv("kind,name,calendar,working_time\n"
                        "calendar,Day,,Mon 25:00-26:00\n")
    with pytest.raises(ValueError, match="does not define"):
        shifts_from_csv("kind,name,calendar\nrole,Nurse,Night\n")


def test_privacy_translates_assignments():
    from pm4py_ucm.util.privacy import pseudonymise, translate_calendar
    df = _log()
    pdf, mapping = pseudonymise(df)
    cal = translate_calendar(_cal().to_dict(), mapping)
    ann = mapping[(mapping["column"] == "org:resource")
                  & (mapping["original"] == "Ann")]["pseudonym"].iloc[0]
    assert ["resource", ann, "Day"] in cal["assign"]
    assert ["role", "Nurse", "Night"] in cal["assign"]     # roles kept
    own = event_seconds(pdf["start_timestamp"], pdf["time:timestamp"],
                        BusinessCalendar.from_dict(cal), frame=pdf) / H
    assert list(own) == pytest.approx([8, 12, 2, 2])
    # A calendar without assignments comes back as it is.
    plain = BusinessCalendar().to_dict()
    assert translate_calendar(plain, mapping) is plain


def test_window_tables_round_trip():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
    from pm4py_ucm.algo.cost_model import rate_table
    from ucm_app import calwin
    cal = _cal().to_dict()
    inv = rate_table(_log())
    shifts = calwin.shift_frame(cal)
    roles = calwin.assign_frame("role", inv, cal)
    res = calwin.assign_frame("resource", inv, cal)
    assert list(shifts["Name"]) == ["Day", "Night"]
    given = dict(zip(roles["Name"], roles["Calendar"]))
    assert given["Nurse"] == "Night" and pd.isna(given["Clerk"])
    assert dict(zip(res["Name"], res["Calendar"]))["Ann"] == "Day"
    back = calwin.calendar_from_frames(
        calwin.week_frame(cal), calwin.holiday_frame(cal), "",
        shifts=shifts, roles=roles, resources=res, process_holidays=False)
    assert BusinessCalendar.from_dict(back) == _cal()
    # Renaming a calendar its people still follow is an error, not a drop.
    shifts.loc[0, "Name"] = "Days"
    with pytest.raises(ValueError, match="no longer a calendar"):
        calwin.calendar_from_frames(calwin.week_frame(cal), None, "",
                                    shifts=shifts, roles=roles,
                                    resources=res)


def test_exported_script_translates_under_privacy():
    """The exported script pseudonymises inside apply_log_filters and keeps
    the mapping, so calendar() names the pseudonyms the log now has."""
    from pm4py_ucm.util.privacy import pseudonymise
    from sessions import codegen
    from tests.test_filter_window import _pipelines
    export = _pipelines()[1]
    df = _log()
    out = export(df, (("pseudonymise", (("cases", True),
                                         ("resources", True))),))
    mapping = export.__globals__["PRIVACY_MAPPING"]
    assert mapping.equals(pseudonymise(df)[1])
    h = codegen._HELPERS
    ns = {"BUSINESS_CALENDAR": _cal().to_dict(), "CLOCK": "working",
          "PRIVACY_MAPPING": mapping}
    exec(compile(h[h.index("def calendar("):h.index("def priced_cost_model(")],
                 "<codegen calendar>", "exec"), ns)
    cal = BusinessCalendar.from_dict(ns["calendar"]())
    own = event_seconds(out["start_timestamp"], out["time:timestamp"], cal,
                        frame=out) / H
    assert sorted(own) == pytest.approx(sorted([8, 12, 2, 2]))


# ---------------------------------------------------------------------------
# rc3 review (Codex): missing and numeric performers.
# ---------------------------------------------------------------------------

def _one_hour(resource, dtype=None):
    start = pd.Timestamp("2026-03-02 09:00")          # a Monday, a holiday
    df = pd.DataFrame({"org:resource": pd.Series([resource], dtype=dtype),
                       "org:role": ["Team"],
                       "start_timestamp": [start],
                       "time:timestamp": [start + pd.Timedelta(hours=1)]})
    return df


def _cover_calendar(resource="x"):
    from pm4py_ucm.util.timing import BusinessCalendar
    return BusinessCalendar(
        holidays=["2026-03-02"],
        shifts={"cover": {"week": "24/7", "holidays": False}},
        assign=[("role", "Team", "cover"), ("resource", resource, "cover")])


@pytest.mark.parametrize("missing,dtype", [(pd.NA, "string"), (None, object),
                                           (float("nan"), object)],
                         ids=["pd.NA", "None", "NaN"])
def test_a_missing_resource_falls_back_to_its_role(missing, dtype):
    """metrics §11.6. A nullable string column holds pd.NA, and the old
    ``v == v`` test raised "boolean value of NA is ambiguous". The event
    follows Team's holiday-working calendar: one hour."""
    df = _one_hour(missing, dtype)
    cal = _cover_calendar()
    assert list(cal.event_seconds(df["start_timestamp"],
                                  df["time:timestamp"], frame=df)) == [3600]


@pytest.mark.parametrize("who", [42, 42.0], ids=["int", "float"])
def test_a_numeric_resource_matches_its_text_assignment(who):
    """The calendar CSV stores "42"; a numeric column holds 42, or 42.0
    when it has a gap (str() gave "42.0" and missed). The process calendar
    is closed on the holiday, so only a match gives 3600."""
    df = _one_hour(who)
    df["org:role"] = "Other"
    cal = _cover_calendar("42")
    assert list(cal.event_seconds(df["start_timestamp"],
                                  df["time:timestamp"], frame=df)) == [3600]



# ---------------------------------------------------------------------------
# Second review (PR #251 follow-up): the calendar window rebuilds a calendar
# from its tables; the columns its assignments read must survive that.
# ---------------------------------------------------------------------------

def test_the_calendar_window_keeps_the_assignment_columns():
    from pm4py_ucm.util.timing import BusinessCalendar
    from ucm_app import calwin
    cal = BusinessCalendar(
        shifts={"Short": {"week": "Mon 11:00-12:00", "holidays": False}},
        assign=[("resource", "River", "Short")],
        resource_column="employee_id", role_column="team").to_dict()

    def rebuild(**kw):
        return calwin.calendar_from_frames(
            calwin.week_frame(cal), calwin.holiday_frame(cal), "",
            calwin.shift_frame(cal), calwin.assign_frame("role", [], cal),
            calwin.assign_frame("resource", [], cal), **kw)

    out = rebuild()
    assert (out["role_column"], out["resource_column"]) == ("team",
                                                           "employee_id")
    assert out["assign"] == cal["assign"]
    # The window passes them explicitly (its data editors return new
    # frames, without the attrs).
    assert rebuild(resource_column="badge")["resource_column"] == "badge"
    plain = BusinessCalendar().to_dict()
    assert calwin.assign_column("resource", plain) == "org:resource"



def test_the_privacy_tab_says_what_a_date_shift_does_to_working_time():
    from ucm_app import calwin
    cal = {"holidays": [["2026-03-02", None, ""]]}
    assert calwin.shift_note(cal, 0, 0) == ""
    assert calwin.shift_note({}, 5, 0) == ""
    assert "measured as before" in calwin.shift_note(cal, 5, 0)
    jit = calwin.shift_note(cal, 5, 2)
    assert "close approximation" in jit and "line up" in jit
