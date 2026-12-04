"""The overlay's display text: edge and node labels, the "x% of N" share,
and the performer lines of the hover text.

Written from a mutation-testing pass (mutmut on ``algo/performance.py``):
these strings are what a reader sees on the model, yet changes such as
``* 100`` -> ``* 101`` or dropping a label's unit survived every existing
test. Each test pins one rendered string exactly, so a change to the
wording or the arithmetic is a conscious one.
"""
import pandas as pd

from pm4py_ucm.algo.performance import (
    _edge_text,
    _node_text,
    _performer_lines,
    _traversal_percentage_text,
    compute_performance_stats,
)


# ---- "x% of N": a share always carries its base --------------------------

def test_traversal_share_reads_percent_of_its_base():
    # 86 / 258 = 33.3% -> "33%"; any other scale (e.g. * 101 -> 33.7)
    # would read 34%.
    entry = {"traversal_frequency": 86, "traversal_total": 258}
    assert _traversal_percentage_text(entry) == "33% of 258"


def test_traversal_share_needs_a_count_and_a_base():
    assert _traversal_percentage_text({"traversal_total": 258}) is None
    assert _traversal_percentage_text({"traversal_frequency": 3}) is None
    assert _traversal_percentage_text(
        {"traversal_frequency": 3, "traversal_total": 0}) is None


# ---- node labels ------------------------------------------------------------

def test_node_label_shows_the_replayed_count_and_the_event_share():
    entry = {"traversal_frequency": 12.0, "frequency": 7,
             "relative_frequency": 1 / 3}
    assert (_node_text(entry, ["traversal_frequency", "relative_frequency"])
            == "n=12 · 33%")


def test_node_label_skips_a_metric_the_entry_lacks():
    assert _node_text({"frequency": 7},
                      ["traversal_frequency", "frequency"]) == "n=7"


# ---- edge labels ------------------------------------------------------------

def test_edge_label_keeps_each_metric_in_its_own_slot():
    entry = {"traversal_frequency": 12.0, "frequency": 7,
             "case_frequency": 5, "relative_frequency": 1 / 3}
    assert (_edge_text(entry, ["traversal_frequency", "frequency",
                               "case_frequency", "relative_frequency"], None)
            == "12 · 7 · 5c · 33%")


def test_edge_label_skips_a_metric_the_entry_lacks():
    assert _edge_text({"frequency": 7},
                      ["traversal_frequency", "relative_frequency",
                       "frequency"], None) == "7"


# ---- standard deviation needs two samples, and two are enough ------------

def test_an_edge_with_two_waits_has_a_standard_deviation():
    t0 = pd.Timestamp("2026-01-01")
    log = pd.DataFrame([
        {"case:concept:name": c, "concept:name": a,
         "time:timestamp": t0 + pd.Timedelta(seconds=s)}
        for c, a, s in [("c0", "A", 0), ("c0", "B", 2),
                        ("c1", "A", 0), ("c1", "B", 6)]
    ])
    ab = compute_performance_stats(log).pairs[("A", "B")]
    assert ab["std_time"] == pd.Series([2.0, 6.0]).std()  # 2.83, ddof=1


# ---- performer lines ----------------------------------------------------------

def test_performer_lines_name_three_others_then_count_the_rest():
    first, others = _performer_lines(
        {"A": 60, "B": 10, "C": 10, "D": 10, "E": 5, "F": 5})
    assert first == "A 60% (60 of 100)"
    assert others == "5 others: B 10%, C 10%, D 10%, +2 more"


def test_a_performer_with_any_share_never_reads_zero_percent():
    # 1 of 200 is exactly 0.5%, which Python's round-half-to-even would
    # print as "0%"; a performer who did some of the work reads "<1%".
    assert _performer_lines({"A": 199, "B": 1})[1] == "1 other: B <1%"
    assert _performer_lines({"A": 999, "B": 1})[1] == "1 other: B <1%"
    assert _performer_lines({"A": 99, "B": 1})[1] == "1 other: B 1%"


# ---- durations change unit on the value as printed -----------------------

def test_a_duration_just_under_a_unit_boundary_reads_in_the_larger_unit():
    # The unit used to be chosen before rounding: 59.6 s printed as
    # "60s", 3599 s as "60.0m", 86399 s as "24.0h", 499.99 days as "500.0d".
    from pm4py_ucm.algo.performance import _format_duration
    assert _format_duration(59.4) == "59s"
    assert _format_duration(59.6) == "1.0m"
    assert _format_duration(3599) == "1.0h"
    assert _format_duration(86399) == "1.0d"
    assert _format_duration(499.99 * 86400) == "1.4y"
    assert _format_duration(-59.6) == "-1.0m"
    assert _format_duration(280803) == "3.3d"  # 3.25003 days: a day is 86400 s


# ---- a lane's small share never reads as zero ----------------------------

def test_a_lanes_small_shares_never_read_zero():
    from pm4py_ucm.algo.performance import _share_text
    assert _share_text(6, 2000) == "<1%"          # 0.3%
    assert _share_text(1, 5000, 1) == "<0.1%"     # 0.02%
    assert _share_text(0, 10) == "0%"             # nothing is nothing
    assert _share_text(50, 100) == "50%"
    assert _share_text(1, 3, 1) == "33.3%"


def test_the_component_hover_lines_use_the_guarded_share():
    """A performer in 6 of 2000 cases (1 of 5000 events) reads <1% and <0.1%."""
    from pm4py_ucm.algo.performance import PerformanceStats, _annotate_performers
    from pm4py_ucm.objects.ucm.obj import UCM

    u = UCM(name="lanes")
    m = u.add_map(name="root")
    cr = m.add_component_ref(UCM.ComponentElement(name="Rare"))
    stats = PerformanceStats(total_cases=2000, n_events=5000)
    stats.performers_by_activity = {"A": {"Rare": 1}}
    stats.performers = {"Rare": {"events": 1, "cases": 6, "activities": ["A"],
                                 "cost": 1.0}}
    stats.performers["Other"] = {"events": 4999, "cases": 2000,
                                 "activities": ["A"], "cost": 9999.0}
    _annotate_performers([m], stats)
    meta = {md.name: md.value for md in cr.metadata}
    assert meta["perf_cases"] == "6 cases (<1%)"
    assert meta["perf_events"] == "1 (<0.1% of the log's events)"
    assert meta["perf_cost"].endswith("(<0.1% of the log's cost)")


# ---- AND-fork branches: no case count that cannot be summed --------------

def test_an_and_fork_drops_the_case_count_when_a_branch_spans_several_pairs():
    """metrics.md §3.4: a branch's counts are the fork's inflow. When a
    sibling branch is a multi-pair segment it has no case count (§3.2), so
    the inflow's case count cannot be summed and is left out rather than
    understated (it read 5 for a branch all 10 cases ran)."""
    from pm4py_ucm import UCM, convert_to_ucm
    from pm4py_ucm.algo.performance import annotate_performance

    class T:
        def __init__(self, operator=None, label=None, children=None):
            self.operator, self.label = operator, label
            self.children = children or []

    rows, t, cid = [], pd.Timestamp("2026-01-01"), 0
    for trace, n in ((["A", "B", "D", "E"], 3), (["A", "C", "D", "E"], 2),
                     (["A", "D", "B", "E"], 4), (["A", "D", "C", "E"], 1)):
        for _ in range(n):
            for a in trace:
                rows.append({"case:concept:name": f"c{cid}",
                             "concept:name": a, "time:timestamp": t})
                t += pd.Timedelta(minutes=1)
            cid += 1
    tree = T("->", children=[
        T(label="A"),
        T("+", children=[T("X", children=[T(label="B"), T(label="C")]),
                         T(label="D")]),
        T(label="E")])
    ucm = convert_to_ucm(tree)
    annotate_performance(ucm, pd.DataFrame(rows))
    fork = next(n for m in ucm.maps for n in m.nodes
                if isinstance(n, UCM.AndFork))
    meta = {md.name: md.value for md in fork.metadata}
    assert meta["perf_branch0_frequency"] == "10"
    assert meta["perf_branch1_frequency"] == "10"
    assert "perf_branch1_case_frequency" not in meta
    assert "perf_branch0_case_frequency" not in meta
