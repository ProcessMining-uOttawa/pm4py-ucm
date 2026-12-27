"""A split model run as scenarios: each value takes its own branch, and the
groups the split makes are not mixed up with values of the log."""
from __future__ import annotations

import pandas as pd
import pytest

import pm4py_ucm
from pm4py_ucm.algo.discovery.families.partition import partition_log
from pm4py_ucm.algo.scenario_traversal import traverse_all
from pm4py_ucm.objects.ucm.obj import UCM

T0 = pd.Timestamp("2024-01-01", tz="UTC")


def _log(parts):
    """``(value of the site, activity only it has, cases, hours)``"""
    rows = []
    for k, (site, act, cases, hours) in enumerate(parts):
        for c in range(cases):
            for i, a in enumerate(("In", act, "Out")):
                at = T0 + pd.Timedelta(hours=100 * c + 30 * i)
                rows.append({
                    "case:concept:name": f"{k}-{c}", "concept:name": a,
                    "start_timestamp": at, "case:site": site,
                    "time:timestamp": at + pd.Timedelta(
                        hours=hours if i == 1 else 0)})
    return pd.DataFrame(rows)


def _guards(ucm):
    return [(type(c.source), c.condition.expression)
            for m in ucm.maps for c in m.connections
            if c.condition is not None and c.condition.expression]


@pytest.mark.parametrize("second, missing", [
    ("B", "Unknown"), ("Unknown", "Unknown (missing)"),
    ("unknown", "Unknown (missing)")])
def test_each_value_takes_its_own_branch(tmp_path, second, missing):
    log = _log([("A", "a", 4, 1), (second, "b", 3, 2), (None, "c", 2, 3)])
    ucm, family = pm4py_ucm.discover_ucm_by_attribute(
        log, "case:site", return_family=True)
    assert [(c.label, c.n_cases) for c in family.cells] == [
        ("A", 4), (second, 3), (missing, 2)]
    guards = _guards(ucm)
    # On the arc that leaves the fork: a scenario reads no other.
    assert {source for source, _ in guards} == {UCM.OrFork}
    assert len({text for _, text in guards}) == 3
    for model in (ucm, _read_back(ucm, tmp_path)):
        got = {r.scenario: (r.ok, list(r.responsibilities))
               for r in traverse_all(model)}
        assert got == {"A": (True, ["In", "a", "Out"]),
                       second: (True, ["In", "b", "Out"]),
                       missing: (True, ["In", "c", "Out"])}


def _read_back(ucm, folder):
    path = str(folder / "split.jucm")
    pm4py_ucm.write_ucm(ucm, path)
    return pm4py_ucm.read_ucm(path)


def test_the_rare_values_are_not_the_value_called_other():
    log = _log([("Other", "o", 5, 1), ("A", "a", 4, 1)]
               + [(v, "r", 1, 1) for v in "BCDE"])
    got = partition_log(log, ["case:site"], max_values_per_attribute=3)
    assert [(c.label, len(c.case_ids), c.values[0].kind)
            for c in got.cells] == [
        ("A", 4, "value"), ("Other", 5, "value"),
        ("Other (rare values)", 4, "other")]
    assert len({c.values[0].token for c in got.cells}) == 3
    # No such value in the log: the plain name, as before.
    got = partition_log(log[log["case:site"] != "Other"], ["case:site"],
                        max_values_per_attribute=2)
    assert [c.values[0].token for c in got.cells] == ["A", "Other"]


def test_a_value_spelled_as_the_group_keeps_its_own_identifier():
    log = _log([("Unknown", "a", 3, 1), ("Unknown (missing)", "b", 3, 1),
                ("Unknown-missing", "d", 3, 1), (None, "c", 3, 1)])
    cells = partition_log(log, ["case:site"]).cells
    assert len({c.label for c in cells}) == 4
    assert len({c.values[0].token for c in cells}) == 4


def test_the_figures_of_a_split_by_hand():
    """10 cases of A at 1 h, 10 of B at 10 h, 2 without a site at 3 h, one
    of C at 20 h: each with its own, and one replay for all of them."""
    from pm4py_ucm.algo import traversal
    from pm4py_ucm.project import compute
    from pm4py_ucm.project.registry import defaults
    log = _log([("A", "Review", 10, 1), ("B", "Review", 10, 10),
                ("C", "Review", 1, 20), (None, "Review", 2, 3)])
    rare = log[log["case:concept:name"] == "0-0"].assign(
        **{"case:concept:name": "0-rare"})
    rare.loc[rare["concept:name"] == "Review", "concept:name"] = "Odd"
    log = pd.concat([log, rare], ignore_index=True)
    real, calls = traversal.compute_traversal_stats, []

    def counted(tree, part, **how):
        calls.append((part["case:concept:name"].nunique(), how))
        return real(tree, part, **how)
    for drop, of_a in ((False, 11), (True, 10)):
        config = {**defaults(), "split_attribute": "case:site",
                  "prune_min_cases": 2, "prune_drop_cases": drop}
        with pytest.MonkeyPatch.context() as patch:
            got = compute.split_model(compute.AnalysedLog(log), config)
            patch.setattr(traversal, "compute_traversal_stats", counted)
            calls.clear()
            fit = got.fit()
            got.annotate(["median_time", "traversal_frequency"],
                         ["traversal_frequency"])
            assert got.fit() == fit
        cells = {c.label: c for c in got.family.cells}
        assert {k: c.n_cases for k, c in cells.items()} \
            == ({"A": of_a, "B": 10, "Unknown": 2} if "C" not in cells
                else {"A": of_a, "B": 10, "C": 1, "Unknown": 2})
        total = sum(c.n_cases for c in cells.values())
        # One replay for each value, of all its cases, for both.
        assert [n for n, _how in calls] == [
            c.n_cases for c in got.family.cells]
        assert all(how["max_repair_seconds"] == "auto" for _n, how in calls)
        assert fit["total_cases"] == total == (
            fit["fitting_cases"] + fit["repaired_cases"]
            + fit["unexplained_cases"])
        assert fit["repaired_cases"] == (0 if drop else 1)
        shown = {}
        for part in got.parts:
            if part.choice is None:
                node, = [n for m in part.maps for n in m.nodes
                         if n.name == "Review"]
                shown[part.cells[0].label] = {
                    md.name: md.value for md in node.metadata}
        medians = {k: next(v for n, v in f.items() if "median_time" in n
                           and "sojourn" not in n) for k, f in shown.items()}
        want = {"A": 1, "B": 10, "C": 20, "Unknown": 3}
        assert medians \
            == {k: f"{want[k]:.1f}h" for k in cells}
