"""Small rendering helpers shared by every view.

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations


import base64
import html
import json as _json
from typing import NoReturn, Optional

import pandas as pd
import streamlit as st
from streamlit.runtime.scriptrunner import StopException

from ucm_app import assets as _assets


def _end_run() -> NoReturn:
    """End this run here, as ``st.stop`` does, and keep what the user did
    meanwhile. Use it instead of ``st.stop``.

    A widget used in a window (a fragment) while the app is still drawing
    asks for a rerun of the window, which waits for the run to end.
    ``st.stop`` marks the runner as stopped in the very place that request
    waits, so the request is lost: a file dropped in the Open window while
    the start page was still being drawn under it stayed listed, and the
    window never read it (the Safari journey's "no Open project button").
    ``st.stop`` ends a run by raising this same exception, so nothing else
    changes."""
    raise StopException()


def _embed_html(html: str, *, height: int, scrolling: bool = False) -> None:
    """Embed a self-contained HTML document in a sandboxed iframe.

    THE single seam every island (the Dashboards view, the SVG model
    viewer, the open-image-in-tab button) goes through.

    Uses ``st.iframe``, which replaced the deprecated
    ``st.components.v1.html``. The two are behaviourally identical for an
    HTML string: both marshal it to the same ``IFrame`` element with
    ``srcdoc`` set, so the frontend renders the same sandboxed,
    same-origin iframe — which is what the islands rely on (the Dashboards
    island reads ``window.parent`` for live theming and clones itself to
    export; the open-in-tab button escapes the sandbox with a popup).
    ``st.iframe`` always enables scrolling, so ``scrolling`` is now
    vestigial — kept only so the call sites read unchanged; a fixed height
    with content that fits shows no scrollbar regardless. ``st.html`` is
    not an option: it renders inline in the main DOM, with no isolated JS
    realm or popup escape.
    """
    st.iframe(html, height=height)


def _image(data, alt: str = "") -> None:
    """A picture as wide as its container, with a text alternative
    (#260): ``st.image`` writes an ``<img>`` without ``alt``. *data* is
    PNG bytes or SVG markup; *alt* stays empty when the text beside the
    picture already says what it shows."""
    if isinstance(data, str):
        mime, raw = "image/svg+xml", data.encode("utf-8")
    else:
        mime, raw = "image/png", bytes(data)
    st.markdown(
        f'<img src="data:{mime};base64,'
        f'{base64.b64encode(raw).decode("ascii")}" '
        f'style="width:100%; height:auto; display:block;" '
        f'alt="{html.escape(alt, quote=True)}" />',
        unsafe_allow_html=True)


#: The inline SVG viewer. Plain template (``__HEIGHT__`` / ``__SVG_B64__``
#: replaced at call time) rather than an f-string, so the CSS/JS braces need
#: no doubling. The diagram is sized in real pixels and the stage scrolls
#: (``overflow: auto``): the scrollbars therefore reflect the diagram's
#: actual size and grow / shrink as the diagram is zoomed — a plain CSS
#: ``transform: scale`` would leave the scrollbars stuck at the unzoomed
#: size. Ctrl/Cmd + wheel (which is also what a trackpad pinch sends) zooms
#: toward the cursor, as do the − / + / Fit buttons; dragging pans, and a
#: stub click scrolls to its plug-in.
#:
#: A PLAIN wheel must never be swallowed: it scrolls the stage and, at the
#: stage's end, goes on to the Streamlit page. The viewer is routinely as
#: tall as the window (the height slider goes to 1600 px), so a viewer that
#: swallows the plain wheel — as this one did up to 0.9.2, zooming on every
#: notch — leaves no wheel route to the rest of the diagram or to the
#: download row under it. Hence no ``preventDefault`` on a plain wheel the
#: stage can take, no ``overscroll-behavior: contain``, and ``touch-action:
#: pan-x pan-y`` rather than ``none`` so a finger can still scroll the page
#: through the viewer.
#:
#: Leaving the hand-off to the browser's own scroll chaining is not enough
#: (0.9.3–0.9.5): Chrome latches a wheel gesture to the scroller it starts
#: on, and once the stage reaches its end the rest of that gesture is
#: dropped, not chained — with the diagram a few pixels taller than the
#: stage, every gesture over it died at once and the page seemed stuck
#: (the built-in Chromium of the desktop app chains; desktop Chrome 158
#: does not). So the listener keeps the gesture's own running target for
#: the stage (Chrome scrolls smoothly, so ``scrollTop`` lags the ticks
#: already queued) and, for the part the stage cannot take, cancels the
#: event and scrolls the nearest scrollable ancestor of the iframe itself
#: — Streamlit's main section. ``tests/test_svg_viewer_scroll.py`` pins
#: all of it.
_SVG_VIEWER_ASSET = "svg_viewer.html"


def _svg_viewer(svg: str, *, height: int = 620, key: str = "svgview",
                resizable: bool = True,
                label: str = "Process model diagram") -> None:
    """Show an SVG model inline with scrollbars, zoom and drag-to-pan.

    SVG is the on-screen default: it stays crisp at any zoom and its text
    is selectable. It is embedded through ``st.iframe`` (Streamlit's
    markdown sanitiser strips raw ``<svg>``) and carried base64-encoded so
    nothing in the diagram — a stray ``</script>`` in a label, a non-ASCII
    map name — can break the surrounding HTML. The SVG fits the width on
    load; Ctrl/Cmd + wheel or the − / + / Fit buttons zoom, dragging pans,
    and the stage scrolls, so the scrollbars track the zoomed diagram's real
    size. A plain wheel scrolls the stage and then the page (see
    the notes above :data:`_SVG_VIEWER_ASSET` for why it must).

    ``label`` names the picture for assistive technology (the frame's
    title, the SVG's and the scrollable region's label): say what it shows.

    ``resizable`` adds a slim height control so the viewer window can be made
    taller or shorter. The chosen height persists (keyed on ``key``) so it
    survives the reruns a plain drag-resize of the ``st.iframe`` would lose —
    Streamlit re-applies the iframe's fixed height on every rerun.
    """
    if resizable:
        height = st.slider(
            "Diagram height (px)", min_value=320, max_value=1600,
            value=height, step=40, key=f"{key}_height",
            help="Resize the diagram window vertically. The choice sticks "
                 "for this view.")
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    _embed_html(
        _assets.text(_SVG_VIEWER_ASSET)
        .replace("__HEIGHT__", str(height))
        .replace("__LABEL_JSON__", _json.dumps(str(label)).replace("</", "<\\/"))
        .replace("__SVG_B64__", b64),
        height=height + 6,
    )


def _fmt_cost_v(value, currency: str = "") -> str:
    """A cost figure for Streamlit tables: two decimals, separators, the
    currency label after it; an em dash for a missing value."""
    from pm4py_ucm.algo.cost import format_cost
    if value is None or pd.isna(value):
        return "—"
    return format_cost(float(value), currency)


def _fmt_duration_s(seconds) -> str:
    """Humanized duration for Streamlit tables (mirrors the report)."""
    if seconds is None or pd.isna(seconds):
        return "—"
    s = abs(float(seconds))
    sign = "-" if seconds < 0 else ""
    if s < 60:
        return f"{sign}{s:.0f}s"
    if s < 3600:
        return f"{sign}{s / 60:.1f}m"
    if s < 86400:
        return f"{sign}{s / 3600:.1f}h"
    days = s / 86400
    if days >= 500:
        return f"{sign}{days / 365.25:.1f}y"
    return f"{sign}{days:.0f}d" if days >= 100 else f"{sign}{days:.1f}d"


class _ProgressUI:
    """A ``progress_callback(stage, done, total)`` that shows a fraction and
    a remaining-time estimate in an ``st.status`` container's label.

    The long pipeline loops (case replay, per-cell family mining, umbrella
    replay, family statistics) accept this callback and fire it with known
    totals, so the label reads ``stage — done/total · about … left`` rather
    than a bare spinner. Repaints are throttled to ~3/second — every update
    is a websocket message, and unthrottled per-item updates would slow down
    the very work being measured.

    It updates the status *label* rather than drawing a ``st.progress`` bar
    on purpose: these callbacks fire inside ``@st.cache_data`` miners
    (``_mine`` / ``_synthesize`` / ``_mine_family``), and creating a child
    element on the caller's ``st.status`` block is recorded for cache replay
    and then fails on a cache hit (``CacheReplayClosureError`` — the external
    block no longer exists). ``status.update(label=…)`` mutates the status
    itself and replays safely, the same way ``_phase`` does. Pass instances
    in under a leading-underscore parameter so they stay out of the cache
    keys (same convention as ``_status``)."""

    def __init__(self, container) -> None:
        self._container = container
        self._stage: Optional[str] = None
        self._t0 = 0.0
        self._last_paint = 0.0

    def __call__(self, stage: str, done: int, total: int) -> None:
        import time as _time
        now = _time.time()
        if stage != self._stage:
            self._stage, self._t0 = stage, now
            self._last_paint = 0.0
        if done < total and now - self._last_paint < 0.35:
            return
        self._last_paint = now
        pct = int(round(100 * (done / total))) if total else 100
        text = f"{stage} — {done:,}/{total:,} ({pct}%)"
        if 0 < done < total:
            elapsed = now - self._t0
            remaining = elapsed * (total - done) / done
            text += f" · about {_fmt_duration_s(remaining)} left"
        # Update the status LABEL (replay-safe); do NOT create a child
        # element on the caller's st.status block — see the class docstring.
        self._container.update(label=text)


#: Green / orange frames for an A / B pair of pickers (the colours of
#: scenario_coverage.COLOR_A / COLOR_B, lightened on a dark theme).
_AB_PICK_CSS = (
    "<style>"
    ".st-key-{a} [data-baseweb='select'] > div {{ border: 2px solid #145a32; }}"
    ".st-key-{b} [data-baseweb='select'] > div {{ border: 2px solid #c2680a; }}"
    ".st-key-{a} label p {{ color: var(--pm-a, #145a32); font-weight: 600; }}"
    ".st-key-{b} label p {{ color: var(--pm-b, #c2680a); font-weight: 600; }}"
    "</style>")


#: The heat-map palettes (``classic.HEAT_PALETTES``), as the Performance
#: overlay window names them, and how a caption describes the two that use
#: one ramp for every kind of metric.
_HEAT_PALETTE_LABELS = {
    "standard": "Standard (red, blue, brown)",
    "cvd": "Colour-deficiency safe (yellow to navy)",
    "grey": "Greyscale (grey to black)",
}


_HEAT_PALETTE_WORDS = {"cvd": "yellow to navy", "grey": "grey to black"}


def _heat_palette_now() -> str:
    """The heat-map palette in force: a preference of the person, kept
    for the session and saved with the project (not per log)."""
    pal = st.session_state.get("cfg_heat_palette", "standard")
    return pal if pal in _HEAT_PALETTE_LABELS else "standard"


def _heat_colour_words(node_metric, edge_metric, palette=None) -> str:
    """"red = time", "brown = cost", "blue = counts" — the ramps the
    heat-map's metrics colour with (``classic.heat_kind``), each named
    once, in the order shown. Under an alternative palette, its one ramp."""
    from pm4py_ucm.visualization.ucm.variants.classic import heat_kind
    palette = _heat_palette_now() if palette is None else palette
    if palette in _HEAT_PALETTE_WORDS:
        return _HEAT_PALETTE_WORDS[palette]
    words = {"time": "red = time", "cost": "brown = cost",
             "count": "blue = counts"}
    seen = []
    for m in (node_metric, edge_metric):
        if m:
            k = heat_kind(m)
            if k not in seen:
                seen.append(k)
    return ", ".join(words[k] for k in seen) or "blue = counts"
