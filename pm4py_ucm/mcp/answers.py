"""What the tools return: the output schema an assistant sees.

Figures carry their unit in their name, and a share names what it is a
share of. No field holds a case id. Performers have their names, unless the
server was started with ``--protected`` or the project hides them.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_serializer


def seconds(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(float(value), 3)


def money(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(float(value), 2)


class LogAnswer(BaseModel):
    project: str = Field(description="Handle to pass to the other tools.")
    log: str = Field(description="File name of the log.")
    events: int
    cases: int
    activities: int = Field(description="Distinct activities.")
    distinct_sequences: int = Field(
        description="Distinct activity sequences, before concurrent orders "
                    "are grouped into scenarios.")
    pictures_available: bool = Field(
        description="Whether export_files can draw comparison.svg here. "
                    "False if Graphviz is not installed; all else works.")
    columns_used: Dict[str, str] = Field(
        default_factory=dict,
        description="For a table: which column was read as what. Tell the "
                    "user, who can correct it.")
    performers_from: str = Field(
        "", description="Column saying who performs each activity in the "
                        "models; empty when the log has none.")
    quality_notes: List[str] = Field(
        default_factory=list,
        description="What was left out or changed when reading the file, and "
                    "what to know before using a figure.")
    mining_may_be_slow: bool
    mining_note: str
    may_write: str = Field("analyse", description=(
        "What the user allows this server to write. analyse: no file. "
        "export: the files asked for. export-log: also one that contains the "
        "log. Only the user can change it, in the command that starts the "
        "server."))
    closed_projects: List[str] = Field(
        default_factory=list,
        description="Older projects closed to make room; their handles no "
                    "longer work.")


class CaseCounts(BaseModel):
    """Where the log's cases went."""

    eligible: int = Field(description="Cases of the log that was mined.")
    assigned: int = Field(description="Cases one of the scenarios stands for.")
    unassigned: int = Field(
        description="Cases in no scenario: not_fitting plus undetermined.")
    not_fitting: int = Field(
        description="Of the unassigned, those the model cannot replay.")
    undetermined: int = Field(
        description="Of the unassigned, those not judged because their "
                    "replay ran out of budget: they may fit or not.")
    in_scenarios_not_shown: int = Field(
        description="Assigned cases of the scenarios left out of the list; "
                    "in a comparison, of all but the two compared.")


#: The rule is ``DurationSummary.weakness``.
WEAK = ("The median is over fewer than 10 cases, or over less than half of the "
        "scenario's cases. Say so if you quote it.")


class Duration(BaseModel):
    """Case duration: earliest start to latest completion, on the clock the
    answer names."""

    median_seconds: Optional[float] = Field(
        description="Median over the measured cases; null if unavailable, "
                    "which is not zero.")
    measured_cases: int = Field(
        description="Cases with readable times, that the median is over.")


class Scenario(BaseModel):
    name: str
    cases: int
    share_of_eligible_cases: float = Field(description="Between 0 and 1.")
    duration: Duration
    distinct_sequences: int = Field(
        description="Observed activity orders this scenario groups.")
    path: str = Field(
        description="Its steps: -> is order, || is concurrency, [ ] a "
                    "choice taken ([tau]: the choice to do nothing), ^ how "
                    "often a loop ran. Shortened if long.")


class ScenariosAnswer(BaseModel):
    result: str = Field(
        description="Handle of this result, for compare_scenarios and "
                    "export_files. Scenario names hold within it only.")
    project: str
    revision: int
    noise_threshold: float
    max_loop_iterations: int
    clock: str = Field(description="wall, or working: only the hours of the "
                                   "project's calendar count.")
    conditions: str = Field(
        description="How the scenarios' choices are written in the model: "
                    "variant (by the scenario's name) or data-driven (by "
                    "conditions learned on the attributes of the cases).")
    cases: CaseCounts
    scenario_count: int
    scenarios: List[Scenario] = Field(description="Most frequent first.")


class ListedScenario(Scenario):
    rank_by_cases: int = Field(description="1 is the most frequent.")
    weak_evidence: bool = Field(description=WEAK)
    route: List[str] = Field(default_factory=list, description=(
        "With with_routes: its activities in one order that it allows. Steps "
        "in parallel can come in another."))


class ScenarioListAnswer(BaseModel):
    result: str
    clock: str
    order: str
    scenario_count: int = Field(description="All scenarios of the result.")
    matching: int = Field(description="Those with enough cases.")
    page: int
    pages: int
    cases: CaseCounts
    scenarios: List[ListedScenario]


class ComparedScenario(BaseModel):
    name: str
    cases: int
    share_of_eligible_cases: float = Field(description="Between 0 and 1.")
    duration: Duration
    weak_evidence: bool = Field(description=WEAK)
    cost_per_case: Optional[float] = Field(
        None, description="Null when the project has no costs.")
    cases_without_a_price: Optional[int] = None


class StepAnswer(BaseModel):
    activity: str
    element_id: int = Field(description="Its id in the exported .jucm.")
    also_elsewhere_in_other: bool = Field(
        description="The other scenario performs this activity too, at "
                    "another place of the model.")


class RepeatedStepAnswer(BaseModel):
    activity: str
    element_id: int = Field(description="Its id in the exported .jucm.")
    visits_in_a: int
    visits_in_b: int


class ObservedRepetition(BaseModel):
    """How often the cases of the log performed an activity."""

    activity: str
    executions_per_case_in_a: float
    executions_per_case_in_b: float
    share_of_cases_repeating_in_a: float
    share_of_cases_repeating_in_b: float


class ComparisonAnswer(BaseModel):
    result: str = Field(description="Handle of this comparison, for "
                                    "export_files.")
    scenarios_result: str
    a: ComparedScenario
    b: ComparedScenario
    b_minus_a_median_seconds: Optional[float] = Field(
        description="Positive when B's median is longer. Null if either is "
                    "unavailable.")
    steps_only_in_a: List[StepAnswer] = Field(
        description="Distinct steps of the model that only A performs.")
    steps_only_in_b: List[StepAnswer] = Field(
        description="Distinct steps of the model that only B performs.")
    steps_repeated_differently: List[RepeatedStepAnswer] = Field(
        description="Steps both perform, a different number of times when "
                    "the scenarios are run on the model, where a loop is "
                    "repeated at most max_loop_iterations times. Not how "
                    "often the cases of the log repeated them.")
    repetitions_observed_in_the_log: List[ObservedRepetition] = Field(
        description="Activities that some cases of A or B repeated, as "
                    "counted in the log: another figure than "
                    "steps_repeated_differently. At most 20.")
    b_minus_a_cost_per_case: Optional[float] = Field(
        None, description="Null when the project has no costs.")
    currency: str = ""
    clock: str
    steps_not_shown: int
    shared_step_count: int = Field(
        description="Distinct steps both perform, at least once each.")
    cases: CaseCounts
    noise_threshold: float
    max_loop_iterations: int
    traversal_complete: bool = Field(
        description="False when running a scenario met a problem: a step "
                    "listed for one side only may then not have been reached "
                    "in the other, and the visits of a side may be too few. "
                    "Do not say that a side skips a step.")
    traversal_problems: List[str]
    caution: str


class ExportAnswer(BaseModel):
    result: str
    folder: str
    files: List[str]
    current: bool = Field(
        description="False when the project's settings changed since this "
                    "result, or the project was closed: the files still hold "
                    "this result.")
    note: str


class PictureAnswer(BaseModel):
    result: str
    shown: bool = False
    file: str = ""
    caption: str
    note: str


# -- projects and settings --------------------------------------------------

class SettingKept(BaseModel):
    setting: str
    reason: str


class ProjectAnswer(BaseModel):
    project: str = Field(description="Handle to pass to the other tools.")
    revision: int
    log: str = Field(description="File name of the log.")
    cases_in_log: int
    cases_analysed: int = Field(
        description="Cases left by the filters: what is computed from.")
    events_analysed: int
    settings: Dict[str, Any] = Field(
        description="The settings that can be changed, with their values.")
    kept_not_used: List[SettingKept] = Field(
        default_factory=list,
        description="Settings of the opened project that this server does not "
                    "use. They are saved with it. Tell the user.")
    dashboards_kept: int = Field(
        0, description="Dashboards of the project: kept, not used here.")
    warnings: List[str] = Field(
        default_factory=list,
        description="What in these settings does not suit this log.")
    mining_may_be_slow: bool
    may_write: str = Field("analyse", description=(
        "What the user allows this server to write. analyse: no file. "
        "export: the files asked for. export-log: also one that contains the "
        "log. Only the user can change it, in the command that starts the "
        "server."))
    closed_projects: List[str] = Field(default_factory=list)
    formats: Dict[str, Any] = Field(
        default_factory=dict, description="The forms asked for.")


class SavedAnswer(BaseModel):
    project: str
    revision: int
    folder: str
    files: List[str]
    contains_log: bool
    note: str


# -- the log ----------------------------------------------------------------

class ActivityRow(BaseModel):
    activity: str
    events: int
    cases: int
    starts_cases: int = Field(description="Cases it is the first event of.")
    ends_cases: int = Field(description="Cases it is the last event of.")


class OtherColumn(BaseModel):
    """A column whose values come with events, not when a case begins. With one
    value per case it can be among the attributes too."""

    column: str
    changes_within_cases: bool = Field(description=(
        "False for one value per case: a text of too many kinds to be "
        "compared, or a value recorded after the first event."))
    events_with_a_value: int
    cases_with_a_value: int
    distinct_values: int
    unit: Optional[str] = Field(None, description=(
        "Of a column that the user named as a measurement (setting "
        "measurements). Other numbers are only counted, since they can be a "
        "code or name someone: ask the user what the column is."))
    each_counts: Optional[str] = Field(None, description=(
        "In the percentiles: case, by the median of its values, or event."))
    p5: Optional[float] = Field(None, description=(
        "Percentiles of a measurement, to two digits. None for few cases."))
    median: Optional[float] = None
    p95: Optional[float] = None
    not_numbers: Optional[int] = Field(None, description=(
        "Values of a measurement left out: a text, or infinite."))
    recorded_with: List[str] = Field(
        default_factory=list, description="At most 3: the activities whose "
        "events hold it, with how many do.")


class ValueRow(BaseModel):
    value: str
    cases: int
    value_ref: str = Field("", description=(
        "Given when the value is shortened here: use it to select these "
        "cases."))
    also_written: List[str] = Field(default_factory=list, description=(
        "Other spellings of this value, counted with it here and in a split. "
        "A filter tells them apart: name each one."))

    @model_serializer(mode="wrap")
    def _short(self, handler: Any) -> Dict[str, Any]:
        """Without the fields that say nothing: 200 references, empty, were
        a third of the description of a log."""
        out = handler(self)
        for name in ("value_ref", "also_written"):
            if not getattr(self, name):
                out.pop(name, None)
        return out


class AttributeRow(BaseModel):
    attribute: str
    kind: str = Field(description="enumeration, integer (any number), or "
                                  "boolean.")
    distinct_values: int
    cases_with_a_value: int
    frequent_values: List[ValueRow] = Field(
        description="At most 8, each held by 5 cases or more.")
    holds_numbers: bool = Field(False, description=(
        "Its values are numbers and are not listed: they can be a code or "
        "name someone. Ask the user what it is (setting measurements)."))
    unit: Optional[str] = Field(
        None, description="Of a measurement named by the user.")
    each_counts: Optional[str] = None
    p5: Optional[float] = None
    median: Optional[float] = None
    p95: Optional[float] = None
    not_numbers: Optional[int] = None


class LogDescription(BaseModel):
    project: str
    revision: int
    cases: int
    events: int
    distinct_sequences: int
    first_event_utc: Optional[str]
    last_event_utc: Optional[str]
    median_case_seconds: Optional[float]
    p90_case_seconds: Optional[float]
    clock: str = Field(description="wall, or working: only the hours of the "
                                   "project's calendar count.")
    has_start_times: bool = Field(
        description="Whether events say when they began. If not, the time "
                    "worked on a step cannot be told from the wait.")
    cost_columns: List[str] = Field(
        description="What the cost of an event is the sum of.")
    performers: Dict[str, int] = Field(
        description="Distinct values of each column saying who worked.")
    activities: List[ActivityRow] = Field(description="Most frequent first.")
    activities_not_shown: int
    attributes: List[AttributeRow] = Field(
        description="Attributes of the cases, for filters and comparisons.")
    other_columns: List[OtherColumn] = Field(
        description="The rest of the log: values of events, such as a "
                    "measurement, and texts.")
    quality_notes: List[str] = Field(
        description="What to know about the data before using a figure.")


# -- models -----------------------------------------------------------------

class ModelAnswer(BaseModel):
    result: str = Field(description="Handle for export_files, "
                                    "find_hotspots and compare_cohorts.")
    project: str
    revision: int
    noise_threshold: float
    maps: int = Field(description="The root map and its sub-maps.")
    activities_in_model: int
    activities_left_out: List[str] = Field(
        description="In the log and not in the model: noise, or an "
                    "infrequent path that the settings remove.")
    choices: int
    parallel_blocks: int
    cases: int
    cases_fitting: int = Field(
        description="Cases the model can replay as they are.")
    cases_not_judged: int = Field(
        description="Those whose replay ran out of budget.")
    infrequent_paths_removed: int
    note: str = ""


class CoverageRow(BaseModel):
    kind: str
    covered: int
    total: int


class CoverageAnswer(BaseModel):
    result: str
    scenarios: List[str]
    share_of_model_elements: float = Field(
        description="Of the places and connections of the model, those one of "
                    "the scenarios passes. Not a share of the cases.")
    cases: int = Field(description="Cases these scenarios stand for.")
    share_of_eligible_cases: float
    by_kind: List[CoverageRow]
    activities_not_reached: List[str]
    traversal_complete: bool = Field(
        description="False when running one met a problem: what it lacks may "
                    "only not have been reached.")


# -- where and why ----------------------------------------------------------

class HotSpot(BaseModel):
    place: str
    total: float
    share_of_total: float = Field(description="Between 0 and 1.")
    occurrences: int
    cases: int
    median: Optional[float] = None
    p90: Optional[float] = None
    repeating_cases: Optional[int] = Field(None, description=(
        "Of repetitions: the cases that repeat the activity. cases counts "
        "all those that perform it."))
    overlapping: int = Field(
        0, description="Occurrences whose next step began before this one "
                       "ended. They count as a wait of 0.")
    element_ids: List[int] = Field(
        default_factory=list, description="In the exported .jucm.")


class Measure(BaseModel):
    measure: str
    unit: str
    total: Optional[float] = None
    places: List[HotSpot] = Field(
        default_factory=list, description="Largest total first.")
    places_not_shown: int = 0
    missing: str = Field("", description="Why the log cannot give it.")


class HotspotsAnswer(BaseModel):
    source: str = Field(description="The result or project looked at.")
    cases: int
    clock: str
    kind_of_statement: str = "observed"
    measures: List[Measure] = Field(
        description="One ranking for each. They have different units: do not "
                    "add or average them.")
    late: Optional["LateCases"] = Field(None, description=(
        "With the setting target: where cases are when the deadline passes."))
    reading: str


class LatePlace(BaseModel):
    place: str = Field(description=(
        "An activity, being performed when the deadline passed, or two, while "
        "waiting between them."))
    cases: int


class LateCases(BaseModel):
    """Where the finished cases that are late become so. The time can have
    been lost before."""

    target_hours: float
    finished: int
    late: int
    unfinished: int
    unfinished_and_already_late: int
    places: List[LatePlace]
    places_not_shown: int


class ReasonAnswer(BaseModel):
    reason: str
    verdict: Literal["supported", "not_supported", "cannot_be_judged"]
    finding: str
    figures: Dict[str, Any]


class WaitingAnswer(BaseModel):
    source: str
    from_activity: str
    to_activity: str
    occurrences: int
    waits: int = Field(description="Those with readable times, overlaps "
                                   "included.")
    overlaps: int = Field(description="Those where the second step began "
                                      "before the first ended: they count as "
                                      "a wait of 0.")
    cases: int
    median_seconds: Optional[float]
    p90_seconds: Optional[float]
    total_seconds: Optional[float]
    includes_the_next_steps_work: bool
    reasons: List[ReasonAnswer]
    to_ask: List[str] = Field(
        description="What the log cannot tell. Put these to the user.")
    reading: str


class CohortSide(BaseModel):
    cases: int
    median_seconds: Optional[float]
    measured_cases: int
    priced_cases: int = Field(description="Cases with at least one cost. The "
                                          "cost per case is over all cases.")
    cost_per_case: Optional[float] = None


class CohortGap(BaseModel):
    value: str
    value_ref: str = Field("", description=(
        "Selects exactly the cases of the log with this value, in a group: "
        "attribute and value_ref."))
    a: CohortSide
    b: CohortSide
    b_minus_a_median_seconds: Optional[float]
    b_minus_a_cost_per_case: Optional[float] = None
    enough_cases: bool = Field(
        description="At least 10 cases measured on each side, and half of "
                    "the side's cases. If not, do not "
                    "read the difference.")


class CohortsAnswer(BaseModel):
    source: str
    a: str
    b: str
    overall: CohortGap
    within: str = Field(description="The attribute compared within, or "
                                    "empty.")
    values: List[CohortGap] = Field(description="Most frequent value first.")
    values_not_shown: int
    cases_without_value: int
    verdict: str = Field(description=(
        "Whether the difference in duration is there within the values: "
        "persists, disappears, reverses, varies, no_gap (none overall), "
        "cannot_be_judged; empty without an attribute."))
    clock: str
    currency: str
    reading: str


class Range(BaseModel):
    """Least and most. The two are equal when every case is estimated."""

    least: Optional[float]
    most: Optional[float]


class HeldCases(BaseModel):
    """Cases where something else takes back part of the time saved."""

    step: str
    waits_for: str
    cases: int


class ToConfirm(BaseModel):
    activity: str
    cases: int
    proposed: List[str] = Field(description=(
        "What comes just before it in the model: a proposal to put to the "
        "user, not a fact. Empty without a model."))


class NotAsStated(BaseModel):
    activity: str
    began_before: str = Field(description=(
        "What it is said to wait for, and began before the end of."))
    cases: int


class EstimateExample(BaseModel):
    """The scenario where this happens to the most cases."""

    scenario: str
    cases_in_scenario: int
    cases_so: int = Field(description="Of them, those it happens to.")
    median_saved_at_the_steps_seconds: Optional[float]
    median_saved_at_the_end_seconds: Optional[float]
    step: str = Field(description="What takes back the rest, if anything.")
    waits_for: str


class EstimateAnswer(BaseModel):
    source: str
    kind: Literal["estimate", "bounds", "not_evaluated"] = Field(description=(
        "bounds: for some cases or all, what the later steps wait for is not "
        "known, and only a range is. Do not present its best end as the "
        "result. not_evaluated: no case could be, so there is no result."))
    changes: List[str]
    cases_considered: str = Field(description="all, or the group.")
    dependencies_confirmed_by: str
    cases_evaluated: int
    cases_not_evaluated: Dict[str, int] = Field(description=(
        "unfinished; unreadable: a time that is needed is missing; "
        "endpoint_removed: the change removes the step that ends the case; "
        "circular: steps at the same instant are each said to wait for "
        "another of them. "
        "They are neither successes nor failures: say how many."))
    cases_the_change_does_not_touch: int
    outcomes: Dict[str, int] = Field(description=(
        "The cases evaluated, each counted once. bounded: only a range is "
        "known."))
    target_hours: Optional[float]
    late_before: Optional[int]
    cases_without_a_start: int = Field(description=(
        "Of the cases evaluated: the first event has no start time, so they "
        "lasted at least what is recorded. None is counted as surely on "
        "time."))
    late_to_on_time: Optional[Range] = Field(description="Cases.")
    saved_at_the_steps_seconds: Optional[float] = Field(description=(
        "Over the cases evaluated. Not what the cases gain."))
    saved_at_the_end_seconds: Optional[Range] = Field(description=(
        "Over the cases evaluated: what they finish earlier."))
    median_duration_before_seconds: Optional[float]
    median_duration_after_seconds: Range
    what_holds_cases: List[HeldCases]
    cases_over_a_cap: int = Field(description=(
        "A cap cuts what the observed wait has beyond it. In these cases the "
        "wait is, or may be, longer than the cap once the other steps have "
        "moved."))
    to_confirm: List[ToConfirm]
    not_as_stated: List[NotAsStated]
    example_that_gains: Optional[EstimateExample]
    example_that_does_not: Optional[EstimateExample]
    executions_removed: int
    cost_saved: Optional[float] = Field(description=(
        "Recorded cost of the executions removed; empty when none is, "
        "without costs, or when one of them has no recorded cost."))
    currency: str
    clock: str
    assumptions: List[str]
    reading: str


# -- improving --------------------------------------------------------------

class ProposalOutcome(BaseModel):
    """A proposal, on the cases that can be evaluated in all of them."""

    proposal: str
    late_to_on_time: Optional[Range] = Field(description="Cases.")
    saved_at_the_end_seconds: Range
    still_over_the_target_seconds: Optional[Range] = Field(description=(
        "By how much the cases exceed the target, in all."))
    median_duration_after_seconds: Range
    cases_it_does_not_touch: int
    cases_where_something_else_holds_the_end: int
    cases_with_a_range_only: int
    executions_removed: int
    cost_saved: Optional[float] = Field(description=(
        "As in estimate_change. Not net of what the change costs."))


class SupposedChoice(BaseModel):
    """What the figures would be if every step waited for what the model
    suggests. Nobody confirmed that: it is not a result, and serves to choose
    what to ask."""

    outcomes: List[ProposalOutcome]
    ahead: str
    equal: bool


class ChangesComparison(BaseModel):
    source: str
    cases_considered: str
    cases: int
    cases_compared: int = Field(description=(
        "Those that can be evaluated in every proposal: every figure is of "
        "these."))
    cases_without_a_start: int = Field(description=(
        "As in estimate_change: none is counted as surely on time."))
    late_before: Optional[int]
    over_the_target_before_seconds: Optional[float]
    median_duration_before_seconds: Optional[float]
    compared_on: Literal["on_time", "gain"] = Field(description=(
        "on_time: cases brought within the target. gain: time saved at the "
        "end, when there is no target."))
    proposals: Dict[str, List[str]]
    outcomes: List[ProposalOutcome] = Field(description=(
        "Each proposal, then all together."))
    ahead: str = Field(description=(
        "The one ahead whatever remains to be confirmed. Empty: none is for "
        "sure."))
    equal: bool
    if_the_model_is_right: Optional[SupposedChoice]
    choice_hangs_on: List[str] = Field(description=(
        "Activities: what each waits for is not confirmed, and settles the "
        "choice if the rest is as the model suggests."))
    to_confirm: List[str]
    dependencies_confirmed_by: str
    currency: str
    clock: str
    reading: str


class DrawnCase(BaseModel):
    before_seconds: Optional[float]
    after_seconds: Optional[float]
    saved_at_its_steps_seconds: Optional[float]
    step: str = Field(description="What stays where it was, if anything.")
    waits_for: str
    cases_like_it: int
    steps_not_drawn: int


class ChangePictureAnswer(BaseModel):
    source: str
    folder: str
    files: List[str]
    changes: List[str]
    case_that_gains: Optional[DrawnCase]
    case_that_does_not: Optional[DrawnCase]
    note: str


class DecisionRecordAnswer(BaseModel):
    source: str
    folder: str
    files: List[str]
    conclusion: str
    how_it_is_known: str = Field(description=(
        "observed, computed from an assumption, approved, or unknown."))
    check_that_could_change_it: str
    check_made: bool
    cases: int
    cases_evaluated_in_every_change: int
    holds_text_typed_by_people: bool
    note: str


class PeriodSide(BaseModel):
    cases: int
    finished: int
    still_open: int = Field(description=(
        "At the end of the period: they count as lasting at least as long as "
        "they were seen."))
    median_duration_seconds: Optional[float]
    share_within_target: Optional[float]
    cases_started_per_week: Optional[float]


class PeriodStep(BaseModel):
    what: Literal["wait", "work", "share_of_cases"] = Field(description=(
        "wait and work: medians in seconds, the first time in each case. "
        "share_of_cases: the share of the cases that perform it."))
    place: str
    verdict: str
    before: Optional[float]
    after: Optional[float]
    cases_before: int
    cases_after: int
    per_case_before_seconds: Optional[float] = Field(description=(
        "Over all the cases of the period, every time counted."))
    per_case_after_seconds: Optional[float]


class MixValue(BaseModel):
    value: str
    share_before: float
    share_after: float


class MixRow(BaseModel):
    attribute: str
    values: List[MixValue]


class PeriodsAnswer(BaseModel):
    source: str
    cases_considered: str
    change_date: str
    kind_of_statement: str = "observed"
    before: PeriodSide
    after: PeriodSide
    verdict: Literal["longer", "shorter", "no_clear_difference",
                     "cannot_be_judged"]
    before_the_date: str = Field(description=(
        "The second half of the earlier period against its first: whether "
        "durations were moving already."))
    open_on_the_date: int
    what_changed: List[PeriodStep] = Field(description=(
        "Clear and large enough to matter, given how many places were "
        "looked at. A wait that moved shows as one shorter, one longer."))
    changes_not_shown: int
    places_without_clear_difference: int
    places_that_cannot_be_judged: int
    other_kinds_of_cases: List[MixRow]
    attributes_compared: int
    clock: str
    reading: str


class AutomationRow(BaseModel):
    activity: str
    executions: int
    cases: int
    speaks_for: List[str]
    speaks_against: List[str]
    cannot_be_judged: List[str]
    figures: Dict[str, float]
    work_seconds: Optional[float] = Field(description=(
        "Recorded work of the executions with a start time "
        "(timed_executions). With all of them timed, the most there is to "
        "save at this step; otherwise the rest is not known."))
    timed_executions: Optional[int] = Field(description=(
        "Executions with a readable start; None when the log has no start "
        "times."))
    median_work_seconds: Optional[float]
    performers: Optional[int]
    cost: Optional[float]
    may_be_automatic_already: bool


class AutomationAnswer(BaseModel):
    source: str
    kind_of_statement: str = "observed"
    cases: int
    work_seconds: Optional[float]
    executions_without_start: int = Field(description=(
        "In a log with start times: their work is in no figure, so shares "
        "of effort are of the recorded work only."))
    activities: List[AutomationRow]
    activities_not_shown: int
    too_rare: List[str]
    too_rare_count: int
    what_the_figures_are: Dict[str, str]
    to_ask: List[str]
    currency: str
    clock: str
    reading: str


class Peak(BaseModel):
    begins: str
    waiting: int
    arrived: int
    ended: int
    #: Of ``waiting``, the work without a start time; ``None`` when all the
    #: work of the row has one.
    waiting_with_start_unknown: Optional[int] = None


class WorkRow(BaseModel):
    name: str
    pieces_of_work: int
    waiting_work: Literal["grows", "falls", "steady", "cannot_be_judged"]
    median_wait_seconds: Optional[float]
    p90_wait_seconds: Optional[float]
    most_waiting: List[Peak]
    arrived: List[int] = Field(description="One for each of periods.")
    ended: List[int]
    waiting_at_the_end: List[int]
    start_unknown: int = Field(description=(
        "Pieces of work without a readable start, in a log with start "
        "times: no wait or work is measured for them, and they count as "
        "waiting until their end."))
    waiting_with_start_unknown: Optional[List[int]] = Field(description=(
        "Of waiting_at_the_end, those without a start time: they may have "
        "been in progress already. None when there is none."))
    performers: Optional[List[int]] = Field(description=(
        "Those who ended work in the period, not those available."))
    not_complete_from: Optional[str] = Field(description=(
        "From this period on, work that was waiting may be missing from the "
        "log."))


class WorkloadAnswer(BaseModel):
    source: str
    kind_of_statement: str = "observed"
    by: str
    every: str
    time_zone: str
    periods: List[str] = Field(description="The day each one begins.")
    earlier_periods_not_shown: int
    rows: List[WorkRow]
    rows_not_shown: int
    work_without_value: int
    clock: str
    reading: str


class RouteFound(BaseModel):
    route: Literal["possible", "impossible", "unknown"]
    example: List[str] = Field(description=(
        "A shortest run that shows it, from the start."))
    conditions_on_it: List[str] = Field(description=(
        "Those of the choices it takes, not evaluated. Conditions that "
        "PM4Py-UCM generated to steer its scenarios are left out."))
    because: str


class RuleRow(BaseModel):
    rule: str
    status: Literal["required", "permitted", "forbidden"]
    activities: List[str]
    without_before: List[str]
    whole_route: bool
    verdict: Literal["passes", "fails", "inconclusive", "not_judged"]
    in_the_changed_model: Optional[RouteFound]
    today: Optional[RouteFound] = Field(description=(
        "The same in the present model; empty when the source has none."))
    decided_by: str
    reason: str


class RedesignAnswer(BaseModel):
    source: str
    changed_model: str
    present_model_checked: bool
    rules: List[RuleRow]
    activities_removed: List[str]
    activities_added: List[str]
    scenarios_run: int = Field(description=(
        "Scenarios stored in the changed model."))
    scenarios_that_no_longer_run: List[str]
    reading: str


class JobAnswer(BaseModel):
    job: str
    tool: str
    status: Literal["queued", "running", "cancelling", "cancelled", "done",
                    "failed", "timed_out"] = Field(description=(
        "cancelling: it was asked to stop and still runs."))
    progress: str = Field(description="What it is doing.")
    seconds_waited: float = Field(description="Before its turn came.")
    seconds_run: float
    answer: Optional[Dict[str, Any]] = Field(
        None, description="When done: what the tool would have answered.")
    note: str = ""
