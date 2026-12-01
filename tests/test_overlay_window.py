"""The Performance overlay window's metric groups (V7, #192)."""
from __future__ import annotations

from pm4py_ucm.algo.performance import COST_METRICS, EDGE_METRICS, NODE_METRICS

from tests.app_source import APP

_SRC = APP.read_text(encoding="utf-8")


def _groups():
    start = _SRC.index('_STATS = ["median"')
    end = _SRC.index("\ndef _ovl_key(", start)
    ns = {}
    exec(compile(_SRC[start:end], "<overlay groups>", "exec"), ns)
    return ns["_OVERLAY_GROUPS"]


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


def _pick_logic(state):
    """The window's pick helpers, run against a plain dict as session state."""
    import types
    from typing import List
    start = _SRC.index('_STATS = ["median"')
    end = _SRC.index("\ndef _ovl_chip_css(", start)
    ns = {"st": types.SimpleNamespace(session_state=state), "List": List}
    exec(compile(_SRC[start:end], "<overlay picks>", "exec"), ns)
    return ns


def test_first_pick_is_one_and_a_third_pick_is_undone():
    ss = {}
    ns = _pick_logic(ss)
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
