"""The performer a new log starts with (V7 audit, 2026-12-03): a built-in
the log lacks gives way to the other built-in, and the log card ticks the
performer only when the log carries it. Pure rules in ``ucm_app.constants``."""
import sys
from pathlib import Path

import pandas as pd

_WEB = Path(__file__).resolve().parent.parent / "web"
if str(_WEB) not in sys.path:
    sys.path.insert(0, str(_WEB))

from ucm_app.constants import (  # noqa: E402
    _SAMPLES_DIR,
    _performer_for_log,
    _performer_in_log,
)

BUILTIN = ["org:role", "org:resource"]


def test_missing_role_falls_back_to_resource():
    cols = {"case:concept:name", "concept:name", "org:resource"}
    assert _performer_for_log("org:role", cols, BUILTIN) == "org:resource"


def test_a_present_or_non_builtin_choice_stands():
    cols = {"org:role", "org:resource"}
    assert _performer_for_log("org:role", cols, BUILTIN) is None
    assert _performer_for_log("org:resource", cols, BUILTIN) is None
    assert _performer_for_log("Other...", {"x"}, BUILTIN) is None
    assert _performer_for_log("(none)", {"org:role"}, BUILTIN) is None


def test_no_builtin_in_the_log_leaves_the_choice():
    assert _performer_for_log("org:role", {"concept:name"}, BUILTIN) is None


def test_card_tick_follows_the_log():
    assert _performer_in_log("org:resource", {"org:resource"})
    assert not _performer_in_log("org:role", {"org:resource"})
    # "Other..." lists several names; any one present counts.
    assert _performer_in_log("org:group, org:resource", {"org:resource"})
    assert not _performer_in_log("", {"org:resource"})


def test_refund_sample_gets_its_resource_column():
    """The Customer refunds sample has a resource column and no role: it
    opened with org:role and so with no performers at all."""
    cols = set(pd.read_csv(_SAMPLES_DIR / "RefundProcess.csv", nrows=1).columns)
    assert "Resource" in cols and not {"Role", "org:role"} & cols
    # Mapped as the Open window does (Resource -> org:resource).
    mapped = {"case:concept:name", "concept:name", "time:timestamp",
              "org:resource", "Channel"}
    assert _performer_for_log("org:role", mapped, BUILTIN) == "org:resource"
