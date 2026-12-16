"""One spelling for a performer (or role) name, shared by every table that
looks performers up: the rate table, the suggested rates and the calendars
per role and resource.

A table row's name is text (``CostRow`` and the calendar CSVs store text),
while a log column can hold numbers, nullable strings or ``pd.NA``. Each
lookup used to convert on its own, and they disagreed: ``suggest_rates``
wrote the row ``"42"`` for worker ``42`` and ``CostModel`` then compared it
with the integer 42 and missed it. :func:`name_key` is the one conversion.
"""

from __future__ import annotations

import numbers
from typing import Any, Optional, SupportsInt, cast


def name_key(value: Any) -> Optional[str]:
    """The text a table row would use for ``value``, or ``None`` when it is
    missing (``None``, ``NaN``, ``NaT``, ``pd.NA``, or text that is empty
    or only spaces).

    Integers, and floats that hold a whole number (a numeric column with a
    gap is read as float), become their digits: 42, ``np.int64(42)`` and
    42.0 are all ``"42"``. Text is kept as written apart from surrounding
    spaces (table names are stripped), so ``"001"`` and ``"1"`` stay two
    people."""
    if value is None:
        return None
    try:
        import pandas as pd
        if pd.isna(value):
            return None
    except (TypeError, ValueError):  # list-likes are not names, but be safe
        pass
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, numbers.Integral):
        return str(int(value))
    if isinstance(value, numbers.Real) and float(value).is_integer():
        return str(int(cast(SupportsInt, value)))
    return str(value).strip() or None


def name_keys(values):
    """:func:`name_key` for each of ``values``: an object array."""
    import numpy as np
    return np.array([name_key(v) for v in values], dtype=object)


def performer_present(values):
    """A boolean mask of the Series ``values``: True where a performer is
    present, False where it is missing (NaN, None, ``pd.NA``) or text that
    is empty or only spaces, the rule of :func:`name_key`. The values
    themselves are not changed: "Ann Lee" keeps its inner space."""
    return values.notna() & values.astype(str).str.strip().ne("")


def attribute_names(spec, columns=None) -> list:
    """The attribute names a performer setting names, in order.

    The web app's convention (``ucm_app.constants._performer_names``): one
    name, or several separated by **commas**, so a column whose name holds
    a space (``Assigned To``) is one attribute. A part with spaces that is
    not one of ``columns`` (when given) while some of its words are is read
    as a whitespace-separated list, as the APIs that documented one always
    did (``"org:resource org:role"``). A list or tuple is taken as given."""
    if spec is None:
        return []
    if not isinstance(spec, str):
        return [str(a) for a in spec]
    have = None if columns is None else {str(c) for c in columns}
    out = []
    for part in (p.strip() for p in spec.split(",")):
        if not part:
            continue
        words = part.split()
        if have is not None and part not in have and len(words) > 1 \
                and any(w in have for w in words):
            out.extend(words)
        else:
            out.append(part)
    return out
