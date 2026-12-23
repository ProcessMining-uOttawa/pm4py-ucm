"""Ending a run early keeps a request that is waiting for it to end.

A widget of a window asks for a rerun of that window; while the app is
still drawing, the request waits in the runner's one slot. ``st.stop``
overwrites that slot, so the request was lost: a project dropped in the
Open window while the start page was still being drawn stayed listed and
was never read (the Safari journey, December 2026).
"""
import ast
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("streamlit")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))


def test_a_windows_request_survives_the_end_of_the_run(monkeypatch):
    from streamlit.commands import execution_control
    from streamlit.runtime.scriptrunner import RerunData, StopException
    from streamlit.runtime.scriptrunner_utils.script_requests import (
        ScriptRequests, ScriptRequestType)
    from ucm_app.ui import _end_run
    requests = ScriptRequests()
    # What ``st.stop`` would reach, so that going back to it fails here.
    monkeypatch.setattr(
        execution_control, "get_script_run_ctx", lambda *a, **k:
        SimpleNamespace(script_requests=requests))
    monkeypatch.setattr(execution_control, "_force_yield_point",
                        lambda: (_ for _ in ()).throw(StopException()))
    requests.request_rerun(RerunData(fragment_id="open-window"))
    assert requests.on_scriptrunner_yield() is None     # it waits
    with pytest.raises(StopException):
        _end_run()
    after = requests.on_scriptrunner_ready()
    assert after.type is ScriptRequestType.RERUN
    assert after.rerun_data.fragment_id_queue == ["open-window"]


def test_the_app_never_calls_st_stop():
    found = [f"{path.name}:{node.lineno}"
             for path in sorted((ROOT / "web" / "ucm_app").glob("*.py"))
             for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
             if isinstance(node, ast.Attribute) and node.attr == "stop"
             and isinstance(node.value, ast.Name) and node.value.id == "st"]
    assert not found, f"use ui._end_run instead of st.stop: {found}"
