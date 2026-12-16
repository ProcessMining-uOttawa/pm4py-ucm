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
        # Commas separate names, so ``Total Cost`` is one column; a
        # whitespace list of columns is still read as one.
        from ..util.names import attribute_names
        names = attribute_names(cost_columns, log_df.columns)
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


# ---------------------------------------------------------------------------
# Cost per scenario (issue #175): a scenario is a whole way through the
# process (one behavioural variant), so its cost is the whole cost of its
# cases.
# ---------------------------------------------------------------------------

def scenario_cases(ucm, clustering) -> Dict[str, List[str]]:
    """``{scenario name: case ids}`` of synthesized scenarios: each
    ScenarioDef stands for one variant of ``clustering``, in its order
    (:func:`pm4py_ucm.discover_scenarios`)."""
    variants = list(getattr(clustering, "variants", None) or ())
    out: Dict[str, List[str]] = {}
    for g in getattr(ucm, "scenario_groups", None) or ():
        for sc, v in zip(g.scenarios, variants):
            out[sc.name] = [str(c) for c in v.case_ids]
    return out


def scenario_costs(groups, log_df, cost_columns: Sequence[str], *,
                   case_id_col: str = "case:concept:name",
                   activity_col: str = "concept:name") -> Dict[str, Dict[str, Any]]:
    """The cost of each scenario's cases. ``groups`` maps a scenario's name
    to its case ids (``{"v1_…": ["c1", "c4"], …}``). Per scenario:
    ``cases`` (of the log), ``total``, ``per_case`` (``total / cases``),
    ``share`` (of the whole log's cost) and ``by_activity``, the cost per
    case of each activity (``{activity: cost / cases}``, summing to
    ``per_case``). Events without a cost count as nothing; a scenario
    whose cases the log lacks is left out."""
    import pandas as pd

    cols = resolve_cost_columns(log_df, cost_columns)
    if not cols:
        return {}
    cost = event_costs(log_df, cols).fillna(0.0)
    case = log_df[case_id_col].astype(str)
    act = log_df[activity_col].astype(str)
    total_log = float(cost.sum())
    frame = pd.DataFrame({"case": case.to_numpy(), "act": act.to_numpy(),
                          "cost": cost.to_numpy()})
    present = set(frame["case"].unique())
    out: Dict[str, Dict[str, Any]] = {}
    for name, ids in groups.items():
        ids = {str(i) for i in ids} & present
        if not ids:
            continue
        sub = frame[frame["case"].isin(ids)]
        n = len(ids)
        total = float(sub["cost"].sum())
        by_act = (sub.groupby("act")["cost"].sum() / n).to_dict()
        out[str(name)] = {"cases": n, "total": total, "per_case": total / n,
                          "share": total / total_log if total_log else 0.0,
                          "by_activity": {str(k): float(v)
                                          for k, v in by_act.items()},
                          "activities": set(sub["act"].unique())}
    return out


def compare_scenario_costs(a: Dict[str, Any], b: Dict[str, Any],
                           top: int = 5) -> Dict[str, Any]:
    """Where B's cost per case differs from A's: ``delta`` (B − A per
    case), ``relative`` (``delta / A``), and ``rows``, the activities that
    make the difference, largest first, each ``(activity, delta, where)``
    with ``where`` = ``"only A"``, ``"only B"`` or ``"both"``; the rest is
    folded into one ``("other activities", delta, "")`` row, so the rows
    sum to ``delta``."""
    acts = set(a["by_activity"]) | set(b["by_activity"])
    rows = []
    for x in acts:
        d = b["by_activity"].get(x, 0.0) - a["by_activity"].get(x, 0.0)
        in_a, in_b = x in a["activities"], x in b["activities"]
        where = ("both" if in_a and in_b else "only A" if in_a else "only B")
        rows.append((x, d, where))
    rows.sort(key=lambda r: (-abs(r[1]), r[0]))
    shown = [r for r in rows[:top] if abs(r[1]) > 1e-9]
    rest = sum(r[1] for r in rows) - sum(r[1] for r in shown)
    if abs(rest) > 1e-9:
        shown.append(("other activities", rest, ""))
    delta = b["per_case"] - a["per_case"]
    return {"delta": delta,
            "relative": delta / a["per_case"] if a["per_case"] else None,
            "rows": shown}
