"""Hand-over network: the result objects and the tables built from them.

``test_handover.py`` pins the counting (what a hand-off is); this file
pins what the network *reports*: the empty defaults of the result
dataclasses, coverage, cost per hand-over, the ordering of ``top_edges``
and ``top_activity_pairs``, the exact columns and values of ``to_rows``,
``performer_rows`` and ``performer_profile``, the performer resolution
rule (docs/metrics.md §10.1) and the P90 quantile (§10.4). Values are
computed by hand on small trace-mode logs.
"""
from __future__ import annotations

import math

import pandas as pd
import pytest

from pm4py_ucm.algo import handover as ho

H = 3600.0
NAN = float("nan")


def _log(cases, *, cost=False, timestamps=True):
    """``cases``: ``{case: [(activity, performer, hour[, cost])]}``."""
    rows = []
    for cid, events in cases.items():
        for ev in events:
            row = {"case:concept:name": cid, "concept:name": ev[0],
                   "org:resource": ev[1]}
            if timestamps:
                row["time:timestamp"] = (pd.Timestamp("2024-01-01", tz="UTC")
                                         + pd.Timedelta(hours=ev[2]))
            if cost:
                row["cost"] = ev[3]
            rows.append(row)
    return pd.DataFrame(rows)


# Trace pairs, by hand:
#   c1  Ann→Bob (P,Q) 1 h · Bob→Ann (Q,R) 2 h · Ann→Bob (R,S) 1 h
#   c2  Ann→Bob (P,Q) 2 h        c3  Ann→Bob (W,Z) 1 h
#   c4  Cy keeps (P,Q)           c5  Ann→Dee (Z,X) 2 h
#   c6  Ann→Bob (T,U) 3 h        c7  Dee→Cy (A,B) 1 h, B has no cost
COSTED_CASES = {
    "c1": [("P", "Ann", 0, 1), ("Q", "Bob", 1, 10), ("R", "Ann", 3, 2),
           ("S", "Bob", 4, 20)],
    "c2": [("P", "Ann", 0, 1), ("Q", "Bob", 2, 10)],
    "c3": [("W", "Ann", 0, 1), ("Z", "Bob", 1, 30)],
    "c4": [("P", "Cy", 0, NAN), ("Q", "Cy", 1, NAN)],
    "c5": [("Z", "Ann", 0, 5), ("X", "Dee", 2, 7)],
    "c6": [("T", "Ann", 0, 1), ("U", "Bob", 3, 40)],
    "c7": [("A", "Dee", 0, 3), ("B", "Cy", 1, NAN)],
}


@pytest.fixture(scope="module")
def costed():
    log = _log(COSTED_CASES, cost=True)
    return ho.discover_handover(log, "org:resource", mode="trace",
                                cost_columns=["cost"])


@pytest.fixture(scope="module")
def plain():
    log = _log({c: [e[:3] for e in evs] for c, evs in COSTED_CASES.items()})
    return ho.discover_handover(log, "org:resource", mode="trace")


# ---- empty result objects ----------------------------------------------------

def test_empty_edge_has_no_handoffs_delays_or_cost():
    """A fresh edge counts nothing and measures nothing."""
    e = ho.HandoverEdge(source="a", target="b")
    assert (e.count, e.cases) == (0, 0)
    assert (e.mean_delay, e.median_delay, e.p90_delay,
            e.min_delay, e.max_delay) == (None,) * 5
    assert e.cost is None and e.cost_per_handover is None
    assert e.activity_pairs == {} and e.top_activity_pairs() == []


def test_empty_performer_and_case_figures_are_zero_or_none():
    """A fresh performer / case has zero counts and no cost or delay."""
    p = ho.PerformerStats(name="p")
    assert (p.events, p.cases, p.kept, p.handed_out, p.received) == (0,) * 5
    assert p.cost is None
    c = ho.CaseHandover()
    assert (c.handovers, c.kept, c.performers) == (0, 0, 0)
    assert (c.max_delay, c.total_delay, c.slowest_pair) == (None,) * 3


def test_empty_network_reports_nothing_and_zero_coverage():
    """An empty network: model mode, no attributes, no rows, coverage 0."""
    net = ho.HandoverNetwork()
    assert net.attributes == () and net.mode == "model"
    assert net.interval is False and net.costed is False
    assert (net.total_cases, net.counted_cases) == (0, 0)
    assert net.coverage == 0.0
    assert net.top_edges() == [] and net.to_rows() == []
    assert net.performer_rows() == []


def test_counted_cases_and_coverage_include_repaired_cases():
    """Counted = fitting + repaired; coverage is their share of the log."""
    net = ho.HandoverNetwork(total_cases=10, fitting_cases=6,
                             repaired_cases=2, unexplained_cases=2)
    assert net.counted_cases == 8
    assert net.coverage == pytest.approx(0.8)


# ---- HandoverEdge -------------------------------------------------------------

def test_cost_per_handover_divides_received_cost_by_count():
    """Cost per hand-off is cost / count, ``None`` without cost or hand-offs."""
    assert ho.HandoverEdge("a", "b", count=4, cost=10.0).cost_per_handover == 2.5
    assert ho.HandoverEdge("a", "b", count=3).cost_per_handover is None
    assert ho.HandoverEdge("a", "b", count=0, cost=5.0).cost_per_handover is None


def test_top_activity_pairs_most_frequent_first_ties_by_name():
    """Three pairs by default, by count then activity names."""
    e = ho.HandoverEdge("a", "b", activity_pairs={
        ("Z", "Z"): 1, ("P", "Q"): 2, ("W", "Z"): 1, ("T", "U"): 1,
        ("A", "B"): 5})
    assert e.top_activity_pairs() == [
        (("A", "B"), 5), (("P", "Q"), 2), (("T", "U"), 1)]
    assert e.top_activity_pairs(10) == [
        (("A", "B"), 5), (("P", "Q"), 2), (("T", "U"), 1),
        (("W", "Z"), 1), (("Z", "Z"), 1)]


# ---- the mined network ---------------------------------------------------------

def test_trace_mode_counts_every_case_as_fitting(costed):
    """In trace mode every case fits: full coverage, nothing repaired."""
    assert (costed.total_cases, costed.fitting_cases,
            costed.repaired_cases, costed.unexplained_cases) == (7, 7, 0, 0)
    assert costed.counted_cases == 7 and costed.coverage == 1.0
    assert costed.handovers == 8 and costed.kept == 1
    assert costed.costed and costed.attributes == ("org:resource",)


def test_edge_figures_by_hand(costed):
    """Counts, delays, received cost and cost per hand-off of each edge."""
    ab = costed.edges[("Ann", "Bob")]
    assert (ab.count, ab.cases) == (5, 4)
    # Delays 1, 1, 2, 1, 3 h.
    assert ab.mean_delay == pytest.approx(1.6 * H)
    assert ab.median_delay == 1 * H
    assert ab.p90_delay == pytest.approx(2.6 * H)
    assert (ab.min_delay, ab.max_delay) == (1 * H, 3 * H)
    assert ab.cost == 110 and ab.cost_per_handover == 22
    dc = costed.edges[("Dee", "Cy")]
    assert dc.count == 1 and dc.cost is None and dc.cost_per_handover is None


def test_top_edges_by_count_then_names_with_limits(costed):
    """Decreasing count, ties by source then target; ``n`` and ``min_count``."""
    names = [(e.source, e.target) for e in costed.top_edges()]
    assert names == [("Ann", "Bob"), ("Ann", "Dee"), ("Bob", "Ann"),
                     ("Dee", "Cy")]
    assert [(e.source, e.target) for e in costed.top_edges(2)] == [
        ("Ann", "Bob"), ("Ann", "Dee")]
    assert [(e.source, e.target) for e in costed.top_edges(1)] == [
        ("Ann", "Bob")]
    assert [(e.source, e.target)
            for e in costed.top_edges(min_count=2)] == [("Ann", "Bob")]


def test_to_rows_costed_exact(costed):
    """One row per edge with the documented columns, costs included."""
    assert costed.to_rows() == [
        {"from": "Ann", "to": "Bob", "handovers": 5, "cases": 4,
         "median_delay_s": 1 * H, "p90_delay_s": pytest.approx(2.6 * H),
         "mean_delay_s": pytest.approx(1.6 * H),
         "activity_pairs": "P → Q (2); R → S (1); T → U (1)",
         "received_cost": 110.0, "cost_per_handover": 22.0},
        {"from": "Ann", "to": "Dee", "handovers": 1, "cases": 1,
         "median_delay_s": 2 * H, "p90_delay_s": 2 * H,
         "mean_delay_s": 2 * H, "activity_pairs": "Z → X (1)",
         "received_cost": 7.0, "cost_per_handover": 7.0},
        {"from": "Bob", "to": "Ann", "handovers": 1, "cases": 1,
         "median_delay_s": 2 * H, "p90_delay_s": 2 * H,
         "mean_delay_s": 2 * H, "activity_pairs": "Q → R (1)",
         "received_cost": 2.0, "cost_per_handover": 2.0},
        {"from": "Dee", "to": "Cy", "handovers": 1, "cases": 1,
         "median_delay_s": 1 * H, "p90_delay_s": 1 * H,
         "mean_delay_s": 1 * H, "activity_pairs": "A → B (1)",
         "received_cost": None, "cost_per_handover": None},
    ]


def test_to_rows_without_costs_has_no_cost_columns(plain):
    """An uncosted network's rows carry no cost columns and edges no cost."""
    assert not plain.costed
    rows = plain.to_rows()
    assert list(rows[0]) == ["from", "to", "handovers", "cases",
                             "median_delay_s", "p90_delay_s", "mean_delay_s",
                             "activity_pairs"]
    assert all(e.cost is None for e in plain.edges.values())
    assert all(p.cost is None for p in plain.performers.values())


def test_performer_rows_costed_exact(costed):
    """Performers by events, most first, with their own cost."""
    assert costed.performer_rows() == [
        {"performer": "Ann", "events": 6, "cases": 5, "kept": 0,
         "handed_out": 6, "received": 1, "cost": 11.0},
        {"performer": "Bob", "events": 5, "cases": 4, "kept": 0,
         "handed_out": 1, "received": 5, "cost": 110.0},
        {"performer": "Cy", "events": 3, "cases": 2, "kept": 1,
         "handed_out": 0, "received": 1, "cost": None},
        {"performer": "Dee", "events": 2, "cases": 2, "kept": 0,
         "handed_out": 1, "received": 1, "cost": 10.0},
    ]


def test_performer_rows_without_costs(plain):
    """Without costs the performer rows have no cost column."""
    assert plain.performer_rows()[0] == {
        "performer": "Ann", "events": 6, "cases": 5, "kept": 0,
        "handed_out": 6, "received": 1}


def test_case_without_a_handoff_has_no_delay_or_slowest_pair(costed):
    """A case whose only pair is kept has no hand-over delay."""
    c4 = costed.case_stats["c4"]
    assert (c4.handovers, c4.kept, c4.performers) == (0, 1, 1)
    assert c4.max_delay is None and c4.total_delay is None
    assert c4.slowest_pair is None
    c1 = costed.case_stats["c1"]
    assert c1.slowest_pair == ("Bob", "Ann") and c1.max_delay == 2 * H


def test_log_without_timestamps_measures_no_delay():
    """No timestamp column: every delay statistic stays ``None``."""
    log = _log({"c1": [("A", "Ann", 0), ("B", "Bob", 1)]}, timestamps=False)
    net = ho.discover_handover(log, mode="trace")
    e = net.edges[("Ann", "Bob")]
    assert e.count == 1
    assert (e.mean_delay, e.median_delay, e.p90_delay,
            e.min_delay, e.max_delay) == (None,) * 5
    cs = net.case_stats["c1"]
    assert cs.max_delay is None and cs.slowest_pair is None


def test_event_log_object_is_accepted():
    """A pm4py ``EventLog`` gives the same network as its DataFrame."""
    pm4py = pytest.importorskip("pm4py")
    df = _log({"c1": [("A", "Ann", 0), ("B", "Bob", 1)]})
    net = ho.discover_handover(pm4py.convert_to_event_log(df), mode="trace")
    assert list(net.edges) == [("Ann", "Bob")]


# ---- performers -----------------------------------------------------------------

def test_resolve_attributes_default_for_none_true_and_blank():
    """``None``/``True``/blank mean the default priority; else as given."""
    for given in (None, True, " , "):
        assert ho._resolve_attributes(given) == ho.DEFAULT_RESOURCE_PRIORITY
    # Commas separate, as the app's performer setting: a name may hold a
    # space (Codex review of #348). A part with spaces that is no column
    # of the log, while its words are, is the documented whitespace list.
    assert ho._resolve_attributes("a, b c") == ("a", "b c")
    assert ho._resolve_attributes("a, b c", ["a", "b", "c"]) == ("a", "b", "c")
    assert ho._resolve_attributes("Assigned To", ["Assigned To"]) == (
        "Assigned To",)
    assert ho._resolve_attributes(["x", "y"]) == ("x", "y")


def test_resolve_performers_first_set_nonempty_attribute_wins():
    """Missing columns are skipped; empty strings and NaN fall through."""
    frame = pd.DataFrame({
        "r": ["Ann", "", None, None],
        "g": [None, "Clerks", "", None],
        "o": ["Org", "Org", "Org", None],
    })
    got = ho._resolve_performers(frame, ["missing", "r", "g", "o"])
    assert got.tolist()[:3] == ["Ann", "Clerks", "Org"]
    assert pd.isna(got.iloc[3])


def test_empty_resource_falls_through_to_the_role():
    """An empty-string resource is unset: the role names the performer."""
    log = _log({"c1": [("A", "Ann", 0), ("B", "", 1)]})
    log["org:role"] = ["Clerk", "Boss"]
    net = ho.discover_handover(log, mode="trace")
    assert list(net.edges) == [("Ann", "Boss")]


# ---- performer_profile ------------------------------------------------------------

def _profile_log():
    """Roles are the performers, resources the people; timestamps are ISO
    strings that cross a DST change (+01:00 then +02:00)."""
    ev = [  # case, activity, role, resource, start, end
        ("c1", "a", "X", "ann", "2024-03-30T08:00:00+01:00", "2024-03-30T09:00:00+01:00"),
        ("c1", "b", "Zoo", "zoe", "2024-03-30T10:00:00+01:00", "2024-03-30T10:30:00+01:00"),
        ("c2", "a", "X", "al", "2024-04-01T08:00:00+02:00", "2024-04-01T10:00:00+02:00"),
        ("c2", "b", "Zoo", "zoe", "2024-04-01T11:00:00+02:00", "2024-04-01T11:30:00+02:00"),
        ("c3", "a", "X", "ann", "2024-04-02T08:00:00+02:00", "2024-04-02T11:00:00+02:00"),
        ("c3", "c", "Bee", "bo", "2024-04-02T12:00:00+02:00", "2024-04-02T13:00:00+02:00"),
        ("c4", "d", "Y", "yu", "2024-04-03T08:00:00+02:00", "2024-04-03T09:00:00+02:00"),
        ("c4", "c", "Bee", "bo", "2024-04-03T10:00:00+02:00", "2024-04-03T11:00:00+02:00"),
        ("c5", "d", "Y", "yu", "2024-04-04T08:00:00+02:00", "2024-04-04T09:00:00+02:00"),
        ("c5", "b", "Zoo", "zed", "2024-04-04T10:00:00+02:00", "2024-04-04T10:30:00+02:00"),
    ]
    return pd.DataFrame(ev, columns=["case:concept:name", "concept:name",
                                     "org:role", "org:resource",
                                     "start_timestamp", "time:timestamp"])


@pytest.fixture(scope="module")
def profile():
    df = _profile_log()
    net = ho.discover_handover(df, "org:role, org:resource", mode="trace")
    return net, df


def test_profile_rows_exact(profile):
    """Every column of the Performers-at-a-glance table, by hand."""
    net, df = profile
    rows = ho.performer_profile(net, df)
    assert [r["performer"] for r in rows] == ["X", "Zoo", "Bee", "Y"]
    x = rows[0]
    assert x == {
        "performer": "X", "people": 2, "events": 3, "cases": 3,
        "activities": 1, "cost": None, "median_service_s": 2 * H,
        "hands_to": "Zoo", "hands_to_count": 2,
        "handed_out": 3, "received": 0, "kept": 0,
    }
    zoo = rows[1]
    assert zoo["people"] == 2 and zoo["median_service_s"] == 0.5 * H
    assert (zoo["hands_to"], zoo["hands_to_count"]) == (None, 0)


def test_profile_top_target_most_handoffs_then_name(profile):
    """``hands_to`` is the most frequent target; ties go to the smaller name,
    and a less frequent target never displaces it whatever its name."""
    net, df = profile
    rows = {r["performer"]: r for r in ho.performer_profile(net, df)}
    # X: Zoo 2 (seen first), Bee 1 -> Zoo.
    assert (rows["X"]["hands_to"], rows["X"]["hands_to_count"]) == ("Zoo", 2)
    # Y: Bee 1 (seen first), Zoo 1 -> Bee, the smaller name.
    assert (rows["Y"]["hands_to"], rows["Y"]["hands_to_count"]) == ("Bee", 1)


def test_profile_people_counted_when_people_column_is_a_later_priority(profile):
    """The people column is skipped only when it is the *first* attribute."""
    net, df = profile
    assert net.attributes == ("org:role", "org:resource")
    rows = {r["performer"]: r for r in ho.performer_profile(net, df)}
    assert rows["Y"]["people"] == 1 and rows["Bee"]["people"] == 1


def test_profile_without_activity_column_reports_zero_activities(profile):
    """No activity column: ``activities`` is 0, not a guess."""
    net, df = profile
    rows = ho.performer_profile(net, df, activity_col="missing")
    assert all(r["activities"] == 0 for r in rows)


# ---- the P90 quantile ---------------------------------------------------------------

@pytest.mark.parametrize("q", [0.0, 0.25, 0.5, 0.6, 0.9, 1.0])
def test_quantile_matches_pandas_linear_interpolation(q):
    """``_quantile`` agrees with pandas' default (linear) quantile."""
    values = [10.0, 20.0, 40.0, 80.0, 160.0]
    assert ho._quantile(values, q) == pytest.approx(
        pd.Series(values).quantile(q))


def test_quantile_of_one_value_is_that_value():
    """A single delay is its own P90."""
    assert ho._quantile([7.0], 0.9) == 7.0
    assert not math.isnan(ho._quantile([1.0, 3.0], 0.5))
    assert ho._quantile([1.0, 3.0], 0.5) == 2.0


def test_a_performer_column_with_a_space_is_one_attribute():
    """``Assigned To`` names one column, not two missing ones."""
    log = pd.DataFrame({
        "case:concept:name": ["1", "1"],
        "concept:name": ["A", "B"],
        "time:timestamp": pd.to_datetime(
            ["2026-01-01 10:00", "2026-01-01 11:00"], utc=True),
        "Assigned To": ["Ann", "Bob"]})
    net = ho.discover_handover(log, "Assigned To", mode="trace")
    assert net.attributes == ("Assigned To",)
    assert list(net.edges) == [("Ann", "Bob")]
