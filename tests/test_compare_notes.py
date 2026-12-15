"""What the Compare view says beside its figures (#263): a side with few
cases is named with its number, and durations with their clock. Said
only when it applies.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "web"))

from ucm_app.compare import READING_URL, comparison_notes  # noqa: E402

AB = (("A", "Team X", 2), ("B", "Team Y", 10))


def test_nothing_is_said_when_nothing_applies():
    assert comparison_notes((("A", "X", 5), ("B", "Y", 500)), 5) == []


def test_a_small_side_is_named_with_its_cases():
    (note,) = comparison_notes(AB, 5)
    assert note.startswith("**A** (Team X) has 2 cases: a mean over fewer "
                           "than 5 cases")
    assert "not why" in note and READING_URL in note
    assert "Team Y" not in note


def test_the_threshold_is_fewer_than_k():
    assert comparison_notes((("A", "X", 5), ("B", "Y", 6)), 5) == []
    assert len(comparison_notes((("A", "X", 5), ("B", "Y", 6)), 6)) == 1


def test_both_sides_and_one_case():
    (note,) = comparison_notes((("A", "X", 1), ("B", "Y", 3)), 5)
    assert "**A** (X) has 1 case and **B** (Y) has 3 cases:" in note


def test_the_working_clock_is_named_only_with_durations():
    assert comparison_notes(AB[1:], 5, working_clock=True) == [
        "Durations are on the **working clock** (the business calendar), "
        "not around the clock."]
    assert comparison_notes(AB[1:], 5, working_clock=True,
                            has_durations=False) == []
    assert len(comparison_notes(AB, 5, working_clock=True)) == 2


def test_the_link_points_at_the_section_that_exists():
    text = (ROOT / "docs" / "metrics.md").read_text(encoding="utf-8")
    assert "### 4.1 Reading a comparison between groups" in text
    assert READING_URL.endswith("#41-reading-a-comparison-between-groups")


def test_the_compare_view_shows_them():
    # The Compare tab is in the Family view's module since #313. This is
    # the cheap check, run without Streamlit; the tab itself is drawn, and
    # its notes read, by tests/test_v7_projects.py
    # (test_the_compare_tab_names_a_side_with_few_cases).
    view = (ROOT / "web" / "ucm_app" / "family_ui.py").read_text(
        encoding="utf-8")
    assert "_compare.comparison_notes(" in view
