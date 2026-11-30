"""The Session Parameter Registry — the single source of truth for *what* a
project stores (``docs/sessions.md`` §4–§6).

Streamlit-free and value-oriented: the app gathers the current settings into a
``{id: value}`` mapping and calls :func:`collect`; on load the app seeds them
back itself (``_apply_project_config``). Keeping the *list of ids* here — not
inlined in the app — is what stops persistence rotting as the app grows:
adding a setting is one :data:`REGISTRY` entry, and :func:`collect` refuses a
mapping that doesn't match the registry (an unknown id, or a missing one), so
the app's gather and this list can't silently drift apart.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Tuple


@dataclass(frozen=True)
class Param:
    """One persisted setting."""

    id: str
    category: str          # "miner" | "transform" | "performers" | "overlay"
    #                        | "csv" | "scenarios" | "simulation" | "family"
    #                        | "compare" | "view"
    default: Any = None


#: The persisted parameters. Order is for humans; ids are the contract.
#: **To add a setting:** add a `Param` here and gather it in the app (a test
#: enforces the two stay in lock-step — see tests/test_sessions_registry.py).
REGISTRY: Tuple[Param, ...] = (
    # Inductive miner + rendering.
    Param("noise_threshold", "miner", 0.2),
    Param("min_support", "miner", 0.0),
    Param("notation", "miner", "bpmn"),         # "ucm" | "bpmn"
    Param("decomposition", "miner", "off"),     # "off" | list of [k, v] pairs
    # Split the Model view's model along a case attribute: one stub per
    # value, each bound to the model mined from that value's cases. None =
    # one model for the whole log.
    Param("split_attribute", "miner", None),
    # Infrequent paths removed from the mined tree (pm4py_ucm.
    # prune_infrequent_paths): a branch walked by fewer cases than the
    # first, or below the second as a share (a FRACTION, 0.05 = 5 %) of its
    # decision point. Both 0 = off. ``prune_drop_cases`` says what happens
    # to the cases that walked a removed path: False keeps them in the log
    # (they no longer fit the model), True drops them.
    Param("prune_min_cases", "miner", 0),
    Param("prune_min_share", "miner", 0.0),
    Param("prune_drop_cases", "miner", False),
    # Performers.
    Param("resource_attribute", "performers", "org:role"),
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
    Param("scenario_strategy", "scenarios", "variant"),
    Param("scenario_group_name", "scenarios", "MinedScenarios"),
    Param("scenario_max_loop_iterations", "scenarios", 2),
    Param("scenario_decision_tree_max_depth", "scenarios", 3),
    # Scenario simulation (the Scenarios view's Simulation section). The mode
    # is stored as an IDENTIFIER, never the radio's label — see docs/sessions.md
    # and the ``active_view`` note below.
    Param("simulation_mode", "simulation", "coverage"),   # "coverage" | "compare"
    # Scenario NAMES, not indices: a resumed project may re-mine to a different
    # scenario count, and a name that no longer exists is dropped on restore
    # rather than silently selecting somebody else's scenario.
    Param("simulation_scenarios", "simulation", []),      # coverage highlight
    Param("simulation_a", "simulation", None),            # compare mode
    Param("simulation_b", "simulation", None),
    # Model families.
    Param("family_attrs", "family", []),
    Param("family_min_cases", "family", 10),
    Param("family_max_values", "family", 8),
    Param("family_bins", "family", 4),
    Param("family_include_values", "family", None),
    Param("family_dedup", "family", False),
    # Hand-over of work (the Model view's section): whether the network was
    # mined this session, and its picture's edge colouring ("count",
    # "delay" or "cost") and threshold. A resumed project with the first
    # set mines it again without a click. An older project's boolean
    # ``handover_heatmap`` (true = "delay") is still read on restore.
    Param("handover_mined", "handover", False),
    Param("handover_colour", "handover", "count"),
    Param("handover_min_count", "handover", 1),
    # Costs (stage 0, issue #175): the log's cost columns as chosen in the
    # sidebar (None = not chosen yet, detect; [] = none) and the currency
    # label shown after a cost.
    Param("cost_columns", "cost", None),
    Param("currency", "cost", ""),
    # Compare.
    Param("compare_a", "compare", None),
    Param("compare_b", "compare", None),
    # Which view is open.
    Param("active_view", "view", "Model"),
)

_BY_ID: Dict[str, Param] = {p.id: p for p in REGISTRY}


#: The app's settings controls, each mapped to the parameter that carries it
#: in a project. ``tests/test_session_param_drift.py`` scans
#: ``streamlit_app_v6.py`` for every ``key="cfg_…"`` widget, every
#: ``_sticky("…")`` key and every ``def _…_flag(`` session flag, and fails
#: when one is neither here nor in :data:`NOT_PERSISTED`: a new setting
#: widget then cannot be added without deciding whether a project keeps
#: it. Several widgets may feed one parameter.
WIDGET_PARAMS: Dict[str, str] = {
    "cfg_noise": "noise_threshold",
    "cfg_min_support": "min_support",
    "cfg_notation": "notation",
    "cfg_decomp_preset": "decomposition",
    "cfg_resource_choice": "resource_attribute",
    "cfg_resource_custom": "resource_attribute",
    "cfg_group_name": "scenario_group_name",
    "cfg_scn_dt_depth": "scenario_decision_tree_max_depth",
    "cfg_scn_max_loop": "scenario_max_loop_iterations",
    "cfg_prune_cases": "prune_min_cases",
    "cfg_prune_share": "prune_min_share",
    "cfg_prune_drop": "prune_drop_cases",
    "cfg_split_attr": "split_attribute",
    "cfg_family_bins": "family_bins",
    "cfg_family_max_values": "family_max_values",
    "cfg_family_min_cases": "family_min_cases",
    "cmp_cell_a": "compare_a",
    "cmp_cell_b": "compare_b",
    "sim_mode": "simulation_mode",
    "sim_cov_picks": "simulation_scenarios",
    "sim_a": "simulation_a",
    "sim_b": "simulation_b",
    "ho_colour": "handover_colour",
    "ho_min": "handover_min_count",
    "cfg_cost_cols": "cost_columns",
    "cfg_currency": "currency",
    # Session flags (functions keyed by the log's hash), by their name.
    "_handover_flag": "handover_mined",
}

#: Settings-shaped widget keys a project deliberately does not keep, each
#: with the reason — the other half of the same guard.
NOT_PERSISTED: Dict[str, str] = {
    "cfg_prune_on": "derived on restore: the Infrequent paths section is "
                    "open exactly when prune_min_cases or prune_min_share "
                    "is set",
    "cfg_split_dlg_pick": "the Split-by-attribute dialog's own pick, seeded "
                          "from cfg_split_attr when the dialog opens and "
                          "committed into it on Apply; the project carries "
                          "split_attribute",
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
