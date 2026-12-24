"""Writing an event log as XES with the dates it holds.

``pm4py.write_xes`` uses the fast ``r4pm`` (or ``rustxes``) writer when one
is installed, and that writer takes every timestamp for nanoseconds. pandas
3 keeps the timestamps it parses in microseconds, so the file came out with
dates in January 1970 and durations 1,000 times too short. A Parquet file
can bring other units on any pandas. PM4Py's own writer is not affected.
"""
from __future__ import annotations


def write_log_xes(log_df, path, case_id_key: str = "case:concept:name") -> None:
    """Write the event table ``log_df`` to ``path`` as XES, whatever the unit
    of its timestamps. ``log_df`` is left as it is."""
    import pandas as pd
    import pm4py
    kwargs = {}
    units = {c: log_df[c].dt.as_unit for c in log_df.columns
             if pd.api.types.is_datetime64_any_dtype(log_df[c])
             and getattr(log_df[c].dt, "unit", "ns") != "ns"}
    try:
        log_df = log_df.assign(**{c: as_unit("ns")
                                  for c, as_unit in units.items()})
    except pd.errors.OutOfBoundsDatetime:
        # A date nanoseconds cannot hold (after 2262: "9999-12-31" for "no
        # end"). PM4Py's own writer, slower, writes any date.
        kwargs["variant_str"] = "line_by_line"
    pm4py.write_xes(log_df, str(path), case_id_key=case_id_key, **kwargs)
