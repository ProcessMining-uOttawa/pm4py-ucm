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

#: The table's columns, as the window shows them.
COLUMNS = ("Activity", "Kind", "Name")

#: The threshold Suggest starts at, in per cent.
DEFAULT_THRESHOLD_PCT = 5.0


def rows_of(perms: Optional[Mapping[str, Any]]) -> List[list]:
    """The rows of a committed value (``[]`` for none)."""
    return [list(r)[:3] for r in (dict(perms or {}).get("rows") or ())]


def active(state: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """The committed permissions when they hold at least one row."""
    d = state.get(KEY)
    return dict(d) if d and rows_of(d) else None


def describe(perms: Optional[Mapping[str, Any]]) -> str:
    """One line: ``"9 permissions for 6 activities (2 by resource)"``."""
    rows = rows_of(perms)
    if not rows:
        return "No permissions"
    acts = len({r[0] for r in rows})
    by_res = sum(1 for r in rows if r[1] == "resource")
    out = (f"{len(rows)} permission{'s' if len(rows) != 1 else ''} for "
           f"{acts} activit{'ies' if acts != 1 else 'y'}")
    if by_res:
        out += f" ({by_res} by resource)"
    return out


def frame(perms: Optional[Mapping[str, Any]]):
    """The editable table: a row per permission."""
    import pandas as pd
    return pd.DataFrame([{"Activity": a, "Kind": k, "Name": n}
                         for a, k, n in rows_of(perms)],
                        columns=list(COLUMNS))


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


def from_frame(table) -> Dict[str, Any]:
    """The committed value the edited table describes. Rows left wholly
    blank are skipped; a row with a gap raises ``ValueError`` naming it
    (a kind left blank is a role)."""
    from pm4py_ucm.algo.authorisation import Permissions
    rows = []
    if table is not None:
        for i, rec in enumerate(table.to_dict("records"), start=1):
            vals = [rec.get(c) for c in COLUMNS]
            if all(_blank(v) for v in vals):
                continue
            a, k, n = vals
            if _blank(a) or _blank(n):
                raise ValueError(f"Row {i} needs an activity and a name.")
            rows.append((str(a).strip(), "role" if _blank(k)
                         else str(k).strip().lower(), n))
    try:
        return Permissions(rows=rows).to_dict()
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
    then those the permissions name that the log does not."""
    out = list(dict.fromkeys(inventory.get("activities") or ()))
    seen = set(out)
    for r in rows_of(perms):
        if r[0] not in seen:
            seen.add(r[0])
            out.append(r[0])
    return out


def inventory(log_df, rename_map=None, role_attr: str = "org:role",
              resource_attr: str = "org:resource") -> Dict[str, List[str]]:
    """The log's activities (after the rename), roles and resources, most
    frequent first, as table names (:func:`pm4py_ucm.util.names.name_key`)."""
    from pm4py_ucm.util.names import name_key
    acts = log_df["concept:name"]
    if rename_map:
        rm = dict(rename_map)
        acts = acts.map(lambda a: rm.get(a, a))
    out = {"activities": [str(a) for a in acts.value_counts().index]}
    for key, col in (("roles", role_attr), ("resources", resource_attr)):
        if col in log_df.columns:
            names = [name_key(v) for v in log_df[col].to_numpy(dtype=object)]
            import pandas as pd
            s = pd.Series([n for n in names if n is not None], dtype=object)
            out[key] = [str(v) for v in s.value_counts().index]
        else:
            out[key] = []
    return out


def suggested(log_df, threshold_pct: float, rename_map=None,
              kind: str = "role") -> Dict[str, Any]:
    """The permissions :func:`~pm4py_ucm.algo.authorisation.\
suggest_permissions` reads from the log (activities as renamed) at
    ``threshold_pct`` per cent."""
    from pm4py_ucm.algo.authorisation import suggest_permissions
    df = log_df
    if rename_map:
        rm = dict(rename_map)
        df = log_df.assign(**{"concept:name": log_df["concept:name"].map(
            lambda a: rm.get(a, a))})
    return suggest_permissions(df, float(threshold_pct) / 100.0,
                               kind=kind).to_dict()


def merged(base: Optional[Mapping[str, Any]],
           extra: Mapping[str, Any]) -> Dict[str, Any]:
    """``base``'s rows, then ``extra``'s that it lacks (Suggest adding to
    what is entered, rather than replacing it)."""
    from pm4py_ucm.algo.authorisation import Permissions
    return Permissions(rows=[tuple(r) for r in rows_of(base)]
                       + [tuple(r) for r in rows_of(extra)]).to_dict()


def for_log(perms: Optional[Mapping[str, Any]], mapping) -> Optional[Dict]:
    """The permissions as the (filtered) log names people: translated to
    the pseudonyms when the privacy step is on (``mapping`` not None)."""
    if not perms or mapping is None:
        return dict(perms) if perms else None
    from pm4py_ucm.util.privacy import translate_permissions
    return translate_permissions(dict(perms), mapping)


def as_json(perms: Optional[Mapping[str, Any]]) -> str:
    """A stable text of the permissions, for a cache key."""
    return json.dumps({"rows": rows_of(perms)}, sort_keys=True)
