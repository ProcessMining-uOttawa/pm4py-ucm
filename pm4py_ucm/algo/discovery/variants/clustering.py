"""Cluster an event log by concurrency-aware choice signatures.

Top-level entry point :func:`cluster` takes a log (a pm4py
``EventLog``-like object, a pandas ``DataFrame``, or a plain list of
``(case_id, [activities])`` tuples) and a process tree, and returns a
:class:`ClusteringResult` describing:

* the list of named variants (``v1``, ``v2``, …), each carrying the case
  IDs that fall into it, its choice signature, its partial-order
  expression, and a linearization count;
* the list of *non-conforming* case IDs whose traces could not be
  replayed cleanly on the tree;
* summary statistics — the **fitness percentage**, the
  sequence-variant vs choice-signature-variant counts, and the
  compression ratio between them. These numbers are the empirical
  payload of the scenario-synthesis pipeline.

The clustering is a hard partition: every case lives in exactly one
variant or in the noise bucket. Variants are sorted by descending
frequency before numbering, so ``v1`` is always the modal variant.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import choice_signature as _cs
from . import parses as _parses


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------

@dataclass
class Variant:
    """One concurrency-equivalent variant cluster.

    Attributes
    ----------
    variant_id
        Stable name (``"v1"``, ``"v2"``, …) assigned by
        :func:`cluster` in descending-frequency order.
    signature
        The canonical choice signature shared by every case in this
        cluster.
    case_ids
        Hard list of case IDs that fell into this cluster.
    frequency
        ``len(case_ids)`` — repeated as a field for convenience.
    partial_order_expression
        Compact textual partial-order rendering (e.g.
        ``"X -> (Y || Z)"``). Useful for the variant table and for
        :class:`UCM.ScenarioDef.description`.
    linearization_count
        Number of total orders consistent with this partial order; in
        other words, the number of sequence-variants that fold into
        this one concurrency-variant.
    sequence_variants
        How many *distinct sequence variants* (= distinct activity
        sequences) actually appeared in the log for this cluster.
        Always ``<= linearization_count``; the gap is "interleavings
        the model admits but the log never exhibited".
    loop_iteration_max
        For each LOOP tree node id encountered by traces in this
        variant, the maximum body-iteration count observed. Used by
        the scenario synthesizer to initialise the per-loop integer
        counter variable so the loop runs the right number of times.
        Empty when the variant traverses no loops.
    xor_branch_totals
        ``{xor_tree_node_id: {branch_idx: total_count_across_traces}}``.
        For an outside-loop XOR, ``total_count`` is just the number
        of cases in the cluster that picked that branch (and only
        one branch has a non-zero count). For an inside-loop XOR,
        it is the total number of evaluations summed across every
        trace's iterations — the scenario synthesizer uses the ratio
        ``n_branch / sum_branches`` to distribute branches across
        loop iterations via the loop counter, so a variant whose
        traces took branch 0 60% of the time and branch 1 40% gets
        roughly that split inside its scenario.
    """

    variant_id: str
    signature: tuple
    case_ids: List[str]
    frequency: int
    partial_order_expression: str
    linearization_count: int
    sequence_variants: int
    loop_iteration_max: Dict[int, int] = field(default_factory=dict)
    xor_branch_totals: Dict[int, Dict[int, int]] = field(default_factory=dict)


@dataclass
class ClusteringResult:
    """Aggregate output of :func:`cluster`.

    Carries enough information to drive scenario synthesis, write the
    case-to-variant CSV report, and report the empirical headline
    numbers for the paper."""

    variants: List[Variant]
    noise_case_ids: List[str]
    sequence_variant_count: int
    total_cases: int
    #: Subset of :attr:`noise_case_ids` whose replay was *truncated* by the
    #: per-trace state budget rather than refuted by the tree. Normally
    #: empty. Non-empty means the fitness figure understates the model —
    #: those cases were never actually judged — and the remedy is a larger
    #: ``max_replay_states``, not a different model.
    budget_exhausted_case_ids: List[str] = field(default_factory=list)

    @property
    def fitness_percentage(self) -> float:
        """Fraction of cases that replayed cleanly on the tree, in
        ``[0, 1]``. ``1 - fitness_percentage`` is the noise share."""
        if self.total_cases == 0:
            return 1.0
        fit = self.total_cases - len(self.noise_case_ids)
        return fit / self.total_cases

    @property
    def compression_ratio(self) -> float:
        """How much the concurrency-aware clustering shrinks the
        variant count vs naive sequence variants.

        ``1.0`` means no compression (every sequence variant is its own
        cluster); ``< 1.0`` is a reduction (lower is better). Returns
        ``1.0`` for empty results."""
        if self.sequence_variant_count == 0:
            return 1.0
        return len(self.variants) / self.sequence_variant_count


# ---------------------------------------------------------------------------
# Log normalisation
# ---------------------------------------------------------------------------

def _normalise_log(log: Any) -> List[Tuple[str, List[str]]]:
    """Coerce ``log`` to a list of ``(case_id, [activities])`` tuples.

    Accepts:

    * a list of ``(case_id, [activities])`` tuples — returned as-is;
    * a list of ``[activity]`` lists — each gets a synthetic
      ``"case_<i>"`` ID;
    * a pm4py ``EventLog`` — case IDs are taken from
      ``trace.attributes["concept:name"]`` if present, else synthetic;
    * a pandas ``DataFrame`` with ``case:concept:name`` / ``concept:name``
      / ``case_id`` / ``activity`` columns — auto-detected. The frame is
      sorted by timestamp (``time:timestamp`` or ``timestamp``) within
      each case if such a column exists."""
    # pandas DataFrame
    if hasattr(log, "columns") and hasattr(log, "iterrows"):
        return _normalise_dataframe(log)
    # pm4py EventLog: iterable of trace objects
    if hasattr(log, "__iter__"):
        out: List[Tuple[str, List[str]]] = []
        for i, trace in enumerate(log):
            # pm4py Trace
            if hasattr(trace, "attributes") and hasattr(trace, "_list"):
                case_id = str(trace.attributes.get("concept:name", f"case_{i}"))
                acts = [
                    str(ev.get("concept:name", "")) for ev in trace
                ]
                out.append((case_id, acts))
                continue
            # Tuple
            if isinstance(trace, tuple) and len(trace) == 2:
                cid, acts = trace
                out.append((str(cid), [str(a) for a in acts]))
                continue
            # Plain list of activities
            if isinstance(trace, (list, tuple)):
                out.append((f"case_{i}", [str(a) for a in trace]))
                continue
            raise TypeError(
                f"Unrecognised trace shape at index {i}: {type(trace).__name__}"
            )
        return out
    raise TypeError(f"Unrecognised log shape: {type(log).__name__}")


def _normalise_dataframe(df) -> List[Tuple[str, List[str]]]:
    cols = list(df.columns)
    case_col = next(
        (c for c in ("case:concept:name", "case_id", "case", "CaseID") if c in cols),
        None,
    )
    act_col = next(
        (c for c in ("concept:name", "activity", "Activity", "event") if c in cols),
        None,
    )
    ts_col = next(
        (c for c in ("time:timestamp", "timestamp", "Timestamp") if c in cols),
        None,
    )
    if case_col is None or act_col is None:
        raise ValueError(
            "DataFrame must have case + activity columns (case:concept:name / "
            "concept:name, or case_id / activity)."
        )
    work = df[[case_col, act_col] + ([ts_col] if ts_col else [])].copy()
    if ts_col:
        work = work.sort_values([case_col, ts_col], kind="stable")
    # For ordinary string ids the group positions are sufficient.
    # Keep pandas' group iteration for categorical and other id types
    # whose unused groups or string representation can differ.
    import pandas as pd
    grouped = work.groupby(case_col, sort=False)
    ids = work[case_col]
    if (not isinstance(ids.dtype, pd.CategoricalDtype)
            and pd.api.types.infer_dtype(ids, skipna=True) == "string"):
        activities = work[act_col].tolist()
        return [(str(cid), [str(activities[i]) for i in positions])
                for cid, positions in grouped.indices.items()]
    out: List[Tuple[str, List[str]]] = []
    for cid, group in grouped:
        out.append((str(cid), [str(a) for a in group[act_col].tolist()]))
    return out


# ---------------------------------------------------------------------------
# Cluster driver
# ---------------------------------------------------------------------------

def cluster(
    log: Any,
    tree,
    coarsen_loops: bool = True,
    progress_callback=None,
    parses: "Optional[_parses.ParseTable]" = None,
    max_replay_states: int = _cs.DEFAULT_MAX_REPLAY_STATES,
) -> ClusteringResult:
    """Replay every case in ``log`` on ``tree`` and group by signature.

    Parameters
    ----------
    log
        Event log in any of the forms accepted by :func:`_normalise_log`.
    tree
        A pm4py process tree (or any duck-type with ``operator`` /
        ``children`` / ``label``).
    coarsen_loops
        Passed straight through to :func:`choice_signature.replay`.
        ``True`` (default) collapses loop iterations to
        ``{0, 1, >=2}`` before clustering. Pass ``False`` to keep every
        loop iteration's internal choices distinct — useful for the
        loop-sensitivity row of the empirical table.
    progress_callback
        Optional ``callback(stage, done, total)`` fired per replayed
        case (throttled) — replay is the pipeline's dominant cost on
        large logs. See :mod:`pm4py_ucm.util.progress`.
    max_replay_states
        Per-trace budget for the replay's backtracking search, forwarded
        to :func:`choice_signature.replay`. Ignored when ``parses`` is
        supplied, since that table was already built under its own budget.
        Cases whose search is truncated by it land in
        :attr:`ClusteringResult.budget_exhausted_case_ids`, so a caller can
        tell "gave up" from "does not fit" and knows when raising this is
        the right response. Note that raising it mainly makes *failures*
        more expensive: every non-fitting trace spends the full budget
        before it is abandoned.
    parses
        Optional pre-built
        :class:`~pm4py_ucm.algo.discovery.variants.parses.ParseTable`.
        Replay is by far the most expensive step here, and traversal
        counting needs exactly the same parses, so a caller doing both
        can build the table once and pass it to each — otherwise the log
        is replayed twice. It must come from the **same tree** and the
        same ``coarsen_loops`` setting; sequences missing from it are
        replayed on demand.

    Returns
    -------
    ClusteringResult
        Hard partition over conforming cases, plus a noise bucket and
        summary statistics.
    """
    from ....util.progress import Ticker

    # A supplied table already carries the normalised log — turning a
    # DataFrame into cases costs more than the replay does on a log with
    # few distinct sequences, so it is not worth redoing.
    cases = (parses.cases if parses is not None and parses.cases is not None
             else _normalise_log(log))
    node_ids = _cs.assign_node_ids(tree)
    ticker = Ticker(progress_callback, "Replaying cases", len(cases))

    # First pass — replay every trace, bucket by signature.
    buckets: Dict[tuple, List[str]] = {}
    bucket_sequences: Dict[tuple, set] = {}
    bucket_loop_max: Dict[tuple, Dict[int, int]] = {}
    bucket_xor_totals: Dict[tuple, Dict[int, Dict[int, int]]] = {}
    noise: List[str] = []
    budget_exhausted: List[str] = []
    sequence_variants_seen: set = set()
    # A trace's parse is a function of its activity sequence alone, so
    # cases sharing a sequence are replayed once and the result reused.
    # The table is built by the shared pass in ``parses``, so a caller
    # that also computes traversal counts can hand the same table to
    # both and pay for the replay once — it is the most expensive step
    # in the package on a large log. The per-case loop below is
    # otherwise untouched: each case still contributes its own counts,
    # in the original order.
    table = parses if parses is not None else _parses.replay_sequences(
        tree, (seq for _cid, seq in cases), node_ids=node_ids,
        coarsen_loops=coarsen_loops, progress_callback=progress_callback,
        stage="Replaying variants",
        max_replay_states=max_replay_states,
    )
    for case_id, trace in cases:
        seq_key = tuple(trace)
        sequence_variants_seen.add(seq_key)
        parse = table.parses.get(seq_key)
        if parse is None:
            # A caller-supplied table that predates this log; replay the
            # straggler rather than silently dropping the case.
            parse = table.ensure(tree, seq_key, node_ids=node_ids)
        signature = parse.signature
        trace_loop_iters = parse.loop_iter_max
        trace_xor_counts = parse.xor_branch_counts
        if signature == _cs.NOFIT:
            noise.append(case_id)
            # Keep the two reasons apart: a truncated search is a budget
            # problem the caller can fix, not evidence about the model.
            if parse.budget_exhausted:
                budget_exhausted.append(case_id)
            ticker.tick()
            continue
        buckets.setdefault(signature, []).append(case_id)
        bucket_sequences.setdefault(signature, set()).add(seq_key)
        # Track per-cluster max loop iteration count for every LOOP node
        # this trace traversed. The scenario synthesizer initialises the
        # integer counter to this max so the loop runs at least as many
        # times as the heaviest trace in the cluster.
        cluster_loops = bucket_loop_max.setdefault(signature, {})
        for loop_nid, ic in trace_loop_iters.items():
            cluster_loops[loop_nid] = max(cluster_loops.get(loop_nid, 0), ic)
        # Track per-cluster per-XOR branch totals across traces. We
        # use the SUM (not max) so the ratio of per-branch counts
        # reflects the variant's empirical mix of branch choices —
        # which the synthesizer turns into iteration ranges via the
        # loop counter.
        cluster_xor = bucket_xor_totals.setdefault(signature, {})
        for xor_nid, branch_counts in trace_xor_counts.items():
            existing = cluster_xor.setdefault(xor_nid, {})
            for branch, cnt in branch_counts.items():
                existing[branch] = existing.get(branch, 0) + cnt
        ticker.tick()
    ticker.finish()

    # Second pass — order buckets by frequency, assign v1, v2, ...,
    # compute derived artifacts.
    ordered = sorted(buckets.items(), key=lambda kv: (-len(kv[1]), repr(kv[0])))
    variants: List[Variant] = []
    for i, (sig, case_ids) in enumerate(ordered):
        try:
            po_expr = _cs.partial_order_expression(sig, tree, node_ids)
        except Exception:
            # Don't let pretty-printing errors break the pipeline.
            po_expr = repr(sig)
        try:
            lin_count = _cs.linearization_count(sig)
        except Exception:
            lin_count = 0
        variants.append(Variant(
            variant_id=f"v{i + 1}",
            signature=sig,
            case_ids=list(case_ids),
            frequency=len(case_ids),
            partial_order_expression=po_expr,
            linearization_count=lin_count,
            sequence_variants=len(bucket_sequences.get(sig, set())),
            loop_iteration_max=dict(bucket_loop_max.get(sig, {})),
            xor_branch_totals={
                xor_nid: dict(branches)
                for xor_nid, branches in bucket_xor_totals.get(sig, {}).items()
            },
        ))

    return ClusteringResult(
        variants=variants,
        noise_case_ids=noise,
        sequence_variant_count=len(sequence_variants_seen),
        total_cases=len(cases),
        budget_exhausted_case_ids=budget_exhausted,
    )


# ---------------------------------------------------------------------------
# Selecting a log down to chosen variants
# ---------------------------------------------------------------------------

def resolve_variant_names(
    clustering: ClusteringResult,
    names: Iterable[str],
) -> List[Variant]:
    """The variants ``names`` refers to, in the clustering's own order.

    Accepts a variant id (``"v1"``) or a synthesized scenario name
    (``"v1_QuickAssessment"``) interchangeably, because the two are the two
    ways the same cluster is spelled: the synthesizer names each scenario
    ``<variant_id>_<suffix>``, so the caller holding a scenario selection and
    the caller holding variant ids are asking the same question.

    An unrecognised name raises rather than being skipped. Silently dropping
    one would silently shrink whatever log is filtered with the result, and a
    log that is quietly missing cases is worse than no log at all.
    """
    by_id = {v.variant_id: v for v in clustering.variants}
    wanted: List[Variant] = []
    unknown: List[str] = []
    seen = set()
    for name in names:
        key = str(name)
        v = by_id.get(key) or by_id.get(key.split("_", 1)[0])
        if v is None:
            unknown.append(key)
        elif v.variant_id not in seen:
            seen.add(v.variant_id)
            wanted.append(v)
    if unknown:
        raise ValueError(
            f"Not variants of this clustering: {unknown}. Expected variant "
            f"ids like 'v1' or scenario names like 'v1_Assess'; this "
            f"clustering has {len(clustering.variants)} variant(s)."
        )
    order = {v.variant_id: i for i, v in enumerate(clustering.variants)}
    return sorted(wanted, key=lambda v: order[v.variant_id])


def filter_log_by_variants(
    log,
    clustering: ClusteringResult,
    names: Iterable[str],
    case_id_col: str = "case:concept:name",
):
    """The event log reduced to the cases belonging to ``names``.

    The complement of the variant table: clustering already knows which case
    fell into which behavioural variant, so choosing a few variants selects a
    sub-log directly. Keeping the frequent variants and dropping the rest is
    how a noisy log is cleaned — the cases that replayed as *noise* belong to
    no variant, so they are excluded by construction rather than by a
    threshold.

    ``log`` may be a ``pandas.DataFrame`` or a pm4py ``EventLog``; a
    ``DataFrame`` comes back, with the original row order and every column
    intact, so it re-mines exactly like the log it came from.

    Raises :class:`ValueError` for an unrecognised name (see
    :func:`resolve_variant_names`) or an empty selection — an empty log is
    not a useful artifact, and asking for one is more likely a mistake than
    an intent.
    """
    wanted = resolve_variant_names(clustering, names)
    if not wanted:
        raise ValueError(
            "No variants selected; filtering would produce an empty log.")

    df = log
    if not hasattr(df, "columns"):
        import pm4py
        df = pm4py.convert_to_dataframe(df)
    if case_id_col not in df.columns:
        raise ValueError(
            f"Log has no {case_id_col!r} column; pass case_id_col= to name "
            f"the case column. Available: {list(df.columns)[:8]}")

    keep = {str(cid) for v in wanted for cid in v.case_ids}
    # Compare as text on both sides: variant case ids are strings, while a
    # CSV-imported log may carry integer case ids, and an int/str mismatch
    # would silently select nothing.
    return df[df[case_id_col].astype(str).isin(keep)]
