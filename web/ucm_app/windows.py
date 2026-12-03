"""The draft / apply pattern every V7 modal window uses (#196).

Why a pattern at all: Streamlit drops a widget's ``session_state`` value on
any run where the widget is not drawn, and a closed ``st.dialog`` draws
nothing. So a setting edited in a window cannot *live* in the window's widget
keys. Instead:

* the **committed** value lives in a plain session key that no widget owns
  (so Streamlit never drops it), mirrored to ``_keep::<key>`` like the sticky
  main-area widgets (see :mod:`ucm_app.state`), so project gather code that
  reads either finds it;
* opening the window **seeds a draft** per setting, under a key of its own
  (:func:`draft_key`), which the window's widgets use as their ``key=`` and
  pass no ``value=`` / ``index=`` / ``default=``;
* **Apply** copies the drafts to the committed keys and drops the drafts;
  **Cancel** (or closing the window) just drops them. Nothing the user does
  inside the window changes a committed setting until Apply, so the model is
  not re-mined while they explore.

The *Split by attribute…* window was the first to work this way; this module
is that pattern made reusable. Everything except :func:`buttons` is pure: it
takes any mutable mapping as the state, so it is tested without Streamlit.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, MutableMapping, Optional

_DRAFT = "_draft::"
_KEEP = "_keep::"
_OPEN = "_window_open::"


def draft_key(window: str, key: str) -> str:
    """The session key a window's widget for setting ``key`` should use."""
    return f"{_DRAFT}{window}::{key}"


def committed(state: Mapping[str, Any], key: str, default: Any = None) -> Any:
    """The committed value of ``key``: the live key, else its ``_keep::``
    mirror, else ``default`` (the same order as ``_sticky_get``)."""
    if key in state:
        return state[key]
    if _KEEP + key in state:
        return state[_KEEP + key]
    return default


def commit(state: MutableMapping[str, Any], key: str, value: Any) -> None:
    """Set a committed value and its mirror (outside any window too, e.g. a
    project restore)."""
    state[key] = value
    state[_KEEP + key] = value


def open_drafts(state: MutableMapping[str, Any], window: str,
                defaults: Mapping[str, Any],
                seed: Optional[Mapping[str, Any]] = None) -> None:
    """Seed the window's drafts from the committed values.

    Call it when the window is **opened** (on the button click, before the
    dialog function runs), never from inside the dialog, or a reopen would
    keep stale drafts. ``defaults`` names every setting the window edits and
    its value when nothing is committed; ``seed`` overrides a draft's start
    value (e.g. the Split window opening on the advisor's suggestion).
    """
    seed = dict(seed or {})
    for key, default in defaults.items():
        state[draft_key(window, key)] = (
            seed[key] if key in seed else committed(state, key, default))
    state[_OPEN + window] = True


def drafts(state: Mapping[str, Any], window: str,
           keys: Iterable[str]) -> Dict[str, Any]:
    """The window's current draft values, for the keys that have one."""
    return {k: state[draft_key(window, k)] for k in keys
            if draft_key(window, k) in state}


def changes(state: Mapping[str, Any], window: str,
            defaults: Mapping[str, Any]) -> Dict[str, Any]:
    """The drafts that differ from the committed values (what Apply would
    change); empty when Apply would be a no-op."""
    out = {}
    for key, value in drafts(state, window, defaults).items():
        if value != committed(state, key, defaults[key]):
            out[key] = value
    return out


def close(state: MutableMapping[str, Any], window: str,
          keys: Iterable[str]) -> None:
    """Drop the window's drafts (Cancel, or after Apply)."""
    for key in keys:
        state.pop(draft_key(window, key), None)
    state.pop(_OPEN + window, None)


def apply(state: MutableMapping[str, Any], window: str,
          defaults: Mapping[str, Any]) -> Dict[str, Any]:
    """Commit every draft of the window, close it, and return what changed."""
    changed = changes(state, window, defaults)
    for key, value in drafts(state, window, defaults).items():
        commit(state, key, value)
    close(state, window, defaults)
    return changed


def is_open(state: Mapping[str, Any], window: str) -> bool:
    """True between :func:`open_drafts` and Apply / Cancel."""
    return bool(state.get(_OPEN + window))


def buttons(window: str, defaults: Mapping[str, Any], *,
            apply_label: str = "Apply", key_prefix: str = "") -> Optional[Dict[str, Any]]:
    """Draw the window's Apply / Cancel row (Streamlit).

    On Apply: commits the drafts and reruns the app, so the dialog closes and
    the new settings take effect. On Cancel: drops the drafts and reruns.
    Returns ``None`` (it only returns at all when neither was clicked).
    """
    import streamlit as st

    ss = st.session_state
    pending = changes(ss, window, defaults)
    # Cancel, then Apply on the right: the order of every other window.
    b_cancel, b_apply = st.columns(2)
    prefix = key_prefix or window
    if b_cancel.button("Cancel", width="stretch", key=f"{prefix}_cancel"):
        close(ss, window, defaults)
        st.rerun()
    if b_apply.button(apply_label, type="primary", width="stretch",
                      key=f"{prefix}_apply"):
        apply(ss, window, defaults)
        st.rerun()
    if pending:
        st.caption(f"{len(pending)} change{'s' if len(pending) != 1 else ''} "
                   "not applied yet.")
    return None
