"""An event log as the table the analyses read."""
from __future__ import annotations

from typing import Any


def as_dataframe(log: Any) -> Any:
    """``log`` as a pandas table with PM4Py's column names: a table is
    returned as it is, and a PM4Py ``EventLog`` is converted."""
    if hasattr(log, "columns") and hasattr(log, "iterrows"):
        return log
    import pm4py
    return pm4py.convert_to_dataframe(log)
