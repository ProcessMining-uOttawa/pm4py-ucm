"""Wide logs (#183): one row per case, a timestamp column per milestone."""
import json

import pandas as pd
import pytest

from pm4py_ucm import wide_layout, wide_layout_from_dict, wide_to_long
from pm4py_ucm.util.wide import layout_missing_columns, milestone_activity


def _claims():
    return pd.DataFrame({
        "claim_id": ["C-001", "C-002", "C-003"],
        "channel": ["Web", "Phone", "Web"],
        "submitted_at": ["2026-03-01 09:12", "2026-03-01 11:40",
                         "2026-03-02 08:00"],
        "assessed_at": ["2026-03-02 14:00", None, "2026-03-02 08:00"],
        "paid_at": ["2026-03-09 16:05", "2026-03-07 12:00", ""],
    })


MS = ["submitted_at", "assessed_at", "paid_at"]


def test_one_event_per_filled_cell_and_empty_cells_skip():
    log, rep = wide_to_long(_claims(), "claim_id", MS, return_report=True)
    assert list(log.columns[:3]) == ["case:concept:name", "concept:name",
                                     "time:timestamp"]
    traces = log.groupby("case:concept:name", sort=False)["concept:name"] \
        .apply(list).to_dict()
    assert traces["C-001"] == ["submitted", "assessed", "paid"]
    assert traces["C-002"] == ["submitted", "paid"]          # skipped
    assert traces["C-003"] == ["submitted", "assessed"]      # blank text
    assert rep["events"] == 7 and rep["cases"] == 3 and rep["skipped"] == 2
    assert pd.api.types.is_datetime64_any_dtype(log["time:timestamp"])


def test_other_columns_become_case_attributes():
    log, rep = wide_to_long(_claims(), "claim_id", MS, return_report=True)
    assert rep["attributes"] == ["channel"]
    assert (log.loc[log["case:concept:name"] == "C-002", "channel"]
            == "Phone").all()
    assert "submitted_at" not in log.columns


def test_ties_keep_milestone_order_and_are_counted():
    # C-003 is submitted and assessed at the same minute.
    log, rep = wide_to_long(_claims(), "claim_id", MS, return_report=True)
    assert rep["tied_cases"] == 1
    c3 = log[log["case:concept:name"] == "C-003"]["concept:name"].tolist()
    assert c3 == ["submitted", "assessed"]
    # Reversed milestone order, reversed tie order.
    log2 = wide_to_long(_claims(), "claim_id", list(reversed(MS)))
    c3 = log2[log2["case:concept:name"] == "C-003"]["concept:name"].tolist()
    assert c3 == ["assessed", "submitted"]


def test_events_follow_time_not_column_order():
    df = _claims()
    df.loc[0, "assessed_at"] = "2026-03-10 09:00"           # after paid
    log = wide_to_long(df, "claim_id", MS)
    c1 = log[log["case:concept:name"] == "C-001"]["concept:name"].tolist()
    assert c1 == ["submitted", "paid", "assessed"]


def test_interval_milestone_and_per_milestone_resource():
    df = _claims().assign(
        assessment_started=["2026-03-02 10:00", None, "2026-03-01 23:00"],
        assessed_by=["Ann", None, "Bob"])
    ms = ["submitted_at",
          {"column": "assessed_at", "activity": "Assess",
           "start": "assessment_started", "resource": "assessed_by"},
          "paid_at"]
    log = wide_to_long(df, "claim_id", ms)
    row = log[(log["case:concept:name"] == "C-001")
              & (log["concept:name"] == "Assess")].iloc[0]
    assert row["start_timestamp"] == pd.Timestamp("2026-03-02 10:00")
    assert row["org:resource"] == "Ann"
    # Milestones without a start or a resource have none.
    sub = log[log["concept:name"] == "submitted"]
    assert sub["start_timestamp"].isna().all()
    assert sub["org:resource"].isna().all()
    # The helper columns are not case attributes.
    assert "assessed_by" not in log.columns
    assert "assessment_started" not in log.columns


def test_unreadable_cells_are_reported_not_hidden():
    df = _claims()
    df.loc[1, "paid_at"] = "soon"
    log, rep = wide_to_long(df, "claim_id", MS, return_report=True)
    assert rep["unparsed"] == {"paid_at": 1}
    assert "paid" not in log[log["case:concept:name"] == "C-002"][
        "concept:name"].tolist()


def test_dayfirst_and_datetime_and_excel_serial_columns():
    df = pd.DataFrame({"id": ["a"], "x": ["03/06/2024 10:00"],
                       "y": [pd.Timestamp("2024-06-04 09:00")],
                       "z": [45450.5]})                    # 2024-06-07 12:00
    log = wide_to_long(df, "id", ["x", "y", "z"], dayfirst=True)
    assert log["time:timestamp"].tolist() == [
        pd.Timestamp("2024-06-03 10:00"), pd.Timestamp("2024-06-04 09:00"),
        pd.Timestamp("2024-06-07 12:00")]


def test_rows_without_a_case_id_are_left_out():
    df = _claims()
    df.loc[2, "claim_id"] = None
    log = wide_to_long(df, "claim_id", MS)
    assert set(log["case:concept:name"]) == {"C-001", "C-002"}


def test_bad_arguments():
    with pytest.raises(KeyError):
        wide_to_long(_claims(), "claim_id", ["nope"])
    with pytest.raises(ValueError):
        wide_to_long(_claims(), "claim_id", [])
    with pytest.raises(ValueError):
        wide_to_long(_claims(), "submitted_at", MS)


@pytest.mark.parametrize("header,activity", [
    ("approved_at", "approved"), ("Paid Date", "Paid"),
    ("submitted_on", "submitted"), ("ship-ts", "ship"),
    ("Order Created Timestamp", "Order Created"), ("at", "at"),
    ("Status", "Status")])
def test_activity_names_from_headers(header, activity):
    assert milestone_activity(header) == activity


def test_layout_round_trips_through_json():
    lay = wide_layout("claim_id", ["submitted_at",
                                   {"column": "paid_at", "activity": "Pay"}],
                      dayfirst=True, sheet="Claims")
    back = wide_layout_from_dict(json.loads(json.dumps(lay)))
    assert back == lay
    assert back["milestones"][0]["activity"] == "submitted"
    assert layout_missing_columns(back, ["claim_id", "submitted_at"]) == [
        "paid_at"]
    with pytest.raises(ValueError):
        wide_layout_from_dict({"format": "something else"})
    with pytest.raises(ValueError):
        wide_layout_from_dict({**lay, "version": 99})


def test_the_long_log_mines():
    import pm4py
    log = wide_to_long(_claims(), "claim_id", MS)
    tree = pm4py.discover_process_tree_inductive(log)
    assert {l.label for l in tree._get_leaves() if l.label} == {
        "submitted", "assessed", "paid"}
