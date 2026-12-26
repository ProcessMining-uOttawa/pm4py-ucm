"""``check_redesign``: the routes a model allows, against the language of the
process tree it was made from, and rules on a changed model."""
import itertools

import pytest

pytest.importorskip("pm4py")

from pm4py.objects.process_tree.utils.generic import parse  # noqa: E402

import pm4py_ucm  # noqa: E402
from pm4py_ucm.algo import redesign as R  # noqa: E402

CLAIM = "->('File', +('Check', 'Assess'), X('Approve', 'Reject'), 'Close')"


def model(tree, **kw):
    return pm4py_ucm.convert_to_ucm(parse(tree), **kw)


def route(ucm, *activities, others=False, without=()):
    return R.find_route(ucm, R.RouteRule(
        "r", R.REQUIRED, activities, others, tuple(without)))


def language(node, loops=2):
    """Every trace of a process tree, its loops taken at most ``loops``
    times: an independent reading of the same process."""
    kids = [language(k, loops) for k in node.children or ()]
    if not kids:
        return {(node.label,)} if node.label else {()}
    kind = node.operator.name
    if kind == "SEQUENCE":
        return {sum(p, ()) for p in itertools.product(*kids)}
    if kind == "XOR":
        return set().union(*kids)
    if kind == "PARALLEL":
        out = {()}
        for k in kids:
            out = {m for a in out for b in k for m in shuffles(a, b)}
        return out
    out, done = set(kids[0]), set(kids[0])
    for _ in range(loops):
        done = {a + r + b for a in done for r in kids[1] for b in kids[0]}
        out |= done
    return out


def shuffles(a, b):
    if not a or not b:
        return {a + b}
    return {(a[0],) + r for r in shuffles(a[1:], b)} | {
        (b[0],) + r for r in shuffles(a, b[1:])}


@pytest.mark.parametrize("tree", [
    "->('A', X('B', tau), 'C')", "+('A', ->('B', 'C'))",
    "*('A', 'B')", "->('A', *(X('B', 'C'), tau))",
    "+(X('A', 'B'), *('C', tau))", "->(X('A', ->('B', 'C')), +('A', 'C'))"])
@pytest.mark.parametrize("decomposed", [False, True])
def test_the_routes_are_those_of_the_tree(tree, decomposed):
    """Every sequence of up to four activities, in or out."""
    ucm = model(tree, **({"decomposition": {
        "max_leaves_per_map": 2, "min_leaves_to_decompose": 2}}
        if decomposed else {}))
    allowed = language(parse(tree), loops=4)
    for n in range(1, 5):
        for trace in itertools.product("ABC", repeat=n):
            got = route(ucm, *trace)
            assert (got.answer == R.POSSIBLE) == (trace in allowed), trace
            assert got.answer != R.UNKNOWN
            if got.answer == R.POSSIBLE:
                assert tuple(got.run) == trace


def test_a_route_goes_through_the_stubs():
    ucm = model(CLAIM, decomposition={"max_leaves_per_map": 2,
                                      "min_leaves_to_decompose": 2})
    assert len(ucm.maps) > 1
    assert route(ucm, "File", "Check", "Assess", "Reject",
                 "Close").answer == R.POSSIBLE
    assert route(ucm, "File", "Check", "Reject",
                 "Close").answer == R.IMPOSSIBLE


def test_part_of_a_route_and_what_must_come_before():
    ucm = model(CLAIM)
    assert route(ucm, "File", "Close", others=True).answer == R.POSSIBLE
    assert route(ucm, "Close", "File", others=True).answer == R.IMPOSSIBLE
    assert route(ucm, "Assess", "Check", others=True).answer == R.POSSIBLE
    assert route(ucm, "Approve", others=True,
                 without=["Check"]).answer == R.IMPOSSIBLE
    assert route(ucm, "Assess", others=True,
                 without=["Check"]).answer == R.POSSIBLE
    # What comes after does not matter.
    assert route(ucm, "File", others=True,
                 without=["Check"]).answer == R.POSSIBLE


RULES = [
    R.RouteRule("rejection", R.REQUIRED,
                ("File", "Assess", "Check", "Reject", "Close"),
                decided_by="owner"),
    R.RouteRule("approved unchecked", R.FORBIDDEN, ("Approve",), True,
                ("Check",), "fraud", "owner", "2026-12-25"),
    R.RouteRule("approval", R.PERMITTED, ("Approve",), True)]


def verdicts(changed, **kw):
    got = R.check_redesign(changed, RULES, present=model(CLAIM), **kw)
    return got, [r.verdict for r in got.results]


def test_a_redesign_that_keeps_the_rules_and_two_that_break_them():
    # Check first, then assess: a tighter order of the same steps.
    same, ok = verdicts(model(CLAIM))
    assert ok == [R.PASSES, R.PASSES, R.NOT_JUDGED]
    assert (same.removed, same.added) == ([], [])
    # The rejection is gone.
    gone, bad = verdicts(model(
        "->('File', +('Check', 'Assess'), X('Approve', tau), 'Close', "
        "X('Reject', tau))"))
    assert bad == [R.FAILS, R.PASSES, R.NOT_JUDGED]
    assert gone.results[0].present.answer == R.POSSIBLE
    # The check can be skipped.
    skip, bad = verdicts(model(
        "->('File', +(X('Check', tau), 'Assess'), X('Approve', 'Reject'), "
        "'Close')"))
    assert bad == [R.PASSES, R.FAILS, R.NOT_JUDGED]
    run = skip.results[1].changed.run
    assert "Approve" in run and "Check" not in run
    assert skip.results[1].present.answer == R.IMPOSSIBLE


def test_a_step_removed_or_renamed():
    """A removed control breaks the rule about it. A step that a required
    route needs may only have another name."""
    no_check = model("->('File', 'Assess', X('Approve', 'Reject'), 'Close')")
    got, bad = verdicts(no_check)
    assert bad == [R.INCONCLUSIVE, R.FAILS, R.NOT_JUDGED]
    assert "Check" in got.results[0].changed.why
    assert "does not have Check" in got.results[1].changed.why
    assert got.removed == ["Check"]
    other = model(CLAIM.replace("Check", "Verify"))
    got, ok = verdicts(other, renamed={"Check": "Verify"})
    assert ok == [R.PASSES, R.PASSES, R.NOT_JUDGED] and not got.removed
    with pytest.raises(ValueError, match="Nope"):
        verdicts(other, renamed={"Check": "Nope"})


def test_a_limit_or_an_unknown_element_is_not_a_no():
    ucm = model("+('A', 'B', 'C', 'D', 'E')")
    rule = R.RouteRule("r", R.FORBIDDEN, ("A", "A"), True)
    assert R.find_route(ucm, rule).answer == R.IMPOSSIBLE
    assert R.find_route(ucm, rule, max_states=20).answer == R.UNKNOWN
    root = ucm.maps[0]
    resp = next(n for n in root.nodes if isinstance(n, pm4py_ucm.UCM.RespRef))
    arc = resp.succ_connections[0]
    odd = pm4py_ucm.UCM.FailurePoint(name="odd")
    root.add_node(odd)
    target = arc.target
    root.remove_connection(arc)
    root.add_connection(resp, odd)
    root.add_connection(odd, target)
    got = R.find_route(ucm, rule)
    assert got.answer == R.UNKNOWN and "odd" in got.why


def test_a_map_that_no_stub_leads_to():
    """The decomposition can leave a copy of a map in use, which changes
    nothing. Any other such map is not a way through the process, nor a
    proof that there is none."""
    copy = model("*(->('C', 'A', *('C', 'D')), 'B')", decomposition={
        "max_leaves_per_map": 2, "min_leaves_to_decompose": 2})
    for trace, there in (("CAC", True), ("C", False), ("CDC", False)):
        assert (route(copy, *trace).answer == R.POSSIBLE) == there, trace
        assert route(copy, *trace).answer != R.UNKNOWN
    ucm, other = model("->('A', 'B')"), model("->('B', 'A')")
    ucm.maps.append(other.maps[0])
    assert route(ucm, "A", "B").answer == R.POSSIBLE
    got = route(ucm, "B", "A")
    assert got.answer == R.UNKNOWN and "no stub leads" in got.why


def test_mined_scenarios_hold_in_the_file_that_jucmnav_edits(tmp_path):
    """The model with scenarios has counters and guards for its loops. Written
    and read back, it allows what it did, and no loop is skipped."""
    import pandas as pd
    t0 = pd.Timestamp("2026-01-05", tz="UTC")
    traces = [["A", "B", "C"]] * 5 + [["A", "B", "R", "B", "C"]] * 5
    log = pd.DataFrame([
        {"case:concept:name": f"{i}", "concept:name": a,
         "time:timestamp": t0 + pd.Timedelta(hours=10 * i + j)}
        for i, trace in enumerate(traces) for j, a in enumerate(trace)])
    ucm, _clusters = pm4py_ucm.discover_scenarios(log)[:2]
    path = tmp_path / "m.jucm"
    pm4py_ucm.write_ucm(ucm, str(path))
    back = pm4py_ucm.read_ucm(str(path))
    for m in (ucm, back):
        assert R.activities_of(m) == ["A", "B", "C", "R"]
        for trace, there in (("ABC", True), ("ABRBC", True), ("ABRBRBC", True),
                             ("AC", False), ("ABRC", False)):
            assert (route(m, *trace).answer == R.POSSIBLE) == there, trace
    check = R.check_redesign(back, [], present=ucm)
    assert check.scenarios_run == 2 and not check.broken_scenarios


def test_a_rule_is_checked_and_kept():
    for r in RULES:
        assert R.RouteRule.from_dict(r.to_dict()) == r
    for wrong in ({"status": "maybe"}, {"activities": []},
                  {"without_before": ["B"]}):
        with pytest.raises(ValueError):
            R.RouteRule.from_dict({"name": "x", "status": "required",
                                   "activities": ["A"], **wrong})
