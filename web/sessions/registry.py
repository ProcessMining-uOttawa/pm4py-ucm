"""Which widget of the app edits each setting of a project, and how a restore
reaches it (``docs/sessions.md`` §4–§6).

The settings themselves are the library's (:mod:`pm4py_ucm.project.registry`,
#164). Here is the app's half: :data:`WIDGETS`, by setting id, and what reads
it. Most settings are a single widget, so an entry names that widget's
session key and its ``bind``: :func:`gather_bound` and :func:`restore_bound`
then read and write them generically, from a plain state mapping (issue
#174). The few settings that need more than a key (the decomposition, the
filters, the CSV mapping …) keep ``bind="custom"`` and their hand-written
code in the app's gather and ``_apply_project_config``. Streamlit-free.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import (Any, Callable, Dict, List, Mapping, MutableMapping,
                    Optional, Tuple)

from pm4py_ucm.project.registry import (  # noqa: F401 - the app's import path
    EXPORT_SECTIONS, Export, NotExported, Setting, as_dict, collect,
    defaults, param_ids)
from pm4py_ucm.project.registry import REGISTRY as SETTINGS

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
class Widget:
    """The control of the app that edits a setting."""

    #: Its session-state key (None: no widget).
    widget: Optional[str] = None
    #: One of :data:`BINDS`.
    bind: str = "custom"
    #: Project value -> widget value on restore. Returning None, or raising
    #: ValueError / TypeError, leaves the widget at its default.
    to_widget: Optional[Callable[[Any], Any]] = None
    #: Widget value -> project value on save.
    from_widget: Optional[Callable[[Any], Any]] = None
    #: Other controls that feed this setting (custom ones), for the drift
    #: guard's widget map only.
    widgets: Tuple[str, ...] = ()

    def __post_init__(self):
        if self.bind not in BINDS:
            raise ValueError(f"bind must be one of {BINDS}")
        if self.bind != "custom" and not self.widget:
            raise ValueError("a bound setting needs a widget")


@dataclass(frozen=True)
class Param(Widget):
    """A setting with its widget: the two halves, for whoever wants both."""

    id: str = ""
    category: str = ""
    default: Any = None
    export: Any = None
    export_name: Optional[str] = None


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


def _dict_or_none(v):
    return dict(v) if v else None


def _clock(v):
    return "working" if v == "working" else "wall"


#: The widget of each setting, by its id; a setting without one is not here.
#: The arguments are ``widget, bind, to_widget, from_widget``.
WIDGETS: Dict[str, Widget] = {
    "noise_threshold": Widget("cfg_noise", "key", _float, _float),
    "min_support": Widget("cfg_min_support", "key", _float, _float),
    "notation": Widget(
        "cfg_notation", "key", lambda v: "BPMN" if v == "bpmn" else "UCM", lambda v: str(v).lower()),
    "decomposition": Widget("cfg_decomp_preset"),
    "split_attribute": Widget(
        "cfg_split_attr", "sticky", _none_opt, _from_none_opt),
    "prune_min_cases": Widget("cfg_prune_cases"),
    "prune_min_share": Widget("cfg_prune_share"),
    "prune_drop_cases": Widget("cfg_prune_drop"),
    "resource_attribute": Widget(
        "cfg_resource_choice", widgets=("cfg_resource_custom",)),
    "handover_mined": Widget("_handover_flag"),
    "handover_colour": Widget(
        "ho_colour", "sticky", lambda v: str(v or "count"), str),
    "handover_min_count": Widget(
        "ho_min", "sticky", _at_least_one, _at_least_one),
    "cost_columns": Widget("cfg_cost_cols"),
    "currency": Widget("cfg_currency", "key", _str, _str),
    "cost_model": Widget(
        "cfg_cost_model", "key", _dict_or_none, _dict_or_none),
    "business_calendar": Widget(
        "cfg_calendar", "key", _dict_or_none, _dict_or_none),
    "clock": Widget("cfg_clock", "key", _clock, _clock),
    "permissions": Widget(
        "cfg_permissions", "key", _dict_or_none, _dict_or_none),
    "target": Widget("cfg_target", "key", _dict_or_none, _dict_or_none),
    # What the user said of the numeric columns, to an assistant (#382).
    "measurements": Widget(
        "cfg_measurements", "key", _dict_or_none, _dict_or_none),
    "dependencies": Widget(
        "cfg_dependencies", "key", _dict_or_none, _dict_or_none),
    "route_rules": Widget(
        "cfg_route_rules", "key", _dict_or_none, _dict_or_none),
    "privacy_min_group": Widget(
        "cfg_privacy_min_group", "key", _min_group, _min_group),
    "scenario_strategy": Widget("cond_strategy", "key"),
    "scenario_group_name": Widget("cfg_group_name", "slot"),
    "scenario_max_loop_iterations": Widget(
        "cfg_scn_max_loop", "slot", _int, _int),
    "scenario_decision_tree_max_depth": Widget(
        "cfg_scn_dt_depth", "slot", _int, _int),
    "simulation_mode": Widget("sim_mode", "sticky", _sim_mode),
    "simulation_scenarios": Widget(
        "sim_cov_picks", "sticky", lambda v: list(v or []) or None, lambda v: list(v or [])),
    "simulation_a": Widget("sim_a", "sticky", _or_none),
    "simulation_b": Widget("sim_b", "sticky", _or_none),
    "family_min_cases": Widget("cfg_family_min_cases", "sticky", _int, _int),
    "family_max_values": Widget("cfg_family_max_values", "sticky", _int, _int),
    "family_bins": Widget("cfg_family_bins", "sticky", _int, _int),
    "compare_a": Widget("cmp_cell_a", "slot"),
    "compare_b": Widget("cmp_cell_b", "slot"),
    "active_view": Widget("view", "key"),
}


#: Keys of :data:`WIDGETS` that no control of the app edits: it keeps what the
#: project it opened says (the MCP server writes and uses it), and forgets it
#: with the log, since it was stated about that process.
CARRIED: Tuple[str, ...] = ("cfg_target", "cfg_measurements", "cfg_dependencies",
                            "cfg_route_rules")


def _param(s: Setting) -> Param:
    w = WIDGETS.get(s.id, Widget())
    return Param(w.widget, w.bind, w.to_widget, w.from_widget, w.widgets,
                 s.id, s.category, s.default, s.export, s.export_name)


#: Every setting with its widget, in the library's order.
REGISTRY: Tuple[Param, ...] = tuple(_param(s) for s in SETTINGS)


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
