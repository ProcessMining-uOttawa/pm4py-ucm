"""The Performance overlay window's metric groups (V7, #192)."""
from __future__ import annotations

from pm4py_ucm.algo.performance import COST_METRICS, EDGE_METRICS, NODE_METRICS

import sys
import types
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

_WEB = str(Path(__file__).resolve().parent.parent / "web")
if _WEB not in sys.path:
    sys.path.insert(0, _WEB)

from ucm_app import overlay_ui  # noqa: E402


def _groups():
    return overlay_ui._OVERLAY_GROUPS


def test_every_metric_is_offered_exactly_once():
    groups = _groups()
    for side, metrics in (("nodes", NODE_METRICS), ("edges", EDGE_METRICS)):
        offered = [m for _, shown, folded in groups[side]
                   for m in shown + folded]
        assert sorted(offered) == sorted(metrics), side
        assert len(offered) == len(set(offered)), side


def test_most_used_statistics_come_first():
    groups = dict((label, shown) for label, shown, _ in _groups()["nodes"])
    assert groups["Service time"][:3] == ["median_time", "mean_time",
                                          "total_time"]
    assert groups["Cost"] == ["cost_median", "cost_mean", "cost_total"]
    assert set(groups["Cost"]) <= set(COST_METRICS)
    # min and std are folded away.
    shown = {m for _, s, _ in _groups()["nodes"] for m in s}
    assert not shown & {"min_time", "std_time", "cost_min", "cost_std"}


def _pick_logic(state, monkeypatch):
    """The window's pick helpers (``web/ucm_app/overlay_ui.py``), run
    against a plain dict as session state."""
    monkeypatch.setattr(overlay_ui, "st",
                        types.SimpleNamespace(session_state=state))
    return {name: getattr(overlay_ui, name)
            for name in ("_ovl_key", "_ovl_limit", "_ovl_chosen", "_ovl_swap")}


def test_first_pick_is_one_and_a_third_pick_is_undone(monkeypatch):
    ss = {}
    ns = _pick_logic(ss, monkeypatch)
    row_f = ns["_ovl_key"]("nodes", "Frequency")
    row_t = ns["_ovl_key"]("nodes", "Service time")
    ss[row_t] = ["median_time"]
    ns["_ovl_limit"]("nodes", row_t)
    ss[row_f] = ["frequency"]
    ns["_ovl_limit"]("nodes", row_f)
    # ① is the first picked, though its chip comes later.
    assert ns["_ovl_chosen"]("nodes") == ["median_time", "frequency"]
    # A third pick in either row is undone by the row's callback.
    ss[row_t] = ["median_time", "p90_time"]
    ns["_ovl_limit"]("nodes", row_t)
    assert ss[row_t] == ["median_time"]
    ss[row_f] = ["traversal_frequency", "frequency"]
    ns["_ovl_limit"]("nodes", row_f)
    assert ss[row_f] == ["frequency"]
    assert ns["_ovl_chosen"]("nodes") == ["median_time", "frequency"]
    # Swap; then dropping ① makes the other one ①.
    ns["_ovl_swap"]("nodes")
    assert ns["_ovl_chosen"]("nodes") == ["frequency", "median_time"]
    ss[row_f] = []
    assert ns["_ovl_chosen"]("nodes") == ["median_time"]
