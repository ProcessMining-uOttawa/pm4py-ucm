"""Hand-over replay internals: the partial order of a parse, the LCS
alignment of a repaired path, reading the log, and the counters of
:func:`discover_handover` (docs/metrics.md §10).

Complements ``test_handover.py`` with the corners it does not reach:
choices, loops and nested blocks *inside* a parallel branch, silent and
empty fragments, the alignment's boundaries, cost columns, logs without
timestamps or with mixed UTC offsets, and the coverage counters.
"""
from __future__ import annotations

import random
from functools import lru_cache
from types import SimpleNamespace

import pandas as pd
import pytest

from pm4py_ucm.algo import handover as ho
from pm4py_ucm.algo.discovery.variants import choice_signature as cs


class T:
    def __init__(self, operator=None, label=None, children=None):
        self.operator = operator
        self.label = label
        self.children = children or []


def _seq(*c):
    return T(operator="->", children=list(c))


def _xor(*c):
    return T(operator="X", children=list(c))


def _par(*c):
    return T(operator="+", children=list(c))


def _loop(do, redo):
    return T(operator="*", children=[do, redo])


def _leaf(label):
    return T(label=label)


def _tau():
    return T()


def _pairs(tree, trace):
    return ho._model_pairs(tree, cs.assign_node_ids(tree), list(trace))


H = 3600.0


def _df(cases, *, start=False, cost=False, time=True):
    """``cases``: ``{case: [(activity, performer, hour[, start_hour][, cost])]}``."""
    rows = []
    for cid, events in cases.items():
        for ev in events:
            row = {"case:concept:name": cid, "concept:name": ev[0],
                   "org:resource": ev[1]}
            if time:
                row["time:timestamp"] = (
                    pd.NaT if ev[2] is None
                    else pd.Timestamp("2024-01-01", tz="UTC")
                    + pd.Timedelta(hours=ev[2]))
            if start:
                row["start_timestamp"] = (pd.Timestamp("2024-01-01", tz="UTC")
                                          + pd.Timedelta(hours=ev[3]))
            if cost:
                row["cost"] = ev[-1]
            rows.append(row)
    return pd.DataFrame(rows)


# ---- the partial order inside a parallel branch -------------------------------

def test_choice_inside_a_parallel_branch_takes_its_chosen_events():
    """A branch that is a choice receives the events of its chosen leaf."""
    tree = _seq(_leaf("X"), _par(_xor(_leaf("A"), _leaf("B")), _leaf("C")),
                _leaf("Y"))
    # X C B Y: X hands to C and to B, both hand to Y; nothing between C, B.
    assert _pairs(tree, "XCBY") == [(0, 1), (0, 2), (1, 3), (2, 3)]


def test_loop_inside_a_parallel_branch_chains_all_its_iterations():
    """A looping branch takes every iteration's events, in order."""
    tree = _seq(_leaf("X"), _par(_loop(_leaf("A"), _leaf("R")), _leaf("C")),
                _leaf("Y"))
    # X A C R A Y: the loop's A R A chain; C runs beside it.
    assert _pairs(tree, "XACRAY") == [
        (0, 1), (0, 2), (1, 3), (2, 5), (3, 4), (4, 5)]


def test_parallel_block_nested_in_a_parallel_branch():
    """A branch's own parallel block contributes all its labels."""
    tree = _seq(_leaf("X"),
                _par(_seq(_par(_leaf("A"), _leaf("B")), _leaf("D")),
                     _leaf("C")),
                _leaf("Y"))
    # X B C A D Y: X → A, B, C; A → D, B → D; D → Y, C → Y.
    assert _pairs(tree, "XBCADY") == [
        (0, 1), (0, 2), (0, 3), (1, 4), (2, 5), (3, 4), (4, 5)]


def test_all_silent_branch_of_a_parallel_block_is_transparent():
    """A branch that consumed nothing adds no pair and breaks nothing."""
    tree = _seq(_leaf("S"),
                _par(_seq(_xor(_leaf("A"), _tau())), _leaf("C")),
                _leaf("E"))
    assert _pairs(tree, "SCE") == [(0, 1), (1, 2)]
    assert _pairs(tree, "SACE") == [(0, 1), (0, 2), (1, 3), (2, 3)]


def test_empty_loop_operator_consumes_no_position():
    """A loop with no children is silent: it shifts no later position."""
    tree = _seq(_leaf("A"), T(operator="*"), _leaf("B"))
    assert _pairs(tree, "AB") == [(0, 1)]


def test_parallel_branches_sharing_a_label_take_one_event_each():
    """Each branch takes, in order, only the occurrences it still needs."""
    sig = ("SEQ", 0, (("ACT", "X"),
                      ("PAR", 1, (("ACT", "A"), ("ACT", "A"))),
                      ("ACT", "Y")))
    edges = set()
    firsts, lasts = ho._order_of(sig, [0, 1, 2, 3], list("XAAY"), edges)
    assert sorted(edges) == [(0, 1), (0, 2), (1, 3), (2, 3)]
    assert (firsts, lasts) == (frozenset([0]), frozenset([3]))


def test_leaf_labels_and_leaf_count_of_a_mixed_signature():
    """Labels are counted with multiplicity through every block kind."""
    sig = ("SEQ", 0, (("ACT", "A"),
                      ("XOR", 1, 0, ("ACT", "B")),
                      ("LOOP_FINE", 2, 2, (("ACT", "C"), ("ACT", "R"),
                                           ("ACT", "C"))),
                      ("PAR", 3, (("ACT", "D"), ())),
                      ("LOOP", 4, 0),
                      ()))
    assert ho._leaf_labels(sig, {}) == {"A": 1, "B": 1, "C": 2, "R": 1, "D": 1}
    assert ho._leaf_count(sig) == 6
    assert ho._leaf_count(("LOOP", 4, 0)) == 0 and ho._leaf_count(()) == 0


# ---- the LCS alignment of a repaired path -------------------------------------

@lru_cache(maxsize=None)
def _lcs_len(a, b):
    if not a or not b:
        return 0
    if a[0] == b[0]:
        return 1 + _lcs_len(a[1:], b[1:])
    return max(_lcs_len(a[1:], b), _lcs_len(a, b[1:]))


def test_lcs_alignment_is_a_longest_common_subsequence():
    """On random traces and paths the matches are valid and maximal."""
    rng = random.Random(161)
    for _ in range(400):
        trace = tuple(rng.choice("ABC") for _ in range(rng.randint(0, 7)))
        path = tuple(rng.choice("ABC") for _ in range(rng.randint(0, 7)))
        out = ho._lcs_alignment(list(trace), list(path))
        assert len(out) == len(path)
        matched = [(j, i) for j, i in enumerate(out) if i is not None]
        assert all(trace[i] == path[j] for j, i in matched)
        positions = [i for _, i in matched]
        assert positions == sorted(set(positions))       # strictly increasing
        assert len(matched) == _lcs_len(trace, path), (trace, path, out)


def test_lcs_alignment_when_one_side_runs_out_first():
    """Leftover model steps are model moves; leftover events are dropped."""
    assert ho._lcs_alignment(["A"], ["A", "B"]) == [0, None]
    assert ho._lcs_alignment(["A", "B"], ["A"]) == [0]
    assert ho._lcs_alignment([], ["A"]) == [None]
    assert ho._lcs_alignment(["A"], []) == []
    assert ho._lcs_alignment(["A", "B", "C", "D"], ["B", "D"]) == [1, 3]


def test_lcs_alignment_tie_keeps_the_earlier_model_step_matched():
    """On a tie the trace event is skipped first (a deterministic choice)."""
    assert ho._lcs_alignment(["A", "B"], ["B", "A"]) == [1, None]
    assert ho._lcs_alignment(["B", "A", "C"], ["A", "B", "C"]) == [1, None, 2]


# ---- reading the log ---------------------------------------------------------

def test_log_missing_a_required_column_is_a_value_error():
    """Either missing column is reported, naming both."""
    log = _df({"c": [("A", "x", 0)]})
    msg = r"^The log needs `case:concept:name` and `concept:name` columns\.$"
    with pytest.raises(ValueError, match=msg):
        ho.discover_handover(log.drop(columns=["concept:name"]), mode="trace")
    with pytest.raises(ValueError, match=msg):
        ho.discover_handover(log.drop(columns=["case:concept:name"]),
                             mode="trace")


def test_mode_errors_say_exactly_what_is_wrong():
    """The two argument errors carry their full messages."""
    log = _df({"c": [("A", "x", 0)]})
    with pytest.raises(ValueError) as bad:
        ho.discover_handover(log, mode="dfg")
    assert str(bad.value) == "mode must be 'model' or 'trace', not 'dfg'"
    with pytest.raises(ValueError) as no_tree:
        ho.discover_handover(log)
    assert str(no_tree.value) == (
        "mode='model' needs the process tree the model was mined from; "
        "pass tree=, or use mode='trace'.")


def test_log_without_timestamps_keeps_log_order_and_has_no_delays():
    """No time column: cases in log order, counts but no delays."""
    tree = _seq(_leaf("A"), _leaf("B"))
    log = _df({"c2": [("A", "Ann", 0), ("B", "Bob", 0)],
               "c1": [("A", "Ann", 0), ("B", "Bob", 0)]}, time=False)
    cases, interval = ho._case_events(
        log, ("org:resource",), case_col="case:concept:name",
        activity_col="concept:name", timestamp_col="time:timestamp",
        start_col="start_timestamp")
    assert [c[0] for c in cases] == ["c2", "c1"] and not interval
    assert cases[0][3] == [None, None]
    net = ho.discover_handover(log, tree=tree, repair=False)
    assert list(net.case_stats) == ["c2", "c1"]
    edge = net.edges[("Ann", "Bob")]
    assert edge.count == 2 and edge.mean_delay is None
    assert net.case_stats["c1"].max_delay is None
    assert net.case_stats["c1"].total_delay is None


def test_mixed_utc_offsets_are_compared_in_utc():
    """Timestamps with different offsets are converted to UTC first."""
    tree = _seq(_leaf("A"), _leaf("B"))
    log = pd.DataFrame({
        "case:concept:name": ["c", "c"],
        "concept:name": ["A", "B"],
        "org:resource": ["Ann", "Bob"],
        # A ends 08:00Z; B runs 09:00Z-10:00Z, written at +02:00.
        "time:timestamp": ["2024-01-01T08:00:00+00:00",
                           "2024-01-01T12:00:00+02:00"],
        "start_timestamp": ["2024-01-01T07:00:00+00:00",
                            "2024-01-01T11:00:00+02:00"],
    })
    net = ho.discover_handover(log, tree=tree, repair=False)
    assert net.interval
    assert net.edges[("Ann", "Bob")].mean_delay == pytest.approx(H)


# ---- costs -------------------------------------------------------------------

def _costed_log():
    return _df({
        "c1": [("A", "Ann", 0, 1.0), ("B", "Bob", 1, 2.0), ("C", "Ann", 2, 4.0),
               ("D", "Bob", 3, 8.0), ("E", "Cy", 4, float("nan"))],
        "c2": [("A", "Ann", 0, 16.0), ("B", "Bob", 1, 32.0),
               ("C", "Ann", 2, float("nan")), ("D", "Bob", 3, 64.0),
               ("E", "Cy", 4, float("nan"))],
    }, cost=True)


def test_costs_sum_per_performer_and_per_received_edge():
    """Performers carry their events' cost, edges the received work's."""
    tree = _seq(*[_leaf(a) for a in "ABCDE"])
    net = ho.discover_handover(_costed_log(), tree=tree, repair=False,
                               cost_columns="cost")
    assert net.costed
    assert net.performers["Ann"].cost == pytest.approx(1 + 4 + 16)
    assert net.performers["Bob"].cost == pytest.approx(2 + 8 + 32 + 64)
    assert net.performers["Cy"].cost is None          # no costed event
    ab = net.edges[("Ann", "Bob")]
    assert ab.count == 4 and ab.cost == pytest.approx(2 + 8 + 32 + 64)
    assert net.edges[("Bob", "Ann")].cost == pytest.approx(4)
    assert net.edges[("Bob", "Cy")].cost is None      # receiving cost unset


def test_network_without_cost_columns_is_not_costed():
    """No cost columns: ``costed`` is false and nothing carries a cost."""
    tree = _seq(*[_leaf(a) for a in "ABCDE"])
    net = ho.discover_handover(_costed_log(), tree=tree, repair=False)
    assert not net.costed
    assert net.performers["Ann"].cost is None
    assert net.edges[("Ann", "Bob")].cost is None


def test_cost_column_named_twice_as_a_performer_attribute_is_read_once():
    """A cost list naming the performer column does not duplicate it."""
    tree = _seq(*[_leaf(a) for a in "ABCDE"])
    net = ho.discover_handover(_costed_log(), "org:resource", tree=tree,
                               repair=False,
                               cost_columns=["cost", "org:resource"])
    assert set(net.performers) == {"Ann", "Bob", "Cy"}
    assert net.performers["Ann"].cost == pytest.approx(21)
    assert net.edges[("Ann", "Bob")].count == 4


# ---- coverage counters and aligned paths --------------------------------------

def _coverage_log():
    return _df({
        "fit": [("A", "Ann", 0), ("B", "Bob", 1), ("C", "Cy", 2)],
        "gap1": [("A", "Ann", 0), ("C", "Cy", 1)],
        "gap2": [("A", "Ann", 0), ("C", "Cy", 2)],
        "bad1": [("C", "Cy", 0), ("A", "Ann", 1)],
        "bad2": [("C", "Cy", 0), ("A", "Ann", 1)],
    })


@pytest.mark.parametrize("how", ["repaired_paths", "traversal"])
def test_given_aligned_paths_count_repaired_and_unexplained_cases(how):
    """Reused aligned paths count each repaired and unexplained case."""
    tree = _seq(_leaf("A"), _leaf("B"), _leaf("C"))
    paths = {("A", "C"): ("A", "B", "C")}
    kw = ({"repaired_paths": paths} if how == "repaired_paths"
          else {"traversal": SimpleNamespace(repaired_paths=paths)})
    net = ho.discover_handover(_coverage_log(), tree=tree, **kw)
    assert (net.total_cases, net.fitting_cases, net.repaired_cases,
            net.unexplained_cases) == (5, 1, 2, 2)
    # Each gap case: A → (inserted B) → C, two unattributed pairs.
    assert net.unattributed == 4 and net.handovers == 2
    assert set(net.case_stats) == {"fit", "gap1", "gap2"}


def test_a_performer_keeping_work_twice_counts_two():
    """Every self-hand-off adds one to the performer's ``kept``."""
    tree = _seq(_leaf("A"), _leaf("B"), _leaf("C"))
    log = _df({"c": [("A", "Ann", 0), ("B", "Ann", 1), ("C", "Ann", 2)]})
    net = ho.discover_handover(log, tree=tree, repair=False)
    assert net.performers["Ann"].kept == 2 and net.kept == 2
    assert net.case_stats["c"].kept == 2 and net.handovers == 0


# ---- delays ------------------------------------------------------------------

def test_case_delays_sum_and_the_slowest_pair_is_the_first_longest():
    """Per case: total adds up, max is the longest, ties keep the first."""
    tree = _seq(*[_leaf(a) for a in "ABCD"])
    log = _df({
        "c1": [("A", "Ann", 0), ("B", "Bob", 1), ("C", "Cy", 3)],
        "c2": [("A", "Ann", 0), ("B", "Bob", 2), ("C", "Cy", 4),
               ("D", "Dan", 5)],
    })
    tree3 = _seq(*[_leaf(a) for a in "ABC"])
    net = ho.discover_handover(log[log["case:concept:name"] == "c1"],
                               tree=tree3, repair=False)
    c1 = net.case_stats["c1"]
    assert (c1.max_delay, c1.total_delay) == (2 * H, 3 * H)
    assert c1.slowest_pair == ("Bob", "Cy")
    assert net.edges[("Ann", "Bob")].mean_delay == H
    net2 = ho.discover_handover(log[log["case:concept:name"] == "c2"],
                                tree=tree, repair=False)
    c2 = net2.case_stats["c2"]
    # Delays 2 h, 2 h, 1 h: the first 2-hour hand-off is the slowest.
    assert (c2.max_delay, c2.total_delay) == (2 * H, 5 * H)
    assert c2.slowest_pair == ("Ann", "Bob")


def test_edge_mean_delay_over_several_hand_offs():
    """The edge's mean delay is the plain mean of its hand-offs' delays."""
    tree = _seq(_leaf("A"), _leaf("B"))
    log = _df({"c1": [("A", "Ann", 0), ("B", "Bob", 1)],
               "c2": [("A", "Ann", 0), ("B", "Bob", 2)],
               "c3": [("A", "Ann", 0), ("B", "Bob", 6)]})
    edge = ho.discover_handover(log, tree=tree, repair=False).edges[
        ("Ann", "Bob")]
    assert edge.mean_delay == pytest.approx(3 * H)
    assert edge.median_delay == pytest.approx(2 * H)


def test_a_receiver_that_started_early_has_no_delay_and_is_counted():
    """A receiving event started before the handing one completed: no
    delay, per case and on the edge alike (the edge kept the negative
    value until 0.10), and the overlap is counted."""
    tree = _seq(_leaf("A"), _leaf("B"))
    log = _df({"c": [("A", "Ann", 2, 0), ("B", "Bob", 3, 1)]}, start=True)
    net = ho.discover_handover(log, tree=tree, repair=False)
    edge = net.edges[("Ann", "Bob")]
    assert edge.min_delay == 0.0 and edge.mean_delay == 0.0
    assert edge.overlaps == 1 and net.overlaps == 1
    cs_ = net.case_stats["c"]
    assert cs_.max_delay == 0.0 and cs_.total_delay == 0.0
    assert cs_.slowest_pair == ("Ann", "Bob")


def test_hand_off_with_a_missing_timestamp_is_counted_without_delay():
    """A hand-off whose receiving time is unknown has no delay."""
    tree = _seq(_leaf("A"), _leaf("B"))
    log = _df({"c": [("A", "Ann", 0), ("B", "Bob", None)]})
    net = ho.discover_handover(log, tree=tree, repair=False)
    edge = net.edges[("Ann", "Bob")]
    assert edge.count == 1 and edge.mean_delay is None
    assert net.case_stats["c"].max_delay is None
    assert net.case_stats["c"].total_delay is None
