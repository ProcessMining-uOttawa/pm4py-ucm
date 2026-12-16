"""Cleaning filters (#185): complete cases, trace length, cases with or
without activities — public helpers, and the effect on a log cut by a
window."""
import sys
from pathlib import Path

import pandas as pd
import pytest

from pm4py_ucm import (filter_cases_with, filter_cases_without,
                       filter_endpoints, filter_trace_length)
from pm4py_ucm.util.case_filters import trace_lengths

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))


def _log(rows, start=False):
    cols = ["case:concept:name", "concept:name", "time:timestamp"]
    if start:
        cols.append("start_timestamp")
    df = pd.DataFrame(rows, columns=cols)
    for c in cols[2:]:
        df[c] = pd.to_datetime(df[c], utc=True)
    return df


LOG = _log([
    ("full", "Open", "2024-01-01"), ("full", "Work", "2024-01-02"),
    ("full", "Close", "2024-01-03"),
    ("cut_start", "Work", "2024-01-01"), ("cut_start", "Close", "2024-01-02"),
    ("cut_end", "Open", "2024-01-01"), ("cut_end", "Work", "2024-01-02"),
    ("one", "Open", "2024-01-01"),
    ("tie", "Open", "2024-01-01"), ("tie", "Escalate", "2024-01-01"),
    ("tie", "Close", "2024-01-04"),
])


def _ids(df):
    return sorted(df["case:concept:name"].unique())


def test_complete_cases():
    assert _ids(filter_endpoints(LOG, ["Open"], ["Close"])) == ["full", "tie"]
    assert _ids(filter_endpoints(LOG, ["Open"], None)) == [
        "cut_end", "full", "one", "tie"]
    assert _ids(filter_endpoints(LOG, None, ["Close"])) == [
        "cut_start", "full", "tie"]
    # A tie at the start: Escalate starts "tie" too.
    assert _ids(filter_endpoints(LOG, ["Escalate"], None)) == ["tie"]
    assert _ids(filter_endpoints(LOG, None, None)) == _ids(LOG)


def test_interval_log_starts_at_the_earliest_start():
    log = _log([("c", "A", "2024-01-05", "2024-01-01"),
                ("c", "B", "2024-01-03", "2024-01-02")], start=True)
    assert _ids(filter_endpoints(log, ["A"], ["A"])) == ["c"]
    assert _ids(filter_endpoints(log, ["B"], None)) == []


def test_trace_length():
    assert trace_lengths(LOG)["full"] == 3
    assert _ids(filter_trace_length(LOG, 2, None)) == [
        "cut_end", "cut_start", "full", "tie"]
    assert _ids(filter_trace_length(LOG, None, 2)) == [
        "cut_end", "cut_start", "one"]
    assert _ids(filter_trace_length(LOG, 3, 3)) == ["full", "tie"]


def test_cases_with_and_without():
    assert _ids(filter_cases_with(LOG, ["Escalate"])) == ["tie"]
    assert _ids(filter_cases_with(LOG, ["Work", "Escalate"], "any")) == [
        "cut_end", "cut_start", "full", "tie"]
    assert _ids(filter_cases_with(LOG, ["Open", "Work"], "all")) == [
        "cut_end", "full"]
    assert _ids(filter_cases_without(LOG, ["Work"])) == ["one", "tie"]
    # Whole cases: the events of a kept case are all still there.
    kept = filter_cases_with(LOG, ["Escalate"])
    assert len(kept) == 3
    with pytest.raises(ValueError):
        filter_cases_with(LOG, ["Work"], "most")


_CLAIMS = (Path(__file__).resolve().parent.parent / "web" / "samples"
           / "ClaimsPaymentLog.zip")


@pytest.mark.skipif(not _CLAIMS.exists(), reason="bundled sample not present")
def test_on_a_log_cut_by_a_window_complete_cases_remove_the_fragments(tmp_path):
    """The issue's acceptance check: cut the claims log by an extraction
    window (trim to it), then keep the complete cases — the spurious start
    and end activities go, and the median cycle time rises."""
    import zipfile
    import pm4py
    from pm4py_ucm.util.timing import (case_durations, endpoint_activities,
                                       filter_time_window)
    with zipfile.ZipFile(_CLAIMS) as zf:
        member = [n for n in zf.namelist() if n.lower().endswith(".xes")][0]
        raw = zf.read(member)
    tmp = tmp_path / "claims.xes"
    tmp.write_bytes(raw)
    log = pm4py.convert_to_dataframe(pm4py.read_xes(str(tmp)))
    cut = filter_time_window(log, "2022-11-01 00:00:00",
                             "2023-01-31 23:59:59", "events")
    assert len(endpoint_activities(cut)) > 1          # spurious starts
    assert len(endpoint_activities(cut, last=True)) > 1
    clean = filter_endpoints(cut, ["Register Claim"], ["Close Claim"])
    assert list(endpoint_activities(clean).index) == ["Register Claim"]
    assert list(endpoint_activities(clean, last=True).index) == [
        "Close Claim"]
    assert case_durations(clean).median() > case_durations(cut).median()
    assert 0 < clean["case:concept:name"].nunique() < cut[
        "case:concept:name"].nunique()


def test_the_window_restores_the_cleaning_keys():
    from ucm_app import filterwin as fw
    got = fw.coerce({"start_activities": ["B", "A"], "end_activities": ["Z"],
                     "length_range": [2, 40],
                     "require_activities": ["Esc"], "require_mode": "every",
                     "forbid_activities": ["Reopen"]})
    assert got == {"start_activities": ("A", "B"), "end_activities": ("Z",),
                   "length_range": (2, 40),
                   "require_activities": ("Esc",), "require_mode": "any",
                   "forbid_activities": ("Reopen",)}
    spec = fw.build_spec(None, None, None, got)
    assert fw.badges(spec)["cleaning"] == 4      # complete cases count once
    assert fw.stage("cleaning") < fw.stage("cases") < fw.stage("activities")
