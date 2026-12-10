"""DIAGNOSTIC, not for merging (#282): what happens when a click on a
sample is ignored in WebKit.

Many fresh sessions against one server. In each: wait for the start page
and an idle app, click the sample once, and see whether the page leaves
Start. When it does not, record what the browser did: was a message sent
on the websocket after the click, did the connection close, is something
over the button, what the server logged. The test always fails, so that
its summary is printed by CI.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from tests.browser.test_journeys_playwright import browser  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
ENGINE = os.environ.get("BROWSER", "chromium").lower()
TRIALS = int(os.environ.get("PROBE_TRIALS", "60" if ENGINE == "webkit"
                            else "4"))
BUTTON = ".st-key-start_open_ClaimsPaymentLog button"


VARIANTS = [""]


@pytest.fixture(scope="module", params=VARIANTS)
def probe_server(request, tmp_path_factory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log_path = tmp_path_factory.mktemp("probe") / "streamlit.log"
    with log_path.open("w") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run",
             "web/streamlit_app_v7.py", f"--server.port={port}",
             "--server.address=127.0.0.1", "--server.headless=true",
             "--browser.gatherUsageStats=false", "--logger.level=debug"],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
            env=dict(os.environ, DIAG282=request.param))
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
                assert time.monotonic() < deadline
                time.sleep(0.25)
            yield url, log_path, request.param
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


def _dom(page):
    return page.evaluate("""(sel) => {
      const b = document.querySelector(sel);
      const app = document.querySelector('[data-testid="stApp"]');
      const out = {button: !!b,
                   state: app ? app.getAttribute('data-test-script-state') : null,
                   status: (document.querySelector('[data-testid="stStatusWidget"]') || {}).innerText || '',
                   conn: (document.querySelector('[data-testid="stConnectionStatus"]') || {}).innerText || '',
                   frames: document.querySelectorAll('iframe').length,
                   dialogs: document.querySelectorAll('[role=dialog]').length};
      if (b) {
        const r = b.getBoundingClientRect();
        const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        out.disabled = b.disabled;
        out.rect = [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)];
        out.top = top ? (top.tagName + '.' + (top.getAttribute('data-testid') || '') + '.' + String(top.className).slice(0, 60)) : null;
        out.topIsButton = !!top && (top === b || b.contains(top));
      }
      const main = document.querySelector('[data-testid="stMain"]');
      out.main = main ? main.innerText.replace(/\s+/g, ' ').slice(0, 260) : null;
      out.alerts = Array.from(document.querySelectorAll('[data-testid="stAlert"]')).map(e => e.innerText.slice(0, 80));
      out.attrs = app ? Array.from(app.attributes).filter(a => a.name.startsWith('data-')).map(a => a.name + '=' + a.value) : [];
      out.stale = document.querySelectorAll('[data-stale="true"]').length;
      return out;
    }""", BUTTON)


def _describe(direction, payload):
    """One websocket frame, decoded."""
    try:
        from streamlit.proto.BackMsg_pb2 import BackMsg
        from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
        if not isinstance(payload, (bytes, bytearray)):
            return "text:" + str(payload)[:40]
        if direction == "S":
            m = BackMsg(); m.ParseFromString(bytes(payload))
            kind = m.WhichOneof("type")
            if kind != "rerun_script":
                return kind
            r = m.rerun_script
            ws = []
            for w in r.widget_states.widgets:
                v = w.WhichOneof("value")
                if v == "trigger_value" and not w.trigger_value:
                    continue
                ws.append(w.id.split("-")[-1][-16:] + ":" + str(v)
                          + ("!" if v == "trigger_value" else ""))
            return ("rerun frag=%s auto=%s n=%d [%s]" % (
                (r.fragment_id or "")[:6], getattr(r, "is_auto_rerun", "?"),
                len(r.widget_states.widgets), ",".join(ws)[:300]))
        m = ForwardMsg(); m.ParseFromString(bytes(payload))
        kind = m.WhichOneof("type")
        if kind == "new_session":
            return "NEW run=%s frags=%s" % (
                m.new_session.script_run_id[:6],
                [f[:6] for f in m.new_session.fragment_ids_this_run])
        if kind == "script_finished":
            return "FINISHED %s" % m.script_finished
        if kind == "session_status_changed":
            return "status running=%s" % m.session_status_changed.script_is_running
        if kind == "delta":
            d = m.delta
            dk = d.WhichOneof("type")
            el = d.new_element.WhichOneof("type") if dk == "new_element" else dk
            return "d:" + str(el)
        return str(kind)
    except Exception as exc:   # noqa: BLE001
        return "undecoded: " + str(exc)[:60]


def _squash(msgs):
    out = []
    for t, direction, desc in msgs:
        if desc.startswith("d:") and out and out[-1][1] == direction \
                and out[-1][2].startswith("deltas"):
            kinds = out[-1][3]
            kinds[desc[2:]] = kinds.get(desc[2:], 0) + 1
            continue
        if desc.startswith("d:"):
            out.append([t, direction, "deltas", {desc[2:]: 1}])
        else:
            out.append([t, direction, desc])
    return out


def _trial(browser, url, n, log_path):
    ctx = browser.new_context(viewport={"width": 1440, "height": 1000})
    page = ctx.new_page()
    t0 = time.monotonic()
    rec = {"n": n, "ws": [], "errors": [], "console": []}
    sockets = []

    def on_ws(ws):
        info = {"opened": round(time.monotonic() - t0, 2), "sent": [],
                "recv": [], "closed": None, "url": ws.url.split("?")[0][-30:]}
        info["msgs"] = []
        sockets.append(info)
        ws.on("framesent", lambda p: info["msgs"].append(
            (round(time.monotonic() - t0, 2), "S", _describe("S", p))))
        ws.on("framereceived", lambda p: info["msgs"].append(
            (round(time.monotonic() - t0, 2), "R", _describe("R", p))))
        ws.on("framesent", lambda p: info["sent"].append(
            (round(time.monotonic() - t0, 2), len(p or b""))))
        ws.on("framereceived", lambda p: info["recv"].append(
            (round(time.monotonic() - t0, 2), len(p or b""))))
        ws.on("close", lambda *_: info.__setitem__(
            "closed", round(time.monotonic() - t0, 2)))
        ws.on("socketerror", lambda e: rec["errors"].append("ws: " + str(e)[:200]))
    page.on("websocket", on_ws)
    page.on("pageerror", lambda e: rec["errors"].append(str(e)[:300]))
    page.on("console", lambda m: rec["console"].append(
        m.type + ": " + m.text[:200]) if m.type in ("error", "warning") else None)
    log_before = log_path.stat().st_size
    rec["wall0"] = round(time.time() % 1000, 2)
    page.goto(url)
    page.locator(BUTTON).first.wait_for(timeout=120000)
    rec["button_at"] = round(time.monotonic() - t0, 2)
    try:
        page.locator('[data-testid="stApp"][data-test-script-state="notRunning"]'
                     ).first.wait_for(state="attached", timeout=20000)
        rec["idle_at"] = round(time.monotonic() - t0, 2)
    except Exception:   # noqa: BLE001
        rec["idle_at"] = None
    rec["before"] = _dom(page)
    clicks = []
    left = False
    for attempt in range(3):
        t_click = round(time.monotonic() - t0, 2)
        try:
            page.locator(BUTTON).first.click(timeout=10000)
            how = "clicked"
        except Exception as exc:   # noqa: BLE001
            how = "click failed: " + str(exc)[:120]
        end = time.monotonic() + 25
        while time.monotonic() < end:
            if page.locator(".st-key-model_toolbar").count():
                left = True
                break
            page.wait_for_timeout(250)
        clicks.append({"at": t_click, "how": how, "left": left,
                       "took": round(time.monotonic() - t0 - t_click, 2),
                       "dom": None if left else _dom(page)})
        if left:
            break
    rec["clicks"] = clicks
    rec["stuck"] = not left or len(clicks) > 1
    for s in sockets:
        first = clicks[0]["at"]
        rec["ws"].append({
            "url": s["url"], "opened": s["opened"], "closed": s["closed"],
            "sent_before": len([f for f in s["sent"] if f[0] < first]),
            "recv_before": len([f for f in s["recv"] if f[0] < first]),
            "sent_after": [f for f in s["sent"] if f[0] >= first][:12],
            "recv_first25": [f for f in s["recv"]
                             if first <= f[0] < first + 25][:60],
            "recv_first25_n": len([f for f in s["recv"]
                                   if first <= f[0] < first + 25]),
            "recv_first25_bytes": sum(f[1] for f in s["recv"]
                                      if first <= f[0] < first + 25),
            "msgs": _squash([m for m in s["msgs"] if m[0] >= first - 3]),
            "recv_after": len([f for f in s["recv"] if f[0] >= first]),
            "last_recv": s["recv"][-1] if s["recv"] else None})
    if rec["stuck"]:
        with log_path.open("r", errors="replace") as fh:
            fh.seek(log_before)
            lines = [ln.rstrip() for ln in fh.read().splitlines()]
        keep = [ln for ln in lines if any(k in ln for k in (
            "DBG282", "Ignoring event", "Rerun", "AppSession initialized",
            "parsing log", "Error", "Traceback", "Exception"))]
        rec["server"] = [ln[-220:] for ln in keep][-60:]
        rec["server_lines"] = len(lines)
    ctx.close()
    return rec


def test_probe_clicks_on_a_fresh_session(browser, probe_server):
    url, log_path, variant = probe_server
    results = [_trial(browser, url, n, log_path) for n in range(TRIALS)]
    stuck = [r for r in results if r["stuck"]]
    ok = [r for r in results if not r["stuck"]]
    summary = {
        "engine": ENGINE, "variant": variant, "trials": TRIALS,
        "stuck": len(stuck), "stuck_ns": [r["n"] for r in stuck],
        "rows": [(r["n"], int(r["stuck"]), r["before"]["frames"],
                  [f[1] for f in r["ws"][0]["sent_after"]][:4],
                  r["ws"][0]["recv_first25_n"],
                  r["ws"][0]["recv_first25_bytes"]) for r in results],
        "ok_example": ok[1] if len(ok) > 1 else None,
        "ok_timing": [(r["button_at"], r["idle_at"], r["clicks"][0]["took"],
                       len(r["ws"])) for r in ok][:12],
        "ok_recv": [(r["ws"][0]["recv_first25_n"],
                     r["ws"][0]["recv_first25_bytes"]) for r in ok[1:9]],
        "stuck_detail": [r for r in stuck if r["n"] > 0][:2],
    }
    pytest.fail("PROBE-SUMMARY " + json.dumps(summary, default=str))
