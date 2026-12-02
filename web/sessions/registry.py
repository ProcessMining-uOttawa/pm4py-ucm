"""The Session Parameter Registry — the single source of truth for *what* a
project stores (``docs/sessions.md`` §4–§6).

Streamlit-free: the app gathers the current settings into a ``{id: value}``
mapping and calls :func:`collect`, and seeds a loaded project back into its
session state. Most settings are a single widget, so their ``Param`` also
names that widget's session key and how a restore reaches it (``bind``):
:func:`gather_bound` and :func:`restore_bound` then read and write them
generically, from a plain state mapping, and adding such a setting is one
:data:`REGISTRY` line plus the widget (issue #174). The few settings that
need more than a key (the decomposition, the filters, the CSV mapping …)
keep ``bind="custom"`` and their hand-written code in the app's gather and
``_apply_project_config``. :func:`collect` refuses a mapping that doesn't
match the registry (an unknown id, or a missing one), so the app's gather
and this list can't silently drift apart.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import (Any, Callable, Dict, List, Mapping, MutableMapping,
                    Optional, Tuple)

#: The app's "nothing chosen" option in a selectbox (``_NONE_OPT``).
NONE_OPT = "(none)"

#: How a restore reaches a bound parameter's widget (docs/sessions.md §5, §7):
#: ``key`` writes the widget key (a sidebar widget that passes no ``value=``);
#: ``sticky`` writes the ``_keep::`` mirror and drops the live key (a
#: main-area widget wrapped in ``_sticky``); ``slot`` writes the one-shot
#: restore slot that ``_rv`` reads, and drops the key and the mirror (a widget
#: that passes ``value=``); ``custom`` is gathered and restored by hand in the
#: app.
BINDS = ("key", "sticky", "slot", "custom")


@dataclass(frozen=True)
class Param:
    """One persisted setting, and (for most) the widget that edits it."""

    id: str
    category: str          # "miner" | "transform" | "performers" | "overlay"
    #                        | "csv" | "scenarios" | "simulation" | "family"
    #                        | "compare" | "view"
    default: Any = None
    #: The session-state key of the widget that edits it (None: no widget).
    widget: Optional[str] = None
    #: One of :data:`BINDS`.
    bind: str = "custom"
    #: Project value -> widget value on restore. Returning None, or raising
    #: ValueError / TypeError, leaves the widget at its default.
    to_widget: Optional[Callable[[Any], Any]] = None
    #: Widget value -> project value on save.
    from_widget: Optional[Callable[[Any], Any]] = None
    #: Other controls that feed this parameter (custom ones), for the drift
    #: guard's widget map only.
    widgets: Tuple[str, ...] = ()

    def __post_init__(self):
        if self.bind not in BINDS:
            raise ValueError(f"{self.id}: bind must be one of {BINDS}")
        if self.bind != "custom" and not self.widget:
            raise ValueError(f"{self.id}: a bound parameter needs a widget")


def _int(v):
    return int(v)


def _float(v):
    return float(v)


def _str(v):
    return str(v or "")


def _at_least_one(v):
    return max(1, int(v or 1))


def _or_none(v):
    """Empty -> None, so the restore leaves the widget's own default."""
    return v or None


def _none_opt(v):
    return v or NONE_OPT


def _from_none_opt(v):
    return None if v in (None, NONE_OPT) else v


def _sim_mode(v):
    # An identifier, never the radio's label; anything else is ignored.
    return v if v in ("coverage", "compare") else None


#: The persisted parameters. Order is for humans; ids are the contract.
#: **To add a setting** edited by one widget: add a `Param` here naming the
#: widget's key and its ``bind`` — the app's generic gather and restore then
#: carry it (docs/sessions.md §17). The positional fields after the default
#: are ``widget, bind, to_widget, from_widget``.
REGISTRY: Tuple[Param, ...] = (
    # Inductive miner + rendering.
    Param("noise_threshold", "miner", 0.2, "cfg_noise", "key", _float,
          _float),
    Param("min_support", "miner", 0.0, "cfg_min_support", "key", _float,
          _float),
    # "ucm" | "bpmn" in a project; the toolbar's "UCM" | "BPMN" on screen.
    Param("notation", "miner", "bpmn", "cfg_notation", "key",
          lambda v: "BPMN" if v == "bpmn" else "UCM",
          lambda v: str(v).lower()),
    Param("decomposition", "miner", "off",      # "off" | list of [k, v] pairs
          widget="cfg_decomp_preset"),
    # Split the Model view's model along a case attribute: one stub per
    # value, each bound to the model mined from that value's cases. None =
    # one model for the whole log.
    Param("split_attribute", "miner", None, "cfg_split_attr", "sticky",
          _none_opt, _from_none_opt),
    # Infrequent paths removed from the mined tree (pm4py_ucm.
    # prune_infrequent_paths): a branch walked by fewer cases than the
    # first, or below the second as a share (a FRACTION, 0.05 = 5 %) of its
    # decision point. Both 0 = off. ``prune_drop_cases`` says what happens
    # to the cases that walked a removed path: False keeps them in the log
    # (they no longer fit the model), True drops them.
    Param("prune_min_cases", "miner", 0, widget="cfg_prune_cases"),
    Param("prune_min_share", "miner", 0.0, widget="cfg_prune_share"),
    Param("prune_drop_cases", "miner", False, widget="cfg_prune_drop"),
    # Performers.
    Param("resource_attribute", "performers", "org:role",
          widget="cfg_resource_choice", widgets=("cfg_resource_custom",)),
    # Performance overlay.
    Param("overlay_nodes", "overlay", []),
    Param("overlay_edges", "overlay", []),
    # Whether the traversal metrics may replay the log on the model. Off, the
    # traversal metrics fall back to their event-based counterparts at render
    # time — but the picks above still record what the user ASKED for, so
    # switching replay back on restores the conserving counts.
    Param("overlay_replay", "overlay", True),
    Param("overlay_heatmap", "overlay", False),
    # Heat-map scale: "local" (per map) | "global" (whole model) | "family"
    # (one shared scale across all Family/Compare cells). Superseded the earlier
    # boolean overlay_heatmap_global; a project written by an older app is
    # migrated on load (see _apply_project_config).
    Param("overlay_heatmap_scope", "overlay", "local"),
    # Pre-mining transforms (rename lives inside the filter spec).
    Param("filter_spec", "transform", []),      # list of [key, value] pairs
    # Column mapping of a CSV / Excel / Parquet log (case, activity,
    # timestamp, role, resource; optional day-first, start, worksheet).
    Param("csv_columns", "csv", None),
    # Scenario synthesis.
    Param("scenario_strategy", "scenarios", "variant", "cond_strategy",
          "key"),
    Param("scenario_group_name", "scenarios", "MinedScenarios",
          "cfg_group_name", "slot"),
    Param("scenario_max_loop_iterations", "scenarios", 2,
          "cfg_scn_max_loop", "slot", _int, _int),
    Param("scenario_decision_tree_max_depth", "scenarios", 3,
          "cfg_scn_dt_depth", "slot", _int, _int),
    # Scenario simulation (the Scenarios view's Simulation section). The mode
    # is stored as an IDENTIFIER, never the radio's label — see docs/sessions.md
    # and the ``active_view`` note below.
    Param("simulation_mode", "simulation", "coverage",  # "coverage" | "compare"
          "sim_mode", "sticky", _sim_mode),
    # Scenario NAMES, not indices: a resumed project may re-mine to a different
    # scenario count, and a name that no longer exists is dropped on restore
    # rather than silently selecting somebody else's scenario.
    Param("simulation_scenarios", "simulation", [],     # coverage highlight
          "sim_cov_picks", "sticky", lambda v: list(v or []) or None,
          lambda v: list(v or [])),
    Param("simulation_a", "simulation", None,           # compare mode
          "sim_a", "sticky", _or_none),
    Param("simulation_b", "simulation", None, "sim_b", "sticky", _or_none),
    # Model families.
    Param("family_attrs", "family", []),
    Param("family_min_cases", "family", 10, "cfg_family_min_cases",
          "sticky", _int, _int),
    Param("family_max_values", "family", 8, "cfg_family_max_values",
          "sticky", _int, _int),
    Param("family_bins", "family", 4, "cfg_family_bins", "sticky", _int,
          _int),
    Param("family_include_values", "family", None),
    Param("family_dedup", "family", False),
    # Hand-over of work (the Organisation view, #198): whether the network was
    # mined this session, and its picture's edge colouring ("count",
    # "delay" or "cost") and threshold. A resumed project with the first
    # set mines it again without a click. An older project's boolean
    # ``handover_heatmap`` (true = "delay") is still read on restore.
    Param("handover_mined", "handover", False, widget="_handover_flag"),
    Param("handover_colour", "handover", "count", "ho_colour", "sticky",
          lambda v: str(v or "count"), str),
    Param("handover_min_count", "handover", 1, "ho_min", "sticky",
          _at_least_one, _at_least_one),
    # Costs (stage 0, issue #175): the log's cost columns as chosen in the
    # sidebar (None = not chosen yet, detect; [] = none) and the currency
    # label shown after a cost.
    Param("cost_columns", "cost", None, widget="cfg_cost_cols"),
    Param("currency", "cost", "", "cfg_currency", "key", _str, _str),
    # Compare.
    Param("compare_a", "compare", None, "cmp_cell_a", "slot"),
    Param("compare_b", "compare", None, "cmp_cell_b", "slot"),
    # Which view is open.
    Param("active_view", "view", "Model", "view", "key"),
)

_BY_ID: Dict[str, Param] = {p.id: p for p in REGISTRY}


#: The app's settings controls, each mapped to the parameter that carries it
#: in a project — derived from the registry's ``widget`` / ``widgets``.
#: ``tests/test_session_param_drift.py`` scans the app for every
#: ``key="cfg_…"`` widget, every ``_sticky("…")`` key and every
#: ``def _…_flag(`` session flag, and fails when one is neither here nor in
#: :data:`NOT_PERSISTED`: a new setting widget then cannot be added without
#: deciding whether a project keeps it. Several widgets may feed one
#: parameter.
WIDGET_PARAMS: Dict[str, str] = {
    w: p.id for p in REGISTRY
    for w in ((p.widget,) if p.widget else ()) + p.widgets
}

#: Settings-shaped widget keys a project deliberately does not keep, each
#: with the reason — the other half of the same guard.
NOT_PERSISTED: Dict[str, str] = {
    "model_svg_height": "a display preference (the Model diagram window's "
                        "height), not part of the analysis",
    "family_tab": "a display choice (the Family view's open tab: Cells, "
                  "Compare or Report), not part of the analysis",
    "scn_tab": "a display choice (the Scenarios view's open tab: "
               "Scenarios, Conditions or Simulation), not part of the "
               "analysis",
    "cfg_prune_on": "derived on restore: the Infrequent paths section is "
                    "open exactly when prune_min_cases or prune_min_share "
                    "is set",
}


def param_ids() -> List[str]:
    """All registered ids (stable order)."""
    return [p.id for p in REGISTRY]


def defaults() -> Dict[str, Any]:
    """The registry's default value for every id (stable order).

    Used by consumers (e.g. the Python code exporter) that need a full
    ``{id: value}`` mapping when a project only stores the non-default keys.
    """
    return {p.id: p.default for p in REGISTRY}


def bound() -> List[Param]:
    """The parameters the generic gather / restore carry (``bind`` is not
    ``"custom"``)."""
    return [p for p in REGISTRY if p.bind != "custom"]


def gather_bound(state: Mapping[str, Any],
                 slot: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """The project value of every bound parameter, read from ``state`` (the
    app's ``st.session_state``): the widget's live key, else its ``_keep::``
    mirror (a main-area widget whose view is not open), else a restore slot
    not yet consumed (a project just loaded, its view not opened since),
    else the registry default."""
    slot = slot or {}
    out: Dict[str, Any] = {}
    for p in bound():
        k = p.widget
        for src, key in ((state, k), (state, f"_keep::{k}"), (slot, k)):
            if key in src:
                v = src[key]
                out[p.id] = p.from_widget(v) if p.from_widget else v
                break
        else:
            out[p.id] = p.default
    return out


def restore_bound(cfg: Mapping[str, Any], state: MutableMapping[str, Any],
                  slot: MutableMapping[str, Any]) -> None:
    """Seed every bound parameter present in a project's ``cfg`` into
    ``state`` (or the restore ``slot``), the way its ``bind`` says. A
    parameter absent from the file, or one whose value its ``to_widget``
    rejects, keeps the widget's default."""
    for p in bound():
        if p.id not in cfg:
            continue
        v = cfg[p.id]
        if p.to_widget:
            try:
                v = p.to_widget(v)
            except (TypeError, ValueError):
                continue
        if v is None:
            continue
        k = p.widget
        if p.bind == "key":
            state[k] = v
        elif p.bind == "sticky":
            # The mirror is what _sticky reads on the widget's next render;
            # a live key would win over it, so drop that.
            state.pop(k, None)
            state[f"_keep::{k}"] = v
        else:  # "slot": _rv's value= default only applies to a fresh widget
            state.pop(k, None)
            state.pop(f"_keep::{k}", None)
            slot[k] = v


def _jsonify(v: Any) -> Any:
    """Normalise a value to JSON-safe form (tuples/sets → lists, recursively)."""
    if isinstance(v, (list, tuple)):
        return [_jsonify(x) for x in v]
    if isinstance(v, set):
        return sorted(_jsonify(x) for x in v)
    if isinstance(v, dict):
        return {str(k): _jsonify(x) for k, x in v.items()}
    return v


def collect(values: Mapping[str, Any]) -> Dict[str, Any]:
    """Serialise a ``{id: value}`` gather into the project ``config`` block.

    Enforces the registry contract so the app can't drift:

    * an id in ``values`` that isn't registered → :class:`KeyError`;
    * a registered id missing from ``values`` → :class:`KeyError`.

    (Pass a registered id's value as its default explicitly if it doesn't
    apply right now — that keeps "what the app knows" and "what we persist"
    provably aligned.)
    """
    ids = set(_BY_ID)
    given = set(values)
    unknown = given - ids
    if unknown:
        raise KeyError(
            f"Not registered as persistable session params: "
            f"{sorted(unknown)}. Add a Param in web/sessions/registry.py "
            f"or drop it from the app's gather.")
    missing = ids - given
    if missing:
        raise KeyError(
            f"App gather is missing registered session params: "
            f"{sorted(missing)}. Gather them, or remove their Param.")
    return {pid: _jsonify(values[pid]) for pid in param_ids()}
