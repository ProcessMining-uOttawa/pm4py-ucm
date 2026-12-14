"""The inline SVG viewer must not trap the mouse wheel.

Every model diagram in the web app (the Model, Scenarios, Family and Compare
views) is shown by one HTML/JS island, ``_SVG_VIEWER_TEMPLATE`` in
``web/streamlit_app_v6.py``, embedded in an iframe. Up to 0.9.2 its wheel
listener called ``preventDefault`` on every notch and zoomed instead. The
viewer is routinely as tall as the browser window — 620 px by default, up to
1600 px on the *Diagram height* slider — so with the pointer anywhere over
the diagram the wheel could neither scroll to the rest of the diagram nor
move the page on to the download / export / pin row under it. The page
simply seemed stuck.

Relying on the browser to chain the scroll out of the iframe was the
second, quieter version of the same bug (0.9.3–0.9.5): Chrome latches a
wheel gesture to the scroller it starts on and drops, rather than chains,
what that scroller cannot take, so a diagram a few pixels taller than the
stage ate every gesture that began over it. The viewer now hands the
remainder to the page itself.

The contract these tests pin:

* a **plain wheel is never swallowed** — ``preventDefault`` runs only in
  the Ctrl/Cmd branch (a trackpad pinch arrives as ctrl+wheel, so pinch
  still zooms) or right before the remainder is forwarded to the page;
* the **remainder goes to the page by hand** — the listener finds the
  iframe's nearest scrollable ancestor and ``scrollBy``s it; and it keeps
  its own running target rather than trusting the lagging ``scrollTop``;
* the scroll may **chain out to the page** — no ``overscroll-behavior:
  contain`` on the stage, which would stop it at the stage's edge;
* a **finger can scroll through** the viewer — no ``touch-action: none``;
* **zoom stays reachable without the wheel** — the − / + / Fit buttons exist
  and are wired;
* the **iframe is at least as tall as the stage**, so the stage's own bottom
  edge and horizontal scrollbar are never clipped.

The app script cannot be imported without a running Streamlit, so the
template and the viewer function are read out of the source with ``ast`` —
the same approach the other web-app tests take.
"""
import ast
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
#: The viewer's function is in ``ucm_app/ui.py`` since #313 (it left the
#: app script with the first view): read there, no rebuilt source.
_UI = _ROOT / "web" / "ucm_app" / "ui.py"


def _viewer_parts(src: str):
    """``(template, viewer_function_source)``: the template from its file
    (``ucm_app/assets/svg_viewer.html`` since #311), the function from the
    app's source text."""
    template = (_ROOT / "web" / "ucm_app" / "assets"
                / "svg_viewer.html").read_text(encoding="utf-8")
    tree = ast.parse(src)
    viewer = None
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "_svg_viewer":
            viewer = ast.get_source_segment(src, node)
    assert viewer is not None, "_svg_viewer not found"
    return template, viewer


@pytest.fixture(scope="module")
def parts():
    return _viewer_parts(_UI.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def template(parts):
    return parts[0]


def _wheel_listeners(template: str):
    """Bodies of every ``addEventListener("wheel", …)`` in the template."""
    bodies = re.findall(
        r'addEventListener\(\s*"wheel"\s*,(.*?)\{\s*passive:\s*false\s*\}\s*\)',
        template, flags=re.S)
    # A wheel listener registered any other way (passive, or on window)
    # would escape the checks below — insist the count matches.
    assert len(bodies) == template.count('"wheel"'), \
        "a wheel listener is registered in a form this test does not parse"
    return bodies


def test_there_is_a_wheel_listener_to_check(template):
    assert _wheel_listeners(template), "the viewer no longer zooms on wheel"


def test_plain_wheel_is_not_swallowed(template):
    """``preventDefault`` only inside the Ctrl/Cmd zoom branch, or right
    before the stage's remainder is forwarded to the page."""
    for body in _wheel_listeners(template):
        calls = [m.start() for m in re.finditer(r"preventDefault", body)]
        assert calls, "the listener never cancels the Ctrl/Cmd wheel"
        zoom = re.search(
            r"if\s*\(\s*e\.ctrlKey\s*\|\|\s*e\.metaKey\s*\)\s*\{", body)
        assert zoom, "the wheel listener has no Ctrl/Cmd branch"
        zoom_end = body.index("return;", zoom.end())
        for at in calls:
            if zoom.end() <= at <= zoom_end:
                continue                        # the zoom branch
            # Forwarding: the remainder is computed and found non-trivial,
            # a page scroller is found, THEN the event is cancelled and
            # the page scrolled.
            before, after = body[:at], body[at:]
            assert "rest" in before and "pageScroller()" in before, \
                "a plain wheel is cancelled before its remainder is known"
            assert re.search(r"if\s*\(\s*!page\s*\)\s*return", before), \
                "a plain wheel is cancelled with nothing to forward to"
            assert re.search(r"page\.scrollBy\(", after), \
                "a plain wheel is cancelled without scrolling the page"


def test_remainder_is_forwarded_to_the_page(template):
    """The hand-off does not rely on the browser: the listener walks up from
    ``window.frameElement`` to a scrollable ancestor and scrolls it, and
    keeps a running target instead of reading the lagging ``scrollTop``."""
    (body,) = _wheel_listeners(template)
    js = template
    assert "window.frameElement" in js and "parentElement" in js
    assert re.search(r"overflowY", js), "scrollability is not checked"
    assert "page.scrollBy(0, rest)" in body
    assert "wheelTarget" in body and "stage.scrollTop" in body
    assert "deltaMode" in body, "line/page wheel deltas are not converted"


def test_scroll_can_chain_to_the_page(template):
    css = template[:template.index("</style>")]
    assert "overscroll-behavior" not in css


def test_touch_can_scroll_through_the_viewer(template):
    css = template[:template.index("</style>")]
    actions = re.findall(r"touch-action\s*:\s*([^;]+);", css)
    assert actions, "the stage should declare its touch-action"
    assert all(a.strip() != "none" for a in actions)


@pytest.mark.parametrize("button", ["zin", "zout", "zfit"])
def test_zoom_is_reachable_without_the_wheel(template, button):
    assert f'id="{button}"' in template
    assert re.search(
        rf'getElementById\("{button}"\)\s*\.addEventListener\(\s*"click"',
        template), f"#{button} is not wired"


def test_iframe_is_at_least_as_tall_as_the_stage(parts):
    template, viewer = parts
    # The stage fills #wrap, whose height is the requested one …
    assert re.search(r"#wrap\s*\{[^}]*height:\s*__HEIGHT__px", template)
    assert re.search(r"#stage\s*\{[^}]*height:\s*100%", template)
    # … and the iframe is given that height plus a non-negative margin.
    margin = re.search(r"height=height \+ (\d+)", viewer)
    assert margin and int(margin.group(1)) >= 0


def test_guard_fails_on_the_0_9_2_listener():
    """The check above must reject the listener that caused the bug."""
    old = ('stage.addEventListener("wheel", (e) => {\n'
           '    e.preventDefault(); closeMenu();\n'
           '  }, { passive: false });')
    with pytest.raises(AssertionError):
        test_plain_wheel_is_not_swallowed(old)


def test_guard_fails_on_the_0_9_5_listener():
    """… and the one that left the hand-off to the browser."""
    old = ('stage.addEventListener("wheel", (e) => {\n'
           '    if (!(e.ctrlKey || e.metaKey)) return;\n'
           '    e.preventDefault();\n'
           '  }, { passive: false });')
    with pytest.raises(AssertionError):
        test_remainder_is_forwarded_to_the_page(old)


def test_a_click_without_a_pointer_reads_the_link_that_has_the_focus(template):
    """Enter on a focused performer is a click with no coordinates
    (``detail`` 0): the handler looked the element up at (0, 0), found no
    link and cleared the highlight (the review of #327). The browser
    tests press the key; this holds the two lines."""
    handler = template[template.index('stage.addEventListener("click"'):]
    click = handler[:handler.index("highlight(null)")]
    assert "e.detail === 0 ? e.target" in click
    assert "e.detail !== 0 && moved > 6" in click
    # ... and the key itself is handled: Firefox sends no click for Enter
    # on an SVG link.
    keys = handler[handler.index('stage.addEventListener("keydown"'):]
    assert 'e.key !== "Enter"' in keys and "activate(a, e," in keys

