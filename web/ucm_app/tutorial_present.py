"""What the tutorial shows of a learner's progress (#299, #301): the
activity log as CSV, the summary as HTML, the badges, and the journey and
badges drawn as SVG.

Reached through :mod:`ucm_app.tutorial`. Pure (no Streamlit).
"""
from __future__ import annotations

import csv
import html as _html
import io
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from ucm_app import guide as _guide
from ucm_app.tutorial_catalogue import CASE, by_id, stage_label, stage_missions
from ucm_app.tutorial_engine import _now, counts, is_done, stage_counts

# ---- the activity log and the summary (#301) ----------------------------------

CSV_COLUMNS = ("learner", "mission", "stage", "event", "timestamp", "detail")


def events_csv(state: Mapping[str, Any]) -> str:
    """One row per event: the learner id is the case."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for e in state.get("events") or ():
        m = by_id(e["mission"])
        w.writerow([state.get("learner", ""), m.title if m else e["mission"],
                    e["stage"], e["event"], e["t"], e["detail"]])
    return buf.getvalue()


def mission_rows(state: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """One row per completed mission, derived from the events: its first
    ``opened`` and its ``completed``, and the answers it took."""
    rows = []
    for mid, when in sorted((state.get("done") or {}).items(),
                            key=lambda kv: kv[1]):
        m = by_id(mid)
        if m is None:
            continue
        ev = [e for e in state.get("events") or () if e["mission"] == mid
              and e["t"] <= when]
        opened = [e["t"] for e in ev if e["event"] == "opened"]
        answers = [e for e in ev if e["event"] == "answered"]
        rows.append({"mission": m.title, "stage": stage_label(m.stage),
                     "start": opened[0] if opened else when, "end": when,
                     "answers": len(answers),
                     "wrong": sum(1 for e in answers
                                  if e["detail"].endswith("(wrong)"))})
    return rows


def _when(iso: str) -> str:
    return iso[:19].replace("T", " ")


def summary_html(state: Mapping[str, Any], issued: Optional[str] = None
                 ) -> str:
    """A readable page of what was done, and when."""
    e = _html.escape
    done, total = counts(state)
    tiles = "".join(
        f"<div class='tile'>{e(label)}<b>{a} / {b}</b></div>"
        for label, (a, b) in
        [(lab, stage_counts(state, sid)) for sid, lab in _guide.STAGES]
        + [("Case files", stage_counts(state, CASE))])
    rows = "".join(
        f"<tr><th scope='row'>{e(r['mission'])}</th><td>{e(r['stage'])}</td>"
        f"<td>{e(_when(r['start']))}</td><td>{e(_when(r['end']))}</td>"
        f"<td>{r['answers']}</td><td>{r['wrong']}</td></tr>"
        for r in mission_rows(state))
    badges = ", ".join(b[1] for b in BADGES if b[0] in earned(state)) or "none yet"
    name = e(state.get("name") or "") or "&mdash;"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>PM4Py-UCM tutorial summary</title>
<style>
body{{font-family:system-ui,sans-serif;color:#262730;max-width:760px;
margin:32px auto;padding:0 20px}}
h1{{font-size:26px;margin:4px 0 12px}} .k{{color:#4a2380;font-weight:700}}
.m{{color:#5c5f6a;font-size:13px}}
.who{{display:flex;gap:28px;flex-wrap:wrap;margin-bottom:14px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));
gap:6px;margin-bottom:14px}}
.tile{{border:1px solid #c9b3e8;border-radius:8px;padding:6px 4px;
text-align:center;font-size:13px;background:#faf7fd}}
.tile b{{display:block;font-size:16px;color:#4a2380}}
table{{width:100%;border-collapse:collapse;font-size:13px;margin-top:6px}}
th,td{{padding:5px 7px;text-align:left;border-bottom:1px solid #e6e4dd}}
thead th{{background:#f5effc;color:#4a2380}}
</style></head><body>
<div class="k">PM4Py-UCM · tutorial summary</div>
<h1>{done} of {total} completed</h1>
<div class="who">
<div><div class="m">Name (optional)</div><b>{name}</b></div>
<div><div class="m">Learner id (random)</div><b>{e(str(state.get('learner', '')))}</b></div>
<div><div class="m">Issued (UTC)</div><b>{e(_when(issued or _now()))}</b></div>
</div>
<div class="tiles">{tiles}</div>
<p><b>Badges:</b> {e(badges)}</p>
<h2 style="font-size:17px">What was done, and when</h2>
<table><thead><tr><th scope="col">Activity</th><th scope="col">Stage</th>
<th scope="col">Start (UTC)</th><th scope="col">End (UTC)</th>
<th scope="col">Answers given</th><th scope="col">Wrong ones</th></tr></thead>
<tbody>{rows or '<tr><td>Nothing yet.</td><td></td><td></td><td></td><td></td><td></td></tr>'}</tbody></table>
<p class="m">Times come from the clock of the computer that ran the app. The
activity log (CSV) holds the same work as finer events, each answer chosen
among them, with the learner id as the case.</p>
</body></html>
"""


# ---- badges and the journey picture (#299) ------------------------------------

def _stage_done(stage: str):
    return lambda s: stage_counts(s, stage)[0] == stage_counts(s, stage)[1]


#: (id, title, how it is earned, icon as SVG paths on a 24 px grid, test).
BADGES: Tuple[Tuple[str, str, str, str, Callable[[Mapping], bool]], ...] = (
    ("opener", "Opener", "Finish the Open stage",
     '<path d="M3 19V6h6l2 2h10v3"/><path d="M3 19l3-8h16l-3 8z"/>',
     _stage_done("open")),
    ("gardener", "Gardener", "Finish the Prepare stage",
     '<path d="M12 21v-9"/><path d="M12 12c0-4-3-7-8-7 0 4 3 7 8 7z"/>'
     '<path d="M12 15c0-3 3-5 7-5 0 3-3 5-7 5z"/>', _stage_done("prepare")),
    ("cartographer", "Cartographer", "Finish the Mine stage",
     '<path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z"/><path d="M9 4v14M15 6v14"/>',
     _stage_done("mine")),
    ("analyst", "Analyst", "Finish the Explain stage",
     '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>', _stage_done("explain")),
    ("comparer", "Comparer", "Finish the Compare stage",
     '<rect x="3" y="5" width="8" height="14" rx="1"/>'
     '<rect x="13" y="5" width="8" height="14" rx="1"/>'
     '<path d="M5.5 9h3M5.5 12h3M15.5 9h3M15.5 15h3"/>',
     _stage_done("compare")),
    ("detective", "Detective", "Solve every case file",
     '<circle cx="10" cy="10" r="6"/><path d="M15 15l6 6"/>',
     _stage_done(CASE)),
    ("storyteller", "Storyteller", "Finish the Share stage",
     '<path d="M4 5h16v11H10l-6 4z"/><path d="M8 9h8M8 12h5"/>',
     _stage_done("share")),
)


#: The stage whose completion earns each badge.
BADGE_STAGE: Dict[str, str] = {
    "opener": "open", "gardener": "prepare", "cartographer": "mine",
    "analyst": "explain", "comparer": "compare", "detective": CASE,
    "storyteller": "share"}


def earned(state: Mapping[str, Any]) -> List[str]:
    return [b[0] for b in BADGES if b[4](state)]


#: The tutorial's purple, light and dark: (pale, mid, ink, fill, on-fill,
#: grey ink, path grey, text).
PALETTE = {
    "light": ("#f5effc", "#e4d6f5", "#4a2380", "#6b36a8", "#ffffff",
              "#5c5f6a", "#c9ccd4", "#262730"),
    "dark": ("#2a1f3d", "#3b2a5a", "#d9c2ff", "#b58cf0", "#1a0f2e",
             "#a5a099", "#4a4f5a", "#f0eee9"),
}


def _two_lines(text: str, width: int) -> List[str]:
    """``text`` on one line, or broken at a space into two."""
    if len(text) <= width:
        return [text]
    cut = text.rfind(" ", 0, width + 1)
    if cut <= 0:
        cut = width
    first, rest = text[:cut], text[cut:].strip()
    return [first, rest if len(rest) <= width else rest[:width - 1] + "…"]


def journey_svg(state: Mapping[str, Any], theme: str = "light") -> str:
    """The tutorial as a Use Case Map: a start point, one cross
    (responsibility) per stage with its missions under it, an end bar."""
    pale, mid, ink, fill, _on, grey, line, text = PALETTE.get(
        theme, PALETTE["light"])
    e = _html.escape
    stages = [(sid, lab) for sid, lab in _guide.STAGES] + [(CASE, "Case files")]
    col, left, top = 150, 40, 70
    width = left * 2 + col * len(stages)
    rows = max(len(stage_missions(s)) for s, _ in stages)
    step = 34                      # a mission: up to two lines of text
    height = top + 44 + rows * step + 8
    active = state.get("active")
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
           f'height="{height}" viewBox="0 0 {width} {height}" '
           f'font-family="sans-serif" role="img" '
           f'aria-label="The tutorial journey">',
           f'<rect width="{width}" height="{height}" rx="10" fill="{pale}"/>',
           f'<line x1="{left}" y1="{top}" x2="{width - left}" y2="{top}" '
           f'stroke="{line}" stroke-width="4"/>']
    # Missions are taken in any order: a stage's stretch of the path turns
    # purple when that stage is finished, wherever it is.
    for i, (sid, _lab) in enumerate(stages):
        a, b = stage_counts(state, sid)
        if a == b:
            out.append(f'<line x1="{left + col * i}" y1="{top}" '
                       f'x2="{left + col * (i + 1)}" y2="{top}" '
                       f'stroke="{fill}" stroke-width="4"/>')
    out.append(f'<circle cx="{left}" cy="{top}" r="9" fill="{text}"/>')
    out.append(f'<rect x="{width - left - 3}" y="{top - 15}" width="6" '
               f'height="30" fill="{text}"/>')
    for i, (sid, lab) in enumerate(stages):
        cx = left + col * i + col / 2
        a, b = stage_counts(state, sid)
        colour = ink if a else grey
        out.append(f'<text x="{cx}" y="{top - 30}" text-anchor="middle" '
                   f'font-size="15" font-weight="700" fill="{colour}">'
                   f'{e(lab)} {a}/{b}</text>')
        s = 8
        out.append(f'<path d="M{cx - s} {top - s}L{cx + s} {top + s}M{cx - s} '
                   f'{top + s}L{cx + s} {top - s}" stroke="{colour}" '
                   f'stroke-width="3.5" stroke-linecap="round"/>')
        for j, m in enumerate(stage_missions(sid)):
            y = top + 44 + j * step
            done = is_done(state, m.id)
            lines = _two_lines(("✓ " if done else "") + m.title, 22)
            if m.id == active:
                out.append(f'<rect x="{cx - col / 2 + 4}" y="{y - 14}" '
                           f'width="{col - 8}" height="{step - 3}" rx="5" '
                           f'fill="{mid}"/>')
            for k, text_line in enumerate(lines):
                out.append(
                    f'<text x="{cx}" y="{y + k * 13}" text-anchor="middle" '
                    f'font-size="11.5" '
                    f'fill="{ink if done or m.id == active else grey}" '
                    f'font-weight="{700 if m.id == active else 400}">'
                    f'{e(text_line)}</text>')
    out.append("</svg>")
    return "".join(out)


def badges_svg(state: Mapping[str, Any], theme: str = "light") -> str:
    """The badges in a row: a drawn icon in a circle, filled when earned
    and dashed when not, with its name and how to earn it."""
    pale, _mid, ink, fill, on_fill, grey, _line, text = PALETTE.get(
        theme, PALETTE["light"])
    e = _html.escape
    got = set(earned(state))
    col, height = 150, 118
    width = col * len(BADGES)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
           f'height="{height}" viewBox="0 0 {width} {height}" '
           f'font-family="sans-serif" role="img" aria-label="Badges">']
    for i, (bid, title, how, icon, _test) in enumerate(BADGES):
        cx, cy, r = col * i + col / 2, 34, 24
        has = bid in got
        if has:
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}"/>')
        else:
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{r - 1}" fill="none" '
                       f'stroke="{grey}" stroke-width="2" '
                       f'stroke-dasharray="5 4"/>')
        out.append(f'<g transform="translate({cx - 12} {cy - 12})" fill="none" '
                   f'stroke="{on_fill if has else grey}" stroke-width="1.8" '
                   f'stroke-linecap="round" stroke-linejoin="round">'
                   f'{icon}</g>')
        out.append(f'<text x="{cx}" y="80" text-anchor="middle" font-size="13" '
                   f'font-weight="700" fill="{ink if has else text}">'
                   f'{e(title)}{" ✓" if has else ""}</text>')
        out.append(f'<text x="{cx}" y="98" text-anchor="middle" font-size="10.5" '
                   f'fill="{grey}">{e(how)}</text>')
    out.append("</svg>")
    return "".join(out)
