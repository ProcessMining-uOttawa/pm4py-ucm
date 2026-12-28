"""How a table's timestamp column is read — one policy for every reader.

The web app's table reader and the exported Python pipeline both read a
mapped timestamp (and start timestamp) column through :func:`read_timestamps`,
so a file gives the same events in both (#348 review):

* a datetime column is put on UTC;
* a **numeric** column is a date count: below 300,000 an Excel serial (days
  since 1899-12-30; 45000 is 2023), above an epoch whose unit (s, ms, us,
  ns) is guessed from the largest value. Day-first plays no part;
* a **text** column goes through pandas' strict ISO-8601 parser first, and
  only what that leaves unread through the per-element ``mixed`` parser,
  with ``dayfirst``. The split matters: dateutil applies day-first to
  ``2024-06-03`` too and returns 6 March. Day-first therefore changes
  ambiguous text dates (``03/06/2024``) and nothing else;
* the column is accepted only when at least one value, and at least half of
  the present ones, read as dates. A free-text column with the odd date in
  it is a wrong mapping, not a timestamp: :func:`read_timestamps` raises a
  ``ValueError`` naming the column, instead of quietly keeping a third of
  the events. Values that do not read stay missing (``NaT``); the reader
  leaves those rows out (a timestamp) or times them from the completion
  (a start).
"""
from __future__ import annotations

import warnings

__all__ = ["EXCEL_SERIAL_MAX", "parse_timestamps", "read_timestamps"]

#: Below this a numeric stamp is an Excel serial day count, not an epoch.
#: 300000 days is the year 2721; epoch seconds that small are January 1970.
EXCEL_SERIAL_MAX = 3e5

_HINTS = {
    "timestamp": ("Choose the column that holds each event's date/time in "
                  "the column mapping and apply the mapping again."),
    "start timestamp": ("Choose the column that holds each event's start in "
                        "the column mapping, or set it to (none), and apply "
                        "the mapping again."),
}


def _numeric(raw):
    import pandas as pd
    try:
        peak = float(pd.to_numeric(raw, errors="coerce").abs().max())
    except (TypeError, ValueError):
        return None
    if peak != peak:                    # NaN: nothing present
        return None
    try:
        if peak < EXCEL_SERIAL_MAX:
            return pd.to_datetime(raw, unit="D", origin="1899-12-30",
                                  utc=True, errors="coerce")
        unit = ("s" if peak < 1e11 else "ms" if peak < 1e14
                else "us" if peak < 1e17 else "ns")
        return pd.to_datetime(raw, unit=unit, utc=True, errors="coerce")
    except (TypeError, ValueError, OverflowError):
        return None


def _text(raw, dayfirst):
    import pandas as pd
    text = raw.astype(str).str.strip()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            out = pd.to_datetime(text, format="ISO8601", errors="coerce",
                                 utc=True)
        except (TypeError, ValueError):
            out = pd.Series(pd.NaT, index=text.index,
                            dtype="datetime64[ns, UTC]")
        rest = out.isna() & raw.notna()
        if rest.any():
            try:
                more = pd.to_datetime(text[rest], format="mixed",
                                      errors="coerce", utc=True,
                                      dayfirst=dayfirst)
            except (TypeError, ValueError):
                more = pd.to_datetime(text[rest], errors="coerce", utc=True,
                                      dayfirst=dayfirst)
            # One resolution for both parts: pandas may give s and us.
            out = out.astype(more.dtype) if out.dtype != more.dtype else out
            out[rest] = more
    return out


def parse_timestamps(raw, dayfirst: bool = False):
    """``raw`` (a pandas Series) as UTC datetimes, ``NaT`` where a value
    does not read; ``None`` when the column cannot be tried at all (a
    numeric column with nothing in it). No acceptance check: see
    :func:`read_timestamps`."""
    import pandas as pd
    if pd.api.types.is_datetime64_any_dtype(raw):
        return pd.to_datetime(raw, utc=True, errors="coerce")
    if pd.api.types.is_numeric_dtype(raw) and \
            not pd.api.types.is_bool_dtype(raw):
        return _numeric(raw)
    try:
        return _text(raw, bool(dayfirst))
    except (TypeError, ValueError):
        return None


class NotDates(ValueError):
    """A column mapped as a date holds none. The text quotes its first values,
    for whoever chose the column; ``unquoted`` does not."""

    def __init__(self, what: str, column: object, sample: str, hint: str):
        self.unquoted = (f"The column mapped as {what}, `{column}`, does not "
                         f"contain dates or times. {hint}")
        super().__init__(
            f"The column mapped as {what}, `{column}`, does not contain "
            f"dates or times (first values: {sample or 'empty'}). {hint}")


def read_timestamps(raw, dayfirst: bool = False, column: str = "",
                    what: str = "timestamp"):
    """:func:`parse_timestamps`, accepted only when at least one value and
    at least half of the present ones read as dates.

    Raises ``ValueError`` otherwise, naming ``column`` as the column mapped
    as ``what`` (``"timestamp"`` or ``"start timestamp"``), so a mapping
    panel can show it beside the selector that caused it."""
    parsed = parse_timestamps(raw, dayfirst)
    n_present = int(raw.notna().sum())
    n_parsed = int(parsed.notna().sum()) if parsed is not None else 0
    if n_parsed == 0 or n_parsed < 0.5 * n_present:
        sample = ", ".join(repr(v) for v in raw.dropna().astype(str).head(3))
        raise NotDates(what, column or raw.name, sample,
                       _HINTS.get(what, _HINTS["timestamp"]))
    return parsed

