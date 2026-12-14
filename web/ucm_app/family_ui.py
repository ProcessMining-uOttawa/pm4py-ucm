"""The Family view (#199; out of the app script with #313): one model per
value of one or two case attributes, the cells side by side, two of them
compared, and the report.

The app script calls :func:`view` with an :class:`Inputs`: what it holds
of the log and the settings when the view is drawn. The view reads
nothing else of the script, so this module imports without the app. The
family's mining, its renderings and their cached helpers came with it;
the script still uses two of them (the attributes a log can be split on,
for Next steps, and the family's report, for the dashboards).
Nothing is kept in a module variable.
"""
from __future__ import annotations

import base64
import io
import tempfile
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional, Tuple

import pandas as pd
import streamlit as st

import pm4py_ucm
from PIL import Image as _PILImage
from pm4py_ucm.visualization.ucm import svg as _svgmod

from ucm_app import compare as _compare
from ucm_app import filterwin_ui as _filterui
from ucm_app.constants import _DISPLAY_WIDTH_PX, _NONE_OPT
from ucm_app.hosting import _CACHE_TTL
from ucm_app.inputs import OpenLog
from ucm_app.logdata import _filtered_log_df
from ucm_app.logio import _arg_fingerprint, _safe_download_name
from ucm_app.mining import (
    _cost_params,
    _family_bpmn_zip,
    _family_prune_summary,
    _prune_arg,
    _prune_note,
    _wants_traversal,
    _without_cases,
)
from ucm_app.state import _rv, _sticky, _sticky_save, _sticky_seed
from ucm_app.ui import (
    _AB_PICK_CSS,
    _ProgressUI,
    _embed_html,
    _fmt_cost_v,
    _fmt_duration_s,
    _heat_colour_words,
    _heat_palette_now,
    _svg_viewer,
)


class Inputs(NamedTuple):
    """What the Family view needs of the script: the open log with the
    filter in force (the record every view shares) and the settings a
    family is mined and drawn with."""
    log: OpenLog
    noise_threshold: float
    prune_spec: Tuple
    replay_ok: bool    # the Model view's replay ran
    resource_attribute: str    # the performer attribute
    effective_min_support: Any
    decomposition_spec: Any
    cost_columns: Tuple[str, ...]    # as priced
    currency: str
    clock_calendar_json: str
    notation: str    # as the toolbar names it
    style: str    # the notation drawn
    overlay_nodes: Tuple
    overlay_edges: Tuple
    overlay_heatmap: Any    # the heat-map switch
    overlay_heat_scope: str
    #: The heat-map a family's models are drawn with, read at each drawing.
    view_heat_args: Callable[[], Mapping[str, Any]]


@st.cache_data(show_spinner="Detecting case attributes...", ttl=_CACHE_TTL)
def _detect_family_attributes(
    log_bytes: bytes, log_kind: str, csv_columns, filter_spec: Tuple,
    _file_hash: str,
) -> List[Dict[str, Any]]:
    """Case-constant attributes usable as partition axes, with the
    context a user needs to pick one (type, cardinality, missing %).
    Detected on the filtered log, so the axes match what the family mines."""
    from pm4py_ucm.algo.discovery.families import detect_case_attributes

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    specs, per_case_raw = detect_case_attributes(df)
    rows: List[Dict[str, Any]] = []
    for spec in specs.values():
        series = per_case_raw[spec.source_name]
        rows.append({
            "attribute": spec.source_name,
            "type": spec.type,
            "distinct": int(series.nunique(dropna=True)),
            "missing_pct": round(float(series.isna().mean()) * 100, 1),
        })
    rows.sort(key=lambda r: r["attribute"])
    return rows


@st.cache_data(show_spinner="Ranking attributes by discriminative power...", ttl=_CACHE_TTL)
def _partition_advisor(
    log_bytes: bytes, log_kind: str, csv_columns, filter_spec: Tuple,
    _file_hash: str,
) -> List[Dict[str, Any]]:
    """Rank case attributes by discriminative power (deterministic — no LLM;
    see docs/ai_insights.md §4.1b), best first, as flat rows for a table.
    Computed on the filtered log so the advice matches what the family mines."""
    from pm4py_ucm.algo.discovery.families import rank_partition_attributes

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    return [s.to_row() for s in rank_partition_attributes(df)]


@st.cache_data(show_spinner="Computing partition coverage...", ttl=_CACHE_TTL)
def _family_preview(
    log_bytes: bytes, log_kind: str, csv_columns,
    attrs: Tuple[str, ...], min_cases: int, max_values: int, bins: int,
    include_values,  # None or tuple of (attr, (label, ...)) pairs
    filter_spec: Tuple,
    _file_hash: str,
) -> Dict[str, Any]:
    """Partition only (no mining) — the coverage heatmap shown before
    the user commits to mining N models. Also returns the value axes
    so the UI can offer per-attribute value filters. Partitions the
    filtered log, so the coverage matches what the family mines."""
    from pm4py_ucm.algo.discovery.families import partition_log

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    part = partition_log(
        df, list(attrs),
        min_cases=min_cases,
        max_values_per_attribute=max_values,
        bins=bins,
        include_values=(
            {k: list(v) for k, v in include_values}
            if include_values else None
        ),
    )
    counts = part.grid_counts()
    row_labels = [v.label for v in part.attributes[0].values]
    if len(part.attributes) == 2:
        col_labels = [v.label for v in part.attributes[1].values]
        data = {
            col: [counts.get((r, col), 0) for r in row_labels]
            for col in col_labels
        }
        pivot = pd.DataFrame(
            data, index=pd.Index(
                row_labels, name=part.attributes[0].display_name,
            ),
        )
    else:
        pivot = pd.DataFrame(
            {"cases": [counts.get((r,), 0) for r in row_labels]},
            index=pd.Index(
                row_labels, name=part.attributes[0].display_name,
            ),
        )
    return {
        "pivot": pivot,
        "n_cells": len(part.cells),
        "n_skipped": len(part.skipped_cells),
        "total_cases": part.total_cases,
        "covered_cases": part.covered_cases,
        "dropped_cases": part.dropped_cases,
        "axes": {
            a.display_name: [v.label for v in a.values]
            for a in part.attributes
        },
    }


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _mine_family(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    attrs: Tuple[str, ...],
    min_cases: int,
    max_values: int,
    bins: int,
    include_values,  # None or tuple of (attr, (label, ...)) pairs
    noise_threshold: float,
    decomposition_spec,
    resource_attribute: str,
    min_support: float,
    overlay_nodes: Tuple[str, ...],
    overlay_edges: Tuple[str, ...],
    _file_hash: str,
    filter_spec: Tuple = (),
    compute_traversal: bool = True,
    _status=None,
    _progress=None,
    prune_spec: Tuple = (),
    cost_columns: Tuple = (),
    calendar_json: str = "",
) -> Dict[str, Any]:
    """Mine the family and its comparative statistics.

    Only what the Family view *shows* is built here: the per-cell models
    (for the grid), the cells summary, and the statistics (for the Compare
    tab and the report — computed now because they need the full log, which
    is dropped afterwards to keep the cache small). The download-only
    assemblies — per-cell zip, combined .jucm, umbrella .jucm — are NOT
    built here; they are produced on demand by :func:`_family_zip_bytes`,
    :func:`_family_combined_jucm` and :func:`_family_umbrella` when the user
    asks for downloads, so mining a family just to browse the grid no longer
    pays for artifacts it may never use.

    The mined family object is returned too so the grid PNG and the
    assemblies can be (re-)rendered per notation WITHOUT re-mining —
    rendering style must never be part of this function's cache key
    (see :func:`_render_family_grid`). The umbrella's ``dedup`` is likewise
    NOT a parameter here: it only shapes the umbrella `.jucm`
    (:func:`_family_umbrella` keys on it), so toggling it neither re-mines
    nor invalidates this result.
    """
    def _phase(label: str) -> None:
        if _status is not None:
            _status.update(label=label)

    _phase("Loading event log...")
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)

    params: Dict[str, Any] = {}
    res_attrs = [a.strip() for a in resource_attribute.replace(",", " ").split()
                 if a.strip()]
    if not res_attrs:
        params["resource_attribute"] = False
    elif len(res_attrs) == 1:
        params["resource_attribute"] = res_attrs[0]
    else:
        params["resource_attribute"] = res_attrs
    if res_attrs:
        params["resource_parameters"] = {"min_support": float(min_support)}

    decomp_arg: Any = (
        "off" if decomposition_spec == "off" else dict(decomposition_spec)
    )

    _phase(f"Mining one model per cell ({' × '.join(attrs)})...")
    family = pm4py_ucm.discover_ucm_family(
        df, list(attrs),
        decomposition=decomp_arg,
        noise_threshold=float(noise_threshold),
        min_cases=int(min_cases),
        max_values_per_attribute=int(max_values),
        bins=int(bins),
        include_values=(
            {k: list(v) for k, v in include_values}
            if include_values else None
        ),
        parameters=params,
        progress_callback=_progress,
        prune=_prune_arg(prune_spec),
    )

    if overlay_nodes or overlay_edges:
        # Per-cell overlays from each cell's own sub-log — visible in
        # the grid rendering and the per-cell .jucm files. (The
        # combined/umbrella assemblies re-convert the trees and are
        # not annotated.)
        _phase("Computing performance overlays...")
        # Honour the same replay decision the Model view took. The parse
        # *table* cannot be shared — each cell mines its own tree from its
        # own sub-log, and a parse is specific to (tree, sequence) — but the
        # user's answer to "is a replay worth it on this log" applies to
        # every cell, and a family replays once per cell, so ignoring it
        # here would be the more expensive place to get it wrong.
        _cell_traversal = (compute_traversal
                           and _wants_traversal(overlay_nodes, overlay_edges))
        fam_cases = family.log_df["case:concept:name"].astype(str)
        for cell in family.cells:
            cell_df = family.log_df[
                fam_cases.isin(set(cell.case_ids))
            ]
            # Each cell has its OWN mined tree, so its traversal counts
            # come from replaying that cell's sub-log on that cell's
            # model — the same reason the other metrics are per-cell.
            cell_traversal = (
                pm4py_ucm.compute_traversal_stats(
                    cell.tree, cell_df,
                    # As the library's own assemblies do: reuse the
                    # pruning pass's alignments, and scale the budget to
                    # the cell.
                    repair_hints=(getattr(cell.prune, "repair_hints", None)
                                  or None),
                    max_repair_seconds="auto",
                    max_repair_seconds_per_sequence="auto")
                if _cell_traversal and cell.tree is not None else None
            )
            pm4py_ucm.annotate_performance(
                cell.ucm, cell_df,
                node_metrics=list(overlay_nodes),
                edge_metrics=list(overlay_edges),
                traversal=cell_traversal, tree=cell.tree,
                parameters={**_cost_params(cost_columns, calendar_json),
                            "resource_attribute": resource_attribute or False},
            )

    summary_rows = family.summary_rows()
    summary_df = pd.DataFrame(summary_rows[1:], columns=summary_rows[0])

    # Comparative statistics for the Compare tab and the HTML report —
    # MUST be computed here, while family.log_df still exists (the
    # FamilyStats object itself carries no DataFrames and stays small).
    _phase("Computing family statistics...")
    family_stats = pm4py_ucm.compute_family_stats(
        family, progress_callback=_progress,
        parameters=_cost_params(cost_columns, calendar_json),
    )

    # The statistics above were the last consumer of the full log for the
    # *display* path — drop it before this result is pickled into the cache
    # so the cached family stays small (grid rendering only needs the
    # cells). The download-only assemblies re-attach the log on demand from
    # the separately-cached ``_load_log_df`` (see :func:`_family_umbrella`).
    family.log_df = None

    return {
        "family": family,
        "stats": family_stats,
        "prune": (_family_prune_summary(family, prune_spec)
                  if prune_spec else None),
        "summary_df": summary_df,
        "n_cells": len(family.cells),
        "n_skipped": len(family.skipped_cells),
        "total_cases": family.total_cases,
        "covered_cases": family.covered_cases,
    }


def _attach_family_log(family, log_df) -> None:
    """Re-attach the event log to a cached family for an assembly, minus
    the cases its pruning dropped (they are in no cell any more)."""
    family.log_df = _without_cases(log_df, family.pruned_case_ids)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _family_zip_bytes(mine_fingerprint: str, _family) -> bytes:
    """Per-cell models as a ``.zip`` — download-only, built on request.

    Needs only the mined cells (no event log), so it works straight off the
    cached family. Cached on ``mine_fingerprint`` alone; ``_family`` is the
    unhashable payload (same convention as :func:`_render_family_grid`)."""
    with tempfile.TemporaryDirectory() as td:
        zip_path = Path(td) / "family.zip"
        pm4py_ucm.write_ucm_family(_family, str(zip_path))
        return zip_path.read_bytes()


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _family_combined_jucm(
    mine_fingerprint: str, _family, _log_df,
    _overlay_nodes, _overlay_edges,
) -> bytes:
    """Combined multi-map ``.jucm`` — download-only, built on request.

    The assembly binds performers, so it needs the event log; that was
    dropped after mining to keep the cache small, so it is re-attached here
    from the separately-cached ``_load_log_df`` and detached again, leaving
    the shared family object as it was found."""
    from pm4py_ucm.objects.ucm.exporter.variants.jucm import (
        serialize_to_string,
    )
    _attach_family_log(_family, _log_df)
    try:
        combined = pm4py_ucm.assemble_ucm_family(
            _family, mode="combined",
            node_metrics=list(_overlay_nodes),
            edge_metrics=list(_overlay_edges),
        )
    finally:
        _family.log_df = None
    return serialize_to_string(combined).encode("utf-8")


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _family_umbrella(
    mine_fingerprint: str, _family, _log_df, dedup: bool,
    _overlay_nodes, _overlay_edges,
) -> Tuple[bytes, int, int]:
    """Umbrella (dynamic-stub) ``.jucm`` plus its variation-point / plug-in
    counts — download-only, built on request.

    Like :func:`_family_combined_jucm`, the assembly binds performers, so
    the log is re-attached from ``_load_log_df`` and detached again. Returns
    ``(jucm_bytes, n_variation_points, n_plugins)`` — the counts describe the
    umbrella and are shown alongside its download. ``dedup`` shapes the merge
    and is part of the cache key (``mine_fingerprint`` already encodes it, but
    it is passed explicitly so this stays correct even if that changes)."""
    from pm4py_ucm.objects.ucm.exporter.variants.jucm import (
        serialize_to_string,
    )
    _attach_family_log(_family, _log_df)
    try:
        umbrella = pm4py_ucm.assemble_ucm_family(
            _family, mode="umbrella", dedup=bool(dedup),
            node_metrics=list(_overlay_nodes),
            edge_metrics=list(_overlay_edges),
        )
    finally:
        _family.log_df = None
    dynamic_stubs = [
        n for n in umbrella.maps[0].nodes
        if isinstance(n, pm4py_ucm.UCM.Stub) and n.dynamic
    ]
    n_variation_points = len(dynamic_stubs)
    n_plugins = sum(len(s.bindings) for s in dynamic_stubs)
    return (serialize_to_string(umbrella).encode("utf-8"),
            n_variation_points, n_plugins)


#: Widest inline preview embedded in the page. The full-resolution
#: grid (which can be tens of thousands of pixels wide at export
#: quality) goes to the download button only — base64-embedding it
#: would make the browser tab unusable.
_GRID_PREVIEW_MAX_W = 2200


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _render_family_grid(
    mine_fingerprint: str,
    style: str,
    _family,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
) -> Tuple[Optional[bytes], Optional[bytes], Optional[str]]:
    """Render the family grid PNG for one notation.

    Cached on ``(mine_fingerprint, style, heat-map settings)`` — ``_family``
    (the already-mined models) is deliberately excluded from the key via
    the underscore prefix. Switching UCM ↔ BPMN therefore re-renders
    but never re-mines. Returns ``(full_png, preview_png, None)`` or
    ``(None, None, error_text)``; the preview is capped at
    :data:`_GRID_PREVIEW_MAX_W` px wide (may be the same bytes as the
    full render when already narrow). The heat-map arguments colour/thicken
    each cell by the chosen metric at the chosen scale (see
    :func:`_heat_classic_kwargs`)."""
    try:
        with tempfile.TemporaryDirectory() as td:
            png_path = Path(td) / "grid.png"
            pm4py_ucm.save_vis_ucm_family(
                _family, str(png_path), style=style,
                parameters=_heat_classic_kwargs(
                    _family, heatmap, node_metric, edge_metric, heat_scope),
            )
            full = png_path.read_bytes()
            with _PILImage.open(io.BytesIO(full)) as im:
                if im.width > _GRID_PREVIEW_MAX_W:
                    f = _GRID_PREVIEW_MAX_W / im.width
                    preview_im = im.convert("RGB").resize(
                        (_GRID_PREVIEW_MAX_W, max(1, int(im.height * f))),
                        _PILImage.LANCZOS,
                    )
                    buf = io.BytesIO()
                    preview_im.save(buf, format="PNG")
                    preview = buf.getvalue()
                else:
                    preview = full
            return full, preview, None
    except Exception as exc:  # pragma: no cover - depends on env
        return None, None, f"{type(exc).__name__}: {exc}"


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _build_family_report(
    mine_fingerprint: str,
    style: str,
    _family,
    _stats,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
    currency: str = "",
) -> Tuple[Optional[bytes], Optional[str]]:
    """Build the self-contained interactive HTML report (embedded
    per-cell images in the given notation). Cached on
    ``(mine_fingerprint, style, heat-map settings, currency)`` — same convention as
    :func:`_render_family_grid`: switching notation re-renders images
    but never re-mines. The embedded model images carry the heat-map when it
    is on, so the report matches the on-screen views. Returns
    ``(html_bytes, None)`` or ``(None, error_text)``."""
    from pm4py_ucm.algo.discovery.families.report import family_report_html
    try:
        try:
            html = family_report_html(
                _family, stats=_stats, style=style,
                heat=_heat_svg_kwargs(
                    _family, heatmap, node_metric, edge_metric, heat_scope),
                currency=currency,
            )
        except TypeError as _te:
            # An older pm4py_ucm.report without the `heat` kwarg — most often a
            # stale imported-module cache when the library was upgraded in place
            # while the Streamlit process kept running (a full restart / Cloud
            # reboot picks up the new report.py, adding the heat-map to the
            # report images). Degrade to a heat-less report rather than failing
            # the whole download.
            if "heat" not in str(_te):
                raise
            html = family_report_html(_family, stats=_stats, style=style,
                                      currency=currency)
        return html.encode("utf-8"), None
    except Exception as exc:  # pragma: no cover - depends on env
        return None, f"{type(exc).__name__}: {exc}"


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _render_family_cell(
    mine_fingerprint: str,
    style: str,
    cell_index: int,
    _family,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
) -> Optional[bytes]:
    """One cell's model as a PNG for the Compare tab (cached per
    (mining run, notation, cell, heat-map settings); ``None`` when rendering
    is unavailable). The heat-map arguments match the on-screen SVG so the
    PNG download / fallback agrees with it."""
    from pm4py_ucm.visualization.ucm.family_grid import _render_cell_png
    try:
        with tempfile.TemporaryDirectory() as td:
            params = {"style": style, "dpi": 192}
            params.update(_heat_classic_kwargs(
                _family, heatmap, node_metric, edge_metric, heat_scope))
            path = _render_cell_png(
                _family.cells[cell_index].ucm, td, cell_index, params,
            )
            return Path(path).read_bytes()
    except Exception:  # pragma: no cover - depends on env
        return None


def _family_heat_spans(family, heatmap, node_metric, edge_metric, heat_scope):
    """Resolve a family render's heat-map scale → ``(node_span, edge_span,
    heatmap_global)``.

    ``"family"`` computes one shared min/max over **every** cell (via
    :func:`classic.heat_span`), so a colour means the same thing in every
    member and they are visually comparable; ``"global"`` gives each cell its
    own whole-model scale; ``"local"`` (or heat-map off) leaves both spans
    ``None`` for the default per-map scale."""
    if not heatmap:
        return None, None, False
    if heat_scope == "family":
        from pm4py_ucm.visualization.ucm.variants import classic as _classic
        ns, es = _classic.heat_span(
            [c.ucm for c in getattr(family, "cells", [])],
            node_metric, edge_metric)
        return ns, es, False
    if heat_scope == "global":
        return None, None, True
    return None, None, False


def _heat_classic_kwargs(family, heatmap, node_metric, edge_metric, heat_scope):
    """``classic.apply``-style heat parameters (``heatmap_node`` / ``_edge`` /
    ``_global`` + a family-wide ``node_span`` / ``edge_span``) for the PNG grid
    and Compare-cell PNG paths, which render through ``classic.apply`` via a
    ``parameters`` dict. Empty when the heat-map is off."""
    if not heatmap:
        return {}
    ns, es, hglobal = _family_heat_spans(
        family, heatmap, node_metric, edge_metric, heat_scope)
    hn = (node_metric, node_metric.endswith("_time")) if node_metric else None
    he = (edge_metric, edge_metric.endswith("_time")) if edge_metric else None
    return {"heatmap_node": hn, "heatmap_edge": he, "heatmap_global": hglobal,
            "node_span": ns, "edge_span": es}


def _heat_svg_kwargs(family, heatmap, node_metric, edge_metric, heat_scope):
    """``model_to_svg``-style heat kwargs for the report's per-cell images."""
    if not heatmap:
        return {}
    ns, es, hglobal = _family_heat_spans(
        family, heatmap, node_metric, edge_metric, heat_scope)
    return {"heatmap": True, "node_metric": node_metric,
            "edge_metric": edge_metric, "heatmap_global": hglobal,
            "node_span": ns, "edge_span": es}


def _heat_note(node_metric, edge_metric, scope):
    """A short caption describing the active heat-map (empty when it drives
    nothing). Shared by the Family and Compare views."""
    if not (node_metric or edge_metric):
        return ""
    bits = []
    if node_metric:
        bits.append(f"activities by **{node_metric}**")
    if edge_metric:
        bits.append(f"edges by **{edge_metric}**")
    scale = {"global": "whole-model scale", "family": "family-wide scale",
             "local": "per-map scale"}.get(scope, "per-map scale")
    return (" Heat-map on: " + " and ".join(bits) + f" ({scale}; "
            + _heat_colour_words(node_metric, edge_metric)
            + ", darker/thicker = higher).")


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _render_family_cell_svg(
    mine_fingerprint: str,
    style: str,
    cell_index: int,
    _family,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
    currency: str = "",
    heat_palette: str = "standard",
) -> Optional[str]:
    """One cell's model as a navigable inline SVG for the Compare tab.

    Cached on ``(mining run, notation, cell, heat-map settings)`` — ``_family``
    excluded from the key (underscore), same convention as
    :func:`_render_family_cell`. A decomposed cell keeps its stub links
    inside itself. The heat-map arguments colour/thicken by the chosen metric;
    ``heat_scope`` picks the scale (``"family"`` shares one range across all
    cells so the two compared members are comparable). ``None`` when rendering
    is unavailable."""
    try:
        node_span, edge_span, hglobal = _family_heat_spans(
            _family, heatmap, node_metric, edge_metric, heat_scope)
        return _svgmod.model_to_svg(
            _family.cells[cell_index].ucm, style,
            heatmap=heatmap, node_metric=node_metric, edge_metric=edge_metric,
            heatmap_global=hglobal, node_span=node_span, edge_span=edge_span,
            currency=currency, heat_palette=heat_palette)
    except Exception:  # pragma: no cover - depends on env
        return None


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _render_family_grid_svg(
    mine_fingerprint: str,
    style: str,
    _family,
    heatmap: bool = False,
    node_metric: Optional[str] = None,
    edge_metric: Optional[str] = None,
    heat_scope: str = "local",
    _progress=None,
    heat_palette: str = "standard",
) -> Tuple[Optional[str], Optional[str]]:
    """The whole family as one navigable 2-D vector SVG — the same matrix
    the PNG grid composites (rows × columns, headers, captions), but as
    vectors: it zooms, pans and downloads crisply and its text stays
    selectable.

    Each member is rendered with a per-cell id prefix, so a decomposed
    member's stub links only ever resolve within that member — no
    cross-family jumps. Cached on ``(mine_fingerprint, style)`` like
    :func:`_render_family_grid`. Returns ``(svg_str, None)`` or
    ``(None, error_text)``."""
    try:
        from pm4py_ucm.visualization.ucm.family_grid import render_svg
        if not getattr(_family, "cells", None):
            return None, "no cells to render"
        node_span, edge_span, hglobal = _family_heat_spans(
            _family, heatmap, node_metric, edge_metric, heat_scope)
        return render_svg(
            _family, style, heatmap=heatmap, node_metric=node_metric,
            edge_metric=edge_metric, heatmap_global=hglobal,
            node_span=node_span, edge_span=edge_span,
            progress_callback=_progress, heat_palette=heat_palette), None
    except Exception as exc:  # pragma: no cover - depends on env
        return None, f"{type(exc).__name__}: {exc}"


def _heat_styler(df, formats=None):
    """Column-wise sequential heatmap for ``st.dataframe`` without a
    matplotlib dependency (same blue ramp as the HTML report). Falls
    back to the plain frame when pandas Styler is unavailable.

    Every colored cell sets an explicit text color chosen by the
    background's relative luminance — the app may run in Streamlit's
    dark theme, where the default (white) text is unreadable on the
    light end of the ramp."""
    lo_rgb, hi_rgb = (247, 251, 255), (33, 102, 172)

    def color_column(col):
        vals = pd.to_numeric(col, errors="coerce")
        lo, hi = vals.min(), vals.max()
        out = []
        for v in vals:
            if pd.isna(v) or pd.isna(lo) or pd.isna(hi) or hi <= lo:
                out.append("")
                continue
            t = (v - lo) / (hi - lo)
            rgb = tuple(
                round(a + (b - a) * t) for a, b in zip(lo_rgb, hi_rgb)
            )
            lum = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2])
            fg = "white" if lum < 140 else "#1a2733"
            out.append(f"background-color: rgb{rgb}; color: {fg};")
        return out

    try:
        styler = df.style.apply(color_column, axis=0)
        if formats:
            styler = styler.format(formats, na_rep="—")
        return styler
    except Exception:  # pragma: no cover - Styler needs jinja2
        return df


def _open_image_in_tab_button(png_b64: str, label: str = "Open image "
                              "in new tab ⧉", height: int = 46) -> None:
    """A button-styled link that opens an embedded PNG in its own
    browser tab at full resolution — much easier to zoom and pan
    complex models than the inline preview. A ``data:`` URI cannot be
    a top-level tab, so the embedded JS converts the base64 to a Blob
    URL **at render time** and sets it as a plain anchor ``href``
    with ``target="_blank"`` — ordinary link navigation, so no popup
    blocker is involved (unlike ``window.open``). Runs inside the
    ``st.iframe`` sandbox, which allows popups escaping to a new tab.

    The component also installs — once per page, in the PARENT page's
    own JS realm so it survives component reloads — a delegated
    double-click listener: any ``<img data-opentab="1">`` on the page
    opens in a new tab the same way. The handler reads the image's
    *current* ``src`` at click time, so re-rendered models never open
    stale; a delegated document-level listener survives Streamlit
    re-rendering the ``st.markdown`` image element on every rerun."""
    _embed_html(
        f"""
<a id="ot" target="_blank" rel="noopener"
  style="font-family: 'Source Sans Pro', sans-serif; font-size: 0.9rem;
  display: block; box-sizing: border-box; text-align: center;
  text-decoration: none; padding: 0.45rem 0.9rem; border-radius: 0.5rem;
  border: 1px solid rgba(49, 51, 63, 0.2); background: white;
  color: rgb(49, 51, 63); cursor: pointer; width: 100%;"
  onmouseover="this.style.borderColor='#ff4b4b';this.style.color='#ff4b4b'"
  onmouseout="this.style.borderColor='rgba(49,51,63,.2)';this.style.color='rgb(49,51,63)'"
>{label}</a>
<script>
(() => {{
  const bin = atob("{png_b64}");
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  document.getElementById("ot").href =
    URL.createObjectURL(new Blob([bytes], {{type: "image/png"}}));

  // Double-click-to-open on marked images of the parent page. The
  // listener is injected as a <script> element so it runs in the
  // parent realm (functions from a reloaded component iframe can die
  // with it); the window flag keeps it single-instance.
  try {{
    const P = window.parent;
    if (P && P.document && !P.__pm4pyImgDblclick) {{
      P.__pm4pyImgDblclick = true;
      const s = P.document.createElement("script");
      s.textContent = "document.addEventListener('dblclick'," +
        "function(e){{var t=e.target;" +
        "if(!(t&&t.tagName==='IMG'&&t.getAttribute('data-opentab')==='1'))return;" +
        "var parts=t.src.split(',');if(parts.length<2)return;" +
        "var bin=atob(parts[1]);var b=new Uint8Array(bin.length);" +
        "for(var i=0;i<bin.length;i++)b[i]=bin.charCodeAt(i);" +
        "window.open(URL.createObjectURL(" +
        "new Blob([b],{{type:'image/png'}})),'_blank');}},true);";
      P.document.body.appendChild(s);
    }}
  }} catch (err) {{ /* cross-origin embedding: button still works */ }}
}})();
</script>""",
        height=height,
    )


#: The Family view's tabs (V7, #199), and the label of each by name: the
#: open tab is stored by label (what st.tabs reports).
_FAMILY_TABS = (":material/grid_view: Cells", ":material/balance: Compare",
                ":material/description: Report")


_FAMILY_TAB_BY_NAME = {t.split(": ", 1)[1]: t for t in _FAMILY_TABS}


_FAMILY_STALE_NOTE = (
    "The attributes above changed since the family was mined: mine it "
    "again in the **Cells** tab to compare and report on them.")


def _family_view(inputs: "Inputs") -> None:
    """The view, as the script drew it."""
    # What the script handed in, under the names the view's code uses.
    (log_bytes, log_kind, csv_columns, file_hash, log_name,
     filter_spec) = inputs.log
    log_name = log_name or "log"
    (_, noise_threshold, prune_spec, _replay_ok, resource_attribute,
     effective_min_support, decomposition_spec, cost_columns, currency,
     clock_calendar_json, notation, style, overlay_nodes, overlay_edges,
     overlay_heatmap, overlay_heat_scope, _view_heat_args) = inputs
    st.subheader("Model family by case attributes")
    st.caption(
        "One model per value (or pair of values) of 1–2 case-level "
        "attributes, compared side by side. **Cells** mines the family "
        "(the sidebar's decomposition applies to every cell), "
        "**Compare** puts two of its processes side by side, and "
        "**Report** holds the interactive report and the model files "
        "(one .jucm per cell, a combined .jucm, and an umbrella model "
        "whose **dynamic stub** selects the applicable plug-in)."
    )

    try:
        attr_rows = _detect_family_attributes(
            log_bytes, log_kind, csv_columns, filter_spec, file_hash,
        )
    except Exception as exc:
        st.error(
            f"Attribute detection failed: {type(exc).__name__}: {exc}"
        )
        with st.expander("Show technical details"):
            st.code(traceback.format_exc(), language="text")
        attr_rows = []

    if not attr_rows:
        st.info(
            "No case-constant attributes detected in this log — "
            "nothing to partition on. (Attributes must be constant "
            "within each case: patient-level fields like cancer type, "
            "age, or admission channel.)"
        )
    else:
        # Deterministic partition advisor (docs/ai_insights.md §4.1b): rank the
        # attributes by how much the process actually changes across their
        # values, so the picker below isn't a blind guess.
        try:
            _advice = _partition_advisor(
                log_bytes, log_kind, csv_columns, filter_spec, file_hash)
        except Exception:
            _advice = []
        # The attribute row (V7, #199): the two pickers and the advisor,
        # above the tabs, so all three tabs share one choice.
        pc1, pc2, pc_s = st.columns(3, vertical_alignment="bottom")
        with pc_s.popover("💡 Suggest attributes", width="stretch"):
            if not _advice:
                st.caption("No suggestion for this log.")
            else:
                st.caption(
                    "Ranked by discriminative power — control-flow divergence "
                    "(how much the trace variant depends on the attribute) plus "
                    "case-duration effect, discounting identifiers and "
                    "near-constant fields. A deterministic hint, not a rule.")
                st.dataframe(pd.DataFrame(_advice), width="stretch",
                             hide_index=True)
                if _advice[0]["score"] >= 0.1:
                    st.caption(
                        f"Top suggestion: **{_advice[0]['attribute']}** — "
                        f"{_advice[0]['note']}.")
                else:
                    st.caption(
                        "No attribute strongly discriminates the process in "
                        "this log — the scores are low, so partitioning may "
                        "just reproduce similar models. (The ranking is "
                        "relative.)")
            st.markdown("**Detected case attributes**")
            st.dataframe(
                pd.DataFrame(attr_rows), width="stretch",
                hide_index=True,
            )

        attr_names = [r["attribute"] for r in attr_rows]
        attr_type = {r["attribute"]: r["type"] for r in attr_rows}

        # These config widgets live in the main area, so their state must be
        # made sticky (see _sticky) or navigating away and back resets them.

        def _top_family_attribute():
            # The partition advisor's top suggestion (when it is a real one)
            # as the first attribute's default, so the first mine is the
            # advised one; its rows name attributes without the ``case:``
            # prefix the detected list keeps.
            if _advice and _advice[0]["score"] >= 0.1:
                top = _advice[0]["attribute"]
                for name in attr_names:
                    if name == top or name == f"case:{top}":
                        return name
            return attr_names[0]

        _sticky("family_attr1", _top_family_attribute, options=attr_names)
        attr1 = pc1.selectbox(
            "First attribute", options=attr_names, key="family_attr1",
        )
        _sticky_save("family_attr1")
        _attr2_opts = [_NONE_OPT] + [a for a in attr_names if a != attr1]
        _sticky("family_attr2", lambda: _NONE_OPT, options=_attr2_opts)
        attr2 = pc2.selectbox(
            "Second attribute",
            options=_attr2_opts,
            key="family_attr2",
        )
        _sticky_save("family_attr2")
        selected_attrs: Tuple[str, ...] = (
            (attr1,) if attr2 == _NONE_OPT else (attr1, attr2)
        )
        # Stash for the project gather (which runs on any view).
        st.session_state["cfg_family_attrs"] = list(selected_attrs)
        # Three tabs, rendered lazily: only the open one runs (the Compare
        # tab draws two models, the Report tab builds the report). The open
        # tab is a sticky main-area widget, like the pickers above.
        _ftab_labels = list(_FAMILY_TABS)
        _want_tab = st.session_state.pop("_view_tab::Family", None)
        if _want_tab in _FAMILY_TAB_BY_NAME:
            _sticky_seed("family_tab", _FAMILY_TAB_BY_NAME[_want_tab])
        _sticky("family_tab", lambda: _ftab_labels[0], options=_ftab_labels)
        _fam_tabs = st.tabs(_ftab_labels, key="family_tab", on_change="rerun")
        _sticky_save("family_tab")
        _mined_attrs = st.session_state.get("family_attrs_mined")
        _family_stale = (st.session_state.get("family_result") is not None
                         and _mined_attrs is not None
                         and tuple(_mined_attrs) != tuple(selected_attrs))
        if _fam_tabs[0].open:
            with _fam_tabs[0]:
                pc3, pc4, pc5 = st.columns(3)
                _sticky("cfg_family_min_cases",
                        lambda: int(_rv("cfg_family_min_cases", 10)))
                family_min_cases = pc3.number_input(
                    "Min cases per cell", min_value=1, max_value=100_000,
                    step=1, key="cfg_family_min_cases",
                    help=(
                        "Combinations with fewer cases are skipped (shown "
                        "grayed in the grid). Models mined from a handful of "
                        "traces overfit badly."
                    ),
                )
                _sticky_save("cfg_family_min_cases")
                _sticky("cfg_family_max_values",
                        lambda: int(_rv("cfg_family_max_values", 8)))
                family_max_values = pc4.number_input(
                    "Max values per attribute", min_value=2, max_value=20,
                    step=1, key="cfg_family_max_values",
                    help=(
                        "Cardinality cap per axis; the least frequent values "
                        "merge into an 'Other' bucket."
                    ),
                )
                _sticky_save("cfg_family_max_values")
                _any_numeric = any(
                    attr_type.get(a) == "integer" for a in selected_attrs
                )
                _sticky("cfg_family_bins", lambda: int(_rv("cfg_family_bins", 4)))
                family_bins = pc5.number_input(
                    "Bins (numeric attributes)", min_value=2, max_value=10,
                    step=1, disabled=not _any_numeric,
                    key="cfg_family_bins",
                    help=(
                        "Numeric attributes (e.g. age) are partitioned into "
                        "this many quantile ranges. A column with at most this "
                        "many distinct whole-number values (e.g. priority levels "
                        "1-5) gets one bin per value instead of ranges."
                    ),
                )
                _sticky_save("cfg_family_bins")

                # Coverage heatmap BEFORE mining — see the cell sizes before
                # committing to mining N models. A first (unfiltered) pass
                # supplies the value axes for the per-attribute value filters;
                # the displayed preview then honours the filters.
                preview = None
                family_include_values = None
                try:
                    base_preview = _family_preview(
                        log_bytes, log_kind, csv_columns,
                        selected_attrs, int(family_min_cases),
                        int(family_max_values), int(family_bins),
                        None, filter_spec, file_hash,
                    )
                    filter_cols = st.columns(len(selected_attrs))
                    selections: Dict[str, Tuple[str, ...]] = {}
                    for i, attr in enumerate(selected_attrs):
                        display = (attr[len("case:"):]
                                   if attr.startswith("case:") else attr)
                        options = base_preview["axes"].get(display, [])
                        _vkey = f"family_values_{attr}"
                        _sticky(_vkey, lambda o=options: list(_rv(_vkey, o)),
                                options=options)
                        picked = filter_cols[i].multiselect(
                            f"Values of {display}",
                            options=options,
                            key=_vkey,
                            help=(
                                "Deselect values to exclude them from the "
                                "family — their cases are dropped entirely."
                            ),
                        )
                        _sticky_save(_vkey)
                        if picked and len(picked) < len(options):
                            selections[attr] = tuple(picked)
                    family_include_values = (
                        tuple(sorted(selections.items())) if selections else None
                    )
                    st.session_state["cfg_family_include_values"] = (
                        family_include_values)
                    preview = (
                        base_preview if family_include_values is None
                        else _family_preview(
                            log_bytes, log_kind, csv_columns,
                            selected_attrs, int(family_min_cases),
                            int(family_max_values), int(family_bins),
                            family_include_values, filter_spec, file_hash,
                        )
                    )
                except Exception as exc:
                    st.error(
                        f"Partitioning failed: {type(exc).__name__}: {exc}"
                    )
                    with st.expander("Show technical details"):
                        st.code(traceback.format_exc(), language="text")

                if preview is not None:
                    st.markdown("**Case coverage per combination** "
                                "(mined cells need ≥ min cases)")
                    st.dataframe(preview["pivot"], width="stretch")
                    pm1, pm2, pm3, pm4 = st.columns(4)
                    pm1.metric("Cells to mine", preview["n_cells"])
                    pm2.metric("Skipped (small)", preview["n_skipped"])
                    cov = (
                        preview["covered_cases"] / preview["total_cases"] * 100
                        if preview["total_cases"] else 0.0
                    )
                    pm3.metric("Case coverage", f"{cov:.1f}%")
                    pm4.metric("Dropped cases", preview["dropped_cases"])
                    if prune_spec:
                        st.caption(
                            ":material/content_cut: These numbers are the "
                            "partition's, before mining. The sidebar's **Infrequent "
                            "paths** settings then prune each model from its own "
                            "cases"
                            + (", and the cases on the removed paths are dropped, "
                               "so the mined family covers fewer cases than shown "
                               "here; which ones is only known once each model is "
                               "mined." if prune_spec[2] else "."))

                    # The "merge identical plug-ins" option only shapes the umbrella
                    # .jucm download, so it lives down in the Prepare-downloads
                    # section (near the buttons it affects), not here before mining.
                    run_family = st.button(
                        "Mine model family", type="primary", key="run_family",
                        disabled=preview["n_cells"] == 0,
                    )
                    # A project resumed with family attributes auto-mines the family
                    # once, so opening this tab reproduces the family (and Compare)
                    # rather than showing only the coverage preview. Consumed once.
                    _family_auto = False
                    if (not run_family and preview["n_cells"] > 0
                            and st.session_state.pop("_family_auto_mine", False)):
                        run_family = True
                        _family_auto = True
                    if preview["n_cells"] == 0:
                        st.session_state.pop("_family_auto_mine", False)
                        st.warning(
                            "No combination reaches the minimum case count — "
                            "lower 'Min cases per cell' or pick different "
                            "attributes."
                        )

                    # NOTE: the notation style is deliberately NOT part of
                    # this fingerprint — it only affects grid rendering,
                    # which has its own cache (_render_family_grid). Toggling
                    # UCM ↔ BPMN must never invalidate the mined family.
                    # family_dedup is deliberately NOT in this fingerprint: it only
                    # shapes the umbrella `.jucm` (built on demand by
                    # _family_umbrella, which keys on it separately), not the mined
                    # family — so toggling it must neither re-mine nor invalidate the
                    # result (and re-mining is what raised the CacheReplayClosureError
                    # when it was in the key).
                    _family_fp = _arg_fingerprint(
                        file_hash, log_kind, csv_columns, selected_attrs,
                        int(family_min_cases), int(family_max_values),
                        int(family_bins), family_include_values,
                        noise_threshold, decomposition_spec,
                        resource_attribute, effective_min_support,
                        overlay_nodes, overlay_edges, filter_spec, prune_spec,
                        # Cached renderings depend on per-cell traversal.
                        cost_columns, clock_calendar_json, _replay_ok,
                    )
                    stashed_family_fp = st.session_state.get("family_fp")
                    family_params_changed = (
                        stashed_family_fp is not None
                        and stashed_family_fp != _family_fp
                    )
                    if family_params_changed and not run_family:
                        st.session_state.pop("family_fp", None)
                        st.session_state.pop("family_result", None)

                    if run_family:
                        try:
                            with st.status("Mining model family...",
                                           expanded=True) as status:
                                fam = _mine_family(
                                    log_bytes, log_kind, csv_columns,
                                    selected_attrs, int(family_min_cases),
                                    int(family_max_values), int(family_bins),
                                    family_include_values,
                                    noise_threshold, decomposition_spec,
                                    resource_attribute, effective_min_support,
                                    overlay_nodes, overlay_edges,
                                    file_hash, filter_spec,
                                    compute_traversal=_replay_ok,
                                    _status=status,
                                    _progress=_ProgressUI(status),
                                    prune_spec=prune_spec,
                                    cost_columns=cost_columns,
                                    calendar_json=clock_calendar_json,
                                )
                                status.update(label="Done.", state="complete")
                            st.session_state["family_fp"] = _family_fp
                            st.session_state["family_result"] = fam
                            st.session_state["family_attrs_mined"] = list(
                                selected_attrs)
                            if _family_auto:
                                st.caption("Re-mined automatically from the loaded "
                                           "project.")
                        except Exception as exc:
                            st.error(
                                f"Family mining failed: "
                                f"{type(exc).__name__}: {exc}"
                            )
                            with st.expander("Show technical details"):
                                st.code(traceback.format_exc(), language="text")
                            st.stop()

                    fam = st.session_state.get("family_result")
                    if fam is None:
                        if family_params_changed:
                            st.info(
                                "Settings changed since the last run — click "
                                "**Mine model family** to regenerate."
                            )
                        else:
                            st.info(
                                "Review the coverage above, then click "
                                "**Mine model family**."
                            )
                    else:
                        # Variation-point / plug-in counts come from the umbrella,
                        # which is now assembled only when the user prepares
                        # downloads — so they are shown there, next to the umbrella
                        # download, rather than in this always-on row.
                        fm1, fm2, fm3 = st.columns(3)
                        fm1.metric("Models mined", fam["n_cells"])
                        fm2.metric("Skipped cells", fam["n_skipped"])
                        fcov = (
                            fam["covered_cases"] / fam["total_cases"] * 100
                            if fam["total_cases"] else 0.0
                        )
                        fm3.metric("Case coverage", f"{fcov:.1f}%")
                        _prune_note(fam.get("prune"))

                        # SVG is the default grid view: one 2-D vector matrix,
                        # crisp at any zoom with selectable text, and cheap to
                        # build (per-cell graphviz SVG, no rasterising). The PNG is
                        # a download prepared on demand below. Cached per notation,
                        # independent of mining — switching UCM ↔ BPMN re-renders
                        # but never re-mines.
                        grid_png = None  # rendered lazily (fallback / on-demand)
                        # Each cell is its own graphviz run, so on a family with
                        # many members a mute spinner leaves the user guessing
                        # whether anything is happening. Count them instead.
                        _grid_status = st.status(
                            f"Rendering family grid ({notation})…", expanded=False)

                        def _grid_progress(done, total, label):
                            # LABEL ONLY. This callback fires inside a @st.cache_data
                            # function, so every element it touches is recorded for
                            # cache replay -- and a child element created on this
                            # status block (a progress bar was the original sin here)
                            # replays into a block that no longer exists, raising
                            # CacheReplayClosureError on the next cache hit. Mutating
                            # the status's own label replays safely. Same rule, and
                            # the same reason, as _ProgressUI.
                            total = max(total, 1)
                            pct = int(round(100 * min(done / total, 1.0)))
                            _grid_status.update(
                                label=f"Rendering family grid ({notation}) — "
                                      f"{done} of {total} cells ({pct}%)"
                                      + (f": {label}" if label else ""))

                        grid_svg, grid_svg_err = _render_family_grid_svg(
                            st.session_state["family_fp"], style, fam["family"],
                            _progress=_grid_progress, **_view_heat_args(),
                            heat_palette=_heat_palette_now(),
                        )
                        _grid_status.update(
                            label=f"Family grid rendered ({notation}).",
                            state="complete")
                        if grid_svg is not None:
                            _svg_viewer(grid_svg, height=640, key="familysvg",
                                        label="Family of process models, one "
                                              "per attribute value")
                            _fam_heat = (
                                _heat_note(
                                    overlay_nodes[0] if overlay_nodes else None,
                                    overlay_edges[0] if overlay_edges else None,
                                    overlay_heat_scope)
                                if overlay_heatmap else "")
                            st.caption(
                                "One panel per combination (rows × columns) — "
                                "captions show each cell's case count and share of "
                                "the log. Vector SVG: Ctrl + scroll to zoom, drag to pan; "
                                "for a decomposed member, click a stub to jump to "
                                "its sub-map. Download SVG or a raster PNG below."
                                + _fam_heat
                            )
                        else:
                            # SVG failed — fall back to the raster grid so the
                            # family stays visible, and say why.
                            with st.spinner(f"Rendering family grid ({notation})..."):
                                grid_png, grid_preview, grid_error = (
                                    _render_family_grid(
                                        st.session_state["family_fp"], style,
                                        fam["family"], **_view_heat_args(),
                                    )
                                )
                            if grid_preview is not None:
                                _fb64 = base64.b64encode(grid_preview).decode("ascii")
                                st.markdown(
                                    f'<img src="data:image/png;base64,{_fb64}" '
                                    f'width="{_DISPLAY_WIDTH_PX}" '
                                    f'style="max-width:100%; height:auto; '
                                    f'cursor: zoom-in;" data-opentab="1" '
                                    f'title="Double-click to open in a new browser tab" '
                                    f'alt="Model family grid" />',
                                    unsafe_allow_html=True,
                                )
                                st.caption(
                                    f"SVG render failed ({grid_svg_err}); showing "
                                    "the raster grid. Double-click to open it in a "
                                    "new browser tab."
                                )
                                _open_image_in_tab_button(
                                    _fb64, label="Open grid in new tab ⧉")
                            elif grid_error:
                                st.warning(f"Grid rendering unavailable: {grid_error}")

                        st.markdown("**Cells**")
                        st.dataframe(
                            fam["summary_df"], width="stretch",
                            hide_index=True,
                        )
                        st.caption(":material/arrow_forward: **Compare** puts two "
                                   "of these processes side by side; **Report** has "
                                   "the interactive report and the model files.")
        if _fam_tabs[1].open:
            with _fam_tabs[1]:
                _cmp_fam = st.session_state.get("family_result")
                if _cmp_fam is None or "stats" not in _cmp_fam:
                    st.info(
                        "Mine the family in the **Cells** tab first — this tab "
                        "ranks its combinations and compares any two of them side "
                        "by side (statistics, models, activities, and choices)."
                    )
                elif _family_stale:
                    st.info(_FAMILY_STALE_NOTE, icon=":material/sync_problem:")
                else:
                    _stats = _cmp_fam["stats"]
                    _prune_note(_cmp_fam.get("prune"))
                    _cmp_fp = st.session_state.get("family_fp", "")
                    _labels = _stats.cell_labels

                    # ---- family-wide ranking table --------------------------------
                    st.markdown(
                        "**Family overview** — one row per combination; click a "
                        "column header to rank. Durations are per case; "
                        "`duration_total_s` is the **total** across all of the "
                        "cell's cases"
                        + (", and so are the costs (`cost_total`)."
                           if getattr(_stats, "has_cost", False) else ".")
                    )
                    _proc = _stats.process_frame()
                    # Explicit format per column — raw floats would print with
                    # full precision (e.g. 13.929231); never show more than two
                    # decimals.
                    _proc_fmts = {}
                    for _c in _proc.columns:
                        if _c.startswith("duration_"):
                            _proc_fmts[_c] = _fmt_duration_s
                        elif _c.startswith("cost_"):
                            _proc_fmts[_c] = lambda v: _fmt_cost_v(v, currency)
                        elif _c.startswith("events_per_case"):
                            _proc_fmts[_c] = "{:.2f}"
                        elif _c == "rework_case_fraction":
                            _proc_fmts[_c] = "{:.1%}"
                        elif _c == "rework_mean_repeats":
                            _proc_fmts[_c] = "{:.2f}"
                        elif _c.endswith("_pct"):
                            _proc_fmts[_c] = "{:.1f}%"
                        else:
                            _proc_fmts[_c] = "{:,.0f}"
                    st.dataframe(
                        _heat_styler(_proc, _proc_fmts), width="stretch",
                    )
                    if not _stats.has_intervals:
                        st.caption(
                            "No `start_timestamp` column in this log — activity "
                            "service times are not derivable (case durations and "
                            "frequencies are unaffected)."
                        )

                    st.divider()

                    # ---- pair selection --------------------------------------------
                    # Main-area selectboxes, so make them sticky (survive leaving/returning
                    # to the view). The first-render default comes from a resumed project
                    # best-effort (_rv), clamped to the cells the family actually has.
                    # A in green and B in orange, the Scenarios simulation's
                    # colours (#199); each option names its case count.
                    sc1, sc2 = st.columns(2)
                    _n_of = {c.label: c.n_cases for c in _stats.cells}
                    _cell_fmt = (lambda l: f"{l} · {_n_of.get(l, 0):,} cases")
                    _sticky("cmp_cell_a", lambda: _rv("cmp_cell_a", None) or _labels[0],
                            options=_labels)
                    with sc1.container(key="cmp_pick_a"):
                        _a_label = st.selectbox("Process A", _labels,
                                                key="cmp_cell_a",
                                                format_func=_cell_fmt)
                    _sticky_save("cmp_cell_a")
                    _sticky("cmp_cell_b",
                            lambda: _rv("cmp_cell_b", None) or _labels[min(1, len(_labels) - 1)],
                            options=_labels)
                    with sc2.container(key="cmp_pick_b"):
                        _b_label = st.selectbox("Process B", _labels,
                                                key="cmp_cell_b",
                                                format_func=_cell_fmt)
                    _sticky_save("cmp_cell_b")
                    st.html(_AB_PICK_CSS.format(a="cmp_pick_a",
                                                b="cmp_pick_b"))
                    _ia, _ib = _labels.index(_a_label), _labels.index(_b_label)
                    _A, _B = _stats.cells[_ia], _stats.cells[_ib]

                    _card_defs = [
                        ("Cases", lambda c: c.n_cases, lambda v: f"{v:,.0f}",
                         "normal"),
                        ("Events/case (mean)",
                         lambda c: c.events_per_case.get("mean"),
                         lambda v: f"{v:.1f}", "normal"),
                        ("Variants", lambda c: c.variants.get("n_variants"),
                         lambda v: f"{v:,.0f}", "normal"),
                        ("Rework rate (cases w/ a repeat)",
                         lambda c: c.rework.get("case_fraction"),
                         lambda v: f"{v * 100:.0f}%", "inverse"),
                    ]
                    if _stats.has_timestamps:
                        _card_defs[2:2] = [
                            ("Mean duration", lambda c: c.duration.get("mean"),
                             _fmt_duration_s, "inverse"),
                            ("Median duration", lambda c: c.duration.get("median"),
                             _fmt_duration_s, "inverse"),
                            ("TOTAL duration", lambda c: c.duration.get("total"),
                             _fmt_duration_s, "inverse"),
                        ]
                    if getattr(_stats, "has_cost", False):
                        _card_defs[-1:-1] = [
                            ("Mean cost / case", lambda c: c.cost.get("mean"),
                             lambda v: _fmt_cost_v(v, currency), "inverse"),
                            ("Median cost / case", lambda c: c.cost.get("median"),
                             lambda v: _fmt_cost_v(v, currency), "inverse"),
                            ("TOTAL cost", lambda c: c.cost.get("total"),
                             lambda v: _fmt_cost_v(v, currency), "inverse"),
                        ]
                    # Rows of three — six side-by-side columns truncate the
                    # "A -> B" values on ordinary screens.
                    _cards = []
                    for _row_start in range(0, len(_card_defs), 3):
                        _n = min(3, len(_card_defs) - _row_start)
                        _cards.extend(st.columns(3)[:_n])
                    for _col, (_t, _get, _fmt, _dcolor) in zip(_cards, _card_defs):
                        _va, _vb = _get(_A), _get(_B)
                        if _va is None or _vb is None:
                            _col.metric(_t, "—")
                            continue
                        _d = _vb - _va
                        _delta = ("+" if _d > 0 else "") + _fmt(_d) + (
                            f" ({_d / abs(_va) * 100:+.0f}%)" if _va else ""
                        )
                        _col.metric(
                            _t, f"{_fmt(_va)} → {_fmt(_vb)}",
                            delta=_delta if _d else None,
                            delta_color=_dcolor if _d else "off",
                            help="A → B; the delta is B minus A.",
                        )
                    # What to read beside the figures (#263): said only
                    # when it applies, a side with few cases, or durations
                    # on the working clock.
                    for _note in _compare.comparison_notes(
                            (("A", _A.label, _A.n_cases),
                             ("B", _B.label, _B.n_cases))[:1 if _ia == _ib
                                                           else 2],
                            _filterui.min_group(), bool(clock_calendar_json),
                            bool(_stats.has_timestamps)):
                        st.caption(":material/info: " + _note)
                    if _ia != _ib:
                        _verdict = _stats.pair_verdict(_ia, _ib)
                        st.markdown(
                            (":green[:material/check_circle:] "
                             if _verdict["alike"] else
                             ":orange[:material/compare_arrows:] ")
                            + f"**{_verdict['text']}**",
                            help="Alike = no activity only one of them "
                                 "executes, every OR-fork share within "
                                 "0.05 of the other's, and median case "
                                 "durations within 10 %.")
                        if _verdict["only_a"] or _verdict["only_b"]:
                            st.caption(" · ".join(x for x in (
                                ("only in A: " + ", ".join(_verdict["only_a"]))
                                if _verdict["only_a"] else "",
                                ("only in B: " + ", ".join(_verdict["only_b"]))
                                if _verdict["only_b"] else "") if x))

                    # ---- models side by side ----------------------------------------
                    # SVG is the on-screen default (crisp zoom/pan, selectable text);
                    # a decomposed member's stubs are clickable and stay inside that
                    # member. PNG stays available as a download.
                    st.caption("Zoom and drag to pan each model. For a decomposed "
                               "member, click a stub to jump to its sub-map; a "
                               "dynamic stub opens a plug-in picker."
                               + (_heat_note(
                                   overlay_nodes[0] if overlay_nodes else None,
                                   overlay_edges[0] if overlay_edges else None,
                                   overlay_heat_scope) if overlay_heatmap else ""))
                    _cmp_stem = Path(log_name).stem
                    _imc = st.columns(2)
                    for _col, _tag, _idx, _cell in (
                            (_imc[0], "A", _ia, _A), (_imc[1], "B", _ib, _B)):
                        with _col:
                            _cap = (
                                f"{_tag} — {_cell.label} · n={_cell.n_cases} "
                                f"({_cell.coverage * 100:.1f}% of the log)"
                            )
                            _csvg = _render_family_cell_svg(
                                _cmp_fp, style, _idx, _cmp_fam["family"],
                                currency=currency, **_view_heat_args(),
                                heat_palette=_heat_palette_now(),
                            )
                            if _csvg is not None:
                                _svg_viewer(_csvg, height=460, key=f"cmpsvg{_tag}")
                                st.caption(_cap)
                                _dlc = st.columns(2)
                                _dlc[0].download_button(
                                    "SVG", data=_csvg.encode("utf-8"),
                                    file_name=_safe_download_name(
                                        f"{_cmp_stem}_compare_{_tag}_{style}", ".svg"),
                                    mime="image/svg+xml", key=f"cmpsvgdl{_tag}",
                                )
                                _png = _render_family_cell(
                                    _cmp_fp, style, _idx, _cmp_fam["family"],
                                    **_view_heat_args(),
                                )
                                if _png is not None:
                                    _dlc[1].download_button(
                                        "PNG", data=_png,
                                        file_name=_safe_download_name(
                                            f"{_cmp_stem}_compare_{_tag}_{style}", ".png"),
                                        mime="image/png", key=f"cmppngdl{_tag}",
                                    )
                                continue
                            # SVG unavailable — fall back to the PNG image (with the
                            # shared double-click-to-open-in-a-new-tab behaviour).
                            _png = _render_family_cell(
                                _cmp_fp, style, _idx, _cmp_fam["family"],
                                **_view_heat_args(),
                            )
                            if _png is not None:
                                _cb64 = base64.b64encode(_png).decode("ascii")
                                st.markdown(
                                    f'<img src="data:image/png;base64,{_cb64}" '
                                    f'style="max-width:100%; height:auto; '
                                    f'cursor: zoom-in;" '
                                    f'data-opentab="1" '
                                    f'title="Double-click to open in a new browser tab" '
                                    f'alt="Compare {_tag} model" />',
                                    unsafe_allow_html=True,
                                )
                                st.caption(_cap)
                            else:
                                st.caption(_cap + " — rendering unavailable")

                    # ---- activity / edge comparison ---------------------------------
                    def _delta_frame(names, entry_of, key, per_case, kind,
                                     row_name):
                        """Rows: A value, B value, Δ, ratio for every named entry
                        present in either cell; returns (frame, formats). ``kind``
                        is ``"count"`` | ``"time"`` | ``"ratio"`` | ``"cost"``."""
                        is_time = kind == "time"
                        rows = []
                        for name in names:
                            ea = entry_of(_A, name) or {}
                            eb = entry_of(_B, name) or {}
                            va, vb = ea.get(key), eb.get(key)
                            if va is None and vb is None:
                                continue
                            if per_case and kind == "count":
                                va = None if va is None else va / _A.n_cases
                                vb = None if vb is None else vb / _B.n_cases
                            rows.append({
                                row_name: name,
                                f"A — {_A.label}": va,
                                f"B — {_B.label}": vb,
                                "Δ (B−A)": (
                                    vb - va if va is not None and vb is not None
                                    else None
                                ),
                                "ratio B/A": (
                                    vb / va
                                    if va not in (None, 0) and vb is not None
                                    else None
                                ),
                            })
                        frame = pd.DataFrame(rows).set_index(row_name)
                        if is_time:
                            fmts = {c: _fmt_duration_s for c in frame.columns
                                    if c != "ratio B/A"}
                        elif kind == "cost":
                            fmts = {c: (lambda v: _fmt_cost_v(v, currency))
                    for c in frame.columns
                                    if c != "ratio B/A"}
                        elif kind == "ratio":
                            fmts = {c: "{:.1%}" for c in frame.columns
                                    if c != "ratio B/A"}
                        elif per_case:
                            fmts = {c: "{:.2f}" for c in frame.columns
                                    if c != "ratio B/A"}
                        else:
                            fmts = {c: "{:,.0f}" for c in frame.columns
                                    if c != "ratio B/A"}
                        fmts["ratio B/A"] = "{:.2f}×"
                        return frame, fmts

                    st.markdown("**Activity comparison** (Δ and ratio are B vs A)")
                    _metric_opts = [
                        ("frequency", "frequency (executions)", "count"),
                        ("relative_frequency", "relative frequency (share of events)",
                         "ratio"),
                        ("case_coverage", "case coverage (cases)", "count"),
                        ("repeat_frequency", "repeat frequency (rework executions)",
                         "count"),
                    ]
                    if _stats.has_intervals:
                        _metric_opts += [
                            ("mean_time", "mean service time", "time"),
                            ("median_time", "median service time", "time"),
                            ("min_time", "min service time", "time"),
                            ("max_time", "max service time", "time"),
                            ("std_time", "std service time", "time"),
                            ("p90_time", "P90 service time", "time"),
                            ("p95_time", "P95 service time", "time"),
                            ("total_time", "total service time", "time"),
                        ]
                    if _stats.has_timestamps:
                        # Sojourn = time since the case's previous event — the
                        # activity-level time statistic that works WITHOUT a
                        # start_timestamp column.
                        _metric_opts += [
                            ("sojourn_mean_time",
                             "mean sojourn time (since previous event)", "time"),
                            ("sojourn_median_time", "median sojourn time", "time"),
                            ("sojourn_min_time", "min sojourn time", "time"),
                            ("sojourn_max_time", "max sojourn time", "time"),
                            ("sojourn_std_time", "std sojourn time", "time"),
                            ("sojourn_p90_time", "P90 sojourn time", "time"),
                            ("sojourn_p95_time", "P95 sojourn time", "time"),
                            ("sojourn_total_time", "total sojourn time", "time"),
                        ]
                    if getattr(_stats, "has_cost", False):
                        # The overlay's eight cost aggregates per execution.
                        _metric_opts += [
                            ("cost_mean", "mean cost (per execution)", "cost"),
                            ("cost_median", "median cost", "cost"),
                            ("cost_min", "min cost", "cost"),
                            ("cost_max", "max cost", "cost"),
                            ("cost_std", "std cost", "cost"),
                            ("cost_p90", "P90 cost", "cost"),
                            ("cost_p95", "P95 cost", "cost"),
                            ("cost_total", "total cost", "cost"),
                        ]
                    ac1, ac2 = st.columns([2, 1])
                    _m_label = ac1.selectbox(
                        "Metric", [m[1] for m in _metric_opts], key="cmp_metric",
                    )
                    _m_key, _, _m_kind = next(
                        m for m in _metric_opts if m[1] == _m_label
                    )
                    _per_case = ac2.checkbox(
                        "Per case", value=False, key="cmp_percase",
                        disabled=_m_kind != "count",
                        help="Divide by the cell's case count — cells differ "
                             "hugely in size, so absolute counts mislead.",
                    )
                    _cmp_df, _cmp_fmts = _delta_frame(
                        _stats.activity_names,
                        lambda c, n: c.activity.get(n), _m_key,
                        _per_case, _m_kind, "activity",
                    )
                    st.dataframe(
                        _heat_styler(_cmp_df, _cmp_fmts), width="stretch",
                    )

                    if _stats.edge_names:
                        _wait_label = (
                            "waiting time" if _stats.has_intervals
                            else "waiting time (completion-to-completion)"
                        )
                        st.markdown(
                            "**Edge comparison** — directly-follows handovers "
                            "between two activities (Δ and ratio are B vs A)"
                        )
                        _e_opts = [
                            ("frequency", "frequency (traversals)", "count"),
                            ("case_frequency", "case frequency (distinct cases)",
                             "count"),
                            ("relative_frequency",
                             "relative frequency (share of traversals)", "ratio"),
                            ("mean_time", f"mean {_wait_label}", "time"),
                            ("median_time", f"median {_wait_label}", "time"),
                            ("min_time", f"min {_wait_label}", "time"),
                            ("max_time", f"max {_wait_label}", "time"),
                            ("std_time", f"std {_wait_label}", "time"),
                            ("p90_time", f"P90 {_wait_label}", "time"),
                            ("p95_time", f"P95 {_wait_label}", "time"),
                            ("total_time", f"total {_wait_label}", "time"),
                        ]
                        ec1, ec2 = st.columns([2, 1])
                        _e_label = ec1.selectbox(
                            "Edge metric", [m[1] for m in _e_opts],
                            key="cmp_emetric",
                        )
                        _e_key, _, _e_kind = next(
                            m for m in _e_opts if m[1] == _e_label
                        )
                        _e_per_case = ec2.checkbox(
                            "Per case", value=False, key="cmp_epercase",
                            disabled=_e_kind != "count",
                        )
                        _edge_df, _edge_fmts = _delta_frame(
                            _stats.edge_names,
                            lambda c, n: c.edges.get(n), _e_key,
                            _e_per_case, _e_kind, "edge",
                        )
                        st.dataframe(
                            _heat_styler(_edge_df, _edge_fmts),
                            width="stretch",
                        )
                        if not _stats.has_intervals:
                            st.caption(
                                "Single-timestamp log: waiting times are measured "
                                "completion-to-completion, so they include the "
                                "successor activity's own duration."
                            )

                    # ---- choices ------------------------------------------------------
                    st.markdown("**Choices** — OR-fork branch shares, aligned "
                                "across the family")
                    if not _stats.choices:
                        st.caption("The family's processes contain no OR-fork "
                                   "choices.")
                    for _ch in _stats.choices:
                        _meta = ("shared skeleton fork" if _ch.shared
                                 else "variation-point fork (not in every process)")
                        if _ch.inside_loop:
                            _meta += (" · inside a loop — counts are evaluations "
                                      "across iterations")
                        with st.expander(_ch.full_name,
                                         expanded=len(_stats.choices) <= 6):
                            st.caption(_meta)
                            _ch_rows = {}
                            for _tag, _idx2, _cell2 in (
                                    ("A — " + _A.label, _ia, _A),
                                    ("B — " + _B.label, _ib, _B)):
                                _counts = _ch.counts[_idx2]
                                if _counts is None:
                                    _ch_rows[_tag] = {
                                        b: None for b in _ch.branches
                                    }
                                    continue
                                _total = sum(_counts) or 1
                                _ch_rows[_tag] = {
                                    b: c / _total * 100
                                    for b, c in zip(_ch.branches, _counts)
                                }
                                _ch_rows[_tag]["n"] = sum(_counts)
                            _ch_df = pd.DataFrame.from_dict(_ch_rows, orient="index")
                            _ch_fmts = {b: "{:.1f}%" for b in _ch.branches}
                            _ch_fmts["n"] = "{:,.0f}"
                            st.dataframe(
                                _heat_styler(_ch_df, _ch_fmts),
                                width="stretch",
                            )
        if _fam_tabs[2].open:
            with _fam_tabs[2]:
                _rep_fam = st.session_state.get("family_result")
                if _rep_fam is None or "stats" not in _rep_fam:
                    st.info("Mine the family in the **Cells** tab first: the "
                            "report and the model files describe the mined "
                            "family.")
                elif _family_stale:
                    st.info(_FAMILY_STALE_NOTE, icon=":material/sync_problem:")
                else:
                    fam = _rep_fam
                    st.markdown("**Interactive report**")
                    _rep_bytes, _rep_err = _build_family_report(
                        st.session_state["family_fp"], style, fam["family"],
                        fam["stats"], currency=currency, **_view_heat_args(),
                    )
                    if _rep_bytes is not None:
                        st.download_button(
                            "Download the interactive report (.html)",
                            data=_rep_bytes,
                            file_name=_safe_download_name(
                                f"{Path(log_name).stem}_family_report", ".html",
                            ),
                            mime="text/html", type="primary",
                            icon=":material/download:",
                            help="The Compare tab (and more) as ONE "
                                 "self-contained offline HTML file — sortable "
                                 "heat-mapped tables, pair comparison with the "
                                 "model images embedded, choice bars, and a "
                                 "model gallery. Open it several times to "
                                 "compare several pairs side by side.",
                            key="cmp_report_dl",
                        )
                    elif _rep_err:
                        st.caption(f"Report unavailable: {_rep_err}")
                    st.divider()
                    grid_svg, grid_svg_err = _render_family_grid_svg(
                        st.session_state["family_fp"], style, fam["family"],
                        **_view_heat_args(),
                        heat_palette=_heat_palette_now())
                    st.markdown("**Model files**")
                    stem = Path(log_name).stem
                    _fam_fp = st.session_state["family_fp"]
                    # The download files (per-cell zip, combined and umbrella
                    # .jucm, grid PNG, interactive report) are the expensive,
                    # download-only artifacts — the umbrella and combined
                    # assemblies alone dominate a family mine. They are built
                    # only when the user asks, on one button, so mining a family
                    # just to browse the grid stays fast. The flag is keyed by
                    # the mine fingerprint, so a re-mine collapses it again.
                    _dl_ready = f"family_dl::{_fam_fp}"
                    if not st.session_state.get(_dl_ready):
                        st.caption(
                            "Prepares the model files — per-cell models (.zip), "
                            "combined and umbrella `.jucm`, the raster grid PNG, "
                            "and the interactive report — plus the umbrella's "
                            "variation-point counts. Built only when you ask, so "
                            "mining stays fast. (The grid SVG is in the "
                            "**Cells** tab, already vector-quality.)"
                        )
                        if st.button("⬇ Prepare downloads",
                                     key="family_prep_dl"):
                            st.session_state[_dl_ready] = True
                            st.rerun()
                    else:
                        # Shapes only the umbrella .jucm, so it sits here by the
                        # downloads. Keyed on the mine fingerprint (per family).
                        # Toggling it rebuilds just the umbrella (which caches on
                        # it), never the family.
                        # A restored project stashes its de-dup value as pending
                        # (the checkbox key needs the family fingerprint, unknown at
                        # load); consume it here so a resumed project's setting
                        # takes effect. Seed the key (no value=, so no "set via
                        # Session State API" warning) then let the widget own it.
                        _dedup_key = f"family_dedup::{_fam_fp}"
                        if ("_pending_family_dedup" in st.session_state
                                and _dedup_key not in st.session_state):
                            st.session_state[_dedup_key] = bool(
                                st.session_state.pop("_pending_family_dedup"))
                        st.session_state.setdefault(_dedup_key, False)
                        family_dedup = st.checkbox(
                            "Merge behaviourally identical plug-ins (umbrella)",
                            key=_dedup_key,
                            help="Combinations whose mined process trees are "
                                 "identical share one plug-in map, its condition "
                                 "the simplified OR of the members'. Off by "
                                 "default — it only shapes the umbrella `.jucm` "
                                 "below and the merge costs extra CPU.")
                        st.session_state["cfg_family_dedup"] = family_dedup
                        with st.spinner("Building download files…"):
                            _df = _filtered_log_df(
                                log_bytes, log_kind, csv_columns, filter_spec,
                                file_hash)
                            _umb_bytes, _n_vp, _n_pl = _family_umbrella(
                                _fam_fp, fam["family"], _df, family_dedup,
                                overlay_nodes, overlay_edges)
                            _combined = _family_combined_jucm(
                                _fam_fp, fam["family"], _df,
                                overlay_nodes, overlay_edges)
                            _zip = _family_zip_bytes(_fam_fp, fam["family"])
                            _report_bytes, _report_error = _build_family_report(
                                _fam_fp, style, fam["family"], fam["stats"],
                                currency=currency, **_view_heat_args())
                            _grid_png, _, _grid_png_err = _render_family_grid(
                                _fam_fp, style, fam["family"], **_view_heat_args())
                            try:
                                _fam_bpmn = _family_bpmn_zip(
                                    _fam_fp, fam["family"], _umb_bytes,
                                    **_view_heat_args())
                                _fam_bpmn_err = None
                            except Exception as _exc:
                                _fam_bpmn, _fam_bpmn_err = None, str(_exc)

                        # Umbrella-derived metrics, shown here beside the umbrella
                        # file because that is what they describe (and what was
                        # just assembled to compute them).
                        umc1, umc2 = st.columns(2)
                        umc1.metric(
                            "Variation points", _n_vp,
                            help=(
                                "Dynamic stubs on the umbrella's root map — "
                                "the places where the cell processes actually "
                                "diverge. Structure outside the stubs is "
                                "shared by every combination."
                            ),
                        )
                        umc2.metric(
                            "Variant plug-ins", _n_pl,
                            help=(
                                "Total conditioned plug-in maps across the "
                                "variation points, after merging behaviourally "
                                "identical variants (when enabled)."
                            ),
                        )

                        fd1, fd2, fd3, fd4, fd5, fd6 = st.columns(6)
                        fd1.download_button(
                            "Per-cell models (.zip)", data=_zip,
                            file_name=_safe_download_name(f"{stem}_family", ".zip"),
                            mime="application/zip",
                        )
                        fd2.download_button(
                            "Combined .jucm", data=_combined,
                            file_name=_safe_download_name(
                                f"{stem}_family_combined", ".jucm",
                            ),
                            mime="application/xml",
                            help="Every cell model as an independent root map "
                                 "in one file (shared definitions).",
                        )
                        fd3.download_button(
                            "Umbrella .jucm (dynamic stub)", data=_umb_bytes,
                            file_name=_safe_download_name(
                                f"{stem}_family_umbrella", ".jucm",
                            ),
                            mime="application/xml",
                            help="Overarching model: dynamic stub + one "
                                 "conditioned plug-in per (merged) cell + one "
                                 "strategy per combination.",
                        )
                        if grid_svg is not None:
                            fd4.download_button(
                                "Grid SVG", data=grid_svg.encode("utf-8"),
                                file_name=_safe_download_name(
                                    f"{stem}_family_grid_{style}", ".svg",
                                ),
                                mime="image/svg+xml",
                                help="Vector grid — crisp at any zoom, text "
                                     "selectable.",
                            )
                        elif grid_svg_err:
                            fd4.caption(f"SVG unavailable: {grid_svg_err}")
                        if _grid_png is not None:
                            fd4.download_button(
                                "Grid PNG", data=_grid_png,
                                file_name=_safe_download_name(
                                    f"{stem}_family_grid_{style}", ".png",
                                ),
                                mime="image/png", key="family_grid_png_download",
                            )
                        elif _grid_png_err:
                            fd4.caption(f"PNG unavailable: {_grid_png_err}")
                        if _report_bytes is not None:
                            fd5.download_button(
                                "Interactive report (.html)", data=_report_bytes,
                                file_name=_safe_download_name(
                                    f"{stem}_family_report", ".html",
                                ),
                                mime="text/html",
                                help="Self-contained statistics report — "
                                     "sortable tables, heatmaps, pairwise "
                                     "process comparison with model images. "
                                     "Opens offline in any browser.",
                            )
                        elif _report_error:
                            fd5.caption(f"Report unavailable: {_report_error}")
                        if _fam_bpmn is not None:
                            fd6.download_button(
                                "BPMN 2.0 (.zip)", data=_fam_bpmn,
                                file_name=_safe_download_name(
                                    f"{stem}_family_bpmn", ".zip",
                                ),
                                mime="application/zip",
                                help="One standard BPMN 2.0 file per cell plus "
                                     "the umbrella as family_umbrella.bpmn (its "
                                     "variation points are inclusive choices "
                                     "over the cell plug-ins, each a drill-down "
                                     "sub-process). Components become "
                                     "lanes; the active heat-map rides as "
                                     "colours, on the family-wide scale when "
                                     "that scope is selected.",
                            )
                        elif _fam_bpmn_err:
                            fd6.caption(f"BPMN unavailable: {_fam_bpmn_err}")


# ---- what the app script uses --------------------------------------------------
view = _family_view
