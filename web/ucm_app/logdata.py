"""The loaded log as a DataFrame, its screening, the pre-mining filters and log exports.

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations

import io
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st


import pm4py
import pm4py_ucm
from pm4py_ucm.algo import complexity as _complexity

from ucm_app.hosting import _CACHE_TTL
from ucm_app.constants import (
    _TABLE_KINDS,
)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _read_log_and_profile(log_bytes: bytes, log_kind: str, csv_columns,
                          _file_hash: str):
    """``(log, profile)``: the event log as a DataFrame and, for a table,
    the profile of its raw rows taken while reading (#348: the counts of
    what the reader left out or changed are only known then), else None.
    One parse for both, cached on the bytes and the whole mapping."""
    profile: List[Any] = []
    log = _read_log_for_scenarios(log_bytes, log_kind, csv_columns, profile)
    if not isinstance(log, pd.DataFrame):
        log = pm4py.convert_to_dataframe(log)
    return log, (profile[0] if profile else None)


def _load_log_df(log_bytes: bytes, log_kind: str, csv_columns,
                 _file_hash: str) -> pd.DataFrame:
    """The event log as a DataFrame — the form the family partitioner
    works on. Cached (in :func:`_read_log_and_profile`) so attribute
    detection / preview / mining all hit the same parse."""
    return _read_log_and_profile(log_bytes, log_kind, csv_columns,
                                 _file_hash)[0]


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _data_quality(log_bytes: bytes, log_kind: str, csv_columns,
                  _file_hash: str, performer: str = ""):
    """The data-quality notes of the log as read (#348):
    ``pm4py_ucm.util.data_quality.data_quality_report`` on the unfiltered
    log, with the raw table's profile and the performer attribute. Cached
    on every input: the bytes, the kind, the whole mapping (sheet,
    day-first, start column) and the performer."""
    from pm4py_ucm.util.data_quality import data_quality_report
    log, profile = _read_log_and_profile(log_bytes, log_kind, csv_columns,
                                         _file_hash)
    return tuple(data_quality_report(log, profile, performer or None))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _filtered_log_df(log_bytes: bytes, log_kind: str, csv_columns,
                     filter_spec: Tuple, _file_hash: str) -> pd.DataFrame:
    """The event log as a DataFrame with the sidebar log filters applied.

    The shared filtered view the Family, Compare and Dashboards paths mine and
    measure from — so the whole app honours one global filter (the Model and
    Scenarios paths get the same filtered log from :func:`_log_and_tree`). An
    empty ``filter_spec`` is a straight pass-through to the full log, and is
    cached separately, so an unfiltered session pays nothing. Cached on the
    log + filter."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if filter_spec:
        # pm4py.get_variants (used by the variant-rank filter) hard-rejects a
        # non-datetime timestamp column, which a mis-mapped timestamp produces
        # -- and it raises from deep inside the filter, so the whole app dies
        # on what is really a column-mapping mistake. Coerce first: a correctly
        # mapped log is already datetime and this is a no-op.
        ts = "time:timestamp"
        if ts in df.columns and not pd.api.types.is_datetime64_any_dtype(df[ts]):
            df = df.copy()
            try:
                df[ts] = pd.to_datetime(df[ts], errors="coerce")
            except (TypeError, ValueError):
                df[ts] = pd.to_datetime(df[ts], errors="coerce",
                                        format="mixed", utc=True)
        df = _apply_log_filters(df, filter_spec)
        if not isinstance(df, pd.DataFrame):
            df = pm4py.convert_to_dataframe(df)
    return df


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _screen_log(log_bytes: bytes, log_kind: str, csv_columns,
                filter_spec: Tuple, _file_hash: str):
    """Profile the (filtered) log and decide whether mining needs a warning.

    One pass over the log, no mining — cheap enough to run on upload. Cached
    on the same key as :func:`_filtered_log_df`, so relaxing or tightening a
    filter re-screens automatically, which is the whole point: the user
    reduces the log and immediately sees the reassessment.

    Returns ``(LogProfile, MiningRisk)``. The risk carries a reason, never a
    predicted duration — see ``docs/miner_performance.md`` for why mining
    cost can be ranked but not timed."""
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    profile = _complexity.profile_log(df)
    return profile, _complexity.screen_mining(profile)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _screen_split(log_bytes: bytes, log_kind: str, csv_columns,
                  filter_spec: Tuple, split_attribute: str, _file_hash: str):
    """The screen of a split model (#167): each value's cases profiled and
    screened on their own, since each value is mined on its own.

    The whole-log screen (:func:`_screen_log`) asks the wrong question
    under a split: a log of many unrelated processes has a large alphabet
    and trips it, although no value does. Returns a
    :class:`pm4py_ucm.algo.complexity.SplitScreen`."""
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    return _complexity.screen_split(df, split_attribute)


@st.cache_data(show_spinner="Estimating replay cost...", ttl=_CACHE_TTL)
def _replay_estimate_split(log_bytes: bytes, log_kind: str, csv_columns,
                           noise_threshold: float, filter_spec: Tuple,
                           split_attribute: str,
                           _file_hash: str) -> Dict[str, Any]:
    """:func:`_replay_estimate` for a split model: each value's cases
    probed on that value's own tree, the 10 s shared between the values
    by their cases, and the estimates added up. Same keys."""
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    est = _complexity.estimate_replay_split(
        df, split_attribute, noise_threshold=float(noise_threshold),
        time_budget=10.0)
    return {
        "complete": est.complete,
        "estimated_total_s": est.estimated_total_s,
        "sampled_cases": est.sampled_cases,
        "total_cases": est.total_cases,
        "noise_rate": est.noise_rate,
    }


@st.cache_data(show_spinner="Estimating replay cost...", ttl=_CACHE_TTL)
def _replay_estimate(log_bytes: bytes, log_kind: str, csv_columns,
                     noise_threshold: float, filter_spec: Tuple,
                     _file_hash: str) -> Dict[str, Any]:
    """Time-box a replay probe and extrapolate its cost.

    Replay is close to linear in cases, but the per-case constant varies by
    ~500x across logs, so it has to be measured rather than predicted. The
    probe is time-boxed rather than fixed-size: a fixed sample is most
    expensive exactly on the logs where the warning matters. Logs cheap
    enough simply finish inside the budget and come back ``complete`` —
    which is most of them.

    Returns plain numbers (not the clustering) so the cache stays small;
    a completed probe means the real run will be about as quick.
    """
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    _log, tree = _log_and_tree(
        log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
        _file_hash,
    )
    # 10s, not 5: below that the prompt costs more attention than it saves,
    # since reading it and deciding takes about that long anyway. A log whose
    # replay fits inside the budget is simply computed and never interrupts.
    est = _complexity.estimate_replay(df, tree, time_budget=10.0)
    return {
        "complete": est.complete,
        "estimated_total_s": est.estimated_total_s,
        "sampled_cases": est.sampled_cases,
        "total_cases": est.total_cases,
        "noise_rate": est.noise_rate,
    }


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _log_is_interval(log_bytes: bytes, log_kind: str, csv_columns,
                     _file_hash: str) -> bool:
    """Whether the log carries two timestamps per event (a start_timestamp).

    Matches :func:`build_fact_table`'s criterion — an interval log is one
    whose DataFrame has a ``start_timestamp`` column — but detects it
    without a full parse (this is read on every sidebar render, before
    mining). A CSV is an interval log exactly when its column mapping names
    a start timestamp (:func:`_format_csv_df` writes the column then, and
    only then); an XES only yields that column when it declares a
    ``start_timestamp`` attribute, which then appears literally in the XML.
    Lifecycle start/complete logs, as elsewhere in the app, count as single.
    """
    if log_kind in _TABLE_KINDS:
        return bool(_csv_start_col(csv_columns))
    try:
        return b"start_timestamp" in _plain_xes_bytes(log_bytes, log_kind)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Log filters (Model + Scenarios): a pre-mining transform of the event log.
# ---------------------------------------------------------------------------

def _apply_rename(df, rename_map):
    """Return ``df`` with ``concept:name`` relabelled via ``rename_map``
    (``{original: new}``), leaving unmapped activities untouched.

    A new frame — never mutate the (cached) input in place. Two originals
    mapped to the same new name merge into one activity, which is a deliberate
    use of renaming (e.g. collapsing lifecycle variants)."""
    if not rename_map:
        return df
    return df.assign(**{
        "concept:name": df["concept:name"].map(
            lambda v: rename_map.get(v, v))})


def _as_hashable(value):
    """Deep-convert lists to tuples, so a value that has been through JSON is
    hashable again.

    A saved project round-trips ``filter_spec`` through JSON, which turns every
    tuple into a list — and ``filter_spec`` is documented as hashable because
    it is part of a ``@st.cache_data`` key and is fingerprinted with ``repr``.
    A one-level ``tuple(tuple(p) for p in ...)`` is not enough: it fixes the
    ``(key, value)`` pairs but leaves each value a list, so a resumed
    ``variant_cap`` whose ``base_spec`` was non-empty came back unhashable and
    with a different repr from the one that was saved — which silently changed
    every fingerprint derived from it, so the cost screen re-asked for consent
    it had already been given."""
    if isinstance(value, (list, tuple)):
        return tuple(_as_hashable(v) for v in value)
    return value


def _apply_log_filters(log, filter_spec):
    """Apply the sidebar activity rename + log filters to a DataFrame log
    before mining.

    ``filter_spec`` is a hashable, sorted tuple of ``(key, value)`` pairs (or
    empty, which is a no-op) so it can be part of a ``@st.cache_data`` key.
    Applied in order:

    * ``rename_map`` (tuple of ``(original, new)`` pairs) — relabel activities
      FIRST, so every downstream step (and the mined model + exports) sees the
      new names;
    * ``collapse_repeats`` ``(activities | None, within_s | None, keep,
      sum_columns)`` — runs of one activity in a case collapse to their
      first or last event, or merge into one (cost columns summed)
      (``pm4py_ucm.util.repeats``);
    * ``start_activities`` / ``end_activities`` (tuples), ``length_range``
      ``(lo, hi)``, ``require_activities`` (+ ``require_mode`` ``"any"`` /
      ``"all"``), ``forbid_activities`` — the Cleaning tab's whole-case
      filters (``pm4py_ucm.util.case_filters``): complete cases, trace
      length, cases with / without activities;
    * ``attr_expr`` (ƒ string) — keep cases whose per-case predicate is
      true, e.g. ``attr("Channel") == "Web"``, ``attr("amount") > 500 and
      duration() < 30`` or ``starts_with("A") and not ends_with("Z")``.
      Evaluated on the case as recorded (after the rename only), so
      ``contains`` / ``starts_with`` / ``ends_with`` / ``duration()`` are
      not changed by the activity filters below;
    * ``activity_cap`` (tuple of names) — the one-click activity reduction:
      the activity NAMES it selected, not a rank range to be re-read
      against whatever the log looks like later;
    * ``activity_ranks`` ``(lo, hi)`` — keep activities whose 1-based
      frequency rank falls in ``[lo, hi]`` (rank 1 = most frequent), so a
      range slider can keep the most, the least, or a middle band;
    * ``exclude_activities`` (tuple) — drop these activity names;
    * ``time_from`` / ``time_to`` (``"%Y-%m-%d %H:%M:%S"`` strings) +
      ``time_mode`` (one of ``pm4py_ucm.util.timing.TIME_MODES``) — keep
      the cases (or, for ``events``, the events) in the window;
    * ``duration_pct`` ``(lo, hi)`` — keep cases whose end-to-end cycle time
      (earliest start to latest completion; first to last event on a log
      without start timestamps) falls in the ``[lo, hi]`` percentile band
      of the remaining cases (0 = fastest, 100 = slowest);
    * ``variant_cap`` ``(lo, hi, base_spec)`` — the one-click variant
      reduction from the cost screen. Keeps the CASES that variants
      ``lo…hi`` selected on the renamed log filtered by ``base_spec`` (the
      spec in force when it was clicked), so no other filter can widen it;
    * ``variant_ranks`` ``(lo, hi)`` — keep trace variants ranked in
      ``[lo, hi]`` by frequency.

    This is the order of the *Filter the log…* window's tabs.
    Activity filters remove the matching events from every trace (the process
    then flows around them); the model is re-mined on the filtered log.
    """
    if not filter_spec:
        return log
    spec = dict(filter_spec)
    df = log if isinstance(log, pd.DataFrame) else pm4py.convert_to_dataframe(log)

    # The cost model (#175 stage 1, a JSON string so the spec stays
    # hashable) prices every event BEFORE anything else: its rates name the
    # real performers, which the privacy step below replaces, and a later
    # filter must not change what an event cost. Activities are named as
    # the model shows them (after the rename).
    model_json = spec.get("cost_model")
    if model_json:
        import json
        from pm4py_ucm.algo.cost_model import CostModel, apply_cost_model
        df = apply_cost_model(df, CostModel.from_dict(json.loads(model_json)),
                              rename_map=spec.get("rename_map"))

    # Privacy (#186): pseudonymise FIRST, on the whole log, so the numbering
    # (Case 1 = the first case, Resource 1 = the busiest) never depends on
    # another filter, and every later filter, view and export sees only
    # pseudonyms. Values the filters name are stated in pseudonyms too.
    priv = spec.get("pseudonymise")
    if priv:
        from pm4py_ucm.util.privacy import pseudonymise
        opts = dict(priv)
        df = pseudonymise(
            df, cases=bool(opts.get("cases", True)),
            resources=bool(opts.get("resources", True)),
            roles=bool(opts.get("roles", False)),
            attributes=dict(opts.get("attributes") or ()),
            time_shift=bool(opts.get("time_shift", False)),
            case_jitter=int(opts.get("case_jitter") or 0),
            seed=int(opts.get("seed") or 0))[0]
    rename = spec.get("rename_map")
    if rename:
        df = _apply_rename(df, dict(rename))

    # The order is the filter window's tab order (V7, #190 follow-up):
    # rename, cleaning and ƒ on the case as recorded, activities, time
    # window, cycle time, then the variant reduction and ranks. The
    # case-level filters come before the activity filters so they read the
    # case as it happened, not what is left of it.
    renamed = df
    # Repeated events (#184): runs of one activity collapse to one event
    # (first, last or merged) right after the rename, before every other
    # filter — so "Save" and "Save draft" renamed alike count as a repeat,
    # and excluding an activity later cannot join two runs into one.
    rep = spec.get("collapse_repeats")
    if rep:
        from pm4py_ucm.util.repeats import collapse_repeats
        sums = tuple(rep[3]) if len(rep) > 3 else ()
        if model_json and rep[2] == "merge":
            # A merged event costs what its parts cost.
            sums = tuple(dict.fromkeys(sums + ("cost:model",)))
        df = collapse_repeats(df, rep[0] or None, rep[1], rep[2],
                              {c: "sum" for c in sums} or None)
    # Cleaning (#185): whole cases by how they start and end, their length,
    # and the activities they contain — on the case as recorded.
    starts_, ends_ = spec.get("start_activities"), spec.get("end_activities")
    if starts_ or ends_:
        from pm4py_ucm.util.case_filters import filter_endpoints
        df = filter_endpoints(df, starts_, ends_)
    length = spec.get("length_range")
    if length:
        from pm4py_ucm.util.case_filters import filter_trace_length
        df = filter_trace_length(df, length[0], length[1])
    required = spec.get("require_activities")
    if required:
        from pm4py_ucm.util.case_filters import filter_cases_with
        df = filter_cases_with(df, required, spec.get("require_mode") or "any")
    forbidden = spec.get("forbid_activities")
    if forbidden:
        from pm4py_ucm.util.case_filters import filter_cases_without
        df = filter_cases_without(df, forbidden)
    # Attribute predicate (the ƒ language): keep the cases whose per-case
    # expression is true — e.g. attr("Channel") == "Web", attr("amount") > 500
    # and duration() < 30. Reuses the dashboards' fact table + formula
    # evaluator so the same grammar works here. Applied before the cycle-time
    # and variant filters so those populations are the attribute-filtered cases.
    attr_expr = spec.get("attr_expr")
    if attr_expr and str(attr_expr).strip():
        from pm4py_ucm.algo.dashboards import predicate_case_ids
        keep_ids = set(predicate_case_ids(df, str(attr_expr)))
        df = df[df["case:concept:name"].isin(keep_ids)]

    ranks = spec.get("activity_ranks")
    exclude = spec.get("exclude_activities")
    acap = spec.get("activity_cap")
    if ranks or exclude or acap:
        counts = df["concept:name"].value_counts()  # descending frequency
        keep = set(counts.index)
        if ranks:
            lo, hi = ranks
            keep = set(counts.index[lo - 1:hi])
        # The one-click activity reduction names its activities outright, for
        # the same reason ``variant_cap`` names its cases: a rank range is
        # relative to a population, and every other filter moves it.
        if acap:
            keep &= set(acap)
        keep -= set(exclude or ())
        df = pm4py.filter_event_attribute_values(
            df, "concept:name", keep, level="event", retain=True)

    # The time window: after the case attributes and before the cycle-time
    # and variant filters, so their populations (the percentile band, the
    # variant ranks) are the cases in the window, as the filter window shows
    # them. Before #190 it came last, which ranked variants on one
    # population and applied the ranks to another.
    t_from, t_to = spec.get("time_from"), spec.get("time_to")
    if t_from or t_to:
        from pm4py_ucm.util.timing import filter_time_window
        df = filter_time_window(df, t_from, t_to,
                                spec.get("time_mode", "traces_intersecting"))
    # End-to-end cycle-time band: keep cases whose per-case duration falls
    # in the [lo, hi] percentile of the remaining cases — 0 = fastest, 100 =
    # slowest. The duration is the package's one definition (earliest start
    # to latest completion), the same the dashboards, the family report and
    # the partition advisor show. Applied before the variant filter so the
    # variant options are computed on the same population.
    dpct = spec.get("duration_pct")
    if dpct:
        lo_pct, hi_pct = dpct
        from pm4py_ucm.util.timing import case_durations
        # Stable, so tied cases keep their order in the log.
        dur = case_durations(df).sort_values(kind="stable")  # fastest first
        n = len(dur)
        if n:
            lo_i = int(lo_pct / 100.0 * n)          # floor
            hi_i = int(hi_pct / 100.0 * n)
            if hi_pct / 100.0 * n > hi_i:           # ceil, so 100 keeps the last
                hi_i += 1
            keep_cases = set(dur.index[lo_i:hi_i])
            df = df[df["case:concept:name"].isin(keep_cases)]

    # A one-click variant reduction from the cost screen, bound to the CASES
    # it selected rather than to a rank range re-evaluated later. Ranks are
    # relative to a population, and every filter above shrinks that
    # population: on a log where projecting onto the top 50 activities
    # collapses 7,223 distinct sequences to 1,200, a later re-read of "keep
    # the top 2,000" selects all 1,200 — the reduction silently becomes a
    # no-op and every case it had dropped comes back. ``base`` is the spec
    # that was in force at the moment the reduction was clicked, so the
    # selection is recomputed against exactly the log the user was looking
    # at and then applied as a case filter, which survives any later filter.
    # ``base`` never contains ``variant_cap`` (so this cannot recurse) nor
    # ``rename_map`` (already applied to ``renamed``), and it is applied to
    # ``renamed`` — the log as it stood before any filter — so the selection
    # does not depend on where in the order this step runs.
    vcap = spec.get("variant_cap")
    if vcap:
        lo, hi, base = vcap
        base_df = _apply_log_filters(renamed, tuple(p for p in _as_hashable(base) if p[0] != "pseudonymise"))
        ranked = sorted(pm4py.get_variants(base_df).items(),
                        key=lambda kv: kv[1], reverse=True)
        selected = [k for k, _ in ranked[lo - 1:hi]]
        if selected:
            kept = pm4py.filter_variants(base_df, selected, retain=True)
            df = df[df["case:concept:name"].isin(
                set(kept["case:concept:name"]))]

    vranks = spec.get("variant_ranks")
    if vranks:
        lo, hi = vranks
        ranked = sorted(pm4py.get_variants(df).items(),
                        key=lambda kv: kv[1], reverse=True)
        selected = [k for k, _ in ranked[lo - 1:hi]]
        if selected:
            df = pm4py.filter_variants(df, selected, retain=True)


    return df


def _filter_summary(filter_spec) -> str:
    """A short human label for the active log filters (empty when none) —
    e.g. ``"activities 5–15, −2 activities, variants 1–20, 2022-09→2023-01"``.
    Used to name a pinned filtered model."""
    if not filter_spec:
        return ""
    spec = dict(filter_spec)
    parts = []
    if "variant_cap" in spec:
        parts.append(f"top {spec['variant_cap'][1]:,} variants as applied")
    if "activity_cap" in spec:
        parts.append(
            f"top {len(spec['activity_cap']):,} activities as applied")
    if "activity_ranks" in spec:
        lo, hi = spec["activity_ranks"]
        parts.append(f"activities {lo}–{hi}")
    if "exclude_activities" in spec:
        n = len(spec["exclude_activities"])
        parts.append(f"−{n} activit{'y' if n == 1 else 'ies'}")
    if spec.get("attr_expr"):
        _expr = str(spec["attr_expr"]).strip()
        parts.append(f"ƒ {_expr if len(_expr) <= 30 else _expr[:29] + '…'}")
    if "duration_pct" in spec:
        lo, hi = spec["duration_pct"]
        parts.append(f"cycle {lo}–{hi}%")
    if "variant_ranks" in spec:
        lo, hi = spec["variant_ranks"]
        parts.append(f"variants {lo}–{hi}")
    if "time_from" in spec or "time_to" in spec:
        lo = (spec.get("time_from") or "")[:10]
        hi = (spec.get("time_to") or "")[:10]
        parts.append(f"{lo}→{hi}")
    if "rename_map" in spec:
        n = len(spec["rename_map"])
        parts.append(f"renamed {n} activit{'y' if n == 1 else 'ies'}")
    return ", ".join(parts)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _activity_names(log_bytes: bytes, log_kind: str, csv_columns,
                    _file_hash: str) -> List[str]:
    """The log's original activity names by descending frequency — the rows
    the activity-rename editor offers (before any rename or filter)."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    return list(df["concept:name"].value_counts().index)


def _parse_rename_upload(uploaded) -> Dict[str, str]:
    """Parse an uploaded activity-rename mapping into ``{original: new}``.

    Accepts JSON (an ``{"old": "new", ...}`` object) or CSV (first column =
    original, second = new; the first pair may be the original,new or
    old,new header). Blank / NaN new names are dropped."""
    raw = uploaded.getvalue()
    name = (uploaded.name or "").lower()
    if name.endswith(".json"):
        import json
        obj = json.loads(raw.decode("utf-8"))
        if not isinstance(obj, dict):
            raise ValueError(
                "JSON must be an object of \"original\": \"new\" pairs, "
                f"not a {type(obj).__name__}.")
        return {str(k): str(v).strip() for k, v in obj.items()
                if str(v).strip()}
    dfu = pd.read_csv(io.BytesIO(raw), header=None, dtype=str,
                      keep_default_na=False)
    out: Dict[str, str] = {}
    for pos, row in dfu.iterrows():
        if len(row) < 2:
            continue
        old, new = str(row.iloc[0]).strip(), str(row.iloc[1]).strip()
        if pos == 0 and old.lower() in {"original", "old"} and new.lower() == "new":
            continue
        if old and new and old != new:
            out[old] = new
    return out


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _log_filter_options(log_bytes: bytes, log_kind: str, csv_columns,
                        rename_spec: Tuple, _file_hash: str,
                        privacy: Tuple = ()):
    """Upstream choices for the log-filter UI, from the log after only the
    activity **rename** is applied (rename is the first transform, so the
    filter's activity/date/variant choices are stated in the new names): the
    activity names by descending frequency, the date span (ISO ``YYYY-MM-DD``
    strings, or ``None``), and the total case and event counts (for the Model
    view's now/total metrics). The variant count and per-rank case coverage
    are *not* here — they depend on the activity + date filters, so they are
    recomputed by :func:`_variant_filter_options`. Cached; only read when
    filtering is enabled."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if privacy:          # the dates the Time tab offers, shifted (#186)
        df = _apply_log_filters(df, (("pseudonymise", privacy),))
    if rename_spec:
        df = _apply_rename(df, dict(rename_spec))
    acts = list(df["concept:name"].value_counts().index)
    ts = pd.to_datetime(df["time:timestamp"], utc=True, errors="coerce")
    dmin = ts.min()
    if "start_timestamp" in df.columns:
        # A case starts at its earliest valid start (``timing.case_bounds``:
        # a start after its completion, or missing, counts as the
        # completion), which can be a day before the first completion.
        # The earliest of them needs no grouping by case.
        start = pd.to_datetime(df["start_timestamp"], utc=True,
                               errors="coerce")
        earliest = start.where(start <= ts, ts).min()
        if pd.notna(earliest) and (pd.isna(dmin) or earliest < dmin):
            dmin = earliest
    dmax = ts.max()
    return (acts,
            None if pd.isna(dmin) else dmin.date().isoformat(),
            None if pd.isna(dmax) else dmax.date().isoformat(),
            int(df["case:concept:name"].nunique()), int(len(df)))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _ranked_activities(log_bytes: bytes, log_kind: str, csv_columns,
                       filter_spec: Tuple, _file_hash: str):
    """Activity names by descending frequency on the log **as ``filter_spec``
    leaves it** — the ranking the cost screen's counts are quoting.

    :func:`_log_filter_options` ranks on the renamed-but-unfiltered log, which
    is right for a slider whose full range must span every activity. This one
    is for the gate's one-click reduction, which has to record the names it is
    actually offering ("the 50 most frequent activities **of 224**")."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if filter_spec:
        df = _apply_log_filters(df, filter_spec)
        if not isinstance(df, pd.DataFrame):
            df = pm4py.convert_to_dataframe(df)
    if df is None or len(df) == 0:
        return ()
    return tuple(df["concept:name"].value_counts().index)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _variant_filter_options(log_bytes: bytes, log_kind: str, csv_columns,
                            partial_spec: Tuple, _file_hash: str):
    """The variant count and per-rank cumulative case coverage, computed on
    the log **after** the activity + date filters in ``partial_spec`` are
    applied — so both reflect the current upstream filtering (excluding an
    activity or narrowing the date range changes which traces, hence which
    variants, exist). ``partial_spec`` is the hashable filter tuple with any
    ``variant_ranks`` removed.

    Returns ``(n_variants, variant_cum)`` where ``variant_cum[r - 1]`` is the
    percentage of (filtered) cases covered by the ``r`` most-frequent
    variants. Tie order does not matter: the cumulative sum at each rank is
    the same regardless."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if partial_spec:
        df = _apply_log_filters(df, partial_spec)
        if not isinstance(df, pd.DataFrame):
            df = pm4py.convert_to_dataframe(df)
    if df is None or len(df) == 0:
        return 0, ()
    ordered = df.sort_values(["case:concept:name", "time:timestamp"])
    variants = ordered.groupby("case:concept:name")["concept:name"].agg(tuple)
    vsizes = variants.value_counts()  # descending
    total_cases = int(vsizes.sum()) or 1
    variant_cum = tuple(
        round(c / total_cases * 100.0, 1)
        for c in vsizes.cumsum().tolist())
    return int(vsizes.size), variant_cum


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _filter_counts(log_bytes: bytes, log_kind: str, csv_columns,
                   filter_spec: Tuple, _file_hash: str):
    """``(cases, events, activities, variants)`` of the log as
    ``filter_spec`` leaves it: the filter window's live summary. Cheap next
    to mining (one filter pass and a group-by), and cached per spec."""
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    if df is None or len(df) == 0:
        return 0, 0, 0, 0
    ordered = df.sort_values(["case:concept:name", "time:timestamp"],
                             kind="stable")
    n_var = int(ordered.groupby("case:concept:name", sort=False)
                ["concept:name"].agg(tuple).nunique())
    return (int(df["case:concept:name"].nunique()), int(len(df)),
            int(df["concept:name"].nunique()), n_var)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _activity_counts(log_bytes: bytes, log_kind: str, csv_columns,
                     filter_spec: Tuple, _file_hash: str):
    """``((activity, events), …)`` by descending frequency on the log as
    ``filter_spec`` leaves it: the population the activity filters rank
    (the rename and a one-click variant reduction applied, nothing else)."""
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    counts = df["concept:name"].value_counts()
    return tuple((str(a), int(n)) for a, n in counts.items())


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _case_start_histogram(log_bytes: bytes, log_kind: str, csv_columns,
                          filter_spec: Tuple, _file_hash: str):
    """Cases starting per day, week or month (whichever gives a readable
    number of bars) on the log as ``filter_spec`` leaves it — the time
    window's backdrop. Returns ``(rows, unit)``, ``rows`` a tuple of
    ``(period_start_iso, cases)``."""
    from pm4py_ucm.util.timing import case_bounds
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    if df is None or len(df) == 0:
        return (), "month"
    first, _ = case_bounds(df)
    first = first.dropna()
    if first.empty:
        return (), "month"
    span = (first.max() - first.min()).days
    unit, freq = (("day", "D") if span <= 62 else
                  ("week", "W-MON") if span <= 730 else ("month", "MS"))
    naive = first.dt.tz_convert(None)
    per = naive.dt.to_period("D" if freq == "D" else
                             "W-SUN" if freq == "W-MON" else "M").dt.start_time
    counts = per.value_counts().sort_index()
    return (tuple((t.date().isoformat(), int(n)) for t, n in counts.items()),
            unit)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _duration_percentiles(log_bytes: bytes, log_kind: str, csv_columns,
                          filter_spec: Tuple, _file_hash: str):
    """Case duration (seconds) at each percentile 0…100 of the log as
    ``filter_spec`` leaves it, so the cycle-time band can say what it keeps
    ("2.1 d to 9.4 d"). Empty when the log has no cases."""
    from pm4py_ucm.util.timing import case_durations
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    if df is None or len(df) == 0:
        return ()
    dur = case_durations(df).dropna()
    if dur.empty:
        return ()
    return tuple(float(x) for x in dur.quantile([i / 100 for i in range(101)]))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _case_attribute_info(log_bytes: bytes, log_kind: str, csv_columns,
                         filter_spec: Tuple, _file_hash: str):
    """The case attributes of the log as ``filter_spec`` leaves it, as the
    ƒ language sees them: one dict per attribute with ``name`` (without the
    ``case:`` prefix), ``type`` (``"integer"`` = numeric, else categorical),
    ``distinct``, ``missing_pct``, and either ``values`` (categorical: every
    value with its case count, most frequent first) or ``min`` / ``median``
    / ``max`` (numeric). For the filter window's attribute list, its
    examples, and the check that a predicate names real values."""
    import warnings
    from pm4py_ucm.algo.discovery.families import detect_case_attributes
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    if df is None or len(df) == 0:
        return ()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            specs, raw = detect_case_attributes(df)
    except Exception:
        return ()
    if not specs or raw is None:
        return ()
    out = []
    for spec in sorted(specs.values(), key=lambda x: x.source_name):
        col = spec.source_name
        if col not in raw.columns:
            continue
        ser = raw[col]
        row = {"name": col[len("case:"):] if col.startswith("case:") else col,
               "type": spec.type, "distinct": int(ser.nunique(dropna=True)),
               "missing_pct": round(float(ser.isna().mean()) * 100, 1)}
        if spec.type == "integer":
            num = pd.to_numeric(ser, errors="coerce").dropna()
            row.update(min=float(num.min()) if len(num) else None,
                       median=float(num.median()) if len(num) else None,
                       max=float(num.max()) if len(num) else None)
        else:
            vc = ser.dropna().astype(str).value_counts()
            row["values"] = tuple((str(v), int(n)) for v, n in vc.items())
        out.append(row)
    return tuple(out)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _endpoint_counts(log_bytes: bytes, log_kind: str, csv_columns,
                     filter_spec: Tuple, _file_hash: str):
    """``(starts, ends)``: ``((activity, cases), …)`` most frequent first —
    which activities the cases of the log as ``filter_spec`` leaves it
    start and end with (``pm4py_ucm.util.timing.endpoint_activities``)."""
    from pm4py_ucm.util.timing import endpoint_activities
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    if df is None or len(df) == 0:
        return (), ()
    return tuple(tuple((str(a), int(n)) for a, n in
                       endpoint_activities(df, last=last).items())
                 for last in (False, True))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _trace_length_stats(log_bytes: bytes, log_kind: str, csv_columns,
                        filter_spec: Tuple, _file_hash: str):
    """``(min, median, max)`` events per case of the log as ``filter_spec``
    leaves it — the Cleaning tab's length slider. ``(0, 0, 0)`` if empty."""
    from pm4py_ucm.util.case_filters import trace_lengths
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    if df is None or len(df) == 0:
        return 0, 0, 0
    n = trace_lengths(df)
    return int(n.min()), float(n.median()), int(n.max())


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _privacy_mapping(log_bytes: bytes, log_kind: str, csv_columns,
                     privacy: Tuple, _file_hash: str):
    """The mapping (original → pseudonym) the Privacy step makes with these
    settings (#186): ``pm4py_ucm.pseudonymise``'s second result. ``None``
    for no settings."""
    if not privacy:
        return None
    from pm4py_ucm.util.privacy import pseudonymise
    from ucm_app.filterwin import privacy_kwargs
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    return pseudonymise(df, **privacy_kwargs(privacy))[1]


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _privacy_columns(log_bytes: bytes, log_kind: str, csv_columns,
                     _file_hash: str):
    """What the Privacy tab lists (#186): ``(rows, counts)`` with ``rows`` =
    ``(column, "case"|"event", numeric, distinct values, examples)`` for
    every attribute column, and ``counts`` = cases, resources and roles
    (``None`` for a column the log lacks) and whether it has start
    timestamps."""
    from pm4py_ucm.util.privacy import core_columns
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    core = set(core_columns(df))
    case = df["case:concept:name"]
    rows = []
    for col in df.columns:
        if col in core:
            continue
        s = df[col]
        numeric = (pd.api.types.is_numeric_dtype(s)
                   and not pd.api.types.is_bool_dtype(s))
        try:
            per_case = int(s.groupby(case).nunique(dropna=True).max() or 0) <= 1
        except TypeError:          # unhashable cells
            per_case = False
        vals = s.dropna().astype(str).unique()[:3]
        ex = ", ".join(v if len(v) <= 18 else v[:17] + "…" for v in vals)
        rows.append((str(col), "case" if per_case else "event", bool(numeric),
                     int(s.nunique(dropna=True)), ex))

    def _n(c):
        return int(df[c].nunique(dropna=True)) if c in df.columns else None
    counts = {"cases": int(case.nunique()), "resources": _n("org:resource"),
              "roles": _n("org:role"),
              "interval": "start_timestamp" in df.columns}
    return tuple(rows), counts


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _guide_log_facts(log_bytes: bytes, log_kind: str, csv_columns,
                     filter_spec: Tuple, _file_hash: str,
                     case_attributes: Tuple = (), cost_columns: Tuple = ()):
    """The facts 🧭 Next steps reads from the log as ``filter_spec`` leaves
    it (#194): ``ucm_app.guide.log_facts``, linear in the log, cached per
    filter so opening the window costs nothing after the first time."""
    from ucm_app.guide import log_facts
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    return log_facts(df, case_attributes, cost_columns)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _tutorial_log_facts(log_bytes: bytes, log_kind: str, csv_columns,
                        filter_spec: Tuple, _file_hash: str,
                        cost_columns: Tuple = (), resource_attribute: str = "",
                        calendar_json: str = "",
                        dropped_case_ids: Tuple[str, ...] = ()):
    """The ranked lists the tutorial's questions read (#294):
    ``ucm_app.tutorial.log_facts`` on the log as ``filter_spec`` leaves it,
    with the performer attribute, cost columns and calendar in force, so
    the right answers are the numbers the views show. Without
    ``dropped_case_ids``, the cases the *Infrequent paths* controls
    dropped: the map and its overlay are not about them."""
    import json
    from ucm_app.tutorial import log_facts
    df = _without_cases(_filtered_log_df(
        log_bytes, log_kind, csv_columns, filter_spec, _file_hash),
        dropped_case_ids)
    return log_facts(df, cost_columns, resource_attribute or None,
                     json.loads(calendar_json) if calendar_json else None)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _repeat_stats(log_bytes: bytes, log_kind: str, csv_columns,
                  filter_spec: Tuple, _file_hash: str,
                  activities: Optional[Tuple[str, ...]] = None,
                  within: Optional[float] = None):
    """What *Repeated events* (#184) would remove from the log as
    ``filter_spec`` leaves it: ``(rows, cases_affected, n_events, n_cases,
    interval)`` with ``rows`` = ``(activity, runs, events_removed, cases)``
    most removed first, and ``interval`` whether the log has start
    timestamps (a merge then spans its run)."""
    from pm4py_ucm.util.repeats import repeat_summary
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    if df is None or len(df) == 0:
        return (), 0, 0, 0, False
    summ = repeat_summary(df, activities, within)
    rows = tuple((str(a), int(r.runs), int(r.events_removed), int(r.cases))
                 for a, r in summ.iterrows())
    return (rows, int(summ.attrs.get("cases", 0)), int(len(df)),
            int(df["case:concept:name"].nunique()),
            "start_timestamp" in df.columns
            and bool(df["start_timestamp"].notna().any()))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _filtered_log_export(log_bytes: bytes, log_kind: str, csv_columns,
                         filter_spec: Tuple, _file_hash: str,
                         dropped_case_ids: Tuple[str, ...] = ()):
    """Serialize the (optionally filtered) event log as ``(xes_bytes,
    csv_bytes, n_cases, n_events)`` for download.

    Applies the same :func:`_apply_log_filters` transform used before mining,
    so the exported log is exactly the one the Model view mined from, and
    leaves out ``dropped_case_ids``: the cases the *Infrequent paths*
    controls dropped, which the model shown is not about. Cached on the log
    + filter + those ids, and built only when the user asks (XES
    serialization is not free on a large log)."""
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if filter_spec:
        df = _apply_log_filters(df, filter_spec)
        if not isinstance(df, pd.DataFrame):
            df = pm4py.convert_to_dataframe(df)
    df = _without_cases(df, dropped_case_ids)
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    with tempfile.TemporaryDirectory() as td:
        xes_path = Path(td) / "log.xes"
        pm4py.write_xes(df, str(xes_path), case_id_key="case:concept:name")
        xes_bytes = xes_path.read_bytes()
    n_cases = int(df["case:concept:name"].nunique())
    return xes_bytes, csv_bytes, n_cases, int(len(df))


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _export_check(log_bytes: bytes, log_kind: str, csv_columns,
                  filter_spec: Tuple, _file_hash: str,
                  dropped_case_ids: Tuple[str, ...] = (),
                  min_group: int = 5, cost_columns: Tuple[str, ...] = ()):
    """The export check (#264) of the log a download would carry: the log
    behind ``filter_spec`` without ``dropped_case_ids``, read exactly as
    :func:`_filtered_log_export` writes it. Its treatments come from the
    spec's privacy step. ``pm4py_ucm.export_check``'s result."""
    from pm4py_ucm.util.privacy import export_check
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if filter_spec:
        df = _apply_log_filters(df, filter_spec)
        if not isinstance(df, pd.DataFrame):
            df = pm4py.convert_to_dataframe(df)
    df = _without_cases(df, dropped_case_ids)
    return export_check(df, dict(filter_spec).get("pseudonymise"),
                        min_group=min_group, cost_columns=cost_columns)


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _variant_log_export(synth_fingerprint: str, picks: Tuple[str, ...],
                        log_bytes: bytes, log_kind: str, csv_columns,
                        filter_spec: Tuple, _file_hash: str, _clustering):
    """The event log cut down to the cases in ``picks``, as
    ``(xes_bytes, csv_bytes, n_cases, n_events)``.

    Built from the SAME filtered log the scenarios were mined from, so the
    result re-mines into the model the user is looking at. Cached on the
    synthesis fingerprint plus the selection, and only when asked: XES
    serialization is not free on a large log.
    """
    df = _filtered_log_df(log_bytes, log_kind, csv_columns, filter_spec,
                          _file_hash)
    sub = pm4py_ucm.filter_log_by_variants(df, _clustering, picks)
    csv_bytes = sub.to_csv(index=False).encode("utf-8")
    with tempfile.TemporaryDirectory() as td:
        xes_path = Path(td) / "log.xes"
        pm4py.write_xes(sub, str(xes_path), case_id_key="case:concept:name")
        xes_bytes = xes_path.read_bytes()
    return (xes_bytes, csv_bytes,
            int(sub["case:concept:name"].nunique()), int(len(sub)))


#: Columns of the event table that are never performers.
_NOT_PERFORMERS = {"case:concept:name", "concept:name", "time:timestamp",
                   "start_timestamp", "lifecycle:transition"}


@st.cache_data(show_spinner=False, ttl=_CACHE_TTL)
def _performer_candidates(log_bytes: bytes, log_kind: str, csv_columns,
                          _file_hash: str) -> List[Dict]:
    """The log's attributes that could say *who executes* each activity
    (the UCM components), best first (#191).

    Only event-level attributes count: a ``case:`` attribute, a number (a
    cost, a measure), a date or an identifier-like column (one value per
    event or so) is left out. An attribute that never changes within a case
    is kept but marked ``case_level``: it describes the case, not who works
    on it. ``clean`` is the share of activities whose events carry one
    dominant value (at least 90 % of them); ranking is by ``clean``, then by
    fewer values.
    """
    df = _load_log_df(log_bytes, log_kind, csv_columns, _file_hash)
    if df.empty:
        return []
    case, act = df["case:concept:name"], df["concept:name"]
    rows = []
    for col in df.columns:
        name = str(col)
        if (name in _NOT_PERFORMERS or name.startswith("case:")
                or name.startswith("@@")):
            continue
        ser = df[col]
        if (pd.api.types.is_numeric_dtype(ser)
                and not pd.api.types.is_bool_dtype(ser)) \
                or pd.api.types.is_datetime64_any_dtype(ser):
            continue
        ser = ser.astype("string")
        n = int(ser.nunique(dropna=True))
        if n < 2 or n > max(50, 0.5 * len(df)):
            continue
        # The activity itself under another column name (a table's own
        # activity column, kept as an attribute) is not a performer. A role
        # that happens to match the activities one to one still is.
        if bool((ser.dropna() == act[ser.notna()].astype("string")).all()):
            continue
        case_level = bool((ser.groupby(case).nunique(dropna=True) <= 1).all())
        per_act = ser.groupby(act).nunique(dropna=True)
        dominant = ser.groupby(act).agg(
            lambda x: x.value_counts(normalize=True).iloc[0]
            if x.notna().any() else 0.0)
        rows.append({
            "attribute": name, "values": n,
            "per_activity": float(per_act.median()),
            "clean": float((dominant >= 0.9).mean()),
            "coverage": float(ser.notna().mean()),
            "case_level": case_level,
        })
    rows.sort(key=lambda r: (r["case_level"], -r["clean"], r["values"]))
    for i, r in enumerate(rows):
        r["recommended"] = (i == 0 and not r["case_level"]
                            and r["clean"] >= 0.5)
    return rows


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


# Imports from sibling modules that import this one back: placed after
# every definition so either module can be imported first (#196).
from ucm_app.mining import (
    _log_and_tree,
    _without_cases,
)
from ucm_app.logio import (
    _csv_start_col,
    _plain_xes_bytes,
)
from ucm_app.tables import (
    _read_log_for_scenarios,
)

