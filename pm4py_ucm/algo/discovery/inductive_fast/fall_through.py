# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This file adapts code of PM4Py 2.7.23.17 (git commit
# 035cf45457d4b6f66d0324111a2350a6fd52ae06, github.com/process-intelligence-
# solutions/pm4py), pm4py/algo/discovery/inductive/fall_through/ (empty_traces.py,
#   activity_concurrent.py, activity_once_per_trace.py, strict_tau_loop.py,
#   tau_loop.py, flower.py, factory.py)
# which carries this notice (reproduced verbatim):
#
#   PM4Py – A Process Mining Library for Python
#   Copyright (C) 2026 Process Intelligence Solutions GmbH
#
#   This program is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of the
#   License, or any later version.
#
#   This program is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU Affero General Public License for more details.
#
#   You should have received a copy of the GNU Affero General Public License
#   along with this program.  If not, see this software project's root or
#   visit <https://www.gnu.org/licenses/>.
#
#   Website: https://processintelligence.solutions
#   Contact: info@processintelligence.solutions
#
# Modified for pm4py-ucm on 2026-12-16 (see THIRD_PARTY_NOTICES.md):
#   kept the empty-trace, tau-loop and flower results, the activity-concurrent
#   projection and the fall-through order; added candidate tests on derived
#   graphs (run bridges indexed once per node) and the reuse of full graphs.
"""
Fall-throughs of the fast inductive miner (variant-compressed logs only).

Each class extends PM4Py's fall-through of the same name, with the same
conditions and the same result; the sub-logs are wrapped with
:func:`~pm4py_ucm.algo.discovery.inductive_fast.dfg.im_data_structure`.

The one algorithmic change is in ``ActivityConcurrentUVCL``. PM4Py tries
every activity *a* in sorted order: it copies the log without *a*, rebuilds
its directly-follows graph and tries every cut, stopping at the first
activity for which a cut exists. The cut conditions read the graph only,
and only which edges and start and end activities exist, not their
frequencies. Removing *a* keeps every edge that does not touch *a*; each
maximal run of *a* between *x* and *y* adds the edge (*x*, *y*), a run at
the start of a trace makes *y* a start activity, and a run at the end makes
*x* an end activity. Those bridges are indexed once per node, so each
candidate is tested on a graph derived from the log's graph, without
projecting the log. Only the chosen activity's projection is computed, and
it carries the real frequencies.
"""

from collections import Counter, defaultdict
from enum import Enum
from itertools import groupby
from typing import Any, Dict, List, Optional, Set, Tuple

from pm4py.algo.discovery.inductive.dtypes.im_ds import IMDataStructureUVCL
from pm4py.algo.discovery.inductive.fall_through import (
    activity_concurrent as pm4py_activity_concurrent,
)
from pm4py.algo.discovery.inductive.fall_through import (
    activity_once_per_trace as pm4py_activity_once_per_trace,
)
from pm4py.algo.discovery.inductive.fall_through import (
    empty_traces as pm4py_empty_traces,
)
from pm4py.algo.discovery.inductive.fall_through import flower as pm4py_flower
from pm4py.algo.discovery.inductive.fall_through import (
    strict_tau_loop as pm4py_strict_tau_loop,
)
from pm4py.algo.discovery.inductive.fall_through import (
    tau_loop as pm4py_tau_loop,
)
from pm4py.objects.dfg.obj import DFG
from pm4py.objects.process_tree.obj import Operator, ProcessTree
from pm4py.util import exec_utils
from pm4py.util.compression import util as comut
from pm4py.util.compression.dtypes import UVCL

from pm4py_ucm.algo.discovery.inductive_fast.cuts import CutFactory
from pm4py_ucm.algo.discovery.inductive_fast.dfg import (
    has_full_graph,
    discover_dfg_uvcl,
    im_data_structure,
    wrap_full_log,
)


class Parameters(Enum):
    DISABLE_FALLTHROUGHS = "disable_fallthroughs"


class EmptyTracesUVCL(pm4py_empty_traces.EmptyTracesUVCL):
    @classmethod
    def apply(
        cls,
        obj: IMDataStructureUVCL,
        pool=None,
        manager=None,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[ProcessTree, List[IMDataStructureUVCL]]]:
        if cls.holds(obj, parameters):
            data_structure = Counter(obj.data_structure)
            del data_structure[()]
            if data_structure:
                return ProcessTree(operator=Operator.XOR), [
                    im_data_structure(Counter()),
                    # Removing () changes no edges or boundaries.
                    (
                        wrap_full_log(data_structure, obj.dfg)
                        if has_full_graph(obj)
                        else im_data_structure(data_structure)
                    ),
                ]
            else:
                return ProcessTree(), []
        else:
            return None


class ActivityConcurrentUVCL(pm4py_activity_concurrent.ActivityConcurrentUVCL):
    @classmethod
    def _bridges(cls, log: UVCL) -> Dict[Any, Set[Tuple[Any, Any]]]:
        """
        For every activity, the pairs (previous, next) around its maximal
        runs; ``None`` stands for the start or the end of the trace.

        :param log: variant-compressed log
        :rtype: ``Dict[Any, Set[Tuple[Any, Any]]]``
        """
        bridges: Dict[Any, Set[Tuple[Any, Any]]] = defaultdict(set)
        for t in log:
            prev = cur = None
            for nxt, _ in groupby(t):
                if cur is not None:
                    bridges[cur].add((prev, nxt))
                prev, cur = cur, nxt
            if cur is not None:
                bridges[cur].add((prev, None))
        return bridges

    @classmethod
    def _graph_without(
        cls, dfg: DFG, activity: Any, bridges: Set[Tuple[Any, Any]]
    ) -> DFG:
        """
        Which edges, start and end activities the log has once ``activity``
        is removed from its traces (frequencies are not meaningful).
        """
        result = DFG()
        result.graph.update(
            {e: 1 for e in dfg.graph if activity != e[0] and activity != e[1]}
        )
        starts = set(dfg.start_activities) - {activity}
        ends = set(dfg.end_activities) - {activity}
        for x, y in bridges:
            if x is None:
                if y is not None:
                    starts.add(y)
            elif y is None:
                ends.add(x)
            else:
                result.graph[(x, y)] = 1
        for a in sorted(starts):
            result.start_activities[a] = 1
        for a in sorted(ends):
            result.end_activities[a] = 1
        return result

    @classmethod
    def _get_candidate(
        cls,
        obj: IMDataStructureUVCL,
        pool=None,
        manager=None,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[Any]:
        """
        The first activity, in sorted order, whose removal lets a cut hold
        (always sequential: PM4Py's multiprocessing option is not used).
        """
        log = obj.data_structure
        dfg = obj.dfg if has_full_graph(obj) else discover_dfg_uvcl(log)
        bridges = cls._bridges(log)
        for a in sorted(bridges):
            probe = IMDataStructureUVCL(
                Counter(), cls._graph_without(dfg, a, bridges[a])
            )
            for cut in CutFactory.get_cuts(parameters):
                if cut.holds(probe, parameters) is not None:
                    return a
        return None

    @classmethod
    def apply(
        cls,
        obj: IMDataStructureUVCL,
        pool=None,
        manager=None,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[ProcessTree, List[IMDataStructureUVCL]]]:
        candidate = cls._get_candidate(obj, pool, manager, parameters)
        if candidate is None:
            return None
        l_a: Counter = Counter()
        l_other: Counter = Counter()
        for t, n in obj.data_structure.items():
            l_a[tuple(e for e in t if e == candidate)] += n
            l_other[tuple(e for e in t if e != candidate)] += n
        return ProcessTree(operator=Operator.PARALLEL), [
            im_data_structure(l_a),
            im_data_structure(l_other),
        ]


class ActivityOncePerTraceUVCL(
    pm4py_activity_once_per_trace.ActivityOncePerTraceUVCL,
    ActivityConcurrentUVCL,
):
    """
    PM4Py's candidate (an activity occurring exactly once in every trace),
    with the projection of :class:`ActivityConcurrentUVCL`.
    """


class StrictTauLoopUVCL(pm4py_strict_tau_loop.StrictTauLoopUVCL):
    @classmethod
    def apply(
        cls,
        obj: IMDataStructureUVCL,
        pool=None,
        manager=None,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[ProcessTree, List[IMDataStructureUVCL]]]:
        log = obj.data_structure
        proj = cls._get_projected_log(log)
        if sum(proj.values()) > sum(log.values()):
            return ProcessTree(operator=Operator.LOOP), [
                im_data_structure(proj),
                im_data_structure(Counter()),
            ]
        return None


class TauLoopUVCL(pm4py_tau_loop.TauLoopUVCL, StrictTauLoopUVCL):
    """
    PM4Py's tau-loop projection, with the result of
    :class:`StrictTauLoopUVCL`.
    """


class FlowerModelUVCL(pm4py_flower.FlowerModelUVCL):
    @classmethod
    def apply(
        cls,
        obj: IMDataStructureUVCL,
        pool=None,
        manager=None,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[ProcessTree, List[IMDataStructureUVCL]]]:
        log = obj.data_structure
        uvcl_redo = UVCL()
        for a in sorted(list(comut.get_alphabet(log))):
            uvcl_redo[(a,)] = 1
        return ProcessTree(operator=Operator.LOOP), [
            im_data_structure(UVCL()),
            im_data_structure(uvcl_redo),
        ]


class FallThroughFactory:
    @classmethod
    def get_fall_throughs(
        cls, parameters: Optional[Dict[str, Any]] = None
    ) -> List[Any]:
        """
        The fall-throughs, in PM4Py's order.
        """
        if parameters is None:
            parameters = {}
        disable_fallthroughs = exec_utils.get_param_value(
            Parameters.DISABLE_FALLTHROUGHS, parameters, False
        )
        if disable_fallthroughs:
            return [EmptyTracesUVCL, FlowerModelUVCL]
        return [
            EmptyTracesUVCL,
            ActivityOncePerTraceUVCL,
            ActivityConcurrentUVCL,
            StrictTauLoopUVCL,
            TauLoopUVCL,
            FlowerModelUVCL,
        ]

    @classmethod
    def fall_through(
        cls,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[ProcessTree, List[IMDataStructureUVCL]]]:
        for f in FallThroughFactory.get_fall_throughs(parameters):
            r = f.apply(obj, None, None, parameters)
            if r is not None:
                return r
        return None
