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
