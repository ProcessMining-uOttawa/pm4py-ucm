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
    # The run that opens the view asks for the network after the tick ...
    _goto(at, "Organisation")
    assert "tut_handover" not in _facts(at)
    assert _facts(at)["views_seen"] == ("Model", "Organisation")
    # ... so the lists are there from the run after.
    _run(at)
    assert _facts(at)["tut_handover"][0][0] == "River → Lake"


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


def test_a_second_look_in_the_same_run_records_nothing_more():
    """The Tutorial window computes the facts again, after the tick."""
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
    # One more dashboard, and the window opens in that run.
    at.session_state["dashboards_snapshot"] = {
        "registry": {"dashboards": [{}, {}]}, "fh": fh}
    at.session_state["_tut_requested"] = True
    _run(at)
    assert at.session_state["_tut_dash"] == armed
    assert at.session_state["_tut_views"] == {fh: {"Dashboards", "Model"}}
    assert "_tut_requested" not in at.session_state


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
