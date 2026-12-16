"""The Open window's wide layout (#183): its pure helpers and the sample."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pandas as pd
import pm4py

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "web"))

from pm4py_ucm import wide_layout_from_dict, wide_to_long  # noqa: E402
from pm4py_ucm.util.wide import layout_missing_columns  # noqa: E402
from ucm_app import wide as W  # noqa: E402
from ucm_app.constants import _CSV_AUTOPICK, _SAMPLES_DIR  # noqa: E402

SAMPLE = _SAMPLES_DIR / "ClaimsWide.csv"
LAYOUT = _SAMPLES_DIR / "ClaimsWide.wide.json"
ACTIVITY_NAMES = _CSV_AUTOPICK[1][1]


def test_file_names():
    assert W.stem("claims.csv") == "claims"
    assert W.stem("C:\\data\\claims.xlsx") == "claims"
    assert W.stem("claims.csv.gz") == "claims"
    assert W.layout_file_name("claims.parquet") == "claims.wide.json"
    assert W.converted_name("claims.csv") == "claims_events.csv"


def test_the_sample_is_found_wide_and_the_long_samples_are_not():
    head = pd.read_csv(SAMPLE, nrows=50)
    assert W.looks_wide(head, ACTIVITY_NAMES)
    for stem in ("Procure-to-Pay", "RefundProcess", "devlog"):
        h = pd.read_csv(_SAMPLES_DIR / f"{stem}.csv", nrows=50)
        assert not W.looks_wide(h, ACTIVITY_NAMES), stem


def test_date_columns_and_case_guess_on_the_sample():
    head = pd.read_csv(SAMPLE, nrows=200)
    dates = W.timestamp_columns(head)
    assert set(dates) == {"submitted_at", "assessment_started",
                          "assessed_at", "approved_at", "rejected_at",
                          "paid_at"}
    assert "amount" not in dates            # a number is not a date here
    assert W.case_guess(list(head.columns), head, dates) == "claim_id"


def test_the_samples_layout_fits_it():
    lay = wide_layout_from_dict(json.loads(LAYOUT.read_text("utf-8")))
    assert LAYOUT.name == W.layout_file_name(SAMPLE.name)
    assert layout_missing_columns(lay, pd.read_csv(SAMPLE, nrows=1).columns) \
        == []
    assert W.long_mapping({}, lay["milestones"]) == (
        "case:concept:name", "concept:name", "time:timestamp", "",
        "org:resource", False, "start_timestamp")
    assert W.long_mapping({}, [{"column": "x"}]) == (
        "case:concept:name", "concept:name", "time:timestamp", "", "")


def test_milestone_rows_keep_edits_and_default_the_rest():
    rows = W.milestone_rows(["paid_at", "x"], {"paid_at": {
        "activity": "Pay", "resource": "by", "start": None}})
    assert rows == [
        {"column": "paid_at", "activity": "Pay", "resource": "by",
         "start": ""},
        {"column": "x", "activity": "x", "resource": "", "start": ""}]


def _tree(log):
    return str(pm4py.discover_process_tree_inductive(
        log, noise_threshold=0.2))


def test_the_converted_csv_mines_the_same_model():
    """The app opens the converted CSV as an ordinary log: read back, it
    gives the same events and mines the same tree as the conversion."""
    lay = wide_layout_from_dict(json.loads(LAYOUT.read_text("utf-8")))
    log = wide_to_long(pd.read_csv(SAMPLE), lay["case"], lay["milestones"])
    back = pd.read_csv(io.BytesIO(W.to_csv_bytes(log)))
    back = pm4py.format_dataframe(back, case_id="case:concept:name",
                                  activity_key="concept:name",
                                  timestamp_key="time:timestamp")
    assert len(back) == len(log) == 1443
    assert _tree(back) == _tree(pm4py.format_dataframe(
        log, case_id="case:concept:name", activity_key="concept:name",
        timestamp_key="time:timestamp"))
    # Ties (fast-tracked claims approved and paid in one minute) keep the
    # milestone order through the CSV.
    fast = back[back["org:resource"] == "Auto"]["case:concept:name"].iloc[0]
    assert back[back["case:concept:name"] == fast]["concept:name"].tolist() \
        == ["submitted", "approved", "paid"]
