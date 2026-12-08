"""The *Cost model…* window's pure helpers (issue #175, stage 1).

Streamlit-free, so tests import it without the app: the committed model
(a plain dict in ``cfg_cost_model``, :meth:`CostModel.to_dict`), the cost
columns the consumers read with it, the filter-spec entry that makes it
part of every cache key, and the conversions between the model's rows and
the window's three editable tables (roles, resources, activities).
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

#: The committed model (a dict, or None) — the registry's ``cost_model``.
KEY = "cfg_cost_model"

#: The source choices, as the window labels them.
SOURCE_LABELS = {"log": "Log columns", "model": "Cost model",
                 "both": "Both, added"}

#: The hours choices: every hour, or the business calendar's working time
#: (#175 stage 2; stage 1 had a working-hours preset of its own, which
#: still reads as "calendar").
HOURS_LABELS = {"24/7": "Around the clock (24/7)",
                "calendar": "Working time (business calendar)"}


def hours_of(model: Optional[Mapping[str, Any]]) -> str:
    """"24/7" or "calendar" for a committed model: its ``hours``, or for a
    stage-1 model, whether it had working hours of its own."""
    m = dict(model or {})
    if m.get("hours") in HOURS_LABELS:
        return m["hours"]
    return "calendar" if m.get("working_hours") else "24/7"


def describe_calendar(calendar) -> str:
    """The business calendar in one line (``"Mon–Fri 09:00–17:00 · 2
    holidays"``)."""
    from pm4py_ucm.util.timing import calendar_from
    cal = calendar_from(calendar)
    return cal.describe() if cal is not None else "none"


def active(state: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """The committed model when it prices the events (source "model" or
    "both"), else ``None``."""
    d = state.get(KEY)
    if not d or dict(d).get("source") not in ("model", "both"):
        return None
    return dict(d)


def effective_columns(log_columns: Sequence[str],
                      model: Optional[Mapping[str, Any]]) -> Tuple[str, ...]:
    """The cost columns every consumer reads (see
    :func:`pm4py_ucm.algo.cost_model.effective_cost_columns`)."""
    from pm4py_ucm.algo.cost_model import MODEL_COST_COLUMN

    own = tuple(c for c in log_columns if c != MODEL_COST_COLUMN)
    if not model or model.get("source") not in ("model", "both"):
        return own
    if model["source"] == "model":
        return (MODEL_COST_COLUMN,)
    return own + (MODEL_COST_COLUMN,)


def priced(model: Mapping[str, Any], calendar=None) -> Dict[str, Any]:
    """The model as it prices events: on the business calendar
    (``hours`` "calendar") its ``working_hours`` is the calendar in force
    (``calendar``, else what the model carried), around the clock none."""
    m = dict(model)
    if hours_of(m) == "calendar":
        m["working_hours"] = (dict(calendar) if calendar
                              else m.get("working_hours"))
    else:
        m["working_hours"] = None
    return m


def in_spec(filter_spec: Tuple, model: Mapping[str, Any],
            calendar=None) -> Tuple:
    """``filter_spec`` with the model as its ``cost_model`` entry (a JSON
    string, so the spec stays hashable and its fingerprint stable), priced
    on ``calendar`` when its hours say so."""
    rest = tuple((k, v) for k, v in filter_spec if k != "cost_model")
    entry = ("cost_model", json.dumps(priced(model, calendar),
                                      sort_keys=True))
    return tuple(sorted(rest + (entry,)))


def describe(model: Optional[Mapping[str, Any]]) -> str:
    """One line for the rail and the Organisation view: what the model
    holds (``"9 role rates · 2 activity costs · Mon–Fri 09:00–17:00"``)."""
    if not model:
        return "No cost model"
    rows = [list(r) for r in model.get("rows") or ()]
    n = {k: sum(1 for r in rows if r[0] == k)
         for k in ("role", "resource", "activity")}
    parts = []
    default = next((r[2] for r in rows if r[0] == "default"
                    and r[2] is not None), None)
    if default is not None:
        parts.append(f"default {default:g}/h")
    for k, one, many in (("role", "role rate", "role rates"),
                         ("resource", "resource rate", "resource rates"),
                         ("activity", "activity entry", "activity entries")):
        if n[k]:
            parts.append(f"{n[k]} {one if n[k] == 1 else many}")
    parts.append("working time" if hours_of(model) == "calendar"
                 else "24/7")
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# The window's tables
# ---------------------------------------------------------------------------

def _undated(rows, kind) -> Dict[str, list]:
    return {r[1]: r for r in rows if r[0] == kind and not r[5]}


def performer_frame(kind: str, inventory: Sequence[Mapping[str, Any]],
                    rows: Sequence[Sequence[Any]]):
    """The editable table of one kind ("role" or "resource"): every value
    the log has (with its events, and a resource's usual role), its
    undated rate, then the dated rows (several per name)."""
    import pandas as pd

    rows = [list(r) for r in rows or ()]
    undated = _undated(rows, kind)
    out: List[Dict[str, Any]] = []
    seen = set()
    for item in inventory:
        if item["kind"] != kind:
            continue
        name = item["name"]
        seen.add(name)
        r = undated.get(name)
        out.append({"Name": name, "Rate /h": r[2] if r else None,
                    "From": None, "Role": item.get("role", ""),
                    "Events": int(item.get("events", 0))})
    for r in rows:
        if r[0] != kind or (not r[5] and r[1] in seen):
            continue
        out.append({"Name": r[1], "Rate /h": r[2],
                    "From": pd.Timestamp(r[5]).date() if r[5] else None,
                    "Role": "", "Events": 0})
    frame = pd.DataFrame(out, columns=["Name", "Rate /h", "From", "Role",
                                       "Events"])
    if kind == "role":
        frame = frame.drop(columns=["Role"])
    return frame


def activity_frame(inventory: Sequence[Mapping[str, Any]],
                   rows: Sequence[Sequence[Any]]):
    """The editable activity table: every activity (with its events and
    median measured hours), its fixed cost and working time."""
    import pandas as pd

    rows = [list(r) for r in rows or ()]
    undated = _undated(rows, "activity")
    out: List[Dict[str, Any]] = []
    seen = set()
    for item in inventory:
        name = item["name"]
        seen.add(name)
        r = undated.get(name)
        out.append({"Activity": name,
                    "Fixed cost": r[3] if r else None,
                    "Working time (h)": r[4] if r else None,
                    "From": None, "Events": int(item.get("events", 0)),
                    "Measured (h, median)": item.get("hours")})
    for r in rows:
        if r[0] != "activity" or (not r[5] and r[1] in seen):
            continue
        out.append({"Activity": r[1], "Fixed cost": r[3],
                    "Working time (h)": r[4],
                    "From": pd.Timestamp(r[5]).date() if r[5] else None,
                    "Events": 0, "Measured (h, median)": None})
    return pd.DataFrame(out, columns=["Activity", "Fixed cost",
                                      "Working time (h)", "From", "Events",
                                      "Measured (h, median)"])


def _blank(v) -> bool:
    if v is None:
        return True
    try:
        import pandas as pd
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def _date(v) -> Optional[str]:
    if _blank(v):
        return None
    import pandas as pd
    return pd.Timestamp(v).strftime("%Y-%m-%d")


def same_pricing(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Whether two cost models price the same way: the same rows, hours,
    source and columns (the currency and the calendar's copy aside)."""
    def key(m):
        return (sorted([list(r) for r in m.get("rows") or ()], key=repr),
                hours_of(dict(m)), m.get("source", "model"),
                m.get("role_column") or "org:role",
                m.get("resource_column") or "org:resource")
    return key(a) == key(b)


def dated_defaults(rows: Sequence[Sequence[Any]]) -> List[list]:
    """The default-rate rows with a start date. The window edits only the
    undated default (one number); these come from a rates CSV and are
    carried through unchanged, so opening the window and pressing Apply
    does not drop them."""
    return [list(r) for r in rows or () if r[0] == "default" and r[5]]


def dated_defaults_text(rows: Sequence[Sequence[Any]]) -> str:
    """``"also 50/h from 2026-01-01"`` for the dated defaults, or ``""``."""
    parts = [f"{float(r[2]):g}/h from {r[5]}"
             for r in sorted(dated_defaults(rows), key=lambda r: r[5])
             if r[2] is not None]
    return ("Also " + ", ".join(parts) + " (from a rates CSV; edit them "
            "there).") if parts else ""


def rows_from_frames(default_rate, roles, resources, activities,
                     keep: Sequence[Sequence[Any]] = ()) -> List[list]:
    """The model's rows from the window's tables: a row per rate / fixed
    cost / working time actually entered (blank cells fall back), then the
    rows in ``keep`` that the tables cannot show (:func:`dated_defaults`)."""
    rows: List[list] = []
    if not _blank(default_rate) and float(default_rate) > 0:
        rows.append(["default", "", float(default_rate), None, None, None])
    rows.extend(list(r) for r in keep or ())
    for kind, frame in (("role", roles), ("resource", resources)):
        if frame is None:
            continue
        for rec in frame.to_dict("records"):
            name = "" if _blank(rec.get("Name")) else str(rec["Name"]).strip()
            rate = rec.get("Rate /h")
            if not name or _blank(rate):
                continue
            rows.append([kind, name, float(rate), None, None,
                         _date(rec.get("From"))])
    if activities is not None:
        for rec in activities.to_dict("records"):
            name = ("" if _blank(rec.get("Activity"))
                    else str(rec["Activity"]).strip())
            fixed, hours = rec.get("Fixed cost"), rec.get("Working time (h)")
            if not name or (_blank(fixed) and _blank(hours)):
                continue
            rows.append(["activity", name, None,
                         None if _blank(fixed) else float(fixed),
                         None if _blank(hours) else float(hours),
                         _date(rec.get("From"))])
    return rows


def activity_inventory(log_df, rename_map=None) -> List[Dict[str, Any]]:
    """Every activity as the model shows it (after the rename), with its
    events and the median of its measured hours (end − start, 24/7), most
    frequent first."""
    import pandas as pd

    acts = log_df["concept:name"]
    if rename_map:
        rm = dict(rename_map)
        acts = acts.map(lambda a: rm.get(a, a))
    hours = None
    if "start_timestamp" in log_df.columns:
        s = pd.to_datetime(log_df["start_timestamp"], errors="coerce",
                           utc=True)
        e = pd.to_datetime(log_df["time:timestamp"], errors="coerce",
                           utc=True)
        hours = ((e - s).dt.total_seconds() / 3600).where(lambda h: h >= 0)
    med = hours.groupby(acts).median() if hours is not None else {}
    out = []
    for name, n in acts.value_counts().items():
        v = med.get(name) if hours is not None else None
        h = None if v is None or pd.isna(v) else round(float(v), 2)
        out.append({"name": str(name), "events": int(n), "hours": h})
    return out
