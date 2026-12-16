"""The performer recommendation of the Log columns window (V7, #191)."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")

_WEB = str(Path(__file__).resolve().parent.parent / "web")
if _WEB not in sys.path:
    sys.path.insert(0, _WEB)

from ucm_app import logdata  # noqa: E402


def _ranker(df):
    """``_performer_candidates`` (``web/ucm_app/logdata.py``) on ``df``,
    uncached, with the log reader stubbed to hand ``df`` back."""
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(logdata, "_load_log_df", lambda *_a: df)
        return logdata._performer_candidates.__wrapped__(b"", "csv", None, "fh")
    finally:
        mp.undo()


def _log():
    rows = []
    for c in range(20):
        for k, (act, role) in enumerate([("Register", "clerk"),
                                         ("Assess", "expert"),
                                         ("Pay", "finance")]):
            rows.append({
                "case:concept:name": f"c{c}", "concept:name": act,
                "time:timestamp": pd.Timestamp("2024-01-01") + pd.Timedelta(hours=c * 3 + k),
                "org:role": role,
                "org:resource": f"p{(c + k) % 7}",
                "Broker": f"b{c % 4}",            # constant within a case
                "Cost": float(c + k),             # a number: never a performer
                "ActivityCopy": act,              # the activity, renamed
                "case:region": "north",           # a case attribute
            })
    return pd.DataFrame(rows)


def test_the_clean_attribute_is_recommended_first():
    rows = _ranker(_log())
    names = [r["attribute"] for r in rows]
    assert names[0] == "org:role" and rows[0]["recommended"]
    assert rows[0]["clean"] == 1.0 and rows[0]["per_activity"] == 1.0
    res = next(r for r in rows if r["attribute"] == "org:resource")
    assert not res["recommended"] and res["per_activity"] > 1


def test_case_level_attributes_are_kept_but_marked():
    rows = _ranker(_log())
    broker = next(r for r in rows if r["attribute"] == "Broker")
    assert broker["case_level"] and not broker["recommended"]
    assert rows[-1]["attribute"] == "Broker"      # after every performer


def test_numbers_case_attributes_and_the_activity_are_left_out():
    names = {r["attribute"] for r in _ranker(_log())}
    assert not names & {"Cost", "case:region", "ActivityCopy",
                        "concept:name", "time:timestamp"}
