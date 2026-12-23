# SPDX-License-Identifier: GPL-3.0-or-later
"""
A faster inductive miner that returns the same process trees as PM4Py's.

PM4Py's inductive miner (IM, and IMf with a noise threshold) rebuilds the
directly-follows graph of every sub-log it projects, and its
activity-concurrent fall-through copies the whole log once per candidate
activity. On logs with thousands of variants this dominates the cost of a
whole analysis. This package extends PM4Py's own classes (its documented
extension point, ``InductiveMinerFramework``) with faster cuts and
fall-throughs; PM4Py itself is not modified, and nothing outside the calls
that choose this miner is affected.

It is **optional**: pm4py-ucm uses PM4Py's miner unless the fast one is
chosen (see :mod:`pm4py_ucm.algo.discovery.miner`). It is checked to return
identical, ordered process trees on the PM4Py releases listed in
:data:`TESTED_PM4PY_VERSIONS` (below)
and falls back to PM4Py's miner on any other release.

The code follows PM4Py's structure and style so that its changes can be
offered to the PM4Py project.
"""

# Load the fast subclasses only after checking the PM4Py version.
#: The PM4Py releases on which the fast miner was checked to return the same
#: trees as PM4Py's miner. On any other release it falls back to PM4Py.
TESTED_PM4PY_VERSIONS = ("2.7.23.17", "2.7.23.18")
