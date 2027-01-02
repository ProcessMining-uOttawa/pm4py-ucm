"""``pm4py-ucm`` — Use Case Map (URN/UCM) extension for PM4Py.

This package adds first-class support for the Use Case Map modelling
notation — part of the ITU-T Z.151 *User Requirements Notation* (URN)
standard and supported by the open-source jUCMNav tool — to PM4Py-style
process-mining workflows.

The high-level API mirrors PM4Py's BPMN helpers; see :mod:`pm4py_ucm.api`
for the details. The most common entry points are re-exported here::

    import pm4py
    import pm4py_ucm

    log = pm4py.read_xes("log.xes")
    ucm = pm4py_ucm.discover_ucm_inductive(log)
    pm4py_ucm.write_ucm(ucm, "log.jucm")
"""

from .api import (
    read_ucm,
    write_ucm,
    write_bpmn,
    convert_to_bpmn_xml,
    discover_ucm_inductive,
    discover_resources,
    discover_components,
    bind_performers,
    convert_to_ucm,
    view_ucm,
    save_vis_ucm,
    discover_scenarios,
    write_variants_report,
    write_case_variant_map,
    write_condition_mining_report,
    discover_ucm_family,
    discover_ucm_by_attribute,
    rank_partition_attributes,
    suggest_split,
    suggest_splits,
    write_ucm_family,
    write_bpmn_family,
    assemble_ucm_family,
    save_vis_ucm_family,
    view_ucm_family,
    compute_family_stats,
    write_family_report,
    annotate_performance,
    compute_traversal_stats,
    prune_infrequent_paths,
    suggest_decomposition,
    suggest_loop_iterations,
    discover_handover,
    view_handover,
    save_vis_handover,
)
from .algo.handover import (  # noqa: E402
    HandoverNetwork, HandoverEdge, PerformerStats, performer_profile,
)
# The cost model (issue #175, stage 1): rates, fixed costs, working hours.
from .algo.cost_model import (  # noqa: E402
    CostModel, apply_cost_model, suggest_rates, check_cost_model,
)
from .util.timing import BusinessCalendar, WorkingHours  # noqa: E402
# The authorisation check (issue #349): who may do what, against who did it.
from .algo.authorisation import (  # noqa: E402
    Permissions, AuthorisationResult, check_authorisation, suggest_permissions,
)

# Scenario simulation. Note the neighbouring ``compute_traversal_stats``
# above: despite the shared word, the two are unrelated. That one replays
# the *event log* over a model to produce the performance overlay's
# traversal counts; these run a model's *scenarios* the way jUCMNav does,
# and know nothing about a log.
from .algo.scenario_traversal import (  # noqa: E402
    ScenarioTraversalResult,
    TraversalProblem,
    NoScenariosError,
    traverse_scenario,
    traverse_all,
    check_traversal,
    required_max_hit_count,
)
from .objects.ucm.validate import (  # noqa: E402
    StructuralProblem,
    validate_ucm,
    check_ucm,
)
from .algo.discovery.variants.clustering import (  # noqa: E402
    filter_log_by_variants,
    resolve_variant_names,
)
from .util.case_filters import (  # noqa: E402
    filter_cases_with,
    filter_cases_without,
    filter_endpoints,
    filter_trace_length,
)
from .util.repeats import collapse_repeats, repeat_summary  # noqa: E402
from .util.data_quality import (  # noqa: E402
    data_quality_report,
    format_data_quality,
    profile_table,
)
from .util.privacy import pseudonymise, export_check  # noqa: E402
from .util.wide import (  # noqa: E402
    wide_layout,
    wide_layout_from_dict,
    wide_to_long,
)
from .algo.scenario_coverage import (  # noqa: E402
    Coverage,
    Comparison,
    coverage,
    compare,
)
# Where to improve (issue #383). Experimental: see ``EXPERIMENTAL`` below.
from .algo.hotspots import (  # noqa: E402
    HotspotPlace, HotspotRanking, Hotspots, LatePlaces, find_hotspots,
    find_late_places,
)
from .algo.waiting import (  # noqa: E402
    WaitingExplanation, WaitingReason, explain_waiting,
)
from .algo.estimate import (  # noqa: E402
    AtMostTimes, CapWait, Dependencies, Estimate, Faster, Needs,
    estimate_change, propose_dependencies,
)
from .algo.proposals import (  # noqa: E402
    ChangeComparison, Proposal, ProposalChoice, ProposalOutcome,
    compare_changes,
)
from .algo.cohorts import (  # noqa: E402
    CohortComparison, CohortGap, CohortSide, case_values, cases_by_value,
    cases_with, cases_without_value, compare_cohorts,
)
from .algo.periods import (  # noqa: E402
    PeriodComparison, PeriodMixChange, PeriodStepChange, PeriodSummary,
    compare_periods,
)
from .algo.workload import (  # noqa: E402
    Workload, WorkloadPeriod, WorkloadSeries, analyse_workload,
    busiest_periods,
)
from .algo.automation import (  # noqa: E402
    AutomationCandidate, AutomationScreening, AutomationTrait,
    screen_automation,
)
from .algo.redesign import (  # noqa: E402
    RedesignCheck, RouteFound, RouteRule, RouteRuleResult, check_redesign,
    find_route,
)
from .algo.change_picture import (  # noqa: E402
    ChangePicture, ChangePictureCase, draw_change_picture,
)
# The record of a comparison of changes (issue #387). Experimental too.
from .project.decision_record import (  # noqa: E402
    DecisionRecord, decision_record_changes, log_fingerprint,
    make_decision_record, read_decision_record,
)
from .objects.ucm.obj import UCM

_IMPROVEMENT_2 = (
    "compare_cohorts", "cases_with", "case_values", "cases_by_value",
    "cases_without_value", "CohortComparison", "CohortGap", "CohortSide",
    "compare_periods", "PeriodComparison", "PeriodSummary",
    "PeriodStepChange", "PeriodMixChange",
    "analyse_workload", "busiest_periods", "Workload", "WorkloadSeries",
    "WorkloadPeriod",
    "screen_automation", "AutomationScreening", "AutomationCandidate",
    "AutomationTrait",
    "check_redesign", "find_route", "RouteRule", "RedesignCheck",
    "RouteRuleResult", "RouteFound",
    "draw_change_picture", "ChangePicture", "ChangePictureCase",
    "make_decision_record", "read_decision_record",
    "decision_record_changes", "log_fingerprint", "DecisionRecord",
)

#: Public names that may still change, in name, arguments or answer, without
#: the notice that the others get. ``docs/improvement.md`` describes them.
EXPERIMENTAL = frozenset({
    "find_hotspots", "find_late_places", "Hotspots", "HotspotRanking",
    "HotspotPlace", "LatePlaces",
    "explain_waiting", "WaitingExplanation", "WaitingReason",
    "estimate_change", "propose_dependencies", "Estimate",
    "CapWait", "Faster", "AtMostTimes", "Needs", "Dependencies",
    "compare_changes", "Proposal", "ChangeComparison", "ProposalChoice",
    "ProposalOutcome",
    *_IMPROVEMENT_2,
})

__all__ = [
    "UCM",
    "read_ucm",
    "write_ucm",
    "write_bpmn",
    "convert_to_bpmn_xml",
    "discover_ucm_inductive",
    "discover_resources",
    "discover_components",
    "bind_performers",
    "convert_to_ucm",
    "view_ucm",
    "save_vis_ucm",
    "discover_scenarios",
    "write_variants_report",
    "write_case_variant_map",
    "filter_log_by_variants",
    "filter_endpoints",
    "filter_trace_length",
    "filter_cases_with",
    "filter_cases_without",
    "collapse_repeats",
    "repeat_summary",
    "profile_table",
    "data_quality_report",
    "format_data_quality",
    "pseudonymise",
    "export_check",
    "wide_to_long",
    "wide_layout",
    "wide_layout_from_dict",
    "resolve_variant_names",
    "write_condition_mining_report",
    "discover_ucm_family",
    "discover_ucm_by_attribute",
    "write_ucm_family",
    "write_bpmn_family",
    "assemble_ucm_family",
    "save_vis_ucm_family",
    "view_ucm_family",
    "compute_family_stats",
    "write_family_report",
    "annotate_performance",
    "compute_traversal_stats",
    "prune_infrequent_paths",
    "discover_handover",
    "view_handover",
    "save_vis_handover",
    "performer_profile",
    "CostModel",
    "apply_cost_model",
    "suggest_rates",
    "check_cost_model",
    "Permissions",
    "AuthorisationResult",
    "check_authorisation",
    "suggest_permissions",
    "WorkingHours",
    "BusinessCalendar",
    "HandoverNetwork",
    "HandoverEdge",
    "PerformerStats",
    # Scenario simulation — unrelated to compute_traversal_stats above.
    "ScenarioTraversalResult",
    "TraversalProblem",
    "NoScenariosError",
    "traverse_scenario",
    "traverse_all",
    "check_traversal",
    "required_max_hit_count",
    "StructuralProblem",
    "validate_ucm",
    "check_ucm",
    "Coverage",
    "Comparison",
    "coverage",
    "compare",
    "suggest_decomposition",
    "suggest_loop_iterations",
    "rank_partition_attributes",
    "suggest_split",
    "suggest_splits",
    # Where to improve: experimental (see EXPERIMENTAL).
    "find_hotspots",
    "find_late_places",
    "Hotspots",
    "LatePlaces",
    "explain_waiting",
    "WaitingExplanation",
    "estimate_change",
    "propose_dependencies",
    "Estimate",
    "CapWait",
    "Faster",
    "AtMostTimes",
    "Needs",
    "Dependencies",
    "compare_changes",
    "Proposal",
    "ChangeComparison",
    "HotspotRanking",
    "HotspotPlace",
    "WaitingReason",
    "ProposalChoice",
    "ProposalOutcome",
    "compare_cohorts",
    "cases_with",
    "case_values",
    "cases_by_value",
    "cases_without_value",
    "CohortComparison",
    "CohortGap",
    "CohortSide",
    "compare_periods",
    "PeriodComparison",
    "PeriodSummary",
    "PeriodStepChange",
    "PeriodMixChange",
    "analyse_workload",
    "busiest_periods",
    "Workload",
    "WorkloadSeries",
    "WorkloadPeriod",
    "screen_automation",
    "AutomationScreening",
    "AutomationCandidate",
    "AutomationTrait",
    "check_redesign",
    "find_route",
    "RouteRule",
    "RedesignCheck",
    "RouteRuleResult",
    "RouteFound",
    "draw_change_picture",
    "ChangePicture",
    "ChangePictureCase",
    "make_decision_record",
    "read_decision_record",
    "decision_record_changes",
    "log_fingerprint",
    "DecisionRecord",
]

__version__ = "0.10.3"
