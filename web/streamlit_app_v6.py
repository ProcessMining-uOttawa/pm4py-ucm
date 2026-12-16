"""PM4Py-UCM web front-end — V6 (V5 plus cost screening before expensive
work). **Deprecated** — superseded by V7 (``streamlit_app_v7.py``),
which ``streamlit_app.py`` serves since 0.10.0. Kept runnable so older
results stay reproducible; it gets no new features.

V6 is V5 with one addition: the app tells you what a log will cost
*before* it spends your time on it, and offers the only remedy that
works.

Some logs are cheap to mine and some cannot be mined at all — one
543k-event log with 274 activities did not finish in 900 seconds. That
cost can be ranked but not predicted as a duration, so V6 screens every
log at upload (:func:`pm4py_ucm.algo.complexity.screen_mining`) and, when
one looks expensive, explains *why* in terms of the log and offers to
reduce it, reusing the activity-rank and variant-rank filters V5 already
has. Replay is different: it is close to linear in cases, so V6 measures
it with a time-boxed probe and extrapolates
(:func:`pm4py_ucm.algo.complexity.estimate_replay`). For most logs that
probe completes the whole replay and nothing is estimated at all.

What V6 deliberately does *not* offer is a faster miner setting. PM4Py's
``disable_fallthroughs``, and its DFG-based IMd variant, both return
flower models on exactly the logs where they speed mining up — every
activity present, all control flow gone — leaving nothing for variant
clustering or scenario synthesis to work with. Reducing the log is the
only lever that keeps the model meaningful, and it has the advantage that
the user can see what was removed. See ``docs/miner_performance.md``.

Inherited from V5: two pre-mining transforms that apply globally to every
view and export — a **log filter** (keep activities / trace-variants by
frequency rank, exclude activities, restrict the date window) and
**activity renaming** (relabel or merge activities before mining, edited
in a modal or loaded from a CSV/JSON map). Where V3 puts its views in
``st.tabs``, V4/V5/V6 put them in
a left rail — a persistent list of VIEWS beside a persistent log card —
so the log you loaded and the views over it stay visible together.

Views: **Model** (inductive-mine a UCM, preview in UCM or BPMN
notation, download PNG/.jucm), **Scenarios** (concurrency-aware
variant clustering + scenario synthesis, with every artifact — the
executable .jucm, variants.csv, case_variant_map.csv, and for
data-driven runs condition_mining.csv — as a download), **Family**
(partition the log by 1–2 case attributes and mine a model per
combination: grid rendering, per-cell zip, combined .jucm, a
dynamic-stub umbrella .jucm with per-combination strategies, and the
self-contained interactive HTML statistics report), **Compare** (rank
the family members and compare any two side by side), and
**Dashboards** (build widgets from a metric catalog over the log:
filters, segmentation, targets, scorecard — see
:doc:`docs/dashboards.md </dashboards>`).

The Dashboards view is an HTML/JS island embedded via ``st.iframe``
(see :func:`_embed_html`). It is the *same artifact* the HTML export
writes, built by :func:`pm4py_ucm.algo.dashboards.dashboard_html`, so
the app and the export cannot drift. Its widgets are computed in the
browser and its state lives there — the embedding is one-way, so widget
specs persist to the browser's storage rather than to session state.

Run locally:

    streamlit run web/streamlit_app_v6.py

Deployment layout: ``streamlit_app.py`` (the
https://pm4py-ucm.streamlit.app/ main file) is a shim that runs
``streamlit_app_v5.py``, so the primary deployment still serves V5 — V6
is not deployed until that shim is repointed deliberately. V4/V3 are
strict subsets and live in git history (``streamlit_app_v3.py`` is still
present); V1 (model-only) was retired at v0.5.1. ``streamlit_app_v2.py``
is deliberately NOT a shim: it is the V2 (model + scenarios) app itself,
deprecated like every pre-V6 app. It was frozen, and served at a second
deployment, ``pm4py-ucm-scenarios.streamlit.app``, while the SAM 2026
paper referencing it was under review. That paper has been accepted and its
final version points here instead, so the freeze is lifted and that
deployment deleted — V2 is kept for historical reference and constrains
nothing.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json as _json
import os
import re
import tempfile
import time
import traceback
import uuid
import warnings
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st

# Make the in-repo package win over any environment-installed copy.
# The main-file shim launches this app with ``sys.path[0]`` set to the
# ``web/`` directory, so a bare ``import pm4py_ucm`` would resolve to a
# site-packages install. On Streamlit Cloud the app *code* is pulled on
# every push but the virtualenv is only rebuilt when requirements
# change, so that install can lag the checkout by several releases
# (missing new APIs / metrics). Prepending the repo root guarantees the
# app always imports the current checkout's ``pm4py_ucm``.
import sys as _sys
_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)

import pm4py
import pm4py_ucm
from pm4py_ucm.algo import complexity as _complexity
from pm4py_ucm.algo.discovery.scenarios import reports as _reports
from pm4py_ucm.algo.discovery.scenarios import synthesis as _scenarios
from pm4py_ucm.algo.discovery.variants import clustering as _clustering_mod
from pm4py_ucm.visualization.ucm import visualizer as _visualizer
from pm4py_ucm.visualization.ucm import stacked as _stacked
from pm4py_ucm.visualization.ucm import dot as _dotmod
from pm4py_ucm.visualization.ucm import svg as _svgmod

# Pillow's default decompression-bomb guard (~178M px) rejects very
# large composites (family grids, decomposed stacks); raise it to a
# still-sane 1B-pixel cap.
from PIL import Image as _PILImage
_PILImage.MAX_IMAGE_PIXELS = 1_000_000_000


def _embed_html(html: str, *, height: int, scrolling: bool = False) -> None:
    """Embed a self-contained HTML document in a sandboxed iframe.

    THE single seam every island (the Dashboards view, the SVG model
    viewer, the open-image-in-tab button) goes through.

    Uses ``st.iframe``, which replaced the deprecated
    ``st.components.v1.html``. The two are behaviourally identical for an
    HTML string: both marshal it to the same ``IFrame`` element with
    ``srcdoc`` set, so the frontend renders the same sandboxed,
    same-origin iframe — which is what the islands rely on (the Dashboards
    island reads ``window.parent`` for live theming and clones itself to
    export; the open-in-tab button escapes the sandbox with a popup).
    ``st.iframe`` always enables scrolling, so ``scrolling`` is now
    vestigial — kept only so the call sites read unchanged; a fixed height
    with content that fits shows no scrollbar regardless. ``st.html`` is
    not an option: it renders inline in the main DOM, with no isolated JS
    realm or popup escape.
    """
    st.iframe(html, height=height)


_SAMPLES_DIR = Path(__file__).resolve().parent / "samples"
#: One-line description per bundled sample (keyed by its display label — the
#: filename without extension), shown in the sample picker.
_SAMPLE_DESCRIPTIONS = {
    "ClaimsPaymentLog": "synthetic insurance claims-payment process (XES)",
    "IssueTrackerSyntheticLog": "synthetic software issue-tracking workflow (XES)",
    "devlog": "real AI-assisted developer-activity log over two periods, rich case attributes (CSV)",
    "Procure-to-Pay": "purchasing process with start and complete timestamps, roles and resources (CSV)",
    "RefundProcess": "customer refund process across three channels (CSV)",
    "CitizenJourneys": "2000 citizens using 55 Greek government services "
                       "(synthetic)",
}
_LOGO_PATH = Path(__file__).resolve().parent / "assets" / "logo.png"
_DISPLAY_WIDTH_PX = 1100
_NONE_OPT = "(none)"

# The Simulation section's highlight modes: ``{identifier: label}``. The KEY is
# what the widget carries and what a saved project stores (registry param
# ``simulation_mode``); the label is display only, applied through the radio's
# ``format_func`` — the same identifiers-not-labels rule as ``_VIEWS`` /
# ``active_view``. Defined up here because ``_apply_project_config`` validates
# a loaded project against it, and that runs long before the views are built.
_SIM_MODES = {"coverage": "Coverage", "compare": "Compare A vs B"}

# (session key, candidate names, include_none flag). Used by the CSV
# column auto-detection. The first five rows are, in order, the first five
# elements of ``csv_columns``; the start timestamp is the optional seventh
# (see ``_csv_mapping_tuple``).
_CSV_AUTOPICK = [
    ("csv_case",      ("case:concept:name", "case_id", "case", "caseid"),            False),
    ("csv_activity",  ("concept:name", "activity", "activityname", "event", "task"), False),
    ("csv_timestamp", ("time:timestamp", "timestamp", "time", "datetime", "date",
                       "complete timestamp", "complete_timestamp",
                       "end_timestamp", "end timestamp", "end_time", "end"),         False),
    ("csv_role",      ("org:role", "role"),                                          True),
    ("csv_resource",  ("org:resource", "resource", "user", "performer"),             True),
    ("csv_start",     ("start_timestamp", "start timestamp", "start_time",
                       "start time", "starttime", "start"),                          True),
]

# The log kinds that go through the column-mapping panel. A ``csv_columns``
# mapping applies to all three; the readers differ (see _read_table_bytes).
_TABLE_KINDS = ("csv", "xlsx", "parquet")
_TABLE_SUFFIXES = {
    ".csv": "csv", ".tsv": "csv", ".txt": "csv",
    ".xlsx": "xlsx", ".xlsm": "xlsx", ".xls": "xlsx",
    ".parquet": "parquet", ".pq": "parquet",
}
_LOG_SUFFIXES = (".xes.gz", ".xes", ".zip", ".gz") + tuple(_TABLE_SUFFIXES)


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
                      nrows: "Optional[int]" = None, usecols=None):
    """The uploaded table as a raw DataFrame, whatever its format.

    One reader for the three table kinds, so the mapping panel, the mapping
    check and the mine all see the same frame. A CSV is read with the
    sniffed encoding and delimiter; an Excel workbook through pandas'
    ``openpyxl`` engine (``sheet`` names the worksheet, the first by
    default); a Parquet file through ``pyarrow``. The two engines are
    optional extras of the package: when one is missing the error names it
    and the extra that installs it. Column names are strings: a workbook
    without a header row would otherwise hand the mapping integers.
    """
    if log_kind == "csv":
        kwargs = {}
        if nrows is not None:
            kwargs["nrows"] = nrows
        if usecols is not None:
            kwargs["usecols"] = usecols
        return _read_csv_bytes(log_bytes, **kwargs)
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


@st.cache_data(show_spinner=False)
def _excel_sheets(log_bytes: bytes, _file_hash: str) -> List[str]:
    """The worksheet names of an uploaded workbook, in file order."""
    try:
        with pd.ExcelFile(io.BytesIO(log_bytes)) as xf:
            return [str(s) for s in xf.sheet_names]
    except ImportError as exc:
        raise _engine_missing("xlsx", exc) from exc


@st.cache_data(show_spinner="Reading the columns...")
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


@st.cache_data(show_spinner=False)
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


@st.cache_data(show_spinner="Checking the column mapping...")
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
                                 nrows=5000)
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


@st.cache_data(show_spinner=False)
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
                              nrows=5000),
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


# ---------------------------------------------------------------------------
# Mining (UCM only, no scenarios) — cached on the log + miner
# settings, plus a returned process-tree fingerprint so the scenario
# step can detect whether its inputs changed.
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def _log_and_tree(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    noise_threshold: float,
    filter_spec: Tuple = (),
    _file_hash: str = "",
    _status=None,
):
    """Read the event log, apply the log filters, and discover its tree.

    Split out of :func:`_mine` and cached on the log, the noise threshold and
    the log filters. The process tree depends on none of the decomposition,
    resource or overlay settings, so changing those — in particular the
    decomposition, a live Model-view control — reuses the parsed, filtered log
    and the mined tree rather than re-reading and re-mining, which dominate
    the cost on complex logs. Changing a *filter* does re-mine, because it
    changes the log the model is mined from (see :func:`_apply_log_filters`).

    Returns ``(log, tree)``. ``log`` is a DataFrame (CSV import, or modern
    ``pm4py.read_xes``) or a pm4py ``EventLog`` (older pm4py releases).
    """
    def _phase(label: str) -> None:
        if _status is not None:
            _status.update(label=label)

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        if log_kind in _TABLE_KINDS:
            if not csv_columns:
                raise ValueError("The column mapping is required.")
            case_col, activity_col, ts_col, role_col, resource_col = csv_columns[:5]
            dayfirst = bool(csv_columns[5]) if len(csv_columns) > 5 else False
            start_col = _csv_start_col(csv_columns)
            if not (case_col and activity_col and ts_col):
                raise ValueError(
                    "Case, activity, and timestamp columns are required "
                    "for a table import."
                )
            _phase(f"Reading {_TABLE_LABELS[log_kind]}...")
            df = _read_table_bytes(log_bytes, log_kind, _csv_sheet(csv_columns))
            _phase(f"Formatting {len(df):,} events...")
            log = _format_csv_df(
                df, case_col, activity_col, ts_col, role_col, resource_col,
                dayfirst, start_col)
        else:
            _phase("Unpacking XES...")
            xes_bytes = _plain_xes_bytes(log_bytes, log_kind)
            xes_path = td / "log.xes"
            xes_path.write_bytes(xes_bytes)
            _phase("Reading XES...")
            log = pm4py.read_xes(str(xes_path))

        if filter_spec:
            _phase("Filtering the event log...")
            log = _apply_log_filters(log, filter_spec)

        _phase(
            "Discovering process tree "
            f"(noise threshold {noise_threshold:.2f})..."
        )
        tree = pm4py.discover_process_tree_inductive(
            log, noise_threshold=float(noise_threshold),
        )
        return log, tree


def _prune_spec(min_cases, min_share_pct, drop_cases=False) -> Tuple:
    """The cache-friendly form of the *Infrequent paths* controls: ``()``
    when both thresholds are off, else ``(min_cases, min_share,
    drop_cases)`` with the share as a fraction."""
    min_cases = max(0, int(min_cases or 0))
    share = max(0.0, min(1.0, float(min_share_pct or 0) / 100.0))
    return ((min_cases, share, bool(drop_cases))
            if (min_cases or share) else ())


def _prune_arg(prune_spec: Tuple) -> Optional[Dict[str, Any]]:
    """``prune_spec`` as the ``prune=`` argument of the family miners."""
    if not prune_spec:
        return None
    return {"min_cases": int(prune_spec[0]), "min_share": float(prune_spec[1]),
            "drop_cases": bool(prune_spec[2])}


def _without_cases(log, case_ids):
    """``log`` (DataFrame or pm4py ``EventLog``) without ``case_ids``."""
    if not case_ids:
        return log
    gone = set(case_ids)
    if hasattr(log, "columns"):
        return log[~log["case:concept:name"].astype(str).isin(gone)]
    import copy
    out = copy.copy(log)
    out._list = [t for i, t in enumerate(log)
                 if str(t.attributes.get("concept:name", f"case_{i}"))
                 not in gone]
    return out


def _prune_summary(prune_spec: Tuple, results, total_cases: int,
                   dropped: int, cells: Optional[int] = None
                   ) -> Dict[str, Any]:
    """What one or several :class:`PruneResult` removed, for
    :func:`_prune_note`. ``cells`` is how many models ``results`` cover
    when that is more than the one (a split model, a family)."""
    removed = [b for r in results for b in r.removed]
    acts: Dict[str, None] = {}
    for b in removed:
        for a in b.activities:
            acts.setdefault(a)
    low = sum(r.affected_cases[0] for r in results)
    high = sum(r.affected_cases[1] for r in results)
    return {
        "min_cases": int(prune_spec[0]),
        "min_share": float(prune_spec[1]),
        "drop": bool(prune_spec[2]),
        "branches": len(removed),
        "skips": sum(1 for b in removed if not b.activities),
        "loops": sum(1 for b in removed if b.kind == "loop"),
        "activities": list(acts),
        "affected_low": low,
        "affected_high": high,
        "dropped": int(dropped),
        "total_cases": int(total_cases),
        "cells": cells,
        "cells_changed": sum(1 for r in results if r.removed),
    }


@st.cache_data(show_spinner=False)
def _pruned_tree(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    noise_threshold: float,
    filter_spec: Tuple,
    prune_spec: Tuple,
    _file_hash: str,
):
    """The mined tree with its infrequent paths removed, and what went.

    The frequencies are the traversal counts of the *unpruned* tree, so
    this needs that tree's replay — the shared :func:`_parse_table`, which
    the Model view has usually built already and which every threshold
    then reuses: moving a control re-prunes, it does not replay the
    unpruned tree again.

    Returns ``(tree, summary, dropped_case_ids, repair_hints)``. The ids
    are empty unless the spec asks to drop the cases that walked a removed
    path. The hints are the nearest paths found for the non-fitting
    sequences on the unpruned tree, which the replay on the pruned tree
    reuses instead of aligning those sequences a second time. Only the
    tree, a few numbers, those ids and those paths are cached here, never
    the log (see :func:`_model_tree`).
    """
    log, tree = _log_and_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash,
    )
    parses = _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                          filter_spec, _file_hash, prune_spec=())
    # An alignment budget in proportion to the log (see the note in
    # _mine), from the library's own rule so the pruning pass is budgeted
    # the same way for one model, a split or a family.
    from pm4py_ucm.algo.traversal import scaled_repair_budget
    profile, _ = _screen_log(log_bytes, log_kind, csv_columns, filter_spec,
                             _file_hash)
    budget, per_sequence = scaled_repair_budget(profile.seq_variants)
    stats = pm4py_ucm.compute_traversal_stats(
        tree, log, parses=parses,
        max_repair_seconds=budget,
        max_repair_seconds_per_sequence=per_sequence,
    )
    min_cases, min_share, drop_cases = prune_spec
    res = pm4py_ucm.prune_infrequent_paths(
        tree, stats=stats, min_cases=int(min_cases),
        min_share=float(min_share))
    dropped = tuple(res.dropped_case_ids(log)) if drop_cases else ()
    summary = _prune_summary(prune_spec, [res], stats.total_cases,
                             len(dropped))
    return res.tree, summary, dropped, res.repair_hints


def _model_tree(log_bytes: bytes, log_kind: str, csv_columns,
                noise_threshold: float, filter_spec: Tuple, file_hash: str,
                prune_spec: Tuple = (), _status=None):
    """``(log, tree)`` for the model the views show: the mined tree, with
    its infrequent paths removed when ``prune_spec`` asks for it.

    When the spec also drops the cases that walked a removed path, the
    log returned is the log without them, so everything computed from the
    pair (overlays, replay, scenarios, variants) describes the same cases.

    Deliberately not cached itself. :func:`_log_and_tree` caches the log
    with the mined tree; caching the pair again per pruning setting would
    store one more copy of the log for every position of a slider.
    """
    log, tree = _log_and_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        file_hash, _status=_status,
    )
    if prune_spec:
        if _status is not None:
            _status.update(label="Removing infrequent paths...")
        tree, _, dropped, _ = _pruned_tree(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, file_hash)
        log = _without_cases(log, dropped)
    return log, tree


def _prune_note(prune: Optional[Dict[str, Any]]) -> None:
    """Say what the *Infrequent paths* controls removed from the model."""
    if not prune:
        return
    asked = []
    if prune["min_share"]:
        asked.append(f"under {prune['min_share'] * 100:g}% of their "
                     "decision point")
    if prune["min_cases"]:
        asked.append(f"walked by fewer than {prune['min_cases']:,} cases")
    asked_txt = " or ".join(asked)
    n = prune["branches"]
    cells = prune.get("cells")
    if not n:
        st.caption(
            f":material/content_cut: **Infrequent paths:** no branch is "
            f"{asked_txt}"
            + (f" in any of the {cells:,} models" if cells else "")
            + ", so nothing was removed.")
        return
    where = (f" in {prune['cells_changed']:,} of {cells:,} models, each "
             "judged on its own cases" if cells else "")
    parts = [f":material/content_cut: **{n:,} infrequent "
             f"{'path' if n == 1 else 'paths'} removed**{where} (branches "
             f"{asked_txt})."]
    acts = prune["activities"]
    if acts:
        shown = ", ".join(f"*{a}*" for a in acts[:8])
        more = f" and {len(acts) - 8} more" if len(acts) > 8 else ""
        parts.append(f"{len(acts):,} "
                     f"{'activity' if len(acts) == 1 else 'activities'} "
                     f"left the model: {shown}{more}.")
    details = []
    if prune["skips"]:
        details.append(f"{prune['skips']:,} rarely taken "
                       f"{'skip' if prune['skips'] == 1 else 'skips'}")
    if prune["loops"]:
        details.append(f"{prune['loops']:,} rarely taken "
                       f"{'repeat' if prune['loops'] == 1 else 'repeats'}")
    if details:
        parts.append("That includes " + " and ".join(details) + ".")
    low, high, total = (prune["affected_low"], prune["affected_high"],
                        prune["total_cases"])
    if prune.get("drop"):
        dropped = prune.get("dropped", 0)
        if dropped and total:
            parts.append(
                f"The {dropped:,} of {total:,} cases "
                f"({dropped / total * 100:.1f}%) that walked a removed path "
                "were **dropped**: the counts, times and scenarios here "
                "describe the remaining cases.")
    elif high and total:
        span = (f"{low:,}" if low == high else f"{low:,} to {high:,}")
        parts.append(
            f"{span} of {total:,} cases ({high / total * 100:.1f}%) "
            "walked a removed path and no longer fit the model exactly; "
            "they are **kept** in the log.")
    st.caption(" ".join(parts))


@st.cache_data(show_spinner=False)
def _parse_table(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    noise_threshold: float,
    filter_spec: Tuple,
    _file_hash: str,
    _progress=None,
    prune_spec: Tuple = (),
) -> Any:
    """Replay every distinct activity sequence once, for the whole app.

    The Model view's traversal counts and the Scenarios view's variant
    clustering need *the same* parses, and replay is by far the most
    expensive step on a large log — on BPI Challenge 2012 at
    ``noise_threshold=0.0`` it is ~23 minutes against 39 seconds to mine
    the tree. Computing it here, keyed exactly like :func:`_log_and_tree`,
    means opening both views pays for it once.

    Cached on the log + noise threshold + filters + pruning, i.e.
    everything the tree depends on. The integer-keyed parse data survives
    the cache round trip and stays valid against the fresh tree copy the
    caller holds; the table's own ``node_ids`` does not, and is not used.
    """
    from pm4py_ucm.algo.discovery.variants import parses as _parses_mod

    log, tree = _model_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash, prune_spec,
    )
    return _parses_mod.build(
        log, tree, coarsen_loops=True, progress_callback=_progress,
    )


def _wants_traversal(*metric_groups) -> bool:
    """Is any replay-based metric selected across these overlay layers?

    Replay is the costliest part of a mine, so it is computed only when
    something actually displays it.
    """
    from pm4py_ucm.algo.performance import TRAVERSAL_METRICS
    return any(m in TRAVERSAL_METRICS
               for group in metric_groups for m in (group or ()))


def _fit_note(fit: Optional[Dict[str, Any]]) -> None:
    """Say what the traversal counts cover, and how to widen it.

    A model mined with a noise threshold deliberately drops infrequent
    behaviour, so it explains only part of its log. Reporting counts
    without that context is what makes them surprising: the fix is to
    state the coverage, and to point at the knob that changes it.
    """
    if not fit or not fit.get("total_cases"):
        return
    total = fit["total_cases"]
    fitting, repaired = fit["fitting_cases"], fit["repaired_cases"]
    unexplained = fit["unexplained_cases"]
    ratio = fit["fitting_ratio"]

    parts = [f"**{fitting:,} of {total:,} cases ({ratio * 100:.0f}%) fit "
             f"this model exactly.**"]
    if repaired:
        parts.append(
            f"The other {repaired:,} are counted on their closest path "
            "through the model, so the numbers cover the whole log — for "
            "an activity the model treats as mandatory that can read "
            "higher than the events actually observed.")
    if unexplained:
        # Say plainly that this is a time limit, not a verdict on the log.
        # Reported as one number with the genuine misfits, a budget
        # exhaustion reads as evidence about the model, which it is not.
        _budget = fit.get("repair_budget_s")
        _budget_txt = (f" (≤{_budget:.0f}s, scaled to this log's size)"
                       if _budget else "")
        parts.append(
            f"{unexplained:,} case(s) are **not counted**: they do not fit "
            "the model exactly, and aligning them to a nearest path ran out "
            f"of time{_budget_txt}. That is a time limit, not a finding — "
            "the count would likely shrink on a re-run of a smaller or "
            "filtered log.")
    if ratio < 0.7:
        parts.append(
            "A lower **noise threshold** keeps more of the behaviour and "
            "raises this fit (0.0 explains every case, at the cost of a "
            "busier model).")
    (st.warning if ratio < 0.7 else st.caption)(" ".join(parts))


@st.cache_data(show_spinner=False)
def _mine(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    decomposition_spec,
    resource_attribute: str,
    min_support: float,
    noise_threshold: float,
    overlay_nodes: Tuple[str, ...],
    overlay_edges: Tuple[str, ...],
    _file_hash: str,
    filter_spec: Tuple = (),
    compute_traversal: bool = True,
    _status=None,
    _progress=None,
    _parses=None,
    prune_spec: Tuple = (),
    cost_columns: Tuple = (),
) -> Dict[str, Any]:
    """Mine a UCM from the event log. Returns .jucm bytes + metadata.

    ``cost_columns`` are the log's cost columns (the sidebar's *Costs*
    section); the overlay's ``cost_*`` metrics read their sum per event.

    The log read, the log filters and the process-tree discovery are
    delegated to :func:`_log_and_tree`, which is cached on the log + noise
    threshold + filters — so changing the decomposition (or the resource /
    overlay settings) here rebuilds only the tree→UCM conversion, not the
    tree, while changing a filter re-mines from the filtered log.

    Decomposition is honoured here (the model preview reflects it), and
    the Scenarios view passes the same setting to :func:`_synthesize`, so
    its scenarios attach to the same decomposed model.
    """
    def _phase(label: str) -> None:
        if _status is not None:
            _status.update(label=label)

    _mine_started = time.perf_counter()
    log, tree = _model_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash, prune_spec, _status=_status,
    )

    params: Dict[str, Any] = {"process_tree": tree}
    attrs = [a.strip() for a in resource_attribute.replace(",", " ").split()
             if a.strip()]
    if not attrs:
        params["resource_attribute"] = False
    elif len(attrs) == 1:
        params["resource_attribute"] = attrs[0]
    else:
        params["resource_attribute"] = attrs
    if attrs:
        params["resource_parameters"] = {"min_support": float(min_support)}

    if decomposition_spec == "off":
        decomp_arg = "off"
    else:
        decomp_arg = dict(decomposition_spec)

    _phase("Mining performers & converting tree to UCM...")
    ucm = pm4py_ucm.discover_ucm_inductive(
        log, parameters=params, decomposition=decomp_arg,
    )

    traversal = None
    # ``compute_traversal`` is the caller's decision and overrides the
    # metric selection. Without it this function re-derived the answer from
    # the overlay tuples alone and replayed regardless — so the replay gate
    # outside only stopped the *shared* parse table being pre-built, and
    # compute_traversal_stats simply rebuilt one internally. The gate then
    # cost time instead of saving it, and "drop these metrics" computed
    # them anyway.
    if compute_traversal and _wants_traversal(overlay_nodes, overlay_edges):
        # Replay-based counts. Costed per distinct activity sequence (and,
        # for non-fitting ones, per alignment), so this is far cheaper than
        # per case — but it is still the most expensive step of a mine, so
        # it only runs when a traversal metric is actually selected.
        # Report per-variant progress the way the Scenarios view does.
        # This is the longest phase of a mine on a big log, and without a
        # count and an estimate there is no way to tell a slow run from a
        # hung one — the alignment stage in particular is bounded, but
        # that is only reassuring if you can see it advancing.
        _phase("Replaying the log on the model...")
        # Scale the alignment-repair budget to the work already done. The
        # library default is a flat 10s total / 1s per sequence, which is
        # generous on a log that mined in 0.1s and absurdly stingy on one
        # that took four minutes — the same budget either way, so on a hard
        # log almost every non-fitting case is abandoned as "unexplained"
        # and the coverage figure reports a timeout as if it were a
        # property of the model. Allowing repair roughly the time the mine
        # itself took keeps that proportionate, and the floor preserves the
        # library default on fast logs.
        # Scale on the log, not on elapsed time: _log_and_tree is cached, so
        # on the run that actually reaches this line the "mine" above was
        # usually a cache hit of ~0s and an elapsed-based budget silently
        # collapses to its floor. Distinct sequences is the stable quantity
        # and the right one — the repair phase iterates over sequences that
        # did not fit, so its work grows with them.
        _repair_profile, _ = _screen_log(log_bytes, log_kind, csv_columns,
                                         filter_spec, _file_hash)
        _elapsed = time.perf_counter() - _mine_started
        _repair_budget = min(120.0, max(10.0, _elapsed,
                                        _repair_profile.seq_variants / 50.0))
        _repair_per_seq = max(1.0, _repair_budget / 20.0)
        traversal = pm4py_ucm.compute_traversal_stats(
            tree, log, progress_callback=_progress, parses=_parses,
            max_repair_seconds=_repair_budget,
            max_repair_seconds_per_sequence=_repair_per_seq,
            # After a pruning, most non-fitting sequences were already
            # aligned on the unpruned tree; a cache hit, see _model_tree.
            repair_hints=(_pruned_tree(
                log_bytes, log_kind, csv_columns, noise_threshold,
                filter_spec, prune_spec, _file_hash)[3]
                if prune_spec else None),
        )

    if overlay_nodes or overlay_edges:
        _phase("Computing performance overlay...")
        pm4py_ucm.annotate_performance(
            ucm, log,
            node_metrics=list(overlay_nodes),
            edge_metrics=list(overlay_edges),
            traversal=traversal, tree=tree,
            parameters={**_cost_params(cost_columns),
                        "resource_attribute": resource_attribute or False},
        )

    _phase("Writing .jucm...")
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        pm4py_ucm.write_ucm(ucm, str(jucm_path))
        jucm_bytes = jucm_path.read_bytes()

    # Case / activity counts for the metrics row. ``log`` here is
    # either a DataFrame (CSV path, or modern pm4py.read_xes) or a
    # pm4py EventLog (older pm4py releases).
    try:
        n_cases = int(log["case:concept:name"].nunique())
        n_activities = int(log["concept:name"].nunique())
        n_events = int(len(log))
    except (KeyError, TypeError, AttributeError):
        n_cases = len(log)
        activities: set = set()
        n_events = 0
        for trace in log:
            for event in trace:
                activities.add(event.get("concept:name"))
                n_events += 1
        n_activities = len(activities)

    out = {
        "jucm": jucm_bytes,
        "n_maps": len(ucm.maps),
        "n_nodes": sum(len(m.nodes) for m in ucm.maps),
        "n_cases": n_cases,
        "n_events": n_events,
        "n_activities": n_activities,
    }
    if traversal is not None:
        # Coverage travels with the model so the view can say what the
        # counts describe — a model mined with a noise threshold explains
        # only part of its log, and the numbers must not imply otherwise.
        out["fit"] = {
            "total_cases": traversal.total_cases,
            "fitting_cases": traversal.fitting_cases,
            "repaired_cases": traversal.repaired_cases,
            "unexplained_cases": traversal.unexplained_cases,
            "fitting_ratio": traversal.fitting_ratio,
            "coverage": traversal.coverage,
            # What the repair phase was allowed, so an "unexplained" count
            # can be read as the budget decision it is.
            "repair_budget_s": _repair_budget,
        }
        # The aligned paths of the non-fitting sequences, so the hand-over
        # network can count those cases along the same paths the traversal
        # counts use without aligning them again.
        out["repaired_paths"] = dict(traversal.repaired_paths)
    if prune_spec:
        # A cache hit: _model_tree above has just computed it.
        _, out["prune"], out["dropped_case_ids"], _ = _pruned_tree(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, _file_hash)
    return out


@st.cache_data(show_spinner="Mining the hand-over network...")
def _handover_network(log_bytes: bytes, log_kind: str, csv_columns,
                      noise_threshold: float, filter_spec: Tuple,
                      prune_spec: Tuple, resource_attribute: str,
                      paths_fp: str, _repaired_paths, _file_hash: str,
                      cost_columns: Tuple = ()):
    """The hand-over of work between performers, counted along the model
    the Model view shows (issue #161; see ``pm4py_ucm.algo.handover``).

    ``_repaired_paths`` are the aligned paths of the non-fitting sequences
    the mine kept (``mined["repaired_paths"]``), so those cases are
    counted along the same paths as the traversal counts without a second
    alignment; ``paths_fp`` stands in for them in the cache key. With the
    replay off there are none, and the non-fitting cases are reported as
    not counted rather than aligned here.
    """
    log, tree = _model_tree(log_bytes, log_kind, csv_columns, noise_threshold,
                            filter_spec, _file_hash, prune_spec)
    return pm4py_ucm.discover_handover(
        log, resource_attribute, tree=tree,
        repaired_paths=_repaired_paths if _repaired_paths is not None else {},
        cost_columns=list(cost_columns) or None)


def _pin_target_picker(key: str, new_name: str):
    """A *Pin to* selectbox over the dashboards the island has saved, plus
    "New dashboard: <new_name>"; returns the ``dashboard`` entry of a
    ``pending_pin`` (``{"id"}`` for an existing one, ``{"name"}`` for a new
    one, or ``None`` for the active dashboard when none is known yet).

    The names come from the bridge's snapshot of the island's registry
    (``dashboards_snapshot``), which the main area refreshes on every run,
    so a dashboard made a moment ago is offered.
    """
    snap = st.session_state.get("dashboards_snapshot") or {}
    reg = (snap.get("registry") if isinstance(snap, dict) else None) or {}
    boards = [d for d in (reg.get("dashboards") or [])
              if isinstance(d, dict) and d.get("id")]
    new_label = f"New dashboard: {new_name}"
    options = [new_label] + [str(d.get("name") or "Dashboard") for d in boards]
    active = reg.get("active")
    default = 0
    for i, d in enumerate(boards):
        if d.get("id") == active:
            default = i + 1
            break
    if not any(str(d.get("name")) == new_name for d in boards):
        default = 0 if not boards else default
    choice = st.selectbox("Pin to", options=options, index=default, key=key,
                          help="An existing dashboard, or a new one that "
                               "the pin creates and opens.")
    if choice == new_label:
        return {"name": new_name}
    for d in boards:
        if str(d.get("name") or "Dashboard") == choice:
            return {"id": d["id"], "name": choice}
    return None


def _cost_params(cost_columns) -> Dict[str, Any]:
    """The ``parameters`` entry that hands the log's cost columns to the
    overlay, the family statistics and the split miner (``{}`` without)."""
    return {"cost_columns": list(cost_columns)} if cost_columns else {}


@st.cache_data(show_spinner=False)
def _cost_column_options(log_bytes: bytes, log_kind: str, csv_columns,
                         filter_spec: Tuple, _file_hash: str):
    """``(numeric columns, detected cost columns)`` of the loaded log, for
    the sidebar's *Costs* section (``pm4py_ucm.algo.cost``)."""
    from pm4py_ucm.algo.cost import detect_cost_columns
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    numeric = [str(c) for c in df.columns
               if pd.api.types.is_numeric_dtype(df[c])
               and not pd.api.types.is_bool_dtype(df[c])
               and str(c) not in ("case:concept:name", "concept:name")]
    detected = detect_cost_columns(df)
    for c in detected:
        if c not in numeric:
            numeric.append(c)
    return numeric, detected


@st.cache_data(show_spinner=False)
def _cost_by_performer(log_bytes: bytes, log_kind: str, csv_columns,
                       filter_spec: Tuple, _file_hash: str,
                       cost_columns: Tuple, attribute: str):
    """Cost per value of ``attribute`` (a performer attribute) on the
    filtered log — the components' side of the cost picture."""
    from pm4py_ucm.algo.cost import cost_by
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    return cost_by(df, list(cost_columns), attribute)


def _handover_flag(file_hash: str) -> str:
    """Session key: the hand-over network was asked for on this log."""
    return f"ho_mined::{file_hash}"


def _handover_wanted(file_hash: str) -> bool:
    """Whether the dashboards should carry the hand-over network: the user
    asked for it in the Model view this session, or a saved dashboard
    already uses it (the snapshot the bridge keeps names the widget kind
    or a ``handover*`` metric)."""
    if st.session_state.get(_handover_flag(file_hash)):
        return True
    snap = st.session_state.get("dashboards_snapshot")
    return bool(snap) and '"handover' in _json.dumps(snap)


def _handover_net_for_dashboard(mined, log_bytes, log_kind, csv_columns,
                                noise_threshold, filter_spec, prune_spec,
                                resource_attribute, file_hash,
                                cost_columns: Tuple = ()):
    """``(network, fingerprint)`` for the dashboards, or ``(None, "")``.

    Mined only when :func:`_handover_wanted`; otherwise a pinned widget
    shows a placeholder that says where to mine it and the hand-over
    metrics stay unavailable in the composer.
    """
    if not resource_attribute.strip() or mined is None:
        return None, ""
    if not _handover_wanted(file_hash):
        return None, ""
    paths = mined.get("repaired_paths")
    fp = _arg_fingerprint(sorted(paths.items()) if paths else None)
    try:
        net = _handover_network(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, resource_attribute, fp, paths, file_hash,
            cost_columns)
    except Exception:
        return None, ""
    return net, _arg_fingerprint(file_hash, filter_spec, prune_spec,
                                 noise_threshold, resource_attribute, fp,
                                 cost_columns)


def _handover_svg_for_dashboard(net) -> str:
    """The network's SVG for a pinned ``handover`` widget, or ``""``.

    The **whole** network, with the Model view's heat-map setting: the
    "hide hand-offs below" threshold is a reading aid of the Model view's
    picture, not a property of the network, so a dashboard shows every
    hand-off (the exported page does the same).
    """
    if net is None:
        return ""
    try:
        from pm4py_ucm.visualization.handover import handover_svg
        return handover_svg(net, colour_by=str(_sticky_get("ho_colour", "count")),
                            currency=currency)
    except Exception:
        return ""


#: Most values an attribute may have to be offered as a split.
_SPLIT_MAX_VALUES = 200


@st.cache_data(show_spinner=False)
def _split_attributes(log_bytes: bytes, log_kind: str, csv_columns,
                      filter_spec: Tuple, _file_hash: str) -> Dict[str, int]:
    """``{attribute: distinct values}`` for the case attributes the Model
    view can be split on: case-constant, categorical, 2 to
    ``_SPLIT_MAX_VALUES`` values. Read on the filtered log."""
    from pm4py_ucm.algo.discovery.families import detect_case_attributes

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    try:
        specs, per_case = detect_case_attributes(
            df, max_enum_cardinality=_SPLIT_MAX_VALUES)
    except Exception:
        return {}
    out: Dict[str, int] = {}
    for spec in specs.values():
        if spec.type not in ("enumeration", "boolean"):
            continue
        n = int(per_case[spec.source_name].nunique(dropna=True))
        if 2 <= n <= _SPLIT_MAX_VALUES:
            out[spec.source_name] = n
    return dict(sorted(out.items()))


@st.cache_data(show_spinner="Looking for a mixture of processes...")
def _split_suggestions(log_bytes: bytes, log_kind: str, csv_columns,
                       filter_spec: Tuple, _file_hash: str) -> List[Dict[str, Any]]:
    """The split advisor's candidates (``suggest_splits``, issue #167) as
    table rows, best first — computed only when the user opens the
    *Split by attribute* dialog, never on upload."""
    from pm4py_ucm.algo.discovery.families import suggest_splits

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    return [c.to_row() for c in suggest_splits(df, max_values=_SPLIT_MAX_VALUES)]


@st.cache_data(show_spinner=False)
def _mine_split(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    split_attribute: str,
    decomposition_spec,
    resource_attribute: str,
    min_support: float,
    noise_threshold: float,
    overlay_nodes: Tuple[str, ...],
    overlay_edges: Tuple[str, ...],
    _file_hash: str,
    filter_spec: Tuple = (),
    _status=None,
    _progress=None,
    prune_spec: Tuple = (),
    cost_columns: Tuple = (),
) -> Dict[str, Any]:
    """Mine the model split along ``split_attribute``. Same result shape as
    :func:`_mine`, plus a ``split`` entry.

    One model per value, mined from that value's cases, under a root map
    with one stub per value (:func:`pm4py_ucm.discover_ucm_by_attribute`).
    The whole-log tree is never mined here, and each case is replayed on
    its own value's model only, so the shared parse table is not used.
    """
    if _status is not None:
        _status.update(label=f"Mining one model per value of "
                             f"{split_attribute}...")
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    params: Dict[str, Any] = {}
    attrs = [a.strip() for a in resource_attribute.replace(",", " ").split()
             if a.strip()]
    if not attrs:
        params["resource_attribute"] = False
    elif len(attrs) == 1:
        params["resource_attribute"] = attrs[0]
    else:
        params["resource_attribute"] = attrs
    if attrs:
        params["resource_parameters"] = {"min_support": float(min_support)}
    decomp_arg = ("off" if decomposition_spec == "off"
                  else dict(decomposition_spec))
    fit: Dict[str, int] = {}
    params.update(_cost_params(cost_columns))
    ucm, family = pm4py_ucm.discover_ucm_by_attribute(
        df, split_attribute,
        decomposition=decomp_arg,
        noise_threshold=float(noise_threshold),
        node_metrics=list(overlay_nodes), edge_metrics=list(overlay_edges),
        parameters=params, progress_callback=_progress,
        return_family=True, fit=fit, prune=_prune_arg(prune_spec),
    )
    # With pruning that drops cases, the model is about the remaining ones.
    if family.pruned_case_ids:
        df = _without_cases(df, family.pruned_case_ids)
    if _status is not None:
        _status.update(label="Writing .jucm...")
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        pm4py_ucm.write_ucm(ucm, str(jucm_path))
        jucm_bytes = jucm_path.read_bytes()
    out = {
        "jucm": jucm_bytes,
        "n_maps": len(ucm.maps),
        "n_nodes": sum(len(m.nodes) for m in ucm.maps),
        "n_cases": int(df["case:concept:name"].nunique()),
        "n_events": int(len(df)),
        "n_activities": int(df["concept:name"].nunique()),
        "split": {
            "attribute": split_attribute,
            "values": len(family.cells),
            "cases": int(sum(c.n_cases for c in family.cells)),
            "largest_map": max(len(m.nodes) for m in ucm.maps),
        },
    }
    if prune_spec:
        out["prune"] = _family_prune_summary(family, prune_spec)
        out["dropped_case_ids"] = tuple(family.pruned_case_ids)
    if fit.get("total_cases"):
        out["fit"] = dict(
            fit,
            fitting_ratio=fit["fitting_cases"] / fit["total_cases"],
            coverage=((fit["fitting_cases"] + fit["repaired_cases"])
                      / fit["total_cases"]),
        )
    return out


@st.cache_data(show_spinner=False)
def _render_cached(jucm_bytes: bytes, style: str,
                   heatmap: bool = False,
                   node_metric: Optional[str] = None,
                   edge_metric: Optional[str] = None,
                   heatmap_global: bool = False) -> bytes:
    heat_node = ((node_metric, node_metric.endswith("_time"))
                 if heatmap and node_metric else None)
    heat_edge = ((edge_metric, edge_metric.endswith("_time"))
                 if heatmap and edge_metric else None)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        jucm_path = td / "model.jucm"
        jucm_path.write_bytes(jucm_bytes)
        ucm = pm4py_ucm.read_ucm(str(jucm_path))
        png_path = td / "model.png"
        _render_png(ucm, style, str(png_path),
                    heatmap_node=heat_node, heatmap_edge=heat_edge,
                    heatmap_global=heatmap_global)
        return png_path.read_bytes()


# Inline-SVG model rendering (single/stacked, navigable stub links, the
# dynamic-stub picker markup) lives in the PACKAGE
# (pm4py_ucm.visualization.ucm.svg), so the app, the family grid, and the
# HTML reports share one implementation and it carries unit tests. This
# app keeps only the Streamlit-specific viewer (_svg_viewer) and the
# cached wrappers below.


# Both BPMN downloads nest plug-ins as collapsed sub-processes rather than
# the library's default call activities: bpmn.io (where most people will
# open the file) drills into a collapsed sub-process but has no way to reach
# the process a call activity points at, and pm4py's reader needs it too.
_APP_BPMN_OPTIONS = {"stubs": "inline"}


@st.cache_data(show_spinner=False)
def _bpmn_cached(jucm_bytes: bytes,
                 heatmap: bool = False,
                 node_metric: Optional[str] = None,
                 edge_metric: Optional[str] = None,
                 heatmap_global: bool = False) -> bytes:
    """The model as a BPMN 2.0 file (cached per ``jucm`` + heat-map
    settings), carrying the active heat-map as BPMN-in-Color attributes.

    The ``.jucm`` holds the graphviz layout, whose component clusters may sit
    side by side; BPMN lanes must stack, so the exporter lays the maps out
    again with the swim-lane layouter (its warning is expected here and is
    silenced). Node metrics ride in the ``.jucm`` metadata already.
    Stubs are inlined (``_APP_BPMN_OPTIONS``) so viewers can drill down."""
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        jucm_path.write_bytes(jucm_bytes)
        ucm = pm4py_ucm.read_ucm(str(jucm_path))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        xml = pm4py_ucm.convert_to_bpmn_xml(
            ucm,
            heatmap_node=node_metric if heatmap else None,
            heatmap_edge=edge_metric if heatmap else None,
            heatmap_global=bool(heatmap and heatmap_global),
            validate=False,
            **_APP_BPMN_OPTIONS,
        )
    return xml.encode("utf-8")


@st.cache_data(show_spinner=False)
def _family_bpmn_zip(mine_fingerprint: str, _family, umbrella_jucm: bytes,
                     heatmap: bool = False,
                     node_metric: Optional[str] = None,
                     edge_metric: Optional[str] = None,
                     heat_scope: str = "local") -> bytes:
    """Per-cell ``.bpmn`` files plus the umbrella as ``family_umbrella.bpmn``
    in one ``.zip`` — download-only, built on request. The umbrella is read
    back from its cached ``.jucm`` so the assembly is not repeated; the
    heat-map follows the view's scope (``"family"`` = one shared range)."""
    with tempfile.TemporaryDirectory() as td:
        umb_path = Path(td) / "umbrella.jucm"
        umb_path.write_bytes(umbrella_jucm)
        umbrella = pm4py_ucm.read_ucm(str(umb_path))
        zip_path = Path(td) / "family_bpmn.zip"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            pm4py_ucm.write_bpmn_family(
                _family, str(zip_path), assembled=umbrella,
                family_scale=bool(heatmap and heat_scope == "family"),
                heatmap_node=node_metric if heatmap else None,
                heatmap_edge=edge_metric if heatmap else None,
                heatmap_global=bool(heatmap and heat_scope == "global"),
                validate=False,
                **_APP_BPMN_OPTIONS,
            )
        return zip_path.read_bytes()


@st.cache_data(show_spinner=False)
def _render_svg_cached(jucm_bytes: bytes, style: str,
                       heatmap: bool = False,
                       node_metric: Optional[str] = None,
                       edge_metric: Optional[str] = None,
                       heatmap_global: bool = False,
                       currency: str = "") -> str:
    """The model as one inline SVG string (cached per ``jucm`` + notation
    + heat-map settings + currency label).

    SVG zooms and pans crisply where a raster does not, and its text is
    selectable. Decomposed models stack their maps and hyperlink each
    stub to its sub-map — see :func:`pm4py_ucm.visualization.ucm.svg`.

    ``heatmap`` colours/thickens activities and edges by the first overlay
    metric, per diagram (``node_metric`` / ``edge_metric`` name the driving
    metrics — the overlay's ``perf_<metric>`` metadata must be present).
    """
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        jucm_path.write_bytes(jucm_bytes)
        ucm = pm4py_ucm.read_ucm(str(jucm_path))
        return _svgmod.model_to_svg(
            ucm, style, heatmap=heatmap,
            node_metric=node_metric, edge_metric=edge_metric,
            heatmap_global=heatmap_global, currency=currency)


def _render_png(ucm, style: str, out_path: str,
                heatmap_node=None, heatmap_edge=None,
                heatmap_global=False) -> str:
    params = {"style": style,
              "heatmap_node": heatmap_node, "heatmap_edge": heatmap_edge,
              "heatmap_global": heatmap_global}
    if len(ucm.maps) <= 1:
        gviz = _visualizer.apply(ucm, parameters=params)
        return _visualizer.save(gviz, out_path)
    from pm4py_ucm.visualization.ucm.variants import classic as _classic
    panels: List[Tuple[str, str]] = []
    tmpdir = tempfile.mkdtemp(prefix="pm4py_ucm_v2_")
    for idx, ucm_map in enumerate(ucm.maps):
        per = dict(params)
        per["map_index"] = idx
        per["format"] = "png"
        gviz = _classic.apply(ucm, parameters=per)
        gviz.format = "png"
        base = os.path.join(tmpdir, f"map_{idx:03d}")
        rendered = _dotmod.render(gviz, filename=base, cleanup=True)
        panels.append((ucm_map.name or f"Map{idx}", rendered))
    return _stacked._composite(panels, out_path)


# ---------------------------------------------------------------------------
# Scenario synthesis (cached)
# ---------------------------------------------------------------------------

def _coerce_str_object(df):
    """Coerce pandas ``string`` (arrow-backed) columns to plain ``object``.

    ``pm4py.format_dataframe`` gives a CSV import's ``concept:name`` /
    ``case:concept:name`` the pandas ``StringDtype`` (arrow-backed), whereas
    ``pm4py.read_xes`` yields plain ``object`` strings. On an arrow-string
    column, ``groupby(...).agg(tuple)`` produces an arrow ``list<string>``
    whose ``.nunique()`` / ``.value_counts()`` raises
    ``ArrowNotImplementedError: Function 'unique' has no kernel ...`` — which
    broke the variant filter options for *every* CSV log. Coercing to object
    makes CSV logs behave exactly like XES logs everywhere (variant options,
    filters, export, mining)."""
    if isinstance(df, pd.DataFrame):
        cols = list(df.select_dtypes(include=["string"]).columns)
        if cols:
            df = df.astype({c: object for c in cols})
    return df


def _parse_stamps(raw, dayfirst=False):
    """Parse a text timestamp column to UTC datetimes; NaT where unreadable.

    ISO-8601 values go through pandas' strict ISO parser first. Only what
    that leaves unread is handed to the per-element ``mixed`` parser with
    ``dayfirst``. The split matters: dateutil applies ``dayfirst`` to
    ``2024-06-03`` too and returns 6 March, so a day-first log with ISO
    stamps in it would be silently scrambled if everything went the
    ``mixed`` way.
    """
    text = raw.astype(str).str.strip()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            out = pd.to_datetime(text, format="ISO8601", errors="coerce", utc=True)
        except (TypeError, ValueError):
            out = pd.Series(pd.NaT, index=text.index, dtype="datetime64[ns, UTC]")
        rest = out.isna() & raw.notna()
        if rest.any():
            try:
                more = pd.to_datetime(text[rest], format="mixed", errors="coerce",
                                      utc=True, dayfirst=dayfirst)
            except (TypeError, ValueError):
                more = pd.to_datetime(text[rest], errors="coerce", utc=True,
                                      dayfirst=dayfirst)
            out = out.astype(more.dtype) if out.dtype != more.dtype else out
            out[rest] = more
    return out


def _format_csv_df(df, case_col, activity_col, ts_col, role_col, resource_col,
                   dayfirst=False, start_col=""):
    """Format a raw CSV DataFrame for pm4py, mapping the chosen role / resource
    columns to ``org:role`` / ``org:resource``.

    ``start_col`` names the column holding each event's start time. It is
    parsed like the completion timestamp and becomes ``start_timestamp``,
    the column every engine reads to tell an interval log. The mapping is
    authoritative: with no start mapped the result has no
    ``start_timestamp``, even if the file has a column of that name.

    ``dayfirst`` reads ``03/06/2024`` as 3 June rather than 6 March. It has
    to be applied *before* ``format_dataframe``, which would otherwise parse
    the column month-first itself and hand back a datetime we could no
    longer re-read.

    The role/resource rename is applied **before** ``format_dataframe`` — not
    after — because ``format_dataframe`` writes the pm4py-canonical columns
    (``concept:name``, ``case:concept:name``, ``time:timestamp``) by *dropping*
    any existing same-named column and copying the mapped source into it. A log
    whose role/resource column is literally named ``concept:name`` (a common
    export convention: the phase/role sits in ``concept:name`` and the activity
    in another column) would otherwise have that column overwritten by the
    activity copy and then renamed to ``org:role`` — leaving **no**
    ``concept:name`` activity column at all, so mining fails with "the specified
    activity column is not contained in the dataframe". Renaming first makes the
    user's column mapping authoritative regardless of the source names.
    """
    renames: Dict[str, str] = {}
    if role_col and role_col != "org:role":
        renames[role_col] = "org:role"
    if resource_col and resource_col != "org:resource":
        renames[resource_col] = "org:resource"
    if renames:
        # Drop any pre-existing target column that isn't itself a rename source,
        # so the rename can't create duplicate labels (e.g. a log that already
        # carries an unrelated ``org:resource`` while the user maps a different
        # column to it).
        sources = set(renames)
        for tgt in set(renames.values()):
            if tgt in df.columns and tgt not in sources:
                del df[tgt]
        df = df.rename(columns=renames)
        # A format key that pointed at a renamed column follows the rename.
        case_col = renames.get(case_col, case_col)
        activity_col = renames.get(activity_col, activity_col)
        ts_col = renames.get(ts_col, ts_col)
        start_col = renames.get(start_col, start_col)
    if start_col:
        # Parsed before format_dataframe, so the starts travel with their
        # rows through its sort and through the rows it drops.
        df = _with_start_timestamp(df, start_col, ts_col,
                                   (case_col, activity_col), dayfirst)
    if dayfirst and ts_col in df.columns and \
            not pd.api.types.is_datetime64_any_dtype(df[ts_col]):
        df = df.copy()
        df[ts_col] = _parse_stamps(df[ts_col], dayfirst=True)
    df = pm4py.format_dataframe(
        df, case_id=case_col, activity_key=activity_col, timestamp_key=ts_col,
    )
    df = _ensure_datetime_timestamp(df, ts_col, dayfirst)
    if start_col:
        df = _check_start_timestamp(df, start_col, ts_col)
    elif _START_KEY in df.columns:
        df = df.drop(columns=[_START_KEY])
    return _coerce_str_object(df)


_START_KEY = "start_timestamp"
#: Below this a numeric stamp is an Excel serial day count, not an epoch.
#: 300000 days is the year 2721; epoch seconds that small are January 1970.
_EXCEL_SERIAL_MAX = 3e5
_TABLE_LABELS = {"csv": "CSV", "xlsx": "Excel workbook", "parquet": "Parquet"}


def _with_start_timestamp(df, start_col, ts_col, keep, dayfirst=False):
    """``df`` with ``start_col`` parsed into a ``start_timestamp`` column.

    A start that cannot be read stays missing (``NaT``) and its row is kept:
    the time metrics count such an event from its completion. A column where
    hardly anything reads as a date is a wrong mapping and raises, naming it.
    """
    if start_col == ts_col:
        raise ValueError(
            f"The start timestamp and the timestamp are both mapped to "
            f"`{start_col}`. Choose the column that holds each event's "
            "start, or set the start timestamp to (none).")
    if start_col not in df.columns:
        raise ValueError(
            f"The column mapped as start timestamp, `{start_col}`, is not "
            "in the file.")
    raw = df[start_col]
    parsed = (raw if pd.api.types.is_datetime64_any_dtype(raw)
              else _stamps_from_column(raw, dayfirst))
    n_present = int(raw.notna().sum())
    n_parsed = int(parsed.notna().sum()) if parsed is not None else 0
    if n_parsed == 0 or n_parsed < 0.5 * n_present:
        sample = ", ".join(repr(v) for v in raw.dropna().astype(str).head(3))
        raise ValueError(
            f"The column mapped as start timestamp, `{start_col}`, does not "
            f"contain dates or times (first values: {sample or 'empty'}). "
            "Choose the column that holds each event's start in the "
            "column mapping, or set it to (none), and apply the mapping "
            "again.")
    df = df.copy()
    if start_col != _START_KEY and start_col not in keep:
        del df[start_col]
    df[_START_KEY] = parsed
    return df


def _check_start_timestamp(df, start_col, ts_col):
    """Put the starts on the completions' clock and refuse a swapped pair."""
    done = df["time:timestamp"]
    start = pd.to_datetime(df[_START_KEY], utc=True, errors="coerce")
    tz = getattr(done.dt, "tz", None)
    start = start.dt.tz_localize(None) if tz is None else start.dt.tz_convert(tz)
    df = df.copy()
    df[_START_KEY] = start
    present = start.notna()
    late = int((present & (start > done)).sum())
    if late and late > 0.5 * int(present.sum()):
        raise ValueError(
            f"In {late:,} of {int(present.sum()):,} rows the start "
            f"(`{start_col}`) is after the completion (`{ts_col}`): the two "
            "columns look swapped. Map the later of the two as Timestamp "
            "and the earlier as Start timestamp.")
    return df


def _stamps_from_column(raw, dayfirst=False):
    """Parse a raw column as timestamps, or ``None`` when it cannot be tried.

    Text goes through :func:`_parse_stamps`; numbers are read as epochs,
    the unit guessed from the magnitude.
    """
    if pd.api.types.is_numeric_dtype(raw):
        try:
            peak = float(pd.to_numeric(raw, errors="coerce").abs().max())
        except (TypeError, ValueError):
            peak = float("nan")
        if peak != peak:  # NaN
            return None
        try:
            if peak < _EXCEL_SERIAL_MAX:
                # Excel stores a date as days since 1899-12-30 (45000 is
                # 2023); an epoch that small would be January 1970.
                return pd.to_datetime(raw, unit="D", origin="1899-12-30",
                                      utc=True, errors="coerce")
            unit = ("s" if peak < 1e11 else "ms" if peak < 1e14
                    else "us" if peak < 1e17 else "ns")
            return pd.to_datetime(raw, unit=unit, utc=True, errors="coerce")
        except (TypeError, ValueError, OverflowError):
            return None
    try:
        return _parse_stamps(raw, dayfirst=dayfirst)
    except (TypeError, ValueError):
        return None


def _ensure_datetime_timestamp(df, ts_col, dayfirst=False):
    """Make sure the mapped timestamp column really is a datetime.

    ``pm4py.format_dataframe`` converts text columns with a *silent*
    ``try/except: pass``, and only text columns — so a timestamp it cannot
    parse under its default format, or an integer epoch column, comes back
    unchanged. Nothing complains until the first mine, deep inside pm4py
    ("the dataframe should (at least) contain a column of type date"), which
    on Streamlit Cloud is a redacted crash with no hint that the column
    mapping is the problem. This happened on the bundled ``devlog.csv``,
    whose ISO-8601 ``2026-07-17T20:27:06.425Z`` stamps the deployed pm4py
    left as strings.

    Parse it here instead: ISO-8601 first (the fast path), then pandas'
    per-element ``mixed`` parser, then integer epochs (unit guessed from the
    magnitude). Rows whose stamp cannot be read are dropped, as
    ``format_dataframe`` does for its own parse. If *no* row parses, raise a
    ``ValueError`` that names the chosen column, so the mapping panel can
    show it next to the selector that caused it.
    """
    ts_key = "time:timestamp"
    if ts_key not in df.columns or pd.api.types.is_datetime64_any_dtype(df[ts_key]):
        return df
    raw = df[ts_key]
    parsed = _stamps_from_column(raw, dayfirst)
    # Accept only when most of the present values read as dates: a free-text
    # column with the odd date in it is a wrong mapping, not a timestamp.
    n_present = int(raw.notna().sum())
    n_parsed = int(parsed.notna().sum()) if parsed is not None else 0
    if n_parsed == 0 or n_parsed < 0.5 * n_present:
        sample = ", ".join(repr(v) for v in raw.dropna().astype(str).head(3))
        raise ValueError(
            f"The column mapped as timestamp, `{ts_col}`, does not contain "
            f"dates or times (first values: {sample or 'empty'}). Choose the "
            "column that holds each event's date/time in the column mapping "
            "and apply the mapping again."
        )
    df = df.copy()
    df[ts_key] = parsed
    return df[df[ts_key].notna()]


def _read_log_for_scenarios(log_bytes: bytes, log_kind: str, csv_columns):
    """Materialise the log as a DataFrame / EventLog, without mining.

    The log-loading branch of :func:`_log_and_tree` minus the tree step,
    for the one caller that wants just the parsed log: the family
    partitioner's :func:`_load_log_df`. The model and scenarios paths take
    their log (and tree) from the cached :func:`_log_and_tree` instead.
    (Name kept for history; it is no longer scenarios-specific.)
    """
    if log_kind in _TABLE_KINDS:
        case_col, activity_col, ts_col, role_col, resource_col = csv_columns[:5]
        dayfirst = bool(csv_columns[5]) if len(csv_columns) > 5 else False
        df = _read_table_bytes(log_bytes, log_kind, _csv_sheet(csv_columns))
        return _format_csv_df(
            df, case_col, activity_col, ts_col, role_col, resource_col,
            dayfirst, _csv_start_col(csv_columns))

    xes_bytes = _plain_xes_bytes(log_bytes, log_kind)
    with tempfile.TemporaryDirectory() as td:
        xes_path = Path(td) / "log.xes"
        xes_path.write_bytes(xes_bytes)
        return pm4py.read_xes(str(xes_path))


@st.cache_data(show_spinner=False)
def _synthesize(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    noise_threshold: float,
    condition_strategy: str,         # "variant" | "data-driven"
    max_loop_iterations: int,
    decision_tree_max_depth: int,
    group_name: str,
    decomposition_spec,              # "off" | tuple of (key, value) pairs
    resource_attribute: str,
    min_support: float,
    _file_hash: str,
    filter_spec: Tuple = (),
    _status=None,
    _progress=None,
    _parses=None,
    prune_spec: Tuple = (),
) -> Dict[str, Any]:
    """Run the full concurrency-aware variant + scenario pipeline.

    Two strategies, picked one at a time:

    * ``"variant"`` — single ``MinedScenarios`` group, lossless arc
      conditions (``variant_id == v_i``).
    * ``"data-driven"`` — single group, arc conditions mined from
      case-level attributes via a per-OR-fork DecisionTreeClassifier.

    ``decomposition_spec`` follows the sidebar's cache-friendly form
    (``"off"`` or a sorted tuple of ``(key, value)`` pairs) and is
    forwarded to the converter. Decomposed models are fully supported:
    the synthesizer walks every map, so XORs and loops that land in
    plug-in maps receive their conditions and counters there (see
    :func:`pm4py_ucm.discover_scenarios`).
    """
    def _phase(label: str) -> None:
        if _status is not None:
            _status.update(label=label)

    # Same cached (log, tree) the Model view's _mine uses — keyed on the log
    # + noise threshold alone (see _log_and_tree). So re-synthesizing after
    # only the decomposition / strategy / loop settings changed reuses the
    # parsed log and the mined tree rather than re-reading and re-mining; and
    # if the Model view already mined this log at this noise, the tree is
    # already cached and this is a straight hit. The tree is pinned to both
    # the UCM builder and the clustering pass, exactly as before. With
    # pruning on, it is the pruned tree the Model view shows.
    log, tree = _model_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash, prune_spec, _status=_status,
    )

    # Resolve resource params + decomposition argument the same way
    # the model-mining path does, so the UCM the scenarios attach to
    # matches the Model tab when both use the same settings.
    params: Dict[str, Any] = {"process_tree": tree}
    attrs = [a.strip() for a in resource_attribute.replace(",", " ").split()
             if a.strip()]
    if not attrs:
        params["resource_attribute"] = False
    elif len(attrs) == 1:
        params["resource_attribute"] = attrs[0]
    else:
        params["resource_attribute"] = attrs
    if attrs:
        params["resource_parameters"] = {"min_support": float(min_support)}

    if decomposition_spec == "off":
        decomp_arg: Any = "off"
    else:
        decomp_arg = dict(decomposition_spec)

    _phase("Mining performers & converting tree to UCM...")
    ucm = pm4py_ucm.discover_ucm_inductive(
        log, parameters=params, decomposition=decomp_arg,
    )

    _phase("Clustering variants (concurrency-aware replay)...")
    clustering = _clustering_mod.cluster(
        log, tree, progress_callback=_progress, parses=_parses,
    )

    _phase(f"Synthesizing {condition_strategy} scenarios...")
    synth_kwargs: Dict[str, Any] = dict(
        group_name=group_name,
        emit_conditions=True,
        max_loop_iterations=int(max_loop_iterations),
        condition_strategy=condition_strategy,
    )
    if condition_strategy == "data-driven":
        synth_kwargs["log"] = log
        synth_kwargs["decision_tree_max_depth"] = int(decision_tree_max_depth)
        # Labelling which branch each case took at each XOR is another
        # replay of the same log on the same tree; hand it the session's
        # table so it reads the parses clustering has just used.
        synth_kwargs["parses"] = _parses
    group = _scenarios.synthesize_scenarios(ucm, tree, clustering, **synth_kwargs)
    data_group = group if condition_strategy == "data-driven" else None

    # The CSV reports feed the tables shown on this tab, so they are built
    # now. The .jucm is download-only (this view shows no model), so it is
    # NOT written here — the mined UCM is returned instead and serialized on
    # demand by :func:`_scenario_jucm` when the user prepares downloads.
    _phase("Writing variant reports...")
    var_buf = io.StringIO()
    _reports.write_variants_report(clustering, var_buf)
    variants_csv = var_buf.getvalue().encode("utf-8")

    case_buf = io.StringIO()
    _reports.write_case_variant_map(clustering, case_buf)
    case_map_csv = case_buf.getvalue().encode("utf-8")

    condition_csv: Optional[bytes] = None
    if data_group is not None:
        cond_buf = io.StringIO()
        _reports.write_condition_mining_report(data_group, cond_buf)
        condition_csv = cond_buf.getvalue().encode("utf-8")

    variants_df = pd.read_csv(io.BytesIO(variants_csv))
    condition_df: Optional[pd.DataFrame] = None
    if condition_csv is not None:
        condition_df = pd.read_csv(io.BytesIO(condition_csv))

    return {
        "ucm": ucm,
        # Kept whole (not just the CSV reports derived from it) so the
        # Simulation section can select the log down to chosen variants
        # through the library's own filter rather than re-deriving the
        # case -> variant mapping here. ~48 KB pickled on a 5,600-case log.
        "clustering": clustering,
        "variants_csv": variants_csv,
        "case_map_csv": case_map_csv,
        "condition_csv": condition_csv,
        "variants_df": variants_df,
        "condition_df": condition_df,
        "n_variants": len(clustering.variants),
        "n_sequence_variants": clustering.sequence_variant_count,
        "compression_ratio": clustering.compression_ratio,
        "fitness_percentage": clustering.fitness_percentage,
        # Cases whose replay was truncated by the state budget rather than
        # refuted by the tree. Normally zero; when it is not, the fitness
        # figure understates the model and the remedy is a bigger budget,
        # not a different model.
        "n_budget_exhausted": len(clustering.budget_exhausted_case_ids),
        "n_noise": len(clustering.noise_case_ids),
        "n_scenarios": sum(len(g.scenarios) for g in ucm.scenario_groups),
        "n_groups": len(ucm.scenario_groups),
        "group_names": [g.name for g in ucm.scenario_groups],
        "n_maps": len(ucm.maps),
    }


@st.cache_data(show_spinner=False)
def _simulate_scenarios(synth_fingerprint: str, _ucm):
    """Run every scenario on the synthesized model, jUCMNav-style.

    Cached on the synthesis fingerprint; ``_ucm`` is the unhashable payload
    carried on the synthesis result, same convention as
    :func:`_scenario_jucm`. Returns ``(results, error)`` — a model with no
    scenarios raises rather than returning "nothing wrong", and that
    distinction is worth keeping all the way to the UI.
    """
    from pm4py_ucm.algo import scenario_traversal as _st
    try:
        return _st.traverse_all(_ucm), ""
    except _st.NoScenariosError as exc:
        return [], str(exc)
    except Exception as exc:                     # pragma: no cover - env
        return [], f"{type(exc).__name__}: {exc}"


def _render_failure(exc: Exception) -> str:
    """One line on why a model picture could not be produced.

    Tells a missing Graphviz from a layout Graphviz gave up on: the two
    need different fixes, and the second used to be reported as the first.
    """
    name = type(exc).__name__
    if name == "ExecutableNotFound":
        return ("Graphviz was not found: check that its `dot` binary is on "
                "the PATH.")
    stderr = getattr(exc, "stderr", None)
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")
    first = next((ln.strip() for ln in (stderr or "").splitlines()
                  if ln.strip().lower().startswith("error")), "")
    if first:
        return (f"Graphviz could not lay the model out ({first}). The model "
                "is probably too large for one diagram: a tighter "
                "decomposition, a higher noise threshold or a log filter "
                "makes the maps smaller.")
    return f"{name}: {str(exc)[:300]}"


@st.cache_data(show_spinner=False)
def _simulation_svg(synth_fingerprint: str, style: str, mode: str,
                    picks: Tuple[str, ...], _ucm, _results,
                    currency: str = ""):
    """The model rendered with a coverage or A/B highlight.

    Keyed on what the user chose, not on the (unhashable) results — those
    are derived from the same fingerprint, so the key is complete.

    Returns ``(svg, payload, error)``; ``svg`` is ``None`` and ``error``
    says why when the model could not be drawn.
    """
    from pm4py_ucm.algo import scenario_coverage as _sc
    by_name = {r.scenario: r for r in _results}
    chosen = [by_name[n] for n in picks if n in by_name]
    if not chosen:
        return None, None, ""
    if mode == "compare" and len(chosen) == 2:
        cmp = _sc.compare(_ucm, chosen[0], chosen[1])
        render = _sc.comparison_render(_ucm, cmp)
        payload = cmp
    else:
        cov = _sc.coverage(_ucm, chosen)
        render = _sc.coverage_render(_ucm, cov)
        payload = cov
    try:
        return (_svgmod.model_to_svg(_ucm, style, coverage=render,
                                     currency=currency), payload, "")
    except Exception as exc:                     # pragma: no cover - env
        return None, payload, _render_failure(exc)


def _scenario_jucm(synth_fingerprint: str, _ucm) -> bytes:
    """The synthesized model as ``.jucm`` bytes — download-only, built on
    request. Cached on ``synth_fingerprint``; ``_ucm`` is the unhashable
    payload carried on the synthesis result."""
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        pm4py_ucm.write_ucm(_ucm, str(jucm_path))
        return jucm_path.read_bytes()


# ---------------------------------------------------------------------------
# Model families (cached)
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def _load_log_df(log_bytes: bytes, log_kind: str, csv_columns,
                 _file_hash: str) -> pd.DataFrame:
    """The event log as a DataFrame — the form the family partitioner
    works on. Cached so attribute detection / preview / mining all hit
    the same parse."""
    log = _read_log_for_scenarios(log_bytes, log_kind, csv_columns)
    if isinstance(log, pd.DataFrame):
        return log
    return pm4py.convert_to_dataframe(log)


@st.cache_data(show_spinner=False)
def _filtered_log_df(log_bytes: bytes, log_kind: str, csv_columns,
                     filter_spec: Tuple, _file_hash: str) -> pd.DataFrame:
    """The event log as a DataFrame with the sidebar log filters applied.

    The shared filtered view the Family, Compare and Dashboards paths mine and
    measure from — so the whole app honours one global filter (the Model and
    Scenarios paths get the same filtered log from :func:`_log_and_tree`). An
    empty ``filter_spec`` is a straight pass-through to the full log, and is
    cached separately, so an unfiltered session pays nothing. Cached on the
    log + filter."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if filter_spec:
        # pm4py.get_variants (used by the variant-rank filter) hard-rejects a
        # non-datetime timestamp column, which a mis-mapped timestamp produces
        # -- and it raises from deep inside the filter, so the whole app dies
        # on what is really a column-mapping mistake. Coerce first: a correctly
        # mapped log is already datetime and this is a no-op.
        ts = "time:timestamp"
        if ts in df.columns and not pd.api.types.is_datetime64_any_dtype(df[ts]):
            df = df.copy()
            try:
                df[ts] = pd.to_datetime(df[ts], errors="coerce")
            except (TypeError, ValueError):
                df[ts] = pd.to_datetime(df[ts], errors="coerce",
                                        format="mixed", utc=True)
        df = _apply_log_filters(df, filter_spec)
        if not isinstance(df, pd.DataFrame):
            df = pm4py.convert_to_dataframe(df)
    return df


@st.cache_data(show_spinner=False)
def _screen_log(log_bytes: bytes, log_kind: str, csv_columns,
                filter_spec: Tuple, _file_hash: str):
    """Profile the (filtered) log and decide whether mining needs a warning.

    One pass over the log, no mining — cheap enough to run on upload. Cached
    on the same key as :func:`_filtered_log_df`, so relaxing or tightening a
    filter re-screens automatically, which is the whole point: the user
    reduces the log and immediately sees the reassessment.

    Returns ``(LogProfile, MiningRisk)``. The risk carries a reason, never a
    predicted duration — see ``docs/miner_performance.md`` for why mining
    cost can be ranked but not timed."""
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    profile = _complexity.profile_log(df)
    return profile, _complexity.screen_mining(profile)


@st.cache_data(show_spinner="Estimating replay cost...")
def _replay_estimate(log_bytes: bytes, log_kind: str, csv_columns,
                     noise_threshold: float, filter_spec: Tuple,
                     _file_hash: str) -> Dict[str, Any]:
    """Time-box a replay probe and extrapolate its cost.

    Replay is close to linear in cases, but the per-case constant varies by
    ~500x across logs, so it has to be measured rather than predicted. The
    probe is time-boxed rather than fixed-size: a fixed sample is most
    expensive exactly on the logs where the warning matters. Logs cheap
    enough simply finish inside the budget and come back ``complete`` —
    which is most of them.

    Returns plain numbers (not the clustering) so the cache stays small;
    a completed probe means the real run will be about as quick.
    """
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    _log, tree = _log_and_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash,
    )
    # 10s, not 5: below that the prompt costs more attention than it saves,
    # since reading it and deciding takes about that long anyway. A log whose
    # replay fits inside the budget is simply computed and never interrupts.
    est = _complexity.estimate_replay(df, tree, time_budget=10.0)
    return {
        "complete": est.complete,
        "estimated_total_s": est.estimated_total_s,
        "sampled_cases": est.sampled_cases,
        "total_cases": est.total_cases,
        "noise_rate": est.noise_rate,
    }


@st.cache_data(show_spinner=False)
def _log_is_interval(log_bytes: bytes, log_kind: str, csv_columns,
                     _file_hash: str) -> bool:
    """Whether the log carries two timestamps per event (a start_timestamp).

    Matches :func:`build_fact_table`'s criterion — an interval log is one
    whose DataFrame has a ``start_timestamp`` column — but detects it
    without a full parse (this is read on every sidebar render, before
    mining). A CSV is an interval log exactly when its column mapping names
    a start timestamp (:func:`_format_csv_df` writes the column then, and
    only then); an XES only yields that column when it declares a
    ``start_timestamp`` attribute, which then appears literally in the XML.
    Lifecycle start/complete logs, as elsewhere in the app, count as single.
    """
    if log_kind in _TABLE_KINDS:
        return bool(_csv_start_col(csv_columns))
    try:
        return b"start_timestamp" in _plain_xes_bytes(log_bytes, log_kind)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Log filters (Model + Scenarios): a pre-mining transform of the event log.
# ---------------------------------------------------------------------------

def _apply_rename(df, rename_map):
    """Return ``df`` with ``concept:name`` relabelled via ``rename_map``
    (``{original: new}``), leaving unmapped activities untouched.

    A new frame — never mutate the (cached) input in place. Two originals
    mapped to the same new name merge into one activity, which is a deliberate
    use of renaming (e.g. collapsing lifecycle variants)."""
    if not rename_map:
        return df
    return df.assign(**{
        "concept:name": df["concept:name"].map(
            lambda v: rename_map.get(v, v))})


def _as_hashable(value):
    """Deep-convert lists to tuples, so a value that has been through JSON is
    hashable again.

    A saved project round-trips ``filter_spec`` through JSON, which turns every
    tuple into a list — and ``filter_spec`` is documented as hashable because
    it is part of a ``@st.cache_data`` key and is fingerprinted with ``repr``.
    A one-level ``tuple(tuple(p) for p in ...)`` is not enough: it fixes the
    ``(key, value)`` pairs but leaves each value a list, so a resumed
    ``variant_cap`` whose ``base_spec`` was non-empty came back unhashable and
    with a different repr from the one that was saved — which silently changed
    every fingerprint derived from it, so the cost screen re-asked for consent
    it had already been given."""
    if isinstance(value, (list, tuple)):
        return tuple(_as_hashable(v) for v in value)
    return value


def _apply_log_filters(log, filter_spec):
    """Apply the sidebar activity rename + log filters to a DataFrame log
    before mining.

    ``filter_spec`` is a hashable, sorted tuple of ``(key, value)`` pairs (or
    empty, which is a no-op) so it can be part of a ``@st.cache_data`` key.
    Applied in order:

    * ``rename_map`` (tuple of ``(original, new)`` pairs) — relabel activities
      FIRST, so every downstream step (and the mined model + exports) sees the
      new names;
    * ``variant_cap`` ``(lo, hi, base_spec)`` — a one-click variant reduction
      from the cost screen. Keeps the CASES that variants ``lo…hi`` selected
      on the log filtered by ``base_spec`` (the spec in force when it was
      clicked), so a filter applied afterwards cannot widen it back;
    * ``activity_cap`` (tuple of names) — the other one-click reduction,
      recorded the same way: the activity NAMES it selected, not a rank
      range to be re-read against whatever the log looks like later;
    * ``activity_ranks`` ``(lo, hi)`` — keep activities whose 1-based
      frequency rank falls in ``[lo, hi]`` (rank 1 = most frequent), so a
      range slider can keep the most, the least, or a middle band;
    * ``exclude_activities`` (tuple) — drop these activity names;
    * ``attr_expr`` (ƒ string) — keep cases whose per-case attribute
      predicate is true, e.g. ``attr("Channel") == "Web"`` or
      ``attr("amount") > 500 and duration() < 30``;
    * ``duration_pct`` ``(lo, hi)`` — keep cases whose end-to-end cycle time
      (earliest start to latest completion; first to last event on a log
      without start timestamps) falls in the ``[lo, hi]`` percentile band
      of the remaining cases (0 = fastest, 100 = slowest);
    * ``variant_ranks`` ``(lo, hi)`` — keep trace variants ranked in
      ``[lo, hi]`` by frequency;
    * ``time_from`` / ``time_to`` (``"%Y-%m-%d %H:%M:%S"`` strings) +
      ``time_mode`` (``"traces_intersecting"`` / ``"traces_contained"``) —
      keep cases in the window.

    Activity filters remove the matching events from every trace (the process
    then flows around them); the model is re-mined on the filtered log.
    """
    if not filter_spec:
        return log
    spec = dict(filter_spec)
    df = log if isinstance(log, pd.DataFrame) else pm4py.convert_to_dataframe(log)

    rename = spec.get("rename_map")
    if rename:
        df = _apply_rename(df, dict(rename))

    # A one-click variant reduction from the cost screen, bound to the CASES
    # it selected rather than to a rank range re-evaluated later. Ranks are
    # relative to a population, and every filter above shrinks that
    # population: on a log where projecting onto the top 50 activities
    # collapses 7,223 distinct sequences to 1,200, a later re-read of "keep
    # the top 2,000" selects all 1,200 — the reduction silently becomes a
    # no-op and every case it had dropped comes back. ``base`` is the spec
    # that was in force at the moment the reduction was clicked, so the
    # selection is recomputed against exactly the log the user was looking
    # at and then applied as a case filter, which survives any later filter.
    # ``base`` never contains ``variant_cap`` (so this cannot recurse) nor
    # ``rename_map`` (already applied to ``df`` just above).
    vcap = spec.get("variant_cap")
    if vcap:
        lo, hi, base = vcap
        base_df = _apply_log_filters(df, _as_hashable(base))
        ranked = sorted(pm4py.get_variants(base_df).items(),
                        key=lambda kv: kv[1], reverse=True)
        selected = [k for k, _ in ranked[lo - 1:hi]]
        if selected:
            kept = pm4py.filter_variants(base_df, selected, retain=True)
            df = df[df["case:concept:name"].isin(
                set(kept["case:concept:name"]))]

    ranks = spec.get("activity_ranks")
    exclude = spec.get("exclude_activities")
    acap = spec.get("activity_cap")
    if ranks or exclude or acap:
        counts = df["concept:name"].value_counts()  # descending frequency
        keep = set(counts.index)
        if ranks:
            lo, hi = ranks
            keep = set(counts.index[lo - 1:hi])
        # The one-click activity reduction names its activities outright, for
        # the same reason ``variant_cap`` names its cases: a rank range is
        # relative to a population, and every other filter moves it.
        if acap:
            keep &= set(acap)
        keep -= set(exclude or ())
        df = pm4py.filter_event_attribute_values(
            df, "concept:name", keep, level="event", retain=True)

    # Attribute predicate (the ƒ language): keep the cases whose per-case
    # expression is true — e.g. attr("Channel") == "Web", attr("amount") > 500
    # and duration() < 30. Reuses the dashboards' fact table + formula
    # evaluator so the same grammar works here. Applied before the cycle-time
    # and variant filters so those populations are the attribute-filtered cases.
    attr_expr = spec.get("attr_expr")
    if attr_expr and str(attr_expr).strip():
        from pm4py_ucm.algo.dashboards import predicate_case_ids
        keep_ids = set(predicate_case_ids(df, str(attr_expr)))
        df = df[df["case:concept:name"].isin(keep_ids)]

    # End-to-end cycle-time band: keep cases whose per-case duration falls
    # in the [lo, hi] percentile of the remaining cases — 0 = fastest, 100 =
    # slowest. The duration is the package's one definition (earliest start
    # to latest completion), the same the dashboards, the family report and
    # the partition advisor show. Applied before the variant filter so the
    # variant options are computed on the same population.
    dpct = spec.get("duration_pct")
    if dpct:
        lo_pct, hi_pct = dpct
        from pm4py_ucm.util.timing import case_durations
        # Stable, so tied cases keep their order in the log.
        dur = case_durations(df).sort_values(kind="stable")  # fastest first
        n = len(dur)
        if n:
            lo_i = int(lo_pct / 100.0 * n)          # floor
            hi_i = int(hi_pct / 100.0 * n)
            if hi_pct / 100.0 * n > hi_i:           # ceil, so 100 keeps the last
                hi_i += 1
            keep_cases = set(dur.index[lo_i:hi_i])
            df = df[df["case:concept:name"].isin(keep_cases)]

    vranks = spec.get("variant_ranks")
    if vranks:
        lo, hi = vranks
        ranked = sorted(pm4py.get_variants(df).items(),
                        key=lambda kv: kv[1], reverse=True)
        selected = [k for k, _ in ranked[lo - 1:hi]]
        if selected:
            df = pm4py.filter_variants(df, selected, retain=True)

    t_from, t_to = spec.get("time_from"), spec.get("time_to")
    if t_from or t_to:
        mode = spec.get("time_mode", "traces_intersecting")
        ts = pd.to_datetime(df["time:timestamp"], utc=True, errors="coerce")
        lo = t_from or ts.min().strftime("%Y-%m-%d %H:%M:%S")
        hi = t_to or ts.max().strftime("%Y-%m-%d %H:%M:%S")
        df = pm4py.filter_time_range(df, lo, hi, mode=mode)

    return df


def _filter_summary(filter_spec) -> str:
    """A short human label for the active log filters (empty when none) —
    e.g. ``"activities 5–15, −2 activities, variants 1–20, 2022-09→2023-01"``.
    Used to name a pinned filtered model."""
    if not filter_spec:
        return ""
    spec = dict(filter_spec)
    parts = []
    if "variant_cap" in spec:
        parts.append(f"top {spec['variant_cap'][1]:,} variants as applied")
    if "activity_cap" in spec:
        parts.append(
            f"top {len(spec['activity_cap']):,} activities as applied")
    if "activity_ranks" in spec:
        lo, hi = spec["activity_ranks"]
        parts.append(f"activities {lo}–{hi}")
    if "exclude_activities" in spec:
        n = len(spec["exclude_activities"])
        parts.append(f"−{n} activit{'y' if n == 1 else 'ies'}")
    if spec.get("attr_expr"):
        _expr = str(spec["attr_expr"]).strip()
        parts.append(f"ƒ {_expr if len(_expr) <= 30 else _expr[:29] + '…'}")
    if "duration_pct" in spec:
        lo, hi = spec["duration_pct"]
        parts.append(f"cycle {lo}–{hi}%")
    if "variant_ranks" in spec:
        lo, hi = spec["variant_ranks"]
        parts.append(f"variants {lo}–{hi}")
    if "time_from" in spec or "time_to" in spec:
        lo = (spec.get("time_from") or "")[:10]
        hi = (spec.get("time_to") or "")[:10]
        parts.append(f"{lo}→{hi}")
    if "rename_map" in spec:
        n = len(spec["rename_map"])
        parts.append(f"renamed {n} activit{'y' if n == 1 else 'ies'}")
    return ", ".join(parts)


@st.cache_data(show_spinner=False)
def _activity_names(log_bytes: bytes, log_kind: str, csv_columns,
                    _file_hash: str) -> List[str]:
    """The log's original activity names by descending frequency — the rows
    the activity-rename editor offers (before any rename or filter)."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    return list(df["concept:name"].value_counts().index)


def _parse_rename_upload(uploaded) -> Dict[str, str]:
    """Parse an uploaded activity-rename mapping into ``{original: new}``.

    Accepts JSON (an ``{"old": "new", ...}`` object) or CSV (first column =
    original, second = new; a header row is fine — it is skipped if it does
    not match any activity). Blank / NaN new names are dropped."""
    raw = uploaded.getvalue()
    name = (uploaded.name or "").lower()
    if name.endswith(".json"):
        import json
        obj = json.loads(raw.decode("utf-8"))
        if not isinstance(obj, dict):
            raise ValueError(
                "JSON must be an object of \"original\": \"new\" pairs, "
                f"not a {type(obj).__name__}.")
        return {str(k): str(v).strip() for k, v in obj.items()
                if str(v).strip()}
    dfu = pd.read_csv(io.BytesIO(raw), header=None, dtype=str,
                      keep_default_na=False)
    out: Dict[str, str] = {}
    for _, row in dfu.iterrows():
        if len(row) < 2:
            continue
        old, new = str(row.iloc[0]).strip(), str(row.iloc[1]).strip()
        if old and new and old.lower() != "old" and old != new:
            out[old] = new
    return out


@st.cache_data(show_spinner=False)
def _log_filter_options(log_bytes: bytes, log_kind: str, csv_columns,
                        rename_spec: Tuple, _file_hash: str):
    """Upstream choices for the log-filter UI, from the log after only the
    activity **rename** is applied (rename is the first transform, so the
    filter's activity/date/variant choices are stated in the new names): the
    activity names by descending frequency, the date span (ISO ``YYYY-MM-DD``
    strings, or ``None``), and the total case and event counts (for the Model
    view's now/total metrics). The variant count and per-rank case coverage
    are *not* here — they depend on the activity + date filters, so they are
    recomputed by :func:`_variant_filter_options`. Cached; only read when
    filtering is enabled."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if rename_spec:
        df = _apply_rename(df, dict(rename_spec))
    acts = list(df["concept:name"].value_counts().index)
    ts = pd.to_datetime(df["time:timestamp"], utc=True, errors="coerce")
    dmin = ts.min()
    dmax = ts.max()
    return (acts,
            None if pd.isna(dmin) else dmin.date().isoformat(),
            None if pd.isna(dmax) else dmax.date().isoformat(),
            int(df["case:concept:name"].nunique()), int(len(df)))


@st.cache_data(show_spinner=False)
def _ranked_activities(log_bytes: bytes, log_kind: str, csv_columns,
                       filter_spec: Tuple, _file_hash: str):
    """Activity names by descending frequency on the log **as ``filter_spec``
    leaves it** — the ranking the cost screen's counts are quoting.

    :func:`_log_filter_options` ranks on the renamed-but-unfiltered log, which
    is right for a slider whose full range must span every activity. This one
    is for the gate's one-click reduction, which has to record the names it is
    actually offering ("the 50 most frequent activities **of 224**")."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if filter_spec:
        df = _apply_log_filters(df, filter_spec)
        if not isinstance(df, pd.DataFrame):
            df = pm4py.convert_to_dataframe(df)
    if df is None or len(df) == 0:
        return ()
    return tuple(df["concept:name"].value_counts().index)


@st.cache_data(show_spinner=False)
def _variant_filter_options(log_bytes: bytes, log_kind: str, csv_columns,
                            partial_spec: Tuple, _file_hash: str):
    """The variant count and per-rank cumulative case coverage, computed on
    the log **after** the activity + date filters in ``partial_spec`` are
    applied — so both reflect the current upstream filtering (excluding an
    activity or narrowing the date range changes which traces, hence which
    variants, exist). ``partial_spec`` is the hashable filter tuple with any
    ``variant_ranks`` removed.

    Returns ``(n_variants, variant_cum)`` where ``variant_cum[r - 1]`` is the
    percentage of (filtered) cases covered by the ``r`` most-frequent
    variants. Tie order does not matter: the cumulative sum at each rank is
    the same regardless."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if partial_spec:
        df = _apply_log_filters(df, partial_spec)
        if not isinstance(df, pd.DataFrame):
            df = pm4py.convert_to_dataframe(df)
    if df is None or len(df) == 0:
        return 0, ()
    ordered = df.sort_values(["case:concept:name", "time:timestamp"])
    variants = ordered.groupby("case:concept:name")["concept:name"].agg(tuple)
    vsizes = variants.value_counts()  # descending
    total_cases = int(vsizes.sum()) or 1
    variant_cum = tuple(
        round(c / total_cases * 100.0, 1)
        for c in vsizes.cumsum().tolist())
    return int(vsizes.size), variant_cum


@st.cache_data(show_spinner=False)
def _filtered_log_export(log_bytes: bytes, log_kind: str, csv_columns,
                         filter_spec: Tuple, _file_hash: str,
                         dropped_case_ids: Tuple[str, ...] = ()):
    """Serialize the (optionally filtered) event log as ``(xes_bytes,
    csv_bytes, n_cases, n_events)`` for download.

    Applies the same :func:`_apply_log_filters` transform used before mining,
    so the exported log is exactly the one the Model view mined from, and
    leaves out ``dropped_case_ids``: the cases the *Infrequent paths*
    controls dropped, which the model shown is not about. Cached on the log
    + filter + those ids, and built only when the user asks (XES
    serialization is not free on a large log)."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if filter_spec:
        df = _apply_log_filters(df, filter_spec)
        if not isinstance(df, pd.DataFrame):
            df = pm4py.convert_to_dataframe(df)
    df = _without_cases(df, dropped_case_ids)
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    with tempfile.TemporaryDirectory() as td:
        xes_path = Path(td) / "log.xes"
        pm4py.write_xes(df, str(xes_path), case_id_key="case:concept:name")
        xes_bytes = xes_path.read_bytes()
    n_cases = int(df["case:concept:name"].nunique())
    return xes_bytes, csv_bytes, n_cases, int(len(df))


@st.cache_data(show_spinner=False)
def _variant_log_export(synth_fingerprint: str, picks: Tuple[str, ...],
                        log_bytes: bytes, log_kind: str, csv_columns,
                        filter_spec: Tuple, _file_hash: str, _clustering):
    """The event log cut down to the cases in ``picks``, as
    ``(xes_bytes, csv_bytes, n_cases, n_events)``.

    Built from the SAME filtered log the scenarios were mined from, so the
    result re-mines into the model the user is looking at. Cached on the
    synthesis fingerprint plus the selection, and only when asked: XES
    serialization is not free on a large log.
    """
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    sub = pm4py_ucm.filter_log_by_variants(df, _clustering, picks)
    csv_bytes = sub.to_csv(index=False).encode("utf-8")
    with tempfile.TemporaryDirectory() as td:
        xes_path = Path(td) / "log.xes"
        pm4py.write_xes(sub, str(xes_path), case_id_key="case:concept:name")
        xes_bytes = xes_path.read_bytes()
    return (xes_bytes, csv_bytes,
            int(sub["case:concept:name"].nunique()), int(len(sub)))


# ---------------------------------------------------------------------------
# Dashboards (cached)
# ---------------------------------------------------------------------------

#: The fallback a log opens with when no suggestion can be computed for it
#: (see ``_dashboard_suggestions``, whose Overview normally seeds the first
#: dashboard). Deliberately log-agnostic: every metric here needs no
#: activity parameter, so it works on any log.
_DEFAULT_DASHBOARD_SPECS: List[Dict[str, Any]] = [
    {"id": "d-dur", "title": "Case duration", "metric": "duration",
     "agg": "avg", "viz": "kpi"},
    {"id": "d-med", "title": "median case duration", "metric": "duration",
     "agg": "median", "viz": "kpi"},
    {"id": "d-rework", "title": "Rework rate", "metric": "rework",
     "viz": "kpi"},
    {"id": "d-events", "title": "avg events per case",
     "metric": "eventCount", "agg": "avg", "viz": "kpi"},
    {"id": "d-wip", "title": "Work in progress over time", "metric": "wip",
     "agg": "avg", "viz": "bar"},
    # Weekday, not variant: a real log has hundreds of variants (164 on
    # ClaimsPaymentLog), and a starter widget should be legible on any
    # log rather than render a wall of two-pixel bars.
    {"id": "d-dur-weekday", "title": "avg duration by weekday",
     "metric": "duration", "agg": "avg", "viz": "bar",
     "segment": {"rows": "weekday"}},
]


@st.cache_data(show_spinner="Grouping cases into behavioural variants...")
def _behaviour_clustering(log_bytes: bytes, log_kind: str, csv_columns,
                          noise_threshold: float, filter_spec: Tuple,
                          _file_hash: str, prune_spec: Tuple = ()):
    """The concurrency-aware variant clustering, for the Dashboards view.

    The same call the Scenarios view makes — same cached tree, same shared
    replay table, default loop coarsening — so a behavioural variant ``v3``
    on a dashboard is the ``v3`` of the scenario reports. With the replay
    table already built for the Model view this is a regrouping of parses,
    not another replay.
    """
    log, tree = _model_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash, prune_spec,
    )
    parses = _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                          filter_spec, _file_hash, prune_spec=prune_spec)
    return _clustering_mod.cluster(log, tree, parses=parses)


@st.cache_data(show_spinner="Preparing dashboard data...")
def _fact_table(log_bytes: bytes, log_kind: str, csv_columns,
                log_name: str, filter_spec: Tuple, _file_hash: str,
                behaviour_noise: Optional[float] = None,
                prune_spec: Tuple = (), handover_fp: str = "",
                _handover=None, cost_columns: Tuple = (),
                currency: str = ""):
    """The per-case fact table the Dashboards view computes over.

    ``behaviour_noise`` is the miner's noise threshold when the cases'
    **behavioural variants** should ride along as a segment axis, else
    ``None`` (the replay was skipped for this log). It is the threshold and
    not the clustering itself because the variants are relative to the
    mined tree: the threshold, with the log and its filter, is what
    determines them, so it is what belongs in the cache key.

    ``_handover`` is the mined hand-over network (``None`` when the user has
    not asked for it), whose per-case figures become the table's hand-over
    columns (docs/handover_dashboard.md); ``handover_fp`` stands in for it
    in the cache key.

    Cached on the log + filter, not on any widget: the browser recomputes
    every widget itself, so this runs once per (log, filter) rather than once
    per interaction. The dashboard measures the same filtered log the Model
    view mines. Sub-second on the logs the app ships (see docs/dashboards.md).
    """
    from pm4py_ucm.algo.dashboards import build_fact_table

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    if prune_spec and prune_spec[2] and behaviour_noise is not None:
        # Pruning that drops cases: the dashboards measure the same cases
        # as the Model view. (A pruning in force implies the replay ran,
        # hence a noise threshold here.)
        df = _without_cases(df, _pruned_tree(
            log_bytes, log_kind, csv_columns, behaviour_noise, filter_spec,
            prune_spec, _file_hash)[2])
    behaviour = None
    if behaviour_noise is not None:
        try:
            behaviour = _behaviour_clustering(
                log_bytes, log_kind, csv_columns, behaviour_noise,
                filter_spec, _file_hash, prune_spec)
        except Exception:
            # The dashboard is still worth having without the extra axis.
            behaviour = None
    return build_fact_table(df, log_name=log_name, behaviour=behaviour,
                            handover=_handover,
                            cost_columns=list(cost_columns) or None,
                            currency=currency)


@st.cache_data(show_spinner=False)
def _dashboard_suggestions(log_bytes: bytes, log_kind: str, csv_columns,
                           log_name: str, filter_spec: Tuple,
                           _file_hash: str,
                           behaviour_noise: Optional[float] = None,
                           prune_spec: Tuple = (), handover_fp: str = "",
                           _handover=None, cost_columns: Tuple = (),
                           currency: str = "") -> str:
    """Dashboards proposed from the log itself, as JSON (``"[]"`` if none).

    Takes ``_fact_table``'s own arguments rather than the table, so the key
    determines the result by construction: the suggestions name this
    filtered log's activities and attributes, and one served for another
    filter would propose widgets over things that are no longer there.

    Best-effort: a log the proposer cannot profile still gets a dashboard
    (the fixed starter), so a failure here must not take the view down.
    """
    from pm4py_ucm.algo.dashboards import suggest_dashboards

    try:
        table = _fact_table(log_bytes, log_kind, csv_columns, log_name,
                            filter_spec, _file_hash, behaviour_noise,
                            prune_spec, handover_fp, _handover,
                            cost_columns, currency)
        return _json.dumps(suggest_dashboards(table))
    except Exception:
        return "[]"


def _heat_colour_words(node_metric, edge_metric) -> str:
    """"red = time", "brown = cost", "blue = counts" — the ramps the
    heat-map's metrics colour with (``classic.heat_kind``), each named
    once, in the order shown."""
    from pm4py_ucm.visualization.ucm.variants.classic import heat_kind
    words = {"time": "red = time", "cost": "brown = cost",
             "count": "blue = counts"}
    seen = []
    for m in (node_metric, edge_metric):
        if m:
            k = heat_kind(m)
            if k not in seen:
                seen.append(k)
    return ", ".join(words[k] for k in seen) or "blue = counts"


@st.cache_data(show_spinner=False)
def _dashboard_html_cached(_table, specs_json: str, name: str,
                           renders: Tuple[Tuple[str, str], ...],
                           storage_key: str, read_only: bool,
                           theme: str,
                           model_svg: Tuple[Tuple[str, str], ...],
                           family_report: str = "",
                           filter_spec: Tuple = (),
                           suggestions_json: str = "[]",
                           behaviour_noise: Optional[float] = None,
                           handover_svg: str = "") -> str:
    """The dashboard artifact.

    ``_table`` is underscore-prefixed so Streamlit does not try to hash a
    FactTable of numpy buffers, which means the remaining arguments have to
    determine it: whatever the key does not capture, the cache will happily
    serve from a run with different data.

    ``storage_key`` is the log's file hash, so it identifies the *file* — not
    the filtered log the fact table is actually built from. ``filter_spec`` is
    therefore part of the key too. It was not, and the omission was masked
    only because ``model_svg`` happens to vary with the data as well (through
    the mined structure and the performer colours); a key should not depend on
    another argument's incidental correlation to be sound.

    ``behaviour_noise`` is in the key for the same reason: the table's
    behavioural-variant axis depends on the miner's noise threshold (see
    ``_fact_table``), and nothing else here does.
    """
    from pm4py_ucm.algo.dashboards import dashboard_html
    import json as _json

    return dashboard_html(
        _table,
        specs=_json.loads(specs_json),
        name=name,
        renders=dict(renders),
        storage_key=storage_key,
        read_only=read_only,
        # The island is inside an iframe: it can read the OS preference
        # but not Streamlit's own theme setting, so it has to be told
        # which one is actually on screen around it.
        theme=theme,
        # Both notations as inline SVG, for the session report's model
        # section (which the browser cannot render itself).
        model_svg=dict(model_svg),
        # The mined family's statistics report (empty when none), embedded
        # in the session report as a Family section.
        family_report=family_report or None,
        # The hand-over network for a pinned widget ("" when not mined).
        handover_svg=handover_svg or None,
        # Dashboards the page offers behind its Suggest button.
        suggestions=_json.loads(suggestions_json),
    )


@st.cache_data(show_spinner="Detecting case attributes...")
def _detect_family_attributes(
    log_bytes: bytes, log_kind: str, csv_columns, filter_spec: Tuple,
    _file_hash: str,
) -> List[Dict[str, Any]]:
    """Case-constant attributes usable as partition axes, with the
    context a user needs to pick one (type, cardinality, missing %).
    Detected on the filtered log, so the axes match what the family mines."""
    from pm4py_ucm.algo.discovery.families import detect_case_attributes

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    specs, per_case_raw = detect_case_attributes(df)
    rows: List[Dict[str, Any]] = []
    for spec in specs.values():
        series = per_case_raw[spec.source_name]
        rows.append({
            "attribute": spec.source_name,
            "type": spec.type,
            "distinct": int(series.nunique(dropna=True)),
            "missing_pct": round(float(series.isna().mean()) * 100, 1),
        })
    rows.sort(key=lambda r: r["attribute"])
    return rows


@st.cache_data(show_spinner="Ranking attributes by discriminative power...")
def _partition_advisor(
    log_bytes: bytes, log_kind: str, csv_columns, filter_spec: Tuple,
    _file_hash: str,
) -> List[Dict[str, Any]]:
    """Rank case attributes by discriminative power (deterministic — no LLM;
    see docs/ai_insights.md §4.1b), best first, as flat rows for a table.
    Computed on the filtered log so the advice matches what the family mines."""
    from pm4py_ucm.algo.discovery.families import rank_partition_attributes

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    return [s.to_row() for s in rank_partition_attributes(df)]


@st.cache_data(show_spinner="Computing partition coverage...")
def _family_preview(
    log_bytes: bytes, log_kind: str, csv_columns,
    attrs: Tuple[str, ...], min_cases: int, max_values: int, bins: int,
    include_values,  # None or tuple of (attr, (label, ...)) pairs
    filter_spec: Tuple,
    _file_hash: str,
) -> Dict[str, Any]:
    """Partition only (no mining) — the coverage heatmap shown before
    the user commits to mining N models. Also returns the value axes
    so the UI can offer per-attribute value filters. Partitions the
    filtered log, so the coverage matches what the family mines."""
    from pm4py_ucm.algo.discovery.families import partition_log

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    part = partition_log(
        df, list(attrs),
        min_cases=min_cases,
        max_values_per_attribute=max_values,
        bins=bins,
        include_values=(
            {k: list(v) for k, v in include_values}
            if include_values else None
        ),
    )
    counts = part.grid_counts()
    row_labels = [v.label for v in part.attributes[0].values]
    if len(part.attributes) == 2:
        col_labels = [v.label for v in part.attributes[1].values]
        data = {
            col: [counts.get((r, col), 0) for r in row_labels]
            for col in col_labels
        }
        pivot = pd.DataFrame(
            data, index=pd.Index(
                row_labels, name=part.attributes[0].display_name,
            ),
        )
    else:
        pivot = pd.DataFrame(
            {"cases": [counts.get((r,), 0) for r in row_labels]},
            index=pd.Index(
                row_labels, name=part.attributes[0].display_name,
            ),
        )
    return {
        "pivot": pivot,
        "n_cells": len(part.cells),
        "n_skipped": len(part.skipped_cells),
        "total_cases": part.total_cases,
        "covered_cases": part.covered_cases,
        "dropped_cases": part.dropped_cases,
        "axes": {
            a.display_name: [v.label for v in a.values]
            for a in part.attributes
        },
    }


@st.cache_data(show_spinner=False)
def _mine_family(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    attrs: Tuple[str, ...],
    min_cases: int,
    max_values: int,
    bins: int,
    include_values,  # None or tuple of (attr, (label, ...)) pairs
    noise_threshold: float,
    decomposition_spec,
    resource_attribute: str,
    min_support: float,
    overlay_nodes: Tuple[str, ...],
    overlay_edges: Tuple[str, ...],
    _file_hash: str,
    filter_spec: Tuple = (),
    compute_traversal: bool = True,
    _status=None,
    _progress=None,
    prune_spec: Tuple = (),
    cost_columns: Tuple = (),
) -> Dict[str, Any]:
    """Mine the family and its comparative statistics.

    Only what the Family view *shows* is built here: the per-cell models
    (for the grid), the cells summary, and the statistics (for the Compare
    tab and the report — computed now because they need the full log, which
    is dropped afterwards to keep the cache small). The download-only
    assemblies — per-cell zip, combined .jucm, umbrella .jucm — are NOT
    built here; they are produced on demand by :func:`_family_zip_bytes`,
    :func:`_family_combined_jucm` and :func:`_family_umbrella` when the user
    asks for downloads, so mining a family just to browse the grid no longer
    pays for artifacts it may never use.

    The mined family object is returned too so the grid PNG and the
    assemblies can be (re-)rendered per notation WITHOUT re-mining —
    rendering style must never be part of this function's cache key
    (see :func:`_render_family_grid`). The umbrella's ``dedup`` is likewise
    NOT a parameter here: it only shapes the umbrella `.jucm`
    (:func:`_family_umbrella` keys on it), so toggling it neither re-mines
    nor invalidates this result.
    """
    def _phase(label: str) -> None:
        if _status is not None:
            _status.update(label=label)

    _phase("Loading event log...")
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)

    params: Dict[str, Any] = {}
    res_attrs = [a.strip() for a in resource_attribute.replace(",", " ").split()
                 if a.strip()]
    if not res_attrs:
        params["resource_attribute"] = False
    elif len(res_attrs) == 1:
        params["resource_attribute"] = res_attrs[0]
    else:
        params["resource_attribute"] = res_attrs
    if res_attrs:
        params["resource_parameters"] = {"min_support": float(min_support)}

    decomp_arg: Any = (
        "off" if decomposition_spec == "off" else dict(decomposition_spec)
    )

    _phase(f"Mining one model per cell ({' × '.join(attrs)})...")
    family = pm4py_ucm.discover_ucm_family(
        df, list(attrs),
        decomposition=decomp_arg,
        noise_threshold=float(noise_threshold),
        min_cases=int(min_cases),
        max_values_per_attribute=int(max_values),
        bins=int(bins),
        include_values=(
            {k: list(v) for k, v in include_values}
            if include_values else None
        ),
        parameters=params,
        progress_callback=_progress,
        prune=_prune_arg(prune_spec),
    )

    if overlay_nodes or overlay_edges:
        # Per-cell overlays from each cell's own sub-log — visible in
        # the grid rendering and the per-cell .jucm files. (The
        # combined/umbrella assemblies re-convert the trees and are
        # not annotated.)
        _phase("Computing performance overlays...")
        # Honour the same replay decision the Model view took. The parse
        # *table* cannot be shared — each cell mines its own tree from its
        # own sub-log, and a parse is specific to (tree, sequence) — but the
        # user's answer to "is a replay worth it on this log" applies to
        # every cell, and a family replays once per cell, so ignoring it
        # here would be the more expensive place to get it wrong.
        _cell_traversal = (compute_traversal
                           and _wants_traversal(overlay_nodes, overlay_edges))
        fam_cases = family.log_df["case:concept:name"].astype(str)
        for cell in family.cells:
            cell_df = family.log_df[
                fam_cases.isin(set(cell.case_ids))
            ]
            # Each cell has its OWN mined tree, so its traversal counts
            # come from replaying that cell's sub-log on that cell's
            # model — the same reason the other metrics are per-cell.
            cell_traversal = (
                pm4py_ucm.compute_traversal_stats(
                    cell.tree, cell_df,
                    # As the library's own assemblies do: reuse the
                    # pruning pass's alignments, and scale the budget to
                    # the cell.
                    repair_hints=(getattr(cell.prune, "repair_hints", None)
                                  or None),
                    max_repair_seconds="auto",
                    max_repair_seconds_per_sequence="auto")
                if _cell_traversal and cell.tree is not None else None
            )
            pm4py_ucm.annotate_performance(
                cell.ucm, cell_df,
                node_metrics=list(overlay_nodes),
                edge_metrics=list(overlay_edges),
                traversal=cell_traversal, tree=cell.tree,
                parameters={**_cost_params(cost_columns),
                            "resource_attribute": resource_attribute or False},
            )

    summary_rows = family.summary_rows()
    summary_df = pd.DataFrame(summary_rows[1:], columns=summary_rows[0])

    # Comparative statistics for the Compare tab and the HTML report —
    # MUST be computed here, while family.log_df still exists (the
    # FamilyStats object itself carries no DataFrames and stays small).
    _phase("Computing family statistics...")
    family_stats = pm4py_ucm.compute_family_stats(
        family, progress_callback=_progress,
        parameters=_cost_params(cost_columns),
    )

    # The statistics above were the last consumer of the full log for the
    # *display* path — drop it before this result is pickled into the cache
    # so the cached family stays small (grid rendering only needs the
    # cells). The download-only assemblies re-attach the log on demand from
    # the separately-cached ``_load_log_df`` (see :func:`_family_umbrella`).
    family.log_df = None

    return {
        "family": family,
        "stats": family_stats,
        "prune": (_family_prune_summary(family, prune_spec)
                  if prune_spec else None),
        "summary_df": summary_df,
        "n_cells": len(family.cells),
        "n_skipped": len(family.skipped_cells),
        "total_cases": family.total_cases,
        "covered_cases": family.covered_cases,
    }


def _family_prune_summary(family, prune_spec: Tuple) -> Dict[str, Any]:
    """:func:`_prune_summary` over a family's cells (a split model's
    values): each cell was pruned from its own cases."""
    results = [c.prune for c in family.cells if c.prune is not None]
    total = sum(c.n_cases + c.pruned_cases for c in family.cells)
    return _prune_summary(prune_spec, results, total, family.pruned_cases,
                          cells=len(family.cells))


def _attach_family_log(family, log_df) -> None:
    """Re-attach the event log to a cached family for an assembly, minus
    the cases its pruning dropped (they are in no cell any more)."""
    family.log_df = _without_cases(log_df, family.pruned_case_ids)


@st.cache_data(show_spinner=False)
def _family_zip_bytes(mine_fingerprint: str, _family) -> bytes:
    """Per-cell models as a ``.zip`` — download-only, built on request.

    Needs only the mined cells (no event log), so it works straight off the
    cached family. Cached on ``mine_fingerprint`` alone; ``_family`` is the
    unhashable payload (same convention as :func:`_render_family_grid`)."""
    with tempfile.TemporaryDirectory() as td:
        zip_path = Path(td) / "family.zip"
        pm4py_ucm.write_ucm_family(_family, str(zip_path))
        return zip_path.read_bytes()


@st.cache_data(show_spinner=False)
def _family_combined_jucm(
    mine_fingerprint: str, _family, _log_df,
    _overlay_nodes, _overlay_edges,
) -> bytes:
    """Combined multi-map ``.jucm`` — download-only, built on request.

    The assembly binds performers, so it needs the event log; that was
    dropped after mining to keep the cache small, so it is re-attached here
    from the separately-cached ``_load_log_df`` and detached again, leaving
    the shared family object as it was found."""
    from pm4py_ucm.objects.ucm.exporter.variants.jucm import (
        serialize_to_string,
    )
    _attach_family_log(_family, _log_df)
    try:
        combined = pm4py_ucm.assemble_ucm_family(
            _family, mode="combined",
            node_metrics=list(_overlay_nodes),
            edge_metrics=list(_overlay_edges),
        )
    finally:
        _family.log_df = None
    return serialize_to_string(combined).encode("utf-8")


@st.cache_data(show_spinner=False)
def _family_umbrella(
    mine_fingerprint: str, _family, _log_df, dedup: bool,
    _overlay_nodes, _overlay_edges,
) -> Tuple[bytes, int, int]:
    """Umbrella (dynamic-stub) ``.jucm`` plus its variation-point / plug-in
    counts — download-only, built on request.

    Like :func:`_family_combined_jucm`, the assembly binds performers, so
    the log is re-attached from ``_load_log_df`` and detached again. Returns
    ``(jucm_bytes, n_variation_points, n_plugins)`` — the counts describe the
    umbrella and are shown alongside its download. ``dedup`` shapes the merge
    and is part of the cache key (``mine_fingerprint`` already encodes it, but
    it is passed explicitly so this stays correct even if that changes)."""
    from pm4py_ucm.objects.ucm.exporter.variants.jucm import (
        serialize_to_string,
    )
    _attach_family_log(_family, _log_df)
    try:
        umbrella = pm4py_ucm.assemble_ucm_family(
            _family, mode="umbrella", dedup=bool(dedup),
            node_metrics=list(_overlay_nodes),
            edge_metrics=list(_overlay_edges),
        )
    finally:
        _family.log_df = None
    dynamic_stubs = [
        n for n in umbrella.maps[0].nodes
        if isinstance(n, pm4py_ucm.UCM.Stub) and n.dynamic
    ]
    n_variation_points = len(dynamic_stubs)
    n_plugins = sum(len(s.bindings) for s in dynamic_stubs)
    return (serialize_to_string(umbrella).encode("utf-8"),
            n_variation_points, n_plugins)


#: Widest inline preview embedded in the page. The full-resolution
#: grid (which can be tens of thousands of pixels wide at export
#: quality) goes to the download button only — base64-embedding it
#: would make the browser tab unusable.
_GRID_PREVIEW_MAX_W = 2200


@st.cache_data(show_spinner=False)
def _render_family_grid(
    mine_fingerprint: str,
    style: str,
    _family,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
) -> Tuple[Optional[bytes], Optional[bytes], Optional[str]]:
    """Render the family grid PNG for one notation.

    Cached on ``(mine_fingerprint, style, heat-map settings)`` — ``_family``
    (the already-mined models) is deliberately excluded from the key via
    the underscore prefix. Switching UCM ↔ BPMN therefore re-renders
    but never re-mines. Returns ``(full_png, preview_png, None)`` or
    ``(None, None, error_text)``; the preview is capped at
    :data:`_GRID_PREVIEW_MAX_W` px wide (may be the same bytes as the
    full render when already narrow). The heat-map arguments colour/thicken
    each cell by the chosen metric at the chosen scale (see
    :func:`_heat_classic_kwargs`)."""
    try:
        with tempfile.TemporaryDirectory() as td:
            png_path = Path(td) / "grid.png"
            pm4py_ucm.save_vis_ucm_family(
                _family, str(png_path), style=style,
                parameters=_heat_classic_kwargs(
                    _family, heatmap, node_metric, edge_metric, heat_scope),
            )
            full = png_path.read_bytes()
            with _PILImage.open(io.BytesIO(full)) as im:
                if im.width > _GRID_PREVIEW_MAX_W:
                    f = _GRID_PREVIEW_MAX_W / im.width
                    preview_im = im.convert("RGB").resize(
                        (_GRID_PREVIEW_MAX_W, max(1, int(im.height * f))),
                        _PILImage.LANCZOS,
                    )
                    buf = io.BytesIO()
                    preview_im.save(buf, format="PNG")
                    preview = buf.getvalue()
                else:
                    preview = full
            return full, preview, None
    except Exception as exc:  # pragma: no cover - depends on env
        return None, None, f"{type(exc).__name__}: {exc}"


@st.cache_data(show_spinner=False)
def _build_family_report(
    mine_fingerprint: str,
    style: str,
    _family,
    _stats,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
    currency: str = "",
) -> Tuple[Optional[bytes], Optional[str]]:
    """Build the self-contained interactive HTML report (embedded
    per-cell images in the given notation). Cached on
    ``(mine_fingerprint, style, heat-map settings, currency)`` — same convention as
    :func:`_render_family_grid`: switching notation re-renders images
    but never re-mines. The embedded model images carry the heat-map when it
    is on, so the report matches the on-screen views. Returns
    ``(html_bytes, None)`` or ``(None, error_text)``."""
    from pm4py_ucm.algo.discovery.families.report import family_report_html
    try:
        try:
            html = family_report_html(
                _family, stats=_stats, style=style,
                heat=_heat_svg_kwargs(
                    _family, heatmap, node_metric, edge_metric, heat_scope),
                currency=currency,
            )
        except TypeError as _te:
            # An older pm4py_ucm.report without the `heat` kwarg — most often a
            # stale imported-module cache when the library was upgraded in place
            # while the Streamlit process kept running (a full restart / Cloud
            # reboot picks up the new report.py, adding the heat-map to the
            # report images). Degrade to a heat-less report rather than failing
            # the whole download.
            if "heat" not in str(_te):
                raise
            html = family_report_html(_family, stats=_stats, style=style,
                                      currency=currency)
        return html.encode("utf-8"), None
    except Exception as exc:  # pragma: no cover - depends on env
        return None, f"{type(exc).__name__}: {exc}"


@st.cache_data(show_spinner=False)
def _render_family_cell(
    mine_fingerprint: str,
    style: str,
    cell_index: int,
    _family,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
) -> Optional[bytes]:
    """One cell's model as a PNG for the Compare tab (cached per
    (mining run, notation, cell, heat-map settings); ``None`` when rendering
    is unavailable). The heat-map arguments match the on-screen SVG so the
    PNG download / fallback agrees with it."""
    from pm4py_ucm.visualization.ucm.family_grid import _render_cell_png
    try:
        with tempfile.TemporaryDirectory() as td:
            params = {"style": style, "dpi": 192}
            params.update(_heat_classic_kwargs(
                _family, heatmap, node_metric, edge_metric, heat_scope))
            path = _render_cell_png(
                _family.cells[cell_index].ucm, td, cell_index, params,
            )
            return Path(path).read_bytes()
    except Exception:  # pragma: no cover - depends on env
        return None


def _family_heat_spans(family, heatmap, node_metric, edge_metric, heat_scope):
    """Resolve a family render's heat-map scale → ``(node_span, edge_span,
    heatmap_global)``.

    ``"family"`` computes one shared min/max over **every** cell (via
    :func:`classic.heat_span`), so a colour means the same thing in every
    member and they are visually comparable; ``"global"`` gives each cell its
    own whole-model scale; ``"local"`` (or heat-map off) leaves both spans
    ``None`` for the default per-map scale."""
    if not heatmap:
        return None, None, False
    if heat_scope == "family":
        from pm4py_ucm.visualization.ucm.variants import classic as _classic
        ns, es = _classic.heat_span(
            [c.ucm for c in getattr(family, "cells", [])],
            node_metric, edge_metric)
        return ns, es, False
    if heat_scope == "global":
        return None, None, True
    return None, None, False


def _heat_classic_kwargs(family, heatmap, node_metric, edge_metric, heat_scope):
    """``classic.apply``-style heat parameters (``heatmap_node`` / ``_edge`` /
    ``_global`` + a family-wide ``node_span`` / ``edge_span``) for the PNG grid
    and Compare-cell PNG paths, which render through ``classic.apply`` via a
    ``parameters`` dict. Empty when the heat-map is off."""
    if not heatmap:
        return {}
    ns, es, hglobal = _family_heat_spans(
        family, heatmap, node_metric, edge_metric, heat_scope)
    hn = (node_metric, node_metric.endswith("_time")) if node_metric else None
    he = (edge_metric, edge_metric.endswith("_time")) if edge_metric else None
    return {"heatmap_node": hn, "heatmap_edge": he, "heatmap_global": hglobal,
            "node_span": ns, "edge_span": es}


def _heat_svg_kwargs(family, heatmap, node_metric, edge_metric, heat_scope):
    """``model_to_svg``-style heat kwargs for the report's per-cell images."""
    if not heatmap:
        return {}
    ns, es, hglobal = _family_heat_spans(
        family, heatmap, node_metric, edge_metric, heat_scope)
    return {"heatmap": True, "node_metric": node_metric,
            "edge_metric": edge_metric, "heatmap_global": hglobal,
            "node_span": ns, "edge_span": es}


def _view_heat_args():
    """The heat-map render kwargs (``heatmap`` / ``node_metric`` /
    ``edge_metric`` / ``heat_scope``) from the current sidebar overlay state,
    for the Family and Compare render helpers. Reads the sidebar globals
    defensively so it is safe before they are assigned."""
    g = globals()
    nodes = g.get("overlay_nodes") or ()
    edges = g.get("overlay_edges") or ()
    return dict(
        heatmap=bool(g.get("overlay_heatmap")),
        node_metric=nodes[0] if nodes else None,
        edge_metric=edges[0] if edges else None,
        heat_scope=g.get("overlay_heat_scope", "local"),
    )


def _model_heat_kwargs():
    """Heat-map kwargs for a *single-model* SVG render (``model_to_svg`` via
    :func:`_render_svg_cached`), from the sidebar overlay state. Shared by the
    Model view and the Dashboards pinned-model widget so a pinned model renders
    with the same heat-map as the Model view (the perf sub-lines already ride in
    the ``.jucm`` metadata; this carries the render-time colour/thickness).
    Reads the sidebar globals defensively."""
    g = globals()
    nodes = g.get("overlay_nodes") or ()
    edges = g.get("overlay_edges") or ()
    return dict(
        heatmap=bool(g.get("overlay_heatmap")),
        node_metric=nodes[0] if nodes else None,
        edge_metric=edges[0] if edges else None,
        heatmap_global=bool(g.get("overlay_heatmap_global")),
    )


def _heat_note(node_metric, edge_metric, scope):
    """A short caption describing the active heat-map (empty when it drives
    nothing). Shared by the Family and Compare views."""
    if not (node_metric or edge_metric):
        return ""
    bits = []
    if node_metric:
        bits.append(f"activities by **{node_metric}**")
    if edge_metric:
        bits.append(f"edges by **{edge_metric}**")
    scale = {"global": "whole-model scale", "family": "family-wide scale",
             "local": "per-map scale"}.get(scope, "per-map scale")
    return (" Heat-map on: " + " and ".join(bits) + f" ({scale}; "
            + _heat_colour_words(node_metric, edge_metric)
            + ", darker/thicker = higher).")


@st.cache_data(show_spinner=False)
def _render_family_cell_svg(
    mine_fingerprint: str,
    style: str,
    cell_index: int,
    _family,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
    currency: str = "",
) -> Optional[str]:
    """One cell's model as a navigable inline SVG for the Compare tab.

    Cached on ``(mining run, notation, cell, heat-map settings)`` — ``_family``
    excluded from the key (underscore), same convention as
    :func:`_render_family_cell`. A decomposed cell keeps its stub links
    inside itself. The heat-map arguments colour/thicken by the chosen metric;
    ``heat_scope`` picks the scale (``"family"`` shares one range across all
    cells so the two compared members are comparable). ``None`` when rendering
    is unavailable."""
    try:
        node_span, edge_span, hglobal = _family_heat_spans(
            _family, heatmap, node_metric, edge_metric, heat_scope)
        return _svgmod.model_to_svg(
            _family.cells[cell_index].ucm, style,
            heatmap=heatmap, node_metric=node_metric, edge_metric=edge_metric,
            heatmap_global=hglobal, node_span=node_span, edge_span=edge_span,
            currency=currency)
    except Exception:  # pragma: no cover - depends on env
        return None


@st.cache_data(show_spinner=False)
def _render_family_grid_svg(
    mine_fingerprint: str,
    style: str,
    _family,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
    _progress=None,
) -> Tuple[Optional[str], Optional[str]]:
    """The whole family as one navigable 2-D vector SVG — the same matrix
    the PNG grid composites (rows × columns, headers, captions), but as
    vectors: it zooms, pans and downloads crisply and its text stays
    selectable.

    Each member is rendered with a per-cell id prefix, so a decomposed
    member's stub links only ever resolve within that member — no
    cross-family jumps. Cached on ``(mine_fingerprint, style)`` like
    :func:`_render_family_grid`. Returns ``(svg_str, None)`` or
    ``(None, error_text)``."""
    try:
        from pm4py_ucm.visualization.ucm.family_grid import render_svg
        if not getattr(_family, "cells", None):
            return None, "no cells to render"
        node_span, edge_span, hglobal = _family_heat_spans(
            _family, heatmap, node_metric, edge_metric, heat_scope)
        return render_svg(
            _family, style, heatmap=heatmap, node_metric=node_metric,
            edge_metric=edge_metric, heatmap_global=hglobal,
            node_span=node_span, edge_span=edge_span,
            progress_callback=_progress), None
    except Exception as exc:  # pragma: no cover - depends on env
        return None, f"{type(exc).__name__}: {exc}"


def _heat_styler(df, formats=None):
    """Column-wise sequential heatmap for ``st.dataframe`` without a
    matplotlib dependency (same blue ramp as the HTML report). Falls
    back to the plain frame when pandas Styler is unavailable.

    Every colored cell sets an explicit text color chosen by the
    background's relative luminance — the app may run in Streamlit's
    dark theme, where the default (white) text is unreadable on the
    light end of the ramp."""
    lo_rgb, hi_rgb = (247, 251, 255), (33, 102, 172)

    def color_column(col):
        vals = pd.to_numeric(col, errors="coerce")
        lo, hi = vals.min(), vals.max()
        out = []
        for v in vals:
            if pd.isna(v) or pd.isna(lo) or pd.isna(hi) or hi <= lo:
                out.append("")
                continue
            t = (v - lo) / (hi - lo)
            rgb = tuple(
                round(a + (b - a) * t) for a, b in zip(lo_rgb, hi_rgb)
            )
            lum = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2])
            fg = "white" if lum < 140 else "#1a2733"
            out.append(f"background-color: rgb{rgb}; color: {fg};")
        return out

    try:
        styler = df.style.apply(color_column, axis=0)
        if formats:
            styler = styler.format(formats, na_rep="—")
        return styler
    except Exception:  # pragma: no cover - Styler needs jinja2
        return df


def _open_image_in_tab_button(png_b64: str, label: str = "Open image "
                              "in new tab ⧉", height: int = 46) -> None:
    """A button-styled link that opens an embedded PNG in its own
    browser tab at full resolution — much easier to zoom and pan
    complex models than the inline preview. A ``data:`` URI cannot be
    a top-level tab, so the embedded JS converts the base64 to a Blob
    URL **at render time** and sets it as a plain anchor ``href``
    with ``target="_blank"`` — ordinary link navigation, so no popup
    blocker is involved (unlike ``window.open``). Runs inside the
    ``st.iframe`` sandbox, which allows popups escaping to a new tab.

    The component also installs — once per page, in the PARENT page's
    own JS realm so it survives component reloads — a delegated
    double-click listener: any ``<img data-opentab="1">`` on the page
    opens in a new tab the same way. The handler reads the image's
    *current* ``src`` at click time, so re-rendered models never open
    stale; a delegated document-level listener survives Streamlit
    re-rendering the ``st.markdown`` image element on every rerun."""
    _embed_html(
        f"""
<a id="ot" target="_blank" rel="noopener"
  style="font-family: 'Source Sans Pro', sans-serif; font-size: 0.9rem;
  display: block; box-sizing: border-box; text-align: center;
  text-decoration: none; padding: 0.45rem 0.9rem; border-radius: 0.5rem;
  border: 1px solid rgba(49, 51, 63, 0.2); background: white;
  color: rgb(49, 51, 63); cursor: pointer; width: 100%;"
  onmouseover="this.style.borderColor='#ff4b4b';this.style.color='#ff4b4b'"
  onmouseout="this.style.borderColor='rgba(49,51,63,.2)';this.style.color='rgb(49,51,63)'"
>{label}</a>
<script>
(() => {{
  const bin = atob("{png_b64}");
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  document.getElementById("ot").href =
    URL.createObjectURL(new Blob([bytes], {{type: "image/png"}}));

  // Double-click-to-open on marked images of the parent page. The
  // listener is injected as a <script> element so it runs in the
  // parent realm (functions from a reloaded component iframe can die
  // with it); the window flag keeps it single-instance.
  try {{
    const P = window.parent;
    if (P && P.document && !P.__pm4pyImgDblclick) {{
      P.__pm4pyImgDblclick = true;
      const s = P.document.createElement("script");
      s.textContent = "document.addEventListener('dblclick'," +
        "function(e){{var t=e.target;" +
        "if(!(t&&t.tagName==='IMG'&&t.getAttribute('data-opentab')==='1'))return;" +
        "var parts=t.src.split(',');if(parts.length<2)return;" +
        "var bin=atob(parts[1]);var b=new Uint8Array(bin.length);" +
        "for(var i=0;i<bin.length;i++)b[i]=bin.charCodeAt(i);" +
        "window.open(URL.createObjectURL(" +
        "new Blob([b],{{type:'image/png'}})),'_blank');}},true);";
      P.document.body.appendChild(s);
    }}
  }} catch (err) {{ /* cross-origin embedding: button still works */ }}
}})();
</script>""",
        height=height,
    )


#: The inline SVG viewer. Plain template (``__HEIGHT__`` / ``__SVG_B64__``
#: replaced at call time) rather than an f-string, so the CSS/JS braces need
#: no doubling. The diagram is sized in real pixels and the stage scrolls
#: (``overflow: auto``): the scrollbars therefore reflect the diagram's
#: actual size and grow / shrink as the diagram is zoomed — a plain CSS
#: ``transform: scale`` would leave the scrollbars stuck at the unzoomed
#: size. Ctrl/Cmd + wheel (which is also what a trackpad pinch sends) zooms
#: toward the cursor, as do the − / + / Fit buttons; dragging pans, and a
#: stub click scrolls to its plug-in.
#:
#: A PLAIN wheel must never be swallowed: it scrolls the stage and, at the
#: stage's end, goes on to the Streamlit page. The viewer is routinely as
#: tall as the window (the height slider goes to 1600 px), so a viewer that
#: swallows the plain wheel — as this one did up to 0.9.2, zooming on every
#: notch — leaves no wheel route to the rest of the diagram or to the
#: download row under it. Hence no ``preventDefault`` on a plain wheel the
#: stage can take, no ``overscroll-behavior: contain``, and ``touch-action:
#: pan-x pan-y`` rather than ``none`` so a finger can still scroll the page
#: through the viewer.
#:
#: Leaving the hand-off to the browser's own scroll chaining is not enough
#: (0.9.3–0.9.5): Chrome latches a wheel gesture to the scroller it starts
#: on, and once the stage reaches its end the rest of that gesture is
#: dropped, not chained — with the diagram a few pixels taller than the
#: stage, every gesture over it died at once and the page seemed stuck
#: (the built-in Chromium of the desktop app chains; desktop Chrome 158
#: does not). So the listener keeps the gesture's own running target for
#: the stage (Chrome scrolls smoothly, so ``scrollTop`` lags the ticks
#: already queued) and, for the part the stage cannot take, cancels the
#: event and scrolls the nearest scrollable ancestor of the iframe itself
#: — Streamlit's main section. ``tests/test_svg_viewer_scroll.py`` pins
#: all of it.
_SVG_VIEWER_TEMPLATE = r"""
<style>
  /* The host iframe (st.iframe) hardcodes scrolling — suppress the root's
     own scrollbars so ONLY #stage's inner ones show, never a useless outer
     pair. box-sizing keeps the 1px border inside width:100% so the stage
     never spills past the iframe and forces those outer bars. */
  html, body { margin: 0; height: 100%; overflow: hidden; }
  #wrap { position: relative; width: 100%; height: __HEIGHT__px; }
  #stage {
    position: relative; box-sizing: border-box;
    width: 100%; height: 100%; overflow: auto;
    border: 1px solid #e2dfd8; border-radius: 8px; background: #fff;
    cursor: grab; touch-action: pan-x pan-y;
  }
  /* Zoom controls: outside #stage so they do not scroll with the diagram;
     inset from the right so they clear the vertical scrollbar. */
  #tools { position: absolute; top: 8px; right: 26px; z-index: 30;
    display: flex; gap: 4px; opacity: .55; transition: opacity .15s; }
  #wrap:hover #tools { opacity: 1; }
  #tools button { font: 600 13px/1 Arial, sans-serif; color: #4a453d;
    min-width: 28px; height: 26px; padding: 0 7px; cursor: pointer;
    background: #fff; border: 1px solid #cfc9bf; border-radius: 6px; }
  #tools button:hover { background: #f4f1ea; }
  #canvas { position: relative; width: max-content; }
  #canvas svg { display: block; user-select: none; max-width: none; }
  /* The hover box: the SVG's <title> text drawn by the viewer (the name
     in bold, a line's category in bold italic) instead of the browser's
     plain native tooltip. */
  #pm-tip { position: absolute; z-index: 40; display: none;
    pointer-events: none; max-width: 440px; padding: 6px 9px;
    background: #fffdf8; color: #1f1b16; border: 1px solid #cfc9bf;
    border-radius: 6px; box-shadow: 0 4px 14px rgba(0,0,0,.18);
    font: 11.5px/1.45 Arial, sans-serif; white-space: pre-wrap; }
  #pm-tip b.pm-name { font-size: 12.5px; }
  #pm-tip i.pm-cat { font-weight: 700; }
  /* Dynamic-stub picker: a plug-in chooser shown at the click. */
  .pm-menu { position: absolute; z-index: 20; min-width: 180px;
    max-width: 320px; background: #fff; border: 1px solid #cfc9bf;
    border-radius: 8px; box-shadow: 0 6px 20px rgba(0,0,0,.18);
    overflow: hidden; font-family: Arial, sans-serif; }
  .pm-menu-head { padding: 6px 10px; font-size: 11px; font-weight: 700;
    color: #6b6459; background: #f4f1ea; border-bottom: 1px solid #e2dfd8;
    text-transform: uppercase; letter-spacing: .03em; }
  .pm-menu-item { padding: 7px 10px; cursor: pointer;
    border-bottom: 1px solid #f0ede6; }
  .pm-menu-item:last-child { border-bottom: none; }
  .pm-menu-item:hover { background: #f7f4ee; }
  .pm-menu-label { font-size: 13px; color: #202020; font-weight: 600; }
  .pm-menu-cond { font-size: 11px; color: #8a8478; margin-top: 2px;
    font-family: ui-monospace, Menlo, Consolas, monospace;
    white-space: pre-wrap; word-break: break-word; }
</style>
<div id="wrap">
  <div id="stage"><div id="canvas"></div></div>
  <div id="tools">
    <button id="zout" title="Zoom out (or Ctrl + wheel)">&minus;</button>
    <button id="zin" title="Zoom in (or Ctrl + wheel)">+</button>
    <button id="zfit" title="Fit the width">Fit</button>
  </div>
</div>
<script>
(() => {
  const stage = document.getElementById("stage");
  const canvas = document.getElementById("canvas");
  // Decode as UTF-8 so accented map names survive.
  const bytes = Uint8Array.from(atob("__SVG_B64__"), c => c.charCodeAt(0));
  canvas.innerHTML = new TextDecoder("utf-8").decode(bytes);
  const svg = canvas.querySelector("svg");
  if (!svg) return;
  // Natural size from the viewBox; drop the fixed pt width/height so the px
  // sizes set below drive the render and the scroll area.
  const vb = svg.viewBox && svg.viewBox.baseVal;
  const natW = (vb && vb.width) || parseFloat(svg.getAttribute("width")) || 100;
  const natH = (vb && vb.height) || parseFloat(svg.getAttribute("height")) || 100;
  const aspect = natW / natH;
  svg.removeAttribute("width"); svg.removeAttribute("height");
  let zoom = 1;                               // 1 == fit the width
  const MIN = 0.2, MAX = 12;
  const fitW = () => stage.clientWidth - 2;   // minus the 1px borders
  const applyZoom = () => {
    const w = fitW() * zoom;
    svg.style.width = w + "px";
    svg.style.height = (w / aspect) + "px";
  };
  const clampZoom = (z) => Math.min(MAX, Math.max(MIN, z));
  applyZoom();
  // A tall diagram grows a vertical scrollbar, which narrows clientWidth;
  // re-fit once so the width still fits and no phantom horizontal bar shows.
  setTimeout(() => { const w = fitW() * zoom;
    if (Math.abs(parseFloat(svg.style.width) - w) > 1) applyZoom(); }, 0);

  let menuEl = null;
  const closeMenu = () => { if (menuEl) { menuEl.remove(); menuEl = null; } };
  // Scroll a panel's top (near) to the top of the viewport.
  const panTo = (href) => {
    const t = svg.querySelector(href); if (!t) return;
    const tr = t.getBoundingClientRect(), sr = stage.getBoundingClientRect();
    stage.scrollTop += (tr.top - sr.top) - 10;
    stage.scrollLeft += (tr.left - sr.left) - 10;
  };
  // A dynamic stub links to a hidden <g id="pm-stub-menu-…"> carrying one
  // <g class="pm-binding" data-target/label/cond> per plug-in. Show them as
  // a picker at the click; choosing one scrolls to that plug-in's panel. The
  // menu lives in #canvas and is placed in content coordinates, so it scrolls
  // with the diagram.
  const showMenu = (menuHref, cx, cy) => {
    closeMenu();
    const menu = svg.querySelector(menuHref);
    if (!menu) return;
    const rows = menu.querySelectorAll(".pm-binding");
    if (!rows.length) return;
    const el = document.createElement("div");
    el.className = "pm-menu";
    const sr = stage.getBoundingClientRect();
    el.style.left = Math.max(4, cx - sr.left + stage.scrollLeft) + "px";
    el.style.top = Math.max(4, cy - sr.top + stage.scrollTop) + "px";
    const head = document.createElement("div");
    head.className = "pm-menu-head";
    const stub = menu.getAttribute("data-stub") || "";
    head.textContent = "Go to plug-in" + (stub ? ": " + stub : "");
    el.appendChild(head);
    rows.forEach((r) => {
      const item = document.createElement("div");
      item.className = "pm-menu-item";
      const lab = document.createElement("div");
      lab.className = "pm-menu-label";
      lab.textContent = r.getAttribute("data-label") || "plug-in";
      item.appendChild(lab);
      const cond = r.getAttribute("data-cond");
      if (cond) {
        const c = document.createElement("div");
        c.className = "pm-menu-cond";
        c.textContent = "[" + cond + "]";
        item.appendChild(c);
      }
      item.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const t = r.getAttribute("data-target");
        closeMenu();
        if (t) panTo(t);
      });
      el.appendChild(item);
    });
    canvas.appendChild(el);
    menuEl = el;
  };
  // Zoom about a point (cx, cy, in the stage's own viewport): resize the
  // diagram, then adjust the scroll offset so that point stays put.
  const zoomAt = (factor, cx, cy) => {
    closeMenu();
    const ox = cx + stage.scrollLeft, oy = cy + stage.scrollTop;
    const old = zoom;
    zoom = clampZoom(zoom * factor);
    applyZoom();
    const f = zoom / old;
    stage.scrollLeft = ox * f - cx;
    stage.scrollTop = oy * f - cy;
  };
  // Ctrl/Cmd + wheel (and a trackpad pinch, which arrives as ctrl+wheel)
  // zooms toward the cursor. A plain wheel scrolls the stage, and what the
  // stage cannot take is handed to the page by hand — see the template's
  // comment for why the browser's own chaining cannot be relied on.
  const pageScroller = () => {
    // The nearest scrollable ancestor of this iframe, in the parent
    // document (same-origin: st.iframe uses srcdoc). Null when none, or
    // when the parent is out of reach.
    try {
      let el = window.frameElement;
      while (el && (el = el.parentElement)) {
        const cs = el.ownerDocument.defaultView.getComputedStyle(el);
        if (/(auto|scroll)/.test(cs.overflowY)
            && el.scrollHeight > el.clientHeight) return el;
      }
    } catch (_) { /* cross-origin: nothing to forward to */ }
    return null;
  };
  // The gesture's running target for the stage: ticks arrive faster than
  // the smooth scroll moves scrollTop, so the live value under-reports
  // what is already queued. A pause longer than the browser's own gesture
  // latch resets it to the real position.
  let wheelTarget = 0, wheelAt = -1e9;
  stage.addEventListener("wheel", (e) => {
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      const r = stage.getBoundingClientRect();
      zoomAt(e.deltaY < 0 ? 1.1 : 1 / 1.1,
             e.clientX - r.left, e.clientY - r.top);
      return;
    }
    let dy = e.deltaY;
    if (!dy) return;
    if (e.deltaMode === 1) dy *= 16;
    else if (e.deltaMode === 2) dy *= stage.clientHeight;
    if (e.timeStamp - wheelAt > 300) wheelTarget = stage.scrollTop;
    wheelAt = e.timeStamp;
    const max = stage.scrollHeight - stage.clientHeight;
    const next = Math.min(max, Math.max(0, wheelTarget + dy));
    const taken = next - wheelTarget, rest = dy - taken;
    wheelTarget = next;
    if (Math.abs(rest) < 1) return;        // the stage takes it all
    const page = pageScroller();
    if (!page) return;                     // nothing to hand it to
    e.preventDefault();
    if (taken) stage.scrollTop = next;
    page.scrollBy(0, rest);
  }, { passive: false });
  // The buttons zoom about the centre of what is showing.
  const zoomCentre = (factor) =>
    zoomAt(factor, stage.clientWidth / 2, stage.clientHeight / 2);
  document.getElementById("zin").addEventListener(
    "click", () => zoomCentre(1.25));
  document.getElementById("zout").addEventListener(
    "click", () => zoomCentre(1 / 1.25));
  document.getElementById("zfit").addEventListener("click", () => {
    closeMenu(); zoom = 1; applyZoom();
    stage.scrollLeft = 0; stage.scrollTop = 0;
  });
  // Hover text, styled: every <title> graphviz left in the SVG becomes a
  // data attribute on its element and a box the viewer draws itself —
  // first line (the name) bold, a line's "category:" bold italic — so a
  // reader gets more than the browser's plain tooltip. The downloaded
  // SVG keeps the <title>s; this only touches the viewer's copy.
  const tip = document.createElement("div");
  tip.id = "pm-tip";
  wrap.appendChild(tip);
  const escHtml = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
  svg.querySelectorAll("title").forEach((t) => {
    const host = t.parentElement;
    if (host && t.textContent.trim()) host.dataset.pmTip = t.textContent;
    t.remove();
  });
  const tipHtml = (text) => {
    const lines = text.split("\n");
    if (lines.length === 1) return escHtml(lines[0]);
    return lines.map((l, i) => {
      if (i === 0) return '<b class="pm-name">' + escHtml(l) + "</b>";
      const m = /^([^:]{1,40}):\s(.*)$/.exec(l);
      return m ? '<i class="pm-cat">' + escHtml(m[1]) + ":</i> " + escHtml(m[2])
               : escHtml(l);
    }).join("\n");
  };
  let tipHost = null;
  stage.addEventListener("mousemove", (e) => {
    const host = e.target.closest ? e.target.closest("[data-pm-tip]") : null;
    if (!host) { tip.style.display = "none"; tipHost = null; return; }
    if (host !== tipHost) { tip.innerHTML = tipHtml(host.dataset.pmTip); tipHost = host; }
    const r = wrap.getBoundingClientRect();
    tip.style.display = "block";
    let x = e.clientX - r.left + 14, y = e.clientY - r.top + 16;
    if (x + tip.offsetWidth > r.width - 8) x = Math.max(4, e.clientX - r.left - tip.offsetWidth - 10);
    if (y + tip.offsetHeight > r.height - 8) y = Math.max(4, e.clientY - r.top - tip.offsetHeight - 10);
    tip.style.left = x + "px"; tip.style.top = y + "px";
  });
  stage.addEventListener("mouseleave", () => { tip.style.display = "none"; tipHost = null; });
  // Drag pans by scrolling — so the native scrollbars and the drag agree.
  // Mouse / pen only: a finger pans natively (touch-action: pan-x pan-y),
  // which also lets it scroll the page past the viewer.
  let drag = false, px = 0, py = 0, moved = 0;
  stage.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "touch") return;
    if (e.target.closest && e.target.closest(".pm-menu")) return;
    closeMenu();
    drag = true; moved = 0; px = e.clientX; py = e.clientY;
    stage.setPointerCapture(e.pointerId); stage.style.cursor = "grabbing";
  });
  stage.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - px, dy = e.clientY - py;
    moved += Math.abs(dx) + Math.abs(dy);
    stage.scrollLeft -= dx; stage.scrollTop -= dy;
    px = e.clientX; py = e.clientY;
  });
  const stop = () => { drag = false; stage.style.cursor = "grab"; };
  stage.addEventListener("pointerup", stop);
  stage.addEventListener("pointerleave", stop);
  stage.addEventListener("pointercancel", stop);
  // Click a stub / sub-process to navigate. graphviz emits an SVG anchor; a
  // static stub links #pm-map-N (scroll to that panel), a dynamic stub links
  // #pm-stub-menu-N (open the plug-in picker). Suppressed after a drag so
  // panning never triggers a jump. Drag-start calls setPointerCapture(stage),
  // which retargets the click to #stage — so resolve the node by coordinates.
  stage.addEventListener("click", (e) => {
    if (moved > 6) return;
    const hit = document.elementFromPoint(e.clientX, e.clientY) || e.target;
    if (hit && hit.closest && hit.closest(".pm-menu")) return;
    const a = hit && hit.closest ? hit.closest("a") : null;
    if (!a) return;
    const href = a.getAttribute("xlink:href") || a.getAttribute("href") || "";
    if (href.startsWith("#pm-stub-menu-")) {
      e.preventDefault();
      showMenu(href, e.clientX, e.clientY);
    } else if (href.startsWith("#pm-map-")) {
      e.preventDefault();
      panTo(href);
    }
  });
  window.addEventListener("resize", applyZoom);
})();
</script>"""


def _svg_viewer(svg: str, *, height: int = 620, key: str = "svgview",
                resizable: bool = True) -> None:
    """Show an SVG model inline with scrollbars, zoom and drag-to-pan.

    SVG is the on-screen default: it stays crisp at any zoom and its text
    is selectable. It is embedded through ``st.iframe`` (Streamlit's
    markdown sanitiser strips raw ``<svg>``) and carried base64-encoded so
    nothing in the diagram — a stray ``</script>`` in a label, a non-ASCII
    map name — can break the surrounding HTML. The SVG fits the width on
    load; Ctrl/Cmd + wheel or the − / + / Fit buttons zoom, dragging pans,
    and the stage scrolls, so the scrollbars track the zoomed diagram's real
    size. A plain wheel scrolls the stage and then the page (see
    :data:`_SVG_VIEWER_TEMPLATE` for why it must).

    ``resizable`` adds a slim height control so the viewer window can be made
    taller or shorter. The chosen height persists (keyed on ``key``) so it
    survives the reruns a plain drag-resize of the ``st.iframe`` would lose —
    Streamlit re-applies the iframe's fixed height on every rerun.
    """
    if resizable:
        height = st.slider(
            "Diagram height (px)", min_value=320, max_value=1600,
            value=height, step=40, key=f"{key}_height",
            help="Resize the diagram window vertically. The choice sticks "
                 "for this view.")
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    _embed_html(
        _SVG_VIEWER_TEMPLATE
        .replace("__HEIGHT__", str(height))
        .replace("__SVG_B64__", b64),
        height=height + 6,
    )


class _ProgressUI:
    """A ``progress_callback(stage, done, total)`` that shows a fraction and
    a remaining-time estimate in an ``st.status`` container's label.

    The long pipeline loops (case replay, per-cell family mining, umbrella
    replay, family statistics) accept this callback and fire it with known
    totals, so the label reads ``stage — done/total · about … left`` rather
    than a bare spinner. Repaints are throttled to ~3/second — every update
    is a websocket message, and unthrottled per-item updates would slow down
    the very work being measured.

    It updates the status *label* rather than drawing a ``st.progress`` bar
    on purpose: these callbacks fire inside ``@st.cache_data`` miners
    (``_mine`` / ``_synthesize`` / ``_mine_family``), and creating a child
    element on the caller's ``st.status`` block is recorded for cache replay
    and then fails on a cache hit (``CacheReplayClosureError`` — the external
    block no longer exists). ``status.update(label=…)`` mutates the status
    itself and replays safely, the same way ``_phase`` does. Pass instances
    in under a leading-underscore parameter so they stay out of the cache
    keys (same convention as ``_status``)."""

    def __init__(self, container) -> None:
        self._container = container
        self._stage: Optional[str] = None
        self._t0 = 0.0
        self._last_paint = 0.0

    def __call__(self, stage: str, done: int, total: int) -> None:
        import time as _time
        now = _time.time()
        if stage != self._stage:
            self._stage, self._t0 = stage, now
            self._last_paint = 0.0
        if done < total and now - self._last_paint < 0.35:
            return
        self._last_paint = now
        pct = int(round(100 * (done / total))) if total else 100
        text = f"{stage} — {done:,}/{total:,} ({pct}%)"
        if 0 < done < total:
            elapsed = now - self._t0
            remaining = elapsed * (total - done) / done
            text += f" · about {_fmt_duration_s(remaining)} left"
        # Update the status LABEL (replay-safe); do NOT create a child
        # element on the caller's st.status block — see the class docstring.
        self._container.update(label=text)


def _fmt_cost_v(value, currency: str = "") -> str:
    """A cost figure for Streamlit tables: two decimals, separators, the
    currency label after it; an em dash for a missing value."""
    from pm4py_ucm.algo.cost import format_cost
    if value is None or pd.isna(value):
        return "—"
    return format_cost(float(value), currency)


def _fmt_duration_s(seconds) -> str:
    """Humanized duration for Streamlit tables (mirrors the report)."""
    if seconds is None or pd.isna(seconds):
        return "—"
    s = abs(float(seconds))
    sign = "-" if seconds < 0 else ""
    if s < 60:
        return f"{sign}{s:.0f}s"
    if s < 3600:
        return f"{sign}{s / 60:.1f}m"
    if s < 86400:
        return f"{sign}{s / 3600:.1f}h"
    days = s / 86400
    if days >= 500:
        return f"{sign}{days / 365.25:.1f}y"
    return f"{sign}{days:.0f}d" if days >= 100 else f"{sign}{days:.1f}d"


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

# The rail is this app's primary navigation, not an optional settings
# drawer — it must never open collapsed, whatever the viewport.
st.set_page_config(
    page_title="PM4Py-UCM",
    page_icon=str(_LOGO_PATH) if _LOGO_PATH.is_file() else None,
    layout="wide", initial_sidebar_state="expanded",
)

# Which theme Streamlit is actually rendering. Asking Streamlit beats
# reading the OS preference: the app can be set to dark on a light
# machine (or pinned in config.toml), and then the OS is the wrong
# answer. Guarded because st.context.theme is young API surface — a
# missing attribute must not take the app down, and light is what the
# design specifies.
def _active_theme() -> str:
    try:
        t = getattr(st.context, "theme", None)
        if t is not None and getattr(t, "type", None) in ("light", "dark"):
            return t.type
    except Exception:
        pass
    return "light"


_theme = _active_theme()
_dark = _theme == "dark"

# The workspace shell's paper/garnet surface, applied to Streamlit's own
# chrome. Only tokens and spacing — no structural overrides, which are
# what break on a Streamlit upgrade. The rail is the real sidebar; the
# view list below is the rail's VIEWS section.
#
# The tokens FOLLOW the active theme rather than forcing the light ones.
# Forcing them is not a cosmetic slip: Streamlit keeps its near-white
# text in dark mode, so a hard-coded paper background renders white text
# on white — 1.01:1, invisible. Every surface set here has to move with
# the theme that owns the text on top of it.
_TOKENS_LIGHT = """
        --pm-paper:#faf9f7; --pm-rail:#f1efeb; --pm-border:#e2dfd8;
        --pm-ink:#1c1b1a; --pm-muted:#8a857c; --pm-faint:#a09b91;
        --pm-garnet:#8f001a; --pm-garnet-hover:#6e0014;
        --pm-card:#ffffff; --pm-chip-bg:#f3e6e8; --pm-chip-fg:#8f001a;
        --pm-chip-n-bg:#efece7; --pm-chip-n-fg:#57534b;
        --pm-hover:#e9e6e0;
"""
# Garnet lifts to #ff6b81 on dark for the same reason it does in the
# island: #8f001a on a dark surface is 1.6:1.
_TOKENS_DARK = """
        --pm-paper:#14161b; --pm-rail:#1b1e24; --pm-border:#333842;
        --pm-ink:#f0eee9; --pm-muted:#a5a099; --pm-faint:#837e77;
        --pm-garnet:#ff6b81; --pm-garnet-hover:#ff8a9c;
        --pm-card:#1f232b; --pm-chip-bg:#3a1f26; --pm-chip-fg:#ff8095;
        --pm-chip-n-bg:#2a2f39; --pm-chip-n-fg:#c9c4bb;
        --pm-hover:#2a2f39;
"""

st.markdown(
    """
    <style>
      :root {"""
    + (_TOKENS_DARK if _dark else _TOKENS_LIGHT)
    + """
      }
      .stApp { background: var(--pm-paper); }
      section[data-testid="stSidebar"] {
        background: var(--pm-rail);
        border-right: 1px solid var(--pm-border);
      }
      /* The rail's buttons (Rename activities…, Advanced decomposition,
         Split by attribute…) read like its expander headers: icon and
         text on the left, not centred. */
      section[data-testid="stSidebar"] .stButton > button {
        justify-content: flex-start;
        text-align: left;
      }
      section[data-testid="stSidebar"] h1,
      section[data-testid="stSidebar"] h2,
      section[data-testid="stSidebar"] h3 {
        font-family: Georgia, "Times New Roman", serif;
        font-size: 14px !important; font-weight: 600;
      }
      .pm-brand {
        font-family: Georgia, "Times New Roman", serif;
        font-weight: 700; font-size: 14px; color: var(--pm-ink);
      }
      .pm-brand a { color: inherit; text-decoration: none; }
      .pm-brand a:hover { text-decoration: underline; }
      .pm-brand span {
        font-family: ui-monospace, Menlo, Consolas, monospace;
        font-size: 10px; color: var(--pm-muted); margin-left: 6px;
      }
      .pm-brand span a { color: var(--pm-muted); }
      .pm-byline {
        font-size: 10.5px; color: var(--pm-muted); margin: 3px 0 2px;
        text-align: center;
      }
      .pm-byline a { color: var(--pm-muted); text-decoration: none; }
      .pm-byline a:hover {
        text-decoration: underline; color: var(--pm-ink);
      }
      /* Log card — the rail's persistent "what am I looking at". */
      .pm-log {
        background:var(--pm-card); border:1px solid var(--pm-border);
        border-radius:8px; padding:11px 12px; margin:8px 0 14px;
      }
      .pm-log__name { font-weight:600; font-size:12px; color:var(--pm-ink);
        word-break:break-all; }
      .pm-log__meta { font-family: ui-monospace, Menlo, Consolas, monospace;
        font-size:10.5px; color:var(--pm-muted); margin-top:2px; }
      .pm-log__chips { margin-top:6px; display:flex; gap:4px; flex-wrap:wrap; }
      .pm-log__chip {
        font-family: ui-monospace, Menlo, Consolas, monospace;
        font-size:9.5px; border-radius:12px; padding:1px 7px;
        background:var(--pm-chip-bg); color:var(--pm-chip-fg);
      }
      .pm-log__chip--n {
        background:var(--pm-chip-n-bg); color:var(--pm-chip-n-fg);
      }
      .pm-viewhead {
        font-family: Georgia, "Times New Roman", serif;
        font-weight:600; font-size:14px; color:var(--pm-ink);
        border-bottom:1px solid var(--pm-border);
        padding-bottom:8px; margin-bottom:12px;
      }
      /* The rail's view list: radio rendered as the design's rows. */
      section[data-testid="stSidebar"] div[role="radiogroup"] > label {
        border-radius:7px; padding:3px 8px; margin-bottom:1px;
      }
      section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        background:var(--pm-hover);
      }
      section[data-testid="stSidebar"] div[role="radiogroup"] input:checked
        + div { font-weight:600; }
      div[data-testid="stSidebarUserContent"] { padding-top: 10px; }
      /* Reclaim the dead band at the top of the main area: the brand and
         identity live in the rail, so there is no main-area title and
         Streamlit's default top padding leaves a big gap below the header.
         Lift the content to sit just under the (fixed, 60px) header —
         which is left intact so its menu / Deploy / sidebar toggle stay
         reachable. */
      [data-testid="stMainBlockContainer"], .block-container {
        padding-top: 4rem !important;
      }
      /* The dashboards bridge is an invisible transport (a zero-height
         component), but Streamlit still lays out its element container and the
         vertical-block gap around it, leaving a dead strip at the top of every
         view. Collapse the container entirely — a display:none iframe still
         loads, runs its script, and exchanges postMessages, so the bridge keeps
         working while taking no space. */
      [data-testid="stElementContainer"]:has(
        iframe[src*="ucm_dashboards_bridge"]) { display: none !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

# Show the ACTUAL running package version (not the latest GitHub
# release): the deployment imports the checkout's ``pm4py_ucm``, so this
# reflects exactly what is executing — and surfaces immediately if the
# environment ever serves a stale build. Links to that version's release
# notes (the version constant is bumped in the release commit, so the
# ``v<version>`` tag exists for any published version).
_version = getattr(pm4py_ucm, "__version__", "unknown")
_version_text = (
    f"Running [pm4py-ucm {_version}]"
    "(https://github.com/ProcessMining-uOttawa/pm4py-ucm/releases/tag/"
    f"v{_version})"
)

# Project save/share/resume (web/sessions/, on sys.path for the app). Guarded
# so a packaging hiccup disables Save/Load rather than breaking the app.
try:
    import sessions as _sessions
    _SESSIONS_OK = True
except Exception:  # pragma: no cover
    _sessions = None
    _SESSIONS_OK = False

# The dashboards bridge (web/dashboards_bridge/): a bidirectional component that
# reads the Dashboards island's localStorage back to Python (to fold into a
# saved project) and writes a restored registry back on resume. Guarded on its
# own — if it fails to load, Save/Load still works, just without dashboards.
try:
    from dashboards_bridge import sync_dashboards as _sync_dashboards
    _BRIDGE_OK = _SESSIONS_OK
except Exception:  # pragma: no cover
    _sync_dashboards = None
    _BRIDGE_OK = False


def _accept_log_bytes(name: str, payload: bytes) -> None:
    new_hash = hashlib.sha256(payload).hexdigest()[:16]
    if new_hash == st.session_state.get("log_hash"):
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
            if new_hash == st.session_state.get("log_hash"):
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
            if new_hash == st.session_state.get("log_hash"):
                return
    if kind is not None:
        pass
    elif _table_kind_of(name):
        kind = _table_kind_of(name)
    elif name_lower.endswith(".zip"):
        kind = "zip"
    else:
        kind = "xes"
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
    st.session_state.pop("family_fp", None)
    st.session_state.pop("family_result", None)
    # The applied activity-rename map is keyed by the previous log's activity
    # names; drop it so a new log starts un-renamed.
    st.session_state.pop("rename_map_applied", None)
    # Likewise the two one-click reductions: they name case ids and activity
    # names of the previous log, so they mean nothing on the next one.
    st.session_state.pop("_variant_cap", None)
    st.session_state.pop("_activity_cap", None)
    # ... and the split names one of its attributes.
    st.session_state.pop("cfg_split_attr", None)
    st.session_state.pop("_keep::cfg_split_attr", None)
    # The cost columns are re-detected on the new log (unless a project
    # restore sets them, which happens after this).
    st.session_state.pop("cfg_cost_cols", None)
    if kind in _TABLE_KINDS:
        for k, _, _ in _CSV_AUTOPICK:
            st.session_state.pop(k, None)
        st.session_state.pop("csv_dayfirst", None)
        st.session_state.pop("csv_sheet", None)


# ---- Resume a saved project (see docs/sessions.md) -------------------------
# Restoring a widget has two channels, to avoid Streamlit's "default value but
# also set via Session State API" warning:
#   * widgets that pass NO value=/default= (selectbox/radio index, key-only
#     multiselects, the variant sliders) — seed the widget's key directly;
#   * widgets that DO pass value=/default= — seed a restore slot
#     (``_project_restore``) that the widget reads via ``_rv`` as its default,
#     so its own key is never API-set.

def _rv(key, default):
    """The restored default for a widget from a loaded project (else
    ``default``). Consumed once (popped) the first time the widget renders, so
    a later re-render — e.g. re-enabling the filter — starts from the real
    default rather than re-restoring the loaded value."""
    return st.session_state.get("_project_restore", {}).pop(key, default)


def _seed_choice(key, options, default):
    """Give a keyed selectbox/radio its default *through session_state*, so the
    widget itself passes no ``index=``.

    Streamlit warns — "created with a default value but also had its value set
    via the Session State API" — when a widget both receives a default and has
    its key written by the app. A restored project writes exactly those keys,
    so every choice widget the restore path seeds has to take its default this
    way instead. The warning is only a warning (session_state wins, so the
    restore does apply), but it is emitted on every load and it marks a real
    ambiguity about which value is in force.

    Also clamps: a value that is no longer among ``options`` falls back to
    ``default``. Without that a project saved when an option existed — a
    metric the current log does not offer, a strategy whose dependency is now
    missing — would make Streamlit raise on load rather than degrade.
    """
    if st.session_state.get(key) not in options:
        st.session_state[key] = default


def _sticky(key, factory, options=None):
    """Make a **main-area** widget's value survive leaving and returning to its
    view.

    Streamlit discards the ``session_state`` of any keyed widget that is *not
    rendered* on a run, so a config widget in the Family or Compare view (which
    only renders while that view is open) resets to its default every time you
    navigate away and back. Sidebar widgets are immune because they render on
    every run; these are not.

    The fix is to mirror the value into a ``_keep::`` key we own (a plain
    ``session_state`` entry is never garbage-collected). Call this **before** the
    widget — which must then pass **no** ``value=``/``index=``/``default=`` (it
    reads the seeded key instead, so there is no "set via Session State API"
    clash) — and :func:`_sticky_save` **after**.

    ``factory`` supplies the value on the very first render only (so a project
    restore's :func:`_rv` is consumed exactly once); ``options``, when given,
    clamps a restored value to what the current log actually offers.
    """
    ss = st.session_state
    keep = f"_keep::{key}"
    if key not in ss:
        ss[key] = ss[keep] if keep in ss else factory()
    if options is not None:
        cur = ss[key]
        if isinstance(cur, (list, tuple)):
            valid = [x for x in cur if x in options]
            ss[key] = valid if valid else list(factory() or [])
        elif cur not in options:
            ss[key] = factory()
    return ss[key]


def _sticky_save(key):
    """Remember a sticky widget's current value (see :func:`_sticky`)."""
    ss = st.session_state
    if key in ss:
        ss[f"_keep::{key}"] = ss[key]


def _sticky_get(key, default):
    """Read a sticky main-area widget's value from *any* view.

    When the widget's owning view isn't rendered this run, Streamlit has
    dropped its ``session_state`` key — but the ``_keep::`` mirror survives
    (see :func:`_sticky`). Prefer that mirror so a save/gather done from
    another view (e.g. the sidebar while the Model view is open) still sees
    the Family view's real values rather than the widget defaults."""
    ss = st.session_state
    # The widget's own key is the live value whenever it exists: Streamlit
    # keeps it while the widget renders, and a click updates it BEFORE the
    # rerun, so a gather in the sidebar (which runs earlier in the script
    # than the Model view's _sticky_save) reads what the user just set, not
    # the previous run's mirror: a settings file saved right after ticking
    # the hand-over heat-map used to say it was off.
    if key in ss:
        return ss[key]
    keep = f"_keep::{key}"
    if keep in ss:
        return ss[keep]
    return default


def _sticky_seed(key, value):
    """Seed a sticky main-area widget from a project restore so the value
    survives until (and through) the first render of its view — even one that
    isn't the active view on load. Writes the durable ``_keep::`` mirror that
    :func:`_sticky` reads on first render; the raw widget key would be garbage
    collected before the view is ever opened."""
    st.session_state[f"_keep::{key}"] = value


def _apply_filter_spec_to_state(fspec, fh, pr):
    """Reverse-map a saved ``filter_spec`` onto the filter widgets. ``pr`` is
    the restore slot for the value=/default= widgets."""
    ss = st.session_state
    spec = {k: v for k, v in (tuple(pair) for pair in (fspec or []))}
    if "rename_map" in spec:
        ss["rename_map_applied"] = {
            str(a): str(b) for a, b in (tuple(p) for p in spec["rename_map"])}
    if any(k in spec for k in ("activity_ranks", "exclude_activities",
                               "variant_ranks", "variant_cap", "activity_cap",
                               "time_from", "time_to", "duration_pct",
                               "attr_expr")):
        pr["log_filter_on"] = True
    if "activity_cap" in spec:
        # Like ``variant_cap``: a plain session entry, not a widget value.
        ss["_activity_cap"] = tuple(str(a) for a in spec["activity_cap"])
    if "variant_cap" in spec:
        # A one-click variant reduction: a plain session entry, not a widget
        # value — the sidebar merges it back into the spec each run. Coerced
        # to tuples because a project round-trips through JSON as lists.
        _lo, _hi, _base = spec["variant_cap"]
        ss["_variant_cap"] = (int(_lo), int(_hi), _as_hashable(_base))
    if "activity_ranks" in spec:
        _lo, _hi = spec["activity_ranks"]
        pr[f"flt_arank::{fh}"] = (int(_lo), int(_hi))
    if "exclude_activities" in spec:
        pr[f"flt_excl::{fh}"] = list(spec["exclude_activities"])
    if spec.get("attr_expr"):
        pr[f"flt_attrexpr::{fh}"] = str(spec["attr_expr"])
    if "duration_pct" in spec:
        _lo, _hi = spec["duration_pct"]
        pr[f"flt_cyc::{fh}"] = (int(_lo), int(_hi))
    if "time_from" in spec or "time_to" in spec:
        _lo, _hi = spec.get("time_from"), spec.get("time_to")
        if _lo and _hi:
            pr[f"flt_date::{fh}"] = (
                date.fromisoformat(_lo[:10]), date.fromisoformat(_hi[:10]))
        _mode = spec.get("time_mode", "traces_intersecting")
        ss[f"flt_tmode::{fh}"] = (
            "fully inside" if _mode == "traces_contained" else "intersecting")
    if "variant_ranks" in spec:
        # The variant widget's key embeds a fingerprint of the OTHER filters
        # (rename + activity + date); rebuild it here with the SAME types the
        # app uses so the fingerprint — hence the key — matches exactly. This
        # slider takes no value=, so seed its key directly.
        partial = {}
        if "rename_map" in spec:
            partial["rename_map"] = tuple(
                (str(a), str(b))
                for a, b in (tuple(p) for p in spec["rename_map"]))
        if "activity_ranks" in spec:
            partial["activity_ranks"] = (int(spec["activity_ranks"][0]),
                                         int(spec["activity_ranks"][1]))
        if "exclude_activities" in spec:
            partial["exclude_activities"] = tuple(spec["exclude_activities"])
        if spec.get("attr_expr"):
            partial["attr_expr"] = str(spec["attr_expr"])
        if "duration_pct" in spec:
            partial["duration_pct"] = (int(spec["duration_pct"][0]),
                                       int(spec["duration_pct"][1]))
        for tk in ("time_from", "time_to", "time_mode"):
            if tk in spec:
                partial[tk] = spec[tk]
        _vsig = _arg_fingerprint(tuple(sorted(partial.items())))
        _lo, _hi = spec["variant_ranks"]
        ss[f"flt_vrank::{fh}::{_vsig}"] = (int(_lo), int(_hi))


def _apply_project_config(cfg, fh, csv_columns=None):
    """Seed session_state from a project's config. Returns human notes about
    anything only partially applied."""
    ss = st.session_state
    pr = {}          # restore slot for value=/default= widgets (see _rv)
    notes = []
    # noise / min_support render before the log gate, so they've already been
    # drawn (key set) by the time a project loads — the restore slot can't
    # override an existing key, so set these keys directly (their widgets pass
    # no value=, so this is warning-free).
    if "noise_threshold" in cfg:
        ss["cfg_noise"] = float(cfg["noise_threshold"])
    if "min_support" in cfg:
        ss["cfg_min_support"] = float(cfg["min_support"])
    # Same reason: the Infrequent paths controls sit in the sidebar above
    # the log gate. A project saved before they existed leaves them off.
    # The section is a toggle: open (and on) exactly when the project has a
    # threshold. Its three settings are rendered only while it is open, so
    # each is written both to its widget key (in case it is open now) and
    # to the durable mirror _sticky reads when it opens later.
    _pr_share = int(round(max(0.0, min(
        0.5, float(cfg.get("prune_min_share") or 0))) * 100))
    _pr_cases = max(0, int(cfg.get("prune_min_cases") or 0))
    _pr_drop = bool(cfg.get("prune_drop_cases"))
    for _pk, _pv in (("cfg_prune_share", _pr_share),
                     ("cfg_prune_cases", _pr_cases),
                     ("cfg_prune_drop", _pr_drop)):
        ss[_pk] = _pv
        _sticky_seed(_pk, _pv)
    ss["cfg_prune_on"] = bool(_pr_share or _pr_cases)
    # The hand-over section: the mined flag is keyed by the log, the two
    # picture settings are sticky main-area widgets (seeded through their
    # mirrors, since the Model view may not be the one rendering now).
    if cfg.get("handover_mined"):
        ss[_handover_flag(fh)] = True
    if "handover_colour" in cfg:
        _sticky_seed("ho_colour", str(cfg["handover_colour"] or "count"))
    elif cfg.get("handover_heatmap"):
        # A project saved by the boolean heat-map switch this replaced.
        _sticky_seed("ho_colour", "delay")
    if "handover_min_count" in cfg:
        _sticky_seed("ho_min", max(1, int(cfg["handover_min_count"] or 1)))
    # The cost columns: a sidebar multiselect, clamped to the log's columns
    # when it renders; None (an older project) leaves the detection to run.
    if cfg.get("cost_columns") is not None:
        ss["cfg_cost_cols"] = [str(c) for c in cfg["cost_columns"]]
        ss[f"cost_cols_seeded::{fh}"] = True
    if "currency" in cfg:
        ss["cfg_currency"] = str(cfg["currency"] or "")
    if "notation" in cfg:
        ss["cfg_notation"] = "BPMN" if cfg["notation"] == "bpmn" else "UCM"
    if "decomposition" in cfg:
        from pm4py_ucm.objects.ucm.conversion.decomposition import AUTO_DIM
        _dec = cfg["decomposition"]
        if _dec == "off" or not _dec:
            ss["applied_decomp"] = "off"
            ss["cfg_decomp_preset"] = "off"
        else:
            _dd = {str(k): v for k, v in (tuple(p) for p in _dec)}
            ss["applied_decomp"] = tuple(sorted(_dd.items()))
            # Boundary-rule toggles (fixed keys, shared across modes).
            for _bk in ("on_root_sequence", "on_parallel",
                        "on_alternative", "on_loop"):
                if _bk in _dd:
                    ss[f"decomp_{_bk}"] = bool(_dd[_bk])
            # Map the stored dimensions back to the dropdown choice; anything
            # that isn't auto or an exact pre-set is the Custom entry, whose
            # fields are seeded (via the restore slot) with the saved values.
            _mx = _dd.get("max_leaves_per_map")
            _mn = _dd.get("min_leaves_to_decompose")
            _br = _dd.get("balance_ratio", 0.2)
            if _mx == AUTO_DIM or _mn == AUTO_DIM:
                ss["cfg_decomp_preset"] = "auto"
            elif (_mx, _mn, _br) == (8, 4, 0.2):
                ss["cfg_decomp_preset"] = "Pre-set: Max=8/Min=4"
            elif (_mx, _mn, _br) == (6, 3, 0.2):
                ss["cfg_decomp_preset"] = "Pre-set: Max=6/Min=3"
            else:
                ss["cfg_decomp_preset"] = "Custom"
                if isinstance(_mx, int):
                    pr["decomp_custom_mx"] = int(_mx)
                if isinstance(_mn, int):
                    pr["decomp_custom_mn"] = int(_mn)
                try:
                    pr["decomp_custom_br"] = float(_br)
                except (TypeError, ValueError):
                    pass
    if "resource_attribute" in cfg:
        _ra = cfg["resource_attribute"]
        if _ra in ("org:role", "org:resource"):
            ss["cfg_resource_choice"] = _ra
        elif _ra == "":
            ss["cfg_resource_choice"] = "(none)"
        else:
            ss["cfg_resource_choice"] = "Other..."
            pr["cfg_resource_custom"] = _ra
    # Seed both the staged multiselect and the applied value (the metrics go
    # through an Apply button now), so a resumed project's overlay takes effect
    # immediately instead of showing as an unapplied change.
    if "overlay_nodes" in cfg:
        ss[f"overlay_nodes::{fh}"] = list(cfg["overlay_nodes"])
        ss[f"overlay_nodes_applied::{fh}"] = list(cfg["overlay_nodes"])
    if "overlay_edges" in cfg:
        ss[f"overlay_edges::{fh}"] = list(cfg["overlay_edges"])
        ss[f"overlay_edges_applied::{fh}"] = list(cfg["overlay_edges"])
    # Replay opt-out. Seeded directly like the heat-map checkbox below; the
    # metric picks above are restored as PICKED, so a project saved with the
    # replay off comes back with both the user's metrics and their opt-out.
    if "overlay_replay" in cfg:
        ss[f"overlay_replay::{fh}"] = bool(cfg["overlay_replay"])
    # Heat-map on/off + scale (the checkbox / radio carry no value=/index that
    # clashes with a pre-set key, so seed them directly, warning-free).
    if "overlay_heatmap" in cfg:
        ss[f"overlay_heatmap::{fh}"] = bool(cfg["overlay_heatmap"])
    # Scale radio. Prefer the current scope key; migrate the old boolean
    # overlay_heatmap_global from projects written before the 3-way scale.
    _scope = cfg.get("overlay_heatmap_scope")
    if _scope is None and "overlay_heatmap_global" in cfg:
        _scope = "global" if cfg["overlay_heatmap_global"] else "local"
    if _scope is not None:
        ss[f"overlay_heat_scope::{fh}"] = {
            "global": "Per family member (across its maps)",
            "family": "Global (across family members)",
        }.get(_scope, "Local (per map)")
    _cols = csv_columns or cfg.get("csv_columns")
    if _cols:
        ss["applied_csv_columns"] = tuple(_cols)
        ss["csv_seeded_for_hash"] = f"{fh}:{_csv_sheet(_cols)}"
        # The eighth (worksheet) is optional too: absent means the first.
        if _csv_sheet(_cols):
            ss["csv_sheet"] = _csv_sheet(_cols)
        # Seed the mapping widgets to match, so the panel does not open on
        # "unapplied changes" against the auto-picked defaults. The sixth
        # element (day-first) is optional: older projects saved five.
        for (key, _, with_none), val in zip(_CSV_AUTOPICK, list(_cols)[:5]):
            ss[key] = val if val else (_NONE_OPT if with_none else val)
        ss["csv_dayfirst"] = bool(_cols[5]) if len(_cols) > 5 else False
        # The seventh (start timestamp) is optional too: absent means none.
        ss["csv_start"] = _csv_start_col(_cols) or _NONE_OPT
    _apply_filter_spec_to_state(cfg.get("filter_spec", []), fh, pr)
    if "scenario_strategy" in cfg:
        ss["cond_strategy"] = cfg["scenario_strategy"]
    if "scenario_group_name" in cfg:
        pr["cfg_group_name"] = cfg["scenario_group_name"]
    if "scenario_max_loop_iterations" in cfg:
        pr["cfg_scn_max_loop"] = int(cfg["scenario_max_loop_iterations"])
    if "scenario_decision_tree_max_depth" in cfg:
        pr["cfg_scn_dt_depth"] = int(cfg["scenario_decision_tree_max_depth"])
    # Simulation highlight. The section lives at the bottom of the Scenarios
    # view, which is usually not the active view on load, so its widget keys
    # would be garbage collected before they were ever rendered — seed the
    # durable sticky mirror (_sticky_seed), like the Family attributes above.
    # The mode is an identifier; anything else in the file is ignored rather
    # than fed to the radio, whose options are identifiers too.
    if cfg.get("simulation_mode") in _SIM_MODES:
        _sticky_seed("sim_mode", cfg["simulation_mode"])
    if cfg.get("simulation_scenarios"):
        _sticky_seed("sim_cov_picks", list(cfg["simulation_scenarios"]))
    # A/B are scenario names; the widgets clamp an unknown one to their default
    # once the synthesis has run, so a re-mine that drops a scenario degrades
    # to the default pair instead of erroring.
    if cfg.get("simulation_a"):
        _sticky_seed("sim_a", cfg["simulation_a"])
    if cfg.get("simulation_b"):
        _sticky_seed("sim_b", cfg["simulation_b"])
    _fa = cfg.get("family_attrs") or []
    if _fa:
        # The Family view's attribute selectboxes are main-area widgets, so
        # seeding their raw keys here would be garbage collected before the
        # view is ever opened (the active view on load is often Dashboards).
        # Seed the durable sticky mirror instead so First/Second attribute
        # restore correctly — and stash cfg_family_attrs so an immediate
        # re-save (before the Family view is opened) round-trips them too.
        _sticky_seed("family_attr1", _fa[0])
        _sticky_seed("family_attr2", _fa[1] if len(_fa) > 1 else _NONE_OPT)
        ss["cfg_family_attrs"] = list(_fa)
        # Unlike the Model/Dashboards views (which recompute on render), the
        # Family view mines only on a button click, so a resumed project would
        # otherwise show its restored attributes but no mined family — and
        # Compare, which reads the mined family, would stay empty. Flag a
        # one-shot auto-mine so opening the Family tab reproduces the family
        # (and therefore Compare) the way the other views already reproduce.
        ss["_family_auto_mine"] = True
    # Min/max/bins are sticky main-area widgets too: seed the durable mirror
    # (not the restore slot, which is only consumed when the Family view first
    # renders) so an immediate re-save from another view keeps the real values
    # rather than falling back to the widget defaults.
    if "split_attribute" in cfg:
        _sticky_seed("cfg_split_attr", cfg["split_attribute"] or _NONE_OPT)
        st.session_state.pop("cfg_split_attr", None)
    if "family_min_cases" in cfg:
        _sticky_seed("cfg_family_min_cases", int(cfg["family_min_cases"]))
    if "family_max_values" in cfg:
        _sticky_seed("cfg_family_max_values", int(cfg["family_max_values"]))
    if "family_bins" in cfg:
        _sticky_seed("cfg_family_bins", int(cfg["family_bins"]))
    for pair in (cfg.get("family_include_values") or []):
        _attr, _labels = tuple(pair)
        _sticky_seed(f"family_values_{_attr}", list(_labels))
    # Compare's cell selectboxes pass index=, so they restore through the
    # slot (read via _rv to compute the index), not a direct key-set which
    # would clash with index= and warn. Applied best-effort once the family is
    # mined; a cell that no longer exists falls back to the default (§8).
    if cfg.get("compare_a") is not None:
        pr["cmp_cell_a"] = cfg["compare_a"]
    if cfg.get("compare_b") is not None:
        pr["cmp_cell_b"] = cfg["compare_b"]
    if "family_dedup" in cfg:
        # The de-dup checkbox is keyed by the family fingerprint, which is not
        # known until the family is mined — stash the value for the checkbox to
        # pick up when it renders (see the Family downloads section).
        ss["_pending_family_dedup"] = bool(cfg["family_dedup"])
    if _fa:
        notes.append("the Family tab re-mines automatically when you open it; "
                     "Compare then follows.")
    if "active_view" in cfg:
        ss["view"] = cfg["active_view"]
    ss["_project_restore"] = pr
    return notes


def _stash_pending_dashboards(payload, fh):
    """Queue a project's dashboards to be written into the island's localStorage
    by the bridge (docs/sessions.md §11). No-op if the bridge is unavailable or
    the project carries no usable dashboards. The registry goes to the browser,
    not session_state, so it rides its own channel rather than the config."""
    if not _BRIDGE_OK or not payload:
        return
    _reg = _sessions.unwrap_registry(payload)
    if _reg is None:
        return
    # A token stable across reruns so the bridge applies this restore once. The
    # loaded-id already uniquely identifies this Load action; pair it with the
    # log hash (the registry is namespaced by hash).
    _token = f"restore:{fh}:{st.session_state.get('project_loaded_id', '')}"
    st.session_state["pending_dashboards"] = {
        "registry": _reg, "token": _token, "storage_key": fh,
    }


def _run_dashboards_bridge(fh):
    """Render the invisible dashboards bridge, keep the save snapshot fresh, and
    apply a pending restore exactly once. Returns the dashboards payload to store
    in a saved project (the versioned envelope), or ``None`` when the browser
    holds no dashboards for this log."""
    pending = st.session_state.get("pending_dashboards")
    write = token = None
    if pending and pending.get("storage_key") == fh:
        write, token = pending["registry"], pending["token"]
    nonce = int(st.session_state.get("dash_bridge_nonce", 0))
    result = _sync_dashboards(fh, write=write, write_token=token or "",
                              nonce=nonce)
    if isinstance(result, dict):
        # Reflect the browser's current dashboards for saving (None if none).
        st.session_state["dashboards_snapshot"] = _sessions.wrap_registry(
            result.get("registry"))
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
    return st.session_state.get("dashboards_snapshot")


#: Shown with the load notes when a project was saved by a newer app.
_NEWER_PROJECT_NOTE = (
    "this project was saved by a newer version of the app — settings this "
    "version does not know were not applied. Update the app to restore "
    "them.")

# A bundle or sample project attaches its log and applies immediately, here at
# the top; a settings-only file for an *uploaded* log waits for that upload and
# is applied just after the log source below.
if "pending_project" in st.session_state:
    _pp = st.session_state["pending_project"]
    _pbytes = _pp.get("log_bytes")
    if _pbytes is None and _pp.get("log_source") == "sample":
        for _sp in _list_samples():
            if _sp.name == _pp.get("log_name"):
                _pbytes = _sp.read_bytes()
                break
    if _pbytes is not None:
        _accept_log_bytes(_pp.get("log_name") or "log.xes", _pbytes)
        _notes = _apply_project_config(
            _pp.get("config", {}), st.session_state["log_hash"],
            _pp.get("csv_columns"))
        if _pp.get("newer_schema"):
            _notes.insert(0, _NEWER_PROJECT_NOTE)
        st.session_state["project_notes"] = _notes
        _stash_pending_dashboards(
            _pp.get("dashboards"), st.session_state["log_hash"])
        st.session_state.pop("pending_project", None)
        st.rerun()


# Sidebar — miner config (the decomposition applies to the Model view and,
# through _synthesize, to the model the Scenarios view attaches scenarios to).
with st.sidebar:
    # Brand at the top of the rail — the app's name (→ repo), the version
    # actually running (→ that release's notes), and the attribution. The
    # design carries the identity here rather than in a main-area title.
    _repo_url = "https://github.com/ProcessMining-uOttawa/pm4py-ucm"
    _release_url = f"{_repo_url}/releases/tag/v{_version}"
    if _LOGO_PATH.is_file():
        # Compact brand mark, centred by placing it in the middle of three
        # columns (st.image has no align option, and a fixed-width image
        # otherwise hugs the rail's left edge). The 1:2:1 split renders the
        # logo at ~half the rail width (~120 px).
        _lc = st.columns([1, 2, 1])
        _lc[1].image(str(_LOGO_PATH), width="stretch")
    else:  # fallback to the wordmark if the asset is missing
        st.markdown(
            f'<div class="pm-brand">'
            f'<a href="{_repo_url}" target="_blank" rel="noopener">'
            f'PM4Py-UCM</a></div>', unsafe_allow_html=True,
        )
    st.markdown(
        f'<div class="pm-byline" style="text-align:center">'
        f'<a href="{_release_url}" target="_blank" rel="noopener">'
        f'v{_html_escape_min(_version)}</a>. '
        f'<a href="https://damyot.github.io/" target="_blank" '
        f'rel="noopener">Daniel Amyot</a>, uOttawa, 2026</div>',
        unsafe_allow_html=True,
    )
    st.header(":material/conversion_path: Inductive miner")
    st.session_state.setdefault("cfg_noise", 0.2)   # default; a project overrides
    noise_threshold = st.slider(
        "Noise threshold", min_value=0.0, max_value=1.0,
        step=0.05, key="cfg_noise",
        help=(
            "IMf threshold. 0.0 = classic Inductive Miner. "
            "0.2 is a common practical default."
        ),
    )

    # Slot for the two pre-mining transforms (activity rename + log
    # filters). They are *rendered* later — they need the loaded log, which
    # the log-source section provides further down — but they belong here in
    # reading order: both change the log the miner sees, so they sit with the
    # miner settings, above Decomposition, which shapes the model afterwards.
    # A container reserves the position now and is filled in below.
    _transforms_slot = st.container()

    # One control that both discloses the section and switches it on, as
    # for Log filters (see the note there): shut and off, or open and on.
    # The three settings are only rendered while it is open, and Streamlit
    # drops the state of a widget it does not render, so they are mirrored
    # with _sticky: closing the section and opening it again brings back
    # the thresholds that were set.
    st.session_state.setdefault("cfg_prune_on", False)
    _prune_on = st.checkbox(
        ":material/content_cut: Infrequent paths", key="cfg_prune_on",
        help="Remove from the mined model the paths few cases take. "
             "Opening this shows the thresholds; closing it switches the "
             "removal off and remembers them. It applies to every view "
             "(Model, Scenarios, Family, Compare, Dashboards).",
    )
    _prune_share_pct, _prune_min_cases = 0, 0
    _prune_drop = bool(_sticky_get("cfg_prune_drop", False))
    if _prune_on:
        _sticky("cfg_prune_share", lambda: 0)
        _prune_share_pct = st.slider(
            "Minimum branch share (%)", min_value=0, max_value=50, step=1,
            key="cfg_prune_share",
            help=(
                "Removes from the mined model every branch taken less often "
                "than this at its decision point: a branch of a choice, a "
                "rarely taken skip, or a rarely taken repeat of a loop. Forks "
                "and joins left with one branch disappear, and so does an "
                "optional parallel branch that is almost never taken. The most "
                "frequent branch of a choice is always kept. 0 = off.\n\n"
                "Unlike the noise threshold, this acts on the finished model, "
                "using how often the log actually walks each branch, so the "
                "structure of what remains does not change. In a split model "
                "and in the Family and Compare views, every model is judged on "
                "its own cases."
            ),
        )
        _sticky_save("cfg_prune_share")
        _sticky("cfg_prune_cases", lambda: 0)
        _prune_min_cases = st.number_input(
            "Minimum cases per branch", min_value=0, step=1,
            key="cfg_prune_cases",
            help=(
                "Also removes a branch that fewer than this many cases take, "
                "whatever its share. Useful against a branch that is half of "
                "a decision only a handful of cases ever reach. 0 = off."
            ),
        )
        _sticky_save("cfg_prune_cases")
        _sticky("cfg_prune_drop", lambda: False)
        _prune_drop = st.checkbox(
            "Drop the cases on removed paths", key="cfg_prune_drop",
            disabled=not (_prune_min_cases or _prune_share_pct),
            help=(
                "What happens to the cases that took a removed path.\n\n"
                "**Off (keep):** they stay in the log. They no longer fit the "
                "model exactly, which the fit note reports, and their counts "
                "land on the closest remaining path.\n\n"
                "**On (drop):** they are left out, as a log filter would do. "
                "The removal then makes no remaining case non-fitting, "
                "percentages add up over them, and the counts, times, "
                "scenarios and dashboards all describe that smaller set."
            ),
        )
        _sticky_save("cfg_prune_drop")
        if not (_prune_min_cases or _prune_share_pct):
            st.caption("Set a threshold above to remove paths.")

    prune_spec_wanted = _prune_spec(_prune_min_cases, _prune_share_pct,
                                    _prune_drop)

    st.subheader(":material/call_split: Decomposition")
    from pm4py_ucm.objects.ucm.conversion.decomposition import AUTO_DIM
    # Fixed-dimension pre-sets (max / min leaves per map). "auto" fits both to
    # the tree shape (suggest_decomposition); "Custom" is hand-set.
    _DECOMP_PRESETS = {
        "Pre-set: Max=8/Min=4": (8, 4),
        "Pre-set: Max=6/Min=3": (6, 3),
    }
    _decomp_opts = ["off", "auto"] + list(_DECOMP_PRESETS) + ["Custom"]
    # Default "auto" — useful out of the box. Seeded through session_state
    # rather than index=, because a loaded project writes this key.
    _seed_choice("cfg_decomp_preset", _decomp_opts, "auto")
    decomposition_preset = st.selectbox(
        "Decomposition",
        options=_decomp_opts,
        key="cfg_decomp_preset",
        help=(
            "Splits the Model tab's UCM into a root map + plug-ins. "
            "**auto** fits the map size to the mined tree's shape; a "
            "**Pre-set** pins fixed max/min activity-leaves per map; "
            "**Custom** sets max / min / balance by hand. The Scenarios "
            "view builds its model with the same setting: scenarios and "
            "their OR-fork conditions are attached to the plug-in maps too."
        ),
    )
    if decomposition_preset == "off":
        candidate_spec: object = "off"
    else:
        _is_auto = decomposition_preset == "auto"
        _is_custom = decomposition_preset == "Custom"
        _on: Dict[str, Any] = {}
        with st.expander("Advanced decomposition", expanded=False,
                     icon=":material/tune:"):
            # Which operators become plug-in boundaries — all on by default,
            # fixed keys so a toggle persists across a dropdown change.
            for key, help_txt in [
                ("on_root_sequence",
                 "Each child of a top-level sequence becomes a plug-in."),
                ("on_parallel", "Each + branch becomes a plug-in."),
                ("on_alternative", "Each XOR branch becomes a plug-in."),
                ("on_loop", "Each loop expansion becomes a plug-in."),
            ]:
                # On by default, seeded through session_state: a loaded
                # project writes these keys too.
                st.session_state.setdefault(f"decomp_{key}", True)
                _on[key] = st.checkbox(
                    key, key=f"decomp_{key}", help=help_txt)
            if _is_custom:
                # Hand-set sizes, remembered under the "custom" keys.
                _mx = st.number_input(
                    "max_leaves_per_map", min_value=1, max_value=500,
                    value=int(_rv("decomp_custom_mx", 8)), step=1,
                    key="decomp_custom_mx",
                    help="Hard cap on activity leaves per map; over-sized maps "
                         "force-cut the largest operator-subtree until it fits.")
                _mn = st.number_input(
                    "min_leaves_to_decompose", min_value=1, max_value=100,
                    value=int(_rv("decomp_custom_mn", 4)), step=1,
                    key="decomp_custom_mn",
                    help="Subtrees smaller than this stay inlined regardless of "
                         "the boundary rules.")
                _br = st.slider(
                    "balance_ratio", min_value=0.0, max_value=1.0,
                    value=float(_rv("decomp_custom_br", 0.2)), step=0.05,
                    key="decomp_custom_br",
                    help="Sibling share threshold under -> and +: a child needs "
                         "at least this fraction of the parent's leaves to be "
                         "pulled into its own plug-in.")
                _dims = {"max_leaves_per_map": int(_mx),
                         "min_leaves_to_decompose": int(_mn),
                         "balance_ratio": float(_br)}
            elif _is_auto:
                st.caption(
                    "**auto** fits `max_leaves_per_map` and "
                    "`min_leaves_to_decompose` to the mined tree's shape "
                    "(`balance_ratio` 0.2). Switch to **Custom** to set them "
                    "by hand.")
                _dims = {"max_leaves_per_map": AUTO_DIM,
                         "min_leaves_to_decompose": AUTO_DIM,
                         "balance_ratio": 0.2}
            else:
                _pmx, _pmn = _DECOMP_PRESETS[decomposition_preset]
                st.caption(f"`max_leaves_per_map` {_pmx}, "
                           f"`min_leaves_to_decompose` {_pmn}, "
                           "`balance_ratio` 0.2. Switch to **Custom** to edit.")
                _dims = {"max_leaves_per_map": _pmx,
                         "min_leaves_to_decompose": _pmn,
                         "balance_ratio": 0.2}
        candidate_spec = tuple(sorted({**_on, **_dims}.items()))
    if "applied_decomp" not in st.session_state:
        st.session_state["applied_decomp"] = candidate_spec
    if candidate_spec != st.session_state["applied_decomp"]:
        # Applying must NOT st.rerun(): a rerun aborts the script
        # before every widget below this point (the rest of the
        # sidebar — resource attribute, overlays, the Notation radio —
        # and the whole main body) is instantiated, and Streamlit
        # DROPS the state of widgets skipped in a run. That is what
        # silently flipped the Notation radio back to UCM whenever a
        # decomposition change was applied. Updating the session value
        # and falling through lets THIS run continue with the new
        # spec; the button disappears by itself on the next run.
        if st.button("Apply changes", type="primary"):
            st.session_state["applied_decomp"] = candidate_spec
        else:
            st.warning("Decomposition has unapplied changes.")
    # Filled further down, once the log and its filters are known: the
    # split's choices are the log's own case attributes.
    _split_slot = st.container()

    # Less-used groups live in collapsed expanders to keep the rail tidy —
    # rendered on their expander container (calling widgets on it, rather than
    # a `with` block, keeps the surrounding code flat). They still execute
    # every run, so their values are always available below.
    _perf_exp = st.expander("Performers", expanded=False,
                            icon=":material/group:")
    _RES_BUILTIN = ["org:role", "org:resource"]
    _RES_OTHER = "Other..."
    _res_opts = _RES_BUILTIN + [_RES_OTHER, "(none)"]
    _seed_choice("cfg_resource_choice", _res_opts, _RES_BUILTIN[0])
    resource_choice = _perf_exp.selectbox(
        "Resource attribute", options=_res_opts, key="cfg_resource_choice",
    )
    if resource_choice == _RES_OTHER:
        resource_attribute = _perf_exp.text_input(
            "Custom attribute(s)",
            value=_rv("cfg_resource_custom", "org:role, org:resource, org:group"),
            key="cfg_resource_custom",
        )
    elif resource_choice == "(none)":
        resource_attribute = ""
    else:
        resource_attribute = resource_choice
    _min_support_disabled = not resource_attribute.strip()
    st.session_state.setdefault("cfg_min_support", 0.0)
    min_support = _perf_exp.slider(
        "Min support", min_value=0.0, max_value=1.0,
        step=0.05, key="cfg_min_support",
        disabled=_min_support_disabled,
    )

    # ---- Costs (stage 0 of cost analysis, issue #175): the log's own cost
    # columns, summed per event. Their choice is seeded per log from the
    # numeric columns named like a cost; a project keeps the choice.
    _cost_exp = st.expander("Costs", expanded=False,
                            icon=":material/payments:")
    cost_columns: Tuple[str, ...] = ()
    _cost_ready = ("log_bytes" in st.session_state and (
        st.session_state.get("log_kind") not in _TABLE_KINDS
        or st.session_state.get("applied_csv_columns") is not None))
    if _cost_ready:
        try:
            _cost_opts, _cost_detected = _cost_column_options(
                st.session_state["log_bytes"],
                st.session_state.get("log_kind", ""),
                st.session_state.get("applied_csv_columns"), (),
                st.session_state.get("log_hash", ""))
        except Exception:
            _cost_opts, _cost_detected = [], []
        _cost_hash_key = f"cost_cols_seeded::{st.session_state.get('log_hash')}"
        if _cost_hash_key not in st.session_state:
            # Seed once per log: the detected columns, unless a project
            # restore already set the choice.
            st.session_state[_cost_hash_key] = True
            if "cfg_cost_cols" not in st.session_state:
                st.session_state["cfg_cost_cols"] = list(_cost_detected)
        # A restored or stale choice may name columns this log lacks.
        st.session_state["cfg_cost_cols"] = [
            c for c in st.session_state.get("cfg_cost_cols", []) or []
            if c in _cost_opts]
        if _cost_opts:
            _picked = _cost_exp.multiselect(
                "Cost columns", options=_cost_opts, key="cfg_cost_cols",
                help="Numeric columns of the log that hold a cost per "
                     "event; their sum is the event's cost. Columns named "
                     "like a cost are picked for you. Feeds the overlay's "
                     "cost_* metrics, the dashboards' cost metrics, the "
                     "family statistics and the hand-over table.")
            cost_columns = tuple(_picked)
        else:
            _cost_exp.caption("This log has no numeric column to read a "
                              "cost from.")
    else:
        _cost_exp.caption("Load a log to pick its cost columns.")
    st.session_state.setdefault("cfg_currency", "")
    currency = _cost_exp.text_input(
        "Currency label", key="cfg_currency", max_chars=12,
        help="Shown after cost figures (e.g. CAD). Display only.").strip()

    _ovl_exp = st.expander("Performance overlay", expanded=False,
                           icon=":material/speed:")
    from pm4py_ucm.algo.performance import (
        COST_METRICS as _COST_METRICS,
        EDGE_METRICS as _EDGE_METRICS,
        NODE_METRICS as _NODE_METRICS,
    )
    # Pre-select overlay metrics that fit the log: a time metric — service
    # time (median_time) when the log has two timestamps, otherwise the
    # sojourn time, which works on a single one — plus the replay-based
    # traversal count, and for edges a branch's share of its fork plus the
    # same count. The traversal metrics are the defaults because they
    # CONSERVE: an activity's count equals the count on its own edges, and
    # a fork's branches sum to its inflow. The event-count and
    # directly-follows metrics measure different things (executions, and
    # adjacency in the trace), so on a model with concurrency or silent
    # skips they disagree with each other — see docs/metrics.md.
    # Seeded per log (keyed on its hash) so a newly loaded log gets the
    # defaults that suit it, while the user's own picks persist within a log.
    _ov_hash = st.session_state.get("log_hash", "nolog")
    _interval = bool(st.session_state.get("log_bytes") is not None
                     and _log_is_interval(
                         st.session_state["log_bytes"],
                         st.session_state.get("log_kind", ""),
                         st.session_state.get("applied_csv_columns"),
                         _ov_hash))
    _node_key = f"overlay_nodes::{_ov_hash}"
    _edge_key = f"overlay_edges::{_ov_hash}"

    def _default_nodes(interval):
        # Time metric first (so the heat-map emphasises time — red — by
        # default), traversal count second.
        return ["median_time" if interval else "sojourn_median_time",
                "traversal_frequency"]

    # A CSV becomes an interval log when its mapping is applied, which is
    # after these defaults were first seeded (and can change again later).
    # Follow it, but only while the selection is still the untouched default.
    _seeded_key = f"overlay_seeded_interval::{_ov_hash}"
    _seeded = st.session_state.setdefault(_seeded_key, _interval)
    if _seeded != _interval:
        st.session_state[_seeded_key] = _interval
        _napp = f"overlay_nodes_applied::{_ov_hash}"
        if (st.session_state.get(_node_key) == _default_nodes(_seeded)
                and st.session_state.get(_napp, _default_nodes(_seeded))
                == _default_nodes(_seeded)):
            st.session_state[_node_key] = _default_nodes(_interval)
            if _napp in st.session_state:
                st.session_state[_napp] = _default_nodes(_interval)
    if _node_key not in st.session_state:
        st.session_state[_node_key] = _default_nodes(_interval)
    if _edge_key not in st.session_state:
        st.session_state[_edge_key] = [
            "traversal_frequency", "traversal_percentage"]
    # The metric multiselects only STAGE a choice; picking a metric
    # re-annotates the model, so changes are batched behind an Apply button
    # (below) instead of re-mining after every single pick.
    # The cost metrics are offered only while the log has cost columns.
    if not cost_columns and st.session_state.get(_node_key):
        st.session_state[_node_key] = [
            m for m in st.session_state[_node_key] if m not in _COST_METRICS]
    _staged_nodes = _ovl_exp.multiselect(
        "On activities (max 2)",
        options=[m for m in _NODE_METRICS
                 if cost_columns or m not in _COST_METRICS],
        key=_node_key,
        help=(
            "traversal_frequency = how often the log walks this activity "
            "in the model (replayed on the process tree) — it matches the "
            "count on the activity's own edges, so the diagram adds up; "
            "frequency = executions observed in the log, which can differ "
            "from the traversal count where the model over- or "
            "under-generalises; case_coverage = cases containing "
            "the activity; relative_frequency = share of all events; "
            "repeat_frequency = repeat executions (rework); the "
            "mean/median/min/max/std/p90/p95/total_time metrics are "
            "activity service times and need an interval log "
            "(start_timestamp column); the sojourn_* metrics are the "
            "time since the case's previous event (≈ waiting + service) "
            "and work on any timestamped log. Every available metric is "
            "written to the .jucm as jUCMNav metadata regardless of the "
            "≤2 shown on the diagram. See docs/metrics.md."
        ),
    )[:2]
    _staged_edges = _ovl_exp.multiselect(
        "On edges (max 2)",
        options=list(_EDGE_METRICS), key=_edge_key,
        help=(
            "traversal_frequency = how often the log walks this edge, "
            "replayed on the process tree — prefer it whenever the model "
            "has parallel branches or silent skips, which break the "
            "directly-follows counts below; traversal_percentage = the "
            "branch's share of its fork, shown with the base it divides "
            "(\"25% of 258\"); frequency = directly-follows traversals, "
            "i.e. how often the two activities were ADJACENT in a trace — "
            "a parallel sibling in between, or a silently skipped branch, "
            "makes this far smaller than the real flow; case_frequency = "
            "distinct cases traversing the handover; relative_frequency "
            "= share of all traversals; percentage = an OR-fork branch's "
            "share of the fork by directly-follows count; the time "
            "metrics are waiting times "
            "between the edge's activities. case_frequency, "
            "relative_frequency and the shape aggregates (median/std/"
            "p90/p95) apply to single-pair segments; min/max and mean/"
            "total also aggregate across fork-after-join segments."
        ),
    )[:2]
    # Applied values (what mining + rendering use). Seed from the staged
    # picks (which a resumed project may have set) on first render.
    _applied_node_key = f"overlay_nodes_applied::{_ov_hash}"
    _applied_edge_key = f"overlay_edges_applied::{_ov_hash}"
    st.session_state.setdefault(_applied_node_key, list(_staged_nodes))
    st.session_state.setdefault(_applied_edge_key, list(_staged_edges))
    _ov_dirty = (
        list(_staged_nodes) != list(st.session_state[_applied_node_key])
        or list(_staged_edges) != list(st.session_state[_applied_edge_key]))
    if _ovl_exp.button(
            "Apply metric changes", width="stretch",
            type="primary" if _ov_dirty else "secondary",
            disabled=not _ov_dirty,
            help="Overlay metrics re-annotate the model, so make all your "
                 "picks first, then apply them together."):
        st.session_state[_applied_node_key] = list(_staged_nodes)
        st.session_state[_applied_edge_key] = list(_staged_edges)
        # No st.rerun(): the button click already reruns, and continuing this
        # run renders the model with the new metrics. An st.rerun() here would
        # abort before the heat-map checkbox / scale below are rendered, and
        # Streamlit would then drop their state (turning the heat-map off).
        _ov_dirty = False
    if _ov_dirty:
        _ovl_exp.caption("Unapplied metric changes — click **Apply metric "
                         "changes**.")
    overlay_nodes = tuple(st.session_state[_applied_node_key])
    overlay_edges = tuple(st.session_state[_applied_edge_key])

    # Replay opt-out. The traversal counts are the only metrics that
    # conserve, but they are also the only ones that need the log
    # replayed on the model — minutes on a large log, and there is no way
    # to interrupt it once a mine starts. So the choice is made here,
    # before the run, rather than offered as a cancel button that
    # Streamlit could not honour anyway.
    _replay_key = f"overlay_replay::{_ov_hash}"
    # Seed rather than pass value=: a restored project sets this key directly,
    # and a widget carrying both a default and a Session-State value warns.
    st.session_state.setdefault(_replay_key, True)
    replay_enabled = _ovl_exp.checkbox(
        "Replay the log for traversal counts",
        key=_replay_key,
        help=(
            "The traversal metrics count how often the log walks the "
            "model, which is what makes the numbers add up — but they "
            "need a full replay, the longest step of a mine (minutes on "
            "a log with thousands of distinct variants). Switch this off "
            "to skip it: the diagram then falls back to observed event "
            "and directly-follows counts, which are cheap but do NOT "
            "conserve where the model has parallel branches or silent "
            "skips. It is a straight trade of accuracy for time — the "
            "counts are never estimated from a partial replay, because "
            "a half-finished one would bias them and understate how much "
            "of the log the model explains."
        ),
    )
    # What the user actually picked, kept apart from what gets rendered: a
    # saved project must record the choice, not the fallback it degraded to,
    # or switching replay back on after a resume would silently come back
    # with event-based counts.
    overlay_nodes_picked, overlay_edges_picked = overlay_nodes, overlay_edges
    if not replay_enabled:
        # Swap each traversal metric for its event-based counterpart so
        # the overlay still says something, rather than going blank.
        _fallback = {"traversal_frequency": "frequency",
                     "traversal_percentage": "percentage"}
        overlay_nodes = tuple(dict.fromkeys(
            _fallback.get(m, m) for m in overlay_nodes))
        overlay_edges = tuple(dict.fromkeys(
            _fallback.get(m, m) for m in overlay_edges))

    # Heat-map emphasis: colour + thickness on activities/edges by the FIRST
    # applied metric of each layer. A render-time overlay (no change to the
    # .jucm), so it applies instantly — no Apply needed.
    # One-shot: the first time an overlay is active for this log and the heat-map
    # hasn't been touched, default it ON with the per-family-member scale — a
    # useful out-of-the-box view. Later manual changes stick (the keys are then
    # present, so this no-ops). Direct key seed, like the project-restore path.
    _hm_key = f"overlay_heatmap::{_ov_hash}"
    if _hm_key not in st.session_state and (overlay_nodes or overlay_edges):
        st.session_state[_hm_key] = True
        st.session_state[f"overlay_heat_scope::{_ov_hash}"] = \
            "Per family member (across its maps)"
    overlay_heatmap = _ovl_exp.checkbox(
        "Heat-map emphasis",
        key=_hm_key,
        help=(
            "Colour and thicken activity contours / fills (BPMN) or "
            "responsibility markers (UCM) and edges by the value of the "
            "**first** applied metric of each layer. Red for a time metric, "
            "blue otherwise; lighter/thinner = lower, darker/thicker = "
            "higher. No effect on a layer with no metric."
        ),
    )
    _scope_opts = ["Local (per map)",
                   "Per family member (across its maps)",
                   "Global (across family members)"]
    _seed_choice(f"overlay_heat_scope::{_ov_hash}", _scope_opts, _scope_opts[0])
    _heat_scope = _ovl_exp.radio(
        "Heat-map scale",
        options=_scope_opts,
        key=f"overlay_heat_scope::{_ov_hash}",
        disabled=not overlay_heatmap,
        captions=[
            "Each single map on its own min/max.",
            "Each member pooled across its own (decomposed) maps.",
            "One shared range across all members.",
        ],
        help="How the colour/thickness scale is computed.\n\n"
             "- **Local (per map)** — every map is scaled to its own min/max, "
             "so each sub-map of a decomposed model highlights its own "
             "hotspots.\n"
             "- **Per family member (across its maps)** — each Family / Compare "
             "member is scaled to its own range, pooled over all of its "
             "(decomposed) maps: a colour is comparable *within* a member but "
             "not *between* members. In the single-model **Model** view this is "
             "the whole model.\n"
             "- **Global (across family members)** — every member is scaled "
             "against one shared range spanning all members, so a colour means "
             "the same thing in every member and they are directly comparable. "
             "In the **Model** view this is the whole model too.",
    )
    overlay_heat_scope = (
        "global" if _heat_scope.startswith("Per family member")
        else "family" if _heat_scope.startswith("Global")
        else "local")
    # Single-model views (Model, and each Compare cell on its own) only
    # distinguish local vs whole-model; a family-wide scale needs the cells, so
    # "family" degenerates to whole-model here and is realised as a true
    # cross-cell span inside the Family / Compare renders below.
    overlay_heatmap_global = overlay_heat_scope in ("global", "family")

    st.divider()
    # A subheader + collapsed widget label, the same shape as Views below, so
    # this reads as a section heading like Decomposition rather than as a
    # widget caption. The label is kept (not blank) for screen readers.
    st.subheader(":material/shapes: Notation")
    _seed_choice("cfg_notation", ["UCM", "BPMN"], "BPMN")
    notation = st.radio(
        "Notation", options=["UCM", "BPMN"], key="cfg_notation",
        label_visibility="collapsed",
    )


# ---- Log source ------------------------------------------------------------
samples = _list_samples()

# Resume a saved project (see docs/sessions.md) — placed BEFORE the "upload a
# log" gate so a fresh session can load one. A bundle brings its own log; a
# settings file re-uses the current log or asks for a re-supplied one.
if _SESSIONS_OK:
    _load_exp = st.expander("Resume a saved project", expanded=False,
                            icon=":material/restore:")
    _lp_up = _load_exp.file_uploader(
        "Load project (.ucmproj.json / .ucmproj.zip)", type=["json", "zip"],
        # Keyed on a nonce so loading a different log can retire the
        # selection (see _accept_log_bytes) — a file_uploader cannot be
        # emptied any other way.
        key=f"project_uploader::{st.session_state.get('project_uploader_nonce', 0)}",
        help="Restores the whole session: miner settings, filters, renaming, "
             "performers, overlays, family and scenario settings, and the "
             "open view.")
    _lp_id = (f"{_lp_up.name}:{_lp_up.size}" if _lp_up is not None else None)
    if _lp_up is not None and st.session_state.get("project_loaded_id") != _lp_id:
        try:
            _pdoc, _plog = _sessions.load(_lp_up.getvalue())
            st.session_state["pending_project"] = {
                "config": _pdoc.config,
                "dashboards": _pdoc.dashboards,
                "log_source": _pdoc.log.source,
                "log_name": _pdoc.log.name,
                "expected_sha": _pdoc.log.sha256,
                "csv_columns": _pdoc.log.csv_columns,
                "log_bytes": _plog[1] if _plog is not None else None,
                "newer_schema": _pdoc.from_newer_app,
            }
            st.session_state["project_loaded_id"] = _lp_id
            st.rerun()
        except Exception as _lexc:
            _load_exp.error(f"Could not load project: {_lexc}")
    for _n in st.session_state.get("project_notes", []):
        _load_exp.caption(f"ℹ️ {_n}")

# The log-source picker + CSV mapping live in one collapsible expander so they
# stop eating vertical space on every view once a log is loaded. It auto-opens
# while there is no usable log — or a CSV whose columns still need Apply, so that
# blocking gate stays reachable — and collapses once mining can proceed. Widgets
# are added through the expander handle (``_src_exp.…``) so the later CSV-mapping
# section lands inside it too, without re-indenting the whole block.
_log_ready = ("log_bytes" in st.session_state) and (
    st.session_state.get("log_kind") not in _TABLE_KINDS
    or st.session_state.get("applied_csv_columns") is not None)
_src_exp = st.expander("Log source & columns", expanded=not _log_ready,
                       icon=":material/folder_open:")
src_tabs = (
    _src_exp.tabs(["Sample log", "Upload your own"])
    if samples else (None, _src_exp.container())
)

if samples:
    with src_tabs[0]:
        def _label(p: Path) -> str:
            stem = p.name
            for suffix in _LOG_SUFFIXES:
                if stem.lower().endswith(suffix):
                    stem = stem[: -len(suffix)]
                    break
            return stem.replace("_", " ").strip() or p.name

        label_to_path = {_label(p): p for p in samples}
        # The claims log first — the walkthrough's log — then the rest in
        # name order.
        labels = sorted(label_to_path.keys(),
                        key=lambda l: (l != "ClaimsPaymentLog", l.lower()))

        def _sample_option(lbl: str) -> str:
            desc = _SAMPLE_DESCRIPTIONS.get(lbl)
            return f"{lbl} — {desc}" if desc else lbl

        st.selectbox("Choose a bundled log", options=labels,
                     key="sample_choice", format_func=_sample_option)
        _sel_desc = _SAMPLE_DESCRIPTIONS.get(
            st.session_state.get("sample_choice"))
        if _sel_desc:
            st.caption(_sel_desc)
        if st.button("Load sample", type="primary", key="load_sample"):
            chosen = label_to_path[st.session_state["sample_choice"]]
            _accept_log_bytes(chosen.name, chosen.read_bytes())
            st.rerun()

# Upload-size policy — see .streamlit/config.toml. The server-side
# cap is 1 GB; on Streamlit Community Cloud we additionally enforce a
# 75 MB app-level limit to keep a single upload from DoS'ing a public
# demo. Local (and self-hosted) runs get the full 1 GB.
_CLOUD_MAX_UPLOAD_BYTES = 75 * 1024 * 1024


def _running_on_streamlit_cloud() -> bool:
    """Best-effort detection of Streamlit Community Cloud.

    Community Cloud sets ``HOSTNAME`` to something like
    ``streamlit-abc123`` and runs apps from ``/mount/src/…``. Either
    fingerprint alone is enough to trigger the tighter cap; both being
    absent means we're on someone's laptop / private VM and the 1 GB
    server-side cap applies unchanged."""
    if os.environ.get("HOSTNAME", "").startswith("streamlit"):
        return True
    return os.path.isdir("/mount/src")


uploaded = src_tabs[1].file_uploader(
    "Upload an event log",
    type=["xes", "gz", "csv", "tsv", "xlsx", "xlsm", "xls", "parquet", "zip"],
    key="log_uploader",
    help=(
        "XES (plain, .gz or zipped), CSV, an Excel workbook or a Parquet "
        "file, each zipped or not. Upload cap: 1 GB locally, 75 MB on the "
        "public Community Cloud deployment."
    ),
)
# Streamlit's file_uploader remembers the last upload across reruns,
# so once a file has been dropped in, ``uploaded`` keeps returning
# that same UploadedFile on every subsequent rerun -- including ones
# triggered by clicking "Load sample". Without the guard below, the
# sample we just loaded gets immediately overwritten by the
# (still-attached) previous upload: every condition_strategy click,
# slider tweak, or sample-tab switch resurrects the old log. We
# fingerprint the uploaded payload and only re-apply it when its
# content actually changes (i.e. a genuinely new upload).
if uploaded is not None:
    _uploaded_bytes = uploaded.getvalue()
    _uploaded_hash = hashlib.sha256(_uploaded_bytes).hexdigest()[:16]
    if st.session_state.get("last_uploader_hash") != _uploaded_hash:
        if _running_on_streamlit_cloud() and len(_uploaded_bytes) > _CLOUD_MAX_UPLOAD_BYTES:
            st.error(
                f"This upload is {len(_uploaded_bytes) / (1024 * 1024):.1f} MB, "
                f"which exceeds the 75 MB cap enforced on the public "
                "Community Cloud deployment. Run pm4py-ucm locally "
                "(`streamlit run web/streamlit_app_v3.py`) to process "
                "files up to 1 GB."
            )
            st.stop()
        _accept_log_bytes(uploaded.name, _uploaded_bytes)
        st.session_state["last_uploader_hash"] = _uploaded_hash

if "log_bytes" not in st.session_state:
    if "pending_project" in st.session_state:
        _need = st.session_state["pending_project"].get("log_name", "the log")
        st.info(f"This project needs its event log — upload **{_need}** "
                "(or any log) above to finish loading it.")
    else:
        st.info("Upload a log to begin.")
    st.stop()

log_bytes = st.session_state["log_bytes"]
log_name = st.session_state["log_name"]
log_kind = st.session_state["log_kind"]
file_hash = st.session_state["log_hash"]
style = notation.lower()

# A settings-only project (saved for an uploaded log) is applied once a log is
# loaded — the bundle/sample case was already handled at the top of the run.
if "pending_project" in st.session_state:
    _pp = st.session_state.pop("pending_project")
    _notes = _apply_project_config(
        _pp.get("config", {}), file_hash, _pp.get("csv_columns"))
    _stash_pending_dashboards(_pp.get("dashboards"), file_hash)
    if _pp.get("expected_sha") and _pp["expected_sha"] != file_hash:
        _notes.insert(0, "the loaded log differs from the one this project "
                      "was saved with — settings were applied anyway.")
    if _pp.get("newer_schema"):
        _notes.insert(0, _NEWER_PROJECT_NOTE)
    st.session_state["project_notes"] = _notes
    st.rerun()

# Dashboards bridge (docs/sessions.md §11): exchange the Dashboards island's
# localStorage with Python. Rendered here in the MAIN area — always mounted,
# unlike the sidebar (which unmounts when collapsed) — so a saved project always
# captures the current dashboards and a resume always writes them back. It keeps
# ``dashboards_snapshot`` in session_state, which the sidebar's Save UI reads;
# the component itself is invisible (zero height).
if _BRIDGE_OK:
    try:
        _run_dashboards_bridge(file_hash)
    except Exception:  # a bridge hiccup must never break the app
        pass

# ---- CSV column mapping ----------------------------------------------------
csv_columns: Optional[Tuple[str, str, str, str, str]] = None
_late = 0       # starts after their completion; set below for a CSV
if log_kind in _TABLE_KINDS:
    # Rendered through the _src_exp handle so the mapping sits inside the same
    # "Log source & columns" expander as the picker above.
    _src_exp.subheader(f"{_TABLE_LABELS[log_kind]} columns")
    _sheet = ""
    if log_kind == "xlsx":
        try:
            _sheets = _excel_sheets(log_bytes, file_hash)
        except Exception as _sheet_exc:
            _src_exp.error(f"Could not open the workbook: {_sheet_exc}")
            st.stop()
        if len(_sheets) > 1:
            # One sheet is read by position and recorded as nothing; with
            # several the chosen name rides the mapping (eighth element).
            if st.session_state.get("csv_sheet") not in _sheets:
                st.session_state["csv_sheet"] = _sheets[0]
            _sheet = _src_exp.selectbox(
                "Worksheet", options=_sheets, key="csv_sheet",
                help="The workbook has several sheets; the event log is "
                     "read from this one.")
    try:
        columns = _table_columns(log_bytes, log_kind, _sheet, file_hash)
    except Exception as _cols_exc:
        _src_exp.error(f"Could not read the columns: {_cols_exc}")
        st.stop()
    if not columns:
        _src_exp.error(
            f"Could not read columns from the uploaded {_TABLE_LABELS[log_kind]}.")
        st.stop()
    _seed_key = f"{file_hash}:{_sheet}"
    if st.session_state.get("csv_seeded_for_hash") != _seed_key:
        _seed_csv_selectors(columns)
        st.session_state["csv_seeded_for_hash"] = _seed_key
        # A mapping applied on another sheet names that sheet's columns.
        if _csv_sheet(st.session_state.get("applied_csv_columns")) != _sheet:
            st.session_state.pop("applied_csv_columns", None)
    cc1, cc2, cc3 = _src_exp.columns(3)
    case_col = cc1.selectbox("Case id column", options=columns, key="csv_case")
    activity_col = cc2.selectbox("Activity column", options=columns, key="csv_activity")
    ts_col = cc3.selectbox("Timestamp column", options=columns, key="csv_timestamp")
    cc4, cc5, cc6 = _src_exp.columns(3)
    role_col = cc4.selectbox(
        "Role column (optional)",
        options=[_NONE_OPT] + columns, key="csv_role",
    )
    resource_col = cc5.selectbox(
        "Resource column (optional)",
        options=[_NONE_OPT] + columns, key="csv_resource",
    )
    # A mapping saved before this selector existed leaves its key unset.
    if st.session_state.get("csv_start") not in [_NONE_OPT] + columns:
        st.session_state["csv_start"] = _NONE_OPT
    start_col = cc6.selectbox(
        "Start timestamp column (optional)",
        options=[_NONE_OPT] + columns, key="csv_start",
        help="When each event started, if the file has it. The Timestamp "
             "column is then read as the completion, and the log becomes "
             "an interval log: service and waiting times are available. "
             "Leave at (none) for a log with one time per event.")
    _dayfirst = _src_exp.checkbox(
        "Day-first dates (dd/mm/yyyy)", key="csv_dayfirst",
        help="Read 03/06/2024 as 3 June rather than 6 March. Only matters "
             "for slash- or dot-separated dates; ISO dates (2024-06-03) "
             "read the same either way.")
    if not _dayfirst and ts_col and _csv_dayfirst_ambiguous(
            log_bytes, log_kind, _sheet, ts_col, file_hash):
        _src_exp.warning(
            f"Dates in `{ts_col}` are ambiguous (e.g. 03/06/2024) and are "
            "being read **month-first**. If this log was written day-first, "
            "tick *Day-first dates* — otherwise the order of events inside "
            "a case may be wrong.", icon=":material/event:")
    # Day-first and the start timestamp ride an optional tail, so a 5-tuple
    # saved by an older project still reads as unchanged.
    candidate_csv_columns = _csv_mapping_tuple(
        case_col, activity_col, ts_col,
        "" if role_col == _NONE_OPT else role_col,
        "" if resource_col == _NONE_OPT else resource_col,
        _dayfirst,
        "" if start_col == _NONE_OPT else start_col,
        _sheet,
    )
    # Auto-detection runs once per file hash, so a hand-picked (or mistaken)
    # choice sticks for that file and re-loading it will not undo it. Offered
    # before the branch below, which stops the script while a mapping is
    # still unapplied — the state a bad selection leaves you in.
    if _src_exp.button("↺ Reset to auto-detected columns",
                       key="reset_csv_map",
                       help="Re-run column auto-detection for this file and "
                            "discard the current selection."):
        st.session_state.pop("csv_seeded_for_hash", None)
        st.session_state.pop("applied_csv_columns", None)
        st.rerun()

    applied_csv_columns = st.session_state.get("applied_csv_columns")
    if applied_csv_columns is None:
        # A mapping that was applied and then rejected (see below) is
        # explained here, beside the selectors that need changing.
        _bad = st.session_state.get("csv_mapping_error")
        if _bad and _bad[0] == file_hash:
            _src_exp.error(f"That column mapping cannot be mined: {_bad[1]}")
        _src_exp.info("Review the column mapping above, then click "
                      "**Apply column mapping** to start mining.")
        if _src_exp.button("Apply column mapping", type="primary",
                           key="apply_csv_initial"):
            st.session_state["applied_csv_columns"] = candidate_csv_columns
            st.rerun()
        st.stop()
    elif applied_csv_columns != candidate_csv_columns:
        _src_exp.warning("Column mapping has unapplied changes.")
        if _src_exp.button("Apply column mapping", type="primary",
                           key="apply_csv_update"):
            st.session_state["applied_csv_columns"] = candidate_csv_columns
            st.rerun()
    csv_columns = st.session_state["applied_csv_columns"]
    # Reject a mapping that cannot be mined *here*, before any of the
    # pre-mining screens (cost screen, replay estimate) hit it unguarded.
    # Un-apply it and rerun so the panel reopens with the reason shown.
    _problem = _csv_mapping_problem(log_bytes, log_kind, csv_columns,
                                    file_hash)
    if _problem:
        st.session_state["csv_mapping_error"] = (file_hash, _problem)
        st.session_state.pop("applied_csv_columns", None)
        st.rerun()
    st.session_state.pop("csv_mapping_error", None)
    _late, _checked = _csv_late_starts(log_bytes, log_kind, csv_columns,
                                       file_hash)
    if _late:
        _src_exp.warning(
            f"In {_late:,} of the first {_checked:,} rows the start "
            f"(`{_csv_start_col(csv_columns)}`) is after the completion "
            f"(`{csv_columns[2]}`). Those events are kept; their service "
            "time counts from the completion, as for a missing start.",
            icon=":material/schedule:")

effective_min_support = 0.0 if _min_support_disabled else min_support
decomposition_spec = st.session_state["applied_decomp"]

# ---- Log filters (applied before mining the model + scenarios) -------------
# Rendered here, after the CSV mapping is resolved, so the choices can be read
# from the (unfiltered) log. The result — a hashable ``filter_spec`` — feeds
# _mine and _synthesize through _log_and_tree, so changing a filter re-mines
# and the Model and Scenarios views share the same filtered log. Sub-widgets
# are keyed per log so a new log starts unfiltered rather than carrying stale
# activity/variant selections whose options no longer exist.
filter_spec: Tuple = ()
# (n_activities, n_cases, n_events) of the FULL log, for the Model view's
# now/total metrics — only computed when filtering is on (the log is parsed
# for the filter options anyway); None means "no filter, so now == total".
_filter_totals = None


# Activity-rename editor, shown in a modal so it does not crowd the rail and
# so edits only re-mine on "Apply" (re-mining on every keystroke is too slow).
# The committed map lives in ``st.session_state["rename_map_applied"]``.
@st.dialog("Rename activities", width="large")
def _rename_dialog(orig_acts, applied_map, seed_suffix):
    import json
    act_set = set(orig_acts)
    st.caption(
        "Relabel activities **before mining**. Applies to every view (Model, "
        "Scenarios, Family, Compare, Dashboards) and every export, including "
        "the exported log. Two activities given the same new name merge into "
        "one. Blank = unchanged. Edit the table, then click **Apply**.")
    up = st.file_uploader(
        "Load a mapping (optional)", type=["csv", "json"],
        key="rename_dialog_upload",
        help="CSV rows of `original,new` (a header row is skipped) or a JSON "
             "`{\"original\": \"new\"}` object. Only names that match an "
             "activity in the log are used. Seeds the table below.")
    seed = dict(applied_map)
    if up is not None:
        try:
            parsed = _parse_rename_upload(up)
        except Exception as exc:
            parsed = None
            st.error(
                "Could not read that mapping file. Expected a **JSON object** "
                "like `{\"Old activity\": \"New name\"}`, or a **CSV** with "
                f"rows `original,new`. Details: {exc}")
        if parsed is not None:
            matched = {k: v for k, v in parsed.items() if k in act_set}
            unmatched = sorted(k for k in parsed if k not in act_set)
            seed.update(matched)
            if unmatched:
                st.warning(
                    f"{len(unmatched)} name(s) in the file don't match any "
                    "activity in the log and were ignored — activity names "
                    "are **case-sensitive** and must match exactly. Ignored: "
                    + ", ".join(f"`{u}`" for u in unmatched[:15])
                    + (" …" if len(unmatched) > 15 else ""))
            elif not matched:
                st.info("The file contained no usable renames.")
    up_id = f"{up.name}:{up.size}" if up is not None else "none"
    seed_df = pd.DataFrame({
        "activity": list(orig_acts),
        "new name": [seed.get(a, "") for a in orig_acts]})
    # The editor lives in a form so that clicking Apply captures an in-progress
    # cell edit too — a plain button can miss a not-yet-committed edit, because
    # a data_editor only submits a cell when it loses focus. The form re-keys
    # on the upload id so a new upload re-seeds it.
    with st.form(f"rename_form::{seed_suffix}::{up_id}", border=False):
        edited = st.data_editor(
            seed_df, hide_index=True, width="stretch",
            disabled=["activity"],
            column_config={
                "new name": st.column_config.TextColumn(
                    "new name", default="")},
            key=f"rename_dialog_editor::{seed_suffix}::{up_id}")
        submitted = st.form_submit_button(
            "Apply", type="primary", width="stretch")
    # Build the map from the editor state, treating a cleared cell
    # (None / NaN / blank) as "no rename" so deleting a new name un-renames
    # that activity.
    new_map: Dict[str, str] = {}
    for _a, _n in zip(edited["activity"], edited["new name"]):
        if _n is None or (isinstance(_n, float) and pd.isna(_n)):
            _n = ""
        else:
            _n = str(_n).strip()
        if _n and _n != str(_a):
            new_map[str(_a)] = _n
    if submitted:
        st.session_state["rename_map_applied"] = new_map
        st.rerun()
    st.caption(
        f"**{len(new_map)}** activit{'y' if len(new_map) == 1 else 'ies'} "
        "currently mapped.")
    st.download_button(
        "⬇ Export mapping (JSON)",
        data=json.dumps(new_map, indent=2, ensure_ascii=False),
        file_name="activity_rename.json", mime="application/json",
        disabled=not new_map, width="stretch",
        help="The current map, in the same JSON format the loader accepts.")
    if st.button("Cancel", width="stretch"):
        st.rerun()


with _transforms_slot:
    # ---- Activity rename (a pre-mining transform; edited in a modal) ------
    # The committed map (from the dialog's Apply) drives mining. It folds into
    # the one hashable ``filter_spec`` and so rides that plumbing to every
    # view + export.
    rename_map: Dict[str, str] = dict(
        st.session_state.get("rename_map_applied", {}))
    try:
        _orig_acts = sorted(_activity_names(
            log_bytes, log_kind, csv_columns, file_hash))
    except Exception:
        _orig_acts = []
    _rn_label = (f"Rename activities ({len(rename_map)})"
                 if rename_map else "Rename activities…")
    if _orig_acts and st.button(_rn_label, width="stretch",
                                key="open_rename", icon=":material/edit:"):
        # A fresh editor key per open (seeded from the applied map), so a
        # prior open's cell edits never linger under the new one.
        st.session_state["rename_open_id"] = (
            st.session_state.get("rename_open_id", 0) + 1)
        _rename_dialog(
            _orig_acts, rename_map, st.session_state["rename_open_id"])
    if rename_map:
        st.caption(
            f"{len(rename_map)} activit"
            f"{'y' if len(rename_map) == 1 else 'ies'} renamed before mining.")
    _rename_spec = tuple(sorted(rename_map.items()))

    # ---- Log filters ------------------------------------------------------
    # Rename + filters both accumulate into ``_flt`` → ``filter_spec``.
    _flt: Dict[str, Any] = {}
    if rename_map:
        _flt["rename_map"] = _rename_spec
    # A filter tuned to one log's activity ranks means nothing on the next,
    # so loading a different log clears the toggle: filtering starts off.
    if st.session_state.get("_filter_log_fh") != file_hash:
        st.session_state["_filter_log_fh"] = file_hash
        st.session_state.pop("log_filter_on", None)

    # A one-click reduction from the cost screen sets this. Handled *here*,
    # before the checkbox exists, because that is the only place the widget
    # key may legally be dropped — inside the button press it is already
    # instantiated and assignment raises. Relying on the value=/restore slot
    # instead left the box unticked while its filter was in force, which is
    # precisely the mismatch that causes trouble later.
    _forced_on = bool(st.session_state.pop("_force_filter_on", False))
    if _forced_on:
        # Assign, don't drop-and-pass-value=. Session state outranks value=
        # and is what the frontend renders; dropping the key instead left the
        # server returning True (so the filter applied and its sliders
        # appeared) while the box itself still drew unticked, because the
        # widget id had not changed. Assignment is legal *here* — the widget
        # does not exist yet on this run — and illegal inside the button
        # press that set the flag, which is why the flag exists at all.
        st.session_state["log_filter_on"] = True

    # One control, not an expander wrapping a checkbox. Streamlit exposes no
    # open/closed state for an expander, so "switch filtering on when the
    # user opens the panel" cannot be detected — and opening a panel only to
    # tick the box inside it is two clicks for one intention. Making the
    # disclosure control the toggle collapses that to one: the section is
    # shut and filtering off, or open and filtering on.
    _filter_on = st.checkbox(
        ":material/filter_alt: Log filters", value=_rv("log_filter_on", False),
        key="log_filter_on",
        help="Pre-filter the log before mining — opening this switches "
             "filtering on. The range sliders have two handles — keep the "
             "most or the least frequent, or a band in the middle. Changing "
             "a filter re-mines. The filter is global: every view (Model, "
             "Scenarios, Family, Compare, Dashboards) and its exports work "
             "on the filtered log.",
    )
    # The controls live in a plain container so every ``_flt_exp.<widget>``
    # call below keeps working unchanged.
    _flt_exp = st.container()
    if _filter_on:
        try:
            (_f_acts, _f_dmin, _f_dmax,
             _f_ncases, _f_nev) = _log_filter_options(
                log_bytes, log_kind, csv_columns, _rename_spec, file_hash)
        except Exception as _f_exc:
            (_f_acts, _f_dmin, _f_dmax,
             _f_ncases, _f_nev) = [], None, None, 0, 0
            _flt_exp.warning(f"Could not read filter options: {_f_exc}")
        _filter_totals = (len(_f_acts), _f_ncases, _f_nev)
        _k = file_hash

        # The two one-click reductions from the cost screen. Both are plain
        # session entries naming what they selected, merged into the spec
        # here — see ``_quick_filter`` for why neither may live in a widget.
        _acap = st.session_state.get("_activity_cap")
        if _acap:
            _flt["activity_cap"] = tuple(_acap)
            _flt_exp.caption(
                f"One-click reduction: the {len(_acap):,} most frequent "
                "activities of the log as it stood when it was applied. It "
                "names those activities, so no later filter re-ranks them.")
            if _flt_exp.button("Remove the activity reduction",
                               key=f"flt_acapclear::{_k}", width="stretch"):
                st.session_state.pop("_activity_cap", None)
                st.rerun()

        # Activities by frequency rank — a two-handled range slider.
        if len(_f_acts) > 1:
            _na = len(_f_acts)
            _ar = _flt_exp.slider(
                "Activities by frequency rank", 1, _na,
                value=_rv(f"flt_arank::{_k}", (1, _na)),
                key=f"flt_arank::{_k}",
                help="Rank 1 = most frequent. Drag the ends to keep the most "
                     "frequent, the least frequent, or a middle band; the "
                     "full range keeps them all.")
            if tuple(_ar) != (1, _na):
                _flt["activity_ranks"] = (int(_ar[0]), int(_ar[1]))
        if _f_acts:
            _excl = _flt_exp.multiselect(
                "Exclude activities", options=sorted(_f_acts),
                default=_rv(f"flt_excl::{_k}", []),
                key=f"flt_excl::{_k}",
                help="Also drop these specific activities from every trace. "
                     "Sorted alphabetically.")
            if _excl:
                _flt["exclude_activities"] = tuple(sorted(_excl))
        # Attribute predicate (the ƒ language) — keep cases whose per-case
        # expression is true. Reuses the dashboards' formula grammar; placed
        # before the cycle-time / variant widgets so their populations reflect
        # it (attr_expr rides in _partial_spec, re-minting the variant widget).
        try:
            _attr_rows = _detect_family_attributes(
                log_bytes, log_kind, csv_columns,
                tuple(sorted(_flt.items())), file_hash)
        except Exception:
            _attr_rows = []
        _attr_labels = [
            (r["attribute"][len("case:"):] if r["attribute"].startswith("case:")
             else r["attribute"]) for r in _attr_rows]
        _attr_expr = _flt_exp.text_input(
            "Attribute filter (ƒ)",
            value=_rv(f"flt_attrexpr::{_k}", ""),
            key=f"flt_attrexpr::{_k}",
            placeholder='attr("Channel") == "Web" and duration() > 5',
            help=(
                "Keep cases whose per-case ƒ expression is true — the same "
                "grammar as a custom dashboard metric. Categorical attribute: "
                'attr("Name") == "Value" (or !=), OR-ed for a set. Numeric: '
                'attr("Name") > 500. Combine with and / or / not, and the '
                'functions duration(), count("Act"), contains("Act"), '
                "time_between(a, b). Leave empty to skip."),
        )
        if _attr_expr and _attr_expr.strip():
            from pm4py_ucm.algo.dashboards import compile_formula
            _c = compile_formula(
                _attr_expr, activities=tuple(_f_acts),
                attributes=tuple(_attr_labels))
            if not _c["ok"]:
                _flt_exp.error(f"ƒ error: {_c['error']}")
            else:
                _flt["attr_expr"] = _attr_expr.strip()
                if _c["unknown"]:
                    _flt_exp.caption(
                        "⚠ not in this log: " + ", ".join(_c["unknown"]))
        if _attr_labels:
            _flt_exp.caption("Attributes: " + ", ".join(sorted(_attr_labels)))
        # Date range — a two-handled slider over the log's own span (fewer
        # clicks than two calendars). Placed before the variant filter so the
        # variant count/coverage below can be recomputed on the date-narrowed
        # log.
        if _f_dmin and _f_dmax and _f_dmin != _f_dmax:
            _lo, _hi = date.fromisoformat(_f_dmin), date.fromisoformat(_f_dmax)
            _dr = _flt_exp.slider(
                "Date range", min_value=_lo, max_value=_hi,
                value=_rv(f"flt_date::{_k}", (_lo, _hi)),
                key=f"flt_date::{_k}",
                help="Drag the ends to restrict the time window.")
            if (isinstance(_dr, (list, tuple)) and len(_dr) == 2
                    and (_dr[0] != _lo or _dr[1] != _hi)):
                _flt["time_from"] = _dr[0].strftime("%Y-%m-%d 00:00:00")
                _flt["time_to"] = _dr[1].strftime("%Y-%m-%d 23:59:59")
                _tmode = _flt_exp.radio(
                    "Cases in the window", ["intersecting", "fully inside"],
                    horizontal=True, key=f"flt_tmode::{_k}",
                    help="'intersecting' keeps cases that overlap the window; "
                         "'fully inside' keeps only cases that start and end "
                         "within it.")
                _flt["time_mode"] = (
                    "traces_contained" if _tmode == "fully inside"
                    else "traces_intersecting")
        # End-to-end cycle time — a two-handled percentile band over per-case
        # duration (earliest start to latest completion). Needs a real time
        # span (else every case has the same/zero duration and the band is
        # meaningless).
        if _f_dmin and _f_dmax and _f_dmin != _f_dmax:
            _cyc = _flt_exp.slider(
                "Cycle-time percentile (case duration)", 0, 100,
                value=_rv(f"flt_cyc::{_k}", (0, 100)), step=1,
                key=f"flt_cyc::{_k}",
                help="Keep cases by end-to-end cycle time (earliest start to "
                     "latest completion; first to last event when the log "
                     "has no start timestamps). 0 = fastest, 100 = slowest. "
                     "Drag the left handle "
                     "in to drop the fastest cases, the right handle in to drop "
                     "the slowest, or pick a middle band — e.g. 0–10 keeps the "
                     "fastest 10% of cases, 90–100 the slowest 10%.")
            if (isinstance(_cyc, (list, tuple)) and len(_cyc) == 2
                    and tuple(_cyc) != (0, 100)):
                _flt["duration_pct"] = (int(_cyc[0]), int(_cyc[1]))
        # Variants by frequency rank — LAST, because the variant count and the
        # per-rank case coverage are recomputed on the log AFTER the activity +
        # date filters above (excluding an activity or narrowing the window
        # changes which traces, hence which variants, exist). The variant
        # widgets are keyed on a signature of those upstream filters, so
        # changing an upstream filter re-mints them (resetting to the full,
        # recomputed range) rather than leaving a now-out-of-range selection.

        # A one-click variant reduction from the cost screen. It rides in the
        # spec as a case selection frozen at the moment it was clicked (see
        # ``_apply_log_filters``), NOT as a value seeded into the slider
        # below: a rank range is relative to a population, so an activity
        # filter applied afterwards shrinks that population and re-reading
        # the cap against it silently widens the log back to every case.
        # Added before ``_partial_spec`` so the slider's own population — and
        # therefore its key — is computed on the already-reduced log.
        _vcap = st.session_state.get("_variant_cap")
        if _vcap:
            _flt["variant_cap"] = (int(_vcap[0]), int(_vcap[1]),
                                   _as_hashable(_vcap[2]))
            _flt_exp.caption(
                f"One-click reduction: the {int(_vcap[1]):,} most frequent "
                "variants of the log as it stood when it was applied. It "
                "keeps those cases, so filtering further cannot widen it.")
            if _flt_exp.button("Remove the variant reduction",
                               key=f"flt_vcapclear::{_k}", width="stretch"):
                st.session_state.pop("_variant_cap", None)
                st.rerun()

        _partial_spec = tuple(sorted(_flt.items()))
        try:
            _f_nvar, _f_vcum = _variant_filter_options(
                log_bytes, log_kind, csv_columns, _partial_spec, file_hash)
        except Exception as _v_exc:
            _f_nvar, _f_vcum = 0, ()
            _flt_exp.warning(f"Could not read variant options: {_v_exc}")
        # A two-handled range slider kept in sync with a "case coverage %" box.
        # The box is only meaningful when the low handle is at rank 1 (keeping
        # the *top* variants): it shows the share of CASES covered by variants
        # 1…hi, editing it snaps the slider so the top variants cover at least
        # that share, and moving the slider updates it. When the low handle
        # leaves rank 1 the box is blanked (a middle/least band has no "top
        # coverage").
        if _f_nvar > 1:
            _vsig = _arg_fingerprint(_partial_spec)
            _vrank_key = f"flt_vrank::{_k}::{_vsig}"
            _vpct_key = f"flt_vpct::{_k}::{_vsig}"
            # (A one-click reduction from the cost screen does NOT seed this
            # slider. It used to, and that is what made it evaporate: this
            # key embeds a fingerprint of the upstream filters, so applying
            # an activity reduction afterwards re-minted the key and the cap
            # was re-clamped to ``min(cap, variants-after-projection)``. When
            # the projection dropped the variant count below the cap that
            # clamp equalled the full range, the guard below dropped
            # ``variant_ranks`` from the spec, and every case the reduction
            # had removed came back. It now travels as ``variant_cap``.)
            # Both widgets are controlled purely via session_state (no
            # ``value=`` passed) so the callbacks can drive either one without
            # tripping Streamlit's "default value but also set via Session
            # State" warning — passing ``value=`` *and* mutating session_state
            # for the same key conflicts, and the mutation is then ignored
            # (which silently broke the slider→box direction). Seeded once per
            # (log, upstream-filter) signature. The box is seeded to ``None``
            # (blank + nullable float, its type inferred from the float
            # min/max/step) so it can be blanked when the low handle leaves
            # rank 1.
            if _vrank_key not in st.session_state:
                st.session_state[_vrank_key] = (1, _f_nvar)
            if _vpct_key not in st.session_state:
                st.session_state[_vpct_key] = None

            def _pct_to_hi(_pct: float) -> int:
                """Smallest 1-based rank whose cumulative coverage ≥ pct."""
                for _i, _c in enumerate(_f_vcum):
                    if _c >= _pct:
                        return _i + 1
                return _f_nvar

            def _sync_pct_from_slider():
                _lo, _hi = st.session_state[_vrank_key]
                st.session_state[_vpct_key] = (
                    _f_vcum[_hi - 1] if (_lo == 1 and _f_vcum) else None)

            def _sync_slider_from_pct():
                _p = st.session_state.get(_vpct_key)
                if _p is None:
                    return
                st.session_state[_vrank_key] = (1, _pct_to_hi(float(_p)))

            _vr = _flt_exp.slider(
                "Variants by frequency rank", 1, _f_nvar,
                key=_vrank_key, on_change=_sync_pct_from_slider,
                help="A variant is a distinct ordered activity sequence; "
                     "rank 1 = most frequent. Recomputed on the activity/date-"
                     "filtered log. The full range keeps them all.")
            _flt_exp.number_input(
                "…or top variants by case coverage (%)",
                min_value=0.0, max_value=100.0, step=0.5,
                key=_vpct_key, on_change=_sync_slider_from_pct,
                help="The share of (filtered) CASES covered by the most-"
                     "frequent variants (1…N). Typing a percentage snaps the "
                     "slider so those top variants cover at least that share; "
                     "moving the slider updates this. Blank when the low handle "
                     "is not at rank 1.")
            if tuple(_vr) != (1, _f_nvar):
                _flt["variant_ranks"] = (int(_vr[0]), int(_vr[1]))
    # Rename + filters combined. Assembled outside ``if _filter_on`` so a
    # rename with no filter still produces a spec (and re-mines).
    filter_spec = tuple(sorted(_flt.items()))
    _n_filters = len(_flt) - (1 if "rename_map" in _flt else 0)
    if _filter_on and _n_filters:
        _flt_exp.caption(
            f"{_n_filters} filter(s) active — the model is mined on the "
            "filtered log.")

# ---- Split by attribute (Model view) ----------------------------------------
# A button in the sidebar slot under the decomposition controls that opens
# a modal: the split advisor's suggestions with their rationale (computed
# on open, never on upload — the maintainer's choice), and the pick. The
# committed choice lives in the plain session key ``cfg_split_attr`` (no
# widget carries it any more), mirrored sticky so a project restore seeds
# it before this point and a run that stops early keeps it.
_split_choices = _split_attributes(log_bytes, log_kind, csv_columns,
                                   filter_spec, file_hash)
_split_opts = [_NONE_OPT] + list(_split_choices)
_sticky("cfg_split_attr", lambda: _NONE_OPT, options=_split_opts)
_sticky_save("cfg_split_attr")
_split_pick = st.session_state.get("cfg_split_attr", _NONE_OPT)
split_attribute: Optional[str] = (
    None if _split_pick == _NONE_OPT else _split_pick)


@st.dialog("Split by attribute", width="large")
def _split_dialog(choices: Dict[str, int], current: str, rows):
    st.caption(
        "For a log that mixes several processes — many services, products "
        "or case types in one file. With a split, the Model view mines "
        "**one model per value** of the attribute, each from its own "
        "cases, under a root map with one stub per value; the decomposition "
        "applies within each value, and every map's overlay comes from "
        "exactly its own cases. Mined as one, such a log gives maps that "
        "follow no real boundary. The Scenarios view keeps the single "
        "model. Categorical case attributes with 2 to "
        f"{_SPLIT_MAX_VALUES} values are offered.")
    if rows:
        top = rows[0]
        if top["verdict"] == "split":
            also = [r for r in rows[1:]
                    if r["verdict"] == "split" and not r["similar_to"]][:3]
            st.info(f"**Suggestion: split by `{top['attribute']}`** — this log "
                    f"{top['rationale']}."
                    + ("\n\nAlso separate along: "
                       + ", ".join(f"`{r['attribute']}` ({r['values']} values)"
                                   for r in also) + "."
                       if also else ""), icon=":material/call_split:")
        elif top["verdict"] == "split or family":
            good = [r for r in rows
                    if r["verdict"] != "weak" and not r["similar_to"]][:3]
            dupes = [r for r in rows if r["verdict"] != "weak" and r["similar_to"]]
            lines = "\n".join(f"- `{r['attribute']}` ({r['values']} values): "
                              f"{r['rationale']}" for r in good)
            st.info("**Candidates to split on** — or to compare as a "
                    "**family** in the Family view (a split shows one model "
                    f"per value side by side; a family compares them):\n{lines}"
                    + (f"\n\n{len(dupes)} more attribute"
                       f"{'s' if len(dupes) != 1 else ''} partition the cases "
                       "much like one of these (see every candidate)."
                       if dupes else ""),
                    icon=":material/call_split:")
        else:
            st.caption("**No split suggested**: no attribute separates this "
                       "log into different processes; the values share their "
                       "activities and behave alike.")
        with st.expander("Every candidate, with its evidence", expanded=False):
            st.caption(
                "*exclusive activities*: the share of the log's activities "
                "that occur under one value only — separate processes have "
                "separate vocabularies. *vocabulary per value*: how much of "
                "the alphabet an average value uses. *control flow*: how much "
                "the trace variant depends on the attribute (the partition "
                "advisor). *score*: the rank key — the gradient between "
                "candidates that share a verdict. Verdicts: **split** (separate processes), **split "
                "or family** (shared activities, routed differently: a split "
                "shows them side by side, a family compares them), **weak**. "
                "*similar to*: the better-ranked attribute this one partitions "
                "the cases like — a duplicate, not a second suggestion.")
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.caption("This log has no categorical case attribute with two or "
                   "more values to split on.")
    opts = [_NONE_OPT] + list(choices)
    if st.session_state.get("cfg_split_dlg_pick") not in opts:
        st.session_state["cfg_split_dlg_pick"] = (
            current if current in opts else _NONE_OPT)
    pick = st.selectbox(
        "Split by", opts, key="cfg_split_dlg_pick",
        format_func=lambda a: (a if a == _NONE_OPT
                               else f"{a} ({choices[a]} values)"),
        help="(none) mines the whole log as one model. Opens on the "
             "advisor's top candidate while no split is set.")
    b1, b2 = st.columns(2)
    if b1.button("Apply", type="primary", width="stretch", key="split_dlg_apply"):
        st.session_state["cfg_split_attr"] = pick
        st.session_state["_keep::cfg_split_attr"] = pick
        st.rerun()
    if b2.button("Cancel", width="stretch", key="split_dlg_cancel"):
        st.rerun()


_split_label = (f"Split by: {_split_pick} ({_split_choices[_split_pick]} values)"
                if split_attribute else "Split by attribute…")
if _split_slot.button(_split_label, width="stretch", key="open_split",
                      icon=":material/call_split:",
                      help="One model per value of a case attribute, for a "
                           "log that mixes several processes. Opens a window "
                           "with the advisor's suggestions and the choice.",
                      disabled=not _split_choices):
    try:
        _split_rows = _split_suggestions(log_bytes, log_kind, csv_columns,
                                         filter_spec, file_hash)
    except Exception:
        _split_rows = []
    # Seed the dialog's pick on every open: the committed choice, or — with
    # none set — the advisor's top distinct candidate, so Apply alone
    # takes the suggestion (the maintainer's request).
    _seed = _split_pick
    if _seed == _NONE_OPT:
        for _r in _split_rows:
            if _r["verdict"] == "weak" or _r["similar_to"]:
                continue
            _hit = next((k for k in _split_choices
                         if k == _r["attribute"] or k == f"case:{_r['attribute']}"),
                        None)
            if _hit:
                _seed = _hit
            break
    st.session_state["cfg_split_dlg_pick"] = _seed
    _split_dialog(_split_choices, _seed, _split_rows)

# ---- Cost screen: do not spend minutes on a log without asking -------------
# Runs before mining because that is the only moment the choice is still
# open. On a log with a large alphabet or near-unique cases the miner can
# run for minutes, or not finish: one 543k-event log with 274 activities
# did not complete in 900s. The screen is a single pass and its verdict is
# a *reason*, not an ETA — the statistics that rank logs correctly cannot
# time them (docs/miner_performance.md).
try:
    _profile, _risk = _screen_log(log_bytes, log_kind, csv_columns,
                                  filter_spec, file_hash)
except Exception as _read_exc:
    # This is the FIRST full parse of the upload. Anything the readers
    # cannot digest — an encoding, a delimiter, a mis-mapped column, a
    # damaged archive, an XES that is not one — surfaced here as a raw
    # traceback (redacted on Streamlit Cloud). Say what went wrong and
    # where to look, and stop before the views try the same parse again.
    _hints = {
        "csv": "Check the **CSV columns** mapping above (case, activity and "
               "timestamp), and that the file is a delimited text table. "
               "Comma, semicolon, tab and pipe delimiters and UTF-8 / "
               "UTF-16 / Windows-1252 encodings are detected automatically.",
        "xlsx": "Check the **Excel workbook columns** mapping above (case, "
                "activity and timestamp) and the worksheet. The sheet must "
                "be a table with one header row; dates may be Excel dates, "
                "text or serial numbers.",
        "parquet": "Check the **Parquet columns** mapping above (case, "
                   "activity and timestamp). The file must be a flat table "
                   "readable by pyarrow.",
        "zip": "The zip must hold one `.xes` or `.xes.gz` file (folders and "
               "Mac `__MACOSX` entries are ignored).",
        "xes": "The file must be an XES event log — plain `.xes`, `.xes.gz` "
               "or zipped. A CSV renamed `.xes`, or a truncated download, "
               "cannot be read.",
    }
    st.error(
        f"**Could not read `{_html_escape_min(log_name)}`.** "
        f"{type(_read_exc).__name__}: {_read_exc}\n\n"
        f"{_hints.get(log_kind, '')}",
        icon=":material/error:")
    with st.expander("Show technical details"):
        st.code(traceback.format_exc(), language="text")
    st.stop()
# Consent is keyed to the log and the filters — the two things the screen
# actually measures. The noise threshold is deliberately NOT part of it:
# it changes the mined tree, not the log's size or alphabet, so re-asking
# after every threshold nudge would send an already-consented user back to
# the gate instead of re-mining the log they already approved.
_screen_fp = _arg_fingerprint(file_hash, filter_spec)

# activities == cases == variants means every case is one distinct symbol:
# the tell-tale of an activity column pointing at the case id. Checked here
# rather than inside the gate below, because the gate is skipped once the
# user has consented to mine this log — which is exactly when a mis-mapped
# log would otherwise sail through showing plausible, wrong counts and no
# warning at all. The column selectors are seeded once per file hash, so a
# wrong choice is sticky for that file and re-loading it will not reset it.
_degenerate = (_profile.cases > 1
               and _profile.activities == _profile.cases
               == _profile.seq_variants)
if _degenerate:
    _cols_txt = ""
    if log_kind in _TABLE_KINDS and csv_columns:
        _cols_txt = (f" Currently reading case from `{csv_columns[0]}`, "
                     f"activity from `{csv_columns[1]}`.")
    st.error(
        f"**All three of activities, cases and sequences are "
        f"{_profile.cases:,}.** That almost always means the *activity "
        f"column is mapped to the case id* — each case then looks like a "
        f"unique one-step sequence, and every count below is wrong."
        f"{_cols_txt} Fix it under **Log source & columns** in the sidebar.",
        icon=":material/error:",
    )

if _risk.high and st.session_state.get("mine_ok_fp") != _screen_fp:
    st.subheader("Mine a Use Case Map model")
    _full = _profile
    if filter_spec:
        _full, _ = _screen_log(log_bytes, log_kind, csv_columns, (),
                               file_hash)

    def _of_total(now: int, total: int) -> str:
        if not filter_spec or total == now:
            return f"{now:,}"
        return f"{now:,} / {total:,}"

    g1, g2, g3, g4, g5, g6 = st.columns(6)
    g1.metric("Activities", _of_total(_profile.activities, _full.activities),
              help="Kept / original when a log filter is active.")
    g2.metric("Cases", _of_total(_profile.cases, _full.cases))
    g3.metric("Events", _of_total(_profile.events, _full.events))
    g4.metric("Variants",
              _of_total(_profile.seq_variants, _full.seq_variants),
              help="Distinct activity sequences — what drives mining cost.")
    # Nothing is mined yet, so these two have no value to report.
    g5.metric("Maps", "—")
    g6.metric("Nodes", "—")

    if filter_spec:
        st.caption(
            f"Filtered log keeps {_profile.cases / max(_full.cases, 1):.0%} "
            f"of cases and "
            f"{_profile.activities / max(_full.activities, 1):.0%} of "
            "activities.")

    # Which columns these counts were read from. Shown because every number
    # on this panel is only as good as the mapping, and a wrong mapping is
    # otherwise invisible -- it produces plausible-looking counts.
    if log_kind in _TABLE_KINDS and csv_columns:
        st.caption(
            f"Read from — case: `{csv_columns[0]}` · "
            f"activity: `{csv_columns[1]}` · timestamp: `{csv_columns[2]}`"
            f"{_csv_start_caption(csv_columns, _late)}. "
            "Change these under **Log source & columns** in the sidebar."
        )

    # (The degenerate-mapping check runs above, outside this gate, so it is
    # not silenced once the user has consented to mine this log.)
    st.warning(_risk.reason, icon=":material/hourglass_top:")
    st.markdown(
        "**Reducing the log is the only remedy that keeps the model "
        "usable.** Faster miner settings exist, but on logs like this one "
        "they return a model with every activity and no control flow, "
        "which leaves nothing to cluster or synthesize scenarios from. "
        "Use the sidebar's **Log filter**:\n\n"
        "* **Activities by frequency rank** — drops rare activities. They "
        "disappear from the model entirely, and the alphabet shrinks.\n"
        "* **Trace variants by frequency rank** — keeps every activity but "
        "drops rare behaviour. This is usually the bigger win, because the "
        "number of distinct sequences is what drives the cost.\n\n"
        "The counts above update as you filter, so you can see what a "
        "reduction buys before committing to it."
    )

    # One-click reductions for the two conditions that trip the screen. They
    # write into the sidebar's own filter widgets rather than a private
    # setting, so the choice is visible where filters live, survives a
    # refresh, and travels with an exported project.
    def _quick_filter(**spec) -> None:
        # Merge onto the filters already in force, never replace them. Two
        # reasons, and the second is not obvious: the variant slider's key
        # embeds a fingerprint of the *upstream* filters, so seeding it from
        # a spec that omits an active activity filter writes the value under
        # a key the live widget never reads — the variant reduction silently
        # does nothing, and the activity one is dropped from the spec that
        # gets re-seeded. Applying "keep 50 activities" then "keep 2000
        # variants" is exactly that case, and it reverted the alphabet.
        merged = {k: v for k, v in (tuple(p) for p in (filter_spec or ()))}
        merged.update(spec)
        pr = dict(st.session_state.get("_project_restore") or {})
        # ONE RULE FOR BOTH REDUCTIONS, and every bug in this gate came from
        # breaking it: a one-click reduction records *what it selected* in a
        # plain session entry, and never lives in a widget.
        #
        # Two independent reasons, each of which bit once:
        #   * a rank range is relative to a population, and any other filter
        #     moves that population — re-reading "the top 2,000 variants"
        #     after an activity reduction selected every remaining variant,
        #     so the cases it had dropped came back;
        #   * Streamlit owns widget state and may discard it on a rerun that
        #     changes nothing — answering the replay prompt was enough to
        #     reset the activity slider to its full range, which put the
        #     whole alphabet back.
        # Session entries we own are immune to the second, and naming the
        # selection is immune to the first.
        if "variant_ranks" in spec:
            _lo, _hi = spec["variant_ranks"]
            # ``base`` is this click's other filters, minus the rename
            # (already applied before it) and minus any earlier cap (so it
            # cannot nest).
            _base = tuple(sorted(
                (k, v) for k, v in merged.items()
                if k not in ("variant_ranks", "variant_cap", "rename_map")))
            st.session_state["_variant_cap"] = (int(_lo), int(_hi), _base)
        if "activity_ranks" in spec:
            _lo, _hi = spec["activity_ranks"]
            # Ranked on the log the gate is quoting — i.e. with the filters
            # already in force, including a variant reduction applied a
            # moment ago ("the 50 most frequent activities of 224").
            _ranked = _ranked_activities(
                log_bytes, log_kind, csv_columns,
                tuple(sorted(
                    (k, v) for k, v in merged.items()
                    if k != "activity_ranks")),
                file_hash)
            st.session_state["_activity_cap"] = tuple(_ranked[_lo - 1:_hi])
        merged.pop("variant_ranks", None)
        merged.pop("activity_ranks", None)
        _seed = {k: v for k, v in merged.items()
                 if k not in ("variant_cap", "activity_cap")}
        _apply_filter_spec_to_state(tuple(sorted(_seed.items())), file_hash,
                                    pr)
        # ``pr`` reaches widgets through value=/default=, which Streamlit
        # honours only on a widget's *first* render — after that the session
        # key wins and the restored value is ignored. Assigning the key
        # instead is refused outright ("cannot be modified after the widget
        # ... is instantiated"), since these run inside a button press, after
        # the sidebar has rendered. Dropping the key is the way through: the
        # next run rebuilds the widget as if fresh, so value= applies. It is
        # the same idiom this file already uses to clear the filter toggle
        # when a different log is loaded.
        for _key in pr:
            st.session_state.pop(_key, None)
        st.session_state["_project_restore"] = pr
        # The filter toggle travels as a plain flag rather than through the
        # restore slot: it renders every run, so value= is ignored. Assigning
        # a plain key here is legal; the sidebar consumes it before building
        # the checkbox.
        st.session_state["_force_filter_on"] = True
        # Deliberately NOT consenting to mine here. The re-run re-screens the
        # reduced log: if it now passes both thresholds the gate does not
        # appear and mining just proceeds, and if the *other* condition is
        # still tripped the gate returns to offer that one too.
        st.rerun()

    _quick: List = []
    if _profile.seq_variants > 2500:
        _quick.append((
            f"Keep the 2,000 most frequent variants "
            f"(of {_profile.seq_variants:,})",
            dict(variant_ranks=(1, 2000)),
        ))
    if _profile.activities > 60:
        _quick.append((
            f"Keep the 50 most frequent activities "
            f"(of {_profile.activities:,})",
            dict(activity_ranks=(1, 50)),
        ))
    st.checkbox(
        "Skip replay-based metrics for this log",
        key="auto_metrics_off",
        help="Coverage and traversal counts require replaying the log "
             "against the mined model, which is a second cost on top of "
             "mining. Leave this on for a first look; the metrics can be "
             "turned back on afterwards.",
    )

    # Every way forward on one row, all weighted the same: the reductions
    # are not lesser options than mining as-is, and on a log this size they
    # are usually the better one. A grey secondary button beside a primary
    # would say the opposite.
    _acts = _quick + [(("Mine using my filters"), None)]
    _cols = st.columns(len(_acts))
    for _i, (_label, _spec) in enumerate(_acts):
        _help = ("Apply this to the sidebar's Log filters, then re-check "
                 "the log." if _spec else
                 "Mine the log as currently filtered — adjust the sidebar's "
                 "Log filters first if you want to reduce it further.")
        # Key on what the button *does*, never on its position. The row's
        # membership changes between renders — once a reduction is applied
        # its button drops out — so an index key silently re-points at a
        # different action, and the click that follows is attributed to
        # whatever now occupies that slot rather than to the button pressed.
        _key = ("gate_mine" if _spec is None
                else "gate_quick_" + "_".join(sorted(_spec)))
        if _cols[_i].button(_label, key=_key, type="primary",
                            width="stretch", help=_help):
            if _spec is None:
                st.session_state["mine_ok_fp"] = _screen_fp
                st.rerun()
            _quick_filter(**_spec)

    if len(_quick) > 1:
        st.caption(
            "Both reductions apply here. Either one re-checks the log "
            "afterwards, so you can apply the second as well before mining.")
    elif _quick:
        st.caption(
            "The reduction appears in the sidebar's **Log filters**, and "
            "mining starts once the log is under the thresholds.")
    st.stop()

# ---- Replay gate: metrics cost a second pass over the log ------------------
# The model itself is cheap once mined; the replay-based metrics (coverage,
# traversal counts) are a separate pass that on a big log dominates
# everything. Unlike mining, its cost *can* be measured — replay is close
# to linear in cases — so this probes rather than guesses, and only asks
# when the answer is "this will take a while". Most logs finish inside the
# 5s probe and are never interrupted.
# Removing infrequent paths needs the same replay (of the unpruned tree) to
# know how often each branch is walked, so it goes through the same gate. The
# estimate below times that unpruned tree, which is the costly one.
_metrics_wanted = _wants_traversal(overlay_nodes, overlay_edges)
_replay_wanted = _metrics_wanted or bool(prune_spec_wanted)
# What the replay is for, named in the prompts below so a user who only
# asked to remove infrequent paths is not told about "metrics".
_replay_needs = []
if _metrics_wanted:
    _replay_needs.append("the replay-based metrics (coverage, traversal "
                         "counts)")
if prune_spec_wanted:
    _replay_needs.append("the removal of infrequent paths")
_replay_what = " and ".join(_replay_needs)
_replay_what_single = (len(_replay_needs) == 1 and not _metrics_wanted)
_replay_fp = _arg_fingerprint(file_hash, filter_spec, noise_threshold)
_replay_state = st.session_state.get("replay_choice")
_replay_choice = (_replay_state.get("choice")
                  if isinstance(_replay_state, dict)
                  and _replay_state.get("fp") == _replay_fp else None)
# The pre-mining screen's opt-out is a standing "no" until revisited here.
if _replay_choice is None and st.session_state.get("auto_metrics_off"):
    _replay_choice = "drop"
_replay_ok = False

if _replay_wanted and split_attribute:
    # The estimate below times a replay on the whole-log model, which a
    # split never runs: each case is replayed on its own value's model.
    _replay_ok = True
elif _replay_wanted:
    if _replay_choice == "go":
        _replay_ok = True
    elif _replay_choice in ("drop", "postpone"):
        # (C) Metrics were switched off, and a metric now needs them. Remind
        # with the estimate rather than silently showing empty counts.
        _est = _replay_estimate(log_bytes, log_kind, csv_columns,
                                noise_threshold, filter_spec, file_hash)
        _c1, _c2 = st.columns([3, 2])
        _c1.info(
            f"{_replay_what[0].upper() + _replay_what[1:]} "
            f"{'is' if _replay_what_single else 'are'} off for this log: "
            f"{'it needs' if _replay_what_single else 'they need'} a replay "
            "of the log on the model, which should take about "
            f"**{_est['estimated_total_s']:.0f}s**.",
            icon=":material/query_stats:")
        if _c2.button("Run the replay now", key="replay_now",
                      width="stretch"):
            st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                 "choice": "go"}
            st.session_state["auto_metrics_off"] = False
            st.rerun()
        if _c2.button("Leave it off", key="replay_leave_off",
                      width="stretch"):
            st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                 "choice": "drop"}
            st.rerun()
    else:
        # (B) Undecided: measure before asking. A completed probe means the
        # real run is about as quick, so it proceeds without interrupting.
        _est = _replay_estimate(log_bytes, log_kind, csv_columns,
                                noise_threshold, filter_spec, file_hash)
        if _est["complete"]:
            _replay_ok = True
            st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                 "choice": "go"}
        else:
            _mins = _est["estimated_total_s"] / 60.0
            _pretty = (f"{_est['estimated_total_s']:.0f} seconds"
                       if _mins < 1.5 else f"about {_mins:.0f} minutes")
            st.warning(
                f"Replaying this log on the model is estimated to "
                f"take **{_pretty}** "
                f"(measured on {_est['sampled_cases']:,} of "
                f"{_est['total_cases']:,} cases). Roughly "
                f"{_est['noise_rate'] * 100:.0f}% of the sampled cases did "
                "not fit the model. The model below is already mined — the "
                f"replay is only needed for {_replay_what}. Time metrics "
                "such as sojourn are read straight from the log and are "
                "computed either way.",
                icon=":material/timer:")
            _b1, _b2, _b3 = st.columns(3)
            if _b1.button("Run the replay", width="stretch",
                          key="replay_go"):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "go"}
                st.rerun()
            if _b2.button("Skip the replay", width="stretch",
                          key="replay_drop",
                          help="Leave out what needs it (the replay-based "
                               "metrics, the removal of infrequent paths). "
                               "The model, scenarios and exports all still "
                               "work."):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "drop"}
                st.rerun()
            if _b3.button("Not now", width="stretch", key="replay_later",
                          help="Skip for the moment. You will be asked "
                               "again when something needs the replay."):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "postpone"}
                st.rerun()

# The pruning actually in force: it needs the replay. A split model and the
# Family / Compare models are pruned too, each from its own cases.
prune_spec: Tuple = prune_spec_wanted if _replay_ok else ()

# ---- Mine UCM (for Model tab) ----------------------------------------------
try:
    with st.status("Mining UCM...", expanded=True) as status:
        if (prune_spec and not split_attribute
                and st.session_state.get("_prune_warm_fp") != _replay_fp):
            # The unpruned tree's replay, with progress: _pruned_tree needs
            # it and, being cached, cannot report progress itself. Once per
            # log + filter + noise threshold in a session, not on every
            # rerun: even as a cache hit this call unpickles the whole parse
            # table, which grows with the log, only to throw it away.
            status.update(label="Replaying the log to measure each path...")
            _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                         filter_spec, file_hash,
                         _progress=_ProgressUI(status), prune_spec=())
            st.session_state["_prune_warm_fp"] = _replay_fp
        # The replay table is shared with the Scenarios view: both need
        # the same parses, and on a big log that is the dominant cost.
        # Built only when something will actually consume it.
        _shared_parses = (
            _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                         filter_spec, file_hash,
                         _progress=_ProgressUI(status),
                         prune_spec=prune_spec)
            if _replay_ok and _metrics_wanted and not split_attribute
            else None
        )
        if split_attribute:
            mined = _mine_split(
                log_bytes, log_kind, csv_columns, split_attribute,
                decomposition_spec, resource_attribute,
                effective_min_support, noise_threshold,
                overlay_nodes, overlay_edges,
                file_hash, filter_spec,
                _status=status,
                _progress=_ProgressUI(status),
                prune_spec=prune_spec,
                cost_columns=cost_columns,
            )
        else:
            mined = _mine(
                log_bytes, log_kind, csv_columns,
                decomposition_spec, resource_attribute,
                effective_min_support, noise_threshold,
                overlay_nodes, overlay_edges,
                file_hash, filter_spec,
                compute_traversal=_replay_ok,
                _status=status,
                _parses=_shared_parses,
                _progress=_ProgressUI(status),
                prune_spec=prune_spec,
                cost_columns=cost_columns,
            )
        status.update(label="Done.", state="complete")
except Exception as exc:
    st.error(f"Mining failed: {type(exc).__name__}: {exc}")
    with st.expander("Show technical details"):
        st.code(traceback.format_exc(), language="text")
    st.stop()

# ---- Family staleness, hoisted out of the Family view ----------------------
# V3 rendered every tab body on every rerun, so the Family tab's
# staleness check ran even while you were looking at Compare. V4 renders
# one view at a time, so the half of that check which depends on
# always-rendered sidebar settings has to run out here — otherwise
# changing the noise threshold while on Compare would leave it showing a
# family mined with the old one.
#
# Only that half: the family-specific settings (attributes, min cases,
# bins) live inside the Family view and cannot change while you are
# elsewhere, so the Family view keeps its own full-fingerprint check.
# ``family_fp`` is deliberately left in place — the Family view compares
# against it to tell "settings changed, re-mine" apart from "nothing
# mined yet".
_family_base_fp = _arg_fingerprint(
    file_hash, log_kind, csv_columns, noise_threshold, decomposition_spec,
    resource_attribute, effective_min_support, overlay_nodes, overlay_edges,
    filter_spec,
    # The replay decision changes what a family contains (per-cell traversal
    # counts present or absent), so a family mined under the old answer must
    # not read as fresh after the answer changes.
    _replay_ok,
    # Every cell is pruned with the sidebar's Infrequent paths settings.
    prune_spec,
)
if st.session_state.get("family_base_fp") not in (None, _family_base_fp):
    st.session_state.pop("family_result", None)
st.session_state["family_base_fp"] = _family_base_fp

# ---- Rail: the log card and the VIEWS list ---------------------------------
_VIEWS = ["Model", "Scenarios", "Family", "Compare", "Dashboards"]
# Display only — see the radio below.
_VIEW_ICONS = {
    "Model": ":material/route:",
    "Scenarios": ":material/movie:",
    "Family": ":material/groups:",
    "Compare": ":material/balance:",
    "Dashboards": ":material/insights:",
}

with st.sidebar:
    st.markdown("---")
    _n_attrs = 0
    try:
        _n_attrs = len(_detect_family_attributes(
            log_bytes, log_kind, csv_columns, filter_spec, file_hash))
    except Exception:
        # Attribute detection is best-effort context for the log card;
        # a log without usable case attributes is normal, and a failure
        # here must never stop the app from rendering.
        pass
    _chips = ""
    if resource_attribute:
        _chips += (f'<span class="pm-log__chip">{_html_escape_min(resource_attribute)}'
                   f' ✓</span>')
    _chips += (f'<span class="pm-log__chip pm-log__chip--n">{_n_attrs} case '
               f'attr{"s" if _n_attrs != 1 else ""}</span>')
    st.markdown(
        f'<div class="pm-log">'
        f'<div class="pm-log__name">{_html_escape_min(log_name)}</div>'
        f'<div class="pm-log__meta">{mined["n_cases"]:,} cases &nbsp;·&nbsp; '
        f'{mined["n_events"]:,} events</div>'
        f'<div class="pm-log__chips">{_chips}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    st.subheader(":material/preview: Views")
    # A view switch requested from elsewhere in the page (Pin to
    # dashboard) arrives as `goto_view` and is consumed HERE, before the
    # radio exists. Streamlit forbids writing a widget's own key once the
    # widget has been instantiated, and every such request comes from a
    # control rendered *below* this one — so the request cannot be the
    # key itself, and it cannot be applied any later than this.
    if "goto_view" in st.session_state:
        _requested = st.session_state.pop("goto_view")
        if _requested in _VIEWS:
            st.session_state["view"] = _requested
    _view = st.radio(
        "Views", _VIEWS, label_visibility="collapsed", key="view",
        # ``format_func`` decorates the label without touching the value, so
        # ``_view`` stays "Model" / "Scenarios" / … for the comparisons
        # below, for ``goto_view``, and for ``active_view`` in a saved
        # project — old projects included.
        format_func=lambda _v: f"{_VIEW_ICONS.get(_v, '')} {_v}".strip(),
    )

    # ---- Project — save the whole session (see docs/sessions.md) ----------
    # Gather the current settings into the registry-validated config and offer
    # two downloads: a small settings file (config only) and a self-contained
    # bundle (config + the event log). Loading a project to *resume* is the
    # next step; here we only save/share.
    _proj_exp = st.expander("Project", expanded=False,
                            icon=":material/save:")
    # The dashboards snapshot is produced by the bridge in the main area (always
    # mounted); the Save UI just reads it.
    _dash_snapshot = (st.session_state.get("dashboards_snapshot")
                      if _BRIDGE_OK else None)
    try:
        _proj_values = {
            "noise_threshold": float(noise_threshold),
            "min_support": float(min_support),
            "notation": style,
            "decomposition": decomposition_spec,
            "split_attribute": split_attribute,
            # What the controls ask for, not what is in force: a replay the
            # user declined must not erase the setting from the project.
            "prune_min_cases": int(prune_spec_wanted[0]
                                   if prune_spec_wanted else 0),
            "prune_min_share": float(prune_spec_wanted[1]
                                     if prune_spec_wanted else 0.0),
            # The checkbox itself, so it survives both thresholds at 0.
            "prune_drop_cases": bool(_prune_drop),
            "resource_attribute": resource_attribute,
            # The hand-over section: mined this session, and its picture's
            # settings (sticky mirrors, since the widgets only render in
            # the Model view).
            "handover_mined": bool(st.session_state.get(
                _handover_flag(file_hash))),
            "handover_colour": str(_sticky_get("ho_colour", "count")),
            "handover_min_count": int(_sticky_get("ho_min", 1) or 1),
            # The cost columns as chosen (an empty list is "none"), and
            # the currency label.
            "cost_columns": list(cost_columns),
            "currency": currency,
            # The picks, not the replay-off fallbacks — see the comment at
            # the opt-out checkbox.
            "overlay_nodes": list(overlay_nodes_picked),
            "overlay_edges": list(overlay_edges_picked),
            "overlay_replay": bool(replay_enabled),
            "overlay_heatmap": bool(overlay_heatmap),
            "overlay_heatmap_scope": overlay_heat_scope,
            "filter_spec": filter_spec,
            "csv_columns": list(csv_columns) if csv_columns else None,
            "scenario_strategy": st.session_state.get(
                "cond_strategy", "variant"),
            "scenario_group_name": st.session_state.get(
                "cfg_group_name", "MinedScenarios"),
            "scenario_max_loop_iterations": int(st.session_state.get(
                "cfg_scn_max_loop", 2)),
            "scenario_decision_tree_max_depth": int(st.session_state.get(
                "cfg_scn_dt_depth", 3)),
            # Simulation highlight. Read through the sticky mirror: this
            # gather runs in the sidebar on every view, and the Simulation
            # widgets only exist while the Scenarios view is rendered.
            "simulation_mode": _sticky_get("sim_mode", "coverage"),
            "simulation_scenarios": list(
                _sticky_get("sim_cov_picks", []) or []),
            "simulation_a": _sticky_get("sim_a", None),
            "simulation_b": _sticky_get("sim_b", None),
            "family_attrs": list(st.session_state.get("cfg_family_attrs", [])),
            # Read the sticky mirror, not the raw widget keys: those are
            # garbage collected while the Family view isn't the active one, so
            # saving from another view would otherwise capture the defaults.
            "family_min_cases": int(_sticky_get("cfg_family_min_cases", 10)),
            "family_max_values": int(_sticky_get("cfg_family_max_values", 8)),
            "family_bins": int(_sticky_get("cfg_family_bins", 4)),
            "family_include_values": st.session_state.get(
                "cfg_family_include_values"),
            "family_dedup": bool(st.session_state.get(
                "cfg_family_dedup", False)),
            "compare_a": st.session_state.get("cmp_cell_a"),
            "compare_b": st.session_state.get("cmp_cell_b"),
            "active_view": st.session_state.get("view", "Model"),
        }
        _proj_source = ("sample"
                        if log_name in {p.name for p in samples}
                        else "upload")
        _proj_doc = _sessions.ProjectDoc(
            log=_sessions.LogRef(
                source=_proj_source, name=log_name, kind=log_kind,
                sha256=file_hash,
                csv_columns=list(csv_columns) if csv_columns else None),
            config=_sessions.collect(_proj_values),
            dashboards=_dash_snapshot,
            app_version=_version)
        _proj_stem = _safe_download_name(Path(log_name).stem or "project", "")
        _proj_exp.download_button(
            "⬇ Save settings", data=_sessions.save_settings(_proj_doc),
            file_name=f"{_proj_stem}.ucmproj.json",
            mime="application/json", width="stretch",
            help="The configuration only — small and shareable (no event "
                 "data). On resume you re-supply the log.")
        _proj_exp.download_button(
            "⬇ Save project bundle",
            data=_sessions.save_bundle(_proj_doc, log_name, log_bytes),
            file_name=f"{_proj_stem}.ucmproj.zip",
            mime="application/zip", width="stretch",
            help="Everything, including the event log — self-contained and "
                 "one-click to resume, but it ships the data.")
        # What the save will carry for dashboards, so it's clear they travel
        # with the project — and a manual refresh in case the user just edited
        # them (island edits don't trigger a Streamlit rerun on their own).
        if _BRIDGE_OK:
            _dash_regs = ((_dash_snapshot or {}).get("registry") or {}).get(
                "dashboards") or []
            if _dash_regs:
                _dash_w = sum(len(d.get("specs") or []) for d in _dash_regs)
                _proj_exp.caption(
                    f"Includes **{len(_dash_regs)}** dashboard"
                    f"{'s' if len(_dash_regs) != 1 else ''} "
                    f"({_dash_w} widget{'s' if _dash_w != 1 else ''}).")
            else:
                _proj_exp.caption("No saved dashboards yet — build one in the "
                                  "**Dashboards** view to include it.")
            if _proj_exp.button("↻ Refresh dashboards from browser",
                                width="stretch",
                                help="Re-read the Dashboards view's current "
                                     "widgets before saving."):
                st.session_state["dash_bridge_nonce"] = int(
                    st.session_state.get("dash_bridge_nonce", 0)) + 1
                st.rerun()
        # ---- Export the analysis as a runnable Python pipeline ------------
        # A deterministic emit of the session config to public-API calls, so a
        # GUI analysis becomes an automatable, version-controllable script that
        # faithfully replays it (see docs/code_export.md).
        _proj_exp.markdown("---")
        _proj_exp.caption("**Export as Python** — a runnable pipeline that "
                          "reproduces this analysis.")
        # All three on by default — the emitted pipeline reproduces the whole
        # analysis; a section the session didn't use simply no-ops at runtime.
        _exp_scn = _proj_exp.checkbox(
            "Include scenario synthesis", value=True, key="codegen_scenarios",
            help="Adds the executable-scenario pipeline (re-mines — slower).")
        _exp_fam = _proj_exp.checkbox(
            "Include model family", value=True, key="codegen_family",
            help="Adds the per-attribute family + umbrella + statistics "
                 "report pipeline (skipped at runtime if no family attributes).")
        _exp_dash = _proj_exp.checkbox(
            "Include dashboards", value=True, key="codegen_dashboards",
            help="Renders each saved dashboard to a self-contained interactive "
                 "HTML file (a no-op if the project has no dashboards).")
        # One click → both flavours in a zip: the runnable .py and the
        # interactive tutorial .ipynb.
        _cg_kw = dict(include_scenarios=_exp_scn, include_family=_exp_fam,
                      include_dashboards=_exp_dash)
        _cg_buf = io.BytesIO()
        with zipfile.ZipFile(_cg_buf, "w", zipfile.ZIP_DEFLATED) as _cg_zip:
            _cg_zip.writestr(f"{_proj_stem}_pipeline.py",
                             _sessions.generate_script(_proj_doc, **_cg_kw))
            _cg_zip.writestr(f"{_proj_stem}_pipeline.ipynb",
                             _sessions.generate_notebook(_proj_doc, **_cg_kw))
        _proj_exp.download_button(
            "⬇ Export Python (.py + .ipynb)", data=_cg_buf.getvalue(),
            file_name=f"{_proj_stem}_pipeline.zip", mime="application/zip",
            width="stretch",
            help="A zip with both a runnable .py script (automatable, a faithful "
                 "replay of this session) and an interactive tutorial notebook "
                 "that runs each step and shows the result inline.")
        _proj_exp.caption("Resume a saved project from the **log source** "
                          "area (top of the page).")
    except Exception as _proj_exc:  # never let this break the rail
        _proj_exp.warning(f"Project save unavailable: {_proj_exc}")

# ---- Views -----------------------------------------------------------------
st.markdown(
    f'<div class="pm-viewhead">{_view}</div>', unsafe_allow_html=True,
)

# ===== Model view ==========================================================
if _view == "Model":
    st.subheader("Mine a Use Case Map model")
    st.caption(
        "Inductive-mine a Use Case Map (UCM) from the loaded event log, "
        "preview it in UCM or BPMN notation (click a stub to navigate its "
        "sub-maps), and download the vector SVG, a raster PNG, or the "
        "jUCMNav `.jucm`. Synthesize executable scenarios and mine "
        "attribute-partitioned model families in the other views. "
        f"{_version_text} — by [Daniel Amyot](https://damyot.github.io/), "
        "University of Ottawa, Canada."
    )
    # Activities / cases / events read "selected / total" when a log filter
    # is active (so the effect of a filter is visible at a glance), and just
    # the count otherwise. Notation and decomposition are in the diagram
    # caption below, so the row now spends its width on these counts.
    def _now_total(now: int, idx: int) -> str:
        if _filter_totals is not None:
            return f"{now:,} / {_filter_totals[idx]:,}"
        return f"{now:,}"

    # Sequence variants stay on the row after mining. They are the number
    # that explains the cost the screen warned about, so dropping them the
    # moment mining finishes hides the one figure a user would check when
    # deciding whether to filter and re-mine. Cached, so this is free.
    _post_profile, _ = _screen_log(log_bytes, log_kind, csv_columns,
                                   filter_spec, file_hash)

    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric(
        "Activities", _now_total(mined["n_activities"], 0),
        help="Selected / total when a log filter is active, else the count.")
    m2.metric("Cases", _now_total(mined["n_cases"], 1))
    m3.metric("Events", _now_total(mined["n_events"], 2))
    m4.metric(
        "Variants", f"{_post_profile.seq_variants:,}",
        help="Distinct activity sequences in the log being mined — what "
             "drives mining cost. Filter the log to bring it down.")
    m5.metric("Maps", mined["n_maps"])
    m6.metric("Nodes", mined["n_nodes"])

    # Every count above is only as good as the column mapping, and a wrong
    # mapping yields plausible numbers rather than an error — so keep the
    # mapping visible here, not only on the pre-mining screen.
    if log_kind in _TABLE_KINDS and csv_columns:
        st.caption(
            f"Read from — case: `{csv_columns[0]}` · "
            f"activity: `{csv_columns[1]}` · timestamp: `{csv_columns[2]}`"
            f"{_csv_start_caption(csv_columns, _late)}."
        )

    # The cost picture from the log's own cost columns: what each performer
    # (component) costs, beside the overlay's per-activity cost_* metrics.
    if cost_columns and resource_attribute.strip() and not split_attribute:
        _cost_attr = (resource_attribute.replace(",", " ").split() or [""])[0]
        try:
            _cost_rows = _cost_by_performer(
                log_bytes, log_kind, csv_columns, filter_spec, file_hash,
                cost_columns, _cost_attr)
        except Exception:
            _cost_rows = {}
        if _cost_rows:
            _cost_total = sum(v["total"] for v in _cost_rows.values())
            with st.expander(
                    f"Costs by performer — {_cost_total:,.2f}"
                    f"{' ' + currency if currency else ''} in all",
                    expanded=False, icon=":material/payments:"):
                st.caption(
                    f"The sum of `{'`, `'.join(cost_columns)}` per event, by "
                    f"`{_cost_attr}`. Share = the performer's part of the "
                    "log's total cost; the per-event figures are the mean, "
                    "median and P90 cost of one execution.")
                _cost_df = pd.DataFrame([
                    {"Performer": k, "Total": v["total"], "Share": v["share"],
                     "Events": v["n"], "Cases": v["cases"],
                     "Mean per event": v["mean"], "Median": v["median"],
                     "P90": v["p90"]}
                    for k, v in sorted(_cost_rows.items(),
                                       key=lambda kv: -kv[1]["total"])])
                st.dataframe(
                    _cost_df.style.format({
                        "Total": "{:,.2f}", "Mean per event": "{:,.2f}",
                        "Median": "{:,.2f}", "P90": "{:,.2f}",
                        "Share": "{:.1%}"}),
                    hide_index=True, width="stretch",
                    height=min(400, 38 + 35 * len(_cost_df)))

    # What the replay-based counts describe. Shown right under the counts
    # they qualify, so the coverage is read together with the numbers.
    _split_info = mined.get("split")
    if _split_info:
        st.caption(
            f"Split by `{_split_info['attribute']}`: "
            f"{_split_info['values']:,} values, one model each, mined from "
            "its own cases. The root map has one stub per value, with its "
            "number of cases; click a stub to open that value's model. "
            f"Largest map: {_split_info['largest_map']:,} elements. "
            "Change it under **Decomposition** in the sidebar.")
    _fit_note(mined.get("fit"))
    _prune_note(mined.get("prune"))
    if prune_spec_wanted and not prune_spec:
        st.caption(
            ":material/content_cut: **Infrequent paths** are not removed "
            "while the replay is off: finding them needs the replay "
            "offered above.")

    # SVG is the default on-screen render: vector, crisp at any zoom, with
    # selectable text, and cheap (0.1–0.4 s even for a decomposed stack).
    # PNG is no longer rendered proactively — it is a download prepared on
    # demand below.
    # Heat-map render settings, shared by the SVG (on-screen + download) and
    # the PNG so all three agree. Only drives anything when the checkbox is on
    # and the relevant overlay layer has a metric.
    _heat_kwargs = _model_heat_kwargs()
    _heat_tag = (
        f"h{int(bool(overlay_heatmap))}g{int(bool(overlay_heatmap_global))}"
        f"{_heat_kwargs['node_metric'] or ''}{_heat_kwargs['edge_metric'] or ''}"
    )
    try:
        with st.spinner(f"Rendering {notation} diagram..."):
            _svg = _render_svg_cached(mined["jucm"], style, currency=currency,
                                      **_heat_kwargs)
        _svg_err = None
    except Exception as _exc:
        _svg = None
        _svg_err = f"{type(_exc).__name__}: {_exc}"

    if _svg is not None:
        _svg_viewer(_svg, height=620)
        _heat_caption = ""
        if overlay_heatmap and (overlay_nodes or overlay_edges):
            _heat_bits = []
            if overlay_nodes:
                _heat_bits.append(f"activities by **{overlay_nodes[0]}**")
            if overlay_edges:
                _heat_bits.append(f"edges by **{overlay_edges[0]}**")
            _heat_caption = (
                " Heat-map on: " + " and ".join(_heat_bits)
                + (" (whole-model scale; " if overlay_heatmap_global
                   else " (per-diagram scale; ")
                + _heat_colour_words(
                    overlay_nodes[0] if overlay_nodes else None,
                    overlay_edges[0] if overlay_edges else None)
                + ", darker/thicker = higher)."
            )
        # Name the measure. A number on a diagram is ambiguous until you
        # say what it counts, and "cases walking this path" reads very
        # differently from "times these two events were adjacent".
        _count_caption = ""
        if _wants_traversal(overlay_nodes, overlay_edges):
            _count_caption = (
                " Counts = **cases walking this path**, replayed on the "
                "model."
            )
        elif not replay_enabled:
            _count_caption = (
                " **Replay is off**, so these are observed event and "
                "directly-follows counts — cheap, but they do not add up "
                "where the model has parallel branches or silent skips. "
                "Re-enable *Replay the log for traversal counts* for "
                "numbers that conserve."
            )
        elif "frequency" in overlay_edges:
            _count_caption = (
                " Edge counts = **directly-follows** pairs (how often the "
                "two activities were adjacent in a trace), which under "
                "concurrency is smaller than the flow — switch the edge "
                "metric to `traversal_frequency` for counts that add up."
            )
        st.caption(
            f"Mined model ({notation}, "
            f"decomposition={decomposition_preset}) — vector SVG; "
            "Ctrl + scroll (or pinch, or the − / + buttons) to zoom, drag "
            "to pan. Download SVG or a raster PNG below."
            + _count_caption + _heat_caption
        )
    else:
        # SVG failed for some reason — fall back to a PNG so the model is
        # still visible, and say why.
        try:
            _png_fallback = _render_cached(mined["jucm"], style, **_heat_kwargs)
            st.markdown(
                f'<img src="data:image/png;base64,'
                f'{base64.b64encode(_png_fallback).decode("ascii")}" '
                f'width="{_DISPLAY_WIDTH_PX}" '
                f'style="max-width:100%; height:auto; cursor: zoom-in;" '
                f'data-opentab="1" alt="Mined {notation} model" />',
                unsafe_allow_html=True,
            )
            st.caption(f"SVG render failed ({_svg_err}); showing PNG.")
        except Exception as exc:
            st.error(f"Render failed: {type(exc).__name__}: {exc}")
            with st.expander("Show technical details"):
                st.code(traceback.format_exc(), language="text")
            st.stop()

    _svg_ok = _svg is not None
    d1, d2, d3, d4, d5 = st.columns(5)

    # Download SVG.
    d1.download_button(
        "Download SVG",
        data=_svg.encode("utf-8") if _svg_ok else b"",
        file_name=_safe_download_name(Path(log_name).stem, ".svg"),
        mime="image/svg+xml",
        disabled=not _svg_ok,
        key="model_svg_download",
        help="Vector — crisp at any zoom, with selectable text.",
    )

    # Download PNG — rendered ONLY when asked, since SVG is the default
    # display. First press renders (with a spinner) and stashes it; the
    # button then becomes the actual download. Keyed by model + notation
    # so switching either re-arms it.
    _png_key = f"model_png::{file_hash}::{style}::{_heat_tag}"
    with d2:
        if _png_key in st.session_state:
            st.download_button(
                "Download PNG", data=st.session_state[_png_key],
                file_name=_safe_download_name(Path(log_name).stem, ".png"),
                mime="image/png", key="model_png_download",
            )
        elif st.button("Prepare PNG…", key="model_png_prepare",
                       help="Render a raster PNG to download (SVG is the "
                            "default; PNG is generated only when you ask)."):
            with st.spinner(f"Rendering {notation} PNG..."):
                try:
                    st.session_state[_png_key] = _render_cached(
                        mined["jucm"], style, **_heat_kwargs)
                except Exception as exc:
                    st.warning(f"PNG render failed: {exc}")
            st.rerun()

    d3.download_button(
        "Download .jucm (no scenarios)", data=mined["jucm"],
        file_name=_safe_download_name(Path(log_name).stem, ".jucm"),
        mime="application/xml",
    )
    # BPMN 2.0 — built on request (a press, then the download), keyed like
    # the PNG so a heat-map or model change re-arms it.
    _bpmn_key = f"model_bpmn::{file_hash}::{_heat_tag}"
    with d4:
        if _bpmn_key in st.session_state:
            st.download_button(
                "Download BPMN", data=st.session_state[_bpmn_key],
                file_name=_safe_download_name(Path(log_name).stem, ".bpmn"),
                mime="application/xml", key="model_bpmn_download",
                help="Standard BPMN 2.0 XML with diagram interchange — "
                     "opens in bpmn.io, Camunda Modeler or pm4py. Composite "
                     "activities are collapsed sub-processes: drill into "
                     "them in the viewer. Components become lanes, so the "
                     "maps are laid out in horizontal swim-lanes (the "
                     "on-screen picture may differ). Carries the active "
                     "heat-map as colours.",
            )
        elif st.button("Prepare BPMN…", key="model_bpmn_prepare",
                       help="Export the model as a standard BPMN 2.0 file "
                            "(components as lanes, composite activities as "
                            "drill-down sub-processes, heat-map as "
                            "colours)."):
            with st.spinner("Exporting BPMN 2.0..."):
                try:
                    st.session_state[_bpmn_key] = _bpmn_cached(
                        mined["jucm"], **_heat_kwargs)
                except Exception as exc:
                    st.warning(f"BPMN export failed: {exc}")
            st.rerun()
    with d5.popover("Pin to dashboard ▦", width="stretch"):
        st.caption(
            "Adds the model to the Dashboards view as a widget. The pin "
            "is live: it renders whatever the model currently is, so it "
            "follows a re-mine rather than freezing today's picture."
        )
        # Default name carries the active filters, so a pinned filtered
        # model is not mistaken for the full one on the dashboard. Keyed on
        # the filter config so the default refreshes when the filters change
        # (a manual edit still sticks for a given filter config).
        _pin_default = f"Mined model — {Path(log_name).stem}"
        _pin_fsum = _filter_summary(filter_spec)
        if _pin_fsum:
            _pin_default += f" (filtered: {_pin_fsum})"
        _pin_title = st.text_input(
            "Widget title", value=_pin_default,
            key=f"pin_title_{_arg_fingerprint(filter_spec)}",
        )
        _pin_target = _pin_target_picker("pin_target_model", "Process model")
        if st.button("Pin ▦", type="primary", key="pin_go"):
            # The island cannot be reached directly — the iframe embedding
            # is one-way — so the request travels in its config on the next
            # rerun. The id must be fresh per click: the config is re-sent
            # on every rerun, and the island skips ids it has applied.
            st.session_state["pending_pin"] = {
                "id": uuid.uuid4().hex,
                "spec": {
                    "id": f"pin-{uuid.uuid4().hex[:8]}",
                    "title": _pin_title or "Mined model",
                    # A model widget carries no measurement of its own;
                    # the metric is required by the spec shape, and the
                    # renderer short-circuits before computing it.
                    "metric": "duration",
                    "viz": "model",
                },
                "dashboard": _pin_target,
            }
            st.session_state["goto_view"] = "Dashboards"
            st.rerun()

    # ---- Hand-over of work (issue #161) ------------------------------------
    # The organisational view behind the components: who hands work to whom,
    # counted along the replayed model (so it conserves with the traversal
    # counts) with self hand-offs folded into the performer's node — the
    # maintainer's two decisions. Needs the sidebar's resource attribute.
    st.markdown("**Hand-over of work**")
    if split_attribute:
        st.caption("Not available on a split model: the hand-over network "
                   "is mined on the single whole-log model.")
    elif not resource_attribute.strip():
        st.caption("Set a *Resource attribute* under **Performers** in the "
                   "sidebar to see who hands work to whom.")
    elif not st.session_state.get(_handover_flag(file_hash)):
        # Mined on request (the maintainer's choice): a second replay of
        # every distinct sequence is not free on a large log, and most
        # sessions never open this view.
        st.caption("Who hands work to whom, how often, and with what delay "
                   "— the organisational view behind the model's "
                   "components, counted along the replayed model.")
        if st.button("Mine the hand-over network", key="ho_mine",
                     help="Replays each distinct activity sequence once "
                          "more to place every hand-off on the model's "
                          "edges. Cached for this log and settings."):
            st.session_state[_handover_flag(file_hash)] = True
            st.rerun()
    else:
        _ho_paths = mined.get("repaired_paths")
        _ho_fp = _arg_fingerprint(sorted(_ho_paths.items())
                                  if _ho_paths else None)
        try:
            _ho_net = _handover_network(
                log_bytes, log_kind, csv_columns, noise_threshold,
                filter_spec, prune_spec, resource_attribute, _ho_fp,
                _ho_paths, file_hash, cost_columns)
        except Exception as _ho_exc:
            _ho_net = None
            st.warning(f"The hand-over network could not be mined: {_ho_exc}")
        if _ho_net is not None and not _ho_net.performers:
            st.caption(f"No event carries `{resource_attribute}`, so there "
                       "are no performers to hand work between.")
        elif _ho_net is not None:
            h1, h2, h3, h4 = st.columns(4)
            h1.metric("Performers", f"{len(_ho_net.performers):,}")
            h2.metric("Hand-offs", f"{_ho_net.handovers:,}",
                      help="Work passed between two different performers, "
                           "counted on every model edge a case walks.")
            h3.metric("Kept", f"{_ho_net.kept:,}",
                      help="Edges where the same performer did both "
                           "activities. Folded into the performer's node "
                           "rather than drawn as a loop.")
            h4.metric("Unattributed", f"{_ho_net.unattributed:,}",
                      help="Edges where one side has no performer: the "
                           "event lacks the attribute, or the activity was "
                           "inserted by the alignment of a non-fitting case.")
            _ho_cov = (
                f"Counted along the replayed model for "
                f"{_ho_net.counted_cases:,} of {_ho_net.total_cases:,} cases "
                f"({_ho_net.fitting_cases:,} fitting"
                + (f", {_ho_net.repaired_cases:,} on their closest path"
                   if _ho_net.repaired_cases else "")
                + (f"; {_ho_net.unexplained_cases:,} not counted"
                   if _ho_net.unexplained_cases else "")
                + "). Performers read from `"
                + "`, `".join(_ho_net.attributes) + "`"
                + (". Delays run from the handing event's completion to the "
                   "receiving event's start." if _ho_net.interval else
                   ". Delays run between the two events' completions.")
            )
            st.caption(_ho_cov)
            hc1, hc2 = st.columns([1, 1])
            from pm4py_ucm.visualization.handover import (
                COLOUR_BY_LABELS, colour_options)
            _ho_opts = colour_options(_ho_net)
            _sticky("ho_colour", lambda: "count", options=_ho_opts)
            _ho_colour = hc1.radio(
                "Colour hand-offs by", _ho_opts, key="ho_colour",
                format_func=lambda k: COLOUR_BY_LABELS[k], horizontal=True,
                help="Edge width always follows the number of hand-offs; "
                     "the colour ramp, pale to dark on this diagram's own "
                     "scale, shows that count (blue), the median delay "
                     "(red) or the cost of the work received per hand-off "
                     "(brown, with cost columns) — the model heat-map's "
                     "colours.")
            _sticky_save("ho_colour")
            _ho_max = max((e.count for e in _ho_net.edges.values()),
                          default=1)
            _sticky("ho_min", lambda: 1, options=None)
            if st.session_state.get("ho_min", 1) > max(_ho_max, 1):
                st.session_state["ho_min"] = 1
            _ho_min = hc2.slider(
                "Hide hand-offs below", min_value=1,
                max_value=max(_ho_max, 2), key="ho_min",
                help="Edges with fewer hand-offs than this are not drawn; "
                     "the numbers above and the table still count them.")
            _sticky_save("ho_min")
            from pm4py_ucm.visualization.handover import handover_svg
            try:
                _ho_svg = handover_svg(_ho_net, colour_by=_ho_colour,
                                       min_count=_ho_min, currency=currency)
            except Exception as _ho_exc:
                _ho_svg = None
                st.warning(f"Could not draw the network: {_ho_exc}")
            if _ho_svg:
                _svg_viewer(_ho_svg, height=420, key="handover_svg")
                st.caption(
                    "Nodes are coloured like the performers' components on "
                    "the model; edge width follows the number of hand-offs"
                    + {"count": ", and so does the blue.",
                       "delay": "; red = median delay.",
                       "cost": "; brown = cost of the work received per "
                               "hand-off."}[_ho_colour]
                    + " Hover a node or an edge for its numbers.")
            _ho_rows = _ho_net.to_rows()
            if _ho_rows:
                _ho_df = pd.DataFrame(_ho_rows)
                _ho_show = _ho_df.rename(columns={
                    "from": "From", "to": "To", "handovers": "Hand-offs",
                    "cases": "Cases", "median_delay_s": "Median delay",
                    "p90_delay_s": "P90 delay", "mean_delay_s": "Mean delay",
                    "activity_pairs": "Mostly via",
                    "received_cost": "Cost of work received",
                    "cost_per_handover": "Cost per hand-off"})
                for _c in ("Median delay", "P90 delay", "Mean delay"):
                    _ho_show[_c] = _ho_show[_c].map(_fmt_duration_s)
                if "Cost of work received" in _ho_show.columns:
                    # Next to the delays: what the receiving performer's
                    # work on these hand-offs costs (the log's cost
                    # columns), in all and per hand-off, so a slow AND
                    # expensive hand-over stands out.
                    _cols = list(_ho_show.columns)
                    for _cc in ("Cost per hand-off", "Cost of work received"):
                        _ho_show[_cc] = _ho_show[_cc].map(
                            lambda v: _fmt_cost_v(v, currency))
                        _cols.insert(_cols.index("Mean delay") + 1,
                                     _cols.pop(_cols.index(_cc)))
                    _ho_show = _ho_show[_cols]
                st.dataframe(_ho_show, hide_index=True, width="stretch",
                             height=min(400, 38 + 35 * len(_ho_show)))
                _ho_stem = _safe_download_name(
                    f"{Path(log_name).stem}_handover", "")
                hd1, hd2, hd3 = st.columns(3)
                if _ho_svg:
                    hd1.download_button(
                        "Download network SVG", data=_ho_svg.encode("utf-8"),
                        file_name=f"{_ho_stem}.svg", mime="image/svg+xml",
                        key="ho_dl_svg", width="stretch")
                hd2.download_button(
                    "Download hand-offs CSV",
                    data=_ho_df.to_csv(index=False).encode("utf-8"),
                    file_name=f"{_ho_stem}.csv", mime="text/csv",
                    key="ho_dl_csv", width="stretch")
                with hd3.popover("Pin to dashboard ▦", width="stretch"):
                    st.caption(
                        "Adds the hand-over network to the Dashboards view "
                        "as a widget. The pin is live: it shows the network "
                        "as currently mined, heat-map included.")
                    _ho_pin_title = st.text_input(
                        "Widget title",
                        value=f"Hand-over of work — {Path(log_name).stem}",
                        key=f"ho_pin_title_{_arg_fingerprint(filter_spec)}")
                    _ho_target = _pin_target_picker(
                        "pin_target_handover", "Hand-over of work")
                    if st.button("Pin ▦", type="primary", key="ho_pin_go"):
                        st.session_state["pending_pin"] = {
                            "id": uuid.uuid4().hex,
                            "spec": {
                                "id": f"pin-{uuid.uuid4().hex[:8]}",
                                "title": _ho_pin_title or "Hand-over of work",
                                "metric": "duration",
                                "viz": "handover",
                            },
                            "dashboard": _ho_target,
                        }
                        st.session_state["goto_view"] = "Dashboards"
                        st.rerun()

    # ---- Event-log export (XES / CSV) --------------------------------------
    # The exact log the model was mined from — the FILTERED log when a filter
    # is active, otherwise the full log — as its own downloadable asset in
    # both XES and CSV. Built only on demand (XES serialization is not free on
    # a large log), keyed on the log + filter so a re-filter re-arms it.
    _log_filtered = bool(filter_spec)
    # The cases the Infrequent paths controls dropped are not part of the
    # log this model describes, so they are not exported either.
    _lx_dropped = tuple(mined.get("dropped_case_ids") or ())
    st.markdown("**Event-log export**")
    _logexp_caption = (
        ("The filtered log " if _log_filtered else "The full log ")
        + "the model was mined from, as XES or CSV.")
    if _log_filtered:
        _logexp_caption += f" Active filter: {_filter_summary(filter_spec)}."
    if _lx_dropped:
        _logexp_caption += (
            f" Without the {len(_lx_dropped):,} cases dropped with the "
            "infrequent paths.")
    st.caption(_logexp_caption)
    _logexp_key = (f"logexp::{file_hash}::"
                   f"{_arg_fingerprint(filter_spec, _lx_dropped)}")
    if _logexp_key not in st.session_state:
        if st.button("⬇ Prepare log export", key="logexp_prepare",
                     help="Serialize the (filtered) log to XES and CSV. Built "
                          "only when you ask."):
            with st.spinner("Serializing the event log…"):
                try:
                    st.session_state[_logexp_key] = _filtered_log_export(
                        log_bytes, log_kind, csv_columns, filter_spec,
                        file_hash, _lx_dropped)
                except Exception as _lx_exc:
                    st.warning(f"Log export failed: {_lx_exc}")
            st.rerun()
    else:
        _xes_b, _csv_b, _lx_nc, _lx_ne = st.session_state[_logexp_key]
        # Encode the active filter in the filename (as the dashboard pin does),
        # so several exports of the same log with different filters are
        # distinguishable in one folder. _safe_download_name sanitizes the
        # "activities 5–15, variants 1–20"-style summary to a filesystem-safe
        # stem.
        _lx_stem = Path(log_name).stem
        if _log_filtered:
            _lx_stem += "_filtered_" + _filter_summary(filter_spec)
        if _lx_dropped:
            _lx_stem += "_pruned"
        st.caption(f"{_lx_nc:,} cases · {_lx_ne:,} events.")
        lx1, lx2 = st.columns(2)
        lx1.download_button(
            "Download XES", data=_xes_b,
            file_name=_safe_download_name(_lx_stem, ".xes"),
            mime="application/xml", key="logexp_xes")
        lx2.download_button(
            "Download CSV", data=_csv_b,
            file_name=_safe_download_name(_lx_stem, ".csv"),
            mime="text/csv", key="logexp_csv")

# ===== Scenarios view =====================================================
if _view == "Scenarios":
    st.subheader("Synthesize executable scenarios")
    if split_attribute:
        st.info(
            f"The Model view is split by `{split_attribute}`. Scenarios are "
            "synthesized on the **single** model of the whole log, not on "
            "the split one. To get scenarios for one value, filter the log "
            "to it (**Log filters** in the sidebar).",
            icon=":material/call_split:")
    st.caption(
        "Concurrency-aware variant clustering on the discovered "
        "process tree → one ScenarioDef per variant on the URN model, "
        "attached to the UCM built with the sidebar's decomposition "
        "setting."
    )

    # Detect sklearn so we can grey out data-driven cleanly.
    try:
        import sklearn  # noqa: F401
        _has_sklearn = True
    except ImportError:
        _has_sklearn = False

    cfg_left, cfg_right = st.columns([2, 1])
    with cfg_left:
        if _has_sklearn:
            strategy_opts = ["variant", "data-driven"]
            strategy_help = (
                "**variant**: lossless — each scenario replays its "
                "variant exactly. "
                "**data-driven**: mine a DecisionTreeClassifier per "
                "outside-loop XOR over case attributes; arc "
                "conditions become business-readable rules."
            )
        else:
            strategy_opts = ["variant"]
            strategy_help = (
                "**variant**: lossless. **data-driven** requires "
                "`scikit-learn` (not installed in this environment)."
            )
        # Clamped as well as seeded: a project saved with "data-driven"
        # loads on a machine without scikit-learn, where that option is not
        # offered, and Streamlit would raise rather than fall back.
        _seed_choice("cond_strategy", strategy_opts, strategy_opts[0])
        condition_strategy = st.radio(
            "Condition strategy",
            options=strategy_opts,
            help=strategy_help,
            horizontal=True,
            key="cond_strategy",
        )
        group_name = st.text_input(
            "Scenario group name",
            value=_rv("cfg_group_name", "MinedScenarios"),
            key="cfg_group_name",
            help="Becomes the <scenarioGroups name=…> attribute in the .jucm.",
        )
    with cfg_right:
        max_loop_iterations = st.slider(
            "max_loop_iterations", min_value=1, max_value=10,
            value=_rv("cfg_scn_max_loop", 2), step=1, key="cfg_scn_max_loop",
            help=(
                "Per-variant cap on the loop counter initialisation "
                "value. Default 2 keeps scenarios short to step through "
                "in jUCMNav even when the underlying trace ran the "
                "loop dozens of times."
            ),
        )
        decision_tree_max_depth = st.slider(
            "decision_tree_max_depth", min_value=1, max_value=6,
            value=_rv("cfg_scn_dt_depth", 3), step=1, key="cfg_scn_dt_depth",
            disabled=(condition_strategy != "data-driven"),
            help=(
                "Per-OR-fork DecisionTreeClassifier max depth. Higher "
                "captures more nuance at the cost of less readable "
                "expressions. Used only in data-driven mode."
            ),
        )

    run = st.button(
        "Synthesize scenarios", type="primary", key="run_synth",
    )

    # Re-show cached results across reruns by stashing the synthesis
    # arg fingerprint and the result dict in session_state. CRITICAL:
    # the displayed result and the download bytes must always reflect
    # the CURRENT widget state. If the user changes the strategy
    # radio (or any other input) after a run, we must invalidate the
    # stashed result rather than show last run's bytes under a
    # download button labelled with the new strategy. (Previous bug:
    # data-driven download was serving the cached variant-driven
    # bytes because the result was kept and the filename was rebuilt
    # from the new radio value.)
    _synth_fp = _arg_fingerprint(
        file_hash, log_kind, csv_columns, noise_threshold,
        condition_strategy, max_loop_iterations,
        decision_tree_max_depth, group_name,
        decomposition_spec, resource_attribute,
        effective_min_support, filter_spec, prune_spec,
    )

    stashed_fp = st.session_state.get("synth_fp")
    params_changed = stashed_fp is not None and stashed_fp != _synth_fp
    if params_changed and not run:
        # Drop the stale result so the rest of the tab falls back to
        # the "configure + click" state.
        st.session_state.pop("synth_fp", None)
        st.session_state.pop("synth_result", None)

    if run:
        try:
            with st.status("Synthesizing scenarios...",
                           expanded=True) as status:
                synth = _synthesize(
                    log_bytes, log_kind, csv_columns,
                    noise_threshold, condition_strategy,
                    max_loop_iterations, decision_tree_max_depth,
                    group_name, decomposition_spec,
                    resource_attribute, effective_min_support,
                    file_hash, filter_spec, _status=status,
                    # Same shared replay the Model view uses. If that
                    # view already mined this log, the table is a cache
                    # hit and clustering skips the replay entirely.
                    _parses=_parse_table(
                        log_bytes, log_kind, csv_columns, noise_threshold,
                        filter_spec, file_hash,
                        _progress=_ProgressUI(status),
                        prune_spec=prune_spec),
                    _progress=_ProgressUI(status),
                    prune_spec=prune_spec,
                )
                status.update(label="Done.", state="complete")
            st.session_state["synth_fp"] = _synth_fp
            st.session_state["synth_result"] = synth
        except Exception as exc:
            st.error(
                f"Scenario synthesis failed: "
                f"{type(exc).__name__}: {exc}"
            )
            with st.expander("Show technical details"):
                st.code(traceback.format_exc(), language="text")
            st.stop()

    synth = st.session_state.get("synth_result")
    if synth is None:
        if params_changed:
            st.info(
                "Settings changed since the last run — click "
                "**Synthesize scenarios** to regenerate."
            )
        else:
            st.info(
                "Configure the run above and click **Synthesize scenarios**."
            )
    else:
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Variants", synth["n_variants"])
        m2.metric("Sequence variants", synth["n_sequence_variants"])
        m3.metric(
            "Compression",
            f"{synth['compression_ratio']:.3f}"
            if synth["n_sequence_variants"] else "—",
        )
        m4.metric("Fitness", f"{synth['fitness_percentage'] * 100:.1f}%")
        m5.metric("Scenarios", synth["n_scenarios"])

        if synth["n_noise"]:
            _gave_up = synth.get("n_budget_exhausted", 0)
            _msg = (f"{synth['n_noise']} non-conforming case(s) bucketed "
                    f"as noise (excluded from variants).")
            if _gave_up:
                # Separate the two reasons: only one of them says anything
                # about the model. A truncated search reported alongside
                # genuine misfits makes a timeout look like a finding.
                _msg += (
                    f" **{_gave_up} of those hit the replay search budget "
                    "rather than being refuted by the model** — their "
                    "signature was never determined, so the fitness above "
                    "understates the model. Raising `max_replay_states` "
                    "would judge them, at the cost of slower failures."
                )
            st.warning(_msg)

        st.subheader("Variants")
        st.dataframe(synth["variants_df"], width="stretch")

        if synth["condition_df"] is not None:
            st.subheader("Condition mining (per OR-fork)")
            st.caption(
                "Per-XOR DecisionTreeClassifier accuracy and the "
                "post-minimisation expression emitted on each branch. "
                "`skipped_reason=inside_loop` marks forks the "
                "data-driven path cannot disambiguate from case-level "
                "attributes."
            )
            st.dataframe(synth["condition_df"], width="stretch")

        st.subheader("Downloads")
        stem = Path(log_name).stem
        # Filename suffix encodes strategy AND decomposition so a user
        # comparing several runs in a single folder can tell them apart.
        _suffix_bits = [condition_strategy]
        if decomposition_preset != "off":
            _suffix_bits.append(f"decomp_{decomposition_preset}")
        _jucm_suffix = "_".join(_suffix_bits)
        # The .jucm is download-only (this view shows no model), so it is
        # serialized only when the user asks — on one button, alongside the
        # variant CSVs. The flag is keyed by the synthesis fingerprint, so a
        # re-synthesis collapses it again.
        _synth_dl_fp = st.session_state.get("synth_fp", "")
        _synth_dl_ready = f"synth_dl::{_synth_dl_fp}"
        if not st.session_state.get(_synth_dl_ready):
            st.caption(
                "Prepares the synthesized `.jucm` and the variant CSVs for "
                "download. Built only when you ask."
            )
            if st.button("⬇ Prepare downloads", type="primary",
                         key="synth_prep_dl"):
                st.session_state[_synth_dl_ready] = True
                st.rerun()
        else:
            with st.spinner("Building download files…"):
                _scn_jucm = _scenario_jucm(_synth_dl_fp, synth["ucm"])
            d1, d2, d3, d4 = st.columns(4)
            d1.download_button(
                "Download .jucm (scenarios)", data=_scn_jucm,
                file_name=_safe_download_name(
                    f"{stem}_{_jucm_suffix}", ".jucm"
                ),
                mime="application/xml",
            )
            d2.download_button(
                "variants.csv", data=synth["variants_csv"],
                file_name=_safe_download_name(f"{stem}_variants", ".csv"),
                mime="text/csv",
            )
            d3.download_button(
                "case_variant_map.csv", data=synth["case_map_csv"],
                file_name=_safe_download_name(
                    f"{stem}_case_variant_map", ".csv"),
                mime="text/csv",
            )
            if synth["condition_csv"] is not None:
                d4.download_button(
                    "condition_mining.csv",
                    data=synth["condition_csv"],
                    file_name=_safe_download_name(
                        f"{stem}_condition_mining", ".csv"
                    ),
                    mime="text/csv",
                )
            else:
                d4.caption(
                    "_condition_mining.csv is only emitted in "
                    "data-driven mode._"
                )

        # ---- Simulation ------------------------------------------------
        # Bottom of the Scenarios view rather than a view of its own: the
        # scenarios are defined right above, and "Compare" already means
        # comparing family members. See docs/scenario_simulation.md.
        st.divider()
        st.subheader(":material/play_circle: Simulation")
        st.caption(
            "Runs each scenario the way jUCMNav does — a token per enabled "
            "start point, an OR-fork picking the branch whose guard holds, "
            "an AND-join waiting for every arm — then colours what the "
            "selected scenarios walked. Hover any element for its detail."
        )

        _sim_results, _sim_err = _simulate_scenarios(
            _synth_fp, synth["ucm"])
        if _sim_err:
            st.warning(f"Nothing to simulate: {_sim_err}")
        elif not _sim_results:
            st.info("No scenarios on this model.")
        else:
            _clean = [r for r in _sim_results if r.ok]
            _broken = [r for r in _sim_results if not r.ok]
            s1, s2, s3 = st.columns(3)
            s1.metric("Scenarios run", len(_sim_results))
            s2.metric("Ran cleanly", len(_clean))
            s3.metric("With problems", len(_broken),
                      delta=None if not _broken else "see below",
                      delta_color="inverse")

            if _broken:
                with st.expander(
                        f":material/error: {len(_broken)} scenario(s) "
                        "reported problems", expanded=False):
                    st.caption(
                        "The same kinds jUCMNav lists in its Problems view. "
                        "`infinite_loop` is measured against jUCMNav's "
                        "*maximum hit count* preference, which is a setting "
                        "rather than a property of the model."
                    )
                    st.dataframe(
                        pd.DataFrame([
                            {"scenario": pr.scenario, "kind": pr.kind,
                             "element": pr.node_type, "name": pr.node_name,
                             "detail": pr.detail}
                            for r in _broken for pr in r.problems
                        ]), width="stretch")

            _names = [r.scenario for r in _sim_results]
            # These are main-area widgets, so their state must be sticky (see
            # _sticky) or leaving the view resets them — and they are persisted
            # in a saved project, so the radio's VALUES are the identifiers
            # ("coverage" / "compare") that the registry stores, with the words
            # supplied by format_func. Same discipline as the view radio: never
            # persist a label.
            _sticky("sim_mode", lambda: "coverage",
                    options=tuple(_SIM_MODES))
            _sim_mode_key = st.radio(
                "Highlight", options=list(_SIM_MODES), horizontal=True,
                key="sim_mode", format_func=lambda _m: _SIM_MODES[_m],
                help="**Coverage** paints what any of the selected scenarios "
                     "walked. **Compare A vs B** paints one scenario "
                     "green, the other orange, and what both walked purple.",
            )
            _sticky_save("sim_mode")

            if _sim_mode_key == "coverage":
                _sticky("sim_cov_picks", lambda: _names[:1])
                # Clamp to the scenarios this synthesis actually produced — a
                # resumed project can name scenarios a re-mine no longer has.
                # Done here rather than through _sticky's ``options`` because
                # that treats an empty list as "restore the default", which
                # would undo a deliberately cleared selection on every rerun.
                st.session_state["sim_cov_picks"] = [
                    _n for _n in st.session_state["sim_cov_picks"]
                    if _n in _names]
                _picks = tuple(st.multiselect(
                    "Scenarios to highlight", options=_names,
                    key="sim_cov_picks",
                    help="Coverage is a set: an element a loop enters nine "
                         "times is covered once.",
                ))
                _sticky_save("sim_cov_picks")
            else:
                ab1, ab2 = st.columns(2)
                _sticky("sim_a", lambda: _names[0], options=_names)
                _a = ab1.selectbox("A (green)", options=_names, key="sim_a")
                _sticky_save("sim_a")
                _sticky("sim_b", lambda: _names[min(1, len(_names) - 1)],
                        options=_names)
                _b = ab2.selectbox("B (orange)", options=_names, key="sim_b")
                _sticky_save("sim_b")
                _picks = (_a, _b)
                if _a == _b:
                    st.info(
                        "A and B are the same scenario, so everything it "
                        "walked is shared — pick two to see a difference.")

            if not _picks:
                st.info("Select at least one scenario to highlight.")
            else:
                _svg_cov, _payload, _svg_cov_err = _simulation_svg(
                    _synth_fp, style, _sim_mode_key, _picks,
                    synth["ucm"], _sim_results, currency=currency)

                if _sim_mode_key == "coverage" and _payload is not None:
                    # Split rather than one number: a run can walk every
                    # node and still miss segments, and the gap between the
                    # two says whether what is left over is real behaviour
                    # or just empty alternatives.
                    _ec, _et = _payload.elements
                    _pc, _pt = _payload.paths
                    c1, c2 = st.columns(2)
                    c1.metric(
                        "Elements", f"{_ec:,} / {_et:,}",
                        f"{_payload.element_fraction * 100:.1f}%",
                        delta_color="off",
                        help="Path nodes: start and end points, "
                             "responsibilities, forks and joins, stubs.")
                    c2.metric(
                        "Paths", f"{_pc:,} / {_pt:,}",
                        f"{_payload.path_fraction * 100:.1f}%",
                        delta_color="off",
                        help="Path segments between nodes. Usually the "
                             "harder number — there are more of them, and "
                             "an alternative carrying no responsibility "
                             "shows up here and nowhere else.")
                    st.caption(
                        "Against the **whole model**, every map included. A "
                        "single scenario reads low because it walks one path "
                        "through a model that contains every path. Elements "
                        "at 100% with paths below it means what is left "
                        "uncovered is segments, not behaviour."
                    )
                    with st.expander("Coverage by element kind",
                                     expanded=False):
                        st.caption(
                            "One percentage hides that a scenario can walk "
                            "every responsibility while leaving most "
                            "connections untouched."
                        )
                        st.dataframe(pd.DataFrame([
                            {"element": k, "covered": v[0], "total": v[1],
                             "%": f"{(v[0] / v[1] * 100) if v[1] else 0:.0f}%"}
                            for k, v in _payload.by_kind().items()
                        ]), width="stretch")
                elif _payload is not None:
                    d1, d2, d3, d4 = st.columns(4)
                    d1.metric("Only A", f"{len(_payload.a_only):,}")
                    d2.metric("Only B", f"{len(_payload.b_only):,}")
                    d3.metric("Both", f"{len(_payload.both):,}")
                    d4.metric("Agreement",
                              f"{_payload.agreement * 100:.0f}%")
                    st.caption(
                        "Agreement is the share of everything either "
                        "scenario walked that **both** walked. "
                        f"{len(_payload.neither):,} element(s) were walked "
                        "by neither."
                    )

                # ---- the selection as a sub-log ------------------------
                # The selection above is a set of behavioural variants, and
                # clustering already knows which cases fell into each. So the
                # same picker that says "highlight these" also says "keep
                # these": selecting the variants worth trusting and exporting
                # their cases is how a noisy log gets cleaned, and cases that
                # replayed as noise belong to no variant, so they drop out by
                # construction rather than by a threshold.
                # Stay open once a build has been asked for: the button
                # triggers a rerun, and an expander that defaults closed would
                # fold the result away the moment it was ready.
                _sublog_ready = (st.session_state.get("sim_sublog_for")
                                 == (_synth_fp, _picks))
                with st.expander(
                        ":material/filter_alt: Export the log for the "
                        "selected variants", expanded=_sublog_ready):
                    _n_sel = len({_p.split("_", 1)[0] for _p in _picks})
                    st.caption(
                        f"The event log reduced to the cases belonging to the "
                        f"**{_n_sel}** selected variant(s) — same columns, "
                        f"same order, and the global log filter already "
                        f"applied, so it re-mines exactly like the model "
                        f"above. Cases that replayed as noise belong to no "
                        f"variant and are excluded."
                    )
                    if st.button("Prepare the filtered log",
                                 key="sim_sublog_go",
                                 help="Serializing XES is not free on a large "
                                      "log, so it is built on request."):
                        st.session_state["sim_sublog_for"] = (_synth_fp, _picks)
                    _want = st.session_state.get("sim_sublog_for")
                    if _want == (_synth_fp, _picks):
                        try:
                            _xes, _csv, _nc, _ne = _variant_log_export(
                                _synth_fp, _picks, log_bytes, log_kind,
                                csv_columns, filter_spec, file_hash,
                                synth["clustering"])
                        except Exception as exc:      # pragma: no cover - env
                            st.error(f"Could not build the filtered log: "
                                     f"{type(exc).__name__}: {exc}")
                        else:
                            m1, m2 = st.columns(2)
                            m1.metric("Cases kept", f"{_nc:,}",
                                      f"{_nc - mined['n_cases']:+,}",
                                      delta_color="off")
                            m2.metric("Events kept", f"{_ne:,}",
                                      f"{_ne - mined['n_events']:+,}",
                                      delta_color="off")
                            f1, f2 = st.columns(2)
                            f1.download_button(
                                "⬇ filtered log (.xes)", data=_xes,
                                file_name=_safe_download_name(
                                    f"{stem}_variants", ".xes"),
                                mime="application/xml", width="stretch")
                            f2.download_button(
                                "⬇ filtered log (.csv)", data=_csv,
                                file_name=_safe_download_name(
                                    f"{stem}_variants", ".csv"),
                                mime="text/csv", width="stretch")

                if overlay_heatmap:
                    st.info(
                        "The performance overlay's heat-map is suspended "
                        "while a highlight is on — both colour the same "
                        "elements, so only one can be read at a time.",
                        icon=":material/palette:")

                if _svg_cov:
                    _svg_viewer(_svg_cov, height=620, key="sim_svg")
                else:
                    st.warning(
                        "Could not render the highlighted model. "
                        + (_svg_cov_err or "No picture was produced."))

# ===== Family view ========================================================
if _view == "Family":
    st.subheader("Model family by case attributes")
    st.caption(
        "Partition the log by 1–2 case-level attributes (e.g. cancer "
        "type × age group) and mine one model per combination. The "
        "sidebar's decomposition setting applies to every cell (flat "
        "vs decomposed). Outputs: a grid rendering, one .jucm per "
        "cell (zip), a combined multi-map .jucm, and an overarching "
        "model whose **dynamic stub** selects the applicable plug-in "
        "via attribute conditions, with one strategy per combination."
    )

    try:
        attr_rows = _detect_family_attributes(
            log_bytes, log_kind, csv_columns, filter_spec, file_hash,
        )
    except Exception as exc:
        st.error(
            f"Attribute detection failed: {type(exc).__name__}: {exc}"
        )
        with st.expander("Show technical details"):
            st.code(traceback.format_exc(), language="text")
        attr_rows = []

    if not attr_rows:
        st.info(
            "No case-constant attributes detected in this log — "
            "nothing to partition on. (Attributes must be constant "
            "within each case: patient-level fields like cancer type, "
            "age, or admission channel.)"
        )
    else:
        # Deterministic partition advisor (docs/ai_insights.md §4.1b): rank the
        # attributes by how much the process actually changes across their
        # values, so the picker below isn't a blind guess.
        try:
            _advice = _partition_advisor(
                log_bytes, log_kind, csv_columns, filter_spec, file_hash)
        except Exception:
            _advice = []
        if _advice:
            with st.expander("💡 Suggested attributes to partition on",
                             expanded=True):
                st.caption(
                    "Ranked by discriminative power — control-flow divergence "
                    "(how much the trace variant depends on the attribute) plus "
                    "case-duration effect, discounting identifiers and "
                    "near-constant fields. A deterministic hint, not a rule.")
                st.dataframe(pd.DataFrame(_advice), width="stretch",
                             hide_index=True)
                if _advice[0]["score"] >= 0.1:
                    st.caption(
                        f"Top suggestion: **{_advice[0]['attribute']}** — "
                        f"{_advice[0]['note']}.")
                else:
                    st.caption(
                        "No attribute strongly discriminates the process in "
                        "this log — the scores are low, so partitioning may "
                        "just reproduce similar models. (The ranking is "
                        "relative.)")

        with st.expander("Detected case attributes", expanded=False):
            st.dataframe(
                pd.DataFrame(attr_rows), width="stretch",
                hide_index=True,
            )

        attr_names = [r["attribute"] for r in attr_rows]
        attr_type = {r["attribute"]: r["type"] for r in attr_rows}

        # These config widgets live in the main area, so their state must be
        # made sticky (see _sticky) or navigating away and back resets them.
        pc1, pc2 = st.columns(2)

        def _top_family_attribute():
            # The partition advisor's top suggestion (when it is a real one)
            # as the first attribute's default, so the first mine is the
            # advised one; its rows name attributes without the ``case:``
            # prefix the detected list keeps.
            if _advice and _advice[0]["score"] >= 0.1:
                top = _advice[0]["attribute"]
                for name in attr_names:
                    if name == top or name == f"case:{top}":
                        return name
            return attr_names[0]

        _sticky("family_attr1", _top_family_attribute, options=attr_names)
        attr1 = pc1.selectbox(
            "First attribute", options=attr_names, key="family_attr1",
        )
        _sticky_save("family_attr1")
        _attr2_opts = [_NONE_OPT] + [a for a in attr_names if a != attr1]
        _sticky("family_attr2", lambda: _NONE_OPT, options=_attr2_opts)
        attr2 = pc2.selectbox(
            "Second attribute (optional)",
            options=_attr2_opts,
            key="family_attr2",
        )
        _sticky_save("family_attr2")
        selected_attrs: Tuple[str, ...] = (
            (attr1,) if attr2 == _NONE_OPT else (attr1, attr2)
        )
        # Stash for the project gather (which runs on any view).
        st.session_state["cfg_family_attrs"] = list(selected_attrs)

        pc3, pc4, pc5 = st.columns(3)
        _sticky("cfg_family_min_cases",
                lambda: int(_rv("cfg_family_min_cases", 10)))
        family_min_cases = pc3.number_input(
            "Min cases per cell", min_value=1, max_value=100_000,
            step=1, key="cfg_family_min_cases",
            help=(
                "Combinations with fewer cases are skipped (shown "
                "grayed in the grid). Models mined from a handful of "
                "traces overfit badly."
            ),
        )
        _sticky_save("cfg_family_min_cases")
        _sticky("cfg_family_max_values",
                lambda: int(_rv("cfg_family_max_values", 8)))
        family_max_values = pc4.number_input(
            "Max values per attribute", min_value=2, max_value=20,
            step=1, key="cfg_family_max_values",
            help=(
                "Cardinality cap per axis; the least frequent values "
                "merge into an 'Other' bucket."
            ),
        )
        _sticky_save("cfg_family_max_values")
        _any_numeric = any(
            attr_type.get(a) == "integer" for a in selected_attrs
        )
        _sticky("cfg_family_bins", lambda: int(_rv("cfg_family_bins", 4)))
        family_bins = pc5.number_input(
            "Bins (numeric attributes)", min_value=2, max_value=10,
            step=1, disabled=not _any_numeric,
            key="cfg_family_bins",
            help=(
                "Numeric attributes (e.g. age) are partitioned into "
                "this many quantile ranges. A column with at most this "
                "many distinct whole-number values (e.g. priority levels "
                "1-5) gets one bin per value instead of ranges."
            ),
        )
        _sticky_save("cfg_family_bins")

        # Coverage heatmap BEFORE mining — see the cell sizes before
        # committing to mining N models. A first (unfiltered) pass
        # supplies the value axes for the per-attribute value filters;
        # the displayed preview then honours the filters.
        preview = None
        family_include_values = None
        try:
            base_preview = _family_preview(
                log_bytes, log_kind, csv_columns,
                selected_attrs, int(family_min_cases),
                int(family_max_values), int(family_bins),
                None, filter_spec, file_hash,
            )
            filter_cols = st.columns(len(selected_attrs))
            selections: Dict[str, Tuple[str, ...]] = {}
            for i, attr in enumerate(selected_attrs):
                display = (attr[len("case:"):]
                           if attr.startswith("case:") else attr)
                options = base_preview["axes"].get(display, [])
                _vkey = f"family_values_{attr}"
                _sticky(_vkey, lambda o=options: list(_rv(_vkey, o)),
                        options=options)
                picked = filter_cols[i].multiselect(
                    f"Values of {display}",
                    options=options,
                    key=_vkey,
                    help=(
                        "Deselect values to exclude them from the "
                        "family — their cases are dropped entirely."
                    ),
                )
                _sticky_save(_vkey)
                if picked and len(picked) < len(options):
                    selections[attr] = tuple(picked)
            family_include_values = (
                tuple(sorted(selections.items())) if selections else None
            )
            st.session_state["cfg_family_include_values"] = (
                family_include_values)
            preview = (
                base_preview if family_include_values is None
                else _family_preview(
                    log_bytes, log_kind, csv_columns,
                    selected_attrs, int(family_min_cases),
                    int(family_max_values), int(family_bins),
                    family_include_values, filter_spec, file_hash,
                )
            )
        except Exception as exc:
            st.error(
                f"Partitioning failed: {type(exc).__name__}: {exc}"
            )
            with st.expander("Show technical details"):
                st.code(traceback.format_exc(), language="text")

        if preview is not None:
            st.markdown("**Case coverage per combination** "
                        "(mined cells need ≥ min cases)")
            st.dataframe(preview["pivot"], width="stretch")
            pm1, pm2, pm3, pm4 = st.columns(4)
            pm1.metric("Cells to mine", preview["n_cells"])
            pm2.metric("Skipped (small)", preview["n_skipped"])
            cov = (
                preview["covered_cases"] / preview["total_cases"] * 100
                if preview["total_cases"] else 0.0
            )
            pm3.metric("Case coverage", f"{cov:.1f}%")
            pm4.metric("Dropped cases", preview["dropped_cases"])
            if prune_spec:
                st.caption(
                    ":material/content_cut: These numbers are the "
                    "partition's, before mining. The sidebar's **Infrequent "
                    "paths** settings then prune each model from its own "
                    "cases"
                    + (", and the cases on the removed paths are dropped, "
                       "so the mined family covers fewer cases than shown "
                       "here; which ones is only known once each model is "
                       "mined." if prune_spec[2] else "."))

            # The "merge identical plug-ins" option only shapes the umbrella
            # .jucm download, so it lives down in the Prepare-downloads
            # section (near the buttons it affects), not here before mining.
            run_family = st.button(
                "Mine model family", type="primary", key="run_family",
                disabled=preview["n_cells"] == 0,
            )
            # A project resumed with family attributes auto-mines the family
            # once, so opening this tab reproduces the family (and Compare)
            # rather than showing only the coverage preview. Consumed once.
            _family_auto = False
            if (not run_family and preview["n_cells"] > 0
                    and st.session_state.pop("_family_auto_mine", False)):
                run_family = True
                _family_auto = True
            if preview["n_cells"] == 0:
                st.session_state.pop("_family_auto_mine", False)
                st.warning(
                    "No combination reaches the minimum case count — "
                    "lower 'Min cases per cell' or pick different "
                    "attributes."
                )

            # NOTE: the notation style is deliberately NOT part of
            # this fingerprint — it only affects grid rendering,
            # which has its own cache (_render_family_grid). Toggling
            # UCM ↔ BPMN must never invalidate the mined family.
            # family_dedup is deliberately NOT in this fingerprint: it only
            # shapes the umbrella `.jucm` (built on demand by
            # _family_umbrella, which keys on it separately), not the mined
            # family — so toggling it must neither re-mine nor invalidate the
            # result (and re-mining is what raised the CacheReplayClosureError
            # when it was in the key).
            _family_fp = _arg_fingerprint(
                file_hash, log_kind, csv_columns, selected_attrs,
                int(family_min_cases), int(family_max_values),
                int(family_bins), family_include_values,
                noise_threshold, decomposition_spec,
                resource_attribute, effective_min_support,
                overlay_nodes, overlay_edges, filter_spec, prune_spec,
            )
            stashed_family_fp = st.session_state.get("family_fp")
            family_params_changed = (
                stashed_family_fp is not None
                and stashed_family_fp != _family_fp
            )
            if family_params_changed and not run_family:
                st.session_state.pop("family_fp", None)
                st.session_state.pop("family_result", None)

            if run_family:
                try:
                    with st.status("Mining model family...",
                                   expanded=True) as status:
                        fam = _mine_family(
                            log_bytes, log_kind, csv_columns,
                            selected_attrs, int(family_min_cases),
                            int(family_max_values), int(family_bins),
                            family_include_values,
                            noise_threshold, decomposition_spec,
                            resource_attribute, effective_min_support,
                            overlay_nodes, overlay_edges,
                            file_hash, filter_spec,
                            compute_traversal=_replay_ok,
                            _status=status,
                            _progress=_ProgressUI(status),
                            prune_spec=prune_spec,
                            cost_columns=cost_columns,
                        )
                        status.update(label="Done.", state="complete")
                    st.session_state["family_fp"] = _family_fp
                    st.session_state["family_result"] = fam
                    if _family_auto:
                        st.caption("Re-mined automatically from the loaded "
                                   "project.")
                except Exception as exc:
                    st.error(
                        f"Family mining failed: "
                        f"{type(exc).__name__}: {exc}"
                    )
                    with st.expander("Show technical details"):
                        st.code(traceback.format_exc(), language="text")
                    st.stop()

            fam = st.session_state.get("family_result")
            if fam is None:
                if family_params_changed:
                    st.info(
                        "Settings changed since the last run — click "
                        "**Mine model family** to regenerate."
                    )
                else:
                    st.info(
                        "Review the coverage above, then click "
                        "**Mine model family**."
                    )
            else:
                # Variation-point / plug-in counts come from the umbrella,
                # which is now assembled only when the user prepares
                # downloads — so they are shown there, next to the umbrella
                # download, rather than in this always-on row.
                fm1, fm2, fm3 = st.columns(3)
                fm1.metric("Models mined", fam["n_cells"])
                fm2.metric("Skipped cells", fam["n_skipped"])
                fcov = (
                    fam["covered_cases"] / fam["total_cases"] * 100
                    if fam["total_cases"] else 0.0
                )
                fm3.metric("Case coverage", f"{fcov:.1f}%")
                _prune_note(fam.get("prune"))

                # SVG is the default grid view: one 2-D vector matrix,
                # crisp at any zoom with selectable text, and cheap to
                # build (per-cell graphviz SVG, no rasterising). The PNG is
                # a download prepared on demand below. Cached per notation,
                # independent of mining — switching UCM ↔ BPMN re-renders
                # but never re-mines.
                grid_png = None  # rendered lazily (fallback / on-demand)
                # Each cell is its own graphviz run, so on a family with
                # many members a mute spinner leaves the user guessing
                # whether anything is happening. Count them instead.
                _grid_status = st.status(
                    f"Rendering family grid ({notation})…", expanded=False)

                def _grid_progress(done, total, label):
                    # LABEL ONLY. This callback fires inside a @st.cache_data
                    # function, so every element it touches is recorded for
                    # cache replay -- and a child element created on this
                    # status block (a progress bar was the original sin here)
                    # replays into a block that no longer exists, raising
                    # CacheReplayClosureError on the next cache hit. Mutating
                    # the status's own label replays safely. Same rule, and
                    # the same reason, as _ProgressUI.
                    total = max(total, 1)
                    pct = int(round(100 * min(done / total, 1.0)))
                    _grid_status.update(
                        label=f"Rendering family grid ({notation}) — "
                              f"{done} of {total} cells ({pct}%)"
                              + (f": {label}" if label else ""))

                grid_svg, grid_svg_err = _render_family_grid_svg(
                    st.session_state["family_fp"], style, fam["family"],
                    _progress=_grid_progress, **_view_heat_args(),
                )
                _grid_status.update(
                    label=f"Family grid rendered ({notation}).",
                    state="complete")
                if grid_svg is not None:
                    _svg_viewer(grid_svg, height=640, key="familysvg")
                    _fam_heat = (
                        _heat_note(
                            overlay_nodes[0] if overlay_nodes else None,
                            overlay_edges[0] if overlay_edges else None,
                            overlay_heat_scope)
                        if overlay_heatmap else "")
                    st.caption(
                        "One panel per combination (rows × columns) — "
                        "captions show each cell's case count and share of "
                        "the log. Vector SVG: Ctrl + scroll to zoom, drag to pan; "
                        "for a decomposed member, click a stub to jump to "
                        "its sub-map. Download SVG or a raster PNG below."
                        + _fam_heat
                    )
                else:
                    # SVG failed — fall back to the raster grid so the
                    # family stays visible, and say why.
                    with st.spinner(f"Rendering family grid ({notation})..."):
                        grid_png, grid_preview, grid_error = (
                            _render_family_grid(
                                st.session_state["family_fp"], style,
                                fam["family"], **_view_heat_args(),
                            )
                        )
                    if grid_preview is not None:
                        _fb64 = base64.b64encode(grid_preview).decode("ascii")
                        st.markdown(
                            f'<img src="data:image/png;base64,{_fb64}" '
                            f'width="{_DISPLAY_WIDTH_PX}" '
                            f'style="max-width:100%; height:auto; '
                            f'cursor: zoom-in;" data-opentab="1" '
                            f'title="Double-click to open in a new browser tab" '
                            f'alt="Model family grid" />',
                            unsafe_allow_html=True,
                        )
                        st.caption(
                            f"SVG render failed ({grid_svg_err}); showing "
                            "the raster grid. Double-click to open it in a "
                            "new browser tab."
                        )
                        _open_image_in_tab_button(
                            _fb64, label="Open grid in new tab ⧉")
                    elif grid_error:
                        st.warning(f"Grid rendering unavailable: {grid_error}")

                st.subheader("Cells")
                st.dataframe(
                    fam["summary_df"], width="stretch",
                    hide_index=True,
                )

                st.subheader("Downloads")
                stem = Path(log_name).stem
                _fam_fp = st.session_state["family_fp"]
                # The download files (per-cell zip, combined and umbrella
                # .jucm, grid PNG, interactive report) are the expensive,
                # download-only artifacts — the umbrella and combined
                # assemblies alone dominate a family mine. They are built
                # only when the user asks, on one button, so mining a family
                # just to browse the grid stays fast. The flag is keyed by
                # the mine fingerprint, so a re-mine collapses it again.
                _dl_ready = f"family_dl::{_fam_fp}"
                if not st.session_state.get(_dl_ready):
                    st.caption(
                        "Prepares the model files — per-cell models (.zip), "
                        "combined and umbrella `.jucm`, the raster grid PNG, "
                        "and the interactive report — plus the umbrella's "
                        "variation-point counts. Built only when you ask, so "
                        "mining stays fast. (The grid SVG above is already "
                        "vector-quality.)"
                    )
                    if st.button("⬇ Prepare downloads", type="primary",
                                 key="family_prep_dl"):
                        st.session_state[_dl_ready] = True
                        st.rerun()
                else:
                    # Shapes only the umbrella .jucm, so it sits here by the
                    # downloads. Keyed on the mine fingerprint (per family).
                    # Toggling it rebuilds just the umbrella (which caches on
                    # it), never the family.
                    # A restored project stashes its de-dup value as pending
                    # (the checkbox key needs the family fingerprint, unknown at
                    # load); consume it here so a resumed project's setting
                    # takes effect. Seed the key (no value=, so no "set via
                    # Session State API" warning) then let the widget own it.
                    _dedup_key = f"family_dedup::{_fam_fp}"
                    if ("_pending_family_dedup" in st.session_state
                            and _dedup_key not in st.session_state):
                        st.session_state[_dedup_key] = bool(
                            st.session_state.pop("_pending_family_dedup"))
                    st.session_state.setdefault(_dedup_key, False)
                    family_dedup = st.checkbox(
                        "Merge behaviourally identical plug-ins (umbrella)",
                        key=_dedup_key,
                        help="Combinations whose mined process trees are "
                             "identical share one plug-in map, its condition "
                             "the simplified OR of the members'. Off by "
                             "default — it only shapes the umbrella `.jucm` "
                             "below and the merge costs extra CPU.")
                    st.session_state["cfg_family_dedup"] = family_dedup
                    with st.spinner("Building download files…"):
                        _df = _filtered_log_df(
                            log_bytes, log_kind, csv_columns, filter_spec,
                            file_hash)
                        _umb_bytes, _n_vp, _n_pl = _family_umbrella(
                            _fam_fp, fam["family"], _df, family_dedup,
                            overlay_nodes, overlay_edges)
                        _combined = _family_combined_jucm(
                            _fam_fp, fam["family"], _df,
                            overlay_nodes, overlay_edges)
                        _zip = _family_zip_bytes(_fam_fp, fam["family"])
                        _report_bytes, _report_error = _build_family_report(
                            _fam_fp, style, fam["family"], fam["stats"],
                            currency=currency, **_view_heat_args())
                        _grid_png, _, _grid_png_err = _render_family_grid(
                            _fam_fp, style, fam["family"], **_view_heat_args())
                        try:
                            _fam_bpmn = _family_bpmn_zip(
                                _fam_fp, fam["family"], _umb_bytes,
                                **_view_heat_args())
                            _fam_bpmn_err = None
                        except Exception as _exc:
                            _fam_bpmn, _fam_bpmn_err = None, str(_exc)

                    # Umbrella-derived metrics, shown here beside the umbrella
                    # file because that is what they describe (and what was
                    # just assembled to compute them).
                    umc1, umc2 = st.columns(2)
                    umc1.metric(
                        "Variation points", _n_vp,
                        help=(
                            "Dynamic stubs on the umbrella's root map — "
                            "the places where the cell processes actually "
                            "diverge. Structure outside the stubs is "
                            "shared by every combination."
                        ),
                    )
                    umc2.metric(
                        "Variant plug-ins", _n_pl,
                        help=(
                            "Total conditioned plug-in maps across the "
                            "variation points, after merging behaviourally "
                            "identical variants (when enabled)."
                        ),
                    )

                    fd1, fd2, fd3, fd4, fd5, fd6 = st.columns(6)
                    fd1.download_button(
                        "Per-cell models (.zip)", data=_zip,
                        file_name=_safe_download_name(f"{stem}_family", ".zip"),
                        mime="application/zip",
                    )
                    fd2.download_button(
                        "Combined .jucm", data=_combined,
                        file_name=_safe_download_name(
                            f"{stem}_family_combined", ".jucm",
                        ),
                        mime="application/xml",
                        help="Every cell model as an independent root map "
                             "in one file (shared definitions).",
                    )
                    fd3.download_button(
                        "Umbrella .jucm (dynamic stub)", data=_umb_bytes,
                        file_name=_safe_download_name(
                            f"{stem}_family_umbrella", ".jucm",
                        ),
                        mime="application/xml",
                        help="Overarching model: dynamic stub + one "
                             "conditioned plug-in per (merged) cell + one "
                             "strategy per combination.",
                    )
                    if grid_svg is not None:
                        fd4.download_button(
                            "Grid SVG", data=grid_svg.encode("utf-8"),
                            file_name=_safe_download_name(
                                f"{stem}_family_grid_{style}", ".svg",
                            ),
                            mime="image/svg+xml",
                            help="Vector grid — crisp at any zoom, text "
                                 "selectable.",
                        )
                    elif grid_svg_err:
                        fd4.caption(f"SVG unavailable: {grid_svg_err}")
                    if _grid_png is not None:
                        fd4.download_button(
                            "Grid PNG", data=_grid_png,
                            file_name=_safe_download_name(
                                f"{stem}_family_grid_{style}", ".png",
                            ),
                            mime="image/png", key="family_grid_png_download",
                        )
                    elif _grid_png_err:
                        fd4.caption(f"PNG unavailable: {_grid_png_err}")
                    if _report_bytes is not None:
                        fd5.download_button(
                            "Interactive report (.html)", data=_report_bytes,
                            file_name=_safe_download_name(
                                f"{stem}_family_report", ".html",
                            ),
                            mime="text/html",
                            help="Self-contained statistics report — "
                                 "sortable tables, heatmaps, pairwise "
                                 "process comparison with model images. "
                                 "Opens offline in any browser; see the "
                                 "Compare tab for the interactive version.",
                        )
                    elif _report_error:
                        fd5.caption(f"Report unavailable: {_report_error}")
                    if _fam_bpmn is not None:
                        fd6.download_button(
                            "BPMN 2.0 (.zip)", data=_fam_bpmn,
                            file_name=_safe_download_name(
                                f"{stem}_family_bpmn", ".zip",
                            ),
                            mime="application/zip",
                            help="One standard BPMN 2.0 file per cell plus "
                                 "the umbrella as family_umbrella.bpmn (its "
                                 "variation points are inclusive choices "
                                 "over the cell plug-ins, each a drill-down "
                                 "sub-process). Components become "
                                 "lanes; the active heat-map rides as "
                                 "colours, on the family-wide scale when "
                                 "that scope is selected.",
                        )
                    elif _fam_bpmn_err:
                        fd6.caption(f"BPMN unavailable: {_fam_bpmn_err}")

# ===== Compare view =======================================================
if _view == "Compare":
    st.subheader("Compare the family's processes")
    _cmp_fam = st.session_state.get("family_result")
    if _cmp_fam is None or "stats" not in _cmp_fam:
        st.info(
            "Mine a model family in the **Family** tab first — this tab "
            "ranks its combinations and compares any two of them side "
            "by side (statistics, models, activities, and choices)."
        )
    else:
        _stats = _cmp_fam["stats"]
        _prune_note(_cmp_fam.get("prune"))
        _cmp_fp = st.session_state.get("family_fp", "")
        _labels = _stats.cell_labels

        # ---- family-wide ranking table --------------------------------
        st.markdown(
            "**Family overview** — one row per combination; click a "
            "column header to rank. Durations are per case; "
            "`duration_total_s` is the **total** across all of the "
            "cell's cases"
            + (", and so are the costs (`cost_total`)."
               if getattr(_stats, "has_cost", False) else ".")
        )
        _proc = _stats.process_frame()
        # Explicit format per column — raw floats would print with
        # full precision (e.g. 13.929231); never show more than two
        # decimals.
        _proc_fmts = {}
        for _c in _proc.columns:
            if _c.startswith("duration_"):
                _proc_fmts[_c] = _fmt_duration_s
            elif _c.startswith("cost_"):
                _proc_fmts[_c] = lambda v: _fmt_cost_v(v, currency)
            elif _c.startswith("events_per_case"):
                _proc_fmts[_c] = "{:.2f}"
            elif _c == "rework_case_fraction":
                _proc_fmts[_c] = "{:.1%}"
            elif _c == "rework_mean_repeats":
                _proc_fmts[_c] = "{:.2f}"
            elif _c.endswith("_pct"):
                _proc_fmts[_c] = "{:.1f}%"
            else:
                _proc_fmts[_c] = "{:,.0f}"
        st.dataframe(
            _heat_styler(_proc, _proc_fmts), width="stretch",
        )
        if not _stats.has_intervals:
            st.caption(
                "No `start_timestamp` column in this log — activity "
                "service times are not derivable (case durations and "
                "frequencies are unaffected)."
            )

        st.divider()

        # ---- pair selection --------------------------------------------
        # Main-area selectboxes, so make them sticky (survive leaving/returning
        # to the view). The first-render default comes from a resumed project
        # best-effort (_rv), clamped to the cells the family actually has.
        sc1, sc2 = st.columns(2)
        _sticky("cmp_cell_a", lambda: _rv("cmp_cell_a", None) or _labels[0],
                options=_labels)
        _a_label = sc1.selectbox("Process A", _labels, key="cmp_cell_a")
        _sticky_save("cmp_cell_a")
        _sticky("cmp_cell_b",
                lambda: _rv("cmp_cell_b", None) or _labels[min(1, len(_labels) - 1)],
                options=_labels)
        _b_label = sc2.selectbox("Process B", _labels, key="cmp_cell_b")
        _sticky_save("cmp_cell_b")
        _ia, _ib = _labels.index(_a_label), _labels.index(_b_label)
        _A, _B = _stats.cells[_ia], _stats.cells[_ib]

        _card_defs = [
            ("Cases", lambda c: c.n_cases, lambda v: f"{v:,.0f}",
             "normal"),
            ("Events/case (mean)",
             lambda c: c.events_per_case.get("mean"),
             lambda v: f"{v:.1f}", "normal"),
            ("Variants", lambda c: c.variants.get("n_variants"),
             lambda v: f"{v:,.0f}", "normal"),
            ("Rework rate (cases w/ a repeat)",
             lambda c: c.rework.get("case_fraction"),
             lambda v: f"{v * 100:.0f}%", "inverse"),
        ]
        if _stats.has_timestamps:
            _card_defs[2:2] = [
                ("Mean duration", lambda c: c.duration.get("mean"),
                 _fmt_duration_s, "inverse"),
                ("Median duration", lambda c: c.duration.get("median"),
                 _fmt_duration_s, "inverse"),
                ("TOTAL duration", lambda c: c.duration.get("total"),
                 _fmt_duration_s, "inverse"),
            ]
        if getattr(_stats, "has_cost", False):
            _card_defs[-1:-1] = [
                ("Mean cost / case", lambda c: c.cost.get("mean"),
                 lambda v: _fmt_cost_v(v, currency), "inverse"),
                ("Median cost / case", lambda c: c.cost.get("median"),
                 lambda v: _fmt_cost_v(v, currency), "inverse"),
                ("TOTAL cost", lambda c: c.cost.get("total"),
                 lambda v: _fmt_cost_v(v, currency), "inverse"),
            ]
        # Rows of three — six side-by-side columns truncate the
        # "A -> B" values on ordinary screens.
        _cards = []
        for _row_start in range(0, len(_card_defs), 3):
            _n = min(3, len(_card_defs) - _row_start)
            _cards.extend(st.columns(3)[:_n])
        for _col, (_t, _get, _fmt, _dcolor) in zip(_cards, _card_defs):
            _va, _vb = _get(_A), _get(_B)
            if _va is None or _vb is None:
                _col.metric(_t, "—")
                continue
            _d = _vb - _va
            _delta = ("+" if _d > 0 else "") + _fmt(_d) + (
                f" ({_d / abs(_va) * 100:+.0f}%)" if _va else ""
            )
            _col.metric(
                _t, f"{_fmt(_va)} → {_fmt(_vb)}",
                delta=_delta if _d else None,
                delta_color=_dcolor if _d else "off",
                help="A → B; the delta is B minus A.",
            )

        # ---- models side by side ----------------------------------------
        # SVG is the on-screen default (crisp zoom/pan, selectable text);
        # a decomposed member's stubs are clickable and stay inside that
        # member. PNG stays available as a download.
        st.caption("Zoom and drag to pan each model. For a decomposed "
                   "member, click a stub to jump to its sub-map; a "
                   "dynamic stub opens a plug-in picker."
                   + (_heat_note(
                       overlay_nodes[0] if overlay_nodes else None,
                       overlay_edges[0] if overlay_edges else None,
                       overlay_heat_scope) if overlay_heatmap else ""))
        _cmp_stem = Path(log_name).stem
        _imc = st.columns(2)
        for _col, _tag, _idx, _cell in (
                (_imc[0], "A", _ia, _A), (_imc[1], "B", _ib, _B)):
            with _col:
                _cap = (
                    f"{_tag} — {_cell.label} · n={_cell.n_cases} "
                    f"({_cell.coverage * 100:.1f}% of the log)"
                )
                _csvg = _render_family_cell_svg(
                    _cmp_fp, style, _idx, _cmp_fam["family"],
                    currency=currency, **_view_heat_args(),
                )
                if _csvg is not None:
                    _svg_viewer(_csvg, height=460, key=f"cmpsvg{_tag}")
                    st.caption(_cap)
                    _dlc = st.columns(2)
                    _dlc[0].download_button(
                        "SVG", data=_csvg.encode("utf-8"),
                        file_name=_safe_download_name(
                            f"{_cmp_stem}_compare_{_tag}_{style}", ".svg"),
                        mime="image/svg+xml", key=f"cmpsvgdl{_tag}",
                    )
                    _png = _render_family_cell(
                        _cmp_fp, style, _idx, _cmp_fam["family"],
                        **_view_heat_args(),
                    )
                    if _png is not None:
                        _dlc[1].download_button(
                            "PNG", data=_png,
                            file_name=_safe_download_name(
                                f"{_cmp_stem}_compare_{_tag}_{style}", ".png"),
                            mime="image/png", key=f"cmppngdl{_tag}",
                        )
                    continue
                # SVG unavailable — fall back to the PNG image (with the
                # shared double-click-to-open-in-a-new-tab behaviour).
                _png = _render_family_cell(
                    _cmp_fp, style, _idx, _cmp_fam["family"],
                    **_view_heat_args(),
                )
                if _png is not None:
                    _cb64 = base64.b64encode(_png).decode("ascii")
                    st.markdown(
                        f'<img src="data:image/png;base64,{_cb64}" '
                        f'style="max-width:100%; height:auto; '
                        f'cursor: zoom-in;" '
                        f'data-opentab="1" '
                        f'title="Double-click to open in a new browser tab" '
                        f'alt="Compare {_tag} model" />',
                        unsafe_allow_html=True,
                    )
                    st.caption(_cap)
                else:
                    st.caption(_cap + " — rendering unavailable")

        # ---- activity / edge comparison ---------------------------------
        def _delta_frame(names, entry_of, key, per_case, kind,
                         row_name):
            """Rows: A value, B value, Δ, ratio for every named entry
            present in either cell; returns (frame, formats). ``kind``
            is ``"count"`` | ``"time"`` | ``"ratio"`` | ``"cost"``."""
            is_time = kind == "time"
            rows = []
            for name in names:
                ea = entry_of(_A, name) or {}
                eb = entry_of(_B, name) or {}
                va, vb = ea.get(key), eb.get(key)
                if va is None and vb is None:
                    continue
                if per_case and kind == "count":
                    va = None if va is None else va / _A.n_cases
                    vb = None if vb is None else vb / _B.n_cases
                rows.append({
                    row_name: name,
                    f"A — {_A.label}": va,
                    f"B — {_B.label}": vb,
                    "Δ (B−A)": (
                        vb - va if va is not None and vb is not None
                        else None
                    ),
                    "ratio B/A": (
                        vb / va
                        if va not in (None, 0) and vb is not None
                        else None
                    ),
                })
            frame = pd.DataFrame(rows).set_index(row_name)
            if is_time:
                fmts = {c: _fmt_duration_s for c in frame.columns
                        if c != "ratio B/A"}
            elif kind == "cost":
                fmts = {c: (lambda v: _fmt_cost_v(v, currency))
        for c in frame.columns
                        if c != "ratio B/A"}
            elif kind == "ratio":
                fmts = {c: "{:.1%}" for c in frame.columns
                        if c != "ratio B/A"}
            elif per_case:
                fmts = {c: "{:.2f}" for c in frame.columns
                        if c != "ratio B/A"}
            else:
                fmts = {c: "{:,.0f}" for c in frame.columns
                        if c != "ratio B/A"}
            fmts["ratio B/A"] = "{:.2f}×"
            return frame, fmts

        st.markdown("**Activity comparison** (Δ and ratio are B vs A)")
        _metric_opts = [
            ("frequency", "frequency (executions)", "count"),
            ("relative_frequency", "relative frequency (share of events)",
             "ratio"),
            ("case_coverage", "case coverage (cases)", "count"),
            ("repeat_frequency", "repeat frequency (rework executions)",
             "count"),
        ]
        if _stats.has_intervals:
            _metric_opts += [
                ("mean_time", "mean service time", "time"),
                ("median_time", "median service time", "time"),
                ("min_time", "min service time", "time"),
                ("max_time", "max service time", "time"),
                ("std_time", "std service time", "time"),
                ("p90_time", "P90 service time", "time"),
                ("p95_time", "P95 service time", "time"),
                ("total_time", "total service time", "time"),
            ]
        if _stats.has_timestamps:
            # Sojourn = time since the case's previous event — the
            # activity-level time statistic that works WITHOUT a
            # start_timestamp column.
            _metric_opts += [
                ("sojourn_mean_time",
                 "mean sojourn time (since previous event)", "time"),
                ("sojourn_median_time", "median sojourn time", "time"),
                ("sojourn_min_time", "min sojourn time", "time"),
                ("sojourn_max_time", "max sojourn time", "time"),
                ("sojourn_std_time", "std sojourn time", "time"),
                ("sojourn_p90_time", "P90 sojourn time", "time"),
                ("sojourn_p95_time", "P95 sojourn time", "time"),
                ("sojourn_total_time", "total sojourn time", "time"),
            ]
        if getattr(_stats, "has_cost", False):
            # The overlay's eight cost aggregates per execution.
            _metric_opts += [
                ("cost_mean", "mean cost (per execution)", "cost"),
                ("cost_median", "median cost", "cost"),
                ("cost_min", "min cost", "cost"),
                ("cost_max", "max cost", "cost"),
                ("cost_std", "std cost", "cost"),
                ("cost_p90", "P90 cost", "cost"),
                ("cost_p95", "P95 cost", "cost"),
                ("cost_total", "total cost", "cost"),
            ]
        ac1, ac2 = st.columns([2, 1])
        _m_label = ac1.selectbox(
            "Metric", [m[1] for m in _metric_opts], key="cmp_metric",
        )
        _m_key, _, _m_kind = next(
            m for m in _metric_opts if m[1] == _m_label
        )
        _per_case = ac2.checkbox(
            "Per case", value=False, key="cmp_percase",
            disabled=_m_kind != "count",
            help="Divide by the cell's case count — cells differ "
                 "hugely in size, so absolute counts mislead.",
        )
        _cmp_df, _cmp_fmts = _delta_frame(
            _stats.activity_names,
            lambda c, n: c.activity.get(n), _m_key,
            _per_case, _m_kind, "activity",
        )
        st.dataframe(
            _heat_styler(_cmp_df, _cmp_fmts), width="stretch",
        )

        if _stats.edge_names:
            _wait_label = (
                "waiting time" if _stats.has_intervals
                else "waiting time (completion-to-completion)"
            )
            st.markdown(
                "**Edge comparison** — directly-follows handovers "
                "between two activities (Δ and ratio are B vs A)"
            )
            _e_opts = [
                ("frequency", "frequency (traversals)", "count"),
                ("case_frequency", "case frequency (distinct cases)",
                 "count"),
                ("relative_frequency",
                 "relative frequency (share of traversals)", "ratio"),
                ("mean_time", f"mean {_wait_label}", "time"),
                ("median_time", f"median {_wait_label}", "time"),
                ("min_time", f"min {_wait_label}", "time"),
                ("max_time", f"max {_wait_label}", "time"),
                ("std_time", f"std {_wait_label}", "time"),
                ("p90_time", f"P90 {_wait_label}", "time"),
                ("p95_time", f"P95 {_wait_label}", "time"),
                ("total_time", f"total {_wait_label}", "time"),
            ]
            ec1, ec2 = st.columns([2, 1])
            _e_label = ec1.selectbox(
                "Edge metric", [m[1] for m in _e_opts],
                key="cmp_emetric",
            )
            _e_key, _, _e_kind = next(
                m for m in _e_opts if m[1] == _e_label
            )
            _e_per_case = ec2.checkbox(
                "Per case", value=False, key="cmp_epercase",
                disabled=_e_kind != "count",
            )
            _edge_df, _edge_fmts = _delta_frame(
                _stats.edge_names,
                lambda c, n: c.edges.get(n), _e_key,
                _e_per_case, _e_kind, "edge",
            )
            st.dataframe(
                _heat_styler(_edge_df, _edge_fmts),
                width="stretch",
            )
            if not _stats.has_intervals:
                st.caption(
                    "Single-timestamp log: waiting times are measured "
                    "completion-to-completion, so they include the "
                    "successor activity's own duration."
                )

        # ---- choices ------------------------------------------------------
        st.markdown("**Choices** — OR-fork branch shares, aligned "
                    "across the family")
        if not _stats.choices:
            st.caption("The family's processes contain no OR-fork "
                       "choices.")
        for _ch in _stats.choices:
            _meta = ("shared skeleton fork" if _ch.shared
                     else "variation-point fork (not in every process)")
            if _ch.inside_loop:
                _meta += (" · inside a loop — counts are evaluations "
                          "across iterations")
            with st.expander(_ch.full_name,
                             expanded=len(_stats.choices) <= 6):
                st.caption(_meta)
                _ch_rows = {}
                for _tag, _idx2, _cell2 in (
                        ("A — " + _A.label, _ia, _A),
                        ("B — " + _B.label, _ib, _B)):
                    _counts = _ch.counts[_idx2]
                    if _counts is None:
                        _ch_rows[_tag] = {
                            b: None for b in _ch.branches
                        }
                        continue
                    _total = sum(_counts) or 1
                    _ch_rows[_tag] = {
                        b: c / _total * 100
                        for b, c in zip(_ch.branches, _counts)
                    }
                    _ch_rows[_tag]["n"] = sum(_counts)
                _ch_df = pd.DataFrame.from_dict(_ch_rows, orient="index")
                _ch_fmts = {b: "{:.1f}%" for b in _ch.branches}
                _ch_fmts["n"] = "{:,.0f}"
                st.dataframe(
                    _heat_styler(_ch_df, _ch_fmts),
                    width="stretch",
                )

        # ---- report download ----------------------------------------------
        st.divider()
        _rep_bytes, _rep_err = _build_family_report(
            _cmp_fp, style, _cmp_fam["family"], _stats,
            currency=currency, **_view_heat_args(),
        )
        if _rep_bytes is not None:
            st.download_button(
                "Download the interactive report (.html)",
                data=_rep_bytes,
                file_name=_safe_download_name(
                    f"{Path(log_name).stem}_family_report", ".html",
                ),
                mime="text/html",
                help="Everything on this tab (and more) as ONE "
                     "self-contained offline HTML file — sortable "
                     "heat-mapped tables, pair comparison with the "
                     "model images embedded, choice bars, and a model "
                     "gallery. Open it several times to compare "
                     "several pairs side by side.",
                key="cmp_report_dl",
            )
        elif _rep_err:
            st.caption(f"Report unavailable: {_rep_err}")

# ===== Dashboards view =====================================================
if _view == "Dashboards":
    st.caption(
        "Build widgets from a metric catalog over this log — filter, "
        "segment by resource / time / case attribute, set targets, and "
        "drill into any cell. **✦ Suggest** proposes whole dashboards from "
        "the log itself, each widget with its reason. Everything below is computed **in your "
        "browser** from a compact snapshot of the log, which is why the "
        "exported HTML stays interactive offline: the export is this "
        "same view."
    )

    # Behavioural variants come from the replay the Model view already
    # ran; when the user skipped that replay there is nothing to regroup,
    # and the dashboard simply has no such axis.
    _bv_noise = float(noise_threshold) if _replay_ok else None
    # The hand-over network, when the Model view mined it or a saved
    # dashboard uses it: its per-case figures join the fact table (the
    # ``handover*`` metrics, the Hand-over of work suggestion) and its SVG
    # serves a pinned widget. Otherwise offer to mine it here.
    _ho_net, _ho_fp = _handover_net_for_dashboard(
        mined, log_bytes, log_kind, csv_columns, noise_threshold,
        filter_spec, prune_spec, resource_attribute, file_hash,
        cost_columns)
    if (_ho_net is None and resource_attribute.strip() and mined is not None
            and not split_attribute):
        if st.button("Mine the hand-over network", key="ho_mine_dash",
                     help="Adds the hand-over metrics (hand-offs, "
                          "performers and delays per case) to the catalog, "
                          "proposes a Hand-over of work dashboard, and lets "
                          "the network be pinned. Replays each distinct "
                          "sequence once more; cached afterwards."):
            st.session_state[_handover_flag(file_hash)] = True
            st.rerun()
    try:
        _ft = _fact_table(log_bytes, log_kind, csv_columns, log_name,
                          filter_spec, file_hash, _bv_noise, prune_spec,
                          _ho_fp, _ho_net, cost_columns, currency)
    except Exception as exc:
        st.error(
            f"Could not prepare dashboard data: {type(exc).__name__}: {exc}"
        )
        with st.expander("Show technical details"):
            st.code(traceback.format_exc(), language="text")
        st.stop()

    if _ft.sampled:
        st.warning(
            f"This log is too large to send to the browser whole, so the "
            f"dashboard is computed from a random sample of "
            f"{_ft.n_cases:,} of {_ft.sampled_from:,} cases. Every value "
            f"below is an estimate."
        )
    if _ft.dropped_events:
        st.warning(
            f"{_ft.dropped_events:,} events were excluded because their "
            f"timestamp could not be parsed."
        )

    # Model widgets and the report's model section both render from SVG
    # now — no PNG is produced here. One SVG per notation serves both: a
    # data URI for a model widget's <img>, and the raw SVG for the
    # report's zoom/pan viewer. The render is cached per style, so both
    # notations cost one render each rather than one per rerun.
    _renders: Dict[str, str] = {}
    _model_svgs: Dict[str, str] = {}
    # Same heat-map settings the Model view renders with, so a model pinned to
    # the dashboard keeps its performance overlay (the perf sub-lines ride in
    # the .jucm; this carries the render-time heat-map colour/thickness).
    _dash_heat = _model_heat_kwargs()
    for _style, _label in (("ucm", "ucm"), ("bpmn", "bpmn")):
        try:
            _svg = _render_svg_cached(mined["jucm"], _style, currency=currency,
                                      **_dash_heat)
            _model_svgs[_label] = _svg
            _renders[_label] = (
                "data:image/svg+xml;base64,"
                + base64.b64encode(_svg.encode("utf-8")).decode("ascii")
            )
        except Exception:
            # A notation that will not render must not take the whole
            # dashboard down; the widget falls back to a placeholder.
            pass

    # Fold the mined family's statistics report into the session report as
    # a Family section (only when a family has been mined for this log).
    # The report is a self-contained HTML doc (families/report.py); the
    # client-built session report embeds it whole in an <iframe>. Cached
    # per (family, style) via _build_family_report.
    _family_report_html = ""
    _fam = st.session_state.get("family_result")
    if _fam and _fam.get("stats") is not None:
        _fr_bytes, _fr_err = _build_family_report(
            st.session_state.get("family_fp", ""), style,
            _fam["family"], _fam["stats"],
            **_view_heat_args(),
        )
        if _fr_bytes is not None:
            _family_report_html = _fr_bytes.decode("utf-8")

    # The log's first dashboard opens on the proposer's Overview — widgets
    # chosen for this log — rather than on a fixed starter. It is only a
    # seed: a dashboard set already saved in the browser, or restored from a
    # project, wins.
    _sugg_json = _dashboard_suggestions(log_bytes, log_kind, csv_columns,
                                        log_name, filter_spec, file_hash,
                                        _bv_noise, prune_spec, _ho_fp,
                                        _ho_net, cost_columns, currency)
    _sugg = _json.loads(_sugg_json)
    _specs_json = _json.dumps(_sugg[0]["specs"] if _sugg
                              else _DEFAULT_DASHBOARD_SPECS)
    # The hand-over network, when the Model view mined it or a saved
    # dashboard pins it (see _handover_svg_for_dashboard).
    _ho_dash_svg = _handover_svg_for_dashboard(_ho_net)
    _html = _dashboard_html_cached(
        _ft, _specs_json, "Overview",
        tuple(sorted(_renders.items())), file_hash, False, _theme,
        tuple(sorted(_model_svgs.items())),
        _family_report_html,
        # The fact table is built from the FILTERED log; the file hash above
        # only identifies the file. Without this the cache can serve a
        # dashboard built from a different filter's data.
        filter_spec,
        _sugg_json,
        # The behavioural variants are relative to the pruned tree.
        (_bv_noise, prune_spec),
        handover_svg=_ho_dash_svg,
    )

    # A pin carries a fresh id per click, so it must not reach the cache
    # key — it would miss every time and rebuild a 1 MB document for
    # nothing. Splice it into the cached config instead. The island skips
    # ids it has already applied, so re-sending the same one across
    # reruns is harmless; it stays until the log or the theme changes.
    _pin = st.session_state.get("pending_pin")
    if _pin:
        _html = _html.replace(
            '"pendingPin":null',
            '"pendingPin":' + _json.dumps(_pin, separators=(",", ":"))
                              .replace("</", "<\\/"),
            1,
        )

    # Restore generation: bumped when the bridge writes a resumed project's
    # dashboards into localStorage (see _run_dashboards_bridge). Appended as an
    # HTML comment so the island's srcdoc changes exactly once per restore,
    # forcing the (otherwise-cached, unchanged) iframe to reload and re-read the
    # freshly written registry — without which a same-log resume would leave the
    # on-screen island stale until the user navigates away and back.
    _dash_gen = int(st.session_state.get("_dash_gen", 0))
    if _dash_gen:
        _html = _html + f"\n<!-- dash-restore-gen:{_dash_gen} -->"

    # The island owns its own scrolling; a fixed height keeps the page
    # from growing an outer scrollbar around an inner one.
    _embed_html(_html, height=760, scrolling=True)

    with st.expander("About these numbers"):
        st.markdown(
            f"""
**Data.** {_ft.n_cases:,} cases · {_ft.n_events:,} events ·
{len(_ft.activities)} activities ·
{"interval log (service and waiting times available)"
 if _ft.interval_log else
 "single-timestamp log (service/waiting times need a `start_timestamp` "
 "column; sojourn times work on any log)"}.

**Where the widgets live.** Widgets you add are saved **in this
browser**, not on the server — the view is an embedded page and cannot
write back to Streamlit. They survive a reload and a re-mine, and are
kept per log. Clearing site data clears them.

**Semantics.** Missing values leave the denominator rather than counting
as zero, percentiles interpolate linearly (matching the model overlays
and family reports), and activity time metrics are case-weighted — see
[docs/metrics.md](https://github.com/ProcessMining-uOttawa/pm4py-ucm/blob/main/docs/metrics.md)
and
[docs/dashboards.md](https://github.com/ProcessMining-uOttawa/pm4py-ucm/blob/main/docs/dashboards.md).
            """
        )
