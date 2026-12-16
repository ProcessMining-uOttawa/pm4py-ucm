"""The tutorial's progress file (#300): the learner's state written out
and read back, merged into another state, or taken in from a project or
from the browser.

Lightly scrambled so that it is not edited by accident: this is **not** a
security feature. Reached through :mod:`ucm_app.tutorial`. Pure (no
Streamlit).
"""
from __future__ import annotations

import base64
import json
import zlib
from typing import Any, Dict, Iterable, List, Mapping, Optional

from ucm_app.tutorial_catalogue import by_id
from ucm_app.tutorial_engine import EVENTS, new_state

# ---- the progress file (#300) -------------------------------------------------
# Lightly scrambled: compressed JSON in base64 behind a header line. It
# keeps the file from being edited by accident. It is not a security
# feature: there is no signature and nothing is verified.

MAGIC = "PM4Py-UCM tutorial progress"


def dump(state: Mapping[str, Any]) -> bytes:
    keep = {k: state.get(k) for k in ("v", "learner", "name", "done",
                                      "events")}
    blob = base64.b64encode(zlib.compress(json.dumps(
        keep, sort_keys=True).encode("utf-8"), 9)).decode("ascii")
    lines = [blob[i:i + 76] for i in range(0, len(blob), 76)]
    return (f"{MAGIC} {keep.get('v', 1)}\n" + "\n".join(lines)
            + "\n").encode("ascii")


def load(data: bytes) -> Dict[str, Any]:
    """Read a progress file; ``ValueError`` (with a message for the user)
    when it is not one, is damaged, or comes from a newer version."""
    try:
        text = data.decode("ascii")
        head, _, body = text.partition("\n")
    except Exception:
        raise ValueError("This is not a tutorial progress file.")
    if not head.startswith(MAGIC):
        raise ValueError("This is not a tutorial progress file.")
    try:
        version = int(head[len(MAGIC):].strip() or 0)
    except ValueError:
        version = 0
    if version > 1:
        raise ValueError("This progress file was written by a newer version "
                         "of the app.")
    try:
        raw = json.loads(zlib.decompress(base64.b64decode(
            "".join(body.split()), validate=True)).decode("utf-8"))
        state = new_state()
        state["learner"] = str(raw["learner"])[:40]
        state["name"] = str(raw.get("name") or "")[:80]
        state["done"] = {str(k): str(v) for k, v in dict(raw["done"]).items()
                         if by_id(str(k))}
        state["events"] = [
            {**({"id": str(e["id"])[:32]} if e.get("id") else {}),
             "t": str(e["t"]), "mission": str(e["mission"]),
             "stage": str(e.get("stage", "")), "event": str(e["event"]),
             "detail": str(e.get("detail", ""))}
            for e in list(raw["events"]) if str(e.get("event")) in EVENTS]
        return state
    except Exception:
        raise ValueError("This progress file is damaged and cannot be read.")


def _event_keys(events: Iterable[Mapping[str, Any]]) -> List[Any]:
    """One key per event, the same wherever the event travels: its id, or
    for an event written before ids existed its content and its rank among
    the identical ones of its file (two attempts in the same second are
    two events)."""
    seen: Dict[Any, int] = {}
    keys: List[Any] = []
    for e in events:
        if e.get("id"):
            keys.append(("id", e["id"]))
            continue
        base = (e["t"], e["mission"], e["event"], e["detail"])
        seen[base] = seen.get(base, 0) + 1
        keys.append((*base, seen[base]))
    return keys


def merge(state: Dict[str, Any], other: Mapping[str, Any]) -> int:
    """Add a loaded state to ``state``; returns how many missions it added.
    Every event is kept once: loading a file twice changes nothing the
    second time, and two identical attempts stay two."""
    added = 0
    for k, when in (other.get("done") or {}).items():
        if k not in state["done"]:
            state["done"][k] = when
            added += 1
        else:
            state["done"][k] = min(state["done"][k], when)
    if not state["events"] and other.get("learner"):
        state["learner"] = other["learner"]     # carry on as that learner
    if other.get("name") and not state.get("name"):
        state["name"] = other["name"]
    seen = set(_event_keys(state["events"]))
    theirs = list(other.get("events") or ())
    for e, key in zip(theirs, _event_keys(theirs)):
        if key not in seen:
            seen.add(key)
            state["events"].append(dict(e))
    state["events"].sort(key=lambda e: e["t"])
    return added


def has_progress(state: Optional[Mapping[str, Any]]) -> bool:
    return bool(state) and bool(state.get("done") or state.get("events"))


def adopt(state: Dict[str, Any], other: Mapping[str, Any],
          own: bool = False) -> Optional[int]:
    """Take in progress that came with something else than a progress file
    the learner chose: this browser's storage (``own``), or a project
    being opened. Returns the missions added, or ``None`` when it is left
    out.

    A project may be someone else's (a teacher's, a colleague's): its
    progress is taken only by a session that has none of its own, or by
    the learner who saved it. Loading a progress file by hand always
    merges (:func:`merge`)."""
    if not has_progress(other):
        return None
    if not (own or not has_progress(state)
            or state.get("learner") == other.get("learner")):
        return None
    return merge(state, other)
