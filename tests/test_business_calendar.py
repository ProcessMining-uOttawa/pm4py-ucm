"""The business calendar — stage 2 of cost analysis (issue #175).

The arithmetic is checked against a brute-force count, minute by minute,
on random intervals over calendars with split days, weekends and
holidays; then every duration the package measures is checked to follow
the calendar when one is passed, and to stay unchanged without one.
"""
import json
import random

import numpy as np
import pandas as pd
import pytest

from pm4py_ucm.util.timing import (
    CALENDAR_PRESETS, BusinessCalendar, WorkingHours, calendar_from,
    case_durations, clock_seconds, format_ranges, parse_ranges,
    seconds_between, worked_seconds)

T = pd.Timestamp

SPLIT = BusinessCalendar(
    {0: "09:00-12:00, 13:00-17:00", 1: "09:00-12:00, 13:00-17:00",
     2: "09:00-12:00", 3: "09:00-12:00, 13:00-17:00",
     4: "09:00-12:00, 13:00-17:00", 5: "10:00-14:00"},
    holidays=[("2024-01-01", None, "New Year"),
              ("2024-01-10", "2024-01-12", "Closure")])


def _brute(cal, a, b):
    """Working minutes between two whole-minute instants, counted one by
    one."""
    n = 0
    t = a
    holidays = set()
    for first, last, _ in cal.holidays:
        for d in pd.date_range(first, last):
            holidays.add(d.date())
    while t < b:
        if t.date() not in holidays:
            for s, e in cal.week.get(t.weekday(), ()):
                hs, ms = map(int, s.split(":"))
                he, me = map(int, e.split(":"))
                m = t.hour * 60 + t.minute
                if hs * 60 + ms <= m < he * 60 + me:
                    n += 1
                    break
        t += pd.Timedelta(minutes=1)
    return n * 60


@pytest.mark.parametrize("cal", [SPLIT, WorkingHours(),
                                 BusinessCalendar.preset("Every day 24 h")],
                         ids=["split", "nine-to-five", "always"])
def test_matches_a_brute_force_count(cal):
    rng = random.Random(7)
    base = T("2023-12-28 00:00")
    starts, ends, expect = [], [], []
    for _ in range(25):
        a = base + pd.Timedelta(minutes=rng.randrange(0, 60 * 24 * 20))
        b = a + pd.Timedelta(minutes=rng.randrange(0, 60 * 24 * 6))
        starts.append(a)
        ends.append(b)
        expect.append(_brute(cal, a, b))
    got = cal.worked_seconds(pd.Series(starts), pd.Series(ends))
    assert list(got) == expect


def test_holidays_and_split_days():
    # Mon 2024-01-01 is New Year: nothing; Tue 9-12 + 13-17 = 7 h.
    assert SPLIT.worked_seconds(T("2024-01-01 00:00"),
                                T("2024-01-03 00:00")) == 7 * 3600
    # Lunch does not count.
    assert SPLIT.worked_seconds(T("2024-01-02 11:00"),
                                T("2024-01-02 14:00")) == 2 * 3600
    # Wed 10 to Fri 12 is a closure; Sat 13 works 10-14.
    assert SPLIT.worked_seconds(T("2024-01-10 00:00"),
                                T("2024-01-14 00:00")) == 4 * 3600
    # A holiday on a day off (Sunday) takes nothing away.
    cal = WorkingHours()
    hol = BusinessCalendar(cal.week, [("2024-01-07", None, "")])
    assert hol.worked_seconds(T("2024-01-05 00:00"), T("2024-01-09 00:00")) \
        == cal.worked_seconds(T("2024-01-05 00:00"), T("2024-01-09 00:00"))


def test_signed_differences_and_missing_values():
    s = pd.Series([T("2024-01-02 10:00"), pd.NaT])
    e = pd.Series([T("2024-01-02 09:30"), T("2024-01-02 10:00")])
    d = seconds_between(s, e, WorkingHours())
    assert d[0] == -1800 and np.isnan(d[1])
    assert list(seconds_between(e[:1], s[:1])) == [1800]      # wall clock
    assert np.isnan(worked_seconds(s, e, WorkingHours())[1])
    assert worked_seconds(s, e, WorkingHours())[0] == 0


def test_the_wall_clock_is_epoch_seconds():
    got = clock_seconds(pd.Series([T("1970-01-01 00:01", tz="UTC")]))
    assert list(got) == [60.0]


def test_time_zones():
    sydney = BusinessCalendar(WorkingHours().week,
                              timezone="Australia/Sydney")
    a = pd.Series([T("2024-01-07 22:00", tz="UTC")])   # Mon 09:00 Sydney
    b = pd.Series([T("2024-01-08 00:00", tz="UTC")])
    assert list(sydney.worked_seconds(a, b)) == [7200]
    assert list(WorkingHours().worked_seconds(a, b)) == [0]


def test_ranges_parse_and_refuse():
    assert parse_ranges("9-12, 13:00-17:30") == (("09:00", "12:00"),
                                                 ("13:00", "17:30"))
    assert format_ranges(parse_ranges("13-17;9-12")) == \
        "09:00-12:00, 13:00-17:00"
    assert parse_ranges("") == ()
    for bad, words in (("17-9", "end after"), ("9-12, 11-13", "overlaps"),
                       ("9", "not a range"), ("9-25", "time of day"),
                       ("x-y", "time of day")):
        with pytest.raises(ValueError, match=words):
            parse_ranges(bad)
    with pytest.raises(ValueError, match="at least one"):
        BusinessCalendar({0: ""})
    with pytest.raises(ValueError, match="ends before"):
        BusinessCalendar(None, [("2024-02-02", "2024-02-01", "")])
    with pytest.raises(ValueError, match="not a date"):
        BusinessCalendar(None, [("someday", None, "")])


def test_round_trips_and_descriptions():
    again = calendar_from(json.dumps(SPLIT.to_dict()))
    assert again == SPLIT and again.describe() == SPLIT.describe()
    assert SPLIT.describe() == (
        "Mon, Tue, Thu, Fri 09:00–12:00, 13:00–17:00; Wed 09:00–12:00; "
        "Sat 10:00–14:00 · 2 holidays")
    assert BusinessCalendar().describe() == "Mon–Fri 09:00–17:00"
    # Stage 1's working-hours dict still reads.
    old = {"days": [0, 2], "start": "08:00", "end": "12:00",
           "timezone": None}
    assert calendar_from(old).describe() == "Mon, Wed 08:00–12:00"
    assert calendar_from(None) is None and calendar_from({}) is None
    for name in CALENDAR_PRESETS:
        BusinessCalendar.preset(name).weekly_hours()
    assert SPLIT.weekly_hours() == 7 * 4 + 3 + 4


# ---- every duration follows the calendar ----------------------------------

def _log():
    """Two cases over a weekend: A Fri 16:00→17:00, B Mon 09:00→10:00
    (waiting 16 h wall, 0 working), and A Tue 10:00→11:00 alone."""
    return pd.DataFrame({
        "case:concept:name": ["1", "1", "2"],
        "concept:name": ["A", "B", "A"],
        "org:resource": ["Ann", "Bob", "Ann"],
        "start_timestamp": [T("2024-01-05 16:00"), T("2024-01-08 09:00"),
                            T("2024-01-09 10:00")],
        "time:timestamp": [T("2024-01-05 17:00"), T("2024-01-08 10:00"),
                           T("2024-01-09 11:00")],
    })


def test_overlay_statistics_follow_the_calendar():
    from pm4py_ucm.algo.performance import compute_performance_stats
    wall = compute_performance_stats(_log())
    work = compute_performance_stats(_log(), calendar=WorkingHours())
    assert (wall.clock, work.clock) == ("wall", "working")
    assert wall.pairs[("A", "B")]["median_time"] == 64 * 3600
    assert work.pairs[("A", "B")]["median_time"] == 0
    assert wall.activity["B"]["sojourn_median_time"] == 65 * 3600
    assert work.activity["B"]["sojourn_median_time"] == 3600
    assert work.activity["A"]["median_time"] == 3600


def test_labels_say_working_and_the_heat_map_still_reads_them():
    from pm4py_ucm.algo.performance import _format_duration
    from pm4py_ucm.visualization.ucm.variants.classic import (
        _parse_perf_value)
    assert _format_duration(5400, working=True) == "1.5 work-h"
    assert _format_duration(900, working=True) == "0.25 work-h"
    assert _format_duration(30 * 3600, working=True) == "30.0 work-h"
    assert _format_duration(30 * 3600) == "1.2d"
    assert _parse_perf_value("1.5 work-h") == 5400
    assert _parse_perf_value("0.25 work-h") == 900


def test_case_durations_and_the_hand_over():
    d = case_durations(_log(), calendar=WorkingHours())
    assert dict(d) == {"1": 2 * 3600.0, "2": 3600.0}
    import pm4py_ucm
    net = pm4py_ucm.discover_handover(_log(), "org:resource", mode="trace",
                                      calendar=WorkingHours())
    assert net.clock == "working"
    assert net.edges[("Ann", "Bob")].median_delay == 0
    wall = pm4py_ucm.discover_handover(_log(), "org:resource", mode="trace")
    assert wall.clock == "wall"
    assert wall.edges[("Ann", "Bob")].median_delay == 64 * 3600
    prof = {r["performer"]: r for r in pm4py_ucm.performer_profile(
        net, _log(), calendar=WorkingHours())}
    assert prof["Ann"]["median_service_s"] == 3600


def test_the_cost_model_reads_a_full_calendar():
    from pm4py_ucm.algo.cost_model import CostModel
    m = CostModel(rows=[["default", "", 10, None, None, None]],
                  working_hours=SPLIT)
    log = _log().assign(start_timestamp=[T("2024-01-02 11:00")] * 3,
                        **{"time:timestamp": [T("2024-01-02 14:00")] * 3})
    assert list(m.event_costs(log)) == [20, 20, 20]       # lunch is free
    again = CostModel.from_dict(json.loads(json.dumps(m.to_dict())))
    assert again.working_hours == SPLIT


# ---- the app's helpers and the exported script -----------------------------

def test_window_tables_round_trip_the_calendar():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
    from ucm_app import calwin
    d = SPLIT.to_dict()
    back = calwin.calendar_from_frames(calwin.week_frame(d),
                                       calwin.holiday_frame(d))
    assert BusinessCalendar.from_dict(back) == SPLIT
    week = calwin.week_frame(d)
    week.loc[0, "Working time"] = "17-9"
    with pytest.raises(ValueError, match="Mon: "):
        calwin.calendar_from_frames(week, None)
    with pytest.raises(ValueError, match="time zone"):
        calwin.calendar_from_frames(calwin.week_frame(d), None, "Mars/Base")
    assert calwin.clock({calwin.KEY: d, calwin.CLOCK_KEY: "working"}) \
        == "working"
    assert calwin.clock({calwin.CLOCK_KEY: "working"}) == "wall"
    assert calwin.clock_json({calwin.KEY: d, calwin.CLOCK_KEY: "wall"}) == ""


def test_the_cost_model_prices_on_the_calendar_in_force():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
    from ucm_app import costwin
    m = {"source": "model", "hours": "calendar", "working_hours": None,
         "rows": [["default", "", 10, None, None, None]]}
    spec = dict(costwin.in_spec((), m, SPLIT.to_dict()))
    assert json.loads(spec["cost_model"])["working_hours"] == SPLIT.to_dict()
    m24 = dict(m, hours="24/7", working_hours=SPLIT.to_dict())
    assert json.loads(dict(costwin.in_spec((), m24))["cost_model"])[
        "working_hours"] is None
    # A stage-1 model (its own working hours, no "hours") reads as calendar.
    old = {"working_hours": WorkingHours().to_dict()}
    assert costwin.hours_of(old) == "calendar" and costwin.hours_of({}) == "24/7"


def test_holidays_csv_round_trip_and_errors():
    from pm4py_ucm.util.timing import holidays_from_csv, holidays_to_csv
    text = holidays_to_csv(SPLIT.holidays)
    assert text.splitlines() == ["first,last,name", "2024-01-01,,New Year",
                                 "2024-01-10,2024-01-12,Closure"]
    assert holidays_from_csv(text.encode("utf-8-sig")) == [
        ("2024-01-01", "2024-01-01", "New Year"),
        ("2024-01-10", "2024-01-12", "Closure")]
    assert holidays_from_csv("Date,Holiday\n2024-05-01,May Day\n") == [
        ("2024-05-01", "2024-05-01", "May Day")]
    with pytest.raises(ValueError, match="'first'"):
        holidays_from_csv("name\nX\n")
    with pytest.raises(ValueError, match="line 2"):
        holidays_from_csv("first,last\n2024-05-02,2024-05-01\n")


def test_the_exported_script_measures_on_the_calendar():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
    from sessions import registry
    from sessions.codegen import generate_script
    from sessions.schema import LogRef, ProjectDoc
    cfg = {p.id: p.default for p in registry.REGISTRY}
    cfg.update(business_calendar=SPLIT.to_dict(), clock="working",
               cost_model={"source": "model", "hours": "calendar",
                           "rows": [["default", "", 10, None, None, None]]})
    src = generate_script(ProjectDoc(
        log=LogRef(source="upload", name="t.csv", kind="csv",
                   sha256="0" * 16), config=cfg))
    assert "BUSINESS_CALENDAR = {" in src and "CLOCK = 'working'" in src
    assert "calendar=calendar())" in src
    ns = {"__name__": "generated"}
    exec(compile(src.split("\ndef run(")[0], "generated.py", "exec"), ns)
    assert ns["cost_params"]()["calendar"] == SPLIT.to_dict()
    log = _log().assign(start_timestamp=[T("2024-01-02 11:00")] * 3,
                        **{"time:timestamp": [T("2024-01-02 14:00")] * 3})
    out = ns["apply_log_filters"](log, ns["FILTER_SPEC"])
    assert list(out["cost:model"]) == [20, 20, 20]          # lunch is free
    ns["CLOCK"] = "wall"
    assert "calendar" not in ns["cost_params"]()


# ---- public holidays (the holidays package) --------------------------------

def test_public_holidays_for_the_years_of_a_log():
    from pm4py_ucm.util.timing import (holiday_countries, holiday_regions,
                                       log_years, merge_holidays,
                                       public_holidays)
    names = dict(holiday_countries())
    assert names["CA"] == "Canada" and len(names) > 100
    assert ("ON", "Ontario") in holiday_regions("CA")
    assert log_years(_log()) == (2024, 2024)
    on = public_holidays("CA", "ON", years=2024)
    days = {h[0]: h[2] for h in on}
    assert days["2024-07-01"] == "Canada Day"
    assert "2024-02-19" in days                       # Family Day, Ontario
    assert "2024-02-19" not in {h[0] for h in public_holidays("CA",
                                                              years=2024)}
    assert all(h[0] == h[1] for h in on)
    two = public_holidays("CA", "ON", years=(2023, 2024))
    assert {h[0][:4] for h in two} == {"2023", "2024"}
    # Adding twice changes nothing; a typed closure keeps its days.
    closure = [("2024-12-24", "2024-12-31", "Closure")]
    once = merge_holidays(closure, on)
    assert merge_holidays(once, on) == once
    assert not any(h[0] == "2024-12-25" for h in once)
    with pytest.raises(ValueError, match="years"):
        public_holidays("CA", years=())


def test_public_holidays_make_a_working_calendar():
    from pm4py_ucm.util.timing import public_holidays
    cal = BusinessCalendar(WorkingHours().week,
                           public_holidays("CA", years=2024))
    # Mon 2024-07-01 is Canada Day: Mon–Tue is one working day, not two.
    assert cal.worked_seconds(T("2024-07-01 00:00"),
                              T("2024-07-03 00:00")) == 8 * 3600


# ---------------------------------------------------------------------------
# Daylight saving (rc3 review). The working clock counts elapsed seconds
# spent inside working time: brute force walks real UTC minutes and reads
# each one's local wall time, so the skipped spring hour is never worked
# and the repeated autumn hour is worked twice.
# ---------------------------------------------------------------------------

NIGHT = BusinessCalendar({d: "00:00-06:00, 22:00-24:00" for d in range(7)},
                         timezone="Europe/Paris")


def _brute_elapsed(cal, a, b):
    """Working seconds from aware ``a`` to ``b``, one real minute at a time."""
    n, t = 0, a
    while t < b:
        local = t.tz_convert(cal.timezone).tz_localize(None)
        if local.date() not in {pd.Timestamp(h[0]).date()
                                for h in cal.holidays}:
            m = local.hour * 60 + local.minute
            for s, e in cal.week.get(local.weekday(), ()):
                hs, ms = map(int, s.split(":"))
                he, me = map(int, e.split(":"))
                if hs * 60 + ms <= m < he * 60 + me:
                    n += 1
                    break
        t += pd.Timedelta(minutes=1)
    return n * 60


@pytest.mark.parametrize("zone", ["UTC", "Europe/Paris", "America/Toronto"])
@pytest.mark.parametrize("a,b", [
    ("2026-03-29 00:30Z", "2026-03-29 01:30Z"),     # Paris spring change
    ("2026-10-25 00:30Z", "2026-10-25 01:30Z"),     # Paris autumn change
    ("2026-10-25 00:45Z", "2026-10-25 01:15Z"),     # inside the overlap
    ("2026-03-08 06:30Z", "2026-03-08 07:30Z"),     # Toronto spring
    ("2026-11-01 05:30Z", "2026-11-01 06:30Z"),     # Toronto autumn
    ("2025-01-01 00:00Z", "2027-01-01 00:00Z"),     # four changes
])
def test_an_always_open_calendar_measures_elapsed_time(zone, a, b):
    """metrics §11.5. The clock used to drop the UTC offset, so in Paris
    the spring hour measured 7200 s, the autumn one 0, and an interval
    inside the overlap came out negative."""
    cal = BusinessCalendar.preset("Every day 24 h", timezone=zone)
    a, b = T(a), T(b)
    assert cal.worked_seconds(a, b) == (b - a).total_seconds()
    assert cal.clock(pd.Series([a]))[0] <= cal.clock(pd.Series([b]))[0]


@pytest.mark.parametrize("cal", [
    NIGHT,
    BusinessCalendar({d: "01:00-04:00" for d in range(7)},
                     timezone="Europe/Paris"),
    BusinessCalendar(WorkingHours().week, timezone="Europe/Paris",
                     holidays=[("2026-10-26", None, "")]),
], ids=["night", "small-hours", "nine-to-five"])
def test_shifts_across_both_changes_match_a_brute_force_count(cal):
    rng = random.Random(11)
    cases = [(T("2026-03-28 18:00Z"), T("2026-03-29 08:00Z")),
             (T("2026-10-24 18:00Z"), T("2026-10-25 08:00Z"))]
    for _ in range(12):
        a = T("2026-10-23 00:00Z") + pd.Timedelta(
            minutes=rng.randrange(0, 60 * 24 * 4))
        cases.append((a, a + pd.Timedelta(minutes=rng.randrange(0, 60 * 50))))
    for a, b in cases:
        assert cal.worked_seconds(a, b) == _brute_elapsed(cal, a, b), (a, b)


def test_naive_timestamps_stay_wall_clock_readings():
    """Without an offset there is nothing to correct: a naive log is read
    as the calendar's wall clock, as before."""
    cal = BusinessCalendar.preset("Every day 24 h", timezone="Europe/Paris")
    assert cal.worked_seconds(T("2026-03-29 01:30"),
                              T("2026-03-29 03:30")) == 7200


# ---------------------------------------------------------------------------
# Second review (PR #251 follow-up): the daylight-saving correction must not
# depend on which instants are evaluated together. worked_seconds reads the
# start and the end in two calls; the correction used to be counted from
# the first year of each call, so two open hours at New Year read one when
# the spring change day was a holiday.
# ---------------------------------------------------------------------------

PARIS_OPEN = BusinessCalendar({d: "00:00-24:00" for d in range(7)},
                              timezone="Europe/Paris",
                              holidays=[("2026-03-29",), ("2027-10-31",)])


def test_two_open_hours_at_new_year_are_two_hours():
    a, b = T("2026-12-31T23:00Z"), T("2027-01-01T01:00Z")
    assert PARIS_OPEN.worked_seconds(a, b) == 7200


def test_an_instant_reads_the_same_alone_or_in_a_batch():
    rng = random.Random(5)
    stamps = [T("2024-01-01T00:00Z") + pd.Timedelta(
        minutes=rng.randrange(0, 60 * 24 * 365 * 5)) for _ in range(40)]
    batch = PARIS_OPEN.clock(pd.Series(stamps))
    alone = [PARIS_OPEN.clock(pd.Series([t]))[0] for t in stamps]
    assert list(batch) == alone


def test_spans_across_years_match_a_brute_force_count():
    cal = BusinessCalendar({d: "00:00-06:00, 22:00-24:00" for d in range(7)},
                           timezone="Europe/Paris",
                           holidays=[("2026-03-29",)])
    for a, b in [(T("2026-12-31T20:00Z"), T("2027-01-01T08:00Z")),
                 (T("2026-03-28T18:00Z"), T("2026-03-30T08:00Z")),
                 (T("2025-12-31T21:00Z"), T("2026-01-01T03:00Z"))]:
        assert cal.worked_seconds(a, b) == _brute_elapsed(cal, a, b), (a, b)



def test_fractions_of_a_second_are_kept():
    """10:00:00.900 to 10:00:01.100 is 0.2 s. Each instant was cut to a
    whole second before the subtraction, giving 1.0."""
    cal = BusinessCalendar({d: "00:00-24:00" for d in range(7)},
                           timezone="Europe/Paris")
    a, b = T("2026-03-02T10:00:00.900Z"), T("2026-03-02T10:00:01.100Z")
    assert cal.worked_seconds(a, b) == pytest.approx(0.2, abs=1e-6)
    assert WorkingHours().worked_seconds(T("2026-03-02 09:00:00.250"),
                                         T("2026-03-02 09:00:00.750")) \
        == pytest.approx(0.5, abs=1e-6)


def test_an_empty_calendar_is_the_wall_clock():
    """Found by mypy (2026-12-16): ``calendar_from`` reads "" and {} as no
    calendar, but ``case_durations`` called ``.clock`` on its None."""
    import pandas as pd
    from pm4py_ucm.util.timing import case_durations
    df = pd.DataFrame({
        "case:concept:name": ["a", "a"], "concept:name": ["A", "B"],
        "time:timestamp": pd.to_datetime(
            ["2026-01-05 09:00", "2026-01-05 10:00"], utc=True)})
    wall = list(case_durations(df))
    assert wall == [3600.0]
    for empty in ({}, ""):
        assert list(case_durations(df, calendar=empty)) == wall
