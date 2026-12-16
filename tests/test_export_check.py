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


# ---- from the review of 65b4089 (2026-12-10) ---------------------------------

def _three_events():
    return pd.DataFrame({
        "case:concept:name": [10, 10, 20],
        "concept:name": ["Open", "Close", "Open"],
        "time:timestamp": pd.to_datetime(
            ["2026-03-02", "2026-03-03", "2026-03-04"]),
        "org:resource": ["Alice", "Alice", "Bob"]})


def test_a_flag_left_out_has_the_transforms_default():
    """``pseudonymise(log, time_shift=True)`` numbers cases and resources
    by default: the same settings must not call them original."""
    settings = {"time_shift": True}
    shared, _mapping = pseudonymise(_three_events(), **settings)
    table = export_check(shared, settings).columns.set_index("column")
    assert table.loc["case:concept:name", "treatment"] == "pseudonymised"
    assert table.loc["org:resource", "treatment"] == "pseudonymised"
    # No settings at all still means nothing was applied.
    table = export_check(_three_events(), {}).columns.set_index("column")
    assert table.loc["case:concept:name", "treatment"] == "original"


def test_text_timestamps_are_shifted_not_only_said_to_be():
    """The shift moves datetime columns; the event timestamps held as text
    stayed put while the mapping and the check said they had moved."""
    source = _three_events()
    source["time:timestamp"] = source["time:timestamp"].astype(str)
    settings = {"cases": True, "resources": True, "time_shift": True}
    shared, mapping = pseudonymise(source, **settings)
    moved = pd.to_datetime(shared["time:timestamp"])
    assert list(moved) == list(pd.to_datetime(
        ["2000-01-03", "2000-01-04", "2000-01-05"]))
    assert mapping.attrs["weeks"] != 0
    table = export_check(shared, settings).columns.set_index("column")
    assert table.loc["time:timestamp", "treatment"] == "shifted, whole log"


def test_timestamps_that_are_not_dates_refuse_a_shift():
    source = _three_events()
    source["time:timestamp"] = ["soon", "later", "never"]
    with pytest.raises(ValueError, match="timestamp column"):
        pseudonymise(source, cases=False, resources=False, time_shift=True)


@pytest.mark.parametrize("column,values,kind", [
    ("Note", ["first", "second", "third"], "free_text"),
    ("Amount", [1, 2, 3], "exact_numbers")])
def test_cases_are_counted_as_cases(column, values, kind):
    """Three values, two of them in one case: three values, two cases."""
    source = _three_events()
    source[column] = values
    (finding,) = [f for f in export_check(source).findings
                  if f.column == column]
    assert (finding.kind, finding.n_values, finding.n_cases) == (kind, 3, 2)


def test_an_event_without_a_case_id_supports_no_group():
    """One known case and one row with no case id share a site: at k = 2
    the site is held by ONE case, and is a small group."""
    source = _three_events()
    source["case:concept:name"] = [10, 10, None]
    source["Site"] = "Outreach"
    report = export_check(source, min_group=2)
    (site,) = [f for f in report.findings if f.column == "Site"]
    assert (site.kind, site.n_values, site.n_cases) == ("small_groups", 1, 1)
    assert (report.n_cases, report.n_events) == (1, 3)


def test_one_value_is_a_group_not_free_text():
    source = _three_events()
    source["Site"] = "Outreach"
    kinds = {f.kind for f in export_check(source, min_group=5).findings
             if f.column == "Site"}
    assert kinds == {"small_groups"}


def test_a_path_is_its_sequence_whatever_the_names_hold():
    """A → B, and one activity whose name holds the old separator, are two
    paths of one case each."""
    source = _three_events()
    source["concept:name"] = ["A", "B", "A\x1fB"]
    (paths,) = [f for f in export_check(source, min_group=2).findings
                if f.kind == "rare_paths"]
    assert (paths.n_values, paths.n_cases) == (2, 2)


# ---- from the review of 0.10.0rc5 (2026-12-10) -------------------------------

def test_a_lone_sentence_is_free_text_whatever_the_threshold():
    """One case, one note. The threshold for small groups says nothing
    about whether a value is a sentence about someone: at k = 1 the note
    was reported as nothing at all."""
    log = pd.DataFrame({
        "case:concept:name": ["Case 1"], "concept:name": ["Review"],
        "Note": ["Please call the claimant Alice Example"],
        "Site": ["Outreach"]})
    by_column = {}
    for f in export_check(log, {"cases": True}, min_group=1).findings:
        by_column.setdefault(f.column, []).append(f.kind)
    assert by_column.get("Note") == ["free_text"]
    assert "Site" not in by_column            # a label, and k = 1
    kinds = {f.kind for f in export_check(log, {"cases": True},
                                          min_group=5).findings
             if f.column == "Site"}
    assert kinds == {"small_groups"}


def test_a_value_only_on_rows_without_a_case_id_is_still_listed():
    """Such a row supports no group, but it ships: its value is one of the
    column's distinct values, and is held by no case."""
    log = pd.DataFrame({
        "case:concept:name": [None, "Case 1", "Case 2"],
        "concept:name": ["Review"] * 3,
        "Site": ["Orphan only", "Central", "Central"]})
    report = export_check(log, {"cases": True}, min_group=2)
    assert (report.n_cases, report.n_events) == (2, 3)
    site = report.columns.set_index("column").loc["Site"]
    assert site["distinct"] == 2
    (small,) = [f for f in report.findings if f.column == "Site"]
    assert (small.kind, small.n_values) == ("small_groups", 1)


def test_the_bundles_report_is_not_reused_for_other_settings(monkeypatch):
    """Case ids that already read "Case 1" give the same bundle with and
    without the step, byte for byte. The Save window kept its report by
    the bundle's hash alone and showed the first settings' treatments for
    the second."""
    import ast
    import hashlib
    import zipfile
    from contextlib import nullcontext
    from pathlib import Path
    from types import SimpleNamespace

    root = Path(__file__).resolve().parent.parent
    monkeypatch.syspath_prepend(str(root / "web"))
    from sessions import LogRef, ProjectDoc
    from sessions.privacy import pseudonymised_bundle

    # A zip stamps its members to two seconds: hold the clock still so the
    # two archives can be equal.
    monkeypatch.setattr(zipfile.time, "localtime",
                        lambda *_: (2026, 12, 10, 9, 0, 0, 3, 344, 0))
    case = "case:concept:name"
    raw = pd.DataFrame({
        case: ["Case 1", "Case 2"], "concept:name": ["Review", "Review"],
        "time:timestamp": pd.to_datetime(["2026-03-02", "2026-03-03"]),
        "org:resource": ["Alice Example", "Bob Example"]})
    calls = []
    for protect_cases in (True, False):
        settings = {"cases": protect_cases, "resources": True}
        frame, mapping = pseudonymise(raw, **settings)
        doc = ProjectDoc(LogRef("upload", "audit.csv", "csv", ""), {
            "filter_spec": [["pseudonymise", list(settings.items())]]})
        bundle = pseudonymised_bundle(doc, frame, mapping, "audit.csv", raw)
        calls.append((doc, frame, mapping, raw, settings, bundle))
    assert calls[0][-1] == calls[1][-1]
    # The Save window and its export check are projects_ui.py since #314.
    path = root / "web" / "ucm_app" / "projects_ui.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_bundle_export_check")
    fake = SimpleNamespace(session_state={}, spinner=lambda _: nullcontext())
    # The smallest group is read through the Filters window's module
    # since #312 (it is edited in that window's Privacy tab).
    ns = {"st": fake, "hashlib": hashlib,
          "_filterui": SimpleNamespace(min_group=lambda: 5)}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(path),
                 "exec"), ns)
    seen = [ns["_bundle_export_check"](*args).columns.set_index("column")
            .loc[case, "treatment"] for args in calls]
    assert seen == ["pseudonymised", "original"]
