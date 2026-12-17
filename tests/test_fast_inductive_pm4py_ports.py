# SPDX-License-Identifier: AGPL-3.0-only
#
# Tests ported from PM4Py 2.7.23.17 (git commit
# 035cf45457d4b6f66d0324111a2350a6fd52ae06), tests/inductive_test.py, by
# Process Intelligence Solutions GmbH. PM4Py's test files carry no notice of
# their own; its repository is distributed under the GNU Affero General
# Public License version 3 (LICENSES/AGPL-3.0-or-later.txt holds that text).
# Ported to the fast miner of pm4py-ucm on 2026-12-16: the fixture and the
# expected projection are PM4Py's; the patching of NetworkX is dropped (the
# fast cut does not call it). See THIRD_PARTY_NOTICES.md.
"""PM4Py's own inductive-miner tests, run on the fast miner."""
import itertools
import os
from collections import Counter

import pytest

pm4py = pytest.importorskip("pm4py")

from pm4py_ucm.algo.discovery.inductive_fast import (  # noqa: E402
    TESTED_PM4PY_VERSIONS,
)

# As in test_fast_inductive.py: skip before importing PM4Py's private
# classes on an unchecked release, fail instead when CI requires the run.
if pm4py.__version__ not in TESTED_PM4PY_VERSIONS:
    if os.environ.get("PM4PY_UCM_REQUIRE_FAST_MINER"):
        raise RuntimeError(f"PM4Py {pm4py.__version__} is not a checked "
                           "release and PM4PY_UCM_REQUIRE_FAST_MINER is set")
    pytest.skip(f"fast miner not checked on PM4Py {pm4py.__version__}",
                allow_module_level=True)

from pm4py.algo.discovery.inductive.dtypes.im_ds import (  # noqa: E402
    IMDataStructureUVCL,
)
from pm4py.objects.dfg.obj import DFG  # noqa: E402

from pm4py_ucm.algo.discovery.inductive_fast import (  # noqa: E402
    cuts as fast_cuts,
)


def test_pm4py_xor_tie_case():
    """PM4Py's own test ``test_xor_projection_ties_are_independent_of_
    component_order`` (tests/inductive_test.py), on the fast cut: noise
    filtering can disconnect activities that still share a trace, and the
    tied trace must go to the same group whatever the component order."""
    variants = Counter({
        ("a", "b"): 3,
        ("c", "d"): 2,
        ("a", "c", "b", "d"): 7,
        ("a", "a", "c"): 5,
        ("z",): 4,
    })
    dfg = DFG(
        {("a", "b"): 3, ("c", "d"): 2},
        {"a": 3, "c": 2, "z": 4},
        {"b": 3, "d": 2, "z": 4},
    )
    obj = IMDataStructureUVCL(variants, dfg)
    expected = {
        frozenset({"a", "b"}): Counter({("a", "b"): 3, ("a", "a"): 5}),
        frozenset({"c", "d"}): Counter({("c", "d"): 9}),
        frozenset({"z"}): Counter({("z",): 4}),
    }
    groups = fast_cuts.ExclusiveChoiceCutUVCL.holds(obj)
    projected = fast_cuts.ExclusiveChoiceCutUVCL.project(obj, groups)
    assert expected == {frozenset(g): sub.data_structure
                        for g, sub in zip(groups, projected)}


def test_pm4py_xor_tie_case_under_every_order(monkeypatch):
    """PM4Py's test varies the order in which NetworkX returns components;
    the fast cut does not call NetworkX, so the order that can matter to it
    is the order of the vertices (its union-find roots) and of the edges.
    Every vertex order (120) and edge insertion order (2) must give PM4Py's
    sorted groups and the same projection."""
    variants = Counter({
        ("a", "b"): 3,
        ("c", "d"): 2,
        ("a", "c", "b", "d"): 7,
        ("a", "a", "c"): 5,
        ("z",): 4,
    })
    expected_groups = [{"a", "b"}, {"c", "d"}, {"z"}]
    expected = {
        frozenset({"a", "b"}): Counter({("a", "b"): 3, ("a", "a"): 5}),
        frozenset({"c", "d"}): Counter({("c", "d"): 9}),
        frozenset({"z"}): Counter({("z",): 4}),
    }
    edges = [(("a", "b"), 3), (("c", "d"), 2)]
    runs = 0
    for vertices in itertools.permutations("abcdz"):
        monkeypatch.setattr(fast_cuts.dfu, "get_vertices",
                            lambda dfg, order=vertices: list(order))
        for edge_order in (edges, edges[::-1]):
            dfg = DFG(dict(edge_order), {"a": 3, "c": 2, "z": 4},
                      {"b": 3, "d": 2, "z": 4})
            obj = IMDataStructureUVCL(variants, dfg)
            groups = fast_cuts.ExclusiveChoiceCutUVCL.holds(obj)
            assert groups == expected_groups, (vertices, edge_order)
            projected = fast_cuts.ExclusiveChoiceCutUVCL.project(obj, groups)
            assert expected == {frozenset(g): sub.data_structure
                                for g, sub in zip(groups, projected)}
            runs += 1
    assert runs == 240
