"""The comparison picture is a file that people open by itself. In each
engine, offline: it draws, asks for nothing, its text can be selected, a
step tells its figures, and clicks lead from map to map and back."""
import os
import shutil

import pytest

from tests.browser.conftest import ENGINE
from tests.test_comparison_picture import DEEP, PAID, REFUSED, draw, observed

pytestmark = [
    pytest.mark.skipif(ENGINE == "safari", reason="Playwright's engines"),
    pytest.mark.skipif(shutil.which("dot") is None, reason="needs Graphviz")]


def test_the_picture_opens_by_itself_offline(tmp_path):
    pw_api = pytest.importorskip("playwright.sync_api")
    file = tmp_path / "comparison.svg"
    case, figures = observed(DEEP, PAID, REFUSED, True)
    file.write_text(draw(case, figures=figures), encoding="utf-8")
    channel = os.environ.get("BROWSER_CHANNEL")
    with pw_api.sync_playwright() as pw:
        browser = getattr(pw, ENGINE).launch(
            **({"channel": channel} if channel else {}))
        page = browser.new_context(offline=True).new_page()
        asked, said = [], []
        page.on("request", lambda r: asked.append(r.url))
        page.on("console", lambda m: said.append(m.text))
        page.goto(file.as_uri())
        got = page.evaluate("""() => {
            const root = document.documentElement;
            const page = root.getBoundingClientRect();
            const texts = [...root.querySelectorAll('text')];
            const out = texts.filter(t => {
                const b = t.getBoundingClientRect();
                return b.width === 0 || b.left < page.left - 1
                    || b.right > page.right + 1 || b.bottom > page.bottom + 1;
            }).map(t => t.textContent);
            getSelection().selectAllChildren(root);
            return {texts: texts.length, out: out,
                    boxes: root.querySelectorAll('.node').length,
                    selected: getSelection().toString()};
        }""")
        # No more room than one map, so that each click has to scroll.
        page.set_viewport_size({"width": 1200, "height": 300})
        top = """id => document.getElementById(id)
            .getBoundingClientRect().top"""

        def seen(name):
            return -5 <= page.evaluate(top, name) < 300

        def click(what):
            page.locator(".node").filter(has_text=what).first.click()
            page.wait_for_timeout(300)
        page.evaluate("scrollTo(0, 0)")
        told = page.locator(".node title", has_text="Open").first.text_content()
        down = page.evaluate("""() => {
            const n = [...document.querySelectorAll('.node')].find(n =>
                n.querySelector('title')?.textContent.includes('Click: go to'));
            return n.querySelector('a').getAttribute('href').slice(1);
        }""")
        click("Click: go to")
        went = page.url.endswith("#" + down) and seen(down)
        click("Click: back to map 1")
        back = page.url.endswith("#map-1") and seen("map-1")
        browser.close()
    assert "Scenario A (1 case" in told and "executions" in told
    assert went, "a click on a sub-process shows its map"
    assert back, "a click on its end point goes back"
    assert got["texts"] > 40 and got["boxes"] > 10
    assert got["out"] == [], "text outside the page, or not drawn"
    assert "only A" in got["selected"]
    assert [u for u in asked if not u.startswith("file:")] == []
    assert said == []
