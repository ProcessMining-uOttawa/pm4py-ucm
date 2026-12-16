"""Custom role/resource names through real protected project bytes."""

from io import BytesIO
import pandas as pd
import pytest
from pm4py_ucm.algo.cost_model import CostModel, apply_cost_model, MODEL_COST_COLUMN
from pm4py_ucm.util.privacy import pseudonymise
from pm4py_ucm.util.timing import BusinessCalendar
from sessions import LogRef, ProjectDoc
from sessions.privacy import pseudonymised_bundle
from sessions.bundle import read_bundle
from sessions.io import loads


@pytest.mark.parametrize(
    "kind,col", [("resource", "Assigned To"), ("role", "Work Group")]
)
@pytest.mark.parametrize("shift", [False, True])
@pytest.mark.parametrize("typed", [False, True])
def test_custom(kind, col, shift, typed):
    who = 42.0 if typed else "WorkerMarker"
    key = "42" if typed else who
    end = pd.Timestamp("2026-01-05 11:00", tz="UTC")
    df = pd.DataFrame(
        {
            "case:concept:name": ["a", "b"],
            "concept:name": ["A", "A"],
            "time:timestamp": [end, end],
            "start_timestamp": [end - pd.Timedelta(hours=2)] * 2,
            col: [who, None],
        }
    )
    kw = {kind + "_column": col}
    cal = BusinessCalendar(
        week={0: "09:00-17:00"},
        shifts={"Short": {"week": "Mon 10:00-11:00"}},
        assign=[(kind, key, "Short"), (kind, "AbsentMarker", "Short")],
        **kw,
    )
    model = CostModel(
        rows=[[kind, key, 9], [kind, "AbsentMarker", 11]], working_hours=cal, **kw
    )
    opts = [
        ["cases", True],
        ["resources", False],
        ["time_shift", shift],
        ["attributes", [[col, "pseudonymise"]]],
    ]
    cfg = {
        "cost_model": model.to_dict(),
        "business_calendar": cal.to_dict(),
        "filter_spec": [["pseudonymise", opts]],
    }
    doc = ProjectDoc(LogRef("upload", "example.csv", "csv", "", []), cfg)
    private, m = pseudonymise(
        df, resources=False, attributes={col: "pseudonymise"}, time_shift=shift
    )
    project, _, data = read_bundle(
        pseudonymised_bundle(doc, private, m, "example.csv", original_log=df)
    )
    for marker in ("WorkerMarker", "AbsentMarker"):
        assert marker not in project and marker.encode() not in data
    saved = loads(project).config
    received = pd.read_csv(
        BytesIO(data), parse_dates=["time:timestamp", "start_timestamp"]
    )
    alias = received[col].iloc[0]
    assert saved["cost_model"]["rows"][0][1] == alias
    for c in (saved["business_calendar"], saved["cost_model"]["working_hours"]):
        assert c["assign"] == [[kind, alias, "Short"]]
    assert list(model.event_costs(df)) == [9, 0]
    restored = CostModel.from_dict(saved["cost_model"])
    assert list(apply_cost_model(received, restored)[MODEL_COST_COLUMN]) == [9, 0]
