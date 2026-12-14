"""PM4Py-UCM web front-end — **V7** (in development on the ``next`` branch).

V7 is the redesign tracked in issue #195: modal windows for the rich,
rarely-changed settings, a grouped view bar, an Organisation view, a merged
Family view and a "Next steps" guide. It starts as V6's behaviour, moved into
the ``ucm_app`` package so that the redesign issues can work on separate
modules instead of one 9,000-line script (#196):

* ``app.py`` (this file) — the UI script: sidebar, views, project gather and
  restore. Run through ``web/streamlit_app_v7.py``, which re-executes it on
  every Streamlit rerun.
* ``constants`` — bundled samples, column auto-pick rules, table kinds.
* ``logio`` — reading logs: samples, zips, CSV / Excel / Parquet, mapping.
* ``tables`` — a mapped table turned into a pm4py event log.
* ``logdata`` — the loaded log as a DataFrame, screening, pre-mining filters
  and log exports.
* ``mining`` — the cached miner, pruning, hand-over, splits and renders.
* ``state`` — session-state helpers (restore slots, sticky widgets).
* ``windows`` — the shared draft / apply pattern for modal windows.
* ``ui`` — small rendering helpers (the iframe seam).

Everything else about the views is described in V6's docstring
(``web/streamlit_app_v6.py``), which stays on this branch as the frozen
reference until V7 replaces it.

Run locally:

    streamlit run web/streamlit_app_v7.py
"""
from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import html
import io
import json as _json
import os
import re
import tempfile
import time
import traceback
import uuid
import warnings
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import secrets
import streamlit as st

# Make the in-repo package win over any environment-installed copy.
# The main-file shim launches this app with ``sys.path[0]`` set to the
# ``web/`` directory, so a bare ``import pm4py_ucm`` would resolve to a
# site-packages install. On Streamlit Cloud the app *code* is pulled on
# every push but the virtualenv is only rebuilt when requirements
# change, so that install can lag the checkout by several releases
# (missing new APIs / metrics). Prepending the repo root guarantees the
# app always imports the current checkout's ``pm4py_ucm``.
import sys as _sys
_REPO_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)

import pm4py
import pm4py_ucm
from pm4py_ucm.util import privacy as _privacy_lib
from pm4py_ucm.algo import complexity as _complexity
from pm4py_ucm.algo.discovery.scenarios import reports as _reports
from pm4py_ucm.algo.discovery.scenarios import synthesis as _scenarios
from pm4py_ucm.algo.discovery.variants import clustering as _clustering_mod
from pm4py_ucm.visualization.ucm import visualizer as _visualizer
from pm4py_ucm.visualization.ucm import stacked as _stacked
from pm4py_ucm.visualization.ucm import dot as _dotmod
from pm4py_ucm.visualization.ucm import svg as _svgmod

# Pillow's default decompression-bomb guard (~178M px) rejects very
# large composites (family grids, decomposed stacks); raise it to a
# still-sane 1B-pixel cap.
from PIL import Image as _PILImage
_PILImage.MAX_IMAGE_PIXELS = 1_000_000_000

# V7: helpers moved out of the script (#196).
from ucm_app import views as _views
from ucm_app import windows as _win
from ucm_app import decomp as _decomp
from ucm_app import filterwin as _fw
from ucm_app import guide as _guide
from ucm_app import wide as _wide
from ucm_app import tips as _tips
from ucm_app import tutorial as _tut
from ucm_app import costwin as _costwin
from ucm_app import calwin as _calwin
from ucm_app import compare as _compare
from pm4py_ucm.util.wide import (  # noqa: E402
    layout_missing_columns as _wide_missing,
    milestone_activity as _wide_activity,
)
from ucm_app.ui import (  # noqa: F401
    _embed_html,
)
from ucm_app.hosting import (  # noqa: F401
    _CACHE_TTL,
    _CACHE_TTL_MINUTES,
    _running_on_streamlit_cloud,
    _upload_privacy_note,
)
from ucm_app.constants import (  # noqa: F401
    _CSV_AUTOPICK,
    _DISPLAY_WIDTH_PX,
    _LOGO_PATH,
    _LOG_SUFFIXES,
    _NONE_OPT,
    _SAMPLE_DESCRIPTIONS,
    _SAMPLE_FEATURES,
    _SAMPLES_DIR,
    _WEB_DIR,
    _SIM_MODES,
    _STABLE_APP_URL,
    _TABLE_KINDS,
    _performer_for_log,
    _performer_in_log,
    _prerelease_kind,
)
from ucm_app.logio import (  # noqa: F401
    _arg_fingerprint,
    _autopick_column,
    _csv_dayfirst_ambiguous,
    _csv_late_starts,
    _csv_mapping_problem,
    _csv_mapping_tuple,
    _csv_sheet,
    _csv_start_caption,
    _csv_start_col,
    _excel_sheets,
    _html_escape_min,
    _list_samples,
    _read_table_bytes,
    _safe_download_name,
    _seed_csv_selectors,
    _table_columns,
    _table_kind_of,
    _zip_table_member,
)
from ucm_app.state import (  # noqa: F401
    _rv,
    _seed_choice,
    _sticky,
    _sticky_get,
    _sticky_save,
    _sticky_seed,
)
from ucm_app.mining import (  # noqa: F401
    _family_prune_summary,
    _SPLIT_MAX_VALUES,
    _bpmn_cached,
    _cost_by_performer,
    _cost_column_options,
    _cost_params,
    _family_bpmn_zip,
    _fit_note,
    _handover_flag,
    _handover_net_for_dashboard,
    _handover_network,
    _performer_profile,
    _handover_svg_for_dashboard,
    _mine,
    _mine_split,
    _model_tree,
    _parse_table,
    _pin_target_picker,
    _prune_arg,
    _prune_note,
    _prune_spec,
    _prune_summary,
    _pruned_tree,
    _render_cached,
    _render_svg_cached,
    _split_attributes,
    _split_suggestions,
    _wants_traversal,
    _without_traversal,
    _without_cases,
)
from ucm_app.tables import (  # noqa: F401
    _TABLE_LABELS,
)
from ucm_app.logdata import _export_check  # noqa: E402
from ucm_app.logdata import (  # noqa: F401
    _activity_names,
    _as_hashable,
    _activity_counts,
    _case_attribute_info,
    _endpoint_counts,
    _trace_length_stats,
    _repeat_stats,
    _guide_log_facts,
    _tutorial_log_facts,
    _privacy_mapping,
    _privacy_columns,
    _case_start_histogram,
    _duration_percentiles,
    _filter_counts,
    _filter_summary,
    _filtered_log_df,
    _filtered_log_export,
    _load_log_df,
    _performer_candidates,
    _log_filter_options,
    _log_is_interval,
    _parse_rename_upload,
    _ranked_activities,
    _replay_estimate,
    _screen_log,
    _screen_split,
    _replay_estimate_split,
    _variant_filter_options,
    _variant_log_export,
)


# (ui — moved to ucm_app/ui.py)

# (constants — moved to ucm_app/constants.py)

# (logio — moved to ucm_app/logio.py)

# (mining — moved to ucm_app/mining.py)

# ---------------------------------------------------------------------------
# Scenario synthesis (cached)
# ---------------------------------------------------------------------------

# (tables — moved to ucm_app/tables.py)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _synthesize(
    log_bytes: bytes,
    log_kind: str,
    csv_columns,
    noise_threshold: float,
    condition_strategy: str,         # "variant" | "data-driven"
    max_loop_iterations: int,
    decision_tree_max_depth: int,
    group_name: str,
    decomposition_spec,              # "off" | tuple of (key, value) pairs
    resource_attribute: str,
    min_support: float,
    _file_hash: str,
    filter_spec: Tuple = (),
    _status=None,
    _progress=None,
    _parses=None,
    prune_spec: Tuple = (),
) -> Dict[str, Any]:
    """Run the full concurrency-aware variant + scenario pipeline.

    Two strategies, picked one at a time:

    * ``"variant"`` — single ``MinedScenarios`` group, lossless arc
      conditions (``variant_id == v_i``).
    * ``"data-driven"`` — single group, arc conditions mined from
      case-level attributes via a per-OR-fork DecisionTreeClassifier.

    ``decomposition_spec`` follows the sidebar's cache-friendly form
    (``"off"`` or a sorted tuple of ``(key, value)`` pairs) and is
    forwarded to the converter. Decomposed models are fully supported:
    the synthesizer walks every map, so XORs and loops that land in
    plug-in maps receive their conditions and counters there (see
    :func:`pm4py_ucm.discover_scenarios`).
    """
    def _phase(label: str) -> None:
        if _status is not None:
            _status.update(label=label)

    # Same cached (log, tree) the Model view's _mine uses — keyed on the log
    # + noise threshold alone (see _log_and_tree). So re-synthesizing after
    # only the decomposition / strategy / loop settings changed reuses the
    # parsed log and the mined tree rather than re-reading and re-mining; and
    # if the Model view already mined this log at this noise, the tree is
    # already cached and this is a straight hit. The tree is pinned to both
    # the UCM builder and the clustering pass, exactly as before. With
    # pruning on, it is the pruned tree the Model view shows.
    log, tree = _model_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash, prune_spec, _status=_status,
    )

    # Resolve resource params + decomposition argument the same way
    # the model-mining path does, so the UCM the scenarios attach to
    # matches the Model tab when both use the same settings.
    params: Dict[str, Any] = {"process_tree": tree}
    attrs = [a.strip() for a in resource_attribute.replace(",", " ").split()
             if a.strip()]
    if not attrs:
        params["resource_attribute"] = False
    elif len(attrs) == 1:
        params["resource_attribute"] = attrs[0]
    else:
        params["resource_attribute"] = attrs
    if attrs:
        params["resource_parameters"] = {"min_support": float(min_support)}

    if decomposition_spec == "off":
        decomp_arg: Any = "off"
    else:
        decomp_arg = dict(decomposition_spec)

    _phase("Mining performers & converting tree to UCM...")
    ucm = pm4py_ucm.discover_ucm_inductive(
        log, parameters=params, decomposition=decomp_arg,
    )

    _phase("Clustering variants (concurrency-aware replay)...")
    clustering = _clustering_mod.cluster(
        log, tree, progress_callback=_progress, parses=_parses,
    )

    _phase(f"Synthesizing {condition_strategy} scenarios...")
    synth_kwargs: Dict[str, Any] = dict(
        group_name=group_name,
        emit_conditions=True,
        max_loop_iterations=int(max_loop_iterations),
        condition_strategy=condition_strategy,
    )
    if condition_strategy == "data-driven":
        synth_kwargs["log"] = log
        synth_kwargs["decision_tree_max_depth"] = int(decision_tree_max_depth)
        # Labelling which branch each case took at each XOR is another
        # replay of the same log on the same tree; hand it the session's
        # table so it reads the parses clustering has just used.
        synth_kwargs["parses"] = _parses
    group = _scenarios.synthesize_scenarios(ucm, tree, clustering, **synth_kwargs)
    data_group = group if condition_strategy == "data-driven" else None

    # The CSV reports feed the tables shown on this tab, so they are built
    # now. The .jucm is download-only (this view shows no model), so it is
    # NOT written here — the mined UCM is returned instead and serialized on
    # demand by :func:`_scenario_jucm` when the user prepares downloads.
    _phase("Writing variant reports...")
    var_buf = io.StringIO()
    _reports.write_variants_report(clustering, var_buf)
    variants_csv = var_buf.getvalue().encode("utf-8")

    case_buf = io.StringIO()
    _reports.write_case_variant_map(clustering, case_buf)
    case_map_csv = case_buf.getvalue().encode("utf-8")

    condition_csv: Optional[bytes] = None
    if data_group is not None:
        cond_buf = io.StringIO()
        _reports.write_condition_mining_report(data_group, cond_buf)
        condition_csv = cond_buf.getvalue().encode("utf-8")

    variants_df = pd.read_csv(io.BytesIO(variants_csv))
    condition_df: Optional[pd.DataFrame] = None
    if condition_csv is not None:
        condition_df = pd.read_csv(io.BytesIO(condition_csv))

    return {
        "ucm": ucm,
        # Kept whole (not just the CSV reports derived from it) so the
        # Simulation section can select the log down to chosen variants
        # through the library's own filter rather than re-deriving the
        # case -> variant mapping here. ~48 KB pickled on a 5,600-case log.
        "clustering": clustering,
        "variants_csv": variants_csv,
        "case_map_csv": case_map_csv,
        "condition_csv": condition_csv,
        "variants_df": variants_df,
        "condition_df": condition_df,
        "n_variants": len(clustering.variants),
        "n_sequence_variants": clustering.sequence_variant_count,
        "compression_ratio": clustering.compression_ratio,
        "fitness_percentage": clustering.fitness_percentage,
        # Cases whose replay was truncated by the state budget rather than
        # refuted by the tree. Normally zero; when it is not, the fitness
        # figure understates the model and the remedy is a bigger budget,
        # not a different model.
        "n_budget_exhausted": len(clustering.budget_exhausted_case_ids),
        "n_noise": len(clustering.noise_case_ids),
        "n_scenarios": sum(len(g.scenarios) for g in ucm.scenario_groups),
        "n_groups": len(ucm.scenario_groups),
        "group_names": [g.name for g in ucm.scenario_groups],
        "n_maps": len(ucm.maps),
    }


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _simulate_scenarios(synth_fingerprint: str, _ucm):
    """Run every scenario on the synthesized model, jUCMNav-style.

    Cached on the synthesis fingerprint; ``_ucm`` is the unhashable payload
    carried on the synthesis result, same convention as
    :func:`_scenario_jucm`. Returns ``(results, error)`` — a model with no
    scenarios raises rather than returning "nothing wrong", and that
    distinction is worth keeping all the way to the UI.
    """
    from pm4py_ucm.algo import scenario_traversal as _st
    try:
        return _st.traverse_all(_ucm), ""
    except _st.NoScenariosError as exc:
        return [], str(exc)
    except Exception as exc:                     # pragma: no cover - env
        return [], f"{type(exc).__name__}: {exc}"


def _render_failure(exc: Exception) -> str:
    """One line on why a model picture could not be produced.

    Tells a missing Graphviz from a layout Graphviz gave up on: the two
    need different fixes, and the second used to be reported as the first.
    """
    name = type(exc).__name__
    if name == "ExecutableNotFound":
        return ("Graphviz was not found: check that its `dot` binary is on "
                "the PATH.")
    stderr = getattr(exc, "stderr", None)
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")
    first = next((ln.strip() for ln in (stderr or "").splitlines()
                  if ln.strip().lower().startswith("error")), "")
    if first:
        return (f"Graphviz could not lay the model out ({first}). The model "
                "is probably too large for one diagram: a tighter "
                "decomposition, a higher noise threshold or a log filter "
                "makes the maps smaller.")
    return f"{name}: {str(exc)[:300]}"


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _simulation_svg(synth_fingerprint: str, style: str, mode: str,
                    picks: Tuple[str, ...], _ucm, _results,
                    currency: str = ""):
    """The model rendered with a coverage or A/B highlight.

    Keyed on what the user chose, not on the (unhashable) results — those
    are derived from the same fingerprint, so the key is complete.

    Returns ``(svg, payload, error)``; ``svg`` is ``None`` and ``error``
    says why when the model could not be drawn.
    """
    from pm4py_ucm.algo import scenario_coverage as _sc
    by_name = {r.scenario: r for r in _results}
    chosen = [by_name[n] for n in picks if n in by_name]
    if not chosen:
        return None, None, ""
    if mode == "compare" and len(chosen) == 2:
        cmp = _sc.compare(_ucm, chosen[0], chosen[1])
        render = _sc.comparison_render(_ucm, cmp)
        payload = cmp
    else:
        cov = _sc.coverage(_ucm, chosen)
        render = _sc.coverage_render(_ucm, cov)
        payload = cov
    try:
        return (_svgmod.model_to_svg(_ucm, style, coverage=render,
                                     currency=currency), payload, "")
    except Exception as exc:                     # pragma: no cover - env
        return None, payload, _render_failure(exc)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _scenario_cost_table(synth_fingerprint: str, log_bytes: bytes,
                         log_kind: str, csv_columns, filter_spec: Tuple,
                         cost_columns: Tuple, _file_hash: str, _synth):
    """What each synthesized scenario's cases cost (#175): its variant's
    cases priced on the log the synthesis read. ``{}`` without costs."""
    from pm4py_ucm.algo.cost import scenario_cases, scenario_costs
    if not cost_columns:
        return {}
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    return scenario_costs(scenario_cases(_synth["ucm"], _synth["clustering"]),
                          df, list(cost_columns))


def _scenario_cost_panel(costs: Dict[str, Any], mode: str, picks,
                         currency: str) -> None:
    """The cost of the picked scenarios: a line per scenario in Coverage,
    and A against B with where the difference comes from in Compare."""
    if not costs:
        return
    if mode == "coverage":
        # Numbers, shown through a format: as text, a click on a header
        # sorted "960" above "8,110".
        rows = [{"Scenario": n, "Cases": costs[n]["cases"],
                 "Cost per case": costs[n]["per_case"],
                 "Total": costs[n]["total"],
                 "Share of all cost": costs[n]["share"]}
                for n in picks if n in costs]
        if rows:
            st.markdown("**What these scenarios cost** :gray[(the whole cost "
                        "of their cases)]")
            _money = lambda v: _fmt_cost_v(v, currency)   # noqa: E731
            st.dataframe(pd.DataFrame(rows).style.format(
                {"Cost per case": _money, "Total": _money,
                 "Share of all cost": "{:.0%}"}),
                hide_index=True, width="stretch")
        return
    a, b = picks
    if a == b or a not in costs or b not in costs:
        return
    from pm4py_ucm.algo.cost import compare_scenario_costs
    ca, cb = costs[a], costs[b]
    cmp_ = compare_scenario_costs(ca, cb)
    st.markdown("**What they cost** :gray[(the whole cost of their cases, "
                "per case)]")
    k1, k2, k3 = st.columns(3)
    k1.metric(f"A · {ca['cases']:,} cases",
              _fmt_cost_v(ca["per_case"], currency),
              help=f"Total {_fmt_cost_v(ca['total'], currency)}, "
                   f"{ca['share']:.0%} of all cost.")
    k2.metric(f"B · {cb['cases']:,} cases",
              _fmt_cost_v(cb["per_case"], currency),
              help=f"Total {_fmt_cost_v(cb['total'], currency)}, "
                   f"{cb['share']:.0%} of all cost.")
    rel = cmp_["relative"]
    k3.metric("B against A",
              (f"{rel:+.0%} per case" if rel is not None else "—"),
              f"{_fmt_cost_v(cmp_['delta'], currency)} per case",
              delta_color="inverse",
              help="Cheaper is green: a lower cost per case.")
    if cmp_["rows"]:
        st.dataframe(pd.DataFrame([
            {"Where the difference comes from": x,
             "": {"only A": "only in A", "only B": "only in B",
                  "both": "in both"}.get(w, ""),
             "B − A per case": d}
            for x, d, w in cmp_["rows"]]).style.format(
                {"B − A per case": lambda v: _fmt_cost_v(v, currency)}),
            hide_index=True, width="stretch")


def _scenario_jucm(synth_fingerprint: str, _ucm) -> bytes:
    """The synthesized model as ``.jucm`` bytes — download-only, built on
    request. Cached on ``synth_fingerprint``; ``_ucm`` is the unhashable
    payload carried on the synthesis result."""
    with tempfile.TemporaryDirectory() as td:
        jucm_path = Path(td) / "model.jucm"
        pm4py_ucm.write_ucm(_ucm, str(jucm_path))
        return jucm_path.read_bytes()


# ---------------------------------------------------------------------------
# Model families (cached)
# ---------------------------------------------------------------------------

# (logdata — moved to ucm_app/logdata.py)

# ---------------------------------------------------------------------------
# Dashboards (cached)
# ---------------------------------------------------------------------------

#: The fallback a log opens with when no suggestion can be computed for it
#: (see ``_dashboard_suggestions``, whose Overview normally seeds the first
#: dashboard). Deliberately log-agnostic: every metric here needs no
#: activity parameter, so it works on any log.
_DEFAULT_DASHBOARD_SPECS: List[Dict[str, Any]] = [
    {"id": "d-dur", "title": "Case duration", "metric": "duration",
     "agg": "avg", "viz": "kpi"},
    {"id": "d-med", "title": "median case duration", "metric": "duration",
     "agg": "median", "viz": "kpi"},
    {"id": "d-rework", "title": "Rework rate", "metric": "rework",
     "viz": "kpi"},
    {"id": "d-events", "title": "avg events per case",
     "metric": "eventCount", "agg": "avg", "viz": "kpi"},
    {"id": "d-wip", "title": "Work in progress over time", "metric": "wip",
     "agg": "avg", "viz": "bar"},
    # Weekday, not variant: a real log has hundreds of variants (164 on
    # ClaimsPaymentLog), and a starter widget should be legible on any
    # log rather than render a wall of two-pixel bars.
    {"id": "d-dur-weekday", "title": "avg duration by weekday",
     "metric": "duration", "agg": "avg", "viz": "bar",
     "segment": {"rows": "weekday"}},
]


@st.cache_data(show_spinner="Grouping cases into behavioural variants...", ttl=_CACHE_TTL)
def _behaviour_clustering(log_bytes: bytes, log_kind: str, csv_columns,
                          noise_threshold: float, filter_spec: Tuple,
                          _file_hash: str, prune_spec: Tuple = ()):
    """The concurrency-aware variant clustering, for the Dashboards view.

    The same call the Scenarios view makes — same cached tree, same shared
    replay table, default loop coarsening — so a behavioural variant ``v3``
    on a dashboard is the ``v3`` of the scenario reports. With the replay
    table already built for the Model view this is a regrouping of parses,
    not another replay.
    """
    log, tree = _model_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash, prune_spec,
    )
    parses = _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                          filter_spec, _file_hash, prune_spec=prune_spec)
    return _clustering_mod.cluster(log, tree, parses=parses)


@st.cache_data(show_spinner="Preparing dashboard data...", ttl=_CACHE_TTL)
def _fact_table(log_bytes: bytes, log_kind: str, csv_columns,
                log_name: str, filter_spec: Tuple, _file_hash: str,
                behaviour_noise: Optional[float] = None,
                prune_spec: Tuple = (), handover_fp: str = "",
                _handover=None, cost_columns: Tuple = (),
                currency: str = "", calendar_json: str = ""):
    """The per-case fact table the Dashboards view computes over.

    ``calendar_json`` is the business calendar on the working clock (every
    duration metric then counts working time, #175 stage 2), else ``""``.

    ``behaviour_noise`` is the miner's noise threshold when the cases'
    **behavioural variants** should ride along as a segment axis, else
    ``None`` (the replay was skipped for this log). It is the threshold and
    not the clustering itself because the variants are relative to the
    mined tree: the threshold, with the log and its filter, is what
    determines them, so it is what belongs in the cache key.

    ``_handover`` is the mined hand-over network (``None`` when the user has
    not asked for it), whose per-case figures become the table's hand-over
    columns (docs/handover_dashboard.md); ``handover_fp`` stands in for it
    in the cache key.

    Cached on the log + filter, not on any widget: the browser recomputes
    every widget itself, so this runs once per (log, filter) rather than once
    per interaction. The dashboard measures the same filtered log the Model
    view mines. Sub-second on the logs the app ships (see docs/dashboards.md).
    """
    from pm4py_ucm.algo.dashboards import build_fact_table

    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    if prune_spec and prune_spec[2] and behaviour_noise is not None:
        # Pruning that drops cases: the dashboards measure the same cases
        # as the Model view. (A pruning in force implies the replay ran,
        # hence a noise threshold here.)
        df = _without_cases(df, _pruned_tree(
            log_bytes, log_kind, csv_columns, behaviour_noise, filter_spec,
            prune_spec, _file_hash)[2])
    behaviour = None
    if behaviour_noise is not None:
        try:
            behaviour = _behaviour_clustering(
                log_bytes, log_kind, csv_columns, behaviour_noise,
                filter_spec, _file_hash, prune_spec)
        except Exception:
            # The dashboard is still worth having without the extra axis.
            behaviour = None
    # Named by the file's stem, as the exported pipeline names it (#265):
    # the two pages carry the same heading.
    return build_fact_table(df, log_name=Path(log_name).stem,
                            behaviour=behaviour,
                            handover=_handover,
                            cost_columns=list(cost_columns) or None,
                            currency=currency,
                            calendar=calendar_json or None)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _dashboard_suggestions(log_bytes: bytes, log_kind: str, csv_columns,
                           log_name: str, filter_spec: Tuple,
                           _file_hash: str,
                           behaviour_noise: Optional[float] = None,
                           prune_spec: Tuple = (), handover_fp: str = "",
                           _handover=None, cost_columns: Tuple = (),
                           currency: str = "",
                           calendar_json: str = "") -> str:
    """Dashboards proposed from the log itself, as JSON (``"[]"`` if none).

    Takes ``_fact_table``'s own arguments rather than the table, so the key
    determines the result by construction: the suggestions name this
    filtered log's activities and attributes, and one served for another
    filter would propose widgets over things that are no longer there.

    Best-effort: a log the proposer cannot profile still gets a dashboard
    (the fixed starter), so a failure here must not take the view down.
    """
    from pm4py_ucm.algo.dashboards import suggest_dashboards

    try:
        table = _fact_table(log_bytes, log_kind, csv_columns, log_name,
                            filter_spec, _file_hash, behaviour_noise,
                            prune_spec, handover_fp, _handover,
                            cost_columns, currency, calendar_json)
        return _json.dumps(suggest_dashboards(table))
    except Exception:
        return "[]"


#: The heat-map palettes (``classic.HEAT_PALETTES``), as the Performance
#: overlay window names them, and how a caption describes the two that use
#: one ramp for every kind of metric.
_HEAT_PALETTE_LABELS = {
    "standard": "Standard (red, blue, brown)",
    "cvd": "Colour-deficiency safe (yellow to navy)",
    "grey": "Greyscale (grey to black)",
}
_HEAT_PALETTE_WORDS = {"cvd": "yellow to navy", "grey": "grey to black"}


def _heat_palette_now() -> str:
    """The heat-map palette in force: a preference of the person, kept
    for the session and saved with the project (not per log)."""
    pal = st.session_state.get("cfg_heat_palette", "standard")
    return pal if pal in _HEAT_PALETTE_LABELS else "standard"


def _heat_colour_words(node_metric, edge_metric, palette=None) -> str:
    """"red = time", "brown = cost", "blue = counts" — the ramps the
    heat-map's metrics colour with (``classic.heat_kind``), each named
    once, in the order shown. Under an alternative palette, its one ramp."""
    from pm4py_ucm.visualization.ucm.variants.classic import heat_kind
    palette = _heat_palette_now() if palette is None else palette
    if palette in _HEAT_PALETTE_WORDS:
        return _HEAT_PALETTE_WORDS[palette]
    words = {"time": "red = time", "cost": "brown = cost",
             "count": "blue = counts"}
    seen = []
    for m in (node_metric, edge_metric):
        if m:
            k = heat_kind(m)
            if k not in seen:
                seen.append(k)
    return ", ".join(words[k] for k in seen) or "blue = counts"


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _dashboard_html_cached(_table, specs_json: str, name: str,
                           renders: Tuple[Tuple[str, str], ...],
                           storage_key: str, read_only: bool,
                           theme: str,
                           model_svg: Tuple[Tuple[str, str], ...],
                           family_report: str = "",
                           filter_spec: Tuple = (),
                           suggestions_json: str = "[]",
                           behaviour_noise: Optional[float] = None,
                           handover_svg: str = "") -> str:
    """The dashboard artifact.

    ``_table`` is underscore-prefixed so Streamlit does not try to hash a
    FactTable of numpy buffers, which means the remaining arguments have to
    determine it: whatever the key does not capture, the cache will happily
    serve from a run with different data.

    ``storage_key`` is the log's file hash, so it identifies the *file* — not
    the filtered log the fact table is actually built from. ``filter_spec`` is
    therefore part of the key too. It was not, and the omission was masked
    only because ``model_svg`` happens to vary with the data as well (through
    the mined structure and the performer colours); a key should not depend on
    another argument's incidental correlation to be sound.

    ``behaviour_noise`` is in the key for the same reason: the table's
    behavioural-variant axis depends on the miner's noise threshold (see
    ``_fact_table``), and nothing else here does.
    """
    from pm4py_ucm.algo.dashboards import dashboard_html
    import json as _json

    return dashboard_html(
        _table,
        specs=_json.loads(specs_json),
        name=name,
        renders=dict(renders),
        storage_key=storage_key,
        read_only=read_only,
        # The island is inside an iframe: it can read the OS preference
        # but not Streamlit's own theme setting, so it has to be told
        # which one is actually on screen around it.
        theme=theme,
        # Both notations as inline SVG, for the session report's model
        # section (which the browser cannot render itself).
        model_svg=dict(model_svg),
        # The mined family's statistics report (empty when none), embedded
        # in the session report as a Family section.
        family_report=family_report or None,
        # The hand-over network for a pinned widget ("" when not mined).
        handover_svg=handover_svg or None,
        # Dashboards the page offers behind its Suggest button.
        suggestions=_json.loads(suggestions_json),
    )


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


def _view_heat_args():
    """The heat-map render kwargs (``heatmap`` / ``node_metric`` /
    ``edge_metric`` / ``heat_scope``) from the current sidebar overlay state,
    for the Family and Compare render helpers. Reads the sidebar globals
    defensively so it is safe before they are assigned."""
    g = globals()
    nodes = g.get("overlay_nodes") or ()
    edges = g.get("overlay_edges") or ()
    return dict(
        heatmap=bool(g.get("overlay_heatmap")),
        node_metric=nodes[0] if nodes else None,
        edge_metric=edges[0] if edges else None,
        heat_scope=g.get("overlay_heat_scope", "local"),
    )


def _model_heat_kwargs():
    """Heat-map kwargs for a *single-model* SVG render (``model_to_svg`` via
    :func:`_render_svg_cached`), from the sidebar overlay state. Shared by the
    Model view and the Dashboards pinned-model widget so a pinned model renders
    with the same heat-map as the Model view (the perf sub-lines already ride in
    the ``.jucm`` metadata; this carries the render-time colour/thickness).
    Reads the sidebar globals defensively."""
    g = globals()
    nodes = g.get("overlay_nodes") or ()
    edges = g.get("overlay_edges") or ()
    return dict(
        heatmap=bool(g.get("overlay_heatmap")),
        node_metric=nodes[0] if nodes else None,
        edge_metric=edges[0] if edges else None,
        heatmap_global=bool(g.get("overlay_heatmap_global")),
        heat_palette=_heat_palette_now(),
    )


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


#: The inline SVG viewer. Plain template (``__HEIGHT__`` / ``__SVG_B64__``
#: replaced at call time) rather than an f-string, so the CSS/JS braces need
#: no doubling. The diagram is sized in real pixels and the stage scrolls
#: (``overflow: auto``): the scrollbars therefore reflect the diagram's
#: actual size and grow / shrink as the diagram is zoomed — a plain CSS
#: ``transform: scale`` would leave the scrollbars stuck at the unzoomed
#: size. Ctrl/Cmd + wheel (which is also what a trackpad pinch sends) zooms
#: toward the cursor, as do the − / + / Fit buttons; dragging pans, and a
#: stub click scrolls to its plug-in.
#:
#: A PLAIN wheel must never be swallowed: it scrolls the stage and, at the
#: stage's end, goes on to the Streamlit page. The viewer is routinely as
#: tall as the window (the height slider goes to 1600 px), so a viewer that
#: swallows the plain wheel — as this one did up to 0.9.2, zooming on every
#: notch — leaves no wheel route to the rest of the diagram or to the
#: download row under it. Hence no ``preventDefault`` on a plain wheel the
#: stage can take, no ``overscroll-behavior: contain``, and ``touch-action:
#: pan-x pan-y`` rather than ``none`` so a finger can still scroll the page
#: through the viewer.
#:
#: Leaving the hand-off to the browser's own scroll chaining is not enough
#: (0.9.3–0.9.5): Chrome latches a wheel gesture to the scroller it starts
#: on, and once the stage reaches its end the rest of that gesture is
#: dropped, not chained — with the diagram a few pixels taller than the
#: stage, every gesture over it died at once and the page seemed stuck
#: (the built-in Chromium of the desktop app chains; desktop Chrome 158
#: does not). So the listener keeps the gesture's own running target for
#: the stage (Chrome scrolls smoothly, so ``scrollTop`` lags the ticks
#: already queued) and, for the part the stage cannot take, cancels the
#: event and scrolls the nearest scrollable ancestor of the iframe itself
#: — Streamlit's main section. ``tests/test_svg_viewer_scroll.py`` pins
#: all of it.
_SVG_VIEWER_TEMPLATE = r"""
<style>
  /* The host iframe (st.iframe) hardcodes scrolling — suppress the root's
     own scrollbars so ONLY #stage's inner ones show, never a useless outer
     pair. box-sizing keeps the 1px border inside width:100% so the stage
     never spills past the iframe and forces those outer bars. */
  html, body { margin: 0; height: 100%; overflow: hidden; }
  #wrap { position: relative; width: 100%; height: __HEIGHT__px; }
  #stage {
    position: relative; box-sizing: border-box;
    width: 100%; height: 100%; overflow: auto;
    border: 1px solid #e2dfd8; border-radius: 8px; background: #fff;
    cursor: grab; touch-action: pan-x pan-y;
  }
  /* Zoom controls: outside #stage so they do not scroll with the diagram;
     inset from the right so they clear the vertical scrollbar. */
  #tools { position: absolute; top: 8px; right: 26px; z-index: 30;
    display: flex; gap: 4px; opacity: .85; transition: opacity .15s; }
  #wrap:hover #tools, #tools:focus-within { opacity: 1; }
  #stage:focus-visible { outline: 2px solid #1e6b3a; outline-offset: -3px; }
  #canvas svg a:focus-visible { outline: 2px solid #1e6b3a; }
  #tools button { font: 600 13px/1 Arial, sans-serif; color: #4a453d;
    min-width: 28px; height: 26px; padding: 0 7px; cursor: pointer;
    background: #fff; border: 1px solid #cfc9bf; border-radius: 6px; }
  #tools button:hover { background: #f4f1ea; }
  #canvas { position: relative; width: max-content; }
  #canvas svg { display: block; user-select: none; max-width: none; }
  /* The hover box: the SVG's <title> text drawn by the viewer (the name
     in bold, a line's category in bold italic) instead of the browser's
     plain native tooltip. */
  #pm-tip { position: absolute; z-index: 40; display: none;
    pointer-events: none; max-width: 440px; padding: 6px 9px;
    background: #fffdf8; color: #1f1b16; border: 1px solid #cfc9bf;
    border-radius: 6px; box-shadow: 0 4px 14px rgba(0,0,0,.18);
    font: 11.5px/1.45 Arial, sans-serif; white-space: pre-wrap; }
  #pm-tip b.pm-name { font-size: 12.5px; }
  /* Hand-over network: one performer's in- and out-flow highlighted. */
  svg.pm-hl g.node:not(.pm-on), svg.pm-hl g.edge:not(.pm-on) {
    opacity: .12; }
  svg g.pm-perf { cursor: pointer; }
  #pm-hl-note { position: absolute; left: 8px; top: 8px; z-index: 30;
    display: none; padding: 4px 8px; background: #fffdf8;
    border: 1px solid #cfc9bf; border-radius: 6px; color: #4a453d;
    font: 12px/1.3 Arial, sans-serif; max-width: 70%; }
  #pm-tip i.pm-cat { font-weight: 700; }
  /* Dynamic-stub picker: a plug-in chooser shown at the click. */
  .pm-menu { position: absolute; z-index: 20; min-width: 180px;
    max-width: 320px; background: #fff; border: 1px solid #cfc9bf;
    border-radius: 8px; box-shadow: 0 6px 20px rgba(0,0,0,.18);
    overflow: hidden; font-family: Arial, sans-serif; }
  .pm-menu-head { padding: 6px 10px; font-size: 11px; font-weight: 700;
    color: #6b6459; background: #f4f1ea; border-bottom: 1px solid #e2dfd8;
    text-transform: uppercase; letter-spacing: .03em; }
  .pm-menu-item { padding: 7px 10px; cursor: pointer;
    border-bottom: 1px solid #f0ede6; }
  .pm-menu-item:last-child { border-bottom: none; }
  .pm-menu-item:hover { background: #f7f4ee; }
  .pm-menu-label { font-size: 13px; color: #202020; font-weight: 600; }
  .pm-menu-cond { font-size: 11px; color: #8a8478; margin-top: 2px;
    font-family: ui-monospace, Menlo, Consolas, monospace;
    white-space: pre-wrap; word-break: break-word; }
</style>
<div id="wrap">
  <div id="stage"><div id="canvas"></div></div>
  <div id="tools">
    <button id="zout" title="Zoom out (or Ctrl + wheel)">&minus;</button>
    <button id="zin" title="Zoom in (or Ctrl + wheel)">+</button>
    <button id="zfit" title="Fit the width">Fit</button>
  </div>
</div>
<script>
(() => {
  const stage = document.getElementById("stage");
  const canvas = document.getElementById("canvas");
  // Decode as UTF-8 so accented map names survive.
  const bytes = Uint8Array.from(atob("__SVG_B64__"), c => c.charCodeAt(0));
  canvas.innerHTML = new TextDecoder("utf-8").decode(bytes);
  const svg = canvas.querySelector("svg");
  if (!svg) return;
  // The picture's name, for a reader who cannot see it (docs/accessibility.md
  // A2, A6): the frame gets a language and a title, each top-level SVG a
  // role and a label, and the stage becomes a focusable, named region, so
  // the arrow keys scroll it as they scroll any region.
  const label = __LABEL_JSON__;
  document.documentElement.lang = "en";
  document.title = label;
  canvas.querySelectorAll("svg").forEach((s) => {
    if (s.parentElement.closest("svg")) return;
    s.setAttribute("role", "graphics-document");
    s.setAttribute("aria-label", label);
  });
  stage.tabIndex = 0;
  stage.setAttribute("role", "region");
  stage.setAttribute("aria-label", label
    + ". Arrow keys scroll, plus and minus zoom, zero fits the width.");
  // Natural size from the viewBox; drop the fixed pt width/height so the px
  // sizes set below drive the render and the scroll area.
  const vb = svg.viewBox && svg.viewBox.baseVal;
  const natW = (vb && vb.width) || parseFloat(svg.getAttribute("width")) || 100;
  const natH = (vb && vb.height) || parseFloat(svg.getAttribute("height")) || 100;
  const aspect = natW / natH;
  svg.removeAttribute("width"); svg.removeAttribute("height");
  let zoom = 1;                               // 1 == fit the width
  const MIN = 0.2, MAX = 12;
  const fitW = () => stage.clientWidth - 2;   // minus the 1px borders
  const applyZoom = () => {
    const w = fitW() * zoom;
    svg.style.width = w + "px";
    svg.style.height = (w / aspect) + "px";
  };
  const clampZoom = (z) => Math.min(MAX, Math.max(MIN, z));
  applyZoom();
  // A tall diagram grows a vertical scrollbar, which narrows clientWidth;
  // re-fit once so the width still fits and no phantom horizontal bar shows.
  setTimeout(() => { const w = fitW() * zoom;
    if (Math.abs(parseFloat(svg.style.width) - w) > 1) applyZoom(); }, 0);

  let menuEl = null;
  const closeMenu = () => { if (menuEl) { menuEl.remove(); menuEl = null; } };
  // Scroll a panel's top (near) to the top of the viewport.
  const panTo = (href) => {
    const t = svg.querySelector(href); if (!t) return;
    const tr = t.getBoundingClientRect(), sr = stage.getBoundingClientRect();
    stage.scrollTop += (tr.top - sr.top) - 10;
    stage.scrollLeft += (tr.left - sr.left) - 10;
  };
  // A dynamic stub links to a hidden <g id="pm-stub-menu-…"> carrying one
  // <g class="pm-binding" data-target/label/cond> per plug-in. Show them as
  // a picker at the click; choosing one scrolls to that plug-in's panel. The
  // menu lives in #canvas and is placed in content coordinates, so it scrolls
  // with the diagram.
  const showMenu = (menuHref, cx, cy) => {
    closeMenu();
    const menu = svg.querySelector(menuHref);
    if (!menu) return;
    const rows = menu.querySelectorAll(".pm-binding");
    if (!rows.length) return;
    const el = document.createElement("div");
    el.className = "pm-menu";
    const sr = stage.getBoundingClientRect();
    el.style.left = Math.max(4, cx - sr.left + stage.scrollLeft) + "px";
    el.style.top = Math.max(4, cy - sr.top + stage.scrollTop) + "px";
    const head = document.createElement("div");
    head.className = "pm-menu-head";
    const stub = menu.getAttribute("data-stub") || "";
    head.textContent = "Go to plug-in" + (stub ? ": " + stub : "");
    el.appendChild(head);
    rows.forEach((r) => {
      const item = document.createElement("div");
      item.className = "pm-menu-item";
      const lab = document.createElement("div");
      lab.className = "pm-menu-label";
      lab.textContent = r.getAttribute("data-label") || "plug-in";
      item.appendChild(lab);
      const cond = r.getAttribute("data-cond");
      if (cond) {
        const c = document.createElement("div");
        c.className = "pm-menu-cond";
        c.textContent = "[" + cond + "]";
        item.appendChild(c);
      }
      item.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const t = r.getAttribute("data-target");
        closeMenu();
        if (t) panTo(t);
      });
      el.appendChild(item);
    });
    canvas.appendChild(el);
    menuEl = el;
  };
  // Zoom about a point (cx, cy, in the stage's own viewport): resize the
  // diagram, then adjust the scroll offset so that point stays put.
  const zoomAt = (factor, cx, cy) => {
    closeMenu();
    const ox = cx + stage.scrollLeft, oy = cy + stage.scrollTop;
    const old = zoom;
    zoom = clampZoom(zoom * factor);
    applyZoom();
    const f = zoom / old;
    stage.scrollLeft = ox * f - cx;
    stage.scrollTop = oy * f - cy;
  };
  // Ctrl/Cmd + wheel (and a trackpad pinch, which arrives as ctrl+wheel)
  // zooms toward the cursor. A plain wheel scrolls the stage, and what the
  // stage cannot take is handed to the page by hand — see the template's
  // comment for why the browser's own chaining cannot be relied on.
  const pageScroller = () => {
    // The nearest scrollable ancestor of this iframe, in the parent
    // document (same-origin: st.iframe uses srcdoc). Null when none, or
    // when the parent is out of reach.
    try {
      let el = window.frameElement;
      while (el && (el = el.parentElement)) {
        const cs = el.ownerDocument.defaultView.getComputedStyle(el);
        if (/(auto|scroll)/.test(cs.overflowY)
            && el.scrollHeight > el.clientHeight) return el;
      }
    } catch (_) { /* cross-origin: nothing to forward to */ }
    return null;
  };
  // The gesture's running target for the stage: ticks arrive faster than
  // the smooth scroll moves scrollTop, so the live value under-reports
  // what is already queued. A pause longer than the browser's own gesture
  // latch resets it to the real position.
  let wheelTarget = 0, wheelAt = -1e9;
  stage.addEventListener("wheel", (e) => {
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      const r = stage.getBoundingClientRect();
      zoomAt(e.deltaY < 0 ? 1.1 : 1 / 1.1,
             e.clientX - r.left, e.clientY - r.top);
      return;
    }
    let dy = e.deltaY;
    if (!dy) return;
    if (e.deltaMode === 1) dy *= 16;
    else if (e.deltaMode === 2) dy *= stage.clientHeight;
    if (e.timeStamp - wheelAt > 300) wheelTarget = stage.scrollTop;
    wheelAt = e.timeStamp;
    const max = stage.scrollHeight - stage.clientHeight;
    const next = Math.min(max, Math.max(0, wheelTarget + dy));
    const taken = next - wheelTarget, rest = dy - taken;
    wheelTarget = next;
    if (Math.abs(rest) < 1) return;        // the stage takes it all
    const page = pageScroller();
    if (!page) return;                     // nothing to hand it to
    e.preventDefault();
    if (taken) stage.scrollTop = next;
    page.scrollBy(0, rest);
  }, { passive: false });
  // The buttons zoom about the centre of what is showing.
  const zoomCentre = (factor) =>
    zoomAt(factor, stage.clientWidth / 2, stage.clientHeight / 2);
  document.getElementById("zin").addEventListener(
    "click", () => zoomCentre(1.25));
  document.getElementById("zout").addEventListener(
    "click", () => zoomCentre(1 / 1.25));
  document.getElementById("zfit").addEventListener("click", () => {
    closeMenu(); zoom = 1; applyZoom();
    stage.scrollLeft = 0; stage.scrollTop = 0;
  });
  // The same three from the keyboard, while the stage has the focus.
  stage.addEventListener("keydown", (e) => {
    if (e.target !== stage || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "+" || e.key === "=") zoomCentre(1.25);
    else if (e.key === "-") zoomCentre(1 / 1.25);
    else if (e.key === "0") document.getElementById("zfit").click();
    else return;
    e.preventDefault();
  });
  // Hover text, styled: every <title> graphviz left in the SVG becomes a
  // data attribute on its element and a box the viewer draws itself —
  // first line (the name) bold, a line's "category:" bold italic — so a
  // reader gets more than the browser's plain tooltip. The downloaded
  // SVG keeps the <title>s; this only touches the viewer's copy.
  const tip = document.createElement("div");
  tip.id = "pm-tip";
  wrap.appendChild(tip);
  const escHtml = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
  svg.querySelectorAll("title").forEach((t) => {
    const host = t.parentElement;
    if (host && t.textContent.trim()) {
      host.dataset.pmTip = t.textContent;
      // A link keeps a name once its <title> is gone (the first line).
      const link = host.closest("a") || host.querySelector("a");
      if (link && !link.getAttribute("aria-label")) {
        link.setAttribute("role", "link");      // an SVG <a> needs it said
        link.setAttribute("aria-label", t.textContent.trim().split("\n")[0]);
      }
    }
    t.remove();
  });
  const tipHtml = (text) => {
    const lines = text.split("\n");
    if (lines.length === 1) return escHtml(lines[0]);
    return lines.map((l, i) => {
      if (i === 0) return '<b class="pm-name">' + escHtml(l) + "</b>";
      const m = /^([^:]{1,40}):\s(.*)$/.exec(l);
      return m ? '<i class="pm-cat">' + escHtml(m[1]) + ":</i> " + escHtml(m[2])
               : escHtml(l);
    }).join("\n");
  };
  let tipHost = null;
  stage.addEventListener("mousemove", (e) => {
    const host = e.target.closest ? e.target.closest("[data-pm-tip]") : null;
    if (!host) { tip.style.display = "none"; tipHost = null; return; }
    if (host !== tipHost) { tip.innerHTML = tipHtml(host.dataset.pmTip); tipHost = host; }
    const r = wrap.getBoundingClientRect();
    tip.style.display = "block";
    let x = e.clientX - r.left + 14, y = e.clientY - r.top + 16;
    if (x + tip.offsetWidth > r.width - 8) x = Math.max(4, e.clientX - r.left - tip.offsetWidth - 10);
    if (y + tip.offsetHeight > r.height - 8) y = Math.max(4, e.clientY - r.top - tip.offsetHeight - 10);
    tip.style.left = x + "px"; tip.style.top = y + "px";
  });
  stage.addEventListener("mouseleave", () => { tip.style.display = "none"; tipHost = null; });
  // The same box for the keyboard: an element that takes the focus (a
  // stub link) shows its explanation beside it.
  stage.addEventListener("focusin", (e) => {
    const el = e.target.closest ? e.target : null;
    const host = el && (el.closest("[data-pm-tip]")
                        || el.querySelector("[data-pm-tip]"));
    if (!host) { tip.style.display = "none"; tipHost = null; return; }
    tip.innerHTML = tipHtml(host.dataset.pmTip); tipHost = host;
    const r = wrap.getBoundingClientRect(), b = el.getBoundingClientRect();
    tip.style.display = "block";
    tip.style.left = Math.max(4, Math.min(b.left - r.left,
      r.width - tip.offsetWidth - 8)) + "px";
    tip.style.top = Math.max(4, Math.min(b.bottom - r.top + 6,
      r.height - tip.offsetHeight - 8)) + "px";
  });
  stage.addEventListener("focusout", () => { tip.style.display = "none"; tipHost = null; });
  // Drag pans by scrolling — so the native scrollbars and the drag agree.
  // Mouse / pen only: a finger pans natively (touch-action: pan-x pan-y),
  // which also lets it scroll the page past the viewer.
  let drag = false, px = 0, py = 0, moved = 0;
  stage.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "touch") return;
    if (e.target.closest && e.target.closest(".pm-menu")) return;
    closeMenu();
    drag = true; moved = 0; px = e.clientX; py = e.clientY;
    stage.setPointerCapture(e.pointerId); stage.style.cursor = "grabbing";
  });
  stage.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - px, dy = e.clientY - py;
    moved += Math.abs(dx) + Math.abs(dy);
    stage.scrollLeft -= dx; stage.scrollTop -= dy;
    px = e.clientX; py = e.clientY;
  });
  const stop = () => { drag = false; stage.style.cursor = "grab"; };
  stage.addEventListener("pointerup", stop);
  stage.addEventListener("pointerleave", stop);
  stage.addEventListener("pointercancel", stop);
  // A hand-over network (nodes linked #pm-performer-<name>): a click on a
  // performer dims every node and edge not in its in- or out-flow; a click
  // on it again, or on the background, shows everything.
  let hlId = null;
  const hlNote = document.createElement("div");
  hlNote.id = "pm-hl-note";
  wrap.appendChild(hlNote);
  const highlight = (id, name) => {
    if (!svg.querySelector(".pm-perf")) return;
    if (id === hlId) id = null;
    hlId = id;
    svg.querySelectorAll(".pm-on").forEach((el) => el.classList.remove("pm-on"));
    svg.classList.toggle("pm-hl", !!id);
    hlNote.style.display = id ? "block" : "none";
    if (!id) return;
    let outs = 0, ins = 0;
    svg.querySelectorAll("g.edge").forEach((ed) => {
      const c = ed.classList;
      const out = c.contains("pm-from-" + id), inn = c.contains("pm-to-" + id);
      if (!out && !inn) return;
      c.add("pm-on"); outs += out ? 1 : 0; ins += inn ? 1 : 0;
      ed.classList.forEach((k) => {
        const m = /^pm-(?:from|to)-(p\d+)$/.exec(k);
        if (m) { const n = svg.querySelector("g.pm-" + m[1]);
                 if (n) n.classList.add("pm-on"); }
      });
    });
    const self = svg.querySelector("g.pm-" + id);
    if (self) self.classList.add("pm-on");
    let who = name || "";
    try { who = decodeURIComponent(who); } catch (_) {}
    const n = (k) => k + " performer" + (k === 1 ? "" : "s");
    hlNote.textContent = who + " hands work to " + n(outs)
      + " and receives it from " + n(ins)
      + " · click it again, or the background, to show all";
  };
  // Click a stub / sub-process to navigate. graphviz emits an SVG anchor; a
  // static stub links #pm-map-N (scroll to that panel), a dynamic stub links
  // #pm-stub-menu-N (open the plug-in picker). Suppressed after a drag so
  // panning never triggers a jump. Drag-start calls setPointerCapture(stage),
  // which retargets the click to #stage — so resolve the node by coordinates.
  stage.addEventListener("click", (e) => {
    if (moved > 6) return;
    const hit = document.elementFromPoint(e.clientX, e.clientY) || e.target;
    if (hit && hit.closest && hit.closest(".pm-menu")) return;
    const a = hit && hit.closest ? hit.closest("a") : null;
    if (!a) { highlight(null); return; }
    const href = a.getAttribute("xlink:href") || a.getAttribute("href") || "";
    if (href.startsWith("#pm-performer-")) {
      e.preventDefault();
      const node = a.closest("g.node");
      const m = node && /(?:^|\s)pm-(p\d+)(?:\s|$)/.exec(node.getAttribute("class") || "");
      highlight(m ? m[1] : null, href.slice(14));
    } else if (href.startsWith("#pm-stub-menu-")) {
      e.preventDefault();
      showMenu(href, e.clientX, e.clientY);
    } else if (href.startsWith("#pm-map-")) {
      e.preventDefault();
      panTo(href);
    }
  });
  window.addEventListener("resize", applyZoom);
})();
</script>"""


def _svg_viewer(svg: str, *, height: int = 620, key: str = "svgview",
                resizable: bool = True,
                label: str = "Process model diagram") -> None:
    """Show an SVG model inline with scrollbars, zoom and drag-to-pan.

    SVG is the on-screen default: it stays crisp at any zoom and its text
    is selectable. It is embedded through ``st.iframe`` (Streamlit's
    markdown sanitiser strips raw ``<svg>``) and carried base64-encoded so
    nothing in the diagram — a stray ``</script>`` in a label, a non-ASCII
    map name — can break the surrounding HTML. The SVG fits the width on
    load; Ctrl/Cmd + wheel or the − / + / Fit buttons zoom, dragging pans,
    and the stage scrolls, so the scrollbars track the zoomed diagram's real
    size. A plain wheel scrolls the stage and then the page (see
    :data:`_SVG_VIEWER_TEMPLATE` for why it must).

    ``label`` names the picture for assistive technology (the frame's
    title, the SVG's and the scrollable region's label): say what it shows.

    ``resizable`` adds a slim height control so the viewer window can be made
    taller or shorter. The chosen height persists (keyed on ``key``) so it
    survives the reruns a plain drag-resize of the ``st.iframe`` would lose —
    Streamlit re-applies the iframe's fixed height on every rerun.
    """
    if resizable:
        height = st.slider(
            "Diagram height (px)", min_value=320, max_value=1600,
            value=height, step=40, key=f"{key}_height",
            help="Resize the diagram window vertically. The choice sticks "
                 "for this view.")
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    _embed_html(
        _SVG_VIEWER_TEMPLATE
        .replace("__HEIGHT__", str(height))
        .replace("__LABEL_JSON__", _json.dumps(str(label)).replace("</", "<\\/"))
        .replace("__SVG_B64__", b64),
        height=height + 6,
    )


class _ProgressUI:
    """A ``progress_callback(stage, done, total)`` that shows a fraction and
    a remaining-time estimate in an ``st.status`` container's label.

    The long pipeline loops (case replay, per-cell family mining, umbrella
    replay, family statistics) accept this callback and fire it with known
    totals, so the label reads ``stage — done/total · about … left`` rather
    than a bare spinner. Repaints are throttled to ~3/second — every update
    is a websocket message, and unthrottled per-item updates would slow down
    the very work being measured.

    It updates the status *label* rather than drawing a ``st.progress`` bar
    on purpose: these callbacks fire inside ``@st.cache_data`` miners
    (``_mine`` / ``_synthesize`` / ``_mine_family``), and creating a child
    element on the caller's ``st.status`` block is recorded for cache replay
    and then fails on a cache hit (``CacheReplayClosureError`` — the external
    block no longer exists). ``status.update(label=…)`` mutates the status
    itself and replays safely, the same way ``_phase`` does. Pass instances
    in under a leading-underscore parameter so they stay out of the cache
    keys (same convention as ``_status``)."""

    def __init__(self, container) -> None:
        self._container = container
        self._stage: Optional[str] = None
        self._t0 = 0.0
        self._last_paint = 0.0

    def __call__(self, stage: str, done: int, total: int) -> None:
        import time as _time
        now = _time.time()
        if stage != self._stage:
            self._stage, self._t0 = stage, now
            self._last_paint = 0.0
        if done < total and now - self._last_paint < 0.35:
            return
        self._last_paint = now
        pct = int(round(100 * (done / total))) if total else 100
        text = f"{stage} — {done:,}/{total:,} ({pct}%)"
        if 0 < done < total:
            elapsed = now - self._t0
            remaining = elapsed * (total - done) / done
            text += f" · about {_fmt_duration_s(remaining)} left"
        # Update the status LABEL (replay-safe); do NOT create a child
        # element on the caller's st.status block — see the class docstring.
        self._container.update(label=text)


def _fmt_cost_v(value, currency: str = "") -> str:
    """A cost figure for Streamlit tables: two decimals, separators, the
    currency label after it; an em dash for a missing value."""
    from pm4py_ucm.algo.cost import format_cost
    if value is None or pd.isna(value):
        return "—"
    return format_cost(float(value), currency)


def _fmt_duration_s(seconds) -> str:
    """Humanized duration for Streamlit tables (mirrors the report)."""
    if seconds is None or pd.isna(seconds):
        return "—"
    s = abs(float(seconds))
    sign = "-" if seconds < 0 else ""
    if s < 60:
        return f"{sign}{s:.0f}s"
    if s < 3600:
        return f"{sign}{s / 60:.1f}m"
    if s < 86400:
        return f"{sign}{s / 3600:.1f}h"
    days = s / 86400
    if days >= 500:
        return f"{sign}{days / 365.25:.1f}y"
    return f"{sign}{days:.0f}d" if days >= 100 else f"{sign}{days:.1f}d"


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

# The rail is this app's primary navigation, not an optional settings
# drawer — it must never open collapsed, whatever the viewport.
#: Set while the package version is a pre-release (0.10.0a1, …): the app
#: then says so in the tab title, in the rail and at the top of the page.
_PRERELEASE = _prerelease_kind(getattr(pm4py_ucm, "__version__", ""))
st.set_page_config(
    page_title="PM4Py-UCM" + (" (pre-release)" if _PRERELEASE else ""),
    page_icon=str(_LOGO_PATH) if _LOGO_PATH.is_file() else None,
    layout="wide", initial_sidebar_state="expanded",
)

# Which theme Streamlit is actually rendering. Asking Streamlit beats
# reading the OS preference: the app can be set to dark on a light
# machine (or pinned in config.toml), and then the OS is the wrong
# answer. Guarded because st.context.theme is young API surface — a
# missing attribute must not take the app down, and light is what the
# design specifies.
def _active_theme() -> str:
    try:
        t = getattr(st.context, "theme", None)
        if t is not None and getattr(t, "type", None) in ("light", "dark"):
            return t.type
    except Exception:
        pass
    return "light"


_theme = _active_theme()
_dark = _theme == "dark"

# The workspace shell's paper/garnet surface, applied to Streamlit's own
# chrome. Only tokens and spacing — no structural overrides, which are
# what break on a Streamlit upgrade. The rail is the real sidebar; the
# view list below is the rail's VIEWS section.
#
# The tokens FOLLOW the active theme rather than forcing the light ones.
# Forcing them is not a cosmetic slip: Streamlit keeps its near-white
# text in dark mode, so a hard-coded paper background renders white text
# on white — 1.01:1, invisible. Every surface set here has to move with
# the theme that owns the text on top of it.
_TOKENS_LIGHT = """
        --pm-paper:#faf9f7; --pm-rail:#f1efeb; --pm-border:#e2dfd8;
        --pm-ink:#1c1b1a; --pm-muted:#6b665e; --pm-faint:#6e6960;
        --pm-garnet:#8f001a; --pm-garnet-hover:#6e0014;
        --pm-card:#ffffff; --pm-chip-bg:#f3e6e8; --pm-chip-fg:#8f001a;
        --pm-chip-n-bg:#efece7; --pm-chip-n-fg:#57534b;
        --pm-hover:#e9e6e0;
        --pm-a:#145a32; --pm-b:#c2680a;
        --pm-view-bg:#e3f1e7; --pm-view-fg:#1e6b3a; --pm-view-bd:#2e8b57;
        --pm-pre-bg:#fff4d6; --pm-pre-fg:#6b4200; --pm-pre-bd:#e0a800;
        --pm-guide-bg:#ffcf33; --pm-guide-fg:#3d2a00; --pm-guide-bd:#d9a400;
        --pm-guide-hover:#ffd95c;
        --pm-tut-bg:#f5effc; --pm-tut-mid:#e4d6f5; --pm-tut-fg:#4a2380;
        --pm-tut-bd:#6b36a8; --pm-tut-fill:#6b36a8; --pm-tut-on:#ffffff;
"""
# Garnet lifts to #ff6b81 on dark for the same reason it does in the
# island: #8f001a on a dark surface is 1.6:1.
_TOKENS_DARK = """
        --pm-paper:#14161b; --pm-rail:#1b1e24; --pm-border:#333842;
        --pm-ink:#f0eee9; --pm-muted:#a5a099; --pm-faint:#837e77;
        --pm-garnet:#ff6b81; --pm-garnet-hover:#ff8a9c;
        --pm-card:#1f232b; --pm-chip-bg:#3a1f26; --pm-chip-fg:#ff8095;
        --pm-chip-n-bg:#2a2f39; --pm-chip-n-fg:#c9c4bb;
        --pm-hover:#2a2f39;
        --pm-a:#5fcf8a; --pm-b:#f0a050;
        --pm-view-bg:#1c3a29; --pm-view-fg:#7fdca0; --pm-view-bd:#3fa66a;
        --pm-pre-bg:#33270b; --pm-pre-fg:#ffd27a; --pm-pre-bd:#a77a12;
        --pm-guide-bg:#f2c230; --pm-guide-fg:#1f1600; --pm-guide-bd:#ffd95c;
        --pm-guide-hover:#ffd95c;
        --pm-tut-bg:#2a1f3d; --pm-tut-mid:#3b2a5a; --pm-tut-fg:#d9c2ff;
        --pm-tut-bd:#b58cf0; --pm-tut-fill:#b58cf0; --pm-tut-on:#1a0f2e;
"""

st.markdown(
    """
    <style>
      :root {"""
    + (_TOKENS_DARK if _dark else _TOKENS_LIGHT)
    + """
      }
      .stApp { background: var(--pm-paper); }
      [class*="st-key-guide_here_"] [data-testid="stExpander"] details {
        border-left: 4px solid var(--pm-guide-bd, #d9a400);
      }
      [class*="st-key-guide_here_"] [data-testid="stExpander"] summary p {
        font-weight: 600;
      }
      section[data-testid="stSidebar"] {
        background: var(--pm-rail);
        border-right: 1px solid var(--pm-border);
      }
      /* The rail's buttons (Rename activities…, Log columns…,
         Split by attribute…) read like its expander headers: icon and
         text on the left, not centred. */
      /* Any depth: a button with help= sits inside Streamlit's tooltip
         wrapper (stTooltipHoverTarget), which ``.stButton > button`` missed,
         and the label is laid out by the button's inner div. */
      section[data-testid="stSidebar"] .stButton button,
      section[data-testid="stSidebar"] .stButton button > div {
        justify-content: flex-start;
        text-align: left;
      }
      section[data-testid="stSidebar"] h1,
      section[data-testid="stSidebar"] h2,
      section[data-testid="stSidebar"] h3 {
        font-family: Georgia, "Times New Roman", serif;
        font-size: 14px !important; font-weight: 600;
      }
      .pm-brand {
        font-family: Georgia, "Times New Roman", serif;
        font-weight: 700; font-size: 14px; color: var(--pm-ink);
      }
      .pm-brand a { color: inherit; text-decoration: none; }
      .pm-brand a:hover { text-decoration: underline; }
      .pm-brand span {
        font-family: ui-monospace, Menlo, Consolas, monospace;
        font-size: 10px; color: var(--pm-muted); margin-left: 6px;
      }
      .pm-brand span a { color: var(--pm-muted); }
      /* Streamlit draws a caption at 60 % of the text colour, 3.6 : 1 on
         the page. The app's own muted grey is the lightest that passes. */
      [data-testid="stCaptionContainer"],
      [data-testid="stCaptionContainer"] p,
      [data-testid="stCaptionContainer"] li {
        color: var(--pm-muted) !important; opacity: 1 !important;
      }
      .pm-byline {
        font-size: 10.5px; color: var(--pm-muted); margin: 3px 0 2px;
        text-align: center;
      }
      .pm-byline a { color: var(--pm-muted); text-decoration: none; }
      /* The foot of the rail: small, but in the secondary ink and with
         underlined links, so it passes the contrast minimum (the muted
         grey of the byline does not, docs/accessibility.md A1). */
      .pm-foot {
        font-size: 11px; line-height: 1.5; color: var(--pm-chip-n-fg);
        text-align: center; margin: 14px 0 4px;
      }
      .pm-foot a { color: var(--pm-chip-n-fg); text-decoration: underline; }
      /* Pre-release label (rail badge and top-of-page strip): amber, in
         both themes, so it never reads as an error or as the green of
         navigation. */
      .pm-pre {
        display:inline-block; font-size:10.5px; font-weight:700;
        letter-spacing:.05em; text-transform:uppercase;
        color:var(--pm-pre-fg); background:var(--pm-pre-bg);
        border:1px solid var(--pm-pre-bd);
        border-radius:10px; padding:1px 8px; margin:2px auto 4px;
      }
      .pm-pre-strip {
        font-size:13px; color:var(--pm-pre-fg); background:var(--pm-pre-bg);
        border:1px solid var(--pm-pre-bd); border-radius:8px;
        padding:4px 12px; margin:0 0 6px;
      }
      .pm-pre-strip a { color:var(--pm-pre-fg); font-weight:600;
                        text-decoration:underline; }
      .pm-byline a:hover {
        text-decoration: underline; color: var(--pm-ink);
      }
      /* Log card — the rail's persistent "what am I looking at". */
      .pm-log {
        background:var(--pm-card); border:1px solid var(--pm-border);
        border-radius:8px; padding:11px 12px; margin:8px 0 14px;
      }
      .pm-log__name { font-weight:600; font-size:12px; color:var(--pm-ink);
        word-break:break-all; }
      .pm-log__meta { font-family: ui-monospace, Menlo, Consolas, monospace;
        font-size:10.5px; color:var(--pm-muted); margin-top:2px; }
      .pm-log__chips { margin-top:6px; display:flex; gap:4px; flex-wrap:wrap; }
      .pm-log__chip {
        font-family: ui-monospace, Menlo, Consolas, monospace;
        font-size:9.5px; border-radius:12px; padding:1px 7px;
        background:var(--pm-chip-bg); color:var(--pm-chip-fg);
      }
      .pm-log__chip--n {
        background:var(--pm-chip-n-bg); color:var(--pm-chip-n-fg);
      }
      .pm-log__chip--flt { background:#fde8e8; color:#b42318; }
      /* The table-mapping fallback panel, while a mapping is applied (#191). */
      .st-key-csv_panel_hidden { display: none !important; }
      /* On a phone Streamlit stacks a row's columns, and the toolbar became
         four full-width rows above the diagram (#269). Its buttons are
         icons at that width: they fit on one row. */
      @media (max-width: 640px) {
        .st-key-model_toolbar [data-testid="stHorizontalBlock"] {
          flex-wrap: nowrap !important; gap: 6px;
        }
        .st-key-model_toolbar [data-testid="stColumn"] {
          min-width: 0 !important; width: auto !important;
          flex: 0 1 auto !important;
        }
        .st-key-model_toolbar [data-testid="stColumn"]:first-child {
          flex: 1 1 auto !important;
        }
        .st-key-model_toolbar [data-testid="stColumn"]:nth-child(3) {
          display: none;
        }
      }
      /* The Model toolbar (#197): when it is narrow (a narrow window, or the
         rail open on a laptop), its buttons keep their icons and drop their
         words, which would otherwise wrap one letter per line. The words
         are hidden from sight only (#260): taken out of the layout and
         clipped to a pixel, they still name the button for a screen
         reader, which display:none did not. */
      .st-key-model_toolbar { container-type: inline-size; }
      .st-key-model_toolbar button p { white-space: nowrap; }
      @container (max-width: 760px) {
        .st-key-model_toolbar button { position: relative; }
        .st-key-model_toolbar button [data-testid="stMarkdownContainer"] {
          position: absolute; width: 1px; height: 1px; margin: -1px;
          padding: 0; overflow: hidden; clip-path: inset(50%);
          white-space: nowrap; border: 0;
        }
      }
      .pm-log--empty .pm-log__name { color:var(--pm-muted); font-weight:500; }

      .pm-viewhead {
        font-family: Georgia, "Times New Roman", serif;
        font-weight:600; font-size:14px; color:var(--pm-ink);
        border-bottom:1px solid var(--pm-border);
        padding-bottom:8px; margin-bottom:12px;
      }
      /* The rail's view list: radio rendered as the design's rows. */
      section[data-testid="stSidebar"] div[role="radiogroup"] > label {
        border-radius:7px; padding:3px 8px; margin-bottom:1px;
      }
      section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        background:var(--pm-hover);
      }
      section[data-testid="stSidebar"] div[role="radiogroup"] input:checked
        + div { font-weight:600; }
      div[data-testid="stSidebarUserContent"] { padding-top: 10px; }
      /* Reclaim the dead band at the top of the main area: the brand and
         identity live in the rail, so there is no main-area title and
         Streamlit's default top padding leaves a big gap below the header.
         Lift the content to sit just under the (fixed, 60px) header —
         which is left intact so its menu / Deploy / sidebar toggle stay
         reachable. */
      [data-testid="stMainBlockContainer"], .block-container {
        padding-top: 4rem !important;
      }
      /* The dashboards bridge is an invisible transport (a zero-height
         component), but Streamlit still lays out its element container and the
         vertical-block gap around it, leaving a dead strip at the top of every
         view. Collapse the container entirely — a display:none iframe still
         loads, runs its script, and exchanges postMessages, so the bridge keeps
         working while taking no space. */
      [data-testid="stElementContainer"]:has(
        iframe[src*="ucm_dashboards_bridge"]),
      [data-testid="stElementContainer"]:has(
        iframe[src*="ucm_recent_bridge"]),
      [data-testid="stElementContainer"]:has(
        iframe[src*="ucm_tutorial_bridge"]) { display: none !important; }
      /* Each bridge is a fragment (#282), which Streamlit lays out as a
         block of its own around that container: an empty block, and one
         more gap, unless it goes too. The child steps keep the rule from
         reaching any block further out. */
      [data-testid="stLayoutWrapper"]:has(
        > [data-testid="stVerticalBlock"]
        > [data-testid="stElementContainer"]
          iframe[src*="ucm_dashboards_bridge"]),
      [data-testid="stLayoutWrapper"]:has(
        > [data-testid="stVerticalBlock"]
        > [data-testid="stElementContainer"]
          iframe[src*="ucm_recent_bridge"]),
      [data-testid="stLayoutWrapper"]:has(
        > [data-testid="stVerticalBlock"]
        > [data-testid="stElementContainer"]
          iframe[src*="ucm_tutorial_bridge"]) { display: none !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

# Show the ACTUAL running package version (not the latest GitHub
# release): the deployment imports the checkout's ``pm4py_ucm``, so this
# reflects exactly what is executing — and surfaces immediately if the
# environment ever serves a stale build. Links to that version's release
# notes (the version constant is bumped in the release commit, so the
# ``v<version>`` tag exists for any published version).
_version = getattr(pm4py_ucm, "__version__", "unknown")
_version_text = (
    f"Running [pm4py-ucm {_version}]"
    "(https://github.com/ProcessMining-uOttawa/pm4py-ucm/releases/tag/"
    f"v{_version})"
)

# Project save/share/resume (web/sessions/, on sys.path for the app). Guarded
# so a packaging hiccup disables Save/Load rather than breaking the app.
try:
    import sessions as _sessions
    _SESSIONS_OK = True
except Exception:  # pragma: no cover
    _sessions = None
    _SESSIONS_OK = False

# The dashboards bridge (web/dashboards_bridge/): a bidirectional component that
# reads the Dashboards island's localStorage back to Python (to fold into a
# saved project) and writes a restored registry back on resume. Guarded on its
# own — if it fails to load, Save/Load still works, just without dashboards.
try:
    from dashboards_bridge import sync_dashboards as _sync_dashboards
    _BRIDGE_OK = _SESSIONS_OK
except Exception:  # pragma: no cover
    _sync_dashboards = None
    _BRIDGE_OK = False

# Recent projects kept in this browser (web/recent_bridge/, #188): the Open…
# window lists them. Guarded like the dashboards bridge.
try:
    import recent_bridge as _recent
    _RECENT_OK = _SESSIONS_OK
except Exception:  # pragma: no cover
    _recent = None
    _RECENT_OK = False


# The tutorial's progress kept in this browser (web/tutorial_bridge/, #299).
# Guarded on its own: without it the tutorial works, for the session.
try:
    import tutorial_bridge as _tutbridge
    _TUTBRIDGE_OK = True
except Exception:  # pragma: no cover
    _tutbridge = None
    _TUTBRIDGE_OK = False


def _remember_saved(*args) -> None:
    """A project download's callback: the project of the open log was
    saved (the tutorial's *Save the project*), then as below."""
    st.session_state["_tut_saved_hash"] = st.session_state.get("log_hash")
    _remember_project(*args)


def _remember_project(settings: bytes, title: str, log_name: str,
                      log_sha: str, bundle: bool = False) -> None:
    """Queue a project's settings for the browser's Recent list; the bridge
    writes it on its next render (it also serves as a download callback).
    Also notes what was saved, for 🧭 Next steps (#194)."""
    st.session_state["_guide_saved_fp"] = st.session_state.get(
        "_guide_cfg_fp")
    st.session_state["_guide_ever_saved"] = True
    if not _RECENT_OK:
        return
    import datetime as _dt
    st.session_state["recent_add"] = _recent.entry(
        uuid.uuid4().hex, title, log_name, log_sha or "",
        settings.decode("utf-8", errors="replace"),
        _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="minutes"),
        bundle)


# Why the two bridges are fragments (#282). A bridge answers from the browser
# a moment after it is drawn, and the answer asks for a rerun. Asked of the
# whole app, that request stops a run that has just been requested and has
# not started (Streamlit's fast reruns: the newer request replaces the
# older one), and a click sent in the same instant is lost with it: its
# callback never runs. This happened about once in ten page loads in WebKit,
# whose frames mount late, for a sample clicked as soon as the start page
# showed. A fragment's request is queued behind a pending run instead, and
# nothing here needs the whole app to run again: both bridges keep what
# they learn in the session, read by the windows when they open.
#
# That leaves the browser's side: Streamlit's page merges a click and an
# answer made in the same tick into ONE request, the fragment's, so the
# click's callback runs and the app does not. Two guards: a bridge with
# nothing to say sends nothing (``have``; a new browser sends none at all),
# and a fragment that finds a log waiting to open asks for the app.
#: Set while the app itself is drawing the bridges (not a fragment's run).
_BRIDGES_INLINE = "_bridges_inline"


@st.fragment
def _run_recent_bridge() -> None:
    """Render the invisible Recent bridge: write a queued entry or clear the
    list once, and keep ``recent_items`` (newest first) for the window."""
    ss = st.session_state
    add, clear = ss.get("recent_add"), ss.get("recent_clear", "")
    value = _recent.sync_recent(add=add, clear_token=clear,
                                have=bool(ss.get("recent_items")))
    if not ss.get(_BRIDGES_INLINE) and ss.get("_opening"):
        st.rerun()      # a click came in with the bridge's answer: see above
    if isinstance(value, dict):
        ss["recent_items"] = _recent.items(value)
        if add and value.get("applied") == add["id"]:
            ss.pop("recent_add", None)
        if clear and value.get("cleared") == clear:
            ss.pop("recent_clear", None)


#: The text of a progress file waiting to be taken in by the tutorial (from
#: a project being opened), and whether this browser's copy was read.
_TUT_PENDING, _TUT_BROWSER_READ = "_tut_pending", "_tut_browser_read"


def _tut_bridge_rev(save: str, clear: str) -> Dict[str, Any]:
    """The order of this session's bridge renders: its id, and a number
    that grows whenever what is to be kept (or cleared) changes."""
    ss = st.session_state
    sid = ss.setdefault("_tut_sid", uuid.uuid4().hex[:12])
    mark = hashlib.sha256(f"{clear}|{save}".encode("utf-8")).hexdigest()
    if ss.get("_tut_rev_for") != mark:
        ss["_tut_rev_for"] = mark
        ss["_tut_rev"] = int(ss.get("_tut_rev") or 0) + 1
    return {"session": sid, "seq": int(ss.get("_tut_rev") or 0)}


def _tut_other_tab_reset(value) -> bool:
    """A reset made in another tab of this browser (the bridge says so):
    this session forgets its progress too, once per reset. Without that,
    the next thing done here would write the reset progress back."""
    ss = st.session_state
    token = _tutbridge.reset_token(value)
    if not token or token in (ss.get("_tut_reset_ack"), ss.get("_tut_clear")):
        return False
    ss["_tut_reset_ack"] = token
    ss["_tut"] = _tut.new_state()
    for k in ("_tut_just_done", "_tut_loaded", "tut_name"):
        ss.pop(k, None)
    ss["_tut_upload_n"] = int(ss.get("_tut_upload_n") or 0) + 1
    return True


@st.fragment
def _run_tutorial_bridge() -> None:
    """Render the invisible tutorial bridge (#299): the browser keeps a
    copy of the learner's progress, read back once after a page load. A
    fragment for the reason given above; the progress it reads goes into
    the session at once, and shows at the app's next run."""
    ss = st.session_state
    s = ss.get("_tut")
    save = _tut.dump(s).decode("ascii") if _tut.has_progress(s) else ""
    value = _tutbridge.sync_progress(
        save=save, clear_token=ss.get("_tut_clear", ""),
        have=bool(ss.get(_TUT_BROWSER_READ)),
        reset_ack=ss.get("_tut_reset_ack", ""),
        **_tut_bridge_rev(save, ss.get("_tut_clear", "")))
    if not ss.get(_BRIDGES_INLINE) and ss.get("_opening"):
        st.rerun()      # a click came in with the bridge's answer: see above
    if _tut_other_tab_reset(value):
        if not ss.get(_BRIDGES_INLINE):
            st.rerun()                  # the button and the strip follow
        return
    stored = _tutbridge.text(value)
    if stored and not ss.get(_TUT_BROWSER_READ):
        ss[_TUT_BROWSER_READ] = True
        try:
            other = _tut.load(stored.encode("ascii"))
        except (ValueError, UnicodeError):
            return                      # damaged: the next write replaces it
        if "_tut" not in ss:
            ss["_tut"] = _tut.new_state()
        _tut.adopt(ss["_tut"], other, own=True)


def _accept_log_bytes(name: str, payload: bytes) -> None:
    new_hash = hashlib.sha256(payload).hexdigest()[:16]
    if new_hash == st.session_state.get("log_hash"):
        return
    # Loading a different log retires the project that was resumed earlier,
    # but Streamlit's file_uploader keeps its file attached until the widget
    # is rebuilt — so the "Resume a saved project" panel went on naming the
    # old project, and showing its notes, beside a log that project knows
    # nothing about. Bump the nonce in the uploader's key so the next run
    # builds a fresh, empty one, and drop the id that suppresses re-loading
    # the same file (otherwise re-uploading that project later is ignored).
    #
    # NOT while a project is in flight: then this log IS the project's — a
    # bundle's own log, or the log a settings-only project was waiting for.
    if "pending_project" not in st.session_state:
        st.session_state.pop("project_notes", None)
        st.session_state.pop("project_loaded_id", None)
        st.session_state["project_uploader_nonce"] = (
            st.session_state.get("project_uploader_nonce", 0) + 1)
    name_lower = name.lower()
    kind = None
    if name_lower.endswith(".gz") and not name_lower.endswith(".xes.gz"):
        # A ``.csv.gz`` (or a bare ``.gz`` of unknown content) is inflated
        # here and judged by what is inside: XML goes down the XES path
        # untouched, anything else is a CSV and is stored inflated so every
        # CSV reader sees plain text. Naming alone called it an XES.
        try:
            import gzip
            inner = gzip.decompress(payload)
        except Exception:
            inner = None
        if inner is not None and not inner.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<"):
            payload = inner
            name = name[:-3]
            name_lower = name.lower()
            kind = _table_kind_of(name) or "csv"
            new_hash = hashlib.sha256(payload).hexdigest()[:16]
            if new_hash == st.session_state.get("log_hash"):
                return
    if kind is None and name_lower.endswith(".zip"):
        # A zip around one table file (CSV, Excel, Parquet) is unwrapped
        # here, like a ``.csv.gz``; a zip around an XES stays wrapped and
        # is opened by the XES path (kind ``zip``).
        member = _zip_table_member(payload)
        if member is not None:
            name, payload = member
            name_lower = name.lower()
            kind = _table_kind_of(name)
            new_hash = hashlib.sha256(payload).hexdigest()[:16]
            if new_hash == st.session_state.get("log_hash"):
                return
    if kind is not None:
        pass
    elif _table_kind_of(name):
        kind = _table_kind_of(name)
    elif name_lower.endswith(".zip"):
        kind = "zip"
    else:
        kind = "xes"
    st.session_state["log_bytes"] = payload
    st.session_state["log_name"] = name
    st.session_state["log_hash"] = new_hash
    st.session_state["log_kind"] = kind
    st.session_state.pop("applied_csv_columns", None)
    st.session_state.pop("csv_seeded_for_hash", None)
    # A different log invalidates the mined family — otherwise the
    # Family/Compare tabs keep showing the PREVIOUS log's results
    # (the in-tab fingerprint check does not run when e.g. attribute
    # detection fails on the new log).
    st.session_state.pop("family_fp", None)
    st.session_state.pop("family_result", None)
    # The applied activity-rename map is keyed by the previous log's activity
    # names; drop it so a new log starts un-renamed.
    st.session_state.pop("rename_map_applied", None)
    # Likewise the two one-click reductions: they name case ids and activity
    # names of the previous log, so they mean nothing on the next one.
    st.session_state.pop("_variant_cap", None)
    st.session_state.pop("_activity_cap", None)
    # ... and the split names one of its attributes.
    st.session_state.pop("cfg_split_attr", None)
    st.session_state.pop("_keep::cfg_split_attr", None)
    # The cost columns are re-detected on the new log (unless a project
    # restore sets them, which happens after this).
    st.session_state.pop("cfg_cost_cols", None)
    if kind in _TABLE_KINDS:
        for k, _, _ in _CSV_AUTOPICK:
            st.session_state.pop(k, None)
        st.session_state.pop("csv_dayfirst", None)
        st.session_state.pop("csv_sheet", None)


def _normalise_log(name: str, payload: bytes):
    """``(name, payload, kind, hash)`` as :func:`_accept_log_bytes` stores
    this file, without opening it: a ``.csv.gz`` is inflated and a zip
    around one table unwrapped, and both are hashed by that content. The
    Open window reads a table's columns from it before opening (#188)."""
    low = name.lower()
    kind = None
    if low.endswith(".gz") and not low.endswith(".xes.gz"):
        try:
            import gzip
            inner = gzip.decompress(payload)
        except Exception:
            inner = None
        if inner is not None and not inner.lstrip(
                b"\xef\xbb\xbf \r\n\t").startswith(b"<"):
            payload, name = inner, name[:-3]
            kind = _table_kind_of(name) or "csv"
    elif low.endswith(".zip"):
        member = _zip_table_member(payload)
        if member is not None:
            name, payload = member
            kind = _table_kind_of(name)
    if kind is None:
        kind = (_table_kind_of(name)
                or ("zip" if name.lower().endswith(".zip") else "xes"))
    return name, payload, kind, hashlib.sha256(payload).hexdigest()[:16]


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _sample_fingerprint(path: str, mtime: float) -> str:
    """The ``log_hash`` of a bundled sample (cached on its path and
    modification time)."""
    p = Path(path)
    return _log_fingerprint(p.name, p.read_bytes())


def _log_fingerprint(name: str, payload: bytes) -> str:
    """The ``log_hash`` :func:`_accept_log_bytes` gives this file. The Open
    window compares it with the fingerprint a settings-only project was
    saved with (#188)."""
    return _normalise_log(name, payload)[3]


# (state helpers — moved to ucm_app/state.py)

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


def _seed_csv_state(cols, fh):
    """Apply a table's column mapping: the applied value and the mapping
    panel's widgets, so the panel does not open on "unapplied changes".
    Used by a project restore and by the Open window's column step."""
    ss = st.session_state
    ss["applied_csv_columns"] = tuple(cols)
    ss["csv_seeded_for_hash"] = f"{fh}:{_csv_sheet(cols)}"
    # The eighth (worksheet) is optional too: absent means the first.
    if _csv_sheet(cols):
        ss["csv_sheet"] = _csv_sheet(cols)
    # The sixth element (day-first) is optional: older projects saved five.
    for (key, _, with_none), val in zip(_CSV_AUTOPICK, list(cols)[:5]):
        ss[key] = val if val else (_NONE_OPT if with_none else val)
    ss["csv_dayfirst"] = bool(cols[5]) if len(cols) > 5 else False
    # The seventh (start timestamp) is optional too: absent means none.
    ss["csv_start"] = _csv_start_col(cols) or _NONE_OPT


def _apply_project_config(cfg, fh, csv_columns=None):
    """Seed session_state from a project's config. Returns human notes about
    anything only partially applied."""
    ss = st.session_state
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


def _stash_pending_dashboards(payload, fh):
    """Queue a project's dashboards to be written into the island's localStorage
    by the bridge (docs/sessions.md §11). No-op if the bridge is unavailable or
    the project carries no usable dashboards. The registry goes to the browser,
    not session_state, so it rides its own channel rather than the config."""
    if not _BRIDGE_OK or not payload:
        return
    _reg = _sessions.unwrap_registry(payload)
    if _reg is None:
        return
    # A token stable across reruns so the bridge applies this restore once. The
    # loaded-id already uniquely identifies this Load action; pair it with the
    # log hash (the registry is namespaced by hash).
    _token = f"restore:{fh}:{st.session_state.get('project_loaded_id', '')}"
    st.session_state["pending_dashboards"] = {
        "registry": _reg, "token": _token, "storage_key": fh,
    }


#: Set by the tutorial's "Check again": the number of dashboards the app
#: knew of then. The bridge's next answer is compared with it.
_TUT_RECHECK = "_tut_recheck"


@st.fragment
def _run_dashboards_bridge(fh):
    """Render the invisible dashboards bridge, keep the save snapshot fresh, and
    apply a pending restore exactly once. Keeps the dashboards payload to store
    in a saved project (the versioned envelope) in ``dashboards_snapshot``,
    ``None`` when the browser holds no dashboards for this log. A fragment,
    like the Recent bridge above; the one rerun it asks for itself, after a
    restore, is of the whole app."""
    pending = st.session_state.get("pending_dashboards")
    write = token = None
    if pending and pending.get("storage_key") == fh:
        write, token = pending["registry"], pending["token"]
    nonce = int(st.session_state.get("dash_bridge_nonce", 0))
    # The snapshot is this log's or nothing: a silent bridge (no dashboards
    # for this log) must not leave the previous log's in place.
    if st.session_state.get("_dash_snapshot_fh") != fh:
        st.session_state["_dash_snapshot_fh"] = fh
        st.session_state["dashboards_snapshot"] = None
    result = _sync_dashboards(
        fh, write=write, write_token=token or "", nonce=nonce,
        have=bool(st.session_state.get("dashboards_snapshot")))
    if isinstance(result, dict) and result.get("storage_key", fh) == fh:
        # Reflect the browser's current dashboards for saving (None if none).
        st.session_state["dashboards_snapshot"] = _sessions.wrap_registry(
            result.get("registry"))
        # The tutorial asked to look again (its "Check again" button) and
        # the dashboards have changed since: the app runs once more, so
        # that the mission above the view sees them. Only then: a rerun
        # nobody asked for can cost a click (#282).
        _n_dash = len((result.get("registry") or {}).get("dashboards") or ())
        if st.session_state.get(_TUT_RECHECK, _n_dash) != _n_dash:
            st.session_state.pop(_TUT_RECHECK, None)
            st.rerun()
        # Once the bridge confirms the restore, drop it and rerun a single time
        # so the island re-reads the freshly written localStorage.
        if token and result.get("applied_token") == token:
            st.session_state.pop("pending_dashboards", None)
            if st.session_state.get("_dash_restored_token") != token:
                st.session_state["_dash_restored_token"] = token
                # Bump the restore generation so the Dashboards view's island
                # HTML changes once, forcing the (otherwise-cached) iframe to
                # reload and re-read the freshly written localStorage even if
                # it's already on screen for the same log.
                st.session_state["_dash_gen"] = int(
                    st.session_state.get("_dash_gen", 0)) + 1
                st.rerun()
    return st.session_state.get("dashboards_snapshot")


# Settings the Open window's column step chose for sidebar widgets (cost
# columns, currency), applied here, before the sidebar draws them.
for _k, _v in (st.session_state.pop("_open_post", None) or {}).items():
    st.session_state[_k] = _v

#: Shown with the load notes when a project was saved by a newer app.
_NEWER_PROJECT_NOTE = (
    "this project was saved by a newer version of the app — settings this "
    "version does not know were not applied. Update the app to restore "
    "them.")

# A bundle or sample project attaches its log and applies immediately, here at
# the top; a settings-only file for an *uploaded* log waits for that upload and
# is applied just after the log source below.
if "pending_project" in st.session_state:
    _pp = st.session_state["pending_project"]
    _pbytes = _pp.get("log_bytes")
    if _pbytes is None and _pp.get("log_source") == "sample":
        for _sp in _list_samples():
            if _sp.name == _pp.get("log_name"):
                _pbytes = _sp.read_bytes()
                break
    if _pbytes is not None:
        _accept_log_bytes(_pp.get("log_name") or "log.xes", _pbytes)
        _notes = _apply_project_config(
            _pp.get("config", {}), st.session_state["log_hash"],
            _pp.get("csv_columns"))
        if (_pp.get("expected_sha")
                and _pp["expected_sha"] != st.session_state["log_hash"]):
            _notes.insert(0, "the log differs from the one this project "
                          "was saved with — settings were applied anyway.")
        if _pp.get("newer_schema"):
            _notes.insert(0, _NEWER_PROJECT_NOTE)
        st.session_state["project_notes"] = _notes
        # One id per open action, kept while its reruns follow: the
        # dashboards' restore token is built from it, and the bridge skips a
        # token it has applied before. V7 never set it, so every project on
        # the same log shared one token and the second one's dashboards were
        # never written (the first project's were saved into it).
        import uuid as _uuid
        st.session_state["project_loaded_id"] = _uuid.uuid4().hex
        _stash_pending_dashboards(
            _pp.get("dashboards"), st.session_state["log_hash"])
        if isinstance(_pp.get("tutorial"), str):
            # The tutorial's progress saved with the project (#299): taken
            # in by the tutorial's next tick.
            st.session_state[_TUT_PENDING] = _pp["tutorial"]
        st.session_state.pop("pending_project", None)
        st.rerun()


# Sidebar — miner config (the decomposition applies to the Model view and,
# through _synthesize, to the model the Scenarios view attaches scenarios to).

# ---- Open… window (V7, #188) -----------------------------------------------
# One window to open a bundled sample, your own log or a saved project. It
# replaces the main area's "Resume a saved project" and "Log source &
# columns" expanders; a table's column mapping still follows in the main area
# (it moves into this window in a later step of #188).

# Upload-size policy — see .streamlit/config.toml. The server-side cap is
# 1 GB; on Streamlit Community Cloud we additionally enforce a 75 MB
# app-level limit to keep a single upload from DoS'ing a public demo. Local
# (and self-hosted) runs get the full 1 GB.
_CLOUD_MAX_UPLOAD_BYTES = 75 * 1024 * 1024


def _privacy_note() -> None:
    """Where an uploaded log goes and how long it stays, under each
    uploader that takes a log."""
    hosted = _running_on_streamlit_cloud()
    st.caption(
        (":material/public: " if hosted else ":material/lock: ")
        + _upload_privacy_note(hosted, _CACHE_TTL_MINUTES))


#: What the drop zone takes: every log format, and the two project files.
_OPEN_TYPES = ["xes", "gz", "csv", "tsv", "xlsx", "xlsm", "xls", "parquet",
               "zip", "json"]


def _sample_label(p: Path) -> str:
    stem = p.name
    for suffix in _LOG_SUFFIXES:
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    return stem.replace("_", " ").strip() or p.name


def _sample_paths() -> Dict[str, Path]:
    """The bundled samples by label: ClaimsPaymentLog (the walkthrough's
    log) first, then the rest in name order."""
    by_label = {_sample_label(p): p for p in _list_samples()}
    return {k: by_label[k] for k in sorted(
        by_label, key=lambda l: (l != "ClaimsPaymentLog", l.lower()))}


def _size_text(n: int) -> str:
    return (f"{n / (1024 * 1024):.1f} MB" if n >= 1024 * 1024
            else f"{max(1, round(n / 1024))} KB")


def _is_project_file(name: str, data: bytes) -> bool:
    """A project is a ``.json`` settings file or a zip bundle holding
    ``project.json``; any other zip is a zipped log."""
    low = name.lower()
    if low.endswith(".json"):
        return True
    if low.endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                return "project.json" in zf.namelist()
        except Exception:
            return False
    return False


def _pending_from(doc, log_name, log_bytes, log_source):
    """The ``pending_project`` the top of the script applies (see there)."""
    return {
        "config": doc.config,
        "dashboards": doc.dashboards,
        "log_source": log_source,
        "log_name": log_name,
        "expected_sha": doc.log.sha256,
        "csv_columns": doc.log.csv_columns,
        "log_bytes": log_bytes,
        "newer_schema": doc.from_newer_app,
        "tutorial": (doc.extra or {}).get("tutorial"),
    }


def _close_open_window(opening: Optional[str] = None):
    """Close the Open window. ``opening`` names the log or project just
    chosen: the next run then only lets the window go and says so, and the
    run after it does the reading and mining, in view (see "Opening a log,
    in two steps" further down)."""
    for k in ("_open_step", "_open_project", "_open_log"):
        st.session_state.pop(k, None)
    if opening:
        st.session_state["_opening"] = opening


@st.dialog("Open a log or a project", width="large")
def _open_dialog():
    ss = st.session_state
    if "log_bytes" in ss:
        st.info(f"Open now: **{ss['log_name']}**. Opening something else "
                "replaces it — **Save…** the project first to come back to "
                "it.", icon=":material/info:")
    if ss.get("_open_step") == "project":
        _open_project_step()
        return
    if ss.get("_open_step") == "columns":
        _open_columns_step()
        return
    if ss.get("_open_step") == "wide":
        _open_wide_step()
        return

    samples_by_label = _sample_paths()
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        st.markdown("**:material/upload: From your computer**")
        up = st.file_uploader(
            "Drop an event log or a saved project", type=_OPEN_TYPES,
            # Keyed on the nonce _accept_log_bytes bumps, so a file dropped
            # earlier is never offered again for a different log.
            key=f"open_upload::{ss.get('project_uploader_nonce', 0)}",
            help="Logs: XES (plain, .gz or zipped), CSV, Excel or Parquet, "
                 "zipped or not. Projects: .ucmproj.json (settings) or "
                 ".ucmproj.zip (bundle with its log). Upload cap: 1 GB "
                 "locally, 75 MB on the public Community Cloud deployment.")
        _privacy_note()
        st.caption("Recognised automatically: a log opens (a table asks for "
                   "its columns next), a project restores everything.")
        if st.button("Convert a wide table (one row per case)…",
                     icon=":material/view_week:", type="tertiary",
                     key="open_wide_entry",
                     help="A table with one row per case and a date column "
                          "per milestone, turned into an event log (#183)."):
            _go_wide()
            st.rerun(scope="fragment")
        if _RECENT_OK:
            _recent_list()
    with right:
        st.markdown("**:material/science: Bundled samples**")
        labels = list(samples_by_label)
        if labels:
            if ss.get("open_sample") not in labels:
                ss["open_sample"] = labels[0]
            st.radio(
                "Bundled samples", options=labels, key="open_sample",
                label_visibility="collapsed",
                captions=[
                    " · ".join(x for x in (
                        _SAMPLE_DESCRIPTIONS.get(l, ""),
                        _size_text(samples_by_label[l].stat().st_size),
                        ", ".join(_SAMPLE_FEATURES.get(l, ()))) if x)
                    for l in labels],
                disabled=up is not None,
                help="A dropped file takes precedence; remove it to open a "
                     "sample.")
        else:
            st.caption("No bundled samples in this installation.")

    # What the primary button will open.
    doc = plog = None
    data = up.getvalue() if up is not None else None
    rejected = False
    if data is not None:
        if (_running_on_streamlit_cloud()
                and len(data) > _CLOUD_MAX_UPLOAD_BYTES):
            st.error(
                f"This file is {len(data) / (1024 * 1024):.1f} MB, over the "
                "75 MB cap of the public Community Cloud deployment. Run "
                "pm4py-ucm locally to open files up to 1 GB.")
            data, rejected = None, True
    if data is not None and _is_project_file(up.name, data):
        try:
            doc, plog = _sessions.load(data)
        except Exception as exc:
            # Includes a V6 project, refused with its own message.
            st.error(f"Could not open this project: {exc}")
            data, rejected = None, True

    if doc is not None:
        what = "bundle — settings and its log" if plog else "settings"
        st.success(f"Project ({what}), saved on **{doc.log.name}**"
                   + (f" with app {doc.app_version}" if doc.app_version else "")
                   + ".", icon=":material/inventory_2:")
        action = "Open project"
    elif data is not None:
        st.success(f"Event log **{up.name}** · {_size_text(len(data))}.",
                   icon=":material/description:")
        action = "Open log"
    else:
        action = "Open sample"

    st.divider()
    c_gap, c_cancel, c_go = st.columns([3, 1, 1.3])
    if c_cancel.button("Cancel", width="stretch", key="open_cancel"):
        _close_open_window()
        st.rerun()
    if not c_go.button(action, type="primary", width="stretch",
                       key="open_go",
                       disabled=rejected or (action == "Open sample"
                                             and not labels)):
        return
    if doc is not None:
        if plog is not None:
            ss["pending_project"] = _pending_from(
                doc, plog[0], plog[1], "bundle")
            _remember_project(_sessions.save_settings(doc), up.name,
                              doc.log.name, doc.log.sha256, True)
            _close_open_window(doc.log.name)
            st.rerun()
        # A settings file names its log: the next step finds or asks for it.
        ss["_open_project"] = {"data": data, "name": up.name}
        ss["_open_step"] = "project"
        st.rerun(scope="fragment")
    else:
        if data is not None:
            name = up.name
        else:
            path = samples_by_label[ss["open_sample"]]
            name, data = path.name, path.read_bytes()
        if up is None and _sample_has_layout(name):
            # A wide sample, with its layout beside it (#183).
            _go_wide(name, data)
            st.rerun(scope="fragment")
        if _normalise_log(name, data)[2] in _TABLE_KINDS:
            # A table says which column is which first (the column step).
            ss["_open_log"] = {"name": name, "data": data}
            ss["_open_step"] = "columns"
            st.rerun(scope="fragment")
        _accept_log_bytes(name, data)
        _close_open_window(name)
        st.rerun()



#: The performer attribute's fixed choices (a project stores the attribute;
#: ``cfg_resource_choice`` is one of these, with any other attribute as
#: "Other..." and its name in ``cfg_resource_custom``).
_RES_BUILTIN = ["org:role", "org:resource"]
_RES_OTHER = "Other..."
_RES_OPTS = _RES_BUILTIN + [_RES_OTHER, "(none)"]
_RES_CUSTOM_DEFAULT = "org:role, org:resource, org:group"


#: The column step's roles, in dropdown order. "Other" columns stay in the
#: log as attributes, as they always have.
_ROLE_CASE, _ROLE_ACT, _ROLE_TS = "Case id", "Activity", "Timestamp (complete)"
_ROLE_START, _ROLE_ROLE, _ROLE_RES = "Start timestamp", "Role", "Resource"
_ROLE_COST, _ROLE_OTHER = "Cost — summed per event", "Other (kept as attribute)"
_COLUMN_ROLES = [_ROLE_OTHER, _ROLE_CASE, _ROLE_ACT, _ROLE_TS, _ROLE_START,
                 _ROLE_ROLE, _ROLE_RES, _ROLE_COST]
#: The roles picked one column each in the column step, and whether
#: "(none)" is allowed.
_PICK_ROLES = [(_ROLE_CASE, False), (_ROLE_ACT, False), (_ROLE_TS, False),
               (_ROLE_START, True), (_ROLE_ROLE, True), (_ROLE_RES, True)]
#: The auto-pick's widget keys, in the order of _CSV_AUTOPICK, as roles.
_AUTOPICK_ROLE = {"csv_case": _ROLE_CASE, "csv_activity": _ROLE_ACT,
                  "csv_timestamp": _ROLE_TS, "csv_start": _ROLE_START,
                  "csv_role": _ROLE_ROLE, "csv_resource": _ROLE_RES}


def _guess_roles(columns) -> Dict[str, str]:
    """Each column's role as the mapping panel's auto-pick guesses it."""
    roles = {c: _ROLE_OTHER for c in columns}
    taken = set()
    for i, (key, cands, with_none) in enumerate(_CSV_AUTOPICK):
        pick = _autopick_column(columns, cands, include_none=with_none,
                                fallback_index=i)
        if pick != _NONE_OPT and pick not in taken:
            roles[pick] = _AUTOPICK_ROLE[key]
            taken.add(pick)
    return roles


def _column_mapper(payload: bytes, kind: str, fh: str, prefix: str,
                   seed=None, check_title: str = "Check before opening"):
    """Say what a table's columns mean: the worksheet, one dropdown per role,
    the cost columns, a preview whose headers name each column's role, the
    date order, and a check. Shared by the Open window's column step and the
    *Log columns, performers & costs* window (#188, #191).

    ``prefix`` keeps each window's widgets apart; ``seed`` is
    ``{"mapping": csv_columns, "costs": [...]}`` to start from an applied
    mapping (else the headers are guessed, once per file and sheet). Returns
    ``{"ok", "mapping", "costs", "sheet"}``, or ``None`` when the file cannot
    be read.
    """
    ss = st.session_state

    def k(name):
        return f"{prefix}::{fh}::{name}"

    seed = seed or {}
    seed_map = seed.get("mapping")
    sheet = ""
    if kind == "xlsx":
        try:
            sheets = _excel_sheets(payload, fh)
        except Exception as exc:
            st.error(f"Could not open the workbook: {exc}")
            return None
        if len(sheets) > 1:
            if ss.get(k("sheet")) not in sheets:
                ss[k("sheet")] = (_csv_sheet(seed_map) if seed_map
                                  and _csv_sheet(seed_map) in sheets
                                  else sheets[0])
            sheet = st.selectbox("Worksheet", sheets, key=k("sheet"),
                                 help="The event log is read from this sheet.")
    try:
        columns = _table_columns(payload, kind, sheet, fh)
        preview = _read_table_bytes(payload, kind, sheet, nrows=6)
    except Exception as exc:
        st.error(f"Could not read the columns: {exc}")
        return None
    if not columns:
        st.error(f"No columns found in this {_TABLE_LABELS[kind]}.")
        return None

    # Pick by role, not by column (#188): six dropdowns and one cost list,
    # however many attribute columns the file has; every column no role
    # names stays in the log as an attribute.
    def pick_key(role):
        return k(f"pick::{sheet}::{role}")
    cost_key, dayfirst_key = k(f"costs::{sheet}"), k(f"dayfirst::{sheet}")
    seeded = k(f"seeded::{sheet}")
    if not ss.get(seeded):
        if seed_map and (_csv_sheet(seed_map) or "") == sheet:
            g = {_ROLE_CASE: seed_map[0], _ROLE_ACT: seed_map[1],
                 _ROLE_TS: seed_map[2], _ROLE_ROLE: seed_map[3],
                 _ROLE_RES: seed_map[4],
                 _ROLE_START: _csv_start_col(seed_map) or ""}
            cost_seed = [c for c in (seed.get("costs") or []) if c in columns]
            dayfirst = bool(seed_map[5]) if len(seed_map) > 5 else False
        else:
            guess = _guess_roles(columns)
            g = {r: next((c for c, x in guess.items() if x == r), "")
                 for r in _COLUMN_ROLES}
            try:
                # Columns named like a cost, read with the guessed mapping.
                _, cost_guess = _cost_column_options(
                    payload, kind, _csv_mapping_tuple(
                        g[_ROLE_CASE], g[_ROLE_ACT], g[_ROLE_TS],
                        g[_ROLE_ROLE], g[_ROLE_RES], False, g[_ROLE_START],
                        sheet), (), fh)
            except Exception:
                cost_guess = []
            cost_seed = [c for c in columns
                         if c in cost_guess and guess[c] == _ROLE_OTHER]
            dayfirst = False
        for role, optional in _PICK_ROLES:
            val = g.get(role) or ""
            ss[pick_key(role)] = (val if val in columns else
                                  (_NONE_OPT if optional else columns[0]))
        ss[cost_key] = cost_seed
        ss[dayfirst_key] = dayfirst
        ss[seeded] = True
    st.caption("Which column holds what. Every other column stays in the log "
               "as an attribute (for filters, families and splits).")
    for row in (_PICK_ROLES[:3], _PICK_ROLES[3:]):
        for cell, (role, optional) in zip(st.columns(3), row):
            cell.selectbox(role, ([_NONE_OPT] if optional else []) + columns,
                           key=pick_key(role))
    costs = st.multiselect(
        _ROLE_COST, columns, key=cost_key,
        help="Numeric columns that hold a cost per event; their sum is the "
             "event's cost. Columns named like a cost are picked for you.")
    picks = {role: ss[pick_key(role)] for role, _ in _PICK_ROLES
             if ss[pick_key(role)] != _NONE_OPT}

    # The preview names each column's role in its header, above the data.
    header: Dict[str, List[str]] = {}
    for role, col in picks.items():
        header.setdefault(col, []).append(role)
    for col in costs:
        header.setdefault(col, []).append("Cost")
    st.dataframe(
        preview, hide_index=True, width="stretch", height=250,
        column_config={col: st.column_config.Column(
            label=f"{' + '.join(rs)} · {col}") for col, rs in header.items()})
    clashes = [c for c, rs in header.items() if len(rs) > 1]
    dayfirst = st.checkbox(
        "Day-first dates (dd/mm/yyyy)", key=dayfirst_key,
        help="Read 03/06/2024 as 3 June rather than 6 March. ISO dates "
             "(2024-06-03) read the same either way.")

    # The check.
    def one(role):
        return [picks[role]] if role in picks else []
    problems = [f"`{c}` is chosen for two roles ({' and '.join(header[c])})"
                for c in clashes]
    for role in (_ROLE_CASE, _ROLE_ACT, _ROLE_TS):
        n = len(one(role))
        if n != 1:
            problems.append(f"choose exactly one **{role}** column "
                            f"({n} now)")
    mapping = None
    ok = False
    pick = {r: (one(r) or [""])[0] for r in _COLUMN_ROLES}
    if not problems:
        mapping = _csv_mapping_tuple(
            pick[_ROLE_CASE], pick[_ROLE_ACT], pick[_ROLE_TS],
            pick[_ROLE_ROLE], pick[_ROLE_RES], dayfirst, pick[_ROLE_START],
            sheet)
        bad = _csv_mapping_problem(payload, kind, mapping, fh)
        if bad:
            problems.append(bad)
    with st.container(border=True):
        st.markdown(f"**:material/fact_check: {check_title}**")
        if problems:
            for msg in problems:
                st.markdown(f":red[:material/close:] {msg}")
        else:
            try:
                df = _load_log_df(payload, kind, mapping, fh)
                st.markdown(
                    f":green[:material/check:] **{df['case:concept:name'].nunique():,}"
                    f"** cases · **{len(df):,}** events · "
                    f"**{df['concept:name'].nunique():,}** activities")
                for col, label in (("org:role", "role"),
                                   ("org:resource", "resource")):
                    if col in df.columns:
                        miss = float(df[col].isna().mean())
                        if miss:
                            st.markdown(f":orange[:material/warning:] "
                                        f"{miss:.0%} of events have no "
                                        f"{label}.")
                late, checked = _csv_late_starts(payload, kind, mapping, fh)
                if late:
                    st.markdown(f":orange[:material/schedule:] In {late:,} "
                                f"of the first {checked:,} rows the start is "
                                "after the completion.")
                elif pick[_ROLE_START]:
                    st.markdown(":green[:material/check:] starts never after "
                                "completions")
                if (not dayfirst and _csv_dayfirst_ambiguous(
                        payload, kind, sheet, pick[_ROLE_TS], fh)):
                    st.markdown(":orange[:material/event:] the dates are "
                                "ambiguous (e.g. 03/06/2024) and read "
                                "month-first: tick *Day-first dates* if this "
                                "log was written day-first.")
                if costs:
                    num = [c for c in costs
                           if pd.api.types.is_numeric_dtype(preview[c])]
                    if len(num) < len(costs):
                        st.markdown(":orange[:material/warning:] not a "
                                    "number, ignored as a cost: "
                                    + ", ".join(f"`{c}`" for c in costs
                                                if c not in num))
                    costs = num
                ok = True
            except Exception as exc:
                st.markdown(f":red[:material/close:] could not read the log "
                            f"this way: {exc}")
    return {"ok": ok, "mapping": mapping, "costs": list(costs),
            "sheet": sheet}


@st.cache_data(show_spinner=False, max_entries=8, ttl=_CACHE_TTL)
def _wide_convert(payload: bytes, kind: str, sheet: str, layout_text: str,
                  _fh: str):
    """A wide table converted with a layout (#183): the event log as CSV
    bytes, the conversion report, the first cases' events (the preview) and
    the number of activities. Cached per file and layout."""
    lay = _json.loads(layout_text)
    df = _read_table_bytes(payload, kind, sheet, text_cols=(lay["case"],))
    log, rep = pm4py_ucm.wide_to_long(
        df, lay["case"], lay["milestones"], dayfirst=lay["dayfirst"],
        return_report=True)
    first = log["case:concept:name"].drop_duplicates().head(3)
    return (_wide.to_csv_bytes(log), rep,
            log[log["case:concept:name"].isin(first)],
            int(log["concept:name"].nunique()))


def _wide_mapper(payload: bytes, kind: str, fh: str, name: str):
    """The column step for a wide table (#183): the case column, the
    milestone columns (each an activity, with an optional resource and
    start column), a saved layout to load or save, a preview and a check.
    Returns ``{"ok", "csv", "name", "mapping", "costs"}`` (the converted
    log), or ``None`` when the file cannot be read."""
    ss = st.session_state

    def k(n):
        return f"wide::{fh}::{n}"

    sheet = ""
    if kind == "xlsx":
        try:
            sheets = _excel_sheets(payload, fh)
        except Exception as exc:
            st.error(f"Could not open the workbook: {exc}")
            return None
        if len(sheets) > 1:
            if ss.get(k("sheet")) not in sheets:
                ss[k("sheet")] = sheets[0]
            sheet = st.selectbox("Worksheet", sheets, key=k("sheet"),
                                 help="The cases are read from this sheet.")
    try:
        columns = [str(c) for c in _table_columns(payload, kind, sheet, fh)]
        head = _read_table_bytes(payload, kind, sheet, nrows=200)
    except Exception as exc:
        st.error(f"Could not read the columns: {exc}")
        return None
    if len(columns) < 2:
        st.error("A wide table needs a case column and at least one "
                 "milestone column.")
        return None
    dates = _wide.timestamp_columns(head)

    # A saved layout, applied before the widgets it sets are drawn.
    lay_name = _wide.layout_file_name(name)

    def apply_layout(raw: bytes, label: str) -> bool:
        """Set the widgets below from a saved layout; False when it does
        not fit this table (the message says why)."""
        try:
            lay = pm4py_ucm.wide_layout_from_dict(
                _json.loads(raw.decode("utf-8-sig")))
        except Exception as exc:
            ss[k("layout_msg")] = ("error", f"`{label}` is not a saved "
                                            f"layout: {exc}")
            return False
        missing = _wide_missing(lay, columns)
        if lay["sheet"] and lay["sheet"] != sheet:
            ss[k("layout_msg")] = (
                "warn", f"`{label}` is for the worksheet "
                f"**{_md_text(lay['sheet'])}**: choose it above.")
            return False
        if missing:
            ss[k("layout_msg")] = (
                "error", f"`{label}` names columns this table does not "
                "have: " + ", ".join(f"`{c}`" for c in missing))
            return False
        ss[k("case")] = lay["case"]
        ss[k("ms")] = [m["column"] for m in lay["milestones"]]
        ss[k("saved")] = {m["column"]: m for m in lay["milestones"]}
        ss[k("dayfirst")] = bool(lay["dayfirst"])
        ss[k("ed_n")] = ss.get(k("ed_n"), 0) + 1
        ss[k("layout_msg")] = ("ok", f"Layout `{label}` applied.")
        return True

    # A bundled sample may come with its layout beside it: one click.
    sample_lay = _SAMPLES_DIR / lay_name
    if _sample_has_layout(name, payload) and not ss.get(k("sample_lay_done")):
        if st.button(f"Use the layout saved with this sample ({lay_name})",
                     icon=":material/auto_fix_high:", key=k("sample_lay")):
            ss[k("sample_lay_done")] = True
            apply_layout(sample_lay.read_bytes(), lay_name)
            st.rerun(scope="fragment")
    up = st.file_uploader(
        f"Load a saved layout ({lay_name})", type=["json"],
        key=k("layout_up"),
        help="A layout saved from this window for a file like this one: "
             "its case column, milestones, activity names and date order.")
    if up is not None and ss.get(k("layout_done")) != up.file_id:
        if apply_layout(up.getvalue(), up.name):
            ss[k("layout_done")] = up.file_id
    msg = ss.get(k("layout_msg"))
    if msg:
        icon = {"ok": ":green[:material/check:]",
                "warn": ":orange[:material/warning:]",
                "error": ":red[:material/close:]"}[msg[0]]
        st.markdown(f"{icon} {msg[1]}")

    st.caption("One row per case: pick the case column, then tick the "
               "milestones — each timestamp column becomes an activity, "
               "and an empty cell is no event. Every other column stays as "
               "a case attribute.")
    if ss.get(k("case")) not in columns:
        ss[k("case")] = _wide.case_guess(columns, head, dates)
    case = st.selectbox("Case id", columns, key=k("case"))
    options = ([c for c in dates if c != case]
               + [c for c in columns if c not in dates and c != case])
    ss[k("ms")] = [c for c in ss.get(k("ms"), []) if c in options]
    ms = st.multiselect(
        "Milestones (in order)", options, key=k("ms"),
        help="The columns holding when each case reached a milestone. "
             "Columns that read as dates are listed first. The order you "
             "pick them in breaks ties between equal times.")
    saved = ss.get(k("saved"), {})
    if ms:
        other = [_NONE_OPT] + [c for c in columns
                               if c != case and c not in ms]
        rows = _wide.milestone_rows(ms, saved)
        for r in rows:
            for f in ("resource", "start"):
                r[f] = r[f] if r[f] in other else _NONE_OPT
        ed_key = k("ed::{}::{}".format(
            ss.get(k("ed_n"), 0),
            hashlib.sha256("\x1f".join(ms).encode()).hexdigest()[:8]))
        edited = st.data_editor(
            pd.DataFrame(rows), key=ed_key, hide_index=True,
            num_rows="fixed", width="stretch",
            column_config={
                "column": st.column_config.TextColumn(
                    "Milestone column", disabled=True),
                "activity": st.column_config.TextColumn(
                    "Activity", required=True,
                    help="The activity's name in the log"),
                "resource": st.column_config.SelectboxColumn(
                    "Who (resource column)", options=other,
                    help="Optional: the column naming who reached this "
                         "milestone (performers, hand-over)"),
                "start": st.column_config.SelectboxColumn(
                    "Start column", options=other,
                    help="Optional: when this activity started, for a "
                         "service time"),
            })
        saved = {r["column"]: {
            "column": r["column"],
            "activity": (str(r["activity"]).strip()
                         if r["activity"] is not None else ""),
            "resource": None if r["resource"] in (None, _NONE_OPT)
            else r["resource"],
            "start": None if r["start"] in (None, _NONE_OPT) else r["start"],
        } for r in edited.to_dict("records")}
        ss[k("saved")] = {**ss.get(k("saved"), {}), **saved}
    ss.setdefault(k("dayfirst"), False)
    dayfirst = st.checkbox(
        "Day-first dates (dd/mm/yyyy)", key=k("dayfirst"),
        help="Read 03/06/2024 as 3 June rather than 6 March.")

    problems = []
    if not ms:
        problems.append("tick at least one **milestone** column")
    milestones = [saved[c] for c in ms if c in saved]
    for m in milestones:
        if not m["activity"]:
            m["activity"] = _wide_activity(m["column"])
    layout = (pm4py_ucm.wide_layout(case, milestones, dayfirst=dayfirst,
                                    sheet=sheet) if milestones else None)
    out = {"ok": False, "csv": None, "name": _wide.converted_name(name),
           "mapping": None, "costs": []}
    with st.container(border=True):
        st.markdown("**:material/fact_check: Check before opening**")
        if problems:
            for p in problems:
                st.markdown(f":red[:material/close:] {p}")
        else:
            try:
                csv, rep, first, n_act = _wide_convert(
                    payload, kind, sheet, _wide.layout_json(layout), fh)
            except Exception as exc:
                st.markdown(f":red[:material/close:] could not convert the "
                            f"table this way: {exc}")
                csv = None
            if csv is not None and not rep["events"]:
                st.markdown(":red[:material/close:] no milestone cell reads "
                            "as a date: no events.")
            elif csv is not None:
                st.markdown(
                    f":green[:material/check:] **{rep['cases']:,}** cases · "
                    f"**{rep['events']:,}** events · **{n_act:,}** "
                    "activities")
                if rep["skipped"]:
                    st.markdown(f":grey[:material/remove:] {rep['skipped']:,} "
                                "empty milestone cells: no event there "
                                "(skipped milestones).")
                for col, n in rep["unparsed"].items():
                    st.markdown(f":orange[:material/warning:] `{col}`: "
                                f"{n:,} cells that are not dates, left out.")
                if rep["tied_cases"]:
                    st.markdown(
                        f":orange[:material/drag_handle:] "
                        f"{rep['tied_cases']:,} cases have two milestones "
                        "at the same time: their order follows the order "
                        "of the milestones above.")
                st.caption("The first cases, as events:")
                st.dataframe(first, hide_index=True, width="stretch",
                             height=min(250, 36 + 35 * len(first)))
                out.update(ok=True, csv=csv,
                           mapping=_wide.long_mapping(rep, milestones))
    if layout is not None:
        c_lay, c_csv = st.columns(2)
        c_lay.download_button(
            "Save this layout", _wide.layout_json(layout).encode("utf-8"),
            file_name=lay_name, mime="application/json",
            icon=":material/save:", width="stretch", key=k("lay_dl"),
            help="To load it the next time you open a file like this one.")
        if out["ok"]:
            c_csv.download_button(
                "Download the converted log", out["csv"],
                file_name=out["name"], mime="text/csv",
                icon=":material/download:", width="stretch", key=k("csv_dl"),
                help="The event log the app opens: keep it with a project "
                     "or an exported script, which refer to this file.")
    return out


def _go_wide(name: Optional[str] = None, data: Optional[bytes] = None):
    """Move the Open window to its wide-table step (#183), holding a table
    when one is given (else the step asks for it)."""
    ss = st.session_state
    if data is not None:
        ss["_open_log"] = {"name": name, "data": data}
    else:
        ss.pop("_open_log", None)
    ss["_open_step"] = "wide"


def _sample_has_layout(name: str, data: Optional[bytes] = None) -> bool:
    """Whether this is a bundled sample with its wide layout beside it (a
    wide table). With ``data``, the file must also BE that sample, not
    another one of the same name."""
    if not (_SAMPLES_DIR / _wide.layout_file_name(name)).is_file():
        return False
    path = next((p for p in _list_samples() if p.name == name), None)
    return path is not None and (data is None or path.read_bytes() == data)


def _open_columns_step():
    """Choose · **Columns** · Open: say what each column of a table means,
    check the result, then open it (#188)."""
    ss = st.session_state
    held = ss.get("_open_log") or {}
    name, payload, kind, fh = _normalise_log(held["name"], held["data"])
    st.markdown(f"**:material/table: {name}** · {_TABLE_LABELS[kind]} · "
                f"{_size_text(len(payload))}")
    # A table that looks like one row per case (#183) gets a hint and a way
    # over to the wide step; nothing changes unless it is used.
    hint_key = f"open_wide_hint::{fh}"
    if hint_key not in ss:
        try:
            ss[hint_key] = _wide.looks_wide(
                _read_table_bytes(payload, kind, "", nrows=50),
                _CSV_AUTOPICK[1][1])
        except Exception:
            ss[hint_key] = False
    if ss[hint_key]:
        c_msg, c_btn = st.columns([3, 1.2], vertical_alignment="center")
        c_msg.caption(":material/view_week: This table looks like **one row "
                      "per case**, with a date column per milestone.")
        if c_btn.button("Convert it as a wide table", key="open_to_wide",
                        width="stretch"):
            _go_wide(held["name"], held["data"])
            st.rerun(scope="fragment")
    got = _column_mapper(payload, kind, fh, "open")
    if got is None:
        return
    currency = st.text_input(
        "Currency label", key=f"open_currency::{fh}", max_chars=12,
        value=ss.get("cfg_currency", ""),
        help="Shown after cost figures (e.g. CAD). Display only.")

    st.divider()
    c_back, c_gap, c_cancel, c_go = st.columns([1, 2, 1, 1.3])
    if c_back.button("‹ Back", width="stretch", key="open_cols_back"):
        ss.pop("_open_step", None)
        st.rerun(scope="fragment")
    if c_cancel.button("Cancel", width="stretch", key="open_cols_cancel"):
        _close_open_window()
        st.rerun()
    if c_go.button("Open log", type="primary", width="stretch",
                   key="open_cols_go", disabled=not got["ok"]):
        _accept_log_bytes(held["name"], held["data"])
        _seed_csv_state(got["mapping"], fh)
        # The cost settings are set at the top of the next run, with the
        # log they belong to.
        ss["_open_post"] = {"cfg_cost_cols": list(got["costs"]),
                            "cfg_currency": currency.strip(),
                            f"cost_cols_seeded::{fh}": True}
        _close_open_window(ss.get("log_name"))
        st.rerun()


def _open_wide_step():
    """The Open window's wide-table step (#183), reached from its own
    button: drop a table with one row per case, say which columns are its
    milestones (or load a saved layout), check, then open the event log it
    converts to — as if that log had been uploaded."""
    ss = st.session_state
    held = ss.get("_open_log")
    got = None
    if not held:
        st.markdown("**:material/view_week: A wide table** — one row per "
                    "case, a date column per milestone. It is turned into "
                    "an event log, one event per filled milestone.")
        up = st.file_uploader(
            "Drop the table (CSV, Excel or Parquet)",
            type=["csv", "tsv", "txt", "gz", "zip", "xlsx", "xlsm", "xls",
                  "parquet"], key="open_wide_upload")
        _privacy_note()
        if up is not None:
            if _normalise_log(up.name, up.getvalue())[2] in _TABLE_KINDS:
                _go_wide(up.name, up.getvalue())
                st.rerun(scope="fragment")
            st.error("Not a table: a wide log is a CSV, Excel or Parquet "
                     "file.")
    else:
        name, payload, kind, fh = _normalise_log(held["name"], held["data"])
        st.markdown(f"**:material/view_week: {name}** · "
                    f"{_TABLE_LABELS[kind]} · {_size_text(len(payload))} · "
                    "one row per case")
        got = _wide_mapper(payload, kind, fh, name)

    st.divider()
    c_back, c_gap, c_cancel, c_go = st.columns([1, 2, 1, 1.3])
    if c_back.button("‹ Back", width="stretch", key="open_wide_back"):
        ss.pop("_open_step", None)
        ss.pop("_open_log", None)
        st.rerun(scope="fragment")
    if c_cancel.button("Cancel", width="stretch", key="open_wide_cancel"):
        _close_open_window()
        st.rerun()
    if c_go.button("Open log", type="primary", width="stretch",
                   key="open_wide_go", disabled=not (got and got["ok"])):
        # The converted event log is the log of record from here on, as if
        # that CSV had been uploaded.
        _accept_log_bytes(got["name"], got["csv"])
        # The tutorial's wide missions: this log is the bundled wide
        # sample, converted (its bytes are new, its origin is not).
        if _sample_has_layout(held["name"], held["data"]):
            ss["_tut_wide_hash"] = ss.get("log_hash")
        else:
            ss.pop("_tut_wide_hash", None)
        _seed_csv_state(got["mapping"],
                        _normalise_log(got["name"], got["csv"])[3])
        _close_open_window(ss.get("log_name"))
        st.rerun()


def _md_text(text: str) -> str:
    """Plain text made safe inside st.markdown (no emphasis, links, …)."""
    out = str(text)
    for ch in "\\`*_[]<>#|~$":
        out = out.replace(ch, "\\" + ch)
    return out


def _reopen_recent(item) -> None:
    """Reopen a Recent entry: straight away when its log is the bundled
    sample it was saved on, else through the project step (its log)."""
    ss = st.session_state
    data = item["settings"].encode("utf-8")
    try:
        doc, _ = _sessions.load(data)
    except Exception as exc:
        st.error(f"Could not reopen {item.get('title', 'it')}: {exc}")
        return
    for path in _sample_paths().values():
        if (path.name == doc.log.name and doc.log.sha256
                and _log_fingerprint(path.name, path.read_bytes())
                == doc.log.sha256):
            ss["pending_project"] = _pending_from(
                doc, path.name, path.read_bytes(), "sample")
            _remember_project(data, item.get("title", "Project"),
                              doc.log.name, doc.log.sha256,
                              bool(item.get("bundle")))
            _close_open_window(doc.log.name)
            st.rerun()
    ss["_open_project"] = {"data": data, "name": item.get("title", "Project")}
    ss["_open_step"] = "project"
    st.rerun(scope="fragment")


def _recent_list() -> None:
    """The Open window's "Recent in this browser" list."""
    ss = st.session_state
    items = ss.get("recent_items") or []
    st.markdown("**:material/history: Recent in this browser**")
    if not items:
        st.caption("Projects you save or open here appear in this list. They "
                   "stay in this browser only, as settings: never the log.")
        return
    for it in items:
        with st.container(border=True):
            c_txt, c_btn = st.columns([4, 1.4], vertical_alignment="center")
            what = "Project bundle (its log is not kept here)" \
                if it.get("bundle") else "Settings"
            c_txt.markdown(
                f"**{_md_text(it.get('title', 'Project'))}**  \n"
                f":gray[{what} · {_md_text(it.get('log_name', ''))} · "
                f"{_md_text(str(it.get('when', ''))[:10])}]")
            if c_btn.button("Reopen", key=f"recent_open::{it['id']}",
                            width="stretch"):
                _reopen_recent(it)
    st.caption("Kept in this browser only (settings, never the log). A "
               "project whose log is a bundled sample reopens in one click; "
               "otherwise the window asks for the log.")
    if st.button("Clear this list", key="recent_clear_btn", type="tertiary",
                 icon=":material/delete_sweep:"):
        ss["recent_clear"] = uuid.uuid4().hex
        _close_open_window()
        st.rerun()



# ---- Save… window (V7, #189) -----------------------------------------------
# The project as files (settings, bundle, Python pipeline) and the filtered
# event log, under one name. Opened from the rail's Save… button; drawn at the
# end of the rail, where the session's settings have been gathered.

#: Set while the Save… window is open. A window is drawn only in a run
#: that calls it, and the app starts runs by itself (the dashboards bridge
#: acknowledging a write, just after a project is opened): without this the
#: window closed under the user's hand. Cleared by Close, by Escape or ✕
#: (``_save_dismissed``) and by a guide button that leaves the window.
_SAVE_OPEN = "_save_open"


def _save_dismissed() -> None:
    st.session_state.pop(_SAVE_OPEN, None)


def _save_dialog(doc, dash_snapshot, requested: bool = True):
    """Open the Save… window for the project ``doc`` (built by the gather).
    ``requested`` is False when it is only kept open across a run that did
    not ask for it: if that run opened another window, this one gives way
    (Streamlit shows one window at a time)."""
    from streamlit.errors import StreamlitAPIException
    ss = st.session_state
    if not ss.get(_SAVE_OPEN):
        # A window newly opened: its "Include my tutorial progress" box is
        # a new widget, clear, whatever an earlier window's was.
        ss["_save_open_n"] = int(ss.get("_save_open_n") or 0) + 1
    ss[_SAVE_OPEN] = True
    try:
        _save_window(doc, dash_snapshot)
    except StreamlitAPIException as exc:
        ss.pop(_SAVE_OPEN, None)
        if requested or "dialog" not in str(exc).lower():
            raise


def _bytes_text(n: int) -> str:
    return (f"{n / (1024 * 1024):.1f} MB" if n >= 1024 * 1024
            else f"{max(1, round(n / 1024))} KB")


def _project_captures(doc, n_dash: int) -> str:
    """One line on what a project keeps, from what this one actually holds."""
    cfg = doc.config or {}
    bits = ["the log reference", "miner settings"]
    spec = dict(tuple(p) for p in (cfg.get("filter_spec") or []))
    if any(k != "rename_map" for k in spec):
        bits.append("filters")
    if "rename_map" in spec:
        bits.append("renamed activities")
    bits += ["performers", "costs", "the overlay",
             "split, family and scenario settings", "the open view"]
    if n_dash:
        bits.append(f"{n_dash} dashboard{'s' if n_dash != 1 else ''}")
    return "Captures " + ", ".join(bits[:-1]) + " and " + bits[-1] + "."


# ---- 🧭 Next steps (#194) ------------------------------------------------------
# The rules are a table in ucm_app/guide.py; here, the facts they read (all
# already computed by this run, or cached: nothing costly happens when the
# window opens), what a card's button does, and the window.

def _guide_facts(run: "_guide.Run") -> Dict[str, Any]:
    """The facts for the rules (``guide.facts``, which is pure): the
    filtered log's shape (cached per filter), what the script holds at
    this point of the run (``run``) and what this session has done."""
    ss = st.session_state
    try:
        attrs = tuple((r["attribute"], r["distinct"]) for r in
                      _detect_family_attributes(
                          run.log_bytes, run.log_kind, run.csv_columns,
                          run.filter_spec or (), run.log_hash))
    except Exception:
        attrs = ()
    try:
        log_facts = dict(_guide_log_facts(
            run.log_bytes, run.log_kind, run.csv_columns,
            run.filter_spec or (), run.log_hash, attrs,
            tuple(run.cost_columns or ())))
    except Exception:
        log_facts = {"has_log": True}
    return _guide.facts(
        log_facts, filter_spec=run.filter_spec, mined=run.mined,
        dashboards=_guide.dashboards_in(run.dash_snapshot),
        split_attr=run.split_attribute,
        split_verdict=ss.get("_guide_split_verdict"),
        population=run.population,
        performer_attr=run.resource_attribute,
        overlay_heat=run.overlay_heatmap, cost_columns=run.cost_columns,
        cost_candidates=run.cost_candidates,
        cost_model=_costwin.active(ss), prune_on=ss.get("cfg_prune_on"),
        notation=run.notation, log_name=run.log_name,
        views_seen=ss.get("_guide_views_seen"),
        ever_saved=ss.get("_guide_ever_saved"),
        saved_fingerprint=ss.get("_guide_saved_fp"),
        config_fingerprint=ss.get("_guide_cfg_fp"))


def _guide_inline(ctx: str, here: Optional[str] = None, *,
                  advised: Optional[Tuple] = None) -> None:
    """🧭 Next steps here (#194): the cards of this view or window — those
    that apply now with their evidence and button, then the others in one
    line each — from the facts the last run computed (nothing new is
    computed here). ``here`` is the window it is drawn in: a card that
    opens another tab of the same window switches tab in place.

    ``advised`` is given by the Split window: what the advisor has just
    run on. That window opens before this run's facts exist, so its panel
    shows only for facts about the same filter, log and columns, with the
    advisor's verdict replaced by the one of this run (or by none)."""
    ss = st.session_state
    facts = ss.get("_guide_facts_last")
    about = ss.get("_guide_facts_for")
    # Those of the open log only: a window drawn in the run that opens
    # another log would otherwise read the last log's.
    if not facts or not about or about[1] != ss.get("log_hash"):
        return
    if advised is not None:
        if about != advised:
            return
        facts = dict(facts, split_verdict=_guide.verdict_for(
            ss.get("_guide_split_verdict"), advised))
    rows = _guide.context_cards(facts, ctx)
    if not rows:
        return
    now = [x for x in rows if x[1] == "now"]
    other = [x for x in rows if x[1] != "now"]
    label = (f"🧭 Next steps here · {len(now)} suggested" if now
             else "🧭 Next steps here")
    with st.container(key=f"guide_here_{ctx}"):
        with st.expander(label, expanded=False):
            for r, status, text in now + other:
                a = r.action
                c1, c2 = st.columns([4, 1.3], vertical_alignment="center")
                mark = {"now": "", "done": ":green[:material/check:] ",
                        "later": ":gray[:material/schedule:] "}[status]
                c1.markdown(f"{mark}**{r.title}** — {text}"
                            if status == "now" else
                            f"{mark}{r.title} — :gray[{text}]")
                key = f"guide_here_{ctx}_{r.id}"
                if here and a.window == here and a.tab:
                    # Another tab of this window: switch in place.
                    c2.button(a.label, key=key, width="stretch",
                              type="tertiary" if status != "now"
                              else "secondary",
                              on_click=ss.__setitem__, args=(_fw.TAB, a.tab))
                elif here and a.window == here:
                    c2.caption("this window")
                elif here and a.view == here and not a.window:
                    c2.caption("this view")
                elif c2.button(a.label, key=key, width="stretch",
                               type="tertiary" if status != "now"
                               else "secondary"):
                    ss.pop(_SAVE_OPEN, None)     # the button leaves Save…
                    _guide_do(r.id, facts)
                    st.rerun()
            if here and here in _guide.WINDOWS:
                st.caption("A button that opens another window or view "
                           "leaves this one; changes not applied are "
                           "dropped.")


def _guide_do(rule_id: str, facts) -> None:
    """A card's button: set what the rule sets, then ask for its view and
    window (opened on the next run, where each window has its opener)."""
    ss = st.session_state
    act = _guide.rule_by_id(rule_id).action
    for k, v in (act.set(facts) if act.set else {}).items():
        ss[k] = v
        if f"_keep::{k}" in ss:          # a sticky widget's mirror
            ss[f"_keep::{k}"] = v
    if act.tab:
        ss[_fw.TAB] = act.tab
    if act.window == "decomp":
        _decomp_open(ss.get("cfg_decomp_preset", "auto"))
        ss["cfg_decomp_preset"] = "Custom"
    elif act.window:
        ss[f"_{act.window}_requested"] = True
    if act.view:
        ss["goto_view"] = act.view


_GUIDE_CSS = """
<style>
/* The journey: one chip per stage, clickable. Done = green outline and a
   tick; the first stage not done = green fill; the open page = bold and
   underlined. */
[class*="st-key-guide_stage_"] button{min-height:0;padding:2px 12px;
  border-radius:14px;font-size:13px}
[class*="st-key-guide_stage_"] button p{font-size:13px}
.st-key-guide_strip [class*="-done"] button{
  color:var(--pm-view-fg,#1e6b3a);border-color:var(--pm-view-bd,#2e8b57)}
.st-key-guide_strip [class*="-current"] button{
  background:var(--pm-view-bg,#e3f1e7);color:var(--pm-view-fg,#1e6b3a);
  border-color:var(--pm-view-bd,#2e8b57);font-weight:600}
.st-key-guide_strip [class*="-open"] button p{font-weight:700;
  text-decoration:underline;text-underline-offset:3px}
.st-key-guide_stage_now button{background:var(--pm-guide-bg,#ffcf33);
  color:var(--pm-guide-fg,#3d2a00);border-color:var(--pm-guide-bd,#d9a400)}
</style>"""

_GUIDE_STATUS = {"now": ":orange-badge[Suggested now]",
                 "done": ":green-badge[:material/check: Done]",
                 "later": ":gray-badge[Not needed yet]"}


def _guide_card(rule, status: str, text: str, facts, primary: bool,
                show_stage: bool = False) -> None:
    """One card: title, stage or status, why, its evidence (or what was
    done, or when it appears), and its button."""
    with st.container(border=True, height="stretch"):
        badge = (f":gray-badge[{dict(_guide.STAGES)[rule.stage]}]"
                 if show_stage else _GUIDE_STATUS[status])
        st.markdown(f"**{rule.title}** {badge}")
        st.caption(rule.why)
        icon = {"now": ":material/fact_check:", "done": ":material/check:",
                "later": ":material/schedule:"}[status]
        st.markdown(f"{icon} {text}")
        if st.button(rule.action.label, key=f"guide_go_{rule.id}",
                     type="primary" if primary else "secondary"):
            _guide_do(rule.id, facts)
            st.rerun()


def _guide_grid(items) -> None:
    for row in range(0, len(items), 2):
        cols = st.columns(2)
        for col, item in zip(cols, items[row:row + 2]):
            with col:
                item()


@st.dialog("🧭 Next steps", width="large")
def _guide_dialog(facts, view: str) -> None:
    ss = st.session_state
    st.html(_GUIDE_CSS)
    page = ss.get("_guide_stage") or "now"
    steps = _guide.journey(facts)
    # The strip: "Suggested now", then every stage — each one opens its
    # page, so a stage already done (or never needed) can still be entered.
    with st.container(key="guide_strip", horizontal=True, gap="small"):
        st.button("Suggested now", icon="🧭", key="guide_stage_now",
                  on_click=ss.__setitem__, args=("_guide_stage", "now"))
        for sid, label, state in steps:
            mark = "✓ " if state == "done" else ""
            with st.container(key=f"guide_chip_{sid}-{state}"
                              + ("-open" if page == sid else ""),
                              width="content"):
                st.button(mark + label, key=f"guide_stage_{sid}",
                          on_click=ss.__setitem__, args=("_guide_stage", sid))
    if page == "now":
        st.caption("Suggestions from this log and what you have done so "
                   "far. Click a stage above to see all of its steps. "
                   "Nothing changes until you click a button.")
        cards = _guide.suggest(facts, 4)
        if not cards:
            st.caption("Nothing to suggest: every step that applies to this "
                       "log has been taken.")
        _guide_grid([
            (lambda c=c, i=i: _guide_card(c.rule, "now", c.evidence, facts,
                                          primary=(i == 0), show_stage=True))
            for i, c in enumerate(cards)])
    else:
        label = dict(_guide.STAGES)[page]
        st.caption(f"Every step of **{label}**: what applies now, what is "
                   "done, and when the others become useful. Each button "
                   "opens the feature, needed or not.")
        _guide_grid([
            (lambda r=r, s=s, t=t: _guide_card(r, s, t, facts,
                                               primary=False))
            for r, s, t in _guide.stage_cards(facts, page)])
    lines = _guide.VIEW_FEATURES.get(view) or ()
    if lines:
        st.markdown(f"**In the {view} view you can also**")
        st.markdown("\n".join(f"- {t}" for t in lines))
    st.markdown("**Learn**")
    st.markdown(" · ".join(f"[{t}]({u})" for t, u in _guide.LEARN))


# ---- The start page (#194 follow-up): what the tool can do, before a log ----

#: The samples the start page offers, in order: the question each one
#: answers (#262), then what it shows off.
_START_SAMPLES = (
    ("ClaimsPaymentLog", "Insurance claims",
     "Where do claims wait, and what does each path cost?",
     "5,600 claims with roles, performers, costs and start times: every "
     "view has something to show."),
    ("RefundProcess", "Customer refunds",
     "Do the three channels handle a refund the same way?",
     "Three channels and back-to-back repeats: cleaning, then a family of "
     "models per channel."),
    ("Procure-to-Pay", "Procure to pay",
     "How long is the work itself, and who hands over to whom?",
     "Purchasing with start and complete times, roles and resources: "
     "service times and hand-overs."),
)

#: The gallery: (screenshot in web/, crop box as fractions (left, top,
#: right, bottom) — the screenshots show a whole earlier interface, the
#: crop keeps what they are about —, title, what it shows, view).
_START_GALLERY = (
    ("PM4Py-UCM-Model.png", (0.19, 0.37, 0.96, 0.89),
     "A Use Case Map, mined",
     "Maps, stubs and responsibilities from the log; a heat-map of times or "
     "costs; export to jUCMNav or BPMN.", "Model"),
    ("PM4Py-UCM-Scenarios.png", (0.18, 0.02, 1.0, 0.68), "Scenarios",
     "Executable scenarios, conditions mined on the forks, and the cases "
     "that do not fit.", "Scenarios"),
    ("PM4Py-UCM-Simulation.png", (0.17, 0.38, 0.96, 0.99), "Simulation",
     "Cases replayed or simulated through the model.", "Scenarios"),
    ("PM4Py-UCM-Family.png", (0.5, 0.0, 1.0, 1.0), "A family of models",
     "One model per value of an attribute, side by side.", "Family"),
    ("PM4Py-UCM-Compare.png", (0.17, 0.0, 1.0, 0.72), "Compare",
     "What differs between two members: activities, paths, times.",
     "Family"),
    ("PM4Py-UCM-Handover.png", (0.0, 0.0, 0.95, 0.6), "Hand-over of work",
     "Who hands work to whom, with what delay and cost.", "Organisation"),
    ("PM4Py-UCM-Dashboard.png", (0.19, 0.08, 0.98, 0.95), "Dashboards",
     "Suggested from the log, or your own charts and ƒ metrics.",
     "Dashboards"),
)


def _image(data, alt: str = "") -> None:
    """A picture as wide as its container, with a text alternative
    (#260): ``st.image`` writes an ``<img>`` without ``alt``. *data* is
    PNG bytes or SVG markup; *alt* stays empty when the text beside the
    picture already says what it shows."""
    if isinstance(data, str):
        mime, raw = "image/svg+xml", data.encode("utf-8")
    else:
        mime, raw = "image/png", bytes(data)
    st.markdown(
        f'<img src="data:{mime};base64,'
        f'{base64.b64encode(raw).decode("ascii")}" '
        f'style="width:100%; height:auto; display:block;" '
        f'alt="{html.escape(alt, quote=True)}" />',
        unsafe_allow_html=True)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _thumbnail(path: str, crop=(0.0, 0.0, 1.0, 1.0),
               width: int = 720) -> bytes:
    """A screenshot cropped to its subject and scaled down for the gallery
    (the originals are up to 2560 px wide)."""
    from PIL import Image
    im = Image.open(path)
    l, t, r, b = crop
    im = im.crop((round(l * im.width), round(t * im.height),
                  round(r * im.width), round(b * im.height)))
    # One shape for every card (16:9): keep the top of a tall crop, the
    # middle of a wide one.
    h = round(im.width * 9 / 16)
    if im.height > h:
        im = im.crop((0, 0, im.width, h))
    else:
        w = round(im.height * 16 / 9)
        x = (im.width - w) // 2
        im = im.crop((x, 0, x + w, im.height))
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)),
                       Image.LANCZOS)
    buf = io.BytesIO()
    im.convert("RGB").save(buf, format="JPEG", quality=85)
    return buf.getvalue()


# ---- The tutorial (#293) -------------------------------------------------------
# The missions are a table in ucm_app/tutorial.py; here, the facts they
# read, the purple button, the window, the mission strip above the view and
# the start page's invitation. Separate from 🧭 Next steps: its own window,
# button and state (``_tut``, a plain dict, session-only for now).

_TUT_CSS = """
<style>
/* The tutorial is purple, in a few shades (--pm-tut-*): no other part of
   the app uses it. */
.st-key-tut_strip{background:var(--pm-tut-bg,#f5effc);
  border:2px solid var(--pm-tut-bd,#6b36a8);border-radius:10px;
  padding:10px 14px}
.st-key-tut_strip .pm-tut-k,.st-key-tut_invite .pm-tut-k,
.pm-tut-k{color:var(--pm-tut-fg,#4a2380);font-weight:700}
.pm-tut-big{font-size:1.15rem}
[class*="st-key-tut_go_"] button,[class*="st-key-tut_small_"] button{
  border-color:var(--pm-tut-bd,#6b36a8);color:var(--pm-tut-fg,#4a2380)}
[class*="st-key-tut_main_"] button{
  background:var(--pm-tut-fill,#6b36a8);color:var(--pm-tut-on,#fff);
  border-color:var(--pm-tut-fill,#6b36a8);font-weight:600}
[class*="st-key-tut_main_"] button:hover{
  background:var(--pm-tut-fg,#4a2380);color:var(--pm-tut-on,#fff);
  border-color:var(--pm-tut-fg,#4a2380)}
[class*="st-key-tut_ans_"] button{min-height:44px}
[class*="st-key-tut_ans_"][class*="-right"] button{
  border:2px solid var(--pm-tut-bd,#6b36a8);
  background:var(--pm-tut-mid,#e4d6f5);color:var(--pm-tut-fg,#4a2380);
  font-weight:600;opacity:1}
[class*="st-key-tut_m_"] button{justify-content:flex-start;text-align:left;
  min-height:0;padding:2px 6px}
[class*="st-key-tut_m_"] button>div{justify-content:flex-start;width:100%}
[class*="st-key-tut_m_"][class*="-done"] button p,
[class*="st-key-tut_m_"][class*="-active"] button p{
  color:var(--pm-tut-fg,#4a2380)}
[class*="st-key-tut_m_"][class*="-active"] button{
  background:var(--pm-tut-mid,#e4d6f5)}
.st-key-tut_invite,.st-key-tut_continue,.st-key-tut_cases{
  background:var(--pm-tut-bg,#f5effc);
  border:1px solid var(--pm-tut-bd,#6b36a8);border-radius:10px;
  padding:12px 16px}
</style>"""


def _tut_state(create: bool = True):
    """The learner's progress: a plain dict in the session."""
    ss = st.session_state
    if "_tut" not in ss and create:
        ss["_tut"] = _tut.new_state()
    return ss.get("_tut")


def _tut_facts(run: Optional["_guide.Run"] = None) -> Dict[str, Any]:
    """The facts the missions read, for this run: those of 🧭 Next steps
    and the tutorial's own (``tutorial.facts``, which is pure). Here: what
    the script holds at this point of the run (``run``; none on the start
    page) and what the session holds, the two things a run records (the
    view it shows, the dashboard mission's baseline), and the lists,
    computed only when wanted. No log: nothing but that."""
    ss = st.session_state
    if "log_bytes" not in ss:
        return {"has_log": False}
    try:
        guide_facts = dict(_guide_facts(run))
    except Exception:
        return {"has_log": True, "log_name": ss.get("log_name")}
    file_hash = run.log_hash
    spec = dict(run.filter_spec or ())
    m = run.mined or {}
    fit = m.get("fit") or {}
    state = _tut_state(create=False) or {}
    view = _views.current(ss)
    seen = _tut_note_view(file_hash, view)
    # Read before the view bar, where this run has not gathered the
    # dashboards yet: the bridge's last snapshot is in the session.
    stored = _guide.dashboards_in(ss.get("dashboards_snapshot"))
    before = _tut_arm_dashboards(
        state, file_hash, _tut.dashboards_count(guide_facts, stored), view)
    lists, handover = _tut_lists(state, run)
    return _tut.facts(
        guide_facts, log_hash=file_hash, log_name=ss.get("log_name"),
        sample=_tut_sample_label(),
        # The replay's own two counts: with *Drop the cases on removed
        # paths* the map is mined and replayed on fewer cases than the
        # log holds.
        replay_total=fit.get("total_cases"),
        replay_fitting=fit.get("fitting_cases"),
        saved_hash=ss.get("_tut_saved_hash"), views_seen=seen,
        dashboards_stored=stored, dashboards_before=before,
        variant_ranks=spec.get("variant_ranks"),
        privacy=spec.get("pseudonymise"),
        performer_attr=run.resource_attribute,
        lists=lists, handover=handover)


def _tut_note_view(log_hash, view: str) -> Tuple[str, ...]:
    """Record that this run shows ``view`` on this log, and return the
    views seen on it. The view counts as seen now: the guide notes it once
    the bar is drawn, after the tick, and the strip would say "not detected
    yet" on the very view the mission asked for until the next click."""
    seen = st.session_state.setdefault("_tut_views", {}).setdefault(
        log_hash, set())
    seen.add(view)
    return tuple(sorted(seen))


def _tut_arm_dashboards(state, log_hash, count: int, view: str
                        ) -> Optional[int]:
    """While the dashboard mission runs, keep its baseline
    (``tutorial.dashboard_baseline``) in the session and return the count
    it wants one more than; ``None`` for any other mission."""
    if state.get("active") != "dashboard":
        return None
    ss = st.session_state
    d = ss["_tut_dash"] = _tut.dashboard_baseline(
        ss.get("_tut_dash"), log_hash=log_hash, count=count,
        on_dashboards_view=view == "Dashboards")
    return d["before"]


def _tut_lists(state, run: "_guide.Run"
               ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """``(ranked lists, hand-over lists)``, each ``None`` when it is not
    computed. The ranked lists cost a pass over the log: only while a
    mission with questions is running, and on the cases the map is about
    (without those the infrequent paths dropped), like the overlay."""
    if not _tut.wants_lists(state):
        return None, None
    ss = st.session_state
    m = run.mined or {}
    lists = handover = None
    try:
        lists = _tutorial_log_facts(
            run.log_bytes, run.log_kind, run.csv_columns,
            run.filter_spec or (), run.log_hash,
            tuple(run.cost_columns or ()),
            str(run.resource_attribute or ""),
            str(run.clock_calendar_json or ""),
            tuple(m.get("dropped_case_ids") or ()))
    except Exception:
        pass
    # The hand-over questions read the network the Organisation view
    # draws: only once that view asked for it (it is then cached).
    try:
        if (ss.get(_handover_flag(run.log_hash)) and m.get("jucm")
                and not run.split_attribute
                and str(run.resource_attribute or "").strip()):
            paths = m.get("repaired_paths")
            handover = _tut.handover_facts(_handover_network(
                run.log_bytes, run.log_kind, run.csv_columns,
                run.noise_threshold, run.filter_spec, run.prune_spec,
                run.resource_attribute,
                _arg_fingerprint(sorted(paths.items()) if paths else None),
                paths, run.log_hash, run.cost_columns,
                run.clock_calendar_json))
    except Exception:
        pass
    return lists, handover


def _tut_sample_label() -> str:
    """The bundled sample the open log IS ("" for any other log): same
    name and same bytes, as the project's own test, or the event log the
    wide sample was converted to in this session. A log that only shares
    a sample's name is not the sample."""
    ss = st.session_state
    if "log_bytes" not in ss:
        return ""
    name, fh = ss.get("log_name"), ss.get("log_hash")
    if fh and ss.get("_tut_wide_hash") == fh:
        return _tut.WIDE
    for label, path in _sample_paths().items():
        try:
            if path.name == name and _sample_fingerprint(
                    str(path), path.stat().st_mtime) == fh:
                return label
        except OSError:
            continue
    return ""


def _tut_other_log(m) -> bool:
    """Whether mission ``m`` runs on a sample and another log is open."""
    ss = st.session_state
    return ("log_bytes" in ss and m.id not in _tut.OPENS_ITS_LOG
            and _tut_sample_label() != m.log)


def _tut_ask() -> None:
    st.session_state["_tut_requested"] = True


def _tut_button(layout: str) -> None:
    """The purple Tutorial button, beside 🧭 Next steps (#295)."""
    s = _tut_state(create=False)
    done, total = _tut.counts(s or {})
    label = f"Tutorial · {done} of {total}" if done else "Tutorial"
    st.button(label, icon=":material/school:", key=f"tut_btn_{layout}",
              width="stretch" if layout == "narrow" else "content",
              on_click=_tut_ask,
              help="Short missions on the insurance claims sample, each "
                   "checked by the app. Separate from Next steps.")


def _tut_start(mission_id: str) -> None:
    """Start a mission: it shows above the view. With no log open, every
    mission but the three that are about opening one opens its sample. A
    log that is open is never replaced here: the strip says so and offers
    the sample, with a warning (the work on that log may not be saved)."""
    ss = st.session_state
    m = _tut.by_id(mission_id)
    if m is None:
        return
    s = _tut_state()
    if s.get("active") and s["active"] != mission_id:
        _tut.leave(s)
    _tut.start(s, mission_id)
    ss["_tut_collapsed"] = False
    ss.pop("_tut_just_done", None)
    if mission_id == "dashboard":
        ss.pop("_tut_dash", None)
        ss["dash_bridge_nonce"] = int(ss.get("dash_bridge_nonce", 0)) + 1
    if mission_id not in _tut.OPENS_ITS_LOG and "log_bytes" not in ss:
        _start_open_sample(m.log)


def _tut_go(mission_id: str) -> None:
    """A mission's button: open its window and view (the guide's doors)."""
    ss = st.session_state
    m = _tut.by_id(mission_id)
    if m is None or m.action is None:
        return
    act = m.action
    if act.tab:
        ss[_fw.TAB] = act.tab
    if act.window:
        ss[f"_{act.window}_requested"] = True
    if act.view and "log_bytes" in ss:
        ss["goto_view"] = act.view
    _tut.record(_tut_state(), m.id, "show_me", act.label)


def _tut_answer(index: int, choice: str) -> None:
    _tut.answer(_tut_state(), st.session_state.get("_tut_facts_last") or {},
                index, choice)


def _tut_skip() -> None:
    nxt = _tut.skip(_tut_state())
    if nxt:
        _tut_start(nxt)


def _tut_check() -> None:
    """"Check again": the run this click starts looks again, and the
    dashboards bridge reads the browser's dashboards anew (it only does so
    when asked: the same nonce as the Save window's refresh)."""
    ss = st.session_state
    ss["_tut_check"] = True
    ss["dash_bridge_nonce"] = int(ss.get("dash_bridge_nonce", 0)) + 1


def _tut_leave() -> None:
    _tut.leave(_tut_state())
    st.session_state.pop("_tut_just_done", None)


def _tut_position(m) -> str:
    ms = _tut.stage_missions(m.stage)
    return (f"{_tut.stage_label(m.stage)} {ms.index(m) + 1} of {len(ms)}")


def _tut_tick(facts) -> None:
    """Once per run, before anything of the tutorial is drawn: keep this
    run's facts for the answer buttons, note what the app detects, and
    complete the running mission when its state holds and its questions
    are answered. Then the browser's copy (#299), so that it holds what
    this run found."""
    ss = st.session_state
    ss["_tut_facts_last"] = facts
    pending = ss.pop(_TUT_PENDING, None)
    if pending:
        try:
            _tut.adopt(_tut_state(), _tut.load(pending.encode("ascii")))
        except (ValueError, UnicodeError):
            pass                        # not ours to report: the project opened
    s = _tut_state(create=False)
    checking = ss.pop("_tut_check", False)
    ss.pop(_TUT_RECHECK, None)
    if s:
        had = set(_tut.earned(s))
        finished = _tut.refresh(s, facts)
        if finished:
            s["active"] = None
            ss["_tut_just_done"] = finished
            new = [b_[1] for b_ in _tut.BADGES
                   if b_[0] in _tut.earned(s) and b_[0] not in had]
            ss["_tut_new_badge"] = new[0] if new else None
            ss["_tut_celebrate"] = time.time()
            try:
                st.toast(f"{_tut.praise(s)} Mission complete: "
                         f"{_tut.by_id(finished).title}",
                         icon=":material/celebration:")
            except Exception:
                pass
        elif checking and s.get("active"):
            # "Check again" and still nothing: what the browser holds (the
            # dashboards) reaches the app after this run. Its bridge runs
            # the app once more if that has changed.
            ss[_TUT_RECHECK] = int(facts.get("dashboards") or 0)
    if _TUTBRIDGE_OK:
        ss[_BRIDGES_INLINE] = True
        try:
            _run_tutorial_bridge()
        except Exception:  # a bridge hiccup must never break the app
            pass
        finally:
            ss.pop(_BRIDGES_INLINE, None)


def _tut_strip(facts) -> None:
    """The running mission (#296): a purple strip in the page's flow, above
    the view. An ordinary container: no overlay, no component."""
    ss = st.session_state
    s = _tut_state(create=False)
    if not s:
        return
    just = _tut.by_id(ss.get("_tut_just_done") or "")
    m = _tut.by_id(s.get("active") or "")
    if m is None and just is None:
        return
    st.html(_TUT_CSS)
    with st.container(key="tut_strip"):
        if m is None:
            done, total = _tut.counts(s)
            a, b = _tut.stage_counts(s, just.stage)
            st.markdown(
                f'<span class="pm-tut-k pm-tut-big">:material/celebration: '
                f"{_tut.praise(s)} Mission complete</span> &nbsp; "
                f"**{html.escape(just.title)}**", unsafe_allow_html=True)
            # Why it counted: what the app saw, and the answers given.
            got = []
            found = _tut.detected(just, facts)
            if just.done is not None and found:
                got.append(f"the app saw that {found}")
            for i, q in enumerate(just.questions):
                given = (s.get("answers") or {}).get(str(i)) or {}
                if given.get("choice"):
                    got.append(f"you answered *{given['choice']}* to "
                               f"“{_tut.question_text(q, facts)}”")
            if got:
                st.markdown(":material/check_circle: " + "; ".join(got) + ".")
            if _tut.why(just):
                st.markdown(f":material/lightbulb: **Why it matters.** "
                            f"{_tut.why(just)}")
            badge = ss.get("_tut_new_badge")
            st.markdown(
                (f":material/military_tech: **New badge: {badge}.** "
                 if badge else "")
                + f"{_tut.stage_label(just.stage)}: {a} of {b} · "
                f"{done} of {total} in all"
                + (" · the whole tutorial is done!" if done == total else ""))
            # Balloons for a badge, in the runs of the few seconds after
            # the completion and never later: the first run is often
            # replaced at once by another (a bridge's), which would take
            # them away before they are seen.
            if time.time() - float(ss.get("_tut_celebrate") or 0) < 4 and (
                    badge or done == total):
                st.balloons()
            else:
                ss.pop("_tut_celebrate", None)
            nxt = _tut.next_mission(s, after=just.id)
            with st.container(horizontal=True, gap="small"):
                if nxt is not None:
                    st.button(f"Next: {nxt.title}", key="tut_main_next",
                              icon=":material/arrow_forward:",
                              on_click=_tut_start, args=(nxt.id,))
                st.button("All missions", key="tut_small_all",
                          on_click=_tut_ask)
                st.button("Close", key="tut_small_close",
                          on_click=_tut_leave)
            return
        collapsed = bool(ss.get("_tut_collapsed"))
        with st.container(horizontal=True, gap="small",
                          vertical_alignment="center"):
            st.markdown(
                f'<span class="pm-tut-k">Mission · '
                f"{html.escape(_tut_position(m))}</span> &nbsp; "
                f"**{html.escape(m.title)}**", unsafe_allow_html=True)
            st.space("stretch")
            st.button("Expand" if collapsed else "Collapse",
                      key="tut_small_fold",
                      on_click=ss.__setitem__,
                      args=("_tut_collapsed", not collapsed))
            st.button("Leave the tutorial", key="tut_small_leave",
                      on_click=_tut_leave)
        if collapsed:
            return
        if m.story:
            st.markdown(f"*{m.story}*")
        st.markdown(m.goal)
        wrong_log = (m.id not in _tut.OPENS_ITS_LOG
                     and not _tut.on_log(facts, m.log))
        if wrong_log:
            if facts.get("has_log"):
                st.markdown(
                    ":material/warning: This mission runs on the claims "
                    f"sample, and **{facts.get('log_name') or 'another log'}"
                    "** is open. Opening the sample replaces it in this "
                    "session: **Save…** your work first if you want to keep "
                    "it. Nothing is checked on another log.")
            st.button("Open the claims sample", key="tut_go_sample",
                      on_click=_start_open_sample, args=(m.log,))
        found = None if wrong_log else _tut.detected(m, facts)
        if m.done is not None and not wrong_log:
            st.markdown(
                f":material/check_circle: Detected: {found}." if found
                else ":material/pending: Not detected yet: the app checks "
                     "this step by itself.")
        answers = s.get("answers") or {}
        open_question = False
        if found is not None and not wrong_log:
            for i, q in enumerate(m.questions):
                got = _tut.ask(m, facts, i)
                st.markdown(f"**{_tut.question_text(q, facts)}**")
                if got is None:
                    st.caption("The app cannot ask this on the log as it "
                               "is now. Skip the mission, or undo the last "
                               "change.")
                    open_question = True
                    break
                options, right = got
                given = answers.get(str(i)) or {}
                solved = _tut.solved(s, m, facts, i)
                with st.container(horizontal=True, gap="small"):
                    for k, option in enumerate(options):
                        mark = "-right" if solved and option == right else ""
                        st.button(
                            option, key=f"tut_ans_{m.id}_{i}_{k}{mark}",
                            disabled=solved, on_click=_tut_answer,
                            args=(i, option))
                if solved:
                    st.markdown(f":material/check_circle: Right: "
                                f"*{right}*.")
                    continue
                if given and given.get("right"):
                    st.markdown(
                        ":material/sync: The log has changed since you "
                        f"answered *{given.get('choice')}*: the numbers are "
                        "not the same any more. Please answer again.")
                elif given:
                    st.markdown(":material/lightbulb: " + _tut.retry(
                        str(given.get("choice")), q.hint))
                open_question = True
                break
        with st.container(horizontal=True, gap="small"):
            here = (m.action is not None and not m.action.window
                    and m.action.view == ss.get("view"))
            if m.action is not None and not here and (
                    found is None or open_question):
                st.button(m.action.label, key=f"tut_go_{m.id}",
                          icon=":material/arrow_outward:",
                          on_click=_tut_go, args=(m.id,))
            if m.done is not None and found is None and not wrong_log:
                st.button("Check again", key="tut_small_check",
                          icon=":material/refresh:",
                          on_click=_tut_check,
                          help="Done it, and the line above still says "
                               "\"not detected\"? The app looks again. "
                               "Needed for what happens inside a view, "
                               "such as adding a dashboard.")
            st.button("Skip", key="tut_small_skip", on_click=_tut_skip)


def _tut_mission_button(m, s) -> None:
    done = _tut.is_done(s, m.id)
    active = s.get("active") == m.id
    icon = (":material/check_circle:" if done else
            ":material/play_circle:" if active else
            ":material/radio_button_unchecked:")
    state = "-done" if done else "-active" if active else ""
    if st.button(m.title, key=f"tut_m_{m.id}{state}", icon=icon,
                 type="tertiary", width="stretch",
                 help=f"About {m.minutes} min"
                      + (" · done" if done else "")):
        _tut_start(m.id)
        st.rerun()


# Closing the window runs the app again: what was loaded, reset or named
# inside shows on the Tutorial button and reaches the browser's copy.
@st.dialog("Tutorial", width="large", on_dismiss="rerun")
def _tut_dialog(facts) -> None:
    ss = st.session_state
    s = _tut_state()
    st.html(_TUT_CSS)
    done, total = _tut.counts(s)
    st.caption("Short missions on one log: the insurance claims sample, and "
               "its wide-table version. Take them in any order, and leave "
               "at any time. The app checks each one for you.")
    with st.container(key="tut_count"):
        st.markdown(f'<span class="pm-tut-k">{done} of {total} done</span>',
                    unsafe_allow_html=True)
    # Fixed labels: a tab whose label changes is a new tab to Streamlit,
    # and the window would jump back to the first one after a load.
    if "log_bytes" in ss and _tut_sample_label() != _tut.SAMPLE:
        st.caption(
            f":material/info: The missions run on the claims sample, and "
            f"**{ss.get('log_name')}** is open. Starting one does not "
            "replace your log: the mission offers the sample, and says to "
            "save your work first. Three missions have you open a log "
            "yourself: *Open the claims sample*, *Convert the wide claims "
            "table* and the case file *A table that is not a log*.")
    tab_m, tab_j = st.tabs(["Missions", "My journey"])
    with tab_m:
        cur = _tut.by_id(s.get("active") or "") or _tut.next_mission(s)
        if cur is not None:
            with st.container(key="tut_continue"):
                running = s.get("active") == cur.id
                st.markdown(
                    f'<span class="pm-tut-k">'
                    f'{"Where you left off" if running or done else "Start here"}'
                    f" · {html.escape(_tut_position(cur))}</span>",
                    unsafe_allow_html=True)
                st.markdown(f"**{cur.title}** · about {cur.minutes} min")
                st.caption(cur.story or cur.goal)
                if st.button("Continue" if running else "Start",
                             key="tut_main_start",
                             icon=":material/play_arrow:"):
                    _tut_start(cur.id)
                    st.rerun()
        stages = list(_guide.STAGES)
        for row in range(0, len(stages), 3):
            cols = st.columns(3)
            for col, (sid, label) in zip(cols, stages[row:row + 3]):
                a, b = _tut.stage_counts(s, sid)
                with col.container(border=True, height="stretch"):
                    st.markdown(
                        f'<span class="pm-tut-k">'
                        f"{stages.index((sid, label)) + 1} · "
                        f"{html.escape(label)}</span> &nbsp; {a} of {b}",
                        unsafe_allow_html=True)
                    for m in _tut.stage_missions(sid):
                        _tut_mission_button(m, s)
        a, b = _tut.stage_counts(s, _tut.CASE)
        with st.container(key="tut_cases"):
            st.markdown(f'<span class="pm-tut-k">Case files</span> &nbsp; '
                        f"{a} of {b}", unsafe_allow_html=True)
            st.caption("Longer questions on the same claims log. Each needs "
                       "several features together.")
            for row in range(0, len(_tut.CASE_FILES), 3):
                cols = st.columns(3)
                for col, m in zip(cols, _tut.CASE_FILES[row:row + 3]):
                    with col:
                        _tut_mission_button(m, s)
                        st.caption(m.story)
                        st.markdown(" ".join(f":gray-badge[{t}]"
                                             for t in m.features))
    with tab_j:
        _image(_tut.journey_svg(s, _theme),
               alt="The tutorial as a Use Case Map: one cross per stage, "
                   f"with its missions under it. {done} of {total} done.")
        got = [b[1] for b in _tut.BADGES if b[0] in _tut.earned(s)]
        _image(_tut.badges_svg(s, _theme),
               alt="Badges. Earned: " + (", ".join(got) or "none yet") + ".")
        st.markdown('<span class="pm-tut-k">Keep and share your progress'
                    "</span>", unsafe_allow_html=True)
        st.caption("Progress is kept in this browser. A saved project "
                   "carries it only when you tick *Include my tutorial "
                   "progress* in **Save…**. A progress file carries it to "
                   "another browser or computer. "
                   "The file is lightly scrambled so that it is not edited "
                   "by accident; it is not a security feature.")
        s["name"] = st.text_input(
            "Your name (optional, printed on the summary)",
            value=s.get("name") or "", key="tut_name", max_chars=80)
        c1, c2, c3 = st.columns(3)
        c1.download_button(
            "Save a progress file", data=_tut.dump(s),
            file_name="pm4py-ucm-tutorial.progress", mime="text/plain",
            key="tut_go_save", icon=":material/save:", width="stretch",
            on_click="ignore",
            help="To continue elsewhere, or as a backup.")
        c2.download_button(
            "Download a summary", data=_tut.summary_html(s),
            file_name="pm4py-ucm-tutorial-summary.html", mime="text/html",
            key="tut_go_summary", icon=":material/description:",
            width="stretch", on_click="ignore",
            help="A readable page: what was done, and when. Print it to "
                 "PDF from the browser.")
        c3.download_button(
            "Download my activity log", data=_tut.events_csv(s),
            file_name="pm4py-ucm-tutorial-log.csv", mime="text/csv",
            key="tut_go_log", icon=":material/table_rows:", width="stretch",
            on_click="ignore",
            help="One row per event (opened, answered, completed…), with "
                 "its time. The learner id is the case: logs collected "
                 "from a class open as one event log.")
        # A new uploader after a reset: the one that still held a file
        # would load it again.
        up = st.file_uploader(
            "Load a progress file…", type=None,
            key=f"tut_upload_{int(ss.get('_tut_upload_n') or 0)}")
        if up is not None:
            data = up.getvalue()
            mark = hashlib.sha256(data).hexdigest()
            try:
                other = _tut.load(data)
            except ValueError as exc:
                st.error(str(exc))
            else:
                if ss.get("_tut_loaded") != mark:
                    ss["_tut_loaded_n"] = _tut.merge(s, other)
                    ss["_tut_loaded"] = mark
                    # The name field shows the loaded name: its own kept
                    # value would write the old one back.
                    ss.pop("tut_name", None)
                    # The window only: an app rerun would close it before
                    # the line below is read.
                    st.rerun(scope="fragment")
                n = int(ss.get("_tut_loaded_n") or 0)
                st.success(f"Loaded: {n} mission{'s' if n != 1 else ''} "
                           "added to what was done here." if n else
                           "Loaded: nothing new, everything in the file was "
                           "already done here.")
        with st.popover("Reset my progress…"):
            st.caption("Forget everything done in the tutorial, in this "
                       "session and this browser. A saved progress file or "
                       "project is not touched.")
            if st.button("Reset", key="tut_small_reset"):
                ss["_tut"] = _tut.new_state()
                ss["_tut_clear"] = uuid.uuid4().hex     # this browser's copy
                ss.pop("_tut_just_done", None)
                ss.pop("_tut_loaded", None)
                ss.pop("tut_name", None)
                ss["_tut_upload_n"] = int(ss.get("_tut_upload_n") or 0) + 1
                st.rerun(scope="fragment")
    # The browser's copy, written by the window itself: what was loaded,
    # reset or named here is kept before the window says so, whether it is
    # closed or the page reloaded next. (The app's own bridge, on the main
    # path, does not run while only the window does.)
    if _TUTBRIDGE_OK:
        adopted = False
        try:
            # In a block of its own: the rule that hides a bridge hides the
            # block around it, which would otherwise be the whole window.
            with st.container():
                _save = (_tut.dump(s).decode("ascii")
                         if _tut.has_progress(s) else "")
                value = _tutbridge.sync_progress(
                    save=_save, clear_token=ss.get("_tut_clear", ""),
                    have=bool(ss.get(_TUT_BROWSER_READ)),
                    reset_ack=ss.get("_tut_reset_ack", ""),
                    key="tutorial_bridge_window",
                    **_tut_bridge_rev(_save, ss.get("_tut_clear", "")))
            if _tut_other_tab_reset(value):
                adopted = True          # the window shows the reset
            stored = _tutbridge.text(value)
            if stored and not ss.get(_TUT_BROWSER_READ):
                # The window was opened before the app had read what this
                # browser holds: take it in here, like the app's bridge.
                ss[_TUT_BROWSER_READ] = True
                adopted = _tut.adopt(s, _tut.load(stored.encode("ascii")),
                                     own=True) is not None
                ss.pop("tut_name", None)     # as after a loaded file
        except Exception:  # a bridge hiccup must never break the window
            pass
        if adopted:
            st.rerun(scope="fragment")


def _tut_invitation() -> None:
    """The start page's card (#297): an invitation, not a gate."""
    s = _tut_state(create=False)
    done, total = _tut.counts(s or {})
    st.html(_TUT_CSS)
    with st.container(key="tut_invite"):
        st.markdown('<span class="pm-tut-k">Prefer to learn by doing?</span>',
                    unsafe_allow_html=True)
        st.markdown(
            f"A tutorial on the insurance claims sample: "
            f"{len(_tut.MISSIONS)} short missions and "
            f"{len(_tut.CASE_FILES)} case files, each checked by the app. "
            "Do one, do all, or leave at any time."
            + (f" You have done {done} of {total}." if done else ""))
        st.button("Open the tutorial", key="tut_main_invite",
                  icon=":material/school:", on_click=_tut_ask)
        st.caption("Started in another browser? **Load a progress file…** "
                   "is in the tutorial, under *My journey*.")


def _start_open_sample(label: str) -> None:
    """A sample card's button: an event log opens at once; a table goes to
    the Open window's column step."""
    path = _sample_paths().get(label)
    if path is None:
        return
    name, data = path.name, path.read_bytes()
    ss = st.session_state
    if _sample_has_layout(name):
        _go_wide(name, data)
        ss["_open_requested"] = True
    elif _normalise_log(name, data)[2] in _TABLE_KINDS:
        ss["_open_log"] = {"name": name, "data": data}
        ss["_open_step"] = "columns"
        ss["_open_requested"] = True
    else:
        _accept_log_bytes(name, data)
        _close_open_window(name)


def _did_you_know() -> None:
    """One feature, at random: drawn once per session (not at every rerun),
    from the guide's own catalogue (ucm_app.tips)."""
    ss = st.session_state
    if ss.get("_tip") not in _tips.all_tips():
        ss["_tip"] = _tips.pick()
    # Inline colour, not a callout box: highlighted, no taller than a line.
    # The label is in the page's ink: Streamlit's orange text on its orange
    # background reads 3 : 1.
    st.markdown(f":orange-background[:material/lightbulb: "
                f"**Did you know?** {ss['_tip']}]")
    # A tip whose feature has a mission links to it (#297).
    m = _tut.mission_for_tip(ss["_tip"])
    if m is not None and not _tut.is_done(_tut_state(create=False) or {},
                                          m.id):
        st.button(f"Try it in the tutorial: {m.title}", key="tut_go_tip",
                  icon=":material/school:", type="tertiary",
                  on_click=_tut_start, args=(m.id,),
                  help=f"A mission of about {m.minutes} min on the claims "
                       "sample, checked by the app.")


def _start_page() -> None:
    _tut_tick(_tut_facts())
    _tut_strip(st.session_state.get("_tut_facts_last") or {})
    st.markdown("## See how your process really runs")
    st.markdown(
        "PM4Py-UCM mines a **Use Case Map** from an event log: who does "
        "what, in which order, with which alternatives — then explains it "
        "with times, costs, scenarios, families of models and dashboards, "
        "and exports it to jUCMNav, BPMN or a Python pipeline.")
    _did_you_know()
    available = _sample_paths()
    st.markdown("#### Try a sample")
    cols = st.columns(len(_START_SAMPLES))
    for i, (col, (label, title, question, blurb)) in enumerate(
            zip(cols, _START_SAMPLES)):
        with col.container(border=True, height="stretch"):
            st.markdown(f"**{title}**")
            st.markdown(f"*{question}*")
            st.caption(blurb)
            tags = _SAMPLE_FEATURES.get(label) or ()
            if tags:
                st.markdown(" ".join(f":gray-badge[{t}]" for t in tags))
            st.button("Open", key=f"start_open_{label}",
                      icon=":material/play_arrow:",
                      type="primary" if i == 0 else "secondary",
                      disabled=label not in available,
                      on_click=_start_open_sample, args=(label,))
    c_own, _gap = st.columns([1, 3])
    if c_own.button("Open your own log…", icon=":material/folder_open:",
                    key="open_btn_main", width="stretch",
                    help="XES, CSV, Excel or Parquet, or a saved project."):
        _open_dialog()
    _tut_invitation()

    st.markdown("#### What you can do")
    shots = [g for g in _START_GALLERY if (_WEB_DIR / g[0]).exists()]
    for row in range(0, len(shots), 3):
        cols = st.columns(3)
        for col, (fname, crop, title, blurb, view) in zip(
                cols, shots[row:row + 3]):
            with col.container(border=True, height="stretch"):
                # Decorative: the title and the line below describe it.
                _image(_thumbnail(str(_WEB_DIR / fname), crop))
                st.markdown(f"**{title}** :gray-badge[{view}]")
                st.caption(blurb)

    st.markdown("#### The journey")
    st.caption("The **🧭 Next steps** button suggests what to do next at "
               "every stage, from your log's own numbers.")
    # The stage names only, as a strip that wraps on a narrow window (six
    # columns of text did not fit a phone); each one's line on hover.
    chips = " <i>›</i> ".join(
        f'<span title="{_html_escape_min(_guide.STAGE_BLURB.get(sid, ""))}">'
        f"{_html_escape_min(label)}</span>" for sid, label in _guide.STAGES)
    st.html(
        "<style>.pm-start-journey{display:flex;flex-wrap:wrap;gap:8px;"
        "align-items:center}.pm-start-journey span{padding:4px 14px;"
        "border-radius:14px;border:1px solid var(--pm-view-bd,#2e8b57);"
        "color:var(--pm-view-fg,#1e6b3a);font-weight:600;cursor:help}"
        ".pm-start-journey i{font-style:normal;"
        "color:var(--pm-muted,#999)}</style>"
        f'<div class="pm-start-journey">{chips}</div>')
    if st.session_state.pop("_tut_requested", False):
        _tut_dialog(_tut_facts())


@st.dialog("Save or export", width="large", on_dismiss=_save_dismissed)
def _save_window(doc, dash_snapshot):
    ss = st.session_state
    log_name, file_hash = doc.log.name, doc.log.sha256
    # The name of every file below: the log's, until it is changed. Kept in a
    # plain entry too: Streamlit drops the field's own value while the window
    # is closed, and the name should be there when it reopens.
    if ss.get("_save_name_for") != file_hash:
        ss["_save_name_keep"] = Path(log_name).stem or "project"
        ss["_save_name_for"] = file_hash
        ss.pop("save_name", None)
    if "save_name" not in ss:
        ss["save_name"] = ss["_save_name_keep"]
    regs = ((dash_snapshot or {}).get("registry") or {}).get(
        "dashboards") or []
    c_name, c_what = st.columns([1, 1.4], vertical_alignment="bottom")
    name = c_name.text_input("Name (used for every file below)",
                             key="save_name", max_chars=80)
    ss["_save_name_keep"] = name
    c_what.caption(_project_captures(doc, len(regs)))
    stem = _safe_download_name(name.strip() or "project", "")
    # The tutorial's progress names a learner: it travels only when asked.
    _ts = ss.get("_tut")
    if _tut.has_progress(_ts) and st.checkbox(
            "Include my tutorial progress", value=False,
            key=f"save_tutorial_{int(ss.get('_save_open_n') or 0)}",
            help="Off: the files below hold nothing of the tutorial. On: "
                 "the settings file and the bundle (pseudonymised or not) "
                 "also hold your random learner id"
                 + (f", your name ({_ts.get('name')})" if _ts.get("name")
                    else "")
                 + ", the missions done and the timestamped history of "
                 "what you did in the tutorial. Whoever opens the project "
                 "with no progress of their own carries on as you. Leave it "
                 "off for a project you hand out or submit."):
        import dataclasses as _dc
        doc = _dc.replace(doc, extra={
            **(doc.extra or {}), "tutorial": _tut.dump(_ts).decode("ascii")})

    st.markdown("**Project — to resume later or share**")
    settings = _sessions.save_settings(doc)
    k_set, k_bundle, k_py = st.columns(3)
    with k_set.container(border=True):
        st.markdown("**:material/description: Settings only**")
        st.caption(f"`{stem}.ucmproj.json` · {_bytes_text(len(settings))}")
        st.markdown("Reopens on the same log. Best for a bundled sample or "
                    "a log the other person already has.")
        st.download_button(
            "Download", data=settings, file_name=f"{stem}.ucmproj.json",
            mime="application/json", width="stretch", icon=":material/download:",
            key="save_settings_dl", on_click=_remember_saved,
            args=(settings, f"{stem}.ucmproj.json", log_name, file_hash,
                  False))
    with k_bundle.container(border=True):
        st.markdown("**:material/inventory_2: Bundle (log inside)** "
                    ":red-badge[to share]")
        committed = dict(ss.get(_fw.COMMITTED) or {})
        priv = _fw.coerce_privacy(committed.get("pseudonymise"))
        log_args = (ss["log_bytes"], ss.get("log_kind", ""),
                    ss.get("applied_csv_columns"), ss.get("log_hash", ""))
        if priv:
            from sessions.privacy import pseudonymised_bundle
            plog = _filtered_log_df(log_args[0], log_args[1], log_args[2],
                                    (("pseudonymise", priv),), log_args[3])
            pmap = _privacy_mapping(log_args[0], log_args[1], log_args[2],
                                    priv, log_args[3])
            # The log before the privacy step, row for row: a cost model is
            # priced on it when the step shifts the dates.
            raw = _filtered_log_df(log_args[0], log_args[1], log_args[2],
                                   (), log_args[3])
            bundle = pseudonymised_bundle(doc, plog, pmap, log_name,
                                          original_log=raw)
        else:
            bundle = _sessions.save_bundle(doc, log_name, ss["log_bytes"])
        st.caption(f"`{stem}.ucmproj.zip` · {_bytes_text(len(bundle))}")
        # The export check (#264), on the log the bundle carries: the whole
        # log behind the privacy step, never the other filters.
        # Only when asked for (off by default): nothing is computed
        # for it otherwise.
        chk_on = bool(ss.get(_EXPORT_CHECK_ON))
        if chk_on and priv:
            # On the log the bundle WRITES: with prices frozen behind a
            # date shift it has a column the privacy step alone does not.
            chk_bundle = _bundle_export_check(doc, plog, pmap, raw, priv,
                                              bundle)
        else:
            chk_bundle = _save_export_check(
                log_args, (), ()) if chk_on else None
        if priv:
            st.markdown("Self-contained: anyone can reopen it with "
                        "**Open…**. It ships the **pseudonymised** log, "
                        "never the original nor the mapping.")
        else:
            st.markdown("Self-contained: anyone can reopen it with "
                        "**Open…**. It ships the event data.")
        want = st.checkbox(
            "Pseudonymise cases, people and chosen attributes first",
            value=bool(priv), key=f"save_pseudonymise_{bool(priv)}",
            help="Turns on the Privacy step of *Filter the log…* (case IDs "
                 "and resources; choose more there) and re-mines, so every "
                 "view and export shows what you share. Untick to turn it "
                 "off.")
        if want != bool(priv):
            new = (_fw.coerce_privacy(dict(_fw.PRIVACY_DEFAULTS))
                   if want else None)
            ss[_fw.COMMITTED] = _privacy_switch(
                log_args, priv, new, committed)
            ss["_save_requested"] = True     # reopen on the re-mined run
            st.rerun()
        _export_check_line(chk_bundle)
        st.download_button(
            "Download", data=bundle, file_name=f"{stem}.ucmproj.zip",
            mime="application/zip", width="stretch", type="primary",
            icon=":material/download:", key="save_bundle_dl",
            on_click=_remember_saved,
            args=(settings, f"{stem}.ucmproj.zip", log_name, file_hash,
                  True))
    with k_py.container(border=True):
        st.markdown("**:material/code: Python pipeline**")
        st.caption(f"`{stem}_pipeline.zip` · `.py` + `.ipynb`")
        # All three on by default: the emitted pipeline reproduces the whole
        # analysis; a section the session did not use no-ops at runtime.
        inc_scn = st.checkbox(
            "Scenario synthesis", value=True, key="codegen_scenarios",
            help="Adds the executable-scenario pipeline (re-mines, slower).")
        inc_fam = st.checkbox(
            "Model family", value=True, key="codegen_family",
            help="Adds the per-attribute family, umbrella and statistics "
                 "report (skipped at runtime without family attributes).")
        inc_dash = st.checkbox(
            f"Dashboards ({len(regs)})", value=True, key="codegen_dashboards",
            help="Renders each saved dashboard to a self-contained "
                 "interactive HTML file.")
        kw = dict(include_scenarios=inc_scn, include_family=inc_fam,
                  include_dashboards=inc_dash)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f"{stem}_pipeline.py",
                        _sessions.generate_script(doc, **kw))
            zf.writestr(f"{stem}_pipeline.ipynb",
                        _sessions.generate_notebook(doc, **kw))
        st.download_button(
            "Download", data=buf.getvalue(), file_name=f"{stem}_pipeline.zip",
            mime="application/zip", width="stretch",
            icon=":material/download:", key="save_python_dl",
            help="A runnable .py script (a faithful replay of this session) "
                 "and a tutorial notebook that runs each step inline.")

    st.markdown("**Data**")
    d_log, d_model = st.columns([1.15, 1])
    chk_log = _save_export_check(
        (log_args[0], log_args[1], _save_ctx.get("csv_columns"),
         log_args[3]),
        _save_ctx.get("filter_spec") or (),
        tuple(_save_ctx.get("dropped") or ())) if chk_on else None
    with d_log.container(border=True):
        _save_log_export(stem)
        _export_check_line(chk_log)
    with d_model.container(border=True):
        st.markdown("**:material/route: Model files**")
        st.caption("SVG · PNG · .jucm · BPMN stay next to the diagram, in "
                   "the Model view's **Export** menu.")

    _export_check_details(chk_bundle, chk_log, bool(priv))

    st.divider()
    f_note, f_close = st.columns([4, 1], vertical_alignment="center")
    if _BRIDGE_OK:
        if regs:
            widgets = sum(len(d.get("specs") or []) for d in regs)
            f_note.caption(
                f"Includes {len(regs)} dashboard"
                f"{'s' if len(regs) != 1 else ''} ({widgets} widget"
                f"{'s' if widgets != 1 else ''}), read from this browser.")
        else:
            f_note.caption("No saved dashboards yet: build one in the "
                           "**Dashboards** view to include it.")
        if f_note.button("↻ Refresh dashboards from browser",
                         type="tertiary", key="save_dash_refresh",
                         help="Re-read the Dashboards view's current widgets "
                              "before saving."):
            ss["dash_bridge_nonce"] = int(ss.get("dash_bridge_nonce", 0)) + 1
            ss["_save_requested"] = True      # come back to this window
            st.rerun()
    if f_close.button("Close", width="stretch", key="save_close"):
        ss.pop(_SAVE_OPEN, None)
        st.rerun()
    _guide_inline("save", here="save")


#: Whether the Save window runs the export check (#264): a choice of the
#: session, off until asked for, so a session that shares nothing pays
#: nothing for it.
_EXPORT_CHECK_ON = "_export_check_on"


def _export_check_toggled() -> None:
    ss = st.session_state
    ss[_EXPORT_CHECK_ON] = bool(ss.get("save_export_check"))


def _save_export_check(log, spec, dropped):
    """The export check (#264) of the log a download carries (``log`` =
    (bytes, kind, csv_columns, file_hash)), or the error's text."""
    ss = st.session_state
    try:
        with st.spinner("Checking what the file contains…"):
            return _export_check(
                log[0], log[1], log[2], spec, log[3], dropped, _min_group(),
                tuple(ss.get("cfg_cost_cols") or ()))
    except Exception as exc:      # a check must never block a download
        return f"{type(exc).__name__}: {exc}"


def _bundle_export_check(doc, plog, pmap, raw, priv, bundle: bytes):
    """The export check of a pseudonymised bundle, read from the log the
    bundle writes (``sessions.privacy.bundle_log``). Kept for the bundle
    at hand: the window reruns on every click in it."""
    ss = st.session_state
    cost = tuple(ss.get("cfg_cost_cols") or ())
    # The settings too: two settings can write the same bundle (case ids
    # that already read "Case 1" are the same with and without the
    # step), and the report says which treatment was applied.
    key = (hashlib.sha256(bundle).hexdigest(), _min_group(), cost,
           repr(priv))
    memo = ss.get("_bundle_check_memo")
    if memo and memo[0] == key:
        return memo[1]
    try:
        from pm4py_ucm.util.privacy import export_check
        from sessions.privacy import bundle_log
        with st.spinner("Checking what the file contains…"):
            frame, _frozen = bundle_log(doc, plog, pmap, original_log=raw)
            report = export_check(frame, priv, min_group=_min_group(),
                                  cost_columns=cost)
    except Exception as exc:      # a check must never block a download
        report = f"{type(exc).__name__}: {exc}"
    ss["_bundle_check_memo"] = (key, report)
    return report


def _export_check_line(report) -> None:
    """One line on a download's card: what the check found (nothing while
    the check is off)."""
    if report is None:
        return
    if isinstance(report, str):
        st.caption(":material/policy: Export check not available "
                   f"({report}).")
        return
    icon = (":material/warning:" if report.warnings
            else ":material/info:" if report.notes
            else ":material/check_circle:")
    st.caption(f"{icon} **Export check**: {report.summary()}"
               + (" (details below)." if report.findings else "."))


def _export_check_body(report) -> None:
    if isinstance(report, str):
        st.caption(f"Not available ({report}).")
        return
    st.caption(f"{report.n_cases:,} cases · {report.n_events:,} events · "
               f"smallest group {report.min_group} (*Filter the log… › "
               "Privacy*).")
    if not report.findings:
        st.markdown(":material/check_circle: Nothing found, one column at "
                    "a time.")
    for f in report.findings:
        st.markdown((":material/warning: " if f.level == "warning"
                     else ":material/info: ")
                    + f"{f.message} *{f.remedy}*")
    table = report.columns.rename(columns={
        "column": "Column", "treatment": "Treatment", "level": "Level",
        "distinct": "Distinct values",
        "sample": "A value, as the recipient sees it"})
    st.dataframe(table, hide_index=True, width="stretch",
                 height=min(36 * (len(table) + 1) + 3, 300))


def _export_check_details(chk_bundle, chk_log, privacy_on: bool) -> None:
    """What each file with event data contains, and what in it could still
    point to a person (#264). It informs; no download waits for it."""
    ss = st.session_state
    # Off by default, and for the session only: the widget's own value is
    # dropped while the window is closed, so a plain entry keeps it.
    if "save_export_check" not in ss:
        ss["save_export_check"] = bool(ss.get(_EXPORT_CHECK_ON))
    st.toggle(
        "Export check: list what the bundle and the filtered log contain",
        key="save_export_check", on_change=_export_check_toggled,
        help="Off by default. On, it reads the log to list every column "
             "with its treatment and to flag what could still point to a "
             "person (original IDs, free text, small groups, rare paths, "
             "exact dates). It informs: no download waits for it. Useful "
             "before sharing a log; not needed otherwise.")
    if chk_bundle is None and chk_log is None:
        return
    with st.expander("Export check: what these files contain",
                     icon=":material/policy:", expanded=True):
        st.caption("Read from the privacy settings, one column at a time: "
                   "a case that is alone on a *combination* of attributes "
                   "is not found. Pseudonymised is not anonymous.")
        t_bundle, t_log = st.tabs(["Bundle", "Filtered event log"])
        with t_bundle:
            inside = ("the whole **pseudonymised** log" if privacy_on
                      else "the **original** log, as you opened it")
            extra = ""
            if not isinstance(chk_bundle, str) and \
                    not isinstance(chk_log, str) and \
                    chk_bundle.n_cases > chk_log.n_cases:
                extra = (f" The {chk_bundle.n_cases - chk_log.n_cases:,} "
                         "cases your other filters leave out are inside: "
                         "the recipient can lift those filters. To share "
                         "only the filtered cases, send the filtered log.")
            st.markdown(f"The bundle carries {inside}." + extra)
            _export_check_body(chk_bundle)
        with t_log:
            st.markdown("The XES and CSV carry the log after every filter"
                        + ("" if privacy_on else
                           ", **without** the privacy step (it is off)")
                        + ".")
            _export_check_body(chk_log)


def _save_log_export(stem: str) -> None:
    """The filtered event log — the exact log the model was mined from — as
    XES or CSV, built on request (moved here from the Model view, #189)."""
    ss = st.session_state
    st.markdown("**:material/description: Filtered event log**")
    spec = _save_ctx.get("filter_spec") or ()
    dropped = tuple(_save_ctx.get("dropped") or ())
    filtered = bool(spec)
    note = (("The filtered log " if filtered else "The full log ")
            + "the model was mined from.")
    if filtered:
        note += f" Active filter: {_filter_summary(spec)}."
    if dropped:
        note += (f" Without the {len(dropped):,} cases dropped with the "
                 "infrequent paths.")
    st.caption(note)
    key = (f"logexp::{ss['log_hash']}::"
           f"{_arg_fingerprint(spec, dropped)}")
    if key not in ss:
        if st.button("Prepare XES and CSV", key="logexp_prepare",
                     icon=":material/build:",
                     help="Serialise the log the model was mined from. Built "
                          "only when you ask."):
            with st.spinner("Serialising the event log…"):
                try:
                    ss[key] = _filtered_log_export(
                        ss["log_bytes"], ss["log_kind"],
                        _save_ctx.get("csv_columns"), spec, ss["log_hash"],
                        dropped)
                except Exception as exc:
                    st.warning(f"Log export failed: {exc}")
            st.rerun(scope="fragment")
        return
    xes_b, csv_b, n_cases, n_events = ss[key]
    lstem = stem
    if filtered:
        lstem += "_filtered_" + _filter_summary(spec)
    if dropped:
        lstem += "_pruned"
    st.caption(f"{n_cases:,} cases · {n_events:,} events.")
    b1, b2 = st.columns(2)
    b1.download_button("XES", data=xes_b,
                       file_name=_safe_download_name(lstem, ".xes"),
                       mime="application/xml", key="logexp_xes",
                       width="stretch", icon=":material/download:")
    b2.download_button("CSV", data=csv_b,
                       file_name=_safe_download_name(lstem, ".csv"),
                       mime="text/csv", key="logexp_csv", width="stretch",
                       icon=":material/download:")


#: What the log export needs from the run that opened the window (the
#: filters, the mapping, the cases the infrequent paths dropped); set just
#: before the window opens.
_save_ctx: Dict[str, Any] = {}



# ---- Log columns, performers & costs… window (V7, #191) --------------------
#: The settings this window edits, with their defaults (draft / apply).
_COLS_WINDOW = {"cfg_resource_choice": "org:role",
                "cfg_resource_custom": _RES_CUSTOM_DEFAULT,
                "cfg_min_support": 0.0, "cfg_cost_cols": [],
                "cfg_currency": ""}


def _open_columns_window(candidates) -> None:
    """Seed the window's drafts from the committed settings and open it."""
    ss = st.session_state
    seed = {}
    # An "Other..." attribute that is one of the candidates is shown as
    # itself in the performer box.
    names = [c["attribute"] for c in candidates]
    if (ss.get("cfg_resource_choice") == _RES_OTHER
            and str(ss.get("cfg_resource_custom", "")).strip() in names):
        seed["cfg_resource_choice"] = str(ss["cfg_resource_custom"]).strip()
    _win.open_drafts(ss, "columns", _COLS_WINDOW, seed=seed)
    # The column table starts from the applied mapping each time it opens.
    for key in [k for k in ss if str(k).startswith("cols::")]:
        ss.pop(key, None)
    _columns_window(candidates)


def _performer_note(row) -> str:
    """The candidates table's verdict for one attribute (plain text)."""
    if row["case_level"]:
        return "case-level — constant within a case: not a performer"
    if row["recommended"]:
        return (f"✓ recommended — one value per activity for "
                f"{row['clean']:.0%} of the activities: a clean component "
                "per value")
    if row["per_activity"] > 1.5:
        return ("individuals — several per activity: busy maps, use with "
                "Min support")
    return (f"one value per activity for {row['clean']:.0%} of the "
            "activities")


@st.dialog("Log columns, performers & costs", width="large")
def _columns_window(candidates):
    ss = st.session_state
    kind, fh = ss["log_kind"], ss["log_hash"]
    table = kind in _TABLE_KINDS
    st.caption("What the log's attributes mean. Apply changes them all at "
               "once" + (", and re-reads the log when its columns change."
                         if table else "."))

    got = None
    if table:
        st.markdown("**:material/table: Columns**")
        got = _column_mapper(
            ss["log_bytes"], kind, fh, "cols",
            seed={"mapping": ss.get("applied_csv_columns"),
                  "costs": ss.get("cfg_cost_cols") or []},
            check_title="Check")
        if got is None:
            return

    st.markdown("**:material/group: Performers — who executes the "
                "activities (the map's components)**")
    if candidates:
        st.dataframe(
            pd.DataFrame([{
                "Event attribute": r["attribute"],
                "Values": r["values"],
                "Per activity": f"{r['per_activity']:g} (median)",
                "Recommendation": _performer_note(r),
            } for r in candidates]),
            hide_index=True, width="stretch",
            height=min(320, 38 + 35 * len(candidates)))
        st.caption("Only event-level attributes are candidates (no `case:` "
                   "attributes, numbers, dates or identifiers), ranked by how "
                   "cleanly they assign each activity to one performer.")
    else:
        st.caption("This log has no event-level attribute that could name a "
                   "performer.")
    opts = list(dict.fromkeys(
        [r["attribute"] for r in candidates if not r["case_level"]]
        + _RES_BUILTIN + [_RES_OTHER, "(none)"]))
    rec = next((r["attribute"] for r in candidates if r["recommended"]), None)
    choice_key = _win.draft_key("columns", "cfg_resource_choice")
    if ss.get(choice_key) not in opts:
        ss[choice_key] = _RES_BUILTIN[0]
    p1, p2 = st.columns(2)
    choice = p1.selectbox(
        "Performer attribute", opts, key=choice_key,
        format_func=lambda o: f"{o} (recommended)" if o == rec else o,
        help="The attribute whose values become the map's components. "
             "Other... takes one or more names, comma-separated.")
    if choice == _RES_OTHER:
        p1.text_input("Custom attribute(s)",
                      key=_win.draft_key("columns", "cfg_resource_custom"))
    p2.slider("Min support", min_value=0.0, max_value=1.0, step=0.05,
              key=_win.draft_key("columns", "cfg_min_support"),
              disabled=choice == "(none)",
              help="A performer is drawn for an activity only when it "
                   "carries at least this share of the activity's events.")

    st.markdown("**:material/payments: Costs**")
    c1, c2 = st.columns([3, 1])
    if table:
        c1.caption("Cost columns are chosen in the column table above "
                   "(*Cost — summed per event*).")
    elif _cost_options_for_window():
        c1.multiselect(
            "Cost columns (summed per event)", _cost_options_for_window(),
            key=_win.draft_key("columns", "cfg_cost_cols"),
            help="Numeric columns that hold a cost per event; their sum is "
                 "the event's cost.")
    else:
        c1.caption("This log has no numeric column to read a cost from.")
    c2.text_input("Currency", max_chars=12,
                  key=_win.draft_key("columns", "cfg_currency"),
                  help="Shown after cost figures (e.g. CAD). Display only.")
    m1, m2 = st.columns([3, 1], vertical_alignment="center")
    m1.caption("**Rates instead?** Hourly rates per role or resource, a "
               "fixed cost per activity and working hours price the events "
               "in the *Cost model…* window. " + (
                   "On: " + _costwin.describe(ss.get(_costwin.KEY)) + "."
                   if _costwin.active(ss) else ""))
    if m2.button("Cost model…", icon=":material/payments:",
                 key="cols_to_cm", width="stretch"):
        _win.close(ss, "columns", _COLS_WINDOW)
        ss["_cm_requested"] = True
        st.rerun()

    st.divider()
    b_gap, b_cancel, b_apply = st.columns([3, 1, 1.2])
    if b_cancel.button("Cancel", width="stretch", key="cols_cancel"):
        _win.close(ss, "columns", _COLS_WINDOW)
        st.rerun()
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="cols_apply", disabled=bool(got) and not got["ok"]):
        d = _win.drafts(ss, "columns", _COLS_WINDOW)
        pick = d.get("cfg_resource_choice", _RES_BUILTIN[0])
        if pick not in _RES_OPTS:
            # A candidate attribute: stored as "Other..." with its name.
            d["cfg_resource_choice"] = _RES_OTHER
            d["cfg_resource_custom"] = pick
        if got:
            d["cfg_cost_cols"] = list(got["costs"])
        for key, value in d.items():
            _win.commit(ss, key, value)
        _win.close(ss, "columns", _COLS_WINDOW)
        if got and tuple(got["mapping"]) != tuple(
                ss.get("applied_csv_columns") or ()):
            # New columns: the log is read again from them.
            _seed_csv_state(got["mapping"], fh)
        st.rerun()
    _guide_inline("cols", here="cols")


def _cost_options_for_window() -> List[str]:
    """The log's numeric columns (an XES log's cost choices)."""
    ss = st.session_state
    try:
        return list(_cost_column_options(
            ss["log_bytes"], ss["log_kind"], ss.get("applied_csv_columns"),
            (), ss["log_hash"])[0])
    except Exception:
        return []



# ---- Business calendar… window (#175 stage 2) ------------------------------
# Working ranges per weekday, holidays and a time zone. The committed
# calendar is a plain dict in ``cfg_calendar`` (registry
# ``business_calendar``); the app-wide clock switch ``cfg_clock`` (rail)
# says whether durations are measured in its working time. Widgets are
# keyed ``cal_*_<gen>``; a preset or a CSV load re-seeds them under a new
# generation.
_CAL_KEY = _calwin.KEY


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cal_preview(log_bytes: bytes, log_kind: str, csv_columns,
                 calendar_json: str, _file_hash: str):
    """The median case duration around the clock and in working time, on
    the (unfiltered) log: what the calendar changes, at a glance."""
    from pm4py_ucm.util.timing import calendar_from, case_durations
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if "time:timestamp" not in df.columns:
        return None
    start = "start_timestamp" if "start_timestamp" in df.columns else None
    wall = case_durations(df, start_timestamp_col=start).median()
    work = case_durations(df, start_timestamp_col=start,
                          calendar=calendar_from(calendar_json)).median()
    return float(wall), float(work)


def _cal_seed(calendar) -> None:
    ss = st.session_state
    ss["_cal_gen"] = int(ss.get("_cal_gen", 0)) + 1
    g = ss["_cal_gen"]
    # The calendar as last seeded: the window's draft of ``cfg_calendar``.
    ss[_win.draft_key("cal", "cfg_calendar")] = dict(calendar or {})
    ss[f"_cal_week_in_{g}"] = _calwin.week_frame(calendar)
    ss[f"_cal_hol_in_{g}"] = _calwin.holiday_frame(calendar)
    ss[f"cal_tz_{g}"] = (dict(calendar or {}).get("timezone") or "")
    ss[f"cal_ph_{g}"] = dict(calendar or {}).get("process_holidays",
                                                 True) is not False
    # Calendars per role and resource, and who follows which, read from
    # the columns the calendar names (kept when the window rebuilds it).
    ss[f"_cal_cols_{g}"] = (_calwin.assign_column("role", calendar),
                            _calwin.assign_column("resource", calendar))
    inventory = _cal_inventory(*ss[f"_cal_cols_{g}"])
    ss[f"_cal_sh_in_{g}"] = _calwin.shift_frame(calendar)
    ss[f"_cal_ro_in_{g}"] = _calwin.assign_frame("role", inventory, calendar)
    ss[f"_cal_rs_in_{g}"] = _calwin.assign_frame("resource", inventory,
                                                 calendar)


def _cal_inventory(role_column: str = "org:role",
                   resource_column: str = "org:resource"):
    """The log's roles and resources with their events (the cost model's
    inventory), for the assignment tables; ``[]`` without a log. Read from
    the columns the calendar assigns by."""
    ss = st.session_state
    if not ss.get("log_bytes"):
        return []
    try:
        return _cm_inventory(ss["log_bytes"], ss.get("log_kind", ""),
                             ss.get("applied_csv_columns"), (), role_column,
                             resource_column, ss.get("log_hash", ""))[0]
    except Exception:
        return []


def _cal_current(g: int) -> Dict[str, Any]:
    """The calendar every table of the window describes, as last drawn
    (raises ValueError)."""
    ss = st.session_state
    return _calwin.calendar_from_frames(
        ss.get(f"_cal_week_df_{g}"), ss.get(f"_cal_hol_df_{g}"),
        ss.get(f"cal_tz_{g}", ""),
        shifts=ss.get(f"_cal_sh_df_{g}", ss.get(f"_cal_sh_in_{g}")),
        roles=ss.get(f"_cal_ro_df_{g}", ss.get(f"_cal_ro_in_{g}")),
        resources=ss.get(f"_cal_rs_df_{g}", ss.get(f"_cal_rs_in_{g}")),
        process_holidays=bool(ss.get(f"cal_ph_{g}", True)),
        role_column=(ss.get(f"_cal_cols_{g}") or (None, None))[0],
        resource_column=(ss.get(f"_cal_cols_{g}") or (None, None))[1])


_SHIFT_KEYS = ("shifts", "assign", "role_column", "resource_column",
               "process_holidays")


def _cal_people(g: int) -> None:
    """Calendars per role and resource (#175): named weekly patterns and
    who follows which. An event's own time counts on its performer's."""
    from pm4py_ucm.util.timing import shifts_from_csv, shifts_to_csv
    ss = st.session_state
    n_sh = len(ss.get(f"_cal_sh_in_{g}", ()))
    with st.expander("Calendars per role and resource",
                     expanded=bool(n_sh), icon=":material/badge:"):
        st.caption(
            "For people who work other hours than the process (shifts in "
            "a hospital open around the clock, part-time staff). An "
            "event's **own time** (its service time, and the hours a cost "
            "model charges) counts on its resource's calendar, else its "
            "role's, else the calendar above; **waiting and case "
            "durations** stay on the calendar above.")
        ss[f"_cal_sh_df_{g}"] = st.data_editor(
            ss[f"_cal_sh_in_{g}"], key=f"cal_sh_{g}", hide_index=True,
            width="stretch", num_rows="dynamic",
            column_config={
                "Name": st.column_config.TextColumn(
                    help="What the role and resource tables below call "
                         "it, such as Night shift."),
                "Working time": st.column_config.TextColumn(
                    width="large",
                    help="Days then ranges, groups separated by ;  — "
                         "Mon–Fri 07:00-15:00; Sat 08:00-12:00. Every "
                         "day 19:00-24:00, 00:00-07:00 is a night shift; "
                         "24/7 is all the time."),
                "Off on holidays": st.column_config.CheckboxColumn(
                    default=True,
                    help="Untick for people who work on the holidays as "
                         "on any other day.")})
        names = sorted({str(n).strip()
                        for n in ss[f"_cal_sh_df_{g}"]["Name"].tolist()
                        if isinstance(n, str) and n.strip()})
        pick = st.column_config.SelectboxColumn(
            "Calendar", options=names,
            help="Blank: the calendar above.")
        r1, r2 = st.columns([2, 3])
        with r1:
            st.markdown("**Roles**")
            ro = ss[f"_cal_ro_in_{g}"]
            if len(ro):
                ss[f"_cal_ro_df_{g}"] = st.data_editor(
                    ro, key=f"cal_ro_{g}", hide_index=True,
                    width="stretch", num_rows="fixed", height=240,
                    disabled=["Name", "Events"],
                    column_config={"Name": "Role", "Calendar": pick})
            else:
                st.caption("The log names no roles (org:role).")
        with r2:
            st.markdown("**Resources** (win over their role)")
            rs = ss[f"_cal_rs_in_{g}"]
            if len(rs):
                ss[f"_cal_rs_df_{g}"] = st.data_editor(
                    rs, key=f"cal_rs_{g}", hide_index=True,
                    width="stretch", num_rows="fixed", height=240,
                    disabled=["Name", "Role", "Events"],
                    column_config={"Name": "Resource", "Calendar": pick})
            else:
                st.caption("The log names no resources (org:resource).")
        c1, c2 = st.columns(2)
        try:
            cur = _cal_current(g)
        except ValueError:
            cur = None
        if cur is not None and cur.get("shifts"):
            c1.download_button(
                "Save as CSV", shifts_to_csv(cur),
                file_name="calendars.csv", mime="text/csv",
                icon=":material/download:", key=f"cal_sh_dl_{g}",
                width="stretch",
                help="One row per calendar (kind calendar), then one per "
                     "role or resource that follows one.")
        up = c2.file_uploader("Load from CSV", type=["csv"],
                              key=f"cal_sh_up_{g}",
                              help="kind,name,calendar,working_time,"
                                   "holidays: replaces the calendars and "
                                   "who follows which.")
        if up is not None:
            try:
                shifts, assign = shifts_from_csv(up.getvalue())
                base = dict(_cal_current_base(g))
                base.update({"shifts": shifts, "assign": assign})
                from pm4py_ucm.util.timing import BusinessCalendar
                base = BusinessCalendar.from_dict(base).to_dict()
            except ValueError as exc:
                st.error(f"That CSV could not be read: {exc}")
            else:
                _cal_seed(base)
                st.toast(f"Loaded {len(shifts)} calendar"
                         f"{'' if len(shifts) == 1 else 's'} for "
                         f"{len(assign)} role"
                         f"{'' if len(assign) == 1 else 's'} and "
                         f"resource{'' if len(assign) == 1 else 's'}.",
                         icon=":material/upload_file:")
                st.rerun(scope="fragment")


def _cal_current_base(g: int) -> Dict[str, Any]:
    """The week, holidays and time zone the window shows, without the
    calendars per role and resource (a default week when they do not
    read)."""
    from pm4py_ucm.util.timing import BusinessCalendar
    ss = st.session_state
    try:
        return _calwin.calendar_from_frames(
            ss.get(f"_cal_week_df_{g}"), ss.get(f"_cal_hol_df_{g}"),
            ss.get(f"cal_tz_{g}", ""),
            process_holidays=bool(ss.get(f"cal_ph_{g}", True)))
    except ValueError:
        return BusinessCalendar().to_dict()


def _open_calendar_window() -> None:
    ss = st.session_state
    _cal_seed(ss.get(_CAL_KEY))
    _calendar_window()


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cal_log_years(log_bytes: bytes, log_kind: str, csv_columns,
                   _file_hash: str):
    """The first and last years of the (unfiltered) log, or None."""
    from pm4py_ucm.util.timing import log_years
    try:
        return log_years(_load_log_df(log_bytes, log_kind, csv_columns,
                                      _file_hash))
    except ValueError:
        return None


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cal_countries():
    from pm4py_ucm.util.timing import holiday_countries
    return holiday_countries()


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cal_regions(country: str):
    from pm4py_ucm.util.timing import holiday_regions
    return holiday_regions(country)


def _cal_public_holidays(g: int) -> None:
    """Public holidays of a country (and region) for the log's years,
    added to the table as ordinary, editable rows."""
    from pm4py_ucm.util.timing import merge_holidays, public_holidays
    ss = st.session_state
    years = _cal_log_years(ss["log_bytes"], ss["log_kind"],
                           ss.get("applied_csv_columns"), ss["log_hash"])
    with st.expander("Add public holidays", expanded=False,
                     icon=":material/public:"):
        countries = _cal_countries()
        names = dict(countries)
        country = st.selectbox(
            "Country", [c for c, _ in countries], index=None,
            key=f"cal_country_{g}", placeholder="Choose a country",
            format_func=lambda c: f"{names.get(c, c)} ({c})")
        region = None
        if country:
            regions = _cal_regions(country)
            if regions:
                rnames = dict(regions)
                region = st.selectbox(
                    "Region", [""] + [r for r, _ in regions],
                    key=f"cal_region_{country}_{g}",
                    format_func=lambda r: ("Whole country (national holidays)"
                                           if not r else
                                           f"{rnames.get(r, r)} ({r})"),
                    help="A state or province adds its own holidays to the "
                         "national ones.") or None
        y1, y2 = st.columns(2)
        lo, hi = years or (_dt.date.today().year, _dt.date.today().year)
        y1.number_input("From year", 1900, 2100, value=lo, step=1,
                        key=f"cal_y1_{g}")
        y2.number_input("To year", 1900, 2100, value=hi, step=1,
                        key=f"cal_y2_{g}")
        st.caption("Seeded with the years the log spans"
                   + (f" ({lo}–{hi})." if years else "."))
        if st.button("Add them", key=f"cal_add_hol_{g}",
                     icon=":material/add:", disabled=not country):
            first, last = sorted((int(ss[f"cal_y1_{g}"]),
                                  int(ss[f"cal_y2_{g}"])))
            try:
                got = public_holidays(country, region, years=(first, last))
                cur = _cal_current(g)
            except Exception as exc:
                st.error(f"The holidays could not be added: {exc}")
                return
            before = len(cur.get("holidays") or ())
            cur["holidays"] = [list(h) for h in merge_holidays(
                cur.get("holidays"), got)]
            _cal_seed(cur)
            # Keep the choice for the next region or year range.
            g2 = ss["_cal_gen"]
            ss[f"cal_country_{g2}"] = country
            ss[f"cal_region_{country}_{g2}"] = region or ""
            st.toast(f"Added {len(cur['holidays']) - before} holiday"
                     f"{'' if len(cur['holidays']) - before == 1 else 's'} "
                     f"({names.get(country, country)}"
                     + (f", {region}" if region else "")
                     + f", {first}–{last}).", icon=":material/public:")
            st.rerun(scope="fragment")


@st.dialog("Business calendar", width="large")
def _calendar_window():
    from pm4py_ucm.util.timing import (CALENDAR_PRESETS, BusinessCalendar,
                                       holidays_from_csv, holidays_to_csv)
    ss = st.session_state
    g = int(ss.get("_cal_gen", 1))
    had = bool(ss.get(_CAL_KEY))
    st.caption("When work happens: working time per weekday, holidays and "
               "a time zone. Durations count only this time when the rail's "
               "clock says *Working time*, and a cost model on working time "
               "charges only it.")
    p1, p2 = st.columns([3, 1], vertical_alignment="bottom")
    preset = p1.selectbox("Start from a preset", list(CALENDAR_PRESETS),
                          key=f"cal_preset_{g}")
    if p2.button("Use it", key=f"cal_use_{g}", width="stretch",
                 help="Replaces the week below; holidays and the time zone "
                      "stay."):
        try:
            cur = _cal_current(g)
        except ValueError:
            cur = {}
        cal = BusinessCalendar.preset(
            preset, holidays=[tuple(h) for h in cur.get("holidays") or ()],
            timezone=cur.get("timezone")).to_dict()
        cal.update({k: cur[k] for k in _SHIFT_KEYS if k in cur})
        _cal_seed(cal)
        st.rerun(scope="fragment")

    w1, w2 = st.columns([3, 2])
    with w1:
        st.markdown("**Week**")
        ss[f"_cal_week_df_{g}"] = st.data_editor(
            ss[f"_cal_week_in_{g}"], key=f"cal_week_{g}", hide_index=True,
            width="stretch", num_rows="fixed", disabled=["Day"],
            column_config={"Working time": st.column_config.TextColumn(
                help="Ranges such as 09:00-12:00, 13:00-17:00; blank = "
                     "not worked. An overnight shift is two ranges on two "
                     "days.")})
        st.text_input("Time zone", key=f"cal_tz_{g}",
                      placeholder="the log's clock",
                      help="An IANA name such as Australia/Sydney: zoned "
                           "timestamps are converted to it first. Empty: "
                           "the log's own clock (UTC for zoned times).")
    with w2:
        st.markdown("**Holidays** (no work on these days)")
        ss[f"_cal_hol_df_{g}"] = st.data_editor(
            ss[f"_cal_hol_in_{g}"], key=f"cal_hol_{g}", hide_index=True,
            width="stretch", num_rows="dynamic", height=280,
            column_config={
                "From": st.column_config.DateColumn(required=False),
                "To": st.column_config.DateColumn(
                    help="Optional: the last day of a closure."),
                "Name": st.column_config.TextColumn()})
        st.checkbox("The process stops on these days", key=f"cal_ph_{g}",
                    help="Untick when the process runs through the "
                         "holidays (a hospital) and only some people are "
                         "off: their calendars, below, keep Off on "
                         "holidays.")
        _cal_public_holidays(g)

    _cal_people(g)

    problem = None
    try:
        draft = _cal_current(g)
    except ValueError as exc:
        draft, problem = None, str(exc)

    with st.expander("Holidays as CSV (first,last,name)", expanded=False):
        f1, f2 = st.columns(2)
        if draft is not None:
            f1.download_button(
                "Save holidays as CSV",
                holidays_to_csv(draft.get("holidays") or ()),
                file_name="holidays.csv", mime="text/csv",
                icon=":material/download:", key=f"cal_dl_{g}",
                width="stretch")
        up = f2.file_uploader("Load holidays from CSV", type=["csv"],
                              key=f"cal_up_{g}")
        if up is not None:
            try:
                loaded = holidays_from_csv(up.getvalue())
            except ValueError as exc:
                st.error(f"That CSV could not be read: {exc}")
            else:
                base = dict(draft or _cal_current_base(g))
                base["holidays"] = [list(h) for h in loaded]
                _cal_seed(base)
                st.toast(f"Loaded {len(loaded)} holiday"
                         f"{'' if len(loaded) == 1 else 's'}.",
                         icon=":material/upload_file:")
                st.rerun(scope="fragment")

    if problem:
        st.error(problem[:1].upper() + problem[1:] + ".")
    elif draft is not None:
        cal = BusinessCalendar.from_dict(draft)
        msg = (f"**{cal.describe()}** · {cal.weekly_hours():g} working "
               f"hours a week" + (" for the process." if cal.shifts else "."))
        try:
            prev = _cal_preview(ss["log_bytes"], ss["log_kind"],
                                ss.get("applied_csv_columns"),
                                _json.dumps(draft, sort_keys=True),
                                ss["log_hash"])
        except Exception:
            prev = None
        if prev and prev[0] == prev[0]:
            from pm4py_ucm.algo.performance import _format_duration
            msg += (f" Median case duration: "
                    f"{_format_duration(prev[0])} around the clock, "
                    f"{_format_duration(prev[1], True)} in working time.")
        st.info(msg, icon=":material/calendar_month:")

    st.divider()
    b_rm, b_gap, b_cancel, b_apply = st.columns([1.4, 1.6, 1, 1.2])
    if had and b_rm.button("Remove the calendar", key="cal_remove",
                           help="Back to the wall clock everywhere."):
        _win.commit(ss, _CAL_KEY, None)
        _win.commit(ss, _calwin.CLOCK_KEY, "wall")
        ss.pop(_win.draft_key("cal", "cfg_calendar"), None)
        st.rerun()
    if b_cancel.button("Cancel", width="stretch", key="cal_cancel"):
        st.rerun()
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="cal_apply", disabled=draft is None):
        ss[_win.draft_key("cal", "cfg_calendar")] = draft
        _win.commit(ss, _CAL_KEY, draft)
        if not had:
            # A new calendar is there to be used: the clock switches to it
            # (the rail's switch turns it back).
            _win.commit(ss, _calwin.CLOCK_KEY, "working")
        ss.pop(_win.draft_key("cal", "cfg_calendar"), None)
        st.rerun()


# ---- Cost model… window (#175 stage 1) ------------------------------------
# Hourly rates per role and resource, fixed costs and working times per
# activity, and how hours count (24/7 or a working-hours preset). The
# committed model is a plain dict in ``cfg_cost_model`` (the registry's
# ``cost_model``); the window keeps its draft in ``cm_*`` widget keys,
# re-keyed by a generation counter whenever Suggest or a CSV load replaces
# the tables.


def _calwin_describe(calendar) -> str:
    return _costwin.describe_calendar(calendar) + "."


def _active_cost_model() -> Optional[Dict[str, Any]]:
    return _costwin.active(st.session_state)


def _cm_effective_columns(log_cols, model) -> Tuple[str, ...]:
    return _costwin.effective_columns(tuple(log_cols), model)


def _cm_in_spec(spec, model) -> Tuple:
    return _costwin.in_spec(spec, model, st.session_state.get(_CAL_KEY))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cm_inventory(log_bytes: bytes, log_kind: str, csv_columns,
                  rename_spec: Tuple, role_col: str, res_col: str,
                  _file_hash: str):
    """Roles, resources and activities of the (unfiltered) log, with their
    events: what the window's tables list."""
    from pm4py_ucm.algo.cost_model import CostModel, rate_table
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    perf = rate_table(df, CostModel(role_column=role_col,
                                    resource_column=res_col))
    acts = _costwin.activity_inventory(df, dict(rename_spec))
    return perf, acts, "start_timestamp" in df.columns


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cm_check(log_bytes: bytes, log_kind: str, csv_columns, model_json: str,
              rename_spec: Tuple, own_cols: Tuple, _file_hash: str):
    """The model's total over the whole log and, with cost columns, the
    check against them."""
    from pm4py_ucm.algo.cost_model import (MODEL_COST_COLUMN, CostModel,
                                           apply_cost_model, check_cost_model)
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    model = CostModel.from_dict(_json.loads(model_json))
    rm = dict(rename_spec)
    # As the app will price: a model priced in the log keeps the log's
    # prices (a shared bundle whose dates were shifted).
    total = float(apply_cost_model(df, model, rename_map=rm)[
        MODEL_COST_COLUMN].sum())
    check = (check_cost_model(df, model, list(own_cols), rename_map=rm)
             if own_cols else None)
    return total, check


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _cm_suggest(log_bytes: bytes, log_kind: str, csv_columns, own_cols: Tuple,
                working_json: str, role_col: str, res_col: str,
                _file_hash: str):
    """Rates read back from the log's own cost columns (as row lists)."""
    from pm4py_ucm.algo.cost_model import suggest_rates
    from pm4py_ucm.util.timing import calendar_from
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    wh = _json.loads(working_json)
    return [r.as_list() for r in suggest_rates(
        df, list(own_cols),
        working_hours=calendar_from(wh),
        role_column=role_col, resource_column=res_col)]


def _cm_seed(model: Optional[Dict[str, Any]]) -> None:
    """Seed the window's widgets from ``model`` (the committed one when it
    opens; a suggested or loaded one later) under a new generation."""
    ss = st.session_state
    m = dict(model or {})
    # The model as last seeded: the window's draft of ``cfg_cost_model``.
    ss[_win.draft_key("cm", "cfg_cost_model")] = m
    ss["_cm_gen"] = int(ss.get("_cm_gen", 0)) + 1
    ss["_cm_rows"] = [list(r) for r in m.get("rows") or ()]
    g = ss["_cm_gen"]
    ss[f"cm_source_{g}"] = _costwin.SOURCE_LABELS[m.get("source", "model")]
    ss[f"cm_hours_{g}"] = _costwin.HOURS_LABELS[_costwin.hours_of(m)]
    ss[f"cm_rc_{g}"] = m.get("role_column") or "org:role"
    ss[f"cm_sc_{g}"] = m.get("resource_column") or "org:resource"
    ss[f"cm_default_{g}"] = next(
        (float(r[2]) for r in ss["_cm_rows"] if r[0] == "default"
         and r[2] is not None and not r[5]), 0.0)


def _open_cost_model_window() -> None:
    """Seed the window from the committed model (a new one is priced by
    the model alone) and open it."""
    ss = st.session_state
    _cm_seed(ss.get(_costwin.KEY) or {"source": "model"})
    ss["cm_currency"] = str(ss.get("cfg_currency", ""))
    _cost_model_window()


def _cm_draft(source_label, hours_label, g) -> Dict[str, Any]:
    """The model the window's widgets describe (raises ValueError). Its
    ``hours`` is "24/7" or "calendar"; with the calendar, ``working_hours``
    carries the business calendar in force (the one the app's spec will
    inject), so the check and Suggest count as the model will."""
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import calendar_from
    ss = st.session_state
    source = {v: k for k, v in _costwin.SOURCE_LABELS.items()}[source_label]
    hours = {v: k for k, v in _costwin.HOURS_LABELS.items()}[hours_label]
    wh = None
    if hours == "calendar":
        seeded = ss.get(_win.draft_key("cm", "cfg_cost_model")) or {}
        wh = calendar_from(ss.get(_CAL_KEY) or seeded.get("working_hours"))
        if wh is None:
            raise ValueError("No business calendar yet: set one in "
                             "Business calendar…, or count around the "
                             "clock.")
    rows = _costwin.rows_from_frames(
        ss.get(f"cm_default_{g}"), ss.get(f"_cm_roles_df_{g}"),
        ss.get(f"_cm_res_df_{g}"), ss.get(f"_cm_act_df_{g}"),
        keep=_costwin.dated_defaults(ss.get("_cm_rows") or ()))
    model = CostModel(rows=rows, working_hours=wh,
                      currency=str(ss.get("cm_currency", "")).strip(),
                      source=source,
                      role_column=str(ss.get(f"cm_rc_{g}") or "org:role"),
                      resource_column=str(ss.get(f"cm_sc_{g}")
                                          or "org:resource"))
    out = model.to_dict()
    out["hours"] = hours
    # A shared bundle's model keeps its shipped prices as long as nothing
    # that prices is changed; opening the window and pressing Apply used to
    # drop the flag and re-price the shifted log.
    seeded = ss.get(_win.draft_key("cm", "cfg_cost_model")) or {}
    if seeded.get("priced_in_log") and _costwin.same_pricing(seeded, out):
        out["priced_in_log"] = True
    return out


@st.dialog("Cost model", width="large")
def _cost_model_window():
    from pm4py_ucm.algo.cost_model import CostModel
    ss = st.session_state
    g = int(ss.get("_cm_gen", 1))
    lb, lk, fh = ss["log_bytes"], ss["log_kind"], ss["log_hash"]
    csvc = ss.get("applied_csv_columns")
    own = tuple(ss.get("cfg_cost_cols") or ())
    rename_spec = tuple(sorted((ss.get("rename_map_applied") or {}).items()))
    try:
        cols = [str(c) for c in _load_log_df(lb, lk, csvc, fh).columns]
    except Exception:
        cols = []
    attr_opts = [c for c in cols if not c.startswith("case:")
                 and c not in ("concept:name", "time:timestamp",
                               "start_timestamp")]

    st.caption("cost of an event = **fixed cost** of its activity + "
               "**hourly rate** of its performer × its **hours**. Each "
               "event is priced with its own performer, as the log records "
               "it, not the one the map draws per activity.")
    c1, c2 = st.columns([3, 1])
    source_label = c1.segmented_control(
        "Where costs come from", list(_costwin.SOURCE_LABELS.values()),
        key=f"cm_source_{g}", required=True,
        help="Log columns: the log's own cost columns only (this model is "
             "kept, unused). Cost model: the rates below alone. Both, "
             "added: the log's columns plus the model (e.g. fixed costs the "
             "log lacks).")
    c2.text_input("Currency", max_chars=12, key="cm_currency",
                  help="Shown after cost figures (e.g. CAD). Display only.")
    if source_label != _costwin.SOURCE_LABELS["model"] and not own:
        st.caption(":material/info: No cost column is chosen for this log "
                   "(Log columns & costs…), so only the model can price it.")

    h1, h2 = st.columns([2, 3], vertical_alignment="center")
    hours_label = h1.radio("Hours", list(_costwin.HOURS_LABELS.values()),
                           key=f"cm_hours_{g}",
                           help="How an event's time (end − start) is "
                                "counted: every hour, or only the working "
                                "time of the business calendar (working "
                                "ranges, weekends, holidays).")
    _cal_now = ss.get(_CAL_KEY)
    with h2:
        if _cal_now:
            st.caption(":material/calendar_month: Business calendar: "
                       + _costwin.describe_calendar(_cal_now) + ".")
        else:
            st.caption(":material/calendar_month: No business calendar yet.")
        if st.button("Business calendar…", key=f"cm_to_cal_{g}",
                     icon=":material/calendar_month:"):
            ss["_cal_requested"] = True
            st.rerun()

    with st.expander("Columns the rates are read from", expanded=False):
        k1, k2 = st.columns(2)
        k1.selectbox("Role column", attr_opts or ["org:role"],
                     key=f"cm_rc_{g}", accept_new_options=True)
        k2.selectbox("Resource column", attr_opts or ["org:resource"],
                     key=f"cm_sc_{g}", accept_new_options=True)
    rc = str(ss.get(f"cm_rc_{g}") or "org:role")
    sc = str(ss.get(f"cm_sc_{g}") or "org:resource")
    try:
        perf, acts, interval = _cm_inventory(lb, lk, csvc, rename_spec, rc,
                                             sc, fh)
    except Exception as exc:
        st.error(f"The log could not be read: {exc}")
        return
    rows = ss.get("_cm_rows") or []

    tab_r, tab_a, tab_f = st.tabs([":material/badge: Hourly rates",
                                   ":material/task_alt: Activities",
                                   ":material/upload_file: CSV"])
    with tab_r:
        d1, d2 = st.columns([1, 3], vertical_alignment="bottom")
        d1.number_input("Default rate /h", min_value=0.0, step=1.0,
                        key=f"cm_default_{g}",
                        help="For events whose resource and role have no "
                             "rate.")
        if _costwin.dated_defaults_text(rows):
            d1.caption(_costwin.dated_defaults_text(rows))
        can_suggest = bool(own) and interval
        if d2.button(f"Suggest from {', '.join(own)}" if own
                     else "Suggest from the log's costs",
                     icon=":material/auto_fix_high:", key=f"cm_suggest_{g}",
                     disabled=not can_suggest,
                     help="Reads each resource's hourly rate back from the "
                          "log's cost columns (median cost ÷ hours, with the "
                          "hours counted as chosen above); a role takes the "
                          "rate most of its events have. Needs start "
                          "timestamps and a cost column."):
            try:
                cur = _cm_draft(source_label, hours_label, g)
            except ValueError as exc:
                st.error(str(exc))
            else:
                got = _cm_suggest(lb, lk, csvc, own,
                                  _json.dumps(cur.get("working_hours")),
                                  rc, sc, fh)
                if not got:
                    st.warning("No rate could be read back: no event has "
                               "both a cost and a duration.")
                else:
                    keep = [r for r in cur["rows"]
                            if r[0] not in ("role", "resource")
                            and not (r[0] == "default" and not r[5])]
                    cur["rows"] = got + keep
                    _cm_seed(cur)
                    st.rerun(scope="fragment")
        roles_in = _costwin.performer_frame("role", perf, rows)
        res_in = _costwin.performer_frame("resource", perf, rows)
        rate_col = st.column_config.NumberColumn("Rate /h", min_value=0.0,
                                                 format="%.2f")
        from_col = st.column_config.DateColumn(
            "From", help="Optional: the rate applies to events from this "
                         "date on. Add a row with the same name and a later "
                         "date when a rate changes.")
        events_col = st.column_config.NumberColumn("Events", disabled=True)
        st.markdown(f"**Roles** · `{rc}`")
        ss[f"_cm_roles_df_{g}"] = st.data_editor(
            roles_in, key=f"cm_roles_{g}", num_rows="dynamic",
            hide_index=True, width="stretch",
            height=min(280, 38 + 35 * (len(roles_in) + 1)),
            column_config={"Rate /h": rate_col, "From": from_col,
                           "Events": events_col},
            disabled=["Events"])
        st.markdown(f"**Resources** · `{sc}` (a resource's own rate wins "
                    "over its role's; leave it blank to use the role's)")
        ss[f"_cm_res_df_{g}"] = st.data_editor(
            res_in, key=f"cm_res_{g}", num_rows="dynamic", hide_index=True,
            width="stretch",
            height=min(280, 38 + 35 * (len(res_in) + 1)),
            column_config={"Rate /h": rate_col, "From": from_col,
                           "Events": events_col},
            disabled=["Role", "Events"])
    with tab_a:
        st.caption("A **fixed cost** per execution, and a **working time** "
                   "that replaces the measured hours of the activity's "
                   "events (the time someone actually spends on it). "
                   + ("Measured hours are end − start, around the clock."
                      if interval else
                      "This log has no start times: without a working time "
                      "an activity costs its fixed part only."))
        act_in = _costwin.activity_frame(acts, rows)
        ss[f"_cm_act_df_{g}"] = st.data_editor(
            act_in, key=f"cm_acts_{g}", num_rows="dynamic", hide_index=True,
            width="stretch",
            height=min(380, 38 + 35 * (len(act_in) + 1)),
            column_config={
                "Fixed cost": st.column_config.NumberColumn(min_value=0.0,
                                                            format="%.2f"),
                "Working time (h)": st.column_config.NumberColumn(
                    min_value=0.0, format="%.2f"),
                "From": from_col,
                "Events": events_col,
                "Measured (h, median)": st.column_config.NumberColumn(
                    disabled=True, format="%.2f")},
            disabled=["Events", "Measured (h, median)"])

    problem = None
    try:
        draft = _cm_draft(source_label, hours_label, g)
    except ValueError as exc:
        draft, problem = None, str(exc)

    with tab_f:
        st.caption("One file for the whole rate table: a row per default, "
                   "role, resource or activity entry (`kind,name,"
                   "rate_per_hour,fixed_cost,working_hours,valid_from`). "
                   "Where costs come from, the hours and the currency stay "
                   "with the project.")
        f1, f2 = st.columns(2)
        if draft is not None:
            f1.download_button(
                "Save rates as CSV", CostModel.from_dict(draft).to_csv(),
                file_name=_safe_download_name(
                    f"{Path(str(ss.get('log_name', 'log'))).stem}_rates",
                    "") + ".csv",
                mime="text/csv", icon=":material/download:",
                key=f"cm_dl_{g}", width="stretch")
        up = f2.file_uploader("Load rates from CSV", type=["csv"],
                              key=f"cm_up_{g}")
        if up is not None:
            try:
                loaded = CostModel.rows_from_csv(up.getvalue())
            except ValueError as exc:
                st.error(f"That CSV could not be read: {exc}")
            else:
                base = dict(draft or {"source": "model"})
                base["rows"] = [r.as_list() for r in loaded]
                _cm_seed(base)
                st.toast(f"Loaded {len(loaded)} rate entr"
                         f"{'y' if len(loaded) == 1 else 'ies'}.",
                         icon=":material/upload_file:")
                st.rerun(scope="fragment")

    # The check: what the model makes of the whole log, against the log's
    # own costs when it has some.
    if problem:
        st.error(problem)
    elif draft is not None:
        cur = str(ss.get("cm_currency", "")).strip()
        try:
            total, check = _cm_check(lb, lk, csvc,
                                     _json.dumps(draft, sort_keys=True),
                                     rename_spec, own, fh)
        except Exception as exc:
            st.warning(f"The model could not be evaluated: {exc}")
        else:
            from pm4py_ucm.algo.cost import format_cost
            msg = (f"The model prices the whole log at "
                   f"**{format_cost(total, cur)}**.")
            if draft.get("priced_in_log"):
                msg += (" These prices came with the shared log: they were "
                        "computed before its dates were shifted.")
            else:
                _shipped = ss.get(_win.draft_key("cm", "cfg_cost_model")) \
                    or {}
                if _shipped.get("priced_in_log"):
                    try:
                        _was, _ = _cm_check(
                            lb, lk, csvc, _json.dumps(_shipped,
                                                      sort_keys=True),
                            rename_spec, (), fh)
                    except Exception:
                        _was = None
                    if _was is not None:
                        msg += (" Applying re-prices the shared log on its "
                                "shifted dates; the prices it came with "
                                f"total **{format_cost(_was, cur)}**.")
            if check and check["events"]:
                share = check["agree"] / check["events"]
                gap = (check["model_total"] / check["log_total"] - 1
                       if check["log_total"] else None)
                msg += (f" Against {', '.join(check['columns'])}: "
                        f"{check['agree']:,} of {check['events']:,} events "
                        f"({share:.0%}) agree; total "
                        f"{format_cost(check['model_total'], cur)} against "
                        f"{format_cost(check['log_total'], cur)} in the log"
                        + (f" ({gap:+.1%})." if gap is not None else "."))
                (st.success if gap is not None and abs(gap) < 0.02
                 else st.info)(msg, icon=":material/fact_check:")
            else:
                st.info(msg, icon=":material/calculate:")

    st.divider()
    b_gap, b_cancel, b_apply = st.columns([3, 1, 1.2])
    if b_cancel.button("Cancel", width="stretch", key="cm_cancel"):
        st.rerun()
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="cm_apply", disabled=draft is None):
        empty = not draft["rows"] and draft["source"] == "log"
        if draft.get("hours") == "calendar" and not ss.get(_CAL_KEY):
            # A stage-1 model's own working hours become the business
            # calendar the app (and its durations) can then use too.
            _win.commit(ss, _CAL_KEY, draft["working_hours"])
        ss[_win.draft_key("cm", "cfg_cost_model")] = draft
        _win.commit(ss, _costwin.KEY, None if empty else draft)
        ss.pop(_win.draft_key("cm", "cfg_cost_model"), None)
        _win.commit(ss, "cfg_currency", str(ss.get("cm_currency", "")).strip())
        st.rerun()


# ---- Performance overlay… window (V7, #192) --------------------------------
#: The heat-map scale's choices (their labels are what a project restores).
_HEAT_SCOPES = ["Local (per map)", "Per family member (across its maps)",
                "Global (across family members)"]
_HEAT_SCOPE_NOTES = ["each map on its own min/max",
                     "each family member across its maps",
                     "one range across all family members"]
_STATS = ["median", "mean", "total", "p90", "p95", "max"]
_STATS_TAIL = ["min", "std"]

#: The metric chips, grouped by kind, most-used statistics first. Each group
#: is (label, shown, folded): the folded tail appears with *All statistics*.
_OVERLAY_GROUPS = {
    "nodes": [
        ("Frequency", ["traversal_frequency", "frequency", "case_coverage",
                       "relative_frequency", "repeat_frequency"], []),
        ("Service time", [f"{x}_time" for x in _STATS],
         [f"{x}_time" for x in _STATS_TAIL]),
        ("Sojourn time", [f"sojourn_{x}_time" for x in _STATS[:3]],
         [f"sojourn_{x}_time" for x in _STATS[3:] + _STATS_TAIL]),
        ("Cost", [f"cost_{x}" for x in _STATS[:3]],
         [f"cost_{x}" for x in _STATS[3:] + _STATS_TAIL]),
    ],
    "edges": [
        ("Frequency", ["traversal_frequency", "traversal_percentage",
                       "frequency", "case_frequency", "relative_frequency",
                       "percentage"], []),
        ("Time", [f"{x}_time" for x in _STATS],
         [f"{x}_time" for x in _STATS_TAIL]),
        # What a branch costs (#175): on the arcs leaving a choice, a
        # parallel fork or a loop; needs the replay.
        ("Cost", ["cost_branch_case", "cost_branch_total",
                  "cost_branch_share"], []),
    ],
}


def _ovl_key(side: str, group: str) -> str:
    return f"ovl_pick::{side}::{group}"


def _open_overlay_window(h: str, has_costs: bool) -> None:
    """Seed the window from the applied overlay and open it."""
    ss = st.session_state
    for side in ("nodes", "edges"):
        applied = list(ss.get(f"overlay_{side}_applied::{h}") or [])
        for label, shown, folded in _OVERLAY_GROUPS[side]:
            ss[_ovl_key(side, label)] = [m for m in shown if m in applied]
            ss[_ovl_key(side, label) + "::more"] = [m for m in folded
                                                    if m in applied]
        ss[f"ovl_order::{side}"] = applied[:2]
    tails = {m for g in _OVERLAY_GROUPS.values() for _, _, f in g for m in f}
    ss["ovl_all_stats"] = any(
        m in tails for side in ("nodes", "edges")
        for m in ss.get(f"overlay_{side}_applied::{h}") or [])
    ss["ovl_heatmap"] = bool(ss.get(f"overlay_heatmap::{h}", False))
    ss["ovl_scope"] = ss.get(f"overlay_heat_scope::{h}", _HEAT_SCOPES[0])
    ss["ovl_palette"] = _heat_palette_now()
    ss["ovl_replay"] = bool(ss.get(f"overlay_replay::{h}", True))
    _overlay_window(h, has_costs)


def _ovl_picked(side: str) -> List[str]:
    """The side's picks, in chip order."""
    ss = st.session_state
    return [m for label, _, folded in _OVERLAY_GROUPS[side]
            for key in (_ovl_key(side, label),
                        _ovl_key(side, label) + "::more")
            for m in ss.get(key) or []]


def _ovl_chosen(side: str) -> List[str]:
    """The side's picks in the order they were picked: ① first. The order
    is kept in ``ovl_order::<side>`` (a plain value, not a widget)."""
    ss = st.session_state
    picked = _ovl_picked(side)
    order = [m for m in ss.get(f"ovl_order::{side}") or [] if m in picked]
    order += [m for m in picked if m not in order]
    ss[f"ovl_order::{side}"] = order
    return order


def _ovl_limit(side: str, key: str) -> None:
    """A chip row's callback: a third pick on a side is undone (the other
    chips are also greyed out and unclickable once two are picked)."""
    ss = st.session_state
    order = list(ss.get(f"ovl_order::{side}") or [])
    mine = list(ss.get(key) or [])
    elsewhere = [m for m in _ovl_picked(side) if m not in mine]
    room = 2 - len(elsewhere)
    old = [m for m in mine if m in order]
    new = [m for m in mine if m not in order]
    if len(old) + len(new) > room:
        ss[key] = old + new[:max(0, room - len(old))]
    _ovl_chosen(side)          # record the pick order now


def _ovl_swap(side: str) -> None:
    ss = st.session_state
    ss[f"ovl_order::{side}"] = list(reversed(_ovl_chosen(side)))


def _ovl_chip_css(side: str, chosen: List[str], has_costs: bool,
                  palette: str = "standard") -> str:
    """Colour the picked chips: ① in its heat-map colour (the chosen
    palette's), ② in grey; once two are picked, the other chips are greyed
    out and unclickable. Chips are styled by position, so their labels
    never change (a widget whose labels change is a new widget to Streamlit
    and loses its picks)."""
    rules = []
    for i, (label, shown, folded) in enumerate(_OVERLAY_GROUPS[side]):
        if label == "Cost" and not has_costs:
            continue
        for suffix, opts in (("", shown), ("_more", folded)):
            box = f".st-key-ovl_c_{side}_{i}{suffix}"
            for rank, metric in enumerate(chosen[:2]):
                if metric not in opts:
                    continue
                nth = opts.index(metric) + 1
                if rank == 0:
                    colour = _heat_colour(metric, palette)
                    rules.append(
                        f"{box} button:nth-of-type({nth}){{background:{colour}"
                        f" !important;border-color:{colour} !important;"
                        "color:#fff !important}")
                else:
                    rules.append(
                        f"{box} button:nth-of-type({nth}){{background:#d5d9de"
                        " !important;border-color:#aab1ba !important;"
                        "color:#333 !important}")
            if len(chosen) >= 2:
                rules.append(
                    f"{box} button[kind='pills']{{opacity:.4;"
                    "pointer-events:none}")
    return "\n".join(rules)


def _heat_colour(metric: Optional[str], palette: str = "standard") -> str:
    """The dark end of a metric's heat-map ramp, for the window's picks and
    preview: red, brown or blue by kind of metric in the standard palette,
    the one ramp's dark end in the others."""
    if not metric:
        return "#9aa3ad"
    from pm4py_ucm.visualization.ucm.variants import classic as _cl
    if palette in _HEAT_PALETTE_WORDS:
        return _cl._heat_color(1.0, _cl.heat_kind(metric, "@" + palette))
    return {"time": "#c0392b", "cost": "#8b5a2b"}.get(_cl.heat_kind(metric),
                                                      "#2b6cb0")


def _overlay_preview_svg(node: Optional[str], edge: Optional[str],
                         heat: bool, palette: str = "standard") -> str:
    """A tiny map drawn the way the choice will draw the real one: ① of each
    side colours (and, for edges, thickens) when the heat-map is on, in the
    chosen palette."""
    from pm4py_ucm.visualization.ucm.variants import classic as _cl
    alt = palette in _HEAT_PALETTE_WORDS
    nc, ec = _heat_colour(node, palette), _heat_colour(edge, palette)
    grey = "#9aa3ad"

    def fill(level):           # 0..1 → a tint of the node colour
        if not heat or not node:
            return "#f7f4ee"
        if alt:                # the renderer's own fill ramp
            return _cl._heat_fill_color(
                level, _cl.heat_kind(node, "@" + palette))
        return {0.2: "#fbe9e7", 0.6: "#f3b8ae", 1.0: "#e57368"}[level] \
            if nc == "#c0392b" else (
            {0.2: "#e8f0fa", 0.6: "#b6cdee", 1.0: "#6f9bd8"}[level]
            if nc == "#2b6cb0" else
            {0.2: "#f3ebe3", 0.6: "#d9bfa3", 1.0: "#b58a5e"}[level])

    def stroke(w, level):
        if not (heat and edge):
            return grey, 2
        if alt:                # the ramp runs light to dark with the value
            return _cl._heat_color(
                level, _cl.heat_kind(edge, "@" + palette)), w
        return ec, w

    e_main, w_main = stroke(6, 1.0)
    e_hi, w_hi = stroke(5, 0.8)
    e_lo, w_lo = stroke(1.5, 0.1)
    # An activity's contour takes the ramp too, under an alternative palette.
    box = (lambda level: _cl._heat_color(
        level, _cl.heat_kind(node, "@" + palette))) \
        if alt and heat and node else (lambda level: "#555")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 150" width="360" height="150" role="img"
  aria-label="Preview of the overlay" style="background:#fbfaf7;border:1px solid #e6e1d8;border-radius:8px">
  <path d="M28 75 H108" stroke="{e_main}" stroke-width="{w_main}" fill="none"/>
  <path d="M158 75 C190 75 190 35 222 35" stroke="{e_hi}" stroke-width="{w_hi}" fill="none"/>
  <path d="M158 75 C190 75 190 115 222 115" stroke="{e_lo}" stroke-width="{w_lo}" fill="none"/>
  <path d="M272 35 C300 35 300 75 322 75 M272 115 C300 115 300 75 322 75"
        stroke="{grey}" stroke-width="2" fill="none"/>
  <circle cx="22" cy="75" r="7" fill="#333"/>
  <path d="M322 63 L338 75 L322 87 Z" fill="#333"/>
  <rect x="108" y="62" width="50" height="26" rx="5" fill="{fill(0.2)}" stroke="{box(0.2)}"/>
  <text x="133" y="79" font-size="9" text-anchor="middle" font-family="sans-serif">Register</text>
  <rect x="222" y="22" width="50" height="26" rx="5" fill="{fill(1.0)}" stroke="{box(1.0)}" stroke-width="{2 if alt and heat and node else 1}"/>
  <text x="247" y="39" font-size="9" text-anchor="middle" font-family="sans-serif">Assess</text>
  <rect x="222" y="102" width="50" height="26" rx="5" fill="{fill(0.6)}" stroke="{box(0.6)}"/>
  <text x="247" y="119" font-size="9" text-anchor="middle" font-family="sans-serif">Quick</text>
</svg>"""


@st.dialog("Performance overlay", width="large")
def _overlay_window(h: str, has_costs: bool):
    ss = st.session_state
    st.caption("Pick up to 2 per side. The first one (**①**, in its colour) "
               "drives the heat-map and is printed first; the second "
               "(**②**, in grey) is printed beside it. Most-used statistics "
               "come first.")
    show_all = st.toggle("All statistics (min, std and the rarer ones)",
                         key="ovl_all_stats")
    c_nodes, c_edges, c_prev = st.columns([1.1, 1, 1], gap="medium")
    chosen = {}
    # The palette being chosen in this window (its select is drawn below,
    # but its value is known from the start of the run): the picks and the
    # preview are drawn in it, so the colours match what the model will show.
    _ovl_pal = ss.get("ovl_palette", "standard")
    if _ovl_pal not in _HEAT_PALETTE_LABELS:
        _ovl_pal = "standard"
    for col, side, title in ((c_nodes, "nodes", "On activities"),
                             (c_edges, "edges", "On edges")):
        with col:
            st.markdown(f"**{title}** :gray[pick up to 2]")
            for label, shown, folded in _OVERLAY_GROUPS[side]:
                if label == "Cost" and not has_costs:
                    continue
                key = _ovl_key(side, label)
                i = [g[0] for g in _OVERLAY_GROUPS[side]].index(label)
                # Fixed options and labels: a widget whose options change
                # is a new widget to Streamlit, which resets its picks. So
                # ① and ② are shown by colour (CSS by position), and the
                # folded statistics are a second row of their own.
                with st.container(key=f"ovl_c_{side}_{i}"):
                    st.pills(label, shown, selection_mode="multi", key=key,
                             on_change=_ovl_limit, args=(side, key))
                if folded and (show_all or ss.get(key + "::more")):
                    with st.container(key=f"ovl_c_{side}_{i}_more"):
                        st.pills(f"{label}: more", folded,
                                 selection_mode="multi", key=key + "::more",
                                 label_visibility="collapsed",
                                 on_change=_ovl_limit,
                                 args=(side, key + "::more"))
            picks = _ovl_chosen(side)
            if len(picks) == 2:
                s1, s2 = st.columns([4, 1], vertical_alignment="center")
                s1.caption(f"① **{picks[0]}** drives the heat-map · "
                           f"② {picks[1]}")
                s2.button(":material/swap_horiz:", key=f"ovl_swap_{side}",
                          on_click=_ovl_swap, args=(side,),
                          help="Swap ① and ②.")
            elif picks:
                st.caption(f"① **{picks[0]}** drives the heat-map.")
            st.html(f"<style>{_ovl_chip_css(side, picks, has_costs, _ovl_pal)}"
                    "</style>")
            chosen[side] = picks[:2]
    with c_prev:
        st.markdown("**Preview**")
        heat = st.checkbox("Heat-map emphasis", key="ovl_heatmap")
        n1 = (chosen["nodes"] or [None])[0] if chosen["nodes"] else None
        e1 = (chosen["edges"] or [None])[0] if chosen["edges"] else None
        # As an <img>: st.html drops an <svg>.
        _image(_overlay_preview_svg(n1, e1, heat, _ovl_pal),
               "Preview of the overlay on a three-activity model")
        if heat and (n1 or e1):
            st.caption(" · ".join(x for x in (
                f"activities: ① {n1}" if n1 else "",
                f"edges: ① {e1}, thicker = higher" if e1 else "") if x)
                + f" ({_heat_colour_words(n1, e1, ss.get('ovl_palette'))}).")
        st.selectbox(
            "Heat-map colours", list(_HEAT_PALETTE_LABELS),
            format_func=_HEAT_PALETTE_LABELS.get, key="ovl_palette",
            disabled=not heat,
            help="Standard uses one colour per kind of metric: red for "
                 "times, blue for counts, brown for costs. The other two "
                 "use a single ramp for every kind, which does not depend "
                 "on telling those colours apart: yellow to navy reads "
                 "with the common colour-vision deficiencies and in a "
                 "greyscale print, greyscale is the plainest. Thickness "
                 "carries the value in all three. The picks and the "
                 "sketch above take the chosen colours. Kept for the "
                 "session and saved "
                 "with the project; the BPMN file keeps the standard "
                 "colours.")
        family = bool(ss.get("family_result"))
        st.radio(
            "Heat-map scale", _HEAT_SCOPES, key="ovl_scope",
            disabled=not heat,
            captions=[n + ("" if family or i == 0 else " · needs a family")
                      for i, n in enumerate(_HEAT_SCOPE_NOTES)],
            help="In the single-model Model view the last two are the whole "
                 "model; they differ in the Family view.")
        st.checkbox(
            "Replay the log for traversal counts", key="ovl_replay",
            help="The traversal metrics count how often the log walks the "
                 "model, which makes the numbers add up, but need a full "
                 "replay (minutes on a large log). Off, they fall back to "
                 "observed event and directly-follows counts, and the "
                 "edges' Cost metrics (what a branch costs) show nothing.")

    st.divider()
    b_gap, b_cancel, b_apply = st.columns([3, 1, 1.2])
    if b_cancel.button("Cancel", width="stretch", key="ovl_cancel"):
        st.rerun()
    ok = chosen["nodes"] is not None and chosen["edges"] is not None
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="ovl_apply", disabled=not ok):
        for side in ("nodes", "edges"):
            # Staged and applied together: the project restore and the
            # per-log defaults read the staged copy.
            ss[f"overlay_{side}::{h}"] = list(chosen[side])
            ss[f"overlay_{side}_applied::{h}"] = list(chosen[side])
        ss[f"overlay_heatmap::{h}"] = bool(ss["ovl_heatmap"])
        ss[f"overlay_heat_scope::{h}"] = ss["ovl_scope"]
        ss["cfg_heat_palette"] = ss.get("ovl_palette", "standard")
        ss[f"overlay_replay::{h}"] = bool(ss["ovl_replay"])
        st.rerun()
    _guide_inline("overlay", here="overlay")


# ---- Custom decomposition window (#193) -----------------------------------
# Choosing Custom in the rail's Decomposition box (or its ✎) seeds the
# window's drafts and asks for the window; it is drawn at the end of the
# rail, once the mined tree its preview needs is known. Apply commits the
# drafts AND applies the spec (the window is the apply step for Custom);
# Cancel, or closing the window, puts back the choice the box had before.

def _decomp_open(revert_to: str = "Custom") -> None:
    ss = st.session_state
    ss["_decomp_revert"] = revert_to
    _win.open_drafts(ss, "decomp", _decomp.WINDOW_DEFAULTS)
    ss["_decomp_requested"] = True


def _decomp_choice_changed() -> None:
    ss = st.session_state
    if ss.get("cfg_decomp_preset") == "Custom":
        _decomp_open(ss.get("_decomp_choice_last", "auto"))


def _decomp_cancel() -> None:
    ss = st.session_state
    _win.close(ss, "decomp", _decomp.WINDOW_DEFAULTS)
    ss.pop("_decomp_requested", None)
    back = ss.pop("_decomp_revert", None)
    if back in _decomp.OPTIONS:
        ss["cfg_decomp_preset"] = back


def _decomp_ops_reset() -> None:
    for k in _decomp.OPS:
        _win.commit(st.session_state, f"decomp_{k}", True)


def _decomp_start_from(mx: int, mn: int) -> None:
    ss = st.session_state
    ss[_win.draft_key("decomp", _decomp.MX)] = int(mx)
    ss[_win.draft_key("decomp", _decomp.MN)] = int(mn)
    ss[_win.draft_key("decomp", _decomp.BR)] = _decomp.BALANCE


def _decomp_edit() -> None:
    """✎, whatever the box shows: the Custom window, starting from the
    current choice (a pre-set's sizes; Custom's own; otherwise the last
    Custom values). Cancel puts the current choice back."""
    ss = st.session_state
    cur = ss.get("cfg_decomp_preset", "auto")
    _decomp_open(cur if cur in _decomp.OPTIONS else "auto")
    if cur in _decomp.PRESETS:
        _decomp_start_from(*_decomp.PRESETS[cur])
    ss["cfg_decomp_preset"] = "Custom"


def _decomp_draft_ops_on() -> None:
    for k in _decomp.OPS:
        st.session_state[_win.draft_key("decomp", f"decomp_{k}")] = True


@st.dialog("Custom decomposition", width="large", on_dismiss=_decomp_cancel)
def _decomp_window(tree, split_on: bool) -> None:
    from pm4py_ucm.objects.ucm.conversion.decomposition import (
        plan_outline, suggest_decomposition)
    ss = st.session_state
    dk = lambda k: _win.draft_key("decomp", k)  # noqa: E731
    if not _win.is_open(ss, "decomp"):          # a stale request
        _win.open_drafts(ss, "decomp", _decomp.WINDOW_DEFAULTS)
    n_acts = 0
    auto = None
    if tree is not None:
        auto = suggest_decomposition(tree)
        n_acts = int(sum(o["activities"] for o in plan_outline(tree, {
            "on_root_sequence": False, "on_parallel": False,
            "on_alternative": False, "on_loop": False})))
    # Slider ranges follow the log, so a draft out of range (a project
    # saved on a bigger log) is clamped before the slider is drawn.
    mx_hi = max(40, n_acts, int(ss[dk(_decomp.MX)]))
    mn_hi = max(20, int(ss[dk(_decomp.MN)]))
    ss[dk(_decomp.MX)] = min(max(2, int(ss[dk(_decomp.MX)])), mx_hi)
    ss[dk(_decomp.MN)] = min(max(1, int(ss[dk(_decomp.MN)])), mn_hi)
    st.caption("The size of the maps the Model and Scenarios views cut the "
               "process into. *off*, *auto* and the pre-sets need no window."
               + (f" This log has {n_acts} activities in its mined process."
                  if n_acts else ""))
    c_set, c_prev = st.columns([1, 1.1], gap="large")
    with c_set:
        st.slider("Largest map: at most this many activities", 2, mx_hi,
                  step=1, key=dk(_decomp.MX))
        st.caption("A bigger map is cut at its largest sub-process.")
        st.slider("Smallest plug-in: at least this many activities", 1,
                  mn_hi, step=1, key=dk(_decomp.MN))
        st.caption("Smaller pieces stay inline, on the map that holds them.")
        st.slider("Balance", 0.0, 1.0, step=0.05, key=dk(_decomp.BR))
        st.caption("A parallel or sequence branch needs this share of its "
                   "parent's activities to become a plug-in.")
        st.markdown("**Start from** :gray[largest / smallest]")
        b_auto, b_6, b_8 = st.columns(3)
        if auto is not None:
            b_auto.button(
                f"auto {auto['max_leaves_per_map']} / "
                f"{auto['min_leaves_to_decompose']}",
                key="decomp_from_auto", width="stretch",
                on_click=_decomp_start_from,
                args=(auto["max_leaves_per_map"],
                      auto["min_leaves_to_decompose"]),
                help="The sizes auto fits to this log's mined process.")
        b_6.button("small 6 / 3", key="decomp_from_6", width="stretch",
                   on_click=_decomp_start_from, args=(6, 3))
        b_8.button("larger 8 / 4", key="decomp_from_8", width="stretch",
                   on_click=_decomp_start_from, args=(8, 4))
        off = [k for k in _decomp.OPS if not ss[dk(f"decomp_{k}")]]
        if off:
            st.info("The loaded project keeps "
                    + ", ".join(_decomp.OP_WORDS[k] for k in off)
                    + " inline (no plug-in for them); this is honoured.",
                    icon=":material/info:")
            st.button("Cut on every operator again", type="tertiary",
                      key="decomp_ops_on", on_click=_decomp_draft_ops_on)
    rules = {k: bool(ss[dk(f"decomp_{k}")]) for k in _decomp.OPS}
    spec = _decomp.spec_of(rules, {
        "max_leaves_per_map": int(ss[dk(_decomp.MX)]),
        "min_leaves_to_decompose": int(ss[dk(_decomp.MN)]),
        "balance_ratio": float(ss[dk(_decomp.BR)])})
    with c_prev:
        st.markdown("**Preview**")
        if tree is None:
            st.caption("The preview needs the mined process; it appears "
                       "once the log is mined.")
        else:
            outline = plan_outline(tree, dict(spec))
            svg = _decomp.outline_svg(outline)
            if svg is not None:
                _image(svg, "Outline of the maps this decomposition "
                            "gives")
            else:
                with st.container(height=260):
                    st.markdown(_decomp.outline_lines(outline))
            st.success(_decomp.summary(outline))
            cap = int(ss[dk(_decomp.MX)])
            over = [o for o in outline if o["activities"] > cap]
            if over:
                st.caption(
                    f"{len(over)} map{'s' if len(over) != 1 else ''} keep"
                    f"{'' if len(over) != 1 else 's'} more than {cap} "
                    "activities: no sub-process left inside is as big as "
                    "the smallest plug-in.")
            if split_on:
                st.caption("Shown for the whole log; with *Split by "
                           "attribute* on, each value's model is cut with "
                           "the same settings.")

    st.divider()
    _, b_cancel, b_apply = st.columns([3, 1, 1.2])
    if b_cancel.button("Cancel", width="stretch", key="decomp_cancel"):
        _decomp_cancel()
        st.rerun()
    if b_apply.button("Apply", type="primary", width="stretch",
                      key="decomp_apply"):
        _win.apply(ss, "decomp", _decomp.WINDOW_DEFAULTS)
        ss.pop("_decomp_revert", None)
        ss["applied_decomp"] = _decomp.candidate(ss, "Custom")
        st.rerun()
    _guide_inline("decomp", here="decomp")


def _open_project_step():
    """A settings-only project names the log it was saved on: offer the
    bundled sample or the open log when they are that file, or ask for it."""
    ss = st.session_state
    held = ss.get("_open_project") or {}
    try:
        doc, _ = _sessions.load(held["data"])
    except Exception as exc:  # it loaded a moment ago; be safe anyway
        st.error(f"Could not open this project: {exc}")
        return
    want_name, want_sha = doc.log.name, doc.log.sha256
    st.markdown(f"**:material/inventory_2: {held.get('name', 'Project')}**")
    st.caption(
        f"Saved on `{want_name}`"
        + (f" (fingerprint {want_sha[:6]}…{want_sha[-3:]})" if want_sha else "")
        + (f" · app {doc.app_version}" if doc.app_version else "")
        + (f" · {doc.created_utc[:10]}" if doc.created_utc else ""))

    options: Dict[str, Dict] = {}
    for label, path in _sample_paths().items():
        if path.name == want_name:
            same = _log_fingerprint(path.name, path.read_bytes()) == want_sha
            options[f"Use the bundled sample {label}"
                    + (" — ✓ same file" if same else
                       " — a different version")] = {
                "kind": "sample", "path": path}
    if "log_bytes" in ss:
        same = ss.get("log_hash") == want_sha
        options[f"Use the open log {ss['log_name']}"
                + (" — ✓ same file" if same else " — a different file")] = {
            "kind": "open"}
    options["Supply the log myself"] = {"kind": "upload"}
    pick = st.radio("Its log", options=list(options), key="open_proj_pick",
                    help="A different file is accepted with a warning: "
                         "filters and renames are re-applied by name.")
    choice = options[pick]
    log_up = None
    if choice["kind"] == "upload":
        log_up = st.file_uploader(
            "Drop the log", type=_OPEN_TYPES[:-1],
            key=f"open_proj_log::{ss.get('project_uploader_nonce', 0)}")
        _privacy_note()
        if log_up is not None and want_sha and _log_fingerprint(
                log_up.name, log_up.getvalue()) != want_sha:
            st.warning("This is not the file the project was saved on; its "
                       "settings will be applied anyway.",
                       icon=":material/warning:")

    st.divider()
    c_back, c_gap, c_cancel, c_go = st.columns([1, 2, 1, 1.3])
    if c_back.button("‹ Back", width="stretch", key="open_back"):
        ss.pop("_open_step", None)
        st.rerun(scope="fragment")
    if c_cancel.button("Cancel", width="stretch", key="open_proj_cancel"):
        _close_open_window()
        st.rerun()
    ready = choice["kind"] != "upload" or log_up is not None
    if c_go.button("Open project", type="primary", width="stretch",
                   key="open_proj_go", disabled=not ready):
        if choice["kind"] == "sample":
            p = choice["path"]
            ss["pending_project"] = _pending_from(
                doc, p.name, p.read_bytes(), "sample")
        elif choice["kind"] == "upload":
            ss["pending_project"] = _pending_from(
                doc, log_up.name, log_up.getvalue(), "upload")
        else:
            # The open log's own bytes, so the project is applied at the top
            # of the next run, before the sidebar's widgets exist (writing
            # their keys after they are drawn raises). Re-accepting the same
            # bytes is a no-op.
            ss["pending_project"] = _pending_from(
                doc, ss["log_name"], ss["log_bytes"], "open")
        _remember_project(held["data"], held.get("name", "Project"),
                          want_name, want_sha, False)
        _close_open_window(want_name)
        st.rerun()



# ---- Opening a log, in two steps ---------------------------------------------
# A closed st.dialog stays on screen, greyed, until the run that follows it
# ends — and that run is the long one (reading, profiling, mining), so its
# progress boxes sat hidden behind the dead window and the app looked
# frozen. So the run right after a choice draws the page as it is with no
# log open — the rail's widgets included, which is cheap and keeps their
# values (a run that skips a widget makes Streamlit drop its value) — says
# what is opening, and ends, which removes the window. A fragment timer then
# starts the real run, whose progress is in view. The log is only held
# aside for that one run (see the "Open a log to begin" block).
_opening_name = st.session_state.pop("_opening", None)
_opening_held = None
if _opening_name and "log_bytes" in st.session_state:
    _opening_held = st.session_state.pop("log_bytes")


# ---- Reading a newly opened log, visibly -----------------------------------
# The first run on a new log parses and profiles it (1–3 s on the bundled
# samples, much longer on a big upload) before mining's own progress box
# appears, and that work happened behind a blank page. Do it here, once per
# log, inside a status box that names each step and the counts it found.
# Every helper is cached, so the rest of the run reuses these results.
def _read_new_log() -> None:
    ss = st.session_state
    name, kind, data = ss["log_name"], ss.get("log_kind", ""), ss["log_bytes"]
    cols, fh = ss.get("applied_csv_columns"), ss["log_hash"]
    with st.status(f"Reading {name} ({_size_text(len(data))})…",
                   expanded=True) as box:
        t0 = time.time()
        st.write(":material/description: Parsing the events…")
        df = _load_log_df(data, kind, cols, fh)
        n_cases = int(df["case:concept:name"].nunique())
        st.write(f":material/check: {n_cases:,} cases · {len(df):,} events · "
                 f"{df['concept:name'].nunique():,} activities")
        st.write(":material/query_stats: Profiling it (variants, timestamps, "
                 "case attributes)…")
        _log_is_interval(data, kind, cols, fh)
        _activity_names(data, kind, cols, fh)
        _screen_log(data, kind, cols, (), fh)
        _split_attributes(data, kind, cols, (), fh)
        box.update(
            label=(f"Read {name}: {n_cases:,} cases, {len(df):,} events "
                   f"({time.time() - t0:.1f} s). Mining comes next."),
            state="complete", expanded=False)
    ss["_read_fh"] = fh


if ("log_bytes" in st.session_state
        and st.session_state.get("_read_fh") != st.session_state.get("log_hash")
        and (st.session_state.get("log_kind") not in _TABLE_KINDS
             or st.session_state.get("applied_csv_columns") is not None)):
    try:
        _read_new_log()
    except Exception:
        # Reading errors are reported where the log is used, with context.
        pass

#: The foot of the rail. The docs are on `next` until 0.10 is released.
_DOCS_NEXT_URL = ("https://github.com/ProcessMining-uOttawa/pm4py-ucm/"
                  "blob/next/docs")
_LICENSE_URL = ("https://github.com/ProcessMining-uOttawa/pm4py-ucm/"
                "blob/main/LICENSE")
_RAIL_FOOTER_HTML = (
    '<div class="pm-foot">Research software, provided as is, without '
    f'warranty (<a href="{_LICENSE_URL}" target="_blank" rel="noopener">'
    'GPL-3.0</a>).<br>'
    f'<a href="{_DOCS_NEXT_URL}/privacy.md" target="_blank" rel="noopener">'
    'Privacy</a> · '
    f'<a href="{_DOCS_NEXT_URL}/accessibility.md" target="_blank" '
    'rel="noopener">Accessibility</a></div>')

with st.sidebar:
    # Brand at the top of the rail — the app's name (→ repo), the version
    # actually running (→ that release's notes), and the attribution. The
    # design carries the identity here rather than in a main-area title.
    _repo_url = "https://github.com/ProcessMining-uOttawa/pm4py-ucm"
    _release_url = f"{_repo_url}/releases/tag/v{_version}"
    if _LOGO_PATH.is_file():
        # Compact brand mark, centred by placing it in the middle of three
        # columns (st.image has no align option, and a fixed-width image
        # otherwise hugs the rail's left edge). The 1:2:1 split renders the
        # logo at ~half the rail width (~120 px).
        _lc = st.columns([1, 2, 1])
        with _lc[1]:
            # Through _image: st.image writes no text alternative.
            _image(_LOGO_PATH.read_bytes(), "PM4Py-UCM")
    else:  # fallback to the wordmark if the asset is missing
        st.markdown(
            f'<div class="pm-brand">'
            f'<a href="{_repo_url}" target="_blank" rel="noopener">'
            f'PM4Py-UCM</a></div>', unsafe_allow_html=True,
        )
    st.markdown(
        f'<div class="pm-byline" style="text-align:center">'
        f'<a href="{_release_url}" target="_blank" rel="noopener">'
        f'v{_html_escape_min(_version)}</a>. '
        f'<a href="https://damyot.github.io/" target="_blank" '
        f'rel="noopener">Daniel Amyot</a>, uOttawa, 2026</div>',
        unsafe_allow_html=True,
    )
    if _PRERELEASE:
        st.markdown(
            f'<div style="text-align:center"><span class="pm-pre" '
            f'title="A {_PRERELEASE} of the next version: features and '
            f'saved projects may still change.">Pre-release · '
            f'{_PRERELEASE}</span></div>', unsafe_allow_html=True)
    # The log card (V7, #187): what is open. Filled in further down, once
    # the log is read and mined; until then it says no log is open.
    _rail_card = st.empty()
    _rail_card.markdown(
        '<div class="pm-log pm-log--empty"><div class="pm-log__name">'
        'No log open</div><div class="pm-log__meta">Open a sample, your own '
        'log or a saved project.</div></div>', unsafe_allow_html=True)
    # Open… (#188): samples, your own log and saved projects in one window.
    # Save… joins it with #189.
    _rail_open, _rail_save = st.columns(2)
    if _rail_open.button("Open…", icon=":material/folder_open:",
                         type="primary", width="stretch", key="open_btn",
                         help="Open a bundled sample, your own log or a "
                              "saved project.") or st.session_state.pop(
                                  "_open_requested", False):
        _open_dialog()
    # Save… (#189): the window needs the whole session's settings, which are
    # gathered at the end of the rail, so the click only asks for it here.
    _rail_save.button(
        "Save…", icon=":material/save:", width="stretch", key="save_btn",
        disabled="log_bytes" not in st.session_state,
        on_click=lambda: st.session_state.update(_save_requested=True),
        help="Save the project, share it with its log, export a Python "
             "pipeline or the filtered log.")
    # Log columns, performers & costs… (#191): what the log's attributes
    # mean. Like Save…, the click asks for the window, drawn once the log's
    # columns are known.
    st.button(
        "Log columns & costs…", icon=":material/table_chart:",
        width="stretch", key="cols_btn",
        disabled="log_bytes" not in st.session_state,
        on_click=lambda: st.session_state.update(_cols_requested=True),
        help="Which column holds what, who performs the activities (the "
             "map's components), and the cost columns.")
    # Cost model… (#175 stage 1): rates, fixed costs, working hours. Drawn,
    # like the columns window, once the log is read.
    _cm_now = st.session_state.get(_costwin.KEY)
    st.button(
        "Cost model (on)…" if _costwin.active(st.session_state)
        else "Cost model…", icon=":material/payments:",
        width="stretch", key="cm_btn",
        disabled="log_bytes" not in st.session_state,
        on_click=lambda: st.session_state.update(_cm_requested=True),
        help="Hourly rates per role and resource, fixed costs per activity "
             "and working hours: what each event costs. "
             + (_costwin.describe(_cm_now) + "." if _cm_now else
                "None yet: costs come from the log's own columns."))
    # Business calendar… (#175 stage 2) and the app-wide clock: one switch
    # for every duration the app measures.
    _cal_now = st.session_state.get(_CAL_KEY)
    st.button(
        "Business calendar…", icon=":material/calendar_month:",
        width="stretch", key="cal_btn",
        disabled="log_bytes" not in st.session_state,
        on_click=lambda: st.session_state.update(_cal_requested=True),
        help="Working time per weekday, holidays and a time zone. "
             + (_calwin_describe(_cal_now) if _cal_now else
                "None yet: durations count every hour."))
    if _cal_now:
        st.session_state.setdefault(_calwin.CLOCK_KEY, "wall")
        st.segmented_control(
            "Durations", list(_calwin.CLOCKS), key="cfg_clock",
            format_func=lambda c: _calwin.CLOCKS[c], required=True,
            width="stretch",
            help="Every duration in the app (the Model, Family, "
                 "Organisation and Dashboards views), measured around the "
                 "clock or in the business calendar's working time "
                 "(shown in work-h). Dates, and the log filters, stay on "
                 "the calendar.")
    # Slot for the two pre-mining transforms (activity rename + log
    # filters): log-level windows, so they sit under the card, in the order
    # they apply. They are *rendered* later — they need the loaded log,
    # which the log-source section provides further down — and a container
    # reserves the position now.
    _transforms_slot = st.container()
    st.header(":material/conversion_path: Inductive miner")
    st.session_state.setdefault("cfg_noise", 0.2)   # default; a project overrides
    noise_threshold = st.slider(
        "Noise threshold", min_value=0.0, max_value=1.0,
        step=0.05, key="cfg_noise",
        help=(
            "IMf threshold. 0.0 = classic Inductive Miner. "
            "0.2 is a common practical default."
        ),
    )

    # One control that both discloses the section and switches it on: shut
    # and off, or open and on (as the V6 Log filters section was).
    # The three settings are only rendered while it is open, and Streamlit
    # drops the state of a widget it does not render, so they are mirrored
    # with _sticky: closing the section and opening it again brings back
    # the thresholds that were set.
    st.session_state.setdefault("cfg_prune_on", False)
    _prune_on = st.checkbox(
        ":material/content_cut: Infrequent paths", key="cfg_prune_on",
        help="Remove from the mined model the paths few cases take. "
             "Opening this shows the thresholds; closing it switches the "
             "removal off and remembers them. It applies to every view "
             "(Model, Scenarios, Family, Compare, Dashboards).",
    )
    _prune_share_pct, _prune_min_cases = 0, 0
    _prune_drop = bool(_sticky_get("cfg_prune_drop", False))
    if _prune_on:
        _sticky("cfg_prune_share", lambda: 0)
        _prune_share_pct = st.slider(
            "Minimum branch share (%)", min_value=0, max_value=50, step=1,
            key="cfg_prune_share",
            help=(
                "Removes from the mined model every branch taken less often "
                "than this at its decision point: a branch of a choice, a "
                "rarely taken skip, or a rarely taken repeat of a loop. Forks "
                "and joins left with one branch disappear, and so does an "
                "optional parallel branch that is almost never taken. The most "
                "frequent branch of a choice is always kept. 0 = off.\n\n"
                "Unlike the noise threshold, this acts on the finished model, "
                "using how often the log actually walks each branch, so the "
                "structure of what remains does not change. In a split model "
                "and in the Family view, every model is judged on "
                "its own cases."
            ),
        )
        _sticky_save("cfg_prune_share")
        _sticky("cfg_prune_cases", lambda: 0)
        _prune_min_cases = st.number_input(
            "Minimum cases per branch", min_value=0, step=1,
            key="cfg_prune_cases",
            help=(
                "Also removes a branch that fewer than this many cases take, "
                "whatever its share. Useful against a branch that is half of "
                "a decision only a handful of cases ever reach. 0 = off."
            ),
        )
        _sticky_save("cfg_prune_cases")
        _sticky("cfg_prune_drop", lambda: False)
        _prune_drop = st.checkbox(
            "Drop the cases on removed paths", key="cfg_prune_drop",
            disabled=not (_prune_min_cases or _prune_share_pct),
            help=(
                "What happens to the cases that took a removed path.\n\n"
                "**Off (keep):** they stay in the log. They no longer fit the "
                "model exactly, which the fit note reports, and their counts "
                "land on the closest remaining path.\n\n"
                "**On (drop):** they are left out, as a log filter would do. "
                "The removal then makes no remaining case non-fitting, "
                "percentages add up over them, and the counts, times, "
                "scenarios and dashboards all describe that smaller set."
            ),
        )
        _sticky_save("cfg_prune_drop")
        if not (_prune_min_cases or _prune_share_pct):
            st.caption("Set a threshold above to remove paths.")

    prune_spec_wanted = _prune_spec(_prune_min_cases, _prune_share_pct,
                                    _prune_drop)

    st.subheader(":material/call_split: Decomposition")
    _ss = st.session_state
    # Custom opens the *Custom decomposition* window (#193); ✎ opens it
    # from any choice, starting from that choice's sizes. off, auto and the pre-sets need no window. The
    # selectbox's value is remembered under _decomp_choice_last, so choosing
    # Custom and then cancelling the window puts the old choice back.
    _seed_choice("cfg_decomp_preset", _decomp.OPTIONS, "auto")
    _dc_box, _dc_edit = st.columns([5, 1], vertical_alignment="bottom")
    decomposition_preset = _dc_box.selectbox(
        "Decomposition",
        options=_decomp.OPTIONS,
        key="cfg_decomp_preset",
        on_change=_decomp_choice_changed,
        disabled="log_bytes" not in _ss,
        help=(
            "Splits the Model tab's UCM into a root map + plug-ins. "
            "**auto** fits the map size to the mined tree's shape; a "
            "**Pre-set** pins fixed max/min activities per map; "
            "**Custom** opens a window to set them by hand, with a preview "
            "of the maps. The Scenarios view builds its model with the "
            "same setting: scenarios and their OR-fork conditions are "
            "attached to the plug-in maps too."
        ),
    )
    _dc_edit.button(
        ":material/edit:", key="decomp_edit_btn",
        disabled="log_bytes" not in _ss,
        on_click=_decomp_edit,
        help="Set the map sizes by hand (Custom), starting from the "
             "current choice. Cancel keeps the current choice.")
    _ss["_decomp_choice_last"] = decomposition_preset
    # The four operator rules left the app (always on); a loaded project
    # that turns one off is honoured, and says so here.
    _ops_off = _decomp.ops_off(_ss)
    if decomposition_preset != "off" and _ops_off:
        st.caption(
            ":material/info: This project keeps "
            + ", ".join(_decomp.OP_WORDS[k] for k in _ops_off)
            + " inline (no plug-in for them).")
        st.button("Cut on every operator again", key="decomp_ops_reset",
                  type="tertiary", on_click=_decomp_ops_reset)
    candidate_spec = _decomp.candidate(_ss, decomposition_preset)
    if "applied_decomp" not in st.session_state:
        st.session_state["applied_decomp"] = candidate_spec
    if (candidate_spec != st.session_state["applied_decomp"]
            and not _win.is_open(st.session_state, "decomp")):
        # While the Custom window is open, its Apply is the apply step.
        # Applying must NOT st.rerun(): a rerun aborts the script
        # before every widget below this point (the rest of the
        # sidebar — resource attribute, overlays, the Notation radio —
        # and the whole main body) is instantiated, and Streamlit
        # DROPS the state of widgets skipped in a run. That is what
        # silently flipped the Notation radio back to UCM whenever a
        # decomposition change was applied. Updating the session value
        # and falling through lets THIS run continue with the new
        # spec; the button disappears by itself on the next run.
        if st.button("Apply changes", type="primary"):
            st.session_state["applied_decomp"] = candidate_spec
        else:
            st.warning("Decomposition has unapplied changes.")
    # Filled further down, once the log and its filters are known: the
    # split's choices are the log's own case attributes.
    _split_slot = st.container()

    # Performers and costs: set in the *Log columns, performers & costs…*
    # window (#191). Here, the committed values the rest of the run uses.
    _ss = st.session_state
    if _ss.get("cfg_resource_choice") not in _RES_OPTS:
        _ss["cfg_resource_choice"] = _RES_BUILTIN[0]
    # The log's own columns: the performer is seeded from them once per log
    # and the log card ticks the performer only when the log carries it.
    _log_cols: Optional[frozenset] = None
    if "log_bytes" in _ss and (_ss.get("log_kind") not in _TABLE_KINDS
                               or _ss.get("applied_csv_columns") is not None):
        try:
            _log_cols = frozenset(str(c) for c in _load_log_df(
                _ss["log_bytes"], _ss.get("log_kind", ""),
                _ss.get("applied_csv_columns"), _ss.get("log_hash", "")
            ).columns)
        except Exception:
            _log_cols = None
    _perf_key = f"performer_seeded::{_ss.get('log_hash')}"
    if _log_cols is not None and _perf_key not in _ss:
        # Seed once per log, unless a project restore set the choice: a
        # built-in performer the log lacks (org:role on a log with only a
        # resource column) gave a map with no components and an empty
        # Organisation view, so take the other built-in when the log has it.
        _ss[_perf_key] = True
        _alt = _performer_for_log(_ss["cfg_resource_choice"], _log_cols,
                                  _RES_BUILTIN)
        if _alt:
            _ss["cfg_resource_choice"] = _alt
    resource_choice = _ss["cfg_resource_choice"]
    if resource_choice == _RES_OTHER:
        resource_attribute = str(_ss.get("cfg_resource_custom",
                                         _RES_CUSTOM_DEFAULT))
    elif resource_choice == "(none)":
        resource_attribute = ""
    else:
        resource_attribute = resource_choice
    _min_support_disabled = not resource_attribute.strip()
    _ss.setdefault("cfg_min_support", 0.0)
    min_support = float(_ss["cfg_min_support"])

    # ---- Costs (stage 0 of cost analysis, issue #175): the log's own cost
    # columns, summed per event. Their choice is seeded per log from the
    # numeric columns named like a cost; a project keeps the choice.
    cost_columns: Tuple[str, ...] = ()
    _cost_opts: List[str] = []
    _cost_detected: List[str] = []
    _cost_ready = ("log_bytes" in _ss and (
        _ss.get("log_kind") not in _TABLE_KINDS
        or _ss.get("applied_csv_columns") is not None))
    if _cost_ready:
        try:
            _cost_opts, _cost_detected = _cost_column_options(
                _ss["log_bytes"], _ss.get("log_kind", ""),
                _ss.get("applied_csv_columns"), (), _ss.get("log_hash", ""))
        except Exception:
            _cost_opts, _cost_detected = [], []
        _cost_hash_key = f"cost_cols_seeded::{_ss.get('log_hash')}"
        if _cost_hash_key not in _ss:
            # Seed once per log: the detected columns, unless a project
            # restore already set the choice.
            _ss[_cost_hash_key] = True
            if "cfg_cost_cols" not in _ss:
                _ss["cfg_cost_cols"] = list(_cost_detected)
        # A restored or stale choice may name columns this log lacks.
        _ss["cfg_cost_cols"] = [c for c in _ss.get("cfg_cost_cols", []) or []
                                if c in _cost_opts]
        cost_columns = tuple(_ss["cfg_cost_cols"])
    _ss.setdefault("cfg_currency", "")
    _ss.setdefault("cfg_privacy_min_group", _privacy_lib.MIN_GROUP)
    currency = str(_ss["cfg_currency"]).strip()
    # ---- The cost model (stage 1, #175): rates the user enters, in the
    # *Cost model…* window. When it prices the events, every cost consumer
    # reads its column (alone, or after the log's own: "both"); the
    # project still saves the log's own choice (``log_cost_columns``).
    log_cost_columns = cost_columns
    # ---- The clock (#175 stage 2): durations around the clock, or in the
    # business calendar's working time. ``clock_calendar_json`` is the
    # calendar the mining functions take on the working clock ("" = wall).
    clock = _calwin.clock(_ss)
    clock_calendar_json = _calwin.clock_json(_ss)
    if clock_calendar_json:
        # Behind the Privacy step the views see pseudonyms and shifted
        # dates: calendars per role and resource name the pseudonyms, and
        # the holidays move with the dates (translate_calendar).
        _priv = _fw.coerce_privacy(
            dict(_ss.get(_fw.COMMITTED) or {}).get("pseudonymise"))
        if _priv:
            from pm4py_ucm.util.privacy import translate_calendar
            _pmap = _privacy_mapping(
                _ss["log_bytes"], _ss.get("log_kind", ""),
                _ss.get("applied_csv_columns"), _priv, _ss.get("log_hash", ""))
            clock_calendar_json = _json.dumps(translate_calendar(
                _json.loads(clock_calendar_json), _pmap), sort_keys=True)
    cost_model_dict = _active_cost_model()
    if cost_model_dict:
        cost_columns = _cm_effective_columns(log_cost_columns,
                                             cost_model_dict)

    from pm4py_ucm.algo.performance import (
        COST_EDGE_METRICS as _COST_EDGE_METRICS,
        COST_METRICS as _COST_METRICS,
        EDGE_METRICS as _EDGE_METRICS,
        NODE_METRICS as _NODE_METRICS,
    )
    # Pre-select overlay metrics that fit the log: a time metric — service
    # time (median_time) when the log has two timestamps, otherwise the
    # sojourn time, which works on a single one — plus the replay-based
    # traversal count, and for edges a branch's share of its fork plus the
    # same count. The traversal metrics are the defaults because they
    # CONSERVE: an activity's count equals the count on its own edges, and
    # a fork's branches sum to its inflow. The event-count and
    # directly-follows metrics measure different things (executions, and
    # adjacency in the trace), so on a model with concurrency or silent
    # skips they disagree with each other — see docs/metrics.md.
    # Seeded per log (keyed on its hash) so a newly loaded log gets the
    # defaults that suit it, while the user's own picks persist within a log.
    _ov_hash = st.session_state.get("log_hash", "nolog")
    _interval = bool(st.session_state.get("log_bytes") is not None
                     and _log_is_interval(
                         st.session_state["log_bytes"],
                         st.session_state.get("log_kind", ""),
                         st.session_state.get("applied_csv_columns"),
                         _ov_hash))
    _node_key = f"overlay_nodes::{_ov_hash}"
    _edge_key = f"overlay_edges::{_ov_hash}"

    def _default_nodes(interval):
        # Time metric first (so the heat-map emphasises time — red — by
        # default), traversal count second.
        return ["median_time" if interval else "sojourn_median_time",
                "traversal_frequency"]

    # A CSV becomes an interval log when its mapping is applied, which is
    # after these defaults were first seeded (and can change again later).
    # Follow it, but only while the selection is still the untouched default.
    _seeded_key = f"overlay_seeded_interval::{_ov_hash}"
    _seeded = st.session_state.setdefault(_seeded_key, _interval)
    if _seeded != _interval:
        st.session_state[_seeded_key] = _interval
        _napp = f"overlay_nodes_applied::{_ov_hash}"
        if (st.session_state.get(_node_key) == _default_nodes(_seeded)
                and st.session_state.get(_napp, _default_nodes(_seeded))
                == _default_nodes(_seeded)):
            st.session_state[_node_key] = _default_nodes(_interval)
            if _napp in st.session_state:
                st.session_state[_napp] = _default_nodes(_interval)
    if _node_key not in st.session_state:
        st.session_state[_node_key] = _default_nodes(_interval)
    if _edge_key not in st.session_state:
        st.session_state[_edge_key] = [
            "traversal_frequency", "traversal_percentage"]
    # The cost metrics are offered only while the log has cost columns.
    if not cost_columns and st.session_state.get(_node_key):
        st.session_state[_node_key] = [
            m for m in st.session_state[_node_key] if m not in _COST_METRICS]
    if not cost_columns and st.session_state.get(_edge_key):
        st.session_state[_edge_key] = [
            m for m in st.session_state[_edge_key]
            if m not in _COST_EDGE_METRICS]
    # Applied values (what mining + rendering use), set by the Performance
    # overlay… window's Apply (#192). Seeded from the defaults above, or from
    # what a resumed project set, on first use.
    _applied_node_key = f"overlay_nodes_applied::{_ov_hash}"
    _applied_edge_key = f"overlay_edges_applied::{_ov_hash}"
    st.session_state.setdefault(_applied_node_key,
                                list(st.session_state[_node_key])[:2])
    st.session_state.setdefault(_applied_edge_key,
                                list(st.session_state[_edge_key])[:2])
    if not cost_columns:
        st.session_state[_applied_node_key] = [
            m for m in st.session_state[_applied_node_key]
            if m not in _COST_METRICS]
        st.session_state[_applied_edge_key] = [
            m for m in st.session_state[_applied_edge_key]
            if m not in _COST_EDGE_METRICS]
    overlay_nodes = tuple(st.session_state[_applied_node_key])
    overlay_edges = tuple(st.session_state[_applied_edge_key])

    # Replay opt-out. The traversal counts are the only metrics that
    # conserve, but they are also the only ones that need the log
    # replayed on the model — minutes on a large log, and there is no way
    # to interrupt it once a mine starts. So the choice is made before the
    # run (in the window), rather than offered as a cancel button that
    # Streamlit could not honour anyway.
    _replay_key = f"overlay_replay::{_ov_hash}"
    st.session_state.setdefault(_replay_key, True)
    replay_enabled = bool(st.session_state[_replay_key])
    # What the user actually picked, kept apart from what gets rendered: a
    # saved project must record the choice, not the fallback it degraded to,
    # or switching replay back on after a resume would silently come back
    # with event-based counts.
    overlay_nodes_picked, overlay_edges_picked = overlay_nodes, overlay_edges
    if not replay_enabled:
        # Swap each replay count for its event-based counterpart so the
        # overlay still says something, and leave out the replay metrics
        # that have none (branch costs): the opt-out means no replay.
        from pm4py_ucm.algo.performance import without_replay
        overlay_nodes = tuple(without_replay(overlay_nodes))
        overlay_edges = tuple(without_replay(overlay_edges))

    # Heat-map emphasis: colour + thickness on activities/edges by the FIRST
    # applied metric of each layer (①). One-shot: the first time an overlay
    # is active for this log and the heat-map hasn't been touched, default it
    # ON with the per-family-member scale. Later changes stick.
    _hm_key = f"overlay_heatmap::{_ov_hash}"
    if _hm_key not in st.session_state and (overlay_nodes or overlay_edges):
        st.session_state[_hm_key] = True
        st.session_state[f"overlay_heat_scope::{_ov_hash}"] = \
            "Per family member (across its maps)"
    overlay_heatmap = bool(st.session_state.get(_hm_key, False))
    _scope_key = f"overlay_heat_scope::{_ov_hash}"
    if st.session_state.get(_scope_key) not in _HEAT_SCOPES:
        st.session_state[_scope_key] = _HEAT_SCOPES[0]
    _heat_scope = st.session_state[_scope_key]
    overlay_heat_scope = (
        "global" if _heat_scope.startswith("Per family member")
        else "family" if _heat_scope.startswith("Global")
        else "local")
    # Single-model views (Model, and each Compare cell on its own) only
    # distinguish local vs whole-model; a family-wide scale needs the cells, so
    # "family" degenerates to whole-model here and is realised as a true
    # cross-cell span inside the Family / Compare renders below.
    overlay_heatmap_global = overlay_heat_scope in ("global", "family")
    if st.button("Performance overlay…", icon=":material/speed:",
                 width="stretch", key="overlay_btn",
                 disabled="log_bytes" not in st.session_state,
                 help="The metrics printed on the map (① drives the "
                      "heat-map), the heat-map and its scale, and the "
                      "replay.") or st.session_state.pop(
                          "_overlay_requested", False):
        _open_overlay_window(_ov_hash, bool(cost_columns))

    # The notation switch is in the Model view's toolbar (V7, #197): only the
    # diagrams use it, and GRL views will not. It is a sticky main-area
    # widget, so its value is read here, before any view, and survives the
    # views that do not draw it (Family, Compare and Scenarios render in the
    # notation chosen there).
    _sticky("cfg_notation", lambda: "BPMN", options=["UCM", "BPMN"])
    _sticky_save("cfg_notation")
    notation = st.session_state["cfg_notation"]

    # The foot of the rail, with or without a log: what the tool is offered
    # as (the licence's own terms), and where the privacy and accessibility
    # pages are.
    st.markdown(_RAIL_FOOTER_HTML, unsafe_allow_html=True)


# ---- View bar (V7, #187) ----------------------------------------------------
# The views are the app's main navigation, so they sit at the top of the main
# area, always visible (the sidebar collapses on a narrow window). The slot
# is reserved here and filled once a log is loaded, just before the views.
# A pre-release says so above it, on every page, with the way back to the
# stable app.
if _PRERELEASE:
    st.markdown(
        f'<div class="pm-pre-strip"><b>Pre-release</b> pm4py-ucm '
        f'{_html_escape_min(_version)} ({_PRERELEASE}): features and '
        f'saved projects may still change. Stable version: '
        f'<a href="{_STABLE_APP_URL}" target="_blank" '
        f'rel="noopener">pm4py-ucm.streamlit.app</a>.</div>',
        unsafe_allow_html=True)
_viewbar_slot = st.container()
if _RECENT_OK:
    st.session_state[_BRIDGES_INLINE] = True
    try:
        _run_recent_bridge()
    except Exception:  # a bridge hiccup must never break the app
        pass
    finally:
        st.session_state.pop(_BRIDGES_INLINE, None)
# ---- Log source ------------------------------------------------------------
samples = _list_samples()

# What a resumed project could not apply as saved, until another log opens.
for _n in st.session_state.get("project_notes", []):
    st.caption(f":material/info: Project: {_n}")

if _opening_held is not None:
    # The first of the two opening steps (see "Opening a log, in two
    # steps"): give the log back, say what is opening, and end this run.
    st.session_state["log_bytes"] = _opening_held
    st.info(f"Opening **{_opening_name}**…", icon=":material/hourglass_top:")

    @st.fragment(run_every=0.3)
    def _continue_opening():
        # The inline call (this run) arms it; the first timer tick reruns
        # the app, where the fragment is not drawn again.
        if st.session_state.pop("_opening_armed", False):
            st.rerun()
        st.session_state["_opening_armed"] = True

    _continue_opening()
    st.stop()

if "log_bytes" not in st.session_state:
    # The start page (#194 follow-up): samples, what the tool can do, the
    # journey. The rail may be collapsed (a phone), so the way in is here
    # too.
    _start_page()
    st.stop()

log_bytes = st.session_state["log_bytes"]
log_name = st.session_state["log_name"]
log_kind = st.session_state["log_kind"]
file_hash = st.session_state["log_hash"]
# The card names the open log at once; its counts follow once it is mined
# (a table first needs its columns).
_rail_card.markdown(
    f'<div class="pm-log"><div class="pm-log__name">'
    f'{_html_escape_min(log_name)}</div><div class="pm-log__meta">'
    f'{"Set its columns to read it." if log_kind in _TABLE_KINDS else "Reading…"}'
    f'</div><div class="pm-log__chips"><span class="pm-log__chip">'
    f'{_html_escape_min(log_kind.upper())}</span></div></div>',
    unsafe_allow_html=True)
style = notation.lower()

# A settings-only project (saved for an uploaded log) is applied once a log is
# loaded — the bundle/sample case was already handled at the top of the run.
if "pending_project" in st.session_state:
    _pp = st.session_state.pop("pending_project")
    _notes = _apply_project_config(
        _pp.get("config", {}), file_hash, _pp.get("csv_columns"))
    _stash_pending_dashboards(_pp.get("dashboards"), file_hash)
    if isinstance(_pp.get("tutorial"), str):
        st.session_state[_TUT_PENDING] = _pp["tutorial"]
    if _pp.get("expected_sha") and _pp["expected_sha"] != file_hash:
        _notes.insert(0, "the loaded log differs from the one this project "
                      "was saved with — settings were applied anyway.")
    if _pp.get("newer_schema"):
        _notes.insert(0, _NEWER_PROJECT_NOTE)
    st.session_state["project_notes"] = _notes
    st.rerun()

# Dashboards bridge (docs/sessions.md §11): exchange the Dashboards island's
# localStorage with Python. Rendered here in the MAIN area — always mounted,
# unlike the sidebar (which unmounts when collapsed) — so a saved project always
# captures the current dashboards and a resume always writes them back. It keeps
# ``dashboards_snapshot`` in session_state, which the sidebar's Save UI reads;
# the component itself is invisible (zero height).
if _BRIDGE_OK:
    try:
        _run_dashboards_bridge(file_hash)
    except Exception:  # a bridge hiccup must never break the app
        pass

# ---- CSV column mapping ----------------------------------------------------
csv_columns: Optional[Tuple[str, str, str, str, str]] = None
_late = 0       # starts after their completion; set below for a CSV
if log_kind in _TABLE_KINDS:
    # Columns are chosen in the Open… window and changed in *Log columns,
    # performers & costs…* (#188, #191). This panel is the fallback: shown,
    # open, only while a mapping waits for Apply (e.g. a rejected one);
    # otherwise its widgets still run, in a container the CSS hides, since
    # the code below reads them. Widgets are added through the handle.
    if st.session_state.get("applied_csv_columns") is None:
        _src_exp = st.expander(f"{_TABLE_LABELS[log_kind]} columns",
                               expanded=True, icon=":material/table:")
    else:
        _src_exp = st.container(key="csv_panel_hidden")
    _sheet = ""
    if log_kind == "xlsx":
        try:
            _sheets = _excel_sheets(log_bytes, file_hash)
        except Exception as _sheet_exc:
            _src_exp.error(f"Could not open the workbook: {_sheet_exc}")
            st.stop()
        if len(_sheets) > 1:
            # One sheet is read by position and recorded as nothing; with
            # several the chosen name rides the mapping (eighth element).
            if st.session_state.get("csv_sheet") not in _sheets:
                st.session_state["csv_sheet"] = _sheets[0]
            _sheet = _src_exp.selectbox(
                "Worksheet", options=_sheets, key="csv_sheet",
                help="The workbook has several sheets; the event log is "
                     "read from this one.")
    try:
        columns = _table_columns(log_bytes, log_kind, _sheet, file_hash)
    except Exception as _cols_exc:
        _src_exp.error(f"Could not read the columns: {_cols_exc}")
        st.stop()
    if not columns:
        _src_exp.error(
            f"Could not read columns from the uploaded {_TABLE_LABELS[log_kind]}.")
        st.stop()
    _seed_key = f"{file_hash}:{_sheet}"
    if st.session_state.get("csv_seeded_for_hash") != _seed_key:
        _seed_csv_selectors(columns)
        st.session_state["csv_seeded_for_hash"] = _seed_key
        # A mapping applied on another sheet names that sheet's columns.
        if _csv_sheet(st.session_state.get("applied_csv_columns")) != _sheet:
            st.session_state.pop("applied_csv_columns", None)
    cc1, cc2, cc3 = _src_exp.columns(3)
    case_col = cc1.selectbox("Case id column", options=columns, key="csv_case")
    activity_col = cc2.selectbox("Activity column", options=columns, key="csv_activity")
    ts_col = cc3.selectbox("Timestamp column", options=columns, key="csv_timestamp")
    cc4, cc5, cc6 = _src_exp.columns(3)
    role_col = cc4.selectbox(
        "Role column (optional)",
        options=[_NONE_OPT] + columns, key="csv_role",
    )
    resource_col = cc5.selectbox(
        "Resource column (optional)",
        options=[_NONE_OPT] + columns, key="csv_resource",
    )
    # A mapping saved before this selector existed leaves its key unset.
    if st.session_state.get("csv_start") not in [_NONE_OPT] + columns:
        st.session_state["csv_start"] = _NONE_OPT
    start_col = cc6.selectbox(
        "Start timestamp column (optional)",
        options=[_NONE_OPT] + columns, key="csv_start",
        help="When each event started, if the file has it. The Timestamp "
             "column is then read as the completion, and the log becomes "
             "an interval log: service and waiting times are available. "
             "Leave at (none) for a log with one time per event.")
    _dayfirst = _src_exp.checkbox(
        "Day-first dates (dd/mm/yyyy)", key="csv_dayfirst",
        help="Read 03/06/2024 as 3 June rather than 6 March. Only matters "
             "for slash- or dot-separated dates; ISO dates (2024-06-03) "
             "read the same either way.")
    if not _dayfirst and ts_col and _csv_dayfirst_ambiguous(
            log_bytes, log_kind, _sheet, ts_col, file_hash):
        _src_exp.warning(
            f"Dates in `{ts_col}` are ambiguous (e.g. 03/06/2024) and are "
            "being read **month-first**. If this log was written day-first, "
            "tick *Day-first dates* — otherwise the order of events inside "
            "a case may be wrong.", icon=":material/event:")
    # Day-first and the start timestamp ride an optional tail, so a 5-tuple
    # saved by an older project still reads as unchanged.
    candidate_csv_columns = _csv_mapping_tuple(
        case_col, activity_col, ts_col,
        "" if role_col == _NONE_OPT else role_col,
        "" if resource_col == _NONE_OPT else resource_col,
        _dayfirst,
        "" if start_col == _NONE_OPT else start_col,
        _sheet,
    )
    # Auto-detection runs once per file hash, so a hand-picked (or mistaken)
    # choice sticks for that file and re-loading it will not undo it. Offered
    # before the branch below, which stops the script while a mapping is
    # still unapplied — the state a bad selection leaves you in.
    if _src_exp.button("↺ Reset to auto-detected columns",
                       key="reset_csv_map",
                       help="Re-run column auto-detection for this file and "
                            "discard the current selection."):
        st.session_state.pop("csv_seeded_for_hash", None)
        st.session_state.pop("applied_csv_columns", None)
        st.rerun()

    applied_csv_columns = st.session_state.get("applied_csv_columns")
    if applied_csv_columns is None:
        # A mapping that was applied and then rejected (see below) is
        # explained here, beside the selectors that need changing.
        _bad = st.session_state.get("csv_mapping_error")
        if _bad and _bad[0] == file_hash:
            _src_exp.error(f"That column mapping cannot be mined: {_bad[1]}")
        _src_exp.info("Review the column mapping above, then click "
                      "**Apply column mapping** to start mining.")
        if _src_exp.button("Apply column mapping", type="primary",
                           key="apply_csv_initial"):
            st.session_state["applied_csv_columns"] = candidate_csv_columns
            st.rerun()
        st.stop()
    elif applied_csv_columns != candidate_csv_columns:
        _src_exp.warning("Column mapping has unapplied changes.")
        if _src_exp.button("Apply column mapping", type="primary",
                           key="apply_csv_update"):
            st.session_state["applied_csv_columns"] = candidate_csv_columns
            st.rerun()
    csv_columns = st.session_state["applied_csv_columns"]
    # Reject a mapping that cannot be mined *here*, before any of the
    # pre-mining screens (cost screen, replay estimate) hit it unguarded.
    # Un-apply it and rerun so the panel reopens with the reason shown.
    _problem = _csv_mapping_problem(log_bytes, log_kind, csv_columns,
                                    file_hash)
    if _problem:
        st.session_state["csv_mapping_error"] = (file_hash, _problem)
        st.session_state.pop("applied_csv_columns", None)
        st.rerun()
    st.session_state.pop("csv_mapping_error", None)
    _late, _checked = _csv_late_starts(log_bytes, log_kind, csv_columns,
                                       file_hash)
    if _late:
        _src_exp.warning(
            f"In {_late:,} of the first {_checked:,} rows the start "
            f"(`{_csv_start_col(csv_columns)}`) is after the completion "
            f"(`{csv_columns[2]}`). Those events are kept; their service "
            "time counts from the completion, as for a missing start.",
            icon=":material/schedule:")

effective_min_support = 0.0 if _min_support_disabled else min_support

# The Log columns, performers & costs… window, when the rail asked for it.
if st.session_state.pop("_cols_requested", False):
    try:
        _cands = _performer_candidates(log_bytes, log_kind, csv_columns,
                                       file_hash)
    except Exception:
        _cands = []
    _open_columns_window(_cands)
# The Cost model… window (#175 stage 1), when the rail, the columns window
# or the Organisation view asked for it.
elif st.session_state.pop("_cm_requested", False):
    _open_cost_model_window()
elif st.session_state.pop("_cal_requested", False):
    _open_calendar_window()
decomposition_spec = st.session_state["applied_decomp"]

# ---- Log filters (applied before mining the model + scenarios) -------------
# Edited in the Filter the log… window (V7, #190; see _filter_window).
# Rendered here, after the CSV mapping is resolved, so the choices can be read
# from the (unfiltered) log. The result — a hashable ``filter_spec`` — feeds
# _mine and _synthesize through _log_and_tree, so changing a filter re-mines
# and the Model and Scenarios views share the same filtered log. Sub-widgets
# are keyed per log so a new log starts unfiltered rather than carrying stale
# activity/variant selections whose options no longer exist.
filter_spec: Tuple = ()
# (n_activities, n_cases, n_events) of the FULL log, for the Model view's
# now/total metrics — only computed when filtering is on (the log is parsed
# for the filter options anyway); None means "no filter, so now == total".
_filter_totals = None


# Activity-rename editor, shown in a modal so it does not crowd the rail and
# so edits only re-mine on "Apply" (re-mining on every keystroke is too slow).
# The committed map lives in ``st.session_state["rename_map_applied"]``.
@st.dialog("Rename activities", width="large")
def _rename_dialog(orig_acts, applied_map, seed_suffix):
    import json
    act_set = set(orig_acts)
    st.caption(
        "Relabel activities **before mining**. Applies to every view (Model, "
        "Scenarios, Family, Compare, Dashboards) and every export, including "
        "the exported log. Two activities given the same new name merge into "
        "one. Blank = unchanged. Edit the table, then click **Apply**.")
    up = st.file_uploader(
        "Load a mapping (optional)", type=["csv", "json"],
        key="rename_dialog_upload",
        help="CSV rows of `original,new` (a header row is skipped) or a JSON "
             "`{\"original\": \"new\"}` object. Only names that match an "
             "activity in the log are used. Seeds the table below.")
    seed = dict(applied_map)
    if up is not None:
        try:
            parsed = _parse_rename_upload(up)
        except Exception as exc:
            parsed = None
            st.error(
                "Could not read that mapping file. Expected a **JSON object** "
                "like `{\"Old activity\": \"New name\"}`, or a **CSV** with "
                f"rows `original,new`. Details: {exc}")
        if parsed is not None:
            matched = {k: v for k, v in parsed.items() if k in act_set}
            unmatched = sorted(k for k in parsed if k not in act_set)
            seed.update(matched)
            if unmatched:
                st.warning(
                    f"{len(unmatched)} name(s) in the file don't match any "
                    "activity in the log and were ignored — activity names "
                    "are **case-sensitive** and must match exactly. Ignored: "
                    + ", ".join(f"`{u}`" for u in unmatched[:15])
                    + (" …" if len(unmatched) > 15 else ""))
            elif not matched:
                st.info("The file contained no usable renames.")
    up_id = f"{up.name}:{up.size}" if up is not None else "none"
    seed_df = pd.DataFrame({
        "activity": list(orig_acts),
        "new name": [seed.get(a, "") for a in orig_acts]})
    # The editor lives in a form so that clicking Apply captures an in-progress
    # cell edit too — a plain button can miss a not-yet-committed edit, because
    # a data_editor only submits a cell when it loses focus. The form re-keys
    # on the upload id so a new upload re-seeds it.
    with st.form(f"rename_form::{seed_suffix}::{up_id}", border=False):
        edited = st.data_editor(
            seed_df, hide_index=True, width="stretch",
            disabled=["activity"],
            column_config={
                "new name": st.column_config.TextColumn(
                    "new name", default="")},
            key=f"rename_dialog_editor::{seed_suffix}::{up_id}")
        submitted = st.form_submit_button(
            "Apply", type="primary", width="stretch")
    # Build the map from the editor state, treating a cleared cell
    # (None / NaN / blank) as "no rename" so deleting a new name un-renames
    # that activity.
    new_map: Dict[str, str] = {}
    for _a, _n in zip(edited["activity"], edited["new name"]):
        if _n is None or (isinstance(_n, float) and pd.isna(_n)):
            _n = ""
        else:
            _n = str(_n).strip()
        if _n and _n != str(_a):
            new_map[str(_a)] = _n
    if submitted:
        st.session_state["rename_map_applied"] = new_map
        st.rerun()
    st.caption(
        f"**{len(new_map)}** activit{'y' if len(new_map) == 1 else 'ies'} "
        "currently mapped.")
    st.download_button(
        "⬇ Export mapping (JSON)",
        data=json.dumps(new_map, indent=2, ensure_ascii=False),
        file_name="activity_rename.json", mime="application/json",
        disabled=not new_map, width="stretch",
        help="The current map, in the same JSON format the loader accepts.")
    if st.button("Cancel", width="stretch"):
        st.rerun()
    _guide_inline("rename", here="rename")


# ---- Filter the log… (V7, #190) --------------------------------------------
# A window over a DRAFT of the filters: a live summary of what the draft
# keeps, one tab per kind of filter in the order they apply, and nothing
# mined until "Apply & re-mine". The draft is a plain session dict
# (``_fw.DRAFT``); each widget is seeded from it before it is drawn and
# writes back through its on_change, because Streamlit drops the state of a
# widget it does not draw, and only the open tab's widgets are drawn.

def _fw_draft() -> Dict[str, Any]:
    return st.session_state.setdefault(
        _fw.DRAFT, {"filters": {}, "activity_cap": None, "variant_cap": None})


def _fw_set(key: str, value) -> None:
    """Set (or, for ``None``, clear) one draft filter."""
    flt = _fw_draft()["filters"]
    if value is None:
        flt.pop(key, None)
    else:
        flt[key] = value


def _fw_seed(widget_key: str, value) -> None:
    """Seed a window widget from the draft unless it is already drawn."""
    if widget_key not in st.session_state:
        st.session_state[widget_key] = value


#: The Privacy tab's "Smallest group" field (#264): the draft of the
#: project setting ``cfg_privacy_min_group``.
_FW_MIN_GROUP = _win.draft_key("filter", "cfg_privacy_min_group")

#: Every widget key the window uses, so Reset / Cancel / reopening can drop
#: them and the next draw re-seeds from the draft.
_FW_WIDGETS = ("fw_arank", "fw_excl", "fw_search", "fw_show", "fw_attr",
               "fw_from", "fw_to", "fw_cyc", "fw_vrank", "fw_vpct",
               "fw_starts", "fw_ends", "fw_len", "fw_req", "fw_reqmode",
               "fw_forbid", "fw_rep_on", "fw_rep_keep", "fw_rep_within",
               "fw_rep_acts", "fw_priv_on", "fw_priv_cases", "fw_priv_res",
               "fw_priv_roles", "fw_priv_time", "fw_priv_attrs",
               "fw_priv_jitter", _FW_MIN_GROUP)


def _fw_drop_widgets() -> None:
    for _k in _FW_WIDGETS:
        st.session_state.pop(_k, None)
    for _k in [k for k in st.session_state if str(k).startswith("fw_tbl::")]:
        st.session_state.pop(_k, None)


def _filter_open() -> None:
    """Seed the draft from the committed filters (the rail button)."""
    ss = st.session_state
    ss[_fw.DRAFT] = {
        "filters": dict(ss.get(_fw.COMMITTED) or {}),
        "activity_cap": ss.get("_activity_cap"),
        "variant_cap": ss.get("_variant_cap"),
        "min_group": _min_group(),
    }
    ss.setdefault(_fw.TAB, _fw.TAB_IDS[0])
    _fw_drop_widgets()


def _min_group() -> int:
    """The export check's smallest group (#264): a setting of the project,
    edited in the Privacy tab, not a filter (changing it re-mines
    nothing)."""
    try:
        return max(1, int(st.session_state.get(
            "cfg_privacy_min_group") or _privacy_lib.MIN_GROUP))
    except (TypeError, ValueError):
        return _privacy_lib.MIN_GROUP


def _filter_reset() -> None:
    st.session_state[_fw.DRAFT] = {
        "filters": {}, "activity_cap": None, "variant_cap": None,
        "min_group": _fw_draft().get("min_group") or _min_group()}
    _fw_drop_widgets()


def _filter_apply() -> None:
    ss = st.session_state
    d = _fw_draft()
    ss[_fw.COMMITTED] = _fw.coerce(d["filters"])
    ss["cfg_privacy_min_group"] = max(
        1, int(d.get("min_group") or _min_group()))
    for _key, _val in (("_activity_cap", d["activity_cap"]),
                       ("_variant_cap", d["variant_cap"])):
        if _val:
            ss[_key] = _val
        else:
            ss.pop(_key, None)
    ss.pop(_fw.DRAFT, None)
    _fw_drop_widgets()


def _filter_cancel() -> None:
    st.session_state.pop(_fw.DRAFT, None)
    _fw_drop_widgets()


def _fw_summary(counts, totals) -> None:
    """The live summary: cases kept with a bar, then events, activities,
    variants as "kept of all"."""
    c, e, a, v = counts
    tc, te, ta, tv = totals
    pct = (100.0 * c / tc) if tc else 0.0
    st.html(
        '<div class="pm-fw-sum">'
        '<div class="pm-fw-sum__cases">'
        f'<div class="pm-fw-bar"><div style="width:{pct:.1f}%"></div></div>'
        f'<span><b>{c:,} of {tc:,} cases</b> kept ({pct:.0f}%)</span></div>'
        f'<span><b>{e:,} of {te:,}</b> events</span>'
        f'<span><b>{a:,} of {ta:,}</b> activities</span>'
        + (f'<span><b>{v:,} of {tv:,}</b> variants</span>' if v <= tv else
           # Trimming to a window cuts cases short, which makes new
           # sequences: more variants than the whole log, not "246 of 164".
           f'<span><b>{v:,}</b> variants (whole log: {tv:,})</span>')
        + '</div>'
        '<style>'
        '.pm-fw-sum{display:flex;flex-wrap:wrap;gap:6px 22px;align-items:end;'
        'border:1px solid var(--pm-border);border-radius:10px;'
        'padding:10px 14px;font-size:14px;color:var(--pm-ink)}'
        '.pm-fw-sum__cases{flex:1 1 260px;min-width:220px}'
        '.pm-fw-bar{height:10px;border-radius:5px;background:var(--pm-hover);'
        'overflow:hidden;margin-bottom:4px}'
        '.pm-fw-bar>div{height:100%;background:#e0473c;border-radius:5px}'
        '</style>')


def _fw_table_edited(tbl_key: str, rows) -> None:
    """A tick or untick in the activities table (a callback, so the summary
    above is recomputed with it on the same run)."""
    ed = st.session_state.get(tbl_key) or {}
    excl = set(_fw_draft()["filters"].get("exclude_activities") or ())
    for i, chg in (ed.get("edited_rows") or {}).items():
        if "keep" not in chg or int(i) >= len(rows):
            continue
        (excl.discard if chg["keep"] else excl.add)(rows[int(i)])
    _fw_set("exclude_activities", tuple(sorted(excl)) or None)
    st.session_state.pop("fw_excl", None)


def _fw_exclude_hits(names, keep_only: bool) -> None:
    """*Exclude matches* / *Keep only matches* (callbacks)."""
    hits = set(_fw.matches(names, st.session_state.get("fw_search", "")))
    excl = set(_fw_draft()["filters"].get("exclude_activities") or ())
    excl = (set(names) - hits) if keep_only else (excl | hits)
    _fw_set("exclude_activities", tuple(sorted(excl)) or None)
    st.session_state.pop("fw_excl", None)


def _fw_activities_tab(ctx, dspec) -> None:
    d = _fw_draft()
    flt = d["filters"]
    pop_spec = _fw.before(dspec, _fw.stage("activities"))
    acts = _activity_counts(ctx["log_bytes"], ctx["log_kind"],
                            ctx["csv_columns"], pop_spec, ctx["file_hash"])
    n = len(acts)
    if not n:
        st.info("No activities to filter.")
        return
    names = [a for a, _ in acts]
    if d["activity_cap"]:
        _cap = d["activity_cap"]
        cc1, cc2 = st.columns([3, 1], vertical_alignment="center")
        cc1.caption(f"One-click reduction: the {len(_cap):,} most frequent "
                    "activities as they stood when it was applied.")
        cc2.button("Remove", key="fw_acap_rm", icon=":material/close:",
                   width="stretch",
                   on_click=lambda: _fw_draft().update(activity_cap=None))

    left, right = st.columns([1.15, 1], gap="medium")
    with left:
        cum = _fw.cumulative_share(x for _, x in acts)
        _fw_seed("fw_arank", tuple(flt.get("activity_ranks") or (1, n)))
        lo, hi = st.session_state["fw_arank"]
        lo, hi = max(1, min(lo, n)), max(1, min(hi, n))
        share = cum[hi - 1] - (cum[lo - 2] if lo > 1 else 0.0)
        st.markdown(f"**Keep the most frequent activities:** ranks "
                    f"{lo}–{hi} = **{share:.1f}%** of events")
        _curve = pd.DataFrame({"rank": range(1, n + 1), "share": cum})
        _curve["kept"] = _curve["rank"].between(lo, hi)
        import altair as alt
        _base = alt.Chart(_curve).encode(
            x=alt.X("rank:Q", title="activity rank (1 = most frequent)",
                    scale=alt.Scale(domain=[1, max(n, 2)], nice=False)),
            y=alt.Y("share:Q", title="% of events",
                    scale=alt.Scale(domain=[0, 100])))
        _chart = (
            _base.transform_filter("datum.kept").mark_area(
                color="#e0473c", opacity=0.15)
            + _base.mark_line(color="#e0473c")
            + alt.Chart(pd.DataFrame({"r": [hi]})).mark_rule(
                color="#e0473c", strokeDash=[4, 3]).encode(x="r:Q"))
        st.altair_chart(_chart.properties(height=150), width="stretch")
        if n > 1:
            def _on_arank():
                _fw_set("activity_ranks",
                        _fw.clamp_range(st.session_state["fw_arank"], n))
            st.slider("Activities by frequency rank", 1, n, key="fw_arank",
                      on_change=_on_arank, label_visibility="collapsed",
                      help="Rank 1 = most frequent. Drag the ends to keep the "
                           "most frequent, the least frequent, or a middle "
                           "band.")
    with right:
        _fw_seed("fw_search", "")
        q = st.text_input("Find activities", key="fw_search",
                          placeholder="part of a name", icon=":material/search:")
        hits = _fw.matches(names, q)
        if q.strip():
            st.caption(f"{len(hits):,} match{'es' if len(hits) != 1 else ''}")
        b1, b2 = st.columns(2)
        b1.button("Exclude matches", key="fw_ex_m", width="stretch",
                  disabled=not hits, on_click=_fw_exclude_hits,
                  args=(names, False))
        b2.button("Keep only matches", key="fw_keep_m", width="stretch",
                  disabled=not hits, on_click=_fw_exclude_hits,
                  args=(names, True))

        def _on_excl():
            _fw_set("exclude_activities",
                    tuple(sorted(st.session_state["fw_excl"])) or None)
        _fw_seed("fw_excl", [a for a in names
                             if a in set(flt.get("exclude_activities") or ())])
        st.multiselect("Excluded by hand", options=names, key="fw_excl",
                       on_change=_on_excl, placeholder="none",
                       help="Dropped from every trace, whatever their rank. "
                            "Remove a chip to bring one back.")

    # The table: never every row at once — it scrolls in a fixed height and
    # the chips and the search narrow it.
    spec_now = dict(_fw.build_spec(None, d["activity_cap"], None, flt))
    rows = []
    for r, (a, x) in enumerate(acts, start=1):
        why = _fw.why_out(r, a, spec_now)
        rows.append({"keep": not why, "#": r, "activity": a, "events": x,
                     "why out": why})
    _fw_seed("fw_show", "All")
    show = st.segmented_control("Show", ["All", "Kept", "Out"], key="fw_show",
                                label_visibility="collapsed")
    if show == "Kept":
        rows = [r for r in rows if r["keep"]]
    elif show == "Out":
        rows = [r for r in rows if not r["keep"]]
    if q.strip():
        rows = [r for r in rows if r["activity"] in set(hits)]
    n_kept = sum(1 for r in rows if r["keep"])
    st.caption(f"Showing {len(rows):,} of {n:,} · {n_kept:,} kept · sorted by "
               "frequency. Untick a row to exclude it; tick an excluded one "
               "to bring it back (rows out by rank follow the slider).")
    _tbl_key = "fw_tbl::" + _arg_fingerprint(
        tuple(r["activity"] for r in rows), tuple(r["keep"] for r in rows))
    if rows:
        st.data_editor(
            pd.DataFrame(rows), key=_tbl_key, hide_index=True,
            width="stretch", height=min(36 * (len(rows) + 1) + 3, 320),
            disabled=["#", "activity", "events", "why out"],
            on_change=_fw_table_edited,
            args=(_tbl_key, [r["activity"] for r in rows]),
            column_config={
                "keep": st.column_config.CheckboxColumn("", width=40),
                "#": st.column_config.NumberColumn(width=50),
                "events": st.column_config.ProgressColumn(
                    "events", format="%d", min_value=0,
                    max_value=max(x for _, x in acts)),
            },
        )


#: Where the ƒ language is documented in full.
_FORMULA_DOC_URL = ("https://github.com/ProcessMining-uOttawa/pm4py-ucm/"
                    "blob/main/web/README.md#the-ƒ-custom-formula-language")


def _fw_formula_reference() -> None:
    """The ƒ language at a glance (``formula.REFERENCE``), with a link to
    its full description. Shared by the filter window and the dashboards
    view, so the two never describe different languages."""
    from pm4py_ucm.algo.dashboards.formula import REFERENCE
    for title, rows in REFERENCE:
        st.markdown(f"**{title}**")
        st.markdown("\n".join(
            ["| Write | To get |", "|---|---|"]
            + [f"| `{syn}` | {what} |" for syn, what in rows]))
    st.caption("Names are case-sensitive and quoted. Activities and "
               "attributes must exist in the log; the filter says so when "
               f"they do not. [Full description]({_FORMULA_DOC_URL}).")


def _fw_check_formula(text: str, attrs, activities, starts=None, ends=None):
    """``(ok, problems)`` for an ƒ filter: a parse error, or anything that
    would make it select nothing (see ``predicate_problems``). A filter that
    is not ok is never applied: it would empty the log."""
    from pm4py_ucm.algo.dashboards import parse_formula, predicate_problems
    from pm4py_ucm.algo.dashboards.formula import FormulaError
    try:
        ast = parse_formula(text)
    except FormulaError as exc:
        return False, [f"Does not read as a formula: {exc}"]
    probs = predicate_problems(ast, activities=activities, attributes=attrs,
                               starts=starts, ends=ends)
    return not probs, probs


def _fw_set_formula(text: str, attrs, activities, starts=None,
                    ends=None) -> None:
    """Validate first, then set the draft — in a callback, so the summary at
    the top of the window counts the result on the same run."""
    text = (text or "").strip()
    d = _fw_draft()
    if not text:
        d.pop("attr_problems", None)
        _fw_set("attr_expr", None)
        return
    ok, probs = _fw_check_formula(text, attrs, activities, starts, ends)
    if ok:
        d.pop("attr_problems", None)
        _fw_set("attr_expr", text)
    else:
        d["attr_problems"] = (text, probs)
        _fw_set("attr_expr", None)


def _fw_cases_tab(ctx, dspec) -> None:
    flt = _fw_draft()["filters"]
    pop = _fw.before(dspec, _fw.stage("cases"))
    # Arguments spelled out: tools/cache_audit.py cannot see through *args.
    info = _case_attribute_info(ctx["log_bytes"], ctx["log_kind"],
                                ctx["csv_columns"], pop, ctx["file_hash"])
    attrs = _fw.attribute_map(info)
    acts = [a for a, _ in _activity_counts(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"], pop,
        ctx["file_hash"])]
    q = _duration_percentiles(ctx["log_bytes"], ctx["log_kind"],
                              ctx["csv_columns"], pop, ctx["file_hash"])
    starts, ends = _endpoint_counts(ctx["log_bytes"], ctx["log_kind"],
                                    ctx["csv_columns"], pop, ctx["file_hash"])
    examples = _fw.example_formulas(info, acts,
                                    (q[50] / 86400.0) if q else None,
                                    starts=starts, ends=ends)

    s_acts = [x for x, _ in starts]
    e_acts = [x for x, _ in ends]

    def _on_attr():
        _fw_set_formula(st.session_state.get("fw_attr", ""), attrs, acts,
                        s_acts, e_acts)

    def _use(text):
        st.session_state["fw_attr"] = text
        _fw_set_formula(text, attrs, acts, s_acts, e_acts)

    # A formula restored from a project or kept from an earlier draft is
    # checked against this log too: one naming a missing attribute would
    # keep no case.
    if flt.get("attr_expr") and "fw_attr" not in st.session_state:
        ok, _p = _fw_check_formula(flt["attr_expr"], attrs, acts, s_acts,
                                   e_acts)
        if not ok:
            _fw_set_formula(flt["attr_expr"], attrs, acts, s_acts, e_acts)
            st.rerun(scope="fragment")
    _fw_seed("fw_attr", flt.get("attr_expr")
             or (_fw_draft().get("attr_problems") or ("",))[0])
    h1, h3, h2 = st.columns([2.4, 1.1, 1.1], vertical_alignment="bottom")
    h1.markdown("**Keep the cases where (ƒ)**")
    with h3.popover("ƒ reference", icon=":material/menu_book:",
                    width="stretch",
                    help="Every function and operator of the ƒ language, "
                         "with examples."):
        _fw_formula_reference()
    with h2.popover("Attributes", icon=":material/list:", width="stretch",
                    help="The case attributes of this log, their kind and "
                         "their values or range; the activities cases "
                         "start and end with."):
        if info:
            st.dataframe(pd.DataFrame(_fw.attribute_table(info)),
                         hide_index=True, width="stretch",
                         column_config={"values / range": st.column_config.
                                        TextColumn(width="large")})
            st.caption('Categorical: attr("Name") == "value" (or !=). '
                       'Numeric: attr("Name") > 500, <, >=, <=. Counted on '
                       "the whole log: this tab comes first.")
        else:
            st.caption("This log has no case attributes: use duration(), "
                       'contains("Activity"), count("Activity"), '
                       'starts_with / ends_with("Activity", …) or '
                       "time_between(a, b).")
        if starts or ends:
            st.markdown("**Start and end activities** (cases)")
            _n = max(len(starts), len(ends))
            st.dataframe(pd.DataFrame({
                "cases start with": [f"{a} ({n:,})" for a, n in starts]
                + [""] * (_n - len(starts)),
                "cases end with": [f"{a} ({n:,})" for a, n in ends]
                + [""] * (_n - len(ends))}),
                hide_index=True, width="stretch")
            st.caption('starts_with("A", "B") is true when a case starts '
                       "with any of them (at its earliest start); ends_with "
                       "likewise at its latest completion. A tie counts "
                       "every activity at that instant.")
    st.text_area(
        "Keep the cases where (ƒ)", key="fw_attr", on_change=_on_attr,
        height=90, label_visibility="collapsed",
        placeholder=(examples[0][1] if examples else 'duration() > 5'),
        help="Keep the cases whose ƒ expression is true — the grammar of a "
             "custom dashboard metric. Categorical attribute: "
             'attr("Name") == "Value" (or !=). Numeric: attr("Name") > 500. '
             'Combine with and / or / not; functions duration() (days), '
             'count("Act"), contains("Act"), starts_with("A", "B", …), '
             'ends_with("Y", "Z", …), time_between(a, b). Evaluated on the '
             "case as recorded, before the Activities tab drops anything. "
             "Press Ctrl+Enter or click outside to check it. Empty keeps "
             "every case.")
    bad = _fw_draft().get("attr_problems")
    if bad and bad[0] == (st.session_state.get("fw_attr") or "").strip():
        st.error("Not applied — fix this first:\n\n"
                 + "\n".join(f"* {p}" for p in bad[1]),
                 icon=":material/error:")
    elif flt.get("attr_expr"):
        st.caption(":material/check: Applied in the draft (see the counts "
                   "above).")
    if examples:
        st.caption("Examples from this log — click one to use it:")
        with st.container(horizontal=True, gap="small"):
            for i, (what, text) in enumerate(examples):
                st.button(f"`{text}`", key=f"fw_ex_{i}",
                          help=f"Keeps {what}.",
                          on_click=_use, args=(text,), type="tertiary")


def _fw_kept(ctx, pop, extra) -> str:
    """The words "keeps N of M cases" for one cleaning filter on its own
    (``extra`` added to the tab's population ``pop``)."""
    base = dict(pop)
    total = _filter_counts(ctx["log_bytes"], ctx["log_kind"],
                           ctx["csv_columns"], tuple(sorted(base.items())),
                           ctx["file_hash"])[0]
    base.update(extra)
    kept = _filter_counts(ctx["log_bytes"], ctx["log_kind"],
                          ctx["csv_columns"], tuple(sorted(base.items())),
                          ctx["file_hash"])[0]
    pct = 100.0 * kept / total if total else 0.0
    return f"keeps **{kept:,} of {total:,} cases** ({pct:.0f}%)"


# ---- Privacy (#186) ----------------------------------------------------------

#: The Privacy tab's switches → their widget keys.
_FW_PRIV_KEYS = {"cases": "fw_priv_cases", "resources": "fw_priv_res",
                 "roles": "fw_priv_roles", "time_shift": "fw_priv_time"}
_PRIV_LABEL = {"keep": "keep", "drop": "drop", "pseudonymise": "pseudonymise",
               "bin": "bin (numbers)"}


def _privacy_in_use() -> set:
    """Columns other settings rely on (split, family, a custom performer
    attribute): they may be pseudonymised but not dropped or binned."""
    ss = st.session_state
    used = set()
    if ss.get("cfg_split_attr") not in (None, _NONE_OPT):
        used.add(str(ss["cfg_split_attr"]))
    used.update(str(a) for a in ss.get("cfg_family_attrs") or ())
    if ss.get("cfg_resource_choice") == _RES_OTHER:
        used.update(a.strip() for a in str(
            ss.get("cfg_resource_custom", "")).split(",") if a.strip())
    return used


def _privacy_switch(log, old, new, filters: Dict[str, Any]) -> Dict[str, Any]:
    """``filters`` restated for a change of the privacy step from ``old`` to
    ``new`` (``log`` = (bytes, kind, csv_columns, file_hash))."""
    if old == new:
        return dict(filters)
    old_map = _privacy_mapping(log[0], log[1], log[2], old or (), log[3])
    new_map = _privacy_mapping(log[0], log[1], log[2], new or (), log[3])
    out = _fw.carry_filters(filters, old_map, new_map)
    if new:
        out["pseudonymise"] = new
    else:
        out.pop("pseudonymise", None)
    return out


def _fw_priv_set(ctx, new) -> None:
    """Put a new privacy setting in the draft, carrying the ƒ condition and
    the time window across, and let their widgets re-seed."""
    d = _fw_draft()
    flt = d["filters"]
    log = (ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"],
           ctx["file_hash"])
    carried = _privacy_switch(log, flt.get("pseudonymise"), new, flt)
    if carried.get("attr_expr") != flt.get("attr_expr") or any(
            carried.get(k) != flt.get(k) for k in ("time_from", "time_to")):
        d["priv_carried"] = True
    flt.clear()
    flt.update(carried)
    d.pop("attr_problems", None)
    for k in ("fw_attr", "fw_from", "fw_to"):
        st.session_state.pop(k, None)


def _fw_priv_changed(ctx) -> None:
    """Any Privacy control changed: rebuild the setting from the widgets."""
    ss = st.session_state
    if not ss.get("fw_priv_on"):
        _fw_priv_set(ctx, None)
        return
    defaults = dict(_fw.PRIVACY_DEFAULTS)
    cur = dict(_fw_draft()["filters"].get("pseudonymise") or defaults)
    new = {k: bool(ss.get(w, defaults[k])) for k, w in _FW_PRIV_KEYS.items()}
    new["attributes"] = dict(cur.get("attributes") or ())
    # Each case moved by its own random weeks: a seed drawn once, when it
    # is turned on, and kept, so the same settings give the same shifts.
    new["case_jitter"] = int(ss.get("fw_priv_jitter") or 0)
    new["seed"] = int(cur.get("seed") or 0) or (secrets.randbelow(2 ** 31 - 1)
                                               + 1)
    # A table edit: the rows it was drawn with are in the draft.
    names = _fw_draft().get("priv_rows") or ()
    numeric = set(_fw_draft().get("priv_numeric") or ())
    used = _privacy_in_use()
    notes = []
    for i, change in ((ss.get("fw_priv_attrs") or {}).get(
            "edited_rows") or {}).items():
        i = int(i)
        if "Action" not in change or i >= len(names):
            continue
        col, how = names[i], change["Action"]
        how = next((k for k, v in _PRIV_LABEL.items() if v == how), how)
        if how == "bin" and col not in numeric:
            how = "pseudonymise"
            notes.append(f"`{col}` is not numeric: pseudonymised instead "
                         "of binned.")
        if how in ("drop", "bin") and col in used:
            how = "pseudonymise"
            notes.append(f"`{col}` is used by a split, the family or the "
                         "performers: pseudonymised instead.")
        new["attributes"][col] = how
    _fw_draft()["priv_notes"] = notes
    _fw_priv_set(ctx, _fw.coerce_privacy(new))


def _fw_min_group_changed() -> None:
    _fw_draft()["min_group"] = max(
        1, int(st.session_state.get(_FW_MIN_GROUP) or 1))


def _fw_privacy_tab(ctx, dspec) -> None:
    """Pseudonymise case IDs, people and chosen attributes (#186), first,
    on the whole log."""
    ss = st.session_state
    d = _fw_draft()
    cur = d["filters"].get("pseudonymise")
    rows, have = _privacy_columns(ctx["log_bytes"], ctx["log_kind"],
                                  ctx["csv_columns"], ctx["file_hash"])
    st.markdown("**Pseudonymise** — numbered names instead of case IDs, "
                "people and chosen attributes")
    st.caption("Applied first, on the whole log: every view, export and "
               "bundle then shows only pseudonyms. *Case 1* is the first "
               "case to start, *Resource 1* the busiest. Pseudonymisation is "
               "**not anonymisation**: a rare path, a small group or an exact "
               "duration can still point to a person.")
    _fw_seed("fw_priv_on", bool(cur))
    _fw_seed(_FW_MIN_GROUP, int(d.get("min_group") or _min_group()))
    c_on, c_k = st.columns([1.6, 1], vertical_alignment="bottom")
    c_on.toggle("Pseudonymise this log", key="fw_priv_on",
                on_change=_fw_priv_changed, args=(ctx,))
    c_k.number_input(
        "Smallest group (export check)", min_value=1, max_value=1000,
        step=1, key=_FW_MIN_GROUP, on_change=_fw_min_group_changed,
        help="When you save a bundle or export the log, **Save…** lists "
             "what the file contains and flags attribute values and "
             "variants shared by fewer cases than this. It changes what is "
             "flagged, never the log. Saved in the project.")
    if not ss.get("fw_priv_on"):
        return
    opts = dict(cur or _fw.PRIVACY_DEFAULTS)
    # Seeded in the run that draws them (see _fw_repeats_section).
    for k, w in _FW_PRIV_KEYS.items():
        _fw_seed(w, bool(opts.get(k)))
    c1, c2 = st.columns(2)
    c1.checkbox(f"Case IDs → *Case 1 … Case {have['cases']:,}*",
                key="fw_priv_cases", on_change=_fw_priv_changed, args=(ctx,),
                help="Numbered by when each case starts (after any "
                     "per-case shift).")
    n_res, n_roles = have["resources"], have["roles"]
    c1.checkbox("Resources → *Resource 1 …*"
                + (f" ({n_res:,})" if n_res else " (none in this log)"),
                key="fw_priv_res", on_change=_fw_priv_changed, args=(ctx,),
                disabled=not n_res,
                help="`org:resource`, numbered by events, busiest first. "
                     "A performer attribute of your own: pseudonymise it "
                     "in the table below.")
    c2.checkbox("Roles → *Role 1 …*"
                + (f" ({n_roles:,})" if n_roles else " (none in this log)"),
                key="fw_priv_roles", on_change=_fw_priv_changed, args=(ctx,),
                disabled=not n_roles,
                help="`org:role`. Roles are often fine to share, and "
                     "useful to the reader.")
    c2.checkbox("Shift dates by whole weeks", key="fw_priv_time",
                on_change=_fw_priv_changed, args=(ctx,),
                help="Every timestamp moves so the first event falls in the "
                     "week of 3 January 2000. Durations, orderings and "
                     "weekdays stay exactly the same.")
    _fw_seed("fw_priv_jitter", int(opts.get("case_jitter") or 0))
    c2.number_input(
        "…and each case by a random ± weeks (0 = off)", min_value=0,
        max_value=_fw.MAX_CASE_JITTER, step=1, key="fw_priv_jitter",
        on_change=_fw_priv_changed, args=(ctx,),
        help="Each case moves by its own whole number of weeks between −N "
             "and +N, every event of the case by the same amount: its "
             "order, durations and waits stay the same, but knowing one "
             "case's real date no longer reveals the others. Cases are "
             "numbered by their shifted start.")
    if int(ss.get("fw_priv_jitter") or 0):
        c2.caption(":material/warning: Blurs what compares cases over "
                   "calendar time: arrivals and throughput per week, trends, "
                   "workload (cases in progress together), and what the "
                   "time window selects.")

    cost = set(ss.get("cfg_cost_cols") or ())
    shown = sorted((r for r in rows if r[0] not in cost),
                   key=lambda r: r[0].lower())
    if shown:
        acts = dict(opts.get("attributes") or ())
        d["priv_rows"] = [r[0] for r in shown]
        d["priv_numeric"] = [r[0] for r in shown if r[2]]
        table = pd.DataFrame({
            "Attribute": [r[0] for r in shown],
            "Level": [r[1] for r in shown],
            "Values": [r[3] for r in shown],
            "Examples": [r[4] for r in shown],
            "Action": [_PRIV_LABEL[acts.get(r[0], "keep")] for r in shown]})
        st.markdown("**Other attributes**" + (
            " — the cost columns ("
            + ", ".join(f"`{c}`" for c in sorted(cost)) + ") are kept"
            if cost else ""))
        st.data_editor(
            table, key="fw_priv_attrs", hide_index=True, width="stretch",
            disabled=["Attribute", "Level", "Values", "Examples"],
            on_change=_fw_priv_changed, args=(ctx,),
            column_config={"Action": st.column_config.SelectboxColumn(
                "Action", options=list(_PRIV_LABEL.values()),
                required=True, width="small",
                help="keep · drop the column · pseudonymise its values "
                     "(name 1, 2 … by frequency) · bin numbers into five "
                     "ranges")},
            height=min(36 * (len(shown) + 1) + 3, 320))
    for note in d.get("priv_notes") or ():
        st.caption(":material/info: " + note)

    cur = d["filters"].get("pseudonymise")
    if not cur:
        st.caption("Nothing is pseudonymised with these choices.")
        return
    mapping = _privacy_mapping(ctx["log_bytes"], ctx["log_kind"],
                               ctx["csv_columns"], cur, ctx["file_hash"])
    if d.get("priv_carried"):
        st.caption(":material/sync_alt: The ƒ condition and the time window "
                   "are restated in the new values.")
    per = mapping[~mapping["column"].isin(
        ("(time shift)", "(case shift)"))].groupby(
        "column", sort=False).size()
    _names = {"case:concept:name": "case IDs", "org:resource": "resources",
              "org:role": "roles"}
    parts = [f"{n:,} {_names.get(c, f'`{c}` values')}"
             for c, n in per.items()]
    o = dict(cur)
    dropped = sum(1 for _c, a in o.get("attributes") or () if a == "drop")
    binned = sum(1 for _c, a in o.get("attributes") or () if a == "bin")
    if dropped:
        parts.append(f"{dropped} column{'s' if dropped > 1 else ''} dropped")
    if binned:
        parts.append(f"{binned} binned")
    if mapping.attrs.get("weeks"):
        parts.append(f"dates moved {mapping.attrs['weeks']:+,} weeks")
    if mapping.attrs.get("case_jitter"):
        parts.append(f"each case moved within ±{mapping.attrs['case_jitter']}"
                     " weeks")
    _note = _calwin.shift_note(ss.get(_CAL_KEY), mapping.attrs.get("weeks"),
                               mapping.attrs.get("case_jitter"))
    if _note:
        st.caption(":material/event_busy: " + _note)
    if mapping.attrs.get("case_jitter") and (
            d["filters"].get("time_from") or d["filters"].get("time_to")):
        st.caption(":material/date_range: The time window keeps its dates: "
                   "with each case moved by its own amount, it now selects "
                   "cases by their shifted dates.")
    st.caption("Pseudonymised: " + " · ".join(parts) + ".")
    m1, m2 = st.columns([1, 2], vertical_alignment="center")
    m1.download_button(
        "Mapping (.csv)", data=mapping.to_csv(index=False).encode("utf-8"),
        file_name=_safe_download_name(
            Path(ctx["log_name"]).stem + "-pseudonym-mapping", ".csv"),
        mime="text/csv", icon=":material/key:", on_click="ignore",
        key="fw_priv_map", width="stretch")
    m2.caption("Original → pseudonym, to re-identify findings yourself. "
               "Keep it apart: it is never put in a project, a bundle or "
               "an export.")


def _fw_repeats_section(ctx, dspec) -> None:
    """*Repeated events* (#184): collapse runs of one activity in a case to
    their first or last event, or merge them — applied right after the
    rename, before every other filter."""
    flt = _fw_draft()["filters"]
    pop = _fw.before(dspec, _fw.REPEATS_STAGE)
    cur = flt.get("collapse_repeats")
    st.markdown("**Repeated events** — the same activity several times in "
                "a row")
    # Every repeat in the log, whatever the settings: the scope's options.
    rows_all, *_rest = _repeat_stats(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"], pop,
        ctx["file_hash"], None, None)
    interval = _rest[-1]
    if not rows_all and not cur:
        st.caption("No activity repeats consecutively in any case of this "
                   "log: nothing to collapse.")
        return
    st.caption("A form saved three times, a status written on every poll, a "
               "double click logged twice: such runs become self-loops on "
               "the map and inflate frequencies and rework. Applied first, "
               "right after the rename. On an interval log, overlapping "
               "events are concurrency, not a repeat.")
    removable = {a: n for a, _r, n, _c in rows_all}
    cost_cols = tuple(st.session_state.get("cfg_cost_cols") or ())

    def _on_change():
        ss = st.session_state
        if not ss.get("fw_rep_on"):
            _fw_set("collapse_repeats", None)
            return
        within = ss.get("fw_rep_within")
        _fw_set("collapse_repeats", _fw.coerce_repeats((
            tuple(ss.get("fw_rep_acts") or ()) or None,
            None if within is None else float(within),
            ss.get("fw_rep_keep") or "first", cost_cols)))

    _fw_seed("fw_rep_on", bool(cur))
    st.toggle("Collapse repeated events", key="fw_rep_on",
              on_change=_on_change,
              help="A run is consecutive events of one activity in a case. "
                   "Each run becomes one event.")
    if not st.session_state.get("fw_rep_on"):
        n_ev = sum(removable.values())
        st.caption(f"{len(removable):,} activit"
                   f"{'y repeats' if len(removable) == 1 else 'ies repeat'}"
                   f" in a row; collapsing would remove up to {n_ev:,} "
                   "events.")
        return
    # Seeded here, in the run that draws them: a value seeded while the
    # section was folded (toggle off) reached the segmented control as no
    # selection at all.
    _fw_seed("fw_rep_keep", cur[2] if cur else "first")
    _fw_seed("fw_rep_within",
             int(cur[1]) if cur and cur[1] is not None else None)
    _fw_seed("fw_rep_acts", list(cur[0] or ()) if cur else [])
    k1, k2 = st.columns([3, 2], vertical_alignment="bottom")
    k1.segmented_control(
        "Keep", list(_fw.REPEAT_KEEP), key="fw_rep_keep", required=True,
        format_func=_fw.REPEAT_KEEP.get, on_change=_on_change,
        help="**First** / **Last**: the run's first or last event, as "
             "recorded. **Merge**: one event with the first event's "
             "performer and attributes, from the first start to the last "
             "completion" + (", the cost columns summed" if cost_cols
                             else "") + ".")
    k2.number_input("Only when each follows within (s)", min_value=0,
                    step=1, key="fw_rep_within", on_change=_on_change,
                    placeholder="any gap",
                    help="Seconds from one event's completion to the next "
                         "one's start. Empty = any gap; a threshold keeps "
                         "genuine rework done later.")
    opts = list(removable)
    for a in st.session_state.get("fw_rep_acts") or ():
        if a not in removable:
            opts.append(a)
    st.multiselect("Only these activities", opts, key="fw_rep_acts",
                   placeholder="every activity",
                   format_func=lambda a: (f"{a} · {removable[a]:,} repeats"
                                          if a in removable else a),
                   on_change=_on_change,
                   help="Collapsing a genuinely repeated activity is a "
                        "modelling choice: restrict it to the activities "
                        "whose repeats are noise.")
    cur = _fw_draft()["filters"].get("collapse_repeats")
    if not cur:
        return
    rows, n_cases_hit, n_ev, n_cases, _iv = _repeat_stats(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"], pop,
        ctx["file_hash"], cur[0], cur[1])
    gone = sum(r[2] for r in rows)
    if not gone:
        st.caption("With these settings nothing repeats: no event is "
                   "removed.")
        return
    pct_e = 100.0 * gone / n_ev if n_ev else 0.0
    pct_c = 100.0 * n_cases_hit / n_cases if n_cases else 0.0
    note = ""
    if cur[2] == "merge":
        note = (" Merged events sum " + ", ".join(f"`{c}`" for c in cur[3])
                + "." if cur[3] else "")
        if not interval:
            note += (" This log has no start timestamps, so a merged event "
                     "is timed at its run's last event.")
    st.caption(f"Removes **{gone:,} of {n_ev:,} events** ({pct_e:.1f}%) in "
               f"**{n_cases_hit:,} of {n_cases:,} cases** ({pct_c:.0f}%)."
               + note)
    with st.expander(f"Per activity ({len(rows)})",
                     icon=":material/table_rows:"):
        st.dataframe(
            [{"Activity": a, "Runs": r, "Events removed": e, "Cases": c}
             for a, r, e, c in rows],
            hide_index=True, width="stretch")


def _fw_cleaning_tab(ctx, dspec) -> None:
    """Whole cases by how they start and end, their length, and the
    activities they contain (#185) — on the case as recorded."""
    flt = _fw_draft()["filters"]
    pop = _fw.before(dspec, _fw.stage("cleaning"))
    _fw_repeats_section(ctx, dspec)
    # Arguments spelled out: tools/cache_audit.py cannot see through **kw.
    starts, ends = _endpoint_counts(ctx["log_bytes"], ctx["log_kind"],
                                    ctx["csv_columns"], pop, ctx["file_hash"])
    acts = [a for a, _ in _activity_counts(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"], pop,
        ctx["file_hash"])]

    def _picked(key, widget):
        def cb():
            v = tuple(sorted(st.session_state.get(widget) or ()))
            _fw_set(key, v or None)
            if key == "require_activities":
                _fw_set("require_mode", (st.session_state.get("fw_reqmode")
                                         or "any") if v else None)
        return cb

    # ---- complete cases ------------------------------------------------
    st.markdown("**Complete cases** — keep the cases that start and end "
                "with the usual activities")
    st.caption("Logs cut by an extraction window hold cases that begin or "
               "stop mid-process: they add spurious paths at the start and "
               "end points and shorten cycle times. A case starts with the "
               "activity at its earliest start and ends with the one at its "
               "latest completion (on a tie, every activity at that "
               "instant). Empty = no condition.")
    s_count, e_count = dict(starts), dict(ends)
    c1, c2 = st.columns(2)
    _fw_seed("fw_starts", list(flt.get("start_activities") or ()))
    _fw_seed("fw_ends", list(flt.get("end_activities") or ()))
    c1.multiselect("Starts with any of", [a for a, _ in starts],
                   key="fw_starts", placeholder="any start",
                   format_func=lambda a: f"{a} · {s_count.get(a, 0):,} cases",
                   on_change=_picked("start_activities", "fw_starts"))
    c2.multiselect("Ends with any of", [a for a, _ in ends],
                   key="fw_ends", placeholder="any end",
                   format_func=lambda a: f"{a} · {e_count.get(a, 0):,} cases",
                   on_change=_picked("end_activities", "fw_ends"))
    if flt.get("start_activities") or flt.get("end_activities"):
        st.caption("On its own, this " + _fw_kept(ctx, pop, {
            k: flt[k] for k in ("start_activities", "end_activities")
            if flt.get(k)}) + ".")
    if len(starts) == 1 and len(ends) == 1:
        st.caption(f"Every case starts with *{starts[0][0]}* and ends with "
                   f"*{ends[0][0]}*: this log has no truncated cases.")

    # ---- trace length --------------------------------------------------
    st.markdown("**Trace length** — events per case")
    lo, med, hi = _trace_length_stats(ctx["log_bytes"], ctx["log_kind"],
                                      ctx["csv_columns"], pop,
                                      ctx["file_hash"])
    if hi > lo:
        def _on_len():
            v = tuple(int(x) for x in st.session_state["fw_len"])
            _fw_set("length_range", None if v == (lo, hi) else v)
        want = flt.get("length_range") or (lo, hi)
        _fw_seed("fw_len", (max(lo, min(want[0], hi)),
                            max(lo, min(want[1], hi))))
        st.slider("Events per case", lo, hi, key="fw_len", on_change=_on_len,
                  label_visibility="collapsed",
                  help="Drop one-event fragments (raise the low end) or "
                       "runaway cases (lower the high end).")
        st.caption(f"From {lo:,} to {hi:,} events per case, median "
                   f"{med:,.0f}."
                   + (" This " + _fw_kept(ctx, pop, {
                       "length_range": flt["length_range"]}) + "."
                      if flt.get("length_range") else ""))
    else:
        st.caption(f"Every case has {lo:,} event(s).")

    # ---- with / without --------------------------------------------------
    st.markdown("**Cases with / without an activity** — whole cases")
    st.caption("Keeps or drops whole cases, e.g. the cases that were "
               "escalated, or those never reopened. (Excluding an activity "
               "in the Activities tab removes its events instead and lets "
               "the case flow around them.)")
    w1, w2 = st.columns([3, 1], vertical_alignment="bottom")
    _fw_seed("fw_req", list(flt.get("require_activities") or ()))
    _fw_seed("fw_reqmode", flt.get("require_mode") or "any")
    w1.multiselect("Keep only the cases that contain", acts, key="fw_req",
                   placeholder="no condition",
                   on_change=_picked("require_activities", "fw_req"))

    def _on_mode():
        if _fw_draft()["filters"].get("require_activities"):
            _fw_set("require_mode", st.session_state.get("fw_reqmode")
                    or "any")
    w2.segmented_control("of them", ["any", "all"], key="fw_reqmode",
                         on_change=_on_mode)
    if flt.get("require_activities"):
        st.caption("This " + _fw_kept(ctx, pop, {
            "require_activities": flt["require_activities"],
            "require_mode": flt.get("require_mode") or "any"}) + ".")
    _fw_seed("fw_forbid", list(flt.get("forbid_activities") or ()))
    st.multiselect("Drop the cases that contain any of", acts,
                   key="fw_forbid", placeholder="no condition",
                   on_change=_picked("forbid_activities", "fw_forbid"))
    if flt.get("forbid_activities"):
        st.caption("This " + _fw_kept(ctx, pop, {
            "forbid_activities": flt["forbid_activities"]}) + ".")


def _fw_time_tab(ctx, dspec) -> None:
    flt = _fw_draft()["filters"]
    dmin, dmax = ctx["dmin"], ctx["dmax"]
    if not (dmin and dmax and dmin != dmax):
        st.info("The log's timestamps do not span more than one day, so "
                "there is no window to choose.")
        return
    lo_d, hi_d = date.fromisoformat(dmin), date.fromisoformat(dmax)

    def _from_spec(key, default):
        v = flt.get(key)
        try:
            return date.fromisoformat(str(v)[:10]) if v else default
        except ValueError:
            return default

    def _whole():
        for _k in ("time_from", "time_to"):
            _fw_set(_k, None)
        st.session_state["fw_from"], st.session_state["fw_to"] = lo_d, hi_d
    c1, c2, c3 = st.columns([1, 1, 0.55], vertical_alignment="bottom")
    c3.button("Whole log", key="fw_whole", width="stretch",
              icon=":material/all_inclusive:", on_click=_whole)

    def _on_dates():
        f = st.session_state.get("fw_from") or lo_d
        t = st.session_state.get("fw_to") or hi_d
        if f > t:
            f, t = t, f
        if (f, t) == (lo_d, hi_d):
            _fw_set("time_from", None)
            _fw_set("time_to", None)
        else:
            _fw_set("time_from", f.strftime("%Y-%m-%d 00:00:00"))
            _fw_set("time_to", t.strftime("%Y-%m-%d 23:59:59"))
            _fw_set("time_mode", _fw_draft()["filters"].get(
                "time_mode", _fw_draft().get("mode", _fw.DEFAULT_TIME_MODE)))
    _fw_seed("fw_from", _from_spec("time_from", lo_d))
    _fw_seed("fw_to", _from_spec("time_to", hi_d))
    f = c1.date_input("From", key="fw_from", min_value=lo_d, max_value=hi_d,
                      on_change=_on_dates)
    t = c2.date_input("To", key="fw_to", min_value=lo_d, max_value=hi_d,
                      on_change=_on_dates)
    rows, unit = _case_start_histogram(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"],
        _fw.before(dspec, _fw.stage("time")), ctx["file_hash"])
    if rows:
        import altair as alt
        _h = pd.DataFrame(rows, columns=["period", "cases"])
        _h["period"] = pd.to_datetime(_h["period"])
        _h["label"] = _h["period"].dt.strftime(
            "%b %Y" if unit == "month" else "%Y-%m-%d")
        _f, _t = pd.Timestamp(f or lo_d), pd.Timestamp(t or hi_d)
        _h["in window"] = (_h["period"] >= _f - pd.Timedelta(
            days=31 if unit == "month" else 7 if unit == "week" else 1)) & (
            _h["period"] <= _t)
        st.altair_chart(
            alt.Chart(_h).mark_bar().encode(
                x=alt.X("label:O", title=None, sort=None,
                        axis=alt.Axis(labelAngle=0, labelOverlap=True)),
                y=alt.Y("cases:Q", title="cases"),
                color=alt.Color("in window:N", legend=None, scale=alt.Scale(
                    domain=[True, False], range=["#e0473c", "#cfc9bf"])),
                tooltip=[alt.Tooltip("period:T", title=unit),
                         alt.Tooltip("cases:Q", format=",")],
            ).properties(height=150),
            width="stretch")
        st.caption(f"Cases starting per {unit}; red = in the window.")

    st.markdown("**Which cases count as “in the window”?**")
    cur = flt.get("time_mode") or _fw_draft().get("mode") \
        or _fw.DEFAULT_TIME_MODE

    def _pick(mode):
        _fw_draft()["mode"] = mode
        if _fw_draft()["filters"].get("time_from") \
                or _fw_draft()["filters"].get("time_to"):
            _fw_set("time_mode", mode)
    # Cards of a fixed width in a row that wraps: five side by side on a
    # wide window, fewer per row on a narrow one, one per row on a phone.
    with st.container(horizontal=True, gap="small"):
        for mode, (title, gloss, new) in _fw.TIME_MODES.items():
            with st.container(border=True, width=152,
                              key=f"fw_card_{mode}"):
                _image(_fw.time_mode_svg(mode))
                st.button(title, key=f"fw_mode_{mode}", width="stretch",
                          type="primary" if mode == cur else "secondary",
                          on_click=_pick, args=(mode,))
                st.caption(gloss + (" · *new*" if new else ""))
    st.caption(
        "Red = kept. *Inside*, *touching* and *trim* are pm4py's "
        "contained, intersecting and events modes. *First* / *last event* "
        "select on the case's earliest start or latest recorded event — "
        "which says when the case was last seen, not that it finished: "
        "a case still open when the log was extracted ends there too. "
        "Keeping only finished cases (those that reach an end activity) "
        "is a separate filter, planned for the Cleaning tab (#185).")


def _fw_cycle_tab(ctx, dspec) -> None:
    flt = _fw_draft()["filters"]
    if not (ctx["dmin"] and ctx["dmax"] and ctx["dmin"] != ctx["dmax"]):
        st.info("Every case has the same duration in a log whose timestamps "
                "span one day at most, so there is nothing to band.")
        return

    def _on_cyc():
        v = tuple(st.session_state["fw_cyc"])
        _fw_set("duration_pct", None if v == (0, 100) else
                (int(v[0]), int(v[1])))
    _fw_seed("fw_cyc", tuple(flt.get("duration_pct") or (0, 100)))
    lo, hi = st.slider(
        "Cycle-time percentile (case duration)", 0, 100, key="fw_cyc",
        step=1, on_change=_on_cyc,
        help="Keep cases by end-to-end cycle time (earliest start to latest "
             "completion). 0 = fastest, 100 = slowest: 0–10 keeps the "
             "fastest 10% of cases, 90–100 the slowest 10%.")
    q = _duration_percentiles(ctx["log_bytes"], ctx["log_kind"],
                              ctx["csv_columns"], _fw.before(dspec, _fw.stage("cycle")),
                              ctx["file_hash"])
    if q:
        st.caption(
            f"Keeps cases lasting **{_fw.human_duration(q[lo])}** to "
            f"**{_fw.human_duration(q[hi])}** (the whole range: "
            f"{_fw.human_duration(q[0])} to {_fw.human_duration(q[100])}; "
            f"median {_fw.human_duration(q[50])}). Measured on the cases "
            "the earlier tabs keep.")


def _fw_variants_tab(ctx, dspec) -> None:
    d = _fw_draft()
    flt = d["filters"]
    if d["variant_cap"]:
        _vc = d["variant_cap"]
        vc1, vc2 = st.columns([3, 1], vertical_alignment="center")
        vc1.caption(f"One-click reduction: the {int(_vc[1]):,} most frequent "
                    "variants as they stood when it was applied (it keeps "
                    "those cases, so filtering further cannot widen it).")
        vc2.button("Remove", key="fw_vcap_rm", icon=":material/close:",
                   width="stretch",
                   on_click=lambda: _fw_draft().update(variant_cap=None))
    n, cum = _variant_filter_options(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"],
        _fw.before(dspec, _fw.stage("variants")), ctx["file_hash"])
    if n <= 1:
        st.info("The cases the earlier tabs keep follow "
                f"{'one variant' if n == 1 else 'no variant'}: nothing to "
                "rank.")
        return
    want = flt.get("variant_ranks") or (1, n)
    want = (max(1, min(want[0], n)), max(1, min(want[1], n)))
    if tuple(st.session_state.get("fw_vrank", want)) != want or \
            max(st.session_state.get("fw_vrank", (1, 1))) > n:
        st.session_state.pop("fw_vrank", None)
    _fw_seed("fw_vrank", want)
    _fw_seed("fw_vpct", cum[want[1] - 1] if want[0] == 1 else None)

    def _hi_for(pct):
        for i, c in enumerate(cum):
            if c >= pct:
                return i + 1
        return n

    def _on_vrank():
        lo, hi = st.session_state["fw_vrank"]
        st.session_state["fw_vpct"] = cum[hi - 1] if lo == 1 else None
        _fw_set("variant_ranks", _fw.clamp_range((lo, hi), n))

    def _on_vpct():
        p = st.session_state.get("fw_vpct")
        if p is None:
            return
        st.session_state["fw_vrank"] = (1, _hi_for(float(p)))
        _fw_set("variant_ranks",
                _fw.clamp_range(st.session_state["fw_vrank"], n))
    v1, v2 = st.columns([2, 1], vertical_alignment="bottom")
    v1.slider("Variants by frequency rank", 1, n, key="fw_vrank",
              on_change=_on_vrank,
              help="A variant is a distinct ordered activity sequence; rank "
                   "1 = most frequent. Ranked on the cases the earlier tabs "
                   "keep.")
    v2.number_input("…or the top variants covering (% of cases)",
                    min_value=0.0, max_value=100.0, step=0.5, key="fw_vpct",
                    on_change=_on_vpct,
                    help="Snaps the slider so the most frequent variants "
                         "cover at least this share of cases. Blank when "
                         "the low handle is not at rank 1.")
    lo, hi = st.session_state["fw_vrank"]
    st.caption(f"{n:,} variants among the cases the earlier tabs keep; "
               f"ranks {lo}–{hi} cover "
               f"{(cum[hi - 1] - (cum[lo - 2] if lo > 1 else 0)):.1f}% of "
               "them.")


_FW_TAB_FN = {"privacy": _fw_privacy_tab,
              "cleaning": _fw_cleaning_tab,
              "activities": _fw_activities_tab, "cases": _fw_cases_tab,
              "time": _fw_time_tab, "cycle": _fw_cycle_tab,
              "variants": _fw_variants_tab}


@st.dialog("Filter the log", width="large", on_dismiss=_filter_cancel)
def _filter_window(ctx) -> None:
    ss = st.session_state
    d = _fw_draft()
    # Shifting the dates (Privacy, #186) moves the span the Time tab offers.
    _dpriv = d["filters"].get("pseudonymise") or ()
    if _dpriv != (ctx.get("privacy") or ()):
        try:
            _o = _log_filter_options(
                ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"],
                tuple(sorted((ctx["rename_map"] or {}).items())),
                ctx["file_hash"], _dpriv)
            ctx = {**ctx, "dmin": _o[1], "dmax": _o[2], "privacy": _dpriv}
        except Exception:
            pass
    dspec = _fw.build_spec(ctx["rename_map"], d["activity_cap"],
                           d["variant_cap"], d["filters"])
    st.caption(
        f"{ctx['log_name']}: {ctx['n_acts']:,} activities. Applied before "
        "mining, in the order of the tabs; nothing is re-mined until "
        "**Apply & re-mine**.")
    try:
        counts = _filter_counts(ctx["log_bytes"], ctx["log_kind"],
                                ctx["csv_columns"], dspec, ctx["file_hash"])
        totals = _filter_counts(ctx["log_bytes"], ctx["log_kind"],
                                ctx["csv_columns"], ctx["base_spec"],
                                ctx["file_hash"])
        _fw_summary(counts, totals)
        if counts[0] == 0:
            st.warning("These filters keep no case: there would be nothing "
                       "to mine.", icon=":material/block:")
    except Exception as exc:          # a bad ƒ or a broken log
        counts = None
        st.warning(f"Could not count what these filters keep: {exc}")
    badges = _fw.badges(dspec)
    nav, body = st.columns([1, 3.3], gap="medium")
    with nav:
        for tid, icon, label, _stage, _keys in _fw.TABS:
            n_on = badges.get(tid, 0)
            st.button(label + (f"  :green-badge[{n_on}]" if n_on else ""),
                      key=f"fw_nav_{tid}", icon=icon, width="stretch",
                      type="secondary" if ss.get(_fw.TAB) == tid
                      else "tertiary",
                      on_click=ss.__setitem__, args=(_fw.TAB, tid))
    with body:
        _FW_TAB_FN.get(ss.get(_fw.TAB), _fw_activities_tab)(ctx, dspec)
    st.divider()
    f1, _gap, f2, f3 = st.columns([1, 1.4, 1, 1.3])
    f1.button("Reset all", key="fw_reset", icon=":material/restart_alt:",
              width="stretch", on_click=_filter_reset,
              help="Clear every filter in this window (and the one-click "
                   "reductions). Nothing changes until Apply.")
    if f2.button("Cancel", key="fw_cancel", width="stretch"):
        _filter_cancel()
        st.rerun()
    if f3.button("Apply & re-mine", key="fw_apply", type="primary",
                 width="stretch", disabled=bool(counts) and counts[0] == 0):
        _filter_apply()
        st.rerun()
    # The tab list reads as navigation, like the view bar: left-aligned,
    # the open tab in the view bar's green, hover tinted green, not red.
    st.html(
        "<style>"
        "[class*='st-key-fw_nav_'] button,"
        "[class*='st-key-fw_nav_'] button > div"
        "{justify-content:flex-start;text-align:left}"
        "[class*='st-key-fw_nav_'] button:hover"
        "{color:var(--pm-view-fg,#1e6b3a)}"
        "[class*='st-key-fw_mode_'] button[kind='primary']"
        "{background:var(--pm-view-bg,#e3f1e7);color:var(--pm-view-fg,#1e6b3a);"
        "border-color:var(--pm-view-bd,#2e8b57);font-weight:600}"
        "[class*='st-key-fw_card_'] button p{font-size:13px;line-height:1.25}"
        "[class*='st-key-fw_nav_'] button[kind='secondary']"
        "{background:var(--pm-view-bg,#e3f1e7);color:var(--pm-view-fg,#1e6b3a);"
        "border-color:var(--pm-view-bd,#2e8b57);font-weight:600}"
        "</style>")
    _guide_inline("filter", here="filter")


with _transforms_slot:
    # ---- Activity rename (a pre-mining transform; edited in a modal) ------
    # The committed map (from the dialog's Apply) drives mining. It folds into
    # the one hashable ``filter_spec`` and so rides that plumbing to every
    # view + export.
    rename_map: Dict[str, str] = dict(
        st.session_state.get("rename_map_applied", {}))
    try:
        _orig_acts = sorted(_activity_names(
            log_bytes, log_kind, csv_columns, file_hash))
    except Exception:
        _orig_acts = []
    _rn_label = (f"Rename activities ({len(rename_map)})"
                 if rename_map else "Rename activities…")
    if _orig_acts and (st.button(_rn_label, width="stretch",
                                 key="open_rename", icon=":material/edit:")
                       or st.session_state.pop("_rename_requested", False)):
        # A fresh editor key per open (seeded from the applied map), so a
        # prior open's cell edits never linger under the new one.
        st.session_state["rename_open_id"] = (
            st.session_state.get("rename_open_id", 0) + 1)
        _rename_dialog(
            _orig_acts, rename_map, st.session_state["rename_open_id"])
    if rename_map:
        st.caption(
            f"{len(rename_map)} activit"
            f"{'y' if len(rename_map) == 1 else 'ies'} renamed before mining.")
    _rename_spec = tuple(sorted(rename_map.items()))

    # ---- Log filters (V7, #190): the Filter the log… window ---------------
    # The committed filters are a plain session dict (``_fw.COMMITTED``);
    # with the rename and the two one-click reductions they make the one
    # hashable ``filter_spec`` every view is mined from.
    _ss = st.session_state
    # A filter tuned to one log's activity ranks means nothing on the next,
    # so loading a different log starts unfiltered (a project restore binds
    # its filters to the log it opens, see _apply_filter_spec_to_state).
    if _ss.get("_filter_log_fh") != file_hash:
        _ss["_filter_log_fh"] = file_hash
        _ss.pop(_fw.COMMITTED, None)
    filter_spec = _fw.build_spec(rename_map, _ss.get("_activity_cap"),
                                 _ss.get("_variant_cap"),
                                 _ss.get(_fw.COMMITTED))
    # What a project saves; the computing spec below may also carry the
    # cost model, which prices the events first (#175 stage 1) and so
    # belongs in every cache key the filtered log goes through.
    filter_spec_saved = filter_spec
    if cost_model_dict:
        filter_spec = _cm_in_spec(filter_spec, cost_model_dict)
    _n_flt = _fw.n_filters(filter_spec)
    _privacy = dict(filter_spec).get("pseudonymise") or ()
    try:
        (_f_acts, _f_dmin, _f_dmax,
         _f_ncases, _f_nev) = _log_filter_options(
            log_bytes, log_kind, csv_columns, _rename_spec, file_hash,
            _privacy)
    except Exception:
        _f_acts, _f_dmin, _f_dmax, _f_ncases, _f_nev = [], None, None, 0, 0
    if _n_flt:
        _filter_totals = (len(_f_acts), _f_ncases, _f_nev)
    if st.button(f"Filter the log ({_n_flt})" if _n_flt
                 else "Filter the log…", key="open_filters",
                 icon=":material/filter_alt:", width="stretch",
                 help="Pre-filter the log before mining: activities, case "
                      "attributes, a time window, cycle time, variants. "
                      "Global: every view and export works on the filtered "
                      "log.") or _ss.pop("_filter_requested", False):
        _filter_open()
        _filter_window({
            "log_bytes": log_bytes, "log_kind": log_kind,
            "csv_columns": csv_columns, "file_hash": file_hash,
            "rename_map": rename_map, "log_name": log_name,
            "base_spec": _fw.build_spec(rename_map, None, None, None),
            "n_acts": len(_f_acts), "activities": tuple(_f_acts),
            "dmin": _f_dmin, "dmax": _f_dmax, "privacy": _privacy,
        })

# ---- Split by attribute (Model view) ----------------------------------------
# A button in the sidebar slot under the decomposition controls that opens
# a modal: the split advisor's suggestions with their rationale (computed
# on open, never on upload — the maintainer's choice), and the pick. The
# committed choice lives in the plain session key ``cfg_split_attr`` (no
# widget carries it any more), mirrored sticky so a project restore seeds
# it before this point and a run that stops early keeps it.
_split_choices = _split_attributes(log_bytes, log_kind, csv_columns,
                                   filter_spec, file_hash)
_split_opts = [_NONE_OPT] + list(_split_choices)
_sticky("cfg_split_attr", lambda: _NONE_OPT, options=_split_opts)
_sticky_save("cfg_split_attr")
_split_pick = st.session_state.get("cfg_split_attr", _NONE_OPT)
split_attribute: Optional[str] = (
    None if _split_pick == _NONE_OPT else _split_pick)


#: The settings the Split window edits, with their defaults (the draft /
#: apply pattern of ucm_app.windows).
_SPLIT_WINDOW = {"cfg_split_attr": _NONE_OPT}


@st.dialog("Split by attribute", width="large")
def _split_dialog(choices: Dict[str, int], current: str, rows, advised):
    st.caption(
        "For a log that mixes several processes — many services, products "
        "or case types in one file. With a split, the Model view mines "
        "**one model per value** of the attribute, each from its own "
        "cases, under a root map with one stub per value; the decomposition "
        "applies within each value, and every map's overlay comes from "
        "exactly its own cases. Mined as one, such a log gives maps that "
        "follow no real boundary. The Scenarios view keeps the single "
        "model. Categorical case attributes with 2 to "
        f"{_SPLIT_MAX_VALUES} values are offered.")
    if rows:
        top = rows[0]
        if top["verdict"] == "split":
            also = [r for r in rows[1:]
                    if r["verdict"] == "split" and not r["similar_to"]][:3]
            st.info(f"**Suggestion: split by `{top['attribute']}`** — this log "
                    f"{top['rationale']}."
                    + ("\n\nAlso separate along: "
                       + ", ".join(f"`{r['attribute']}` ({r['values']} values)"
                                   for r in also) + "."
                       if also else ""), icon=":material/call_split:")
        elif top["verdict"] == "split or family":
            good = [r for r in rows
                    if r["verdict"] != "weak" and not r["similar_to"]][:3]
            dupes = [r for r in rows if r["verdict"] != "weak" and r["similar_to"]]
            lines = "\n".join(f"- `{r['attribute']}` ({r['values']} values): "
                              f"{r['rationale']}" for r in good)
            st.info("**Candidates to split on** — or to compare as a "
                    "**family** in the Family view (a split shows one model "
                    f"per value side by side; a family compares them):\n{lines}"
                    + (f"\n\n{len(dupes)} more attribute"
                       f"{'s' if len(dupes) != 1 else ''} partition the cases "
                       "much like one of these (see every candidate)."
                       if dupes else ""),
                    icon=":material/call_split:")
        else:
            st.caption("**No split suggested**: no attribute separates this "
                       "log into different processes; the values share their "
                       "activities and behave alike.")
        with st.expander("Every candidate, with its evidence", expanded=False):
            st.caption(
                "*exclusive activities*: the share of the log's activities "
                "that occur under one value only — separate processes have "
                "separate vocabularies. *vocabulary per value*: how much of "
                "the alphabet an average value uses. *control flow*: how much "
                "the trace variant depends on the attribute (the partition "
                "advisor). *score*: the rank key — the gradient between "
                "candidates that share a verdict. Verdicts: **split** (separate processes), **split "
                "or family** (shared activities, routed differently: a split "
                "shows them side by side, a family compares them), **weak**. "
                "*similar to*: the better-ranked attribute this one partitions "
                "the cases like — a duplicate, not a second suggestion.")
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.caption("This log has no categorical case attribute with two or "
                   "more values to split on.")
    opts = [_NONE_OPT] + list(choices)
    _dk = _win.draft_key("split", "cfg_split_attr")
    if st.session_state.get(_dk) not in opts:
        st.session_state[_dk] = current if current in opts else _NONE_OPT
    st.selectbox(
        "Split by", opts, key=_dk,
        format_func=lambda a: (a if a == _NONE_OPT
                               else f"{a} ({choices[a]} values)"),
        help="(none) mines the whole log as one model. Opens on the "
             "advisor's top candidate while no split is set.")
    _win.buttons("split", _SPLIT_WINDOW, key_prefix="split_dlg")
    _guide_inline("split", here="split", advised=advised)


_split_label = (f"Split by: {_split_pick} ({_split_choices[_split_pick]} values)"
                if split_attribute else "Split by attribute…")
if _split_slot.button(_split_label, width="stretch", key="open_split",
                      icon=":material/call_split:",
                      help="One model per value of a case attribute, for a "
                           "log that mixes several processes. Opens a window "
                           "with the advisor's suggestions and the choice.",
                      disabled=not _split_choices) or (
        _split_choices and st.session_state.pop("_split_requested", False)):
    try:
        _split_rows = _split_suggestions(log_bytes, log_kind, csv_columns,
                                         filter_spec, file_hash)
    except Exception:
        _split_rows = []
    # The advisor's top verdict, for 🧭 Next steps (it ran on this click).
    # Kept with what it ran on: said only for this filter, this log and
    # these columns (`guide.verdict_for`).
    _split_about = _guide.population(filter_spec, file_hash, csv_columns)
    if _split_rows:
        st.session_state["_guide_split_verdict"] = (
            _split_rows[0]["attribute"], _split_rows[0]["verdict"],
            _split_about)
    else:
        st.session_state.pop("_guide_split_verdict", None)
    # Seed the dialog's pick on every open: the committed choice, or — with
    # none set — the advisor's top distinct candidate, so Apply alone
    # takes the suggestion (the maintainer's request).
    _seed = _split_pick
    if _seed == _NONE_OPT:
        for _r in _split_rows:
            if _r["verdict"] == "weak" or _r["similar_to"]:
                continue
            _hit = next((k for k in _split_choices
                         if k == _r["attribute"] or k == f"case:{_r['attribute']}"),
                        None)
            if _hit:
                _seed = _hit
            break
    _win.open_drafts(st.session_state, "split", _SPLIT_WINDOW,
                     seed={"cfg_split_attr": _seed})
    _split_dialog(_split_choices, _seed, _split_rows, _split_about)

# ---- Cost screen: do not spend minutes on a log without asking -------------
# Runs before mining because that is the only moment the choice is still
# open. On a log with a large alphabet or near-unique cases the miner can
# run for minutes, or not finish: one 543k-event log with 274 activities
# did not complete in 900s. The screen is a single pass and its verdict is
# a *reason*, not an ETA — the statistics that rank logs correctly cannot
# time them (docs/miner_performance.md).
try:
    _profile, _risk = _screen_log(log_bytes, log_kind, csv_columns,
                                  filter_spec, file_hash)
except Exception as _read_exc:
    # This is the FIRST full parse of the upload. Anything the readers
    # cannot digest — an encoding, a delimiter, a mis-mapped column, a
    # damaged archive, an XES that is not one — surfaced here as a raw
    # traceback (redacted on Streamlit Cloud). Say what went wrong and
    # where to look, and stop before the views try the same parse again.
    _hints = {
        "csv": "Check the **CSV columns** mapping above (case, activity and "
               "timestamp), and that the file is a delimited text table. "
               "Comma, semicolon, tab and pipe delimiters and UTF-8 / "
               "UTF-16 / Windows-1252 encodings are detected automatically.",
        "xlsx": "Check the **Excel workbook columns** mapping above (case, "
                "activity and timestamp) and the worksheet. The sheet must "
                "be a table with one header row; dates may be Excel dates, "
                "text or serial numbers.",
        "parquet": "Check the **Parquet columns** mapping above (case, "
                   "activity and timestamp). The file must be a flat table "
                   "readable by pyarrow.",
        "zip": "The zip must hold one `.xes` or `.xes.gz` file (folders and "
               "Mac `__MACOSX` entries are ignored).",
        "xes": "The file must be an XES event log — plain `.xes`, `.xes.gz` "
               "or zipped. A CSV renamed `.xes`, or a truncated download, "
               "cannot be read.",
    }
    st.error(
        f"**Could not read `{_html_escape_min(log_name)}`.** "
        f"{type(_read_exc).__name__}: {_read_exc}\n\n"
        f"{_hints.get(log_kind, '')}",
        icon=":material/error:")
    with st.expander("Show technical details"):
        st.code(traceback.format_exc(), language="text")
    st.stop()
# Consent is keyed to the log and the filters — the two things the screen
# actually measures. The noise threshold is deliberately NOT part of it:
# it changes the mined tree, not the log's size or alphabet, so re-asking
# after every threshold nudge would send an already-consented user back to
# the gate instead of re-mining the log they already approved.
# The split attribute is part of it too: a split model is screened per
# value (#167), which is a different question with a different answer.
_screen_fp = _arg_fingerprint(file_hash, filter_spec, split_attribute or "")

# Under a split each value is mined on its own, so each value is screened
# on its own: a log of 55 unrelated services trips the whole-log screen on
# its alphabet although no service does. The whole-log profile still
# feeds the counts and the mapping check below.
_split_screen = None
if split_attribute:
    try:
        _split_screen = _screen_split(log_bytes, log_kind, csv_columns,
                                      filter_spec, split_attribute, file_hash)
    except Exception:
        _split_screen = None        # screened as a whole log instead
_gate_risk = _split_screen.risk if _split_screen is not None else _risk

# activities == cases == variants means every case is one distinct symbol:
# the tell-tale of an activity column pointing at the case id. Checked here
# rather than inside the gate below, because the gate is skipped once the
# user has consented to mine this log — which is exactly when a mis-mapped
# log would otherwise sail through showing plausible, wrong counts and no
# warning at all. The column selectors are seeded once per file hash, so a
# wrong choice is sticky for that file and re-loading it will not reset it.
_degenerate = (_profile.cases > 1
               and _profile.activities == _profile.cases
               == _profile.seq_variants)
if _degenerate:
    _cols_txt = ""
    if log_kind in _TABLE_KINDS and csv_columns:
        _cols_txt = (f" Currently reading case from `{csv_columns[0]}`, "
                     f"activity from `{csv_columns[1]}`.")
    st.error(
        f"**All three of activities, cases and sequences are "
        f"{_profile.cases:,}.** That almost always means the *activity "
        f"column is mapped to the case id* — each case then looks like a "
        f"unique one-step sequence, and every count below is wrong."
        f"{_cols_txt} Fix it in **Log columns & costs…** in the rail.",
        icon=":material/error:",
    )

if _gate_risk.high and st.session_state.get("mine_ok_fp") != _screen_fp:
    st.subheader("Mine a Use Case Map model")
    _full = _profile
    if filter_spec:
        _full, _ = _screen_log(log_bytes, log_kind, csv_columns, (),
                               file_hash)

    def _of_total(now: int, total: int) -> str:
        if not filter_spec or total == now:
            return f"{now:,}"
        return f"{now:,} / {total:,}"

    g1, g2, g3, g4, g5, g6 = st.columns(6)
    g1.metric("Activities", _of_total(_profile.activities, _full.activities),
              help="Kept / original when a log filter is active.")
    g2.metric("Cases", _of_total(_profile.cases, _full.cases))
    g3.metric("Events", _of_total(_profile.events, _full.events))
    g4.metric("Variants",
              _of_total(_profile.seq_variants, _full.seq_variants),
              help="Distinct activity sequences — what drives mining cost.")
    # Nothing is mined yet, so these two have no value to report.
    g5.metric("Maps", "—")
    g6.metric("Nodes", "—")

    if filter_spec:
        st.caption(
            f"Filtered log keeps {_profile.cases / max(_full.cases, 1):.0%} "
            f"of cases and "
            f"{_profile.activities / max(_full.activities, 1):.0%} of "
            "activities.")

    # Which columns these counts were read from. Shown because every number
    # on this panel is only as good as the mapping, and a wrong mapping is
    # otherwise invisible -- it produces plausible-looking counts.
    if log_kind in _TABLE_KINDS and csv_columns:
        st.caption(
            f"Read from — case: `{csv_columns[0]}` · "
            f"activity: `{csv_columns[1]}` · timestamp: `{csv_columns[2]}`"
            f"{_csv_start_caption(csv_columns, _late)}. "
            "Change these in **Log columns & costs…** in the rail."
        )

    # (The degenerate-mapping check runs above, outside this gate, so it is
    # not silenced once the user has consented to mine this log.)
    st.warning(_gate_risk.reason, icon=":material/hourglass_top:")
    if _split_screen is not None:
        # Which values, and how large: the counts above are the whole
        # log's, and the reductions below work on the whole log too.
        _big = _split_screen.high_values
        st.dataframe(
            pd.DataFrame([
                {split_attribute: v,
                 "Cases": _split_screen.profiles[v].cases,
                 "Activities": _split_screen.profiles[v].activities,
                 "Variants": _split_screen.profiles[v].seq_variants}
                for v in sorted(
                    _big, key=lambda v: -_split_screen.profiles[v].activities)
            ]), hide_index=True, width="stretch",
            height=min(38 + 35 * len(_big), 250))
        st.caption(
            f"The model is split by `{split_attribute}`: one model per "
            f"value, so each value is checked on its own. "
            f"{len(_big):,} of {len(_split_screen.profiles):,} values are "
            "over the limits"
            + ("." if len(_big) == len(_split_screen.profiles)
               else "; the others mine quickly."))
    st.markdown(
        "**Reducing the log is the only remedy that keeps the model "
        "usable.** Faster miner settings exist, but on logs like this one "
        "they return a model with every activity and no control flow, "
        "which leaves nothing to cluster or synthesize scenarios from. "
        "Use **Filter the log…** in the sidebar:\n\n"
        "* **Activities by frequency rank** — drops rare activities. They "
        "disappear from the model entirely, and the alphabet shrinks.\n"
        "* **Trace variants by frequency rank** — keeps every activity but "
        "drops rare behaviour. This is usually the bigger win, because the "
        "number of distinct sequences is what drives the cost.\n\n"
        "The counts above update as you filter, so you can see what a "
        "reduction buys before committing to it."
    )

    # One-click reductions for the two conditions that trip the screen. They
    # write into the log filters (shown in the Filter the log… window) rather than a private
    # setting, so the choice is visible where filters live, survives a
    # refresh, and travels with an exported project.
    def _quick_filter(**spec) -> None:
        # Merge onto the filters already in force, never replace them. Two
        # reasons, and the second is not obvious: the variant slider's key
        # embeds a fingerprint of the *upstream* filters, so seeding it from
        # a spec that omits an active activity filter writes the value under
        # a key the live widget never reads — the variant reduction silently
        # does nothing, and the activity one is dropped from the spec that
        # gets re-seeded. Applying "keep 50 activities" then "keep 2000
        # variants" is exactly that case, and it reverted the alphabet.
        merged = {k: v for k, v in (tuple(p) for p in (filter_spec or ()))}
        merged.update(spec)
        pr: Dict[str, Any] = {}
        # ONE RULE FOR BOTH REDUCTIONS, and every bug in this gate came from
        # breaking it: a one-click reduction records *what it selected* in a
        # plain session entry, and never lives in a widget.
        #
        # Two independent reasons, each of which bit once:
        #   * a rank range is relative to a population, and any other filter
        #     moves that population — re-reading "the top 2,000 variants"
        #     after an activity reduction selected every remaining variant,
        #     so the cases it had dropped came back;
        #   * Streamlit owns widget state and may discard it on a rerun that
        #     changes nothing — answering the replay prompt was enough to
        #     reset the activity slider to its full range, which put the
        #     whole alphabet back.
        # Session entries we own are immune to the second, and naming the
        # selection is immune to the first.
        if "variant_ranks" in spec:
            _lo, _hi = spec["variant_ranks"]
            # ``base`` is this click's other filters, minus the rename
            # (already applied before it) and minus any earlier cap (so it
            # cannot nest).
            _base = tuple(sorted(
                (k, v) for k, v in merged.items()
                if k not in ("variant_ranks", "variant_cap", "rename_map")))
            st.session_state["_variant_cap"] = (int(_lo), int(_hi), _base)
        if "activity_ranks" in spec:
            _lo, _hi = spec["activity_ranks"]
            # Ranked on the log the gate is quoting — i.e. with the filters
            # already in force, including a variant reduction applied a
            # moment ago ("the 50 most frequent activities of 224").
            _ranked = _ranked_activities(
                log_bytes, log_kind, csv_columns,
                tuple(sorted(
                    (k, v) for k, v in merged.items()
                    if k != "activity_ranks")),
                file_hash)
            st.session_state["_activity_cap"] = tuple(_ranked[_lo - 1:_hi])
        # The click's own rank range became a cap above; every other filter
        # already in force stays committed as it was (an activity rank range
        # survives a variant reduction, and the other way round).
        for _done in spec:
            merged.pop(_done, None)
        _seed = {k: v for k, v in merged.items()
                 if k not in ("variant_cap", "activity_cap")}
        _apply_filter_spec_to_state(tuple(sorted(_seed.items())), file_hash,
                                    pr)
        # Deliberately NOT consenting to mine here. The re-run re-screens the
        # reduced log: if it now passes both thresholds the gate does not
        # appear and mining just proceeds, and if the *other* condition is
        # still tripped the gate returns to offer that one too.
        st.rerun()

    _quick: List = []
    if _profile.seq_variants > 2500:
        _quick.append((
            f"Keep the 2,000 most frequent variants "
            f"(of {_profile.seq_variants:,})",
            dict(variant_ranks=(1, 2000)),
        ))
    if _profile.activities > 60:
        _quick.append((
            f"Keep the 50 most frequent activities "
            f"(of {_profile.activities:,})",
            dict(activity_ranks=(1, 50)),
        ))
    st.checkbox(
        "Skip replay-based metrics for this log",
        key="auto_metrics_off",
        help="Coverage and traversal counts require replaying the log "
             "against the mined model, which is a second cost on top of "
             "mining. Leave this on for a first look; the metrics can be "
             "turned back on afterwards.",
    )

    # Every way forward on one row, all weighted the same: the reductions
    # are not lesser options than mining as-is, and on a log this size they
    # are usually the better one. A grey secondary button beside a primary
    # would say the opposite.
    _acts = _quick + [(("Mine using my filters"), None)]
    _cols = st.columns(len(_acts))
    for _i, (_label, _spec) in enumerate(_acts):
        _help = ("Apply this to the log filters (Filter the log… in the "
                 "sidebar), then re-check the log." if _spec else
                 "Mine the log as currently filtered — open Filter the log… "
                 "in the sidebar first if you want to reduce it further.")
        # Key on what the button *does*, never on its position. The row's
        # membership changes between renders — once a reduction is applied
        # its button drops out — so an index key silently re-points at a
        # different action, and the click that follows is attributed to
        # whatever now occupies that slot rather than to the button pressed.
        _key = ("gate_mine" if _spec is None
                else "gate_quick_" + "_".join(sorted(_spec)))
        if _cols[_i].button(_label, key=_key, type="primary",
                            width="stretch", help=_help):
            if _spec is None:
                st.session_state["mine_ok_fp"] = _screen_fp
                st.rerun()
            _quick_filter(**_spec)

    if len(_quick) > 1:
        st.caption(
            "Both reductions apply here. Either one re-checks the log "
            "afterwards, so you can apply the second as well before mining.")
    elif _quick:
        st.caption(
            "The reduction appears in **Filter the log…** (sidebar), and "
            "mining starts once the log is under the thresholds.")
    st.stop()

# ---- Replay gate: metrics cost a second pass over the log ------------------
# The model itself is cheap once mined; the replay-based metrics (coverage,
# traversal counts) are a separate pass that on a big log dominates
# everything. Unlike mining, its cost *can* be measured — replay is close
# to linear in cases — so this probes rather than guesses, and only asks
# when the answer is "this will take a while". Most logs finish inside the
# 5s probe and are never interrupted.
# Removing infrequent paths needs the same replay (of the unpruned tree) to
# know how often each branch is walked, so it goes through the same gate. The
# estimate below times that unpruned tree, which is the costly one.
_metrics_wanted = _wants_traversal(overlay_nodes, overlay_edges)
_replay_wanted = _metrics_wanted or bool(prune_spec_wanted)
# What the replay is for, named in the prompts below so a user who only
# asked to remove infrequent paths is not told about "metrics".
_replay_needs = []
if _metrics_wanted:
    _replay_needs.append("the replay-based metrics (coverage, traversal "
                         "counts)")
if prune_spec_wanted:
    _replay_needs.append("the removal of infrequent paths")
_replay_what = " and ".join(_replay_needs)
_replay_what_single = (len(_replay_needs) == 1 and not _metrics_wanted)
_replay_fp = _arg_fingerprint(file_hash, filter_spec, noise_threshold,
                              split_attribute or "")


def _replay_cost() -> Dict[str, Any]:
    """The replay's measured cost: on the whole-log model, or, for a
    split model, per value on that value's own model (#167)."""
    if split_attribute:
        return _replay_estimate_split(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            split_attribute, file_hash)
    return _replay_estimate(log_bytes, log_kind, csv_columns,
                            noise_threshold, filter_spec, file_hash)


_replay_state = st.session_state.get("replay_choice")
_replay_choice = (_replay_state.get("choice")
                  if isinstance(_replay_state, dict)
                  and _replay_state.get("fp") == _replay_fp else None)
# The pre-mining screen's opt-out is a standing "no" until revisited here.
if _replay_choice is None and st.session_state.get("auto_metrics_off"):
    _replay_choice = "drop"
_replay_ok = False

if _replay_wanted:
    if _replay_choice == "go":
        _replay_ok = True
    elif _replay_choice in ("drop", "postpone"):
        # (C) Metrics were switched off, and a metric now needs them. Remind
        # with the estimate rather than silently showing empty counts.
        _est = _replay_cost()
        _c1, _c2 = st.columns([3, 2])
        _c1.info(
            f"{_replay_what[0].upper() + _replay_what[1:]} "
            f"{'is' if _replay_what_single else 'are'} off for this log: "
            f"{'it needs' if _replay_what_single else 'they need'} a replay "
            "of the log on the model, which should take about "
            f"**{_est['estimated_total_s']:.0f}s**.",
            icon=":material/query_stats:")
        if _c2.button("Run the replay now", key="replay_now",
                      width="stretch"):
            st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                 "choice": "go"}
            st.session_state["auto_metrics_off"] = False
            st.rerun()
        if _c2.button("Leave it off", key="replay_leave_off",
                      width="stretch"):
            st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                 "choice": "drop"}
            st.rerun()
    else:
        # (B) Undecided: measure before asking. A completed probe means the
        # real run is about as quick, so it proceeds without interrupting.
        _est = _replay_cost()
        if _est["complete"]:
            _replay_ok = True
            st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                 "choice": "go"}
        else:
            _mins = _est["estimated_total_s"] / 60.0
            _pretty = (f"{_est['estimated_total_s']:.0f} seconds"
                       if _mins < 1.5 else f"about {_mins:.0f} minutes")
            st.warning(
                f"Replaying this log on "
                f"{'the models of the split' if split_attribute else 'the model'}"
                f" is estimated to take **{_pretty}** "
                f"(measured on {_est['sampled_cases']:,} of "
                f"{_est['total_cases']:,} cases). Roughly "
                f"{_est['noise_rate'] * 100:.0f}% of the sampled cases did "
                "not fit the model. The model below is already mined — the "
                f"replay is only needed for {_replay_what}. Time metrics "
                "such as sojourn are read straight from the log and are "
                "computed either way.",
                icon=":material/timer:")
            _b1, _b2, _b3 = st.columns(3)
            if _b1.button("Run the replay", width="stretch",
                          key="replay_go"):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "go"}
                st.rerun()
            if _b2.button("Skip the replay", width="stretch",
                          key="replay_drop",
                          help="Leave out what needs it (the replay-based "
                               "metrics, the removal of infrequent paths). "
                               "The model, scenarios and exports all still "
                               "work."):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "drop"}
                st.rerun()
            if _b3.button("Not now", width="stretch", key="replay_later",
                          help="Skip for the moment. You will be asked "
                               "again when something needs the replay."):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "postpone"}
                st.rerun()

# The pruning actually in force: it needs the replay. A split model and the
# Family / Compare models are pruned too, each from its own cases.
prune_spec: Tuple = prune_spec_wanted if _replay_ok else ()

# ---- Custom decomposition window (#193) --------------------------------------
# Drawn here, before mining, so a mining failure cannot keep it shut; its
# preview cuts the same (cached) tree the Model view mines.
if st.session_state.pop("_decomp_requested", False):
    try:
        _, _decomp_tree = _model_tree(log_bytes, log_kind, csv_columns,
                                      noise_threshold, filter_spec,
                                      file_hash, prune_spec)
    except Exception:
        _decomp_tree = None
    _decomp_window(_decomp_tree, bool(split_attribute))

# ---- Mine UCM (for Model tab) ----------------------------------------------
# The status box shows the phases while they run. Once mining is done it
# says only "Done." and costs a line above every view (#269): it is
# cleared. A failure leaves it, with the error below.
_mine_status_slot = st.empty()
try:
    with _mine_status_slot.status("Mining UCM...", expanded=True) as status:
        if (prune_spec and not split_attribute
                and st.session_state.get("_prune_warm_fp") != _replay_fp):
            # The unpruned tree's replay, with progress: _pruned_tree needs
            # it and, being cached, cannot report progress itself. Once per
            # log + filter + noise threshold in a session, not on every
            # rerun: even as a cache hit this call unpickles the whole parse
            # table, which grows with the log, only to throw it away.
            status.update(label="Replaying the log to measure each path...")
            _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                         filter_spec, file_hash,
                         _progress=_ProgressUI(status), prune_spec=())
            st.session_state["_prune_warm_fp"] = _replay_fp
        # The replay table is shared with the Scenarios view: both need
        # the same parses, and on a big log that is the dominant cost.
        # Built only when something will actually consume it.
        _shared_parses = (
            _parse_table(log_bytes, log_kind, csv_columns, noise_threshold,
                         filter_spec, file_hash,
                         _progress=_ProgressUI(status),
                         prune_spec=prune_spec)
            if _replay_ok and _metrics_wanted and not split_attribute
            else None
        )
        if split_attribute:
            # The split miner replays whenever a replay-based metric is
            # asked for; with the replay declined, they are not asked for.
            _split_nodes, _split_edges = (
                (overlay_nodes, overlay_edges) if _replay_ok
                else _without_traversal(overlay_nodes, overlay_edges))
            mined = _mine_split(
                log_bytes, log_kind, csv_columns, split_attribute,
                decomposition_spec, resource_attribute,
                effective_min_support, noise_threshold,
                _split_nodes, _split_edges,
                file_hash, filter_spec,
                _status=status,
                _progress=_ProgressUI(status),
                prune_spec=prune_spec,
                cost_columns=cost_columns,
                calendar_json=clock_calendar_json,
            )
        else:
            mined = _mine(
                log_bytes, log_kind, csv_columns,
                decomposition_spec, resource_attribute,
                effective_min_support, noise_threshold,
                overlay_nodes, overlay_edges,
                file_hash, filter_spec,
                compute_traversal=_replay_ok,
                _status=status,
                _parses=_shared_parses,
                _progress=_ProgressUI(status),
                prune_spec=prune_spec,
                cost_columns=cost_columns,
                calendar_json=clock_calendar_json,
            )
        status.update(label="Done.", state="complete")
    _mine_status_slot.empty()
except Exception as exc:
    st.error(f"Mining failed: {type(exc).__name__}: {exc}")
    with st.expander("Show technical details"):
        st.code(traceback.format_exc(), language="text")
    st.stop()

# ---- Family staleness, hoisted out of the Family view ----------------------
# V3 rendered every tab body on every rerun, so the Family tab's
# staleness check ran even while you were looking at Compare. V4 renders
# one view at a time, so the half of that check which depends on
# always-rendered sidebar settings has to run out here — otherwise
# changing the noise threshold while on Compare would leave it showing a
# family mined with the old one.
#
# Only that half: the family-specific settings (attributes, min cases,
# bins) live inside the Family view and cannot change while you are
# elsewhere, so the Family view keeps its own full-fingerprint check.
# ``family_fp`` is deliberately left in place — the Family view compares
# against it to tell "settings changed, re-mine" apart from "nothing
# mined yet".
_family_base_fp = _arg_fingerprint(
    file_hash, log_kind, csv_columns, noise_threshold, decomposition_spec,
    resource_attribute, effective_min_support, overlay_nodes, overlay_edges,
    filter_spec,
    # The replay decision changes what a family contains (per-cell traversal
    # counts present or absent), so a family mined under the old answer must
    # not read as fresh after the answer changes.
    _replay_ok,
    # Every cell is pruned with the sidebar's Infrequent paths settings.
    prune_spec,
)
if st.session_state.get("family_base_fp") not in (None, _family_base_fp):
    st.session_state.pop("family_result", None)
st.session_state["family_base_fp"] = _family_base_fp

# ---- The log card and the view bar (V7, #187) ------------------------------
_n_attrs = 0
try:
    _n_attrs = len(_detect_family_attributes(
        log_bytes, log_kind, csv_columns, filter_spec, file_hash))
except Exception:
    # Attribute detection is best-effort context for the log card; a log
    # without usable case attributes is normal, and a failure here must
    # never stop the app from rendering.
    pass
# Active filters, not counting a rename (it changes names, not cases).
_n_filters = len([_p for _p in _filter_summary(
    tuple((k, v) for k, v in filter_spec if k != "rename_map")).split(", ")
    if _p])
_chips = f'<span class="pm-log__chip">{_html_escape_min(log_kind.upper())}</span>'
if resource_attribute:
    if _log_cols is None or _performer_in_log(resource_attribute, _log_cols):
        _chips += (f'<span class="pm-log__chip">'
                   f'{_html_escape_min(resource_attribute)} ✓</span>')
    else:
        _chips += ('<span class="pm-log__chip pm-log__chip--flt" title="No '
                   'event carries this attribute, so the map has no '
                   'performers: pick another in Log columns &amp; costs…">'
                   f'{_html_escape_min(resource_attribute)} ✗</span>')
_chips += (f'<span class="pm-log__chip pm-log__chip--n">{_n_attrs} case '
           f'attr{"s" if _n_attrs != 1 else ""}</span>')
if dict(filter_spec).get("pseudonymise"):
    _chips += ('<span class="pm-log__chip pm-log__chip--flt" title="Case IDs, '
               'people and chosen attributes show as pseudonyms (Filter the '
               'log… › Privacy)">pseudonymised</span>')
if _n_filters:
    _chips += (f'<span class="pm-log__chip pm-log__chip--flt">{_n_filters} '
               f'filter{"s" if _n_filters != 1 else ""} on</span>')
_rail_card.markdown(
    f'<div class="pm-log">'
    f'<div class="pm-log__name">{_html_escape_min(log_name)}</div>'
    f'<div class="pm-log__meta">{mined["n_cases"]:,} cases &nbsp;·&nbsp; '
    f'{mined["n_events"]:,} events &nbsp;·&nbsp; '
    f'{mined["n_activities"]:,} activities</div>'
    f'<div class="pm-log__chips">{_chips}</div>'
    f'</div>',
    unsafe_allow_html=True,
)

# A view switch requested from elsewhere in the page (Pin to a dashboard,
# an Export menu entry) arrives as `goto_view`, set on the previous run.
_views.apply_request(st.session_state)
def _guide_button(layout: str) -> None:
    """🧭 Next steps, as the view bar's last group (#194)."""
    with st.container(horizontal=True, gap="small",
                      key=f"guide_pair_{layout}"):
        st.button("Next steps", icon="🧭", key=f"guide_btn_{layout}",
                  width="stretch" if layout == "narrow" else "content",
                  on_click=lambda: st.session_state.update(
                      _guide_requested=True, _guide_stage="now"),
                  help="What to try next, from this log and what you have "
                       "done so far. Suggests only: nothing changes until "
                       "you click.")
        _tut_button(layout)


# The tutorial (#293): check the running mission before the bar is drawn,
# so its button counts a mission completed by this run.
# What the script holds here, for the facts of the tutorial and of Next
# steps (#317): said once, by name, rather than read from the script's
# globals wherever a fact is computed. The dashboards are gathered further
# down, after the view bar; the record is completed there.
_run_here = _guide.Run(
    log_bytes=log_bytes, log_kind=log_kind, csv_columns=csv_columns,
    log_hash=file_hash, log_name=log_name, filter_spec=filter_spec,
    mined=mined, noise_threshold=noise_threshold, prune_spec=prune_spec,
    resource_attribute=resource_attribute, cost_columns=cost_columns,
    cost_candidates=tuple(_cost_detected or ()),
    clock_calendar_json=clock_calendar_json,
    split_attribute=split_attribute, overlay_heatmap=overlay_heatmap,
    notation=notation)
try:
    _tut_tick(_tut_facts(_run_here))
except Exception:  # the tutorial must never break the app
    pass
with _viewbar_slot:
    _view = _views.render_bar(guide=_guide_button)
st.session_state.setdefault("_guide_views_seen", set()).add(_view)

with st.sidebar:
    # ---- The project: the whole session's settings (docs/sessions.md) -----
    # Gathered on every run (the drift guards read this gather), into the
    # registry-validated config; the Save… window (#189) offers it as files.
    # The dashboards snapshot is produced by the bridge in the main area (always
    # mounted); the Save UI just reads it.
    _dash_snapshot = (st.session_state.get("dashboards_snapshot")
                      if _BRIDGE_OK else None)
    _run_here = _run_here._replace(dash_snapshot=_dash_snapshot)
    _proj_doc = _proj_error = None
    try:
        # Every parameter bound to one widget in the registry is read
        # generically (live key, sticky mirror, pending restore slot; #174);
        # the dict below is the custom remainder.
        _proj_values = {
            **_sessions.gather_bound(
                st.session_state, st.session_state.get("_project_restore")),
            "decomposition": decomposition_spec,
            # What the controls ask for, not what is in force: a replay the
            # user declined must not erase the setting from the project.
            "prune_min_cases": int(prune_spec_wanted[0]
                                   if prune_spec_wanted else 0),
            "prune_min_share": float(prune_spec_wanted[1]
                                     if prune_spec_wanted else 0.0),
            # The checkbox itself, so it survives both thresholds at 0.
            "prune_drop_cases": bool(_prune_drop),
            "resource_attribute": resource_attribute,
            # Mined this session (a flag keyed by the log).
            "handover_mined": bool(st.session_state.get(
                _handover_flag(file_hash))),
            # The cost columns as chosen (an empty list is "none").
            "cost_columns": list(log_cost_columns),
            # The picks, not the replay-off fallbacks — see the comment at
            # the opt-out checkbox.
            "overlay_nodes": list(overlay_nodes_picked),
            "overlay_edges": list(overlay_edges_picked),
            "overlay_replay": bool(replay_enabled),
            "overlay_heatmap": bool(overlay_heatmap),
            "overlay_heatmap_scope": overlay_heat_scope,
            "overlay_heat_palette": _heat_palette_now(),
            "filter_spec": filter_spec_saved,
            "csv_columns": list(csv_columns) if csv_columns else None,
            "family_attrs": list(st.session_state.get("cfg_family_attrs", [])),
            "family_include_values": st.session_state.get(
                "cfg_family_include_values"),
            "family_dedup": bool(st.session_state.get(
                "cfg_family_dedup", False)),
        }
        # A sample only if it IS the sample: same name and same bytes. An
        # upload that happens to share a sample's file name stays an upload
        # (a settings-only resume would otherwise attach the sample).
        _proj_source = ("sample"
                        if any(p.name == log_name
                               and _sample_fingerprint(
                                   str(p), p.stat().st_mtime) == file_hash
                               for p in samples)
                        else "upload")
        _proj_doc = _sessions.ProjectDoc(
            log=_sessions.LogRef(
                source=_proj_source, name=log_name, kind=log_kind,
                sha256=file_hash,
                csv_columns=list(csv_columns) if csv_columns else None),
            config=_sessions.collect(_proj_values),
            dashboards=_dash_snapshot,
            # The tutorial's progress is added in the Save… window, and
            # only when its box is ticked (#299).
            app_version=_version)
    except Exception as _proj_exc:  # never let this break the rail
        _proj_error = _proj_exc
    _save_ctx.update(filter_spec=filter_spec, csv_columns=csv_columns,
                     dropped=tuple(mined.get("dropped_case_ids") or ()))
    _save_asked = st.session_state.pop("_save_requested", False)
    if st.session_state.get("_guide_requested") and not _save_asked:
        # Next steps is opened just below, in this run: a Save… window
        # that is only being kept open gives way to it (Streamlit shows
        # one window at a time, and the second call raises).
        st.session_state.pop(_SAVE_OPEN, None)
    if _save_asked or st.session_state.get(_SAVE_OPEN):
        if _proj_doc is None:
            st.session_state.pop(_SAVE_OPEN, None)
            st.warning(f"Project save unavailable: {_proj_error}")
        else:
            _save_dialog(_proj_doc, _dash_snapshot, requested=_save_asked)
    # 🧭 Next steps (#194): the project's fingerprint says what is unsaved.
    try:
        st.session_state["_guide_cfg_fp"] = _arg_fingerprint(
            _json.dumps(_proj_doc.config, sort_keys=True, default=str)
            if _proj_doc is not None else "")
    except Exception:
        pass
    if st.session_state.pop("_guide_requested", False):
        st.session_state.pop("_tut_requested", None)
        _guide_dialog(_guide_facts(_run_here), _view)
    elif st.session_state.pop("_tut_requested", False) and not (
            _save_asked or st.session_state.get(_SAVE_OPEN)):
        _tut_dialog(_tut_facts(_run_here))

# ---- Views -----------------------------------------------------------------
# What a view is for sits behind the "?" of its first line (#269): as a
# paragraph under the heading it pushed the Model view's diagram off the
# first screen.
_VIEW_ABOUT = {
    "Model": (
        "Inductive-mine a Use Case Map (UCM) from the loaded event log, "
        "preview it in UCM or BPMN notation (click a stub to navigate its "
        "sub-maps), and download the vector SVG, a raster PNG, or the "
        "jUCMNav `.jucm`. Synthesize executable scenarios and mine "
        "attribute-partitioned model families in the other views. "
        f"{_version_text} — by [Daniel Amyot](https://damyot.github.io/), "
        "University of Ottawa, Canada."),
}
st.markdown(
    f'<div class="pm-viewhead">{_view}</div>', unsafe_allow_html=True,
)
# 🧭 Next steps (#194): this run's facts — read by the window, by the
# panel under each view's title and by the panels in the windows (on the
# next run, since those are drawn before this point).
try:
    st.session_state["_guide_facts_last"] = _guide_facts(_run_here)
    st.session_state["_guide_facts_for"] = _run_here.population
except Exception:
    pass
# The tutorial's mission, when one is running (#296): above the view.
try:
    _tut_strip(st.session_state.get("_tut_facts_last") or {})
except Exception:  # the tutorial must never break a view
    pass
_guide_inline(_view, here=_view)

# ===== Model view ==========================================================
if _view == "Model":
    # Activities / cases / events read "selected / total" when a log filter
    # is active (so the effect of a filter is visible at a glance), and just
    # the count otherwise. Notation and decomposition are in the diagram
    # caption below, so the row now spends its width on these counts.
    def _now_total(now: int, idx: int) -> str:
        if _filter_totals is not None:
            return f"{now:,} / {_filter_totals[idx]:,}"
        return f"{now:,}"

    # Sequence variants stay on the row after mining. They are the number
    # that explains the cost the screen warned about, so dropping them the
    # moment mining finishes hides the one figure a user would check when
    # deciding whether to filter and re-mine. Cached, so this is free.
    _post_profile, _ = _screen_log(log_bytes, log_kind, csv_columns,
                                   filter_spec, file_hash)

    # One compact line (V7, #197): the counts that matter, so the diagram
    # starts higher on the page. Activities / cases / events read
    # "selected / total" when a log filter is active; variants are what
    # drives mining cost.
    st.markdown(
        f"**{_now_total(mined['n_activities'], 0)}** activities · "
        f"**{_now_total(mined['n_cases'], 1)}** cases · "
        f"**{_now_total(mined['n_events'], 2)}** events · "
        f"**{_post_profile.seq_variants:,}** variants · "
        f"**{mined['n_maps']}** map{'s' if mined['n_maps'] != 1 else ''} · "
        f"**{mined['n_nodes']}** nodes",
        help=_VIEW_ABOUT["Model"] + "\n\n"
             "**The counts.** Selected / total when a log filter is active. "
             "Variants are the distinct activity sequences in the log being "
             "mined — what drives mining cost; filter the log to bring them "
             "down.")

    # Every count above is only as good as the column mapping, and a wrong
    # mapping yields plausible numbers rather than an error — so keep the
    # mapping visible here, not only on the pre-mining screen.
    if log_kind in _TABLE_KINDS and csv_columns:
        st.caption(
            f"Read from — case: `{csv_columns[0]}` · "
            f"activity: `{csv_columns[1]}` · timestamp: `{csv_columns[2]}`"
            f"{_csv_start_caption(csv_columns, _late)}."
        )

    # The cost picture from the log's own cost columns: what each performer
    # (component) costs, beside the overlay's per-activity cost_* metrics.
    if cost_columns and resource_attribute.strip() and not split_attribute:
        _cost_attr = (resource_attribute.replace(",", " ").split() or [""])[0]
        try:
            _cost_rows = _cost_by_performer(
                log_bytes, log_kind, csv_columns, filter_spec, file_hash,
                cost_columns, _cost_attr)
        except Exception:
            _cost_rows = {}
        if _cost_rows:
            _cost_total = sum(v["total"] for v in _cost_rows.values())
            # The summary line names the top performers, so the collapsed
            # section already answers "who costs most" (#197).
            _cost_top = sorted(_cost_rows.items(),
                               key=lambda kv: -kv[1]["total"])[:2]
            _cost_top_txt = ", ".join(
                f"{k} {v['share']:.0%}" for k, v in _cost_top)
            with st.expander(
                    f"Costs by performer — {_cost_total:,.2f}"
                    f"{' ' + currency if currency else ''} in all"
                    + (f" · top: {_cost_top_txt}" if _cost_top_txt else ""),
                    expanded=False, icon=":material/payments:"):
                st.caption(
                    f"The sum of `{'`, `'.join(cost_columns)}` per event, by "
                    f"`{_cost_attr}`. Share = the performer's part of the "
                    "log's total cost; the per-event figures are the mean, "
                    "median and P90 cost of one execution.")
                _cost_df = pd.DataFrame([
                    {"Performer": k, "Total": v["total"], "Share": v["share"],
                     "Events": v["n"], "Cases": v["cases"],
                     "Mean per event": v["mean"], "Median": v["median"],
                     "P90": v["p90"]}
                    for k, v in sorted(_cost_rows.items(),
                                       key=lambda kv: -kv[1]["total"])])
                st.dataframe(
                    _cost_df.style.format({
                        "Total": "{:,.2f}", "Mean per event": "{:,.2f}",
                        "Median": "{:,.2f}", "P90": "{:,.2f}",
                        "Share": "{:.1%}"}),
                    hide_index=True, width="stretch",
                    height=min(400, 38 + 35 * len(_cost_df)))

    # What the replay-based counts describe. Shown right under the counts
    # they qualify, so the coverage is read together with the numbers.
    _split_info = mined.get("split")
    if _split_info:
        st.caption(
            f"Split by `{_split_info['attribute']}`: "
            f"{_split_info['values']:,} values, one model each, mined from "
            "its own cases. The root map has one stub per value, with its "
            "number of cases; click a stub to open that value's model. "
            f"Largest map: {_split_info['largest_map']:,} elements. "
            "Change it under **Decomposition** in the sidebar.")
    _fit_note(mined.get("fit"))
    _prune_note(mined.get("prune"))
    if prune_spec_wanted and not prune_spec:
        st.caption(
            ":material/content_cut: **Infrequent paths** are not removed "
            "while the replay is off: finding them needs the replay "
            "offered above.")

    # ---- Toolbar (V7, #197): notation, height, then Export ▾ and Pin -------
    # Above the diagram, in one row. The Export and Pin menus are filled
    # further down, once the SVG exists; Streamlit lets a later block write
    # into a column created here. Zoom and Fit stay inside the viewer, on
    # the diagram itself: the viewer is a one-way iframe, so a Streamlit
    # button there would cost a rerun per click.
    # In a keyed container, so the CSS above can drop the buttons' words
    # (keeping their icons) when the toolbar is narrow.
    _tb_not, _tb_height, _tb_gap, _tb_export, _tb_pin = st.container(
        key="model_toolbar").columns(
        [2.4, 1.3, 1.7, 1.4, 1.2], vertical_alignment="center")
    # The diagram window's height: sticky, so it survives a visit to
    # another view (a display preference, not saved in projects).
    _sticky("model_svg_height", lambda: 620)
    with _tb_height.popover("Height", icon=":material/height:",
                            width="stretch", help="Diagram height"):
        st.slider(
            "Diagram height (px)", min_value=320, max_value=1600, step=40,
            key="model_svg_height",
            help="Make the diagram window taller or shorter.")
    _sticky_save("model_svg_height")
    # Not keyed to cfg_notation: a main-area radio bound to a key that was
    # seeded before it first rendered came up on its first option (UCM)
    # instead of the seeded BPMN. It shows the committed value and commits a
    # change itself (one extra, cached rerun).
    _not_opts = ["UCM", "BPMN"]
    _not_pick = _tb_not.radio(
        "Notation", options=_not_opts, index=_not_opts.index(notation),
        key=f"model_notation_{notation}", horizontal=True,
        label_visibility="collapsed",
        help="Draw the model as a Use Case Map or in BPMN. The Family, "
             "Compare and Scenarios views use the same choice.")
    if _not_pick != notation:
        st.session_state["cfg_notation"] = _not_pick
        _sticky_save("cfg_notation")
        st.rerun()

    # SVG is the default on-screen render: vector, crisp at any zoom, with
    # selectable text, and cheap (0.1–0.4 s even for a decomposed stack).
    # PNG is no longer rendered proactively — it is a download prepared on
    # demand below.
    # Heat-map render settings, shared by the SVG (on-screen + download) and
    # the PNG so all three agree. Only drives anything when the checkbox is on
    # and the relevant overlay layer has a metric.
    _heat_kwargs = _model_heat_kwargs()
    _heat_tag = (
        f"h{int(bool(overlay_heatmap))}g{int(bool(overlay_heatmap_global))}"
        f"{_heat_kwargs['node_metric'] or ''}{_heat_kwargs['edge_metric'] or ''}"
    )
    try:
        with st.spinner(f"Rendering {notation} diagram..."):
            _svg = _render_svg_cached(mined["jucm"], style, currency=currency,
                                      **_heat_kwargs)
        _svg_err = None
    except Exception as _exc:
        _svg = None
        _svg_err = f"{type(_exc).__name__}: {_exc}"

    if _svg is not None:
        _svg_viewer(_svg, height=int(st.session_state["model_svg_height"]),
                    resizable=False,
                    label=(f"{notation} process model of {log_name}: "
                           f"{mined['n_activities']} activities, "
                           f"{mined['n_maps']} map"
                           f"{'s' if mined['n_maps'] != 1 else ''}"))
        _heat_caption = ""
        if overlay_heatmap and (overlay_nodes or overlay_edges):
            _heat_bits = []
            if overlay_nodes:
                _heat_bits.append(f"activities by **{overlay_nodes[0]}**")
            if overlay_edges:
                _heat_bits.append(f"edges by **{overlay_edges[0]}**")
            _heat_caption = (
                " Heat-map on: " + " and ".join(_heat_bits)
                + (" (whole-model scale; " if overlay_heatmap_global
                   else " (per-diagram scale; ")
                + _heat_colour_words(
                    overlay_nodes[0] if overlay_nodes else None,
                    overlay_edges[0] if overlay_edges else None)
                + ", darker/thicker = higher)."
            )
        # Name the measure. A number on a diagram is ambiguous until you
        # say what it counts, and "cases walking this path" reads very
        # differently from "times these two events were adjacent".
        _count_caption = ""
        if _wants_traversal(overlay_nodes, overlay_edges):
            _count_caption = (
                " Counts = **cases walking this path**, replayed on the "
                "model."
            )
        elif not replay_enabled:
            _count_caption = (
                " **Replay is off**, so these are observed event and "
                "directly-follows counts — cheap, but they do not add up "
                "where the model has parallel branches or silent skips. "
                "Re-enable *Replay the log for traversal counts* for "
                "numbers that conserve."
            )
        elif "frequency" in overlay_edges:
            _count_caption = (
                " Edge counts = **directly-follows** pairs (how often the "
                "two activities were adjacent in a trace), which under "
                "concurrency is smaller than the flow — switch the edge "
                "metric to `traversal_frequency` for counts that add up."
            )
        st.caption(
            f"Mined model ({notation}, "
            f"decomposition={decomposition_preset}) — vector SVG; "
            "Ctrl + scroll (or pinch, or the − / + buttons) to zoom, drag "
            "to pan; Fit resets. Export it as SVG, PNG, .jucm or BPMN "
            "from the toolbar above." + _count_caption + _heat_caption
            + ((" Times are **working time** (work-h) of the business "
                "calendar: " + _costwin.describe_calendar(
                    st.session_state.get(_CAL_KEY)) + ".")
               if clock == "working" else "")
        )
    else:
        # SVG failed for some reason — fall back to a PNG so the model is
        # still visible, and say why.
        try:
            _png_fallback = _render_cached(mined["jucm"], style, **_heat_kwargs)
            st.markdown(
                f'<img src="data:image/png;base64,'
                f'{base64.b64encode(_png_fallback).decode("ascii")}" '
                f'width="{_DISPLAY_WIDTH_PX}" '
                f'style="max-width:100%; height:auto; cursor: zoom-in;" '
                f'data-opentab="1" alt="Mined {notation} model" />',
                unsafe_allow_html=True,
            )
            st.caption(f"SVG render failed ({_svg_err}); showing PNG.")
        except Exception as exc:
            st.error(f"Render failed: {type(exc).__name__}: {exc}")
            with st.expander("Show technical details"):
                st.code(traceback.format_exc(), language="text")
            st.stop()

    _svg_ok = _svg is not None
    # Every download in one Export menu, in the toolbar above the diagram.
    # A "Prepare…" press reruns the app, which closes the menu; reopening it
    # shows the ready download.
    _exp_pop = _tb_export.popover("Export", icon=":material/download:",
                                  width="stretch",
                                  help="Export the map (SVG, PNG, .jucm, "
                                       "BPMN)")
    d1 = d2 = d3 = d4 = _exp_pop

    # Download SVG.
    d1.download_button(
        "Download SVG",
        data=_svg.encode("utf-8") if _svg_ok else b"",
        file_name=_safe_download_name(Path(log_name).stem, ".svg"),
        mime="image/svg+xml",
        disabled=not _svg_ok,
        key="model_svg_download", width="stretch",
        help="Vector — crisp at any zoom, with selectable text.",
    )

    # Download PNG — rendered ONLY when asked, since SVG is the default
    # display. First press renders (with a spinner) and stashes it; the
    # button then becomes the actual download. Keyed by model + notation
    # so switching either re-arms it.
    _png_key = f"model_png::{file_hash}::{style}::{_heat_tag}"
    with d2:
        if _png_key in st.session_state:
            st.download_button(
                "Download PNG", data=st.session_state[_png_key],
                file_name=_safe_download_name(Path(log_name).stem, ".png"),
                mime="image/png", key="model_png_download", width="stretch",
            )
        elif st.button("Prepare PNG…", key="model_png_prepare", width="stretch",
                       help="Render a raster PNG to download (SVG is the "
                            "default; PNG is generated only when you ask)."):
            with st.spinner(f"Rendering {notation} PNG..."):
                try:
                    st.session_state[_png_key] = _render_cached(
                        mined["jucm"], style, **_heat_kwargs)
                except Exception as exc:
                    st.warning(f"PNG render failed: {exc}")
            st.rerun()

    d3.download_button(
        "Download .jucm (no scenarios)", data=mined["jucm"],
        file_name=_safe_download_name(Path(log_name).stem, ".jucm"),
        mime="application/xml", width="stretch",
    )
    # With scenarios: they are synthesised in the Scenarios view, with its
    # own settings, and downloaded there — this only takes you to it (a
    # result kept from an earlier run may not match today's settings, so
    # it is not offered here).
    if d3.button(".jucm with scenarios…", key="model_jucm_scn",
                 icon=":material/arrow_forward:", width="stretch",
                 help="Opens the Scenarios view, where the scenarios are "
                      "synthesised and the .jucm with them is "
                      "downloaded."):
        st.session_state["goto_view"] = "Scenarios"
        st.rerun()
    # BPMN 2.0 — built on request (a press, then the download), keyed like
    # the PNG so a heat-map or model change re-arms it.
    _bpmn_key = f"model_bpmn::{file_hash}::{_heat_tag}"
    with d4:
        if _bpmn_key in st.session_state:
            st.download_button(
                "Download BPMN", data=st.session_state[_bpmn_key],
                file_name=_safe_download_name(Path(log_name).stem, ".bpmn"),
                mime="application/xml", key="model_bpmn_download", width="stretch",
                help="Standard BPMN 2.0 XML with diagram interchange — "
                     "opens in bpmn.io, Camunda Modeler or pm4py. Composite "
                     "activities are collapsed sub-processes: drill into "
                     "them in the viewer. Components become lanes, so the "
                     "maps are laid out in horizontal swim-lanes (the "
                     "on-screen picture may differ). Carries the active "
                     "heat-map as colours.",
            )
        elif st.button("Prepare BPMN…", key="model_bpmn_prepare", width="stretch",
                       help="Export the model as a standard BPMN 2.0 file "
                            "(components as lanes, composite activities as "
                            "drill-down sub-processes, heat-map as "
                            "colours)."):
            with st.spinner("Exporting BPMN 2.0..."):
                try:
                    st.session_state[_bpmn_key] = _bpmn_cached(
                        mined["jucm"], **{k: v for k, v in _heat_kwargs.items()
                                          if k != "heat_palette"})
                except Exception as exc:
                    st.warning(f"BPMN export failed: {exc}")
            st.rerun()
    with _tb_pin.popover("Pin", icon=":material/dashboard:",
                         width="stretch", help="Pin the map to a dashboard"):
        st.caption(
            "Adds the model to the Dashboards view as a widget. The pin "
            "is live: it renders whatever the model currently is, so it "
            "follows a re-mine rather than freezing today's picture."
        )
        # Default name carries the active filters, so a pinned filtered
        # model is not mistaken for the full one on the dashboard. Keyed on
        # the filter config so the default refreshes when the filters change
        # (a manual edit still sticks for a given filter config).
        _pin_default = f"Mined model — {Path(log_name).stem}"
        _pin_fsum = _filter_summary(filter_spec)
        if _pin_fsum:
            _pin_default += f" (filtered: {_pin_fsum})"
        _pin_title = st.text_input(
            "Widget title", value=_pin_default,
            key=f"pin_title_{_arg_fingerprint(filter_spec)}",
        )
        _pin_target = _pin_target_picker("pin_target_model", "Process model")
        if st.button("Pin ▦", type="primary", key="pin_go"):
            # The island cannot be reached directly — the iframe embedding
            # is one-way — so the request travels in its config on the next
            # rerun. The id must be fresh per click: the config is re-sent
            # on every rerun, and the island skips ids it has applied.
            st.session_state["pending_pin"] = {
                "id": uuid.uuid4().hex,
                "spec": {
                    "id": f"pin-{uuid.uuid4().hex[:8]}",
                    "title": _pin_title or "Mined model",
                    # A model widget carries no measurement of its own;
                    # the metric is required by the spec shape, and the
                    # renderer short-circuits before computing it.
                    "metric": "duration",
                    "viz": "model",
                },
                "dashboard": _pin_target,
            }
            st.session_state["goto_view"] = "Dashboards"
            st.rerun()

    # ---- Hand-over of work: moved to the Organisation view (#198) --------
    st.markdown("**Hand-over of work**")
    _org_c1, _org_c2 = st.columns([3, 1], vertical_alignment="center")
    _org_c1.caption(
        "Who hands work to whom, the hand-over network and each "
        "performer's profile are in the **Organisation** view.")
    if _org_c2.button("Organisation", icon=":material/apartment:",
                      key="goto_org", width="stretch"):
        st.session_state["goto_view"] = "Organisation"
        st.rerun()

#: The Scenarios view's tabs (V7, #200), and the label of each by name.
_SCENARIO_TABS = (":material/movie: Scenarios", ":material/alt_route: Conditions",
                  ":material/play_circle: Simulation")
_SCENARIO_TAB_BY_NAME = {t.split(": ", 1)[1]: t for t in _SCENARIO_TABS}
#: Green / orange frames for an A / B pair of pickers (the colours of
#: scenario_coverage.COLOR_A / COLOR_B, lightened on a dark theme).
_AB_PICK_CSS = (
    "<style>"
    ".st-key-{a} [data-baseweb='select'] > div {{ border: 2px solid #145a32; }}"
    ".st-key-{b} [data-baseweb='select'] > div {{ border: 2px solid #c2680a; }}"
    ".st-key-{a} label p {{ color: var(--pm-a, #145a32); font-weight: 600; }}"
    ".st-key-{b} label p {{ color: var(--pm-b, #c2680a); font-weight: 600; }}"
    "</style>")


def _sim_selection(synth_fp, ucm):
    """The scenarios the Simulation tab has selected, read from any tab.

    The Export menu cuts its filtered log to them; the tab may be closed
    this run, so the sticky mirrors are read, clamped to the scenarios this
    synthesis produced."""
    res, err = _simulate_scenarios(synth_fp, ucm)
    if err or not res:
        return ()
    names = [r.scenario for r in res]
    if _sticky_get("sim_mode", "coverage") == "coverage":
        picks = _sticky_get("sim_cov_picks", names[:1]) or []
        return tuple(n for n in picks if n in names)
    a = _sticky_get("sim_a", names[0])
    b = _sticky_get("sim_b", names[min(1, len(names) - 1)])
    return (a, b) if a in names and b in names else ()


# ===== Scenarios view =====================================================
if _view == "Scenarios":
    st.subheader("Synthesize executable scenarios")
    if split_attribute:
        st.info(
            f"The Model view is split by `{split_attribute}`. Scenarios are "
            "synthesized on the **single** model of the whole log, not on "
            "the split one. To get scenarios for one value, filter the log "
            "to it (**Filter the log…** in the sidebar).",
            icon=":material/call_split:")
    st.caption(
        "Executable scenarios synthesized from the log's variants. "
        "**Scenarios** lists them, **Conditions** shows the guards mined "
        "per OR-fork, and **Simulation** runs them on the model; "
        "**Export** has the files."
    )

    # Detect sklearn so we can grey out data-driven cleanly.
    try:
        import sklearn  # noqa: F401
        _has_sklearn = True
    except ImportError:
        _has_sklearn = False

    cfg_left, cfg_right = st.columns([2, 1])
    with cfg_left:
        if _has_sklearn:
            strategy_opts = ["variant", "data-driven"]
            strategy_help = (
                "**variant**: lossless — each scenario replays its "
                "variant exactly. "
                "**data-driven**: mine a DecisionTreeClassifier per "
                "outside-loop XOR over case attributes; arc "
                "conditions become business-readable rules."
            )
        else:
            strategy_opts = ["variant"]
            strategy_help = (
                "**variant**: lossless. **data-driven** requires "
                "`scikit-learn` (not installed in this environment)."
            )
        # Clamped as well as seeded: a project saved with "data-driven"
        # loads on a machine without scikit-learn, where that option is not
        # offered, and Streamlit would raise rather than fall back.
        _seed_choice("cond_strategy", strategy_opts, strategy_opts[0])
        condition_strategy = st.radio(
            "Condition strategy",
            options=strategy_opts,
            help=strategy_help,
            horizontal=True,
            key="cond_strategy",
        )
        group_name = st.text_input(
            "Scenario group name",
            value=_rv("cfg_group_name", "MinedScenarios"),
            key="cfg_group_name",
            help="Becomes the <scenarioGroups name=…> attribute in the .jucm.",
        )
    with cfg_right:
        max_loop_iterations = st.slider(
            "max_loop_iterations", min_value=1, max_value=10,
            value=_rv("cfg_scn_max_loop", 2), step=1, key="cfg_scn_max_loop",
            help=(
                "Per-variant cap on the loop counter initialisation "
                "value. Default 2 keeps scenarios short to step through "
                "in jUCMNav even when the underlying trace ran the "
                "loop dozens of times."
            ),
        )
        decision_tree_max_depth = st.slider(
            "decision_tree_max_depth", min_value=1, max_value=6,
            value=_rv("cfg_scn_dt_depth", 3), step=1, key="cfg_scn_dt_depth",
            disabled=(condition_strategy != "data-driven"),
            help=(
                "Per-OR-fork DecisionTreeClassifier max depth. Higher "
                "captures more nuance at the cost of less readable "
                "expressions. Used only in data-driven mode."
            ),
        )

    # The run button and the Export menu share a row above the tabs; the
    # menu is filled at the end of the view, once the Simulation tab has
    # settled the selection its filtered log is cut to.
    _scn_run_c, _scn_exp_c = st.columns([3, 1], vertical_alignment="bottom")
    run = _scn_run_c.button(
        "Synthesize scenarios", type="primary", key="run_synth",
    )

    # Re-show cached results across reruns by stashing the synthesis
    # arg fingerprint and the result dict in session_state. CRITICAL:
    # the displayed result and the download bytes must always reflect
    # the CURRENT widget state. If the user changes the strategy
    # radio (or any other input) after a run, we must invalidate the
    # stashed result rather than show last run's bytes under a
    # download button labelled with the new strategy. (Previous bug:
    # data-driven download was serving the cached variant-driven
    # bytes because the result was kept and the filename was rebuilt
    # from the new radio value.)
    _synth_fp = _arg_fingerprint(
        file_hash, log_kind, csv_columns, noise_threshold,
        condition_strategy, max_loop_iterations,
        decision_tree_max_depth, group_name,
        decomposition_spec, resource_attribute,
        effective_min_support, filter_spec, prune_spec,
    )

    stashed_fp = st.session_state.get("synth_fp")
    params_changed = stashed_fp is not None and stashed_fp != _synth_fp
    if params_changed and not run:
        # Drop the stale result so the rest of the tab falls back to
        # the "configure + click" state.
        st.session_state.pop("synth_fp", None)
        st.session_state.pop("synth_result", None)

    if run:
        try:
            with st.status("Synthesizing scenarios...",
                           expanded=True) as status:
                synth = _synthesize(
                    log_bytes, log_kind, csv_columns,
                    noise_threshold, condition_strategy,
                    max_loop_iterations, decision_tree_max_depth,
                    group_name, decomposition_spec,
                    resource_attribute, effective_min_support,
                    file_hash, filter_spec, _status=status,
                    # Same shared replay the Model view uses. If that
                    # view already mined this log, the table is a cache
                    # hit and clustering skips the replay entirely.
                    _parses=_parse_table(
                        log_bytes, log_kind, csv_columns, noise_threshold,
                        filter_spec, file_hash,
                        _progress=_ProgressUI(status),
                        prune_spec=prune_spec),
                    _progress=_ProgressUI(status),
                    prune_spec=prune_spec,
                )
                status.update(label="Done.", state="complete")
            st.session_state["synth_fp"] = _synth_fp
            st.session_state["synth_result"] = synth
        except Exception as exc:
            st.error(
                f"Scenario synthesis failed: "
                f"{type(exc).__name__}: {exc}"
            )
            with st.expander("Show technical details"):
                st.code(traceback.format_exc(), language="text")
            st.stop()

    synth = st.session_state.get("synth_result")
    if synth is None:
        if params_changed:
            st.info(
                "Settings changed since the last run — click "
                "**Synthesize scenarios** to regenerate."
            )
        else:
            st.info(
                "Configure the run above and click **Synthesize scenarios**."
            )
    else:
        stem = Path(log_name).stem
        # Filename suffix encodes strategy AND decomposition so a user
        # comparing several runs in a single folder can tell them apart.
        _suffix_bits = [condition_strategy]
        if decomposition_preset != "off":
            _suffix_bits.append(f"decomp_{decomposition_preset}")
        _jucm_suffix = "_".join(_suffix_bits)

        # Three tabs, rendered lazily: only the open one runs (Simulation
        # replays every scenario and draws the model). The open tab is a
        # sticky main-area widget, so it survives leaving the view.
        _stab_labels = list(_SCENARIO_TABS)
        _want_stab = st.session_state.pop("_view_tab::Scenarios", None)
        if _want_stab in _SCENARIO_TAB_BY_NAME:
            _sticky_seed("scn_tab", _SCENARIO_TAB_BY_NAME[_want_stab])
        _sticky("scn_tab", lambda: _stab_labels[0], options=_stab_labels)
        _scn_tabs = st.tabs(_stab_labels, key="scn_tab", on_change="rerun")
        _sticky_save("scn_tab")
        if _scn_tabs[0].open:
            with _scn_tabs[0]:
                m1, m2, m3, m4, m5 = st.columns(5)
                m1.metric("Variants", synth["n_variants"])
                m2.metric("Sequence variants", synth["n_sequence_variants"])
                m3.metric(
                    "Compression",
                    f"{synth['compression_ratio']:.3f}"
                    if synth["n_sequence_variants"] else "—",
                )
                m4.metric("Fitness", f"{synth['fitness_percentage'] * 100:.1f}%")
                m5.metric("Scenarios", synth["n_scenarios"])

                if synth["n_noise"]:
                    _gave_up = synth.get("n_budget_exhausted", 0)
                    _msg = (f"{synth['n_noise']} non-conforming case(s) bucketed "
                            f"as noise (excluded from variants).")
                    if _gave_up:
                        # Separate the two reasons: only one of them says anything
                        # about the model. A truncated search reported alongside
                        # genuine misfits makes a timeout look like a finding.
                        _msg += (
                            f" **{_gave_up} of those hit the replay search budget "
                            "rather than being refuted by the model** — their "
                            "signature was never determined, so the fitness above "
                            "understates the model. Raising `max_replay_states` "
                            "would judge them, at the cost of slower failures."
                        )
                    st.warning(_msg)

                st.dataframe(synth["variants_df"], width="stretch")
        if _scn_tabs[1].open:
            with _scn_tabs[1]:
                if synth["condition_df"] is not None:
                    st.caption(
                        "Per-XOR DecisionTreeClassifier accuracy and the "
                        "post-minimisation expression emitted on each branch. "
                        "`skipped_reason=inside_loop` marks forks the "
                        "data-driven path cannot disambiguate from case-level "
                        "attributes."
                    )
                    st.dataframe(synth["condition_df"], width="stretch")
                else:
                    st.info(
                        "Conditions are mined only with the **data-driven** "
                        "condition strategy (above): a decision tree per OR-fork "
                        "over the case attributes. With **variant**, each scenario "
                        "replays its variant exactly and no guard is mined.",
                        icon=":material/info:")
        if _scn_tabs[2].open:
            with _scn_tabs[2]:
                # ---- Simulation ------------------------------------------------
                # A tab of the Scenarios view rather than a view of its own: it
                # runs the scenarios defined in the first tab. See
                # docs/scenario_simulation.md.
                st.caption(
                    "Runs each scenario the way jUCMNav does — a token per enabled "
                    "start point, an OR-fork picking the branch whose guard holds, "
                    "an AND-join waiting for every arm — then colours what the "
                    "selected scenarios walked. Hover any element for its detail."
                )

                _sim_results, _sim_err = _simulate_scenarios(
                    _synth_fp, synth["ucm"])
                if _sim_err:
                    st.warning(f"Nothing to simulate: {_sim_err}")
                elif not _sim_results:
                    st.info("No scenarios on this model.")
                else:
                    _clean = [r for r in _sim_results if r.ok]
                    _broken = [r for r in _sim_results if not r.ok]
                    s1, s2, s3 = st.columns(3)
                    s1.metric("Scenarios run", len(_sim_results))
                    s2.metric("Ran cleanly", len(_clean))
                    s3.metric("With problems", len(_broken),
                              delta=None if not _broken else "see below",
                              delta_color="inverse")

                    if _broken:
                        with st.expander(
                                f":material/error: {len(_broken)} scenario(s) "
                                "reported problems", expanded=False):
                            st.caption(
                                "The same kinds jUCMNav lists in its Problems view. "
                                "`infinite_loop` is measured against jUCMNav's "
                                "*maximum hit count* preference, which is a setting "
                                "rather than a property of the model."
                            )
                            st.dataframe(
                                pd.DataFrame([
                                    {"scenario": pr.scenario, "kind": pr.kind,
                                     "element": pr.node_type, "name": pr.node_name,
                                     "detail": pr.detail}
                                    for r in _broken for pr in r.problems
                                ]), width="stretch")

                    _names = [r.scenario for r in _sim_results]
                    # These are main-area widgets, so their state must be sticky (see
                    # _sticky) or leaving the view resets them — and they are persisted
                    # in a saved project, so the radio's VALUES are the identifiers
                    # ("coverage" / "compare") that the registry stores, with the words
                    # supplied by format_func. Same discipline as the view radio: never
                    # persist a label.
                    _sticky("sim_mode", lambda: "coverage",
                            options=tuple(_SIM_MODES))
                    _sim_mode_key = st.radio(
                        "Highlight", options=list(_SIM_MODES), horizontal=True,
                        key="sim_mode", format_func=lambda _m: _SIM_MODES[_m],
                        help="**Coverage** paints what any of the selected scenarios "
                             "walked. **Compare A vs B** paints one scenario "
                             "green, the other orange, and what both walked purple.",
                    )
                    _sticky_save("sim_mode")

                    if _sim_mode_key == "coverage":
                        _sticky("sim_cov_picks", lambda: _names[:1])
                        # Clamp to the scenarios this synthesis actually produced — a
                        # resumed project can name scenarios a re-mine no longer has.
                        # Done here rather than through _sticky's ``options`` because
                        # that treats an empty list as "restore the default", which
                        # would undo a deliberately cleared selection on every rerun.
                        st.session_state["sim_cov_picks"] = [
                            _n for _n in st.session_state["sim_cov_picks"]
                            if _n in _names]
                        _picks = tuple(st.multiselect(
                            "Scenarios to highlight", options=_names,
                            key="sim_cov_picks",
                            help="Coverage is a set: an element a loop enters nine "
                                 "times is covered once.",
                        ))
                        _sticky_save("sim_cov_picks")
                    else:
                        ab1, ab2 = st.columns(2)
                        _sticky("sim_a", lambda: _names[0], options=_names)
                        with ab1.container(key="sim_pick_a"):
                            _a = st.selectbox("A (green)", options=_names,
                                              key="sim_a")
                        _sticky_save("sim_a")
                        _sticky("sim_b", lambda: _names[min(1, len(_names) - 1)],
                                options=_names)
                        with ab2.container(key="sim_pick_b"):
                            _b = st.selectbox("B (orange)", options=_names,
                                              key="sim_b")
                        _sticky_save("sim_b")
                        st.html(_AB_PICK_CSS.format(a="sim_pick_a", b="sim_pick_b"))
                        _picks = (_a, _b)
                        if _a == _b:
                            st.info(
                                "A and B are the same scenario, so everything it "
                                "walked is shared — pick two to see a difference.")

                    if not _picks:
                        st.info("Select at least one scenario to highlight.")
                    else:
                        _svg_cov, _payload, _svg_cov_err = _simulation_svg(
                            _synth_fp, style, _sim_mode_key, _picks,
                            synth["ucm"], _sim_results, currency=currency)

                        if _sim_mode_key == "coverage" and _payload is not None:
                            # Split rather than one number: a run can walk every
                            # node and still miss segments, and the gap between the
                            # two says whether what is left over is real behaviour
                            # or just empty alternatives.
                            _ec, _et = _payload.elements
                            _pc, _pt = _payload.paths
                            c1, c2 = st.columns(2)
                            c1.metric(
                                "Elements", f"{_ec:,} / {_et:,}",
                                f"{_payload.element_fraction * 100:.1f}%",
                                delta_color="off",
                                help="Path nodes: start and end points, "
                                     "responsibilities, forks and joins, stubs.")
                            c2.metric(
                                "Paths", f"{_pc:,} / {_pt:,}",
                                f"{_payload.path_fraction * 100:.1f}%",
                                delta_color="off",
                                help="Path segments between nodes. Usually the "
                                     "harder number — there are more of them, and "
                                     "an alternative carrying no responsibility "
                                     "shows up here and nowhere else.")
                            st.caption(
                                "Against the **whole model**, every map included. A "
                                "single scenario reads low because it walks one path "
                                "through a model that contains every path. Elements "
                                "at 100% with paths below it means what is left "
                                "uncovered is segments, not behaviour."
                            )
                            with st.expander("Coverage by element kind",
                                             expanded=False):
                                st.caption(
                                    "One percentage hides that a scenario can walk "
                                    "every responsibility while leaving most "
                                    "connections untouched."
                                )
                                st.dataframe(pd.DataFrame([
                                    {"element": k, "covered": v[0], "total": v[1],
                                     "%": f"{(v[0] / v[1] * 100) if v[1] else 0:.0f}%"}
                                    for k, v in _payload.by_kind().items()
                                ]), width="stretch")
                        elif _payload is not None:
                            d1, d2, d3, d4 = st.columns(4)
                            d1.metric("Only A", f"{len(_payload.a_only):,}")
                            d2.metric("Only B", f"{len(_payload.b_only):,}")
                            d3.metric("Both", f"{len(_payload.both):,}")
                            d4.metric("Agreement",
                                      f"{_payload.agreement * 100:.0f}%")
                            st.caption(
                                "Agreement is the share of everything either "
                                "scenario walked that **both** walked. "
                                f"{len(_payload.neither):,} element(s) were walked "
                                "by neither."
                            )

                        if cost_columns:
                            _scenario_cost_panel(
                                _scenario_cost_table(
                                    _synth_fp, log_bytes, log_kind,
                                    csv_columns, filter_spec,
                                    tuple(cost_columns), file_hash, synth),
                                _sim_mode_key, _picks, currency)

                        if overlay_heatmap:
                            st.info(
                                "The performance overlay's heat-map is suspended "
                                "while a highlight is on — both colour the same "
                                "elements, so only one can be read at a time.",
                                icon=":material/palette:")

                        if _svg_cov:
                            _svg_viewer(_svg_cov, height=620, key="sim_svg",
                                        label="Process model with scenario "
                                              "coverage highlighted")
                        else:
                            st.warning(
                                "Could not render the highlighted model. "
                                + (_svg_cov_err or "No picture was produced."))

        # ---- Export ----------------------------------------------------
        # Every download in one menu, as in the Model view. A "Prepare…"
        # press reruns the app, which closes the menu; reopening it shows
        # the ready download.
        with _scn_exp_c.popover("Export", icon=":material/download:",
                                width="stretch",
                                help="Scenarios .jucm, variant tables, and "
                                     "the log cut to the Simulation's "
                                     "selection"):
            st.markdown("**Scenarios**")
            # The .jucm is serialized only when asked. The flag is keyed by
            # the synthesis fingerprint, so a re-synthesis re-arms it.
            _synth_dl_fp = st.session_state.get("synth_fp", "")
            _synth_dl_ready = f"synth_dl::{_synth_dl_fp}"
            if not st.session_state.get(_synth_dl_ready):
                if st.button("Prepare .jucm (scenarios)…", key="synth_prep_dl",
                             width="stretch",
                             help="Serializes the model with its scenarios. "
                                  "Built only when you ask."):
                    st.session_state[_synth_dl_ready] = True
                    st.rerun()
            else:
                with st.spinner("Building the .jucm…"):
                    _scn_jucm = _scenario_jucm(_synth_dl_fp, synth["ucm"])
                st.download_button(
                    "Download .jucm (scenarios)", data=_scn_jucm,
                    file_name=_safe_download_name(
                        f"{stem}_{_jucm_suffix}", ".jucm"),
                    mime="application/xml", key="synth_jucm_dl",
                    width="stretch",
                )
            st.download_button(
                "variants.csv", data=synth["variants_csv"],
                file_name=_safe_download_name(f"{stem}_variants", ".csv"),
                mime="text/csv", key="synth_variants_dl", width="stretch",
            )
            st.download_button(
                "case_variant_map.csv", data=synth["case_map_csv"],
                file_name=_safe_download_name(
                    f"{stem}_case_variant_map", ".csv"),
                mime="text/csv", key="synth_casemap_dl", width="stretch",
            )
            if synth["condition_csv"] is not None:
                st.download_button(
                    "condition_mining.csv", data=synth["condition_csv"],
                    file_name=_safe_download_name(
                        f"{stem}_condition_mining", ".csv"),
                    mime="text/csv", key="synth_cond_dl", width="stretch",
                )
            else:
                st.caption("condition_mining.csv comes with the "
                           "data-driven strategy only.")

            # ---- the Simulation's selection as a sub-log ----------------
            # The selection in the Simulation tab is a set of behavioural
            # variants, and clustering already knows which cases fell into
            # each. Selecting the variants worth trusting and exporting their
            # cases is how a noisy log gets cleaned; cases that replayed as
            # noise belong to no variant, so they drop out by construction.
            st.markdown("**Filtered log**")
            _exp_picks = _sim_selection(_synth_fp, synth["ucm"])
            if not _exp_picks:
                st.caption("Select scenarios in the **Simulation** tab: "
                           "this exports the cases of their variants.")
            else:
                _n_sel = len({_p.split("_", 1)[0] for _p in _exp_picks})
                st.caption(
                    f"The cases of the **{_n_sel}** variant(s) selected in "
                    "the Simulation tab: same columns, same order, the log "
                    "filter already applied. Noise cases are excluded.")
                if st.session_state.get("sim_sublog_for") != (_synth_fp,
                                                              _exp_picks):
                    if st.button("Prepare the filtered log…",
                                 key="sim_sublog_go", width="stretch",
                                 help="Serializing XES is not free on a large "
                                      "log, so it is built on request."):
                        st.session_state["sim_sublog_for"] = (_synth_fp,
                                                              _exp_picks)
                        st.rerun()
                else:
                    try:
                        _xes, _csv, _nc, _ne = _variant_log_export(
                            _synth_fp, _exp_picks, log_bytes, log_kind,
                            csv_columns, filter_spec, file_hash,
                            synth["clustering"])
                    except Exception as exc:      # pragma: no cover - env
                        st.error(f"Could not build the filtered log: "
                                 f"{type(exc).__name__}: {exc}")
                    else:
                        st.caption(
                            f"{_nc:,} cases ({_nc - mined['n_cases']:+,}) · "
                            f"{_ne:,} events ({_ne - mined['n_events']:+,})")
                        st.download_button(
                            "Filtered log (.xes)", data=_xes,
                            file_name=_safe_download_name(
                                f"{stem}_variants", ".xes"),
                            mime="application/xml", key="sim_sublog_xes",
                            width="stretch")
                        st.download_button(
                            "Filtered log (.csv)", data=_csv,
                            file_name=_safe_download_name(
                                f"{stem}_variants", ".csv"),
                            mime="text/csv", key="sim_sublog_csv",
                            width="stretch")

    with st.expander("Technical details"):
        st.caption(
            "Concurrency-aware variant clustering on the discovered "
            "process tree → one ScenarioDef per variant on the URN model, "
            "attached to the UCM built with the sidebar's decomposition "
            "setting. The simulation follows jUCMNav's traversal semantics; "
            "see docs/scenario_simulation.md."
        )

#: The Family view's tabs (V7, #199), and the label of each by name: the
#: open tab is stored by label (what st.tabs reports).
_FAMILY_TABS = (":material/grid_view: Cells", ":material/balance: Compare",
                ":material/description: Report")
_FAMILY_TAB_BY_NAME = {t.split(": ", 1)[1]: t for t in _FAMILY_TABS}
_FAMILY_STALE_NOTE = (
    "The attributes above changed since the family was mined: mine it "
    "again in the **Cells** tab to compare and report on them.")

# ===== Family view ========================================================
if _view == "Family":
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
                        cost_columns, clock_calendar_json,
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
                            _min_group(), bool(clock_calendar_json),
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

# ===== Organisation view (#198) ============================================
# Who does the work and who hands it to whom: the hand-over network (moved
# here from the Model view), the performers at a glance, and later the
# rates and business calendar of #175. The Model view keeps the basics
# (performers as components, cost metrics, costs by performer).
def _organisation_view() -> None:
    st.subheader("Who does the work")
    st.caption(
        "Who hands work to whom, how often, with what delay and at "
        "what cost" + (f" · performers = `{resource_attribute}`"
           if resource_attribute.strip() else "") + ".")
    if not resource_attribute.strip():
        st.info("This view needs a performer attribute: choose one in "
                "**Log columns & costs…** in the sidebar (for example "
                "`org:role` or `org:resource`).",
                icon=":material/group_off:")
        return
    if split_attribute:
        st.info("Not available on a split model: the hand-over network is "
                "mined on the single whole-log model. Turn *Split by "
                "attribute* off to see it.", icon=":material/call_split:")
        return
    # Opening the view is the request to mine (the Model view's button
    # was the request before): a second replay of every distinct sequence
    # is not free on a large log, and most sessions never come here.
    st.session_state[_handover_flag(file_hash)] = True
    _ho_paths = mined.get("repaired_paths")
    _ho_fp = _arg_fingerprint(sorted(_ho_paths.items())
                              if _ho_paths else None)
    try:
        _ho_net = _handover_network(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, resource_attribute, _ho_fp, _ho_paths, file_hash,
            cost_columns, clock_calendar_json)
    except Exception as _ho_exc:
        st.warning(f"The hand-over network could not be mined: {_ho_exc}")
        return
    if not _ho_net.performers:
        st.info(f"No event carries `{resource_attribute}`, so there are no "
                "performers to hand work between.")
        return

    _org_tabs = st.tabs([":material/hub: Hand-over network",
                         ":material/badge: Performers",
                         ":material/calendar_month: Rates & calendar"])

    # ---- Hand-over network ------------------------------------------------
    with _org_tabs[0]:
        h1, h2, h3, h4 = st.columns(4)
        h1.metric("Performers", f"{len(_ho_net.performers):,}")
        h2.metric("Hand-offs", f"{_ho_net.handovers:,}",
                  help="Work passed between two different performers, "
                       "counted on every model edge a case walks.")
        h3.metric("Kept", f"{_ho_net.kept:,}",
                  help="Edges where the same performer did both "
                       "activities. Folded into the performer's node "
                       "rather than drawn as a loop.")
        h4.metric("Unattributed", f"{_ho_net.unattributed:,}",
                  help="Edges where one side has no performer: the "
                       "event lacks the attribute, or the activity was "
                       "inserted by the alignment of a non-fitting case.")
        from pm4py_ucm.visualization.handover import (
            COLOUR_BY_LABELS, colour_options, handover_svg)
        # Controls above the diagram (Daniel, 2026-12-02): the network
        # gets the full width.
        _ho_c1, _ho_c2 = st.columns([1.3, 1], gap="large")
        with _ho_c1:
            _ho_opts = colour_options(_ho_net)
            _sticky("ho_colour", lambda: "count", options=_ho_opts)
            _ho_colour = st.radio(
                "Colour edges by", _ho_opts, key="ho_colour",
                format_func=lambda k: COLOUR_BY_LABELS[k], horizontal=True,
                help="Edge width always follows the number of hand-offs; "
                     "the colour ramp, pale to dark on this diagram's own "
                     "scale, shows that count (blue), the median delay "
                     "(red) or the cost of the work received per hand-off "
                     "(brown, with cost columns) — the model heat-map's "
                     "colours.")
            _sticky_save("ho_colour")
        with _ho_c2:
            _ho_counts = sorted((e.count for e in _ho_net.edges.values()),
                                reverse=True)
            _ho_max = _ho_counts[0] if _ho_counts else 1
            _sticky("ho_min", lambda: 1, options=None)
            if st.session_state.get("ho_min", 1) > max(_ho_max, 1):
                st.session_state["ho_min"] = 1
            _ho_min = st.slider(
                "Show hand-offs from", min_value=1,
                max_value=max(_ho_max, 2), key="ho_min",
                help="Edges with fewer hand-offs than this are not drawn; "
                     "the numbers above and the tables still count them.")
            _sticky_save("ho_min")
            _ho_shown = sum(1 for c in _ho_counts if c >= _ho_min)
            st.caption(f"{_ho_min:,} or more · {_ho_shown} of "
                       f"{len(_ho_counts)} edges")
        st.caption(":material/touch_app: Click a performer to highlight "
                   "its in- and out-flow; click it again, or the "
                   "background, to show everything.")
        try:
            _ho_svg = handover_svg(_ho_net, colour_by=_ho_colour,
                                   min_count=_ho_min, currency=currency,
                                   node_urls=True)
        except Exception as _ho_exc:
            _ho_svg = None
            st.warning(f"Could not draw the network: {_ho_exc}")
        if _ho_svg:
            _svg_viewer(_ho_svg, height=560, key="handover_svg",
                        resizable=False)
        st.caption(
            "Edges are hand-offs between different performers, counted "
            "along the replayed model for "
            f"{_ho_net.counted_cases:,} of {_ho_net.total_cases:,} cases "
            f"({_ho_net.fitting_cases:,} fitting"
            + (f", {_ho_net.repaired_cases:,} on their closest path"
               if _ho_net.repaired_cases else "")
            + (f"; {_ho_net.unexplained_cases:,} not counted"
               if _ho_net.unexplained_cases else "")
            + "); a performer's work kept to itself is folded into its "
            "node. Width follows the number of hand-offs"
            + {"count": ", and so does the blue.",
               "delay": "; red = median delay.",
               "cost": "; brown = cost of the work received per "
                       "hand-off."}[_ho_colour]
            + (" Delays run from the handing event's completion to the "
               "receiving event's start." if _ho_net.interval else
               " Delays run between the two events' completions.")
            + " Hover a node or an edge for its numbers.")
        _ho_rows = _ho_net.to_rows()
        _ho_df = pd.DataFrame(_ho_rows) if _ho_rows else None
        if _ho_df is not None:
            with st.expander("Hand-offs table", icon=":material/table:"):
                _ho_show = _ho_df.rename(columns={
                    "from": "From", "to": "To", "handovers": "Hand-offs",
                    "cases": "Cases", "median_delay_s": "Median delay",
                    "p90_delay_s": "P90 delay", "mean_delay_s": "Mean delay",
                    "activity_pairs": "Mostly via",
                    "received_cost": "Cost of work received",
                    "cost_per_handover": "Cost per hand-off"})
                # The delays and costs stay numbers, shown through a
                # format: as text, a click on a header sorted them as
                # words ("7.6m" above "45.6m").
                _ho_fmt = {_c: _fmt_duration_s for _c in
                           ("Median delay", "P90 delay", "Mean delay")}
                if "Cost of work received" in _ho_show.columns:
                    # Next to the delays, so a slow AND expensive
                    # hand-over stands out.
                    _cols = list(_ho_show.columns)
                    for _cc in ("Cost per hand-off", "Cost of work received"):
                        _ho_fmt[_cc] = lambda v: _fmt_cost_v(v, currency)
                        _cols.insert(_cols.index("Mean delay") + 1,
                                     _cols.pop(_cols.index(_cc)))
                    _ho_show = _ho_show[_cols]
                st.dataframe(
                    _ho_show.style.format(_ho_fmt, na_rep="—"),
                    hide_index=True, width="stretch",
                    column_config={
                        "From": st.column_config.Column(width="medium"),
                        "To": st.column_config.Column(width="medium")},
                    height=min(400, 38 + 35 * len(_ho_show)))
        _ho_stem = _safe_download_name(f"{Path(log_name).stem}_handover", "")
        hd1, hd2, hd3 = st.columns(3)
        if _ho_svg:
            hd1.download_button(
                "Network SVG", data=_ho_svg.encode("utf-8"),
                file_name=f"{_ho_stem}.svg", mime="image/svg+xml",
                key="ho_dl_svg", width="stretch",
                icon=":material/download:")
        if _ho_df is not None:
            hd2.download_button(
                "Hand-offs CSV",
                data=_ho_df.to_csv(index=False).encode("utf-8"),
                file_name=f"{_ho_stem}.csv", mime="text/csv",
                key="ho_dl_csv", width="stretch",
                icon=":material/download:")
        with hd3.popover("Pin to dashboard ▦", width="stretch"):
            st.caption(
                "Adds the hand-over network to the Dashboards view as a "
                "widget. The pin is live: it shows the whole network as "
                "currently mined, coloured as here.")
            _ho_pin_title = st.text_input(
                "Widget title",
                value=f"Hand-over of work — {Path(log_name).stem}",
                key=f"ho_pin_title_{_arg_fingerprint(filter_spec)}")
            _ho_target = _pin_target_picker(
                "pin_target_handover", "Hand-over of work")
            if st.button("Pin ▦", type="primary", key="ho_pin_go"):
                st.session_state["pending_pin"] = {
                    "id": uuid.uuid4().hex,
                    "spec": {
                        "id": f"pin-{uuid.uuid4().hex[:8]}",
                        "title": _ho_pin_title or "Hand-over of work",
                        "metric": "duration",
                        "viz": "handover",
                    },
                    "dashboard": _ho_target,
                }
                st.session_state["goto_view"] = "Dashboards"
                st.rerun()

    # ---- Performers at a glance ---------------------------------------------
    with _org_tabs[1]:
        try:
            _prof = _performer_profile(
            log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
            prune_spec, resource_attribute, _ho_fp, _ho_paths, file_hash,
            cost_columns, clock_calendar_json)
        except Exception as _prof_exc:
            _prof = []
            st.warning(f"Could not profile the performers: {_prof_exc}")
        if _prof:
            _pdf = pd.DataFrame(_prof)
            _p_show = pd.DataFrame({
                f"Performer ({resource_attribute})": _pdf["performer"],
                "People": _pdf["people"],
                "Events": _pdf["events"],
                "Cases": _pdf["cases"],
                "Activities": _pdf["activities"],
            })
            _p_cfg = {
                "Events": st.column_config.NumberColumn(format="localized"),
                "Cases": st.column_config.NumberColumn(format="localized"),
                "People": st.column_config.NumberColumn(
                    format="localized",
                    help="Distinct `org:resource` values among the "
                         "performer's events (blank when the performers "
                         "are the resources themselves)."),
                "Activities": st.column_config.NumberColumn(
                    format="localized",
                    help="Distinct activities the performer executed."),
            }
            if _ho_net.costed:
                _p_show["Cost"] = _pdf["cost"].fillna(0.0)
                _p_cfg["Cost"] = st.column_config.ProgressColumn(
                    format="%,.0f" + (f" {currency}" if currency else ""),
                    min_value=0.0,
                    max_value=float(max(_p_show["Cost"].max(), 1.0)),
                    help="The cost of the performer's own events (the "
                         "log's cost columns).")
            if _pdf["median_service_s"].notna().any():
                # Seconds, shown through a format (see the hand-offs).
                _p_show["Median service"] = _pdf["median_service_s"]
                _p_cfg["Median service"] = st.column_config.Column(
                    help="Median start-to-completion time of the "
                         "performer's events.")
            _p_show["Hands work to most"] = [
                f"{r['hands_to']} ({r['hands_to_count']:,})"
                if r["hands_to"] else "—" for r in _prof]
            _p_cfg["Hands work to most"] = st.column_config.TextColumn(
                help="The performer it hands work to most often, and how "
                     "often, counted as in the network.")
            st.dataframe(
                _p_show.style.format(
                    {"Median service": _fmt_duration_s}, na_rep="—")
                if "Median service" in _p_show.columns else _p_show,
                hide_index=True, width="stretch",
                         column_config=_p_cfg,
                         height=min(520, 38 + 35 * len(_p_show)))
            _busiest = max(_ho_net.edges.values(), key=lambda e: e.count,
                           default=None)
            _facts = [f"**{_prof[0]['performer']}** has the most events "
                      f"({_prof[0]['events']:,})"]
            if _ho_net.costed:
                _top_cost = max(_prof, key=lambda r: r["cost"] or 0.0)
                _facts.append(f"**{_top_cost['performer']}** the highest "
                              f"cost ({_fmt_cost_v(_top_cost['cost'], currency)})")
            if _busiest is not None:
                _facts.append(f"the busiest hand-off is **{_busiest.source} "
                              f"→ {_busiest.target}** "
                              f"({_busiest.count:,})")
            st.caption("; ".join(_facts) + ".")
            st.download_button(
                "Performers CSV",
                data=_pdf.to_csv(index=False).encode("utf-8"),
                file_name=_safe_download_name(
                    f"{Path(log_name).stem}_performers", "") + ".csv",
                mime="text/csv", key="org_dl_perf",
                icon=":material/download:")

    # ---- Rates & calendar (#175 stage 1; the calendar is stage 2) -----------
    with _org_tabs[2]:
        _org_rates_tab()


def _org_rates_tab() -> None:
    """The cost model at a glance (read-only) and the way to edit it."""
    ss = st.session_state
    model = ss.get(_costwin.KEY)
    on = _costwin.active(ss)
    if on:
        st.markdown(f"**Costs come from the cost model** "
                    + ("added to the log's own columns"
                       if on["source"] == "both" else "")
                    + f" · {_costwin.describe(on)}")
    elif model:
        st.markdown("**A cost model is set but unused**: costs come from the "
                    "log's own columns (its source is *Log columns*).")
    else:
        st.markdown("**No cost model yet.** " + (
            "Costs come from the log's own columns: "
            + ", ".join(f"`{c}`" for c in log_cost_columns) + "."
            if log_cost_columns else "This log carries no cost column."))
        st.caption("Enter hourly rates per role or resource, fixed costs per "
                   "activity and working hours, and every cost figure in the "
                   "app (the overlay, the dashboards, the families, the "
                   "hand-over network) follows them.")
    if model:
        rows = [list(r) for r in model.get("rows") or ()]
        if rows:
            st.dataframe(pd.DataFrame([{
                "Kind": r[0], "Name": r[1] or "(everybody else)",
                "Rate /h": r[2], "Fixed cost": r[3],
                "Working time (h)": r[4], "From": r[5] or ""}
                for r in rows]), hide_index=True, width="stretch",
                height=min(360, 38 + 35 * len(rows)))
    st.button("Edit the cost model…" if model else "Set up a cost model…",
              icon=":material/payments:", key="org_cm_btn",
              type="primary" if not model else "secondary",
              on_click=lambda: st.session_state.update(_cm_requested=True))
    st.caption(":material/calendar_month: Holidays and per-role calendars "
               "come later with the business calendar; the cost model's "
               "working hours are its simple preset.")


if _view == "Organisation":
    _organisation_view()

# ===== Dashboards view =====================================================
if _view == "Dashboards":
    st.caption(
        "Build widgets from a metric catalog over this log — filter, "
        "segment by resource / time / case attribute, set targets, and "
        "drill into any cell. **✦ Suggest** proposes whole dashboards from "
        "the log itself, each widget with its reason. Everything below is computed **in your "
        "browser** from a compact snapshot of the log, which is why the "
        "exported HTML stays interactive offline: the export is this "
        "same view."
    )
    # Custom metrics are written in ƒ: its reference, one click away. Sized
    # to its label: in a narrow column it wrapped to three lines at 1024 px.
    with st.popover("ƒ reference", icon=":material/menu_book:",
                    width="content",
                    help="The ƒ language of custom metrics: every "
                         "function and operator, with examples."):
        _fw_formula_reference()

    # Behavioural variants come from the replay the Model view already
    # ran; when the user skipped that replay there is nothing to regroup,
    # and the dashboard simply has no such axis.
    _bv_noise = float(noise_threshold) if _replay_ok else None
    # The hand-over network, when the Organisation view mined it or a saved
    # dashboard uses it: its per-case figures join the fact table (the
    # ``handover*`` metrics, the Hand-over of work suggestion) and its SVG
    # serves a pinned widget. Otherwise offer to mine it here.
    _ho_net, _ho_fp = _handover_net_for_dashboard(
        mined, log_bytes, log_kind, csv_columns, noise_threshold,
        filter_spec, prune_spec, resource_attribute, file_hash,
        cost_columns, clock_calendar_json)
    if (_ho_net is None and resource_attribute.strip() and mined is not None
            and not split_attribute):
        if st.button("Mine the hand-over network", key="ho_mine_dash",
                     help="Adds the hand-over metrics (hand-offs, "
                          "performers and delays per case) to the catalog, "
                          "proposes a Hand-over of work dashboard, and lets "
                          "the network be pinned. Replays each distinct "
                          "sequence once more; cached afterwards."):
            st.session_state[_handover_flag(file_hash)] = True
            st.rerun()
    try:
        _ft = _fact_table(log_bytes, log_kind, csv_columns, log_name,
                          filter_spec, file_hash, _bv_noise, prune_spec,
                          _ho_fp, _ho_net, cost_columns, currency,
                          clock_calendar_json)
    except Exception as exc:
        st.error(
            f"Could not prepare dashboard data: {type(exc).__name__}: {exc}"
        )
        with st.expander("Show technical details"):
            st.code(traceback.format_exc(), language="text")
        st.stop()

    if _ft.sampled:
        st.warning(
            f"This log is too large to send to the browser whole, so the "
            f"dashboard is computed from a random sample of "
            f"{_ft.n_cases:,} of {_ft.sampled_from:,} cases. Every value "
            f"below is an estimate."
        )
    if _ft.dropped_events:
        st.warning(
            f"{_ft.dropped_events:,} events were excluded because their "
            f"timestamp could not be parsed."
        )

    # Model widgets and the report's model section both render from SVG
    # now — no PNG is produced here. One SVG per notation serves both: a
    # data URI for a model widget's <img>, and the raw SVG for the
    # report's zoom/pan viewer. The render is cached per style, so both
    # notations cost one render each rather than one per rerun.
    _renders: Dict[str, str] = {}
    _model_svgs: Dict[str, str] = {}
    # Same heat-map settings the Model view renders with, so a model pinned to
    # the dashboard keeps its performance overlay (the perf sub-lines ride in
    # the .jucm; this carries the render-time heat-map colour/thickness).
    _dash_heat = _model_heat_kwargs()
    for _style, _label in (("ucm", "ucm"), ("bpmn", "bpmn")):
        try:
            _svg = _render_svg_cached(mined["jucm"], _style, currency=currency,
                                      **_dash_heat)
            _model_svgs[_label] = _svg
            _renders[_label] = (
                "data:image/svg+xml;base64,"
                + base64.b64encode(_svg.encode("utf-8")).decode("ascii")
            )
        except Exception:
            # A notation that will not render must not take the whole
            # dashboard down; the widget falls back to a placeholder.
            pass

    # Fold the mined family's statistics report into the session report as
    # a Family section (only when a family has been mined for this log).
    # The report is a self-contained HTML doc (families/report.py); the
    # client-built session report embeds it whole in an <iframe>. Cached
    # per (family, style) via _build_family_report.
    _family_report_html = ""
    _fam = st.session_state.get("family_result")
    if _fam and _fam.get("stats") is not None:
        _fr_bytes, _fr_err = _build_family_report(
            st.session_state.get("family_fp", ""), style,
            _fam["family"], _fam["stats"],
            **_view_heat_args(),
        )
        if _fr_bytes is not None:
            _family_report_html = _fr_bytes.decode("utf-8")

    # The log's first dashboard opens on the proposer's Overview — widgets
    # chosen for this log — rather than on a fixed starter. It is only a
    # seed: a dashboard set already saved in the browser, or restored from a
    # project, wins.
    _sugg_json = _dashboard_suggestions(log_bytes, log_kind, csv_columns,
                                        log_name, filter_spec, file_hash,
                                        _bv_noise, prune_spec, _ho_fp,
                                        _ho_net, cost_columns, currency,
                                        clock_calendar_json)
    _sugg = _json.loads(_sugg_json)
    _specs_json = _json.dumps(_sugg[0]["specs"] if _sugg
                              else _DEFAULT_DASHBOARD_SPECS)
    # The hand-over network, when the Organisation view mined it or a saved
    # dashboard pins it (see _handover_svg_for_dashboard).
    _ho_dash_svg = _handover_svg_for_dashboard(_ho_net, currency)
    _html = _dashboard_html_cached(
        _ft, _specs_json, "Overview",
        tuple(sorted(_renders.items())), file_hash, False, _theme,
        tuple(sorted(_model_svgs.items())),
        _family_report_html,
        # The fact table is built from the FILTERED log; the file hash above
        # only identifies the file. Without this the cache can serve a
        # dashboard built from a different filter's data.
        filter_spec,
        _sugg_json,
        # The behavioural variants are relative to the pruned tree.
        (_bv_noise, prune_spec),
        handover_svg=_ho_dash_svg,
    )

    # A pin carries a fresh id per click, so it must not reach the cache
    # key — it would miss every time and rebuild a 1 MB document for
    # nothing. Splice it into the cached config instead. The island skips
    # ids it has already applied, so re-sending the same one across
    # reruns is harmless; it stays until the log or the theme changes.
    _pin = st.session_state.get("pending_pin")
    if _pin:
        _html = _html.replace(
            '"pendingPin":null',
            '"pendingPin":' + _json.dumps(_pin, separators=(",", ":"))
                              .replace("</", "<\\/"),
            1,
        )

    # Restore generation: bumped when the bridge writes a resumed project's
    # dashboards into localStorage (see _run_dashboards_bridge). Appended as an
    # HTML comment so the island's srcdoc changes exactly once per restore,
    # forcing the (otherwise-cached, unchanged) iframe to reload and re-read the
    # freshly written registry — without which a same-log resume would leave the
    # on-screen island stale until the user navigates away and back.
    _dash_gen = int(st.session_state.get("_dash_gen", 0))
    if _dash_gen:
        _html = _html + f"\n<!-- dash-restore-gen:{_dash_gen} -->"

    # The island owns its own scrolling; a fixed height keeps the page
    # from growing an outer scrollbar around an inner one.
    _embed_html(_html, height=760, scrolling=True)

    with st.expander("About these numbers"):
        st.markdown(
            f"""
**Data.** {_ft.n_cases:,} cases · {_ft.n_events:,} events ·
{len(_ft.activities)} activities ·
{"interval log (service and waiting times available)"
 if _ft.interval_log else
 "single-timestamp log (service/waiting times need a `start_timestamp` "
 "column; sojourn times work on any log)"}.

**Where the widgets live.** Widgets you add are saved **in this
browser**, not on the server — the view is an embedded page and cannot
write back to Streamlit. They survive a reload and a re-mine, and are
kept per log. Clearing site data clears them.

**Semantics.** Missing values leave the denominator rather than counting
as zero, percentiles interpolate linearly (matching the model overlays
and family reports), and activity time metrics are case-weighted — see
[docs/metrics.md](https://github.com/ProcessMining-uOttawa/pm4py-ucm/blob/main/docs/metrics.md)
and
[docs/dashboards.md](https://github.com/ProcessMining-uOttawa/pm4py-ucm/blob/main/docs/dashboards.md).
            """
        )
