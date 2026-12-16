"""The web app's screenshots, for the READMEs, the start page and the docs.

    python tools/screenshots.py                 # every shot
    python tools/screenshots.py model-bpmn costs  # some of them
    python tools/screenshots.py --list
    python tools/screenshots.py --url http://localhost:8707   # a running app

Each shot opens the V7 app in Microsoft Edge (Playwright's ``msedge``
channel; ``--channel chromium`` for Playwright's own build) at 1280 × 800
CSS pixels and twice the pixel density, so every PNG is 2560 × 1600, and
writes it to ``web/PM4Py-UCM-<Name>.png``. Without ``--url`` the tool
starts the app itself on a free port and stops it at the end.

Shots are reproducible: each one opens a bundled sample (most of them
Procure-to-Pay, the purchasing log with roles, resources and start and
complete timestamps) or a project built here from one, so a new release
only needs this command run again. ``PM4Py-UCM-Family.png`` is not made
here (it is the older capture, still current). See docs/screenshots.md for
what each shot shows and where it is used.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web"
SAMPLES = ROOT / "web" / "samples"
sys.path.insert(0, str(ROOT / "web"))
sys.path.insert(0, str(ROOT))

VIEWPORT = {"width": 1280, "height": 800}


# ---- the app --------------------------------------------------------------

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def release_version() -> str:
    """The version the shots are for: the package's, without a
    pre-release suffix (0.10.0rc7 -> 0.10.0), so a release candidate's
    banner and badge are not in the pictures of the release."""
    import re
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    v = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M).group(1)
    return re.sub(r"(a|b|rc|\.dev)\d*$", "", v)


def start_app(version: str):
    """The V7 app on a free port, reporting ``version``: ``(process,
    url)``. The app runs in this repository's interpreter with
    ``pm4py_ucm.__version__`` set before Streamlit imports the app."""
    port = _free_port()
    boot = (
        "import sys, pm4py_ucm; pm4py_ucm.__version__ = sys.argv.pop(1); "
        "from streamlit.web import cli; sys.argv[0] = 'streamlit'; "
        "sys.exit(cli.main())")
    proc = subprocess.Popen(
        [sys.executable, "-c", boot, version, "run",
         str(ROOT / "web" / "streamlit_app_v7.py"),
         "--server.headless", "true", "--server.port", str(port),
         "--browser.gatherUsageStats", "false",
         "--theme.base", "light", "--client.toolbarMode", "viewer"],
        cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://localhost:{port}"
    for _ in range(240):
        try:
            urllib.request.urlopen(url + "/_stcore/health", timeout=2)
            return proc, url
        except Exception:      # noqa: BLE001 - not up yet
            time.sleep(0.5)
    proc.kill()
    raise RuntimeError("the app did not start")


# ---- page helpers ---------------------------------------------------------

def idle(page, extra=1200, timeout=180000):
    """Wait until the script is not running, then a little longer for the
    browser to draw (images, iframes)."""
    page.wait_for_timeout(500)
    end = time.time() + timeout / 1000
    while time.time() < end:
        running = page.locator(
            '[data-testid="stApp"][data-test-script-state="running"]').count()
        status = page.locator('[data-testid="stStatusWidget"]').count()
        if not running and not status:
            break
        page.wait_for_timeout(300)
    page.wait_for_timeout(extra)


def open_sample(page, url, label="Procure-to-Pay"):
    page.goto(url)
    button = page.locator(f".st-key-start_open_{label} button")
    button.first.wait_for(timeout=180000)
    button.first.click()
    idle(page, 2500)


def open_project(page, url, path: Path):
    page.goto(url)
    opener = page.locator(".st-key-open_btn_main button:visible")
    opener.first.wait_for(timeout=180000)
    idle(page, 1000)
    dialog = page.get_by_role("dialog")
    upload = dialog.locator("input[type=file]")
    for _ in range(10):
        if not dialog.count():
            opener.first.click()
        try:
            upload.first.wait_for(state="attached", timeout=8000)
            break
        except Exception:      # noqa: BLE001 - a rerun swallowed the click
            continue
    upload.first.set_input_files(str(path))
    button = dialog.get_by_role("button", name="Open project", exact=True)
    button.wait_for(timeout=120000)
    button.click()
    dialog.wait_for(state="hidden", timeout=180000)
    idle(page, 2500)


def view(page, name):
    """Switch to a view by its bar button."""
    page.get_by_role("button", name=name, exact=False).filter(
        has_text=name).first.click()
    idle(page, 2000)


def click(page, text, role="button", exact=False):
    page.get_by_role(role, name=text, exact=exact).first.click(timeout=60000)
    idle(page)


def scroll_to(page, locator, top=12):
    """Scroll the main area so ``locator``'s top is ``top`` CSS pixels
    below the top of the window."""
    locator.first.scroll_into_view_if_needed(timeout=60000)
    page.evaluate(
        """([el, top]) => {
            let box = el.getBoundingClientRect();
            let s = el.parentElement;
            while (s && !(s.scrollHeight > s.clientHeight + 4 &&
                    getComputedStyle(s).overflowY.match(/auto|scroll/)))
                s = s.parentElement;
            (s || document.scrollingElement).scrollBy(0, box.top - top);
        }""", [locator.first.element_handle(), top])
    page.wait_for_timeout(800)


def shot(page, name):
    path = OUT / f"PM4Py-UCM-{name}.png"
    page.screenshot(path=str(path))
    print("wrote", path.relative_to(ROOT), flush=True)


def dump(page, n=3000):
    """What the page says, to find a control while writing a shot."""
    print(page.locator('[data-testid="stApp"]').inner_text()[:n])


# ---- projects built from a sample ----------------------------------------

P2P_COLS = ["Case ID", "Activity", "Complete Timestamp", "Role", "Resource",
            False, "Start Timestamp"]


def _log_hash(raw: bytes) -> str:
    """The app's ``log_hash`` of a log's bytes (projects_log.py): the
    project's settings that are kept per log are keyed by it."""
    import hashlib
    return hashlib.sha256(raw).hexdigest()[:16]


def p2p_project(tmp: Path, config: dict, name: str) -> Path:
    from sessions import LogRef, ProjectDoc
    from sessions.io import save_bundle
    raw = (SAMPLES / "Procure-to-Pay.csv").read_bytes()
    doc = ProjectDoc(LogRef("upload", "Procure-to-Pay.csv", "csv",
                            _log_hash(raw), P2P_COLS), config)
    path = tmp / f"{name}.ucmproj.zip"
    path.write_bytes(save_bundle(doc, "Procure-to-Pay.csv", raw))
    return path


def claims_project(tmp: Path, config: dict, name: str) -> Path:
    from sessions import LogRef, ProjectDoc
    from sessions.io import save_bundle
    raw = (SAMPLES / "ClaimsPaymentLog.zip").read_bytes()
    doc = ProjectDoc(LogRef("upload", "ClaimsPaymentLog.zip", "zip",
                            _log_hash(raw)), config)
    path = tmp / f"{name}.ucmproj.zip"
    path.write_bytes(save_bundle(doc, "ClaimsPaymentLog.zip", raw))
    return path


# ---- the shots ------------------------------------------------------------

def _model(page, url, tmp, notation, name, config=None, log=None):
    cfg = {"active_view": "Model", "notation": notation}
    cfg.update(config or {})
    open_project(page, url, (log or claims_project)(tmp, cfg, name))
    page.locator('[data-testid="stImage"], iframe, svg').first.wait_for(
        timeout=180000)
    idle(page, 2500)
    scroll_to(page, page.locator(f".st-key-model_notation_{notation.upper()}"),
              top=70)
    page.wait_for_timeout(1500)


def s_model(page, url, tmp):
    """The Model view: the Claims model in BPMN, with the default heat-map
    (activities by service time, paths by the cases walking them)."""
    _model(page, url, tmp, "bpmn", "model")
    shot(page, "Model")


def s_model_ucm(page, url, tmp):
    """The same model as a Use Case Map."""
    _model(page, url, tmp, "ucm", "model-ucm")
    shot(page, "Model-UCM")


def s_filter(page, url, tmp):
    """The Filter the log… window on its Time window tab, a window from
    November to January chosen (cases inside it)."""
    _model(page, url, tmp, "bpmn", "filter", {"filter_spec": [
        ["time_from", "2022-11-01 00:00:00"], ["time_to", "2023-01-31 23:59:59"],
        ["time_mode", "traces_contained"]]})
    click(page, "Filter the log")
    page.get_by_role("dialog").wait_for(timeout=60000)
    page.get_by_role("dialog").get_by_role("button", name="Time window").first.click()
    idle(page, 2500)
    shot(page, "Filter")


def s_costs(page, url, tmp):
    """The BPMN model coloured by cost: activities by their total cost,
    edges by the cost of the cases taking each branch."""
    _model(page, url, tmp, "bpmn", "costs", {
        "cost_columns": ["FixedCost", "ResourceCost"], "currency": "$",
        "overlay_nodes": ["cost_total"],
        "overlay_edges": ["cost_branch_total"],
        "overlay_heatmap": True})
    shot(page, "Costs")


def s_next_steps(page, url, tmp):
    """The Next steps window: what to do next, from the log's numbers."""
    open_project(page, url, claims_project(
        tmp, {"active_view": "Model", "notation": "bpmn"}, "next"))
    click(page, "Next steps")
    idle(page, 2500)
    shot(page, "NextSteps")


def s_tutorial(page, url, tmp):
    """The in-app tutorial's missions, by stage."""
    open_sample(page, url, "ClaimsPaymentLog")
    click(page, "Tutorial")
    idle(page, 2500)
    shot(page, "Tutorial")


def s_notebook(page, url, tmp):
    """The Jupyter notebook the Save… window exports for a session (Claims,
    BPMN, a time heat-map), run top to bottom and shown as JupyterLab
    renders it, at the mined model."""
    import shutil
    import nbformat
    from nbconvert import HTMLExporter
    from nbconvert.preprocessors import ExecutePreprocessor
    from sessions import LogRef, ProjectDoc
    from sessions.codegen import generate_notebook
    work = tmp / "notebook"
    work.mkdir(exist_ok=True)
    shutil.copy(SAMPLES / "ClaimsPaymentLog.zip", work)
    raw = (SAMPLES / "ClaimsPaymentLog.zip").read_bytes()
    doc = ProjectDoc(LogRef("upload", "ClaimsPaymentLog.zip", "zip",
                            _log_hash(raw)),
                     {"notation": "bpmn",
                      "overlay_nodes": ["median_time", "traversal_frequency"],
                      "overlay_edges": ["traversal_frequency"],
                      "overlay_heatmap": True})
    nb = nbformat.reads(generate_notebook(doc), as_version=4)
    ExecutePreprocessor(timeout=900, kernel_name="python3").preprocess(
        nb, {"metadata": {"path": str(work)}})
    html, _ = HTMLExporter(template_name="lab").from_notebook_node(nb)
    out = work / "pipeline.html"
    out.write_text(html, encoding="utf-8")
    page.goto(out.as_uri())
    page.add_style_tag(content=(
        ".jp-OutputArea-output svg, .jp-OutputArea-output img "
        "{width: 100% !important; height: auto !important;}"))
    page.wait_for_timeout(2500)
    # The model the cell drew, with the end of its code above it.
    page.evaluate("""() => {
        const h = [...document.querySelectorAll('h2')]
            .find(e => e.textContent.startsWith('3 · Mine'));
        const all = [...document.querySelectorAll(
            '.jp-RenderedSVG, .jp-RenderedImage')];
        const img = all.find(e => h.compareDocumentPosition(e) & 4);
        window.scrollBy(0, img.getBoundingClientRect().top - 330);
    }""")
    page.wait_for_timeout(1200)
    shot(page, "Notebook")


def _scenarios(page, url, tmp, name):
    open_project(page, url, claims_project(
        tmp, {"active_view": "Scenarios", "notation": "ucm"}, name))
    click(page, "Synthesize scenarios")
    page.get_by_role("tab").first.wait_for(timeout=600000)
    idle(page, 3000)


def s_scenarios(page, url, tmp):
    """The Scenarios view after a synthesis: the executable scenarios
    of the Claims model, as a Use Case Map."""
    _scenarios(page, url, tmp, "scenarios")
    scroll_to(page, page.get_by_role("tab").first, top=70)
    shot(page, "Scenarios")


def s_simulation(page, url, tmp):
    """The Scenarios view's Simulation tab: what the scenarios cover,
    painted on the map."""
    _scenarios(page, url, tmp, "simulation")
    page.get_by_role("tab", name="Simulation").first.click()
    idle(page, 3000)
    panel = page.get_by_role("tabpanel").filter(visible=True).first
    n = panel.locator("iframe, svg[viewBox], [data-testid=stImage]").count()
    print("diagram candidates:", n)
    scroll_to(page, panel.locator("iframe").last, top=60)
    shot(page, "Simulation")


def s_compare(page, url, tmp):
    """The Family view's Compare tab: two channels' models side by side,
    in BPMN. The family is mined in the Cells tab first."""
    open_project(page, url, claims_project(
        tmp, {"active_view": "Family", "notation": "bpmn",
              "family_attrs": ["Channel"]}, "compare"))
    page.get_by_role("tab", name="Cells").first.click()
    idle(page, 3000)
    page.get_by_role("tab", name="Compare").first.click()
    idle(page, 5000)
    panel = page.get_by_role("tabpanel").filter(visible=True).first
    pics = panel.locator("iframe, [data-testid=stImage]")
    print("compare diagrams:", pics.count())
    scroll_to(page, pics.first, top=110)
    shot(page, "Compare")


def s_handover(page, url, tmp):
    """The Organisation view: who hands work to whom (Procure-to-Pay,
    resources)."""
    open_project(page, url, p2p_project(
        tmp, {"active_view": "Organisation", "notation": "bpmn",
              "resource_attribute": "org:role",
              "handover_mined": True}, "handover"))
    page.get_by_role("tab").first.wait_for(timeout=600000)
    idle(page, 4000)
    scroll_to(page, page.get_by_role("tab").first, top=70)
    shot(page, "Handover")


def s_dashboard(page, url, tmp):
    """The Dashboards view: the Overview dashboard suggested from the
    Claims log, on its widgets."""
    open_project(page, url, claims_project(
        tmp, {"active_view": "Dashboards", "notation": "bpmn"}, "dash"))
    idle(page, 5000)
    board = page.locator("iframe").last
    scroll_to(page, board, top=60)
    idle(page, 3000)
    shot(page, "Dashboard")


#: The shots, in the order a reader meets them.
SHOTS = {
    "model": s_model,
    "model-ucm": s_model_ucm,
    "filter": s_filter,
    "costs": s_costs,
    "next-steps": s_next_steps,
    "scenarios": s_scenarios,
    "simulation": s_simulation,
    "compare": s_compare,
    "handover": s_handover,
    "dashboard": s_dashboard,
    "notebook": s_notebook,
    "tutorial": s_tutorial,
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("names", nargs="*")
    ap.add_argument("--url")
    ap.add_argument("--channel", default="msedge")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--version", default=None,
                    help="the version the app reports (default: the "
                         "package's without a pre-release suffix)")
    ap.add_argument("--serve", action="store_true",
                    help="only start the app and print its address, to "
                         "pass as --url to later runs while writing a shot")
    args = ap.parse_args(argv)
    if args.list:
        print("\n".join(SHOTS))
        return 0
    names = args.names or list(SHOTS)
    unknown = [n for n in names if n not in SHOTS]
    if unknown:
        ap.error(f"unknown shot(s) {unknown}; --list names them")
    from playwright.sync_api import sync_playwright
    version = args.version or release_version()
    if args.serve:
        proc, url = start_app(version)
        print(url, flush=True)
        proc.wait()
        return 0
    proc = None
    url = args.url
    if not url:
        proc, url = start_app(version)
    try:
        failed = []
        with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
            browser = pw.chromium.launch(
                channel=None if args.channel == "chromium" else args.channel,
                headless=not args.headed)
            for name in names:
                ctx = browser.new_context(viewport=VIEWPORT,
                                          device_scale_factor=2,
                                          color_scheme="light")
                page = ctx.new_page()
                try:
                    SHOTS[name](page, url, Path(tmp))
                except Exception as exc:      # noqa: BLE001 - go on
                    failed.append(name)
                    bad = Path(tempfile.gettempdir()) / f"screenshot-{name}.png"
                    page.screenshot(path=str(bad))
                    print(f"FAILED {name}: {exc.__class__.__name__}: "
                          f"{str(exc).splitlines()[0]} (page: {bad})",
                          flush=True)
                ctx.close()
            browser.close()
    finally:
        if proc:
            proc.terminate()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
