"""Pseudonymise an event log before sharing it (#186).

Case IDs, the people who did the work, their roles and chosen attributes
are replaced by numbered pseudonyms: ``Case 1…``, ``Resource 1…``,
``Role 1…``, ``<attribute> 1…``. Optionally every timestamp moves by a whole
number of weeks so absolute dates disappear while every duration, ordering
and weekday stays the same.

The pseudonyms are **numbered, never derived from the original value** (a
short hash of a claim number or a name can be brute-forced back), and
**deterministic** for a given log and settings, so a project resumed on the
same log gets the same names:

* cases are numbered by when they start (earliest start, the start
  timestamp on an interval log), ties in log order — ``Case 1`` is the
  first case;
* resources, roles and attribute values by how many events carry them,
  most first — ``Resource 1`` is the busiest — ties in log order.

Pseudonymisation is **not anonymisation**: a rare variant, a small group or
an exact duration can still point to a person. The mapping (original →
pseudonym) is returned so the user can re-identify findings locally; it
must never travel with the pseudonymised log.

Idea credited to the authors of logprep4pm (``anonymizeCaseIDs``, inspired
in their words by Disco).
"""
from __future__ import annotations

import re
from typing import Dict, Mapping, Optional, Tuple

__all__ = ["pseudonymise", "ATTRIBUTE_ACTIONS", "REFERENCE_WEEK",
           "translate_formula", "shift_time_text", "core_columns"]

_CASE, _ACT, _TS, _START = ("case:concept:name", "concept:name",
                            "time:timestamp", "start_timestamp")
_RES, _ROLE = "org:resource", "org:role"

#: What can happen to an attribute column.
ATTRIBUTE_ACTIONS = ("keep", "drop", "pseudonymise", "bin")

#: The Monday the shifted log's first event falls in (a whole number of
#: weeks from the original, so weekdays and business calendars line up).
REFERENCE_WEEK = "2000-01-03"

_BINS = 5


def core_columns(log_df) -> Tuple[str, ...]:
    """The columns the privacy settings treat on their own (case id,
    activity, timestamps, resource, role); every other column is an
    attribute with its own action."""
    return tuple(c for c in (_CASE, _ACT, _TS, _START, _RES, _ROLE,
                             "lifecycle:transition") if c in log_df.columns)


def _label(column: str) -> str:
    """``case:Channel`` → ``Channel``: the pseudonyms' stem."""
    return column[5:] if column.startswith("case:") else column


def _numbered(values, stem: str, order=None) -> Dict:
    """``{original: "<stem> i"}``: by descending count (or by ``order``,
    a list of originals), ties in first-appearance order."""
    import pandas as pd
    s = pd.Series(values).dropna()
    if order is None:
        first = {v: i for i, v in enumerate(pd.unique(s))}
        counts = s.value_counts(sort=False)
        order = sorted(counts.index, key=lambda v: (-counts[v], first[v]))
    return {v: f"{stem} {i}" for i, v in enumerate(order, start=1)}


def _week_shift(log_df, ts_col, start_col):
    """Whole weeks that move the log's first event into REFERENCE_WEEK."""
    import pandas as pd
    t = pd.to_datetime(log_df[ts_col])
    first = t.min()
    if start_col and start_col in log_df.columns:
        s = pd.to_datetime(log_df[start_col]).min()
        if pd.notna(s) and (pd.isna(first) or s < first):
            first = s
    if pd.isna(first):
        return 0
    day = first.tz_localize(None) if first.tzinfo else first
    monday = (day.normalize() - pd.Timedelta(days=day.weekday()))
    ref = pd.Timestamp(REFERENCE_WEEK)
    return int(round((ref - monday) / pd.Timedelta(weeks=1)))


def _bin(series):
    """A numeric column → ``_BINS`` quantile ranges (``"120–250"``)."""
    import pandas as pd
    num = pd.to_numeric(series, errors="coerce")
    ok = num.dropna()
    if ok.nunique() < 2:
        return series.where(series.isna(), "all")
    cats = pd.qcut(num, q=min(_BINS, ok.nunique()), duplicates="drop")

    def fmt(x):
        return f"{x:g}"
    labels = {c: f"{fmt(c.left)}–{fmt(c.right)}"
              for c in cats.cat.categories}
    return cats.map(labels).astype(object)


def pseudonymise(log_df, cases: bool = True, resources: bool = True,
                 roles: bool = False,
                 attributes: Optional[Mapping[str, str]] = None,
                 time_shift: bool = False, case_jitter: int = 0,
                 seed: Optional[int] = None, *,
                 case_id_col: str = _CASE, resource_col: str = _RES,
                 role_col: str = _ROLE, timestamp_col: str = _TS,
                 start_timestamp_col: Optional[str] = _START):
    """``(log, mapping)``: the pseudonymised copy of ``log_df`` and a
    ``DataFrame`` with columns ``column``, ``original``, ``pseudonym``.

    ``attributes`` maps a column to ``"keep"`` (the default for any column
    not named), ``"drop"``, ``"pseudonymise"`` (values → ``<name> 1…``) or
    ``"bin"`` (numbers → five quantile ranges). ``time_shift`` moves every
    datetime column by whole weeks so the first event falls in the week of
    :data:`REFERENCE_WEEK`; the shift is in ``mapping.attrs["weeks"]`` (and
    a ``(time shift)`` row).

    ``case_jitter`` = *N* > 0 moves each case, on top of that, by its own
    random whole number of weeks in ``[-N, N]`` (every event of a case by
    the same amount: its order, durations and waits are unchanged), drawn
    with ``seed`` — pass one to get the same shifts again. Cases are then
    numbered by their **shifted** start, so the numbers do not reveal the
    original order. Each case's shift is a ``(case shift)`` row of the
    mapping. Rows keep their order and index.
    """
    import numpy as np
    import pandas as pd

    attributes = dict(attributes or {})
    case_jitter = max(0, int(case_jitter or 0))
    for col, how in attributes.items():
        if how not in ATTRIBUTE_ACTIONS:
            raise ValueError(f"attributes[{col!r}] must be one of "
                             f"{ATTRIBUTE_ACTIONS}, not {how!r}")
    df = log_df.copy()
    rows = []

    def _apply(col, table):
        df[col] = log_df[col].map(table).where(log_df[col].notna(), None)
        rows.extend((col, str(o), p) for o, p in table.items())
        # A column that holds the same values row for row is the same
        # identifier under another name: the source column of a mapped CSV
        # (pm4py copies ``ticket`` into ``case:concept:name`` and keeps it),
        # and it gets the same pseudonyms, or the shared log carries the
        # original beside its pseudonym.
        key = log_df[col].astype(str).where(log_df[col].notna())
        for other in log_df.columns:
            if other == col or other in aliased or other in core_columns(
                    log_df):
                continue
            o = log_df[other]
            if o.dtype.kind in "biufcmM":
                continue
            same = o.astype(str).where(o.notna())
            if len(o) and (same.isna() == key.isna()).all() and \
                    (same.dropna() == key.dropna()).all():
                df[other] = df[col]
                aliased.add(other)

    aliased: set = set()

    jitter: Dict = {}
    if (cases or case_jitter) and case_id_col in df.columns:
        t = pd.to_datetime(log_df[timestamp_col])
        if start_timestamp_col and start_timestamp_col in log_df.columns:
            st_ = pd.to_datetime(log_df[start_timestamp_col])
            t = st_.where(st_.notna() & (st_ < t), t)
        starts = pd.DataFrame({"c": log_df[case_id_col].to_numpy(),
                               "t": t.to_numpy()})
        first_seen = {c: i for i, c in enumerate(pd.unique(starts["c"]))}
        begin = starts.groupby("c", sort=False)["t"].min()

        def _by_start(b):
            return sorted(b.index, key=lambda c: (
                pd.isna(b[c]), b[c] if pd.notna(b[c]) else 0,
                first_seen[c]))
        order = _by_start(begin)
        if case_jitter:
            # One draw per case, in the ORIGINAL start order: the same log,
            # N and seed give the same shifts whatever the row order.
            draws = np.random.default_rng(seed).integers(
                -case_jitter, case_jitter + 1, size=len(order))
            jitter = {c: int(w) for c, w in zip(order, draws)}
            shifted = begin + pd.to_timedelta(
                [7 * jitter[c] for c in begin.index], unit="D")
            order = _by_start(shifted)   # numbers follow the shifted starts
        if cases:
            _apply(case_id_col, _numbered(None, "Case", order=order))
    if resources and resource_col in df.columns:
        _apply(resource_col, _numbered(log_df[resource_col], "Resource"))
    if roles and role_col in df.columns:
        _apply(role_col, _numbered(log_df[role_col], "Role"))

    core = set(core_columns(log_df))
    for col, how in attributes.items():
        if col not in df.columns or col in core or how == "keep":
            continue
        if how == "drop":
            df = df.drop(columns=[col])
        elif how == "pseudonymise":
            _apply(col, _numbered(log_df[col], _label(col)))
        else:
            df[col] = _bin(log_df[col])

    weeks = 0
    if time_shift:
        weeks = _week_shift(log_df, timestamp_col, start_timestamp_col)
        delta = pd.Timedelta(weeks=weeks)
        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = df[col] + delta
        rows.append(("(time shift)", "", f"{weeks:+d} weeks"))
    if jitter:
        per_row = pd.to_timedelta(
            log_df[case_id_col].map(jitter).fillna(0).astype("int64")
            .to_numpy() * 7, unit="D")
        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = df[col] + per_row
        rows.extend(("(case shift)", str(c), f"{w:+d} weeks")
                    for c, w in jitter.items())
    mapping = pd.DataFrame(rows, columns=["column", "original", "pseudonym"])
    mapping.attrs["weeks"] = weeks
    mapping.attrs["case_jitter"] = case_jitter
    return df, mapping


# ---- carrying filters across the switch ----------------------------------

_CMP = re.compile(
    r'(attr\(\s*"(?P<a1>[^"]+)"\s*\)\s*(?:==|!=)\s*)"(?P<v1>[^"]*)"'
    r'|"(?P<v2>[^"]*)"(?P<mid>\s*(?:==|!=)\s*attr\(\s*"(?P<a2>[^"]+)"\s*\))')


def translate_formula(expr: str, mapping, reverse: bool = False) -> str:
    """Rewrite the string literals an ƒ expression compares with a
    pseudonymised attribute — ``attr("Channel") == "Web"`` →
    ``attr("Channel") == "Channel 2"`` (or back, with ``reverse``). A value
    the mapping does not know is left as it is (the filter's own check then
    says it matches nothing)."""
    if not expr or mapping is None or len(mapping) == 0:
        return expr
    table: Dict[str, Dict[str, str]] = {}
    for col, o, p in mapping[["column", "original", "pseudonym"]].itertuples(
            index=False):
        src, dst = (p, o) if reverse else (o, p)
        table.setdefault(_label(col), {})[src] = dst

    def sub(m):
        if m.group("a1") is not None:
            t = table.get(m.group("a1"), {})
            v = m.group("v1")
            return f'{m.group(1)}"{t.get(v, v)}"'
        t = table.get(m.group("a2"), {})
        v = m.group("v2")
        return f'"{t.get(v, v)}"{m.group("mid")}'
    return _CMP.sub(sub, expr)


def shift_time_text(text: Optional[str], weeks: int) -> Optional[str]:
    """A ``"%Y-%m-%d %H:%M:%S"`` bound moved by ``weeks`` (a time window
    set before the dates were shifted, or after)."""
    if not text or not weeks:
        return text
    import pandas as pd
    t = pd.Timestamp(str(text)) + pd.Timedelta(weeks=weeks)
    return t.strftime("%Y-%m-%d %H:%M:%S")


def translate_calendar(calendar, mapping):
    """A business calendar (its dict, :meth:`~pm4py_ucm.util.timing.\
BusinessCalendar.to_dict`) for the log :func:`pseudonymise` returned with
    ``mapping``: its role and resource assignments name the pseudonyms (the
    calendars are assigned to the real names, which that log no longer
    has; names without a pseudonym stay), and its **holidays move with the
    dates**, by the whole-log shift (``mapping.attrs["weeks"]``), so a
    holiday still falls on the days it closed.

    That is exact for the whole-log shift, apart from daylight-saving
    changes, which fall on other dates in the shifted year. A per-case
    shift moves each case further by its own weeks, which one calendar
    cannot follow: working-time measures are then a close approximation,
    since the holidays no longer line up exactly with every case."""
    if not calendar or mapping is None:
        return calendar
    weeks = int(dict(getattr(mapping, "attrs", None) or {}).get("weeks") or 0)
    if not (weeks and dict(calendar).get("holidays")) and not (
            dict(calendar).get("assign") and len(mapping)):
        return calendar                      # nothing to change
    out = dict(calendar)
    if weeks and out.get("holidays"):
        out["holidays"] = shift_holidays(out["holidays"], weeks)
    if not out.get("assign") or len(mapping) == 0:
        return out
    table = {}
    for col, o, p in mapping[["column", "original", "pseudonym"]].itertuples(
            index=False):
        table.setdefault(str(col), {})[str(o)] = str(p)
    cols = {"role": out.get("role_column") or "org:role",
            "resource": out.get("resource_column") or "org:resource"}
    out["assign"] = [[k, table.get(cols.get(k, ""), {}).get(str(w), w), c]
                     for k, w, c in (list(a) for a in out["assign"])]
    return out


def shift_holidays(holidays, weeks: int):
    """Holidays (``[first, last, name]`` rows, ISO dates) moved by whole
    weeks, so each keeps its weekday."""
    import pandas as pd
    delta = pd.Timedelta(weeks=int(weeks))

    def move(day):
        return (pd.Timestamp(day) + delta).strftime("%Y-%m-%d") if day \
            else day
    out = []
    for h in holidays or ():
        h = list(h) + [None] * (3 - len(list(h)))
        out.append([move(h[0]), move(h[1]), h[2]])
    return out


__all__ += ["translate_calendar", "shift_holidays"]
