"""Where the time goes and why cases wait (``algo.hotspots``,
``algo.waiting``), on small logs whose answer is built in."""
from __future__ import annotations

import random

import pytest

pytest.importorskip("pm4py")
import pandas as pd  # noqa: E402

from pm4py_ucm.algo.hotspots import MEASURES, find_hotspots  # noqa: E402
from pm4py_ucm.algo.waiting import (  # noqa: E402
    NOT_SUPPORTED, SUPPORTED, UNKNOWN, explain_waiting)

T0 = pd.Timestamp("2026-01-05 00:00", tz="UTC")        # a Monday
HOUR, DAY = 3600.0, 86400.0
NINE_TO_FIVE = {"week": {str(d): [["09:00", "17:00"]] for d in range(5)}}


def log_of(rows, *, interval=True):
    """``rows``: (case, activity, start_s, end_s, role, extra columns)."""
    out = []
    for case, act, s, e, role, *more in rows:
        out.append({"case:concept:name": case, "concept:name": act,
                    "start_timestamp": T0 + pd.Timedelta(seconds=s),
                    "time:timestamp": T0 + pd.Timedelta(seconds=e),
                    "org:role": role, **(more[0] if more else {})})
    df = pd.DataFrame(out)
    return df if interval else df.drop(columns="start_timestamp")


def small():
    """Case 1: A 0-1 h, waits 2 h, B 3-4 h, waits 1 h, B 5-7 h.
    Case 2: A 0-1 h, B 0.5-2 h (overlap), waits 10 h, C 12-13 h."""
    h = HOUR
    return log_of([
        ("1", "A", 0, h, "x", {"cost": 10}),
        ("1", "B", 3 * h, 4 * h, "y", {"cost": 1}),
        ("1", "B", 5 * h, 7 * h, "y", {"cost": 1}),
        ("2", "A", 0, h, "x", {"cost": 10}),
        ("2", "B", .5 * h, 2 * h, "y", {"cost": 1}),
        ("2", "C", 12 * h, 13 * h, "x", {"cost": 5})])


def test_each_measure_ranks_its_own_places():
    got = find_hotspots(small(), cost_columns=["cost"])
    assert tuple(got.rankings) == MEASURES
    waits = got.rankings["waiting_time"]
    assert [(p.name, p.value) for p in waits.places] == [
        (("B", "C"), 10 * HOUR), (("A", "B"), 2 * HOUR),
        (("B", "B"), 1 * HOUR)]
    assert waits.places[0].share == pytest.approx(10 / 13)
    assert waits.places[1].overlaps == 1 and waits.places[1].cases == 2
    service = got.rankings["service_time"]
    assert [(p.name[0], p.value / HOUR) for p in service.places] == [
        ("B", 4.5), ("A", 2.0), ("C", 1.0)]
    assert [(p.name[0], p.value) for p in got.rankings["cost"].places] == [
        ("A", 20), ("C", 5), ("B", 3)]
    assert [(p.name[0], p.value, p.cases)
            for p in got.rankings["repetitions"].places] == [("B", 1, 2)]
    handed = got.rankings["handover_delay"].places
    assert [(p.name, p.value / HOUR) for p in handed] == [
        (("y", "x"), 10), (("x", "y"), 2)]
    assert [(p.name[0], p.value / HOUR)
            for p in got.rankings["performer_time"].places] == [
        ("y", 4.5), ("x", 3.0)]
    for r in got.rankings.values():
        assert sum(p.share for p in r.places) == pytest.approx(1)


def test_a_measure_the_log_cannot_give_is_named_missing():
    df = small().drop(columns=["org:role"])
    got = find_hotspots(df.drop(columns="start_timestamp"))
    assert not got.interval
    for measure in ("service_time", "cost", "handover_delay",
                    "performer_time"):
        r = got.rankings[measure]
        assert r.missing and not r.places, measure
    # Waiting is still there, to the end of the next step.
    assert got.rankings["waiting_time"].places[0].value == 11 * HOUR


def test_places_carry_the_ids_of_the_model():
    import pm4py_ucm
    df = small()
    ucm = pm4py_ucm.discover_ucm_inductive(df)
    got = find_hotspots(df, ucm=ucm)
    ids = {n.resp_def.name: n.id for m in ucm.maps for n in m.nodes
           if isinstance(n, pm4py_ucm.UCM.RespRef)}
    assert got.rankings["volume"].places[0].elements == (ids["B"],)
    assert set(got.rankings["waiting_time"].places[0].elements) == {
        ids["B"], ids["C"]}


# -- why cases wait ---------------------------------------------------------

def waiting_log(starts, arrivals, attributes=None, who=None):
    rows = []
    for i, (a, s) in enumerate(zip(arrivals, starts)):
        extra = dict(attributes(i)) if attributes else {}
        extra["org:resource"] = who(i) if who else f"r{i % 4}"
        rows.append((f"c{i}", "A", a - 60, a, "desk", extra))
        rows.append((f"c{i}", "B", s, s + 60, "office", extra))
    return log_of(rows)


def verdicts(df, **kw):
    got = explain_waiting(df, "A", "B", **kw)
    return {r.name: r.verdict for r in got.reasons}, got


def poisson(n, mean_gap, rng):
    t, out = 0.0, []
    for _ in range(n):
        t += rng.expovariate(1 / mean_gap)
        out.append(t)
    return out


@pytest.mark.parametrize("seed", range(5))
def test_a_wait_with_no_pattern_supports_nothing(seed):
    """Every case waits a random time of its own, unrelated to anything."""
    rng = random.Random(seed)
    arrivals = poisson(400, 2 * HOUR, rng)
    starts = [a + rng.uniform(1, 5) * DAY for a in arrivals]
    seen, got = verdicts(
        waiting_log(starts, arrivals,
                    lambda i: {"case:kind": rng.choice("uvw")}),
        calendar=NINE_TO_FIVE)
    assert SUPPORTED not in seen.values(), seen
    assert "none of the usual reasons" in got.to_ask[0]


def test_a_queue_supports_capacity():
    """One server, FIFO, work arriving in waves."""
    rng = random.Random(1)
    arrivals = poisson(400, HOUR, rng)
    free, starts = 0.0, []
    for a in arrivals:
        s = max(a, free)
        starts.append(s)
        free = s + rng.expovariate(1 / (0.97 * HOUR))
    seen, _ = verdicts(waiting_log(starts, arrivals))
    assert seen["capacity"] == SUPPORTED
    assert seen["performer"] == seen["case_attributes"] == NOT_SUPPORTED \
        or seen["case_attributes"] == UNKNOWN          # no attribute
    assert seen["batches"] == NOT_SUPPORTED


def test_a_weekly_release_supports_batches():
    rng = random.Random(2)
    arrivals = poisson(400, 6 * HOUR, rng)
    week = 7 * DAY
    starts = [(a // week + 1) * week + rng.uniform(0, 2 * HOUR)
              for a in arrivals]
    seen, _ = verdicts(waiting_log(starts, arrivals))
    assert seen["batches"] == SUPPORTED
    assert seen["capacity"] != SUPPORTED


def test_closing_hours_support_the_calendar_and_not_batches():
    """Work arrives late in the afternoon and starts at the next opening."""
    rng = random.Random(3)
    arrivals, starts = [], []
    for i in range(300):
        day = (i // 5) % 5 + 7 * (i // 25)
        arrivals.append(day * DAY + rng.uniform(16.5, 17) * HOUR)
        after = day + (3 if day % 7 == 4 else 1)
        starts.append(after * DAY + 9 * HOUR + rng.uniform(0, .5) * HOUR)
    df = waiting_log(starts, arrivals)
    seen, _ = verdicts(df, calendar=NINE_TO_FIVE)
    assert seen["calendar"] == SUPPORTED and seen["batches"] != SUPPORTED
    seen, _ = verdicts(df)
    assert seen["calendar"] == UNKNOWN and seen["batches"] != SUPPORTED


def test_a_slow_performer_and_a_slow_kind_of_case_are_told_apart():
    rng = random.Random(4)
    arrivals = poisson(300, 3 * HOUR, rng)
    starts = [a + rng.uniform(1, 2) * HOUR + (20 * HOUR if i % 4 == 2 else 0)
              for i, a in enumerate(arrivals)]
    kinds = [rng.choice("uvw") for _ in arrivals]
    df = waiting_log(starts, arrivals, lambda i: {"case:kind": kinds[i]})
    seen, got = verdicts(df)
    assert seen["performer"] == SUPPORTED
    assert seen["case_attributes"] == NOT_SUPPORTED
    who = next(r for r in got.reasons if r.name == "performer").figures
    assert who["longest"][0] == "r2" and who["attribute"] == "org:resource"
    df = waiting_log(starts, arrivals, lambda i: {
        "case:kind": "slow" if i % 4 == 2 else "fast"},
        who=lambda i: f"r{rng.randrange(4)}")
    seen, _ = verdicts(df)
    assert seen["case_attributes"] == SUPPORTED
    assert seen["performer"] == NOT_SUPPORTED


def test_too_few_waits_are_not_judged_and_an_absent_pair_is_refused():
    df = waiting_log([a + HOUR * (a + 1) for a in range(10)], range(10))
    seen, got = verdicts(df)
    assert set(seen.values()) == {UNKNOWN} and got.waits == 10
    with pytest.raises(ValueError, match="never comes right after"):
        explain_waiting(df, "B", "A")


def test_one_performer_cannot_be_compared():
    rng = random.Random(5)
    arrivals = poisson(100, 3 * HOUR, rng)
    df = waiting_log([a + rng.uniform(1, 9) * HOUR for a in arrivals],
                     arrivals, who=lambda i: "r")
    seen, got = verdicts(df)
    assert seen["performer"] == UNKNOWN
