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


def calendar_from_frames(week, holidays, timezone: str = "") -> Dict[str, Any]:
    """The calendar dict the two tables describe (raises ``ValueError``
    naming the day or holiday at fault)."""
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
    return BusinessCalendar(w, hs, tz).to_dict()
