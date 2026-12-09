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
#: Records each upload request: its form parts and the server's reply
#: (a 400 names its reason in the body).
WATCH_UPLOADS = """
window.__pmUploads = window.__pmUploads || [];
if (!window.__pmXhr) {
  window.__pmXhr = true;
  const open = XMLHttpRequest.prototype.open, send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (m, u) {
    this.__pm = {method: m, url: String(u)}; return open.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function (body) {
    const x = this, info = x.__pm || {};
    if (body instanceof FormData) {
      info.parts = [];
      for (const [k, v] of body.entries())
        info.parts.push([k, v instanceof File ? "File " + v.name + " " + v.size
                         + " bytes " + v.type : String(v).slice(0, 40)]);
    }
    x.addEventListener("loadend", () => {
      info.status = x.status; info.body = String(x.responseText).slice(0, 300);
      if (String(info.url).indexOf("upload_file") >= 0) window.__pmUploads.push(info);
    });
    return send.apply(this, arguments);
  };
}
"""

#: Drops a file on the uploader the way a user drags one in: the bytes
#: become a File in the page, so Safari's own networking sends it, without
#: the driver's file-attach path.
DROP_FILE = """
const [b64, name] = arguments;
const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
const file = new File([bytes], name, {type: "application/zip"});
const dt = new DataTransfer(); dt.items.add(file);
const zone = document.querySelector('[data-testid="stFileUploaderDropzone"]');
if (!zone) return "no dropzone";
for (const type of ["dragenter", "dragover", "drop"])
  zone.dispatchEvent(new DragEvent(type, {bubbles: true, cancelable: true,
                                          dataTransfer: dt}));
return "dropped";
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
    sample = ".st-key-start_open_ClaimsPaymentLog button"
    _wait(lambda: _css(d, sample), 120, "the start page")
    clicked = [0.0]

    def find_stage():
        # A click that lands while the app reruns is lost: click again
        # while the start page is still showing.
        d.switch_to.default_content()
        if time.monotonic() - clicked[0] > 15 and _css(d, sample):
            _css(d, sample)[0].click()
            clicked[0] = time.monotonic()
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


def _page_text(d):
    from selenium.webdriver.common.by import By
    d.switch_to.default_content()
    return d.find_element(By.TAG_NAME, "body").text[-2000:]


def _open_button(d):
    from selenium.webdriver.common.by import By
    return [b for b in d.find_elements(By.TAG_NAME, "button")
            if "Open project" in b.text and b.is_enabled()
            and b.is_displayed()]


def _upload_outcome(d, path):
    """Wait until the upload is accepted (the Open project button shows)
    or refused (the uploader's error): "ok" or the error text."""
    def outcome():
        text = _page_text(d)
        if "AxiosError" in text:
            return "refused: " + text.split("Error:")[-1][:60].strip()
        return "ok" if _open_button(d) else None
    return _wait(outcome, 60, "the upload's outcome")


def _note(text):
    """A finding for the CI log and the artifacts folder."""
    import warnings
    from tests.browser.conftest import ARTIFACTS
    warnings.warn(text)
    print("SAFARI-NOTE " + text)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with (ARTIFACTS / "safari-upload-notes.txt").open("a") as fh:
        fh.write(text + "\n")


def _open_project(d, path):
    """Upload ``path`` in the Open window and open it.

    Not with ``send_keys`` on the file input: a file attached that way by
    safaridriver reaches the page (a ``File`` of the right size) but Safari
    sends the upload without it, and Streamlit answers 400 "Expected 1
    file, but got 0" (found in CI, Safari 27.2, December 2026). The same
    bytes dropped on the uploader from the page are accepted, as a user's
    drag-and-drop or file choice is: the refusal belongs to the automation.
    The request watcher stays, so a refusal of the drop names its reason."""
    import base64
    _click_until(d, ".st-key-open_btn_main button", "input[type=file]")
    d.execute_script(WATCH_UPLOADS)
    seen = d.execute_script("return window.__pmUploads || []")
    before = len(seen)
    dropped = d.execute_script(
        DROP_FILE, base64.b64encode(path.read_bytes()).decode(),
        path.name)
    # Judged by the upload request's own reply, which names a refusal.
    if dropped == "dropped":
        seen = _wait(lambda: (lambda u: u if len(u) > before else None)(
            d.execute_script("return window.__pmUploads || []")), 60,
            "the dropped file's upload")
        last = seen[-1]
        got = "ok" if last.get("status") in (200, 204) else (
            f"refused: {last.get('status')} {last.get('body')}")
    else:
        got = dropped
    if got != "ok":
        _note(f"dropped file {got}; requests: {seen}")
    assert got == "ok", f"Safari refused the upload: {got}; {seen}"
    try:
        button = _wait(lambda: _open_button(d), 60,
                       "the Open project button")[0]
    except AssertionError:
        raise AssertionError("no Open project button:\n"
                             + _page_text(d)) from None
    button.click()
    _wait(lambda: not _css(d, "[role=dialog]"), 60, "the window to close")


def _saved_settings(d, currency):
    deadline = time.monotonic() + 90
    while True:
        d.execute_script(CATCH_DOWNLOAD)
        dl = _click_until(d, ".st-key-save_btn button",
                          ".st-key-save_settings_dl button")
        try:
            dl[0].click()
            _wait(lambda: d.execute_script("return window.__pmDownload"), 30,
                  "the settings download")
        except Exception:   # noqa: BLE001 - see the Playwright journey:
            # a rerun closed the window before the click; open it again.
            if time.monotonic() >= deadline:
                raise
            continue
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
