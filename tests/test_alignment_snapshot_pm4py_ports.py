# SPDX-License-Identifier: AGPL-3.0-only
#
# The process trees and traces of the first two tests are ported from
# PM4Py 2.7.23.17 (git commit 035cf45457d4b6f66d0324111a2350a6fd52ae06),
# tests/additional_coverage_test.py (test_process_tree_alignment_variants)
# and tests/remaining_algorithms_coverage_test.py
# (test_process_tree_alignment_entry_points_and_boundaries), by Process
# Intelligence Solutions GmbH. PM4Py's test files carry no notice of their
# own; its repository is distributed under the GNU Affero General Public
# License version 3 (LICENSES/AGPL-3.0-or-later.txt holds that text).
# Ported on 2026-12-16 to the read-only alignment snapshot of pm4py-ucm, and
# on 2026-12-17 to its port of the aligner (pm4py_ucm.algo.tree_alignment_fast).
# See THIRD_PARTY_NOTICES.md.
"""PM4Py's process-tree alignment cases, run on the alignment snapshot.

PM4Py's own tests only check that its tree aligner runs and that fitting
traces cost nothing. Here every case is also aligned on the snapshot
(:mod:`pm4py_ucm.algo._alignment_snapshot`) and by pm4py-ucm's port of the
aligner (:mod:`pm4py_ucm.algo.tree_alignment_fast`), on the snapshot and on
the original tree. All must return the same cost and the same moves, and
PM4Py's is held to an independent optimum: the insert/delete distance to
the nearest word of the tree's language.
"""
import itertools

import pytest

pm4py = pytest.importorskip("pm4py")
from pm4py_ucm.algo import tree_alignment_fast  # noqa: E402

if not tree_alignment_fast.available():
    pytest.skip(f"snapshot not checked on PM4Py {pm4py.__version__}",
                allow_module_level=True)

from pm4py.algo.conformance.alignments.process_tree.variants import (  # noqa: E402
    search_graph_pt as sg,
)
from pm4py.objects.process_tree.utils import generic as ptu  # noqa: E402

from pm4py_ucm.algo._alignment_snapshot import prepare  # noqa: E402
from pm4py_ucm.algo.tree_alignment_fast import search as fast  # noqa: E402
from pm4py_ucm.algo.discovery.variants.choice_signature import (  # noqa: E402
    assign_node_ids,
)

#: PM4Py's scenarios: (tree, a trace that fits it).
PM4PY_FITTING = [
    ("->( 'A', 'B', 'C' )", ("A", "B", "C")),
    ("X( 'A', 'B' )", ("A",)),
    ("+( 'A', 'B' )", ("A", "B")),
    ("*( 'A', 'B' )", ("A", "B", "A")),
]
PM4PY_TREES = [
    "->( 'A', X( 'B', 'C' ), +( 'D', 'E' ) )",
    "->( 'A', X( 'B', 'C' ), +( 'D', 'E' ), *( 'F', 'G' ) )",
]
#: Loop and choice shapes of PM4Py's loop tests, plus duplicate labels.
EXTRA_TREES = [
    "*( 'A', tau )",
    "X( ->( 'a', 'b' ), ->( 'a', 'c' ), +( 'b', 'c' ), tau )",
]


def _align(tree, leaves, seq, aligner=sg):
    ids = assign_node_ids(tree)
    result = aligner.align_variant(seq, leaves, tree)
    return result["cost"], [
        (log, model if isinstance(model, str) else ids[id(model)])
        for log, model in result["alignment"]]


def _both(tree_string, seq):
    tree = pm4py.parse_process_tree(tree_string)
    leaves = frozenset(ptu.get_leaves_as_tuples(tree))
    stock = _align(tree, leaves, seq)
    snap_tree, snap_leaves = prepare(tree, leaves)
    assert snap_tree is not tree
    snap = _align(snap_tree, snap_leaves, seq)
    # The port, as pm4py-ucm runs it (on the snapshot) and on PM4Py's tree.
    assert _align(snap_tree, snap_leaves, seq, fast) == snap, seq
    assert _align(tree, leaves, seq, fast) == stock, seq
    return stock, snap


@pytest.mark.parametrize("tree_string,trace", PM4PY_FITTING)
def test_pm4py_fitting_scenarios_cost_nothing_on_the_snapshot(tree_string,
                                                              trace):
    stock, snap = _both(tree_string, trace)
    assert snap == stock
    assert snap[0] == 0


def test_pm4py_entry_point_variants_align_alike():
    tree = PM4PY_TREES[0]
    for seq in [("A", "B", "D", "E"), ("A", "C", "E", "D"), ("A", "X")]:
        stock, snap = _both(tree, seq)
        assert snap == stock


def _language(tree, maxlen):
    """Every word of ``tree`` with at most ``maxlen`` visible events."""
    op = None if tree.operator is None else tree.operator.value
    if op is None:
        return {(tree.label,)} if tree.label is not None else {()}
    subs = [_language(c, maxlen) for c in tree.children]
    if op == "X":
        return set().union(*subs)
    if op == "->":
        out = {()}
        for words in subs:
            out = {a + b for a in out for b in words
                   if len(a) + len(b) <= maxlen}
        return out
    if op == "+":
        out = {()}
        for words in subs:
            mixed = set()
            for a in out:
                for b in words:
                    n = len(a) + len(b)
                    if n > maxlen:
                        continue
                    for picks in itertools.combinations(range(n), len(b)):
                        ia, ib, w = iter(a), iter(b), []
                        chosen = set(picks)
                        for i in range(n):
                            w.append(next(ib) if i in chosen else next(ia))
                        mixed.add(tuple(w))
            out = mixed
        return out
    if op == "*":
        do, redo = subs[0], subs[1]
        out, frontier = set(do), set(do)
        while frontier:
            frontier = {a + r + d for a in frontier for r in redo
                        for d in do if len(a) + len(r) + len(d) <= maxlen}
            frontier -= out
            out |= frontier
        return out
    raise ValueError(op)


def _distance(seq, word):
    lcs = [[0] * (len(word) + 1) for _ in range(len(seq) + 1)]
    for i, x in enumerate(seq):
        for j, y in enumerate(word):
            lcs[i + 1][j + 1] = (lcs[i][j] + 1 if x == y
                                 else max(lcs[i][j + 1], lcs[i + 1][j]))
    return len(seq) + len(word) - 2 * lcs[-1][-1]


#: The one case found where PM4Py's tree aligner (2.7.23.17) misses the
#: optimum: 7 where inserting A, B, D, E and one G costs 5. The snapshot
#: and the port must reproduce PM4Py, not correct it.
PM4PY_SUBOPTIMAL = {(PM4PY_TREES[1], ("F", "G", "F", "F")): 7}


@pytest.mark.parametrize("tree_string", PM4PY_TREES + EXTRA_TREES)
def test_every_short_trace_aligns_alike_and_optimally(tree_string):
    tree = pm4py.parse_process_tree(tree_string)
    alphabet = sorted({leaf.label for _, leaf in ptu.get_leaves_as_tuples(tree)
                       if leaf.label is not None}) + ["X"]
    words = _language(tree, 12)
    cases = [seq for length in range(4)
             for seq in itertools.product(alphabet, repeat=length)]
    cases += [seq for tree, seq in PM4PY_SUBOPTIMAL if tree == tree_string]
    for seq in cases:
        stock, snap = _both(tree_string, seq)
        assert snap == stock, seq
        best = min(_distance(seq, w) for w in words)
        assert stock[0] == PM4PY_SUBOPTIMAL.get((tree_string, seq), best), seq
