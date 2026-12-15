"""A wait between two activities of a case: 0 when they overlap, nothing
when it cannot be measured (the recheck of 15 December 2026).

The rule is the same wherever a wait is measured: the model's edges, the
hand-over network, the dashboards. What an *overlap* is does not depend on
the clock a duration is counted on, and an event without a usable start
gives no wait rather than an invented one.
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from pm4py_ucm.algo.dashboards import build_fact_table, per_case_values  # noqa: E402
from pm4py_ucm.algo.handover import (  # noqa: E402
    HandoverEdge, HandoverNetwork, discover_handover)
from pm4py_ucm.algo.performance import compute_performance_stats  # noqa: E402
from pm4py_ucm.util.timing import BusinessCalendar  # noqa: E402
from ucm_app.guide import log_facts  # noqa: E402  (no Streamlit)

#: A Sunday: closed in a Monday-only calendar.
SUNDAY = pd.Timestamp("2026-03-01 10:00", tz="UTC")
MONDAY_ONLY = BusinessCalendar(week={0: "09:00-17:00"})


def _two(start_b=20):
    """One case: A by P from 10:00 to 10:30, B by Q ending at 10:40 and
    starting ``start_b`` minutes after 10:00 (``None``: no start)."""
    def at(minutes):
        return (SUNDAY + pd.Timedelta(minutes=minutes)
                if minutes is not None else pd.NaT)
    return pd.DataFrame({
        "case:concept:name": ["c", "c"], "concept:name": ["A", "B"],
        "start_timestamp": [at(0), at(start_b)],
        "time:timestamp": [at(30), at(40)], "org:resource": ["P", "Q"]})


@pytest.mark.parametrize("calendar", [None, MONDAY_ONLY],
                         ids=["around the clock", "closed that day"])
@pytest.mark.parametrize("surface", ["edge", "hand-over"])
def test_an_overlap_is_one_on_any_clock(calendar, surface):
    """B starts while A runs. On a calendar closed that day both instants
    are the same working second, and the overlap was not counted: what
    overlaps is read from the instants, the delay from the clock."""
    df = _two()
    assert log_facts(df)["overlap_pairs"] == 1
    if surface == "edge":
        stats = compute_performance_stats(df, calendar=calendar)
        assert stats.pairs["A", "B"]["mean_time"] == 0
        assert stats.pair_overlaps.get(("A", "B")) == 1
    else:
        net = discover_handover(df, mode="trace", calendar=calendar)
        edge = net.edges["P", "Q"]
        assert edge.mean_delay == 0
        assert net.overlaps == edge.overlaps == 1


@pytest.mark.parametrize("start_b", [None, 45],
                         ids=["no start", "a start after its own end"])
def test_an_event_without_a_usable_start_gives_no_wait(start_b):
    """The model and the dashboards left such a wait out; the hand-over
    network measured to the completion instead (600 s) or took the
    impossible start (900 s). The hand-off is still counted."""
    df = _two(start_b)
    assert compute_performance_stats(df).pair_time_samples["A", "B"] == 0
    waits = per_case_values(build_fact_table(df), "actWaiting",
                            {"activity": "B"})
    assert pd.isna(waits[0])
    net = discover_handover(df, mode="trace")
    assert net.handovers == 1
    assert net.edges["P", "Q"].mean_delay is None
    assert net.case_stats["c"].total_delay is None


@pytest.mark.parametrize("kind", ["every start missing", "a start unreadable"])
@pytest.mark.parametrize("surface", ["edge", "hand-over"])
def test_a_start_column_that_cannot_be_used_raises_nothing(kind, surface):
    df = _two()
    if kind == "every start missing":
        df["start_timestamp"] = pd.NaT
    else:
        df["start_timestamp"] = [df.start_timestamp[0], "oops"]
    if surface == "edge":
        assert compute_performance_stats(df).pair_time_samples["A", "B"] == 0
    else:
        net = discover_handover(df, mode="trace")
        assert net.edges["P", "Q"].mean_delay is None


def test_a_log_without_a_start_column_measures_to_the_completion():
    """The other side: with no start column at all, a wait runs from one
    completion to the next (metrics.md, sections 3 and 10.4)."""
    df = _two().drop(columns=["start_timestamp"])
    assert compute_performance_stats(df).pairs["A", "B"]["mean_time"] == 600
    assert discover_handover(df, mode="trace").edges["P", "Q"].mean_delay \
        == 600


def test_two_events_completing_together_overlap():
    df = _two()
    df.loc[1, "time:timestamp"] = df.loc[0, "time:timestamp"]
    assert compute_performance_stats(df).pair_overlaps == {("A", "B"): 1}
    assert discover_handover(df, mode="trace").overlaps == 1


def test_a_case_s_waits_are_set_to_zero_before_they_are_averaged():
    """B twice in one case, 10 minutes early and then 5 minutes late: the
    case's mean wait is 2.5 minutes (0 and 5), not -2.5."""
    df = _two()
    end_b = df.loc[1, "time:timestamp"]
    df.loc[2] = ["c", "B", end_b + pd.Timedelta(minutes=5),
                 end_b + pd.Timedelta(minutes=10), "P"]
    waits = per_case_values(build_fact_table(df), "actWaiting",
                            {"activity": "B"})
    assert waits[0] * 86400 == pytest.approx(150)


def test_the_overlap_fields_come_last():
    """Both classes are public and can be built by position: a field put
    in the middle would give old calls another meaning."""
    assert HandoverNetwork(("org:resource",), "trace", True).interval is True
    edge = HandoverEdge("P", "Q", 1, 1, 0, 0, 0, 0, 0, {("A", "B"): 1}, 8)
    assert edge.activity_pairs == {("A", "B"): 1} and edge.cost == 8
    assert edge.overlaps == 0
