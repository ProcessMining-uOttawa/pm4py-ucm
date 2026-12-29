"""The dashboards bridge's answer, when it reaches the app in the run of
another bridge's fragment (Streamlit's page sends the answers of one tick
as one request, for the first one's fragment)."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))


def _app():
    import streamlit as st
    from ucm_app.projects_ui import _take_waiting_dashboards_answer
    st.session_state["runs"] = st.session_state.get("runs", 0) + 1
    _take_waiting_dashboards_answer()


def _run(answer, pending=True):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_function(_app, default_timeout=60)
    at.session_state["_dash_snapshot_fh"] = "log"
    if answer is not None:
        at.session_state["dashboards_bridge"] = answer
    if pending:
        at.session_state["pending_dashboards"] = {
            "registry": {}, "token": "t1", "storage_key": "log"}
    at.run()
    assert not at.exception
    return at.session_state


def _answer(token="t1", key="log"):
    return {"registry": {"active": "d", "dashboards": [
        {"id": "d", "name": "Wide", "specs": [], "filters": []}]},
        "applied_token": token, "storage_key": key}


def test_a_written_restore_is_acknowledged_once():
    ss = _run(_answer())
    assert "pending_dashboards" not in ss
    assert ss["_dash_gen"] == 1 and ss["runs"] == 2
    assert ss["dashboards_snapshot"]["registry"]["dashboards"][0][
        "name"] == "Wide"


@pytest.mark.parametrize("answer", [
    None, _answer(token=""), _answer(token="t0"), _answer(key="other")])
def test_no_other_answer_acknowledges_it(answer):
    ss = _run(answer)
    assert "pending_dashboards" in ss
    assert "_dash_gen" not in ss and ss["runs"] == 1


def test_with_nothing_to_restore_the_app_does_not_run_again():
    ss = _run(_answer(), pending=False)
    assert "_dash_gen" not in ss and ss["runs"] == 1
