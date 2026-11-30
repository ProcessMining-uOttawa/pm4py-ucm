"""Small rendering helpers shared by every view.

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations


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
