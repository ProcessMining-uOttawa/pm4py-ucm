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
    the 0.10.0a3 app while the launcher kept the previous library."""
    assert f"pm4py-ucm {pm4py_ucm.__version__}" in _texts(app)


def test_the_rail_ends_with_the_as_is_line_and_its_links(app):
    """Before a log is open too: what the tool is offered as, with the
    licence, the privacy page and the accessibility page one click away."""
    foot = [m.value for m in app.sidebar.markdown if "pm-foot" in m.value]
    assert len(foot) == 1
    assert "provided as is, without warranty" in foot[0]
    assert 'blob/main/LICENSE" target="_blank" rel="noopener">GPL-3.0</a>'         in foot[0]
    assert "docs/privacy.md" in foot[0]
    assert "docs/accessibility.md" in foot[0]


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
