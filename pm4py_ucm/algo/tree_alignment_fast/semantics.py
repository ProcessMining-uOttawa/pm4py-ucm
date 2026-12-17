# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This file adapts code of PM4Py 2.7.23.17 (git commit
# 035cf45457d4b6f66d0324111a2350a6fd52ae06, github.com/process-intelligence-
# solutions/pm4py), pm4py/algo/conformance/alignments/process_tree/util/
#   search_graph_pt_replay_semantics.py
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
#   kept every function, its control flow, its paths and its results; the
#   functions now update the state they are given in place instead of
#   copying it (``transform_tree`` copied it at every level of its
#   recursion), and the one caller that reuses a state (the choice between
#   the branches of an XOR or OR in ``shortest_path_to_close``) copies it.
# Modified 2026-12-17 to release the thread-local index after repair.
"""Replay semantics of process trees for the fast tree aligner.

The same functions as PM4Py's ``search_graph_pt_replay_semantics``, with one
difference in contract: **a function may change the state it is given**, and
returns the state to use afterwards (the same dictionary, or ``None`` where
PM4Py returns ``None``). PM4Py's functions never change their argument: each
one copies the state first, and ``transform_tree`` copies it again at every
level of its recursion, which on a tree of a few hundred nodes dominates the
whole alignment. Here a caller that needs the state as it was passes a copy.

A function that fails a precondition (``close_vertex``, ``enable_vertex``,
``open_vertex``) checks it before it changes anything, so a failed attempt
leaves the state as it was, as in PM4Py.
"""
import copy
import sys
import threading
from typing import Dict, List, Optional, Tuple

from pm4py.objects.process_tree.obj import Operator, ProcessTree
from pm4py.objects.process_tree.utils import generic as ptu

from .._alignment_snapshot import _FrozenNode

ProcessTreeState = Dict[Tuple[int, ProcessTree], ProcessTree.OperatorState]
Path = List[Tuple[ProcessTree, ProcessTree.OperatorState]]

_FUTURE = ProcessTree.OperatorState.FUTURE
_ENABLED = ProcessTree.OperatorState.ENABLED
_OPEN = ProcessTree.OperatorState.OPEN
_CLOSED = ProcessTree.OperatorState.CLOSED


def get_initial_state(tree: ProcessTree) -> ProcessTreeState:
    state: ProcessTreeState = dict()
    state[(id(tree), tree)] = _FUTURE
    e_path, new_state = enable_vertex(tree, state)
    return new_state  # type: ignore[return-value]  # never None for a root


def _in_state(tree, target_state, state) -> bool:
    """``ptu.is_in_state`` with one dictionary lookup instead of two."""
    if tree is None:
        return False
    try:
        return state.get((id(tree), tree)) is target_state
    except AttributeError:  # not a dict (None after a failed step): as PM4Py
        return ptu.is_in_state(tree, target_state, state)


class _Subtrees(threading.local):
    """Per thread: the tree being aligned, and for each of its nodes the
    state keys of its subtree in pre-order (see :func:`use_tree`)."""

    root: Optional[ProcessTree] = None
    keys: Dict[int, List[Tuple[int, ProcessTree]]] = {}


_subtrees = _Subtrees()


def clear_tree() -> None:
    """Release the current thread's tree and index at the end of repair."""
    _subtrees.root = None
    _subtrees.keys = {}


def use_tree(tree: ProcessTree) -> None:
    """List, once per tree, the state keys of every subtree in pre-order, so
    that :func:`transform_tree` walks a list instead of the tree.

    Optional: without it (or for a node of another tree) the walk is done on
    the tree itself, with the same result. A listing is reused for the next
    call only on the alignment snapshot, which cannot change; any other tree
    is listed again on each call, in case it changed in between.
    """
    if _subtrees.root is tree and isinstance(tree, _FrozenNode):
        return
    keys: Dict[int, List[Tuple[int, ProcessTree]]] = {}

    def collect(node):
        own = [(id(node), node)]
        for c in node.children:
            own.extend(collect(c))
        keys[id(node)] = own
        return own

    collect(tree)
    _subtrees.root, _subtrees.keys = tree, keys


def transform_tree(
    tree: ProcessTree,
    state_type: ProcessTree.OperatorState,
    state: ProcessTreeState,
) -> Tuple[Path, ProcessTreeState]:
    """Put ``tree`` and all its descendants in ``state_type``.

    The path lists the nodes whose state changed, in pre-order, as PM4Py's
    recursion does.
    """
    path: Path = list()
    keys = _subtrees.keys.get(id(tree))
    if keys is not None and keys[0][1] is tree:
        get = state.get
        for key in keys:
            # Values are OperatorState members (or absent): identity is
            # PM4Py's ``key not in state or state[key] != state_type``.
            if get(key) is not state_type:
                state[key] = state_type
                path.append((key[1], state_type))
        return path, state
    stack = [tree]
    while stack:
        node = stack.pop()
        key = (id(node), node)
        if key not in state or state[key] != state_type:
            state[key] = state_type
            path.append((node, state_type))
        stack.extend(reversed(node.children))
    return path, state


def can_enable(tree: ProcessTree, state: ProcessTreeState) -> bool:
    if _in_state(tree, _FUTURE, state):
        if ptu.is_root(tree):
            return True
        if _in_state(tree.parent, _OPEN, state):
            if ptu.is_any_operator_of(
                tree.parent, [Operator.PARALLEL, Operator.OR]
            ):
                return True
            elif ptu.is_operator(tree.parent, Operator.XOR):
                return frozenset(
                    map(
                        lambda child: state[(id(child), child)],
                        tree.parent.children,
                    )
                ) == {_FUTURE}
            elif ptu.is_operator(tree.parent, Operator.SEQUENCE):
                return (
                    True
                    if tree.parent.children.index(tree) == 0
                    else _in_state(
                        tree.parent.children[
                            tree.parent.children.index(tree) - 1
                        ],
                        _CLOSED,
                        state,
                    )
                )
            elif ptu.is_operator(tree.parent, Operator.LOOP):
                return frozenset(
                    map(
                        lambda child: state[(id(child), child)],
                        tree.parent.children,
                    )
                ) == {_FUTURE, _CLOSED}
    return False


def can_open(tree: ProcessTree, state: ProcessTreeState) -> bool:
    return _in_state(tree, _ENABLED, state)


def can_close(tree: ProcessTree, state: ProcessTreeState) -> Optional[bool]:
    if ptu.is_leaf(tree):
        return _in_state(tree, _OPEN, state)
    elif ptu.is_any_operator_of(
        tree, [Operator.SEQUENCE, Operator.PARALLEL, Operator.XOR]
    ):
        return frozenset(
            map(lambda child: state[(id(child), child)], tree.children)
        ) == {_CLOSED}
    elif ptu.is_any_operator_of(tree, [Operator.OR]):
        return frozenset(
            map(lambda child: state[(id(child), child)], tree.children)
        ) == {_CLOSED, _FUTURE}
    elif ptu.is_operator(tree, Operator.LOOP):
        return _in_state(
            tree.children[0], _CLOSED, state
        ) and _in_state(tree.children[1], _FUTURE, state)
    return None


def close_vertex(
    tree: ProcessTree, state: ProcessTreeState
) -> Tuple[Optional[Path], Optional[ProcessTreeState]]:
    if can_close(tree, state):
        current_state = state[(id(tree), tree)]
        path: Path = list()
        for c in tree.children:
            if not _in_state(c, _CLOSED, state):
                e_path, state = transform_tree(c, _CLOSED, state)
                path.extend(e_path)
        state[(id(tree), tree)] = _CLOSED
        path.append((tree, _CLOSED))
        # if tree is a redo, then we will always need to execute the do part of
        # the surrounding loop
        if (
            ptu.is_operator(tree.parent, Operator.LOOP)
            and id(tree) == id(tree.parent.children[1])
            and current_state == _OPEN
        ):
            r_path, r_state = enable_vertex(tree.parent.children[0], state)
            path.extend(r_path)  # type: ignore[arg-type]  # as in PM4Py
            return path, r_state
        return path, state
    return None, None


def enable_vertex(
    tree: ProcessTree, state: ProcessTreeState
) -> Tuple[Optional[Path], Optional[ProcessTreeState]]:
    if state[(id(tree), tree)] == _ENABLED:
        return list(), state
    if can_enable(tree, state):
        path: Path = list()
        state[(id(tree), tree)] = _ENABLED
        path.append((tree, _ENABLED))
        if ptu.is_operator(tree.parent, Operator.LOOP):
            if id(tree) == id(tree.parent.children[0]):
                e_path, state = transform_tree(
                    tree.parent.children[1], _FUTURE, state
                )
                path.extend(e_path)
            if id(tree) == id(tree.parent.children[1]):
                e_path, state = transform_tree(
                    tree.parent.children[0], _FUTURE, state
                )
                path.extend(e_path)
        if ptu.is_operator(tree.parent, Operator.XOR):
            for c in tree.parent.children:
                if id(c) != id(tree):
                    e_path, state = transform_tree(c, _CLOSED, state)
                    path.extend(e_path)
        for c in tree.children:
            e_path, state = transform_tree(c, _FUTURE, state)
            path.extend(e_path)
        return path, state
    else:
        return None, None


def open_vertex(
    tree: ProcessTree, state: ProcessTreeState
) -> Tuple[Optional[Path], Optional[ProcessTreeState]]:
    if can_open(tree, state):
        path: Path = list()
        state[(id(tree), tree)] = _OPEN
        path.append((tree, _OPEN))
        if ptu.is_any_operator_of(
            tree, [Operator.XOR, Operator.OR, Operator.PARALLEL]
        ):
            for c in tree.children:
                state[(id(c), c)] = _FUTURE
                path.append((c, _FUTURE))
        elif ptu.is_any_operator_of(tree, [Operator.SEQUENCE, Operator.LOOP]):
            state[(id(tree.children[0]), tree.children[0])] = _ENABLED
            path.append((tree.children[0], _ENABLED))
            for c in tree.children[1:]:
                state[(id(c), c)] = _FUTURE
                path.append((c, _FUTURE))
        return path, state
    else:
        return None, None


# The functions below follow PM4Py line for line, including the places where
# a ``None`` state from a failed step is passed on (PM4Py then fails with the
# same exception); ``Any``-typed locals keep that faithful under mypy.


def shortest_path_to_open(tree: ProcessTree, state):
    if _in_state(tree, _OPEN, state):
        return list(), state
    fast_path, fast_state = open_vertex(tree, state)
    if fast_state is not None:
        return fast_path, fast_state
    path, state = shortest_path_to_enable(tree, state)
    if path is not None:
        e_path, state = open_vertex(tree, state)
        path.extend(e_path)
    return path, state


def shortest_path_to_close(tree: ProcessTree, state):
    if _in_state(tree, _CLOSED, state):
        return list(), state
    fast_path, fast_state = close_vertex(tree, state)
    if fast_state is not None:
        return fast_path, fast_state
    path, state = shortest_path_to_open(tree, state)
    if ptu.is_leaf(tree):
        e_path, state = close_vertex(tree, state)
        path.extend(e_path)
        return path, state
    elif ptu.is_any_operator_of(tree, [Operator.SEQUENCE, Operator.PARALLEL]):
        for c in tree.children:
            e_path, state = shortest_path_to_close(c, state)
            path.extend(e_path)
    elif ptu.is_operator(tree, Operator.LOOP):
        if state[(id(tree.children[0]), tree.children[0])] in {
            _ENABLED,
            _OPEN,
        }:
            e_path, state = shortest_path_to_close(tree.children[0], state)
            path.extend(e_path)
        elif state[(id(tree.children[1]), tree.children[1])] in {
            _ENABLED,
            _OPEN,
        }:
            e_path, state = shortest_path_to_close(tree.children[1], state)
            path.extend(e_path)
            e_path, state = shortest_path_to_open(tree.children[0], state)
            path.extend(e_path)
            e_path, state = shortest_path_to_close(tree.children[0], state)
            path.extend(e_path)
    elif tree.operator in {Operator.XOR, Operator.OR}:
        busy = False
        for c in tree.children:
            if state[(id(c), c)] in {_ENABLED, _OPEN}:
                e_path, state = shortest_path_to_close(c, state)
                path.extend(e_path)
                busy = True
        if not busy:
            # PM4Py starts from a copy and tries every branch on the same
            # state; each try changes the state it is given, so each gets
            # its own copy.
            cur_path, cur_state, cur_path_costs = (
                list(),
                copy.copy(state),
                sys.maxsize,
            )
            for c in tree.children:
                if state[(id(c), c)] != _CLOSED:
                    candidate_p, candidate_s = shortest_path_to_close(
                        c, copy.copy(state)
                    )
                    candidate_costs = sum(
                        1
                        for t in candidate_p
                        if t[0].operator is None
                        and t[0].label is not None
                        and t[1] == _OPEN
                    )
                    if candidate_costs < cur_path_costs:
                        cur_path, cur_state, cur_path_costs = (
                            candidate_p,
                            candidate_s,
                            candidate_costs,
                        )
            path.extend(cur_path)
            state = cur_state
    e_path, state = close_vertex(tree, state)
    path.extend(e_path)
    return path, state


def shortest_path_to_enable(tree: ProcessTree, state):
    if state[(id(tree), tree)] == _ENABLED:
        return list(), state
    fast_path, fast_state = enable_vertex(tree, state)
    if fast_state is not None:
        return fast_path, fast_state
    if state[(id(tree), tree)] == _FUTURE:
        path, state = shortest_path_to_open(tree.parent, state)
        if tree.parent.operator in {
            Operator.XOR,
            Operator.PARALLEL,
            Operator.OR,
        }:
            e_path, state = enable_vertex(tree, state)
            if (
                state is not None
            ):  # choice if another choice has already been taken!
                path.extend(e_path)
        if tree.parent.operator == Operator.SEQUENCE:
            for i, c in enumerate(tree.parent.children):
                if id(c) == id(tree):
                    if i > 0:
                        e_path, state = enable_vertex(tree, state)
                        path.extend(e_path)
                    break
                else:
                    e_path, state = shortest_path_to_close(c, state)
                    path.extend(e_path)
        elif tree.parent.operator == Operator.LOOP:
            if id(tree) == id(tree.parent.children[0]):
                if state[
                    (id(tree.parent.children[1]), tree.parent.children[1])
                ] not in {_FUTURE, _CLOSED}:
                    e_path, state = shortest_path_to_close(
                        tree.parent.children[1], state
                    )
                    path.extend(e_path)
                e_path, state = enable_vertex(tree, state)
                path.extend(e_path)
            else:
                e_path, state = shortest_path_to_close(
                    tree.parent.children[0], state
                )
                path.extend(e_path)
                e_path, state = enable_vertex(tree, state)
                path.extend(e_path)
        return path, state
    else:
        path, state = shortest_path_to_close(tree, state)
        parent = tree.parent
        while parent is not None:
            if (
                parent.operator == Operator.LOOP
                and state[(id(parent), parent)] == _OPEN
            ):
                break
            parent = parent.parent
        if parent is not None and parent.operator == Operator.LOOP:
            if state[(id(parent.children[0]), parent.children[0])] == _OPEN:
                e_path, state = shortest_path_to_close(
                    parent.children[0], state
                )
                path.extend(e_path)
                e_path, state = shortest_path_to_enable(
                    parent.children[1], state
                )
                path.extend(e_path)
            elif state[(id(parent.children[1]), parent.children[1])] == _OPEN:
                e_path, state = shortest_path_to_close(
                    parent.children[1], state
                )
                path.extend(e_path)
                e_path, state = shortest_path_to_enable(
                    parent.children[0], state
                )
                path.extend(e_path)
            elif (
                state[(id(parent.children[0]), parent.children[0])] == _FUTURE
            ):
                e_path, state = shortest_path_to_enable(
                    parent.children[0], state
                )
                path.extend(e_path)
            elif (
                state[(id(parent.children[1]), parent.children[1])] == _FUTURE
            ):
                e_path, state = shortest_path_to_enable(
                    parent.children[1], state
                )
                path.extend(e_path)
            e_path, state = shortest_path_to_enable(tree, state)
            path.extend(e_path)
            return path, state
        else:
            return None, None
