"""tools/release_check.py sorts tags in version order."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from release_check import version_key  # noqa: E402


def test_pre_releases_sort_before_their_release():
    tags = ["v0.10.0", "v0.10.0rc2", "v0.10.0a4", "v0.10.0rc1", "v0.9.7",
            "v0.10.0a1", "v0.7.10", "v0.7.5", "not-a-version"]
    assert sorted(tags, key=version_key) == [
        "not-a-version", "v0.7.5", "v0.7.10", "v0.9.7", "v0.10.0a1",
        "v0.10.0a4", "v0.10.0rc1", "v0.10.0rc2", "v0.10.0"]
