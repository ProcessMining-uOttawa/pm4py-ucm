"""What the tutorial shows of a learner's progress (#299, #301): the
activity log as CSV, the summary as HTML, the badges, the journey and
badges drawn as SVG, and the card and links to share a completed tutorial
(#346).

Reached through :mod:`ucm_app.tutorial`. Pure (no Streamlit).
"""
from __future__ import annotations

import base64
import csv
import functools
import datetime as _dt
import html as _html
import io
import re
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from ucm_app import guide as _guide
from ucm_app.tutorial_catalogue import CASE, by_id, stage_label, stage_missions
from ucm_app.tutorial_engine import (
    _now,
    completed,
    completed_at,
    counts,
    is_done,
    stage_counts)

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
#: In the order of the stages that earn them, so that the row of badges
#: sits under the journey's stages (the case files are the last stage).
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
    ("storyteller", "Storyteller", "Finish the Share stage",
     '<path d="M4 5h16v11H10l-6 4z"/><path d="M8 9h8M8 12h5"/>',
     _stage_done("share")),
    ("detective", "Detective", "Solve every case file",
     '<circle cx="10" cy="10" r="6"/><path d="M15 15l6 6"/>',
     _stage_done(CASE)),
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


def badges_svg(state: Mapping[str, Any], theme: str = "light",
               left: float = 0, how: bool = True) -> str:
    """The badges in a row: a drawn icon in a circle, filled when earned
    and dashed when not, with its name and (``how``) how to earn it.
    ``left`` is a margin on both sides: with the journey's, each badge
    sits under its stage's column (the share card draws both so)."""
    pale, _mid, ink, fill, on_fill, grey, _line, text = PALETTE.get(
        theme, PALETTE["light"])
    e = _html.escape
    got = set(earned(state))
    col, height = 150, (118 if how else 94)
    width = col * len(BADGES) + 2 * left
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
           f'height="{height}" viewBox="0 0 {width} {height}" '
           f'font-family="sans-serif" role="img" aria-label="Badges">']
    for i, (bid, title, how_text, icon, _test) in enumerate(BADGES):
        cx, cy, r = left + col * i + col / 2, 34, 24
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
        out.append(f'<text x="{cx}" y="{80 if how else 84}" '
                   f'text-anchor="middle" font-size="{13 if how else 16}" '
                   f'font-weight="700" fill="{ink if has else text}">'
                   f'{e(title)}{" ✓" if has else ""}</text>')
        if how:
            out.append(f'<text x="{cx}" y="98" text-anchor="middle" '
                       f'font-size="10.5" fill="{grey}">{e(how_text)}</text>')
    out.append("</svg>")
    return "".join(out)


# ---- sharing a completed tutorial (#346) ---------------------------------------
# Shown only when every mission of the catalogue is done. The app posts
# nothing and sends nothing: it draws a card (an SVG, made a PNG by the
# browser) and builds two links to the sites' own compose pages.

#: The hosted app and the repository, as the README gives them.
APP_URL = "https://pm4py-ucm.streamlit.app/"
REPO_URL = "https://github.com/ProcessMining-uOttawa/pm4py-ucm"

#: The card's size in pixels: the 1.91:1 of a link preview on both sites.
CARD_SIZE = (1200, 630)

_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December")


def completion_date(state: Mapping[str, Any],
                    tz: Optional[_dt.tzinfo] = None) -> Optional[str]:
    """The day the tutorial was completed, in the learner's time zone
    ``tz`` (UTC when it is not known), written out in English ("15
    December 2026"); ``None`` while a mission is left."""
    iso = completed_at(state)
    if iso is None:
        return None
    try:
        when = _dt.datetime.fromisoformat(iso)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=_dt.timezone.utc)
    day = when.astimezone(tz or _dt.timezone.utc).date()
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def share_text(state: Mapping[str, Any], long: bool = False) -> str:
    """The suggested post: what was completed, how many missions, what
    the tool is, and the two addresses. No name: the person who posts
    says who did it.

    The short text (Bluesky's compose page gets it) stays within
    Bluesky's 300 characters, addresses included. ``long`` is the text to
    copy, for LinkedIn (which takes no text from a link) and any other
    network: the same, with what sets the tool apart."""
    total = counts(state)[1]
    head = f"I completed the PM4Py-UCM tutorial: all {total} missions."
    links = f"Try it: {APP_URL}\nCode: {REPO_URL}"
    if not long:
        return (f"{head} A free, open-source process mining tool: event "
                "logs become Use Case Maps or BPMN models, with scenarios, "
                f"costs and hand-overs.\n\n{links}")
    return (f"{head}\n\n"
            "PM4Py-UCM is a free, open-source process mining tool. It turns "
            "an event log into process models drawn as Use Case Maps or as "
            "BPMN 2.0, then helps explain them:\n"
            "• scenarios, with the decision rules mined from the data, and "
            "their simulation\n"
            "• families of models compared by case attribute\n"
            "• costs on a business calendar, and the hand-over of work "
            "between people\n"
            "• dashboards that keep working offline, and a Python script "
            "that repeats the analysis\n"
            "• a privacy step that pseudonymises a log before it is shared"
            f"\n\n{links}")


def share_links(text: str) -> Dict[str, str]:
    """The two sites' own compose pages, each in a new tab:

    * Bluesky, ``https://bsky.app/intent/compose?text=``, the text filled
      in (its documented compose intent);
    * LinkedIn, ``https://www.linkedin.com/sharing/share-offsite/?url=``,
      which takes one address and builds the preview from that page: the
      repository's, a picture chosen for it (the hosted app's preview is
      a screenshot taken by the host, of a page that may be asleep). The
      text is pasted by the learner.
    """
    q = lambda v: urllib.parse.quote(v, safe="")  # noqa: E731
    return {
        "bluesky": f"https://bsky.app/intent/compose?text={q(text)}",
        "linkedin": ("https://www.linkedin.com/sharing/share-offsite/"
                     f"?url={q(REPO_URL)}"),
    }


def _placed(svg: str, x: float, y: float, w: float, h: float) -> str:
    """An SVG drawn by this module, nested in another at ``(x, y)`` in a
    ``w`` by ``h`` box (scaled to fit, centred, its proportions kept)."""
    head, rest = svg.split(">", 1)
    head = re.sub(r'\swidth="[^"]*"', f' width="{w}"', head, count=1)
    head = re.sub(r'\sheight="[^"]*"', f' height="{h}"', head, count=1)
    return head.replace("<svg ", f'<svg x="{x}" y="{y}" ', 1) + ">" + rest


#: The app's logo (``web/assets/logo.png``), drawn at the card's top left.
LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "logo.png"


@functools.lru_cache(maxsize=1)
def _logo_data_uri(px: int = 240) -> str:
    """The logo as a ``data:`` URI, downscaled to ``px`` (the original is
    720 px and 370 KB; the card shows it at about 110). Empty when the
    file or Pillow is missing: the card is then drawn without it."""
    try:
        from PIL import Image
        with Image.open(LOGO_PATH) as im:
            im = im.convert("RGB")
            im.thumbnail((px, px), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="PNG", optimize=True)
    except Exception:   # noqa: BLE001 - a card without a logo is fine
        return ""
    return "data:image/png;base64," + base64.b64encode(
        buf.getvalue()).decode("ascii")


def share_card_svg(state: Mapping[str, Any], version: str,
                   date: Optional[str]) -> str:
    """The card to attach to a post, :data:`CARD_SIZE`: the journey with
    every mission ticked, the badges, the tool's name, the version that
    ran, the day of completion, the number of missions and both
    addresses. Light whatever the app's theme: it is read elsewhere."""
    pale, _mid, ink, fill, _on, grey, line, text = PALETTE["light"]
    e = _html.escape
    width, height = CARD_SIZE
    total = counts(state)[1]
    shown = dict(state, active=None)        # no mission highlighted
    app = APP_URL.split("//", 1)[1].rstrip("/")
    repo = REPO_URL.split("//", 1)[1]
    line2 = " · ".join(p for p in (f"Version {version}" if version else "",
                                   f"Completed on {date}" if date else "")
                       if p)
    # The journey and the badges on one grid and one scale, each badge
    # under its stage; the badges without how they are earned (all are),
    # so that the journey gets the height and its text stays legible.
    journey = journey_svg(shown, "light")
    badges = badges_svg(shown, "light", left=40, how=False)
    jw, jh = (float(v) for v in re.search(
        r'width="([\d.]+)" height="([\d.]+)"', journey).groups())
    bh = float(re.search(r'height="([\d.]+)"', badges).group(1))
    k = min((width - 80) / jw, (574 - 136 - 6) / (jh + bh))
    x0 = (width - jw * k) / 2
    # The logo at the top left, the three lines of text beside it.
    logo = _logo_data_uri()
    tx = 166 if logo else 40
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}" '
        f'font-family="sans-serif" role="img" '
        f'aria-label="PM4Py-UCM tutorial completed: {total} missions">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<rect width="{width}" height="10" fill="{fill}"/>',
        (f'<image x="34" y="18" width="114" height="114" '
         f'href="{logo}"/>' if logo else ""),
        f'<text x="{tx}" y="46" font-size="16" font-weight="700" '
        f'letter-spacing="1.5" fill="{ink}">PM4PY-UCM · PROCESS MINING '
        f'WITH USE CASE MAPS</text>',
        f'<text x="{tx}" y="92" font-size="40" font-weight="700" '
        f'fill="{text}">Tutorial completed</text>',
        f'<text x="{tx}" y="124" font-size="18" fill="{grey}">'
        f'{e(line2)}</text>',
        f'<text x="{width - 40}" y="92" text-anchor="end" font-size="48" '
        f'font-weight="700" fill="{fill}">{total}</text>',
        f'<text x="{width - 40}" y="124" text-anchor="end" font-size="18" '
        f'fill="{grey}">missions, every one done</text>',
        _placed(journey, x0, 136, jw * k, jh * k),
        _placed(badges, x0, 136 + jh * k + 6, jw * k, bh * k),
        f'<line x1="40" y1="582" x2="{width - 40}" y2="582" '
        f'stroke="{line}" stroke-width="1.5"/>',
        f'<text x="40" y="612" font-size="19" fill="{text}">Try it: '
        f'<tspan font-weight="700" fill="{ink}">{e(app)}</tspan></text>',
        f'<text x="{width - 40}" y="612" text-anchor="end" font-size="19" '
        f'fill="{text}">Code: <tspan font-weight="700" fill="{ink}">'
        f'{e(repo)}</tspan></text>',
        "</svg>"]
    return "".join(out)


#: The island that makes the card a PNG in the browser: the SVG is drawn
#: on a canvas of :data:`CARD_SIZE` and offered as a download (the iframe's
#: sandbox allows downloads). No server and no library: social sites take
#: no SVG, and the app adds no rasteriser to make a PNG on the server.
_PNG_ISLAND = """<!doctype html><html><head><meta charset="utf-8">
<style>
html,body{margin:0;background:transparent}
a{font-family:"Source Sans Pro",sans-serif;font-size:0.95rem;display:block;
box-sizing:border-box;text-align:center;text-decoration:none;
padding:0.45rem 0.9rem;border-radius:0.5rem;border:1px solid #6b36a8;
background:#ffffff;color:#4a2380;cursor:pointer;width:100%}
a:hover,a:focus-visible{background:#f5effc}
a[aria-disabled="true"]{opacity:.55;cursor:default}
</style></head><body>
<a id="png" download="__NAME__" aria-disabled="true" role="button"
>Download the image (PNG)</a>
<script>
(() => {
  const a = document.getElementById("png");
  const bin = atob("__SVG_B64__");
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const url = URL.createObjectURL(
    new Blob([bytes], {type: "image/svg+xml;charset=utf-8"}));
  const img = new Image();
  img.onload = () => {
    const c = document.createElement("canvas");
    c.width = __W__; c.height = __H__;
    const g = c.getContext("2d");
    g.fillStyle = "#ffffff"; g.fillRect(0, 0, c.width, c.height);
    g.drawImage(img, 0, 0, c.width, c.height);
    URL.revokeObjectURL(url);
    c.toBlob((png) => {
      if (!png) { a.textContent = "The image could not be made here"; return; }
      a.href = URL.createObjectURL(png);
      a.removeAttribute("aria-disabled");
    }, "image/png");
  };
  img.onerror = () => { a.textContent = "The image could not be made here"; };
  img.src = url;
})();
</script></body></html>"""


def share_png_island(svg: str,
                     name: str = "pm4py-ucm-tutorial-completed.png") -> str:
    """The HTML of the island that offers ``svg`` as a PNG download."""
    width, height = CARD_SIZE
    return (_PNG_ISLAND
            .replace("__SVG_B64__",
                     base64.b64encode(svg.encode("utf-8")).decode("ascii"))
            .replace("__W__", str(width)).replace("__H__", str(height))
            .replace("__NAME__", _html.escape(name, quote=True)))
