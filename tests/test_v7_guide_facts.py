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
           "privacy_performers", "working_clock", "ever_saved", "views_seen",
           "dashboards"}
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
    ss = at.session_state
    here = ((), ss["log_hash"], ss["applied_csv_columns"])
    ss["_guide_split_verdict"] = ("worker", "split", here)
    _run(at)
    assert _guide(at)["split_verdict"] == ("worker", "split")
    assert _tut(at)["split_verdict"] == ("worker", "split")
    ss["_guide_split_verdict"] = (
        "worker", "split", ((("variant_ranks", (1, 2)),),) + here[1:])
    _run(at)
    assert _guide(at)["split_verdict"] is None


def test_the_views_next_steps_has_seen_include_the_one_shown():
    at = _open(_app())
    _goto(at, "Scenarios")
    assert _guide(at)["views_seen"] == ("Model", "Scenarios")


# ---- the three places of a run where the facts are computed -------------------

def _trace(monkeypatch):
    """Record what each call of ``guide.facts`` returned."""
    from ucm_app import guide
    original, calls = guide.facts, []

    def traced(*args, **kwargs):
        f = original(*args, **kwargs)
        calls.append((f["dashboards"], f["views_seen"], f["mined"]))
        return f
    monkeypatch.setattr(guide, "facts", traced)
    return calls


def test_each_place_of_a_run_sees_what_the_script_holds_there(monkeypatch):
    at = _open(_app())
    at.session_state["dashboards_snapshot"] = {
        "registry": {"dashboards": [{}, {}]},
        "fh": at.session_state["log_hash"]}
    calls = _trace(monkeypatch)
    # Scenarios opens, and the Next steps window with it.
    at.session_state["_guide_requested"] = True
    _goto(at, "Scenarios")
    assert calls == [
        # Before the view bar, for the tutorial: the dashboards are not
        # gathered yet (it counts them from the session), and Next steps
        # has not noted the view this run shows.
        (0, ("Model",), True),
        # The Next steps window, then the facts under the view's title.
        (2, ("Model", "Scenarios"), True),
        (2, ("Model", "Scenarios"), True),
    ]
    assert _tut(at)["dashboards"] == 2
    assert _tut(at)["views_seen"] == ("Model", "Scenarios")


def test_a_run_whose_mining_fails_computes_no_fact(monkeypatch):
    from ucm_app import mining
    at = _open(_app())
    before = _guide(at)
    calls = _trace(monkeypatch)

    def fail(*args, **kwargs):
        raise RuntimeError("no model this run")
    monkeypatch.setattr(mining, "_mine", fail)
    at.run()
    # The script says so and stops before the tutorial and Next steps.
    assert any("no model this run" in e.value for e in at.error)
    assert calls == []
    assert _guide(at) == before


# ---- the split advisor's verdict belongs to the log it ran on -----------------

def _with(column, value_of):
    """The 37 cases with one more case attribute."""
    from test_v7_tutorial import _csv
    rows = _csv().decode().splitlines()
    out = [rows[0] + "," + column]
    for row in rows[1:]:
        out.append(row + "," + value_of(int(row.split(",")[0][1:])))
    return ("\n".join(out) + "\n").encode()


def _channel():
    return _with("Channel", lambda n: "Desk" if n <= 30 else "Web")


def _ask_advisor(at):
    at.session_state["_split_requested"] = True
    return _run(at)


def _verdicts(at):
    return [_guide(at)["split_verdict"], _tut(at)["split_verdict"]]


def _says_channel(at):
    return [m.value for m in at.markdown
            if "The advisor ran: *Channel*" in m.value]


def test_the_verdict_stays_while_the_log_and_its_filter_do():
    at = _ask_advisor(_open(_app(), data=_channel()))
    _run(at)
    assert [v[0] for v in _verdicts(at)] == ["Channel", "Channel"]
    _goto(at, "Scenarios")
    assert [v[0] for v in _verdicts(at)] == ["Channel", "Channel"]


def test_another_log_without_the_attribute_has_no_verdict():
    at = _ask_advisor(_open(_app(), data=_channel()))
    _run(at)
    first = at.session_state["log_hash"]
    assert [v[0] for v in _verdicts(at)] == ["Channel", "Channel"]
    _open(at)                               # the same cases, no Channel
    assert at.session_state["log_hash"] != first
    for _ in range(2):
        assert "Channel" not in dict(_guide(at)["case_attributes"])
        assert _verdicts(at) == [None, None]
        assert not _says_channel(at)
        _run(at)


def test_another_log_with_the_attribute_waits_for_its_own_verdict():
    at = _ask_advisor(_open(_app(), data=_channel()))
    _run(at)
    assert [v[0] for v in _verdicts(at)] == ["Channel", "Channel"]
    # Another log, with a Channel of its own: the name alone says nothing.
    other = _with("Channel", lambda n: "Desk" if n % 2 else "Web")
    _open(at, data=other)
    for _ in range(2):
        assert "Channel" in dict(_guide(at)["case_attributes"])
        assert _verdicts(at) == [None, None]
        assert not _says_channel(at)
        _run(at)
    _ask_advisor(at)
    _run(at)
    now = at.session_state["_guide_split_verdict"]
    assert _verdicts(at) == [tuple(now[:2]), tuple(now[:2])]


def test_the_same_file_read_with_other_columns_has_no_verdict():
    from test_v7_tutorial import COLS
    at = _ask_advisor(_open(_app(), data=_channel()))
    _run(at)
    assert [v[0] for v in _verdicts(at)] == ["Channel", "Channel"]
    # The same bytes, the performer column no longer mapped.
    cols = list(COLS)
    cols[4] = ""
    _open(at, data=_channel(), cols=cols)
    assert _verdicts(at) == [None, None]


def test_a_window_opened_with_another_log_says_nothing_of_the_last_one():
    at = _ask_advisor(_open(_app(), data=_channel()))
    _run(at)
    assert _says_channel(at)
    # Another log, and the Split window asked for in the run that opens it:
    # the window's panel reads the facts of the run before.
    at.session_state["_split_requested"] = True
    _open(at, data=_with("Region", lambda n: "North" if n <= 30 else "South"))
    assert not _says_channel(at)


# ---- the Split window's own panel says what the advisor just found -------------
# The window opens in the run the advisor runs in, before that run's facts are
# computed: its panel reads the facts of the run before.

def _two_attributes():
    """Channel, which the advisor puts first, and Region."""
    rows = _channel().decode().splitlines()
    out = [rows[0] + ",Region"]
    for row in rows[1:]:
        n = int(row.split(",")[0][1:])
        out.append(row + (",East" if n % 2 else ",West"))
    return ("\n".join(out) + "\n").encode()


def _window(at):
    dialogs = at.get("dialog")
    assert len(dialogs) == 1
    return dialogs[0]


def test_the_split_window_says_the_result_it_was_opened_with():
    at = _ask_advisor(_open(_app(), data=_two_attributes()))
    assert _verdicts(at)[0][0] == "Channel"
    # Not "ask the split advisor", which the facts of the run before say.
    assert _says_channel(_window(at))


@pytest.mark.parametrize("change", ["filter", "columns", "empty", "error",
                                    "same"])
def test_the_split_window_says_nothing_the_advisor_no_longer_says(
        change, monkeypatch):
    from test_v7_tutorial import COLS
    from ucm_app import mining
    data = _two_attributes()
    at = _ask_advisor(_open(_app(), data=data))
    _run(at)
    assert _says_channel(at)
    fh = at.session_state["log_hash"]
    # The window is asked for again, in a run where something changed.
    at.session_state["_split_requested"] = True
    if change == "filter":
        _open(at, {"filter_spec": [["variant_ranks", [1, 1]]]}, data=data)
    elif change == "columns":
        cols = list(COLS)
        cols[1] = "Channel"                 # Channel read as the activity
        _open(at, data=data, cols=cols)
    else:
        if change != "same":
            def advisor(*args, **kwargs):
                if change == "error":
                    raise RuntimeError("the advisor failed")
                return []
            monkeypatch.setattr(mining, "_split_suggestions", advisor)
        _run(at)
    assert at.session_state["log_hash"] == fh
    assert _window(at)
    if change == "same":
        assert [v[0] for v in _verdicts(at)] == ["Channel", "Channel"]
        assert _says_channel(_window(at))
        return
    if change in ("filter", "columns"):
        assert [v[0] for v in _verdicts(at)] == ["Region", "Region"]
    else:
        assert _verdicts(at) == [None, None]
    assert not _says_channel(at), _says_channel(at)
