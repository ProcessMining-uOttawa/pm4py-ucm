"""Two drift guards for the app's project settings (``docs/sessions.md`` §17).

The registry guards prove that every *registered* parameter is gathered,
restored and exported. They cannot see a widget that was never
registered — which is how the hand-over section's settings went missing
from projects and exports in 0.9.5, and the pin target before them. These
two tests look from the other side:

* the **widget guard** scans the app for every settings control — a
  ``key="cfg_…"`` widget, a ``_sticky("…")`` key, a ``def _…_flag(``
  session flag — and fails unless it is mapped to a parameter in
  ``registry.WIDGET_PARAMS`` or listed in ``registry.NOT_PERSISTED`` with
  a reason;
* the **restore guard** runs the app's ``_apply_project_config`` on a
  project that sets every parameter to a non-default value and fails for
  any parameter that leaves no trace in session state (its widget key,
  its sticky mirror, or the restore slot).

The app cannot be imported without Streamlit, so the restore function and
the helpers it calls are read out of their ``web/ucm_app`` modules with
``ast`` and run against stubs; names they do not define resolve to a
permissive stub.
"""
from __future__ import annotations

import builtins
import re
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_ROOT = Path(__file__).resolve().parent.parent
from tests import ucm_sources as _ucm  # noqa: E402  (the ucm_app modules, #315)
sys.path.insert(0, str(_ROOT / "web"))

import sessions as _sessions_pkg  # noqa: E402
from ucm_app import decomp as _decomp_mod  # noqa: E402  (no streamlit)
from ucm_app import windows as _win_mod  # noqa: E402  (no streamlit)
from ucm_app import filterwin as _fw_mod  # noqa: E402  (no streamlit)
from sessions.registry import (  # noqa: E402
    NOT_PERSISTED, WIDGET_PARAMS, bound, param_ids,
)
from tests.test_sessions_registry import FULL_VALUES  # noqa: E402

#: Every ``web/ucm_app`` module's text (#196 split the app into them).
_SRC = _ucm.all_text()


# ---- the widget guard --------------------------------------------------------

def _settings_keys_in_app():
    keys = set(re.findall(r'key="(cfg_[a-z_]+)"', _SRC))
    keys |= set(re.findall(r'_sticky\("([a-z_]+)"', _SRC))
    # V7 windows (ucm_app.windows): a setting edited in a window is named in
    # its draft key, draft_key("<window>", "cfg_..."), not in a widget key=.
    keys |= set(re.findall(r'draft_key\("[a-z_]+", "(cfg_[a-z_]+)"\)', _SRC))
    keys |= set(re.findall(r"^def (_[a-z]+_flag)\(", _SRC, flags=re.M))
    return keys


def test_every_settings_widget_names_its_parameter_or_is_listed():
    """A new ``cfg_`` widget, sticky key or session flag must be mapped to
    the parameter a project carries it in, or listed as not persisted with
    a reason — in ``web/sessions/registry.py``."""
    keys = _settings_keys_in_app()
    assert keys, "no settings widgets found: did the key conventions change?"
    unmapped = sorted(k for k in keys
                      if k not in WIDGET_PARAMS and k not in NOT_PERSISTED)
    assert not unmapped, (
        f"settings widget(s) {unmapped} are neither in registry.WIDGET_PARAMS "
        "nor in registry.NOT_PERSISTED: add a Param (and gather, restore, "
        "export it — the registry guards will insist), or list them with a "
        "reason")
    both = sorted(set(WIDGET_PARAMS) & set(NOT_PERSISTED))
    assert not both, f"listed as both persisted and not: {both}"


def test_the_widget_map_is_current():
    """A mapped key that no longer exists in the app is stale, and every
    parameter it names must be registered."""
    # A bound widget may use any key (``cond_strategy``), so a mapped key
    # counts as current when the app names it in any key=. The open view is
    # the plain key ``view``, owned by the view bar (ucm_app/views.py, #187).
    _bar = (_ucm.PKG / "views.py").read_text(encoding="utf-8")
    keys = (_settings_keys_in_app()
            | set(re.findall(r'key="([a-z_]+)"', _SRC))
            | set(re.findall(r'\["([a-z_]+)"\] = ', _bar)))
    stale = sorted(k for k in list(WIDGET_PARAMS) + list(NOT_PERSISTED)
                   if k not in keys)
    assert not stale, f"registry maps widget key(s) no longer in the app: {stale}"
    ids = set(param_ids())
    unknown = sorted(set(WIDGET_PARAMS.values()) - ids)
    assert not unknown, f"WIDGET_PARAMS names unregistered parameter(s): {unknown}"


# ---- the restore guard --------------------------------------------------------

class _Globals(dict):
    """Globals for the sliced restore: a name the slice does not define
    resolves to a permissive stub rather than a NameError, so the test
    stays about *which keys the restore writes*, not about the app's
    module-level wiring."""

    def __missing__(self, name):
        # A KeyError lets the lookup fall through to the real builtins
        # (``tuple``, ``str``, ``max`` …); only app-level names are stubbed.
        if hasattr(builtins, name):
            raise KeyError(name)
        return MagicMock(name=name)


def _restore(cfg, fh="fh"):
    """Run the app's ``_apply_project_config`` on ``cfg``; return
    ``(session_state, restore_slot)``."""
    # The definitions the single-file app's slices used to cover, each read
    # from the module that now holds it (constants, logio, state,
    # projects_restore, mining).
    code = _ucm.definitions(
        "_CSV_AUTOPICK", "_TABLE_KINDS", "_TABLE_SUFFIXES", "_LOG_SUFFIXES",
        "_STABLE_APP_URL", "_prerelease_kind", "_performer_names",
        "_performer_in_log", "_performer_for_log", "_BRIDGES_INLINE",
        "_SAVE_OPEN", "_RES_BUILTIN", "_RES_OTHER", "_START_GALLERY",
        "_table_kind_of",
        "_csv_mapping_tuple", "_csv_sheet", "_csv_start_col",
        "_rv", "_seed_choice",
        "_sticky_seed", "_seed_csv_state", "_apply_filter_spec_to_state",
        "_apply_project_config",
        "_handover_flag",
    )
    st = types.SimpleNamespace(session_state={})
    ns = _Globals({
        "st": st, "_NONE_OPT": "(none)", "_NEWER_PROJECT_NOTE": "newer",
        # The real package: the restore hands bound parameters to it (#174).
        "_sessions": _sessions_pkg,
        "_decomp": _decomp_mod, "_win": _win_mod, "_fw": _fw_mod,
        "Optional": object, "List": list, "Dict": dict, "Tuple": tuple,
        "__builtins__": __builtins__,
    })
    # The slice's own definitions of _SIM_MODES etc. are not in it; take
    # the app's literal values where the restore compares against them.
    for const in ("_SIM_MODES", "_RES_BUILTIN"):
        ns[const] = _ucm.literal(const)  # the app's own literal
    exec(compile(code, "<ucm_app restore definitions>", "exec"), ns)
    ns["_apply_project_config"](dict(cfg), fh, None)
    ss = st.session_state
    return ss, ss.get("_project_restore", {})


#: Where each custom parameter must leave a trace on restore: keys looked
#: up in session state as written, as a ``_keep::`` sticky mirror, or in the
#: restore slot. A bound parameter's trace is its widget (derived from the
#: registry); a custom one missing here fails the guard: say where its
#: restore writes.
_CUSTOM_TRACES = {
    "decomposition": ["cfg_decomp_preset", "applied_decomp"],
    "prune_min_cases": ["cfg_prune_cases"],
    "prune_min_share": ["cfg_prune_share"],
    "prune_drop_cases": ["cfg_prune_drop"],
    "handover_mined": ["ho_mined::fh"],
    "cost_columns": ["cfg_cost_cols"],
    "resource_attribute": ["cfg_resource_choice"],
    "overlay_nodes": ["overlay_nodes::fh"],
    "overlay_edges": ["overlay_edges::fh"],
    "overlay_replay": ["overlay_replay::fh"],
    "overlay_heatmap": ["overlay_heatmap::fh"],
    "overlay_heatmap_scope": ["overlay_heat_scope::fh"],
    "overlay_heat_palette": ["cfg_heat_palette"],
    "filter_spec": ["rename_map_applied", "flt_committed"],
    "csv_columns": ["applied_csv_columns"],
    "family_attrs": ["cfg_family_attrs", "family_attr1"],
    "family_include_values": ["family_values_case:region"],
    "family_dedup": ["_pending_family_dedup"],
}
_TRACES = {**{p.id: [p.widget] for p in bound()}, **_CUSTOM_TRACES}


def _present(ss, pr, key):
    return key in ss or f"_keep::{key}" in ss or key in pr


def test_every_parameter_leaves_a_trace_on_restore():
    """Restore a project that sets every parameter; each must show up
    somewhere a widget will read it."""
    assert set(_TRACES) == set(param_ids()), (
        "the trace table and the registry differ: "
        f"{sorted(set(_TRACES) ^ set(param_ids()))}")
    ss, pr = _restore(FULL_VALUES)
    missing = []
    for pid in param_ids():
        if not any(_present(ss, pr, k) for k in _TRACES[pid]):
            missing.append((pid, _TRACES[pid]))
    assert not missing, (
        "restoring a full project left no trace for: "
        + "; ".join(f"{p} (looked for {k})" for p, k in missing))


def test_restore_reads_the_values_it_was_given():
    """Spot checks that the traces carry the project's values, not defaults
    — the guard above only proves presence."""
    ss, pr = _restore(FULL_VALUES)
    assert ss["cfg_noise"] == 0.3
    assert ss["_keep::ho_min"] == 3 and ss["_keep::ho_colour"] == "delay"
    assert ss["ho_mined::fh"] is True
    assert ss["_keep::cfg_split_attr"] == "service"
    assert pr["cfg_scn_max_loop"] == 3
    assert ss["cfg_prune_drop"] is True and ss["cfg_prune_on"] is True
    assert ss["_keep::sim_mode"] == "compare"
    assert ss["view"] == "Compare"
    assert ss["cfg_notation"] == "BPMN" and ss["cfg_currency"] == "CAD"
    assert pr["cmp_cell_a"] == "North" and pr["cfg_group_name"] == "MyScenarios"
    assert ss["_keep::cfg_family_bins"] == 5


def test_family_dedup_restores_its_value_and_the_checkbox_consumes_it():
    """Regression for 117e6ed. Before that fix the restore *mentioned*
    ``family_dedup`` (it added a note) but never restored it, so the
    static "is the name referenced?" guard in test_sessions_registry.py
    passed on the buggy code, and the trace guard above only proves the
    key exists. Check the value both ways, then that the fingerprint-keyed
    checkbox seeds itself from the stash.
    Checked by putting the old note-only restore back: this fails."""
    for value in (True, False):
        ss, _ = _restore({**FULL_VALUES, "family_dedup": value})
        assert ss.get("_pending_family_dedup") is value, (
            f"family_dedup={value} was not restored as {value}")
    consumer = re.search(
        r'_dedup_key = f"family_dedup::\{_fam_fp\}"(.{0,600})', _SRC, flags=re.S)
    assert consumer, "the Family de-dup checkbox key changed"
    assert 'pop("_pending_family_dedup")' in consumer.group(1), (
        "the de-dup checkbox no longer seeds itself from the restored value")


def test_custom_traces_name_only_custom_parameters():
    """A parameter is either bound (generic restore) or listed here."""
    both = sorted(set(_CUSTOM_TRACES) & {p.id for p in bound()})
    assert not both, f"bound parameters need no custom trace: {both}"
