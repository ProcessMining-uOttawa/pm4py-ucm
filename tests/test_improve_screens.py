"""``screen_automation``, ``analyse_workload`` and the places where cases
become late, on logs made with a known answer."""
import random

import pandas as pd
import pytest

from pm4py_ucm.algo import automation as M
from pm4py_ucm.algo import workload as W
from pm4py_ucm.algo.hotspots import find_late_places
from tests.test_estimate import DAY, T0, log_of


def rows_of(cases):
    out = []
    for i, events in enumerate(cases):
        for act, start, seconds, role in events:
            t = T0 + pd.Timedelta(days=start)
            out.append({"case:concept:name": f"c{i}", "concept:name": act,
                        "start_timestamp": t, "org:role": role,
                        "org:resource": f"{role}{i % 3}",
                        "time:timestamp": t + pd.Timedelta(seconds=seconds)})
    return pd.DataFrame(out)


# ---- automation ------------------------------------------------------------

@pytest.fixture(scope="module")
def office():
    """*Copy*: long, regular, once, always followed by Decide. *Decide*:
    irregular, leads to three steps. *Stamp*: regular, a second."""
    rng, cases = random.Random(2), []
    for i in range(120):
        events = [("Copy", 0, 1800 + rng.randint(-60, 60), "Clerk"),
                  ("Decide", 1, rng.choice([60, 600, 7200]), "Boss"),
                  ("Stamp", 2, 1, "Clerk")]
        if i % 3 == 0:
            events.append(("Decide", 3, 900, "Boss"))
        if i < 10:
            events.append(("Rare", 4, 60, "Boss"))
        cases.append(events)
    return rows_of(cases)


def test_traits_and_never_a_score(office):
    got = M.screen_automation(office)
    of = {c.activity: c for c in got.candidates}
    traits = {a: {t.name: t.verdict for t in c.traits} for a, c in of.items()}
    assert set(traits["Copy"].values()) == {M.FOR}
    assert traits["Decide"]["regularity"] == M.AGAINST
    assert traits["Decide"]["repetition"] == M.AGAINST
    assert traits["Decide"]["next_step"] == M.NEITHER
    # Frequent and regular, and nothing to gain.
    assert traits["Stamp"]["volume"] == traits["Stamp"]["regularity"] == M.FOR
    assert traits["Stamp"]["effort"] == M.AGAINST and of["Stamp"].instant
    assert got.rare == ["Rare"] and not hasattr(of["Copy"], "score")
    assert sum(c.total_s for c in got.candidates) + 600 == pytest.approx(
        got.work_s)
    assert of["Copy"].performers == 3
    assert [c.activity for c in got.candidates][-1] == "Stamp"


def test_without_start_times_the_work_is_not_judged(office):
    got = M.screen_automation(office.drop(columns="start_timestamp"))
    assert got.work_s is None
    for c in got.candidates:
        verdicts = {t.name: t.verdict for t in c.traits}
        assert verdicts["effort"] == verdicts["regularity"] == M.UNKNOWN
        assert verdicts["volume"] != M.UNKNOWN and c.total_s is None


# ---- workload --------------------------------------------------------------

def test_work_is_counted_at_the_end_of_each_day():
    """Three arrive on day 0; one starts on day 1 and two on day 2."""
    log = rows_of([[("A", .5, 3600, "x"), ("B", d + .5, 7200, "y")]
                   for d in (1, 2, 2)])
    got = W.analyse_workload(log, every="day")
    y = next(x for x in got.loads if x.name == "y")
    assert [s.arrived for s in y.slices] == [3, 0, 0]
    assert [s.started for s in y.slices] == [0, 1, 2]
    assert [s.waiting for s in y.slices] == [3, 2, 0]
    assert [s.work_s for s in y.slices] == [0, 7200, 14400]
    assert y.peak.waiting == 3 and got.loads[0].name == "y"
    assert W.busiest_periods(y, 2) == y.slices[:2]


def test_a_day_is_that_of_the_time_zone():
    log = rows_of([[("A", 0.9, 60, "x")]])              # 21:36 UTC
    for zone, day in (("UTC", 5), ("Asia/Tokyo", 6)):
        got = W.analyse_workload(log, every="day", timezone=zone)
        assert got.loads[0].slices[0].begins.day == day


@pytest.mark.parametrize("pace, trend", [(1.0, W.STEADY), (1.5, W.GROWS)])
def test_a_queue_that_grows_is_told_and_a_steady_one_is_not(pace, trend):
    """Four cases arrive a day. Pay handles four, or fewer than arrive."""
    rng, cases = random.Random(4), []
    for i in range(480):
        day = i / 4
        cases.append([("File", day, 60, "Front"),
                      ("Pay", day * pace + 2 + rng.random(), 600, "Back")])
    got = W.analyse_workload(rows_of(cases))
    of = {x.name: x for x in got.loads}
    assert got.every == "week"
    assert of["Back"].trend == trend and of["Front"].trend == W.STEADY
    # Only the work done is known: the end of the log is not to be read.
    assert of["Back"].unsure_from is not None


def test_what_the_log_lacks_is_said():
    log = rows_of([[("A", 0, 60, "x"), ("B", 1, 60, None)]] * 3)
    assert W.analyse_workload(log).without_value == 3
    assert not W.analyse_workload(
        log.drop(columns="start_timestamp")).interval
    by_step = W.analyse_workload(log, by=None)
    assert {x.name for x in by_step.loads} == {"A", "B"}
    with pytest.raises(ValueError, match="no values"):
        W.analyse_workload(log, by="org:group")
    with pytest.raises(ValueError, match="every"):
        W.analyse_workload(log, every="hour")


# ---- where cases become late -----------------------------------------------

def test_where_the_deadline_passes():
    log = log_of([[("A", 0, 1), ("B", 4, 6), ("F", 6, 7)],      # waiting
                  [("A", 0, 1), ("B", 2, 6), ("F", 6, 7)],      # working on B
                  [("A", 0, 1), ("B", 1, 2), ("F", 2, 3)],      # exactly due
                  [("A", 0, 1), ("B", 1, 9)]])                  # unfinished
    got = find_late_places(log, 3 * DAY, final_activities=["F"])
    assert (got.finished, got.late, got.unfinished, got.unfinished_late) == (
        3, 2, 1, 1)
    assert got.places == [(("A", "B"), 1), (("B",), 1)]
    ends = find_late_places(log.drop(columns="start_timestamp"), 3 * DAY)
    assert ends.places == [(("A", "B"), 3)]
