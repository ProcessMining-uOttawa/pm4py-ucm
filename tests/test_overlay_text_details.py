"""The overlay's display text, detail by detail: durations and costs, the
node and edge labels, the ``perf_<metric>`` metadata values, the performer
lines, and a component's lines in the hover text.

Written from a mutation-testing pass on ``algo/performance.py`` that
complements ``test_overlay_labels.py``: each test pins a whole rendered
string, so a change to a unit, a threshold, a separator or a plural is a
conscious one.
"""
import copy

import pandas as pd
import pytest

import pm4py_ucm
from pm4py_ucm import UCM
from pm4py_ucm.algo.performance import (
    PerformanceStats,
    _annotate_performers,
    _edge_text,
    _format_cost,
    _format_duration,
    _metric_value,
    _node_text,
    _performer_lines,
    _traversal_percentage_text,
)

_T0 = pd.Timestamp("2026-01-01")
_MIN, _HOUR, _DAY = 60, 3600, 86400


# ---- durations ------------------------------------------------------------

def test_duration_is_none_without_a_value():
    """No value and NaN both mean "no label", never "nans"."""
    assert _format_duration(None) is None
    assert _format_duration(float("nan")) is None


def test_duration_seconds_below_a_minute():
    """Under 60 s a duration reads in whole seconds."""
    assert _format_duration(0) == "0s"
    assert _format_duration(0.0) == "0s"
    assert _format_duration(1) == "1s"
    assert _format_duration(59) == "59s"
    assert _format_duration(42.4) == "42s"


def test_duration_minutes_from_sixty_seconds():
    """60 s is the first duration in minutes, with one decimal."""
    assert _format_duration(60) == "1.0m"
    assert _format_duration(90) == "1.5m"
    assert _format_duration(3570) == "59.5m"


def test_duration_hours_from_sixty_minutes():
    """3600 s is the first duration in hours."""
    assert _format_duration(_HOUR) == "1.0h"
    assert _format_duration(1.5 * _HOUR) == "1.5h"
    assert _format_duration(23.5 * _HOUR) == "23.5h"
    assert _format_duration(72190) == "20.1h"                # 20.053 h


def test_duration_days_from_twenty_four_hours():
    """86400 s is the first duration in days."""
    assert _format_duration(_DAY) == "1.0d"
    assert _format_duration(12.5 * _DAY) == "12.5d"
    assert _format_duration(499 * _DAY) == "499.0d"


def test_duration_years_from_five_hundred_days():
    """From 500 days on a duration reads in Julian years."""
    assert _format_duration(500 * _DAY) == "1.4y"            # 500 / 365.25
    assert _format_duration(730.5 * _DAY) == "2.0y"
    assert _format_duration(3652.5 * _DAY) == "10.0y"
    assert _format_duration(7305 * _DAY) == "20.0y"


def test_negative_durations_keep_their_sign_in_every_unit():
    """A negative wait (clock skew) is shown, not hidden, in its unit."""
    assert _format_duration(-3) == "-3s"
    assert _format_duration(-90) == "-1.5m"
    assert _format_duration(-1.5 * _HOUR) == "-1.5h"
    assert _format_duration(-12.5 * _DAY) == "-12.5d"
    assert _format_duration(-730.5 * _DAY) == "-2.0y"
    assert _format_duration(-60) == "-1.0m"


# ---- costs -------------------------------------------------------------------

def test_cost_has_two_decimals_and_thousands_separators():
    """Costs read like money: ``1,234.50``."""
    assert _format_cost(1234.5) == "1,234.50"
    assert _format_cost(0) == "0.00"
    assert _format_cost(-3) == "-3.00"
    assert _format_cost(1234567.891) == "1,234,567.89"


def test_cost_is_none_without_a_value():
    """No value and NaN both mean "no label"."""
    assert _format_cost(None) is None
    assert _format_cost(float("nan")) is None


# ---- the "x% of N" share -----------------------------------------------------

def test_traversal_share_rounds_and_prints_an_integer_base():
    """The share rounds to a whole percent; the base prints as an integer."""
    assert _traversal_percentage_text(
        {"traversal_frequency": 1, "traversal_total": 3.0}) == "33% of 3"
    assert _traversal_percentage_text(
        {"traversal_frequency": 2, "traversal_total": 3}) == "67% of 3"
    assert _traversal_percentage_text(
        {"traversal_frequency": 258, "traversal_total": 258}) == "100% of 258"
    assert _traversal_percentage_text(
        {"traversal_frequency": 0, "traversal_total": 4}) == "0% of 4"


def test_traversal_share_needs_a_base():
    """A missing or None base gives no share at all."""
    assert _traversal_percentage_text({}) is None
    assert _traversal_percentage_text(
        {"traversal_frequency": 3, "traversal_total": None}) is None


# ---- node labels ---------------------------------------------------------------

_NODE = {"traversal_frequency": 12.0, "frequency": 7, "case_coverage": 5,
         "relative_frequency": 0.125, "repeat_frequency": 2.0,
         "mean_time": 90.0, "median_time": 1.5 * _HOUR,
         "sojourn_p95_time": 12.5 * _DAY, "cost_mean": 1234.5,
         "cost_total": 0.0}


def test_node_label_renders_every_metric_kind():
    """Count, cases, share, repeats, a time and a cost, in metric order."""
    metrics = ["traversal_frequency", "frequency", "case_coverage",
               "relative_frequency", "repeat_frequency", "mean_time",
               "median_time", "sojourn_p95_time", "cost_mean", "cost_total"]
    assert _node_text(_NODE, metrics) == (
        "n=12 · n=7 · 5 cases · 12% · rpt 2 · avg 1.5m · med 1.5h"
        " · soj p95 12.5d · cost avg 1,234.50 · cost sum 0.00")


def test_node_label_follows_the_requested_order():
    """The label lists the metrics in the order they were asked for."""
    assert (_node_text(_NODE, ["cost_mean", "frequency", "mean_time"])
            == "cost avg 1,234.50 · n=7 · avg 1.5m")


def test_node_label_one_metric_each():
    """Each metric alone, so no separator hides a wrong piece."""
    assert _node_text(_NODE, ["frequency"]) == "n=7"
    assert _node_text(_NODE, ["case_coverage"]) == "5 cases"
    assert _node_text(_NODE, ["repeat_frequency"]) == "rpt 2"
    assert _node_text(_NODE, ["relative_frequency"]) == "12%"
    assert _node_text(_NODE, ["traversal_frequency"]) == "n=12"
    assert _node_text(_NODE, ["mean_time"]) == "avg 1.5m"
    assert _node_text(_NODE, ["cost_mean"]) == "cost avg 1,234.50"


def test_node_label_skips_absent_or_empty_values():
    """A metric the entry lacks, or a None / NaN value, adds no piece."""
    entry = {"frequency": 7, "mean_time": None, "median_time": float("nan"),
             "cost_mean": None, "cost_max": float("nan"), "unknown": 3.0}
    metrics = ["traversal_frequency", "relative_frequency",
               "repeat_frequency", "mean_time", "median_time", "max_time",
               "cost_mean", "cost_max", "cost_min", "frequency", "unknown"]
    assert _node_text(entry, metrics) == "n=7"
    assert _node_text(entry, ["mean_time", "cost_mean"]) is None
    assert _node_text({}, []) is None


# ---- edge labels -----------------------------------------------------------------

_EDGE = {"traversal_frequency": 12.0, "traversal_total": 48,
         "frequency": 7.0, "case_frequency": 5.0, "relative_frequency": 0.125,
         "median_time": 2 * _HOUR, "max_time": -3.0, "cost_mean": 5.0}


def test_edge_label_renders_every_metric_kind():
    """Count, share of the fork, frequency, cases, shares and a time."""
    metrics = ["traversal_frequency", "traversal_percentage", "frequency",
               "case_frequency", "relative_frequency", "percentage",
               "median_time", "max_time"]
    assert _edge_text(_EDGE, metrics, 0.4) == (
        "12 · 25% of 48 · 7 · 5c · 12% · 40% · med 2.0h · max -3s")


def test_edge_label_one_metric_each():
    """Each metric alone, so no separator hides a wrong piece."""
    assert _edge_text(_EDGE, ["traversal_percentage"], None) == "25% of 48"
    assert _edge_text(_EDGE, ["case_frequency"], None) == "5c"
    assert _edge_text(_EDGE, ["percentage"], 0.125) == "12%"
    assert _edge_text(_EDGE, ["percentage"], 0.0) == "0%"
    assert _edge_text(_EDGE, ["median_time"], None) == "med 2.0h"
    assert _edge_text(_EDGE, ["traversal_frequency"], None) == "12"


def test_edge_label_skips_absent_or_empty_values():
    """No share without a base or a percentage; no cost on an edge."""
    entry = {"traversal_frequency": 3, "mean_time": None,
             "median_time": float("nan"), "cost_mean": 5.0}
    metrics = ["traversal_percentage", "percentage", "frequency",
               "case_frequency", "relative_frequency", "mean_time",
               "median_time", "min_time", "cost_mean", "unknown"]
    assert _edge_text(entry, metrics, None) is None
    assert _edge_text(entry, metrics + ["traversal_frequency"], None) == "3"
    assert _edge_text({}, [], 0.5) is None


# ---- perf_<metric> metadata values ------------------------------------------------

def test_metric_value_counts_are_plain_integers():
    """Every count metric is written as a bare integer."""
    entry = {"frequency": 7.0, "case_coverage": 5.0, "repeat_frequency": 2.0,
             "case_frequency": 4.0, "traversal_frequency": 12.0}
    assert {m: _metric_value(m, entry) for m in entry} == {
        "frequency": "7", "case_coverage": "5", "repeat_frequency": "2",
        "case_frequency": "4", "traversal_frequency": "12"}


def test_metric_value_shares():
    """The event share keeps a decimal; the fork share does not."""
    assert _metric_value("relative_frequency",
                         {"relative_frequency": 1 / 3}) == "33.3%"
    assert _metric_value("percentage", {}, 0.4) == "40%"
    assert _metric_value("percentage", {}, 0.125) == "12%"
    assert _metric_value("percentage", {}, None) is None
    assert _metric_value("traversal_percentage", _EDGE) == "25% of 48"
    assert _metric_value("traversal_percentage", {}) is None


def test_metric_value_times_and_costs():
    """Times are formatted durations, costs formatted money."""
    assert _metric_value("median_time", _EDGE) == "2.0h"
    assert _metric_value("sojourn_p95_time", _NODE) == "12.5d"
    assert _metric_value("cost_mean", _NODE) == "1,234.50"
    assert _metric_value("cost_total", _NODE) == "0.00"


def test_metric_value_is_none_for_absent_or_unknown_metrics():
    """Nothing is written for a metric the entry lacks or nobody knows."""
    for m in ("frequency", "case_coverage", "repeat_frequency",
              "case_frequency", "traversal_frequency", "relative_frequency",
              "mean_time", "cost_mean", "unknown"):
        assert _metric_value(m, {}) is None, m
    assert _metric_value("unknown", {"unknown": 3.0}) is None
    assert _metric_value("traversal_total", _EDGE) is None


# ---- performer lines -------------------------------------------------------------

def test_no_performer_lines_for_an_empty_distribution():
    """An activity nobody is recorded for has no performer line."""
    assert _performer_lines({}) == (None, None)


def test_a_single_performer_has_no_others_line():
    """One performer: the whole share, and no second line."""
    assert _performer_lines({"Ann": 6}) == ("Ann 100% (6 of 6)", None)


def test_performer_counts_use_thousands_separators():
    """The docstring's example, to the character."""
    first, others = _performer_lines({"Claims Manager": 1975,
                                      "Funding Officer": 1160,
                                      "System": 464, "Ann": 268})
    assert first == "Claims Manager 51% (1,975 of 3,867)"
    assert others == "3 others: Funding Officer 30%, System 12%, Ann 7%"


def test_performer_lines_one_and_two_others():
    """"1 other" is singular; two are listed in full."""
    assert _performer_lines({"Ann": 4, "Bob": 2}) == (
        "Ann 67% (4 of 6)", "1 other: Bob 33%")
    assert _performer_lines({"Ann": 4, "Bob": 1, "Cy": 1}) == (
        "Ann 67% (4 of 6)", "2 others: Bob 17%, Cy 17%")


def test_performer_lines_four_others_name_three_and_one_more():
    """Past three, the rest are counted, not named."""
    _, others = _performer_lines({"A": 6, "B": 1, "C": 1, "D": 1, "E": 1})
    assert others == "4 others: B 10%, C 10%, D 10%, +1 more"


def test_performer_with_no_recorded_events_reads_zero_percent():
    """A zero count is a true 0%, not "<1%"."""
    assert _performer_lines({"A": 5, "B": 0})[1] == "1 other: B 0%"


def test_performer_shares_below_one_percent_read_less_than_one():
    """0.4% and 0.5% both read "<1%"; 0.6% rounds to 1%."""
    assert _performer_lines({"A": 996, "B": 4})[1] == "1 other: B <1%"
    assert _performer_lines({"A": 995, "B": 5})[1] == "1 other: B <1%"
    assert _performer_lines({"A": 994, "B": 6})[1] == "1 other: B 1%"


def test_performer_lines_with_no_events_at_all():
    """A distribution of zeros names the performer without dividing by 0."""
    assert _performer_lines({"A": 0}) == ("A", None)
    assert _performer_lines({"A": 0, "B": 0}) == ("A", "1 other: B 0%")


# ---- the performer and component metadata on a model ------------------------

def _log():
    """Six cases ▶ start → A → (B | C) → D → ■ end; Ann, Bob and sys perform."""
    rows = []
    for k in range(6):
        mid = "B" if k < 4 else "C"
        seq = [("▶ start", "sys", 0), ("A", "Ann" if k < 5 else "Bob", 1),
               (mid, "Bob", 2), ("D", "Ann", 3), ("■ end", "sys", 3)]
        for a, r, h in seq:
            rows.append({"case:concept:name": f"c{k}", "concept:name": a,
                         "org:resource": r,
                         "time:timestamp": _T0 + pd.Timedelta(hours=h + 24 * k)})
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def _discovered():
    return pm4py_ucm.discover_ucm_inductive(_log())


@pytest.fixture
def ucm(_discovered):
    return copy.deepcopy(_discovered)


def _perf(element):
    return [(md.name, md.value) for md in element.metadata
            if md.name.startswith("perf_")]


def _lanes(ucm):
    return {cr.cont_def.name: cr for m in ucm.maps for cr in m.cont_refs}


def _resps(ucm):
    return {n.resp_def.name: n for m in ucm.maps for n in m.nodes
            if isinstance(n, UCM.RespRef) and n.resp_def is not None}


def _stats(**kw):
    base = dict(
        performers_by_activity={"A": {"Ann": 5, "Bob": 1},
                                "D": {"Ann": 6}},
        performers={
            "Ann": {"events": 1234, "cases": 1500, "activities": ["A", "D"],
                    "cost": 44.0},
            "Bob": {"events": 7, "cases": 500,
                    "activities": ["A", "B", "C", "D", "E"], "cost": None},
            "sys": {"events": 12, "cases": 6,
                    "activities": ["A", "B", "C", "■ end", "▶ start"],
                    "cost": 56.0},
        },
        n_events=5000, total_cases=2000)
    base.update(kw)
    return PerformanceStats(**base)


def test_model_has_one_lane_per_performer(ucm):
    """The fixture's premise: lanes Ann (A, D), Bob (B, C), sys (start, end)."""
    assert set(_lanes(ucm)) == {"Ann", "Bob", "sys"}
    owner = {a: n.cont_ref.cont_def.name for a, n in _resps(ucm).items()}
    assert owner == {"▶ start": "sys", "A": "Ann", "B": "Bob", "C": "Bob",
                     "D": "Ann", "■ end": "sys"}


def test_activities_carry_their_performer_lines(ucm):
    """Two performers: both lines; one: the first only; none: nothing."""
    _annotate_performers(ucm.maps, _stats())
    r = _resps(ucm)
    assert _perf(r["A"]) == [("perf_performer", "Ann 83% (5 of 6)"),
                             ("perf_other_performers", "1 other: Bob 17%")]
    assert _perf(r["D"]) == [("perf_performer", "Ann 100% (6 of 6)")]
    assert _perf(r["B"]) == []


def test_component_lines_with_separators_and_shares(ucm):
    """Events, cases, activities and cost of a lane, to the character."""
    _annotate_performers(ucm.maps, _stats())
    assert _perf(_lanes(ucm)["Ann"]) == [
        ("perf_events", "1,234 (24.7% of the log's events)"),
        ("perf_cases", "1,500 cases (75%)"),
        ("perf_activities", "owns 2 activities"),
        ("perf_cost", "44.00 (44.0% of the log's cost)"),
    ]


def test_component_without_cost_and_with_three_other_activities(ucm):
    """No cost line without cost; exactly three others listed, no ellipsis."""
    _annotate_performers(ucm.maps, _stats())
    assert _perf(_lanes(ucm)["Bob"]) == [
        ("perf_events", "7 (0.1% of the log's events)"),
        ("perf_cases", "500 cases (25%)"),
        ("perf_activities",
         "owns 2 activities · also performs 3 others (A, D, E)"),
    ]


def test_component_with_four_other_activities_ends_in_an_ellipsis(ucm):
    """Past three, the other activities trail off with "…"."""
    stats = _stats()
    stats.performers["sys"]["activities"] = [
        "A", "B", "C", "D", "■ end", "▶ start"]
    _annotate_performers(ucm.maps, stats)
    lines = dict(_perf(_lanes(ucm)["sys"]))
    assert lines["perf_activities"] == (
        "owns 2 activities · also performs 4 others (A, B, C, …)")
    assert lines["perf_cost"] == "56.00 (56.0% of the log's cost)"


def test_component_owning_one_activity_and_performing_one_other(ucm):
    """Singular "activity" and "other"."""
    # Re-home D into Bob's lane: Ann now owns only A.
    resp_d = _resps(ucm)["D"]
    bob = _lanes(ucm)["Bob"]
    resp_d.cont_ref = bob
    stats = _stats()
    stats.performers["Ann"]["activities"] = ["A", "Z"]
    _annotate_performers(ucm.maps, stats)
    assert dict(_perf(_lanes(ucm)["Ann"]))["perf_activities"] == (
        "owns 1 activity · also performs 1 other (Z)")
    assert dict(_perf(bob))["perf_activities"] == (
        "owns 3 activities · also performs 2 others (A, E)")


def test_component_lines_without_log_totals(ucm):
    """No events, cases or cost totals: the counts stand alone."""
    stats = _stats(n_events=0, total_cases=0)
    stats.performers["Ann"]["cost"] = 0.0
    stats.performers["sys"]["cost"] = 0.0
    _annotate_performers(ucm.maps, stats)
    assert _perf(_lanes(ucm)["Ann"]) == [
        ("perf_events", "1,234"),
        ("perf_cases", "1,500 cases"),
        ("perf_activities", "owns 2 activities"),
        ("perf_cost", "0.00"),
    ]


def test_total_cost_skips_performers_without_cost(ucm):
    """A performer with no cost adds nothing to the log's cost."""
    stats = _stats()
    stats.performers["sys"]["cost"] = None
    _annotate_performers(ucm.maps, stats)
    assert dict(_perf(_lanes(ucm)["Ann"]))["perf_cost"] == (
        "44.00 (100.0% of the log's cost)")


def test_lane_without_performer_stats_gets_nothing(ucm):
    """A lane nobody in the log is named after carries no perf lines."""
    stats = _stats()
    del stats.performers["Bob"]
    _annotate_performers(ucm.maps, stats)
    assert _perf(_lanes(ucm)["Bob"]) == []
    assert _perf(_lanes(ucm)["Ann"])


def test_nothing_is_annotated_without_performers_by_activity(ucm):
    """Without a resource attribute there are no performer lines at all."""
    _annotate_performers(ucm.maps, _stats(performers_by_activity={}))
    assert all(_perf(cr) == [] for cr in _lanes(ucm).values())
    assert all(_perf(n) == [] for n in _resps(ucm).values())


def test_annotate_performance_writes_the_same_lines():
    """End to end: the real statistics give the hover text's numbers."""
    log = _log()
    ucm = pm4py_ucm.discover_ucm_inductive(log)
    pm4py_ucm.annotate_performance(ucm, log, node_metrics=["frequency"],
                                   edge_metrics=["frequency"])
    bob = dict(_perf(_lanes(ucm)["Bob"]))
    assert bob["perf_events"] == "7 (23.3% of the log's events)"
    assert bob["perf_cases"] == "6 cases (100%)"
    assert bob["perf_activities"] == (
        "owns 2 activities · also performs 1 other (A)")
    assert "perf_cost" not in bob


def test_a_reference_without_definition_owns_nothing(ucm):
    """A lane reference that lost its definition is read by its own name."""
    bob = _lanes(ucm)["Bob"]
    bob.cont_def = None
    _annotate_performers(ucm.maps, _stats())
    assert dict(_perf(bob))["perf_activities"] == (
        "owns 0 activities · also performs 5 others (A, B, C, …)")
