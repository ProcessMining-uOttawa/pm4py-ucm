"""The filters of a project: what is done to a log before it is mined.

A project stores them as ``filter_spec``, a list of ``[key, value]`` pairs.
The web app and the MCP server apply them here (#164); the exported script
carries its own copy, held to this one by the parity corpus.
"""
from __future__ import annotations

import pandas as pd
import pm4py


def apply_rename(df, rename_map):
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


def as_hashable(value):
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
        return tuple(as_hashable(v) for v in value)
    return value


def apply_log_filters(log, filter_spec):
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
        df = apply_rename(df, dict(rename))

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
        base_df = apply_log_filters(renamed, tuple(p for p in as_hashable(base) if p[0] != "pseudonymise"))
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


def filter_summary(filter_spec) -> str:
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
