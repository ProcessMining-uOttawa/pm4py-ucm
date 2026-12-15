"""Applying a project to the session (out of the app script with #314):
the filters, then every setting, then the dashboards kept for the browser.

Called at the top of the run that opens a project, before any widget is
drawn: a widget's key can no longer be written once it is. The registry
(``sessions.registry``) carries the settings bound to one widget; the rest
is here. Nothing of the script is read, and nothing is kept in a module
variable.
"""
from __future__ import annotations

import streamlit as st

from ucm_app import decomp as _decomp
from ucm_app import filterwin as _fw
from ucm_app.bridges import _BRIDGE_OK
from ucm_app.bridges import _sessions
from ucm_app.constants import _NONE_OPT
from ucm_app.logdata import _as_hashable
from ucm_app.mining import _handover_flag
from ucm_app.state import _seed_csv_state
from ucm_app.state import _sticky_seed


def _apply_filter_spec_to_state(fspec, fh, pr):
    """Reverse-map a saved ``filter_spec`` onto the app's filter state: the
    rename map, the two one-click reductions, and the *Filter the log…*
    window's committed filters (``_fw.COMMITTED``, a plain session key no
    widget owns). ``pr`` (the restore slot) is no longer written: since
    #190 no filter lives in a widget outside the window."""
    ss = st.session_state
    spec = {k: v for k, v in (tuple(pair) for pair in (fspec or []))}
    # The cost model rides the spec only while computing (#175 stage 1);
    # a project carries it as its own ``cost_model`` parameter.
    spec.pop("cost_model", None)
    # What this spec does not carry is cleared: these entries outlive a
    # project switch otherwise (the previous project's renames, caps).
    for _k in ("rename_map_applied", "_activity_cap", "_variant_cap"):
        ss.pop(_k, None)
    if "rename_map" in spec:
        ss["rename_map_applied"] = {
            str(a): str(b) for a, b in (tuple(p) for p in spec["rename_map"])}
    if "activity_cap" in spec:
        # Like ``variant_cap``: a plain session entry, not a widget value.
        ss["_activity_cap"] = tuple(str(a) for a in spec["activity_cap"])
    if "variant_cap" in spec:
        # A one-click variant reduction: a plain session entry — the rail
        # merges it back into the spec each run. Coerced to tuples because a
        # project round-trips through JSON as lists.
        _lo, _hi, _base = spec["variant_cap"]
        ss["_variant_cap"] = (int(_lo), int(_hi), _as_hashable(_base))
    ss[_fw.COMMITTED] = _fw.coerce(spec)
    # Bind them to this log, so the rail's "a different log clears the
    # filters" check does not drop what was just restored.
    ss["_filter_log_fh"] = fh


def _apply_project_config(cfg, fh, csv_columns=None):
    """Seed session_state from a project's config. Returns human notes about
    anything only partially applied."""
    ss = st.session_state
    # Restoring even the same bytes starts with the project's dashboards.
    ss.pop("pending_pin", None)
    # A hand-over shown on the model is not part of a project (#350).
    ss.pop("ho_on_model", None)
    ss.pop("ho_model_note", None)
    # The restored project may define a different family on the same log.
    # Only show it after its own Cells tab has mined it.
    for key in ("family_result", "family_fp", "family_attrs_mined"):
        ss.pop(key, None)
    pr = {}          # restore slot for value=/default= widgets (see _rv)
    notes = []
    # Every parameter bound to one widget in the registry (its key, sticky
    # mirror or restore slot; #174). What follows is the custom remainder.
    _sessions.restore_bound(cfg, ss, pr)
    # Same reason: the Infrequent paths controls sit in the sidebar above
    # the log gate. A project saved before they existed leaves them off.
    # The section is a toggle: open (and on) exactly when the project has a
    # threshold. Its three settings are rendered only while it is open, so
    # each is written both to its widget key (in case it is open now) and
    # to the durable mirror _sticky reads when it opens later.
    _pr_share = int(round(max(0.0, min(
        0.5, float(cfg.get("prune_min_share") or 0))) * 100))
    _pr_cases = max(0, int(cfg.get("prune_min_cases") or 0))
    _pr_drop = bool(cfg.get("prune_drop_cases"))
    for _pk, _pv in (("cfg_prune_share", _pr_share),
                     ("cfg_prune_cases", _pr_cases),
                     ("cfg_prune_drop", _pr_drop)):
        ss[_pk] = _pv
        _sticky_seed(_pk, _pv)
    ss["cfg_prune_on"] = bool(_pr_share or _pr_cases)
    # The hand-over section: the mined flag is keyed by the log, the two
    # picture settings are sticky main-area widgets (seeded through their
    # mirrors, since the Model view may not be the one rendering now).
    if cfg.get("handover_mined"):
        ss[_handover_flag(fh)] = True
    else:
        ss.pop(_handover_flag(fh), None)
    if "handover_colour" not in cfg and cfg.get("handover_heatmap"):
        # A project saved by the boolean heat-map switch this replaced.
        _sticky_seed("ho_colour", "delay")
    # The cost columns: a sidebar multiselect, clamped to the log's columns
    # when it renders; None (an older project) leaves the detection to run.
    if cfg.get("cost_columns") is not None:
        ss["cfg_cost_cols"] = [str(c) for c in cfg["cost_columns"]]
        ss[f"cost_cols_seeded::{fh}"] = True
    else:
        # None: not chosen yet, so the detection runs again (an empty list
        # is an explicit "none" and is kept, above).
        ss.pop("cfg_cost_cols", None)
        ss.pop(f"cost_cols_seeded::{fh}", None)
    if "decomposition" in cfg:
        # applied_decomp, the operator rules and the Custom values (#193).
        ss["cfg_decomp_preset"] = _decomp.restore(ss, cfg["decomposition"])
    if "resource_attribute" not in cfg:
        # Let the per-log performer seeding choose again.
        ss.pop(f"performer_seeded::{fh}", None)
    if "resource_attribute" in cfg:
        _ra = cfg["resource_attribute"]
        # The project's choice stands: no per-log performer seeding.
        ss[f"performer_seeded::{fh}"] = True
        if _ra in ("org:role", "org:resource"):
            ss["cfg_resource_choice"] = _ra
        elif _ra == "":
            ss["cfg_resource_choice"] = "(none)"
        else:
            ss["cfg_resource_choice"] = "Other..."
            ss["cfg_resource_custom"] = _ra
    # Seed both the staged multiselect and the applied value (the metrics go
    # through an Apply button now), so a resumed project's overlay takes effect
    # immediately instead of showing as an unapplied change.
    # Overlay settings the project does not carry fall back to the
    # defaults, not to the previous project's (same log, same keys).
    for _ok, _keys in (("overlay_nodes", ("overlay_nodes", "overlay_nodes_applied")),
                       ("overlay_edges", ("overlay_edges", "overlay_edges_applied")),
                       ("overlay_replay", ("overlay_replay",)),
                       ("overlay_heatmap", ("overlay_heatmap",))):
        if _ok not in cfg:
            for _key in _keys:
                ss.pop(f"{_key}::{fh}", None)
    if "overlay_nodes" in cfg:
        ss[f"overlay_nodes::{fh}"] = list(cfg["overlay_nodes"])
        ss[f"overlay_nodes_applied::{fh}"] = list(cfg["overlay_nodes"])
    if "overlay_edges" in cfg:
        ss[f"overlay_edges::{fh}"] = list(cfg["overlay_edges"])
        ss[f"overlay_edges_applied::{fh}"] = list(cfg["overlay_edges"])
    # Replay opt-out. Seeded directly like the heat-map checkbox below; the
    # metric picks above are restored as PICKED, so a project saved with the
    # replay off comes back with both the user's metrics and their opt-out.
    if "overlay_replay" in cfg:
        ss[f"overlay_replay::{fh}"] = bool(cfg["overlay_replay"])
    # Heat-map on/off + scale (the checkbox / radio carry no value=/index that
    # clashes with a pre-set key, so seed them directly, warning-free).
    if "overlay_heatmap" in cfg:
        ss[f"overlay_heatmap::{fh}"] = bool(cfg["overlay_heatmap"])
    # Scale radio. Prefer the current scope key; migrate the old boolean
    # overlay_heatmap_global from projects written before the 3-way scale.
    if cfg.get("overlay_heat_palette") in ("standard", "cvd", "grey"):
        ss["cfg_heat_palette"] = cfg["overlay_heat_palette"]
    _scope = cfg.get("overlay_heatmap_scope")
    if _scope is None and "overlay_heatmap_global" in cfg:
        _scope = "global" if cfg["overlay_heatmap_global"] else "local"
    if _scope is not None:
        ss[f"overlay_heat_scope::{fh}"] = {
            "global": "Per family member (across its maps)",
            "family": "Global (across family members)",
        }.get(_scope, "Local (per map)")
    _cols = csv_columns or cfg.get("csv_columns")
    if _cols:
        _seed_csv_state(_cols, fh)
    _apply_filter_spec_to_state(cfg.get("filter_spec", []), fh, pr)
    # An omitted restriction means all values, even for a previously
    # visited attribute. Reset both live widgets and sticky mirrors.
    for key in list(ss):
        if (key in ("family_attr1", "family_attr2", "_keep::family_attr1",
                    "_keep::family_attr2")
                or key.startswith(("family_values_", "_keep::family_values_"))):
            ss.pop(key, None)
    _fa = cfg.get("family_attrs") or []
    if _fa:
        # The Family view's attribute selectboxes are main-area widgets, so
        # seeding their raw keys here would be garbage collected before the
        # view is ever opened (the active view on load is often Dashboards).
        # Seed the durable sticky mirror instead so First/Second attribute
        # restore correctly — and stash cfg_family_attrs so an immediate
        # re-save (before the Family view is opened) round-trips them too.
        _sticky_seed("family_attr1", _fa[0])
        _sticky_seed("family_attr2", _fa[1] if len(_fa) > 1 else _NONE_OPT)
        ss["cfg_family_attrs"] = list(_fa)
        # Unlike the Model/Dashboards views (which recompute on render), the
        # Family view mines only on a button click, so a resumed project would
        # otherwise show its restored attributes but no mined family — and
        # Compare, which reads the mined family, would stay empty. Flag a
        # one-shot auto-mine so opening the Family tab reproduces the family
        # (and therefore Compare) the way the other views already reproduce.
        ss["_family_auto_mine"] = True
    else:
        _sticky_seed("family_attr1", _NONE_OPT)
        _sticky_seed("family_attr2", _NONE_OPT)
        ss["cfg_family_attrs"] = []
        ss.pop("_family_auto_mine", None)
    _fiv = []
    for pair in (cfg.get("family_include_values") or []):
        _attr, _labels = tuple(pair)
        _sticky_seed(f"family_values_{_attr}", list(_labels))
        _fiv.append((str(_attr), tuple(str(x) for x in _labels)))
    # What Save reads before the Family view renders (it fills this itself
    # once open): without it an immediate re-save lost the selection.
    ss["cfg_family_include_values"] = tuple(sorted(_fiv)) or None
    ss.pop("_pending_family_dedup", None)
    # What Save reads too (the checkbox fills it once the Family view
    # renders): an immediate re-save wrote False over the project's True.
    ss["cfg_family_dedup"] = bool(cfg.get("family_dedup", False))
    if "family_dedup" in cfg:
        # The de-dup checkbox is keyed by the family fingerprint, which is not
        # known until the family is mined — stash the value for the checkbox to
        # pick up when it renders (see the Family downloads section).
        ss["_pending_family_dedup"] = bool(cfg["family_dedup"])
    if _fa:
        notes.append("the Family view re-mines the family automatically "
                     "when you open its Cells tab; Compare and Report then "
                     "follow.")
    ss["_project_restore"] = pr
    return notes


def _stash_pending_dashboards(payload, fh, log_hash=None):
    """Queue a project's dashboards to be written into the island's localStorage
    by the bridge (docs/sessions.md §11). No-op if the bridge is unavailable or
    the project carries no usable dashboards. The registry goes to the browser,
    not session_state, so it rides its own channel rather than the config.

    ``fh`` is the key the dashboards are kept under
    (``filterwin.dashboards_key``); ``log_hash`` is the file's own. When
    they differ the privacy step is on, and only dashboards that say they
    were made under this very key are written: others were made on other
    data, and their filters could select the wrong cases here. Returns
    ``False`` when the project's dashboards were left out for that reason."""
    if not _BRIDGE_OK or not payload:
        return True
    _reg = _sessions.unwrap_registry(payload)
    if _reg is None:
        return True
    if log_hash is not None and fh != log_hash and (
            not isinstance(payload, dict) or payload.get("key") != fh):
        return False
    # A token stable across reruns so the bridge applies this restore once. The
    # loaded-id already uniquely identifies this Load action; pair it with the
    # log hash (the registry is namespaced by hash).
    _token = f"restore:{fh}:{st.session_state.get('project_loaded_id', '')}"
    st.session_state["pending_dashboards"] = {
        "registry": _reg, "token": _token, "storage_key": fh,
    }
    return True


#: Shown with the load notes when a project was saved by a newer app.
_NEWER_PROJECT_NOTE = (
    "this project was saved by a newer version of the app — settings this "
    "version does not know were not applied. Update the app to restore "
    "them.")
