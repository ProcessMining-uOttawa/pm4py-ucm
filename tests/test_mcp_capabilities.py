"""Every public name of the library has a decision about the MCP server
(``docs/mcp_server.md`` §6): a tool gives it, or a reason says why not. A new
name fails here until someone decides. Unlike the notebooks' list, this one
may grow: a helper can rightly stay out."""
import pytest

pytest.importorskip("pm4py")

EXPORT, MODEL, SCENARIOS = "export_files", "discover_model", \
    "synthesize_scenarios"
SETTINGS, HOT = "update_settings", "find_hotspots"
WAIT, ESTIMATE, CHANGES = "explain_waiting", "estimate_change", \
    "compare_changes"
COHORTS, PERIODS, WORK = "compare_cohorts", "compare_periods", \
    "analyse_workload"
AUTO, REDESIGN, PICTURE = "screen_automation", "check_redesign", \
    "export_change_picture"

#: name -> the tools through which an assistant reaches it
BY_TOOL = {
    "write_ucm": EXPORT, "write_bpmn": EXPORT, "convert_to_bpmn_xml": EXPORT,
    "save_vis_ucm": EXPORT, "read_ucm": "check_redesign",
    "discover_ucm_inductive": MODEL, "bind_performers": MODEL,
    "discover_resources": MODEL, "discover_components": MODEL,
    "convert_to_ucm": MODEL, "compute_traversal_stats": MODEL,
    "annotate_performance": EXPORT,
    "discover_scenarios": SCENARIOS, "resolve_variant_names": SCENARIOS,
    "ScenarioTraversalResult": "compare_scenarios",
    "traverse_scenario": "compare_scenarios",
    "traverse_all": "compare_scenarios", "compare": "compare_scenarios",
    "Comparison": "compare_scenarios",
    "coverage": "scenario_coverage", "Coverage": "scenario_coverage",
    "filter_endpoints": SETTINGS, "filter_trace_length": SETTINGS,
    "filter_cases_with": SETTINGS, "filter_cases_without": SETTINGS,
    "collapse_repeats": SETTINGS, "prune_infrequent_paths": SETTINGS,
    "CostModel": SETTINGS, "apply_cost_model": SETTINGS,
    "WorkingHours": SETTINGS, "BusinessCalendar": SETTINGS,
    "pseudonymise": SETTINGS,
    "data_quality_report": "describe_log",
    "discover_handover": HOT, "HandoverNetwork": HOT, "HandoverEdge": HOT,
    # The improvement analyses (#383): each tool gives the function of its
    # name, rounded and paged.
    "find_hotspots": HOT, "Hotspots": HOT, "HotspotRanking": HOT,
    "HotspotPlace": HOT, "WaitingReason": WAIT,
    "ProposalChoice": CHANGES, "ProposalOutcome": CHANGES,
    "find_late_places": HOT, "LatePlaces": HOT,
    "explain_waiting": WAIT, "WaitingExplanation": WAIT,
    "estimate_change": ESTIMATE, "Estimate": ESTIMATE,
    "CapWait": ESTIMATE, "Faster": ESTIMATE, "AtMostTimes": ESTIMATE,
    "propose_dependencies": ESTIMATE,
    "Needs": SETTINGS, "Dependencies": SETTINGS,
    "compare_cohorts": COHORTS, "cases_with": COHORTS,
    "case_values": COHORTS, "cases_by_value": COHORTS,
    "cases_without_value": COHORTS, "CohortComparison": COHORTS,
    "CohortGap": COHORTS, "CohortSide": COHORTS,
    "compare_periods": PERIODS, "PeriodComparison": PERIODS,
    "PeriodSummary": PERIODS, "PeriodStepChange": PERIODS,
    "PeriodMixChange": PERIODS,
    "analyse_workload": WORK, "busiest_periods": WORK, "Workload": WORK,
    "WorkloadSeries": WORK, "WorkloadPeriod": WORK,
    "screen_automation": AUTO, "AutomationScreening": AUTO,
    "AutomationCandidate": AUTO, "AutomationTrait": AUTO,
    "check_redesign": REDESIGN, "find_route": REDESIGN,
    "RedesignCheck": REDESIGN, "RouteRuleResult": REDESIGN,
    "RouteFound": REDESIGN, "RouteRule": SETTINGS,
    "draw_change_picture": PICTURE, "ChangePicture": PICTURE,
    "ChangePictureCase": PICTURE,
    "compare_changes": CHANGES, "Proposal": CHANGES,
    "ChangeComparison": CHANGES,
}

_FAMILY = "families: a later stage"
_HANDOVER = "the hand-over view: a later stage; find_hotspots has the slowest"
_AUTH = "authorisation: a later stage"
_HELPER = "a type or a check that the tools use, or that callers of Python do"
_LISTS = "it writes case IDs, or files the tools' answers replace"

#: name -> why no tool gives it
NOT_OFFERED = {
    "UCM": _HELPER, "NoScenariosError": _HELPER, "TraversalProblem": _HELPER,
    "StructuralProblem": _HELPER, "check_cost_model": _HELPER,
    "check_traversal": _HELPER, "required_max_hit_count": _HELPER,
    "validate_ucm": _HELPER, "check_ucm": _HELPER,
    "format_data_quality": _HELPER, "repeat_summary": _HELPER,
    "view_ucm": "it opens a window; export_files writes the picture",
    "write_variants_report": _LISTS, "write_case_variant_map": _LISTS,
    "filter_log_by_variants": _LISTS,
    "write_condition_mining_report": _LISTS,
    "profile_table": "wide tables: prepared in the web app",
    "wide_to_long": "wide tables: prepared in the web app",
    "wide_layout": "wide tables: prepared in the web app",
    "wide_layout_from_dict": "wide tables: prepared in the web app",
    "export_check": "an anonymised log is exported from the web app",
    "suggest_decomposition": "decomposition is automatic; get_settings shows it",
    "suggest_loop_iterations": "the limit is a setting; list_scenarios shows "
                               "the repetitions",
    "suggest_rates": "rates come from the user, not from the log",
    "discover_ucm_family": _FAMILY, "discover_ucm_by_attribute": _FAMILY,
    "write_ucm_family": _FAMILY, "write_bpmn_family": _FAMILY,
    "assemble_ucm_family": _FAMILY, "save_vis_ucm_family": _FAMILY,
    "view_ucm_family": _FAMILY, "compute_family_stats": _FAMILY,
    "write_family_report": _FAMILY, "rank_partition_attributes": _FAMILY,
    "suggest_split": _FAMILY, "suggest_splits": _FAMILY,
    "view_handover": _HANDOVER, "save_vis_handover": _HANDOVER,
    "performer_profile": _HANDOVER, "PerformerStats": _HANDOVER,
    "Permissions": _AUTH, "AuthorisationResult": _AUTH,
    "check_authorisation": _AUTH, "suggest_permissions": _AUTH,
}


def test_every_public_name_has_a_decision():
    import pm4py_ucm
    public = set(pm4py_ucm.__all__)
    decided = set(BY_TOOL) | set(NOT_OFFERED)
    assert not public - decided, "offer them, or say why not"
    assert not decided - public, "no longer public"
    assert not set(BY_TOOL) & set(NOT_OFFERED)


def test_the_tools_named_exist():
    import json
    from pathlib import Path
    tools = json.loads((Path(__file__).parent / "data" / "mcp_tools.json"
                        ).read_text("utf-8"))
    assert set(BY_TOOL.values()) <= set(tools)
