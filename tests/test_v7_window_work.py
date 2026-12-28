"""A window's draft and its working tables do not outlive the log they were
made on (#315): taking another log drops them, and keeps the committed
settings, the generation counters and the requests to open a window."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))

from ucm_app import projects_log  # noqa: E402


def test_another_log_drops_the_windows_working_copies(monkeypatch):
    import streamlit as st
    state = {
        "log_hash": "old", "log_name": "a.csv",
        "_draft::cm::cfg_cost_model": {"rows": [["role", "Clerk", 30]]},
        "_draft::cal::cfg_calendar": {"week": {}},
        "_draft::split::cfg_split_attr": "Channel",
        "_cm_rows": [["role", "Clerk", 30]], "_cm_roles_df_3": "table",
        "_cal_week_in_2": "table", "_auth_df_1": "table",
        "_cm_gen": 3, "_cal_gen": 2, "_auth_gen": 1,
        "_cal_requested": True,
        "cfg_cost_model": {"rows": [["role", "Clerk", 30]]},
        "_keep::cfg_cost_model": {"rows": [["role", "Clerk", 30]]},
        # Stated about the process of the log before, and not shown.
        "cfg_target": {"hours": 5}, "cfg_measurements": {"columns": []},
        "cfg_dependencies": {"rows": []},
        "cfg_route_rules": {"rules": []},
    }
    monkeypatch.setattr(st, "session_state", state)
    projects_log._accept_log_bytes("b.csv", b"case,activity,time\n1,A,2026-01-01\n")
    for gone in ("_draft::cm::cfg_cost_model", "_draft::cal::cfg_calendar",
                 "_draft::split::cfg_split_attr", "_cm_rows",
                 "_cm_roles_df_3", "_cal_week_in_2", "_auth_df_1",
                 "cfg_target", "cfg_measurements", "cfg_dependencies",
                 "cfg_route_rules"):
        assert gone not in state, gone
    for kept in ("_cm_gen", "_cal_gen", "_auth_gen", "_cal_requested",
                 "cfg_cost_model", "_keep::cfg_cost_model"):
        assert kept in state, kept
    assert state["log_name"] == "b.csv"


def test_the_same_log_again_keeps_them(monkeypatch):
    import hashlib
    import streamlit as st
    data = b"case,activity,time\n1,A,2026-01-01\n"
    state = {"log_hash": hashlib.sha256(data).hexdigest()[:16],
             "log_name": "a.csv", "_draft::cm::cfg_cost_model": {}}
    monkeypatch.setattr(st, "session_state", state)
    projects_log._accept_log_bytes("a.csv", data)
    assert "_draft::cm::cfg_cost_model" in state


def test_after_a_protected_log_one_policy_holds(monkeypatch):
    """Codex's review of #357: the protected branch used to remove the
    generation counters and the open requests that the general rule
    keeps. Now it drops the committed values (and their mirrors), and the
    working copies go by the general rule."""
    import streamlit as st
    state = {
        "log_hash": "old", "log_name": "a.csv",
        "flt_committed": {"pseudonymise": [["resources", True]]},
        "cfg_cost_model": {"rows": [["role", "Clerk", 30]]},
        "_keep::cfg_cost_model": {"rows": [["role", "Clerk", 30]]},
        "cfg_calendar": {"week": {}}, "_keep::cfg_calendar": {"week": {}},
        "cfg_permissions": {"rows": [["A", "role", "Clerk", True]]},
        "_keep::cfg_permissions": {"rows": [["A", "role", "Clerk", True]]},
        "_draft::cm::cfg_cost_model": {}, "_cm_rows": [], "_auth_df_2": 1,
        "_cm_gen": 4, "_auth_gen": 2, "_cm_requested": True,
    }
    monkeypatch.setattr(st, "session_state", state)
    projects_log._accept_log_bytes("b.csv", b"case,activity,time\n1,A,2026-01-01\n")
    for gone in ("cfg_cost_model", "_keep::cfg_cost_model", "cfg_calendar",
                 "_keep::cfg_calendar", "cfg_permissions",
                 "_keep::cfg_permissions", "_draft::cm::cfg_cost_model",
                 "_cm_rows", "_auth_df_2", "flt_committed"):
        assert gone not in state, gone
    for kept in ("_cm_gen", "_auth_gen", "_cm_requested"):
        assert kept in state, kept
    assert state["_protected_settings_dropped"] == (
        "cfg_cost_model", "cfg_calendar", "cfg_permissions")
