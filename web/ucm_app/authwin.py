"""The *Authorisation…* window's pure helpers (issue #349).

Streamlit-free, so tests import it without the app: the committed
permissions (a plain dict in ``cfg_permissions``,
:meth:`pm4py_ucm.algo.authorisation.Permissions.to_dict`), the window's
editable table and back, a one-line description, and the permissions as
the check reads them behind the privacy step.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Optional, Sequence

#: The committed permissions (a dict, or None): the registry's
#: ``permissions``.
KEY = "cfg_permissions"

#: The window's name in draft keys (``windows.draft_key``).
WINDOW = "auth"

#: The table's columns, as the window shows them. *Permitted* is the
#: row's own box; *Share* (read-only) the share of the activity's events
#: that role or resource performs in the log, to help decide.
COLUMNS = ("Activity", "Kind", "Name", "Permitted", "Share")

#: The columns the window reads back (Share is the log's, not the table's).
EDITED = COLUMNS[:4]

#: The threshold Suggest starts at, in per cent.
DEFAULT_THRESHOLD_PCT = 5.0


def _perms(perms):
    from pm4py_ucm.algo.authorisation import Permissions
    return Permissions.coerce(dict(perms) if perms else None)


def rows_of(perms: Optional[Mapping[str, Any]]) -> List[list]:
    """The rows of a committed value, ``[activity, kind, name,
    permitted]`` (``[]`` for none; a row of three is permitted)."""
    return [list(r) for r in _perms(perms).rows]


def checked_of(perms: Optional[Mapping[str, Any]]) -> List[str]:
    """The activities a committed value checks (with or without rows)."""
    return _perms(perms).activities()


def active(state: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """The committed permissions when they check at least one activity."""
    d = state.get(KEY)
    if not d:
        return None
    try:
        return dict(d) if checked_of(d) else None
    except (TypeError, ValueError):
        # A malformed value (a hand-edited project): the tab's check says
        # what is wrong rather than the view failing.
        return dict(d)


def _n(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def describe(perms: Optional[Mapping[str, Any]]) -> str:
    """One line: ``"9 permissions for 6 activities (2 by resource); 3
    rows not permitted"``."""
    try:
        p = _perms(perms)
    except (TypeError, ValueError) as exc:
        return f"Permissions that could not be read ({exc})"
    acts = p.activities()
    if not acts:
        return "No permissions"
    grants = p.grants()
    out = (f"{_n(len(grants), 'permission', 'permissions')} for "
           f"{_n(len(acts), 'activity', 'activities')}")
    by_res = sum(1 for g in grants if g[1] == "resource")
    if by_res:
        out += f" ({by_res} by resource)"
    denied = len(p.exceptions())
    if denied:
        out += f"; {_n(denied, 'row', 'rows')} not permitted"
    bare = [a for a in acts if a not in {g[0] for g in grants}]
    if bare:
        out += (f"; {_n(len(bare), 'activity', 'activities')} with no one "
                "permitted")
    return out


def frame(perms: Optional[Mapping[str, Any]], shares=None):
    """The editable table: a row per permission, ticked or not, and a row
    with no kind and no name for an activity checked without one.
    ``shares`` (``{(activity, kind, name): share}``, the inventory's)
    fills the read-only *Share* column."""
    import pandas as pd
    p = _perms(perms)
    shares = shares or {}
    recs = []
    by_act: dict = {}
    for r in p.rows:                  # one pass, rows kept in their order
        by_act.setdefault(r[0], []).append(r)
    for act in p.activities():
        for a, k, n, ok in by_act.get(act, ()):
            recs.append({"Activity": a, "Kind": k, "Name": n,
                         "Permitted": bool(ok),
                         "Share": shares.get((a, k, n))})
        if act not in by_act:
            recs.append({"Activity": act, "Kind": None, "Name": None,
                         "Permitted": False, "Share": None})
    out = pd.DataFrame(recs, columns=list(COLUMNS))
    out["Permitted"] = out["Permitted"].astype(bool)
    out["Share"] = pd.to_numeric(out["Share"], errors="coerce")
    return out


def _blank(v) -> bool:
    if v is None:
        return True
    try:
        import pandas as pd
        if pd.isna(v):
            return True
    except (TypeError, ValueError):
        pass
    return not str(v).strip()


def from_frame(table, left_out: int = 0) -> Dict[str, Any]:
    """The committed value the edited table describes: every activity it
    holds is checked, ticked or not. Rows left wholly blank are skipped; a
    row with an activity and neither a kind nor a name checks the activity
    with no one permitted; a row with a name and no activity, or a kind
    and no name, raises ``ValueError`` naming it (a kind left blank beside
    a name is a role; a *Permitted* box left blank is ticked). Activities
    are kept as written. ``left_out`` carries the committed value's count
    of rows a protected bundle left out."""
    from pm4py_ucm.algo.authorisation import Permissions
    rows, checked = [], []
    if table is not None:
        for i, rec in enumerate(table.to_dict("records"), start=1):
            a, k, n = (rec.get(c) for c in EDITED[:3])
            ok = rec.get("Permitted")
            if all(_blank(v) for v in (a, k, n)):
                continue
            if _blank(a):
                raise ValueError(f"Row {i} needs an activity.")
            if _blank(n):
                if _blank(k):
                    checked.append(a)   # checked, no one permitted
                    continue
                raise ValueError(f"Row {i} needs a name (or no kind, to "
                                 "check the activity with no one "
                                 "permitted).")
            rows.append((a, "role" if _blank(k) else str(k).strip().lower(),
                         n, True if _blank(ok) else bool(ok)))
            checked.append(a)
    try:
        return Permissions(rows=rows, checked=checked,
                           left_out=left_out).to_dict()
    except ValueError as exc:
        raise ValueError(f"A permission could not be read: {exc}") from None


def name_options(inventory: Mapping[str, Sequence[str]],
                 perms: Optional[Mapping[str, Any]]) -> List[str]:
    """What the Name column offers: the log's roles and resources, then
    names the permissions hold that the log does not."""
    out = list(dict.fromkeys(list(inventory.get("roles") or ())
                             + list(inventory.get("resources") or ())))
    seen = set(out)
    for r in rows_of(perms):
        if r[2] not in seen:
            seen.add(r[2])
            out.append(r[2])
    return out


def activity_options(inventory: Mapping[str, Sequence[str]],
                     perms: Optional[Mapping[str, Any]]) -> List[str]:
    """What the Activity column offers: the log's activities (as renamed),
    then those the permissions check that the log does not."""
    out = list(dict.fromkeys(inventory.get("activities") or ()))
    seen = set(out)
    for a in checked_of(perms):
        if a not in seen:
            seen.add(a)
            out.append(a)
    return out


def _renamed(log_df, rename_map):
    if not rename_map:
        return log_df
    rm = dict(rename_map)
    return log_df.assign(**{"concept:name": log_df["concept:name"].map(
        lambda a: rm.get(a, a))})


def inventory(log_df, rename_map=None, role_attr: str = "org:role",
              resource_attr: str = "org:resource") -> Dict[str, Any]:
    """The log's activities (after the rename, as written), roles and
    resources, most frequent first, as table names
    (:func:`pm4py_ucm.util.names.name_key`); and ``shares``: ``{(activity,
    kind, name): share}``, the share of the activity's events each role
    and resource performs."""
    import pandas as pd
    from pm4py_ucm.algo.authorisation import activity_label, performer_shares
    from pm4py_ucm.util.names import name_key
    df = _renamed(log_df, rename_map)
    acts = pd.Series([activity_label(v) for v in
                      df["concept:name"].to_numpy(dtype=object)],
                     dtype=object).dropna()
    out: Dict[str, Any] = {"activities": [str(a) for a in
                                          acts.value_counts().index]}
    shares: Dict[tuple, float] = {}
    for key, kind, col in (("roles", "role", role_attr),
                           ("resources", "resource", resource_attr)):
        if col in df.columns:
            names = [name_key(v) for v in df[col].to_numpy(dtype=object)]
            s = pd.Series([n for n in names if n is not None], dtype=object)
            out[key] = [str(v) for v in s.value_counts().index]
            for a, w, _n, share in performer_shares(df, col):
                shares[(a, kind, w)] = float(share)
        else:
            out[key] = []
    out["shares"] = shares
    return out


def suggested(log_df, threshold_pct: float, rename_map=None,
              kind: str = "role") -> Dict[str, Any]:
    """The permissions :func:`~pm4py_ucm.algo.authorisation.\
suggest_permissions` reads from the log (activities as renamed) at
    ``threshold_pct`` per cent: every observed pair, ticked at or above
    the threshold."""
    from pm4py_ucm.algo.authorisation import suggest_permissions
    return suggest_permissions(_renamed(log_df, rename_map),
                               float(threshold_pct) / 100.0,
                               kind=kind).to_dict()


def merged(base: Optional[Mapping[str, Any]],
           extra: Mapping[str, Any]) -> Dict[str, Any]:
    """``base``'s rows, then ``extra``'s that it lacks (Suggest adding to
    what is entered, rather than replacing it)."""
    from pm4py_ucm.algo.authorisation import Permissions
    b, e = _perms(base), _perms(extra)
    return Permissions(rows=b.rows + e.rows,
                       checked=b.activities() + e.activities()).to_dict()


def for_log(perms: Optional[Mapping[str, Any]], mapping) -> Optional[Dict]:
    """The permissions as the (filtered) log names people: translated to
    the pseudonyms when the privacy step is on (``mapping`` not None), a
    name a protected column does not hold matching no one
    (:func:`pm4py_ucm.util.privacy.translate_permissions`)."""
    if not perms or mapping is None:
        return dict(perms) if perms else None
    from pm4py_ucm.util.privacy import translate_permissions
    return translate_permissions(dict(perms), mapping)


def preview_counts(result) -> Dict[str, int]:
    """What the window's preview says of a check: its counts, with the
    ``exceptions`` (events of the unticked rows) and the number of
    ``unchecked_activities``."""
    out = dict(result.counts)
    out["unchecked_activities"] = len(result.unchecked_activities)
    return out


def preview_text(counts: Mapping[str, Any], notes: Sequence[str] = ()) -> str:
    """The window's preview, from :func:`preview_counts`: the violations
    (or that no event can be judged), how many of them the unticked rows
    name, the undetermined events and the activities not checked."""
    judged = counts["checked"] - counts["undetermined"]
    if not judged:
        msg = (f"On the whole log: no event can be judged "
               f"({counts['checked']:,} checked, all undetermined)")
    else:
        msg = (f"On the whole log: **{counts['violations']:,}** of "
               f"{counts['checked']:,} checked events violate a "
               f"permission, in {counts['cases_with_violation']:,} "
               f"of {counts['cases']:,} cases")
    if counts.get("exceptions"):
        msg += (f"; **{counts['exceptions']:,}** of them by the "
                "unticked rows (the exceptions the table lists)")
    if counts["undetermined"] and judged:
        msg += f"; {counts['undetermined']:,} undetermined"
    if counts["unchecked"]:
        na = counts.get("unchecked_activities", 0)
        msg += (f"; {counts['unchecked']:,} events of {na} "
                f"activit{'y' if na == 1 else 'ies'} not in the "
                "table, not checked")
    return msg + "." + "".join(" " + n for n in notes)


def as_json(perms: Optional[Mapping[str, Any]]) -> str:
    """A stable text of the permissions, for a cache key (a value that
    cannot be read goes as it is, for the check to say why)."""
    try:
        return json.dumps(_perms(perms).to_dict(), sort_keys=True)
    except (TypeError, ValueError):
        return json.dumps(dict(perms or {}), sort_keys=True, default=str)
