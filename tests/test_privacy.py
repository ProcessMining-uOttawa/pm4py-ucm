"""Pseudonymisation (#186): the library function and the helpers that carry
filters across the switch."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

from pm4py_ucm import pseudonymise  # noqa: E402
from pm4py_ucm.util.privacy import (  # noqa: E402
    REFERENCE_WEEK, shift_time_text, translate_formula)
from pm4py_ucm.util.timing import case_durations  # noqa: E402


def _log(start=False):
    t = pd.Timestamp("2024-03-13 09:00", tz="UTC")       # a Wednesday
    rows = [  # case, act, hours, resource, role, Channel, amount, Name
        ("C-77", "A", 5, "ann", "clerk", "Web", 10.0, "Ann Smith"),
        ("C-77", "B", 6, "bob", "boss", "Web", 10.0, "Ann Smith"),
        ("C-12", "A", 0, "bob", "clerk", "Phone", 500.0, "Joe Bloggs"),
        ("C-12", "B", 3, "bob", "boss", "Phone", 500.0, "Joe Bloggs"),
        ("C-12", "C", 4, "cy", "boss", "Phone", 500.0, "Joe Bloggs"),
        ("C-40", "A", 1, None, "clerk", "Web", 70.0, "Kim Lee"),
    ]
    df = pd.DataFrame(rows, columns=[
        "case:concept:name", "concept:name", "h", "org:resource", "org:role",
        "case:Channel", "case:amount", "case:Name"])
    df["time:timestamp"] = [t + pd.Timedelta(hours=h) for h in df.pop("h")]
    if start:
        df["start_timestamp"] = df["time:timestamp"] - pd.Timedelta(
            minutes=30)
    return df


def test_cases_by_start_resources_by_count():
    out, m = pseudonymise(_log())
    assert list(out["case:concept:name"]) == ["Case 3", "Case 3", "Case 1",
                                              "Case 1", "Case 1", "Case 2"]
    # bob 3 events, then ann and cy (1 each) in order of first appearance.
    assert list(out["org:resource"])[:5] == ["Resource 2", "Resource 1",
                                             "Resource 1", "Resource 1",
                                             "Resource 3"]
    assert pd.isna(out["org:resource"].iloc[5])          # missing stays so
    assert list(out["org:role"]) == list(_log()["org:role"])   # roles kept
    assert set(m["column"]) == {"case:concept:name", "org:resource"}
    assert dict(zip(m["original"], m["pseudonym"]))["C-12"] == "Case 1"
    assert list(out.index) == list(_log().index)


def test_deterministic_and_independent_of_row_order():
    a, ma = pseudonymise(_log(), roles=True)
    b, mb = pseudonymise(_log(), roles=True)
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_frame_equal(ma, mb)
    shuffled = _log().sample(frac=1.0, random_state=1)
    c, mc = pseudonymise(shuffled)
    assert dict(zip(mc["original"], mc["pseudonym"]))["C-12"] == "Case 1"


def test_no_pseudonym_is_derived_from_the_original():
    out, _m = pseudonymise(_log(), roles=True,
                           attributes={"case:Channel": "pseudonymise"})
    cells = set(out.astype(str).to_numpy().ravel())
    for original in ("C-77", "C-12", "ann", "bob", "clerk", "Phone"):
        assert original not in cells
    assert set(out["case:Channel"]) == {"Channel 1", "Channel 2"}


def test_attribute_actions():
    out, _m = pseudonymise(_log(), attributes={
        "case:Name": "drop", "case:Channel": "pseudonymise",
        "case:amount": "bin", "org:resource": "drop"})
    assert "case:Name" not in out.columns
    assert "org:resource" in out.columns        # core columns: own switches
    assert out["case:amount"].nunique() <= 5
    assert all("–" in v for v in out["case:amount"])
    with pytest.raises(ValueError):
        pseudonymise(_log(), attributes={"case:Name": "hide"})


@pytest.mark.parametrize("start", [False, True], ids=["atomic", "interval"])
def test_time_shift_keeps_every_duration_and_weekday(start):
    log = _log(start)
    out, m = pseudonymise(log, cases=False, resources=False, time_shift=True)
    weeks = m.attrs["weeks"]
    assert weeks and m.iloc[-1]["column"] == "(time shift)"
    first = out["start_timestamp" if start else "time:timestamp"].min()
    ref = pd.Timestamp(REFERENCE_WEEK, tz="UTC")
    assert ref <= first < ref + pd.Timedelta(weeks=1)
    assert (out["time:timestamp"].dt.dayofweek
            == log["time:timestamp"].dt.dayofweek).all()
    assert (case_durations(out) == case_durations(log)).all()
    if start:
        assert ((out["time:timestamp"] - out["start_timestamp"])
                == (log["time:timestamp"] - log["start_timestamp"])).all()


def test_translate_formula_both_ways():
    _out, m = pseudonymise(_log(), attributes={"case:Channel": "pseudonymise"})
    expr = 'attr("Channel") == "Web" and "Phone" != attr("Channel") ' \
           'and attr("Other") == "Web" and contains("A")'
    there = translate_formula(expr, m)
    assert there == ('attr("Channel") == "Channel 1" and "Channel 2" != '
                     'attr("Channel") and attr("Other") == "Web" and '
                     'contains("A")')
    assert translate_formula(there, m, reverse=True) == expr
    assert translate_formula('attr("Channel") == "Fax"', m) == \
        'attr("Channel") == "Fax"'


def test_shift_time_text():
    assert shift_time_text("2024-03-13 00:00:00", -2) == "2024-02-28 00:00:00"
    assert shift_time_text(None, 3) is None
    assert shift_time_text("2024-03-13 00:00:00", 0) == "2024-03-13 00:00:00"
