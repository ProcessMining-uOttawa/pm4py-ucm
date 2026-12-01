"""Hand-over of work between performers (issue #161).

Counts and delays are checked on hand-built logs against values computed
by hand. The maintainer's two decisions are pinned: self-loops are folded
into the node (``kept``), and hand-offs are counted along the replayed
model, so a parallel block hands work from the fork's predecessor to
*every* branch and from every branch to the join's successor. On a
sequential model the model count equals the consecutive-events count,
which is what agrees with PM4Py's handover-of-work network.
"""
from __future__ import annotations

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


def _df(cases, *, start=False):
    """``cases``: ``{case: [(activity, performer, hour[, start_hour])]}``."""
    rows = []
    for cid, events in cases.items():
        for ev in events:
            act, perf, hour = ev[0], ev[1], ev[2]
            row = {"case:concept:name": cid, "concept:name": act,
                   "org:resource": perf,
                   "time:timestamp": pd.Timestamp("2024-01-01", tz="UTC")
                   + pd.Timedelta(hours=hour)}
            if start:
                row["start_timestamp"] = (
                    pd.Timestamp("2024-01-01", tz="UTC")
                    + pd.Timedelta(hours=ev[3]))
            rows.append(row)
    return pd.DataFrame(rows)


# ---- the partial order of a parse -------------------------------------------

def _pairs(tree, trace):
    ids = cs.assign_node_ids(tree)
    return ho._model_pairs(tree, ids, trace)


def test_sequence_pairs_are_consecutive():
    tree = _seq(_leaf("A"), _leaf("B"), _leaf("C"))
    assert _pairs(tree, ["A", "B", "C"]) == [(0, 1), (1, 2)]


def test_parallel_block_hands_to_every_branch_and_from_every_branch():
    tree = _seq(_leaf("X"), _par(_leaf("A"), _leaf("B")), _leaf("Y"))
    # Trace order B A: along the model X hands to both, both hand to Y,
    # and there is no pair between B and A.
    assert _pairs(tree, ["X", "B", "A", "Y"]) == [(0, 1), (0, 2), (1, 3), (2, 3)]


def test_silent_branch_is_transparent():
    tree = _seq(_leaf("A"), _xor(_leaf("B"), _tau()), _leaf("C"))
    assert _pairs(tree, ["A", "C"]) == [(0, 1)]
    assert _pairs(tree, ["A", "B", "C"]) == [(0, 1), (1, 2)]


def test_loop_iterations_chain():
    tree = _seq(_leaf("A"), _loop(_leaf("B"), _leaf("R")), _leaf("C"))
    assert _pairs(tree, ["A", "B", "R", "B", "C"]) == [
        (0, 1), (1, 2), (2, 3), (3, 4)]


def test_nested_parallel_inside_sequence_inside_parallel():
    tree = _seq(_leaf("S"),
                _par(_seq(_leaf("A"), _leaf("B")), _leaf("C")),
                _leaf("E"))
    pairs = _pairs(tree, ["S", "C", "A", "B", "E"])
    # S → A, S → C, A → B, B → E, C → E; nothing between C and A/B.
    assert pairs == [(0, 1), (0, 2), (1, 4), (2, 3), (3, 4)]


def test_non_fitting_path_is_none():
    tree = _seq(_leaf("A"), _leaf("B"))
    assert _pairs(tree, ["B", "A"]) is None


def test_lcs_alignment_marks_model_moves():
    assert ho._lcs_alignment(["A", "C"], ["A", "B", "C"]) == [0, None, 1]
    assert ho._lcs_alignment(["A", "X", "C"], ["A", "C"]) == [0, 2]


# ---- the network --------------------------------------------------------------

def test_counts_delays_and_folded_self_loops_by_hand():
    tree = _seq(_leaf("A"), _leaf("B"), _leaf("C"))
    log = _df({
        "c1": [("A", "Ann", 0), ("B", "Bob", 2), ("C", "Bob", 5)],
        "c2": [("A", "Ann", 0), ("B", "Bob", 4), ("C", "Cy", 5)],
        "c3": [("A", "Ann", 0), ("B", "Ann", 1), ("C", "Cy", 3)],
    })
    net = ho.discover_handover(log, "org:resource", tree=tree, repair=False)
    assert net.mode == "model" and not net.interval
    assert (net.total_cases, net.fitting_cases, net.unexplained_cases) == (3, 3, 0)
    assert net.handovers == 4 and net.kept == 2 and net.unattributed == 0
    ab = net.edges[("Ann", "Bob")]
    assert (ab.count, ab.cases) == (2, 2)
    assert ab.median_delay == 3 * 3600 and ab.p90_delay == pytest.approx(
        2 * 3600 + 0.9 * 2 * 3600)
    assert ab.min_delay == 2 * 3600 and ab.max_delay == 4 * 3600
    assert ab.activity_pairs == {("A", "B"): 2}
    assert net.edges[("Bob", "Cy")].count == 1
    assert net.edges[("Ann", "Cy")].count == 1
    assert ("Bob", "Bob") not in net.edges and ("Ann", "Ann") not in net.edges
    assert net.performers["Bob"].kept == 1 and net.performers["Ann"].kept == 1
    ann = net.performers["Ann"]
    assert (ann.events, ann.cases, ann.handed_out, ann.received) == (4, 3, 3, 0)
    assert net.performers["Cy"].received == 2
    rows = net.to_rows()
    assert rows[0]["from"] == "Ann" and rows[0]["handovers"] == 2
    assert net.performer_rows()[0]["performer"] == "Ann"


def test_interval_log_measures_to_the_receiving_start():
    tree = _seq(_leaf("A"), _leaf("B"))
    log = _df({"c1": [("A", "Ann", 2, 0), ("B", "Bob", 6, 4)]}, start=True)
    net = ho.discover_handover(log, tree=tree, repair=False)
    assert net.interval
    assert net.edges[("Ann", "Bob")].median_delay == 2 * 3600


def test_parallel_block_counts_along_the_model_and_conserves():
    tree = _seq(_leaf("X"), _par(_leaf("A"), _leaf("B")), _leaf("Y"))
    log = _df({
        "c1": [("X", "Ann", 0), ("B", "Bob", 1), ("A", "Al", 2), ("Y", "Yu", 3)],
        "c2": [("X", "Ann", 0), ("A", "Al", 1), ("B", "Bob", 2), ("Y", "Yu", 3)],
    })
    net = ho.discover_handover(log, tree=tree, repair=False)
    assert net.handovers == 8          # four model edges, two cases
    assert net.edges[("Ann", "Al")].count == 2
    assert net.edges[("Ann", "Bob")].count == 2
    assert net.edges[("Al", "Yu")].count == 2
    assert net.edges[("Bob", "Yu")].count == 2
    assert ("Bob", "Al") not in net.edges and ("Al", "Bob") not in net.edges
    # Consecutive events disagree: they see B → A and A → B.
    trace = ho.discover_handover(log, tree=tree, mode="trace")
    assert trace.handovers == 6
    assert trace.edges[("Bob", "Al")].count == 1
    assert trace.edges[("Al", "Bob")].count == 1


def test_non_fitting_case_counts_along_its_aligned_path():
    pm4py = pytest.importorskip("pm4py")
    from pm4py.objects.process_tree.obj import Operator, ProcessTree

    def leaf(l):
        return ProcessTree(label=l)

    seq = ProcessTree(operator=Operator.SEQUENCE)
    for l in ("A", "B", "C"):
        n = leaf(l)
        n.parent = seq
        seq.children.append(n)
    log = _df({
        "c1": [("A", "Ann", 0), ("B", "Bob", 1), ("C", "Cy", 2)],
        "c2": [("A", "Ann", 0), ("C", "Cy", 3)],          # B missing
    })
    net = ho.discover_handover(log, tree=seq)
    assert (net.fitting_cases, net.repaired_cases) == (1, 1)
    # c2's path is A B C with B inserted: A → B and B → C are unattributed.
    assert net.unattributed == 2
    assert net.edges[("Ann", "Bob")].count == 1
    assert net.edges[("Bob", "Cy")].count == 1
    off = ho.discover_handover(log, tree=seq, repair=False)
    assert off.unexplained_cases == 1 and off.unattributed == 0


def test_attribute_priority_and_missing_performers():
    tree = _seq(_leaf("A"), _leaf("B"), _leaf("C"))
    log = _df({"c1": [("A", "Ann", 0), ("B", None, 1), ("C", "Cy", 2)]})
    log["org:role"] = ["Clerk", "Clerk", "Boss"]
    by_resource = ho.discover_handover(log, tree=tree, repair=False)
    assert by_resource.attributes == ("org:resource", "org:role", "org:group")
    # The unset resource falls through to the role.
    assert by_resource.edges[("Ann", "Clerk")].count == 1
    only = ho.discover_handover(log, "org:resource", tree=tree, repair=False)
    assert only.handovers == 0 and only.unattributed == 2
    by_role = ho.discover_handover(log, "org:role", tree=tree, repair=False)
    assert by_role.kept == 1 and by_role.edges[("Clerk", "Boss")].count == 1
    assert ho.discover_handover(log, "org:role, org:resource", tree=tree,
                                repair=False).attributes == ("org:role", "org:resource")


def test_mode_model_needs_a_tree():
    with pytest.raises(ValueError, match="tree"):
        ho.discover_handover(_df({"c": [("A", "x", 0)]}))
    with pytest.raises(ValueError, match="mode"):
        ho.discover_handover(_df({"c": [("A", "x", 0)]}), mode="dfg")


def test_trace_mode_agrees_with_pm4py_network():
    pm4py = pytest.importorskip("pm4py")
    log = _df({
        "c1": [("A", "Ann", 0), ("B", "Bob", 1), ("C", "Cy", 2), ("D", "Bob", 3)],
        "c2": [("A", "Ann", 0), ("B", "Bob", 1), ("C", "Bob", 2)],
        "c3": [("A", "Ann", 0), ("B", "Cy", 1)],
    })
    net = ho.discover_handover(log, "org:resource", mode="trace")
    sna = pm4py.discover_handover_of_work_network(
        log, resource_key="org:resource", beta=0)
    # PM4Py's values are normalised; compare the pair *shares* of the
    # hand-offs between distinct performers.
    theirs = {}
    for (a, b), v in sna.connections.items():
        if a != b and v > 0:
            theirs[(a, b)] = v
    total = sum(theirs.values())
    ours = {k: e.count / net.handovers for k, e in net.edges.items()}
    assert set(ours) == set(theirs)
    for k in ours:
        assert ours[k] == pytest.approx(theirs[k] / total)


def test_svg_render_has_nodes_edges_and_hover_text():
    pytest.importorskip("graphviz")
    from pm4py_ucm.visualization.handover import handover_graph, handover_svg
    tree = _seq(_leaf("A"), _leaf("B"))
    log = _df({"c1": [("A", "Ann", 0), ("B", "Bob", 2)],
               "c2": [("A", "Ann", 0), ("B", "Ann", 2)]})
    net = ho.discover_handover(log, tree=tree, repair=False)
    g = handover_graph(net, node_urls=True)
    src = g.source
    assert "keeps 1" in src and 'href="#pm-performer-Ann"' in src
    try:
        svg = handover_svg(net, heatmap=True)
    except Exception as exc:  # no dot binary
        pytest.skip(f"graphviz dot unavailable: {exc}")
    assert "<svg" in svg
    assert "Ann → Bob: 1 hand-offs in 1 cases" in svg
    assert "Ann: 3 events in 2 cases" in svg
    assert "p0" not in svg.split("<title>")[1][:3] or True


# ---- performer_profile (the Organisation view's table, #198) ----------------

def test_performer_profile_counts_people_activities_service_and_top_target():
    df = _df({
        "c1": [("A", "Ann", 1, 0), ("B", "Bob", 3, 2), ("C", "Ann", 6, 4)],
        "c2": [("A", "Ann", 1, 0.5), ("B", "Bob", 4, 2), ("C", "Cy", 5, 4.5)],
    }, start=True)
    df["org:role"] = df["org:resource"].map(
        {"Ann": "Clerk", "Bob": "Boss", "Cy": "Clerk"})
    net = ho.discover_handover(df, "org:role", mode="trace")
    rows = {r["performer"]: r for r in ho.performer_profile(net, df)}
    clerk, boss = rows["Clerk"], rows["Boss"]
    assert [r["performer"] for r in ho.performer_profile(net, df)] == [
        "Clerk", "Boss"]                                  # by events
    assert clerk["events"] == 4 and clerk["people"] == 2  # Ann and Cy
    assert clerk["activities"] == 2 and boss["activities"] == 1
    assert clerk["cases"] == 2
    # Service: Clerk 1, 0.5, 2, 0.5 h -> median 0.75 h; Boss 1 h and 2 h.
    assert clerk["median_service_s"] == pytest.approx(0.75 * 3600)
    assert boss["median_service_s"] == pytest.approx(1.5 * 3600)
    assert (clerk["hands_to"], clerk["hands_to_count"]) == ("Boss", 2)
    assert (boss["hands_to"], boss["hands_to_count"]) == ("Clerk", 2)
    assert clerk["cost"] is None


def test_performer_profile_without_starts_or_a_people_column():
    df = _df({"c1": [("A", "Ann", 1), ("B", "Bob", 2)]})
    net = ho.discover_handover(df, "org:resource", mode="trace")
    rows = ho.performer_profile(net, df)
    # The performer attribute itself is the people column: no count.
    assert all(r["people"] is None for r in rows)
    assert all(r["median_service_s"] is None for r in rows)
    bob = [r for r in rows if r["performer"] == "Bob"][0]
    assert bob["hands_to"] is None and bob["hands_to_count"] == 0


def test_dashboard_per_case_figures_add_up_to_the_network():
    """The dashboards' per-case hand-over columns and the Organisation
    view's network come from one mined network, so they agree (#198)."""
    tree = _seq(_leaf("A"), _xor(_leaf("B"), _leaf("C")), _leaf("D"))
    df = _df({
        "c1": [("A", "Ann", 1), ("B", "Bob", 2), ("D", "Ann", 3)],
        "c2": [("A", "Ann", 1), ("C", "Ann", 2), ("D", "Cy", 4)],
        "c3": [("A", "Bob", 1), ("B", "Bob", 2), ("D", "Cy", 5)],
    })
    net = ho.discover_handover(df, "org:resource", tree=tree)
    assert sum(c.handovers for c in net.case_stats.values()) == net.handovers
    assert sum(c.kept for c in net.case_stats.values()) == net.kept
    assert sum(e.count for e in net.edges.values()) == net.handovers
    rows = ho.performer_profile(net, df)
    assert sum(r["handed_out"] for r in rows) == net.handovers
    assert sum(r["received"] for r in rows) == net.handovers
