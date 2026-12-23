"""Details of traversal counting the main suite (``test_traversal.py``)
leaves open: the bounds on alignment repair (docs/metrics.md §9.4) on a
clock that does not move, the order sequences are aligned in, the
fallback to the Petri-net search, the reuse of parse tables and repair
hints, the ``"auto"`` budget, and loops with one or three children.

Budgets are never measured on the real clock: the module's ``_time`` is
replaced by a frozen one, so every test is deterministic and fast. The
aligners themselves are replaced where only their inputs or the handling
of their outputs is under test.
"""
from __future__ import annotations

import types

import pytest

from pm4py_ucm.algo import traversal as tv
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


def _loop(*c):
    return T(operator="*", children=list(c))


def _leaf(label):
    return T(label=label)


def _counts_by_label(tree, stats_or_counts):
    """``{activity: traversals}`` for the tree's labelled leaves."""
    counts = getattr(stats_or_counts, "node_counts", stats_or_counts)
    ids = cs.assign_node_ids(tree)
    out = {}

    def walk(n):
        if n.label is not None:
            out[n.label] = counts.get(ids[id(n)], 0)
        for c in n.children:
            walk(c)

    walk(tree)
    return out


def _frozen_clock(monkeypatch, now=100.0):
    """Replace the module's clock by one that never advances."""
    monkeypatch.setattr(tv, "_time", types.SimpleNamespace(
        perf_counter=lambda: now))


class _Ticks:
    """A ticker that only records what it was told."""

    def __init__(self):
        self.ticks = 0
        self.finished = 0

    def tick(self, n=1):
        self.ticks += n

    def finish(self):
        self.finished += 1


def _pm4py_seq(*labels):
    """A PM4Py ``->`` tree over ``labels``, and its leaves by label."""
    pytest.importorskip("pm4py")
    from pm4py.objects.process_tree.obj import Operator, ProcessTree
    root = ProcessTree(operator=Operator.SEQUENCE)
    leaves = {}
    for name in labels:
        leaves[name] = ProcessTree(label=name, parent=root)
    root.children = list(leaves.values())
    return root, leaves


def _search_graph():
    """The tree aligner ``_aligned_paths_tree`` uses: pm4py-ucm's port on a
    PM4Py release it was checked on, PM4Py's own otherwise."""
    pytest.importorskip("pm4py")
    from pm4py_ucm.algo import tree_alignment_fast
    if tree_alignment_fast.available():
        from pm4py_ucm.algo.tree_alignment_fast import search
        return search
    from pm4py.algo.conformance.alignments.process_tree.variants import (
        search_graph_pt,
    )
    return search_graph_pt


# ---------------------------------------------------------------------------
# The result object
# ---------------------------------------------------------------------------

def test_a_fresh_stats_object_describes_an_empty_log():
    """Hand-built stats (as the split root builds them) start from zero and empty maps."""
    s = tv.TraversalStats()
    assert (s.total_cases, s.fitting_cases, s.repaired_cases,
            s.unexplained_cases) == (0, 0, 0, 0)
    assert s.n_sequences == 0 and s.n_signatures == 0
    assert s.sequence_cases == {} and s.node_counts == {}
    assert s.coverage == 0.0 and s.fitting_ratio == 0.0
    # Each object owns its maps.
    s.sequence_cases[("A",)] = 1
    assert tv.TraversalStats().sequence_cases == {}


# ---------------------------------------------------------------------------
# Per-parse counts: loops with one or three children
# ---------------------------------------------------------------------------

def test_a_loop_with_only_a_do_child_runs_it_as_often_as_the_body_ran():
    """No redo child: the do child carries the body total and nothing else is walked."""
    a = _leaf("A")
    tree = _loop(a)
    ids = cs.assign_node_ids(tree)
    out = tv.node_counts_for_parse(tree, ids, {}, {ids[id(tree)]: 3})
    assert out == {ids[id(tree)]: 1, ids[id(a)]: 3}


def test_a_three_child_loop_runs_its_exit_child_once_per_visit():
    """The old PM4Py loop (do, redo, exit): exit runs once per entry of the loop."""
    tree = _loop(_leaf("A"), _leaf("B"), _leaf("C"))
    ids = cs.assign_node_ids(tree)
    out = tv.node_counts_for_parse(tree, ids, {}, {ids[id(tree)]: 3})
    assert _counts_by_label(tree, out) == {"A": 3, "B": 2, "C": 1}


def test_replaying_a_single_sequence_counts_the_loop_body():
    """``_replay_sequence`` records the loop totals the counts are derived from."""
    tree = _seq(_leaf("S"), _loop(_leaf("A"), _leaf("B")))
    result = tv._replay_sequence(tree, cs.assign_node_ids(tree),
                                 ["S", "A", "B", "A", "B", "A"])
    assert result is not None
    assert _counts_by_label(tree, result[1]) == {"S": 1, "A": 3, "B": 2}


def test_coarsen_loops_is_on_by_default_and_pools_iteration_counts():
    """By default sequences differing only in loop iterations share a signature."""
    tree = _seq(_leaf("S"), _loop(_leaf("A"), _leaf("B")), _leaf("E"))
    log = [["S"] + ["A", "B"] * k + ["A", "E"] for k in range(4)]
    default = tv.compute_traversal_stats(tree, log, repair=False)
    fine = tv.compute_traversal_stats(tree, log, repair=False,
                                      coarsen_loops=False)
    assert fine.n_signatures == 4
    assert default.n_signatures < fine.n_signatures
    # The counts themselves do not depend on it.
    assert default.node_counts == fine.node_counts


# ---------------------------------------------------------------------------
# Parse tables and repair hints are reused, never corrupted
# ---------------------------------------------------------------------------

def test_a_table_that_carries_the_log_is_not_normalised_again(monkeypatch):
    """With a table holding the normalised cases, the log is not grouped a second time."""
    from pm4py_ucm.algo.discovery.variants import clustering
    from pm4py_ucm.algo.discovery.variants import parses as _parses
    tree = _seq(_leaf("A"), _xor(_leaf("B"), _leaf("C")))
    log = [(f"c{i}", ["A", "B"]) for i in range(3)] + [("d", ["A", "C"])]
    table = _parses.build(log, tree)
    assert table.cases is not None

    def boom(*a, **k):
        raise AssertionError("the log was normalised despite the table")
    monkeypatch.setattr(clustering, "_normalise_log", boom)
    stats = tv.compute_traversal_stats(tree, log, repair=False, parses=table)
    assert stats.total_cases == 4
    assert _counts_by_label(tree, stats) == {"A": 4, "B": 3, "C": 1}


def test_a_sequence_missing_from_a_supplied_table_is_replayed_and_added():
    """A table without the log's cases, or without one of its sequences, is completed."""
    from pm4py_ucm.algo.discovery.variants import parses as _parses
    tree = _seq(_leaf("A"), _xor(_leaf("B"), _leaf("C")))
    log = [["A", "B"]] * 3 + [["A", "C"]]
    table = _parses.replay_sequences(tree, {("A", "B"): 3})
    assert table.cases is None and ("A", "C") not in table.parses
    stats = tv.compute_traversal_stats(tree, log, repair=False, parses=table)
    assert stats.total_cases == 4 and stats.fitting_cases == 4
    assert _counts_by_label(tree, stats) == {"A": 4, "B": 3, "C": 1}
    added = table.parses[("A", "C")]
    assert added is not None and added.fits


def test_a_valid_hint_is_replayed_once(monkeypatch):
    """A hinted path that replays is counted from that one replay, not replayed again."""
    tree = _seq(_leaf("A"), _xor(_leaf("B"), _leaf("C")))
    log = [["A", "B"]] * 2 + [["A"]] * 3
    calls = []
    real = tv._replay_sequence

    def counting(*a, **k):
        calls.append(a[2])
        return real(*a, **k)
    monkeypatch.setattr(tv, "_replay_sequence", counting)
    stats = tv.compute_traversal_stats(
        tree, log, repair_hints={("A",): ("A", "C")})
    assert stats.repaired_cases == 3
    assert _counts_by_label(tree, stats) == {"A": 5, "B": 2, "C": 3}
    assert calls == [("A", "C")]


# ---------------------------------------------------------------------------
# Repair guards: how many sequences, how long, in what order
# ---------------------------------------------------------------------------

def _no_alignment_expected(*a, **k):
    raise AssertionError("alignment ran although the guard should skip it")


def test_the_sequence_guard_lets_exactly_its_limit_through(monkeypatch):
    """``len(nofit) <= max_repair_sequences`` repairs: two sequences under a limit of two are aligned."""
    seen = []

    def fake(tree, sequences, **kw):
        seen.extend(sequences)
        return {s: ("A", "B") for s in sequences}
    monkeypatch.setattr(tv, "_aligned_paths", fake)
    tree = _seq(_leaf("A"), _leaf("B"))
    log = [["A", "B", "X"], ["A", "B", "Y"]]
    stats = tv.compute_traversal_stats(tree, log, max_repair_sequences=2)
    assert len(seen) == 2 and stats.repaired_cases == 2
    # None disables the guard altogether.
    seen.clear()
    stats = tv.compute_traversal_stats(tree, log, max_repair_sequences=None)
    assert len(seen) == 2 and stats.repaired_cases == 2


def test_the_default_sequence_guard_is_two_thousand(monkeypatch):
    """docs/metrics.md §9.4: more than 2,000 distinct non-fitting sequences skip repair."""
    monkeypatch.setattr(tv, "_aligned_paths", _no_alignment_expected)
    tree = _seq(_leaf("A"), _leaf("B"))
    log = [["A", f"x{i}"] for i in range(2001)]
    stats = tv.compute_traversal_stats(tree, log)
    assert stats.repaired_cases == 0 and stats.unexplained_cases == 2001


def test_heaviest_sequences_are_aligned_first(monkeypatch):
    """The budget goes where it buys most cases: sequences are tried by case count, descending."""
    order = []

    def spy(tree, sequences, *a, **k):
        order.extend(sequences)
        return {}
    monkeypatch.setattr(tv, "_aligned_paths_tree", spy)
    tree = _seq(_leaf("A"), _leaf("B"))
    log = ([["A", "light"]] + [["A", "heavy"]] * 5 + [["A", "middle"]] * 3)
    tv.compute_traversal_stats(tree, log)
    assert order == [("A", "heavy"), ("A", "middle"), ("A", "light")]


def test_a_pm4py_tree_is_aligned_by_the_tree_search_not_the_petri_net(
        monkeypatch):
    """The tree search is used whenever it applies; the net is only a fallback."""
    tree, _ = _pm4py_seq("A", "B", "C")

    def boom(*a, **k):
        raise AssertionError("fell back to the Petri-net search")
    monkeypatch.setattr(tv, "_aligned_paths_petri", boom)
    stats = tv.compute_traversal_stats(tree, [["A", "C"]] * 2)
    assert stats.repaired_cases == 2
    assert stats.repaired_paths[("A", "C")] == ("A", "B", "C")


def _auto_seen(monkeypatch, **kw):
    seen = {}

    def fake(tree, sequences, **k):
        seen.update(k)
        return {}
    monkeypatch.setattr(tv, "_aligned_paths", fake)
    tree = _seq(_leaf("A"), _leaf("B"))
    # 1,100 distinct sequences -> scaled budget 22 s in all, 1.1 s each.
    log = [["A", f"x{i}"] for i in range(1100)]
    tv.compute_traversal_stats(tree, log, **kw)
    return seen["seconds_total"], seen["seconds_per_sequence"]


def test_an_auto_total_budget_alone_is_resolved(monkeypatch):
    """``max_repair_seconds="auto"`` scales the total; the per-sequence limit stays as given."""
    assert _auto_seen(monkeypatch, max_repair_seconds="auto") == (22.0, 1.0)


def test_an_auto_per_sequence_budget_alone_is_resolved(monkeypatch):
    """``max_repair_seconds_per_sequence="auto"`` scales that limit; the total stays as given."""
    assert _auto_seen(monkeypatch, max_repair_seconds_per_sequence="auto") \
        == (10.0, 1.1)


def test_the_alignment_stage_names_its_budget(monkeypatch):
    """The progress label of the repair phase is "Aligning unfitted variants (≤Ns)"."""
    monkeypatch.setattr(tv, "_aligned_paths", lambda *a, **k: {})
    tree = _seq(_leaf("A"), _leaf("B"))
    stages = set()
    tv.compute_traversal_stats(
        tree, [["A", "X"]], max_repair_seconds=5.0,
        progress_callback=lambda s, d, t: stages.add(s))
    assert "Aligning unfitted variants (≤5s)" in stages


def test_a_repaired_path_that_does_not_replay_is_left_unexplained(monkeypatch):
    """An aligner path the tree cannot replay counts nowhere, and every such case is reported."""
    monkeypatch.setattr(tv, "_aligned_paths", lambda tree, seqs, **k: {
        s: ("Q", "Q") for s in seqs})
    tree = _seq(_leaf("A"), _leaf("B"))
    log = [["A", "X"]] * 2 + [["A", "Y"]] * 3 + [["A", "B"]] * 4
    stats = tv.compute_traversal_stats(tree, log)
    assert stats.unexplained_cases == 5
    assert stats.repaired_cases == 0 and stats.repaired_paths == {}
    assert stats.fitting_cases == 4
    assert _counts_by_label(tree, stats) == {"A": 4, "B": 4}


# ---------------------------------------------------------------------------
# The tree aligner (_aligned_paths_tree)
# ---------------------------------------------------------------------------

def test_tree_aligner_with_a_spent_budget_aligns_nothing_and_settles_progress(
        monkeypatch):
    """A zero budget stops before the first search, even on a clock that has not moved."""
    tree, _ = _pm4py_seq("A", "B")
    _frozen_clock(monkeypatch)
    ticks = _Ticks()
    out = tv._aligned_paths_tree(tree, [("A",), ("B",)], 5.0, 0.0, ticks)
    assert out == {}
    assert ticks.ticks == 0 and ticks.finished == 1
    # Without a ticker the same stop is silent.
    assert tv._aligned_paths_tree(tree, [("A",)], 5.0, 0.0) == {}


def test_tree_aligner_without_a_total_budget_aligns_everything(monkeypatch):
    """``seconds_total=None`` is the unbounded behaviour."""
    tree, _ = _pm4py_seq("A", "B")
    _frozen_clock(monkeypatch)
    ticks = _Ticks()
    out = tv._aligned_paths_tree(tree, [("A",), ("B",)], 5.0, None, ticks)
    assert out == {("A",): ("A", "B"), ("B",): ("A", "B")}
    assert ticks.ticks == 2 and ticks.finished == 0


@pytest.mark.parametrize("error", ["timeout", "crash"])
def test_tree_aligner_moves_on_after_a_sequence_fails(monkeypatch, error):
    """A sequence that times out or fails is skipped; the next one is still aligned."""
    tree, leaves = _pm4py_seq("A", "B")
    sg = _search_graph()

    def fake(seq, _leaves, _tree):
        if seq[0] == "bad":
            raise (tv._AlignTimeout() if error == "timeout"
                   else RuntimeError("aligner failed"))
        return {"alignment": [("A", leaves["A"]), (">>", leaves["B"])]}
    monkeypatch.setattr(sg, "align_variant", fake)
    out = tv._aligned_paths_tree(tree, [("bad",), ("A",)], 5.0, None)
    assert out == {("A",): ("A", "B")}


def test_tree_aligner_keeps_only_the_model_side_of_well_formed_moves(
        monkeypatch):
    """Malformed moves are skipped (not fatal), log moves and silent steps add nothing."""
    tree, leaves = _pm4py_seq("A", "B")
    sg = _search_graph()
    stray = types.SimpleNamespace(label="Z")
    moves = [None, ("x", stray, "y"), ("A", leaves["A"]), ("X", ">>"),
             (">>", None), (">>", leaves["B"])]
    monkeypatch.setattr(sg, "align_variant",
                        lambda seq, _l, _t: {"alignment": moves})
    out = tv._aligned_paths_tree(tree, [("A", "X")], 5.0, None)
    assert out == {("A", "X"): ("A", "B")}


def test_tree_aligner_disarms_its_deadline_for_other_callers():
    """After a timed-out search, a direct call of PM4Py's aligner runs without a limit."""
    tree, _ = _pm4py_seq("A", "B")
    sg = _search_graph()
    from pm4py.objects.process_tree.utils import generic as pt_util
    assert tv._aligned_paths_tree(tree, [("A",)], -1.0, None) == {}
    leaves = frozenset(pt_util.get_leaves_as_tuples(tree))
    result = sg.align_variant(("A",), leaves, tree)
    assert result is not None and result.get("alignment")


def test_tree_aligner_installs_its_heap_guard_only_once():
    """The deadline-aware heap wraps PM4Py's heapq once, not once more per call."""
    tree, _ = _pm4py_seq("A", "B")
    sg = _search_graph()
    tv._aligned_paths_tree(tree, [("A",)], 5.0, None)
    tv._aligned_paths_tree(tree, [("A",)], 5.0, None)
    assert isinstance(sg.heapq, tv._HeapqWithDeadline)
    assert not isinstance(sg.heapq._real, tv._HeapqWithDeadline)


# ---------------------------------------------------------------------------
# The Petri-net fallback (_aligned_paths_petri)
# ---------------------------------------------------------------------------

@pytest.fixture
def petri_apply(monkeypatch):
    """Replace PM4Py's net aligner by a recorder that echoes the trace back.

    Sequences starting with ``"crash"`` raise; with ``"empty"`` they
    return no result. Every call records ``(activities, frame, params)``.
    """
    pytest.importorskip("pm4py")
    from pm4py.algo.conformance.alignments.petri_net import algorithm
    calls = []

    def fake(frame, net, im, fm, variant=None, parameters=None):
        acts = list(frame["concept:name"])
        calls.append((tuple(acts), frame, parameters))
        if acts[0] == "crash":
            raise RuntimeError("aligner failed")
        if acts[0] == "empty":
            return [None]
        return [{"alignment": [(a, a) for a in acts]
                 + [("X", ">>"), (">>", None)]}]
    monkeypatch.setattr(algorithm, "apply", fake)
    return calls


def test_petri_fallback_also_aligns_the_heaviest_first(monkeypatch,
                                                       petri_apply):
    """Without the tree search, the net search keeps the heaviest-first order."""
    tree, _ = _pm4py_seq("A", "B")
    monkeypatch.setattr(tv, "_aligned_paths_tree", lambda *a, **k: None)
    weights = {("A", "1"): 1, ("A", "5"): 5, ("A", "3"): 3}
    out = tv._aligned_paths(tree, list(weights), weights=weights,
                            seconds_per_sequence=1.0, seconds_total=None)
    assert [c[0] for c in petri_apply] == [("A", "5"), ("A", "3"),
                                          ("A", "1")]
    assert out[("A", "5")] == ("A", "5")


def test_petri_search_passes_the_per_sequence_limit_to_pm4py(petri_apply):
    """``seconds_per_sequence`` reaches PM4Py as its per-trace time limit; ``None`` sends none."""
    tree, _ = _pm4py_seq("A", "B")

    def sent():
        # PM4Py keys its parameters by enum members; compare on the value.
        return {getattr(k, "value", k): v
                for k, v in (petri_apply[-1][2] or {}).items()}
    tv._aligned_paths_petri(tree, [("A",)], seconds_per_sequence=0.5,
                            seconds_total=None)
    assert sent()["max_align_time_trace"] == 0.5
    tv._aligned_paths_petri(tree, [("A",)], seconds_per_sequence=None,
                            seconds_total=None)
    assert "max_align_time_trace" not in sent()


def test_petri_search_aligns_one_well_formed_case_per_sequence(petri_apply):
    """Each sequence is one case whose events keep their order in time."""
    tree, _ = _pm4py_seq("A", "B")
    tv._aligned_paths_petri(tree, [("B", "A", "C")], seconds_total=None)
    frame = petri_apply[0][1]
    assert list(frame["concept:name"]) == ["B", "A", "C"]
    assert frame["case:concept:name"].nunique() == 1
    ts = list(frame["time:timestamp"])
    assert all(a < b for a, b in zip(ts, ts[1:]))


def test_petri_search_moves_on_after_a_failed_or_empty_alignment(
        petri_apply):
    """A sequence the aligner fails on, or returns nothing for, is skipped, not fatal."""
    tree, _ = _pm4py_seq("A", "B")
    out = tv._aligned_paths_petri(
        tree, [("crash",), ("empty",), ("A", "B")], seconds_total=None)
    assert out == {("A", "B"): ("A", "B")}
    assert len(petri_apply) == 3


def test_petri_search_with_a_spent_budget_aligns_nothing(monkeypatch,
                                                         petri_apply):
    """A zero budget stops before the first alignment, even on a clock that has not moved."""
    tree, _ = _pm4py_seq("A", "B")
    _frozen_clock(monkeypatch)
    ticks = _Ticks()
    out = tv._aligned_paths_petri(tree, [("A",), ("B",)],
                                  seconds_total=0.0, ticker=ticks)
    assert out == {} and petri_apply == []
    assert ticks.ticks == 0 and ticks.finished == 1
    assert tv._aligned_paths_petri(tree, [("A",)], seconds_total=0.0) == {}
