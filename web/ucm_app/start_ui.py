"""The start page (#194 follow-up; out of the app script by #315): what the
tool can do, before a log is open.

The samples with the question each one answers, the "Did you know?" line
(with its tutorial mission when it has one), the gallery of screenshots
and the journey's stages. The tutorial's host is handed in by the script
(``tutorial_ui.Host``), which builds it with :func:`open_sample` and
:func:`sample_label` from here.

Nothing is kept in a module variable: the module is imported once and
shared by every session.
"""
from __future__ import annotations

import io

import streamlit as st

from ucm_app import guide as _guide
from ucm_app import tips as _tips
from ucm_app import tutorial as _tut
from ucm_app import tutorial_ui as _tutui
from ucm_app.columns_ui import _go_wide, _sample_has_layout
from ucm_app.constants import (
    _SAMPLE_FEATURES, _START_GALLERY, _TABLE_KINDS, _WEB_DIR)
from ucm_app.hosting import _CACHE_TTL
from ucm_app.logio import _html_escape_min
# Imported for Pillow's pixel limit, which mining.py alone raises (#338).
from ucm_app.mining import _PILImage  # noqa: F401
from ucm_app.projects_log import (
    _accept_log_bytes, _normalise_log, _sample_fingerprint)
from ucm_app.projects_ui import _close_open_window, _open_dialog, _sample_paths
from ucm_app.ui import _image

#: The samples the start page offers, in order: the question each one
#: answers (#262), then what it shows off.
START_SAMPLES = (
    ("ClaimsPaymentLog", "Insurance claims",
     "Where do claims wait, and what does each path cost?",
     "5,600 claims with roles, performers, costs and start times: every "
     "view has something to show."),
    ("RefundProcess", "Customer refunds",
     "Do the three channels handle a refund the same way?",
     "Three channels and back-to-back repeats: cleaning, then a family of "
     "models per channel."),
    ("Procure-to-Pay", "Procure to pay",
     "How long is the work itself, and who hands over to whom?",
     "Purchasing with start and complete times, roles and resources: "
     "service times and hand-overs."),
)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def thumbnail(path: str, crop=(0.0, 0.0, 1.0, 1.0),
              width: int = 720) -> bytes:
    """A screenshot cropped to its subject and scaled down for the gallery
    (the originals are up to 2560 px wide)."""
    from PIL import Image
    im = Image.open(path)
    l, t, r, b = crop
    im = im.crop((round(l * im.width), round(t * im.height),
                  round(r * im.width), round(b * im.height)))
    # One shape for every card (16:9): keep the top of a tall crop, the
    # middle of a wide one.
    h = round(im.width * 9 / 16)
    if im.height > h:
        im = im.crop((0, 0, im.width, h))
    else:
        w = round(im.height * 16 / 9)
        x = (im.width - w) // 2
        im = im.crop((x, 0, x + w, im.height))
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)),
                       Image.LANCZOS)
    buf = io.BytesIO()
    im.convert("RGB").save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def sample_label() -> str:
    """The bundled sample the open log IS ("" for any other log): same
    name and same bytes, as the project's own test, or the event log the
    wide sample was converted to in this session. A log that only shares
    a sample's name is not the sample."""
    ss = st.session_state
    if "log_bytes" not in ss:
        return ""
    name, fh = ss.get("log_name"), ss.get("log_hash")
    if fh and ss.get("_tut_wide_hash") == fh:
        return _tut.WIDE
    for label, path in _sample_paths().items():
        try:
            if path.name == name and _sample_fingerprint(
                    str(path), path.stat().st_mtime) == fh:
                return label
        except OSError:
            continue
    return ""


def open_sample(label: str) -> None:
    """A sample card's button: an event log opens at once; a table goes to
    the Open window's column step."""
    path = _sample_paths().get(label)
    if path is None:
        return
    name, data = path.name, path.read_bytes()
    ss = st.session_state
    if _sample_has_layout(name):
        _go_wide(name, data)
        ss["_open_requested"] = True
    elif _normalise_log(name, data)[2] in _TABLE_KINDS:
        ss["_open_log"] = {"name": name, "data": data}
        ss["_open_step"] = "columns"
        ss["_open_requested"] = True
    else:
        _accept_log_bytes(name, data)
        _close_open_window(name)


def did_you_know(host: "_tutui.Host") -> None:
    """One feature, at random: drawn once per session (not at every rerun),
    from the guide's own catalogue (ucm_app.tips)."""
    ss = st.session_state
    if ss.get("_tip") not in _tips.all_tips():
        ss["_tip"] = _tips.pick()
    # Inline colour, not a callout box: highlighted, no taller than a line.
    # The label is in the page's ink: Streamlit's orange text on its orange
    # background reads 3 : 1.
    st.markdown(f":orange-background[:material/lightbulb: "
                f"**Did you know?** {ss['_tip']}]")
    # A tip whose feature has a mission links to it (#297).
    m = _tut.mission_for_tip(ss["_tip"])
    if m is not None and not _tut.is_done(
            _tutui.state(create=False) or {}, m.id):
        st.button(f"Try it in the tutorial: {m.title}", key="tut_go_tip",
                  icon=":material/school:", type="tertiary",
                  on_click=_tutui.start, args=(m.id, host),
                  help=f"A mission of about {m.minutes} min on the claims "
                       "sample, checked by the app.")


def page(host: "_tutui.Host") -> None:
    """The start page: drawn while no log is open."""
    _tutui.tick(_tutui.facts(host))
    _tutui.strip(st.session_state.get("_tut_facts_last") or {}, host)
    st.markdown("## See how your process really runs")
    st.markdown(
        "PM4Py-UCM mines a **Use Case Map** from an event log: who does "
        "what, in which order, with which alternatives — then explains it "
        "with times, costs, scenarios, families of models and dashboards, "
        "and exports it to jUCMNav, BPMN or a Python pipeline.")
    did_you_know(host)
    available = _sample_paths()
    st.markdown("#### Try a sample")
    cols = st.columns(len(START_SAMPLES))
    for i, (col, (label, title, question, blurb)) in enumerate(
            zip(cols, START_SAMPLES)):
        with col.container(border=True, height="stretch"):
            st.markdown(f"**{title}**")
            st.markdown(f"*{question}*")
            st.caption(blurb)
            tags = _SAMPLE_FEATURES.get(label) or ()
            if tags:
                st.markdown(" ".join(f":gray-badge[{t}]" for t in tags))
            st.button("Open", key=f"start_open_{label}",
                      icon=":material/play_arrow:",
                      type="primary" if i == 0 else "secondary",
                      disabled=label not in available,
                      on_click=open_sample, args=(label,))
    c_own, _gap = st.columns([1, 3])
    if c_own.button("Open your own log…", icon=":material/folder_open:",
                    key="open_btn_main", width="stretch",
                    help="XES, CSV, Excel or Parquet, or a saved project."):
        _open_dialog()
    _tutui.invitation()

    st.markdown("#### What you can do")
    shots = [g for g in _START_GALLERY if (_WEB_DIR / g[0]).exists()]
    for row in range(0, len(shots), 3):
        cols = st.columns(3)
        for col, (fname, crop, title, blurb, view) in zip(
                cols, shots[row:row + 3]):
            with col.container(border=True, height="stretch"):
                # Decorative: the title and the line below describe it.
                _image(thumbnail(str(_WEB_DIR / fname), crop))
                st.markdown(f"**{title}** :gray-badge[{view}]")
                st.caption(blurb)

    st.markdown("#### The journey")
    st.caption("The **🧭 Next steps** button suggests what to do next at "
               "every stage, from your log's own numbers.")
    # The stage names only, as a strip that wraps on a narrow window (six
    # columns of text did not fit a phone); each one's line on hover.
    chips = " <i>›</i> ".join(
        f'<span title="{_html_escape_min(_guide.STAGE_BLURB.get(sid, ""))}">'
        f"{_html_escape_min(label)}</span>" for sid, label in _guide.STAGES)
    st.html(
        "<style>.pm-start-journey{display:flex;flex-wrap:wrap;gap:8px;"
        "align-items:center}.pm-start-journey span{padding:4px 14px;"
        "border-radius:14px;border:1px solid var(--pm-view-bd,#2e8b57);"
        "color:var(--pm-view-fg,#1e6b3a);font-weight:600;cursor:help}"
        ".pm-start-journey i{font-style:normal;"
        "color:var(--pm-muted,#999)}</style>"
        f'<div class="pm-start-journey">{chips}</div>')
    if st.session_state.pop("_tut_requested", False):
        _tutui.dialog(host)
