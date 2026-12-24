"""What a comparison of two scenarios rests on (``algo.scenario_evidence``),
on logs small enough to know the answers, and scenario descriptions that name
no case."""
from __future__ import annotations

import pandas as pd
import pytest

pytest.importorskip("pm4py")

import pm4py_ucm  # noqa: E402
from pm4py_ucm.algo.cost import scenario_cases  # noqa: E402
from pm4py_ucm.algo.scenario_evidence import (  # noqa: E402
    DurationSummary,
    case_assignment,
    compare_scenarios,
    scenario_durations,
)

H = 3600.0


def make_log(cases):
    """``cases``: ``[(case id, activities, hours from first to last)]``."""
    rows = []
    for n, (case, acts, hours) in enumerate(cases):
        start = pd.Timestamp("2026-03-02 08:00", tz="UTC") + pd.Timedelta(
            days=n)
        for i, act in enumerate(acts):
            rows.append({
                "case:concept:name": case, "concept:name": act,
                "time:timestamp": start + pd.Timedelta(
                    hours=hours * i / (len(acts) - 1))})
    return pd.DataFrame(rows)


#: A (Check): 2 h and 4 h. B (Review): 5 h and 7 h, and one more step.
TWO_ROUTES = [
    ("c1", ["Register", "Check", "Close"], 2),
    ("c2", ["Register", "Check", "Close"], 4),
    ("c3", ["Register", "Review", "Sign", "Close"], 5),
    ("c4", ["Register", "Review", "Sign", "Close"], 7),
]


def evidence(log, **kwargs):
    ucm, clustering = pm4py_ucm.discover_scenarios(log, **kwargs)
    groups = scenario_cases(ucm, clustering)
    runs = {r.scenario: r for r in pm4py_ucm.traverse_all(ucm)}
    return ucm, clustering, groups, runs, scenario_durations(groups, log)


def named(groups, case):
    return next(n for n, ids in groups.items() if case in ids)


def test_medians_and_the_sign_of_the_difference():
    ucm, _c, groups, runs, dur = evidence(make_log(TWO_ROUTES))
    a, b = named(groups, "c1"), named(groups, "c3")
    ab = compare_scenarios(ucm, runs[a], runs[b], dur)
    assert (ab.a_duration.median_s, ab.b_duration.median_s) == (3 * H, 6 * H)
    assert ab.b_minus_a_s == 10_800
    ba = compare_scenarios(ucm, runs[b], runs[a], dur)
    assert ba.b_minus_a_s == -10_800
    assert (ba.a_only, ba.b_only) == (ab.b_only, ab.a_only)


def test_the_steps_that_differ_are_activities_with_their_model_ids(tmp_path):
    ucm, _c, groups, runs, dur = evidence(make_log(TWO_ROUTES))
    cmp = compare_scenarios(ucm, runs[named(groups, "c1")],
                            runs[named(groups, "c3")], dur)
    assert [s.activity for s in cmp.a_only] == ["Check"]
    assert [s.activity for s in cmp.b_only] == ["Review", "Sign"]
    assert [s.activity for s in cmp.both] == ["Register", "Close"]
    assert cmp.problems == []
    # The ids are those of the file a reviewer opens.
    path = tmp_path / "m.jucm"
    pm4py_ucm.write_ucm(ucm, str(path))
    import xml.etree.ElementTree as ET
    nodes = {n.get("id"): n for n in ET.parse(path).iter("nodes")}
    for step in cmp.a_only + cmp.b_only + cmp.both:
        node = nodes[str(step.element_id)]
        assert "RespRef" in "".join(node.attrib.values())


def test_a_loop_counter_is_not_a_step_but_an_activity_named_like_one_is():
    log = make_log([
        ("c1", ["Register", "Fix", "Close"], 2),
        ("c2", ["Register", "Fix", "Redo", "Fix", "Close"], 4),
        ("c3", ["Register", "decrement_stock", "Close"], 4),
    ])
    ucm, _c, groups, runs, dur = evidence(log)
    assert any(r.name.startswith("decrement_Loop") for r in
               ucm.responsibilities), "the log was to give a loop"
    seen = set()
    for other in ("c2", "c3"):
        cmp = compare_scenarios(ucm, runs[named(groups, "c1")],
                                runs[named(groups, other)], dur)
        seen |= {s.activity for s in cmp.a_only + cmp.b_only + cmp.both}
    assert seen == {"Register", "Fix", "Redo", "Close", "decrement_stock"}


def test_concurrent_orders_are_one_scenario():
    log = make_log([("c1", list("ABCD"), 2), ("c2", list("ACBD"), 2)])
    _u, clustering, groups, _r, dur = evidence(log)
    assert len(groups) == 1
    assert clustering.variants[0].sequence_variants == 2
    assert next(iter(dur.values())).cases == 2


def test_cases_the_model_does_not_fit_are_counted_apart():
    log = make_log([(f"c{i}", ["Register", "Check", "Close"], 2)
                    for i in range(40)]
                   + [("odd", ["Register", "Close"], 2)])
    _u, clustering, _g, _r, _d = evidence(log, parameters={
        "discovery_parameters": {"noise_threshold": 0.2}})
    got = case_assignment(clustering)
    assert (got.eligible, got.assigned, got.unassigned) == (41, 40, 1)
    assert got.undetermined == 0


def test_an_unknown_duration_is_unavailable_not_zero():
    log = make_log(TWO_ROUTES)
    ucm, _c, groups, runs, _d = evidence(log)
    log.loc[log["case:concept:name"].isin(["c1", "c2", "c3"]),
            "time:timestamp"] = pd.NaT
    dur = scenario_durations(groups, log)
    a, b = named(groups, "c1"), named(groups, "c3")
    assert (dur[a].cases, dur[a].measured, dur[a].median_s) == (2, 0, None)
    assert (dur[b].cases, dur[b].measured, dur[b].median_s) == (2, 1, 7 * H)
    assert compare_scenarios(ucm, runs[a], runs[b], dur).b_minus_a_s is None


def test_descriptions_can_leave_the_case_ids_out(tmp_path):
    log = make_log([(f"SENTINEL-{c}", acts, h) for c, acts, h in TWO_ROUTES])
    written = {}
    for flag in (True, False):
        ucm, _ = pm4py_ucm.discover_scenarios(log, describe_case_ids=flag)
        path = tmp_path / f"{flag}.jucm"
        pm4py_ucm.write_ucm(ucm, str(path))
        written[flag] = path.read_text(encoding="utf-8")
    # The default is unchanged: an analyst alone wants the ids.
    assert "Case IDs: SENTINEL-c1" in written[True]
    assert "SENTINEL" not in written[False]
    assert "Case IDs" not in written[False]
    assert "Frequency: 2 case(s)" in written[False]


def test_a_step_run_more_often_is_reported_apart():
    """Two runs of the same steps, one repeating a loop: nothing is
    exclusive, and that does not mean the same work."""
    ucm, _c, groups, runs, dur = evidence(make_log([
        ("c1", ["Open", "Work", "Close"], 2),
        ("c2", ["Open", "Work", "Work", "Close"], 3),
        ("c3", ["Open", "Work", "Work", "Close"], 3)]))
    a, b = named(groups, "c1"), named(groups, "c2")
    assert a != b
    cmp = compare_scenarios(ucm, runs[a], runs[b], dur)
    assert (cmp.a_only, cmp.b_only) == ([], [])
    assert [(s.activity, s.visits_a, s.visits_b) for s in cmp.repeated] == [
        ("Work", 1, 2)]


def test_case_ids_equal_as_text_are_refused():
    log = make_log(TWO_ROUTES)
    log["case:concept:name"] = log["case:concept:name"].map(
        {"c1": 1, "c2": "1", "c3": 3, "c4": 4})
    with pytest.raises(ValueError, match="same once written as text"):
        scenario_durations({"x": ["1"]}, log)


class Node:
    """A process tree written by hand, so that no miner decides its loop."""

    def __init__(self, label=None, operator=None, children=()):
        self.label, self.operator, self.children = label, operator, children


@pytest.mark.parametrize("split", [False, True], ids=["flat", "maps"])
@pytest.mark.parametrize("name", ["decrement_stock", "decrement_Loop_Work"])
def test_an_activity_named_like_a_loop_counter_stays_itself(split, name):
    """The synthesis counts a loop with a responsibility ``decrement_<loop>``.
    An activity of that very name used to share its definition: the counter
    went down twice a turn, and the activity left the comparison."""
    from pm4py_ucm.algo.discovery.scenarios import synthesis
    from pm4py_ucm.algo.discovery.variants import clustering, parses
    from pm4py_ucm.objects.ucm.conversion import from_process_tree

    body = Node(operator="->", children=(Node("Work"), Node(name)))
    tree = Node(operator="->", children=(
        Node("Open"), Node(operator="*", children=(body, Node())),
        Node("End")))
    rows = [(str(n), ["Open", *["Work", name] * n, "End"]) for n in (1, 2)]
    ucm = from_process_tree.apply(tree, {"decomposition": (
        {"min_leaves_to_decompose": 2, "on_loop": True} if split else "off")})
    assert (len(ucm.maps) > 1) is split
    parsed = parses.build(rows, tree)
    grouped = clustering.cluster(rows, tree, parses=parsed)
    group = synthesis.synthesize_scenarios(
        ucm, tree, grouped, parses=parsed, describe_case_ids=False)
    runs = {r.scenario: r for r in pm4py_ucm.traverse_all(ucm)}
    of_case = {v.case_ids[0]: runs[s.name]
               for s, v in zip(group.scenarios, grouped.variants)}
    none = {n: DurationSummary(1, 0, None) for n in runs}
    cmp = compare_scenarios(ucm, of_case["1"], of_case["2"], none)
    assert cmp.problems == []
    assert of_case["2"].responsibilities.count("Work") == 2
    assert {s.activity: (s.visits_a, s.visits_b) for s in cmp.repeated} == {
        "Work": (1, 2), name: (1, 2)}
    (real,) = [r for r in ucm.responsibilities if r.name == name]
    assert not real.expression
