"""One case that a change helps and one that it does not, before and after.

:func:`draw_change_picture` draws both on a time scale, for people who will not
read a table: each step of the case, where it was and where it would be, and
what holds the end where it is. The times are those of two real cases, counted
from their start; no case id and no date is written.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

from ..util.frames import CalendarLike, LogLike
from . import estimate as E
from .scenario_coverage import COLOR_A
from .scenario_picture import (
    ALERT, FAINT, INK, SOFT, _clip, _Page, format_duration)

BEFORE = "#a7afba"
#: Steps drawn for a case. A shorter case is preferred to a longer one.
MAX_ROWS = 24
_EPS = 1e-6
_ROW, _NAME, _WIDTH = 34.0, 250.0, 1080.0


@dataclass(frozen=True)
class ChangePictureCase:
    """What was drawn of one case."""

    before_s: float
    after_s: float
    saved_at_steps_s: float
    #: The step kept where it is, and what it waits for; empty if nothing.
    held: Tuple[str, str]
    #: Cases like it: with the same kind of outcome.
    of: int
    steps_not_drawn: int


@dataclass(frozen=True)
class ChangePicture:
    svg: str
    gains: Optional[ChangePictureCase]
    unchanged: Optional[ChangePictureCase]
    texts: List[str] = field(default_factory=list)


def _one(ready: Any, table: Any) -> Optional[str]:
    """The case nearest to the middle of these, a short one if there is."""
    if not len(table):
        return None
    size = table.index.map(lambda c: len(ready.cases[c].acts))
    short = table[size <= MAX_ROWS]
    table = short if len(short) else table
    far = (table["saved_s"].astype(float)
           - float(table["saved_s"].median())).abs()
    # Ties: the shortest, then the first by id, which is not shown.
    order = sorted(table.index, key=lambda c: (
        round(far[c], 3), len(ready.cases[c].acts), str(c)))
    return order[0]


def draw_change_picture(log_df: LogLike, changes: Sequence[E.Change], *,
                   says: Sequence[str],
                   dependencies: Optional[E.Dependencies] = None,
                   target_s: Optional[float] = None,
                   final_activities: Sequence[str] = (),
                   starts_when_recorded: bool = False,
                   calendar: CalendarLike = None,
                   case_id_col: str = "case:concept:name") -> ChangePicture:
    """Draw them as SVG. ``says`` is the change in words; the rest is as in
    :func:`~pm4py_ucm.algo.estimate.estimate_change`. Only cases whose
    estimate is exact, and whose start is known, are drawn: ``ValueError``
    when there is none.

    ``svg`` is the picture, as text. ``gains`` and ``unchanged`` say what was
    drawn of each case, in seconds, and are ``None`` when no such case can be
    drawn. No case id and no date is written.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    from ..util.timing import calendar_from
    ready = E._ready(log_df, None, calendar, case_id_col)
    needs = dict(dependencies.needs) if dependencies \
        and dependencies.confirmed_by else {}
    got = E._estimate(ready, changes, needs, target_s, final_activities,
                      starts_when_recorded)
    t = got.cases[got.cases["start_known"].astype(bool)]
    gains = t[t["outcome"].isin([E.BECOMES_ON_TIME] if (
        t["outcome"] == E.BECOMES_ON_TIME).any() else [
            E.GAINS, E.STILL_LATE, E.WAS_ON_TIME])]
    same = t[(t["outcome"] == E.NO_GAIN) & t["touched"].astype(bool)
             & (t["saved_s"].astype(float) > _EPS)]
    if not len(gains) and not len(same):
        raise ValueError(
            "No case has an exact estimate in which this change saves time at "
            "a step, so none can be drawn. Confirm what the steps wait for "
            "first."
            + (" The cases whose first event has no start time are not drawn."
               if got.start_unknown else ""))
    page = _Page(_WIDTH)
    page.y = 20
    page.paragraph("What the change would do to a case", 24, bold=True)
    for text in says:
        page.paragraph(text, 16)
    page.y += 6
    page.paragraph(
        "Two past cases of the log, with their times counted from their "
        "start. The times after the change are computed, not observed: they "
        "assume that nothing else changes"
        + (f", and that each step waits for what was confirmed by: "
           f"{_clip(dependencies.confirmed_by)}."
           if needs and dependencies else "."), 14, SOFT)
    page.y += 12
    _legend(page, target_s is not None)
    drawn: List[Optional[ChangePictureCase]] = []
    for table, heading in (
            (gains, "A case that finishes earlier"),
            (same, "A case that saves time at a step and does not finish "
                   "earlier")):
        case = _one(ready, table)
        if case is None:
            page.heading(heading)
            page.paragraph("None among the cases with an exact estimate.",
                           15, SOFT)
            drawn.append(None)
            continue
        c = ready.cases[case]
        assert c is not None
        out = E._reschedule(c, changes, needs, ready.interval,
                            set(map(str, final_activities)))
        drawn.append(_case(page, heading, c, out, target_s, len(table),
                           ready.interval,
                           calendar_from(calendar) is not None))
    page.y += 24
    height = page.y + 8
    label = escape("Before and after the change: " + "; ".join(says),
                   {'"': "&quot;"})
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" role="img" '
           f'aria-label="{label}" width="{_WIDTH:.0f}" '
           f'height="{height:.0f}" viewBox="0 0 {_WIDTH:.0f} {height:.0f}">'
           f'<rect width="100%" height="100%" fill="#ffffff"/>'
           + "".join(page.out) + "</svg>")
    return ChangePicture(svg, drawn[0], drawn[1], list(says))


def _legend(page: _Page, deadline: bool) -> None:
    x, y = page.margin, page.y
    for fill, line, dash, text, room in (
            (BEFORE, BEFORE, "", "as it was", 110),
            (COLOR_A, COLOR_A, "", "with the change", 155),
            ("#ffffff", SOFT, "4 3", "removed by the change", 200)):
        page.box(x, y, 22, 11, fill, line, 1.5, dash)
        page.text(x + 29, y + 11, text, 14)
        x += room
    page.out.append(f'<path d="M {x:.0f} {y + 6:.0f} h 22" stroke="{COLOR_A}"'
                    f' stroke-width="2" stroke-dasharray="2 3"/>')
    page.text(x + 29, y + 11, "could start this much earlier", 14)
    if deadline:
        x += 235
        page.out.append(f'<path d="M {x + 11:.0f} {y - 3:.0f} v 17" '
                        f'stroke="{ALERT}" stroke-width="2" '
                        f'stroke-dasharray="6 4"/>')
        page.text(x + 29, y + 11, "deadline", 14)
    page.y += 22


def _case(page: _Page, heading: str, c: Any, out: Any,
          target_s: Optional[float], of: int, interval: bool,
          working: bool) -> ChangePictureCase:
    zero = min(c.start)
    before = max(c.end) - zero
    after = before - out.least
    order = sorted(range(len(c.acts)), key=lambda i: (c.start[i], c.end[i], i))
    rows = order[:MAX_ROWS]
    # In a log with start times, a step without one is drawn at its end
    # only: where it began is not known.
    ends_only = [interval and not c.timed[i] for i in range(len(c.acts))]
    step, by = out.held or ("", "")
    page.heading(heading)
    page.paragraph(
        f"It took {format_duration(before)}; it would "
        + ("take " if out.least > _EPS else "still take ")
        + f"{format_duration(after)}. The time saved at its steps is "
        f"{format_duration(out.saved)}. {of:,} "
        + ("case is" if of == 1 else "cases are") + " like it.", 15)
    if by:
        page.paragraph(f"What holds it: {_clip(step)} still waits for "
                       f"{_clip(by)}.", 15, ALERT, True)
    if any(ends_only[i] for i in rows):
        page.paragraph("A diamond is the end of a step whose start is not "
                       "recorded.", 14, SOFT)
    page.y += 26
    top, left = page.y, page.margin + _NAME
    span = max(before, after, 1.0)
    room = _WIDTH - page.margin - left - 20

    def x(seconds: float) -> float:
        return left + room * min(max(seconds, 0.0), span) / span
    bottom = top + _ROW * len(rows)
    _axis(page, x, span, top, bottom, working)
    lines = [(before, BEFORE, "end, as it was", ""),
             (after, COLOR_A, "end, with the change", "")]
    if target_s is not None and target_s <= span:
        lines.append((target_s, ALERT, "deadline", "6 4"))
    for at, colour, text, dash in lines:
        pattern = f' stroke-dasharray="{dash}"' if dash else ""
        page.out.append(
            f'<path d="M {x(at):.1f} {top:.1f} V {bottom:.1f}" '
            f'stroke="{colour}" stroke-width="2"{pattern}>'
            f"<title>{text}: {format_duration(at)}</title></path>")
    for k, i in enumerate(rows):
        y = top + _ROW * k + 5
        holds = bool(by) and c.acts[i] == by
        name = _clip(c.acts[i], 30)
        page.text(page.margin, y + 17, name + (" (holds it)" if holds else ""),
                  14, ALERT if holds else INK, holds)
        a, b = c.start[i] - zero, c.end[i] - zero
        known = interval and not ends_only[i]
        told = [_clip(c.acts[i]), _said("as it was", a, b, known)]
        if ends_only[i]:
            told.append("its start is not recorded")
        gone = out.gone[i]
        draw = _bar if not ends_only[i] else _end_mark
        bars = draw(x(a), x(b), y, "#ffffff" if gone else BEFORE,
                    SOFT if gone else BEFORE, "4 3" if gone else "")
        if gone:
            told.append("removed by the change")
        else:
            end = out.late[i] - zero
            start = end - out.takes[i]
            told.append(_said("with the change", start, end, known))
            slack = out.late[i] - out.early[i]
            if slack > _EPS:
                told.append(f"could be {format_duration(slack)} earlier: what "
                            f"it waits for is not confirmed")
                bars += (f'<path d="M {x(start - slack):.1f} {y + 18:.1f} H '
                         f'{x(start):.1f}" stroke="{COLOR_A}" stroke-width="2"'
                         f' stroke-dasharray="2 3"/>')
            bars += draw(x(start), x(end), y + 13, COLOR_A, COLOR_A, "")
        page.out.append(f"<g><title>{escape(chr(10).join(told))}</title>"
                        f"{bars}</g>")
    page.y = bottom + 24
    left_out = len(order) - len(rows)
    if left_out:
        page.paragraph(f"{left_out} later steps are not drawn.", 14, FAINT)
    return ChangePictureCase(before, after, out.saved, (step, by), of,
                             left_out)


def _said(when: str, start: float, end: float, interval: bool) -> str:
    if not interval:
        return f"{when}: ends at {format_duration(end)}"
    return (f"{when}: from {format_duration(start)} to "
            f"{format_duration(end)}")


def _bar(x0: float, x1: float, y: float, fill: str, line: str,
         dash: str) -> str:
    # A step of no length still has to be seen.
    width = max(x1 - x0, 4.0)
    pattern = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<rect x="{min(x0, x1):.1f}" y="{y:.1f}" width="{width:.1f}" '
            f'height="10" rx="2" fill="{fill}" stroke="{line}"{pattern}/>')


def _end_mark(_x0: float, x1: float, y: float, fill: str, line: str,
              dash: str) -> str:
    """The end of a step whose start is not known: a diamond."""
    pattern = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<path d="M {x1 - 6:.1f} {y + 5:.1f} L {x1:.1f} {y - 1:.1f} '
            f'L {x1 + 6:.1f} {y + 5:.1f} L {x1:.1f} {y + 11:.1f} Z" '
            f'fill="{fill}" stroke="{line}"{pattern}/>')


def _axis(page: _Page, x: Any, span: float, top: float, bottom: float,
          working: bool) -> None:
    unit, name = next(((u, n) for u, n in (
        (86400.0, "days"), (3600.0, "hours"), (60.0, "minutes"))
        if span >= 2 * u), (1.0, "seconds"))
    raw = span / unit / 8
    ten = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    step = max(1.0, next(m * ten for m in (1, 2, 5, 10) if m * ten >= raw))
    n = int(span / unit / step + 1e-9)
    for k in range(n + 1):
        at = x(k * step * unit)
        page.out.append(f'<path d="M {at:.1f} {top:.1f} V {bottom:.1f}" '
                        f'stroke="#e3e6ea"/>')
        page.text(at, top - 6, f"{k * step:g}", 12, SOFT, anchor="middle")
    page.text(page.margin, top - 6,
              f"{'working ' if working else ''}{name} from the start", 12,
              SOFT)
