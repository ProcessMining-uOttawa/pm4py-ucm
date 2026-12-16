"""Inline-SVG rendering of UCM models.

SVG is the vector counterpart to :mod:`pm4py_ucm.visualization.ucm.stacked`
(which composites PNGs): it zooms and pans crisply, its text stays
selectable, and it is a fraction of a raster's size. This module is the
single source of truth for turning a :class:`UCM` into one self-contained
SVG string — used by the web app's on-screen viewer, the family grid, and
the interactive HTML reports, so they cannot drift.

A single-map model renders directly through the standard
:mod:`~pm4py_ucm.visualization.ucm.variants.classic` pipeline. A
decomposed (multi-map) model renders each of its maps to SVG and stacks
them into one document — nested ``<svg>`` panels, each with its own
viewport so the graphviz layout is preserved exactly — under centred
title strips with separators, mirroring the PNG composite.

Stubs become navigable: a stub with a single plug-in gets a
``#pm-map-N`` link (a viewer pans to that panel); a DYNAMIC stub with
several plug-ins gets a ``#pm-stub-menu-N`` link plus an inert, hidden
``<g>`` carrying each plug-in's target panel, name and precondition, so a
viewer can offer a picker. ``id_prefix`` namespaces every panel / menu
id, so several models stacked together (a family grid) keep each stub
link inside its own member — a stub can never resolve across members.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape, quoteattr

from ...objects.ucm.obj import UCM
from . import dot as _dot
from . import visualizer as _visualizer
from .variants import classic as _classic

# Chrome for the stacked SVG — mirrors the PNG composite in ``stacked.py``
# (a bold, centred map-name title strip above each panel and a thin
# separator between panels) so the SVG and PNG of a decomposed model read
# the same.
_TITLE_PAD_TOP = 18.0
_TITLE_FONT = 18.0
_TITLE_PAD_BOTTOM = 10.0
_SEP_MARGIN = 12.0
_SEP_THICKNESS = 2.0
_TITLE_COLOR = "#202020"
_SEP_COLOR = "#a0a0a0"


def svg_body(svg: str) -> str:
    """Strip graphviz's XML declaration / DOCTYPE, leaving the ``<svg>``."""
    i = svg.find("<svg")
    return svg[i:] if i >= 0 else svg


def svg_dimensions(svg: str) -> Tuple[float, float]:
    """``(width, height)`` in points from an ``<svg>``'s ``width``/
    ``height`` attributes, falling back to the ``viewBox`` extents."""
    m = re.search(
        r'<svg[^>]*\bwidth="([\d.]+)pt"[^>]*\bheight="([\d.]+)pt"', svg)
    if m:
        return float(m.group(1)), float(m.group(2))
    vb = re.search(r'viewBox="[\d.\-]+ [\d.\-]+ ([\d.]+) ([\d.]+)"', svg)
    if vb:
        return float(vb.group(1)), float(vb.group(2))
    return 100.0, 100.0


def svg_inner(svg: str) -> str:
    """The markup between the outer ``<svg …>`` and ``</svg>``."""
    return svg[svg.index(">", svg.index("<svg")) + 1: svg.rindex("</svg>")]


def stack_svgs(panels: List[Tuple[str, str]], *, id_prefix: str = "",
               wrap_anchor: bool = True) -> str:
    """Stack per-panel SVGs into one document with named title strips and
    separators, matching the PNG composite.

    ``panels`` is ``[(name, svg), …]``. Each panel is nested as an
    ``<svg>`` at an increasing y offset — its own viewport and coordinate
    system, so the graphviz layout inside is preserved exactly — under a
    centred title, with a separator between adjacent panels.

    ``wrap_anchor`` wraps each panel in ``<g id="pm-map-{id_prefix}{i}">``
    so a stub's ``#pm-map-…`` hyperlink lands on it. ``id_prefix``
    namespaces those ids per model, so stacking several models keeps every
    stub link inside its own member. A cell-level outer stack (which is
    not itself a link target) passes ``wrap_anchor=False``.
    """
    title_strip = _TITLE_PAD_TOP + _TITLE_FONT + _TITLE_PAD_BOTTOM
    sep_total = _SEP_MARGIN * 2 + _SEP_THICKNESS

    dims = []
    for name, svg in panels:
        w, h = svg_dimensions(svg)
        dims.append((name, w, h, svg_inner(svg)))

    total_w = max(w for _, w, _, _ in dims)
    total_h = sum(title_strip + h for _, _, h, _ in dims) \
        + sep_total * (len(dims) - 1)

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{total_w:.0f}pt" height="{total_h:.0f}pt" '
        f'viewBox="0 0 {total_w:.2f} {total_h:.2f}">',
        # White backdrop so the chrome (title strips, gaps) matches the
        # PNG rather than showing the page through.
        f'<rect x="0" y="0" width="{total_w:.2f}" height="{total_h:.2f}" '
        f'fill="#ffffff"/>',
    ]
    y = 0.0
    for i, (name, w, h, inner) in enumerate(dims):
        out.append(
            f'<text x="{total_w / 2:.2f}" '
            f'y="{y + _TITLE_PAD_TOP + _TITLE_FONT * 0.8:.2f}" '
            f'text-anchor="middle" font-family="Arial, sans-serif" '
            f'font-weight="bold" font-size="{_TITLE_FONT:.0f}" '
            f'fill="{_TITLE_COLOR}">{escape(name)}</text>'
        )
        y += title_strip
        x_off = (total_w - w) / 2  # centre a narrower panel, like the PNG
        panel = (
            f'<svg x="{x_off:.2f}" y="{y:.2f}" width="{w:.2f}" '
            f'height="{h:.2f}" viewBox="0 0 {w:.2f} {h:.2f}">{inner}</svg>'
        )
        if wrap_anchor:
            out.append(f'<g id="pm-map-{id_prefix}{i}">{panel}</g>')
        else:
            out.append(panel)
        y += h
        if i != len(dims) - 1:
            y += _SEP_MARGIN
            out.append(
                f'<line x1="{_SEP_MARGIN:.2f}" y1="{y:.2f}" '
                f'x2="{total_w - _SEP_MARGIN:.2f}" y2="{y:.2f}" '
                f'stroke="{_SEP_COLOR}" '
                f'stroke-width="{_SEP_THICKNESS:.0f}"/>'
            )
            y += _SEP_THICKNESS + _SEP_MARGIN
    out.append("</svg>")
    return "\n".join(out)


_TITLE_RE = re.compile(r"(<title>)(.*?)(</title>)", re.S)

#: graphviz's own object names, which it writes into every ``<title>``: a node
#: (``n140234…``), an edge (``n140234&#45;&gt;n140235``), a component cluster
#: (``cluster_c140236…``) or the graph itself (``%3``). Each embeds ``id()`` of
#: a Python object — a memory address — and browsers show it on hover. There is
#: nothing to show a reader here, so these are dropped rather than rewritten.
_INTERNAL_TITLE_RE = re.compile(
    r"^(?:n\d+(?:&#45;&gt;n\d+)?|cluster_[A-Za-z]*\d+|%\d+)$")

#: The graph's own ``<title>`` — graphviz writes the graph name
#: (``PM4PyDiscovery``, the URN's) into the ``<g class="graph">`` wrapper,
#: and a browser shows it for every element that has no title of its own.
#: It says nothing a reader wants, so it is dropped too.
_GRAPH_TITLE_RE = re.compile(
    r'(<g\s+id="[^"]*"\s+class="graph"[^>]*>\s*)<title>[^<]*</title>', re.S)

#: graphviz gives a linked node's ``<a>`` wrapper an ``xlink:title`` (its
#: ``tooltip``, else its label), which browsers show *instead of* the
#: element's ``<title>`` — so a stub had two hovers in the app and only the
#: navigation one in a downloaded SVG. The navigation text is folded into
#: the element's own hover text and the wrapper's title dropped.
_LINK_TITLE_RE = re.compile(r'\s+xlink:title="[^"]*"')


def _perf_metadata(element) -> Dict[str, str]:
    """``{metric: formatted value}`` from the element's ``perf_<metric>``
    metadata (the overlay writes one entry per available metric)."""
    out: Dict[str, str] = {}
    for md in getattr(element, "metadata", None) or []:
        name = getattr(md, "name", "") or ""
        if name.startswith("perf_") and not name.startswith("perf_branch"):
            out[name[5:]] = md.value
    return out


def _edge_perf_metadata(c) -> Dict[str, str]:
    """The arc's ``perf_branch<i>_<metric>`` entries, kept on its source
    node (jUCMNav has no metadata on connections)."""
    try:
        branch = c.source.succ_connections.index(c)
    except (ValueError, AttributeError):
        return {}
    prefix = f"perf_branch{branch}_"
    out: Dict[str, str] = {}
    for md in getattr(c.source, "metadata", None) or []:
        name = getattr(md, "name", "") or ""
        if name.startswith(prefix):
            out[name[len(prefix):]] = md.value
    return out


def _aggregates_line(label: str, values: Dict[str, str], keys) -> Optional[str]:
    """``"<label>: mean 2.1h · median 1.5h · P90 4.0h · total 12.3d"`` from
    the four aggregates named by ``keys`` (``(word, metric)`` pairs), or
    ``None`` when none is present."""
    parts = [f"{word} {values[metric]}" for word, metric in keys
             if values.get(metric)]
    return f"{label}: " + " · ".join(parts) if parts else None


def _cost_label(currency: str = "") -> str:
    """``"cost (CAD)"`` with a currency label, else ``"cost"``."""
    return f"cost ({currency})" if currency else "cost"


def _node_hover(node, currency: str = "") -> Optional[str]:
    """Compact multi-line hover text for a RespRef / Stub carrying the
    overlay: the name; executions and repeats; the four time aggregates
    (service time, or sojourn time on a log without start timestamps);
    the four cost aggregates when the log has costs."""
    v = _perf_metadata(node)
    if not v:
        return None
    rd = getattr(node, "resp_def", None)
    name = (rd.name if rd is not None and bool(getattr(rd, "name", "")) else
            getattr(node, "name", "") or "")
    lines = [name] if name else []
    counts = []
    if v.get("frequency"):
        counts.append(f"{int(float(v['frequency'])):,} executions")
    if v.get("repeat_frequency") and float(v["repeat_frequency"]) > 0:
        counts.append(f"{int(float(v['repeat_frequency'])):,} repeats (rework)")
    if v.get("case_coverage"):
        counts.append(f"in {int(float(v['case_coverage'])):,} cases")
    if counts:
        lines.append(" · ".join(counts))
    time = _aggregates_line("service time", v, (
        ("mean", "mean_time"), ("median", "median_time"),
        ("P90", "p90_time"), ("total", "total_time")))
    if time is None:
        time = _aggregates_line("sojourn time", v, (
            ("mean", "sojourn_mean_time"), ("median", "sojourn_median_time"),
            ("P90", "sojourn_p90_time"), ("total", "sojourn_total_time")))
    if time:
        lines.append(time)
    cost = _aggregates_line(_cost_label(currency), v, (
        ("mean", "cost_mean"), ("median", "cost_median"),
        ("P90", "cost_p90"), ("total", "cost_total")))
    if cost:
        lines.append(cost)
    if v.get("performer"):
        who = f"performer: {v['performer']}"
        if v.get("other_performers"):
            who += f" · {v['other_performers']}"
        lines.append(who)
    return "\n".join(lines) if lines else None


def _component_hover(cr, currency: str = "") -> Optional[str]:
    """Hover text for a component rectangle that stands for a performer:
    its name, its events and cases, the activities it owns on the map
    and the ones it performs elsewhere, its cost."""
    v = _perf_metadata(cr)
    if not v:
        return None
    name = cr.cont_def.name if getattr(cr, "cont_def", None) else cr.name
    lines = [name] if name else []
    if v.get("events"):
        lines.append(f"events: {v['events']}")
    if v.get("cases"):
        lines.append(f"cases: {v['cases']}")
    if v.get("activities"):
        lines.append(f"activities: {v['activities']}")
    if v.get("cost"):
        lines.append(f"{_cost_label(currency)}: {v['cost']}")
    return "\n".join(lines) if len(lines) > 1 else None


def _static_plugin(stub):
    """The one plug-in map of a static single-binding stub, else None."""
    if getattr(stub, "dynamic", False) or len(getattr(stub, "bindings", [])) != 1:
        return None
    return stub.bindings[0].plugin


def _plugin_resp_refs(ucm_map, seen=None) -> list:
    """The RespRefs a plug-in map reaches, following static stubs."""
    seen = seen if seen is not None else set()
    if id(ucm_map) in seen:
        return []
    seen.add(id(ucm_map))
    out = []
    for n in getattr(ucm_map, "nodes", []):
        if isinstance(n, UCM.RespRef) and n.resp_def is not None:
            out.append(n)
        elif isinstance(n, UCM.Stub):
            inner = _static_plugin(n)
            if inner is not None:
                out.extend(_plugin_resp_refs(inner, seen))
    return out


def _entry_count(ucm_map, seen=None) -> Optional[int]:
    """How many cases enter a plug-in map: walked from its start points,
    through routing nodes, to the first element the overlay counted —
    an activity's traversals (or executions), a fork's outgoing arcs
    summed, a nested static stub's own plug-in. ``None`` when nothing
    counted is reached."""
    seen = seen if seen is not None else set()
    if id(ucm_map) in seen:
        return None
    seen.add(id(ucm_map))
    total = None
    for sp in getattr(ucm_map, "nodes", []):
        if not isinstance(sp, UCM.StartPoint):
            continue
        node = sp
        hops = 0
        value = None
        while node is not None and hops < 50:
            hops += 1
            succ = list(getattr(node, "succ_connections", []) or [])
            if isinstance(node, UCM.RespRef):
                v = _perf_metadata(node)
                value = _classic._parse_perf_value(
                    v.get("traversal_frequency") or v.get("frequency"))
                break
            if isinstance(node, UCM.Stub):
                inner = _static_plugin(node)
                value = _entry_count(inner, seen) if inner is not None else None
                break
            if len(succ) > 1:
                # An OR-fork's branches add up to the cases reaching it;
                # an AND-fork's every branch carries them all.
                vals = []
                for c in succ:
                    ev = _edge_perf_metadata(c)
                    pv = _classic._parse_perf_value(
                        ev.get("traversal_frequency") or ev.get("frequency"))
                    if pv is not None:
                        vals.append(pv)
                if vals:
                    value = max(vals) if isinstance(node, UCM.AndFork) else sum(vals)
                else:
                    value = None
                break
            if not succ:
                break
            node = succ[0].target
        if value is not None:
            total = (total or 0) + value
    return int(round(total)) if total is not None else None


def _stub_hover(stub, currency: str = "") -> Optional[str]:
    """Hover text for a stub: a static one as a sub-process (the
    activities inside, the cases entering, the service — else sojourn —
    time and the cost inside, as totals and per entering case); a
    dynamic one as its plug-ins and how the cases split between them."""
    from ...algo.performance import _format_duration
    from ...algo.cost import format_cost

    bindings = list(getattr(stub, "bindings", []) or [])
    if not bindings:
        return None
    name = getattr(stub, "name", "") or ""
    if getattr(stub, "dynamic", False) or len(bindings) > 1:
        counts = []
        for b in bindings:
            plugin = getattr(b, "plugin", None)
            if plugin is None:
                continue
            counts.append((plugin.name or "plug-in", _entry_count(plugin)))
        if not counts:
            return None
        lines = [name] if name else []
        lines.append(f"dynamic stub: {len(counts)} plug-ins")
        known = [(n, c) for n, c in counts if c is not None]
        total = sum(c for _, c in known)
        if known and total:
            lines.append("cases: " + " · ".join(
                f"{n} {c / total * 100:.0f}% ({c:,})"
                for n, c in sorted(known, key=lambda nc: -nc[1])))
        else:
            lines.append("plug-ins: " + " · ".join(n for n, _ in counts))
        return "\n".join(lines)
    plugin = bindings[0].plugin
    refs = _plugin_resp_refs(plugin)
    if not refs:
        return None
    lines = [name] if name else []
    lines.append(f"sub-process: {len(refs)} activit{'y' if len(refs) == 1 else 'ies'}")
    entering = _entry_count(plugin)
    if entering is not None:
        lines.append(f"cases entering: {entering:,}")

    def total_of(key):
        vals = [_classic._parse_perf_value(_perf_metadata(r).get(key)) for r in refs]
        vals = [x for x in vals if x is not None]
        return sum(vals) if vals else None

    time_total, label = total_of("total_time"), "service time inside"
    key = "total_time"
    if time_total is None:
        time_total, label = total_of("sojourn_total_time"), "sojourn time inside"
        key = "sojourn_total_time"
    # Times measured on a business calendar say so ("work-h", #175).
    working = any(str(_perf_metadata(r).get(key) or "").endswith("work-h")
                  for r in refs)
    if time_total is not None:
        text = f"{label}: total {_format_duration(time_total, working)}"
        if entering:
            text += (f" · per case "
                     f"{_format_duration(time_total / entering, working)}")
        lines.append(text)
    cost_total = total_of("cost_total")
    if cost_total is not None:
        text = f"{_cost_label(currency)} inside: total {format_cost(cost_total)}"
        if entering:
            text += f" · per case {format_cost(cost_total / entering)}"
        lines.append(text)
    return "\n".join(lines)


def _edge_hover(c) -> Optional[str]:
    """Hover text for an arc: traversals (or directly-follows frequency)
    with the branch's share when it has one, then the four waiting-time
    aggregates."""
    v = _edge_perf_metadata(c)
    if not v:
        return None
    lines = []
    if v.get("traversal_frequency"):
        head = f"{int(float(v['traversal_frequency'])):,} traversals"
        if v.get("traversal_percentage"):
            head += f" ({v['traversal_percentage']})"
        lines.append(head)
    elif v.get("frequency"):
        head = f"{int(float(v['frequency'])):,} times directly followed"
        if v.get("percentage"):
            head += f" ({v['percentage']} of the fork)"
        lines.append(head)
    wait = _aggregates_line("waiting time", v, (
        ("mean", "mean_time"), ("median", "median_time"),
        ("P90", "p90_time"), ("total", "total_time")))
    if wait:
        lines.append(wait)
        if v.get("mean_time") and not v.get("median_time"):
            # Several activity pairs share this arc: their means and
            # totals combine, their medians and percentiles do not.
            lines.append("(several activity pairs on this arc: median and "
                         "P90 do not combine)")
    elif lines:
        src = getattr(c, "source", None)
        if isinstance(src, UCM.StartPoint) or _only_routing_before(src):
            lines.append("waiting time: none — the path starts here, "
                         "nothing precedes this arc")
        else:
            lines.append("waiting time: not measured on this arc (no "
                         "unambiguous activity pair: it crosses a stub, a "
                         "fork or a join)")
    return "\n".join(lines) if lines else None


def _only_routing_before(node, hops: int = 20) -> bool:
    """True when walking back from ``node`` through routing nodes and
    forks reaches a start point without meeting an activity or a stub —
    i.e. nothing precedes it that a waiting time could be measured from."""
    seen = set()
    while node is not None and hops > 0 and id(node) not in seen:
        seen.add(id(node))
        hops -= 1
        if isinstance(node, UCM.StartPoint):
            return True
        if isinstance(node, (UCM.RespRef, UCM.Stub)):
            return False
        preds = list(getattr(node, "pred_connections", []) or [])
        if len(preds) != 1:
            return False
        node = preds[0].source
    return False


def _fork_hover(node) -> Optional[str]:
    """Hover text for an OR-/AND-fork: how its branches split (from the
    arcs' traversals, else their directly-follows counts)."""
    succ = list(getattr(node, "succ_connections", []) or [])
    if len(succ) < 2:
        return None
    counts = []
    for c in succ:
        ev = _edge_perf_metadata(c)
        n = _classic._parse_perf_value(
            ev.get("traversal_frequency") or ev.get("frequency"))
        counts.append(n)
    if all(n is None for n in counts):
        return None
    kind = "OR-fork" if isinstance(node, UCM.OrFork) else (
        "AND-fork" if isinstance(node, UCM.AndFork) else "fork")
    # The converter names forks after their type ("OrFork"); only a name
    # a user gave is worth a line of its own.
    name = getattr(node, "name", "") or ""
    lines = [kind]
    if name and name.lower().replace("-", "") != kind.lower().replace("-", ""):
        lines.insert(0, name)
    known = [n for n in counts if n is not None]
    total = sum(known)
    parts = []
    for i, n in enumerate(counts):
        if n is None:
            parts.append(f"branch {i + 1}: —")
        elif kind == "OR-fork" and total:
            parts.append(f"branch {i + 1}: {int(n):,} ({n / total * 100:.0f}%)")
        else:
            parts.append(f"branch {i + 1}: {int(n):,}")
    lines.append(f"{len(succ)} branches · " + " · ".join(parts))
    if kind == "AND-fork":
        lines.append("every case takes every branch")
    return "\n".join(lines)


def perf_tooltips(ucm: "UCM", currency: str = "") -> Dict[int, str]:
    """Hover text per element, keyed by ``id(element)``, from the
    performance overlay's metadata; empty for a model without it.
    ``currency`` labels the cost lines (``cost (CAD):``)."""
    out: Dict[int, str] = {}
    for m in ucm.maps:
        for node in getattr(m, "nodes", []):
            if isinstance(node, UCM.Stub):
                text = _stub_hover(node, currency)
            elif isinstance(node, (UCM.OrFork, UCM.AndFork)):
                text = _fork_hover(node)
            else:
                text = _node_hover(node, currency)
            if text:
                out[id(node)] = text
        for c in getattr(m, "connections", []):
            text = _edge_hover(c)
            if text:
                out[id(c)] = text
        for cr in getattr(m, "cont_refs", []):
            text = _component_hover(cr, currency)
            if text:
                out[id(cr)] = text
    return out


def _tooltip_names(ucm: "UCM", by_element_id: Dict[int, str]) -> Dict[str, str]:
    """Re-key hover text from ``id(element)`` to the graphviz object name.

    The classic renderer names a node ``n<id(node)>`` and an edge
    ``n<id(source)>&#45;&gt;n<id(target)>``, and graphviz writes that name
    into the SVG's ``<title>``. Matching on it is how a tooltip finds its
    element after rendering.
    """
    out: Dict[str, str] = {}
    for m in ucm.maps:
        for node in getattr(m, "nodes", []):
            text = by_element_id.get(id(node))
            if text:
                out[f"n{id(node)}"] = text
        for c in getattr(m, "connections", []):
            text = by_element_id.get(id(c))
            if text:
                out[f"n{id(c.source)}&#45;&gt;n{id(c.target)}"] = text
        for cr in getattr(m, "cont_refs", []):
            text = by_element_id.get(id(cr))
            if text:
                out[f"cluster_c{id(cr)}"] = text
    return out


def _inject_tooltips(svg: str, tips: Dict[str, str]) -> str:
    """Replace graphviz's ``<title>`` text with the caller's hover text.

    graphviz only honours its own ``tooltip`` attribute when the element
    also carries a ``URL`` — it becomes the generated anchor's
    ``xlink:title`` — so an element without a link gets no hover text that
    way. What it *does* always emit is a ``<title>`` holding the internal
    object name, which browsers show on hover: unhelpful at best, since
    that name embeds a memory address. Rewriting it is both how the
    tooltip arrives and a small improvement on what was there.

    A title with an entry in ``tips`` becomes that text. A title still holding
    one of graphviz's internal names is **dropped**: it is an address, it says
    nothing to a reader, and leaving it means every diagram — not just a
    coverage-painted one — shows an address on hover and bakes one into every
    exported dashboard and report. Anything else is left exactly as graphviz
    wrote it.

    This runs even when ``tips`` is empty, which is the plain Model-view
    render: dropping the addresses is worth doing on its own.
    """

    def repl(mo):
        text = tips.get(mo.group(2))
        if text is not None:
            return f"{mo.group(1)}{escape(text)}{mo.group(3)}"
        if _INTERNAL_TITLE_RE.match(mo.group(2).strip()):
            return ""
        return mo.group(0)

    svg = _GRAPH_TITLE_RE.sub(r"\1", svg)
    svg = _LINK_TITLE_RE.sub("", svg)
    return _TITLE_RE.sub(repl, svg)


def _stub_cond_text(cond) -> str:
    """A dynamic-stub binding's guard, as short display text: the logical
    expression unless it is the default ``true``, else the label."""
    if cond is None:
        return ""
    expr = (getattr(cond, "expression", "") or "").strip()
    if expr and expr.lower() != "true":
        return expr
    return (getattr(cond, "label", "") or "").strip()


def _inject_stub_menus(svg: str, menus: List[Any]) -> str:
    """Embed dynamic-stub picker data as an inert, hidden ``<g>`` inside
    the SVG so the artifact stays self-contained.

    ``menus`` is ``[(menu_id, stub_name, [(target_href, label, cond)]), …]``.
    Each becomes ``<g id="{menu_id}" class="pm-stub-menu">`` with one
    ``<g class="pm-binding" data-target=… data-label=… data-cond=…>`` per
    plug-in. A viewer reads these on a stub click to build the picker; a
    standalone SVG just carries hidden metadata (dynamic stubs cannot pick
    without a viewer's JS). ``quoteattr`` escapes so a stray quote or
    ``<`` in a name or guard cannot break the markup.
    """
    if not menus:
        return svg
    parts = ['<g class="pm-stub-menus" style="display:none">']
    for menu_id, stub_name, entries in menus:
        parts.append(f'<g id="{menu_id}" class="pm-stub-menu" '
                     f'data-stub={quoteattr(stub_name)}>')
        for href, label, cond in entries:
            parts.append(
                f'<g class="pm-binding" data-target={quoteattr(href)} '
                f'data-label={quoteattr(label)} '
                f'data-cond={quoteattr(cond)}></g>')
        parts.append('</g>')
    parts.append('</g>')
    markup = "".join(parts)
    idx = svg.rindex("</svg>")
    return svg[:idx] + markup + svg[idx:]


#: The colour of a highlighted hand-over (#350): a dark orange, 5:1 on
#: white, apart from the components' pastels and the heat-map's ramps.
HIGHLIGHT_COLOR = "#b34700"
#: The class the classic renderer puts on a highlighted element, and the
#: one on the SVG that turns the dimming on.
HIGHLIGHT_ON = "pm-ho-on"
HIGHLIGHT_SVG = "pm-ho"
#: What the SVG carries when a highlight is on: the rest is dimmed, the
#: components' boxes a little less. A style sheet in the file, so a
#: downloaded SVG shows what the viewer showed.
_HIGHLIGHT_CSS = (
    f"<style>svg.{HIGHLIGHT_SVG} g.node:not(.{HIGHLIGHT_ON}),"
    f"svg.{HIGHLIGHT_SVG} g.edge:not(.{HIGHLIGHT_ON}){{opacity:.22}}"
    f"svg.{HIGHLIGHT_SVG} g.cluster{{opacity:.6}}</style>")


def highlight_render(ucm: "UCM", pairs, title: str = "",
                     color: str = HIGHLIGHT_COLOR) -> Dict[str, Any]:
    """What the renderer needs to show where ``pairs`` run on ``ucm``:
    ``colors`` and ``tooltips`` (as for a scenario coverage), ``classes``
    (the elements kept in view) and ``xlabels`` (the counts on the arcs),
    each keyed by ``id(element)``, and ``where``, the
    :class:`~pm4py_ucm.algo.performance.PairsOnModel` they come from."""
    from ...algo.performance import pairs_on_model

    where = pairs_on_model(ucm, pairs)
    colors: Dict[int, str] = {}
    tips: Dict[int, str] = {}
    classes: Dict[int, str] = {}
    head = f"{title}\n" if title else ""
    for eid in where.nodes:
        classes[eid] = HIGHLIGHT_ON
    for eid in where.activities:
        colors[eid] = color
    for eid, n in where.arcs.items():
        classes[eid] = HIGHLIGHT_ON
        colors[eid] = color
        tips[eid] = f"{head}{n:,} hand-off{'s' if n != 1 else ''} on this arc"
    xlabels = {eid: f"{where.arcs[eid]:,}" for eid in where.labelled}
    return {"colors": colors, "tooltips": tips, "classes": classes,
            "xlabels": xlabels, "where": where}


def _dim_the_rest(svg: str, hl) -> str:
    """Turn the dimming on: the class on the outer ``<svg>`` and the style
    sheet just inside it. Unchanged without a highlight."""
    if not hl:
        return svg
    i = svg.index("<svg") + len("<svg")
    j = svg.index(">", i) + 1
    return (svg[:i] + f' class="{HIGHLIGHT_SVG}"' + svg[i:j] + _HIGHLIGHT_CSS
            + svg[j:])


def model_to_svg(ucm: "UCM", style: str = "ucm", *,
                 id_prefix: str = "", navigable: bool = True,
                 heatmap: bool = False,
                 node_metric: Optional[str] = None,
                 edge_metric: Optional[str] = None,
                 heatmap_global: bool = False,
                 node_span: Optional[Tuple[float, float]] = None,
                 edge_span: Optional[Tuple[float, float]] = None,
                 coverage: Optional[dict] = None,
                 currency: str = "",
                 heat_palette: str = "standard",
                 highlight_pairs=None,
                 highlight_title: str = "") -> str:
    """One model as a single inline SVG string.

    A single-map model renders directly. A decomposed (multi-map) model
    renders each map to SVG and stacks them; when ``navigable`` (the
    default) each stub / sub-process is hyperlinked to its plug-in:

    * a stub with a single plug-in gets a direct ``#pm-map-…`` link;
    * a DYNAMIC stub with several plug-ins gets a ``#pm-stub-menu-…``
      link plus the hidden picker data (see :func:`_inject_stub_menus`).

    ``id_prefix`` namespaces every panel / menu id, so a member rendered
    inside a family grid only ever links within itself. ``style`` is the
    classic renderer's ``"ucm"`` / ``"bpmn"`` notation.

    ``heat_palette`` picks the heat-map's colours: ``"standard"`` (red for
    times, blue for counts, brown for costs), ``"cvd"`` (one olive-to-navy
    ramp, safe for colour-vision deficiencies and greyscale printing) or
    ``"grey"`` (grey to black). See ``classic.HEAT_PALETTES``.

    ``highlight_pairs`` (``{(activity, activity): count}``, a hand-over's
    :attr:`~pm4py_ucm.HandoverEdge.activity_pairs`, #350) highlights where
    those pairs run: their activities and arcs in one colour, each arc
    that starts a segment labelled with its count, everything else dimmed
    by a style sheet carried in the SVG (see :func:`highlight_render`).
    ``highlight_title`` heads the arcs' hover text. Like the scenario
    coverage, it turns the heat-map off.
    """
    style = (style or "ucm").lower()
    _hl = None
    if highlight_pairs:
        _hl = highlight_render(ucm, highlight_pairs, highlight_title)
        coverage = {
            "colors": {**(coverage or {}).get("colors", {}), **_hl["colors"]},
            "tooltips": {**(coverage or {}).get("tooltips", {}),
                         **_hl["tooltips"]}}
    # Performance heat-map (optional): pass the driving metric + its time-ness
    # to the classic renderer, which colours/thickens per diagram. ``None``
    # when off or no metric, so every existing caller renders unchanged.
    heat_node = ((node_metric, _classic.heat_flag(node_metric, heat_palette))
                 if heatmap and node_metric else None)
    heat_edge = ((edge_metric, _classic.heat_flag(edge_metric, heat_palette))
                 if heatmap and edge_metric else None)
    # ``node_span`` / ``edge_span`` are an optional explicit scale (a
    # family-wide range); ``None`` lets ``heatmap_global`` (or the per-map
    # default) decide. Threaded to every map of a decomposed model so each
    # panel shares the imposed scale.
    # Scenario coverage highlight: ``{"colors": …, "tooltips": …}`` keyed by
    # ``id(element)``, as built by
    # :func:`pm4py_ucm.algo.scenario_coverage.coverage_render` /
    # :func:`~pm4py_ucm.algo.scenario_coverage.comparison_render`. Supplying
    # it turns the heat-map off in the renderer: the two compete for the
    # same colour channel, so only one can be read at a time.
    _cov = {
        "coverage_colors": (coverage or {}).get("colors") or {},
        "coverage_tooltips": (coverage or {}).get("tooltips") or {},
    }
    _heat = {"heatmap_node": heat_node, "heatmap_edge": heat_edge,
             "heatmap_global": bool(heatmap_global),
             "node_span": node_span if heatmap else None,
             "edge_span": edge_span if heatmap else None,
             **_cov}
    if _hl is not None:
        _heat["element_classes"] = _hl["classes"]
        _heat["edge_xlabels"] = _hl["xlabels"]
    # Hover text: the overlay's numbers on every annotated element, under
    # the scenario-coverage line when a highlight is on.
    _by_id = perf_tooltips(ucm, currency)
    for _eid, _cov_text in _cov["coverage_tooltips"].items():
        _by_id[_eid] = (f"{_cov_text}\n{_by_id[_eid]}" if _by_id.get(_eid)
                        else _cov_text)
    if len(ucm.maps) <= 1:
        _tips = _tooltip_names(ucm, _by_id)
        gviz = _visualizer.apply(ucm, parameters={"style": style, **_heat})
        return _dim_the_rest(_inject_tooltips(
            svg_body(_dot.pipe(gviz, "svg").decode("utf-8")), _tips), _hl)

    stub_links: Dict[int, Any] = {}
    menus: List[Any] = []
    if navigable:
        map_index = {id(m): i for i, m in enumerate(ucm.maps)}
        #: plug-in map id → index of the parent map that binds it (via a stub).
        map_parent: Dict[int, int] = {}
        sid = 0
        parent_i: Optional[int]
        for parent_i, m in enumerate(ucm.maps):
            for node in m.nodes:
                if not isinstance(node, UCM.Stub):
                    continue
                entries = []
                for b in node.bindings:
                    pi = map_index.get(id(b.plugin))
                    if pi is None:
                        continue
                    entries.append((
                        f"#pm-map-{id_prefix}{pi}",
                        b.plugin.name or f"Map{pi}",
                        _stub_cond_text(getattr(b, "precondition", None)),
                    ))
                    # Remember the first parent that binds each plug-in, for the
                    # reverse (back-to-parent) link below.
                    map_parent.setdefault(id(b.plugin), parent_i)
                if not entries:
                    continue
                if len(entries) == 1:
                    href, label, _ = entries[0]
                    stub_links[id(node)] = (href, f"Go to sub-map: {label}")
                else:
                    menu_id = f"pm-stub-menu-{id_prefix}{sid}"
                    sid += 1
                    stub_links[id(node)] = (
                        f"#{menu_id}",
                        f"Choose sub-map for {node.name or 'stub'} "
                        f"({len(entries)} plug-ins)",
                    )
                    menus.append((menu_id, node.name or "stub", entries))
        # Reverse navigation: a plug-in map's end point(s) link UP to the
        # parent map's panel (the stub can't be its own back-target). The
        # classic renderer applies the link to any node in ``stub_links``.
        for m in ucm.maps:
            parent_i = map_parent.get(id(m))
            if parent_i is None:
                continue
            parent_name = ucm.maps[parent_i].name or f"Map{parent_i}"
            for node in m.nodes:
                if isinstance(node, UCM.EndPoint):
                    stub_links.setdefault(id(node), (
                        f"#pm-map-{id_prefix}{parent_i}",
                        f"Back to parent map: {parent_name}"))

    # A linked element's navigation line ("click: Go to sub-map: …") is
    # the last line of its one hover box; the link itself carries no title.
    for _eid, (_href, _nav) in list(stub_links.items()):
        if _nav:
            _by_id[_eid] = (f"{_by_id[_eid]}\nclick: {_nav}" if _by_id.get(_eid)
                            else f"click: {_nav}")
        stub_links[_eid] = (_href, None)
    _tips = _tooltip_names(ucm, _by_id)

    panels = []
    for idx, ucm_map in enumerate(ucm.maps):
        gviz = _classic.apply(
            ucm, parameters={"style": style, "map_index": idx,
                             "format": "svg", "stub_links": stub_links,
                             **_heat})
        name = ucm_map.name or f"Map{idx}"
        panels.append((name, svg_body(_dot.pipe(gviz, "svg").decode("utf-8"))))
    return _dim_the_rest(_inject_tooltips(
        _inject_stub_menus(stack_svgs(panels, id_prefix=id_prefix), menus),
        _tips), _hl)
