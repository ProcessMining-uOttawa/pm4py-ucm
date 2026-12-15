"""The Authorisation… window's pure helpers (#349), without Streamlit."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))

from ucm_app import authwin as aw  # noqa: E402

PERMS = {"rows": [["A", "role", "Clerk"], ["A", "resource", "ann"],
                  ["B", "role", "Boss"]]}


def _log():
    return pd.DataFrame({
        "case:concept:name": ["c1", "c1", "c2", "c2"],
        "concept:name": ["a", "B", "a", "B"],
        "org:role": ["Clerk", "Boss", "Clerk", "Clerk"],
        "org:resource": ["ann", "bob", 7, "ann"],
        "time:timestamp": pd.date_range("2026-01-05", periods=4, freq="h")})


def test_active_and_describe():
    assert aw.active({}) is None
    assert aw.active({aw.KEY: {"rows": []}}) is None
    assert aw.active({aw.KEY: PERMS}) == PERMS
    assert aw.describe(None) == "No permissions"
    assert aw.describe(PERMS) == ("3 permissions for 2 activities "
                                  "(1 by resource)")
    assert aw.describe({"rows": [["A", "role", "X"]]}) == (
        "1 permission for 1 activity")


def _full(perms):
    """A committed value as the window writes it."""
    from pm4py_ucm.algo.authorisation import Permissions
    return Permissions.from_dict(perms).to_dict()


def test_the_table_round_trips():
    table = aw.frame(PERMS)
    assert list(table.columns) == list(aw.COLUMNS)
    assert list(table["Permitted"]) == [True, True, True]
    assert aw.from_frame(table) == _full(PERMS)
    assert aw.from_frame(aw.frame(None)) == {"rows": [], "checked": []}


def test_the_permitted_column_and_bare_activities_round_trip():
    """#349 review: the table means what it looks like. An unticked row
    is kept, unticked; an activity with no row stays checked."""
    perms = {"rows": [["A", "role", "Clerk", True],
                      ["A", "role", "Boss", False]],
             "checked": ["A", "Z"]}
    table = aw.frame(perms, {("A", "role", "Clerk"): 0.9})
    assert table[list(aw.EDITED)].to_dict("records")[:2] == [
        {"Activity": "A", "Kind": "role", "Name": "Clerk",
         "Permitted": True},
        {"Activity": "A", "Kind": "role", "Name": "Boss",
         "Permitted": False}]
    assert table["Share"][0] == 0.9 and pd.isna(table["Share"][1])
    assert table.iloc[2]["Activity"] == "Z" and pd.isna(table.iloc[2]["Name"])
    assert aw.from_frame(table) == perms
    assert aw.describe(perms) == ("1 permission for 2 activities; 1 row "
                                  "not permitted; 1 activity with no one "
                                  "permitted")
    # A value from a shared bundle keeps its count of rows left out.
    assert aw.from_frame(table, 2)["left_out"] == 2


def test_blank_rows_are_skipped_and_gaps_refused():
    table = pd.DataFrame([{"Activity": "A", "Kind": None, "Name": "X"},
                          {"Activity": None, "Kind": None, "Name": None},
                          {"Activity": "A", "Kind": "role", "Name": "X"}])
    # A blank kind is a role, a blank box ticked; the duplicate is dropped.
    assert aw.from_frame(table) == {"rows": [["A", "role", "X", True]],
                                    "checked": ["A"]}
    with pytest.raises(ValueError, match="Row 1"):
        aw.from_frame(pd.DataFrame([{"Activity": "A", "Kind": "role",
                                     "Name": ""}]))
    with pytest.raises(ValueError, match="Row 1"):
        aw.from_frame(pd.DataFrame([{"Activity": "", "Kind": "role",
                                     "Name": "X"}]))
    with pytest.raises(ValueError, match="could not be read"):
        aw.from_frame(pd.DataFrame([{"Activity": "A", "Kind": "team",
                                     "Name": "X"}]))


def test_activities_are_kept_as_written():
    table = pd.DataFrame([{"Activity": " Approve ", "Kind": "role",
                           "Name": "X", "Permitted": True},
                          {"Activity": "Approve", "Kind": "role",
                           "Name": "X", "Permitted": False}])
    got = aw.from_frame(table)
    assert got["checked"] == [" Approve ", "Approve"]
    assert got["rows"] == [[" Approve ", "role", "X", True],
                           ["Approve", "role", "X", False]]


def test_the_inventory_and_options_follow_the_log_and_the_rename():
    inv = aw.inventory(_log(), {"a": "A"})
    assert inv["activities"] == ["A", "B"]
    assert inv["roles"] == ["Clerk", "Boss"]
    assert inv["resources"] == ["ann", "bob", "7"]
    assert inv["shares"][("B", "role", "Clerk")] == 0.5
    assert inv["shares"][("A", "resource", "7")] == 0.5
    extra = {"rows": [["Gone", "resource", "zed"]]}
    assert aw.activity_options(inv, extra) == ["A", "B", "Gone"]
    assert aw.name_options(inv, extra)[-1] == "zed"
    inv2 = aw.inventory(_log().drop(columns=["org:role"]))
    assert inv2["roles"] == []


def test_suggested_lists_every_pair_and_ticks_above_the_threshold():
    got = aw.suggested(_log(), 50.0, {"a": "A"})
    assert got == {"rows": [["A", "role", "Clerk", True],
                            ["B", "role", "Boss", True],
                            ["B", "role", "Clerk", True]],
                   "checked": ["A", "B"]}
    strict = aw.suggested(_log(), 60.0, {"a": "A"})
    assert strict["rows"][1:] == [["B", "role", "Boss", False],
                                  ["B", "role", "Clerk", False]]
    assert aw.merged(PERMS, got)["rows"][:3] == _full(PERMS)["rows"]
    assert ["B", "role", "Clerk", True] in aw.merged(PERMS, got)["rows"]


def test_for_log_translates_only_behind_the_privacy_step():
    from pm4py_ucm.util.privacy import pseudonymise
    assert aw.for_log(PERMS, None) == PERMS
    assert aw.for_log(None, None) is None
    _, mapping = pseudonymise(_log(), cases=True, resources=True,
                              roles=False)
    out = aw.for_log(PERMS, mapping)
    assert out["rows"][0] == ["A", "role", "Clerk", True]
    assert out["rows"][1][2] != "ann" and out["rows"][1][2].startswith(
        "Resource")


def test_as_json_is_stable():
    assert aw.as_json(PERMS) == aw.as_json(dict(PERMS))
    assert aw.as_json(_full(PERMS)) == aw.as_json(PERMS)
    assert aw.as_json(None) == '{"checked": [], "rows": []}'


def test_a_malformed_value_is_reported_not_raised():
    bad = {"rows": [["A", "team", "X"]]}
    assert aw.active({aw.KEY: bad}) == bad
    assert aw.describe(bad).startswith("Permissions that could not be read")
    assert '"team"' in aw.as_json(bad)
