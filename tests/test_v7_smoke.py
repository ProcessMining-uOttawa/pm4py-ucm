"""The V7 web app starts (web/streamlit_app_v7.py).

The rest of the suite reaches the app's helpers by slicing its source, so
that it runs without Streamlit; nothing there executes the script itself.
These tests do, through Streamlit's own test harness, with the
dependencies the deployment installs (``web/requirements.txt``). They are
skipped where Streamlit is not installed; the ``v7-app`` job of
``.github/workflows/tests.yml`` installs it and runs them.

What they cover: the launcher, every import of ``ucm_app/app.py``, the
rail and the start page, a bundled sample mined into the Model view, and
each other view opened once with its default settings. They check that
nothing fails, not what the views show, and they do not go through the
Open window's column step (the harness does not carry a dialog across the
rerun that closes it).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("pm4py")

from streamlit.testing.v1 import AppTest  # noqa: E402

import pm4py_ucm  # noqa: E402

LAUNCHER = Path(__file__).resolve().parent.parent / "web" / "streamlit_app_v7.py"


def _texts(at) -> str:
    """Everything the page and the rail say in markdown and captions."""
    return "\n".join(str(e.value) for kind in ("markdown", "caption")
                     for e in getattr(at, kind))


@pytest.fixture(scope="module")
def app():
    at = AppTest.from_file(str(LAUNCHER), default_timeout=300).run()
    assert not at.exception, [str(e.value) for e in at.exception]
    return at


def test_the_start_page_renders(app):
    keys = {b.key for b in app.button}
    # The rail's two entry points and the start page's own.
    assert {"open_btn", "save_btn", "open_btn_main"} <= keys
    assert any(k.startswith("start_open_") for k in keys if k)
    assert "Use Case Map" in _texts(app)


def test_the_rail_names_the_version_that_is_running(app):
    """The label is the imported library's version: it read 0.10.0a2 under
    the 0.10.0a3 app while the launcher kept the previous library. The
    rail's byline links to that release (a pre-release's banner names it
    too, but a final release has no banner: 0.10.0 found this)."""
    v = pm4py_ucm.__version__
    assert f'releases/tag/v{v}"' in _texts(app)
    assert f">v{v}</a>." in _texts(app)


def test_the_rail_says_when_the_fast_miner_is_on(app, monkeypatch):
    """The staging app mines with the fast inductive miner; the rail says so
    under the version (the Model view's help text alone went unseen). Off
    by default; the badge follows the deployment's choice."""
    from pm4py_ucm.algo.discovery import miner
    from pm4py_ucm.algo.discovery.inductive_fast import TESTED_PM4PY_VERSIONS
    import pm4py
    miner.set_tree_miner(None)
    monkeypatch.delenv(miner.MINER_ENV_VAR, raising=False)
    app.run()
    assert "Fast inductive miner" not in _texts(app)
    monkeypatch.setenv(miner.MINER_ENV_VAR, "fast")
    app.run()
    assert not app.exception, [str(e.value) for e in app.exception]
    shown = "Fast inductive miner" in _texts(app)
    assert shown == (pm4py.__version__ in TESTED_PM4PY_VERSIONS)
    monkeypatch.delenv(miner.MINER_ENV_VAR)
    app.run()
    assert "Fast inductive miner" not in _texts(app)


def test_the_rail_ends_with_the_as_is_line_and_its_links(app):
    """Before a log is open too: what the tool is offered as, with the
    licence, the privacy page and the accessibility page one click away."""
    foot = [m.value for m in app.sidebar.markdown if "pm-foot" in m.value]
    assert len(foot) == 1
    assert "provided as is, without warranty" in foot[0]
    # the licence of the running revision (or of its release tag)
    assert re.search(r'pm4py-ucm/blob/([0-9a-f]{40}|v[^"/]+)/LICENSE" '
                     r'target="_blank" rel="noopener">GPL-3.0</a>', foot[0])
    assert "docs/privacy.md" in foot[0]
    assert "docs/accessibility.md" in foot[0]
    # the corresponding source of the running revision (AGPL section 13,
    # for the code adapted from PM4Py): a commit, not a moving branch
    assert re.search(r'pm4py-ucm/tree/([0-9a-f]{40}|v[^"]+)" target="_blank" '
                     r'rel="noopener">Source code and licences</a>', foot[0])


def test_a_second_run_reuses_the_modules(app):
    """Streamlit runs the launcher again on every interaction."""
    app.run()
    assert not app.exception, [str(e.value) for e in app.exception]


def _name(option) -> str:
    """A view's name from its option: the name itself, or (newer Streamlit
    harnesses give the label) ``:material/route: Model``."""
    return str(option).split()[-1]


def _view_bar(at):
    """``{view name: (its segmented control, its option)}`` of the wide
    view bar."""
    return {_name(o): (g, o) for g in at.button_group
            if (g.key or "").startswith("viewbar::") for o in g.options}


def _no_failure(at):
    assert not at.exception, [str(e.value) for e in at.exception]
    assert not at.error, [str(e.value) for e in at.error]


def test_a_bundled_sample_is_mined_and_every_view_opens(app):
    """The claims sample (an XES file: no column step) through to the Model
    view, then each other view once."""
    app.button(key="start_open_ClaimsPaymentLog").click().run()
    _no_failure(app)
    app.run()                       # the page after the log is in
    _no_failure(app)
    bar = _view_bar(app)
    assert set(bar) == {"Model", "Scenarios", "Family", "Organisation",
                        "Dashboards"}
    assert _name(bar["Model"][0].value) == "Model"
    assert "model_bpmn_prepare" in {b.key for b in app.button}
    for view in ("Scenarios", "Family", "Organisation", "Dashboards"):
        group, option = _view_bar(app)[view]
        group.set_value(option).run()
        _no_failure(app)
        assert app.session_state["view"] == view, view


def test_the_save_window_shows_the_export_check():
    """#264. Save… says what the bundle and the filtered log contain: one
    line on each card and the details, with the project's smallest group."""
    app = AppTest.from_file(str(LAUNCHER), default_timeout=300).run()
    app.button(key="start_open_ClaimsPaymentLog").click().run()
    app.run()
    _no_failure(app)
    assert app.session_state["cfg_privacy_min_group"] == 5
    # Off by default: the window opens without it, and nothing is read.
    app.button(key="save_btn").click().run()
    _no_failure(app)
    assert not [c for c in app.caption if "**Export check**" in c.value]
    assert app.toggle(key="save_export_check").value is False
    assert "The bundle carries" not in " ".join(
        m.value for m in app.markdown)
    app.session_state["cfg_privacy_min_group"] = 40
    app.toggle(key="save_export_check").set_value(True).run()
    _no_failure(app)
    assert app.session_state["_export_check_on"] is True
    # AppTest reruns the whole script, which closes the window (a browser
    # reruns the window alone): open it again.
    app.button(key="save_btn").click().run()
    _no_failure(app)
    captions = [c.value for c in app.caption]
    lines = [c for c in captions if "**Export check**" in c]
    assert len(lines) == 2, captions
    # The claims sample as opened: original case IDs, names, dates, an
    # exact amount (and, at 40, small groups).
    assert all("things to look at" in c for c in lines), lines
    assert any("smallest group 40" in c for c in captions), captions
    text = " ".join(m.value for m in app.markdown)
    assert "The bundle carries the **original** log" in text
    assert "case IDs are the original ones" in text
    assert "`Claim_Value` is kept exact" in text


def test_the_bundle_check_covers_cases_the_filters_leave_out():
    """#264. With the privacy step on and a variant filter, the bundle
    still carries the whole pseudonymised log: its check runs on all of it
    and says the filtered-out cases are inside; the filtered log's check
    runs on what the filters keep."""
    app = AppTest.from_file(str(LAUNCHER), default_timeout=300).run()
    from ucm_app import filterwin as fw     # on the path once the app ran
    app.button(key="start_open_ClaimsPaymentLog").click().run()
    app.run()
    _no_failure(app)
    app.session_state[fw.COMMITTED] = fw.coerce({
        "pseudonymise": fw.coerce_privacy(
            {"cases": True, "resources": True, "time_shift": True}),
        "variant_ranks": (1, 3)})
    app.session_state["_export_check_on"] = True     # asked for earlier
    app.run()
    _no_failure(app)
    app.button(key="save_btn").click().run()
    _no_failure(app)
    text = " ".join(m.value for m in app.markdown)
    assert "The bundle carries the whole **pseudonymised** log" in text
    assert "cases your other filters leave out are inside" in text
    assert "case IDs are the original ones" not in text
    counts = [c.value for c in app.caption if "smallest group 5" in c.value]
    assert len(counts) == 2 and counts[0] != counts[1], counts
    assert counts[0].startswith("5,600 cases")


def _save_is_open(app):
    return "save_close" in {b.key for b in app.button}


def test_the_save_window_survives_a_run_it_did_not_ask_for():
    """The app starts runs by itself (the dashboards bridge, just after a
    project is opened); a window is drawn only in a run that calls it, so
    Save… closed under the user's hand (a Firefox journey caught it,
    2026-12-09). It now stays until Close, Escape or a button that leaves
    it, and gives way to another window."""
    app = AppTest.from_file(str(LAUNCHER), default_timeout=300).run()
    app.button(key="start_open_ClaimsPaymentLog").click().run()
    app.run()
    _no_failure(app)
    assert not _save_is_open(app)
    app.button(key="save_btn").click().run()
    assert _save_is_open(app)
    app.run()                                   # a run nobody asked for
    _no_failure(app)
    assert _save_is_open(app)
    # Close ends it. (AppTest keeps a stale copy of the window after the
    # button's st.rerun, so the session's flag is what can be checked.)
    app.button(key="save_close").click().run()
    _no_failure(app)
    assert "_save_open" not in app.session_state


def test_the_save_window_gives_way_to_another_window():
    """Kept open, then a run opens another window (a guide button, a
    request from elsewhere): Streamlit shows one window at a time, so
    Save… steps aside instead of failing the run."""
    app = AppTest.from_file(str(LAUNCHER), default_timeout=300).run()
    app.button(key="start_open_ClaimsPaymentLog").click().run()
    app.run()
    app.button(key="save_btn").click().run()
    assert _save_is_open(app)
    app.session_state["_filter_requested"] = True
    app.run()
    _no_failure(app)
    assert not _save_is_open(app)
    assert "fw_apply" in {b.key for b in app.button}
    assert "_save_open" not in app.session_state


def test_a_guide_button_in_the_save_window_leaves_it():
    """A card of *Next steps here* that opens another view or window must
    not find Save… drawn again on top of where it leads."""
    app = AppTest.from_file(str(LAUNCHER), default_timeout=300).run()
    app.button(key="start_open_ClaimsPaymentLog").click().run()
    app.run()
    app.button(key="save_btn").click().run()
    assert app.session_state["_save_open"] is True
    away = [b for b in app.button
            if (b.key or "").startswith("guide_here_save_")]
    assert away, "no guide card with a button in the Save window"
    away[0].click().run()
    _no_failure(app)
    assert "_save_open" not in app.session_state


def test_a_kept_save_window_gives_way_to_next_steps():
    """Next steps is opened after the Save… window in a run. A Save…
    window that was only being kept open ran first and the guide's call
    raised "only one dialog": it now gives way, as it does to the windows
    drawn before it."""
    app = AppTest.from_file(str(LAUNCHER), default_timeout=300).run()
    app.button(key="start_open_ClaimsPaymentLog").click().run()
    app.run()
    app.button(key="save_btn").click().run()
    assert app.session_state["_save_open"] is True
    app.session_state["_guide_requested"] = True
    app.run()
    _no_failure(app)
    assert "_save_open" not in app.session_state
    assert not _save_is_open(app)
    assert "_guide_requested" not in app.session_state
