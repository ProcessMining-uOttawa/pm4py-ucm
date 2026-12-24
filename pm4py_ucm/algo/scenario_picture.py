"""Two scenarios of a model, compared on one picture that stands alone.

:func:`comparison_svg` writes a self-contained SVG for someone who has
neither the model, nor a modelling tool, nor the conversation that led to it:
the question, the cases and durations of both scenarios, the process drawn in
the style of BPMN with the differences marked, and what the picture leaves out.

A decomposed model is drawn map by map. The root map comes first, then the
maps where the scenarios differ, then the others, smaller. Every map has a
number, which the sub-processes that stand for it repeat, so that a printed
page needs no link.

Three rules hold for the marks:

* they are told by words and line patterns as well as by colour, so they
  survive a greyscale printer (the colours are colour-deficiency safe too);
* they come from the complete runs of the two scenarios, never from a
  shortened list;
* they say what a run of the *model* did. The durations are those of the
  cases. The picture says which is which.

The loop counters that make the scenarios executable are left out: see
:func:`~pm4py_ucm.algo.scenario_evidence.is_loop_control`.

The file holds no script, no link and no reference to anything outside it.
Labels of the log are escaped; they can still name someone.
"""
from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

from ..objects.ucm.obj import UCM
from ..visualization.ucm import dot as _dot
from ..visualization.ucm import svg as _svg
from ..visualization.ucm.variants import classic as _classic
from . import scenario_coverage as _coverage
from . import scenario_evidence as _evidence
from .scenario_coverage import COLOR_A, COLOR_B

INK, SOFT, FAINT = "#1f2933", "#55606e", "#8a93a0"
BOTH = "#3d4a5c"
LANE_FILL, LANE_LINE = "#f4f5f7", "#a7afba"
ALERT, ALERT_FILL = "#7a3e00", "#fff4e0"

#: The longest label drawn in full; the picture says when it cuts one.
MAX_LABEL = 80

_FONT = 'font-family="Arial, Helvetica, sans-serif"'
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


# ---- Words ------------------------------------------------------------------

def format_duration(seconds: Optional[float]) -> str:
    """``15.1 days``, ``19.3 hours``, ``4.0 minutes`` or ``12 seconds``."""
    if seconds is None:
        return "not available"
    size = abs(seconds)
    if 0 < size < 0.001:
        return "less than 1 millisecond"
    if 0 < size < 1:
        return f"{seconds * 1000:,.0f} milliseconds"
    for unit, length, least in (("days", 86400.0, 48 * 3600.0),
                                ("hours", 3600.0, 2 * 3600.0),
                                ("minutes", 60.0, 120.0)):
        if size >= least:
            return f"{seconds / length:,.1f} {unit}"
    return f"{seconds:,.0f} seconds"


def _share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f} %" if whole else "no share"


def _plural(n: int, one: str, many: str = "") -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _clean(text: Any) -> str:
    return _CONTROL.sub("", " ".join(str(text or "").split()))


def _clip(text: Any, limit: int = MAX_LABEL) -> str:
    text = _clean(text)
    return text if len(text) <= limit else text[:limit - 1] + "\u2026"


def _names(items: Sequence[Any], other: str, limit: int = 12) -> str:
    """Steps only one scenario performs. An activity that the ``other`` one
    performs at another place is not presented as missing from it."""
    said = ", ".join(
        _clip(s.activity) + (f" (at this place; {other} performs it elsewhere)"
                             if s.elsewhere_in_other else "")
        for s in items[:limit])
    more = len(items) - limit
    return said + (f" and {more} more" if more > 0 else "")


# ---- What is marked ---------------------------------------------------------

@dataclass(frozen=True)
class _Arc:
    """An arc as it is drawn: possibly several of the model, joined over the
    elements that are not."""

    source: Any
    target: Any
    #: ``a``, ``b``, ``both`` or ``neither``.
    who: str


def _drawn(ucm_map: Any, who: Mapping[int, str]) -> Tuple[List[Any], List[_Arc]]:
    """The nodes and arcs of a map without the loops' controls.

    A control is taken out and the path through it closed. With it goes the
    bypass of a loop's guard, unless a run took it, then the junction that
    only the bypass needed, and the bends of the paths."""
    arcs = [_Arc(c.source, c.target, who[id(c)]) for c in ucm_map.connections
            if not (c.source.name == _evidence.LOOP_ENTRY_GUARD
                    and _evidence.is_loop_control(c.source)
                    and c.condition is not None
                    and c.condition.label == "bypass"
                    and who[id(c)] == "neither")]
    nodes = list(ucm_map.nodes)
    kept = []
    for node in nodes:
        into = [a for a in arcs if a.target is node]
        out = [a for a in arcs if a.source is node]
        needless = (_evidence.is_loop_control(node)
                    or isinstance(node, (UCM.EmptyPoint, UCM.DirectionArrow))
                    or (isinstance(node, UCM.OrJoin)
                        and len(node.pred_connections) > 1))
        if (needless and len(into) == 1 and len(out) == 1
                and into[0].source is not node):
            joined = _Arc(into[0].source, out[0].target,
                          into[0].who if into[0].who != "neither"
                          else out[0].who)
            at = arcs.index(into[0])
            arcs[at] = joined
            arcs.remove(out[0])
        else:
            kept.append(node)
    return kept, arcs


def _html(lines: Sequence[Tuple[str, bool]]) -> str:
    """A Graphviz label of plain (``False``) and bold lines, all escaped."""
    out = []
    for text, bold in lines:
        safe = _classic._html_escape(text)
        out.append(f"<B>{safe}</B>" if bold else safe)
    return "<" + "<BR/>".join(out) + ">"


class _Marks:
    """Which scenario runs each element, and how that is drawn."""

    def __init__(self, ucm: UCM, result_a: Any, result_b: Any,
                 comparison: Any, maps: Sequence[Any]) -> None:
        got = _coverage.compare(ucm, result_a, result_b)
        self.who: Dict[int, str] = {}
        for key, element in _coverage.model_elements(ucm).items():
            self.who[id(element)] = (
                "a" if key in got.a_only else "b" if key in got.b_only
                else "both" if key in got.both else "neither")
        self.repeated = {s.element_id: s for s in comparison.repeated}
        self.elsewhere = {s.element_id for s in
                          [*comparison.a_only, *comparison.b_only]
                          if s.elsewhere_in_other}
        #: A run that met a problem may have missed what the other did.
        self.unsure = {"a": bool(result_b.problems),
                       "b": bool(result_a.problems)}
        #: And its repetitions are then a minimum.
        self.least = {"a": self.unsure["b"], "b": self.unsure["a"]}
        self.ucm, self.maps = ucm, maps
        self.cut = False

    def _line(self, who: str) -> Dict[str, str]:
        return {
            "a": {"color": COLOR_A, "penwidth": "3.4", "style": "solid"},
            "b": {"color": COLOR_B, "penwidth": "3.4", "style": "dashed"},
            "both": {"color": BOTH, "penwidth": "1.6", "style": "solid"},
            "neither": {"color": FAINT, "penwidth": "1", "style": "dotted"},
        }[who]

    def arc(self, arc: _Arc) -> Dict[str, str]:
        return self._line(arc.who)

    def node(self, node: Any) -> Dict[str, str]:
        who = self.who[id(node)]
        line = self._line(who)
        tint = {"a": _classic._tint(COLOR_A), "b": _classic._tint(COLOR_B),
                "both": "#ffffff", "neither": "#ffffff"}[who]
        ink = SOFT if who == "neither" else INK
        if isinstance(node, (UCM.StartPoint, UCM.EndPoint)):
            return {"color": line["color"], "fillcolor": "white"}
        if not isinstance(node, (UCM.RespRef, UCM.Stub)):
            return {"color": line["color"], "fillcolor": tint,
                    "fontcolor": ink, "penwidth": line["penwidth"]}
        name = (node.resp_def.name if isinstance(node, UCM.RespRef)
                and node.resp_def is not None else node.name)
        self.cut |= len(_clean(name)) > MAX_LABEL
        lines = [(part, False) for part in
                 _classic.wrap_name(_clip(name) or "step").split("\n")]
        note = self._note(node, who)
        lines += [(part, True) for part in note]
        # Graphviz keeps the box's own style: rounded, then the pattern.
        pattern = {"b": ",dashed", "neither": ",dotted"}.get(who, "")
        return {"label": _html(lines), "fillcolor": tint, "fontcolor": ink,
                "color": line["color"], "penwidth": line["penwidth"],
                "style": "rounded,filled" + pattern}

    def visits(self, step: Any) -> str:
        return ", ".join(
            f"{letter} \u00d7{n}" + (" or more" if self.least[who] else "")
            for letter, who, n in (("A", "a", step.visits_a),
                                   ("B", "b", step.visits_b)))

    def _note(self, node: Any, who: str) -> List[str]:
        """The words under a box's name."""
        note = []
        if who in ("a", "b"):
            doubt = "?" if self.unsure[who] else ""
            here = (", at this place" if isinstance(node, UCM.RespRef)
                    and node.id in self.elsewhere else "")
            note.append(f"only {who.upper()}{doubt}{here}")
        if isinstance(node, UCM.Stub):
            inside = _evidence.child_maps(self.ucm, node)
            if inside:
                numbers = ", ".join(str(i + 1) for i in inside)
                note.append(f"[+] map{'s' if len(inside) > 1 else ''} "
                            f"{numbers}")
                n = sum(self.maps[i].steps + self.maps[i].inside
                        for i in inside)
                if n:
                    note.append(_plural(n, "difference") + " inside")
                elif any(self.maps[i].routing_only for i in inside):
                    note.append("paths differ inside")
        elif who == "both" and node.id in self.repeated:
            step = self.repeated[node.id]
            note.append(self.visits(step))
        return note


def _panel(ucm_map: Any, marks: _Marks) -> Tuple[float, float, str]:
    """One map as ``(width, height, markup)``."""
    nodes, arcs = _drawn(ucm_map, marks.who)
    attrs: Dict[int, Dict[str, str]] = {id(n): marks.node(n) for n in nodes}
    drawn = []
    for arc in arcs:
        line = SimpleNamespace(source=arc.source, target=arc.target, name="",
                               condition=None, metadata={})
        attrs[id(line)] = {**marks.arc(arc), "label": "", "arrowsize": "0.9"}
        drawn.append(line)
    for ref in ucm_map.cont_refs:
        name = ref.cont_def.name or ref.name or "Role"
        marks.cut |= len(_clean(name)) > MAX_LABEL
        attrs[id(ref)] = {"label": _html([(_clip(name), True)]),
                          "bgcolor": LANE_FILL, "color": LANE_LINE,
                          "fontcolor": SOFT, "fontsize": "12"}
    picture: Any = SimpleNamespace(name="comparison", maps=[SimpleNamespace(
        name="", nodes=nodes, connections=drawn, cont_refs=ucm_map.cont_refs)])
    graph = _classic.apply(picture, parameters={
        "style": "bpmn", "format": "svg", "font_size": 12,
        "element_attrs": attrs})
    graph.graph_attr.update(ranksep="0.42", nodesep="0.32")
    made = _svg.svg_body(_dot.pipe(graph, "svg").decode("utf-8"))
    # Graphviz writes its own names, which are memory addresses, as titles,
    # comments and ids. None is of use here, and each would differ per run.
    made = re.sub(r"<title>.*?</title>|<!--.*?-->", "", made, flags=re.S)
    made = re.sub(r'(<g) id="[^"]*"', r"\1", made)
    width, height = _svg.svg_dimensions(made)
    return width, height, _svg.svg_inner(made)


# ---- The page ---------------------------------------------------------------

class _Page:
    """Markup from top to bottom, on a page of a fixed width."""

    def __init__(self, width: float) -> None:
        self.width, self.y, self.margin = width, 0.0, 32.0
        self.out: List[str] = []

    @property
    def inner(self) -> float:
        return self.width - 2 * self.margin

    def text(self, x: float, y: float, text: str, size: float = 15,
             colour: str = INK, bold: bool = False, anchor: str = "") -> None:
        weight = ' font-weight="bold"' if bold else ""
        place = f' text-anchor="{anchor}"' if anchor else ""
        self.out.append(f'<text x="{x:.1f}" y="{y:.1f}" {_FONT} '
                        f'font-size="{size:g}" fill="{colour}"{weight}{place}>'
                        f"{escape(_clean(text))}</text>")

    def paragraph(self, text: str, size: float = 15, colour: str = INK,
                  bold: bool = False, x: Optional[float] = None,
                  width: Optional[float] = None) -> None:
        """Wrapped on an estimate of the letters' width, on the safe side."""
        x = self.margin if x is None else x
        room = (self.width - self.margin - x) if width is None else width
        letters = max(12, int(room / (size * (0.57 if bold else 0.53))))
        for line in textwrap.wrap(_clean(text), letters) or [""]:
            self.y += size * 1.42
            self.text(x, self.y, line, size, colour, bold)

    def heading(self, text: str) -> None:
        self.y += 30
        self.text(self.margin, self.y, text, 18, INK, True)
        self.y += 4

    def box(self, x: float, y: float, w: float, h: float, fill: str,
            line: str, stroke: float = 1, dash: str = "") -> None:
        pattern = f' stroke-dasharray="{dash}"' if dash else ""
        self.out.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="6" fill="{fill}" stroke="{line}" '
            f'stroke-width="{stroke:g}"{pattern}/>')

    def panel(self, x: float, y: float, scale: float,
              panel: Tuple[float, float, str]) -> None:
        w, h, inner = panel
        self.out.append(
            f'<svg x="{x:.1f}" y="{y:.1f}" width="{w * scale:.1f}" '
            f'height="{h * scale:.1f}" viewBox="0 0 {w:.2f} {h:.2f}">'
            f"{inner}</svg>")


def _side(page: _Page, x: float, width: float, letter: str, name: str,
          summary: Any, rank: int, of: int, eligible: int) -> None:
    colour = COLOR_A if letter == "A" else COLOR_B
    page.box(x, page.y, width, 112, "#ffffff", colour, 2.4,
             "" if letter == "A" else "9 5")
    page.out.append(f'<circle cx="{x + 28:.1f}" cy="{page.y + 30:.1f}" r="16" '
                    f'fill="{_classic._tint(colour)}" stroke="{colour}" '
                    'stroke-width="2"/>')
    page.text(x + 28, page.y + 36, letter, 17, INK, True, "middle")
    page.text(x + 54, page.y + 36, _clip(name, 48), 17, INK, True)
    median = format_duration(summary.median_s)
    page.text(x + 54, page.y + 60,
              f"{_plural(summary.cases, 'case')}, "
              f"{_share(summary.cases, eligible)} of the log "
              f"(route {rank} of {of} by number of cases)")
    page.text(x + 54, page.y + 82, f"Median duration: {median}", 15, INK, True)
    weak = (f" ({summary.weakness}: weak evidence)"
            if summary.measured and summary.weakness else "")
    page.text(x + 54, page.y + 102,
              f"over {_plural(summary.measured, 'case')} with times{weak}",
              13, SOFT)


def _verdict(delta: Optional[float]) -> str:
    if delta is None:
        return ("The durations cannot be compared: at least one scenario has "
                "no case with times.")
    if delta == 0:
        return "The medians are equal."
    longer, other = ("B", "A") if delta > 0 else ("A", "B")
    days = (f" ({abs(delta) / 86400:.1f} days)"
            if 86400 <= abs(delta) < 48 * 3600 else "")
    return (f"{longer} took longer: its median is "
            f"{format_duration(abs(delta))}{days} above that of {other}.")


def _legend(page: _Page) -> None:
    entries = [("A", COLOR_A, 3.4, "", "only scenario A"),
               ("B", COLOR_B, 3.4, "9 5", "only scenario B"),
               ("", BOTH, 1.6, "", "both scenarios"),
               ("", FAINT, 1.2, "2 3", "neither of the two")]
    page.y += 14
    x = page.margin
    for letter, colour, stroke, dash, words in entries:
        fill = _classic._tint(colour) if letter else "#ffffff"
        page.box(x, page.y, 42, 22, fill, colour, stroke, dash)
        if letter:
            page.text(x + 21, page.y + 16, letter, 13, INK, True, "middle")
        page.text(x + 52, page.y + 16, words, 14)
        x += 230
    page.y += 26
    page.paragraph("A \u00d73, B \u00d71: a step both perform, repeated a different "
                   "number of times when the scenarios are run on the model. "
                   "X: one way or the other. +: at the same time. "
                   "[+] map 2: details on the map of that number.", 13, SOFT)


def _map_title(m: Any) -> str:
    title = "Main process" if m.index == 0 else _clip(m.name)
    return f"Map {m.index + 1}. {title}"


def _map_says(m: Any, marks: _Marks) -> List[str]:
    """The differences of a map, in words."""
    parts = []
    for letter, other, items in (("A", "B", m.a_only), ("B", "A", m.b_only)):
        if items:
            doubt = (" (uncertain, see the warning)"
                     if marks.unsure[letter.lower()] else "")
            parts.append(f"Only in {letter}{doubt}: {_names(items, other)}.")
    if m.repeated:
        parts.append("Repeated differently: " + ", ".join(
            f"{_clip(s.activity)} ({marks.visits(s)})"
            for s in m.repeated[:12])
            + (f" and {len(m.repeated) - 12} more" if len(m.repeated) > 12
               else "") + ".")
    if m.routing_only:
        parts.append("The paths differ, but no step does.")
    if m.inside:
        more = "more " if m.differs else ""
        parts.append(f"{m.inside:,} {more}"
                     f"{'difference' if m.inside == 1 else 'differences'} "
                     "inside its sub-processes.")
    return parts


def _cases(page: _Page, pair: int, assigned: int, unassigned: int,
           undetermined: int) -> None:
    eligible = assigned + unassigned
    parts = [(pair, "in the two scenarios compared", BOTH),
             (assigned - pair, "in other scenarios", "#aeb7c2"),
             (unassigned, "in no scenario", "#ffffff")]
    page.y += 12
    x = page.margin
    for n, _words, fill in parts:
        w = page.inner * n / eligible if eligible else 0
        if w:
            page.out.append(
                f'<rect x="{x:.1f}" y="{page.y:.1f}" width="{w:.1f}" '
                f'height="16" fill="{fill}" stroke="{BOTH}"/>')
        x += w
    page.y += 20
    for n, words, fill in parts:
        page.y += 22
        page.out.append(f'<rect x="{page.margin:.1f}" y="{page.y - 12:.1f}" '
                        f'width="13" height="13" fill="{fill}" '
                        f'stroke="{BOTH}"/>')
        extra = (f". Of these, {undetermined:,} could not be judged"
                 if words == "in no scenario" and undetermined else "")
        page.text(page.margin + 22, page.y,
                  f"{n:,} cases {words} ({_share(n, eligible)}){extra}", 14)


def comparison_svg(ucm: UCM, result_a: Any, result_b: Any,
                   durations: Mapping[str, Any], assignment: Any, *,
                   max_loop_iterations: Optional[int] = None,
                   reference: str = "") -> str:
    """The comparison of two scenarios as one self-contained SVG page.

    ``result_a`` and ``result_b`` are results of
    :func:`pm4py_ucm.traverse_all` on ``ucm``, ``durations`` comes from
    :func:`~pm4py_ucm.algo.scenario_evidence.scenario_durations` (all the
    scenarios, most frequent first) and ``assignment`` from
    :func:`~pm4py_ucm.algo.scenario_evidence.case_assignment`.
    ``max_loop_iterations`` is the limit the scenarios were made with, to be
    stated. ``reference`` is printed as given: something that names no one.

    Nothing is mined or run again. Needs the Graphviz ``dot`` program;
    raises ``graphviz.ExecutableNotFound`` without it, and ``ValueError`` if
    the two are the same scenario.
    """
    if result_a.scenario == result_b.scenario:
        raise ValueError("Choose two different scenarios.")
    cmp = _evidence.compare_scenarios(ucm, result_a, result_b, durations)
    maps = _evidence.differences_by_map(ucm, cmp, result_a, result_b)
    marks = _Marks(ucm, result_a, result_b, cmp, maps)
    panels = [_panel(m, marks) for m in ucm.maps]
    shown = [m for m in maps if m.index == 0 or m.differs]
    rest = [m for m in maps if m not in shown]
    # Wide enough that the maps that matter keep half their size; the text
    # is laid out for the page, so it stays in proportion.
    widest = max(panels[m.index][0] for m in shown)
    page = _Page(max(1200.0, min(widest * 0.6 + 64, 3000.0)))

    title = "How do these two scenarios of the process differ?"
    page.y = 46
    page.text(page.margin, page.y, title, 24, INK, True)
    if reference:
        page.text(page.width - page.margin, page.y,
                  f"Result {_clip(reference, 40)}", 12, SOFT, anchor="end")
    page.y += 20
    order = list(durations)
    half = (page.inner - 24) / 2
    for i, (letter, name, summary) in enumerate((
            ("A", cmp.a, cmp.a_duration), ("B", cmp.b, cmp.b_duration))):
        _side(page, page.margin + i * (half + 24), half, letter, name,
              summary, order.index(name) + 1, len(order), assignment.eligible)
    page.y += 112
    verdict = _verdict(cmp.b_minus_a_s)
    page.y += 10
    page.paragraph(verdict, 18, INK, True)
    page.paragraph("What they do differently is marked below. It is not "
                   "shown to be the reason for the difference in time.",
                   14, SOFT)
    doubts = [f"The run of scenario {letter} on the model was incomplete. "
              f"What is marked \u201conly {other}?\u201d may belong to {letter} too, "
              f"and {letter} may repeat steps more than shown."
              for letter, other, r in (("A", "B", result_a),
                                       ("B", "A", result_b)) if r.problems]
    if doubts:
        page.y += 14
        top, at = page.y, len(page.out)
        page.y += 4
        for doubt in doubts:
            page.paragraph("Warning. " + doubt, 15, ALERT, True,
                           x=page.margin + 14)
        page.y += 12
        page.box(page.margin, top, page.inner, page.y - top, ALERT_FILL,
                 ALERT, 1.5)
        page.out.insert(at, page.out.pop())

    page.heading("Where they differ")
    said: List[str] = []
    for m in shown:
        words = _map_says(m, marks)
        if words or m.index == 0:
            line = f"{_map_title(m)}: " + (" ".join(words)
                                          or "no difference.")
            said.append(line)
            page.paragraph(line, 15)
    _legend(page)

    for m in shown:
        panel = panels[m.index]
        scale = min(1.0, page.inner / panel[0])
        page.y += 34
        page.text(page.margin, page.y, _map_title(m), 16, INK, True)
        page.y += 10
        page.panel(page.margin, page.y, scale, panel)
        page.y += panel[1] * scale
    if rest:
        page.heading("The other maps, without a difference of their own")
        x, tall = page.margin, 0.0
        for m in rest:
            panel = panels[m.index]
            scale = min(0.5, page.inner / panel[0])
            title_of = _clip(_map_title(m), 46)
            if not any(marks.who[id(n)] != "neither"
                       for n in ucm.maps[m.index].nodes):
                title_of += " (used by neither)"
            w = max(panel[0] * scale, 13 * 0.6 * len(title_of))
            if x > page.margin and x + w > page.width - page.margin:
                x, page.y, tall = page.margin, page.y + tall, 0.0
            page.text(x, page.y + 24, title_of, 13, SOFT, True)
            page.panel(x, page.y + 32, scale, panel)
            x, tall = x + w + 24, max(tall, panel[1] * scale + 44)
        page.y += tall

    page.heading(f"The {assignment.eligible:,} cases of the log")
    pair = cmp.a_duration.cases + cmp.b_duration.cases
    _cases(page, pair, assignment.assigned, assignment.unassigned,
           assignment.undetermined)
    page.heading("How to read this")
    notes = [
        "The durations were measured on the cases of the log, from the first "
        "event of a case to its last. The difference is computed before "
        "rounding.",
        "The marks show one run of the process model for each scenario. They "
        "do not say that every case repeated a step that many times."
        + (" A loop is repeated at most "
           f"{_plural(max_loop_iterations, 'time')}." if max_loop_iterations is not None else ""),
        "Steps, paths and roles come from the event log by process mining. "
        "Cases in no scenario did not follow this model"
        + (", or could not be judged." if assignment.undetermined else "."),
    ]
    if marks.cut:
        notes.append(f"Names longer than {MAX_LABEL} characters are cut "
                     "(\u2026).")
    for note in notes:
        page.paragraph("\u2022 " + note, 14)
    page.y += 28

    weak = [f"The median of {letter} is weak evidence: {d.weakness} "
            f"({d.measured:,} measured of {d.cases:,})."
            for letter, d in (("A", cmp.a_duration), ("B", cmp.b_duration))
            if d.weakness]
    described = " ".join(
        [f"Scenario A, {cmp.a}: {_plural(cmp.a_duration.cases, 'case')}, "
         f"median {format_duration(cmp.a_duration.median_s)}. "
         f"Scenario B, {cmp.b}: {_plural(cmp.b_duration.cases, 'case')}, "
         f"median {format_duration(cmp.b_duration.median_s)}.", verdict,
         *weak, *doubts, *said,
         f"{assignment.unassigned:,} of {assignment.eligible:,} cases are in "
         "no scenario."])
    return "\n".join([
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{page.width:.0f}" height="{page.y:.0f}" '
        f'viewBox="0 0 {page.width:.0f} {page.y:.0f}" role="img" '
        'aria-labelledby="pm-title pm-desc">',
        f'<title id="pm-title">{escape(title)}</title>',
        f'<desc id="pm-desc">{escape(_clean(described))}</desc>',
        f'<rect width="{page.width:.0f}" height="{page.y:.0f}" '
        'fill="#ffffff"/>', *page.out, "</svg>"]) + "\n"
