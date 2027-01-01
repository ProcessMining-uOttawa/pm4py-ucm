"""From a project's settings to its log, its model and its scenarios.

What the exported script does, as functions (``docs/mcp_server.md`` §4): the
log is priced, pseudonymised and filtered, the tree is mined and pruned. The
MCP server computes with these. The web app has the same steps inside its
cached wrappers, and the parity corpus holds the three to one another.

``config`` is a project's ``config`` block with every setting present
(:func:`complete`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from .costing import active, effective_columns, in_spec
from .filters import apply_log_filters, as_hashable
from .registry import as_dict, defaults


def complete(config: Mapping[str, Any]) -> Dict[str, Any]:
    """``config`` with the registry's defaults for what it lacks. Ids this
    version does not know are kept."""
    return {**defaults(), **config}


@dataclass(frozen=True)
class AnalysedLog:
    """The log that everything is computed from."""

    log: Any
    #: The columns whose sum is the cost of an event; empty without costs.
    cost_columns: Tuple[str, ...] = ()
    #: The business calendar durations are counted on, or ``None``.
    calendar: Any = None


def _log_cost_columns(raw: Any, config: Mapping[str, Any]) -> List[str]:
    from ..algo.cost import resolve_cost_columns
    return resolve_cost_columns(raw, config["cost_columns"])


def resolved(config: Mapping[str, Any], raw: Any) -> Dict[str, Any]:
    """``config`` with what it leaves to be detected written out: the cost
    columns. The exported script detects nothing (``None`` is no costs
    there), so a project is resolved before it is saved or exported."""
    out = dict(config)
    if out["cost_columns"] is None:
        out["cost_columns"] = _log_cost_columns(raw, config)
    return out


def analysed_log(raw: Any, config: Mapping[str, Any]) -> AnalysedLog:
    """Price, pseudonymise, rename and filter ``raw``."""
    from ..util.timing import calendar_from

    spec = as_hashable(as_dict(config["filter_spec"]).items())
    model = config["cost_model"]
    calendar = config["business_calendar"]
    own = _log_cost_columns(raw, config)
    if active(model):
        spec = in_spec(spec, model, calendar)
    on_clock = calendar if config["clock"] == "working" else None
    privacy = dict(spec).get("pseudonymise")
    if on_clock and privacy:
        # The log below names pseudonyms, and its dates may have moved.
        from ..util.privacy import pseudonymise, translate_calendar
        keys = ("cases", "resources", "roles", "time_shift", "case_jitter",
                "seed")
        opts = dict(privacy)
        _log, mapping = pseudonymise(
            raw, attributes=dict(opts.get("attributes") or ()),
            **{k: opts[k] for k in keys if k in opts})
        on_clock = translate_calendar(on_clock, mapping)
    return AnalysedLog(apply_log_filters(raw, spec),
                       effective_columns(own, model),
                       calendar_from(on_clock))


def case_attribute(ready: AnalysedLog, attribute: str) -> Any:
    """Which value of ``attribute`` each case of the log has, as written, with
    one spelling and in groups, and whether it is missing, set after the
    first event or one of several
    (:class:`~pm4py_ucm.algo.case_attributes.CaseAttribute`). Whatever groups
    the cases of a project by an attribute reads this."""
    from ..algo.case_attributes import project_case_attribute
    return project_case_attribute(ready.log, attribute)


def case_attributes(log: Any, *, origins: bool = False,
                    max_values: Optional[int] = None) -> Dict[str, Any]:
    """Every case attribute of ``log`` (an :class:`AnalysedLog` or a table),
    by its column, as :func:`case_attribute` gives one. A list of attributes,
    of their values and of how many cases have each reads this, in the web
    app and in the MCP server, so that a value counted in one is the cases
    chosen in the other. ``origins`` adds where each value comes from;
    ``max_values`` is the most values an attribute may have."""
    from ..algo.case_attributes import project_case_attributes
    table = log.log if isinstance(log, AnalysedLog) else log
    return project_case_attributes(table, origins=origins,
                                   max_enum_cardinality=max_values)


def resource_parameters(config: Mapping[str, Any]) -> Dict[str, Any]:
    """The library's ``parameters`` for the performers of the model."""
    from ..util.names import attribute_names

    names = attribute_names(config["resource_attribute"] or "")
    if not names:
        return {"resource_attribute": False}
    return {"resource_attribute": names[0] if len(names) == 1 else names,
            "resource_parameters": {
                "min_support": float(config["min_support"])}}


def decomposition(config: Mapping[str, Any]) -> Any:
    """The setting (``"off"`` or pairs) as the library takes it."""
    spec = config["decomposition"]
    return "off" if spec in (None, "off", "", [], {}) else as_dict(spec)


@dataclass(frozen=True)
class MinedTree:
    tree: Any
    #: The log it stands for: without the cases that walked a pruned branch
    #: when the settings drop them.
    log: Any
    #: Branches removed, and the cases that walked one (at least, at most).
    pruned: int = 0
    pruned_cases: Tuple[int, int] = (0, 0)
    activities_removed: Sequence[str] = field(default_factory=tuple)


def mine_tree(log: Any, config: Mapping[str, Any], *,
              miner: Optional[str] = None) -> MinedTree:
    """The process tree of an analysed log, its infrequent paths removed."""
    from .. import prune_infrequent_paths
    from ..algo.discovery.miner import discover_process_tree

    tree = discover_process_tree(
        log, noise_threshold=float(config["noise_threshold"]), miner=miner)
    cases, share = config["prune_min_cases"], config["prune_min_share"]
    if not (cases or share):
        return MinedTree(tree, log)
    got = prune_infrequent_paths(
        tree, log, min_cases=int(cases), min_share=float(share),
        drop_cases=bool(config["prune_drop_cases"]))
    return MinedTree(got.tree, got.log, len(got.removed),
                     tuple(got.affected_cases),
                     tuple(got.removed_activities))


def scenarios(mined: MinedTree, config: Mapping[str, Any], *,
              progress: Optional[Callable[..., Any]] = None,
              describe_case_ids: bool = False) -> Tuple[Any, Any]:
    """``(ucm, clustering)``: the model with one scenario per variant."""
    from .. import discover_scenarios
    return discover_scenarios(
        mined.log,
        parameters={"process_tree": mined.tree,
                    **resource_parameters(config)},
        decomposition=decomposition(config),
        condition_strategy=config["scenario_strategy"],
        group_name=config["scenario_group_name"],
        max_loop_iterations=int(config["scenario_max_loop_iterations"]),
        decision_tree_max_depth=int(
            config["scenario_decision_tree_max_depth"]),
        progress_callback=progress, describe_case_ids=describe_case_ids)


def model(mined: MinedTree, config: Mapping[str, Any]) -> Any:
    """The model of the whole log without scenarios: one map set."""
    import pm4py_ucm
    return pm4py_ucm.discover_ucm_inductive(
        mined.log, parameters={"process_tree": mined.tree,
                               **resource_parameters(config)},
        decomposition=decomposition(config))


@dataclass(frozen=True)
class SplitModel:
    """A model with one part per value of ``split_attribute``, each mined
    from the cases of its value. There is no tree of the whole log."""

    ucm: Any
    family: Any
    #: The maps of each value (``assembly.SplitPart``).
    parts: Sequence[Any]
    #: The log, without the cases that walked a pruned branch when the
    #: settings drop them; the branches removed over all the parts.
    mined: MinedTree
    #: The replay of each cell, once it is made.
    replays: List[Any] = field(default_factory=list)

    def replay(self) -> List[Any]:
        """The cases of each value on its model: replayed once, for the
        figures and for the count of the cases that fit."""
        from ..algo.discovery.families.assembly import replay_cell
        if not self.replays:
            self.replays.extend([replay_cell(self.family, cell)
                                 for cell in self.family.cells])
        return self.replays

    def annotate(self, node_metrics: Sequence[str],
                 edge_metrics: Sequence[str]) -> None:
        """The figures of each value's own cases, on its maps."""
        from ..algo.discovery.families.assembly import annotate_split
        from ..algo.performance import TRAVERSAL_METRICS
        counted = any(m in TRAVERSAL_METRICS
                      for m in (*node_metrics, *edge_metrics))
        annotate_split(self.ucm, self.family, self.parts,
                       node_metrics=node_metrics, edge_metrics=edge_metrics,
                       replays=self.replay() if counted else None)

    def fit(self) -> Dict[str, int]:
        """The replay of the cases, each on the model of its value."""
        return {key: sum(int(getattr(r, key)) for r in self.replay())
                for key in ("total_cases", "fitting_cases",
                            "repaired_cases", "unexplained_cases")}


def split_model(ready: AnalysedLog, config: Mapping[str, Any]) -> SplitModel:
    """The model split along ``split_attribute``, as the web app mines it:
    from the analysed log, each part pruned on its own."""
    import pm4py_ucm
    prune = None
    if config["prune_min_cases"] or config["prune_min_share"]:
        prune = {"min_cases": config["prune_min_cases"],
                 "min_share": config["prune_min_share"],
                 "drop_cases": config["prune_drop_cases"]}
    # The clock and the costs are those of the figures of the parts.
    params = resource_parameters(config)
    if ready.cost_columns:
        params["cost_columns"] = list(ready.cost_columns)
    if ready.calendar is not None:
        params["calendar"] = ready.calendar
    parts: List[Any] = []
    ucm, family = pm4py_ucm.discover_ucm_by_attribute(
        ready.log, config["split_attribute"],
        decomposition=decomposition(config),
        noise_threshold=float(config["noise_threshold"]),
        parameters=params, prune=prune, return_family=True, parts=parts)
    log = ready.log
    if family.pruned_case_ids:
        log = log[~log["case:concept:name"].astype(str).isin(
            set(family.pruned_case_ids))]
    removed = [c.prune.removed for c in family.cells if c.prune is not None]
    return SplitModel(ucm, family, parts, MinedTree(
        None, log, sum(map(len, removed))))
