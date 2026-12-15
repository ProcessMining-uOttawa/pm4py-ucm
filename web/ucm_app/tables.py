"""Turning a mapped table into a pm4py event log (timestamps, start times).

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations

import tempfile
import warnings
from pathlib import Path
from typing import Dict

import pandas as pd


import pm4py

from ucm_app.constants import (
    _TABLE_KINDS,
)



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
    return _coerce_str_object(df)


#: Every column the loader can write. Which of them a given mapping
#: writes is decided in ``_format_csv_df`` (``written``).
_CANONICAL = ("case:concept:name", "concept:name", "time:timestamp",
              "org:role", "org:resource", "start_timestamp")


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


def _read_log_for_scenarios(log_bytes: bytes, log_kind: str, csv_columns,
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
    if log_kind in _TABLE_KINDS:
        case_col, activity_col, ts_col, role_col, resource_col = csv_columns[:5]
        dayfirst = bool(csv_columns[5]) if len(csv_columns) > 5 else False
        df = _read_table_bytes(log_bytes, log_kind, _csv_sheet(csv_columns),
                               text_cols=(case_col,),
                               label_cols=(activity_col, role_col,
                                           resource_col))
        if profile is not None:
            from pm4py_ucm.util.data_quality import profile_table
            profile.append(profile_table(
                df, case_col, activity_col, ts_col, role_col, resource_col,
                _csv_start_col(csv_columns), dayfirst))
        return _format_csv_df(
            df, case_col, activity_col, ts_col, role_col, resource_col,
            dayfirst, _csv_start_col(csv_columns))

    xes_bytes = _plain_xes_bytes(log_bytes, log_kind)
    with tempfile.TemporaryDirectory() as td:
        xes_path = Path(td) / "log.xes"
        xes_path.write_bytes(xes_bytes)
        return pm4py.read_xes(str(xes_path))


# Imports from sibling modules that import this one back: placed after
# every definition so either module can be imported first (#196).
from ucm_app.logio import (
    _csv_sheet,
    _csv_start_col,
    _plain_xes_bytes,
    _read_table_bytes,
)
