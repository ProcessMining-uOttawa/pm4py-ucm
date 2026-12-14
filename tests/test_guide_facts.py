"""The facts the Next steps rules read, as a table (#317).

Each row gives what the script and the session held and the facts the
rules must then read. The table was written while the facts were computed
inside the app script from its global variables (its probe then ran that
function, cut from the source), and was kept unchanged when they became
:func:`ucm_app.guide.facts`. What the app does around that function is
held by ``tests/test_v7_guide_facts.py``.
"""
import sys
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from ucm_app import guide  # noqa: E402  (no streamlit)

LOG = {"has_log": True, "n_cases": 100, "n_events": 420, "n_activities": 7,
       "case_attributes": [("Channel", 3)], "table_pending": True}
SPEC = (("rename_map", (("A", "Assess"),)), ("pseudonymise", (("cases", True),)))
HERE = ((), "h1", None)       # the filter, the log, its columns
BASE = dict(filter_spec=(), mined=None, dashboards=0, split_attr=None,
            split_verdict=None, population=HERE, performer_attr="", overlay_heat=False,
            cost_columns=(), cost_candidates=(), cost_model=False,
            prune_on=False, notation="BPMN", log_name="claims.xes",
            views_seen=(), ever_saved=False, saved_fingerprint=None,
            config_fingerprint=None)
MODEL = {"jucm": b"<urn/>", "n_maps": 3, "n_nodes": 41,
         "fit": {"total_cases": 80, "fitting_cases": 73}}


# ---- the probe ---------------------------------------------------------------

facts = guide.facts


# ---- the table ----------------------------------------------------------------

def _facts(log=LOG, **changes):
    return facts(log, **dict(BASE, **changes))


def test_the_log_s_facts_pass_through_and_no_table_waits():
    f = _facts()
    for key in ("has_log", "n_cases", "n_events", "n_activities",
                "case_attributes"):
        assert f[key] == LOG[key], key
    # The facts are computed once a log is read: no table waits for columns.
    assert f["table_pending"] is False


def test_the_keys_are_the_ones_the_rules_read():
    assert set(_facts()) == set(LOG) | {
        "filters_on", "renamed", "endpoints_on", "repeats_on",
        "activity_filter", "variant_filter", "privacy_on", "mined",
        "fit_ratio", "n_unfit", "n_maps", "n_nodes", "prune_on",
        "overlay_heat", "cost_columns", "cost_model", "views_seen",
        "dashboards", "split_attr", "split_verdict", "time_filter",
        "cycle_filter", "attr_expr", "performer_attr", "cost_candidates",
        "notation", "log_name", "ever_saved", "saved"}


@pytest.mark.parametrize("spec, expected", [
    ((), dict(filters_on=0, renamed=False, endpoints_on=False,
              repeats_on=False, activity_filter=False, variant_filter=False,
              privacy_on=False, time_filter=False, cycle_filter=False,
              attr_expr=None)),
    # A rename and the privacy step are not filters.
    (SPEC, dict(filters_on=0, renamed=True, privacy_on=True)),
    ((("start_activities", ("A",)),), dict(filters_on=1, endpoints_on=True)),
    ((("end_activities", ("Z",)),), dict(filters_on=1, endpoints_on=True)),
    # Complete cases are one filter, the time window too.
    ((("start_activities", ("A",)), ("end_activities", ("Z",))),
     dict(filters_on=1, endpoints_on=True)),
    ((("time_from", "2026-01-01"), ("time_to", "2026-02-01")),
     dict(filters_on=1, time_filter=True)),
    ((("time_to", "2026-02-01"),), dict(filters_on=1, time_filter=True)),
    ((("collapse_repeats", (None, None, "first", ())),),
     dict(repeats_on=True)),
    ((("activity_ranks", (1, 5)),), dict(filters_on=1, activity_filter=True)),
    ((("exclude_activities", ("X",)),),
     dict(filters_on=1, activity_filter=True)),
    ((("activity_cap", 30),), dict(activity_filter=True)),
    ((("variant_ranks", (1, 3)),), dict(filters_on=1, variant_filter=True)),
    ((("variant_cap", 50),), dict(variant_filter=True)),
    ((("duration_pct", (5, 95)),), dict(filters_on=1, cycle_filter=True)),
    ((("attr_expr", "amount > 100"),),
     dict(filters_on=1, attr_expr="amount > 100")),
    ((("variant_ranks", (1, 3)), ("duration_pct", (5, 95)),
      ("pseudonymise", (("cases", True),))),
     dict(filters_on=2, variant_filter=True, cycle_filter=True,
          privacy_on=True)),
])
def test_what_the_filter_in_force_says(spec, expected):
    f = _facts(filter_spec=spec)
    for key, value in expected.items():
        assert f[key] == value, key


@pytest.mark.parametrize("mined, expected", [
    # No model this run.
    (None, dict(mined=False, fit_ratio=None, n_unfit=0, n_maps=0,
                n_nodes=0)),
    ({}, dict(mined=False, fit_ratio=None, n_unfit=0, n_maps=0, n_nodes=0)),
    # A model without a replay: no ratio, and nothing counted as unfit.
    ({"jucm": b"<urn/>", "n_maps": 1, "n_nodes": 9},
     dict(mined=True, fit_ratio=None, n_unfit=0, n_maps=1, n_nodes=9)),
    (MODEL, dict(mined=True, fit_ratio=73 / 80, n_unfit=7, n_maps=3,
                 n_nodes=41)),
    # A replay of no case reads as no replay.
    (dict(MODEL, fit={"total_cases": 0, "fitting_cases": 0}),
     dict(fit_ratio=None, n_unfit=0)),
    # A total without a fitting count: read as no case fitting.
    (dict(MODEL, fit={"total_cases": 80}), dict(fit_ratio=0.0, n_unfit=80)),
    (dict(MODEL, fit={"total_cases": 80, "fitting_cases": 80}),
     dict(fit_ratio=1.0, n_unfit=0)),
])
def test_what_the_model_of_this_run_says(mined, expected):
    f = _facts(mined=mined)
    for key, value in expected.items():
        assert f[key] == value, key


@pytest.mark.parametrize("ran_on, now, expected", [
    (HERE, HERE, ("Channel", "split")),
    ((SPEC, "h1", None), (SPEC, "h1", None), ("Channel", "split")),
    # The advisor ran on another population: its verdict is not said.
    (HERE, (SPEC, "h1", None), None),               # another filter
    ((SPEC, "h1", None), HERE, None),
    (HERE, ((), "h2", None), None),                 # another log
    (HERE, ((), "h1", ("case", "step", "end")), None),   # other columns
    # A verdict kept by an older run of the app, with the filter alone.
    ((), HERE, None),
])
def test_the_advisor_s_verdict_stands_for_its_own_population(
        ran_on, now, expected):
    f = _facts(split_verdict=("Channel", "split", ran_on), population=now,
               filter_spec=now[0])
    assert f["split_verdict"] == expected
    assert _facts(split_verdict=None, population=now)["split_verdict"] is None


def test_a_verdict_that_cannot_be_read_fails_the_facts():
    with pytest.raises(IndexError):
        _facts(split_verdict=("Channel",))


@pytest.mark.parametrize("ever, saved_fp, cfg_fp, expected", [
    (False, None, None, (False, False)),
    (False, "a", "a", (False, False)),
    (True, "a", "a", (True, True)),
    (True, "a", "b", (True, False)),       # changed since it was saved
    (True, None, None, (True, True)),
])
def test_saved_and_saved_as_it_is_now(ever, saved_fp, cfg_fp, expected):
    f = _facts(ever_saved=ever, saved_fingerprint=saved_fp,
               config_fingerprint=cfg_fp)
    assert (f["ever_saved"], f["saved"]) == expected


def test_what_the_session_and_the_script_hold():
    f = _facts(dashboards=2, split_attr="Channel",
               performer_attr="  org:role ", overlay_heat=True,
               cost_columns=["cost:total"], cost_candidates=["cost:total",
                                                             "amount"],
               cost_model=True, prune_on=True, notation="UCM",
               log_name="other.csv",
               views_seen=("Scenarios", "Model", "Family"))
    assert f["dashboards"] == 2
    assert f["split_attr"] == "Channel"
    assert f["performer_attr"] == "org:role"
    assert f["overlay_heat"] is True
    assert f["cost_columns"] == ("cost:total",)
    assert f["cost_candidates"] == ("cost:total", "amount")
    assert f["cost_model"] is True and f["prune_on"] is True
    assert (f["notation"], f["log_name"]) == ("UCM", "other.csv")
    assert f["views_seen"] == ("Family", "Model", "Scenarios")


def test_nothing_set_reads_as_nothing():
    f = _facts(performer_attr=None, cost_columns=None, cost_candidates=None,
               notation=None, log_name=None)
    assert f["performer_attr"] == ""
    assert f["cost_columns"] == () and f["cost_candidates"] == ()
    assert f["notation"] is None and f["log_name"] is None
    assert f["cost_model"] is False and f["prune_on"] is False
    assert f["views_seen"] == () and f["dashboards"] == 0


def test_the_facts_leave_what_they_are_handed_as_it_was():
    log, model = deepcopy(LOG), deepcopy(MODEL)
    f = _facts(log, mined=model, filter_spec=SPEC)
    assert log == LOG and model == MODEL and f is not log


def test_a_verdict_is_said_for_what_it_ran_on_and_nothing_else():
    here = guide.population((), "h1", None)
    assert here == HERE
    v = ("Channel", "split", here)
    assert guide.verdict_for(v, here) == ("Channel", "split")
    assert guide.verdict_for(v, guide.population(SPEC, "h1", None)) is None
    assert guide.verdict_for(v, guide.population((), "h2", None)) is None
    assert guide.verdict_for(None, here) is None
    # The window that asks and the facts of the run agree on what "here" is.
    from ucm_app.inputs import OpenLog
    log = OpenLog(b"", "xes", None, "h1", "claims.xes", ())
    run = guide.Run(log, {}, 0.2, (), "", (), (), "", None, False, "BPMN")
    assert run.log is log and run.dash_snapshot is None
    assert run.population == here
