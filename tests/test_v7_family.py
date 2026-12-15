"""A mined family between the Family view, the Dashboards and a project
(Streamlit's test harness; the review of #334-#336).

A family is mined in one view and read in two: the Family view's tabs and
the session report of the Dashboards. What says whether a kept family is
still the one to show is in two places, the script (on every view) and the
Cells tab (only when it is drawn). These tests go from one view to the
other, since each tab alone would not show a family that outlived what it
was mined from.

Needs Streamlit and the app's requirements: CI runs this file in the
``v7-app`` job.
"""
import json
import re
import sys
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_v7_tutorial import _app, _open  # noqa: E402

COLS = ["case", "step", "end", "", ""]
#: Twelve cases, A then B on a Monday morning, in two teams of six; every
#: event costs 25.
DATA = ("case,step,end,team,cost\n" + "".join(
    f"c{i},{a},2026-03-02 {h}:00,{i % 2 + 1}X,25\n"
    for i in range(12) for a, h in (("A", 10), ("B", 11)))).encode()


def _config(**changes):
    config = dict(active_view="Family", family_attrs=["team"],
                  family_min_cases=1, cost_columns=["cost"], currency="CAD",
                  overlay_nodes=["traversal_frequency"],
                  overlay_edges=["traversal_frequency"])
    config.update(changes)
    return config


def _clean(at):
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    return at


def _mined():
    """The app on the Family view, the family by team mined (a project
    that holds a family mines it once on its own)."""
    at = _open(_app(), data=DATA, cols=COLS, config=_config())
    _clean(at.run())
    assert at.session_state["family_result"]["stats"].has_cost
    return at


def _report(at):
    """What the Dashboards page embeds as the family's report: its data,
    or ``None`` when the page holds no Family section."""
    at.session_state["goto_view"] = "Dashboards"
    _clean(at.run())
    page = next(f.proto.srcdoc for f in at.get("iframe")
                if 'id="pm-data"' in f.proto.srcdoc)
    html = json.loads(re.search(r'id="pm-data">(.*?)</script>', page,
                                re.S)[1])["familyReport"]
    if not html:
        return None
    return json.JSONDecoder().raw_decode(html.split("const DATA = ", 1)[1])[0]


def test_the_report_in_the_dashboards_is_in_the_project_s_currency():
    """The Family view's own report was; the one the session report
    embeds had none. A currency is how figures are written, so changing
    it re-mines nothing."""
    at = _mined()
    data = _report(at)
    assert data["hasCost"] and data["currency"] == "CAD"
    at.session_state["cfg_currency"] = "EUR"
    assert _report(at)["currency"] == "EUR"


@pytest.mark.parametrize("change", ["cost", "calendar"])
def test_a_family_mined_with_other_costs_or_another_clock_is_not_reported(
        change):
    """Seen from the Dashboards, where the Cells tab does not run: the
    cost column removed, or the working clock switched on, and the
    session report went on showing the family's old costs and times."""
    at = _mined()
    assert _report(at)["hasCost"]
    if change == "cost":
        at.session_state["cfg_cost_cols"] = []
    else:
        from pm4py_ucm.util.timing import BusinessCalendar
        at.session_state["cfg_calendar"] = BusinessCalendar(
            week={0: "13:00-17:00"}).to_dict()
        at.session_state["cfg_clock"] = "working"
    assert _report(at) is None
    assert "family_result" not in at.session_state


def test_a_family_mined_again_without_the_replay_is_drawn_from_itself():
    """Mined with the replay, then with the replay dropped: the second
    family had the first one's fingerprint, and its grid came out of the
    cache as the first one's drawing. Compared with a fresh drawing of
    the same family, the cache left warm."""
    from ucm_app import family_ui
    at = _mined()
    ss = at.session_state

    def grid():
        svg, error = family_ui._render_family_grid_svg(
            ss["family_fp"], "ucm", ss["family_result"]["family"])
        assert svg and not error, error
        return svg

    with_replay, first_fp = grid(), ss["family_fp"]
    ss["replay_choice"] = dict(ss["replay_choice"], choice="drop")
    _clean(at.run())
    assert "family_result" not in ss
    _clean(at.button(key="run_family").click().run())
    assert ss["family_fp"] != first_fp
    warm = grid()
    family_ui._render_family_grid_svg.clear()
    fresh = grid()
    assert fresh != with_replay
    assert warm == fresh


def test_a_project_without_a_family_shows_none_on_the_same_log():
    """The same bytes opened as another project, one that defines no
    family: its Dashboards named the first project's attribute."""
    at = _mined()
    assert _report(at)["attributes"] == ["team"]
    _open(at, data=DATA, cols=COLS,
          config=_config(active_view="Dashboards", family_attrs=[]))
    assert at.session_state["cfg_family_attrs"] == []
    assert _report(at) is None
    for key in ("family_result", "family_fp", "family_attrs_mined"):
        assert key not in at.session_state, key


def test_a_project_with_the_same_family_mines_it_again():
    """The other side of the one above: reopening a project that does
    define the family gives its report, once its Cells tab has run."""
    at = _mined()
    assert _report(at)["attributes"] == ["team"]
    _open(at, data=DATA, cols=COLS, config=_config(currency="EUR"))
    _clean(at.run())
    assert at.session_state["family_attrs_mined"] == ["team"]
    data = _report(at)
    assert data["attributes"] == ["team"] and data["currency"] == "EUR"


@pytest.mark.parametrize("name", ["model", "scenarios", "family"])
def test_a_view_draws_a_log_without_a_name(monkeypatch, name):
    """``OpenLog.log_name`` may be ``None``: each view names its files
    ``log`` then, as Organisation and Dashboards do. Model, Scenarios
    after a synthesis and Family's Compare tab raised a TypeError."""
    from importlib import import_module
    module = import_module(f"ucm_app.{name}_ui")
    real, drawn = module.view, []

    def unnamed(inputs):
        drawn.append(name)
        return real(inputs._replace(log=inputs.log._replace(log_name=None)))

    monkeypatch.setattr(module, "view", unnamed)
    at = _mined()
    if name == "family":
        at.session_state["family_tab"] = ":material/balance: Compare"
    else:
        at.session_state["goto_view"] = name.capitalize()
    _clean(at.run())
    if name == "scenarios":
        _clean(at.button(key="run_synth").click().run())
        assert at.session_state["synth_result"]
    assert drawn
