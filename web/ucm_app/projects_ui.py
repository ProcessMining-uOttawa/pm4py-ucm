"""Opening and saving (out of the app script with #314): the Open…
window with its steps for a table and for a project, taking a log, the
recent projects kept in the browser, and the Save… window with its export
check and the filtered log's export.

The script opens the windows and reads the session; every function here
takes what it needs as arguments. ``web/sessions`` stays without
Streamlit: it is used here, and nothing of the interface went into it.
Nothing is kept in a module variable.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from typing import Dict
from typing import Mapping
from typing import Optional
import hashlib
import io
import time
import uuid
import zipfile

import pandas as pd
import streamlit as st

from ucm_app import filterwin as _fw
from ucm_app import filterwin_ui as _filterui
from ucm_app import guide_ui as _guideui
from ucm_app import tutorial as _tut
from ucm_app import tutorial_ui as _tutui
from ucm_app import wide as _wide
from ucm_app.bridges import _BRIDGE_OK
from ucm_app.bridges import _RECENT_OK
from ucm_app.bridges import _recent
from ucm_app.bridges import _sessions
from ucm_app.bridges import _sync_dashboards
from ucm_app.columns_ui import _column_mapper
from ucm_app.columns_ui import _go_wide
from ucm_app.columns_ui import _md_text
from ucm_app.columns_ui import _sample_has_layout
from ucm_app.columns_ui import _wide_mapper
from ucm_app.constants import _BRIDGES_INLINE
from ucm_app.constants import _CSV_AUTOPICK
from ucm_app.constants import _LOG_SUFFIXES
from ucm_app.constants import _SAMPLE_DESCRIPTIONS
from ucm_app.constants import _SAMPLE_FEATURES
from ucm_app.constants import _SAVE_OPEN
from ucm_app.constants import _TABLE_KINDS
from ucm_app.hosting import _CACHE_TTL_MINUTES
from ucm_app.hosting import _running_on_streamlit_cloud
from ucm_app.hosting import _upload_privacy_note
from ucm_app.logdata import _activity_names
from ucm_app.logdata import _export_check
from ucm_app.logdata import _filter_summary
from ucm_app.logdata import _filtered_log_df
from ucm_app.logdata import _filtered_log_export
from ucm_app.logdata import _load_log_df
from ucm_app.logdata import _log_is_interval
from ucm_app.logdata import _privacy_mapping
from ucm_app.logdata import _screen_log
from ucm_app.logio import _arg_fingerprint
from ucm_app.logio import _list_samples
from ucm_app.logio import _read_table_bytes
from ucm_app.logio import _safe_download_name
from ucm_app.mining import _split_attributes
from ucm_app.projects_log import _accept_log_bytes
from ucm_app.projects_log import _log_fingerprint
from ucm_app.projects_log import _normalise_log
from ucm_app.state import _seed_csv_state
from ucm_app.tables import _TABLE_LABELS


def _remember_saved(*args) -> None:
    """A project download's callback: the project of the open log was
    saved (the tutorial's *Save the project*), then as below."""
    st.session_state["_tut_saved_hash"] = st.session_state.get("log_hash")
    _remember_project(*args)


def _remember_project(settings: bytes, title: str, log_name: str,
                      log_sha: str, bundle: bool = False) -> None:
    """Queue a project's settings for the browser's Recent list; the bridge
    writes it on its next render (it also serves as a download callback).
    Also notes what was saved, for 🧭 Next steps (#194)."""
    st.session_state["_guide_saved_fp"] = st.session_state.get(
        "_guide_cfg_fp")
    st.session_state["_guide_ever_saved"] = True
    if not _RECENT_OK:
        return
    import datetime as _dt
    st.session_state["recent_add"] = _recent.entry(
        uuid.uuid4().hex, title, log_name, log_sha or "",
        settings.decode("utf-8", errors="replace"),
        _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="minutes"),
        bundle)


def _take_dashboards_answer(fh, result, token) -> None:
    """What the dashboards bridge answered for the log ``fh``: keep it for
    Save and, once it says the restore ``token`` is written, have the whole
    app run again so that the board is drawn from it."""
    if isinstance(result, dict) and result.get("storage_key", fh) == fh:
        # Reflect the browser's current dashboards for saving (None if none).
        _snap = _sessions.wrap_registry(result.get("registry"))
        if _snap is not None:
            # Which data these dashboards were made on: a project keeps it,
            # and a restore under the privacy step asks for it.
            _snap["key"] = fh
        st.session_state["dashboards_snapshot"] = _snap
        # The tutorial asked to look again (its "Check again" button) and
        # the dashboards have changed since: the app runs once more, so
        # that the mission above the view sees them. Only then: a rerun
        # nobody asked for can cost a click (#282).
        _n_dash = len((result.get("registry") or {}).get("dashboards") or ())
        if st.session_state.get(_tutui.RECHECK, _n_dash) != _n_dash:
            st.session_state.pop(_tutui.RECHECK, None)
            st.rerun()
        # Once the bridge confirms the restore, drop it and rerun a single time
        # so the island re-reads the freshly written localStorage.
        if token and result.get("applied_token") == token:
            st.session_state.pop("pending_dashboards", None)
            if st.session_state.get("_dash_restored_token") != token:
                st.session_state["_dash_restored_token"] = token
                # Bump the restore generation so the Dashboards view's island
                # HTML changes once, forcing the (otherwise-cached) iframe to
                # reload and re-read the freshly written localStorage even if
                # it's already on screen for the same log.
                st.session_state["_dash_gen"] = int(
                    st.session_state.get("_dash_gen", 0)) + 1
                st.rerun()


def _take_waiting_dashboards_answer() -> None:
    """Take the dashboards bridge's answer in ANOTHER bridge's fragment.

    Streamlit's page sends the answers of one tick as one request, for the
    fragment of the first; the others' values reach the session and their
    fragments do not run. The bridges mount together, so this is common
    when a project opens (3 of 4 opens traced in WebKit): a restore written
    after the board was drawn then stayed unacknowledged, and the project
    showed the default Overview for good. So each of the other bridges
    calls this when its own fragment runs."""
    ss = st.session_state
    fh, result = ss.get("_dash_snapshot_fh"), ss.get("dashboards_bridge")
    if fh is None or result is None:
        return
    pending = ss.get("pending_dashboards") or {}
    _take_dashboards_answer(
        fh, result,
        pending.get("token") if pending.get("storage_key") == fh else None)


@st.fragment
def _run_recent_bridge() -> None:
    """Render the invisible Recent bridge: write a queued entry or clear the
    list once, and keep ``recent_items`` (newest first) for the window."""
    ss = st.session_state
    add, clear = ss.get("recent_add"), ss.get("recent_clear", "")
    value = _recent.sync_recent(add=add, clear_token=clear,
                                have=bool(ss.get("recent_items")))
    if not ss.get(_BRIDGES_INLINE) and ss.get("_opening"):
        st.rerun()      # a click came in with the bridge's answer: see above
    if isinstance(value, dict):
        ss["recent_items"] = _recent.items(value)
        if add and value.get("applied") == add["id"]:
            ss.pop("recent_add", None)
        if clear and value.get("cleared") == clear:
            ss.pop("recent_clear", None)
    if not ss.get(_BRIDGES_INLINE):
        _take_waiting_dashboards_answer()


@st.fragment
def _run_dashboards_bridge(fh):
    """Render the invisible dashboards bridge, keep the save snapshot fresh, and
    apply a pending restore exactly once. Keeps the dashboards payload to store
    in a saved project (the versioned envelope) in ``dashboards_snapshot``,
    ``None`` when the browser holds no dashboards for this log. A fragment,
    like the Recent bridge above; the one rerun it asks for itself, after a
    restore, is of the whole app."""
    pending = st.session_state.get("pending_dashboards")
    write = token = None
    if pending and pending.get("storage_key") == fh:
        write, token = pending["registry"], pending["token"]
    nonce = int(st.session_state.get("dash_bridge_nonce", 0))
    # The snapshot is this log's or nothing: a silent bridge (no dashboards
    # for this log) must not leave the previous log's in place.
    if st.session_state.get("_dash_snapshot_fh") != fh:
        st.session_state["_dash_snapshot_fh"] = fh
        st.session_state["dashboards_snapshot"] = None
    result = _sync_dashboards(
        fh, write=write, write_token=token or "", nonce=nonce,
        have=bool(st.session_state.get("dashboards_snapshot")))
    _take_dashboards_answer(fh, result, token)
    return st.session_state.get("dashboards_snapshot")


_CLOUD_MAX_UPLOAD_BYTES = 75 * 1024 * 1024


def _privacy_note() -> None:
    """Where an uploaded log goes and how long it stays, under each
    uploader that takes a log."""
    hosted = _running_on_streamlit_cloud()
    st.caption(
        (":material/public: " if hosted else ":material/lock: ")
        + _upload_privacy_note(hosted, _CACHE_TTL_MINUTES))


#: What the drop zone takes: every log format, and the two project files.
_OPEN_TYPES = ["xes", "gz", "csv", "tsv", "xlsx", "xlsm", "xls", "parquet",
               "zip", "json"]


def _sample_label(p: Path) -> str:
    stem = p.name
    for suffix in _LOG_SUFFIXES:
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    return stem.replace("_", " ").strip() or p.name


def _sample_paths() -> Dict[str, Path]:
    """The bundled samples by label: ClaimsPaymentLog (the walkthrough's
    log) first, then the rest in name order."""
    by_label = {_sample_label(p): p for p in _list_samples()}
    return {k: by_label[k] for k in sorted(
        by_label, key=lambda l: (l != "ClaimsPaymentLog", l.lower()))}


def _size_text(n: int) -> str:
    return (f"{n / (1024 * 1024):.1f} MB" if n >= 1024 * 1024
            else f"{max(1, round(n / 1024))} KB")


def _is_project_file(name: str, data: bytes) -> bool:
    """A project is a ``.json`` settings file or a zip bundle holding
    ``project.json``; any other zip is a zipped log."""
    low = name.lower()
    if low.endswith(".json"):
        return True
    if low.endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                return "project.json" in zf.namelist()
        except Exception:
            return False
    return False


def _pending_from(doc, log_name, log_bytes, log_source):
    """The ``pending_project`` the top of the script applies (see there)."""
    return {
        "config": doc.config,
        "dashboards": doc.dashboards,
        "log_source": log_source,
        "log_name": log_name,
        "expected_sha": doc.log.sha256,
        "csv_columns": doc.log.csv_columns,
        "log_bytes": log_bytes,
        "newer_schema": doc.from_newer_app,
        "tutorial": (doc.extra or {}).get("tutorial"),
    }


def _close_open_window(opening: Optional[str] = None):
    """Close the Open window. ``opening`` names the log or project just
    chosen: the next run then only lets the window go and says so, and the
    run after it does the reading and mining, in view (see "Opening a log,
    in two steps" further down)."""
    for k in ("_open_step", "_open_project", "_open_log"):
        st.session_state.pop(k, None)
    if opening:
        st.session_state["_opening"] = opening


@st.dialog("Open a log or a project", width="large")
def _open_dialog():
    ss = st.session_state
    if "log_bytes" in ss:
        st.info(f"Open now: **{ss['log_name']}**. Opening something else "
                "replaces it — **Save…** the project first to come back to "
                "it.", icon=":material/info:")
    if ss.get("_open_step") == "project":
        _open_project_step()
        return
    if ss.get("_open_step") == "columns":
        _open_columns_step()
        return
    if ss.get("_open_step") == "wide":
        _open_wide_step()
        return

    samples_by_label = _sample_paths()
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        st.markdown("**:material/upload: From your computer**")
        up = st.file_uploader(
            "Drop an event log or a saved project", type=_OPEN_TYPES,
            # Keyed on the nonce _accept_log_bytes bumps, so a file dropped
            # earlier is never offered again for a different log.
            key=f"open_upload::{ss.get('project_uploader_nonce', 0)}",
            help="Logs: XES (plain, .gz or zipped), CSV, Excel or Parquet, "
                 "zipped or not. Projects: .ucmproj.json (settings) or "
                 ".ucmproj.zip (bundle with its log). Upload cap: 1 GB "
                 "locally, 75 MB on the public Community Cloud deployment.")
        _privacy_note()
        st.caption("Recognised automatically: a log opens (a table asks for "
                   "its columns next), a project restores everything.")
        if st.button("Convert a wide table (one row per case)…",
                     icon=":material/view_week:", type="tertiary",
                     key="open_wide_entry",
                     help="A table with one row per case and a date column "
                          "per milestone, turned into an event log (#183)."):
            _go_wide()
            st.rerun(scope="fragment")
        if _RECENT_OK:
            _recent_list()
    with right:
        st.markdown("**:material/science: Bundled samples**")
        labels = list(samples_by_label)
        if labels:
            if ss.get("open_sample") not in labels:
                ss["open_sample"] = labels[0]
            st.radio(
                "Bundled samples", options=labels, key="open_sample",
                label_visibility="collapsed",
                captions=[
                    " · ".join(x for x in (
                        _SAMPLE_DESCRIPTIONS.get(l, ""),
                        _size_text(samples_by_label[l].stat().st_size),
                        ", ".join(_SAMPLE_FEATURES.get(l, ()))) if x)
                    for l in labels],
                disabled=up is not None,
                help="A dropped file takes precedence; remove it to open a "
                     "sample.")
        else:
            st.caption("No bundled samples in this installation.")

    # What the primary button will open.
    doc = plog = None
    data = up.getvalue() if up is not None else None
    rejected = False
    if data is not None:
        if (_running_on_streamlit_cloud()
                and len(data) > _CLOUD_MAX_UPLOAD_BYTES):
            st.error(
                f"This file is {len(data) / (1024 * 1024):.1f} MB, over the "
                "75 MB cap of the public Community Cloud deployment. Run "
                "pm4py-ucm locally to open files up to 1 GB.")
            data, rejected = None, True
    if data is not None and _is_project_file(up.name, data):
        try:
            doc, plog = _sessions.load(data)
        except Exception as exc:
            # Includes a V6 project, refused with its own message.
            st.error(f"Could not open this project: {exc}")
            data, rejected = None, True

    if doc is not None:
        what = "bundle — settings and its log" if plog else "settings"
        st.success(f"Project ({what}), saved on **{doc.log.name}**"
                   + (f" with app {doc.app_version}" if doc.app_version else "")
                   + ".", icon=":material/inventory_2:")
        action = "Open project"
    elif data is not None:
        st.success(f"Event log **{up.name}** · {_size_text(len(data))}.",
                   icon=":material/description:")
        action = "Open log"
    else:
        action = "Open sample"

    st.divider()
    c_gap, c_cancel, c_go = st.columns([3, 1, 1.3])
    if c_cancel.button("Cancel", width="stretch", key="open_cancel"):
        _close_open_window()
        st.rerun()
    if not c_go.button(action, type="primary", width="stretch",
                       key="open_go",
                       disabled=rejected or (action == "Open sample"
                                             and not labels)):
        return
    if doc is not None:
        if plog is not None:
            ss["pending_project"] = _pending_from(
                doc, plog[0], plog[1], "bundle")
            _remember_project(_sessions.save_settings(doc), up.name,
                              doc.log.name, doc.log.sha256, True)
            _close_open_window(doc.log.name)
            st.rerun()
        # A settings file names its log: the next step finds or asks for it.
        ss["_open_project"] = {"data": data, "name": up.name}
        ss["_open_step"] = "project"
        st.rerun(scope="fragment")
    else:
        if data is not None:
            name = up.name
        else:
            path = samples_by_label[ss["open_sample"]]
            name, data = path.name, path.read_bytes()
        if up is None and _sample_has_layout(name):
            # A wide sample, with its layout beside it (#183).
            _go_wide(name, data)
            st.rerun(scope="fragment")
        if _normalise_log(name, data)[2] in _TABLE_KINDS:
            # A table says which column is which first (the column step).
            ss["_open_log"] = {"name": name, "data": data}
            ss["_open_step"] = "columns"
            st.rerun(scope="fragment")
        _accept_log_bytes(name, data)
        _close_open_window(name)
        st.rerun()


def _open_columns_step():
    """Choose · **Columns** · Open: say what each column of a table means,
    check the result, then open it (#188)."""
    ss = st.session_state
    held = ss.get("_open_log") or {}
    name, payload, kind, fh = _normalise_log(held["name"], held["data"])
    st.markdown(f"**:material/table: {name}** · {_TABLE_LABELS[kind]} · "
                f"{_size_text(len(payload))}")
    # A table that looks like one row per case (#183) gets a hint and a way
    # over to the wide step; nothing changes unless it is used.
    hint_key = f"open_wide_hint::{fh}"
    if hint_key not in ss:
        try:
            ss[hint_key] = _wide.looks_wide(
                _read_table_bytes(payload, kind, "", nrows=50),
                _CSV_AUTOPICK[1][1])
        except Exception:
            ss[hint_key] = False
    if ss[hint_key]:
        c_msg, c_btn = st.columns([3, 1.2], vertical_alignment="center")
        c_msg.caption(":material/view_week: This table looks like **one row "
                      "per case**, with a date column per milestone.")
        if c_btn.button("Convert it as a wide table", key="open_to_wide",
                        width="stretch"):
            _go_wide(held["name"], held["data"])
            st.rerun(scope="fragment")
    got = _column_mapper(payload, kind, fh, "open")
    if got is None:
        return
    currency = st.text_input(
        "Currency label", key=f"open_currency::{fh}", max_chars=12,
        value=ss.get("cfg_currency", ""),
        help="Shown after cost figures (e.g. CAD). Display only.")

    st.divider()
    c_back, c_gap, c_cancel, c_go = st.columns([1, 2, 1, 1.3])
    if c_back.button("‹ Back", width="stretch", key="open_cols_back"):
        ss.pop("_open_step", None)
        st.rerun(scope="fragment")
    if c_cancel.button("Cancel", width="stretch", key="open_cols_cancel"):
        _close_open_window()
        st.rerun()
    if c_go.button("Open log", type="primary", width="stretch",
                   key="open_cols_go", disabled=not got["ok"]):
        _accept_log_bytes(held["name"], held["data"])
        _seed_csv_state(got["mapping"], fh)
        # The cost settings are set at the top of the next run, with the
        # log they belong to.
        ss["_open_post"] = {"cfg_cost_cols": list(got["costs"]),
                            "cfg_currency": currency.strip(),
                            f"cost_cols_seeded::{fh}": True}
        _close_open_window(ss.get("log_name"))
        st.rerun()


def _open_wide_step():
    """The Open window's wide-table step (#183), reached from its own
    button: drop a table with one row per case, say which columns are its
    milestones (or load a saved layout), check, then open the event log it
    converts to — as if that log had been uploaded."""
    ss = st.session_state
    held = ss.get("_open_log")
    got = None
    if not held:
        st.markdown("**:material/view_week: A wide table** — one row per "
                    "case, a date column per milestone. It is turned into "
                    "an event log, one event per filled milestone.")
        up = st.file_uploader(
            "Drop the table (CSV, Excel or Parquet)",
            type=["csv", "tsv", "txt", "gz", "zip", "xlsx", "xlsm", "xls",
                  "parquet"], key="open_wide_upload")
        _privacy_note()
        if up is not None:
            if _normalise_log(up.name, up.getvalue())[2] in _TABLE_KINDS:
                _go_wide(up.name, up.getvalue())
                st.rerun(scope="fragment")
            st.error("Not a table: a wide log is a CSV, Excel or Parquet "
                     "file.")
    else:
        name, payload, kind, fh = _normalise_log(held["name"], held["data"])
        st.markdown(f"**:material/view_week: {name}** · "
                    f"{_TABLE_LABELS[kind]} · {_size_text(len(payload))} · "
                    "one row per case")
        got = _wide_mapper(payload, kind, fh, name)

    st.divider()
    c_back, c_gap, c_cancel, c_go = st.columns([1, 2, 1, 1.3])
    if c_back.button("‹ Back", width="stretch", key="open_wide_back"):
        ss.pop("_open_step", None)
        ss.pop("_open_log", None)
        st.rerun(scope="fragment")
    if c_cancel.button("Cancel", width="stretch", key="open_wide_cancel"):
        _close_open_window()
        st.rerun()
    if c_go.button("Open log", type="primary", width="stretch",
                   key="open_wide_go", disabled=not (got and got["ok"])):
        # The converted event log is the log of record from here on, as if
        # that CSV had been uploaded.
        _accept_log_bytes(got["name"], got["csv"])
        # The tutorial's wide missions: this log is the bundled wide
        # sample, converted (its bytes are new, its origin is not).
        if _sample_has_layout(held["name"], held["data"]):
            ss["_tut_wide_hash"] = ss.get("log_hash")
        else:
            ss.pop("_tut_wide_hash", None)
        _seed_csv_state(got["mapping"],
                        _normalise_log(got["name"], got["csv"])[3])
        _close_open_window(ss.get("log_name"))
        st.rerun()


def _reopen_recent(item) -> None:
    """Reopen a Recent entry: straight away when its log is the bundled
    sample it was saved on, else through the project step (its log)."""
    ss = st.session_state
    data = item["settings"].encode("utf-8")
    try:
        doc, _ = _sessions.load(data)
    except Exception as exc:
        st.error(f"Could not reopen {item.get('title', 'it')}: {exc}")
        return
    for path in _sample_paths().values():
        if (path.name == doc.log.name and doc.log.sha256
                and _log_fingerprint(path.name, path.read_bytes())
                == doc.log.sha256):
            ss["pending_project"] = _pending_from(
                doc, path.name, path.read_bytes(), "sample")
            _remember_project(data, item.get("title", "Project"),
                              doc.log.name, doc.log.sha256,
                              bool(item.get("bundle")))
            _close_open_window(doc.log.name)
            st.rerun()
    ss["_open_project"] = {"data": data, "name": item.get("title", "Project")}
    ss["_open_step"] = "project"
    st.rerun(scope="fragment")


def _recent_list() -> None:
    """The Open window's "Recent in this browser" list."""
    ss = st.session_state
    items = ss.get("recent_items") or []
    st.markdown("**:material/history: Recent in this browser**")
    if not items:
        st.caption("Projects you save or open here appear in this list. They "
                   "stay in this browser only, as settings: never the log.")
        return
    for it in items:
        with st.container(border=True):
            c_txt, c_btn = st.columns([4, 1.4], vertical_alignment="center")
            what = "Project bundle (its log is not kept here)" \
                if it.get("bundle") else "Settings"
            c_txt.markdown(
                f"**{_md_text(it.get('title', 'Project'))}**  \n"
                f":gray[{what} · {_md_text(it.get('log_name', ''))} · "
                f"{_md_text(str(it.get('when', ''))[:10])}]")
            if c_btn.button("Reopen", key=f"recent_open::{it['id']}",
                            width="stretch"):
                _reopen_recent(it)
    st.caption("Kept in this browser only (settings, never the log). A "
               "project whose log is a bundled sample reopens in one click; "
               "otherwise the window asks for the log.")
    if st.button("Clear this list", key="recent_clear_btn", type="tertiary",
                 icon=":material/delete_sweep:"):
        ss["recent_clear"] = uuid.uuid4().hex
        _close_open_window()
        st.rerun()


def _save_dismissed() -> None:
    st.session_state.pop(_SAVE_OPEN, None)


def _save_dialog(doc, dash_snapshot, requested: bool = True,
                 ctx: Optional[Mapping[str, Any]] = None):
    """Open the Save… window for the project ``doc`` (built by the gather).
    ``requested`` is False when it is only kept open across a run that did
    not ask for it: if that run opened another window, this one gives way
    (Streamlit shows one window at a time)."""
    from streamlit.errors import StreamlitAPIException
    ss = st.session_state
    if not ss.get(_SAVE_OPEN):
        # A window newly opened: its "Include my tutorial progress" box is
        # a new widget, clear, whatever an earlier window's was.
        ss["_save_open_n"] = int(ss.get("_save_open_n") or 0) + 1
    ss[_SAVE_OPEN] = True
    try:
        _save_window(doc, dash_snapshot, dict(ctx or {}))
    except StreamlitAPIException as exc:
        ss.pop(_SAVE_OPEN, None)
        if requested or "dialog" not in str(exc).lower():
            raise


def _bytes_text(n: int) -> str:
    return (f"{n / (1024 * 1024):.1f} MB" if n >= 1024 * 1024
            else f"{max(1, round(n / 1024))} KB")


def _project_captures(doc, n_dash: int) -> str:
    """One line on what a project keeps, from what this one actually holds."""
    cfg = doc.config or {}
    bits = ["the log reference", "miner settings"]
    spec = dict(tuple(p) for p in (cfg.get("filter_spec") or []))
    if any(k != "rename_map" for k in spec):
        bits.append("filters")
    if "rename_map" in spec:
        bits.append("renamed activities")
    bits += ["performers", "costs", "the overlay",
             "split, family and scenario settings", "the open view"]
    if n_dash:
        bits.append(f"{n_dash} dashboard{'s' if n_dash != 1 else ''}")
    return "Captures " + ", ".join(bits[:-1]) + " and " + bits[-1] + "."


@st.dialog("Save or export", width="large", on_dismiss=_save_dismissed)
def _save_window(doc, dash_snapshot, _save_ctx):
    ss = st.session_state
    log_name, file_hash = doc.log.name, doc.log.sha256
    # The name of every file below: the log's, until it is changed. Kept in a
    # plain entry too: Streamlit drops the field's own value while the window
    # is closed, and the name should be there when it reopens.
    if ss.get("_save_name_for") != (file_hash, log_name):
        ss["_save_name_keep"] = Path(log_name).stem or "project"
        ss["_save_name_for"] = (file_hash, log_name)
        ss.pop("save_name", None)
    if "save_name" not in ss:
        ss["save_name"] = ss["_save_name_keep"]
    regs = ((dash_snapshot or {}).get("registry") or {}).get(
        "dashboards") or []
    c_name, c_what = st.columns([1, 1.4], vertical_alignment="bottom")
    name = c_name.text_input("Name (used for every file below)",
                             key="save_name", max_chars=80)
    ss["_save_name_keep"] = name
    c_what.caption(_project_captures(doc, len(regs)))
    stem = _safe_download_name(name.strip() or "project", "")
    # The tutorial's progress names a learner: it travels only when asked.
    _ts = ss.get("_tut")
    if _tut.has_progress(_ts) and st.checkbox(
            "Include my tutorial progress", value=False,
            key=f"save_tutorial_{int(ss.get('_save_open_n') or 0)}",
            help="Off: the files below hold nothing of the tutorial. On: "
                 "the settings file and the bundle (pseudonymised or not) "
                 "also hold your random learner id"
                 + (f", your name ({_ts.get('name')})" if _ts.get("name")
                    else "")
                 + ", the missions done and the timestamped history of "
                 "what you did in the tutorial. Whoever opens the project "
                 "with no progress of their own carries on as you. Leave it "
                 "off for a project you hand out or submit."):
        import dataclasses as _dc
        doc = _dc.replace(doc, extra={
            **(doc.extra or {}), "tutorial": _tut.dump(_ts).decode("ascii")})

    st.markdown("**Project — to resume later or share**")
    settings = _sessions.save_settings(doc)
    k_set, k_bundle, k_py = st.columns(3)
    with k_set.container(border=True):
        st.markdown("**:material/description: Settings only**")
        st.caption(f"`{stem}.ucmproj.json` · {_bytes_text(len(settings))}")
        st.markdown("Reopens on the same log. Best for a bundled sample or "
                    "a log the other person already has.")
        st.download_button(
            "Download", data=settings, file_name=f"{stem}.ucmproj.json",
            mime="application/json", width="stretch", icon=":material/download:",
            key="save_settings_dl", on_click=_remember_saved,
            args=(settings, f"{stem}.ucmproj.json", log_name, file_hash,
                  False))
    with k_bundle.container(border=True):
        st.markdown("**:material/inventory_2: Bundle (log inside)** "
                    ":red-badge[to share]")
        committed = dict(ss.get(_fw.COMMITTED) or {})
        priv = _fw.coerce_privacy(committed.get("pseudonymise"))
        log_args = (ss["log_bytes"], ss.get("log_kind", ""),
                    ss.get("applied_csv_columns"), ss.get("log_hash", ""))
        if priv:
            from sessions.privacy import NamesLost, pseudonymised_bundle
            plog = _filtered_log_df(log_args[0], log_args[1], log_args[2],
                                    (("pseudonymise", priv),), log_args[3])
            pmap = _privacy_mapping(log_args[0], log_args[1], log_args[2],
                                    priv, log_args[3])
            # The log before the privacy step, row for row: a cost model is
            # priced on it when the step shifts the dates.
            raw = _filtered_log_df(log_args[0], log_args[1], log_args[2],
                                   (), log_args[3])
            try:
                bundle = pseudonymised_bundle(doc, plog, pmap, log_name,
                                              original_log=raw)
            except NamesLost as exc:
                bundle = None
                st.warning(f"No bundle to download. {exc}")
        else:
            bundle = _sessions.save_bundle(doc, log_name, ss["log_bytes"])
        if bundle is not None:
            st.caption(f"`{stem}.ucmproj.zip` · {_bytes_text(len(bundle))}")
        # The export check (#264), on the log the bundle carries: the whole
        # log behind the privacy step, never the other filters.
        # Only when asked for (off by default): nothing is computed
        # for it otherwise.
        chk_on = bool(ss.get(_EXPORT_CHECK_ON))
        if bundle is None:
            chk_bundle = None
        elif chk_on and priv:
            # On the log the bundle WRITES: with prices frozen behind a
            # date shift it has a column the privacy step alone does not.
            chk_bundle = _bundle_export_check(doc, plog, pmap, raw, priv,
                                              bundle)
        else:
            chk_bundle = _save_export_check(
                log_args, (), ()) if chk_on else None
        if bundle is None:
            pass
        elif priv:
            st.markdown("Self-contained: anyone can reopen it with "
                        "**Open…**. It ships the **pseudonymised** log, "
                        "never the original nor the mapping.")
            from sessions.privacy import left_out
            _out = left_out(doc, pmap)
            _parts = []
            if _out["dashboards"]:
                _n = _out["dashboards"]
                _parts.append(
                    f"your {_n} dashboard{'s' if _n != 1 else ''} (a "
                    "filter or a segment can name a person or a case of "
                    "the original log; they stay in this browser)")
            if _out["people"]:
                _n = _out["people"]
                # Stored references, not people: a calendar kept inside
                # the cost model repeats the project's assignments.
                _parts.append(
                    f"{_n} stored reference{'s' if _n != 1 else ''} (a "
                    "rate, a shift assignment or a permission) to someone "
                    "whom the shared log does not name")
            if _out["cost_model"]:
                _parts.append("your cost model (the privacy step hides the "
                              "prices it gives to events, `cost:model`)")
            if _parts:
                st.caption(":material/visibility_off: Left out of this "
                           "bundle: " + "; ".join(_parts) + ".")
            if _out.get("permissions"):
                # The authorisation check keeps its coverage (#349): say
                # what the recipient's check loses.
                _np = _out["permissions"]
                _bare = _out.get("uncovered") or []
                _msg = (f"{_np} permission row{'s' if _np != 1 else ''} "
                        f"{'name' if _np != 1 else 'names'} someone the "
                        "protected log does not hold: left out, their "
                        "activities stay checked, so the recipient's check "
                        "can show more violations than yours")
                if _bare:
                    _msg += ("; with no one permitted at all: "
                             + ", ".join(f"`{a}`" for a in _bare[:8])
                             + (f" and {len(_bare) - 8} more"
                                if len(_bare) > 8 else ""))
                st.caption(":material/rule: " + _msg + ". The recipient "
                           "is told how many rows went.")
            st.caption(
                ":material/info: The privacy step protects the log this "
                "bundle carries and the settings that name its people. It "
                "is not a guarantee for everything a project can hold. "
                "To hand protected data on, the filtered log below is "
                "the surer file. Opened here as a new log, it starts "
                "without this log's cost model and calendar; dashboards "
                "are kept per file, so it starts without yours too.")
        else:
            st.markdown("Self-contained: anyone can reopen it with "
                        "**Open…**. It ships the event data.")
        want = st.checkbox(
            "Pseudonymise cases, people and chosen attributes first",
            value=bool(priv), key=f"save_pseudonymise_{bool(priv)}",
            help="Turns on the Privacy step of *Filter the log…* (case IDs "
                 "and resources; choose more there) and re-mines, so every "
                 "view and export shows what you share. Untick to turn it "
                 "off.")
        if want != bool(priv):
            new = (_fw.coerce_privacy(dict(_fw.PRIVACY_DEFAULTS))
                   if want else None)
            ss[_fw.COMMITTED] = _filterui.privacy_switch(
                log_args, priv, new, committed)
            ss["_save_requested"] = True     # reopen on the re-mined run
            st.rerun()
        _export_check_line(chk_bundle)
        st.download_button(
            "Download", data=bundle or b"", file_name=f"{stem}.ucmproj.zip",
            mime="application/zip", width="stretch", type="primary",
            disabled=bundle is None,
            icon=":material/download:", key="save_bundle_dl",
            on_click=_remember_saved,
            args=(settings, f"{stem}.ucmproj.zip", log_name, file_hash,
                  True))
    with k_py.container(border=True):
        st.markdown("**:material/code: Python pipeline**")
        st.caption(f"`{stem}_pipeline.zip` · `.py` + `.ipynb`")
        # All three on by default: the emitted pipeline reproduces the whole
        # analysis; a section the session did not use no-ops at runtime.
        inc_scn = st.checkbox(
            "Scenario synthesis", value=True, key="codegen_scenarios",
            help="Adds the executable-scenario pipeline (re-mines, slower).")
        inc_fam = st.checkbox(
            "Model family", value=True, key="codegen_family",
            help="Adds the per-attribute family, umbrella and statistics "
                 "report (skipped at runtime without family attributes).")
        inc_dash = st.checkbox(
            f"Dashboards ({len(regs)})", value=True, key="codegen_dashboards",
            help="Renders each saved dashboard to a self-contained "
                 "interactive HTML file.")
        kw = dict(include_scenarios=inc_scn, include_family=inc_fam,
                  include_dashboards=inc_dash)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f"{stem}_pipeline.py",
                        _sessions.generate_script(doc, **kw))
            zf.writestr(f"{stem}_pipeline.ipynb",
                        _sessions.generate_notebook(doc, **kw))
        st.download_button(
            "Download", data=buf.getvalue(), file_name=f"{stem}_pipeline.zip",
            mime="application/zip", width="stretch",
            icon=":material/download:", key="save_python_dl",
            help="A runnable .py script (a faithful replay of this session) "
                 "and a tutorial notebook that runs each step inline.")

    if priv:
        _names_review(raw, log_args[3], (doc.config or {}).get(
            "resource_attribute"))
    st.markdown("**Data**")
    d_log, d_model = st.columns([1.15, 1])
    chk_log = _save_export_check(
        (log_args[0], log_args[1], _save_ctx.get("csv_columns"),
         log_args[3]),
        _save_ctx.get("filter_spec") or (),
        tuple(_save_ctx.get("dropped") or ())) if chk_on else None
    with d_log.container(border=True):
        _save_log_export(stem, _save_ctx)
        _export_check_line(chk_log)
    with d_model.container(border=True):
        st.markdown("**:material/route: Model files**")
        st.caption("SVG · PNG · .jucm · BPMN stay next to the diagram, in "
                   "the Model view's **Export** menu.")

    _export_check_details(chk_bundle, chk_log, bool(priv))

    st.divider()
    f_note, f_close = st.columns([4, 1], vertical_alignment="center")
    if _BRIDGE_OK:
        if regs:
            widgets = sum(len(d.get("specs") or []) for d in regs)
            f_note.caption(
                f"Includes {len(regs)} dashboard"
                f"{'s' if len(regs) != 1 else ''} ({widgets} widget"
                f"{'s' if widgets != 1 else ''}), read from this browser.")
        else:
            f_note.caption("No saved dashboards yet: build one in the "
                           "**Dashboards** view to include it.")
        if f_note.button("↻ Refresh dashboards from browser",
                         type="tertiary", key="save_dash_refresh",
                         help="Re-read the Dashboards view's current widgets "
                              "before saving."):
            ss["dash_bridge_nonce"] = int(ss.get("dash_bridge_nonce", 0)) + 1
            ss["_save_requested"] = True      # come back to this window
            st.rerun()
    if f_close.button("Close", width="stretch", key="save_close"):
        ss.pop(_SAVE_OPEN, None)
        st.rerun()
    _guideui.inline("save", here="save")


def _names_review(raw, log_hash, also) -> None:
    """The names that the privacy step leaves as they are, those to look at
    first (#382): a label can name a person too. ``raw`` is the log before
    the step, whose performers (and those of the column ``also``) tell which
    labels hold a name."""
    from pm4py_ucm.project.filters import apply_rename
    from pm4py_ucm.util.approved_names import names_to_review
    ss = st.session_state
    renames = dict(ss.get("rename_map_applied") or {})
    key = (log_hash, tuple(sorted(renames.items())), also)
    memo = ss.get("_names_review_memo")
    if not memo or memo[0] != key:
        memo = (key, names_to_review(apply_rename(raw, renames),
                                     [also] if also else ()))
        ss["_names_review_memo"] = memo
    rows = memo[1]
    first = sum(bool(r["look_at"]) for r in rows)
    st.caption(
        ":material/label: The privacy step changes no name of an activity "
        "or a column, and the files can hold these. Read them before you "
        "share one"
        + (f": {first} to look at first." if first else ".")
        + (" The bundle and the filtered log hold the new names only. "
           "*Settings only* and the Python pipeline also hold the names "
           "that activities had before: do not share those two."
           if renames else ""))
    with st.expander(f"Names of activities and columns ({len(rows)})",
                     icon=":material/label:"):
        st.dataframe(
            pd.DataFrame([{
                "Name": r["name"], "Kind": r["what"].capitalize(),
                "Cases": r["cases"] if r["what"] == "activity" else None,
                "Why look at it": r["look_at"].capitalize()}
                for r in rows]),
            hide_index=True, height=min(36 * (len(rows) + 1) + 3, 300),
            placeholder="",
            alt="Names that the shared files can hold, those to look at first")
        st.caption("These are the names of the whole log: a file without "
                   "some columns or activities holds fewer. A name without "
                   "a reason can still name someone: only you can tell. Rename an activity here. For a column, "
                   "rename it in the file you started from.")
        if st.button("Rename activities…", key="save_rename",
                     icon=":material/edit:"):
            ss.pop(_SAVE_OPEN, None)
            ss["_rename_requested"] = True
            st.rerun()


#: Whether the Save window runs the export check (#264): a choice of the
#: session, off until asked for, so a session that shares nothing pays
#: nothing for it.
_EXPORT_CHECK_ON = "_export_check_on"


def _export_check_toggled() -> None:
    ss = st.session_state
    ss[_EXPORT_CHECK_ON] = bool(ss.get("save_export_check"))


def _save_export_check(log, spec, dropped):
    """The export check (#264) of the log a download carries (``log`` =
    (bytes, kind, csv_columns, file_hash)), or the error's text."""
    ss = st.session_state
    try:
        with st.spinner("Checking what the file contains…"):
            return _export_check(
                log[0], log[1], log[2], spec, log[3], dropped, _filterui.min_group(),
                tuple(ss.get("cfg_cost_cols") or ()))
    except Exception as exc:      # a check must never block a download
        return f"{type(exc).__name__}: {exc}"


def _bundle_export_check(doc, plog, pmap, raw, priv, bundle: bytes):
    """The export check of a pseudonymised bundle, read from the log the
    bundle writes (``sessions.privacy.bundle_log``). Kept for the bundle
    at hand: the window reruns on every click in it."""
    ss = st.session_state
    cost = tuple(ss.get("cfg_cost_cols") or ())
    # The settings too: two settings can write the same bundle (case ids
    # that already read "Case 1" are the same with and without the
    # step), and the report says which treatment was applied.
    key = (hashlib.sha256(bundle).hexdigest(), _filterui.min_group(), cost,
           repr(priv))
    memo = ss.get("_bundle_check_memo")
    if memo and memo[0] == key:
        return memo[1]
    try:
        from pm4py_ucm.util.privacy import export_check
        from sessions.privacy import bundle_log
        with st.spinner("Checking what the file contains…"):
            frame, _frozen = bundle_log(doc, plog, pmap, original_log=raw)
            report = export_check(frame, priv, min_group=_filterui.min_group(),
                                  cost_columns=cost)
    except Exception as exc:      # a check must never block a download
        report = f"{type(exc).__name__}: {exc}"
    ss["_bundle_check_memo"] = (key, report)
    return report


def _export_check_line(report) -> None:
    """One line on a download's card: what the check found (nothing while
    the check is off)."""
    if report is None:
        return
    if isinstance(report, str):
        st.caption(":material/policy: Export check not available "
                   f"({report}).")
        return
    icon = (":material/warning:" if report.warnings
            else ":material/info:" if report.notes
            else ":material/check_circle:")
    st.caption(f"{icon} **Export check**: {report.summary()}"
               + (" (details below)." if report.findings else "."))


def _export_check_body(report) -> None:
    if isinstance(report, str):
        st.caption(f"Not available ({report}).")
        return
    st.caption(f"{report.n_cases:,} cases · {report.n_events:,} events · "
               f"smallest group {report.min_group} (*Filter the log… › "
               "Privacy*).")
    if not report.findings:
        st.markdown(":material/check_circle: Nothing found, one column at "
                    "a time.")
    for f in report.findings:
        st.markdown((":material/warning: " if f.level == "warning"
                     else ":material/info: ")
                    + f"{f.message} *{f.remedy}*")
    table = report.columns.rename(columns={
        "column": "Column", "treatment": "Treatment", "level": "Level",
        "distinct": "Distinct values",
        "sample": "A value, as the recipient sees it"})
    st.dataframe(table, hide_index=True, width="stretch",
                 height=min(36 * (len(table) + 1) + 3, 300))


def _export_check_details(chk_bundle, chk_log, privacy_on: bool) -> None:
    """What each file with event data contains, and what in it could still
    point to a person (#264). It informs; no download waits for it."""
    ss = st.session_state
    # Off by default, and for the session only: the widget's own value is
    # dropped while the window is closed, so a plain entry keeps it.
    if "save_export_check" not in ss:
        ss["save_export_check"] = bool(ss.get(_EXPORT_CHECK_ON))
    st.toggle(
        "Export check: list what the bundle and the filtered log contain",
        key="save_export_check", on_change=_export_check_toggled,
        help="Off by default. On, it reads the log to list every column "
             "with its treatment and to flag what could still point to a "
             "person (original IDs, free text, small groups, rare paths, "
             "exact dates). It informs: no download waits for it. Useful "
             "before sharing a log; not needed otherwise.")
    if chk_bundle is None and chk_log is None:
        return
    with st.expander("Export check: what these files contain",
                     icon=":material/policy:", expanded=True):
        st.caption("Read from the privacy settings, one column at a time: "
                   "a case that is alone on a *combination* of attributes "
                   "is not found. Pseudonymised is not anonymous.")
        t_bundle, t_log = st.tabs(["Bundle", "Filtered event log"])
        with t_bundle:
            inside = ("the whole **pseudonymised** log" if privacy_on
                      else "the **original** log, as you opened it")
            extra = ""
            if not isinstance(chk_bundle, str) and \
                    not isinstance(chk_log, str) and \
                    chk_bundle.n_cases > chk_log.n_cases:
                extra = (f" The {chk_bundle.n_cases - chk_log.n_cases:,} "
                         "cases your other filters leave out are inside: "
                         "the recipient can lift those filters. To share "
                         "only the filtered cases, send the filtered log.")
            st.markdown(f"The bundle carries {inside}." + extra)
            _export_check_body(chk_bundle)
        with t_log:
            st.markdown("The XES and CSV carry the log after every filter"
                        + ("" if privacy_on else
                           ", **without** the privacy step (it is off)")
                        + ".")
            _export_check_body(chk_log)


def _save_log_export(stem: str, _save_ctx) -> None:
    """The filtered event log — the exact log the model was mined from — as
    XES or CSV, built on request (moved here from the Model view, #189)."""
    ss = st.session_state
    st.markdown("**:material/description: Filtered event log**")
    spec = _save_ctx.get("filter_spec") or ()
    dropped = tuple(_save_ctx.get("dropped") or ())
    filtered = bool(spec)
    note = (("The filtered log " if filtered else "The full log ")
            + "the model was mined from.")
    if filtered:
        note += f" Active filter: {_filter_summary(spec)}."
    if dropped:
        note += (f" Without the {len(dropped):,} cases dropped with the "
                 "infrequent paths.")
    st.caption(note)
    # A mapping change can turn a retained attribute into a protected ID.
    # Match the serialiser's inputs, including the table mapping and sheet.
    identity = _arg_fingerprint(ss["log_hash"], ss["log_kind"],
                                _save_ctx.get("csv_columns"), spec, dropped)
    key = f"logexp::{identity}"
    if key not in ss:
        if st.button("Prepare XES and CSV", key="logexp_prepare",
                     icon=":material/build:",
                     help="Serialise the log the model was mined from. Built "
                          "only when you ask."):
            with st.spinner("Serialising the event log…"):
                try:
                    ss[key] = _filtered_log_export(
                        ss["log_bytes"], ss["log_kind"],
                        _save_ctx.get("csv_columns"), spec, ss["log_hash"],
                        dropped)
                except Exception as exc:
                    st.warning(f"Log export failed: {exc}")
            st.rerun(scope="fragment")
        return
    xes_b, csv_b, n_cases, n_events = ss[key]
    lstem = stem
    if filtered:
        lstem += "_filtered_" + _filter_summary(spec)
    if dropped:
        lstem += "_pruned"
    st.caption(f"{n_cases:,} cases · {n_events:,} events.")
    b1, b2 = st.columns(2)
    b1.download_button("XES", data=xes_b,
                       file_name=_safe_download_name(lstem, ".xes"),
                       mime="application/xml", key="logexp_xes",
                       width="stretch", icon=":material/download:")
    b2.download_button("CSV", data=csv_b,
                       file_name=_safe_download_name(lstem, ".csv"),
                       mime="text/csv", key="logexp_csv", width="stretch",
                       icon=":material/download:")


def _open_project_step():
    """A settings-only project names the log it was saved on: offer the
    bundled sample or the open log when they are that file, or ask for it."""
    ss = st.session_state
    held = ss.get("_open_project") or {}
    try:
        doc, _ = _sessions.load(held["data"])
    except Exception as exc:  # it loaded a moment ago; be safe anyway
        st.error(f"Could not open this project: {exc}")
        return
    want_name, want_sha = doc.log.name, doc.log.sha256
    st.markdown(f"**:material/inventory_2: {held.get('name', 'Project')}**")
    st.caption(
        f"Saved on `{want_name}`"
        + (f" (fingerprint {want_sha[:6]}…{want_sha[-3:]})" if want_sha else "")
        + (f" · app {doc.app_version}" if doc.app_version else "")
        + (f" · {doc.created_utc[:10]}" if doc.created_utc else ""))

    options: Dict[str, Dict] = {}
    for label, path in _sample_paths().items():
        if path.name == want_name:
            same = _log_fingerprint(path.name, path.read_bytes()) == want_sha
            options[f"Use the bundled sample {label}"
                    + (" — ✓ same file" if same else
                       " — a different version")] = {
                "kind": "sample", "path": path}
    if "log_bytes" in ss:
        same = ss.get("log_hash") == want_sha
        options[f"Use the open log {ss['log_name']}"
                + (" — ✓ same file" if same else " — a different file")] = {
            "kind": "open"}
    options["Supply the log myself"] = {"kind": "upload"}
    pick = st.radio("Its log", options=list(options), key="open_proj_pick",
                    help="A different file is accepted with a warning: "
                         "filters and renames are re-applied by name.")
    choice = options[pick]
    log_up = None
    if choice["kind"] == "upload":
        log_up = st.file_uploader(
            "Drop the log", type=_OPEN_TYPES[:-1],
            key=f"open_proj_log::{ss.get('project_uploader_nonce', 0)}")
        _privacy_note()
        if log_up is not None and want_sha and _log_fingerprint(
                log_up.name, log_up.getvalue()) != want_sha:
            st.warning("This is not the file the project was saved on; its "
                       "settings will be applied anyway.",
                       icon=":material/warning:")

    st.divider()
    c_back, c_gap, c_cancel, c_go = st.columns([1, 2, 1, 1.3])
    if c_back.button("‹ Back", width="stretch", key="open_back"):
        ss.pop("_open_step", None)
        st.rerun(scope="fragment")
    if c_cancel.button("Cancel", width="stretch", key="open_proj_cancel"):
        _close_open_window()
        st.rerun()
    ready = choice["kind"] != "upload" or log_up is not None
    if c_go.button("Open project", type="primary", width="stretch",
                   key="open_proj_go", disabled=not ready):
        if choice["kind"] == "sample":
            p = choice["path"]
            ss["pending_project"] = _pending_from(
                doc, p.name, p.read_bytes(), "sample")
        elif choice["kind"] == "upload":
            ss["pending_project"] = _pending_from(
                doc, log_up.name, log_up.getvalue(), "upload")
        else:
            # The open log's own bytes, so the project is applied at the top
            # of the next run, before the sidebar's widgets exist (writing
            # their keys after they are drawn raises). Re-accepting the same
            # bytes is a no-op.
            ss["pending_project"] = _pending_from(
                doc, ss["log_name"], ss["log_bytes"], "open")
        _remember_project(held["data"], held.get("name", "Project"),
                          want_name, want_sha, False)
        _close_open_window(want_name)
        st.rerun()


# The first run on a new log parses and profiles it (1–3 s on the bundled
# samples, much longer on a big upload) before mining's own progress box
# appears, and that work happened behind a blank page. Do it here, once per
# log, inside a status box that names each step and the counts it found.
# Every helper is cached, so the rest of the run reuses these results.
def _read_new_log() -> None:
    ss = st.session_state
    name, kind, data = ss["log_name"], ss.get("log_kind", ""), ss["log_bytes"]
    cols, fh = ss.get("applied_csv_columns"), ss["log_hash"]
    with st.status(f"Reading {name} ({_size_text(len(data))})…",
                   expanded=True) as box:
        t0 = time.time()
        st.write(":material/description: Parsing the events…")
        df = _load_log_df(data, kind, cols, fh)
        n_cases = int(df["case:concept:name"].nunique())
        st.write(f":material/check: {n_cases:,} cases · {len(df):,} events · "
                 f"{df['concept:name'].nunique():,} activities")
        st.write(":material/query_stats: Profiling it (variants, timestamps, "
                 "case attributes)…")
        _log_is_interval(data, kind, cols, fh)
        _activity_names(data, kind, cols, fh)
        _screen_log(data, kind, cols, (), fh)
        _split_attributes(data, kind, cols, (), fh)
        box.update(
            label=(f"Read {name}: {n_cases:,} cases, {len(df):,} events "
                   f"({time.time() - t0:.1f} s). Mining comes next."),
            state="complete", expanded=False)
    ss["_read_fh"] = fh
