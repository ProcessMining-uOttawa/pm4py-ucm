"""Offline simulation of jUCMNav's scenario traversal.

Exporting a valid ``.jucm`` is not the same as exporting a model whose
scenarios *run*, and the static branch-guard check cannot tell the
difference: it asks whether exactly one branch holds at each fork under
the initial values, which says nothing about whether the resulting token
flow reaches the end point, and cannot be asked at all of forks inside a
loop. These tests cover the simulator that closes that gap.

Two behaviours here are worth more than the rest.

*Never report success on something not run.* A model with no scenarios
raises rather than returning "no problems": a caller asking whether a
model executes cleanly must not be told *yes* on the strength of having
executed nothing.

*The hit-count ceiling is a preference, not a property of the model.*
jUCMNav declares an infinite loop once a single element is entered
``maximum hit count`` times. Set that below what a model legitimately
needs and jUCMNav reports deadlocks that do not exist — the offending
visit is abandoned, its AND-joins starve, and the scenario never
finishes. A real model of ours needed 10 against a preference set to 10,
which produced eight errors in a model that is in fact correct.
"""
from __future__ import annotations

from collections import Counter

import pytest

from pm4py_ucm.objects.ucm.obj import UCM
from pm4py_ucm.algo import scenario_traversal as st
from pm4py_ucm import validate_ucm


def _kinds(problems):
    return sorted(p.kind for p in problems)


def _scenario(ucm, name="s", inits=(), starts=(), ends=()):
    group = (ucm.scenario_groups[0] if ucm.scenario_groups
             else ucm.add_scenario_group(name="G"))
    sc = UCM.ScenarioDef(name=name)
    sc._owner = ucm
    for var, value in inits:
        sc.add_initialization(var, value)
    for sp in starts:
        sc.add_start_point(sp)
    for ep in ends:
        sc.add_end_point(ep)
    group.add_scenario(sc)
    return sc


# ---------------------------------------------------------------------------
# A model that simply works
# ---------------------------------------------------------------------------

def _linear_model():
    u = UCM(name="linear")
    m = u.add_map(name="m")
    sp = m.add_node(UCM.StartPoint(name="start"))
    a = m.add_node(UCM.RespRef(
        name="A", resp_def=u.get_or_add_responsibility("A")))
    ep = m.add_node(UCM.EndPoint(name="end"))
    m.add_connection(sp, a)
    m.add_connection(a, ep)
    _scenario(u, starts=[sp], ends=[ep])
    return u


class TestCleanTraversal:

    def test_a_linear_model_runs_without_problems(self):
        assert st.check_traversal(_linear_model()) == []

    def test_the_responsibility_actually_executed(self):
        result = st.traverse_all(_linear_model())[0]
        assert result.responsibilities == ["A"]
        assert result.reached_end_points == ["end"]


# ---------------------------------------------------------------------------
# Refusing to certify what was never run
# ---------------------------------------------------------------------------

class TestNothingToRun:

    def test_a_model_with_no_scenarios_raises_rather_than_passing(self):
        u = _linear_model()
        u.scenario_groups.clear()
        # The dangerous answer here is "[]" — no problems found.
        with pytest.raises(st.NoScenariosError):
            st.check_traversal(u)

    def test_a_scenario_enabling_no_start_point_is_reported(self):
        u = _linear_model()
        sc = u.scenario_groups[0].scenarios[0]
        sc.start_points[0].enabled = False
        assert "no_start_point" in _kinds(st.check_traversal(u))


# ---------------------------------------------------------------------------
# Deadlock: the failure the static guard check cannot see
# ---------------------------------------------------------------------------

def _deadlocking_model():
    """An AND-join one of whose arms is guarded away, so it never fires."""
    u = UCM(name="deadlock")
    m = u.add_map(name="m")
    sp = m.add_node(UCM.StartPoint(name="start"))
    ep = m.add_node(UCM.EndPoint(name="end"))
    fork = m.add_node(UCM.AndFork(name="AndFork"))
    join = m.add_node(UCM.AndJoin(name="AndJoin"))
    choice = m.add_node(UCM.OrFork(name="Choice"))
    away = m.add_node(UCM.EndPoint(name="elsewhere"))
    a = m.add_node(UCM.RespRef(
        name="A", resp_def=u.get_or_add_responsibility("A")))
    b = m.add_node(UCM.RespRef(
        name="B", resp_def=u.get_or_add_responsibility("B")))
    flag = u.get_or_add_variable("flag", type="boolean")
    m.add_connection(sp, fork)
    m.add_connection(fork, a)
    m.add_connection(fork, choice)
    m.add_connection(a, join)
    m.add_connection(choice, b,
                     condition=UCM.Condition(expression="flag == true"))
    m.add_connection(choice, away,
                     condition=UCM.Condition(expression="flag == false"))
    m.add_connection(b, join)
    m.add_connection(join, ep)
    _scenario(u, inits=[(flag, "false")], starts=[sp], ends=[ep])
    return u


class TestDeadlockDetection:

    def test_a_starved_and_join_is_reported(self):
        kinds = _kinds(st.check_traversal(_deadlocking_model()))
        assert "blocked_and_join" in kinds
        assert "end_point_not_reached" in kinds

    def test_the_report_names_the_join_and_the_missing_arms(self):
        problem = next(p for p in st.check_traversal(_deadlocking_model())
                       if p.kind == "blocked_and_join")
        assert problem.node_type == "AndJoin"
        assert problem.node_name == "AndJoin"
        assert "retried without progress" in problem.detail

    def test_the_same_model_passes_when_the_arm_is_taken(self):
        u = _deadlocking_model()
        u.scenario_groups[0].scenarios[0].initializations[0].value = "true"
        assert st.check_traversal(u) == []


# ---------------------------------------------------------------------------
# Loops, counters, and the hit-count ceiling
# ---------------------------------------------------------------------------

def _counted_loop(iterations: int = 3):
    """``start -> join -> body -> fork ..(redo).. -> end``, counter-guarded."""
    u = UCM(name="loop")
    m = u.add_map(name="m")
    sp = m.add_node(UCM.StartPoint(name="start"))
    ep = m.add_node(UCM.EndPoint(name="end"))
    loop_join = m.add_node(UCM.OrJoin(name="LoopJoin"))
    loop_fork = m.add_node(UCM.OrFork(name="LoopFork"))
    counter = u.get_or_add_variable("Loop_body", type="integer")
    decrement = u.get_or_add_responsibility("decrement")
    decrement.expression = "Loop_body = Loop_body - 1;"
    body = m.add_node(UCM.RespRef(name="body", resp_def=decrement))
    m.add_connection(sp, loop_join)
    m.add_connection(loop_join, body)
    m.add_connection(body, loop_fork)
    m.add_connection(loop_fork, loop_join,
                     condition=UCM.Condition(label="redo",
                                             expression="Loop_body > 0"))
    m.add_connection(loop_fork, ep,
                     condition=UCM.Condition(label="exit",
                                             expression="Loop_body <= 0"))
    _scenario(u, inits=[(counter, str(iterations))], starts=[sp], ends=[ep])
    return u


class TestLoops:

    def test_a_counted_loop_terminates_and_runs_its_body_each_time(self):
        result = st.traverse_all(_counted_loop(3))[0]
        assert result.problems == []
        assert result.responsibilities.count("decrement") == 3

    def test_the_counter_actually_drives_the_iteration_count(self):
        assert st.traverse_all(_counted_loop(5))[0] \
            .responsibilities.count("decrement") == 5


class TestHitCountCeiling:
    """The ceiling is a jUCMNav *preference*, not a property of the model.

    Setting it below what a model legitimately needs turns a correct
    model into a Problems view full of deadlocks. This is not
    hypothetical: it is what produced eight errors on a real model whose
    busiest element is entered nine times, against a preference of ten.
    """

    def test_required_ceiling_reflects_the_loop_depth(self):
        need, scenario, element = st.required_max_hit_count(_counted_loop(5))
        assert need > 5                      # each iteration re-enters the join
        assert scenario == "s"
        assert "LoopJoin" in element or "OrJoin" in element

    def test_a_ceiling_below_that_manufactures_a_failure(self):
        model = _counted_loop(5)
        need, _, _ = st.required_max_hit_count(model)
        problems = st.check_traversal(model, max_hit_count=need - 1)
        assert "infinite_loop" in _kinds(problems)

    def test_and_the_same_model_is_clean_at_the_required_ceiling(self):
        model = _counted_loop(5)
        need, _, _ = st.required_max_hit_count(model)
        assert st.check_traversal(model, max_hit_count=need) == []

    def test_peak_hit_count_is_reported_per_scenario(self):
        result = st.traverse_all(_counted_loop(4))[0]
        assert result.peak_hit_count >= 4
        assert result.peak_hit_element


# ---------------------------------------------------------------------------
# Fork semantics
# ---------------------------------------------------------------------------

def _fork_model(expr_a: str, expr_b: str, patient_default=True):
    u = UCM(name="fork")
    m = u.add_map(name="m")
    sp = m.add_node(UCM.StartPoint(name="start"))
    ep = m.add_node(UCM.EndPoint(name="end"))
    other = m.add_node(UCM.EndPoint(name="other"))
    fork = m.add_node(UCM.OrFork(name="Choice"))
    var = u.get_or_add_variable("x", type="integer")
    m.add_connection(sp, fork)
    m.add_connection(fork, ep, condition=UCM.Condition(expression=expr_a))
    m.add_connection(fork, other, condition=UCM.Condition(expression=expr_b))
    _scenario(u, inits=[(var, "1")], starts=[sp], ends=[ep])
    return u


class TestForks:

    def test_exactly_one_guard_is_the_normal_case(self):
        assert st.check_traversal(_fork_model("x > 0", "x <= 0")) == []

    def test_overlapping_guards_are_reported(self):
        kinds = _kinds(st.check_traversal(_fork_model("x > 0", "x < 5")))
        assert "multiple_branches_enabled" in kinds

    def test_no_true_guard_parks_the_token_by_default(self):
        # jUCMNav's DEFAULT_ISPATIENTONPRECONDITIONS is true: a fork with
        # no true branch waits, and surfaces later as a blocked
        # traversal rather than as an error at the fork itself.
        kinds = _kinds(st.check_traversal(_fork_model("x > 9", "x > 8")))
        assert "traversal_blocked" in kinds
        assert "end_point_not_reached" in kinds

    def test_impatient_mode_reports_the_fork_directly(self):
        u = _fork_model("x > 9", "x > 8")
        problems = []
        for g in u.scenario_groups:
            for sc in g.scenarios:
                problems += st.traverse_scenario(
                    u, sc, patient_on_preconditions=False).problems
        assert "no_branch_enabled" in _kinds(problems)


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------

class TestExpressions:

    def test_bare_identifiers_are_enumeration_literals(self):
        u = UCM(name="enum")
        m = u.add_map(name="m")
        sp = m.add_node(UCM.StartPoint(name="start"))
        ep = m.add_node(UCM.EndPoint(name="end"))
        away = m.add_node(UCM.EndPoint(name="away"))
        fork = m.add_node(UCM.OrFork(name="Choice"))
        et = u.get_or_add_enumeration_type("VariantId", values=["v1", "v2"])
        var = u.get_or_add_variable(
            "variant_id", type="enumeration", enumeration_type=et)
        m.add_connection(sp, fork)
        m.add_connection(fork, ep, condition=UCM.Condition(
            expression="variant_id == v1"))
        m.add_connection(fork, away, condition=UCM.Condition(
            expression="variant_id == v2"))
        _scenario(u, inits=[(var, "v1")], starts=[sp], ends=[ep])
        assert st.check_traversal(u) == []

class TestExpressionGrammar:
    """The guard language is compiled to Python and run through ``eval``.
    That is safe only because the tokenizer admits a closed grammar; these
    pin the escapes it must refuse, since a ``.jucm`` can come from anywhere."""

    @pytest.mark.parametrize("expr", [
        "x.__class__",              # attribute access
        "x[0]",                     # subscript
        "'a' == x",                 # string literal
        '__import__("os")',         # call with a string
        "9 ** 9 ** 9",              # two '*' must not fuse into '**'
        "1 << 999999999",           # two '<' must not fuse into '<<'
        "x // 2",                   # nor two '/' into '//'
    ])
    def test_escapes_and_fused_operators_are_refused(self, expr):
        with pytest.raises(st.ExpressionError):
            st._compile(expr, ["x"])

    def test_legitimate_operators_still_work(self):
        f = st._compile("- -x + 2 * 3 >= 8 && !(x < 0) || x == v1", ["x"])
        assert f({"x": 2}) is True
        assert f({"x": 1}) is False

    def test_bare_identifiers_cannot_reach_python_names(self):
        # ``__class__`` is an identifier, hence a string literal, not a name.
        f = st._compile("x == __class__", ["x"])
        assert f({"x": "__class__"}) is True
        assert f({"x": 1}) is False


class TestTypeDefaults:
    """A declared variable holds a default before any initialization.

    jUCMNav's ``UcmEnvironment.refresh`` registers every declared
    variable the moment the environment is built, so a guard naming an
    attribute that no scenario initializes still evaluates — against
    ``false`` / ``0`` / the enumeration's first value. Treating that as
    an error condemns models that in fact run: on one of ours it turned
    a clean model with 100% path coverage into twenty reported problems.
    """

    def test_an_uninitialised_integer_defaults_to_zero(self):
        u = _fork_model("y <= 0", "y > 0")
        u.get_or_add_variable("y", type="integer")   # declared, never set
        assert st.check_traversal(u) == []

    def test_an_uninitialised_boolean_defaults_to_false(self):
        u = _fork_model("z == false", "z == true")
        u.get_or_add_variable("z", type="boolean")
        assert st.check_traversal(u) == []

    def test_an_uninitialised_enumeration_defaults_to_its_first_value(self):
        u = _fork_model("colour == red", "colour == blue")
        et = u.get_or_add_enumeration_type("Colour", values=["red", "blue"])
        u.get_or_add_variable(
            "colour", type="enumeration", enumeration_type=et)
        assert st.check_traversal(u) == []

    def test_an_initialization_still_wins_over_the_default(self):
        u = _fork_model("y <= 0", "y > 0")
        var = u.get_or_add_variable("y", type="integer")
        sc = u.scenario_groups[0].scenarios[0]
        sc.add_initialization(var, "7")
        # y is 7, so the mandatory end point is no longer the one taken.
        assert "end_point_not_reached" in _kinds(st.check_traversal(u))


# ---------------------------------------------------------------------------
# Constructs the simulator does not implement
# ---------------------------------------------------------------------------

class TestUnsupportedConstructs:

    def test_a_waiting_place_is_reported_rather_than_silently_skipped(self):
        u = UCM(name="wp")
        m = u.add_map(name="m")
        sp = m.add_node(UCM.StartPoint(name="start"))
        wp = m.add_node(UCM.WaitingPlace(name="Wait"))
        ep = m.add_node(UCM.EndPoint(name="end"))
        m.add_connection(sp, wp)
        m.add_connection(wp, ep)
        _scenario(u, starts=[sp], ends=[ep])
        # Skipping it quietly would report a clean run of a model half of
        # which was never executed.
        assert "unsupported_node" in _kinds(st.check_traversal(u))

    def test_an_unbound_stub_is_reported(self):
        """A stub with no plug-in cannot be executed, and must say so."""
        u, _m, _sp, stub, _ep = _stub_model(bind=False)
        kinds = _kinds(st.check_traversal(u))
        assert "unbound_stub" in kinds
        assert "end_point_not_reached" in kinds


# ---------------------------------------------------------------------------
# The visit record: what highlighting and coverage are built on.
#
# `hits` is kept internally by object identity, which is right for counting
# but meaningless outside the process. `visits` re-keys it by model id so a
# caller can compare two runs, serialise the result, or match it against a
# rendered diagram.
# ---------------------------------------------------------------------------

class TestVisitRecord:

    def test_every_element_on_the_path_is_recorded(self):
        result = st.traverse_all(_linear_model())[0]
        kinds = sorted(t for t, _ in result.visited)
        # Both nodes and connections: a path is both.
        assert kinds == ["EndPoint", "NodeConnection", "NodeConnection",
                         "RespRef", "StartPoint"]

    def test_a_linear_path_hits_each_element_once(self):
        result = st.traverse_all(_linear_model())[0]
        assert set(result.visits.values()) == {1}

    def test_keys_are_model_ids_not_memory_addresses(self):
        """The key must survive leaving the process — id() would not."""
        u = _linear_model()
        result = st.traverse_all(u)[0]
        ids = {i for _t, i in result.visited}
        model_ids = {el.id for m in u.maps
                     for coll in (m.nodes, m.connections) for el in coll}
        assert ids <= model_ids

    def test_labels_accompany_every_visited_key(self):
        result = st.traverse_all(_linear_model())[0]
        assert all(result.visit_labels.get(k) for k in result.visited)

    def test_a_loop_body_is_counted_per_iteration(self):
        """Coverage is a set, but the counts still say how hard it worked."""
        result = st.traverse_all(_counted_loop(iterations=3))[0]
        assert result.ok
        assert max(result.visits.values()) > 1

    def test_visited_excludes_elements_that_never_executed(self):
        """Blocking decrements, so a recorded key can sit at zero.

        Counting those as covered would overstate coverage on exactly the
        models where it matters most — the ones that deadlock.
        """
        result = st.traverse_all(_deadlocking_model())[0]
        assert not result.ok
        assert all(result.visits[k] > 0 for k in result.visited)
        assert result.visited <= set(result.visits)

    def test_the_record_is_stable_across_runs(self):
        """Two runs of one scenario must agree, or A/B is meaningless."""
        u = _linear_model()
        first = st.traverse_all(u)[0].visited
        second = st.traverse_all(u)[0].visited
        assert first == second

    def test_two_scenarios_partition_into_a_only_b_only_and_both(self):
        """The A/B comparison mode, at the data level.

        Two scenarios down opposite branches of one fork: the shared
        approach is `both`, and each branch is exclusive to its side. All
        three parts must be non-empty, or the three-colour rendering has
        nothing to distinguish.
        """
        u = _fork_model("x == 1", "x == 2")
        sc_a = u.scenario_groups[0].scenarios[0]
        # A second scenario, same start, taking the other branch.
        var = u.get_or_add_variable("x", type="integer")
        other_end = next(n for m in u.maps for n in m.nodes
                         if getattr(n, "name", "") == "other")
        start = next(n for m in u.maps for n in m.nodes
                     if getattr(n, "name", "") == "start")
        sc_b = _scenario(u, name="b", inits=[(var, "2")],
                         starts=[start], ends=[other_end])

        a = st.traverse_scenario(u, sc_a).visited
        b = st.traverse_scenario(u, sc_b).visited

        assert a - b, "A took a branch B did not"
        assert b - a, "B took a branch A did not"
        assert a & b, "both share the start and the fork"
        # The union is what a coverage highlight over {A, B} would paint.
        assert (a | b) == (a - b) | (b - a) | (a & b)


# ---------------------------------------------------------------------------
# Stubs: a decomposed model is a root map plus plug-ins, and jUCMNav
# traverses into them. Before 0.8.0 a stub was reported unsupported, so a
# decomposed model — which is what `decomposition="auto"` produces — could
# not be simulated at all.
# ---------------------------------------------------------------------------

def _stub_model(bind: bool = True, dynamic: bool = False,
                preconditions=(None,)):
    """Root map `start -> stub -> end`, with one plug-in per precondition.

    Each plug-in is `start -> P<i> -> end`, bound in on the stub's entry arc
    and out on its exit arc — the shape `decomposition="auto"` emits.
    """
    u = UCM(name="stubbed")
    root = u.add_map(name="root")
    sp = root.add_node(UCM.StartPoint(name="start"))
    stub = root.add_node(UCM.Stub(name="Stub", dynamic=dynamic))
    ep = root.add_node(UCM.EndPoint(name="end"))
    c_in = root.add_connection(sp, stub)
    c_out = root.add_connection(stub, ep)
    if bind:
        for i, pre in enumerate(preconditions):
            plug = u.add_map(name=f"plug{i}")
            p_sp = plug.add_node(UCM.StartPoint(name=f"pstart{i}"))
            p_r = plug.add_node(UCM.RespRef(
                name=f"P{i}", resp_def=u.get_or_add_responsibility(f"P{i}")))
            p_ep = plug.add_node(UCM.EndPoint(name=f"pend{i}"))
            plug.add_connection(p_sp, p_r)
            plug.add_connection(p_r, p_ep)
            binding = UCM.PluginBinding(stub=stub, plugin=plug)
            binding.add_in(c_in, p_sp)
            binding.add_out(p_ep, c_out)
            if pre is not None:
                binding.precondition = UCM.Condition(expression=pre)
            stub.bindings.append(binding)
    _scenario(u, starts=[sp], ends=[ep])
    return u, root, sp, stub, ep


class TestStubs:

    def test_a_decomposed_model_traverses_cleanly(self):
        u, *_ = _stub_model()
        assert st.check_traversal(u) == []

    def test_the_plugin_body_actually_executed(self):
        """The point of descending: work inside the plug-in must run."""
        result = st.traverse_all(_stub_model()[0])[0]
        assert result.responsibilities == ["P0"]

    def test_the_path_resumes_on_the_parent_map(self):
        """A plug-in end point is a return, not a terminus."""
        result = st.traverse_all(_stub_model()[0])[0]
        assert "end" in result.reached_end_points      # the root's end point
        assert result.ok

    def test_coverage_spans_both_maps(self):
        """Highlighting a decomposed model needs elements from every map."""
        u, *_ = _stub_model()
        result = st.traverse_all(u)[0]
        visited_ids = {i for _t, i in result.visited}
        root_ids = {el.id for el in u.maps[0].nodes} | {
            c.id for c in u.maps[0].connections}
        plug_ids = {el.id for el in u.maps[1].nodes} | {
            c.id for c in u.maps[1].connections}
        assert visited_ids & root_ids, "root map covered"
        assert visited_ids & plug_ids, "plug-in map covered"

    def test_the_stub_itself_is_counted(self):
        u, _root, _sp, stub, _ep = _stub_model()
        result = st.traverse_all(u)[0]
        assert ("Stub", stub.id) in result.visited

    def test_a_dynamic_stub_picks_the_plugin_whose_precondition_holds(self):
        u, *_ = _stub_model(dynamic=True,
                            preconditions=("x == 1", "x == 2"))
        var = u.get_or_add_variable("x", type="integer")
        sc = u.scenario_groups[0].scenarios[0]
        sc.add_initialization(var, "2")
        result = st.traverse_scenario(u, sc)
        assert result.responsibilities == ["P1"]

    def test_a_dynamic_stub_rejoins_once_every_selected_plugin_returns(self):
        """Z.151 (and the inclusive gateways of the BPMN export): a dynamic
        stub enters every plug-in whose precondition holds and continues
        once, when all of them have returned. Before the join, each
        returning plug-in resumed the parent path on its own, so the rest
        of the run executed once per plug-in."""
        u, _root, _sp, stub, ep = _stub_model(
            dynamic=True, preconditions=("x >= 0", "x <= 1"))
        var = u.get_or_add_variable("x", type="integer")
        sc = u.scenario_groups[0].scenarios[0]
        sc.add_initialization(var, "0")
        result = st.traverse_scenario(u, sc)
        assert sorted(result.responsibilities) == ["P0", "P1"]
        exit_conn = next(c for c in stub.succ_connections)
        assert result.visits[("NodeConnection", exit_conn.id)] == 1
        assert result.visits[("EndPoint", ep.id)] == 1
        assert result.ok, result.problems

    @staticmethod
    def _two_exit_model(choices, exits_per_plugin=None):
        """A dynamic stub with two exit arcs (to After0, After1), one
        plug-in per entry of ``choices`` taking the exit it names. Each
        plug-in is bound on ``exits_per_plugin[i]`` (default both exits)."""
        u = UCM(name="two exits")
        root = u.add_map(name="Main")
        start = root.add_node(UCM.StartPoint(name="start"))
        stub = root.add_node(UCM.Stub(name="Dispatch", dynamic=True))
        entry = root.add_connection(start, stub)
        sc = u.add_scenario_group(name="g").add_scenario(
            UCM.ScenarioDef(name="Run"))
        sc.add_start_point(start)
        returns = []
        for i in range(2):
            task = root.add_node(UCM.RespRef(
                resp_def=u.get_or_add_responsibility(f"After{i}")))
            returns.append(root.add_connection(stub, task))
            end = root.add_node(UCM.EndPoint(name=f"done{i}"))
            root.add_connection(task, end)
            if i in choices:
                sc.add_end_point(end)
        for i, chosen in enumerate(choices):
            plug = u.add_map(name=f"Plugin{i}")
            begin = plug.add_node(UCM.StartPoint(name=f"enter{i}"))
            fork = plug.add_node(UCM.OrFork(name=f"Route{i}"))
            plug.add_connection(begin, fork)
            binding = UCM.PluginBinding(stub=stub, plugin=plug)
            binding.add_in(entry, begin)
            for j in (exits_per_plugin or {}).get(i, (0, 1)):
                end = plug.add_node(UCM.EndPoint(name=f"exit{i}_{j}"))
                plug.add_connection(fork, end, condition=UCM.Condition(
                    expression="true" if chosen == j else "false"))
                binding.add_out(end, returns[j])
            stub.bindings.append(binding)
        return u, sc, returns

    @pytest.mark.parametrize("choices", [(0, 0), (0, 1), (1, 0), (0, 1, 1)],
                             ids=["same", "different", "reversed", "three"])
    def test_a_dynamic_stub_rejoins_on_the_exits_actually_taken(self, choices):
        """rc3 review: each plug-in may return on either of two exits. The
        parent path resumes once on every exit some plug-in took. The join
        used to count, at entry, every plug-in *bound* to an exit, so with
        different exits it waited for returns that could no longer come,
        and neither continuation ran."""
        u, sc, returns = self._two_exit_model(choices)
        assert validate_ucm(u) == []
        result = st.traverse_scenario(u, sc)
        assert Counter(result.responsibilities) == Counter(
            {f"After{i}": 1 for i in set(choices)}), result.problems
        for i, conn in enumerate(returns):
            assert result.visits.get(("NodeConnection", conn.id), 0) == (
                1 if i in choices else 0)
        assert result.ok, result.problems

    def test_an_exit_only_waits_for_plugins_that_can_still_take_it(self):
        """Plug-in 1 can only leave on exit 1. Once plug-in 0 is back on
        exit 0, nothing still running can reach exit 0, so After0 runs
        without waiting for plug-in 1; exit 1 still releases once."""
        u, sc, returns = self._two_exit_model(
            (0, 1), exits_per_plugin={0: (0, 1), 1: (1,)})
        result = st.traverse_scenario(u, sc)
        assert Counter(result.responsibilities) == Counter(
            {"After0": 1, "After1": 1})
        assert result.ok, result.problems

    def test_a_dynamic_stub_with_one_true_precondition_does_not_wait(self):
        u, _root, _sp, _stub, ep = _stub_model(
            dynamic=True, preconditions=("x >= 0", "x < 0"))
        var = u.get_or_add_variable("x", type="integer")
        sc = u.scenario_groups[0].scenarios[0]
        sc.add_initialization(var, "0")
        result = st.traverse_scenario(u, sc)
        assert result.responsibilities == ["P0"]
        assert result.visits[("EndPoint", ep.id)] == 1
        assert result.ok, result.problems

    def test_a_dynamic_stub_with_no_true_precondition_is_reported(self):
        u, *_ = _stub_model(dynamic=True,
                            preconditions=("x == 8", "x == 9"))
        var = u.get_or_add_variable("x", type="integer")
        sc = u.scenario_groups[0].scenarios[0]
        sc.add_initialization(var, "1")
        assert "no_plugin_selected" in _kinds(
            st.traverse_scenario(u, sc).problems)

    def test_a_static_stub_with_several_plugins_is_reported(self):
        """Static means exactly one; several is a modelling error, not a
        choice to make silently."""
        u, *_ = _stub_model(dynamic=False, preconditions=(None, None))
        assert "multiple_plugins_enabled" in _kinds(st.check_traversal(u))
