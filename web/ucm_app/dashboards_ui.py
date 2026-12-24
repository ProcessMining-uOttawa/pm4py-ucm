"""The Dashboards view (the first view that was script body, not a
function, to leave the app script, #313): the fact table of the filtered
log, the dashboards proposed for it, and the page that computes every
widget in the browser.

The app script calls :func:`view` with an :class:`Inputs` and keeps what
it returns, the fact table the page was built from, under the name the
parity corpus reads (``_ft``). The view reads nothing else of the script,
so this module imports without the app. Its four cached functions came
with it: nothing else used them. Nothing is kept in a module variable.
"""
from __future__ import annotations

import base64
import json as _json
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional, Tuple

import streamlit as st

from pm4py_ucm.algo.discovery.variants import clustering as _clustering_mod

from ucm_app import filterwin as _fw
from ucm_app import filterwin_ui as _filterui
from ucm_app.hosting import _CACHE_TTL
from ucm_app.inputs import OpenLog
from ucm_app.logdata import _filtered_log_df
from ucm_app.mining import (
    _handover_flag,
    _handover_net_for_dashboard,
    _handover_svg_for_dashboard,
    _model_tree,
    _parse_table,
    _pruned_tree,
    _render_svg_cached,
    _without_cases,
)
from ucm_app.ui import _embed_html, _end_run


class Inputs(NamedTuple):
    """What the Dashboards view needs of the script: the open log with the
    filter in force (the record every view shares), this run's model and
    the settings it was mined with, and what only the script can say."""
    log: OpenLog
    mined: Mapping[str, Any]            # this run's mining result
    noise_threshold: float
    prune_spec: Tuple
    resource_attribute: str             # the performer attribute
    cost_columns: Tuple[str, ...]       # as priced (the cost model's too)
    currency: str
    clock_calendar_json: str
    split_attribute: Optional[str]
    replay_ok: bool                     # the Model view's replay ran
    theme: str                          # the theme on screen around the page
    #: The heat-map a pinned model is drawn with: the Model view's own.
    model_heat: Mapping[str, Any]
    #: The mined family's report as HTML, "" without one. Called once the
    #: fact table is there, as the script did: a table that cannot be
    #: built stops the view before any report is.
    family_report: Callable[[], str]
    #: The key the dashboards are kept under in the browser: the file's
    #: hash, or another while the privacy step is on
    #: (``filterwin.dashboards_key``). The bridge uses the same one.
    dashboards_key: str = ""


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


class TableKey(NamedTuple):
    """Every input of the fact table (``_fact_table``'s parameters), said
    once: the log's bytes by their hash, the mined hand-over network by
    its fingerprint.

    The page is cached without hashing its table, so its key must name
    whatever the table depends on. It did not once (the review of #333:
    another file name, currency or column mapping got the earlier page).
    The view builds this record from the values it hands ``_fact_table``
    and hands the record to the page's cache; a test holds its fields to
    that function's parameters, so a new one cannot be left out."""
    log_hash: str
    log_kind: str
    csv_columns: Any
    log_name: str
    filter_spec: Tuple
    behaviour_noise: Optional[float]
    prune_spec: Tuple
    handover_fp: str
    cost_columns: Tuple
    currency: str
    calendar_json: str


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


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _dashboard_html_cached(_table, specs_json: str, name: str,
                           renders: Tuple[Tuple[str, str], ...],
                           storage_key: str, read_only: bool,
                           theme: str,
                           table_inputs: "TableKey",
                           model_svg: Tuple[Tuple[str, str], ...],
                           family_report: str = "",
                           filter_spec: Tuple = (),
                           suggestions_json: str = "[]",
                           behaviour_noise: Optional[Tuple] = None,
                           handover_svg: str = "",
                           definition_scope: str = "") -> str:
    """The dashboard artifact.

    ``_table`` is underscore-prefixed so Streamlit does not try to hash a
    FactTable of numpy buffers, which means the remaining arguments have to
    determine it: whatever the key does not capture, the cache will happily
    serve from a run with different data.

    ``storage_key`` is the dashboards' key (``filterwin.dashboards_key``:
    the file's hash, or another under the privacy step); it identifies the
    *file* — not
    the filtered log the fact table is actually built from. ``filter_spec`` is
    therefore part of the key too. It was not, and the omission was masked
    only because ``model_svg`` happens to vary with the data as well (through
    the mined structure and the performer colours); a key should not depend on
    another argument's incidental correlation to be sound.

    ``table_inputs`` is the table's :class:`TableKey`: every input of
    the fact table, the column mapping and the display name among them.
    Neither the suggestions nor a model's rendering necessarily changes
    when the table does.

    ``behaviour_noise`` (the noise threshold and the pruning, as a pair)
    is in the key for the same reason: the table's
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
        # The mark of protected data, checked by Load definition (#353).
        definition_scope=definition_scope or None,
    )


def _dashboards_view(inputs: "Inputs"):
    """The view, as the script drew it; the fact table it was built from."""
    # What the script handed in, under the names the view's code uses.
    (log_bytes, log_kind, csv_columns, file_hash, log_name,
     filter_spec) = inputs.log
    log_name = log_name or "log"
    (_, mined, noise_threshold, prune_spec, resource_attribute,
     cost_columns, currency, clock_calendar_json, split_attribute,
     _replay_ok, _theme, model_heat, family_report,
     dashboards_key) = inputs
    dashboards_key = dashboards_key or file_hash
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
        _filterui.formula_reference()

    # With the privacy step on, the dashboards are a set of their own
    # (``filterwin.dashboards_key``): those made on the original log hold
    # values typed against it, and on the protected data a filter of
    # theirs could select nothing, or the wrong people.
    if dashboards_key != file_hash:
        st.info(
            "The privacy step is on: **these dashboards are a separate "
            "set, for the protected data**. The ones you made on the "
            "original log are kept and come back when the step is off; "
            "they are not shown here, because a filter written for the "
            "original names could select the wrong cases on pseudonyms. "
            "What you build here uses the pseudonyms, and is what "
            "*Export HTML*, the session report and *Save definition* "
            "write.", icon=":material/shield_person:")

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
    # What the table is built from, said once: the page's cache is keyed
    # on this record (see ``TableKey``).
    _table_key = TableKey(
        log_hash=file_hash, log_kind=log_kind, csv_columns=csv_columns,
        log_name=log_name, filter_spec=filter_spec,
        behaviour_noise=_bv_noise, prune_spec=prune_spec,
        handover_fp=_ho_fp, cost_columns=cost_columns, currency=currency,
        calendar_json=clock_calendar_json)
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
        _end_run()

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
    _dash_heat = model_heat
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

    # The mined family's statistics report, as a Family section of the
    # session report ("" when no family is mined for this log): the
    # script builds it, with the notation and the heat-map in force.
    _family_report_html = family_report()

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
        tuple(sorted(_renders.items())), dashboards_key, False, _theme,
        _table_key,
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
        # Under the privacy step, the page's definitions carry this mark
        # and it loads only those carrying the same one (#353).
        definition_scope=(_fw.definition_scope(dashboards_key)
                          if dashboards_key != file_hash else ""),
    )

    # A pin carries a fresh id per click, so it must not reach the cache
    # key — it would miss every time and rebuild a 1 MB document for
    # nothing. Splice it into the cached config instead. The island skips
    # ids it has already applied, so re-sending the same one across
    # reruns is harmless. A log change or project restore retires it.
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
    return _ft


# ---- what the app script uses --------------------------------------------------
view = _dashboards_view
