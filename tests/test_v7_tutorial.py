"""The tutorial's facts in the real V7 app (Streamlit's test harness, #306).

What a table of inputs cannot hold: the order of a run. The facts are
computed first, from the session as the run found it; the tick then takes
in the progress an opened project carried, evaluates, and keeps the facts
for the strip and the answer buttons (``_tut_facts_last``). These tests
were written against 0.10.0rc7 and did not change when the facts became
:func:`ucm_app.tutorial.facts`.

Needs Streamlit and the app's requirements: CI runs this file in the
``v7-app`` job.
"""
import sys
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from sessions import LogRef, ProjectDoc  # noqa: E402
from sessions.io import load, save_bundle  # noqa: E402
from ucm_app import tutorial as t  # noqa: E402
from ucm_app.tutorial_catalogue import _fit_counts  # noqa: E402

APP = ROOT / "web" / "ucm_app" / "app.py"
COLS = ["case", "step", "end", "", "worker", False, "start"]
WHO = {"A": "River", "B": "Lake", "C": "Hill", "X": "Pond"}
# 37 cases: the usual path, a short one, and a rare one (2 cases through X)
# that *Infrequent paths* removes.
TRACES = ((("A", "B", "C"), 30), (("A", "B"), 5), (("A", "X", "C"), 2))
LISTS = ("tut_slowest", "tut_frequent", "tut_performers")


def _csv() -> bytes:
    rows, n = ["case,step,end,worker,start"], 0
    for trace, k in TRACES:
        for _ in range(k):
            n += 1
            for i, a in enumerate(trace):
                rows.append(f"c{n:03d},{a},2026-03-02 1{i}:{30 + n % 20},"
                            f"{WHO[a]},2026-03-02 1{i}:00")
    return ("\n".join(rows) + "\n").encode()


def _app():
    return AppTest.from_file(str(APP), default_timeout=300)


def _run(at):
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _open(at, config=None, tutorial=None, data=None, cols=None):
    """Open the log (``data``, else the 37 cases) as a project, as the
    Open window does, and run."""
    doc = ProjectDoc(LogRef("upload", "cases.csv", "csv", "", cols or COLS),
                     config or {})
    loaded, (name, payload) = load(save_bundle(doc, "cases.csv",
                                               data or _csv()))
    pending = dict(config=loaded.config, log_bytes=payload, log_name=name,
                   log_source="upload", csv_columns=loaded.log.csv_columns)
    if tutorial is not None:
        pending["tutorial"] = t.dump(tutorial).decode("ascii")
    at.session_state["pending_project"] = pending
    return _run(at)


def _facts(at):
    return dict(at.session_state["_tut_facts_last"])


def _has(at, key):
    return key in at.session_state


def _goto(at, view):
    at.session_state["goto_view"] = view
    return _run(at)


def _saved_progress():
    """Progress as a project carries it: what was done, not what runs."""
    s = t.new_state()
    t.start(s, "variants")
    s["done"]["variants"] = "2026-12-01T00:00:00+00:00"
    return s


# ---- no log, and a log ---------------------------------------------------------

def test_with_no_log_the_facts_say_only_that():
    at = _run(_app())
    assert _facts(at) == {"has_log": False}
    assert not _has(at, "_tut_views") and not _has(at, "_tut_dash")
    assert not _has(at, "_tut")


@pytest.fixture(scope="module")
def plain():
    at = _open(_app())
    first = _facts(at)
    _goto(at, "Scenarios")
    return at, first, _facts(at)


def test_a_log_alone_starts_no_progress_and_asks_for_no_list(plain):
    at, first, _ = plain
    assert not _has(at, "_tut") and not _has(at, "_tut_dash")
    assert first["has_log"] and first["log_name"] == "cases.csv"
    assert first["sample"] == ""
    assert first["ever_saved"] is False
    assert first["variant_top"] is False
    assert first["privacy_performers"] is False
    assert "dashboards_before" not in first
    assert not [k for k in first if k.startswith("tut_")]


def test_every_case_replayed_the_two_counts_are_the_log_s(plain):
    _, first, _ = plain
    assert (first["n_cases"], first["fit_total"], first["fit_cases"]) == (
        37, 37, 32)
    assert first["n_unfit"] == 5


def test_the_view_a_run_shows_is_seen_in_that_run(plain):
    at, first, second = plain
    assert first["views_seen"] == ("Model",)
    assert second["views_seen"] == ("Model", "Scenarios")
    # Kept per log, apart from what Next steps has seen.
    assert at.session_state["_tut_views"] == {
        at.session_state["log_hash"]: {"Model", "Scenarios"}}


def test_a_replay_on_fewer_cases_than_the_filtered_log():
    at = _open(_app(), {"prune_min_cases": 3, "prune_drop_cases": True})
    f = _facts(at)
    # The log keeps its 37 cases; the map was mined and replayed on 35.
    assert (f["n_cases"], f["fit_total"], f["fit_cases"]) == (37, 35, 30)
    assert f["n_unfit"] == 5
    assert f["fit_ratio"] == pytest.approx(30 / 35)
    assert _fit_counts(f) == (35, 30)


# ---- a project that carries progress -------------------------------------------

def test_a_project_s_progress_reaches_a_fresh_session_after_the_facts():
    at = _open(_app(), tutorial=_saved_progress())
    # The run that opened it: the facts were computed before the tick took
    # the progress in, and a progress file names no running mission.
    state = at.session_state["_tut"]
    assert list(state["done"]) == ["variants"]
    assert state["active"] is None
    assert not _has(at, "_tut_pending")
    assert not [k for k in _facts(at) if k.startswith("tut_")]
    # The run after: still no running mission, so still no list.
    _run(at)
    assert at.session_state["_tut"]["active"] is None
    assert not [k for k in _facts(at) if k.startswith("tut_")]


def test_a_project_s_progress_is_taken_in_between_the_facts_and_the_check(
        monkeypatch):
    """The order itself: the outcomes above would be the same if the
    progress were taken in first (a progress file names no running
    mission, and a merge keeps the one that runs)."""
    calls = []

    def trace(name):
        original = getattr(t, name)

        def traced(*args, **kwargs):
            # Not the browser's copy, which the bridge takes in on its own.
            if not (name == "adopt" and kwargs.get("own")):
                calls.append(name)
            return original(*args, **kwargs)
        monkeypatch.setattr(t, name, traced)

    for name in ("facts", "adopt", "refresh"):
        trace(name)
    at = _open(_app(), tutorial=_saved_progress())
    assert list(at.session_state["_tut"]["done"]) == ["variants"]
    assert calls[:3] == ["facts", "adopt", "refresh"], calls


def test_the_learner_s_own_project_keeps_the_mission_that_runs():
    saved = _saved_progress()
    mine = dict(t.new_state(), learner=saved["learner"])
    t.start(mine, "slowest")
    at = _app()
    at.session_state["_tut"] = mine
    _open(at, tutorial=saved)
    # A mission with questions was running when the facts were computed:
    # the lists are there in the very run that opened the project.
    state = at.session_state["_tut"]
    assert state["active"] == "slowest"
    assert list(state["done"]) == ["variants"]
    for key in LISTS:
        assert _facts(at)[key], key
    _run(at)
    assert at.session_state["_tut"]["active"] == "slowest"
    for key in LISTS:
        assert _facts(at)[key], key


def test_someone_else_s_project_leaves_the_learner_s_progress_alone():
    mine = t.new_state()
    t.start(mine, "variants")
    at = _app()
    at.session_state["_tut"] = mine
    _open(at, tutorial=_saved_progress())
    state = at.session_state["_tut"]
    assert state["done"] == {} and state["active"] == "variants"
    assert not _has(at, "_tut_pending")
    # *Keep the main variants* asks no question: no list.
    assert not [k for k in _facts(at) if k.startswith("tut_")]


# ---- the dashboard mission's baseline -------------------------------------------

def test_the_baseline_follows_the_browser_s_count_until_the_view_shows():
    s = t.new_state()
    t.start(s, "dashboard")
    at = _app()
    at.session_state["_tut"] = s
    _open(at)
    fh = at.session_state["log_hash"]
    assert at.session_state["_tut_dash"] == {
        "log": fh, "armed": False, "before": 0}
    assert _facts(at)["dashboards_before"] == 0
    # A dashboard the browser already held: read before the view bar, from
    # the bridge's last snapshot.
    at.session_state["dashboards_snapshot"] = {
        "registry": {"dashboards": [{}]}, "fh": fh}
    _run(at)
    assert at.session_state["_tut_dash"] == {
        "log": fh, "armed": False, "before": 1}
    assert (_facts(at)["dashboards"], _facts(at)["dashboards_before"]) == (
        1, 1)
    _goto(at, "Dashboards")
    assert at.session_state["_tut_dash"] == {
        "log": fh, "armed": True, "before": 1}
    assert _facts(at)["views_seen"] == ("Dashboards", "Model")
    # The mission's own dashboard: the baseline holds.
    at.session_state["dashboards_snapshot"] = {
        "registry": {"dashboards": [{}, {}]}, "fh": fh}
    _run(at)
    assert at.session_state["_tut_dash"]["before"] == 1
    assert (_facts(at)["dashboards"], _facts(at)["dashboards_before"]) == (
        2, 1)


# ---- the hand-over lists ----------------------------------------------------------

def test_the_hand_over_lists_wait_for_the_organisation_view():
    s = t.new_state()
    t.start(s, "case_handover")
    at = _app()
    at.session_state["_tut"] = s
    _open(at)
    assert _facts(at)["tut_slowest"]
    assert "tut_handover" not in _facts(at)
    # They are there in the run that opens the view: the view asks for the
    # network after the tick, and the strip above it would otherwise say
    # that the question cannot be asked, with nothing to run the app again
    # (0.10.0rc7 did; the maintainer met it on the claims sample).
    _goto(at, "Organisation")
    assert _facts(at)["views_seen"] == ("Model", "Organisation")
    assert _facts(at)["tut_handover"][0][0] == "River \u2192 Lake"
    assert not _cannot_ask(at)
    _run(at)
    assert _facts(at)["tut_handover"][0][0] == "River \u2192 Lake"


def _cannot_ask(at):
    return [c.value for c in at.caption if "cannot ask this" in c.value]


def _open_claims_hand_over_case():
    sample = ROOT / "web" / "samples" / "ClaimsPaymentLog.zip"
    if not sample.exists():
        pytest.skip("sample not present")
    s = t.new_state()
    t.start(s, "case_handover")
    at = _app()
    at.session_state["_tut"] = s
    at.session_state["pending_project"] = dict(
        config={}, log_bytes=sample.read_bytes(), log_name=sample.name,
        log_source="sample")
    _run(at)
    assert _facts(at)["sample"] == t.SAMPLE
    return at


def test_the_hand_over_case_file_asks_as_soon_as_its_view_opens():
    """On the claims sample, as a learner meets it: the case file started,
    its button opens the Organisation view, and the first question is
    asked in that very run. On a slow machine the app first asks whether
    to replay the log (its estimate is timed); the learner accepts."""
    at = _open_claims_hand_over_case()
    if any(b.key == "replay_go" for b in at.button):
        at.button(key="replay_go").click()
        _run(at)
    _goto(at, "Organisation")
    m = t.by_id("case_handover")
    assert t.detected(m, _facts(at))
    assert _facts(at).get("tut_handover", ())[:1] == (
        ("Claims Officer → Claims Manager", 5534),)
    options, right = t.ask(m, _facts(at), 0)
    assert right in options and 2 <= len(options) <= 4
    assert not _cannot_ask(at)
    assert any(b.key and b.key.startswith("tut_ans_case_handover_0_")
               for b in at.button)


def test_claims_hand_over_counts_while_replay_awaits_confirmation(monkeypatch):
    """While the app waits for the replay to be confirmed, the hand-over
    network counts the fitting cases only: the view says how many, the
    question is not asked on a ranking that could change, and both are
    right once the replay has run."""
    from ucm_app import gate_ui

    # Control the prompt independently of runner speed. Mining and alignment
    # still use the real log in both runs.
    def slow_estimate(*args, **kwargs):
        return dict(complete=False, estimated_total_s=12, sampled_cases=50,
                    total_cases=5600, noise_rate=0.1)

    monkeypatch.setattr(gate_ui, "_replay_estimate", slow_estimate)
    at = _open_claims_hand_over_case()
    _goto(at, "Organisation")
    assert any("Hand-over counts cover 4,990 of 5,600 cases" in w.value
               for w in at.warning)
    assert "tut_handover" not in _facts(at)

    at.button(key="replay_go").click()
    _run(at)
    assert _facts(at)["tut_handover"][0] == ("Claims Officer → Claims Manager", 5534)
    assert not any("Hand-over counts cover" in w.value for w in at.warning)


def test_on_a_split_model_the_hand_over_question_still_waits(monkeypatch):
    """The Organisation view mines no network on a split model and says
    so; the tick does not mine one behind its back."""
    network = _count(monkeypatch, "ucm_app.mining", "_handover_network")
    rows = _csv().decode().splitlines()
    data = [rows[0] + ",case:region"] + [
        row + (",North" if int(row.split(",")[0][1:]) % 2 else ",South")
        for row in rows[1:]]
    s = t.new_state()
    t.start(s, "case_handover")
    at = _app()
    at.session_state["_tut"] = s
    _open(at, {"split_attribute": "case:region"},
          data=("\n".join(data) + "\n").encode())
    assert _facts(at)["split_attr"] == "case:region"
    _goto(at, "Organisation")
    assert _facts(at)["views_seen"] == ("Model", "Organisation")
    assert "tut_handover" not in _facts(at)
    assert not network


# ---- the lists are computed only when wanted ------------------------------------

def _count(monkeypatch, module, name):
    """Count the calls of a cached function of the app."""
    import importlib
    mod = importlib.import_module(module)
    original, calls = getattr(mod, name), []

    def counted(*args, **kwargs):
        calls.append(name)
        return original(*args, **kwargs)
    monkeypatch.setattr(mod, name, counted)
    return calls


@pytest.mark.parametrize("mission, wanted", [
    (None, False), ("variants", False), ("slowest", True)])
def test_the_ranked_lists_are_computed_only_for_a_mission_with_questions(
        monkeypatch, mission, wanted):
    # Not the absence of the lists: a list computed and thrown away.
    ranked = _count(monkeypatch, "ucm_app.logdata", "_tutorial_log_facts")
    network = _count(monkeypatch, "ucm_app.mining", "_handover_network")
    at = _app()
    if mission:
        s = t.new_state()
        t.start(s, mission)
        at.session_state["_tut"] = s
    _open(at)
    _run(at)
    assert bool(ranked) is wanted
    # The hand-over network is nobody's until the Organisation view asks.
    assert not network


def test_the_window_opens_without_computing_the_facts_again(monkeypatch):
    """The facts are computed once in a run, for the tick; the window
    reads the learner's state, not the facts."""
    s = t.new_state()
    t.start(s, "dashboard")
    at = _app()
    at.session_state["_tut"] = s
    _open(at)
    fh = at.session_state["log_hash"]
    at.session_state["dashboards_snapshot"] = {
        "registry": {"dashboards": [{}]}, "fh": fh}
    _goto(at, "Dashboards")
    armed = {"log": fh, "armed": True, "before": 1}
    assert at.session_state["_tut_dash"] == armed
    calls = []
    original = t.facts

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(t, "facts", counted)
    # One more dashboard, and the window opens in that run.
    at.session_state["dashboards_snapshot"] = {
        "registry": {"dashboards": [{}, {}]}, "fh": fh}
    at.session_state["_tut_requested"] = True
    _run(at)
    assert len(at.get("dialog")) == 1
    assert len(calls) == 1
    assert at.session_state["_tut_dash"] == armed
    assert at.session_state["_tut_views"] == {fh: {"Dashboards", "Model"}}
    assert "_tut_requested" not in at.session_state


# ---- the window by itself, with a host that does nothing (#309) ----------------
# The interface takes what it needs of the app as a Host: the window is
# drawn here without the app, its mining or a log.

WINDOW = """
import streamlit as st
from ucm_app import tutorial as t, tutorial_ui as ui

host = ui.Host(lambda label: None, lambda: t.SAMPLE, lambda run: {},
               lambda *a, **k: None, "light")
# Drawn on every run: the run a click starts must draw the window again
# for its button to be handled (the app reopens it from a flag instead).
ui.dialog(host)
"""
WIDE_FACTS = dict(has_log=True, sample=t.WIDE, n_cases=20, n_events=120,
                  n_activities=6)


def _window(state, **session):
    at = AppTest.from_string(WINDOW, default_timeout=60)
    at.session_state["_tut"] = state
    for key, value in session.items():
        at.session_state[key] = value
    return _run(at)


def _answered_case_file():
    """*A table that is not a log*, its first question answered right."""
    s = t.new_state()
    t.start(s, "case_wide")
    t.refresh(s, WIDE_FACTS)
    assert t.answer(s, WIDE_FACTS, 0, "20")
    return s


def test_continue_keeps_the_answers_given_so_far():
    s = _answered_case_file()
    answers, events = dict(s["answers"]), len(s["events"])
    at = _window(s, _tut_collapsed=True)
    button = at.button(key="tut_main_start")
    assert button.label == "Continue"
    button.click().run()
    after = at.session_state["_tut"]
    assert after["active"] == "case_wide"
    assert after["answers"] == answers and answers["0"]["right"]
    # No second "opened": it is the same attempt, and the strip unfolds.
    assert len(after["events"]) == events
    assert at.session_state["_tut_collapsed"] is False


def test_continue_keeps_the_dashboard_mission_s_baseline():
    s = t.new_state()
    t.start(s, "dashboard")
    armed = {"log": "h1", "armed": True, "before": 1}
    at = _window(s, _tut_dash=dict(armed), dash_bridge_nonce=5)
    at.button(key="tut_main_start").click().run()
    assert at.session_state["_tut_dash"] == armed
    assert at.session_state["dash_bridge_nonce"] == 5


def test_starting_the_dashboard_mission_again_is_a_new_attempt():
    s = t.new_state()
    t.start(s, "dashboard")
    at = _window(s, _tut_dash={"log": "h1", "armed": True, "before": 1},
                 dash_bridge_nonce=5)
    # Its own tile in the list: a replay, asked for.
    at.button(key="tut_m_dashboard-active").click().run()
    assert "_tut_dash" not in at.session_state
    assert at.session_state["dash_bridge_nonce"] == 6
    events = [e["event"] for e in at.session_state["_tut"]["events"]]
    assert events == ["opened", "opened"]


def test_start_on_a_mission_that_is_not_running_starts_it():
    at = _window(t.new_state())
    button = at.button(key="tut_main_start")
    assert button.label == "Start"
    button.click().run()
    after = at.session_state["_tut"]
    assert after["active"] == t.ALL[0].id
    assert [e["event"] for e in after["events"]] == ["opened"]


def test_a_reset_leaves_nothing_of_the_last_file_loaded():
    s = _answered_case_file()
    at = _window(s, _tut_just_done="variants", _tut_loaded="digest",
                 _tut_loaded_n=3, _tut_upload_n=2)
    at.button(key="tut_small_reset").click().run()
    ss = at.session_state
    assert ss["_tut"]["events"] == [] and ss["_tut"]["active"] is None
    assert ss["_tut"]["learner"] != s["learner"]
    for key in ("_tut_just_done", "_tut_loaded", "_tut_loaded_n"):
        assert key not in ss, key
    assert ss["_tut_upload_n"] == 3 and ss["_tut_clear"]


# ---- the clock in force (the working-time case file) ---------------------------

def test_the_working_clock_and_both_medians_reach_the_missions():
    from pm4py_ucm.util.timing import BusinessCalendar
    week = BusinessCalendar(
        week={day: "09:00-17:00" for day in range(5)}).to_dict()
    s = t.new_state()
    t.start(s, "case_clock")
    at = _app()
    at.session_state["_tut"] = s
    _open(at, {"business_calendar": week, "clock": "working"})
    f = _facts(at)
    assert f["working_clock"] is True
    name, working, wall = f["tut_slowest_clocks"]
    assert name == f["tut_slowest"][0][0]
    # These 37 cases all fall inside working time on one Monday: the two
    # medians are equal here (the claims sample's differ, in test_tutorial).
    assert f["tut_slowest"][0][1] == working and 0 < working <= wall
    # Around the clock again: the state no longer holds, nothing compared.
    at.session_state["cfg_clock"] = "wall"
    _run(at)
    f = _facts(at)
    assert f["working_clock"] is False and "tut_slowest_clocks" not in f


def test_without_a_calendar_durations_are_around_the_clock(plain):
    _, first, _ = plain
    assert first["working_clock"] is False


# ---- Next steps' facts cannot be read -------------------------------------------

def test_when_next_steps_facts_fail_nothing_is_recorded():
    at = _app()
    # A verdict Next steps cannot read (it wants three items).
    at.session_state["_guide_split_verdict"] = ("Channel",)
    s = t.new_state()
    t.start(s, "dashboard")
    at.session_state["_tut"] = s
    _open(at)
    assert _facts(at) == {"has_log": True, "log_name": "cases.csv"}
    assert not _has(at, "_tut_views") and not _has(at, "_tut_dash")


# ---- opening another log with the working clock and the privacy step on --------

def test_another_log_opens_with_the_working_clock_and_privacy_on():
    """Met by the missions' journey once a mission set a business calendar
    (the review of the first checkpoint, #305): the run that lets the Open
    window go draws the page with no log, and the rail, translating the
    calendar for the privacy step, read the log it did not have. The page
    stopped on a KeyError."""
    from pm4py_ucm.util.timing import BusinessCalendar
    week = BusinessCalendar(
        week={day: "09:00-17:00" for day in range(5)}).to_dict()
    at = _open(_app(), {
        "business_calendar": week, "clock": "working",
        "filter_spec": [["pseudonymise", [["resources", True]]]]})
    assert at.session_state["cfg_clock"] == "working"
    assert _facts(at)["privacy_on"] is True
    # A log was chosen in the Open window: the next run only lets it go.
    at.session_state["_opening"] = "another.csv"
    _run(at)
    assert "log_bytes" in at.session_state
    _run(at)
    assert _facts(at)["has_log"] is True


# ---- sharing a completed tutorial (#346) --------------------------------------

def _shared(at):
    """The share section's parts in the drawn window."""
    return {
        "heading": any("Share that you completed" in m.value
                       for m in at.markdown),
        "text": [c.value for c in at.code],
    }


def _grow_catalogue(monkeypatch):
    """The catalogue with one more case file, everywhere it is read."""
    import dataclasses
    from ucm_app import tutorial_catalogue, tutorial_engine
    extra = dataclasses.replace(t.ALL[-1], id="case_new",
                                title="A case file added later")
    grown = t.ALL + (extra,)
    for module in (tutorial_catalogue, tutorial_engine, t):
        monkeypatch.setattr(module, "ALL", grown)
    monkeypatch.setattr(tutorial_catalogue, "_BY_ID",
                        {m.id: m for m in grown})
    return grown


def _complete():
    s = t.new_state()
    for m in t.ALL:
        s["done"][m.id] = "2026-12-15T10:00:00+00:00"
    return s


def test_the_share_section_shows_only_when_everything_is_done(monkeypatch):
    shown = _shared(_window(_complete()))
    assert shown["heading"]
    assert shown["text"] == [t.share_text(_complete(), long=True)]
    # One mission left: nothing to share, no partial version.
    s = _complete()
    del s["done"][t.ALL[0].id]
    assert _shared(_window(s)) == {"heading": False, "text": []}
    # A mission added to the catalogue: gone until that one is done too.
    n, before = len(t.ALL), _complete()
    _grow_catalogue(monkeypatch)
    assert _shared(_window(before)) == {"heading": False, "text": []}
    s = _complete()
    assert "case_new" in s["done"]
    s["done"]["case_new"] = "2026-12-16T10:00:00+00:00"
    shown = _shared(_window(s))
    assert shown["heading"]
    assert f"all {n + 1} missions" in shown["text"][0]
