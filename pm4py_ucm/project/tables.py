"""Reading a table (CSV, Excel, Parquet) as an event log: which file it is,
which column is what, and what its cells mean.

The web app and the MCP server read tables here (#164), so both see the same
log. The exported script carries its own copy of the same rules, held to
these by the parity corpus (``tests/test_parity.py``).
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import pm4py

from .logs import read_xes

# The log kinds that go through the column-mapping panel. A ``csv_columns``
# mapping applies to all three; the readers differ (see read_table_bytes).
TABLE_KINDS = ("csv", "xlsx", "parquet")


TABLE_SUFFIXES = {
    ".csv": "csv", ".tsv": "csv", ".txt": "csv",
    ".xlsx": "xlsx", ".xlsm": "xlsx", ".xls": "xlsx",
    ".parquet": "parquet", ".pq": "parquet",
}


#: (the app's session key, candidate names, whether the role is optional),
#: for guessing which column is what. The first five rows are, in order, the first five
# elements of ``csv_columns``; the start timestamp is the optional seventh
# (see ``mapping_tuple``).
COLUMN_CANDIDATES = [
    ("csv_case",      ("case:concept:name", "case_id", "case", "caseid", "case id"), False),
    ("csv_activity",  ("concept:name", "activity", "activityname", "event", "task",
                       "activity name", "activity_name"),                            False),
    ("csv_timestamp", ("time:timestamp", "timestamp", "time", "datetime", "date",
                       "complete timestamp", "complete_timestamp",
                       "end_timestamp", "end timestamp", "end_time", "end"),         False),
    ("csv_role",      ("org:role", "role"),                                          True),
    ("csv_resource",  ("org:resource", "resource", "user", "performer"),             True),
    ("csv_start",     ("start_timestamp", "start timestamp", "start_time",
                       "start time", "starttime", "start"),                          True),
]


#: Names recognised since 0.10.4. They come last above, so that a table that
#: was read without them is read as before.
_LATER_NAMES = {"csv_case": {"case id"},
                "csv_activity": {"activity name", "activity_name"}}


def competing_columns(columns) -> "Dict[str, List[str]]":
    """By key of :data:`COLUMN_CANDIDATES`, the columns that could each be
    it, one of them by a later name: the names cannot tell which is meant.
    A standard XES name settles it."""
    found = {}
    for key, wanted, _optional in COLUMN_CANDIDATES:
        named = [c for c in columns if c.lower() in wanted]
        later = _LATER_NAMES.get(key, set())
        if len(named) > 1 and any(c.lower() in later for c in named) \
                and not any(":" in c for c in named):
            found[key] = named
    return found


def table_kind(name: str) -> "Optional[str]":
    """``"csv"`` / ``"xlsx"`` / ``"parquet"`` from a file name, or None."""
    low = (name or "").lower()
    for suffix, kind in TABLE_SUFFIXES.items():
        if low.endswith(suffix):
            return kind
    return None


def zip_table_member(zip_bytes: bytes):
    """``(name, bytes)`` of the first table file in a zip, or None.

    A zip holding one ``.csv``, ``.xlsx`` or ``.parquet`` is unwrapped on
    upload, the way a ``.csv.gz`` is, so
    every table reader sees the file itself. Same guards as
    :func:`extract_xes_from_zip`: no traversal, no Finder twins.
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
            if table_kind(name):
                return Path(name).name, zf.read(info)
    return None


def autopick_column(columns, candidates, *, include_none, fallback_index,
                    none=None):
    """The column named like one of ``candidates``; else ``none`` when the
    role is optional, or the column at ``fallback_index``."""
    lower = {c.lower(): c for c in columns}
    for cand in candidates:
        hit = lower.get(cand.lower())
        if hit is not None:
            return hit
    if include_none:
        return none
    return columns[min(fallback_index, len(columns) - 1)]


def mapping_tuple(case_col, activity_col, ts_col, role_col, resource_col,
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


def mapped_sheet(csv_columns) -> str:
    """The worksheet of a ``csv_columns`` mapping, or ``""`` (the first)."""
    if csv_columns and len(csv_columns) > 7 and csv_columns[7]:
        return str(csv_columns[7])
    return ""


def mapped_start(csv_columns) -> str:
    """The start-timestamp column of a ``csv_columns`` mapping, or ``""``."""
    if csv_columns and len(csv_columns) > 6 and csv_columns[6]:
        return str(csv_columns[6])
    return ""


def csv_read_options(csv_bytes: bytes) -> Dict[str, str]:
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
            best = max(counts, key=lambda d: counts[d])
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


def read_csv_bytes(csv_bytes: bytes, **kwargs):
    """``pd.read_csv`` over the uploaded bytes with the sniffed options."""
    opts = csv_read_options(csv_bytes)
    opts.update(kwargs)
    return pd.read_csv(io.BytesIO(csv_bytes), low_memory=False, **opts)


_TABLE_ENGINES = {
    "xlsx": ("openpyxl", "an Excel workbook", "pm4py-ucm[excel]"),
    "parquet": ("pyarrow", "a Parquet file", "pm4py-ucm[parquet]"),
}


def engine_missing(log_kind: str, exc: Exception) -> ImportError:
    engine, what, extra = _TABLE_ENGINES[log_kind]
    return ImportError(
        f"Reading {what} needs the `{engine}` package, which is not "
        f"installed here: `pip install {extra}` (or `pip install "
        f"{engine}`). ({exc})")


def read_table_bytes(log_bytes: bytes, log_kind: str, sheet: str = "",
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
        kwargs: Dict[str, Any] = {}
        text = [c for c in text_cols if c]
        labels = [c for c in label_cols if c and c not in text]
        if text or labels:
            kwargs["dtype"] = {c: str for c in text + labels}
        if nrows is not None:
            kwargs["nrows"] = nrows
        if usecols is not None:
            kwargs["usecols"] = usecols
        df = read_csv_bytes(log_bytes, **kwargs)
        # The text columns again, as written (see text_or_missing).
        text = [c for c in text if c in df.columns]
        if text:
            raw = read_csv_bytes(log_bytes, usecols=text, dtype=str,
                                  keep_default_na=False, nrows=nrows)
            for c in text:
                df[c] = text_or_missing(raw[c]).to_numpy()
        return df
    try:
        if log_kind == "xlsx":
            kwargs = dict(sheet_name=sheet or 0)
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
        raise engine_missing(log_kind, exc) from exc
    df.columns = [str(c) for c in df.columns]
    return df


_START_KEY = "start_timestamp"


TABLE_LABELS = {"csv": "CSV", "xlsx": "Excel workbook", "parquet": "Parquet"}


#: Every column the loader can write. Which of them a given mapping
#: writes is decided in ``format_table`` (``written``).
CANONICAL_COLUMNS = ("case:concept:name", "concept:name", "time:timestamp",
              "org:role", "org:resource", "start_timestamp")


def coerce_str_object(df):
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


def parse_stamps(raw, dayfirst=False):
    """Parse a text timestamp column to UTC datetimes; NaT where unreadable.

    ISO-8601 values go through pandas' strict ISO parser first, and only
    what that leaves unread through the ``mixed`` parser with ``dayfirst``
    (dateutil would apply day-first to ``2024-06-03`` too). The policy is
    :mod:`pm4py_ucm.util.timestamps`, shared with the exported pipeline.
    """
    from pm4py_ucm.util.timestamps import _text
    return _text(raw, dayfirst)


def format_table(df, case_col, activity_col, ts_col, role_col, resource_col,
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
    if ts_col in df.columns and \
            not pd.api.types.is_datetime64_any_dtype(df[ts_col]) and \
            (dayfirst or pd.api.types.is_numeric_dtype(df[ts_col])):
        # Day-first text, or an Excel serial / epoch column, which
        # format_dataframe would leave as numbers: read here, by the
        # shared policy (day-first touches ambiguous text only), refusing
        # a column where hardly anything reads as a date.
        from pm4py_ucm.util.timestamps import read_timestamps
        df = df.copy()
        df[ts_col] = read_timestamps(df[ts_col], dayfirst, ts_col)
    # Defined here, not at module level: tests rebuild the loader from
    # slices of the app's source cut between two def names.
    def _format_keeping_ids(df, case_col, activity_col, ts_col, ids=()):
        """``pm4py.format_dataframe``, with the identifier columns kept as text.

        pm4py parses every text column it can as timestamps, so case ids 001,
        002 (or an activity named 2026) came back as dates in year 1. The case,
        activity and ``ids`` columns are handed over as categories, which it
        leaves alone, and turned back into text after."""
        keep = [c for c in dict.fromkeys((case_col, activity_col, *ids))
                if c and c in df.columns and c != ts_col
                and not pd.api.types.is_datetime64_any_dtype(df[c])
                and not pd.api.types.is_numeric_dtype(df[c])]
        if keep:
            df = df.copy()
            for c in keep:
                df[c] = df[c].astype("category")
        df = pm4py.format_dataframe(
            df, case_id=case_col, activity_key=activity_col, timestamp_key=ts_col)
        for c in df.columns:
            if isinstance(df[c].dtype, pd.CategoricalDtype):
                df[c] = df[c].astype(object)
        return df

    df = _format_keeping_ids(df, case_col, activity_col, ts_col,
                             ("org:role", "org:resource"))
    df = _ensure_datetime_timestamp(df, ts_col, dayfirst)
    if start_col:
        df = _check_start_timestamp(df, start_col, ts_col)
    elif _START_KEY in df.columns:
        df = df.drop(columns=[_START_KEY])
    # The mapped source columns were COPIED into the canonical ones
    # (pm4py.format_dataframe keeps its inputs). A copy of the case id under
    # its own name (Ticket) outlived the privacy step, which replaces the
    # canonical column only: drop the copies, by the mapping, not by
    # comparing values. A source column is kept under its own name only
    # when that name is a column THIS mapping writes: the three canonical
    # ones, and org:role / org:resource / start_timestamp when a column
    # was mapped to them. A case id whose header happens to read
    # "org:resource", with no resource mapped, is a copy like any other
    # (it left with the original ids beside their pseudonyms).
    written = {"case:concept:name", "concept:name", "time:timestamp"}
    if role_col:
        written.add("org:role")
    if resource_col:
        written.add("org:resource")
    if start_col:
        written.add("start_timestamp")
    copies = [c for c in dict.fromkeys((case_col, activity_col, ts_col))
              if c and c in df.columns and c not in written]
    if copies:
        df = df.drop(columns=copies)
    return coerce_str_object(df)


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
    if pd.api.types.is_datetime64_any_dtype(raw):
        parsed = raw
    else:
        from pm4py_ucm.util.timestamps import read_timestamps
        parsed = read_timestamps(raw, dayfirst, start_col, "start timestamp")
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


def stamps_from_column(raw, dayfirst=False):
    """Parse a raw column as timestamps, or ``None`` when it cannot be tried.

    Text goes through :func:`parse_stamps`; numbers are Excel serials or
    epochs, the unit guessed from the magnitude, whatever ``dayfirst`` says
    (:func:`pm4py_ucm.util.timestamps.parse_timestamps`).
    """
    from pm4py_ucm.util.timestamps import parse_timestamps
    return parse_timestamps(raw, dayfirst)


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
    # Accept only when most of the present values read as dates: a free-text
    # column with the odd date in it is a wrong mapping, not a timestamp.
    from pm4py_ucm.util.timestamps import read_timestamps
    parsed = read_timestamps(df[ts_key], dayfirst, ts_col)
    df = df.copy()
    df[ts_key] = parsed
    return df[df[ts_key].notna()]


def dayfirst_ambiguous(log_bytes: bytes, log_kind: str, sheet: str,
                       ts_col: str) -> bool:
    """Whether the timestamps read *differently* day-first: ``03/06/2024``
    is 6 March or 3 June, and nothing in the file says which."""
    try:
        head = read_table_bytes(log_bytes, log_kind, sheet, nrows=2000,
                                usecols=[ts_col])
        raw = head[ts_col].dropna()
        if pd.api.types.is_datetime64_any_dtype(raw) or \
                pd.api.types.is_numeric_dtype(raw):
            return False     # already dates, or serials / epochs: no locale
        text = raw.astype(str).str.strip()
        if text.empty:
            return False
        mf = parse_stamps(text, dayfirst=False)
        dfst = parse_stamps(text, dayfirst=True)
        ok = mf.notna() & dfst.notna()
        if ok.sum() < 0.5 * len(text):
            return False
        return bool((mf[ok] != dfst[ok]).any())
    except Exception:
        return False


def read_event_log(log_bytes: bytes, log_kind: str, csv_columns,
                            profile=None):
    """Materialise the log as a DataFrame / EventLog, without mining.

    The log-loading branch of :func:`_log_and_tree` minus the tree step,
    for the one caller that wants just the parsed log: the family
    partitioner's :func:`_load_log_df`. The model and scenarios paths take
    their log (and tree) from the cached :func:`_log_and_tree` instead.
    (Name kept for history; it is no longer scenarios-specific.)

    ``profile``, a list, receives the raw table's
    :class:`~pm4py_ucm.util.data_quality.TableProfile`, taken before the
    table is formatted (which changes it): the data-quality report (#348)
    compares it with the log as read.
    """
    if log_kind in TABLE_KINDS:
        case_col, activity_col, ts_col, role_col, resource_col = csv_columns[:5]
        dayfirst = bool(csv_columns[5]) if len(csv_columns) > 5 else False
        df = read_table_bytes(log_bytes, log_kind, mapped_sheet(csv_columns),
                               text_cols=(case_col,),
                               label_cols=(activity_col, role_col,
                                           resource_col))
        if profile is not None:
            from pm4py_ucm.util.data_quality import profile_table
            profile.append(profile_table(
                df, case_col, activity_col, ts_col, role_col, resource_col,
                mapped_start(csv_columns), dayfirst))
        return format_table(
            df, case_col, activity_col, ts_col, role_col, resource_col,
            dayfirst, mapped_start(csv_columns))

    return read_xes(log_bytes, log_kind)


def table_columns(log_path: Any, kind: str, sheet: str = "") -> List[str]:
    """The names of the columns of a table file, in their order. A program
    that must not hold these names gives a column by its number."""
    import gzip

    data, low = Path(log_path).read_bytes(), str(log_path).lower()
    if low.endswith(".zip"):
        member = zip_table_member(data)
        if member is None:
            raise ValueError("No table file found inside the zip log.")
        data = member[1]
    elif low.endswith(".gz"):
        data = gzip.decompress(data)
    return [str(c) for c in read_table_bytes(data, kind, sheet,
                                             nrows=5).columns]
