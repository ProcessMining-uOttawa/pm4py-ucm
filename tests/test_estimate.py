"""What a change would do (``pm4py_ucm.algo.estimate``), on cases worked out
by hand and against an independent schedule."""
import random

import pandas as pd
import pytest

from pm4py_ucm.algo import estimate as E

T0 = pd.Timestamp("2026-01-05", tz="UTC")
DAY = 86400.0


def log_of(cases, interval=True):
    """``cases``: lists of (activity, start, end) in days."""
    rows = [{"case:concept:name": f"c{i}", "concept:name": a,
             "start_timestamp": T0 + pd.Timedelta(days=s),
             "time:timestamp": T0 + pd.Timedelta(days=e), "cost": 10.0}
            for i, events in enumerate(cases) for a, s, e in events]
    df = pd.DataFrame(rows)
    return df if interval else df.drop(columns="start_timestamp")


def deps(rows, by="process owner"):
    return E.Dependencies.from_dict({"confirmed_by": by, "rows": [
        [a, n, h] for a, n, h in rows]})


def claims():
    """The worked case of the design: a hundred claims, each verified (day 6)
    and authorized in parallel, then funded at once."""
    return log_of([[("Verify", 0, 6), ("Authorize", 0, a),
                    ("Fund", max(6, a), max(6, a))]
                   for a in [4] * 40 + [8] * 35 + [5] * 25])


V, A = E.Faster("Verify", 2 * DAY), E.Faster("Authorize", 2 * DAY)


@pytest.mark.parametrize("changes, saved, end, crossing, none", [
    ([V], 200, 105, 65, 35), ([A], 200, 70, 0, 65), ([V, A], 400, 200, 65, 0)])
@pytest.mark.parametrize("day", [None, 9])
def test_the_table_of_the_design(changes, saved, end, crossing, none, day):
    log = claims()
    if day:
        log.loc[log["concept:name"] == "Fund",
                ["start_timestamp", "time:timestamp"]] = T0 + pd.Timedelta(
                    days=day)
        end, crossing, none = 0, 0, 100
    got = E.estimate_change(
        log, changes, target_s=5 * DAY, dependencies=deps([
            ("Fund", ["Verify", "Authorize"], day * 24 if day else None),
            ("Authorize", [], None), ("Verify", [], None)]))
    assert got.saved_s / DAY == pytest.approx(saved)
    assert [g / DAY for g in got.gain_s] == pytest.approx([end, end])
    assert got.becomes_on_time == (crossing, crossing)
    assert got.outcomes.get(E.NO_GAIN, 0) == none
    assert got.late_before == 100 and got.evaluated == 100
    if day:
        assert got.held == [("Fund", E.RELEASE, 100)]
    elif changes == [V]:
        assert got.held[0] == ("Fund", "Authorize", 60)
        assert got.outcomes == {E.BECOMES_ON_TIME: 65, E.NO_GAIN: 35}


@pytest.mark.parametrize("given", [None, deps([("Fund", ["Verify"], None)],
                                              by=" ")])
def test_unconfirmed_dependencies_give_bounds_and_not_an_estimate(given):
    got = E.estimate_change(claims(), [V], target_s=5 * DAY,
                            dependencies=given)
    assert [g / DAY for g in got.gain_s] == pytest.approx([0, 200])
    # The 35 finish on day 8: two days less are still too late.
    assert got.becomes_on_time == (0, 65)
    assert got.outcomes == {E.BOUNDED: 100} and not got.held
    assert dict(got.unconfirmed) == {"Fund": 100, "Authorize": 35}


def test_a_statement_that_the_log_contradicts_is_told():
    """In one case B began before A ended."""
    log = log_of([[("A", 0, 4), ("B", 5, 6)], [("A", 0, 4), ("B", 3, 6)]])
    got = E.estimate_change(log, [E.Faster("A", DAY)],
                            dependencies=deps([("B", ["A"], None)]))
    assert got.contradicted == [("B", "A", 1)] and not got.unconfirmed
    assert got.outcomes == {E.GAINS: 1, E.BOUNDED: 1}
    assert [g / DAY for g in got.gain_s] == pytest.approx([1, 2])


def test_a_capped_wait_moves_what_follows_and_never_passes_a_need():
    row = deps([("B", ["A", "X"], None), ("C", ["B"], None)])
    free = log_of([[("X", 0, 1), ("A", 1, 2), ("B", 12, 13), ("C", 14, 15)]])
    got = E.estimate_change(free, [E.CapWait("A", "B", 3 * DAY)],
                            dependencies=row)
    assert got.gain_s[0] / DAY == pytest.approx(7)
    # Not right after A: this wait is another one.
    other = log_of([[("A", 1, 2), ("X", 0, 10), ("B", 12, 13)]])
    assert E.estimate_change(other, [E.CapWait("X", "B", DAY)],
                             dependencies=row).gain_s[0] / DAY == \
        pytest.approx(1)
    # B cannot start before A has ended, on day 2, however short the cap.
    held = log_of([[("X", 0, 1), ("A", 0, 2), ("B", 12, 13)],
                   [("A", 0, 2), ("X", 1, 3), ("B", 12, 13)]])
    got = E.estimate_change(held, [E.CapWait("X", "B", 0)], dependencies=deps(
        [("B", ["A"], None)], ))
    assert got.gain_s[0] / DAY == pytest.approx(9) and got.untouched == 1
    late = log_of([[("X", 0, 1), ("B", 12, 13)]])
    got = E.estimate_change(late, [E.CapWait("X", "B", 0)], dependencies=deps(
        [("B", ["X"], 48)]))
    assert got.gain_s[0] / DAY == pytest.approx(10)
    assert got.saved_s / DAY == pytest.approx(11)
    assert got.held == [("B", E.RELEASE, 1)]
    with pytest.raises(ValueError, match="'Z'"):
        E.estimate_change(other, [E.CapWait("Z", "B", DAY)])


def test_a_loop_limited_and_a_step_removed():
    """Check, Fix, Check, Fix, Check, End: one day each, half a day apart."""
    acts = ["Check", "Fix", "Check", "Fix", "Check", "End"]
    log = log_of([[(a, 1.5 * i, 1.5 * i + 1) for i, a in enumerate(acts)],
                  [("Check", 0, 1), ("End", 1.5, 2.5)]])
    row = deps([("Check", ["Fix"], None), ("Fix", ["Check"], None),
                ("End", ["Check"], None)])
    got = E.estimate_change(
        log, [E.AtMostTimes(("Fix",), 0), E.AtMostTimes(("Check",), 1)],
        dependencies=row, cost_columns=["cost"])
    assert got.gain_s[0] / DAY == pytest.approx(6)
    assert (got.cost_saved, got.untouched) == (40, 1)
    assert got.outcomes == {E.GAINS: 1, E.NO_GAIN: 1}
    # Without them, what follows the last Fix (day 5.5) could start up to
    # that much earlier.
    loose = E.estimate_change(log, [E.AtMostTimes(("Fix",), 0)])
    assert loose.gain_s[0] == 0 and loose.gain_s[1] / DAY == pytest.approx(5.5)


def test_what_cannot_be_evaluated_is_counted_apart():
    log = log_of([[("A", 0, 2), ("End", 3, 4)], [("A", 0, 2)],
                  [("A", 0, 2), ("End", 3, 4)]])
    log.loc[3, "start_timestamp"] = pd.NaT
    got = E.estimate_change(
        log, [E.Faster("A", share=.5)], final_activities=["End"],
        target_s=3.5 * DAY, dependencies=deps([("End", ["A"], None)]))
    assert got.outcomes == {E.BECOMES_ON_TIME: 1, E.UNFINISHED: 1,
                            E.UNREADABLE: 1}
    assert (got.evaluated, got.late_before) == (1, 1)
    assert got.saved_s / DAY == pytest.approx(1)


def test_without_start_times_only_a_wait_can_change():
    log = log_of([[("A", 0, 2), ("B", 5, 9)]], interval=False)
    with pytest.raises(ValueError, match="no start times"):
        E.estimate_change(log, [E.Faster("A", DAY)])
    got = E.estimate_change(log, [E.CapWait("A", "B", 4 * DAY)],
                            dependencies=deps([("B", ["A"], None)]))
    assert got.gain_s[0] / DAY == pytest.approx(3) and not got.interval


def test_durations_follow_the_business_calendar():
    from pm4py_ucm import BusinessCalendar
    from pm4py_ucm.util.timing import parse_week
    cal = BusinessCalendar(parse_week("Mon-Fri 08:00-16:00"))
    # Monday 8-16 h, then nothing until Wednesday 8-16 h: 8 working hours.
    log = log_of([[("A", 1 / 3, 2 / 3), ("B", 2 + 1 / 3, 2 + 2 / 3)]])
    got = E.estimate_change(log, [E.CapWait("A", "B", 2 * 3600)],
                            calendar=cal, target_s=20 * 3600,
                            dependencies=deps([("B", ["A"], None)]))
    assert got.median_before_s == 24 * 3600
    assert got.gain_s[0] == pytest.approx(6 * 3600)
    assert got.becomes_on_time == (1, 1)


def test_random_schedules_agree_with_a_forward_pass_and_stay_in_bounds():
    """Cases built from their own dependencies and delays: the estimate is
    the schedule built again with the change, and the bounds hold it."""
    rng = random.Random(7)
    needs = {"A": [], "B": ["A"], "C": ["A"], "D": ["B", "C"], "E": ["A"],
             "F": ["D", "E"]}

    def build(work, wait, cut):
        end, out = {}, []
        for a in needs:
            s = max([end[x] for x in needs[a]] or [0]) + wait[a]
            end[a] = s + max(0, work[a] - cut.get(a, 0))
            out.append((a, s, end[a]))
        return out
    before, after = [], []
    for _ in range(200):
        work = {a: rng.uniform(0, 5) for a in needs}
        wait = {a: rng.uniform(0, 3) * (rng.random() < .5) for a in needs}
        before.append(build(work, wait, {}))
        after.append(build(work, wait, {"B": 2, "E": 1}))
    want = [max(e for _, _, e in b) - max(e for _, _, e in a)
            for b, a in zip(before, after)]
    log = log_of(before)
    changes = [E.Faster("B", 2 * DAY), E.Faster("E", DAY)]
    got = E.estimate_change(log, changes, dependencies=deps(
        [(a, n, None) for a, n in needs.items()])).cases
    got = got.loc[[f"c{i}" for i in range(200)]]
    assert (got["gain_least_s"] / DAY).tolist() == pytest.approx(
        want, abs=1e-5)
    loose = E.estimate_change(log, changes).cases.loc[got.index]
    assert (loose["gain_most_s"] >= got["gain_most_s"] - 1e-3).all()
    assert (got["gain_most_s"] <= got["saved_s"] + 1e-3).all()


def test_candidates_come_from_the_tree():
    pytest.importorskip("pm4py")
    from pm4py.objects.process_tree.utils.generic import parse
    got = E.propose_dependencies(parse(
        "->('A', +('B', X('C', tau)), *('D', 'R'), 'F')"))
    assert got == {"A": (), "B": ("A",), "C": ("A",), "D": ("B", "C", "A",
                                                           "R"),
                   "R": ("D",), "F": ("D",)}


def test_dependencies_are_stored_and_read_back():
    d = {"confirmed_by": "owner", "rows": [["B", ["A"], None],
                                           ["C", [], 48.0]]}
    assert E.Dependencies.from_dict(d).to_dict() == d
    with pytest.raises(ValueError, match="twice"):
        deps([("A", [], None), ("A", [], None)])
