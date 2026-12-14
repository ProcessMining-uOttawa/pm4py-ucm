"""The app's windows and views drawn by themselves (Streamlit's test
harness, #312 and #313).

A window or a view that left the app script is a module with a function
that takes what it needs. These tests draw each one from a few lines, on a
small log, with no app around it.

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


# ---- the Organisation view (#313) ----------------------------------------------

ORGANISATION = """
import hashlib
import streamlit as st
from ucm_app import organisation_ui as ui
from ucm_app.inputs import OpenLog

ss = st.session_state
data = ss["data"]
ui.view(ui.Inputs(
    log=OpenLog(
        log_bytes=data, log_kind="csv", csv_columns=tuple(ss["cols"]),
        log_hash=hashlib.sha256(data).hexdigest()[:16],
        log_name="cases.csv", filter_spec=()),
    mined={"jucm": b"<urn/>", "repaired_paths": None},
    noise_threshold=0.2, prune_spec=(),
    resource_attribute=ss.get("performer", "org:resource"),
    cost_columns=(), log_cost_columns=(), currency="",
    clock_calendar_json="", split_attribute=ss.get("split")))
"""


def _organisation(**session):
    at = AppTest.from_string(ORGANISATION, default_timeout=300)
    at.session_state["data"] = _csv()
    at.session_state["cols"] = list(COLS)
    for key, value in session.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _asked_for_the_network():
    """The session key the view sets for this log (by name: the harness's
    session has no list of its keys in every Streamlit version)."""
    import hashlib
    from ucm_app.mining import _handover_flag
    return _handover_flag(hashlib.sha256(_csv()).hexdigest()[:16])


def test_the_organisation_view_imports_without_the_app():
    """The goal #313 measures: the module of a view imports by itself."""
    import importlib
    ui = importlib.import_module("ucm_app.organisation_ui")
    assert callable(ui.view)
    # The open log is the record every view shares; the rest is the
    # view's own.
    assert ui.Inputs._fields == (
        "log", "mined", "noise_threshold", "prune_spec",
        "resource_attribute", "cost_columns", "log_cost_columns",
        "currency", "clock_calendar_json", "split_attribute")


def test_the_organisation_view_draws_from_what_it_is_handed():
    at = _organisation()
    shown = {m.label: m.value for m in at.metric}
    # River, Lake, Hill and Pond: one performer per activity.
    assert shown["Performers"] == "4"
    assert int(shown["Hand-offs"].replace(",", "")) > 0
    # Opening the view is the request to mine the network, for this log.
    assert at.session_state[_asked_for_the_network()] is True
    assert any("Rates & calendar" in tab.label for tab in at.tabs)


def test_the_organisation_view_says_what_it_cannot_do():
    at = _organisation(performer="")
    assert any("needs a performer attribute" in i.value for i in at.info)
    assert not at.metric
    at = _organisation(split="case:region")
    assert any("Not available on a split model" in i.value for i in at.info)
    assert _asked_for_the_network() not in at.session_state
