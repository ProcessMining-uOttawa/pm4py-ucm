"""The Scenarios view (#200; out of the app script with #313): executable
scenarios synthesized from the log's variants, the conditions mined per
OR-fork, and their simulation on the model.

The app script calls :func:`view` with an :class:`Inputs`: what it holds
of the log, the model and the settings when the view is drawn. The view
reads nothing else of the script, so this module imports without the app.
The synthesis, the simulation and their cached helpers came with it:
nothing else used them. Nothing is kept in a module variable.
"""
from __future__ import annotations

import io
import tempfile
import traceback
from pathlib import Path
from typing import Any, Dict, Mapping, NamedTuple, Optional, Tuple

import pandas as pd
import streamlit as st

from pm4py_ucm.util.names import attribute_names as _attribute_names

import pm4py_ucm
from pm4py_ucm.algo.discovery.scenarios import reports as _reports
from pm4py_ucm.algo.discovery.scenarios import synthesis as _scenarios
from pm4py_ucm.algo.discovery.variants import clustering as _clustering_mod
from pm4py_ucm.visualization.ucm import svg as _svgmod

from ucm_app.constants import _SIM_MODES
from ucm_app.hosting import _CACHE_TTL
from ucm_app.inputs import OpenLog
from ucm_app.logdata import _filtered_log_df, _variant_log_export
from ucm_app.logio import _arg_fingerprint, _safe_download_name
from ucm_app.mining import _model_tree, _parse_table
from ucm_app.state import (
    _rv, _seed_choice, _sticky, _sticky_get, _sticky_save, _sticky_seed)
from ucm_app.ui import (
    _AB_PICK_CSS, _ProgressUI, _end_run, _fmt_cost_v, _svg_viewer)


class Inputs(NamedTuple):
    """What the Scenarios view needs of the script: the open log with
    the filter in force (the record every view shares), this run's model
    and the settings the synthesis repeats."""
    log: OpenLog
    mined: Mapping[str, Any]    # this run's mining result
    noise_threshold: float
    prune_spec: Tuple
    resource_attribute: str    # the performer attribute
    effective_min_support: Any
    cost_columns: Tuple[str, ...]    # as priced
    currency: str
    decomposition_preset: Any    # the Decomposition box
    decomposition_spec: Any
    split_attribute: Optional[str]
    style: str    # the notation drawn
    overlay_heatmap: Any    # the heat-map switch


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


#: The Scenarios view's tabs (V7, #200), and the label of each by name.
_SCENARIO_TABS = (":material/movie: Scenarios", ":material/alt_route: Conditions",
                  ":material/play_circle: Simulation")


_SCENARIO_TAB_BY_NAME = {t.split(": ", 1)[1]: t for t in _SCENARIO_TABS}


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


def _scenarios_view(inputs: "Inputs") -> None:
    """The view, as the script drew it."""
    # What the script handed in, under the names the view's code uses.
    (log_bytes, log_kind, csv_columns, file_hash, log_name,
     filter_spec) = inputs.log
    log_name = log_name or "log"
    (_, mined, noise_threshold, prune_spec, resource_attribute,
     effective_min_support, cost_columns, currency, decomposition_preset,
     decomposition_spec, split_attribute, style, overlay_heatmap) = inputs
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
            _end_run()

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
                    # The guards as sentences or as formulas (#351); both
                    # are in the exported CSV. A main-area widget, so its
                    # state is sticky.
                    _sticky("scn_cond_words", lambda: True)
                    _cond_words = st.toggle(
                        "In plain language", key="scn_cond_words",
                        help="Each condition as a sentence on the log's "
                             "attributes, or as the formula written into "
                             "the model. Both are in the exported "
                             "condition_mining.csv.")
                    _sticky_save("scn_cond_words")
                    st.caption(
                        "Per-XOR DecisionTreeClassifier accuracy and the "
                        "post-minimisation condition on each branch"
                        + (", in words. " if _cond_words else ". ")
                        + "`skipped_reason=inside_loop` marks forks the "
                        "data-driven path cannot disambiguate from case-level "
                        "attributes."
                    )
                    _cond_df = synth["condition_df"].fillna({"in_words": ""})
                    if "in_words" in _cond_df.columns:
                        _cond_df = _cond_df.drop(
                            columns=["expression"] if _cond_words
                            else ["in_words"])
                    st.dataframe(_cond_df, width="stretch")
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


# ---- what the app script uses --------------------------------------------------
view = _scenarios_view
