"""Every mission and case file of the tutorial, played in a browser (#302).

One browser session goes through the whole catalogue of
``ucm_app.tutorial``: each test starts one mission from the Tutorial
window, does in the app what the mission asks (a filter, a rename, a
split, a save…), answers its questions and waits for *Mission complete*.
The tests share the session and run in the order of :data:`ORDER`: the
missions on the claims sample first, those that change the log after the
ones that only read it, and the two on the wide table last.

A question is answered by trying its options until the app accepts one:
that the accepted one is right is the unit tests' business
(``tests/test_tutorial.py``), which compute it from the sample. Here the
point is that a learner *can* complete every mission, in every engine.

The last test holds :data:`ORDER` to the catalogue: a new mission needs a
journey.
"""
import json
import os
import re
import time

import pytest

from tests.browser.conftest import ENGINE
from tests.browser.test_journeys_playwright import _click_until, _idle

pytestmark = pytest.mark.skipif(ENGINE == "safari",
                                reason="Safari runs test_journeys_safari.py")

from ucm_app import tutorial as t  # noqa: E402  (conftest puts web/ on the path)


@pytest.fixture(scope="module")
def browser():
    pw_api = pytest.importorskip("playwright.sync_api")
    with pw_api.sync_playwright() as pw:
        opts = {}
        if os.environ.get("BROWSER_CHANNEL"):
            opts["channel"] = os.environ["BROWSER_CHANNEL"]
        b = getattr(pw, ENGINE).launch(**opts)
        yield b
        b.close()


@pytest.fixture(scope="module")
def page(browser, app_url):
    """One page for the whole module: the missions build on each other."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 1000},
                              accept_downloads=True)
    p = ctx.new_page()
    p.goto(app_url)
    yield p
    ctx.close()


# ---- helpers ------------------------------------------------------------------

def _strip(page):
    return page.locator(".st-key-tut_strip")


def _start(page, mission_id):
    """Start a mission from the Tutorial window; its strip shows."""
    m = t.by_id(mission_id)
    opener = page.locator(
        '[class*="st-key-tut_btn_"] button:visible, '
        ".st-key-tut_main_invite button:visible")
    opener.first.wait_for(timeout=120000)
    row = page.locator(f'[class*="st-key-tut_m_{mission_id}"] button')
    _idle(page)
    _click_until(page, opener, row)
    row.first.click()
    _strip(page).get_by_text(m.title, exact=True).first.wait_for(
        timeout=240000)
    page.get_by_role("dialog").first.wait_for(state="hidden", timeout=60000)
    _idle(page, timeout=240000)


def _go(page, mission_id, appears):
    """The mission's own button in the strip, until ``appears`` shows."""
    _idle(page, timeout=240000)
    _click_until(page, page.locator(f".st-key-tut_go_{mission_id} button"),
                 appears)


def _go_view(page, mission_id):
    """The mission's button when it opens a view: it leaves the strip once
    that view is the open one."""
    go = page.locator(f".st-key-tut_go_{mission_id} button")
    deadline = time.monotonic() + 120
    while go.count():
        _idle(page, timeout=240000)
        try:
            go.first.click(timeout=5000)
        except Exception:   # noqa: BLE001 - gone meanwhile
            pass
        page.wait_for_timeout(1500)
        assert time.monotonic() < deadline, _strip(page).first.inner_text()
    _idle(page, timeout=240000)


def _complete(page, mission_id, timeout=240000):
    m = t.by_id(mission_id)
    done = _strip(page).get_by_text("Mission complete")
    done.first.wait_for(timeout=timeout)
    assert m.title in _strip(page).first.inner_text()


def _solve(page, mission_id, expected=()):
    """Answer the mission's questions, then wait for its completion. An
    ``expected`` answer is clicked directly and must be accepted; any other
    question is answered by trying its options in turn."""
    m = t.by_id(mission_id)
    strip = _strip(page)
    done = strip.get_by_text("Mission complete")
    for i, _q in enumerate(m.questions):
        box = f'[class*="st-key-tut_ans_{mission_id}_{i}_"]'
        answers = strip.locator(f"{box} button")
        answers.first.wait_for(timeout=240000)
        solved = strip.locator(f'{box}[class*="-right"]').or_(done)
        labels = [a.inner_text().strip() for a in answers.all()]
        assert 2 <= len(labels) <= 4, (mission_id, i, labels)
        want = expected[i] if i < len(expected) else None
        tries = [want] if want else labels
        assert want is None or want in labels, (mission_id, labels)
        for label in tries:
            one = answers.filter(has_text=re.compile(
                rf"^\s*{re.escape(label)}\s*$"))
            wrong = strip.get_by_text(f"it is not {label}.")
            for _attempt in range(5):
                # Never while the app runs (it may be mining again after a
                # filter): a click then restarts the run and is lost.
                _idle(page, timeout=300000)
                if solved.count() or wrong.count():
                    break
                try:
                    one.first.click(timeout=5000)
                except Exception:   # noqa: BLE001 - a rerun took the button
                    pass
                page.wait_for_timeout(700)
            if solved.count():
                break
        assert solved.count(), (mission_id, i, labels,
                                strip.first.inner_text())
    _complete(page, mission_id)


def _dialog(page):
    return page.get_by_role("dialog")


def _apply_filters(page):
    _idle(page)
    page.locator(".st-key-fw_apply button").first.click()
    _dialog(page).first.wait_for(state="hidden", timeout=120000)


# ---- the missions, one journey each -------------------------------------------

def play_open_sample(page):
    _start(page, "open_sample")
    assert "Not detected yet" in _strip(page).first.inner_text()
    sample = page.locator(".st-key-start_open_ClaimsPaymentLog button")
    _idle(page)
    _click_until(page, sample, page.locator(".st-key-model_toolbar"), tries=10)
    _solve(page, "open_sample", expected=("5,600",))


def play_questions_only(mission_id, expected=()):
    """A mission whose state already holds on the open sample: its
    questions are what is left. ``expected``: the answers known for the
    sample as it opens (the unit tests compute the others)."""
    def play(page):
        _start(page, mission_id)
        _solve(page, mission_id, expected=expected)
    return play


def play_view(mission_id, view_marker):
    """A mission that asks for a view: its button opens it."""
    def play(page):
        _start(page, mission_id)
        _idle(page, timeout=240000)
        if "Not detected yet" in _strip(page).first.inner_text():
            _go_view(page, mission_id)
        _solve(page, mission_id)
    return play


def play_ucm(page):
    _start(page, "ucm")
    _go_view(page, "ucm")
    page.locator(".st-key-model_toolbar").first.wait_for(timeout=240000)
    radio = page.locator(".st-key-model_toolbar label").filter(
        has=page.get_by_role("radio"))
    done = _strip(page).get_by_text("Mission complete")
    deadline = time.monotonic() + 240
    while not done.count():
        _idle(page, timeout=240000)
        if done.count():
            break
        ucm = radio.filter(has_text="UCM").first
        if ucm.locator("input").is_checked():
            radio.filter(has_text="BPMN").first.click()
            _idle(page, timeout=240000)
            ucm = radio.filter(has_text="UCM").first
        ucm.click()
        try:
            done.first.wait_for(state="attached", timeout=20000)
        except Exception:   # noqa: BLE001 - lost: pick again
            pass
        assert time.monotonic() < deadline
    _complete(page, "ucm")


def play_save(page):
    _start(page, "save")
    dl = page.locator(".st-key-save_settings_dl button:visible, "
                      ".st-key-save_settings_dl a:visible")
    _go(page, "save", dl)
    with page.expect_download(timeout=60000):
        dl.first.click()
    page.locator(".st-key-save_close button").first.click()
    _complete(page, "save")


def play_rename(page, tmp_path_factory):
    _start(page, "rename")
    upload = page.locator('.st-key-rename_dialog_upload input[type="file"]')
    _go(page, "rename", upload)
    mapping = tmp_path_factory.mktemp("rename") / "rename.json"
    mapping.write_text(json.dumps({"Inform Customer": "Tell the customer"}),
                       encoding="utf-8")
    upload.first.set_input_files(str(mapping))
    _dialog(page).get_by_text("1 activity currently mapped").first.wait_for(
        timeout=60000)
    _dialog(page).get_by_role("button", name="Apply", exact=True).click()
    _complete(page, "rename")


def play_variants(page):
    _start(page, "variants")
    share = page.locator(".st-key-fw_vpct input")
    _go(page, "variants", share)
    share.first.fill("80")                  # the variants of 80 % of the cases
    share.first.press("Enter")
    _dialog(page).get_by_text(re.compile(
        r"ranks 1–\d{1,2} cover")).first.wait_for(timeout=60000)
    _apply_filters(page)
    _complete(page, "variants")


def play_pseudonymise(page):
    _start(page, "pseudonymise")
    toggle = page.locator(".st-key-fw_priv_on label")
    _go(page, "pseudonymise", toggle)
    toggle.first.click()
    _idle(page)
    _apply_filters(page)
    # Case IDs and resources only: the map's performers are roles, still
    # named. The mission waits.
    _idle(page, timeout=300000)
    text = _strip(page).first.inner_text()
    assert "Not detected yet" in text and "Mission complete" not in text
    roles = page.locator(".st-key-fw_priv_roles label")
    _go(page, "pseudonymise", roles)
    roles.first.click()
    _idle(page)
    _apply_filters(page)
    _complete(page, "pseudonymise")
    assert "the performers on the map are pseudonyms" in _strip(
        page).first.inner_text()


def play_noise(page):
    _start(page, "noise")
    # By role: a div in one Streamlit, a (hidden) range input in another.
    slider = page.locator(".st-key-cfg_noise").get_by_role("slider")
    done = _strip(page).get_by_text("Mission complete")
    steps = 0
    for _ in range(6):                      # 0.20 down to 0, one step at a time
        _idle(page, timeout=300000)
        if done.count():
            break
        slider.first.wait_for(state="attached", timeout=60000)
        slider.first.focus()
        page.keyboard.press("ArrowLeft")
        steps += 1
        page.wait_for_timeout(1500)
    _complete(page, "noise", timeout=300000)
    # Back to the threshold it had: the missions that follow mine again,
    # and a model that keeps every rare path is slow to mine and to draw.
    for _ in range(steps):
        _idle(page, timeout=300000)
        slider.first.focus()
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(1500)
    _idle(page, timeout=300000)


def play_dashboard(page):
    _start(page, "dashboard")
    _go_view(page, "dashboard")
    _suggest_a_dashboard(page)
    # The dashboard lives in the browser: "Check again" has the app look.
    _idle(page)
    check = page.locator(".st-key-tut_small_check button")
    _click_until(page, check, _strip(page).get_by_text("Mission complete"),
                 tries=8)
    _complete(page, "dashboard")
    # Played again: the dashboard that exists is not this mission's work.
    _start(page, "dashboard")
    _go_view(page, "dashboard")
    for _ in range(2):
        _idle(page, timeout=240000)
        check.first.click()
        page.wait_for_timeout(2500)
    _idle(page, timeout=240000)
    text = _strip(page).first.inner_text()
    assert "Not detected yet" in text and "Mission complete" not in text
    _suggest_a_dashboard(page)              # one more
    _idle(page)
    _click_until(page, check, _strip(page).get_by_text("Mission complete"),
                 tries=8)
    _complete(page, "dashboard")


def _suggest_a_dashboard(page):
    """In the Dashboards view (an island in a frame): ✦ Suggest, then keep
    the first proposal."""
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        for f in page.frames:
            if f == page.main_frame:
                continue
            try:
                btn = f.get_by_role("button", name=re.compile("Suggest"))
                if not btn.count():
                    continue
                btn.first.click()
                keep = f.locator("button.pm-btn", has_text=re.compile(
                    r"^Add$"))
                keep.first.wait_for(timeout=15000)
                keep.first.click()
                return
            except Exception:   # noqa: BLE001 - a rerun detached the frame
                continue
        page.wait_for_timeout(500)
    raise AssertionError("no Suggest button in the Dashboards view")


def play_case_split(page):
    _start(page, "case_split")
    cancel = page.locator(".st-key-split_dlg_cancel button")
    _go(page, "case_split", cancel)         # opening it runs the advisor
    cancel.first.click()
    _dialog(page).first.wait_for(state="hidden", timeout=60000)
    _solve(page, "case_split")


def play_split(page):
    _start(page, "split")
    apply = page.locator(".st-key-split_dlg_apply button")
    _go(page, "split", apply)
    # The advisor suggests no split on this log, so the choice is (none):
    # take the channel, the mission's own example (three values).
    _dialog(page).locator('[data-testid="stSelectbox"]').first.click()
    page.get_by_role("option", name=re.compile("^Channel")).first.click()
    _dialog(page).get_by_text("1 change not applied yet").first.wait_for(
        timeout=60000)
    _idle(page)
    apply.first.click()
    _complete(page, "split", timeout=480000)


def play_case_clock(page):
    """Business calendar… › the preset of weekdays › Apply, then Durations
    on Working time in the rail."""
    _start(page, "case_clock")
    apply = page.locator(".st-key-cal_apply button")
    _go(page, "case_clock", apply)
    _dialog(page).get_by_role("button", name="Use it").first.click()
    _idle(page, timeout=120000)
    apply.first.click(timeout=120000)
    _dialog(page).first.wait_for(state="hidden", timeout=120000)
    _idle(page, timeout=240000)
    working = page.locator(".st-key-cfg_clock").get_by_text(
        "Working time", exact=True)
    detected = _strip(page).get_by_text(
        "durations are counted on the working clock")
    _click_until(page, working, detected)
    # The first answer is the notebook's: 2 working hours.
    _solve(page, "case_clock", ("2 h",))


def play_wide_table(page):
    _start(page, "wide_table")
    _convert_the_wide_table(page, "wide_table")
    _solve(page, "wide_table")


def _convert_the_wide_table(page, mission_id):
    """Open… › the ClaimsWide sample › its wide-table step › Open log."""
    go = page.locator(".st-key-open_go button")
    _go(page, mission_id, go)
    page.locator(".st-key-open_sample label").filter(
        has_text="ClaimsWide").first.click()
    _idle(page)
    go.first.click()
    convert = page.locator(".st-key-open_wide_go button")
    convert.first.wait_for(timeout=120000)
    _idle(page, timeout=120000)
    # The sample comes with its layout (which columns are milestones).
    _dialog(page).get_by_role("button", name=re.compile(
        "Use the layout saved with this sample")).first.click()
    _idle(page, timeout=120000)
    convert.first.click(timeout=120000)     # enabled once the check passes
    # The click can be lost: seen three times in Firefox with two sessions
    # on one server (#338). The diagnostic added there showed the app
    # idle and the window still on this step, so the click started no
    # run; it is the known kind (#282), not an opening that never ends.
    # Click again while the step is still showing, as a person would.
    for _ in range(3):
        try:
            _dialog(page).first.wait_for(state="hidden", timeout=30000)
            return
        except Exception:   # noqa: BLE001 - still there: look and retry
            pass
        if not (convert.count() and convert.first.is_visible()):
            break           # the step is gone: the opening is under way
        _idle(page, timeout=120000)
        try:
            convert.first.click(timeout=10000)
        except Exception:   # noqa: BLE001 - it closed meanwhile
            pass
    try:
        _dialog(page).first.wait_for(state="hidden", timeout=120000)
    except Exception as exc:    # noqa: BLE001 - say what the window shows
        shown = _dialog(page).first.inner_text()[-600:]
        state = page.locator('[data-testid="stApp"]').first.get_attribute(
            "data-test-script-state")
        raise AssertionError(
            f"the Open window did not close (app: {state}); it shows: "
            f"{shown!r}") from exc


def play_case_wide(page):
    _start(page, "case_wide")
    _idle(page, timeout=240000)
    if "Not detected yet" in _strip(page).first.inner_text():
        _convert_the_wide_table(page, "case_wide")
    _solve(page, "case_wide")


#: The order of play, and each mission's journey.
ORDER = (
    ("open_sample", play_open_sample),
    ("columns", play_questions_only("columns", ("org:role",))),
    ("read_map", play_questions_only("read_map", ("4,990",))),
    ("maps", play_questions_only("maps")),
    ("slowest", play_view("slowest", None)),
    ("price", play_view("price", None)),
    ("case_slow", play_view("case_slow", None)),
    ("case_cost", play_view("case_cost", None)),
    ("performers", play_view("performers", None)),
    ("case_handover", play_view("case_handover", None)),
    ("scenarios", play_view("scenarios", None)),
    ("case_unfit", play_view("case_unfit", None)),
    ("ucm", play_ucm),
    ("save", play_save),
    ("dashboard", play_dashboard),
    ("rename", play_rename),
    ("variants", play_variants),
    ("pseudonymise", play_pseudonymise),
    ("noise", play_noise),
    ("family", play_view("family", None)),
    ("case_split", play_case_split),
    ("split", play_split),
    ("case_clock", play_case_clock),
    ("wide_table", play_wide_table),
    ("case_wide", play_case_wide),
)


#: While working on one journey: ``PM4PY_UCM_TUT_FROM=<mission id>`` plays
#: from that mission on (starting a mission opens the claims sample).
_FROM = os.environ.get("PM4PY_UCM_TUT_FROM", "")
_PLAYED = ORDER[[m for m, _ in ORDER].index(_FROM):] if _FROM else ORDER


#: The missions completed in this session.
_DONE = {}


@pytest.mark.parametrize("mission_id,play", _PLAYED,
                         ids=[m for m, _ in _PLAYED])
def test_mission(page, tmp_path_factory, mission_id, play):
    import inspect
    # What the Tutorial button counts now (nothing done: no count), so
    # that one mission can be run alone.
    button = page.locator('[class*="st-key-tut_btn_"]')
    before = 0
    if button.count():
        got = re.search(r"(\d+) of \d+", button.first.inner_text())
        before = int(got.group(1)) if got else 0
    replay = before and _DONE.get(mission_id)
    if "tmp_path_factory" in inspect.signature(play).parameters:
        play(page, tmp_path_factory)
    else:
        play(page)
    # The window counts it: one more than before, exactly.
    done = before if replay else before + 1
    _DONE[mission_id] = True
    counted = page.locator('[class*="st-key-tut_btn_"]').filter(
        has_text=re.compile(rf"\b{done} of {len(t.ALL)}\b"))
    counted.first.wait_for(timeout=60000)


def test_every_mission_has_a_journey():
    assert sorted(m for m, _ in ORDER) == sorted(m.id for m in t.ALL)
