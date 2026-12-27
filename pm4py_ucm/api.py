"""High-level API for the ``pm4py-ucm`` package.

These functions deliberately mirror the look-and-feel of the helpers in the
top-level ``pm4py`` namespace (``pm4py.read_bpmn``, ``pm4py.write_bpmn``,
``pm4py.discover_bpmn_inductive``, ``pm4py.view_bpmn`` …), so that adopting
Use Case Maps as an additional output of process mining requires only a
one-word change in user code::

    import pm4py
    import pm4py_ucm

    log = pm4py.read_xes("running-example.xes")
    ucm = pm4py_ucm.discover_ucm_inductive(log)
    pm4py_ucm.view_ucm(ucm)
    pm4py_ucm.write_ucm(ucm, "running-example.jucm")
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, cast

from .objects.ucm.obj import UCM
from .objects.ucm.validate import check_generated as _check_generated
from .objects.ucm.exporter.variants import jucm as _jucm_exporter
from .objects.ucm.exporter.variants import bpmn as _bpmn_exporter
from .objects.ucm.importer.variants import jucm as _jucm_importer
from .objects.ucm.conversion import from_process_tree as _tree_converter
from .objects.ucm.conversion.decomposition import (  # noqa: F401
    suggest_decomposition,
)
from .visualization.ucm import visualizer as _visualizer
from .algo.discovery.ucm import algorithm as _discovery
from .algo.discovery.resources import algorithm as _resources
from .algo.discovery.variants import clustering as _clustering
from .algo.discovery.variants import parses as _parses
from .algo.discovery.scenarios import synthesis as _scenarios
from .algo.discovery.scenarios.synthesis import (  # noqa: F401
    suggest_loop_iterations,
)
from .algo.discovery.scenarios import reports as _scenario_reports
from .algo.discovery import families as _families
from .algo import performance as _performance
from .algo import handover as _handover


# ---------------------------------------------------------------------------
# I/O
# ---------------------------------------------------------------------------

def read_ucm(file_path: str, parameters: Optional[Dict[str, Any]] = None) -> UCM:
    """Read a Use Case Map from a jUCMNav ``.jucm`` (XMI) file."""
    return _jucm_importer.apply(file_path, parameters=parameters)


def write_ucm(
    ucm: UCM,
    file_path: str,
    parameters: Optional[Dict[str, Any]] = None,
) -> str:
    """Write a Use Case Map as a jUCMNav-compatible ``.jucm`` (XMI) file."""
    _jucm_exporter.apply(ucm, file_path, parameters=parameters)
    return file_path


def write_bpmn(
    ucm: UCM,
    file_path: str,
    **options: Any,
) -> str:
    """Write a Use Case Map as a standard **BPMN 2.0** file with diagram
    interchange, openable in bpmn.io, Camunda Modeler or ``pm4py.read_bpmn``.

    The mapping is documented in ``docs/bpmn_export.md``: one pool whose
    lanes are the components, responsibilities as tasks, OR/AND forks and
    joins as exclusive/parallel gateways, static stubs as call activities
    to the plug-in's process, dynamic stubs as a sub-process choosing
    inclusively among its plug-ins, node centres carried over 1:1 from the
    UCM layout, and performance metadata as extension elements.

    ``options`` are the keyword arguments of
    :func:`pm4py_ucm.objects.ucm.exporter.variants.bpmn.serialize_to_string`
    (``stubs``, ``lanes``, ``lane_names``, ``sizes``, ``metrics``,
    ``annotate``, ``heatmap_node``, ``heatmap_edge``, ``heatmap_global``,
    ``data``, ``routing``, ``layout``, ``validate``, ``encoding``)."""
    _bpmn_exporter.apply(ucm, file_path, parameters=options)
    return file_path


def convert_to_bpmn_xml(ucm: UCM, **options: Any) -> str:
    """Return the BPMN 2.0 XML of ``ucm`` as a string (see
    :func:`write_bpmn`) — what a download button hands out."""
    return _bpmn_exporter.serialize_to_string(ucm, **options)


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

def discover_ucm_inductive(
    log,
    parameters: Optional[Dict[str, Any]] = None,
    decomposition=None,
    validate: bool = True,
) -> UCM:
    """Discover a UCM from an event log using the inductive miner.

    Pass ``resource_attribute="org:resource"`` (or another attribute name,
    or a fallback list) in ``parameters`` to also mine activity→performer
    bindings and surface them in the resulting UCM.

    The ``decomposition`` argument, if set, splits the result into a
    root map plus plug-in (sub-)maps connected by Stubs. Accepts
    ``"off"`` / ``None`` (single map — current behaviour), ``"auto"``,
    ``"aggressive"``, or a dict — see
    :mod:`pm4py_ucm.objects.ucm.conversion.decomposition` for the
    full parameter shape.

    ``validate`` (default ``True``) checks the result is structurally
    well-formed before returning it, and raises :class:`ValueError` if not.
    A failure means a bug in this library, not in your log — see
    :func:`_check_generated`. Pass ``False`` to skip the check."""
    params = dict(parameters or {})
    if decomposition is not None:
        params["decomposition"] = decomposition
    ucm = _discovery.apply(
        log,
        # an enum member at run time; mypy sees the module value
        variant=cast(_discovery.Variants, _discovery.Variants.INDUCTIVE),
        parameters=params,
    )
    return _check_generated(ucm, "discover_ucm_inductive") if validate else ucm


def discover_resources(
    log,
    attribute: str = "org:resource",
    strategy: str = "mode",
    min_support: float = 0.0,
    attribute_priority: Optional[list] = None,
    parameters: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Mine the ``{activity: performer}`` mapping from an event log.

    Returns a plain ``dict`` ready to feed into :meth:`UCM.bind_performers`
    or to the converter via ``parameters={"performers": …}``.

    Parameters mirror the underlying
    :mod:`pm4py_ucm.algo.discovery.resources.variants.activity_attribute`
    module — see its docstring for full details. The default
    ``min_support=0.0`` picks the modal performer for every activity that
    has *any* resource information, even when the resource pool is
    highly dispersed; raise it (e.g. ``0.5``) to require a majority
    before binding."""
    params = dict(parameters or {})
    params.setdefault("attribute", attribute)
    params.setdefault("strategy", strategy)
    params.setdefault("min_support", min_support)
    if attribute_priority is not None:
        params["attribute_priority"] = attribute_priority
    return _resources.apply(log, parameters=params)


def discover_components(
    log,
    attribute: str = "org:resource",
    attribute_priority: Optional[list] = None,
    parameters: Optional[Dict[str, Any]] = None,
) -> list:
    """Return the sorted list of every distinct performer value that
    appears anywhere in ``log``.

    Complements :func:`discover_resources`. ``discover_resources``
    returns one performer per activity (picked by mode / first /
    whatever strategy); ``discover_components`` returns the *vocabulary*
    of every actor seen in the log. Use this when you want every actor
    that ever participated to become a URN
    :class:`UCM.ComponentElement`, regardless of whether any specific
    responsibility happens to be cleanly bound to it.

    The high-level :func:`discover_ucm_inductive` calls this
    automatically when ``resource_attribute`` is set, so most users do
    not need to call it directly."""
    params = dict(parameters or {})
    params.setdefault("attribute", attribute)
    if attribute_priority is not None:
        params["attribute_priority"] = attribute_priority
    return _resources.distinct_components(log, parameters=params)


def bind_performers(ucm: UCM, performers: Dict[str, Any], **kwargs) -> UCM:
    """Attach a ``{activity: performer}`` mapping to an existing UCM.

    Creates one :class:`UCM.ComponentElement` per unique performer name,
    sets :attr:`UCM.Responsibility.performer` on every matching
    responsibility, and adds one :class:`UCM.ComponentRef` per used
    component to each map — binding the visual layer (``cont_ref`` on
    every RespRef) to the semantic one.

    Forwarded keyword arguments (``kind=``, ``kind_for=``) follow
    :meth:`UCM.bind_performers`.

    Returns the same ``ucm`` instance for chaining."""
    ucm.bind_performers(performers, **kwargs)
    return ucm


# ---------------------------------------------------------------------------
# Conversion
# ---------------------------------------------------------------------------

def convert_to_ucm(
    obj,
    parameters: Optional[Dict[str, Any]] = None,
    decomposition=None,
    validate: bool = True,
) -> UCM:
    """Convert a supported object (currently process trees) to a UCM.

    The ``decomposition`` argument has the same meaning as in
    :func:`discover_ucm_inductive` — see that function for details.

    ``validate`` (default ``True``) checks the converted model is structurally
    well-formed and raises :class:`ValueError` if not. A UCM passed straight
    through is **not** checked: it was not produced here, so it is the
    exporter's business, not the converter's.
    """
    if isinstance(obj, UCM):
        return obj
    params = dict(parameters or {})
    if decomposition is not None:
        params["decomposition"] = decomposition
    # Duck-type a process tree: it has ``operator`` / ``children`` / ``label``.
    if all(hasattr(obj, a) for a in ("operator", "children", "label")):
        ucm = _tree_converter.apply(obj, parameters=params)
        return _check_generated(ucm, "convert_to_ucm") if validate else ucm
    raise TypeError(
        f"convert_to_ucm: don't know how to convert {type(obj).__name__} "
        "to a Use Case Map."
    )


# ---------------------------------------------------------------------------
# Visualisation
# ---------------------------------------------------------------------------

def view_ucm(
    ucm: UCM,
    style: str = "ucm",
    parameters: Optional[Dict[str, Any]] = None,
    map: Optional[str] = None,
) -> Optional[str]:
    """Render and display the UCM in the system viewer.

    Parameters
    ----------
    ucm
        The UCM model to render.
    style
        Visual notation: ``"ucm"`` for the Z.151 / jUCMNav look (filled
        circle start, perpendicular-bar end, ``✕`` responsibility refs,
        AND-fork/join as synchronisation bars, OR-fork/join as small
        dots, diamonds reserved for stubs); or ``"bpmn"`` for a
        BPMN-friendly look (activity boxes, gateway diamonds, BPMN
        start/end events).
    parameters
        Forwarded to the underlying visualizer; see
        :func:`pm4py_ucm.visualization.ucm.variants.classic.apply`.
    map
        When set, render only the map with this name (one panel — the
        existing single-map behaviour). When ``None`` (default) and the
        UCM contains more than one map (e.g. produced by hierarchical
        decomposition), all maps are vertically stacked in a single
        image with title strips and separators.
    """
    params = dict(parameters or {})
    params.setdefault("style", style)
    if len(ucm.maps) > 1 and map is None:
        from .visualization.ucm import stacked as _stacked
        import tempfile, os
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False).name
        _stacked.render(ucm, tmp, parameters=params)
        try:
            os.startfile(tmp)  # Windows
        except (AttributeError, OSError):
            # Non-Windows or no handler — fall back to the gviz viewer
            # of the first map so the call doesn't silently no-op.
            pass
        return tmp
    if map is not None:
        params["map_name"] = map
    gviz = _visualizer.apply(ucm, parameters=params)
    return _visualizer.view(gviz)


# ---------------------------------------------------------------------------
# Scenario synthesis from event logs
# ---------------------------------------------------------------------------

def discover_scenarios(
    log,
    parameters: Optional[Dict[str, Any]] = None,
    decomposition=None,
    coarsen_loops: bool = True,
    emit_conditions: bool = True,
    group_name: str = "MinedScenarios",
    max_loop_iterations: Optional[int] = 2,
    condition_strategy: str = "variant",
    decision_tree_max_depth: int = 3,
    progress_callback=None,
    validate: bool = True,
    describe_case_ids: bool = True,
):
    """End-to-end discovery of an executable UCM with scenarios from a log.

    Pipeline:

    1. Discover a process tree using the inductive miner (or reuse a
       pre-built tree passed via ``parameters["process_tree"]``).
    2. Convert it to a :class:`UCM`, flat or decomposed as
       ``decomposition`` asks (see that parameter).
    3. Cluster the log on the tree via concurrency-aware choice
       signatures; see
       :func:`pm4py_ucm.algo.discovery.variants.clustering.cluster`.
    4. Build one :class:`UCM.ScenarioDef` per variant on the UCM, set
       ``variant_id`` initialisations, attach descriptions carrying
       partial-order expression + case IDs, and (by default) emit
       ``variant_id`` disjunctive conditions on the OR-fork outgoing
       connections that correspond to XOR tree nodes outside loops.

    Parameters
    ----------
    log
        Any input accepted by
        :func:`pm4py.discover_process_tree_inductive` — a path to a
        ``.xes`` file, a ``pandas.DataFrame``, or a pm4py
        ``EventLog``. The same log is used for tree discovery and
        cluster replay.
    parameters
        Forwarded to :func:`discover_ucm_inductive` for the UCM build
        phase (e.g. ``resource_attribute``, ``performers``,
        ``map_name``). Two entries concern the tree: ``process_tree``
        bypasses mining, and ``discovery_parameters`` is forwarded to
        :func:`pm4py.discover_process_tree_inductive` exactly as in
        :func:`discover_ucm_inductive` — e.g.
        ``{"discovery_parameters": {"noise_threshold": 0.2}}`` (its
        ``"miner"`` entry chooses PM4Py's or the fast inductive miner, see
        :mod:`pm4py_ucm.algo.discovery.miner`). The cases
        a noise-filtered tree cannot replay are reported as noise in the
        returned clustering. (Supplying both warns: nothing is mined, so
        the discovery parameters have no effect.)
    decomposition
        Same shape as in :func:`discover_ucm_inductive`. Decomposed
        multi-map UCMs are fully supported: the synthesizer walks
        every map for OR-fork condition emission and loop-counter
        wiring, so XORs that land in plug-in maps receive the same
        ``variant_id == V`` (or data-driven) conditions they would
        in the flat case, and loops pushed into plug-ins get their
        LoopEntryGuard and decrement responsibility inserted into
        the plug-in map.
    coarsen_loops
        When ``True`` (default), variant clustering collapses loop
        iteration sequences to ``{0, 1, >=2}``. Pass ``False`` to
        differentiate every iteration's inner choices.
    emit_conditions
        When ``True`` (default), set ``variant_id`` disjunctive
        conditions on the OR-fork outgoing connections corresponding
        to non-loop XORs. Pass ``False`` to leave conditions alone.
    group_name
        Name of the synthesized :class:`UCM.ScenarioGroup`.
    max_loop_iterations
        Upper bound on the per-variant loop counter initialisation
        value (default ``2``). Scenarios traverse each loop body at
        most this many times — enough to demonstrate "loop fires
        once vs more than once" behaviour without producing
        iteration chains that take forever to step through in
        jUCMNav. Pass ``None`` to disable capping. Nested loops
        compose multiplicatively, so a default of 2 keeps even
        deep nesting tractable. See
        :func:`pm4py_ucm.algo.discovery.scenarios.synthesis.\
synthesize_scenarios` for details.

    validate
        When ``True`` (default), check the synthesized model is structurally
        well-formed and raise :class:`ValueError` if not. Synthesis is the
        step that mutates an already-sound UCM — splicing loop guards and
        condition forks — so it is where a generator can break the arity
        rules; that is precisely what happened before 0.8.0. Also forwarded
        to the UCM build phase, so ``False`` really means "no checks".
    describe_case_ids
        When ``True`` (default), each scenario's description names up to ten
        of its cases, and the ``.jucm`` carries them. Pass ``False`` for a
        model to share outside the team that holds the log.

    Returns
    -------
    tuple
        ``(ucm, clustering)`` — the UCM (mutated with the scenarios)
        and the
        :class:`pm4py_ucm.algo.discovery.variants.clustering.ClusteringResult`
        with per-variant case IDs and the fitness percentage.
    """
    try:
        import pm4py
    except ImportError as exc:  # pragma: no cover - depends on env
        raise ImportError(
            "discover_scenarios requires pm4py to be installed; "
            "install it with `pip install pm4py`."
        ) from exc

    params = dict(parameters or {})
    if isinstance(log, str):
        log = pm4py.read_xes(log)

    # 1+2. Mine tree (or reuse), then build UCM. We force tree
    # discovery up here so the SAME tree object reaches both the UCM
    # builder and the clustering pass. The inductive miner is
    # deterministic on a given log, but going via PM4Py twice and
    # comparing identity would be brittle, so we pin the tree.
    #
    # ``discovery_parameters`` is consumed here for the same reason: left
    # in ``params`` it would reach discover_ucm_inductive alongside the
    # pinned tree and be reported as ignored — which, up to 0.9.0, it was.
    tree = params.pop("process_tree", None)
    disc_params = dict(params.pop("discovery_parameters", None) or {})
    if tree is None:
        from .algo.discovery import miner as _miner
        tree = _miner.discover_process_tree(log, **disc_params)
    elif disc_params:
        import warnings
        warnings.warn(
            "discovery_parameters is ignored when process_tree is supplied: "
            f"no mining happens, so {sorted(disc_params)} had no effect.",
            stacklevel=2,
        )

    ucm = discover_ucm_inductive(
        log,
        parameters={**params, "process_tree": tree},
        decomposition=decomposition,
        validate=validate,
    )

    # 3. Cluster the log on the tree. Replay is the dominant cost of
    #    this pipeline, so it happens exactly once, here: clustering
    #    groups cases by signature and — under ``data-driven`` —
    #    synthesis labels which branch each case took at each XOR, and
    #    both questions are answered by the same parses. Normalising
    #    the log into cases is itself expensive enough to be worth
    #    doing once, and the table carries that too.
    parse_table = _parses.build(
        log, tree, coarsen_loops=coarsen_loops,
        progress_callback=progress_callback,
    )
    clustering = _clustering.cluster(
        log, tree, coarsen_loops=coarsen_loops,
        progress_callback=progress_callback,
        parses=parse_table,
    )

    # 4. Synthesize scenarios on the UCM.
    _scenarios.synthesize_scenarios(
        ucm, tree, clustering,
        group_name=group_name,
        emit_conditions=emit_conditions,
        max_loop_iterations=max_loop_iterations,
        condition_strategy=condition_strategy,
        log=log if condition_strategy == "data-driven" else None,
        decision_tree_max_depth=decision_tree_max_depth,
        parses=parse_table,
        # Gated inside synthesis rather than re-checked here: that is where
        # the model is mutated, and it is reached directly by callers that
        # never come through this function -- the web app builds the UCM and
        # calls synthesize_scenarios itself. One gate, at the work.
        validate=validate,
        describe_case_ids=describe_case_ids,
    )

    return ucm, clustering


def write_variants_report(
    clustering,
    file_path: str,
    max_case_ids: int = 5,
) -> str:
    """Write the variant summary CSV — one row per variant plus a
    noise row and a totals row. See
    :func:`pm4py_ucm.algo.discovery.scenarios.reports.write_variants_report`
    for column semantics."""
    _scenario_reports.write_variants_report(
        clustering, file_path, max_case_ids=max_case_ids,
    )
    return file_path


def write_case_variant_map(
    clustering,
    file_path: str,
) -> str:
    """Write the per-case → variant mapping as CSV — joinable on
    ``case_id`` against the user's own log."""
    _scenario_reports.write_case_variant_map(clustering, file_path)
    return file_path


def write_condition_mining_report(
    scenario_group,
    file_path: str,
) -> str:
    """Write the per-OR-fork decision-mining report as CSV.

    Only meaningful when the UCM was produced via
    ``discover_scenarios(..., condition_strategy="data-driven")``:
    the synthesizer stashes per-fork
    :class:`pm4py_ucm.algo.discovery.scenarios.decision_mining.\
OrForkMiningResult` records on the
    :class:`UCM.ScenarioGroup` that this report writer reads back.
    See :func:`pm4py_ucm.algo.discovery.scenarios.reports.\
write_condition_mining_report` for the column semantics."""
    _scenario_reports.write_condition_mining_report(
        scenario_group, file_path,
    )
    return file_path


# ---------------------------------------------------------------------------
# Performance overlays
# ---------------------------------------------------------------------------

def annotate_performance(
    ucm: UCM,
    log,
    node_metrics=("frequency",),
    edge_metrics=("frequency",),
    parameters: Optional[Dict[str, Any]] = None,
    traversal=None,
    tree=None,
) -> UCM:
    """Overlay performance information from ``log`` on ``ucm``.

    Activity metrics (up to two keeps the diagram readable):
    ``frequency`` (executions), ``case_coverage`` (cases containing
    the activity), ``sojourn_mean_time`` / ``sojourn_median_time`` /
    ``sojourn_total_time`` (time since the case's previous event —
    works on any timestamped log), and — for interval logs carrying a
    ``start_timestamp`` column — ``mean_time`` / ``median_time`` /
    ``total_time`` service times. Edge metrics: directly-follows
    ``frequency``, ``percentage`` (an OR-fork branch's share of the
    fork's traversals), and ``mean_time`` / ``median_time`` /
    ``total_time`` waiting times between the edge's two activities.

    Passing ``traversal`` (from :func:`compute_traversal_stats`) together
    with the ``tree`` the model was discovered from adds the
    ``traversal_frequency`` / ``traversal_percentage`` metrics, which
    count how often the log **walks the model** instead of counting
    events and directly-follows pairs. Prefer them on any model with
    concurrency or silent skips: they conserve across the diagram, and
    they are the only ones that can measure a branch that skips
    silently.

    The overlay is stored as ``_perf`` metadata: rendered by the
    visualizer as a small gray annotation under activity names and on
    edges, and exported to ``.jucm`` as node ``<metadata>`` entries
    (jUCMNav shows them in the properties view). Re-annotating
    replaces the previous overlay; pass empty metric sequences to
    remove a layer. Returns the same ``ucm``. See
    :mod:`pm4py_ucm.algo.performance` for details, including how edge
    statistics are attributed to activity-to-activity segments."""
    import pandas as pd
    if not isinstance(log, pd.DataFrame):
        import pm4py
        log = pm4py.convert_to_dataframe(log)
    return _performance.annotate_performance(
        ucm, log,
        node_metrics=node_metrics,
        edge_metrics=edge_metrics,
        parameters=parameters,
        traversal=traversal,
        tree=tree,
    )


def compute_traversal_stats(tree, log, **kwargs):
    """Count how often ``log`` walks each part of the model built from
    ``tree`` — the input to the ``traversal_*`` overlay metrics.

    Replays the log on the process tree, so the counts conserve across
    the model (an activity's own count equals the count on its incoming
    and outgoing edges) and a silently skipped branch is measurable.
    Pass the result, with the same ``tree``, to
    :func:`annotate_performance`.

    By default non-fitting cases are aligned to their nearest model path
    so the counts cover the whole log; pass ``repair=False`` to count
    only cases that fit exactly. Either way the returned
    :class:`~pm4py_ucm.algo.traversal.TraversalStats` reports coverage —
    ``fitting_ratio`` is what to show a reader, since a model mined with
    a noise threshold explains only part of its log. See
    :mod:`pm4py_ucm.algo.traversal`.
    """
    from .algo.traversal import compute_traversal_stats as _cts
    return _cts(tree, log, **kwargs)


def prune_infrequent_paths(
    tree,
    log=None,
    *,
    stats=None,
    min_cases: int = 0,
    min_share: float = 0.0,
    prune_loops: bool = True,
    drop_cases: bool = False,
    **traversal_kwargs,
):
    """Remove the infrequent paths of a process tree, to simplify the
    model built from it.

    A branch of a choice (or the repeat of a loop) is removed when fewer
    than ``min_cases`` distinct cases walk it, or when its local share at
    its decision point is below ``min_share`` (``0.05`` = 5 %). Forks and
    joins left with a single branch disappear, and so do the optional
    branches of a parallel block that become empty. The most frequent
    branch of a choice is always kept.

    The frequencies are the replay-based traversal counts: pass the
    ``log`` to have them computed here (``traversal_kwargs`` go to
    :func:`compute_traversal_stats`), or ``stats`` if you already have
    them for this very ``tree``.

    Returns a :class:`~pm4py_ucm.algo.pruning.PruneResult`: ``.tree`` is
    the pruned copy — hand it to :func:`convert_to_ucm` — and
    ``.removed`` lists what went and why.

    What happens to the cases that walked a removed branch is yours to
    choose. By default (``drop_cases=False``) the log is not filtered and
    ``result.log`` is the ``log`` you passed: those cases no longer fit
    the pruned tree, which a fresh :func:`compute_traversal_stats` on it
    reports. With ``drop_cases=True`` (which needs the ``log``),
    ``result.log`` is the log **without** them — mine overlays, scenarios
    and statistics from that one, so they describe the cases the pruned
    model is about. ``result.affected_cases`` says how many cases that
    is either way, as ``(at_least, at_most)`` (equal, the exact count,
    with the statistics :func:`compute_traversal_stats` returns). See :mod:`pm4py_ucm.algo.pruning`.
    """
    from .algo.pruning import prune_infrequent_paths as _prune
    if drop_cases and log is None:
        raise ValueError("drop_cases=True needs the log to drop them from")
    if stats is None:
        if log is None:
            raise ValueError(
                "prune_infrequent_paths needs the log or its traversal stats")
        stats = compute_traversal_stats(tree, log, **traversal_kwargs)
    result = _prune(tree, stats, min_cases=min_cases, min_share=min_share,
                    prune_loops=prune_loops)
    result.log = result.filter_log(log) if drop_cases else log
    return result


# ---------------------------------------------------------------------------
# Model families (attribute-partitioned discovery)
# ---------------------------------------------------------------------------

def suggest_splits(log, **kwargs):
    """Every case attribute a log could be **split** on, best first, with
    the evidence that it separates different processes (issue #167): the
    share of activities exclusive to one value, the vocabulary a value
    uses, the control-flow divergence, and a verdict — ``"split"`` (the
    values are separate processes: mine one model per value with
    :func:`discover_ucm_by_attribute`), ``"split or family"`` (a shared
    vocabulary routed differently: a split shows the models side by
    side, a :func:`discover_ucm_family` compares them) or ``"weak"``.
    Deterministic, no mining. Returns a list of
    :class:`~pm4py_ucm.algo.discovery.families.split_advisor.SplitCandidate`;
    see that module for the thresholds. ``log`` is a pandas DataFrame;
    ``kwargs`` forward the ``*_col`` names and ``max_values``.
    """
    try:
        import pm4py
    except ImportError:  # pragma: no cover
        pm4py = None
    if pm4py is not None and not hasattr(log, "columns"):
        log = pm4py.convert_to_dataframe(log)
    return _families.suggest_splits(log, **kwargs)


def suggest_split(log, **kwargs):
    """The best attribute to split ``log`` on, or ``None`` when every
    attribute would give similar models — the first candidate of
    :func:`suggest_splits` whose verdict is not ``"weak"``."""
    for c in suggest_splits(log, **kwargs):
        if c.verdict != "weak" and not c.similar_to:
            return c
    return None


def rank_partition_attributes(log, **kwargs):
    """Rank a log's case attributes by **discriminative power** — how much the
    process changes across each attribute's values — to advise *which* attribute
    to build a :func:`discover_ucm_family` on.

    Deterministic (no LLM). Returns a list of
    :class:`~pm4py_ucm.algo.discovery.families.advisor.AttributeScore`, best
    first. See that module for the scoring (control-flow divergence + duration
    effect size + cardinality/coverage sanity). ``log`` is a pandas DataFrame;
    ``kwargs`` forward the ``*_col`` names.
    """
    try:
        import pm4py
    except ImportError:  # pragma: no cover
        pm4py = None
    if pm4py is not None and not hasattr(log, "columns"):
        log = pm4py.convert_to_dataframe(log)
    return _families.rank_partition_attributes(log, **kwargs)


def discover_ucm_family(
    log,
    attributes,
    decomposition=None,
    noise_threshold: float = 0.0,
    min_cases: int = 10,
    max_values_per_attribute: int = 12,
    bins: int = 4,
    bin_edges: Optional[Dict[str, Any]] = None,
    other_bucket: bool = True,
    unknown_bucket: bool = True,
    include_values: Optional[Dict[str, Any]] = None,
    ignore_value_case: bool = True,
    case_id_col: str = "case:concept:name",
    parameters: Optional[Dict[str, Any]] = None,
    progress_callback=None,
    validate: bool = True,
    max_enum_cardinality: Optional[int] = None,
    numeric_coercion_threshold: Optional[float] = None,
    prune: Optional[Dict[str, Any]] = None,
):
    """Mine a *family* of UCM models: partition ``log`` by the values
    of 1–2 case-level attributes (e.g. cancer type × age group) and
    discover one model per partition cell.

    Each cell's sub-log runs through the same pipeline as
    :func:`discover_ucm_inductive` — the ``decomposition`` argument is
    simply applied per cell, so the family can be flat or decomposed.
    Enumeration attributes partition by value **case-insensitively**
    by default — ``F`` and ``f`` are one value, displayed as the
    log's most frequent spelling (disable with
    ``ignore_value_case=False`` for genuinely case-significant
    codes); low-count values merge into ``Other`` past
    ``max_values_per_attribute``. Boolean attributes partition by
    ``true``/``false`` (any letter case); numeric attributes are
    binned into ranges (``bins`` quantiles, or explicit
    ``bin_edges={attribute: [edges]}``); missing values go to an
    ``Unknown`` bucket. ``include_values={attribute: [labels]}``
    restricts an attribute to the listed values — cases carrying other
    values are dropped from the family entirely. Observed combinations
    with fewer than ``min_cases`` cases are skipped (recorded on the
    family, shown grayed in the grid rendering).

    Two settings govern how an attribute is *typed* before it is
    partitioned; both default to
    :func:`~pm4py_ucm.algo.discovery.families.partition.partition_log`'s
    own. ``max_enum_cardinality`` is the most distinct values a string
    attribute may have and still be offered as an enumeration.
    ``numeric_coercion_threshold`` is the share of a string column's
    values that must parse as numbers for it to be typed numeric (and so
    binned into ranges): pass a value above ``1.0`` to keep a column of
    numeric strings — codes, say — categorical.

    ``prune`` removes each cell's infrequent paths, as
    :func:`prune_infrequent_paths` does for one tree: a dict with any of
    ``min_cases``, ``min_share``, ``prune_loops`` and ``drop_cases``, e.g.
    ``{"min_share": 0.05}``. The frequencies are those of the cell's own
    cases, so ``min_cases`` is a number of cases *per cell*. With
    ``drop_cases`` the cases that walked a removed path leave their cell,
    and every statistic, overlay and assembly built from the family
    describes the remaining ones (``cell.pruned_cases`` counts them).

    ``validate=True`` (the default) checks each cell's model as it is mined
    and raises :class:`ValueError` if one is malformed, naming the cell. The
    cost is a single pass over that cell's nodes and connections — around a
    thousandth of the mining it sits beside — and it is paid **once, at mine
    time**: rendering the family grid re-reads models that were already
    checked here, so the SVG and PNG paths are untouched.

    Returns a
    :class:`~pm4py_ucm.algo.discovery.families.family.ModelFamily`;
    feed it to :func:`write_ucm_family`, :func:`save_vis_ucm_family`,
    or :func:`assemble_ucm_family`.
    """
    return _families.discover(
        log, attributes,
        decomposition=decomposition,
        noise_threshold=noise_threshold,
        min_cases=min_cases,
        max_values_per_attribute=max_values_per_attribute,
        bins=bins,
        bin_edges=bin_edges,
        other_bucket=other_bucket,
        unknown_bucket=unknown_bucket,
        include_values=include_values,
        ignore_value_case=ignore_value_case,
        case_id_col=case_id_col,
        parameters=parameters,
        progress_callback=progress_callback,
        validate=validate,
        max_enum_cardinality=max_enum_cardinality,
        numeric_coercion_threshold=numeric_coercion_threshold,
        prune=prune,
    )


def write_ucm_family(family, path: str) -> str:
    """Write one ``.jucm`` file per family cell plus a
    ``family_summary.csv`` (cell labels, case counts, coverage, file
    names). ``path`` ending in ``.zip`` produces a single archive;
    otherwise it is treated as a directory."""
    return _families.write_family(family, path)


def write_bpmn_family(
    family,
    path: str,
    assembled: Optional[UCM] = None,
    family_scale: bool = False,
    **options: Any,
) -> str:
    """Write a model family as BPMN 2.0: one ``.bpmn`` per cell (named by
    :meth:`ModelFamily.file_stem`) plus, when ``assembled`` is given, the
    assembled family (see :func:`assemble_ucm_family`) as
    ``family_umbrella.bpmn`` — its dynamic stubs become the inclusive
    choices of :func:`write_bpmn`. ``path`` ending in ``.zip`` produces
    one archive; otherwise it is treated as a directory.

    ``options`` are :func:`write_bpmn`'s. With ``family_scale=True`` and a
    ``heatmap_node`` / ``heatmap_edge`` metric, every file is coloured on
    one **family-wide** range (the cells' and the assembled model's values
    together), so a colour means the same thing in every member."""
    import zipfile as _zipfile
    from .visualization.ucm.variants import classic as _classic

    models = [c.ucm for c in family.cells]
    if assembled is not None:
        models.append(assembled)
    opts = dict(options)
    if family_scale and (opts.get("heatmap_node") or opts.get("heatmap_edge")):
        ns, es = _classic.heat_span(
            models, opts.get("heatmap_node"), opts.get("heatmap_edge"))
        opts.setdefault("node_span", ns)
        opts.setdefault("edge_span", es)

    entries = [(family.file_stem(c) + ".bpmn",
                _bpmn_exporter.serialize_to_string(c.ucm, **opts))
               for c in family.cells]
    if assembled is not None:
        entries.append(("family_umbrella.bpmn",
                        _bpmn_exporter.serialize_to_string(assembled, **opts)))

    if path.lower().endswith(".zip"):
        with _zipfile.ZipFile(path, "w", _zipfile.ZIP_DEFLATED) as zf:
            for name, content in entries:
                zf.writestr(name, content)
    else:
        import os as _os
        _os.makedirs(path, exist_ok=True)
        for name, content in entries:
            with open(_os.path.join(path, name), "w",
                      encoding="utf-8", newline="") as fh:
                fh.write(content)
    return path


def assemble_ucm_family(
    family,
    mode: str = "umbrella",
    **kwargs,
) -> UCM:
    """Assemble a mined family into a single :class:`UCM`.

    ``mode="combined"`` puts every cell model in one URN spec as
    independent root maps (shared responsibility/component
    definitions, one ID counter — the same activity is one definition
    referenced from many maps).

    ``mode="umbrella"`` builds one overarching model: the root map is
    the **shared skeleton** of the cell processes, with a **dynamic
    stub at every point where behaviour diverges**. Each stub's
    plug-ins are the distinct variant sub-maps, guarded by
    preconditions over the partition attributes
    (``cancer_type == Breast && age_group == _40_59``); cells that
    skip a variation point get a pass-through ``skip`` plug-in.
    Behaviourally identical variants share a single plug-in with a
    domain-factored OR'd precondition, and one scenario strategy per
    cell initialises the attribute variables so jUCMNav's traversal
    selects the matching plug-in at every stub. **Resource variation
    counts as variation**: the same activity performed by different
    actors in different cells becomes a variation point too, each
    variant binding the activity to its cells' actor (disable with
    ``resource_variation=False``). Pass ``skeleton=False`` for the
    plain single-stub umbrella (whole cell models as plug-ins).
    By default the strategies are **path scenarios**: each cell's
    sub-log is replayed to emit one executable scenario per
    (combination × behavioural variant), with ``family_variant``
    branch conditions on outside-loop OR-forks and loop-counter
    scaffolding — so different strategies traverse the different
    paths of each combination (``path_scenarios=False`` restores the
    plain one-strategy-per-combination form). Keyword arguments are
    forwarded to
    :func:`~pm4py_ucm.algo.discovery.families.assembly.assemble_umbrella`
    (``root_map_name``, ``stub_name``, ``dedup``, ``strategies``,
    ``group_name``, ``skeleton``, ``resource_variation``,
    ``path_scenarios``, ``max_variants_per_cell``,
    ``max_loop_iterations``) or
    :func:`~pm4py_ucm.algo.discovery.families.assembly.assemble_combined`
    (``urn_name``).

    ``mode="split"`` builds one model split along the attribute: a root
    map with an OR-fork and **one static stub per cell**, each bound to
    that cell's own model. Nothing is merged and no plug-in is shared, so
    each map's overlay comes from exactly its own cell's cases; see
    :func:`discover_ucm_by_attribute`, which wraps the two steps. Keyword
    arguments go to
    :func:`~pm4py_ucm.algo.discovery.families.assembly.assemble_split`
    (``root_map_name``, ``strategies``, ``node_metrics``,
    ``edge_metrics``).

    All modes accept ``validate=True`` (the default), which checks the
    **finished** container and raises :class:`ValueError` if it is not
    structurally well-formed. The check runs once, on the completed model:
    mid-assembly a stub is legitimately arity-invalid until its plug-in
    bindings are wired, so only the finished model is a fair subject."""
    if mode == "combined":
        return _families.assemble_combined(family, **kwargs)
    if mode == "umbrella":
        return _families.assemble_umbrella(family, **kwargs)
    if mode == "split":
        return _families.assemble_split(family, **kwargs)
    raise ValueError(
        f"Unknown assembly mode {mode!r}; expected 'combined', 'umbrella' "
        "or 'split'."
    )


#: Most distinct values an attribute may have for
#: :func:`discover_ucm_by_attribute` to split on it.
SPLIT_MAX_VALUES = 200


def discover_ucm_by_attribute(
    log,
    attribute: str,
    decomposition=None,
    noise_threshold: float = 0.0,
    min_cases: int = 1,
    node_metrics=(),
    edge_metrics=(),
    parameters: Optional[Dict[str, Any]] = None,
    progress_callback=None,
    validate: bool = True,
    return_family: bool = False,
    fit: Optional[Dict[str, int]] = None,
    parts: Optional[list] = None,
    **family_kwargs,
):
    """Mine **one model split along a case attribute**: a root map with one
    stub per value of ``attribute``, each bound to the model mined from that
    value's cases alone.

    For a log that mixes processes (many services, products or case types
    in one file). Mined as a whole, step names shared between unrelated
    processes tie them together and the model follows no real boundary,
    whatever the decomposition; split on the attribute that names the
    process, every value gets its own model, decomposed on its own
    (``decomposition`` is applied per value).

    It is :func:`discover_ucm_family` on the one attribute followed by
    :func:`assemble_ucm_family` with ``mode="split"``, with the
    partitioning set for this purpose: every value is kept as it is (no
    ``Other`` bucket, ``min_cases=1``) and an attribute may have up to
    :data:`SPLIT_MAX_VALUES` distinct values. Nothing is merged or shared
    between values, so every map's overlay (``node_metrics`` /
    ``edge_metrics``, see :func:`annotate_performance`) is computed from
    exactly its own value's cases; the root map's counts are the number of
    cases per value. ``family_kwargs`` are forwarded to
    :func:`discover_ucm_family` (``include_values``, ``bins``, ``prune``
    to remove each value's infrequent paths, ...).

    ``fit``, when a dict is passed, receives the replay totals over the
    values (each case is replayed on its own value's model only).
    ``parts``, when a list is passed, receives the maps of each value, for
    :func:`~pm4py_ucm.algo.discovery.families.assembly.annotate_split` to
    attach the overlays later.

    Returns the :class:`UCM`, or ``(ucm, family)`` with
    ``return_family=True``.
    """
    family_kwargs.setdefault("max_values_per_attribute", 0)
    family_kwargs.setdefault("max_enum_cardinality", SPLIT_MAX_VALUES)
    family = discover_ucm_family(
        log, [attribute],
        decomposition=decomposition,
        noise_threshold=noise_threshold,
        min_cases=min_cases,
        parameters=parameters,
        progress_callback=progress_callback,
        validate=validate,
        **family_kwargs,
    )
    ucm = _families.assemble_split(
        family,
        node_metrics=node_metrics, edge_metrics=edge_metrics,
        progress_callback=progress_callback, validate=validate, fit=fit,
        parts=parts,
    )
    return (ucm, family) if return_family else ucm


def save_vis_ucm_family(
    family,
    file_path: str,
    style: str = "ucm",
    parameters: Optional[Dict[str, Any]] = None,
) -> str:
    """Render the family as a single grid PNG — a vertical stack for
    one partition attribute, a matrix (rows × columns) for two. Every
    panel carries the cell's ``n=… (…%)`` caption; skipped
    combinations render as grayed placeholders.

    Resolution adapts to the family size: rendering aims for
    ``parameters["target_dpi"]`` (default 192 — twice graphviz's
    default, so text stays readable in the export) and backs off
    toward 96 dpi only when the projected composite would exceed
    ``parameters["max_total_pixels"]`` (default 150M). Pass
    ``parameters={"dpi": …}`` to pin an exact resolution instead.

    An **``.svg``** target (by extension or ``parameters["format"]``)
    writes the same rows × columns matrix as a single vector document
    instead — crisp at any zoom, its text selectable, and needing none of
    the DPI machinery. See
    :func:`pm4py_ucm.visualization.ucm.family_grid.render`."""
    from .visualization.ucm import family_grid as _grid
    params = dict(parameters or {})
    params.setdefault("style", style)
    fmt = (params.get("format")
           or Path(file_path).suffix.lstrip(".")).lower()
    if fmt == "svg":
        # Forward any heat-map settings passed the ``classic.apply`` way
        # (``heatmap_node`` / ``heatmap_edge`` tuples + span) to the vector
        # renderer, so an .svg export carries the same heat-map as the .png.
        hn = params.get("heatmap_node")
        he = params.get("heatmap_edge")
        Path(file_path).write_text(
            _grid.render_svg(
                family, style,
                heatmap=bool(hn or he),
                node_metric=hn[0] if hn else None,
                edge_metric=he[0] if he else None,
                heatmap_global=bool(params.get("heatmap_global")),
                node_span=params.get("node_span"),
                edge_span=params.get("edge_span")),
            encoding="utf-8")
        return file_path
    return _grid.render(family, file_path, parameters=params)


def view_ucm_family(
    family,
    style: str = "ucm",
    parameters: Optional[Dict[str, Any]] = None,
):
    """Render the family grid to a temporary PNG and open it in the
    system viewer (Windows); returns the image path."""
    import os
    import tempfile
    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False).name
    save_vis_ucm_family(family, tmp, style=style, parameters=parameters)
    try:
        os.startfile(tmp)  # Windows
    except (AttributeError, OSError):
        pass
    return tmp


def compute_family_stats(family, parameters: Optional[Dict[str, Any]] = None,
                         progress_callback=None, coarsen_loops: bool = True):
    """Comparative statistics for every cell of a mined family — the
    data layer behind :func:`write_family_report` and the web app's
    Compare tab.

    Four levels, all designed for ranking and cross-cell comparison:
    **process** (cases, events, events per case, case-duration
    min/mean/median/max and **total**, behavioural variant counts,
    replay fitness), **activity** (frequency, case coverage, and — for
    interval logs with a ``start_timestamp`` column — service-time
    min/mean/median/max/total per activity), **edge** (directly-follows
    frequency and waiting times), and **choice** (OR-fork
    branch counts *aligned across cells* through the family's shared
    skeleton, so the same decision point is one comparable row for
    every combination).

    Needs ``family.log_df`` — call it right after
    :func:`discover_ucm_family` (the result carries no DataFrames and
    stays small). ``parameters`` may override the column names
    (``case_id_col``, ``activity_col``, ``timestamp_col``,
    ``start_timestamp_col``); the case-id column defaults to the one the
    family was mined with, and name the log's ``cost_columns`` (see
    :mod:`pm4py_ucm.algo.cost`) to add each cell's cost per case and
    per activity, with a ``currency`` label for the report.
    ``coarsen_loops`` (default ``True``) counts
    behavioural variants with loop iterations collapsed to
    ``{0, 1, >=2}``, as :func:`discover_scenarios` does; pass ``False`` to
    tell every iteration count apart. Returns a
    :class:`~pm4py_ucm.algo.discovery.families.stats.FamilyStats`
    with pandas helpers (``process_frame``, ``activity_frame``,
    ``edge_frame``, ``choice_count_frame``, ``choice_share_frame``) and a
    JSON-ready ``to_dict``. Every metric is defined in ``docs/metrics.md``."""
    params = dict(parameters or {})
    return _families.compute_family_stats(
        family,
        case_id_col=params.get(
            "case_id_col",
            getattr(family, "case_id_col", "case:concept:name")),
        activity_col=params.get("activity_col", "concept:name"),
        timestamp_col=params.get("timestamp_col", "time:timestamp"),
        start_timestamp_col=params.get(
            "start_timestamp_col", "start_timestamp"),
        coarsen_loops=coarsen_loops,
        progress_callback=progress_callback,
        cost_columns=params.get("cost_columns"),
        currency=str(params.get("currency") or ""),
        calendar=params.get("calendar"),
    )


def write_family_report(
    family,
    path: str,
    stats=None,
    title: Optional[str] = None,
    images: bool = True,
    style: str = "ucm",
    heat: Optional[Dict[str, Any]] = None,
) -> str:
    """Write a **self-contained interactive HTML report** comparing the
    family's processes — sortable heat-mapped statistics tables, a
    pair-comparison view (any two combinations side by side, with
    their model images and per-activity deltas), aligned OR-fork
    branch-share bars, and a model gallery. One file, no external
    dependencies: it opens offline in any browser and can be archived
    as supplementary material for a paper.

    ``stats`` defaults to :func:`compute_family_stats` on the family
    (which then needs ``family.log_df``); pass a precomputed
    ``FamilyStats`` when the log has been dropped. ``images=False``
    (or a machine without the graphviz binary) omits the embedded
    per-cell model images; ``style`` picks their notation (``"ucm"``
    or ``"bpmn"``). ``heat`` (optional) forwards performance heat-map
    kwargs — ``heatmap`` / ``node_metric`` / ``edge_metric`` /
    ``heatmap_global`` and an explicit ``node_span`` / ``edge_span`` — to the
    embedded per-cell images, so the report can carry the same heat-map as the
    web app's views. Returns ``path``."""
    return _families.write_family_report(
        family, path, stats=stats, title=title,
        images=images, style=style, heat=heat,
    )


def discover_handover(
    log,
    resource_attribute=None,
    *,
    tree=None,
    mode: str = "model",
    **kwargs,
) -> "_handover.HandoverNetwork":
    """Mine the hand-over of work between performers.

    Who hands work to whom, how often, in how many cases, and with what
    delay (median and P90) — the organisational view behind the UCM's
    components. Performers are read from ``resource_attribute`` (a name,
    a comma-separated priority list, or a list; ``None`` tries
    ``org:resource``, ``org:role``, ``org:group``, the UCM's own order).

    By default (``mode="model"``) hand-offs are counted **along the
    replayed model**: pass ``tree``, the process tree the model was mined
    from (``discover_scenarios`` and the web app keep it). Each case is
    replayed and a hand-off is counted on every model edge the case
    walks, so a parallel block hands work from the fork's predecessor to
    every branch and the counts conserve with the traversal counts; a
    non-fitting case is counted along its aligned path. A performer
    handing work to itself is folded into the node (``kept``), not drawn
    as an edge. ``mode="trace"`` counts consecutive events instead, the
    directly-follows definition PM4Py's social network uses. See
    :mod:`pm4py_ucm.algo.handover`.

    Typical use::

        tree = pm4py.discover_process_tree_inductive(log, noise_threshold=0.2)
        net = pm4py_ucm.discover_handover(log, "org:role", tree=tree)
        for edge in net.top_edges(10):
            print(edge.source, "→", edge.target, edge.count, edge.median_delay)
        pm4py_ucm.save_vis_handover(net, "handover.svg", heatmap=True)
    """
    return _handover.discover_handover(
        log, resource_attribute, tree=tree, mode=mode, **kwargs)


def view_handover(net, **kwargs) -> None:
    """Render a hand-over network (see :func:`discover_handover`) and open
    it in the system viewer. Keyword arguments go to
    :func:`pm4py_ucm.visualization.handover.handover_graph`
    (``heatmap=True`` colours edges by median delay; ``min_count`` and
    ``top`` thin the edges)."""
    from .visualization import handover as _hviz
    _visualizer.view(_hviz.handover_graph(net, **kwargs))


def save_vis_handover(net, file_path: str, **kwargs) -> str:
    """Render a hand-over network to ``file_path``. An ``.svg`` target gets
    hover text on every performer and hand-off; any other extension
    (``.png``, ``.pdf`` …) goes through graphviz. Keyword arguments as in
    :func:`view_handover`."""
    from .visualization import handover as _hviz
    if Path(file_path).suffix.lower() == ".svg":
        Path(file_path).write_text(_hviz.handover_svg(net, **kwargs),
                                   encoding="utf-8")
        return file_path
    return _visualizer.save(_hviz.handover_graph(net, **kwargs), file_path)


def save_vis_ucm(
    ucm: UCM,
    file_path: str,
    style: str = "ucm",
    parameters: Optional[Dict[str, Any]] = None,
    map: Optional[str] = None,
) -> str:
    """Render the UCM and save the resulting image to ``file_path``.

    See :func:`view_ucm` for the ``style`` and ``map`` parameters. When
    the UCM has multiple maps and ``map`` is left as ``None``, all maps
    are composed vertically into a single image (root map at the top,
    plug-in maps below in pre-order); each panel carries a title strip
    with the map's name, and adjacent panels are separated by a thin
    horizontal rule.

    The output format is taken from ``file_path``'s extension (or an
    explicit ``parameters["format"]``). An **``.svg``** target produces a
    single self-contained vector document — crisp at any zoom, its text
    selectable — in which each stub is hyperlinked to its plug-in map's
    panel (a single plug-in links directly; a dynamic multi-binding stub
    carries a small picker), so a decomposed model is navigable when the
    SVG is opened in a browser or the web viewer. Any other extension
    (``.png``, ``.pdf`` …) goes through graphviz as before."""
    params = dict(parameters or {})
    params.setdefault("style", style)
    fmt = (params.get("format")
           or Path(file_path).suffix.lstrip(".")).lower()
    if fmt == "svg" and map is None:
        # One navigable vector document for the whole model (single map or
        # a stacked, stub-linked decomposition) — the same renderer the
        # web app and the HTML reports use.
        from .visualization.ucm import svg as _svg
        Path(file_path).write_text(
            _svg.model_to_svg(ucm, style), encoding="utf-8")
        return file_path
    if len(ucm.maps) > 1 and map is None:
        from .visualization.ucm import stacked as _stacked
        return _stacked.render(ucm, file_path, parameters=params)
    if map is not None:
        params["map_name"] = map
    gviz = _visualizer.apply(ucm, parameters=params)
    return _visualizer.save(gviz, file_path)
