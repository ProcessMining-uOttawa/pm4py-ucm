"""Capture every view of a running web app at three widths (V7, #196).

    streamlit run web/streamlit_app_v7.py --server.port 8617 &
    python tools/layout_check.py http://localhost:8617 --out layout-check

For each width (1440 px desktop, 1024 px laptop, 390 px phone) it opens the
app, loads the bundled claims sample, and saves a full-page PNG of every view
it can reach, plus a ``report.txt``. A check fails (exit 1) when the page
shows a Python traceback or when the page is wider than the window (a
horizontal page scroll, which V7's rules forbid). Review the PNGs by eye for
everything else; this script is the repeatable part of that review, run
before each pre-release.

Needs Playwright (``pip install playwright``) and a browser: by default its
bundled Chromium (``playwright install chromium``); ``--channel msedge`` or
``--channel chrome`` uses an installed browser instead.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

WIDTHS = {"desktop": (1440, 900), "laptop": (1024, 768), "phone": (390, 844)}
VIEWS = ["Model", "Scenarios", "Family", "Compare", "Dashboards"]
SAMPLE_BUTTON = "Load sample"
_UNROLL_CSS = ("html, body, #root, .stApp, [data-testid='stAppViewContainer'], "
               "[data-testid='stMain'] { height: auto !important; "
               "overflow: visible !important; }")


def _wait_idle(page, timeout_s: float = 180.0) -> None:
    """Wait until Streamlit stops running (its status widget disappears)."""
    deadline = time.time() + timeout_s
    page.wait_for_timeout(2500)
    while time.time() < deadline:
        running = page.locator('[data-testid="stStatusWidget"]').count()
        if not running:
            return
        page.wait_for_timeout(500)


def _click_button(page, text: str) -> bool:
    """Click a button by its text. A DOM click, not a pointer click: on a
    phone Streamlit's sidebar can sit over the main area, and the check
    should go on to capture (and report) that page rather than stop."""
    btn = page.locator("button", has_text=text).first
    if btn.count() == 0:
        return False
    btn.evaluate("el => el.click()")
    return True


_CLICK_VIEW_JS = r"""(view) => {
  const want = (t) => t.replace(/\s+/g, ' ').trim().endsWith(view);
  const cands = [...document.querySelectorAll(
      '[data-testid="stSidebar"] label, [role="tab"], [role="radio"], button')];
  const hit = cands.find(el => el.offsetParent !== null && want(el.innerText || ''));
  if (hit) { hit.click(); return true; }
  return false;
}"""


def _open_view(page, view: str) -> bool:
    """Click a view in whatever navigation the app has (the sidebar radio in
    V6 / early V7, a view bar later), opening a collapsed sidebar first."""
    if page.evaluate(_CLICK_VIEW_JS, view):
        return True
    toggle = page.locator('[data-testid="stExpandSidebarButton"], '
                          '[data-testid="collapsedControl"]').first
    if toggle.count():
        toggle.evaluate("el => el.click()")
        page.wait_for_timeout(800)
        return bool(page.evaluate(_CLICK_VIEW_JS, view))
    return False


def _problems(page) -> list[str]:
    out = []
    text = page.inner_text("body")
    if "Traceback" in text:
        out.append("a traceback is shown")
    over = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth")
    if over > 1:
        out.append(f"page is {over}px wider than the window")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url")
    ap.add_argument("--out", default="layout-check")
    ap.add_argument("--channel", default=None,
                    help="browser channel, e.g. msedge or chrome")
    ap.add_argument("--widths", default=",".join(WIDTHS),
                    help="comma-separated subset of " + ", ".join(WIDTHS))
    args = ap.parse_args(argv)

    from playwright.sync_api import sync_playwright

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    lines, failed = [], False
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel) if args.channel \
            else pw.chromium.launch()
        for name in args.widths.split(","):
            w, h = WIDTHS[name]
            page = browser.new_page(viewport={"width": w, "height": h})
            page.goto(args.url)
            try:
                page.locator("button", has_text=SAMPLE_BUTTON).first.wait_for(
                    timeout=90_000)
            except Exception:
                pass
            if not _click_button(page, SAMPLE_BUTTON):
                lines.append(f"{name}: no '{SAMPLE_BUTTON}' button")
                failed = True
                page.close()
                continue
            _wait_idle(page)
            for view in VIEWS:
                if not _open_view(page, view):
                    lines.append(f"{name} {view}: view not reachable")
                    continue
                _wait_idle(page)
                shot = out / f"{name}-{view.lower()}.png"
                probs = _problems(page)   # before unrolling the page below
                # Streamlit scrolls inside its own container, so a full-page
                # shot would stop at the window; let the page grow first.
                style = page.add_style_tag(content=_UNROLL_CSS)
                page.screenshot(path=str(shot), full_page=True)
                style.evaluate("el => el.remove()")
                failed |= bool(probs)
                lines.append(f"{name} {view}: " + ("; ".join(probs) or "ok")
                             + f"  ({shot.name})")
            page.close()
        browser.close()
    report = "\n".join(lines) + "\n"
    (out / "report.txt").write_text(report, encoding="utf-8")
    print(report, end="")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
