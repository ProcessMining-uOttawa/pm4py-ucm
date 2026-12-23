# SPDX-License-Identifier: GPL-3.0-or-later
"""
PM4Py's process-tree aligner, made practical on large trees.

PM4Py's search-graph aligner for process trees
(``pm4py.algo.conformance.alignments.process_tree.variants.search_graph_pt``)
spends almost all its time on two things that grow with the tree:

* its replay semantics copy the whole model state (one entry per node of the
  tree) at every level of a recursion over the subtree they change, and
* every new search state is compared with every open and closed state, each
  comparison a dictionary over all the tree's nodes.

This package is a port of those two PM4Py modules (``semantics`` and
``search``, under the AGPL like their source) that changes the state in place
and indexes the open and closed states. Its results are the same as PM4Py's,
move for move, including the cases where PM4Py's alignment is not optimal.
It is checked on the PM4Py releases in :data:`TESTED_PM4PY_VERSIONS`;
:func:`available` is false on any other release, and the caller then uses
PM4Py's aligner.

It is meant to run on the read-only tree of
:mod:`pm4py_ucm.algo._alignment_snapshot`, whose node hashes are computed once.
"""

#: The PM4Py releases on which the port was checked against PM4Py's aligner.
TESTED_PM4PY_VERSIONS = ("2.7.23.17", "2.7.23.18")


def available() -> bool:
    """True when the installed PM4Py is one the port was checked on."""
    try:
        import pm4py
    except Exception:
        return False
    return getattr(pm4py, "__version__", None) in TESTED_PM4PY_VERSIONS
