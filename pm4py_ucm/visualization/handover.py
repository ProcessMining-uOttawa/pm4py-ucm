"""Graphviz rendering of a :class:`~pm4py_ucm.algo.handover.HandoverNetwork`.

One node per performer, coloured like the performer's component on the
UCM (:func:`~pm4py_ucm.objects.ucm.util.component_colors.component_color`),
so the two views read together; one edge per ordered pair with a width
by hand-off count, and an optional heat-map that colours edges by their
median hand-off delay. Hover text on nodes and edges carries the numbers
(the SVG keeps it as ``<title>`` elements, which browsers show on hover).
"""
from __future__ import annotations

from typing import Dict, Optional

from ..algo.handover import HandoverEdge, HandoverNetwork, PerformerStats
from ..algo.performance import _format_duration
from ..objects.ucm.util.component_colors import component_color
from .ucm import dot as _dot
from .ucm.svg import _inject_tooltips
from .ucm.variants.classic import _heat_color

_MIN_PEN = 1.0
_MAX_PEN = 6.0


def _node_tip(p: PerformerStats, net: HandoverNetwork,
              currency: str = "") -> str:
    bits = [f"{p.name}: {p.events:,} events in {p.cases:,} cases"]
    bits.append(f"hands over {p.handed_out:,}, receives {p.received:,}")
    if p.kept:
        bits.append(f"keeps {p.kept:,} (hand-offs to itself)")
    if net.costed and p.cost is not None:
        from ..algo.cost import format_cost
        bits.append(f"its work costs {format_cost(p.cost, currency)}")
    return "; ".join(bits)


def _edge_tip(e: HandoverEdge, net: HandoverNetwork,
              currency: str = "") -> str:
    text = (f"{e.source} → {e.target}: {e.count:,} hand-offs in "
            f"{e.cases:,} cases")
    if e.median_delay is not None:
        text += (f"; delay median {_format_duration(e.median_delay)}, "
                 f"P90 {_format_duration(e.p90_delay)}")
    if net.costed and e.cost is not None:
        from ..algo.cost import format_cost
        text += f"; work received costs {format_cost(e.cost, currency)}"
    pairs = e.top_activity_pairs(3)
    if pairs:
        text += "; via " + ", ".join(f"{a} → {b} ({n:,})" for (a, b), n in pairs)
    return text


def handover_graph(net: HandoverNetwork, *, heatmap: bool = False,
                   min_count: int = 1, top: Optional[int] = None,
                   rankdir: str = "LR", node_urls: bool = False,
                   currency: str = ""):
    """A ``graphviz.Digraph`` of the network.

    ``min_count`` / ``top`` thin the edges (a performer with no remaining
    edge is still drawn). ``heatmap`` colours each edge from pale to dark
    red by its median delay, on the diagram's own scale, and labels it
    with the delay. ``node_urls`` gives every node an ``href`` of
    ``#pm-performer-<name>``, so a viewer can react to a click. On a
    network mined with cost columns the hover text of a node names what
    its work costs and that of an edge what the work received costs,
    labelled with ``currency``.
    """
    import graphviz

    edges = net.top_edges(top, min_count=min_count)
    g = graphviz.Digraph("handover", format="svg")
    # An opaque white canvas: the SVG is embedded in the app's viewer and
    # in a dashboard card, whose dark theme would otherwise show through
    # and leave the labels unreadable (the model's render is white too).
    g.attr(rankdir=rankdir, splines="true", nodesep="0.4", ranksep="0.7",
           bgcolor="white")
    g.attr("node", shape="box", style="rounded,filled", fontname="Helvetica",
           fontsize="11", margin="0.15,0.08")
    g.attr("edge", fontname="Helvetica", fontsize="9", color="#555555",
           arrowsize="0.8")

    tips: Dict[str, str] = {}
    names = {}
    for i, p in enumerate(sorted(net.performers.values(),
                                 key=lambda p: (-p.events, p.name))):
        nid = f"p{i}"
        names[p.name] = nid
        fill, border = component_color(p.name)
        label = f"{p.name}\\n{p.events:,} events"
        if p.kept:
            label += f" · keeps {p.kept:,}"
        attrs = {"fillcolor": fill, "color": border, "label": label}
        if node_urls:
            attrs["href"] = f"#pm-performer-{p.name}"
        g.node(nid, **attrs)
        tips[nid] = _node_tip(p, net, currency)

    max_count = max((e.count for e in edges), default=1)
    delays = [e.median_delay for e in edges if e.median_delay is not None]
    lo = min(delays) if delays else 0.0
    hi = max(delays) if delays else 0.0
    for e in edges:
        src, dst = names.get(e.source), names.get(e.target)
        if src is None or dst is None:
            continue
        pen = _MIN_PEN + (_MAX_PEN - _MIN_PEN) * (e.count / max_count)
        attrs = {"penwidth": f"{pen:.2f}", "label": f"{e.count:,}"}
        if heatmap and e.median_delay is not None:
            t = 1.0 if hi <= lo else (e.median_delay - lo) / (hi - lo)
            attrs["color"] = _heat_color(t, True)
            attrs["fontcolor"] = attrs["color"]
            attrs["label"] = f"{e.count:,}\\n{_format_duration(e.median_delay)}"
        g.edge(src, dst, **attrs)
        tips[f"{src}&#45;&gt;{dst}"] = _edge_tip(e, net, currency)
    g._pm_tips = tips  # consumed by handover_svg
    return g


def handover_svg(net: HandoverNetwork, **kwargs) -> str:
    """The network as one inline SVG string with hover text."""
    g = handover_graph(net, **kwargs)
    svg = _dot.pipe(g, "svg").decode("utf-8")
    return _inject_tooltips(svg, getattr(g, "_pm_tips", {}))
