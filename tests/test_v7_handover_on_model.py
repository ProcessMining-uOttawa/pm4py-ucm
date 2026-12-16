"""One hand-over shown on the model, through the app (#350; Streamlit's
test harness).

The Organisation view's *Hand-over network* tab picks a pair of
performers and asks for the Model view, which shows a chip saying what is
highlighted, with *Clear*. The pair is a plain session key: dropped by
*Clear*, when the pair is no longer in the network, and when another log
is opened, and with a note when the data's identities change (the privacy
step, the column mapping, the performer attribute). The picture itself is tested in ``test_handover_on_model.py``.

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
from test_v7_tutorial import _app, _csv, _open  # noqa: E402

from ucm_app import filterwin as fw  # noqa: E402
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
    assert pick.value == ("River", "Lake")
    assert pick.options[0] == "River → Lake · 35 hand-offs"
    _clean(pick.set_value(("Lake", "Hill")).run())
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


# ---- The identity scope (Codex's review of #350) --------------------------
# A label is not an identity: with the privacy step on, River and Lake are
# *Resource 1* and *Resource 2*, which may be the real names of two other
# people of the original log.

#: One D → E hand-off by two people literally named Resource 1 and
#: Resource 2, beside the 37 cases.
_NAMESAKES = (b"zz,D,2026-03-02 12:30,Resource 1,2026-03-02 12:00\n"
              b"zz,E,2026-03-02 13:30,Resource 2,2026-03-02 13:00\n")
_PRIVACY = {"pseudonymise": fw.coerce_privacy(
    {"resources": True, "cases": True})}
_CLEARED = "the data's identities changed"


def _show(at, pair):
    at.session_state["goto_view"] = "Organisation"
    _clean(at.run())
    _clean(at.selectbox(key=hm.PICK).set_value(pair).run())
    _clean(at.button(key="ho_model_go").click().run())
    assert at.session_state["view"] == "Model"
    return _chip(at)


def _notes(at):
    return [i.value for i in at.info if _CLEARED in i.value]


def test_namesakes_are_not_taken_for_one_another_under_privacy():
    """Picked on the original log, *Resource 1 → Resource 2* is one
    hand-off; once the privacy step is on, the same text names River and
    Lake (35 hand-offs). The selection is cleared with a note, never
    looked up again."""
    at = _open(_app(), data=_csv() + _NAMESAKES)
    chip = _show(at, ("Resource 1", "Resource 2"))
    assert chip[0].startswith(":material/route: **Hand-over Resource 1 → "
                              "Resource 2**: 1 hand-off on "), chip
    at.session_state[fw.COMMITTED] = dict(_PRIVACY)
    _clean(at.run())
    assert hm.KEY not in at.session_state
    assert _chip(at) == []
    notes = _notes(at)
    assert len(notes) == 1 and "Resource 1 → Resource 2" in notes[0], notes
    assert "Choose the hand-over again" in notes[0]
    # Said once.
    _clean(at.run())
    assert _notes(at) == [] and _chip(at) == []
    # The picker starts afresh, on the protected network's busiest pair.
    at.session_state["goto_view"] = "Organisation"
    _clean(at.run())
    assert at.selectbox(key=hm.PICK).value == ("Resource 1", "Resource 2")
    assert at.selectbox(key=hm.PICK).options[0] == \
        "Resource 1 → Resource 2 · 35 hand-offs"


def test_turning_the_privacy_step_off_clears_the_pseudonyms_pair():
    """The reverse: picked on the protected log (River and Lake as
    Resource 1 and Resource 2, 35 hand-offs), then the step goes off: the
    same text names the namesakes. Cleared with a note."""
    at = _app()
    at.session_state[fw.COMMITTED] = dict(_PRIVACY)
    at = _open(at, data=_csv() + _NAMESAKES)
    at.session_state[fw.COMMITTED] = dict(_PRIVACY)
    chip = _show(at, ("Resource 1", "Resource 2"))
    assert chip[0].startswith(":material/route: **Hand-over Resource 1 → "
                              "Resource 2**: 35 hand-offs on "), chip
    at.session_state[fw.COMMITTED] = {}
    _clean(at.run())
    assert hm.KEY not in at.session_state and _chip(at) == []
    assert len(_notes(at)) == 1
    # Shown in the Organisation view too, when that is where the change
    # lands.
    at.session_state[fw.COMMITTED] = dict(_PRIVACY)
    _show(at, ("Resource 1", "Resource 2"))
    at.session_state["goto_view"] = "Organisation"
    at.session_state[fw.COMMITTED] = {}
    _clean(at.run())
    assert hm.KEY not in at.session_state
    assert len(_notes(at)) == 1
    assert at.selectbox(key=hm.PICK).value == ("River", "Lake")


def test_an_ordinary_filter_keeps_the_selection():
    """Filters keep the people: the selection stays, counted on the
    filtered log, and no note is said."""
    at = _open(_app())
    chip = _show(at, ("River", "Lake"))
    assert "35 hand-offs" in chip[0], chip
    at.session_state[fw.COMMITTED] = {"require_activities": ("C",)}
    _clean(at.run())
    assert at.session_state[hm.KEY] == {"from": "River", "to": "Lake"}
    assert _notes(at) == []
    assert _chip(at) == [":material/route: **Hand-over River → Lake**: 30 "
                         "hand-offs on 1 edge of the model"], _chip(at)


def test_an_arrow_in_a_name_does_not_merge_two_pairs():
    """*A → B* handing to *C* and *A* handing to *B → C* read alike as
    text; as tuples they stay two choices, each shown as itself."""
    extra = (b"y1,D,2026-03-02 12:30,A \xe2\x86\x92 B,2026-03-02 12:00\n"
             b"y1,E,2026-03-02 13:30,C,2026-03-02 13:00\n"
             b"y2,D,2026-03-02 12:30,A,2026-03-02 12:00\n"
             b"y2,E,2026-03-02 13:30,B \xe2\x86\x92 C,2026-03-02 13:00\n"
             b"y3,D,2026-03-02 12:30,A,2026-03-02 12:00\n"
             b"y3,E,2026-03-02 13:30,B \xe2\x86\x92 C,2026-03-02 13:00\n")
    at = _open(_app(), data=_csv() + extra)
    at.session_state["goto_view"] = "Organisation"
    _clean(at.run())
    options = at.selectbox(key=hm.PICK).options
    assert '"A → B" → "C" · 1 hand-off' in options
    assert '"A" → "B → C" · 2 hand-offs' in options
    _show(at, ("A → B", "C"))
    assert at.session_state[hm.KEY] == {"from": "A → B", "to": "C"}
    assert "1 hand-off on" in _chip(at)[0]
    _show(at, ("A", "B → C"))
    assert at.session_state[hm.KEY] == {"from": "A", "to": "B → C"}
    assert "2 hand-offs on" in _chip(at)[0]


def test_the_scope_is_the_data_s_identities():
    cols = ("case", "step", "end", "", "worker", False, "start")
    base = hm.scope("h1", {}, cols, "org:resource")
    # Ordinary filters keep it.
    assert hm.scope("h1", {"require_activities": ("C",)}, cols,
                    "org:resource") == base
    # The log, the mapping (its sheet), the privacy step and the
    # performer attribute change it.
    assert hm.scope("h2", {}, cols, "org:resource") != base
    assert hm.scope("h1", {}, cols + ("Sheet2",), "org:resource") != base
    assert hm.scope("h1", _PRIVACY, cols, "org:resource") != base
    assert hm.scope("h1", {"pseudonymise": fw.coerce_privacy(
        {"resources": True, "cases": False})}, cols, "org:resource") != \
        hm.scope("h1", _PRIVACY, cols, "org:resource")
    assert hm.scope("h1", {}, cols, "org:role") != base


def test_equal_counts_with_arrows_stay_two_choices():
    """Codex, round 3: ("A", "B → C") and ("A → B", "C"), one hand-off
    each, read differently and each can be picked."""
    extra = (
        "y1,D,2026-03-02 12:30,A → B,2026-03-02 12:00\n"
        "y1,E,2026-03-02 13:30,C,2026-03-02 13:00\n"
        "y2,D,2026-03-02 12:30,A,2026-03-02 12:00\n"
        "y2,E,2026-03-02 13:30,B → C,2026-03-02 13:00\n"
    ).encode()
    at = _open(_app(), data=_csv() + extra)
    for pair in [("A", "B → C"), ("A → B", "C")]:
        at.session_state["goto_view"] = "Organisation"
        _clean(at.run())
        labels = at.selectbox(key=hm.PICK).options
        _show(at, pair)
        assert at.session_state[hm.KEY] == {"from": pair[0], "to": pair[1]}
        assert '"' in _chip(at)[0]
    assert len(labels) == len(set(labels))
