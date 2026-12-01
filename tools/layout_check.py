"""Capture every view of a running web app at three widths (V7, #196).

    streamlit run web/streamlit_app_v7.py --server.port 8617 &
    python tools/layout_check.py http://localhost:8617 --out layout-check

For each width (1440 px desktop, 1024 px laptop, 390 px phone) it opens the
app, opens the bundled claims sample, and saves a full-page PNG of every view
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
VIEWS = ["Model", "Scenarios", "Family", "Compare", "Organisation",
         "Dashboards"]
#: V7 opens the sample through the Open… window (#188); V6 had a button.
OPEN_BUTTON = "Open…"
SAMPLE_BUTTONS = ("Open sample", "Load sample")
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
    btns = page.locator("button", has_text=text)
    # Streamlit keeps a hidden copy of a button with a tooltip: click a
    # visible one.
    for i in range(btns.count()):
        if btns.nth(i).is_visible():
            btns.nth(i).evaluate("el => el.click()")
            return True
    return False


_CLICK_VIEW_JS = r"""(view) => {
  const want = (t) => t.replace(/\s+/g, ' ').trim().endsWith(view);
  // The V7 view bar first (#187), then V6's sidebar radio.
  const cands = [...document.querySelectorAll(
      '.st-key-viewbar_wide button, [data-testid="stSidebar"] label, '
      + '[role="tab"]')];
  const hit = cands.find(el => el.offsetParent !== null && want(el.innerText || ''));
  if (hit) { hit.click(); return true; }
  return false;
}"""


def _pick_option(page, container_key: str, option: str) -> bool:
    """Choose ``option`` in the Streamlit selectbox keyed ``container_key``."""
    box = page.locator(f".st-key-{container_key} [data-baseweb='select']")
    if not box.count() or not box.first.is_visible():
        return False
    # On a phone an open sidebar lies over the main area: close it first.
    page.evaluate("""() => {
      const sb = document.querySelector('[data-testid="stSidebar"]');
      if (sb && sb.getAttribute('aria-expanded') === 'true') {
        const b = document.querySelector(
          '[data-testid="stSidebarCollapseButton"] button');
        if (b) b.click();
      }
    }""")
    page.wait_for_timeout(600)
    try:
        box.first.click(timeout=10_000)
    except Exception:
        return False
    opt = page.get_by_role("option").filter(has_text=option).first
    try:
        opt.wait_for(timeout=5000)
    except Exception:
        page.keyboard.press("Escape")
        return False
    opt.click()
    return True


def _open_view_narrow(page, view: str) -> bool:
    """On a phone the V7 bar is two dropdowns, group then view (#187)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
    try:
        from ucm_app.views import group_of
        group = group_of(view)
    except Exception:
        return False
    if not _pick_option(page, "viewbar_group", group):
        return False
    _wait_idle(page)
    return _pick_option(page, "viewbar_view", view)


def _load_sample(page) -> bool:
    """Open the bundled sample: V7's Open… window (the claims log is
    pre-selected), or V6's Load sample button."""
    want = ", ".join(f"button:has-text('{t}')"
                     for t in (OPEN_BUTTON,) + SAMPLE_BUTTONS)
    try:
        page.locator(want).first.wait_for(state="attached", timeout=90_000)
    except Exception:
        return False
    if _click_button(page, OPEN_BUTTON):
        try:
            page.locator("button", has_text=SAMPLE_BUTTONS[0]).first.wait_for(
                state="attached", timeout=30_000)
        except Exception:
            return False
    return any(_click_button(page, t) for t in SAMPLE_BUTTONS)


def _open_view(page, view: str) -> bool:
    """Click a view in whatever navigation the app has: V7's view bar (wide,
    or its phone dropdowns) or V6's sidebar radio, opening a collapsed
    sidebar for the latter."""
    if page.evaluate(_CLICK_VIEW_JS, view):
        return True
    if _open_view_narrow(page, view):
        return True
    toggle = page.locator('[data-testid="stExpandSidebarButton"], '
                          '[data-testid="collapsedControl"]').first
    if toggle.count():
        toggle.evaluate("el => el.click()")
        page.wait_for_timeout(800)
        return bool(page.evaluate(_CLICK_VIEW_JS, view))
    return False


def _view_is_open(page, view: str, timeout_s: float = 60.0) -> bool:
    """True once the page's view heading (``.pm-viewhead``) names ``view``;
    an app without that heading (V6) is taken at its word."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        head = page.evaluate(
            "() => { const h = document.querySelector('.pm-viewhead');"
            " return h ? h.innerText.trim() : null; }")
        if head is None or head == view:
            return True
        page.wait_for_timeout(500)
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
            if not _load_sample(page):
                lines.append(f"{name}: could not open the sample")
                failed = True
                page.close()
                continue
            _wait_idle(page)
            for view in VIEWS:
                if not _open_view(page, view):
                    lines.append(f"{name} {view}: view not reachable")
                    continue
                _wait_idle(page)
                if not _view_is_open(page, view):
                    # A click during a long run can be lost: try once more.
                    _open_view(page, view)
                    _wait_idle(page)
                    if not _view_is_open(page, view):
                        lines.append(f"{name} {view}: the view did not open")
                        failed = True
                        continue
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
