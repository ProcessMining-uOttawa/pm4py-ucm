"""The model's hover text (``svg.perf_tooltips``): what an activity, an
arc, a fork, a component and a stub say on hover, built from the overlay's
``perf_*`` metadata.

One small log drives everything: six cases ``▶ start → A → (B | C) → D →
■ end`` with performers (``sys``, ``Ann``, ``Bob``), a cost column, and
the artificial start / end activities many logs carry — the first event of
a case has no sojourn time, the last one here has a zero one, and both
must read sensibly rather than break anything.
"""
import shutil

import pandas as pd
import pytest

pm4py = pytest.importorskip("pm4py")

import pm4py_ucm  # noqa: E402
from pm4py_ucm.visualization.ucm import svg as S  # noqa: E402

_T0 = pd.Timestamp("2026-01-01")


def _log():
    rows = []
    for k in range(6):
        cid = f"c{k}"
        mid = "B" if k < 4 else "C"
        seq = [("▶ start", "sys", 0, 0.0),
               ("A", "Ann" if k < 5 else "Bob", 1, 10.0),
               (mid, "Bob", 2, 5.0 if mid == "B" else 7.0),
               ("D", "Ann", 3, 1.0),
               ("■ end", "sys", 3, 0.0)]
        for a, r, h, c in seq:
            rows.append({"case:concept:name": cid, "concept:name": a,
                         "org:resource": r,
                         "time:timestamp": _T0 + pd.Timedelta(hours=h + 24 * k),
                         "Cost": c})
    return pd.DataFrame(rows)


def _annotated(decomposed=False, currency="CAD"):
    log = _log()
    params = {}
    if decomposed:
        params["decomposition"] = {
            "on_root_sequence": True, "on_parallel": False, "on_loop": False,
            "max_leaves_per_map": 1000, "min_leaves_to_decompose": 1,
            "balance_ratio": 0.0}
    ucm = pm4py_ucm.discover_ucm_inductive(log, parameters=params)
    pm4py_ucm.annotate_performance(
        ucm, log, node_metrics=["frequency"], edge_metrics=["frequency"],
        parameters={"cost_columns": ["Cost"]})
    tips = S.perf_tooltips(ucm, currency)
    return ucm, {t.split("\n")[0]: t for t in tips.values()}, list(tips.values())


@pytest.fixture(scope="module")
def flat():
    return _annotated()


def test_activity_lines_counts_time_cost_performer(flat):
    _, by_name, _ = flat
    a = by_name["A"].split("\n")
    assert a[1] == "6 executions · in 6 cases"
    assert a[2] == "sojourn time: mean 1.0h · median 1.0h · P90 1.0h · total 6.0h"
    assert a[3] == "cost (CAD): mean 10.00 · median 10.00 · P90 10.00 · total 60.00"
    assert a[4] == "performer: Ann 83% (5 of 6) · 1 other: Bob 17%"
    assert by_name["D"].split("\n")[-1] == "performer: Ann 100% (6 of 6)"


def test_artificial_start_and_end_activities(flat):
    """A case's first event has no sojourn time, so no line; an end event
    at the same instant as its predecessor has a zero one, shown as such."""
    _, by_name, _ = flat
    start = by_name["▶ start"].split("\n")
    assert start[1] == "6 executions · in 6 cases"
    assert not any(l.startswith("sojourn") for l in start)
    end = by_name["■ end"].split("\n")
    assert "sojourn time: mean 0s · median 0s · P90 0s · total 0s" in end


def test_fork_and_its_branches(flat):
    _, by_name, tips = flat
    fork = by_name["OR-fork"].split("\n")
    assert fork[1] == "2 branches · branch 1: 2 (33%) · branch 2: 4 (67%)"
    arcs = [t for t in tips if "of the fork" in t]
    assert any(t.startswith("4 times directly followed (67% of the fork)\n"
                            "waiting time: mean 1.0h · median 1.0h") for t in arcs)


def test_merged_arc_says_why_median_is_missing(flat):
    _, _, tips = flat
    merged = [t for t in tips if "do not combine" in t]
    assert merged and all("median" not in t.split("\n")[1] for t in merged)


def test_component_lines(flat):
    _, by_name, _ = flat
    bob = by_name["Bob"].split("\n")
    assert bob[1] == "events: 7 (23.3% of the log's events)"
    assert bob[2] == "cases: 6 cases (100%)"
    assert bob[3] == "activities: owns 2 activities · also performs 1 other (A)"
    assert bob[4] == "cost (CAD): 44.00 (44.0% of the log's cost)"
    assert by_name["Ann"].split("\n")[3] == "activities: owns 2 activities"


def test_currency_label_is_optional():
    _, by_name, _ = _annotated(currency="")
    assert "cost: mean 10.00" in by_name["A"] and "(CAD)" not in by_name["A"]


def test_static_stubs_sum_their_plugin():
    ucm, _, tips = _annotated(decomposed=True)
    assert len(ucm.maps) > 1
    # A stub and the activity inside its plug-in share a name; key the
    # stubs by theirs.
    by_name = {t.split("\n")[0]: t for t in tips if "sub-process" in t}
    a = by_name["A"].split("\n")
    assert a[1] == "sub-process: 1 activity" and a[2] == "cases entering: 6"
    assert a[3] == "sojourn time inside: total 6.0h · per case 1.0h"
    assert a[4] == "cost (CAD) inside: total 60.00 · per case 10.00"
    both = next(t for n, t in by_name.items() if "sub-process: 2 activities" in t)
    assert "cases entering: 6" in both and "total 34.00 · per case 5.67" in both


def test_no_performer_lines_without_a_resource_attribute():
    log = _log()
    ucm = pm4py_ucm.discover_ucm_inductive(log, parameters={"resource_attribute": False})
    pm4py_ucm.annotate_performance(ucm, log, parameters={"resource_attribute": False})
    tips = S.perf_tooltips(ucm)
    assert tips and not any("performer:" in t for t in tips.values())


def test_titles_land_in_the_svg():
    if not shutil.which("dot"):
        pytest.skip("graphviz not on PATH")
    ucm, by_name, _ = _annotated()
    svg = S.model_to_svg(ucm, "bpmn", currency="CAD")
    assert "<title>A\n6 executions" in svg
    assert "<title>Bob\nevents: 7" in svg               # the component rectangle
    assert "<title>OR-fork\n2 branches" in svg
    assert "<title>PM4PyDiscovery</title>" not in svg


def test_component_hover_survives_the_jucm_round_trip(tmp_path):
    """The app renders from the .jucm it wrote, so a lane's numbers must
    travel with the file: metadata on a ComponentRef is written and read."""
    ucm, _, _ = _annotated()
    path = tmp_path / "m.jucm"
    pm4py_ucm.write_ucm(ucm, str(path))
    back = pm4py_ucm.read_ucm(str(path))
    by_name = {t.split("\n")[0]: t for t in S.perf_tooltips(back, "CAD").values()}
    assert by_name["Bob"].split("\n")[1] == "events: 7 (23.3% of the log's events)"
    assert "performer: Ann 83%" in by_name["A"]


def test_plain_jucm_output_is_unchanged_by_the_round_trip_hook(tmp_path):
    """A model without the overlay writes no <metadata> under contRefs."""
    log = _log()
    ucm = pm4py_ucm.discover_ucm_inductive(log)
    path = tmp_path / "plain.jucm"
    pm4py_ucm.write_ucm(ucm, str(path))
    text = path.read_text(encoding="utf-8")
    assert "<contRefs" in text
    import re
    assert not re.search(r"<contRefs[^>]*>\s*<metadata", text)


def test_dynamic_stub_splits_its_plugins():
    """A dynamic stub (a family umbrella's variation point) reports how the
    cases split between its plug-ins, from each plug-in's entry count."""
    from pm4py_ucm import UCM
    ucm, _, _ = _annotated(decomposed=True)
    stubs = [n for m in ucm.maps for n in m.nodes
             if isinstance(n, UCM.Stub) and n.name in ("B", "C")]
    assert len(stubs) == 2, [s.name for s in stubs]
    b, c = sorted(stubs, key=lambda s: s.name)
    # Turn B's stub into a dynamic one offering both plug-ins.
    b.dynamic = True
    b.bindings.append(UCM.PluginBinding(b, c.bindings[0].plugin))
    text = S._stub_hover(b)
    assert text.split("\n")[1] == "dynamic stub: 2 plug-ins"
    assert text.split("\n")[2] == "cases: B 67% (4) · C 33% (2)"


def test_and_fork_entry_count_is_not_doubled():
    """Every case takes every branch of an AND-fork, so a plug-in that
    opens on one is entered by the branch count, not their sum."""
    from pm4py_ucm import UCM
    rows = []
    for k in range(4):
        # P and Q in both orders, so the miner sees them as parallel.
        mid = (("P", 1), ("Q", 2)) if k % 2 == 0 else (("Q", 1), ("P", 2))
        for a, h in (("A", 0), *mid, ("Z", 3)):
            rows.append({"case:concept:name": f"c{k}", "concept:name": a,
                         "time:timestamp": _T0 + pd.Timedelta(hours=h + 24 * k)})
    log = pd.DataFrame(rows)
    ucm = pm4py_ucm.discover_ucm_inductive(log, parameters={
        "resource_attribute": False,
        "decomposition": {"on_root_sequence": True, "on_parallel": False,
                          "on_loop": False, "max_leaves_per_map": 1000,
                          "min_leaves_to_decompose": 1, "balance_ratio": 0.0}})
    pm4py_ucm.annotate_performance(ucm, log, parameters={"resource_attribute": False})
    assert any(isinstance(n, UCM.AndFork) for m in ucm.maps for n in m.nodes)
    stubs = {t.split("\n")[0]: t for t in S.perf_tooltips(ucm).values()
             if "sub-process" in t}
    par = next(t for n, t in stubs.items() if "2 activities" in t)
    assert "cases entering: 4" in par


def test_a_linked_stub_has_one_hover_with_its_navigation_line():
    """A stub's link wrapper used to carry its own xlink:title, which the
    browser showed instead of (app: as well as) the metrics. Now the
    navigation is the last line of the one box and the wrapper has none."""
    if not shutil.which("dot"):
        pytest.skip("graphviz not on PATH")
    ucm, _, _ = _annotated(decomposed=True)
    svg = S.model_to_svg(ucm, "bpmn", currency="CAD")
    assert "xlink:title" not in svg
    import re
    stub_titles = re.findall(r"<title>[^<]*sub-process: 1 activity[^<]*</title>", svg)
    assert stub_titles and all("click: Go to sub-map:" in t for t in stub_titles)
    assert "click: Back to parent map:" in svg
