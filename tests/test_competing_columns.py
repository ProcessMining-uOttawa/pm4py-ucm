"""The web app says when another column could be the case or the activity."""
import pytest

pytest.importorskip("streamlit")
pytest.importorskip("pm4py")


def _page():
    from ucm_app.columns_ui import _guess_roles, _say_competing
    columns = ["Case ID", "Case", "Activity name", "Time"]
    roles = _guess_roles(columns)
    _say_competing(columns, {r: c for c, r in roles.items()})


def test_the_check_warns_of_another_case_column():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_function(_page, default_timeout=60).run()
    assert not app.exception
    said = [m.value for m in app.markdown]
    assert len(said) == 1
    assert "is read from `Case`; `Case ID` could be it too" in said[0]
