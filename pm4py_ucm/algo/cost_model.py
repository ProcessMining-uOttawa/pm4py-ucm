"""A cost model — stage 1 of cost analysis (issue #175).

Stage 0 (:mod:`pm4py_ucm.algo.cost`) reads the costs a log already
carries. This module *computes* one from rates the user enters::

    cost(event) = fixed(activity) + rate(resource | role | default) × hours(event)

* **Rates** are hourly, per resource or per role; a resource's own rate
  wins over its role's (IBM Process Mining's rule), and the default rate
  covers everybody else. A rate row may carry a start date (``valid_from``):
  an event takes the latest row of its key that started on or before the
  event, so a rate can change over time.
* **Fixed costs** are per execution of an activity (IBM's *standard cost*),
  dated the same way.
* **Hours** are the event's own: end − start on an interval log, at 24/7 or
  only inside the working hours of a :class:`~pm4py_ucm.util.timing.WorkingHours`
  preset (the one place a calendar meets cost: :meth:`CostModel.hours`).
  An activity's *working time* (hours), when entered, replaces the
  measured time of its events; it is also the only way to price time on a
  log without start timestamps. Without either, an event costs its fixed
  part only — never a guess from the time between events.

Each event is priced with **its own** performer, as the log records it,
not with the one performer the model draws per activity.

:func:`apply_cost_model` writes the result into one column,
:data:`MODEL_COST_COLUMN`, which every stage-0 consumer (overlay,
dashboards, family statistics, hand-over) then reads like any cost column.

Rates travel as a CSV file (:meth:`CostModel.to_csv` /
:meth:`CostModel.from_csv`) with one row per entry::

    kind,name,rate_per_hour,fixed_cost,working_hours,valid_from
    default,,18,,,
    role,Claims Manager,20,,,
    resource,Claims Manager-000004,25,,,2023-01-01
    activity,Register Claim,,5,0.5,
"""
from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, cast

from ..util.names import name_keys
from ..util.timing import BusinessCalendar, WorkingHours, worked_seconds

#: The column :func:`apply_cost_model` writes: the model's cost per event.
MODEL_COST_COLUMN = "cost:model"

#: Where the costs come from: the log's own columns (stage 0), the model,
#: or both added together (e.g. the log's resource cost plus fixed costs
#: the log does not carry).
SOURCES = ("log", "model", "both")

#: Row kinds of the rate table, in CSV order.
KINDS = ("default", "role", "resource", "activity")

CSV_FIELDS = ("kind", "name", "rate_per_hour", "fixed_cost", "working_hours",
              "valid_from")


def _num(v) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, str):
        v = v.strip().replace(",", "") if v.strip() else None
        if v is None:
            return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"not a number: {v!r}")
    if math.isnan(f):
        return None
    if f < 0 or math.isinf(f):
        raise ValueError(f"must be zero or more: {v!r}")
    return f


def _date(v) -> Optional[str]:
    """A ``valid_from`` as ``YYYY-MM-DD`` (or ``None``)."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).strip()
    if not s:
        return None
    import pandas as pd
    t = pd.to_datetime(s, errors="coerce")
    if pd.isna(t):
        raise ValueError(f"not a date: {v!r} (use YYYY-MM-DD)")
    return t.strftime("%Y-%m-%d")


def _csv_number(v: float) -> str:
    """A number as the data file writes it: the shortest text that reads
    back as the same float (``repr``), without a trailing ``.0``. Six
    significant digits (``{:g}``) turned a fixed cost of 12345.67 into
    12345.7."""
    text = repr(float(v))
    return text[:-2] if text.endswith(".0") else text


@dataclass(frozen=True)
class CostRow:
    """One entry of the rate table (see the module docstring)."""

    kind: str
    name: str = ""
    rate_per_hour: Optional[float] = None
    fixed_cost: Optional[float] = None
    working_hours: Optional[float] = None
    valid_from: Optional[str] = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}, not {self.kind!r}")
        object.__setattr__(self, "name", str(self.name or "").strip())
        if self.kind != "default" and not self.name:
            raise ValueError(f"a {self.kind} row needs a name")
        for f in ("rate_per_hour", "fixed_cost", "working_hours"):
            object.__setattr__(self, f, _num(getattr(self, f)))
        object.__setattr__(self, "valid_from", _date(self.valid_from))
        if self.kind == "activity" and self.rate_per_hour is not None:
            raise ValueError(f"activity {self.name!r}: an activity has a "
                             f"fixed cost and a working time, not a rate")
        if self.kind != "activity" and (self.fixed_cost is not None
                                        or self.working_hours is not None):
            raise ValueError(f"{self.kind} {self.name!r}: only activities "
                             f"have a fixed cost or a working time")

    def as_list(self) -> List[Any]:
        return [self.kind, self.name, self.rate_per_hour, self.fixed_cost,
                self.working_hours, self.valid_from]


@dataclass
class CostModel:
    """Hourly rates, fixed costs per activity and how hours are counted.

    ``source`` says how the model combines with the log's own cost columns
    (:data:`SOURCES`); the library functions here ignore it, the web app
    and the exported script read it. ``role_column`` / ``resource_column``
    name the event attributes a rate is looked up by.

    ``priced_in_log`` says the log's :data:`MODEL_COST_COLUMN` already holds
    this model's prices, computed before the log was changed in a way the
    model cannot follow (a shared bundle whose privacy step shifted the
    dates: dated rates, holidays and daylight-saving changes no longer line
    up). :func:`apply_cost_model` then keeps that column instead of pricing
    again. Editing the model in the app clears it.
    """

    rows: List[CostRow] = field(default_factory=list)
    working_hours: Optional[BusinessCalendar] = None
    currency: str = ""
    source: str = "model"
    role_column: str = "org:role"
    resource_column: str = "org:resource"
    priced_in_log: bool = False

    def __post_init__(self):
        if self.source not in SOURCES:
            raise ValueError(f"source must be one of {SOURCES}")
        self.rows = [r if isinstance(r, CostRow) else CostRow(*r)
                     if isinstance(r, (list, tuple)) else CostRow(**r)
                     for r in self.rows]
        seen = set()
        for r in self.rows:
            k = (r.kind, r.name, r.valid_from)
            if k in seen:
                what = "the default rate" if r.kind == "default" \
                    else f"{r.kind} {r.name!r}"
                raise ValueError(f"{what} appears twice"
                                 + (f" from {r.valid_from}" if r.valid_from
                                    else ""))
            seen.add(k)

    # -- plain data (projects, the exported script) -------------------------
    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"source": self.source,
               "currency": self.currency,
               "role_column": self.role_column,
               "resource_column": self.resource_column,
               "working_hours": (self.working_hours.to_dict()
                                 if self.working_hours else None),
               "rows": [r.as_list() for r in self.rows]}
        if self.priced_in_log:
            out["priced_in_log"] = True
        return out

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "CostModel":
        d = dict(d or {})
        wh = d.get("working_hours")
        return cls(rows=[CostRow(*r) if isinstance(r, (list, tuple))
                         else CostRow(**r) for r in d.get("rows") or ()],
                   working_hours=BusinessCalendar.from_dict(wh) if wh else None,
                   currency=str(d.get("currency") or ""),
                   source=str(d.get("source") or "model"),
                   role_column=str(d.get("role_column") or "org:role"),
                   resource_column=str(d.get("resource_column")
                                       or "org:resource"),
                   priced_in_log=bool(d.get("priced_in_log", False)))

    # -- CSV ------------------------------------------------------------------
    def to_csv(self, path=None) -> str:
        """The rate table as CSV text (also written to ``path`` if given).
        Currency, source and working hours are settings, not rows: they
        stay with the project."""
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(CSV_FIELDS)
        order = {k: i for i, k in enumerate(KINDS)}
        for r in sorted(self.rows, key=lambda r: (order[r.kind], r.name,
                                                  r.valid_from or "")):
            w.writerow(["" if v is None else
                        (_csv_number(v) if isinstance(v, float) else v)
                        for v in r.as_list()])
        text = buf.getvalue()
        if path is not None:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
        return text

    @staticmethod
    def rows_from_csv(source) -> List[CostRow]:
        """Rows from CSV text, bytes, a path or a file object. Header names
        are matched without case; ``rate``, ``fixed`` and ``hours`` are
        accepted for the three numbers. Raises ``ValueError`` naming the
        line of the first bad row."""
        if hasattr(source, "read"):
            source = source.read()
        if hasattr(source, "__fspath__"):
            # A pathlib.Path (or any os.PathLike), as to_csv() accepts.
            with open(source, encoding="utf-8-sig") as fh:
                source = fh.read()
        if isinstance(source, bytes):
            source = source.decode("utf-8-sig")
        elif isinstance(source, str) and "\n" not in source and "," not in source:
            with open(source, encoding="utf-8-sig") as fh:
                source = fh.read()
        source = source.lstrip("﻿")
        reader = csv.DictReader(io.StringIO(source))
        alias = {"rate": "rate_per_hour", "rate_per_h": "rate_per_hour",
                 "hourly_rate": "rate_per_hour", "fixed": "fixed_cost",
                 "hours": "working_hours", "working_time": "working_hours",
                 "from": "valid_from"}
        header = {}
        for h in reader.fieldnames or ():
            key = str(h).strip().lower().replace(" ", "_")
            header[h] = alias.get(key, key)
        if "kind" not in header.values():
            raise ValueError("the CSV needs a 'kind' column (default, role, "
                             "resource or activity)")
        rows: List[CostRow] = []
        for i, raw in enumerate(reader, start=2):
            rec = {header[k]: v for k, v in raw.items() if k in header}
            if not any(str(v or "").strip() for v in rec.values()):
                continue
            try:
                rows.append(CostRow(
                    kind=str(rec.get("kind") or "").strip().lower(),
                    name=rec.get("name") or "",
                    # text: CostRow.__post_init__ parses the numbers
                    rate_per_hour=cast(Optional[float],
                                       rec.get("rate_per_hour")),
                    fixed_cost=cast(Optional[float], rec.get("fixed_cost")),
                    working_hours=cast(Optional[float],
                                       rec.get("working_hours")),
                    valid_from=rec.get("valid_from")))
            except ValueError as exc:
                raise ValueError(f"line {i}: {exc}") from None
        return rows

    @classmethod
    def from_csv(cls, source, **settings) -> "CostModel":
        """A model from a rate CSV; ``settings`` are the other fields
        (``working_hours``, ``currency``, ``source`` …)."""
        return cls(rows=cls.rows_from_csv(source), **settings)

    # -- evaluation -----------------------------------------------------------
    def _lookup(self, kind: str, attr: str, keys, when):
        """Per event: the ``attr`` of the latest ``kind`` row whose name is
        the event's key and that started on or before ``when`` (NaN when
        none)."""
        import numpy as np
        import pandas as pd

        out = np.full(len(keys), np.nan)
        rows = [r for r in self.rows if r.kind == kind
                and getattr(r, attr) is not None]
        if not rows:
            return out
        # The row names are text; the log's column may hold numbers or
        # nullable strings. Compare one spelling of each (name_key), the
        # same one suggest_rates writes, or a worker 42 never meets "42".
        keys = (name_keys(keys) if kind in ("resource", "role")
                else pd.Series(keys).astype(object)
                .where(pd.Series(keys).notna(), None).to_numpy())
        # Oldest first, undated first: a later row overwrites an earlier one.
        rows.sort(key=lambda r: r.valid_from or "")
        for r in rows:
            hit = keys == r.name if kind != "default" else np.ones(len(keys), bool)
            if r.valid_from is not None:
                hit &= when >= np.datetime64(r.valid_from, "ns")
            out[hit] = getattr(r, attr)
        return out

    def hours(self, log_df, *, activity_col="concept:name",
              timestamp_col="time:timestamp", start_col="start_timestamp",
              activities=None):
        """Hours charged per event: the activity's working time when one
        is entered, else end − start (24/7, or inside the working hours),
        else 0. The single place the calendar meets cost."""
        import numpy as np

        n = len(log_df)
        acts = activities if activities is not None else log_df[activity_col]
        when = self._when(log_df, timestamp_col, start_col)
        entered = self._lookup("activity", "working_hours",
                               np.asarray(acts, dtype=object), when)
        if start_col in log_df.columns:
            secs = worked_seconds(log_df[start_col], log_df[timestamp_col],
                                  self.working_hours, frame=log_df)
            measured = np.asarray(secs, dtype="float64") / 3600.0
        else:
            measured = np.full(n, np.nan)
        h = np.where(np.isnan(entered), measured, entered)
        return np.where(np.isnan(h), 0.0, h)

    @staticmethod
    def _when(log_df, timestamp_col, start_col):
        """The instant that picks a dated row: the event's start when it
        has one, else its completion (naive, on the log's clock)."""
        import pandas as pd

        def naive(col):
            t = pd.to_datetime(log_df[col], errors="coerce")
            if getattr(t.dt, "tz", None) is not None:
                t = t.dt.tz_convert("UTC").dt.tz_localize(None)
            return t

        t = naive(timestamp_col) if timestamp_col in log_df.columns \
            else pd.Series(pd.NaT, index=log_df.index)
        if start_col in log_df.columns:
            s = naive(start_col)
            t = s.where(s.notna() & (s <= t), t)
        return t.to_numpy(dtype="datetime64[ns]")

    def rates(self, log_df, *, timestamp_col="time:timestamp",
              start_col="start_timestamp"):
        """The hourly rate per event: its resource's, else its role's,
        else the default (0 when none applies)."""
        import numpy as np

        when = self._when(log_df, timestamp_col, start_col)
        n = len(log_df)

        def col(name):
            return (log_df[name].to_numpy(dtype=object)
                    if name and name in log_df.columns
                    else np.full(n, None, dtype=object))

        rate = self._lookup("resource", "rate_per_hour",
                            col(self.resource_column), when)
        role = self._lookup("role", "rate_per_hour", col(self.role_column), when)
        rate = np.where(np.isnan(rate), role, rate)
        default = self._lookup("default", "rate_per_hour",
                               np.full(n, "", dtype=object), when)
        rate = np.where(np.isnan(rate), default, rate)
        return np.where(np.isnan(rate), 0.0, rate)

    def event_costs(self, log_df, *, activity_col="concept:name",
                    timestamp_col="time:timestamp",
                    start_col="start_timestamp", rename_map=None):
        """``fixed + rate × hours`` per event, as a float Series aligned
        with ``log_df``. ``rename_map`` (original → shown name) lets the
        activity rows name activities as the model shows them after a
        rename."""
        import numpy as np
        import pandas as pd

        acts = log_df[activity_col] if activity_col in log_df.columns \
            else pd.Series("", index=log_df.index)
        if rename_map:
            rm = dict(rename_map)
            acts = acts.map(lambda a: rm.get(a, a))
        acts = acts.to_numpy(dtype=object)
        when = self._when(log_df, timestamp_col, start_col)
        fixed = self._lookup("activity", "fixed_cost", acts, when)
        fixed = np.where(np.isnan(fixed), 0.0, fixed)
        hours = self.hours(log_df, activity_col=activity_col,
                           timestamp_col=timestamp_col, start_col=start_col,
                           activities=acts)
        rate = self.rates(log_df, timestamp_col=timestamp_col,
                          start_col=start_col)
        return pd.Series(fixed + rate * hours, index=log_df.index,
                         dtype="float64")


def apply_cost_model(log_df, model: CostModel, *, rename_map=None,
                     column: str = MODEL_COST_COLUMN, **cols):
    """``log_df`` with the model's cost per event in ``column`` (a copy;
    an existing column of that name is replaced). Pass ``column`` to your
    ``cost_columns`` to use it: alone for ``source="model"``, after the
    log's own cost columns for ``source="both"``."""
    out = log_df.copy()
    if model.priced_in_log and column in out.columns:
        # Priced before the log was shared (see CostModel.priced_in_log).
        out[column] = pd_numeric(out[column])
        return out
    out[column] = model.event_costs(log_df, rename_map=rename_map, **cols)
    return out


def pd_numeric(series):
    """A cost column read back from a CSV as numbers."""
    import pandas as pd
    return pd.to_numeric(series, errors="coerce")


def effective_cost_columns(cost_columns: Optional[Sequence[str]],
                           model: Optional[CostModel]) -> List[str]:
    """The cost columns the consumers read once ``model`` is applied: the
    log's own (no model, or ``source="log"``), the model's column alone
    (``"model"``), or both (``"both"``)."""
    own = [c for c in (cost_columns or ()) if c != MODEL_COST_COLUMN]
    if model is None or model.source == "log":
        return own
    if model.source == "model":
        return [MODEL_COST_COLUMN]
    return own + [MODEL_COST_COLUMN]


# ---------------------------------------------------------------------------
# Helpers for building a model from a log
# ---------------------------------------------------------------------------

def rate_table(log_df, model: Optional[CostModel] = None, *,
               role_column: Optional[str] = None,
               resource_column: Optional[str] = None) -> List[Dict[str, Any]]:
    """One row per role and per resource of the log, with its event count
    and the rate the model gives it (``None`` = falls back): what the
    app's rate editor starts from. Roles first, by events; then resources,
    each with its most frequent role."""
    model = model or CostModel()
    rc = role_column or model.role_column
    sc = resource_column or model.resource_column
    undated = {(r.kind, r.name): r.rate_per_hour for r in model.rows
               if r.valid_from is None and r.kind in ("role", "resource")}
    out: List[Dict[str, Any]] = []
    import pandas as pd

    def keyed(col):  # the spelling CostModel looks up (name_key)
        return pd.Series(name_keys(log_df[col].to_numpy(dtype=object)),
                         index=log_df.index, dtype=object)

    if rc in log_df.columns:
        for name, n in keyed(rc).dropna().value_counts().items():
            out.append({"kind": "role", "name": name, "events": int(n),
                        "role": "", "rate": undated.get(("role", name))})
    if sc in log_df.columns:
        res = keyed(sc).dropna()
        counts = res.value_counts()
        roles = {}
        if rc in log_df.columns:
            pairs = pd.DataFrame({sc: keyed(sc), rc: keyed(rc)}).dropna()
            roles = pairs.groupby(sc)[rc].agg(
                lambda s: s.value_counts().index[0]).to_dict()
        for name, n in counts.items():
            out.append({"kind": "resource", "name": name, "events": int(n),
                        "role": roles.get(name, ""),
                        "rate": undated.get(("resource", name))})
    return out


def suggest_rates(log_df, cost_columns: Sequence[str], *,
                  working_hours: Optional[WorkingHours] = None,
                  role_column: str = "org:role",
                  resource_column: str = "org:resource",
                  timestamp_col: str = "time:timestamp",
                  start_col: str = "start_timestamp",
                  decimals: int = 2) -> List[CostRow]:
    """Hourly rates read back from a cost column: per resource, the median
    of cost ÷ hours over its events that took time; per role, the rate
    most of its events' resources have; a resource row only where it
    differs from its role's. Needs start timestamps; returns ``[]``
    without them or without a usable cost column."""
    import numpy as np
    import pandas as pd

    from .cost import event_costs, resolve_cost_columns

    cols = resolve_cost_columns(log_df, [c for c in cost_columns
                                         if c != MODEL_COST_COLUMN])
    if not cols or start_col not in log_df.columns \
            or resource_column not in log_df.columns:
        return []
    cost = event_costs(log_df, cols).to_numpy()
    hours = np.asarray(worked_seconds(log_df[start_col], log_df[timestamp_col],
                                      working_hours, frame=log_df),
                       dtype="float64") / 3600
    # One spelling per performer and role (name_key), the one CostModel
    # looks up: a numeric worker 42 gets the row "42" and is found again.
    res_all = name_keys(log_df[resource_column].to_numpy(dtype=object))
    has_role = role_column in log_df.columns
    role_all = (name_keys(log_df[role_column].to_numpy(dtype=object))
                if has_role else np.full(len(log_df), None, dtype=object))
    # "At least a minute" includes the minute itself; compare seconds, as
    # 60 / 3600 and 1 / 60 need not be the same float.
    ok = (~np.isnan(cost) & (hours * 3600 >= 60 - 1e-6)
          & np.array([r is not None for r in res_all], dtype=bool))
    if not ok.any():
        return []
    frame = pd.DataFrame({"res": res_all[ok], "rate": cost[ok] / hours[ok]})
    per_res = frame.groupby("res")["rate"].median().round(decimals)
    if not has_role:
        return [CostRow("resource", r, float(v)) for r, v in per_res.items()]
    # A role's rate is the one most of its events have, each event (timed
    # or not) voting its resource's rate in the role it was performed in,
    # then the lower rate on a tie. Voting per event and role, rather than
    # per resource's usual role, matters when someone works in two roles.
    weights: Dict[Tuple[str, float], int] = {}
    roles_of: Dict[str, set] = {}
    for res, role in zip(res_all, role_all):
        if res is None or res not in per_res.index:
            continue
        roles_of.setdefault(res, set()).add(role)
        if role is not None:
            key = (role, float(per_res[res]))
            weights[key] = weights.get(key, 0) + 1
    rows: List[CostRow] = []
    role_rate: Dict[str, float] = {}
    for role in sorted({ro for ro, _ in weights}):
        cands = [(w, r) for (ro, r), w in weights.items() if ro == role]
        role_rate[role] = max(cands, key=lambda c: (c[0], -c[1]))[1]
        rows.append(CostRow("role", role, role_rate[role]))
    # A resource row overrides every role, so it is needed as soon as one
    # role the resource works in (or a missing role) would misprice it.
    for res in sorted(per_res.index):
        rate = float(per_res[res])
        if any(role_rate.get(ro) != rate for ro in roles_of.get(res, {None})):
            rows.append(CostRow("resource", res, rate))
    return rows


def check_cost_model(log_df, model: CostModel, cost_columns: Sequence[str],
                     *, tolerance: float = 0.01, rename_map=None,
                     **cols) -> Optional[Dict[str, Any]]:
    """The model against the log's own cost columns: how many events agree
    (within ``tolerance`` or 1 %, whichever is larger) and the two
    totals over the events the log prices. ``None`` without a cost
    column."""
    import numpy as np

    from .cost import event_costs, resolve_cost_columns

    own = resolve_cost_columns(log_df, [c for c in cost_columns
                                        if c != MODEL_COST_COLUMN])
    if not own:
        return None
    logged = event_costs(log_df, own).to_numpy()
    mine = model.event_costs(log_df, rename_map=rename_map, **cols).to_numpy()
    present = ~np.isnan(logged)
    diff = np.abs(mine - logged)
    agree = present & (diff <= np.maximum(tolerance, 0.01 * np.abs(logged)))
    return {"events": int(present.sum()), "agree": int(agree.sum()),
            "model_total": float(np.nansum(mine[present])),
            "log_total": float(np.nansum(logged[present])),
            "columns": list(own)}
