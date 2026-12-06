"""Costs an event log already carries — stage 0 of cost analysis (issue #175).

Many logs come with a cost on each event: a simulator's ``ResourceCost``
and ``FixedCost`` (the bundled claims sample), an ERP's ``Cost`` or
``Amount`` column, a data team's derived figure. This module reads such
columns and sums them into **one cost per event**; everything else in
the package then aggregates that number the way it aggregates time:

* the performance overlay's ``cost_*`` activity metrics
  (:mod:`pm4py_ucm.algo.performance`, event-weighted like the rest);
* the dashboards' per-case ``caseCost`` and per-activity ``actCost``
  (:mod:`pm4py_ucm.algo.dashboards`, case-weighted like the rest);
* a cost per cell in the family statistics, and the cost of the work a
  performer receives in the hand-over network.

No rates, no calendar: those are stages 1 and 2 of the same issue, and
they will *produce* the per-event cost this module reads.

Which columns are costs is the caller's decision. :func:`detect_cost_columns`
proposes the numeric columns whose name contains "cost"; the web app
offers that proposal under *Costs* and lets the user change it. A cost
is the **sum** of the chosen columns on the event; an event with none of
them set has no cost (``NaN``), never zero, so it leaves every
denominator.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

#: A column is proposed as a cost when its name contains this, in any
#: case, and its values are numbers.
COST_NAME_HINT = "cost"


def detect_cost_columns(log_df) -> List[str]:
    """The numeric columns of ``log_df`` whose name contains "cost", in
    column order — the proposal a user confirms or changes."""
    import pandas as pd

    out: List[str] = []
    for col in log_df.columns:
        name = str(col)
        # The cost model's own column (stage 1) is not one of the log's.
        if name == "cost:model" or COST_NAME_HINT not in name.lower():
            continue
        s = log_df[col]
        if pd.api.types.is_bool_dtype(s):
            continue
        if pd.api.types.is_numeric_dtype(s):
            out.append(name)
            continue
        # A text column that is numbers (a CSV read as strings): accept it
        # when most of its present values parse.
        present = s.dropna()
        if len(present) == 0:
            continue
        parsed = pd.to_numeric(present, errors="coerce")
        if parsed.notna().sum() >= 0.9 * len(present):
            out.append(name)
    return out


def resolve_cost_columns(log_df, cost_columns=None) -> List[str]:
    """``cost_columns`` as a list of names present in ``log_df``.

    ``None`` means *detect*; a string is one column (or a comma- or
    whitespace-separated list); a sequence is taken as given. Names the
    log does not have are dropped, so a project's mapping survives a log
    whose columns changed.
    """
    if cost_columns is None:
        return detect_cost_columns(log_df)
    if isinstance(cost_columns, str):
        names = [c.strip() for c in cost_columns.replace(",", " ").split()]
    else:
        names = [str(c) for c in cost_columns]
    have = set(str(c) for c in log_df.columns)
    return [n for n in names if n in have]


def event_costs(log_df, cost_columns: Sequence[str]):
    """One cost per event: the sum of ``cost_columns``, as a float Series
    aligned with ``log_df``; ``NaN`` where no column is set."""
    import pandas as pd

    cols = [c for c in cost_columns if c in log_df.columns]
    if not cols:
        return pd.Series(float("nan"), index=log_df.index, dtype="float64")
    frame = pd.DataFrame({c: pd.to_numeric(log_df[c], errors="coerce")
                          for c in cols}, index=log_df.index)
    return frame.sum(axis=1, min_count=1).astype("float64")


def cost_stats(values) -> Dict[str, float]:
    """The eight aggregates the time metrics use — ``mean``, ``median``,
    ``min``, ``max``, ``std``, ``p90``, ``p95``, ``total`` — plus ``n``,
    over the present values of a cost Series. ``std`` is the sample
    standard deviation and is left out below two values; the percentiles
    use linear interpolation, as pandas computes them."""
    v = values.dropna()
    if len(v) == 0:
        return {}
    out = {
        "mean": float(v.mean()),
        "median": float(v.median()),
        "min": float(v.min()),
        "max": float(v.max()),
        "p90": float(v.quantile(0.9)),
        "p95": float(v.quantile(0.95)),
        "total": float(v.sum()),
        "n": int(len(v)),
    }
    if len(v) > 1:
        out["std"] = float(v.std())
    return out


def cost_by(log_df, cost_columns: Sequence[str], by: str,
            *, case_id_col: str = "case:concept:name") -> Dict[str, Dict[str, float]]:
    """Cost aggregates per value of column ``by`` (a performer attribute
    such as ``org:role``, or the activity): ``{value: {"total",
    "mean", "median", "p90", "max", "n", "cases", "share"}}``, ``share``
    being the value's part of the log's total cost. Events without a
    cost, or without the attribute, are left out."""
    import pandas as pd

    if by not in log_df.columns:
        return {}
    cost = event_costs(log_df, cost_columns)
    keep = cost.notna() & log_df[by].notna()
    if not keep.any():
        return {}
    frame = pd.DataFrame({"by": log_df.loc[keep, by].astype(str),
                          "cost": cost[keep],
                          "case": log_df.loc[keep, case_id_col].astype(str)
                          if case_id_col in log_df.columns else ""})
    total = float(frame["cost"].sum())
    out: Dict[str, Dict[str, float]] = {}
    for value, g in frame.groupby("by", sort=True):
        entry = cost_stats(g["cost"])
        entry["cases"] = int(g["case"].nunique())
        entry["share"] = entry["total"] / total if total else 0.0
        out[str(value)] = entry
    return out


def format_cost(value: Optional[float], currency: str = "") -> str:
    """``1,234.50`` with an optional currency label after it."""
    if value is None or value != value:
        return "—"
    text = f"{value:,.2f}"
    return f"{text} {currency}".rstrip() if currency else text
