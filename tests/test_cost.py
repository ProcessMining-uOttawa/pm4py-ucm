"""Cost analysis, stage 0 (issue #175): costs the log already carries.

Hand-computed expectations on a four-event log with two cost columns:
the per-event cost is their sum, an event with neither set has no cost,
and every consumer (the overlay's ``cost_*`` metrics, the dashboards'
``caseCost`` / ``actCost``, the family cell cost, the hand-over edge
cost) aggregates that number the way it aggregates time. Definitions in
``docs/metrics.md`` §11.
"""
from __future__ import annotations

import json
import math

import pandas as pd
import pytest

from pm4py_ucm.algo import cost as costmod
from pm4py_ucm.algo.dashboards import (
    build_fact_table, catalog_json, compute_widget, dashboard_html,
    per_case_values, suggest_dashboards,
)
from pm4py_ucm.algo.performance import (
    COST_METRICS, NODE_METRICS, compute_performance_stats,
)

_T0 = pd.Timestamp("2024-01-01", tz="UTC")


def _log():
    """c1: A (10 + 2.5), B (5); c2: A (no cost at all), B (1 + 0)."""
    rows = [
        ("c1", "A", "Ann", 0, 10.0, 2.5),
        ("c1", "B", "Bob", 1, 5.0, None),
        ("c2", "A", "Ann", 0, None, None),
        ("c2", "B", "Bob", 2, 1.0, 0.0),
    ]
    return pd.DataFrame([{
        "case:concept:name": c, "concept:name": a, "org:resource": r,
        "time:timestamp": _T0 + pd.Timedelta(hours=h),
        "ResourceCost": rc, "FixedCost": fc,
    } for c, a, r, h, rc, fc in rows])


# ---- the module ------------------------------------------------------------------

def test_detect_and_sum_cost_columns():
    df = _log()
    assert costmod.detect_cost_columns(df) == ["ResourceCost", "FixedCost"]
    df["Cost note"] = ["a", "b", "c", "d"]          # text: not a cost
    df["cost_text"] = ["1", "2", "3", "4"]          # numbers as text: a cost
    assert costmod.detect_cost_columns(df) == ["ResourceCost", "FixedCost",
                                               "cost_text"]
    assert costmod.resolve_cost_columns(df, None) == costmod.detect_cost_columns(df)
    assert costmod.resolve_cost_columns(df, "FixedCost, nope") == ["FixedCost"]
    assert costmod.resolve_cost_columns(df, ["ResourceCost"]) == ["ResourceCost"]
    c = costmod.event_costs(df, ["ResourceCost", "FixedCost"])
    assert list(c[:2]) == [12.5, 5.0] and math.isnan(c[2]) and c[3] == 1.0
    agg = costmod.cost_stats(c)
    assert agg == {
        "mean": pytest.approx((12.5 + 5 + 1) / 3), "median": 5.0,
        "min": 1.0, "max": 12.5, "std": pytest.approx(c.std()),
        "p90": pytest.approx(5.0 + 0.8 * 7.5),
        "p95": pytest.approx(5.0 + 0.9 * 7.5),
        "total": 18.5, "n": 3}
    # One value: no sample standard deviation.
    assert "std" not in costmod.cost_stats(c.iloc[:1])
    by = costmod.cost_by(df, ["ResourceCost", "FixedCost"], "org:resource")
    assert by["Ann"]["total"] == 12.5 and by["Ann"]["n"] == 1
    assert by["Bob"]["total"] == 6.0 and by["Bob"]["cases"] == 2
    assert by["Bob"]["share"] == pytest.approx(6.0 / 18.5)
    assert costmod.format_cost(1234.5, "CAD") == "1,234.50 CAD"
    assert costmod.format_cost(None) == "—"


# ---- the overlay -----------------------------------------------------------------

def test_overlay_cost_metrics_are_event_weighted():
    assert COST_METRICS <= set(NODE_METRICS)
    stats = compute_performance_stats(_log(), cost_columns=["ResourceCost",
                                                             "FixedCost"])
    a, b = stats.activity["A"], stats.activity["B"]
    # A has one costed execution (12.5); the uncosted one is left out.
    assert a["cost_mean"] == 12.5 and a["cost_total"] == 12.5
    assert b["cost_mean"] == 3.0 and b["cost_total"] == 6.0
    assert b["cost_max"] == 5.0 and b["cost_median"] == 3.0
    assert b["cost_min"] == 1.0 and b["cost_p95"] == pytest.approx(4.8)
    assert b["cost_std"] == pytest.approx((2 ** 2 + 2 ** 2) ** 0.5)  # sample sd of 5, 1
    assert "cost_std" not in a                                   # one execution
    assert len(COST_METRICS) == 8
    none = compute_performance_stats(_log())
    assert "cost_mean" not in none.activity["A"]


def test_overlay_text_and_metadata_carry_the_cost():
    from pm4py_ucm.algo.performance import _metric_value, _node_text
    entry = {"frequency": 2, "cost_mean": 1234.5, "cost_total": 2469.0}
    assert _node_text(entry, ["cost_mean", "frequency"]) == "cost avg 1,234.50 · n=2"
    assert _metric_value("cost_total", entry) == "2,469.00"


def test_annotate_performance_reads_cost_columns_from_parameters():
    pm4py = pytest.importorskip("pm4py")
    import pm4py_ucm
    log = _log()
    ucm = pm4py_ucm.discover_ucm_inductive(log, parameters={"resource_attribute": False})
    pm4py_ucm.annotate_performance(
        ucm, log, node_metrics=["cost_mean"], edge_metrics=[],
        parameters={"cost_columns": ["ResourceCost", "FixedCost"]})
    texts = {}
    for m in ucm.maps:
        for n in m.nodes:
            if getattr(n, "resp_def", None) is not None:
                md = {k: v for k, v in (n.metadata or {}).items()} \
                    if isinstance(n.metadata, dict) else {
                        e.name: e.value for e in n.metadata}
                texts[n.resp_def.name] = md
    assert texts["A"]["_perf"] == "cost avg 12.50"
    assert texts["B"]["perf_cost_total"] == "6.00"


# ---- the dashboards ----------------------------------------------------------------

def _table(**kw):
    return build_fact_table(_log(), cost_columns=["ResourceCost", "FixedCost"],
                            currency="CAD", **kw)


def test_fact_table_cost_buffer_and_metrics():
    t = _table()
    assert t.cost and t.currency == "CAD" and "cost" in t.buffers
    assert t.to_payload()["log"]["cost"] is True
    assert t.to_payload()["log"]["currency"] == "CAD"
    by = {cid: i for i, cid in enumerate(t.case_ids)}
    v = per_case_values(t, "caseCost")
    assert v[by["c1"]] == 17.5 and v[by["c2"]] == 1.0
    a = per_case_values(t, "actCost", {"activity": "A"})
    assert a[by["c1"]] == 12.5 and math.isnan(a[by["c2"]])
    w = compute_widget({"id": "k", "metric": "caseCost", "viz": "kpi",
                        "agg": "sum"}, t)
    assert w["value"] == 18.5 and w["text"] == "18.50" and w["unit"] == "cost"
    plain = build_fact_table(_log())
    assert not plain.cost and "cost" not in plain.buffers
    assert all(math.isnan(x) for x in per_case_values(plain, "caseCost"))
    cat = {m["id"]: m for m in catalog_json(interval_log=False)}
    assert cat["caseCost"]["needsCost"] and not cat["caseCost"]["available"]
    assert "Costs" in cat["caseCost"]["unavailableReason"]
    assert catalog_json(interval_log=False, cost=True)[0]["id"]  # shape ok
    assert {m["id"]: m for m in catalog_json(interval_log=False, cost=True)}[
        "actCost"]["available"]


def test_js_parity_on_cost_metrics(tmp_path):
    from tests.test_dashboards import _run_js
    t = _table()
    specs = [
        {"id": "a", "metric": "caseCost", "viz": "kpi", "agg": "sum"},
        {"id": "b", "metric": "caseCost", "viz": "kpi", "agg": "avg"},
        {"id": "c", "metric": "actCost", "viz": "kpi", "agg": "max",
         "params": {"activity": "B"}},
        {"id": "d", "metric": "actCost", "viz": "bar", "agg": "sum",
         "segment": {"rows": "activity"}},
    ]
    js = _run_js(t.to_payload(), specs, [[]],
                 catalog_json(interval_log=False, cost=True), tmp_path)
    for spec, out in zip(specs, js):
        assert "error" not in out, out.get("error")
        py = compute_widget(spec, t)
        assert out["value"] == pytest.approx(py["value"]), spec["id"]
        assert out["text"] == py["text"], spec["id"]
        if "series" in py:
            assert [(s["label"], s["value"]) for s in out["series"]] == \
                [(s["label"], pytest.approx(s["value"])) for s in py["series"]]


def test_costs_dashboard_is_proposed_only_with_costs():
    keys = [d["key"] for d in suggest_dashboards(build_fact_table(_log()))]
    assert "costs" not in keys
    dash = {d["key"]: d for d in suggest_dashboards(_table())}
    assert "costs" in dash
    titles = [s["title"] for s in dash["costs"]["specs"]]
    assert titles[:3] == ["total cost", "avg cost per case", "P90 cost per case"]
    assert "Cost by activity" in titles
    assert "CAD" in dash["costs"]["why"]


def test_page_carries_the_cost_flag_and_currency():
    html = dashboard_html(_table())
    cfg = json.loads(html.split('id="pm-data">', 1)[1]
                     .split("</script>", 1)[0].replace("\\u003c", "<"))
    assert cfg["payload"]["log"]["cost"] is True
    assert cfg["payload"]["log"]["currency"] == "CAD"
    assert {m["id"]: m for m in cfg["catalog"]}["caseCost"]["available"]


# ---- the hand-over network ---------------------------------------------------------

def test_handover_carries_the_cost_of_the_work_received():
    from pm4py_ucm.algo import handover as ho

    class T:
        def __init__(self, operator=None, label=None, children=None):
            self.operator, self.label = operator, label
            self.children = children or []
    tree = T("->", children=[T(label="A"), T(label="B")])
    net = ho.discover_handover(_log(), "org:resource", tree=tree, repair=False,
                               cost_columns=["ResourceCost", "FixedCost"])
    assert net.costed
    e = net.edges[("Ann", "Bob")]
    assert e.count == 2 and e.cost == 6.0            # B's costs: 5 + 1
    assert net.performers["Ann"].cost == 12.5 and net.performers["Bob"].cost == 6.0
    assert net.to_rows()[0]["received_cost"] == 6.0
    assert net.performer_rows()[0]["cost"] == 12.5
    plain = ho.discover_handover(_log(), "org:resource", tree=tree, repair=False)
    assert not plain.costed and "received_cost" not in plain.to_rows()[0]


# ---- the family statistics -------------------------------------------------------

def test_family_cell_cost_per_case():
    pm4py = pytest.importorskip("pm4py")
    import pm4py_ucm
    log = _log()
    log["case:kind"] = log["case:concept:name"].map({"c1": "x", "c2": "y"})
    fam = pm4py_ucm.discover_ucm_family(log, ["case:kind"], min_cases=1,
                                        parameters={"resource_attribute": False})
    stats = pm4py_ucm.compute_family_stats(
        fam, parameters={"cost_columns": ["ResourceCost", "FixedCost"]})
    by_label = {c.label: c for c in stats.cells}
    x = next(v for k, v in by_label.items() if "x" in k)
    y = next(v for k, v in by_label.items() if "y" in k)
    assert x.cost["total"] == 17.5 and x.cost["n"] == 1
    assert y.cost["total"] == 1.0
    assert set(x.cost) >= {"mean", "median", "min", "max", "p90", "p95",
                           "total"}
    plain = pm4py_ucm.compute_family_stats(fam)
    assert all(not c.cost for c in plain.cells)
    assert plain.has_cost is False and stats.has_cost is True
    assert "cost_total" not in plain.process_frame().columns


def _cost_family(log, timestamps=True):
    import pm4py_ucm
    log = log.copy()
    log["case:kind"] = log["case:concept:name"].map({"c1": "x", "c2": "y"})
    fam = pm4py_ucm.discover_ucm_family(log, ["case:kind"], min_cases=1,
                                        parameters={"resource_attribute": False})
    if not timestamps:
        # The miner needs timestamps; the statistics do not — exercise
        # their frequency-only branch on the mined family.
        fam.log_df = fam.log_df.drop(columns=["time:timestamp"])
    stats = pm4py_ucm.compute_family_stats(
        fam, parameters={"cost_columns": ["ResourceCost", "FixedCost"],
                         "currency": "CAD"})
    x = next(c for c in stats.cells if "x" in c.label)
    y = next(c for c in stats.cells if "y" in c.label)
    return fam, stats, x, y


def test_family_activity_cost_and_frames():
    """Compare and the report read the per-activity cost_* entries, the
    process frame's cost columns, and the currency; a log without
    timestamps gets the same (the frequency-only branch)."""
    pytest.importorskip("pm4py")
    for timestamps in (True, False):
        fam, stats, x, y = _cost_family(_log(), timestamps)
        assert stats.has_timestamps is timestamps
        assert stats.has_cost and stats.currency == "CAD"
        # c1: A costs 12.5, B costs 5; c2: A no cost, B 1.
        assert x.activity["A"]["cost_total"] == 12.5
        assert x.activity["A"]["cost_mean"] == 12.5
        assert x.activity["B"]["cost_max"] == 5.0
        assert "cost_total" not in y.activity["A"]      # no costed execution
        assert y.activity["B"]["cost_total"] == 1.0
        assert "cost_std" not in x.activity["A"]        # one execution
        frame = stats.process_frame()
        assert list(c for c in frame.columns if c.startswith("cost_")) == [
            "cost_mean", "cost_median", "cost_p90", "cost_max", "cost_total"]
        assert frame.loc[x.label, "cost_total"] == 17.5
        assert stats.activity_frame("cost_total").loc["A", x.label] == 12.5
        d = stats.to_dict()
        assert d["hasCost"] is True and d["currency"] == "CAD"
        assert d["cells"][0]["cost"]


def test_family_report_carries_cost():
    pytest.importorskip("pm4py")
    from pm4py_ucm.algo.discovery.families.report import family_report_html
    fam, stats, x, y = _cost_family(_log())
    html = family_report_html(fam, stats=stats, images=False)
    assert '"hasCost":true' in html and '"currency":"CAD"' in html
    assert "cost_total" in html and "fmtCost" in html
    # The app overrides the label with its sidebar's.
    html2 = family_report_html(fam, stats=stats, images=False, currency="€")
    assert '"currency":"€"' in html2
    html3 = family_report_html(fam, stats=stats, images=False, currency="")
    assert '"currency":""' in html3


# ---- the heat-map ramp ---------------------------------------------------------------

def test_cost_metrics_colour_with_their_own_ramp():
    """A cost heat-map must not read like a frequency one: time is red,
    cost is brown, everything else blue (also by the legacy boolean)."""
    from pm4py_ucm.visualization.ucm.variants import classic as c
    assert c.heat_kind("cost_mean") == "cost"
    assert c.heat_kind("median_time") == "time" and c.heat_kind("x", True) == "time"
    assert c.heat_kind("frequency") == "count" and c.heat_kind("frequency", False) == "count"
    assert c.heat_kind("cost_total", False) == "cost"   # the name wins over the flag
    brown, red, blue = (c._heat_color(1.0, k) for k in ("cost", "time", "count"))
    assert len({brown, red, blue}) == 3
    assert brown == "#5f320f" and c._heat_color(1.0, True) == red
    assert c._heat_fill_color(0.0, "cost") == "#faf3e8"


def test_cost_heat_map_emphasises_the_costly_activity():
    """Regression: the renderer reads a value back from the formatted
    metadata, and a cost with a thousands separator did not parse, so the
    expensive activity was drawn cold and the cheap one hot."""
    pm4py = pytest.importorskip("pm4py")
    pytest.importorskip("graphviz")
    import pm4py_ucm
    from pm4py_ucm.visualization.ucm.variants import classic as c
    assert c._parse_perf_value("20,359.32") == 20359.32
    assert c._parse_perf_value("730.68") == 730.68
    rows = []
    for i in range(30):
        rows += [("c%d" % i, "Cheap", 0, 1.0), ("c%d" % i, "Costly", 1, 700.0)]
    log = pd.DataFrame([{
        "case:concept:name": cid, "concept:name": act,
        "time:timestamp": _T0 + pd.Timedelta(hours=h), "Cost": v}
        for cid, act, h, v in rows])
    ucm = pm4py_ucm.discover_ucm_inductive(log, parameters={"resource_attribute": False})
    pm4py_ucm.annotate_performance(ucm, log, node_metrics=["cost_total"],
                                   edge_metrics=[], parameters={"cost_columns": ["Cost"]})
    vals = {}
    for m in ucm.maps:
        for n in m.nodes:
            if getattr(n, "resp_def", None) is not None:
                vals[n.resp_def.name] = c._perf_metric_value(n, "cost_total")
    assert vals["Costly"] == 21000.0 and vals["Cheap"] == 30.0
    try:
        from pm4py_ucm.visualization.ucm.svg import model_to_svg
        svg = model_to_svg(ucm, "bpmn", heatmap=True, node_metric="cost_total")
    except Exception as exc:  # no dot binary
        pytest.skip(f"graphviz unavailable: {exc}")
    hot, cold = c._heat_color(1.0, "cost"), c._heat_color(0.0, "cost")
    i_costly, i_cheap = svg.index("Costly"), svg.index("Cheap")
    # The hot contour colour appears near the costly activity's box, the
    # cold one near the cheap activity's.
    assert hot in svg[max(0, i_costly - 600):i_costly + 1500]
    assert cold in svg[max(0, i_cheap - 600):i_cheap + 1500]


def test_handover_picture_names_the_cost():
    """The network's hover text carries the cost of the work received
    (edges) and of a performer's own work (nodes), with the currency."""
    import shutil
    if not shutil.which("dot"):
        pytest.skip("graphviz not on PATH")
    from pm4py_ucm.algo import handover as ho
    from pm4py_ucm.visualization import handover as hv

    class T:
        def __init__(self, operator=None, label=None, children=None):
            self.operator, self.label = operator, label
            self.children = children or []
    tree = T("->", children=[T(label="A"), T(label="B")])
    kw = dict(tree=tree, repair=False)
    net = ho.discover_handover(_log(), "org:resource",
                               cost_columns=["ResourceCost", "FixedCost"], **kw)
    e = net.top_edges()[0]
    assert "work received costs 6.00 CAD" in hv._edge_tip(e, net, "CAD")
    ann = net.performers["Ann"]
    assert "its work costs 12.50" in hv._node_tip(ann, net)
    svg = hv.handover_svg(net, currency="CAD")
    assert "work received costs 6.00 CAD (3.00 CAD per hand-off)" in svg
    assert e.cost_per_handover == 3.0
    assert net.to_rows()[0]["cost_per_handover"] == 3.0
    plain = ho.discover_handover(_log(), "org:resource", **kw)
    assert "costs" not in hv._edge_tip(plain.top_edges()[0], plain)



def test_handover_edges_colour_by_count_delay_or_cost():
    """Three ramps, the model heat-map's: blue by count, red by median
    delay, brown by cost per hand-off (only on a costed network); width
    is the count whatever the colouring; the old heatmap=True still
    means delay."""
    import shutil
    if not shutil.which("dot"):
        pytest.skip("graphviz not on PATH")
    from pm4py_ucm.algo import handover as ho
    from pm4py_ucm.visualization import handover as hv
    from pm4py_ucm.visualization.ucm.variants import classic as c

    class T:
        def __init__(self, operator=None, label=None, children=None):
            self.operator, self.label = operator, label
            self.children = children or []
    tree = T("->", children=[T(label="A"), T(label="B")])
    kw = dict(tree=tree, repair=False)
    net = ho.discover_handover(_log(), "org:resource",
                               cost_columns=["ResourceCost", "FixedCost"], **kw)
    assert hv.colour_options(net) == ["count", "delay", "cost"]
    by = {k: hv.handover_graph(net, colour_by=k, currency="CAD").source
          for k in ("count", "delay", "cost")}
    assert c._heat_color(1.0, "count") in by["count"]       # one edge: the top of the ramp
    assert c._heat_color(1.0, "time") in by["delay"]
    assert c._heat_color(1.0, "cost") in by["cost"] and "3.00 CAD" in by["cost"]
    assert "penwidth=6.00" in by["count"] and "penwidth=6.00" in by["cost"]
    assert hv.handover_graph(net, heatmap=True).source == hv.handover_graph(
        net, colour_by="delay").source
    plain = ho.discover_handover(_log(), "org:resource", **kw)
    assert hv.colour_options(plain) == ["count", "delay"]
    # "cost" on an uncosted network falls back to the count, no error.
    assert hv.handover_graph(plain, colour_by="cost").source == hv.handover_graph(
        plain, colour_by="count").source
    with pytest.raises(ValueError):
        hv.handover_graph(net, colour_by="size")



# ---- the model's hover text ------------------------------------------------------

def test_model_hover_text_carries_counts_time_and_cost():
    """Every annotated activity and arc gets compact multi-line hover
    text from the overlay's metadata — executions and repeats, the four
    time aggregates (service, or sojourn without start timestamps), the
    four cost aggregates — and the graph's own name is no longer what a
    browser shows."""
    pytest.importorskip("pm4py")
    import pm4py_ucm
    from pm4py_ucm.visualization.ucm import svg as ucm_svg
    log = _log()
    ucm = pm4py_ucm.discover_ucm_inductive(log, parameters={"resource_attribute": False})
    pm4py_ucm.annotate_performance(ucm, log, node_metrics=["frequency"],
                                   edge_metrics=["frequency"],
                                   parameters={"cost_columns": ["ResourceCost", "FixedCost"]})
    tips = ucm_svg.perf_tooltips(ucm)
    by_name = {t.split("\n")[0]: t for t in tips.values() if t.startswith(("A", "B"))}
    a = by_name["A"].split("\n")
    assert a[1] == "2 executions · in 2 cases"           # no repeats → no rework
    # A is every case's first event: no time since a previous event, so no
    # sojourn line; B has one. Single timestamps: never a service time.
    assert a[2] == "cost: mean 12.50 · median 12.50 · P90 12.50 · total 12.50"
    b = by_name["B"].split("\n")
    assert b[2].startswith("sojourn time: mean ") and "service time" not in by_name["B"]
    assert "cost: mean 3.00 · median 3.00 · P90 4.60 · total 6.00" in by_name["B"]
    edges = [t for t in tips.values() if "waiting time" in t or "traversals" in t
             or "directly followed" in t]
    assert edges and any(t.startswith("2 times directly followed") for t in edges)
    import shutil
    if shutil.which("dot"):
        svg = ucm_svg.model_to_svg(ucm, "bpmn")
        assert "<title>A\n2 executions" in svg
        assert "<title>PM4PyDiscovery</title>" not in svg
        assert 'class="graph">\n<title>' not in svg
