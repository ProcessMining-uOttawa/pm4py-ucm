"""Proposals side by side (``pm4py_ucm.algo.proposals``)."""
import pytest

from pm4py_ucm.algo import estimate as E
from pm4py_ucm.algo.proposals import TOGETHER, Proposal, compare_changes
from tests.test_estimate import DAY, claims, deps, log_of

V = Proposal("faster check", (E.Faster("Verify", 2 * DAY),))
A = Proposal("faster approval", (E.Faster("Authorize", 2 * DAY),))
STATED = deps([("Fund", ["Verify", "Authorize"], None),
               ("Authorize", [], None), ("Verify", [], None)])
IN_MODEL = {"Fund": ("Verify", "Authorize"), "Verify": (), "Authorize": ()}


def of(choice):
    return {o.name: o for o in choice.outcomes}


def test_the_worked_case_side_by_side():
    got = compare_changes(claims(), [V, A], dependencies=STATED,
                          target_s=5 * DAY)
    assert (got.measure, got.observed.ahead) == ("on_time", "faster check")
    v, a, both = (of(got.observed)[n] for n in (
        "faster check", "faster approval", TOGETHER))
    assert [x.becomes_on_time[0] for x in (v, a, both)] == [65, 0, 65]
    assert [x.gain_s[0] / DAY for x in (v, a, both)] == pytest.approx(
        [105, 70, 200])
    # 65 claims are one day over, and 35 three.
    assert got.excess_before_s / DAY == pytest.approx(170)
    assert [x.excess_after_s[0] / DAY for x in (v, a, both)] == \
        pytest.approx([105, 100, 35])
    # The check gains nothing where the approval holds; the reverse too.
    assert [(x.untouched, x.held) for x in (v, a, both)] == [
        (0, 35), (0, 65), (0, 0)]
    assert not got.unconfirmed and got.supposed is None and not got.decides


def test_what_the_choice_hangs_on():
    """Without a word on Fund, the approval could matter as much."""
    log = log_of([[("Verify", 0, 6), ("Authorize", 1, 4), ("Notify", 6, 7),
                   ("Fund", 7, 8)]] * 20)
    got = compare_changes(log, [V, A], target_s=6 * DAY, dependencies=deps(
        [("Authorize", [], None), ("Verify", [], None)]),
        proposed={"Fund": ("Notify",), "Notify": ("Verify",)})
    assert not got.observed.ahead and not got.observed.tied
    assert got.supposed.ahead == "faster check"
    assert of(got.supposed)["faster approval"].becomes_on_time == (0, 0)
    assert set(got.decides) == {"Fund", "Notify"}
    # Confirmed, it no longer hangs on anything.
    sure = compare_changes(log, [V, A], target_s=6 * DAY, dependencies=deps(
        [("Authorize", [], None), ("Verify", [], None),
         ("Notify", ["Verify"], None), ("Fund", ["Notify"], None)]))
    assert sure.observed.ahead == "faster check" and not sure.decides


def test_only_the_cases_evaluated_in_every_proposal_count():
    log = log_of([[("A", 0, 2), ("B", 3, 5), ("F", 5, 6)]] * 3
                 + [[("A", 0, 2), ("F", 5, 6), ("B", 6, 7)]] * 2)
    drop = Proposal("no B", (E.AtMostTimes(("B",)),))
    fast = Proposal("fast A", (E.Faster("A", DAY),))
    rows = deps([("B", ["A"], None), ("F", ["A", "B"], None),
                 ("A", [], None)])
    got = compare_changes(log, [drop, fast], dependencies=rows,
                          final_activities=["B", "F"], cost_columns=["cost"])
    assert (got.cases, got.shared) == (5, 5)
    got = compare_changes(log, [drop, fast], dependencies=rows,
                          final_activities=["F"], cost_columns=["cost"])
    assert (got.cases, got.shared) == (5, 3)
    assert of(got.observed)["no B"].cost_saved == 30
    assert of(got.observed)["fast A"].cost_saved is None


def test_equal_proposals_are_tied_and_names_are_checked():
    same = Proposal("again", V.changes)
    got = compare_changes(claims(), [V, same], dependencies=STATED)
    assert got.measure == "gain" and got.observed.tied
    assert not got.observed.ahead
    for wrong in ([V], [V, V], [V, Proposal(TOGETHER, A.changes)]):
        with pytest.raises(ValueError):
            compare_changes(claims(), wrong)


def test_a_case_of_unknown_start_puts_no_proposal_ahead():
    """The check would bring them on time, if they began when recorded."""
    log = log_of([[("File", None, 0), ("Verify", 0, 6), ("Authorize", 0, 4),
                   ("Fund", 6, 6)]] * 20)
    kw = dict(dependencies=STATED, target_s=5 * DAY)
    got = compare_changes(log, [V, A], **kw)
    assert got.start_unknown == 20 and not got.observed.ahead
    assert of(got.observed)["faster check"].becomes_on_time == (0, 20)
    said = compare_changes(log, [V, A], starts_when_recorded=True, **kw)
    assert said.observed.ahead == "faster check" and not said.start_unknown
