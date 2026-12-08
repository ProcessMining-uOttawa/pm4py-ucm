"""The browser journeys in the real Safari (macOS), through Selenium and
``safaridriver``. Playwright cannot drive Safari itself, and its WebKit
build does not have Safari's storage rules, fonts or download handling.

Run on a Mac: ``sudo safaridriver --enable`` once, then
``PM4PY_UCM_BROWSER_TESTS=1 BROWSER=safari pytest tests/browser``.
CI: ``.github/workflows/safari.yml``.
"""
import json
import time

import pytest

from tests.browser.conftest import ENGINE, LOG_KEY, project_bundle

pytestmark = pytest.mark.skipif(ENGINE != "safari",
                                reason="BROWSER=safari runs these")

#: Streamlit's download button makes an <a download> and clicks it. Under
#: automation Safari may ask before downloading, so the click is caught
#: and the file fetched in the page: the same bytes, no dialog.
CATCH_DOWNLOAD = """
window.__pmDownload = null;
if (!window.__pmHooked) {
  window.__pmHooked = true;
  const click = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    if (this.hasAttribute("download")) { window.__pmDownload = this.href; return; }
    return click.call(this);
  };
}
"""
FETCH_DOWNLOAD = """
const done = arguments[arguments.length - 1];
fetch(window.__pmDownload).then(r => r.text()).then(done, e => done("ERR " + e));
"""


@pytest.fixture
def driver(app_url):
    webdriver = pytest.importorskip("selenium.webdriver")
    d = webdriver.Safari()
    d.set_window_size(1440, 1000)
    d.set_script_timeout(60)
    d.get(app_url)
    yield d
    d.quit()


def _wait(fn, timeout=60, what="condition"):
    deadline = time.monotonic() + timeout
    while True:
        try:
            got = fn()
            if got:
                return got
        except Exception:   # noqa: BLE001 - stale elements while rerunning
            pass
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.25)


def _css(d, sel):
    from selenium.webdriver.common.by import By
    return [e for e in d.find_elements(By.CSS_SELECTOR, sel)
            if e.is_displayed()]


def _click_until(d, sel, appears, tries=6):
    for _ in range(tries):
        buttons = _wait(lambda: _css(d, sel), 60, sel)
        try:
            buttons[0].click()
        except Exception:   # noqa: BLE001 - a rerun replaced the element
            continue
        try:
            return _wait(lambda: _css(d, appears) or d.find_elements(
                "css selector", appears), 6, appears)
        except AssertionError:
            continue
    raise AssertionError(f"{sel} never opened {appears}")


def test_the_model_viewer_zooms_from_the_keyboard(driver):
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.by import By
    d = driver
    _wait(lambda: _css(d, ".st-key-start_open_ClaimsPaymentLog button"),
          120, "the start page")[0].click()

    def find_stage():
        for frame in d.find_elements(By.TAG_NAME, "iframe"):
            d.switch_to.default_content()
            d.switch_to.frame(frame)
            hit = d.find_elements(
                By.CSS_SELECTOR, '[role=region][aria-label*="Arrow keys scroll"]')
            if hit:
                return hit[0]
        d.switch_to.default_content()
        return None
    stage = _wait(find_stage, 150, "the model viewer")
    svg = stage.find_element(By.TAG_NAME, "svg")
    assert svg.get_attribute("aria-label")
    d.execute_script("arguments[0].focus()", stage)
    assert d.execute_script(
        "return arguments[0] === document.activeElement", stage)
    width = svg.rect["width"]
    ActionChains(d).send_keys("+").perform()
    _wait(lambda: svg.rect["width"] > width, 5, "the zoom")
    ActionChains(d).send_keys("0").perform()
    _wait(lambda: abs(svg.rect["width"] - width) < 1, 5, "the reset")
    d.switch_to.default_content()


def _open_project(d, path):
    from selenium.webdriver.common.by import By
    _click_until(d, ".st-key-open_btn_main button", "input[type=file]")
    d.find_elements(By.CSS_SELECTOR, "input[type=file]")[0].send_keys(
        str(path))
    _wait(lambda: [b for b in d.find_elements(By.TAG_NAME, "button")
                   if b.text.strip() == "Open project" and b.is_enabled()],
          60, "the Open project button")[0].click()
    _wait(lambda: not _css(d, "[role=dialog]"), 60, "the window to close")


def _saved_settings(d, currency):
    deadline = time.monotonic() + 90
    while True:
        d.execute_script(CATCH_DOWNLOAD)
        dl = _click_until(d, ".st-key-save_btn button",
                          ".st-key-save_settings_dl button")
        dl[0].click()
        _wait(lambda: d.execute_script("return window.__pmDownload"), 30,
              "the settings download")
        text = d.execute_async_script(FETCH_DOWNLOAD)
        assert not text.startswith("ERR"), text
        saved = json.loads(text)
        if saved["config"].get("currency") == currency:
            return saved
        assert time.monotonic() < deadline, saved
        from selenium.webdriver.common.keys import Keys
        from selenium.webdriver.common.action_chains import ActionChains
        ActionChains(d).send_keys(Keys.ESCAPE).perform()
        time.sleep(0.5)


def test_projects_keep_their_dashboards_through_storage_and_reload(
        driver, tmp_path):
    """Safari's storage rules are the reason to run this in Safari: the
    dashboards live in localStorage, written from a component iframe."""
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.keys import Keys
    d = driver
    _open_project(d, project_bundle(tmp_path, "CAD", "First board"))
    _wait(lambda: d.execute_script(
        "return localStorage.getItem(arguments[0])", LOG_KEY), 60,
        "the dashboards in localStorage")
    a = _saved_settings(d, "CAD")
    assert a["dashboards"]["registry"]["dashboards"][0]["name"] == \
        "First board"
    ActionChains(d).send_keys(Keys.ESCAPE).perform()
    d.refresh()
    stored = _wait(lambda: d.execute_script(
        "return localStorage.getItem(arguments[0])", LOG_KEY), 30,
        "the dashboards after a reload")
    assert "First board" in stored
    _open_project(d, project_bundle(tmp_path, "EUR", "Second board"))
    b = _saved_settings(d, "EUR")
    assert b["dashboards"]["registry"]["dashboards"][0]["name"] == \
        "Second board"
