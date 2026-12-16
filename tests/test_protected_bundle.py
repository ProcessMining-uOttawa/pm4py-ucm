"""A protected bundle, reopened: what it names and what it costs (the
recheck of 15 December 2026).

``sessions.privacy.pseudonymised_bundle`` without Streamlit: the bundle is
written, every member is read for the names it must not hold, and the
project it carries is opened again and priced.
"""
import io
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from pm4py_ucm.algo.cost_model import (  # noqa: E402
    MODEL_COST_COLUMN, CostModel, apply_cost_model)
from pm4py_ucm.util.privacy import pseudonymise  # noqa: E402
from pm4py_ucm.util.timing import BusinessCalendar, event_seconds  # noqa: E402
from sessions import LogRef, ProjectDoc  # noqa: E402
from sessions.io import load  # noqa: E402
from sessions.privacy import left_out, pseudonymised_bundle  # noqa: E402


@pytest.mark.parametrize("column", ["org:resource", "staff"])
@pytest.mark.parametrize("shift", [True, False],
                         ids=["dates shifted", "dates kept"])
def test_a_reopened_bundle_names_no_one_and_costs_the_same(column, shift):
    """Three events of an hour: two by River, one by someone really named
    *Resource 1*, which is also the first pseudonym. River has a rate and
    a short shift; a rate and a shift name people who are not in the log.
    Reopened, the bundle holds none of the names, River's events still
    count half an hour at 10 an hour and the third a full hour at 30."""
    t = pd.to_datetime(["2026-03-02 10:00"] * 3, utc=True)
    df = pd.DataFrame({
        "case:concept:name": ["x", "y", "z"], "concept:name": ["A"] * 3,
        "start_timestamp": t, "time:timestamp": t + pd.Timedelta(hours=1),
        column: ["River", "River", "Resource 1"]})
    settings = dict(cases=True, resources=True, time_shift=shift)
    if column == "staff":
        settings["attributes"] = {"staff": "pseudonymise"}
    out, mapping = pseudonymise(df, **settings)
    if "attributes" in settings:
        settings["attributes"] = list(settings["attributes"].items())
    calendar = BusinessCalendar(
        week={0: "09:00-17:00"}, resource_column=column,
        shifts={"Short": {"week": "Mon 10:00-10:30", "holidays": False}},
        assign=[("resource", "River", "Short"),
                ("resource", "Nobody", "Short")])
    model = CostModel(
        rows=[["resource", "River", 10], ["resource", "Resource 1", 30],
              ["resource", "Absent", 40]],
        resource_column=column, working_hours=calendar)
    doc = ProjectDoc(LogRef("upload", "a.csv", "csv", "", []), dict(
        filter_spec=[["pseudonymise", list(settings.items())]],
        cost_model=dict(model.to_dict(), hours="calendar"),
        business_calendar=calendar.to_dict()))
    bundle = pseudonymised_bundle(doc, out, mapping, "a.csv",
                                  original_log=df)
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        for name in archive.namelist():
            data = archive.read(name)
            for marker in (b"River", b"Nobody", b"Absent"):
                assert marker not in data, (name, marker)
    again, (_, data) = load(bundle)
    log = pd.read_csv(io.BytesIO(data),
                      parse_dates=["start_timestamp", "time:timestamp"])
    reopened = BusinessCalendar.from_dict(again.config["business_calendar"])
    assert list(event_seconds(log.start_timestamp, log["time:timestamp"],
                              reopened, frame=log)) == [1800, 1800, 3600]
    assert [r[:3] for r in again.config["cost_model"]["rows"]] == [
        ["resource", log[column][0], 10], ["resource", log[column][2], 30]]
    priced = log if shift else apply_cost_model(
        log, CostModel.from_dict(again.config["cost_model"]))
    assert list(priced[MODEL_COST_COLUMN]) == [5, 5, 30]
    # Stored references, not people: the rate, and the shift assignment
    # in the project's calendar and in the model's own copy of it.
    assert left_out(doc, mapping)["people"] == 3


def test_a_log_with_no_performer_keeps_no_rate_for_anyone():
    """Nothing to map (the log has no resource column), and resources
    protected: a rate for a name cannot be written."""
    df = pd.DataFrame({"case:concept:name": ["c"], "concept:name": ["A"],
                       "time:timestamp": [pd.Timestamp("2026-01-01")]})
    out, mapping = pseudonymise(df, cases=False, resources=True)
    assert len(mapping) == 0
    doc = ProjectDoc(LogRef("upload", "a.csv", "csv", "", []), dict(
        filter_spec=[["pseudonymise", [["cases", False],
                                       ["resources", True]]]],
        cost_model=CostModel(rows=[["resource", "Absent", 40]]).to_dict()))
    bundle = pseudonymised_bundle(doc, out, mapping, "a.csv")
    assert b"Absent" not in zipfile.ZipFile(io.BytesIO(bundle)).read(
        "project.json")
