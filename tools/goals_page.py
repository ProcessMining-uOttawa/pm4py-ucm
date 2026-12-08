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
  on the page only through the task status above).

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
NW, NH = 120, 56  # drawn size of an intentional element
SYM = {"Make": "++", "Help": "+", "SomePositive": "+?", "SomeNegative": "−?", "Hurt": "−", "Break": "−−", "Unknown": "?"}
NEG = {"Hurt", "Break", "SomeNegative"}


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
FIGURE_CSS = """
svg{color:#1d2630;font-family:"IBM Plex Sans","Segoe UI",system-ui,sans-serif}
.actor{fill:none;stroke:#c9d1d8;stroke-dasharray:6 5;stroke-width:1.2}.actor-t{font-size:12px;font-weight:600;fill:#5b6670}
.n{stroke:#1d2630;stroke-width:1}.goal{fill:#dfe8f4}.softgoal{fill:#fbe9d6}.task{fill:#dcecec}
.task.st-built{fill:#d9ead3}.task.st-partial{fill:#fff2c4}.task.st-planned{fill:#ececec;stroke-dasharray:4 3}.task.st-tabled{fill:#f3e3e3;stroke-dasharray:2 3}
.nt{font-size:10.5px;fill:#1d2630}.dt{font-size:9px;font-weight:700;fill:#5b6670}
.dec{stroke:#1d2630;stroke-width:1.1;opacity:.75}.con{stroke-width:1.1;opacity:.8}.con.pos{stroke:#0f6f73}.con.neg{stroke:#8f001a}
.lb{fill:#fff;stroke:none}.cl{font-size:10px;font-weight:700}.cl.pos{fill:#0f6f73}.cl.neg{fill:#8f001a}
"""


def _shape(e: Element, x, y, w, h):
    cls = f"n {e.type.lower()} st-{e.status or 'none'}"
    if e.type == "Goal":
        return f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{h / 2}"/>'
    if e.type == "Task":
        d = 12
        pts = f"{x + d},{y} {x + w - d},{y} {x + w},{y + h / 2} {x + w - d},{y + h} {x + d},{y + h} {x},{y + h / 2}"
        return f'<polygon class="{cls}" points="{pts}"/>'
    cx, cy = x + w / 2, y + h / 2
    n = 8
    pts = [(cx + (w / 2 - 4) * math.cos(2 * math.pi * i / n), cy + (h / 2 - 2) * math.sin(2 * math.pi * i / n)) for i in range(n)]
    path = f"M {pts[0][0]:.1f} {pts[0][1]:.1f} "
    for i in range(n):
        p0, p1 = pts[i], pts[(i + 1) % n]
        mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
        vx, vy = mx - cx, my - cy
        L = math.hypot(vx, vy) or 1
        path += f"Q {mx + vx / L * 11:.1f} {my + vy / L * 11:.1f} {p1[0]:.1f} {p1[1]:.1f} "
    return f'<path class="{cls}" d="{path}Z"/>'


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
    height = max([y + h for x, y, w, h, a in g.actors] + [y + NH for x, y, e, a in g.nodes]) + 12
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(g.name)}" xmlns="http://www.w3.org/2000/svg">']
    if standalone:
        out.append(f"<style>{FIGURE_CSS}</style>")
    out.append('<defs><marker id="ga" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor"/></marker>'
               '<marker id="gd" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><circle cx="5" cy="5" r="3.5" fill="#fff" stroke="currentColor"/></marker></defs>')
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

    for s, t, li in g.conns:
        link = links[li]
        (x0, y0), (x1, y1) = anchor(g.nodes[s], g.nodes[t]), anchor(g.nodes[t], g.nodes[s])
        if link.kind == "Decomposition":
            out.append(f'<line class="dec" x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" marker-end="url(#gd)"/>')
        else:
            k = link.contribution or "Unknown"
            pol = "neg" if k in NEG else "pos"
            out.append(f'<line class="con {pol}" x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" marker-end="url(#ga)"/>')
            mx, my = x0 + (x1 - x0) * 0.62, y0 + (y1 - y0) * 0.62
            out.append(f'<rect class="lb" x="{mx - 11:.1f}" y="{my - 8:.1f}" width="22" height="15" rx="3"/>'
                       f'<text class="cl {pol}" x="{mx:.1f}" y="{my + 3.5:.1f}" text-anchor="middle">{SYM[k]}</text>')
    for x, y, ei, a in g.nodes:
        e = elements[ei]
        out.append(_shape(e, x, y, NW, NH))
        lines = _wrap(e.name)
        y0 = y + NH / 2 - (len(lines) - 1) * 6
        for i, ln in enumerate(lines):
            out.append(f'<text class="nt" x="{x + NW / 2}" y="{y0 + i * 12 + 4:.1f}" text-anchor="middle">{escape(ln)}</text>')
        if e.decomp:
            out.append(f'<text class="dt" x="{x + NW - 4}" y="{y + NH + 11}" text-anchor="end">{e.decomp.upper()}</text>')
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
<p>Five actors hold the goals. The system itself is one of them, because its qualities, such as correctness, privacy and maintainability, are softgoals that no person owns, and its design choices are the tasks that trade those qualities against one another.</p>
<div class="grid">{actor_cards}</div>

<h2>How to read the graphs</h2>
<div class="legend">
<span><i class="sw" style="background:var(--goal);border-radius:8px"></i> goal (rounded)</span>
<span><i class="sw" style="background:var(--soft);border-radius:50%"></i> softgoal (cloud)</span>
<span><i class="sw" style="background:var(--task);clip-path:polygon(15% 0,85% 0,100% 50%,85% 100%,15% 100%,0 50%)"></i> task (hexagon)</span>
<span><i class="sw" style="background:var(--built)"></i> built</span><span><i class="sw" style="background:var(--partial)"></i> partial</span><span><i class="sw" style="background:var(--planned);border-style:dashed"></i> planned</span><span><i class="sw" style="background:var(--tabled);border-style:dotted"></i> tabled</span>
<span><i class="sw" style="border:0;border-top:1.5px solid var(--accent);height:0;width:22px"></i> contribution ++ make &middot; + help &middot; +? some positive</span>
<span><i class="sw" style="border:0;border-top:1.5px solid var(--warn);height:0;width:22px"></i> &minus;? some negative &middot; &minus; hurt &middot; &minus;&minus; break</span>
<span><i class="sw" style="border:0;border-top:1.5px solid currentColor;height:0;width:22px"></i> decomposition (AND / OR marked at the parent)</span>
<span><i class="sw" style="border-style:dashed"></i> actor boundary</span>
</div>
<p>The first graph states the purpose of the project. The second and third open the functional goal <em>Mine URN models from logs</em>, and the fourth opens <em>Analyse without writing code</em>. The fifth graph covers the qualities of the system and the development practices that uphold them, and the sixth shows the roadmap. Elements that appear on more than one graph, such as <em>Numbers people can trust</em>, are the seams that join the graphs together. The figures are drawn from the coordinates stored in the file, so rearranging a graph in jUCMNav and regenerating the page moves them here too.</p>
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
<li><strong>More capability means more to learn.</strong> The answer chosen was the guide, the suggestions and the version 7 windows, rather than fewer features.</li>
<li><strong>The same agent writes the code and checks it.</strong> The maintainer asked for an independent checker, and the Codex reviews now play that role.</li>
</ul>

<h2>Goal catalogue</h2>
<table><thead><tr><th>Id</th><th>Element</th><th>Type</th><th>Actor</th><th>Stated</th><th>Status</th><th>Source</th></tr></thead><tbody>{catalogue_rows}</tbody></table>

<h2>The GRL file for jUCMNav</h2>
<p>The same model is available as a URN file. Its <code>grlspec</code> section holds the {len(elements)} intentional elements, the {len(actors)} actors and the {len(links)} links, its <code>urndef</code> section holds the {len(graphs)} GRL graphs with their actor boundaries, and one evaluation strategy completes it. The file is written in the XMI dialect that jUCMNav reads, following the shape of the files jUCMNav saves itself. It sits beside this page as <code>{escape(path.name)}</code>; the text below is a copy.</p>
<details><summary>{escape(path.name)} ({len(jucm_text) // 1024} KB) <button id="cp">Copy</button></summary><pre id="jucm">{escape(jucm_text)}</pre></details>
<script>
document.getElementById('cp').addEventListener('click', function(ev){{ev.preventDefault();ev.stopPropagation();var t=document.getElementById('jucm').textContent;try{{navigator.clipboard.writeText(t).then(function(){{ev.target.textContent='Copied';}},function(){{ev.target.textContent='Copy failed';}});}}catch(e){{ev.target.textContent='Copy failed';}}}});
</script>
<p class="lede">The model was prepared from the <code>next</code> branch at 0.10.0rc4 and the <code>main</code> branch at 0.9.7, from every GitHub issue, from HANDOFF.md, the docs folder and CONTRIBUTING.md, from the maintainer's messages in the sessions "PM4Py-UCM features comparison" (17 to 28 November 2026) and "PM4Py-UCM quality assurance strategy" (4 December 2026), and from the decisions recorded across the development sessions. The strengths of the contributions are the author's reading of that evidence rather than measurements.</p>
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
