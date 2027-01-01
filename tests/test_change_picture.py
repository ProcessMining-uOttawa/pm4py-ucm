"""The picture of a case that gains and one that does not."""
import re
from xml.etree import ElementTree

import pytest

from pm4py_ucm.algo import estimate as E
from pm4py_ucm.algo.change_picture import MAX_ROWS, draw_change_picture
from tests.test_estimate import DAY, deps, log_of

CAP = [E.CapWait("A", "B", 1 * DAY)]
NEEDS = deps([("B", ["A"], None), ("X", ["A"], None),
              ("F", ["B", "X"], None)])
#: B waits 4 days. In the second, X (in parallel) ends last anyway.
FREE = [("A", 0, 1), ("B", 5, 6), ("F", 6, 7)]
HELD = [("A", 0, 1), ("B", 5, 6), ("X", 1, 6), ("F", 6, 7)]


def test_both_are_drawn_with_what_holds_and_no_id():
    log = log_of([FREE, FREE, HELD])
    log["case:concept:name"] = "secret-" + log["case:concept:name"].astype(str)
    got = draw_change_picture(log, CAP, says=["At most 1 day <A> to B"],
                         dependencies=NEEDS, target_s=6 * DAY,
                         final_activities=["F"])
    root = ElementTree.fromstring(got.svg)
    assert root.tag.endswith("svg")
    assert got.gains.before_s == 7 * DAY and got.gains.after_s == 4 * DAY
    assert got.gains.of == 2 and got.unchanged.of == 1
    assert got.unchanged.before_s == got.unchanged.after_s
    assert got.unchanged.held == ("F", "X")
    assert "F still waits for X" in got.svg and "deadline" in got.svg
    assert "secret" not in got.svg and "2026" not in got.svg
    # Each step says where it was and where it would be.
    said = [t.text for t in root.iter("{http://www.w3.org/2000/svg}title")]
    assert sum("as it was" in s and "with the change" in s
               for s in said) == 7


def test_nothing_uncertain_is_drawn_as_certain():
    log = log_of([FREE])
    with pytest.raises(ValueError, match="Confirm"):
        draw_change_picture(log, CAP, says=["x"])
    with pytest.raises(ValueError, match="exact"):
        draw_change_picture(log, [E.CapWait("A", "B", 30 * DAY)], says=["x"],
                       dependencies=NEEDS)


def test_a_removed_step_and_a_long_case():
    long = [("A", 0, 1), ("B", 2, 3), ("A", 3, 4), ("B", 5, 6)] + [
        ("G", 6 + i, 7 + i) for i in range(MAX_ROWS)]
    got = draw_change_picture(
        log_of([long]), [E.AtMostTimes(("A", "B"), 1)], says=["once"],
        dependencies=deps([
            ("B", ["A"], None), ("A", ["B"], None), ("G", ["B", "G"], None)]))
    assert "removed by the change" in got.svg
    assert got.gains.steps_not_drawn == 4 and got.unchanged is None
    assert len(re.findall("None among", got.svg)) == 1


def test_a_case_of_unknown_start_is_not_drawn():
    """Its times would be counted from a start that nobody recorded."""
    log = log_of([[("Z", None, 0), *FREE]])
    with pytest.raises(ValueError, match="no start time"):
        draw_change_picture(log, CAP, says=["x"], dependencies=NEEDS)
    got = draw_change_picture(log, CAP, says=["x"], dependencies=NEEDS,
                         starts_when_recorded=True)
    assert got.gains.before_s == 7 * DAY
