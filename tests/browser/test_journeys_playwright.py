"""The browser journeys in Playwright's engines: Chromium, Firefox, WebKit.

WebKit here is Playwright's build of the engine, not Safari: it catches
engine differences in JavaScript, CSS and SVG, not Safari's storage rules,
fonts or downloads (``test_journeys_safari.py`` runs in the real Safari).
"""
import json
import re
import os
import time

import pytest

from tests.browser.conftest import ENGINE, LOG_KEY, project_bundle

pytestmark = pytest.mark.skipif(ENGINE == "safari",
                                reason="Safari runs test_journeys_safari.py")


@pytest.fixture(scope="module")
def browser():
    pw_api = pytest.importorskip("playwright.sync_api")
    with pw_api.sync_playwright() as pw:
        kind = getattr(pw, ENGINE)
        opts = {}
        if os.environ.get("BROWSER_CHANNEL"):
            opts["channel"] = os.environ["BROWSER_CHANNEL"]
        b = kind.launch(**opts)
        yield b
        b.close()


@pytest.fixture
def page(browser, app_url):
    ctx = browser.new_context(viewport={"width": 1440, "height": 1000},
                              accept_downloads=True)
    p = ctx.new_page()
    p.goto(app_url)
    yield p
    ctx.close()


def _click_until(page, locator, appears, tries=6):
    """Click ``locator`` until ``appears`` shows up. A click can land while
    the app reruns (the dashboards bridge acknowledges a write with one),
    which swallows it; retrying is the user's remedy too."""
    from playwright.sync_api import TimeoutError as Timeout
    for _ in range(tries):
        # A window that opened late (a cold server) covers the button: the
        # next click then never lands, so look before clicking again.
        if appears.count():
            return
        try:
            locator.first.click(timeout=10000)
        except Timeout:
            pass
        try:
            appears.first.wait_for(state="attached", timeout=6000)
            return
        except Timeout:
            continue
    raise AssertionError(page.locator("body").inner_text()[-1500:])


def _idle(page, timeout=60000):
    """Wait until the app is not running its script (best effort)."""
    idle = page.locator(
        '[data-testid="stApp"][data-test-script-state="notRunning"]')
    try:
        page.wait_for_timeout(300)
        idle.first.wait_for(state="attached", timeout=timeout)
    except Exception:   # noqa: BLE001 - an older Streamlit: go on
        pass


def _open_claims(page):
    """Open the claims sample from the start page; the model viewer's
    region, once the model is drawn."""
    sample = page.locator(".st-key-start_open_ClaimsPaymentLog button")
    sample.first.wait_for(timeout=120000)
    deadline = time.monotonic() + 240
    stage = None
    clicked = 0.0
    clicks = 0
    idle = page.locator(
        '[data-testid="stApp"][data-test-script-state="notRunning"]')
    while stage is None:
        # A click that lands while the app reruns is lost (seen in CI on
        # Chromium): wait for the app to be idle, and click again while
        # the start page is still showing. In WebKit a click lost while
        # the page was still connecting left the session deaf to every
        # later one (CI, 2026-12-09, three times): after three clicks
        # with no effect, load the page again.
        if (time.monotonic() - clicked > 15 and sample.count()
                and sample.first.is_visible()):
            if clicks and clicks % 3 == 0:
                page.reload()
                sample.first.wait_for(timeout=120000)
            try:
                idle.first.wait_for(state="attached", timeout=10000)
            except Exception:   # noqa: BLE001 - an older Streamlit: go on
                pass
            sample.first.click()
            clicks += 1
            clicked = time.monotonic()
        for f in page.frames:
            if f == page.main_frame:
                continue
            r = f.get_by_role("region", name="Arrow keys scroll", exact=False)
            try:
                found = r.count()
            except Exception:   # noqa: BLE001 - a rerun detached the frame
                continue
            if found:
                stage = r
                break
        assert time.monotonic() < deadline, page.locator(
            "body").inner_text()[-1500:]
        page.wait_for_timeout(250)
    return stage


def _rerun_request(payload):
    """A frame the page sent, if it asks for a rerun: its fragment, the
    buttons it clicks, the widgets it carries."""
    from streamlit.proto.BackMsg_pb2 import BackMsg
    if not isinstance(payload, (bytes, bytearray)):
        return None
    msg = BackMsg()
    msg.ParseFromString(bytes(payload))
    if msg.WhichOneof("type") != "rerun_script":
        return None
    states = msg.rerun_script.widget_states.widgets
    return {"fragment": msg.rerun_script.fragment_id,
            "clicks": [w.id for w in states
                       if w.WhichOneof("value") == "trigger_value"
                       and w.trigger_value],
            "widgets": [w.id for w in states]}


def test_one_click_opens_a_sample_and_no_bridge_reruns_the_app(
        browser, app_url):
    """A click sent in the same instant as a rerun request the page makes
    on its own can be lost (#282). In a new browser the two bridges have
    nothing to say and must say nothing; whatever the page does ask for by
    itself is a fragment, never the whole app. And the sample opens on ONE
    click, sent as soon as the page is idle, with no second try."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 1000})
    page = ctx.new_page()
    sent = []
    page.on("websocket", lambda ws: ws.on(
        "framesent", lambda p: sent.append(_rerun_request(p))))
    page.goto(app_url)
    sample = page.locator(".st-key-start_open_ClaimsPaymentLog button")
    sample.first.wait_for(timeout=120000)
    page.locator('[data-testid="stApp"][data-test-script-state="notRunning"]'
                 ).first.wait_for(state="attached", timeout=20000)
    sample.first.click()
    page.locator(".st-key-model_toolbar").first.wait_for(timeout=240000)

    page.wait_for_timeout(4000)
    reruns = [r for r in sent if r]
    ctx.close()
    spoke = [r for r in reruns if any("_bridge" in w for w in r["widgets"])]
    assert not spoke, "a bridge with nothing to say answered: %r" % spoke
    whole = [r for r in reruns[1:] if not r["fragment"] and not r["clicks"]]
    assert not whole, ("the page asked for a rerun of the whole app on its "
                       "own: %r" % whole)
    assert sum(1 for r in reruns if r["clicks"]) == 1, reruns


def test_the_model_viewer_zooms_from_the_keyboard(page):
    """Open the claims sample; the model is an SVG with an accessible name,
    its region takes keyboard focus, + enlarges it and 0 restores it."""
    stage = _open_claims(page)
    svg = stage.locator("svg").first
    assert svg.get_attribute("aria-label")
    stage.focus()
    assert stage.evaluate("n => n === n.ownerDocument.activeElement")
    width = svg.bounding_box()["width"]
    page.keyboard.press("+")
    page.wait_for_timeout(200)
    assert svg.bounding_box()["width"] > width
    page.keyboard.press("0")
    page.wait_for_timeout(200)
    assert abs(svg.bounding_box()["width"] - width) < 1


#: Images of the page without a text alternative (an empty ``alt`` is one:
#: it marks the picture as decorative).
_NO_ALT = "els => els.filter(e => !e.hasAttribute('alt')).length"


def test_toolbar_buttons_keep_a_name_and_one_line_at_every_width(page):
    """#260. The start page's pictures have a text alternative. In the
    Model toolbar, Height, Export and Pin are named for a screen reader
    whether their words show (wide) or only their icons (narrow), and no
    label ever wraps: a narrow toolbar once showed one letter per line."""
    page.locator(".st-key-start_open_ClaimsPaymentLog button").first.wait_for(
        timeout=120000)
    page.locator('[data-testid="stMain"] img').first.wait_for(timeout=60000)
    assert page.locator('[data-testid="stMain"] img').evaluate_all(
        _NO_ALT) == 0
    _open_claims(page)
    bar = page.locator(".st-key-model_toolbar")
    for width in (1440, 900, 320):
        page.set_viewport_size({"width": width, "height": 1000})
        page.wait_for_timeout(600)
        for name in ("Height", "Export", "Pin"):
            button = bar.get_by_role("button", name=name)
            assert button.count() == 1, (width, name)
            button.scroll_into_view_if_needed()
            box = button.bounding_box()
            assert box["height"] <= 56, (width, name, box)
            # The words: on one line when shown, clipped away otherwise.
            label = button.locator("p").first.evaluate(
                "p => { const r = p.getBoundingClientRect(), "
                "c = getComputedStyle(p); return [r.width, r.height, "
                "parseFloat(c.lineHeight) || 1.6 * parseFloat(c.fontSize)] }")
            assert label[1] <= 1.5 * label[2], (width, name, label)
    assert page.locator('[data-testid="stMain"] img').evaluate_all(
        _NO_ALT) == 0


def test_the_view_bar_s_buttons_sit_on_one_line(page):
    """On a wide window, Next steps and Tutorial start at the height of
    the view buttons and are as tall: a margin on Next steps alone once
    left Tutorial 4 px higher than its neighbour."""
    _open_claims(page)
    page.set_viewport_size({"width": 1500, "height": 900})
    page.wait_for_timeout(600)
    # Each button has a second, unsized copy in the page (its tooltip's
    # measure): only the drawn ones count.
    box = ("els => els.map(e => e.getBoundingClientRect())"
           ".filter(r => r.height > 0)"
           ".map(r => [Math.round(r.top), Math.round(r.height)])")
    views = page.locator('.st-key-viewbar_wide '
                         '[data-variant="segmented_control"]').evaluate_all(box)
    guide = page.locator('.st-key-guide_btn_wide button, '
                         '.st-key-tut_btn_wide button').evaluate_all(box)
    assert len(views) >= 2 and len(guide) == 2, (views, guide)
    assert {tuple(b) for b in guide} == {tuple(views[0])}, (views, guide)


def test_the_diagram_starts_in_the_first_screen(page):
    """#269. On the claims sample the model's diagram begins inside the
    window at a desktop, a laptop and a phone size: the view's paragraph,
    the finished status box and a stacked toolbar once pushed it below
    (952 px down on a 768 px laptop screen)."""
    _open_claims(page)
    for width, height in ((1440, 900), (1024, 768), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(1500)
        page.evaluate("() => { const m = document.querySelector("
                      "'[data-testid=stMain]'); if (m) m.scrollTo(0, 0); "
                      "window.scrollTo(0, 0); }")
        page.wait_for_timeout(300)
        tops = page.locator('[data-testid="stMain"] iframe').evaluate_all(
            "els => els.map(e => e.getBoundingClientRect())"
            ".filter(r => r.height > 200).map(r => Math.round(r.top))")
        assert tops, (width, "no diagram frame")
        assert tops[0] < height, (width, height, tops[0])
        bar = page.locator(".st-key-model_toolbar").bounding_box()
        assert bar["y"] + bar["height"] <= tops[0] + 4, (width, bar, tops[0])


def _open_file(page, field, file, action, tries=3, wait=15000):
    """Give ``file`` to the *Open* window and press its ``action`` button.
    WebKit can lose a file given while the app still draws the window: the
    uploader shows it, the app never hears of it, and the button stays *Open
    sample* (CI, 2026-12). So wait for the app, then give the file again."""
    from playwright.sync_api import TimeoutError as Timeout
    button = page.get_by_role("button", name=action, exact=True)
    for _ in range(tries):
        _idle(page)
        field.first.set_input_files(file)
        try:
            button.wait_for(timeout=wait)
            break
        except Timeout:
            continue
    button.click(timeout=60000)
    page.get_by_role("dialog").wait_for(state="hidden", timeout=60000)


def _open_project(page, path):
    opener = page.locator(".st-key-open_btn_main button:visible")
    _click_until(page, opener, page.locator("input[type=file]"))
    _open_file(page, page.locator("input[type=file]"), str(path),
               "Open project")


def _saved_settings(page, currency, board=None):
    """The settings file Save downloads, once it is the open project's.

    The Save window is drawn in the run its button asked for and in no
    other: a rerun the app starts by itself (the dashboards bridge
    acknowledging a write) closes it. That can happen between seeing the
    Download button and clicking it (Firefox, CI, 2026-12-09: the click
    then waited 30 s for a button that was gone), so a click that finds
    no button opens the window again.

    With ``board``, also once the project's dashboards are back from the
    browser: they are written there and read back after the project
    opens, and a Save window opened before that holds none yet (WebKit,
    CI, 2026-12-12, twice)."""
    from playwright.sync_api import TimeoutError as Timeout
    deadline = time.monotonic() + 150
    while True:
        dl = page.locator(".st-key-save_settings_dl button:visible, "
                          ".st-key-save_settings_dl a:visible")
        _click_until(page, page.locator(".st-key-save_btn button:visible"),
                     dl)
        try:
            with page.expect_download(timeout=30000) as got:
                dl.first.click(timeout=5000)
        except Timeout:
            assert time.monotonic() < deadline, page.locator(
                "body").inner_text()[-1500:]
            continue
        saved = json.loads(got.value.path().read_text(encoding="utf-8"))
        boards = [d.get("name") for d in (((saved.get("dashboards") or {})
                  .get("registry") or {}).get("dashboards") or [])]
        if saved["config"].get("currency") == currency and (
                board is None or board in boards):
            return saved
        assert time.monotonic() < deadline, saved
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)


def test_projects_keep_their_dashboards_through_storage_and_reload(
        page, tmp_path):
    """Open A (CAD, "First board"): its dashboards reach the browser's
    storage and survive a reload. Then open B (EUR, "Second board") on
    the same log: the settings Save downloads carry B's board, not A's
    (they did not before PR #253)."""
    _open_project(page, project_bundle(tmp_path, "CAD", "First board"))
    page.wait_for_function("k => localStorage.getItem(k) !== null",
                           arg=LOG_KEY, timeout=60000)
    a = _saved_settings(page, "CAD", "First board")
    assert a["dashboards"]["registry"]["dashboards"][0]["name"] == \
        "First board"
    page.keyboard.press("Escape")
    page.reload()
    page.wait_for_load_state("networkidle")
    stored = page.evaluate("k => localStorage.getItem(k)", LOG_KEY)
    assert stored and "First board" in stored, "storage lost on reload"
    _open_project(page, project_bundle(tmp_path, "EUR", "Second board"))
    b = _saved_settings(page, "EUR", "Second board")
    assert b["dashboards"]["registry"]["dashboards"][0]["name"] == \
        "Second board"


def test_a_tutorial_mission_starts_and_completes(page):
    """The tutorial (#293, #302): from the start page's invitation, a
    mission started in the Tutorial window opens the claims sample and
    shows in the purple strip above the view; it completes when the app
    detects its state (here: the map switched to the UCM notation), and
    the Tutorial button counts it."""
    invite = page.locator(".st-key-tut_main_invite button")
    invite.first.wait_for(timeout=120000)
    mission = page.locator('[class*="st-key-tut_m_ucm"] button')
    _click_until(page, invite, mission)
    mission.first.click()
    strip = page.locator(".st-key-tut_strip")
    strip.first.wait_for(timeout=240000)
    page.locator(".st-key-model_toolbar").first.wait_for(timeout=240000)
    assert "See the map as a Use Case Map" in strip.first.inner_text()
    done = strip.get_by_text("Mission complete")
    # By role and text: Streamlit's radio is not the same element from
    # one version to the next (1.57 and 1.68 differ), its label is.
    radio = page.locator(".st-key-model_toolbar label").filter(
        has=page.get_by_role("radio"))
    deadline = time.monotonic() + 240
    while not done.count():
        # A pick that lands while the app reruns is lost and leaves the
        # radio on UCM in the page (CI, 2026-12-11, all three engines):
        # wait for the app to be idle, and pick BPMN again first when UCM
        # already looks chosen.
        _idle(page)
        if done.count():
            break
        ucm = radio.filter(has_text="UCM").first
        if ucm.locator("input").is_checked():
            radio.filter(has_text="BPMN").first.click()
            _idle(page)
            ucm = radio.filter(has_text="UCM").first
        ucm.click()
        try:
            done.first.wait_for(state="attached", timeout=20000)
        except Exception:   # noqa: BLE001 - lost: pick again
            pass
        assert time.monotonic() < deadline, page.locator(
            "body").inner_text()[-1500:]
    counted = page.locator('[class*="st-key-tut_btn_wide"]', has_text="1 of")
    counted.first.wait_for(timeout=60000)


TUT_KEY = "pm4py-ucm:tutorial:v1"


def _close_window(page):
    """Close the open window with its own button, until it is gone. Not
    Escape: with the focus in an uploader or a popover it closes that, or
    nothing (Streamlit 1.68), and a first click may only close a popover."""
    dialog = page.get_by_role("dialog")
    close = page.locator('[data-testid="stDialog"] button[aria-label="Close"]')
    deadline = time.monotonic() + 60
    # A window closed in the instant its own rerun starts (after a load or
    # a reset inside it) can lose the app's run that closing asks for: what
    # it would have done then waits for the next click. A person takes
    # longer than that to reach the button.
    page.wait_for_timeout(1200)
    while dialog.count():
        _idle(page)
        try:
            close.first.click(timeout=5000)
        except Exception:   # noqa: BLE001 - closed meanwhile
            pass
        page.wait_for_timeout(800)
        assert time.monotonic() < deadline, "the window did not close"


def _open_tutorial(page, tab=None):
    invite = page.locator(".st-key-tut_main_invite button")
    invite.first.wait_for(timeout=120000)
    _idle(page)
    tabs = page.get_by_role("tab", name="My journey")
    _click_until(page, invite, tabs)
    if tab:
        tabs.first.click()


TUT_UPLOAD = '[class*="st-key-tut_upload_"] input[type="file"]'


def _progress_file(tmp_path):
    """A progress file with one mission done (*Rename an activity*)."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "web"))
    from ucm_app import tutorial as t
    state = t.new_state()
    t.start(state, "rename")
    assert t.refresh(state, {"has_log": True, "sample": t.SAMPLE,
                             "renamed": True}) == "rename"
    path = tmp_path / "pm4py-ucm-tutorial.progress"
    path.write_bytes(t.dump(state))
    return path


def test_tutorial_progress_loads_from_a_file_and_survives_a_reload(
        page, tmp_path):
    """The tutorial's progress (#299, #300): a progress file loaded under
    *My journey* adds its missions; the browser keeps them through a page
    reload; *Reset my progress…* forgets them there too."""
    path = _progress_file(tmp_path)

    count = page.locator(".st-key-tut_count")
    _open_tutorial(page, tab="My journey")
    assert "0 of" in count.first.inner_text()
    page.locator(TUT_UPLOAD).set_input_files(str(path))
    page.get_by_text("Loaded: 1 mission").first.wait_for(timeout=60000)
    count.filter(has_text="1 of").first.wait_for(timeout=60000)
    # Closing the window runs the app: the button counts the mission and
    # the browser keeps it. Once the window's own rerun is over: closing
    # it in the same instant can lose the app's run.
    _close_window(page)
    page.wait_for_function(
        "k => (localStorage.getItem(k) || '').startsWith('PM4Py-UCM')",
        arg=TUT_KEY, timeout=60000)
    page.get_by_text("You have done 1 of").first.wait_for(timeout=60000)

    page.reload()
    _open_tutorial(page, tab="My journey")
    count.filter(has_text="1 of").first.wait_for(timeout=60000)
    page.get_by_text("Reset my progress").first.click()
    page.locator(".st-key-tut_small_reset button").first.click()
    count.filter(has_text="0 of").first.wait_for(timeout=60000)
    _close_window(page)
    page.wait_for_function("k => localStorage.getItem(k) === null",
                           arg=TUT_KEY, timeout=60000)
    # Once the run that closing asks for is over: the browser's copy is
    # cleared by the window itself, before that.
    page.locator(".st-key-tut_invite").filter(
        has_not_text="You have done").first.wait_for(timeout=60000)


def test_a_tutorial_question_takes_a_wrong_then_the_right_answer(page):
    """A mission with a question (#294, #296): started from the Tutorial
    window, *Open the claims sample* waits for the sample; its question
    offers computed answers, a wrong one gets the hint, and the right one
    (the log's 5,600 cases) completes the mission."""
    _open_tutorial(page)
    page.locator('[class*="st-key-tut_m_open_sample"] button').first.click()
    strip = page.locator(".st-key-tut_strip")
    strip.get_by_text("Not detected yet").first.wait_for(timeout=60000)
    _open_claims(page)
    answers = strip.locator('[class*="st-key-tut_ans_open_sample_0_"] button')
    answers.first.wait_for(timeout=120000)
    labels = [a.inner_text().strip() for a in answers.all()]
    assert "5,600" in labels and 3 <= len(labels) <= 4, labels
    wrong = next(x for x in labels if x != "5,600")
    import re

    def exactly(text):
        return answers.filter(has_text=re.compile(
            rf"^\s*{re.escape(text)}\s*$"))

    _idle(page)
    _click_until(page, exactly(wrong),
                 strip.get_by_text(f"Good try, but it is not {wrong}."))
    assert "Here is a clue" in strip.first.inner_text()
    _idle(page)
    _click_until(page, exactly("5,600"),
                 strip.get_by_text("Mission complete"))
    # Why it counted, and why it matters.
    text = strip.first.inner_text()
    assert "you answered 5,600" in text and "Why it matters." in text
    assert "Open: 1 of 3" in text


def test_a_load_and_a_reset_are_kept_before_the_window_closes(page, tmp_path):
    """What the Tutorial window loads or resets reaches the browser's copy
    while the window is still open (release review, 2026-12-12): a page
    reloaded with the window open keeps a loaded file, and a reset stays a
    reset, also with the file still in the uploader."""
    path = _progress_file(tmp_path)
    count = page.locator(".st-key-tut_count")
    _open_tutorial(page, tab="My journey")
    page.locator(TUT_UPLOAD).set_input_files(str(path))
    page.get_by_text("Loaded: 1 mission").first.wait_for(timeout=60000)
    # Not closed: the window itself wrote it.
    page.wait_for_function(
        "k => (localStorage.getItem(k) || '').startsWith('PM4Py-UCM')",
        arg=TUT_KEY, timeout=60000)
    page.reload()
    _open_tutorial(page, tab="My journey")
    count.filter(has_text="1 of").first.wait_for(timeout=60000)

    # The file again, left in the uploader; then a reset.
    page.locator(TUT_UPLOAD).set_input_files(str(path))
    page.get_by_text("Loaded: nothing new").first.wait_for(timeout=60000)
    _idle(page)
    page.get_by_text("Reset my progress").first.click()
    page.locator(".st-key-tut_small_reset button").first.click()
    count.filter(has_text="0 of").first.wait_for(timeout=60000)
    page.wait_for_function("k => localStorage.getItem(k) === null",
                           arg=TUT_KEY, timeout=60000)
    _idle(page)
    assert "0 of" in count.first.inner_text()       # not loaded again
    page.reload()
    _open_tutorial(page, tab="My journey")
    _idle(page)
    assert "0 of" in count.first.inner_text()
    assert page.evaluate("k => localStorage.getItem(k)", TUT_KEY) is None


def test_a_mission_never_replaces_an_open_log_unasked(page):
    """A mission started while another log is open leaves that log alone
    (release review, 2026-12-12): the strip names it, says to save first,
    and only its button opens the claims sample."""
    other = page.locator(".st-key-start_open_RefundProcess button")
    other.first.wait_for(timeout=120000)
    _idle(page)
    # A table: the Open window asks about its columns first.
    go = page.locator(".st-key-open_cols_go button")
    _click_until(page, other, go, tries=10)
    _idle(page, timeout=120000)
    _click_until(page, go, page.locator(".st-key-model_toolbar"), tries=10)
    _idle(page, timeout=240000)
    opener = page.locator('[class*="st-key-tut_btn_"] button:visible')
    row = page.locator('[class*="st-key-tut_m_columns"] button')
    _click_until(page, opener, row)
    assert "RefundProcess" in page.get_by_role("dialog").first.inner_text()
    row.first.click()
    strip = page.locator(".st-key-tut_strip")
    strip.get_by_text("Opening the sample replaces it").first.wait_for(
        timeout=120000)
    _idle(page, timeout=240000)
    text = strip.first.inner_text()
    assert "RefundProcess" in text and "Save" in text
    assert "Detected" not in text           # nothing is checked on this log
    go = page.locator(".st-key-tut_go_sample button")
    import re
    _click_until(page, go, strip.get_by_text(re.compile("Detected: ")),
                 tries=8)
    _idle(page, timeout=240000)
    assert "replaces it" not in strip.first.inner_text()


def _save_download(page, kind):
    """What a Save download holds of the tutorial: ``(box ticked, whether
    the file has the progress)``, the box read just before the click."""
    import io
    import zipfile
    box = page.locator('[class*="st-key-save_tutorial"] input').first
    dl = page.locator(f".st-key-save_{kind}_dl button:visible, "
                      f".st-key-save_{kind}_dl a:visible")
    dl.first.wait_for(timeout=120000)
    _idle(page, timeout=120000)
    ticked = box.is_checked()
    with page.expect_download(timeout=60000) as got:
        dl.first.click()
    raw = got.value.path().read_bytes()
    if kind == "bundle":
        raw = zipfile.ZipFile(io.BytesIO(raw)).read("project.json")
    _idle(page, timeout=120000)
    return ticked, "tutorial" in json.loads(raw.decode("utf-8"))


def test_a_project_holds_tutorial_progress_only_while_its_box_is_ticked(
        page, tmp_path):
    """*Include my tutorial progress* in Save… (release recheck,
    2026-12-12): off by default; what a download holds follows the box as
    it shows, also in a window opened again after a save with the box
    ticked, whichever file is downloaded first."""
    path = _progress_file(tmp_path)
    _open_tutorial(page, tab="My journey")
    page.locator(TUT_UPLOAD).set_input_files(str(path))
    page.get_by_text("Loaded: 1 mission").first.wait_for(timeout=60000)
    for _ in range(3):
        # A window closed while its own run ends can be drawn once more.
        _close_window(page)
        _idle(page)
        page.wait_for_timeout(1000)
        if not page.get_by_role("dialog").count():
            break
    _open_claims(page)
    save = page.locator(".st-key-save_btn button:visible")
    box = page.locator('[class*="st-key-save_tutorial"] label')
    close = page.locator(".st-key-save_close button")

    def reopen():
        _idle(page, timeout=120000)
        _click_until(page, save, box)
        _idle(page, timeout=120000)

    def shut():
        _idle(page, timeout=120000)
        close.first.click()
        page.get_by_role("dialog").first.wait_for(state="hidden",
                                                  timeout=60000)

    reopen()
    assert _save_download(page, "settings") == (False, False)
    for first, second in (("settings", "bundle"), ("bundle", "settings")):
        box.first.click()
        _idle(page, timeout=120000)
        assert _save_download(page, "settings") == (True, True)
        assert _save_download(page, "bundle") == (True, True)
        shut()
        reopen()                            # a new window: the box is clear
        assert _save_download(page, first) == (False, False), first
        assert _save_download(page, second) == (False, False), second


def test_a_reset_in_one_tab_is_not_undone_by_another(page, app_url, tmp_path):
    """Two tabs of one browser (recheck, 2026-12-12): progress reset in
    the first is not written back by the second, which still held it,
    when something is edited there. The second tab forgets it too."""
    path = _progress_file(tmp_path)
    count = page.locator(".st-key-tut_count")
    _open_tutorial(page, tab="My journey")
    page.locator(TUT_UPLOAD).set_input_files(str(path))
    page.get_by_text("Loaded: 1 mission").first.wait_for(timeout=60000)
    page.wait_for_function(
        "k => (localStorage.getItem(k) || '').startsWith('PM4Py-UCM')",
        arg=TUT_KEY, timeout=60000)

    other = page.context.new_page()
    other.goto(app_url)
    _open_tutorial(other, tab="My journey")
    count2 = other.locator(".st-key-tut_count")
    count2.filter(has_text="1 of").first.wait_for(timeout=60000)

    _idle(page)
    page.get_by_text("Reset my progress").first.click()
    page.locator(".st-key-tut_small_reset button").first.click()
    count.filter(has_text="0 of").first.wait_for(timeout=60000)
    page.wait_for_function("k => localStorage.getItem(k) === null",
                           arg=TUT_KEY, timeout=60000)

    # The other tab still shows the mission. An edit there (the name)
    # runs its window: it learns of the reset and writes nothing back.
    _idle(other)
    name = other.locator(".st-key-tut_name input").first
    name.fill("Another tab")
    name.press("Enter")
    count2.filter(has_text="0 of").first.wait_for(timeout=60000)
    _idle(other)
    other.wait_for_timeout(2000)
    stored = page.evaluate("k => localStorage.getItem(k)", TUT_KEY)
    if stored:      # a name alone is not progress; a mission would be
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "web"))
        from ucm_app import tutorial as t
        assert not t.load(stored.encode("ascii"))["done"]
    other.close()
    page.reload()
    _open_tutorial(page, tab="My journey")
    _idle(page)
    assert "0 of" in count.first.inner_text()


def test_two_learners_at_once_do_not_see_each_other(browser, app_url,
                                                    tmp_path):
    """Two browsers on one server at the same time (#309): the tutorial's
    code is in a module that every session shares, so nothing of a learner
    may live in it. One works on the claims sample; the other first has no
    log, then the converted wide table. Each has its own question, log,
    learner and stored progress, and a reset in one leaves the other as
    it was. (Two tabs of one browser share its storage and test
    synchronisation; two contexts test separation.)"""
    import re
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "web"))
    from ucm_app import tutorial as t
    from tests.browser import test_tutorial_missions_playwright as missions

    def learner():
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000})
        p = ctx.new_page()
        p.goto(app_url)
        return ctx, p

    def stored(p):
        text = p.evaluate("k => localStorage.getItem(k)", TUT_KEY)
        return t.load(text.encode("ascii")) if text else None

    def wait_done(p, expected):
        """Until the browser's copy holds exactly these missions: a file
        is there from the first event on, before a mission is done."""
        deadline = time.monotonic() + 60
        while True:
            got = stored(p)
            if got is not None and sorted(got["done"]) == sorted(expected):
                return got
            assert time.monotonic() < deadline, got
            p.wait_for_timeout(250)

    def window(p, tab=None):
        """The Tutorial window, from the button beside Next steps (a log
        is open: the start page's invitation is not there)."""
        opener = p.locator('[class*="st-key-tut_btn_"] button:visible')
        opener.first.wait_for(timeout=120000)
        _idle(p)
        tabs = p.get_by_role("tab", name="My journey")
        _click_until(p, opener, tabs)
        if tab:
            tabs.first.click()

    def labels(strip, mission_id):
        buttons = strip.locator(
            f'[class*="st-key-tut_ans_{mission_id}_0_"] button')
        buttons.first.wait_for(timeout=120000)
        return [x.inner_text().strip() for x in buttons.all()]

    theirs_file = _progress_file(tmp_path)
    their_id = t.load(theirs_file.read_bytes())["learner"]
    ctx_a, a = learner()
    ctx_b, b = learner()
    try:
        # A starts a mission with a question; B opens its window meanwhile.
        _open_tutorial(a)
        a.locator('[class*="st-key-tut_m_open_sample"] button').first.click()
        strip_a = a.locator(".st-key-tut_strip")
        strip_a.get_by_text("Not detected yet").first.wait_for(timeout=60000)
        _open_tutorial(b, tab="My journey")
        count_b = b.locator(".st-key-tut_count")
        assert "0 of" in count_b.first.inner_text()
        assert not b.locator(".st-key-tut_strip").count()

        # B, with no log, loads someone's progress while A opens the sample.
        b.locator(TUT_UPLOAD).set_input_files(str(theirs_file))
        b.get_by_text("Loaded: 1 mission").first.wait_for(timeout=60000)
        _open_claims(a)
        asked_a = labels(strip_a, "open_sample")
        assert "5,600" in asked_a
        assert wait_done(b, ["rename"])["learner"] == their_id
        count_b.filter(has_text="1 of").first.wait_for(timeout=60000)
        assert not b.locator(".st-key-model_toolbar").count()
        assert not b.locator(".st-key-tut_strip").count()
        _close_window(b)

        # B opens another log, the converted wide table, with a question of
        # its own showing.
        missions._start(b, "wide_table")
        missions._convert_the_wide_table(b, "wide_table")
        strip_b = b.locator(".st-key-tut_strip")
        asked_b = labels(strip_b, "wide_table")
        wide = t.by_id("wide_table").questions[0].text
        assert wide in strip_b.first.inner_text()

        # A answers. Its progress is its own, under its own learner.
        _idle(a)
        _click_until(a, a.locator(
            '[class*="st-key-tut_ans_open_sample_0_"] button').filter(
                has_text=re.compile(r"^\s*5,600\s*$")),
            strip_a.get_by_text("Mission complete"))
        mine = wait_done(a, ["open_sample"])
        assert mine["learner"] != their_id

        # B runs again: still its own log, question and answers.
        window(b)
        _close_window(b)
        _idle(b)
        assert wide in strip_b.first.inner_text()
        assert "Mission complete" not in strip_b.first.inner_text()
        assert labels(strip_b, "wide_table") == asked_b
        assert wait_done(b, ["rename"])["learner"] == their_id

        # B resets; A keeps what it did, in the page and after a reload.
        window(b, tab="My journey")
        _idle(b)
        b.get_by_text("Reset my progress").first.click()
        b.locator(".st-key-tut_small_reset button").first.click()
        b.locator(".st-key-tut_count").filter(
            has_text="0 of").first.wait_for(timeout=60000)
        b.wait_for_function("k => localStorage.getItem(k) === null",
                            arg=TUT_KEY, timeout=60000)
        assert wait_done(a, ["open_sample"])["learner"] == mine["learner"]
        assert "Mission complete" in strip_a.first.inner_text()
        a.reload()
        _open_tutorial(a, tab="My journey")
        a.locator(".st-key-tut_count").filter(
            has_text="1 of").first.wait_for(timeout=60000)
        assert wait_done(a, ["open_sample"])["learner"] == mine["learner"]
        assert stored(b) is None
    finally:
        ctx_a.close()
        ctx_b.close()


def test_a_render_left_behind_cannot_undo_a_reset_after_another_tab(browser):
    """The tutorial bridge alone, in two tabs of one browser, its renders
    sent in a chosen order (review of #322). A reset in tab A; tab B then
    renders, sees the reset and writes nothing; a render of A left behind
    from before the reset must still be ignored. Kept for the whole
    browser, the mark of the last render acted on was replaced by B's,
    and A's old render wrote the progress back."""
    from pathlib import Path
    html = (Path(__file__).resolve().parents[2] / "web" / "tutorial_bridge"
            / "frontend" / "index.html").read_text(encoding="utf-8")
    ctx = browser.new_context()
    try:
        ctx.route("https://bridge.test/**", lambda route: route.fulfill(
            content_type="text/html",
            body=html if route.request.url.endswith("/component") else
            '<iframe src="/component"></iframe>'
            '<iframe src="/component"></iframe>'))
        tab_a, tab_b = ctx.new_page(), ctx.new_page()
        for tab in (tab_a, tab_b):
            tab.goto("https://bridge.test/")
            tab.wait_for_function("() => window.frames.length === 2")
        app_a, window_a, app_b = (tab_a.frames[1], tab_a.frames[2],
                                  tab_b.frames[1])

        def render(frame, session, seq, save="", clear_token=""):
            frame.evaluate(
                "args => window.dispatchEvent(new MessageEvent('message', "
                "{data: {type: 'streamlit:render', args}}))",
                dict(session=session, seq=seq, save=save, have=True,
                     clear_token=clear_token, reset_ack=""))
            return frame.evaluate("k => localStorage.getItem(k)", TUT_KEY)

        old = "PM4Py-UCM earlier progress"
        assert render(app_a, "A", 1, old) == old
        assert render(app_b, "B", 1, old) == old
        assert render(window_a, "A", 2, clear_token="reset1") is None
        assert render(app_a, "A", 1, old) is None    # left behind: ignored
        assert render(app_b, "B", 1, old) is None    # sees the reset
        assert render(app_a, "A", 1, old) is None    # and still ignored
        # What A does after its reset is kept, and B, told of the reset,
        # does not write its old progress over it.
        new = "PM4Py-UCM after the reset"
        assert render(app_a, "A", 3, new) == new
        assert render(app_b, "B", 1, old) == new
        # A reloaded is a new session in the same tab: it writes.
        assert render(app_a, "A2", 1, new + " again") == new + " again"
    finally:
        ctx.close()


def test_the_hand_over_case_file_asks_once_its_view_is_open(page):
    """*Who waits for whom?* started first thing: its button opens the
    Organisation view, and the first question is there without another
    click. (The hand-over network is mined by that view, further down the
    page than the mission's strip: the strip said the question could not
    be asked, and only Skip was left. The missions' journey did not see
    it, since an earlier mission had opened the view.)"""
    _open_tutorial(page)
    page.locator('[class*="st-key-tut_m_case_handover"] button').first.click()
    strip = page.locator(".st-key-tut_strip")
    go = page.locator(".st-key-tut_go_case_handover button")
    go.first.wait_for(timeout=240000)
    page.locator(".st-key-model_toolbar").first.wait_for(timeout=240000)
    _idle(page, timeout=240000)
    replay = page.locator(".st-key-replay_go button")
    if replay.is_visible():
        replay.click()
        replay.wait_for(state="hidden", timeout=240000)
        _idle(page, timeout=240000)
    _click_until(page, go, strip.get_by_text(
        "Detected: the Organisation view was opened"))
    # No click from here on.
    answers = strip.locator(
        '[class*="st-key-tut_ans_case_handover_0_"] button')
    answers.first.wait_for(timeout=120000)
    _idle(page, timeout=240000)
    assert 2 <= answers.count() <= 4
    assert "cannot ask this" not in strip.first.inner_text()


def test_enter_on_a_performer_highlights_it_as_a_click_does(browser,
                                                            monkeypatch):
    """The viewer's page by itself, on a two-performer network: Enter on
    the focused performer is a click without coordinates, and used to
    clear the highlight instead of setting it (the review of #327)."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "web"))
    from pm4py_ucm.algo.handover import (HandoverEdge, HandoverNetwork,
                                         PerformerStats)
    from pm4py_ucm.visualization.handover import handover_svg
    from playwright.sync_api import expect
    from ucm_app import ui

    net = HandoverNetwork(
        performers={p: PerformerStats(p, 3, 3) for p in ("Alice", "Bob")},
        edges={("Alice", "Bob"): HandoverEdge("Alice", "Bob", 3, 3)})
    pages = []
    monkeypatch.setattr(ui, "_embed_html",
                        lambda html, **kw: pages.append(html))
    ui._svg_viewer(handover_svg(net, node_urls=True), resizable=False,
                   label="Hand-over network")
    ctx = browser.new_context(viewport={"width": 800, "height": 700})
    try:
        p = ctx.new_page()
        p.set_content(pages[0])
        assert p.title() == "Hand-over network"
        link = p.locator("g.pm-perf a").first
        note = p.locator("#pm-hl-note")
        link.click()
        expect(note).to_be_visible()
        by_pointer = note.inner_text()
        link.click()
        expect(note).to_be_hidden()
        link.focus()
        link.press("Enter")
        expect(note).to_be_visible()
        assert note.inner_text() == by_pointer
        # A drag before it must not swallow the key either.
        link.press("Enter")
        expect(note).to_be_hidden()
        box = p.locator("#stage").bounding_box()
        p.mouse.move(box["x"] + 30, box["y"] + 30)
        p.mouse.down()
        p.mouse.move(box["x"] + 90, box["y"] + 80, steps=4)
        p.mouse.up()
        link.focus()
        link.press("Enter")
        expect(note).to_be_visible()
    finally:
        ctx.close()


def _card(page, panel, rule):
    """The button of a Next steps card in the panel ``panel`` (a view's or
    a window's), its expander opened first."""
    box = page.locator(f".st-key-guide_here_{panel}")
    box.first.wait_for(timeout=120000)
    button = page.locator(f".st-key-guide_here_{panel}_{rule} button")
    if not (button.count() and button.first.is_visible()):
        box.locator("summary").first.click()
    button.first.wait_for(timeout=30000)
    return button


def test_next_steps_under_a_view_can_set_what_the_rail_has_drawn(page):
    """*Decomposition…* under the Model view sets the rail's Decomposition
    box to Custom and opens the window. The box is drawn before the view:
    the card raised a Streamlit exception and nothing opened (the review
    of #327-#331; a test that drew the panel alone could not see it).
    Cancel puts the box back, Apply keeps Custom."""
    _open_claims(page)
    _idle(page, timeout=240000)
    window = page.get_by_role("dialog")
    error = page.locator('[data-testid="stException"]')
    box = page.locator(".st-key-cfg_decomp_preset")

    def chosen():
        # The box's label and its value: shown as text by one Streamlit,
        # as an input's value by another.
        return box.first.evaluate(
            "e => e.innerText + ' | ' + [...e.querySelectorAll('input')]"
            ".map(i => i.value).join(' ')")
    before = chosen()
    assert "Custom" not in before

    _click_until(page, _card(page, "Model", "decompose"),
                 window.get_by_text("Custom decomposition"))
    assert not error.count()
    window.locator(".st-key-decomp_cancel button").first.click()
    window.first.wait_for(state="detached", timeout=60000)
    _idle(page, timeout=240000)
    assert not error.count()
    assert chosen() == before

    _click_until(page, _card(page, "Model", "decompose"),
                 window.get_by_text("Custom decomposition"))
    window.locator(".st-key-decomp_apply button").first.click()
    window.first.wait_for(state="detached", timeout=60000)
    page.locator(".st-key-model_toolbar").first.wait_for(timeout=240000)
    _idle(page, timeout=240000)
    assert not error.count()
    assert "Custom" in chosen(), chosen()


def test_a_card_inside_a_window_leaves_it_for_another(page):
    """From **Filter the log…**, the card *Rename…* closes that window and
    opens the other, and the Filters window opens again afterwards as on
    a first opening."""
    _open_claims(page)
    _idle(page, timeout=240000)
    window = page.get_by_role("dialog")
    error = page.locator('[data-testid="stException"]')
    _click_until(page, page.locator(".st-key-open_filters button"),
                 window.locator(".st-key-fw_apply"))
    _click_until(page, _card(page, "filter", "rename"),
                 window.locator('[class*="st-key-guide_here_rename"]'))
    assert not window.locator(".st-key-fw_apply").count()
    assert not error.count()
    page.keyboard.press("Escape")
    window.first.wait_for(state="detached", timeout=60000)
    _idle(page, timeout=240000)
    _click_until(page, page.locator(".st-key-open_filters button"),
                 window.locator(".st-key-fw_apply"))
    assert not error.count()


def test_a_log_opened_again_keeps_its_performer_and_its_costs(page):
    """Three logs through the Open window in one session: roles only,
    resources only, and the first again. Each time the log's card names a
    performer attribute the log has, and the Model view sums its costs
    (5 events at 12.50). The third opening named the second log's
    attribute and showed no cost (the review of #339-#341)."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from test_v7_rail import _xes

    for n, who in enumerate(("role", "resource", "role")):
        _idle(page)
        opener = (".st-key-open_btn button:visible" if n
                  else ".st-key-open_btn_main button:visible")
        upload = page.locator('[role="dialog"] input[type=file]')
        _click_until(page, page.locator(opener), upload)
        upload.first.set_input_files(dict(
            name=f"{who}.xes", mimeType="application/xml",
            buffer=_xes(who)))
        page.get_by_role("button", name="Open log", exact=True).click(
            timeout=30000)
        page.get_by_role("dialog").wait_for(state="hidden", timeout=60000)
        page.locator(".pm-log__name").filter(
            has_text=f"{who}.xes").first.wait_for(timeout=60000)
        page.locator(".pm-log__chips").first.wait_for(timeout=60000)
        page.locator(".st-key-model_toolbar").first.wait_for(timeout=240000)
        _idle(page, timeout=240000)
        chips = page.locator(".pm-log__chips").first.inner_text()
        assert f"org:{who} ✓" in chips, (n, chips)
        assert page.get_by_text("Costs by performer — 62.50",
                                exact=False).count(), (n, who)



def test_a_click_inside_the_save_window_still_has_the_run_s_context(page):
    """The Save window is handed what its log export needs of the run
    that opened it (#314; it used to read a dictionary of the script). A
    click inside the window runs the window alone, again: the export is
    prepared there, from that context, and the window stays."""
    _open_claims(page)
    _idle(page, timeout=240000)
    window = page.get_by_role("dialog")
    error = page.locator('[data-testid="stException"]')
    prepare = window.locator(".st-key-logexp_prepare button")
    _click_until(page, page.locator(".st-key-save_btn button"), prepare)
    assert window.get_by_text(
        "The full log the model was mined from.").count()
    _idle(page)
    _click_until(page, prepare, window.locator(".st-key-logexp_xes"))
    assert not error.count()
    assert window.get_by_text(re.compile(r"[\d,]+ cases · [\d,]+ events\.")
                              ).count()
    # ... and the export check, switched on in the window, reads the same.
    toggle = window.locator(".st-key-save_export_check label")
    toggle.first.click()
    window.get_by_text("Export check", exact=False).first.wait_for(
        timeout=120000)
    assert not error.count()
    assert window.locator(".st-key-save_close").count()


def test_dashboards_of_the_original_log_are_not_shown_on_protected_data(
        page, tmp_path):
    """A board made on the log as it is, then the same log opened with the
    privacy step on: the board is not there (a filter of it could select
    the wrong people on pseudonyms), the view says this is a separate
    set, and the original board is still in the browser, under the
    file's own key."""
    from sessions import LogRef, ProjectDoc
    from sessions.io import save_bundle
    from tests.browser.conftest import LOG

    _open_project(page, project_bundle(tmp_path, "CAD", "Original board"))
    page.wait_for_function("k => localStorage.getItem(k) !== null",
                           arg=LOG_KEY, timeout=60000)
    assert "Original board" in page.evaluate(
        "k => localStorage.getItem(k)", LOG_KEY)

    protected = tmp_path / "protected.ucmproj.zip"
    protected.write_bytes(save_bundle(ProjectDoc(
        LogRef("upload", "cases.csv", "csv", "",
               ["case", "step", "end", "", ""]),
        {"active_view": "Dashboards", "filter_spec": [
            ["pseudonymise", [["cases", True], ["resources", True]]]]}),
        "cases.csv", LOG))
    # A new page load, as the journey above does between two projects:
    # the browser keeps its storage, the app starts with no log.
    page.reload()
    page.wait_for_load_state("networkidle")
    _open_project(page, protected)
    page.get_by_text("these dashboards are a separate set",
                     exact=False).first.wait_for(timeout=240000)
    _idle(page, timeout=240000)
    board = None
    deadline = time.monotonic() + 120
    while board is None and time.monotonic() < deadline:
        for frame in page.frames:
            try:
                if frame.locator("#pm-data").count():
                    board = frame
                    break
            except Exception:   # noqa: BLE001 - a rerun detached the frame
                continue
        page.wait_for_timeout(300)
    assert board is not None
    # The new set starts from the proposed Overview (the name is the
    # chosen entry of the page's dashboard picker).
    board.locator("option", has_text="Overview").first.wait_for(
        state="attached", timeout=60000)
    assert "Original board" not in board.locator("body").inner_text()
    # Kept, under the file's own key; the protected set is under another.
    assert "Original board" in page.evaluate(
        "k => localStorage.getItem(k)", LOG_KEY)
    keys = page.evaluate(
        "() => Object.keys(localStorage).filter(k => k.startsWith("
        "'pm4py-ucm:dash:'))")
    prefix = LOG_KEY[:-len(":set")]
    assert any(k.startswith(prefix + "-p") for k in keys) or all(
        "Original board" not in (page.evaluate(
            "k => localStorage.getItem(k)", k) or "")
        for k in keys if k != LOG_KEY)


# Nine cases: six by River, three (K6–K8) by someone really named
# Resource 1, the pseudonym the privacy step gives River (#353 recheck).
_NAMES_LOG = ("key,Ticket,step,end,worker,start\n" + "".join(
    f"K{i},T{i},{x},2026-03-02 {h}:30,"
    f"{'Resource 1' if i >= 6 else 'River'},2026-03-02 {h}:00\n"
    for i in range(9) for h, x in enumerate("AB" if i < 6 else "AX", 10))
).encode()


def _dashboard_frame(page):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        for frame in page.frames:
            try:
                if frame.locator(
                        'button[title^="Load a saved dashboard"]').count():
                    return frame
            except Exception:   # noqa: BLE001 - a rerun detached the frame
                continue
        page.wait_for_timeout(300)
    raise AssertionError("no dashboard page")


def _definition(page, frame):
    with page.expect_download(timeout=20000) as got:
        frame.locator('button[title^="Save this dashboard"]').first.click(
            timeout=10000)
    return got.value.path().read_bytes()


def _load_definition(page, frame, name, data):
    with page.expect_file_chooser() as chooser:
        frame.locator('button[title^="Load a saved dashboard"]').click()
    chooser.value.set_files(dict(name=name, mimeType="application/json",
                                 buffer=data))
    page.wait_for_timeout(900)
    return frame.locator("body").inner_text()


def test_a_definition_loads_only_on_the_data_it_was_made_on(page, tmp_path):
    """A definition saved on the original log, loaded on the same file
    under the privacy step, would select the cases of whoever got the
    pseudonym *Resource 1* (the recheck of f9ccaae: 6 of 9, River's). It
    is refused with the dashboard left as it was; so is a protected
    definition on the original log, and on another column mapping. One
    saved on the same protected data loads."""
    from sessions import LogRef, ProjectDoc
    from sessions.dashboards import wrap_registry
    from sessions.io import save_bundle

    def bundle(name, case, protect, board=None):
        config = {"active_view": "Dashboards"}
        if protect:
            config["filter_spec"] = [["pseudonymise", [
                ["cases", True], ["resources", True]]]]
        doc = ProjectDoc(LogRef("upload", "claims.csv", "csv", "",
                                [case, "step", "end", "", "worker", False,
                                 "start"]), config)
        if board:
            doc.dashboards = wrap_registry(board)
        path = tmp_path / f"{name}.ucmproj.zip"
        path.write_bytes(save_bundle(doc, "claims.csv", _NAMES_LOG))
        return path

    def show(path):
        page.reload()
        page.wait_for_load_state("networkidle")
        _open_project(page, path)
        page.wait_for_timeout(2000)
        _idle(page, timeout=240000)
        return _dashboard_frame(page)

    board = {"active": "d", "dashboards": [{
        "id": "d", "name": "Work", "filters": [
            {"field": "resource", "op": "is", "value": "Resource 1"}],
        "specs": [{"id": "w", "viz": "kpi", "metric": "duration",
                   "agg": "avg"}]}]}
    frame = show(bundle("original", "key", False, board))
    frame.get_by_text("3 of 9 cases", exact=False).first.wait_for(
        timeout=60000)
    original = _definition(page, frame)
    assert "dataScope" not in json.loads(original)

    frame = show(bundle("protected", "key", True))
    text = _load_definition(page, frame, "original.dashboard.json", original)
    assert "Dashboard unchanged" in text and "6 of 9" not in text, text
    frame.locator(".pm-scrim .pm-modal__close").dispatch_event("click")
    protected = json.loads(_definition(page, frame))
    assert protected["filters"] == [] and protected["dataScope"]
    # Nothing of the refused file reached the protected set's storage.
    # (The proposed Overview is written there only once changed.)
    stored = frame.evaluate(
        "() => Object.entries(localStorage).filter(([k]) => "
        "k.startsWith('pm4py-ucm:dash:') && k.includes('-p'))"
        ".map(([k, v]) => v)")
    assert not any("Resource 1" in v for v in stored), stored
    text = _load_definition(page, frame, "protected.dashboard.json",
                            json.dumps(protected).encode())
    assert "Loaded" in text and "Dashboard unchanged" not in text, text

    frame = show(bundle("original-again", "key", False))
    text = _load_definition(page, frame, "protected.dashboard.json",
                            json.dumps(protected).encode())
    assert "Dashboard unchanged" in text, text

    frame = show(bundle("other-mapping", "Ticket", True))
    text = _load_definition(page, frame, "protected.dashboard.json",
                            json.dumps(protected).encode())
    assert "Dashboard unchanged" in text, text


def test_a_permission_for_a_pseudonym_grants_no_one_behind_privacy(
        page, tmp_path):
    """#349 review (Codex's reproduction): in 37 cases River does A as a
    Clerk; the only permission for A names a resource literally called
    ``Resource 1``, absent from the log. Behind the privacy step River
    becomes ``Resource 1``, and that permission must not grant her: every
    A is a violation, as on the original log."""
    from sessions import LogRef, ProjectDoc
    from sessions.io import save_bundle

    rows = ["case,step,end,worker,start,role"]
    for n in range(1, 38):
        rows.append(f"c{n:03d},A,2026-03-02 10:{30 + n % 20},River,"
                    "2026-03-02 10:00,Clerk")
        rows.append(f"c{n:03d},B,2026-03-02 11:{30 + n % 20},Lake,"
                    "2026-03-02 11:00,Clerk")
    raw = ("\n".join(rows) + "\n").encode()
    config = {
        "active_view": "Organisation",
        "permissions": {"rows": [["A", "resource", "Resource 1"]]},
        "filter_spec": [["pseudonymise", [["resources", True],
                                          ["cases", True],
                                          ["roles", False]]]],
    }
    doc = ProjectDoc(LogRef("upload", "org.csv", "csv", "",
                            ["case", "step", "end", "role", "worker",
                             False, "start"]), config)
    path = tmp_path / "org.ucmproj.zip"
    path.write_bytes(save_bundle(doc, "org.csv", raw))
    _open_project(page, path)
    page.get_by_role("tab", name="Authorisation").first.click(
        timeout=120000)
    _idle(page)

    def metric(label):
        return (page.locator("[data-testid=stMetric]")
                .filter(has=page.get_by_text(label, exact=True))
                .first.locator("[data-testid=stMetricValue]").inner_text())

    assert metric("Checked events") == "37"
    assert metric("Violations") == "37"

    # Codex, round 3: Apply in the window comes back to this tab.
    page.get_by_role("button", name="Edit permissions…").first.click()
    _idle(page)
    page.get_by_role("button", name="Suggest roles from the log").first.click()
    _idle(page)
    page.get_by_role("button", name="Apply", exact=True).first.click()
    _idle(page)
    page.wait_for_selector(
        '[role=tab][aria-selected=true]:has-text("Authorisation")',
        timeout=60000)


def test_a_widget_saved_four_wide_fits_a_two_column_grid(page, tmp_path):
    """A widget's own size is an inline grid span. A heatmap saved four
    wide, on a page narrow enough for the two-column grid, made the grid
    add two columns sized to their content and squeezed the real ones to
    slivers (the suggested Bottlenecks dashboard, 2026-12-16). The span is
    capped at the grid's columns, and follows the page across the
    breakpoint."""
    from sessions import LogRef, ProjectDoc
    from sessions.dashboards import wrap_registry
    from sessions.io import save_bundle

    board = {"active": "d", "dashboards": [{
        "id": "d", "name": "Wide", "filters": [], "specs": [
            {"id": "k1", "viz": "kpi", "metric": "duration", "agg": "avg",
             "params": {}, "filter": [], "segment": {}},
            {"id": "k2", "viz": "kpi", "metric": "duration", "agg": "max",
             "params": {}, "filter": [], "segment": {}},
            {"id": "t", "viz": "table", "metric": "duration", "agg": "avg",
             "params": {}, "filter": [],
             "segment": {"rows": "activity", "cols": "resource"},
             "size": {"w": 4, "h": 2}}]}]}
    doc = ProjectDoc(LogRef("upload", "claims.csv", "csv", "",
                            ["key", "step", "end", "", "worker", False,
                             "start"]), {"active_view": "Dashboards"})
    doc.dashboards = wrap_registry(board)
    path = tmp_path / "wide.ucmproj.zip"
    path.write_bytes(save_bundle(doc, "claims.csv", _NAMES_LOG))

    def grid(frame):
        return frame.evaluate("""() => {
            const g = document.querySelector('.pm-grid');
            const cols = getComputedStyle(g).gridTemplateColumns
                .split(' ').map(parseFloat);
            const t = [...g.children].find(c => c.dataset.w);
            return {cols, inner: g.clientWidth, table: t &&
                    t.getBoundingClientRect().width};
        }""")

    for width, ncols in ((900, 2), (1900, 4)):
        page.set_viewport_size({"width": width, "height": 900})
        page.reload()
        page.wait_for_load_state("networkidle")
        _open_project(page, path)
        _idle(page, timeout=240000)
        # A rerun can replace the dashboards frame after it is found
        # ("Frame was detached", CI): find it again and read it again.
        for attempt in range(6):
            frame = _dashboard_frame(page)
            try:
                frame.locator(".pm-w[data-w]").first.wait_for(timeout=60000)
                page.wait_for_timeout(1000)
                g = grid(frame)
                frame_wide = frame.evaluate("() => window.innerWidth") > 900
                break
            except Exception:   # noqa: BLE001 - detached: try the new one
                if attempt == 5:
                    raise
                page.wait_for_timeout(2000)
                _idle(page, timeout=120000)
        assert len(g["cols"]) == (4 if frame_wide else 2), (width, g)
        assert max(g["cols"]) - min(g["cols"]) < 2, (width, g)
        # The table spans the whole grid, whichever the column count.
        assert g["table"] >= sum(g["cols"]) - 2, (width, g)


#: Keeps the dashboards bridge waiting (so its write too) until
#: ``__start``, then holds what it and the recent-projects bridge answer;
#: ``__release`` gives the page both in one tick, the recent projects' first.
_HOLD_ANSWERS = """
if (window === window.top) {
  const held = {}; let ready = null, started = false, holding = true;
  const pass = (m) => window.dispatchEvent(new MessageEvent('message', m));
  window.addEventListener('message', (e) => {
    if (!holding || !e.isTrusted || !e.data) return;
    const from = [...document.querySelectorAll('iframe')]
      .find((f) => f.contentWindow === e.source);
    const name = from && (from.src.match(/ucm_(recent|dashboards)_bridge/)
                          || [])[1];
    if (!name) return;
    const kept = { data: e.data, origin: e.origin, source: e.source };
    if (e.data.type === 'streamlit:setComponentValue') held[name] = kept;
    else if (e.data.type === 'streamlit:componentReady' && !started &&
             name === 'dashboards') ready = kept;
    else return;
    e.stopImmediatePropagation();
  }, true);
  window.__waiting = () => ready !== null;
  window.__start = () => { started = true; pass(ready); };
  window.__held = () => Object.keys(held).sort().join();
  window.__release = () => {
    holding = false;
    pass(held.recent);
    pass(held.dashboards);
  };
}
"""


def test_a_project_s_board_shows_when_two_bridges_answer_at_once(
        page, tmp_path):
    """Streamlit's page sends the answers of one tick as ONE request, for
    the fragment of the first. The dashboards bridge's "written" that came
    second reached the app without its fragment running, so the app never
    drew again a board drawn before the write: the project opened on the
    default Overview, for good (WebKit, CI, 2026-12-29). Here the
    bridge writes once the Overview is on screen, and the two answers
    arrive together."""
    page.add_init_script(_HOLD_ANSWERS)
    page.reload()
    page.wait_for_load_state("networkidle")
    from sessions import LogRef, ProjectDoc
    from sessions.dashboards import wrap_registry
    from sessions.io import save_bundle
    doc = ProjectDoc(LogRef("upload", "claims.csv", "csv", "",
                            ["key", "step", "end", "", "worker", False,
                             "start"]), {"active_view": "Dashboards"})
    doc.dashboards = wrap_registry({"active": "d", "dashboards": [
        {"id": "d", "name": "Saved board", "filters": [], "specs": [
            {"id": "w", "viz": "kpi", "metric": "duration",
             "agg": "avg"}]}]})
    path = tmp_path / "board.ucmproj.zip"
    path.write_bytes(save_bundle(doc, "claims.csv", _NAMES_LOG))
    _open_project(page, path)
    page.wait_for_function("() => window.__waiting()", timeout=120000)

    def board():
        try:
            return _dashboard_frame(page).evaluate(
                "() => { const s = document.querySelector('select');"
                " return s && s.selectedOptions[0].textContent.trim(); }")
        except Exception:   # noqa: BLE001 - a rerun detached the frame
            return None

    _dashboard_frame(page)
    _idle(page, timeout=120000)
    before = board()
    assert before == "Overview"
    page.evaluate("() => window.__start()")
    page.wait_for_function("() => window.__held() === 'dashboards,recent'",
                           timeout=30000)
    page.evaluate("() => window.__release()")
    deadline = time.monotonic() + 30
    while board() != "Saved board":
        assert time.monotonic() < deadline, (before, board())
        page.wait_for_timeout(300)


def test_a_raw_log_after_a_protected_project_is_not_called_protected(
        page, tmp_path):
    """Codex's review of #357: opening a raw log from the Dashboards view of
    a protected project kept the project's filters for that run, so the
    page said "The privacy step is on" while *Export* wrote the raw names.
    The raw log's export has its names, and the page must not promise
    pseudonyms."""
    from sessions import LogRef, ProjectDoc
    from sessions.io import save_bundle
    from test_v7_rail import _xes
    from test_v7_projects import CSV, COLS

    path = tmp_path / "a.ucmproj.zip"
    path.write_bytes(save_bundle(ProjectDoc(
        LogRef("upload", "a.csv", "csv", "", COLS),
        {"active_view": "Dashboards", "filter_spec": [
            ["pseudonymise", [["resources", True], ["cases", True]]]]}),
        "a.csv", CSV))
    _open_project(page, path)
    banner = page.get_by_text("The privacy step is on: these dashboards",
                              exact=False)
    banner.first.wait_for(timeout=60000)
    _idle(page)
    upload = page.locator('[role="dialog"] input[type=file]')
    _click_until(page, page.locator(".st-key-open_btn button:visible"),
                 upload)
    _open_file(page, upload, dict(
        name="other.xes", mimeType="application/xml",
        buffer=_xes("resource")), "Open log")
    page.locator(".pm-log__name").filter(has_text="other.xes").first.wait_for(
        timeout=60000)
    _idle(page, timeout=60000)
    page.wait_for_timeout(1500)
    frame = _dashboard_frame(page)
    assert '"Amy"' in frame.locator("#pm-data").text_content()
    with page.expect_download(timeout=15000) as dl:
        frame.locator('button[title^="This dashboard alone"]').click()
    assert '"resources":["Amy"]' in dl.value.path().read_text(
        encoding="utf-8")
    assert not banner.count(), (
        "the export holds Amy while the page promises pseudonyms")
