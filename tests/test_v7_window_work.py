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
    }
    monkeypatch.setattr(st, "session_state", state)
    projects_log._accept_log_bytes("b.csv", b"case,activity,time\n1,A,2026-01-01\n")
    for gone in ("_draft::cm::cfg_cost_model", "_draft::cal::cfg_calendar",
                 "_draft::split::cfg_split_attr", "_cm_rows",
                 "_cm_roles_df_3", "_cal_week_in_2", "_auth_df_1"):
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
