# SPDX-License-Identifier: GPL-3.0-or-later
"""A decision record: what a comparison of changes rests on, in one file.

:func:`make_decision_record` answers one question, *which of these changes
would bring more cases to the deadline, and what limits the gain*, and keeps
with the answer what someone who approves a change needs: the cases, the
target, the changes, what the steps were said to wait for, the results with
their units, one case that gains and one that does not, the limits, and the
check that could still change the conclusion.

The record is a JSON document with a version (:meth:`DecisionRecord.to_json`)
and a page to read (:meth:`DecisionRecord.to_html`), which needs no script and
no other program. It holds totals and two examples only: no case id, no date
of a case, and, unless ``with_text`` allows it, no text typed by a person and
no file name. It is never changed afterwards: :func:`decision_record_changes`
says what has changed since, and the record then says what was known.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import html
import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..algo import estimate as E
from ..algo import proposals as P
from ..util.frames import CalendarLike, LogLike

FORMAT = "pm4py-ucm-decision-record"
#: Of the document. A record of a later version is refused.
VERSION = 1
QUESTION = ("Which of these changes would bring more cases to the deadline, "
            "and what limits the gain?")
QUESTION_NO_TARGET = ("Which of these changes would gain more time at the "
                      "end of the cases, and what limits the gain?")

#: How a statement of the record is known.
OBSERVED = "observed"
ASSUMED = "computed from an assumption"
APPROVED = "approved"
UNKNOWN = "unknown"
STATUSES = (OBSERVED, ASSUMED, APPROVED, UNKNOWN)

#: Who confirmed or decided, when the record may not hold text typed by a
#: person.
SOMEONE = "someone not named here"
#: The parts whose change makes a record outdated.
PARTS = ("log", "target", "changes", "dependencies", "route_rules", "clock")
_PART_WORDS = {
    "log": "the log or the chosen cases",
    "target": "the target",
    "changes": "the changes compared",
    "dependencies": "what the steps wait for",
    "route_rules": "the rules on routes",
    "clock": "the clock (calendar)",
}
_DAY = 86400.0
_DATE = re.compile(r"[0-9T:/. +-]*")
#: What a picture must not contain to be put in a page.
_ACTIVE = re.compile(
    r"<\s*(script|foreignObject|iframe|object|embed|image|use|a)\b"
    r"|\bon[a-z]+\s*=|javascript:|(?:xlink:)?href\s*=|url\s*\(|<!ENTITY"
    r"|<\?xml-stylesheet", re.IGNORECASE)


class DecisionRecordError(ValueError):
    """A file that is no decision record this version can read."""


@dataclass(frozen=True)
class DecisionRecord:
    """What :func:`make_decision_record` and :func:`read_decision_record`
    return: the document, as plain values."""

    data: Mapping[str, Any]

    def to_json(self) -> str:
        """The record for programs, at full precision. Durations are in
        seconds."""
        return json.dumps(self.data, indent=1, ensure_ascii=False,
                          sort_keys=True) + "\n"

    def to_html(self) -> str:
        """The record as a page to read: no script, nothing fetched, a text
        beside each picture."""
        return _page(self.data)

    @property
    def conclusion(self) -> str:
        return str(self.data["conclusion"]["text"])

    def changed_parts(self, other: "DecisionRecord") -> List[str]:
        """The parts (:data:`PARTS`) that differ between two records."""
        mine, theirs = self.data["digests"], other.data["digests"]
        return [p for p in PARTS if mine.get(p) != theirs.get(p)]


# -- digests ----------------------------------------------------------------

def _sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def log_fingerprint(log_df: LogLike,
                    case_id_col: str = "case:concept:name") -> str:
    """A digest of the events of a log: case, activity, time and, where
    given, start. It does not depend on the order of the rows, on the file or
    on its name. It is **no anonymisation**: two records of the same events
    have the same one, which links them.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    import pandas as pd
    from ..util.frames import as_dataframe
    df = as_dataframe(log_df)
    columns = [case_id_col, "concept:name", "time:timestamp"]
    if "start_timestamp" in df.columns:
        columns.append("start_timestamp")
    parts = []
    for name in columns:
        column = df[name]
        if name.endswith("timestamp"):
            stamps = pd.to_datetime(column, utc=True, errors="coerce")
            column = stamps.dt.as_unit("ns").astype("int64")
        parts.append(column.astype(str))
    rows = parts[0]
    for part in parts[1:]:
        rows = rows.str.cat(part, sep="\x1f")
    digest = hashlib.sha256()
    digest.update("\x1f".join(columns).encode("utf-8"))
    for row in sorted(rows.tolist()):
        digest.update(b"\n")
        digest.update(row.encode("utf-8", "surrogatepass"))
    return digest.hexdigest()


def _change(change: Any) -> Dict[str, Any]:
    if isinstance(change, E.CapWait):
        return {"kind": "cap_wait", "source": change.source,
                "target": change.target, "seconds": float(change.seconds)}
    if isinstance(change, E.Faster):
        return {"kind": "faster", "activity": change.activity,
                "seconds": float(change.seconds),
                "share": float(change.share)}
    if isinstance(change, E.AtMostTimes):
        return {"kind": "at_most_times",
                "activities": list(change.activities),
                "times": int(change.times)}
    raise TypeError(f"not a change: {change!r}")


def say_duration(seconds: Optional[float]) -> str:
    from ..algo.scenario_picture import format_duration
    return format_duration(seconds)


def say_change(change: Any) -> str:
    """A change in words."""
    if isinstance(change, E.CapWait):
        return (f"the wait between {change.source} and {change.target}, when "
                f"one comes right after the other, cut to "
                f"{say_duration(change.seconds)}")
    if isinstance(change, E.Faster):
        less = (f"{change.share:.0%}" if change.share
                else say_duration(change.seconds))
        return f"{change.activity} takes {less} less"
    names = ", ".join(change.activities)
    if not change.times:
        return f"{names} removed"
    return f"{names} at most {change.times} time(s) in a case"


def _rules(route_rules: Optional[Mapping[str, Any]],
           with_text: bool) -> List[Dict[str, Any]]:
    out = []
    for i, r in enumerate((route_rules or {}).get("rules") or (), 1):
        date = str(r.get("date") or "")
        out.append({
            "name": str(r.get("name") or "") if with_text else f"Rule {i}",
            "status": str(r.get("status") or ""),
            "activities": [str(a) for a in r.get("activities") or ()],
            "others": bool(r.get("others", True)),
            "without_before": [str(a)
                               for a in r.get("without_before") or ()],
            "reason": str(r.get("reason") or "") if with_text else "",
            "decided_by": (str(r.get("decided_by") or "") if with_text
                           else SOMEONE if r.get("decided_by") else ""),
            # A date is free text too: only what looks like one is kept.
            "date": date if with_text or _DATE.fullmatch(date) else "",
        })
    return out


def _digests(log_df: LogLike, proposals: Sequence[P.Proposal],
             dependencies: Optional[E.Dependencies],
             target_s: Optional[float], final_activities: Sequence[str],
             starts_when_recorded: bool, calendar: CalendarLike,
             case_id_col: str,
             route_rules: Optional[Mapping[str, Any]]) -> Dict[str, str]:
    from ..util.timing import calendar_from
    clock = calendar_from(calendar)
    return {
        "log": log_fingerprint(log_df, case_id_col),
        "target": _sha([target_s, sorted(map(str, final_activities)),
                        bool(starts_when_recorded)]),
        # By position: a name is text, which a record may not hold.
        "changes": _sha([[_change(c) for c in p.changes]
                         for p in proposals]),
        "dependencies": _sha((dependencies or E.Dependencies()).to_dict()),
        "route_rules": _sha((route_rules or {}).get("rules") or []),
        "clock": _sha(None if clock is None else repr(clock)),
    }


def decision_record_changes(
        record: DecisionRecord, log_df: LogLike,
        proposals: Sequence[P.Proposal], *,
        dependencies: Optional[E.Dependencies] = None,
        target_s: Optional[float] = None,
        final_activities: Sequence[str] = (),
        starts_when_recorded: bool = False, calendar: CalendarLike = None,
        case_id_col: str = "case:concept:name",
        route_rules: Optional[Mapping[str, Any]] = None) -> List[str]:
    """What has changed since ``record`` was made, in words: empty when it
    still describes these inputs. The record itself is left as it is; it says
    what was known then. The arguments are those of
    :func:`make_decision_record`.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    now = _digests(log_df, proposals, dependencies, target_s,
                   final_activities, starts_when_recorded, calendar,
                   case_id_col, route_rules)
    then = record.data["digests"]
    return [_PART_WORDS[p] for p in PARTS if now[p] != then.get(p)]


# -- the record -------------------------------------------------------------

def _pair(values: Optional[Tuple[Any, Any]]) -> Optional[Dict[str, Any]]:
    if values is None:
        return None
    least, most = values
    return {"least": least, "most": most}


def _example(case: Any) -> Optional[Dict[str, Any]]:
    if case is None:
        return None
    return {"before_s": float(case.before_s), "after_s": float(case.after_s),
            "saved_at_steps_s": float(case.saved_at_steps_s),
            "held_step": str(case.held[0]) if case.held else "",
            "waits_for": str(case.held[1]) if case.held else "",
            "cases_like_it": int(case.of),
            "steps_not_drawn": int(case.steps_not_drawn)}


def _compare(log_df: Any, proposals: Sequence[P.Proposal],
             **how: Any) -> Tuple[P.ChangeComparison, Any]:
    """The comparison and the cases evaluated in every proposal. One
    proposal alone is estimated the same way, with nothing beside it."""
    target_s = how["target_s"]
    if len(proposals) > 1:
        got = P.compare_changes(log_df, proposals, **how)
    else:
        only = proposals[0]
        if only.name == P.TOGETHER:
            raise ValueError(f"A proposal needs a name other than "
                             f"{P.TOGETHER!r}.")
        how = {k: v for k, v in how.items() if k != "proposed"}
        est = E.estimate_change(log_df, only.changes, **how)
        kept = est.cases.index[~est.cases["outcome"].isin(E.NOT_EVALUATED)]
        was = est.cases.loc[kept, "before_s"].astype(float)
        got = P.ChangeComparison(
            cases=len(est.cases), shared=len(kept),
            late_before=None if target_s is None else int(
                (was > target_s + 1e-6).sum()),
            excess_before_s=None if target_s is None else float(
                (was - target_s).clip(lower=0).sum()),
            median_before_s=float(was.median()) if len(was) else None,
            measure="gain" if target_s is None else "on_time",
            observed=P.ProposalChoice(
                [P._on(kept, only.name, est, target_s)], ""),
            supposed=None, decides=[], unconfirmed=list(est.unconfirmed),
            start_unknown=int((~est.cases.loc[kept, "start_known"].astype(
                bool)).sum()),
            estimates={only.name: est})
    shared = None
    for est in got.estimates.values():
        here = est.cases.index[~est.cases["outcome"].isin(E.NOT_EVALUATED)]
        shared = here if shared is None else shared.intersection(here)
    return got, shared


def _result(outcome: P.ProposalOutcome, est: E.Estimate, shared: Any,
            shown: str) -> Dict[str, Any]:
    t = est.cases.loc[shared]
    by = t["outcome"].value_counts().to_dict()
    left_out = {k: int(v) for k, v in est.outcomes.items()
                if k in E.NOT_EVALUATED and v}
    return {
        "name": shown,
        "saved_at_steps_s": float(t["saved_s"].astype(float).sum()),
        "gain_at_end_s": _pair(outcome.gain_s),
        "becomes_on_time": _pair(outcome.becomes_on_time),
        "excess_after_s": _pair(outcome.excess_after_s),
        "median_after_s": _pair(outcome.median_after_s),
        "cases": {
            # Helped: on time where there is a target, a gain otherwise.
            "helped": int(by.get(E.BECOMES_ON_TIME, 0) + by.get(E.GAINS, 0)),
            "partly_helped": int(by.get(E.STILL_LATE, 0)
                                 + by.get(E.WAS_ON_TIME, 0)),
            "gains_still_late": int(by.get(E.STILL_LATE, 0)),
            "gains_was_on_time": int(by.get(E.WAS_ON_TIME, 0)),
            "not_helped": int(by.get(E.NO_GAIN, 0)),
            "not_reached": int(outcome.untouched),
            "held_by_another_step": int(outcome.held),
            "range_only": int(outcome.ranged),
        },
        "held": [{"step": str(s), "waits_for": str(w), "cases": int(n)}
                 for s, w, n in est.held[:6]],
        "contradicted": [{"step": str(s), "needed": str(w), "cases": int(n)}
                         for s, w, n in est.contradicted[:6]],
        "not_evaluated_on_its_own": left_out,
    }


def make_decision_record(
        log_df: LogLike, proposals: Sequence[P.Proposal], *,
        dependencies: Optional[E.Dependencies] = None,
        proposed: Optional[Mapping[str, Sequence[str]]] = None,
        target_s: Optional[float] = None,
        final_activities: Sequence[str] = (),
        starts_when_recorded: bool = False, calendar: CalendarLike = None,
        case_id_col: str = "case:concept:name",
        route_rules: Optional[Mapping[str, Any]] = None,
        selection: str = "", next_action: str = "", log_name: str = "",
        with_text: bool = False,
        created_utc: Optional[str] = None) -> DecisionRecord:
    """Compare ``proposals`` (one or more) on the cases of ``log_df`` and
    keep the answer with what it rests on.

    ``dependencies``, ``proposed``, ``target_s``, ``final_activities``,
    ``starts_when_recorded`` and ``calendar`` are as in
    :func:`~pm4py_ucm.algo.proposals.compare_changes`. ``route_rules`` is the
    project setting of that name: what was decided about routes, carried into
    the record. ``selection`` says which cases ``log_df`` holds, when not
    all; ``next_action`` what is to be done next.

    ``with_text`` is the permission to hold text typed by a person: the names
    of the proposals and of the rules, who confirmed or decided, the reasons,
    ``selection``, ``next_action`` and ``log_name``. Without it the proposals
    are *Change 1*, *Change 2*, and those texts are left out. Names of
    activities come from the log and are always kept: give a log whose names
    may be shown. No case id and no date of a case is ever kept.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    from ..algo.change_picture import draw_change_picture
    from ..util.frames import as_dataframe
    from ..util.timing import calendar_from
    proposals = list(proposals)
    if not proposals:
        raise ValueError("Give at least one proposal.")
    df = as_dataframe(log_df)
    deps = dependencies or E.Dependencies()
    how: Dict[str, Any] = dict(
        dependencies=deps, proposed=proposed, target_s=target_s,
        final_activities=final_activities,
        starts_when_recorded=starts_when_recorded, calendar=calendar,
        case_id_col=case_id_col)
    got, shared = _compare(df, proposals, **how)
    shown = {p.name: (p.name if with_text else f"Change {i}")
             for i, p in enumerate(proposals, 1)}
    shown[P.TOGETHER] = P.TOGETHER
    confirmed = bool(deps.confirmed_by)
    signed = deps.confirmed_by if with_text else SOMEONE
    working = calendar_from(calendar) is not None

    by_name = {o.name: o for o in got.observed.outcomes}
    results = [_result(by_name[name], got.estimates[name], shared,
                       shown[name]) for name in by_name]

    examples = []
    drawn = E.Dependencies(deps.needs, signed if confirmed else "")
    for p in proposals:
        says = [say_change(c) for c in p.changes]
        entry: Dict[str, Any] = {
            "name": shown[p.name], "gains": None, "does_not_gain": None,
            "picture_svg": "", "why_none": ""}
        try:
            picture = draw_change_picture(
                df, p.changes, says=says, dependencies=drawn,
                target_s=target_s, final_activities=final_activities,
                starts_when_recorded=starts_when_recorded,
                calendar=calendar, case_id_col=case_id_col)
        except ValueError as exc:
            entry["why_none"] = str(exc)
        else:
            entry.update(gains=_example(picture.gains),
                         does_not_gain=_example(picture.unchanged),
                         picture_svg=picture.svg)
        examples.append(entry)

    stamps = None
    if "time:timestamp" in df.columns and len(df):
        import pandas as pd
        stamps = pd.to_datetime(df["time:timestamp"], utc=True,
                                errors="coerce").dropna()
    unconfirmed = [{"activity": str(a), "cases": int(n)}
                   for a, n in got.unconfirmed]
    decides = [str(a) for a in got.decides]
    conclusion = _conclusion(got, shown, confirmed, decides, unconfirmed)
    data: Dict[str, Any] = {
        "format": FORMAT, "version": VERSION,
        "created_utc": created_utc or _dt.datetime.now(
            _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "made_with": _versions(),
        "question": QUESTION if target_s is not None else QUESTION_NO_TARGET,
        "with_text": bool(with_text),
        "log": {
            "fingerprint": "",
            "fingerprint_note": (
                "A digest of the events. It is no anonymisation: two "
                "records of the same events have the same one."),
            "name": str(log_name) if with_text else "",
            "events": int(len(df)),
            # The last day of which the log has an event, and no time.
            "cut_off_date": (stamps.max().strftime("%Y-%m-%d")
                             if stamps is not None and len(stamps) else ""),
        },
        "cases": {
            "in_log": int(got.cases),
            "selection": str(selection) if with_text else "",
            "selected": bool(selection),
            "evaluated_in_every_change": int(got.shared),
            "left_out": int(got.cases - got.shared),
            "first_event_without_start": int(got.start_unknown),
        },
        "clock": "working time of the calendar" if working
        else "around the clock",
        "target": None if target_s is None else {
            "seconds": float(target_s),
            "final_activities": [str(a) for a in final_activities],
            "starts_when_recorded": bool(starts_when_recorded)},
        "changes": [{"name": shown[p.name],
                     "says": [say_change(c) for c in p.changes],
                     "changes": [_change(c) for c in p.changes]}
                    for p in proposals],
        "dependencies": {
            "confirmed": confirmed,
            "confirmed_by": signed if confirmed else "",
            "steps": [{"activity": str(a),
                       "waits_for": [str(x) for x in n.activities],
                       "not_before_s": n.not_before_s}
                      for a, n in deps.needs.items()],
            "unconfirmed": unconfirmed,
        },
        "results": {
            "measure": got.measure,
            "of": "the cases evaluated in every change",
            "before": {"late": got.late_before,
                       "excess_s": got.excess_before_s,
                       "median_s": got.median_before_s},
            "each": results,
            "ahead": shown.get(got.observed.ahead, ""),
            "tied": bool(got.observed.tied),
            "if_the_proposed_dependencies_held": None if got.supposed is None
            else {"ahead": shown.get(got.supposed.ahead, ""),
                  "tied": bool(got.supposed.tied),
                  "note": "Not a finding: nobody confirmed them."},
        },
        "examples": examples,
        "conclusion": conclusion,
        "check": _check(confirmed, signed, decides, unconfirmed),
        "route_rules": _rules(route_rules, with_text),
        "next_action": str(next_action) if with_text else "",
        "digests": _digests(df, proposals, deps, target_s, final_activities,
                            starts_when_recorded, calendar, case_id_col,
                            route_rules),
    }
    data["log"]["fingerprint"] = data["digests"]["log"]
    data["limits"] = _limits(data)
    data["statements"] = _statements(data)
    data["content_sha256"] = _sha(data)
    return DecisionRecord(data)


def _versions() -> Dict[str, str]:
    import pandas
    import pm4py_ucm
    return {"pm4py_ucm": str(pm4py_ucm.__version__),
            "pandas": str(pandas.__version__)}


def _conclusion(got: P.ChangeComparison, shown: Mapping[str, str],
                confirmed: bool, decides: Sequence[str],
                unconfirmed: Sequence[Mapping[str, Any]]) -> Dict[str, str]:
    on_time = got.measure == "on_time"
    what = ("brings more cases to the deadline" if on_time
            else "gains more time at the end of the cases")
    own = [o for o in got.observed.outcomes if o.name != P.TOGETHER]
    if not got.shared:
        return {"status": UNKNOWN, "text": (
            "No case could be evaluated in every change, so nothing is "
            "compared.")}
    if len(own) == 1:
        o = own[0]
        exact = abs(o.gain_s[0] - o.gain_s[1]) <= 1e-6
        return {"status": ASSUMED if exact else UNKNOWN, "text": (
            f"{shown[o.name]} alone was estimated: see the results. There "
            "is nothing to compare it with."
            + ("" if exact else " Its gain is known as a range only, until "
               "what the steps wait for is confirmed."))}
    if got.observed.ahead:
        return {"status": ASSUMED, "text": (
            f"{shown[got.observed.ahead]} {what}"
            + (", whatever is still to be confirmed" if unconfirmed else "")
            + (", if what was confirmed about the steps holds."
               if confirmed else "."))}
    if got.observed.tied:
        return {"status": ASSUMED, "text": (
            "The changes do equally well on these cases"
            + (", if what was confirmed about the steps holds."
               if confirmed else "."))}
    ask = list(decides) or [u["activity"] for u in unconfirmed[:1]]
    return {"status": UNKNOWN, "text": (
        "The order of the changes is not known"
        + (f" until what {_listed(ask)} {'waits' if len(ask) == 1 else 'wait'}"
           " for is confirmed." if ask else "."))}


def _listed(names: Sequence[str]) -> str:
    names = [str(n) for n in names]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _check(confirmed: bool, signed: str, decides: Sequence[str],
           unconfirmed: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    ask = list(decides) or [u["activity"] for u in unconfirmed]
    if ask:
        return {"made": False, "activities": ask,
                "decides_the_order": bool(decides), "what": (
                    f"Confirm, with the people who do the work, what "
                    f"{_listed(ask)} {'waits' if len(ask) == 1 else 'wait'} "
                    "for. "
                    + ("That alone can change which change is ahead."
                       if decides else
                       "Until then the gain is a range."))}
    if confirmed:
        return {"made": True, "activities": [], "decides_the_order": False,
                "what": (f"What the steps wait for was confirmed by "
                         f"{signed}. The figures hold only as far as that "
                         "does.")}
    return {"made": False, "activities": [], "decides_the_order": False,
            "what": ("Nobody said what the steps wait for, and the log "
                     "showed no case where that matters.")}


def _limits(d: Mapping[str, Any]) -> List[str]:
    out = [
        "The figures are of the cases observed, each with the change "
        "applied to what it did. They are no forecast of new cases.",
        "Time gained is not staff time or money, and says nothing of what "
        "the change costs or risks.",
        "An order of steps in the log is not a cause.",
        f"Durations are {d['clock']}.",
    ]
    if len(d["changes"]) > 1:
        out.append("The gains of two changes do not add up: see the row of "
                   "all together.")
    left = d["cases"]["left_out"]
    if left:
        out.append(f"{left:,} of {d['cases']['in_log']:,} cases are in no "
                   "figure: unfinished, unreadable, or left without an end "
                   "by a change.")
    if d["cases"]["first_event_without_start"]:
        out.append(f"{d['cases']['first_event_without_start']:,} cases have "
                   "a first event without a start time: they lasted at "
                   "least what is recorded, so whether they were late is "
                   "not always known.")
    if any(r["cases"]["range_only"] for r in d["results"]["each"]):
        out.append("Where a step's dependencies are not confirmed, a case "
                   "has a range and not a figure.")
    if any(e["picture_svg"] for e in d["examples"]):
        out.append("Each picture shows two real cases, from their start, "
                   "without id or date. Two cases are examples, not "
                   "evidence of the totals.")
    if not d["route_rules"]:
        out.append("No rule on routes was recorded: a frequent route is not "
                   "thereby approved, and one missing from the log is not "
                   "thereby forbidden.")
    return out


def _case_time(seconds: Optional[float]) -> str:
    """A total over cases, in case-days, or case-hours below a day."""
    if seconds is None:
        return "unknown"
    if abs(seconds) >= _DAY:
        return f"{seconds / _DAY:,.1f}".rstrip("0").rstrip(".") + " case-days"
    return f"{seconds / 3600.0:,.1f}".rstrip("0").rstrip(".") + " case-hours"


def _ranged(pair: Optional[Mapping[str, Any]], say: Any) -> str:
    """A pair in words. An unknown is never a zero."""
    if pair is None or pair["least"] is None or pair["most"] is None:
        return "unknown"
    least, most = pair["least"], pair["most"]
    if abs(float(most) - float(least)) <= 1e-6:
        return say(most)
    if say is _case_time:
        # One unit for both ends, that of the larger.
        size, unit = ((_DAY, "case-days") if abs(float(most)) >= _DAY
                      else (3600.0, "case-hours"))
        a, b = (f"{float(x) / size:,.1f}".rstrip("0").rstrip(".")
                for x in (least, most))
        return f"{a} to {b} {unit}"
    return f"{say(least)} to {say(most)}"


def _count(n: Any) -> str:
    return f"{int(n):,}"


def _cases(n: Any, verb: str = "") -> str:
    """``1 case gains`` or ``3 cases gain``."""
    one = int(n) == 1
    return (f"{int(n):,} case{'' if one else 's'}"
            + (f" {verb}{'s' if one else ''}" if verb else ""))


def _statements(d: Mapping[str, Any]) -> List[Dict[str, str]]:
    """What the record says, each marked by how it is known."""
    out: List[Dict[str, str]] = []

    def add(status: str, text: str) -> None:
        out.append({"status": status, "text": text})

    cases, before = d["cases"], d["results"]["before"]
    add(OBSERVED, f"The log has {_cases(cases['in_log'])}, of which "
        f"{cases['evaluated_in_every_change']:,} could be evaluated in "
        "every change.")
    target = d["target"]
    if target is not None and before["late"] is not None:
        add(OBSERVED, f"{before['late']:,} of them lasted longer than the "
            f"target of {say_duration(target['seconds'])}.")
    if before["median_s"] is not None:
        add(OBSERVED, f"Half of them lasted {say_duration(before['median_s'])}"
            " or less.")
    deps = d["dependencies"]
    if deps["confirmed"]:
        for step in deps["steps"]:
            waits = _listed(step["waits_for"]) or "nothing in the process"
            add(APPROVED, f"{step['activity']} waits for {waits}"
                + (f", and not before {say_duration(step['not_before_s'])} "
                   "after the case began" if step["not_before_s"] else "")
                + f": confirmed by {deps['confirmed_by']}.")
    for rule in d["route_rules"]:
        route = " then ".join(rule["activities"])
        add(APPROVED if rule["decided_by"] else UNKNOWN,
            f"Route {rule['name']} ({route}) is {rule['status']}"
            + (f": decided by {rule['decided_by']}"
               + (f" on {rule['date']}" if rule["date"] else "") + "."
               if rule["decided_by"] else ": proposed, not decided."))
    for r in d["results"]["each"]:
        exact = not r["cases"]["range_only"]
        on_time = r["becomes_on_time"]
        add(ASSUMED if exact else UNKNOWN,
            f"{r['name']}: "
            + (f"cases brought on time: {_ranged(on_time, _count)}; "
               if on_time is not None else "")
            + f"{_ranged(r['gain_at_end_s'], _case_time)} gained at the end "
            f"of the cases, from {_case_time(r['saved_at_steps_s'])} saved "
            f"at the steps; {_cases(r['cases']['not_helped'], 'gain')} "
            "nothing."
            + ("" if exact else
               f" {_cases(r['cases']['range_only'])} "
               f"{'has' if r['cases']['range_only'] == 1 else 'have'} a "
               "range only."))
    for u in deps["unconfirmed"]:
        add(UNKNOWN, f"What {u['activity']} waits for is not confirmed "
            f"(a range for that in {_cases(u['cases'])}).")
    if cases["left_out"]:
        add(UNKNOWN, f"Nothing is known of what the changes would do to "
            f"{_cases(cases['left_out'])}: not in any figure.")
    add(d["conclusion"]["status"], d["conclusion"]["text"])
    return out


# -- reading ----------------------------------------------------------------

_NEEDED = ("format", "version", "created_utc", "question", "log", "cases",
           "target", "changes", "dependencies", "results", "examples",
           "conclusion", "check", "limits", "statements", "route_rules",
           "digests", "content_sha256")


def read_decision_record(text: "str | bytes") -> DecisionRecord:
    """A record from its JSON. :class:`DecisionRecordError` for a file that
    is not one, was made by a later version, or was altered or cut: its own
    digest then does not match.

    Experimental: the name, the arguments and the answer may still change
    (``pm4py_ucm.EXPERIMENTAL``).
    """
    try:
        if isinstance(text, bytes):
            text = text.decode("utf-8")
        data = json.loads(text)
    except (UnicodeDecodeError, ValueError) as exc:
        raise DecisionRecordError(
            "This is not a decision record: it cannot be read as JSON."
        ) from exc
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise DecisionRecordError("This is not a decision record.")
    version = data.get("version")
    if not isinstance(version, int) or isinstance(version, bool) \
            or version < 1:
        raise DecisionRecordError("This decision record gives no version.")
    if version > VERSION:
        raise DecisionRecordError(
            f"This decision record is of version {version}, made by a later "
            f"PM4Py-UCM. This one reads up to version {VERSION}.")
    missing = [k for k in _NEEDED if k not in data]
    if missing:
        raise DecisionRecordError(
            "This decision record is damaged: it lacks "
            + ", ".join(missing) + ".")
    rest = {k: v for k, v in data.items() if k != "content_sha256"}
    if _sha(rest) != data["content_sha256"]:
        raise DecisionRecordError(
            "This decision record is damaged or was altered: its content "
            "does not match its own digest.")
    return DecisionRecord(data)


# -- the page ---------------------------------------------------------------

_CSS = """
body{font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:#1c2330;
background:#fff;margin:0}
main{max-width:1100px;margin:0 auto;padding:24px 20px 60px}
h1{font-size:28px;margin:0 0 4px}h2{font-size:21px;margin:34px 0 8px}
h3{font-size:17px;margin:22px 0 6px}
p{margin:6px 0}.lede{font-size:18px}
.box{border:2px solid #1c2330;border-radius:8px;padding:12px 16px;margin:14px 0}
table{border-collapse:collapse;margin:10px 0;width:100%}
th,td{border:1px solid #8a93a3;padding:6px 10px;text-align:left;
vertical-align:top}
th{background:#eef1f5}td.n{text-align:right;white-space:nowrap}
.tag{display:inline-block;border:1px solid #1c2330;border-radius:4px;
padding:0 6px;font-size:13px;font-weight:600;white-space:nowrap}
.muted{color:#4a5568}.pic{overflow-x:auto;border:1px solid #8a93a3;
border-radius:6px;padding:8px;margin:8px 0}
.pic svg{max-width:100%;height:auto}
ul{margin:6px 0;padding-left:22px}code{font-size:13px;word-break:break-all}
@media print{main{max-width:none}}
"""
_TAGS = {OBSERVED: "Observed", ASSUMED: "Computed from an assumption",
         APPROVED: "Approved", UNKNOWN: "Unknown"}
_TAG_WORDS = {
    OBSERVED: "read from the log.",
    ASSUMED: "computed by applying a change to the cases observed, with "
             "what was confirmed about the steps. It holds only as far as "
             "that does.",
    APPROVED: "said by a person, who answers for it. The log cannot show "
              "it.",
    UNKNOWN: "not known. It is never counted as zero.",
}


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _safe_svg(svg: str) -> str:
    """A picture that can be put in a page, or nothing."""
    svg = str(svg or "").strip()
    if not svg.startswith("<svg") or not svg.endswith("</svg>"):
        return ""
    return "" if _ACTIVE.search(svg) else svg


def _example_text(case: Optional[Mapping[str, Any]], gains: bool) -> str:
    if case is None:
        return ("No case that finishes earlier can be shown." if gains else
                "No case that saves time at a step without finishing "
                "earlier can be shown.")
    text = (f"A case that lasted {say_duration(case['before_s'])} would last "
            f"{say_duration(case['after_s'])}: "
            f"{say_duration(case['saved_at_steps_s'])} saved at the steps "
            "changed")
    if case["held_step"]:
        text += (f", while {case['held_step']} still waits for "
                 f"{case['waits_for']}")
    text += f". {case['cases_like_it']:,} cases are like it."
    if case["steps_not_drawn"]:
        text += f" {case['steps_not_drawn']:,} of its steps are not drawn."
    return text


def _page(d: Mapping[str, Any]) -> str:
    out: List[str] = []
    add = out.append
    target, res, cases = d["target"], d["results"], d["cases"]
    add("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,"
        "initial-scale=1\"><title>Decision record</title>"
        f"<style>{_CSS}</style></head><body><main>")
    add("<h1>Decision record</h1>")
    add(f"<p class=\"muted\">Made on {_e(d['created_utc'])} with PM4Py-UCM "
        f"{_e(d.get('made_with', {}).get('pm4py_ucm', ''))}. It says what "
        "was known then, and is not changed afterwards.</p>")
    add(f"<p class=\"lede\"><b>Question.</b> {_e(d['question'])}</p>")
    add(f"<div class=\"box\"><p><span class=\"tag\">"
        f"{_e(_TAGS.get(d['conclusion']['status'], 'Unknown'))}</span> "
        f"<b>{_e(d['conclusion']['text'])}</b></p>"
        f"<p><b>The check that could still change this.</b> "
        f"{_e(d['check']['what'])} "
        f"{'It was made.' if d['check']['made'] else 'It was not made.'}"
        "</p></div>")

    add("<h2>How to read the marks</h2><ul>")
    for status in STATUSES:
        add(f"<li><span class=\"tag\">{_e(_TAGS[status])}</span> "
            f"{_e(_TAG_WORDS[status])}</li>")
    add("</ul>")

    add("<h2>The cases and the target</h2><ul>")
    add(f"<li>{cases['in_log']:,} cases"
        + (f", chosen as: {_e(cases['selection'])}" if cases["selection"]
           else ", a selection that is not named here" if cases["selected"]
           else "")
        + (f", with events up to {_e(d['log']['cut_off_date'])}"
           if d["log"]["cut_off_date"] else "") + ".</li>")
    add(f"<li>{cases['evaluated_in_every_change']:,} of them could be "
        "evaluated in every change: every figure below is of these.</li>")
    if target is None:
        add("<li>No target was set: the changes are compared on the time "
            "gained at the end of the cases.</li>")
    else:
        add(f"<li>Target: a case lasts at most "
            f"{_e(say_duration(target['seconds']))}"
            + (f", and is finished by {_e(_listed(target['final_activities']))}"
               if target["final_activities"] else "")
            + (". A case begins when its first event is recorded"
               if target["starts_when_recorded"] else "") + ".</li>")
        if res["before"]["late"] is not None:
            add(f"<li>{res['before']['late']:,} of the cases evaluated were "
                "late before any change.</li>")
    add(f"<li>Durations are {_e(d['clock'])}.</li></ul>")

    add("<h2>The changes</h2><ul>")
    for change in d["changes"]:
        add(f"<li><b>{_e(change['name'])}</b>: "
            f"{_e('; '.join(change['says']))}.</li>")
    add("</ul>")

    add("<h2>What the steps wait for</h2>")
    deps = d["dependencies"]
    if deps["confirmed"] and deps["steps"]:
        add(f"<p><span class=\"tag\">Approved</span> Confirmed by "
            f"{_e(deps['confirmed_by'])}:</p><ul>")
        for step in deps["steps"]:
            add(f"<li>{_e(step['activity'])} waits for "
                f"{_e(_listed(step['waits_for']) or 'nothing in the process')}"
                + (f", and not before "
                   f"{_e(say_duration(step['not_before_s']))} after the case "
                   "began" if step["not_before_s"] else "") + ".</li>")
        add("</ul>")
    else:
        add("<p><span class=\"tag\">Unknown</span> Nothing was confirmed. "
            "A gain is then a range, from nothing to what the steps "
            "changed save.</p>")
    if deps["unconfirmed"]:
        add("<p><span class=\"tag\">Unknown</span> Not confirmed: "
            + _e("; ".join(f"{u['activity']} ({u['cases']:,} cases)"
                           for u in deps["unconfirmed"])) + ".</p>")

    add("<h2>Results</h2>")
    add(f"<p>Of the {cases['evaluated_in_every_change']:,} cases evaluated "
        "in every change. A range means that the figure is not known more "
        "closely.</p>")
    add("<table><thead><tr><th scope=\"col\">Change</th>"
        "<th scope=\"col\">Saved at the steps</th>"
        "<th scope=\"col\">Gained at the end of the cases</th>"
        + ("<th scope=\"col\">Cases brought on time</th>"
           if target is not None else "")
        + "<th scope=\"col\">Gain, still late or already on time</th>"
        "<th scope=\"col\">No gain</th><th scope=\"col\">Range only</th>"
        "</tr></thead><tbody>")
    for r in res["each"]:
        c = r["cases"]
        add(f"<tr><th scope=\"row\">{_e(r['name'])}</th>"
            f"<td class=\"n\">{_e(_case_time(r['saved_at_steps_s']))}</td>"
            f"<td class=\"n\">{_e(_ranged(r['gain_at_end_s'], _case_time))}"
            "</td>"
            + (f"<td class=\"n\">{_e(_ranged(r['becomes_on_time'], _count))}"
               "</td>" if target is not None else "")
            + f"<td class=\"n\">{c['partly_helped']:,}</td>"
            f"<td class=\"n\">{c['not_helped']:,}</td>"
            f"<td class=\"n\">{c['range_only']:,}</td></tr>")
    add("</tbody></table>")
    for r in res["each"]:
        if r["held"]:
            add(f"<p><b>{_e(r['name'])}</b>, what takes up part or all "
                "of the time saved: " + _e("; ".join(
                    f"{h['step']} still waits for {h['waits_for']} "
                    f"({h['cases']:,} cases)" for h in r["held"])) + ".</p>")
    supposed = res["if_the_proposed_dependencies_held"]
    if supposed is not None:
        add("<p><span class=\"tag\">Unknown</span> If the steps waited for "
            "what the mined model suggests, which nobody confirmed: "
            + (f"{_e(supposed['ahead'])} would be ahead."
               if supposed["ahead"] else "the changes would do equally."
               if supposed["tied"] else "none would be ahead for sure.")
            + " This is not a finding.</p>")

    add("<h2>One case that gains and one that does not</h2>")
    for ex in d["examples"]:
        add(f"<h3>{_e(ex['name'])}</h3>")
        svg = _safe_svg(ex["picture_svg"])
        if not svg:
            add(f"<p>No picture: {_e(ex['why_none'] or 'none was kept.')}"
                "</p>")
            continue
        add(f"<p><b>Gains.</b> {_e(_example_text(ex['gains'], True))}</p>")
        add(f"<p><b>Does not gain.</b> "
            f"{_e(_example_text(ex['does_not_gain'], False))}</p>")
        add(f"<div class=\"pic\">{svg}</div>")

    add("<h2>What this record says, and how each part is known</h2>"
        "<table><thead><tr><th scope=\"col\">How it is known</th>"
        "<th scope=\"col\">Statement</th></tr></thead><tbody>")
    for s in d["statements"]:
        add(f"<tr><td><span class=\"tag\">"
            f"{_e(_TAGS.get(s['status'], 'Unknown'))}</span></td>"
            f"<td>{_e(s['text'])}</td></tr>")
    add("</tbody></table>")

    add("<h2>Rules on routes</h2>")
    if d["route_rules"]:
        add("<ul>")
        for rule in d["route_rules"]:
            add(f"<li><b>{_e(rule['name'])}</b>, {_e(rule['status'])}: "
                f"{_e(' then '.join(rule['activities']))}"
                + ("" if rule["others"] else " (and nothing else)")
                + (f", without {_e(_listed(rule['without_before']))} before"
                   if rule["without_before"] else "")
                + (f". Decided by {_e(rule['decided_by'])}"
                   + (f" on {_e(rule['date'])}" if rule["date"] else "")
                   if rule["decided_by"] else ". Proposed, not decided")
                + (f". Reason: {_e(rule['reason'])}" if rule["reason"]
                   else "") + ".</li>")
        add("</ul>")
    else:
        add("<p>None was recorded.</p>")

    add("<h2>Limits</h2><ul>")
    for limit in d["limits"]:
        add(f"<li>{_e(limit)}</li>")
    add("</ul>")
    if d["next_action"]:
        add(f"<h2>Next action</h2><p>{_e(d['next_action'])}</p>")

    add("<h2>Where this comes from</h2><ul>")
    if d["log"]["name"]:
        add(f"<li>Log: {_e(d['log']['name'])}.</li>")
    add(f"<li>{d['log']['events']:,} events. Fingerprint of the events: "
        f"<code>{_e(d['log']['fingerprint'])}</code>. "
        f"{_e(d['log']['fingerprint_note'])}</li>")
    add(f"<li>Record format {_e(d['format'])}, version {_e(d['version'])}. "
        "The JSON file beside this page has every figure at full "
        "precision, in seconds.</li>")
    if not d.get("with_text"):
        add("<li>Names typed by a person, reasons and the name of the file "
            "are left out of this record.</li>")
    add("</ul></main></body></html>\n")
    return "".join(out)
