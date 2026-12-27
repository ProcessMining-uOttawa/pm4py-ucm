"""Graphviz rendering of a :class:`~pm4py_ucm.algo.handover.HandoverNetwork`.

One node per performer, coloured like the performer's component on the
UCM (:func:`~pm4py_ucm.objects.ucm.util.component_colors.component_color`),
so the two views read together; one edge per ordered pair with a width
by hand-off count, coloured on a ramp by the count (blue), the median
hand-off delay (red) or the cost of the work received per hand-off
(brown) — the model heat-map's own three ramps, so a colour means the
same thing in both views. Hover text on nodes and edges carries the
numbers (the SVG keeps it as ``<title>`` elements, which browsers show
on hover).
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

#: What the edges are coloured by, and the model heat-map's ramp kind
#: each one uses (:func:`~.ucm.variants.classic.heat_kind`'s names).
COLOUR_BY = {"count": "count", "delay": "time", "cost": "cost"}
COLOUR_BY_LABELS = {"count": "Hand-offs (blue)",
                    "delay": "Median delay (red)",
                    "cost": "Cost per hand-off (brown)"}


def colour_options(net: HandoverNetwork) -> list:
    """The ``colour_by`` values this network supports: cost only when it
    was mined with cost columns."""
    return ["count", "delay"] + (["cost"] if net.costed else [])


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
        w = net.clock == "working"
        text += (f"; delay median {_format_duration(e.median_delay, w)}, "
                 f"P90 {_format_duration(e.p90_delay, w)}")
    if net.costed and e.cost is not None:
        from ..algo.cost import format_cost
        text += (f"; work received costs {format_cost(e.cost, currency)}"
                 f" ({format_cost(e.cost_per_handover, currency)} per hand-off)")
    pairs = e.top_activity_pairs(3)
    if pairs:
        text += "; via " + ", ".join(f"{a} → {b} ({n:,})" for (a, b), n in pairs)
    return text


def handover_graph(net: HandoverNetwork, *, colour_by: str = "count",
                   heatmap: bool = False,
                   min_count: int = 1, top: Optional[int] = None,
                   rankdir: str = "LR", node_urls: bool = False,
                   currency: str = ""):
    """A ``graphviz.Digraph`` of the network.

    ``min_count`` / ``top`` thin the edges (a performer with no remaining
    edge is still drawn). Edge width always follows the hand-off count;
    ``colour_by`` picks what the colour ramp says, on the diagram's own
    scale, pale to dark: ``"count"`` (blue; the width's own number),
    ``"delay"`` (red, the median delay, which the label then shows) or
    ``"cost"`` (brown, the cost of the work received **per hand-off**,
    shown in the label; falls back to the count on a network without
    costs). ``heatmap=True`` is the older spelling of ``colour_by="delay"``.
    ``node_urls`` gives every node an ``href`` of ``#pm-performer-<name>``,
    so a viewer can react to a click, and the SVG classes a viewer needs to
    highlight one performer's hand-offs: ``pm-perf pm-<id>`` on a node,
    ``pm-from-<id> pm-to-<id>`` on an edge. On a network mined with cost columns
    the hover text of a node names what its work costs and that of an
    edge what the work received costs, labelled with ``currency``.
    """
    import graphviz

    if heatmap and colour_by == "count":
        colour_by = "delay"
    if colour_by == "cost" and not net.costed:
        colour_by = "count"
    if colour_by not in COLOUR_BY:
        raise ValueError(f"colour_by must be one of {sorted(COLOUR_BY)}, "
                         f"not {colour_by!r}")
    kind = COLOUR_BY[colour_by]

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
        # A backslash of the name is one, not a Graphviz escape.
        shown = p.name.replace("\\", "\\\\")
        label = f"{shown}\\n{p.events:,} events"
        if p.kept:
            label += f" · keeps {p.kept:,}"
        attrs = {"fillcolor": fill, "color": border, "label": label}
        if node_urls:
            attrs["href"] = f"#pm-performer-{p.name}"
            # The viewer highlights a clicked performer's in- and out-flow:
            # its node carries pm-<id>, each edge pm-from-<id> pm-to-<id>.
            attrs["class"] = f"pm-perf pm-{nid}"
        g.node(nid, **attrs)
        tips[nid] = _node_tip(p, net, currency)

    max_count = max((e.count for e in edges), default=1)
    # The coloured quantity per edge (None = uncoloured, grey), and its
    # label line under the count.
    if colour_by == "delay":
        def value(e):
            return e.median_delay

        def second_line(e):
            return _format_duration(e.median_delay,
                                    net.clock == "working")
    elif colour_by == "cost":
        from ..algo.cost import format_cost

        def value(e):
            return e.cost_per_handover

        def second_line(e):
            return format_cost(e.cost_per_handover, currency)
    else:
        def value(e):
            return float(e.count)

        def second_line(e):
            return None
    values = [v for v in (value(e) for e in edges) if v is not None]
    lo = min(values) if values else 0.0
    hi = max(values) if values else 0.0
    for e in edges:
        src, dst = names.get(e.source), names.get(e.target)
        if src is None or dst is None:
            continue
        pen = _MIN_PEN + (_MAX_PEN - _MIN_PEN) * (e.count / max_count)
        attrs = {"penwidth": f"{pen:.2f}", "label": f"{e.count:,}"}
        v = value(e)
        if v is not None:
            t = 1.0 if hi <= lo else (v - lo) / (hi - lo)
            attrs["color"] = _heat_color(t, kind)
            attrs["fontcolor"] = attrs["color"]
            line = second_line(e)
            if line:
                attrs["label"] = f"{e.count:,}\\n{line}"
        if node_urls:
            attrs["class"] = f"pm-from-{src} pm-to-{dst}"
        g.edge(src, dst, **attrs)
        tips[f"{src}&#45;&gt;{dst}"] = _edge_tip(e, net, currency)
    g._pm_tips = tips  # consumed by handover_svg
    return g


def handover_svg(net: HandoverNetwork, **kwargs) -> str:
    """The network as one inline SVG string with hover text."""
    g = handover_graph(net, **kwargs)
    svg = _dot.pipe(g, "svg").decode("utf-8")
    return _inject_tooltips(svg, getattr(g, "_pm_tips", {}))
