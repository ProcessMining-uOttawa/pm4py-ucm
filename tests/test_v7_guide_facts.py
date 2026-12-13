"""The Next steps facts in the real V7 app (Streamlit's test harness, #317).

What the script and the session hold reaches the rules: the model of the
run, the filter in force, the dashboards the browser holds, the split
advisor's verdict. Written while the facts were read from the script's
global variables, and unchanged when they became arguments.

Needs Streamlit and the app's requirements: CI runs this file in the
``v7-app`` job.
"""
import sys
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_v7_tutorial import _app, _goto, _open, _run  # noqa: E402


def _guide(at):
    return dict(at.session_state["_guide_facts_last"])


def _tut(at):
    return dict(at.session_state["_tut_facts_last"])


@pytest.fixture(scope="module")
def plain():
    at = _open(_app())
    return at, _guide(at), _tut(at)


def test_the_run_s_model_and_settings_reach_the_rules(plain):
    _, f, _ = plain
    assert f["has_log"] and f["table_pending"] is False
    assert (f["n_cases"], f["n_events"], f["n_activities"]) == (37, 106, 4)
    assert f["mined"] is True and f["n_maps"] >= 1 and f["n_nodes"] > 0
    assert f["fit_ratio"] == pytest.approx(32 / 37) and f["n_unfit"] == 5
    assert (f["notation"], f["log_name"]) == ("BPMN", "cases.csv")
    assert f["performer_attr"] == "org:resource"
    assert f["filters_on"] == 0 and f["renamed"] is False
    assert f["split_attr"] is None and f["split_verdict"] is None
    assert f["cost_columns"] == () and f["cost_model"] is False
    assert f["dashboards"] == 0


def test_the_tutorial_reads_the_same_observations_before_the_bar(plain):
    _, guide, tut = plain
    # Its own: the tutorial's facts, and its rule on what was saved.
    own = {"sample", "fit_total", "fit_cases", "variant_top",
           "privacy_performers", "ever_saved", "views_seen", "dashboards"}
    assert set(tut) - set(guide) <= own
    for key in set(guide) - own:
        assert tut[key] == guide[key], key


def test_saved_for_next_steps_is_not_saved_for_the_tutorial():
    at = _open(_app())
    assert (_guide(at)["ever_saved"], _guide(at)["saved"]) == (False, False)
    # What the Open window and a project download leave (_remember_project).
    at.session_state["_guide_ever_saved"] = True
    at.session_state["_guide_saved_fp"] = at.session_state["_guide_cfg_fp"]
    _run(at)
    assert (_guide(at)["ever_saved"], _guide(at)["saved"]) == (True, True)
    # The Save mission wants a download of this log's project.
    assert _tut(at)["ever_saved"] is False
    # A setting changed since: saved once, not as it is now.
    at.session_state["_guide_saved_fp"] = "another"
    _run(at)
    assert (_guide(at)["ever_saved"], _guide(at)["saved"]) == (True, False)


def test_the_filter_and_the_notation_of_a_project_reach_the_rules():
    at = _open(_app(), {
        "prune_min_cases": 3, "prune_drop_cases": True, "notation": "UCM",
        "filter_spec": [["rename_map", [["A", "Assess"]]],
                        ["variant_ranks", [1, 2]]]})
    f = _guide(at)
    assert f["renamed"] is True and f["variant_filter"] is True
    assert f["filters_on"] == 1
    assert f["prune_on"] is True and f["notation"] == "UCM"
    # Two variants kept: 35 cases, all replayed, 30 fitting.
    assert f["n_cases"] == 35
    assert f["fit_ratio"] == pytest.approx(30 / 35) and f["n_unfit"] == 5
    assert _tut(at)["variant_top"] is True


def test_the_dashboards_the_browser_holds_are_counted():
    at = _open(_app())
    at.session_state["dashboards_snapshot"] = {
        "registry": {"dashboards": [{}, {}]},
        "fh": at.session_state["log_hash"]}
    _run(at)
    assert _guide(at)["dashboards"] == 2
    assert _tut(at)["dashboards"] == 2


def test_the_advisor_s_verdict_is_said_for_the_filter_it_ran_on():
    at = _open(_app())
    at.session_state["_guide_split_verdict"] = ("worker", "split", ())
    _run(at)
    assert _guide(at)["split_verdict"] == ("worker", "split")
    assert _tut(at)["split_verdict"] == ("worker", "split")
    at.session_state["_guide_split_verdict"] = (
        "worker", "split", (("variant_ranks", (1, 2)),))
    _run(at)
    assert _guide(at)["split_verdict"] is None


def test_the_views_next_steps_has_seen_include_the_one_shown():
    at = _open(_app())
    _goto(at, "Scenarios")
    assert _guide(at)["views_seen"] == ("Model", "Scenarios")
