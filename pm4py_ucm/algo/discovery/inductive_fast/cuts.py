# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This file adapts code of PM4Py 2.7.23.17 (git commit
# 035cf45457d4b6f66d0324111a2350a6fd52ae06, github.com/process-intelligence-
# solutions/pm4py), pm4py/algo/discovery/inductive/cuts/ (xor.py, sequence.py,
#   concurrency.py, loop.py, factory.py)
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
#   kept the strict sequence refinement, the concurrency start/end merge, the
#   loop projection, the cut order and parameters; rewrote the projections
#   as single passes and replaced the group searches (union-find, strongly
#   connected components with reachability bit sets, complement components,
#   the loop's forced-body search).
"""
Cuts of the fast inductive miner (variant-compressed logs only).

Each class extends PM4Py's cut of the same name and returns the same groups
and the same projected sub-logs. They differ in how the work is done:

* ``SequenceCut.holds`` computes the groups from the strongly connected
  components of the directly-follows graph and reachability bit sets,
  instead of the pairwise merging over transitive relations (one search per
  activity) of "Robust Process Mining with Guarantees", p. 188.
* ``ConcurrencyCut.holds`` takes the connected components of the relation
  "an edge is missing in at least one direction" directly, instead of
  repeated pairwise merging with a list membership test per pair.
* every projection builds its traces in one pass with lists instead of
  repeated tuple concatenation, and wraps each sub-log with
  :func:`~pm4py_ucm.algo.discovery.inductive_fast.dfg.im_data_structure`.
"""

import sys
from collections import Counter
from enum import Enum
from typing import Any, Collection, Dict, List, Optional, Sequence, Set, Tuple

from pm4py.algo.discovery.inductive.cuts import (
    concurrency as pm4py_concurrency,
)
from pm4py.algo.discovery.inductive.cuts import loop as pm4py_loop
from pm4py.algo.discovery.inductive.cuts import sequence as pm4py_sequence
from pm4py.algo.discovery.inductive.cuts import xor as pm4py_xor
from pm4py.algo.discovery.inductive.dtypes.im_ds import IMDataStructureUVCL
from pm4py.objects.dfg import util as dfu
from pm4py.objects.dfg.obj import DFG
from pm4py.objects.process_tree.obj import ProcessTree
from pm4py.util import exec_utils

from pm4py_ucm.algo.discovery.inductive_fast.dfg import (
    has_full_graph,
    im_data_structure,
)


class Parameters(Enum):
    DISABLE_STRICT_SEQUENCE_CUT = "disable_strict_sequence_cut"


def _group_index(groups: Sequence[Collection[Any]]) -> Dict[Any, int]:
    """
    Maps every activity to the index of its group (the groups of a cut are
    disjoint).
    """
    return {a: k for k, g in enumerate(groups) for a in g}


def _strongly_connected_components(
    nodes: Collection[Any], successors: Dict[Any, List[Any]]
) -> List[Set[Any]]:
    """
    Strongly connected components of a directed graph (Tarjan's algorithm,
    iterative), in reverse topological order: every component comes after
    all the components it reaches.

    :param nodes: the vertices
    :param successors: the successors of every vertex that has some
    :rtype: ``List[Set[Any]]``
    """
    index: Dict[Any, int] = {}
    low: Dict[Any, int] = {}
    on_stack: Set[Any] = set()
    stack: List[Any] = []
    components: List[Set[Any]] = []
    counter = 0
    for root in nodes:
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work = [(root, iter(successors.get(root, ())))]
        while work:
            v, children = work[-1]
            descended = False
            for w in children:
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter(successors.get(w, ()))))
                    descended = True
                    break
                if w in on_stack:
                    low[v] = min(low[v], index[w])
            if descended:
                continue
            work.pop()
            if work:
                u = work[-1][0]
                low[u] = min(low[u], low[v])
            if low[v] == index[v]:
                component: Set[Any] = set()
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    component.add(w)
                    if w == v:
                        break
                components.append(component)
    return components


class ExclusiveChoiceCutUVCL(pm4py_xor.ExclusiveChoiceCutUVCL):
    @classmethod
    def holds(
        cls,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[List[Collection[Any]]]:
        """
        Finds the exclusive-choice cut: the connected components of the
        undirected directly-follows graph (union-find instead of a NetworkX
        graph), sorted as PM4Py sorts them.

        :param obj: the log and its directly-follows graph
        :param parameters: unused
        :rtype: ``Optional[List[Collection[Any]]]``
        """
        dfg = obj.dfg
        parent: Dict[Any, Any] = {a: a for a in dfu.get_vertices(dfg)}

        def find(a: Any) -> Any:
            while parent[a] is not a and parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        for a, b in dfg.graph:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
        components: Dict[Any, Set[Any]] = {}
        for a in parent:
            components.setdefault(find(a), set()).add(a)
        if len(components) <= 1:
            return None
        return sorted(
            components.values(), key=lambda group: sorted(map(str, group))
        )

    @classmethod
    def project(
        cls,
        obj: IMDataStructureUVCL,
        groups: List[Collection[Any]],
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[IMDataStructureUVCL]:
        """
        Routes every trace to the group holding most of its events (ties go
        to the highest group index, as in PM4Py) and keeps the events of
        that group.
        """
        index = _group_index(groups)
        logs: List[Counter] = [Counter() for _ in groups]
        for t, n in obj.data_structure.items():
            # Count only groups present in the trace. A filtered graph
            # can omit every event, in which case the last group wins.
            counts: Dict[int, int] = {}
            for e in t:
                k = index.get(e)
                if k is not None:
                    counts[k] = counts.get(k, 0) + 1
            best = max(
                counts, key=lambda k: (counts[k], k), default=len(groups) - 1
            )
            logs[best][tuple(e for e in t if index.get(e) == best)] += n
        return [im_data_structure(log) for log in logs]


class SequenceCutUVCL(pm4py_sequence.SequenceCutUVCL):
    @classmethod
    def holds(
        cls,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[List[Collection[Any]]]:
        """
        Finds the maximal sequence cut of the directly-follows graph.

        Two activities share a group when they reach each other or when
        neither reaches the other. Activities that reach each other form a
        strongly connected component; a boundary between two consecutive
        groups exists exactly where, in a topological order of the
        components, every component before it reaches every component after
        it. That condition does not depend on the topological order chosen,
        and the groups come out in PM4Py's order (no two groups tie on its
        sorting key).

        :param obj: the log and its directly-follows graph
        :param parameters: unused
        :rtype: ``Optional[List[Collection[Any]]]``
        """
        return cls._sequence_groups(obj.dfg)

    @classmethod
    def _sequence_groups(cls, dfg: DFG) -> Optional[List[Collection[Any]]]:
        alphabet = dfu.get_vertices(dfg)
        if len(alphabet) == 0:
            return None
        successors: Dict[Any, List[Any]] = {}
        for a, b in dfg.graph:
            successors.setdefault(a, []).append(b)
        # Tarjan emits the components in reverse topological order
        components = _strongly_connected_components(alphabet, successors)
        if len(components) <= 1:
            return None
        component_of = _group_index(components)
        # reach[i]: bit set of the components reachable from component i,
        # i included; every successor of i was emitted before i
        reach: List[int] = []
        for i, component in enumerate(components):
            mask = 1 << i
            for a in component:
                for b in successors.get(a, ()):
                    j = component_of[b]
                    if j != i:
                        mask |= reach[j]
            reach.append(mask)
        groups: List[Collection[Any]] = []
        block: Set[Any] = set()
        rest = (1 << len(components)) - 1
        common = rest
        for i in reversed(range(len(components))):
            rest &= ~(1 << i)
            common &= reach[i]
            block |= components[i]
            if rest & common == rest:
                groups.append(block)
                block = set()
        return groups if len(groups) > 1 else None

    @classmethod
    def project(
        cls,
        obj: IMDataStructureUVCL,
        groups: List[Collection[Any]],
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[IMDataStructureUVCL]:
        """
        Splits every trace at PM4Py's split points (``_find_split_point``)
        and keeps, in each part, the events of the corresponding group.
        """
        # In a full log with no backwards edge every trace visits the
        # groups in order. The minimum-cost split keeps every event,
        # including when a group is skipped. Filtered IMf graphs can
        # hide backwards edges or labels, so keep the original splitter.
        if has_full_graph(obj):
            index = _group_index(groups)
            if all(index[a] <= index[b] for a, b in obj.dfg.graph):
                return ConcurrencyCutUVCL.project(obj, groups, parameters)
        logs: List[Counter] = [Counter() for _ in groups]
        for t, n in obj.data_structure.items():
            split_point = 0
            act_union: Set[Any] = set()
            for i, group in enumerate(groups):
                new_split_point = cls._find_split_point(
                    t, group, split_point, act_union
                )
                logs[i][
                    tuple(
                        e for e in t[split_point:new_split_point] if e in group
                    )
                ] += n
                split_point = new_split_point
                act_union |= set(group)
        return [im_data_structure(log) for log in logs]


class StrictSequenceCutUVCL(SequenceCutUVCL):
    @classmethod
    def holds(
        cls,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[List[Collection[Any]]]:
        """
        The strict sequence cut ("Robust Process Mining with Guarantees",
        p. 233) as implemented by PM4Py, on the groups of
        :meth:`SequenceCutUVCL.holds`.
        """
        dfg = obj.dfg
        found = cls._sequence_groups(dfg)
        if found is None:
            return None
        c: List[Set[Any]] = [set(g) for g in found]
        start = set(dfg.start_activities.keys())
        end = set(dfg.end_activities.keys())
        mf = [
            -1 * sys.maxsize if len(g.intersection(start)) > 0 else sys.maxsize
            for g in c
        ]
        mt = [
            sys.maxsize if len(g.intersection(end)) > 0 else -1 * sys.maxsize
            for g in c
        ]
        cmap = _group_index(c)
        for a, b in dfg.graph:
            mf[cmap[b]] = min(mf[cmap[b]], cmap[a])
            mt[cmap[a]] = max(mt[cmap[a]], cmap[b])
        skippable = pm4py_sequence.StrictSequenceCut._skippable
        for p in range(0, len(c)):
            if skippable(p, dfg, start, end, c):
                q = p - 1
                while q >= 0 and mt[q] <= p:
                    c[p] = c[p].union(c[q])
                    c[q] = set()
                    q -= 1
                q = p + 1
                while q < len(mf) and mf[q] >= p:
                    c[p] = c[p].union(c[q])
                    c[q] = set()
                    q += 1
        return [g for g in c if len(g) > 0]


class ConcurrencyCutUVCL(pm4py_concurrency.ConcurrencyCutUVCL):
    @classmethod
    def holds(
        cls,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[List[Collection[Any]]]:
        """
        Finds the concurrency cut of the directly-follows graph.

        PM4Py merges two groups as soon as one edge between them is missing
        in either direction, until no merge applies: the result is the set
        of connected components of that relation, listed by their smallest
        activity. The components are then sorted by size and the groups
        lacking a start or an end activity are merged into a neighbour,
        exactly as in PM4Py.

        :param obj: the log and its directly-follows graph
        :param parameters: unused
        :rtype: ``Optional[List[Collection[Any]]]``
        """
        dfg = obj.dfg
        alphabet = sorted(dfu.get_vertices(dfg))
        if len(alphabet) == 0:
            return None
        position = {a: i for i, a in enumerate(alphabet)}
        # partners[a]: the activities linked to a in both directions; a is
        # merged with every other activity
        partners: Dict[Any, Set[Any]] = {a: set() for a in alphabet}
        for a, b in dfg.graph:
            if a != b and (b, a) in dfg.graph:
                partners[a].add(b)
        # connected components of the complement of the partner relation:
        # a search that keeps, at every step, only the unvisited partners,
        # so it costs O(activities + edges) instead of a test per pair
        unvisited = set(alphabet)
        components: List[Set[Any]] = []
        while unvisited:
            root = unvisited.pop()
            component = {root}
            frontier = [root]
            while frontier and unvisited:
                v = frontier.pop()
                reached = [u for u in unvisited if u not in partners[v]]
                for u in reached:
                    unvisited.discard(u)
                component.update(reached)
                frontier.extend(reached)
            components.append(component)
        components.sort(key=lambda g: min(position[a] for a in g))
        groups = sorted(components, key=len)
        start = set(dfg.start_activities.keys())
        end = set(dfg.end_activities.keys())
        i = 0
        while i < len(groups) and len(groups) > 1:
            if groups[i] & start and groups[i] & end:
                i += 1
                continue
            group = groups.pop(i)
            if i == 0:
                groups[i].update(group)
            else:
                groups[i - 1].update(group)
        return list(groups) if len(groups) > 1 else None

    @classmethod
    def project(
        cls,
        obj: IMDataStructureUVCL,
        groups: List[Collection[Any]],
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[IMDataStructureUVCL]:
        """
        Projects every trace on each group, in one pass over its events.
        """
        index = _group_index(groups)
        logs: List[Counter] = [Counter() for _ in groups]
        for t, n in obj.data_structure.items():
            parts: List[List[Any]] = [[] for _ in groups]
            for e in t:
                k = index.get(e)
                if k is not None:
                    parts[k].append(e)
            for k, part in enumerate(parts):
                logs[k][tuple(part)] += n
        return [im_data_structure(log) for log in logs]


class LoopCutUVCL(pm4py_loop.LoopCutUVCL):
    @classmethod
    def holds(
        cls,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[List[Collection[Any]]]:
        """
        Finds the loop cut as PM4Py does (the do group, and all the other
        groups merged into one redo group), without building subgraphs.

        The activities that are neither start nor end activities are the
        candidates for the redo part. One is forced into the do part when it
        follows a start activity that is not an end activity, precedes an
        end activity that is not a start activity, reaches only some start
        activities, or is reached from only some end activities; and with it
        its whole undirected component of non-boundary activities.

        :param obj: the log and its directly-follows graph
        :param parameters: unused
        :rtype: ``Optional[List[Collection[Any]]]``
        """
        dfg = obj.dfg
        starts = set(dfg.start_activities)
        ends = set(dfg.end_activities)
        if not dfg.graph:
            return None
        if not starts or not ends:
            return super().holds(obj, parameters)
        boundary = starts | ends
        adjacent: Dict[Any, List[Any]] = {}
        to_start: Counter = Counter()
        from_end: Counter = Counter()
        forced: Set[Any] = set()
        for a, b in dfg.graph:
            if a not in boundary:
                adjacent.setdefault(a, [])
                if b not in boundary:
                    adjacent[a].append(b)
                    adjacent.setdefault(b, []).append(a)
                elif b in starts:
                    to_start[a] += 1
                else:  # enters an end that is not a start
                    forced.add(a)
            elif b not in boundary:
                adjacent.setdefault(b, [])
                if a in ends:
                    from_end[b] += 1
                else:  # leaves a start that is not an end
                    forced.add(b)
        # Any partial connection to starts or from ends forces the
        # entire undirected interior component into the loop body.
        forced.update(a for a, n in to_start.items() if n < len(starts))
        forced.update(a for a, n in from_end.items() if n < len(ends))
        todo = list(forced)
        while todo:
            for v in adjacent[todo.pop()]:
                if v not in forced:
                    forced.add(v)
                    todo.append(v)
        redo = set(adjacent) - forced
        return [boundary | forced, redo] if redo else None

    @classmethod
    def project(
        cls,
        obj: IMDataStructureUVCL,
        groups: List[Collection[Any]],
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[IMDataStructureUVCL]:
        """
        Splits every trace into do and redo slices, as PM4Py does, with the
        slices built as lists.
        """
        do = set(groups[0])
        redo_groups = [set(g) for g in groups[1:]]
        redo_activities = set().union(*redo_groups) if redo_groups else set()
        do_log: Counter = Counter()
        redo_logs: List[Counter] = [Counter() for _ in redo_groups]
        for t, card in obj.data_structure.items():
            do_trace: List[Any] = []
            redo_trace: List[Any] = []
            for e in t:
                if e in do:
                    do_trace.append(e)
                    if redo_trace:
                        cls._append_trace_to_redo_log(
                            tuple(redo_trace), redo_logs, redo_groups, card
                        )
                        redo_trace = []
                elif e in redo_activities:
                    redo_trace.append(e)
                    if do_trace:
                        do_log[tuple(do_trace)] += card
                        do_trace = []
                else:
                    if do_trace:
                        do_log[tuple(do_trace)] += card
                        do_trace = []
                    if redo_trace:
                        cls._append_trace_to_redo_log(
                            tuple(redo_trace), redo_logs, redo_groups, card
                        )
                        redo_trace = []
            if redo_trace:
                cls._append_trace_to_redo_log(
                    tuple(redo_trace), redo_logs, redo_groups, card
                )
            # keeps empty do slices, as PM4Py does
            do_log[tuple(do_trace)] += card
        return [im_data_structure(log) for log in [do_log] + redo_logs]


class CutFactory:
    @classmethod
    def get_cuts(
        cls, parameters: Optional[Dict[str, Any]] = None
    ) -> List[Any]:
        """
        The cuts, in PM4Py's order: exclusive choice, (strict) sequence,
        concurrency, loop.
        """
        if parameters is None:
            parameters = {}
        disable_strict_sequence_cut = exec_utils.get_param_value(
            Parameters.DISABLE_STRICT_SEQUENCE_CUT, parameters, False
        )
        sequence_cut = (
            SequenceCutUVCL
            if disable_strict_sequence_cut
            else StrictSequenceCutUVCL
        )
        return [
            ExclusiveChoiceCutUVCL,
            sequence_cut,
            ConcurrencyCutUVCL,
            LoopCutUVCL,
        ]

    @classmethod
    def find_cut(
        cls,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[ProcessTree, List[IMDataStructureUVCL]]]:
        for c in CutFactory.get_cuts(parameters):
            r = c.apply(obj, parameters)
            if r is not None:
                return r
        return None
