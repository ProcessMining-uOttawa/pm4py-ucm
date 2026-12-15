"""What a mined family is mined from, said once (#337).

A family kept in the session (``family_result``) is shown by two views,
the Family view's tabs and the Dashboards' session report, and its kept
drawings, report and downloads are cached under a fingerprint, not under
the family itself. Whether a kept family is still the one to show was
decided in two places with two hand-written lists of inputs, and each
lacked something the other had: a family mined with other costs stayed in
the session report, and a family mined again without the replay was drawn
from the first one's drawings.

Here the inputs are one record, :class:`Base`, built once per run by the
app script from the values it mines with. The script's guard, on every
view, uses :func:`base_fingerprint`; the Cells tab extends the same record
with its :class:`Partition` and uses :func:`fingerprint`. A new mining
input is a new field: it then reaches both.

What is *not* here, on purpose: the notation, the heat-map, the palette
and the currency. They change how a family is drawn or written, not what
it is, and the caches of the drawings add them to their own keys; a
change of one must not ask for the family to be mined again.

No Streamlit and no state: values handed over, nothing kept.
"""
from __future__ import annotations

import hashlib
from typing import Any, NamedTuple, Tuple


class Base(NamedTuple):
    """Every input of a family's mining but the partition: what any
    family of this log would be mined from."""
    #: The log: its identity, and how it is read.
    log_hash: str
    log_kind: str
    csv_columns: Any
    #: The filter in force.
    filter_spec: Tuple
    #: The miner's settings.
    noise_threshold: float
    decomposition_spec: Any
    prune_spec: Tuple
    #: Who performs, and from which share of an activity's events.
    resource_attribute: str
    min_support: Any
    #: The statistics computed on each cell.
    overlay_nodes: Tuple
    overlay_edges: Tuple
    #: Whether the replay ran: with it, each cell has its traversal counts.
    replay: bool
    #: What the costs and the durations are counted with.
    cost_columns: Tuple
    calendar_json: str


class Partition(NamedTuple):
    """How the cases are divided into cells."""
    attributes: Tuple[str, ...]
    min_cases: int
    max_values: int
    bins: int
    include_values: Any


def _digest(*parts) -> str:
    return hashlib.sha256(repr(parts).encode("utf-8")).hexdigest()


def base_fingerprint(base: Base) -> str:
    """The identity of "any family of this log, mined as now"."""
    if not isinstance(base, Base):
        raise TypeError("a family_id.Base is wanted")
    return _digest("family-base", tuple(base))


def fingerprint(base: Base, partition: Partition) -> str:
    """The identity of one mined family: its base and its partition. Two
    families with the same fingerprint are the same family, which is what
    the kept drawings, the report and the downloads rely on."""
    if not isinstance(partition, Partition):
        raise TypeError("a family_id.Partition is wanted")
    return _digest("family", base_fingerprint(base), tuple(partition))
