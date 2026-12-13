"""The tutorial's progress kept in this browser (#299).

The in-app tutorial (``ucm_app.tutorial``, #293) keeps the learner's
progress in the session. This bridge copies it to the browser's
``localStorage`` (key ``pm4py-ucm:tutorial:v1``), so that it is still
there after a page reload or on a later visit with the same browser. What
is stored is the text of a progress file (``ucm_app.tutorial.dump``):
which missions were done and the learner's own events, never a log.

Like :mod:`recent_bridge`, this is a declared component served from the
app's own origin, speaking the postMessage protocol by hand from one static
HTML file (no build step), rendered invisibly.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

_FRONTEND = Path(__file__).resolve().parent / "frontend"
_component = None

#: The most text the browser is asked to keep (a progress file is a few KB;
#: a very long history is not written, and the session keeps it).
MAX_CHARS = 400_000


def _declared():
    """The component, declared on first use: the module's pure helpers stay
    importable without Streamlit (the CI tests run without it)."""
    global _component
    if _component is None:
        import streamlit.components.v1 as _components
        _component = _components.declare_component(
            "ucm_tutorial_bridge", path=str(_FRONTEND))
    return _component


def sync_progress(*, save: str = "", clear_token: str = "",
                  have: bool = False, key: str = "tutorial_bridge",
                  session: str = "", seq: int = 0, reset_ack: str = ""
                  ) -> Optional[Dict[str, Any]]:
    """Render the invisible bridge.

    ``save`` is the progress to keep (``""``: nothing to write). ``have``
    says whether the app has already read what the browser holds: until
    then the bridge does not overwrite it, and answers once with it.
    ``clear_token`` forgets the stored progress, once per token.

    The bridge answers only when the browser holds progress the app has
    not read: a new browser sends nothing, and a write is never
    acknowledged. Every answer asks for a rerun, and one that lands in the
    same instant as a click can cost that click (#282).

    ``session`` and ``seq`` order the renders of one session (two
    instances may be on the page, and Streamlit can render one again with
    the arguments it had): the bridge ignores a render older than the last
    one it acted on, so an instance left behind cannot write back what
    another has reset.

    A reset made in another tab of the same browser is reported as
    ``{"reset": token}`` (see :func:`reset_token`): this tab's progress
    is the one that was reset, and the bridge does not write it back.
    ``reset_ack`` is the token the app has acted on.

    Returns ``{"text": ...}``, or ``None`` while there is nothing to read.
    """
    save = save if len(save) <= MAX_CHARS else ""
    return _declared()(save=save, clear_token=str(clear_token or ""),
                      have=bool(have), session=str(session or ""),
                      seq=int(seq or 0), reset_ack=str(reset_ack or ""),
                      key=key, default=None)


def reset_token(value: Optional[Dict[str, Any]]) -> str:
    """The token of a reset made in another tab, or ``""``."""
    got = (value or {}).get("reset") if isinstance(value, dict) else None
    return got if isinstance(got, str) and 0 < len(got) <= 64 else ""


def text(value: Optional[Dict[str, Any]]) -> str:
    """The stored progress of a bridge value, or ``""``."""
    got = (value or {}).get("text") if isinstance(value, dict) else None
    return got if isinstance(got, str) and len(got) <= MAX_CHARS else ""
