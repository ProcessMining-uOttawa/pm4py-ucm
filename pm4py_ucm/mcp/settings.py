"""The settings as an assistant sees them (``docs/mcp_server.md`` §6).

The argument of ``update_settings`` is generated from the registry
(:mod:`pm4py_ucm.project.registry`), so that a new setting reaches the server
once it says what it is. The structured ones have a model here, under the
names a project stores, and are converted to and from what it stores.

A value is checked twice: its form when the tool is called, and its sense
against the log (:func:`problems`), so that a misspelt activity is an error
and not a filter that silently keeps everything.
"""
from __future__ import annotations

from typing import (
    Annotated, Any, Dict, List, Literal, Mapping, Optional, Sequence, Set,
    Tuple, Union)

from pydantic import (
    BaseModel, ConfigDict, Field, create_model, field_validator, model_validator)

from ..project import costing
from ..project.registry import (
    APP_START, REGISTRY, Exposed, NotExposed, Setting, as_dict, defaults)
from ..util.timing import TIME_MODES, BusinessCalendar, parse_week


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Pair = Annotated[List[int], Field(min_length=2, max_length=2)]


class Repeats(_Strict):
    """Runs of the same activity in a case become one event."""

    activities: Optional[List[str]] = Field(
        None, description="Only for these; all by default.")
    within_seconds: Optional[float] = Field(
        None, ge=0, description="Only repeats at most this far apart.")
    keep: Literal["first", "last", "merge"] = Field(
        "first", description="merge keeps the first start and the last end.")
    sum_columns: List[str] = Field(
        default_factory=list, description="With merge: columns to add up.")


class Privacy(_Strict):
    """Numbered pseudonyms instead of the values of the log. This is
    pseudonymisation, not anonymisation: a rare case can still be found."""

    cases: bool = Field(True, description="Case ids.")
    resources: bool = Field(True, description="Values of org:resource.")
    roles: bool = Field(False, description="Values of org:role.")
    attributes: Dict[str, Literal["drop", "pseudonymise", "bin", "numbers"]] = Field(
        default_factory=dict, description="Other columns: what to do with "
                                          "each one that must not be kept.")
    time_shift: bool = Field(
        False, description="Move all dates by the same number of weeks.")
    case_jitter: int = Field(0, ge=0, le=52, description=(
        "Also move each case by up to this many weeks."))
    seed: int = 0


class Filters(_Strict):
    """Everything done to the log before it is mined, in this order. What is
    left out is not done: give all the filters that must apply. Activities
    are named as renamed by rename_map."""

    pseudonymise: Optional[Privacy] = None
    rename_map: Dict[str, str] = Field(
        default_factory=dict, description="New names of activities, by their "
        "name in the log. Two with the same new name become one.")
    collapse_repeats: Optional[Repeats] = None
    start_activities: List[str] = Field(
        default_factory=list, description="Keep the cases starting so.")
    end_activities: List[str] = Field(
        default_factory=list, description="Keep the cases ending so.")
    length_range: Optional[Pair] = Field(
        None, description="Keep the cases with this many events, [least, "
                          "most].")
    require_activities: List[str] = Field(
        default_factory=list, description="Keep the cases performing them.")
    require_mode: Literal["any", "all"] = Field(
        "any", description="One of require_activities, or all.")
    forbid_activities: List[str] = Field(
        default_factory=list, description="Drop the cases performing one.")
    attr_expr: Optional[str] = Field(
        None, max_length=2000, description=(
            "Keep the cases for which this is true. For example attr("
            "\"Channel\") == \"Web\" and duration() < 30 (days), or contains("
            "\"Pay\"), or not has_value(\"Channel\"). Attribute names are those of describe_log, without "
            "case:."))
    activity_ranks: Optional[Pair] = Field(
        None, description="Keep the events of the activities ranked so by "
                          "frequency, [1, 20] for the 20 most frequent.")
    exclude_activities: List[str] = Field(
        default_factory=list, description="Remove their events; the cases "
                                          "stay.")
    time_from: Optional[str] = Field(
        None, description="YYYY-MM-DD HH:MM:SS, UTC.")
    time_to: Optional[str] = None
    time_mode: Literal[TIME_MODES] = Field(  # type: ignore[valid-type]
        "traces_intersecting", description=(
            "Which cases are in the time window: wholly inside, touching it, "
            "started in it, last seen in it; events keeps single events."))
    duration_pct: Optional[Pair] = Field(
        None, description="Keep the cases in this band of durations, in "
                          "percentiles: [90, 100] for the slowest tenth.")
    variant_ranks: Optional[Pair] = Field(
        None, description="Keep the cases of the activity sequences ranked "
                          "so by frequency.")


class CostRow(_Strict):
    kind: Literal["default", "role", "resource", "activity"]
    name: str = Field("", description="Empty for the default rate only.")
    rate_per_hour: Optional[float] = Field(None, ge=0)
    fixed_cost: Optional[float] = Field(
        None, ge=0, description="Per execution; activities only.")
    working_hours: Optional[float] = Field(
        None, ge=0, description="Hours an execution takes, instead of those "
                                "measured; activities only.")
    valid_from: Optional[str] = Field(None, description="YYYY-MM-DD.")

    @field_validator("name")
    @classmethod
    def _default_has_none(cls, name: str, info: Any) -> str:
        # Left out, not refused: it changes nothing, and could name someone.
        return "" if info.data.get("kind") == "default" else name


class Costs(_Strict):
    """The cost of an event: the fixed cost of its activity, plus the hourly
    rate of its resource, else its role, else the default, times its hours.
    Without start times, only the fixed costs and working_hours count."""

    rows: List[CostRow]
    source: Literal["model", "both", "log"] = Field(
        "model", description="both adds cost_columns; log keeps this model "
                             "without using it.")
    hours: Literal["24/7", "calendar"] = Field(
        "24/7", description="Whether hours outside business_calendar are "
                            "charged.")
    currency: str = ""
    role_column: str = "org:role"
    resource_column: str = "org:resource"


class Calendar(_Strict):
    """When the process works. Holidays are given by date."""

    week: str = Field(description=(
        "Days, then hours; groups separated by a semicolon: Mon-Fri "
        "09:00-12:00, 13:00-17:00; Sat 09:00-12:00."))
    holidays: List[str] = Field(
        default_factory=list, description="YYYY-MM-DD each.")
    timezone: Optional[str] = Field(
        None, description="Such as Europe/Paris; that of the log's times by "
                          "default.")


class Target(_Strict):
    """What a case should reach. Give one of the two, or both."""

    hours: Optional[float] = Field(None, gt=0, description=(
        "The longest a case should last, on the project's clock: with clock "
        "working, in working hours."))
    final_activities: List[str] = Field(default_factory=list, description=(
        "A case is finished when it ends with one of these. The others are "
        "then counted apart. Every case is finished by default."))
    starts_when_recorded: bool = Field(False, description=(
        "A case begins when its first event is recorded, even if that event "
        "has no start time. Set it only if the user says that this is how the "
        "target is meant: otherwise such a case may have begun earlier, and "
        "is not said to be on time."))

    @model_validator(mode="after")
    def _something(self) -> "Target":
        if self.hours is None and not self.final_activities:
            raise ValueError("give hours, final_activities or both")
        return self


class StepNeeds(_Strict):
    activity: str
    waits_for: List[str] = Field(description=(
        "The activities that must have ended before it can start. Empty when "
        "it waits for nothing in the process."))
    not_before_hours: Optional[float] = Field(None, ge=0, description=(
        "Nor can it start before this long after the case began, on the "
        "project's clock."))


class Needs(_Strict):
    """What steps wait for. All the steps that come after a change count; one
    left out makes the estimate a range for the cases that perform it."""

    confirmed_by: str = Field("", max_length=200, description=(
        "The role of who confirmed it, as told by the user (such as process "
        "owner). Leave it empty for what you only propose: nothing is "
        "estimated from it."))
    steps: List[StepNeeds] = Field(min_length=1)


class Rule(_Strict):
    """What was decided about one route of the process."""

    name: str = Field(min_length=1, max_length=120)
    status: Literal["required", "permitted", "forbidden"] = Field(
        description=("required: the process must allow it, such as a lawful "
                     "exception. forbidden: it must never happen. permitted: "
                     "looked at, not judged."))
    activities: List[str] = Field(min_length=1, max_length=50, description=(
        "In their order, by their names in the present model."))
    others: bool = Field(True, description=(
        "Whether other activities may come before, between and after them. "
        "false: these activities are the whole route of a case."))
    without_before: List[str] = Field(default_factory=list, description=(
        "With others: activities not performed before the last of activities. "
        "Pay with [Approve], forbidden, says that nothing is paid before an "
        "approval."))
    reason: str = Field("", max_length=400)
    decided_by: str = Field("", max_length=200, description=(
        "The role of who decided, as told by the user. Leave it empty for "
        "what you only propose."))
    date: str = Field("", max_length=40)

    @model_validator(mode="after")
    def _whole(self) -> "Rule":
        if self.without_before and not self.others:
            raise ValueError("without_before needs others")
        return self


class Rules(_Strict):
    rules: List[Rule] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def _names(self) -> "Rules":
        if len({r.name for r in self.rules}) < len(self.rules):
            raise ValueError("each rule needs a name of its own")
        return self


class Measurement(_Strict):
    column: str
    unit: str = Field(min_length=1, max_length=30, description=(
        "As the user gives it. Not for money: that is cost_columns."))
    counts_once_per: Literal["case", "event"] = Field(description=(
        "case: the median of each case counts, so that one measured a "
        "thousand times does not decide. event: every value counts."))


class Measurements(_Strict):
    columns: List[Measurement] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def _once(self) -> "Measurements":
        if len({m.column for m in self.columns}) < len(self.columns):
            raise ValueError("a column is there twice")
        return self


class Decomposition(_Strict):
    max_leaves_per_map: Union[int, Literal["auto"]] = "auto"
    min_leaves_to_decompose: Union[int, Literal["auto"]] = "auto"
    balance_ratio: float = Field(0.2, ge=0, le=1)
    on_root_sequence: bool = True
    on_alternative: bool = True
    on_parallel: bool = True
    on_loop: bool = True


#: The model of each structured setting.
STRUCTURED: Dict[str, Any] = {
    "filter_spec": Filters, "cost_model": Costs, "business_calendar": Calendar,
    "decomposition": Union[Literal["auto", "off"], Decomposition],
    "target": Target, "dependencies": Needs, "route_rules": Rules,
    "measurements": Measurements,
}

#: Entries of ``filter_spec`` the web app makes with one click, which name the
#: cases or activities they keep. They stay when other filters change.
CARRIED = ("activity_cap", "variant_cap")


def exposed() -> List[Setting]:
    return [s for s in REGISTRY if isinstance(s.mcp, Exposed)]


def _annotation(s: Setting) -> Any:
    kind = STRUCTURED.get(s.id, s.type)
    limits: Dict[str, Any] = {k: v for k, v in (("ge", s.ge), ("le", s.le)) if v is not None}
    return Optional[Annotated[kind, Field(**limits)] if limits else kind]


def _about(s: Setting) -> str:
    start = APP_START.get(s.id, s.default)
    if s.id == "decomposition":
        shown = "auto"
    elif s.id in STRUCTURED or start is None:
        return s.about
    else:
        shown = str(start).lower() if isinstance(start, bool) else repr(start)
    return f"{s.about} Starts as {shown}."


Changes = create_model(
    "Changes", __config__=ConfigDict(extra="forbid"),
    __doc__="Settings to change; those left out stay as they are.",
    **{s.id: (_annotation(s), Field(default=None, description=_about(s)))
       for s in exposed()})  # type: ignore[call-overload]


def start_config() -> Dict[str, Any]:
    """The settings of a new project: what the web app starts with."""
    import copy
    return copy.deepcopy({**defaults(), **APP_START})


# -- between what is asked and what is stored -------------------------------

def _store_filters(f: Filters, before: Any) -> List[List[Any]]:
    d = f.model_dump()
    out: Dict[str, Any] = {k: v for k, v in as_dict(before).items()
                           if k in CARRIED}
    for key, value in d.items():
        if value in (None, [], {}, "") or key in ("require_mode",
                                                  "time_mode"):
            continue
        if key == "pseudonymise":
            value = [[k, sorted(map(list, v.items())) if k == "attributes"
                      else v] for k, v in sorted(value.items())]
        elif key == "collapse_repeats":
            value = [sorted(value["activities"]) if value["activities"]
                     else None, value["within_seconds"], value["keep"],
                     sorted(value["sum_columns"])
                     if value["keep"] == "merge" else []]
        elif key == "rename_map":
            value = sorted(map(list, value.items()))
        elif key.endswith("_activities"):
            value = sorted(value)
        elif key == "attr_expr":
            value = value.strip()
        out[key] = value
    if "require_activities" in out:
        out["require_mode"] = d["require_mode"]
    if "time_from" in out or "time_to" in out:
        out["time_mode"] = d["time_mode"]
    return [[k, out[k]] for k in sorted(out)]


def _show_filters(stored: Any) -> Dict[str, Any]:
    out = as_dict(stored)
    if out.get("pseudonymise"):
        p = as_dict(out["pseudonymise"])
        p["attributes"] = as_dict(p.get("attributes"))
        out["pseudonymise"] = p
    if out.get("rename_map"):
        out["rename_map"] = as_dict(out["rename_map"])
    if out.get("collapse_repeats"):
        r = list(out["collapse_repeats"])
        out["collapse_repeats"] = {
            "activities": list(r[0]) if r[0] else None,
            "within_seconds": r[1], "keep": r[2],
            "sum_columns": list(r[3]) if len(r) > 3 else []}
    return out


def _store_calendar(c: Calendar) -> Dict[str, Any]:
    return BusinessCalendar(
        parse_week(c.week), [(d, d, "") for d in c.holidays],
        c.timezone).to_dict()


def _show_calendar(stored: Mapping[str, Any]) -> Dict[str, Any]:
    from ..util.timing import format_week
    cal = BusinessCalendar.from_dict(stored)
    out: Dict[str, Any] = {
        "week": format_week(cal.week), "timezone": cal.timezone,
        "holidays": [f"{h[0]} to {h[1]}" if h[0] != h[1] else h[0]
                     for h in cal.holidays]}
    if cal.assign:
        out["calendars_of_performers"] = len(cal.assign)
    return out


def _store_costs(c: Costs) -> Dict[str, Any]:
    from ..algo.cost_model import CostModel
    d = c.model_dump()
    hours = d.pop("hours")
    return {**CostModel.from_dict(d).to_dict(), "hours": hours}


def _show_costs(stored: Mapping[str, Any]) -> Dict[str, Any]:
    names = list(CostRow.model_fields)
    rows = [dict(zip(names, r)) if isinstance(r, (list, tuple)) else dict(r)
            for r in stored.get("rows") or ()]
    return {"source": stored.get("source", "model"),
            "hours": costing.hours_of(stored),
            "currency": stored.get("currency", ""),
            **{k: stored[k] for k in ("role_column", "resource_column")
               if stored.get(k)},
            "rows": [{k: v for k, v in r.items() if v not in (None, "")}
                     for r in rows]}


def _store_needs(n: Needs) -> Dict[str, Any]:
    from ..algo.estimate import Dependencies
    return Dependencies.from_dict({
        "confirmed_by": n.confirmed_by,
        "rows": [[s.activity, s.waits_for, s.not_before_hours]
                 for s in n.steps]}).to_dict()


def _show_needs(stored: Mapping[str, Any]) -> Dict[str, Any]:
    return {"confirmed_by": stored.get("confirmed_by") or "", "steps": [
        {"activity": a, "waits_for": list(needed),
         **({} if hours is None else {"not_before_hours": hours})}
        for a, needed, hours in stored.get("rows") or ()]}


def _store(setting_id: str, value: Any, before: Any) -> Any:
    if isinstance(value, Filters):
        return _store_filters(value, before)
    if isinstance(value, Calendar):
        return _store_calendar(value)
    if isinstance(value, Costs):
        return _store_costs(value)
    if isinstance(value, Needs):
        return _store_needs(value)
    if isinstance(value, (Target, Rules, Measurements)):
        return value.model_dump()
    if setting_id == "decomposition":
        if value == "auto":
            return APP_START["decomposition"]
        if value == "off":
            return "off"
        return sorted([k, v] for k, v in value.model_dump().items())
    return value


def shown(config: Mapping[str, Any], *, protected: bool) -> Dict[str, Any]:
    """The settings an assistant can change, readable. On a ``protected``
    server the rates and shifts of roles and performers are counted, not
    named: they are typed against the original log."""
    hidden: Dict[str, int] = {}
    if protected:
        from ..project.privacy import without_people
        rows = _show_costs(config["cost_model"])["rows"] \
            if config["cost_model"] else []
        for kind, word in (("resource", "rates_of_individual_performers"),
                           ("role", "rates_of_roles")):
            hidden[word] = sum(r["kind"] == kind for r in rows)
        shifts = len((config["business_calendar"] or {}).get("assign") or ())
        config = {**config, **without_people(config)[0]}
    out: Dict[str, Any] = {}
    for s in exposed():
        v = config[s.id]
        if s.id == "filter_spec":
            v = _show_filters(v)
        elif s.id == "business_calendar" and v:
            v = _show_calendar(v)
            if protected and shifts:
                v["calendars_of_performers"] = shifts
        elif s.id == "dependencies" and v:
            v = _show_needs(v)
        elif s.id == "cost_model" and v:
            v = _show_costs(v)
            v.update({word: n for word, n in hidden.items() if n})
        elif s.id == "decomposition":
            v = ("off" if v in (None, "off", "", [], {}) else
                 "auto" if as_dict(v) == as_dict(APP_START["decomposition"])
                 else as_dict(v))
        out[s.id] = v
    return out


def kept(config: Mapping[str, Any]) -> List[Tuple[str, str]]:
    """The settings of a project the server keeps but does not use, and
    why: those that are not what a new project has."""
    start = start_config()
    known = {s.id: s for s in REGISTRY}
    out = []
    for key, value in config.items():
        if key not in known:
            out.append((key, "a setting of a newer version"))
        # The overlay is used: the pictures of the model show it.
        elif (isinstance(known[key].mcp, NotExposed)
              and known[key].category != "overlay"
              and value not in (start[key], None, [], {})):
            out.append((key, known[key].mcp.reason))
    return out


def changed(config: Mapping[str, Any], changes: Any,
            reset: Sequence[str] = ()) -> Dict[str, Any]:
    """``config`` with ``changes`` (a :data:`Changes`) made. ``ValueError``
    says what is wrong with them."""
    start = start_config()
    ids = {s.id for s in exposed()}
    unknown = [r for r in reset if r not in ids]
    if unknown:
        raise ValueError(f"reset: no setting {unknown[0]!r}. They are "
                         f"{', '.join(sorted(ids))}.")
    given = changes.model_fields_set if changes is not None else set()
    both = given & set(reset)
    if both:
        raise ValueError(f"{sorted(both)[0]} is both changed and reset.")
    out = {**config, **{r: start[r] for r in reset}}
    for key in given:
        value = getattr(changes, key)
        if value is None and start[key] is not None:
            raise ValueError(f"{key} cannot be null. To return it to its "
                             f"first value, name it in reset.")
        try:
            out[key] = _store(key, value, config[key])
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from None
    return out


def protect(config: Mapping[str, Any], log: Any) -> Dict[str, Any]:
    """``config`` with the privacy step on for everything it can cover: ids,
    performers, roles, and each other column. What the project asks beyond
    that (a shift of the dates) is kept. Who confirmed or decided something
    is not: only that someone did."""
    import pandas as pd

    from ..algo.cost_model import MODEL_COST_COLUMN
    from ..project.privacy import unsigned

    from ..util.names import attribute_names
    from ..util.privacy import core_columns
    spec = as_dict(config["filter_spec"])
    asked = as_dict(spec.get("pseudonymise"))
    # A column that names performers or roles is masked, even if it is called
    # a cost, and with one pseudonym each, even if it holds numbers: ranges
    # would mix people up, and no rate or shift would find them.
    who = {*attribute_names(config["resource_attribute"] or "")}
    model = config["cost_model"] or {}
    for named in (model, model.get("working_hours") or {},
                  config["business_calendar"] or {}):
        who |= {named.get("role_column"), named.get("resource_column")}
    # The model's own prices are always amounts, whether it is used or not: so
    # an action on them is the project's or the user's, never one set here.
    costs = (set(config["cost_columns"] or ()) | {MODEL_COST_COLUMN}) - who
    actions: Dict[str, str] = {}
    for c in log.columns:
        if c in core_columns(log) or pd.api.types.is_bool_dtype(log[c]):
            continue
        if c in costs and pd.api.types.is_numeric_dtype(log[c]):
            continue
        if c in costs and not pd.api.types.is_datetime64_any_dtype(log[c]):
            # A cost can be written as text, and hold a word here and there.
            actions[c] = "numbers"
            continue
        actions[c] = ("drop" if pd.api.types.is_datetime64_any_dtype(log[c])
                      else "bin" if pd.api.types.is_numeric_dtype(log[c])
                      and c not in who
                      else "pseudonymise")
    for c, how in as_dict(asked.get("attributes")).items():
        if how == "drop" or (c == MODEL_COST_COLUMN and how != "numbers"):
            actions[c] = how
    asked.update(cases=True, resources=True, roles=True,
                 attributes=[list(p) for p in sorted(actions.items())])
    for key, start in (("time_shift", False), ("case_jitter", 0),
                       ("seed", 0)):
        asked.setdefault(key, start)
    spec["pseudonymise"] = [[k, asked[k]] for k in sorted(asked)]
    out = {**config, "filter_spec": [[k, spec[k]] for k in sorted(spec)]}
    unsigned(out)
    return out


def measured_column(name: str, columns: Any) -> Optional[str]:
    """The one column that ``name`` stands for: that very column, or the
    attribute of the case when no column has the name as it is. ``reading`` and
    ``case:reading`` can both be there, and are two things."""
    return next((c for c in (name, f"case:{name}") if c in columns), None)


def problems(config: Mapping[str, Any], log: Any) -> List[str]:
    """What in ``config`` this log cannot take."""
    from ..project.filters import apply_rename
    from ..util.names import attribute_names

    out: List[str] = []
    columns = set(map(str, log.columns))
    spec = as_dict(config["filter_spec"])
    here = set(log["concept:name"].astype(str).unique())
    rename = as_dict(spec.get("rename_map"))
    renamed = {rename.get(a, a) for a in here}

    def absent(names: Any, among: "set[str]", where: str) -> None:
        for name in names or ():
            if str(name) not in among:
                some = ", ".join(sorted(among)[:12])
                out.append(f"{where}: there is no activity {name!r}. There "
                           f"are {len(among)}, among them: {some}.")
    absent(rename, here, "rename_map")
    for key in ("start_activities", "end_activities", "require_activities",
                "forbid_activities", "exclude_activities"):
        absent(spec.get(key), renamed, key)
    repeats = spec.get("collapse_repeats")
    if repeats:
        absent(repeats[0], renamed, "collapse_repeats")
    absent((config["target"] or {}).get("final_activities"), renamed,
           "target")
    for activity, needed, _hours in (config["dependencies"] or {}).get(
            "rows") or ():
        absent([activity, *needed], renamed, "dependencies")
    for key in ("length_range", "activity_ranks", "variant_ranks",
                "duration_pct"):
        if spec.get(key):
            lo, hi = spec[key]
            if not (0 if key == "duration_pct" else 1) <= lo <= hi:
                out.append(f"{key}: [{lo}, {hi}] is not a range.")
    if spec.get("attr_expr"):
        from ..algo.dashboards import predicate_case_ids
        try:
            predicate_case_ids(apply_rename(log, rename), spec["attr_expr"])
        except ValueError as exc:
            out.append(f"attr_expr: {exc}")
    import pandas as pd
    for key in ("time_from", "time_to"):
        if spec.get(key) and pd.isna(
                pd.to_datetime(spec[key], errors="coerce")):
            out.append(f"{key}: {spec[key]!r} is not a date.")
    for name in config["cost_columns"] or ():
        if name not in columns:
            out.append(f"cost_columns: the log has no column {name!r}.")
        elif not pd.to_numeric(log[name], errors="coerce").notna().any():
            out.append(f"cost_columns: {name!r} holds no amount.")
    names = attribute_names(config["resource_attribute"] or "")
    from ..algo.cost import detect_cost_columns
    from ..util.approved_names import STANDARD
    seen: Set[str] = set()
    for m in (config.get("measurements") or {}).get("columns") or ():
        name = measured_column(m["column"], columns)
        if name in seen:
            out.append(f"measurements: {m['column']!r} is there twice.")
        seen.add(name or "")
        if name is None:
            out.append(f"measurements: the log has no column "
                       f"{m['column']!r}.")
        elif name in STANDARD or name in names:
            out.append(f"measurements: {m['column']!r} is not a measurement: "
                       f"it says who, what or when.")
        elif name in (config["cost_columns"] or detect_cost_columns(log)):
            out.append(f"measurements: {m['column']!r} is a cost, and a cost "
                       f"is not a measurement. See cost_columns.")
        elif not pd.to_numeric(log[name], errors="coerce").notna().any():
            out.append(f"measurements: {m['column']!r} holds no number.")
    if names and not columns & set(names) and (
            config["resource_attribute"] != "org:role"):
        out.append(f"resource_attribute: the log has no column {names[0]!r}.")
    if config["clock"] == "working" and not config["business_calendar"]:
        out.append("clock: working needs a business_calendar.")
    model = config["cost_model"]
    if (model and costing.hours_of(model) == "calendar"
            and not (config["business_calendar"]
                     or model.get("working_hours"))):
        out.append("cost_model: hours 'calendar' needs a business_calendar.")
    if config["split_attribute"]:
        from ..algo.discovery.families.partition import detect_case_attributes
        specs, _raw = detect_case_attributes(log, single_values=True)
        have = {s.source_name for s in specs.values()}
        if not {config["split_attribute"],
                f"case:{config['split_attribute']}"} & have:
            out.append(f"split_attribute: {config['split_attribute']!r} is "
                       f"not an attribute of the cases. There are: "
                       f"{', '.join(sorted(have)) or 'none'}.")
    return out


def _known_words() -> "set[str]":
    """The names of the fields of the structured settings."""
    words: "set[str]" = set()
    todo: "List[type[BaseModel]]" = [Filters, Calendar, Costs, CostRow, Needs, Target,
                          Rules, Decomposition, Privacy, Repeats, Measurements]
    while todo:
        for name, f in todo.pop().model_fields.items():
            words.add(name)
            for part in (f.annotation, *getattr(f.annotation, "__args__", ())):
                if (isinstance(part, type) and issubclass(part, BaseModel)
                        and not set(part.model_fields) <= words):
                    todo.append(part)
    return words


def _row_at_fault(read: Any, value: Any) -> str:
    """Which row of a table cannot be read: ``rows.3``, or nothing."""
    for key in ("rows", "assign"):
        rows = value.get(key) if isinstance(value, Mapping) else None
        if not isinstance(rows, (list, tuple)):
            continue
        for n in range(len(rows) + 1):
            try:
                read({**value, key: rows[:n]})
            except (TypeError, ValueError, KeyError, AttributeError,
                    IndexError):
                return f"{key}.{n}" if n else ""
    return ""


def checked_stored(config: Mapping[str, Any], *,
                   quote: bool = True) -> List[str]:
    """What is wrong with the *form* of the settings of a project file.
    Without ``quote``, where it is and nothing of what is there: it can name
    someone."""
    from pydantic import TypeAdapter, ValidationError

    from ..algo.authorisation import Permissions
    from ..algo.cost_model import CostModel
    from ..algo.estimate import Dependencies
    tables = {"permissions": Permissions.from_dict,
              "cost_model": CostModel.from_dict,
              "business_calendar": BusinessCalendar.from_dict,
              "dependencies": Dependencies.from_dict}
    out = []
    # Permissions are carried and not shown, and are read all the same.
    for s in [*exposed(), *(s for s in REGISTRY if s.id == "permissions")]:
        value = config.get(s.id, s.default)
        if value is None and s.default is None:
            continue
        try:
            if s.id == "filter_spec":
                seen = _show_filters(value)
                Filters.model_validate(
                    {k: v for k, v in seen.items() if k not in CARRIED})
            elif s.id == "business_calendar":
                BusinessCalendar.from_dict(value)
            elif s.id == "target":
                Target.model_validate(value)
            elif s.id == "measurements":
                Measurements.model_validate(value)
            elif s.id == "route_rules":
                Rules.model_validate(value)
            elif s.id == "dependencies":
                Dependencies.from_dict(value)
                Needs.model_validate(_show_needs(value))
            elif s.id in ("cost_model", "permissions"):
                tables[s.id](value)
            elif s.id == "decomposition":
                if value not in ("", "off", [], {}):
                    Decomposition.model_validate(as_dict(value))
            else:
                TypeAdapter(_annotation(s)).validate_python(value)
        except ValidationError as exc:
            first = exc.errors()[0]
            loc = [w if quote or isinstance(w, int) or w in _known_words()
                   else "(a name)" for w in first["loc"]]
            where = ".".join(map(str, loc))
            out.append(f"{s.id}{': ' + where if where else ''}: "
                       + (first["msg"] if quote else "not valid"))
        except (TypeError, ValueError, KeyError, AttributeError,
                IndexError) as exc:
            if quote:
                out.append(f"{s.id}: {exc}")
                continue
            row = _row_at_fault(tables[s.id], value) if s.id in tables else ""
            out.append(f"{s.id}{': ' + row if row else ''}: not valid")
    return out
