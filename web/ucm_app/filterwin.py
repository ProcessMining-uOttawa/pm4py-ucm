"""The *Filter the log…* window's pure parts (V7, #190).

The window edits a **draft** of the log filters and changes nothing until
*Apply & re-mine*. The committed filters live in the plain session key
:data:`COMMITTED` (a dict of ``filter_spec`` entries no widget owns, so
Streamlit never drops it); the two one-click reductions keep their own keys
(``_activity_cap`` / ``_variant_cap``) and the rename its own
(``rename_map_applied``), as before. :func:`build_spec` turns the three into
the one hashable ``filter_spec`` every view is mined from.

Everything here is pure (no Streamlit), so it is tested headless.
"""
from __future__ import annotations

import hashlib

from typing import Any, Dict, Iterable, Mapping, Optional, Tuple

#: Plain session keys: the committed filters, and the window's draft.
COMMITTED = "flt_committed"
DRAFT = "_fw_draft"
OPEN = "_fw_open"
TAB = "_fw_tab"

#: The filters the window edits (the one-click caps and the rename are not
#: among them: they have their own keys and controls).
KEYS = ("pseudonymise", "collapse_repeats", "start_activities", "end_activities", "length_range",
        "require_activities", "require_mode", "forbid_activities",
        "activity_ranks", "exclude_activities", "attr_expr", "time_from",
        "time_to", "time_mode", "duration_pct", "variant_ranks")

#: The order ``_apply_log_filters`` applies the spec in, as stages. A tab's
#: population is the log after every stage before its own.
ORDER = {
    "pseudonymise": 0, "rename_map": 0,
    "collapse_repeats": 1,
    "start_activities": 2, "end_activities": 2, "length_range": 2,
    "require_activities": 2, "require_mode": 2, "forbid_activities": 2,
    "attr_expr": 3,
    "activity_cap": 4, "activity_ranks": 4, "exclude_activities": 4,
    "time_from": 5, "time_to": 5, "time_mode": 5,
    "duration_pct": 6,
    "variant_cap": 7,
    "variant_ranks": 8,
}

#: The tabs, in the order the filters apply: (id, icon, label, stage, the
#: spec keys that count towards its badge). A tab's stage is that of its
#: LAST filters, so its population (``before(spec, stage)``) is what its
#: case-level sections see; the Cleaning tab's first section, *Repeated
#: events* (#184), is stage :data:`REPEATS_STAGE` and reads the log before it.
TABS = (
    ("privacy", ":material/shield_person:", "Privacy", 0,
     ("pseudonymise",)),
    ("cleaning", ":material/cleaning_services:", "Cleaning", 2,
     ("collapse_repeats", "endpoints", "length_range", "require_activities",
      "forbid_activities")),
    ("cases", ":material/badge:", "Cases (ƒ)", 3, ("attr_expr",)),
    ("activities", ":material/extension:", "Activities", 4,
     ("activity_ranks", "exclude_activities", "activity_cap")),
    ("time", ":material/date_range:", "Time window", 5, ("time_window",)),
    ("cycle", ":material/timer:", "Cycle time", 6, ("duration_pct",)),
    ("variants", ":material/alt_route:", "Variants", 8,
     ("variant_ranks", "variant_cap")),
)
REPEATS_STAGE = 1

#: What *Repeated events* keeps of a run, as the window words it.
REPEAT_KEEP = {"first": "First event", "last": "Last event",
               "merge": "Merge into one"}
TAB_IDS = tuple(t[0] for t in TABS)

#: The time-window modes, by the identifier the spec stores (see
#: ``pm4py_ucm.util.timing.TIME_MODES``): title, one-line gloss, and whether
#: the app offered it before #190.
TIME_MODES = {
    "traces_contained": ("Inside the window", "starts and ends inside", False),
    "traces_intersecting": ("Touching the window", "any overlap", False),
    "case_started": ("First event in the window", "may end after", True),
    "case_completed": ("Last event in the window", "may start before; "
                       "not necessarily finished", True),
    "events": ("Trim to the window", "keep only the events inside", True),
}
DEFAULT_TIME_MODE = "traces_intersecting"


def _as_hashable(value):
    if isinstance(value, (list, tuple)):
        return tuple(_as_hashable(v) for v in value)
    return value


def coerce(spec: Mapping[str, Any]) -> Dict[str, Any]:
    """The window's entries of a saved spec, with the types the app uses
    (a project round-trips through JSON, which turns tuples into lists)."""
    out: Dict[str, Any] = {}
    priv = coerce_privacy(spec.get("pseudonymise"))
    if priv:
        out["pseudonymise"] = priv
    rep = coerce_repeats(spec.get("collapse_repeats"))
    if rep:
        out["collapse_repeats"] = rep
    for key in ("start_activities", "end_activities", "require_activities",
                "forbid_activities"):
        if spec.get(key):
            out[key] = tuple(sorted(str(a) for a in spec[key]))
    if out.get("require_activities"):
        mode = spec.get("require_mode") or "any"
        out["require_mode"] = mode if mode in ("any", "all") else "any"
    for key in ("activity_ranks", "duration_pct", "variant_ranks",
                "length_range"):
        if spec.get(key) is not None:
            lo, hi = spec[key]
            out[key] = (int(lo), int(hi))
    if spec.get("exclude_activities"):
        out["exclude_activities"] = tuple(
            sorted(str(a) for a in spec["exclude_activities"]))
    if spec.get("attr_expr") and str(spec["attr_expr"]).strip():
        out["attr_expr"] = str(spec["attr_expr"]).strip()
    if spec.get("time_from") or spec.get("time_to"):
        for key in ("time_from", "time_to"):
            if spec.get(key):
                out[key] = str(spec[key])
        mode = spec.get("time_mode") or DEFAULT_TIME_MODE
        out["time_mode"] = mode if mode in TIME_MODES else DEFAULT_TIME_MODE
    return out


def coerce_repeats(value) -> Optional[Tuple]:
    """``collapse_repeats`` as the app stores it: ``(activities | None,
    within_seconds | None, keep, sum_columns)`` — or ``None`` when off or
    malformed. ``sum_columns`` are the cost columns a merge sums (the
    choice in force when the filter was set, so the spec says everything
    the export needs)."""
    if not value:
        return None
    try:
        acts, within, keep = value[0], value[1], value[2]
        sums = value[3] if len(value) > 3 else ()
    except (TypeError, IndexError):
        return None
    if keep not in REPEAT_KEEP:
        return None
    acts = tuple(sorted(str(a) for a in acts)) if acts else None
    within = float(within) if within not in (None, "") else None
    if within is not None and within < 0:
        within = None
    sums = tuple(sorted(str(c) for c in sums or ())) if keep == "merge" else ()
    return (acts, within, keep, sums)


#: The Privacy tab's switches with their defaults, and what an attribute
#: column can become (``pm4py_ucm.util.privacy.ATTRIBUTE_ACTIONS``).
PRIVACY_DEFAULTS = (("attributes", ()), ("case_jitter", 0), ("cases", True),
                    ("resources", True), ("roles", False), ("seed", 0),
                    ("time_shift", False))
#: The largest per-case shift the window offers, in weeks (a year).
MAX_CASE_JITTER = 52
ATTRIBUTE_ACTIONS = ("keep", "drop", "pseudonymise", "bin", "numbers")


def coerce_privacy(value) -> Optional[Tuple]:
    """``pseudonymise`` as the app stores it: sorted ``(name, value)`` pairs
    (``attributes`` a sorted tuple of ``(column, action)``, "keep" left
    out) — or ``None`` when off, malformed, or doing nothing."""
    if not value:
        return None
    try:
        d = dict(value)
    except (TypeError, ValueError):
        return None
    out = dict(PRIVACY_DEFAULTS)
    for key in ("cases", "resources", "roles", "time_shift"):
        if key in d:
            out[key] = bool(d[key])
    try:
        attrs = dict(d.get("attributes") or ())
    except (TypeError, ValueError):
        attrs = {}
    try:
        jit = int(d.get("case_jitter") or 0)
    except (TypeError, ValueError):
        jit = 0
    out["case_jitter"] = max(0, min(jit, MAX_CASE_JITTER))
    try:
        seed = int(d.get("seed") or 0)
    except (TypeError, ValueError):
        seed = 0
    # The seed means something only with a per-case shift.
    out["seed"] = seed if out["case_jitter"] else 0
    out["attributes"] = tuple(sorted(
        (str(c), str(a)) for c, a in attrs.items()
        if a in ATTRIBUTE_ACTIONS and a != "keep"))
    if not (out["attributes"] or out["cases"] or out["resources"]
            or out["roles"] or out["time_shift"] or out["case_jitter"]):
        return None
    return tuple(sorted(out.items()))


def privacy_kwargs(value) -> Dict[str, Any]:
    """The keyword arguments of ``pm4py_ucm.pseudonymise`` for a stored
    ``pseudonymise`` value."""
    d = dict(value)
    return {"cases": bool(d.get("cases", True)),
            "resources": bool(d.get("resources", True)),
            "roles": bool(d.get("roles", False)),
            "attributes": dict(d.get("attributes") or ()),
            "time_shift": bool(d.get("time_shift", False)),
            "case_jitter": int(d.get("case_jitter") or 0),
            "seed": int(d.get("seed") or 0)}


def carry_filters(filters: Mapping[str, Any], old_map, new_map) -> Dict[str, Any]:
    """The window's filters restated when the privacy step changes: the
    values an ƒ condition compares a pseudonymised attribute with, and the
    time window's bounds when the dates move. ``old_map`` / ``new_map`` are
    the mappings (``pm4py_ucm.pseudonymise``'s second result) before and
    after, ``None`` when the step is off."""
    from pm4py_ucm.util.privacy import shift_time_text, translate_formula
    out = dict(filters)
    expr = out.get("attr_expr")
    if expr:
        if old_map is not None:
            expr = translate_formula(expr, old_map, reverse=True)
        if new_map is not None:
            expr = translate_formula(expr, new_map)
        out["attr_expr"] = expr

    def _weeks(m):
        return int(m.attrs.get("weeks", 0)) if m is not None else 0
    dw = _weeks(new_map) - _weeks(old_map)
    for key in ("time_from", "time_to"):
        if out.get(key):
            out[key] = shift_time_text(out[key], dw)
    return out


def build_spec(rename_map: Optional[Mapping[str, str]],
               activity_cap: Optional[Iterable[str]],
               variant_cap: Optional[tuple],
               filters: Optional[Mapping[str, Any]]) -> Tuple:
    """The hashable ``filter_spec`` (sorted ``(key, value)`` pairs) from the
    rename, the two one-click reductions and the window's filters."""
    spec: Dict[str, Any] = {}
    if rename_map:
        spec["rename_map"] = tuple(sorted(rename_map.items()))
    if activity_cap:
        spec["activity_cap"] = tuple(activity_cap)
    if variant_cap:
        lo, hi, base = variant_cap
        spec["variant_cap"] = (int(lo), int(hi), _as_hashable(base))
    spec.update(coerce(filters or {}))
    return tuple(sorted(spec.items()))


def before(spec: Tuple, stage: int) -> Tuple:
    """The part of ``spec`` applied before ``stage``: the population a tab
    shows (e.g. the variants a rank slider ranks)."""
    return tuple((k, v) for k, v in spec if ORDER.get(k, 99) < stage)


def badges(spec: Tuple) -> Dict[str, int]:
    """How many filters each tab has on, for its badge."""
    keys = {k for k, _ in spec}
    if keys & {"time_from", "time_to"}:
        keys.add("time_window")        # one filter, two bounds
    if keys & {"start_activities", "end_activities"}:
        keys.add("endpoints")          # complete cases: one filter
    return {tid: sum(1 for k in counted if k in keys)
            for tid, _, _, _, counted in TABS}


def n_filters(spec: Tuple) -> int:
    """Filters on in total (the rail button's count); a rename is not one."""
    return sum(badges(spec).values())


def clamp_range(value, n: int) -> Optional[Tuple[int, int]]:
    """A saved rank range clamped to ``1…n``; ``None`` when it then covers
    everything (no filter) or ``n`` is too small to filter on."""
    if value is None or n < 1:
        return None
    lo, hi = int(value[0]), int(value[1])
    lo, hi = max(1, min(lo, n)), max(1, min(hi, n))
    if lo > hi:
        lo, hi = hi, lo
    return None if (lo, hi) == (1, n) else (lo, hi)


def matches(activities: Iterable[str], query: str) -> Tuple[str, ...]:
    """The activities whose name contains ``query`` (case-insensitive)."""
    q = (query or "").strip().lower()
    if not q:
        return ()
    return tuple(a for a in activities if q in a.lower())


def why_out(rank: int, name: str, spec: Mapping[str, Any]) -> str:
    """Why the activity at ``rank`` is dropped by ``spec`` ('' if kept)."""
    ranks = spec.get("activity_ranks")
    if name in set(spec.get("exclude_activities") or ()):
        return "excluded"
    cap = spec.get("activity_cap")
    if cap and name not in set(cap):
        return "reduction"
    if ranks:
        lo, hi = ranks
        if rank < lo:
            return f"rank < {lo}"
        if rank > hi:
            return f"rank > {hi}"
    return ""


def cumulative_share(counts: Iterable[int]) -> Tuple[float, ...]:
    """Cumulative share of events (0…100) covered by ranks 1…r."""
    counts = list(counts)
    total = float(sum(counts)) or 1.0
    out, run = [], 0
    for n in counts:
        run += n
        out.append(100.0 * run / total)
    return tuple(out)


def human_duration(seconds: float) -> str:
    """A duration in the unit that reads best (s, min, h, d)."""
    s = float(seconds)
    if s < 120:
        return f"{s:.0f} s"
    if s < 7200:
        return f"{s / 60:.0f} min"
    if s < 172800:
        return f"{s / 3600:.1f} h"
    return f"{s / 86400:.1f} d"


# ---- the time-window pictures --------------------------------------------------

#: Four example cases as (x0, x1, y) against a window from x=40 to x=80:
#: ends inside, inside, starts inside, outside.
_CASES = ((14, 52, 9), (46, 74, 17), (66, 106, 25), (2, 30, 33))
_W0, _W1 = 40, 80
_KEPT, _OUT = "#e0473c", "#b8b2a7"


def _kept(mode: str, x0: float, x1: float) -> bool:
    inside0, inside1 = _W0 <= x0 <= _W1, _W0 <= x1 <= _W1
    if mode == "traces_contained":
        return inside0 and inside1
    if mode == "traces_intersecting":
        return x1 >= _W0 and x0 <= _W1
    if mode == "case_started":
        return inside0
    if mode == "case_completed":
        return inside1
    return False


def time_mode_svg(mode: str) -> str:
    """A small picture of which example cases ``mode`` keeps (red) against
    the window (the dashed box)."""
    parts = [
        '<svg viewBox="0 0 110 40" width="100%" height="40" '
        'xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="{TIME_MODES.get(mode, ("",))[0]}">',
        f'<rect x="{_W0}" y="2" width="{_W1 - _W0}" height="36" rx="2" '
        'fill="rgba(80,130,220,.14)" stroke="#7a9cd6" '
        'stroke-dasharray="3 2"/>',
    ]
    for x0, x1, y in _CASES:
        if mode == "events":
            a, b = max(x0, _W0), min(x1, _W1)
            parts.append(f'<line x1="{x0}" y1="{y}" x2="{x1}" y2="{y}" '
                         f'stroke="{_OUT}" stroke-width="2" '
                         'stroke-dasharray="1.5 2"/>')
            if a < b:
                parts.append(f'<line x1="{a}" y1="{y}" x2="{b}" y2="{y}" '
                             f'stroke="{_KEPT}" stroke-width="3"/>')
        else:
            colour = _KEPT if _kept(mode, x0, x1) else _OUT
            width = 3 if colour == _KEPT else 2
            parts.append(f'<line x1="{x0}" y1="{y}" x2="{x1}" y2="{y}" '
                         f'stroke="{colour}" stroke-width="{width}" '
                         'stroke-linecap="round"/>')
    parts.append("</svg>")
    return "".join(parts)


# ---- the Cases (ƒ) tab ------------------------------------------------------

def attribute_map(info) -> Dict[str, Tuple[str, Any]]:
    """``{name: (type, values)}`` from ``_case_attribute_info`` rows, the
    shape ``predicate_problems`` takes."""
    return {r["name"]: (r["type"], tuple(v for v, _ in r.get("values", ())))
            for r in info or ()}


def _num(x: float) -> str:
    """A threshold as written in a formula: no needless decimals."""
    return f"{x:.0f}" if float(x).is_integer() or abs(x) >= 100 \
        else f"{x:.1f}"


def _quotable(name: str) -> bool:
    return '"' not in name and "\\" not in name


def example_formulas(info, activities, median_days: Optional[float],
                     starts=(), ends=()) -> Tuple[Tuple[str, str], ...]:
    """Examples that work on **this** log: ``(what it keeps, formula)``.

    Built from its own attributes, values, activities and median duration,
    so each one selects some cases (unlike a fixed example naming an
    attribute the log does not have)."""
    out = []
    cats = [r for r in info or () if r["type"] != "integer"
            and 2 <= r["distinct"] <= 50 and r.get("values")
            and _quotable(r["name"]) and _quotable(r["values"][0][0])]
    cats.sort(key=lambda r: (r["missing_pct"], r["distinct"]))
    if cats:
        r = cats[0]
        v = r["values"][0][0]
        out.append((f'cases whose {r["name"]} is {v}',
                    f'attr("{r["name"]}") == "{v}"'))
    nums = [r for r in info or () if r["type"] == "integer"
            and r.get("median") is not None and r["distinct"] > 2
            and _quotable(r["name"])]
    if nums:
        r = nums[0]
        out.append((f'{r["name"]} above its median',
                    f'attr("{r["name"]}") > {_num(r["median"])}'))
    if median_days:
        d = round(median_days, 1) if median_days < 10 else round(median_days)
        out.append(("cases slower than the median",
                    f"duration() > {_num(d)}"))
    # Endpoints: ``starts`` / ``ends`` are ((activity, cases), …), most
    # frequent first. Only offered when cases do not all share one.
    st_ = [a for a, _ in starts or () if _quotable(a)]
    en_ = [a for a, _ in ends or () if _quotable(a)]
    if len(en_) >= 2:
        out.append((f"cases ending with {en_[0]} or {en_[1]}",
                    f'ends_with("{en_[0]}", "{en_[1]}")'))
    if len(st_) >= 2:
        out.append((f"cases starting with {st_[1]}",
                    f'starts_with("{st_[1]}")'))
    if st_ and len(en_) >= 2:
        out.append((f"cases starting with {st_[0]} that do not end with "
                    f"{en_[0]}",
                    f'starts_with("{st_[0]}") and not ends_with("{en_[0]}")'))
    acts = [a for a in activities or () if _quotable(a)]
    if len(acts) > 2:
        # The most frequent activities are often in every case; one from
        # the middle of the ranking keeps a real subset.
        mid = acts[len(acts) // 2]
        out.append((f"cases with {mid}", f'contains("{mid}")'))
    if acts:
        out.append((f"{acts[0]} more than once", f'count("{acts[0]}") >= 2'))
    if len(out) >= 2:
        out.append(("both of the first two", f"{out[0][1]} and {out[1][1]}"))
    return tuple(out)


def attribute_table(info):
    """Rows for the attribute list: name, kind, values or range, missing."""
    rows = []
    for r in info or ():
        if r["type"] == "integer":
            kind = "numeric"
            what = ("—" if r.get("min") is None else
                    f'{_num(r["min"])} … {_num(r["max"])} '
                    f'(median {_num(r["median"])})')
        else:
            kind = "yes / no" if r["type"] == "boolean" else "categorical"
            vals = r.get("values") or ()
            what = ", ".join(f"{v} ({n:,})" for v, n in vals[:12])
            if len(vals) > 12:
                what += f", … {len(vals) - 12:,} more"
        rows.append({"attribute": r["name"], "kind": kind,
                     "values / range": what, "cases missing it":
                     f'{r["missing_pct"]:.0f}%'})
    return rows


def stage(tab_id: str) -> int:
    """The stage of a tab: its population is ``before(spec, stage(tab))``,
    the log the tabs before it leave."""
    return next(t[3] for t in TABS if t[0] == tab_id)


def dashboards_key(file_hash: str, committed, csv_columns=None) -> str:
    """The identity a log's dashboards are kept under in the browser.

    Without the privacy step it is the file's hash, as it always was.
    With the step on it is another key, made of the hash, the step's
    settings and the column mapping: the protected data has **its own set
    of dashboards**. A dashboard holds values typed against the data it
    was made on (a performer, a case id); shown on the protected log, a
    filter written for the original could select nothing, or select the
    wrong people when a pseudonym happens to be someone's real name
    (*Resource 1*). The original set is untouched and comes back when the
    step goes off; another mapping or other privacy settings are another
    set again."""
    privacy = coerce_privacy((committed or {}).get("pseudonymise"))
    if not privacy:
        return str(file_hash)
    mark = hashlib.sha256(repr((privacy, tuple(csv_columns or ()))).encode(
        "utf-8")).hexdigest()[:12]
    return f"{file_hash}-p{mark}"


def definition_scope(dashboards_key: str) -> str:
    """The mark a dashboard definition saved on protected data carries.

    Opaque and versioned: a digest of the dashboards' key
    (:func:`dashboards_key`), so the file names neither the log's hash nor
    the privacy settings. The caller decides that the data is protected
    (the key differs from the file's hash) and passes the mark to the
    page; the page never reads the key's format. Two definitions carry the
    same mark when they were made on the same file under the same privacy
    settings and column mapping (#353)."""
    digest = hashlib.sha256(
        f"pm4py-ucm:dashboards:{dashboards_key}".encode("utf-8")).hexdigest()
    return f"v1:{digest[:24]}"
