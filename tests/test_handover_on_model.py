"""One hand-over shown on the model (#350): which activities and arcs a
pair of performers' hand-offs run on, the count on each arc, and the SVG
that highlights them with the rest dimmed.

Pure: the library only (``pairs_on_model`` and ``model_to_svg``), on
models converted from hand-written process trees and a hand-over network
discovered on a small log.
"""
from __future__ import annotations

import re

import pandas as pd
import pytest

pytest.importorskip("pm4py")

from pm4py.objects.process_tree.utils.generic import parse  # noqa: E402

import pm4py_ucm  # noqa: E402
from pm4py_ucm.algo.performance import pairs_on_model  # noqa: E402
from pm4py_ucm.objects.ucm.obj import UCM  # noqa: E402
from pm4py_ucm.visualization.ucm import svg as svgmod  # noqa: E402

#: X, then A and B in parallel, then Y. Alice does X, Bob A and B, Carol Y:
#: Alice hands work to Bob on two model edges (X→A and X→B), and Bob to
#: Carol on two (A→Y, B→Y) that share the arc after the join.
TREE = "->( 'X', +( 'A', 'B'), 'Y')"
WHO = {"X": "Alice", "A": "Bob", "B": "Bob", "Y": "Carol"}


def _log(n_cases=3):
    rows = []
    for c in range(n_cases):
        for k, act in enumerate("XABY"):
            rows.append({
                "case:concept:name": f"c{c}", "concept:name": act,
                "org:resource": WHO[act],
                "time:timestamp": pd.Timestamp("2024-01-01", tz="UTC")
                + pd.Timedelta(hours=k)})
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def net():
    return pm4py_ucm.discover_handover(_log(), "org:resource",
                                       tree=parse(TREE))


def _names(ucm):
    """``id(element) → readable name``: an activity by its name, a node by
    its type, an arc as ``source → target``."""
    out = {}
    for m in ucm.maps:
        for n in m.nodes:
            out[id(n)] = (n.resp_def.name if isinstance(n, UCM.RespRef)
                          else type(n).__name__)
        for c in m.connections:
            out[id(c)] = f"{out[id(c.source)]}->{out[id(c.target)]}"
    return out


def _activity_arcs(ucm, where):
    """The highlighted arcs as ``(first activity, last activity) → count``
    for the arcs that leave or reach an activity."""
    names = _names(ucm)
    return sorted((names[a], n) for a, n in where.arcs.items())


def test_the_network_hands_over_on_two_model_edges(net):
    edge = net.edges[("Alice", "Bob")]
    assert edge.count == 6
    assert edge.activity_pairs == {("X", "A"): 3, ("X", "B"): 3}


def test_a_pair_on_two_edges_lights_both_branches_and_their_activities(net):
    ucm = pm4py_ucm.convert_to_ucm(parse(TREE))
    names = _names(ucm)
    where = pairs_on_model(ucm, net.edges[("Alice", "Bob")].activity_pairs)
    # The activities handing over and receiving; Y is not one of them.
    assert sorted(names[a] for a in where.activities) == ["A", "B", "X"]
    # From X to the fork both pairs walk (6); one branch each after it (3).
    arcs = _activity_arcs(ucm, where)
    assert arcs == sorted([
        ("X->EmptyPoint", 6), ("EmptyPoint->AndFork", 6),
        ("AndFork->EmptyPoint", 3), ("AndFork->EmptyPoint", 3),
        ("EmptyPoint->A", 3), ("EmptyPoint->B", 3)])
    # A count on the arc that starts each segment, not on the bends that
    # only continue it.
    assert sorted((names[a], where.arcs[a]) for a in where.labelled) == \
        sorted([("X->EmptyPoint", 6), ("AndFork->EmptyPoint", 3),
                ("AndFork->EmptyPoint", 3)])
    # Nothing towards Y, and every arc is accounted for.
    assert not any("Y" in names[a] for a in where.arcs)
    assert where.count == 6 and where.placed == {("X", "A"): 3,
                                                 ("X", "B"): 3}
    assert where.unplaced == {} and where.maps == [0]


def test_an_arc_two_pairs_share_shows_their_sum(net):
    ucm = pm4py_ucm.convert_to_ucm(parse(TREE))
    names = _names(ucm)
    where = pairs_on_model(ucm, net.edges[("Bob", "Carol")].activity_pairs)
    assert sorted(names[a] for a in where.activities) == ["A", "B", "Y"]
    arcs = dict((names[a], n) for a, n in where.arcs.items()
                if names[a].startswith(("A->", "B->", "AndJoin")))
    assert arcs == {"A->EmptyPoint": 3, "B->EmptyPoint": 3,
                    "AndJoin->EmptyPoint": 6}
    assert where.count == 6


def test_a_pair_the_model_does_not_have_is_reported_not_placed():
    ucm = pm4py_ucm.convert_to_ucm(parse(TREE))
    where = pairs_on_model(ucm, {("X", "A"): 2, ("Y", "X"): 5,
                                 ("Q", "Z"): 1})
    assert where.placed == {("X", "A"): 2}
    assert where.unplaced == {("Y", "X"): 5, ("Q", "Z"): 1}
    assert pairs_on_model(ucm, {}).arcs == {}


def test_a_decomposed_model_lights_each_map_and_the_stub_leading_there():
    tree = parse("->( 'S', ->( 'A', 'B', 'C', 'D'), 'E')")
    ucm = pm4py_ucm.convert_to_ucm(
        tree, decomposition={"max_leaves_per_map": 4,
                             "min_leaves_to_decompose": 2})
    assert len(ucm.maps) == 2
    names = _names(ucm)
    stub = next(n for n in ucm.maps[0].nodes if isinstance(n, UCM.Stub))
    # Inside the plug-in only: the stub on the root map stays in view.
    inner = pairs_on_model(ucm, {("B", "C"): 4})
    assert inner.maps == [1] and id(stub) in inner.nodes
    assert sorted(names[a] for a in inner.activities) == ["B", "C"]
    # Across the stub: an arc on each map.
    across = pairs_on_model(ucm, {("S", "A"): 2})
    assert across.maps == [0, 1]
    assert sorted(names[a] for a in across.activities) == ["A", "S"]
    assert set(across.arcs.values()) == {2}


def _classes(svg, kind):
    """How many ``<g>`` of ``kind`` (node, edge) carry the highlight."""
    on = re.findall(rf'<g id="[^"]*" class="{kind} pm&#45;ho&#45;on"', svg)
    every = re.findall(rf'<g id="[^"]*" class="{kind}[" ]', svg)
    return len(on), len(every)


@pytest.mark.parametrize("style", ["ucm", "bpmn"])
def test_the_svg_highlights_the_pair_and_dims_the_rest(net, style):
    ucm = pm4py_ucm.convert_to_ucm(parse(TREE))
    pairs = net.edges[("Alice", "Bob")].activity_pairs
    svg = svgmod.model_to_svg(ucm, style, highlight_pairs=pairs,
                              highlight_title="Hand-over Alice → Bob")
    # The dimming is on, carried in the file.
    assert svg.startswith(f'<svg class="{svgmod.HIGHLIGHT_SVG}"')
    assert "opacity:.22" in svg
    # The six arcs, the activities and the routing nodes between them.
    on, every = _classes(svg, "edge")
    assert on == 6 and every > on
    on, every = _classes(svg, "node")
    assert on == 7 and every > on    # X, A, B, the fork, three bends
    # The counts, in the highlight's colour, and the hover text.
    labels = re.findall(
        rf'fill="{svgmod.HIGHLIGHT_COLOR}">(\d+)</text>', svg)
    assert sorted(labels) == ["3", "3", "6"]
    assert "Hand-over Alice → Bob\n6 hand-offs on this arc" in svg


def test_without_a_highlight_the_svg_is_unchanged(net):
    ucm = pm4py_ucm.convert_to_ucm(parse(TREE))
    plain = svgmod.model_to_svg(ucm, "ucm")
    assert "pm-ho" not in plain and "<style>" not in plain
    assert plain == svgmod.model_to_svg(ucm, "ucm", highlight_pairs={})


def test_the_highlight_goes_through_the_coverage_colours(net):
    ucm = pm4py_ucm.convert_to_ucm(parse(TREE))
    hl = svgmod.highlight_render(ucm, net.edges[("Alice", "Bob")]
                                 .activity_pairs)
    # The colours go through the coverage channel, which the renderer
    # gives precedence over the heat-map.
    assert hl["colors"] and set(hl["colors"].values()) == {
        svgmod.HIGHLIGHT_COLOR}
    assert set(hl["xlabels"]) == hl["where"].labelled
