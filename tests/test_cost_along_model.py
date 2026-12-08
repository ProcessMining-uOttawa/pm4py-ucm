"""Cost along the model and per scenario (issue #175).

Ten hand-made cases on ``Register → (Check, Fix)* → X(Approve, Escalate)
→ +(Notify, Archive) → Pay``, with a fixed cost per activity: Register 10,
Check 5, Fix 100, Approve 20, Escalate 300, Notify 2, Archive 3, Pay 15.

=====  =====  ==========================================  =========
kind   cases  path                                        per case
=====  =====  ==========================================  =========
plain  6      no rework, Approve                            55
esc    2      one Fix round, Escalate                      440
loop2  2      two Fix rounds, Approve                      265
=====  =====  ==========================================  =========

The log costs 1,740. The redo branch (Fix) carries 6 rounds over 4 cases:
600, 100 per round, 1.5 rounds per looping case, 34 %. Approve: 160 over
8 cases, 20 per case, 9 %. Escalate: 600 over 2 cases, 300 per case,
34 %. Notify 2 and Archive 3 per case, in parallel.
"""
import pandas as pd
import pytest

COST = {"Register": 10, "Approve": 20, "Escalate": 300, "Fix": 100,
        "Check": 5, "Pay": 15, "Notify": 2, "Archive": 3}
PATHS = {
    "plain": ["Register", "Check", "Approve", "Notify", "Archive", "Pay"],
    "esc": ["Register", "Check", "Fix", "Check", "Escalate", "Archive",
            "Notify", "Pay"],
    "loop2": ["Register", "Check", "Fix", "Check", "Fix", "Check", "Approve",
              "Notify", "Archive", "Pay"],
}
KINDS = ["plain"] * 6 + ["esc"] * 2 + ["loop2"] * 2


def _log():
    rows = []
    for k, kind in enumerate(KINDS):
        t = pd.Timestamp("2024-01-01") + pd.Timedelta(days=k)
        for i, a in enumerate(PATHS[kind]):
            rows.append((f"c{k}", a, t + pd.Timedelta(hours=i), COST[a]))
    return pd.DataFrame(rows, columns=["case:concept:name", "concept:name",
                                       "time:timestamp", "cost:total"])


@pytest.fixture(scope="module")
def annotated():
    import pm4py
    import pm4py_ucm
    from pm4py_ucm.algo.performance import annotate_performance
    from pm4py_ucm.algo.traversal import compute_traversal_stats
    df = _log()
    tree = pm4py.discover_process_tree_inductive(df)
    ucm = pm4py_ucm.discover_ucm_inductive(
        df, parameters={"process_tree": tree, "resource_attribute": False})
    tr = compute_traversal_stats(tree, df)
    annotate_performance(
        ucm, df, node_metrics=(),
        edge_metrics=("cost_branch_case", "cost_branch_share"),
        parameters={"cost_columns": ["cost:total"]}, traversal=tr, tree=tree)
    return ucm


def _branches(ucm):
    """{(fork kind, first activity on the branch): (text, metadata)}."""
    from pm4py_ucm.objects.ucm.obj import UCM
    out = {}
    for m in ucm.maps:
        for n in m.nodes:
            if not isinstance(n, (UCM.OrFork, UCM.AndFork)):
                continue
            for i, c in enumerate(n.succ_connections):
                md = {x.name: x.value for x in n.metadata or []}
                text = md.get(f"_perf_branch{i}")
                if text is None:
                    continue
                t = c.target
                while not isinstance(t, UCM.RespRef):
                    t = t.succ_connections[0].target
                out[(type(n).__name__, t.resp_def.name)] = (
                    text, {k[len(f"perf_branch{i}_"):]: v for k, v in md.items()
                           if k.startswith(f"perf_branch{i}_")})
    return out


def test_branch_costs_by_hand(annotated):
    got = _branches(annotated)
    assert got[("OrFork", "Approve")][0] == "20.00 per case · 9% of cost"
    assert got[("OrFork", "Escalate")][0] == "300.00 per case · 34% of cost"
    assert got[("OrFork", "Fix")][0] == \
        "100.00 per round · 1.5 rounds · 34% of cost"
    assert got[("AndFork", "Notify")][0] == "∥ 2.00 per case · 1% of cost"
    assert got[("AndFork", "Archive")][0] == "∥ 3.00 per case · 2% of cost"
    # Every metric is written as plain numbers, for the heat-map and the
    # .jucm properties.
    md = got[("OrFork", "Escalate")][1]
    assert md["cost_branch_case"] == "300.00"
    assert md["cost_branch_total"] == "600.00"
    assert md["cost_branch_share"] == "34.5%"


def test_heat_map_reads_branch_costs(annotated):
    from pm4py_ucm.objects.ucm.obj import UCM
    from pm4py_ucm.visualization.ucm.variants.classic import (
        _edge_perf_metric_value, heat_kind)
    assert heat_kind("cost_branch_case") == "cost"
    values = sorted(
        v for m in annotated.maps for n in m.nodes
        if isinstance(n, UCM.OrFork) for c in n.succ_connections
        if (v := _edge_perf_metric_value(c, "cost_branch_case")) is not None)
    assert values == [20.0, 100.0, 300.0]


def test_a_log_that_cost_nothing_still_prices_its_branches():
    """metrics §11.1: zero is an observed cost. Every branch has a total
    and a per-case cost of 0; only the share (0 of 0) is undefined, so
    only it is left out. All three used to vanish together (rc3 review)."""
    import pm4py
    import pm4py_ucm
    from pm4py_ucm.algo.performance import annotate_performance
    from pm4py_ucm.algo.traversal import compute_traversal_stats
    df = _log().assign(**{"cost:total": 0})
    tree = pm4py.discover_process_tree_inductive(df)
    ucm = pm4py_ucm.discover_ucm_inductive(
        df, parameters={"process_tree": tree, "resource_attribute": False})
    annotate_performance(
        ucm, df, node_metrics=(),
        edge_metrics=("cost_branch_case", "cost_branch_total",
                      "cost_branch_share"),
        parameters={"cost_columns": ["cost:total"]},
        traversal=compute_traversal_stats(tree, df), tree=tree)
    got = _branches(ucm)
    assert got, "every branch still carries its cost"
    for text, md in got.values():
        assert md["cost_branch_case"] == "0.00"
        assert md["cost_branch_total"] == "0.00"
        assert "cost_branch_share" not in md
        assert "% of cost" not in text


def test_absent_without_costs_or_replay():
    import pm4py
    import pm4py_ucm
    from pm4py_ucm.algo.performance import annotate_performance
    from pm4py_ucm.algo.traversal import compute_traversal_stats
    df = _log()
    tree = pm4py.discover_process_tree_inductive(df)
    for params, with_replay in (({}, True),
                                ({"cost_columns": ["cost:total"]}, False)):
        ucm = pm4py_ucm.discover_ucm_inductive(
            df, parameters={"process_tree": tree,
                            "resource_attribute": False})
        annotate_performance(
            ucm, df, node_metrics=(), edge_metrics=("cost_branch_case",),
            parameters=params,
            traversal=compute_traversal_stats(tree, df) if with_replay
            else None, tree=tree if with_replay else None)
        assert not any(md.name.startswith("perf_branch")
                       and md.name.endswith("cost_branch_case")
                       for m in ucm.maps for n in m.nodes
                       for md in n.metadata or [])


def test_replay_metrics_include_branch_costs():
    from pm4py_ucm.algo.performance import (COST_EDGE_METRICS, EDGE_METRICS,
                                            TRAVERSAL_METRICS)
    assert COST_EDGE_METRICS <= TRAVERSAL_METRICS
    assert COST_EDGE_METRICS <= set(EDGE_METRICS)


def test_scenario_costs_and_comparison():
    from pm4py_ucm.algo.cost import compare_scenario_costs, scenario_costs
    df = _log()
    groups = {kind: [f"c{k}" for k, x in enumerate(KINDS) if x == kind]
              for kind in PATHS}
    groups["gone"] = ["nope"]
    costs = scenario_costs(groups, df, ["cost:total"])
    assert "gone" not in costs
    assert costs["plain"]["per_case"] == pytest.approx(55)
    assert costs["esc"]["total"] == pytest.approx(880)
    assert costs["loop2"]["share"] == pytest.approx(530 / 1740)
    assert sum(costs["esc"]["by_activity"].values()) == pytest.approx(440)
    cmp_ = compare_scenario_costs(costs["esc"], costs["plain"])
    assert cmp_["delta"] == pytest.approx(55 - 440)
    assert cmp_["relative"] == pytest.approx((55 - 440) / 440)
    rows = {x: (d, w) for x, d, w in cmp_["rows"]}
    assert rows["Escalate"] == (pytest.approx(-300), "only A")
    assert rows["Approve"] == (pytest.approx(20), "only B")
    assert rows["Fix"] == (pytest.approx(-100), "only A")
    # The rows always add up to the difference.
    assert sum(d for _, d, _ in cmp_["rows"]) == pytest.approx(cmp_["delta"])
    few = compare_scenario_costs(costs["esc"], costs["plain"], top=1)
    assert few["rows"][-1][0] == "other activities"
    assert sum(d for _, d, _ in few["rows"]) == pytest.approx(few["delta"])


def test_scenario_costs_need_cost_columns():
    from pm4py_ucm.algo.cost import scenario_costs
    assert scenario_costs({"a": ["c0"]}, _log(), ["no such column"]) == {}


@pytest.mark.parametrize("mode", ["compare", "coverage"])
def test_exported_script_writes_scenario_costs(mode, tmp_path):
    """The exported script prices the scenarios as the Simulation tab does:
    scenario_costs.csv for every scenario, and in compare mode the B − A
    breakdown, whose rows add up to the difference."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
    from sessions import LogRef, ProjectDoc, generate_script
    doc = ProjectDoc(log=LogRef(source="sample", name="S.zip", kind="zip",
                                sha256=""),
                     config={"cost_columns": ["cost:total"],
                             "simulation_mode": mode, "noise_threshold": 0.0})
    ns = {"__name__": "x"}
    exec(compile(generate_script(doc, include_scenarios=True), "gen.py",
                 "exec"), ns)  # noqa: S102
    ns["OUT_DIR"] = tmp_path
    log = ns["apply_log_filters"](_log(), ns["FILTER_SPEC"])
    ucm_s, clustering = ns["run_scenarios"](log)
    ns["run_simulation"](ucm_s, clustering, log)
    costs = pd.read_csv(tmp_path / "scenario_costs.csv")
    assert costs["cases"].sum() == 10
    assert costs["total"].sum() == pytest.approx(1740)
    assert sorted(costs["cost_per_case"].round(2)) == [55, 265, 440]
    cmp_path = tmp_path / "simulation_compare_costs.csv"
    assert cmp_path.exists() == (mode == "compare")
    if mode == "compare":
        per = dict(zip(costs["scenario"], costs["cost_per_case"]))
        a, b = list(costs["scenario"])[:2]
        rows = pd.read_csv(cmp_path)
        assert rows["b_minus_a_per_case"].sum() == pytest.approx(per[b] - per[a])


def test_exported_script_without_costs_writes_none(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
    from sessions import LogRef, ProjectDoc, generate_script
    doc = ProjectDoc(log=LogRef(source="sample", name="S.zip", kind="zip",
                                sha256=""), config={"noise_threshold": 0.0})
    ns = {"__name__": "x"}
    exec(compile(generate_script(doc, include_scenarios=True), "gen.py",
                 "exec"), ns)  # noqa: S102
    ns["OUT_DIR"] = tmp_path
    log = _log()
    ucm_s, clustering = ns["run_scenarios"](log)
    ns["run_simulation"](ucm_s, clustering, log)
    assert not (tmp_path / "scenario_costs.csv").exists()
