"""The web app's real source files, for the static tests (#315).

The app cannot be imported without Streamlit, so several tests read its
source instead: to find widget keys, registry bindings or ``spec.get``
keys across the whole app, or to read one definition in the module that
holds it. These helpers read ``web/ucm_app/*.py`` (sorted) as they are on
disk, one module at a time, so ``ast`` sees each file whole.

They are for inventory, never for running code: a test of behaviour
imports the function (and skips without Streamlit). ``test_app_size.py``
fails if a definition read here is passed to ``exec``.
"""
from __future__ import annotations

import ast
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "web" / "ucm_app"


@lru_cache(maxsize=1)
def module_texts() -> dict:
    """``{module name: source text}`` for every ``ucm_app/*.py``, sorted."""
    return {p.stem: p.read_text(encoding="utf-8")
            for p in sorted(PKG.glob("*.py"))}


def all_text() -> str:
    """Every module's text, one after the other (for text searches only:
    the join is not one parsable module)."""
    return "\n\n".join(module_texts().values())


@lru_cache(maxsize=1)
def module_trees() -> dict:
    """``{module name: (text, ast.Module)}``."""
    return {name: (text, ast.parse(text))
            for name, text in module_texts().items()}


def walk_all():
    """``ast.walk`` over every module, in module order."""
    for _text, tree in module_trees().values():
        yield from ast.walk(tree)


def _names_of(node) -> list:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.Assign):
        return [t.id for t in node.targets if isinstance(t, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return [node.target.id]
    return []


def top_level(name: str):
    """``(module, text, node)`` of the one top-level definition of ``name``
    (a ``def``, ``class`` or assignment) in the package."""
    hits = [(mod, text, node)
            for mod, (text, tree) in module_trees().items()
            for node in tree.body if name in _names_of(node)]
    assert hits, f"{name} is not defined at the top level of any ucm_app module"
    mods = sorted({h[0] for h in hits})
    assert len(mods) == 1, f"{name} is defined in several modules: {mods}"
    return hits[-1]


def definition(name: str) -> str:
    """Source text of the top-level definition of ``name`` (decorators not
    included)."""
    _mod, text, node = top_level(name)
    return ast.get_source_segment(text, node)


def literal(name: str):
    """The value of a top-level ``name = <literal>`` in the package."""
    _mod, _text, node = top_level(name)
    return ast.literal_eval(node.value)
