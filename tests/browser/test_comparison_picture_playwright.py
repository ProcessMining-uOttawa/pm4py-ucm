"""The comparison picture is a file that people open by itself. In each
engine, offline: it draws, asks for nothing, and its text can be selected."""
import os
import shutil

import pytest

from tests.browser.conftest import ENGINE
from tests.test_comparison_picture import DEEP, PAID, REFUSED, compared, draw

pytestmark = [
    pytest.mark.skipif(ENGINE == "safari", reason="Playwright's engines"),
    pytest.mark.skipif(shutil.which("dot") is None, reason="needs Graphviz")]


def test_the_picture_opens_by_itself_offline(tmp_path):
    pw_api = pytest.importorskip("playwright.sync_api")
    file = tmp_path / "comparison.svg"
    file.write_text(draw(compared(DEEP, PAID, REFUSED, True)),
                    encoding="utf-8")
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
        browser.close()
    assert got["texts"] > 40 and got["boxes"] > 10
    assert got["out"] == [], "text outside the page, or not drawn"
    assert "only A" in got["selected"]
    assert [u for u in asked if not u.startswith("file:")] == []
    assert said == []
