"""The improvement analyses as public names of ``pm4py_ucm`` (#383): hot
spots, waits, and what a change would do.

The answers below are worked out by hand, in the comments, on logs of two or
three cases. The analyses' own tests (``test_hotspots.py``,
``test_estimate.py``, ``test_proposals.py``) cover the harder cases; these
hold what a caller of the library sees: the names, their arguments, the
units, and that nothing needs Streamlit or the MCP SDK.
"""
from __future__ import annotations

import dataclasses
import inspect
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("pm4py")
import pandas as pd  # noqa: E402

import pm4py_ucm  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
T0 = pd.Timestamp("2026-01-05 00:00", tz="UTC")        # a Monday
H, DAY = 3600.0, 86400.0


def log_of(rows, *, interval=True):
    """``rows``: (case, activity, start, end, role, cost), times in hours."""
    df = pd.DataFrame([{
        "case:concept:name": case, "concept:name": act,
        "start_timestamp": T0 + pd.Timedelta(hours=s),
        "time:timestamp": T0 + pd.Timedelta(hours=e),
        "org:role": role, "cost": cost}
        for case, act, s, e, role, cost in rows])
    return df if interval else df.drop(columns="start_timestamp")


def small(**kw):
    """Case 1: A 0-1 h, waits 2 h, B 3-4 h, waits 1 h, B 5-7 h.
    Case 2: A 0-1 h, B 0.5-2 h (it overlaps A), waits 10 h, C 12-13 h.
    Role x does A and C, role y does B."""
    return log_of([
        ("1", "A", 0, 1, "x", 10), ("1", "B", 3, 4, "y", 1),
        ("1", "B", 5, 7, "y", 1),
        ("2", "A", 0, 1, "x", 10), ("2", "B", .5, 2, "y", 1),
        ("2", "C", 12, 13, "x", 5)], **kw)


def places(ranking):
    return {p.name: p for p in ranking.places}


# -- hot spots ---------------------------------------------------------------

def test_hot_spots_by_hand():
    got = pm4py_ucm.find_hotspots(small(), cost_columns=["cost"])
    assert isinstance(got, pm4py_ucm.Hotspots)
    assert (got.cases, got.events, got.clock, got.interval) == (
        2, 6, "wall", True)
    r = got.rankings
    assert all(isinstance(x, pm4py_ucm.HotspotRanking) and not x.missing
               for x in r.values())

    # Waits: A->B 2 h and 0 (the overlap), B->B 1 h, B->C 10 h: 13 h.
    waits = places(r["waiting_time"])
    assert r["waiting_time"].unit == "seconds"
    assert r["waiting_time"].total == pytest.approx(13 * H)
    assert [p.name for p in r["waiting_time"].places] == [
        ("B", "C"), ("A", "B"), ("B", "B")]
    assert waits["B", "C"].share == pytest.approx(10 / 13)
    ab = waits["A", "B"]
    assert (ab.value, ab.occurrences, ab.cases, ab.overlaps) == (
        pytest.approx(2 * H), 2, 2, 1)
    assert ab.median == pytest.approx(1 * H)        # of 2 h and 0

    # Work: A 1 + 1, B 1 + 2 + 1.5, C 1: 7.5 h.
    work = places(r["service_time"])
    assert r["service_time"].total == pytest.approx(7.5 * H)
    assert work["B",].value == pytest.approx(4.5 * H)
    assert work["B",].share == pytest.approx(0.6)
    assert work["B",].median == pytest.approx(1.5 * H)

    # Cost: A 20, B 3, C 5.
    assert r["cost"].unit == "cost"
    assert {n: p.value for n, p in places(r["cost"]).items()} == {
        ("A",): 20, ("B",): 3, ("C",): 5}
    assert places(r["cost"])["A",].share == pytest.approx(20 / 28)

    # Executions: A 2, B 3, C 1. B is done again once, in one of its two
    # cases; nothing else is repeated, so nothing else is listed.
    assert {n: p.value for n, p in places(r["volume"]).items()} == {
        ("A",): 2, ("B",): 3, ("C",): 1}
    again, = r["repetitions"].places
    assert (again.name, again.value, again.share, again.cases,
            again.repeating_cases) == (("B",), 1, 1.0, 2, 1)
    assert again.median is None                     # a count has none

    # Roles: x works 1 + 1 + 1 h, y 4.5 h. x hands to y after 2 h and 0, y
    # to x after 10 h; y to y is no hand-over.
    assert {n: p.value for n, p in places(r["performer_time"]).items()} == {
        ("x",): pytest.approx(3 * H), ("y",): pytest.approx(4.5 * H)}
    assert {n: p.value for n, p in places(r["handover_delay"]).items()} == {
        ("y", "x"): pytest.approx(10 * H), ("x", "y"): pytest.approx(2 * H)}


def test_what_the_log_cannot_give_is_missing_and_not_zero():
    got = pm4py_ucm.find_hotspots(
        small(interval=False).drop(columns="org:role"))
    r = got.rankings
    assert got.interval is False
    for measure in ("service_time", "cost", "handover_delay",
                    "performer_time"):
        assert r[measure].missing and not r[measure].places, measure
    # Without starts a wait runs to the next completion: A->B is 4 - 1 and
    # 2 - 1, B->B 7 - 4, B->C 13 - 2.
    assert {n: p.value / H for n, p in places(r["waiting_time"]).items()} \
        == pytest.approx({("A", "B"): 4, ("B", "B"): 3, ("B", "C"): 11})


def test_durations_follow_the_calendar():
    """Nine to five: of A->B's 2 h (01:00 to 03:00 on Monday), none is
    worked; B->C in case 2 runs 02:00 to 12:00, of which 09:00 to 12:00."""
    week = {"week": {str(d): [["09:00", "17:00"]] for d in range(5)}}
    got = pm4py_ucm.find_hotspots(small(), calendar=week)
    assert got.clock == "working"
    assert {n: p.value / H for n, p in places(
        got.rankings["waiting_time"]).items()} == pytest.approx(
        {("B", "C"): 3})


def test_where_late_cases_pass_the_deadline():
    # Six hours: case 1 (7 h) passes them while B is worked on (5 to 7 h),
    # case 2 (13 h) while it waits between B and C.
    got = pm4py_ucm.find_late_places(small(), 6 * H)
    assert isinstance(got, pm4py_ucm.LatePlaces)
    assert (got.finished, got.late, got.unfinished, got.unfinished_late) \
        == (2, 2, 0, 0)
    assert got.places == [(("B",), 1), (("B", "C"), 1)]
    # Only a case that ends with C is finished: case 1 is not.
    got = pm4py_ucm.find_late_places(small(), 6 * H, final_activities=["C"])
    assert (got.finished, got.late, got.unfinished, got.unfinished_late) \
        == (1, 1, 1, 1)
    assert got.places == [(("B", "C"), 1)]


# -- waits -------------------------------------------------------------------

def test_a_wait_by_hand():
    got = pm4py_ucm.explain_waiting(small(), "A", "B")
    assert isinstance(got, pm4py_ucm.WaitingExplanation)
    # 2 h, and an overlap that counts as 0.
    assert (got.occurrences, got.waits, got.cases, got.overlaps) == (
        2, 2, 2, 1)
    assert got.total_s == pytest.approx(2 * H)
    assert got.median_s == pytest.approx(1 * H)
    assert got.p90_s == pytest.approx(1.8 * H)
    assert got.interval is True
    # Two cases are far too few: every reason is left open, none refused.
    assert [r.name for r in got.reasons] == [
        "calendar", "batches", "capacity", "performer", "case_attributes"]
    assert {r.verdict for r in got.reasons} == {"cannot_be_judged"}
    assert got.to_ask
    with pytest.raises(ValueError, match="never comes right after"):
        pm4py_ucm.explain_waiting(small(), "C", "A")


# -- what a change would do --------------------------------------------------

def claims(interval=True):
    """Three claims, each verified (day 0 to 6) and authorized (from day 0)
    in parallel, then funded at once. The authorization ends on day 4, 5
    and 8."""
    rows = []
    for case, a in (("c0", 4), ("c1", 5), ("c2", 8)):
        fund = 24 * max(6, a)
        rows += [(case, "Verify", 0, 24 * 6, "x", 10),
                 (case, "Authorize", 0, 24 * a, "y", 10),
                 (case, "Fund", fund, fund, "x", 10)]
    return log_of(rows, interval=interval)


STATED = pm4py_ucm.Dependencies(
    {"Fund": pm4py_ucm.Needs(("Verify", "Authorize")),
     "Verify": pm4py_ucm.Needs(), "Authorize": pm4py_ucm.Needs()},
    confirmed_by="process owner")
QUICK_CHECK = pm4py_ucm.Faster("Verify", 2 * DAY)
QUICK_APPROVAL = pm4py_ucm.Faster("Authorize", 2 * DAY)


def test_two_parallel_steps_by_hand():
    """Verify ends on day 4 instead of 6. Fund waits for both, so it moves
    to day 4, to day 5 (the authorization holds it) and not at all."""
    got = pm4py_ucm.estimate_change(
        claims(), [QUICK_CHECK], dependencies=STATED, target_s=5 * DAY)
    assert isinstance(got, pm4py_ucm.Estimate)
    assert got.evaluated == 3 and got.late_before == 3
    assert got.saved_s == pytest.approx(6 * DAY)        # 2 days, 3 times
    assert got.gain_s == pytest.approx((3 * DAY, 3 * DAY))   # 2 + 1 + 0
    assert got.becomes_on_time == (2, 2)
    assert got.outcomes == {"becomes_on_time": 2, "no_gain": 1}
    assert got.held == [("Fund", "Authorize", 2)]
    assert got.median_before_s == pytest.approx(6 * DAY)     # 6, 6, 8
    assert got.median_after_s == pytest.approx((5 * DAY, 5 * DAY))  # 4, 5, 8
    assert not got.unconfirmed and not got.contradicted
    assert got.cases.loc["c1", "gain_least_s"] == pytest.approx(1 * DAY)
    assert got.cases.loc["c2", "held_by"] == "Authorize"


def test_what_nobody_confirmed_gives_a_range():
    """Without a word on what Fund waits for, it may wait for nothing (and
    stay) or for Verify alone (and follow it to day 4). The case still ends
    with its authorization: on day 4, 5 and 8, so at most 2, 1 and 0 days
    are gained. The last is known; the two others are a range."""
    got = pm4py_ucm.estimate_change(claims(), [QUICK_CHECK],
                                    target_s=5 * DAY)
    assert got.gain_s == pytest.approx((0, 3 * DAY))
    assert got.outcomes == {"bounded": 2, "no_gain": 1}
    assert got.becomes_on_time == (0, 2)
    assert dict(got.unconfirmed) == {"Fund": 2}
    # Proposals that nobody signed are not used either.
    unsigned = pm4py_ucm.Dependencies(STATED.needs)
    again = pm4py_ucm.estimate_change(
        claims(), [QUICK_CHECK], dependencies=unsigned, target_s=5 * DAY)
    assert again.gain_s == got.gain_s


def test_a_step_removed_and_its_cost():
    """Without Authorize, Fund waits for Verify alone: day 6, 6 and 6."""
    got = pm4py_ucm.estimate_change(
        claims(), [pm4py_ucm.AtMostTimes(("Authorize",))],
        dependencies=STATED, cost_columns=["cost"])
    assert (got.removed, got.unpriced, got.cost_saved) == (3, 0, 30.0)
    assert got.gain_s == pytest.approx((2 * DAY, 2 * DAY))   # c2: 8 to 6
    assert got.outcomes == {"gains": 1, "no_gain": 2}
    # Without a cost column the saving is unknown, not nothing.
    got = pm4py_ucm.estimate_change(
        claims(), [pm4py_ucm.AtMostTimes(("Authorize",))],
        dependencies=STATED)
    assert (got.removed, got.unpriced, got.cost_saved) == (3, 3, None)


def test_a_capped_wait_on_completions_only():
    """One timestamp each, so the time from A (1 h) to B (4 h in case 1, 2 h
    in case 2) holds B's work. It is cut to one hour: in case 1, B ends at
    2 h, two hours earlier; case 2 is within the hour already. B waits for A
    and for the B before it, so the second B of case 1 keeps its three hours
    after the first, and ends at 5 h instead of 7 h."""
    log = small(interval=False)
    with pytest.raises(ValueError, match="no start times"):
        pm4py_ucm.estimate_change(log, [pm4py_ucm.Faster("A", H)])
    got = pm4py_ucm.estimate_change(
        log, [pm4py_ucm.CapWait("A", "B", 1 * H)],
        dependencies=pm4py_ucm.Dependencies(
            {"A": pm4py_ucm.Needs(), "B": pm4py_ucm.Needs(("A", "B")),
             "C": pm4py_ucm.Needs(("B",))}, "analyst"))
    assert got.interval is False
    assert got.saved_s == pytest.approx(2 * H)
    assert got.gain_s == pytest.approx((2 * H, 2 * H))
    assert got.outcomes == {"gains": 1, "no_gain": 1}
    assert not got.contradicted and not got.unconfirmed
    # Said to wait for A alone, the second B stays where it was, and so does
    # the end of the case.
    got = pm4py_ucm.estimate_change(
        log, [pm4py_ucm.CapWait("A", "B", 1 * H)],
        dependencies=pm4py_ucm.Dependencies(
            {"A": pm4py_ucm.Needs(), "B": pm4py_ucm.Needs(("A",)),
             "C": pm4py_ucm.Needs(("B",))}, "analyst"))
    assert got.gain_s == (0, 0)
    assert got.held == [("the end of the case", "B", 1)]


def test_two_proposals_side_by_side():
    """The quick check brings c0 and c1 on time and gains 2 + 1 days. The
    quick approval moves Fund in c2 only, from day 8 to 6: still late.
    Together: day 4, 4 and 6."""
    check = pm4py_ucm.Proposal("quick check", (QUICK_CHECK,))
    approval = pm4py_ucm.Proposal("quick approval", (QUICK_APPROVAL,))
    got = pm4py_ucm.compare_changes(
        claims(), [check, approval], dependencies=STATED, target_s=5 * DAY)
    assert isinstance(got, pm4py_ucm.ChangeComparison)
    assert (got.cases, got.shared, got.late_before) == (3, 3, 3)
    assert got.excess_before_s == pytest.approx(5 * DAY)     # 1 + 1 + 3
    assert (got.measure, got.observed.ahead, got.observed.tied) == (
        "on_time", "quick check", False)
    by = {o.name: o for o in got.observed.outcomes}
    assert list(by) == ["quick check", "quick approval", "all together"]
    assert [o.becomes_on_time for o in by.values()] == [
        (2, 2), (0, 0), (2, 2)]
    assert [o.gain_s[0] / DAY for o in by.values()] == pytest.approx(
        [3, 2, 6])
    assert [o.excess_after_s[0] / DAY for o in by.values()] == pytest.approx(
        [3, 3, 1])                  # 0 + 0 + 3; 1 + 1 + 1; 0 + 0 + 1
    assert [(o.untouched, o.held) for o in by.values()] == [
        (0, 1), (0, 2), (0, 0)]
    assert set(got.estimates) == set(by)
    with pytest.raises(ValueError, match="at least two"):
        pm4py_ucm.compare_changes(claims(), [check])


def test_candidates_from_a_tree_are_not_confirmed():
    from pm4py.objects.process_tree.utils.generic import parse
    tree = parse("->( +( 'Verify', 'Authorize' ), 'Fund' )")
    proposed = pm4py_ucm.propose_dependencies(tree)
    assert proposed == {"Verify": (), "Authorize": (),
                        "Fund": ("Verify", "Authorize")}
    # They become dependencies when someone who knows the process says so.
    stated = pm4py_ucm.Dependencies(
        {a: pm4py_ucm.Needs(b) for a, b in proposed.items()},
        confirmed_by="process owner")
    assert stated == pm4py_ucm.Dependencies.from_dict(stated.to_dict())
    got = pm4py_ucm.estimate_change(claims(), [QUICK_CHECK],
                                    dependencies=stated)
    assert got.gain_s == pytest.approx((3 * DAY, 3 * DAY))


# -- what a review of e840549 found ------------------------------------------

def timed(*intervals, case="1"):
    """``intervals``: (activity, start, end), in seconds."""
    return pd.DataFrame([
        {"case:concept:name": case, "concept:name": activity,
         "start_timestamp": T0 + pd.Timedelta(seconds=begin),
         "time:timestamp": T0 + pd.Timedelta(seconds=end)}
        for activity, begin, end in intervals])


def test_an_event_log_is_read_and_left_as_it_was():
    """PM4Py's own conversion writes the attributes of the trace into each
    event, over an attribute of the event that has the same name."""
    from pm4py.objects.log.obj import Event, EventLog, Trace
    event = Event({"concept:name": "A", "time:timestamp": T0.to_pydatetime(),
                   "case:district": "of the event"})
    trace = Trace([event], attributes={"concept:name": "1",
                                       "district": "of the trace"})
    log = EventLog([trace])
    before, attributes = dict(event), dict(trace.attributes)
    assert pm4py_ucm.find_hotspots(log).events == 1
    assert pm4py_ucm.find_late_places(log, 1).finished == 1
    with pytest.raises(ValueError):
        pm4py_ucm.explain_waiting(log, "A", "B")
    assert pm4py_ucm.estimate_change(
        log, [pm4py_ucm.AtMostTimes(("A",), 1)]).evaluated == 1
    assert dict(log[0][0]) == before and log[0][0] is event
    assert dict(log[0].attributes) == attributes
    # The table is the one PM4Py makes: the value of the trace is the case's.
    from pm4py_ucm.util.frames import as_dataframe
    table = as_dataframe(log)
    assert table["case:district"].tolist() == ["of the trace"]
    assert table["case:concept:name"].tolist() == ["1"]


def test_a_need_that_a_case_did_not_perform_is_ignored():
    """A (0 to 4 s), then B twice (6 to 7, 9 to 10). A takes 2 s less. B
    waits for the B before it, so the first B waits for nothing and stays:
    no gain. That X, which this case never performs, is among B's needs
    changes nothing."""
    log = pd.concat([timed(("A", 0, 4), ("B", 6, 7), ("B", 9, 10)),
                     timed(("X", 0, 1), case="2")], ignore_index=True)

    def estimate(needs):
        return pm4py_ucm.estimate_change(
            log, [pm4py_ucm.Faster("A", 2)],
            dependencies=pm4py_ucm.Dependencies(
                {"A": pm4py_ucm.Needs(), "B": pm4py_ucm.Needs(needs)},
                "owner"))
    for needs in (("B",), ("B", "X"), ("X",)):
        got = estimate(needs)
        assert got.gain_s == (0, 0) and not got.unconfirmed, needs
    # One that the case does perform still counts: B follows A.
    assert estimate(("A", "B", "X")).gain_s == (2, 2)


def test_work_under_way_at_the_deadline_is_where_the_case_is():
    """A from 0 to 1 s, B from 8 to 9, and C all along, from 0 to 12. After
    5 s the case is in C, not waiting between A and B."""
    log = timed(("A", 0, 1), ("B", 8, 9), ("C", 0, 12))
    assert pm4py_ucm.find_late_places(log, 5).places == [(("C",), 1)]
    # Two under way: the one begun first. D began at 2 s, C at 0.
    log = timed(("A", 0, 1), ("D", 2, 9), ("C", 0, 12))
    assert pm4py_ucm.find_late_places(log, 5).places == [(("C",), 1)]
    # Nothing under way: between the last step ended and the next to begin.
    log = timed(("A", 0, 1), ("B", 8, 9), ("C", 0, 3))
    assert pm4py_ucm.find_late_places(log, 5).places == [(("C", "B"), 1)]


def test_a_hand_over_that_cannot_be_timed_is_missing_and_not_zero():
    log = timed(("A", 0, 1), ("B", 1, 4))
    log["org:role"] = ["x", "y"]

    def handover():
        return pm4py_ucm.find_hotspots(log).rankings["handover_delay"]
    # B starts as A ends: a delay of 0, which was measured.
    assert handover().total == 0 and not handover().missing
    log.loc[1, "start_timestamp"] = pd.NaT
    assert handover().missing and not handover().places


def test_no_shared_case_is_no_tie():
    """The case must end with B. Removing B leaves it without its end, so no
    case is evaluated in both proposals: nothing is equal, and nothing is
    ahead."""
    log = timed(("A", 0, 4), ("B", 6, 7))
    got = pm4py_ucm.compare_changes(log, [
        pm4py_ucm.Proposal("faster A", (pm4py_ucm.Faster("A", 1),)),
        pm4py_ucm.Proposal("no B", (pm4py_ucm.AtMostTimes(("B",)),)),
    ], final_activities=("B",))
    assert got.shared == 0
    assert not got.observed.ahead and not got.observed.tied
    # With a case in both, equal and exact figures are a tie.
    got = pm4py_ucm.compare_changes(log, [
        pm4py_ucm.Proposal("faster A", (pm4py_ucm.Faster("A", 1),)),
        pm4py_ucm.Proposal("faster A too", (pm4py_ucm.Faster("A", 1),)),
    ], dependencies=pm4py_ucm.Dependencies(
        {"A": pm4py_ucm.Needs(), "B": pm4py_ucm.Needs(("A",))}, "owner"))
    assert got.shared == 1 and got.observed.tied


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_a_number_that_is_missing_is_refused(bad):
    log = timed(("A", 0, 4), ("B", 6, 7))
    for change in (pm4py_ucm.Faster("B", seconds=bad),
                   pm4py_ucm.Faster("B", share=bad),
                   pm4py_ucm.CapWait("A", "B", bad)):
        with pytest.raises(ValueError, match="number"):
            pm4py_ucm.estimate_change(log, [change])
    ok = [pm4py_ucm.Faster("B", 1)]
    with pytest.raises(ValueError, match="number"):
        pm4py_ucm.estimate_change(log, ok, target_s=bad)
    with pytest.raises(ValueError, match="number"):
        pm4py_ucm.estimate_change(log, ok, dependencies=pm4py_ucm.Dependencies(
            {"B": pm4py_ucm.Needs(("A",), not_before_s=bad)}, "owner"))
    with pytest.raises(ValueError, match="number"):
        pm4py_ucm.find_late_places(log, bad)
    with pytest.raises(ValueError, match="number"):
        pm4py_ucm.compare_changes(log, [
            pm4py_ucm.Proposal("a", tuple(ok)),
            pm4py_ucm.Proposal("b", (pm4py_ucm.Faster("A", 1),))],
            target_s=bad)


def test_a_blank_confirmation_confirms_nothing():
    """B follows A at once. With A 2 s shorter, B gains 2 s if it waits for
    A, and nothing otherwise. A role made of spaces is no role, whether the
    statement is built here or read back from a project."""
    log = timed(("A", 0, 4), ("B", 4, 5))
    deps = pm4py_ucm.Dependencies(
        {"A": pm4py_ucm.Needs(), "B": pm4py_ucm.Needs(("A",))}, "   ")
    assert deps.confirmed_by == ""

    def gain(dependencies):
        return pm4py_ucm.estimate_change(
            log, [pm4py_ucm.Faster("A", 2)], dependencies=dependencies).gain_s
    assert gain(deps) == (0, 2)
    assert gain(pm4py_ucm.Dependencies.from_dict(deps.to_dict())) == (0, 2)
    assert gain(pm4py_ucm.Dependencies(deps.needs, " owner ")) == (2, 2)


# -- the surface -------------------------------------------------------------

def test_an_event_log_of_pm4py_is_accepted():
    import pm4py
    df = small()
    log = pm4py.convert_to_event_log(df)
    a = pm4py_ucm.find_hotspots(df, cost_columns=["cost"])
    b = pm4py_ucm.find_hotspots(log, cost_columns=["cost"])
    assert {m: r.total for m, r in a.rankings.items()} == pytest.approx(
        {m: r.total for m, r in b.rankings.items()})
    assert pm4py_ucm.find_late_places(log, 6 * H).late == 2
    assert pm4py_ucm.explain_waiting(log, "B", "C").total_s == \
        pytest.approx(10 * H)
    assert pm4py_ucm.estimate_change(
        pm4py.convert_to_event_log(claims()), [QUICK_CHECK],
        dependencies=STATED).gain_s == pytest.approx((3 * DAY, 3 * DAY))


#: What a caller writes. A change here is a change of the public API: accept
#: it on purpose, with a line in the changelog.
SIGNATURES = {
    "find_hotspots":
        "(log_df, *, ucm=None, tree=None, cost_columns=None, "
        "resource_attribute='org:role', calendar=None, traversal=None, "
        "case_id_col='case:concept:name')",
    "find_late_places":
        "(log_df, target_s, *, final_activities=(), calendar=None, "
        "case_id_col='case:concept:name')",
    "explain_waiting":
        "(log_df, source, target, *, calendar=None, "
        "performer_attributes=('org:resource', 'org:role'), "
        "case_id_col='case:concept:name')",
    "estimate_change":
        "(log_df, changes, *, dependencies=None, target_s=None, "
        "final_activities=(), starts_when_recorded=False, "
        "cost_columns=None, calendar=None, "
        "case_id_col='case:concept:name')",
    "compare_changes":
        "(log_df, proposals, *, dependencies=None, proposed=None, "
        "target_s=None, final_activities=(), starts_when_recorded=False, "
        "together=True, cost_columns=None, calendar=None, "
        "case_id_col='case:concept:name')",
    "propose_dependencies": "(tree)",
}

FIELDS = {
    "CapWait": "source target seconds",
    "Faster": "activity seconds share",
    "AtMostTimes": "activities times",
    "Needs": "activities not_before_s",
    "Dependencies": "needs confirmed_by",
    "Proposal": "name changes",
    "Hotspots": "cases events clock interval rankings",
    "LatePlaces": "finished late unfinished unfinished_late places",
    "WaitingExplanation":
        "source target occurrences waits cases median_s p90_s total_s "
        "interval reasons to_ask overlaps",
    "Estimate":
        "cases outcomes untouched evaluated saved_s gain_s median_before_s "
        "median_after_s late_before becomes_on_time held unconfirmed "
        "no_start contradicted removed unpriced cost_saved cost_recorded "
        "saved_assumed interval start_unknown maybe_late circular over_cap",
    "ChangeComparison":
        "cases shared late_before excess_before_s median_before_s measure "
        "observed supposed decides unconfirmed start_unknown estimates",
    "HotspotRanking": "measure places total missing",
    "HotspotPlace":
        "name value share occurrences cases median p90 overlaps elements "
        "repeating_cases",
    "WaitingReason": "name verdict finding figures",
    "ProposalChoice": "outcomes ahead tied",
    "ProposalOutcome":
        "name gain_s becomes_on_time excess_after_s median_after_s "
        "untouched held ranged removed unpriced cost_saved",
}


def test_the_names_and_their_arguments_are_those_accepted():
    # With those of test_improvement_api_more.py, they are all of them.
    assert set(SIGNATURES) | set(FIELDS) <= pm4py_ucm.EXPERIMENTAL
    assert pm4py_ucm.EXPERIMENTAL <= set(pm4py_ucm.__all__)
    for name, wanted in SIGNATURES.items():
        got = inspect.signature(getattr(pm4py_ucm, name))
        parts, star = [], False
        for p in got.parameters.values():
            if p.kind is p.KEYWORD_ONLY and not star:
                parts.append("*")
                star = True
            parts.append(p.name if p.default is p.empty
                         else f"{p.name}={p.default!r}")
        shown = "(" + ", ".join(parts) + ")"
        assert shown == wanted, name
    for name, wanted in FIELDS.items():
        got = [f.name for f in dataclasses.fields(getattr(pm4py_ucm, name))]
        assert got == wanted.split(), name


def test_every_experimental_name_says_so_or_is_a_type():
    for name in SIGNATURES:
        doc = inspect.getdoc(getattr(pm4py_ucm, name))
        assert "Experimental" in doc and "EXPERIMENTAL" in doc, name
    for name in FIELDS:
        assert inspect.getdoc(getattr(pm4py_ucm, name)), name


def test_nothing_here_needs_streamlit_or_the_mcp_sdk():
    """The analyses run where neither is installed: importing either fails
    in this process, as it would there."""
    code = f"""
import sys
class Absent:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("streamlit", "mcp"):
            raise ImportError(name + " is not installed here")
sys.meta_path.insert(0, Absent())
sys.path.insert(0, {str(ROOT)!r})
import pm4py_ucm
from tests.test_improvement_api import (
    DAY, H, QUICK_CHECK, STATED, claims, small)
assert pm4py_ucm.find_hotspots(small(), cost_columns=["cost"]).cases == 2
assert pm4py_ucm.find_late_places(small(), 6 * H).late == 2
assert pm4py_ucm.explain_waiting(small(), "B", "C").waits == 1
assert pm4py_ucm.estimate_change(
    claims(), [QUICK_CHECK], dependencies=STATED).evaluated == 3
assert pm4py_ucm.compare_changes(claims(), [
    pm4py_ucm.Proposal("a", (QUICK_CHECK,)),
    pm4py_ucm.Proposal("b", (pm4py_ucm.CapWait("Verify", "Fund", 0.0),)),
    ], dependencies=STATED).shared == 3
loaded = [m for m in sys.modules if m.split(".")[0] in ("streamlit", "mcp")]
assert not loaded, loaded
print("ok")
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr
