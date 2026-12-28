"""The per-case *fact table* — the data contract between the Python
backend and the client-side metrics engine.

Dashboards are computed in the browser: filtering, segmentation,
aggregation and target scoring all run client-side over a compact
snapshot of the log, so that reader-side filters in the exported HTML
recompute every widget without a server. This module builds that
snapshot and encodes it for transport.

Why a fact table rather than pre-aggregated series
--------------------------------------------------
A widget's value depends on the dashboard filter, the widget filter and
the segmentation axes, all of which the reader can change *after*
export. Pre-aggregating would freeze those choices. Shipping per-case
facts keeps every catalog metric — including ``time_between(a, b)`` for
activity pairs nobody picked at export time — computable in the reader.

Encoding
--------
The obvious encoding (an array of per-case objects with nested event
lists) is both large and slow to build. Measured on the project's own
logs:

===================  ===================  ==========================
log                  array-of-objects     columnar binary + base64
===================  ===================  ==========================
ClaimsPaymentLog     2.17 MB / 4.5 s      0.69 MB / 0.1 s
IssueTracker         2.94 MB / 7.9 s      0.92 MB / 0.1 s
===================  ===================  ==========================

so the payload is **columnar**: activity names and resources are
dictionary-encoded to integer codes, event timestamps are delta-encoded
against their case's start (its earliest start timestamp on an interval
log, else its first completion — see :mod:`pm4py_ucm.util.timing`), and
the per-case event lists are flattened
into one array addressed by CSR-style offsets. Each buffer is a typed
little-endian array, base64-encoded. The JS side decodes straight into
``TypedArray`` views.

Every buffer declares its own ``dtype`` in the payload, so integer
widths can be promoted (a log with >65 535 distinct activities) without
the decoder caring.

Size
----
The encoding costs ~6 bytes per event plus ~8 bytes per case, before
base64's 4/3 expansion. A 561 k-event log therefore lands near 6 MB —
comparable to the images :mod:`~pm4py_ucm.algo.discovery.families.report`
already embeds, and cheap enough that no sampling is needed for
realistic logs. :func:`build_fact_table` nonetheless enforces a byte
budget and falls back to a deterministic case sample beyond it, so a
pathological log degrades honestly (and says so in
:attr:`FactTable.sampled_from`) rather than hanging the browser.

Time resolution
---------------
Timestamps are stored as epoch **seconds**, rounded to nearest. Real logs
carry sub-second components (ClaimsPaymentLog has milliseconds), so a
duration computed here can differ from the raw log by up to half a second
per endpoint. That is deliberate: it keeps the delta buffers in
``uint32`` (halving the payload against ``float64``), and it is orders of
magnitude below the resolution of any metric in the catalog — durations
are reported in days, to one decimal, where a second is 1/8640th of the
last displayed digit.

Missing values
--------------
Integer-coded columns reserve their dtype's maximum value as the
"missing" sentinel; float columns use ``NaN``. The JS engine treats both
as *no value*, which propagates to ``null`` and is excluded from
aggregation — matching the Python engine's ``dropna`` semantics.

Events whose timestamp cannot be parsed are **dropped**, and the count is
kept in :attr:`FactTable.dropped_events` for the UI to surface. They
cannot be kept: an unparseable timestamp has no position in a case's
event order, and letting its sentinel value reach the delta arithmetic
would silently corrupt that case's start rather than fail. Events with
no case id are dropped and counted the same way: they belong to no case.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: Contract version embedded in the payload. Bump on any incompatible
#: change to buffer layout or field meaning; the JS decoder refuses a
#: version it does not know.
CONTRACT_VERSION = 1

#: Default ceiling for the encoded payload, in bytes. Beyond this
#: :func:`build_fact_table` samples cases rather than shipping the whole
#: log into a browser tab. 24 MB is well past every log the project
#: ships or has been tested on; it exists to bound the pathological case.
DEFAULT_MAX_PAYLOAD_BYTES = 24_000_000

#: Cases retained when the byte budget forces sampling.
DEFAULT_SAMPLE_CASES = 40_000

#: Name (and label) of the case attribute that carries each case's
#: **behavioural variant** — its concurrency-aware variant, where every
#: interleaving of parallel activities counts as the same behaviour. Added
#: by :func:`build_fact_table` when it is handed a variant clustering; from
#: then on it is an ordinary enumeration attribute, so it segments and
#: filters in both engines with no code of its own.
BEHAVIOUR_ATTRIBUTE = "behavioural variant"
#: The case attribute a mined hand-over network adds: the performer pair
#: of the case's longest hand-over delay ("Ann → Bob"), so a dashboard
#: can say between whom cases wait longest (``docs/handover_dashboard.md``).
SLOWEST_HANDOVER_ATTRIBUTE = "slowest hand-over"

#: Seed for the sampling RNG — a given log always yields the same sample,
#: so an export is reproducible and two readers see identical numbers.
SAMPLE_SEED = 42


@dataclass
class NumericBin:
    """One bucket of a binned numeric attribute.

    Bins are ``[lo, hi)`` except the last, which is closed on both ends —
    the same convention as
    :func:`~pm4py_ucm.algo.discovery.families.partition._assign_integer`,
    so a dashboard segmented by a binned attribute agrees with the family
    grid partitioned on the same attribute.
    """

    label: str
    lo: float
    hi: float

    def to_json(self) -> Dict[str, Any]:
        return {"label": self.label, "lo": self.lo, "hi": self.hi}


@dataclass
class CaseAttribute:
    """A case-constant attribute usable as a filter or segmentation axis.

    Mirrors
    :class:`~pm4py_ucm.algo.discovery.scenarios.decision_mining.AttributeSpec`
    but carries only what the client engine needs, plus the quantile bin
    edges for numerics (the client bins, so a reader can be shown the
    boundaries and — later — move them).
    """

    #: Source column in the event log, e.g. ``"case:amount"``.
    name: str
    #: Display name — ``name`` without any ``case:`` prefix.
    label: str
    #: ``"enumeration"``, ``"integer"`` or ``"boolean"``.
    type: str
    #: Dictionary of raw values, for ``"enumeration"`` only. The
    #: per-case buffer holds indices into this list.
    values: List[str] = field(default_factory=list)
    #: Quantile bins, for ``"integer"`` only. The per-case buffer holds
    #: the raw numeric value; the client assigns bins from these edges.
    bins: List[NumericBin] = field(default_factory=list)
    #: Buffer key in :attr:`FactTable.buffers` holding this attribute's
    #: per-case column.
    buffer: str = ""
    #: Optional ``{value: explanation}`` shown beside a value in tooltips —
    #: the partial-order expression behind a behavioural variant's short
    #: id, for instance. Display only; the engines never read it.
    descriptions: Dict[str, str] = field(default_factory=dict)

    def to_json(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "name": self.name,
            "label": self.label,
            "type": self.type,
            "buffer": self.buffer,
        }
        if self.values:
            out["values"] = self.values
        if self.bins:
            out["bins"] = [b.to_json() for b in self.bins]
        if self.descriptions:
            out["descriptions"] = dict(self.descriptions)
        return out


@dataclass
class FactTable:
    """A log snapshot the client engine can compute any catalog metric on.

    Timestamps are epoch **seconds** throughout: ``start[i]`` is when
    case *i* starts (the earliest start timestamp of its events on an
    interval log, else its first completion), and an event's absolute
    completion time is ``start[i] + dt[j]``. Second resolution is deliberate — it keeps the
    delta buffers in ``uint32`` and no process-mining metric in the
    catalog is meaningful at finer granularity.
    """

    #: Display name of the source log.
    log_name: str
    #: Activity dictionary; ``act`` buffer holds indices into it.
    activities: List[str]
    #: Resource dictionary (``org:resource``); empty when the log has no
    #: resource column. The ``res`` buffer holds indices into it.
    resources: List[str]
    #: Case-level attributes available as filters/segments.
    attributes: List[CaseAttribute]
    #: ``{key: numpy array}`` — see the module docstring for the layout.
    #: Held as arrays rather than encoded bytes so the Python engine
    #: computes from exactly the representation the JS engine decodes;
    #: parity is then a property of the design, not of two hand-kept
    #: implementations agreeing.
    buffers: Dict[str, Any]
    n_cases: int
    n_events: int
    #: True when the log carries a ``start_timestamp`` column, so the
    #: ``sdt`` buffer is present and service-time metrics are derivable.
    #: Single-timestamp logs get sojourn times only — the same split
    #: :mod:`pm4py_ucm.algo.performance` documents.
    interval_log: bool = False
    #: Population size when the table is a sample, else ``None``. Set
    #: only by the byte-budget fallback; the UI must surface it, since
    #: every number computed from a sampled table is an estimate.
    sampled_from: Optional[int] = None
    #: Events discarded for an unparseable timestamp or a missing case
    #: id. Normally 0; when
    #: not, the UI should say so rather than let the reader assume the
    #: dashboard covers the whole log.
    dropped_events: int = 0
    #: True when the table carries a per-event ``cost`` buffer (built
    #: with ``cost_columns=``): the ``caseCost`` / ``actCost`` metrics.
    cost: bool = False
    #: The label shown after a cost ("CAD"); display only.
    currency: str = ""
    #: The clock durations are measured on: ``"wall"``, or ``"working"``
    #: when built with ``calendar=`` (a business calendar, issue #175):
    #: the ``wdt`` / ``wsdt`` buffers then hold the working seconds from
    #: the case start, which every duration metric reads instead of
    #: ``dt`` / ``sdt``. Dates and event order stay on ``start + dt``.
    clock: str = "wall"
    #: True when the table carries the per-case hand-over columns
    #: (``ho_n``, ``ho_kept``, ``ho_perf``, ``ho_maxd``, ``ho_sumd``): built
    #: with ``handover=`` a mined :class:`~pm4py_ucm.algo.handover.HandoverNetwork`.
    handover: bool = False
    #: The case-id values, in the table's case order (buffer row *i* is
    #: ``case_ids[i]``). Kept **server-side only** — never serialised into
    #: :meth:`to_payload` — so a caller (e.g. a ƒ attribute log-filter) can
    #: map a per-case result array back to case ids without re-deriving the
    #: table's ordering. Empty on a table decoded from a payload.
    case_ids: List[Any] = field(default_factory=list)

    @property
    def sampled(self) -> bool:
        return self.sampled_from is not None

    def to_payload(self) -> Dict[str, Any]:
        """The JSON-ready payload handed to the client engine."""
        return {
            "version": CONTRACT_VERSION,
            "log": {
                "name": self.log_name,
                "n_cases": self.n_cases,
                "n_events": self.n_events,
                "interval": self.interval_log,
                "sampled_from": self.sampled_from,
                "dropped_events": self.dropped_events,
                "handover": bool(self.handover),
                "cost": bool(self.cost),
                "currency": self.currency or "",
                "clock": self.clock or "wall",
            },
            "activities": self.activities,
            "resources": self.resources,
            "attributes": [a.to_json() for a in self.attributes],
            "buffers": {
                key: {
                    "dtype": arr.dtype.name,
                    "b64": base64.b64encode(
                        arr.astype(arr.dtype.newbyteorder("<"),
                                   copy=False).tobytes()).decode("ascii"),
                }
                for key, arr in self.buffers.items()
            },
        }

    def payload_bytes(self) -> int:
        """Approximate encoded size, without building the payload.

        base64 expands by 4/3; the JSON scaffolding around the buffers is
        negligible next to them.
        """
        raw = sum(a.nbytes for a in self.buffers.values())
        return (raw * 4 + 2) // 3

    # -- accessors the engine reads through ---------------------------

    @property
    def offsets(self):
        """CSR offsets: case *i* owns events ``[off[i], off[i+1])``."""
        return self.buffers["off"]

    @property
    def starts(self):
        """Per-case first-event time, epoch seconds."""
        return self.buffers["start"]

    @property
    def act_codes(self):
        """Per-event activity index into :attr:`activities`."""
        return self.buffers["act"]

    @property
    def dt(self):
        """Per-event seconds since its case's start."""
        return self.buffers["dt"]

    def attribute(self, name: str) -> Optional[CaseAttribute]:
        """Look up a case attribute by source name or display label."""
        for a in self.attributes:
            if name in (a.name, a.label):
                return a
        return None


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------

def _uint_dtype(n_values: int) -> str:
    """Narrowest unsigned dtype holding ``0..n_values`` *and* a distinct
    maximum-value sentinel for "missing"."""

    for width, name in ((8, "uint8"), (16, "uint16"), (32, "uint32")):
        if n_values < (1 << width) - 1:  # room left for the sentinel
            return name
    return "uint64"


def _sentinel(dtype: str) -> int:
    import numpy as np

    return int(np.iinfo(dtype).max)


def _code_column(values, dictionary: Sequence[str]):
    """Dictionary-encode ``values`` into a typed array, mapping anything
    outside ``dictionary`` (including NaN) to the missing sentinel."""
    import pandas as pd

    dtype = _uint_dtype(len(dictionary))
    lookup = {v: i for i, v in enumerate(dictionary)}
    codes = pd.Series(values).reset_index(drop=True).map(lookup)
    return codes.fillna(_sentinel(dtype)).to_numpy(dtype=dtype)


#: Integer ticks per second for each datetime64 resolution pandas may
#: hand us. The resolution is **not** fixed: ``pm4py.read_xes`` yields
#: nanoseconds, while pandas 3 infers microseconds for constructed
#: timestamps and a CSV parse can yield either. Assuming one unit silently
#: scales every duration by a power of ten, so the unit is always read
#: from the dtype rather than presumed.
_TICKS_PER_SECOND = {"s": 1, "ms": 10**3, "us": 10**6, "ns": 10**9}


def _epoch_seconds(series):
    """``(seconds, valid)`` — epoch seconds rounded to nearest, plus a
    mask of the entries that parsed.

    Rounds rather than truncates: flooring both endpoints of a duration
    biases it, and rounding halves the worst-case error to 0.5 s per
    endpoint. See the module docstring on time resolution.
    """
    import numpy as np
    import pandas as pd

    ts = pd.to_datetime(series, utc=True, errors="coerce")
    valid = ts.notna().to_numpy()

    try:
        unit = ts.dt.unit
    except AttributeError:  # very old pandas: datetime64[ns] was the only one
        unit = "ns"
    per_sec = _TICKS_PER_SECOND.get(unit)
    if per_sec is None:
        raise ValueError(
            f"Unsupported timestamp resolution {unit!r}; expected one of "
            f"{sorted(_TICKS_PER_SECOND)}."
        )

    ticks = ts.astype("int64").to_numpy()
    secs = np.zeros(ticks.shape, dtype=np.int64)
    # Round only where valid — NaT's int64 sentinel must never reach the
    # arithmetic, where it would sentinel a case's start to nonsense.
    if valid.any():
        secs[valid] = (ticks[valid] + per_sec // 2) // per_sec
    return secs, valid


#: A whole-number case attribute with fewer than this many distinct values is
#: offered as its **discrete levels** — one bin per value, which the filter and
#: segment UIs present as individual selectable values (like an enumeration) —
#: rather than quantile ranges. So a 1..5 rating reads and segments as its five
#: levels, not "1–2 / 2–3 / 4–5", *regardless of the requested bin count*. At or
#: above it the column is treated as genuinely continuous and gets quantile
#: bins. The attribute stays ``type="integer"`` (its per-case buffer keeps the
#: raw number, so the ƒ-formula ``attr(...)`` still reads a value to compare).
_MAX_DISCRETE_LEVELS = 10


def _fmt_num(x: float) -> str:
    """Format a numeric level: a plain integer when whole, else 4 sig figs."""
    return f"{x:.0f}" if float(x).is_integer() else f"{x:.4g}"


def _numeric_bins(numeric, bins: int) -> List[NumericBin]:
    """Quantile bins over a numeric case column.

    Uses the same ``qcut``-with-``duplicates="drop"`` approach as the
    family partitioner, so skewed columns collapse duplicate edges
    instead of raising.
    """
    import numpy as np
    import pandas as pd

    clean = pd.to_numeric(numeric, errors="coerce").dropna()
    if clean.empty:
        return []

    # Few distinct whole-number values (e.g. a 1..5 rating): one bin per value,
    # so a reader sees "3" rather than a "2–3" range that merges or splits the
    # levels — and the filter / segment UIs offer the individual levels like an
    # enumeration. This wins over the requested bin count: a low-cardinality
    # level column is discrete, not something to quantile. Degenerate [v, v]
    # bins segment correctly — both engines threshold on the next bin's ``lo``,
    # so the last bin absorbs the maximum.
    uniq = np.unique(clean.to_numpy())
    if 0 < uniq.size < _MAX_DISCRETE_LEVELS and bool(
            np.all(uniq == np.round(uniq))):
        return [NumericBin(label=_fmt_num(float(v)), lo=float(v), hi=float(v))
                for v in uniq]

    try:
        _, edges = pd.qcut(clean, q=max(1, bins), retbins=True,
                           duplicates="drop")
        edges = [float(e) for e in edges]
    except (ValueError, IndexError):
        edges = [float(clean.min()), float(clean.max())]
    if len(edges) < 2:
        edges = [float(clean.min()), float(clean.max()) + 1.0]

    return [
        NumericBin(label=f"{_fmt_num(edges[i])}–{_fmt_num(edges[i + 1])}",
                   lo=edges[i], hi=edges[i + 1])
        for i in range(len(edges) - 1)
    ]


def _build_attributes(log_df, case_ids, case_id_col: str,
                      bins: int) -> Tuple[List[CaseAttribute],
                                          Dict[str, Any]]:
    """Case-level attribute columns, aligned to ``case_ids`` order.

    Reuses the family partitioner's detection so a dashboard offers
    exactly the attributes the Family view can partition on — same
    typing, same boolean/integer/enumeration classification. The values
    keep the log's own spellings, which a partition merges.
    """
    import warnings

    import numpy as np
    import pandas as pd

    from ..discovery.families import detect_case_attributes

    try:
        with warnings.catch_warnings():
            # A log with no case-constant attributes is perfectly normal
            # for a dashboard — it simply offers time and resource axes
            # only. The detector warns about abandoning OR-fork mining,
            # which is not what is being attempted here and would only
            # confuse.
            warnings.filterwarnings(
                "ignore", message=".*case-constant attributes.*")
            specs, per_case_raw = detect_case_attributes(
                log_df, case_id_col=case_id_col, single_values=True)
    except Exception:  # detection is best-effort; a log may have none
        return [], {}
    if not specs or per_case_raw is None:
        return [], {}

    # per_case_raw is indexed by case ID; reindex onto our case order so
    # attribute row i describes case i in every other buffer.
    aligned = per_case_raw.reindex(case_ids)

    attrs: List[CaseAttribute] = []
    buffers: Dict[str, Any] = {}
    for i, spec in enumerate(sorted(specs.values(),
                                    key=lambda s: s.source_name)):
        col = spec.source_name
        if col not in aligned.columns:
            continue
        series = aligned[col]
        key = f"attr{i}"
        label = col[len("case:"):] if col.startswith("case:") else col

        if spec.type == "integer":
            buffers[key] = pd.to_numeric(
                series, errors="coerce").to_numpy(dtype=np.float64)
            attrs.append(CaseAttribute(
                name=col, label=label, type="integer",
                bins=_numeric_bins(series, bins), buffer=key))
        else:
            # Boolean and enumeration share an encoding; the type is kept
            # so the UI can offer a two-state toggle rather than a
            # multiselect. Labels are the log's own vocabulary, not a
            # normalised true/false.
            vals = [str(v) for v in
                    sorted(series.dropna().astype(str).unique())]
            buffers[key] = _code_column(
                series.astype(str).where(series.notna()), vals)
            attrs.append(CaseAttribute(
                name=col, label=label, type=spec.type,
                values=vals, buffer=key))
    return attrs, buffers


def _behaviour_attribute(behaviour, case_ids, taken: Sequence[str]
                         ) -> Tuple[Optional[CaseAttribute], Any]:
    """The behavioural-variant attribute for ``case_ids``, and its buffer.

    ``behaviour`` is a
    :class:`~pm4py_ucm.algo.discovery.variants.clustering.ClusteringResult`
    (anything with ``.variants`` carrying ``variant_id``, ``case_ids`` and
    ``partial_order_expression``). Values keep the clustering's own ids and
    order — ``v1`` is the most frequent — so a variant here is the variant
    of the same name in the scenario reports. A case that did not replay on
    the model belongs to no variant and is *missing*, never lumped into a
    bucket of its own: it leaves every segment's denominator.

    Returns ``(None, None)`` when no case maps to a variant, or the log
    already has an attribute of this name.
    """
    variants = list(getattr(behaviour, "variants", None) or [])
    if not variants or BEHAVIOUR_ATTRIBUTE in taken:
        return None, None
    of_case: Dict[str, str] = {}
    for v in variants:
        for cid in v.case_ids:
            of_case[str(cid)] = v.variant_id
    per_case = [of_case.get(str(cid)) for cid in case_ids]
    present = set(x for x in per_case if x is not None)
    if not present:
        return None, None
    # Only variants with a case in this table (a sampled table may miss the
    # rare ones), in the clustering's frequency order.
    kept = [v for v in variants if v.variant_id in present]
    values = [v.variant_id for v in kept]
    attr = CaseAttribute(
        name=BEHAVIOUR_ATTRIBUTE, label=BEHAVIOUR_ATTRIBUTE,
        type="enumeration", values=values, buffer="behaviour",
        descriptions={v.variant_id: v.partial_order_expression
                      for v in kept if v.partial_order_expression})
    return attr, _code_column(per_case, values)


def _handover_buffers(handover, case_ids, taken: Sequence[str] = ()
                      ) -> Tuple[Dict[str, Any], Optional[CaseAttribute]]:
    """The per-case hand-over columns from a mined network's
    :attr:`~pm4py_ucm.algo.handover.HandoverNetwork.case_stats`, and the
    :data:`SLOWEST_HANDOVER_ATTRIBUTE` case attribute (``None`` when no
    case has a hand-over delay, or the log already has an attribute of
    that name).

    A case the network did not count (no fitting or aligned path) is
    *missing* in every column — it leaves the denominators, as a case with
    no behavioural variant does. Delays are whole seconds; the dtype's
    maximum is the missing sentinel, as for ``sdt``.
    """
    import numpy as np

    stats = getattr(handover, "case_stats", None) or {}
    n = len(case_ids)
    u16 = np.iinfo(np.uint16).max
    u32 = np.iinfo(np.uint32).max
    ho_n = np.full(n, u16, dtype=np.uint16)
    ho_kept = np.full(n, u16, dtype=np.uint16)
    ho_perf = np.full(n, u16, dtype=np.uint16)
    ho_maxd = np.full(n, u32, dtype=np.uint32)
    ho_sumd = np.full(n, u32, dtype=np.uint32)
    for i, cid in enumerate(case_ids):
        cs = stats.get(str(cid))
        if cs is None:
            continue
        ho_n[i] = min(cs.handovers, u16 - 1)
        ho_kept[i] = min(cs.kept, u16 - 1)
        ho_perf[i] = min(cs.performers, u16 - 1)
        if cs.max_delay is not None:
            ho_maxd[i] = min(int(round(cs.max_delay)), u32 - 1)
        if cs.total_delay is not None:
            ho_sumd[i] = min(int(round(cs.total_delay)), u32 - 1)
    buffers = {"ho_n": ho_n, "ho_kept": ho_kept, "ho_perf": ho_perf,
               "ho_maxd": ho_maxd, "ho_sumd": ho_sumd}

    # The slowest hand-over as an enumeration: its values are the pairs
    # that are slowest in at least one case, most frequent first, labelled
    # "from → to"; a case without a delay has no value.
    attr = None
    if SLOWEST_HANDOVER_ATTRIBUTE not in taken:
        pairs = []
        for cid in case_ids:
            cs = stats.get(str(cid))
            pairs.append(f"{cs.slowest_pair[0]} → {cs.slowest_pair[1]}"
                         if cs is not None and cs.slowest_pair else None)
        counts: Dict[str, int] = {}
        for p in pairs:
            if p is not None:
                counts[p] = counts.get(p, 0) + 1
        if counts:
            values = sorted(counts, key=lambda p: (-counts[p], p))
            edges = getattr(handover, "edges", {}) or {}
            descriptions = {}
            for p in values:
                a, _, b = p.partition(" → ")
                e = edges.get((a, b))
                if e is not None and e.median_delay is not None:
                    descriptions[p] = (
                        f"{e.count:,} hand-offs in {e.cases:,} cases; "
                        f"median delay {e.median_delay / 86400:.1f} d")
            attr = CaseAttribute(
                name=SLOWEST_HANDOVER_ATTRIBUTE,
                label=SLOWEST_HANDOVER_ATTRIBUTE, type="enumeration",
                values=values, buffer="ho_slow", descriptions=descriptions)
            buffers["ho_slow"] = _code_column(pairs, values)
    return buffers, attr


def build_fact_table(
    log_df,
    *,
    log_name: str = "log",
    case_id_col: str = "case:concept:name",
    activity_col: str = "concept:name",
    timestamp_col: str = "time:timestamp",
    start_timestamp_col: str = "start_timestamp",
    resource_col: str = "org:resource",
    bins: int = 4,
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
    sample_cases: int = DEFAULT_SAMPLE_CASES,
    behaviour=None,
    handover=None,
    cost_columns=None,
    currency: str = "",
    calendar=None,
) -> FactTable:
    """Build the client-side fact table for ``log_df``.

    Parameters
    ----------
    log_df
        The event log as a DataFrame — the same object the family
        partitioner works on (``_load_log_df`` in the web app).
    bins
        Quantile bins per numeric case attribute.
    max_payload_bytes
        Byte budget for the encoded payload. When the full table would
        exceed it, a deterministic sample of ``sample_cases`` cases is
        built instead and :attr:`FactTable.sampled_from` records the true
        population. Set to ``0`` to disable the budget entirely.
    behaviour
        Optional concurrency-aware variant clustering of this same log —
        the result of
        :func:`pm4py_ucm.algo.discovery.variants.clustering.cluster` (or
        ``synthesize_scenarios``' clustering). When given, each case's
        **behavioural variant** becomes a case attribute named
        :data:`BEHAVIOUR_ATTRIBUTE`, usable as a segment axis and a filter
        like any other. Unlike the built-in ``variant`` axis, which
        distinguishes every activity *sequence*, it folds the interleavings
        of parallel activities into one variant — relative to the process
        tree the clustering replayed on.
    handover
        Optional :class:`~pm4py_ucm.algo.handover.HandoverNetwork` mined on
        this same log. When given, each counted case gets its hand-over
        figures as five per-case columns (hand-offs, kept, distinct
        performers, longest and total hand-over delay), which the
        ``handover*`` catalog metrics read; :attr:`FactTable.handover` is
        then true. See ``docs/handover_dashboard.md``.
    cost_columns, currency
        The log's cost columns (:mod:`pm4py_ucm.algo.cost`): their sum
        per event becomes the ``cost`` buffer (``NaN`` where no column is
        set), read by the ``caseCost`` / ``actCost`` metrics;
        :attr:`FactTable.cost` is then true. ``currency`` is the label
        shown after a cost.
    calendar
        A :class:`~pm4py_ucm.util.timing.BusinessCalendar` (or its dict):
        every duration metric is then measured in its working time, from
        the ``wdt`` / ``wsdt`` buffers, and :attr:`FactTable.clock` is
        ``"working"``. When it gives roles or resources calendars of their
        own, the ``wsvc`` buffer holds each event's service time on its
        performer's calendar, which the service-time metric reads.

    Returns
    -------
    FactTable
        Ready to :meth:`~FactTable.to_payload`.
    """
    import numpy as np
    import pandas as pd

    for col in (case_id_col, activity_col, timestamp_col):
        if col not in log_df.columns:
            raise ValueError(
                f"Log is missing the required column {col!r}. "
                f"Available columns: {sorted(log_df.columns)}"
            )

    # An event without a case id belongs to no case: it is dropped and
    # counted, like one without a timestamp (see the module docstring).
    has_case = log_df[case_id_col].notna()
    no_case_events = int((~has_case).sum())
    if no_case_events:
        log_df = log_df[has_case]

    full_cases = int(log_df[case_id_col].nunique())
    sampled_from: Optional[int] = None

    # A cheap up-front estimate (6 B/event + 8 B/case, ×4/3 for base64)
    # decides sampling without building the buffers twice.
    if max_payload_bytes:
        est = ((len(log_df) * 6 + full_cases * 8) * 4) // 3
        if est > max_payload_bytes and full_cases > sample_cases:
            rng = np.random.default_rng(SAMPLE_SEED)
            uniq = pd.Index(log_df[case_id_col].unique())
            keep = set(uniq[rng.choice(len(uniq), size=sample_cases,
                                       replace=False)])
            log_df = log_df[log_df[case_id_col].isin(keep)]
            sampled_from = full_cases

    # Drop unparseable timestamps before anything positional depends on
    # them; see the module docstring.
    _, ts_valid = _epoch_seconds(log_df[timestamp_col])
    bad_ts_events = int((~ts_valid).sum())
    if bad_ts_events:
        log_df = log_df[ts_valid]
    dropped_events = bad_ts_events + no_case_events

    df = log_df.sort_values([case_id_col, timestamp_col], kind="stable")
    completed = pd.to_datetime(df[timestamp_col], utc=True, errors="coerce")
    ts, _ = _epoch_seconds(completed)

    case_codes, case_ids = pd.factorize(df[case_id_col], sort=False)
    n_cases = len(case_ids)
    counts = np.bincount(case_codes, minlength=n_cases)
    offsets = np.zeros(n_cases + 1, dtype=np.uint32)
    np.cumsum(counts, out=offsets[1:])

    # When a case starts. On an interval log that is the earliest moment
    # any of its events *started*, not the first completion: the first
    # activity's own duration is part of the case. This is the definition
    # of pm4py_ucm.util.timing (shared with the family statistics and the
    # partition advisor), applied to the integer seconds held here — an
    # event whose start is missing, unparseable or after its own
    # completion counts from its completion.
    interval = start_timestamp_col in df.columns
    begins = ts
    if interval:
        started = pd.to_datetime(df[start_timestamp_col], utc=True, errors="coerce")
        sts, sts_valid = _epoch_seconds(started)
        # A start after its own completion is meaningless — mark it
        # missing rather than clamp it to a fake zero-length service time
        # that would quietly drag every mean down. Same for a start that
        # did not parse.
        # Validate before rounding. A 100 ms inversion must not create a
        # valid service sample or a wait of potentially many hours.
        bad = ~sts_valid | (started > completed).to_numpy()
        begins = np.where(bad, ts, sts)
    starts = np.minimum.reduceat(begins, offsets[:-1].astype(np.int64))
    deltas = (ts - np.repeat(starts, counts))
    # A clock skew or unparsed timestamp must not wrap the unsigned
    # buffer into a colossal duration; clamp and let it read as 0.
    deltas = np.clip(deltas, 0, None).astype(np.uint32)

    activities = sorted(df[activity_col].astype(str).unique())

    buffers: Dict[str, Any] = {
        "off": offsets,
        # Older and far-future epochs would wrap modulo 2**32.
        # Both decoders already support exact integer seconds in float64.
        "start": starts.astype(np.uint32 if starts.min(initial=0) >= 0 and
                               starts.max(initial=0) <= np.iinfo(np.uint32).max else np.float64),
        "act": _code_column(df[activity_col].astype(str), activities),
        "dt": deltas,
    }

    resources: List[str] = []
    if resource_col in df.columns:
        resources = sorted(df[resource_col].dropna().astype(str).unique())
        if resources:
            buffers["res"] = _code_column(
                df[resource_col].astype(str).where(df[resource_col].notna()),
                resources)

    if interval:
        # No valid start precedes the case start, which is the earliest of
        # them, so the offset is never negative. (Up to 0.9.0 the case
        # start was the first completion and an earlier start was marked
        # missing — which dropped the first event of nearly every case
        # from the service time.)
        sdt = np.clip(sts - np.repeat(starts, counts), 0, None).astype(
            np.uint32)
        sdt[bad] = np.iinfo(np.uint32).max
        buffers["sdt"] = sdt

    attrs, attr_buffers = _build_attributes(
        log_df, pd.Index(case_ids), case_id_col, bins)
    buffers.update(attr_buffers)

    if behaviour is not None:
        b_attr, b_buffer = _behaviour_attribute(
            behaviour, case_ids,
            [a.name for a in attrs] + [a.label for a in attrs])
        if b_attr is not None:
            attrs.append(b_attr)
            buffers[b_attr.buffer] = b_buffer

    # The working clock (#175 stage 2): working seconds from the case start
    # to each completion (``wdt``) and start (``wsdt``), computed here once
    # so the browser never does calendar arithmetic. A difference of two
    # of them is the working time between the two instants.
    clock = "wall"
    if calendar is not None:
        from ...util.timing import calendar_from
        cal = calendar_from(calendar)
        if cal is not None:
            clock = "working"
            aware = getattr(getattr(pd.to_datetime(
                df[timestamp_col], errors="coerce"), "dt", None), "tz",
                None) is not None

            def _clk(sec):
                t = pd.to_datetime(pd.Series(np.asarray(sec, dtype=np.int64)),
                                   unit="s", utc=aware)
                return np.rint(cal.clock(t))

            case_clk = np.repeat(_clk(starts), counts)
            buffers["wdt"] = np.clip(_clk(ts) - case_clk, 0, None).astype(
                np.uint32)
            if interval:
                wsdt = np.clip(_clk(np.where(bad, ts, sts)) - case_clk, 0,
                               None).astype(np.uint32)
                wsdt[bad] = np.iinfo(np.uint32).max
                buffers["wsdt"] = wsdt
                # Calendars per role and resource: an event's own time
                # (its service time) on its performer's calendar, which a
                # difference of two process clocks cannot give.
                if getattr(cal, "assign", ()):
                    def _ts(sec):
                        return pd.to_datetime(
                            pd.Series(np.asarray(sec, dtype=np.int64)),
                            unit="s", utc=aware)
                    own = np.rint(cal.event_seconds(
                        _ts(np.where(bad, ts, sts)), _ts(ts),
                        frame=df.reset_index(drop=True)))
                    wsvc = np.clip(np.nan_to_num(own), 0, None).astype(
                        np.uint32)
                    wsvc[bad] = np.iinfo(np.uint32).max
                    buffers["wsvc"] = wsvc

    has_cost = False
    if cost_columns:
        from ..cost import event_costs, resolve_cost_columns
        cols = resolve_cost_columns(df, cost_columns)
        if cols:
            buffers["cost"] = event_costs(df, cols).to_numpy(
                dtype=np.float64, copy=True)
            has_cost = True

    has_handover = False
    if handover is not None and getattr(handover, "case_stats", None):
        h_buffers, h_attr = _handover_buffers(
            handover, case_ids,
            [a.name for a in attrs] + [a.label for a in attrs])
        buffers.update(h_buffers)
        if h_attr is not None:
            attrs.append(h_attr)
        has_handover = True

    return FactTable(
        log_name=log_name,
        activities=activities,
        resources=resources,
        attributes=attrs,
        buffers=buffers,
        n_cases=n_cases,
        n_events=int(len(df)),
        interval_log=interval,
        sampled_from=sampled_from,
        dropped_events=dropped_events,
        handover=has_handover,
        cost=has_cost,
        currency=str(currency or ""),
        clock=clock,
        case_ids=list(case_ids),
    )
