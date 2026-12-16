"""When a case starts, and how long it lasts — defined once.

**Case duration is earliest start to latest completion.** On an interval
log (one carrying a start-timestamp column) a case starts at the earliest
moment any of its events started, so the first activity's own duration is
part of the case. On a single-timestamp log an event starts when it
completes, and the definition reduces to first event to last event.

An event whose start timestamp is missing, does not parse, or lies after
its own completion counts from its completion: a broken start must neither
stretch a case nor drop it.

Three callers share this definition and must keep agreeing:

* the family statistics (:mod:`pm4py_ucm.algo.discovery.families.stats`)
  and the partition advisor
  (:mod:`pm4py_ucm.algo.discovery.families.advisor`), through
  :func:`case_durations`;
* the dashboards' fact table
  (:func:`pm4py_ucm.algo.dashboards.contract.build_fact_table`), which
  applies the same rule to the integer epoch seconds it stores, because the
  case start is also the origin of its delta encoding. Its ``duration``
  metric can therefore differ from :func:`case_durations` by the rounding of
  two timestamps to the second, and by nothing else.

``tests/test_metric_validation.py`` holds the three to one another.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from .names import name_key

__all__ = ["case_durations", "case_bounds", "filter_time_window", "TIME_MODES",
           "endpoint_activities"]


def case_durations(
    log_df,
    case_id_col: str = "case:concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: Optional[str] = "start_timestamp",
    *,
    case=None,
    calendar=None,
):
    """Per-case duration in **seconds**: earliest start to latest
    completion (see the module docstring). With ``calendar`` (a
    :class:`BusinessCalendar`), only its working seconds count.

    Returns a ``pandas.Series`` indexed by case id, in order of first
    appearance. A case none of whose completion timestamps parse has
    ``NaN``.

    ``start_timestamp_col`` may be ``None`` or absent from ``log_df``: the
    log is then a single-timestamp one. ``case`` overrides the grouping key
    (a Series aligned with ``log_df``), for a caller that normalises case
    ids.
    """
    first, last = case_bounds(log_df, case_id_col, timestamp_col,
                              start_timestamp_col, case=case)
    # An empty calendar ("" or {}, as a project or the app can hold one)
    # means the wall clock, as calendar_from says; it used to raise here.
    cal = calendar_from(calendar) if calendar is not None else None
    if cal is not None:
        import pandas as pd
        return pd.Series(cal.clock(last) - cal.clock(first), index=last.index)
    return (last - first).dt.total_seconds()


def case_bounds(
    log_df,
    case_id_col: str = "case:concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: Optional[str] = "start_timestamp",
    *,
    case=None,
):
    """Per-case ``(start, end)`` as two UTC ``pandas.Series`` indexed by case
    id: the earliest start and the latest completion (see the module
    docstring), the two ends :func:`case_durations` subtracts."""
    import pandas as pd

    end = pd.to_datetime(log_df[timestamp_col], utc=True, errors="coerce")
    begin = end
    if start_timestamp_col and start_timestamp_col in log_df.columns:
        start = pd.to_datetime(
            log_df[start_timestamp_col], utc=True, errors="coerce")
        # NaT fails the comparison, so a missing start falls back as well.
        begin = start.where(start <= end, end)
    key = log_df[case_id_col] if case is None else case
    return (begin.groupby(key, sort=False).min(),
            end.groupby(key, sort=False).max())


#: The ways a case can count as "in" a time window, by the identifier a
#: filter spec stores. The first two and the last are pm4py's own modes of
#: ``filter_time_range``; the started / completed ones select on a case's
#: start or end as :func:`case_bounds` defines them.
TIME_MODES = (
    "traces_contained",      # starts and ends inside
    "traces_intersecting",   # any overlap
    "case_started",          # first event inside, may end after
    "case_completed",        # last event inside, may start before (the
                             # last RECORDED event: not proof it finished)
    "events",                # trim: keep only the events inside
)


def filter_time_window(log_df, time_from, time_to,
                       mode: str = "traces_intersecting", *,
                       case_id_col: str = "case:concept:name",
                       timestamp_col: str = "time:timestamp",
                       start_timestamp_col: Optional[str] = "start_timestamp"):
    """Keep the part of ``log_df`` inside ``[time_from, time_to]``.

    ``time_from`` / ``time_to`` are ``"%Y-%m-%d %H:%M:%S"`` strings (read as
    UTC) or ``None`` for the log's own first / last timestamp. ``mode`` is
    one of :data:`TIME_MODES`.
    """
    import pandas as pd
    import pm4py

    if mode not in TIME_MODES:
        raise ValueError(f"unknown time-window mode {mode!r}; "
                         f"expected one of {', '.join(TIME_MODES)}")
    ts = pd.to_datetime(log_df[timestamp_col], utc=True, errors="coerce")
    lo = time_from or ts.min().strftime("%Y-%m-%d %H:%M:%S")
    hi = time_to or ts.max().strftime("%Y-%m-%d %H:%M:%S")
    if mode in ("traces_contained", "traces_intersecting", "events"):
        return pm4py.filter_time_range(log_df, lo, hi, mode=mode,
                                       timestamp_key=timestamp_col,
                                       case_id_key=case_id_col)
    lo_t, hi_t = pd.Timestamp(lo, tz="UTC"), pd.Timestamp(hi, tz="UTC")
    first, last = case_bounds(log_df, case_id_col, timestamp_col,
                              start_timestamp_col)
    pick = first if mode == "case_started" else last
    keep = pick.index[(pick >= lo_t) & (pick <= hi_t)]
    return log_df[log_df[case_id_col].isin(set(keep))]


def endpoint_activities(
    log_df,
    last: bool = False,
    case_id_col: str = "case:concept:name",
    activity_col: str = "concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: Optional[str] = "start_timestamp",
):
    """How many cases start (``last`` False) or end (``last`` True) with
    each activity: a ``pandas.Series`` of case counts, most frequent first.

    A case starts with the activity (or activities, on a tie) at its
    earliest start and ends with the one(s) at its latest completion — the
    rule of :func:`case_bounds`, and of the ƒ ``starts_with`` /
    ``ends_with`` functions. A case whose first instant is shared by two
    activities counts for both, so the counts can sum to more than the
    number of cases.
    """
    at = log_df[_endpoint_mask(log_df, last, case_id_col, timestamp_col,
                               start_timestamp_col).to_numpy()]
    return (at.drop_duplicates([case_id_col, activity_col])[activity_col]
            .value_counts())


def _endpoint_mask(log_df, last, case_id_col="case:concept:name",
                   timestamp_col="time:timestamp",
                   start_timestamp_col="start_timestamp"):
    """Boolean Series: the events at their case's earliest start
    (``last`` False) or latest completion (``last`` True), ties included."""
    import pandas as pd

    end = pd.to_datetime(log_df[timestamp_col], utc=True, errors="coerce")
    when = end
    if not last and start_timestamp_col and start_timestamp_col in log_df.columns:
        start = pd.to_datetime(
            log_df[start_timestamp_col], utc=True, errors="coerce")
        when = start.where(start <= end, end)
    edge = when.groupby(log_df[case_id_col]).transform(
        "max" if last else "min")
    return when == edge


# ---------------------------------------------------------------------------
# The business calendar (issue #175, stage 2). Working ranges per weekday,
# holidays and a time zone; every duration the package measures can be
# counted on it (the "working" clock) instead of around the clock. Stage
# 1's ``WorkingHours`` (one window on chosen weekdays) is its simplest case.
#
# The arithmetic is a single primitive, :meth:`BusinessCalendar.clock`:
# the working seconds from a fixed origin to each instant. Every duration
# is a difference of two instants, so the difference of their ``clock``
# values is that duration in working time, sign included. (A caller that
# measures a wait sets an overlap to 0 itself, and reads what overlaps
# from the instants, not from these values: two instants in a closed
# period have the same clock value.)
# ---------------------------------------------------------------------------

_DAY_S = 86400
#: Weekday names, Monday first (``datetime.weekday()`` order).
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
#: The calendar's origin, a Monday: clocks count from its midnight.
_ORIGIN = "1970-01-05T00:00:00"

#: Presets, as Apromore offers them: name -> (days, ranges).
CALENDAR_PRESETS = {
    "Mon–Fri 09:00–17:00": ((0, 1, 2, 3, 4), (("09:00", "17:00"),)),
    "Mon–Fri 09:00–12:00, 13:00–17:00": (
        (0, 1, 2, 3, 4), (("09:00", "12:00"), ("13:00", "17:00"))),
    "Mon–Fri 24 h": ((0, 1, 2, 3, 4), (("00:00", "24:00"),)),
    "Every day 24 h": ((0, 1, 2, 3, 4, 5, 6), (("00:00", "24:00"),)),
}


def _clock_seconds(text) -> int:
    """``"09:00"`` / ``"17:30"`` / ``"24:00"`` → seconds since midnight."""
    s = str(text).strip()
    parts = s.split(":")
    if not 1 <= len(parts) <= 2:
        raise ValueError(f"not a time of day: {text!r} (use HH:MM)")
    try:
        h = int(parts[0])
        m = int(parts[1]) if len(parts) == 2 else 0
    except ValueError:
        raise ValueError(f"not a time of day: {text!r} (use HH:MM)") from None
    if not (0 <= h <= 24 and 0 <= m < 60) or (h == 24 and m):
        raise ValueError(f"not a time of day: {text!r} (use HH:MM)")
    return h * 3600 + m * 60


def _hhmm(sec: int) -> str:
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}"


def parse_ranges(text) -> Tuple[Tuple[str, str], ...]:
    """``"9-12, 13:00-17:30"`` → ``(("09:00", "12:00"), ("13:00",
    "17:30"))``; empty text is no working time. Raises ``ValueError`` on a
    range that ends before it starts or overlaps the previous one."""
    out = []
    for part in str(text or "").replace(";", ",").split(","):
        part = part.strip().replace("–", "-")
        if not part:
            continue
        if "-" not in part:
            raise ValueError(f"not a range: {part!r} (use 09:00-17:00)")
        a, b = (x.strip() for x in part.split("-", 1))
        out.append((_hhmm(_clock_seconds(a)), _hhmm(_clock_seconds(b))))
    return _checked_ranges(out)


def _checked_ranges(ranges) -> Tuple[Tuple[str, str], ...]:
    secs = sorted((_clock_seconds(a), _clock_seconds(b)) for a, b in ranges)
    prev_end = -1
    for a, b in secs:
        if b <= a:
            raise ValueError(f"the range {_hhmm(a)}–{_hhmm(b)} must end after "
                             f"it starts (overnight shifts are two ranges)")
        if a < prev_end:
            raise ValueError(f"the range starting {_hhmm(a)} overlaps the "
                             f"one before it")
        prev_end = b
    return tuple((_hhmm(a), _hhmm(b)) for a, b in secs)


def format_ranges(ranges) -> str:
    """The inverse of :func:`parse_ranges`: ``"09:00-12:00, 13:00-17:00"``."""
    return ", ".join(f"{a}-{b}" for a, b in ranges)


def format_week(week) -> str:
    """A week as one line, ``"Mon–Fri 09:00–12:00, 13:00–17:00; Sat
    09:00–12:00"``: weekdays with the same ranges grouped, a run of days
    shown as a range. :func:`parse_week` reads it back."""
    groups: List[Tuple[List[int], Tuple]] = []
    for d, rs in sorted(dict(week).items()):
        if not rs:
            continue
        same = next((g for g in groups if g[1] == tuple(rs)), None)
        if same:
            same[0].append(d)
        else:
            groups.append(([d], tuple(rs)))
    parts = []
    for days, rs in groups:
        if days == list(range(7)):
            ds = "Every day"
        elif len(days) > 2 and days == list(range(days[0], days[-1] + 1)):
            ds = f"{WEEKDAYS[days[0]]}–{WEEKDAYS[days[-1]]}"
        else:
            ds = ", ".join(WEEKDAYS[i] for i in days)
        parts.append(ds + " " + ", ".join(f"{a}–{b}" for a, b in rs))
    return "; ".join(parts)


def _weekday(token: str) -> int:
    t = token.strip()[:3].lower()
    for i, name in enumerate(WEEKDAYS):
        if name.lower() == t:
            return i
    raise ValueError(f"not a weekday: {token.strip()!r} (use Mon … Sun)")


def parse_week(text) -> Dict[int, Tuple[Tuple[str, str], ...]]:
    """A week from one line: groups separated by ``;``, each a set of days
    (``Mon–Fri``, ``Mon, Wed``, ``Sat``, ``Every day``) then its ranges
    (``07:00-15:00, 16:00-20:00``). ``24/7`` is every day, all day. Raises
    ``ValueError`` on a day or range it cannot read, or a day given
    overlapping ranges."""
    raw = str(text or "").strip()
    if raw.replace(" ", "").lower() in ("24/7", "24x7"):
        return {d: (("00:00", "24:00"),) for d in range(7)}
    week: Dict[int, List[Tuple[str, str]]] = {}
    for part in raw.split(";"):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(.*?)(\d.*)$", part)
        if not m or not m.group(1).strip(" ,"):
            raise ValueError(f"{part!r}: name the days first, as in "
                             f"Mon–Fri 09:00-17:00")
        days_text, ranges_text = m.group(1).strip(" ,"), m.group(2)
        days: List[int] = []
        if days_text.lower() in ("every day", "daily", "all days"):
            days = list(range(7))
        else:
            for tok in days_text.split(","):
                tok = tok.strip().replace("–", "-")
                if not tok:
                    continue
                if "-" in tok:
                    a, b = (_weekday(x) for x in tok.split("-", 1))
                    days += (list(range(a, b + 1)) if a <= b else
                             list(range(a, 7)) + list(range(0, b + 1)))
                else:
                    days.append(_weekday(tok))
        ranges = parse_ranges(ranges_text)
        for d in days:
            week.setdefault(d, []).extend(ranges)
    out = {}
    for d, rs in sorted(week.items()):
        try:
            out[d] = _checked_ranges(rs)
        except ValueError as exc:
            raise ValueError(f"{WEEKDAYS[d]}: {exc}") from None
    return out


class BusinessCalendar:
    """When work happens: working ranges per weekday, holidays, a time zone.

    ``week`` maps a weekday (0 = Monday … 6 = Sunday) to its ranges,
    ``(("09:00", "12:00"), ("13:00", "17:00"))``; a weekday that is absent
    or has none is not worked. ``holidays`` are ``(first, last, name)``
    triples of ``YYYY-MM-DD`` dates, inclusive: no work on those days.
    Times are read on the log's clock: a time-zone-aware timestamp is first
    converted to ``timezone`` when one is given (an IANA name such as
    ``"Australia/Sydney"``), else to UTC; a naive one is taken as it is.
    """

    def __init__(self, week=None, holidays=(), timezone: Optional[str] = None,
                 *, shifts=None, assign=(), role_column: str = "org:role",
                 resource_column: str = "org:resource",
                 process_holidays: bool = True):
        if week is None:
            days, ranges = CALENDAR_PRESETS["Mon–Fri 09:00–17:00"]
            week = {d: ranges for d in days}
        w: Dict[int, Tuple[Tuple[str, str], ...]] = {}
        for d, ranges in dict(week).items():
            d = int(d)
            if not 0 <= d <= 6:
                raise ValueError("weekdays are 0 (Monday) … 6 (Sunday)")
            rs = (parse_ranges(ranges) if isinstance(ranges, str)
                  else _checked_ranges(ranges))
            if rs:
                w[d] = rs
        if not w:
            raise ValueError("the calendar needs at least one working range")
        self.week = dict(sorted(w.items()))
        hs = []
        for h in holidays or ():
            h = list(h) if not isinstance(h, str) else [h]
            first = _iso_day(h[0])
            last = _iso_day(h[1]) if len(h) > 1 and h[1] else first
            if last < first:
                raise ValueError(f"the holiday {first}…{last} ends before it "
                                 f"starts")
            name = str(h[2]).strip() if len(h) > 2 and h[2] else ""
            hs.append((first, last, name))
        self.holidays = tuple(sorted(hs))
        self.timezone = timezone or None
        self._prepared = None
        # False: the process runs through the holidays (a hospital); they
        # still give the day off to the people whose calendars keep them.
        self.process_holidays = bool(process_holidays)
        # Calendars per role and resource (#175): named weekly patterns,
        # and who follows which. An event's OWN time (its service time,
        # the hours a cost model charges) is counted on its performer's
        # calendar -- the resource's, else its role's, else this one; every
        # other duration stays on this calendar, the process's.
        sh: Dict[str, Tuple[Dict[int, Tuple], bool]] = {}
        for name, spec in dict(shifts or {}).items():
            name = str(name).strip()
            if not name:
                raise ValueError("a calendar for roles and resources needs "
                                 "a name")
            if isinstance(spec, str):
                spec = {"week": spec}
            spec = dict(spec or {})
            wk = spec.get("week")
            if isinstance(wk, str):
                try:
                    wk = parse_week(wk)
                except ValueError as exc:
                    raise ValueError(f"{name}: {exc}") from None
            else:
                wk = {int(d): (parse_ranges(r) if isinstance(r, str) else
                               _checked_ranges([tuple(x) for x in r]))
                      for d, r in dict(wk or {}).items()}
            if any(not 0 <= d <= 6 for d in wk):
                raise ValueError("weekdays are 0 (Monday) … 6 (Sunday)")
            wk = {d: r for d, r in sorted(wk.items()) if r}
            if not wk:
                raise ValueError(f"the calendar {name!r} needs at least one "
                                 f"working range")
            sh[name] = (wk, bool(spec.get("holidays", True)))
        self.shifts = dict(sorted(sh.items()))
        seen: Dict[Tuple[str, str], str] = {}
        for row in assign or ():
            kind, who, cal = (str(x if x is not None else "").strip()
                              for x in (list(row) + ["", "", ""])[:3])
            if kind not in ("role", "resource"):
                raise ValueError(f"assign a calendar to a role or a "
                                 f"resource, not {kind!r}")
            if not cal or not who:
                continue
            if cal not in self.shifts:
                raise ValueError(f"the {kind} {who!r} follows an unknown "
                                 f"calendar {cal!r}")
            if seen.get((kind, who), cal) != cal:
                raise ValueError(f"the {kind} {who!r} follows two calendars")
            seen[(kind, who)] = cal
        self.assign = tuple(sorted((k, w, c) for (k, w), c in seen.items()))
        self.role_column = role_column or "org:role"
        self.resource_column = resource_column or "org:resource"
        self._shift_cals: Dict[str, "BusinessCalendar"] = {}

    # -- plain data ---------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"week": {str(d): [list(r) for r in rs]
                        for d, rs in self.week.items()},
               "holidays": [list(h) for h in self.holidays],
               "timezone": self.timezone}
        # Only a calendar that has them carries the per-performer keys, so
        # stage 2's dicts (and the caches keyed on them) stay as they were.
        if self.shifts or self.assign:
            out["shifts"] = {
                n: {"week": {str(d): [list(r) for r in rs]
                             for d, rs in wk.items()},
                    "holidays": obs}
                for n, (wk, obs) in self.shifts.items()}
            out["assign"] = [list(a) for a in self.assign]
            out["role_column"] = self.role_column
            out["resource_column"] = self.resource_column
        if not self.process_holidays:
            out["process_holidays"] = False
        return out

    @classmethod
    def from_dict(cls, d) -> "BusinessCalendar":
        """From :meth:`to_dict`, or from stage 1's working-hours dict
        (``days`` / ``start`` / ``end``)."""
        d = dict(d or {})
        if "week" not in d:
            return WorkingHours(d.get("days", (0, 1, 2, 3, 4)),
                                d.get("start", "09:00"), d.get("end", "17:00"),
                                d.get("timezone"))
        return BusinessCalendar({int(k): [tuple(r) for r in v]
                    for k, v in (d.get("week") or {}).items()},
                   [tuple(h) for h in d.get("holidays") or ()],
                   d.get("timezone"),
                   shifts=d.get("shifts") or None,
                   assign=[tuple(a) for a in d.get("assign") or ()],
                   role_column=d.get("role_column") or "org:role",
                   resource_column=d.get("resource_column")
                   or "org:resource",
                   process_holidays=d.get("process_holidays", True)
                   is not False)

    @classmethod
    def preset(cls, name: str, **kw) -> "BusinessCalendar":
        days, ranges = CALENDAR_PRESETS[name]
        return cls({d: ranges for d in days}, **kw)

    def __eq__(self, other):
        return (isinstance(other, BusinessCalendar)
                and self.to_dict() == other.to_dict())

    def __repr__(self):
        return f"{type(self).__name__}({self.describe()})"

    def describe(self) -> str:
        """``"Mon–Fri 09:00–12:00, 13:00–17:00 · 3 holidays (Europe/Paris)"``:
        weekdays with the same ranges are grouped, a run of days shown as a
        range."""
        text = format_week(self.week)
        if self.holidays:
            n = len(self.holidays)
            text += f" · {n} holiday{'s' if n != 1 else ''}"
            if not self.process_holidays:
                text += " (the process runs through them)"
        if self.timezone:
            text += f" ({self.timezone})"
        if self.shifts:
            n = len(self.shifts)
            roles = sum(1 for k, _w, _c in self.assign if k == "role")
            res = len(self.assign) - roles
            who = [f"{x} {w}{'s' if x != 1 else ''}"
                   for x, w in ((roles, "role"), (res, "resource")) if x]
            text += (f" · {n} calendar{'s' if n != 1 else ''} for "
                     f"{' and '.join(who) if who else 'nobody yet'}")
        return text

    # -- calendars per role and resource ------------------------------------
    def shift_calendar(self, name: str) -> "BusinessCalendar":
        """The named calendar as a calendar of its own: its week, this
        calendar's time zone, and its holidays unless it works on them."""
        if name not in self._shift_cals:
            wk, observes = self.shifts[name]
            self._shift_cals[name] = BusinessCalendar(
                wk, self.holidays if observes else (), self.timezone)
        return self._shift_cals[name]

    def calendar_names(self, frame):
        """The calendar each event of ``frame`` follows, by position: its
        resource's, else its role's, else ``""`` (this one)."""
        import numpy as np
        n = len(frame)
        out = np.full(n, "", dtype=object)
        if not self.assign:
            return out
        for kind, col in (("role", self.role_column),
                          ("resource", self.resource_column)):
            table = {w: c for k, w, c in self.assign if k == kind}
            if not table or col not in getattr(frame, "columns", ()):
                continue
            # pd.isna, not ``v == v``: a nullable column holds pd.NA,
            # whose comparison is NA itself and cannot be a bool.
            missing = frame[col].isna().to_numpy()
            vals = frame[col].astype(object).to_numpy()
            got = np.array(["" if gone else table.get(name_key(v) or "", "")
                            for v, gone in zip(vals, missing)], dtype=object)
            # Resource last: it wins over the role.
            out = np.where(got != "", got, out)
        return out

    def event_seconds(self, start, end, frame=None):
        """``end − start`` in working seconds for each event, signed, each
        on its performer's calendar (:meth:`calendar_names`; this calendar
        without ``frame`` or assignments): a float array by position, NaN
        where either instant is missing."""
        import numpy as np
        import pandas as pd
        s = (start if isinstance(start, pd.Series)
             else pd.Series(list(start))).reset_index(drop=True)
        e = (end if isinstance(end, pd.Series)
             else pd.Series(list(end))).reset_index(drop=True)
        out = np.asarray(self.clock(e) - self.clock(s), dtype="float64")
        if frame is None or not self.assign:
            return out
        names = self.calendar_names(frame)
        for name in sorted(set(names) - {""}):
            m = names == name
            cal = self.shift_calendar(name)
            out[m] = cal.clock(e[m]) - cal.clock(s[m])
        return out

    # -- holidays as CSV (first,last,name) ----------------------------------
    def holidays_csv(self) -> str:
        """The holidays as CSV text: ``first,last,name``, one row each."""
        return holidays_to_csv(self.holidays)

    def weekly_hours(self) -> float:
        return sum(_clock_seconds(b) - _clock_seconds(a)
                   for rs in self.week.values() for a, b in rs) / 3600

    # -- arithmetic ---------------------------------------------------------
    def _prepare(self):
        """Per-weekday tables and the holiday corrections, once."""
        import numpy as np
        if self._prepared is not None:
            return self._prepared
        day_work = np.zeros(7)
        ranges = []
        for d in range(7):
            rs = [(_clock_seconds(a), _clock_seconds(b))
                  for a, b in self.week.get(d, ())]
            ranges.append(rs)
            day_work[d] = sum(b - a for a, b in rs)
        before = np.concatenate([[0.0], np.cumsum(day_work)])[:7]
        week_total = float(day_work.sum())
        origin = np.datetime64(_ORIGIN, "D")
        hdays = set()
        for first, last, _name in (self.holidays if self.process_holidays
                                   else ()):
            a = np.datetime64(first, "D")
            b = np.datetime64(last, "D")
            for k in range(int((b - a).astype(int)) + 1):
                hdays.add(int((a + k - origin).astype(int)))
        # Only holidays that fall on worked weekdays take work away.
        hd = np.array(sorted(h for h in hdays if day_work[h % 7] > 0),
                      dtype="int64")
        hwork = day_work[hd % 7] if len(hd) else np.zeros(0)
        hcum = np.concatenate([[0.0], np.cumsum(hwork)])
        self._prepared = (ranges, day_work, before, week_total, hd, hcum)
        return self._prepared

    def clock(self, ts):
        """Working seconds from the calendar's origin (a Monday, 1970-01-05)
        to each instant of ``ts`` (a datetime Series, array or list):
        a float array, ``NaN`` where an instant is missing. The difference
        of two instants' clocks is the working time between them.

        The clock counts **elapsed** seconds spent inside working time. An
        aware instant is placed on the calendar's local wall clock, and at
        each daylight-saving change of the time zone the wall-clock working
        time that did not elapse is taken back out: the hour skipped in
        spring is not worked, the hour repeated in autumn is worked twice.
        So an always-open calendar measures exactly ``end − start`` in every
        zone, and no interval comes out negative. Naive timestamps are
        already wall-clock readings and are taken as they are."""
        import pandas as pd

        t = pd.to_datetime(pd.Series(ts) if not isinstance(ts, pd.Series)
                           else ts, errors="coerce")
        shift = None
        if getattr(t.dt, "tz", None) is not None:
            zone = self.timezone or "UTC"
            utc = t.dt.tz_convert("UTC").dt.tz_localize(None) \
                .to_numpy(dtype="datetime64[ns]")
            t = t.dt.tz_convert(zone).dt.tz_localize(None)
            shift = self._dst_shift(utc, zone)
        out = self._wall_clock(t.to_numpy(dtype="datetime64[ns]"))
        return out if shift is None else out - shift

    def _dst_shift(self, utc_ns, zone):
        """Per instant, the wall-clock working time gained (spring) or lost
        (autumn) at the time zone's offset changes up to that instant: what
        :meth:`clock` subtracts to count elapsed time (``None`` when the
        span crosses no change)."""
        import numpy as np

        ok = ~np.isnat(utc_ns)
        if not ok.any():
            return None
        # Counted from a FIXED instant, never from the first instant of this
        # call: worked_seconds evaluates start and end in separate calls, and
        # a baseline that moved with the batch gave them different origins
        # (two open hours at New Year read one when March was closed).
        anchor = np.datetime64(_DST_ANCHOR, "ns")
        lo = min(utc_ns[ok].min(), anchor)
        hi = max(utc_ns[ok].max(), anchor)
        changes = _offset_changes(zone, lo, hi)
        if not changes:
            return None
        at = np.array([c[0] for c in changes], dtype="datetime64[ns]")
        jump = (self._wall_clock(np.array([c[2] for c in changes],
                                          dtype="datetime64[ns]"))
                - self._wall_clock(np.array([c[1] for c in changes],
                                            dtype="datetime64[ns]")))
        cum = np.concatenate([[0.0], np.cumsum(jump)])
        base = cum[np.searchsorted(at, anchor, side="right")]
        k = np.searchsorted(at, np.where(ok, utc_ns, anchor), side="right")
        return np.where(ok, cum[k] - base, 0.0)

    def _wall_clock(self, ns):
        """:meth:`clock` on naive wall-clock instants (``datetime64[ns]``)."""
        import numpy as np

        missing = np.isnat(ns)
        # Seconds with their fraction: truncating each instant to a whole
        # second first made 10:00:00.900 to 10:00:01.100 one second long.
        sec = (ns - np.datetime64(_ORIGIN, "ns")).astype("int64") / 1e9
        day = np.floor(sec / _DAY_S)
        into = sec - day * _DAY_S
        weekday = np.mod(day, 7).astype("int64")
        weeks = np.floor(day / 7)
        ranges, day_work, before, week_total, hd, hcum = self._prepare()
        within = np.zeros(len(sec))
        for d in range(7):
            if not ranges[d]:
                continue
            m = weekday == d
            if not m.any():
                continue
            part = np.zeros(int(m.sum()))
            for a, b in ranges[d]:
                part += np.clip(into[m] - a, 0, b - a)
            within[m] = part
        out = weeks * week_total + before[weekday] + within
        if len(hd):
            dayi = np.where(missing, 0, day).astype("int64")
            k = np.searchsorted(hd, dayi, side="left")
            out = out - hcum[k]
            on_holiday = (k < len(hd)) & (hd[np.minimum(k, len(hd) - 1)]
                                          == dayi)
            out = np.where(on_holiday, out - within, out)
        out[missing] = np.nan
        return out

    def worked_seconds(self, start, end):
        """Working seconds between each ``start`` and ``end`` (two datetime
        Series of one length, or scalars): ``NaN`` where either is missing;
        ``0`` where ``end`` precedes ``start``."""
        import numpy as np
        import pandas as pd

        scalar = not hasattr(start, "__len__") or isinstance(start, str)
        s = (pd.Series([start]) if scalar else
             start if isinstance(start, pd.Series) else pd.Series(list(start)))
        e = (pd.Series([end]) if scalar else
             end if isinstance(end, pd.Series) else pd.Series(list(end)))
        out = self.clock(e.reset_index(drop=True)) \
            - self.clock(s.reset_index(drop=True))
        out = np.where(np.isnan(out), np.nan, np.maximum(out, 0.0))
        return float(out[0]) if scalar else out


_OFFSET_CHANGES: Dict[Tuple[str, int], list] = {}
#: The instant the daylight-saving corrections are counted from (any fixed
#: instant would do; one near the logs keeps the years to scan few).
_DST_ANCHOR = "2000-01-01T00:00:00"


def _offset_changes(zone: str, lo, hi) -> list:
    """The UTC-offset changes of ``zone`` between two UTC instants
    (``datetime64``), as ``(instant, wall before, wall after)`` triples of
    naive ``datetime64[ns]``: at ``instant`` the local wall clock jumps from
    ``wall before`` to ``wall after`` (forward in spring, back in autumn).
    Found by sampling each day and bisecting to the second; cached per
    zone and year."""
    import numpy as np
    import pandas as pd

    if str(zone).upper() in ("UTC", "Z", "GMT", "ETC/UTC"):
        return []
    y0 = int(str(np.datetime64(lo, "Y")))
    y1 = int(str(np.datetime64(hi, "Y")))
    out: list = []
    for year in range(max(y0, 1900), min(y1, 2200) + 1):
        key = (str(zone), year)
        if key not in _OFFSET_CHANGES:
            _OFFSET_CHANGES[key] = _offset_changes_in(zone, year, np, pd)
        out.extend(_OFFSET_CHANGES[key])
    return out


def _offset_changes_in(zone, year, np, pd) -> list:
    days = pd.date_range(f"{year}-01-01", f"{year + 1}-01-01", freq="D",
                         tz="UTC")
    local = days.tz_convert(zone)
    off = (local.tz_localize(None) - days.tz_localize(None)).total_seconds()
    off = np.asarray(off, dtype="float64")

    def offset(sec):
        t = pd.Timestamp(int(sec), unit="s", tz="UTC").tz_convert(zone)
        return t.utcoffset().total_seconds()

    found = []
    for i in np.nonzero(off[1:] != off[:-1])[0]:
        a = int(days[i].timestamp())
        b = int(days[i + 1].timestamp())
        while b - a > 1:              # offset(a) is the old one, b the new
            mid = (a + b) // 2
            if offset(mid) == off[i]:
                a = mid
            else:
                b = mid
        at = np.datetime64(b, "s").astype("datetime64[ns]")
        found.append((at,
                      at + np.timedelta64(int(off[i]), "s"),
                      at + np.timedelta64(int(off[i + 1]), "s")))
    return found


def holidays_to_csv(holidays) -> str:
    """``first,last,name`` CSV text from ``(first, last, name)`` triples."""
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["first", "last", "name"])
    for h in holidays or ():
        h = list(h) + [None, None]
        first = _iso_day(h[0])
        last = _iso_day(h[1]) if h[1] else first
        w.writerow([first, "" if last == first else last, h[2] or ""])
    return buf.getvalue()


def holidays_from_csv(source) -> List[Tuple[str, str, str]]:
    """Holidays from CSV text or bytes: a ``first`` (or ``date``) column,
    optional ``last`` and ``name``; header names matched without case.
    Raises ``ValueError`` naming the line of the first bad row."""
    import csv
    import io
    if isinstance(source, bytes):
        source = source.decode("utf-8-sig")
    source = str(source).lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(source))
    alias = {"date": "first", "from": "first", "start": "first",
             "to": "last", "end": "last", "holiday": "name"}
    header = {h: alias.get(str(h).strip().lower(), str(h).strip().lower())
              for h in reader.fieldnames or ()}
    if "first" not in header.values():
        raise ValueError("the CSV needs a 'first' (or 'date') column")
    out = []
    for i, raw in enumerate(reader, start=2):
        rec = {header[k]: (v or "").strip() for k, v in raw.items()
               if k in header}
        if not any(rec.values()):
            continue
        try:
            first = _iso_day(rec.get("first"))
            last = _iso_day(rec["last"]) if rec.get("last") else first
        except ValueError as exc:
            raise ValueError(f"line {i}: {exc}") from None
        if last < first:
            raise ValueError(f"line {i}: the holiday ends before it starts")
        out.append((first, last, rec.get("name", "")))
    return out


#: The columns of the CSV that carries calendars per role and resource.
SHIFT_CSV_COLUMNS = ("kind", "name", "calendar", "working_time", "holidays")


def shifts_to_csv(calendar) -> str:
    """The calendars for roles and resources of ``calendar`` (a
    :class:`BusinessCalendar` or its dict) as CSV text: one ``calendar``
    row per named calendar (its ``working_time`` as one line,
    :func:`format_week`, and ``holidays`` ``yes``/``no``: whether its
    people are off on the holidays), then one ``role`` or ``resource``
    row per assignment, naming the ``calendar`` it follows."""
    import csv
    import io
    cal = calendar_from(calendar)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(SHIFT_CSV_COLUMNS)
    if cal is not None:
        for name, (wk, observes) in cal.shifts.items():
            w.writerow(["calendar", name, "", format_week(wk),
                        "yes" if observes else "no"])
        for kind, who, c in cal.assign:
            w.writerow([kind, who, c, "", ""])
    return buf.getvalue()


def shifts_from_csv(source) -> Tuple[Dict[str, Dict[str, Any]],
                                     List[Tuple[str, str, str]]]:
    """``(shifts, assign)`` from the CSV :func:`shifts_to_csv` writes, as
    :class:`BusinessCalendar` takes them; header names matched without
    case. Raises ``ValueError`` naming the line of the first bad row, or
    an assignment to a calendar the file does not define."""
    import csv
    import io
    if isinstance(source, bytes):
        source = source.decode("utf-8-sig")
    source = str(source).lstrip("﻿")
    reader = csv.DictReader(io.StringIO(source))
    header = {h: str(h).strip().lower().replace(" ", "_")
              for h in reader.fieldnames or ()}
    if not {"kind", "name"} <= set(header.values()):
        raise ValueError("the CSV needs 'kind' and 'name' columns")
    shifts: Dict[str, Dict[str, Any]] = {}
    assign: List[Tuple[str, str, str]] = []
    for i, raw in enumerate(reader, start=2):
        rec = {header[k]: (v or "").strip() for k, v in raw.items()
               if k in header}
        if not any(rec.values()):
            continue
        kind = rec.get("kind", "").lower()
        name = rec.get("name", "")
        if not name:
            raise ValueError(f"line {i}: the row needs a name")
        if kind == "calendar":
            try:
                wk = parse_week(rec.get("working_time", ""))
            except ValueError as exc:
                raise ValueError(f"line {i}: {exc}") from None
            if not wk:
                raise ValueError(f"line {i}: the calendar {name!r} needs "
                                 f"a working time")
            off = rec.get("holidays", "").lower()
            shifts[name] = {"week": wk,
                            "holidays": off not in ("no", "n", "false", "0")}
        elif kind in ("role", "resource"):
            assign.append((kind, name, rec.get("calendar", "")))
        else:
            raise ValueError(f"line {i}: kind is calendar, role or "
                             f"resource, not {rec.get('kind')!r}")
    for kind, who, c in assign:
        if c and c not in shifts:
            raise ValueError(f"the {kind} {who!r} follows {c!r}, which "
                             f"the file does not define")
    return shifts, assign


# ---------------------------------------------------------------------------
# Public holidays per country and region, from the ``holidays`` package:
# computed for the years a log spans, then kept as ordinary dates (a saved
# calendar never changes when the package updates).
# ---------------------------------------------------------------------------

def holiday_countries() -> List[Tuple[str, str]]:
    """``[(code, name)]`` of the countries the ``holidays`` package knows,
    by name (``("CA", "Canada")``)."""
    import re

    import holidays
    out = []
    for cls_name, code, *_ in holidays.registry.COUNTRIES.values():
        name = re.sub(r"(?<!^)(?=[A-Z])", " ", cls_name)
        out.append((code, name))
    return sorted(out, key=lambda cn: cn[1])


def holiday_regions(country: str) -> List[Tuple[str, str]]:
    """``[(code, name)]`` of a country's subdivisions (states, provinces),
    in the package's order; ``[]`` for a country without any."""
    import holidays
    cal = holidays.country_holidays(country)
    names = {}
    try:
        names = {k: v[0] for k, v in cal.get_subdivision_aliases().items()
                 if v}
    except Exception:
        pass
    return [(code, names.get(code, code)) for code in cal.subdivisions]


def log_years(log_df, timestamp_col: str = "time:timestamp",
              start_timestamp_col: str = "start_timestamp") -> Tuple[int, int]:
    """The first and last calendar years a log's events fall in."""
    import pandas as pd
    cols = [c for c in (start_timestamp_col, timestamp_col)
            if c in log_df.columns]
    if not cols:
        raise ValueError("the log has no timestamps")
    ts = pd.concat([pd.to_datetime(log_df[c], errors="coerce", utc=True)
                    for c in cols]).dropna()
    if ts.empty:
        raise ValueError("the log has no timestamps")
    return int(ts.min().year), int(ts.max().year)


def public_holidays(country: str, region: Optional[str] = None, *,
                    years=None) -> List[Tuple[str, str, str]]:
    """The public holidays of ``country`` (an ISO code such as ``"CA"``)
    and, optionally, one of its regions (``"ON"``), for ``years`` (an int,
    a ``(first, last)`` pair, or an iterable of years), as
    ``(first, last, name)`` holiday rows: one per day, observed days
    included, names joined when two fall on one day."""
    import holidays
    if isinstance(years, int):
        ys = [years]
    elif isinstance(years, tuple) and len(years) == 2:
        ys = list(range(int(years[0]), int(years[1]) + 1))
    else:
        ys = sorted({int(y) for y in years or ()})
    if not ys:
        raise ValueError("name the years to compute holidays for")
    cal = holidays.country_holidays(country, subdiv=region or None, years=ys)
    return [(d.isoformat(), d.isoformat(), str(name))
            for d, name in sorted(cal.items())]


def merge_holidays(existing, added) -> List[Tuple[str, str, str]]:
    """``existing`` plus the ``added`` holidays whose days it does not
    cover yet, sorted: adding a country's holidays twice changes
    nothing, and a closure typed by hand is kept as it is."""
    import pandas as pd
    rows = [tuple(h) for h in existing or ()]
    covered: Set[str] = set()
    for h in rows:
        first = _iso_day(h[0])
        last = _iso_day(h[1]) if len(h) > 1 and h[1] else first
        covered.update(d.strftime("%Y-%m-%d")
                       for d in pd.date_range(first, last))
    for h in added or ():
        if _iso_day(h[0]) not in covered:
            rows.append(tuple(h))
            covered.add(_iso_day(h[0]))
    return sorted(rows, key=lambda h: (_iso_day(h[0]), str(h[2] if len(h) > 2 else "")))


def _iso_day(v) -> str:
    import pandas as pd
    t = pd.to_datetime(str(v).strip(), errors="coerce")
    if pd.isna(t):
        raise ValueError(f"not a date: {v!r} (use YYYY-MM-DD)")
    return t.strftime("%Y-%m-%d")


class WorkingHours(BusinessCalendar):
    """One working window a day on chosen weekdays — the cost model's
    simple preset of stage 1 (Monday to Friday, 09:00–17:00 by default).
    A :class:`BusinessCalendar` without holidays."""

    def __init__(self, days=(0, 1, 2, 3, 4), start: str = "09:00",
                 end: str = "17:00", timezone: Optional[str] = None):
        ds = sorted({int(d) for d in days})
        if not ds or any(d < 0 or d > 6 for d in ds):
            raise ValueError("working days must be a non-empty subset of "
                             "0 (Monday) … 6 (Sunday)")
        a, b = _clock_seconds(start), _clock_seconds(end)
        if b <= a:
            raise ValueError(f"the working day must end after it starts "
                             f"({start}–{end}); an overnight shift is two "
                             f"ranges of a business calendar")
        super().__init__({d: ((_hhmm(a), _hhmm(b)),) for d in ds}, (),
                         timezone)
        self.days = tuple(ds)
        self.start, self.end = _hhmm(a), _hhmm(b)


def clock_seconds(ts, calendar: Optional[BusinessCalendar] = None):
    """Seconds on a clock for each instant of ``ts``: epoch seconds (the
    wall clock) without ``calendar``, its working seconds with one. Any
    duration is the difference of two instants' clock seconds."""
    import numpy as np
    import pandas as pd

    if calendar is not None:
        return calendar.clock(ts)
    t = pd.to_datetime(pd.Series(ts) if not isinstance(ts, pd.Series) else ts,
                       errors="coerce", utc=True)
    ns = t.dt.tz_localize(None).to_numpy(dtype="datetime64[ns]")
    out = ns.astype("int64").astype("float64") / 1e9
    out[np.isnat(ns)] = np.nan
    return out


def seconds_between(start, end, calendar: Optional[BusinessCalendar] = None):
    """``end − start`` in seconds, signed, on the wall clock or the
    calendar's: a float array aligned with the two Series (NaN where
    either is missing)."""
    return (clock_seconds(end, calendar) - clock_seconds(start, calendar))


def event_seconds(start, end, calendar: Optional[BusinessCalendar] = None,
                  frame=None):
    """An event's own time, ``end − start`` in seconds, signed: around the
    clock without ``calendar``, else in working time on each event's own
    calendar -- its resource's or role's when ``frame`` (the events, by
    position) names them, else the calendar's
    (:meth:`BusinessCalendar.event_seconds`). Service times and the hours
    a cost model charges are counted so; waiting and case durations are
    not (:func:`seconds_between`, on the process calendar)."""
    import numpy as np
    import pandas as pd
    if calendar is not None:
        return calendar.event_seconds(start, end, frame)
    s = start if isinstance(start, pd.Series) else pd.Series(list(start))
    e = end if isinstance(end, pd.Series) else pd.Series(list(end))
    return np.asarray(clock_seconds(e.reset_index(drop=True))
                      - clock_seconds(s.reset_index(drop=True)),
                      dtype="float64")


def worked_seconds(start, end, working_hours: Optional[BusinessCalendar] = None,
                   frame=None):
    """Seconds between ``start`` and ``end``: wall-clock (24/7) without a
    calendar, else only those inside its working time -- each event's own
    calendar when ``frame`` names its performers (:func:`event_seconds`);
    never negative.

    The one place durations meet a calendar (issue #175): the cost model's
    hours go through here."""
    import numpy as np
    import pandas as pd

    if (working_hours is not None and frame is not None
            and getattr(working_hours, "assign", None)):
        out = working_hours.event_seconds(pd.Series(start), pd.Series(end),
                                          frame)
        return np.where(np.isnan(out), np.nan, np.maximum(out, 0.0))
    if working_hours is not None:
        return working_hours.worked_seconds(start, end)
    s = pd.to_datetime(pd.Series(start), errors="coerce").reset_index(drop=True)
    e = pd.to_datetime(pd.Series(end), errors="coerce").reset_index(drop=True)
    d = (e - s).dt.total_seconds().to_numpy(dtype="float64")
    return np.where(np.isnan(d), np.nan, np.maximum(d, 0.0))


def calendar_from(value) -> Optional[BusinessCalendar]:
    """A calendar from what a caller passes: ``None``, a
    :class:`BusinessCalendar`, or its dict (or JSON string)."""
    if value is None or value == "" or value == {}:
        return None
    if isinstance(value, BusinessCalendar):
        return value
    if isinstance(value, str):
        import json
        value = json.loads(value)
    return BusinessCalendar.from_dict(value)


__all__ += ["BusinessCalendar", "WorkingHours", "CALENDAR_PRESETS",
            "worked_seconds", "clock_seconds", "seconds_between",
            "calendar_from", "parse_ranges", "format_ranges", "WEEKDAYS",
            "holidays_to_csv", "holidays_from_csv", "holiday_countries",
            "holiday_regions", "public_holidays", "merge_holidays",
            "log_years", "event_seconds", "format_week", "parse_week",
            "shifts_to_csv", "shifts_from_csv"]
