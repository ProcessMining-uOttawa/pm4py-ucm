"""The CSV logs bundled in ``web/samples`` must mine straight after
*Load sample*: the column auto-detection has to land on the case, activity
and timestamp columns without the user touching the mapping.

``RefundProcess`` is the cautionary case. Its original export named the
columns ``Order Nr., Status, Employee, Complete Timestamp`` — no name the
auto-detection knows — so the positional fallback mapped the timestamp to
the *employee* column. The bundled copy carries standard headers and ISO
dates instead.
"""
import sys
from pathlib import Path

import pandas as pd
import pm4py
import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "web"))
_SAMPLES = _ROOT / "web" / "samples"

# name -> (cases, events, activities,
#          expected (case, activity, timestamp, role, resource, start timestamp))
_EXPECTED = {
    "Procure-to-Pay.csv": (608, 9119, 24,
                           ("Case ID", "Activity", "Complete Timestamp", "Role", "Resource",
                            "Start Timestamp")),
    "RefundProcess.csv": (1338, 9032, 32,
                          ("Case ID", "Activity", "Timestamp", "(none)", "Resource",
                           "(none)")),
}


def _app():
    """The auto-detection and the CSV formatter, from the ``ucm_app``
    modules that hold them (``logio`` and ``tables`` import Streamlit)."""
    pytest.importorskip("streamlit")
    from ucm_app.constants import _CSV_AUTOPICK
    from ucm_app.logio import _autopick_column
    from ucm_app.tables import _format_csv_df
    return {"_CSV_AUTOPICK": _CSV_AUTOPICK, "_autopick_column": _autopick_column,
            "_format_csv_df": _format_csv_df}


def _autodetect(ns, columns):
    return tuple(
        ns["_autopick_column"](columns, cands, include_none=with_none, fallback_index=i)
        for i, (_key, cands, with_none) in enumerate(ns["_CSV_AUTOPICK"]))


@pytest.mark.parametrize("name", sorted(_EXPECTED))
def test_bundled_csv_sample_autodetects_and_mines(name):
    cases, events, activities, mapping = _EXPECTED[name]
    ns = _app()
    df = pd.read_csv(_SAMPLES / name, low_memory=False)
    picked = _autodetect(ns, list(df.columns))
    assert picked == mapping
    case_col, act_col, ts_col, role_col, res_col, start_col = picked
    out = ns["_format_csv_df"](df, case_col, act_col, ts_col,
                               "" if role_col == "(none)" else role_col,
                               "" if res_col == "(none)" else res_col,
                               False,
                               "" if start_col == "(none)" else start_col)
    assert pd.api.types.is_datetime64_any_dtype(out["time:timestamp"])
    # A sample with a start column loads as an interval log, and a clean one:
    # every start reads as a date and none is after its completion.
    if start_col == "(none)":
        assert "start_timestamp" not in out.columns
    else:
        start = out["start_timestamp"]
        assert pd.api.types.is_datetime64_any_dtype(start)
        assert start.notna().all()
        assert (start <= out["time:timestamp"]).all()
    assert len(out) == events
    assert out["case:concept:name"].nunique() == cases
    assert out["concept:name"].nunique() == activities
    pm4py.discover_process_tree_inductive(out, noise_threshold=0.2)


def test_every_bundled_csv_is_covered():
    """A new CSV sample must come with its expected mapping here. The wide
    sample (one row per case, #183) is not a long log: it is opened through
    the wide layout and tested in ``tests/test_wide_open.py``."""
    bundled = {p.name for p in _SAMPLES.glob("*.csv")} - {
        "devlog.csv", "ClaimsWide.csv"}
    assert bundled == set(_EXPECTED)
