"""Mining and rendering: the cached miner, pruning, hand-over, splits, SVG / PNG / BPMN renders.

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations

import json as _json
import os
import tempfile
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st

from pm4py_ucm.util.names import attribute_names as _attribute_names


import pm4py
import pm4py_ucm
from pm4py_ucm.algo.discovery import miner as _miner
from pm4py_ucm.visualization.ucm import visualizer as _visualizer
from pm4py_ucm.visualization.ucm import stacked as _stacked
from pm4py_ucm.visualization.ucm import dot as _dotmod
from pm4py_ucm.visualization.ucm import svg as _svgmod

# Pillow's default decompression-bomb guard (~178M px) rejects very
# large composites (family grids, decomposed stacks); raise it to a
# still-sane 1B-pixel cap.
from PIL import Image as _PILImage
_PILImage.MAX_IMAGE_PIXELS = 1_000_000_000
from ucm_app.state import _sticky_get

from ucm_app.hosting import _CACHE_TTL
from ucm_app.constants import (
    _TABLE_KINDS,
)


# ---------------------------------------------------------------------------
# Mining (UCM only, no scenarios) — cached on the log + miner
# settings, plus a returned process-tree fingerprint so the scenario
# step can detect whether its inputs changed.
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _log_and_tree(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    noise_threshold: float,
    filter_spec: Tuple = (),
    _file_hash: str = "",
    _status=None,
):
    """Read the event log, apply the log filters, and discover its tree.

    Split out of :func:`_mine` and cached on the log, the noise threshold and
    the log filters. The process tree depends on none of the decomposition,
    resource or overlay settings, so changing those — in particular the
    decomposition, a live Model-view control — reuses the parsed, filtered log
    and the mined tree rather than re-reading and re-mining, which dominate
    the cost on complex logs. Changing a *filter* does re-mine, because it
    changes the log the model is mined from (see :func:`_apply_log_filters`).

    Returns ``(log, tree)``. ``log`` is a DataFrame (CSV import, or modern
    ``pm4py.read_xes``) or a pm4py ``EventLog`` (older pm4py releases).
    """
    def _phase(label: str) -> None:
        if _status is not None:
            _status.update(label=label)

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        if log_kind in _TABLE_KINDS:
            if not csv_columns:
                raise ValueError("The column mapping is required.")
            case_col, activity_col, ts_col, role_col, resource_col = csv_columns[:5]
            dayfirst = bool(csv_columns[5]) if len(csv_columns) > 5 else False
            start_col = _csv_start_col(csv_columns)
            if not (case_col and activity_col and ts_col):
                raise ValueError(
                    "Case, activity, and timestamp columns are required "
                    "for a table import."
                )
            _phase(f"Reading {_TABLE_LABELS[log_kind]}...")
            df = _read_table_bytes(log_bytes, log_kind, _csv_sheet(csv_columns),
                                   text_cols=(case_col,),
                               label_cols=(activity_col, role_col,
                                           resource_col))
            _phase(f"Formatting {len(df):,} events...")
            log = _format_csv_df(
                df, case_col, activity_col, ts_col, role_col, resource_col,
                dayfirst, start_col)
        else:
            _phase("Unpacking XES...")
            xes_bytes = _plain_xes_bytes(log_bytes, log_kind)
            xes_path = td / "log.xes"
            xes_path.write_bytes(xes_bytes)
            _phase("Reading XES...")
            log = pm4py.read_xes(str(xes_path))

        if filter_spec:
            _phase("Filtering the event log...")
            log = _apply_log_filters(log, filter_spec)

        _phase(
            "Discovering process tree "
            f"(noise threshold {noise_threshold:.2f})..."
        )
        tree = _miner.discover_process_tree(
            log, noise_threshold=float(noise_threshold),
        )
        return log, tree


def _prune_spec(min_cases, min_share_pct, drop_cases=False) -> Tuple:
    """The cache-friendly form of the *Infrequent paths* controls: ``()``
    when both thresholds are off, else ``(min_cases, min_share,
    drop_cases)`` with the share as a fraction."""
    min_cases = max(0, int(min_cases or 0))
    share = max(0.0, min(1.0, float(min_share_pct or 0) / 100.0))
    return ((min_cases, share, bool(drop_cases))
            if (min_cases or share) else ())


def _prune_arg(prune_spec: Tuple) -> Optional[Dict[str, Any]]:
    """``prune_spec`` as the ``prune=`` argument of the family miners."""
    if not prune_spec:
        return None
    return {"min_cases": int(prune_spec[0]), "min_share": float(prune_spec[1]),
            "drop_cases": bool(prune_spec[2])}


def _without_cases(log, case_ids):
    """``log`` (DataFrame or pm4py ``EventLog``) without ``case_ids``."""
    if not case_ids:
        return log
    gone = set(case_ids)
    if hasattr(log, "columns"):
        return log[~log["case:concept:name"].astype(str).isin(gone)]
    import copy
    out = copy.copy(log)
    out._list = [t for i, t in enumerate(log)
                 if str(t.attributes.get("concept:name", f"case_{i}"))
                 not in gone]
    return out


def _prune_summary(prune_spec: Tuple, results, total_cases: int,
                   dropped: int, cells: Optional[int] = None
                   ) -> Dict[str, Any]:
    """What one or several :class:`PruneResult` removed, for
    :func:`_prune_note`. ``cells`` is how many models ``results`` cover
    when that is more than the one (a split model, a family)."""
    removed = [b for r in results for b in r.removed]
    acts: Dict[str, None] = {}
    for b in removed:
        for a in b.activities:
            acts.setdefault(a)
    low = sum(r.affected_cases[0] for r in results)
    high = sum(r.affected_cases[1] for r in results)
    return {
        "min_cases": int(prune_spec[0]),
        "min_share": float(prune_spec[1]),
        "drop": bool(prune_spec[2]),
        "branches": len(removed),
        "skips": sum(1 for b in removed if not b.activities),
        "loops": sum(1 for b in removed if b.kind == "loop"),
        "activities": list(acts),
        "affected_low": low,
        "affected_high": high,
        "dropped": int(dropped),
        "total_cases": int(total_cases),
        "cells": cells,
        "cells_changed": sum(1 for r in results if r.removed),
    }


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _pruned_tree(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    noise_threshold: float,
    filter_spec: Tuple,
    prune_spec: Tuple,
    _file_hash: str,
):
    """The mined tree with its infrequent paths removed, and what went.

    The frequencies are the traversal counts of the *unpruned* tree, so
    this needs that tree's replay — the shared :func:`_parse_table`, which
    the Model view has usually built already and which every threshold
    then reuses: moving a control re-prunes, it does not replay the
    unpruned tree again.

    Returns ``(tree, summary, dropped_case_ids, repair_hints)``. The ids
    are empty unless the spec asks to drop the cases that walked a removed
    path. The hints are the nearest paths found for the non-fitting
    sequences on the unpruned tree, which the replay on the pruned tree
    reuses instead of aligning those sequences a second time. Only the
    tree, a few numbers, those ids and those paths are cached here, never
    the log (see :func:`_model_tree`).
    """
    log, tree = _log_and_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash,
    )
    parses = _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                          filter_spec, _file_hash, prune_spec=())
    # An alignment budget in proportion to the log (see the note in
    # _mine), from the library's own rule so the pruning pass is budgeted
    # the same way for one model, a split or a family.
    from pm4py_ucm.algo.traversal import scaled_repair_budget
    profile, _ = _screen_log(log_bytes, log_kind, csv_columns, filter_spec,
                             _file_hash)
    budget, per_sequence = scaled_repair_budget(profile.seq_variants)
    stats = pm4py_ucm.compute_traversal_stats(
        tree, log, parses=parses,
        max_repair_seconds=budget,
        max_repair_seconds_per_sequence=per_sequence,
    )
    min_cases, min_share, drop_cases = prune_spec
    res = pm4py_ucm.prune_infrequent_paths(
        tree, stats=stats, min_cases=int(min_cases),
        min_share=float(min_share))
    dropped = tuple(res.dropped_case_ids(log)) if drop_cases else ()
    summary = _prune_summary(prune_spec, [res], stats.total_cases,
                             len(dropped))
    return res.tree, summary, dropped, res.repair_hints


def _model_tree(log_bytes: bytes, log_kind: str, csv_columns,
                noise_threshold: float, filter_spec: Tuple, file_hash: str,
                prune_spec: Tuple = (), _status=None):
    """``(log, tree)`` for the model the views show: the mined tree, with
    its infrequent paths removed when ``prune_spec`` asks for it.

    When the spec also drops the cases that walked a removed path, the
    log returned is the log without them, so everything computed from the
    pair (overlays, replay, scenarios, variants) describes the same cases.

    Deliberately not cached itself. :func:`_log_and_tree` caches the log
    with the mined tree; caching the pair again per pruning setting would
    store one more copy of the log for every position of a slider.
    """
    log, tree = _log_and_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        file_hash, _status=_status,
    )
    if prune_spec:
        if _status is not None:
            _status.update(label="Removing infrequent paths...")
        tree, _, dropped, _ = _pruned_tree(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, file_hash)
        log = _without_cases(log, dropped)
    return log, tree


def _prune_note(prune: Optional[Dict[str, Any]]) -> None:
    """Say what the *Infrequent paths* controls removed from the model."""
    if not prune:
        return
    asked = []
    if prune["min_share"]:
        asked.append(f"under {prune['min_share'] * 100:g}% of their "
                     "decision point")
    if prune["min_cases"]:
        asked.append(f"walked by fewer than {prune['min_cases']:,} cases")
    asked_txt = " or ".join(asked)
    n = prune["branches"]
    cells = prune.get("cells")
    if not n:
        st.caption(
            f":material/content_cut: **Infrequent paths:** no branch is "
            f"{asked_txt}"
            + (f" in any of the {cells:,} models" if cells else "")
            + ", so nothing was removed.")
        return
    where = (f" in {prune['cells_changed']:,} of {cells:,} models, each "
             "judged on its own cases" if cells else "")
    parts = [f":material/content_cut: **{n:,} infrequent "
             f"{'path' if n == 1 else 'paths'} removed**{where} (branches "
             f"{asked_txt})."]
    acts = prune["activities"]
    if acts:
        shown = ", ".join(f"*{a}*" for a in acts[:8])
        more = f" and {len(acts) - 8} more" if len(acts) > 8 else ""
        parts.append(f"{len(acts):,} "
                     f"{'activity' if len(acts) == 1 else 'activities'} "
                     f"left the model: {shown}{more}.")
    details = []
    if prune["skips"]:
        details.append(f"{prune['skips']:,} rarely taken "
                       f"{'skip' if prune['skips'] == 1 else 'skips'}")
    if prune["loops"]:
        details.append(f"{prune['loops']:,} rarely taken "
                       f"{'repeat' if prune['loops'] == 1 else 'repeats'}")
    if details:
        parts.append("That includes " + " and ".join(details) + ".")
    low, high, total = (prune["affected_low"], prune["affected_high"],
                        prune["total_cases"])
    if prune.get("drop"):
        dropped = prune.get("dropped", 0)
        if dropped and total:
            parts.append(
                f"The {dropped:,} of {total:,} cases "
                f"({dropped / total * 100:.1f}%) that walked a removed path "
                "were **dropped**: the counts, times and scenarios here "
                "describe the remaining cases.")
    elif high and total:
        span = (f"{low:,}" if low == high else f"{low:,} to {high:,}")
        parts.append(
            f"{span} of {total:,} cases ({high / total * 100:.1f}%) "
            "walked a removed path and no longer fit the model exactly; "
            "they are **kept** in the log.")
    st.caption(" ".join(parts))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _parse_table(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    noise_threshold: float,
    filter_spec: Tuple,
    _file_hash: str,
    _progress=None,
    prune_spec: Tuple = (),
) -> Any:
    """Replay every distinct activity sequence once, for the whole app.

    The Model view's traversal counts and the Scenarios view's variant
    clustering need *the same* parses, and replay is by far the most
    expensive step on a large log — on BPI Challenge 2012 at
    ``noise_threshold=0.0`` it is ~23 minutes against 39 seconds to mine
    the tree. Computing it here, keyed exactly like :func:`_log_and_tree`,
    means opening both views pays for it once.

    Cached on the log + noise threshold + filters + pruning, i.e.
    everything the tree depends on. The integer-keyed parse data survives
    the cache round trip and stays valid against the fresh tree copy the
    caller holds; the table's own ``node_ids`` does not, and is not used.
    """
    from pm4py_ucm.algo.discovery.variants import parses as _parses_mod

    log, tree = _model_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash, prune_spec,
    )
    return _parses_mod.build(
        log, tree, coarsen_loops=True, progress_callback=_progress,
    )


def _wants_traversal(*metric_groups) -> bool:
    """Is any replay-based metric selected across these overlay layers?

    Replay is the costliest part of a mine, so it is computed only when
    something actually displays it.
    """
    from pm4py_ucm.algo.performance import TRAVERSAL_METRICS
    return any(m in TRAVERSAL_METRICS
               for group in metric_groups for m in (group or ()))


def _without_traversal(*metric_groups):
    """Each overlay layer without its replay-based metrics, as tuples."""
    from pm4py_ucm.algo.performance import TRAVERSAL_METRICS
    return tuple(tuple(m for m in (group or ()) if m not in TRAVERSAL_METRICS)
                 for group in metric_groups)


def _fit_note(fit: Optional[Dict[str, Any]]) -> None:
    """Say what the traversal counts cover, and how to widen it.

    A model mined with a noise threshold deliberately drops infrequent
    behaviour, so it explains only part of its log. Reporting counts
    without that context is what makes them surprising: the fix is to
    state the coverage, and to point at the knob that changes it.
    """
    if not fit or not fit.get("total_cases"):
        return
    total = fit["total_cases"]
    fitting, repaired = fit["fitting_cases"], fit["repaired_cases"]
    unexplained = fit["unexplained_cases"]
    ratio = fit["fitting_ratio"]

    parts = [f"**{fitting:,} of {total:,} cases ({ratio * 100:.0f}%) fit "
             f"this model exactly.**"]
    if repaired and not unexplained and ratio >= 0.7:
        # The usual case, on one line (#269): what the other cases are
        # counted as, and the consequence behind the "?".
        st.caption(
            parts[0] + f" The other {repaired:,} are counted on their "
            "closest path through the model.",
            help="So the numbers cover the whole log. For an activity the "
                 "model treats as mandatory, the count can read higher "
                 "than the events actually observed.")
        return
    if repaired:
        parts.append(
            f"The other {repaired:,} are counted on their closest path "
            "through the model, so the numbers cover the whole log — for "
            "an activity the model treats as mandatory that can read "
            "higher than the events actually observed.")
    if unexplained:
        # Say plainly that this is a time limit, not a verdict on the log.
        # Reported as one number with the genuine misfits, a budget
        # exhaustion reads as evidence about the model, which it is not.
        _budget = fit.get("repair_budget_s")
        _budget_txt = (f" (≤{_budget:.0f}s, scaled to this log's size)"
                       if _budget else "")
        parts.append(
            f"{unexplained:,} case(s) are **not counted**: they do not fit "
            "the model exactly, and aligning them to a nearest path ran out "
            f"of time{_budget_txt}. That is a time limit, not a finding — "
            "the count would likely shrink on a re-run of a smaller or "
            "filtered log.")
    if ratio < 0.7:
        parts.append(
            "A lower **noise threshold** keeps more of the behaviour and "
            "raises this fit (0.0 explains every case, at the cost of a "
            "busier model).")
    (st.warning if ratio < 0.7 else st.caption)(" ".join(parts))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _mine(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    decomposition_spec,
    resource_attribute: str,
    min_support: float,
    noise_threshold: float,
    overlay_nodes: Tuple[str, ...],
    overlay_edges: Tuple[str, ...],
    _file_hash: str,
    filter_spec: Tuple = (),
    compute_traversal: bool = True,
    _status=None,
    _progress=None,
    _parses=None,
    prune_spec: Tuple = (),
    cost_columns: Tuple = (),
    calendar_json: str = "",
) -> Dict[str, Any]:
    """Mine a UCM from the event log. Returns .jucm bytes + metadata.

    ``cost_columns`` are the log's cost columns (the sidebar's *Costs*
    section); the overlay's ``cost_*`` metrics read their sum per event.

    The log read, the log filters and the process-tree discovery are
    delegated to :func:`_log_and_tree`, which is cached on the log + noise
    threshold + filters — so changing the decomposition (or the resource /
    overlay settings) here rebuilds only the tree→UCM conversion, not the
    tree, while changing a filter re-mines from the filtered log.

    Decomposition is honoured here (the model preview reflects it), and
    the Scenarios view passes the same setting to :func:`_synthesize`, so
    its scenarios attach to the same decomposed model.
    """
    def _phase(label: str) -> None:
        if _status is not None:
            _status.update(label=label)

    _mine_started = time.perf_counter()
    log, tree = _model_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash, prune_spec, _status=_status,
    )

    params: Dict[str, Any] = {"process_tree": tree}
    # Commas separate names; a column named with a space is one (#348).
    attrs = _attribute_names(resource_attribute, getattr(log, "columns", None))
    if not attrs:
        params["resource_attribute"] = False
    elif len(attrs) == 1:
        params["resource_attribute"] = attrs[0]
    else:
        params["resource_attribute"] = attrs
    if attrs:
        params["resource_parameters"] = {"min_support": float(min_support)}

    if decomposition_spec == "off":
        decomp_arg = "off"
    else:
        decomp_arg = dict(decomposition_spec)

    _phase("Mining performers & converting tree to UCM...")
    ucm = pm4py_ucm.discover_ucm_inductive(
        log, parameters=params, decomposition=decomp_arg,
    )

    traversal = None
    # ``compute_traversal`` is the caller's decision and overrides the
    # metric selection. Without it this function re-derived the answer from
    # the overlay tuples alone and replayed regardless — so the replay gate
    # outside only stopped the *shared* parse table being pre-built, and
    # compute_traversal_stats simply rebuilt one internally. The gate then
    # cost time instead of saving it, and "drop these metrics" computed
    # them anyway.
    if compute_traversal and _wants_traversal(overlay_nodes, overlay_edges):
        # Replay-based counts. Costed per distinct activity sequence (and,
        # for non-fitting ones, per alignment), so this is far cheaper than
        # per case — but it is still the most expensive step of a mine, so
        # it only runs when a traversal metric is actually selected.
        # Report per-variant progress the way the Scenarios view does.
        # This is the longest phase of a mine on a big log, and without a
        # count and an estimate there is no way to tell a slow run from a
        # hung one — the alignment stage in particular is bounded, but
        # that is only reassuring if you can see it advancing.
        _phase("Replaying the log on the model...")
        # Scale the alignment-repair budget to the work already done. The
        # library default is a flat 10s total / 1s per sequence, which is
        # generous on a log that mined in 0.1s and absurdly stingy on one
        # that took four minutes — the same budget either way, so on a hard
        # log almost every non-fitting case is abandoned as "unexplained"
        # and the coverage figure reports a timeout as if it were a
        # property of the model. Allowing repair roughly the time the mine
        # itself took keeps that proportionate, and the floor preserves the
        # library default on fast logs.
        # Scale on the log, not on elapsed time: _log_and_tree is cached, so
        # on the run that actually reaches this line the "mine" above was
        # usually a cache hit of ~0s and an elapsed-based budget silently
        # collapses to its floor. Distinct sequences is the stable quantity
        # and the right one — the repair phase iterates over sequences that
        # did not fit, so its work grows with them.
        _repair_profile, _ = _screen_log(log_bytes, log_kind, csv_columns,
                                         filter_spec, _file_hash)
        _elapsed = time.perf_counter() - _mine_started
        _repair_budget = min(120.0, max(10.0, _elapsed,
                                        _repair_profile.seq_variants / 50.0))
        _repair_per_seq = max(1.0, _repair_budget / 20.0)
        traversal = pm4py_ucm.compute_traversal_stats(
            tree, log, progress_callback=_progress, parses=_parses,
            max_repair_seconds=_repair_budget,
            max_repair_seconds_per_sequence=_repair_per_seq,
            # After a pruning, most non-fitting sequences were already
            # aligned on the unpruned tree; a cache hit, see _model_tree.
            repair_hints=(_pruned_tree(
                log_bytes, log_kind, csv_columns, noise_threshold,
                filter_spec, prune_spec, _file_hash)[3]
                if prune_spec else None),
        )

    if overlay_nodes or overlay_edges:
        _phase("Computing performance overlay...")
        pm4py_ucm.annotate_performance(
            ucm, log,
            node_metrics=list(overlay_nodes),
            edge_metrics=list(overlay_edges),
            traversal=traversal, tree=tree,
            parameters={**_cost_params(cost_columns, calendar_json),
                        "resource_attribute": resource_attribute or False},
        )

    _phase("Writing .jucm...")
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        pm4py_ucm.write_ucm(ucm, str(jucm_path))
        jucm_bytes = jucm_path.read_bytes()

    # Case / activity counts for the metrics row. ``log`` here is
    # either a DataFrame (CSV path, or modern pm4py.read_xes) or a
    # pm4py EventLog (older pm4py releases).
    try:
        n_cases = int(log["case:concept:name"].nunique())
        n_activities = int(log["concept:name"].nunique())
        n_events = int(len(log))
    except (KeyError, TypeError, AttributeError):
        n_cases = len(log)
        activities: set = set()
        n_events = 0
        for trace in log:
            for event in trace:
                activities.add(event.get("concept:name"))
                n_events += 1
        n_activities = len(activities)

    out = {
        "jucm": jucm_bytes,
        "n_maps": len(ucm.maps),
        "n_nodes": sum(len(m.nodes) for m in ucm.maps),
        "n_cases": n_cases,
        "n_events": n_events,
        "n_activities": n_activities,
    }
    if traversal is not None:
        # Coverage travels with the model so the view can say what the
        # counts describe — a model mined with a noise threshold explains
        # only part of its log, and the numbers must not imply otherwise.
        out["fit"] = {
            "total_cases": traversal.total_cases,
            "fitting_cases": traversal.fitting_cases,
            "repaired_cases": traversal.repaired_cases,
            "unexplained_cases": traversal.unexplained_cases,
            "fitting_ratio": traversal.fitting_ratio,
            "coverage": traversal.coverage,
            # What the repair phase was allowed, so an "unexplained" count
            # can be read as the budget decision it is.
            "repair_budget_s": _repair_budget,
        }
        # The aligned paths of the non-fitting sequences, so the hand-over
        # network can count those cases along the same paths the traversal
        # counts use without aligning them again.
        out["repaired_paths"] = dict(traversal.repaired_paths)
    if prune_spec:
        # A cache hit: _model_tree above has just computed it.
        _, out["prune"], out["dropped_case_ids"], _ = _pruned_tree(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, _file_hash)
    return out


@st.cache_data(show_spinner="Mining the hand-over network...", ttl=_CACHE_TTL)
def _handover_network(log_bytes: bytes, log_kind: str, csv_columns,
                      noise_threshold: float, filter_spec: Tuple,
                      prune_spec: Tuple, resource_attribute: str,
                      paths_fp: str, _repaired_paths, _file_hash: str,
                      cost_columns: Tuple = (), calendar_json: str = ""):
    """The hand-over of work between performers, counted along the model
    the Model view shows (issue #161; see ``pm4py_ucm.algo.handover``).

    ``_repaired_paths`` are the aligned paths of the non-fitting sequences
    the mine kept (``mined["repaired_paths"]``), so those cases are
    counted along the same paths as the traversal counts without a second
    alignment; ``paths_fp`` stands in for them in the cache key. With the
    replay off there are none, and the non-fitting cases are reported as
    not counted rather than aligned here.
    """
    log, tree = _model_tree(log_bytes, log_kind, csv_columns, noise_threshold,
                            filter_spec, _file_hash, prune_spec)
    return pm4py_ucm.discover_handover(
        log, resource_attribute, tree=tree,
        repaired_paths=_repaired_paths if _repaired_paths is not None else {},
        cost_columns=list(cost_columns) or None,
        calendar=calendar_json or None)


@st.cache_data(show_spinner="Profiling the performers...", ttl=_CACHE_TTL)
def _performer_profile(log_bytes: bytes, log_kind: str, csv_columns,
                       noise_threshold: float, filter_spec: Tuple,
                       prune_spec: Tuple, resource_attribute: str,
                       paths_fp: str, _repaired_paths, _file_hash: str,
                       cost_columns: Tuple = (), calendar_json: str = ""):
    """*Performers at a glance* (#198): ``pm4py_ucm.performer_profile`` of
    the network :func:`_handover_network` mines with the same arguments,
    on the same log, so the table and the network agree."""
    net = _handover_network(log_bytes, log_kind, csv_columns, noise_threshold,
                            filter_spec, prune_spec, resource_attribute,
                            paths_fp, _repaired_paths, _file_hash,
                            cost_columns, calendar_json)
    log, _ = _model_tree(log_bytes, log_kind, csv_columns, noise_threshold,
                         filter_spec, _file_hash, prune_spec)
    return pm4py_ucm.performer_profile(net, log,
                                       calendar=calendar_json or None)


def _pin_target_picker(key: str, new_name: str):
    """A *Pin to* selectbox over the dashboards the island has saved, plus
    "New dashboard: <new_name>"; returns the ``dashboard`` entry of a
    ``pending_pin`` (``{"id"}`` for an existing one, ``{"name"}`` for a new
    one, or ``None`` for the active dashboard when none is known yet).

    The names come from the bridge's snapshot of the island's registry
    (``dashboards_snapshot``), which the main area refreshes on every run,
    so a dashboard made a moment ago is offered.
    """
    snap = st.session_state.get("dashboards_snapshot") or {}
    reg = (snap.get("registry") if isinstance(snap, dict) else None) or {}
    boards = [d for d in (reg.get("dashboards") or [])
              if isinstance(d, dict) and d.get("id")]
    new_label = f"New dashboard: {new_name}"
    options = [new_label] + [str(d.get("name") or "Dashboard") for d in boards]
    active = reg.get("active")
    default = 0
    for i, d in enumerate(boards):
        if d.get("id") == active:
            default = i + 1
            break
    if not any(str(d.get("name")) == new_name for d in boards):
        default = 0 if not boards else default
    choice = st.selectbox("Pin to", options=options, index=default, key=key,
                          help="An existing dashboard, or a new one that "
                               "the pin creates and opens.")
    if choice == new_label:
        return {"name": new_name}
    for d in boards:
        if str(d.get("name") or "Dashboard") == choice:
            return {"id": d["id"], "name": choice}
    return None


def _cost_params(cost_columns, calendar_json: str = "") -> Dict[str, Any]:
    """The ``parameters`` entries that hand the log's cost columns and, on
    the working clock, the business calendar (#175 stage 2; a JSON string,
    so it can be a cache key) to the overlay, the family statistics and
    the split miner (``{}`` without either)."""
    out: Dict[str, Any] = {}
    if cost_columns:
        out["cost_columns"] = list(cost_columns)
    if calendar_json:
        out["calendar"] = _json_loads(calendar_json)
    return out


def _json_loads(text: str):
    import json
    return json.loads(text)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cost_column_options(log_bytes: bytes, log_kind: str, csv_columns,
                         filter_spec: Tuple, _file_hash: str):
    """``(numeric columns, detected cost columns)`` of the loaded log, for
    the sidebar's *Costs* section (``pm4py_ucm.algo.cost``)."""
    from pm4py_ucm.algo.cost import detect_cost_columns
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    numeric = [str(c) for c in df.columns
               if pd.api.types.is_numeric_dtype(df[c])
               and not pd.api.types.is_bool_dtype(df[c])
               and str(c) not in ("case:concept:name", "concept:name")]
    detected = detect_cost_columns(df)
    for c in detected:
        if c not in numeric:
            numeric.append(c)
    return numeric, detected


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cost_by_performer(log_bytes: bytes, log_kind: str, csv_columns,
                       filter_spec: Tuple, _file_hash: str,
                       cost_columns: Tuple, attribute: str):
    """Cost per value of ``attribute`` (a performer attribute) on the
    filtered log — the components' side of the cost picture."""
    from pm4py_ucm.algo.cost import cost_by
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    return cost_by(df, list(cost_columns), attribute)


def _handover_flag(file_hash: str) -> str:
    """Session key: the hand-over network was asked for on this log."""
    return f"ho_mined::{file_hash}"


def _handover_wanted(file_hash: str) -> bool:
    """Whether the dashboards should carry the hand-over network: the user
    asked for it in the Model view this session, or a saved dashboard
    already uses it (the snapshot the bridge keeps names the widget kind
    or a ``handover*`` metric)."""
    if st.session_state.get(_handover_flag(file_hash)):
        return True
    snap = st.session_state.get("dashboards_snapshot")
    return bool(snap) and '"handover' in _json.dumps(snap)


def _handover_net_for_dashboard(mined, log_bytes, log_kind, csv_columns,
                                noise_threshold, filter_spec, prune_spec,
                                resource_attribute, file_hash,
                                cost_columns: Tuple = (),
                                calendar_json: str = ""):
    """``(network, fingerprint)`` for the dashboards, or ``(None, "")``.
    ``calendar_json``: the business calendar on the working clock (its
    delays then count working time, like the dashboards' other durations),
    else ``""``.

    Mined only when :func:`_handover_wanted`; otherwise a pinned widget
    shows a placeholder that says where to mine it and the hand-over
    metrics stay unavailable in the composer.
    """
    if not resource_attribute.strip() or mined is None:
        return None, ""
    if not _handover_wanted(file_hash):
        return None, ""
    paths = mined.get("repaired_paths")
    fp = _arg_fingerprint(sorted(paths.items()) if paths else None)
    try:
        net = _handover_network(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, resource_attribute, fp, paths, file_hash,
            cost_columns, calendar_json)
    except Exception:
        return None, ""
    return net, _arg_fingerprint(file_hash, filter_spec, prune_spec,
                                 noise_threshold, resource_attribute, fp,
                                 cost_columns, calendar_json)


def _handover_svg_for_dashboard(net, currency: str = "") -> str:
    """The network's SVG for a pinned ``handover`` widget, or ``""``.

    The **whole** network, with the Model view's heat-map setting: the
    "hide hand-offs below" threshold is a reading aid of the Model view's
    picture, not a property of the network, so a dashboard shows every
    hand-off (the exported page does the same).
    """
    if net is None:
        return ""
    try:
        from pm4py_ucm.visualization.handover import handover_svg
        return handover_svg(net, colour_by=str(_sticky_get("ho_colour", "count")),
                            currency=currency)
    except Exception:
        return ""


#: Most values an attribute may have to be offered as a split.
_SPLIT_MAX_VALUES = 200


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _split_attributes(log_bytes: bytes, log_kind: str, csv_columns,
                      filter_spec: Tuple, _file_hash: str) -> Dict[str, int]:
    """``{attribute: distinct values}`` for the case attributes the Model
    view can be split on: case-constant, categorical, 2 to
    ``_SPLIT_MAX_VALUES`` values, or 1 (a number too) that some cases do
    not have. Read on the filtered log."""
    from pm4py_ucm.algo.discovery.families import detect_case_attributes
    from pm4py_ucm.algo.discovery.families.partition import one_spelling

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    try:
        specs, per_case = detect_case_attributes(
            df, max_enum_cardinality=_SPLIT_MAX_VALUES, single_values=True)
    except Exception:
        return {}
    out: Dict[str, int] = {}
    for spec in specs.values():
        values = per_case[spec.source_name]
        n = int(one_spelling(values, spec.type).nunique(dropna=True))
        if n == 1 and not values.isna().any():
            continue
        if n > 1 and spec.type not in ("enumeration", "boolean"):
            continue
        if n <= _SPLIT_MAX_VALUES:
            out[spec.source_name] = n
    return dict(sorted(out.items()))


@st.cache_data(show_spinner="Looking for a mixture of processes...", ttl=_CACHE_TTL)
def _split_suggestions(log_bytes: bytes, log_kind: str, csv_columns,
                       filter_spec: Tuple, _file_hash: str) -> List[Dict[str, Any]]:
    """The split advisor's candidates (``suggest_splits``, issue #167) as
    table rows, best first — computed only when the user opens the
    *Split by attribute* dialog, never on upload."""
    from pm4py_ucm.algo.discovery.families import suggest_splits

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    return [c.to_row() for c in suggest_splits(df, max_values=_SPLIT_MAX_VALUES)]


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _mine_split(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    split_attribute: str,
    decomposition_spec,
    resource_attribute: str,
    min_support: float,
    noise_threshold: float,
    overlay_nodes: Tuple[str, ...],
    overlay_edges: Tuple[str, ...],
    _file_hash: str,
    filter_spec: Tuple = (),
    _status=None,
    _progress=None,
    prune_spec: Tuple = (),
    cost_columns: Tuple = (),
    calendar_json: str = "",
) -> Dict[str, Any]:
    """Mine the model split along ``split_attribute``. Same result shape as
    :func:`_mine`, plus a ``split`` entry.

    One model per value, mined from that value's cases, under a root map
    with one stub per value (:func:`pm4py_ucm.discover_ucm_by_attribute`).
    The whole-log tree is never mined here, and each case is replayed on
    its own value's model only, so the shared parse table is not used.
    """
    if _status is not None:
        _status.update(label=f"Mining one model per value of "
                             f"{split_attribute}...")
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    params: Dict[str, Any] = {}
    # Commas separate names; a column named with a space is one (#348).
    attrs = _attribute_names(resource_attribute, df.columns)
    if not attrs:
        params["resource_attribute"] = False
    elif len(attrs) == 1:
        params["resource_attribute"] = attrs[0]
    else:
        params["resource_attribute"] = attrs
    if attrs:
        params["resource_parameters"] = {"min_support": float(min_support)}
    decomp_arg = ("off" if decomposition_spec == "off"
                  else dict(decomposition_spec))
    fit: Dict[str, int] = {}
    params.update(_cost_params(cost_columns, calendar_json))
    ucm, family = pm4py_ucm.discover_ucm_by_attribute(
        df, split_attribute,
        decomposition=decomp_arg,
        noise_threshold=float(noise_threshold),
        node_metrics=list(overlay_nodes), edge_metrics=list(overlay_edges),
        parameters=params, progress_callback=_progress,
        return_family=True, fit=fit, prune=_prune_arg(prune_spec),
    )
    # With pruning that drops cases, the model is about the remaining ones.
    if family.pruned_case_ids:
        df = _without_cases(df, family.pruned_case_ids)
    if _status is not None:
        _status.update(label="Writing .jucm...")
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        pm4py_ucm.write_ucm(ucm, str(jucm_path))
        jucm_bytes = jucm_path.read_bytes()
    out = {
        "jucm": jucm_bytes,
        "n_maps": len(ucm.maps),
        "n_nodes": sum(len(m.nodes) for m in ucm.maps),
        "n_cases": int(df["case:concept:name"].nunique()),
        "n_events": int(len(df)),
        "n_activities": int(df["concept:name"].nunique()),
        "split": {
            "attribute": split_attribute,
            "values": len(family.cells),
            "cases": int(sum(c.n_cases for c in family.cells)),
            "largest_map": max(len(m.nodes) for m in ucm.maps),
            "note": family.attributes[0].value_note,
            "mixed": family.attributes[0].mixed_cases,
        },
    }
    if prune_spec:
        out["prune"] = _family_prune_summary(family, prune_spec)
        out["dropped_case_ids"] = tuple(family.pruned_case_ids)
    if fit.get("total_cases"):
        out["fit"] = dict(
            fit,
            fitting_ratio=fit["fitting_cases"] / fit["total_cases"],
            coverage=((fit["fitting_cases"] + fit["repaired_cases"])
                      / fit["total_cases"]),
        )
    return out


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _render_cached(jucm_bytes: bytes, style: str,
                   heatmap: bool = False,
                   node_metric: Optional[str] = None,
                   edge_metric: Optional[str] = None,
                   heatmap_global: bool = False,
                   heat_palette: str = "standard") -> bytes:
    from pm4py_ucm.visualization.ucm.variants.classic import heat_flag
    heat_node = ((node_metric, heat_flag(node_metric, heat_palette))
                 if heatmap and node_metric else None)
    heat_edge = ((edge_metric, heat_flag(edge_metric, heat_palette))
                 if heatmap and edge_metric else None)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        jucm_path = td / "model.jucm"
        jucm_path.write_bytes(jucm_bytes)
        ucm = pm4py_ucm.read_ucm(str(jucm_path))
        png_path = td / "model.png"
        _render_png(ucm, style, str(png_path),
                    heatmap_node=heat_node, heatmap_edge=heat_edge,
                    heatmap_global=heatmap_global)
        return png_path.read_bytes()


# Inline-SVG model rendering (single/stacked, navigable stub links, the
# dynamic-stub picker markup) lives in the PACKAGE
# (pm4py_ucm.visualization.ucm.svg), so the app, the family grid, and the
# HTML reports share one implementation and it carries unit tests. This
# app keeps only the Streamlit-specific viewer (_svg_viewer) and the
# cached wrappers below.


# Both BPMN downloads nest plug-ins as collapsed sub-processes rather than
# the library's default call activities: bpmn.io (where most people will
# open the file) drills into a collapsed sub-process but has no way to reach
# the process a call activity points at, and pm4py's reader needs it too.
_APP_BPMN_OPTIONS = {"stubs": "inline"}


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _bpmn_cached(jucm_bytes: bytes,
                 heatmap: bool = False,
                 node_metric: Optional[str] = None,
                 edge_metric: Optional[str] = None,
                 heatmap_global: bool = False) -> bytes:
    """The model as a BPMN 2.0 file (cached per ``jucm`` + heat-map
    settings), carrying the active heat-map as BPMN-in-Color attributes.

    The ``.jucm`` holds the graphviz layout, whose component clusters may sit
    side by side; BPMN lanes must stack, so the exporter lays the maps out
    again with the swim-lane layouter (its warning is expected here and is
    silenced). Node metrics ride in the ``.jucm`` metadata already.
    Stubs are inlined (``_APP_BPMN_OPTIONS``) so viewers can drill down."""
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        jucm_path.write_bytes(jucm_bytes)
        ucm = pm4py_ucm.read_ucm(str(jucm_path))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        xml = pm4py_ucm.convert_to_bpmn_xml(
            ucm,
            heatmap_node=node_metric if heatmap else None,
            heatmap_edge=edge_metric if heatmap else None,
            heatmap_global=bool(heatmap and heatmap_global),
            validate=False,
            **_APP_BPMN_OPTIONS,
        )
    return xml.encode("utf-8")


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _family_bpmn_zip(mine_fingerprint: str, _family, umbrella_jucm: bytes,
                     heatmap: bool = False,
                     node_metric: Optional[str] = None,
                     edge_metric: Optional[str] = None,
                     heat_scope: str = "local") -> bytes:
    """Per-cell ``.bpmn`` files plus the umbrella as ``family_umbrella.bpmn``
    in one ``.zip`` — download-only, built on request. The umbrella is read
    back from its cached ``.jucm`` so the assembly is not repeated; the
    heat-map follows the view's scope (``"family"`` = one shared range)."""
    with tempfile.TemporaryDirectory() as td:
        umb_path = Path(td) / "umbrella.jucm"
        umb_path.write_bytes(umbrella_jucm)
        umbrella = pm4py_ucm.read_ucm(str(umb_path))
        zip_path = Path(td) / "family_bpmn.zip"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            pm4py_ucm.write_bpmn_family(
                _family, str(zip_path), assembled=umbrella,
                family_scale=bool(heatmap and heat_scope == "family"),
                heatmap_node=node_metric if heatmap else None,
                heatmap_edge=edge_metric if heatmap else None,
                heatmap_global=bool(heatmap and heat_scope == "global"),
                validate=False,
                **_APP_BPMN_OPTIONS,
            )
        return zip_path.read_bytes()


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _render_svg_cached(jucm_bytes: bytes, style: str,
                       heatmap: bool = False,
                       node_metric: Optional[str] = None,
                       edge_metric: Optional[str] = None,
                       heatmap_global: bool = False,
                       currency: str = "",
                       heat_palette: str = "standard",
                       highlight_pairs: Tuple = (),
                       highlight_title: str = "") -> str:
    """The model as one inline SVG string (cached per ``jucm`` + notation
    + heat-map settings + currency label + highlight).

    SVG zooms and pans crisply where a raster does not, and its text is
    selectable. Decomposed models stack their maps and hyperlink each
    stub to its sub-map — see :func:`pm4py_ucm.visualization.ucm.svg`.

    ``heatmap`` colours/thickens activities and edges by the first overlay
    metric, per diagram (``node_metric`` / ``edge_metric`` name the driving
    metrics — the overlay's ``perf_<metric>`` metadata must be present).

    ``highlight_pairs`` (``((activity, activity), count)`` items, #350)
    shows where one hand-over runs, the rest dimmed; it turns the heat-map
    off (see :func:`pm4py_ucm.visualization.ucm.svg.model_to_svg`).
    """
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        jucm_path.write_bytes(jucm_bytes)
        ucm = pm4py_ucm.read_ucm(str(jucm_path))
        return _svgmod.model_to_svg(
            ucm, style, heatmap=heatmap,
            node_metric=node_metric, edge_metric=edge_metric,
            heatmap_global=heatmap_global, currency=currency,
            heat_palette=heat_palette,
            highlight_pairs=dict(highlight_pairs) or None,
            highlight_title=highlight_title)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _pairs_on_model(jucm_bytes: bytes, pairs: Tuple) -> Dict[str, Any]:
    """Where the activity pairs ``pairs`` (``((activity, activity),
    count)`` items) run on the model (#350), for the Model view's chip:
    the hand-offs placed and their edges, the hand-offs the picture
    cannot show, the names of the maps they are on."""
    from pm4py_ucm.algo.performance import pairs_on_model
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        jucm_path.write_bytes(jucm_bytes)
        ucm = pm4py_ucm.read_ucm(str(jucm_path))
    where = pairs_on_model(ucm, dict(pairs))
    return {"count": where.count, "edges": len(where.placed),
            "unplaced": sum(where.unplaced.values()),
            "maps": [ucm.maps[i].name or f"Map{i}" for i in where.maps],
            "n_maps": len(ucm.maps)}


def _render_png(ucm, style: str, out_path: str,
                heatmap_node=None, heatmap_edge=None,
                heatmap_global=False) -> str:
    params = {"style": style,
              "heatmap_node": heatmap_node, "heatmap_edge": heatmap_edge,
              "heatmap_global": heatmap_global}
    if len(ucm.maps) <= 1:
        gviz = _visualizer.apply(ucm, parameters=params)
        return _visualizer.save(gviz, out_path)
    from pm4py_ucm.visualization.ucm.variants import classic as _classic
    panels: List[Tuple[str, str]] = []
    tmpdir = tempfile.mkdtemp(prefix="pm4py_ucm_v2_")
    for idx, ucm_map in enumerate(ucm.maps):
        per = dict(params)
        per["map_index"] = idx
        per["format"] = "png"
        gviz = _classic.apply(ucm, parameters=per)
        gviz.format = "png"
        base = os.path.join(tmpdir, f"map_{idx:03d}")
        rendered = _dotmod.render(gviz, filename=base, cleanup=True)
        panels.append((ucm_map.name or f"Map{idx}", rendered))
    return _stacked._composite(panels, out_path)


def _family_prune_summary(family, prune_spec: Tuple) -> Dict[str, Any]:
    """:func:`_prune_summary` over a family's cells (a split model's
    values): each cell was pruned from its own cases."""
    results = [c.prune for c in family.cells if c.prune is not None]
    total = sum(c.n_cases + c.pruned_cases for c in family.cells)
    return _prune_summary(prune_spec, results, total, family.pruned_cases,
                          cells=len(family.cells))


# Imports from sibling modules that import this one back: placed after
# every definition so either module can be imported first (#196).
from ucm_app.logdata import (
    _apply_log_filters,
    _filtered_log_df,
    _load_log_df,
    _screen_log,
)
from ucm_app.logio import (
    _arg_fingerprint,
    _csv_sheet,
    _csv_start_col,
    _plain_xes_bytes,
    _read_table_bytes,
)
from ucm_app.tables import (
    _TABLE_LABELS,
    _format_csv_df,
)
