"""Tests for user-defined dashboards: the client contract, the metric
engine, and the parity of the Python engine with its JS counterpart.

The log fixtures are small and hand-computable on purpose — every
expected value below is one a reader can verify by counting, so a failure
names the broken semantic rather than just a changed number.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")

from pm4py_ucm.algo.dashboards import (
    CONTRACT_VERSION,
    aggregate,
    apply_filters,
    build_fact_table,
    bundle_script,
    catalog_json,
    check_targets,
    compute_widget,
    dashboard_html,
    fmt,
    write_dashboard,
    per_case_values,
    predicate_case_ids,
    scorecard,
    segment_axes,
    segment_keys,
    series_values,
    target_state,
    targets_exit_code,
    targets_report,
    worst_state,
)
from pm4py_ucm.algo.dashboards.engine import (
    _box_stats,
    _histogram,
    fmt_days,
    percentile,
    round_half_away,
    target_goal_value,
)
from pm4py_ucm.algo.dashboards.view import _script_body

DAY = 86400.0
REPO = Path(__file__).resolve().parents[1]
ASSETS = REPO / "pm4py_ucm" / "algo" / "dashboards" / "assets"
ENGINE_JS = ASSETS / "dash-engine.js"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _log():
    """Four cases with deliberately distinct shapes:

    * ``c0`` A→B→C over 3 days, resource R1, country AUS
    * ``c1`` A→B→C over 6 days, resource R2, country NZL
    * ``c2`` A→C — skips B entirely, so B-scoped metrics have no value
    * ``c3`` A→B→A→C — rework on A, and B→A→C, so A repeats
    """
    rows = []

    def add(cid, act, day, res, country, hour=0):
        rows.append({
            "case:concept:name": cid,
            "concept:name": act,
            "time:timestamp": pd.Timestamp("2026-01-05", tz="UTC")
                              + pd.Timedelta(days=day, hours=hour),
            "org:resource": res,
            "case:country": country,
        })

    # 2026-01-05 is a Monday.
    add("c0", "A", 0, "R1", "AUS"); add("c0", "B", 1, "R1", "AUS")
    add("c0", "C", 3, "R1", "AUS")
    add("c1", "A", 0, "R2", "NZL"); add("c1", "B", 2, "R2", "NZL")
    add("c1", "C", 6, "R2", "NZL")
    add("c2", "A", 0, "R1", "AUS"); add("c2", "C", 4, "R1", "AUS")
    add("c3", "A", 0, "R2", "NZL"); add("c3", "B", 1, "R2", "NZL")
    add("c3", "A", 2, "R2", "NZL"); add("c3", "C", 8, "R2", "NZL")
    return pd.DataFrame(rows)


def _interval_log():
    """Two cases of an interval log (start + completion per event).

    * ``c0`` A runs day -1 to 0, B runs day 2 to 4
    * ``c1`` A runs day -3 to 0, B runs day -0.5 to 1 (overlapping A)

    The first completion of both cases is day 0, but c0 starts on day -1
    and c1 on day -3: a case starts when its earliest event starts. c1's B
    overlaps A, so its wait is 0 (it waited for nothing).
    """
    base = pd.Timestamp("2026-01-05", tz="UTC")
    rows = []
    for cid, act, start, end, country in (
            ("c0", "A", -1, 0, "AUS"), ("c0", "B", 2, 4, "AUS"),
            ("c1", "A", -3, 0, "NZL"), ("c1", "B", -0.5, 1, "NZL")):
        rows.append({
            "case:concept:name": cid, "concept:name": act,
            "time:timestamp": base + pd.Timedelta(days=end),
            "start_timestamp": base + pd.Timedelta(days=start),
            "case:country": country,
        })
    return pd.DataFrame(rows)


@pytest.fixture()
def table():
    return build_fact_table(_log(), log_name="t")


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------

class TestContract:

    def test_shape_and_dictionaries(self, table):
        assert table.n_cases == 4
        assert table.n_events == 12
        assert table.activities == ["A", "B", "C"]
        assert table.resources == ["R1", "R2"]
        assert table.interval_log is False
        assert table.dropped_events == 0

    def test_csr_offsets_address_each_case(self, table):
        assert list(table.offsets) == [0, 3, 6, 8, 12]
        assert table.offsets[-1] == table.n_events

    def test_case_attribute_detected(self, table):
        attr = table.attribute("case:country")
        assert attr is not None
        assert attr.type == "enumeration"
        assert attr.values == ["AUS", "NZL"]

    def test_payload_round_trips_through_base64(self, table):
        payload = table.to_payload()
        assert payload["version"] == CONTRACT_VERSION
        import base64
        for key, buf in payload["buffers"].items():
            raw = base64.b64decode(buf["b64"])
            got = np.frombuffer(raw, dtype=buf["dtype"])
            assert np.array_equal(got, table.buffers[key]), key

    def test_unparseable_timestamps_are_dropped_not_absorbed(self):
        """A NaT must not become a case's start; it sentinels to int64
        min and would silently corrupt every duration in that case."""
        df = _log()
        df.loc[1, "time:timestamp"] = pd.NaT
        t = build_fact_table(df)
        assert t.dropped_events == 1
        assert t.n_events == 11
        # c0 is now A→C; its start is still the A event, not a sentinel.
        assert per_case_values(t, "duration")[0] == pytest.approx(3.0)

    def test_sampling_records_the_true_population(self):
        t = build_fact_table(_log(), max_payload_bytes=1, sample_cases=2)
        assert t.sampled is True
        assert t.sampled_from == 4
        assert t.n_cases == 2

    def test_sampling_is_deterministic(self):
        a = build_fact_table(_log(), max_payload_bytes=1, sample_cases=2)
        b = build_fact_table(_log(), max_payload_bytes=1, sample_cases=2)
        assert np.array_equal(a.starts, b.starts)


# ---------------------------------------------------------------------------
# Per-case metrics
# ---------------------------------------------------------------------------

class TestPerCaseValues:

    def test_duration(self, table):
        assert list(per_case_values(table, "duration")) == [3.0, 6.0, 4.0, 8.0]

    def test_event_count(self, table):
        assert list(per_case_values(table, "eventCount")) == [3, 3, 2, 4]

    def test_time_between(self, table):
        v = per_case_values(table, "timeBetween", {"from": "A", "to": "B"})
        assert v[0] == 1.0 and v[1] == 2.0 and v[3] == 1.0
        # c2 never runs B: no value, not a zero.
        assert np.isnan(v[2])

    def test_time_between_uses_the_to_that_follows_the_from(self, table):
        """c3 is A→B→A→C. B→A must find the *second* A, at day 2."""
        v = per_case_values(table, "timeBetween", {"from": "B", "to": "A"})
        assert v[3] == pytest.approx(1.0)
        # Cases without B→A contribute no value.
        assert all(np.isnan(v[i]) for i in (0, 1, 2))

    def test_time_between_missing_is_excluded_from_the_average(self, table):
        v = per_case_values(table, "timeBetween", {"from": "A", "to": "B"})
        # (1 + 2 + 1) / 3, not / 4 — c2 leaves the denominator.
        assert aggregate(v, "avg") == pytest.approx(4 / 3)

    def test_zero_length_transition_is_a_value_not_a_gap(self):
        """Two ordered events in the same second must read as 0 days, not
        as 'never happened' — the sub-second-transition bug."""
        df = pd.DataFrame([
            {"case:concept:name": "x", "concept:name": "A",
             "time:timestamp": pd.Timestamp("2026-01-01 00:00:00.100",
                                            tz="UTC")},
            {"case:concept:name": "x", "concept:name": "B",
             "time:timestamp": pd.Timestamp("2026-01-01 00:00:00.400",
                                            tz="UTC")},
        ])
        t = build_fact_table(df)
        v = per_case_values(t, "timeBetween", {"from": "A", "to": "B"})
        assert v[0] == 0.0
        assert not np.isnan(v[0])

    def test_rework(self, table):
        # Only c3 repeats an activity (A twice).
        assert list(per_case_values(table, "rework")) == [0, 0, 0, 1]
        assert aggregate(per_case_values(table, "rework"), "share") == 25.0

    def test_act_freq_and_presence_and_repeats(self, table):
        assert list(per_case_values(table, "actFreq", {"activity": "A"})) \
            == [1, 1, 1, 2]
        assert list(per_case_values(table, "actPresence", {"activity": "B"})) \
            == [1, 1, 0, 1]
        assert list(per_case_values(table, "actRepeats", {"activity": "A"})) \
            == [0, 0, 0, 1]

    def test_act_rework_is_among_the_cases_performing_the_activity(
            self, table):
        """A redone only in c3; B never redone, and c2 — which skips B —
        has no value rather than a zero that would dilute the rate."""
        a = per_case_values(table, "actRework", {"activity": "A"})
        assert list(a) == [0, 0, 0, 1]
        b = per_case_values(table, "actRework", {"activity": "B"})
        assert list(b[[0, 1, 3]]) == [0, 0, 0] and np.isnan(b[2])
        assert aggregate(a, "share") == pytest.approx(25.0)
        # An activity the log lacks is missing everywhere, not 0%.
        z = per_case_values(table, "actRework", {"activity": "Z"})
        assert np.all(np.isnan(z)) and aggregate(z, "share") is None

    def test_act_presence_counts_absence_as_zero_not_missing(self, table):
        """Presence is a property of every case, so c2 is a 0 and stays in
        the denominator — unlike a duration, which it has no value for."""
        v = per_case_values(table, "actPresence", {"activity": "B"})
        assert aggregate(v, "share") == 75.0

    def test_act_sojourn_is_case_weighted(self, table):
        """c3 runs A at day 0 (first event, no sojourn) and day 2 (2 days
        after B). Its per-case value is the mean over its own occurrences
        — one value, not two."""
        v = per_case_values(table, "actSojourn", {"activity": "A"})
        assert np.isnan(v[0])  # c0's only A is its first event
        assert v[3] == pytest.approx(1.0)  # day 2 minus B at day 1

    def test_edge_freq(self, table):
        v = per_case_values(table, "edgeFreq", {"from": "A", "to": "B"})
        assert list(v) == [1, 1, 0, 1]

    def test_edge_time(self, table):
        v = per_case_values(table, "edgeTime", {"from": "B", "to": "C"})
        assert v[0] == pytest.approx(2.0)
        assert v[1] == pytest.approx(4.0)
        assert np.isnan(v[2])

    def test_edge_share_excludes_cases_that_never_reach_the_fork(self, table):
        """A→B: c0, c1, c3 reach A and take it; c2 reaches A and does not.
        Every case reaches A, so the share is 3/4."""
        v = per_case_values(table, "edgeShare", {"from": "A", "to": "B"})
        assert list(v) == [1, 1, 0, 1]
        assert aggregate(v, "share") == 75.0

    def test_edge_share_denominator_is_cases_reaching_the_source(self, table):
        """B→C: c2 never runs B, so it is not in the denominator at all.
        c0 and c1 take B→C; c3 runs B→A, so it does not."""
        v = per_case_values(table, "edgeShare", {"from": "B", "to": "C"})
        assert np.isnan(v[2])
        assert aggregate(v, "share") == pytest.approx(200 / 3)

    def test_unknown_metric_raises(self, table):
        with pytest.raises(ValueError, match="Unknown metric"):
            per_case_values(table, "nope")

    def test_series_metric_rejected_by_per_case(self, table):
        with pytest.raises(ValueError, match="series metric"):
            per_case_values(table, "wip")


class TestServiceTimes:

    def test_service_time_needs_an_interval_log(self, table):
        v = per_case_values(table, "actService", {"activity": "A"})
        assert np.all(np.isnan(v))

    def test_service_and_waiting_on_an_interval_log(self):
        rows = []
        for act, day, dur in (("A", 0, 1), ("B", 4, 2)):
            rows.append({
                "case:concept:name": "c",
                "concept:name": act,
                "time:timestamp": pd.Timestamp("2026-01-01", tz="UTC")
                                  + pd.Timedelta(days=day),
                "start_timestamp": pd.Timestamp("2026-01-01", tz="UTC")
                                   + pd.Timedelta(days=day - dur),
            })
        t = build_fact_table(pd.DataFrame(rows))
        assert t.interval_log is True
        # B completes on day 4 having started on day 2: 2 days of service.
        assert per_case_values(t, "actService", {"activity": "B"})[0] \
            == pytest.approx(2.0)
        # B started day 2; the previous event (A) completed day 0.
        assert per_case_values(t, "actWaiting", {"activity": "B"})[0] \
            == pytest.approx(2.0)

    def test_start_after_completion_is_missing_not_clamped(self):
        """A corrupt interval must not become a fake zero-length service
        time that quietly drags the mean down."""
        rows = [{
            "case:concept:name": "c", "concept:name": "A",
            "time:timestamp": pd.Timestamp("2026-01-01", tz="UTC"),
            "start_timestamp": pd.Timestamp("2026-01-09", tz="UTC"),
        }]
        t = build_fact_table(pd.DataFrame(rows))
        assert np.isnan(per_case_values(t, "actService", {"activity": "A"})[0])

    def test_first_event_keeps_its_service_time(self):
        """A first event with a duration starts before the case's first
        completion. When that completion was taken as the case start, the
        start was discarded as "before the case", which dropped the first
        event of nearly every case of an interval log."""
        t = build_fact_table(_interval_log())
        assert t.interval_log is True
        # c0's A runs from day -1 to day 0; c1's A from day -3 to day 0.
        assert list(per_case_values(t, "actService", {"activity": "A"})) \
            == pytest.approx([1.0, 3.0])
        w = compute_widget({"id": "w", "metric": "actService", "agg": "avg",
                            "viz": "kpi", "params": {"activity": "A"}}, t)
        assert w["value"] == pytest.approx(2.0)

    def test_a_start_before_the_first_completion_is_kept_on_any_event(self):
        """c1's B starts half a day before A completes (real concurrency):
        1.5 d of service, kept; and no wait, since it waited for nothing
        (0, where it was -0.5 until 0.10)."""
        t = build_fact_table(_interval_log())
        assert per_case_values(t, "actService", {"activity": "B"})[1] \
            == pytest.approx(1.5)
        assert per_case_values(t, "actWaiting", {"activity": "B"})[1] \
            == pytest.approx(0.0)

    def test_case_duration_is_earliest_start_to_latest_completion(self):
        """On an interval log the case starts when its earliest event
        starts, not at its first completion (docs/dashboards.md §4;
        pm4py_ucm.util.timing). By hand: c0 runs day -1 to 4, c1 day -3
        to 1. First-to-last completion would give 4 and 1."""
        t = build_fact_table(_interval_log())
        assert list(per_case_values(t, "duration")) == pytest.approx([5.0, 4.0])
        base = pd.Timestamp("2026-01-05", tz="UTC")
        assert [int(s) for s in t.starts] == [
            int((base - pd.Timedelta(days=1)).timestamp()),
            int((base - pd.Timedelta(days=3)).timestamp())]

    def test_single_timestamp_duration_is_unchanged(self, table):
        assert list(per_case_values(table, "duration")) == [3.0, 6.0, 4.0, 8.0]

    def test_gaps_between_events_do_not_move_with_the_case_start(self):
        """Everything measured between two events is a difference of
        offsets, so it is the same whatever they are counted from."""
        t = build_fact_table(_interval_log())
        assert list(per_case_values(
            t, "timeBetween", {"from": "A", "to": "B"})) \
            == pytest.approx([4.0, 1.0])
        assert list(per_case_values(t, "actSojourn", {"activity": "B"})) \
            == pytest.approx([4.0, 1.0])
        assert list(per_case_values(
            t, "edgeTime", {"from": "A", "to": "B"})) \
            == pytest.approx([4.0, 1.0])

    def test_a_broken_start_counts_from_its_completion(self):
        """A start after its own completion (or one that does not parse)
        must neither stretch the case nor shorten it."""
        base = pd.Timestamp("2026-01-05", tz="UTC")
        rows = [
            {"case:concept:name": "c", "concept:name": "A",
             "time:timestamp": base,
             "start_timestamp": base + pd.Timedelta(days=9)},
            {"case:concept:name": "c", "concept:name": "B",
             "time:timestamp": base + pd.Timedelta(days=3),
             "start_timestamp": base + pd.Timedelta(days=2)},
            {"case:concept:name": "c", "concept:name": "C",
             "time:timestamp": base + pd.Timedelta(days=5),
             "start_timestamp": pd.NaT},
        ]
        t = build_fact_table(pd.DataFrame(rows))
        assert per_case_values(t, "duration")[0] == pytest.approx(5.0)
        assert np.isnan(per_case_values(t, "actService", {"activity": "A"})[0])
        assert per_case_values(t, "actService", {"activity": "B"})[0] \
            == pytest.approx(1.0)

    def test_time_axes_read_the_earliest_start(self):
        """A case whose first activity starts in December and completes in
        January belongs to December."""
        rows = [{"case:concept:name": "c", "concept:name": "A",
                 "time:timestamp": pd.Timestamp("2026-01-02", tz="UTC"),
                 "start_timestamp": pd.Timestamp("2025-12-30", tz="UTC")}]
        t = build_fact_table(pd.DataFrame(rows))
        _codes, labels = segment_keys(t, "year")
        assert labels == ["2025"]


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------

class TestAggregate:

    def test_basic_aggregations(self):
        v = [1.0, 2.0, 3.0, 4.0]
        assert aggregate(v, "avg") == 2.5
        assert aggregate(v, "sum") == 10.0
        assert aggregate(v, "min") == 1.0
        assert aggregate(v, "max") == 4.0

    def test_median_interpolates(self):
        """The package convention (docs/metrics.md) is numpy's linear
        interpolation, NOT the design prototype's nearest-rank."""
        assert aggregate([1.0, 2.0, 3.0, 4.0], "median") == 2.5

    def test_percentile_matches_numpy(self):
        rng = np.random.default_rng(3)
        for n in (1, 2, 5, 17, 100):
            v = rng.normal(size=n)
            for q in (0.5, 0.9, 0.95):
                assert percentile(v, q) == pytest.approx(
                    float(np.percentile(v, q * 100)))

    def test_missing_values_leave_the_denominator(self):
        assert aggregate([1.0, np.nan, 3.0], "avg") == 2.0

    def test_empty_is_none_not_zero(self):
        assert aggregate([], "avg") is None
        assert aggregate([np.nan], "avg") is None

    def test_share_is_percentage_of_nonzero(self):
        assert aggregate([1.0, 0.0, 1.0, 0.0], "share") == 50.0

    def test_unknown_aggregation_raises(self):
        with pytest.raises(ValueError, match="Unknown aggregation"):
            aggregate([1.0], "nope")


class TestFormatting:

    @pytest.mark.parametrize("value,unit,want", [
        (None, "d", "—"),
        (1.25, "d", "1.3 d"),      # half away from zero, not Python's 1.2
        (250.4, "d", "250 d"),     # no decimal past 100 days
        (1500.0, "d", "1,500 d"),
        (78.23, "%", "78.2%"),
        (1234.6, "n", "1,235"),
        (1234.5, "n", "1,235"),    # half away from zero, not Python's 1,234
        (-1.25, "d", "-1.3 d"),
    ])
    def test_fmt(self, value, unit, want):
        assert fmt(value, unit) == want

    def test_rounding_is_half_away_from_zero_not_bankers(self):
        """Both engines must print the same string for the same value, so
        the rule is explicit rather than each language's default."""
        assert round_half_away(5.25, 1) == pytest.approx(5.3)
        assert round_half_away(5.35, 1) == pytest.approx(5.4)
        assert round_half_away(1234.5) == 1235
        assert round_half_away(-0.5) == -1


# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------

class TestTargets:

    @pytest.mark.parametrize("value,want", [
        (10.0, "met"), (14.0, "met"), (16.0, "risk"),
        (18.0, "risk"), (20.0, "missed"),
    ])
    def test_at_most_target(self, value, want):
        t = {"on": True, "dir": "<=", "value": 14, "warn": 18}
        assert target_state(value, t) == want

    @pytest.mark.parametrize("value,want", [
        (95.0, "met"), (90.0, "met"), (85.0, "risk"), (70.0, "missed"),
    ])
    def test_at_least_target(self, value, want):
        t = {"on": True, "dir": ">=", "value": 90, "warn": 80}
        assert target_state(value, t) == want

    def test_no_target_no_state(self):
        assert target_state(5.0, None) is None
        assert target_state(5.0, {"on": False, "dir": "<=", "value": 1}) is None

    def test_no_value_no_state(self):
        assert target_state(None, {"on": True, "dir": "<=", "value": 1}) is None

    def test_worst_state_wins(self):
        assert worst_state(["met", "risk", "missed"]) == "missed"
        assert worst_state(["met", "risk"]) == "risk"
        assert worst_state(["met", None]) == "met"
        assert worst_state([None]) is None


# ---------------------------------------------------------------------------
# Filters and segmentation
# ---------------------------------------------------------------------------

class TestFilters:

    def test_contains(self, table):
        m = apply_filters(table, [{"field": "contains", "op": "is",
                                   "value": "B"}])
        assert list(m) == [True, True, False, True]

    def test_contains_negated(self, table):
        m = apply_filters(table, [{"field": "contains", "op": "not",
                                   "value": "B"}])
        assert list(m) == [False, False, True, False]

    def test_attribute_enum(self, table):
        m = apply_filters(table, [{"field": "attr:case:country",
                                   "op": "is", "value": "AUS"}])
        assert list(m) == [True, False, True, False]

    def test_resource(self, table):
        m = apply_filters(table, [{"field": "resource", "op": "is",
                                   "value": "R2"}])
        assert list(m) == [False, True, False, True]

    def test_date_range_includes_the_whole_final_period(self, table):
        m = apply_filters(table, [{"field": "date", "op": "between",
                                   "value": ["2026-01", "2026-01"]}])
        assert list(m) == [True, True, True, True]

    def test_filters_and_together(self, table):
        m = apply_filters(table, [
            {"field": "attr:case:country", "op": "is", "value": "NZL"},
            {"field": "contains", "op": "is", "value": "B"},
        ])
        assert list(m) == [False, True, False, True]

    def test_segment_drilldown_filter(self, table):
        m = apply_filters(table, [{"field": "segment", "op": "is",
                                   "value": ["resource", "R1"]}])
        assert list(m) == [True, False, True, False]

    def test_unknown_field_raises(self, table):
        with pytest.raises(ValueError, match="Unknown filter field"):
            apply_filters(table, [{"field": "bogus", "op": "is", "value": 1}])


class TestSegmentation:

    def test_axes_offered(self, table):
        ids = [a["id"] for a in segment_axes(table)]
        assert "resource" in ids and "variant" in ids
        assert "attr:case:country" in ids
        assert ids[:4] == ["year", "quarter", "month", "weekday"]

    def test_weekday_is_monday_first(self, table):
        """2026-01-05 is a Monday. A Sunday-first offset would label every
        case Tuesday."""
        codes, labels = segment_keys(table, "weekday")
        assert labels[0] == "Mon"
        assert [labels[c] for c in codes] == ["Mon"] * 4

    def test_month_and_quarter_labels(self, table):
        _, m = segment_keys(table, "month")
        assert m == ["2026-01"]
        _, q = segment_keys(table, "quarter")
        assert q == ["2026-Q1"]

    def test_resource(self, table):
        codes, labels = segment_keys(table, "resource")
        assert labels == ["R1", "R2"]
        assert [labels[c] for c in codes] == ["R1", "R2", "R1", "R2"]

    def test_attribute(self, table):
        codes, labels = segment_keys(table, "attr:case:country")
        assert labels == ["AUS", "NZL"]
        assert [labels[c] for c in codes] == ["AUS", "NZL", "AUS", "NZL"]

    def test_variants_ranked_by_frequency(self, table):
        codes, labels = segment_keys(table, "variant")
        # c0 and c1 share A→B→C; it must be v1.
        assert codes[0] == codes[1] == 0
        assert labels[0] == "v1"
        assert len(set(codes)) == 3

    def test_unknown_axis_raises(self, table):
        with pytest.raises(ValueError, match="Unknown segmentation axis"):
            segment_keys(table, "bogus")


# ---------------------------------------------------------------------------
# Discrete-integer (single-value) bins
# ---------------------------------------------------------------------------

def _priority_log(levels):
    """Log with an integer ``case:priority`` attribute; ``levels`` is
    ``[(value, n_cases), ...]``. One A→B→C case per id."""
    rows = []
    i = 0
    base = pd.Timestamp("2026-01-05", tz="UTC")
    for val, n in levels:
        for _ in range(n):
            cid = f"c{i:04d}"
            for k, act in enumerate(("A", "B", "C")):
                rows.append({
                    "case:concept:name": cid,
                    "concept:name": act,
                    "time:timestamp": base + pd.Timedelta(days=k),
                    "org:resource": "R1",
                    "case:priority": val,
                })
            i += 1
    return pd.DataFrame(rows)


class TestDiscreteIntegerBins:
    """A small set of whole-number values (e.g. priority levels) gets one
    bin per value, not quantile ranges — offered as discrete levels in the
    filter/segment UIs. Fewer than _MAX_DISCRETE_LEVELS (10) distinct values
    stays discrete *regardless of the requested bin count*; only genuinely
    continuous columns (≥ 10 distinct) get quantile ranges."""

    def test_bins_are_single_values(self):
        t = build_fact_table(
            _priority_log([(1, 2), (2, 3), (3, 2), (4, 1), (5, 2)]), bins=5)
        attr = t.attribute("case:priority")
        assert attr.type == "integer"
        assert [b.label for b in attr.bins] == ["1", "2", "3", "4", "5"]
        assert [(b.lo, b.hi) for b in attr.bins] == [
            (1.0, 1.0), (2.0, 2.0), (3.0, 3.0), (4.0, 4.0), (5.0, 5.0)]

    def test_segment_assigns_each_case_to_its_value(self):
        t = build_fact_table(_priority_log([(1, 2), (3, 1), (5, 2)]), bins=5)
        codes, labels = segment_keys(t, "attr:case:priority")
        assert labels == ["1", "3", "5"]
        assert [labels[c] for c in codes] == ["1", "1", "3", "5", "5"]

    def test_low_cardinality_stays_discrete_regardless_of_bin_count(self):
        # Five levels with only two bins requested: still one bin per level
        # (discrete), not two quantile ranges — the level column is discrete.
        t = build_fact_table(
            _priority_log([(1, 2), (2, 2), (3, 2), (4, 2), (5, 2)]), bins=2)
        attr = t.attribute("case:priority")
        assert attr.type == "integer"
        assert [b.label for b in attr.bins] == ["1", "2", "3", "4", "5"]
        assert not any("–" in b.label for b in attr.bins)

    def test_high_cardinality_gets_quantile_ranges(self):
        # Twelve distinct levels (≥ 10): genuinely continuous → quantile ranges.
        t = build_fact_table(
            _priority_log([(v, 2) for v in range(1, 13)]), bins=4)
        attr = t.attribute("case:priority")
        assert len(attr.bins) <= 4
        assert any("–" in b.label for b in attr.bins)

    def test_attr_still_numeric_for_a_discrete_level_column(self):
        # A discrete-level column keeps its numeric buffer, so the ƒ-formula
        # attr(...) reads the value (not an enum code) and can be compared.
        t = build_fact_table(_priority_log([(1, 2), (3, 1), (5, 2)]), bins=5)
        v = custom_values(t, 'attr("case:priority") >= 3')
        # 2 cases at level 1 (< 3 → 0); 1 at level 3 + 2 at level 5 (≥ 3 → 1).
        assert sorted(v) == [0, 0, 1, 1, 1]

    def test_js_parity_on_single_value_bins(self, tmp_path):
        t = build_fact_table(_priority_log([(1, 2), (3, 1), (5, 2)]), bins=5)
        spec = {"id": "prio", "metric": "eventCount", "viz": "bar",
                "agg": "sum", "segment": {"rows": "attr:case:priority"}}
        py = compute_widget(spec, t)
        js = _run_js(t.to_payload(), [spec], [[]],
                     catalog_json(interval_log=t.interval_log), tmp_path)[0]
        assert "error" not in js, js.get("error")
        assert [s["label"] for s in py["series"]] == ["1", "3", "5"]
        assert json.dumps(_norm(js["series"])) == \
            json.dumps(_norm(py["series"]))


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------

class TestWidgets:

    def test_kpi(self, table):
        w = compute_widget({"id": "w", "metric": "duration", "viz": "kpi",
                            "agg": "avg"}, table)
        assert w["value"] == pytest.approx(5.25)
        assert w["text"] == "5.3 d"
        assert w["nCases"] == 4

    def test_kpi_with_target(self, table):
        w = compute_widget({"id": "w", "metric": "duration", "viz": "kpi",
                            "agg": "avg",
                            "target": {"on": True, "dir": "<=", "value": 4,
                                       "warn": 6}}, table)
        assert w["state"] == "risk"
        assert w["sub"] == "target ≤ 4 d"

    def test_kpi_per_case_target_mode(self, table):
        """Durations are 3, 6, 4, 8. Against '<= 4 warn 6': two met, one
        risk, one missed."""
        w = compute_widget({"id": "w", "metric": "duration", "viz": "kpi",
                            "target": {"on": True, "dir": "<=", "value": 4,
                                       "warn": 6, "mode": "per_case",
                                       "shareGoal": 90}}, table)
        assert w["value"] == pytest.approx(50.0)
        assert w["unit"] == "%"
        assert w["distribution"] == {"met": 50.0, "risk": 25.0,
                                     "missed": 25.0}
        assert w["state"] == "missed"
        assert w["sub"] == "goal ≥ 90%"

    _PER_CASE = {"on": True, "dir": "<=", "value": 4, "warn": 6,
                 "mode": "per_case", "shareGoal": 90}

    def test_per_case_target_on_a_segmented_widget_is_a_share(self, table):
        """Durations are 3, 6, 4, 8 (AUS: 3, 4; NZL: 6, 8). Each bar is the
        share of its cases within 4 d: a percentage, not a duration."""
        w = compute_widget({"id": "w", "metric": "duration", "viz": "bar",
                            "segment": {"rows": "attr:case:country"},
                            "target": self._PER_CASE}, table)
        by = {p["label"]: p for p in w["series"]}
        assert by["AUS"]["value"] == pytest.approx(100.0)
        assert by["AUS"]["text"] == "100.0%"
        assert by["NZL"]["text"] == "0.0%"
        assert w["unit"] == "%"
        # The widget's own value is the share over all its cases, so the
        # scorecard compares like with like.
        assert w["value"] == pytest.approx(50.0)
        assert w["text"] == "50.0%"

    def test_per_case_target_on_a_grid_is_a_share(self, table):
        w = compute_widget({"id": "w", "metric": "duration", "viz": "table",
                            "segment": {"rows": "attr:case:country",
                                        "cols": "resource"},
                            "target": self._PER_CASE}, table)
        texts = [c["text"] for row in w["cells"] for c in row
                 if c["value"] is not None]
        assert texts and all(x.endswith("%") for x in texts)
        assert w["unit"] == "%"
        assert w["text"] == "50.0%"

    def test_per_case_target_on_the_activity_axis_is_a_share(self, table):
        w = compute_widget({"id": "w", "metric": "actSojourn", "viz": "bar",
                            "agg": "avg", "segment": {"rows": "activity"},
                            "target": self._PER_CASE}, table)
        assert w["series"]
        assert all(p["text"].endswith("%") for p in w["series"])
        assert w["unit"] == "%"

    def test_scorecard_row_of_a_segmented_per_case_widget(self, table):
        spec = {"id": "w", "metric": "duration", "viz": "bar",
                "segment": {"rows": "attr:case:country"},
                "target": self._PER_CASE}
        row = scorecard([spec], table)[0]
        assert row["goal"] == "≥ 90% of cases"
        assert row["actual"] == "50.0%"

    @pytest.mark.parametrize("viz", ["hist", "box"])
    def test_distribution_under_a_per_case_target_keeps_its_own_unit(
            self, table, viz):
        """The headline of such a widget is a share ("50.0%"), but the
        histogram's bins and the box plot's quartiles are still the
        metric's values, in days. Formatting them with the widget's unit
        printed "3.0%–8.0%" on the axis."""
        w = compute_widget({"id": "w", "metric": "duration", "viz": viz,
                            "target": self._PER_CASE}, table)
        assert w["unit"] == "%" and w["text"] == "50.0%"
        assert w["valueUnit"] == "d"
        assert (w[viz]["min"], w[viz]["max"]) == (3.0, 8.0)
        plain = compute_widget({"id": "w", "metric": "duration",
                                "viz": viz}, table)
        assert plain["valueUnit"] == plain["unit"] == "d"

    def test_the_ui_formats_distributions_with_their_own_unit(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "_histSvg(hh, w.unit)" not in ui
        assert "_boxSvg(bx, w.unit)" not in ui
        assert "_histSvg(w.hist, w.unit)" not in ui
        assert "_boxSvg(w.box, w.unit)" not in ui
        assert ui.count("distUnit(w)") >= 4

    def test_per_case_mode_on_a_switched_off_target_changes_nothing(self, table):
        """The mode is remembered when a target is switched off; the value
        is then the plain aggregate and must keep the metric's unit."""
        w = compute_widget({"id": "w", "metric": "duration", "viz": "kpi",
                            "agg": "avg",
                            "target": {**self._PER_CASE, "on": False}}, table)
        assert w["unit"] == "d"
        assert w["text"] == "5.3 d"

    def test_dashboard_filters_stack_on_widget_filters(self, table):
        spec = {"id": "w", "metric": "duration", "viz": "kpi",
                "filter": [{"field": "contains", "op": "is", "value": "B"}]}
        w = compute_widget(spec, table, dashboard_filters=[
            {"field": "attr:case:country", "op": "is", "value": "NZL"}])
        # NZL and contains B => c1 and c3 only.
        assert w["nCases"] == 2
        assert w["value"] == pytest.approx(7.0)

    def test_bar_by_one_axis(self, table):
        w = compute_widget({"id": "w", "metric": "duration", "viz": "bar",
                            "agg": "avg",
                            "segment": {"rows": "resource"}}, table)
        assert [s["label"] for s in w["series"]] == ["R1", "R2"]
        assert w["series"][0]["value"] == pytest.approx(3.5)
        assert w["series"][1]["value"] == pytest.approx(7.0)

    def test_table_by_two_axes(self, table):
        w = compute_widget({"id": "w", "metric": "duration", "viz": "table",
                            "agg": "avg",
                            "segment": {"rows": "attr:case:country",
                                        "cols": "resource"}}, table)
        assert w["rows"] == ["AUS", "NZL"]
        assert w["cols"] == ["R1", "R2"]
        # AUS is all R1, NZL all R2 — the off-diagonal has no cases.
        assert w["cells"][0][0]["value"] == pytest.approx(3.5)
        assert w["cells"][0][1]["value"] is None
        assert w["cells"][0][1]["text"] == "—"

    def test_empty_segments_are_omitted_not_zeroed(self, table):
        w = compute_widget({"id": "w", "metric": "timeBetween",
                            "params": {"from": "A", "to": "B"},
                            "viz": "bar", "segment": {"rows": "weekday"}},
                           table)
        # Only Monday has cases; the other six weekdays must not appear.
        assert [s["label"] for s in w["series"]] == ["Mon"]

    def test_segmented_widget_rolls_up_to_worst_segment(self, table):
        w = compute_widget({"id": "w", "metric": "duration", "viz": "bar",
                            "agg": "avg", "segment": {"rows": "resource"},
                            "target": {"on": True, "dir": "<=", "value": 4,
                                       "warn": 6}}, table)
        # R1 avg 3.5 (met), R2 avg 7.0 (missed) -> the widget is missed.
        assert w["state"] == "missed"

    def test_model_widget_computes_nothing(self, table):
        w = compute_widget({"id": "w", "metric": "duration",
                            "viz": "model"}, table)
        assert "value" not in w

    def test_percent_metric_forces_share(self, table):
        w = compute_widget({"id": "w", "metric": "rework", "viz": "kpi",
                            "agg": "avg"}, table)
        assert w["agg"] == "share"
        assert w["value"] == 25.0

    def test_sampled_flag_propagates_to_the_widget(self):
        t = build_fact_table(_log(), max_payload_bytes=1, sample_cases=2)
        w = compute_widget({"id": "w", "metric": "duration", "viz": "kpi"}, t)
        assert w["sampled"] is True

    def test_unknown_metric_raises(self, table):
        with pytest.raises(ValueError, match="Unknown metric"):
            compute_widget({"id": "w", "metric": "nope"}, table)


class TestSeriesMetrics:

    def test_arrival_rate(self, table):
        pts = series_values(table, "arrivalRate")
        assert [p["label"] for p in pts] == ["2026-01"]
        assert pts[0]["value"] == 4

    def test_wip_counts_open_cases_at_each_boundary(self):
        """One case spanning Jan→Mar: open at the Feb and Mar boundaries."""
        rows = [
            {"case:concept:name": "c", "concept:name": "A",
             "time:timestamp": pd.Timestamp("2026-01-15", tz="UTC")},
            {"case:concept:name": "c", "concept:name": "B",
             "time:timestamp": pd.Timestamp("2026-03-15", tz="UTC")},
        ]
        t = build_fact_table(pd.DataFrame(rows))
        pts = series_values(t, "wip")
        assert [(p["label"], p["value"]) for p in pts] == [
            ("2026-01", 0), ("2026-02", 1), ("2026-03", 1)]

    def test_series_respects_the_mask(self, table):
        m = apply_filters(table, [{"field": "resource", "op": "is",
                                   "value": "R1"}])
        assert series_values(table, "arrivalRate", m)[0]["value"] == 2


class TestScorecard:

    def test_only_targeted_widgets_appear(self, table):
        specs = [
            {"id": "a", "title": "no target", "metric": "duration",
             "viz": "kpi"},
            {"id": "b", "title": "with target", "metric": "duration",
             "viz": "kpi", "agg": "avg",
             "target": {"on": True, "dir": "<=", "value": 4, "warn": 6}},
        ]
        rows = scorecard(specs, table)
        assert [r["id"] for r in rows] == ["b"]
        assert rows[0]["goal"] == "≤ 4 d"
        assert rows[0]["actual"] == "5.3 d"
        assert rows[0]["state"] == "risk"

    def test_per_case_goal_is_the_share_goal_not_the_threshold(self, table):
        """In per_case mode the widget's value is a share, so its goal is
        the share goal. Printing the per-case threshold with the share's
        unit would read "≤ 4%" for a target that means "≥ 90% of cases
        within 4 days" — a different claim, not a formatting slip."""
        spec = {
            "id": "b", "title": "% within 4 d", "metric": "duration",
            "viz": "kpi",
            "target": {"on": True, "dir": "<=", "value": 4, "warn": 6,
                       "mode": "per_case", "shareGoal": 90},
        }
        row = scorecard([spec], table)[0]
        assert row["goal"] == "≥ 90% of cases"
        assert row["actual"] == "50.0%"
        assert target_goal_value(spec) == 90

    def test_per_case_without_a_share_goal_describes_the_threshold(self, table):
        spec = {
            "id": "b", "title": "t", "metric": "duration", "viz": "kpi",
            "target": {"on": True, "dir": "<=", "value": 4,
                       "mode": "per_case"},
        }
        assert scorecard([spec], table)[0]["goal"] == "per case ≤ 4 d"

    def test_aggregate_goal_measures_against_the_target_value(self, table):
        spec = {"id": "b", "metric": "duration", "viz": "kpi",
                "target": {"on": True, "dir": "<=", "value": 4}}
        assert target_goal_value(spec) == 4


class TestCatalog:

    def test_interval_metrics_are_listed_but_marked_unavailable(self):
        entries = {e["id"]: e for e in catalog_json(interval_log=False)}
        assert entries["actService"]["available"] is False
        assert "start_timestamp" in entries["actService"]["unavailableReason"]
        # Still present, so the composer can explain rather than hide.
        assert entries["duration"]["available"] is True

    def test_interval_log_enables_service_metrics(self):
        entries = {e["id"]: e for e in catalog_json(interval_log=True)}
        assert entries["actService"]["available"] is True

    def test_percent_metrics_only_offer_share(self):
        entries = {e["id"]: e for e in catalog_json(interval_log=True)}
        assert entries["rework"]["aggs"] == ["share"]


# ---------------------------------------------------------------------------
# ƒ custom-metric grammar
# ---------------------------------------------------------------------------

from pm4py_ucm.algo.dashboards import (  # noqa: E402
    FormulaError, compile_formula,
)
from pm4py_ucm.algo.dashboards.engine import custom_values  # noqa: E402


class TestFormulaParsing:

    def test_empty_is_an_error(self):
        assert compile_formula("")["ok"] is False
        assert compile_formula("   ")["error"] == "The formula is empty."

    def test_unknown_function(self):
        c = compile_formula('frequency("A")')
        assert not c["ok"] and "Unknown function" in c["error"]

    def test_wrong_arity(self):
        assert "takes 1 argument" in compile_formula("contains()")["error"]
        assert "takes 0 arguments" in compile_formula("duration(\"A\")")["error"]

    def test_single_equals_is_caught(self):
        assert "Use ==" in compile_formula("duration() = 5")["error"]

    def test_bare_string_rejected(self):
        # A quoted value is only legal as one side of a categorical == / != .
        assert not compile_formula('"Payment"')["ok"]
        assert not compile_formula('"a" + 1')["ok"]
        assert not compile_formula('duration() + "x"')["ok"]

    def test_categorical_equality_ok(self):
        # attr("X") == "value" (and !=) parse and are 0/1 indicators.
        for f in ('attr("Channel") == "Web"', 'attr("Channel") != "Web"',
                  '"Web" == attr("Channel")',
                  'attr("Channel") == "Web" or attr("Channel") == "Phone"'):
            c = compile_formula(f)
            assert c["ok"], (f, c["error"])
            assert c["resultType"] == "percent"
        # an inequality against a quoted value is rejected
        assert not compile_formula('attr("Channel") > "Web"')["ok"]


class TestPredicateCaseIds:
    """The ƒ attribute log-filter — predicate_case_ids over a fact table."""

    def test_categorical_equality_selects_cases(self):
        # c0/c2 are AUS, c1/c3 NZL (see _log()).
        aus = set(predicate_case_ids(_log(), 'attr("country") == "AUS"'))
        assert aus == {"c0", "c2"}
        nzl = set(predicate_case_ids(_log(), 'attr("country") != "AUS"'))
        assert nzl == {"c1", "c3"}

    def test_membership_via_or_and_unknown_value(self):
        both = set(predicate_case_ids(
            _log(), 'attr("country") == "AUS" or attr("country") == "NZL"'))
        assert both == {"c0", "c1", "c2", "c3"}
        assert set(predicate_case_ids(
            _log(), 'attr("country") == "ZZZ"')) == set()

    def test_numeric_and_time_predicate(self):
        # A > 6-day case is only c3 (8 days); combine with a categorical term.
        slow = set(predicate_case_ids(_log(), "duration() > 6"))
        assert slow == {"c3"}
        combined = set(predicate_case_ids(
            _log(), 'duration() > 3 and attr("country") == "NZL"'))
        assert combined == {"c1", "c3"}

    def test_bad_formula_raises(self):
        with pytest.raises(FormulaError):
            predicate_case_ids(_log(), 'attr("country") >')

    def test_non_string_argument_rejected(self):
        assert not compile_formula("count(5)")["ok"]

    def test_unbalanced_parens(self):
        assert not compile_formula("duration( >")["ok"]
        assert not compile_formula("(duration()")["ok"]

    @pytest.mark.parametrize("formula,want", [
        ("duration()", "time"),
        ('time_between("A", "B")', "time"),
        ('timestamp("A")', "time"),
        ('count("A")', "count"),
        ('count("A") + 1', "count"),
        ("duration() > 5", "percent"),
        ('contains("A")', "percent"),
        ('contains("A") and contains("B")', "percent"),
        ('not contains("A")', "percent"),
        ('duration() where contains("A")', "time"),
        ('contains("A") where duration() > 5', "percent"),
    ])
    def test_result_type(self, formula, want):
        assert compile_formula(formula)["resultType"] == want

    def test_unknown_names_are_warned_not_errors(self):
        c = compile_formula('contains("Nope") + attr("ghost")',
                            activities=["A"], attributes=["amount"])
        assert c["ok"] is True
        assert "Nope" in c["unknown"]
        assert "attr:ghost" in c["unknown"]


class TestFormulaEvaluation:
    """Evaluated against the hand-computable four-case fixture."""

    def test_duration(self, table):
        v = custom_values(table, "duration()")
        assert list(v) == [3.0, 6.0, 4.0, 8.0]

    def test_count(self, table):
        assert list(custom_values(table, 'count("A")')) == [1, 1, 1, 2]

    def test_contains_is_zero_one(self, table):
        assert list(custom_values(table, 'contains("B")')) == [1, 1, 0, 1]

    def test_comparison(self, table):
        # durations 3,6,4,8 > 4  ->  0,1,0,1
        assert list(custom_values(table, "duration() > 4")) == [0, 1, 0, 1]

    def test_arithmetic(self, table):
        # count(A): 1,1,1,2 ; count(C): 1,1,1,1 -> A + C*2
        assert list(custom_values(table, 'count("A") + count("C") * 2')) \
            == [3, 3, 3, 4]

    def test_where_excludes_via_null(self, table):
        v = custom_values(table, 'duration() where contains("B")')
        # c2 has no B -> null, not zero
        assert np.isnan(v[2])
        assert aggregate(v, "avg") == pytest.approx((3 + 6 + 8) / 3)

    def test_logic_and(self, table):
        # contains(B): 1,1,0,1 ; duration()>5: 0,1,0,1  -> and
        assert list(custom_values(table, 'contains("B") and duration() > 5')) \
            == [0, 1, 0, 1]

    def test_not(self, table):
        assert list(custom_values(table, 'not contains("B")')) == [0, 0, 1, 0]

    def test_null_propagates_through_arithmetic(self, table):
        # time_between A->B is null for c2 (no B); +1 stays null
        v = custom_values(table, 'time_between("A", "B") + 1')
        assert np.isnan(v[2])
        assert not np.isnan(v[0])

    def test_divide_by_zero_is_null_not_inf(self, table):
        v = custom_values(table, '1 / (count("B") - 1)')  # c0,c1,c3 have 1 B
        # count(B)-1 == 0 for those -> null, not inf
        assert np.isnan(v[0])

    def test_attr_numeric(self):
        df = pd.DataFrame([
            {"case:concept:name": "c1", "concept:name": "A",
             "time:timestamp": pd.Timestamp("2026-01-01", tz="UTC"),
             "case:amount": 100},
            {"case:concept:name": "c2", "concept:name": "A",
             "time:timestamp": pd.Timestamp("2026-01-02", tz="UTC"),
             "case:amount": 900},
        ])
        t = build_fact_table(df)
        v = custom_values(t, 'attr("case:amount") > 500')
        assert list(v) == [0, 1]

    def test_broken_formula_is_all_null_not_a_crash(self, table):
        v = custom_values(table, "duration( >")
        assert np.all(np.isnan(v))


class TestFormulaWidget:

    def test_custom_metric_in_a_widget(self, table):
        w = compute_widget({
            "id": "c", "metric": "custom", "viz": "kpi",
            "params": {"formula": "duration() > 4"},
        }, table)
        assert w["resultType"] == "percent"
        assert w["agg"] == "share"
        assert w["value"] == pytest.approx(50.0)   # 2 of 4 over 4 days

    def test_custom_time_metric_unit(self, table):
        w = compute_widget({
            "id": "c", "metric": "custom", "viz": "kpi", "agg": "avg",
            "params": {"formula": "duration()"},
        }, table)
        assert w["unit"] == "d"
        assert w["value"] == pytest.approx(5.25)

    def test_broken_custom_widget_renders_empty(self, table):
        w = compute_widget({"id": "c", "metric": "custom", "viz": "kpi",
                            "params": {"formula": "count("}}, table)
        assert w["text"] == "—"


class TestFormulaEditor:
    """The composer's ƒ editor, checked at the source level (the browser
    behaviour is verified live, not in CI)."""

    def test_composer_offers_a_custom_option(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert 'value: "custom"' in ui
        assert "ƒ Custom formula" in ui

    def test_editor_validates_with_the_same_engine_it_computes_with(self):
        """The chip and result type come from E.compileFormula, so what
        the editor says is valid is exactly what will run."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "E.compileFormula(fxArea.value" in ui

    def test_editor_rebuilds_aggregations_from_the_result_type(self):
        """The result type changes with the formula, so the aggregations
        on offer must follow it."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "AGGS_BY_TYPE" in ui and "rebuildAggs(spec.agg)" in ui

    def test_js_agg_table_matches_the_python_catalog(self):
        """AGGS_BY_TYPE is duplicated into JS because a custom metric has
        no catalog entry; it must still agree with the Python source."""
        from pm4py_ucm.algo.dashboards.catalog import AGGS_BY_TYPE

        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        for rtype, aggs in AGGS_BY_TYPE.items():
            # Each type's list appears verbatim in the JS table.
            js_list = ", ".join(f'"{a}"' for a in aggs)
            assert js_list in ui, f"{rtype}: {js_list}"


# ---------------------------------------------------------------------------
# The self-contained artifact
# ---------------------------------------------------------------------------

class TestView:
    """The app's Dashboards view and the exported report are one
    artifact, built here. These pin the properties that make it work
    offline and make it safe to embed."""

    def test_is_a_complete_document(self, table):
        html = dashboard_html(table, name="Ops")
        assert html.startswith("<!DOCTYPE html>")
        assert "<div id=\"pm-root\"></div>" in html
        assert "new Dashboard(" in html

    def test_is_self_contained(self, table):
        """No network of any kind: the export has to open from a USB
        stick with no server and no CDN."""
        html = dashboard_html(table)
        # The SVG XML namespace is an identifier `createElementNS` needs,
        # not a URL the page ever fetches — the one allowed `http://`.
        html = html.replace("http://www.w3.org/2000/svg", "")
        for bad in ("<script src=", "<link rel=\"stylesheet\"",
                    "http://", "https://", "import(", "fetch("):
            assert bad not in html, bad

    def test_engine_and_ui_are_both_inlined(self, table):
        html = dashboard_html(table)
        assert "function computeWidget" in html   # the engine
        assert "class Dashboard" in html          # the UI
        # The UI's import of the engine cannot survive: nothing can
        # resolve a relative specifier in a srcdoc/file:// page.
        assert 'from "./dash-engine.js"' not in html

    def test_no_bare_export_survives_inlining(self, table):
        """`export` outside a module is a syntax error — one left behind
        takes the whole view down."""
        assert "\nexport " not in dashboard_html(table)

    def test_engine_exports_reach_the_ui_namespace(self):
        """The UI calls E.<name>; the bundle builds E from the engine's
        exports, so those names must actually be found."""
        import re

        script = bundle_script()
        # The namespace is the IIFE's own return — the last one before it
        # closes, not the first `return {` in the engine's body.
        m = re.search(r"return \{([^{}]*)\};\n\}\)\(\);", script)
        assert m, "the engine IIFE's return statement is not where the " \
                  "bundler put it"
        ns = {n.strip() for n in m.group(1).split(",")}
        for name in ("decodePayload", "computeWidget", "applyFilters",
                     "scorecard", "segmentAxes", "segmentKeys", "fmt",
                     "heat", "commonEndpoints", "targetGoalValue"):
            assert name in ns, name

    def test_every_engine_call_the_ui_makes_is_exported(self):
        """Catches the real failure mode: the UI reaching for E.<name>
        that the engine does not export, which is a runtime TypeError in
        the browser and invisible to the Python suite."""
        import re

        engine = (ASSETS / "dash-engine.js").read_text(encoding="utf8")
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        exported = set(re.findall(
            r"^export\s+(?:async\s+)?(?:function|const|let|var|class)\s+"
            r"([A-Za-z_$][\w$]*)", engine, re.M))
        used = set(re.findall(r"\bE\.([A-Za-z_$][\w$]*)", ui))
        assert used, "no E.<name> calls found — did the UI stop using the " \
                     "engine namespace?"
        assert used <= exported, f"not exported by the engine: {used - exported}"

    def test_payload_cannot_break_out_of_the_script_element(self):
        """An activity named `</script>` must not end the element — every
        literal `<` in the config is escaped to \\u003c."""
        df = _log()
        df.loc[0, "concept:name"] = "</script><script>alert(1)</script>"
        html = dashboard_html(build_fact_table(df))
        assert "<script>alert(1)</script>" not in html
        assert "\\u003cscript>alert(1)" in html

    def test_the_config_stays_valid_json_with_html_in_it(self):
        """Escaping `<!--` to `<\\!--` would break JSON.parse (\\! is not a
        legal escape); a graphviz SVG's `<!-- Generated -->` comment hit
        exactly that. \\u003c keeps it parseable."""
        svg = {"ucm": "<svg><!-- Generated by graphviz --><g/></svg>"}
        html = dashboard_html(build_fact_table(_log()), model_svg=svg)
        blob = html.split('id="pm-data">', 1)[1].split("</script>", 1)[0]
        cfg = json.loads(blob)   # must not raise
        assert cfg["modelSvg"]["ucm"].startswith("<svg")
        assert "<!--" not in blob   # the raw comment never appears literally

    def test_the_bundle_cannot_break_out_of_the_script_element(self, table):
        """The HTML parser ends a <script> at the first `</script` in the
        raw text — inside a string, a regex, or a *comment*. A comment in
        dash-ui.js explaining this escaping once truncated the bundle at
        exactly that word, dumping the engine into the page body.
        """
        assert "</script" not in bundle_script().lower()

    def test_document_has_exactly_the_scripts_it_should(self, table):
        """The real invariant: the document must not be truncated. The
        *closing* tag count is what matters — a break-out mints an extra
        `</script>` — while a literal `<script` in a comment is harmless
        to the parser, so only closings are counted."""
        html = dashboard_html(table)
        # The JSON data block + the module script, each closed once.
        assert html.count("</script>") == 2
        # And the document actually reaches its end.
        assert html.rstrip().endswith("</html>")

    def test_script_escaping_preserves_javascript_meaning(self):
        r"""`<\/script` is identical to `</script` for JS, so escaping is
        safe inside strings and regexes — the transform must not mangle
        anything else."""
        src = 'const a = "</script>"; const b = /<\\/script>/; // </script>'
        out = _script_body(src)
        assert "</script" not in out
        assert out.count("<\\/script") == 3

    def test_specs_and_flags_travel_into_the_page(self, table):
        specs = [{"id": "w1", "metric": "duration", "viz": "kpi"}]
        html = dashboard_html(table, specs=specs, read_only=True, name="R")
        cfg = json.loads(html.split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg["readOnly"] is True
        assert cfg["name"] == "R"
        assert cfg["specs"] == specs
        assert cfg["payload"]["version"] == CONTRACT_VERSION
        assert len(cfg["catalog"]) == len(catalog_json(interval_log=False))

    def test_a_multi_dashboard_registry_travels_into_the_page(self, table):
        # An "export all" bundle: the whole registry in one read-only page, so
        # the client's header switcher moves between the named dashboards.
        dashboards = [
            {"id": "a", "name": "Alpha", "filters": [],
             "specs": [{"id": "w", "metric": "duration", "viz": "kpi"}]},
            {"id": "b", "name": "Beta", "specs": [], "filters": []},
        ]
        html = dashboard_html(table, dashboards=dashboards, active="b",
                              read_only=True)
        cfg = json.loads(html.split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg["active"] == "b"
        assert [d["name"] for d in cfg["dashboards"]] == ["Alpha", "Beta"]

    def test_storage_key_defaults_to_the_log(self, table):
        html = dashboard_html(table)
        assert '"storageKey":"t"' in html

    def test_pending_pin_travels_into_the_page(self, table):
        pin = {"id": "abc", "spec": {"id": "w9", "title": "Model",
                                     "metric": "duration", "viz": "model"}}
        html = dashboard_html(table, pending_pin=pin)
        cfg = json.loads(html.split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg["pendingPin"] == pin

    def test_absent_pin_is_a_splicable_null(self, table):
        """The app splices a pin into the *cached* document rather than
        keying the cache on it — a pin id is unique per click and would
        miss the cache every time, rebuilding a megabyte for nothing.
        That splice targets this exact literal."""
        assert '"pendingPin":null' in dashboard_html(table)

    def test_pin_is_applied_once(self):
        """The config is re-sent on every rerun, so an un-guarded pin
        would breed a new widget on each one."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "_applyPendingPin" in ui
        assert "applied.includes(pin.id)" in ui

    def test_composer_is_one_method_for_add_and_edit(self):
        """Add and edit must share the composer, or the two drift in what
        they can express. Edit replaces at the index; add appends."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "_openComposer(editSpec, editIndex" in ui
        assert "this.specs[editIndex] = clean" in ui   # edit path
        assert "this.specs.push(clean)" in ui           # add path
        # Edit opens on a deep copy, so a cancelled edit leaves the
        # original untouched.
        assert "JSON.parse(JSON.stringify(editSpec))" in ui

    def test_model_widgets_are_not_editable_by_the_composer(self):
        """A pinned model has no metric/segment/target for the
        metric-based composer to edit."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert 'if (!PINNED_VIZ.includes(w.viz))' in ui
        assert 'const PINNED_VIZ = ["model", "handover"]' in ui

    def test_pinned_handover_widget_renders_the_embedded_network(self):
        """A hand-over network pinned from the Model view (issue #161) is
        a pinned widget like the model: the engines compute nothing for
        it, the island draws the embedded SVG on the live stage, and the
        report gets a Hand-over section and hands the SVG down to its
        dashboard sections."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "this.handoverSvg = opts.handoverSvg" in ui
        assert 'w.viz === "handover"' in ui and "_handoverBody(w)" in ui
        assert "Hand-over network not mined" in ui
        eng = (ASSETS / "dash-engine.js").read_text(encoding="utf8")
        assert 'out.viz === "model" || out.viz === "handover"' in eng
        report = (ASSETS / "dash-report.js").read_text(encoding="utf8")
        assert "handoverSvg: this.handoverSvg" in report
        assert '{ id: "handover", label: "Hand-over" }' in report
        assert "_handoverSection()" in report
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        assert ".pm-w--model, .pm-w--handover { grid-column: span 4" in css

    def test_pinned_model_widget_is_zoomable(self):
        """The model widget renders a live, pannable diagram — inline SVG
        when the page carries it (crisp, stubs clickable), else the render
        as an <img> — driven by the same panZoom the Model view and the
        session report use. A bare <img> (the old widget) could not zoom,
        pan, or navigate stubs."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "this.modelSvg = opts.modelSvg" in ui   # inline SVG stored
        assert "pm-model--live" in ui                   # pannable stage
        assert "panZoom(pan, { fit: true })" in ui      # zoom/pan wired in
        report = (ASSETS / "dash-report.js").read_text(encoding="utf8")
        # panZoom grew a fit-to-box option (a small card would otherwise
        # open on a corner), and the report hands modelSvg down to its
        # embedded dashboard sections so their model widgets are crisp too.
        assert "opts.fit" in report
        assert "modelSvg: this.modelSvg" in report
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        assert ".pm-model--live" in css

    def test_widgets_are_draggable_and_resizable(self):
        """Reorder by dragging the grip, resize by dragging the corner
        handle; the span persists on the spec so it survives save/export."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        # Drag to reorder: a grip is the drag source, cards are drop targets.
        assert "pm-w__grip" in ui and 'draggable: "true"' in ui
        assert "setDragImage(card" in ui
        assert "_wireReorder(" in ui
        # Resize to a grid span stored on spec.size (persisted with the spec).
        assert "pm-w__resize" in ui
        assert "spec.size = last" in ui
        assert "card.style.gridColumn" in ui
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        assert ".pm-w__resize" in css and ".pm-w--dropzone" in css

    def test_filters_travel_into_the_page(self, table):
        f = [{"field": "contains", "op": "is", "value": "B"}]
        html = dashboard_html(table, filters=f)
        cfg = json.loads(html.split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg["filters"] == f

    def test_the_page_can_export_itself(self, table):
        """The page serialises itself rather than asking the server for an
        export — the only way the export can carry the widgets the user
        actually built, since components.html is one-way."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "exportHtml()" in ui
        # It must re-read the config it emits, or the export ships the
        # seed widgets instead of the user's.
        assert "cfg.specs = this.specs" in ui
        assert "cfg.readOnly = true" in ui
        # And it must apply the same script-escaping the Python side does.
        assert "scriptJson(cfg)" in ui

    def test_write_dashboard(self, table, tmp_path):
        p = tmp_path / "d.html"
        write_dashboard(p, table, name="Ops")
        assert p.read_text(encoding="utf8").startswith("<!DOCTYPE html>")


class TestSessionReport:
    """The multi-section report is a second shape of the same artifact,
    chosen by a mode switch. These pin the composition and the seam."""

    def test_bundle_carries_all_three_modules(self, table):
        """The report references Dashboard / h / E as bundle-scope names,
        so the engine, UI and report must be in one script."""
        s = bundle_script()
        assert "function computeWidget" in s   # engine
        assert "class Dashboard" in s          # UI
        assert "class Report" in s             # report
        assert "function buildSessionReport" in s
        # No import survived — they would be dead references in the bundle.
        assert 'from "./dash-engine.js"' not in s
        assert 'from "./dash-ui.js"' not in s

    def test_the_concatenated_bundle_parses(self):
        """Each module parses alone, but the bundle concatenates the UI
        and report at one scope — a name declared top-level in both is a
        SyntaxError that fails the whole script and renders nothing. Only
        checking the assembled bundle catches it (a duplicate STATE_LABEL
        did exactly this)."""
        import shutil
        import subprocess
        import tempfile

        node = shutil.which("node")
        if node is None:
            pytest.skip("node not available")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bundle.mjs"
            p.write_text(bundle_script(), encoding="utf8")
            r = subprocess.run([node, "--check", str(p)],
                               capture_output=True, text=True, timeout=60)
            assert r.returncode == 0, f"bundle does not parse:\n{r.stderr}"

    def test_bootstrap_switches_on_mode(self, table):
        html = dashboard_html(table)
        assert 'cfg.mode === "report"' in html
        assert "new Report(el, cfg)" in html
        assert "new Dashboard(el, cfg)" in html

    def test_handover_svg_travels_into_the_page(self, table):
        svg = "<svg xmlns='http://www.w3.org/2000/svg'><title>p0</title></svg>"
        def _payload(html):
            return json.loads(html.split('id="pm-data">', 1)[1]
                              .split("</script>", 1)[0].replace("\u003c", "<"))

        cfg = _payload(dashboard_html(table, handover_svg=svg))
        assert cfg["handoverSvg"] == svg
        assert _payload(dashboard_html(table))["handoverSvg"] == ""
        # The Python engine skips a pinned hand-over widget like a model.
        out = compute_widget({"id": "h", "title": "Hand-over",
                              "metric": "duration", "viz": "handover"}, table)
        assert out["viz"] == "handover" and "value" not in out

    def test_model_svg_travels_into_the_page(self, table):
        svg = {"ucm": "<svg id='u'></svg>", "bpmn": "<svg id='b'></svg>"}
        html = dashboard_html(table, model_svg=svg)
        cfg = json.loads(html.split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg["modelSvg"] == svg

    def test_family_report_travels_into_the_page(self, table):
        # The family statistics report rides in the config for the session
        # report's Family section; its <script>/</script> must survive the
        # \\u003c escaping without breaking the embedding document.
        report = "<!DOCTYPE html><body><script>var x = 1;</script><p>hi</p></body>"
        html = dashboard_html(table, family_report=report)
        # The document is not truncated by the embedded </script>.
        assert html.count("</script>") == html.count("<script")
        cfg = json.loads(html.split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg["familyReport"] == report

    def test_family_report_absent_by_default(self, table):
        cfg = json.loads(dashboard_html(table).split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg["familyReport"] is None

    def test_default_page_is_dashboard_mode(self, table):
        cfg = json.loads(dashboard_html(table).split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg.get("mode") in (None, "dashboard")

    def test_report_is_built_client_side_from_live_state(self):
        """buildSessionReport clones the page and swaps in the user's live
        specs — a server build would only know the seed dashboard."""
        report = (ASSETS / "dash-report.js").read_text(encoding="utf8")
        assert "specs: dash.specs" in report
        assert 'cfg.mode = "report"' in report
        # Same script-escape the rest of the export path uses.
        assert "scriptJson(cfg)" in report

    def test_report_reuses_the_dashboard_for_its_sections(self):
        """A widget must look identical in the app and the report, so the
        report renders sections with the same Dashboard, headless."""
        report = (ASSETS / "dash-report.js").read_text(encoding="utf8")
        assert "new Dashboard(mount, {" in report
        assert "headless: true" in report

    def test_scorecard_breach_drilldown(self):
        """A segmented target's scorecard row expands to the breaching
        segments; clicking one filters the dashboard to it."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "_breachingSegments(" in ui and "_drillBreach(" in ui
        # A breach chip reuses the same _drill a table cell uses.
        assert "this._drillBreach(b)" in ui
        assert 's === "missed" || s === "risk"' in ui
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        assert ".pm-score__seg" in css and ".pm-score__detail--open" in css

    def test_multiple_named_dashboards(self):
        """Several named dashboards persist in one per-log registry, with a
        header switcher (new / rename / delete). A read-only or headless
        instance is a single ephemeral dashboard — no registry."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "_loadRegistry(" in ui and "_regKey()" in ui
        assert "_switchTo(" in ui and "_newDashboard(" in ui \
            and "_renameDashboard(" in ui and "_deleteDashboard(" in ui
        assert "_dashSwitcher(" in ui
        # A legacy single-dashboard store migrates into the first dashboard.
        assert "Migrate a legacy single-dashboard store" in ui
        # Read-only / headless bypass the registry (single dashboard).
        assert "this._multi = !this.readOnly && !this.headless" in ui
        assert "if (!this._multi) { this._reg = seed(); return; }" in ui
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        assert ".pm-dashbar" in css and ".pm-dashsel" in css

    def test_export_all_dashboards_in_one_file(self):
        """'Export all' bundles the whole registry into one read-only,
        switchable HTML file; the viewer loads dashboards[] and its
        switcher drops the edit controls."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "exportAllHtml(" in ui and "downloadAllExport(" in ui
        assert "⬇ Export all" in ui
        assert "cfg.dashboards = JSON.parse" in ui and "cfg.active = this.activeId" in ui
        # The viewer loads a bundled set over the localStorage registry.
        assert "Array.isArray(opts.dashboards)" in ui

    def test_headless_dashboard_has_no_header(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "this.headless = !!opts.headless" in ui
        assert 'this.headless ? document.createComment("headless")' in ui


class TestTheme:
    """Dark mode.

    The bug this pins was white text on a white background: the shell
    hard-coded the light paper surface while the host kept its near-white
    text, for a contrast ratio of 1.01:1. Every colour therefore has to
    be a token that moves with the theme.
    """

    def test_theme_reaches_the_page_and_the_root(self, table):
        html = dashboard_html(table, theme="dark")
        assert '<html lang="en" data-theme="dark">' in html
        cfg = json.loads(html.split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg["theme"] == "dark"

    def test_theme_is_on_html_so_the_page_does_not_flash(self, table):
        """The browser paints the page background before any script runs,
        so a pinned theme must be in the markup, not applied later."""
        html = dashboard_html(table, theme="dark")
        head = html.split("<head>", 1)[0]
        assert 'data-theme="dark"' in head

    def test_auto_theme_leaves_it_to_the_viewer(self, table):
        html = dashboard_html(table)
        assert '<html lang="en">' in html
        cfg = json.loads(html.split('id="pm-data">', 1)[1]
                         .split("</script>", 1)[0].replace("\\u003c", "<"))
        assert cfg["theme"] is None

    def test_bad_theme_rejected(self, table):
        with pytest.raises(ValueError, match="theme must be"):
            dashboard_html(table, theme="garnet")

    def test_stylesheet_defines_both_palettes(self):
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        assert "@media (prefers-color-scheme: dark)" in css  # the export
        assert '.pm-dash[data-theme="dark"]' in css          # a host tells us
        # An explicit light request must beat a dark OS.
        assert '.pm-dash:not([data-theme="light"])' in css

    def test_every_dark_token_has_a_light_counterpart(self):
        """A token defined in only one palette falls back to the other
        theme's value — which is exactly how white-on-white happens."""
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        blocks = re.findall(r"\{([^{}]*)\}", css)
        names = lambda b: set(re.findall(r"(--[\w-]+)\s*:", b))
        light = names(blocks[0])                       # the .pm-dash block
        dark = names([b for b in blocks
                      if "--paper: #14161b" in b][0])
        colourish = {n for n in light
                     if not n.startswith(("--f-", "--gap", "--row-h"))}
        assert colourish - dark == set(), \
            f"defined in light but not dark: {sorted(colourish - dark)}"

    def test_no_colour_is_hardcoded_outside_the_palettes(self):
        """Every colour must be a token; one stray hex is one surface that
        will not follow the theme."""
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        body = css.split(".pm-dash *, .pm-dash *::before", 1)[1]
        hexes = re.findall(r"#[0-9a-fA-F]{3,8}\b", body)
        # #fff on a garnet fill, and the two rgba() scrim/shadow blacks,
        # are theme-independent by construction.
        assert [h for h in hexes if h.lower() not in ("#fff", "#ffffff")] \
            == [], f"hard-coded colours outside the palettes: {hexes}"

    def test_heat_ramp_has_a_dark_variant(self):
        """The ramp is a function of the value, so CSS tokens cannot
        reach it — the two themes are spelled out in JS."""
        js = (ASSETS / "dash-engine.js").read_text(encoding="utf8")
        assert "export function heat(u, dark, palette)" in js
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        # Every call site must pass the resolved theme, or a chart keeps
        # the light ramp on a dark page; and the palette, or it keeps the
        # default colours under another one.
        assert "E.heat(" in ui
        assert not re.search(
            r"E\.heat\([^)]*\)(?<!this\.dark, this\.palette\))", ui), \
            "an E.heat() call is not passing this.dark, this.palette"

    def test_surfaces_outside_the_root_are_told_the_theme(self):
        """The toast and the modal scrim mount on <body>, outside the
        dashboard root, so they inherit no data-theme."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert '"data-theme": theme' in ui       # the scrim
        assert 'el.setAttribute("data-theme", theme)' in ui  # the toast
        assert ui.count("theme: this._theme()") >= 3

    def test_embedded_island_reads_the_live_host_theme(self):
        """The partial-refresh fix: rather than trust the theme Python
        baked in (which can lag a rerun), the embedded island reads the
        host's own color-scheme and re-themes on change."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "_hostThemeSource" in ui
        assert "window.parent.document" in ui
        assert 'cs.colorScheme === "dark"' in ui
        assert "MutationObserver" in ui
        # The theme must reach both the root (token block) and <html>
        # (the page background), or a dark board keeps a light gutter.
        assert 'document.documentElement.setAttribute("data-theme"' in ui

    def test_theme_read_falls_back_when_there_is_no_host(self):
        """A standalone export is top-level, so window.parent === window;
        it must then use the pinned/OS theme, not crash reaching for a
        host."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "if (window.parent === window) return null" in ui


class TestDurationFormat:
    """Time values (in days) adapt their unit so short durations read in
    hours / minutes / seconds, not "0.0 d"."""

    def test_adaptive_units(self):
        assert fmt_days(0.0) == "0 s"
        assert fmt_days(0.1) == "2.4 h"
        assert fmt_days(0.03) == "43.2 m"
        assert fmt_days(0.001) == "1.4 m"
        assert fmt_days(0.0001) == "9 s"
        assert fmt_days(1.0) == "1.0 d"      # ≥ 1 day keeps days
        assert fmt_days(5.25) == "5.3 d"
        assert fmt_days(142.0) == "142 d"    # ≥ 100 loses the decimal

    def test_js_parity(self, tmp_path):
        node = shutil.which("node")
        if node is None:
            pytest.skip("node is not available")
        vals = [0.0, 0.1, 0.03, 0.001, 0.0001, 1.0, 5.25, 142.0, 2.4,
                0.5, 99.94, 100.0, 0.04166667]
        runner = tmp_path / "fmt.mjs"
        runner.write_text(
            f"import {{ fmtDays }} from "
            f"{json.dumps(ENGINE_JS.resolve().as_uri())};\n"
            f"const vals = {json.dumps(vals)};\n"
            "process.stdout.write(JSON.stringify(vals.map(fmtDays)));\n",
            encoding="utf8")
        proc = subprocess.run([node, str(runner)], capture_output=True,
                              text=True, encoding="utf8", timeout=60)
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == [fmt_days(v) for v in vals]


# ---------------------------------------------------------------------------
# Python <-> JS parity
# ---------------------------------------------------------------------------

_PARITY_SPECS = [
    # The Activity axis: the one axis that varies the metric's parameter
    # instead of partitioning the cases — as bars, as a heatmap either way
    # round, with a time metric that is missing where the activity is, and
    # scored against a target.
    {"id": "kpi-act-rework", "metric": "actRework", "viz": "kpi",
     "params": {"activity": "A"}},
    {"id": "kpi-act-rework-missing", "metric": "actRework", "viz": "kpi",
     "params": {"activity": "nope"}},
    {"id": "act-axis-rework", "metric": "actRework", "viz": "table",
     "params": {}, "segment": {"rows": "activity", "cols": "resource"}},
    {"id": "act-axis-sojourn", "metric": "actSojourn", "agg": "avg",
     "viz": "bar", "params": {}, "segment": {"rows": "activity"}},
    {"id": "act-axis-presence-grid", "metric": "actPresence",
     "viz": "table", "params": {"activity": "ignored"},
     "segment": {"rows": "activity", "cols": "attr:case:country"}},
    {"id": "act-axis-freq-cols", "metric": "actFreq", "agg": "sum",
     "viz": "table", "params": {},
     "segment": {"rows": "resource", "cols": "activity"},
     "target": {"on": True, "dir": "<=", "value": 2, "warn": 3,
                "mode": "aggregate"}},
    {"id": "kpi-duration", "metric": "duration", "viz": "kpi", "agg": "avg"},
    {"id": "kpi-median", "metric": "duration", "viz": "kpi", "agg": "median"},
    {"id": "kpi-p90", "metric": "duration", "viz": "kpi", "agg": "p90"},
    {"id": "kpi-events", "metric": "eventCount", "viz": "kpi", "agg": "sum"},
    {"id": "kpi-rework", "metric": "rework", "viz": "kpi"},
    {"id": "kpi-tb", "metric": "timeBetween", "viz": "kpi",
     "params": {"from": "A", "to": "B"}, "agg": "avg"},
    {"id": "kpi-tb-loop", "metric": "timeBetween", "viz": "kpi",
     "params": {"from": "B", "to": "A"}, "agg": "avg"},
    {"id": "kpi-sojourn", "metric": "actSojourn", "viz": "kpi",
     "params": {"activity": "A"}, "agg": "avg"},
    {"id": "kpi-edgeshare", "metric": "edgeShare", "viz": "kpi",
     "params": {"from": "B", "to": "C"}},
    {"id": "kpi-edgetime", "metric": "edgeTime", "viz": "kpi",
     "params": {"from": "A", "to": "B"}, "agg": "avg"},
    {"id": "kpi-repeats", "metric": "actRepeats", "viz": "kpi",
     "params": {"activity": "A"}, "agg": "max"},
    {"id": "bar-resource", "metric": "duration", "viz": "bar",
     "agg": "avg", "segment": {"rows": "resource"}},
    {"id": "bar-weekday", "metric": "duration", "viz": "bar",
     "agg": "avg", "segment": {"rows": "weekday"}},
    {"id": "bar-variant", "metric": "duration", "viz": "bar",
     "agg": "avg", "segment": {"rows": "variant"}},
    {"id": "table-country-resource", "metric": "duration", "viz": "table",
     "agg": "avg", "segment": {"rows": "attr:case:country",
                               "cols": "resource"}},
    {"id": "table-month-country", "metric": "eventCount", "viz": "table",
     "agg": "sum", "segment": {"rows": "month",
                               "cols": "attr:case:country"}},
    {"id": "kpi-target", "metric": "duration", "viz": "kpi", "agg": "avg",
     "target": {"on": True, "dir": "<=", "value": 4, "warn": 6}},
    {"id": "kpi-target-ge", "metric": "duration", "viz": "kpi", "agg": "avg",
     "target": {"on": True, "dir": ">=", "value": 6, "warn": 5}},
    {"id": "kpi-percase", "metric": "duration", "viz": "kpi",
     "target": {"on": True, "dir": "<=", "value": 4, "warn": 6,
                "mode": "per_case", "shareGoal": 90, "shareWarn": 40}},
    {"id": "table-target", "metric": "duration", "viz": "table", "agg": "avg",
     "segment": {"rows": "attr:case:country", "cols": "resource"},
     "target": {"on": True, "dir": "<=", "value": 4, "warn": 6}},
    {"id": "filtered", "metric": "duration", "viz": "kpi", "agg": "avg",
     "filter": [{"field": "contains", "op": "is", "value": "B"}]},
    {"id": "filtered-attr", "metric": "duration", "viz": "kpi", "agg": "avg",
     "filter": [{"field": "attr:case:country", "op": "is", "value": "NZL"}]},
    {"id": "filtered-segment", "metric": "duration", "viz": "kpi",
     "agg": "avg",
     "filter": [{"field": "segment", "op": "is",
                 "value": ["resource", "R1"]}]},
    {"id": "series-wip", "metric": "wip", "viz": "bar", "agg": "avg"},
    {"id": "series-arrival", "metric": "arrivalRate", "viz": "bar",
     "agg": "sum"},
    {"id": "series-completion", "metric": "completionRate", "viz": "bar",
     "agg": "sum"},
    # ƒ custom formulas — the parity-risky part is the evaluator's
    # arithmetic / comparison / logic / where / null propagation, all of
    # which these exercise on the fixture's A/B/C activities.
    {"id": "cust-count", "metric": "custom", "viz": "kpi", "agg": "avg",
     "params": {"formula": 'count("A")'}},
    {"id": "cust-contains", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'contains("B")'}},
    {"id": "cust-cmp", "metric": "custom", "viz": "kpi",
     "params": {"formula": "duration() > 4"}},
    {"id": "cust-arith", "metric": "custom", "viz": "kpi", "agg": "avg",
     "params": {"formula": 'count("A") + count("C") * 2'}},
    {"id": "cust-where", "metric": "custom", "viz": "kpi", "agg": "avg",
     "params": {"formula": 'duration() where contains("B")'}},
    {"id": "cust-logic", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'contains("B") and duration() > 5'}},
    {"id": "cust-not", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'not contains("B")'}},
    # starts_with / ends_with: variadic, ties at the edge, and mixed with
    # the other functions.
    {"id": "cust-starts", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'starts_with("A")'}},
    {"id": "cust-ends-any", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'ends_with("C", "B")'}},
    {"id": "cust-endpoints", "metric": "custom", "viz": "kpi", "agg": "avg",
     "params": {"formula": 'duration() where starts_with("A") and not ends_with("C")'}},
    {"id": "cust-starts-missing", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'starts_with("nope")'}},
    {"id": "cust-tb", "metric": "custom", "viz": "kpi", "agg": "median",
     "params": {"formula": 'time_between("A", "C")'}},
    {"id": "cust-seg", "metric": "custom", "viz": "table", "agg": "avg",
     "params": {"formula": 'count("A")'},
     "segment": {"rows": "attr:case:country", "cols": "resource"}},
    {"id": "cust-broken", "metric": "custom", "viz": "kpi",
     "params": {"formula": "duration( >"}},
    # Categorical equality — the new attr("X") == "value" form (and !=, or,
    # and a where clause mixing it with a numeric predicate). These exercise
    # the attr_eq primitive and the cmp categorical branch in both engines.
    {"id": "cust-cat-eq", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'attr("country") == "AUS"'}},
    {"id": "cust-cat-ne", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'attr("country") != "AUS"'}},
    {"id": "cust-cat-unknown", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'attr("country") == "ZZZ"'}},
    {"id": "cust-cat-or", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'attr("country") == "AUS" or attr("country") == "NZL"'}},
    {"id": "cust-cat-where", "metric": "custom", "viz": "kpi", "agg": "avg",
     "params": {"formula": 'duration() where attr("country") == "AUS"'}},
    {"id": "cust-has-value", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'has_value("country")'}},
    {"id": "cust-has-no-value", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'duration() where not has_value("country")'}},
    {"id": "cust-has-value-unknown", "metric": "custom", "viz": "kpi",
     "params": {"formula": 'not has_value("nowhere")'}},
    # A summed time — the aggregation a pie needs, now offered for times
    # as well as counts.
    {"id": "kpi-duration-sum", "metric": "duration", "viz": "kpi",
     "agg": "sum", "params": {}},
    {"id": "bar-duration-sum", "metric": "duration", "viz": "bar",
     "agg": "sum", "segment": {"rows": "attr:case:country"}},
    # Distribution shapes: the continuous path (duration) and the
    # whole-number path (a count) for both the histogram and the box plot.
    {"id": "hist-duration", "metric": "duration", "viz": "hist",
     "agg": "avg", "params": {}},
    {"id": "box-duration", "metric": "duration", "viz": "box",
     "agg": "avg", "params": {}},
    {"id": "hist-count", "metric": "actFreq", "viz": "hist", "agg": "avg",
     "params": {"activity": "A"}},
    {"id": "box-count", "metric": "actFreq", "viz": "box", "agg": "avg",
     "params": {"activity": "A"}},
    # A per-case target on segmented widgets: every bar and cell is a
    # share, formatted as one; and the mode left on a switched-off target.
    {"id": "bar-percase", "metric": "duration", "viz": "bar",
     "segment": {"rows": "attr:case:country"},
     "target": {"on": True, "dir": "<=", "value": 4, "warn": 6,
                "mode": "per_case", "shareGoal": 90, "shareWarn": 40}},
    {"id": "table-percase", "metric": "duration", "viz": "table",
     "segment": {"rows": "attr:case:country", "cols": "resource"},
     "target": {"on": True, "dir": "<=", "value": 4, "warn": 6,
                "mode": "per_case", "shareGoal": 90}},
    {"id": "act-axis-percase", "metric": "actSojourn", "viz": "bar",
     "agg": "avg", "params": {}, "segment": {"rows": "activity"},
     "target": {"on": True, "dir": "<=", "value": 2, "mode": "per_case"}},
    {"id": "act-grid-percase", "metric": "actSojourn", "viz": "table",
     "agg": "avg", "params": {},
     "segment": {"rows": "activity", "cols": "attr:case:country"},
     "target": {"on": True, "dir": "<=", "value": 2, "mode": "per_case"}},
    {"id": "hist-percase", "metric": "duration", "viz": "hist",
     "target": {"on": True, "dir": "<=", "value": 4, "mode": "per_case"}},
    {"id": "box-percase", "metric": "duration", "viz": "box",
     "target": {"on": True, "dir": "<=", "value": 4, "mode": "per_case"}},
    {"id": "kpi-percase-off", "metric": "duration", "viz": "kpi",
     "agg": "avg",
     "target": {"on": False, "dir": "<=", "value": 4, "mode": "per_case"}},
]

_PARITY_DASHBOARD_FILTERS = [
    [],
    [{"field": "attr:case:country", "op": "is", "value": "AUS"}],
    [{"field": "contains", "op": "not", "value": "B"}],
    # The date-range filter the new picker produces — parity across the
    # whole widget set, not just the standalone filter test.
    [{"field": "date", "op": "is", "value": ["2026-01-01", "2026-12-31"]}],
    # Drilling into an activity's bar or row: the cases containing it.
    [{"field": "segment", "op": "is", "value": ["activity", "B"]}],
]

_RUNNER = r"""
import * as E from %(engine)s;
import { readFileSync } from "node:fs";

const inp = JSON.parse(readFileSync(process.argv[2], "utf8"));
const t = E.decodePayload(inp.payload);
const catalog = Object.fromEntries(inp.catalog.map((m) => [m.id, m]));

const out = [];
for (const df of inp.dashboardFilters) {
  for (const spec of inp.specs) {
    let r;
    try {
      r = E.computeWidget(spec, t, catalog, df);
    } catch (e) {
      r = { error: String(e && e.message || e) };
    }
    out.push(r);
  }
}
out.push({ scorecard: E.scorecard(inp.specs, t, catalog, []) });
process.stdout.write(JSON.stringify(out));
"""


def _run_js(payload, specs, dashboard_filters, catalog, tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not available; cannot check JS engine parity")

    inp = tmp_path / "input.json"
    inp.write_text(json.dumps({
        "payload": payload, "specs": specs,
        "dashboardFilters": dashboard_filters, "catalog": catalog,
    }), encoding="utf8")

    runner = tmp_path / "runner.mjs"
    runner.write_text(
        _RUNNER % {"engine": json.dumps(ENGINE_JS.resolve().as_uri())},
        encoding="utf8")

    proc = subprocess.run(
        [node, str(runner), str(inp)],
        capture_output=True, text=True, encoding="utf8", timeout=120,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"node exited {proc.returncode}\nstderr:\n{proc.stderr}")
    return json.loads(proc.stdout)


class TestJsParity:
    """The JS engine must return what the Python engine returns.

    Two implementations of one set of semantics will drift unless
    something holds them together; this is that something. It compares
    the full widget structure — values, states, labels, counts and the
    formatted text — across every metric, every visualisation, targets in
    both modes, and stacked filters.
    """

    @pytest.fixture(scope="class")
    def js_results(self, tmp_path_factory):
        t = build_fact_table(_log(), log_name="t")
        return _run_js(
            t.to_payload(), _PARITY_SPECS, _PARITY_DASHBOARD_FILTERS,
            catalog_json(interval_log=t.interval_log),
            tmp_path_factory.mktemp("parity"),
        )

    @pytest.fixture(scope="class")
    def py_results(self):
        t = build_fact_table(_log(), log_name="t")
        out = []
        for df in _PARITY_DASHBOARD_FILTERS:
            for spec in _PARITY_SPECS:
                out.append(compute_widget(spec, t, dashboard_filters=df))
        return out

    def test_runner_produced_a_result_per_spec(self, js_results):
        expected = len(_PARITY_SPECS) * len(_PARITY_DASHBOARD_FILTERS)
        assert len(js_results) == expected + 1  # + the scorecard entry

    @pytest.mark.parametrize("i", range(
        len(_PARITY_SPECS) * len(_PARITY_DASHBOARD_FILTERS)))
    def test_widget_matches(self, i, py_results, js_results):
        py, js = py_results[i], js_results[i]
        assert "error" not in js, f"JS raised: {js.get('error')}"

        label = f"{py['id']} (filter set {i // len(_PARITY_SPECS)})"
        for key in ("id", "viz", "unit", "valueUnit", "resultType",
                    "nCases", "agg", "state", "text", "sub", "rows", "cols",
                    "axis"):
            if key in py or key in js:
                assert js.get(key) == py.get(key), f"{label}: {key}"

        if py.get("value") is None:
            assert js.get("value") is None, f"{label}: value"
        else:
            assert js["value"] == pytest.approx(py["value"]), \
                f"{label}: value"

        if "distribution" in py:
            for k, v in py["distribution"].items():
                assert js["distribution"][k] == pytest.approx(v), \
                    f"{label}: distribution[{k}]"

        for k in ("series", "cells"):
            if k not in py:
                continue
            assert json.dumps(_norm(js[k])) == json.dumps(_norm(py[k])), \
                f"{label}: {k}"

        # Distribution shapes travel as their own sub-objects (bins /
        # five-number summary + whiskers + outliers) and must match too.
        for k in ("hist", "box"):
            if k in py or k in js:
                assert json.dumps(_norm(js.get(k))) == \
                    json.dumps(_norm(py.get(k))), f"{label}: {k}"

    def test_scorecard_matches(self, js_results):
        t = build_fact_table(_log(), log_name="t")
        py = scorecard(_PARITY_SPECS, t)
        js = js_results[-1]["scorecard"]
        assert json.dumps(_norm(js)) == json.dumps(_norm(py))


_INTERVAL_PARITY_SPECS = [
    {"id": "svc-a", "metric": "actService", "agg": "avg", "viz": "kpi",
     "params": {"activity": "A"}},
    {"id": "svc-b", "metric": "actService", "agg": "avg", "viz": "kpi",
     "params": {"activity": "B"}},
    {"id": "wait-b", "metric": "actWaiting", "agg": "avg", "viz": "kpi",
     "params": {"activity": "B"}},
    {"id": "svc-axis", "metric": "actService", "agg": "avg", "viz": "bar",
     "params": {}, "segment": {"rows": "activity"}},
    {"id": "wait-grid", "metric": "actWaiting", "agg": "avg", "viz": "table",
     "params": {},
     "segment": {"rows": "activity", "cols": "attr:case:country"}},
    {"id": "duration", "metric": "duration", "agg": "avg", "viz": "kpi"},
]


class TestJsParityOnAnIntervalLog:
    """Service time, waiting time and case duration in both engines, on a
    log whose events start before their case's first completion, as the
    first event of nearly every case of a real interval log does."""

    @pytest.fixture(scope="class")
    def tbl(self):
        return build_fact_table(_interval_log(), log_name="t")

    @pytest.fixture(scope="class")
    def js_results(self, tbl, tmp_path_factory):
        return _run_js(
            tbl.to_payload(), _INTERVAL_PARITY_SPECS, [[]],
            catalog_json(interval_log=tbl.interval_log),
            tmp_path_factory.mktemp("interval_parity"),
        )

    def test_first_event_service_time_in_js(self, js_results):
        assert js_results[0]["value"] == pytest.approx(2.0)   # (1 + 3) / 2
        assert js_results[1]["value"] == pytest.approx(1.75)  # (2 + 1.5) / 2
        assert js_results[2]["value"] == pytest.approx(1.0)   # (2 + 0) / 2

    def test_case_duration_in_js(self, js_results):
        assert js_results[5]["id"] == "duration"
        assert js_results[5]["value"] == pytest.approx(4.5)   # (5 + 4) / 2

    @pytest.mark.parametrize("i", range(len(_INTERVAL_PARITY_SPECS)))
    def test_widget_matches(self, i, tbl, js_results):
        py = compute_widget(_INTERVAL_PARITY_SPECS[i], tbl)
        js = js_results[i]
        assert "error" not in js, f"JS raised: {js.get('error')}"
        for key in ("unit", "state", "text", "rows", "cols", "axis"):
            assert js.get(key) == py.get(key), f"{py['id']}: {key}"
        if py.get("value") is None:
            assert js.get("value") is None
        else:
            assert js["value"] == pytest.approx(py["value"])
        for k in ("series", "cells"):
            if k in py:
                assert json.dumps(_norm(js[k])) == json.dumps(_norm(py[k])), \
                    f"{py['id']}: {k}"


_UNBOUND_RUNNER = r"""
import * as E from %(engine)s;
import { readFileSync } from "node:fs";

const inp = JSON.parse(readFileSync(process.argv[2], "utf8"));
const t = E.decodePayload(inp.payload);
process.stdout.write(JSON.stringify(inp.specs.map((s) => E.unboundRefs(s, t))));
"""


class TestSaveLoadDefinition:
    """Save/Load a dashboard *definition* (its widgets and filters) as
    portable JSON, and report which widgets cannot bind when a definition
    is loaded against a log that lacks the activities or attributes it
    names. ``unboundRefs`` is the binding check that drives that report.
    """

    # Every place a spec can name an activity or attribute the log lacks.
    _SPECS = [
        # 0 no references at all
        {"metric": "duration", "params": {}},
        # 1 a metric activity the log lacks
        {"metric": "actFreq", "params": {"activity": "Z"}},
        # 2 a metric activity the log has
        {"metric": "actFreq", "params": {"activity": "A"}},
        # 3 an edge endpoint the log lacks
        {"metric": "timeBetween", "params": {"from": "A", "to": "Z"}},
        # 4 a segment axis on a missing attribute
        {"metric": "duration", "params": {}, "segment": {"rows": "attr:region"}},
        # 5 a segment axis that binds
        {"metric": "duration", "params": {},
         "segment": {"rows": "attr:case:country"}},
        # 6 a custom formula naming a missing activity and attribute
        {"metric": "custom",
         "params": {"formula": 'count("Z") + attr("region")'}},
        # 7 a widget filter on a missing activity
        {"metric": "duration", "params": {},
         "filter": [{"field": "contains", "value": "Z"}]},
        # 8 a widget filter on a missing attribute
        {"metric": "duration", "params": {},
         "filter": [{"field": "attr:region", "value": "x"}]},
        # 9 a drill-down (segment) filter on a missing attribute
        {"metric": "duration", "params": {},
         "filter": [{"field": "segment", "value": ["attr:region", "x"]}]},
    ]

    _EXPECT = [
        {"activities": [], "attributes": []},
        {"activities": ["Z"], "attributes": []},
        {"activities": [], "attributes": []},
        {"activities": ["Z"], "attributes": []},
        {"activities": [], "attributes": ["region"]},
        {"activities": [], "attributes": []},
        {"activities": ["Z"], "attributes": ["region"]},
        {"activities": ["Z"], "attributes": []},
        {"activities": [], "attributes": ["region"]},
        {"activities": [], "attributes": ["region"]},
    ]

    def test_unbound_refs_finds_every_missing_name(self, tmp_path):
        node = shutil.which("node")
        if node is None:
            pytest.skip("node is not available")
        t = build_fact_table(_log(), log_name="t")
        inp = tmp_path / "input.json"
        inp.write_text(json.dumps(
            {"payload": t.to_payload(), "specs": self._SPECS}),
            encoding="utf8")
        runner = tmp_path / "runner.mjs"
        runner.write_text(
            _UNBOUND_RUNNER % {"engine": json.dumps(ENGINE_JS.resolve().as_uri())},
            encoding="utf8")
        proc = subprocess.run([node, str(runner), str(inp)],
                              capture_output=True, text=True,
                              encoding="utf8", timeout=120)
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == self._EXPECT

    def test_save_and_load_controls_exist(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        # The toolbar offers both, and only when the dashboard is editable.
        assert "⬇ Save" in ui and "⬆ Load" in ui
        assert "downloadDefinition()" in ui
        assert "_pickDefinition()" in ui
        assert "loadDefinition(file)" in ui

    def test_saved_definition_shape(self):
        """The saved file is the recipe, not the data — a marker, a name,
        the origin log, the specs and the filters."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        body = ui.split("downloadDefinition()", 1)[1].split("_pickDefinition", 1)[0]
        for key in ("pm4pyUcmDashboard", "name:", "log:", "specs:", "filters:"):
            assert key in body, key
        assert ".dashboard.json" in body

    def test_load_rejects_a_foreign_file(self):
        """A file without the marker is refused, not applied."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        body = ui.split("_applyDefinition(def)", 1)[1]
        assert "pm4pyUcmDashboard == null" in body
        assert "Not a PM4Py-UCM dashboard file" in body

    def test_a_definition_belongs_to_the_data_it_was_made_on(self):
        """#353: the host's mark of protected data goes into the saved
        file only when there is one, and Load compares it before it
        changes anything (a refusal leaves the dashboard as it was)."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        save = ui.split("downloadDefinition()", 1)[1].split(
            "_pickDefinition", 1)[0]
        assert "this.opts.definitionScope" in save and "dataScope" in save
        body = ui.split("_applyDefinition(def)", 1)[1].split(
            "_reportLoad(total", 1)[0]
        check = body.index("scope !== fromScope")
        assert check < body.index("this.specs = specs")
        assert check < body.index("this._save()")
        assert "_refuseDefinition(scope, fromScope)" in body
        t = build_fact_table(_log(), log_name="t")
        cfg = json.loads(re.search(
            r'id="pm-data"[^>]*>(.*?)</script>',
            dashboard_html(t, definition_scope="v1:abc"), re.S).group(1))
        assert cfg["definitionScope"] == "v1:abc"
        cfg = json.loads(re.search(
            r'id="pm-data"[^>]*>(.*?)</script>', dashboard_html(t),
            re.S).group(1))
        assert cfg["definitionScope"] == ""

    def test_load_report_uses_unbound_refs(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "E.unboundRefs(" in ui


_DATESPAN_RUNNER = r"""
import * as E from %(engine)s;
import { readFileSync } from "node:fs";
const inp = JSON.parse(readFileSync(process.argv[2], "utf8"));
const t = E.decodePayload(inp.payload);
process.stdout.write(JSON.stringify(E.dateSpan(t)));
"""


class TestDistributionShapes:
    """The histogram and box-plot statistics behind the ``hist`` / ``box``
    visualisations. Small hand-computable inputs, so a failure names the
    broken rule rather than a shifted number."""

    def test_histogram_per_value_for_small_integers(self):
        h = _histogram(np.array([1.0, 1.0, 1.0, 2.0, 3.0, 3.0]))
        assert h["integer"] is True
        assert h["min"] == 1 and h["max"] == 3 and h["n"] == 6
        assert [(b["lo"], b["hi"], b["count"]) for b in h["bins"]] == \
            [(1, 1, 3), (2, 2, 1), (3, 3, 2)]

    def test_histogram_equal_width_for_continuous(self):
        h = _histogram(np.array([0.0, 2.5, 5.0, 10.0]))
        assert h["integer"] is False
        assert len(h["bins"]) == 20        # HIST_BINS equal-width bins
        assert h["bins"][0]["lo"] == 0.0 and h["bins"][-1]["hi"] == 10.0
        assert sum(b["count"] for b in h["bins"]) == 4
        # binw = 0.5: 0 -> bin 0, 2.5 -> bin 5, 5.0 -> bin 10, 10.0 -> clamp 19
        assert h["bins"][0]["count"] == 1
        assert h["bins"][5]["count"] == 1
        assert h["bins"][10]["count"] == 1
        assert h["bins"][19]["count"] == 1

    def test_histogram_single_value_is_one_bin(self):
        h = _histogram(np.array([5.0, 5.0, 5.0]))
        assert h["bins"] == [{"lo": 5.0, "hi": 5.0, "count": 3}]

    def test_histogram_empty(self):
        h = _histogram(np.array([np.nan, np.nan]))
        assert h == {"bins": [], "min": None, "max": None, "n": 0,
                     "integer": False}

    def test_box_stats_five_number_summary_and_whiskers(self):
        b = _box_stats(np.array([1.0, 2.0, 3.0, 4.0, 5.0]))
        assert (b["min"], b["q1"], b["median"], b["q3"], b["max"]) == \
            (1.0, 2.0, 3.0, 4.0, 5.0)
        assert b["whiskerLo"] == 1.0 and b["whiskerHi"] == 5.0
        assert b["outliers"] == [] and b["nOutliers"] == 0

    def test_box_stats_flags_tukey_outliers(self):
        b = _box_stats(np.array([1.0, 2.0, 3.0, 4.0, 5.0, 20.0]))
        assert b["q1"] == pytest.approx(2.25)
        assert b["median"] == pytest.approx(3.5)
        assert b["q3"] == pytest.approx(4.75)
        # 1.5*IQR fence at 8.5 -> 20 is an outlier; whisker stops at 5.
        assert b["whiskerHi"] == 5.0
        assert b["outliers"] == [20.0] and b["nOutliers"] == 1

    def test_box_stats_empty(self):
        b = _box_stats(np.array([np.nan]))
        assert b["n"] == 0 and b["median"] is None and b["outliers"] == []


class TestDateAndDistributionUI:
    """The date-range filter picker and the hist/box composer controls
    exist and wire to the engine the way the engine expects."""

    def test_date_span_matches_python(self, tmp_path):
        node = shutil.which("node")
        if node is None:
            pytest.skip("node is not available")
        t = build_fact_table(_log(), log_name="t")
        inp = tmp_path / "input.json"
        inp.write_text(json.dumps({"payload": t.to_payload()}), encoding="utf8")
        runner = tmp_path / "runner.mjs"
        runner.write_text(
            _DATESPAN_RUNNER % {"engine": json.dumps(ENGINE_JS.resolve().as_uri())},
            encoding="utf8")
        proc = subprocess.run([node, str(runner), str(inp)],
                              capture_output=True, text=True,
                              encoding="utf8", timeout=120)
        assert proc.returncode == 0, proc.stderr
        # Every case in the fixture starts 2026-01-05 (a Monday).
        assert json.loads(proc.stdout) == ["2026-01-05", "2026-01-05"]

    def test_filter_picker_offers_a_date_range(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert 'const DATE_AXIS = "__date"' in ui
        assert "Date range" in ui
        assert 'field: "date"' in ui        # the filter it produces
        assert "E.dateSpan(this.table)" in ui

    def test_composer_offers_histogram_and_box(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "Histogram" in ui and "Box plot" in ui
        assert "_histSvg(" in ui and "_boxSvg(" in ui
        # The composer's live preview draws the real distribution, not just
        # the aggregate — else a hist/box looks identical to a KPI there.
        assert "pm-preview__chart" in ui
        # hist/box are suppressed for series metrics (they are time series).
        assert "E.SERIES_METRICS.includes(metricSel.value)" in ui

    def test_line_gauge_and_pie_widgets(self):
        """Three shapes over data the engine already computes — a line and
        a donut over a segmented `series`, a gauge over a KPI's value and
        target. No new computation, so no engine/parity change."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        for fn in ("_lineBody(", "_lineSvg(", "_gaugeBody(", "_gaugeSvg(",
                   "_pieBody(", "_pieSvg(", "_pieSlices("):
            assert fn in ui, fn
        # They are offered only where they say something true.
        assert 'avail = ["bar", "line"]' in ui           # series metric
        assert 'if (spec.target.on) avail.splice(1, 0, "gauge")' in ui
        assert "E.TIME_AXES.includes(axis)" in ui        # line: ordered axis only
        assert 'aggSel.value === "sum"' in ui            # pie: parts of a whole
        # A donut folds its tail rather than shaving slivers.
        assert "PIE_CAP" in ui
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        assert ".pm-line__path" in css and ".pm-gauge__value" in css \
            and ".pm-pie__slice" in css
        # New chart cards are sized like the other charts, not KPI tiles.
        assert ".pm-w--pie" in css and ".pm-w--gauge" in css

    def test_composer_uses_a_viz_thumbnail_picker(self):
        """The Chart row is clickable thumbnail tiles (each a glyph of the
        visualisation), not a plain dropdown."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "_chartPicker(" in ui and "_vizIcon(" in ui
        assert "chartPick.value" in ui and "chartPick.select(" in ui
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        assert ".pm-vizpick__tile" in css

    def test_svg_helper_uses_the_svg_namespace(self):
        """SVG marks built with `document.createElement` draw nothing —
        they must use the SVG namespace."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "createElementNS" in ui

    def test_hist_box_cards_are_chart_sized_not_kpi_sized(self):
        """A KPI-sized (1×1) tile clips the chart and its axis labels;
        hist/box must span like the other charts and the card chart must
        fill the leftover height rather than overflow."""
        css = (ASSETS / "dash-styles.css").read_text(encoding="utf8")
        # The rule that sizes charts names hist/box alongside bar/table.
        span = re.search(r"([^}]*)\{\s*grid-column: span 2; grid-row: span 2;",
                         css)
        assert span and ".pm-w--hist" in span.group(1) \
            and ".pm-w--box" in span.group(1), \
            "hist/box are not sized as 2×2 charts"
        # The card chart fills the body and scales, so it cannot overflow.
        assert ".pm-w__chart" in css
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert 'class: "pm-w__chart" }, this._histSvg' in ui
        assert 'class: "pm-w__chart" }, this._boxSvg' in ui


class TestActivityAxis:
    """The Activity axis varies an activity-level metric's own parameter
    over every activity, instead of partitioning the cases
    (docs/dashboards.md §5). Values are hand-computed from ``_log``."""

    def test_one_value_per_activity(self, table):
        w = compute_widget({"metric": "actSojourn", "agg": "avg",
                            "viz": "bar", "segment": {"rows": "activity"}},
                           table)
        assert w["axis"] == "activity"
        got = {p["label"]: (p["value"], p["nCases"]) for p in w["series"]}
        # A: only c3's second A has a previous event (1 day after B).
        assert got["A"] == (pytest.approx(1.0), 1)
        # B: 1 d (c0), 2 d (c1), 1 d (c3) — c2 skips B and is missing.
        assert got["B"] == (pytest.approx(4 / 3), 3)
        # C: 2, 4, 4 and 6 days.
        assert got["C"] == (pytest.approx(4.0), 4)

    def test_there_is_no_overall_value(self, table):
        """The activities do not share one number to headline."""
        w = compute_widget({"metric": "actSojourn", "viz": "bar",
                            "segment": {"rows": "activity"}}, table)
        assert w["value"] is None and w["text"] == "—"

    def test_the_spec_activity_is_ignored(self, table):
        base = {"metric": "actFreq", "agg": "sum", "viz": "bar",
                "segment": {"rows": "activity"}}
        a = compute_widget({**base, "params": {"activity": "B"}}, table)
        b = compute_widget({**base, "params": {}}, table)
        assert a["series"] == b["series"]
        assert [p["value"] for p in a["series"]] == [5.0, 3.0, 4.0]

    def test_heatmap_with_a_case_axis(self, table):
        w = compute_widget(
            {"metric": "actPresence", "viz": "table",
             "segment": {"rows": "activity", "cols": "attr:case:country"}},
            table)
        assert w["rows"] == ["A", "B", "C"] and w["cols"] == ["AUS", "NZL"]
        # B is skipped by c2, one of the two AUS cases.
        assert [[c["value"] for c in r] for r in w["cells"]] == [
            [100.0, 100.0], [50.0, 100.0], [100.0, 100.0]]

    def test_activities_can_be_the_columns(self, table):
        rows = compute_widget(
            {"metric": "actPresence", "viz": "table",
             "segment": {"rows": "activity", "cols": "attr:case:country"}},
            table)
        cols = compute_widget(
            {"metric": "actPresence", "viz": "table",
             "segment": {"rows": "attr:case:country", "cols": "activity"}},
            table)
        assert cols["rows"] == rows["cols"] and cols["cols"] == rows["rows"]
        assert cols["cells"] == [list(c) for c in zip(*rows["cells"])]

    def test_an_absent_time_is_omitted_not_zero(self, table):
        """Filtered to the case that skips B, B has no sojourn at all: no
        bar, rather than a bar at zero."""
        w = compute_widget(
            {"metric": "actSojourn", "viz": "bar",
             "segment": {"rows": "activity"},
             "filter": [{"field": "contains", "op": "not", "value": "B"}]},
            table)
        assert [p["label"] for p in w["series"]] == ["C"]

    def test_needs_a_per_activity_metric(self, table):
        with pytest.raises(ValueError, match="measured per activity"):
            compute_widget({"metric": "duration", "viz": "bar",
                            "segment": {"rows": "activity"}}, table)
        with pytest.raises(ValueError, match="measured per activity"):
            compute_widget({"metric": "edgeTime", "viz": "bar",
                            "params": {"from": "A", "to": "B"},
                            "segment": {"rows": "activity"}}, table)

    def test_cannot_be_both_axes(self, table):
        with pytest.raises(ValueError, match="both"):
            compute_widget({"metric": "actFreq", "viz": "table",
                            "segment": {"rows": "activity",
                                        "cols": "activity"}}, table)

    def test_drilling_into_an_activity_keeps_the_cases_containing_it(
            self, table):
        m = apply_filters(table, [{"field": "segment", "op": "is",
                                   "value": ["activity", "B"]}])
        assert m.tolist() == [True, True, False, True]
        m = apply_filters(table, [{"field": "segment", "op": "not",
                                   "value": ["activity", "B"]}])
        assert m.tolist() == [False, False, True, False]

    def test_composer_offers_it_only_for_per_activity_metrics(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert 'h("option", { value: E.ACTIVITY_AXIS }' in ui
        body = ui.split("const syncViz = () => {", 1)[1].split(
            "spec.segment = {", 1)[0]
        assert "o.disabled = !perActivity" in body
        # ...and it is not in the generic axis list, which the filter
        # picker enumerates: activities are filtered with "contains".
        from pm4py_ucm.algo.dashboards import segment_axes
        t = build_fact_table(_log(), log_name="t")
        assert "activity" not in [a["id"] for a in segment_axes(t)]


#: Where a method of the Dashboard class ends in dash-ui.js.
_END_OF_METHOD = chr(10) + "  }" + chr(10)


class TestValueAxis:
    """Bars, lines and histograms carry a value axis, so a chart can be
    read without hovering every point (docs/dashboards.md §6)."""

    _RUNNER = r"""
import { axisTicks } from %(ui)s;
import { readFileSync } from "node:fs";
const cases = JSON.parse(readFileSync(process.argv[2], "utf8"));
process.stdout.write(JSON.stringify(cases.map(([max, unit]) => {
  const a = axisTicks(max, unit);
  return { labels: a.ticks.map((t) => t.label), top: a.top,
           pos: a.ticks.map((t) => t.pos), chars: a.chars };
})));
"""

    # (largest value, unit) -> the labels a reader sees.
    _CASES = [
        ((26, "d"), ["0 d", "10 d", "20 d", "30 d"]),
        # A duration is labelled in the unit that keeps its ticks round.
        ((0.03, "d"), ["0 m", "20 m", "40 m", "60 m"]),
        ((0.3, "d"), ["0 h", "2.5 h", "5 h", "7.5 h"]),
        ((0.0004, "d"), ["0 s", "20 s", "40 s"]),
        ((35.5, "%"), ["0%", "20%", "40%"]),
        # A share that reaches 100% is not given headroom past it.
        ((100, "%"), ["0%", "50%", "100%"]),
        ((700, "n"), ["0", "250", "500", "750"]),
        # Counts come whole: no tick at half a case.
        ((2, "n"), ["0", "1", "2"]),
        ((1, "n"), ["0", "1"]),
        ((78126, "n"), ["0", "50k", "100k"]),
        # Nothing to plot still yields an axis, not a division by zero.
        ((0, "n"), ["0", "1"]),
    ]

    @pytest.fixture(scope="class")
    def ticks(self, tmp_path_factory):
        node = shutil.which("node")
        if node is None:
            pytest.skip("node is not available")
        tmp = tmp_path_factory.mktemp("axis")
        (tmp / "in.json").write_text(
            json.dumps([list(c) for c, _ in self._CASES]), encoding="utf8")
        runner = tmp / "runner.mjs"
        runner.write_text(self._RUNNER % {"ui": json.dumps(
            (ASSETS / "dash-ui.js").resolve().as_uri())}, encoding="utf8")
        proc = subprocess.run(
            [node, str(runner), str(tmp / "in.json")], capture_output=True,
            text=True, encoding="utf8", timeout=120)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    def test_labels_are_round(self, ticks):
        for (case, want), got in zip(self._CASES, ticks):
            assert got["labels"] == want, case

    def test_the_axis_covers_the_data_and_starts_at_zero(self, ticks):
        for (case, _), got in zip(self._CASES, ticks):
            assert got["top"] >= case[0], case
            assert got["pos"][0] == 0 and got["pos"][-1] == 1, case
            assert got["pos"] == sorted(got["pos"]), case
            assert 2 <= len(got["labels"]) <= 5, case
            assert got["chars"] == max(len(x) for x in got["labels"])

    def test_every_chart_with_a_value_scale_draws_one(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")

        def body(name):
            return ui.split(f"  {name} {{", 1)[1].split(_END_OF_METHOD, 1)[0]

        assert "this._svgValueAxis(ax," in body("_lineSvg(pts, w)")
        assert "this._svgValueAxis(ax," in body("_histSvg(hh, unit)")
        bar = body("_barBody(w)")
        assert 'class: "pm-yaxis"' in bar and "pm-gridline" in bar

    def test_bars_are_proportional_from_zero(self):
        """A bar is read against the ticks, so its height is its value over
        the axis top — not an 8% floor plus a stretch to the largest value,
        and not a share of 1 when every value is below 1 (which flattened
        any chart of sub-day durations)."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        bar = ui.split("  _barBody(w) {", 1)[1].split(_END_OF_METHOD, 1)[0]
        assert "(v / ax.top) * 100" in bar
        assert "8 + u * 92" not in bar and "Math.max(1, ...vals)" not in bar


def _fake_clustering(groups):
    """``[(variant_id, expression, [case ids])]`` as a clustering result."""
    from types import SimpleNamespace
    return SimpleNamespace(variants=[
        SimpleNamespace(variant_id=v, partial_order_expression=e,
                        case_ids=list(c)) for v, e, c in groups])


class TestBehaviouralVariantAxis:
    """``build_fact_table(behaviour=…)`` turns a concurrency-aware variant
    clustering into an ordinary case attribute — so it segments and filters
    in both engines with no engine code of its own."""

    _GROUPS = [("v1", "A -> (B || X) -> C", ["c0", "c1"]),
               ("v2", "A -> C", ["c2"])]   # c3 did not replay

    def _table(self, groups=None):
        return build_fact_table(
            _log(), log_name="t",
            behaviour=_fake_clustering(groups or self._GROUPS))

    def test_absent_without_a_clustering(self, table):
        assert table.attribute("behavioural variant") is None

    def test_values_keep_the_clustering_ids_and_order(self):
        a = self._table().attribute("behavioural variant")
        assert a.type == "enumeration" and a.values == ["v1", "v2"]
        assert a.descriptions == {"v1": "A -> (B || X) -> C",
                                  "v2": "A -> C"}

    def test_it_is_a_segment_axis(self):
        t = self._table()
        assert "attr:behavioural variant" in [
            x["id"] for x in segment_axes(t)]
        codes, labels = segment_keys(t, "attr:behavioural variant")
        assert labels == ["v1", "v2"]
        # c3 fits no variant: missing, not a bucket of its own.
        assert codes.tolist() == [0, 0, 1, -1]

    def test_an_unfit_case_leaves_every_denominator(self):
        w = compute_widget(
            {"metric": "duration", "agg": "avg", "viz": "bar",
             "segment": {"rows": "attr:behavioural variant"}}, self._table())
        assert [(p["label"], p["value"], p["nCases"])
                for p in w["series"]] == [("v1", 4.5, 2), ("v2", 4.0, 1)]

    def test_it_filters_like_any_enumeration(self):
        m = apply_filters(self._table(), [
            {"field": "attr:behavioural variant", "op": "in",
             "value": ["v2"]}])
        assert m.tolist() == [False, False, True, False]

    def test_case_ids_are_matched_as_text(self):
        """A clustering normalises case ids to ``str``; the log may hold
        integers."""
        df = _log()
        df["case:concept:name"] = df["case:concept:name"].str[1:].astype(int)
        t = build_fact_table(df, log_name="t", behaviour=_fake_clustering(
            [("v1", "x", ["0", "1"]), ("v2", "y", ["2"])]))
        codes, _ = segment_keys(t, "attr:behavioural variant")
        assert codes.tolist() == [0, 0, 1, -1]

    def test_only_variants_present_in_the_table_are_listed(self):
        """A sampled table may hold no case of a rare variant."""
        a = self._table(self._GROUPS + [("v3", "z", ["elsewhere"])]) \
            .attribute("behavioural variant")
        assert a.values == ["v1", "v2"]

    def test_descriptions_travel_in_the_payload(self):
        attrs = self._table().to_payload()["attributes"]
        bv = next(a for a in attrs if a["name"] == "behavioural variant")
        assert bv["descriptions"]["v2"] == "A -> C"
        # ...and only there: an ordinary attribute carries none.
        assert all("descriptions" not in a for a in attrs if a is not bv)

    def test_a_real_attribute_of_that_name_wins(self):
        df = _log()
        df["case:behavioural variant"] = df["case:country"]
        t = build_fact_table(df, log_name="t",
                             behaviour=_fake_clustering(self._GROUPS))
        assert [a.label for a in t.attributes].count(
            "behavioural variant") == 1
        assert "behaviour" not in t.buffers

    def test_tooltips_show_the_expression(self):
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "_segNote(axis, label)" in ui
        assert ui.count("this._segNote(") >= 4  # bar, pie, row and column


def _norm(obj):
    """Canonicalise for comparison: round away the last bits of IEEE
    noise, and coerce every number to float.

    JSON does not distinguish 7 from 7.0 but Python and JS disagree about
    which one to emit, so comparing the serialised forms without this
    would fail on a difference that does not exist.
    """
    if isinstance(obj, dict):
        return {k: _norm(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_norm(v) for v in obj]
    if isinstance(obj, bool):  # bool is an int subclass — keep it a bool
        return obj
    if isinstance(obj, (np.floating, np.integer)):
        return _norm(obj.item())
    if isinstance(obj, (int, float)):
        return round(float(obj), 9)
    return obj


# ---------------------------------------------------------------------------
# Hand-over of work: per-case columns, metrics, the suggestion, the pin target
# (docs/handover_dashboard.md)
# ---------------------------------------------------------------------------

class TestHandoverColumns:
    """The fact table built with a mined hand-over network carries five
    per-case columns, read by the ``handover*`` metrics in both engines;
    a case the network did not count is missing, not zero."""

    @staticmethod
    def _log():
        rows = []
        stamp = pd.Timestamp("2024-01-01", tz="UTC")
        # c1: Ann → Bob → Bob (1 hand-off, 1 kept, 2 performers, delay 2 h)
        # c2: Ann → Ann → Ann (0 hand-offs, 2 kept, 1 performer)
        # c3: Ann → Cy (1 hand-off, delay 5 h); not fitting: B missing
        # c4: Ann → Cy → Cy (1 hand-off, delay 6 h, slowest pair Ann → Cy)
        for cid, events in {
            "c1": [("A", "Ann", 0), ("B", "Bob", 2), ("C", "Bob", 3)],
            "c2": [("A", "Ann", 0), ("B", "Ann", 1), ("C", "Ann", 2)],
            "c3": [("A", "Ann", 0), ("C", "Cy", 5)],
            "c4": [("A", "Ann", 0), ("B", "Cy", 6), ("C", "Cy", 7)],
        }.items():
            for act, perf, hour in events:
                rows.append({"case:concept:name": cid, "concept:name": act,
                             "org:resource": perf,
                             "time:timestamp": stamp + pd.Timedelta(hours=hour)})
        return pd.DataFrame(rows)

    @staticmethod
    def _tree():
        from pm4py_ucm.algo.handover import discover_handover  # noqa: F401

        class T:
            def __init__(self, operator=None, label=None, children=None):
                self.operator, self.label = operator, label
                self.children = children or []
        return T("->", children=[T(label="A"), T(label="B"), T(label="C")])

    def _table(self, repair=False):
        from pm4py_ucm.algo.handover import discover_handover
        log = self._log()
        net = discover_handover(log, "org:resource", tree=self._tree(),
                                repair=repair)
        return build_fact_table(log, handover=net), net

    def test_columns_and_metrics_by_hand(self):
        t, net = self._table()
        assert t.handover and {"ho_n", "ho_kept", "ho_perf", "ho_maxd",
                               "ho_sumd"} <= set(t.buffers)
        assert net.case_stats["c1"].handovers == 1
        assert net.case_stats["c1"].kept == 1
        assert net.case_stats["c1"].performers == 2
        assert net.case_stats["c1"].max_delay == 2 * 3600
        assert "c3" not in net.case_stats          # not counted (repair off)
        by = {cid: i for i, cid in enumerate(t.case_ids)}
        v = per_case_values(t, "handovers")
        assert (v[by["c1"]], v[by["c2"]]) == (1, 0) and math.isnan(v[by["c3"]])
        assert list(per_case_values(t, "handoverKept")[[by["c1"], by["c2"]]]) == [1, 2]
        assert list(per_case_values(t, "handoverPerformers")[[by["c1"], by["c2"]]]) == [2, 1]
        assert list(per_case_values(t, "handoverSingle")[[by["c1"], by["c2"]]]) == [0, 1]
        d = per_case_values(t, "handoverMaxDelay")
        assert d[by["c1"]] == pytest.approx(2 / 24) and math.isnan(d[by["c2"]])
        assert per_case_values(t, "handoverTotalDelay")[by["c1"]] == pytest.approx(2 / 24)
        # Aggregated as a widget: the missing case leaves the denominator.
        w = compute_widget({"id": "h", "metric": "handoverSingle",
                            "viz": "kpi"}, t)
        assert w["value"] == pytest.approx(100 / 3) and w["nCases"] == 4
        assert t.to_payload()["log"]["handover"] is True
        # The slowest hand-over of each case, as a case attribute: c1's is
        # Ann → Bob; c2 has no hand-off and c3 was not counted, so neither
        # has a value and both leave the denominator.
        assert net.case_stats["c1"].slowest_pair == ("Ann", "Bob")
        attr = t.attribute("slowest hand-over")
        assert attr is not None and attr.values == ["Ann → Bob", "Ann → Cy"]
        assert "median delay" in attr.descriptions["Ann → Bob"]
        codes, labels = segment_keys(t, "attr:slowest hand-over")
        assert labels == ["Ann → Bob", "Ann → Cy"]
        assert codes[by["c1"]] == 0 and codes[by["c4"]] == 1
        assert codes[by["c2"]] < 0 and codes[by["c3"]] < 0
        w = compute_widget({"id": "s", "metric": "handoverMaxDelay",
                            "viz": "bar", "agg": "avg",
                            "segment": {"rows": "attr:slowest hand-over"}}, t)
        assert [(s["label"], s["value"]) for s in w["series"]] == [
            ("Ann → Bob", pytest.approx(2 / 24)), ("Ann → Cy", pytest.approx(6 / 24))]

    def test_without_a_network_the_metrics_are_missing_and_unavailable(self):
        t = build_fact_table(self._log())
        assert not t.handover and "ho_n" not in t.buffers
        assert all(math.isnan(x) for x in per_case_values(t, "handovers"))
        cat = {m["id"]: m for m in catalog_json(interval_log=False)}
        assert cat["handovers"]["needsHandover"] and not cat["handovers"]["available"]
        assert "Hand-over of work" in cat["handovers"]["unavailableReason"]
        cat = {m["id"]: m for m in catalog_json(interval_log=False, handover=True)}
        assert cat["handovers"]["available"]
        assert cat["duration"]["needsHandover"] is False

    def test_js_parity_on_the_handover_metrics(self, tmp_path):
        t, _ = self._table()
        specs = [{"id": f"h{i}", "metric": m, "viz": "kpi", "agg": agg}
                 for i, (m, agg) in enumerate([
                     ("handovers", "avg"), ("handoverKept", "sum"),
                     ("handoverPerformers", "max"), ("handoverSingle", "share"),
                     ("handoverMaxDelay", "avg"), ("handoverTotalDelay", "p90")])]
        js = _run_js(t.to_payload(), specs, [[]],
                     catalog_json(interval_log=False, handover=True), tmp_path)
        for spec, out in zip(specs, js):
            assert "error" not in out, out.get("error")
            py = compute_widget(spec, t)
            assert out["value"] == pytest.approx(py["value"]), spec["metric"]
            assert out["nCases"] == py["nCases"]

    def test_suggested_only_with_a_network_and_opens_on_it(self):
        from pm4py_ucm.algo.dashboards import suggest_dashboards
        keys = [d["key"] for d in suggest_dashboards(build_fact_table(self._log()))]
        assert "handover" not in keys
        t, _ = self._table()
        dash = {d["key"]: d for d in suggest_dashboards(t)}
        assert "handover" in dash
        specs = dash["handover"]["specs"]
        assert specs[0]["viz"] == "handover"
        assert [s["metric"] for s in specs[1:4]] == [
            "handovers", "handoverSingle", "handoverPerformers"]
        assert all(s.get("why") for s in specs)
        assert "counted along the model" in dash["handover"]["why"]
        # The widgets that locate a wait come right after the headline
        # numbers (only ten reach the page): cases by slowest hand-over,
        # then what each slowest hand-over costs.
        titles = [s["title"] for s in specs]
        i = titles.index("Cases by slowest hand-over")
        assert titles[i + 1] == "avg longest delay by slowest hand-over"
        assert specs[i]["segment"]["rows"] == "attr:slowest hand-over"
        if "Hand-offs per case" in titles:
            assert titles.index("Hand-offs per case") > i + 1
        assert "Ann → Bob" in dash["handover"]["why"]

    def test_pin_names_its_dashboard(self):
        """A pin carries ``dashboard`` — an existing one by id, or a new
        one by name — and the island creates and opens it; without one the
        pin lands on the active dashboard as before."""
        ui = (ASSETS / "dash-ui.js").read_text(encoding="utf8")
        assert "const target = pin.dashboard || {};" in ui
        assert "x.id === target.id" in ui and "x.name === target.name" in ui
        assert "this._reg.dashboards.push(d);" in ui


# ---------------------------------------------------------------------------
# Checking targets (#165)
# ---------------------------------------------------------------------------

class TestCheckTargets:
    """``_log()``: durations 3, 6, 4 and 8 days; AUS has 3 and 4, NZL 6
    and 8; the mean is 5.25."""

    _AVG = {"on": True, "dir": "<=", "value": 4, "warn": 6}

    def _kpi(self, wid, target, **more):
        return {"id": wid, "title": wid, "metric": "duration", "viz": "kpi",
                "agg": "avg", "target": target, **more}

    def test_rows_name_their_dashboard_and_the_worst_state_wins(self, table):
        dashboards = [
            {"id": "d1", "name": "Service", "specs": [
                self._kpi("slow", self._AVG),                      # 5.25: risk
                self._kpi("easy", {"on": True, "dir": "<=", "value": 9}),
                {"id": "plain", "metric": "duration", "viz": "kpi"},
            ]},
            {"id": "d2", "specs": [
                self._kpi("strict", {"on": True, "dir": "<=", "value": 2}),
            ]},
        ]
        rows, worst = check_targets(dashboards, table)
        assert [(r["dashboard"], r["dashboard_id"], r["id"], r["state"])
                for r in rows] == [
            ("Service", "d1", "slow", "risk"), ("Service", "d1", "easy", "met"),
            ("d2", "d2", "strict", "missed")]
        assert worst == "missed"
        assert rows[0]["goal"] == "≤ 4 d" and rows[0]["actual"] == "5.3 d"
        assert rows[0]["value"] == pytest.approx(5.25)

    def test_a_segmented_widget_counts_as_its_worst_segment(self, table):
        """Over all cases the mean (5.25) is only at risk; NZL alone (7) is
        missed, and that is what the check reports."""
        spec = {"id": "w", "title": "by country", "metric": "duration",
                "viz": "bar", "agg": "avg",
                "segment": {"rows": "attr:case:country"}, "target": self._AVG}
        rows, worst = check_targets([{"id": "d", "specs": [spec]}], table)
        assert [r["state"] for r in rows] == ["missed"] and worst == "missed"

    def test_a_per_case_target_is_scored_on_the_share_of_cases(self, table):
        """Two of four cases are within 4 days: 50%."""
        def target(share):
            return {"on": True, "dir": "<=", "value": 4, "mode": "per_case",
                    "shareGoal": share, "warn": 6}
        rows, worst = check_targets(
            [{"id": "d", "specs": [self._kpi("a", target(90))]}], table)
        assert rows[0]["goal"] == "≥ 90% of cases"
        assert rows[0]["actual"] == "50.0%" and worst == "missed"
        _, worst = check_targets(
            [{"id": "d", "specs": [self._kpi("a", target(50))]}], table)
        assert worst == "met"

    def test_a_dashboards_own_filters_apply_to_its_widgets(self, table):
        aus = [{"field": "attr:case:country", "op": "is", "value": "AUS"}]
        rows, worst = check_targets(
            [{"id": "d", "filters": aus,
              "specs": [self._kpi("slow", self._AVG)]}], table)
        assert rows[0]["nCases"] == 2 and rows[0]["actual"] == "3.5 d"
        assert worst == "met"

    def test_a_plain_list_of_widgets_is_one_dashboard(self, table):
        rows, worst = check_targets([self._kpi("slow", self._AVG)], table)
        assert [(r["dashboard"], r["id"]) for r in rows] == [("", "slow")]
        assert worst == "risk"

    def test_nothing_to_check(self, table):
        off = dict(self._AVG, on=False)
        assert check_targets([], table) == ([], None)
        assert check_targets([{"id": "d", "specs": [self._kpi("a", off)]}],
                             table) == ([], None)
        assert targets_report([]) == "No target is switched on."

    @pytest.mark.parametrize("worst, breach, warn", [
        ("missed", 1, 1), ("risk", 0, 1), ("met", 0, 0), (None, 0, 0)])
    def test_exit_codes(self, worst, breach, warn):
        assert targets_exit_code(worst) == breach
        assert targets_exit_code(worst, "breach") == breach
        assert targets_exit_code(worst, "warn") == warn

    def test_an_unknown_fail_on_is_refused(self):
        with pytest.raises(ValueError, match="fail_on"):
            targets_exit_code("met", "always")

    def test_the_report_is_an_aligned_table(self, table):
        rows, _ = check_targets([{"id": "d1", "name": "Service", "specs": [
            self._kpi("slow", self._AVG),
            self._kpi("strict", {"on": True, "dir": "<=", "value": 2})]}],
            table)
        assert targets_report(rows).splitlines() == [
            "Dashboard  Widget  Goal   Actual  State",
            "---------  ------  -----  ------  -------",
            "Service    slow    ≤ 4 d  5.3 d   AT RISK",
            "Service    strict  ≤ 2 d  5.3 d   MISSED",
        ]


# ---- a case that starts before 1970 or after 2106 (the recheck of 15 Dec. 2026) --

@pytest.mark.parametrize("year", [1899, 1969, 1970, 2100, 2110])
@pytest.mark.parametrize("engine", ["python", "js"])
def test_a_date_filter_finds_a_case_of_any_century(year, engine, tmp_path):
    """A case's start was kept as unsigned 32-bit seconds since 1970: one
    of 1969 was read as 2105, and a filter on its own day left it out, in
    both engines. Such starts are kept as exact numbers instead."""
    day = f"{year}-01-01"
    table = build_fact_table(pd.DataFrame({
        "case:concept:name": ["1"], "concept:name": ["A"],
        "time:timestamp": pd.to_datetime([day], utc=True)}))
    filters = [dict(field="date", op="is", value=[day, day])]
    if engine == "python":
        from pm4py_ucm.algo.dashboards import apply_filters
        assert apply_filters(table, filters).tolist() == [True]
    else:
        spec = dict(id="n", metric="eventCount", agg="avg", viz="kpi")
        result = _run_js(table.to_payload(), [spec], [filters],
                         catalog_json(interval_log=False), tmp_path)[0]
        assert result["value"] == 1, result

