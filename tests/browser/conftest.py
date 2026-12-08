"""Browser journeys: the V7 app in a real browser engine.

Off by default (they start the app and a browser): set
``PM4PY_UCM_BROWSER_TESTS=1``. ``BROWSER`` picks the engine:

* ``chromium`` / ``firefox`` / ``webkit`` — Playwright's builds
  (``python -m playwright install <engine>``); ``BROWSER_CHANNEL=msedge``
  or ``chrome`` uses an installed Chromium browser instead;
* ``safari`` — the real Safari through Selenium and ``safaridriver``
  (macOS only; ``sudo safaridriver --enable`` once).

CI runs the three Playwright engines on every PR (job ``browsers`` in
``tests.yml``) and Safari before a release (``safari.yml``). See
docs/browser_testing.md.
"""
import hashlib
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "web"))

ENABLED = os.environ.get("PM4PY_UCM_BROWSER_TESTS") == "1"
ENGINE = os.environ.get("BROWSER", "chromium").lower()
#: Where a failing journey leaves its screenshot and the server's log
#: (CI uploads the folder as an artifact).
ARTIFACTS = Path(os.environ.get("BROWSER_ARTIFACTS",
                                str(ROOT / "browser-artifacts")))
#: The server's log, for failure reports.
SERVER_LOG: list = []

#: The log both projects open: one case, so the app is quick.
LOG = b"case,step,end\nC,A,2026-03-02 12:00\nC,B,2026-03-02 13:00\n"
LOG_KEY = "pm4py-ucm:dash:" + hashlib.sha256(LOG).hexdigest()[:16] + ":set"


def pytest_collection_modifyitems(config, items):
    if ENABLED:
        return
    skip = pytest.mark.skip(reason="browser journeys are off: set "
                                   "PM4PY_UCM_BROWSER_TESTS=1")
    for item in items:
        if "tests" + os.sep + "browser" in str(item.fspath) or \
                "tests/browser" in str(item.fspath):
            item.add_marker(skip)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """On a failing journey: a screenshot of the page and the server's
    log, in :data:`ARTIFACTS`."""
    outcome = yield
    rep = outcome.get_result()
    if rep.when != "call" or not rep.failed or not ENABLED:
        return
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    stem = f"{ENGINE}-{item.name}"
    try:
        if "page" in item.funcargs:
            item.funcargs["page"].screenshot(
                path=str(ARTIFACTS / f"{stem}.png"), full_page=True)
        elif "driver" in item.funcargs:
            d = item.funcargs["driver"]
            d.switch_to.default_content()
            d.save_screenshot(str(ARTIFACTS / f"{stem}.png"))
    except Exception as exc:   # noqa: BLE001 - a report must not fail
        (ARTIFACTS / f"{stem}.screenshot-error.txt").write_text(str(exc))
    if SERVER_LOG and SERVER_LOG[0].exists():
        (ARTIFACTS / f"{stem}.server.log").write_text(
            SERVER_LOG[0].read_text(errors="replace"))


def project_bundle(tmp_path: Path, currency: str, board: str) -> Path:
    """A project bundle over :data:`LOG` with one dashboard named
    ``board``; the currency tells the two projects' saved settings apart."""
    from sessions import LogRef, ProjectDoc
    from sessions.dashboards import wrap_registry
    from sessions.io import save_bundle
    doc = ProjectDoc(
        LogRef("upload", "cases.csv", "csv", "",
               ["case", "step", "end", "", ""]),
        {"currency": currency},
        dashboards=wrap_registry({"active": "d", "dashboards": [
            {"id": "d", "name": board, "filters": [], "specs": [
                {"id": "w", "viz": "kpi", "metric": "duration",
                 "agg": "avg"}]}]}))
    path = tmp_path / f"{currency}.ucmproj.zip"
    path.write_bytes(save_bundle(doc, "cases.csv", LOG))
    return path


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    """The V7 app, served by Streamlit on a free loopback port."""
    if not ENABLED:
        pytest.skip("browser journeys are off")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log_path = tmp_path_factory.mktemp("app") / "streamlit.log"
    SERVER_LOG[:] = [log_path]
    extra = []
    if os.environ.get("PM4PY_UCM_XSRF") == "off":
        # Diagnosis only (safari.yml): tells an XSRF-cookie rejection of an
        # upload apart from any other.
        extra.append("--server.enableXsrfProtection=false")
    with log_path.open("w") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run",
             "web/streamlit_app_v7.py", f"--server.port={port}",
             "--server.address=127.0.0.1", "--server.headless=true",
             "--browser.gatherUsageStats=false", *extra],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 120
            while True:
                try:
                    with urllib.request.urlopen(url + "/_stcore/health",
                                                timeout=1) as r:
                        if r.status == 200:
                            break
                except OSError:
                    pass
                assert proc.poll() is None, log_path.read_text()
                assert time.monotonic() < deadline, "the app did not start"
                time.sleep(0.25)
            yield url
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
