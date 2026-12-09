"""The export check (#264): what a log about to be shared would show its
recipient, and what in it could still point to a person.

One synthetic log holds one case of each finding; the treatment of a
column is read from the privacy settings, never guessed from its values.
"""
from __future__ import annotations

import pandas as pd
import pytest

import pm4py_ucm
from pm4py_ucm.util.privacy import MIN_GROUP, export_check, pseudonymise

_T0 = pd.Timestamp("2026-03-02 09:00")


def _log(n_cases: int = 12) -> pd.DataFrame:
    """``n_cases`` cases A→B→C, one of them A→C; a channel with one rare
    value, a note per case, an amount per case, a cost, two performers of
    whom one worked on a single case."""
    rows = []
    for i in range(n_cases):
        acts = ("A", "C") if i == 0 else ("A", "B", "C")
        for j, act in enumerate(acts):
            rows.append({
                "case:concept:name": f"CLM-{1000 + i}",
                "concept:name": act,
                "time:timestamp": _T0 + pd.Timedelta(days=i, hours=j),
                "org:resource": "Zoe" if (i == 0 and j == 0) else "Ann",
                "org:role": "Clerk",
                "Channel": "Fax" if i == 0 else "Web",
                "Note": f"called about item {i}",
                "Amount": 100.0 + 7 * i,
                "Urgent": i % 2 == 0,
                "Cost": 5.0,
            })
    return pd.DataFrame(rows)


def _kinds(report):
    return [(f.kind, f.column) for f in report.findings]


def test_a_raw_log_shows_every_finding():
    report = export_check(_log(), cost_columns=["Cost"])
    assert report.n_cases == 12 and report.n_events == 35
    assert report.min_group == MIN_GROUP == 5
    kinds = _kinds(report)
    assert kinds[:2] == [("identifier", "case:concept:name"),
                         ("identifier", "org:resource")]
    assert ("dates", "") in kinds
    assert ("free_text", "Note") in kinds
    assert ("exact_numbers", "Amount") in kinds
    assert ("small_groups", "Channel") in kinds
    assert ("small_groups", "org:resource") in kinds
    assert ("rare_paths", "") in kinds
    # The cost column, the activity and a yes/no column are left alone.
    assert not {c for _k, c in kinds} & {"Cost", "concept:name", "Urgent"}
    # Warnings first, notes last.
    assert [f.level for f in report.findings] == sorted(
        (f.level for f in report.findings), key=lambda v: v != "warning")
    assert report.summary() == "7 things to look at, 1 note"


def test_counts_of_a_small_group_and_of_rare_paths():
    by = {(f.kind, f.column): f for f in export_check(_log()).findings}
    channel = by[("small_groups", "Channel")]
    assert (channel.n_values, channel.n_cases) == (1, 1)
    assert "1 value out of 2" in channel.message
    paths = by[("rare_paths", "")]
    assert (paths.n_values, paths.n_cases, paths.level) == (1, 1, "note")
    assert "1 case, 8% of the log" in paths.message
    big = pd.concat([_log(12).assign(**{"case:concept:name": lambda d, i=i:
                                        d["case:concept:name"] + f"-{i}"})
                     for i in range(30)])
    odd = _log(1).assign(**{"concept:name": ["Z", "C"]})
    rare = [f for f in export_check(pd.concat([big, odd])).findings
            if f.kind == "rare_paths"][0]
    assert "less than 1% of the log" in rare.message


def test_the_threshold_is_fewer_than_k_cases():
    """Five cases on a value pass at k = 5 and are flagged at k = 6."""
    log = _log(12)
    log["Region"] = log["case:concept:name"].map(
        lambda c: "North" if int(c[-2:]) < 5 else "South")
    assert ("small_groups", "Region") not in _kinds(export_check(log))
    assert ("small_groups", "Region") in _kinds(
        export_check(log, min_group=6))


def test_treatments_come_from_the_settings():
    settings = {"cases": True, "resources": True, "roles": False,
                "attributes": {"Note": "drop", "Amount": "bin",
                               "Channel": "pseudonymise"},
                "time_shift": True, "case_jitter": 0}
    shared, _mapping = pseudonymise(_log(), **settings)
    report = export_check(shared, settings, cost_columns=["Cost"])
    table = report.columns.set_index("column")
    assert table.loc["case:concept:name", "treatment"] == "pseudonymised"
    assert table.loc["case:concept:name", "sample"] == "Case 1"
    assert table.loc["org:resource", "treatment"] == "pseudonymised"
    assert table.loc["org:role", "treatment"] == "original"
    assert table.loc["Channel", "treatment"] == "pseudonymised"
    assert table.loc["Amount", "treatment"] == "binned"
    assert table.loc["Note", "treatment"].startswith("dropped")
    assert table.loc["time:timestamp", "treatment"] == "shifted, whole log"
    assert table.loc["Cost", "treatment"] == "kept (cost)"
    assert table.loc["Channel", "level"] == "case"
    assert table.loc["concept:name", "level"] == "event"
    # The core columns lead the table.
    assert list(report.columns["column"][:5]) == [
        "case:concept:name", "concept:name", "time:timestamp",
        "org:resource", "org:role"]
    kinds = _kinds(report)
    assert not [k for k in kinds if k[0] in ("identifier", "free_text",
                                             "exact_numbers")]
    # A pseudonym still singles out the one case on the rare channel.
    assert ("small_groups", "Channel") in kinds
    dates = [f for f in report.findings if f.kind == "dates"]
    assert len(dates) == 1 and dates[0].level == "note"


def test_a_per_case_shift_leaves_nothing_to_say_about_dates():
    settings = {"cases": True, "resources": True, "time_shift": True,
                "case_jitter": 4, "seed": 7}
    shared, _mapping = pseudonymise(_log(), **settings)
    report = export_check(shared, settings)
    assert not [f for f in report.findings if f.kind == "dates"]
    assert "±4 weeks" in report.columns.set_index("column").loc[
        "time:timestamp", "treatment"]


def test_the_web_apps_sorted_pairs_are_read_too():
    pairs = (("attributes", (("Note", "drop"),)), ("case_jitter", 0),
             ("cases", True), ("resources", False), ("roles", False),
             ("seed", 0), ("time_shift", False))
    shared = pseudonymise(_log(), cases=True, resources=False,
                          attributes={"Note": "drop"})[0]
    kinds = _kinds(export_check(shared, pairs))
    assert ("identifier", "org:resource") in kinds
    assert ("identifier", "case:concept:name") not in kinds


def test_values_are_never_used_to_guess_a_treatment():
    """A log whose case IDs already read "Case 1…" is still reported as
    original when no setting says otherwise."""
    log = _log()
    log["case:concept:name"] = log["case:concept:name"].map(
        {c: f"Case {i}" for i, c in enumerate(
            pd.unique(log["case:concept:name"]), 1)})
    assert ("identifier", "case:concept:name") in _kinds(export_check(log))


def test_a_clean_log_and_the_text():
    log = pd.DataFrame({
        "case:concept:name": [f"c{i}" for i in range(10) for _ in "AB"],
        "concept:name": ["A", "B"] * 10})
    report = export_check(log, {"cases": True})
    assert report.findings == [] and report.summary() == "nothing found"
    text = export_check(_log()).to_text()
    assert text.splitlines()[0].startswith("Export check (12 cases, 35 ")
    assert "- ! " in text and "- i " in text


@pytest.mark.parametrize("empty", [True, False])
def test_edge_logs_do_not_raise(empty):
    log = _log(3)
    if empty:
        log = log.iloc[0:0]
    else:
        log["Tags"] = [["a"]] * len(log)        # unhashable values
        log["Blank"] = None
    report = export_check(log)
    assert report.n_events == len(log)


def test_it_is_public():
    assert pm4py_ucm.export_check is export_check
