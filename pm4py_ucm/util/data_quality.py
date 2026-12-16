"""What reading a log did to it (#348): a short data-quality report.

A reader handles awkward data without a word: a row without a case id is
left out, ``001`` is kept as text, a time zone is folded into UTC, a start
after its own completion is counted from the completion. This module says
so, with a count per note, so a user knows what the numbers rest on.

Two steps, because a table is changed while it is read:

* :func:`profile_table` takes the raw table **before** it is formatted (the
  rows, the columns, what is missing, what the timestamps look like);
* :func:`data_quality_report` compares that profile with the log as read,
  and looks at the log itself (duplicate rows, start and end rows, back-to-
  back repeats, overlaps, events without a performer). Without a profile
  (an XES log, or any pm4py DataFrame) only the second part is reported.

:func:`format_data_quality` turns the notes into text, for a script or a
notebook. The web app draws the same notes under the log's card, and the
exported Python pipeline prints them after reading the log.

Each note has a ``remedy`` when the app has one: ``"repeated_events"`` (the
*Repeated events* filter, :func:`~pm4py_ucm.collapse_repeats` here) or
``"columns"`` (change the column mapping or the performer attribute).

Pure pandas; linear in the log.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

__all__ = ["DataQualityNote", "TableProfile", "profile_table",
           "data_quality_report", "format_data_quality",
           "overlap_successions"]

_CASE, _ACT, _TS, _START = ("case:concept:name", "concept:name",
                            "time:timestamp", "start_timestamp")
_STANDARD = {"case": "case id", "activity": "activity", "ts": "timestamp",
             "role": "role", "resource": "resource", "start": "start time"}
_TARGET = {"case": _CASE, "activity": _ACT, "ts": _TS, "role": "org:role",
           "resource": "org:resource", "start": _START}

#: The words pandas reads as missing in a CSV (its default ``na_values``).
#: A case id spelled so is kept as written by the readers.
_NA_WORDS = frozenset({
    "-1.#IND", "1.#QNAN", "1.#IND", "-1.#QNAN", "#N/A N/A", "#N/A", "N/A",
    "n/a", "NA", "<NA>", "#NA", "NULL", "null", "NaN", "-NaN", "nan", "-nan",
    "None"})
#: A time of day followed by a zone: ``Z``, ``+02:00``, ``-0500``, ``+02``.
_ZONE = re.compile(r"\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?\s*"
                   r"(Z|[+-]\d{2}(?::?\d{2})?)\s*$", re.IGNORECASE)
#: A date written day and month first, either way round: ``03/06/2024``.
_DM = re.compile(r"^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b")


@dataclass(frozen=True)
class DataQualityNote:
    """One line of the report: ``code`` (stable, for programs), the
    ``message`` (one sentence, with the count in it), the ``count`` and,
    when the app has one, the ``remedy`` (``"repeated_events"`` or
    ``"columns"``)."""

    code: str
    message: str
    count: int
    remedy: Optional[str] = None


@dataclass(frozen=True)
class TableProfile:
    """What :func:`profile_table` saw in the raw table, before reading."""

    rows: int
    columns: Tuple[str, ...]
    #: ``(role, column)`` for each mapped column, roles as in ``_STANDARD``.
    mapping: Tuple[Tuple[str, str], ...]
    dayfirst: bool
    no_case: int            # rows without a case id
    no_activity: int        # ... with a case id, without an activity
    no_timestamp: int       # ... with both, without a timestamp at all
    ids_as_text: int        # distinct case ids like 001 or NA, kept as text
    zone_odd: int           # timestamps whose zone is not the usual one
    zones: int              # distinct zones (no zone counts as one)
    ambiguous_dates: int    # 03/06/2024: day and month could swap
    dayfirst_evidence: int  # 13/06/2024: only reads day-first


def _text(col):
    """A column as stripped text, missing values left out."""
    import pandas as pd
    s = col.dropna()
    if pd.api.types.is_datetime64_any_dtype(s) or \
            pd.api.types.is_numeric_dtype(s) or \
            pd.api.types.is_bool_dtype(s):
        return None
    return s.astype(str).str.strip()


def profile_table(raw, case_col: str, activity_col: str, ts_col: str,
                  role_col: str = "", resource_col: str = "",
                  start_col: str = "", dayfirst: bool = False) -> TableProfile:
    """Profile a raw table (as read from a CSV, Excel or Parquet file,
    before ``pm4py.format_dataframe``) under a column mapping.

    Counts the rows a reader will leave out for want of a case id, an
    activity or a timestamp; the case ids kept as text (``001``, ``NA``);
    timestamps whose time zone differs from the others' (or that have none
    while others do); and dates whose day and month could be swapped
    (``03/06/2024``). Nothing in ``raw`` is changed."""
    import pandas as pd

    mapping = tuple((role, col) for role, col in (
        ("case", case_col), ("activity", activity_col), ("ts", ts_col),
        ("role", role_col), ("resource", resource_col),
        ("start", start_col)) if col)

    def _missing(col):
        if col in raw.columns:
            return raw[col].isna().to_numpy()
        import numpy as np
        return np.ones(len(raw), dtype=bool)

    no_case = _missing(case_col)
    no_act = _missing(activity_col) & ~no_case
    no_ts = _missing(ts_col) & ~no_case & ~no_act

    ids_text = 0
    if case_col in raw.columns:
        ids = _text(raw[case_col])
        if ids is not None and len(ids):
            u = pd.Series(ids.unique())
            ids_text = int((u.str.fullmatch(r"0\d+") | u.isin(_NA_WORDS)).sum())

    zone_odd = zones = ambiguous = evidence = 0
    stamps = _text(raw[ts_col]) if ts_col in raw.columns else None
    if stamps is not None and len(stamps):
        zone = stamps.str.extract(_ZONE, expand=False).fillna("")
        zone = (zone.str.upper().str.replace("Z", "+00:00", regex=False)
                .str.replace(r"^([+-]\d{2})(\d{2})$", r"\1:\2", regex=True)
                .str.replace(r"^([+-]\d{2})$", r"\1:00", regex=True))
        counts = zone.value_counts()
        zones = int(len(counts))
        if zones > 1:
            zone_odd = int(len(zone) - counts.iloc[0])
        dm = stamps.str.extract(_DM)
        if len(dm.columns) and dm[0].notna().any():
            a = pd.to_numeric(dm[0], errors="coerce")
            b = pd.to_numeric(dm[1], errors="coerce")
            ambiguous = int(((a <= 12) & (b <= 12) & (a != b)).sum())
            evidence = int(((a > 12) & (a <= 31) & (b <= 12)).sum())

    return TableProfile(
        rows=int(len(raw)), columns=tuple(str(c) for c in raw.columns),
        mapping=mapping, dayfirst=bool(dayfirst),
        no_case=int(no_case.sum()), no_activity=int(no_act.sum()),
        no_timestamp=int(no_ts.sum()), ids_as_text=ids_text,
        zone_odd=zone_odd, zones=zones, ambiguous_dates=ambiguous,
        dayfirst_evidence=evidence)


def overlap_successions(log_df, case_id_col: str = _CASE,
                        timestamp_col: str = _TS,
                        start_timestamp_col: str = _START) -> int:
    """Successions within a case whose second event started before the
    first one completed, in completion order. A start after its own
    completion is no start (the rule of the edge waits). 0 on a log
    without start timestamps. Next steps' *Activities overlap in a case*
    counts with this too."""
    import pandas as pd
    if start_timestamp_col not in log_df.columns or len(log_df) == 0:
        return 0
    d = log_df.sort_values([case_id_col, timestamp_col], kind="stable")
    end = pd.to_datetime(d[timestamp_col], utc=True, errors="coerce")
    st = pd.to_datetime(d[start_timestamp_col], utc=True, errors="coerce")
    st = st.where(st <= end)
    nxt = (st.shift(-1) < end) & (d[case_id_col] == d[case_id_col].shift(-1))
    return int(nxt.sum())


def _n(x: int) -> str:
    return f"{int(x):,}"


def _s(x: int, one: str, many: str) -> str:
    return one if int(x) == 1 else many


def _duplicates(log_df) -> int:
    """Rows equal to an earlier one in every column (pm4py's own ``@@``
    index columns aside)."""
    cols = [c for c in log_df.columns if not str(c).startswith("@@")]
    if not cols:
        return 0
    d = log_df[cols]
    try:
        return int(d.duplicated().sum())
    except TypeError:                   # a list or dict in some column
        return int(d.astype(str).duplicated().sum())


def _lifecycle_starts(log_df) -> Tuple[int, int]:
    """Rows that record an activity's start as an event of its own (a
    ``lifecycle:transition`` of ``start``, in a log that also has
    ``complete`` rows), as ``(paired, unpaired)``.

    A start is *paired* when a completion of the same activity in the same
    case can stand beside it: per case and activity, as many starts as there
    are completions. Only those may record one piece of work twice. A start
    in one case and a completion in another are unrelated work; without the
    case and activity columns no start is called paired."""
    col = "lifecycle:transition"
    if col not in log_df.columns:
        return 0, 0
    t = log_df[col].astype(str).str.strip().str.lower()
    is_start, is_done = t == "start", t == "complete"
    if not is_start.any():
        return 0, 0
    starts = int(is_start.sum())
    if not {_CASE, _ACT} <= set(log_df.columns):
        return 0, starts
    import pandas as pd
    keys = [log_df[_CASE].astype(str), log_df[_ACT].astype(str)]
    flags = pd.DataFrame({"s": is_start.astype(int), "c": is_done.astype(int)})
    per = flags.groupby(keys, sort=False).sum()
    paired = int(per[["s", "c"]].min(axis=1).sum())
    return paired, starts - paired


def _reading_notes(p: TableProfile, log_df) -> List[DataQualityNote]:
    notes: List[DataQualityNote] = []
    out = max(0, p.rows - len(log_df))
    unread = max(0, out - p.no_case - p.no_activity - p.no_timestamp)
    for code, n, why in (
            ("no_case", p.no_case, "no case id"),
            ("no_activity", p.no_activity, "no activity"),
            ("no_timestamp", p.no_timestamp, "no timestamp"),
            ("unreadable_timestamp", unread,
             "a timestamp that could not be read as a date")):
        if n:
            notes.append(DataQualityNote(
                code, f"{_n(n)} {_s(n, 'row', 'rows')} left out: "
                      f"{why}.", n))
    if p.ids_as_text:
        n = p.ids_as_text
        notes.append(DataQualityNote(
            "ids_as_text",
            f"{_n(n)} case {_s(n, 'id', 'ids')} kept as written, as text "
            "(such as 001, or NA): 001 and 1 are two cases.", n))
    if p.zone_odd:
        n = p.zone_odd
        notes.append(DataQualityNote(
            "time_zones",
            f"{_n(n)} {_s(n, 'timestamp has', 'timestamps have')} another "
            f"time zone than the rest, or none ({p.zones} zones in all): "
            "every time was read in UTC, a time without a zone as UTC.", n))
    ts = dict(p.mapping).get("ts", "")
    if p.ambiguous_dates and p.dayfirst:
        n = p.ambiguous_dates
        notes.append(DataQualityNote(
            "day_first",
            f"{_n(n)} {_s(n, 'date', 'dates')} such as 03/06/2024 read "
            "day-first (3 June), as the column mapping says.", n,
            "columns"))
    elif p.ambiguous_dates:
        n = p.ambiguous_dates
        e = p.dayfirst_evidence
        more = (f" {_n(e)} other {_s(e, 'date reads', 'dates read')} only "
                "day-first (such as 13/06/2024): the file was probably "
                "written day-first." if e else "")
        notes.append(DataQualityNote(
            "month_first",
            f"{_n(n)} {_s(n, 'date', 'dates')} in `{ts}` such as 03/06/2024 "
            f"read month-first (6 March).{more} If the file was written "
            "day-first, tick Day-first dates in the column mapping.", n,
            "columns"))
    roles = dict(p.mapping)
    log_cols = set(map(str, log_df.columns))
    moved = [(role, col) for role, col in p.mapping
             if col not in log_cols and col != _TARGET[role]]
    if moved:
        n = len(moved)
        names = ", ".join(f"`{c}` as {_STANDARD[r]}" for r, c in moved)
        notes.append(DataQualityNote(
            "columns_mapped",
            f"{_n(n)} {_s(n, 'column is', 'columns are')} read under "
            f"the standard {_s(n, 'name', 'names')}, not kept under "
            f"{_s(n, 'its', 'their')} own: {names}.", n))
    # A file column under a standard name that is not itself mapped: the
    # reader drops it (no column is mapped there) or writes the mapped
    # column over it.
    sources = set(roles.values())
    written = {_TARGET[r] for r in roles}
    replaced = [c for c in p.columns if c in _TARGET.values()
                and c not in sources
                and (c not in log_cols or c in written)]
    if replaced:
        n = len(replaced)
        names = ", ".join(f"`{c}`" for c in replaced)
        notes.append(DataQualityNote(
            "columns_replaced",
            f"{_n(n)} {_s(n, 'column', 'columns')} of the file named like "
            f"a standard one, not mapped: dropped, or replaced by the "
            f"column mapped there: {names}.", n))
    return notes


def data_quality_report(log_df, profile: Optional[TableProfile] = None,
                        performer=None) -> List[DataQualityNote]:
    """The notes on a log as read: what the reader left out or changed
    (when ``profile``, from :func:`profile_table` on the raw table, is
    given) and what the log itself holds that a reader should know before
    mining (exact duplicate rows, start and end rows, back-to-back repeats,
    overlapping activities, events without a performer when ``performer``
    names the performer attribute: a name (spaces allowed), several
    separated by commas, or a list; an event lacks a performer when it has none of them). An empty
    list: the log was read as is.
    """
    import pandas as pd

    notes: List[DataQualityNote] = []
    if profile is not None:
        notes += _reading_notes(profile, log_df)
    if log_df is None or len(log_df) == 0:
        return notes
    if _START in log_df.columns:
        st = pd.to_datetime(log_df[_START], utc=True, errors="coerce")
        end = pd.to_datetime(log_df[_TS], utc=True, errors="coerce")
        missing = int(st.isna().sum())
        if missing and profile is not None and \
                dict(profile.mapping).get("start"):
            notes.append(DataQualityNote(
                "no_start",
                f"{_n(missing)} {_s(missing, 'event has', 'events have')} "
                "no readable start time: kept, timed from the completion.",
                missing))
        late = int((st.notna() & (st > end)).sum())
        if late:
            notes.append(DataQualityNote(
                "late_starts",
                f"{_n(late)} {_s(late, 'start is', 'starts are')} after "
                "the completion: kept, timed from the completion, as for a "
                "missing start.", late))
    ts = log_df[_TS] if _TS in log_df.columns else None
    if ts is not None and pd.api.types.is_datetime64_any_dtype(ts):
        frac = ts.dropna()
        n = int(((frac.dt.microsecond != 0) | (frac.dt.nanosecond != 0)).sum())
        if n:
            notes.append(DataQualityNote(
                "sub_second",
                f"{_n(n)} {_s(n, 'timestamp has', 'timestamps have')} "
                "fractions of a second: kept, and used to order the events "
                "of a case.", n))
    dup = _duplicates(log_df)
    if dup:
        notes.append(DataQualityNote(
            "duplicate_rows",
            f"{_n(dup)} {_s(dup, 'row repeats', 'rows repeat')} an earlier "
            "row exactly, in every column.", dup, "repeated_events"))
    paired, unpaired = _lifecycle_starts(log_df)
    if paired:
        notes.append(DataQualityNote(
            "start_end_rows",
            f"{_n(paired)} {_s(paired, 'row records', 'rows record')} an "
            "activity's start as an event of its own (lifecycle start), "
            "beside a completion of the same activity in the same case: "
            "if the two record one piece of work, it counts as two events.",
            paired, "repeated_events"))
    if unpaired:
        notes.append(DataQualityNote(
            "unpaired_starts",
            f"{_n(unpaired)} {_s(unpaired, 'row records', 'rows record')} "
            "an activity's start (lifecycle start) with no completion of "
            "that activity in the same case left to pair it with: each is "
            "read as an event of its own.", unpaired))
    if {_CASE, _ACT, _TS} <= set(log_df.columns):
        from .repeats import repeat_summary
        try:
            summ = repeat_summary(log_df)
        except Exception:               # a column of the wrong type
            summ = None
        if summ is not None and len(summ):
            ev = int(summ["events_removed"].sum())
            cases = int(summ.attrs.get("cases", 0))
            notes.append(DataQualityNote(
                "repeats",
                f"{_n(ev)} {_s(ev, 'event repeats', 'events repeat')} the "
                f"activity just before it, in {_n(cases)} "
                f"{_s(cases, 'case', 'cases')}, most of "
                f"*{summ.index[0]}*: a self-loop on the map.", ev,
                "repeated_events"))
        ov = overlap_successions(log_df)
        if ov:
            notes.append(DataQualityNote(
                "overlaps",
                f"In {_n(ov)} {_s(ov, 'succession', 'successions')} an "
                "activity started before the one before it ended: that "
                "wait counts as 0.", ov))
    # Comma-separated, as the app's performer setting: a column name may
    # hold spaces (``Assigned To``).
    from .names import attribute_names, performer_present
    attrs = attribute_names(performer or None, log_df.columns)
    if attrs:
        names = " / ".join(f"`{a}`" for a in attrs)
        have = [a for a in attrs if a in log_df.columns]
        if have:
            missing = pd.Series(True, index=log_df.index)
            for col in have:
                missing &= ~performer_present(log_df[col])
            n = int(missing.sum())
            what = f"no {names}"
        else:
            n, what = int(len(log_df)), f"no {names} (no such column)"
        if n:
            notes.append(DataQualityNote(
                "no_performer",
                f"{_n(n)} {_s(n, 'event has', 'events have')} {what}, the "
                "performer attribute: no component on the map.", n,
                "columns"))
    return notes


def format_data_quality(notes: Sequence[DataQualityNote],
                        title: str = "Data quality") -> str:
    """The notes as plain text: a title line with their number, then one
    line per note. One line saying so when there is nothing to report."""
    if not notes:
        return f"{title}: the log was read as is, nothing to report."
    n = len(notes)
    lines = [f"{title}: {n} {_s(n, 'note', 'notes')}"]
    lines += [f"  - {x.message.replace('*', '')}" for x in notes]
    return "\n".join(lines)
