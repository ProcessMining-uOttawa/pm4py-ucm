"""The tools about improving a process (``docs/mcp_server.md`` §13-15): what
changed, what could, and whether a redesign keeps what it must.

As elsewhere, the library computes every figure, and an answer keeps apart
what the log shows, what follows from an assumption, and what is to be asked.
"""
from __future__ import annotations

import re
from typing import (
    TYPE_CHECKING, Annotated, Any, Dict, List, Literal, Optional, Tuple)

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from . import answers as A
from . import jobs as J
from . import server as _s
from .answers import money, seconds
from .policy import EXPORT
from .server import Group, SourceArg, StatedChange, clip, expected_errors
from .store import Result

if TYPE_CHECKING:
    from .server import _Server

#: Most rows of a list in an answer, and most periods of a series.
MAX_ROWS, MAX_PERIODS = 12, 120
#: A condition written by the synthesis to steer its scenarios: it says
#: nothing about the process.
_GENERATED = re.compile(
    r"variant_id == v\d+(?: \|\| variant_id == v\d+)*|Loop_\w+ (?:>|<=) 0")


class NamedChange(BaseModel):
    """One of the proposals to choose from."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    changes: List[StatedChange] = Field(min_length=1, max_length=10)


GroupArg = Annotated[Optional[Group], Field(
    description="Only these cases; all by default.")]


def route_of(result: Result, name: str) -> List[str]:
    """The activities of a scenario, in the order its run performs them."""
    from ..algo.scenario_evidence import is_loop_control
    from ..objects.ucm.obj import UCM
    model = result.model
    control = {n.resp_def.name if n.resp_def else n.name
               for m in model.ucm.maps for n in m.nodes
               if isinstance(n, UCM.RespRef) and is_loop_control(n)}
    return [clip(a) for a in model.traversals[name].responsibilities
            if a not in control]


def add_tools(app: MCPServer, srv: "_Server") -> None:
    _proposal_tools(app, srv)
    _observation_tools(app, srv)
    _redesign_tools(app, srv)


def _from_record(config: Dict[str, Any]) -> bool:
    return bool((config["target"] or {}).get("starts_when_recorded"))


def _statements(config: Dict[str, Any]) -> Tuple[Any, Optional[float],
                                                 List[str]]:
    """Dependencies, target in seconds and final activities."""
    from ..algo.estimate import Dependencies
    target = config["target"] or {}
    hours = target.get("hours")
    return (Dependencies.from_dict(config["dependencies"]),
            None if hours is None else 3600.0 * hours,
            target.get("final_activities") or [])


# -- proposals --------------------------------------------------------------

def _proposal_tools(app: MCPServer, srv: "_Server") -> None:

    @app.tool(annotations=_s._READ_ONLY)
    @expected_errors
    def compare_changes(
        source: SourceArg,
        proposals: Annotated[List[NamedChange], Field(
            min_length=2, max_length=6, description=(
                "The proposals to choose from, each as in "
                "estimate_change."))],
        group: GroupArg = None,
    ) -> A.ChangesComparison:
        """Compare several changes, each alone and all together, on the same
        cases.

        Says which proposal brings more cases on time (or, without the
        setting target, which one gains more time) only when that holds
        whatever is still to be confirmed. Otherwise says which statement
        decides. The costs and the risks of making a change are not in the
        log: ask the user.
        """
        from ..algo import estimate as E
        from ..algo import proposals as P
        log, ready, config, model = srv.source(source)
        log, label = _s._of_group(group, log, model)
        for p in proposals:
            for change in p.changes:
                for activity in change.activities():
                    _s._known_activity(log, activity)
        deps, target, final = _statements(srv.stated(source, config))
        tree = getattr(model.mined, "tree", None) if model else None
        J.step("applying each proposal to each case")
        try:
            got = P.compare_changes(
                log, [P.Proposal(p.name, tuple(
                    c.of_library() for c in p.changes))
                    for p in proposals],
                dependencies=deps, target_s=target,
                proposed=E.propose_dependencies(tree)
                if tree is not None else None,
                starts_when_recorded=_from_record(
                    srv.stated(source, config)),
                final_activities=final, calendar=ready.calendar,
                cost_columns=list(ready.cost_columns) or None)
        except ValueError as exc:
            raise ToolError(clip(exc, 400)) from None
        return _compared(source, label, got, proposals, deps, config)

    @app.tool(annotations=_s._WRITES)
    @expected_errors
    def export_change_picture(
        source: SourceArg,
        changes: Annotated[List[StatedChange], Field(
            min_length=1, max_length=10,
            description="As in estimate_change.")],
        group: GroupArg = None,
    ) -> A.ChangePictureAnswer:
        """Draw what a change does to a case that finishes earlier and to one
        that does not.

        Writes an SVG picture for any browser: each step before and after,
        and what holds the end. Needs confirmed dependencies, since only
        exact estimates are drawn. For people who decide on the change.
        """
        srv.policy.check(EXPORT)

        from .exports import checked_svg
        from ..algo.change_picture import draw_change_picture
        from .analysis import said_change
        log, ready, config, model = srv.source(source)
        log, label = _s._of_group(group, log, model)
        for change in changes:
            for activity in change.activities():
                _s._known_activity(log, activity)
        deps, target, final = _statements(srv.stated(source, config))
        stated = [c.of_library() for c in changes]
        says = [clip(said_change(c), 400) for c in stated]
        J.step("drawing the picture")
        try:
            got = draw_change_picture(
                log, stated, says=says + (
                    [f"Among the cases of this group: {label}."]
                    if label else []),
                dependencies=deps, target_s=target,
                starts_when_recorded=_from_record(
                    srv.stated(source, config)),
                final_activities=final, calendar=ready.calendar)
        except ValueError as exc:
            raise ToolError(clip(exc, 400)) from None
        folder, paths = _s._write(
            srv.policy, f"{source}-change",
            {"change.svg": checked_svg(
                got.svg.encode("utf-8"))})
        return A.ChangePictureAnswer(
            source=source, folder=srv.policy.told(folder),
            files=[srv.policy.told(p) for p in paths], changes=says,
            case_that_gains=_shown(got.gains),
            case_that_does_not=_shown(got.unchanged),
            note="The picture gives the times of two real cases, from "
                 "their start, without id or date. Pointing at a step "
                 "shows its times.")


    @app.tool(annotations=_s._WRITES)
    @expected_errors
    def export_decision_record(
        source: SourceArg,
        proposals: Annotated[List[NamedChange], Field(
            min_length=1, max_length=6, description=(
                "The changes to compare, each as in estimate_change."))],
        group: GroupArg = None,
        include_text: Annotated[bool, Field(description=(
            "Only if the user allows it: keep what people typed (names of "
            "proposals and rules, who confirmed, reasons, next_action) and "
            "the log's file name."))] = False,
        next_action: Annotated[str, Field(max_length=400, description=(
            "What the user will do next, in their words."))] = "",
    ) -> A.DecisionRecordAnswer:
        """Write the record of a comparison of changes, for someone who
        approves one: a page to read and a JSON file.

        It holds the cases, the target, the changes, what the steps wait
        for, the results, a case that gains and one that does not, the
        limits and the check that could still change the conclusion, each
        marked as observed, assumed, approved or unknown. No case id. Make
        it once the user has a conclusion to share.
        """
        srv.policy.check(EXPORT)

        from ..algo import estimate as E
        from ..algo import proposals as P
        from ..project import decision_record as D
        log, ready, config, model = srv.source(source)
        log, label = _s._of_group(group, log, model)
        for p in proposals:
            for change in p.changes:
                for activity in change.activities():
                    _s._known_activity(log, activity)
        stated = srv.stated(source, config)
        deps, target, final = _statements(stated)
        tree = getattr(model.mined, "tree", None) if model else None
        keep = bool(include_text) and not srv.policy.protected
        J.step("applying each proposal to each case")
        try:
            record = D.make_decision_record(
                log, [P.Proposal(p.name, tuple(
                    c.of_library() for c in p.changes)) for p in proposals],
                dependencies=deps, target_s=target,
                proposed=E.propose_dependencies(tree)
                if tree is not None else None,
                starts_when_recorded=_from_record(stated),
                final_activities=final, calendar=ready.calendar,
                route_rules=stated["route_rules"], selection=label,
                next_action=next_action, with_text=keep)
        except ValueError as exc:
            raise ToolError(clip(exc, 400)) from None
        J.step("writing the record")
        folder, paths = _s._write(srv.policy, f"{source}-record", {
            "decision-record.json": record.to_json().encode("utf-8"),
            "decision-record.html": record.to_html().encode("utf-8")})
        d = record.data
        return A.DecisionRecordAnswer(
            source=source, folder=srv.policy.told(folder),
            files=[srv.policy.told(p) for p in paths],
            conclusion=clip(d["conclusion"]["text"], 400),
            how_it_is_known=d["conclusion"]["status"],
            check_that_could_change_it=clip(d["check"]["what"], 400),
            check_made=bool(d["check"]["made"]),
            cases=d["cases"]["in_log"],
            cases_evaluated_in_every_change=d["cases"][
                "evaluated_in_every_change"],
            holds_text_typed_by_people=keep,
            note="The page opens in any browser, offline. The record says "
                 "what was known when it was made and is not changed "
                 "afterwards. Its fingerprint of the log is no "
                 "anonymisation: two records of the same events share it."
                 + ("" if keep or not include_text else
                    " The text typed by people was left out: this server "
                    "protects names."))


def _shown(s: Any) -> Optional[A.DrawnCase]:
    return None if s is None else A.DrawnCase(
        before_seconds=seconds(s.before_s), after_seconds=seconds(s.after_s),
        saved_at_its_steps_seconds=seconds(s.saved_at_steps_s),
        step=clip(s.held[0]), waits_for=clip(s.held[1]), cases_like_it=s.of,
        steps_not_drawn=s.steps_not_drawn)


def _compared(source: str, label: str, got: Any,
              proposals: List[NamedChange], deps: Any,
              config: Dict[str, Any]) -> A.ChangesComparison:
    from .analysis import clock_of, said_change
    priced = bool(config["cost_columns"] or config["cost_model"])

    def span(pair: Any) -> Any:
        return None if pair is None else A.Range(
            least=seconds(pair[0]), most=seconds(pair[1]))

    def rows(choice: Any) -> List[A.ProposalOutcome]:
        return [A.ProposalOutcome(
            proposal=clip(o.name), late_to_on_time=span(o.becomes_on_time),
            saved_at_the_end_seconds=span(o.gain_s),
            still_over_the_target_seconds=span(o.excess_after_s),
            median_duration_after_seconds=span(o.median_after_s),
            cases_it_does_not_touch=o.untouched,
            cases_where_something_else_holds_the_end=o.held,
            cases_with_a_range_only=o.ranged, executions_removed=o.removed,
            cost_saved=money(o.cost_saved) if priced else None)
            for o in choice.outcomes]
    now = got.observed
    if not got.shared:
        reading = ("No case can be evaluated in every proposal: there is "
                   "nothing to compare. Try estimate_change on each.")
    elif now.ahead:
        reading = (f"{clip(now.ahead)} is ahead on "
                   + ("cases brought on time" if got.measure == "on_time"
                      else "time gained at the end")
                   + ", whatever remains to be confirmed.")
    elif now.tied:
        reading = "The best proposals give the same. Nothing separates them."
    elif not got.unconfirmed:
        reading = ("None is ahead for sure: do not name a best one. No "
                   "statement is missing; the log does not settle it.")
    else:
        reading = ("None is ahead for sure: do not name a best one. "
                   + ("Ask the user first what the activities of "
                      "choice_hangs_on wait for: any of them can settle the "
                      "choice." if got.decides else
                      "Ask the user what the activities of to_confirm wait "
                      "for, the first one first."))
    if got.start_unknown and got.measure == "on_time":
        reading += (
            f" In {got.start_unknown} cases the first event has no start time, "
            "so whether they were late is not always known. If the user says "
            "that a case begins when its first event is recorded, set "
            "starts_when_recorded in target.")
    reading += (" Several changes together are not the sum of each alone. "
                "What each costs to make, and what it risks, is not in the "
                "log.")
    return A.ChangesComparison(
        source=source, cases_considered=label or "all", cases=got.cases,
        cases_compared=got.shared, cases_without_a_start=got.start_unknown,
        late_before=got.late_before,
        over_the_target_before_seconds=seconds(got.excess_before_s),
        median_duration_before_seconds=seconds(got.median_before_s),
        compared_on=got.measure,
        proposals={clip(p.name): [clip(said_change(c.of_library()), 400)
                                  for c in p.changes] for p in proposals},
        outcomes=rows(now), ahead=clip(now.ahead), equal=now.tied,
        if_the_model_is_right=None if got.supposed is None else
        A.SupposedChoice(outcomes=rows(got.supposed),
                         ahead=clip(got.supposed.ahead),
                         equal=got.supposed.tied),
        choice_hangs_on=[clip(a) for a in got.decides],
        to_confirm=[clip(a) for a, _n in got.unconfirmed[:MAX_ROWS]],
        dependencies_confirmed_by=clip(deps.confirmed_by),
        currency=config["currency"] or "", clock=clock_of(config),
        reading=reading)


# -- what the log shows -----------------------------------------------------

def _observation_tools(app: MCPServer, srv: "_Server") -> None:

    @app.tool(annotations=_s._READ_ONLY)
    @expected_errors
    def compare_periods(
        source: SourceArg,
        change_date: Annotated[str, Field(description=(
            "Cases that started from this date are compared with those that "
            "started before. In UTC without a time zone."))],
        since: Annotated[Optional[str], Field(description=(
            "Leave out the cases that started before this date."))] = None,
        group: GroupArg = None,
    ) -> A.PeriodsAnswer:
        """Compare the cases started before a date with those started after.

        Such as the date of a reform. Counts the cases still open for what
        they are, says which waits, work and activities changed, whether the
        cases are of the same kinds, and whether things were already moving
        before. The setting target gives how a case ends: set
        final_activities, or recent cases look shorter than they are.
        """
        from ..algo import periods as P
        log, ready, config, model = srv.source(source)
        log, label = _s._of_group(group, log, model)
        _deps, target, final = _statements(srv.stated(source, config))
        J.step("comparing the two periods")
        try:
            got = P.compare_periods(
                log, _s.date_of(change_date),
                since=_s.date_of(since) if since else None,
                target_s=target, final_activities=final,
                calendar=ready.calendar)
        except ValueError as exc:
            raise ToolError(clip(exc, 400)) from None
        return _periods(source, label, got, bool(final), config)

    @app.tool(annotations=_s._READ_ONLY)
    @expected_errors
    def screen_automation(
        source: SourceArg,
        top: Annotated[int, Field(ge=1, le=40, description=(
            "Activities listed, those with the most recorded work "
            "first."))] = 10,
    ) -> A.AutomationAnswer:
        """List what speaks for and against studying the automation of each
        activity.

        Volume, share of the recorded work, regularity of its duration,
        repetitions and predictability of what follows. There is no score.
        Put the questions of to_ask to the user: they decide more than the
        log does.
        """
        from ..algo.automation import TO_ASK, screen_automation
        from ..util.names import attribute_names
        log, ready, config, _model = srv.source(source)
        J.step("looking at each activity")
        got = screen_automation(
            log, calendar=ready.calendar,
            performer_attributes=["org:resource", *attribute_names(
                config["resource_attribute"] or "")],
            cost_columns=list(ready.cost_columns) or None)
        return _automation(source, got, top, list(TO_ASK), config)

    @app.tool(annotations=_s._READ_ONLY)
    @expected_errors
    def analyse_workload(
        source: SourceArg,
        by: Annotated[Optional[str], Field(description=(
            "A column of the log, such as org:role, or activity. By default, "
            "the roles, or else the performers of the project."))] = None,
        every: Annotated[Optional[Literal["day", "week", "month"]], Field(
            description="From the length of the log by default.")] = None,
        top: Annotated[int, Field(ge=1, le=20, description=(
            "Roles or activities listed, those with the most work waiting "
            "first."))] = 5,
    ) -> A.WorkloadAnswer:
        """Count the work that arrives, waits and is done in each period.

        Says for whom the waiting work grows, and when it was the most. Use
        it to see whether cases wait because work arrives faster than it is
        done.
        """
        from ..algo.workload import analyse_workload
        log, ready, config, _model = srv.source(source)
        column = _work_of(log, config, by)
        J.step("counting the work of each period")
        zone = (config["business_calendar"] or {}).get(
            "timezone") or "UTC"
        try:
            got = analyse_workload(log, by=column, every=every,
                                   calendar=ready.calendar, timezone=zone)
        except ValueError as exc:
            raise ToolError(clip(exc, 400)) from None
        return _workload(source, got, top, zone, config)


def _work_of(log: Any, config: Dict[str, Any], by: Optional[str]
             ) -> Optional[str]:
    from .analysis import performer_attribute
    if by == "activity":
        return None
    if by is not None:
        if by not in log.columns or by.startswith("@@") \
                or by == "case:concept:name":
            raise ToolError(f"The log has no column {clip(by)!r}. "
                            f"describe_log lists the attributes.")
        return by
    if "org:role" in log.columns and log["org:role"].notna().any():
        return "org:role"
    return performer_attribute(config, log)


def _periods(source: str, label: str, got: Any, final: bool,
             config: Dict[str, Any]) -> A.PeriodsAnswer:
    from ..algo import periods as P
    from .analysis import clock_of

    def period(p: Any) -> A.PeriodSide:
        return A.PeriodSide(
            cases=p.cases, finished=p.finished, still_open=p.open,
            median_duration_seconds=seconds(p.median_s),
            share_within_target=None if p.within_target is None
            else round(p.within_target, 4),
            cases_started_per_week=None if p.per_week is None
            else round(p.per_week, 2))
    changed = [s for s in got.steps if s.verdict not in (P.SAME, P.UNKNOWN)]
    kinds: Dict[str, Any] = {"wait": "wait", "work": "work",
                             "share": "share_of_cases"}
    steps = [A.PeriodStep(
        what=kinds[s.kind], place=" -> ".join(map(clip, s.name)),
        verdict=s.verdict, before=seconds(s.before), after=seconds(s.after),
        cases_before=s.n[0], cases_after=s.n[1],
        per_case_before_seconds=seconds(s.per_case[0]) if s.per_case else None,
        per_case_after_seconds=seconds(s.per_case[1]) if s.per_case else None)
        for s in changed[:MAX_ROWS]]
    reading = {
        P.LONGER: "Cases started since then last longer.",
        P.SHORTER: "Cases started since then are shorter.",
        P.SAME: "No clear difference in how long cases last.",
        P.UNKNOWN: "Too few cases finished on one side to say whether they "
                   "last longer or shorter: say so.",
    }[got.verdict]
    reading += (" It is a difference between two periods, not the effect of "
                "what happened on that date.")
    if got.already in (P.LONGER, P.SHORTER):
        reading += (f" Cases were already getting {got.already} before that "
                    f"date: say it with the result.")
    if got.mix:
        reading += (" The cases are not of the same kinds in the two periods "
                    "(other_kinds_of_cases): compare_cohorts within one of "
                    "these attributes, with the two periods as groups.")
    if not final:
        reading += (" Every case counts as finished, so recent cases still "
                    "open look short. Ask the user how a case ends and set "
                    "final_activities in target.")
    if got.across:
        reading += (f" {got.across} cases were open on that date: both ways "
                    "of working may have handled them.")
    if not got.interval:
        reading += (" The log has no start times: a wait includes the work of "
                    "the step that follows.")
    return A.PeriodsAnswer(
        source=source, cases_considered=label or "all",
        change_date=got.change.isoformat(), before=period(got.before),
        after=period(got.after), verdict=got.verdict,
        before_the_date=got.already, open_on_the_date=got.across,
        what_changed=steps, changes_not_shown=len(changed) - len(steps),
        places_without_clear_difference=sum(
            s.verdict == P.SAME for s in got.steps),
        places_that_cannot_be_judged=sum(
            s.verdict == P.UNKNOWN for s in got.steps),
        other_kinds_of_cases=[A.MixRow(
            attribute=clip(m.attribute), values=[A.MixValue(
                value=clip(v), share_before=round(a, 4),
                share_after=round(b, 4)) for v, a, b in m.values[:6]])
            for m in got.mix[:MAX_ROWS]],
        attributes_compared=got.attributes, clock=clock_of(config),
        reading=reading)


def _automation(source: str, got: Any, top: int, ask: List[str],
                config: Dict[str, Any]) -> A.AutomationAnswer:
    from ..algo.automation import AGAINST, FOR, MIN_EXECUTIONS, UNKNOWN
    from .analysis import clock_of

    def names(c: Any, verdict: str) -> List[str]:
        return [t.name for t in c.traits if t.verdict == verdict]
    rows = [A.AutomationRow(
        activity=clip(c.activity), executions=c.executions, cases=c.cases,
        speaks_for=names(c, FOR), speaks_against=names(c, AGAINST),
        cannot_be_judged=names(c, UNKNOWN),
        figures={t.name: round(t.value, 4) for t in c.traits
                 if t.value is not None},
        work_seconds=seconds(c.total_s),
        timed_executions=None if got.work_s is None else c.timed,
        median_work_seconds=seconds(
            c.median_s), performers=c.performers, cost=money(c.cost),
        may_be_automatic_already=c.instant)
        for c in got.candidates[:top]]
    reading = (
        "Observed traits, not advice: say what speaks for and against each, "
        "then ask. work_seconds is the recorded work of an activity: with "
        "every execution timed, the most that automating it can save at the "
        "steps, not what cases gain (estimate_change tells that). ")
    if got.untimed:
        reading += (
            f"{got.untimed} executions have no start time: their work is "
            "not known, which is not zero. Where timed_executions is below "
            "executions, call work_seconds recorded work, not all of it. "
            "The effort of an activity cannot be judged where such work "
            "could change it. ")
    if got.work_s is None:
        reading += ("The log has no start times, so the work and its "
                    "regularity are not known. ")
    return A.AutomationAnswer(
        source=source, cases=got.cases, work_seconds=seconds(got.work_s),
        executions_without_start=got.untimed,
        activities=rows, activities_not_shown=max(
            0, len(got.candidates) - top),
        too_rare=[clip(a) for a in got.rare[:MAX_ROWS]],
        too_rare_count=len(got.rare),
        what_the_figures_are={
            "volume": "executions per case of the log",
            "effort": "share of all the recorded work",
            "regularity": "spread of its duration over the median; small is "
                          "regular",
            "repetition": "share of its cases that perform it again",
            "next_step": "share of its executions followed by the most "
                         "common next step",
            "too_rare": f"fewer than {MIN_EXECUTIONS} executions"},
        to_ask=ask, currency=config["currency"] or "",
        clock=clock_of(config), reading=reading.strip())


def _workload(source: str, got: Any, top: int, zone: str,
              config: Dict[str, Any]) -> A.WorkloadAnswer:
    from ..algo.workload import GROWS, busiest_periods
    from .analysis import clock_of
    shown = got.loads[:top]
    n = len(shown[0].slices) if shown else 0
    cut = max(0, n - MAX_PERIODS)

    def day(at: Any) -> str:
        return at.date().isoformat()
    rows = [A.WorkRow(
        name=clip(x.name),
        pieces_of_work=x.events, waiting_work=x.trend,
        median_wait_seconds=seconds(x.median_wait_s),
        p90_wait_seconds=seconds(x.p90_wait_s),
        most_waiting=[A.Peak(begins=day(s.begins), waiting=s.waiting,
                             arrived=s.arrived, ended=s.ended,
                             waiting_with_start_unknown=s.waiting_untimed
                             if x.untimed else None)
                      for s in busiest_periods(x)],
        arrived=[s.arrived for s in x.slices[cut:]],
        ended=[s.ended for s in x.slices[cut:]],
        waiting_at_the_end=[s.waiting for s in x.slices[cut:]],
        start_unknown=x.untimed,
        waiting_with_start_unknown=[
            s.waiting_untimed for s in x.slices[cut:]] if x.untimed else None,
        performers=[s.performers for s in x.slices[cut:]]
        if x.slices and x.slices[0].performers is not None else None,
        not_complete_from=day(x.unsure_from) if x.unsure_from is not None
        else None) for x in shown]
    grows = [r.name for r in rows if r.waiting_work == GROWS]
    reading = ((f"Work waiting grows for {', '.join(grows)}. " if grows else
                "No waiting work clearly grows among those shown. ")
               + "The log only has work that was done: from "
                 "not_complete_from on, some of what was waiting is missing. "
                 "It does not say how many people were available, or what "
                 "else they do: do not call anyone busy or idle.")
    if not got.interval:
        reading += (" The log has no start times: waiting includes the work "
                    "itself.")
    elif any(r.start_unknown for r in rows):
        reading += (" Some work has no start time (start_unknown): it "
                    "counts as waiting until its end, though it may have "
                    "been in progress. Say so with any count of waiting "
                    "work that includes it (waiting_with_start_unknown, in "
                    "most_waiting too).")
    return A.WorkloadAnswer(
        source=source, by=clip(got.attribute) or "activity",
        every=got.every, time_zone=zone,
        periods=[day(s.begins) for s in shown[0].slices[cut:]]
        if shown else [],
        earlier_periods_not_shown=cut, rows=rows,
        rows_not_shown=max(0, len(got.loads) - top),
        work_without_value=got.without_value, clock=clock_of(config),
        reading=reading)


# -- a redesign -------------------------------------------------------------

def _redesign_tools(app: MCPServer, srv: "_Server") -> None:

    @app.tool(annotations=_s._READ_ONLY)
    @expected_errors
    def check_redesign(
        source: SourceArg,
        path: Annotated[str, Field(description=(
            "The changed model: a .jucm file saved by jUCMNav, such as one "
            "that export_files wrote and the user then edited."))],
        renamed: Annotated[Optional[Dict[str, str]], Field(description=(
            "Activities with another name in the changed model: present name "
            "to new name. Ask the user, do not guess."))] = None,
    ) -> A.RedesignAnswer:
        """Check that a changed model keeps the routes that are required, and
        allows none that is forbidden.

        The rules are the setting route_rules. Give a result as source to
        have what the present model says too. Looks at everything the paths
        allow, without evaluating the conditions of the choices: those of the
        route found are returned, to be read. Says nothing on time or cost.
        """
        file = srv.policy.input_file(path)

        from ..algo import redesign as R
        _log, _ready, config, model = srv.source(source)
        rules = ((srv.stated(source, config)["route_rules"] or {})
                 .get("rules") or [])
        if not rules:
            raise ToolError(
                "There is no rule to check. Ask the user which routes "
                "must stay possible, such as exceptions, and which must "
                "never be, then record them with update_settings "
                "(route_rules). list_scenarios with with_routes gives "
                "the routes of today.")
        changed = _read_model(srv, file)
        hidden = 0
        if srv.policy.protected:
            hidden = _number_unknown(
                changed, set(_log["concept:name"].dropna().astype(str)))
        J.step("searching the routes of the model")
        try:
            got = R.check_redesign(
                changed, [R.RouteRule.from_dict(r) for r in rules],
                present=model.ucm if model else None, renamed=renamed,
                stop=lambda: J.step("searching the routes of the model"))
        except ValueError as exc:
            raise ToolError(clip(exc, 400)) from None
        answer = _redesign(source, file.name, got, model is not None)
        return _unnamed(answer, hidden) if srv.policy.protected \
            else answer


def _read_model(srv: "_Server", file: Any) -> Any:
    from ..objects.ucm.importer.variants import jucm
    if file.suffix.lower() != ".jucm":
        raise ToolError("The changed model has to be a .jucm file.")
    if file.stat().st_size > srv.policy.max_log_bytes:
        raise ToolError("This model is larger than the server accepts.")
    J.step("reading the changed model")
    try:
        ucm = jucm.apply(str(file))
    except Exception as exc:  # noqa: BLE001 - whatever a broken file does
        raise ToolError(f"This file cannot be read as a jUCMNav model "
                        f"({type(exc).__name__}). Ask the user to save it "
                        f"again from jUCMNav.") from exc
    if not any(m.nodes for m in ucm.maps):
        raise ToolError("This model has no map with elements.")
    return ucm


def _number_unknown(ucm: Any, known: "set[str]") -> int:
    """Give a number to the activities of a changed model that the log does
    not have under these names: nobody approved what someone typed there. How
    many they are."""
    from ..algo.scenario_evidence import is_loop_control
    from ..objects.ucm.obj import UCM
    new: Dict[str, str] = {}
    done: "set[int]" = set()
    for m in ucm.maps:
        for n in m.nodes:
            if not isinstance(n, UCM.RespRef) or is_loop_control(n):
                continue
            for holder in (n, n.resp_def):
                if holder is None or id(holder) in done:
                    continue
                done.add(id(holder))
                name = str(holder.name or "")
                if name and name not in known:
                    holder.set_name(new.setdefault(
                        name, f"New activity {len(new) + 1}"))
    return len(new)


def _unnamed(answer: A.RedesignAnswer, hidden: int) -> A.RedesignAnswer:
    """The answer of a protected server, without the texts of the model."""
    rows = []
    for row in answer.rules:
        found = {what: (None if f is None else f.model_copy(update={
            "conditions_on_it": [f"{len(f.conditions_on_it)} conditions, not "
                                 f"shown"] if f.conditions_on_it else []}))
            for what, f in (("in_the_changed_model", row.in_the_changed_model),
                            ("today", row.today))}
        rows.append(row.model_copy(update=found))
    lost = len(answer.scenarios_that_no_longer_run)
    return answer.model_copy(update={
        "changed_model": "the changed model", "rules": rows,
        "scenarios_that_no_longer_run": [f"{lost} scenarios, not named here"]
        if lost else [],
        "reading": answer.reading + (
            f" Names of the changed model that nobody approved, and that have "
            f"a number instead: {hidden}." if hidden else "")})


def _redesign(source: str, name: str, got: Any, has_present: bool
              ) -> A.RedesignAnswer:
    from ..algo import redesign as R

    def found(f: Any) -> Optional[A.RouteFound]:
        return None if f is None else A.RouteFound(
            route=f.answer, example=[clip(a) for a in f.run[:60]],
            conditions_on_it=[clip(c, 200) for c in f.conditions
                              if not _GENERATED.fullmatch(c)][:20],
            because=clip(f.why, 400))
    rows = [A.RuleRow(
        rule=clip(r.rule.name), status=r.rule.status,
        activities=[clip(a) for a in r.rule.activities],
        without_before=[clip(a) for a in r.rule.without_before],
        whole_route=not r.rule.others, verdict=r.verdict,
        in_the_changed_model=found(r.changed), today=found(r.present),
        decided_by=clip(r.rule.decided_by), reason=clip(r.rule.reason, 400))
        for r in got.results]
    counts = {v: sum(r.verdict == v for r in rows) for v in (
        R.FAILS, R.INCONCLUSIVE, R.PASSES, R.NOT_JUDGED)}
    reading = (f"{counts[R.FAILS]} rules fail, {counts[R.INCONCLUSIVE]} are "
               f"inconclusive and {counts[R.PASSES]} pass. Give the failures "
               f"first, each with its example. ")
    if counts[R.INCONCLUSIVE]:
        reading += ("Inconclusive is not a pass: say why, from because. ")
    if got.removed and got.added:
        reading += ("Some activities are gone and some are new: ask the user "
                    "whether they were renamed, then call again with "
                    "renamed. ")
    if any(r.verdict != R.NOT_JUDGED and not r.decided_by for r in rows):
        reading += ("Rules without decided_by are proposals: nobody has "
                    "decided them yet. ")
    reading += ("Conditions were not evaluated: a route found can still be "
                "closed by those on it. Passing these rules does not make "
                "the change right: nothing else was checked.")
    return A.RedesignAnswer(
        source=source, changed_model=clip(name),
        present_model_checked=has_present, rules=rows,
        activities_removed=[clip(a) for a in got.removed[:50]],
        activities_added=[clip(a) for a in got.added[:50]],
        scenarios_run=got.scenarios_run,
        scenarios_that_no_longer_run=[
            f"{clip(s)}: {clip(p)}" for s, p in got.broken_scenarios[:20]],
        reading=reading)
