"""The registry's widget bindings and its generic gather / restore (#174).

A parameter edited by one widget names that widget's session key and how a
restore reaches it (``bind``); ``gather_bound`` and ``restore_bound`` then
carry it without hand-written app code. These tests run them against plain
dicts standing in for ``st.session_state``.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

from sessions import LogRef, ProjectDoc, collect, dumps, loads  # noqa: E402
from sessions.registry import (  # noqa: E402
    NONE_OPT, REGISTRY, Param, bound, defaults, gather_bound, param_ids,
    restore_bound,
)
from tests.app_source import APP  # noqa: E402
from tests.test_sessions_registry import FULL_VALUES  # noqa: E402

_BOUND = {p.id for p in bound()}


def _app_literal(name):
    for node in ast.walk(ast.parse(APP.read_text(encoding="utf-8"))):
        if (isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == name
                        for t in node.targets)):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in the app")


def test_registry_constants_match_the_app():
    """The registry is Streamlit-free, so it repeats two app constants."""
    assert NONE_OPT == _app_literal("_NONE_OPT")
    sim = next(p for p in REGISTRY if p.id == "simulation_mode")
    for mode in _app_literal("_SIM_MODES"):
        assert sim.to_widget(mode) == mode
    assert sim.to_widget("Compare A vs B") is None   # a label, not an id


def test_most_parameters_are_bound():
    # The custom ones are the documented exceptions (docs/sessions.md §5).
    custom = sorted(set(param_ids()) - _BOUND)
    assert custom == sorted([
        "decomposition", "prune_min_cases", "prune_min_share",
        "prune_drop_cases", "resource_attribute", "handover_mined",
        "cost_columns", "overlay_nodes", "overlay_edges", "overlay_replay",
        "overlay_heatmap", "overlay_heatmap_scope", "overlay_heat_palette",
        "filter_spec",
        "csv_columns", "family_attrs", "family_include_values",
        "family_dedup"])


def test_a_bound_param_needs_a_widget_and_a_known_bind():
    with pytest.raises(ValueError):
        Param("x", "miner", 0, bind="sticky")
    with pytest.raises(ValueError):
        Param("x", "miner", 0, "cfg_x", "sideways")


def test_gather_with_nothing_set_gives_the_defaults():
    d = defaults()
    assert gather_bound({}) == {pid: d[pid] for pid in _BOUND}


def test_restore_then_gather_gives_the_project_back():
    state, slot = {}, {}
    restore_bound(FULL_VALUES, state, slot)
    assert gather_bound(state, slot) == {
        pid: FULL_VALUES[pid] for pid in _BOUND}


def test_each_bind_writes_where_its_widget_reads():
    state = {"cfg_family_bins": 9, "cmp_cell_a": "Old",
             "_keep::cmp_cell_a": "Old", "cfg_noise": 0.9}
    slot = {}
    restore_bound({"family_bins": 5, "compare_a": "North",
                   "noise_threshold": 0.3, "notation": "ucm",
                   "split_attribute": None}, state, slot)
    # key: the widget key itself, converted to what the widget shows.
    assert state["cfg_noise"] == 0.3 and state["cfg_notation"] == "UCM"
    # sticky: the mirror, and a live key no longer hides it.
    assert state["_keep::cfg_family_bins"] == 5
    assert "cfg_family_bins" not in state
    assert state["_keep::cfg_split_attr"] == NONE_OPT
    # slot: neither a live key nor an older mirror may win over the slot.
    assert slot["cmp_cell_a"] == "North"
    assert "cmp_cell_a" not in state and "_keep::cmp_cell_a" not in state


def test_a_rejected_or_empty_value_keeps_the_widget_default():
    state, slot = {}, {}
    restore_bound({"simulation_mode": "Coverage", "simulation_a": "",
                   "simulation_scenarios": [], "compare_b": None,
                   "family_min_cases": "many"}, state, slot)
    assert state == {} and slot == {}


def test_gather_prefers_live_then_mirror_then_pending_slot():
    state = {"_keep::ho_min": 4}
    slot = {"cfg_group_name": "Restored"}
    got = gather_bound(state, slot)
    assert got["handover_min_count"] == 4          # mirror (view closed)
    assert got["scenario_group_name"] == "Restored"  # not rendered yet
    state["ho_min"] = 6
    state["cfg_group_name"] = "Typed"
    got = gather_bound(state, slot)
    assert got["handover_min_count"] == 6
    assert got["scenario_group_name"] == "Typed"
    # The notation widget shows "BPMN"; the project stores "bpmn".
    assert gather_bound({"cfg_notation": "BPMN"})["notation"] == "bpmn"
    assert gather_bound({"cfg_split_attr": NONE_OPT})["split_attribute"] is None


def test_a_full_project_round_trips_through_the_generic_path():
    """Save → file → load → restore → save gives the same config."""
    state, slot = {}, {}
    restore_bound(FULL_VALUES, state, slot)
    custom = {pid: FULL_VALUES[pid] for pid in param_ids()
              if pid not in _BOUND}
    cfg = collect({**gather_bound(state, slot), **custom})
    back = loads(dumps(ProjectDoc(
        log=LogRef("upload", "l.xes", "xes", "h"), config=cfg)))
    state2, slot2 = {}, {}
    restore_bound(back.config, state2, slot2)
    assert collect({**gather_bound(state2, slot2), **custom}) == cfg
    assert cfg == collect(FULL_VALUES)
