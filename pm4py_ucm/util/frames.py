"""An event log as the table the analyses read."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping, Union

if TYPE_CHECKING:                                   # pragma: no cover
    import pandas as pd
    from pm4py.objects.log.obj import EventLog

    from .timing import BusinessCalendar

#: A log: a pandas table with PM4Py's column names, or a PM4Py ``EventLog``.
LogLike = Union["pd.DataFrame", "EventLog"]
#: A business calendar, the dictionary a project stores for one, or its JSON.
CalendarLike = Union["BusinessCalendar", Mapping[str, Any], str, None]


def as_dataframe(log: LogLike) -> "pd.DataFrame":
    """``log`` as a pandas table with PM4Py's column names: a table is
    returned as it is, and a PM4Py ``EventLog`` is converted.

    The log given is left as it was. PM4Py's conversion writes the attributes
    of each trace into its events, over an attribute of the event that has
    the same name; here it does so on copies of the events."""
    if hasattr(log, "columns") and hasattr(log, "iterrows"):
        return log
    import pm4py
    from pm4py.objects.log.obj import Event, EventLog, Trace
    if isinstance(log, EventLog):
        log = EventLog(
            [Trace([Event(dict(e)) for e in t],
                   attributes=dict(t.attributes)) for t in log],
            attributes=dict(log.attributes),
            extensions=dict(log.extensions),
            omni_present=dict(log.omni_present),
            classifiers=dict(log.classifiers),
            properties=dict(log.properties))
    return pm4py.convert_to_dataframe(log)
