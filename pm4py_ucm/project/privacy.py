"""A bundle that ships a **pseudonymised** log (#186).

When the Privacy step is on, the bundle must not carry the original log
plus the settings to pseudonymise it — anyone opening it would have the
originals. It carries the log *after* the privacy step (and before every
other filter, so the other filters still work on reopening), written as a
plain CSV with pm4py's standard column names, and a project whose filter
spec no longer contains the privacy step (it has been applied). The mapping
never goes in.

Pure (no Streamlit): tested headless.
"""
from __future__ import annotations

import copy
import hashlib
import re
from pathlib import PurePath
from typing import Any, Dict, List, Optional

from .bundle import write_bundle
from .io import dumps
from .schema import LogRef, ProjectDoc

__all__ = ["NamesLost", "pseudonymised_bundle", "pseudonymised_log_name",
           "prices_hidden", "strip_privacy", "privacy_of", "unsigned",
           "without_people"]

_STD = ("case:concept:name", "concept:name", "time:timestamp")


def pseudonymised_log_name(log_name: str) -> str:
    """``claims.xes.gz`` → ``claims-pseudonymised.csv``."""
    stem = PurePath(log_name or "log").name
    for ext in (".gz", ".zip", ".xes", ".csv", ".tsv", ".xlsx", ".xlsm",
                ".xls", ".parquet"):
        if stem.lower().endswith(ext):
            stem = stem[: -len(ext)]
    return f"{stem or 'log'}-pseudonymised.csv"


def strip_privacy(spec) -> List:
    """A saved ``filter_spec`` (pairs) without the privacy step, including
    inside a one-click variant reduction's base spec."""
    out = []
    for key, value in (spec or ()):
        if key == "pseudonymise":
            continue
        if key == "variant_cap" and value:
            lo, hi, base = value
            value = [lo, hi, [list(p) for p in (base or ())
                              if p[0] != "pseudonymise"]]
        out.append([key, value])
    return out


def _without_renames(spec) -> List:
    """A saved ``filter_spec`` without the list of renamed activities, which
    gives each old name beside the new one. The shared log has the new names
    already (:func:`bundle_log`), and the filters name those (#382)."""
    out = []
    for key, value in (spec or ()):
        if key == "rename_map":
            continue
        if key == "variant_cap" and value:
            lo, hi, base = value
            value = [lo, hi, [list(p) for p in (base or ())
                              if p[0] != "rename_map"]]
        out.append([key, value])
    return out


def _translate_family_values(values, mapping) -> Any:
    """``family_include_values`` (``[[attribute, value], …]``) in
    pseudonyms."""
    if not values or mapping is None or len(mapping) == 0:
        return values
    table: Dict[str, Dict[str, str]] = {}
    for col, o, p in mapping[["column", "original", "pseudonym"]].itertuples(
            index=False):
        table.setdefault(col, {})[o] = p
        if col.startswith("case:"):
            table.setdefault(col[5:], {})[o] = p
    out = []
    for pair in values:
        try:
            attr, val = pair[0], pair[1]
        except (TypeError, IndexError, KeyError):
            out.append(pair)
            continue
        t = table.get(str(attr), {})
        # The app saves a LIST of labels per attribute; translate each one
        # (a single label, from older files, too). Looking the whole list
        # up as one string found nothing and shipped the original labels.
        if isinstance(val, (list, tuple)):
            out.append([attr, [t.get(str(v), v) for v in val]])
        else:
            out.append([attr, t.get(str(val), val)])
    return out


def _translate_cost_model(model, mapping) -> Any:
    """A cost model (#175 stage 1) whose role and resource rows name
    pseudonyms: rates are typed against the real names, and the shared
    log no longer has them. Names without a pseudonym (roles kept as
    they are) stay."""
    if not model or mapping is None or len(mapping) == 0:
        return model
    from pm4py_ucm.util.privacy import pseudonym_lookup
    from pm4py_ucm.util.names import name_key
    table = pseudonym_lookup(mapping)
    cols = {"role": model.get("role_column") or "org:role",
            "resource": model.get("resource_column") or "org:resource"}
    out = dict(model)
    rows = []
    for r in model.get("rows") or ():
        r = list(r)
        if r[0] in cols:
            aliases = table.get(cols[r[0]], {})
            for alias in aliases.get(name_key(r[1]) or "", [r[1]]):
                rows.append([r[0], alias, *r[2:]])
        else:
            rows.append(r)
    out["rows"] = rows
    if out.get("working_hours"):
        # The model's own copy of the calendar names people too.
        from pm4py_ucm.util.privacy import translate_calendar
        out["working_hours"] = translate_calendar(out["working_hours"],
                                                  mapping)
    return out


def _dates_moved(mapping) -> bool:
    """Whether the privacy step shifted the dates (the whole log, or each
    case on its own)."""
    attrs = dict(getattr(mapping, "attrs", None) or {})
    return bool(attrs.get("weeks")) or bool(attrs.get("case_jitter"))


def _prices(cfg, log):
    """What the cost model of ``cfg`` says each event of ``log`` costs."""
    from pm4py_ucm.algo.cost_model import (MODEL_COST_COLUMN, CostModel,
                                           apply_cost_model)
    from .costing import priced
    model = priced(cfg["cost_model"], cfg.get("business_calendar"))
    rename = dict(cfg.get("filter_spec") or ()).get("rename_map")
    return apply_cost_model(log, CostModel.from_dict(model),
                            rename_map=rename)[MODEL_COST_COLUMN].to_numpy()


def _freeze_prices(cfg, log_df, prices):
    """``log_df`` with ``prices`` (of the log before the privacy step, row
    for row) in the model's column, and the model marked
    ``priced_in_log``. Pricing precedes privacy (docs/metrics.md §11.4):
    pricing the shared log again could read other dates, or miss the rates
    of people it no longer tells apart, so the shared project keeps the
    prices instead."""
    import json

    from pm4py_ucm.algo.cost_model import MODEL_COST_COLUMN
    out = log_df.copy()
    out[MODEL_COST_COLUMN] = prices
    frozen = dict(cfg["cost_model"])
    frozen["priced_in_log"] = True
    json.dumps(frozen)  # stays plain data
    return out, frozen


def prices_hidden(config) -> bool:
    """Whether the privacy step drops or changes the column of the prices
    that the cost model gives to events. That is the user's choice, and goes
    before costs that stay the same: a shared project then has neither the
    prices, nor the model that would give them again, or others."""
    from ..algo.cost_model import MODEL_COST_COLUMN
    from ..util.privacy import column_action
    from .costing import active
    cfg = dict(config or {})
    return active(cfg.get("cost_model")) and column_action(
        MODEL_COST_COLUMN, privacy_of(cfg.get("filter_spec"))) not in (
            "keep", "numbers")


def _people_columns(cfg) -> List[str]:
    """The columns that rates or shifts name people from."""
    model = cfg.get("cost_model") or {}
    tables = (model, model.get("working_hours") or {},
              cfg.get("business_calendar") or {})
    return sorted({str(t.get(f"{k}_column") or f"org:{k}") for t in tables
                   for k in ("role", "resource")})


class NamesLost(ValueError):
    """The shared CSV would give a rate or a shift to the wrong person."""

    def __init__(self, column: str):
        super().__init__(
            f"A CSV file does not keep apart, or loses, some names of the "
            f"column {column!r} (007 and 7 are the same number, and NA is an "
            f"empty cell), so a rate or a shift could go to the wrong person. "
            f"Choose \"pseudonymise\" for this column in the privacy step.")


def _as_read(log_df, column):
    """``column`` as whoever opens the CSV gets it: a text ``007`` is the
    number 7 there, unless the column is one that the reader keeps as text.
    The reader itself says so, on a small table with each value once."""
    import pandas as pd

    from .tables import read_event_log
    values = log_df[column]
    key = values.astype(str).where(values.notna(), "\0")
    once = values[~key.duplicated()]
    n = len(once)
    table = pd.DataFrame({
        "case:concept:name": [f"c{i}" for i in range(n)],
        "concept:name": ["a"] * n,
        "time:timestamp": ["2026-01-05T09:00:00+00:00"] * n,
        "pm4py_ucm:row": range(n)})
    table[column] = once.to_numpy()
    back = read_event_log(table.to_csv(index=False).encode("utf-8"), "csv", [
        *_STD, *(column if column == c else ""
                 for c in ("org:role", "org:resource"))])
    # A row whose case or activity is missing is not in the log.
    back = back.set_index("pm4py_ucm:row")[column].reindex(range(n))
    return key.map(dict(zip(key[once.index], back.to_numpy()))
                   ).astype(back.dtype)


def _read_back(log_df, columns):
    """``log_df`` with ``columns`` as whoever opens the CSV gets them."""
    return log_df.assign(**{c: _as_read(log_df, c) for c in columns
                            if c in log_df.columns})


def _name_as_read(cfg, log_df) -> None:
    """Give the people of rates and shifts the names they have once the CSV
    is read back. A row for somebody the log does not have is left out if it
    would then match someone else. :class:`NamesLost` if a name no longer
    tells who gets a rate or a shift."""
    import pandas as pd

    from ..util.names import name_key, name_keys
    read: Dict[str, set] = {}

    def pairs(column):
        if column not in read:
            there = (column in log_df.columns and not
                     pd.api.types.is_datetime64_any_dtype(log_df[column]))
            read[column] = set(zip(
                name_keys(log_df[column]),
                name_keys(_as_read(log_df, column)))) if there else set()
        return read[column]

    def fitted(table, key):
        out = dict(table)
        rows = list(out.get(key) or ())
        for kind in ("role", "resource"):
            mine = {name_key(r[1]) for r in rows if r[0] == kind}
            if not mine:
                continue
            column = str(out.get(f"{kind}_column") or f"org:{kind}")
            told: Dict[Any, set] = {}
            for name, then in pairs(column):
                told.setdefault(then, set()).add(
                    name if name in mine else None)
            if (any(len(names) > 1 for names in told.values())
                    or told.get(None, {None}) != {None}):
                raise NamesLost(column)
            new = {name: then for name, then in pairs(column)}
            rows = [[r[0], new.get(name_key(r[1]), r[1]), *list(r)[2:]]
                    if r[0] == kind else r for r in rows
                    if r[0] != kind or name_key(r[1]) in new
                    or name_key(r[1]) not in told]
        if out.get(key):
            out[key] = rows
        if out.get("working_hours"):
            out["working_hours"] = fitted(out["working_hours"], "assign")
        return out
    for setting, key in (("cost_model", "rows"),
                         ("business_calendar", "assign")):
        if cfg.get(setting):
            cfg[setting] = fitted(cfg[setting], key)


def bundle_log(doc: ProjectDoc, log_df, mapping, original_log=None, *,
               strict: bool = False):
    """``(log, frozen_model)``: the log a pseudonymised bundle writes, and
    the cost model with its prices frozen (``None`` when they are not).

    Its activities have the names that the project gives them, so that the
    names they had before are in no shared file (#382)."""
    from .filters import apply_rename
    log, frozen = _priced_log(doc, log_df, mapping, original_log, strict)
    renames = dict(doc.config or {}).get("filter_spec") or ()
    return apply_rename(
        log, dict(dict(renames).get("rename_map") or ())), frozen


def _priced_log(doc: ProjectDoc, log_df, mapping, original_log, strict):
    """:func:`bundle_log`, before the activities are renamed.

    It is ``log_df`` (the log after the privacy step only), with the cost
    model's prices in a column of their own when the step shifted the
    dates, or when pricing the shared log again gives other amounts: a
    performer's column dropped or put in ranges matches no rate (see
    :func:`_freeze_prices`). The second needs ``original_log``. When the
    prices are hidden (:func:`prices_hidden`) none are added, and the model
    returned is empty: it is not shared. Whatever describes the bundle's
    contents (the export check) must read this, not ``log_df``."""
    from .costing import active
    cfg0 = dict(doc.config or {})
    model0 = cfg0.get("cost_model") or {}
    if not active(model0):
        return log_df, None
    if prices_hidden(cfg0):
        return log_df, {}
    moved = _dates_moved(mapping)
    if original_log is None:
        if not moved:
            return log_df, None
        raise ValueError(
            "the privacy step shifts the dates and a cost model prices "
            "the events: pass original_log so the prices are computed "
            "before the shift")
    prices = _prices(cfg0, original_log)
    if not moved:
        import numpy as np
        shared = copy.deepcopy(cfg0)
        _translate_people(shared, mapping, strict)
        _name_as_read(shared, log_df)
        read = _read_back(log_df, _people_columns(shared))
        if np.allclose(prices, _prices(shared, read), rtol=1e-9,
                       atol=1e-9, equal_nan=True):
            return log_df, None
    return _freeze_prices(cfg0, log_df, prices)


def _canonical(cfg, strict) -> None:
    """Write rates and calendars as the library writes them. What it reads
    leniently (a kind with a space after it, a name on the default rate)
    would otherwise not be recognised here, and keep its name."""
    from ..util.timing import BusinessCalendar

    def calendar(cal):
        return (BusinessCalendar.from_dict(cal).to_dict()
                if cal and (strict or cal.get("assign")) else cal)
    if cfg.get("business_calendar"):
        cfg["business_calendar"] = calendar(cfg["business_calendar"])
    if cfg.get("cost_model"):
        model = dict(cfg["cost_model"])
        if strict:
            from ..algo.cost_model import CostModel
            from .costing import hours_of
            said = "source" in model
            model = {**CostModel.from_dict(model).to_dict(),
                     "hours": hours_of(model)}
            if not said:        # which leaves the model unused: it stays so
                del model["source"]
        elif model.get("working_hours"):
            model["working_hours"] = calendar(model["working_hours"])
        # A default rate applies to everybody. Several, of different dates,
        # keep their order.
        names = sorted({str(r[1]) for r in model.get("rows") or ()
                        if r[0] == "default"})
        model["rows"] = [
            [r[0], str(names.index(str(r[1]))) if len(names) > 1 else "",
             *r[2:]] if r[0] == "default" else r
            for r in model.get("rows") or ()]
        cfg["cost_model"] = model
    if strict and cfg.get("dependencies"):
        from ..algo.estimate import Dependencies
        cfg["dependencies"] = Dependencies.from_dict(
            cfg["dependencies"]).to_dict()


def _translate_people(cfg, mapping, strict=False) -> int:
    """Name the people of the rates, shifts and permissions of ``cfg`` as the
    shared log does, and leave out those it does not have. How many rows went
    is returned."""
    from pm4py_ucm.util.privacy import (translate_calendar,
                                        translate_permissions)
    privacy = privacy_of(cfg.get("filter_spec"))
    gone = (_limit_people(cfg, mapping, privacy, strict)
            if privacy or strict else 0)
    if cfg.get("cost_model"):
        cfg["cost_model"] = _translate_cost_model(cfg["cost_model"], mapping)
    if cfg.get("permissions"):
        # Permissions name real roles and people too (#349).
        cfg["permissions"] = translate_permissions(cfg["permissions"],
                                                   mapping)
    if cfg.get("business_calendar"):
        # Calendars per role and resource name real people too (#175).
        cfg["business_calendar"] = translate_calendar(
            cfg["business_calendar"], mapping)
    return gone


def _limit_people(cfg, mapping, privacy, strict=False):
    """Discard rate, shift and permission references without a target in
    protected columns. ``strict``: in any column, also one that the log lacks
    or that nothing protects, so that only pseudonyms can remain."""
    options = dict(privacy or ())
    if strict:
        options.update(resources=True, roles=True)
    from pm4py_ucm.util.privacy import column_action, pseudonym_lookup
    _canonical(cfg, strict)
    # Without settings of its own, the step hides cases and resources.
    protected = {col for col in (*dict(options.get("attributes") or ()),
                                 "org:resource", "org:role")
                 if column_action(col, options or {"cases": True}) != "keep"}
    from pm4py_ucm.util.names import name_key
    known = pseudonym_lookup(mapping)

    dropped: List[int] = []

    def limit(source, key):
        out = dict(source)
        def keep(row):
            kind, name = row[:2]
            if kind not in ("role", "resource"):
                return True
            col = out.get(kind + "_column") or "org:" + kind
            return (not strict and col not in protected
                    or name_key(name) in known.get(col, {}))
        if out.get(key):
            kept = [r for r in out[key] if keep(r)]
            dropped.append(len(out[key]) - len(kept))
            out[key] = kept
        if out.get("working_hours"):
            out["working_hours"] = limit(out["working_hours"], "assign")
        return _unlabelled(out) if strict else out

    if cfg.get("business_calendar"):
        cfg["business_calendar"] = limit(cfg["business_calendar"], "assign")
    if cfg.get("cost_model"):
        cfg["cost_model"] = limit(cfg["cost_model"], "rows")
    if cfg.get("permissions"):
        # The authorisation check's rows (#349), by the library's own rule
        # (translate_permissions): a row naming someone a protected column
        # does not hold is left out, its activity stays checked, and the
        # permissions say how many rows went, for the recipient.
        from pm4py_ucm.algo.authorisation import Permissions
        from pm4py_ucm.util.privacy import translate_permissions
        perms = Permissions.coerce(cfg["permissions"])
        gone: List = []
        if mapping is not None:
            mapping = mapping.copy()
            mapping.attrs = dict(getattr(mapping, "attrs", None) or {})
            mapping.attrs["protected"] = sorted(protected)
            translate_permissions(perms.to_dict(), mapping, left_out=gone)
        else:
            gone = [list(r) for r in perms.rows
                    if "org:" + r[1] in protected]
        drop = {tuple(r[:3]) for r in gone}
        kept = Permissions(
            rows=[r for r in perms.rows if tuple(r[:3]) not in drop],
            checked=perms.activities(),
            left_out=perms.left_out + len(gone))
        dropped.append(len(gone))
        cfg["permissions"] = kept.to_dict()
        cfg["_permissions_left_out"] = [list(r) for r in gone]
    return sum(dropped)


def _unlabelled(cal: Dict[str, Any]) -> Dict[str, Any]:
    """A calendar without the free text of its holidays and shifts (*Alice's
    leave*), nor the shifts that nobody follows. Nothing is computed from
    these. A cost model has neither, and stays as it is."""
    out = dict(cal)
    if out.get("holidays"):
        out["holidays"] = [[*list(h)[:2], ""] for h in out["holidays"]]
    if out.get("shifts"):
        used = sorted({str(a[2]) for a in out.get("assign") or ()})
        new = {name: f"Shift {n}" for n, name in enumerate(used, 1)}
        out["shifts"] = {new[n]: s for n, s in out["shifts"].items()
                         if n in new}
        out["assign"] = [[k, w, new[str(c)]]
                         for k, w, c in out.get("assign") or ()]
    return out


def without_people(config) -> "tuple[Dict[str, Any], int]":
    """``config`` without the rates, shifts and permissions of people and
    roles, whichever column they name and whether or not they are used, nor
    who confirmed what; and how many rows that is. For the settings alone,
    where no pseudonym can stand for them: they are typed against the original
    log. This is the one rule for what a protected MCP server shows and writes
    of its settings; a project saved with its log keeps, by the same rule, the
    rows that have a pseudonym (:func:`_translate_people`)."""
    cfg = copy.deepcopy(dict(config or {}))
    gone = _limit_people(cfg, None, None, strict=True)
    _tidy(cfg)
    return cfg, gone


def _tidy(cfg: Dict[str, Any]) -> None:
    """Take out what cannot be checked for names: the free text, and the
    settings this version does not know."""
    from .registry import REGISTRY
    known = {s.id for s in REGISTRY}
    for key in [k for k in cfg if k not in known]:
        del cfg[key]
    unsigned(cfg)


def unsigned(cfg: Dict[str, Any]) -> None:
    """Take out the free text that says who confirmed or decided."""
    if (cfg.get("dependencies") or {}).get("confirmed_by"):
        # Free text, which can name someone. That it was confirmed stays.
        cfg["dependencies"] = {**cfg["dependencies"],
                               "confirmed_by": "someone not named here"}
    if (cfg.get("route_rules") or {}).get("rules"):
        cfg["route_rules"] = {"rules": [
            {**r, "reason": "", "decided_by": "someone not named here"
             if r.get("decided_by") else "",
             # A date is free text too: only what looks like one is kept.
             "date": r["date"] if re.fullmatch(
                 r"[0-9T:/. +-]*", r.get("date") or "") and r.get("date")
             else ""}
            for r in cfg["route_rules"]["rules"]]}


def left_out(doc: ProjectDoc, mapping, *,
             strict: bool = False) -> Dict[str, Any]:
    """What a protected bundle of ``doc`` does not carry, for the sender
    to be told before the download: the number of ``dashboards``, whether the
    ``cost_model`` stays behind (:func:`prices_hidden`), and the
    number of rates, shift assignments and permissions (``people``) that
    name someone the protected log does not hold; of them, the
    ``permissions`` (rows) and ``uncovered`` (the activities left with no
    permitted row, which the bundle still checks: every event of theirs
    with a known role is a violation there).

    Dashboards are left out whole. Their filters and segments hold values
    typed against the original log (a performer's name, a case id): kept
    as they are they would put those values back beside a log that no
    longer has them, and would match nothing; translated blindly they
    could be wrong, since a value such as ``Resource 1`` may be a
    pseudonym or a real name. They stay in the sender's browser."""
    cfg = copy.deepcopy(dict(doc.config or {}))
    hidden = prices_hidden(cfg)
    if hidden:
        cfg["cost_model"] = None
    privacy = privacy_of(cfg.get("filter_spec"))
    people = _limit_people(cfg, mapping, privacy, strict) if privacy else 0
    registry = (doc.dashboards or {}).get("registry") or {}
    boards = registry.get("dashboards") or ()
    gone = cfg.get("_permissions_left_out") or []
    uncovered: List[str] = []
    if gone:
        from pm4py_ucm.algo.authorisation import Permissions
        before = Permissions.coerce(doc.config.get("permissions"))
        after = Permissions.coerce(cfg.get("permissions"))
        had = {a for a, *_ in before.grants()}
        has = {a for a, *_ in after.grants()}
        uncovered = [a for a in before.activities()
                     if a in had and a not in has]
    return {"dashboards": len(boards), "people": int(people),
            "cost_model": hidden,
            "permissions": len(gone), "uncovered": uncovered}


def pseudonymised_bundle(doc: ProjectDoc, log_df, mapping,
                         log_name: str, original_log=None, *,
                         strict: bool = False) -> bytes:
    """The bundle bytes: ``log_df`` (the log after the privacy step only)
    as CSV, with ``doc`` pointed at it. ``mapping`` translates the values
    the project names (family values, rates, calendars); it is not written.

    When the privacy step shifted the dates and a cost model prices the
    events, pass ``original_log`` (the log before the privacy step, row for
    row): the prices are computed on it and shipped in the log, so the
    shared project costs what the original did (see :func:`_freeze_prices`).
    Without it such a bundle refuses, rather than share other prices.

    ``strict`` leaves out every rate, shift and permission that has no
    pseudonym in ``log_df``, also those the log could not have matched, and
    what this version does not know in the project.

    Raises :class:`NamesLost` when a column that the step leaves as it is
    names people by text that a CSV file does not keep."""
    log_df, frozen_model = bundle_log(doc, log_df, mapping, original_log,
                                      strict=strict)
    freeze = frozen_model is not None
    cols = list(log_df.columns)
    role = "org:role" if "org:role" in cols else ""
    res = "org:resource" if "org:resource" in cols else ""
    start = "start_timestamp" if "start_timestamp" in cols else ""
    csv_columns: List[str] = [*_STD, role, res]
    if start:
        csv_columns += ["", start]
    # Every other column keeps its name; ISO timestamps read back exactly.
    data = log_df.to_csv(index=False).encode("utf-8")
    name = pseudonymised_log_name(log_name)
    new = copy.deepcopy(doc)
    new.log = LogRef(source="upload", name=name, kind="csv",
                     sha256=hashlib.sha256(data).hexdigest()[:16],
                     csv_columns=csv_columns)
    cfg: Dict[str, Any] = dict(new.config or {})
    if freeze:
        cfg["cost_model"] = frozen_model or None
    _translate_people(cfg, mapping, strict)
    _name_as_read(cfg, log_df)
    if strict:
        _tidy(cfg)
        new.extra = {}
    cfg.pop("_permissions_left_out", None)
    if "filter_spec" in cfg:
        cfg["filter_spec"] = _without_renames(
            strip_privacy(cfg["filter_spec"]))
    if "csv_columns" in cfg:
        cfg["csv_columns"] = csv_columns
    if cfg.get("family_include_values"):
        cfg["family_include_values"] = _translate_family_values(
            cfg["family_include_values"], mapping)
    unsigned(cfg)
    new.config = cfg
    # Dashboards name values of the original log: left out (see left_out).
    new.dashboards = None
    return write_bundle(dumps(new), name, data)


def privacy_of(spec) -> Optional[Any]:
    """The ``pseudonymise`` entry of a filter spec, or ``None``."""
    for key, value in (spec or ()):
        if key == "pseudonymise":
            return value
    return None
