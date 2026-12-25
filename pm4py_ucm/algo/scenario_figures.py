"""The statistics of a group of cases, as hover text on a scenario model.

The web app's Model view tells, for each activity, arc, fork, sub-process and
component, how often it was performed, how long it took, what it cost and who
performed it (:func:`~pm4py_ucm.visualization.ucm.svg.perf_tooltips`).
:func:`element_figures` gives the same text for some of the cases, such as
those of one scenario, and leaves the model as it was.

These are observations on the log. A scenario's *run* repeats a loop at most
a set number of times; the figures say how often its cases really did.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional

from ..objects.ucm.obj import UCM
from ..visualization.ucm import svg as _svg
from . import performance as _performance
from . import scenario_evidence as _evidence


@dataclass(frozen=True)
class Figures:
    """What a group of cases did, by element of the model."""

    cases: int
    #: ``{id(element): hover text}``.
    text: Mapping[int, str]
    #: ``{id(element): times the cases passed it}``, from the replay. An
    #: element that is absent was not counted, which is not zero.
    passed: Mapping[int, int]


def _elements(ucm: UCM) -> Iterable[Any]:
    for m in ucm.maps:
        yield from m.nodes
        yield from m.connections
        yield from m.cont_refs


def element_figures(ucm: UCM, log_df: Any,
                    case_ids: Optional[Iterable[Any]] = None, *,
                    tree: Any = None,
                    parameters: Optional[Mapping[str, Any]] = None,
                    currency: str = "",
                    case_id_col: str = "case:concept:name") -> Figures:
    """The figures of the cases ``case_ids`` (all of them by default).

    ``tree`` is the process tree the model was made from: with it the cases
    are replayed, and every arc and every place of an activity gets its own
    count. ``parameters`` are those of
    :func:`~pm4py_ucm.annotate_performance` (``cost_columns``,
    ``resource_attribute``, ``calendar``...). An overlay already on the model
    is kept.
    """
    from .traversal import compute_traversal_stats

    if case_ids is not None:
        wanted = {str(c) for c in case_ids}
        log_df = log_df[log_df[case_id_col].astype(str).isin(wanted)]
    if case_id_col != "case:concept:name":      # the one the replay reads
        log_df = log_df.assign(**{"case:concept:name": log_df[case_id_col]})
    traversal = (compute_traversal_stats(tree, log_df)
                 if tree is not None and len(log_df) else None)
    elements = list(_elements(ucm))
    kept: List[Any] = [(e, e._metadata) for e in elements]
    try:
        for e in elements:
            e._metadata = list(e._metadata)
        _performance.annotate_performance(
            ucm, log_df, node_metrics=(), edge_metrics=(),
            traversal=traversal, tree=tree,
            parameters={**(parameters or {}), "case_id_col": case_id_col})
        text = _svg.perf_tooltips(ucm, currency)
    finally:
        for e, metadata in kept:
            e._metadata = metadata
    index = _performance._TraversalIndex(traversal, tree)
    # The replay lists what was passed; the rest of the tree was not.
    passed = {id(e): int(index.count(e) or 0) for e in elements
              if index.active and not _evidence.is_loop_control(e)
              and getattr(e, "_tree_python_id", None) in index._node_ids}
    return Figures(int(log_df[case_id_col].nunique()), text, passed)


def scenario_figures(ucm: UCM, log_df: Any,
                     groups: Mapping[str, Iterable[Any]],
                     names: Iterable[str], **options: Any) -> Dict[str, Figures]:
    """:func:`element_figures` of the scenarios ``names``. ``groups`` comes
    from :func:`~pm4py_ucm.algo.cost.scenario_cases`."""
    return {name: element_figures(ucm, log_df, groups[name], **options)
            for name in names}
