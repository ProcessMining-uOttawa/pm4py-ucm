"""Wide logs (#183): one row per case, one timestamp column per milestone.

Many exports are not event logs: ERP, ticketing, HR and case-management
systems often give one row per case, with a column per milestone::

    claim_id  channel  submitted_at      assessed_at       paid_at
    C-001     Web      2026-03-01 09:12  2026-03-02 14:00  2026-03-09 16:05
    C-002     Phone    2026-03-01 11:40                    2026-03-07 12:00

:func:`wide_to_long` turns such a table into an event log, one event per
filled milestone cell::

    case:concept:name  concept:name  time:timestamp    channel
    C-001              submitted     2026-03-01 09:12  Web
    C-001              assessed      2026-03-02 14:00  Web
    ...
    C-002              paid          2026-03-07 12:00  Phone

* Each **milestone** is a column; its activity name defaults to the header,
  cleaned (``approved_at`` -> ``approved``). It may name a **resource**
  column (who reached it: ``approved_by``) and a **start** column (an
  interval event: ``assessment_started`` / ``assessment_done`` -> one
  activity with a service time).
* An **empty cell is no event**: a skipped milestone is real behaviour.
* Every other column is a **case attribute**, repeated on each event.
* **Ties** (two milestones of a case at the same time) keep the order the
  milestones were given in; the report counts the cases that had any, since
  the mined order then comes from that order, not from the data.
* A non-empty cell that does not read as a date is reported, not silently
  dropped.
* A timestamp with an **offset or time zone** is converted to UTC; one
  without is kept as written. The log's timestamps carry no zone.
* A case attribute cannot be named like a column the event log writes
  (``case:concept:name``, ``concept:name``, ``time:timestamp``, and
  ``start_timestamp`` / ``org:resource`` when a milestone names a start /
  a resource): the conversion refuses the table rather than let it
  replace the chosen case id or activity.

A **layout** is the choice of case column and milestones as plain JSON
(:func:`wide_layout`, :func:`wide_layout_from_dict`), so it can be saved
next to the file and applied again.

Vectorised: one frame per milestone *column* (never a loop over rows),
concatenated and stably sorted.

Idea credited to the authors of logprep4pm (``transposeColumnsToEventLog``).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, \
    Tuple, Union

__all__ = ["wide_to_long", "wide_layout", "wide_layout_from_dict",
           "milestone_activity", "LAYOUT_FORMAT"]

#: The ``format`` tag of a saved layout.
LAYOUT_FORMAT = "pm4py-ucm/wide-layout"
_LAYOUT_VERSION = 1

_CASE, _ACT, _TS = "case:concept:name", "concept:name", "time:timestamp"
_START, _RES = "start_timestamp", "org:resource"
#: Below this a number is an Excel serial day count, not epoch seconds.
_EXCEL_SERIAL_MAX = 3e5

Milestone = Union[str, Mapping[str, Any]]

_SUFFIX = re.compile(
    r"[\s_\-.]*(at|on|date|time|ts|timestamp|datetime|dt|when)$",
    re.IGNORECASE)


def milestone_activity(column: str) -> str:
    """The activity name a milestone column suggests: the header without a
    date-ish suffix, underscores read as spaces (``approved_at`` ->
    ``approved``, ``Paid Date`` -> ``Paid``). The header itself when
    nothing is left."""
    text = str(column).strip()
    cut = _SUFFIX.sub("", text)
    cut = re.sub(r"[_\s]+", " ", cut).strip(" -.")
    return cut or text


def _milestones(milestones: Iterable[Milestone]) -> List[Dict[str, Any]]:
    out = []
    for m in milestones:
        if isinstance(m, str):
            m = {"column": m}
        col = str(m["column"])
        out.append({
            "column": col,
            "activity": str(m.get("activity") or milestone_activity(col)),
            "resource": str(m["resource"]) if m.get("resource") else None,
            "start": str(m["start"]) if m.get("start") else None,
        })
    if not out:
        raise ValueError("a wide log needs at least one milestone column")
    return out


def _stamps(raw, dayfirst: bool):
    """A column as datetimes without a time zone (NaT where empty or
    unreadable). A stamp that carries an offset or a zone is converted to
    UTC, whether it came as text or as a datetime; one that carries none
    is kept as written."""
    import pandas as pd

    if pd.api.types.is_datetime64_any_dtype(raw):
        out = pd.to_datetime(raw)
        return out.dt.tz_convert(None) if getattr(out.dt, "tz", None) \
            else out
    if pd.api.types.is_numeric_dtype(raw) and not pd.api.types.is_bool_dtype(
            raw):
        num = pd.to_numeric(raw, errors="coerce")
        if num.dropna().abs().max() < _EXCEL_SERIAL_MAX:
            return pd.to_datetime(num, unit="D", origin="1899-12-30",
                                  errors="coerce")
        return pd.to_datetime(num, unit="s", errors="coerce")
    text = raw.astype("string").str.strip().replace("", pd.NA)
    # utc=True is the one basis for every cell: a stamp with an offset is
    # converted to UTC, one without is taken as written. Without it a
    # column mixing offsets (or mixing both kinds) does not parse at all.
    out = pd.to_datetime(text, errors="coerce", dayfirst=dayfirst,
                         format="mixed", utc=True)
    return out.dt.tz_convert(None)


def _filled(raw):
    """True where a cell holds something (not NaN, not blank text)."""
    import pandas as pd

    if pd.api.types.is_object_dtype(raw) or pd.api.types.is_string_dtype(raw):
        return raw.notna() & (raw.astype("string").str.strip() != "")
    return raw.notna()


def wide_to_long(df, case_col: str, milestones: Sequence[Milestone], *,
                 dayfirst: bool = False, return_report: bool = False):
    """An event log from a wide table (one row per case).

    ``milestones`` lists the milestone columns in order, each a column name
    or a mapping ``{"column", "activity"?, "resource"?, "start"?}``. Returns
    a DataFrame with ``case:concept:name``, ``concept:name``,
    ``time:timestamp``, ``start_timestamp`` (when any milestone names a
    start; empty for the others), ``org:resource`` (when any names a
    resource), then every other column as a case attribute. Rows are in
    case order (the table's), then by time, ties in milestone order.

    With ``return_report`` the result is ``(log, report)``, the report a
    dict: ``cases`` (rows with a case id), ``events``, ``skipped`` (empty
    milestone cells), ``unparsed`` (``{column: count}`` of non-empty cells
    that are not dates), ``tied_cases`` (cases with two milestones at the
    same time) and ``attributes`` (the case attribute columns).
    """
    import pandas as pd

    ms = _milestones(milestones)
    cols = list(df.columns)
    used = {case_col}
    for m in ms:
        used.update(c for c in (m["column"], m["resource"], m["start"]) if c)
    missing = sorted(c for c in used if c not in cols)
    if missing:
        raise KeyError(f"not in the table: {', '.join(missing)}")
    if case_col in {m["column"] for m in ms}:
        raise ValueError(f"the case column {case_col!r} cannot also be a "
                         f"milestone")
    attrs = [c for c in cols if c not in used]
    has_start = any(m["start"] for m in ms)
    has_res = any(m["resource"] for m in ms)
    # A case attribute is copied under its own name. One named like a
    # column this function writes would replace it: the chosen case id or
    # activity, silently.
    written = {_CASE, _ACT, _TS, "@@row", "@@order"}
    if has_start:
        written.add(_START)
    if has_res:
        written.add(_RES)
    clash = sorted(c for c in attrs if c in written)
    if clash:
        raise ValueError(
            f"the table has a column named {', '.join(map(repr, clash))}, "
            f"a name the event log needs for itself: rename that column, or "
            f"remove it, before converting")

    base = df[df[case_col].notna()].reset_index(drop=True)
    case = base[case_col].astype("string")
    unparsed: Dict[str, int] = {}
    skipped = 0
    parts = []
    for order, m in enumerate(ms):
        raw = base[m["column"]]
        ts = _stamps(raw, dayfirst)
        filled = _filled(raw)
        bad = int((filled & ts.isna()).sum())
        if bad:
            unparsed[m["column"]] = bad
        skipped += int((~filled).sum())
        part = pd.DataFrame({_CASE: case, _ACT: m["activity"], _TS: ts})
        if has_start:
            if m["start"]:
                st = _stamps(base[m["start"]], dayfirst)
                sbad = int((_filled(base[m["start"]]) & st.isna()).sum())
                if sbad:
                    unparsed[m["start"]] = unparsed.get(m["start"], 0) + sbad
                part[_START] = st
            else:
                part[_START] = pd.NaT
        if has_res:
            part[_RES] = (base[m["resource"]].astype("string")
                          if m["resource"] else pd.NA)
        for a in attrs:
            part[a] = base[a]
        part["@@row"] = base.index
        part["@@order"] = order
        parts.append(part[ts.notna()])
    log = pd.concat(parts, ignore_index=True)
    log = log.sort_values(["@@row", _TS, "@@order"], kind="mergesort")
    tied = int(log.loc[log.duplicated([_CASE, _TS], keep=False), _CASE]
               .nunique())
    log = log.drop(columns=["@@row", "@@order"]).reset_index(drop=True)
    if has_res:
        log[_RES] = log[_RES].astype("string")
    if not return_report:
        return log
    return log, {"cases": int(case.nunique()), "events": int(len(log)),
                 "skipped": skipped, "unparsed": unparsed,
                 "tied_cases": tied, "attributes": attrs}


def wide_layout(case_col: str, milestones: Sequence[Milestone], *,
                dayfirst: bool = False, sheet: str = "") -> Dict[str, Any]:
    """A layout as plain JSON-ready data, to save next to the file."""
    return {"format": LAYOUT_FORMAT, "version": _LAYOUT_VERSION,
            "case": str(case_col), "milestones": _milestones(milestones),
            "dayfirst": bool(dayfirst), "sheet": str(sheet or "")}


def wide_layout_from_dict(data: Mapping[str, Any]) -> Dict[str, Any]:
    """A saved layout, checked and normalised (raises ``ValueError``)."""
    if not isinstance(data, Mapping) or data.get("format") != LAYOUT_FORMAT:
        raise ValueError("not a pm4py-ucm wide-log layout")
    if int(data.get("version", 0)) > _LAYOUT_VERSION:
        raise ValueError("this layout was saved by a newer pm4py-ucm")
    if not data.get("case"):
        raise ValueError("the layout names no case column")
    return wide_layout(data["case"], data.get("milestones") or [],
                       dayfirst=bool(data.get("dayfirst")),
                       sheet=str(data.get("sheet") or ""))


def layout_missing_columns(layout: Mapping[str, Any],
                           columns: Iterable[str]) -> List[str]:
    """The columns a layout names that a table lacks."""
    have = set(map(str, columns))
    need: List[str] = [layout["case"]]
    for m in layout["milestones"]:
        need += [c for c in (m["column"], m.get("resource"), m.get("start"))
                 if c]
    return sorted({c for c in need if c not in have})
