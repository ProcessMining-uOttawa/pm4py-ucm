"""Compatibility checks for replay input preparation and tree repair."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product

import pytest

from pm4py_ucm.algo.discovery.variants import clustering


@pytest.mark.parametrize("kind", ["object", "string", "category", "Int64"])
@pytest.mark.parametrize("timestamps", [True, False])
def test_normalization_preserves_pandas_group_order(kind, timestamps):
    pd = pytest.importorskip("pandas")
    ids = [2, 1, None, 1, 2] if kind == "Int64" else ["z", "a", None, "a", "z"]
    df = pd.DataFrame({"case_id": pd.Series(ids, dtype=kind),
                       "activity": ["B", "C", "?", None, "A"]})
    if kind == "category":
        df["case_id"] = df["case_id"].cat.add_categories(["unused"])
    df.index = [5, 5, 4, 8, 9]
    work = df
    if timestamps:
        df["timestamp"] = [3, 1, 2, 1, 1]
        work = df.sort_values(["case_id", "timestamp"], kind="stable")
    expected = [(str(k), list(map(str, g["activity"].tolist())))
                for k, g in work.groupby("case_id", sort=False)]
    assert clustering._normalise_dataframe(df) == expected


def _model():
    pytest.importorskip("pm4py")
    from pm4py.objects.process_tree.utils.generic import parse, get_leaves_as_tuples
    tree = parse("X( ->( 'a', 'b' ), ->( 'a', 'c' ), +( 'b', 'c' ), tau )")
    return tree, frozenset(get_leaves_as_tuples(tree))


def test_snapshot_keeps_leaf_order_and_never_changes_the_input():
    tree, leaves = _model()
    from pm4py_ucm.algo._alignment_snapshot import prepare
    clone, ordered = prepare(tree, leaves)
    assert tree is not clone and tree == clone and hash(tree) == hash(clone)
    assert [c.label for _, c in ordered] == [c.label for _, c in leaves]
    assert all(i == id(c) for i, c in ordered)
    with pytest.raises(AttributeError):
        clone.children[0].label = "change"
    with pytest.raises(AttributeError):
        clone.children.append(tree)
    tree.children[0].children[0].label = "changed"
    assert clone.children[0].children[0].label == "a"
    assert prepare(tree, leaves)[0].children[0].children[0].label == "changed"
    tree.children[0].parent = None
    assert prepare(tree, leaves)[0] is tree


def test_snapshot_preserves_move_identity_on_ties_and_duplicate_labels():
    tree, leaves = _model()
    from pm4py_ucm.algo._alignment_snapshot import prepare
    from pm4py_ucm.algo.discovery.variants.choice_signature import assign_node_ids
    from pm4py.algo.conformance.alignments.process_tree.variants import search_graph_pt as sg

    def run(pair):
        root, candidates = pair
        ids = assign_node_ids(root)
        for length in range(1, 4):
            for seq in product("abc?", repeat=length):
                result = sg.align_variant(seq, candidates, root)
                yield result["cost"], [
                    (a, b if isinstance(b, str) else ids[id(b)])
                    for a, b in result["alignment"]
                ]

    assert list(run((tree, leaves))) == list(run(prepare(tree, leaves)))


def test_repair_isolation_between_threads_and_unsupported_release(monkeypatch):
    tree, _ = _model()
    import pm4py
    from pm4py_ucm.algo import traversal as tv, _alignment_snapshot
    seqs = [("a", "b"), ("c",), ("z",)]
    expected = tv._aligned_paths_tree(tree, seqs, None, None)
    assert len(expected) == 3
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda limit: tv._aligned_paths_tree(tree, seqs, limit, None),
            [-1, None, None, -1]))
    assert results == [{}, expected, expected, {}]
    monkeypatch.setattr(pm4py, "__version__", "untested")
    monkeypatch.setattr(_alignment_snapshot, "prepare",
                        lambda *_: pytest.fail("snapshot on untested version"))
    assert tv._aligned_paths_tree(tree, seqs, None, None) == expected
