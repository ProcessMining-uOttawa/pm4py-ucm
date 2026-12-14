"""The facts the tutorial's missions read, as a table (#306).

Each row gives what a run observed and the facts the missions must then
read. The table was written against 0.10.0rc7, where the facts were
computed inside the app script (its three probes then ran that function,
cut from the source), and was kept unchanged when they became
:func:`ucm_app.tutorial.facts`. What the app does around that function is
held by ``tests/test_v7_tutorial.py``.
"""
import sys
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from ucm_app import tutorial as t  # noqa: E402  (no streamlit)
from ucm_app.tutorial_catalogue import _fit_counts  # noqa: E402

GUIDE = {"has_log": True, "n_cases": 100, "n_unfit": 4, "fit_ratio": 0.96,
         "mined": True, "dashboards": 0, "views_seen": ("Family",),
         "ever_saved": True, "log_name": "claims.xes"}
BASE = dict(log_hash="h1", log_name="claims.xes", sample="",
            replay_total=None, replay_fitting=None, saved_hash=None,
            views_seen=("Model",), dashboards_stored=0,
            dashboards_before=None, variant_ranks=None, privacy=None,
            performer_attr="", working_clock=False, lists=None,
            handover=None)


# ---- the three probes -----------------------------------------------------------

facts = t.facts
wants_lists = t.wants_lists
dashboard_baseline = t.dashboard_baseline


# ---- the table ----------------------------------------------------------------

def _facts(guide=GUIDE, **changes):
    return facts(guide, **dict(BASE, **changes))


def test_next_steps_facts_pass_through():
    f = _facts()
    for key in ("has_log", "n_cases", "n_unfit", "fit_ratio", "mined"):
        assert f[key] == GUIDE[key], key
    assert f["log_name"] == "claims.xes"


def test_the_log_s_name_fills_in_only_when_next_steps_has_none():
    assert _facts(log_name="other.xes")["log_name"] == "claims.xes"
    bare = {k: v for k, v in GUIDE.items() if k != "log_name"}
    assert _facts(bare, log_name="other.xes")["log_name"] == "other.xes"


def test_the_sample_is_the_one_the_app_recognised():
    assert _facts()["sample"] == ""
    assert _facts(sample=t.SAMPLE)["sample"] == t.SAMPLE


@pytest.mark.parametrize("total, fitting, expected", [
    # No replay: no count of the replay's, and the questions fall back on
    # the log's case count less the cases that do not fit.
    (None, None, None),
    # A replay of no case reads as no replay.
    (0, 0, None),
    # A total without a fitting count: read as no case fitting.
    (80, None, (80, 0)),
    (80, 0, (80, 0)),
    (80, 73, (80, 73)),
    # Every case replayed.
    (100, 96, (100, 96)),
])
def test_the_replay_s_two_counts(total, fitting, expected):
    f = _facts(replay_total=total, replay_fitting=fitting)
    if expected is None:
        assert "fit_total" not in f and "fit_cases" not in f
        assert _fit_counts(f) == (100, 96)
    else:
        assert (f["fit_total"], f["fit_cases"]) == expected
        assert _fit_counts(f) == expected


def test_a_replay_on_fewer_cases_keeps_the_log_s_count_beside_it():
    f = _facts(replay_total=80, replay_fitting=73)
    assert (f["n_cases"], f["fit_total"], f["fit_cases"]) == (100, 80, 73)
    # Next steps' own two numbers are left as they came.
    assert (f["fit_ratio"], f["n_unfit"]) == (0.96, 4)


@pytest.mark.parametrize("log_hash, saved_hash, expected", [
    ("h1", "h1", True),
    ("h1", "h0", False),        # another log's project was saved
    ("h1", None, False),
    ("", "", False),            # no log identity: nothing was saved
])
def test_saved_means_this_log_s_project_in_this_session(
        log_hash, saved_hash, expected):
    # Next steps says True here (a project opened counts as saved).
    f = _facts(log_hash=log_hash, saved_hash=saved_hash)
    assert f["ever_saved"] is expected


@pytest.mark.parametrize("ranks, expected", [
    (None, False), ((), False), ((1,), True), ((1, 2, 3), True),
    ((2, 3), False), (("1", "2"), True),
])
def test_the_main_variant_is_kept(ranks, expected):
    assert _facts(variant_ranks=ranks)["variant_top"] is expected


@pytest.mark.parametrize("privacy, attr, expected", [
    (None, "org:role", False),
    ((("roles", True),), "org:role", True),
    ((("roles", True),), "org:resource", False),
    ((("resources", True), ("roles", True)), "org:role, org:resource", True),
    ((("attributes", (("team", "pseudonymise"),)),), "team", True),
    ((("cases", True),), "org:role", False),
    ((("roles", True),), "", False),
])
def test_the_privacy_step_hides_the_performers(privacy, attr, expected):
    f = _facts(privacy=privacy, performer_attr=attr)
    assert f["privacy_performers"] is expected


def test_the_clock_in_force_is_a_fact():
    assert _facts()["working_clock"] is False
    assert _facts(working_clock=True)["working_clock"] is True
    # Left out by a caller that knows nothing of clocks: around the clock.
    known = {k: v for k, v in BASE.items() if k != "working_clock"}
    assert facts(GUIDE, **known)["working_clock"] is False


def test_the_views_seen_are_this_log_s_not_next_steps():
    f = _facts(views_seen=("Model", "Scenarios", "Dashboards"))
    assert f["views_seen"] == ("Dashboards", "Model", "Scenarios")


@pytest.mark.parametrize("from_guide, stored, expected", [
    (0, 0, 0), (0, 2, 2), (3, 1, 3), (2, 2, 2),
])
def test_the_dashboards_are_the_larger_of_the_two_counts(
        from_guide, stored, expected):
    f = _facts(dict(GUIDE, dashboards=from_guide), dashboards_stored=stored)
    assert f["dashboards"] == expected


def test_the_baseline_is_a_fact_only_for_the_dashboard_mission():
    assert "dashboards_before" not in _facts(dashboards_stored=2)
    f = _facts(dashboards_stored=2, dashboards_before=1)
    assert (f["dashboards"], f["dashboards_before"]) == (2, 1)
    assert _facts(dashboards_before=0)["dashboards_before"] == 0


def test_the_lists_come_after_and_the_hand_overs_last():
    lists = {"tut_slowest": (("Assess", 9.0), ("Pay", 2.0)),
             "tut_handover": "from the lists"}
    assert "tut_slowest" not in _facts()
    f = _facts(lists=lists)
    assert f["tut_slowest"] == lists["tut_slowest"]
    assert f["tut_handover"] == "from the lists"
    f = _facts(lists=lists, handover={"tut_handover": (("A → B", 5.0),)})
    assert f["tut_slowest"] == lists["tut_slowest"]
    assert f["tut_handover"] == (("A → B", 5.0),)
    # A list may replace a fact of the same name, as a later update does.
    assert _facts(lists={"n_cases": 7})["n_cases"] == 7


def test_the_keys_are_the_ones_the_missions_read():
    f = _facts(replay_total=80, replay_fitting=73, dashboards_before=0)
    assert set(f) == set(GUIDE) | {
        "sample", "fit_total", "fit_cases", "variant_top",
        "privacy_performers", "working_clock", "dashboards_before"}


# ---- the lists are asked for only while a mission with questions runs ---------

@pytest.mark.parametrize("m", t.ALL, ids=lambda m: m.id)
def test_the_lists_are_wanted_by_a_running_mission_with_questions(m):
    state = dict(t.new_state(), active=m.id)
    assert wants_lists(state) is bool(m.questions)


@pytest.mark.parametrize("state", [
    None, {}, t.new_state(), dict(t.new_state(), active="gone"),
    dict(t.new_state(), done={"slowest": "2026-12-01T00:00:00+00:00"}),
])
def test_no_running_mission_no_lists(state):
    assert wants_lists(state) is False


# ---- the dashboard mission's baseline ------------------------------------------

def _step(previous, count, on_view, log_hash="h1"):
    return dashboard_baseline(previous, log_hash=log_hash, count=count,
                              on_dashboards_view=on_view)


def test_the_baseline_follows_the_count_until_the_dashboards_view_shows():
    d = _step(None, 1, False)
    assert d == {"log": "h1", "armed": False, "before": 1}
    d = _step(d, 2, False)            # one made elsewhere, before the view
    assert d == {"log": "h1", "armed": False, "before": 2}
    d = _step(d, 2, True)             # the view shows: this is the baseline
    assert d == {"log": "h1", "armed": True, "before": 2}
    d = _step(d, 3, True)             # the mission's dashboard
    assert d == {"log": "h1", "armed": True, "before": 2}
    d = _step(d, 3, False)            # and it stays once armed
    assert d == {"log": "h1", "armed": True, "before": 2}


def test_the_baseline_starts_again_on_another_log():
    d = {"log": "h0", "armed": True, "before": 5}
    assert _step(d, 1, False) == {"log": "h1", "armed": False, "before": 1}
    assert _step(d, 1, True) == {"log": "h1", "armed": True, "before": 1}


# ---- pure: what is handed in is left as it was ---------------------------------

def test_the_baseline_leaves_the_previous_one_as_it_was():
    previous = {"log": "h1", "armed": False, "before": 1}
    original = deepcopy(previous)
    d = _step(previous, 2, True)       # both the count and the flag move
    assert d == {"log": "h1", "armed": True, "before": 2}
    assert previous == original and d is not previous


def test_the_facts_leave_next_steps_facts_as_they_were():
    guide = deepcopy(GUIDE)
    f = _facts(guide, lists={"tut_slowest": (("Assess", 9.0),)},
               dashboards_stored=2, views_seen=("Model", "Scenarios"))
    assert guide == GUIDE and f is not guide
    # Each keeps its own answer on what was saved and seen.
    assert (guide["ever_saved"], f["ever_saved"]) == (True, False)
    assert (guide["views_seen"], f["views_seen"]) == (
        ("Family",), ("Model", "Scenarios"))
