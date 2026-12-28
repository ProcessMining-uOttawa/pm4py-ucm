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
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

__all__ = ["pseudonymise", "ATTRIBUTE_ACTIONS", "REFERENCE_WEEK",
           "translate_formula", "shift_time_text", "core_columns",
           "export_check", "ExportCheck", "Finding", "MIN_GROUP"]

_CASE, _ACT, _TS, _START = ("case:concept:name", "concept:name",
                            "time:timestamp", "start_timestamp")
_RES, _ROLE = "org:resource", "org:role"

#: What can happen to an attribute column.
ATTRIBUTE_ACTIONS = ("keep", "drop", "pseudonymise", "bin", "numbers")

#: The Monday the shifted log's first event falls in (a whole number of
#: weeks from the original, so weekdays and business calendars line up).
REFERENCE_WEEK = "2000-01-03"

_BINS = 5


#: The columns the privacy settings treat on their own.
CORE_COLUMNS = (_CASE, _ACT, _TS, _START, _RES, _ROLE, "lifecycle:transition")


#: The transitions of the XES standard. Any other text in that column was typed
#: by someone, and can name them (#382).
_TRANSITION = "lifecycle:transition"
TRANSITIONS = frozenset({
    "schedule", "assign", "reassign", "withdraw", "start", "suspend", "resume",
    "complete", "autoskip", "manualskip", "pi_abort", "ate_abort", "unknown"})


def core_columns(log_df) -> Tuple[str, ...]:
    """The columns the privacy settings treat on their own (case id,
    activity, timestamps, resource, role); every other column is an
    attribute with its own action."""
    return tuple(c for c in CORE_COLUMNS if c in log_df.columns)


def column_action(column: str, privacy) -> str:
    """What :func:`pseudonymise` with the settings ``privacy`` does to a
    column: one of :data:`ATTRIBUTE_ACTIONS`. An action asked for one of
    :data:`CORE_COLUMNS` as if it were an attribute counts for nothing."""
    step = dict(privacy or ())
    flags = {_CASE: ("cases", True), _RES: ("resources", True),
             _ROLE: ("roles", False)}
    if not step:
        return "keep"
    if column in flags:
        return "pseudonymise" if step.get(*flags[column]) else "keep"
    if column in CORE_COLUMNS:
        return "keep"
    return dict(step.get("attributes") or ()).get(column) or "keep"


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
        order = sorted(first, key=lambda v: (-counts[v], first[v]))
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
    # An infinite value is in no range: it is left out, like a missing one.
    num = pd.to_numeric(series, errors="coerce").replace(
        [float("inf"), float("-inf")], float("nan"))
    ok = num.dropna()
    if ok.nunique() < 2:
        return series.astype(object).where(series.isna(), "all")
    cats = pd.qcut(num, q=min(_BINS, ok.nunique()), duplicates="drop")

    def fmt(x):
        return f"{x:g}"
    labels = {c: f"{fmt(c.left)}–{fmt(c.right)}"
              for c in cats.cat.categories}
    return cats.map(labels).astype(object)


def no_mapping():
    """The mapping of a log without a privacy step: nothing is replaced."""
    import pandas as pd
    out = pd.DataFrame(columns=["column", "original", "pseudonym"])
    out.attrs.update(weeks=0, case_jitter=0, protected=[], keys_by_alias={})
    return out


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
    ``"bin"`` (numbers → five quantile ranges) or ``"numbers"`` (the numbers as
    they are, anything else left out: a column of amounts in which someone
    typed a name). ``time_shift`` moves every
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

    A ``lifecycle:transition`` that is not of the XES standard is free text: it
    always becomes ``lifecycle:transition 1…``. The standard ones stay.

    A date shift moves every datetime column. The event timestamps
    (``timestamp_col``, ``start_timestamp_col``) are read as dates first
    when they are held as text, and a ``ValueError`` says so when they
    cannot be; any other column held as text is not a date to this
    function and stays as it is.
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
    # Which columns the step protects (an empty one included), and each
    # original's name as a table spells it (name_key) before it is written
    # as text: 42.0 in a numeric column is the person "42" (#349).
    protected = [c for c, enabled in ((resource_col, resources), (role_col, roles))
                 if enabled and c]
    keys: Dict[str, Dict[str, str]] = {}

    def _apply(col, table):
        df[col] = log_df[col].map(table).where(log_df[col].notna(), None)
        rows.extend((col, str(o), p) for o, p in table.items())
        protected.append(col)
        from .names import name_key
        keys[col] = {str(alias): name_key(o) for o, alias in table.items()}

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
    def _performers(col):
        # A blank or whitespace-only role or resource is a missing one: it
        # gets no pseudonym (and uses no number), as the checks read it.
        s = log_df[col]
        return s[s.astype(str).str.strip() != ""]
    if resources and resource_col in df.columns:
        _apply(resource_col, _numbered(_performers(resource_col), "Resource"))
    if roles and role_col in df.columns:
        _apply(role_col, _numbered(_performers(role_col), "Role"))

    if _TRANSITION in df.columns:
        said = log_df[_TRANSITION]
        typed = said[said.notna() & ~said.astype(str).str.strip().str.lower()
                     .isin(TRANSITIONS | {""})]
        if len(typed):
            table = _numbered(typed, _TRANSITION)
            df[_TRANSITION] = said.astype(object).where(
                ~said.index.isin(typed.index) if said.index.is_unique
                else ~said.isin(list(table)), said.map(table))
            rows.extend((_TRANSITION, str(o), p) for o, p in table.items())

    core = set(core_columns(log_df))
    for col, how in attributes.items():
        if col not in df.columns or col in core or how == "keep":
            continue
        if how == "drop":
            df = df.drop(columns=[col])
        elif how == "pseudonymise":
            _apply(col, _numbered(log_df[col], _label(col)))
        elif how == "numbers":
            df[col] = pd.to_numeric(log_df[col], errors="coerce")
        else:
            df[col] = _bin(log_df[col])

    weeks = 0
    if time_shift or jitter:
        # The shift moves datetime columns. An event's own timestamps held
        # as text would stay where they were while the mapping said they
        # moved: read them as dates first, or refuse.
        for ts_col in (timestamp_col, start_timestamp_col):
            if (ts_col and ts_col in df.columns
                    and not pd.api.types.is_datetime64_any_dtype(df[ts_col])):
                try:
                    df[ts_col] = pd.to_datetime(log_df[ts_col])
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"the timestamp column {ts_col!r} could not be read "
                        f"as dates, so it cannot be shifted: {exc}") from exc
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
    mapping.attrs["protected"] = list(dict.fromkeys(protected))
    mapping.attrs["keys_by_alias"] = keys
    return df, mapping


# ---- the export check (#264) ----------------------------------------------

#: The smallest group the export check leaves unflagged: a value or a path
#: shared by fewer cases than this is reported.
MIN_GROUP = 5

_SAMPLE_CHARS = 40
#: Above this share of values held by a single case, a column is read as
#: free text (or as exact numbers) rather than as a set of groups.
_UNIQUE_SHARE = 0.5


@dataclass(frozen=True)
class Finding:
    """One thing the export check found in a log about to be shared."""

    #: ``identifier`` | ``free_text`` | ``exact_numbers`` | ``small_groups``
    #: | ``rare_paths`` | ``dates``.
    kind: str
    #: The column it is about ("" for the whole log).
    column: str
    #: What was found, in one sentence.
    message: str
    #: What to do about it, in one sentence.
    remedy: str
    #: ``warning``, or ``note`` for what is usual in a real log (rare
    #: paths) or already mitigated (a whole-log date shift).
    level: str = "warning"
    #: How many values (or variants) and how many cases it concerns.
    n_values: int = 0
    n_cases: int = 0


@dataclass
class ExportCheck:
    """What a log would show its recipient: :func:`export_check`'s result."""

    #: One row per column of the file (and per dropped column): ``column``,
    #: ``treatment``, ``level`` (case / event), ``distinct``, ``sample``.
    columns: Any
    findings: List[Finding] = field(default_factory=list)
    n_cases: int = 0
    n_events: int = 0
    min_group: int = MIN_GROUP

    @property
    def warnings(self) -> List[Finding]:
        return [f for f in self.findings if f.level == "warning"]

    @property
    def notes(self) -> List[Finding]:
        return [f for f in self.findings if f.level != "warning"]

    def summary(self) -> str:
        """``"3 things to look at, 1 note"`` or ``"nothing found"``."""
        w, n = len(self.warnings), len(self.notes)
        if not (w or n):
            return "nothing found"
        parts = []
        if w:
            parts.append(f"{w} thing{'s' if w != 1 else ''} to look at")
        if n:
            parts.append(f"{n} note{'s' if n != 1 else ''}")
        return ", ".join(parts)

    def to_text(self) -> str:
        """The findings, one per line, each with its remedy."""
        head = (f"Export check ({self.n_cases:,} cases, {self.n_events:,} "
                f"events, smallest group {self.min_group}): "
                f"{self.summary()}.")
        return "\n".join([head] + [
            f"- {'!' if f.level == 'warning' else 'i'} {f.message} "
            f"{f.remedy}" for f in self.findings])


def _privacy_dict(privacy) -> Dict[str, Any]:
    """The privacy settings as a dict (``None`` / empty: nothing was
    applied), whether given as keyword arguments of :func:`pseudonymise`
    or as the web app's sorted pairs."""
    if not privacy:
        return {}
    d = dict(privacy)
    d["attributes"] = dict(d.get("attributes") or ())
    # A flag left out is the transform's default, as in
    # ``pseudonymise(log, time_shift=True)``: cases and resources on.
    d.setdefault("cases", True)
    d.setdefault("resources", True)
    d.setdefault("roles", False)
    return d


def _reads_like_prose(value) -> bool:
    """Whether a lone value reads like a sentence rather than a label:
    three words or more."""
    return isinstance(value, str) and len(value.split()) >= 3


def _plural(n: int, one: str, many: Optional[str] = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def export_check(log_df, privacy=None, min_group: int = MIN_GROUP, *,
                 cost_columns: Sequence[str] = (),
                 case_id_col: str = _CASE, activity_col: str = _ACT,
                 resource_col: str = _RES, role_col: str = _ROLE,
                 timestamp_col: str = _TS,
                 start_timestamp_col: Optional[str] = _START) -> ExportCheck:
    """What ``log_df`` would show whoever receives it, and what in it could
    still point to a person (#264).

    ``log_df`` is the log **as it will be written** (after
    :func:`pseudonymise` and any filter). ``privacy`` is the settings that
    were applied to it, as the keyword arguments of :func:`pseudonymise`
    (``{"cases": True, "resources": True, "attributes": {...},
    "time_shift": ..., "case_jitter": ...}``) or ``None`` when nothing was:
    a column's treatment is read from them, never guessed from its values.
    A flag the settings leave out has :func:`pseudonymise`'s default
    (cases and resources on, roles off); ``None`` or ``{}`` means the step
    was not applied at all.

    The result lists every column with its treatment, its number of
    distinct values and one value as the recipient will see it, and the
    findings:

    * ``identifier`` — case IDs or resources left as they were;
    * ``free_text`` — a kept text column most of whose values belong to a
      single case (a column with one value: when that value reads like a
      sentence);
    * ``exact_numbers`` — the same for a kept numeric column;
    * ``small_groups`` — values of an attribute, a resource or a role
      shared by fewer than ``min_group`` cases;
    * ``rare_paths`` — variants followed by fewer than ``min_group`` cases
      (a note: usual in a real log);
    * ``dates`` — dates left exact, or moved by one shift for the whole
      log (a note).

    It looks at one column at a time: cases that are alone on a
    **combination** of attributes are not found. Cost columns
    (``cost_columns``) are listed and not examined. An event without a
    case id is counted in ``n_events`` and in no group; its values are
    still listed, and a value only such events hold is held by no case.
    """
    import pandas as pd

    opts = _privacy_dict(privacy)
    actions = opts.get("attributes") or {}
    k = max(1, int(min_group or 1))
    cost = {str(c) for c in cost_columns or ()} | {"cost:model"}
    has_case = case_id_col in log_df.columns
    case = log_df[case_id_col] if has_case else pd.Series(
        range(len(log_df)), index=log_df.index)
    n_cases = int(case.nunique())
    core = {case_id_col, activity_col, timestamp_col, start_timestamp_col,
            resource_col, role_col, "lifecycle:transition"}

    shifted = bool(opts.get("time_shift"))
    jitter = int(opts.get("case_jitter") or 0)
    if jitter:
        date_treatment = f"shifted, each case within ±{jitter} weeks"
    elif shifted:
        date_treatment = "shifted, whole log"
    else:
        date_treatment = "exact dates"

    def is_date(col):
        return (col in (timestamp_col, start_timestamp_col)
                or pd.api.types.is_datetime64_any_dtype(log_df[col]))

    def treatment(col):
        if col == case_id_col:
            return "pseudonymised" if opts.get("cases") else "original"
        if col == resource_col:
            return "pseudonymised" if opts.get("resources") else "original"
        if col == role_col:
            return "pseudonymised" if opts.get("roles") else "original"
        if is_date(col):
            return date_treatment
        if col == _TRANSITION and opts:
            return "standard ones kept"
        how = actions.get(col, "keep")
        if how in ("pseudonymise", "bin"):
            return "pseudonymised" if how == "pseudonymise" else "binned"
        if col in cost:
            return "kept (cost)"
        return "numbers only" if how == "numbers" else "kept"

    def per_value(col):
        """(cases per value, whether each case has one value)."""
        ser = log_df[col]
        try:
            pairs = pd.DataFrame({"c": case.to_numpy(),
                                  "v": ser.to_numpy()}).drop_duplicates()
        except TypeError:           # unhashable values (lists, dicts)
            pairs = pd.DataFrame({"c": case.to_numpy(),
                                  "v": ser.astype(str).to_numpy()}
                                 ).drop_duplicates()
        # An event with no case id belongs to no case: it must not count
        # as one more case holding its values. Its values still ship, so
        # they stay in the count of distinct values, held by no case.
        shipped = pd.unique(pairs["v"].dropna())
        pairs = pairs.dropna(subset=["c"])
        one_per_case = len(pairs) <= n_cases
        held_by = pairs.dropna(subset=["v"]).groupby(
            "v", sort=False)["c"].size()
        return held_by.reindex(shipped, fill_value=0), one_per_case

    def sample(col):
        ser = log_df[col].dropna()
        if ser.empty:
            return ""
        text = str(ser.iloc[0])
        return text if len(text) <= _SAMPLE_CHARS else (
            text[:_SAMPLE_CHARS - 1] + "…")

    rows, findings = [], []
    for col in log_df.columns:
        col = str(col)
        treat = treatment(col)
        cpv, one_per_case = per_value(col)
        rows.append({"column": col, "treatment": treat,
                     "level": "case" if one_per_case else "event",
                     "distinct": int(len(cpv)), "sample": sample(col)})
        if not len(cpv):
            continue
        if col == case_id_col:
            if treat == "original":
                findings.append(Finding(
                    "identifier", col,
                    f"The {_plural(n_cases, 'case ID')} are the original "
                    f"ones (such as `{sample(col)}`).",
                    "Pseudonymise case IDs in the Privacy step.",
                    n_values=n_cases, n_cases=n_cases))
            continue
        if col == resource_col and treat == "original":
            findings.append(Finding(
                "identifier", col,
                f"`{col}` names {_plural(len(cpv), 'performer')} as in the "
                f"original log (such as `{sample(col)}`).",
                "Pseudonymise resources in the Privacy step.",
                n_values=int(len(cpv)), n_cases=n_cases))
        if col in (activity_col, "lifecycle:transition") or is_date(col) \
                or col in cost:
            continue
        numeric = (pd.api.types.is_numeric_dtype(log_df[col])
                   and not pd.api.types.is_bool_dtype(log_df[col]))
        alone = int((cpv == 1).sum())
        # One value is not a spread: whether it is free text cannot be
        # told from how many cases hold it, only from what it reads like
        # (a sentence). Otherwise it is a group, small or not.
        if len(cpv) > 1:
            mostly_alone = alone / len(cpv) > _UNIQUE_SHARE
        else:
            mostly_alone = not numeric and _reads_like_prose(cpv.index[0])
        if (treat in ("kept", "numbers only") and col not in core
                and mostly_alone):
            # The cases those one-case values belong to: several of them
            # can sit in one case (an event attribute).
            alone_cases = int(case[log_df[col].isin(
                cpv[cpv == 1].index)].nunique())
            if numeric:
                findings.append(Finding(
                    "exact_numbers", col,
                    f"`{col}` is kept exact: {alone:,} of its "
                    f"{_plural(len(cpv), 'value')} belong to one case each.",
                    "Bin it into ranges, or drop it, in the Privacy step.",
                    n_values=alone, n_cases=alone_cases))
            elif len(cpv) == 1:
                findings.append(Finding(
                    "free_text", col,
                    f"`{col}` reads like free text (`{sample(col)}`).",
                    "Drop it, or pseudonymise it, in the Privacy step.",
                    n_values=1, n_cases=int(cpv.iloc[0])))
            else:
                findings.append(Finding(
                    "free_text", col,
                    f"`{col}` looks like free text: {alone:,} of its "
                    f"{_plural(len(cpv), 'value')} belong to one case each "
                    f"(such as `{sample(col)}`).",
                    "Drop it, or pseudonymise it, in the Privacy step.",
                    n_values=alone, n_cases=alone_cases))
            continue
        small = cpv[cpv < k]
        if len(small):
            held = int(case[log_df[col].isin(small.index)].nunique())
            what = {resource_col: "performer", role_col: "role"}.get(
                col, "value")
            findings.append(Finding(
                "small_groups", col,
                f"`{col}`: {_plural(len(small), what)} out of {len(cpv):,} "
                f"{'is' if len(small) == 1 else 'are'} shared by fewer than "
                f"{k} cases ({_plural(held, 'case')} in all).",
                ("Bin it, drop it, or filter those cases out."
                 if col not in core else
                 "Filter those cases out, or leave the column out of what "
                 "you publish."),
                n_values=int(len(small)), n_cases=held))
    for col, how in actions.items():
        if how == "drop" and col not in log_df.columns:
            rows.append({"column": str(col), "treatment": "dropped (not in "
                         "the file)", "level": "", "distinct": 0,
                         "sample": ""})

    # Rare paths: variants in the order of the timestamps (row order
    # within a case when there are none).
    if has_case and activity_col in log_df.columns and n_cases:
        seq = log_df[[case_id_col, activity_col]]
        if timestamp_col in log_df.columns:
            seq = seq.assign(_t=pd.to_datetime(
                log_df[timestamp_col], errors="coerce", utc=True)
            ).sort_values("_t", kind="stable")
        # As tuples: a joined string would make one path of A then B and
        # of a single activity whose name holds the separator.
        variants = seq.groupby(case_id_col, sort=False)[activity_col].agg(
            tuple)
        sizes = variants.value_counts()
        rare = sizes[sizes < k]
        if len(rare):
            held = int(rare.sum())
            pct = 100.0 * held / n_cases
            share = "less than 1%" if pct < 0.5 else f"{pct:.0f}%"
            findings.append(Finding(
                "rare_paths", "",
                f"{_plural(len(rare), 'variant')} out of {len(sizes):,} "
                f"{'is' if len(rare) == 1 else 'are'} followed by fewer than "
                f"{k} cases: {_plural(held, 'case')}, "
                f"{share} of the log. A rare path can "
                "be recognised by someone who knows the case.",
                "Keep the frequent variants only (the variant filter), if "
                "that matters for this recipient.",
                level="note", n_values=int(len(rare)), n_cases=held))

    dated = [c for c in log_df.columns if is_date(c)
             and log_df[c].notna().any()]
    if dated and not jitter:
        if shifted:
            findings.append(Finding(
                "dates", "",
                "Every date moved by the same number of weeks: whoever "
                "knows the real date of one case can undo the shift for "
                "all of them.",
                "Add a per-case shift in the Privacy step, if dates matter "
                "for this recipient.", level="note"))
        else:
            findings.append(Finding(
                "dates", "",
                "Dates and times are the original ones.",
                "Shift dates by whole weeks in the Privacy step: durations, "
                "order and weekdays stay the same."))
    order = {"identifier": 0, "dates": 1, "free_text": 2,
             "exact_numbers": 3, "small_groups": 4, "rare_paths": 5}
    findings.sort(key=lambda f: (f.level != "warning", order[f.kind],
                                 f.column != case_id_col))
    first = [case_id_col, activity_col, timestamp_col, start_timestamp_col,
             resource_col, role_col]
    rows.sort(key=lambda r: (first.index(r["column"])
                             if r["column"] in first else len(first),
                             r["column"].lower() if r["column"] not in first
                             else ""))
    table = pd.DataFrame(rows, columns=["column", "treatment", "level",
                                        "distinct", "sample"])
    return ExportCheck(table, findings, n_cases, int(len(log_df)), k)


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
    from .names import name_key
    table = pseudonym_lookup(mapping)
    cols = {"role": out.get("role_column") or "org:role",
            "resource": out.get("resource_column") or "org:resource"}
    out["assign"] = [[k, alias, c] for k, w, c in out["assign"]
                     for alias in table.get(cols.get(k, ""), {}).get(name_key(w), [w])]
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


_WHOLE_FLOAT = re.compile(r"[+-]?\d+\.0+")


def protected_columns(mapping) -> List[str]:
    """The columns :func:`pseudonymise` protected to give ``mapping``
    (``mapping.attrs["protected"]``, an empty column included). A mapping
    without that note (read back from a file) is taken to protect the
    columns it names."""
    if mapping is None:
        return []
    attrs = dict(getattr(mapping, "attrs", None) or {})
    if "protected" in attrs:
        return [str(c) for c in attrs["protected"] or ()]
    if not len(mapping):
        return []
    return [str(c) for c in dict.fromkeys(mapping["column"])
            if not str(c).startswith("(")]


def pseudonym_lookup(mapping) -> Dict[str, Dict[str, List[str]]]:
    """``{column: {name: [pseudonyms]}}``: each original of ``mapping`` by
    the name a permissions or rates table would give it
    (:func:`pm4py_ucm.util.names.name_key` of the **typed** value, which
    ``mapping.attrs["keys_by_alias"]`` keeps: 42.0 in a numeric column is
    "42"). Several originals with one name (42 and "42") give all their
    pseudonyms. Without the note, a text such as "42.0" is also "42";
    "001" and "1" stay two people either way."""
    from .names import name_key
    out: Dict[str, Dict[str, List[str]]] = {}
    if mapping is None or not len(mapping):
        return out
    typed = dict(dict(getattr(mapping, "attrs", None) or {}).get(
        "keys_by_alias") or {})
    for col, o, p in mapping[["column", "original", "pseudonym"]].itertuples(
            index=False):
        col, o, p = str(col), str(o), str(p)
        if col.startswith("("):
            continue
        names = set()
        if col in typed and p in typed[col]:
            names.add(typed[col][p])
        else:
            names.add(name_key(o) or o)
            if _WHOLE_FLOAT.fullmatch(o.strip()):
                names.add(str(int(float(o))))
        for n in names:
            if n is None:
                continue
            got = out.setdefault(col, {}).setdefault(n, [])
            if p not in got:
                got.append(p)
    return out


def translate_permissions(permissions, mapping, role_column: str = "org:role",
                          resource_column: str = "org:resource",
                          left_out: Optional[List] = None):
    """A permissions table (its dict, :meth:`~pm4py_ucm.algo.authorisation.\
Permissions.to_dict`) for the log :func:`pseudonymise` returned with
    ``mapping``: the permissions are typed against the real names (issue
    #349), and the log names pseudonyms.

    On a column the step **protected** a name is translated only through
    the mapping (:func:`pseudonym_lookup`; a name shared by several
    originals gives a row for each pseudonym). A name the mapping does not
    hold is someone the log does not have: its row is left out (appended
    to ``left_out`` when given), never kept under its own name, which
    could be a pseudonym (a real ``Resource 1`` would match whoever got
    that pseudonym) and would put an original name beside protected data.
    Its activity **stays checked**: the dict always carries ``checked``.
    On a column the step left alone (roles kept as they are) names pass
    unchanged."""
    if not permissions or mapping is None:
        return permissions
    from .names import name_key
    # Plain data in, plain data out (util does not import algo): the dict
    # of Permissions.to_dict, or anything with a to_dict giving it.
    data = dict(permissions.to_dict() if hasattr(permissions, "to_dict")
                and not isinstance(permissions, Mapping) else permissions)
    protected = set(protected_columns(mapping))
    lookup = pseudonym_lookup(mapping)
    cols = {"role": role_column, "resource": resource_column}
    rows, seen = [], set()
    checked = [a for a in data.get("checked") or ()]
    for r in data.get("rows") or ():
        r = list(r)
        a, k, n = r[:3]
        ok = r[3] if len(r) > 3 else True
        checked.append(a)
        col = cols.get(k, "")
        if col not in protected:
            targets = [n]
        else:
            targets = lookup.get(col, {}).get(name_key(n) or n, [])
            if not targets and left_out is not None:
                left_out.append([a, k, n, ok])
        for t in targets:
            if (a, k, t) not in seen:
                seen.add((a, k, t))
                rows.append([a, k, t, ok])
    data["rows"] = rows
    data["checked"] = list(dict.fromkeys(checked))
    return data


__all__ += ["translate_calendar", "shift_holidays", "translate_permissions",
            "protected_columns", "pseudonym_lookup"]
