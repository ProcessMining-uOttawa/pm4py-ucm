"""What the tools return: the output schema an assistant sees.

Figures carry their unit in their name, and a share names what it is a
share of. No field holds a case id or a performer's name.
"""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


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
    mining_may_be_slow: bool
    mining_note: str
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
    """Case duration: earliest start to latest completion, wall clock."""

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
    cases: CaseCounts
    scenario_count: int
    scenarios: List[Scenario] = Field(description="Most frequent first.")


class ListedScenario(Scenario):
    rank_by_cases: int = Field(description="1 is the most frequent.")
    weak_evidence: bool = Field(description=WEAK)


class ScenarioListAnswer(BaseModel):
    result: str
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
