"""Writing an event log as XES with the dates it holds.

``pm4py.write_xes`` uses the fast ``r4pm`` (or ``rustxes``) writer when one
is installed, and that writer takes every timestamp for nanoseconds. pandas
3 keeps the timestamps it parses in microseconds, so the file came out with
dates in January 1970 and durations 1,000 times too short. A Parquet file
can bring other units on any pandas. PM4Py's own writer is not affected.
"""
from __future__ import annotations


def _nanoseconds(column):
    """``column`` in nanoseconds; ``OutOfBoundsDatetime`` if a date does not
    fit (after 2262)."""
    import pandas as pd
    out = column.dt.as_unit("ns")
    # pandas 3 wraps an Arrow-backed date around instead of raising: 9999
    # came back as 1816.
    if isinstance(column.dtype, pd.ArrowDtype) and \
            not out.dt.as_unit(column.dt.unit).equals(column):
        raise pd.errors.OutOfBoundsDatetime(
            f"{column.name!r} holds a date that nanoseconds cannot")
    return out


def _dates_as_timestamps(column):
    """A column of dates without a time (Arrow's, or Python ``date`` objects:
    both come from Parquet) as timestamps at midnight; any other as it is.

    XES has no date without a time, and ``r4pm`` writes these as
    ``Date(20457)``."""
    import pandas as pd
    if isinstance(column.dtype, pd.ArrowDtype):
        import pyarrow as pa
        if pa.types.is_date(column.dtype.pyarrow_dtype):
            return column.astype(pd.ArrowDtype(pa.timestamp("us")))
    elif column.dtype == object and \
            pd.api.types.infer_dtype(column, skipna=True) == "date":
        return column.astype("datetime64[us]")
    return column


def write_log_xes(log_df, path, case_id_key: str = "case:concept:name") -> None:
    """Write the event table ``log_df`` to ``path`` as XES, whatever the unit
    of its timestamps. A date without a time is written at midnight.
    ``log_df`` is left as it is."""
    import pandas as pd
    import pm4py

    def replaced(frame, columns):
        """``frame`` with ``columns`` (name -> values), sharing the rest."""
        if columns:
            frame = frame.copy(deep=False)
            for name, values in columns.items():
                frame[name] = values
        return frame

    kwargs = {}
    dated = {c: _dates_as_timestamps(log_df[c]) for c in log_df.columns}
    log_df = replaced(log_df, {c: v for c, v in dated.items()
                               if v.dtype != log_df[c].dtype})
    # Kind "M" covers NumPy, time-zone aware and Arrow-backed timestamps;
    # pandas 2's own check misses Arrow's.
    columns = [c for c in log_df.columns
               if getattr(log_df[c].dtype, "kind", None) == "M"
               and getattr(log_df[c].dt, "unit", "ns") != "ns"]
    try:
        log_df = replaced(log_df, {c: _nanoseconds(log_df[c])
                                   for c in columns})
    except pd.errors.OutOfBoundsDatetime:
        # "9999-12-31" for "no end", say. PM4Py's own writer, slower, writes
        # any date.
        kwargs["variant_str"] = "line_by_line"
    pm4py.write_xes(log_df, str(path), case_id_key=case_id_key, **kwargs)
