"""The *Business calendar…* window's pure helpers (issue #175, stage 2).

Streamlit-free, so tests import it without the app: the committed
calendar (a plain dict in ``cfg_calendar``,
:meth:`~pm4py_ucm.util.timing.BusinessCalendar.to_dict`), the clock the
app's durations are measured on (``cfg_clock``), and the conversions
between a calendar and the window's two tables (the week, the holidays).
"""
from __future__ import annotations

import json
from typing import Any, Dict, Mapping, Optional

#: The committed business calendar (a dict, or None) — registry
#: ``business_calendar``.
KEY = "cfg_calendar"
#: The clock every duration in the app is measured on — registry ``clock``.
CLOCK_KEY = "cfg_clock"
CLOCKS = {"wall": "Around the clock", "working": "Working time"}


def clock(state: Mapping[str, Any]) -> str:
    """``"working"`` only when a calendar is set and the switch says so."""
    if state.get(KEY) and state.get(CLOCK_KEY) == "working":
        return "working"
    return "wall"


def clock_json(state: Mapping[str, Any]) -> str:
    """The calendar as the cache-key string the mining functions take on
    the working clock; ``""`` on the wall clock."""
    if clock(state) != "working":
        return ""
    return json.dumps(dict(state[KEY]), sort_keys=True)


def week_frame(calendar: Optional[Mapping[str, Any]]):
    """The week as an editable table: one row per weekday, its working
    ranges as text (``"09:00-12:00, 13:00-17:00"``; blank = not worked)."""
    import pandas as pd

    from pm4py_ucm.util.timing import (BusinessCalendar, WEEKDAYS,
                                       calendar_from, format_ranges)
    cal = calendar_from(calendar) or BusinessCalendar()
    return pd.DataFrame({
        "Day": list(WEEKDAYS),
        "Working time": [format_ranges(cal.week.get(d, ()))
                         for d in range(7)]})


def holiday_frame(calendar: Optional[Mapping[str, Any]]):
    """The holidays as an editable table (From, To, Name)."""
    import pandas as pd

    from pm4py_ucm.util.timing import calendar_from
    cal = calendar_from(calendar)
    rows = [{"From": pd.Timestamp(a).date(),
             "To": None if b == a else pd.Timestamp(b).date(),
             "Name": n} for a, b, n in (cal.holidays if cal else ())]
    return pd.DataFrame(rows, columns=["From", "To", "Name"])


def _blank(v) -> bool:
    if v is None:
        return True
    try:
        import pandas as pd
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def has_assignments(state: Mapping[str, Any]) -> bool:
    """Whether the committed calendar gives a role or resource a calendar
    of its own."""
    return bool(dict(state.get(KEY) or {}).get("assign"))


#: The columns of the table of calendars for roles and resources.
SHIFT_COLUMNS = ["Name", "Working time", "Off on holidays"]


def shift_frame(calendar: Optional[Mapping[str, Any]]):
    """The calendars for roles and resources as an editable table: a
    name, the week as one line (``Mon–Fri 07:00–15:00``) and whether its
    people are off on the holidays."""
    import pandas as pd

    from pm4py_ucm.util.timing import calendar_from, format_week
    cal = calendar_from(calendar)
    rows = [{"Name": n, "Working time": format_week(wk),
             "Off on holidays": bool(obs)}
            for n, (wk, obs) in (cal.shifts.items() if cal else ())]
    return pd.DataFrame(rows, columns=SHIFT_COLUMNS).astype(
        {"Off on holidays": bool})


def assign_frame(kind: str, inventory, calendar: Optional[Mapping[str, Any]]):
    """Who follows which calendar, for one kind (``"role"`` or
    ``"resource"``): every value of the log (``inventory``, as
    :func:`pm4py_ucm.algo.cost_model.rate_table` lists them, with its
    events and a resource's usual role), then the assigned names the log
    lacks. ``Calendar`` blank = the process calendar."""
    import pandas as pd

    from pm4py_ucm.util.timing import calendar_from
    cal = calendar_from(calendar)
    given = {w: c for k, w, c in (cal.assign if cal else ()) if k == kind}
    rows = []
    for item in inventory or ():
        if item.get("kind") != kind:
            continue
        rows.append({"Name": item["name"], "Role": item.get("role", ""),
                     "Events": int(item.get("events", 0)),
                     "Calendar": given.pop(item["name"], None)})
    for name, c in given.items():
        rows.append({"Name": name, "Role": "", "Events": 0, "Calendar": c})
    frame = pd.DataFrame(rows, columns=["Name", "Role", "Events",
                                        "Calendar"])
    if kind == "role":
        frame = frame.drop(columns=["Role"])
    # The log column these names are read from, so that rebuilding the
    # calendar from the tables keeps it (calendar_from_frames).
    frame.attrs["column"] = assign_column(kind, calendar)
    return frame


def assign_column(kind: str, calendar: Optional[Mapping[str, Any]]) -> str:
    """The log column a calendar reads its ``kind`` names from
    (``org:role`` / ``org:resource`` unless the calendar names another)."""
    from pm4py_ucm.util.timing import calendar_from
    cal = calendar_from(calendar)
    if cal is None:
        return "org:role" if kind == "role" else "org:resource"
    return cal.role_column if kind == "role" else cal.resource_column


def shifts_from_frames(shifts, roles=None, resources=None):
    """``(shifts, assign)`` the three tables describe, as
    :class:`~pm4py_ucm.util.timing.BusinessCalendar` takes them (raises
    ``ValueError`` naming the calendar at fault)."""
    from pm4py_ucm.util.timing import parse_week
    out: Dict[str, Dict[str, Any]] = {}
    if shifts is not None:
        for i, rec in enumerate(shifts.to_dict("records"), start=1):
            name = "" if _blank(rec.get("Name")) else str(rec["Name"]).strip()
            text = ("" if _blank(rec.get("Working time"))
                    else str(rec["Working time"]))
            if not name and not text.strip():
                continue
            if not name:
                raise ValueError(f"calendar {i} needs a name")
            if name in out:
                raise ValueError(f"two calendars are named {name!r}")
            try:
                week = parse_week(text)
            except ValueError as exc:
                raise ValueError(f"{name}: {exc}") from None
            if not week:
                raise ValueError(f"{name}: give its working time, as in "
                                 f"Mon–Fri 07:00-15:00")
            off = rec.get("Off on holidays")
            out[name] = {"week": week,
                         "holidays": True if _blank(off) else bool(off)}
    assign = []
    for kind, frame in (("role", roles), ("resource", resources)):
        if frame is None:
            continue
        for rec in frame.to_dict("records"):
            c = rec.get("Calendar")
            if _blank(c) or not str(c).strip() or _blank(rec.get("Name")):
                continue
            if str(c) not in out:
                raise ValueError(f"the {kind} {rec['Name']} follows "
                                 f"{c!r}, which is no longer a calendar")
            assign.append((kind, str(rec["Name"]), str(c)))
    return out, assign


def shift_note(calendar: Optional[Mapping[str, Any]], weeks: int,
               case_jitter: int) -> str:
    """What shifting the dates does to working time, for the Privacy tab
    (``""`` when the dates do not move or the calendar has no holidays).

    The holidays move with the whole-log shift, so a holiday still closes
    the same days. A per-case shift moves each case further on its own,
    which one calendar cannot follow."""
    if not calendar or not dict(calendar).get("holidays") or not (
            weeks or case_jitter):
        return ""
    if case_jitter:
        return ("The business calendar's holidays move with the dates, but "
                "each case also moves by its own weeks: working-time "
                "measures are a close approximation, since the holidays no "
                "longer line up exactly with every case. Turn off the "
                "per-case shift for exact working time.")
    return ("The business calendar's holidays move with the dates, so "
            "working time is measured as before (apart from daylight-saving "
            "changes, which fall on other dates in the shifted year).")


def calendar_from_frames(week, holidays, timezone: str = "", shifts=None,
                         roles=None, resources=None,
                         process_holidays: bool = True,
                         role_column: Optional[str] = None,
                         resource_column: Optional[str] = None
                         ) -> Dict[str, Any]:
    """The calendar dict the tables describe (raises ``ValueError``
    naming the day, holiday or calendar at fault): the week, the holidays,
    and the calendars for roles and resources with who follows which.

    The log columns the assignments read (``role_column``,
    ``resource_column``) are kept: given, else carried by the assignment
    tables (:func:`assign_frame`), else the defaults. Rebuilding used to
    reset a calendar on ``employee_id`` to ``org:resource``, so its shifts
    no longer matched anybody."""
    import pandas as pd

    from pm4py_ucm.util.timing import (BusinessCalendar, WEEKDAYS,
                                       parse_ranges)
    w = {}
    for rec in week.to_dict("records"):
        day = str(rec.get("Day"))
        if day not in WEEKDAYS:
            continue
        text = "" if _blank(rec.get("Working time")) else str(
            rec["Working time"])
        try:
            w[WEEKDAYS.index(day)] = parse_ranges(text)
        except ValueError as exc:
            raise ValueError(f"{day}: {exc}") from None
    hs = []
    if holidays is not None:
        for i, rec in enumerate(holidays.to_dict("records"), start=1):
            first = rec.get("From")
            if _blank(first):
                if any(not _blank(rec.get(k)) for k in ("To", "Name")):
                    raise ValueError(f"holiday {i}: it needs a From date")
                continue
            last = rec.get("To")
            hs.append((pd.Timestamp(first).strftime("%Y-%m-%d"),
                       None if _blank(last)
                       else pd.Timestamp(last).strftime("%Y-%m-%d"),
                       "" if _blank(rec.get("Name")) else str(rec["Name"])))
    tz = (timezone or "").strip() or None
    if tz:
        import zoneinfo
        try:
            zoneinfo.ZoneInfo(tz)
        except Exception:
            raise ValueError(f"unknown time zone {tz!r}: use a name such "
                             f"as Europe/Paris") from None
    sh, assign = shifts_from_frames(shifts, roles, resources)

    def column(given, frame):
        if given:
            return given
        return dict(getattr(frame, "attrs", None) or {}).get("column")

    return BusinessCalendar(
        w, hs, tz, shifts=sh or None, assign=assign,
        process_holidays=process_holidays,
        role_column=column(role_column, roles),
        resource_column=column(resource_column, resources)).to_dict()
