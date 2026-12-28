"""What the tools compute, from a project to its answers (without MCP).

The figures are the library's; this module picks what an answer says of them.
"""
from __future__ import annotations

import os
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ..project import compute
from . import answers as A
from .answers import money, seconds
from .jobs import step
from .store import ModelData, Project, Result

#: Fewer cases than this share a value: the value is not shown.
MIN_SHARED = 5
MAX_ACTIVITIES, MAX_ATTRIBUTES, MAX_VALUES = 50, 30, 20


def analysed(project: Project, config: Mapping[str, Any]) -> Any:
    step("filtering the log")
    return compute.analysed_log(project.log, config)


def clock_of(config: Mapping[str, Any]) -> str:
    return "working" if (config["clock"] == "working"
                         and config["business_calendar"]) else "wall"


def _progress(message: str) -> Any:
    """The library's ``progress_callback``, as steps of the job."""
    def callback(*args: Any) -> None:
        numbers = [a for a in args if isinstance(a, (int, float))]
        done, total = (numbers + [0, 0])[:2]
        step(message, int(done), int(total))
    return callback


def mine(project: Project, config: Mapping[str, Any],
         engine: Mapping[str, str]) -> Tuple[Any, Any]:
    """``(AnalysedLog, MinedTree)``."""
    ready = analysed(project, config)
    step("mining the model")
    # The miner is named, so that the one recorded is the one that runs.
    return ready, compute.mine_tree(ready.log, config, miner=engine["used"])


def jucm_bytes(ucm: Any) -> bytes:
    import pm4py_ucm
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "model.jucm")
        pm4py_ucm.write_ucm(ucm, path)
        with open(path, "rb") as fh:
            return fh.read()


def synthesize(project: Project, config: Mapping[str, Any],
               engine: Mapping[str, str]) -> ModelData:
    """The model, its scenarios, their runs and their durations."""
    import pm4py_ucm

    from ..algo.cost import scenario_cases
    from ..algo.scenario_evidence import scenario_durations
    ready, mined = mine(project, config, engine)
    step("replaying the cases")
    ucm, clustering = compute.scenarios(
        mined, config, progress=_progress("replaying the cases"))
    if not clustering.variants:
        return ModelData(ucm, clustering, {}, {}, b"", engine, ready, mined)
    step("running the scenarios")
    runs = {r.scenario: r for r in pm4py_ucm.traverse_all(ucm)}
    durations = scenario_durations(scenario_cases(ucm, clustering), mined.log,
                                   calendar=ready.calendar)
    return ModelData(ucm, clustering, runs, durations, jucm_bytes(ucm),
                     engine, ready, mined)


def discover(project: Project, config: Mapping[str, Any],
             engine: Mapping[str, str]) -> ModelData:
    if config["split_attribute"]:
        ready = analysed(project, config)
        step("mining one model per value")
        split = compute.split_model(ready, config)
        return ModelData(split.ucm, None, {}, {}, jucm_bytes(split.ucm),
                         engine, ready, split.mined, split=split)
    ready, mined = mine(project, config, engine)
    ucm = compute.model(mined, config)
    return ModelData(ucm, None, {}, {}, jucm_bytes(ucm), engine, ready, mined)


def replayed(model: ModelData) -> Any:
    """The replay of the log on the tree, computed once."""
    from ..algo.traversal import compute_traversal_stats
    if "whole" not in model.replay:
        step("replaying the cases")
        model.replay["whole"] = compute_traversal_stats(
            model.mined.tree, model.mined.log)
    return model.replay["whole"]


def model_figures(model: ModelData) -> Dict[str, Any]:
    from ..objects.ucm.obj import UCM
    if model.split is not None:
        step("replaying the cases")
        fit = model.split.fit()
    else:
        stats = replayed(model)
        fit = {k: getattr(stats, k) for k in (
            "total_cases", "fitting_cases", "unexplained_cases")}
    names, choices, blocks = set(), 0, 0
    for m in model.ucm.maps:
        for n in m.nodes:
            if isinstance(n, UCM.RespRef):
                names.add(n.resp_def.name if n.resp_def else n.name)
            choices += isinstance(n, UCM.OrFork)
            blocks += isinstance(n, UCM.AndFork)
    log = model.mined.log
    return {"maps": len(model.ucm.maps), "activities_in_model": len(names),
            "activities_left_out": sorted(
                set(log["concept:name"].astype(str).unique()) - names),
            "choices": choices, "parallel_blocks": blocks,
            "cases": fit["total_cases"],
            "cases_fitting": fit["fitting_cases"],
            "cases_not_judged": fit["unexplained_cases"],
            "infrequent_paths_removed": model.mined.pruned}


# -- names of performers ----------------------------------------------------

def performer_attribute(config: Mapping[str, Any], log: Any) -> Optional[str]:
    """The first of the project's performer columns that the log has."""
    from ..util.names import attribute_names
    for name in attribute_names(config["resource_attribute"] or ""):
        if name in log.columns and log[name].notna().any():
            return name
    return None


class Performers:
    """Names people as the options of the server allow: a role as it is, any
    other performer as *Resource 1* (the busiest), *Resource 2*... A number
    is one person, whichever column names them: those of the project's
    performer columns come first, in the order of these."""

    def __init__(self, log: Any, config: Mapping[str, Any],
                 show: bool) -> None:
        from ..project.privacy import privacy_of
        from ..util.names import attribute_names
        self._log, self._show = log, show
        privacy = dict(privacy_of(config["filter_spec"]) or ())
        #: Columns whose values are pseudonyms already.
        self._masked = {c for c, how in dict(
            privacy.get("attributes") or ()).items() if how != "keep"}
        if privacy.get("resources", bool(privacy)):
            self._masked.add("org:resource")
        self._order = [*attribute_names(config["resource_attribute"] or ""),
                       "org:resource", "org:group"]
        self._columns = set(self._order)
        rates = (config["cost_model"] or {}).get("resource_column")
        if rates:
            self._order.append(rates)
            self._columns.add(rates)
        self._columns.discard("org:role")
        self._numbers: Optional[Dict[str, int]] = None

    def hidden(self, attribute: str) -> bool:
        """Whether the values of this column are names to keep in."""
        return not self._show and attribute not in self._masked and (
            attribute in self._columns
            or attribute.removeprefix("case:") in self._columns)

    def hides_any(self) -> bool:
        """Whether the log has a column of names to keep in."""
        return any(self.hidden(c) and self._log[c].notna().any()
                   for c in map(str, self._log.columns) if c in self._log)

    def name(self, attribute: str, value: Any) -> str:
        from ..util.names import name_key
        if not self.hidden(attribute):
            return str(value)
        if self._numbers is None:
            self._numbers = {}
            here = set(map(str, self._log.columns))
            for col in dict.fromkeys(
                    c for name in self._order for c in (name, f"case:{name}")
                    if c in here and self.hidden(c)):
                held = self._log[col].map(name_key).dropna().value_counts()
                for n in sorted(held.index, key=lambda n: (-held[n], n)):
                    self._numbers.setdefault(n, len(self._numbers) + 1)
        n = self._numbers.get(name_key(value) or "")
        return f"Resource {n}" if n else "a performer"


# -- the log ----------------------------------------------------------------

#: Fewer cases than this hold a number: its distribution is not shown.
MIN_MEASURED = 20


def _spread(column: str, values: Any, cases: Any) -> List[Optional[float]]:
    """The 5th, 50th and 95th percentiles, to two significant digits: what a
    measurement is like. Each case counts once, with the median of its own, so
    that one measured a thousand times does not decide. ``cases`` is the case
    of each value.

    Nothing for a few cases, for a code of two values, nor for what looks like
    a number that names (an id, an account, a telephone). That is a guess from
    the name and the values: it does not make a log anonymous."""
    import re

    import numpy as np
    import pandas as pd
    nothing: List[Optional[float]] = [None, None, None]
    if cases.nunique() < MIN_MEASURED or pd.api.types.is_bool_dtype(values):
        return nothing
    numbers = pd.to_numeric(values, errors="coerce").astype(float)
    if not np.isfinite(numbers).all() or numbers.nunique() <= 2:
        return nothing
    words = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])",
                       column.removeprefix("case:"))
    if {w.lower() for w in words} & {
            "id", "ids", "identifier", "number", "no", "nr", "num", "code",
            "account", "phone", "telephone", "zip", "postal", "postcode",
            "ssn", "mrn", "nas", "sin", "nss", "index", "key", "ref",
            "reference", "badge", "dossier", "matricule", "tel"}:
        return nothing
    if (numbers == numbers.round()).all() and numbers.median() >= 1000:
        return nothing
    each = numbers.groupby(cases).median()
    return [float(f"{q:.2g}") for q in each.quantile([0.05, 0.5, 0.95])]


def _other_columns(log: Any, known: Any, names: "Performers", masked: bool,
                   clip: Any) -> List[A.OtherColumn]:
    """The columns that say nothing when a case begins: events hold them, once
    or several times. ``known``: the attributes that a first event gives.
    ``masked``: the log is pseudonymised, and no number of it is described."""
    case, act = log["case:concept:name"], log["concept:name"]
    rows = []
    for col in log.columns:
        plain = str(col)
        if (plain in _STANDARD or plain.startswith("@@") or plain in known
                or plain.removeprefix("case:") in known):
            continue
        held = log[col].notna() & (log[col].astype(str).str.strip() != "")
        values = log.loc[held, col]
        if values.empty:
            rows.append(A.OtherColumn(
                column=clip(plain), changes_within_cases=False,
                events_with_a_value=0, cases_with_a_value=0,
                distinct_values=0, p5=None))
            continue
        text = values.astype(str)
        per_case = text.groupby(case[held]).nunique()
        p5, median, p95 = (
            (None, None, None) if masked or names.hidden(plain)
            else _spread(plain, values, case[held]))
        where = act[held].value_counts()
        rows.append(A.OtherColumn(
            column=clip(plain), changes_within_cases=bool(
                (per_case > 1).any()),
            events_with_a_value=int(held.sum()),
            cases_with_a_value=len(per_case),
            distinct_values=int(text.nunique()),
            p5=p5, median=median, p95=p95,
            recorded_with=[] if held.all() else [
                f"{clip(a)} ({n})" for a, n in where[:3].items()]))
    return rows


#: Described elsewhere in the answer.
_STANDARD = {"case:concept:name", "concept:name", "time:timestamp",
             "start_timestamp", "org:role", "org:resource", "org:group"}


def _order_notes(log: Any, attributes: Any, clip: Any) -> List[str]:
    """What the timestamps and the columns do not let one conclude."""
    import pandas as pd
    out = []
    # On the clock of the log, where that is one: midnight is local.
    ts = log["time:timestamp"]
    if not pd.api.types.is_datetime64_any_dtype(ts):
        ts = pd.to_datetime(ts, utc=True, errors="coerce")
    zone = " (UTC)" if str(getattr(ts.dt, "tz", "")) == "UTC" else ""
    tied = pd.DataFrame({"c": log["case:concept:name"], "t": ts}
                        )[ts.notna()].duplicated(keep=False)
    if tied.any():
        cases = log.loc[tied.index[tied], "case:concept:name"].nunique()
        out.append(f"{int(tied.sum()):,} events in {cases:,} cases have the "
                   f"same time as another event of their case: these times "
                   f"alone do not say which came first, and the order kept "
                   f"is that of the file.")
    timed = ts.dropna()
    if len(timed):
        for name, whole, maybe in (
                (f"midnight exactly{zone}", timed == timed.dt.normalize(),
                 "only a date"),
                ("a whole minute", timed == timed.dt.floor("min"),
                 "rounded")):
            share = float(whole.mean())
            # By chance, one time in 60 is a whole minute.
            if share >= 0.05:
                out.append(f"{share:.0%} of the times are {name}: "
                           f"they may be {maybe}.")
                break
    acts = set(log["concept:name"].astype(str))
    both = [clip(c) for c in map(str, log.columns)
            if c.removeprefix("case:") in acts]
    if both:
        out.append(f"{', '.join(both[:8])}: the name of an activity and of a "
                   f"column. The column holds a value, the activity is the "
                   f"event.")
    # A number for each sequence, or a kind of case that decides the route:
    # the log does not tell one from the other.
    if attributes is not None and len(attributes):
        routes = log.groupby("case:concept:name", sort=False)[
            "concept:name"].agg(tuple)
        for col in attributes.columns:
            values = attributes[col].dropna().astype(str)
            if values.nunique() < 10 or len(values) < len(routes):
                continue
            pairs = pd.DataFrame({"v": values, "r": routes}).drop_duplicates()
            if len(pairs) == values.nunique() == routes.nunique():
                out.append(f"{clip(col)} has one value for each distinct "
                           f"sequence of activities in the cases analysed. A "
                           f"tool may have made it from them, or it may be a "
                           f"kind of case that decides the route: ask before "
                           f"using it to explain anything.")
    return out


def describe(project: Project, config: Mapping[str, Any], show: bool,
             clip: Any) -> A.LogDescription:
    import warnings

    import pandas as pd

    from ..algo.cohorts import value_ref
    from ..algo.complexity import profile_log
    from ..algo.discovery.families.partition import (
        detect_case_attributes, one_spelling)
    from ..algo.performance import compute_performance_stats
    from ..project.privacy import privacy_of
    from ..util.data_quality import data_quality_report
    from ..util.timing import case_durations
    ready = analysed(project, config)
    log = ready.log
    step("describing the log")
    stats = compute_performance_stats(log, resource_attribute=False)
    lasting = case_durations(log, calendar=ready.calendar).dropna()
    ends = pd.to_datetime(log["time:timestamp"], utc=True, errors="coerce")
    ranked = sorted(stats.activity.items(),
                    key=lambda kv: (-kv[1]["frequency"], kv[0]))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        specs, raw = detect_case_attributes(log, single_values=True)
        at_first, _ = detect_case_attributes(log, late_values=False)
    names, attributes = Performers(log, config, show), []
    for s in list(specs.values()):
        if s.source_name.startswith("@@") or raw is None:
            continue
        written = raw[s.source_name].dropna().astype(str)
        values = one_spelling(raw[s.source_name], s.type).dropna()
        counts = values.astype(str).value_counts()
        attributes.append(A.AttributeRow(
            attribute=clip(s.source_name), kind=str(s.type),
            distinct_values=int(values.nunique()),
            cases_with_a_value=len(values),
            frequent_values=[] if names.hidden(s.source_name) else [
                A.ValueRow(value=clip(v), cases=int(n), value_ref=(
                    "" if clip(v) == v else value_ref(
                        values.index[values.astype(str) == v])),
                    also_written=[clip(w) for w in sorted(set(
                        written[values.astype(str) == v]) - {v})][:5])
                for v, n in counts.items() if n >= MIN_SHARED][:8]))
    notes = data_quality_report(log, performer=config["resource_attribute"]
                                or None)
    return A.LogDescription(
        project=project.id, revision=project.revision,
        cases=stats.total_cases, events=stats.n_events,
        distinct_sequences=profile_log(log).seq_variants,
        first_event_utc=str(ends.min())[:19] if ends.notna().any() else None,
        last_event_utc=str(ends.max())[:19] if ends.notna().any() else None,
        median_case_seconds=seconds(lasting.median())
        if len(lasting) else None,
        p90_case_seconds=seconds(lasting.quantile(0.9))
        if len(lasting) else None,
        clock=clock_of(config),
        has_start_times=any("total_time" in e
                            for e in stats.activity.values()),
        cost_columns=[clip(c) for c in ready.cost_columns],
        performers={c: int(log[c].nunique())
                    for c in ("org:role", "org:resource", "org:group")
                    if c in log.columns and log[c].notna().any()},
        activities=[A.ActivityRow(
            activity=clip(a), events=int(e["frequency"]),
            cases=int(e["case_coverage"]),
            starts_cases=stats.start_activities.get(a, 0),
            ends_cases=stats.end_activities.get(a, 0))
            for a, e in ranked[:MAX_ACTIVITIES]],
        activities_not_shown=max(0, len(ranked) - MAX_ACTIVITIES),
        attributes=attributes[:MAX_ATTRIBUTES],
        other_columns=_other_columns(
            log, {s.source_name.removeprefix("case:")
                  for s in at_first.values()}, names,
            bool(privacy_of(config["filter_spec"])), clip)[:MAX_ATTRIBUTES],
        quality_notes=[clip(n.message, 400) for n in notes]
        + _order_notes(log, raw, clip))


# -- where and why ----------------------------------------------------------

WAITS_OVERLAP = (
    "Totals over all the cases. A wait is the time between two steps that "
    "follow each other in the log, which does not show that the second needed "
    "the first; steps done in parallel do too, and removing a wait may then "
    "gain nothing. A large total is a place to look at, not a cause nor a "
    "saving.")


def hotspots(source: str, log: Any, ready: Any, config: Mapping[str, Any],
             model: Optional[ModelData], replay: Any, names: Performers,
             top: int, clip: Any) -> A.HotspotsAnswer:
    from ..algo.hotspots import find_hotspots
    who = performer_attribute(config, log)
    got = find_hotspots(
        log, ucm=model.ucm if model else None,
        tree=model.mined.tree if model else None,
        traversal=replay,
        cost_columns=list(ready.cost_columns) or None,
        resource_attribute=who, calendar=ready.calendar)
    measures = []
    for r in got.rankings.values():
        people = r.measure in ("handover_delay", "performer_time")
        unit = (config["currency"] or "in the currency of the log"
                if r.unit == "cost" else r.unit)
        measures.append(A.Measure(
            measure=r.measure, unit=unit, missing=r.missing,
            total=None if r.missing else round(r.total, 2),
            places=[A.HotSpot(
                place=" -> ".join(clip(names.name(who, n) if people and who
                                       else n) for n in p.name),
                total=round(p.value, 2), share_of_total=round(p.share, 4),
                occurrences=p.occurrences, cases=p.cases,
                median=money(p.median), p90=money(p.p90),
                repeating_cases=p.repeating_cases,
                overlapping=p.overlaps, element_ids=list(p.elements))
                for p in r.places[:top]],
            places_not_shown=max(0, len(r.places) - top)))
    reading = WAITS_OVERLAP
    if not got.interval:
        reading += (" The log has no start times: a wait includes the work of "
                    "the step that follows.")
    late, target = None, config["target"] or {}
    if target.get("hours") is not None:
        from ..algo.hotspots import find_late_places
        at = find_late_places(
            log, 3600.0 * target["hours"],
            final_activities=target.get("final_activities") or (),
            calendar=ready.calendar)
        late = A.LateCases(
            target_hours=target["hours"], finished=at.finished, late=at.late,
            unfinished=at.unfinished,
            unfinished_and_already_late=at.unfinished_late,
            places=[A.LatePlace(place=" -> ".join(map(clip, name)), cases=n)
                    for name, n in at.places[:top]],
            places_not_shown=max(0, len(at.places) - top))
        reading += (" late says where cases are when the deadline passes, not "
                    "where the time was lost.")
    return A.HotspotsAnswer(source=source, cases=got.cases, clock=got.clock,
                            measures=measures, late=late, reading=reading)


def waiting(source: str, log: Any, project_calendar: Any, first: str,
            second: str, names: Performers, clip: Any) -> A.WaitingAnswer:
    from ..algo.waiting import explain_waiting
    got = explain_waiting(log, first, second, calendar=project_calendar)
    reasons = []
    for r in got.reasons:
        figures: Dict[str, Any] = {}
        for k, v in r.figures.items():
            if k in ("shortest", "longest"):
                label = names.name(str(r.figures["attribute"]), v[0])
                figures[f"{k}_median"] = {"value": clip(label),
                                          "seconds": seconds(v[1])}
            else:
                figures[k] = (float(f"{v:.4g}") if isinstance(v, float)
                              else v)
        reasons.append(A.ReasonAnswer(
            reason=r.name,
            verdict=r.verdict,  # type: ignore[arg-type]
            finding=clip(r.finding, 400),
            figures=figures))
    return A.WaitingAnswer(
        source=source, from_activity=clip(first), to_activity=clip(second),
        occurrences=got.occurrences, waits=got.waits, overlaps=got.overlaps,
        cases=got.cases,
        median_seconds=seconds(got.median_s), p90_seconds=seconds(got.p90_s),
        total_seconds=seconds(got.total_s),
        includes_the_next_steps_work=not got.interval, reasons=reasons,
        to_ask=[clip(q, 400) for q in got.to_ask],
        reading="Supported means that the log shows the pattern the reason "
                "would leave, not that it is the cause: something else can "
                "leave the same one. Durations here are on the wall clock; an "
                "overlap counts as a wait of 0 in them, and is left out when "
                "looking for reasons.")


def cohorts(source: str, log: Any, ready: Any, config: Mapping[str, Any],
            sides: Any, labels: Tuple[str, str], by: Optional[str],
            clip: Any) -> A.CohortsAnswer:
    from ..algo.cohorts import compare_cohorts
    got = compare_cohorts(log, *sides, by=by,
                          cost_columns=list(ready.cost_columns) or None,
                          calendar=ready.calendar)

    def gap(g: Any) -> A.CohortGap:
        def side(s: Any) -> A.CohortSide:
            return A.CohortSide(
                cases=s.cases, median_seconds=seconds(s.median_s),
                measured_cases=s.measured, priced_cases=s.priced,
                cost_per_case=money(s.cost_per_case))
        return A.CohortGap(
            value=clip(g.value), value_ref=got.refs.get(g.value, ""),
            a=side(g.a), b=side(g.b),
            b_minus_a_median_seconds=seconds(g.b_minus_a_s),
            b_minus_a_cost_per_case=money(g.b_minus_a_cost),
            enough_cases=g.comparable)
    shown = [g for g in got.within if g.a.cases + g.b.cases >= MIN_SHARED]
    reading = ("Two groups of cases side by side. The verdict is about the "
               "values with enough cases, which may be a small part of all. "
               "A difference that persists in them is not explained by this "
               "attribute alone; another one, or something outside the log, "
               "may still explain it."
               if by else
               "Two groups of cases side by side: the difference is not the "
               "effect of what tells them apart. Compare within an attribute "
               "of the cases to see whether it persists.")
    if any(s.priced < s.cases for g in (got.overall, *got.within)
           for s in (g.a, g.b)) and ready.cost_columns:
        reading += (" Some cases have no cost in the log (priced_cases counts "
                    "the others): they count in the cost per case, which "
                    "may then be too low.")
    return A.CohortsAnswer(
        source=source, a=clip(labels[0]), b=clip(labels[1]),
        overall=gap(got.overall), within=clip(got.by),
        values=[gap(g) for g in shown[:MAX_VALUES]],
        values_not_shown=len(got.within) - len(shown[:MAX_VALUES]),
        cases_without_value=got.without_value, verdict=got.verdict,
        clock=clock_of(config), currency=config["currency"] or "",
        reading=reading)


# -- what a change would do -------------------------------------------------

_KEPT = ("Each later step keeps the delay it had after the last thing it "
         "waited for.")


def _hours(value: float) -> str:
    return f"{value / 3600:g} h"


def said_change(change: Any) -> str:
    from ..algo import estimate as E
    if isinstance(change, E.CapWait):
        return (f"the wait between {change.source} and {change.target}, when "
                f"one comes right after the other, cut to "
                f"{_hours(change.seconds)}")
    if isinstance(change, E.Faster):
        less = (f"{change.share:.0%}" if change.share
                else _hours(change.seconds))
        return f"{change.activity} takes {less} less"
    names = ", ".join(change.activities)
    if not change.times:
        return f"{names} removed"
    return f"{names} at most {change.times} time(s) in a case"


def estimate(source: str, log: Any, ready: Any, config: Mapping[str, Any],
             model: Optional[ModelData], changes: Any,
             clip: Any) -> A.EstimateAnswer:
    from ..algo import estimate as E
    target = config["target"] or {}
    hours, final = target.get("hours"), target.get("final_activities") or []
    deps = E.Dependencies.from_dict(config["dependencies"])
    got = E.estimate_change(
        log, changes, dependencies=deps,
        target_s=None if hours is None else 3600.0 * hours,
        final_activities=final, calendar=ready.calendar,
        starts_when_recorded=bool(target.get("starts_when_recorded")),
        cost_columns=list(ready.cost_columns) or None)
    tree = getattr(model.mined, "tree", None) if model else None
    proposed = E.propose_dependencies(tree) if tree is not None else {}
    removes = any(isinstance(c, E.AtMostTimes) for c in changes)

    def examples() -> List[Optional[A.EstimateExample]]:
        if model is None or model.clustering is None:
            return [None, None]
        from ..algo.cost import scenario_cases
        groups = scenario_cases(model.ucm, model.clustering)
        out: List[Optional[A.EstimateExample]] = []
        # Without a target, a gain is a gain.
        first = ([E.BECOMES_ON_TIME] if E.BECOMES_ON_TIME in got.outcomes
                 else [E.GAINS, E.STILL_LATE, E.WAS_ON_TIME])
        for wanted in (first, [E.NO_GAIN]):
            so = got.cases[got.cases["outcome"].isin(wanted)]
            # One that the change reaches says more than one it does not.
            if wanted == [E.NO_GAIN] and (so["saved_s"] > 0).any():
                so = so[so["saved_s"] > 0]
            best = max(((len(so.index.intersection(ids)), name)
                        for name, ids in groups.items()),
                       key=lambda x: x[0], default=(0, ""))
            if not best[0]:
                out.append(None)
                continue
            n, name = best
            rows = so.loc[so.index.intersection(groups[name])]
            held = rows.dropna(subset=["step"]).groupby(
                ["step", "held_by"]).size()
            step, by = held.idxmax() if len(held) else ("", "")
            out.append(A.EstimateExample(
                scenario=clip(name), cases_in_scenario=len(groups[name]),
                cases_so=n, step=clip(step), waits_for=clip(by),
                median_saved_at_the_steps_seconds=seconds(
                    rows["saved_s"].median()),
                median_saved_at_the_end_seconds=seconds(
                    rows["gain_least_s"].median())))
        return out
    gains, does_not = examples()
    ranged = E.BOUNDED in got.outcomes
    assumptions = [
        "Nothing else changes: no queue forms or empties elsewhere, no one "
        "is busier, and no quality is lost.", _KEPT,
        (f"A case is finished when it ends with one of: "
         f"{', '.join(map(clip, final))}. Of steps that end together at the "
         "last, one is enough." if final else
         "Every case counts as finished, whatever it ends with. Set "
         "final_activities in target if some are still open.")]
    if deps.confirmed_by:
        assumptions.append(f"What the steps wait for was confirmed by "
                           f"{clip(deps.confirmed_by)}, not by the log.")
    if removes:
        assumptions.append("A step removed was not needed: what it checked or "
                           "corrected does not have to be done elsewhere.")
    if got.saved_assumed:
        assumptions.append(
            f"In {got.saved_assumed} cases, what a removed step waited for is "
            "not known: the time saved at the steps counts its wait from the "
            "event before it.")
    if not got.interval:
        assumptions.append("The log has no start times: a wait here includes "
                           "the work of the step that follows.")
    reading = (
        "Arithmetic on past cases, not a forecast. Give both totals: what is "
        "saved at the steps is not what cases gain at the end. ")
    names = ", ".join(clip(a) for a, _ in got.no_start[:MAX_VALUES])
    if not got.evaluated:
        reading = ("No case could be evaluated: this says nothing for or "
                   "against the change. Tell the user why, from "
                   "cases_not_evaluated. ")
    elif ranged and got.unconfirmed:
        reading += (
            "Some or all cases have a range only. State both ends, then ask "
            "the user what the activities of to_confirm wait for, propose "
            "the model's reading if there is one, record the answer with "
            "update_settings (dependencies, with who confirmed it) and "
            "estimate again.")
    elif ranged and not got.no_start and not got.contradicted \
            and got.start_unknown:
        reading += "Some or all cases have a range only: state both ends. "
    elif ranged:
        reading += ("Some or all cases have a range only: state both ends. "
                    "No statement is missing; the log itself does not settle "
                    "these cases.")
    else:
        reading += ("Give one example that gains and one that does not, if "
                    "there are.")
    if names:
        reading += (f" The log lacks some starts of {names}, so nothing can "
                    "be checked there and those cases have a range.")
    if got.start_unknown and hours is not None:
        reading += (
            f" In {got.start_unknown} cases the first event has no start time: "
            "they began before what is recorded, so none is counted as surely "
            f"on time, and {got.maybe_late} more may have been late. If the "
            "user says that a case begins when its first event is recorded, "
            "set starts_when_recorded in target.")
    if got.circular:
        steps = ", ".join(clip(a) for a in got.circular[0][0])
        reading += (
            f" In {got.outcomes[E.CIRCULAR]} cases, steps at the same instant "
            f"are each said to wait for another ({steps}), and the log does "
            "not tell their order: ask the user which comes first.")
    if got.over_cap:
        reading += (
            f" In {got.over_cap} cases a capped wait is, or may be, longer "
            "than the cap in the end, because the step before it moves and "
            "the one after is held by something else: say so.")
    if E.ENDPOINT_REMOVED in got.outcomes:
        reading += (" Cases that the change leaves without a final activity "
                    "are not evaluated: ask the user what would then end the "
                    "case, and set final_activities in target.")
    priced = bool(removes and ready.cost_columns and got.removed)
    if priced and got.unpriced:
        reading += (f" {got.unpriced} of the {got.removed} executions removed "
                    "have no recorded cost, so no saving is given"
                    + ("." if got.cost_recorded is None else
                       f"; the others cost {money(got.cost_recorded)}."))
    if got.contradicted:
        reading += (" In the cases of not_as_stated the log shows the step "
                    "starting before what it is said to wait for: tell the "
                    "user, since the statement may need an exception.")
    return A.EstimateAnswer(
        source=source, kind=("not_evaluated" if not got.evaluated else
                             "bounds" if ranged else "estimate"),
        changes=[clip(said_change(c), 400) for c in changes],
        cases_considered="all",
        dependencies_confirmed_by=clip(deps.confirmed_by),
        cases_evaluated=got.evaluated,
        cases_not_evaluated={k: got.outcomes[k] for k in E.NOT_EVALUATED
                             if k in got.outcomes},
        cases_the_change_does_not_touch=got.untouched,
        outcomes={k: v for k, v in got.outcomes.items()
                  if k not in E.NOT_EVALUATED},
        target_hours=hours,
        late_before=got.late_before if got.evaluated else None,
        cases_without_a_start=got.start_unknown,
        cases_over_a_cap=got.over_cap,
        late_to_on_time=(A.Range(least=got.becomes_on_time[0],
                                 most=got.becomes_on_time[1])
                         if got.becomes_on_time and got.evaluated else None),
        saved_at_the_steps_seconds=(round(got.saved_s, 3) if got.evaluated
                                    else None),
        saved_at_the_end_seconds=(
            A.Range(least=seconds(got.gain_s[0]), most=seconds(got.gain_s[1]))
            if got.evaluated else None),
        median_duration_before_seconds=seconds(got.median_before_s),
        median_duration_after_seconds=A.Range(
            least=seconds(got.median_after_s[0]),
            most=seconds(got.median_after_s[1])),
        what_holds_cases=[A.HeldCases(step=clip(s), waits_for=clip(w), cases=n)
                          for s, w, n in got.held[:MAX_VALUES]],
        to_confirm=[A.ToConfirm(
            activity=clip(a), cases=n,
            proposed=[clip(p) for p in proposed.get(a, ())[:MAX_VALUES]])
            for a, n in got.unconfirmed[:MAX_ACTIVITIES]],
        not_as_stated=[A.NotAsStated(activity=clip(a), began_before=clip(b),
                                     cases=n)
                       for a, b, n in got.contradicted[:MAX_VALUES]],
        example_that_gains=gains, example_that_does_not=does_not,
        executions_removed=got.removed,
        cost_saved=money(got.cost_saved) if priced else None,
        currency=config["currency"] or "", clock=clock_of(config),
        assumptions=assumptions, reading=reading)


# -- costs and repetitions of two scenarios ---------------------------------

def observed(result: Result, a: str, b: str, clip: Any) -> Dict[str, Any]:
    """What a comparison says from the log beside the runs of the model."""
    from ..algo.cohorts import observed_repetitions
    from ..algo.cost import event_costs, scenario_cases, scenario_costs
    model = result.model
    groups = scenario_cases(model.ucm, model.clustering)
    pair = {n: groups[n] for n in (a, b)}
    log = model.mined.log
    seen = observed_repetitions(pair, log)
    rows: List[A.ObservedRepetition] = []
    for act in dict.fromkeys([*seen[a], *seen[b]]):
        ra, rb = seen[a].get(act), seen[b].get(act)
        shares = [r.repeating if r else 0.0 for r in (ra, rb)]
        if any(shares):
            rows.append(A.ObservedRepetition(
                activity=clip(act),
                executions_per_case_in_a=round(ra.per_case if ra else 0, 3),
                executions_per_case_in_b=round(rb.per_case if rb else 0, 3),
                share_of_cases_repeating_in_a=round(shares[0], 4),
                share_of_cases_repeating_in_b=round(shares[1], 4)))
    rows.sort(key=lambda r: -max(r.share_of_cases_repeating_in_a,
                                 r.share_of_cases_repeating_in_b))
    out: Dict[str, Any] = {"repetitions": rows[:20], "costs": {},
                           "unpriced": {}, "delta": None}
    cols = list(model.analysed.cost_columns)
    if cols:
        costs = scenario_costs(pair, log, cols)
        priced = event_costs(log, cols).groupby(
            log["case:concept:name"].astype(str)).count()
        for n, ids in pair.items():
            if n in costs:
                out["unpriced"][n] = sum(
                    not priced.get(str(i), 0) for i in ids)
                if out["unpriced"][n] < len(ids):
                    out["costs"][n] = costs[n]["per_case"]
        if len(out["costs"]) == 2:
            out["delta"] = out["costs"][b] - out["costs"][a]
    return out
