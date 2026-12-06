"""Details of the performance statistics and their annotation on the model.

The broader suites (``test_performance.py``, ``test_metric_validation.py``)
check the headline numbers. This module pins the finer points of
``docs/metrics.md`` that they leave open, each on a small hand-made log or
a hand-built UCM:

* who performs what (``performers_by_activity`` / ``performers``) and
  where the performer is read from (``DEFAULT_RESOURCE_PRIORITY``);
* the sample-count rules of the sojourn and pair time aggregates (§2, §3);
* segment attribution (§3.1): the backward / forward walks through forks,
  joins, end points, start points and static single-binding stubs;
* single-pair segments carrying their exact statistics (§3.2), and the
  AND-fork inflow of ``case_frequency`` (§3.4);
* traversal metrics (§9) joined onto the model, and their absence when
  the tree or the counts are missing;
* re-annotation stripping only the overlay's own metadata, and the
  ``annotate_performance`` defaults, parameters and errors.
"""
from __future__ import annotations

import statistics

import pytest

pd = pytest.importorskip("pandas")

from pm4py_ucm import UCM, convert_to_ucm
from pm4py_ucm.algo import traversal as tv
from pm4py_ucm.algo.performance import (
    DEFAULT_RESOURCE_PRIORITY,
    EDGE_METRICS,
    NODE_METRICS,
    PERF_KEY,
    TRAVERSAL_METRICS,
    PerformanceStats,
    _format_duration,
    _is_perf_metadata,
    _resource_priority,
    _SegmentResolver,
    annotate_performance,
    compute_performance_stats,
)


class T:
    """Duck-typed process-tree node (converter protocol)."""

    def __init__(self, operator=None, label=None, children=None):
        self.operator = operator
        self.label = label
        self.children = children or []


def _seq(*c):
    return T(operator="->", children=list(c))


def _xor(*c):
    return T(operator="X", children=list(c))


def _par(*c):
    return T(operator="+", children=list(c))


def _leaf(label):
    return T(label=label)


def _log(traces, gap_minutes=10):
    """A single-timestamp log: ``[(activities, n_cases), ...]``, a fixed
    gap between consecutive events."""
    rows = []
    ts = pd.Timestamp("2026-01-01")
    cid = 0
    for acts, n in traces:
        for _ in range(n):
            for a in acts:
                rows.append({"case:concept:name": f"c{cid:02d}",
                             "concept:name": a, "time:timestamp": ts})
                ts += pd.Timedelta(minutes=gap_minutes)
            cid += 1
    return pd.DataFrame(rows)


def _md(element):
    """``{name: value}`` of an element's metadata."""
    return {m.name: m.value for m in element.metadata}


def _resp_node(ucm, name):
    return next(n for m in ucm.maps for n in m.nodes
                if isinstance(n, UCM.RespRef) and n.resp_def.name == name)


def _first(ucm, cls):
    return next(n for m in ucm.maps for n in m.nodes if isinstance(n, cls))


# ===========================================================================
# Module constants and the stats container
# ===========================================================================

class TestConstants:

    def test_traversal_metrics_are_the_replay_metrics(self):
        """§9: the replay-based metrics, all selectable on edges: the two
        counts, and the branch costs (§11.7), which read the replay's
        cases and rounds."""
        from pm4py_ucm.algo.performance import COST_EDGE_METRICS
        assert TRAVERSAL_METRICS == {"traversal_frequency",
                                     "traversal_percentage"} | COST_EDGE_METRICS
        assert TRAVERSAL_METRICS <= set(EDGE_METRICS)
        assert "traversal_frequency" in NODE_METRICS

    def test_default_resource_priority_is_the_resource_miner_order(self):
        """Performer columns read in the resource miner's own order."""
        assert DEFAULT_RESOURCE_PRIORITY == (
            "org:resource", "org:role", "org:group")

    def test_empty_stats_container(self):
        """A fresh PerformanceStats is empty, with independent dicts."""
        s1, s2 = PerformanceStats(), PerformanceStats()
        assert s1.total_cases == 0 and s1.n_events == 0
        assert s1.start_activities == {} and s1.end_activities == {}
        assert s1.activity == {} and s1.pairs == {}
        assert s1.performers_by_activity == {} and s1.performers == {}
        s1.start_activities["A"] = 1
        assert s2.start_activities == {}

    def test_empty_stats_annotate_nothing(self):
        """Annotating from empty stats adds no overlay at all."""
        ucm = convert_to_ucm(_seq(_leaf("A"), _leaf("B")))
        annotate_performance(ucm, stats=PerformanceStats())
        assert not any(_is_perf_metadata(md.name)
                       for m in ucm.maps for n in m.nodes
                       for md in n.metadata)


# ===========================================================================
# Performers
# ===========================================================================

def _performer_log(with_cost=True):
    """Three cases A→B; A by Bob, Bob, Ann; B by Ann, Bob, Cy."""
    rows = []
    ts = pd.Timestamp("2026-01-01")
    spec = [("c1", [("A", "Bob", 10.0), ("B", "Ann", 5.0)]),
            ("c2", [("A", "Bob", 10.0), ("B", "Bob", None)]),
            ("c3", [("A", "Ann", 7.0), ("B", "Cy", None)])]
    for case, events in spec:
        for act, who, cost in events:
            row = {"case:concept:name": case, "concept:name": act,
                   "time:timestamp": ts, "org:resource": who}
            if with_cost:
                row["cost"] = cost
            rows.append(row)
            ts += pd.Timedelta(minutes=5)
    return pd.DataFrame(rows)


class TestPerformers:

    def test_performers_by_activity_most_frequent_first_then_by_name(self):
        """Each activity's performers: count descending, ties by name."""
        stats = compute_performance_stats(_performer_log(with_cost=False))
        assert list(stats.performers_by_activity["A"].items()) == [
            ("Bob", 2), ("Ann", 1)]
        assert list(stats.performers_by_activity["B"].items()) == [
            ("Ann", 1), ("Bob", 1), ("Cy", 1)]

    def test_performer_part_in_the_log_without_cost(self):
        """events, distinct cases, sorted activities; cost None without
        cost columns."""
        stats = compute_performance_stats(_performer_log(with_cost=False))
        assert stats.performers == {
            "Ann": {"events": 2, "cases": 2, "activities": ["A", "B"],
                    "cost": None},
            "Bob": {"events": 3, "cases": 2, "activities": ["A", "B"],
                    "cost": None},
            "Cy": {"events": 1, "cases": 1, "activities": ["B"],
                   "cost": None},
        }

    def test_performer_cost_sums_its_events_costs(self):
        """A performer's cost is the sum of its events' costs; None when
        none of its events has one."""
        stats = compute_performance_stats(_performer_log(),
                                          cost_columns=["cost"])
        assert stats.performers["Bob"]["cost"] == 20.0
        assert stats.performers["Ann"]["cost"] == 12.0
        assert stats.performers["Cy"]["cost"] is None

    @pytest.mark.parametrize("column", list(DEFAULT_RESOURCE_PRIORITY))
    def test_each_default_column_is_read_when_alone(self, column):
        """With no attribute named, any of the three default columns
        supplies the performer."""
        df = _log([(["A", "B"], 1)])
        df[column] = ["p1", "p2"]
        stats = compute_performance_stats(df)
        assert stats.performers_by_activity == {"A": {"p1": 1},
                                                "B": {"p2": 1}}

    def test_named_attribute_overrides_the_default_order(self):
        """A named column is read even when org:resource is present."""
        df = _log([(["A"], 1)])
        df["org:resource"] = ["res"]
        df["org:role"] = ["role"]
        stats = compute_performance_stats(df, resource_attribute="org:role")
        assert stats.performers_by_activity == {"A": {"role": 1}}

    @pytest.mark.parametrize("off", [False, ""])
    def test_false_or_empty_attribute_reads_no_performer(self, off):
        """False / "" read no performer, whatever the columns."""
        df = _log([(["A"], 1)])
        df["org:resource"] = ["res"]
        stats = compute_performance_stats(df, resource_attribute=off)
        assert stats.performers_by_activity == {}
        assert stats.performers == {}

    def test_resource_priority_forms(self):
        """None → default order, False/"" → none, str → [str],
        sequence → as given minus empty names."""
        assert _resource_priority(None) == list(DEFAULT_RESOURCE_PRIORITY)
        assert _resource_priority(False) == []
        assert _resource_priority("") == []
        assert _resource_priority("who") == ["who"]
        assert _resource_priority(["a", "", "b"]) == ["a", "b"]


# ===========================================================================
# Sample-count rules of the time aggregates
# ===========================================================================

def _two_case_interval_log():
    """Two cases A→B with distinct service, waiting and sojourn times
    and a cost per event (minutes from midnight below).

    case c1: A 0→1,  B 2→4     cost A 10, B 3
    case c2: A 60→61, B 65→70  cost A 10, B 7
    """
    base = pd.Timestamp("2026-01-01")

    def t(m):
        return base + pd.Timedelta(minutes=m)

    rows = [
        ("c1", "A", 0, 1, 10.0), ("c1", "B", 2, 4, 3.0),
        ("c2", "A", 60, 61, 10.0), ("c2", "B", 65, 70, 7.0),
    ]
    return pd.DataFrame([
        {"case:concept:name": c, "concept:name": a,
         "start_timestamp": t(s), "time:timestamp": t(e), "cost": cost}
        for c, a, s, e, cost in rows])


def _p(values, q):
    """Linear-interpolation percentile (pandas / numpy default)."""
    v = sorted(values)
    pos = (len(v) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


class TestSampleCounts:

    def test_sojourn_std_and_p95_with_two_samples(self):
        """B has two sojourn samples (3 and 9 min): sample std and the
        interpolated 95th percentile are reported."""
        stats = compute_performance_stats(_two_case_interval_log())
        b = stats.activity["B"]
        samples = [180.0, 540.0]
        assert b["sojourn_std_time"] == pytest.approx(
            statistics.stdev(samples))
        assert b["sojourn_p95_time"] == pytest.approx(_p(samples, 0.95))
        assert b["sojourn_p90_time"] == pytest.approx(_p(samples, 0.9))

    def test_sojourn_std_omitted_below_two_samples(self):
        """One sojourn sample: std omitted, the other aggregates kept."""
        stats = compute_performance_stats(
            _log([(["A", "B", "C"], 1)], gap_minutes=4))
        c = stats.activity["C"]
        assert "sojourn_std_time" not in c
        assert c["sojourn_p95_time"] == 240.0
        assert c["sojourn_mean_time"] == 240.0

    def test_pair_std_with_two_samples(self):
        """A→B waits 1 and 4 min: the pair's sample std is reported."""
        stats = compute_performance_stats(_two_case_interval_log())
        ab = stats.pairs[("A", "B")]
        assert ab["std_time"] == pytest.approx(statistics.stdev([60.0, 240.0]))
        assert ab["p95_time"] == pytest.approx(_p([60.0, 240.0], 0.95))

    def test_pair_std_omitted_with_one_sample(self):
        """A pair observed once has no std."""
        stats = compute_performance_stats(_log([(["A", "B"], 1)]))
        assert "std_time" not in stats.pairs[("A", "B")]
        assert stats.pairs[("A", "B")]["mean_time"] == 600.0


# ===========================================================================
# Display labels of every time and cost metric
# ===========================================================================

_TIME_METRICS = ["mean_time", "median_time", "min_time", "max_time",
                 "std_time", "p90_time", "p95_time", "total_time"]
_SOJOURN_METRICS = ["sojourn_" + m for m in _TIME_METRICS]
_COST_METRICS = ["cost_mean", "cost_median", "cost_min", "cost_max",
                 "cost_std", "cost_p90", "cost_p95", "cost_total"]
_TIME_LABELS = ["avg", "med", "min", "max", "sd", "p90", "p95", "sum"]


def _labels(text):
    """The label of each ``label value`` part of an overlay text."""
    return [part.rsplit(" ", 1)[0] for part in text.split(" · ")]


class TestMetricLabels:

    @pytest.fixture
    def annotated(self):
        ucm = convert_to_ucm(_seq(_leaf("A"), _leaf("B")))
        annotate_performance(
            ucm, _two_case_interval_log(),
            node_metrics=_TIME_METRICS + _SOJOURN_METRICS + _COST_METRICS,
            edge_metrics=_TIME_METRICS,
            parameters={"cost_columns": ["cost"]},
        )
        return ucm

    def test_node_overlay_labels_every_time_and_cost_metric(self, annotated):
        """Service, sojourn and cost aggregates each carry their label."""
        text = _md(_resp_node(annotated, "B"))[PERF_KEY]
        assert _labels(text) == (
            _TIME_LABELS
            + ["soj " + x for x in _TIME_LABELS]
            + ["cost " + x for x in _TIME_LABELS])

    def test_every_time_and_cost_metric_is_written_as_metadata(self, annotated):
        """Every available metric gets its own perf_<metric> line."""
        md = _md(_resp_node(annotated, "B"))
        for m in _TIME_METRICS + _SOJOURN_METRICS + _COST_METRICS:
            assert f"perf_{m}" in md, m
        assert md["perf_cost_total"] == "10.00"
        assert md["perf_mean_time"] == _format_duration(210.0)

    def test_edge_overlay_labels_every_waiting_time_metric(self, annotated):
        """A single-pair segment shows all eight waiting-time aggregates,
        std and percentiles included (§3.2)."""
        a = _resp_node(annotated, "A")
        md = _md(a)
        assert _labels(md[f"{PERF_KEY}_branch0"]) == _TIME_LABELS
        for m in _TIME_METRICS:
            assert f"perf_branch0_{m}" in md, m
        assert md["perf_branch0_std_time"] == _format_duration(
            statistics.stdev([60.0, 240.0]))


# ===========================================================================
# Segment attribution: the walks (§3.1)
# ===========================================================================

class _Map:
    """A hand-built single map with named activities."""

    def __init__(self):
        self.ucm = UCM(name="T")
        self.m = self.ucm.add_map(name="M")

    def resp(self, name):
        return self.m.add_node(UCM.RespRef(
            resp_def=self.ucm.get_or_add_responsibility(name)))

    def node(self, cls, **kw):
        return self.m.add_node(cls(**kw))

    def arc(self, a, b):
        return self.m.add_connection(a, b)

    def resolver(self):
        return _SegmentResolver(self.ucm)


class TestForwardWalk:

    def test_fans_out_over_every_fork_branch(self):
        """Forward of a fork: the activities of all branches."""
        g = _Map()
        a, f = g.resp("A"), g.node(UCM.OrFork)
        arc = g.arc(a, f)
        g.arc(f, g.resp("X"))
        g.arc(f, g.resp("Y"))
        assert g.resolver().next_activities(arc) == {"X", "Y"}

    def test_join_reached_twice_does_not_end_the_walk(self):
        """Two routes into one join: visited once, the walk goes on."""
        g = _Map()
        a, f = g.resp("A"), g.node(UCM.OrFork)
        arc = g.arc(a, f)
        g.arc(f, g.resp("X"))
        p, q, j = g.node(UCM.EmptyPoint), g.node(UCM.EmptyPoint), \
            g.node(UCM.OrJoin)
        g.arc(f, p)
        g.arc(f, q)
        g.arc(p, j)
        g.arc(q, j)
        g.arc(j, g.resp("Y"))
        assert g.resolver().next_activities(arc) == {"X", "Y"}

    def test_root_end_point_ends_only_its_branch(self):
        """A branch reaching a root end point adds nothing; the others
        still count."""
        g = _Map()
        a, f = g.resp("A"), g.node(UCM.OrFork)
        arc = g.arc(a, f)
        g.arc(f, g.resp("X"))
        g.arc(f, g.node(UCM.EndPoint))
        assert g.resolver().next_activities(arc) == {"X"}

    def test_dynamic_stub_ends_only_its_branch(self):
        """A dynamic stub stops its branch; the others still count."""
        g = _Map()
        a, f = g.resp("A"), g.node(UCM.OrFork)
        arc = g.arc(a, f)
        g.arc(f, g.resp("X"))
        g.arc(f, g.node(UCM.Stub, dynamic=True))
        assert g.resolver().next_activities(arc) == {"X"}


class TestBackwardWalk:

    def test_fans_out_over_every_join_branch(self):
        """Backward of a join: the activities of all branches."""
        g = _Map()
        j = g.node(UCM.OrJoin)
        g.arc(g.resp("X"), j)
        g.arc(g.resp("Y"), j)
        arc = g.arc(j, g.resp("B"))
        assert g.resolver().prev_activities(arc) == {"X", "Y"}

    def test_fork_reached_twice_does_not_end_the_walk(self):
        """Two routes back to one fork: visited once, the walk goes on."""
        g = _Map()
        y, fk = g.resp("Y"), g.node(UCM.OrFork)
        p, q = g.node(UCM.EmptyPoint), g.node(UCM.EmptyPoint)
        g.arc(y, fk)
        g.arc(fk, p)
        g.arc(fk, q)
        j = g.node(UCM.OrJoin)
        g.arc(g.resp("X"), j)
        g.arc(p, j)
        g.arc(q, j)
        arc = g.arc(j, g.resp("B"))
        assert g.resolver().prev_activities(arc) == {"X", "Y"}

    def test_root_start_point_ends_only_its_branch(self):
        """A branch reaching a root start point adds nothing; the
        others still count."""
        g = _Map()
        j = g.node(UCM.OrJoin)
        g.arc(g.resp("X"), j)
        g.arc(g.node(UCM.StartPoint), j)
        arc = g.arc(j, g.resp("B"))
        assert g.resolver().prev_activities(arc) == {"X"}

    def test_dynamic_stub_ends_only_its_branch(self):
        """A dynamic stub stops its branch; the others still count."""
        g = _Map()
        j = g.node(UCM.OrJoin)
        g.arc(g.resp("X"), j)
        g.arc(g.node(UCM.Stub, dynamic=True), j)
        arc = g.arc(j, g.resp("B"))
        assert g.resolver().prev_activities(arc) == {"X"}


def _stub_model(dynamic=False, extra_binding=False):
    """Root: S → A → [stub] → D → E; plug-in: PS → B → C → PE, bound
    to the stub's in- and out-arc."""
    ucm = UCM(name="Stubbed")
    root = ucm.add_map(name="Root")
    plug = ucm.add_map(name="Plug")

    def resp(m, name):
        return m.add_node(UCM.RespRef(
            resp_def=ucm.get_or_add_responsibility(name)))

    s = root.add_node(UCM.StartPoint(name="S"))
    a = resp(root, "A")
    stub = root.add_node(UCM.Stub(name="ST", dynamic=dynamic))
    d = resp(root, "D")
    e = root.add_node(UCM.EndPoint(name="E"))
    root.add_connection(s, a)
    a_in = root.add_connection(a, stub)
    out_d = root.add_connection(stub, d)
    root.add_connection(d, e)

    ps = plug.add_node(UCM.StartPoint(name="PS"))
    b, c = resp(plug, "B"), resp(plug, "C")
    pe = plug.add_node(UCM.EndPoint(name="PE"))
    ps_b = plug.add_connection(ps, b)
    plug.add_connection(b, c)
    c_pe = plug.add_connection(c, pe)

    binding = UCM.PluginBinding(stub=stub, plugin=plug)
    binding.add_in(parent_connection=a_in, plugin_start=ps)
    binding.add_out(plugin_end=pe, parent_connection=out_d)
    stub.bindings.append(binding)
    if extra_binding:
        stub.bindings.append(UCM.PluginBinding(stub=stub, plugin=plug))
    arcs = {"A>stub": a_in, "stub>D": out_d, "PS>B": ps_b, "C>PE": c_pe}
    return ucm, arcs, {"A": a, "stub": stub, "PS": ps, "C": c}


class TestStaticStubs:

    def test_walks_follow_a_static_single_binding_stub(self):
        """Forward into the plug-in and back out of it, both ways."""
        ucm, arcs, _ = _stub_model()
        r = _SegmentResolver(ucm)
        assert r.next_activities(arcs["A>stub"]) == {"B"}
        assert r.prev_activities(arcs["stub>D"]) == {"C"}
        assert r.prev_activities(arcs["PS>B"]) == {"A"}
        assert r.next_activities(arcs["C>PE"]) == {"D"}

    @pytest.mark.parametrize("dynamic,extra", [(True, False), (False, True)])
    def test_dynamic_or_multi_binding_stub_stops_the_walk(self, dynamic,
                                                          extra):
        """A dynamic stub, or one with several bindings, is ambiguous:
        the walk into it finds nothing."""
        ucm, arcs, _ = _stub_model(dynamic=dynamic, extra_binding=extra)
        r = _SegmentResolver(ucm)
        assert r.next_activities(arcs["A>stub"]) == set()
        assert r.prev_activities(arcs["stub>D"]) == set()

    def test_edge_statistics_cross_the_stub_boundary(self):
        """Each arc touching the stub or the plug-in's boundary is
        annotated with the pair across the boundary."""
        ucm, _, nodes = _stub_model()
        df = _log([(["A", "B", "C", "D"], 2)], gap_minutes=1)
        df.loc[df["concept:name"] == "D", "time:timestamp"] += \
            pd.Timedelta(minutes=2)                      # C→D waits 3 min
        annotate_performance(ucm, df, node_metrics=[], edge_metrics=[])
        assert _md(nodes["A"])["perf_branch0_mean_time"] == "1.0m"   # A→B
        assert _md(nodes["PS"])["perf_branch0_mean_time"] == "1.0m"  # A→B
        assert _md(nodes["C"])["perf_branch0_mean_time"] == "3.0m"   # C→D
        assert _md(nodes["stub"])["perf_branch0_mean_time"] == "3.0m"
        for n in nodes.values():
            assert _md(n)["perf_branch0_frequency"] == "2"


# ===========================================================================
# annotate_performance: segments, forks, defaults, parameters, errors
# ===========================================================================

def _xor_ucm():
    return convert_to_ucm(_seq(_leaf("A"), _xor(_leaf("B"), _leaf("C")),
                               _leaf("D")))


_XOR_LOG = [(["A", "B", "D"], 6), (["A", "C", "D"], 4)]


class TestAnnotate:

    def test_default_metrics_are_frequencies(self):
        """By default nodes and edges show the frequency; the segment
        into a fork sums its branches."""
        ucm = _xor_ucm()
        annotate_performance(ucm, _log(_XOR_LOG))
        a = _md(_resp_node(ucm, "A"))
        assert a[PERF_KEY] == "n=10"
        assert a[f"{PERF_KEY}_branch0"] == "10"
        assert a["perf_branch0_frequency"] == "10"
        fork = _md(_first(ucm, UCM.OrFork))
        assert {fork[f"{PERF_KEY}_branch0"],
                fork[f"{PERF_KEY}_branch1"]} == {"6", "4"}

    def test_multi_pair_segment_drops_case_frequency(self):
        """A→fork spans (A,B) and (A,C): frequency summed, case frequency
        and relative frequency absent (§3.2)."""
        ucm = _xor_ucm()
        annotate_performance(ucm, _log(_XOR_LOG))
        a = _md(_resp_node(ucm, "A"))
        assert "perf_branch0_case_frequency" not in a
        assert "perf_branch0_relative_frequency" not in a
        b = _md(_resp_node(ucm, "B"))
        assert b["perf_branch0_case_frequency"] == "6"

    def test_activity_missing_from_the_log_does_not_stop_annotation(self):
        """A model activity the log lacks is skipped; later ones are
        still annotated."""
        g = _Map()
        s, x, a, e = (g.node(UCM.StartPoint), g.resp("X"), g.resp("A"),
                      g.node(UCM.EndPoint))
        g.arc(s, x)
        g.arc(x, a)
        g.arc(a, e)
        annotate_performance(g.ucm, _log([(["A"], 3)]))
        assert _md(a)[PERF_KEY] == "n=3"
        assert PERF_KEY not in _md(x)

    def test_and_fork_branch_case_frequency_is_the_inflow(self):
        """§3.4: on every AND-fork branch, frequency and case_frequency
        are the fork's inflow."""
        ucm = convert_to_ucm(_seq(_leaf("A"), _par(_leaf("B"), _leaf("C")),
                                  _leaf("D")))
        annotate_performance(ucm, _log([(["A", "B", "C", "D"], 6),
                                        (["A", "C", "B", "D"], 4)]))
        fork = _md(_first(ucm, UCM.AndFork))
        for i in (0, 1):
            assert fork[f"perf_branch{i}_frequency"] == "10"
            assert fork[f"perf_branch{i}_case_frequency"] == "10"

    def test_parameters_name_the_log_columns(self):
        """``parameters`` maps case, activity, timestamps and performer
        to the log's own column names."""
        base = pd.Timestamp("2026-01-01")
        df = pd.DataFrame([
            {"case": "c1", "act": "A", "st": base,
             "ts": base + pd.Timedelta(minutes=2), "who": "Ann"},
            {"case": "c1", "act": "B", "st": base + pd.Timedelta(minutes=3),
             "ts": base + pd.Timedelta(minutes=4), "who": "Bob"},
        ])
        ucm = convert_to_ucm(_seq(_leaf("A"), _leaf("B")))
        annotate_performance(ucm, df, parameters={
            "case_id_col": "case", "activity_col": "act",
            "timestamp_col": "ts", "start_timestamp_col": "st",
            "resource_attribute": "who"})
        a = _md(_resp_node(ucm, "A"))
        assert a["perf_frequency"] == "1"
        assert a["perf_mean_time"] == "2.0m"
        assert a["perf_performer"].startswith("Ann ")

    def test_unknown_metrics_and_missing_input_are_explained(self):
        """The errors name the bad metric, the allowed ones, or the
        missing input."""
        with pytest.raises(ValueError, match=r"^Unknown node metric 'bogus'; "
                                             r"expected one of \("):
            annotate_performance(_xor_ucm(), _log(_XOR_LOG),
                                 node_metrics=["bogus"])
        with pytest.raises(ValueError, match=r"^Unknown edge metric 'nope'; "
                                             r"expected one of \("):
            annotate_performance(_xor_ucm(), _log(_XOR_LOG),
                                 edge_metrics=["nope"])
        with pytest.raises(ValueError,
                           match=r"^annotate_performance needs a log or "
                                 r"stats$"):
            annotate_performance(_xor_ucm())


# ===========================================================================
# Re-annotation strips only the overlay's own metadata
# ===========================================================================

class TestStripping:

    def test_is_perf_metadata(self):
        """_perf, _perf_*, perf_* are the overlay's; nothing else is."""
        assert _is_perf_metadata("_perf")
        assert _is_perf_metadata("_perf_branch3")
        assert _is_perf_metadata("perf_mean_time")
        assert not _is_perf_metadata("_perfume")
        assert not _is_perf_metadata("performer")
        assert not _is_perf_metadata("note")

    def test_reannotation_strips_nodes_connections_and_component_refs(self):
        """Stale overlay metadata goes from nodes, connections and
        component refs; any other metadata stays."""
        ucm = convert_to_ucm(_seq(_leaf("A"), _leaf("B")))
        m = ucm.maps[0]
        a = _resp_node(ucm, "A")
        conn = a.succ_connections[0]
        cr = m.add_component_ref(ucm.get_or_add_component("Team"))
        for el in (a, conn, cr):
            el.add_metadata("_perf_branch7", "stale")
            el.add_metadata("perf_old", "stale")
            el.add_metadata("note", "keep")
        annotate_performance(ucm, _log([(["A", "B"], 2)]))
        assert [(md.name, md.value) for md in conn.metadata] == [
            ("note", "keep")]
        assert [(md.name, md.value) for md in cr.metadata] == [
            ("note", "keep")]
        assert "stale" not in [md.value for md in a.metadata]
        assert ("note", "keep") in [(md.name, md.value) for md in a.metadata]

    def test_reannotating_performers_does_not_duplicate(self):
        """A component's performer lines are replaced, not appended."""
        ucm = convert_to_ucm(_seq(_leaf("A"), _leaf("B")))
        cr = ucm.maps[0].add_component_ref(ucm.get_or_add_component("Bob"))
        df = _log([(["A", "B"], 2)])
        df["org:resource"] = "Bob"
        annotate_performance(ucm, df)
        annotate_performance(ucm, df)
        names = [md.name for md in cr.metadata]
        assert names.count("perf_events") == 1
        assert _md(cr)["perf_events"].startswith("4 ")
        a = _resp_node(ucm, "A")
        assert [md.name for md in a.metadata].count(
            f"{PERF_KEY}_branch0") == 1


# ===========================================================================
# Traversal metrics on the model (§9)
# ===========================================================================

def _skip_tree():
    return _seq(_leaf("A"), _xor(T(), _leaf("B")))


_SKIP_TRACES = [["A", "B"]] * 3 + [["A"]] * 9


def _skip_df():
    rows = []
    for i, acts in enumerate(_SKIP_TRACES):
        for j, a in enumerate(acts):
            rows.append({"case:concept:name": f"c{i}", "concept:name": a,
                         "time:timestamp": pd.Timestamp("2024-01-01")
                         + pd.Timedelta(hours=j)})
    return pd.DataFrame(rows)


class TestTraversalMetrics:

    def test_counts_and_shares_reach_the_model(self):
        """Activity and branch traversal counts; a silent skip, with no
        directly-follows pair, still gets its count and share."""
        tree = _skip_tree()
        ucm = convert_to_ucm(tree)
        stats = tv.compute_traversal_stats(tree, _SKIP_TRACES, repair=False)
        perf = compute_performance_stats(_skip_df())
        annotate_performance(
            ucm, stats=perf,
            node_metrics=["traversal_frequency"],
            edge_metrics=["traversal_frequency", "traversal_percentage"],
            traversal=stats, tree=tree)
        a = _md(_resp_node(ucm, "A"))
        assert a["perf_traversal_frequency"] == "12"
        assert a[PERF_KEY] == "n=12"
        fork = _md(_first(ucm, UCM.OrFork))
        branches = sorted(
            (fork[f"perf_branch{i}_traversal_frequency"],
             fork[f"perf_branch{i}_traversal_percentage"]) for i in (0, 1))
        assert branches == [("3", "25% of 12"), ("9", "75% of 12")]
        # The shared statistics are not mutated by the join.
        assert "traversal_frequency" not in perf.activity["A"]

    def test_tree_without_counts_adds_no_traversal_metric(self):
        """A tree alone (no traversal stats) changes nothing."""
        tree = _skip_tree()
        ucm = convert_to_ucm(tree)
        annotate_performance(ucm, _skip_df(), tree=tree)
        names = {md.name for m in ucm.maps for n in m.nodes
                 for md in n.metadata}
        assert not any("traversal" in x for x in names)
        assert "perf_frequency" in names

    def test_counts_without_tree_add_no_traversal_metric(self):
        """Traversal stats alone (no tree) change nothing."""
        tree = _skip_tree()
        ucm = convert_to_ucm(tree)
        stats = tv.compute_traversal_stats(tree, _SKIP_TRACES, repair=False)
        annotate_performance(ucm, _skip_df(), traversal=stats)
        names = {md.name for m in ucm.maps for n in m.nodes
                 for md in n.metadata}
        assert not any("traversal" in x for x in names)
