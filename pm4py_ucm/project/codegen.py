"""Generate a runnable Python pipeline from a saved project session.

Streamlit-free and **deterministic** (see ``docs/code_export.md``): walk the
session parameter registry + :class:`~pm4py_ucm.project.schema.LogRef` and emit plain
Python over the public ``pm4py_ucm`` API. A GUI analysis becomes an automatable,
version-controllable, reproducible script.

Because a project stores only *inputs* (the registry is config-only and every
derived artifact recomputes), the emitted script is a **faithful replay** —
running it reproduces the same ``.jucm`` / reports the app produced. No LLM is
involved: this is a template emitter, not a generator.

Public entry points:

* :func:`generate_script` — a ``.py`` script (string).
* :func:`generate_notebook` — the same pipeline as a Jupyter ``.ipynb`` (JSON
  string); doubles as a personalised tutorial.

Both accept a :class:`~pm4py_ucm.project.schema.ProjectDoc`. The pre-mining transform
(rename + log filters) and the log loader are **inlined** into the emitted
script so it is self-contained and portable — it needs only ``pandas``,
``pm4py`` and ``pm4py_ucm`` on the path, nothing from this repo.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .. import __version__
from .dashboards import unwrap_registry
from .registry import REGISTRY, Export, defaults
from .schema import ProjectDoc

#: The generator's own version marker, surfaced in the script header.
GENERATOR_VERSION = __version__


# ---------------------------------------------------------------------------
# Inlined runtime helpers (log loading + pre-mining transform).
#
# These mirror the web app's `_log_and_tree` loader, `_apply_rename`,
# `_apply_log_filters` and `_coerce_str_object` so the generated script
# reproduces the app's mining input exactly. Kept as a plain string constant
# (NOT an f-string — it contains braces and %-formats) that references the
# config constants emitted just above it in the script.
# ---------------------------------------------------------------------------
_HELPERS = '''\
def _coerce_str_object(df):
    """Coerce pandas ``string`` (arrow-backed) columns to plain ``object`` so a
    CSV import behaves like an XES one everywhere (variant filters, mining)."""
    if isinstance(df, pd.DataFrame):
        cols = list(df.select_dtypes(include=["string"]).columns)
        if cols:
            df = df.astype({c: object for c in cols})
    return df


TABLE_KINDS = ("csv", "xlsx", "parquet")
_TABLE_SUFFIXES = {".csv": "csv", ".tsv": "csv", ".txt": "csv",
                   ".xlsx": "xlsx", ".xlsm": "xlsx", ".xls": "xlsx",
                   ".parquet": "parquet", ".pq": "parquet"}


def _read_table(log_path, kind, sheet="", case_col="", label_cols=()):
    """The raw table of a CSV, Excel or Parquet log, as the web app reads it.
    A CSV's case column is read as text, so ids 001 and 1 stay two cases;
    so are the activity, role and resource (performers 007 and 7 are two
    people with two rates), which keep pandas' missing-value words."""
    if kind == "xlsx":
        # openpyxl (pm4py-ucm[excel]); a workbook with several sheets names
        # the one the app read as the eighth csv_columns element.
        df = pd.read_excel(log_path, sheet_name=sheet or 0)
    elif kind == "parquet":
        df = pd.read_parquet(log_path)          # pyarrow (pm4py-ucm[parquet])
    else:
        # Sniff encoding and delimiter as the web app does, so a ';'-separated
        # cp1252 export reads the same here as it did there.
        import codecs
        import csv as _csv
        with open(log_path, "rb") as fh:
            head = fh.read(65536)
        if head.startswith(codecs.BOM_UTF8):
            encoding = "utf-8-sig"
        elif head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            encoding = "utf-16"
        else:
            try:
                head.decode("utf-8")
                encoding = "utf-8"
            except UnicodeDecodeError:
                encoding = "cp1252"
        try:
            sep = _csv.Sniffer().sniff(
                chr(10).join(head.decode(encoding, errors="replace").splitlines()[:20]),
                delimiters="," + ";" + chr(9) + "|").delimiter
        except _csv.Error:
            sep = ","
        text = {c: str for c in (case_col, *label_cols) if c}
        df = pd.read_csv(log_path, low_memory=False, encoding=encoding, sep=sep,
                         dtype=text or None)
        if case_col and case_col in df.columns:
            # The case id as written, so 001 and 1 stay two cases and a
            # case named NA or null is kept: only an empty cell is missing.
            # Read again without pandas' NA tokens, which apply even to a
            # str column (and, from pandas 3.1, before any converter).
            ids = pd.read_csv(log_path, encoding=encoding, sep=sep,
                              usecols=[case_col], dtype=str,
                              keep_default_na=False)[case_col]
            df[case_col] = ids.where(ids.str.strip() != "", None).to_numpy()
    df.columns = [str(c) for c in df.columns]
    return df


def _format_keeping_ids(df, case_col, activity_col, ts_col, ids=()):
    """``pm4py.format_dataframe``, with the identifier columns kept as text.

    pm4py parses every text column it can as timestamps, so case ids 001,
    002 (or an activity named 2026) came back as dates in year 1. The case,
    activity and ``ids`` columns are handed over as categories, which it
    leaves alone, and turned back into text after."""
    keep = [c for c in dict.fromkeys((case_col, activity_col, *ids))
            if c and c in df.columns and c != ts_col
            and not pd.api.types.is_datetime64_any_dtype(df[c])
            and not pd.api.types.is_numeric_dtype(df[c])]
    if keep:
        df = df.copy()
        for c in keep:
            df[c] = df[c].astype("category")
    df = pm4py.format_dataframe(
        df, case_id=case_col, activity_key=activity_col, timestamp_key=ts_col)
    for c in df.columns:
        if isinstance(df[c].dtype, pd.CategoricalDtype):
            df[c] = df[c].astype(object)
    return df


def _reported(log, report, profile=None):
    """``log``, with the data-quality notes of its reading added to
    ``report`` (a list) when one is given: what the reader left out or
    changed, and what the log holds (the web app's *Data quality*)."""
    if report is not None:
        df = (log if isinstance(log, pd.DataFrame)
              else pm4py.convert_to_dataframe(log))
        report.extend(pm4py_ucm.data_quality_report(
            df, profile, RESOURCE_ATTRIBUTE or None))
    return log


def read_log(log_path, kind=LOG_KIND, csv_columns=CSV_COLUMNS, report=None):
    """Read the event log as a pm4py DataFrame (mirrors the web app loader).
    ``report``, a list, receives the data-quality notes of the reading."""
    log_path = str(log_path)
    if kind in TABLE_KINDS:
        if not csv_columns:
            raise ValueError("CSV_COLUMNS mapping is required for a table log.")
        case_col, activity_col, ts_col, role_col, resource_col = csv_columns[:5]
        dayfirst = bool(csv_columns[5]) if len(csv_columns) > 5 else False
        start_col = csv_columns[6] if len(csv_columns) > 6 else ""
        sheet = csv_columns[7] if len(csv_columns) > 7 else ""
        if log_path.lower().endswith(".zip"):
            # The app unwraps a zip around one table file on upload; the
            # project then names the file inside. Accept the zip too.
            import zipfile
            with zipfile.ZipFile(log_path) as zf:
                names = [n for n in zf.namelist()
                         if any(n.lower().endswith(s) for s in _TABLE_SUFFIXES)
                         and "__MACOSX" not in n and not n.split("/")[-1].startswith("._")]
                if not names:
                    raise ValueError("No table file found inside the zip log.")
                with tempfile.TemporaryDirectory() as td:
                    target = Path(td) / Path(names[0]).name
                    target.write_bytes(zf.read(names[0]))
                    df = _read_table(str(target), kind, sheet, case_col,
                             (activity_col, role_col, resource_col))
        elif log_path.lower().endswith(".gz"):
            # The app inflates a gzipped table before sniffing it; do the
            # same, or the encoding and delimiter are guessed from the
            # compressed bytes (a ';' file then reads as one column).
            import gzip
            with tempfile.TemporaryDirectory() as td:
                target = Path(td) / Path(log_path[:-3]).name
                with gzip.open(log_path, "rb") as src:
                    target.write_bytes(src.read())
                df = _read_table(str(target), kind, sheet, case_col,
                             (activity_col, role_col, resource_col))
        else:
            df = _read_table(log_path, kind, sheet, case_col,
                             (activity_col, role_col, resource_col))
        # The raw table's profile, before it is changed: the rows the
        # reading leaves out and the values it changes are counted on it.
        # Taken only when the caller asks for the report.
        profile = (pm4py_ucm.profile_table(
            df, case_col, activity_col, ts_col, role_col, resource_col,
            start_col, dayfirst) if report is not None else None)
        # Timestamps are read by the web app's policy, shared with it:
        # numbers are Excel serials or epochs, text is ISO-8601 first and
        # then day-first or month-first, and a column where fewer than half
        # of the values read as dates is refused, not quietly cut down.
        from pm4py_ucm.util.timestamps import read_timestamps

        # The start timestamp makes this an interval log: parsed like the
        # completion and written to the column the engines read. The mapping
        # is authoritative, so an unmapped start_timestamp column is dropped.
        starts = None
        if start_col:
            starts = read_timestamps(df[start_col], dayfirst, start_col,
                                     "start timestamp")
            if start_col not in (case_col, activity_col, role_col, resource_col):
                del df[start_col]
        if "start_timestamp" in df.columns and ts_col != "start_timestamp":
            del df["start_timestamp"]
        if starts is not None:
            df["start_timestamp"] = starts
        if ts_col in df.columns and \
                not pd.api.types.is_datetime64_any_dtype(df[ts_col]) and (
                dayfirst or pd.api.types.is_numeric_dtype(df[ts_col])):
            # Day-first text, or an Excel serial / epoch column, which
            # pm4py's format_dataframe would leave as numbers.
            df[ts_col] = read_timestamps(df[ts_col], dayfirst, ts_col)
        # Map role/resource to org:role / org:resource BEFORE format_dataframe:
        # format_dataframe writes the canonical concept:name / case:concept:name
        # / time:timestamp by dropping any same-named column, so a source column
        # literally named e.g. 'concept:name' would be clobbered and then
        # renamed away, leaving no activity column. Renaming first makes the
        # mapping authoritative regardless of the source names.
        renames = {}
        if role_col and role_col != "org:role":
            renames[role_col] = "org:role"
        if resource_col and resource_col != "org:resource":
            renames[resource_col] = "org:resource"
        if renames:
            sources = set(renames)
            for tgt in set(renames.values()):
                if tgt in df.columns and tgt not in sources:
                    del df[tgt]
            df = df.rename(columns=renames)
            case_col = renames.get(case_col, case_col)
            activity_col = renames.get(activity_col, activity_col)
            ts_col = renames.get(ts_col, ts_col)
        df = _format_keeping_ids(df, case_col, activity_col, ts_col,
                                 ("org:role", "org:resource"))
        if not pd.api.types.is_datetime64_any_dtype(df["time:timestamp"]):
            # pm4py leaves a column it cannot parse as text (time zones
            # mixed, say): parse it here, as the app does, and leave out
            # the rows whose time cannot be read.
            df["time:timestamp"] = read_timestamps(df["time:timestamp"],
                                                   dayfirst, ts_col)
            df = df[df["time:timestamp"].notna()]
        # The mapped source columns were COPIED into the canonical ones
        # (pm4py.format_dataframe keeps its inputs). A copy of the case id
        # under its own name (Ticket) outlived the privacy step, which
        # replaces the canonical column only: drop the copies, by the
        # mapping, not by comparing values. A source column stays under
        # its own name only when that name is a column this mapping
        # writes (org:role / org:resource / start_timestamp only when a
        # column was mapped to them).
        written = {"case:concept:name", "concept:name", "time:timestamp"}
        if role_col:
            written.add("org:role")
        if resource_col:
            written.add("org:resource")
        if start_col:
            written.add("start_timestamp")
        for c in dict.fromkeys((case_col, activity_col, ts_col)):
            if c and c in df.columns and c not in written:
                del df[c]
        if starts is None and "start_timestamp" in df.columns:
            del df["start_timestamp"]
        elif starts is not None:
            # On the completions' clock (aware or naive), so they subtract.
            done = df["time:timestamp"]
            if getattr(done.dt, "tz", None) is None:
                df["start_timestamp"] = df["start_timestamp"].dt.tz_localize(None)
            else:
                df["start_timestamp"] = df["start_timestamp"].dt.tz_convert(done.dt.tz)
        return _reported(_coerce_str_object(df), report, profile)
    data = Path(log_path).read_bytes()
    if kind == "zip" or (len(data) >= 2 and data[:2] == b"PK"):
        import zipfile
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            # As the app picks it: the first .xes or .xes.gz member, past
            # the resource-fork twins a Mac zip lists first.
            names = [n for n in zf.namelist()
                     if n.lower().endswith((".xes", ".xes.gz"))
                     and "__MACOSX" not in n
                     and not n.split("/")[-1].startswith("._")]
            if not names:
                raise ValueError("No .xes or .xes.gz member found inside "
                                 "the zip log.")
            member = zf.read(names[0])
        if member[:2] == b"\\x1f\\x8b":         # gzip, by its magic bytes
            import gzip
            member = gzip.decompress(member)
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "log.xes"
            target.write_bytes(member)
            return _reported(pm4py.read_xes(str(target)), report)
    return _reported(pm4py.read_xes(log_path), report)


def apply_rename(df, rename_map):
    """Return ``df`` with ``concept:name`` relabelled (unmapped names kept)."""
    if not rename_map:
        return df
    rename_map = dict(rename_map)
    return df.assign(**{
        "concept:name": df["concept:name"].map(
            lambda v: rename_map.get(v, v))})


def as_hashable(value):
    """Deep-convert lists to tuples. A project stores `filter_spec` as JSON,
    which turns every tuple into a list; a one-level conversion fixes the
    (key, value) pairs but leaves each value a list."""
    if isinstance(value, (list, tuple)):
        return tuple(as_hashable(v) for v in value)
    return value


def apply_log_filters(log, filter_spec):
    """Apply the pre-mining rename + log filters (mirrors the web app)."""
    if not filter_spec and not cost_model_active():
        return log
    spec = dict(filter_spec or {})
    df = log if isinstance(log, pd.DataFrame) else pm4py.convert_to_dataframe(log)
    # The cost model (#175 stage 1) prices every event first, with the real
    # performers and the activities as renamed: COST_MODEL (the app passes
    # it in the spec instead, as a JSON string).
    model = spec.get("cost_model") or (COST_MODEL if cost_model_active()
                                       else None)
    if model:
        import json
        from pm4py_ucm.algo.cost_model import CostModel, apply_cost_model
        if isinstance(model, str):
            model = json.loads(model)          # the app's, already priced
        else:
            model = priced_cost_model(model)
        df = apply_cost_model(df, CostModel.from_dict(model),
                              rename_map=spec.get("rename_map"))
    # Privacy (#186): pseudonymise FIRST, on the whole log, so the numbering
    # (Case 1 = the first case, Resource 1 = the busiest) never depends on
    # another filter, and every later filter, view and export sees only
    # pseudonyms. Values the filters name are stated in pseudonyms too.
    priv = spec.get("pseudonymise")
    if priv:
        from pm4py_ucm.util.privacy import pseudonymise
        opts = dict(priv)
        df = pseudonymise(
            df, cases=bool(opts.get("cases", True)),
            resources=bool(opts.get("resources", True)),
            roles=bool(opts.get("roles", False)),
            attributes=dict(opts.get("attributes") or ()),
            time_shift=bool(opts.get("time_shift", False)),
            case_jitter=int(opts.get("case_jitter") or 0),
            seed=int(opts.get("seed") or 0))
        # Kept for calendar(): calendars per role and resource name the
        # real people, the log from here on their pseudonyms.
        globals()["PRIVACY_MAPPING"] = df[1]
        df = df[0]
    rename = spec.get("rename_map")
    if rename:
        df = apply_rename(df, dict(rename))
    # The order is the filter window's tab order (V7, #190 follow-up):
    # rename, cleaning and ƒ on the case as recorded, activities, time
    # window, cycle time, then the variant reduction and ranks. The
    # case-level filters come before the activity filters so they read the
    # case as it happened, not what is left of it.
    renamed = df
    # Repeated events (#184): runs of one activity collapse to one event
    # (first, last or merged) right after the rename, before every other
    # filter — so "Save" and "Save draft" renamed alike count as a repeat,
    # and excluding an activity later cannot join two runs into one.
    rep = spec.get("collapse_repeats")
    if rep:
        from pm4py_ucm.util.repeats import collapse_repeats
        sums = tuple(rep[3]) if len(rep) > 3 else ()
        if model and rep[2] == "merge":
            sums = tuple(dict.fromkeys(tuple(sums) + ("cost:model",)))
        df = collapse_repeats(df, rep[0] or None, rep[1], rep[2],
                              {c: "sum" for c in sums} or None)
    # Cleaning (#185): whole cases by how they start and end, their length,
    # and the activities they contain — on the case as recorded.
    starts_, ends_ = spec.get("start_activities"), spec.get("end_activities")
    if starts_ or ends_:
        from pm4py_ucm.util.case_filters import filter_endpoints
        df = filter_endpoints(df, starts_, ends_)
    length = spec.get("length_range")
    if length:
        from pm4py_ucm.util.case_filters import filter_trace_length
        df = filter_trace_length(df, length[0], length[1])
    required = spec.get("require_activities")
    if required:
        from pm4py_ucm.util.case_filters import filter_cases_with
        df = filter_cases_with(df, required, spec.get("require_mode") or "any")
    forbidden = spec.get("forbid_activities")
    if forbidden:
        from pm4py_ucm.util.case_filters import filter_cases_without
        df = filter_cases_without(df, forbidden)
    attr_expr = spec.get("attr_expr")
    if attr_expr and str(attr_expr).strip():
        # Keep cases whose per-case ƒ predicate is true, via the same fact
        # table + formula evaluator the dashboards use (attr("X") == "Web",
        # attr("amount") > 500 and duration() < 30, ...).
        from pm4py_ucm.algo.dashboards import predicate_case_ids
        keep_ids = set(predicate_case_ids(df, str(attr_expr)))
        df = df[df["case:concept:name"].isin(keep_ids)]
    ranks = spec.get("activity_ranks")
    exclude = spec.get("exclude_activities")
    acap = spec.get("activity_cap")
    if ranks or exclude or acap:
        counts = df["concept:name"].value_counts()  # descending frequency
        keep = set(counts.index)
        if ranks:
            lo, hi = ranks
            keep = set(counts.index[lo - 1:hi])
        # The one-click activity reduction names its activities outright, for
        # the same reason `variant_cap` names its cases: a rank range is
        # relative to a population, and every other filter moves it.
        if acap:
            keep &= set(acap)
        keep -= set(exclude or ())
        df = pm4py.filter_event_attribute_values(
            df, "concept:name", keep, level="event", retain=True)
    # The time window: after the case attributes and before the cycle-time
    # and variant filters, so their populations (the percentile band, the
    # variant ranks) are the cases in the window, as the filter window shows
    # them. Before #190 it came last, which ranked variants on one
    # population and applied the ranks to another.
    t_from, t_to = spec.get("time_from"), spec.get("time_to")
    if t_from or t_to:
        from pm4py_ucm.util.timing import filter_time_window
        df = filter_time_window(df, t_from, t_to,
                                spec.get("time_mode", "traces_intersecting"))
    dpct = spec.get("duration_pct")
    if dpct:
        lo_pct, hi_pct = dpct       # percentile band; 0 = fastest, 100 = slowest
        # Case duration: earliest start to latest completion.
        from pm4py_ucm.util.timing import case_durations
        dur = case_durations(df).sort_values(kind="stable")  # fastest first
        n = len(dur)
        if n:
            lo_i = int(lo_pct / 100.0 * n)          # floor
            hi_i = int(hi_pct / 100.0 * n)
            if hi_pct / 100.0 * n > hi_i:           # ceil, so 100 keeps the last
                hi_i += 1
            keep_cases = set(dur.index[lo_i:hi_i])
            df = df[df["case:concept:name"].isin(keep_cases)]
    vcap = spec.get("variant_cap")
    if vcap:
        # A one-click variant reduction from the cost screen, bound to the
        # CASES it selected on the log filtered by ``base`` (the spec in
        # force when it was clicked). Not a rank range re-read here: ranks
        # are relative to a population, and the activity filter below
        # shrinks it, which would silently widen the log back out.
        lo, hi, base = vcap
        base_df = apply_log_filters(renamed, tuple(p for p in as_hashable(base) if p[0] != "pseudonymise"))
        ranked = sorted(pm4py.get_variants(base_df).items(),
                        key=lambda kv: kv[1], reverse=True)
        selected = [k for k, _ in ranked[lo - 1:hi]]
        if selected:
            kept = pm4py.filter_variants(base_df, selected, retain=True)
            df = df[df["case:concept:name"].isin(
                set(kept["case:concept:name"]))]
    vranks = spec.get("variant_ranks")
    if vranks:
        lo, hi = vranks
        ranked = sorted(pm4py.get_variants(df).items(),
                        key=lambda kv: kv[1], reverse=True)
        selected = [k for k, _ in ranked[lo - 1:hi]]
        if selected:
            df = pm4py.filter_variants(df, selected, retain=True)
    return df


def write_export_check(log):
    """What this log would show whoever receives it, and what in it could
    still point to a person (free text, small groups, rare paths, exact
    dates): the column table to export_check.csv, the findings printed.
    Values and variants shared by fewer than PRIVACY_MIN_GROUP cases are
    flagged. It reports, and changes nothing. Skipped (None) unless
    FILTER_SPEC has the privacy step: a log that is not being prepared for
    sharing pays nothing for it."""
    privacy = dict(FILTER_SPEC).get("pseudonymise")
    if not privacy:
        return None
    report = pm4py_ucm.export_check(
        log, privacy, min_group=PRIVACY_MIN_GROUP,
        cost_columns=cost_columns())
    report.columns.to_csv(OUT_DIR / "export_check.csv", index=False)
    print("[privacy] " + report.to_text())
    return report


def cost_model_active():
    """Whether COST_MODEL prices the events (its source is "model" or
    "both"; "log" keeps it for later without using it)."""
    model = globals().get("COST_MODEL")
    return bool(model) and model.get("source") in ("model", "both")


def cost_columns():
    """The cost columns every consumer reads: the log's own (COST_COLUMNS),
    the model's ``cost:model`` alone, or both added (COST_MODEL's source)."""
    own = [c for c in (globals().get("COST_COLUMNS") or [])
           if c != "cost:model"]
    if not cost_model_active():
        return own
    if COST_MODEL.get("source") == "model":
        return ["cost:model"]
    return own + ["cost:model"]


def calendar():
    """The business calendar the durations are measured on: BUSINESS_CALENDAR
    when CLOCK is "working", else None (around the clock)."""
    cal = globals().get("BUSINESS_CALENDAR")
    if not cal or globals().get("CLOCK") != "working":
        return None
    if globals().get("PRIVACY_MAPPING") is not None:
        # The log is pseudonymised: the calendar names the pseudonyms, and
        # its holidays move with the shifted dates (a close approximation
        # under a per-case shift: see translate_calendar).
        from pm4py_ucm.util.privacy import translate_calendar
        cal = translate_calendar(cal, PRIVACY_MAPPING)
    return cal


def priced_cost_model(model):
    """COST_MODEL as it prices events: on working time ("hours":
    "calendar") with BUSINESS_CALENDAR (else the hours it carries), around
    the clock with none."""
    model = dict(model)
    hours = model.get("hours") or ("calendar" if model.get("working_hours")
                                   else "24/7")
    model["working_hours"] = ((globals().get("BUSINESS_CALENDAR")
                               or model.get("working_hours"))
                              if hours == "calendar" else None)
    return model


def cost_params():
    """The ``parameters`` entries that hand the cost columns, and on the
    working clock the business calendar, to the overlay, the family
    statistics and the split miner ({} without either)."""
    out = {}
    cols = cost_columns()
    if cols:
        out["cost_columns"] = cols
    if calendar():
        out["calendar"] = calendar()
    return out


def resource_params():
    """Build the ``parameters`` resource keys the way the app does."""
    params = {}
    # Commas separate names: a column named with a space is one.
    from pm4py_ucm.util.names import attribute_names
    attrs = attribute_names(RESOURCE_ATTRIBUTE)
    if not attrs:
        params["resource_attribute"] = False
    elif len(attrs) == 1:
        params["resource_attribute"] = attrs[0]
    else:
        params["resource_attribute"] = attrs
    if attrs:
        params["resource_parameters"] = {"min_support": float(MIN_SUPPORT)}
    return params


def _effective_overlays():
    """The metrics actually annotated with, after the replay opt-out.

    OVERLAY_NODES / OVERLAY_EDGES record what the session ASKED for. When
    OVERLAY_REPLAY is off, each traversal metric falls back to its
    event-based counterpart so the diagram still says something -- the
    same trade the app makes. Flip OVERLAY_REPLAY back to True to get the
    conserving counts without re-picking the metrics; it costs a full
    replay of the log on the model, which is the longest step of a mine.
    """
    if OVERLAY_REPLAY:
        return list(OVERLAY_NODES), list(OVERLAY_EDGES)
    # Counts fall back to event counts; a replay metric without such a
    # counterpart (the branch costs) is left out, so no replay runs.
    from pm4py_ucm.algo.performance import without_replay
    return without_replay(OVERLAY_NODES), without_replay(OVERLAY_EDGES)


NODE_METRICS, EDGE_METRICS = _effective_overlays()


def wants_traversal():
    """Do the chosen overlay metrics need a replay of the log on the model?

    The traversal metrics count how often the model is WALKED, which
    conserves across the diagram; the other metrics count events and
    directly-follows pairs. Replaying costs real time, so it only runs
    when one of them is selected -- and never when the replay is off,
    since _effective_overlays has then already swapped them out.
    """
    from pm4py_ucm.algo.performance import TRAVERSAL_METRICS
    return any(m in TRAVERSAL_METRICS
               for m in tuple(NODE_METRICS) + tuple(EDGE_METRICS))


def prune_arg():
    """The app's *Infrequent paths* settings as the ``prune=`` argument of
    the family and split miners, or None when both thresholds are 0."""
    if not (PRUNE_MIN_CASES or PRUNE_MIN_SHARE):
        return None
    return {"min_cases": PRUNE_MIN_CASES, "min_share": PRUNE_MIN_SHARE,
            "drop_cases": PRUNE_DROP_CASES}


def mine_tree(log):
    """The process tree of ``log``, with the inductive miner that pm4py-ucm
    is set to use: ``PM4PY_UCM_MINER=fast`` in the environment runs its fast
    one, which returns PM4Py's tree sooner on a large log."""
    try:
        from pm4py_ucm.algo.discovery.miner import discover_process_tree
    except ImportError:                 # pm4py-ucm before 0.10.2
        discover_process_tree = pm4py.discover_process_tree_inductive
    return discover_process_tree(log, noise_threshold=NOISE_THRESHOLD)


def prune_tree(tree, log):
    """Remove the mined tree's infrequent paths, as the app's *Infrequent
    paths* controls do. Returns ``(tree, log)``: the log comes back without
    the cases that walked a removed path when PRUNE_DROP_CASES is set, and
    unchanged otherwise. A no-op when both thresholds are 0.

    The frequencies are the traversal counts of the unpruned tree, so this
    replays the log on it once.
    """
    if not (PRUNE_MIN_CASES or PRUNE_MIN_SHARE):
        return tree, log
    result = pm4py_ucm.prune_infrequent_paths(
        tree, log, min_cases=PRUNE_MIN_CASES, min_share=PRUNE_MIN_SHARE,
        drop_cases=PRUNE_DROP_CASES)
    print(f"[prune] removed {len(result.removed)} infrequent path(s)"
          + (f", without {', '.join(result.removed_activities)}"
             if result.removed_activities else "")
          + (f"; dropped {result.affected_cases[1]} case(s)"
             if PRUNE_DROP_CASES else ""))
    return result.tree, result.log


def _heat_metrics():
    nm = NODE_METRICS[0] if NODE_METRICS else None
    em = EDGE_METRICS[0] if EDGE_METRICS else None
    return nm, em


def _family_span(family):
    """Shared (node_span, edge_span) across all cells for the 'family' scale."""
    if not (OVERLAY_HEATMAP and OVERLAY_HEATMAP_SCOPE == "family"):
        return None, None
    from pm4py_ucm.visualization.ucm.variants import classic as _classic
    nm, em = _heat_metrics()
    return _classic.heat_span([c.ucm for c in family.cells], nm, em)


def _heat_flag(metric, palette):
    from pm4py_ucm.visualization.ucm.variants.classic import heat_flag
    return heat_flag(metric, palette)


def model_heat_params(family=None):
    """classic.apply heat parameters (colour/thickness) for the rendered images,
    matching the web app's overlay + scale. Empty when the heat-map is off."""
    if not OVERLAY_HEATMAP:
        return {}
    nm, em = _heat_metrics()
    ns, es = _family_span(family) if family is not None else (None, None)
    return {
        "heatmap_node": (nm, _heat_flag(nm, OVERLAY_HEAT_PALETTE)) if nm else None,
        "heatmap_edge": (em, _heat_flag(em, OVERLAY_HEAT_PALETTE)) if em else None,
        "heatmap_global": OVERLAY_HEATMAP_SCOPE in ("global", "family"),
        "node_span": ns, "edge_span": es,
    }


def report_heat(family):
    """model_to_svg heat kwargs for the report's embedded per-cell images."""
    if not OVERLAY_HEATMAP:
        return None
    nm, em = _heat_metrics()
    ns, es = _family_span(family)
    return {"heatmap": True, "node_metric": nm, "edge_metric": em,
            "heatmap_global": OVERLAY_HEATMAP_SCOPE in ("global", "family"),
            "node_span": ns, "edge_span": es}


def model_svg_heat():
    """model_to_svg heat kwargs for a single model (the model.svg export and the
    dashboard's pinned-model widget). Empty when the heat-map is off."""
    if not OVERLAY_HEATMAP:
        return {}
    nm, em = _heat_metrics()
    return {"heatmap": True, "node_metric": nm, "edge_metric": em,
            "heatmap_global": OVERLAY_HEATMAP_SCOPE in ("global", "family"),
            "heat_palette": OVERLAY_HEAT_PALETTE}


def model_to_svg(ucm, style):
    """One model as an inline SVG string (heat-map applied), for embedding."""
    from pm4py_ucm.visualization.ucm import svg as _svgmod
    return _svgmod.model_to_svg(ucm, style, currency=CURRENCY,
                                **model_svg_heat())


def write_model_svg(ucm, path, style=None):
    """Write one model as a standalone SVG file (best-effort via _save_image)."""
    Path(path).write_text(model_to_svg(ucm, style or NOTATION), encoding="utf-8")


def _slug(text):
    """A short filesystem-safe slug for an output filename."""
    s = "".join(c if c.isalnum() else "_" for c in str(text)).strip("_")
    return (s or "dashboard")[:40]


def _save_image(fn, *args, **kwargs):
    """Best-effort image render — a missing graphviz binary must not kill the
    pipeline (the ``.jucm`` and reports still get written)."""
    try:
        fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - user-facing, keep going
        print(f"[warn] image render skipped ({type(exc).__name__}: {exc})")
'''


# ---------------------------------------------------------------------------
# Value helpers.
# ---------------------------------------------------------------------------

def _resolved_config(doc: ProjectDoc) -> Dict[str, Any]:
    """Registry defaults overlaid with the project's stored config (known ids
    only; unknown/extra keys are ignored for codegen)."""
    cfg = defaults()
    for k, v in (doc.config or {}).items():
        if k in cfg:
            cfg[k] = v
    return cfg


def _section_lines(cfg: Dict[str, Any], section: str) -> List[str]:
    """The CONFIG constants of one section, from the registry (#204): each
    exported parameter in registry order, its comment above it and a blank
    line before it when it starts a group."""
    lines: List[str] = []
    for p in REGISTRY:
        ex = p.export
        if not isinstance(ex, Export) or ex.section != section:
            continue
        if ex.gap:
            lines.append("")
        lines += [f"# {c}" for c in ex.comment]
        lines.append(f"{p.export_name} = {ex.literal(cfg[p.id])}")
    return lines


# ---------------------------------------------------------------------------
# Section builders — each returns a self-contained code block string.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ApprovedNames:
    """For a log that is read under approved names
    (:mod:`pm4py_ucm.util.approved_names`): the program reads the names file
    itself, and holds none of the names it replaces."""

    #: Whether there is a names file. Without one, all have a number.
    file: bool
    #: Whether a name that is not approved gets a number.
    strict: bool
    #: ``csv_columns`` with the numbers of the columns, from 1 (0: none), and
    #: last whether the worksheet is not the first; None for XES.
    columns: Optional[Sequence[Any]] = None


def _approved_fn(names: ApprovedNames) -> str:
    return f'''# The names of the log are not in this program. NAMES_FILE is the table of
# the names that may be shown (name, new_name): copy it beside the program.
NAMES_FILE = {"names.csv" if names.file else None!r}
ONLY_APPROVED = {names.strict!r}
read_original_log = read_log


def read_log(log_path, kind=LOG_KIND, csv_columns=CSV_COLUMNS, report=None):
    """The event log under its approved names. A column of a table is given by
    its number, from 1 (0: none)."""
    from pm4py_ucm.util import approved_names
    among = None
    if csv_columns:
        *mapped, sheet = csv_columns
        if sheet is True:
            raise ValueError("The log is in a worksheet that is not the first "
                             "one: write its name as the last of CSV_COLUMNS.")
        from pm4py_ucm.project.tables import table_columns
        among = table_columns(log_path, kind, sheet or "")
        csv_columns = [
            (among[c - 1] if c else "") if i != 5 else c
            for i, c in enumerate(mapped)] + [sheet or ""]
    log = read_original_log(log_path, kind, csv_columns, report)
    names = (approved_names.read_names(Path(NAMES_FILE).read_bytes())
             if NAMES_FILE else None)
    return approved_names.approved_log(
        log, names, strict=ONLY_APPROVED, among=among)[0]'''


def _doc_safe(s: str) -> str:
    """Make a value safe to embed inside the generated module docstring:
    neutralise backslashes (a Windows path would otherwise read as an escape)
    and any embedded triple double-quote."""
    return str(s).replace("\\", "/").replace('"' * 3, "'" * 3)


def _header(doc: ProjectDoc) -> str:
    log = doc.log
    name = _doc_safe(log.name)
    created = (f"\nCreated (UTC): {_doc_safe(doc.created_utc)}"
               if doc.created_utc else "")
    app = (f"\nApp version:   {_doc_safe(doc.app_version)}"
           if doc.app_version else "")
    return (
        '"""Reproducible pm4py-ucm analysis pipeline.\n\n'
        f"Generated by pm4py-ucm {GENERATOR_VERSION} from a saved project "
        "session.\n"
        "This is a faithful, deterministic replay of the GUI session's "
        "configuration:\n"
        "re-running it reproduces the same .jucm / reports. Edit the "
        "CONFIG block\n"
        "below (or pass a log path on the command line) to adapt it.\n\n"
        f"Log:           {name} ({log.kind})"
        f"{created}{app}\n"
        '"""'
    )


def _imports() -> str:
    return (
        "from __future__ import annotations\n\n"
        "import io\n"
        "import tempfile\n"
        "from pathlib import Path\n\n"
        "import pandas as pd\n"
        "import pm4py\n"
        "import pm4py_ucm"
    )


def _config(
    doc: ProjectDoc,
    cfg: Dict[str, Any],
    out_dir: str,
    include_scenarios: bool,
    include_family: bool,
    include_dashboards: bool = False,
    dashboards: Optional[List[Dict[str, Any]]] = None,
) -> str:
    log = doc.log
    lines: List[str] = [
        "# --- CONFIG (from the saved session) "
        + "-" * 37,
        f"DEFAULT_LOG = {log.name!r}",
        f"LOG_KIND = {log.kind!r}",
        f"CSV_COLUMNS = {list(log.csv_columns)!r}"
        if log.csv_columns else "CSV_COLUMNS = None",
        f"OUT_DIR = Path({out_dir!r})",
        "",
    ]
    lines += _section_lines(cfg, "core")
    if include_scenarios:
        lines += [""] + _section_lines(cfg, "scenarios")
    if include_family:
        lines += [""] + _section_lines(cfg, "family")
    if include_dashboards:
        # The saved dashboards (widget specs + dashboard-level filters), as
        # data. Each is rendered to a self-contained interactive HTML file.
        lines += [
            "",
            "# Saved dashboards: [{id, name, specs, filters}, ...].",
            f"DASHBOARDS = {dashboards!r}",
            "# The dashboard the page opens on, and the reader's colour",
            "# palette (None = the page's default), as the project saved them.",
            f"DASHBOARDS_ACTIVE = {_project_registry(doc).get('active')!r}",
            f"DASHBOARDS_PALETTE = {_registry_palette(doc)!r}",
        ]
    return "\n".join(lines)


def _model_fn() -> str:
    return (
        "def run_model(log):\n"
        '    """Mine the UCM, overlay performance, and export it."""\n'
        "    if SPLIT_ATTRIBUTE:\n"
        "        # One model per value of the attribute, under a root map\n"
        "        # with one stub per value; each map's overlay comes from\n"
        "        # its own value's cases.\n"
        "        ucm = pm4py_ucm.discover_ucm_by_attribute(\n"
        "            log, SPLIT_ATTRIBUTE, decomposition=DECOMPOSITION,\n"
        "            noise_threshold=NOISE_THRESHOLD,\n"
        "            node_metrics=NODE_METRICS, edge_metrics=EDGE_METRICS,\n"
        "            parameters={**resource_params(), **cost_params()},\n"
        "            prune=prune_arg())\n"
        "    else:\n"
        "        tree = mine_tree(log)\n"
        "        tree, log = prune_tree(tree, log)\n"
        '        params = {"process_tree": tree}\n'
        "        params.update(resource_params())\n"
        "        ucm = pm4py_ucm.discover_ucm_inductive(\n"
        "            log, parameters=params, decomposition=DECOMPOSITION)\n"
        "        traversal = (pm4py_ucm.compute_traversal_stats(tree, log)\n"
        "                     if wants_traversal() else None)\n"
        "        if NODE_METRICS or EDGE_METRICS:\n"
        "            pm4py_ucm.annotate_performance(\n"
        "                ucm, log,\n"
        "                node_metrics=NODE_METRICS,\n"
        "                edge_metrics=EDGE_METRICS,\n"
        "                traversal=traversal, tree=tree,\n"
        "                parameters={**cost_params(), **resource_params()})\n"
        '    pm4py_ucm.write_ucm(ucm, str(OUT_DIR / "model.jucm"))\n'
        "    _save_image(pm4py_ucm.save_vis_ucm, ucm,\n"
        '                str(OUT_DIR / "model.png"), style=NOTATION,\n'
        "                parameters=model_heat_params())\n"
        "    _save_image(write_model_svg, ucm, str(OUT_DIR / \"model.svg\"))\n"
        '    print(f"[model] wrote {OUT_DIR / \'model.jucm\'} "\n'
        '          f"({len(ucm.maps)} map(s), "\n'
        '          f"{sum(len(m.nodes) for m in ucm.maps)} nodes)")\n'
        "    return ucm"
    )


def _scenarios_fn(describe_case_ids: bool = True) -> str:
    return (
        "def run_scenarios(log):\n"
        '    """Synthesize an executable UCM: one ScenarioDef per variant."""\n'
        "    # Pin the SAME noise-thresholded tree the app clusters on, so the\n"
        "    # variant count matches the GUI. Without it discover_scenarios\n"
        "    # re-mines at noise_threshold=0 (perfect fit) and every trace the\n"
        "    # app treated as noise becomes an extra variant.\n"
        "    tree = mine_tree(log)\n"
        "    tree, log = prune_tree(tree, log)\n"
        '    params = {"process_tree": tree}\n'
        "    params.update(resource_params())\n"
        "    ucm_s, clustering = pm4py_ucm.discover_scenarios(\n"
        "        log,\n"
        "        parameters=params,\n"
        "        decomposition=DECOMPOSITION,\n"
        "        condition_strategy=SCENARIO_STRATEGY,\n"
        "        group_name=SCENARIO_GROUP_NAME,\n"
        "        max_loop_iterations=SCENARIO_MAX_LOOP_ITERATIONS,\n"
        "        decision_tree_max_depth=SCENARIO_DECISION_TREE_MAX_DEPTH,\n"
        + ("" if describe_case_ids else
           "        describe_case_ids=False,    # the .jucm names no case\n")
        + "    )\n"
        '    pm4py_ucm.write_ucm(ucm_s, str(OUT_DIR / "scenarios.jucm"))\n'
        "    pm4py_ucm.write_variants_report(\n"
        '        clustering, str(OUT_DIR / "variants.csv"))\n'
        "    pm4py_ucm.write_case_variant_map(\n"
        '        clustering, str(OUT_DIR / "case_variant_map.csv"))\n'
        '    if SCENARIO_STRATEGY == "data-driven" and ucm_s.scenario_groups:\n'
        "        pm4py_ucm.write_condition_mining_report(\n"
        "            ucm_s.scenario_groups[0],\n"
        '            str(OUT_DIR / "condition_mining.csv"))\n'
        '    print(f"[scenarios] wrote {OUT_DIR / \'scenarios.jucm\'} "\n'
        '          f"({len(clustering.variants)} variant(s))")\n'
        "    # The clustering travels with the model: it maps each case to\n"
        "    # the behavioural variant it fell into, which the simulation\n"
        "    # step needs to cut the log down to a chosen selection.\n"
        "    return ucm_s, clustering"
    )


_SIMULATION_FN = '''def run_simulation(ucm_s, clustering, log):
    """Replay the synthesized scenarios and export the highlight the app showed.

    Mirrors the Scenarios view's Simulation section: every scenario is
    traversed jUCMNav-style, then either the *coverage* of the selected
    scenarios or the A-only / B-only / both partition of two of them is
    written out as ``simulation.svg`` plus a small CSV. Returns the
    ``Coverage`` / ``Comparison`` object so a notebook can inspect it.

    The same selection also names a set of *cases*, because clustering
    recorded which case fell into which variant — so the sub-log is written
    too, as ``simulation_log.xes`` / ``.csv``. Selecting the variants worth
    trusting and keeping their cases is how a noisy log is cleaned; cases that
    replayed as noise belong to no variant and drop out by construction.
    """
    from pm4py_ucm.algo import scenario_coverage as _sc
    from pm4py_ucm.visualization.ucm import svg as _svgmod

    try:
        results = pm4py_ucm.traverse_all(ucm_s)
    except Exception as exc:  # noqa: BLE001 - no scenarios, or a broken model
        print(f"[simulation] skipped ({type(exc).__name__}: {exc})")
        return None
    if not results:
        print("[simulation] skipped: the model carries no scenarios")
        return None
    broken = [r for r in results if not r.ok]
    print(f"[simulation] ran {len(results)} scenario(s), "
          f"{len(results) - len(broken)} clean")
    for r in broken:
        for pr in r.problems:
            print(f"[simulation]   {r.scenario}: {pr.kind} at "
                  f"{pr.node_type} {pr.node_name}")

    # Resolve the saved selection against THIS run's scenarios. Names, not
    # indices, so a re-mine that renames or drops one is reported rather than
    # silently highlighting somebody else's scenario. An unset selection falls
    # back to the app's own defaults (first scenario; first two for A/B).
    by_name = {r.scenario: r for r in results}
    if SIMULATION_MODE == "compare":
        want = [SIMULATION_A or results[0].scenario,
                SIMULATION_B or results[min(1, len(results) - 1)].scenario]
    else:
        want = list(SIMULATION_SCENARIOS) or [results[0].scenario]
    absent = [n for n in want if n not in by_name]
    if absent:
        print(f"[simulation] not in this model, skipped: {absent}")
    chosen = [by_name[n] for n in want if n in by_name]
    if not chosen:
        print("[simulation] nothing left to highlight")
        return None

    if SIMULATION_MODE == "compare" and len(chosen) == 2:
        report = pm4py_ucm.compare(ucm_s, chosen[0], chosen[1])
        render = _sc.comparison_render(ucm_s, report)
        pd.DataFrame([
            {"partition": f"only {report.a_name}",
             "elements": len(report.a_only)},
            {"partition": f"only {report.b_name}",
             "elements": len(report.b_only)},
            {"partition": "both", "elements": len(report.both)},
            {"partition": "neither", "elements": len(report.neither)},
        ]).to_csv(OUT_DIR / "simulation_compare.csv", index=False)
        print(f"[simulation] {report.a_name} vs {report.b_name}: "
              f"{len(report.a_only)} / {len(report.b_only)} / "
              f"{len(report.both)} (A-only / B-only / both), "
              f"{report.agreement * 100:.0f}% agreement")
    else:
        # Also the fall-back when compare mode lost one of its two scenarios:
        # covering the survivor is more useful than emitting nothing.
        report = pm4py_ucm.coverage(ucm_s, chosen)
        render = _sc.coverage_render(ucm_s, report)
        pd.DataFrame([
            {"element": k, "covered": v[0], "total": v[1]}
            for k, v in report.by_kind().items()
        ]).to_csv(OUT_DIR / "simulation_coverage.csv", index=False)
        ec, et = report.elements
        pc, pt = report.paths
        print(f"[simulation] coverage of {len(report.scenarios)} scenario(s) "
              f"over the whole model: elements {ec}/{et} "
              f"({report.element_fraction * 100:.1f}%), paths {pc}/{pt} "
              f"({report.path_fraction * 100:.1f}%)")

    # The highlight and the performance heat-map compete for the same colour
    # channel, so this render deliberately carries no heat kwargs.
    try:
        (OUT_DIR / "simulation.svg").write_text(
            _svgmod.model_to_svg(ucm_s, NOTATION, coverage=render,
                                 currency=CURRENCY),
            encoding="utf-8")
        print(f"[simulation] wrote {OUT_DIR / 'simulation.svg'}")
    except Exception as exc:  # noqa: BLE001 - graphviz may be absent
        print(f"[warn] simulation SVG skipped ({type(exc).__name__}: {exc})")

    _write_scenario_costs(ucm_s, clustering, log, want)
    _write_variant_log(log, clustering, want)
    return report


def _write_scenario_costs(ucm_s, clustering, log, names):
    """What each scenario's cases cost, as the Simulation tab shows it:
    ``scenario_costs.csv`` (every scenario), and with two scenarios
    compared, ``simulation_compare_costs.csv`` (B − A per case and the
    activities that make the difference). Nothing without costs."""
    cols = cost_columns()
    if not cols:
        return
    from pm4py_ucm.algo.cost import (compare_scenario_costs, scenario_cases,
                                     scenario_costs)
    costs = scenario_costs(scenario_cases(ucm_s, clustering), log, cols)
    if not costs:
        print("[costs] skipped: no scenario's cases carry costs")
        return
    pd.DataFrame([
        {"scenario": n, "cases": c["cases"], "cost_per_case": c["per_case"],
         "total": c["total"], "share": c["share"]}
        for n, c in costs.items()
    ]).to_csv(OUT_DIR / "scenario_costs.csv", index=False)
    print(f"[costs] wrote {OUT_DIR / 'scenario_costs.csv'} "
          f"({len(costs)} scenario(s))")
    picked = [n for n in names if n in costs]
    for n in picked:
        print(f"[costs]   {n}: {costs[n]['per_case']:,.2f} {CURRENCY} per "
              f"case over {costs[n]['cases']:,} case(s), "
              f"{costs[n]['share'] * 100:.0f}% of all cost")
    if SIMULATION_MODE == "compare" and len(picked) == 2             and picked[0] != picked[1]:
        a, b = picked
        cmp_ = compare_scenario_costs(costs[a], costs[b])
        pd.DataFrame([{"activity": x, "where": w, "b_minus_a_per_case": d}
                      for x, d, w in cmp_["rows"]]).to_csv(
            OUT_DIR / "simulation_compare_costs.csv", index=False)
        rel = cmp_["relative"]
        print(f"[costs] {b} against {a}: {cmp_['delta']:+,.2f} {CURRENCY} "
              f"per case" + (f" ({rel:+.0%})" if rel is not None else ""))


def _write_variant_log(log, clustering, names):
    """The event log cut down to the cases in ``names``, beside the highlight.

    Same columns and row order as the log it came from, so it re-mines into
    the model this script just built.
    """
    try:
        sub = pm4py_ucm.filter_log_by_variants(log, clustering, names)
    except ValueError as exc:      # nothing selected, or a name that is gone
        print(f"[simulation] no filtered log written ({exc})")
        return None
    sub.to_csv(OUT_DIR / "simulation_log.csv", index=False)
    cases = sub["case:concept:name"].nunique()
    try:
        from pm4py_ucm.util.xes_export import write_log_xes
        write_log_xes(sub, OUT_DIR / "simulation_log.xes")
    except Exception as exc:  # noqa: BLE001 - keep the CSV either way
        print(f"[warn] simulation_log.xes skipped "
              f"({type(exc).__name__}: {exc})")
    print(f"[simulation] wrote {OUT_DIR / 'simulation_log.csv'} "
          f"({cases} case(s), {len(sub)} event(s))")
    return sub'''


def _simulation_fn() -> str:
    return _SIMULATION_FN


#: For a script that stands for one comparison (the MCP server's): unlike
#: ``run_simulation``, it fails when a scenario of the pair is gone.
_COMPARISON_FN = '''def run_comparison(ucm_s, clustering, log):
    """The evidence behind SIMULATION_A against SIMULATION_B: the cases of
    each, the median of their durations, and the steps of the model that only
    one of them performs. Writes comparison.json. Stops with an error if
    either scenario is not in this model: another pair is another question.
    """
    import json
    from pm4py_ucm.algo.cost import scenario_cases
    from pm4py_ucm.algo.scenario_evidence import (
        case_assignment, compare_scenarios, scenario_durations)

    durations = scenario_durations(scenario_cases(ucm_s, clustering), log,
                                   calendar=calendar())
    absent = [n for n in (SIMULATION_A, SIMULATION_B) if n not in durations]
    if absent:
        raise ValueError(
            f"Not in this model: {absent}. The log or a setting differs from "
            f"the one compared, so there is nothing to compare.")
    runs = {r.scenario: r for r in pm4py_ucm.traverse_all(ucm_s)}
    found = compare_scenarios(ucm_s, runs[SIMULATION_A], runs[SIMULATION_B],
                              durations)
    cases = case_assignment(clustering)
    result = {
        "a": SIMULATION_A, "b": SIMULATION_B,
        "cases": {"eligible": cases.eligible, "assigned": cases.assigned,
                  "unassigned": cases.unassigned},
        "cases_a": found.a_duration.cases, "cases_b": found.b_duration.cases,
        "median_seconds_a": found.a_duration.median_s,
        "median_seconds_b": found.b_duration.median_s,
        "b_minus_a_median_seconds": found.b_minus_a_s,
        "clock": CLOCK if calendar() else "wall",
        "steps_only_in_a": [s.activity for s in found.a_only],
        "steps_only_in_b": [s.activity for s in found.b_only],
    }
    (OUT_DIR / "comparison.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    def days(seconds):
        return "no duration" if seconds is None else f"{seconds / 86400:.2f} d"
    print(f"[comparison] {SIMULATION_A}: {result['cases_a']:,} case(s), "
          f"median {days(result['median_seconds_a'])}")
    print(f"[comparison] {SIMULATION_B}: {result['cases_b']:,} case(s), "
          f"median {days(result['median_seconds_b'])}")
    print("[comparison] The difference does not show that the steps cause "
          "it. See comparison.json")
    return result'''


def _family_fn() -> str:
    return (
        "def run_family(log):\n"
        '    """Mine one model per attribute cell + the umbrella + report."""\n'
        "    family = pm4py_ucm.discover_ucm_family(\n"
        "        log, FAMILY_ATTRS,\n"
        "        decomposition=DECOMPOSITION,\n"
        "        noise_threshold=NOISE_THRESHOLD,\n"
        "        min_cases=FAMILY_MIN_CASES,\n"
        "        max_values_per_attribute=FAMILY_MAX_VALUES,\n"
        "        bins=FAMILY_BINS,\n"
        "        include_values=FAMILY_INCLUDE_VALUES,\n"
        "        parameters=resource_params(),\n"
        "        prune=prune_arg(),\n"
        "    )\n"
        "    if NODE_METRICS or EDGE_METRICS:\n"
        '        fam_cases = family.log_df["case:concept:name"].astype(str)\n'
        "        for cell in family.cells:\n"
        "            cell_df = family.log_df[\n"
        "                fam_cases.isin(set(cell.case_ids))]\n"
        "            cell_traversal = (\n"
        "                pm4py_ucm.compute_traversal_stats(\n"
        "                    cell.tree, cell_df,\n"
        "                    repair_hints=(getattr(cell.prune, "
        "\"repair_hints\", None)\n"
        "                                  or None),\n"
        "                    max_repair_seconds=\"auto\",\n"
        "                    max_repair_seconds_per_sequence=\"auto\")\n"
        "                if wants_traversal() and cell.tree is not None\n"
        "                else None)\n"
        "            pm4py_ucm.annotate_performance(\n"
        "                cell.ucm, cell_df,\n"
        "                node_metrics=NODE_METRICS,\n"
        "                edge_metrics=EDGE_METRICS,\n"
        "                traversal=cell_traversal, tree=cell.tree,\n"
        "                parameters={**cost_params(), **resource_params()})\n"
        '    pm4py_ucm.write_ucm_family(family, str(OUT_DIR / "family.zip"))\n'
        "    _save_image(pm4py_ucm.save_vis_ucm_family, family,\n"
        '                str(OUT_DIR / "family_grid.png"), style=NOTATION,\n'
        "                parameters=model_heat_params(family))\n"
        "    _save_image(pm4py_ucm.save_vis_ucm_family, family,\n"
        '                str(OUT_DIR / "family_grid.svg"), style=NOTATION,\n'
        "                parameters=model_heat_params(family))\n"
        "    umbrella = pm4py_ucm.assemble_ucm_family(\n"
        '        family, mode="umbrella", dedup=FAMILY_DEDUP,\n'
        "        node_metrics=NODE_METRICS, edge_metrics=EDGE_METRICS)\n"
        "    pm4py_ucm.write_ucm(\n"
        '        umbrella, str(OUT_DIR / "family_umbrella.jucm"))\n'
        "    stats = pm4py_ucm.compute_family_stats(\n"
        "        family, parameters={**cost_params(), \"currency\": CURRENCY})\n"
        "    pm4py_ucm.write_family_report(\n"
        '        family, str(OUT_DIR / "family_report.html"),\n'
        "        stats=stats, style=NOTATION, heat=report_heat(family))\n"
        '    print(f"[family] wrote {OUT_DIR / \'family.zip\'} "\n'
        '          f"({len(family.cells)} cell(s))")\n'
        "    return family"
    )


def _dashboards_fn() -> str:
    return (
        "def _reads_attribute(dashboards, name):\n"
        '    """Whether a dashboard reads the case attribute ``name``: a\n'
        "    widget segmented by it, a widget or dashboard filter ON it (the\n"
        "    filter's field, not its values), or a formula's attr(name). Titles\n"
        "    and filter values are data, whatever they spell.\"\"\"\n"
        "    import re\n"
        '    axis = "attr:" + name\n'
        "    call = re.compile(r\"attr\\(\\s*([\\\"'])\" + re.escape(name)\n"
        "                      + r\"\\1\\s*\\)\")\n"
        "    for d in dashboards or ():\n"
        '        if any(f.get("field") == axis for f in d.get("filters") or ()):\n'
        "            return True\n"
        '        for w in d.get("specs") or ():\n'
        '            seg = w.get("segment") or {}\n'
        '            if axis in (seg.get("rows"), seg.get("cols")):\n'
        "                return True\n"
        '            if any(f.get("field") == axis for f in w.get("filter") or ()):\n'
        "                return True\n"
        '            if call.search(str((w.get("params") or {}).get("formula")\n'
        '                               or "")):\n'
        "                return True\n"
        "    return False\n"
        "\n"
        "\n"
        "def _active_dashboard():\n"
        '    """The saved active dashboard, else the first."""\n'
        "    return next((d for d in DASHBOARDS\n"
        '                 if d.get("id") == DASHBOARDS_ACTIVE), DASHBOARDS[0])\n'
        "\n"
        "\n"
        "def run_dashboards(log, ucm=None):\n"
        '    """Render ALL saved dashboards to ONE self-contained interactive '
        'HTML\n'
        "    file — a read-only header switcher moves between them — over the "
        "same\n"
        "    (filtered) log the model was mined from. Pass the mined ``ucm`` so "
        "a\n"
        "    pinned-model widget shows the model (embedded as SVG, both "
        "notations)\n"
        '    instead of a grey placeholder."""\n'
        "    if not DASHBOARDS:\n"
        "        return None\n"
        "    import base64\n"
        "    from pm4py_ucm.algo.dashboards import (\n"
        "        BEHAVIOUR_ATTRIBUTE, build_fact_table, write_dashboard)\n"
        "    df = log\n"
        "    if not isinstance(df, pd.DataFrame):\n"
        "        df = pm4py.convert_to_dataframe(df)\n"
        "    # A dashboard segmented or filtered by behavioural variant "
        "needs\n"
        "    # the concurrency-aware clustering, relative to the same tree "
        "the\n"
        "    # app mined (same noise threshold), so its v1, v2, ... are the "
        "app's.\n"
        "    # The tree is also needed when pruning drops cases: the "
        "dashboards\n"
        "    # then measure the same remaining cases as the model.\n"
        "    behaviour = None\n"
        "    # Read from the fields that name an axis or a filter, never from\n"
        "    # titles: a widget merely *called* '... behavioural variant' must\n"
        "    # not make a scheduled check mine a tree.\n"
        "    wants_variants = _reads_attribute(DASHBOARDS, BEHAVIOUR_ATTRIBUTE)\n"
        "    if wants_variants or (PRUNE_DROP_CASES and prune_arg()):\n"
        "        tree = mine_tree(df)\n"
        "        tree, df = prune_tree(tree, df)\n"
        "        if wants_variants:\n"
        "            from pm4py_ucm.algo.discovery.variants import "
        "clustering as _cl\n"
        "            behaviour = _cl.cluster(df, tree)\n"
        "    # A hand-over network when a dashboard pins it or reads its "
        "metrics\n"
        "    # (docs/handover_dashboard.md): mined the way the app does it, "
        "along the\n"
        "    # model with the sidebar's resource attribute.\n"
        "    handover = None\n"
        '    needs_handover = any(w.get("viz") == "handover" or\n'
        '                         str(w.get("metric", "")).startswith('
        '"handover")\n'
        '                         for d in DASHBOARDS for w in (d.get("specs")'
        " or []))\n"
        '    _res = resource_params().get("resource_attribute")\n'
        "    if needs_handover and _res:\n"
        "        _tree = mine_tree(df)\n"
        "        _tree, _hdf = prune_tree(_tree, df)\n"
        "        try:\n"
        "            handover = pm4py_ucm.discover_handover(\n"
        "                _hdf, _res, tree=_tree, cost_columns=cost_columns() or None,\n"
        "                calendar=calendar())\n"
        "        except Exception as exc:\n"
        '            print(f"[warn] hand-over network skipped: {exc}")\n'
        "    table = build_fact_table(df, log_name=Path(DEFAULT_LOG).stem,\n"
        "                             behaviour=behaviour, handover=handover,\n"
        "                             cost_columns=cost_columns() or None, "
        "currency=CURRENCY,\n"
        "                             calendar=calendar())\n"
        "    # Embed the model SVG only when a dashboard actually pins the "
        "model\n"
        "    # (one per notation, with the same heat-map as the Model view).\n"
        "    renders, model_svg = {}, {}\n"
        '    needs_model = any(w.get("viz") == "model"\n'
        '                      for d in DASHBOARDS for w in (d.get("specs")'
        " or []))\n"
        "    if ucm is not None and needs_model:\n"
        '        for _style in ("ucm", "bpmn"):\n'
        "            try:\n"
        "                _svg = model_to_svg(ucm, _style)\n"
        "            except Exception:\n"
        "                continue\n"
        "            model_svg[_style] = _svg\n"
        '            renders[_style] = ("data:image/svg+xml;base64,"\n'
        "                + base64.b64encode("
        '_svg.encode("utf-8")).decode("ascii"))\n'
        "    # The pinned network's picture, from the same network.\n"
        "    handover_svg = None\n"
        "    if handover is not None:\n"
        "        from pm4py_ucm.visualization.handover import handover_svg "
        "as _hsvg\n"
        "        try:\n"
        "            handover_svg = _hsvg(handover, colour_by=HANDOVER_COLOUR,\n"
        "                                 currency=CURRENCY)\n"
        "        except Exception as exc:\n"
        '            print(f"[warn] hand-over picture skipped: {exc}")\n'
        '    out = OUT_DIR / "dashboards.html"\n'
        "    write_dashboard(\n"
        "        str(out), table, dashboards=DASHBOARDS,\n"
        '        active=_active_dashboard().get("id"),\n'
        '        name=_active_dashboard().get("name") or "Dashboards",\n'
        "        palette=DASHBOARDS_PALETTE,\n"
        "        read_only=True, renders=renders or None,\n"
        "        model_svg=model_svg or None, handover_svg=handover_svg)\n"
        '    print(f"[dashboards] wrote {out} ({len(DASHBOARDS)} dashboard(s), "\n'
        "          f\"{sum(len(d.get('specs') or []) for d in DASHBOARDS)} "
        'widget(s))")\n'
        "    return table"
    )


# Checking the dashboards' targets (#165). Emitted after ``run_dashboards``;
# a plain string, like the simulation block (braces, no f-string).
_CHECK_TARGETS_FN = '''def cases_since(log, since):
    """``log`` restricted to the cases whose first event is on or after
    ``since`` (a date or a timestamp; taken as UTC when it has no zone)."""
    df = log if isinstance(log, pd.DataFrame) else pm4py.convert_to_dataframe(log)
    stamps = pd.to_datetime(df["time:timestamp"], utc=True)
    cutoff = pd.Timestamp(since)
    cutoff = (cutoff.tz_localize("UTC") if cutoff.tzinfo is None
              else cutoff.tz_convert("UTC"))
    first = stamps.groupby(df["case:concept:name"]).transform("min")
    return df[first >= cutoff]


def run_check_targets(log_path=DEFAULT_LOG, fail_on="breach", json_path=None,
                      since=None):
    """Check every switched-on target of the saved dashboards against the
    log and return an exit code: 0 when all are met, 1 when one is missed
    (``fail_on="warn"``: or at risk). The model is not mined; the
    dashboards are written to OUT_DIR as in a full run, so a failed check
    leaves the page that shows why. Raises when there is nothing to check:
    a monitor must not pass for having measured nothing."""
    from pm4py_ucm.algo.dashboards import (
        check_targets, targets_exit_code, targets_report)
    targets_exit_code(None, fail_on)            # an unknown fail_on, early
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log = read_log(log_path)
    log = apply_log_filters(log, FILTER_SPEC)
    if since:
        log = cases_since(log, since)
        if not len(log):
            raise ValueError(f"no case starts on or after {since}")
    table = run_dashboards(log)
    rows, worst = check_targets(DASHBOARDS, table) if table is not None else ([], None)
    if not rows:
        raise ValueError("no target is switched on in the saved dashboards")
    code = targets_exit_code(worst, fail_on)
    print(targets_report(rows))
    print(f"[targets] {len(rows)} target(s) over {table.n_cases:,} case(s): "
          f"{'FAILED' if code else 'passed'} (fail on {fail_on})")
    if json_path:
        import json
        Path(json_path).write_text(json.dumps({
            "log": str(log_path), "since": since or None,
            "cases": int(table.n_cases), "events": int(table.n_events),
            "fail_on": fail_on, "worst_state": worst, "exit_code": code,
            "targets": rows,
        }, indent=2, ensure_ascii=False, default=float) + chr(10),
            encoding="utf-8")
        print(f"[targets] wrote {json_path}")
    return code'''


def _handover_fn() -> str:
    return (
        "def run_handover(log):\n"
        '    """The hand-over of work between performers, as the Organisation\n'
        "    view shows it: counted along the replayed model (every model edge a\n"
        "    case walks; non-fitting cases along their closest path), with a\n"
        "    performer handing work to itself folded into its node. Writes\n"
        "    handover.svg (the picture, with the session's heat-map and\n"
        "    threshold) and handover.csv (every pair). Returns the network, or\n"
        '    None when the session never mined it, the model is split or there\n'
        '    are no performers."""\n'
        "    if not HANDOVER_MINED:\n"
        '        print("[handover] skipped: not mined in the session")\n'
        "        return None\n"
        "    if SPLIT_ATTRIBUTE:\n"
        '        print("[handover] skipped: not available on a split model '
        '(it is mined on the single whole-log model, as in the app)")\n'
        "        return None\n"
        '    res = resource_params().get("resource_attribute")\n'
        "    if not res:\n"
        '        print("[handover] skipped: no resource attribute")\n'
        "        return None\n"
        "    from pm4py_ucm.visualization.handover import handover_svg\n"
        "    tree = mine_tree(log)\n"
        "    tree, log = prune_tree(tree, log)\n"
        "    net = pm4py_ucm.discover_handover(log, res, tree=tree,\n"
        "                                     cost_columns=cost_columns() or None,\n"
        "                                     calendar=calendar())\n"
        '    (OUT_DIR / "handover.svg").write_text(\n'
        "        handover_svg(net, colour_by=HANDOVER_COLOUR,\n"
        "                     min_count=HANDOVER_MIN_COUNT, currency=CURRENCY),\n"
        '        encoding="utf-8")\n'
        '    pd.DataFrame(net.to_rows()).to_csv(OUT_DIR / "handover.csv", '
        "index=False)\n"
        '    print(f"[handover] {len(net.performers)} performers, "\n'
        '          f"{net.handovers:,} hand-offs, {net.kept:,} kept; counted "\n'
        '          f"for {net.counted_cases:,} of {net.total_cases:,} cases "\n'
        '          f"-> {OUT_DIR / \'handover.svg\'}")\n'
        "    for e in net.top_edges(5):\n"
        '        print(f"    {e.source} -> {e.target}: {e.count:,} hand-offs"\n'
        '              f" in {e.cases:,} cases")\n'
        "    return net"
    )


_AUTHORISATION_FN = '''def run_authorisation(log):
    """The authorisation check (#349), as the Organisation view shows it:
    each event against PERMISSIONS (its role, or its resource, may perform
    its activity). Writes authorisation_violations.csv (the violating
    events) and authorisation_by_activity.csv. Returns the result, or None
    without permissions. Behind the privacy step the permissions are
    translated to the pseudonyms, as the log is: a permission naming
    someone a protected column does not hold matches no one (its activity
    stays checked), and its name is not written."""
    perms = globals().get("PERMISSIONS")
    if not perms or not (perms.get("rows") or perms.get("checked")):
        print("[authorisation] skipped: no permissions")
        return None
    if globals().get("PRIVACY_MAPPING") is not None:
        from pm4py_ucm.util.privacy import translate_permissions
        perms = translate_permissions(perms, PRIVACY_MAPPING)
    result = pm4py_ucm.check_authorisation(log, perms)
    result.violations.to_csv(OUT_DIR / "authorisation_violations.csv",
                             index=False)
    result.by_activity.to_csv(OUT_DIR / "authorisation_by_activity.csv",
                              index=False)
    print("[authorisation] " + result.to_text())
    return result'''


def _run_fn(include_scenarios: bool, include_family: bool,
            include_dashboards: bool = False,
            comparison: bool = False) -> str:
    body = [
        "def run(log_path=DEFAULT_LOG):",
        '    """Load the log, apply the pre-mining transform, and reproduce '
        'every configured artifact into OUT_DIR."""',
        "    OUT_DIR.mkdir(parents=True, exist_ok=True)",
        "    quality = []",
        "    log = read_log(log_path, report=quality)",
        "    print(pm4py_ucm.format_data_quality(quality))",
        "    log = apply_log_filters(log, FILTER_SPEC)",
        "    write_export_check(log)",
        "    ucm = run_model(log)",
        "    run_handover(log)",
        "    run_authorisation(log)",
    ]
    if include_scenarios:
        # The simulation consumes the synthesized model AND the clustering
        # (to cut the log down to the selected variants), so unpack rather
        # than chain.
        body.append("    ucm_s, clustering = run_scenarios(log)")
        if comparison:
            body.append("    run_comparison(ucm_s, clustering, log)")
        body.append("    run_simulation(ucm_s, clustering, log)")
    if include_family:
        body.append(
            "    if FAMILY_ATTRS:\n"
            "        run_family(log)\n"
            "    else:\n"
            '        print("[family] skipped: FAMILY_ATTRS is empty")'
        )
    if include_dashboards:
        body.append("    run_dashboards(log, ucm)")
    body.append('    print(f"Done. Outputs in {OUT_DIR.resolve()}")')
    return "\n".join(body)


#: The command line of a script that carries dashboards: the same two
#: arguments, plus the target check (#165). Exit codes: 0 all targets met,
#: 1 one missed (or at risk, with --fail-on warn), 2 an error (argparse's
#: own code for a bad command line).
_MAIN_WITH_TARGETS = '''if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(
        description="Reproduce this pm4py-ucm analysis.")
    ap.add_argument("log", nargs="?", default=DEFAULT_LOG,
                    help="path to the event log (default: %(default)s)")
    ap.add_argument("--out", default=str(OUT_DIR),
                    help="output directory (default: %(default)s)")
    ap.add_argument("--check-targets", action="store_true",
                    help="check the dashboards' targets instead of the full "
                         "run: exit 0 when all are met, 1 when one is "
                         "missed, 2 on an error")
    ap.add_argument("--fail-on", choices=("warn", "breach"), default="breach",
                    help="with --check-targets: 'breach' fails on a missed "
                         "target, 'warn' also on one at risk "
                         "(default: %(default)s)")
    ap.add_argument("--json", metavar="PATH",
                    help="with --check-targets: also write the result as JSON")
    ap.add_argument("--since", metavar="DATE",
                    help="with --check-targets: only the cases that start on "
                         "or after DATE (e.g. 2026-11-01)")
    args = ap.parse_args()
    OUT_DIR = Path(args.out)
    if args.check_targets:
        import sys
        for _stream in (sys.stdout, sys.stderr):    # a console without the goal signs
            if hasattr(_stream, "reconfigure"):
                _stream.reconfigure(errors="replace")
        try:
            _code = run_check_targets(args.log, fail_on=args.fail_on,
                                      json_path=args.json, since=args.since)
        except Exception as exc:
            print(f"[targets] error: {exc}", file=sys.stderr)
            sys.exit(2)
        sys.exit(_code)
    if args.json or args.since or args.fail_on != "breach":
        ap.error("--fail-on, --json and --since need --check-targets")
    run(args.log)'''


def _main(include_dashboards: bool = False) -> str:
    if include_dashboards:
        return _MAIN_WITH_TARGETS
    return (
        'if __name__ == "__main__":\n'
        "    import argparse\n"
        "    ap = argparse.ArgumentParser(\n"
        '        description="Reproduce this pm4py-ucm analysis.")\n'
        '    ap.add_argument("log", nargs="?", default=DEFAULT_LOG,\n'
        '                    help="path to the event log '
        '(default: %(default)s)")\n'
        '    ap.add_argument("--out", default=str(OUT_DIR),\n'
        '                    help="output directory (default: %(default)s)")\n'
        "    args = ap.parse_args()\n"
        "    OUT_DIR = Path(args.out)\n"
        "    run(args.log)"
    )


# ---------------------------------------------------------------------------
# Assembly.
# ---------------------------------------------------------------------------

def _helpers(names: Optional[ApprovedNames]) -> str:
    code = _HELPERS.rstrip("\n")
    return code if names is None else code + "\n\n\n" + _approved_fn(names)


def _numbered(doc: ProjectDoc, names: Optional[ApprovedNames]) -> ProjectDoc:
    """``doc`` with the columns of its table by their numbers."""
    if names is None:
        return doc
    return replace(doc, log=replace(
        doc.log, csv_columns=list(names.columns) if names.columns else None))


def _blocks(
    doc: ProjectDoc,
    out_dir: str,
    include_scenarios: bool,
    include_family: bool,
    include_dashboards: bool = False,
    comparison: bool = False,
    describe_case_ids: bool = True,
    approved_names: Optional[ApprovedNames] = None,
) -> List[Tuple[str, str]]:
    """Ordered ``(label, code)`` blocks for the pipeline. ``label`` drives the
    notebook's per-cell markdown; the script just concatenates the code."""
    cfg = _resolved_config(doc)
    dashboards = _project_dashboards(doc) if include_dashboards else []
    blocks: List[Tuple[str, str]] = [
        ("header", _header(doc)),
        ("imports", _imports()),
        ("config", _config(doc, cfg, out_dir, include_scenarios,
                           include_family, include_dashboards, dashboards)),
        ("helpers", _helpers(approved_names)),
        ("model", _model_fn()),
        ("handover", _handover_fn()),
        ("authorisation", _AUTHORISATION_FN),
    ]
    if include_scenarios:
        blocks.append(("scenarios", _scenarios_fn(describe_case_ids)))
        if comparison:
            blocks.append(("comparison", _COMPARISON_FN))
        blocks.append(("simulation", _simulation_fn()))
    if include_family:
        blocks.append(("family", _family_fn()))
    if include_dashboards:
        blocks.append(("dashboards", _dashboards_fn()))
        blocks.append(("targets", _CHECK_TARGETS_FN))
    blocks.append(("run", _run_fn(include_scenarios, include_family,
                                  include_dashboards, comparison)))
    blocks.append(("main", _main(include_dashboards)))
    return blocks


def _wants_family(doc: ProjectDoc, include_family: Optional[bool]) -> bool:
    if include_family is not None:
        return include_family
    return bool(_resolved_config(doc).get("family_attrs"))


def _project_registry(doc: ProjectDoc) -> Dict[str, Any]:
    """The project's dashboard registry, unwrapped (``{}`` when none)."""
    return dict(unwrap_registry(getattr(doc, "dashboards", None)) or {})


def _registry_palette(doc: ProjectDoc) -> Optional[str]:
    """The reader's palette the project saved, or ``None``."""
    pal = _project_registry(doc).get("palette")
    return pal if isinstance(pal, str) and pal else None


def _project_dashboards(doc: ProjectDoc) -> List[Dict[str, Any]]:
    """The list of ``{id, name, specs, filters}`` dashboards a project carries
    (unwrapped from the versioned envelope), or ``[]``."""
    reg = unwrap_registry(getattr(doc, "dashboards", None))
    return list((reg or {}).get("dashboards") or [])


def _wants_dashboards(doc: ProjectDoc, include_dashboards: Optional[bool]) -> bool:
    if include_dashboards is not None:
        return include_dashboards
    return bool(_project_dashboards(doc))


def _with_comparison(doc: ProjectDoc, comparison: bool,
                     include_scenarios: bool) -> bool:
    """Whether the scenarios are included; a comparison needs its pair."""
    if not comparison:
        return include_scenarios
    cfg = _resolved_config(doc)
    if (cfg["simulation_mode"] != "compare" or not cfg["simulation_a"]
            or not cfg["simulation_b"]):
        raise ValueError("a comparison needs simulation_mode 'compare' and "
                         "both simulation_a and simulation_b")
    return True


def generate_script(
    doc: ProjectDoc,
    *,
    out_dir: str = "pm4py_ucm_output",
    include_scenarios: bool = False,
    include_family: Optional[bool] = None,
    include_dashboards: Optional[bool] = None,
    comparison: bool = False,
    describe_case_ids: bool = True,
    approved_names: Optional[ApprovedNames] = None,
) -> str:
    """Emit a runnable ``.py`` pipeline for ``doc``.

    ``include_family`` / ``include_dashboards`` default to auto — on when the
    session picked family attributes / carries saved dashboards. ``include_
    scenarios`` is opt-in (a scenario re-mine is costly and a session carries
    scenario settings even when the user never used the view). The result always
    ends with a trailing newline.

    ``comparison`` makes the script stand for one comparison: the durations of
    ``simulation_a`` and ``simulation_b`` beside their steps, and an error if
    either is not found (it includes the scenarios). ``describe_case_ids=False``
    keeps case ids out of the scenarios' descriptions. ``approved_names`` makes
    the program read the log under its approved names.
    """
    include_scenarios = _with_comparison(doc, comparison, include_scenarios)
    inc_family = _wants_family(doc, include_family)
    inc_dash = _wants_dashboards(doc, include_dashboards)
    blocks = _blocks(_numbered(doc, approved_names), out_dir,
                     include_scenarios, inc_family, inc_dash,
                     comparison, describe_case_ids, approved_names)
    return "\n\n\n".join(code for _, code in blocks) + "\n"


def _nb_md(text: str) -> Dict[str, Any]:
    return {"cell_type": "markdown", "metadata": {},
            "source": text.splitlines(keepends=True) or [""]}


def _nb_code(text: str) -> Dict[str, Any]:
    return {"cell_type": "code", "metadata": {}, "execution_count": None,
            "outputs": [], "source": text.splitlines(keepends=True) or [""]}


def _nb_with_ids(cells: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Give every cell the ``id`` that nbformat 4.5 requires.

    Jupyter tolerates the omission today — it patches a missing id in and
    warns — but the warning says it will become a hard error, and a
    notebook that declares 4.5 without ids is malformed by its own
    declaration. The ids are positional rather than random so that
    generating the same project twice yields byte-identical notebooks,
    which the determinism guarantee depends on.
    """
    return [dict(cell, id=f"cell-{i}") for i, cell in enumerate(cells)]


def generate_notebook(
    doc: ProjectDoc,
    *,
    out_dir: str = "pm4py_ucm_output",
    include_scenarios: bool = False,
    include_family: Optional[bool] = None,
    include_dashboards: Optional[bool] = None,
    comparison: bool = False,
    describe_case_ids: bool = True,
    approved_names: Optional[ApprovedNames] = None,
) -> str:
    """Emit the pipeline as a Jupyter ``.ipynb`` (JSON string), laid out as a
    **tutorial**: each stage's function is defined and then immediately invoked,
    with the intermediate result shown inline (the loaded log, the case counts,
    the mined model image, the variants, the family grid), not just written to
    the output folder. Built as nbformat-4 JSON by hand (no ``nbformat`` dep).
    ``comparison`` and ``describe_case_ids`` are those of
    :func:`generate_script`.
    """
    include_scenarios = _with_comparison(doc, comparison, include_scenarios)
    cfg = _resolved_config(doc)
    inc_family = _wants_family(doc, include_family)
    inc_dash = _wants_dashboards(doc, include_dashboards)
    dashboards = _project_dashboards(doc) if inc_dash else []
    doc = _numbered(doc, approved_names)
    log = doc.log

    cells: List[Dict[str, Any]] = [
        _nb_md(
            f"# Reproducible pm4py-ucm pipeline\n\n"
            f"Generated from a saved project session — a faithful, "
            f"deterministic replay of the GUI configuration on "
            f"**{_doc_safe(log.name)}**. Run the cells top to bottom: each step "
            f"defines its function, runs it, and shows the result inline while "
            f"also writing the artifact to the output folder."),
        _nb_md("## Imports"),
        _nb_code(_imports()
                 + "\nfrom IPython.display import Image, SVG  # inline previews"
                 + "\n\n\n"
                 + "def preview(stem):\n"
                 '    """Show OUT_DIR/<stem>.svg inline (crisp, scalable) when '
                 "it exists,\n"
                 "    else the .png, else None. The artifacts are written "
                 'either way."""\n'
                 '    svg = OUT_DIR / f"{stem}.svg"\n'
                 "    if svg.exists():\n"
                 "        return SVG(filename=str(svg))\n"
                 '    png = OUT_DIR / f"{stem}.png"\n'
                 "    return Image(filename=str(png)) if png.exists() "
                 "else None"),
        _nb_md("## Configuration\n\nEverything the session captured — edit any "
               "of these to adapt the pipeline."),
        _nb_code(_config(doc, cfg, out_dir, include_scenarios, inc_family,
                         inc_dash, dashboards)),
        _nb_md("## Helpers\n\nLog loading, the pre-mining transform (rename + "
               "filters), the resource parameters and the heat-map render "
               "settings — defined once, used by the steps below."),
        _nb_code(_helpers(approved_names)),
        _nb_md("## 1 · Load the event log"),
        _nb_code(
            "OUT_DIR.mkdir(parents=True, exist_ok=True)\n"
            "quality = []\n"
            "log = read_log(DEFAULT_LOG, report=quality)\n"
            "print(f\"Loaded {log['case:concept:name'].nunique():,} cases, \"\n"
            "      f\"{len(log):,} events.\")\n"
            "print(pm4py_ucm.format_data_quality(quality))\n"
            "log.head()"),
        _nb_md("## 2 · Apply the pre-mining transform\n\nActivity renaming and "
               "the log filters, exactly as configured (a no-op when the "
               "session had none)."),
        _nb_code(
            "log = apply_log_filters(log, FILTER_SPEC)\n"
            "print(f\"After the transform: "
            "{log['case:concept:name'].nunique():,} cases, \"\n"
            "      f\"{len(log):,} events.\")"),
        _nb_md("## 2b · What this log would show a recipient\n\nEvery "
               "column with its treatment, and what could still point to a "
               "person. Writes `export_check.csv`; changes nothing. Runs "
               "only when the session pseudonymised the log."),
        _nb_code("report = write_export_check(log)\n"
                 "report.columns if report is not None else None"),
        _nb_md("## 3 · Mine and export the UCM\n\nInductive miner → process "
               "tree → UCM, with performers and the performance overlay. Writes "
               "`model.jucm` and `model.png`."),
        _nb_code(_model_fn() + "\n\nucm = run_model(log)"),
        _nb_md("The mined model, previewed inline (SVG when available):"),
        _nb_code('preview("model") or ucm'),
        _nb_md("## 3b · Hand-over of work\n\nWho hands work to whom, how "
               "often and with what delay, counted along the model the way "
               "the Model view did (self hand-offs folded into the performer). "
               "Writes `handover.svg` and `handover.csv`; skipped when the "
               "session never mined it."),
        _nb_code(_handover_fn() + "\n\nhandover = run_handover(log)"),
        _nb_md("The network — hover a performer or an edge for its numbers:"),
        _nb_code('preview("handover")'),
        _nb_md("## 3c · Authorisation check\n\nEach event against the "
               "permissions the session set (who may perform each "
               "activity). Writes `authorisation_violations.csv` and "
               "`authorisation_by_activity.csv`; skipped without "
               "permissions."),
        _nb_code(_AUTHORISATION_FN
                 + "\n\nauthorisation = run_authorisation(log)\n"
                   "authorisation.by_activity if authorisation is not None "
                   "else None"),
    ]
    if include_scenarios:
        cells += [
            _nb_md("## 4 · Scenario synthesis\n\nOne executable `ScenarioDef` "
                   "per behavioural variant. Writes `scenarios.jucm` and the "
                   "variant CSVs."),
            _nb_code(_scenarios_fn(describe_case_ids)
                     + "\n\nucm_s, clustering = run_scenarios(log)"),
            _nb_md("The behavioural variants that drive the scenarios:"),
            _nb_code('pd.read_csv(OUT_DIR / "variants.csv").head(10)'),
        ]
        if comparison:
            cells += [
                _nb_md("### The comparison\n\nThe cases, the durations and the "
                       "steps of the two scenarios compared. A longer duration "
                       "is not explained by an extra step: the cases can "
                       "differ in other ways."),
                _nb_code(_COMPARISON_FN + "\n\ncomparison = "
                         "run_comparison(ucm_s, clustering, log)\ncomparison"),
            ]
        cells += [
            _nb_md("### Simulation\n\nRun those scenarios on the "
                   "model the way jUCMNav does, and paint what they walked — "
                   "either the **coverage** of the selected scenarios or an "
                   "**A vs B** partition, whichever the session had. Writes "
                   "`simulation.svg` and a summary CSV."),
            _nb_code(_simulation_fn()
                     + "\n\nsimulation = run_simulation(ucm_s, clustering, log)"),
            _nb_md("The highlighted model — hover any element for its detail:"),
            _nb_code('preview("simulation")'),
        ]
    if inc_family:
        cells += [
            _nb_md("## 5 · Model family\n\nOne model per attribute combination, "
                   "the dynamic-stub umbrella, and the statistics report. "
                   "Writes `family.zip`, `family_umbrella.jucm`, "
                   "`family_grid.png` and `family_report.html`."),
            _nb_code(_family_fn()
                     + "\n\nfamily = run_family(log) if FAMILY_ATTRS else None"),
            _nb_md("The family grid — one mined model per combination "
                   "(SVG when available):"),
            _nb_code('preview("family_grid")'),
        ]
    if inc_dash:
        cells += [
            _nb_md("## 6 · Dashboards\n\nAll saved dashboards in **one** "
                   "self-contained interactive HTML file over the same filtered "
                   "log — a header switcher moves between them."),
            _nb_code(_dashboards_fn() + "\n\ntable = run_dashboards(log, ucm)"),
            _nb_md("The dashboards, live and interactive (also openable "
                   "standalone in any browser):"),
            _nb_code("from IPython.display import IFrame\n"
                     'IFrame(str(OUT_DIR / "dashboards.html"), '
                     'width="100%", height=600)'),
        ]
    cells.append(_nb_md(f"---\nDone — every artifact is under `{out_dir}/`."))

    nb = {
        "cells": _nb_with_ids(cells),
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3", "language": "python",
                "name": "python3",
            },
            "language_info": {"name": "python"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    return json.dumps(nb, indent=1, ensure_ascii=False) + "\n"
