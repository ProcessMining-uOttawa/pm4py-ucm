"""The *Data quality* expander under the log's card, in the real V7 app
(Streamlit's test harness, #348).

A log opens with a row without a case id and a row written twice: the
expander says so, with the counts, opens on the first visit, and its
button for the duplicate row is the Next steps card's (Filter the log ›
Cleaning). A tidy table says only where its columns went.

Needs Streamlit and the app's requirements: CI runs this file in the
``v7-app`` job.
"""
import sys
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_v7_tutorial import _app, _csv, _open, _run  # noqa: E402

from ucm_app import filterwin as _fw  # noqa: E402
from ucm_app import quality_ui  # noqa: E402


def _messy() -> bytes:
    rows = _csv().decode().splitlines()
    # A row without a case id, and the first event written twice.
    return ("\n".join(rows + [",A,2026-03-02 10:30,River,2026-03-02 10:00",
                              rows[1]]) + "\n").encode()


def _report(at):
    # An expander with an icon reads as a Status block in the harness.
    found = [e for e in list(at.sidebar.expander) + list(at.sidebar.status)
             if "Data quality" in e.label]
    assert len(found) == 1, [e.label for e in at.sidebar.status]
    return found[0]


def _text(exp):
    return "\n".join(m.value for m in exp.markdown)


def test_a_messy_log_opens_with_its_report_expanded():
    at = _open(_app(), data=_messy())
    exp = _report(at)
    assert exp.label.startswith("Data quality · ")
    assert exp.proto.expanded
    text = _text(exp)
    assert "1 row left out: no case id." in text
    assert "1 row repeats an earlier row exactly" in text
    # The count in the header is the number of lines drawn.
    n = int(exp.label.split("· ")[1].split()[0])
    assert n == len(exp.markdown)
    # Its remedy is the Next steps card's: Filter the log › Cleaning.
    btn = exp.button(key="dq_duplicate_rows")
    assert btn.label == "Cleaning…"
    btn.click()
    _run(at)
    assert at.session_state[_fw.TAB] == "cleaning"


def test_a_tidy_table_reports_only_where_its_columns_went():
    # The bundled 37 cases repeat nothing and have every column filled,
    # but their columns are kept under the standard names: one note.
    at = _open(_app())
    exp = _report(at)
    assert exp.label == "Data quality · 1 note"
    assert "under the standard names" in _text(exp)
    assert "left out" not in _text(exp)


def test_the_report_opens_on_the_first_visit_to_a_log_only():
    ss = {}
    assert quality_ui.expanded_for(ss, "a") is True
    assert quality_ui.expanded_for(ss, "a") is True       # same visit
    assert quality_ui.expanded_for(ss, "b") is True
    assert quality_ui.expanded_for(ss, "a") is False      # opened again
    assert quality_ui.title([]) == "Data quality"
    assert quality_ui.title([1]) == "Data quality · 1 note"
