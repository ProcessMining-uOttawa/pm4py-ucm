# SPDX-License-Identifier: GPL-3.0-or-later
"""pm4py-ucm's port of PM4Py's tree aligner returns PM4Py's alignments.

:mod:`pm4py_ucm.algo.tree_alignment_fast` changes model states in place and
indexes the search's open and closed states. Neither may change a result:
every comparison here is with PM4Py's own ``search_graph_pt.align_variant``,
move for move, including the exceptions PM4Py raises on some trees. PM4Py's
own cases are in ``test_alignment_snapshot_pm4py_ports.py``.
"""
import random
from pathlib import Path

import pytest

pm4py = pytest.importorskip("pm4py")

from pm4py_ucm.algo import tree_alignment_fast  # noqa: E402

if not tree_alignment_fast.available():
    pytest.skip(f"port not checked on PM4Py {pm4py.__version__}",
                allow_module_level=True)

from pm4py.algo.conformance.alignments.process_tree.variants import (  # noqa: E402
    search_graph_pt as sg,
)
from pm4py.objects.process_tree.obj import Operator, ProcessTree  # noqa: E402
from pm4py.objects.process_tree.utils import generic as ptu  # noqa: E402

from pm4py_ucm.algo import traversal as tv  # noqa: E402
from pm4py_ucm.algo._alignment_snapshot import prepare  # noqa: E402
from pm4py_ucm.algo.discovery.variants.choice_signature import (  # noqa: E402
    assign_node_ids,
)
from pm4py_ucm.algo.tree_alignment_fast import search as fast  # noqa: E402

_OPERATORS = [Operator.SEQUENCE, Operator.XOR, Operator.PARALLEL,
              Operator.LOOP, Operator.OR]


def _random_tree(rng, depth, labels, parent=None):
    if depth == 0 or rng.random() < 0.35:
        label = None if rng.random() < 0.12 else rng.choice(labels)
        return ProcessTree(label=label, parent=parent)
    op = rng.choice(_OPERATORS)
    node = ProcessTree(operator=op, parent=parent)
    width = 2 if op == Operator.LOOP else rng.randint(2, 3)
    node.children = [_random_tree(rng, depth - 1, labels, node)
                     for _ in range(width)]
    return node


def _align(aligner, tree, leaves, seq):
    """Cost and moves (leaves by structural id), or the exception's type."""
    ids = assign_node_ids(tree)
    try:
        result = aligner.align_variant(seq, leaves, tree)
    except Exception as exc:  # PM4Py fails on some trees; so must the port
        return type(exc)
    return result["cost"], [
        (log, model if isinstance(model, str) else ids[id(model)])
        for log, model in result["alignment"]]


def _compare(tree, seqs):
    leaves = frozenset(ptu.get_leaves_as_tuples(tree))
    snap_tree, snap_leaves = prepare(tree, leaves)
    for seq in seqs:
        stock = _align(sg, tree, leaves, seq)
        assert _align(fast, tree, leaves, seq) == stock, (tree, seq)
        assert _align(fast, snap_tree, snap_leaves, seq) == stock, (tree, seq)


@pytest.mark.parametrize("seed", range(4))
def test_random_trees_align_as_in_pm4py(seed):
    """Random trees of every operator (OR included), silent steps and
    duplicate labels, with random traces that include unknown events."""
    rng = random.Random(seed)
    for _ in range(60):
        labels = list("abcdef")[:rng.randint(2, 6)]
        tree = _random_tree(rng, rng.randint(1, 4), labels)
        seqs = [tuple(rng.choice(labels + ["z"])
                      for _ in range(rng.randint(0, 6)))
                for _ in range(5)]
        _compare(tree, seqs)


def test_unkeyed_states_fall_back_to_pm4py_scans(monkeypatch):
    """If a model state could not be keyed, the search scans as PM4Py does
    and still returns its result."""
    monkeypatch.setattr(fast._Search, "_key", lambda self, s: False)
    rng = random.Random(7)
    for _ in range(25):
        labels = list("abcd")
        tree = _random_tree(rng, 3, labels)
        _compare(tree, [tuple(rng.choice(labels) for _ in range(4))
                        for _ in range(3)])


def test_non_string_events_are_matched_as_pm4py_matches_them():
    tree = pm4py.parse_process_tree("X( 'a', ->( 'b', 'c' ) )")
    _compare(tree, [(["a"], "b"), ("b", None, "c")])


def _citizen_journeys():
    path = (Path(__file__).resolve().parents[1] / "web" / "samples"
            / "CitizenJourneys.xes.gz")
    if not path.exists():
        pytest.skip("CitizenJourneys sample not available")
    return pm4py.read_xes(str(path))


def test_a_mined_tree_aligns_its_non_fitting_variants_as_in_pm4py():
    """A real model: the bundled CitizenJourneys log, mined at noise 0.2,
    and its most frequent variants that do not fit."""
    log = _citizen_journeys()
    tree = pm4py.discover_process_tree_inductive(log, noise_threshold=0.2)
    variants = log.groupby("case:concept:name")["concept:name"].agg(tuple)
    counts = variants.value_counts()
    from pm4py_ucm.algo.discovery.variants import parses
    table = parses.replay_sequences(tree, list(counts.index))
    nofit = [s for s in counts.index if not table.parses[s].fits][:8]
    assert nofit, "the sample should have non-fitting variants at noise 0.2"
    _compare(tree, nofit)


def test_repair_uses_the_port_and_keeps_its_per_sequence_deadline():
    tree = pm4py.parse_process_tree("->( 'a', X( 'b', 'c' ), +( 'd', 'e' ) )")
    seqs = [("a", "c", "e"), ("x",)]
    assert tv._aligned_paths_tree(tree, seqs, None, None) == {
        ("a", "c", "e"): ("a", "c", "e", "d"),
        ("x",): ("a", "b", "d", "e"),
    }
    assert isinstance(fast.heapq, tv._HeapqWithDeadline)
    # A spent per-sequence limit stops every search at its first pop.
    assert tv._aligned_paths_tree(tree, seqs, -1.0, None) == {}


def test_refused_snapshot_uses_stock_aligner(monkeypatch):
    class CustomTree(ProcessTree):
        pass

    tree = CustomTree(label="a")
    calls = []
    original = sg.align_variant

    def record(seq, leaves, model):
        calls.append(model)
        return original(seq, leaves, model)

    monkeypatch.setattr(sg, "align_variant", record)
    tv._aligned_paths_tree(tree, [("a",)], None, None)
    assert len(calls) == 1 and calls[0] is tree


@pytest.mark.parametrize("limit", [None, -1.0])
def test_repair_releases_the_tree_index(limit):
    from pm4py_ucm.algo.tree_alignment_fast import semantics as sem
    tree = pm4py.parse_process_tree("->( 'a', 'b' )")
    tv._aligned_paths_tree(tree, [("a",)], limit, None)
    assert sem._subtrees.root is None
    assert not sem._subtrees.keys
