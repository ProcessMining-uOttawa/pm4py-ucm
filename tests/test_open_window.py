"""The Open… window's data: sample tags and the Recent list (V7, #188)."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "web"))

import recent_bridge  # noqa: E402
from ucm_app.constants import _SAMPLE_DESCRIPTIONS, _SAMPLE_FEATURES  # noqa: E402


def test_every_sample_with_a_description_has_tags():
    assert set(_SAMPLE_FEATURES) == set(_SAMPLE_DESCRIPTIONS)


def test_the_csv_samples_tags_match_their_columns():
    """The CSV samples are cheap to read; their tags must say what is in
    them (the XES ones were checked by hand when the tags were written)."""
    samples = _ROOT / "web" / "samples"
    for stem in ("Procure-to-Pay", "RefundProcess", "devlog"):
        cols = {c.lower() for c in pd.read_csv(samples / f"{stem}.csv",
                                               nrows=5).columns}
        tags = set(_SAMPLE_FEATURES[stem])
        assert ("roles" in tags) == any("role" in c for c in cols), stem
        assert ("resources" in tags) == any("resource" in c for c in cols), stem
        assert ("start+complete" in tags) == any("start" in c for c in cols), stem


def test_recent_entries_keep_settings_only():
    e = recent_bridge.entry("id1", "claims.ucmproj.json", "Claims.zip",
                            "abc", '{"format": "x"}', "2026-12-01T10:00",
                            bundle=False)
    assert set(e) == {"id", "title", "log_name", "log_sha", "settings",
                      "when", "bundle"}
    assert isinstance(e["settings"], str)


def test_recent_items_drop_malformed_entries():
    good = recent_bridge.entry("a", "t", "l", "s", "{}", "w")
    value = {"items": [good, {"id": "b"}, "junk", {"settings": "{}"}]}
    assert recent_bridge.items(value) == [good]
    assert recent_bridge.items(None) == []
