"""Authorisation check: who may do what, against who did it (issue #349).

The analyst states which **roles** (and, where needed, which individual
**resources**) may perform each activity. The check reads every event's
role and resource and flags the events performed by someone who was not
allowed to.

A permissions table has one row per (activity, role or resource), with a
*permitted* flag, and the list of the activities it **checks**::

    activity,kind,name,permitted
    Approve Claim,role,Claims Manager,true
    Approve Claim,role,Clerk,false
    Approve Claim,resource,Claims Handler-000017,true
    Register Claim,role,Clerk,true
    Archive Claim,,,

A row whose box is unticked (``permitted`` false) says, in so many words,
that this role or resource may *not* do the activity: it grants nothing,
and it keeps the activity checked. A row with an activity and neither a
kind nor a name (``Archive Claim`` above) checks the activity with no one
permitted. As plain data (what a project saves)::

    {"rows": [[activity, kind, name, permitted], ...],
     "checked": [activity, ...]}

``checked`` lists every activity the table holds, ticked or not, and stays
when the last row of an activity goes (a protected bundle leaves out the
rows naming people its log does not hold; their activities stay checked).
A dict without ``checked`` (written before it existed) checks the
activities of its rows; a row of three elements is permitted.

The rules (the maintainer's decisions on #349):

* An event is **permitted** when its role is permitted for its activity,
  or its resource is: a resource row *adds* a permission (a named person
  allowed beside the roles).
* An activity the table does not check is **not checked**: its events are
  counted as *unchecked*, never as violations. So is an event with no
  activity.
* An event of a checked activity with no role (and whose resource has no
  permitted row for the activity) is **undetermined**: counted on its
  own, not a violation. On a log without a role column every event is
  judged by its resource alone, and :attr:`AuthorisationResult.notes`
  says so.
* A resource seen with several roles is judged event by event, by the
  role recorded on *that* event.
* Otherwise the event is a **violation**; it is also an **exception**
  (``counts["exceptions"]``) when an unticked row names its role or its
  resource: an exception the table lists, as Suggest lists the rare ones.

Separation of duties (two activities of one case that must not be done by
the same person) is not part of this check.

Names are compared as :func:`pm4py_ucm.util.names.name_key` spells them
(``42``, ``42.0`` and ``"42"`` are one person; ``"001"`` and ``"1"`` two).
Activities are compared **exactly as written** (after any rename the
caller applied): ``" Approve "`` and ``"Approve"`` are two activities.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple, cast

from ..util.names import name_key, name_keys

#: The kinds of permission rows.
KINDS = ("role", "resource")

#: The columns of a permissions CSV, in order. ``permitted`` may be left
#: out (every row is then permitted, as in a CSV written before it).
CSV_FIELDS = ("activity", "kind", "name", "permitted")

#: The columns a permissions CSV must have.
REQUIRED_FIELDS = ("activity", "kind", "name")

#: The share of an activity's events a role must perform to be suggested
#: as permitted (:func:`suggest_permissions`): low enough to keep every
#: role that does the activity as a matter of course, high enough to leave
#: out the odd exception, which is what the check is there to show.
DEFAULT_THRESHOLD = 0.05

#: The status of an event.
PERMITTED, VIOLATION, UNDETERMINED, UNCHECKED = (
    "permitted", "violation", "undetermined", "unchecked")

_TRUE = {"true", "yes", "y", "1", "x", "permitted", "allowed", "✓", "✔"}
_FALSE = {"false", "no", "n", "0", "not permitted", "denied", "forbidden"}


def _missing(v) -> bool:
    if v is None:
        return True
    try:
        import pandas as pd
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def _blank(v) -> bool:
    return _missing(v) or not str(v).strip()


def activity_label(v) -> Optional[str]:
    """An activity as the check compares it: the text **as written**, or
    ``None`` when it is missing (``None``, ``NaN``, ``pd.NA``) or blank."""
    if _blank(v):
        return None
    return str(v)


def _flag(v) -> bool:
    """A *permitted* cell: blank is permitted (a CSV written before the
    column existed); otherwise yes/no words, 1/0 or a bool."""
    if _blank(v):
        return True
    if isinstance(v, bool):
        return v
    try:
        import numpy as np
        if isinstance(v, np.bool_):
            return bool(v)
    except ImportError:  # pragma: no cover
        pass
    t = str(v).strip().lower()
    if t in _TRUE:
        return True
    if t in _FALSE:
        return False
    try:
        number = float(t)
        if number not in (0.0, 1.0):
            raise ValueError
        return bool(number)
    except ValueError:
        raise ValueError(f"permitted must be true or false, not {v!r}") \
            from None


def _row(activity, kind, name, permitted=True) -> Tuple[str, str, str, bool]:
    a = activity_label(activity)
    k = "" if _blank(kind) else str(kind).strip().lower()
    n = name_key(name) or ""
    if not a:
        raise ValueError("a permission needs an activity")
    if k not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")
    if not n:
        raise ValueError(f"{a!r}: a {k} permission needs a name")
    return (a, k, n, _flag(permitted))


def _record(activity, kind, name, permitted=None):
    """A row of a table (CSV, DataFrame): ``(row, None)``, or
    ``(None, activity)`` for an activity checked with no row (a kind and a
    name both left blank)."""
    if _blank(kind) and _blank(name) and not _blank(activity):
        return None, activity_label(activity)
    return _row(activity, kind, name,
                True if permitted is None else permitted), None


@dataclass
class Permissions:
    """Who may perform each activity.

    ``rows`` are ``(activity, kind, name, permitted)`` with ``kind`` "role"
    or "resource" (a row of three is permitted); ``checked`` the
    activities the table checks, in order: those of the rows, and any
    named with no row (``None``: the rows' activities only). Duplicate
    rows are dropped, the first kept. ``left_out`` counts the rows a
    protected bundle left out (people its log does not hold), for the
    recipient to be told."""

    rows: List[Tuple[str, str, str, bool]] = field(default_factory=list)
    checked: Optional[List[str]] = None
    left_out: int = 0

    def __post_init__(self):
        seen, out = set(), []
        for r in self.rows or ():
            r = list(r)
            t = _row(*r[:4]) if len(r) >= 4 else _row(*r[:3])
            if t[:3] not in seen:
                seen.add(t[:3])
                out.append(t)
        self.rows = out
        acts = []
        for a in self.checked or ():
            label = activity_label(a)
            if label is None:
                raise ValueError("a checked activity needs a name")
            acts.append(label)
        self.checked = list(dict.fromkeys(acts + [r[0] for r in out]))
        self.left_out = int(self.left_out or 0)

    # ---- conversions ----------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        """Plain data (what a project saves): ``{"rows": [[a, k, n,
        permitted], …], "checked": [a, …]}``, and ``"left_out"`` when a
        protected bundle left rows out."""
        out: Dict[str, Any] = {"rows": [list(r) for r in self.rows],
                               # a list once __post_init__ has run
                               "checked": list(cast(List[str],
                                                    self.checked))}
        if self.left_out:
            out["left_out"] = self.left_out
        return out

    @classmethod
    def from_dict(cls, data: Optional[Mapping[str, Any]]) -> "Permissions":
        d = dict(data or {})
        return cls(rows=[tuple(r) for r in (d.get("rows") or ())],
                   checked=list(d.get("checked") or ()),
                   left_out=int(d.get("left_out") or 0))

    @classmethod
    def coerce(cls, value) -> "Permissions":
        """A :class:`Permissions` from itself, its dict, a list of rows or
        a DataFrame with the CSV's columns (``permitted`` optional)."""
        if isinstance(value, Permissions):
            return value
        if value is None:
            return cls()
        if isinstance(value, Mapping):
            return cls.from_dict(value)
        if hasattr(value, "to_dict") and hasattr(value, "columns"):
            cols = {str(c).strip().lower(): c for c in value.columns}
            missing = [c for c in REQUIRED_FIELDS if c not in cols]
            if missing:
                raise ValueError(f"the table needs columns {REQUIRED_FIELDS}"
                                 f"; missing {missing}")
            rows, checked = [], []
            for r in value.to_dict("records"):
                row, act = _record(
                    r[cols["activity"]], r[cols["kind"]], r[cols["name"]],
                    r[cols["permitted"]] if "permitted" in cols else None)
                if row is not None:
                    rows.append(row)
                    checked.append(row[0])
                elif act is not None:
                    checked.append(act)
            return cls(rows=rows, checked=checked)
        return cls(rows=[tuple(r) for r in value])

    def to_csv(self) -> str:
        """``activity,kind,name,permitted``; an activity checked with no
        row is a line with a blank kind and name."""
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(CSV_FIELDS)
        by_act: Dict[str, list] = {}
        for r in self.rows:           # one pass, rows kept in their order
            by_act.setdefault(r[0], []).append(r)
        for a in cast(List[str], self.checked):  # set by __post_init__
            for r in by_act.get(a, ()):
                w.writerow([r[0], r[1], r[2], "true" if r[3] else "false"])
            if a not in by_act:
                w.writerow([a, "", "", ""])
        return buf.getvalue()

    @classmethod
    def from_csv(cls, source) -> "Permissions":
        """Rows from CSV text, bytes, a path or a file object, with the
        columns ``activity,kind,name`` and, optionally, ``permitted`` (any
        case, any order; without it, every row is permitted). Activities
        are read as written. Raises ``ValueError`` naming the line of the
        first bad row."""
        if hasattr(source, "read"):
            source = source.read()
        if hasattr(source, "__fspath__"):
            with open(source, encoding="utf-8-sig") as fh:
                source = fh.read()
        if isinstance(source, bytes):
            source = source.decode("utf-8-sig")
        elif (isinstance(source, str) and "\n" not in source
              and "," not in source):
            with open(source, encoding="utf-8-sig") as fh:
                source = fh.read()
        source = source.lstrip("﻿")
        reader = csv.DictReader(io.StringIO(source))
        header = {h: str(h).strip().lower() for h in reader.fieldnames or ()}
        missing = [c for c in REQUIRED_FIELDS if c not in header.values()]
        if missing:
            raise ValueError(f"the CSV needs the columns activity, kind and "
                             f"name; missing {', '.join(missing)}")
        rows, checked = [], []
        for i, raw in enumerate(reader, start=2):
            rec = {header[k]: v for k, v in raw.items() if k in header}
            if not any(str(v or "").strip() for v in rec.values()):
                continue
            try:
                row, act = _record(rec.get("activity"), rec.get("kind"),
                                   rec.get("name"), rec.get("permitted"))
            except ValueError as exc:
                raise ValueError(f"line {i}: {exc}") from None
            if row is not None:
                rows.append(row)
                checked.append(row[0])
            else:
                checked.append(act)
        return cls(rows=rows, checked=checked)

    # ---- queries --------------------------------------------------------
    def activities(self) -> List[str]:
        """The checked activities, in the table's order."""
        return list(cast(List[str], self.checked))  # set by __post_init__

    def grants(self) -> List[Tuple[str, str, str]]:
        """The permitted rows, ``(activity, kind, name)``."""
        return [r[:3] for r in self.rows if r[3]]

    def exceptions(self) -> List[Tuple[str, str, str]]:
        """The rows left unticked: ``(activity, kind, name)`` named as not
        permitted."""
        return [r[:3] for r in self.rows if not r[3]]

    def allowed(self, kind: str) -> Dict[str, set]:
        """``{activity: {names}}`` permitted, for one kind."""
        out: Dict[str, set] = {}
        for a, k, n, ok in self.rows:
            if k == kind and ok:
                out.setdefault(a, set()).add(n)
        return out

    def denied(self, kind: str) -> Dict[str, set]:
        """``{activity: {names}}`` of the unticked rows, for one kind."""
        out: Dict[str, set] = {}
        for a, k, n, ok in self.rows:
            if k == kind and not ok:
                out.setdefault(a, set()).add(n)
        return out

    def __len__(self) -> int:
        return len(self.rows)


@dataclass
class AuthorisationResult:
    """What :func:`check_authorisation` found.

    ``events`` holds every event with its ``status`` (permitted,
    violation, undetermined, unchecked); ``violations`` the violating ones
    only. The summaries count the *checked* events (those of an activity
    the table checks): per activity, per role, per resource, and per case
    (cases with at least one violation, most first).

    ``counts`` holds ``events``, ``checked``, ``permitted``,
    ``violations``, ``exceptions`` (the violations an unticked row names),
    ``undetermined``, ``unchecked``, ``cases`` and
    ``cases_with_violation``. :attr:`determinate` is ``False`` when no
    event could be judged (nothing checked, or every checked event
    undetermined): a result with no violation then says nothing."""

    events: Any
    violations: Any
    by_activity: Any
    by_role: Any
    by_resource: Any
    by_case: Any
    counts: Dict[str, int]
    unchecked_activities: List[str]
    unknown_activities: List[str]
    has_role_column: bool
    has_resource_column: bool
    notes: List[str] = field(default_factory=list)

    @property
    def violation_share(self) -> float:
        """Violations over checked events (0 when none is checked)."""
        c = self.counts
        return c["violations"] / c["checked"] if c["checked"] else 0.0

    @property
    def case_share(self) -> float:
        """Cases with a violation over all cases."""
        c = self.counts
        return c["cases_with_violation"] / c["cases"] if c["cases"] else 0.0

    @property
    def determinate(self) -> bool:
        """Whether at least one event was judged permitted or violation."""
        c = self.counts
        return c["checked"] - c["undetermined"] > 0

    def to_text(self) -> str:
        c = self.counts
        if not self.determinate:
            parts = [f"No event could be judged: {c['checked']:,} checked, "
                     f"{c['undetermined']:,} of them undetermined (no role)"]
            if c["unchecked"]:
                parts.append(f"{c['unchecked']:,} events of "
                             f"{len(self.unchecked_activities)} activities "
                             "not checked")
            return "; ".join(parts) + "." + "".join(" " + n
                                                    for n in self.notes)
        parts = [f"{c['violations']:,} of {c['checked']:,} checked events "
                 f"violate a permission ({self.violation_share:.1%}), in "
                 f"{c['cases_with_violation']:,} of {c['cases']:,} cases"]
        if c.get("exceptions"):
            parts.append(f"{c['exceptions']:,} of them by a role or a "
                         "resource the table names as not permitted")
        if c["undetermined"]:
            parts.append(f"{c['undetermined']:,} undetermined (no role)")
        if c["unchecked"]:
            parts.append(f"{c['unchecked']:,} events of "
                         f"{len(self.unchecked_activities)} activities "
                         "not checked")
        return "; ".join(parts) + "." + "".join(" " + n for n in self.notes)


def _activities(series):
    """The activities as the check compares them (:func:`activity_label`):
    an object Series, ``None`` where one is missing."""
    import pandas as pd
    return pd.Series([activity_label(v) for v in
                      series.to_numpy(dtype=object)],
                     index=series.index, dtype=object)


def _names(df, col):
    import pandas as pd
    if col and col in df.columns:
        return pd.Series(name_keys(df[col].to_numpy(dtype=object)),
                         index=df.index, dtype=object)
    return pd.Series([None] * len(df), index=df.index, dtype=object)


def check_authorisation(log, permissions, role_attr: str = "org:role",
                        resource_attr: str = "org:resource",
                        activity_key: str = "concept:name",
                        case_key: str = "case:concept:name",
                        timestamp_key: str = "time:timestamp",
                        ) -> AuthorisationResult:
    """Check every event of ``log`` (a pandas DataFrame, or anything
    ``pm4py.convert_to_dataframe`` reads) against ``permissions`` (a
    :class:`Permissions`, its dict, a list of rows or a DataFrame). See the
    module docstring for the rules."""
    import pandas as pd

    if not isinstance(log, pd.DataFrame):
        import pm4py
        log = pm4py.convert_to_dataframe(log)
    perms = Permissions.coerce(permissions)
    roles_ok = perms.allowed("role")
    res_ok = perms.allowed("resource")
    roles_no = perms.denied("role")
    res_no = perms.denied("resource")
    checked_acts = set(perms.activities())

    has_role = role_attr in log.columns
    has_res = resource_attr in log.columns
    act = _activities(log[activity_key])
    role = _names(log, role_attr if has_role else None)
    res = _names(log, resource_attr if has_res else None)

    def judge(a, r, p):
        if a not in checked_acts:
            return UNCHECKED
        if r is not None and r in roles_ok.get(a, ()):
            return PERMITTED
        if p is not None and p in res_ok.get(a, ()):
            return PERMITTED
        if r is None:
            return UNDETERMINED
        return VIOLATION

    status = [judge(a, r, p) for a, r, p in zip(act, role, res)]
    listed = sum(1 for s_, a, r, p in zip(status, act, role, res)
                 if s_ == VIOLATION and (r in roles_no.get(a, ())
                                         or p in res_no.get(a, ())))
    cols = {"case": (log[case_key].astype(object).to_numpy()
                     if case_key in log.columns else [None] * len(log)),
            "activity": act.to_numpy(), "role": role.to_numpy(),
            "resource": res.to_numpy()}
    if timestamp_key in log.columns:
        cols["timestamp"] = log[timestamp_key].to_numpy()
    cols["status"] = status
    events = pd.DataFrame(cols, index=log.index)
    viol = events[events["status"] == VIOLATION]
    checked = events[events["status"] != UNCHECKED]

    def summary(frame, key, label):
        if frame.empty:
            return pd.DataFrame(columns=[label, "events", "violations",
                                         "undetermined", "share"])
        g = frame.assign(_v=frame["status"] == VIOLATION,
                         _u=frame["status"] == UNDETERMINED,
                         _k=["(none)" if v is None or v != v else v
                             for v in frame[key]])
        out = g.groupby("_k", sort=False).agg(
            events=("status", "size"), violations=("_v", "sum"),
            undetermined=("_u", "sum")).reset_index()
        out = out.rename(columns={"_k": label})
        out["events"] = out["events"].astype(int)
        out["violations"] = out["violations"].astype(int)
        out["undetermined"] = out["undetermined"].astype(int)
        out["share"] = out["violations"] / out["events"]
        return out.sort_values(["violations", "events", label],
                               ascending=[False, False, True],
                               kind="stable").reset_index(drop=True)

    by_activity = summary(checked, "activity", "activity")
    if not by_activity.empty:
        by_activity["permitted roles"] = by_activity["activity"].map(
            lambda a: ", ".join(sorted(roles_ok.get(a, ()))))
        by_activity["permitted resources"] = by_activity["activity"].map(
            lambda a: ", ".join(sorted(res_ok.get(a, ()))))
    by_role = summary(checked, "role", "role")
    by_resource = summary(checked, "resource", "resource")
    if viol.empty:
        by_case = pd.DataFrame(columns=["case", "events", "violations",
                                        "activities"])
    else:
        per_case_events = events.groupby("case", sort=False).size()
        by_case = viol.groupby("case", sort=False).agg(
            violations=("status", "size"),
            activities=("activity",
                        lambda s: ", ".join(dict.fromkeys(map(str, s))))
        ).reset_index()
        by_case.insert(1, "events",
                       by_case["case"].map(per_case_events).astype(int))
        by_case = by_case.sort_values(["violations", "case"],
                                      ascending=[False, True],
                                      kind="stable").reset_index(drop=True)

    present = set(act.dropna())
    counts = {
        "events": int(len(events)),
        "checked": int(len(checked)),
        "permitted": int((events["status"] == PERMITTED).sum()),
        "violations": int(len(viol)),
        "exceptions": int(listed),
        "undetermined": int((events["status"] == UNDETERMINED).sum()),
        "unchecked": int((events["status"] == UNCHECKED).sum()),
        "cases": int(events["case"].nunique()),
        "cases_with_violation": int(viol["case"].nunique()),
    }
    notes = []
    if not has_role:
        notes.append(f"The log has no role column ({role_attr!r}): only "
                     "the resource permissions are used, and an event "
                     "whose resource has none is undetermined.")
    if not has_res and res_ok:
        notes.append(f"The log has no resource column ({resource_attr!r}): "
                     "the resource permissions are not used.")
    return AuthorisationResult(
        events=events, violations=viol.reset_index(drop=True),
        by_activity=by_activity, by_role=by_role, by_resource=by_resource,
        by_case=by_case, counts=counts,
        unchecked_activities=sorted(present - checked_acts),
        unknown_activities=[a for a in perms.activities()
                            if a not in present],
        has_role_column=has_role, has_resource_column=has_res, notes=notes)


def suggest_permissions(log, threshold: float = DEFAULT_THRESHOLD,
                        role_attr: str = "org:role",
                        activity_key: str = "concept:name",
                        kind: str = "role",
                        resource_attr: str = "org:resource") -> Permissions:
    """A permissions table read from the log: for each activity, a row for
    **every** role (``kind="role"``, the default) or resource
    (``kind="resource"``) that performs it, most frequent first, ticked
    *permitted* when it performs at least ``threshold`` (a share, 0.05 =
    5 %) of the activity's events and unticked below. The unticked rows
    are the exceptions the check then reports as violations: a log does
    not pass its own suggestion unless no one is below the threshold. The
    share is of all the activity's events, those without a value included.
    Raises ``ValueError`` when the log lacks the column."""
    import pandas as pd

    if not isinstance(log, pd.DataFrame):
        import pm4py
        log = pm4py.convert_to_dataframe(log)
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")
    threshold = float(threshold)
    if not 0.0 <= threshold <= 1.0:
        raise ValueError(f"threshold is a share between 0 and 1, not "
                         f"{threshold!r}")
    col = role_attr if kind == "role" else resource_attr
    if col not in log.columns:
        raise ValueError(f"the log has no {kind} column {col!r}")
    rows = [(a, kind, w, share >= threshold - 1e-9)
            for a, w, _n, share in performer_shares(
                log, col, activity_key=activity_key)]
    return Permissions(rows=rows)


def performer_shares(log, column: str, activity_key: str = "concept:name"):
    """``[(activity, name, events, share)]``: for each activity (most
    frequent first), each value of ``column`` that performs it (most
    frequent first), with the share of the activity's events it performs
    (of all of them, those without a value included). Names as
    :func:`~pm4py_ucm.util.names.name_key` spells them; activities as
    written. What :func:`suggest_permissions` reads, and what the
    Authorisation window shows beside each row."""
    import pandas as pd
    if column not in log.columns:
        return []
    act = _activities(log[activity_key])
    who = _names(log, column)
    totals = act.value_counts(sort=False)
    first = {a: i for i, a in enumerate(pd.unique(act.dropna()))}
    order = sorted(totals.index, key=lambda a: (-int(totals[a]), first[a]))
    pairs = pd.DataFrame({"a": act, "w": who}).dropna()
    counts = pairs.groupby(["a", "w"], sort=False).size()
    out = []
    for a in order:
        n = int(totals[a])
        try:
            sub = counts.loc[a].sort_values(ascending=False, kind="stable")
        except KeyError:
            continue
        for w, c in sub.items():
            if c > 0:
                out.append((a, w, int(c), c / n))
    return out


__all__ = ["Permissions", "AuthorisationResult", "check_authorisation",
           "suggest_permissions", "performer_shares", "activity_label",
           "KINDS", "CSV_FIELDS", "DEFAULT_THRESHOLD",
           "PERMITTED", "VIOLATION", "UNDETERMINED", "UNCHECKED"]
