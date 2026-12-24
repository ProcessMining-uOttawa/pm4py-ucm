"""The package's layering stays what ``docs/architecture/index.html`` says it is.

The architecture overview describes ``pm4py_ucm`` as five layers whose
imports point downward: the facade (``pm4py_ucm`` and ``api``) calls the
analysis layer (``algo``), which builds and walks the model (``objects``);
the rendering layer (``visualization``) draws the model; ``util`` is below
everything. Ten imports run against that order today, in three groups the
page explains (layout taken from the Graphviz render, rendering reading
analysis results, modules importing the facade from below). This test
freezes that list, computed from the source with :mod:`ast`, so that an
eleventh upward import fails the suite until either the code or the page is
changed on purpose.
"""
from __future__ import annotations

import ast
from pathlib import Path

PKG = "pm4py_ucm"
ROOT = Path(__file__).resolve().parents[1]
#: ``project`` (the document the app and the server compute from) sits beside
#: the facade; ``mcp``, a client of both, above them.
LAYER = {"mcp": -1, "facade": 0, "project": 0, "algo": 1, "visualization": 2, "objects": 3, "util": 4}

#: The upward imports the architecture page documents (importer, imported).
DOCUMENTED_UPWARD_IMPORTS = frozenset({
    # layout and export borrow from the rendering layer, by design
    ("pm4py_ucm.objects.ucm.layout.graphviz_layouter", "pm4py_ucm.visualization.ucm.variants.classic"),
    ("pm4py_ucm.objects.ucm.exporter.variants.bpmn", "pm4py_ucm.visualization.ucm.variants"),
    # rendering reads analysis results
    ("pm4py_ucm.visualization.ucm.svg", "pm4py_ucm.algo.performance"),
    ("pm4py_ucm.visualization.ucm.svg", "pm4py_ucm.algo.cost"),
    ("pm4py_ucm.visualization.handover", "pm4py_ucm.algo.handover"),
    ("pm4py_ucm.visualization.handover", "pm4py_ucm.algo.performance"),
    ("pm4py_ucm.visualization.handover", "pm4py_ucm.algo.cost"),
    # modules importing the facade from below
    ("pm4py_ucm.algo.discovery.families.report", "pm4py_ucm"),
    ("pm4py_ucm.objects.ucm.exporter.variants.bpmn", "pm4py_ucm"),
    ("pm4py_ucm.algo.complexity", "pm4py_ucm.api"),
})


def _layer(module: str) -> str:
    parts = module.split(".")
    if module == PKG or parts[1] == "api":
        return "facade"
    return parts[1]


def _modules() -> dict[str, Path]:
    out = {}
    for path in (ROOT / PKG).rglob("*.py"):
        rel = path.relative_to(ROOT).with_suffix("")
        name = ".".join(rel.parts)
        if name.endswith(".__init__"):
            name = name[: -len(".__init__")]
        out[name] = path
    return out


def _imports(module: str, path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    is_pkg = path.name == "__init__.py"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == PKG:
                    yield alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = module.split(".") if is_pkg else module.split(".")[:-1]
                if node.level > 1:
                    base = base[: len(base) - (node.level - 1)]
                yield ".".join(base + ([node.module] if node.module else []))
            elif node.module and node.module.split(".")[0] == PKG:
                yield node.module


def upward_imports() -> set[tuple[str, str]]:
    found = set()
    for module, path in _modules().items():
        for target in _imports(module, path):
            if LAYER[_layer(target)] < LAYER[_layer(module)]:
                found.add((module, target))
    return found


def test_upward_imports_are_exactly_the_documented_ones():
    found = upward_imports()
    new = sorted(found - DOCUMENTED_UPWARD_IMPORTS)
    gone = sorted(DOCUMENTED_UPWARD_IMPORTS - found)
    assert not new, (
        "new imports against the layer order (facade > algo > visualization > objects > util): "
        f"{new}. Either remove them, or add them here and to docs/architecture (tools/architecture_page.py).")
    assert not gone, (
        f"documented upward imports no longer exist: {gone}. Remove them here and update docs/architecture.")


def test_every_module_belongs_to_a_known_layer():
    for module in _modules():
        assert _layer(module) in LAYER, f"{module}: a new top-level package needs a place in the layer order"
