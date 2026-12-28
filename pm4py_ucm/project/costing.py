"""How a project's costs are read: its cost model with the calendar it is
priced on, and the columns every cost figure sums.

Shared by the web app and the MCP server (#164).
"""
from __future__ import annotations

import json
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

HOURS = ("24/7", "calendar")


def active(model: Optional[Mapping[str, Any]]) -> bool:
    """Whether a project uses its cost model. One that does not say so is
    kept and not used, though :class:`CostModel` alone would price with it."""
    return bool(model) and dict(model or {}).get("source") in (
        "model", "both")


def hours_of(model: Optional[Mapping[str, Any]]) -> str:
    """"24/7" or "calendar" for a committed model: its ``hours``, or for a
    stage-1 model, whether it had working hours of its own."""
    m = dict(model or {})
    if m.get("hours") in HOURS:
        return m["hours"]
    return "calendar" if m.get("working_hours") else "24/7"


def effective_columns(log_columns: Sequence[str],
                      model: Optional[Mapping[str, Any]]) -> Tuple[str, ...]:
    """The cost columns every consumer reads (see
    :func:`pm4py_ucm.algo.cost_model.effective_cost_columns`)."""
    from pm4py_ucm.algo.cost_model import MODEL_COST_COLUMN

    own = tuple(c for c in log_columns if c != MODEL_COST_COLUMN)
    if not model or not active(model):
        return own
    if model["source"] == "model":
        return (MODEL_COST_COLUMN,)
    return own + (MODEL_COST_COLUMN,)


def priced(model: Mapping[str, Any], calendar=None) -> Dict[str, Any]:
    """The model as it prices events: on the business calendar
    (``hours`` "calendar") its ``working_hours`` is the calendar in force
    (``calendar``, else what the model carried), around the clock none."""
    m = dict(model)
    if hours_of(m) == "calendar":
        m["working_hours"] = (dict(calendar) if calendar
                              else m.get("working_hours"))
    else:
        m["working_hours"] = None
    return m


def in_spec(filter_spec: Tuple, model: Mapping[str, Any],
            calendar=None) -> Tuple:
    """``filter_spec`` with the model as its ``cost_model`` entry (a JSON
    string, so the spec stays hashable and its fingerprint stable), priced
    on ``calendar`` when its hours say so."""
    rest = tuple((k, v) for k, v in filter_spec if k != "cost_model")
    entry = ("cost_model", json.dumps(priced(model, calendar),
                                      sort_keys=True))
    return tuple(sorted(rest + (entry,)))
