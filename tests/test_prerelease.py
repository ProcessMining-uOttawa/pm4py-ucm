"""The app labels itself a pre-release exactly while the version says so."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

from ucm_app.constants import _prerelease_kind  # noqa: E402  (no streamlit)


@pytest.mark.parametrize("version,kind", [
    ("0.10.0a1", "alpha"), ("0.10.0b2", "beta"),
    ("0.10.0rc1", "release candidate"), ("0.10.0.dev3", "development"),
    ("0.10.0", None), ("0.9.7", None), ("1.0", None), ("", None),
    (None, None),
])
def test_prerelease_kind(version, kind):
    assert _prerelease_kind(version) == kind


def test_the_running_version_is_labelled_as_it_should_be():
    import pm4py_ucm
    v = pm4py_ucm.__version__
    assert (_prerelease_kind(v) is not None) == any(
        tag in v for tag in ("a", "b", "rc", "dev")), v
