"""The other improvement analyses as public names of ``pm4py_ucm`` (#383):
groups of cases, periods, workload, automation, a changed model, and the
picture of a change.

As in ``test_improvement_api.py``, the answers are worked out by hand in the
comments, on logs of a few cases; the analyses' own tests (``test_cohorts.py``,
``test_periods.py``, ``test_improve_screens.py``, ``test_redesign.py``,
``test_change_picture.py``) cover the verdicts, which need more cases than a
hand can follow.
"""
from __future__ import annotations

import dataclasses
import inspect
import subprocess
import sys
import typing

import pytest

pytest.importorskip("pm4py")
import pandas as pd  # noqa: E402
import pm4py.objects.log.obj  # noqa: E402
from pm4py.objects.process_tree.utils.generic import parse  # noqa: E402

import pm4py_ucm  # noqa: E402
from tests.test_improvement_api import (  # noqa: E402
    DAY, H, QUICK_CHECK, ROOT, STATED, T0, claims)


# -- two groups of cases ------------------------------------------------------

def kinds():
    """One timestamp each, times in hours, a cost of 1 per event in a1, a2
    and n1, and of 3 in b1, b2 and b3:

    ====  ====  ===============  ========  ====
    case  kind  events           duration  cost
    ====  ====  ===============  ========  ====
    a1    x     A 0, B 2         2 h       2
    a2    y     A 0, B 4         4 h       2
    b1    x     A 0, C 3, B 6    6 h       9
    b2    y     A 0, C 5, B 10   10 h      9
    b3    y     A 0, C 1, B 8    8 h       9
    n1    none  A 0, B 1         1 h       2
    ====  ====  ===============  ========  ====
    """
    cases = [("a1", "x", 1, [("A", 0), ("B", 2)]),
             ("a2", "y", 1, [("A", 0), ("B", 4)]),
             ("b1", "x", 3, [("A", 0), ("C", 3), ("B", 6)]),
             ("b2", "y", 3, [("A", 0), ("C", 5), ("B", 10)]),
             ("b3", "y", 3, [("A", 0), ("C", 1), ("B", 8)]),
             ("n1", None, 1, [("A", 0), ("B", 1)])]
    return pd.DataFrame([
        {"case:concept:name": case, "concept:name": act,
         "time:timestamp": T0 + pd.Timedelta(hours=h), "case:kind": kind,
         "cost": cost}
        for case, kind, cost, events in cases for act, h in events])


def test_the_cases_of_a_group_are_chosen_by_what_they_did_or_are():
    log = kinds()
    assert pm4py_ucm.cases_with(log, "C") == ["b1", "b2", "b3"]
    assert pm4py_ucm.cases_with(log, "A", times=2) == []
    values = pm4py_ucm.case_values(log, "kind")
    assert pm4py_ucm.cases_by_value(values) == {
        "x": ["a1", "b1"], "y": ["a2", "b2", "b3"]}
    # No value is no group, not a group called "nan".
    assert pm4py_ucm.cases_without_value(values) == ["n1"]
    with pytest.raises(ValueError):
        pm4py_ucm.case_values(log, "colour")


def test_two_groups_by_hand():
    log = kinds()
    with_c = pm4py_ucm.cases_with(log, "C")
    got = pm4py_ucm.compare_cohorts(log, ["a1", "a2"], with_c, by="kind",
                                    cost_columns=["cost"])
    assert isinstance(got, pm4py_ucm.CohortComparison)
    a, b = got.overall.a, got.overall.b
    assert isinstance(a, pm4py_ucm.CohortSide)
    # Medians: of 2 and 4 h; of 6, 10 and 8 h. n1 is in neither group.
    assert (a.cases, a.measured, a.median_s) == (2, 2, 3 * H)
    assert (b.cases, b.measured, b.median_s) == (3, 3, 8 * H)
    assert got.overall.b_minus_a_s == 5 * H and got.overall.direction == 1
    assert (a.cost_per_case, b.cost_per_case) == (2, 9)
    assert got.overall.b_minus_a_cost == 7
    # Within each kind, the most cases first: y (4 h against 10 and 8), then
    # x (2 h against 6).
    assert [(g.value, g.a.median_s / H, g.b.median_s / H, g.b_minus_a_s / H)
            for g in got.within] == [("y", 4, 9, 5), ("x", 2, 6, 4)]
    assert (got.by, got.without_value) == ("kind", 0)
    # One or two cases a side: the gap is there to read, and is not judged.
    assert not got.overall.comparable and got.verdict == "cannot_be_judged"
    # Without an attribute, the two groups only; without a cost, no cost.
    plain = pm4py_ucm.compare_cohorts(log, ["a1", "a2"], with_c)
    assert (plain.by, plain.within, plain.verdict) == ("", [], "")
    assert plain.overall.a.cost_per_case is None
    assert plain.overall.b_minus_a_cost is None
    with pytest.raises(ValueError, match="share 1 cases"):
        pm4py_ucm.compare_cohorts(log, ["a1", "b1"], with_c)


# -- before and after a date --------------------------------------------------

def test_two_periods_by_hand():
    """Cases p1 and p2 start on day 0 and 1 and last 2 and 4 days; q1 and q2
    start on day 10 and 11 and last 1 day. The change is on day 7."""
    log = pd.DataFrame([
        {"case:concept:name": case, "concept:name": act,
         "time:timestamp": T0 + pd.Timedelta(days=day)}
        for case, start, lasts in (("p1", 0, 2), ("p2", 1, 4), ("q1", 10, 1),
                                   ("q2", 11, 1))
        for act, day in (("A", start), ("B", start + lasts))])
    got = pm4py_ucm.compare_periods(
        log, T0 + pd.Timedelta(days=7), target_s=2.5 * DAY,
        final_activities=["B"])
    assert isinstance(got, pm4py_ucm.PeriodComparison)
    before, after = got.before, got.after
    assert isinstance(before, pm4py_ucm.PeriodSummary)
    assert (before.cases, before.finished, before.open) == (2, 2, 0)
    assert (after.cases, after.finished, after.open) == (2, 2, 0)
    assert before.median_s == 3 * DAY and after.median_s == 1 * DAY
    # Within two days and a half: one of the two before, both after.
    assert (before.within_target, after.within_target) == (0.5, 1.0)
    # No case started before the change was still open at it.
    assert got.across == 0 and got.interval is False
    # The time from A to B: 3 days at the median, then 1; all perform both.
    wait = next(s for s in got.steps if s.kind == "wait")
    assert isinstance(wait, pm4py_ucm.PeriodStepChange)
    assert (wait.name, wait.n, wait.before, wait.after) == (
        ("A", "B"), (2, 2), 3 * DAY, 1 * DAY)
    assert {(s.name, s.before, s.after) for s in got.steps
            if s.kind == "share"} == {(("A",), 1.0, 1.0), (("B",), 1.0, 1.0)}
    # Two cases a side show a difference and establish none.
    assert got.verdict == "cannot_be_judged" and got.p is None
    assert {s.verdict for s in got.steps} == {"cannot_be_judged"}
    with pytest.raises(ValueError, match="no case"):
        pm4py_ucm.compare_periods(log, T0 - pd.Timedelta(days=1))
    with pytest.raises(ValueError, match="number"):
        pm4py_ucm.compare_periods(log, T0 + pd.Timedelta(days=7),
                                  target_s=float("nan"))


# -- work over time -----------------------------------------------------------

def test_work_arriving_waiting_and_done_by_hand():
    """Three cases. In each, role x does A on day 0 (12:00 to 13:00), and
    role y does B, for two hours from 12:00, on day 1, 2 and 2. So y's work
    arrives on day 0, three pieces; one starts on day 1, two on day 2."""
    log = pd.DataFrame([
        {"case:concept:name": f"c{i}", "concept:name": act, "org:role": role,
         "start_timestamp": T0 + pd.Timedelta(days=day, hours=12),
         "time:timestamp": T0 + pd.Timedelta(days=day, hours=12 + hours)}
        for i, b_day in enumerate((1, 2, 2))
        for act, role, day, hours in (("A", "x", 0, 1), ("B", "y", b_day, 2))])
    got = pm4py_ucm.analyse_workload(log, every="day")
    assert isinstance(got, pm4py_ucm.Workload)
    assert (got.every, got.attribute, got.interval, got.without_value) == (
        "day", "org:role", True, 0)
    # The most work waiting at its peak first.
    assert [x.name for x in got.loads] == ["y", "x"]
    y = got.loads[0]
    assert isinstance(y, pm4py_ucm.WorkloadSeries) and y.events == 3
    assert all(isinstance(s, pm4py_ucm.WorkloadPeriod) for s in y.slices)
    assert [s.arrived for s in y.slices] == [3, 0, 0]
    assert [s.started for s in y.slices] == [0, 1, 2]
    assert [s.ended for s in y.slices] == [0, 1, 2]
    assert [s.waiting for s in y.slices] == [3, 2, 0]        # at day's end
    assert [s.in_progress for s in y.slices] == [0, 0, 0]
    assert [s.work_s for s in y.slices] == [0, 2 * H, 4 * H]
    # B waits from 13:00 on day 0 to 12:00 on day 1, 2 and 2.
    assert y.median_wait_s == 47 * H
    assert y.peak == y.slices[0]
    assert pm4py_ucm.busiest_periods(y, 2) == y.slices[:2]
    # Three days are too few to tell a trend.
    assert y.trend == "cannot_be_judged"
    # By activity, and a column that is not there.
    assert [x.name for x in pm4py_ucm.analyse_workload(
        log, by=None, every="day").loads] == ["B", "A"]
    with pytest.raises(ValueError, match="no values"):
        pm4py_ucm.analyse_workload(log, by="org:team")


# -- automation ---------------------------------------------------------------

def office(interval=True):
    """Thirty cases, one a day: *Copy* takes 1800 s and costs 2, then *Stamp*
    takes 1 s and costs 0.5. In the first two, *Rare* follows for 60 s."""
    rows = []
    for i in range(30):
        day = T0 + pd.Timedelta(days=i)
        steps = [("Copy", 0, 1800, f"r{i % 2}", 2.0),
                 ("Stamp", 3600, 1, "r0", 0.5)]
        if i < 2:
            steps.append(("Rare", 7200, 60, "r0", 1.0))
        rows += [{"case:concept:name": f"c{i}", "concept:name": act,
                  "start_timestamp": day + pd.Timedelta(seconds=at),
                  "time:timestamp": day + pd.Timedelta(seconds=at + lasts),
                  "org:resource": who, "cost": cost}
                 for act, at, lasts, who, cost in steps]
    log = pd.DataFrame(rows)
    return log if interval else log.drop(columns="start_timestamp")


def test_the_traits_of_an_activity_by_hand():
    got = pm4py_ucm.screen_automation(office(), cost_columns=["cost"])
    assert isinstance(got, pm4py_ucm.AutomationScreening)
    # 30 x 1800 + 30 x 1 + 2 x 60 seconds of recorded work.
    assert (got.cases, got.work_s, got.rare) == (30, 54150, ["Rare"])
    copy, stamp = got.candidates                    # the most work first
    assert isinstance(copy, pm4py_ucm.AutomationCandidate)
    assert (copy.activity, copy.executions, copy.cases, copy.total_s,
            copy.median_s, copy.performers, copy.cost, copy.instant) == (
        "Copy", 30, 30, 54000, 1800, 2, 60, False)
    assert copy.share_of_work == pytest.approx(54000 / 54150)
    traits = {t.name: t for t in copy.traits}
    assert all(isinstance(t, pm4py_ucm.AutomationTrait) for t in copy.traits)
    assert list(traits) == ["volume", "effort", "regularity", "repetition",
                            "next_step"]
    # In every case, most of the work, always as long, never done again,
    # always followed by the same step.
    assert {t.verdict for t in copy.traits} == {"for"}
    assert (traits["volume"].value, traits["regularity"].value,
            traits["repetition"].value, traits["next_step"].value) == (
        1, 0, 0, 1)
    assert copy.count("for") == 5 and not hasattr(copy, "score")
    # A second of work: frequent and regular, and nothing to gain.
    assert (stamp.total_s, stamp.median_s, stamp.cost, stamp.instant) == (
        30, 1, 15, True)
    assert {t.name: t.verdict for t in stamp.traits}["effort"] == "against"


def test_without_start_times_the_work_is_unknown_and_not_nothing():
    got = pm4py_ucm.screen_automation(office(interval=False))
    assert got.work_s is None
    for c in got.candidates:
        assert (c.total_s, c.median_s, c.share_of_work, c.cost) == (
            None, None, None, None)
        verdicts = {t.name: t.verdict for t in c.traits}
        assert verdicts["effort"] == verdicts["regularity"] == \
            "cannot_be_judged"
        assert verdicts["volume"] == "for"


# -- a changed model ----------------------------------------------------------

def model(tree):
    from pm4py.objects.process_tree.utils.generic import parse
    return pm4py_ucm.convert_to_ucm(parse(tree))


def test_the_routes_of_a_changed_model():
    """File, then Check and Assess in parallel, then Approve or Reject, then
    Close. In the changed model, Check can be skipped."""
    present = model(
        "->('File', +('Check', 'Assess'), X('Approve', 'Reject'), 'Close')")
    changed = model(
        "->('File', +(X('Check', tau), 'Assess'), X('Approve', 'Reject'), "
        "'Close')")
    rejection = pm4py_ucm.RouteRule(
        "rejection", "required",
        ("File", "Assess", "Check", "Reject", "Close"), decided_by="owner")
    unchecked = pm4py_ucm.RouteRule(
        "approved unchecked", "forbidden", ("Approve",), others=True,
        without_before=("Check",), reason="fraud", decided_by="owner")
    approval = pm4py_ucm.RouteRule("approval", "permitted", ("Approve",),
                                   others=True)

    found = pm4py_ucm.find_route(present, rejection)
    assert isinstance(found, pm4py_ucm.RouteFound)
    assert found.answer == "possible"
    assert found.run == ["File", "Assess", "Check", "Reject", "Close"]
    # Approving without a check cannot happen now, and can after the change.
    assert pm4py_ucm.find_route(present, unchecked).answer == "impossible"
    after = pm4py_ucm.find_route(changed, unchecked)
    assert after.answer == "possible"
    assert "Approve" in after.run and "Check" not in after.run

    got = pm4py_ucm.check_redesign(changed, [rejection, unchecked, approval],
                                   present=present)
    assert isinstance(got, pm4py_ucm.RedesignCheck)
    assert all(isinstance(r, pm4py_ucm.RouteRuleResult) for r in got.results)
    assert [(r.rule.name, r.verdict) for r in got.results] == [
        ("rejection", "passes"), ("approved unchecked", "fails"),
        ("approval", "not_judged")]
    assert got.results[1].present.answer == "impossible"
    assert (got.removed, got.added) == ([], [])
    # The same model against itself keeps every rule.
    same = pm4py_ucm.check_redesign(present, [rejection, unchecked])
    assert [r.verdict for r in same.results] == ["passes", "passes"]
    assert same.results[0].present is None
    # A rule is what a project stores, and is refused when it says nothing.
    assert pm4py_ucm.RouteRule.from_dict(unchecked.to_dict()) == unchecked
    with pytest.raises(ValueError):
        pm4py_ucm.RouteRule("r", "wished", ("Approve",))


# -- the picture of a change --------------------------------------------------

def test_a_case_that_gains_and_one_that_does_not_are_drawn():
    """The three claims of ``test_improvement_api``: with a quicker check, c0
    and c1 come on time and c2, held by its authorization, gains nothing."""
    got = pm4py_ucm.draw_change_picture(
        claims(), [QUICK_CHECK], says=["Verify takes 2 days less"],
        dependencies=STATED, target_s=5 * DAY)
    assert isinstance(got, pm4py_ucm.ChangePicture)
    assert got.svg.startswith("<svg") and got.svg.rstrip().endswith("</svg>")
    assert got.texts == ["Verify takes 2 days less"]
    gains, same = got.gains, got.unchanged
    assert isinstance(gains, pm4py_ucm.ChangePictureCase)
    # Of the two that come on time, c0: 6 days, then 4.
    assert (gains.before_s, gains.after_s, gains.saved_at_steps_s,
            gains.held, gains.of) == (6 * DAY, 4 * DAY, 2 * DAY, ("", ""), 2)
    # c2: two days saved at the check, and the claim still ends on day 8.
    assert (same.before_s, same.after_s, same.saved_at_steps_s, same.held,
            same.of) == (8 * DAY, 8 * DAY, 2 * DAY, ("Fund", "Authorize"), 1)
    # Neither a case id nor a date is in the picture.
    assert "c0" not in got.svg and "c2" not in got.svg
    assert "2026" not in got.svg
    # Nothing confirmed: c0 and c1 have a range, and a range is not drawn.
    # c2 ends with its authorization whatever Fund waits for: that is known.
    loose = pm4py_ucm.draw_change_picture(
        claims(), [QUICK_CHECK], says=["x"], target_s=5 * DAY)
    assert loose.gains is None and loose.unchanged.before_s == 8 * DAY
    # With c2 left out, no case is left to draw.
    two = claims()
    with pytest.raises(ValueError, match="Confirm"):
        pm4py_ucm.draw_change_picture(
            two[two["case:concept:name"] != "c2"], [QUICK_CHECK],
            says=["x"], target_s=5 * DAY)


# -- the surface --------------------------------------------------------------

def test_an_event_log_of_pm4py_is_accepted_and_left_as_it_was():
    import pm4py
    log = pm4py.convert_to_event_log(kinds())
    before = [dict(e) for t in log for e in t]
    with_c = pm4py_ucm.cases_with(log, "C")
    assert with_c == ["b1", "b2", "b3"]
    assert pm4py_ucm.cases_without_value(
        pm4py_ucm.case_values(log, "kind")) == ["n1"]
    assert pm4py_ucm.compare_cohorts(
        log, ["a1", "a2"], with_c).overall.b_minus_a_s == 5 * H
    days = pm4py.convert_to_event_log(office())
    assert pm4py_ucm.compare_periods(
        days, T0 + pd.Timedelta(days=15)).before.cases == 15
    assert len(pm4py_ucm.analyse_workload(log, by=None).loads) == 3
    assert pm4py_ucm.screen_automation(log).rare == ["A", "B", "C"]
    assert [dict(e) for t in log for e in t] == before


#: What a caller writes. A change here is a change of the public API: accept
#: it on purpose, with a line in the changelog.
SIGNATURES = {
    "cases_with":
        "(log_df, activity, *, times=1, case_id_col='case:concept:name')",
    "case_values":
        "(log_df, attribute, case_id_col='case:concept:name', *, "
        "grouped=True)",
    "cases_by_value": "(values)",
    "cases_without_value": "(values)",
    "compare_cohorts":
        "(log_df, a, b, *, by=None, cost_columns=None, calendar=None, "
        "case_id_col='case:concept:name')",
    "compare_periods":
        "(log_df, change, *, since=None, target_s=None, "
        "final_activities=(), calendar=None, "
        "case_id_col='case:concept:name')",
    "analyse_workload":
        "(log_df, *, by='org:role', every=None, calendar=None, "
        "timezone='UTC', performer='org:resource', "
        "case_id_col='case:concept:name')",
    "busiest_periods": "(load, top=3)",
    "screen_automation":
        "(log_df, *, cost_columns=None, "
        "performer_attributes=('org:resource',), calendar=None, "
        "case_id_col='case:concept:name')",
    "check_redesign":
        "(changed, rules, *, present=None, renamed=None, "
        "max_states=200000, stop=None)",
    "find_route": "(ucm, rule, *, max_states=200000, stop=None)",
    "draw_change_picture":
        "(log_df, changes, *, says, dependencies=None, target_s=None, "
        "final_activities=(), starts_when_recorded=False, calendar=None, "
        "case_id_col='case:concept:name')",
    "make_decision_record":
        "(log_df, proposals, *, dependencies=None, proposed=None, "
        "target_s=None, final_activities=(), starts_when_recorded=False, "
        "calendar=None, case_id_col='case:concept:name', route_rules=None, "
        "selection='', next_action='', log_name='', with_text=False, "
        "created_utc=None)",
    "read_decision_record": "(text)",
    "decision_record_changes":
        "(record, log_df, proposals, *, dependencies=None, target_s=None, "
        "final_activities=(), starts_when_recorded=False, calendar=None, "
        "case_id_col='case:concept:name', route_rules=None)",
    "log_fingerprint": "(log_df, case_id_col='case:concept:name')",
}

FIELDS = {
    "CohortComparison": "overall by within without_value verdict refs",
    "CohortGap": "value a b",
    "CohortSide": "cases measured median_s cost_per_case priced",
    "PeriodComparison":
        "change before after verdict p already across steps mix attributes "
        "interval",
    "PeriodSummary":
        "cases finished open median_s within_target per_week",
    "PeriodStepChange": "kind name n before after verdict per_case",
    "PeriodMixChange": "attribute strength values",
    "Workload": "every attribute loads without_value interval",
    "WorkloadSeries":
        "name events trend median_wait_s p90_wait_s slices unsure_from "
        "untimed",
    "WorkloadPeriod":
        "begins arrived started ended waiting in_progress work_s performers "
        "untimed waiting_untimed",
    "AutomationScreening": "cases work_s candidates rare untimed",
    "AutomationCandidate":
        "activity executions cases total_s median_s share_of_work "
        "performers cost instant traits timed",
    "AutomationTrait": "name verdict value",
    "RouteRule":
        "name status activities others without_before reason decided_by "
        "date",
    "RedesignCheck": "results removed added broken_scenarios scenarios_run",
    "RouteRuleResult": "rule verdict present changed",
    "RouteFound": "answer run conditions why",
    "ChangePicture": "svg gains unchanged texts",
    "ChangePictureCase":
        "before_s after_s saved_at_steps_s held of steps_not_drawn",
    "DecisionRecord": "data",
}

# -- the second review of #383 ------------------------------------------------
# The cases of the review, as it gave them; each failed before its fix.

REVIEW_MONDAY = pd.Timestamp("2026-01-05", tz="UTC")


def log_of(rows):
    """Each row has a case, activity, and two UTC instants or second offsets."""
    def instant(x):
        if x is None:
            return pd.NaT
        if isinstance(x, str):
            return pd.Timestamp(x, tz="UTC")
        return REVIEW_MONDAY + pd.Timedelta(seconds=x)

    return pd.DataFrame([
        {"case:concept:name": case, "concept:name": a,
         "start_timestamp": instant(start), "time:timestamp": instant(end)}
        for case, a, start, end in rows
    ])


def test_parallel_deadline_tie_uses_actual_start_order_on_a_working_clock():
    log = log_of([
        ("case", "Z", "2026-01-03 10:00", "2026-01-05 14:00"),
        ("case", "A", "2026-01-04 10:00", "2026-01-05 13:00"),
    ])
    got = pm4py_ucm.find_late_places(log, 2 * 3600, calendar=pm4py_ucm.WorkingHours())
    assert got.late == 1 and got.places == [(("Z",), 1)]


def test_unbound_plugin_exit_cannot_complete_a_required_route():
    model = pm4py_ucm.convert_to_ucm(
        parse("->('File', +('Check','Assess'), 'Close')"),
        decomposition={"max_leaves_per_map": 2, "min_leaves_to_decompose": 2})
    stub, = [node for node in model.maps[0].nodes if isinstance(node, pm4py_ucm.UCM.Stub)]
    rule = pm4py_ucm.RouteRule("whole route", "required", ("File", "Check", "Assess"))
    assert pm4py_ucm.check_redesign(model, [rule]).results[0].verdict == "fails"
    stub.bindings[0].out_bindings.clear()
    result = pm4py_ucm.check_redesign(model, [rule]).results[0]
    assert result.verdict != "passes", result.changed


def test_route_witness_respects_without_before_on_matched_activities():
    model = pm4py_ucm.convert_to_ucm(parse("->('Check','Pay')"))
    # Such a rule cannot have a witness. Rejecting the contradictory rule
    # when it is constructed is also an acceptable fix.
    try:
        rule = pm4py_ucm.RouteRule("r", "forbidden", ("Check", "Pay"), True, ("Check",))
    except ValueError:
        return
    assert pm4py_ucm.find_route(model, rule).answer == "impossible"


def test_period_arrival_rates_use_the_observation_window():
    log = log_of([("one", "A", 7 * DAY, 8 * DAY),
                  ("two", "A", 15 * DAY, 28 * DAY)])
    got = pm4py_ucm.compare_periods(log, REVIEW_MONDAY + pd.Timedelta(days=14), since=REVIEW_MONDAY)
    assert (got.before.per_week, got.after.per_week) == (0.5, 0.5)


def test_period_service_time_uses_the_performers_shift():
    log = log_of([("one", "Review", "2026-01-05 08:00", "2026-01-05 18:00"),
                  ("two", "Review", "2026-01-12 08:00", "2026-01-12 18:00")])
    log["org:role"] = "Clerk"
    cal = pm4py_ucm.BusinessCalendar.preset(
        "Every day 24 h",
        shifts={"Day": {"week": "Mon–Fri 09:00-17:00", "holidays": False}},
        assign=[("role", "Clerk", "Day")])
    ranked = pm4py_ucm.find_hotspots(log, calendar=cal).rankings["service_time"]
    assert ranked.total == 2 * 8 * 3600
    got = pm4py_ucm.compare_periods(log, "2026-01-10", calendar=cal)
    work, = [place for place in got.steps if place.kind == "work"]
    assert (work.before, work.after) == (8 * 3600, 8 * 3600)


def test_unmeasured_service_does_not_become_zero_in_an_interval_workload():
    log = log_of([("one", "A", 0, 3600), ("one", "B", None, 49 * 3600)])
    series = {s.name: s for s in pm4py_ucm.analyse_workload(log, by=None, every="day").loads}
    last = series["B"].slices[-1]
    assert last.ended == 1 and last.work_s is None


def test_automation_orders_known_recorded_effort_even_with_a_missing_start():
    rows = []
    for i in range(30):
        rows.extend([(str(i), "Review", 0 if i else None, 3600),
                     (str(i), "Stamp", 3600, 3601)])
    got = pm4py_ucm.screen_automation(log_of(rows))
    assert got.work_s == 29 * 3600 + 30
    first = got.candidates[0]
    assert (first.activity, first.total_s) == ("Review", 29 * 3600)
    assert first.share_of_work == pytest.approx(29 * 3600 / got.work_s)


@pytest.mark.parametrize("operation", ["choose", "screen"])
def test_textually_identical_ids_do_not_become_one_case(operation):
    rows = [(case, "A", 0, 1) for case in (1, "1") for _ in range(15)]
    log = log_of(rows)
    # Text-returning selectors can reject an ambiguous ID. Analyses that
    # preserve the two IDs internally can instead return the correct figures.
    try:
        if operation == "choose":
            assert pm4py_ucm.cases_with(log, "A", times=20) == []
        else:
            got = pm4py_ucm.screen_automation(log)
            assert got.cases == 2 and got.candidates[0].cases == 2
    except ValueError:
        pass


def test_empty_project_calendar_does_not_relabel_wall_time():
    log = log_of([("one", "A", 0, 3600), ("one", "B", 10800, 14400)])
    kw = dict(changes=[pm4py_ucm.Faster("B", 1800)], says=["faster"],
              dependencies=pm4py_ucm.Dependencies({"B": pm4py_ucm.Needs(("A",))}, "owner"))
    wall = pm4py_ucm.draw_change_picture(log, **kw)
    stored = pm4py_ucm.draw_change_picture(log, calendar={}, **kw)
    assert stored.gains == wall.gains
    assert stored.svg == wall.svg


def test_the_types_of_every_public_name_can_be_read():
    """``typing.get_type_hints`` finds pandas and PM4Py, which the package
    does not import by itself."""
    hints = typing.get_type_hints(pm4py_ucm.compare_cohorts)
    assert hints["log_df"] == typing.Union[
        pd.DataFrame, pm4py.objects.log.obj.EventLog]
    assert pm4py_ucm.BusinessCalendar in typing.get_args(hints["calendar"])
    for name in sorted(pm4py_ucm.__all__):
        got = getattr(pm4py_ucm, name)
        for f in [got] if inspect.isfunction(got) else [
                m for _n, m in inspect.getmembers(got, inspect.isfunction)
        ] if inspect.isclass(got) else []:
            typing.get_type_hints(f)


def test_the_types_can_be_read_from_any_module():
    """Python 3.14 reads the references of ``LogLike`` in the module of the
    function that uses it, where pandas has no name: each one is read here
    with no names at all."""
    from pm4py_ucm.util import frames
    refs = [a for alias in (frames.LogLike, frames.CalendarLike)
            for a in typing.get_args(alias)
            if isinstance(a, typing.ForwardRef)]
    assert [eval(r.__forward_arg__, {}) for r in refs] == [
        pd.DataFrame, pm4py.objects.log.obj.EventLog,
        pm4py_ucm.BusinessCalendar]


def test_the_package_says_that_it_is_typed():
    assert (ROOT / "pm4py_ucm" / "py.typed").is_file()
    assert "py.typed" in (ROOT / "MANIFEST.in").read_text(encoding="utf-8")


def test_what_is_not_timed_is_counted_and_what_is_keeps_its_figures():
    """One piece of work without a start among those that have one."""
    log = log_of([("one", "A", 0, 3600), ("one", "B", None, 49 * 3600),
                  ("two", "B", 3600, 2 * 3600)])
    b = {s.name: s for s in pm4py_ucm.analyse_workload(
        log, by=None, every="day").loads}["B"]
    # Of the two B, one is timed: it began when its case did, so it waited
    # 0 s and took 3,600 s; the other has no wait and no work.
    assert (b.events, b.untimed, b.median_wait_s) == (2, 1, 0.0)
    assert [(s.ended, s.untimed, s.work_s) for s in b.slices] == [
        (1, 0, 3600.0), (0, 0, 0.0), (1, 1, None)]
    # The B without a start arrives when A ends, in the first day, and is
    # counted as waiting at the end of the first two.
    assert [(s.waiting, s.waiting_untimed) for s in b.slices] == [
        (1, 1), (1, 1), (0, 0)]
    rows = []
    for i in range(30):
        rows.extend([(str(i), "Review", 0 if i else None, 3600),
                     (str(i), "Stamp", 3600, 3601)])
    review = pm4py_ucm.screen_automation(log_of(rows)).candidates[0]
    # 29 timed executions: enough for the total, not for a median or a
    # regularity, which need 30. Its share is the least that it takes.
    assert (review.timed, review.median_s) == (29, None)
    traits = {t.name: t.verdict for t in review.traits}
    assert (traits["effort"], traits["regularity"]) == (
        "for", "cannot_be_judged")


def test_work_that_is_not_recorded_elsewhere_leaves_the_effort_unjudged():
    """A takes 1 s, thirty times; B has no start, thirty times. All the
    recorded work is A's (30 s of 30 s), which says nothing of its share of
    all the work: with B at one hour each it is 30 / 108,030, under 1 %."""
    def log(b_start):
        rows = []
        for i in range(30):
            rows.extend([(str(i), "A", 0, 1), (str(i), "B", b_start, 3601)])
        return log_of(rows)
    got = pm4py_ucm.screen_automation(log(None))
    a, = [c for c in got.candidates if c.activity == "A"]
    assert (got.untimed, a.total_s, a.share_of_work) == (30, 30.0, 1.0)
    assert {t.name: t.verdict for t in a.traits}["effort"] == \
        "cannot_be_judged"
    known = pm4py_ucm.screen_automation(log(1))
    a, = [c for c in known.candidates if c.activity == "A"]
    assert known.untimed == 0
    assert a.share_of_work == pytest.approx(30 / 108030)
    assert {t.name: t.verdict for t in a.traits}["effort"] == "against"


def test_cases_are_chosen_by_position_not_by_index_label():
    """Two tables put end to end have the same labels."""
    log = log_of([("a", "A", 0, 1), ("b", "B", 0, 1)])
    log.index = [0, 0]
    assert pm4py_ucm.cases_with(log, "A") == ["a"]


# The cases of the fourth review.

def two_plugins(beside=False):
    """Start, a dynamic stub with two plug-in maps that have no condition
    (P0 and P1, to the same exit), then End. ``beside``: a choice before the
    stub, between it and an activity Direct."""
    UCM = pm4py_ucm.UCM
    u = UCM(name="two plug-ins")
    root = u.add_map(name="Main")
    start = root.add_node(UCM.StartPoint(name="start"))
    stub = root.add_node(UCM.Stub(name="Both", dynamic=True))
    if beside:
        fork = root.add_node(UCM.OrFork(name="Which"))
        root.add_connection(start, fork)
        direct = root.add_node(UCM.RespRef(
            resp_def=u.get_or_add_responsibility("Direct")))
        root.add_connection(fork, direct)
        root.add_connection(direct, root.add_node(UCM.EndPoint(name="out")))
        start = fork
    entry = root.add_connection(start, stub)
    end = root.add_node(UCM.EndPoint(name="done"))
    leave = root.add_connection(stub, end)
    for name in ("P0", "P1"):
        plug = u.add_map(name=f"Map {name}")
        begin = plug.add_node(UCM.StartPoint(name=f"enter {name}"))
        task = plug.add_node(UCM.RespRef(
            resp_def=u.get_or_add_responsibility(name)))
        out = plug.add_node(UCM.EndPoint(name=f"exit {name}"))
        plug.add_connection(begin, task)
        plug.add_connection(task, out)
        binding = UCM.PluginBinding(stub=stub, plugin=plug)
        binding.add_in(entry, begin)
        binding.add_out(out, leave)
        stub.bindings.append(binding)
    return u


def test_one_plugin_of_several_is_not_a_whole_route():
    """The model runs P0 and P1 together: a case that does P0 only is not
    one of its runs, and the search does not try them together."""
    model = two_plugins()
    for status in ("required", "forbidden"):
        rule = pm4py_ucm.RouteRule("P0 only", status, ("P0",))
        got = pm4py_ucm.check_redesign(model, [rule]).results[0]
        assert got.verdict == "inconclusive"
        assert got.changed.answer == "unknown"
        assert got.changed.run == ["P0"]
        assert "may run together" in got.changed.why


def test_a_route_beside_a_stub_with_several_plugins_is_still_found():
    """What does not go through such a stub keeps its answer."""
    model = two_plugins(beside=True)
    rule = pm4py_ucm.RouteRule("direct", "required", ("Direct",))
    got = pm4py_ucm.check_redesign(model, [rule]).results[0]
    assert (got.verdict, got.changed.run) == ("passes", ["Direct"])


def test_a_start_column_with_nothing_in_it_is_no_start_column():
    """A ends 120 s before B in each period: the hand-over is there with
    or without an empty start column, and it includes the work of B."""
    rows = []
    for k in range(40):
        t = k * DAY
        rows += [(f"c{k}", "A", None, t), (f"c{k}", "B", None, t + 120)]
    empty = log_of(rows)
    plain = empty.drop(columns="start_timestamp")
    change = REVIEW_MONDAY + pd.Timedelta(days=20)
    for log in (plain, empty):
        got = pm4py_ucm.compare_periods(log, change)
        wait, = [s for s in got.steps if s.kind == "wait"]
        assert (wait.name, wait.before, wait.after) == (("A", "B"), 120, 120)
        assert got.interval is False
        assert not [s for s in got.steps if s.kind == "work"]


def test_a_step_without_start_is_drawn_at_its_end_only():
    """B ends at 50 s and its start is missing; C, fully timed, is
    shortened by 30 s, which the case gains exactly."""
    log = log_of([("one", "A", 0, 10), ("one", "B", None, 50),
                  ("one", "C", 60, 120)])
    got = pm4py_ucm.draw_change_picture(
        log, changes=[pm4py_ucm.Faster("C", 30)], says=["C is faster"],
        dependencies=pm4py_ucm.Dependencies(
            {"C": pm4py_ucm.Needs(("B",))}, "owner"))
    assert (got.gains.before_s, got.gains.after_s) == (120, 90)
    told = {t.split("\n")[0]: t.split("</title>")[0].split("\n")[1:]
            for t in got.svg.split("<title>")[1:]}
    assert told["B"] == ["as it was: ends at 50 seconds",
                         "its start is not recorded",
                         "with the change: ends at 50 seconds"]
    assert "A diamond is the end of a step whose start is not" in got.svg
    # What is timed keeps its bars and its two times.
    assert told["C"] == ["as it was: from 60 seconds to 2.0 minutes",
                         "with the change: from 60 seconds to 90 seconds"]
    # B is two diamonds: as it was, and with the change.
    assert got.svg.count(' Z" fill=') == 2


def test_a_route_cannot_ask_for_a_step_and_exclude_it():
    with pytest.raises(ValueError, match="no case can do both"):
        pm4py_ucm.RouteRule("r", "forbidden", ("Check", "Pay"), True,
                            ("Check",))
    # The last one may be excluded before itself: the first time it is done.
    pm4py_ucm.RouteRule("r", "forbidden", ("Check", "Pay"), True, ("Pay",))


def shown(function):
    parts, star = [], False
    for p in inspect.signature(function).parameters.values():
        if p.name.startswith("_"):              # not for a caller
            continue
        if p.kind is p.KEYWORD_ONLY and not star:
            parts.append("*")
            star = True
        parts.append(p.name if p.default is p.empty
                     else f"{p.name}={p.default!r}")
    return "(" + ", ".join(parts) + ")"


def test_the_names_and_their_arguments_are_those_accepted():
    from tests import test_improvement_api as first
    assert pm4py_ucm.EXPERIMENTAL == (
        set(SIGNATURES) | set(FIELDS) | set(first.SIGNATURES)
        | set(first.FIELDS))
    assert pm4py_ucm.EXPERIMENTAL <= set(pm4py_ucm.__all__)
    for name, wanted in SIGNATURES.items():
        assert shown(getattr(pm4py_ucm, name)) == wanted, name
        doc = inspect.getdoc(getattr(pm4py_ucm, name))
        assert "Experimental" in doc and "EXPERIMENTAL" in doc, name
    for name, wanted in FIELDS.items():
        kind = getattr(pm4py_ucm, name)
        assert [f.name for f in dataclasses.fields(kind)] == wanted.split(), \
            name
        assert inspect.getdoc(kind), name


def test_nothing_here_needs_streamlit_or_the_mcp_sdk():
    code = f"""
import sys
class Absent:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("streamlit", "mcp"):
            raise ImportError(name + " is not installed here")
sys.meta_path.insert(0, Absent())
sys.path.insert(0, {str(ROOT)!r})
import pandas as pd
import pm4py_ucm
from tests import test_improvement_api_more as t
log = t.kinds()
assert pm4py_ucm.compare_cohorts(
    log, ["a1"], pm4py_ucm.cases_with(log, "C"), by="kind").by == "kind"
assert pm4py_ucm.compare_periods(
    t.office(), t.T0 + pd.Timedelta(days=15)).after.cases == 15
assert pm4py_ucm.analyse_workload(log, by=None).loads
assert pm4py_ucm.screen_automation(t.office()).cases == 30
present = t.model("->('A', X('B', 'C'))")
rule = pm4py_ucm.RouteRule("r", "required", ("A", "B"))
assert pm4py_ucm.check_redesign(present, [rule]).results[0].verdict == \\
    "passes"
assert pm4py_ucm.draw_change_picture(
    t.claims(), [t.QUICK_CHECK], says=["x"], dependencies=t.STATED).svg
record = pm4py_ucm.make_decision_record(
    t.claims(), [pm4py_ucm.Proposal("x", (t.QUICK_CHECK,))],
    dependencies=t.STATED)
assert pm4py_ucm.read_decision_record(record.to_json()).to_html()
loaded = [m for m in sys.modules if m.split(".")[0] in ("streamlit", "mcp")]
assert not loaded, loaded
print("ok")
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr
