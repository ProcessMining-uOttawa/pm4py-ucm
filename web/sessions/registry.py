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

#: The CONFIG block's sections in the exported pipeline (docs/code_export.md):
#: ``core`` is always written; ``scenarios`` and ``family`` only when the
#: script includes that step (``include_scenarios`` / ``include_family``).
EXPORT_SECTIONS = ("core", "scenarios", "family")


@dataclass(frozen=True)
class Export:
    """How a parameter appears in the exported script's CONFIG block (#204):
    one constant, ``NAME = <literal>``, the pipeline code below the block
    then uses."""

    #: One of :data:`EXPORT_SECTIONS`.
    section: str = "core"
    #: Project value -> Python source of the constant's value.
    literal: Callable[[Any], str] = repr
    #: Comment lines written above the constant (without the ``# ``).
    comment: Tuple[str, ...] = ()
    #: A blank line before it (the start of a group within its section).
    gap: bool = False
    #: The constant's name; default: the parameter id in upper case.
    name: Optional[str] = None

    def __post_init__(self):
        if self.section not in EXPORT_SECTIONS:
            raise ValueError(f"export section must be one of "
                             f"{EXPORT_SECTIONS}")


@dataclass(frozen=True)
class NotExported:
    """A parameter the exported script leaves out on purpose, and why."""

    reason: str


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
    #: Its constant in the exported script's CONFIG block, or
    #: :class:`NotExported` with the reason (None: not decided yet — the
    #: drift guard fails).
    export: Any = None

    def __post_init__(self):
        if self.bind not in BINDS:
            raise ValueError(f"{self.id}: bind must be one of {BINDS}")
        if self.bind != "custom" and not self.widget:
            raise ValueError(f"{self.id}: a bound parameter needs a widget")
        if self.export is not None and not isinstance(
                self.export, (Export, NotExported)):
            raise ValueError(f"{self.id}: export must be an Export or "
                             f"NotExported")

    @property
    def export_name(self) -> Optional[str]:
        """The exported constant's name, or None when not exported."""
        if not isinstance(self.export, Export):
            return None
        return self.export.name or self.id.upper()


def _int(v):
    return int(v)


def _float(v):
    return float(v)


def _str(v):
    return str(v or "")


def _at_least_one(v):
    return max(1, int(v or 1))


def _min_group(v):
    """The export check's smallest group: at least 1, 5 when unset."""
    return max(1, int(v or 5))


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


# ---- Literals for the exported CONFIG block (#204) ------------------------

def as_dict(pairs: Any) -> Dict[str, Any]:
    """Normalise a ``[[k, v], ...]`` (JSON round-tripped tuple list) or a
    dict into a plain dict."""
    if not pairs:
        return {}
    if isinstance(pairs, dict):
        return dict(pairs)
    return {k: v for k, v in pairs}


def _py(coerce: Callable[[Any], Any]) -> Callable[[Any], str]:
    """``repr`` of the value after ``coerce``."""
    return lambda v: repr(coerce(v))


_PY_FLOAT, _PY_INT, _PY_BOOL, _PY_LIST = _py(float), _py(int), _py(bool), \
    _py(list)


def _py_decomposition(v) -> str:
    """``"off"`` or a dict literal for the decomposition argument."""
    if v in (None, "off", "", [], {}):
        return '"off"'
    return repr(as_dict(v))


def _py_dict(v) -> str:
    return repr(as_dict(v))


def _py_dict_or_none(v) -> str:
    return repr(as_dict(v)) if v else "None"


def _clock(v) -> str:
    return "working" if v == "working" else "wall"


def _dict_or_none(v):
    return dict(v) if v else None


def _py_pretty_dict_or_none(v) -> str:
    """A dict literal laid out over several lines (the cost model's rows
    read one per line), or ``None``."""
    if not v:
        return "None"
    import pprint
    return pprint.pformat(dict(v), sort_dicts=False, width=76)


def _py_list_or_none(v) -> str:
    return repr(list(v) if v else None)


#: The persisted parameters. Ids are the contract; the order is the order of
#: the constants in the exported script's CONFIG block (within each section).
#: **To add a setting** edited by one widget: add a `Param` here naming the
#: widget's key and its ``bind`` — the app's generic gather and restore then
#: carry it — and its ``export`` (an :class:`Export`, or
#: :class:`NotExported` with the reason): the CONFIG block is written from
#: it (docs/sessions.md §17, #204). The positional fields after the default
#: are ``widget, bind, to_widget, from_widget``.
REGISTRY: Tuple[Param, ...] = (
    # Inductive miner + rendering.
    Param("noise_threshold", "miner", 0.2, "cfg_noise", "key", _float,
          _float, export=Export(literal=_PY_FLOAT)),
    Param("min_support", "miner", 0.0, "cfg_min_support", "key", _float,
          _float, export=Export(literal=_PY_FLOAT)),
    # "ucm" | "bpmn" in a project; the toolbar's "UCM" | "BPMN" on screen.
    Param("notation", "miner", "bpmn", "cfg_notation", "key",
          lambda v: "BPMN" if v == "bpmn" else "UCM",
          lambda v: str(v).lower(), export=Export()),
    Param("decomposition", "miner", "off",      # "off" | list of [k, v] pairs
          widget="cfg_decomp_preset",
          export=Export(literal=_py_decomposition)),
    # Split the Model view's model along a case attribute: one stub per
    # value, each bound to the model mined from that value's cases. None =
    # one model for the whole log.
    Param("split_attribute", "miner", None, "cfg_split_attr", "sticky",
          _none_opt, _from_none_opt, export=Export(comment=(
              "Split the model along a case attribute (one stub per "
              "value), or None.",))),
    # Infrequent paths removed from the mined tree (pm4py_ucm.
    # prune_infrequent_paths): a branch walked by fewer cases than the
    # first, or below the second as a share (a FRACTION, 0.05 = 5 %) of its
    # decision point. Both 0 = off. ``prune_drop_cases`` says what happens
    # to the cases that walked a removed path: False keeps them in the log
    # (they no longer fit the model), True drops them.
    Param("prune_min_cases", "miner", 0, widget="cfg_prune_cases",
          export=Export(literal=_PY_INT, comment=(
              "Infrequent paths removed from the mined tree: a branch "
              "walked by fewer",
              "cases than the first, or below the second as a share of its "
              "decision",
              "point (a fraction: 0.05 = 5 %). Both 0 = keep everything."))),
    Param("prune_min_share", "miner", 0.0, widget="cfg_prune_share",
          export=Export(literal=_PY_FLOAT)),
    Param("prune_drop_cases", "miner", False, widget="cfg_prune_drop",
          export=Export(literal=_PY_BOOL, comment=(
              "True drops the cases that walked a removed path; False "
              "keeps them.",))),
    # Performers.
    Param("resource_attribute", "performers", "org:role",
          widget="cfg_resource_choice", widgets=("cfg_resource_custom",),
          export=Export()),
    # Hand-over of work (the Organisation view, #198): whether the network was
    # mined this session, and its picture's edge colouring ("count",
    # "delay" or "cost") and threshold. A resumed project with the first
    # set mines it again without a click. An older project's boolean
    # ``handover_heatmap`` (true = "delay") is still read on restore.
    Param("handover_mined", "handover", False, widget="_handover_flag",
          export=Export(literal=_PY_BOOL, comment=(
              "The hand-over of work between performers (the Organisation "
              "view):",
              "mined when True; edges coloured by 'count' (blue), 'delay' "
              "(red) or",
              "'cost' per hand-off (brown); pairs with fewer hand-offs than "
              "the",
              "threshold hidden."))),
    Param("handover_colour", "handover", "count", "ho_colour", "sticky",
          lambda v: str(v or "count"), str,
          export=Export(literal=lambda v: repr(str(v or "count")))),
    Param("handover_min_count", "handover", 1, "ho_min", "sticky",
          _at_least_one, _at_least_one, export=Export(literal=_PY_INT)),
    # Costs (stage 0, issue #175): the log's cost columns as chosen in the
    # sidebar (None = not chosen yet, detect; [] = none) and the currency
    # label shown after a cost.
    Param("cost_columns", "cost", None, widget="cfg_cost_cols",
          export=Export(literal=_py_list_or_none, comment=(
              "The log's cost columns (their sum per event is the event's "
              "cost) and the",
              "currency label; None or [] = no cost metrics."))),
    Param("currency", "cost", "", "cfg_currency", "key", _str, _str,
          export=Export(literal=lambda v: repr(str(v or "")))),
    # The cost model (stage 1, issue #175): hourly rates per role and
    # resource, fixed costs and working times per activity, the working-
    # hours preset and where costs come from ("log" keeps the model unused).
    # A plain dict (pm4py_ucm.algo.cost_model.CostModel.to_dict) or None.
    Param("cost_model", "cost", None, "cfg_cost_model", "key",
          _dict_or_none, _dict_or_none,
          export=Export(literal=_py_pretty_dict_or_none, comment=(
              "The cost model: cost(event) = fixed cost of its activity + "
              "hourly rate of",
              "its resource, else its role, else the default x its hours "
              "(end - start, at",
              "24/7 or inside 'working_hours'; an activity's 'working_hours' "
              "overrides it).",
              "'source': 'model' prices events with it alone, 'both' adds "
              "COST_COLUMNS,",
              "'log' leaves it unused. Rows: [kind, name, rate_per_hour, "
              "fixed_cost,",
              "working_hours, valid_from]; the same table as the app's rate "
              "CSV."))),
    # The business calendar (stage 2, issue #175): working ranges per
    # weekday, holidays, a time zone (BusinessCalendar.to_dict), and the
    # clock every duration is measured on ("wall" or "working").
    Param("business_calendar", "cost", None, "cfg_calendar", "key",
          _dict_or_none, _dict_or_none,
          export=Export(literal=_py_pretty_dict_or_none, gap=True, comment=(
              "The business calendar: working ranges per weekday (0 = "
              "Monday), holidays",
              "[first, last, name] and a time zone; None = none. With CLOCK "
              "= 'working',",
              "every duration (overlay, families, hand-over) counts only its "
              "working",
              "time; a COST_MODEL with 'hours': 'calendar' charges only it.",
              "Optional 'shifts' (named weeks; 'holidays': False = worked "
              "on them) and",
              "'assign' ([role|resource, name, calendar]): an event's own "
              "time (service",
              "time, cost hours) counts on its performer's calendar."))),
    Param("clock", "cost", "wall", "cfg_clock", "key", _clock, _clock,
          export=Export(literal=lambda v: repr(_clock(v)))),
    # The authorisation check (issue #349): who may perform each activity,
    # as {"rows": [[activity, "role" | "resource", name, permitted]],
    # "checked": [activity]} (pm4py_ucm.algo.authorisation.
    # Permissions.to_dict) or None.
    Param("permissions", "performers", None, "cfg_permissions", "key",
          _dict_or_none, _dict_or_none,
          export=Export(literal=_py_pretty_dict_or_none, gap=True, comment=(
              "The authorisation check: who may perform each activity. "
              "Rows [activity,",
              "'role' | 'resource', name, permitted]; an event is permitted "
              "when its role,",
              "or its resource, has a permitted row for its activity. The "
              "activities in",
              "'checked' are checked (with no permitted row, every event "
              "with a role is",
              "a violation); others are not. An event with no role (and no "
              "resource row)",
              "is undetermined. None = no check."))),
    # Performance overlay.
    Param("overlay_nodes", "overlay", [], export=Export(literal=_PY_LIST)),
    Param("overlay_edges", "overlay", [], export=Export(literal=_PY_LIST)),
    # Whether the traversal metrics may replay the log on the model. Off, the
    # traversal metrics fall back to their event-based counterparts at render
    # time — but the picks above still record what the user ASKED for, so
    # switching replay back on restores the conserving counts.
    Param("overlay_replay", "overlay", True,
          export=Export(literal=_PY_BOOL)),
    Param("overlay_heatmap", "overlay", False,
          export=Export(literal=_PY_BOOL)),
    # Heat-map scale: "local" (per map) | "global" (whole model) | "family"
    # (one shared scale across all Family/Compare cells). Superseded the earlier
    # boolean overlay_heatmap_global; a project written by an older app is
    # migrated on load (see _apply_project_config).
    Param("overlay_heatmap_scope", "overlay", "local", export=Export()),
    # Heat-map colours: "standard" | "cvd" | "grey" (classic.HEAT_PALETTES).
    # A preference of the person, not of the log.
    Param("overlay_heat_palette", "overlay", "standard", export=Export()),
    # Pre-mining transforms (rename lives inside the filter spec).
    Param("filter_spec", "transform", [],       # list of [key, value] pairs
          export=Export(literal=_py_dict)),
    # The export check's smallest group (#264): values and variants shared by
    # fewer cases are flagged when a log is saved or exported. Not a filter.
    Param("privacy_min_group", "transform", 5, "cfg_privacy_min_group", "key",
          _min_group, _min_group, export=Export(literal=_PY_INT, comment=(
              "The export check flags attribute values and variants shared "
              "by fewer",
              "cases than this (export_check.csv, written with the "
              "model)."))),
    # Column mapping of a CSV / Excel / Parquet log (case, activity,
    # timestamp, role, resource; optional day-first, start, worksheet).
    Param("csv_columns", "csv", None, export=NotExported(
        "carried on the project's LogRef; the script writes CSV_COLUMNS "
        "from there, with the log's name and kind")),
    # Scenario synthesis.
    Param("scenario_strategy", "scenarios", "variant", "cond_strategy",
          "key", export=Export("scenarios")),
    Param("scenario_group_name", "scenarios", "MinedScenarios",
          "cfg_group_name", "slot", export=Export("scenarios")),
    Param("scenario_max_loop_iterations", "scenarios", 2,
          "cfg_scn_max_loop", "slot", _int, _int,
          export=Export("scenarios", _PY_INT)),
    Param("scenario_decision_tree_max_depth", "scenarios", 3,
          "cfg_scn_dt_depth", "slot", _int, _int,
          export=Export("scenarios", _PY_INT)),
    # Scenario simulation (the Scenarios view's Simulation section). The mode
    # is stored as an IDENTIFIER, never the radio's label — see docs/sessions.md
    # and the ``active_view`` note below.
    Param("simulation_mode", "simulation", "coverage",  # "coverage" | "compare"
          "sim_mode", "sticky", _sim_mode, export=Export(
              "scenarios", gap=True, comment=(
                  "The Simulation highlight, as the app had it. The mode "
                  "is the stored identifier, never a UI label.",))),
    # Scenario NAMES, not indices: a resumed project may re-mine to a different
    # scenario count, and a name that no longer exists is dropped on restore
    # rather than silently selecting somebody else's scenario.
    Param("simulation_scenarios", "simulation", [],     # coverage highlight
          "sim_cov_picks", "sticky", lambda v: list(v or []) or None,
          lambda v: list(v or []), export=Export("scenarios", _PY_LIST)),
    Param("simulation_a", "simulation", None,           # compare mode
          "sim_a", "sticky", _or_none, export=Export("scenarios")),
    Param("simulation_b", "simulation", None, "sim_b", "sticky", _or_none,
          export=Export("scenarios")),
    # Model families.
    Param("family_attrs", "family", [], export=Export("family", _PY_LIST)),
    Param("family_min_cases", "family", 10, "cfg_family_min_cases",
          "sticky", _int, _int, export=Export("family", _PY_INT)),
    Param("family_max_values", "family", 8, "cfg_family_max_values",
          "sticky", _int, _int, export=Export("family", _PY_INT)),
    Param("family_bins", "family", 4, "cfg_family_bins", "sticky", _int,
          _int, export=Export("family", _PY_INT)),
    Param("family_include_values", "family", None,
          export=Export("family", _py_dict_or_none)),
    Param("family_dedup", "family", False,
          export=Export("family", _PY_BOOL)),
    # Compare.
    Param("compare_a", "compare", None, "cmp_cell_a", "slot",
          export=NotExported("the Compare tab's selection: it does not "
                             "change what the pipeline computes")),
    Param("compare_b", "compare", None, "cmp_cell_b", "slot",
          export=NotExported("the Compare tab's selection: it does not "
                             "change what the pipeline computes")),
    # Which view is open.
    Param("active_view", "view", "Model", "view", "key",
          export=NotExported("which view was open: a script has no "
                             "views")),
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
    "org_tab": "a display choice (the Organisation view's open tab), "
               "not part of the analysis",
    "scn_cond_words": "a display choice (the Conditions tab's guards in "
                      "words or as formulas, #351): not a setting",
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
    """Seed every bound parameter of a project's ``cfg`` into ``state``
    (or the restore ``slot``), the way its ``bind`` says. A parameter absent
    from the file, ``None`` in it, or one whose value its ``to_widget``
    rejects goes back to its **default**: its keys are cleared, so whatever
    the previous project left there cannot outlive the switch. (They used
    to be skipped, so opening project B kept project A's cost model,
    calendar, … whenever B had none.)"""
    for p in bound():
        k = p.widget
        v = cfg.get(p.id)
        if p.id in cfg and p.to_widget:
            try:
                v = p.to_widget(v)
            except (TypeError, ValueError):
                v = None
        if v is None:
            state.pop(k, None)
            state.pop(f"_keep::{k}", None)
            slot.pop(k, None)
            continue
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
