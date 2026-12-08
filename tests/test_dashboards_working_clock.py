"""The dashboards on the working clock (issue #175, stage 2, part 2).

With ``build_fact_table(calendar=…)`` every duration metric reads the
``wdt`` / ``wsdt`` buffers (working seconds from the case start), the
Python and JavaScript engines agree on values and texts, and dates and
event order stay on the wall clock.

Hand-computed on Mon–Fri 09:00–17:00, three cases:

====  ===========================================  ==========  =========
case  events (start → end)                         wall span   working
====  ===========================================  ==========  =========
1     A Fri 16:00→17:00, B Mon 09:00→10:00          66 h        2 h
2     A Tue 10:00→11:00, B Tue 13:00→15:00          5 h         5 h
3     A Sat 10:00→11:00, B Mon 08:00→09:30          47.5 h      0.5 h
====  ===========================================  ==========  =========
"""
import pandas as pd
import pytest

from pm4py_ucm.algo.dashboards import build_fact_table, compute_widget
from pm4py_ucm.algo.dashboards.engine import fmt, per_case_values
from pm4py_ucm.util.timing import BusinessCalendar, WorkingHours

T = pd.Timestamp
H = 1 / 24              # an hour, in the engines' day unit


def _log(tz=None):
    rows = [
        ("1", "A", "2024-01-05 16:00", "2024-01-05 17:00"),
        ("1", "B", "2024-01-08 09:00", "2024-01-08 10:00"),
        ("2", "A", "2024-01-09 10:00", "2024-01-09 11:00"),
        ("2", "B", "2024-01-09 13:00", "2024-01-09 15:00"),
        ("3", "A", "2024-01-06 10:00", "2024-01-06 11:00"),
        ("3", "B", "2024-01-08 08:00", "2024-01-08 09:30"),
    ]
    df = pd.DataFrame(rows, columns=["case:concept:name", "concept:name",
                                     "start_timestamp", "time:timestamp"])
    for c in ("start_timestamp", "time:timestamp"):
        df[c] = pd.to_datetime(df[c])
        if tz:
            df[c] = df[c].dt.tz_localize(tz)
    df["org:resource"] = ["Ann", "Bob", "Ann", "Bob", "Ann", "Bob"]
    return df


def _cases(table, values):
    return dict(zip(table.case_ids, values))


def test_wall_and_working_durations_by_hand():
    wall = build_fact_table(_log())
    work = build_fact_table(_log(), calendar=WorkingHours())
    assert (wall.clock, work.clock) == ("wall", "working")
    assert "wdt" not in wall.buffers and "wdt" in work.buffers
    assert _cases(wall, per_case_values(wall, "duration")) == pytest.approx(
        {"1": 66 * H, "2": 5 * H, "3": 47.5 * H})
    assert _cases(work, per_case_values(work, "duration")) == pytest.approx(
        {"1": 2 * H, "2": 5 * H, "3": 0.5 * H})
    # Service time of B: 1 h, 2 h, 1.5 h wall; 1 h, 2 h, 0.5 h working.
    svc = per_case_values(work, "actService", {"activity": "B"})
    assert _cases(work, svc) == pytest.approx({"1": H, "2": 2 * H,
                                               "3": 0.5 * H})
    # Waiting before B: 64 h / 2 h / 45 h wall; 0 / 2 h / 0 working.
    wait = per_case_values(work, "actWaiting", {"activity": "B"})
    assert _cases(work, wait) == pytest.approx({"1": 0, "2": 2 * H, "3": 0})
    gap = per_case_values(work, "timeBetween", {"from": "A", "to": "B"})
    assert _cases(work, gap) == pytest.approx({"1": H, "2": 4 * H,
                                               "3": 0.5 * H})


def test_dates_and_order_stay_on_the_wall_clock():
    wall = build_fact_table(_log())
    work = build_fact_table(_log(), calendar=WorkingHours())
    for key in ("start", "dt", "sdt", "off", "act"):
        assert (wall.buffers[key] == work.buffers[key]).all(), key
    spec = {"id": "x", "metric": "arrivalRate", "viz": "line", "agg": "sum"}
    assert compute_widget(spec, wall)["series"] == \
        compute_widget(spec, work)["series"]


def test_holidays_and_time_zones_reach_the_buffers():
    # Mon 2024-01-08 a holiday: case 1 keeps Friday's hour, case 3 has
    # nothing left (Saturday, then the holiday).
    cal = BusinessCalendar(WorkingHours().week, [("2024-01-08", None, "")])
    t = build_fact_table(_log(), calendar=cal)
    assert _cases(t, per_case_values(t, "duration")) == pytest.approx(
        {"1": H, "2": 5 * H, "3": 0})
    # Zoned timestamps: converted to the calendar's zone first.
    utc = build_fact_table(_log("UTC"),
                           calendar=BusinessCalendar(
                               WorkingHours().week, timezone="UTC"))
    naive = build_fact_table(_log(), calendar=WorkingHours())
    assert (utc.buffers["wdt"] == naive.buffers["wdt"]).all()


def test_texts_are_working_hours():
    assert fmt(2 * H, "d", True) == "2.0 work-h"
    assert fmt(150 * H, "d", True) == "150 work-h"
    assert fmt(2 * H, "d") == "2.0 h"
    t = build_fact_table(_log(), calendar=WorkingHours())
    out = compute_widget({"id": "k", "metric": "duration", "viz": "kpi",
                          "agg": "avg"}, t)
    assert out["text"] == "2.5 work-h"


SPECS = [
    {"id": "a", "metric": "duration", "viz": "kpi", "agg": "avg"},
    {"id": "b", "metric": "duration", "viz": "kpi", "agg": "p90"},
    {"id": "c", "metric": "actService", "viz": "kpi", "agg": "avg",
     "params": {"activity": "B"}},
    {"id": "d", "metric": "actWaiting", "viz": "kpi", "agg": "max",
     "params": {"activity": "B"}},
    {"id": "e", "metric": "actSojourn", "viz": "kpi", "agg": "avg",
     "params": {"activity": "B"}},
    {"id": "f", "metric": "timeBetween", "viz": "kpi", "agg": "median",
     "params": {"from": "A", "to": "B"}},
    {"id": "g", "metric": "edgeTime", "viz": "kpi", "agg": "avg",
     "params": {"from": "A", "to": "B"}},
    {"id": "h", "metric": "duration", "viz": "bar", "agg": "avg",
     "segment": {"rows": "resource"}},
    {"id": "i", "metric": "custom", "viz": "kpi", "agg": "avg",
     "params": {"formula": "duration() * 24"}},
    # A goal of one hour (stored in days, 1/24): its sub-text must read on
    # the widget's clock, the same in both engines.
    {"id": "j", "metric": "duration", "viz": "kpi", "agg": "avg",
     "target": {"on": True, "dir": "<=", "value": 1 / 24}},
]


@pytest.mark.parametrize("calendar", [None, WorkingHours()],
                         ids=["wall", "working"])
def test_js_parity(calendar, tmp_path):
    from tests.test_dashboards import _run_js
    from pm4py_ucm.algo.dashboards import catalog_json
    t = build_fact_table(_log(), calendar=calendar)
    js = _run_js(t.to_payload(), SPECS, [[]],
                 catalog_json(interval_log=True), tmp_path)
    for spec, out in zip(SPECS, js):
        assert "error" not in out, (spec["id"], out.get("error"))
        py = compute_widget(spec, t)
        assert out["value"] == pytest.approx(py["value"]), spec["id"]
        assert out["text"] == py["text"], spec["id"]
        # Every text a reader sees, not only the value's: the goal's
        # sub-text drifted between the engines unnoticed (rc3 review).
        assert out.get("sub") == py.get("sub"), spec["id"]
        if "series" in py:
            assert [(s["label"], s["value"]) for s in out["series"]] == \
                [(s["label"], pytest.approx(s["value"]))
                 for s in py["series"]], spec["id"]


@pytest.mark.parametrize("calendar,goal", [(None, "≤ 0.0416667 d"),
                                           (WorkingHours(), "≤ 1 work-h")],
                         ids=["wall", "working"])
def test_a_goal_reads_on_the_clock_of_its_actual(calendar, goal):
    """rc3 review: on the working clock the scorecard printed the actual
    as "2.5 work-h" beside a goal of "≤ 0.0416667 d". The stored threshold
    stays in days; only its text follows the clock."""
    from pm4py_ucm.algo.dashboards.engine import scorecard
    spec = {"id": "j", "metric": "duration", "viz": "kpi", "agg": "avg",
            "target": {"on": True, "dir": "<=", "value": 1 / 24}}
    t = build_fact_table(_log(), calendar=calendar)
    row = scorecard([spec], t)[0]
    assert row["goal"] == goal
    assert compute_widget(spec, t)["sub"] == "target " + goal
    assert row["state"] == "missed"
    assert spec["target"]["value"] == 1 / 24
