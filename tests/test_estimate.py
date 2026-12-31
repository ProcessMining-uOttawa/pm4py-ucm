"""What a change would do (``pm4py_ucm.algo.estimate``), on cases worked out
by hand and against an independent schedule."""
import random

import pandas as pd
import pytest

from pm4py_ucm.algo import estimate as E

T0 = pd.Timestamp("2026-01-05", tz="UTC")
DAY = 86400.0


def log_of(cases, interval=True):
    """``cases``: lists of (activity, start, end) in days; a start of
    ``None`` is lost."""
    rows = [{"case:concept:name": f"c{i}", "concept:name": a,
             "start_timestamp": (
                 pd.NaT if s is None else T0 + pd.Timedelta(days=s)),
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
    # At most what the confirmed statement gives: an authorization that ends on
    # day 8 began with the case, so nothing makes that case end sooner.
    assert [g / DAY for g in got.gain_s] == pytest.approx([0, 105])
    assert got.becomes_on_time == (0, 65)
    assert got.outcomes == {E.BOUNDED: 65, E.NO_GAIN: 35}
    assert dict(got.unconfirmed) == {"Fund": 65}
    assert got.held == [("the end of the case", "Authorize", 35)]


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


# ---- What is missing widens the answer, and never moves it out ------------

def one(events, needs, changes, target=None, **kw):
    """``needs``: {step: what it waits for}, with an optional day."""
    rows = [(a, list(n[0]) if isinstance(n, tuple) else list(n),
             24 * n[1] if isinstance(n, tuple) else None)
            for a, n in needs.items()]
    log = events if isinstance(events, pd.DataFrame) else log_of([events])
    got = E.estimate_change(log, changes, dependencies=deps(rows),
                            target_s=None if target is None else target * DAY,
                            **kw)
    return got, tuple(round(g / DAY, 6) for g in got.gain_s)


def test_a_chain_of_removed_steps_stays_within_the_range():
    events = [("A", 0, 1), ("X", 9, 10), ("Y", 10, 15), ("F", 15, 16)]
    drop = [E.AtMostTimes(("X", "Y"))]
    loose, wide = one(events, {"Y": "X", "F": "Y"}, drop, 1)
    firm, exact = one(events, {"X": "", "Y": "X", "F": "Y"}, drop, 1)
    assert exact == (15, 15) and firm.becomes_on_time == (1, 1)
    # Their own six days are gained whatever they waited for.
    assert wide == (6, 15) and loose.becomes_on_time == (0, 1)
    # What waited before X is not known, so what is saved there is assumed.
    assert (loose.saved_assumed, firm.saved_assumed) == (1, 0)


@pytest.mark.parametrize("events, known, most", [
    # B was running when J began; then absent; then only after it.
    ([("A", 0, 4), ("J", 4, 5), ("B", 0, 8), ("F", 10, 11)], False, 2),
    ([("A", 0, 4), ("J", 4, 5), ("F", 10, 11)], True, 2),
    ([("A", 0, 4), ("J", 4, 5), ("B", 6, 8), ("F", 10, 11)], False, 2),
    # In a loop, a B that comes later serves the next round, which waits
    # for it and gains nothing.
    ([("A", 0, 4), ("J", 4, 5), ("B", 6, 7), ("J", 7, 8), ("F", 10, 11)],
     True, 0),
    # An earlier B is not enough while another one runs.
    ([("A", 0, 4), ("B", 0, 1), ("B", 2, 6), ("J", 4, 5), ("F", 10, 11)],
     False, 2)])
def test_a_step_that_did_not_wait_for_what_it_needs(events, known, most):
    got, gain = one(events, {"B": "", "J": "AB", "F": "J"},
                    [E.Faster("A", 2 * DAY)], 9)
    assert got.contradicted == ([] if known else [("J", "B", 1)])
    assert gain == (most if known else 0, most)
    assert got.becomes_on_time == (int(known and most > 0), int(most > 0))


def test_a_step_may_wait_for_its_own_previous_execution():
    """A (day 0 to 1), then B three times: day 3 to 4, 6 to 7, 9 to 10. A
    takes half a day less. The first B has no earlier B, and follows A; each
    later one keeps its two days after the one before."""
    events = [("A", 0, 1), ("B", 3, 4), ("B", 6, 7), ("B", 9, 10)]
    for needs in ({"B": "AB"}, {"B": "BA"}):
        got, gain = one(events, {"A": "", **needs},
                        [E.Faster("A", 0.5 * DAY)], 9.6)
        assert gain == (0.5, 0.5) and not got.contradicted
        assert not got.unconfirmed and got.becomes_on_time == (1, 1)
    # With two executions as with three.
    got, gain = one(events[:3], {"A": "", "B": "AB"},
                    [E.Faster("A", 0.5 * DAY)], 9)
    assert gain == (0.5, 0.5) and not got.contradicted
    # Waiting for its own kind only, the first B waits for nothing and stays:
    # the others follow it, and nothing is gained. That is known, not a range.
    got, gain = one(events, {"A": "", "B": "B"}, [E.Faster("A", 0.5 * DAY)], 9)
    assert gain == (0, 0) and not got.unconfirmed and not got.contradicted
    assert got.outcomes == {E.NO_GAIN: 1}
    # A B that begins while the one before it runs still contradicts it.
    got, gain = one([("A", 0, 1), ("B", 3, 6), ("B", 5, 7)],
                    {"A": "", "B": "AB"}, [E.Faster("A", 0.5 * DAY)], 9)
    assert got.contradicted == [("B", "B", 1)]


def test_an_overlap_at_night_is_still_an_overlap():
    from pm4py_ucm import BusinessCalendar
    from pm4py_ucm.util.timing import parse_week
    cal = BusinessCalendar(parse_week("Mon-Sun 08:00-16:00"))
    got, _ = one([("A", 14 / 24, 18 / 24), ("B", 17 / 24, 34 / 24)],
                 {"B": "A"}, [E.Faster("A", 3600)], 3 / 24, calendar=cal)
    assert got.contradicted == [("B", "A", 1)]
    assert got.becomes_on_time == (0, 1)


@pytest.mark.parametrize("start", [pd.NaT, T0 + pd.Timedelta(days=8)])
def test_a_later_step_without_a_start_gives_a_range(start):
    log = log_of([[("A", 0, 4), ("B", 4, 6)]])
    log.loc[1, "start_timestamp"] = start
    got, gain = one(log, {"B": "A"}, [E.Faster("A", 2 * DAY)], 5)
    assert gain == (0, 2) and got.becomes_on_time == (0, 1)
    # A statement is there: it is the start that is missing.
    assert got.no_start == [("B", 1)] and not got.unconfirmed


def test_a_case_that_loses_its_end_is_no_success():
    got, _ = one([("A", 0, 1), ("F", 3, 4)], {"F": "A"},
                 [E.AtMostTimes(("F",))], 2, final_activities=["F"])
    assert got.outcomes == {E.ENDPOINT_REMOVED: 1} and got.evaluated == 0
    assert got.becomes_on_time == (0, 0) and got.late_before == 0
    # A final step done again, and once with the change, still ends the case.
    again, gain = one([("F", 0, 1), ("R", 1, 3), ("F", 3, 4)],
                      {"R": "F", "F": "R"},
                      [E.AtMostTimes(("F",), 1), E.AtMostTimes(("R",))],
                      2, final_activities=["F"])
    assert again.becomes_on_time == (1, 1) and gain == (3, 3)
    # Another step was the last one then: that is not an end.
    other, _ = one([("F", 0, 1), ("R", 1, 3), ("F", 3, 4)],
                   {"R": "F", "F": "R"}, [E.AtMostTimes(("F",), 1)],
                   2, final_activities=["F"])
    assert other.outcomes == {E.ENDPOINT_REMOVED: 1}


def test_steps_that_end_together_do_not_depend_on_the_rows():
    tail = [("B", 0, 6), ("F", 4, 6)]
    for order in (tail, tail[::-1]):
        got, gain = one([("A", 0, 4)] + order, {"F": "A", "B": ""},
                        [E.Faster("A", 2 * DAY)], final_activities=["F"])
        assert got.evaluated == 1 and gain == (0, 0)
    # Dates only: two steps at one instant, the needed one written second.
    for order in ([("X", 4, 4), ("Y", 4, 4)], [("Y", 4, 4), ("X", 4, 4)]):
        got, gain = one([("A", 0, 4)] + order, {"X": "A", "Y": "X"},
                        [E.Faster("A", 2 * DAY)])
        assert gain == (2, 2) and not got.contradicted


def test_a_missing_price_is_not_a_saving_of_nothing():
    log = log_of([[("A", 0, 4), ("B", 4, 6), ("B", 6, 7), ("F", 7, 8)]])
    for prices, saved, recorded, missing in (
            ([0, 0], 0, 0, 0), ([22, 3], 25, 25, 0),
            ([22, None], None, 22, 1), ([None, None], None, None, 2)):
        log["cost"] = pd.Series([20, *prices, 10], dtype=float)
        got, _ = one(log, {"B": "A", "F": "B"}, [E.AtMostTimes(("B",))],
                     cost_columns=["cost"])
        assert (got.cost_saved, got.cost_recorded, got.removed,
                got.unpriced) == (saved, recorded, 2, missing)


def test_case_ids_that_read_the_same_are_refused():
    log = log_of([[("A", 0, 4), ("F", 4, 6)]])
    for ids, said in (([1, "1"], "written as text"), (["1", None], "no case")):
        log["case:concept:name"] = pd.Series(ids, dtype=object)
        with pytest.raises(ValueError, match=said):
            one(log, {"F": "A"}, [E.Faster("A", DAY)])


def test_every_way_to_complete_a_statement_stays_within_the_range():
    """Random cases with loops, overlaps, ties and missing starts; random
    changes; statements confirmed one step at a time. Each answer lies within
    the one before it, and the order of the rows changes nothing."""
    rng = random.Random(11)
    acts, narrowed = "ABCDEF", 0
    for _ in range(120):
        cases = []
        for _ in range(8):
            events, t = [], 0
            for _ in range(rng.randint(3, 8)):
                s = max(0, t + rng.choice([-3, -1, 0, 0, 1, 4]))
                t = s + rng.choice([0, 1, 2, 5])
                events.append((rng.choice(acts), s, t))
            cases.append(events)
        log = log_of(cases)
        log.loc[log.sample(frac=.04, random_state=rng.randrange(999)).index,
                "start_timestamp"] = pd.NaT
        here = sorted(set(log["concept:name"]))
        x, y = rng.choice(here), rng.choice(here)
        changes = rng.sample([E.Faster(x, 1.5 * DAY), E.AtMostTimes((y,)),
                              E.AtMostTimes((x, y), 1), E.Faster(y, share=.5),
                              ], rng.randint(1, 2))
        needs = {a: (rng.sample(acts, rng.randint(0, 2)),
                     rng.choice([None, None, None, 2, 6])) for a in acts}
        rows = [(a, n, d and 24 * d) for a, (n, d) in needs.items()]
        rng.shuffle(rows)
        before = None
        for k in range(len(rows) + 1):
            got = E.estimate_change(log, changes, target_s=4 * DAY,
                                    dependencies=deps(rows[:k]))
            now = got.cases
            assert (now["gain_least_s"] <= now["gain_most_s"]).all()
            if before is not None:
                assert (now["gain_least_s"]
                        >= before["gain_least_s"] - 1e-3).all()
                assert (now["gain_most_s"]
                        <= before["gain_most_s"] + 1e-3).all()
                both = ~(now["outcome"].isin(E.NOT_EVALUATED)
                         | before["outcome"].isin(E.NOT_EVALUATED))
                assert (now["crosses"] >= before["crosses"])[both].all()
                assert (now["may_cross"] <= before["may_cross"])[both].all()
                narrowed += (now["outcome"] != before["outcome"]).any()
            before = now
        mixed = log.sample(frac=1, random_state=3)
        again = E.estimate_change(mixed, changes, target_s=4 * DAY,
                                  dependencies=deps(rows)).cases
        if len(log.drop_duplicates(["case:concept:name", "concept:name",
                                    "time:timestamp"])) == len(log):
            assert again.loc[before.index, "gain_most_s"].tolist() == \
                pytest.approx(before["gain_most_s"].tolist(), abs=1e-3)
    assert narrowed > 50


def test_a_case_that_began_at_an_unknown_time_is_not_surely_on_time():
    """A ended on day 2 and nobody recorded when it began: the case lasted at
    least 5 days, and perhaps 7 or 17."""
    needs = {"B": "A", "F": "B"}
    rest = [("B", 2, 6), ("F", 6, 7)]
    faster = [E.Faster("B", 2 * DAY)]
    lost = [("A", None, 2), *rest]
    for target, before, late in ((4, 1, 0), (5, 0, 1), (2.5, 1, 0)):
        got, gain = one(lost, needs, faster, target)
        # The gain is known; whether the case was late, or no longer is, not.
        assert gain == (2, 2) and got.start_unknown == 1
        assert (got.late_before, got.maybe_late) == (before, late)
        assert got.becomes_on_time == (0, int(target > 2.5))
        assert got.outcomes == {
            E.BOUNDED if target > 2.5 else E.STILL_LATE: 1}
        assert not got.unconfirmed and not got.no_start
        # Unless the first record is what begins a case.
        said, _g = one(lost, needs, faster, target, starts_when_recorded=True)
        assert said.becomes_on_time == (int(target == 4),) * 2
        assert said.start_unknown == 0
    # As it is in a log without any start time.
    whole = E.estimate_change(log_of([lost], interval=False),
                              [E.CapWait("A", "B", 2 * DAY)],
                              dependencies=deps([("B", ["A"], None),
                                                 ("F", ["B"], None)]),
                              target_s=4 * DAY)
    assert whole.becomes_on_time == (1, 1) and whole.start_unknown == 0
    # How long A took is what removing it would save.
    got, _g = one(lost, needs, [E.AtMostTimes(("A",))], 4)
    assert got.outcomes == {E.UNREADABLE: 1} and got.evaluated == 0
    # A date counted from the start of the case is unknown with it.
    got, gain = one(lost, {"B": ("A", 9), "F": "B"}, faster)
    assert gain == (2, 2)
    assert not got.contradicted and not got.unconfirmed


def test_a_lost_first_start_stays_within_the_range():
    """Random cases whose first start is lost, against the same with a start
    put back."""
    rng = random.Random(7)
    acts, needs = "ABCF", {"A": "", "B": "A", "C": ("A", 3), "F": "BC"}
    seen = 0
    for _ in range(60):
        cut = rng.choice([[E.Faster("B", 1.5 * DAY)], [E.AtMostTimes(("B",))],
                          [E.AtMostTimes(("A",))], [E.CapWait("A", "C", DAY)],
                          [E.AtMostTimes(("A", "B"))]])
        known = {a: needs[a] for a in acts if rng.random() < .7}
        begins = -rng.choice([0, 1, 4, 20])
        b, c = 2 + rng.randint(0, 3), max(2, begins + 3) + rng.randint(0, 4)
        b2, c2 = b + rng.randint(0, 4), c + rng.randint(0, 3)
        f = max(b2, c2) + rng.randint(0, 2)
        rest = [("B", b, b2), ("C", c, c2), ("F", f, f + 1)]
        target = rng.randint(3, 14)
        lost, wide = one([("A", None, 2), *rest], known, cut, target)
        true, (low, high) = one([("A", begins, 2), *rest], needs, cut, target)
        assert low == high and true.evaluated
        if lost.evaluated:
            seen += 1
            assert wide[0] - 1e-6 <= low <= wide[1] + 1e-6
            least, most = lost.becomes_on_time
            assert least <= true.becomes_on_time[0] <= most
            assert lost.late_before <= true.late_before <= \
                lost.late_before + lost.maybe_late
    assert seen > 25


def test_steps_at_one_instant_that_need_each_other_have_no_order():
    a, x, y = ("A", 0, 4), ("X", 4, 4), ("Y", 4, 4)
    for rows in ([a, x, y], [a, y, x]):
        got, gain = one(rows, {"X": "AY", "Y": "X"}, [E.Faster("A", 2 * DAY)],
                        3)
        assert got.outcomes == {E.CIRCULAR: 1} and gain == (0, 0)
        assert got.circular == [(("X", "Y"), 1)] and not got.evaluated
        # It does not matter to a change that does not reach them.
        got, gain = one([*rows, ("Z", 5, 9)], {"X": "AY", "Y": "X"},
                        [E.Faster("Z", DAY)])
        assert got.evaluated and gain == (1, 1)
    rows = [("A", 0, 1), ("C", 3, 3), ("D", 3, 3)]
    gone = [E.AtMostTimes(("C",))]
    assert one(rows, {"A": "", "C": "D"}, gone)[1] == (0, 0)
    assert one(rows, {"A": "", "C": "D", "D": "C"}, gone)[0].circular
    # Rounds of a loop: B has its A from before, and comes first.
    for tied in ([("B", 3, 3), ("A", 3, 3)], [("A", 3, 3), ("B", 3, 3)]):
        got, gain = one([("A", 0, 2), *tied, ("F", 5, 6)],
                        {"A": "B", "B": "A", "F": "A"}, [E.Faster("A", DAY)])
        assert got.evaluated and gain == (1, 1), got
    # Both have what they need from before: either could be first.
    twice = [("A", 0, 1), ("B", 1, 2), ("A", 4, 4), ("B", 4, 4), ("F", 5, 6)]
    got, _g = one(twice, {"A": "B", "B": "A", "F": "AB"},
                  [E.Faster("B", DAY)])
    assert got.outcomes == {E.CIRCULAR: 1}


def test_a_cap_cuts_the_wait_observed_and_says_when_it_is_passed():
    """B keeps its date, so once A ends earlier the wait is 4, not 2."""
    both = [E.Faster("A", 2 * DAY), E.CapWait("A", "B", 2 * DAY)]
    events = [("A", 0, 4), ("B", 6, 7)]
    got, gain = one(events, {"A": "", "B": ""}, both)
    assert gain == (0, 0) and got.over_cap == 1
    got, gain = one(events, {"A": "", "B": "A"}, both)
    assert gain == (2, 2) and got.over_cap == 0


def test_random_removals_agree_with_a_schedule_built_again():
    """As for the faster steps: a removed step ends when it could have begun,
    and what follows keeps its delay after that."""
    rng = random.Random(5)
    needs = {"A": [], "B": ["A"], "C": ["A"], "D": ["B", "C"], "F": ["D"]}
    before, want = [], []
    for _ in range(150):
        work = {a: rng.uniform(.1, 5) for a in needs}
        wait = {a: rng.uniform(0, 3) * (a != "A") for a in needs}
        ends = []
        for gone in ("", "BD"):
            end, events = {}, []
            for a in needs:
                ready = max([end[x] for x in needs[a]] or [0])
                s = ready if a in gone else ready + wait[a]
                end[a] = s if a in gone else s + work[a]
                events.append((a, s, end[a]))
            ends.append(end["F"])
            if not gone:
                before.append(events)
        want.append(ends[0] - ends[1])
    got = E.estimate_change(log_of(before), [E.AtMostTimes(("B", "D"))],
                            dependencies=deps([(a, n, None) for a, n
                                               in needs.items()])).cases
    assert (got.loc[[f"c{i}" for i in range(150)], "gain_least_s"]
            / DAY).tolist() == pytest.approx(want, abs=1e-5)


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
