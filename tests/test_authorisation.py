"""The authorisation check (#349): each rule the maintainer decided, on a
log small enough to count by hand."""
import pandas as pd
import pytest

from pm4py_ucm.algo.authorisation import (
    PERMITTED, UNCHECKED, UNDETERMINED, VIOLATION, Permissions,
    check_authorisation, suggest_permissions)


def _log(rows, role=True, resource=True):
    df = pd.DataFrame(rows, columns=["case:concept:name", "concept:name",
                                     "org:role", "org:resource"])
    df["time:timestamp"] = pd.date_range("2026-01-01", periods=len(df),
                                         freq="h")
    if not role:
        df = df.drop(columns=["org:role"])
    if not resource:
        df = df.drop(columns=["org:resource"])
    return df


LOG = _log([
    ("c1", "Register", "Clerk", "ann"),
    ("c1", "Approve", "Manager", "bob"),
    ("c2", "Register", "Clerk", "ann"),
    ("c2", "Approve", "Clerk", "ann"),          # violation
    ("c3", "Register", "Clerk", "cid"),
    ("c3", "Approve", "Clerk", "dee"),          # permitted by her resource row
    ("c3", "Archive", "Clerk", "ann"),          # unchecked activity
    ("c4", "Register", None, "eve"),            # undetermined: no role
    ("c4", "Approve", None, "dee"),             # permitted: resource row
    ("c4", "Approve", "Manager", "ann"),        # ann as a manager: permitted
])

PERMS = Permissions(rows=[("Register", "role", "Clerk"),
                          ("Approve", "role", "Manager"),
                          ("Approve", "resource", "dee")])


def test_each_event_gets_the_status_the_rules_give():
    r = check_authorisation(LOG, PERMS)
    assert list(r.events["status"]) == [
        PERMITTED, PERMITTED, PERMITTED, VIOLATION, PERMITTED, PERMITTED,
        UNCHECKED, UNDETERMINED, PERMITTED, PERMITTED]
    assert r.counts == {"events": 10, "checked": 9, "permitted": 7,
                        "violations": 1, "exceptions": 0,
                        "undetermined": 1, "unchecked": 1,
                        "cases": 4, "cases_with_violation": 1}
    assert r.unchecked_activities == ["Archive"]
    assert r.violation_share == pytest.approx(1 / 9)
    assert r.case_share == pytest.approx(1 / 4)


def test_a_resource_with_several_roles_is_judged_by_each_events_role():
    r = check_authorisation(LOG, PERMS)
    ann = r.events[r.events["resource"] == "ann"]
    # As a clerk approving: a violation; as a manager approving: permitted.
    approve = ann[ann["activity"] == "Approve"]
    assert list(approve["status"]) == [VIOLATION, PERMITTED]


def test_the_summaries_count_checked_events():
    r = check_authorisation(LOG, PERMS)
    act = r.by_activity.set_index("activity")
    assert act.loc["Approve", "events"] == 5
    assert act.loc["Approve", "violations"] == 1
    assert act.loc["Register", "undetermined"] == 1
    assert "Archive" not in act.index
    assert act.loc["Approve", "permitted roles"] == "Manager"
    assert act.loc["Approve", "permitted resources"] == "dee"
    role = r.by_role.set_index("role")
    assert role.loc["Clerk", "violations"] == 1
    assert role.loc["(none)", "undetermined"] == 1
    res = r.by_resource.set_index("resource")
    assert res.loc["ann", "violations"] == 1
    assert list(r.by_case["case"]) == ["c2"]
    assert r.by_case.iloc[0]["events"] == 2
    assert list(r.violations["case"]) == ["c2"]
    assert "1 of 9 checked events" in r.to_text()


def test_no_permission_at_all_checks_nothing():
    r = check_authorisation(LOG, Permissions())
    assert r.counts["checked"] == 0 and r.counts["violations"] == 0
    assert r.counts["unchecked"] == 10
    assert r.by_activity.empty and r.by_case.empty


def test_without_a_role_column_only_resource_rows_count():
    log = _log([("c1", "Approve", None, "dee"),
                ("c1", "Approve", None, "bob"),
                ("c2", "Register", None, "ann")], role=False)
    r = check_authorisation(log, PERMS)
    assert list(r.events["status"]) == [PERMITTED, UNDETERMINED,
                                        UNDETERMINED]
    assert not r.has_role_column
    assert any("no role column" in n for n in r.notes)


def test_without_a_resource_column_roles_alone_judge():
    log = _log([("c1", "Approve", "Clerk", None)], resource=False)
    r = check_authorisation(log, PERMS)
    assert list(r.events["status"]) == [VIOLATION]
    assert any("no resource column" in n for n in r.notes)


def test_names_are_compared_as_a_table_spells_them():
    # A numeric resource column: 7 in the log, "7" in the table.
    log = pd.DataFrame({"case:concept:name": ["c"], "concept:name": ["A"],
                        "org:role": ["X"], "org:resource": [7.0]})
    perms = Permissions(rows=[("A", "resource", 7)])
    assert check_authorisation(log, perms).counts["violations"] == 0


def test_a_permission_for_an_activity_the_log_lacks_is_listed():
    perms = Permissions(rows=[("Ghost", "role", "Clerk")])
    r = check_authorisation(LOG, perms)
    assert r.unknown_activities == ["Ghost"]
    assert r.counts["checked"] == 0


def test_permissions_round_trip_through_dict_and_csv(tmp_path):
    d = PERMS.to_dict()
    assert d == {"rows": [["Register", "role", "Clerk", True],
                          ["Approve", "role", "Manager", True],
                          ["Approve", "resource", "dee", True]],
                 "checked": ["Register", "Approve"]}
    assert Permissions.from_dict(d).rows == PERMS.rows
    text = PERMS.to_csv()
    assert text.splitlines()[0] == "activity,kind,name,permitted"
    assert Permissions.from_csv(text).rows == PERMS.rows
    path = tmp_path / "p.csv"
    path.write_text(text, encoding="utf-8")
    assert Permissions.from_csv(path).rows == PERMS.rows
    # Header case and order do not matter; blank lines are skipped; a CSV
    # without the permitted column permits every row.
    other = "Name,KIND,Activity\nClerk,Role,Register\n,,\n"
    assert Permissions.from_csv(other).rows == [("Register", "role",
                                                 "Clerk", True)]


def test_bad_rows_are_refused_with_their_line():
    with pytest.raises(ValueError, match="line 3"):
        Permissions.from_csv("activity,kind,name\nA,role,X\nB,team,Y\n")
    with pytest.raises(ValueError, match="columns"):
        Permissions.from_csv("activity,who\nA,X\n")
    with pytest.raises(ValueError):
        Permissions(rows=[("A", "role", "")])


def test_duplicates_are_dropped_and_frames_accepted():
    p = Permissions(rows=[("A", "role", "X"), ("A", "role", " X ", False)])
    assert p.rows == [("A", "role", "X", True)]      # the first is kept
    frame = pd.DataFrame({"activity": ["A"], "kind": ["resource"],
                          "name": ["bob"]})
    assert Permissions.coerce(frame).rows == [("A", "resource", "bob", True)]


def test_suggest_keeps_the_roles_above_the_threshold():
    rows = ([("c", "A", "Clerk", "x")] * 18 + [("c", "A", "Boss", "y")]
            + [("c", "A", None, "z")] + [("c", "B", "Boss", "y")] * 3)
    log = _log(rows)
    # Boss does 1 of A's 20 events: exactly 5 %, ticked at the default.
    assert suggest_permissions(log).rows == [
        ("A", "role", "Clerk", True), ("A", "role", "Boss", True),
        ("B", "role", "Boss", True)]
    # Below the threshold the pair is listed, unticked: an exception.
    assert suggest_permissions(log, 0.10).rows == [
        ("A", "role", "Clerk", True), ("A", "role", "Boss", False),
        ("B", "role", "Boss", True)]
    by_res = suggest_permissions(log, 0.5, kind="resource")
    assert by_res.rows == [("A", "resource", "x", True),
                           ("A", "resource", "y", False),
                           ("A", "resource", "z", False),
                           ("B", "resource", "y", True)]
    # At 5 % no pair is below: no violation. At 10 % Boss's A is one.
    assert check_authorisation(log, suggest_permissions(log)).counts[
        "violations"] == 0
    strict = check_authorisation(log, suggest_permissions(log, 0.10))
    assert strict.counts["violations"] == 1
    assert strict.counts["exceptions"] == 1


def test_suggest_needs_the_column_and_a_share():
    with pytest.raises(ValueError, match="no role column"):
        suggest_permissions(_log([("c", "A", "X", "y")], role=False))
    with pytest.raises(ValueError, match="share"):
        suggest_permissions(LOG, 5)


# ---- the review of #349 (Codex, 2026-12-15) ---------------------------------

def test_an_unticked_row_keeps_its_activity_checked_and_grants_nothing():
    perms = Permissions(rows=[("Approve", "role", "Manager", True),
                              ("Approve", "role", "Clerk", False)])
    r = check_authorisation(LOG, perms)
    assert r.counts["violations"] == 2          # both Clerk approvals
    assert r.counts["exceptions"] == 2          # named by the unticked row
    assert r.by_activity.set_index("activity").loc[
        "Approve", "permitted roles"] == "Manager"


def test_an_activity_checked_with_no_row_flags_every_judged_event():
    perms = Permissions(checked=["Approve"])
    r = check_authorisation(LOG, perms)
    # Five approvals: four with a role (violations), one without
    # (undetermined); the others not checked.
    assert (r.counts["violations"], r.counts["undetermined"],
            r.counts["unchecked"]) == (4, 1, 5)
    assert perms.to_dict() == {"rows": [], "checked": ["Approve"]}
    assert Permissions.from_dict(perms.to_dict()).activities() == ["Approve"]


def test_old_rows_of_three_load_permitted_and_check_their_activities():
    old = {"rows": [["Approve", "role", "Manager"]]}
    p = Permissions.from_dict(old)
    assert p.rows == [("Approve", "role", "Manager", True)]
    assert p.activities() == ["Approve"]
    assert check_authorisation(LOG, old).counts == check_authorisation(
        LOG, p).counts


def test_the_csv_keeps_the_permitted_flag_and_bare_activities():
    p = Permissions(rows=[("Approve", "role", "Manager", True),
                          ("Approve", "role", "Clerk", False)],
                    checked=["Archive", "Approve"])
    text = p.to_csv()
    assert text.splitlines() == ["activity,kind,name,permitted",
                                 "Archive,,,",
                                 "Approve,role,Manager,true",
                                 "Approve,role,Clerk,false"]
    back = Permissions.from_csv(text)
    assert back.rows == p.rows and back.activities() == p.activities()
    assert Permissions.from_csv(
        "activity,kind,name,permitted\nA,role,X,no\nA,role,Y,\n").rows == [
        ("A", "role", "X", False), ("A", "role", "Y", True)]
    with pytest.raises(ValueError, match="line 2"):
        Permissions.from_csv("activity,kind,name,permitted\nA,role,X,maybe\n")


def test_activity_labels_are_kept_exactly_as_written():
    log = _log([("c1", " Approve ", "Clerk", "ann"),
                ("c2", "Approve", "Boss", "bob")])
    p = suggest_permissions(log)
    assert p.activities() == [" Approve ", "Approve"]
    assert check_authorisation(log, p).counts["permitted"] == 2
    only = Permissions(rows=[(" Approve ", "role", "Clerk")])
    r = check_authorisation(log, only)
    assert list(r.events["status"]) == [PERMITTED, UNCHECKED]
    assert Permissions.from_csv(only.to_csv()).activities() == [" Approve "]


def test_a_missing_activity_is_not_checked():
    log = _log([("c1", "Approve", "Clerk", "ann"),
                ("c2", "Approve", "Clerk", "bob")])
    log["concept:name"] = pd.Series(["Approve", None], dtype="string")
    r = check_authorisation(log, PERMS)
    assert list(r.events["status"]) == [VIOLATION, UNCHECKED]
    assert suggest_permissions(log).activities() == ["Approve"]


def test_suggest_does_not_promise_that_a_log_passes_its_suggestion():
    """20 Clerk approvals and one by a Manager: 1/21 is below 5 %, so the
    Manager's row is suggested unticked and its event is a violation."""
    log = _log([("c", "Approve", "Clerk", "ann")] * 20
               + [("c", "Approve", "Manager", "bob")])
    p = suggest_permissions(log)
    assert p.rows == [("Approve", "role", "Clerk", True),
                      ("Approve", "role", "Manager", False)]
    r = check_authorisation(log, p)
    assert (r.counts["violations"], r.counts["exceptions"]) == (1, 1)


def test_a_result_with_nothing_judged_is_not_a_pass():
    log = _log([("c", "Approve", None, "ann")])
    r = check_authorisation(log, Permissions(rows=[("Approve", "role", "X")]))
    assert not r.determinate and r.counts["violations"] == 0
    assert r.to_text().startswith("No event could be judged")
    assert check_authorisation(LOG, PERMS).determinate
