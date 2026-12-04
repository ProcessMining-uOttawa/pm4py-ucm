"""The start page's "Did you know?" line: tips drawn from the guide."""
from __future__ import annotations

import random
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "web"))

from ucm_app import guide as G  # noqa: E402
from ucm_app import tips as T  # noqa: E402


def test_every_guide_card_and_view_line_is_a_tip():
    # The point of the module: a new card or view line is a new tip.
    tips = T.all_tips()
    for r in G.RULES:
        if r.id not in T.SKIP_RULES:
            assert any(f"**{r.title}**" in t for t in tips), r.id
    for view, lines in G.VIEW_FEATURES.items():
        for line in lines:
            assert any(line[1:] in t and view in t for t in tips), line


def test_skipped_cards_exist():
    ids = {r.id for r in G.RULES}
    assert T.SKIP_RULES <= ids


def test_each_tip_is_one_short_line():
    for t in T.all_tips():
        text = T.plain(t)
        assert "\n" not in t
        assert len(text) <= T.MAX_CHARS, (len(text), text)
        assert text.endswith((".", "…", ")")), text
        assert t.count("**") % 2 == 0, t
        # The start page wraps the tip in :orange-background[...].
        assert "[" not in t and "]" not in t, t


def test_no_duplicates_and_pick_is_one_of_them():
    tips = T.all_tips()
    assert len(tips) == len(set(tips))
    assert len(tips) >= 40
    rng = random.Random(0)
    assert {T.pick(rng) for _ in range(200)} <= set(tips)
