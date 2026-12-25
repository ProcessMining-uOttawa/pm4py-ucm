"""Reading event logs: samples, zips, CSV / Excel / Parquet bytes, column mapping.

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path
from typing import List

import pandas as pd
import streamlit as st

from pm4py_ucm.project.logs import (  # noqa: F401 - the app's names
    extract_xes_from_zip as _extract_xes_from_zip,
    plain_xes_bytes as _plain_xes_bytes,
)
from pm4py_ucm.project import tables as _tables
from pm4py_ucm.project.tables import (  # noqa: F401 - the app's names
    csv_read_options as _csv_read_options,
    engine_missing as _engine_missing,
    mapped_sheet as _csv_sheet,
    mapped_start as _csv_start_col,
    mapping_tuple as _csv_mapping_tuple,
    read_csv_bytes as _read_csv_bytes,
    read_table_bytes as _read_table_bytes,
    table_kind as _table_kind_of,
    text_or_missing,
    dayfirst_ambiguous,
    zip_table_member as _zip_table_member,
)

from ucm_app.hosting import _CACHE_TTL
from ucm_app.constants import (
    _CSV_AUTOPICK,
    _LOG_SUFFIXES,
    _NONE_OPT,
    _SAMPLES_DIR,
)


# ---------------------------------------------------------------------------
# Helpers (file IO, sample listing, name sanitisation)
# ---------------------------------------------------------------------------

def _list_samples() -> List[Path]:
    if not _SAMPLES_DIR.is_dir():
        return []
    out: List[Path] = []
    for p in _SAMPLES_DIR.iterdir():
        if not p.is_file():
            continue
        name = p.name.lower()
        if name.endswith(_LOG_SUFFIXES):
            out.append(p)
    return sorted(out, key=lambda p: p.name.lower())


def _safe_download_name(stem: str, ext: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    if not cleaned:
        cleaned = "model"
    return f"{cleaned}{ext}"


def _autopick_column(columns, candidates, *, include_none, fallback_index):
    return _tables.autopick_column(
        columns, candidates, include_none=include_none,
        fallback_index=fallback_index, none=_NONE_OPT)


def _seed_csv_selectors(columns):
    for i, (key, cands, with_none) in enumerate(_CSV_AUTOPICK):
        st.session_state[key] = _autopick_column(
            columns, cands, include_none=with_none, fallback_index=i,
        )
    # The completion timestamp falls back to a position when no name
    # matches, and that position can be the start column itself.
    if st.session_state["csv_start"] == st.session_state["csv_timestamp"]:
        st.session_state["csv_start"] = _NONE_OPT
    st.session_state["csv_dayfirst"] = False


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _excel_sheets(log_bytes: bytes, _file_hash: str) -> List[str]:
    """The worksheet names of an uploaded workbook, in file order."""
    try:
        with pd.ExcelFile(io.BytesIO(log_bytes)) as xf:
            return [str(s) for s in xf.sheet_names]
    except ImportError as exc:
        raise _engine_missing("xlsx", exc) from exc


@st.cache_data(show_spinner="Reading the columns...", ttl=_CACHE_TTL)
def _table_columns(log_bytes: bytes, log_kind: str, sheet: str,
                   _file_hash: str) -> List[str]:
    """The column names of the uploaded table (of ``sheet``, for a workbook).

    A CSV whose header pandas cannot read is retried with the ``csv``
    module, so the panel can still show something; the other kinds let
    their reader's error through, since it names the missing engine.
    """
    try:
        df_head = _read_table_bytes(log_bytes, log_kind, sheet, nrows=0)
        return list(df_head.columns)
    except Exception:
        if log_kind != "csv":
            raise
        import csv as _csv
        opts = _csv_read_options(log_bytes)
        text = log_bytes.decode(opts["encoding"], errors="replace").splitlines()
        if not text:
            return []
        reader = _csv.reader(text[:1], delimiter=opts["sep"])
        return next(reader, [])


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _csv_dayfirst_ambiguous(csv_bytes: bytes, log_kind: str, sheet: str,
                            ts_col: str, _file_hash: str) -> bool:
    """True when the timestamp column reads *differently* day-first.

    ``03/06/2024`` is 6 March or 3 June depending on the locale that wrote
    it. pandas picks month-first and says nothing, so the order of events
    inside a case can be silently wrong. Parse a sample both ways: if both
    succeed and disagree anywhere, the mapping panel says so beside the
    day-first switch. ISO stamps (``2024-06-03``) parse identically either
    way and never trigger this.
    """
    return dayfirst_ambiguous(csv_bytes, log_kind, sheet, ts_col)


@st.cache_data(show_spinner="Checking the column mapping...", ttl=_CACHE_TTL)
def _csv_mapping_problem(csv_bytes: bytes, log_kind: str, csv_columns,
                         _file_hash: str):
    """A one-line reason the applied CSV mapping cannot be mined, or None.

    Formats the first few thousand rows exactly as the mining path does
    (:func:`_format_csv_df`), so a timestamp column that does not parse — or
    an id/activity column that is missing — is reported in the mapping panel
    the moment the mapping is applied, instead of as an opaque crash from the
    first pm4py call several screens later.
    """
    try:
        head = _read_table_bytes(csv_bytes, log_kind, _csv_sheet(csv_columns),
                                 nrows=5000, text_cols=csv_columns[:1])
        _format_csv_df(head, *csv_columns[:7])
    except Exception as exc:
        return str(exc)
    return None


def _csv_start_caption(csv_columns, late: int = 0) -> str:
    """`` · start: `col` `` for the "Read from" captions, or nothing.

    ``late`` adds the number of starts found after their completion: the
    warning about them sits in the mapping panel, which is collapsed once
    the mapping is applied.
    """
    sheet = _csv_sheet(csv_columns)
    sheet_txt = f" · sheet: `{sheet}`" if sheet else ""
    start = _csv_start_col(csv_columns)
    if not start:
        return sheet_txt
    note = (f" ({late:,} start(s) after their completion, counted from "
            "the completion)" if late else "")
    return f" · start: `{start}`{note}{sheet_txt}"


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _csv_late_starts(csv_bytes: bytes, log_kind: str, csv_columns,
                     _file_hash: str):
    """``(late, checked)``: rows whose start is after their completion.

    Counted on the rows :func:`_csv_mapping_problem` checks. A mapping where
    *most* starts are late is refused there (the two columns are swapped);
    the odd late start is kept and said aloud, because the time metrics then
    count that event from its completion.
    """
    if not _csv_start_col(csv_columns):
        return (0, 0)
    try:
        head = _format_csv_df(
            _read_table_bytes(csv_bytes, log_kind, _csv_sheet(csv_columns),
                              nrows=5000, text_cols=csv_columns[:1]),
            *csv_columns[:7])
        start = head["start_timestamp"]
        late = start.notna() & (start > head["time:timestamp"])
        return (int(late.sum()), int(len(head)))
    except Exception:
        return (0, 0)


def _html_escape_min(text: str) -> str:
    """Escape text bound for the rail's raw-HTML markup.

    Log names and attribute names are user-supplied — an uploaded file
    called ``<img onerror=...>.xes`` would otherwise be injected straight
    into the page by ``unsafe_allow_html``.
    """
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _arg_fingerprint(*args) -> str:
    return hashlib.sha256(repr(args).encode("utf-8")).hexdigest()


# Imports from sibling modules that import this one back: placed after
# every definition so either module can be imported first (#196).
from ucm_app.tables import (
    _format_csv_df,
)
