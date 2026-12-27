"""Nothing is left behind by the process tree conversion.

Two defects are pinned here. A size cap that cut a subtree already holding a
cut kept both, so the inner part got a second map that no stub was bound to.
And a silent step inside a sequence left an arc to a deleted empty point.
"""

import random
import re
import unittest

import pandas as pd
from pm4py.objects.process_tree.utils.generic import parse

from pm4py_ucm import UCM, convert_to_ucm, discover_scenarios
from pm4py_ucm.objects.ucm.conversion import decomposition as _decomp
from pm4py_ucm.objects.ucm.exporter.variants.jucm import serialize_to_string
from pm4py_ucm.objects.ucm.importer.variants.jucm import parse_string
from pm4py_ucm.objects.ucm.validate import validate_ucm

NESTED_LOOPS = "*(->('E', 'A', *('C', 'D')), 'B')"
TIGHT = {"max_leaves_per_map": 2, "min_leaves_to_decompose": 2}
SPECS = [
    None,
    "auto",
    TIGHT,
    {"max_leaves_per_map": 4, "min_leaves_to_decompose": 2,
     "balance_ratio": 0.0},
    {"max_leaves_per_map": 3, "min_leaves_to_decompose": 1, "on_loop": False},
]


def _jucm(ucm):
    """The exported text without its time stamps (built-in layout)."""
    text = serialize_to_string(ucm, layout_engine="layered")
    return re.sub(r'(created|modified)="[^"]*"', "", text)


def _random_tree(rng, depth, silent):
    if depth == 0 or rng.random() < 0.3:
        return "tau" if rng.random() < silent else f"'{rng.choice('ABCDEFGHIJKL')}'"
    op = rng.choice(["->", "->", "X", "+", "*"])
    size = 2 if op == "*" else rng.randint(2, 4)
    inner = ", ".join(_random_tree(rng, depth - 1, silent) for _ in range(size))
    return f"{op}({inner})"


class LeftoverChecks(unittest.TestCase):

    def assert_nothing_left(self, ucm):
        bound = [id(b.plugin) for m in ucm.maps for n in m.nodes
                 if isinstance(n, UCM.Stub) for b in n.bindings]
        self.assertEqual(
            sorted(bound), sorted(id(m) for m in ucm.maps[1:]),
            f"maps not bound exactly once: {[m.name for m in ucm.maps]}")
        used = {id(n.resp_def) for m in ucm.maps for n in m.nodes
                if isinstance(n, UCM.RespRef)}
        self.assertEqual(used, {id(r) for r in ucm.responsibilities})
        placed = {id(c.cont_def) for m in ucm.maps for c in m.cont_refs}
        self.assertEqual(placed, {id(c) for c in ucm.components})
        for m in ucm.maps:
            nodes = {id(n) for n in m.nodes}
            for c in m.connections:
                self.assertIn(id(c.source), nodes)
                self.assertIn(id(c.target), nodes)
        self.assertEqual(validate_ucm(ucm), [])


class UnboundMapTests(LeftoverChecks):

    def test_loop_in_the_body_of_a_loop(self):
        ucm = convert_to_ucm(parse(NESTED_LOOPS), decomposition=TIGHT)
        self.assertEqual([m.name for m in ucm.maps[1:]],
                         ["loop E", "sub E", "loop C"])
        self.assert_nothing_left(ucm)
        self.assert_nothing_left(parse_string(_jucm(ucm)))

    def test_the_outline_lists_the_same_maps(self):
        tree = parse(NESTED_LOOPS)
        ucm = convert_to_ucm(tree, decomposition=TIGHT)
        outline = _decomp.plan_outline(tree, TIGHT)
        self.assertEqual([e["name"] for e in outline[1:]],
                         [m.name for m in ucm.maps[1:]])
        self.assertEqual(sum(e["activities"] for e in outline), 5)

    def test_scenarios(self):
        rows = []
        for case, trace in enumerate(["EAC", "EACDC", "EACBEAC"]):
            for i, activity in enumerate(trace):
                rows.append({
                    "case:concept:name": str(case),
                    "concept:name": activity,
                    "org:resource": "R" + activity,
                    "time:timestamp": pd.Timestamp("2026-01-01", tz="UTC")
                    + pd.Timedelta(hours=100 * case + i),
                })
        result = discover_scenarios(
            pd.DataFrame(rows), decomposition=TIGHT,
            parameters={"process_tree": parse(NESTED_LOOPS)})
        ucm = result[0] if isinstance(result, tuple) else result
        self.assertEqual(len(ucm.maps), 4)
        self.assertTrue(any(g.scenarios for g in ucm.scenario_groups))
        self.assert_nothing_left(ucm)
        self.assert_nothing_left(parse_string(_jucm(ucm)))

    def test_a_loop_child_that_is_not_drawn_gets_no_map(self):
        # The converter draws the body and the redo part of a loop only.
        tree = parse("*(->('A', 'B'), 'C', ->('D', 'E'))")
        ucm = convert_to_ucm(tree, decomposition=dict(TIGHT, max_leaves_per_map=1))
        self.assert_nothing_left(ucm)

    def test_range_of_trees(self):
        for seed in range(150):
            rng = random.Random(seed)
            text = _random_tree(rng, rng.randint(2, 4), 0.2 if seed % 2 else 0.0)
            for spec in SPECS:
                with self.subTest(tree=text, spec=spec):
                    ucm = convert_to_ucm(parse(text), decomposition=spec)
                    present = {r.name for r in ucm.responsibilities}
                    ucm.bind_performers(
                        {a: "T" + a for a in "ABC" if a in present})
                    self.assert_nothing_left(ucm)


class SilentStepTests(LeftoverChecks):

    def assert_same_model(self, with_silent, without, spec=None):
        a = convert_to_ucm(parse(with_silent), decomposition=spec)
        b = convert_to_ucm(parse(without), decomposition=spec)
        self.assert_nothing_left(a)
        self.assertEqual(_jucm(a), _jucm(b))

    def test_as_if_the_step_were_not_there(self):
        plain = "->('A', 'B')"
        for text in ("->('A', tau, 'B')", "->('A', tau, tau, 'B')",
                     "->('A', ->(tau, tau), 'B')"):
            with self.subTest(tree=text):
                self.assert_same_model(text, plain)

    def test_silent_steps_at_an_end(self):
        # The same picture; only the order of the arcs in the file differs,
        # as it always has for a single silent step at an end.
        for text in ("->(tau, 'A', 'B')", "->(tau, tau, 'A', 'B')",
                     "->('A', 'B', tau)", "->('A', 'B', tau, tau)"):
            with self.subTest(tree=text):
                ucm = convert_to_ucm(parse(text))
                self.assert_nothing_left(ucm)
                self.assertEqual(
                    {(c.source.name, c.target.name)
                     for c in ucm.maps[0].connections},
                    {("start", "A"), ("A", "B"), ("B", "end")})

    def test_beside_a_stub_or_a_fork(self):
        # A stub and a fork may have several arcs out, so the leftover arc
        # raised nothing here and reached the exported file.
        self.assert_same_model(
            "->(->('A', 'B'), tau, ->('C', 'D'))",
            "->(->('A', 'B'), ->('C', 'D'))", TIGHT)
        self.assert_same_model("X('A', ->(tau, tau, 'B'))", "X('A', 'B')")


if __name__ == "__main__":
    unittest.main()
