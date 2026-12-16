"""The source of the web app the tests read, as one text (V7, #196).

Several tests cut a function or a block out of the app's source and run it,
because the app script cannot be imported. Up to V6 that source was one file.
V7 moved self-contained sections into the ``web/ucm_app`` package and left a
marker line in ``app.py`` where each section used to be, e.g.::

    # (logio — moved to ucm_app/logio.py)

:func:`app_source` rebuilds the single text by putting each module's
definitions back at its marker, so a slice such as
``src[src.index("def _read_log_for_scenarios("):src.index("def _load_log_df(")]``
still finds both ends in the order V6 had them. Only the definitions are put
back: a module's docstring and imports are dropped, and so are the sibling
imports it keeps at its end.

:data:`APP` stands in for the old ``Path`` to ``streamlit_app_v6.py``: it has
``read_text`` and, as a path, names the package directory (which
``tools/cache_audit.py`` reads as a whole).
"""
from __future__ import annotations

import ast
import os
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "web" / "ucm_app"

_MARKER = re.compile(r"^# \((?P<label>[\w ]+) — moved to ucm_app/(?P<mod>\w+)\.py\)\n", re.M)
_TRAILER = "\n# Imports from sibling modules that import this one back"


def module_body(name: str) -> str:
    """``ucm_app/<name>.py`` without its docstring, imports and trailer."""
    text = (PKG / f"{name}.py").read_text(encoding="utf-8")
    cut = text.find(_TRAILER)
    if cut != -1:
        text = text[:cut]
    tree = ast.parse(text)
    first = next(
        (n for n in tree.body
         if not isinstance(n, (ast.Import, ast.ImportFrom))
         and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                  and isinstance(n.value.value, str))),
        None)
    if first is None:
        return ""
    # Start at the node's first line, decorators and leading comments included.
    lines = text.splitlines(keepends=True)
    start = (first.decorator_list[0].lineno if getattr(first, "decorator_list", None)
             else first.lineno) - 1
    # Walk back over the comment block (and blank lines) above it: a section
    # header such as "# ---- Resume a saved project ..." belongs to the body.
    while start > 0 and (lines[start - 1].lstrip().startswith("#")
                         or not lines[start - 1].strip()):
        start -= 1
    return "".join(lines[start:]).strip("\n") + "\n\n\n"


@lru_cache(maxsize=1)
def app_source() -> str:
    """The V7 app as one text, laid out as V6 was."""
    app = (PKG / "app.py").read_text(encoding="utf-8")
    return _MARKER.sub(lambda m: module_body(m.group("mod")), app)


class _AppSource(os.PathLike):
    """A ``Path``-like handle on the app: ``read_text`` gives
    :func:`app_source`; ``str()`` / ``os.fspath`` give the package directory."""

    def read_text(self, encoding: str = "utf-8") -> str:  # noqa: ARG002
        return app_source()

    def __fspath__(self) -> str:
        return str(PKG)

    def __str__(self) -> str:
        return str(PKG)


APP = _AppSource()
