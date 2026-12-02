"""Case-level cleaning filters (#185): keep whole cases by how they start
and end, by their length, or by the activities they contain.

Extracted logs are cut by the extraction window: cases that started before
it begin mid-process, and cases still running at its end stop mid-process.
Those **truncated cases** add spurious paths at the start and end points,
shorten cycle times, and cost fitness for behaviour that is only missing
because of the cut. Keeping the cases that start and end with the usual
activities is the standard remedy (Disco's *endpoints* filter, pm4py's
``filter_start_activities`` / ``filter_end_activities``).

Every filter here keeps or drops **whole cases**; none removes events from
a case (that is what excluding an activity does). They read the case as
recorded: "starts with" means the activity at the case's earliest start
(the start timestamp on an interval log, else the completion), "ends with"
the one at its latest completion, every activity tied at that instant
counting — the rule of :func:`pm4py_ucm.util.timing.endpoint_activities`
and of the ƒ ``starts_with`` / ``ends_with`` functions.

Ideas credited to the authors of logprep4pm
(``deleteTruncatedTracesStart`` / ``End``, ``deleteTraceLengthLessThan``,
``deleteAllEvents``).
"""
from __future__ import annotations

from typing import Iterable, Optional

__all__ = ["filter_endpoints", "filter_trace_length", "filter_cases_with",
           "filter_cases_without", "trace_lengths"]

_CASE, _ACT = "case:concept:name", "concept:name"


def _keep_cases(log_df, ids, case_id_col=_CASE):
    return log_df[log_df[case_id_col].isin(set(ids))]


def filter_endpoints(log_df, start_activities: Optional[Iterable[str]] = None,
                     end_activities: Optional[Iterable[str]] = None, *,
                     case_id_col: str = _CASE, activity_col: str = _ACT,
                     timestamp_col: str = "time:timestamp",
                     start_timestamp_col: Optional[str] = "start_timestamp"):
    """Keep the cases that start with one of ``start_activities`` **and**
    end with one of ``end_activities`` (either may be ``None`` or empty: no
    condition on that end) — the complete cases."""
    from .timing import _endpoint_mask

    keep = set(log_df[case_id_col].unique())
    for acts, last in ((start_activities, False), (end_activities, True)):
        acts = set(acts or ())
        if not acts:
            continue
        mask = _endpoint_mask(log_df, last, case_id_col, timestamp_col,
                              start_timestamp_col)
        at = log_df[mask.to_numpy()]
        keep &= set(at.loc[at[activity_col].isin(acts), case_id_col])
    return _keep_cases(log_df, keep, case_id_col)


def trace_lengths(log_df, *, case_id_col: str = _CASE):
    """Events per case, as a ``pandas.Series`` indexed by case id."""
    return log_df.groupby(case_id_col, sort=False).size()


def filter_trace_length(log_df, lo: Optional[int] = None,
                        hi: Optional[int] = None, *,
                        case_id_col: str = _CASE):
    """Keep the cases with between ``lo`` and ``hi`` events (inclusive;
    ``None`` = unbounded): drops one-event fragments and runaway cases."""
    n = trace_lengths(log_df, case_id_col=case_id_col)
    ok = n.index[((n >= lo) if lo is not None else True)
                 & ((n <= hi) if hi is not None else True)]
    return _keep_cases(log_df, ok, case_id_col)


def filter_cases_with(log_df, activities: Iterable[str], how: str = "any", *,
                      case_id_col: str = _CASE, activity_col: str = _ACT):
    """Keep the cases that contain ``any`` (default) or ``all`` of the
    activities — e.g. the cases that were escalated."""
    acts = set(activities or ())
    if not acts:
        return log_df
    if how not in ("any", "all"):
        raise ValueError(f"how must be 'any' or 'all', not {how!r}")
    hits = log_df[log_df[activity_col].isin(acts)]
    per_case = hits.groupby(case_id_col)[activity_col].nunique()
    need = 1 if how == "any" else len(acts)
    return _keep_cases(log_df, per_case.index[per_case >= need], case_id_col)


def filter_cases_without(log_df, activities: Iterable[str], *,
                         case_id_col: str = _CASE, activity_col: str = _ACT):
    """Keep the cases that contain **none** of the activities — e.g. the
    cases never reopened. Whole cases go; unlike excluding an activity,
    which removes its events and lets the case flow around them."""
    acts = set(activities or ())
    if not acts:
        return log_df
    bad = set(log_df.loc[log_df[activity_col].isin(acts), case_id_col])
    return log_df[~log_df[case_id_col].isin(bad)]
