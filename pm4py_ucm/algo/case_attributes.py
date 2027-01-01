"""Which value of an attribute a case has, and where it comes from.

One projection for everything that groups cases by an attribute (splits,
families, advisors, the comparison of groups, the attribute filter): the
value of a case is the first one that is set, on whichever of its events
(#379). :func:`project_case_attribute` gives it three ways, each by case id:

* ``written``: as the log writes it;
* ``value``: with one spelling for each value (``A`` and ``a`` are one, called
  by the most frequent of the two), as a split names it; a number is written
  one way (``2`` for ``2`` and ``2.0``);
* ``group``: in groups that can be compared, ranges for a number with many
  values and *Other* for rare ones.

and says, for each case, whether its value is that of its first event, of a
later one, or missing (``source``), and whether its events have more than one
(``several``; it keeps the first). In a numeric attribute, a value that is no
number (``pending``) is kept as written and is a value of its own, in no
group: ``unusable`` has these cases, apart from the ``missing`` ones, and
``without_group`` both. Mined conditions and the reasons for a wait
do not read this: they take the first event only, since a value recorded later
may not have been known by then.

The first event of a case is its first row: the rows have to be in the order
of the events, as PM4Py's readers and the app give them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ..util.frames import LogLike, as_dataframe

#: Where the value of a case comes from.
FIRST_EVENT, LATER_EVENT, MISSING = "first_event", "later_event", "missing"


@dataclass(frozen=True)
class CaseAttribute:
    """An attribute of the cases of a log. The Series are by case id, as
    text, and have every case of the log."""

    #: The column of the log.
    name: str
    #: ``boolean``, ``integer`` or ``enumeration``.
    kind: str
    written: Any
    value: Any
    group: Any
    #: :data:`FIRST_EVENT`, :data:`LATER_EVENT` or :data:`MISSING`.
    source: Any
    #: Whether the events of the case have more than one value. Two
    #: spellings of a value are one.
    several: Any
    #: Whether the case has a value that is in no group: in a numeric
    #: attribute, one that is no number.
    not_a_number: Any = None

    @property
    def cases(self) -> int:
        return len(self.source)

    def ids(self, source: str) -> List[str]:
        """The cases whose value comes from ``source``."""
        return [str(c) for c in self.source.index[self.source == source]]

    @property
    def missing(self) -> List[str]:
        return self.ids(MISSING)

    @property
    def unusable(self) -> List[str]:
        """The cases with a value that is in no group."""
        if self.not_a_number is None:
            return []
        return [str(c) for c in self.not_a_number.index[self.not_a_number]]

    @property
    def without_group(self) -> List[str]:
        """The cases in no group: without a value, or with an unusable one.
        A comparison of groups counts them as without value."""
        return [str(c) for c in self.group.index[self.group.isna()]]

    @property
    def late(self) -> List[str]:
        return self.ids(LATER_EVENT)

    @property
    def with_several(self) -> List[str]:
        return [str(c) for c in self.several.index[self.several]]

    def by_value(self, grouped: bool = False) -> Dict[str, List[str]]:
        """``{value: case ids}``, of the groups with ``grouped``."""
        known = (self.group if grouped else self.value).dropna()
        return {str(v): [str(c) for c in g.index]
                for v, g in known.groupby(known.map(str), sort=False)}


def number_key(value: Any) -> Optional[str]:
    """One way to write a number, whatever its spelling (``2`` for ``2``,
    ``2.0`` and ``2e0``); ``None`` for what is no number."""
    import math
    from decimal import Decimal, InvalidOperation
    if isinstance(value, bool):
        return None
    try:
        as_float = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(as_float):
        return None
    try:
        exact = Decimal(str(value).strip())
    except InvalidOperation:
        exact = Decimal(repr(as_float))
    if exact == exact.to_integral_value():
        return str(int(exact))
    return format(exact.normalize(), "f")


def project_case_attribute(log_df: LogLike, attribute: str,
                           case_id_col: str = "case:concept:name",
                           ) -> CaseAttribute:
    """The values of ``attribute``, a column of the log or its name without
    ``case:``, for each case. ``ValueError`` names the attributes there are,
    and refuses two case ids that are the same once written as text."""
    import warnings

    import pandas as pd

    from .discovery.families.advisor import _bucket
    from .discovery.families.partition import (
        _resolve_spec, detect_case_attributes, one_spelling)
    from .discovery.scenarios.decision_mining import same_value_keys
    log_df = as_dataframe(log_df)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*case-constant attr.*")
        specs, raw = detect_case_attributes(
            log_df, case_id_col=case_id_col, single_values=True)
    spec = _resolve_spec(attribute, specs)
    assert raw is not None
    written = raw[spec.source_name].copy()
    written.index = written.index.astype(str)
    if not written.index.is_unique:
        raise ValueError("Two different case ids are the same once written "
                         "as text.")
    ids = log_df[case_id_col].astype(str).to_numpy()
    column = log_df[spec.source_name]
    keys = pd.Series(same_value_keys(column).to_numpy(), dtype=object)
    kinds = keys.groupby(ids, sort=False).nunique().reindex(
        written.index, fill_value=0)
    first = pd.Series(column.notna().to_numpy()).groupby(
        ids, sort=False).first().reindex(written.index, fill_value=False)
    source = pd.Series(MISSING, index=written.index, dtype=object)
    source[kinds > 0] = LATER_EVENT
    source[first.astype(bool)] = FIRST_EVENT
    group = _bucket(written, spec.type)
    value = one_spelling(written, spec.type).copy()
    if spec.type == "integer":
        # One spelling for a number too; what is no number stays as it is
        # written, so that its cases can still be chosen.
        value = written.map(
            lambda v: v if number_key(v) is None else number_key(v),
            na_action="ignore").astype(object)
    return CaseAttribute(
        name=spec.source_name, kind=str(spec.type), written=written,
        value=value, group=group, source=source, several=kinds > 1,
        not_a_number=written.notna() & group.isna())
