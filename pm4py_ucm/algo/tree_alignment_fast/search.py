# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This file adapts code of PM4Py 2.7.23.17 (git commit
# 035cf45457d4b6f66d0324111a2350a6fd52ae06, github.com/process-intelligence-
# solutions/pm4py), pm4py/algo/conformance/alignments/process_tree/variants/
#   search_graph_pt.py (SGASearchState, align_variant and its helpers)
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
# Modified for pm4py-ucm on 2026-12-17 (see THIRD_PARTY_NOTICES.md):
#   kept the search state and its ordering, the search loop, its heap
#   operations, the update of a state found again, the log-move test and the
#   construction of the result; the open and closed states are also indexed
#   by (index, model state) so that a state found again is looked up instead
#   of scanned for; the candidate leaves of each activity and the choice
#   nodes of the log-move test are listed once per alignment; the replay
#   semantics are pm4py-ucm's in-place port (semantics.py).
"""The search of PM4Py's process-tree aligner, with indexed state lookup.

:func:`align_variant` returns what PM4Py's ``search_graph_pt.align_variant``
returns, move for move. PM4Py looks for a state found again by scanning the
whole open list and the whole closed set and comparing model states (a
dictionary of all the tree's nodes) one by one. Here both are also indexed by
``(index, model state)``: the model state is keyed by the tuple of its values,
which is exact because every model state of one alignment has the same nodes
in the same order (each is a copy of the initial state, and the replay
semantics only change values). If a state ever had other keys, the search
falls back to PM4Py's scans for the rest of that alignment.

The heap is the same list with the same ``heapq`` operations, through the
module attribute ``heapq`` (pm4py-ucm replaces it with a deadline-aware stand-
in). A state's cost can change while it is on the heap, as in PM4Py, so the
heap order depends on the exact sequence of operations, which is kept.
"""
import copy
import heapq
from typing import Any, Dict, List, Optional

from pm4py.objects.petri_net.utils import align_utils
from pm4py.objects.process_tree.obj import Operator, ProcessTree
from pm4py.objects.process_tree.utils import generic as pt_util

from . import semantics as pt_sem

_OPEN = ProcessTree.OperatorState.OPEN
_FUTURE = ProcessTree.OperatorState.FUTURE
_CLOSED = ProcessTree.OperatorState.CLOSED


class SGASearchState:
    def __init__(
        self,
        costs: float,
        index: int,
        state: pt_sem.ProcessTreeState,
        leaves: Optional[List[ProcessTree]] = None,
        parent: Any = None,
        children: Any = None,
    ):
        self.costs = costs  # costs of the solution of this state
        self.index = index  # index 'to be explained'
        self.state = state  # state in the model
        self.leaves = (
            leaves if leaves is not None else list()
        )  # leaves that 'got you here'
        self.parent = parent  # parent search state
        self.children = (
            children if children is not None else set()
        )  # successor search states
        self.path: Any = []
        self.key: Any = None  # (index, model state) as indexed

    def __lt__(self, other):
        # Maintain the same sorting logic
        if self.costs < other.costs:
            return True
        elif self.costs == other.costs:
            return self.index > other.index
        else:
            return False


def _construct_result_dictionary(state: SGASearchState, variant):
    result: Dict[str, Any] = dict()
    result["cost"] = state.costs
    alignment: List[Any] = list()
    current_state = state
    parent_state = state.parent
    while parent_state is not None:
        if current_state.leaves:
            if current_state.index == len(variant):
                leaf_labels = list(
                    reversed([o.label for o in current_state.leaves])
                )
                if variant[-1] in leaf_labels:
                    i = leaf_labels.index(variant[-1])
                    leaves_reversed = list(reversed(current_state.leaves))
                    for j, leaf in enumerate(leaves_reversed):
                        if i == j:
                            alignment.append((variant[-1], leaf))
                        else:
                            alignment.append((align_utils.SKIP, leaf))
                else:
                    # If we had to insert moves
                    if (
                        current_state.costs - len(current_state.leaves)
                        > parent_state.costs
                    ):
                        alignment.append(
                            (variant[parent_state.index], align_utils.SKIP)
                        )
                    for leaf in reversed(current_state.leaves):
                        alignment.append((align_utils.SKIP, leaf))
            else:
                alignment.append(
                    (variant[parent_state.index], current_state.leaves[-1])
                )
                leaves_reversed = list(reversed(current_state.leaves))[1:]
                for n in leaves_reversed:
                    alignment.append((align_utils.SKIP, n))
        else:
            alignment.append((variant[parent_state.index], align_utils.SKIP))
        parent_state = parent_state.parent
        current_state = current_state.parent
    result["alignment"] = list(reversed(alignment))
    result["optimal"] = True
    result["state"] = state
    return result


def _is_final_tree_state(state, pt):
    return state[(id(pt), pt)] == _CLOSED


def _update_costs_recursive(delta, states):
    for state in states:
        state.costs = state.costs - delta
        _update_costs_recursive(delta, state.children)


def _update(alt: SGASearchState, search_state: SGASearchState) -> None:
    # PM4Py's update of a state found again
    if search_state.costs < alt.costs:
        _update_costs_recursive(alt.costs - search_state.costs, alt.children)
        alt.costs = search_state.costs
        alt.parent = search_state.parent
        alt.leaves = search_state.leaves


class _Index:
    """The open list or the closed set, with its states by key.

    ``members`` is the collection PM4Py scans (the heap list, or the closed
    set); ``by_key`` maps a key to the states in it with that key. A state
    found again normally matches at most one state; with more, they are
    updated in the collection's own order, as PM4Py's scan does.
    """

    def __init__(self, members):
        self.members = members
        self.by_key: Dict[Any, List[SGASearchState]] = {}

    def add(self, s: SGASearchState) -> None:
        self.by_key.setdefault(s.key, []).append(s)

    def discard(self, s: SGASearchState) -> None:
        bucket = self.by_key.get(s.key)
        if bucket is None:
            return
        for i, alt in enumerate(bucket):
            if alt is s:
                del bucket[i]
                break
        if not bucket:
            del self.by_key[s.key]

    def check_and_update(self, search_state: SGASearchState) -> bool:
        bucket = self.by_key.get(search_state.key)
        if not bucket:
            return False
        if len(bucket) == 1:
            _update(bucket[0], search_state)
        else:
            ids = {id(alt) for alt in bucket}
            for alt in [alt for alt in self.members if id(alt) in ids]:
                _update(alt, search_state)
        return True


def _check_if_state_exists_and_update(search_state, collection):
    # PM4Py's linear scan, used when the states cannot be keyed.
    match = False
    for alt in collection:
        if alt.index == search_state.index and alt.state == search_state.state:
            match = True
            _update(alt, search_state)
    return match


class _Search:
    """The open list and the closed set of one alignment."""

    def __init__(self, initial: SGASearchState):
        self.width = len(initial.state)
        self.open_set: List[SGASearchState] = [initial]
        self.closed_set: set = set()
        self.open_index = _Index(self.open_set)
        self.closed_index = _Index(self.closed_set)
        self.indexed = True
        self._key(initial)
        self.open_index.add(initial)

    def _key(self, s: SGASearchState) -> bool:
        # The values in insertion order; see the module docstring.
        state = s.state
        if (not self.indexed or type(state) is not dict
                or len(state) != self.width):
            self.indexed = False
            return False
        s.key = (s.index, tuple(map(id, state.values())))
        return True

    def push(self, s: SGASearchState) -> None:
        heapq.heappush(self.open_set, s)
        if self.indexed:
            self.open_index.add(s)

    def pop(self) -> SGASearchState:
        s = heapq.heappop(self.open_set)
        if self.indexed:
            self.open_index.discard(s)
        return s

    def close(self, s: SGASearchState) -> None:
        if s not in self.closed_set:
            self.closed_set.add(s)
            if self.indexed:
                self.closed_index.add(s)

    def rekey_closed(self, s: SGASearchState) -> None:
        """``s`` is closed and its model state was replaced (PM4Py's FINISH
        step keeps it in the closed set with its new state)."""
        if self.indexed:
            self.closed_index.discard(s)
            if self._key(s):
                self.closed_index.add(s)

    def add_new_state(self, state: SGASearchState,
                      parent: SGASearchState) -> None:
        if self.indexed and self._key(state):
            found = (self.closed_index.check_and_update(state)
                     or self.open_index.check_and_update(state))
        else:
            found = (_check_if_state_exists_and_update(state, self.closed_set)
                     or _check_if_state_exists_and_update(state,
                                                          self.open_set))
        if not found:
            parent.children.add(state)
            self.push(state)


def _obtain_leaves_from_state_path(path, include_tau=False):
    if include_tau:
        return [
            t[0]
            for t in path
            if t[0].operator is None and t[1] == _OPEN
        ]
    else:
        return [
            t[0]
            for t in path
            if t[0].operator is None
            and t[0].label is not None
            and t[1] == _OPEN
        ]


def _need_log_move(old_state, new_state, path, choices) -> bool:
    """PM4Py's test. ``choices`` is ``(n, nodes)``: the XOR and LOOP nodes
    among the keys of a state with ``n`` keys, in key order. A state with
    ``n`` keys has those same keys (see the module docstring)."""
    if _obtain_leaves_from_state_path(path, include_tau=True):
        return True
    if len(old_state) != choices[0]:
        # Not a state of the indexed shape: list its choices as PM4Py does.
        choices = (len(old_state), [
            o[1] for o in old_state.keys()
            if pt_util.is_any_operator_of(o[1], [Operator.XOR, Operator.LOOP])
        ])
    for choice in choices[1]:
        if pt_util.is_operator(choice, Operator.XOR):
            if (
                pt_util.is_in_state(choice, _FUTURE, old_state)
                or pt_util.is_in_state(choice, _CLOSED, old_state)
            ) and old_state[(id(choice), choice)] != new_state[
                (id(choice), choice)
            ]:
                return True
        elif pt_util.is_operator(choice, Operator.LOOP):
            for loop_child in choice.children:
                if (
                    pt_util.is_in_state(loop_child, _FUTURE, old_state)
                    or pt_util.is_in_state(loop_child, _CLOSED, old_state)
                ) and old_state[(id(loop_child), loop_child)] != new_state[
                    (id(loop_child), loop_child)
                ]:
                    return True
    return False


def align_variant(variant, tree_leaf_set, pt):
    """PM4Py's ``search_graph_pt.align_variant``, with the same result."""
    lmcf = [1] * len(variant)
    pt_sem.use_tree(pt)
    initial_search_state = SGASearchState(0, 0, pt_sem.get_initial_state(pt))
    search = _Search(initial_search_state)
    open_set = search.open_set
    heapq.heapify(open_set)
    # The leaves of each label, in the iteration order of tree_leaf_set.
    by_label: Dict[Any, List[ProcessTree]] = {}
    for (_i, t) in tree_leaf_set:
        by_label.setdefault(t.label, []).append(t)
    choices = (search.width, [
        o[1]
        for o in initial_search_state.state.keys()
        if pt_util.is_any_operator_of(o[1], [Operator.XOR, Operator.LOOP])
    ])
    var_len = len(variant)
    while open_set:
        sga_state = search.pop()
        if (
            _is_final_tree_state(sga_state.state, pt)
            and sga_state.index == var_len
        ):
            return _construct_result_dictionary(sga_state, variant)
        else:
            search.close(sga_state)
            if sga_state.index < len(lmcf):
                current_index = sga_state.index
                current_label = variant[current_index]
                try:
                    candidates = by_label.get(current_label, [])
                except TypeError:  # an unhashable event: compare as PM4Py
                    candidates = [
                        t for (i, t) in tree_leaf_set if t.label == current_label
                    ]

                need_log_move = len(candidates) == 0
                for leaf in candidates:
                    path, new_state_st = pt_sem.shortest_path_to_enable(
                        leaf, copy.copy(sga_state.state)
                    )
                    if path is None:
                        need_log_move = True
                    else:
                        model_moves = _obtain_leaves_from_state_path(path)
                        # Check if we need a log move due to XOR/LOOP
                        # transitions in the path
                        need_log_move = (
                            need_log_move
                            if need_log_move
                            else _need_log_move(
                                sga_state.state, new_state_st, path, choices
                            )
                        )
                        sync_path, new_state_st = (
                            pt_sem.shortest_path_to_close(leaf, new_state_st)
                        )
                        path.extend(sync_path)
                        leaves = _obtain_leaves_from_state_path(
                            path, include_tau=True
                        )
                        new_state = SGASearchState(
                            sga_state.costs + len(model_moves),
                            current_index + 1,
                            new_state_st,
                            leaves=leaves,
                            parent=sga_state,
                        )
                        new_state.path = tuple(path)
                        search.add_new_state(new_state, sga_state)

                if need_log_move:
                    # Add a log move state
                    log_move_state = SGASearchState(
                        sga_state.costs + lmcf[current_index],
                        current_index + 1,
                        copy.copy(sga_state.state),
                        parent=sga_state,
                    )
                    search.add_new_state(log_move_state, sga_state)
            else:
                # FINISH. PM4Py's semantics copy the state first; here it is
                # changed in place, and its key in the closed set with it.
                path, new_state_st = pt_sem.shortest_path_to_close(
                    pt, sga_state.state
                )
                model_moves = _obtain_leaves_from_state_path(
                    path, include_tau=False
                )
                sga_state.state = new_state_st
                search.rekey_closed(sga_state)
                sga_state.costs += len(model_moves)
                sga_state.leaves.extend(
                    _obtain_leaves_from_state_path(path, include_tau=True)
                )
                search.push(sga_state)
    # Fallback empty result if something went wrong logically (should not
    # happen)
    return _construct_result_dictionary(initial_search_state, variant)
