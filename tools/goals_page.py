"""Generate ``docs/goals/index.html`` from the GRL goal model in ``docs/goals/PM4Py-UCM-goals.jucm``.

    python tools/goals_page.py           # rewrite the page and its figures
    python tools/goals_page.py --check   # exit 1 if they would change

The ``.jucm`` file is the source of truth: edit it in jUCMNav (move nodes,
add elements, change a contribution) and re-run this script. The page's
figures are drawn from the coordinates stored in the file's GRL graphs, so
they follow the layout chosen in jUCMNav, and the tables (actors, the
decomposition tree, the contribution matrix, the catalogue) are read from
the GRL specification. Only the GRL part of the file is read; the
``pm4py_ucm`` importer, which reads the UCM part, is not involved.

Conventions the generator relies on, all inside the file:

* an intentional element's ``description`` ends with ``(Explicit goal.)`` or
  ``(Implicit goal.)``, optionally preceded by ``Source: ...`` and, for a
  task, ``Status: built|partial|planned|tabled.``;
* the first evaluation strategy is the status strategy (its values are shown
  on the page only through the task status above);
* contributions use the four labels Make (++), Help (+), Hurt (-) and
  Break (--); the drawing follows jUCMNav's notation: a cloud for a
  softgoal, a rounded rectangle for a goal, a hexagon for a task, a
  contribution as an arrow with its label at the arrowhead, a
  decomposition as a line with a short bar at the child and the AND / OR
  word near the parent.

The figures are interactive: clicking an element highlights the elements
it is directly linked to and fades the rest; clicking it again, the
background or Escape clears the selection; hovering shows the element's
description. The same script is embedded in the standalone SVG files, so
they behave the same when opened in a browser.

``tests/test_docs_pages.py`` checks that the file is well formed and that
the generated page is up to date.
"""
from __future__ import annotations

import math
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "goals"
JUCM = OUT_DIR / "PM4Py-UCM-goals.jucm"
OUT = OUT_DIR / "index.html"
FIG_DIR = OUT_DIR / "figures"

XSI = "{http://www.w3.org/2001/XMLSchema-instance}type"
NW, NH = 130, 60  # drawn size of an intentional element
#: The four contribution labels the model uses, as jUCMNav prints them.
SYM = {"Make": "++", "Help": "+", "Hurt": "−", "Break": "−−"}
NEG = {"Hurt", "Break"}


# --------------------------------------------------------------------------
# reading the file
# --------------------------------------------------------------------------
@dataclass
class Element:
    idx: int
    id: str
    name: str
    type: str
    decomp: str | None
    desc: str
    source: str
    status: str | None
    evidence: str
    actor: int | None = None  # index of the actor whose boundary holds it on a graph


@dataclass
class Link:
    idx: int
    kind: str
    src: int
    dest: int
    contribution: str | None


@dataclass
class Graph:
    name: str
    nodes: list = field(default_factory=list)   # (x, y, element idx, actor-ref idx or None)
    actors: list = field(default_factory=list)  # (x, y, w, h, actor idx)
    conns: list = field(default_factory=list)   # (source node idx, target node idx, link idx)


_TAIL = re.compile(r"\s*\((Explicit|Implicit) goal\.\)$")


def _parse_description(text: str):
    text = text or ""
    evidence = "I"
    m = _TAIL.search(text)
    if m:
        evidence = "E" if m.group(1) == "Explicit" else "I"
        text = text[: m.start()]
    status = None
    m = re.search(r"\s*Status: (built|partial|planned|tabled)\.$", text)
    if m:
        status = m.group(1)
        text = text[: m.start()]
    source = ""
    i = text.find(" Source: ")
    if i >= 0:
        source = text[i + len(" Source: "):].rstrip(".")
        text = text[:i]
    return text.strip(), source.strip(), status, evidence


def _index(xpath: str, what: str) -> int:
    m = re.search(rf"@{what}\.(\d+)$", xpath)
    if not m:
        raise ValueError(f"not a {what} reference: {xpath}")
    return int(m.group(1))


def read_model(path: Path = JUCM):
    root = ET.fromstring(path.read_bytes())
    grl = root.find("grlspec")
    elements = []
    for i, e in enumerate(grl.findall("intElements")):
        desc, source, status, evidence = _parse_description(e.get("description", ""))
        elements.append(Element(i, e.get("id"), e.get("name"), e.get("type", "Softgoal"),
                                e.get("decompositionType"), desc, source, status, evidence))
    actors = [(a.get("name"), a.get("description", "")) for a in grl.findall("actors")]
    links = []
    for i, l in enumerate(grl.findall("links")):
        links.append(Link(i, l.get(XSI).split(":")[1], _index(l.get("src"), "intElements"),
                          _index(l.get("dest"), "intElements"), l.get("contribution")))
    strategies = []
    for s in grl.findall("strategies"):
        strategies.append((s.get("name"), {_index(ev.get("intElement"), "intElements"): int(ev.get("evaluation", "0"))
                                           for ev in s.findall("evaluations")}))
    graphs = []
    for d in root.find("urndef").findall("specDiagrams"):
        if d.get(XSI) != "grl:GRLGraph":
            continue
        g = Graph(d.get("name"))
        for n in d.findall("nodes"):
            cr = n.get("contRef")
            g.nodes.append((int(n.get("x")), int(n.get("y")), _index(n.get("def"), "intElements"),
                            _index(cr, "contRefs") if cr else None))
        for c in d.findall("contRefs"):
            g.actors.append((int(c.get("x")), int(c.get("y")), int(c.get("width")), int(c.get("height")),
                             _index(c.get("contDef"), "actors")))
        for c in d.findall("connections"):
            g.conns.append((_index(c.get("source"), "nodes"), _index(c.get("target"), "nodes"), _index(c.get("link"), "links")))
        for x, y, ei, ar in g.nodes:
            if ar is not None and elements[ei].actor is None:
                elements[ei].actor = g.actors[ar][4]
        graphs.append(g)
    meta = {"name": root.get("name"), "modified": root.get("modified"), "nextGlobalID": root.get("nextGlobalID")}
    return elements, actors, links, strategies, graphs, meta


# --------------------------------------------------------------------------
# figures
# --------------------------------------------------------------------------
INTERACTION_JS = """(function(){
var svgs=document.querySelectorAll('svg.grl');
if(!svgs.length&&document.documentElement&&document.documentElement.tagName.toLowerCase()==='svg'){svgs=[document.documentElement];}
Array.prototype.forEach.call(svgs,function(svg){
  var sel=null;
  function clear(){Array.prototype.forEach.call(svg.querySelectorAll('.dim,.hi,.sel'),function(e){e.classList.remove('dim');e.classList.remove('hi');e.classList.remove('sel');});sel=null;}
  function focus(id){
    clear();sel=id;var near={};near[id]=1;
    Array.prototype.forEach.call(svg.querySelectorAll('.lk'),function(l){var a=l.getAttribute('data-s'),b=l.getAttribute('data-t');if(a===id||b===id){near[a]=1;near[b]=1;l.classList.add('hi');}else{l.classList.add('dim');}});
    Array.prototype.forEach.call(svg.querySelectorAll('.n-g'),function(n){var k=n.getAttribute('data-el');if(k===id){n.classList.add('sel');}else if(near[k]){n.classList.add('hi');}else{n.classList.add('dim');}});
  }
  svg.addEventListener('click',function(ev){var g=ev.target.closest?ev.target.closest('.n-g'):null;if(!g){clear();return;}var id=g.getAttribute('data-el');if(sel===id){clear();}else{focus(id);}ev.stopPropagation();});
  svg.addEventListener('keydown',function(ev){if(ev.key==='Escape'){clear();return;}if(ev.key==='Enter'||ev.key===' '){var g=ev.target.closest?ev.target.closest('.n-g'):null;if(g){ev.preventDefault();var id=g.getAttribute('data-el');if(sel===id){clear();}else{focus(id);}}}});
});
})();"""

FIGURE_CSS = """
svg{color:#1d2630;font-family:"IBM Plex Sans","Segoe UI",system-ui,sans-serif}
.actor{fill:none;stroke:#c9d1d8;stroke-dasharray:6 5;stroke-width:1.2}.actor-t{font-size:12px;font-weight:600;fill:#5b6670}
.n{stroke:#1d2630;stroke-width:1}.goal{fill:#dfe8f4}.softgoal{fill:#fbe9d6}.task{fill:#dcecec}
.task.st-built{fill:#d9ead3}.task.st-partial{fill:#fff2c4}.task.st-planned{fill:#ececec;stroke-dasharray:4 3}.task.st-tabled{fill:#f3e3e3;stroke-dasharray:2 3}
.nt{font-size:10.5px;fill:#1d2630}.dt{font-size:9px;font-weight:700;fill:#5b6670}
.dec{stroke:#1d2630;stroke-width:1.1;opacity:.75}.con{stroke-width:1.1;opacity:.8}.con.pos{stroke:#0f6f73}.con.neg{stroke:#8f001a}
.lb{fill:#fff;stroke:none}.cl{font-size:10px;font-weight:700}.cl.pos{fill:#0f6f73}.cl.neg{fill:#8f001a}
.dec-bar{stroke:#1d2630;stroke-width:1.6}.n-g{cursor:pointer}.n-g:focus{outline:none}.n-g:focus .n{stroke-width:2}
.n-g.dim{opacity:.18}.lk.dim{opacity:.12}.n-g.hi .n{stroke-width:2.2}.n-g.sel .n{stroke-width:2.6;stroke:#8f001a}.lk.hi line{stroke-width:2}
"""


def _shape(e: Element, x, y, w, h):
    cls = f"n {e.type.lower()} st-{e.status or 'none'}"
    if e.type == "Goal":
        return f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{h * 0.45:.0f}"/>'
    if e.type == "Task":
        d = h * 0.32
        pts = f"{x + d:.0f},{y} {x + w - d:.0f},{y} {x + w},{y + h / 2} {x + w - d:.0f},{y + h} {x + d:.0f},{y + h} {x},{y + h / 2}"
        return f'<polygon class="{cls}" points="{pts}"/>'
    if e.type == "Resource":
        return f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}"/>'
    # Softgoal: jUCMNav's cloud, four arcs around the box (left, top, right, bottom)
    cx, _cy = x + w / 2, y + h / 2
    rx, ry = w * 0.19, h * 0.5
    tx, ty = w * 0.31, h * 0.14
    path = (f"M {x + rx:.1f} {y + 2:.1f} "
            f"A {tx:.1f} {ty * 1.6:.1f} 0 0 1 {cx:.1f} {y + 2:.1f} "
            f"A {tx:.1f} {ty * 1.6:.1f} 0 0 1 {x + w - rx:.1f} {y + 2:.1f} "
            f"A {rx:.1f} {ry:.1f} 0 0 1 {x + w - rx:.1f} {y + h - 2:.1f} "
            f"A {tx:.1f} {ty * 1.6:.1f} 0 0 1 {cx:.1f} {y + h - 2:.1f} "
            f"A {tx:.1f} {ty * 1.6:.1f} 0 0 1 {x + rx:.1f} {y + h - 2:.1f} "
            f"A {rx:.1f} {ry:.1f} 0 0 1 {x + rx:.1f} {y + 2:.1f} Z")
    return f'<path class="{cls}" d="{path}"/>'


def _wrap(name, width_chars=19):
    lines = [""]
    for w in name.split():
        if len(lines[-1]) + len(w) + 1 > width_chars and lines[-1]:
            lines.append(w)
        else:
            lines[-1] = (lines[-1] + " " + w).strip()
    return lines[:3]


def svg_graph(g: Graph, elements, actors, links, standalone=False) -> str:
    width = max([x + w for x, y, w, h, a in g.actors] + [x + NW for x, y, e, a in g.nodes]) + 12
    if "actors" in INTERACTION_JS and False:
        pass
    height = max([y + h for x, y, w, h, a in g.actors] + [y + NH for x, y, e, a in g.nodes]) + 12
    out = [f'<svg class="grl" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(g.name)}" xmlns="http://www.w3.org/2000/svg">']
    if standalone:
        out.append(f"<style>{FIGURE_CSS}</style>")
    out.append('<defs><marker id="ga" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto"><path d="M 0 0 L 10 5 L 0 10" fill="none" stroke="context-stroke" stroke-width="1.3"/></marker></defs>')
    for x, y, w, h, a in g.actors:
        out.append(f'<rect class="actor" x="{x}" y="{y}" width="{w}" height="{h}" rx="28"/>')
        out.append(f'<text class="actor-t" x="{x + 16}" y="{y + 18}">{escape(actors[a][0])}</text>')

    def anchor(n, other):
        cx, cy = n[0] + NW / 2, n[1] + NH / 2
        ox, oy = other[0] + NW / 2, other[1] + NH / 2
        dx, dy = ox - cx, oy - cy
        if abs(dy) >= abs(dx) * 0.6:
            return (cx + (dx / (abs(dy) or 1)) * (NH / 2) * 0.9, cy + (NH / 2) * (1 if dy > 0 else -1))
        return (cx + (NW / 2) * (1 if dx > 0 else -1), cy + (dy / (abs(dx) or 1)) * (NW / 2) * 0.5)

    parents_with_children = set()
    for s, t, li in g.conns:
        link = links[li]
        es, et = elements[g.nodes[s][2]], elements[g.nodes[t][2]]
        (x0, y0), (x1, y1) = anchor(g.nodes[s], g.nodes[t]), anchor(g.nodes[t], g.nodes[s])
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy) or 1
        ux, uy = dx / L, dy / L
        if link.kind == "Decomposition":
            # jUCMNav: a plain line, a short bar across it at the child end, the AND / OR word near the parent
            bx, by = x0 + ux * 9, y0 + uy * 9
            px, py = -uy * 6, ux * 6
            word = (et.decomp or "And").upper()
            parents_with_children.add(t)
            out.append(f'<g class="lk dec" data-s="{es.idx}" data-t="{et.idx}"><title>{escape(es.name)} is part of the {word}-decomposition of {escape(et.name)}</title>'
                       f'<line class="dec" x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}"/>'
                       f'<line class="dec-bar" x1="{bx - px:.1f}" y1="{by - py:.1f}" x2="{bx + px:.1f}" y2="{by + py:.1f}"/></g>')
        else:
            k = link.contribution or "Help"
            pol = "neg" if k in NEG else "pos"
            # label beside the arrowhead, as jUCMNav places it
            lx, ly = x1 - ux * 14 + (-uy) * 11, y1 - uy * 14 + ux * 11
            out.append(f'<g class="lk con {pol}" data-s="{es.idx}" data-t="{et.idx}"><title>{escape(es.name)} {SYM.get(k, k)} {escape(et.name)} ({k})</title>'
                       f'<line class="con {pol}" x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" marker-end="url(#ga)"/>'
                       f'<rect class="lb" x="{lx - 9:.1f}" y="{ly - 7:.1f}" width="18" height="13" rx="3"/>'
                       f'<text class="cl {pol}" x="{lx:.1f}" y="{ly + 3.5:.1f}" text-anchor="middle">{SYM.get(k, k)}</text></g>')
    # the decomposition word once per parent, where its links meet (jUCMNav prints it on each link)
    for t in sorted(parents_with_children):
        x, y, ei, a = g.nodes[t]
        e = elements[ei]
        # children are drawn below the parent in these graphs; put the word under the parent, else above
        below = any(g.nodes[s][1] > y for s, tt, li in g.conns if tt == t and links[li].kind == "Decomposition")
        ly = y + NH + 12 if below else y - 5
        out.append(f'<text class="dt" x="{x + NW / 2}" y="{ly}" text-anchor="middle">{(e.decomp or "And").upper()}</text>')
    for x, y, ei, a in g.nodes:
        e = elements[ei]
        tip = f"{e.name} ({e.type}, {actors[e.actor][0] if e.actor is not None else 'no actor'}" + (f", {e.status}" if e.status else "") + f"). {e.desc}"
        out.append(f'<g class="n-g" data-el="{e.idx}" tabindex="0" role="button" aria-label="{escape(e.name)}"><title>{escape(tip)}</title>')
        out.append(_shape(e, x, y, NW, NH))
        lines = _wrap(e.name)
        y0 = y + NH / 2 - (len(lines) - 1) * 6
        for i, ln in enumerate(lines):
            out.append(f'<text class="nt" x="{x + NW / 2}" y="{y0 + i * 12 + 4:.1f}" text-anchor="middle">{escape(ln)}</text>')
        out.append("</g>")
    if standalone:
        out.append("<script><![CDATA[" + INTERACTION_JS + "]]></script>")
    out.append("</svg>")
    return "".join(out)


# --------------------------------------------------------------------------
# page
# --------------------------------------------------------------------------
CSS = """
:root{--bg:#f6f7f8;--fg:#1d2630;--muted:#5b6670;--line:#c9d1d8;--panel:#fff;--accent:#0f6f73;--warn:#8f001a;
--goal:#dfe8f4;--soft:#fbe9d6;--task:#dcecec;--built:#d9ead3;--partial:#fff2c4;--planned:#ececec;--tabled:#f3e3e3;
--display:"IBM Plex Serif",Georgia,serif;--body:"IBM Plex Sans","Segoe UI",system-ui,sans-serif;--mono:"IBM Plex Mono",Consolas,monospace}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#141a1f;--fg:#e6ebef;--muted:#9aa6b1;--line:#3a4650;--panel:#1b232a;--accent:#5fc3c6;--warn:#ff7a8e;
--goal:#243447;--soft:#4a3520;--task:#1f3a3c;--built:#1f3d27;--partial:#4a3d10;--planned:#2b3036;--tabled:#432a2a;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#141a1f;--fg:#e6ebef;--muted:#9aa6b1;--line:#3a4650;--panel:#1b232a;--accent:#5fc3c6;--warn:#ff7a8e;
--goal:#243447;--soft:#4a3520;--task:#1f3a3c;--built:#1f3d27;--partial:#4a3d10;--planned:#2b3036;--tabled:#432a2a;color-scheme:dark}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--fg);font-family:var(--body);font-size:16px;line-height:1.5}
main{max-width:1240px;margin:0 auto;padding:32px 20px 80px}
h1{font-family:var(--display);font-weight:600;font-size:2rem;margin:0 0 4px;text-wrap:balance}
h2{font-family:var(--display);font-weight:600;font-size:1.45rem;margin:52px 0 8px;border-top:1px solid var(--line);padding-top:22px;text-wrap:balance}
h3{font-size:1.05rem;margin:26px 0 6px}
p,li{max-width:72ch}.lede{color:var(--muted)}.kicker{font-family:var(--mono);font-size:.8rem;color:var(--accent);letter-spacing:.04em;text-transform:uppercase}
code{font-family:var(--mono);font-size:.88em;background:var(--panel);border:1px solid var(--line);border-radius:3px;padding:0 4px}
figure{margin:16px 0 8px;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px;overflow-x:auto}
figure svg{display:block;min-width:900px;width:100%;height:auto;color:var(--fg);font-family:var(--body)}
figcaption{font-size:.9rem;color:var(--muted);margin-top:8px}
.actor{fill:none;stroke:var(--line);stroke-dasharray:6 5;stroke-width:1.2}.actor-t{font-size:12px;font-weight:600;fill:var(--muted)}
.n{stroke:var(--fg);stroke-width:1}.goal{fill:var(--goal)}.softgoal{fill:var(--soft)}.task{fill:var(--task)}
.task.st-built{fill:var(--built)}.task.st-partial{fill:var(--partial)}.task.st-planned{fill:var(--planned);stroke-dasharray:4 3}.task.st-tabled{fill:var(--tabled);stroke-dasharray:2 3}
.nt{font-size:10.5px;fill:var(--fg)}.dt{font-size:9px;font-weight:700;fill:var(--muted)}
.dec{stroke:currentColor;stroke-width:1.1;opacity:.75}.con{stroke-width:1.1;opacity:.8}.con.pos{stroke:var(--accent)}.con.neg{stroke:var(--warn)}
.lb{fill:var(--panel);stroke:none}.cl{font-size:10px;font-weight:700}.cl.pos{fill:var(--accent)}.cl.neg{fill:var(--warn)}
.dec-bar{stroke:currentColor;stroke-width:1.6}.n-g{cursor:pointer}.n-g:focus{outline:none}.n-g:focus .n{stroke-width:2}
.n-g.dim{opacity:.18}.lk.dim{opacity:.12}.n-g.hi .n{stroke-width:2.2}.n-g.sel .n{stroke-width:2.6;stroke:var(--warn)}.lk.hi line{stroke-width:2}
.n-g,.lk{transition:opacity .15s}@media (prefers-reduced-motion: reduce){.n-g,.lk{transition:none}}
.legend{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:.85rem;color:var(--muted);margin:8px 0 0}.legend span{display:inline-flex;align-items:center;gap:6px}
.sw{width:18px;height:12px;border:1px solid var(--line);border-radius:3px;display:inline-block}
table{border-collapse:collapse;width:100%;font-size:.88rem;margin:12px 0}th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{font-size:.75rem;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);position:sticky;top:0;background:var(--bg)}
.matrix{overflow-x:auto}.matrix table{font-size:.8rem}.matrix th.rot{height:150px;white-space:nowrap;vertical-align:bottom;padding:0}
.matrix th.rot > div{transform:translate(8px,0) rotate(-60deg);transform-origin:left bottom;width:24px;text-transform:none;letter-spacing:0;font-size:.78rem}
.matrix td.c{text-align:center;font-family:var(--mono);font-weight:700;width:30px}.c.pos{color:var(--accent)}.c.neg{color:var(--warn)}
.tree ul{list-style:none;padding-left:22px;border-left:1px solid var(--line);margin:4px 0}.tree > ul{padding-left:0;border:0}.tree li{margin:6px 0;max-width:none}
.kind{font-family:var(--mono);font-size:.7rem;padding:1px 6px;border-radius:3px;border:1px solid var(--line)}.kind.goal{background:var(--goal)}.kind.softgoal{background:var(--soft)}.kind.task{background:var(--task)}
.actor-chip{font-size:.72rem;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:0 7px}
.ev{font-family:var(--mono);font-size:.7rem;color:var(--accent);border:1px solid var(--accent);border-radius:3px;padding:0 4px}.ev-i{color:var(--muted);border-color:var(--muted)}
.st{font-size:.72rem;border-radius:999px;padding:0 7px}.st-built{background:var(--built)}.st-partial{background:var(--partial)}.st-planned{background:var(--planned)}.st-tabled{background:var(--tabled)}
.desc{font-size:.85rem;color:var(--muted);max-width:90ch}.src{font-family:var(--mono);font-size:.74rem}.dec-lab{font-size:.72rem;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;margin-top:4px}
.helpers{font-size:.82rem;color:var(--muted);max-width:90ch}.helpers b.pos{color:var(--accent)}.helpers b.neg{color:var(--warn)}
details{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:12px 0}pre{font-family:var(--mono);font-size:.72rem;white-space:pre;overflow:auto;max-height:420px}
button{font:inherit;font-size:.85rem;padding:5px 12px;border-radius:6px;border:1px solid var(--line);background:var(--panel);color:var(--fg);cursor:pointer}button:focus-visible{outline:2px solid var(--accent)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:12px 0}.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}.card p{margin:4px 0;font-size:.9rem}
a{color:var(--accent)}
"""


def build_page(path: Path = JUCM):
    elements, actors, links, strategies, graphs, meta = read_model(path)
    children = {}
    parent = {}
    for l in links:
        if l.kind == "Decomposition":
            children.setdefault(l.dest, []).append(l.src)
            parent[l.src] = l.dest
    contrib = {(l.src, l.dest): l.contribution for l in links if l.kind == "Contribution"}
    incoming = {}
    for (s, d), k in contrib.items():
        incoming.setdefault(d, []).append((s, k))

    def descendants(i):
        n = 0
        for c in children.get(i, []):
            n += 1 + descendants(c)
        return n

    roots = [e.idx for e in elements if e.idx not in parent]
    main_root = max((i for i in roots if elements[i].type == "Goal"), key=descendants)
    other_roots = sorted((i for i in roots if i != main_root and elements[i].type != "Task"),
                         key=lambda i: (elements[i].type != "Goal", elements[i].name))

    def actor_name(e):
        return actors[e.actor][0] if e.actor is not None else "—"

    def tree_html(i, depth=0):
        e = elements[i]
        st = f' <span class="st st-{e.status}">{e.status}</span>' if e.status else ""
        ev = '<span class="ev">E</span>' if e.evidence == "E" else '<span class="ev ev-i">I</span>'
        src = f' <span class="src">{escape(e.source)}</span>' if e.source else ""
        line = (f'<li><span class="kind {e.type.lower()}">{e.type}</span> <strong>{escape(e.name)}</strong> '
                f'<span class="actor-chip">{escape(actor_name(e))}</span> {ev}{st}<div class="desc">{escape(e.desc)}{src}</div>')
        if i in children:
            line += f'<div class="dec-lab">{e.decomp.upper()}-decomposition</div><ul>' + "".join(tree_html(c, depth + 1) for c in children[i]) + "</ul>"
        helpers = incoming.get(i, [])
        if helpers and depth < 3:
            line += '<div class="helpers">contributions: ' + ", ".join(
                f'{escape(elements[s].name)} <b class="{"neg" if k in NEG else "pos"}">{SYM.get(k, "?")}</b>' for s, k in helpers) + "</div>"
        return line + "</li>"

    tasks = [e for e in elements if e.type == "Task"]
    n_goals = sum(1 for e in elements if e.type == "Goal")
    n_soft = sum(1 for e in elements if e.type == "Softgoal")
    n_dec = sum(1 for l in links if l.kind == "Decomposition")
    n_con = len(links) - n_dec
    n_built = sum(1 for e in tasks if e.status == "built")
    n_partial = sum(1 for e in tasks if e.status == "partial")
    n_planned = sum(1 for e in tasks if e.status in ("planned", "tabled"))

    actor_counts = {}
    for e in elements:
        if e.actor is not None:
            actor_counts[e.actor] = actor_counts.get(e.actor, 0) + 1
    actor_cards = "".join(
        f'<div class="card"><span class="kicker">{escape(name)}</span><p>{escape(desc)}</p><p class="lede">{actor_counts.get(i, 0)} intentional elements</p></div>'
        for i, (name, desc) in enumerate(actors))

    cols = [e.idx for e in elements if e.type == "Softgoal" and e.idx in incoming]
    rows = [e.idx for e in elements if any((e.idx, c) in contrib for c in cols)]
    mat_head = "".join(f'<th class="rot"><div>{escape(elements[c].name)}</div></th>' for c in cols)
    mat_rows = ""
    for r in rows:
        cells = ""
        for c in cols:
            k = contrib.get((r, c))
            if k:
                cells += f'<td class="c {"neg" if k in NEG else "pos"}" title="{escape(elements[r].name)} → {escape(elements[c].name)}: {k}">{SYM.get(k, "?")}</td>'
            else:
                cells += '<td class="c"></td>'
        e = elements[r]
        st = f' <span class="st st-{e.status}">{e.status}</span>' if e.status and e.status != "built" else ""
        mat_rows += f'<tr><td><span class="kind {e.type.lower()}">{e.type[0]}</span> {escape(e.name)}{st}</td>{cells}</tr>'

    def status_cell(e):
        return f'<span class="st st-{e.status}">{e.status}</span>' if e.status else ""

    catalogue_rows = "".join(
        f'<tr><td><code>{e.id}</code></td><td><strong>{escape(e.name)}</strong><div class="desc">{escape(e.desc)}</div></td><td>{e.type}</td>'
        f'<td>{escape(actor_name(e))}</td><td>{"explicit" if e.evidence == "E" else "implicit"}</td>'
        f'<td>{status_cell(e)}</td><td class="src">{escape(e.source)}</td></tr>'
        for e in elements)

    figs = ""
    figure_files = {}
    for i, g in enumerate(graphs):
        slug = re.sub(r"[^a-z0-9]+", "-", g.name.lower()).strip("-")
        figure_files[FIG_DIR / f"g{i + 1}-{slug}.svg"] = '<?xml version="1.0" encoding="UTF-8"?>\n' + svg_graph(g, elements, actors, links, standalone=True) + "\n"
        figs += (f'<h3>{escape(g.name)}</h3><figure>{svg_graph(g, elements, actors, links)}'
                 f'<figcaption>GRL graph {i + 1} of {len(graphs)}, with {len(g.nodes)} elements and {len(g.conns)} links. '
                 f'An element may appear on several graphs; as in jUCMNav, the .jucm file holds one definition of it and several references.</figcaption></figure>')

    jucm_text = path.read_text(encoding="ISO-8859-1")
    strategy_name = strategies[0][0] if strategies else "none"
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>PM4Py-UCM Goal Model</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Serif:wght@600&family=IBM+Plex+Mono&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body><main>
<span class="kicker">Overview, generated from {escape(path.name)} (last modified {escape(meta["modified"] or "unknown")})</span>
<h1>PM4Py-UCM Goal Model</h1>
<p class="lede"><strong>Status: overview, dated.</strong> This page is generated from the GRL model in <code>{escape(path.name)}</code> with <code>python tools/goals_page.py</code>; the file is the source of truth and can be edited in jUCMNav. A test fails when the page is stale.</p>
<p class="lede">This page sets out what the PM4Py-UCM project is for, who wants it, and how each of its features serves or works against those wants. The result is written as a Goal-oriented Requirement Language (GRL) model that jUCMNav can open. The goals were collected from the repository (the README, the documentation, the changelog, the handoff document and the contributing guide), from the GitHub issues, and from the maintainer's own words in the development sessions. They were then decomposed and assigned to the actor who holds each of them. Every goal records whether it was stated explicitly (E) or is inferred from what was built and decided (I).</p>
<div class="grid">
<div class="card"><span class="kicker">Model size</span><p>The model holds <strong>{n_goals}</strong> goals, <strong>{n_soft}</strong> softgoals and <strong>{len(tasks)}</strong> tasks, the tasks being the features, design choices and development practices.</p><p>They are connected by <strong>{n_dec}</strong> decomposition links and <strong>{n_con}</strong> contribution links, and are distributed over {len(actors)} actors and {len(graphs)} graphs.</p></div>
<div class="card"><span class="kicker">Status strategy</span><p>Of the tasks, {n_built} are built, {n_partial} are partly built, and {n_planned} are planned or have been tabled. The .jucm file carries one evaluation strategy, <em>{escape(strategy_name)}</em>, from which jUCMNav propagates satisfaction values up to the goals.</p></div>
<div class="card"><span class="kicker">Files</span><p>The model is the file <code>docs/goals/{escape(path.name)}</code>, which jUCMNav opens through File &rsaquo; Open; the GRL graphs then appear in the outline. This page accompanies it, and <code>docs/goals/figures/</code> holds each graph as a standalone SVG file.</p></div>
</div>

<h2>Actors</h2>
<p>Five actors hold the goals. The model describes the tool itself; the papers and presentations built on it are outside its scope. The system itself is one of them, because its qualities, such as correctness, privacy and maintainability, are softgoals that no person owns, and its design choices are the tasks that trade those qualities against one another.</p>
<div class="grid">{actor_cards}</div>

<h2>How to read the graphs</h2>
<div class="legend">
<span><i class="sw" style="background:var(--goal);border-radius:8px"></i> goal (rounded)</span>
<span><i class="sw" style="background:var(--soft);border-radius:50%"></i> softgoal (cloud)</span>
<span><i class="sw" style="background:var(--task);clip-path:polygon(15% 0,85% 0,100% 50%,85% 100%,15% 100%,0 50%)"></i> task (hexagon)</span>
<span><i class="sw" style="background:var(--built)"></i> built</span><span><i class="sw" style="background:var(--partial)"></i> partial</span><span><i class="sw" style="background:var(--planned);border-style:dashed"></i> planned</span><span><i class="sw" style="background:var(--tabled);border-style:dotted"></i> tabled</span>
<span><i class="sw" style="border:0;border-top:1.5px solid var(--accent);height:0;width:22px"></i> contribution, labelled at the arrowhead: ++ make &middot; + help</span>
<span><i class="sw" style="border:0;border-top:1.5px solid var(--warn);height:0;width:22px"></i> &minus; hurt &middot; &minus;&minus; break</span>
<span><i class="sw" style="border:0;border-top:1.5px solid currentColor;height:0;width:22px"></i> decomposition: a bar at the child, AND or OR near the parent</span>
<span><i class="sw" style="border-style:dashed"></i> actor boundary</span>
</div>
<p>The first graph states the purpose of the project. The second and third open the functional goal <em>Mine URN models from logs</em>, and the fourth opens <em>Analyse without writing code</em>. The fifth graph covers the qualities of the system and the development practices that uphold them, and the sixth shows the roadmap. Elements that appear on more than one graph, such as <em>Numbers people can trust</em>, are the seams that join the graphs together. The figures are drawn from the coordinates stored in the file, so rearranging a graph in jUCMNav and regenerating the page moves them here too. The notation is jUCMNav's: a cloud is a softgoal, a rounded rectangle a goal, a hexagon a task; a contribution is an arrow with its label at the arrowhead, and a decomposition a line with a short bar at the child and the AND or OR word near the parent. <strong>Click an element</strong> to see what it is directly linked to; click it again, click the background or press Escape to clear; hover for its description.</p>
{figs}

<h2>Goal hierarchy</h2>
<p>The tree below starts from the root goal and follows its AND and OR decompositions. Each element is tagged with its actor, with whether it was explicit (E) or implicit (I), and, for tasks, with its status. Under a goal, the <em>contributions</em> line lists the elements that help or hurt it without belonging to its decomposition.</p>
<div class="tree"><ul>{tree_html(main_root)}</ul></div>
<h3>Goals and qualities outside the root's decomposition</h3>
<div class="tree"><ul>{"".join(tree_html(i) for i in other_roots)}</ul></div>

<h2>Feature contributions to the qualities</h2>
<p>In the matrix below, the rows are the features, design choices and practices, and the columns are the softgoals they affect. A feature that only takes part in the decomposition of a goal, such as the inductive miner under <em>Discover a UCM</em>, has no row here. Hovering over a cell shows how the link reads.</p>
<div class="matrix"><table><thead><tr><th>Element</th>{mat_head}</tr></thead><tbody>{mat_rows}</tbody></table></div>

<h2>Where the negative contributions come from</h2>
<ul>
<li><strong>The wall-clock alignment budget</strong> keeps the replay affordable, but it also makes the traversal counts, the pruning decisions and the hand-over figures depend on the machine they run on. The maintainer has seen 173 removed paths in one run and 172 in the next, with the same settings.</li>
<li><strong>Families and split models</strong> run the miner and the alignment once per cell, which makes them the slowest operation the application performs on a large log.</li>
<li><strong>Hand-over networks, cost rates and bundles</strong> expose the names of real people and entire logs. Pseudonymisation was built in response to that pressure.</li>
<li><strong>The dual dashboard engine, the single re-run user-interface script and the deprecated applications left in the tree</strong> all weigh on maintainability. The drift guards exist to recover part of that cost.</li>
<li><strong>Keeping every language model out of the tool</strong> is a deliberate stance that keeps the tool open and safe, but it also leaves it behind nine of the twelve commercial tools surveyed, which all offer an assistant. The brief exported for an external model is the compromise.</li>
<li><strong>More capability means more to learn.</strong> The answer chosen was the guide, the suggestions, the version 7 windows and the in-app tutorial, rather than fewer features. The tutorial, in turn, is one more thing that must follow every change to the app, which is why its missions are tied to a curriculum register.</li>
<li><strong>The data-quality report</strong> makes reading a log with long, mostly unique timestamps about a third slower, so the library computes it only when asked.</li>
<li><strong>The authorisation check</strong> names people, as the hand-over network does; behind the privacy step its table is translated only through the pseudonym mapping.</li>
<li><strong>The same agent writes the code and checks it.</strong> The maintainer asked for an independent checker, and the Codex reviews now play that role.</li>
</ul>

<h2>Goal catalogue</h2>
<table><thead><tr><th>Id</th><th>Element</th><th>Type</th><th>Actor</th><th>Stated</th><th>Status</th><th>Source</th></tr></thead><tbody>{catalogue_rows}</tbody></table>

<h2>The GRL file for jUCMNav</h2>
<p>The same model is available as a URN file. Its <code>grlspec</code> section holds the {len(elements)} intentional elements, the {len(actors)} actors and the {len(links)} links, its <code>urndef</code> section holds the {len(graphs)} GRL graphs with their actor boundaries, and one evaluation strategy completes it. The file is written in the XMI dialect that jUCMNav reads, following the shape of the files jUCMNav saves itself. It sits beside this page as <code>{escape(path.name)}</code>; the text below is a copy.</p>
<details><summary>{escape(path.name)} ({len(jucm_text) // 1024} KB) <button id="cp">Copy</button></summary><pre id="jucm">{escape(jucm_text)}</pre></details>
<script>
{INTERACTION_JS}
document.getElementById('cp').addEventListener('click', function(ev){{ev.preventDefault();ev.stopPropagation();var t=document.getElementById('jucm').textContent;try{{navigator.clipboard.writeText(t).then(function(){{ev.target.textContent='Copied';}},function(){{ev.target.textContent='Copy failed';}});}}catch(e){{ev.target.textContent='Copy failed';}}}});
</script>
<p class="lede">The model was prepared from the <code>next</code> branch at 0.10.0rc4 and the <code>main</code> branch at 0.9.7, and revised on 16 December 2026 for 0.10.0 (the branch <code>release/0.10-last-issues</code>: authorisation check, data-quality report, business calendar, hand-over on the model, conditions in plain language, the in-app tutorial and its share card, the app script cut into modules), from every GitHub issue, from HANDOFF.md, the docs folder and CONTRIBUTING.md, from the maintainer's messages in the sessions "PM4Py-UCM features comparison" (17 to 28 November 2026) and "PM4Py-UCM quality assurance strategy" (4 December 2026), and from the decisions recorded across the development sessions. The descriptions of the elements were brought up to date for 0.10.3 on 24 December 2026 (the live and staging apps, the size of the app script, the Python versions tested, the optional fast miner, the licences); the goals, the links and their strengths are unchanged. The strengths of the contributions are the author's reading of that evidence rather than measurements.</p>
</main></body></html>
"""
    files = {OUT: html}
    files.update(figure_files)
    return files


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    files = build_page()
    if "--check" in args:
        stale = [p for p, text in files.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
        for p in stale:
            print(f"stale: {p.relative_to(ROOT)}")
        if stale:
            print("run: python tools/goals_page.py")
        return 1 if stale else 0
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    for p, text in files.items():
        p.write_text(text, encoding="utf-8")
        print("wrote", p.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
