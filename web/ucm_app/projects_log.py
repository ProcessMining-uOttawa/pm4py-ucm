"""Taking a log into the session (out of the app script with #314): what
is reset when another log's bytes are accepted, an archive unwrapped, and
the fingerprint a log or a bundled sample is known by.

Every way a log arrives goes through here: the Open window, a project
being restored, a sample from the start page. What describes the log
before it (the filters, the family, a draft, a pin, the first choices of
the rail) is dropped here, in one place. Nothing of the script is read,
and nothing is kept in a module variable.
"""
from __future__ import annotations

from pathlib import Path
import hashlib

import streamlit as st

from sessions.registry import CARRIED as _CARRIED
from ucm_app.constants import _CSV_AUTOPICK
from ucm_app.constants import _TABLE_KINDS
from ucm_app.hosting import _CACHE_TTL
from ucm_app.logio import _table_kind_of
from ucm_app.logio import _zip_table_member


#: The windows' own working tables (the data editors of the cost model,
#: the calendar and the permissions), besides their ``_draft::`` keys; the
#: generation counters stay, so the next opening gets fresh editor keys,
#: and so do the requests to open a window.
_WINDOW_WORK = ("_cm_", "_cal_", "_auth_")
_WINDOW_KEEP = ("_cm_gen", "_cal_gen", "_auth_gen", "_cm_requested",
                "_cal_requested", "_auth_requested")


def _forget_the_log_before(state) -> None:
    """Drop the filters of the log before, and what someone stated about its
    process, which no control of the app shows (a pending project restores
    its own)."""
    for key in ("flt_committed", "_filter_log_fh", *_CARRIED):
        state.pop(key, None)


def _forget_window_work(state) -> None:
    """Drop every window's draft and working tables (not its committed
    value, not its generation counter)."""
    for key in list(state):
        k = str(key)
        if k.startswith("_draft::") or (
                k.startswith(_WINDOW_WORK) and k not in _WINDOW_KEEP):
            state.pop(key, None)


def _accept_log_bytes(name: str, payload: bytes) -> None:
    new_hash = hashlib.sha256(payload).hexdigest()[:16]
    if (new_hash == st.session_state.get("log_hash")
            and name == st.session_state.get("log_name")):
        return
    # Loading a different log retires the project that was resumed earlier,
    # but Streamlit's file_uploader keeps its file attached until the widget
    # is rebuilt — so the "Resume a saved project" panel went on naming the
    # old project, and showing its notes, beside a log that project knows
    # nothing about. Bump the nonce in the uploader's key so the next run
    # builds a fresh, empty one, and drop the id that suppresses re-loading
    # the same file (otherwise re-uploading that project later is ignored).
    #
    # NOT while a project is in flight: then this log IS the project's — a
    # bundle's own log, or the log a settings-only project was waiting for.
    if "pending_project" not in st.session_state:
        st.session_state.pop("project_notes", None)
        st.session_state.pop("project_loaded_id", None)
        st.session_state["project_uploader_nonce"] = (
            st.session_state.get("project_uploader_nonce", 0) + 1)
    name_lower = name.lower()
    kind = None
    if name_lower.endswith(".gz") and not name_lower.endswith(".xes.gz"):
        # A ``.csv.gz`` (or a bare ``.gz`` of unknown content) is inflated
        # here and judged by what is inside: XML goes down the XES path
        # untouched, anything else is a CSV and is stored inflated so every
        # CSV reader sees plain text. Naming alone called it an XES.
        try:
            import gzip
            inner = gzip.decompress(payload)
        except Exception:
            inner = None
        if inner is not None and not inner.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<"):
            payload = inner
            name = name[:-3]
            name_lower = name.lower()
            kind = _table_kind_of(name) or "csv"
            new_hash = hashlib.sha256(payload).hexdigest()[:16]
            if (new_hash == st.session_state.get("log_hash")
                    and name == st.session_state.get("log_name")):
                return
    if kind is None and name_lower.endswith(".zip"):
        # A zip around one table file (CSV, Excel, Parquet) is unwrapped
        # here, like a ``.csv.gz``; a zip around an XES stays wrapped and
        # is opened by the XES path (kind ``zip``).
        member = _zip_table_member(payload)
        if member is not None:
            name, payload = member
            name_lower = name.lower()
            kind = _table_kind_of(name)
            new_hash = hashlib.sha256(payload).hexdigest()[:16]
            if (new_hash == st.session_state.get("log_hash")
                    and name == st.session_state.get("log_name")):
                return
    if kind is not None:
        pass
    elif _table_kind_of(name):
        kind = _table_kind_of(name)
    elif name_lower.endswith(".zip"):
        kind = "zip"
    else:
        kind = "xes"
    # A log taken after a protected one may be that log's filtered export,
    # opened to work on protected data (what the Save window advises). The
    # rates and the calendars are the session's, not the log's, and name
    # the people of the log before: they are not carried over to this
    # one, and the page says so. A project sets its own after this; with
    # the privacy step off, settings follow from one log to the next as
    # they always did.
    if (new_hash != st.session_state.get("log_hash")
            and (st.session_state.get("flt_committed") or {}).get(
                "pseudonymise")):
        _had = [k for k in ("cfg_cost_model", "cfg_calendar",
                            "cfg_permissions")
                if st.session_state.get(k)]
        # The committed values here; their windows' drafts and tables go
        # with every other window's just below (_forget_window_work), which
        # keeps the generation counters and the open requests: one policy.
        for key in ("cfg_cost_model", "cfg_calendar", "cfg_clock",
                    "cfg_permissions", "_keep::cfg_cost_model",
                    "_keep::cfg_calendar", "_keep::cfg_clock",
                    "_keep::cfg_permissions"):
            st.session_state.pop(key, None)
        if _had:
            st.session_state["_protected_settings_dropped"] = tuple(_had)
    # A window's draft and its tables are working copies made when it was
    # opened, seeded again at every opening: none outlives the log it was
    # made on (#315). The committed settings are not touched here.
    _forget_window_work(st.session_state)
    # The bridge and the rail run before the filter panel. Invalidate the
    # old log's filters now, after the protected-settings cleanup above.
    # A pending project's restore installs its own filters afterwards.
    if new_hash != st.session_state.get("log_hash"):
        _forget_the_log_before(st.session_state)
    st.session_state["log_bytes"] = payload
    st.session_state["log_name"] = name
    st.session_state["log_hash"] = new_hash
    st.session_state["log_kind"] = kind
    st.session_state.pop("applied_csv_columns", None)
    st.session_state.pop("csv_seeded_for_hash", None)
    # A different log invalidates the mined family — otherwise the
    # Family/Compare tabs keep showing the PREVIOUS log's results
    # (the in-tab fingerprint check does not run when e.g. attribute
    # detection fails on the new log).
    # A raw file must not inherit the previous log's family labels.
    for key in list(st.session_state):
        if (key in ("family_attr1", "family_attr2", "_keep::family_attr1",
                    "_keep::family_attr2")
                or key.startswith(("family_values_", "_keep::family_values_"))):
            st.session_state.pop(key, None)
    for key in ("cfg_family_attrs", "cfg_family_include_values",
                "family_attrs_mined", "_family_auto_mine",
                "cfg_family_dedup", "_pending_family_dedup"):
        st.session_state.pop(key, None)
    st.session_state.pop("family_fp", None)
    st.session_state.pop("family_result", None)
    # The applied activity-rename map is keyed by the previous log's activity
    # names; drop it so a new log starts un-renamed.
    st.session_state.pop("rename_map_applied", None)
    # Likewise the two one-click reductions: they name case ids and activity
    # names of the previous log, so they mean nothing on the next one.
    st.session_state.pop("_variant_cap", None)
    st.session_state.pop("_activity_cap", None)
    # ... and a Filters draft left behind is about the previous log
    # (``filterwin.DRAFT``; each opening drops the window's widgets).
    st.session_state.pop("_fw_draft", None)
    # The next log has a different browser registry of applied pin ids.
    st.session_state.pop("pending_pin", None)
    # ... and other performers: the hand-over shown on the model (#350).
    st.session_state.pop("ho_on_model", None)
    # ... and the split names one of its attributes.
    st.session_state.pop("cfg_split_attr", None)
    st.session_state.pop("_keep::cfg_split_attr", None)
    # The cost columns are re-detected on the new log (unless a project
    # restore sets them, which happens after this).
    st.session_state.pop("cfg_cost_cols", None)
    # The choices above are session-wide. Returning to a previously seen
    # log must also recheck the available performers and detect its costs.
    # Explicit choices supplied by Open or restore are installed afterwards.
    st.session_state.pop(f"cost_cols_seeded::{new_hash}", None)
    st.session_state.pop(f"performer_seeded::{new_hash}", None)
    if kind in _TABLE_KINDS:
        for k, _, _ in _CSV_AUTOPICK:
            st.session_state.pop(k, None)
        st.session_state.pop("csv_dayfirst", None)
        st.session_state.pop("csv_sheet", None)


def _normalise_log(name: str, payload: bytes):
    """``(name, payload, kind, hash)`` as :func:`_accept_log_bytes` stores
    this file, without opening it: a ``.csv.gz`` is inflated and a zip
    around one table unwrapped, and both are hashed by that content. The
    Open window reads a table's columns from it before opening (#188)."""
    low = name.lower()
    kind = None
    if low.endswith(".gz") and not low.endswith(".xes.gz"):
        try:
            import gzip
            inner = gzip.decompress(payload)
        except Exception:
            inner = None
        if inner is not None and not inner.lstrip(
                b"\xef\xbb\xbf \r\n\t").startswith(b"<"):
            payload, name = inner, name[:-3]
            kind = _table_kind_of(name) or "csv"
    elif low.endswith(".zip"):
        member = _zip_table_member(payload)
        if member is not None:
            name, payload = member
            kind = _table_kind_of(name)
    if kind is None:
        kind = (_table_kind_of(name)
                or ("zip" if name.lower().endswith(".zip") else "xes"))
    return name, payload, kind, hashlib.sha256(payload).hexdigest()[:16]


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _sample_fingerprint(path: str, mtime: float) -> str:
    """The ``log_hash`` of a bundled sample (cached on its path and
    modification time)."""
    p = Path(path)
    return _log_fingerprint(p.name, p.read_bytes())


def _log_fingerprint(name: str, payload: bytes) -> str:
    """The ``log_hash`` :func:`_accept_log_bytes` gives this file. The Open
    window compares it with the fingerprint a settings-only project was
    saved with (#188)."""
    return _normalise_log(name, payload)[3]
