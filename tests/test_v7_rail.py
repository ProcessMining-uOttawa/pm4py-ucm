"""The rail between one log and the next, and three of the windows it
opens (Streamlit's test harness; the review of #339-#341).

The rail's choices are the session's: the performer attribute, the cost
columns. What says that a log has been given its first choices is kept per
log. Going back to a log seen earlier in the session met the second
without the first. These tests open one log after another in one session
and read what the script holds after the rail.

Needs Streamlit and the app's requirements: CI runs this file in the
``v7-app`` job.
"""
import sys
from io import BytesIO
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_v7_tutorial import APP, _open  # noqa: E402


def _xes(who, year=2026, role=False):
    """Five cases of one event; the performer is in ``org:<who>`` only,
    and every event costs 12.50."""
    extra = '<string key="org:role" value="Team"/>' if role else ""
    traces = "".join(
        f'<trace><string key="concept:name" value="c{i}"/><event>'
        f'{extra}<string key="concept:name" value="A"/>'
        f'<date key="time:timestamp" value="{year}-08-01T10:00:00.000+00:00"/>'
        f'<string key="org:{who}" value="Amy"/>'
        '<float key="cost:total" value="12.5"/></event></trace>'
        for i in range(5))
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<log xmlns="http://www.xes-standard.org/">' + traces
            + "</log>").encode()


#: The app, with what the script holds after the rail kept for the test,
#: and a button that takes a log as the Open window does.
HARNESS = f"""import runpy
import streamlit as st
out = runpy.run_path({str(APP)!r})
ss = st.session_state
ss.pop("held", None)
if "cost_columns" in out:
    ss["held"] = {{k: out[k] for k in (
        "cost_columns", "resource_attribute", "_cost_detected",
        "noise_threshold", "notation", "style", "currency", "clock",
        "replay_enabled", "decomposition_preset", "overlay_heatmap",
        "overlay_nodes", "overlay_edges", "prune_spec_wanted")}}


def take():
    out["_accept_log_bytes"](*st.session_state.pop("incoming"))


st.button("Take the log", key="test_take", on_click=take)
"""


def _clean(at):
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    return at


def _app():
    return _open(AppTest.from_string(HARNESS, default_timeout=180))


def _take(at, who):
    at.session_state["incoming"] = (who + ".xes", _xes(who))
    _clean(at.button(key="test_take").click().run())
    return dict(at.session_state["held"])


@pytest.fixture(scope="module")
def visits():
    """One session: a log with roles only, one with resources only, and
    the first one again."""
    at = _app()
    return [_take(at, who) for who in ("role", "resource", "role")]


def test_a_log_opened_again_has_its_costs(visits):
    """The cost columns are cleared when another log is taken and found
    again on a log's first rail. On a log seen before, the first rail was
    held to have happened: the column was detected and not used."""
    first, _, again = visits
    assert first["cost_columns"] == ("cost:total",)
    assert again["_cost_detected"] == ["cost:total"]
    assert again["cost_columns"] == first["cost_columns"]


def test_a_log_opened_again_has_a_performer_it_holds(visits):
    """... and the performer attribute stayed the second log's, which
    the first does not have."""
    first, second, again = visits
    assert first["resource_attribute"] == "org:role"
    assert second["resource_attribute"] == "org:resource"
    assert again["resource_attribute"] == "org:role"


def test_a_project_can_still_say_no_costs_and_no_performer():
    """What a project sets comes after the log is taken, and holds."""
    at = _app()
    _take(at, "role")
    _take(at, "resource")
    at.session_state["pending_project"] = dict(
        log_name="r.xes", log_source="upload", log_bytes=_xes("role"),
        config={"resource_attribute": "", "cost_columns": []},
        csv_columns=None)
    _clean(at.run())
    held = at.session_state["held"]
    assert (held["cost_columns"], held["resource_attribute"]) == ((), "")


def test_a_pin_does_not_follow_to_a_log_taken_from_the_open_window():
    """The reset a project restore has (tests/test_v7_projects.py), at
    its other site: a log taken directly."""
    at = _app()
    _take(at, "role")
    at.session_state["pending_pin"] = {
        "id": "old", "dashboard": "Overview",
        "spec": {"id": "pin-old", "metric": "duration", "viz": "model",
                 "title": "Old model"}}
    _clean(at.run())
    assert "pending_pin" in at.session_state      # a rerun keeps it
    _take(at, "resource")
    assert "pending_pin" not in at.session_state


def test_the_rail_hands_the_script_each_setting_under_its_own_name():
    """The script binds what the rail returns by position. Two values of
    the same type swapped on the way would be the right names in the
    record and the wrong values in the script: set each to a value of
    its own and read them back from the script."""
    at = _app()
    _take(at, "role")
    ss = at.session_state
    ss["cfg_noise"] = 0.35
    ss["cfg_currency"] = "CHF"
    ss["cfg_notation"] = "UCM"
    _clean(at.run())
    held = dict(ss["held"])
    assert held["noise_threshold"] == pytest.approx(0.35)
    assert held["currency"] == "CHF"
    assert (held["notation"], held["style"]) == ("UCM", "ucm")
    assert held["resource_attribute"] == "org:role"
    assert held["cost_columns"] == ("cost:total",)
    assert held["clock"] != "working"
    assert isinstance(held["replay_enabled"], bool)
    assert held["overlay_nodes"] != held["overlay_edges"] or not \
        held["overlay_nodes"]
    assert isinstance(held["prune_spec_wanted"], tuple)


# ---- the Business calendar and the Cost model windows by themselves ------------

WINDOW = """import streamlit as st
from ucm_app.calendar_ui import _open_calendar_window
from ucm_app.costmodel_ui import _open_cost_model_window
if st.session_state["window"] == "cal":
    _open_calendar_window()
else:
    _open_cost_model_window()
"""


def _window(which, data, mark="h"):
    at = AppTest.from_string(WINDOW, default_timeout=120)
    for key, value in dict(window=which, log_bytes=data, log_kind="xes",
                           log_name="r.xes", log_hash=mark).items():
        at.session_state[key] = value
    return at


@pytest.mark.parametrize("year", [1899, 2101])
def test_the_calendar_window_opens_on_a_log_of_another_century(year):
    """The holidays' year boxes go from 1900 to 2100; a log from outside
    stopped the whole window on their first value, the working week with
    it."""
    at = _clean(_window("cal", _xes("resource", year, role=True),
                        str(year)).run())
    assert at.button(key="cal_apply")
    assert any("Automatic holidays cover 1900–2100" in c.value
               for c in at.caption)


def test_the_calendar_window_offers_the_years_a_log_shares_with_it():
    """A log that begins before 1900 and ends after: the boxes open on
    the part they can hold."""
    data = _xes("resource", 1899, role=True).replace(
        b'value="c4"/><event>', b'value="c4"/><event>', 1)
    late = _xes("resource", 1950, role=True)
    data = data.replace(b"</log>", late[late.index(b"<trace>"):])
    at = _clean(_window("cal", data, "span").run())
    years = {n.key.rsplit("_", 1)[0]: n.value for n in at.number_input
             if n.key and n.key.startswith("cal_y")}
    assert years == {"cal_y1": 1900, "cal_y2": 1950}


@pytest.mark.parametrize("which, key", [("cal", "_cal_rs_in_"),
                                        ("cm", "_cm_res_df_")])
def test_a_window_opened_again_keeps_one_set_of_tables(which, key):
    """Each opening seeds its tables under a new number, so that the
    widgets start afresh. The tables of the openings before stayed in the
    session; with many performers they are not small."""
    at = _window(which, _xes("resource", role=True))
    for _ in range(3):
        _clean(at.run())
    assert at.session_state[f"_{which}_gen"] == 3
    assert [n for n in (1, 2) if f"{key}{n}" in at.session_state] == []
    assert len(at.session_state[f"{key}3"]) > 0


def test_a_preset_keeps_the_holidays_and_one_set_of_tables():
    """*Use it* reads the window's tables, then seeds them again under a
    new number: the holidays entered and the calendars per role must come
    through, and the tables it read are not kept."""
    from ucm_app.calwin import KEY
    from pm4py_ucm.util.timing import CALENDAR_PRESETS, BusinessCalendar
    at = _window("cal", _xes("resource", role=True))
    at.session_state[KEY] = BusinessCalendar.preset(
        list(CALENDAR_PRESETS)[0],
        holidays=[("2026-12-25", "2026-12-25", "Christmas")]).to_dict()
    _clean(at.run())
    assert at.session_state["_cal_gen"] == 1
    before = at.session_state["_cal_hol_in_1"].astype(str).to_csv()
    assert "2026-12-25" in before and "Christmas" in before
    _clean(at.button(key="cal_use_1").click().run())
    ss = at.session_state
    assert ss["_cal_gen"] == 2
    after = ss["_cal_hol_in_2"].astype(str).to_csv()
    assert after == before
    assert "_cal_hol_in_1" not in ss and "_cal_week_in_1" not in ss
    assert len(ss["_cal_week_in_2"]) == 7


# ---- the Rename window's mapping file -------------------------------------------

@pytest.mark.parametrize("rows, expected", [
    # A header is the first line, and one of two.
    ("original,new\nA,Start\n", {"A": "Start"}),
    ("Old,New\nOld,Previous\n", {"Old": "Previous"}),
    # Not a header: an activity that happens to be called so.
    ("old,Earlier\nA,Start\n", {"old": "Earlier", "A": "Start"}),
    ("A,Start\noriginal,new\n", {"A": "Start", "original": "new"}),
])
def test_a_mapping_file_s_header_is_its_first_line_only(rows, expected):
    """The window says a header is skipped. ``original,new`` was read as
    a mapping (an activity named *original* became *new*), and every line
    whose first name was *Old* was dropped, a real one too."""
    from ucm_app.logdata import _parse_rename_upload
    upload = BytesIO(rows.encode())
    upload.name = "map.csv"
    assert _parse_rename_upload(upload) == expected
