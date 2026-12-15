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


def test_the_table_round_trips():
    table = aw.frame(PERMS)
    assert list(table.columns) == list(aw.COLUMNS)
    assert aw.from_frame(table) == PERMS
    assert aw.from_frame(aw.frame(None)) == {"rows": []}


def test_blank_rows_are_skipped_and_gaps_refused():
    table = pd.DataFrame([{"Activity": "A", "Kind": None, "Name": "X"},
                          {"Activity": None, "Kind": None, "Name": None},
                          {"Activity": "A", "Kind": "role", "Name": "X"}])
    # A blank kind is a role; the duplicate is dropped.
    assert aw.from_frame(table) == {"rows": [["A", "role", "X"]]}
    with pytest.raises(ValueError, match="Row 1"):
        aw.from_frame(pd.DataFrame([{"Activity": "A", "Kind": "role",
                                     "Name": ""}]))
    with pytest.raises(ValueError, match="could not be read"):
        aw.from_frame(pd.DataFrame([{"Activity": "A", "Kind": "team",
                                     "Name": "X"}]))


def test_the_inventory_and_options_follow_the_log_and_the_rename():
    inv = aw.inventory(_log(), {"a": "A"})
    assert inv["activities"] == ["A", "B"]
    assert inv["roles"] == ["Clerk", "Boss"]
    assert inv["resources"] == ["ann", "bob", "7"]
    extra = {"rows": [["Gone", "resource", "zed"]]}
    assert aw.activity_options(inv, extra) == ["A", "B", "Gone"]
    assert aw.name_options(inv, extra)[-1] == "zed"
    inv2 = aw.inventory(_log().drop(columns=["org:role"]))
    assert inv2["roles"] == []


def test_suggested_reads_the_renamed_log():
    got = aw.suggested(_log(), 50.0, {"a": "A"})
    assert got == {"rows": [["A", "role", "Clerk"], ["B", "role", "Boss"],
                            ["B", "role", "Clerk"]]}
    assert aw.merged(PERMS, got)["rows"][:3] == PERMS["rows"]
    assert ["B", "role", "Clerk"] in aw.merged(PERMS, got)["rows"]


def test_for_log_translates_only_behind_the_privacy_step():
    from pm4py_ucm.util.privacy import pseudonymise
    assert aw.for_log(PERMS, None) == PERMS
    assert aw.for_log(None, None) is None
    _, mapping = pseudonymise(_log(), cases=True, resources=True,
                              roles=False)
    out = aw.for_log(PERMS, mapping)
    assert out["rows"][0] == ["A", "role", "Clerk"]
    assert out["rows"][1][2] != "ann" and out["rows"][1][2].startswith(
        "Resource")


def test_as_json_is_stable():
    assert aw.as_json(PERMS) == aw.as_json(dict(PERMS))
    assert aw.as_json(None) == '{"rows": []}'
