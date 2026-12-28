"""The app's windows and views drawn by themselves (Streamlit's test
harness, #312 and #313).

A window or a view that left the app script is a module with a function
that takes what it needs. These tests draw each one from a few lines, on a
small log, with no app around it.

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
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ucm_app import filterwin as fw  # noqa: E402  (no streamlit)

from test_v7_tutorial import COLS, _csv  # noqa: E402

#: The Filters window on the 37 cases: what the script hands it is built
#: here from the same cached functions.
FILTERS = """
import hashlib
import streamlit as st
from ucm_app import filterwin as fw, filterwin_ui as ui
from ucm_app.logdata import _log_filter_options

ss = st.session_state
data, cols = ss["data"], tuple(ss["cols"])
fh = hashlib.sha256(data).hexdigest()[:16]
acts, dmin, dmax, n_cases, n_events = _log_filter_options(
    data, "csv", cols, (), fh, ())
if ss.pop("open", False):
    ui.open_drafts()
ui.window({
    "log_bytes": data, "log_kind": "csv", "csv_columns": cols,
    "file_hash": fh, "rename_map": {}, "log_name": "cases.csv",
    "base_spec": fw.build_spec({}, None, None, None),
    "n_acts": len(acts), "activities": tuple(acts),
    "dmin": dmin, "dmax": dmax, "privacy": (),
})
"""


def _filters(**session):
    at = AppTest.from_string(FILTERS, default_timeout=120)
    at.session_state["data"] = _csv()
    at.session_state["cols"] = list(COLS)
    at.session_state["open"] = True
    for key, value in session.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_the_filters_window_draws_its_tabs_from_a_context():
    at = _filters()
    assert len(at.get("dialog")) == 1
    keys = {b.key for b in at.button}
    assert {f"fw_nav_{tid}" for tid in fw.TAB_IDS} <= keys
    assert {"fw_reset", "fw_cancel", "fw_apply"} <= keys
    # Opening seeded a draft from what is committed: nothing here.
    draft = at.session_state[fw.DRAFT]
    assert draft["filters"] == {} and draft["activity_cap"] is None
    assert at.session_state[fw.TAB] == fw.TAB_IDS[0]
    assert "cases.csv: 4 activities" in " ".join(c.value for c in at.caption)


def test_each_tab_of_the_filters_window_draws():
    for tid in fw.TAB_IDS:
        at = _filters(**{fw.TAB: tid})
        assert at.session_state[fw.TAB] == tid
        assert len(at.get("dialog")) == 1, tid


def _edited(**session):
    """The window open on a draft that differs from what is committed:
    one variant kept in the draft, two committed. (The lines above draw
    the window on every run, so a draft is seeded again after a button;
    the app draws it only in the run that asks for it.)"""
    draft = {"filters": {"variant_ranks": (1, 1)}, "activity_cap": None,
             "variant_cap": None, "min_group": 7}
    return _filters(open=False, **{fw.COMMITTED: {"variant_ranks": (1, 2)},
                                   fw.DRAFT: draft, fw.TAB: "variants"},
                    **session)


def test_apply_commits_the_draft():
    at = _edited()
    at.button(key="fw_apply").click().run()
    ss = at.session_state
    assert dict(ss[fw.COMMITTED]) == {"variant_ranks": (1, 1)}
    assert ss["cfg_privacy_min_group"] == 7


def test_cancel_commits_nothing():
    at = _edited(cfg_privacy_min_group=5)
    at.button(key="fw_cancel").click().run()
    ss = at.session_state
    assert dict(ss[fw.COMMITTED]) == {"variant_ranks": (1, 2)}
    assert ss["cfg_privacy_min_group"] == 5


def test_reset_clears_the_draft_and_commits_nothing():
    committed = {"variant_ranks": (1, 2)}
    at = _filters(**{fw.COMMITTED: dict(committed)})
    at.button(key="fw_reset").click().run()
    ss = at.session_state
    assert ss[fw.DRAFT]["filters"] == {}
    assert dict(ss[fw.COMMITTED]) == committed


# ---- the Organisation view (#313) ----------------------------------------------

ORGANISATION = """
import hashlib
import streamlit as st
from ucm_app import organisation_ui as ui
from ucm_app.inputs import OpenLog

ss = st.session_state
data = ss["data"]
ui.view(ui.Inputs(
    log=OpenLog(
        log_bytes=data, log_kind="csv", csv_columns=tuple(ss["cols"]),
        log_hash=hashlib.sha256(data).hexdigest()[:16],
        log_name="cases.csv", filter_spec=()),
    mined={"jucm": b"<urn/>", "repaired_paths": None},
    noise_threshold=0.2, prune_spec=(),
    resource_attribute=ss.get("performer", "org:resource"),
    cost_columns=(), log_cost_columns=(), currency="",
    clock_calendar_json="", split_attribute=ss.get("split")))
"""


def _organisation(**session):
    at = AppTest.from_string(ORGANISATION, default_timeout=300)
    at.session_state["data"] = _csv()
    at.session_state["cols"] = list(COLS)
    for key, value in session.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _asked_for_the_network():
    """The session key the view sets for this log (by name: the harness's
    session has no list of its keys in every Streamlit version)."""
    import hashlib
    from ucm_app.mining import _handover_flag
    return _handover_flag(hashlib.sha256(_csv()).hexdigest()[:16])


def test_the_organisation_view_imports_without_the_app():
    """The goal #313 measures: the module of a view imports by itself."""
    import importlib
    ui = importlib.import_module("ucm_app.organisation_ui")
    assert callable(ui.view)
    # The open log is the record every view shares; the rest is the
    # view's own.
    assert ui.Inputs._fields == (
        "log", "mined", "noise_threshold", "prune_spec",
        "resource_attribute", "cost_columns", "log_cost_columns",
        "currency", "clock_calendar_json", "split_attribute")


def test_the_organisation_view_draws_from_what_it_is_handed():
    at = _organisation()
    shown = {m.label: m.value for m in at.metric}
    # River, Lake, Hill and Pond: one performer per activity.
    assert shown["Performers"] == "4"
    assert int(shown["Hand-offs"].replace(",", "")) > 0
    # Opening the view is the request to mine the network, for this log.
    assert at.session_state[_asked_for_the_network()] is True
    assert any("Rates & calendar" in tab.label for tab in at.tabs)


def test_the_organisation_view_says_what_it_cannot_do():
    at = _organisation(performer="")
    assert any("needs a performer attribute" in i.value for i in at.info)
    assert not at.metric
    at = _organisation(split="case:region")
    assert any("Not available on a split model" in i.value for i in at.info)
    assert _asked_for_the_network() not in at.session_state


def test_the_view_hands_its_cached_functions_the_log_it_was_given(monkeypatch):
    """Each value of the shared record reaches both cached functions in
    its own place (the review of #331): a swap of two fields of the same
    type would mine another population without failing anything."""
    import hashlib
    from ucm_app import mining
    seen = {}
    for name in ("_handover_network", "_performer_profile"):
        def spy(*args, _name=name, _real=getattr(mining, name)):
            seen[_name] = args
            return _real(*args)
        monkeypatch.setattr(mining, name, spy)
    spec = (("variant_ranks", (1, 3)),)
    at = AppTest.from_string(
        ORGANISATION.replace("filter_spec=()", f"filter_spec={spec!r}"),
        default_timeout=300)
    at.session_state["data"] = _csv()
    at.session_state["cols"] = list(COLS)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    fh = hashlib.sha256(_csv()).hexdigest()[:16]
    assert set(seen) == {"_handover_network", "_performer_profile"}
    for args in seen.values():
        assert args[:3] == (_csv(), "csv", tuple(COLS))
        assert args[4] == spec and args[9] == fh
        assert "cases.csv" not in args      # a name is no identity


def test_the_organisation_view_draws_a_log_without_a_name():
    """``OpenLog.log_name`` may be ``None``; the view names its downloads
    ``log`` then (the review of #331: it raised a TypeError)."""
    assert 'log_name="cases.csv"' in ORGANISATION
    at = AppTest.from_string(
        ORGANISATION.replace('log_name="cases.csv"', "log_name=None"),
        default_timeout=300)
    at.session_state["data"] = _csv()
    at.session_state["cols"] = list(COLS)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any(b.key == "ho_pin_go" for b in at.button)


# ---- the authorisation check (#349) ----------------------------------------------

def test_the_organisation_view_checks_the_permissions_it_finds():
    """No role on this log: an A by River is permitted by her resource row,
    a B is undetermined (no role, no row for Lake), C and X (34) unchecked."""
    perms = {"rows": [["A", "resource", "River"], ["B", "role", "Boss"]]}
    at = _organisation(cfg_permissions=perms)
    assert any("Authorisation" in tab.label for tab in at.tabs)
    shown = {m.label: m.value for m in at.metric}
    assert shown["Checked events"] == "72"
    assert shown["Violations"] == "0"
    assert shown["Undetermined"] == "35"
    assert shown["Not checked"] == "34"
    assert any("no role column" in c.value for c in at.caption)
    assert any(b.key == "org_auth_btn" for b in at.button)


def test_the_organisation_view_offers_to_set_up_permissions():
    at = _organisation()
    assert any("No permissions yet" in m.value for m in at.markdown)
    at.button(key="org_auth_btn").click().run()
    assert at.session_state["_auth_requested"] is True


AUTH = """
import hashlib
import streamlit as st
from ucm_app import authorisation_ui as ui

ss = st.session_state
ss["log_bytes"] = ss["data"]
ss["log_kind"] = "csv"
ss["log_hash"] = hashlib.sha256(ss["data"]).hexdigest()[:16]
ss["applied_csv_columns"] = tuple(ss["cols"])
if ss.pop("open", False):
    ui._open_authorisation_window()
elif ui._DRAFT in ss:
    ui._authorisation_window()
"""


def _auth(**session):
    at = AppTest.from_string(AUTH, default_timeout=120)
    at.session_state["data"] = _csv()
    at.session_state["cols"] = list(COLS)
    at.session_state["open"] = True
    for key, value in session.items():
        at.session_state[key] = value
    return _clean(at.run())


def test_the_authorisation_window_suggests_and_applies():
    at = _auth()
    assert len(at.get("dialog")) == 1
    g = at.session_state["_auth_gen"]
    # No role column: Suggest reads the resources.
    at.button(key=f"auth_suggest_{g}").click().run()
    _clean(at)
    draft = at.session_state[__import__("ucm_app.authorisation_ui",
                                        fromlist=["_DRAFT"])._DRAFT]
    assert sorted(draft["rows"]) == [["A", "resource", "River", True],
                                     ["B", "resource", "Lake", True],
                                     ["C", "resource", "Hill", True],
                                     ["X", "resource", "Pond", True]]
    assert any("0** of 106 checked" in i.value for i in at.info)
    at.button(key="auth_apply").click().run()
    _clean(at)
    assert sorted(at.session_state["cfg_permissions"]["rows"]) == sorted(
        draft["rows"])
    from ucm_app.authorisation_ui import _DRAFT
    assert _DRAFT not in at.session_state     # the draft is dropped


def test_cancel_keeps_what_is_committed():
    perms = {"rows": [["A", "resource", "River"]]}
    at = _auth(cfg_permissions=perms)
    g = at.session_state["_auth_gen"]
    at.button(key=f"auth_clear_{g}").click().run()
    at.button(key="auth_cancel").click().run()
    _clean(at)
    assert at.session_state["cfg_permissions"] == perms


def _twenty_and_one() -> bytes:
    """Twenty Approve events by Clerks, one by a Manager (1/21 < 5 %)."""
    rows = ["case,step,end,role,worker"]
    for i in range(21):
        role, who = ("Manager", "Sky") if i == 20 else ("Clerk", "River")
        rows.append(f"c{i:02d},Approve,2026-03-02 10:{i:02d},{role},{who}")
    return ("\n".join(rows) + "\n").encode()


def _auth_roles(**session):
    at = AppTest.from_string(AUTH, default_timeout=120)
    at.session_state["data"] = _twenty_and_one()
    at.session_state["cols"] = ["case", "step", "end", "role", "worker"]
    at.session_state["open"] = True
    for key, value in session.items():
        at.session_state[key] = value
    return _clean(at.run())


def test_the_permitted_ticks_survive_apply_and_reopen():
    """The maintainer's bug (#349 review): the table means what it looks
    like. Suggest lists every pair with its share, unticks the rare one,
    the preview counts it as the listed exception, Apply keeps the ticks
    and reopening shows them."""
    from ucm_app.authorisation_ui import _DRAFT
    at = _auth_roles()
    g = at.session_state["_auth_gen"]
    at.button(key=f"auth_suggest_{g}").click().run()
    _clean(at)
    g = at.session_state["_auth_gen"]
    assert at.session_state[_DRAFT]["rows"] == [
        ["Approve", "role", "Clerk", True],
        ["Approve", "role", "Manager", False]]
    shown = at.session_state[f"_auth_df_{g}"]
    assert list(shown["Permitted"]) == [True, False]
    assert list(shown["Share"].round(4)) == [round(20 / 21, 4),
                                             round(1 / 21, 4)]
    said = " ".join(i.value for i in at.info)
    assert "**1** of 21 checked" in said and "**1** of them" in said
    at.button(key="auth_apply").click().run()
    _clean(at)
    committed = at.session_state["cfg_permissions"]
    assert committed == {"rows": [["Approve", "role", "Clerk", True],
                                  ["Approve", "role", "Manager", False]],
                         "checked": ["Approve"]}
    assert _DRAFT not in at.session_state
    # Reopened (a new harness: AppTest keeps the closed dialog's widgets),
    # the window seeds its table from what Apply committed.
    again = _auth_roles(cfg_permissions=committed)
    g = again.session_state["_auth_gen"]
    assert list(again.session_state[f"_auth_df_{g}"]["Permitted"]) == [
        True, False]
    assert list(again.session_state[f"_auth_df_{g}"]["Name"]) == [
        "Clerk", "Manager"]


def test_an_activity_with_no_one_permitted_stays_checked():
    """A shared bundle may leave an activity with no row (coverage kept):
    the window shows it, says why, and Apply keeps it checked."""
    perms = {"rows": [], "checked": ["Approve"], "left_out": 1}
    at = _auth_roles(cfg_permissions=perms)
    g = at.session_state["_auth_gen"]
    shown = at.session_state[f"_auth_df_{g}"]
    assert list(shown["Activity"]) == ["Approve"]
    assert any("left out when the project was shared" in c.value
               for c in at.caption)
    assert any("**21** of 21 checked" in i.value for i in at.info)
    at.button(key="auth_apply").click().run()
    _clean(at)
    assert at.session_state["cfg_permissions"] == perms
    # Clearing the table on purpose checks nothing.
    at = _auth_roles(cfg_permissions=perms)
    g = at.session_state["_auth_gen"]
    at.button(key=f"auth_clear_{g}").click().run()
    at.button(key="auth_apply").click().run()
    _clean(at)
    assert at.session_state["cfg_permissions"] is None


def test_the_tab_does_not_call_a_result_with_nothing_judged_a_pass():
    """No role on this log and no resource row matching: every checked
    event is undetermined, which is not a green success."""
    perms = {"rows": [["A", "role", "Boss", True]]}
    at = _organisation(cfg_permissions=perms)
    assert not at.success
    assert any("No event could be judged" in w.value for w in at.warning)


# ---- the Time tab between two valid states (the review of #327-#331) ------------

def _five_days() -> bytes:
    """Five cases, one a day, each of one activity that starts at 10:00
    and completes at 12:00."""
    return b"case,step,end,worker,start\n" + b"".join(
        f"c{i},A,2026-03-0{i} 12:00,Alice,2026-03-0{i} 10:00\n".encode()
        for i in range(1, 6))


def _clean(at):
    assert not at.exception, [e.value for e in at.exception]
    return at


def _time_tab(script=FILTERS):
    at = AppTest.from_string(script, default_timeout=120)
    at.session_state["data"] = _five_days()
    at.session_state["cols"] = list(COLS)
    at.session_state["open"] = True
    at.session_state[fw.TAB] = "time"
    return _clean(at.run())


def _day(n):
    from datetime import date
    return date(2026, 3, n)


def test_a_mode_chosen_after_whole_log_is_the_one_a_new_range_takes():
    """It used to be the mode of the range before: *Whole log* removed the
    dates and left that mode with the filters, where it won over the one
    chosen next."""
    at = _time_tab()
    _clean(at.date_input(key="fw_to").set_value(_day(3)).run())
    assert at.session_state[fw.DRAFT]["filters"]["time_mode"] \
        == fw.DEFAULT_TIME_MODE
    _clean(at.button(key="fw_whole").click().run())
    assert "time_mode" not in at.session_state[fw.DRAFT]["filters"]
    _clean(at.button(key="fw_mode_events").click().run())
    _clean(at.date_input(key="fw_to").set_value(_day(4)).run())
    assert at.session_state[fw.DRAFT]["filters"]["time_mode"] == "events"


def test_a_mode_chosen_on_the_whole_range_is_the_one_applied():
    """The same through the date boxes: back to the whole range by hand,
    another mode, a new range, Apply."""
    at = _time_tab()
    _clean(at.date_input(key="fw_to").set_value(_day(3)).run())
    _clean(at.date_input(key="fw_to").set_value(_day(5)).run())
    _clean(at.button(key="fw_mode_case_started").click().run())
    _clean(at.date_input(key="fw_from").set_value(_day(2)).run())
    _clean(at.button(key="fw_apply").click().run())
    committed = dict(at.session_state[fw.COMMITTED])
    assert committed["time_mode"] == "case_started"
    assert committed["time_from"].startswith("2026-03-02")


def test_a_whole_range_keeps_the_mode_as_a_preference_only():
    at = _time_tab()
    _clean(at.button(key="fw_mode_events").click().run())
    _clean(at.date_input(key="fw_to").set_value(_day(3)).run())
    _clean(at.button(key="fw_whole").click().run())
    draft = at.session_state[fw.DRAFT]
    assert draft["filters"] == {} and draft["mode"] == "events"


def test_crossed_dates_are_shown_as_they_are_used():
    """*To* before *From* is read as the range between the two; the boxes
    now show that range (they kept the crossed dates, and so did the
    chart)."""
    at = _time_tab()
    _clean(at.date_input(key="fw_to").set_value(_day(2)).run())
    _clean(at.date_input(key="fw_from").set_value(_day(4)).run())
    draft = at.session_state[fw.DRAFT]["filters"]
    assert (draft["time_from"][:10], draft["time_to"][:10]) == (
        "2026-03-02", "2026-03-04")
    for widget, key in (("fw_from", "time_from"), ("fw_to", "time_to")):
        assert at.date_input(key=widget).value.isoformat() == draft[key][:10]


def test_the_day_a_case_starts_on_can_be_chosen():
    """An activity that starts at 23:00 and completes after midnight: the
    case starts the day before its only timestamp, and *First event in
    the window* reads that start."""
    import hashlib
    from ucm_app.logdata import _log_filter_options
    data = (b"case,step,end,worker,start\n"
            b"c1,A,2026-03-02 00:01,Alice,2026-03-01 23:00\n")
    options = _log_filter_options(
        data, "csv", tuple(COLS), (), hashlib.sha256(data).hexdigest()[:16],
        ())
    assert options[1:3] == ("2026-03-01", "2026-03-02")


# ---- one opening of the window, as the app draws it ----------------------------

#: The window drawn only from its opening to its Apply or Cancel, as the
#: script does; ``FILTERS`` draws it on every run, so a draft is seeded
#: again after a button and a test cannot see that it was removed.
ONE_OPENING = FILTERS.replace(
    "if ss.pop(\"open\", False):\n    ui.open_drafts()\nui.window({",
    "if ss.pop(\"open\", False):\n    ui.open_drafts()\n"
    "ss[\"drawn\"] = fw.DRAFT in ss\n"
    "if ss[\"drawn\"]:\n  ui.window({").replace(
    "\n})\n", "\n  })\n")


def test_the_one_opening_script_is_the_window_s_own():
    assert ONE_OPENING != FILTERS and "if ss[\"drawn\"]:" in ONE_OPENING
    compile(ONE_OPENING, "one_opening", "exec")


@pytest.mark.parametrize("button, kept", [("fw_apply", True),
                                          ("fw_cancel", False)])
def test_a_closed_window_leaves_no_draft_and_opens_on_what_is_committed(
        button, kept):
    at = _time_tab(ONE_OPENING)
    _clean(at.date_input(key="fw_to").set_value(_day(3)).run())
    assert at.session_state[fw.DRAFT]["filters"]["time_to"]
    _clean(at.button(key=button).click().run())
    if at.session_state["drawn"]:        # a button that asks for a rerun
        _clean(at.run())
    ss = at.session_state
    assert fw.DRAFT not in ss and not ss["drawn"]
    committed = dict(ss[fw.COMMITTED]) if fw.COMMITTED in ss else {}
    assert ("time_to" in committed) is kept
    # The next opening, in a session that holds what this one committed
    # (the harness keeps a copy of a closed dialog's widgets and cannot
    # draw them again in the same session).
    again = AppTest.from_string(ONE_OPENING, default_timeout=120)
    again.session_state["data"] = _five_days()
    again.session_state["cols"] = list(COLS)
    again.session_state["open"] = True
    again.session_state[fw.TAB] = "time"
    if committed:
        again.session_state[fw.COMMITTED] = committed
    _clean(again.run())
    assert again.session_state[fw.DRAFT]["filters"] == committed
    assert again.date_input(key="fw_to").value == _day(3 if kept else 5)


def test_a_card_that_leaves_the_window_drops_its_draft():
    """*Changes not applied are dropped*, the window says under its Next
    steps cards. A card that opens another window left the draft in the
    session instead (the review of #327-#331): nothing called Cancel."""
    import hashlib
    fh = hashlib.sha256(_five_days()).hexdigest()[:16]
    at = AppTest.from_string(ONE_OPENING, default_timeout=120)
    ss = at.session_state
    ss["data"], ss["cols"], ss["open"] = _five_days(), list(COLS), True
    ss["log_hash"] = fh
    ss["_guide_facts_last"] = {
        "has_log": True, "n_cases": 5, "n_events": 5, "n_activities": 1,
        "n_variants": 1, "mined": True, "views_seen": ("Model",)}
    ss["_guide_facts_for"] = ((), fh, tuple(COLS))
    _clean(at.run())
    assert fw.DRAFT in at.session_state
    _clean(at.button(key="guide_here_filter_rename").click().run())
    ss = at.session_state
    assert ss["_rename_requested"] is True
    assert fw.DRAFT not in ss and not ss["drawn"]


# ---- the Dashboards view (#313, the first that was script body) -----------------

DASHBOARDS = """
import hashlib
import streamlit as st
from ucm_app import dashboards_ui as ui
from ucm_app.inputs import OpenLog

ss = st.session_state
data = ss["data"]
ss["reports"] = 0
ss.pop("facts", None)


def report():
    ss["reports"] += 1
    return ""


table = ui.view(ui.Inputs(
    log=OpenLog(
        log_bytes=data, log_kind="csv", csv_columns=tuple(ss["cols"]),
        log_hash=hashlib.sha256(data).hexdigest()[:16],
        log_name="cases.csv", filter_spec=tuple(ss.get("spec", ()))),
    mined={"jucm": b"<urn/>", "repaired_paths": None},
    noise_threshold=0.2, prune_spec=(),
    resource_attribute=ss.get("performer", ""),
    cost_columns=(), currency="", clock_calendar_json="",
    split_attribute=None, replay_ok=False, theme="light",
    model_heat={}, family_report=report))
ss["facts"] = (table.n_cases, table.n_events, table.log_name)
"""


def _dashboards(**session):
    at = AppTest.from_string(DASHBOARDS, default_timeout=300)
    at.session_state["data"] = _csv()
    at.session_state["cols"] = list(COLS)
    for key, value in session.items():
        at.session_state[key] = value
    return at.run()


def test_the_dashboards_view_imports_without_the_app():
    import importlib
    module = importlib.import_module("ucm_app.dashboards_ui")
    assert module.view is module._dashboards_view
    assert module.Inputs._fields[0] == "log"
    assert "ucm_app.app" not in sys.modules


def test_the_dashboards_view_returns_the_table_its_page_was_built_from():
    at = _clean(_dashboards())
    # The filtered log's 37 cases, named by the file's stem (#265).
    assert at.session_state["facts"] == (37, 106, "cases")
    assert at.session_state["reports"] == 1
    assert any("About these numbers" in e.label for e in at.expander)
    # No performer attribute: nothing to mine a hand-over network from.
    assert not any(b.key == "ho_mine_dash" for b in at.button)


def test_the_dashboards_view_measures_the_filter_it_is_handed():
    at = _clean(_dashboards(spec=[("variant_ranks", (1, 1))]))
    assert at.session_state["facts"][0] == 30


def test_the_dashboards_view_offers_the_hand_over_network_once():
    at = _clean(_dashboards(performer="org:resource"))
    assert any(b.key == "ho_mine_dash" for b in at.button)
    assert _asked_for_the_network() not in at.session_state


def test_a_table_that_cannot_be_built_stops_the_view_and_returns_nothing():
    """The script stopped there; so does the view, before the family's
    report is asked for, and the caller is handed no table of an earlier
    run."""
    at = _dashboards(cols=["no such column"] + list(COLS)[1:])
    assert any("Could not prepare dashboard data" in e.value
               for e in at.error)
    assert "facts" not in at.session_state
    assert at.session_state["reports"] == 0


# ---- kept from the review of #327-#331 -----------------------------------------

def _spanning() -> bytes:
    """Four cases; ``c1`` starts on 1 March and ends on the 3rd, the
    others start and end on one day (the 3rd, 4th and 5th)."""
    rows = ["case,step,end,worker,start",
            "c1,A,2026-03-01 12:00,Alice,2026-03-01 10:00",
            "c1,B,2026-03-03 12:00,Alice,2026-03-03 10:00"]
    rows += [f"c{i},A,2026-03-0{i + 1} 12:00,Alice,2026-03-0{i + 1} 10:00"
             for i in (2, 3, 4)]
    return ("\n".join(rows) + "\n").encode()


def test_the_cases_kept_are_those_of_the_mode_shown():
    """The defect behind the first finding, in cases: a window from 2
    March applied as *First event in the window* must leave out the case
    that started on the 1st, which *Touching the window* (the mode of the
    range before) keeps."""
    import hashlib
    from ucm_app.logdata import _filtered_log_df
    data = _spanning()
    at = AppTest.from_string(FILTERS, default_timeout=120)
    at.session_state["data"], at.session_state["cols"] = data, list(COLS)
    at.session_state["open"] = True
    at.session_state[fw.TAB] = "time"
    _clean(at.run())
    _clean(at.date_input(key="fw_to").set_value(_day(4)).run())
    _clean(at.button(key="fw_whole").click().run())
    _clean(at.button(key="fw_mode_case_started").click().run())
    _clean(at.date_input(key="fw_from").set_value(_day(2)).run())
    _clean(at.button(key="fw_apply").click().run())
    committed = dict(at.session_state[fw.COMMITTED])

    def kept(filters):
        df = _filtered_log_df(
            data, "csv", tuple(COLS), fw.build_spec({}, None, None, filters),
            hashlib.sha256(data).hexdigest()[:16])
        return (sorted(df["case:concept:name"].unique()), len(df))

    assert kept(committed) == (["c2", "c3", "c4"], 3)
    # What the same dates gave under the mode that used to stay behind.
    assert kept(dict(committed, time_mode="traces_intersecting")) == (
        ["c1", "c2", "c3", "c4"], 5)


def test_a_network_that_failed_once_is_mined_on_the_next_run(monkeypatch):
    """The view records the request before it mines. A computation that
    fails leaves the request in place and nothing cached: the next run
    mines again (the review of #330)."""
    from ucm_app import mining
    real, calls = mining._handover_network, []

    def flaky(*args):
        calls.append(len(calls))
        if len(calls) == 1:
            raise RuntimeError("no Graphviz today")
        return real(*args)
    monkeypatch.setattr(mining, "_handover_network", flaky)
    at = _organisation()
    assert any("could not be mined: no Graphviz today" in w.value
               for w in at.warning)
    assert not at.metric
    assert at.session_state[_asked_for_the_network()] is True
    _clean(at.run())
    assert {m.label: m.value for m in at.metric}["Performers"] == "4"
    assert len(calls) >= 2


# ---- the page shows the table it was handed (the review of #333) ---------------
# The page is cached, and its table is not part of the cache's key: every
# input of the table must be. No cache is cleared between two renders here.

def _page(**session):
    """The view drawn alone; what its page holds, and what its table
    holds, as the page serialises a table."""
    import json
    import re
    source = DASHBOARDS.replace(
        'log_name="cases.csv"', 'log_name=ss.get("name", "cases.csv")'
    ).replace('currency=""', 'currency=ss.get("currency", "")')
    assert source.count('ss.get("name"') == 1
    assert source.count('ss.get("currency"') == 1
    source += ('\npayload = table.to_payload()\n'
               'ss["log"], ss["buffers"] = payload["log"], '
               'payload["buffers"]\n')
    at = AppTest.from_string(source, default_timeout=300)
    at.session_state["data"] = session.pop("data", None) or _csv()
    at.session_state["cols"] = session.pop("cols", None) or list(COLS)
    for key, value in session.items():
        at.session_state[key] = value
    _clean(at.run())
    pages = [f.proto.srcdoc for f in at.get("iframe")
             if 'id="pm-data"' in f.proto.srcdoc]
    assert len(pages) == 1
    shown = json.loads(re.search(r'id="pm-data">(.*?)</script>', pages[0],
                                 re.S).group(1))["payload"]
    return at.session_state, shown


def test_the_page_names_the_log_it_was_handed_not_the_one_before():
    """The same bytes under two names (two people, one server): the
    second page carried the first one's file name."""
    _page(name="first-reviewed.csv")
    ss, shown = _page(name="second-reviewed.csv")
    assert shown["log"] == ss["log"]
    assert shown["log"]["name"] == "second-reviewed"


def test_the_page_follows_the_currency():
    _page(name="money.csv", currency="CAD")
    ss, shown = _page(name="money.csv", currency="EUR")
    assert shown["log"] == ss["log"]


def test_the_page_follows_the_column_mapping():
    """Ten cases that end at noon, two start columns with the same times
    in opposite orders: the figures of the whole log are the same, each
    case's are not, and the page kept the first mapping's."""
    lines = ["case,step,end,worker,start,other"]
    lines += [f"c{i},A,2026-03-02 12:00,Alice,2026-03-02 11:{i:02d},"
              f"2026-03-02 11:{11 - i:02d}" for i in range(1, 11)]
    data = ("\n".join(lines) + "\n").encode()
    _, first = _page(data=data)
    ss, shown = _page(data=data, cols=list(COLS)[:-1] + ["other"])
    assert ss["buffers"] != first["buffers"]
    assert shown["buffers"] == ss["buffers"]


def test_the_dashboards_view_draws_a_log_without_a_name():
    ss, shown = _page(name=None)
    assert shown["log"]["name"] == "log"


# ---- the windows that left the script with #312 ----------------------------------

WINDOW_MODULES = {
    "overlay_ui": ("_overlay_window", "_open_overlay_window"),
    "decomp_ui": ("_decomp_window", "_decomp_edit"),
    "rename_ui": ("_rename_dialog",),
    "split_ui": ("_split_dialog",),
    "columns_ui": ("_columns_window", "_column_mapper", "_wide_mapper"),
    "costmodel_ui": ("_cost_model_window", "_active_cost_model"),
    "calendar_ui": ("_calendar_window", "_open_calendar_window"),
    "authorisation_ui": ("_authorisation_window",
                         "_open_authorisation_window", "authorisation_tab"),
    # Open, Save and project restore (#314).
    "projects_ui": ("_open_dialog", "_save_dialog"),
    "projects_log": ("_accept_log_bytes", "_normalise_log"),
    "projects_restore": ("_apply_project_config",),
    "bridges": (),
    # Not a window: the rail, which left the script with #313.
    "rail_ui": ("rail",),
}


@pytest.mark.parametrize("module", sorted(WINDOW_MODULES))
def test_a_window_s_module_imports_without_the_app(module):
    """In a fresh interpreter: here, the app may already be loaded by
    another test. A module that reached for the script would fail."""
    import subprocess
    names = WINDOW_MODULES[module]
    code = (f"import sys; sys.path.insert(0, {str(ROOT / 'web')!r}); "
            f"import ucm_app.{module} as m; "
            f"assert all(callable(getattr(m, n)) for n in {names!r}); "
            "assert 'ucm_app.app' not in sys.modules")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True,
                          text=True, cwd=str(ROOT))
    assert done.returncode == 0, done.stderr[-800:]


def test_the_rail_returns_what_the_script_reads_of_it():
    """The rail's block became a function (#313). What the rest of the
    script, the views and the Save window read of it comes back in one
    record, which the script binds under the names its code uses: a name
    the script reads and the record lacks would keep an older value, or
    none. Held here by the script's own unpacking."""
    import ast
    from ucm_app import rail_ui
    app = ast.parse((ROOT / "web" / "ucm_app" / "app.py").read_text(
        encoding="utf-8"))
    unpack = next(
        n for n in app.body if isinstance(n, ast.Assign)
        and isinstance(n.value, ast.Name) and n.value.id == "_rail_now")
    bound = [e.id for e in unpack.targets[0].elts]
    assert [b.lstrip("_") for b in bound] == list(rail_ui.Rail._fields)
    # The settings every view is handed, and the three places the script
    # fills after the rail.
    assert {"noise_threshold", "resource_attribute", "cost_columns",
            "currency", "notation", "overlay_nodes", "overlay_edges",
            "replay_enabled", "clock_calendar_json"} <= set(bound)
    assert {"_rail_card", "_split_slot", "_transforms_slot"} <= set(bound)
    assert rail_ui.Inputs._fields == ("version", "prerelease")



@pytest.mark.parametrize("asked, kept", [
    ("keep numbers only", "numbers"), ("drop", "numbers"),
    ("pseudonymise", "numbers"), ("keep", None)])
def test_a_cost_written_as_text_keeps_its_numbers_only(monkeypatch, asked,
                                                       kept):
    """#381: a name typed among the amounts could not be taken out, since
    the Privacy tab did not list the cost columns."""
    from types import SimpleNamespace

    from ucm_app import filterwin_ui as ui
    draft = {"filters": {}, "priv_rows": ["fee"], "priv_numeric": []}
    got = []
    monkeypatch.setattr(ui, "st", SimpleNamespace(session_state={
        "fw_priv_on": True, "cfg_cost_cols": ["fee"],
        "fw_priv_attrs": {"edited_rows": {"0": {"Action": asked}}}}))
    monkeypatch.setattr(ui, "_fw_draft", lambda: draft)
    monkeypatch.setattr(ui, "_fw_priv_set", lambda ctx, new: got.append(new))
    ui._fw_priv_changed({})
    assert dict(dict(got[0])["attributes"]).get("fee") == kept
    assert bool(draft["priv_notes"]) is (asked in ("drop", "pseudonymise"))
