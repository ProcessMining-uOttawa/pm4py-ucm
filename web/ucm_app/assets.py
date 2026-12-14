"""Static text the app sends to the browser, kept in files (#311): the SVG
viewer's page and the app's style sheet, in ``ucm_app/assets/``.

:func:`text` reads a file once and again only when it has changed. The
launcher reloads a helper module when its Python file changes, but an asset
can change while this module does not: the read is therefore keyed on the
asset's own modification time, so that editing a CSS or HTML file shows at
the next run with no server restart.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

DIR = Path(__file__).resolve().parent / "assets"

#: name -> (modification time, text). Files of the package, the same for
#: every session: nothing of a user is kept here.
_READ: Dict[str, Tuple[float, str]] = {}


def text(name: str) -> str:
    """The asset ``name`` as text, with ``\\n`` line ends whatever the
    checkout wrote (so that what is sent does not depend on the machine)."""
    path = DIR / name
    stamp = path.stat().st_mtime
    hit = _READ.get(name)
    if hit is None or hit[0] != stamp:
        hit = (stamp, path.read_text(encoding="utf-8").replace("\r\n", "\n"))
        _READ[name] = hit
    return hit[1]
