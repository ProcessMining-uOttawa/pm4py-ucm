# SPDX-License-Identifier: GPL-3.0-or-later
"""
Directly-follows graph of a variant-compressed log, in one pass.

PM4Py's :func:`pm4py.util.compression.util.discover_dfg_uvcl` scans every
variant once per activity to find the start and end activities and adds
each edge through ``Counter.update`` with a temporary dictionary. The
inductive miner rebuilds this graph for every sub-log it projects, which
made it the dominant cost on logs with many variants (90 % of the time on
BPI Challenge 2017).

The function below returns an equal graph: the same counts, the edges in
the order in which they are first seen, and the start and end activities
inserted in sorted order, exactly as PM4Py inserts them.
"""

from itertools import pairwise
from typing import Any, Dict, Tuple

from pm4py.algo.discovery.inductive.dtypes.im_ds import IMDataStructureUVCL
from pm4py.objects.dfg.obj import DFG
from pm4py.util.compression.dtypes import UVCL


def discover_dfg_uvcl(log: UVCL) -> DFG:
    """
    Computes the directly-follows graph of a variant-compressed log.

    :param log: variant-compressed log (``Counter`` of trace tuples)
    :rtype: ``DFG``
    """
    graph: Dict[Tuple[Any, Any], int] = {}
    starts: Dict[Any, int] = {}
    ends: Dict[Any, int] = {}
    for trace, count in log.items():
        if not trace:
            continue
        for edge in pairwise(trace):
            graph[edge] = graph.get(edge, 0) + count
        starts[trace[0]] = starts.get(trace[0], 0) + count
        ends[trace[-1]] = ends.get(trace[-1], 0) + count
    dfg = DFG()
    dfg.graph.update(graph)
    for a in sorted(starts):
        dfg.start_activities[a] = starts[a]
    for a in sorted(ends):
        dfg.end_activities[a] = ends[a]
    return dfg


def im_data_structure(log: UVCL) -> IMDataStructureUVCL:
    """
    Wraps a variant-compressed log for the inductive miner, with its graph
    computed by :func:`discover_dfg_uvcl`.

    The object is a plain :class:`IMDataStructureUVCL` (PM4Py's own type),
    so PM4Py's base cases and cut predicates accept it unchanged.

    :param log: variant-compressed log
    :rtype: ``IMDataStructureUVCL``
    """
    return wrap_full_log(log, discover_dfg_uvcl(log))


def wrap_full_log(log: UVCL, dfg: DFG) -> IMDataStructureUVCL:
    """
    Wraps a variant-compressed log with its complete directly-follows graph,
    and marks the graph as complete for :func:`has_full_graph`.

    The miner never modifies a log or a graph once wrapped, so a child
    sub-log with the same graph (the log without its empty traces) can share
    it.

    :param log: variant-compressed log
    :param dfg: the directly-follows graph of the whole of ``log``
    :rtype: ``IMDataStructureUVCL``
    """
    obj = IMDataStructureUVCL(log, dfg)
    # PM4Py checks exact types, so keep both objects native. Its IMf
    # filter creates a fresh wrapper without this reference.
    obj._ucm_full_dfg = dfg
    return obj


def has_full_graph(obj: IMDataStructureUVCL) -> bool:
    """
    Tells whether the graph of ``obj`` is the complete graph of its log, as
    wrapped by :func:`wrap_full_log`. A graph filtered by IMf (a fresh
    wrapper made by PM4Py) is not.

    :param obj: the log and its directly-follows graph
    :rtype: ``bool``
    """
    return getattr(obj, "_ucm_full_dfg", None) is obj.dfg
