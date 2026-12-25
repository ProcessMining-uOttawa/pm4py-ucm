"""What the figures of hot spots, waits and groups rest on: overlaps, missing
starts, repeated cases, coverage, prices (from an external review of the MCP
server, 2026-12-25, #373)."""
import unittest
from types import SimpleNamespace

import pandas as pd
import pytest

from pm4py_ucm.algo import cohorts, hotspots, waiting

T = pd.Timestamp("2026-01-01", tz="UTC")
ID = "case:concept:name"
END = "time:timestamp"


def pairs(gaps):
    return pd.DataFrame([
        {ID: str(i), "concept:name": name, END: T + pd.Timedelta(hours=end),
         "start_timestamp": T + pd.Timedelta(hours=start)}
        for i, gap in enumerate(gaps)
        for name, start, end in (("A", 0, 1), ("B", 1 + gap, 12))])


def reason(why, name):
    return next(r for r in why.reasons if r.name == name)


class DecisionEvidence(unittest.TestCase):
    def test_overlap_population(self):
        log = pairs([-0.5] * 30 + [10] * 10)
        place = hotspots.find_hotspots(log).rankings["waiting_time"].places[0]
        why = waiting.explain_waiting(log, "A", "B")
        self.assertEqual(why.median_s, place.median)
        self.assertEqual(why.median_s, 0)
        self.assertEqual((why.waits, why.overlaps, why.cases), (40, 30, 40))
        self.assertEqual(reason(why, "capacity").verdict, waiting.UNKNOWN)

    def test_missing_interval_is_not_work(self):
        log = pairs([1] * 40).assign(start_timestamp=pd.NaT)
        why = waiting.explain_waiting(log, "A", "B")
        self.assertIsNone(why.median_s)
        self.assertEqual(why.waits, 0)
        self.assertTrue(hotspots.find_hotspots(log).rankings["waiting_time"].missing)

    def test_completion_only_cannot_identify_a_queue(self):
        # All jobs begin instantly. Service grows, with no queue at all.
        log = pairs([0] * 50).drop(columns="start_timestamp")
        log[END] = [T + pd.Timedelta(minutes=m)
                    for i in range(50) for m in (i, 3 * i + 1)]
        why = waiting.explain_waiting(log, "A", "B")
        self.assertEqual(why.median_s, 50 * 60)
        self.assertEqual(reason(why, "capacity").verdict, waiting.UNKNOWN)
        self.assertEqual(reason(why, "batches").verdict, waiting.UNKNOWN)

    def test_zero_wait_arrivals_do_not_cancel_earlier_waiters(self):
        log = pairs([10, 0, 0])
        log.loc[log[ID] != "0", END] += pd.Timedelta(hours=1)
        log.loc[log[ID] != "0", "start_timestamp"] += pd.Timedelta(hours=1)
        rows, _, _ = waiting._successions(log, "A", "B", ID)
        self.assertEqual(waiting._capacity(rows).figures["median_ahead"], 1)

    def test_repeated_cases_are_not_independent(self):
        log = pairs([1] * 40)
        log[END] += pd.to_timedelta(log[ID].astype(int) * 24, unit="h")
        log["start_timestamp"] += pd.to_timedelta(
            log[ID].astype(int) * 24, unit="h")
        log["org:resource"] = log[ID].astype(int) % 2
        log.loc[(log["org:resource"] == 1) & (log["concept:name"] == "B"),
                "start_timestamp"] += pd.Timedelta(hours=4)
        log[ID] = log["org:resource"].astype(str)
        why = waiting.explain_waiting(log, "A", "B")
        self.assertEqual(reason(why, "performer").verdict, waiting.UNKNOWN)

    def test_coverage_boundary(self):
        full = cohorts.Side(20, 10, 60.0)
        sparse = cohorts.Side(21, 10, 120.0)
        self.assertTrue(cohorts.Gap("", full, full).comparable)
        self.assertFalse(cohorts.Gap("", full, sparse).comparable)

    def test_price_coverage_reaches_the_answer(self):
        pytest.importorskip("mcp")
        from pm4py_ucm.mcp import analysis

        log = pairs([1] * 4)
        log["cost"] = [50, 50, None, None, 30, 30, 30, 30]
        got = analysis.cohorts(
            "p", log, SimpleNamespace(calendar=None, cost_columns=["cost"]),
            {"currency": "CAD", "clock": "wall"}, (["0", "1"], ["2", "3"]),
            ("A", "B"), None, str)
        self.assertEqual(got.overall.a.cost_per_case, 50)
        self.assertEqual(got.overall.a.priced_cases, 1)
        self.assertEqual(got.overall.b.priced_cases, 2)
        self.assertIn("priced_cases", got.reading)

    def test_case_id_collision(self):
        log = pairs([1, 2, 3])
        log[ID] = [1, 1, "1", "1", "2", "2"]
        with self.assertRaisesRegex(ValueError, "case ids"):
            cohorts.compare_cohorts(log, ["1"], ["2"])

    def test_rework_reach_is_not_activity_reach(self):
        log = pairs([1] * 10)
        log = pd.concat([log, log.iloc[[1, 1]]], ignore_index=True)
        place, = hotspots.find_hotspots(log).rankings["repetitions"].places
        self.assertEqual((place.value, place.cases, place.repeating_cases),
                         (2, 10, 1))

    def test_exact_selection_differs_from_stratification(self):
        log = pairs([1] * 60)
        log["case:age"] = log[ID].astype(int) % 12 + 30
        raw = cohorts.case_values(log, "age", grouped=False)
        self.assertEqual((raw.astype(str) == "30").sum(), 5)
        self.assertEqual(cohorts.case_values(log, "age").nunique(), 4)

    def test_waits_of_a_case_that_comes_back_do_not_hide_the_others(self):
        """One more wait in one case leaves the rest judged, on the first
        wait of each."""
        gaps = [1 + i % 7 / 10 + (8 if i % 2 else 0) for i in range(60)]
        log = pairs(gaps)
        log["org:resource"] = [f"r{i % 2}" for i in range(60)
                               for _ in range(2)]
        more = log[log[ID] == "0"].copy()
        for col in (END, "start_timestamp"):
            more[col] += pd.Timedelta(days=9)
        why = waiting.explain_waiting(pd.concat([log, more]), "A", "B")
        self.assertEqual((why.waits, why.cases), (61, 60))
        got = reason(why, "performer")
        self.assertEqual(got.verdict, waiting.SUPPORTED)
        self.assertEqual(got.figures["compared"], 60)

    def test_without_starts_a_difference_is_told_but_not_as_a_wait(self):
        log = pairs([0] * 60).drop(columns="start_timestamp")
        slow = log[ID].astype(int) % 2 == 1
        log["org:resource"] = slow.map({True: "slow", False: "fast"})
        log.loc[slow & (log["concept:name"] == "B"), END] += pd.Timedelta(
            hours=9)
        why = waiting.explain_waiting(log, "A", "B")
        got = reason(why, "performer")
        self.assertEqual(got.verdict, waiting.UNKNOWN)
        self.assertIn("includes the work", got.finding)
        self.assertEqual(got.figures["longest"][0], "slow")
        self.assertIn("start", why.to_ask[0])
        self.assertFalse(any("none of the usual" in q for q in why.to_ask))

    def test_a_queue_that_never_changes_says_nothing(self):
        log = pairs([5 + i / 100 for i in range(40)])
        rows, _, _ = waiting._successions(log, "A", "B", ID)
        rows["arrived"] = [T + pd.Timedelta(hours=i) for i in range(40)]
        rows["started"] = rows["arrived"] + pd.Timedelta(hours=1.5)
        rows["wait"] = 5400.0
        self.assertEqual(waiting._capacity(rows).verdict, waiting.UNKNOWN)
        rows["started"] = rows["arrived"] + pd.Timedelta(minutes=5)
        self.assertEqual(waiting._capacity(rows).verdict,
                         waiting.NOT_SUPPORTED)

    def test_custom_case_column_with_a_replay(self):
        pytest.importorskip("pm4py")
        import pm4py
        from pm4py.objects.process_tree.utils.generic import parse

        from pm4py_ucm import convert_to_ucm
        from pm4py_ucm.algo.scenario_figures import element_figures
        del pm4py
        tree = parse("->('A', 'B')")
        model = convert_to_ucm(tree)
        log = pairs([1, 2, 3])
        want = element_figures(model, log, ["1", "2"], tree=tree)
        got = element_figures(model, log.rename(columns={ID: "episode"}),
                              ["1", "2"], tree=tree, case_id_col="episode")
        self.assertEqual((got.cases, got.passed, got.text),
                         (want.cases, want.passed, want.text))
        self.assertTrue(got.passed)

    def test_custom_case_column_in_figure(self):
        from pm4py_ucm.algo.scenario_figures import element_figures
        from pm4py_ucm.objects.ucm.obj import UCM

        log = pairs([1, 2]).rename(columns={ID: "episode"})
        model = UCM()
        model.add_map()
        got = element_figures(model, log, ["1"], case_id_col="episode",
                              parameters={"resource_attribute": False})
        self.assertEqual(got.cases, 1)
        self.assertNotIn(ID, log)
