"""Small rendering helpers shared by every view.

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations


import base64
import html

import streamlit as st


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
