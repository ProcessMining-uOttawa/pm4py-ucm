"""The view registry behind the V7 view bar (``web/ucm_app/views.py``, #187)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

from sessions.registry import defaults  # noqa: E402
from ucm_app import views  # noqa: E402

def _app_text() -> str:
    """Every module of the web app (``web/ucm_app/*.py``) as one text: what
    the app holds, wherever a piece of it lives."""
    pkg = Path(__file__).resolve().parent.parent / "web" / "ucm_app"
    return "\n".join(f.read_text(encoding="utf-8")
                     for f in sorted(pkg.glob("*.py")))


_SRC = _app_text()


def test_names_are_unique_and_every_view_has_a_known_group():
    names = views.names()
    assert len(names) == len(set(names))
    assert all(v.group in views.GROUPS for v in views.VIEWS)
    assert views.groups() == ["Process (UCM)", "Analytics"]


def test_every_registered_view_is_drawn_by_the_app_and_vice_versa():
    drawn = set(re.findall(r'^if _view == "([A-Za-z]+)":', _SRC, flags=re.M))
    assert drawn == set(views.names())


def test_the_default_view_is_the_projects_default():
    assert views.DEFAULT == defaults()["active_view"]
    assert views.DEFAULT in views.names()


def test_current_falls_back_on_an_unknown_view():
    assert views.current({}) == "Model"
    # Compare was merged into Family (#199): it opens Family's Compare tab.
    state = {"view": "Compare"}
    assert views.current(state) == "Family"
    assert state == {"view": "Family", "_view_tab::Family": "Compare"}
    # A project saved by a newer app may name a view this one lacks.
    assert views.current({"view": "Goal model"}) == "Model"


def test_a_goto_request_is_consumed_once_and_checked():
    state = {"view": "Model", "goto_view": "Dashboards"}
    views.apply_request(state)
    assert state == {"view": "Dashboards"}
    state["goto_view"] = "Nowhere"
    views.apply_request(state)
    assert state == {"view": "Dashboards"}


def test_every_goto_request_in_the_app_names_a_view():
    asked = set(re.findall(r'\["goto_view"\] = "([A-Za-z]+)"', _SRC))
    assert asked and asked <= set(views.names())


def test_the_sidebar_view_radio_is_gone():
    # The views moved to the bar; a second control on "view" would fight it.
    assert 'key="view"' not in _SRC


def _fake_streamlit(monkeypatch, state):
    import types
    fake = types.SimpleNamespace(session_state=state)
    monkeypatch.setitem(sys.modules, "streamlit", fake)


def test_a_stale_bar_value_does_not_undo_a_restored_view(monkeypatch):
    """A restore changes the view on a run that never draws the bar; the
    browser may then send the bar's old value back as a change. That value
    is what the bar showed, so it is not a click."""
    key = views._seg_key("Process (UCM)")
    state = {"view": "Scenarios", views._SHOWN_KEY: "Model", key: "Model"}
    _fake_streamlit(monkeypatch, state)
    views._picked_segment(key)
    assert state["view"] == "Scenarios"
    state.update({views._PICK_KEY: "Model"})
    views._picked_view()
    assert state["view"] == "Scenarios"


def test_a_click_on_another_view_switches(monkeypatch):
    key = views._seg_key("Analytics")
    state = {"view": "Model", views._SHOWN_KEY: "Model", key: "Dashboards"}
    _fake_streamlit(monkeypatch, state)
    views._picked_segment(key)
    assert state["view"] == "Dashboards"
    state.update({views._SHOWN_KEY: "Dashboards",
                  views._GROUP_KEY: "Process (UCM)"})
    views._picked_group()
    assert state["view"] == "Model"


def test_the_organisation_view_needs_performers():
    assert "Organisation" in views.in_group("Process (UCM)")
    org = [v for v in views.VIEWS if v.name == "Organisation"][0]
    assert "performers" in org.needs


def test_the_hand_over_network_lives_in_the_organisation_view_only():
    # Moved, not copied (#198): one mine of the network, in one view.
    assert _SRC.count("handover_svg(_ho_net,") == 1
    # The Model view is its own module since #313.
    from pathlib import Path
    model = (Path(__file__).resolve().parents[1] / "web" / "ucm_app"
             / "model_ui.py").read_text(encoding="utf-8")
    assert "_handover_network(" not in model
    assert 'goto_view"] = "Organisation"' in model


def test_the_open_view_is_green_in_both_segmented_control_markups():
    """Streamlit 1.57 draws an option as a button whose test id says it is
    the open one; 1.68 as a toggle with ``data-variant`` and
    ``data-selected``. The deployment installs the newest 1.x, so the green
    has to be attached to both: with only the first, the bar went back to
    the theme's red after a rebuild."""
    rule = next(r for r in views.CSS.split("}")
                if "--pm-view-bg" in r and "viewbar_wide" in r)
    selectors, _, body = rule.partition("{")
    assert "background: var(--pm-view-bg" in body
    assert '[data-testid="stBaseButton-segmented_controlActive"]' in selectors
    assert ('[data-variant="segmented_control"][data-selected]'
            in selectors)
    assert all(s.strip().startswith(".st-key-viewbar_wide ")
               for s in selectors.split("*/")[-1].split(","))
