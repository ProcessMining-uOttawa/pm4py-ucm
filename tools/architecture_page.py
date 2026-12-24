"""Generate ``docs/architecture/index.html``, the architecture overview.

    python tools/architecture_page.py           # rewrite the page and its figures
    python tools/architecture_page.py --check   # exit 1 if they would change

The six diagrams are specified below as boxes, groups and labelled edges on
a grid, so a refactoring is reflected by editing a few lines here and
re-running. The page carries every figure inline (one self-contained file
that reads offline); ``docs/architecture/figures/`` holds the same figures
as standalone SVG files for papers and slides. The page is dated: it
describes the branches named in ``STATE``. ``tests/test_docs_pages.py``
fails when the generated files are stale, and
``tests/test_architecture_layers.py`` fails when the package's layering
drifts from what the page says.
"""
from __future__ import annotations

import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "architecture"
OUT = OUT_DIR / "index.html"
FIG_DIR = OUT_DIR / "figures"
DATE = "2026-12-16"
STATE = "release/0.10-last-issues → 0.10.0 · main = 0.9.7"

CHAR_W = 6.1  # px per char at 11px for label backgrounds

FIGURE_CSS = """
svg{color:#1d2630;font-family:"IBM Plex Sans","Segoe UI",system-ui,sans-serif}
.g{fill:none;stroke:#c9d1d8;stroke-dasharray:4 4;stroke-width:1}.gt{font-size:12px;font-weight:600;fill:#5b6670;letter-spacing:.02em}
.node rect{stroke:#c9d1d8;stroke-width:1}.n-lib rect{fill:#dcecec}.n-app rect{fill:#e7e3f3}.n-ext rect{fill:#fbe9d6}
.n-data rect{fill:#f1f1ec;stroke-dasharray:3 3}.n-plat rect{fill:#dfe8f4}.n-user rect{fill:#eaf0dc}
.ttl{font-size:12px;font-weight:600;fill:#1d2630}.sub{font-size:10.5px;fill:#1d2630;opacity:.85}.note{font-size:11px;fill:#5b6670}
.e{fill:none;stroke:#1d2630;stroke-width:1.3}.e-warn{fill:none;stroke:#8f001a;stroke-width:1.6}.e-opt{fill:none;stroke:#1d2630;stroke-width:1.2;stroke-dasharray:5 4}
.lb{fill:#fff;stroke:none}.el{font-size:10.5px;fill:#5b6670}
a.node-link{cursor:pointer}a.node-link:hover rect{stroke:#0f6f73;stroke-width:1.8}
"""


CHAR_W = 6.1  # px per char at 11px for label backgrounds


class Diagram:
    def __init__(self, w, h, label):
        self.w, self.h, self.label = w, h, label
        self.nodes = {}
        self.parts = []   # groups first, then edges, then nodes (z-order)
        self.edges = []
        self.boxes = []
        self.links = {}

    # ---- shapes --------------------------------------------------------
    def group(self, x, y, w, h, title, cls="g"):
        self.parts.append(
            f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="10"/>'
            f'<text class="gt" x="{x + 12}" y="{y + 18}">{escape(title)}</text>')

    def box(self, nid, x, y, w, h, lines, cls="n-lib", rx=6):
        self.nodes[nid] = (x, y, w, h)
        parts = [f'<g class="node {cls}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>']
        n = len(lines)
        lh = 14
        total = lh * n
        cy = y + h / 2 - total / 2 + 11
        for i, ln in enumerate(lines):
            c = "ttl" if i == 0 else "sub"
            parts.append(f'<text class="{c}" x="{x + w / 2}" y="{cy + i * lh:.1f}" text-anchor="middle">{escape(ln)}</text>')
        parts.append("</g>")
        self.boxes.append((nid, "".join(parts)))

    def note(self, x, y, lines, cls="note", anchor="start"):
        out = []
        for i, ln in enumerate(lines):
            out.append(f'<text class="{cls}" x="{x}" y="{y + i * 14}" text-anchor="{anchor}">{escape(ln)}</text>')
        self.boxes.append((None, "".join(out)))

    # ---- edges ---------------------------------------------------------
    def _anchor(self, nid, side, frac=0.5):
        x, y, w, h = self.nodes[nid]
        return {
            "l": (x, y + h * frac),
            "r": (x + w, y + h * frac),
            "t": (x + w * frac, y),
            "b": (x + w * frac, y + h),
        }[side]

    def edge(self, a, b, label="", fa="r", fb="l", cls="e", pa=0.5, pb=0.5,
             via=None, lab_at=None, both=False):
        p0 = self._anchor(a, fa, pa)
        p1 = self._anchor(b, fb, pb)
        pts = [p0]
        if via:
            pts += list(via)
        else:
            (x0, y0), (x1, y1) = p0, p1
            horiz_out = fa in "lr"
            horiz_in = fb in "lr"
            if horiz_out and horiz_in:
                if abs(y0 - y1) > 1:
                    mx = (x0 + x1) / 2
                    pts += [(mx, y0), (mx, y1)]
            elif not horiz_out and not horiz_in:
                if abs(x0 - x1) > 1:
                    my = (y0 + y1) / 2
                    pts += [(x0, my), (x1, my)]
            elif horiz_out and not horiz_in:
                pts += [(x1, y0)]
            else:
                pts += [(x0, y1)]
        pts.append(p1)
        d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        marker = ' marker-end="url(#ah)"' + (' marker-start="url(#ahs)"' if both else "")
        self.edges.append(f'<path class="{cls}" d="{d}"{marker}/>')
        if label:
            if lab_at is None:
                # middle of the longest segment
                best, bl = None, -1
                for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                    L = abs(ax - bx) + abs(ay - by)
                    if L > bl:
                        bl, best = L, ((ax + bx) / 2, (ay + by) / 2)
                lx, ly = best
            else:
                lx, ly = lab_at
            lines = label.split("\n")
            tw = max(len(s) for s in lines) * CHAR_W + 8
            th = 13 * len(lines) + 4
            self.edges.append(
                f'<rect class="lb" x="{lx - tw / 2:.1f}" y="{ly - th / 2:.1f}" width="{tw:.1f}" height="{th}" rx="3"/>')
            for i, s in enumerate(lines):
                self.edges.append(
                    f'<text class="el" x="{lx:.1f}" y="{ly - th / 2 + 11 + i * 13:.1f}" text-anchor="middle">{escape(s)}</text>')

    # ---- output --------------------------------------------------------
    def svg(self, standalone=False):
        defs = ('<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                '<path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor"/></marker>'
                '<marker id="ahs" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                '<path d="M 10 0 L 0 5 L 10 10 z" fill="currentColor"/></marker></defs>')
        boxes = []
        for nid, markup in self.boxes:
            href = self.links.get(nid)
            if href:
                boxes.append(f'<a class="node-link" href="{escape(href)}" target="_blank" rel="noopener"><title>{escape(href)}</title>{markup}</a>')
            else:
                boxes.append(markup)
        body = "".join(self.parts) + "".join(self.edges) + "".join(boxes)
        if standalone:
            body = f"<style>{FIGURE_CSS}</style>{body}"
        return (f'<svg viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{escape(self.label)}" '
                f'xmlns="http://www.w3.org/2000/svg">{defs}{body}</svg>')



# =====================================================================
# A. Context
# =====================================================================
A = Diagram(1180, 640, "PM4Py-UCM in its environment: who uses it, what it reads and writes, where it runs, what it stands on")
A.group(20, 20, 1140, 110, "Where it ships and runs", "g")
A.box("gh", 40, 50, 250, 60, ["GitHub: ProcessMining-uOttawa/pm4py-ucm", "repo · Actions · Pages · issues · releases"], "n-plat")
A.box("pypi", 310, 50, 190, 60, ["PyPI / TestPyPI", "0.9.7; 0.10.0 next (rc1–rc7 on GitHub)"], "n-plat")
A.box("cloud", 520, 50, 300, 60, ["Streamlit Community Cloud", "app 1: main → V6 until 0.10.0 · app 2: next → V7"], "n-plat")
A.box("pages", 840, 50, 300, 60, ["GitHub Pages", "pdoc API reference, rebuilt on each push to main"], "n-plat")

A.group(20, 150, 1140, 230, "The system and its users", "g")
A.box("py", 40, 190, 170, 70, ["Python analyst", "pip install pm4py-ucm", "scripts · Jupyter notebooks"], "n-user")
A.box("web", 40, 280, 170, 70, ["Web user", "browser only", "no code, no install"], "n-user")
A.box("lib", 300, 180, 380, 90, ["pm4py_ucm  (library, GPL-3)", "39k lines Python · 80 public names in __all__", "objects · algo · visualization · util"], "n-lib")
A.box("app", 300, 290, 380, 80, ["Web app  (web/, Streamlit)", "V7: ucm_app (53 modules) + sessions + 3 bridges", "V6 on main: one 9k-line script, retired by 0.10.0"], "n-app")
A.box("maint", 760, 190, 170, 70, ["Maintainer", "reviews, decides,", "deploys the Cloud apps"], "n-user")
A.box("cc", 760, 280, 170, 70, ["Claude Code sessions", "+ external reviews (Codex)", "write the code and PRs"], "n-user")
A.edge("py", "lib", "import pm4py_ucm", "r", "l", pa=0.5, pb=0.5)
A.edge("web", "app", "https://pm4py-ucm.streamlit.app", "r", "l")
A.edge("app", "lib", "calls the public API (and 29 modules directly)", "t", "b", pa=0.5, pb=0.5)
A.edge("cc", "gh", "PRs on main / next", "r", "b", pb=0.5, via=[(1000, 315), (1000, 140), (165, 140)], lab_at=(1000, 150))
A.edge("maint", "cloud", "creates the apps, approves PyPI", "t", "b", pa=0.5, pb=0.3)

A.group(20, 400, 560, 220, "What it reads", "g")
A.box("logs", 40, 430, 250, 80, ["Event logs", "XES / .xes.gz · CSV (+start stamp) · Excel · Parquet", "wide tables · zip · data-quality report"], "n-data")
A.box("jucm_in", 40, 530, 250, 70, ["Existing .jucm files", "jUCMNav models read back", "(read_ucm; scenario simulation)"], "n-data")
A.box("proj", 310, 430, 250, 80, ["Project files", "settings .json · bundle .zip (privacy step)", "permissions .csv · tutorial progress file"], "n-data")
A.box("samples", 310, 530, 250, 70, ["Bundled samples", "ClaimsPaymentLog · CitizenJourneys · devlog", "Procure-to-Pay · RefundProcess · IssueTracker"], "n-data")

A.group(600, 400, 560, 220, "What it writes, and who opens it", "g")
A.box("jucmnav", 620, 430, 250, 80, ["jUCMNav  (.jucm, URN Z.151)", "maps, plug-ins, components, scenarios,", "perf_* metadata; byte-stable, same layout as the PNG"], "n-ext")
A.box("bpmn", 620, 530, 250, 70, ["bpmn.io · Camunda · pm4py  (.bpmn 2.0)", "pools/lanes, call activities or inline stubs,", "heat-map colours; validated against the OMG XSD"], "n-ext")
A.box("html", 890, 430, 250, 80, ["Browser  (self-contained HTML)", "family report · dashboards · session report", "SVG / PNG with hover text; tutorial share card"], "n-ext")
A.box("code", 890, 530, 250, 70, ["Python again", "exported script / notebook that reproduces", "the session; CSV exports; filtered logs"], "n-ext")

A.group(20, 630, 1, 1, "", "g")  # no-op spacer
A.edge("logs", "lib", "", "t", "b", pa=0.6, pb=0.2, via=[(190, 410), (190, 390), (376, 390)])
A.edge("lib", "jucmnav", "", "b", "t", pa=0.8, pb=0.5, via=[(604, 390), (745, 390)])

# =====================================================================
# B. Library layering
# =====================================================================
B = Diagram(1180, 900, "The pm4py_ucm package in layers: facade, analysis, model, rendering, cross-cutting utilities, external libraries; dependency arrows point downward except three marked exceptions")
B.group(20, 20, 1140, 80, "Facade — what users import", "g")
B.box("init", 40, 45, 300, 45, ["pm4py_ucm/__init__.py", "re-exports 80 names, mirrors PM4Py's helpers"], "n-lib")
B.box("api", 360, 45, 420, 45, ["api.py — 33 functions, 1.3k lines", "discover_* · write_* · annotate_performance · compute_* · suggest_*"], "n-lib")
B.note(800, 62, ["Everything below can be reached without the facade;", "the application imports 29 of its modules directly (see diagram D)."], "note")

B.group(20, 120, 1140, 290, "Analysis — pm4py_ucm.algo", "g")
y = 150
B.box("d_ucm", 40, y, 190, 60, ["discovery.ucm", "inductive miner → UCM", "(0.2k)"], "n-lib")
B.box("d_res", 250, y, 190, 60, ["discovery.resources", "performers → components", "activity_attribute variant (0.4k)"], "n-lib")
B.box("d_var", 460, y, 210, 60, ["discovery.variants", "choice signatures · clustering · parses", "concurrency-aware variants (1.7k)"], "n-lib")
B.box("d_scn", 690, y, 220, 60, ["discovery.scenarios", "synthesis · decision mining (sklearn)", "minimizer · plain language · reports (3.7k)"], "n-lib")
B.box("d_fam", 930, y, 210, 60, ["discovery.families", "partition · advisor · split advisor", "assembly · stats · report (5.4k)"], "n-lib")
y = 235
B.box("trav", 40, y, 130, 60, ["traversal", "replay on the tree,", "aligned budget (0.8k)"], "n-lib")
B.box("perf", 178, y, 130, 60, ["performance", "overlay metrics,", "pairs on model (1.4k)"], "n-lib")
B.box("prune", 316, y, 120, 60, ["pruning", "infrequent paths", "(0.5k)"], "n-lib")
B.box("ho", 444, y, 125, 60, ["handover", "hand-over network", "along the model (0.8k)"], "n-lib")
B.box("cost", 577, y, 140, 60, ["cost · cost_model", "log costs; rates ×", "working hours (0.8k)"], "n-lib")
B.box("auth", 725, y, 140, 60, ["authorisation", "who may do what,", "against who did (0.6k)"], "n-lib")
B.box("cplx", 873, y, 115, 60, ["complexity", "cost screen", "before mining (0.4k)"], "n-lib")
B.box("sim", 996, y, 140, 60, ["scenario_traversal", "+ scenario_coverage", "simulator (1.2k)"], "n-lib")
y = 320
B.box("dash", 40, y, 1100, 70, ["dashboards — contract · catalog (25 metrics) · formula (ƒ language) · engine · suggest · view   (5.2k Python)",
                                "+ assets/dash-engine.js · dash-ui.js · dash-report.js · dash-styles.css   (6.6k JS/CSS, the same engine again for the browser — see E)"], "n-lib")

B.group(20, 430, 1140, 120, "Model — pm4py_ucm.objects.ucm   (pure Python: no third-party import anywhere in this layer)", "g")
y = 460
B.box("obj", 40, y, 170, 70, ["obj.py", "the UCM object model: maps,", "path nodes, components, stubs,", "variables, scenarios (1.3k)"], "n-lib")
B.box("conv", 225, y, 170, 70, ["conversion", "from_process_tree", "+ decomposition planner", "(1.5k)"], "n-lib")
B.box("val", 410, y, 110, 70, ["validate", "structural checks", "(0.2k)"], "n-lib")
B.box("lay", 535, y, 160, 70, ["layout", "layouter + graphviz_layouter", "coordinates for jUCMNav", "(0.8k)"], "n-lib")
B.box("imp", 710, y, 120, 70, ["importer.jucm", ".jucm → UCM", "(0.6k)"], "n-lib")
B.box("exp_j", 845, y, 140, 70, ["exporter.jucm", "UCM → .jucm, byte-stable", "definitions/references (1.3k)"], "n-lib")
B.box("exp_b", 1000, y, 140, 70, ["exporter.bpmn", "UCM → BPMN 2.0 XML", "(1.5k)"], "n-lib")

B.group(20, 570, 1140, 100, "Rendering — pm4py_ucm.visualization", "g")
y = 600
B.box("classic", 40, y, 230, 55, ["ucm.variants.classic", "Z.151 notation as a DOT graph,", "heat-map ramps, wrapping (1.2k)"], "n-lib")
B.box("svg", 290, y, 230, 55, ["ucm.svg", "SVG post-processing: hover text,", "coverage, hand-over pairs (0.9k)"], "n-lib")
B.box("grid", 540, y, 230, 55, ["ucm.stacked · ucm.family_grid", "family grids and stacks", "(1.0k)"], "n-lib")
B.box("vis", 790, y, 160, 55, ["ucm.dot · visualizer", "· parameters", "PNG/SVG entry points"], "n-lib")
B.box("vho", 970, y, 170, 55, ["handover", "network graph, colour by", "count / delay / cost (0.2k)"], "n-lib")

B.group(20, 690, 1140, 70, "Cross-cutting — pm4py_ucm.util", "g")
B.box("util", 40, 712, 1100, 38, ["timing (BusinessCalendar, WorkingHours) · timestamps (one reading policy) · data_quality (report on reading) · names · privacy (pseudonyms) · wide · case_filters · repeats · progress"], "n-lib")

B.group(20, 780, 1140, 100, "Outside the package", "g")
B.box("pm4py", 40, 808, 250, 55, ["pm4py ≥ 2.7  (extra, needed)", "XES reader · inductive miner · process trees", "tree & Petri aligners · BPMN reader"], "n-ext")
B.box("pd", 310, 808, 170, 55, ["pandas · numpy", "every log is a DataFrame"], "n-ext")
B.box("skl", 500, 808, 170, 55, ["scikit-learn", "decision trees for", "data-driven conditions"], "n-ext")
B.box("gv", 690, 808, 170, 55, ["Graphviz  (python + dot)", "every picture, and the", ".jucm layout"], "n-ext")
B.box("pil", 880, 808, 120, 55, ["Pillow", "PNG sizes"], "n-ext")
B.box("mpl", 1020, 808, 120, 55, ["matplotlib", "optional ramps"], "n-ext")

# downward arrows (layer level), drawn in the left gutter columns
B.edge("api", "d_ucm", "calls", "b", "t", pa=0.1, pb=0.5)
B.edge("api", "d_fam", "", "b", "t", pa=0.9, pb=0.5)
B.edge("d_ucm", "trav", "", "b", "t")
B.edge("d_fam", "sim", "", "b", "t", pa=0.5, pb=0.5)
B.edge("trav", "obj", "builds / walks the UCM", "b", "t", pa=0.5, pb=0.5)
B.edge("sim", "exp_b", "", "b", "t", pa=0.5, pb=0.5)
B.edge("conv", "classic", "renders", "b", "t", pa=0.5, pb=0.5)
B.edge("classic", "util", "", "b", "t")
B.edge("util", "pm4py", "", "b", "t", pa=0.1, pb=0.5)
B.edge("util", "gv", "", "b", "t", pa=0.7, pb=0.5)
# the exceptions, upward
B.edge("lay", "classic", "layout via the DOT render (by design: .jucm = PNG layout)", "b", "t", pa=0.2, pb=0.9, cls="e-warn", lab_at=(560, 585))
B.edge("exp_b", "grid", "heat ramps", "b", "t", pa=0.5, pb=0.9, cls="e-warn", lab_at=(1000, 585))
B.edge("d_fam", "vis", "families.report draws", "r", "r", pa=0.9, pb=0.5, cls="e-warn", via=[(1150, 204), (1150, 627.5)], lab_at=(1090, 410))
B.edge("svg", "perf", "rendering reads metric names and networks", "t", "b", pa=0.5, pb=0.5, cls="e-warn", via=[(405, 580), (405, 420), (243, 420)], lab_at=(405, 417))
B.edge("cplx", "api", "complexity imports the facade", "t", "b", pa=0.5, pb=0.98, cls="e-warn", via=[(930.5, 225), (920, 225), (920, 106), (771.6, 106)], lab_at=(850, 106))

# =====================================================================
# C. Pipeline
# =====================================================================
C = Diagram(1240, 820, "How an event log becomes models, scenarios, families, a hand-over network and dashboards: the flow through the library")
C.group(20, 20, 1200, 120, "1 · Prepare and mine one model", "g")
y = 50
C.box("log", 40, y, 120, 60, ["Event log", "XES · CSV · Excel", "Parquet · wide · zip"], "n-data")
C.box("read", 180, y, 140, 60, ["Read & map", "timestamps, wide → long,", "data-quality report"], "n-app")
C.box("clean", 340, y, 170, 60, ["Clean (whole cases)", "filters · case_filters · repeats", "privacy · cost_model · calendar"], "n-lib")
C.box("screen", 530, y, 120, 60, ["Screen", "complexity: will it", "mine in time?"], "n-lib")
C.box("im", 670, y, 130, 60, ["pm4py inductive", "miner", "(noise threshold)"], "n-ext")
C.box("tree", 820, y, 90, 60, ["Process", "tree"], "n-data")
C.box("prune", 930, y, 120, 60, ["Prune", "infrequent paths", "keep or drop cases"], "n-lib")
C.box("conv", 1070, y, 130, 60, ["Convert to UCM", "+ decomposition plan", "(root map + plug-ins)"], "n-lib")
for a, b in [("log", "read"), ("read", "clean"), ("clean", "screen"), ("screen", "im"), ("im", "tree"), ("tree", "prune"), ("prune", "conv")]:
    C.edge(a, b)

C.group(20, 160, 1200, 120, "2 · Enrich the model and export it", "g")
y = 190
C.box("ucm", 40, y, 90, 60, ["UCM", "object"], "n-data")
C.box("bind", 150, y, 160, 60, ["Bind performers", "discover_resources →", "components (swim-lanes)"], "n-lib")
C.box("replay", 330, y, 200, 60, ["Replay the log on the tree", "traversal: fitting cases exact,", "others aligned under a budget"], "n-lib")
C.box("annot", 550, y, 190, 60, ["Annotate performance", "frequency · time · cost · performers", "→ perf_* metadata on nodes/arcs"], "n-lib")
C.box("o_jucm", 770, y, 130, 60, [".jucm", "jUCMNav opens it", "same layout as PNG"], "n-ext")
C.box("o_bpmn", 920, y, 130, 60, [".bpmn 2.0", "bpmn.io / Camunda", "pm4py.read_bpmn"], "n-ext")
C.box("o_svg", 1070, y, 130, 60, ["SVG / PNG", "classic notation, heat-map,", "hover text, coverage paint"], "n-ext")
C.edge("conv", "ucm", "", "b", "t", via=[(1135, 150), (85, 150)])
C.edge("ucm", "bind"); C.edge("bind", "replay", "log + tree"); C.edge("replay", "annot"); C.edge("annot", "o_jucm")
C.edge("o_jucm", "o_bpmn", "", "r", "l"); C.edge("o_bpmn", "o_svg", "", "r", "l")

C.group(20, 300, 1200, 120, "3 · Scenarios (variant- or data-driven), simulated the way jUCMNav does", "g")
y = 330
C.box("sig", 40, y, 190, 60, ["Choice signatures", "one per path through the tree,", "concurrency-aware; cluster variants"], "n-lib")
C.box("dm", 250, y, 180, 60, ["Decision mining", "per OR-fork decision trees", "(sklearn) → minimal expressions"], "n-lib")
C.box("synth", 450, y, 200, 60, ["Synthesis into the UCM", "ScenarioDefs, variables, loop", "counters; conditions in words"], "n-lib")
C.box("simu", 670, y, 200, 60, ["Simulator", "scenario_traversal: tokens, hit", "counts, the four problem kinds"], "n-lib")
C.box("cov", 890, y, 180, 60, ["Coverage & A/B", "what a scenario walked;", "two side by side; paint the SVG"], "n-lib")
C.box("vlog", 1090, y, 110, 60, ["Filtered log", "the chosen", "variants, as XES"], "n-ext")
C.edge("tree", "sig", "", "b", "t", via=[(865, 145), (30, 145), (30, 290), (135, 290)])
C.edge("sig", "dm"); C.edge("dm", "synth"); C.edge("synth", "simu"); C.edge("simu", "cov"); C.edge("cov", "vlog")

C.group(20, 440, 1200, 120, "4 · Families and split models: one process compared across case attributes", "g")
y = 470
C.box("adv", 40, y, 210, 60, ["Which attribute?", "partition advisor ranks them;", "split advisor says split / family / weak"], "n-lib")
C.box("part", 270, y, 160, 60, ["Partition", "1–2 attributes, bins,", "min cases → cells"], "n-lib")
C.box("cells", 450, y, 200, 60, ["Mine every cell", "rows 1–2 again per cell,", "same miner, same replay"], "n-lib")
C.box("asm", 670, y, 220, 60, ["Assemble", "umbrella map with dynamic stubs, or", "split root map with one stub per value"], "n-lib")
C.box("fstats", 910, y, 150, 60, ["Family statistics", "per cell: cases, time, cost,", "activities, variants"], "n-lib")
C.box("frep", 1080, y, 120, 60, ["HTML report", "+ grid SVG, Compare", "view, BPMN zip"], "n-ext")
C.edge("adv", "part"); C.edge("part", "cells"); C.edge("cells", "asm"); C.edge("asm", "fstats"); C.edge("fstats", "frep")

C.group(20, 580, 580, 110, "5 · Organisation", "g")
y = 610
C.box("hon", 40, y, 175, 60, ["Hand-over of work", "along the replayed model,", "self-loops folded"], "n-lib")
C.box("hnet", 225, y, 185, 60, ["Network and profile", "by count / delay / cost;", "one pair drawn on the model"], "n-lib")
C.box("auth", 420, y, 165, 60, ["Authorisation check", "who may do what (roles,", "people) vs who did it"], "n-lib")
C.edge("replay", "hon", "aligned paths", "b", "t", pa=0.2, pb=0.5, via=[(370, 290), (14, 290), (14, 598), (127.5, 598)], lab_at=(230, 290))
C.edge("hon", "hnet")

C.group(620, 580, 600, 110, "6 · Dashboards  (detail in E)", "g")
C.box("fact", 640, y, 200, 60, ["Fact table", "one row per case: durations,", "costs, hand-overs, attributes"], "n-lib")
C.box("eng", 860, y, 160, 60, ["Engine", "metrics · filters · segments", "· targets · suggestions"], "n-lib")
C.box("dhtml", 1040, y, 160, 60, ["Dashboard HTML", "the app's view and the", "exported report are the same"], "n-ext")
C.edge("fact", "eng"); C.edge("eng", "dhtml")
C.edge("hnet", "fact", "per-case hand-over figures", "b", "b", via=[(317.5, 682), (740, 682)], lab_at=(530, 682))
C.note(40, 720, ["The four pieces of shared data (the event log, the process tree, the UCM and the replay) are what every row has in common. Rows 3 to 6 are optional and independent of one another;",
                 "each corresponds to one or two public functions and to a view of the web application. 'Read & map' belongs to the application and to the exported script, which share one timestamp policy (util.timestamps).",
                 "The business calendar and the cost model are applied in the 'Clean' step, so every later figure is already expressed on the chosen clock and in the chosen currency."], "note")

# =====================================================================
# D. Web app V7
# =====================================================================
D = Diagram(1180, 840, "The web app V7 as released in 0.10.0: browser islands and bridges, the Streamlit server with the ucm_app package (a short script, views, windows, guidance and data modules) and the Streamlit-free sessions package, the library underneath, and the files it exchanges")
D.group(20, 20, 1140, 150, "Browser", "g")
D.box("fe", 40, 50, 220, 100, ["Streamlit front-end", "rail (Open…, Save…, Log columns…,", "Overlay…, Cost model…, Calendar…)", "view bar · 5 views · 13 windows", "🧭 Next steps · Tutorial"], "n-app")
D.box("isvg", 280, 50, 220, 100, ["SVG viewer island (st.iframe)", "zoom, wheel hand-off to the page,", "styled hover box (#pm-tip),", "click-to-highlight a performer,", "one hand-over drawn on the model"], "n-app")
D.box("idash", 520, 50, 240, 100, ["Dashboards island (st.iframe)", "dash-engine.js + dash-ui.js", "widgets and registry kept in", "localStorage: pm4py-ucm:dash:<hash>", "pins arrive from the Model view"], "n-app")
D.box("ls", 780, 50, 160, 100, ["localStorage", "dashboards registry", "recent projects", "tutorial progress", "never on the server"], "n-data")
D.box("br", 960, 50, 180, 100, ["Three invisible bridges", "dashboards · recent · tutorial", "declared components, same origin,", "postMessage by hand,", "no build step"], "n-app")
D.edge("idash", "ls", "", "r", "l", both=True); D.edge("br", "ls", "read on save,\nwrite once on resume", "l", "r", both=True, lab_at=(950, 178))

D.group(20, 190, 1140, 440, "Streamlit server (Python) — web/ucm_app: 53 modules, 24k lines", "g")
D.box("launch", 40, 220, 220, 60, ["streamlit_app_v7.py", "launcher: runs app.py with runpy,", "drops stale ucm_app modules"], "n-app")
D.box("appy", 40, 300, 220, 150, ["ucm_app/app.py — 1.6k lines", "re-run on every click: reads the", "rail, opens the log, mines the", "model, then hands each view and", "window a record (inputs.OpenLog", "+ its own Inputs); no module", "imports it (test_app_size)"], "n-app")
D.box("hel1", 290, 220, 250, 70, ["Views — one module each", "model_ui · scenarios_ui · family_ui ·", "organisation_ui (hand-over on the", "model, authorisation) · dashboards_ui"], "n-app")
D.box("hel2", 290, 300, 250, 70, ["Windows — 13 st.dialog modules", "rail_ui · projects_ui (Open…, Save…,", "privacy step, export check) · filter ·", "columns · costs · calendar · authorisation"], "n-app")
D.box("hel3", 290, 380, 250, 70, ["Guidance and learning", "guide (47 rules) · guide_ui · tips ·", "tutorial_* (missions, facts, progress,", "share card) · quality_ui (data quality)"], "n-app")
D.box("hel4", 290, 460, 250, 70, ["Data and mining", "logio · tables · logdata · mining ·", "state · windows (draft → Apply) ·", "views registry · ui · assets · bridges"], "n-app")
D.box("hel5", 290, 540, 250, 70, ["Streamlit-free helpers (26 modules)", "filterwin · costwin · calwin · authwin ·", "decomp · wide · hosting · family_id ·", "guide and tutorial logic; tested headless"], "n-app")
D.box("sess", 570, 220, 300, 140, ["web/sessions  (Streamlit-free)", "schema v2 (ProjectDoc, LogRef)", "registry: 44 Params, gathered/restored", "from the Param's widget key + bind", "io · bundle · privacy (pseudonym maps,", "permissions, export check) · dashboards", "codegen → script + notebook"], "n-app")
D.box("cache", 570, 380, 260, 66, ["Cache = Streamlit's st.cache_data", "83 cached functions, most in logdata,", "mining and family_ui, keyed on file", "hash + filter + settings (cache_audit)"], "n-lib")
D.box("lib", 570, 480, 300, 130, ["pm4py_ucm  (diagram B)", "public API + 29 modules imported directly:", "util (timing, timestamps, privacy, names,", "data_quality, wide, …), algo (performance,", "cost_model, authorisation, traversal,", "scenarios, families, dashboards), the", "visualization modules, the .jucm exporter"], "n-lib")
D.box("rt", 900, 220, 240, 110, ["Runtime", "Streamlit ≥ 1.68 < 2 · pm4py", "openpyxl · pyarrow (extras)", "Graphviz dot binary (packages.txt)", "Python 3.11 – 3.14"], "n-ext")
D.box("deploy", 900, 350, 240, 260, ["Deployments", "Cloud app 1: branch main,", "   web/streamlit_app.py shim → V6,", "   V7 from the 0.10.0 cut-over", "Cloud app 2: branch next → V7", "   (auto-redeploy on push)", "local: streamlit run …", "   PM4Py-UCM.bat on Windows", "upload cap: 75 MB on Cloud, 1 GB local", "(hosting.py detects the Cloud)", "self-hosting: docs/deployment.md"], "n-plat")
D.edge("launch", "appy", "", "b", "t")
D.edge("appy", "hel1", "", "r", "l", pa=0.1, pb=0.5)
D.edge("appy", "hel2", "", "r", "l", pa=0.3, pb=0.5)
D.edge("appy", "hel3", "", "r", "l", pa=0.5, pb=0.5)
D.edge("appy", "hel4", "", "r", "l", pa=0.7, pb=0.5)
D.edge("appy", "hel5", "", "r", "l", pa=0.9, pb=0.5)
D.edge("hel4", "cache", "", "r", "l", pa=0.2, pb=0.8)
D.edge("appy", "sess", "gather / restore,\nsave, export", "t", "l", pa=0.5, pb=0.3, via=[(150, 180), (560, 180), (560, 262)], lab_at=(430, 180))
D.edge("hel4", "lib", "", "r", "l", pa=0.8, pb=0.2, via=[(555, 516), (555, 506)])
D.edge("sess", "lib", "codegen emits\ncalls to", "b", "t", pa=0.933, pb=0.933, cls="e-opt", lab_at=(850, 463))
D.edge("fe", "launch", "every click = one rerun", "b", "t", pa=0.5, pb=0.5)

D.group(20, 650, 1140, 170, "Files exchanged", "g")
D.box("f1", 40, 680, 200, 60, ["Project settings .json", "44 parameters + dashboards +", "the log's name and hash"], "n-data")
D.box("f2", 260, 680, 200, 60, ["Bundle .zip", "settings + the log (pseudonymised", "when privacy is on)"], "n-data")
D.box("f3", 480, 680, 200, 60, ["Python script / notebook", "reproduces the session; exits", "non-zero on a breached target"], "n-data")
D.box("f4", 700, 680, 220, 60, ["Downloads", ".jucm · .bpmn · .svg · .png · .csv", "family report · dashboard .html"], "n-data")
D.box("f5", 940, 680, 200, 60, ["Small files of the app", ".wide.json layout · permissions .csv", "tutorial progress · share card .png"], "n-data")
D.note(40, 770, ["The whole picture rests on one rule. Streamlit re-runs app.py from top to bottom on every click, so every expensive step is a cached function keyed on its inputs,",
                 "and every setting lives in a plain session key rather than a widget key, so that a closed window or a switched view cannot lose it. The drift guards among the tests enforce both halves of the rule."], "note")

# =====================================================================
# E. Dashboards
# =====================================================================
E = Diagram(1000, 420, "The dashboards subsystem: one data contract, one widget-spec language, two engines (Python and JavaScript) pinned together by a parity test, one HTML that is both the app's view and the exported report")
E.box("src", 20, 40, 180, 80, ["Inputs", "filtered log · replay paths ·", "hand-over network · cost columns", "· business calendar"], "n-data")
E.box("contract", 230, 40, 220, 80, ["contract.build_fact_table", "FactTable: one row per case, typed", "buffers (durations, working time, cost,", "hand-overs, behaviour variant, bins)"], "n-lib")
E.box("payload", 480, 40, 150, 80, ["JSON payload", "CONTRACT_VERSION", "shipped to the browser"], "n-data")
E.box("cat", 660, 40, 320, 80, ["catalog (25 metrics) + formula (ƒ language)", "what a widget can measure, with params,", "aggregations, result types (time, cost, count)"], "n-lib")
E.box("spec", 660, 150, 320, 60, ["Widget spec JSON", "metric · params · agg · filter · segment", "(rows × cols axes) · viz · target"], "n-data")
E.box("pye", 230, 150, 200, 70, ["engine.py  (Python)", "per-case values, filters, segments,", "aggregation, targets, scorecard"], "n-lib")
E.box("jse", 480, 150, 150, 70, ["dash-engine.js", "the same engine", "in the browser"], "n-app")
E.box("sug", 20, 150, 180, 70, ["suggest.py", "proposes whole dashboards", "from the log (tier 1 rules)"], "n-lib")
E.box("view", 230, 260, 400, 70, ["view.py → one self-contained HTML", "dash-ui.js (composer, charts), dash-report.js,", "dash-styles.css; same file in the app's island and as the export"], "n-lib")
E.box("parity", 660, 260, 320, 70, ["tests/test_dashboards.py  (2.8k lines)", "Python and JS engines must return the same", "widget structure for the same spec and payload"], "n-plat")
E.box("sessd", 20, 260, 180, 70, ["sessions.dashboards", "versioned envelope so a", "project carries its dashboards"], "n-app")
E.edge("src", "contract"); E.edge("contract", "payload"); E.edge("payload", "jse", "", "b", "t")
E.edge("contract", "pye", "", "b", "t"); E.edge("cat", "spec", "", "b", "t")
E.edge("spec", "pye", "", "l", "r", pb=0.5, pa=0.5, lab_at=None)
E.edge("spec", "jse", "", "l", "r", via=[(645, 180), (645, 185)])
E.edge("sug", "pye", "writes specs", "r", "l", lab_at=(215, 172))
E.edge("pye", "view", "", "b", "t", pa=0.5, pb=0.3); E.edge("jse", "view", "", "b", "t", pa=0.5, pb=0.8)
E.edge("parity", "pye", "", "t", "r", pa=0.1, pb=0.9, cls="e-warn", via=[(692, 240), (692, 213)])
E.edge("parity", "jse", "", "t", "b", pa=0.4, pb=0.9, cls="e-warn", via=[(788, 240), (788, 235), (615, 235)])
E.edge("sessd", "view", "", "r", "l", pb=0.5, cls="e-opt")
E.note(20, 370, ["There are two engines because the embedded frame must recompute as the user composes widgets, without a round trip to the server, and the exported HTML must work offline;",
                 "the Python engine, for its part, provides the same numbers to the exported script and to the tests. The cost is that every metric is written twice, which the parity test polices."], "note")

# =====================================================================
# F. Delivery and quality
# =====================================================================
F = Diagram(1180, 640, "How the code ships: two branches, four CI jobs on every pull request, docs and PyPI on events, Streamlit Cloud following each branch, and the local gates and drift guards that hold docs, app and library together")
F.group(20, 20, 400, 150, "Branches", "g")
F.box("main", 40, 50, 170, 100, ["main — the 0.9 line", "0.9.7 on PyPI, V6 app live;", "takes 0.10.0 and V7", "at the cut-over, after", "the ICPM demo review"], "n-plat")
F.box("next", 240, 50, 170, 100, ["next — the V7 line", "rc1–rc7 as GitHub pre-releases;", "release/0.10-last-issues", "(#346, #348–#351) → 0.10.0", "umbrellas #195, #305"], "n-plat")
F.edge("main", "next", "main → next only", "r", "l", lab_at=(225, 160))

F.group(440, 20, 720, 150, "On every pull request (tests.yml)", "g")
F.box("ci1", 460, 50, 160, 100, ["pytest matrix", "Python 3.11 · 3.12 · 3.13", "· 3.14, pandas 2 and 3", "the whole suite", "(tests/README.md)"], "n-plat")
F.box("ci2", 640, 50, 150, 100, ["V7 app starts", "the deployment's", "requirements, then", "streamlit run and a", "health check"], "n-plat")
F.box("ci3", 810, 50, 160, 100, ["Browser journeys", "Playwright: Chromium,", "Firefox, WebKit", "tests/browser, screenshots", "kept on failure"], "n-plat")
F.box("ci4", 990, 50, 150, 100, ["safari.yml · parity.yml", "real Safari on macOS;", "app = bundle = script", "on 13 fixtures; PR labels", "safari / parity, releases"], "n-plat")

F.group(20, 190, 1140, 130, "On events", "g")
F.box("ev1", 40, 220, 260, 80, ["push to main → docs.yml", "pdoc over every submodule →", "GitHub Pages (API reference)"], "n-plat")
F.box("ev2", 320, 220, 280, 80, ["release published → publish.yml", "build, twine check --strict, upload to PyPI;", "workflow_dispatch → TestPyPI"], "n-plat")
F.box("ev3", 620, 220, 250, 80, ["push to a branch → Streamlit Cloud", "app 1 follows main, app 2 follows next", "(a reboot is the maintainer's action)"], "n-plat")
F.box("ev4", 890, 220, 250, 80, ["release skill (.claude/skills/release)", "readiness → versions → changelog → PR → tag", "→ PyPI gate; constraints.yml pins each release"], "n-plat")

F.group(20, 340, 560, 190, "Local gates (tools/)", "g")
F.box("t1", 40, 370, 250, 60, ["release_check.py", "versions agree, changelog, tag free,", "clean main, bandit (SAST) clean"], "n-app")
F.box("t2", 310, 370, 250, 60, ["run_notebooks.py · benchmark.py", "the 6 notebooks re-execute before a release;", "a whole task timed by log shape, vs a baseline"], "n-app")
F.box("t3", 40, 450, 250, 60, ["cache_audit.py · layout_check.py", "cache-key drift; every view captured", "at 1440 / 1024 / 390 px (Playwright)"], "n-app")
F.box("t4", 310, 450, 250, 60, ["guide_journey_ucm.py · curriculum.py", "Next-steps journey as a .jucm; missions,", "exercises, capabilities; page generators"], "n-app")

F.group(600, 340, 560, 190, "Drift guards: tests that hold documents, app and library together", "g")
F.box("g1", 620, 370, 250, 60, ["release · layers · pages · app size", "versions agree, ten upward imports frozen,", "overviews fresh, app.py under its ceiling"], "n-app")
F.box("g2", 890, 370, 250, 60, ["test_session_param_drift", "every cfg_ widget / draft key is a", "registry Param or listed NOT_PERSISTED"], "n-app")
F.box("g3", 620, 450, 250, 60, ["test_metric_validation · test_cost", "hand-computed expectations against", "docs/metrics.md (the contract)"], "n-app")
F.box("g4", 890, 450, 250, 60, ["parity · XSD · notebooks · export check", "Python = JS; app = bundle = script; BPMN vs", "the OMG schema; every feature in a notebook"], "n-app")

F.group(20, 550, 1140, 70, "Reviews", "g")
F.box("rv", 40, 575, 1100, 35, ["Claude Code builds in sessions; the maintainer reviews the running app and decides; external (Codex) reviews of pre-releases and review bundles become fixes"], "n-user")


# ---- every box opens its source in a new tab ---------------------------------
GH = "https://github.com/ProcessMining-uOttawa/pm4py-ucm"
TR = GH + "/tree/main/"
BL = GH + "/blob/main/"
A.links.update({
    "gh": GH, "pypi": "https://pypi.org/project/pm4py-ucm/", "cloud": "https://pm4py-ucm.streamlit.app/",
    "pages": "https://processmining-uottawa.github.io/pm4py-ucm/",
    "py": BL + "README.md#quick-tour", "web": BL + "web/README.md", "lib": TR + "pm4py_ucm", "app": TR + "web",
    "maint": GH + "/pulls?q=is%3Apr+is%3Amerged", "cc": BL + "HANDOFF.md",
    "logs": BL + "web/README.md#1--pick-or-upload-a-log", "jucm_in": BL + "README.md#read-an-existing-jucmnav-file",
    "proj": BL + "docs/sessions.md", "samples": TR + "web/samples",
    "jucmnav": "https://github.com/JUCMNAV/projetseg-update", "bpmn": "https://bpmn.io/",
    "html": BL + "docs/dashboards.md", "code": BL + "docs/code_export.md",
})
B.links.update({
    "init": BL + "pm4py_ucm/__init__.py", "api": BL + "pm4py_ucm/api.py",
    "d_ucm": TR + "pm4py_ucm/algo/discovery/ucm", "d_res": TR + "pm4py_ucm/algo/discovery/resources",
    "d_var": TR + "pm4py_ucm/algo/discovery/variants", "d_scn": TR + "pm4py_ucm/algo/discovery/scenarios",
    "d_fam": TR + "pm4py_ucm/algo/discovery/families", "trav": BL + "pm4py_ucm/algo/traversal.py",
    "perf": BL + "pm4py_ucm/algo/performance.py", "prune": BL + "pm4py_ucm/algo/pruning.py",
    "ho": BL + "pm4py_ucm/algo/handover.py", "cost": BL + "pm4py_ucm/algo/cost_model.py", "auth": BL + "pm4py_ucm/algo/authorisation.py",
    "cplx": BL + "pm4py_ucm/algo/complexity.py", "sim": BL + "pm4py_ucm/algo/scenario_traversal.py",
    "dash": TR + "pm4py_ucm/algo/dashboards", "obj": BL + "pm4py_ucm/objects/ucm/obj.py",
    "conv": TR + "pm4py_ucm/objects/ucm/conversion", "val": BL + "pm4py_ucm/objects/ucm/validate.py",
    "lay": TR + "pm4py_ucm/objects/ucm/layout", "imp": BL + "pm4py_ucm/objects/ucm/importer/variants/jucm.py",
    "exp_j": BL + "pm4py_ucm/objects/ucm/exporter/variants/jucm.py", "exp_b": BL + "pm4py_ucm/objects/ucm/exporter/variants/bpmn.py",
    "classic": BL + "pm4py_ucm/visualization/ucm/variants/classic.py", "svg": BL + "pm4py_ucm/visualization/ucm/svg.py",
    "grid": BL + "pm4py_ucm/visualization/ucm/family_grid.py", "vis": BL + "pm4py_ucm/visualization/ucm/visualizer.py",
    "vho": BL + "pm4py_ucm/visualization/handover.py", "util": TR + "pm4py_ucm/util",
    "pm4py": "https://github.com/process-intelligence-solutions/pm4py", "pd": "https://pandas.pydata.org/",
    "skl": "https://scikit-learn.org/", "gv": "https://graphviz.org/", "pil": "https://python-pillow.org/", "mpl": "https://matplotlib.org/",
})
C.links.update({
    "log": BL + "web/README.md#1--pick-or-upload-a-log", "read": BL + "web/ucm_app/logio.py", "clean": TR + "pm4py_ucm/util",
    "screen": BL + "pm4py_ucm/algo/complexity.py", "im": "https://github.com/process-intelligence-solutions/pm4py",
    "tree": BL + "README.md#process-tree--ucm-mapping", "prune": BL + "docs/infrequent_paths.md",
    "conv": TR + "pm4py_ucm/objects/ucm/conversion", "ucm": BL + "docs/ucm_class_diagram.svg",
    "bind": TR + "pm4py_ucm/algo/discovery/resources", "replay": BL + "pm4py_ucm/algo/traversal.py",
    "annot": BL + "pm4py_ucm/algo/performance.py", "o_jucm": BL + "pm4py_ucm/objects/ucm/exporter/variants/jucm.py",
    "o_bpmn": BL + "docs/bpmn_export.md", "o_svg": BL + "pm4py_ucm/visualization/ucm/svg.py",
    "sig": BL + "pm4py_ucm/algo/discovery/variants/choice_signature.py", "dm": BL + "pm4py_ucm/algo/discovery/scenarios/decision_mining.py",
    "synth": BL + "pm4py_ucm/algo/discovery/scenarios/synthesis.py", "simu": BL + "pm4py_ucm/algo/scenario_traversal.py",
    "cov": BL + "docs/scenario_simulation.md", "vlog": BL + "pm4py_ucm/algo/discovery/variants/clustering.py",
    "adv": BL + "pm4py_ucm/algo/discovery/families/advisor.py", "part": BL + "pm4py_ucm/algo/discovery/families/partition.py",
    "cells": BL + "pm4py_ucm/algo/discovery/families/algorithm.py", "asm": BL + "pm4py_ucm/algo/discovery/families/assembly.py",
    "fstats": BL + "pm4py_ucm/algo/discovery/families/stats.py", "frep": BL + "pm4py_ucm/algo/discovery/families/report.py",
    "hon": BL + "pm4py_ucm/algo/handover.py", "hnet": BL + "pm4py_ucm/visualization/handover.py", "auth": BL + "pm4py_ucm/algo/authorisation.py",
    "fact": BL + "pm4py_ucm/algo/dashboards/contract.py", "eng": BL + "pm4py_ucm/algo/dashboards/engine.py", "dhtml": BL + "pm4py_ucm/algo/dashboards/view.py",
})
D.links.update({
    "fe": BL + "web/README.md", "isvg": BL + "web/ucm_app/app.py", "idash": TR + "pm4py_ucm/algo/dashboards/assets",
    "ls": BL + "web/recent_bridge/__init__.py", "br": TR + "web/dashboards_bridge",
    "launch": BL + "web/streamlit_app_v7.py", "appy": BL + "web/ucm_app/app.py", "hel1": BL + "web/ucm_app/model_ui.py",
    "hel2": BL + "web/ucm_app/projects_ui.py", "hel3": BL + "docs/tutorial.md", "hel4": BL + "web/ucm_app/mining.py",
    "hel5": BL + "web/ucm_app/filterwin.py",
    "sess": TR + "web/sessions", "cache": BL + "tools/cache_audit.py", "lib": TR + "pm4py_ucm",
    "rt": BL + "web/requirements.txt", "deploy": BL + "docs/deployment.md",
    "f1": BL + "docs/sessions.md", "f2": BL + "docs/privacy.md", "f3": BL + "docs/code_export.md",
    "f4": BL + "web/README.md#5--model", "f5": BL + "docs/tutorial.md",
})
E.links.update({
    "src": BL + "docs/dashboards.md", "contract": BL + "pm4py_ucm/algo/dashboards/contract.py", "payload": BL + "docs/dashboards.md",
    "cat": BL + "pm4py_ucm/algo/dashboards/catalog.py", "spec": BL + "docs/dashboards.md", "pye": BL + "pm4py_ucm/algo/dashboards/engine.py",
    "jse": BL + "pm4py_ucm/algo/dashboards/assets/dash-engine.js", "sug": BL + "pm4py_ucm/algo/dashboards/suggest.py",
    "view": BL + "pm4py_ucm/algo/dashboards/view.py", "parity": BL + "tests/test_dashboards.py", "sessd": BL + "web/sessions/dashboards.py",
})
F.links.update({
    "main": GH + "/tree/main", "next": GH + "/tree/next",
    "ci1": BL + ".github/workflows/tests.yml", "ci2": BL + "tests/test_v7_smoke.py", "ci3": TR + "tests/browser", "ci4": BL + ".github/workflows/safari.yml",
    "ev1": BL + ".github/workflows/docs.yml", "ev2": BL + ".github/workflows/publish.yml", "ev3": "https://pm4py-ucm.streamlit.app/",
    "ev4": BL + ".claude/skills/release/SKILL.md",
    "t1": BL + "tools/release_check.py", "t2": BL + "tools/benchmark.py", "t3": BL + "tools/layout_check.py", "t4": BL + "tools/goals_page.py",
    "g1": BL + "tests/test_architecture_layers.py", "g2": BL + "tests/test_session_param_drift.py",
    "g3": BL + "tests/test_metric_validation.py", "g4": BL + "tests/test_parity.py", "rv": BL + "HANDOFF.md",
})
for _d in (A, B, C, D, E, F):
    for _k in _d.links:
        assert _k in _d.nodes, (_d.label[:30], _k)

# =====================================================================
# page
# =====================================================================
CSS = """
:root{
  /* slate neutrals biased to the teal accent; garnet is the app's own primary (#8f001a), used for the arrows that mark drift */
  --bg:#f6f7f8; --fg:#1d2630; --muted:#5b6670; --line:#c9d1d8; --panel:#ffffff;
  --accent:#0f6f73; --warn:#8f001a;
  --c-lib:#dcecec; --c-app:#e7e3f3; --c-ext:#fbe9d6; --c-data:#f1f1ec; --c-plat:#dfe8f4; --c-user:#eaf0dc;
  --display:"IBM Plex Serif", Georgia, serif; --body:"IBM Plex Sans", "Segoe UI", system-ui, sans-serif; --mono:"IBM Plex Mono", Consolas, monospace;
  /* layout: one reading column of prose (65ch) above each full-width figure; figures scroll sideways on narrow screens */
}
@media (prefers-color-scheme: dark){ :root:not([data-theme="light"]){
  --bg:#141a1f; --fg:#e6ebef; --muted:#9aa6b1; --line:#3a4650; --panel:#1b232a;
  --accent:#5fc3c6; --warn:#ff7a8e;
  --c-lib:#1f3a3c; --c-app:#2b2744; --c-ext:#4a3520; --c-data:#2a2d2a; --c-plat:#243447; --c-user:#2f3a1f; color-scheme:dark; }}
:root[data-theme="dark"]{
  --bg:#141a1f; --fg:#e6ebef; --muted:#9aa6b1; --line:#3a4650; --panel:#1b232a;
  --accent:#5fc3c6; --warn:#ff7a8e;
  --c-lib:#1f3a3c; --c-app:#2b2744; --c-ext:#4a3520; --c-data:#2a2d2a; --c-plat:#243447; --c-user:#2f3a1f; color-scheme:dark; }
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--fg);font-family:var(--body);font-size:16px;line-height:1.5}
main{max-width:1240px;margin:0 auto;padding:32px 20px 80px}
h1{font-family:var(--display);font-weight:600;font-size:2rem;margin:0 0 4px;text-wrap:balance}
h2{font-family:var(--display);font-weight:600;font-size:1.45rem;margin:56px 0 8px;text-wrap:balance;border-top:1px solid var(--line);padding-top:24px}
h3{font-size:1.05rem;margin:28px 0 6px}
p,li{max-width:68ch}
.lede{color:var(--muted);margin:0 0 20px}
.kicker{font-family:var(--mono);font-size:.8rem;color:var(--accent);letter-spacing:.04em;text-transform:uppercase}
code{font-family:var(--mono);font-size:.88em;background:var(--panel);border:1px solid var(--line);border-radius:3px;padding:0 4px}
figure{margin:16px 0 8px;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px;overflow-x:auto}
figure svg{display:block;min-width:720px;width:100%;height:auto;color:var(--fg);font-family:var(--body)}
figcaption{font-size:.9rem;color:var(--muted);margin-top:8px;max-width:none}
/* diagram classes */
.g{fill:none;stroke:var(--line);stroke-dasharray:4 4;stroke-width:1}
.gt{font-size:12px;font-weight:600;fill:var(--muted);letter-spacing:.02em}
.node rect{stroke:var(--line);stroke-width:1}
.n-lib rect{fill:var(--c-lib)} .n-app rect{fill:var(--c-app)} .n-ext rect{fill:var(--c-ext)}
.n-data rect{fill:var(--c-data);stroke-dasharray:3 3} .n-plat rect{fill:var(--c-plat)} .n-user rect{fill:var(--c-user)}
.ttl{font-size:12px;font-weight:600;fill:var(--fg)} .sub{font-size:10.5px;fill:var(--fg);opacity:.85}
.note{font-size:11px;fill:var(--muted)}
.e{fill:none;stroke:currentColor;stroke-width:1.3} .e-warn{fill:none;stroke:var(--warn);stroke-width:1.6}
.e-opt{fill:none;stroke:currentColor;stroke-width:1.2;stroke-dasharray:5 4}
.lb{fill:var(--panel);stroke:none} .el{font-size:10.5px;fill:var(--muted)}
a.node-link{cursor:pointer} a.node-link:hover rect,a.node-link:focus rect{stroke:var(--accent);stroke-width:1.8} a.node-link:focus{outline:none}
/* legend */
.legend{display:flex;flex-wrap:wrap;gap:10px 18px;font-size:.85rem;color:var(--muted);margin:10px 0 0}
.legend span{display:inline-flex;align-items:center;gap:6px}
.sw{width:18px;height:12px;border:1px solid var(--line);border-radius:3px;display:inline-block}
/* tables */
table{border-collapse:collapse;width:100%;font-size:.92rem;margin:12px 0}
th,td{border-bottom:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
th{font-size:.8rem;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
td.num{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.pill{display:inline-block;font-size:.75rem;padding:1px 8px;border-radius:999px;border:1px solid var(--line);white-space:nowrap}
.ok{background:var(--c-lib)} .watch{background:var(--c-ext)} .drift{border-color:var(--warn);color:var(--warn)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin:12px 0}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.card .kicker{display:block;margin-bottom:4px}
.card p{margin:4px 0;font-size:.92rem}
.big{font-family:var(--display);font-size:1.6rem;font-variant-numeric:tabular-nums;margin:0}
a{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (prefers-reduced-motion: reduce){*{scroll-behavior:auto}}
"""

LEGEND = """<div class="legend">
<span><i class="sw" style="background:var(--c-lib)"></i> library code (pm4py_ucm)</span>
<span><i class="sw" style="background:var(--c-app)"></i> web app code (web/)</span>
<span><i class="sw" style="background:var(--c-ext)"></i> external system or library</span>
<span><i class="sw" style="background:var(--c-plat)"></i> platform / CI</span>
<span><i class="sw" style="background:var(--c-data);border-style:dashed"></i> data and files</span>
<span><i class="sw" style="background:var(--c-user)"></i> people</span>
<span><i class="sw" style="border:0;border-top:2px solid var(--warn);height:0;width:22px"></i> dependency that points the wrong way, or a guard</span>
<span><i class="sw" style="border:0;border-top:2px dashed currentColor;height:0;width:22px"></i> indirect / optional</span>
</div>"""


def fig(d, caption):
    return f'<figure>{d.svg()}<figcaption>{caption}</figcaption></figure>'


HTML = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PM4Py-UCM Architecture</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Serif:wght@600&family=IBM+Plex+Mono&display=swap" rel="stylesheet">
<style>{CSS}</style>
</head>
<body>
<main>
<span class="kicker">Overview, dated {DATE} · {STATE}</span>
<h1>PM4Py-UCM Architecture</h1>
<p class="lede"><strong>Status: overview, dated.</strong> Every box in the diagrams is a link: click it to open the module, document, workflow or site it stands for in a new tab. It describes the code at the commits named above and is regenerated with <code>python tools/architecture_page.py</code>. One test fails when the page is stale, and another when the package&#39;s layering no longer matches what the page says. The figures are also kept as standalone SVG files in <code>figures/</code>.</p>
<p class="lede">This page describes the architecture of PM4Py-UCM in six diagrams that are meant to be read in order. Diagram A places the system among its users and the tools it exchanges files with. Diagram B opens the library and shows its layers, and diagram C follows an event log through those layers. Diagram D describes the web application built on top of the library, and diagram E looks more closely at the dashboards, the one subsystem the library and the application share. Diagram F shows how the whole is tested and shipped. The status section at the end compares the code as it stands with the intentions recorded in the issues and design notes, and points out where the two have started to diverge. This revision describes the branch that becomes 0.10.0. Since 0.10.0rc5 the web application's script was cut into modules (one per view and per window, plus the tutorial, the guide and the data helpers), and the library gained an authorisation check, a data-quality report with one timestamp policy shared by the app and the exported script, the mined conditions in plain language, and the drawing of one hand-over on the model.</p>

<div class="grid">
<div class="card"><span class="kicker">Library</span><p class="big">39k</p><p>lines of Python in <code>pm4py_ucm</code>, together with 6.6k lines of JavaScript and CSS for the dashboards. The facade exposes 33 functions and 80 public names.</p></div>
<div class="card"><span class="kicker">Web app (V7)</span><p class="big">28k</p><p>lines across the 55 modules of <code>web/ucm_app</code>, <code>web/sessions</code> and the three browser bridges; the script Streamlit re-runs is down to 2.3k of them.</p></div>
<div class="card"><span class="kicker">Tests</span><p class="big">4</p><p>continuous-integration jobs on every pull request, the whole suite among them. There is more test code than library code: <code>tests/README.md</code> lists it, file by file. A pull request with the matching label also runs the parity corpus or Safari.</p></div>
<div class="card"><span class="kicker">History</span><p class="big">503</p><p>commits since 13 May 2026, with 270 pull requests, 53 releases (42 of them on PyPI), 84 issues of which 25 are open (most close with 0.10.0), 24 narrative documents and 6 tutorial notebooks.</p></div>
</div>
{LEGEND}

<h2>A · The system in its environment</h2>
<p>PM4Py-UCM consists of two deliverables that live in one repository. The first is a library published on PyPI, which a Python user imports into scripts or notebooks. The second is a Streamlit application that a web user opens in a browser without installing anything. The application is a client of the library and never the reverse, so every figure shown on screen, the authorisation check and the data-quality report included, is computed by code that is also available to a Python user. Most outputs are intended to be opened elsewhere: jUCMNav for the URN models, BPMN tools for the standard export, an ordinary browser for the self-contained reports, and Python once more for the exported pipeline that reproduces a session.</p>
{fig(A, "Diagram A. The system in its environment, with its users on the left and right, the platforms it ships through above, and the files it reads and writes below. The library itself reads only the .jucm format; event logs reach it through pm4py for XES files or through the application's table readers for everything else.")}

<h2>B · Inside the library: five layers</h2>
<p>The package follows the folder convention of PM4Py itself, with <code>objects</code>, <code>algo</code> and <code>visualization</code> packages and a facade on top. Dependencies are meant to point downward: the facade calls the analysis layer, the analysis layer builds and walks the model, and the rendering layer draws it. The model layer is written in pure Python and imports no third-party package, which is what allows the .jucm round trip and the BPMN export to be tested without pm4py or Graphviz being installed.</p>
<p>Ten imports run against that direction, and the main ones are drawn in garnet. They fall into three groups. Three are deliberate and date from early in the project: the <code>.jucm</code> layout is taken from the Graphviz rendering so that jUCMNav displays the same picture as the PNG, the BPMN exporter reuses the heat-map colour ramps, and the family report draws its own grid of maps. Five are the rendering layer reading analysis results, which is a reasonable thing for it to do: the SVG post-processor and the hand-over renderer import the metric names and the network classes from <code>algo.performance</code>, <code>algo.cost</code> and <code>algo.handover</code>. The last two are modules that import the facade itself from below: the family report and the BPMN exporter import <code>pm4py_ucm</code>, and the complexity screen imports <code>api</code>. None of these creates a cycle between modules, but together they mean that the model layer depends on Graphviz in practice, even though it does not import it. The exact list is frozen in <code>tests/test_architecture_layers.py</code>, so an eleventh edge fails the suite until either the code or this page changes.</p>
<p>Two small packages were added for the MCP server (#164) and are not drawn. <code>project</code> sits beside the facade and holds the project document and the reading of XES logs, which the web application now takes from there. <code>mcp</code> sits above both: it is a client of the library, as the web application is, and nothing in the library imports it.</p>
{fig(B, "Diagram B. The layers of the package, with the size of each module in thousands of lines. The black arrows show the main downward dependencies, one representative per pair of layers, whereas the full import graph has about sixty internal edges. The garnet arrows show the dependencies that go up a layer.")}

<h2>C · What happens to a log</h2>
<p>Diagram C shows diagram B in motion. The first two rows mine and enrich a single model; everything below them is optional and draws on four pieces of shared data, namely the event log, the process tree, the UCM object and the replay of the log on the tree. The families row runs the first two rows again once per cell, which is why a split or family model pays the alignment budget several times over, and why that budget is scaled to the size of the family.</p>
{fig(C, "Diagram C. The flow of data through the library. Rows 3 to 6 are independent of one another; each corresponds to one or two functions of the public API and to one view of the web application (Scenarios, Family, Organisation and Dashboards respectively).")}

<h2>D · The web app, V7</h2>
<p>Version 7 of the web application is the redesign developed on the <code>next</code> branch, which 0.10.0 makes the released one. The single 9,000-line script of version 6 became a package, the richer settings of the side rail moved into modal windows that edit a draft until the user applies it, the views gained a registry and a grouped navigation bar, a rule-driven guide suggests what to try next, and a tutorial of missions teaches the tool on a sample log. The maintainability work that followed (#305) moved every view and every window into a module of its own that is handed a record of what it reads, so the script that Streamlit re-runs fell from 11.7k lines to 2.3k, and a test holds it under a ceiling. Three architectural choices carry the application. Every expensive step is a cached function whose key combines the hash of the log with the filter specification and the relevant settings. Every setting is stored in a plain session key rather than in a widget, so that closing a window or switching views cannot lose it. Finally, the <code>sessions</code> package knows nothing about Streamlit, which means that projects, bundles, pseudonymisation and the code export can all be tested without a browser.</p>
<p>The browser side is not passive either. Two embedded frames run their own JavaScript, one for the SVG viewer and one for the dashboards, and three invisible components bridge the browser's local storage back to Python. This is what allows a saved project to carry its dashboards, the Open window to list recent projects, and a learner's tutorial progress to survive a reload, without the server storing anything. The tutorial's share card is drawn as an SVG and turned into a PNG in the browser.</p>
{fig(D, "Diagram D. The version 7 application as 0.10.0 ships it. The script of 1.6k lines is re-run on every interaction; the 54 modules around it are imported once, and no module imports the script. The sessions package and the 26 Streamlit-free helper modules are the part that is tested without a browser.")}

<h2>E · The dashboards: one contract, two engines</h2>
<p>The dashboards are the one subsystem that lives in the library but was designed for the browser. A fact table with one row per case is serialised once. A widget specification then names a metric from the catalogue, an aggregation, filters, up to two segmentation axes and an optional target. The engine that evaluates such specifications exists twice, once in Python and once in JavaScript, so that the embedded frame can recompute without a round trip to the server and the exported HTML works offline. The price of this choice is that every metric has to be written twice, and a parity test is what keeps the two implementations in agreement.</p>
{fig(E, "Diagram E. The dashboards subsystem. The HTML assembled by view.py is the same file whether it is displayed inside the application or downloaded as a report.")}

<h2>F · How it ships, and what keeps it from drifting</h2>
<p>The code reaches its users through two branches that are merged in one direction only, four continuous-integration jobs on every pull request, two workflows triggered by events for the documentation and for PyPI, and two Streamlit Cloud applications that each follow a branch. Below these sit the local checks that the release procedure runs, and a family of tests whose sole purpose is to keep the documents, the application and the library from disagreeing with one another. Those drift guards are the part of the architecture that is easiest to overlook and hardest to replace.</p>
{fig(F, "Diagram F. Delivery and quality assurance. The drift guards are ordinary pytest files, but each of them encodes a rule that the maintainer asked for after a gap had been found in use. Since rc5 every release candidate, and the last issues before 0.10.0, were reviewed externally from a bundle before continuous integration ran; the parity corpus, the benchmark, the export check and the self-hosting guide came from such an assessment.")}

<h2>Status: where the architecture stands</h2>
<p>The table below compares what the code does today with the intentions recorded in the issues, the design notes and the handoff document. Each area receives one of three verdicts. <span class="pill ok">holds</span> means that the design is in place and protected by a test; <span class="pill watch">watch</span> means that it still holds but that a known pressure is building; <span class="pill drift">drift</span> means that the code and the intention have parted ways.</p>
<table>
<thead><tr><th>Area</th><th>Intent</th><th>Today</th><th>Verdict</th></tr></thead>
<tbody>
<tr><td>Library / app split</td><td>The library is a clean PyPI package the app consumes; nothing Streamlit leaks into it.</td><td>This holds. Nothing under <code>pm4py_ucm</code> imports Streamlit, and the application's pure helpers and the <code>web/sessions</code> package are free of it as well.</td><td><span class="pill ok">holds</span></td></tr>
<tr><td>Facade</td><td>Users go through <code>pm4py_ucm.*</code>, mirroring PM4Py's helpers.</td><td>The application imports 29 internal modules directly, most of them in <code>util</code> (timing, timestamps, privacy, names, data quality) and <code>algo</code> (performance, cost model, authorisation, the scenario and family packages). This is harmless for the application itself, but those modules have become a public surface in practice.</td><td><span class="pill watch">watch</span></td></tr>
<tr><td>Layering in the library</td><td>objects ← algo ← visualization, downward only.</td><td>Ten imports point upward, in the three groups diagram B describes, and a test freezes that list. Three of them are intentional and documented, but as a result the model layer needs Graphviz in order to lay out a .jucm file.</td><td><span class="pill watch">watch</span></td></tr>
<tr><td>Model layer purity</td><td>UCM object model, conversion, validation and .jucm/.bpmn I/O depend on nothing external.</td><td>This holds, and it is worth preserving, because it is what keeps the jUCMNav byte-stability tests cheap to run.</td><td><span class="pill ok">holds</span></td></tr>
<tr><td>V7 modularisation (#196, #305)</td><td>Split the 9k-line V6 script so redesign issues work on separate modules.</td><td>After growing to 11.7k lines, <code>app.py</code> is 1.6k: every view, every window, the rail, opening and saving, the start page, the cost screen and replay gate, the guide's interface and the tutorial are modules handed a record (<code>inputs.OpenLog</code> plus their own <code>Inputs</code>). <code>tests/test_app_size.py</code> holds a ceiling, no new <code>globals()</code> and no module importing the script. No test slices a rebuilt source any more (#315): tests import the modules or read their files. Left: cutting up the long functions listed in the test.</td><td><span class="pill ok">ok</span></td></tr>
<tr><td>Settings registry (#174)</td><td>Every persisted setting is a declarative <code>Param</code>; gather and restore are generic.</td><td>There are 44 parameters, the authorisation table among them. Those that declare a widget key and a binding are gathered and restored generically; the others keep hand-written code and an entry in the <code>_TRACES</code> table. A forgotten parameter now fails the continuous-integration run.</td><td><span class="pill ok">holds</span></td></tr>
<tr><td>Dual dashboard engine</td><td>Python and JavaScript return the same structure for the same spec.</td><td>The parity test holds the two engines together, and the cost model and the working clock were added to both in version 0.10. Every new metric nevertheless remains two implementations.</td><td><span class="pill watch">watch</span></td></tr>
<tr><td>Privacy</td><td>A log exported after pseudonymisation and filtering identifies nobody; the deployment itself is out of scope.</td><td>Pseudonymisation, the export check in the Save window (what a bundle contains and what could still point to a person) and a parity fixture for a mapped case id hold this; in a protected bundle the authorisation table names people only through the mapping, and the tutorial's share card carries no name. The self-hosting guide says what is the host's to provide.</td><td><span class="pill ok">holds</span></td></tr>
<tr><td>Accessibility</td><td>WCAG 2.1 AA for the web app.</td><td>Audited, with palettes and contrast fixed; the model as a table was decided against (#268) and the keyboard-only viewer stays open, so the statement says the picture has no text alternative.</td><td><span class="pill watch">watch</span></td></tr>
<tr><td>Deprecated apps</td><td>Only the current app is maintained.</td><td>The files <code>streamlit_app_v2/v3/v5/v6.py</code>, 18k lines in all, are still in the tree. Version 6 stays live until the cut-over to 0.10.0, while versions 2 to 5 are dead code that the README lists as deprecated.</td><td><span class="pill watch">watch</span></td></tr>
<tr><td>Two branches</td><td>main ships 0.9.x patches, next ships 0.10 pre-releases; merge main into next only.</td><td>This arrangement has been in force since 1 December 2026, with the consequence that a fix to version 6 must be ported to <code>ucm_app</code> by hand. It ends with the cut-over to 0.10.0, held until after the ICPM demo review of 13 December 2026.</td><td><span class="pill ok">holds</span></td></tr>
<tr><td>Metric semantics</td><td><code>docs/metrics.md</code> is the contract; one definition of case duration everywhere.</td><td>The contract is enforced by hand-computed tests, and the sections on costs, calendars, hand-over and authorisation (§12) were added as those features shipped. The app and the exported script read timestamps through one policy (<code>util.timestamps</code>), so a log is the same log in both.</td><td><span class="pill ok">holds</span></td></tr>
<tr><td>Determinism</td><td>The same log and settings give the same numbers.</td><td>This does not hold on poorly fitting models. The alignment budget is bounded by wall-clock time, so traversal counts, pruning decisions and hand-over figures can differ from one run to the next, as <code>infrequent_paths.md</code> documents.</td><td><span class="pill watch">watch</span></td></tr>
<tr><td>GRL / goal models</td><td>Synthesise a GRL goal model traceable to the mined UCM (<code>goal_insights.md</code>); the view registry reserves room for GRL views.</td><td>Nothing has been built yet; the exporter still writes an empty <code>grlspec</code>. The docstring of the view registry names the GRL views as the first additions it expects.</td><td><span class="pill drift">planned</span></td></tr>
<tr><td>AI insights</td><td>Provider-agnostic, local-first LLM seam; the LLM never sources a number (<code>ai_insights.md</code>).</td><td>Only the deterministic parts have shipped: the decomposition tuner, the partition advisor, the rule-based guide and the conditions in plain language, which are rendered by rules rather than by a model. The dashboard brief for an external LLM (#163) is the one open issue that would add an LLM route, and it does so by exporting a brief rather than by calling a model.</td><td><span class="pill drift">planned</span></td></tr>
</tbody>
</table>

<h3>Where the open issues would land</h3>
<ul>
<li><strong>#195 and #305, the V7 and maintainability umbrellas</strong> (diagram D). What remains of the first is the cut-over; of the second, the end of the source-slicing tests (#315) and the browser journeys that play every tutorial mission (#302).</li>
<li><strong>#353, a separate set of dashboards for protected data</strong> (diagrams D and E). This would key the dashboards registry in the browser on the privacy step as well as on the log.</li>
<li><strong>#163, a dashboard brief for an external LLM</strong> (diagram E). This would add an exporter beside <code>view.py</code> and a loader that validates the definition that comes back.</li>
<li><strong>#166, a DMN export of the mined OR-fork conditions</strong> (diagram B, model layer). This would be a third exporter beside the .jucm and .bpmn ones, fed by the expressions of the scenarios, whose plain-language rendering could serve as annotations.</li>
<li><strong>#164, an MCP server over the public API</strong> (diagram A). This would be a new client of the facade, much like the application; the 29 modules the application imports directly would first have to become part of the API.</li>
<li><strong>#159, conformance checking against a saved reference model</strong> (diagram C, row 2). This would give the replay a second input, a .jucm file read back as the reference.</li>
<li><strong>#158, root-cause analysis of a breached target</strong> (diagram E). This would be a new consumer of the fact table on the Python side only, unless the embedded frame is to show it as well.</li>
</ul>

<h3>Size of each area on the branch that becomes 0.10.0</h3>
<table>
<thead><tr><th>Area</th><th class="num">Lines</th><th>Note</th></tr></thead>
<tbody>
<tr><td>pm4py_ucm (Python)</td><td class="num">38,560</td><td>The largest modules are scenarios.synthesis (2.1k), dashboards.engine (1.7k), the BPMN exporter (1.5k), performance (1.4k), obj (1.3k), api (1.3k) and the .jucm exporter (1.3k). New since rc5: authorisation (0.6k), data_quality (0.4k), timestamps, names and plain_language (0.1–0.2k each).</td></tr>
<tr><td>pm4py_ucm dashboards assets (JS/CSS)</td><td class="num">6,574</td><td>dash-ui accounts for 2.9k lines, dash-engine for 1.8k, dash-styles for 1.1k and dash-report for 0.5k.</td></tr>
<tr><td>web/ucm_app</td><td class="num">24,513</td><td>55 Python modules and two asset files; app.py is 1.6k lines, family_ui 2.0k, guide 1.4k, filterwin_ui 1.3k, and mining, projects_ui and logdata about 1.1k each.</td></tr>
<tr><td>web/sessions + bridges</td><td class="num">3,724</td><td>The code exporter, codegen, accounts for 1.8k of these; the third bridge keeps the tutorial's progress.</td></tr>
<tr><td>deprecated apps (V2, V3, V5, V6)</td><td class="num">18,210</td><td>These are on main; version 6 remains the live deployment until the cut-over.</td></tr>
<tr><td>tests</td><td class="num">47,685</td><td>Listed in tests/README.md; the browser journeys add three rendering engines and Safari, and the parity corpus runs the app, a resumed bundle and the exported Python on the same fixtures.</td></tr>
<tr><td>docs</td><td class="num">8,471</td><td>24 narrative documents of six kinds (contract, guide, design note, measurements, proposal and overview), plus the class diagram and the two generated overviews.</td></tr>
<tr><td>tools</td><td class="num">3,354</td><td>10 scripts: the release check, the notebook runner, the cache audit, the layout check, the guide journey, the curriculum check, the wide-sample generator, the benchmark, and the two page generators.</td></tr>
</tbody>
</table>
<p class="lede">The page was prepared from the branches named at the top, from the static import graph of <code>pm4py_ucm</code>, from HANDOFF.md, docs/README.md and web/README.md, from the three workflow files, and from the lists of GitHub issues, pull requests and releases. Line counts are raw file lengths, and nothing on this page was measured at run time.</p>
</main>
</body>
</html>
"""

FIGURES = {"A-context": A, "B-library-layers": B, "C-pipeline": C, "D-web-app": D, "E-dashboards": E, "F-delivery": F}


def outputs() -> dict:
    files = {OUT: HTML}
    for name, d in FIGURES.items():
        files[FIG_DIR / f"{name}.svg"] = '<?xml version="1.0" encoding="UTF-8"?>\n' + d.svg(standalone=True) + "\n"
    return files


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    files = outputs()
    if "--check" in args:
        stale = [p for p, text in files.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
        for p in stale:
            print(f"stale: {p.relative_to(ROOT)}")
        if stale:
            print("run: python tools/architecture_page.py")
        return 1 if stale else 0
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    for p, text in files.items():
        p.write_text(text, encoding="utf-8")
        print("wrote", p.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
