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


# ---- each case moved by its own random weeks ---------------------------------

def _many(n=60):
    t = pd.Timestamp("2024-03-13 09:00", tz="UTC")
    rows = [(f"c{i}", a, t + pd.Timedelta(hours=7 * i + 2 * k))
            for i in range(n) for k, a in enumerate("ABC")]
    df = pd.DataFrame(rows, columns=["case:concept:name", "concept:name",
                                     "time:timestamp"])
    df["start_timestamp"] = df["time:timestamp"] - pd.Timedelta(minutes=20)
    return df


def _shifts(m):
    rows = m[m["column"] == "(case shift)"]
    return {o: int(p.split()[0]) for o, p in zip(rows["original"],
                                                   rows["pseudonym"])}


def test_case_shift_keeps_each_case_and_stays_within_n():
    log = _many()
    out, m = pseudonymise(log, case_jitter=3, seed=11)
    w = _shifts(m)
    assert set(w) == set(log["case:concept:name"])
    assert all(-3 <= v <= 3 for v in w.values())
    assert len(set(w.values())) > 1                     # not one shift
    # Every event of a case moved by its case's weeks: durations, waits,
    # order and weekdays unchanged.
    moved = out["time:timestamp"] - log["time:timestamp"]
    expect = log["case:concept:name"].map(w) * pd.Timedelta(weeks=1)
    assert (moved == expect).all()
    assert ((out["time:timestamp"] - out["start_timestamp"])
            == (log["time:timestamp"] - log["start_timestamp"])).all()
    mp = dict(zip(log["case:concept:name"], out["case:concept:name"]))
    assert (case_durations(log).rename(index=mp).sort_index()
            == case_durations(out).sort_index()).all()
    assert m.attrs["case_jitter"] == 3


def test_case_shift_is_reproducible_and_numbers_follow_shifted_starts():
    log = _many()
    a, ma = pseudonymise(log, case_jitter=4, seed=5)
    b, mb = pseudonymise(log.sample(frac=1.0, random_state=2),
                         case_jitter=4, seed=5)
    assert _shifts(ma) == _shifts(mb)
    assert _shifts(pseudonymise(log, case_jitter=4, seed=6)[1]) != _shifts(ma)
    starts = a.groupby("case:concept:name")["start_timestamp"].min()
    by_start = list(starts.sort_values(kind="stable").index)
    assert by_start[:5] == ["Case 1", "Case 2", "Case 3", "Case 4", "Case 5"]
    # The numbers are not the original start order any more.
    names = dict(zip(log["case:concept:name"], a["case:concept:name"]))
    assert [names[f"c{i}"] for i in range(10)] != [f"Case {i}" for i in
                                                   range(1, 11)]


def test_case_shift_on_top_of_the_whole_log_shift():
    log = _many()
    only, m1 = pseudonymise(log, time_shift=True)
    both, m2 = pseudonymise(log, time_shift=True, case_jitter=2, seed=3)
    w = _shifts(m2)
    assert m1.attrs["weeks"] == m2.attrs["weeks"]
    moved = both["time:timestamp"] - only["time:timestamp"]
    assert (moved == log["case:concept:name"].map(w)
            * pd.Timedelta(weeks=1)).all()


def test_the_spec_keeps_the_seed_only_with_a_case_shift():
    from ucm_app import filterwin as fw
    on = dict(fw.coerce_privacy({"case_jitter": "4", "seed": 99}))
    assert on["case_jitter"] == 4 and on["seed"] == 99
    off = dict(fw.coerce_privacy({"case_jitter": 0, "seed": 99}))
    assert off["seed"] == 0
    assert dict(fw.coerce_privacy({"case_jitter": 500}))["case_jitter"] == \
        fw.MAX_CASE_JITTER
    only_jitter = fw.coerce_privacy({"cases": False, "resources": False,
                                     "case_jitter": 1, "seed": 1})
    assert only_jitter is not None
    kw = fw.privacy_kwargs(only_jitter)
    assert kw["case_jitter"] == 1 and kw["seed"] == 1



# ---------------------------------------------------------------------------
# Third review (after PR #252): an identifier under another name.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("order", ["drop first", "pseudonymise first"])
def test_attributes_with_equal_values_keep_their_own_actions(order):
    """Two attributes that happen to hold the same values are still two
    attributes: dropped stays dropped, kept stays as it was, whatever order
    the actions come in. (PR #253 treated equal columns as copies of each
    other: a dropped column came back in pseudonyms, a kept one was
    rewritten.) Copies of the case id are dropped by the loader, which knows
    the mapping."""
    import pandas as pd
    df = pd.DataFrame({
        "case:concept:name": ["c1", "c2"], "concept:name": ["A", "A"],
        "time:timestamp": pd.to_datetime(["2026-03-02", "2026-03-03"]),
        "RemoveMe": ["North", "South"], "Team": ["North", "South"],
        "Sending": ["North", "South"], "Receiving": ["North", "South"],
        "CaseCopy": ["c1", "c2"]})
    actions = [("RemoveMe", "drop"), ("Team", "pseudonymise"),
               ("Sending", "pseudonymise"), ("Receiving", "keep")]
    if order == "pseudonymise first":
        actions.reverse()
    out, _ = pseudonymise(df, attributes=dict(actions))
    assert "RemoveMe" not in out
    assert out["Team"].tolist() == ["Team 1", "Team 2"]
    assert out["Sending"].tolist() == ["Sending 1", "Sending 2"]
    assert out["Receiving"].tolist() == ["North", "South"]
    assert out["CaseCopy"].tolist() == ["c1", "c2"]     # not the case column


def test_a_calendar_follows_the_shifted_dates():
    """The holidays move by the whole-log shift, so a holiday still closes
    the day it closed; assignments still name the pseudonyms."""
    import pandas as pd
    from pm4py_ucm.util.privacy import translate_calendar
    from pm4py_ucm.util.timing import BusinessCalendar
    df = pd.DataFrame({
        "case:concept:name": ["1"], "concept:name": ["A"],
        "org:resource": ["Ann"],
        "start_timestamp": pd.to_datetime(["2026-03-02 11:00"]),
        "time:timestamp": pd.to_datetime(["2026-03-02 12:00"])})
    cal = BusinessCalendar(
        holidays=[("2026-03-02", "2026-03-03", "Closed")],
        shifts={"S": {"week": "Mon 09:00-17:00", "holidays": True}},
        assign=[("resource", "Ann", "S")]).to_dict()
    out, mapping = pseudonymise(df, time_shift=True)
    moved = translate_calendar(cal, mapping)
    first = pd.Timestamp(moved["holidays"][0][0])
    delta = out["time:timestamp"].iloc[0] - df["time:timestamp"].iloc[0]
    assert first - pd.Timestamp("2026-03-02") == delta
    assert moved["holidays"][0][2] == "Closed"
    assert moved["assign"][0][1] == "Resource 1"
    # Measured on the moved calendar, the shifted event is still on the
    # holiday: no working time, as on the original dates.
    a, b = out["start_timestamp"].iloc[0], out["time:timestamp"].iloc[0]
    assert BusinessCalendar.from_dict(moved).worked_seconds(a, b) == 0
    assert BusinessCalendar.from_dict(cal).worked_seconds(
        df["start_timestamp"].iloc[0], df["time:timestamp"].iloc[0]) == 0
    # No date shift: the holidays stay.
    _, plain = pseudonymise(df)
    assert translate_calendar(cal, plain)["holidays"] == cal["holidays"]


# ---- two ordinary pandas inputs (the release review of 15 December 2026) ---------

@pytest.mark.parametrize("column", ["org:resource", "team"])
def test_a_category_with_no_row_left_is_no_one_to_number(column):
    """A categorical column cut down to some of its rows keeps the others'
    names as categories. Numbering sorted every category by where it
    first occurs, and one that occurs nowhere raised ``KeyError``."""
    import pandas as pd
    from pm4py_ucm.util.privacy import pseudonymise
    frame = pd.DataFrame(
        {column: pd.Categorical(["Pat", "Lee", "Pat", "Jo"])}).iloc[:3]
    before = frame.copy()
    out, table = pseudonymise(frame, cases=False,
                              attributes={"team": "pseudonymise"})
    assert list(table.original) == ["Pat", "Lee"]
    assert out[column].iloc[0] == out[column].iloc[2] != out[column].iloc[1]
    assert out[column].iloc[0].endswith(" 1")
    pd.testing.assert_frame_equal(before, frame)


@pytest.mark.parametrize("dtype", ["Int64", "Float64"])
def test_one_value_of_a_nullable_number_is_one_bin(dtype):
    """A nullable numeric column with one value and a gap: its single bin
    is the word *all*, which such a column cannot hold as it is. The gap
    stays a gap."""
    import pandas as pd
    from pm4py_ucm.util.privacy import pseudonymise
    frame = pd.DataFrame({"price": pd.Series([12, 12, None], dtype=dtype)})
    out, _ = pseudonymise(frame, cases=False, attributes={"price": "bin"})
    assert out.price[:2].tolist() == ["all", "all"]
    assert pd.isna(out.price.iloc[2])
