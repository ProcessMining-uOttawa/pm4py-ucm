"""The app's windows drawn by themselves (Streamlit's test harness, #312).

A window that left the app script is a module with a function that takes
what it needs. These tests draw each one from a few lines, on a small log,
with no app around it: its tabs, its draft and what Apply commits.

Needs Streamlit and the app's requirements: CI runs this file in the
``v7-app`` job.
"""
import sys
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ucm_app import filterwin as fw  # noqa: E402  (no streamlit)

from test_v7_tutorial import COLS, _csv  # noqa: E402

#: The Filters window on the 37 cases: what the script hands it is built
#: here from the same cached functions.
FILTERS = """
import hashlib
import streamlit as st
from ucm_app import filterwin as fw, filterwin_ui as ui
from ucm_app.logdata import _log_filter_options

ss = st.session_state
data, cols = ss["data"], tuple(ss["cols"])
fh = hashlib.sha256(data).hexdigest()[:16]
acts, dmin, dmax, n_cases, n_events = _log_filter_options(
    data, "csv", cols, (), fh, ())
if ss.pop("open", False):
    ui.open_drafts()
ui.window({
    "log_bytes": data, "log_kind": "csv", "csv_columns": cols,
    "file_hash": fh, "rename_map": {}, "log_name": "cases.csv",
    "base_spec": fw.build_spec({}, None, None, None),
    "n_acts": len(acts), "activities": tuple(acts),
    "dmin": dmin, "dmax": dmax, "privacy": (),
})
"""


def _filters(**session):
    at = AppTest.from_string(FILTERS, default_timeout=120)
    at.session_state["data"] = _csv()
    at.session_state["cols"] = list(COLS)
    at.session_state["open"] = True
    for key, value in session.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_the_filters_window_draws_its_tabs_from_a_context():
    at = _filters()
    assert len(at.get("dialog")) == 1
    keys = {b.key for b in at.button}
    assert {f"fw_nav_{tid}" for tid in fw.TAB_IDS} <= keys
    assert {"fw_reset", "fw_cancel", "fw_apply"} <= keys
    # Opening seeded a draft from what is committed: nothing here.
    draft = at.session_state[fw.DRAFT]
    assert draft["filters"] == {} and draft["activity_cap"] is None
    assert at.session_state[fw.TAB] == fw.TAB_IDS[0]
    assert "cases.csv: 4 activities" in " ".join(c.value for c in at.caption)


def test_each_tab_of_the_filters_window_draws():
    for tid in fw.TAB_IDS:
        at = _filters(**{fw.TAB: tid})
        assert at.session_state[fw.TAB] == tid
        assert len(at.get("dialog")) == 1, tid


def _edited(**session):
    """The window open on a draft that differs from what is committed:
    one variant kept in the draft, two committed. (The lines above draw
    the window on every run, so a draft is seeded again after a button;
    the app draws it only in the run that asks for it.)"""
    draft = {"filters": {"variant_ranks": (1, 1)}, "activity_cap": None,
             "variant_cap": None, "min_group": 7}
    return _filters(open=False, **{fw.COMMITTED: {"variant_ranks": (1, 2)},
                                   fw.DRAFT: draft, fw.TAB: "variants"},
                    **session)


def test_apply_commits_the_draft():
    at = _edited()
    at.button(key="fw_apply").click().run()
    ss = at.session_state
    assert dict(ss[fw.COMMITTED]) == {"variant_ranks": (1, 1)}
    assert ss["cfg_privacy_min_group"] == 7


def test_cancel_commits_nothing():
    at = _edited(cfg_privacy_min_group=5)
    at.button(key="fw_cancel").click().run()
    ss = at.session_state
    assert dict(ss[fw.COMMITTED]) == {"variant_ranks": (1, 2)}
    assert ss["cfg_privacy_min_group"] == 5


def test_reset_clears_the_draft_and_commits_nothing():
    committed = {"variant_ranks": (1, 2)}
    at = _filters(**{fw.COMMITTED: dict(committed)})
    at.button(key="fw_reset").click().run()
    ss = at.session_state
    assert ss[fw.DRAFT]["filters"] == {}
    assert dict(ss[fw.COMMITTED]) == committed
