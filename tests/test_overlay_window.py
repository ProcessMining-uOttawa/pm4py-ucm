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
