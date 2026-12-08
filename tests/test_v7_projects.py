"""Opening projects in the real V7 app (Streamlit's test harness).

Opening a project feeds the app's ``pending_project`` queue (what the Open
window does after the file is chosen), runs the app, and reads the document
Save would write (``_proj_doc``). They hold what a unit test of one
function cannot: that opening project B replaces project A, that an
immediate re-save keeps what was opened, and that the rates window prices
what the project holds. From the external review that followed PR #251.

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

from sessions import LogRef, ProjectDoc  # noqa: E402
from sessions.io import load, save_bundle  # noqa: E402

APP = ROOT / "web" / "ucm_app" / "app.py"
COLS = ["case", "step", "end", "", "worker", False, "start"]
CSV = (b"case,step,end,worker,start,case:region\n"
       b"001,A,2026-03-02 12:00,River,2026-03-02 10:00,North\n"
       b"002,A,2026-03-02 12:00,River,2026-03-02 10:00,South\n")


def _rich(name="cases.csv"):
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import BusinessCalendar
    cal = BusinessCalendar(
        week={0: "09:00-17:00"}, timezone="Europe/Paris",
        shifts={"Short": {"week": "Mon 11:00-12:00", "holidays": False}},
        assign=[("resource", "River", "Short")]).to_dict()
    model = CostModel(rows=[["default", "", 10],
                            ["resource", "River", 35]]).to_dict()
    model["hours"] = "calendar"
    return ProjectDoc(LogRef("upload", name, "csv", "", COLS), {
        "cost_model": model, "business_calendar": cal, "clock": "working",
        "currency": "CAD",
        "filter_spec": [["rename_map", [["A", "Reviewed"]]]],
        "family_attrs": ["case:region"],
        "family_include_values": [["case:region", ["North"]]]})


def _harness():
    source = f"""import runpy
import streamlit as st
out = runpy.run_path({str(APP)!r})
if out.get('_proj_doc') is not None:
    st.session_state['saved_doc'] = out['_proj_doc'].to_dict()
"""
    return AppTest.from_string(source, default_timeout=120)


def _open(at, doc, data, source="upload", name=None):
    """Open ``doc`` with its log as the Open window does, run, and return
    the document Save would write."""
    loaded, (lname, payload) = load(save_bundle(doc, name or doc.log.name,
                                                data))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=lname,
        log_source=source, csv_columns=loaded.log.csv_columns)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at.session_state["saved_doc"]


@pytest.fixture(scope="module")
def a_then_b():
    at = _harness()
    a = _open(at, _rich("RefundProcess.csv"), CSV)
    b_doc = ProjectDoc(_rich("RefundProcess.csv").log, {
        "clock": "wall", "currency": "", "cost_model": None,
        "business_calendar": None, "filter_spec": []})
    b = _open(at, b_doc, CSV)
    return a, b


@pytest.mark.parametrize("field,expected", [
    ("cost_model", None), ("business_calendar", None), ("filter_spec", []),
    ("family_attrs", []), ("family_include_values", None),
    ("currency", ""), ("clock", "wall")])
def test_opening_b_replaces_what_a_set(a_then_b, field, expected):
    """B states no rates, calendar, renames or family: A's must not stay."""
    a, b = (d["config"] for d in a_then_b)
    assert a[field] != expected
    assert b[field] == expected


def test_an_immediate_resave_keeps_the_family_selection(a_then_b):
    """Saved before the Family view is opened, the value selection was
    written as null and an export lost the North restriction."""
    assert a_then_b[0]["config"]["family_include_values"] == [
        ["case:region", ["North"]]]


def test_an_upload_named_like_a_sample_stays_an_upload(a_then_b):
    """RefundProcess.csv is a bundled sample's name; these bytes are not
    the sample, so a settings-only resume must ask for the user's file."""
    assert a_then_b[0]["log"]["source"] == "upload"


def test_the_sample_itself_is_saved_as_a_sample():
    """The control: the bundled sample's own bytes stay a sample."""
    sample = ROOT / "web" / "samples" / "RefundProcess.csv"
    if not sample.exists():
        pytest.skip("bundled sample not present")
    doc = ProjectDoc(LogRef("sample", sample.name, "csv", "",
                            ["Case ID", "Activity", "Timestamp", "",
                             "Resource"]), {})
    saved = _open(_harness(), doc, sample.read_bytes(), source="sample")
    assert saved["log"]["source"] == "sample"


def test_the_rates_window_prices_with_a_dated_default():
    """Defaults of 10/h and, from January 2026, 50/h: two hours in March
    cost 100. The window kept only the undated default (20)."""
    from pm4py_ucm.algo.cost_model import CostModel
    doc = _rich()
    doc.config["cost_model"] = CostModel.from_csv(
        "kind,name,rate_per_hour,valid_from\n"
        "default,,10,\ndefault,,50,2026-01-01\n").to_dict()
    one = (b"case,step,end,worker,start\n"
           b"001,A,2026-03-02 12:00,River,2026-03-02 10:00\n")
    at = AppTest.from_file(str(APP), default_timeout=120)
    loaded, (name, payload) = load(save_bundle(doc, doc.log.name, one))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=name,
        log_source="upload", csv_columns=loaded.log.csv_columns)
    at.run()
    assert not at.exception
    at.session_state["_cm_requested"] = True
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    checks = [e.value for e in at.info
              if "model prices the whole log" in e.value]
    assert len(checks) == 1, [e.value for e in at.info]
    assert "100.00" in checks[0], checks[0]
    assert any("50/h from 2026-01-01" in c.value for c in at.caption)


@pytest.mark.parametrize("ids", [["001", "002"], ["1999", "2026"]])
def test_the_app_keeps_case_ids_that_look_like_years(ids):
    """pm4py.format_dataframe parses every text column it can as dates."""
    from ucm_app import logdata
    csv = ("case,step,end\n" + "".join(
        f"{c},A,2026-03-0{i + 1} 12:00\n" for i, c in enumerate(ids))).encode()
    df = logdata._load_log_df(csv, "csv", ("case", "step", "end", "", ""),
                              f"years-{ids[0]}")
    assert sorted(df["case:concept:name"].astype(str)) == ids

