"""The V7 window pattern (``web/ucm_app/windows.py``, #196): drafts seeded on
open, committed on Apply, dropped on Cancel — tested on a plain dict, as the
module is written to be."""
import sys
from pathlib import Path

_WEB = Path(__file__).resolve().parent.parent / "web"
if str(_WEB) not in sys.path:
    sys.path.insert(0, str(_WEB))

from ucm_app import windows as w  # noqa: E402

DEFAULTS = {"cfg_a": 1, "cfg_b": ["x"]}


def test_open_seeds_drafts_from_committed_values_then_defaults():
    state = {"cfg_a": 5}
    w.open_drafts(state, "win", DEFAULTS)
    assert state[w.draft_key("win", "cfg_a")] == 5          # committed
    assert state[w.draft_key("win", "cfg_b")] == ["x"]      # default
    assert w.is_open(state, "win")


def test_open_reads_the_keep_mirror_when_the_live_key_is_gone():
    state = {"_keep::cfg_a": 7}
    w.open_drafts(state, "win", DEFAULTS)
    assert state[w.draft_key("win", "cfg_a")] == 7


def test_seed_overrides_the_start_value():
    state = {"cfg_a": 5}
    w.open_drafts(state, "win", DEFAULTS, seed={"cfg_a": 9})
    assert state[w.draft_key("win", "cfg_a")] == 9
    assert state["cfg_a"] == 5                               # not committed


def test_editing_a_draft_commits_nothing_until_apply():
    state = {"cfg_a": 5}
    w.open_drafts(state, "win", DEFAULTS)
    state[w.draft_key("win", "cfg_a")] = 6
    assert state["cfg_a"] == 5
    assert w.changes(state, "win", DEFAULTS) == {"cfg_a": 6}


def test_apply_commits_mirrors_closes_and_reports_changes():
    state = {"cfg_a": 5}
    w.open_drafts(state, "win", DEFAULTS)
    state[w.draft_key("win", "cfg_a")] = 6
    changed = w.apply(state, "win", DEFAULTS)
    assert changed == {"cfg_a": 6}
    assert state["cfg_a"] == 6 and state["_keep::cfg_a"] == 6
    assert state["cfg_b"] == ["x"] and state["_keep::cfg_b"] == ["x"]
    assert not any(k.startswith("_draft::") for k in state)
    assert not w.is_open(state, "win")


def test_apply_with_no_edit_changes_nothing():
    state = {"cfg_a": 5, "cfg_b": ["y"]}
    w.open_drafts(state, "win", DEFAULTS)
    assert w.apply(state, "win", DEFAULTS) == {}
    assert state["cfg_a"] == 5 and state["cfg_b"] == ["y"]


def test_cancel_drops_drafts_and_keeps_committed_values():
    state = {"cfg_a": 5}
    w.open_drafts(state, "win", DEFAULTS)
    state[w.draft_key("win", "cfg_a")] = 6
    w.close(state, "win", DEFAULTS)
    assert state["cfg_a"] == 5
    assert not any(k.startswith("_draft::") for k in state)
    assert not w.is_open(state, "win")


def test_reopening_after_cancel_starts_from_committed_not_old_draft():
    state = {"cfg_a": 5}
    w.open_drafts(state, "win", DEFAULTS)
    state[w.draft_key("win", "cfg_a")] = 6
    w.close(state, "win", DEFAULTS)
    w.open_drafts(state, "win", DEFAULTS)
    assert state[w.draft_key("win", "cfg_a")] == 5


def test_two_windows_do_not_share_drafts():
    state = {"cfg_a": 5}
    w.open_drafts(state, "one", DEFAULTS)
    w.open_drafts(state, "two", DEFAULTS)
    state[w.draft_key("one", "cfg_a")] = 6
    assert w.changes(state, "two", DEFAULTS) == {}
    w.apply(state, "one", DEFAULTS)
    assert w.is_open(state, "two") and state["cfg_a"] == 6


def test_committed_falls_back_in_order():
    assert w.committed({"k": 1, "_keep::k": 2}, "k", 3) == 1
    assert w.committed({"_keep::k": 2}, "k", 3) == 2
    assert w.committed({}, "k", 3) == 3


def test_buttons_put_cancel_before_apply():
    """Every window reads Cancel, then Apply on the right (the audit found
    the Split window, the only user of the helper, the other way round)."""
    import inspect
    src = inspect.getsource(w.buttons)
    assert src.index('"Cancel"') < src.index("apply_label, type=\"primary\"")
