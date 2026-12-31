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

import pytest

pytest.importorskip("pm4py")
import pandas as pd  # noqa: E402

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
        "name events trend median_wait_s p90_wait_s slices unsure_from",
    "WorkloadPeriod":
        "begins arrived started ended waiting in_progress work_s performers",
    "AutomationScreening": "cases work_s candidates rare",
    "AutomationCandidate":
        "activity executions cases total_s median_s share_of_work "
        "performers cost instant traits",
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
}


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
loaded = [m for m in sys.modules if m.split(".")[0] in ("streamlit", "mcp")]
assert not loaded, loaded
print("ok")
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr
