"""An event log as the table the analyses read."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, ForwardRef, Mapping, Union

if TYPE_CHECKING:                                   # pragma: no cover
    import pandas as pd
    from pm4py.objects.log.obj import EventLog

    from .timing import BusinessCalendar

    #: A log: a pandas table with PM4Py's column names, or a PM4Py
    #: ``EventLog``.
    LogLike = Union[pd.DataFrame, EventLog]
    #: A business calendar, the dictionary a project stores for one, or its
    #: JSON.
    CalendarLike = Union[BusinessCalendar, Mapping[str, Any], str, None]
else:
    class _Later:
        """A module that is imported when one of its names is asked for.

        Importing this package loads neither pandas nor PM4Py. The types
        below name them all the same, and ``typing.get_type_hints`` has to
        find them: it reads the names here, which loads the module then. A
        package that is not installed gives ``Any``."""

        def __init__(self, module: str) -> None:
            self._module = module

        def __getattr__(self, name: str) -> Any:
            import importlib
            try:
                return getattr(importlib.import_module(self._module), name)
            except ImportError:
                return Any

    pd = _Later("pandas")
    _pm4py_log = _Later("pm4py.objects.log.obj")
    _timing = _Later(__name__.rpartition(".")[0] + ".timing")

    def _here(name: str) -> ForwardRef:
        """A reference to ``name`` of this module that can be read from
        any other: Python 3.14 reads a reference inside a type in the
        module of the function that uses the type, not in the one that
        declares it."""
        return ForwardRef(
            f"__import__('importlib').import_module({__name__!r}).{name}")

    LogLike = Union[_here("pd.DataFrame"), _here("_pm4py_log.EventLog")]
    CalendarLike = Union[_here("_timing.BusinessCalendar"),
                         Mapping[str, Any], str, None]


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


def case_ids_as_text(ids: Any) -> Any:
    """The case ids of a column as texts, which is how they are returned and
    compared. ``ValueError`` when two different ids are the same once written
    as text, such as the number 1 and the text "1": they would count as one
    case."""
    text = ids.astype(str)
    if ids.nunique() != text[ids.notna()].nunique():
        raise ValueError("Two different case ids are the same once written "
                         "as text.")
    return text
