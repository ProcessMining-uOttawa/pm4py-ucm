"""The settings of a project: what each is, its default, and how the exported
script carries it (``docs/sessions.md`` §4–§6).

The single source of truth for *what* a project stores. The web app and the
MCP server both read it: a setting's :attr:`Setting.type`, limits and
:attr:`Setting.about` are what an assistant is told about it, and
:attr:`Setting.mcp` says whether it may change it at all. Which widget of the
app edits a setting is the app's business (``web/sessions/registry.py``).

:func:`collect` refuses a mapping that does not match the registry (an
unknown id, or a missing one), so that no user of it can drift from the list.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Tuple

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
class Exposed:
    """A setting an assistant may read and change through the MCP server."""


@dataclass(frozen=True)
class NotExposed:
    """A setting the MCP server keeps as it is in a project, and why. It
    tells the user when an opened project sets one."""

    reason: str


@dataclass(frozen=True)
class Setting:
    """One persisted setting."""

    id: str
    category: str          # "miner" | "transform" | "performers" | "overlay"
    #                        | "csv" | "scenarios" | "simulation" | "family"
    #                        | "compare" | "view" | "cost" | "handover"
    #                        | "improve"
    default: Any = None
    #: Its constant in the exported script's CONFIG block, or
    #: :class:`NotExported` with the reason (None: not decided yet — the
    #: drift guard fails).
    export: Any = None
    #: Its type, as an annotation. ``dict`` and ``list`` stand for the
    #: structured settings, whose schema is in ``pm4py_ucm.mcp.settings``.
    type: Any = str
    #: What it does, in a sentence or two, for someone who sets it by name.
    about: str = ""
    #: Smallest and largest number.
    ge: Optional[float] = None
    le: Optional[float] = None
    #: :class:`Exposed` or :class:`NotExposed` (None fails the drift guard).
    mcp: Any = None

    def __post_init__(self):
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


def _py_pretty_dict_or_none(v) -> str:
    """A dict literal laid out over several lines (the cost model's rows
    read one per line), or ``None``."""
    if not v:
        return "None"
    import pprint
    return pprint.pformat(dict(v), sort_dicts=False, width=76)


def _py_list_or_none(v) -> str:
    return repr(list(v) if v else None)


#: The persisted settings. Ids are the contract; the order is the order of
#: the constants in the exported script's CONFIG block (within each section).
#: **To add a setting**: a line here with its default, its ``export`` (an
#: :class:`Export`, or :class:`NotExported` with the reason; the CONFIG block
#: is written from it, docs/sessions.md §17, #204), its ``type`` and
#: ``about``, and ``mcp``; then, if a widget edits it, a line in the app's
#: table (``web/sessions/registry.py``).
REGISTRY: Tuple[Setting, ...] = (
    # Inductive miner + rendering.
    Setting("noise_threshold", "miner", 0.2,
            export=Export(literal=_PY_FLOAT),
            type=float,
            about=("0 keeps every behaviour the miner finds; higher values "
                  "leave rare behaviour out of the model, and with it the "
                  "cases that show it."), ge=0, le=1,
            mcp=Exposed()),
    Setting("min_support", "miner", 0.0,
            export=Export(literal=_PY_FLOAT),
            type=float,
            about=("Smallest share of an activity's events a performer must "
                  "have for the model to show it there. 0 shows all."), ge=0, le=1,
            mcp=Exposed()),
    # "ucm" | "bpmn" in a project; the toolbar's "UCM" | "BPMN" on screen.
    Setting("notation", "miner", "bpmn",
            export=Export(),
            type=Literal["bpmn", "ucm"],
            about="How pictures of the model are drawn.",
            mcp=Exposed()),
    Setting("decomposition", "miner", "off",
            export=Export(literal=_py_decomposition),
            type=Any,
            about=("How a large model is divided into a root map and "
                   "sub-maps."),
            mcp=Exposed()),
    # Split the Model view's model along a case attribute: one stub per
    # value, each bound to the model mined from that value's cases. None =
    # one model for the whole log.
    Setting("split_attribute", "miner", None,
            export=Export(comment=(
                "Split the model along a case attribute (one stub per "
                "value), or None.",)),
            type=Optional[str],
            about=("A case attribute: the model of discover_model then has "
                  "one part per value. Scenarios ignore it. null for one "
                  "model."),
            mcp=Exposed()),
    # Infrequent paths removed from the mined tree (pm4py_ucm.
    # prune_infrequent_paths): a branch walked by fewer cases than the
    # first, or below the second as a share (a FRACTION, 0.05 = 5 %) of its
    # decision point. Both 0 = off. ``prune_drop_cases`` says what happens
    # to the cases that walked a removed path: False keeps them in the log
    # (they no longer fit the model), True drops them.
    Setting("prune_min_cases", "miner", 0,
            export=Export(literal=_PY_INT, comment=(
                "Infrequent paths removed from the mined tree: a branch "
                "walked by fewer",
                "cases than the first, or below the second as a share of its "
                "decision",
                "point (a fraction: 0.05 = 5 %). Both 0 = keep everything.")),
            type=int,
            about=("Removes the branches of the model that fewer cases "
                  "walked. 0 removes none."), ge=0,
            mcp=Exposed()),
    Setting("prune_min_share", "miner", 0.0,
            export=Export(literal=_PY_FLOAT),
            type=float,
            about=("Removes the branches walked by a smaller share of the "
                  "cases at their decision. 0 removes none; 0.05 is 5 %."), ge=0, le=1,
            mcp=Exposed()),
    Setting("prune_drop_cases", "miner", False,
            export=Export(literal=_PY_BOOL, comment=(
                "True drops the cases that walked a removed path; False "
                "keeps them.",)),
            type=bool,
            about=("Whether the cases that walked a removed branch leave "
                  "the log too."),
            mcp=Exposed()),
    # Performers.
    Setting("resource_attribute", "performers", "org:role",
            export=Export(),
            about=("The attribute that says who performs an activity, as "
                  "the model shows it: org:role by default. Empty for "
                  "none."),
            mcp=Exposed()),
    # Hand-over of work (the Organisation view, #198): whether the network was
    # mined this session, and its picture's edge colouring ("count",
    # "delay" or "cost") and threshold. A resumed project with the first
    # set mines it again without a click. An older project's boolean
    # ``handover_heatmap`` (true = "delay") is still read on restore.
    Setting("handover_mined", "handover", False,
            export=Export(literal=_PY_BOOL, comment=(
                "The hand-over of work between performers (the Organisation "
                "view):",
                "mined when True; edges coloured by 'count' (blue), 'delay' "
                "(red) or",
                "'cost' per hand-off (brown); pairs with fewer hand-offs than "
                "the",
                "threshold hidden.")),
            type=bool,
            mcp=NotExposed("a choice of display in the web app")),
    Setting("handover_colour", "handover", "count",
            export=Export(literal=lambda v: repr(str(v or "count"))),
            mcp=NotExposed("a choice of display in the web app")),
    Setting("handover_min_count", "handover", 1,
            export=Export(literal=_PY_INT),
            type=int,
            mcp=NotExposed("a choice of display in the web app")),
    # Costs (stage 0, issue #175): the log's cost columns as chosen in the
    # sidebar (None = not chosen yet, detect; [] = none) and the currency
    # label shown after a cost.
    Setting("cost_columns", "cost", None,
            export=Export(literal=_py_list_or_none, comment=(
                "The log's cost columns (their sum per event is the event's "
                "cost) and the",
                "currency label; None or [] = no cost metrics.")),
            type=Optional[List[str]],
            about=("The columns of the log whose sum is the cost of an "
                  "event. null detects them; an empty list means none."),
            mcp=Exposed()),
    Setting("currency", "cost", "",
            export=Export(literal=lambda v: repr(str(v or ""))),
            about="The label written after a cost, such as CAD.",
            mcp=Exposed()),
    # The cost model (stage 1, issue #175): hourly rates per role and
    # resource, fixed costs and working times per activity, the working-
    # hours preset and where costs come from ("log" keeps the model unused).
    # A plain dict (pm4py_ucm.algo.cost_model.CostModel.to_dict) or None.
    Setting("cost_model", "cost", None,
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
                "CSV.")),
            type=dict,
            about="Hourly rates and fixed costs that price each event.",
            mcp=Exposed()),
    # The business calendar (stage 2, issue #175): working ranges per
    # weekday, holidays, a time zone (BusinessCalendar.to_dict), and the
    # clock every duration is measured on ("wall" or "working").
    Setting("business_calendar", "cost", None,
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
                "time, cost hours) counts on its performer's calendar.")),
            type=dict,
            about="Working hours and holidays.",
            mcp=Exposed()),
    Setting("clock", "cost", "wall",
            export=Export(literal=lambda v: repr(_clock(v))),
            type=Literal["wall", "working"],
            about=("wall counts every hour. working counts only those of "
                  "the business calendar, which must be set."),
            mcp=Exposed()),
    # The authorisation check (issue #349): who may perform each activity,
    # as {"rows": [[activity, "role" | "resource", name, permitted]],
    # "checked": [activity]} (pm4py_ucm.algo.authorisation.
    # Permissions.to_dict) or None.
    Setting("permissions", "performers", None,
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
                "is undetermined. None = no check.")),
            type=dict,
            mcp=NotExposed("the authorisation check is not a tool yet, and its rows can "
                           "name people")),
    # What an estimate needs that the log does not say
    # (pm4py_ucm.algo.estimate): how long a case should last, and what each
    # step waits for, stated by someone who knows the process.
    Setting("target", "improve", None,
            export=NotExported("the exported script estimates no change"),
            type=dict,
            about="How long a case should last, and how it ends when it is "
                  "finished.",
            mcp=Exposed()),
    Setting("dependencies", "improve", None,
            export=NotExported("the exported script estimates no change"),
            type=dict,
            about="What the steps of the process wait for, which the log "
                  "does not show. Record only what the user has stated.",
            mcp=Exposed()),
    Setting("route_rules", "improve", None,
            export=NotExported("the exported script checks no redesign"),
            type=dict,
            about="Routes that the process must allow, may allow or must "
                  "never allow, which check_redesign looks for in a changed "
                  "model. Record what the user has decided.",
            mcp=Exposed()),
    # Performance overlay.
    Setting("overlay_nodes", "overlay", [],
            export=Export(literal=_PY_LIST),
            type=list,
            mcp=NotExposed("a choice of display in the web app")),
    Setting("overlay_edges", "overlay", [],
            export=Export(literal=_PY_LIST),
            type=list,
            mcp=NotExposed("a choice of display in the web app")),
    # Whether the traversal metrics may replay the log on the model. Off, the
    # traversal metrics fall back to their event-based counterparts at render
    # time — but the picks above still record what the user ASKED for, so
    # switching replay back on restores the conserving counts.
    Setting("overlay_replay", "overlay", True,
            export=Export(literal=_PY_BOOL),
            type=bool,
            mcp=NotExposed("a choice of display in the web app")),
    Setting("overlay_heatmap", "overlay", False,
            export=Export(literal=_PY_BOOL),
            type=bool,
            mcp=NotExposed("a choice of display in the web app")),
    # Heat-map scale: "local" (per map) | "global" (whole model) | "family"
    # (one shared scale across all Family/Compare cells). Superseded the earlier
    # boolean overlay_heatmap_global; a project written by an older app is
    # migrated on load (see _apply_project_config).
    Setting("overlay_heatmap_scope", "overlay", "local",
            export=Export(),
            mcp=NotExposed("a choice of display in the web app")),
    # Heat-map colours: "standard" | "cvd" | "grey" (classic.HEAT_PALETTES).
    # A preference of the person, not of the log.
    Setting("overlay_heat_palette", "overlay", "standard",
            export=Export(),
            mcp=NotExposed("a choice of display in the web app")),
    # Pre-mining transforms (rename lives inside the filter spec).
    Setting("filter_spec", "transform", [],
            export=Export(literal=_py_dict),
            type=list,
            about=("Which cases and events are analysed, after renaming "
                  "activities."),
            mcp=Exposed()),
    # The export check's smallest group (#264): values and variants shared by
    # fewer cases are flagged when a log is saved or exported. Not a filter.
    Setting("privacy_min_group", "transform", 5,
            export=Export(literal=_PY_INT, comment=(
                "The export check flags attribute values and variants shared "
                "by fewer",
                "cases than this (export_check.csv, written with the "
                "model).")),
            type=int,
            mcp=NotExposed("the export check is part of the web app")),
    # Which numeric columns are measurements (#382): nothing is computed from
    # it, it says what may be described, and in which unit.
    Setting("measurements", "transform", None,
            export=NotExported("the exported script describes no column"),
            type=dict,
            about="Numeric columns that the user says are measurements, with "
                  "their unit: ask, never guess. Others are only counted.",
            mcp=Exposed()),
    # Column mapping of a CSV / Excel / Parquet log (case, activity,
    # timestamp, role, resource; optional day-first, start, worksheet).
    Setting("csv_columns", "csv", None,
            export=NotExported(
        "carried on the project's LogRef; the script writes CSV_COLUMNS "
        "from there, with the log's name and kind"),
            type=list,
            mcp=NotExposed("given to open_log with the file")),
    # Scenario synthesis.
    Setting("scenario_strategy", "scenarios", "variant",
            export=Export("scenarios"),
            type=Literal["variant", "data-driven"],
            about=("How the scenarios' choices are written in the model: "
                  "variant names the scenario; data-driven learns "
                  "conditions on the attributes of the cases."),
            mcp=Exposed()),
    Setting("scenario_group_name", "scenarios", "MinedScenarios",
            export=Export("scenarios"),
            about="The name of the scenarios' group in the .jucm.",
            mcp=Exposed()),
    Setting("scenario_max_loop_iterations", "scenarios", 2,
            export=Export("scenarios", _PY_INT),
            type=int,
            about=("Most times a scenario repeats a loop when it is run on "
                  "the model."), ge=1, le=10,
            mcp=Exposed()),
    Setting("scenario_decision_tree_max_depth", "scenarios", 3,
            export=Export("scenarios", _PY_INT),
            type=int,
            about="Most tests in one data-driven condition.", ge=1, le=10,
            mcp=Exposed()),
    # Scenario simulation (the Scenarios view's Simulation section). The mode
    # is stored as an IDENTIFIER, never the radio's label — see docs/sessions.md
    # and the ``active_view`` note below.
    Setting("simulation_mode", "simulation", "coverage",
            export=Export(
                "scenarios", gap=True, comment=(
                    "The Simulation highlight, as the app had it. The mode "
                    "is the stored identifier, never a UI label.",)),
            mcp=NotExposed("compare_scenarios names the pair; the export of a "
                           "comparison carries it")),
    # Scenario NAMES, not indices: a resumed project may re-mine to a different
    # scenario count, and a name that no longer exists is dropped on restore
    # rather than silently selecting somebody else's scenario.
    Setting("simulation_scenarios", "simulation", [],
            export=Export("scenarios", _PY_LIST),
            type=list,
            mcp=NotExposed("compare_scenarios names the pair; the export of a "
                           "comparison carries it")),
    Setting("simulation_a", "simulation", None,
            export=Export("scenarios"),
            mcp=NotExposed("compare_scenarios names the pair; the export of a "
                           "comparison carries it")),
    Setting("simulation_b", "simulation", None,
            export=Export("scenarios"),
            mcp=NotExposed("compare_scenarios names the pair; the export of a "
                           "comparison carries it")),
    # Model families.
    Setting("family_attrs", "family", [],
            export=Export("family", _PY_LIST),
            type=list,
            mcp=NotExposed("model families are not computed by the server yet")),
    Setting("family_min_cases", "family", 10,
            export=Export("family", _PY_INT),
            type=int,
            mcp=NotExposed("model families are not computed by the server yet")),
    Setting("family_max_values", "family", 8,
            export=Export("family", _PY_INT),
            type=int,
            mcp=NotExposed("model families are not computed by the server yet")),
    Setting("family_bins", "family", 4,
            export=Export("family", _PY_INT),
            type=int,
            mcp=NotExposed("model families are not computed by the server yet")),
    Setting("family_include_values", "family", None,
            export=Export("family", _py_dict_or_none),
            type=list,
            mcp=NotExposed("model families are not computed by the server yet")),
    Setting("family_dedup", "family", False,
            export=Export("family", _PY_BOOL),
            type=bool,
            mcp=NotExposed("model families are not computed by the server yet")),
    # Compare.
    Setting("compare_a", "compare", None,
            export=NotExported("the Compare tab's selection: it does not "
                               "change what the pipeline computes"),
            mcp=NotExposed("model families are not computed by the server yet")),
    Setting("compare_b", "compare", None,
            export=NotExported("the Compare tab's selection: it does not "
                               "change what the pipeline computes"),
            mcp=NotExposed("model families are not computed by the server yet")),
    # Which view is open.
    Setting("active_view", "view", "Model",
            export=NotExported("which view was open: a script has no "
                               "views"),
            mcp=NotExposed("a choice of display in the web app")),
)


_BY_ID: Dict[str, Setting] = {p.id: p for p in REGISTRY}


def setting(setting_id: str) -> Setting:
    """The setting of that id."""
    return _BY_ID[setting_id]


def param_ids() -> List[str]:
    """All registered ids (stable order)."""
    return [p.id for p in REGISTRY]


def defaults() -> Dict[str, Any]:
    """The registry's default value for every id (stable order).

    Used by consumers (e.g. the Python code exporter) that need a full
    ``{id: value}`` mapping when a project only stores the non-default keys.
    They say what a project *file* means when it lacks a setting, which is
    not always what the app starts with (:data:`APP_START`).
    """
    return {p.id: p.default for p in REGISTRY}


#: What the web app starts with, where it differs from :func:`defaults`: maps
#: fitted to the size of the model. As pairs, the form a project stores.
APP_START: Dict[str, Any] = {
    "decomposition": [
        ["balance_ratio", 0.2], ["max_leaves_per_map", "auto"],
        ["min_leaves_to_decompose", "auto"], ["on_alternative", True],
        ["on_loop", True], ["on_parallel", True],
        ["on_root_sequence", True]],
}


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
            f"{sorted(unknown)}. Add a Setting in pm4py_ucm/project/registry.py "
            f"or drop it from the app's gather.")
    missing = ids - given
    if missing:
        raise KeyError(
            f"App gather is missing registered session params: "
            f"{sorted(missing)}. Gather them, or remove their Setting.")
    return {pid: _jsonify(values[pid]) for pid in param_ids()}
