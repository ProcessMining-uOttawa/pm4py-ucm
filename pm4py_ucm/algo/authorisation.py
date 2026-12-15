"""Authorisation check: who may do what, against who did it (issue #349).

The analyst states which **roles** (and, where needed, which individual
**resources**) may perform each activity. The check reads every event's
role and resource and flags the events performed by someone who was not
allowed to.

A permissions table has one row per permission::

    activity,kind,name
    Approve Claim,role,Claims Manager
    Approve Claim,resource,Claims Handler-000017
    Register Claim,role,Clerk

The rules (the maintainer's decisions on #349):

* An event is **permitted** when its role is permitted for its activity,
  or its resource is: a resource row *adds* a permission (a named person
  allowed beside the roles).
* An activity with no row at all is **not checked**: its events are
  counted as *unchecked*, never as violations.
* An event of a checked activity with no role (and whose resource has no
  row for the activity) is **undetermined**: counted on its own, not a
  violation. On a log without a role column every event is judged by its
  resource alone, and :attr:`AuthorisationResult.notes` says so.
* A resource seen with several roles is judged event by event, by the
  role recorded on *that* event.
* Otherwise the event is a **violation**.

Separation of duties (two activities of one case that must not be done by
the same person) is not part of this check.

Names are compared as :func:`pm4py_ucm.util.names.name_key` spells them
(``42``, ``42.0`` and ``"42"`` are one person; ``"001"`` and ``"1"`` two).
Activities are compared as written (after any rename the caller applied).
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from ..util.names import name_key, name_keys

#: The kinds of permission rows.
KINDS = ("role", "resource")

#: The columns of a permissions CSV, in order.
CSV_FIELDS = ("activity", "kind", "name")

#: The share of an activity's events a role must perform to be suggested
#: (:func:`suggest_permissions`): low enough to keep every role that does
#: the activity as a matter of course, high enough to leave out the odd
#: exception, which is what the check is there to show.
DEFAULT_THRESHOLD = 0.05

#: The status of an event.
PERMITTED, VIOLATION, UNDETERMINED, UNCHECKED = (
    "permitted", "violation", "undetermined", "unchecked")


def _row(activity, kind, name) -> Tuple[str, str, str]:
    a = "" if activity is None else str(activity).strip()
    k = str(kind or "").strip().lower()
    n = name_key(name) or ""
    if k not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")
    if not a:
        raise ValueError("a permission needs an activity")
    if not n:
        raise ValueError(f"{a!r}: a {k} permission needs a name")
    return (a, k, n)


@dataclass
class Permissions:
    """Who may perform each activity: rows ``(activity, kind, name)`` with
    ``kind`` "role" or "resource". Duplicates are dropped, order kept."""

    rows: List[Tuple[str, str, str]] = field(default_factory=list)

    def __post_init__(self):
        seen, out = set(), []
        for r in self.rows or ():
            t = _row(*list(r)[:3])
            if t not in seen:
                seen.add(t)
                out.append(t)
        self.rows = out

    # ---- conversions ----------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        """Plain data (what a project saves): ``{"rows": [[a, k, n], …]}``."""
        return {"rows": [list(r) for r in self.rows]}

    @classmethod
    def from_dict(cls, data: Optional[Mapping[str, Any]]) -> "Permissions":
        return cls(rows=[tuple(r) for r in (dict(data or {}).get("rows")
                                            or ())])

    @classmethod
    def coerce(cls, value) -> "Permissions":
        """A :class:`Permissions` from itself, its dict, a list of rows or
        a DataFrame with the CSV's columns."""
        if isinstance(value, Permissions):
            return value
        if value is None:
            return cls()
        if isinstance(value, Mapping):
            return cls.from_dict(value)
        if hasattr(value, "to_dict") and hasattr(value, "columns"):
            cols = {str(c).strip().lower(): c for c in value.columns}
            missing = [c for c in CSV_FIELDS if c not in cols]
            if missing:
                raise ValueError(f"the table needs columns {CSV_FIELDS}; "
                                 f"missing {missing}")
            return cls(rows=[(r[cols["activity"]], r[cols["kind"]],
                              r[cols["name"]])
                             for r in value.to_dict("records")])
        return cls(rows=[tuple(r) for r in value])

    def to_csv(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(CSV_FIELDS)
        w.writerows(self.rows)
        return buf.getvalue()

    @classmethod
    def from_csv(cls, source) -> "Permissions":
        """Rows from CSV text, bytes, a path or a file object, with the
        columns ``activity,kind,name`` (any case, any order). Raises
        ``ValueError`` naming the line of the first bad row."""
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
        missing = [c for c in CSV_FIELDS if c not in header.values()]
        if missing:
            raise ValueError(f"the CSV needs the columns activity, kind and "
                             f"name; missing {', '.join(missing)}")
        rows = []
        for i, raw in enumerate(reader, start=2):
            rec = {header[k]: v for k, v in raw.items() if k in header}
            if not any(str(v or "").strip() for v in rec.values()):
                continue
            try:
                rows.append(_row(rec.get("activity"), rec.get("kind"),
                                 rec.get("name")))
            except ValueError as exc:
                raise ValueError(f"line {i}: {exc}") from None
        return cls(rows=rows)

    # ---- queries --------------------------------------------------------
    def activities(self) -> List[str]:
        """The checked activities, in the table's order."""
        return list(dict.fromkeys(r[0] for r in self.rows))

    def allowed(self, kind: str) -> Dict[str, set]:
        """``{activity: {names}}`` for one kind."""
        out: Dict[str, set] = {}
        for a, k, n in self.rows:
            if k == kind:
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
    with a permission): per activity, per role, per resource, and per case
    (cases with at least one violation, most first)."""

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

    def to_text(self) -> str:
        c = self.counts
        parts = [f"{c['violations']:,} of {c['checked']:,} checked events "
                 f"violate a permission ({self.violation_share:.1%}), in "
                 f"{c['cases_with_violation']:,} of {c['cases']:,} cases"]
        if c["undetermined"]:
            parts.append(f"{c['undetermined']:,} undetermined (no role)")
        if c["unchecked"]:
            parts.append(f"{c['unchecked']:,} events of "
                         f"{len(self.unchecked_activities)} activities "
                         "without permissions not checked")
        return "; ".join(parts) + "." + "".join(" " + n for n in self.notes)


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
    checked_acts = set(perms.activities())

    has_role = role_attr in log.columns
    has_res = resource_attr in log.columns
    act = log[activity_key].astype(object).map(
        lambda v: None if v is None or v != v else str(v))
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
    """A permissions table read from the log: for each activity, the roles
    (``kind="role"``, the default) or resources (``kind="resource"``) that
    perform at least ``threshold`` (a share, 0.05 = 5 %) of its events.
    The share is of all the activity's events, those without a value
    included. Raises ``ValueError`` when the log lacks the column."""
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
    act = log[activity_key].astype(object).map(
        lambda v: None if v is None or v != v else str(v))
    who = _names(log, col)
    totals = act.value_counts()
    pairs = pd.DataFrame({"a": act, "w": who}).dropna()
    counts = pairs.groupby(["a", "w"], sort=False).size()
    rows = []
    for a in totals.index:                  # most frequent activity first
        n = int(totals[a])
        try:
            sub = counts.loc[a].sort_values(ascending=False, kind="stable")
        except KeyError:
            continue
        for w, c in sub.items():
            if c > 0 and c >= threshold * n - 1e-9:
                rows.append((a, kind, w))
    return Permissions(rows=rows)


__all__ = ["Permissions", "AuthorisationResult", "check_authorisation",
           "suggest_permissions", "KINDS", "CSV_FIELDS", "DEFAULT_THRESHOLD",
           "PERMITTED", "VIOLATION", "UNDETERMINED", "UNCHECKED"]
