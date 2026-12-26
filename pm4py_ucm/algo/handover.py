"""Hand-over of work between performers, counted along the replayed model.

A UCM draws each activity inside the component of the performer that
usually does it, so a hand-off is visible on the map as a path crossing a
component boundary. This module gives the organisational view behind
that picture: **who hands work to whom, how often, and with what delay**.

Two things set it apart from the usual social-network definition
(PM4Py's ``discover_handover_of_work_network``), both the maintainer's
decisions (issue #161):

* **Hand-offs are counted along the replayed model, not between
  consecutive events.** Each case is replayed on the process tree the
  model was mined from; the parse gives the partial order the model
  imposes on the case's events, and a hand-off is counted on every
  *covering* pair of that order — exactly the model edges the case
  walks. On a sequential model this is the directly-follows relation.
  On a parallel block it is not: in ``X -> (A || B) -> Y`` the trace
  ``X B A Y`` hands work from X to A *and* from X to B, and from both to
  Y, whereas consecutive events would report a hand-off from B to A that
  the model has no edge for. The counts therefore conserve with the
  traversal counts (:mod:`pm4py_ucm.algo.traversal`): summed over
  performer pairs, the hand-offs on a model edge equal that edge's
  traversals among the counted cases. A non-fitting case is counted
  along its aligned path, as the traversal counts are; the activities
  alignment inserts have no event and so no performer, and a pair
  touching one is reported as *unattributed* rather than guessed.
  ``mode="trace"`` gives the consecutive-events count instead, which is
  what agrees with PM4Py's network.
* **A performer handing work to itself is folded into the node.** Such a
  pair is not an edge of the network; it is counted as work the
  performer *kept* (:attr:`PerformerStats.kept`), so the diagram shows
  the organisation's boundaries and the node says how often work stayed
  inside.

The performer of an event is read the way the UCM's components are: the
first set attribute in a priority list (``org:resource`` → ``org:role``
→ ``org:group`` by default), so the two views use one vocabulary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from .discovery.variants import choice_signature as _cs

#: The attributes tried, in order, when none is named — the same order
#: :func:`pm4py_ucm.discover_components` uses for the UCM's components.
DEFAULT_RESOURCE_PRIORITY = ("org:resource", "org:role", "org:group")

_MODEL = "model"
_TRACE = "trace"


@dataclass
class HandoverEdge:
    """Hand-offs from one performer to another."""

    source: str
    target: str
    #: Hand-offs counted (one per covering pair of events).
    count: int = 0
    #: Distinct cases with at least one such hand-off.
    cases: int = 0
    #: Delay statistics in seconds: completion of the handing event to the
    #: start of the receiving one on an interval log, to its completion
    #: otherwise. ``None`` when no delay could be measured.
    mean_delay: Optional[float] = None
    median_delay: Optional[float] = None
    p90_delay: Optional[float] = None
    min_delay: Optional[float] = None
    max_delay: Optional[float] = None
    #: ``{(activity, activity): hand-offs}`` — which model edges carry the
    #: hand-off, most frequent first when iterated through
    #: :meth:`top_activity_pairs`.
    activity_pairs: Dict[Tuple[str, str], int] = field(default_factory=dict)
    #: The cost of the work received: the sum of the receiving events'
    #: costs (``None`` without cost columns or costed events).
    cost: Optional[float] = None
    #: Hand-offs whose receiving event started before the handing one
    #: completed. Their delay counts as 0 in the statistics above.
    overlaps: int = 0
    #: The sum of the measured delays, in seconds, on the same clock.
    total_delay: Optional[float] = None

    @property
    def cost_per_handover(self) -> Optional[float]:
        """The cost of the work received per hand-off — what one
        hand-over to this performer pulls in — or ``None``. The picture
        colours by this rather than the total, which only repeats the
        count."""
        if self.cost is None or not self.count:
            return None
        return self.cost / self.count

    def top_activity_pairs(self, n: int = 3) -> List[Tuple[Tuple[str, str], int]]:
        return sorted(self.activity_pairs.items(),
                      key=lambda kv: (-kv[1], kv[0]))[:n]


@dataclass
class PerformerStats:
    """One performer's part in the network."""

    name: str
    #: Events the performer executed, and distinct cases it took part in.
    events: int = 0
    cases: int = 0
    #: Hand-offs the performer made to itself (folded self-loops).
    kept: int = 0
    #: Hand-offs made to, and received from, other performers.
    handed_out: int = 0
    received: int = 0
    #: The cost of the performer's own events (``None`` without costs).
    cost: Optional[float] = None


@dataclass
class CaseHandover:
    """One counted case's hand-over figures (the dashboards' per-case
    columns; see ``docs/handover_dashboard.md``)."""

    #: Hand-offs between distinct performers, and hand-offs kept.
    handovers: int = 0
    kept: int = 0
    #: Distinct performers among the case's events that have one.
    performers: int = 0
    #: Longest and total hand-over delay, seconds, over the case's
    #: hand-offs with both timestamps (``None`` when there is none). A
    #: negative delay (a parallel branch that started early) counts as 0.
    max_delay: Optional[float] = None
    total_delay: Optional[float] = None
    #: The performer pair of the case's longest hand-over delay — where
    #: the case waited most between desks — or ``None`` without a delay.
    slowest_pair: Optional[Tuple[str, str]] = None


@dataclass
class HandoverNetwork:
    """The hand-over network of a log: performers and the hand-offs
    between them, with the coverage needed to read the numbers."""

    #: The attribute(s) the performers were read from, in priority order.
    attributes: Tuple[str, ...] = ()
    #: ``"model"`` (along the replayed model) or ``"trace"`` (consecutive
    #: events).
    mode: str = _MODEL
    #: Whether delays run to the receiving event's *start* (interval log).
    interval: bool = False
    performers: Dict[str, PerformerStats] = field(default_factory=dict)
    edges: Dict[Tuple[str, str], HandoverEdge] = field(default_factory=dict)
    #: ``{case_id: CaseHandover}`` for every **counted** case (fitting or
    #: along its aligned path); a case that was not counted is absent.
    case_stats: Dict[str, CaseHandover] = field(default_factory=dict)
    #: True when the network was mined with cost columns: the edges carry
    #: the cost of the work received and the performers their own cost.
    costed: bool = False
    #: The clock the delays are measured on: ``"wall"`` or ``"working"``
    #: (a business calendar's working time).
    clock: str = "wall"

    #: Cases in the log, and how they were counted (``mode="model"``;
    #: in trace mode every case fits).
    total_cases: int = 0
    fitting_cases: int = 0
    repaired_cases: int = 0
    unexplained_cases: int = 0
    #: Hand-offs between distinct performers, hand-offs a performer kept,
    #: and pairs that could not be attributed (an event without a
    #: performer, or an activity alignment inserted).
    handovers: int = 0
    kept: int = 0
    unattributed: int = 0
    #: Hand-offs whose receiver started before the hand-over (their delay
    #: counts as 0): the sum of the edges' ``overlaps``.
    overlaps: int = 0

    @property
    def counted_cases(self) -> int:
        return self.fitting_cases + self.repaired_cases

    @property
    def coverage(self) -> float:
        return self.counted_cases / self.total_cases if self.total_cases else 0.0

    def top_edges(self, n: Optional[int] = None,
                  min_count: int = 1) -> List[HandoverEdge]:
        """Edges by decreasing count (ties by name), at least ``min_count``."""
        out = sorted((e for e in self.edges.values() if e.count >= min_count),
                     key=lambda e: (-e.count, e.source, e.target))
        return out if n is None else out[:n]

    def to_rows(self, overlaps: bool = False) -> List[Dict[str, Any]]:
        """One plain dict per edge, for a table or a CSV. With
        ``overlaps``, also how many of an edge's hand-offs had a receiver
        that started before the hand-over (their delay counts as 0); off
        by default, so that an existing table keeps its columns."""
        rows = []
        for e in self.top_edges():
            pairs = "; ".join(f"{a} → {b} ({n})"
                              for (a, b), n in e.top_activity_pairs(3))
            row = {
                "from": e.source, "to": e.target,
                "handovers": e.count, "cases": e.cases,
                "median_delay_s": e.median_delay, "p90_delay_s": e.p90_delay,
                "mean_delay_s": e.mean_delay,
                "activity_pairs": pairs,
            }
            if overlaps:
                row["overlaps"] = e.overlaps
            if self.costed:
                row["received_cost"] = e.cost
                row["cost_per_handover"] = e.cost_per_handover
            rows.append(row)
        return rows

    def performer_rows(self) -> List[Dict[str, Any]]:
        rows = []
        for p in sorted(self.performers.values(),
                        key=lambda p: (-p.events, p.name)):
            row = {
                "performer": p.name, "events": p.events, "cases": p.cases,
                "kept": p.kept, "handed_out": p.handed_out,
                "received": p.received,
            }
            if self.costed:
                row["cost"] = p.cost
            rows.append(row)
        return rows


# ---------------------------------------------------------------------------
# The partial order of one parse
# ---------------------------------------------------------------------------

def _leaf_count(sig) -> int:
    if not sig:
        return 0
    tag = sig[0]
    if tag == "ACT":
        return 1
    if tag == "SEQ" or tag == "PAR":
        return sum(_leaf_count(f) for f in sig[2])
    if tag == "XOR":
        return _leaf_count(sig[3])
    if tag == "LOOP_FINE":
        return sum(_leaf_count(f) for f in sig[3])
    return 0


def _leaf_labels(sig, out: Dict[str, int]) -> Dict[str, int]:
    if not sig:
        return out
    tag = sig[0]
    if tag == "ACT":
        out[sig[1]] = out.get(sig[1], 0) + 1
    elif tag == "SEQ" or tag == "PAR":
        for f in sig[2]:
            _leaf_labels(f, out)
    elif tag == "XOR":
        _leaf_labels(sig[3], out)
    elif tag == "LOOP_FINE":
        for f in sig[3]:
            _leaf_labels(f, out)
    return out


def _order_of(sig, positions: Sequence[int], labels: Sequence[str],
              edges: Set[Tuple[int, int]]) -> Tuple[FrozenSet[int], FrozenSet[int]]:
    """Walk a fine-grained signature over the trace positions it consumed.

    Adds every covering pair of the induced partial order to ``edges`` and
    returns the fragment's first and last positions (its minimal and
    maximal elements), which the enclosing sequence joins up.
    """
    if not sig:
        return frozenset(), frozenset()
    tag = sig[0]
    if tag == "ACT":
        p = positions[0]
        return frozenset([p]), frozenset([p])
    if tag == "XOR":
        return _order_of(sig[3], positions, labels, edges)
    if tag == "SEQ" or tag == "LOOP_FINE":
        frags = sig[2] if tag == "SEQ" else sig[3]
        firsts: FrozenSet[int] = frozenset()
        lasts: FrozenSet[int] = frozenset()
        at = 0
        pending_last: FrozenSet[int] = frozenset()
        seen_first = False
        for f in frags:
            n = _leaf_count(f)
            f_first, f_last = _order_of(f, positions[at:at + n], labels, edges)
            at += n
            if not f_first:          # a silent fragment: transparent
                continue
            for a in pending_last:
                for b in f_first:
                    edges.add((a, b))
            if not seen_first:
                firsts = f_first
                seen_first = True
            pending_last = f_last
        lasts = pending_last
        return firsts, lasts
    if tag == "PAR":
        # Each branch takes, in order, the positions whose label it still
        # needs — the projection the replay itself made, which is exact
        # when sibling alphabets are disjoint (an Inductive Miner tree).
        needs = [_leaf_labels(f, {}) for f in sig[2]]
        buckets: List[List[int]] = [[] for _ in sig[2]]
        for p in positions:
            lab = labels[p]
            for i, need in enumerate(needs):
                if need.get(lab, 0) > 0:
                    need[lab] -= 1
                    buckets[i].append(p)
                    break
        firsts_all: Set[int] = set()
        lasts_all: Set[int] = set()
        for f, bucket in zip(sig[2], buckets):
            f_first, f_last = _order_of(f, bucket, labels, edges)
            firsts_all |= f_first
            lasts_all |= f_last
        return frozenset(firsts_all), frozenset(lasts_all)
    return frozenset(), frozenset()


def _model_pairs(tree, node_ids, path: Sequence[str]) -> Optional[List[Tuple[int, int]]]:
    """Covering pairs ``(i, j)`` of positions of ``path`` along the model,
    or ``None`` when the path does not replay."""
    sig = _cs.replay(tree, list(path), node_ids=node_ids,
                     coarsen_loops=_cs.KEEP_REDO)
    if sig == _cs.NOFIT:
        return None
    edges: Set[Tuple[int, int]] = set()
    _order_of(sig, list(range(len(path))), list(path), edges)
    return sorted(edges)


def _lcs_alignment(trace: Sequence[str], path: Sequence[str]) -> List[Optional[int]]:
    """For each position of ``path``, the trace position it is matched
    with (a synchronous move) or ``None`` (a model move), by longest
    common subsequence."""
    n, m = len(trace), len(path)
    table = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        row, below = table[i], table[i + 1]
        for j in range(m - 1, -1, -1):
            if trace[i] == path[j]:
                row[j] = below[j + 1] + 1
            else:
                row[j] = max(below[j], row[j + 1])
    out: List[Optional[int]] = [None] * m
    i = j = 0
    while i < n and j < m:
        if trace[i] == path[j]:
            out[j] = i
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1
    return out


# ---------------------------------------------------------------------------
# Reading the log
# ---------------------------------------------------------------------------

def _as_dataframe(log):
    if hasattr(log, "columns") and hasattr(log, "iterrows"):
        return log
    import pm4py
    return pm4py.convert_to_dataframe(log)


def _resolve_attributes(resource_attribute, columns=None) -> Tuple[str, ...]:
    """The performer attributes, in order. A string is split on commas, as
    the app's performer setting, so ``Assigned To`` is one column; a part
    with spaces that is no column of the log is a whitespace-separated
    list (:func:`pm4py_ucm.util.names.attribute_names`)."""
    if resource_attribute is None or resource_attribute is True:
        return tuple(DEFAULT_RESOURCE_PRIORITY)
    from ..util.names import attribute_names
    parts = attribute_names(resource_attribute, columns)
    return tuple(parts) if parts else tuple(DEFAULT_RESOURCE_PRIORITY)


def _resolve_performers(frame, attributes: Sequence[str]):
    """Each event's performer: the first of ``attributes`` (present in
    ``frame``) that is set and non-empty, as a string; else ``None``."""
    from pm4py_ucm.util.names import performer_present
    import pandas as pd

    resolved = pd.Series(None, index=frame.index, dtype=object)
    unset = pd.Series(True, index=frame.index)
    for col in attributes:
        if col not in frame.columns:
            continue
        s = frame[col]
        is_set = unset & performer_present(s)
        resolved[is_set] = s[is_set].astype(str)
        unset &= ~is_set
    return resolved


def _case_events(df, attributes: Sequence[str], *, case_col, activity_col,
                 timestamp_col, start_col, cost_columns=None, calendar=None):
    """``[(case_id, activities, performers, ends, starts, costs, positions, instants)]`` in log
    order, performers ``None`` where no priority attribute is set, and
    ``costs`` ``None`` without cost columns (else one float or ``None``
    per event)."""
    import pandas as pd

    if case_col not in df.columns or activity_col not in df.columns:
        raise ValueError(
            f"The log needs `{case_col}` and `{activity_col}` columns.")
    cols = [case_col, activity_col]
    has_ts = timestamp_col in df.columns
    has_start = start_col in df.columns
    if has_ts:
        cols.append(timestamp_col)
    if has_start:
        cols.append(start_col)
    present = [a for a in attributes if a in df.columns]
    cost_cols: List[str] = []
    if cost_columns:
        from .cost import resolve_cost_columns
        cost_cols = [c for c in resolve_cost_columns(df, cost_columns)
                     if c not in cols and c not in present]
    frame = df[cols + present + cost_cols].copy()
    if has_ts:
        frame = frame.sort_values([case_col, timestamp_col], kind="stable")
    frame["_perf"] = _resolve_performers(frame, present)
    ends: Any = (pd.to_datetime(frame[timestamp_col], utc=True,
                                errors="coerce")
                 if has_ts else None)
    starts: Any = (pd.to_datetime(frame[start_col], utc=True, errors="coerce")
                   if has_start else None)
    if starts is not None and ends is not None:
        starts = starts.where(starts <= ends)
    costs_all = None
    if cost_columns:
        from .cost import event_costs, resolve_cost_columns
        _cc = resolve_cost_columns(frame, cost_columns)
        if _cc:
            costs_all = event_costs(frame, _cc)
    # Every instant as seconds on the chosen clock (epoch seconds, or a
    # business calendar's working seconds, #175 stage 2): a delay is the
    # difference of two of them.
    from ..util.timing import clock_seconds
    end_s = clock_seconds(ends, calendar) if has_ts else None
    start_s = clock_seconds(starts, calendar) if has_start else None
    # Exact UTC order, including closed shifts. Only compare integer
    # ticks directly when both pandas arrays use the same resolution.
    instants = None
    if has_ts and has_start:
        instants = ((ends.array.asi8, starts.array.asi8)
                    if ends.dtype == starts.dtype else (ends.array, starts.array))
    out = []
    activities = frame[activity_col].astype(str).to_numpy()
    performers = frame["_perf"].to_numpy()
    if costs_all is not None:
        costs_all = costs_all.to_numpy()
    for cid, idx in frame.groupby(case_col, sort=False).indices.items():
        acts = activities[idx].tolist()
        perfs = performers[idx].tolist()
        perfs = [p if isinstance(p, str) else None for p in perfs]
        e = ([float(t) if t == t else None
              for t in end_s[idx]] if end_s is not None
             else [None] * len(idx))
        s = ([float(t) if t == t else None
              for t in start_s[idx]] if start_s is not None else None)
        c = ([float(v) if v == v else None for v in costs_all[idx]]
             if costs_all is not None else None)
        out.append((str(cid), acts, perfs, e, s, c, idx, instants))
    return out, has_start


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

def discover_handover(
    log,
    resource_attribute=None,
    *,
    tree=None,
    mode: str = _MODEL,
    traversal=None,
    repaired_paths=None,
    repair: bool = True,
    cost_columns=None,
    case_id_col: str = "case:concept:name",
    activity_col: str = "concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: str = "start_timestamp",
    calendar=None,
    **traversal_kwargs,
) -> HandoverNetwork:
    """Mine the hand-over network of ``log``.

    Parameters
    ----------
    log
        A pandas DataFrame in PM4Py's column convention, or a pm4py
        ``EventLog``.
    resource_attribute
        The event attribute naming the performer: a name (spaces
        allowed: ``"Assigned To"``), a comma-separated list of names tried
        in order (a whitespace-separated one still reads when its names
        are columns of the log), or a list. ``None`` tries
        ``org:resource``, ``org:role``, ``org:group`` — the UCM's own order, so the network's performers
        are the model's components.
    tree
        The process tree the model was mined from. Required for
        ``mode="model"``.
    mode
        ``"model"`` (default): hand-offs along the replayed model, see the
        module docstring. ``"trace"``: between consecutive events of a
        case, the directly-follows definition PM4Py's network uses.
    traversal, repaired_paths
        An existing :class:`~pm4py_ucm.algo.traversal.TraversalStats` of
        the same tree and log, or just its ``repaired_paths`` mapping,
        whose aligned paths are reused for the non-fitting cases. Without
        either, one is computed here (``repair`` and the remaining keyword
        arguments go to
        :func:`~pm4py_ucm.algo.traversal.compute_traversal_stats`).
    cost_columns
        The log's cost columns (:mod:`pm4py_ucm.algo.cost`): each edge
        then carries the cost of the work received (the receiving events'
        costs) and each performer the cost of its own events.
    """
    if mode not in (_MODEL, _TRACE):
        raise ValueError(f"mode must be 'model' or 'trace', not {mode!r}")
    if mode == _MODEL and tree is None:
        raise ValueError("mode='model' needs the process tree the model was "
                         "mined from; pass tree=, or use mode='trace'.")
    import statistics

    df = _as_dataframe(log)
    attributes = _resolve_attributes(resource_attribute, df.columns)
    from ..util.timing import calendar_from
    calendar = calendar_from(calendar)
    cases, interval = _case_events(
        df, attributes, case_col=case_id_col, activity_col=activity_col,
        timestamp_col=timestamp_col, start_col=start_timestamp_col,
        cost_columns=cost_columns, calendar=calendar)
    net = HandoverNetwork(attributes=attributes, mode=mode, interval=interval,
                          total_cases=len(cases),
                          costed=any(c[5] is not None for c in cases),
                          clock="working" if calendar is not None
                          else "wall")

    paths: Dict[Tuple[str, ...], Tuple[str, ...]] = {}
    node_ids = None
    if mode == _MODEL:
        node_ids = _cs.assign_node_ids(tree)
        if repaired_paths is not None:
            paths = {tuple(k): tuple(v) for k, v in dict(repaired_paths).items()}
        elif traversal is not None:
            paths = dict(getattr(traversal, "repaired_paths", {}) or {})
        elif repair:
            from .traversal import compute_traversal_stats
            traversal = compute_traversal_stats(
                tree, [(c[0], c[1]) for c in cases],
                repair=True, **traversal_kwargs)
            paths = dict(traversal.repaired_paths)
    repaired_paths = paths

    # One structure per distinct activity sequence: the pairs of trace
    # positions that hand work over, and whether the case was counted
    # exactly, along an aligned path, or not at all.
    structures: Dict[Tuple[str, ...], Tuple[str, List[Tuple[int, int]], List[Optional[int]]]] = {}

    def structure(seq: Tuple[str, ...]):
        got = structures.get(seq)
        if got is not None:
            return got
        if mode == _TRACE:
            got = ("fit", [(i, i + 1) for i in range(len(seq) - 1)], list(range(len(seq))))
        else:
            pairs = _model_pairs(tree, node_ids, seq)
            if pairs is not None:
                got = ("fit", pairs, list(range(len(seq))))
            else:
                path = repaired_paths.get(seq)
                pairs = (_model_pairs(tree, node_ids, path)
                         if path is not None else None)
                if pairs is None:
                    got = ("none", [], [])
                else:
                    got = ("repaired", pairs, _lcs_alignment(seq, path))
        structures[seq] = got
        return got

    edge_cases: Dict[Tuple[str, str], Set[str]] = {}
    edge_delays: Dict[Tuple[str, str], List[float]] = {}
    perf_cases: Dict[str, Set[str]] = {}

    def performer(name: str) -> PerformerStats:
        p = net.performers.get(name)
        if p is None:
            p = net.performers[name] = PerformerStats(name=name)
        return p

    for cid, acts, perfs, ends, starts, costs, idx, instants in cases:
        for k, p in enumerate(perfs):
            if p is not None:
                ps = performer(p)
                ps.events += 1
                perf_cases.setdefault(p, set()).add(cid)
                if costs is not None and costs[k] is not None:
                    ps.cost = costs[k] + (ps.cost or 0.0)
        kind, pairs, event_at = structure(tuple(acts))
        if kind == "none":
            net.unexplained_cases += 1
            continue
        if kind == "fit":
            net.fitting_cases += 1
        else:
            net.repaired_cases += 1
        cs = net.case_stats[cid] = CaseHandover(
            performers=len({p for p in perfs if p is not None}))
        for i, j in pairs:
            ei, ej = event_at[i], event_at[j]
            if ei is None or ej is None:
                net.unattributed += 1
                continue
            a, b = perfs[ei], perfs[ej]
            if a is None or b is None:
                net.unattributed += 1
                continue
            if a == b:
                performer(a).kept += 1
                net.kept += 1
                cs.kept += 1
                continue
            cs.handovers += 1
            key = (a, b)
            edge = net.edges.get(key)
            if edge is None:
                edge = net.edges[key] = HandoverEdge(source=a, target=b)
            edge.count += 1
            net.handovers += 1
            performer(a).handed_out += 1
            performer(b).received += 1
            if costs is not None and costs[ej] is not None:
                edge.cost = costs[ej] + (edge.cost or 0.0)
            edge_cases.setdefault(key, set()).add(cid)
            ap = (acts[ei], acts[ej])
            edge.activity_pairs[ap] = edge.activity_pairs.get(ap, 0) + 1
            t0 = ends[ei]
            t1 = starts[ej] if starts is not None else ends[ej]
            if t0 is not None and t1 is not None:
                # A receiver that started before the hand-over (branches
                # that overlap) waited for nothing: 0, and counted.
                d = max(0.0, t1 - t0)
                if (instants is not None and
                        instants[1][idx[ej]] < instants[0][idx[ei]]):
                    edge.overlaps += 1
                    net.overlaps += 1
                edge_delays.setdefault(key, []).append(d)
                if cs.max_delay is None or d > cs.max_delay:
                    cs.max_delay = d
                    cs.slowest_pair = key
                cs.total_delay = d + (cs.total_delay or 0.0)

    for key, edge in net.edges.items():
        edge.cases = len(edge_cases.get(key, ()))
        d = edge_delays.get(key)
        if d:
            d_sorted = sorted(d)
            edge.total_delay = float(sum(d_sorted))
            edge.mean_delay = float(statistics.fmean(d_sorted))
            edge.median_delay = float(statistics.median(d_sorted))
            edge.p90_delay = float(_quantile(d_sorted, 0.9))
            edge.min_delay = float(d_sorted[0])
            edge.max_delay = float(d_sorted[-1])
    for name, p in net.performers.items():
        p.cases = len(perf_cases.get(name, ()))
    return net


def performer_profile(
    net: HandoverNetwork,
    log,
    *,
    people_attribute: str = "org:resource",
    activity_col: str = "concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: str = "start_timestamp",
    calendar=None,
) -> List[Dict[str, Any]]:
    """One row per performer of ``net``: who they are, how much they do,
    what it costs and to whom they pass work — the *Performers at a
    glance* table of the app's Organisation view.

    ``log`` is the log ``net`` was mined from; performers are read from it
    with ``net.attributes``, as :func:`discover_handover` read them. Each
    row has

    * ``performer``; ``people`` — distinct values of ``people_attribute``
      among the performer's events (``None`` when the log has no such
      column or it is the performer attribute itself);
    * ``events``, ``cases`` (from ``net``), ``activities`` — distinct
      activities the performer executed;
    * ``cost`` — the cost of its events (``None`` on a network mined
      without cost columns);
    * ``median_service_s`` — median start-to-completion time of its events,
      seconds (``None`` on a log without start timestamps);
    * ``hands_to`` / ``hands_to_count`` — the performer it hands work to
      most, and how often (``None`` / 0 when it hands nothing on);
    * ``handed_out``, ``received``, ``kept`` — from ``net``.

    Rows are sorted by events, most first.
    """
    import pandas as pd

    df = _as_dataframe(log)
    attrs = [a for a in net.attributes if a in df.columns]
    perf = (_resolve_performers(df, attrs) if attrs
            else pd.Series(None, index=df.index, dtype=object))
    frame = pd.DataFrame({"_perf": perf})
    if activity_col in df.columns:
        frame["_act"] = df[activity_col].astype(str)
    people_col = (people_attribute if people_attribute
                  and people_attribute in df.columns
                  and people_attribute not in attrs[:1] else None)
    if people_col:
        frame["_who"] = df[people_col]
    if (start_timestamp_col in df.columns and timestamp_col in df.columns
            and bool(df[start_timestamp_col].notna().any())):
        end = pd.to_datetime(df[timestamp_col], utc=True, errors="coerce")
        start = pd.to_datetime(df[start_timestamp_col], utc=True,
                               errors="coerce")
        # Service time on the network's clock (``calendar`` gives the
        # working clock; pass the one the network was mined with): an
        # event's own time, so on its performer's calendar when the
        # calendar has one for them.
        from ..util.timing import calendar_from, event_seconds
        frame["_svc"] = event_seconds(start, end, calendar_from(calendar),
                                      frame=df)
    frame = frame[frame["_perf"].notna()]
    groups = frame.groupby("_perf", sort=False)
    acts = groups["_act"].nunique() if "_act" in frame else {}
    people = groups["_who"].nunique() if "_who" in frame else {}
    svc = (groups["_svc"].median() if "_svc" in frame else {})

    top: Dict[str, Tuple[str, int]] = {}
    for (a, b), e in net.edges.items():
        if e.count > top.get(a, ("", 0))[1] or (
                e.count == top.get(a, ("", 0))[1] and b < top[a][0]):
            top[a] = (b, e.count)
    rows: List[Dict[str, Any]] = []
    for name, p in net.performers.items():
        s = svc.get(name) if hasattr(svc, "get") else None
        to = top.get(name)
        rows.append({
            "performer": name,
            "people": (int(people[name]) if people_col and name in people
                       else None),
            "events": p.events,
            "cases": p.cases,
            "activities": int(acts[name]) if name in acts else 0,
            "cost": p.cost if net.costed else None,
            "median_service_s": (float(s) if s is not None and s == s
                                 else None),
            "hands_to": to[0] if to else None,
            "hands_to_count": to[1] if to else 0,
            "handed_out": p.handed_out,
            "received": p.received,
            "kept": p.kept,
        })
    rows.sort(key=lambda r: (-r["events"], r["performer"]))
    return rows


def _quantile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile, as pandas' ``quantile`` computes it."""
    n = len(sorted_values)
    if n == 1:
        return sorted_values[0]
    pos = (n - 1) * q
    lo = int(pos)
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac
