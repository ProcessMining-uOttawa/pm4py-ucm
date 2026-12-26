"""Turning a mapped table into a pm4py event log, now in the library
(:mod:`pm4py_ucm.project.tables`, #164). This module keeps the app's names.
"""
from __future__ import annotations

from pm4py_ucm.project.tables import (  # noqa: F401
    CANONICAL_COLUMNS as _CANONICAL,
    TABLE_LABELS as _TABLE_LABELS,
    coerce_str_object as _coerce_str_object,
    format_table as _format_csv_df,
    parse_stamps as _parse_stamps,
    read_event_log as _read_log_for_scenarios,
    stamps_from_column as _stamps_from_column,
)
