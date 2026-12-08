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
from typing import Any, Optional


def name_key(value: Any) -> Optional[str]:
    """The text a table row would use for ``value``, or ``None`` when it is
    missing (``None``, ``NaN``, ``NaT``, ``pd.NA``).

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
        return value.strip()
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, numbers.Integral):
        return str(int(value))
    if isinstance(value, numbers.Real) and float(value).is_integer():
        return str(int(value))
    return str(value).strip()


def name_keys(values):
    """:func:`name_key` for each of ``values``: an object array."""
    import numpy as np
    return np.array([name_key(v) for v in values], dtype=object)
