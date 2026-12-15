"""One hand-over shown on the model, through the app (#350; Streamlit's
test harness).

The Organisation view's *Hand-over network* tab picks a pair of
performers and asks for the Model view, which shows a chip saying what is
highlighted, with *Clear*. The pair is a plain session key: dropped by
*Clear*, when the pair is no longer in the network, and when another log
is opened. The picture itself is tested in ``test_handover_on_model.py``.

Needs Streamlit and the app's requirements: CI runs this file in the
``v7-app`` job.
"""
import sys
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))

from test_v7_rail import HARNESS, _xes  # noqa: E402
from test_v7_tutorial import _open  # noqa: E402

from ucm_app import handover_model as hm  # noqa: E402


def _clean(at):
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    return at


def _chip(at):
    return [m.value for m in at.markdown
            if m.value.startswith(":material/route: **Hand-over ")]


@pytest.fixture(scope="module")
def app():
    """The 37 cases (River, Lake, Hill and Pond, one performer per
    activity), open on the Organisation view."""
    at = _open(AppTest.from_string(HARNESS, default_timeout=300))
    _clean(at)
    at.session_state["goto_view"] = "Organisation"
    _clean(at.run())
    assert at.session_state["view"] == "Organisation"
    return at


def test_the_pair_picked_is_shown_on_the_model_and_cleared(app):
    pick = app.selectbox(key=hm.PICK)
    # Most hand-offs first: River → Lake, on 35 cases.
    assert pick.value == "River → Lake"
    assert pick.options[0] == "River → Lake · 35 hand-offs"
    _clean(pick.set_value("Lake → Hill").run())
    _clean(app.button(key="ho_model_go").click().run())
    assert app.session_state["view"] == "Model"
    assert app.session_state[hm.KEY] == {"from": "Lake", "to": "Hill"}
    assert _chip(app) == [
        ":material/route: **Hand-over Lake → Hill**: 30 hand-offs on 1 "
        "edge of the model"]
    assert any("The rest of the model is dimmed" in c.value
               for c in app.caption)
    _clean(app.button(key="ho_model_clear").click().run())
    assert hm.KEY not in app.session_state
    assert _chip(app) == [] and app.session_state["view"] == "Model"


def test_a_pair_no_longer_in_the_network_is_dropped_with_a_note(app):
    app.session_state[hm.KEY] = {"from": "Nobody", "to": "Lake"}
    _clean(app.run())
    assert hm.KEY not in app.session_state
    assert _chip(app) == []
    assert any("Nobody → Lake** is no longer highlighted" in i.value
               for i in app.info)


def test_another_log_drops_the_pair(app):
    app.session_state[hm.KEY] = {"from": "River", "to": "Lake"}
    _clean(app.run())
    assert len(_chip(app)) == 1
    app.session_state["incoming"] = ("resource.xes", _xes("resource"))
    _clean(app.button(key="test_take").click().run())
    assert hm.KEY not in app.session_state
