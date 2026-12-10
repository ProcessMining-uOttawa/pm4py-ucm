"""Recent projects kept in this browser (V7, #188).

The Open… window lists the projects saved or opened lately in *this*
browser, so one comes back in a click. They live in the browser's
``localStorage`` (key ``pm4py-ucm:recent:v1``), never on the server and never
with their log: an entry is a project's **settings** file (a few KB), its
title, the log it names and when it was recorded. A project whose log is a
bundled sample reopens directly; otherwise the window asks for the log.

Like :mod:`dashboards_bridge`, this is a declared component served from the
app's own origin, speaking the postMessage protocol by hand from one static
HTML file (no build step), rendered invisibly.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

_FRONTEND = Path(__file__).resolve().parent / "frontend"
_component = None


def _declared():
    """The component, declared on first use: the module's pure helpers stay
    importable without Streamlit (the CI tests run without it)."""
    global _component
    if _component is None:
        import streamlit.components.v1 as _components
        _component = _components.declare_component(
            "ucm_recent_bridge", path=str(_FRONTEND))
    return _component


#: How many entries the browser keeps (oldest dropped first).
MAX_ITEMS = 8


def sync_recent(*, add: Optional[Dict[str, Any]] = None,
                clear_token: str = "", have: bool = False,
                key: str = "recent_bridge"
                ) -> Optional[Dict[str, Any]]:
    """Render the invisible bridge; add an entry or clear the list.

    ``add`` is applied once per its ``id`` (the bridge remembers applied
    ids), so re-sending it on later runs is harmless; an entry with the same
    ``title`` and ``log_name`` replaces the older one. ``clear_token`` empties
    the list once per token.

    ``have`` says whether the caller already holds entries. The bridge
    stays silent when it has nothing to say: an empty list the caller does
    not hold either, nothing added, nothing cleared. Every answer asks the
    app for a rerun, and one that lands in the same instant as a click can
    cost that click (#282); a browser with no saved project, which is every
    new one, has no reason to send any.

    Returns ``{"items": [...newest first...], "applied": id, "cleared":
    token}``, or ``None`` while the bridge has not answered.
    """
    return _declared()(add=add, clear_token=str(clear_token or ""),
                      max_items=MAX_ITEMS, have=bool(have), key=key,
                      default=None)


def entry(item_id: str, title: str, log_name: str, log_sha: str,
          settings_json: str, when_utc: str, bundle: bool = False
          ) -> Dict[str, Any]:
    """One entry, as the bridge stores it."""
    return {"id": item_id, "title": title, "log_name": log_name,
            "log_sha": log_sha, "settings": settings_json,
            "when": when_utc, "bundle": bool(bundle)}


def items(value: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The entries of a bridge value, dropping anything malformed."""
    out = []
    for it in (value or {}).get("items") or []:
        if (isinstance(it, dict) and isinstance(it.get("settings"), str)
                and it.get("id")):
            out.append(it)
    return out
