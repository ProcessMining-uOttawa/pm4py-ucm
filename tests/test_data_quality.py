"""The data-quality report (#348): what reading a log left out or changed,
and what the log holds, one note per kind with its count.

The library (``pm4py_ucm.util.data_quality``) on small logs, read the way
the readers read them; then the app's reader and the exported pipeline's,
which must give the same notes, and the pipeline printing them.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")
pm4py = pytest.importorskip("pm4py")

from pm4py_ucm import (  # noqa: E402
    data_quality_report,
    format_data_quality,
    profile_table,
)
from pm4py_ucm.util.data_quality import overlap_successions  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
_CASE, _ACT, _TS = "case:concept:name", "concept:name", "time:timestamp"


def _log(rows, cols=("case", "act", "ts"), **extra):
    """A pm4py DataFrame from ``(case, activity, timestamp)`` rows."""
    df = pd.DataFrame(rows, columns=list(cols))
    for k, v in extra.items():
        df[k] = v
    df["ts"] = pd.to_datetime(df["ts"], utc=True, format="mixed")
    return pm4py.format_dataframe(df, case_id="case", activity_key="act",
                                  timestamp_key="ts")


def _read(raw, **mapping):
    """Profile ``raw`` and read it as the readers do: stamps parsed (NaT
    where unreadable), then ``pm4py.format_dataframe``, which leaves out
    the rows missing a case, an activity or a time."""
    m = dict(case_col="case", activity_col="act", ts_col="ts")
    m.update(mapping)
    prof = profile_table(raw, **m)
    df = raw.copy()
    df[m["ts_col"]] = pd.to_datetime(df[m["ts_col"]], utc=True,
                                     errors="coerce", format="mixed")
    log = pm4py.format_dataframe(df, case_id=m["case_col"],
                                 activity_key=m["activity_col"],
                                 timestamp_key=m["ts_col"])
    return prof, log


def _codes(notes):
    return {n.code: n.count for n in notes}


CLEAN = [("c1", "A", "2026-01-01 10:00"), ("c1", "B", "2026-01-01 11:00"),
         ("c2", "A", "2026-01-02 10:00"), ("c2", "C", "2026-01-02 12:00")]


def test_a_clean_log_has_nothing_to_report():
    notes = data_quality_report(_log(CLEAN))
    assert notes == []
    assert format_data_quality(notes) == (
        "Data quality: the log was read as is, nothing to report.")


def test_a_clean_table_under_standard_names_has_nothing_to_report():
    raw = pd.DataFrame(CLEAN, columns=[_CASE, _ACT, _TS])
    prof, log = _read(raw, case_col=_CASE, activity_col=_ACT, ts_col=_TS)
    assert data_quality_report(log, prof) == []


def test_rows_left_out_are_counted_by_reason():
    raw = pd.DataFrame(CLEAN + [
        (None, "A", "2026-01-03 10:00"),            # no case id
        ("c3", None, "2026-01-03 10:00"),           # no activity
        ("c3", "A", None), ("c3", "B", None),       # no timestamp
        ("c3", "C", "not a date")],                 # unreadable
        columns=["case", "act", "ts"])
    prof, log = _read(raw)
    assert (prof.rows, len(log)) == (9, 4)
    c = _codes(data_quality_report(log, prof))
    assert (c["no_case"], c["no_activity"], c["no_timestamp"],
            c["unreadable_timestamp"]) == (1, 1, 2, 1)
    msg = {n.code: n.message for n in data_quality_report(log, prof)}
    assert msg["no_timestamp"] == "2 rows left out: no timestamp."
    assert msg["no_case"] == "1 row left out: no case id."


def test_case_ids_kept_as_text_are_counted_once_each():
    raw = pd.DataFrame([("001", "A", "2026-01-01"), ("001", "B", "2026-01-02"),
                        ("1", "A", "2026-01-01"), ("NA", "A", "2026-01-01"),
                        ("c9", "A", "2026-01-01")],
                       columns=["case", "act", "ts"])
    prof, log = _read(raw)
    assert _codes(data_quality_report(log, prof))["ids_as_text"] == 2


def test_mixed_time_zones_count_the_stamps_off_the_usual_zone():
    raw = pd.DataFrame([
        ("c1", "A", "2026-01-01 10:00:00+02:00"),
        ("c1", "B", "2026-01-01 11:00:00+0200"),
        ("c1", "C", "2026-01-01T12:00:00Z"),
        ("c2", "A", "2026-01-01 10:00:00"),
        ("c2", "B", "2026-01-01 11:00:00+02")], columns=["case", "act", "ts"])
    prof = profile_table(raw, "case", "act", "ts")
    assert (prof.zones, prof.zone_odd) == (3, 2)
    one = profile_table(raw.iloc[:2], "case", "act", "ts")
    assert (one.zones, one.zone_odd) == (1, 0)


def test_ambiguous_dates_are_said_month_first_or_day_first():
    rows = [("c1", "A", "03/06/2024 10:00"), ("c1", "B", "04/06/2024 10:00"),
            ("c1", "C", "13/06/2024 10:00"), ("c2", "A", "05/05/2024 10:00"),
            ("c2", "B", "2024-06-03 10:00")]
    raw = pd.DataFrame(rows, columns=["case", "act", "ts"])
    prof = profile_table(raw, "case", "act", "ts")
    assert (prof.ambiguous_dates, prof.dayfirst_evidence) == (2, 1)
    log = _log(CLEAN)
    month = [n for n in data_quality_report(log, prof)
             if n.code == "month_first"][0]
    assert month.count == 2 and month.remedy == "columns"
    assert "1 other date reads only day-first" in month.message
    day = profile_table(raw, "case", "act", "ts", dayfirst=True)
    assert _codes(data_quality_report(log, day))["day_first"] == 2


def test_columns_kept_under_standard_names_and_those_replaced():
    raw = pd.DataFrame([("c1", "A", "2026-01-01", "Ann", "x", "2026-01-01")],
                       columns=["Ticket", "Step", "When", "Who",
                                "org:resource", "start_timestamp"])
    prof = profile_table(raw, "Ticket", "Step", "When", resource_col="Who")
    df = raw.drop(columns=["org:resource", "start_timestamp"]).rename(
        columns={"Who": "org:resource"})
    df["When"] = pd.to_datetime(df["When"], utc=True)
    log = pm4py.format_dataframe(df, case_id="Ticket", activity_key="Step",
                                 timestamp_key="When").drop(
        columns=["Ticket", "Step", "When"])
    notes = {n.code: n for n in data_quality_report(log, prof)}
    assert notes["columns_mapped"].count == 4
    assert "`Who` as resource" in notes["columns_mapped"].message
    assert notes["columns_replaced"].count == 2
    assert "`org:resource`, `start_timestamp`" in \
        notes["columns_replaced"].message


def test_duplicate_rows_and_repeats_point_to_the_repeated_events_filter():
    rows = CLEAN + [("c1", "B", "2026-01-01 11:00"),     # exact duplicate
                    ("c2", "C", "2026-01-02 13:00")]     # a repeat
    notes = {n.code: n for n in data_quality_report(_log(rows))}
    assert notes["duplicate_rows"].count == 1
    assert notes["repeats"].count == 2
    assert "in 2 cases" in notes["repeats"].message
    assert {notes[c].remedy for c in ("duplicate_rows", "repeats")} == {
        "repeated_events"}


def test_start_and_end_rows_are_counted_from_the_lifecycle():
    rows = [("c1", "A", "2026-01-01 10:00"), ("c1", "A", "2026-01-01 10:30"),
            ("c1", "B", "2026-01-01 11:00"), ("c1", "B", "2026-01-01 11:30")]
    log = _log(rows, **{"lifecycle:transition": ["start", "complete"] * 2})
    assert _codes(data_quality_report(log))["start_end_rows"] == 2
    only = _log(rows, **{"lifecycle:transition": ["complete"] * 4})
    assert "start_end_rows" not in _codes(data_quality_report(only))


def test_a_start_is_paired_only_with_a_completion_in_its_case_and_activity():
    """A start in one case and a completion in another are unrelated work:
    no claim that anything counts twice, no offer to collapse it (Codex
    review of #348)."""
    rows = [("c1", "A", "2026-01-01 10:00"), ("c2", "A", "2026-01-01 10:30"),
            ("c2", "B", "2026-01-01 11:00"), ("c1", "B", "2026-01-01 11:30")]
    log = _log(rows, **{"lifecycle:transition":
                        ["start", "complete", "start", "complete"]})
    notes = {n.code: n for n in data_quality_report(log)}
    assert "start_end_rows" not in notes
    assert notes["unpaired_starts"].count == 2
    assert notes["unpaired_starts"].remedy is None
    assert not any("twice" in n.message or "two events" in n.message
                   for n in notes.values())
    # One start paired in its case and activity, one not.
    mixed = _log(rows, **{"lifecycle:transition":
                          ["start", "complete", "complete", "start"]})
    c = _codes(data_quality_report(mixed))
    assert (c.get("start_end_rows"), c.get("unpaired_starts")) == (None, 2)
    paired = _log([("c1", "A", "2026-01-01 10:00"),
                   ("c1", "A", "2026-01-01 10:30"),
                   ("c2", "A", "2026-01-01 11:00")],
                  **{"lifecycle:transition": ["start", "complete", "start"]})
    notes = {n.code: n for n in data_quality_report(paired)}
    assert notes["start_end_rows"].count == 1
    assert notes["start_end_rows"].remedy == "repeated_events"
    assert notes["unpaired_starts"].count == 1


def test_overlaps_late_and_missing_starts_on_an_interval_log():
    log = _log([("c1", "A", "2026-01-01 10:00"), ("c1", "B", "2026-01-01 11:00"),
                ("c1", "C", "2026-01-01 12:00"), ("c2", "A", "2026-01-01 10:00")])
    log["start_timestamp"] = pd.to_datetime(
        ["2026-01-01 09:00", "2026-01-01 09:30",      # B starts before A ends
         "2026-01-01 12:30", None], utc=True)         # C late, c2 none
    c = _codes(data_quality_report(log))
    assert (c["overlaps"], c["late_starts"]) == (1, 1)
    assert "no_start" not in c          # only said when a start is mapped
    prof = profile_table(pd.DataFrame(columns=["case", "act", "ts", "s"]),
                         "case", "act", "ts", start_col="s")
    assert _codes(data_quality_report(log, prof))["no_start"] == 1
    assert overlap_successions(log) == 1
    assert overlap_successions(_log(CLEAN)) == 0


def test_overlaps_are_counted_as_next_steps_counts_them():
    """One count for the report and the card *Activities overlap*."""
    pytest.importorskip("streamlit")
    sys.path.insert(0, str(ROOT / "web"))
    from ucm_app.guide import log_facts
    log = _log([("c1", "A", "2026-01-01 10:00"), ("c1", "B", "2026-01-01 11:00"),
                ("c2", "A", "2026-01-01 10:00"), ("c2", "B", "2026-01-01 10:30")])
    log["start_timestamp"] = pd.to_datetime(
        ["2026-01-01 09:00", "2026-01-01 09:30", "2026-01-01 09:00",
         "2026-01-01 09:50"], utc=True)
    # Text as the app holds it (``tables._coerce_str_object``).
    log = log.astype({c: object for c in log.select_dtypes(
        include=["string"]).columns})
    assert log_facts(log)["overlap_pairs"] == overlap_successions(log) == 2


def test_sub_second_stamps_are_counted():
    log = _log([("c1", "A", "2026-01-01 10:00:00.250"),
                ("c1", "B", "2026-01-01 10:00:01")])
    assert _codes(data_quality_report(log))["sub_second"] == 1


def test_events_without_a_performer():
    log = _log(CLEAN, **{"org:resource": ["Ann", None, None, "Bob"],
                         "org:role": ["R", "R", None, "R"]})
    assert _codes(data_quality_report(log, performer="org:resource"))[
        "no_performer"] == 2
    # Several attributes: an event lacks a performer when it has none.
    assert _codes(data_quality_report(
        log, performer="org:resource, org:role"))["no_performer"] == 1
    assert _codes(data_quality_report(log, performer=["org:group"]))[
        "no_performer"] == 4
    assert "no_performer" not in _codes(data_quality_report(log))


def test_a_performer_column_with_a_space_is_one_column():
    """``Assigned To`` is one column, comma-separated as the app's
    performer setting, not two missing ones (Codex review of #348)."""
    log = _log(CLEAN, **{"Assigned To": ["Ann", None, "Bob", "Bob"],
                         "org:role": ["R", "R", None, "R"]})
    assert _codes(data_quality_report(log, performer="Assigned To"))[
        "no_performer"] == 1
    assert "no_performer" not in _codes(data_quality_report(
        log, performer="Assigned To, org:role"))
    note = [n for n in data_quality_report(log, performer="Assigned  By")
            if n.code == "no_performer"][0]
    assert "`Assigned  By` (no such column)" in note.message
    # The whitespace list the report read before still reads.
    assert _codes(data_quality_report(
        log, performer="org:role Assigned"))["no_performer"] == 1


def test_the_text_has_a_title_with_the_count_and_one_line_per_note():
    rows = CLEAN + [("c1", "B", "2026-01-01 11:00")]
    text = format_data_quality(data_quality_report(_log(rows)))
    lines = text.splitlines()
    assert lines[0] == "Data quality: 2 notes"
    assert all(x.startswith("  - ") for x in lines[1:]) and len(lines) == 3
    assert "*" not in text


# ---- the app's reader and the exported pipeline's -------------------------

_MESSY = (b"Ticket,Step,When,Who\n"
          b"001,A,03/06/2024 10:00:00+02:00,ann\n"
          b"001,B,03/06/2024 11:00:00.5+02:00,bob\n"
          b"001,B,03/06/2024 11:00:00.5+02:00,bob\n"
          b"1,A,04/06/2024 10:00:00Z,\n"
          b"1,,04/06/2024 10:00:00,ann\n"
          b",A,04/06/2024 10:00:00,ann\n"
          b"2,A,,ann\n"
          b"2,A,soon,ann\n"
          b"2,C,13/06/2024 10:00:00,ann\n")
_MAP = ("Ticket", "Step", "When", "", "Who")


def _script_ns():
    sys.path.insert(0, str(ROOT / "web"))
    from sessions import LogRef, ProjectDoc, generate_script
    doc = ProjectDoc(LogRef("upload", "messy.csv", "csv", "", list(_MAP)),
                     {"resource_attribute": "org:resource"})
    ns = {"__name__": "dq_test"}
    exec(compile(generate_script(doc), "gen.py", "exec"), ns)  # noqa: S102
    return ns, doc


def test_the_app_and_the_exported_pipeline_report_the_same(tmp_path):
    pytest.importorskip("streamlit")
    sys.path.insert(0, str(ROOT / "web"))
    from ucm_app.tables import _read_log_for_scenarios
    profile = []
    log = _read_log_for_scenarios(_MESSY, "csv", _MAP, profile)
    app = data_quality_report(log, profile[0], "org:resource")
    ns, _doc = _script_ns()
    path = tmp_path / "messy.csv"
    path.write_bytes(_MESSY)
    script = []
    ns["read_log"](str(path), kind="csv", csv_columns=list(_MAP),
                   report=script)
    assert app == script
    assert _codes(app) == {
        "no_case": 1, "no_activity": 1, "no_timestamp": 1,
        "unreadable_timestamp": 1, "ids_as_text": 1, "time_zones": 4,
        "month_first": 6, "columns_mapped": 4, "sub_second": 2,
        "duplicate_rows": 1, "repeats": 1, "no_performer": 1}


def test_the_exported_pipeline_prints_the_report(tmp_path):
    _ns, doc = _script_ns()
    from sessions import generate_script
    (tmp_path / "messy.csv").write_bytes(_MESSY)
    script = tmp_path / "pipeline.py"
    script.write_text(generate_script(doc, out_dir=str(tmp_path / "out")),
                      encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(script), str(tmp_path / "messy.csv")],
        capture_output=True, text=True, encoding="utf-8", cwd=str(tmp_path),
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8"))
    assert proc.returncode == 0, proc.stderr[-1500:]
    assert "Data quality: 12 notes" in proc.stdout
    assert "  - 1 row left out: no case id." in proc.stdout
