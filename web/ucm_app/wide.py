"""Wide logs in the Open window (#183): pure helpers, no Streamlit.

A wide table (one row per case, a timestamp column per milestone) is
converted **when it is opened**: the app then holds the resulting event
log as a CSV, exactly as if that file had been uploaded, and nothing
downstream knows it was ever wide. The layout (case column + milestones)
can be saved as ``<log name>.wide.json`` and loaded again the next time the
same kind of file is opened.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Sequence, Tuple

_TABLE_EXT = re.compile(r"(\.(csv|tsv|txt|xlsx|xls|parquet))?(\.(gz|zip))?$",
                        re.IGNORECASE)
_ID_NAME = re.compile(r"(^|[\s_\-.])(id|case|key|no|nr|number|ref)"
                      r"([\s_\-.]|$)|id$", re.IGNORECASE)


def stem(name: str) -> str:
    """The file name without its table extension (and .gz / .zip)."""
    base = str(name).replace("\\", "/").rsplit("/", 1)[-1]
    return _TABLE_EXT.sub("", base) or base


def layout_file_name(name: str) -> str:
    """The default name of a table's saved layout: ``<stem>.wide.json``."""
    return f"{stem(name)}.wide.json"


def converted_name(name: str) -> str:
    """The name the converted event log is opened (and downloaded) under."""
    return f"{stem(name)}_events.csv"


def timestamp_columns(head, threshold: float = 0.8) -> List[str]:
    """The columns of a table sample that read as dates: at least
    ``threshold`` of their non-empty cells. Numbers are not dates here
    (an amount would read as an Excel serial), unless the column already
    has a date type."""
    import pandas as pd
    from pm4py_ucm.util.wide import _filled, _stamps

    out = []
    for col in head.columns:
        raw = head[col]
        if pd.api.types.is_datetime64_any_dtype(raw):
            out.append(str(col))
            continue
        if pd.api.types.is_numeric_dtype(raw) or pd.api.types.is_bool_dtype(
                raw):
            continue
        filled = _filled(raw)
        n = int(filled.sum())
        if not n:
            continue
        try:
            ok = int((filled & _stamps(raw, False).notna()).sum())
        except Exception:
            continue
        if ok >= threshold * n:
            out.append(str(col))
    return out


def looks_wide(head, activity_names: Sequence[str]) -> bool:
    """Whether a table sample looks like one row per case: at least two
    date columns and no column named like an activity (the long layout's
    auto-pick names, e.g. ``activity``, ``concept:name``, ``event``)."""
    names = {str(c).strip().lower() for c in head.columns}
    if names & {a.lower() for a in activity_names}:
        return False
    return len(timestamp_columns(head)) >= 2


def case_guess(columns: Sequence[str], head, dates: Sequence[str]) -> str:
    """A likely case column: one named like an identifier with a distinct
    value per row of the sample, else the first column that is not a date
    and has distinct values, else the first column."""
    cols = [str(c) for c in columns]
    plain = [c for c in cols if c not in set(dates)]

    def distinct(c):
        s = head[c].dropna()
        return len(s) > 0 and s.is_unique

    for c in plain:
        if _ID_NAME.search(c) and distinct(c):
            return c
    for c in plain:
        if distinct(c):
            return c
    return cols[0] if cols else ""


def long_mapping(report: Mapping[str, Any], milestones) -> Tuple:
    """The column mapping (``csv_columns``) of the converted log: the
    canonical columns ``wide_to_long`` writes, in the shortest form
    ``logio._csv_mapping_tuple`` gives (no day-first: the dates are ISO)."""
    has_res = any(m.get("resource") for m in milestones)
    has_start = any(m.get("start") for m in milestones)
    cols = ("case:concept:name", "concept:name", "time:timestamp", "",
            "org:resource" if has_res else "")
    return cols + (False, "start_timestamp") if has_start else cols


def to_csv_bytes(log) -> bytes:
    """The converted log as UTF-8 CSV, dates in ISO form (so the reading
    back needs no day-first setting). Whole seconds, unless a timestamp
    has a fraction of a second: then every one is written to the
    microsecond, so two milestones 0.8 s apart do not become a tie."""
    stamps = log.select_dtypes(include=["datetime", "datetimetz"])
    fraction = any(bool((stamps[c].dt.microsecond != 0).any()
                        or (stamps[c].dt.nanosecond != 0).any())
                   for c in stamps.columns)
    fmt = "%Y-%m-%d %H:%M:%S.%f" if fraction else "%Y-%m-%d %H:%M:%S"
    return log.to_csv(index=False, date_format=fmt).encode("utf-8")


def layout_json(layout: Mapping[str, Any]) -> str:
    """A layout as the text of its ``.wide.json`` file (stable)."""
    return json.dumps(layout, indent=2, ensure_ascii=False) + "\n"


def milestone_rows(milestones: Sequence[str],
                   saved: Mapping[str, Mapping[str, Any]]) -> List[Dict]:
    """The milestone table's rows: each picked column with its activity,
    resource and start (from ``saved`` edits, else the defaults)."""
    from pm4py_ucm.util.wide import milestone_activity

    rows = []
    for col in milestones:
        s = saved.get(col) or {}
        rows.append({"column": col,
                     "activity": s.get("activity") or milestone_activity(col),
                     "resource": s.get("resource") or "",
                     "start": s.get("start") or ""})
    return rows
