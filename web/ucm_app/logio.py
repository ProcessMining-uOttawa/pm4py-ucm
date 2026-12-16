"""Reading event logs: samples, zips, CSV / Excel / Parquet bytes, column mapping.

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import streamlit as st

from ucm_app.hosting import _CACHE_TTL
from ucm_app.constants import (
    _CSV_AUTOPICK,
    _LOG_SUFFIXES,
    _NONE_OPT,
    _SAMPLES_DIR,
    _TABLE_SUFFIXES,
)


def _table_kind_of(name: str) -> "Optional[str]":
    """``"csv"`` / ``"xlsx"`` / ``"parquet"`` from a file name, or None."""
    low = (name or "").lower()
    for suffix, kind in _TABLE_SUFFIXES.items():
        if low.endswith(suffix):
            return kind
    return None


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


def _extract_xes_from_zip(zip_bytes: bytes) -> bytes:
    """Pick a single .xes / .xes.gz entry, guarding against zip-slip."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            parts = Path(name).parts
            if name.startswith("/") or ".." in parts:
                continue
            # Finder's zips carry a resource-fork twin of every file under
            # __MACOSX/._name — listed FIRST, and not XML. Skip them, or a
            # perfectly good Mac archive fails to parse.
            if "__MACOSX" in parts or Path(name).name.startswith("._"):
                continue
            low = name.lower()
            if low.endswith(".xes") or low.endswith(".xes.gz"):
                return zf.read(info)
    raise ValueError(
        "No .xes / .xes.gz entry found in the uploaded zip archive."
    )


def _zip_table_member(zip_bytes: bytes):
    """``(name, bytes)`` of the first table file in a zip, or None.

    A zip holding one ``.csv``, ``.xlsx`` or ``.parquet`` is unwrapped on
    upload (see :func:`_accept_log_bytes`), the way a ``.csv.gz`` is, so
    every table reader sees the file itself. Same guards as
    :func:`_extract_xes_from_zip`: no traversal, no Finder twins.
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile:
        return None
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            parts = Path(name).parts
            if name.startswith("/") or ".." in parts:
                continue
            if "__MACOSX" in parts or Path(name).name.startswith("._"):
                continue
            if _table_kind_of(name):
                return Path(name).name, zf.read(info)
    return None


def _plain_xes_bytes(log_bytes: bytes, log_kind: str) -> bytes:
    """The uploaded log as uncompressed XES XML, whatever wrapper it came in.

    A ``.zip`` is opened for its single XES entry; a gzip stream (a
    ``.xes.gz`` upload, or a ``.xes.gz`` entry inside the zip) is inflated.
    Detection is by magic bytes, not by name: the app writes the result to a
    temp file called ``log.xes`` for pm4py, and pm4py picks its reader by
    that extension — so gzip bytes behind a ``.xes`` name reached the XML
    parser and died with a bare ``NoTopLevelLog``.
    """
    raw = log_bytes
    if log_kind == "zip" or (len(raw) >= 2 and raw[:2] == b"PK"):
        raw = _extract_xes_from_zip(raw)
    if len(raw) >= 2 and raw[:2] == b"\x1f\x8b":
        import gzip
        raw = gzip.decompress(raw)
    return raw


def _autopick_column(columns, candidates, *, include_none, fallback_index):
    lower = {c.lower(): c for c in columns}
    for cand in candidates:
        hit = lower.get(cand.lower())
        if hit is not None:
            return hit
    if include_none:
        return _NONE_OPT
    return columns[min(fallback_index, len(columns) - 1)]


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


def _csv_mapping_tuple(case_col, activity_col, ts_col, role_col, resource_col,
                       dayfirst=False, start_col="", sheet=""):
    """The ``csv_columns`` value for a mapping, in its shortest form.

    Five names; a sixth element (``True``) only when dates are read
    day-first; a seventh (the start-timestamp column) only when one is
    mapped, the sixth then being the day-first flag either way; an eighth
    (the worksheet of an Excel workbook with several sheets) only when one
    was chosen, the sixth and seventh then being present either way. The
    optional tail keeps a mapping saved before an option existed equal to
    the one the panel rebuilds for it, so an old project does not reopen on
    "unapplied changes", and an older app reading a newer project still
    finds what it knows at the positions it knows.
    """
    cols = (case_col, activity_col, ts_col, role_col or "", resource_col or "")
    if sheet:
        return cols + (bool(dayfirst), start_col or "", sheet)
    if start_col:
        return cols + (bool(dayfirst), start_col)
    if dayfirst:
        return cols + (True,)
    return cols


def _csv_sheet(csv_columns) -> str:
    """The worksheet of a ``csv_columns`` mapping, or ``""`` (the first)."""
    if csv_columns and len(csv_columns) > 7 and csv_columns[7]:
        return str(csv_columns[7])
    return ""


def _csv_start_col(csv_columns) -> str:
    """The start-timestamp column of a ``csv_columns`` mapping, or ``""``."""
    if csv_columns and len(csv_columns) > 6 and csv_columns[6]:
        return str(csv_columns[6])
    return ""


def _csv_read_options(csv_bytes: bytes) -> Dict[str, str]:
    """Encoding and delimiter for ``pd.read_csv``, sniffed from the file.

    pandas defaults to UTF-8 and a comma. Real exports are not so tidy: Excel
    on a French-Canadian locale writes ``;``-separated cp1252, "Unicode text"
    is UTF-16 with tabs, and a BOM is common. Left to the defaults, the header
    reader returned one column called ``case;activity;timestamp`` and the
    full read raised ``UnicodeDecodeError`` from the cost screen. Every CSV
    read in the app goes through these options, so header, mapping check and
    mining all see the same table.
    """
    import codecs
    import csv as _csv
    head = csv_bytes[:65536]
    if head.startswith(codecs.BOM_UTF8):
        encoding = "utf-8-sig"
    elif head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    else:
        try:
            head.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            encoding = "cp1252"
    try:
        text = head.decode(encoding, errors="replace")
    except LookupError:
        text = head.decode("utf-8", errors="replace")
    first_lines = "\n".join(text.splitlines()[:20])
    sep = ","
    if first_lines:
        try:
            sep = _csv.Sniffer().sniff(first_lines, delimiters=",;\t|").delimiter
        except _csv.Error:
            # Sniffer gives up on a single-column file or a lone header row;
            # pick the most frequent candidate on the header line instead.
            header = first_lines.splitlines()[0]
            counts = {d: header.count(d) for d in ",;\t|"}
            best = max(counts, key=counts.get)
            sep = best if counts[best] else ","
    return {"encoding": encoding, "sep": sep}


def text_or_missing(column):
    """A text column read with ``keep_default_na=False`` (every cell as
    written, empty ones as ``""``), with only the empty cells made missing.

    pandas reads ``NA``, ``null``, ``N/A`` … as missing even in a ``str``
    column, and from pandas 3.1 before any converter sees the cell, so the
    one version-proof way to keep a case named ``NA`` is to read that column
    without the default tokens."""
    return column.where(column.str.strip() != "", None)


def _read_csv_bytes(csv_bytes: bytes, **kwargs):
    """``pd.read_csv`` over the uploaded bytes with the sniffed options."""
    opts = _csv_read_options(csv_bytes)
    opts.update(kwargs)
    return pd.read_csv(io.BytesIO(csv_bytes), low_memory=False, **opts)


_TABLE_ENGINES = {
    "xlsx": ("openpyxl", "an Excel workbook", "pm4py-ucm[excel]"),
    "parquet": ("pyarrow", "a Parquet file", "pm4py-ucm[parquet]"),
}


def _engine_missing(log_kind: str, exc: Exception) -> ImportError:
    engine, what, extra = _TABLE_ENGINES[log_kind]
    return ImportError(
        f"Reading {what} needs the `{engine}` package, which is not "
        f"installed here: `pip install {extra}` (or `pip install "
        f"{engine}`). ({exc})")


def _read_table_bytes(log_bytes: bytes, log_kind: str, sheet: str = "",
                      nrows: "Optional[int]" = None, usecols=None,
                      text_cols=(), label_cols=()):
    """The uploaded table as a raw DataFrame, whatever its format.

    One reader for the three table kinds, so the mapping panel, the mapping
    check and the mine all see the same frame. A CSV is read with the
    sniffed encoding and delimiter; an Excel workbook through pandas'
    ``openpyxl`` engine (``sheet`` names the worksheet, the first by
    default); a Parquet file through ``pyarrow``. The two engines are
    optional extras of the package: when one is missing the error names it
    and the extra that installs it. Column names are strings: a workbook
    without a header row would otherwise hand the mapping integers.

    ``text_cols`` names the columns a CSV must give back as written: the
    case id. Left to pandas, a column of ``001`` and ``1`` is read as the
    integers 1 and 1, and two cases become one; and ``NA``, ``null`` or
    ``N/A`` are read as missing, so a case of that name is dropped. Only
    an empty cell is a missing id (:func:`text_or_missing`). The other
    kinds carry their own types and are read as they are.

    ``label_cols`` (the activity, role and resource) are read as text too,
    so performers ``007`` and ``7`` stay two people with two rates; unlike
    the case id they keep pandas' missing-value words (an export's ``N/A``
    performer is nobody).
    """
    if log_kind == "csv":
        kwargs = {}
        text = [c for c in text_cols if c]
        labels = [c for c in label_cols if c and c not in text]
        if text or labels:
            kwargs["dtype"] = {c: str for c in text + labels}
        if nrows is not None:
            kwargs["nrows"] = nrows
        if usecols is not None:
            kwargs["usecols"] = usecols
        df = _read_csv_bytes(log_bytes, **kwargs)
        # The text columns again, as written (see text_or_missing).
        text = [c for c in text if c in df.columns]
        if text:
            raw = _read_csv_bytes(log_bytes, usecols=text, dtype=str,
                                  keep_default_na=False, nrows=nrows)
            for c in text:
                df[c] = text_or_missing(raw[c]).to_numpy()
        return df
    try:
        if log_kind == "xlsx":
            kwargs = {"sheet_name": sheet or 0}
            if nrows is not None:
                kwargs["nrows"] = nrows
            if usecols is not None:
                kwargs["usecols"] = list(usecols)
            df = pd.read_excel(io.BytesIO(log_bytes), **kwargs)
        else:
            df = pd.read_parquet(io.BytesIO(log_bytes), columns=(
                list(usecols) if usecols is not None else None))
            if nrows is not None:
                df = df.head(nrows)
    except ImportError as exc:
        raise _engine_missing(log_kind, exc) from exc
    df.columns = [str(c) for c in df.columns]
    return df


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
    try:
        head = _read_table_bytes(csv_bytes, log_kind, sheet, nrows=2000,
                                 usecols=[ts_col])
        raw = head[ts_col].dropna()
        if pd.api.types.is_datetime64_any_dtype(raw) or \
                pd.api.types.is_numeric_dtype(raw):
            return False     # already dates, or serials / epochs: no locale
        text = raw.astype(str).str.strip()
        if text.empty:
            return False
        mf = _parse_stamps(text, dayfirst=False)
        dfst = _parse_stamps(text, dayfirst=True)
        ok = mf.notna() & dfst.notna()
        if ok.sum() < 0.5 * len(text):
            return False
        return bool((mf[ok] != dfst[ok]).any())
    except Exception:
        return False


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
    _parse_stamps,
)
