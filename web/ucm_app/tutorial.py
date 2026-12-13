"""The in-app tutorial (#293): missions and case files on the claims sample.

A catalogue of missions as data (#294), like :mod:`ucm_app.guide`'s rules:

* a mission has a stage of the journey (:data:`guide.STAGES`), an
  instruction, an optional **state check** (``done``: a predicate on the
  facts the Next steps guide already computes) and optional **questions**
  with predefined answers;
* the right answer of a question is **computed** from the facts, never typed
  in: the numbers come from the same library functions the views use
  (:func:`log_facts` calls ``compute_performance_stats``, the overlay's own
  source), so a metric change cannot make a mission wrong;
* a case file (#298) is a mission with several questions, that needs
  several features together.

Everything uses one log, the claims sample (:data:`SAMPLE`), and its wide
version (:data:`WIDE`) for the table conversion.

The learner's progress is a plain dict (:func:`new_state`): what is done,
and a list of fine-grained, timestamped events (#301). It travels as a
progress file (:func:`dump` / :func:`load`, #300), lightly scrambled so that
it is not edited by accident: this is **not** a security feature.

Pure (no Streamlit): unit-tested on the bundled samples.
"""
from __future__ import annotations

import base64
import csv
import datetime as _dt
import hashlib
import html as _html
import io
import json
import uuid
import zlib
from dataclasses import dataclass
from typing import (Any, Callable, Dict, Iterable, List, Mapping, Optional,
                    Sequence, Tuple)

from ucm_app import guide as _guide

__all__ = ["SAMPLE", "WIDE", "Mission", "Question", "MISSIONS", "CASE_FILES",
           "ALL", "by_id", "stage_missions", "log_facts", "ask", "on_log",
           "detected", "new_state", "record", "start", "answer", "skip",
           "leave", "refresh", "is_done", "counts", "next_mission", "dump",
           "load", "merge", "events_csv", "mission_rows", "summary_html",
           "BADGES", "earned", "journey_svg", "badges_svg", "EVENTS", "WHY",
           "why", "solved", "retry", "praise", "performers_hidden",
           "question_text"]

Facts = Mapping[str, Any]

#: The one log of the tutorial, and its wide-table version (bundled sample
#: labels: the file name without its extension).
SAMPLE = "ClaimsPaymentLog"
WIDE = "ClaimsWide"

#: The stage of a case file (not a stage of the journey).
CASE = "case"


@dataclass(frozen=True)
class Question:
    """A question with predefined answers. ``choices(facts)`` returns
    ``(options, right)`` — the right one computed from the facts — or
    ``None`` while the facts cannot answer it yet."""

    text: str
    choices: Callable[[Facts], Optional[Tuple[Sequence[str], str]]]
    hint: str
    #: The text when it names something of the log (the attribute whose
    #: groups are compared); ``text`` is what it says without the facts.
    wording: Optional[Callable[[Facts], Optional[str]]] = None


@dataclass(frozen=True)
class Mission:
    """One mission, or one case file (``stage == CASE``)."""

    id: str
    stage: str
    title: str
    goal: str
    minutes: int
    #: What its button opens (a view and/or a window), like a guide card.
    action: Optional[_guide.Action] = None
    #: The state check: what the app detected (a short sentence), or
    #: ``None`` while the state is not reached. ``None`` = no state check.
    done: Optional[Callable[[Facts], Optional[str]]] = None
    questions: Tuple[Question, ...] = ()
    #: The sample it runs on.
    log: str = SAMPLE
    #: A case file's story, and the features it needs.
    story: str = ""
    features: Tuple[str, ...] = ()


# ---- helpers for the checks ---------------------------------------------------

def _n(x: Any) -> str:
    return f"{int(x):,}"


def _pct(x: float) -> str:
    return f"{100.0 * float(x):.0f}%"


def _seen(f: Facts, view: str) -> bool:
    return view in set(f.get("views_seen") or ())


def _distinct(options: Iterable[Any], right: Any, at_least: int = 2
              ) -> Optional[Tuple[List[str], str]]:
    """The options without duplicates, the right one among them; ``None``
    when fewer than ``at_least`` are left (no real choice)."""
    out: List[str] = []
    for o in [right, *options]:
        s = str(o)
        if o is not None and s and s not in out:
            out.append(s)
    return (out, str(right)) if len(out) >= at_least else None


def _ranked(f: Facts, key: str) -> Optional[Tuple[List[str], str]]:
    """The first of a ranked list of ``(name, value)`` against the next
    three: every wrong answer comes from the same result."""
    rows = list(f.get(key) or ())
    if len(rows) < 2:
        return None
    return _distinct([r[0] for r in rows[1:4]], rows[0][0])


# ---- the questions ------------------------------------------------------------

def _q_cases(f):
    if not f.get("n_cases"):
        return None
    return _distinct([_n(f.get("n_events") or 0), _n(f.get("n_activities") or 0),
                      _n(f.get("n_variants") or 0)], _n(f["n_cases"]), 3)


def _q_performer_attr(f):
    attr = str(f.get("performer_attr") or "")
    options = ["org:role", "org:resource", "concept:name"]
    return _distinct(options, attr, 3) if attr in options else None


def _q_wide_events(f):
    if not (f.get("n_cases") and f.get("n_events")):
        return None
    return _distinct([_n(f["n_cases"]), _n(f.get("n_activities") or 0)],
                     _n(f["n_events"]), 3)


def _fit_counts(f: Facts) -> Tuple[int, int]:
    """``(cases replayed, cases that fit)``: the replay's two counts. Not
    the log's case count: with *Drop the cases on removed paths* the map
    is mined and replayed on fewer cases than the log holds."""
    if f.get("fit_total") is not None:
        return int(f["fit_total"]), int(f.get("fit_cases") or 0)
    total = int(f.get("n_cases") or 0)          # facts without the replay's
    return total, total - int(f.get("n_unfit") or 0)


def _q_fit(f):
    fit = f.get("fit_ratio")
    if not f.get("mined") or fit is None:
        return None
    total, fitting = _fit_counts(f)
    # Every number is the replay's own: the cases the map was mined on,
    # which are fewer than the log's when infrequent paths dropped some.
    return _distinct([_n(total - fitting), _n(total),
                      _n(f.get("n_cases") or 0)], _n(fitting), 2)


def _q_maps(f):
    n = int(f.get("n_maps") or 0)
    if not f.get("mined") or not n:
        return None
    return _distinct([n + 1, max(1, n - 1), int(f.get("n_activities") or 0)],
                     n, 3)


def _q_slowest(f):
    return _ranked(f, "tut_slowest")


def _q_costliest(f):
    return _ranked(f, "tut_costliest")


def _q_busiest(f):
    return _ranked(f, "tut_performers")


def _q_costly_performer(f):
    return _ranked(f, "tut_performer_cost")


def _q_effect(f):
    e = f.get("attribute_effect")
    return _distinct([e[2]], e[1]) if e else None


def _w_effect(f):
    e = f.get("attribute_effect")
    if not e:
        return None
    # "Product_Group" reads "product group", not "product_group group".
    name = " ".join(_bare(e[0]).replace("_", " ").lower().split())
    if not name.endswith("group"):
        name += " group"
    return (f"Which {name}'s cases take longest, from first event to "
            "last?")


def question_text(q: Question, f: Facts) -> str:
    """The question as asked on these facts."""
    return (q.wording(f) if q.wording else None) or q.text


def _q_rework(f):
    top = f.get("rework_top")
    if not top:
        return None
    others = [r[0] for r in (f.get("tut_frequent") or ()) if r[0] != top][:3]
    return _distinct(others, top)


def _q_unfit(f):
    fit = f.get("fit_ratio")
    if not f.get("mined") or fit is None or not f.get("n_unfit"):
        return None
    total, fitting = _fit_counts(f)
    return _distinct([_n(fitting), _n(total)], _n(total - fitting), 3)


def _bare(name: Any) -> str:
    name = str(name or "")
    return name[5:] if name.startswith("case:") else name


def _q_advisor(f):
    v = f.get("split_verdict")
    if not v:
        return None
    others = [a for a, _n2 in (f.get("case_attributes") or ())
              if _bare(a) != _bare(v[0])][:3]
    return _distinct(others, v[0])


def _q_handover(f):
    return _ranked(f, "tut_handover")


def _q_handover_slow(f):
    got = f.get("tut_handover_slow")
    return _distinct(got[0], got[1]) if got else None


def _q_wide_activities(f):
    if not (f.get("n_activities") and f.get("n_cases")):
        return None
    n = int(f["n_activities"])
    return _distinct([_n(n + 1), _n(max(1, n - 1)), _n(f["n_cases"])],
                     _n(n), 3)


def _q_wide_cases(f):
    if not (f.get("n_cases") and f.get("n_events")):
        return None
    return _distinct([_n(f["n_events"]), _n(f.get("n_activities") or 0)],
                     _n(f["n_cases"]), 3)


# ---- the state checks ---------------------------------------------------------

def on_log(f: Facts, label: str) -> bool:
    """Whether the open log is the bundled sample ``label``: the sample
    itself (the app compares the bytes), not a log that shares its name."""
    return bool(f.get("has_log")) and str(f.get("sample") or "") == label


def _d_open(f):
    return "the claims sample is open" if on_log(f, SAMPLE) else None


def _d_wide(f):
    if on_log(f, WIDE) and not f.get("table_pending"):
        return "the wide table is an event log now"
    return None


def _d_variants(f):
    return ("only the most frequent variants are kept"
            if f.get("variant_top") else None)


def _d_renamed(f):
    return "an activity is renamed" if f.get("renamed") else None


def performers_hidden(privacy: Any, performer_attr: Any) -> bool:
    """Whether the privacy step (``pseudonymise`` of the filter spec)
    replaces the values of the performer attribute: ``org:resource`` and
    ``org:role`` have their own switch, any other attribute its row in
    the table. Case IDs alone do not hide a performer."""
    try:
        d = dict(privacy or ())
        actions = dict(d.get("attributes") or ())
    except (TypeError, ValueError):
        return False
    names = [a.strip() for a in str(performer_attr or "").split(",")
             if a.strip()]

    def hidden(a: str) -> bool:
        if a == "org:resource":
            return bool(d.get("resources"))
        if a == "org:role":
            return bool(d.get("roles"))
        return actions.get(a) in ("pseudonymise", "drop")
    return bool(names) and all(hidden(a) for a in names)


def _d_privacy(f):
    return ("the performers on the map are pseudonyms"
            if f.get("privacy_performers") else None)


FIT_TARGET = _guide.FIT_TARGET      # the same as Next steps' card


def _d_fit(f):
    fit = f.get("fit_ratio")
    if f.get("mined") and fit is not None and fit >= FIT_TARGET:
        return f"{_pct(fit)} of the cases fit the map exactly"
    return None


def _d_mined(f):
    return "the model is mined" if f.get("mined") else None


def _d_overlay(f):
    return "the heat-map is on" if f.get("overlay_heat") else None


def _d_costs(f):
    if f.get("cost_columns") or f.get("cost_model"):
        return "the events have a cost"
    return None


def _d_view(view: str, text: str):
    return lambda f: text if _seen(f, view) else None


def _d_split(f):
    a = f.get("split_attr")
    return f"the model is split by {a}" if a else None


def _d_advisor(f):
    v = f.get("split_verdict")
    return f"the split advisor ran (first: {v[0]})" if v else None


def _d_saved(f):
    return "the project was saved" if f.get("ever_saved") else None


def _d_ucm(f):
    return ("the map is shown as a Use Case Map"
            if str(f.get("notation") or "").upper() == "UCM" else None)


def _d_dashboard(f):
    n, before = int(f.get("dashboards") or 0), f.get("dashboards_before")
    # One more than when the mission started: a dashboard made earlier
    # is not this mission's work.
    if before is not None and n > int(before) and _seen(f, "Dashboards"):
        return "a dashboard was added"
    return None


A = _guide.Action

# ---- the catalogue ------------------------------------------------------------
#: Three missions per stage, in the journey's order.
MISSIONS: Tuple[Mission, ...] = (
    # Open
    Mission("open_sample", "open", "Open the claims sample",
            "Open the **Insurance claims** sample: on the start page, or "
            "with **Open…** at the top of the rail.", 1,
            done=_d_open,
            questions=(Question(
                "How many cases (claims) does the log hold?", _q_cases,
                "The log card at the top of the rail gives three numbers: "
                "cases, events and activities."),)),
    Mission("columns", "open", "Check the log's columns",
            "Open **Log columns & costs…** and look at how the log's columns "
            "are read: who performs the work, and what it costs.", 2,
            action=A("Open Log columns & costs…", window="cols"),
            done=_d_open,
            questions=(Question(
                "Which attribute gives the performers drawn on the map?",
                _q_performer_attr,
                "The log card's second chip names it, with a tick."),)),
    Mission("wide_table", "open", "Convert the wide claims table",
            "In **Open…**, choose the **ClaimsWide** sample: one row per "
            "claim, one timestamp column per milestone. **Use the layout "
            "saved with this sample** says which columns are milestones; "
            "**Open log** then turns the table into an event log.", 4,
            action=A("Open…", window="open"), done=_d_wide, log=WIDE,
            questions=(Question(
                "How many events did the table's rows become?",
                _q_wide_events,
                "Each filled milestone of a row is one event: read the "
                "events on the log card."),)),
    # Prepare
    Mission("variants", "prepare", "Keep the main variants",
            "A variant is one order of activities that cases follow. In "
            "**Filter the log…**, tab *Variants*, keep the most frequent "
            "ones, from rank 1 down: for example, ask for the top variants "
            "covering **80** % of the cases. Then **Apply & re-mine**.", 3,
            action=A("Open the Variants filter", window="filter",
                     tab="variants"),
            done=_d_variants),
    Mission("rename", "prepare", "Rename an activity",
            "With **Rename activities…**, give one activity a clearer name. "
            "The map and every table then use it.", 2,
            action=A("Open Rename activities…", window="rename"),
            done=_d_renamed),
    Mission("pseudonymise", "prepare", "Pseudonymise the performers",
            "In **Filter the log…**, tab *Privacy*, turn **Pseudonymise "
            "this log** on. It replaces case IDs and resources at first: "
            "also tick the box of the attribute the map's performers come "
            "from (**Roles**, on this log), then **Apply & re-mine**.", 3,
            action=A("Open the Privacy tab", window="filter", tab="privacy"),
            done=_d_privacy),
    # Mine
    Mission("read_map", "mine", "Read the map",
            "Look at the **Model** view. A task (a cross, in the UCM "
            "notation) is an activity, a box around tasks is a performer, a "
            "fork is a choice. The line above the map says how many cases "
            "follow it exactly.", 3,
            action=A("Open the Model view", view="Model"), done=_d_mined,
            questions=(Question(
                "How many cases fit the map exactly?", _q_fit,
                "The sentence above the map starts with this number."),)),
    Mission("noise", "mine", "Tune the noise threshold",
            "Move the **Noise threshold** in the rail until at least "
            f"{_pct(FIT_TARGET)} of the cases fit the map exactly. A lower "
            "threshold keeps rarer behaviour: the map fits more cases and "
            "grows.", 4,
            action=A("Open the Model view", view="Model"), done=_d_fit),
    Mission("maps", "mine", "Count the maps",
            "A large model is cut into maps: a diamond-shaped **stub** on "
            "one map (or a green **call activity** on a BPMN diagram) opens "
            "another. Click a stub to visit its sub-map.", 3,
            action=A("Open the Model view", view="Model"), done=_d_mined,
            questions=(Question(
                "How many maps is the model drawn on?", _q_maps,
                "Scroll the Model view: each map has its title above it. "
                "The view's first line counts them too."),)),
    # Explain
    Mission("slowest", "explain", "Find the slowest activity",
            "Open **Performance overlay…** and colour the activities by a "
            "time metric: the heat-map makes the slowest one the darkest.", 4,
            action=A("Open Performance overlay…", window="overlay"),
            done=_d_overlay,
            questions=(Question(
                "Which activity has the longest median time?", _q_slowest,
                "Hover an activity for its numbers, or open the model as a "
                "table and sort it by median time."),)),
    Mission("price", "explain", "Price the process",
            "In **Log columns & costs…**, choose the cost columns. Each "
            "event then has a cost, and the map can show it.", 4,
            action=A("Open Log columns & costs…", window="cols"),
            done=_d_costs,
            questions=(Question(
                "Which activity accounts for most of the cost?", _q_costliest,
                "Put *cost* on the activities in Performance overlay…, or "
                "read *Costs by performer* under the map."),)),
    Mission("performers", "explain", "Meet the performers",
            "The **Organisation** view shows who hands work to whom, and "
            "each performer's profile.", 3,
            action=A("Open the Organisation view", view="Organisation"),
            done=_d_view("Organisation", "the Organisation view was opened"),
            questions=(Question(
                "Which performer handles the most events?", _q_busiest,
                "The Performers tab lists them with their events."),)),
    # Compare
    Mission("split", "compare", "Split by a case attribute",
            "With **Split by attribute…**, mine one model per value of a "
            "case attribute, for example the channel a claim came through.", 4,
            action=A("Open Split by attribute…", window="split"),
            done=_d_split),
    Mission("family", "compare", "Compare the members of a family",
            "The **Family** view puts one model per attribute value side by "
            "side, and its Compare tab says what differs between two.", 5,
            action=A("Open the Family view", view="Family"),
            done=_d_view("Family", "the Family view was opened"),
            questions=(Question(
                "Which group's cases take longest, from first event to last?",
                _q_effect,
                "Next steps quotes the attribute value that changes the "
                "cycle time most; the Compare tab shows it too.",
                wording=_w_effect),)),
    Mission("scenarios", "compare", "Turn the map into scenarios",
            "The **Scenarios** view turns the map into scenarios: one per "
            "way through it, with the cases that take it. How many cases "
            "follow the map at all is said in the Model view, above the "
            "map.", 4,
            action=A("Open the Scenarios view", view="Scenarios"),
            done=_d_view("Scenarios", "the Scenarios view was opened")),
    # Share
    Mission("save", "share", "Save the project",
            "**Save…** keeps every setting of this session in a project "
            "file, or in a bundle with the log.", 2,
            action=A("Open Save…", window="save"), done=_d_saved),
    Mission("ucm", "share", "See the map as a Use Case Map",
            "The Model view's toolbar switches between **BPMN** and **UCM**, "
            "the notation jUCMNav opens. The same toolbar exports the map to "
            "jUCMNav, BPMN, SVG or PNG.",
            2, action=A("Open the Model view", view="Model"), done=_d_ucm),
    Mission("dashboard", "share", "Start a dashboard",
            "In **Dashboards**, **✦ Suggest** proposes dashboards from this "
            "log. **Add** a new one, then **Check again** here: a dashboard lives "
            "in your browser, and the app looks when asked. It travels with "
            "the project.", 4,
            action=A("Open the Dashboards view", view="Dashboards"),
            done=_d_dashboard),
)

#: Longer questions on the same log, each needing several features.
CASE_FILES: Tuple[Mission, ...] = (
    Mission("case_slow", CASE, "The slow claims",
            "Find where the time goes, then what is done twice.", 6,
            action=A("Open Performance overlay…", window="overlay"),
            done=_d_overlay,
            story="Customers complain that some claims take far longer than "
                  "others. The manager suspects one step, and some rework.",
            features=("Performance overlay", "Heat-map", "Model table"),
            questions=(
                Question("Which activity has the longest median time?",
                         _q_slowest,
                         "The darkest activity on the heat-map."),
                Question("Which activity is most often done again in the "
                         "same case?", _q_rework,
                         "Put *rework* on the activities in Performance "
                         "overlay…."))),
    Mission("case_unfit", CASE, "The claims that do not fit",
            "Find out how many claims leave the drawn paths: the line "
            "above the map, in the **Model** view, counts those that follow "
            "it.", 6,
            action=A("Open the Model view", view="Model"),
            done=_d_mined,
            story="The map looks tidy, but an auditor asks how many claims "
                  "really followed it.",
            features=("Model", "Fit", "Non-fitting cases"),
            questions=(
                Question("How many cases do not fit the map exactly?",
                         _q_unfit,
                         "In the Model view, the line above the map gives "
                         "those that fit, out of all cases: subtract."),)),
    Mission("case_cost", CASE, "What does a claim cost?",
            "Price the process, then find where the money goes.", 8,
            action=A("Open Log columns & costs…", window="cols"),
            done=_d_costs,
            story="Finance wants the cost of handling claims, by step and by "
                  "performer.",
            features=("Log columns & costs", "Costs by performer",
                      "Performance overlay"),
            questions=(
                Question("Which activity accounts for most of the cost?",
                         _q_costliest,
                         "Put *cost* on the activities in Performance "
                         "overlay…."),
                Question("Which performer accounts for most of the cost?",
                         _q_costly_performer,
                         "*Costs by performer*, under the map, is sorted by "
                         "cost."))),
    Mission("case_handover", CASE, "Who waits for whom?",
            "Find the hand-over that happens most, then the one that makes "
            "work wait.", 6,
            action=A("Open the Organisation view", view="Organisation"),
            done=_d_view("Organisation", "the Organisation view was opened"),
            story="Claims seem to sit between two desks. The manager wants "
                  "to know which hand-over to look at first.",
            features=("Organisation", "Hand-over network", "Delays"),
            questions=(
                Question("Which hand-over of work happens most often?",
                         _q_handover,
                         "The thickest arrow of the hand-over network; the "
                         "table under it is sorted by count."),
                Question("Of these frequent hand-overs, which has the "
                         "longest median delay?", _q_handover_slow,
                         "The hand-over table has a median delay column: "
                         "sort it, or colour the network by delay."))),
    Mission("case_split", CASE, "One process or several?",
            "Ask the split advisor, then compare the groups.", 8,
            action=A("Open Split by attribute…", window="split"),
            done=_d_advisor,
            story="Claims arrive in different ways and for different "
                  "reasons. Is it one process with variations, or several "
                  "processes in one log?",
            features=("Split advisor", "Split by attribute", "Family",
                      "Compare"),
            questions=(
                Question("Which case attribute does the split advisor rank "
                         "first?", _q_advisor,
                         "**Suggest a split** in Split by attribute… lists "
                         "the attributes, the best first."),
                Question("Which group's cases take longest, from first "
                         "event to last?", _q_effect,
                         "The Family view's Compare tab gives each "
                         "member's cycle time.", wording=_w_effect))),
    Mission("case_wide", CASE, "A table that is not a log",
            "In **Open…**, choose the **ClaimsWide** sample, use its saved "
            "layout and open it as an event log. Then read what it "
            "became.", 6,
            action=A("Open…", window="open"), done=_d_wide, log=WIDE,
            story="A colleague sends a spreadsheet: one row per claim, one "
                  "date column per milestone. No event log anywhere.",
            features=("Convert a wide table", "Column mapping", "Log card"),
            questions=(
                Question("How many cases does the converted log hold?",
                         _q_wide_cases,
                         "One row of the table is one case: the log card "
                         "counts them."),
                Question("How many activities did the milestone columns "
                         "become?", _q_wide_activities,
                         "Each milestone column is one activity: the log "
                         "card counts them."))),
)

ALL: Tuple[Mission, ...] = MISSIONS + CASE_FILES

#: What a mission taught, and why the feature is worth knowing: shown when
#: the mission completes.
WHY: Dict[str, str] = {
    "open_sample": "Cases, events and activities are the three numbers to "
                   "read first on any log: they say how much evidence the "
                   "map will rest on.",
    "columns": "The map is only as good as the reading of the columns: the "
               "performer attribute decides the boxes drawn around the "
               "tasks, and the cost columns what a step costs.",
    "wide_table": "Much process data sits in spreadsheets with one row per "
                  "case. Converting it gives an event log without writing "
                  "a line of code.",
    "variants": "A few variants usually cover most cases. Keeping them "
                "gives a map of the usual behaviour that is easy to read; "
                "the rare variants can be studied apart.",
    "rename": "Clear names make a map that others can read, and merging "
              "two spellings of one activity removes a false choice.",
    "pseudonymise": "A log names people. Pseudonyms let you share the "
                    "model, a bundle or a dashboard without naming them. "
                    "It is not anonymisation: rare paths can still point "
                    "to someone.",
    "read_map": "The number of cases that fit says how far to trust the "
                "map: it draws the frequent behaviour, not every case.",
    "noise": "The noise threshold trades simplicity for fit. A lower "
             "threshold draws rarer paths; a higher one draws the main "
             "road.",
    "maps": "Sub-maps keep a large model readable: each map fits a screen, "
            "and a stub or call activity is the door to the next one.",
    "slowest": "A heat-map shows where the time goes at a glance, before "
               "any table is read: the darkest step is where to look "
               "first.",
    "price": "Once events have a cost, every view can answer in money as "
             "well as in time.",
    "performers": "The work of a process is spread over performers: who "
                  "carries the load is the first question on capacity.",
    "split": "One log often holds several behaviours. Splitting by a case "
             "attribute gives one model per group.",
    "family": "Side by side, the members of a family show what a group "
              "does differently, and what it costs in time.",
    "scenarios": "A scenario is one way through the map, with the cases "
                 "that take it: the main paths of the process, each one "
                 "readable and replayable on its own.",
    "save": "A project file reopens the session as it was, and a bundle "
            "carries the log with it: your analysis can be repeated and "
            "shared.",
    "ucm": "The same model reads as BPMN or as a Use Case Map, and opens "
           "in jUCMNav for further modelling.",
    "dashboard": "A dashboard keeps the numbers you care about in one "
                 "place, and travels with the project.",
    "case_slow": "A slow step and rework are the two usual causes of long "
                 "cases, and the overlay finds both without a query.",
    "case_unfit": "Knowing how many cases leave the map tells an auditor "
                  "how much of the reality the picture leaves out.",
    "case_cost": "The same cost reads by step and by performer: where the "
                 "money goes, and who spends it.",
    "case_handover": "Waiting often hides between two people rather than "
                     "in a step. The hand-over network shows it.",
    "case_split": "The advisor ranks the attributes by how much they "
                  "change the behaviour, so a split rests on evidence "
                  "rather than a guess.",
    "case_wide": "A wide table becomes one case per row and one activity "
                 "per milestone column: enough to mine a first map.",
}


def why(m: Mission) -> str:
    """What the mission taught and why it matters."""
    return WHY.get(m.id, "")


def retry(choice: str, hint: str) -> str:
    """What a wrong answer gets: encouragement and a clue, never a flat
    no."""
    return (f"Good try, but it is not *{choice}*. Here is a clue: {hint} "
            "Have another go.")


_PRAISE = ("Well done!", "Nicely done!", "Great work!", "Excellent!",
           "You got it!", "Spot on!")


def praise(state: Mapping[str, Any]) -> str:
    """A word of congratulation, varied with the missions done."""
    return _PRAISE[counts(state)[0] % len(_PRAISE)]
#: The missions whose first step is opening a log: starting one does not
#: open the claims sample.
OPENS_ITS_LOG = ("open_sample", "wide_table", "case_wide")
_BY_ID = {m.id: m for m in ALL}


#: The mission that lets a learner try a "Did you know?" tip (#297): by
#: the tip's source in ``ucm_app.tips.sources`` (a guide card's id, or an
#: extra tip's index). A tip without a row has no link.
TIP_MISSIONS: Dict[str, str] = {
    "main_variants": "variants", "rename": "rename",
    "pseudonymise": "pseudonymise", "performers": "columns",
    "map_costs": "price", "cost_hotspot": "price", "decompose": "maps",
    "heat_map": "slowest", "rework": "case_slow", "costs": "case_cost",
    "non_fitting": "case_unfit", "top_variant": "scenarios",
    "simulate": "scenarios", "handover": "case_handover",
    "handover_pair": "case_handover", "profile": "performers",
    "dashboard": "dashboard", "effect": "family", "family": "family",
    "compare_pair": "family", "split_advisor": "case_split",
    "split_by": "split", "save": "save", "extra:0": "wide_table",
}


def mission_for_tip(tip: str) -> Optional[Mission]:
    """The mission a start-page tip links to, if any."""
    from ucm_app import tips as _tips
    return _BY_ID.get(TIP_MISSIONS.get(_tips.sources().get(tip, ""), ""))


def by_id(mission_id: str) -> Optional[Mission]:
    return _BY_ID.get(mission_id)


def stage_missions(stage: str) -> List[Mission]:
    return [m for m in ALL if m.stage == stage]


def stage_label(stage: str) -> str:
    return "Case file" if stage == CASE else dict(_guide.STAGES)[stage]


# ---- facts --------------------------------------------------------------------

def log_facts(df, cost_columns: Iterable[str] = (),
              resource_attribute: Optional[str] = None,
              calendar: Any = None) -> Dict[str, Any]:
    """The ranked lists the questions read, from the log as the filters
    leave it. The activity numbers are ``compute_performance_stats``'s, the
    source of the Performance overlay, so the answers are the map's own.
    Each list is optional: a failure leaves it out."""
    out: Dict[str, Any] = {}
    if df is None or not len(df):
        return out
    try:
        from pm4py_ucm.algo.performance import compute_performance_stats
        stats = compute_performance_stats(
            df, cost_columns=list(cost_columns) or None,
            resource_attribute=resource_attribute or None, calendar=calendar)
    except Exception:
        return out

    def top(rows, n=4):
        rows = [(str(k), float(v)) for k, v in rows
                if v is not None and float(v) > 0]
        rows.sort(key=lambda r: (-r[1], r[0]))
        # A tie for the first place has no single right answer.
        if len(rows) > 1 and rows[0][1] == rows[1][1]:
            return ()
        return tuple(rows[:n])

    act = stats.activity
    key = ("median_time" if any("median_time" in e for e in act.values())
           else "sojourn_median_time")
    out["tut_slowest"] = top((a, e.get(key)) for a, e in act.items())
    out["tut_frequent"] = top((a, e.get("frequency")) for a, e in act.items())
    out["tut_costliest"] = top(
        (a, e.get("cost_total")) for a, e in act.items())
    perf = stats.performers
    out["tut_performers"] = top((p, e.get("events")) for p, e in perf.items())
    out["tut_performer_cost"] = top(
        (p, e.get("cost")) for p, e in perf.items())
    return out


def handover_facts(net) -> Dict[str, Any]:
    """The hand-over questions' lists, from the network the Organisation
    view draws (``pm4py_ucm.discover_handover``): the most frequent
    hand-overs, and among those the one with the longest median delay."""
    out: Dict[str, Any] = {}
    try:
        edges = list(net.top_edges())[:4]
    except Exception:
        return out

    def label(e):
        return f"{e.source} \u2192 {e.target}"

    if len(edges) >= 2 and edges[0].count != edges[1].count:
        out["tut_handover"] = tuple((label(e), float(e.count)) for e in edges)
    timed = sorted((e for e in edges if e.median_delay is not None),
                   key=lambda e: (-float(e.median_delay), label(e)))
    if len(timed) >= 2 and timed[0].median_delay != timed[1].median_delay:
        out["tut_handover_slow"] = (tuple(label(e) for e in timed[1:]),
                                    label(timed[0]))
    return out


# What a run observed, as the facts the missions read (#306). Pure: the app
# gathers the inputs, and writes what a run records (the view it shows, the
# dashboard mission's baseline) in steps of its own before calling `facts`.

def wants_lists(state: Optional[Mapping[str, Any]]) -> bool:
    """Whether the ranked lists are needed: only while a mission with
    questions runs, since they cost a pass over the log."""
    running = by_id((state or {}).get("active") or "")
    return running is not None and bool(running.questions)


def dashboards_count(guide_facts: Mapping[str, Any], stored: Any) -> int:
    """The dashboards there are: the larger of Next steps' count and the
    count in the browser's last snapshot (``stored``). The tutorial looks
    before the view bar, where a run has not gathered its dashboards yet."""
    return max(int(guide_facts.get("dashboards") or 0), int(stored or 0))


def dashboard_baseline(previous: Optional[Mapping[str, Any]], *,
                       log_hash: Any, count: int,
                       on_dashboards_view: bool) -> Dict[str, Any]:
    """The next baseline of the dashboard mission, which wants one more
    dashboard than there were: ``before`` follows the count until the
    Dashboards view shows (a dashboard is added there), then is kept.
    Another log starts again. ``previous`` is left as it is."""
    if not previous or previous.get("log") != log_hash:
        d = {"log": log_hash, "armed": False, "before": count}
    else:
        d = dict(previous)
    if not d["armed"]:
        d["before"] = count
        d["armed"] = bool(on_dashboards_view)
    return d


def facts(guide_facts: Mapping[str, Any], *, log_hash: Any, log_name: Any,
          sample: str, replay_total: Any, replay_fitting: Any,
          saved_hash: Any, views_seen: Iterable[str], dashboards_stored: Any,
          dashboards_before: Optional[int], variant_ranks: Any, privacy: Any,
          performer_attr: Any, lists: Optional[Mapping[str, Any]] = None,
          handover: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """The facts the missions read, for an open log: those of Next steps
    (``guide_facts``, copied) and the tutorial's own.

    - ``log_hash``, ``log_name``: the open log. ``sample``: the bundled
      sample it is ("" for any other log).
    - ``replay_total``, ``replay_fitting``: the replay's two counts, not
      the log's case count (with *Drop the cases on removed paths* the map
      is mined and replayed on fewer cases). No total, or zero: no replay,
      and neither ``fit_total`` nor ``fit_cases`` is a fact. A total
      without a fitting count reads as no case fitting.
    - ``saved_hash``: the log whose project was last saved in this
      session. ``ever_saved`` is about this log and this session: Next
      steps counts a project opened as saved, the Save mission does not.
    - ``views_seen``: the views seen on this log, the one this run shows
      included (Next steps keeps its own, on any log).
    - ``dashboards_stored``: see :func:`dashboards_count`.
      ``dashboards_before``: the baseline (:func:`dashboard_baseline`)
      while the dashboard mission runs, else ``None`` (not a fact then).
    - ``variant_ranks``, ``privacy``: ``variant_ranks`` and
      ``pseudonymise`` of the filter in force; ``performer_attr``: the
      performer attribute.
    - ``lists``, ``handover``: the ranked lists (:func:`log_facts`) and the
      hand-over lists (:func:`handover_facts`) when the app computed them
      (:func:`wants_lists`), added last and in that order.
    """
    f = dict(guide_facts)
    f.setdefault("log_name", log_name)
    f["sample"] = sample
    if replay_total:
        f["fit_total"] = int(replay_total)
        f["fit_cases"] = int(replay_fitting or 0)
    f["ever_saved"] = bool(log_hash) and saved_hash == log_hash
    f["variant_top"] = bool(variant_ranks) and int(variant_ranks[0]) == 1
    f["privacy_performers"] = performers_hidden(privacy, performer_attr)
    f["views_seen"] = tuple(sorted(views_seen))
    f["dashboards"] = dashboards_count(f, dashboards_stored)
    if dashboards_before is not None:
        f["dashboards_before"] = dashboards_before
    if lists:
        f.update(lists)
    if handover:
        f.update(handover)
    return f


def ask(m: Mission, f: Facts, index: int) -> Optional[Tuple[List[str], str]]:
    """Question ``index`` of a mission: its options in a fixed order that
    does not give the right one away, and the right one; ``None`` while the
    facts cannot answer it."""
    got = m.questions[index].choices(f)
    if not got:
        return None
    options, right = list(got[0]), str(got[1])
    options.sort(key=lambda o: hashlib.sha256(
        f"{m.id}:{index}:{o}".encode("utf-8")).hexdigest())
    return options, right


def detected(m: Mission, f: Facts) -> Optional[str]:
    """What the state check found ("" for a mission without one), or
    ``None`` while the state is not reached."""
    return "" if m.done is None else m.done(f)


# ---- the learner's state ------------------------------------------------------

#: The events of the activity log (#301).
EVENTS = ("opened", "detected", "answered", "show_me", "skipped", "left",
          "completed")


def _now(now: Optional[_dt.datetime] = None) -> str:
    t = now or _dt.datetime.now(_dt.timezone.utc)
    return t.astimezone(_dt.timezone.utc).isoformat(timespec="seconds")


def new_state() -> Dict[str, Any]:
    return {"v": 1, "learner": uuid.uuid4().hex[:12], "name": "",
            "done": {}, "events": [], "active": None, "answers": {},
            "detected": []}


def record(state: Dict[str, Any], mission_id: str, event: str,
           detail: str = "", now: Optional[_dt.datetime] = None) -> None:
    m = by_id(mission_id)
    state["events"].append({
        "id": uuid.uuid4().hex[:16], "t": _now(now), "mission": mission_id,
        "stage": stage_label(m.stage) if m else "", "event": event,
        "detail": str(detail)})


def start(state: Dict[str, Any], mission_id: str, now=None) -> None:
    if by_id(mission_id) is None:
        return
    state["active"] = mission_id
    state["answers"] = {}
    state["detected"] = [d for d in state.get("detected", [])
                         if d != mission_id]
    record(state, mission_id, "opened", now=now)


def leave(state: Dict[str, Any], now=None) -> None:
    if state.get("active"):
        record(state, state["active"], "left", now=now)
    state["active"] = None


def skip(state: Dict[str, Any], now=None) -> Optional[str]:
    """Skip the running mission; returns the next one's id."""
    cur = state.get("active")
    if not cur:
        return None
    record(state, cur, "skipped", now=now)
    state["active"] = None
    nxt = next_mission(state, after=cur)
    return nxt.id if nxt else None


def is_done(state: Mapping[str, Any], mission_id: str) -> bool:
    return mission_id in (state.get("done") or {})


def answer(state: Dict[str, Any], f: Facts, index: int, choice: str,
           now=None) -> Optional[bool]:
    """Record an answer to question ``index`` of the running mission;
    ``True`` when it is the right one."""
    m = by_id(state.get("active") or "")
    got = ask(m, f, index) if m and index < len(m.questions) else None
    if not got:
        return None
    ok = str(choice) == got[1]
    record(state, m.id, "answered",
           f"q{index + 1}: {choice} ({'right' if ok else 'wrong'})", now=now)
    state.setdefault("answers", {})[str(index)] = {
        "choice": str(choice), "right": ok}
    return ok


def solved(state: Mapping[str, Any], m: Mission, f: Facts, index: int
           ) -> bool:
    """Whether question ``index`` is answered right **on the facts as they
    are now**: the choice kept is compared with today's right answer, so
    an answer given before a filter changed the numbers does not stand."""
    given = (state.get("answers") or {}).get(str(index)) or {}
    got = ask(m, f, index)
    # Right when it was given, and still right: a wrong choice that the
    # log later makes right is not an answer.
    return (bool(got) and bool(given.get("right"))
            and str(given.get("choice")) == got[1])


def refresh(state: Dict[str, Any], f: Facts, now=None) -> Optional[str]:
    """Called on every run: note a state the app has just detected, and
    complete the running mission once its state holds and every question
    is answered right. Returns the id of a mission completed now."""
    m = by_id(state.get("active") or "")
    if m is None:
        return None
    found = detected(m, f)
    # On the mission's own sample only: a rename or a filter on another
    # log is not this mission's work.
    if found is None or not on_log(f, m.log):
        return None
    if m.done is not None and m.id not in state.setdefault("detected", []):
        state["detected"].append(m.id)
        record(state, m.id, "detected", found, now=now)
    if all(solved(state, m, f, i) for i in range(len(m.questions))):
        state["done"][m.id] = _now(now)
        record(state, m.id, "completed", now=now)
        return m.id
    return None


def counts(state: Mapping[str, Any]) -> Tuple[int, int]:
    return sum(1 for m in ALL if is_done(state, m.id)), len(ALL)


def stage_counts(state: Mapping[str, Any], stage: str) -> Tuple[int, int]:
    ms = stage_missions(stage)
    return sum(1 for m in ms if is_done(state, m.id)), len(ms)


def next_mission(state: Mapping[str, Any], after: Optional[str] = None
                 ) -> Optional[Mission]:
    """The first mission not done, looking after ``after`` first."""
    ids = [m.id for m in ALL]
    order = list(ALL)
    if after in ids:
        i = ids.index(after) + 1
        order = order[i:] + order[:i]
    return next((m for m in order if not is_done(state, m.id)
                 and m.id != after), None)


# ---- the progress file (#300) -------------------------------------------------
# Lightly scrambled: compressed JSON in base64 behind a header line. It
# keeps the file from being edited by accident. It is not a security
# feature: there is no signature and nothing is verified.

MAGIC = "PM4Py-UCM tutorial progress"


def dump(state: Mapping[str, Any]) -> bytes:
    keep = {k: state.get(k) for k in ("v", "learner", "name", "done",
                                      "events")}
    blob = base64.b64encode(zlib.compress(json.dumps(
        keep, sort_keys=True).encode("utf-8"), 9)).decode("ascii")
    lines = [blob[i:i + 76] for i in range(0, len(blob), 76)]
    return (f"{MAGIC} {keep.get('v', 1)}\n" + "\n".join(lines)
            + "\n").encode("ascii")


def load(data: bytes) -> Dict[str, Any]:
    """Read a progress file; ``ValueError`` (with a message for the user)
    when it is not one, is damaged, or comes from a newer version."""
    try:
        text = data.decode("ascii")
        head, _, body = text.partition("\n")
    except Exception:
        raise ValueError("This is not a tutorial progress file.")
    if not head.startswith(MAGIC):
        raise ValueError("This is not a tutorial progress file.")
    try:
        version = int(head[len(MAGIC):].strip() or 0)
    except ValueError:
        version = 0
    if version > 1:
        raise ValueError("This progress file was written by a newer version "
                         "of the app.")
    try:
        raw = json.loads(zlib.decompress(base64.b64decode(
            "".join(body.split()), validate=True)).decode("utf-8"))
        state = new_state()
        state["learner"] = str(raw["learner"])[:40]
        state["name"] = str(raw.get("name") or "")[:80]
        state["done"] = {str(k): str(v) for k, v in dict(raw["done"]).items()
                         if by_id(str(k))}
        state["events"] = [
            {**({"id": str(e["id"])[:32]} if e.get("id") else {}),
             "t": str(e["t"]), "mission": str(e["mission"]),
             "stage": str(e.get("stage", "")), "event": str(e["event"]),
             "detail": str(e.get("detail", ""))}
            for e in list(raw["events"]) if str(e.get("event")) in EVENTS]
        return state
    except Exception:
        raise ValueError("This progress file is damaged and cannot be read.")


def _event_keys(events: Iterable[Mapping[str, Any]]) -> List[Any]:
    """One key per event, the same wherever the event travels: its id, or
    for an event written before ids existed its content and its rank among
    the identical ones of its file (two attempts in the same second are
    two events)."""
    seen: Dict[Any, int] = {}
    keys: List[Any] = []
    for e in events:
        if e.get("id"):
            keys.append(("id", e["id"]))
            continue
        base = (e["t"], e["mission"], e["event"], e["detail"])
        seen[base] = seen.get(base, 0) + 1
        keys.append((*base, seen[base]))
    return keys


def merge(state: Dict[str, Any], other: Mapping[str, Any]) -> int:
    """Add a loaded state to ``state``; returns how many missions it added.
    Every event is kept once: loading a file twice changes nothing the
    second time, and two identical attempts stay two."""
    added = 0
    for k, when in (other.get("done") or {}).items():
        if k not in state["done"]:
            state["done"][k] = when
            added += 1
        else:
            state["done"][k] = min(state["done"][k], when)
    if not state["events"] and other.get("learner"):
        state["learner"] = other["learner"]     # carry on as that learner
    if other.get("name") and not state.get("name"):
        state["name"] = other["name"]
    seen = set(_event_keys(state["events"]))
    theirs = list(other.get("events") or ())
    for e, key in zip(theirs, _event_keys(theirs)):
        if key not in seen:
            seen.add(key)
            state["events"].append(dict(e))
    state["events"].sort(key=lambda e: e["t"])
    return added


def has_progress(state: Optional[Mapping[str, Any]]) -> bool:
    return bool(state) and bool(state.get("done") or state.get("events"))


def adopt(state: Dict[str, Any], other: Mapping[str, Any],
          own: bool = False) -> Optional[int]:
    """Take in progress that came with something else than a progress file
    the learner chose: this browser's storage (``own``), or a project
    being opened. Returns the missions added, or ``None`` when it is left
    out.

    A project may be someone else's (a teacher's, a colleague's): its
    progress is taken only by a session that has none of its own, or by
    the learner who saved it. Loading a progress file by hand always
    merges (:func:`merge`)."""
    if not has_progress(other):
        return None
    if not (own or not has_progress(state)
            or state.get("learner") == other.get("learner")):
        return None
    return merge(state, other)


# ---- the activity log and the summary (#301) ----------------------------------

CSV_COLUMNS = ("learner", "mission", "stage", "event", "timestamp", "detail")


def events_csv(state: Mapping[str, Any]) -> str:
    """One row per event: the learner id is the case."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for e in state.get("events") or ():
        m = by_id(e["mission"])
        w.writerow([state.get("learner", ""), m.title if m else e["mission"],
                    e["stage"], e["event"], e["t"], e["detail"]])
    return buf.getvalue()


def mission_rows(state: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """One row per completed mission, derived from the events: its first
    ``opened`` and its ``completed``, and the answers it took."""
    rows = []
    for mid, when in sorted((state.get("done") or {}).items(),
                            key=lambda kv: kv[1]):
        m = by_id(mid)
        if m is None:
            continue
        ev = [e for e in state.get("events") or () if e["mission"] == mid
              and e["t"] <= when]
        opened = [e["t"] for e in ev if e["event"] == "opened"]
        answers = [e for e in ev if e["event"] == "answered"]
        rows.append({"mission": m.title, "stage": stage_label(m.stage),
                     "start": opened[0] if opened else when, "end": when,
                     "answers": len(answers),
                     "wrong": sum(1 for e in answers
                                  if e["detail"].endswith("(wrong)"))})
    return rows


def _when(iso: str) -> str:
    return iso[:19].replace("T", " ")


def summary_html(state: Mapping[str, Any], issued: Optional[str] = None
                 ) -> str:
    """A readable page of what was done, and when."""
    e = _html.escape
    done, total = counts(state)
    tiles = "".join(
        f"<div class='tile'>{e(label)}<b>{a} / {b}</b></div>"
        for label, (a, b) in
        [(lab, stage_counts(state, sid)) for sid, lab in _guide.STAGES]
        + [("Case files", stage_counts(state, CASE))])
    rows = "".join(
        f"<tr><th scope='row'>{e(r['mission'])}</th><td>{e(r['stage'])}</td>"
        f"<td>{e(_when(r['start']))}</td><td>{e(_when(r['end']))}</td>"
        f"<td>{r['answers']}</td><td>{r['wrong']}</td></tr>"
        for r in mission_rows(state))
    badges = ", ".join(b[1] for b in BADGES if b[0] in earned(state)) or "none yet"
    name = e(state.get("name") or "") or "&mdash;"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>PM4Py-UCM tutorial summary</title>
<style>
body{{font-family:system-ui,sans-serif;color:#262730;max-width:760px;
margin:32px auto;padding:0 20px}}
h1{{font-size:26px;margin:4px 0 12px}} .k{{color:#4a2380;font-weight:700}}
.m{{color:#5c5f6a;font-size:13px}}
.who{{display:flex;gap:28px;flex-wrap:wrap;margin-bottom:14px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));
gap:6px;margin-bottom:14px}}
.tile{{border:1px solid #c9b3e8;border-radius:8px;padding:6px 4px;
text-align:center;font-size:13px;background:#faf7fd}}
.tile b{{display:block;font-size:16px;color:#4a2380}}
table{{width:100%;border-collapse:collapse;font-size:13px;margin-top:6px}}
th,td{{padding:5px 7px;text-align:left;border-bottom:1px solid #e6e4dd}}
thead th{{background:#f5effc;color:#4a2380}}
</style></head><body>
<div class="k">PM4Py-UCM · tutorial summary</div>
<h1>{done} of {total} completed</h1>
<div class="who">
<div><div class="m">Name (optional)</div><b>{name}</b></div>
<div><div class="m">Learner id (random)</div><b>{e(str(state.get('learner', '')))}</b></div>
<div><div class="m">Issued (UTC)</div><b>{e(_when(issued or _now()))}</b></div>
</div>
<div class="tiles">{tiles}</div>
<p><b>Badges:</b> {e(badges)}</p>
<h2 style="font-size:17px">What was done, and when</h2>
<table><thead><tr><th scope="col">Activity</th><th scope="col">Stage</th>
<th scope="col">Start (UTC)</th><th scope="col">End (UTC)</th>
<th scope="col">Answers given</th><th scope="col">Wrong ones</th></tr></thead>
<tbody>{rows or '<tr><td>Nothing yet.</td><td></td><td></td><td></td><td></td><td></td></tr>'}</tbody></table>
<p class="m">Times come from the clock of the computer that ran the app. The
activity log (CSV) holds the same work as finer events, each answer chosen
among them, with the learner id as the case.</p>
</body></html>
"""


# ---- badges and the journey picture (#299) ------------------------------------

def _stage_done(stage: str):
    return lambda s: stage_counts(s, stage)[0] == stage_counts(s, stage)[1]


#: (id, title, how it is earned, icon as SVG paths on a 24 px grid, test).
BADGES: Tuple[Tuple[str, str, str, str, Callable[[Mapping], bool]], ...] = (
    ("opener", "Opener", "Finish the Open stage",
     '<path d="M3 19V6h6l2 2h10v3"/><path d="M3 19l3-8h16l-3 8z"/>',
     _stage_done("open")),
    ("gardener", "Gardener", "Finish the Prepare stage",
     '<path d="M12 21v-9"/><path d="M12 12c0-4-3-7-8-7 0 4 3 7 8 7z"/>'
     '<path d="M12 15c0-3 3-5 7-5 0 3-3 5-7 5z"/>', _stage_done("prepare")),
    ("cartographer", "Cartographer", "Finish the Mine stage",
     '<path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z"/><path d="M9 4v14M15 6v14"/>',
     _stage_done("mine")),
    ("analyst", "Analyst", "Finish the Explain stage",
     '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>', _stage_done("explain")),
    ("comparer", "Comparer", "Finish the Compare stage",
     '<rect x="3" y="5" width="8" height="14" rx="1"/>'
     '<rect x="13" y="5" width="8" height="14" rx="1"/>'
     '<path d="M5.5 9h3M5.5 12h3M15.5 9h3M15.5 15h3"/>',
     _stage_done("compare")),
    ("detective", "Detective", "Solve every case file",
     '<circle cx="10" cy="10" r="6"/><path d="M15 15l6 6"/>',
     _stage_done(CASE)),
    ("storyteller", "Storyteller", "Finish the Share stage",
     '<path d="M4 5h16v11H10l-6 4z"/><path d="M8 9h8M8 12h5"/>',
     _stage_done("share")),
)


#: The stage whose completion earns each badge.
BADGE_STAGE: Dict[str, str] = {
    "opener": "open", "gardener": "prepare", "cartographer": "mine",
    "analyst": "explain", "comparer": "compare", "detective": CASE,
    "storyteller": "share"}


def earned(state: Mapping[str, Any]) -> List[str]:
    return [b[0] for b in BADGES if b[4](state)]


#: The tutorial's purple, light and dark: (pale, mid, ink, fill, on-fill,
#: grey ink, path grey, text).
PALETTE = {
    "light": ("#f5effc", "#e4d6f5", "#4a2380", "#6b36a8", "#ffffff",
              "#5c5f6a", "#c9ccd4", "#262730"),
    "dark": ("#2a1f3d", "#3b2a5a", "#d9c2ff", "#b58cf0", "#1a0f2e",
             "#a5a099", "#4a4f5a", "#f0eee9"),
}


def _two_lines(text: str, width: int) -> List[str]:
    """``text`` on one line, or broken at a space into two."""
    if len(text) <= width:
        return [text]
    cut = text.rfind(" ", 0, width + 1)
    if cut <= 0:
        cut = width
    first, rest = text[:cut], text[cut:].strip()
    return [first, rest if len(rest) <= width else rest[:width - 1] + "…"]


def journey_svg(state: Mapping[str, Any], theme: str = "light") -> str:
    """The tutorial as a Use Case Map: a start point, one cross
    (responsibility) per stage with its missions under it, an end bar."""
    pale, mid, ink, fill, _on, grey, line, text = PALETTE.get(
        theme, PALETTE["light"])
    e = _html.escape
    stages = [(sid, lab) for sid, lab in _guide.STAGES] + [(CASE, "Case files")]
    col, left, top = 150, 40, 70
    width = left * 2 + col * len(stages)
    rows = max(len(stage_missions(s)) for s, _ in stages)
    step = 34                      # a mission: up to two lines of text
    height = top + 44 + rows * step + 8
    active = state.get("active")
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
           f'height="{height}" viewBox="0 0 {width} {height}" '
           f'font-family="sans-serif" role="img" '
           f'aria-label="The tutorial journey">',
           f'<rect width="{width}" height="{height}" rx="10" fill="{pale}"/>',
           f'<line x1="{left}" y1="{top}" x2="{width - left}" y2="{top}" '
           f'stroke="{line}" stroke-width="4"/>']
    # Missions are taken in any order: a stage's stretch of the path turns
    # purple when that stage is finished, wherever it is.
    for i, (sid, _lab) in enumerate(stages):
        a, b = stage_counts(state, sid)
        if a == b:
            out.append(f'<line x1="{left + col * i}" y1="{top}" '
                       f'x2="{left + col * (i + 1)}" y2="{top}" '
                       f'stroke="{fill}" stroke-width="4"/>')
    out.append(f'<circle cx="{left}" cy="{top}" r="9" fill="{text}"/>')
    out.append(f'<rect x="{width - left - 3}" y="{top - 15}" width="6" '
               f'height="30" fill="{text}"/>')
    for i, (sid, lab) in enumerate(stages):
        cx = left + col * i + col / 2
        a, b = stage_counts(state, sid)
        colour = ink if a else grey
        out.append(f'<text x="{cx}" y="{top - 30}" text-anchor="middle" '
                   f'font-size="15" font-weight="700" fill="{colour}">'
                   f'{e(lab)} {a}/{b}</text>')
        s = 8
        out.append(f'<path d="M{cx - s} {top - s}L{cx + s} {top + s}M{cx - s} '
                   f'{top + s}L{cx + s} {top - s}" stroke="{colour}" '
                   f'stroke-width="3.5" stroke-linecap="round"/>')
        for j, m in enumerate(stage_missions(sid)):
            y = top + 44 + j * step
            done = is_done(state, m.id)
            lines = _two_lines(("✓ " if done else "") + m.title, 22)
            if m.id == active:
                out.append(f'<rect x="{cx - col / 2 + 4}" y="{y - 14}" '
                           f'width="{col - 8}" height="{step - 3}" rx="5" '
                           f'fill="{mid}"/>')
            for k, text_line in enumerate(lines):
                out.append(
                    f'<text x="{cx}" y="{y + k * 13}" text-anchor="middle" '
                    f'font-size="11.5" '
                    f'fill="{ink if done or m.id == active else grey}" '
                    f'font-weight="{700 if m.id == active else 400}">'
                    f'{e(text_line)}</text>')
    out.append("</svg>")
    return "".join(out)


def badges_svg(state: Mapping[str, Any], theme: str = "light") -> str:
    """The badges in a row: a drawn icon in a circle, filled when earned
    and dashed when not, with its name and how to earn it."""
    pale, _mid, ink, fill, on_fill, grey, _line, text = PALETTE.get(
        theme, PALETTE["light"])
    e = _html.escape
    got = set(earned(state))
    col, height = 150, 118
    width = col * len(BADGES)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
           f'height="{height}" viewBox="0 0 {width} {height}" '
           f'font-family="sans-serif" role="img" aria-label="Badges">']
    for i, (bid, title, how, icon, _test) in enumerate(BADGES):
        cx, cy, r = col * i + col / 2, 34, 24
        has = bid in got
        if has:
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}"/>')
        else:
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{r - 1}" fill="none" '
                       f'stroke="{grey}" stroke-width="2" '
                       f'stroke-dasharray="5 4"/>')
        out.append(f'<g transform="translate({cx - 12} {cy - 12})" fill="none" '
                   f'stroke="{on_fill if has else grey}" stroke-width="1.8" '
                   f'stroke-linecap="round" stroke-linejoin="round">'
                   f'{icon}</g>')
        out.append(f'<text x="{cx}" y="80" text-anchor="middle" font-size="13" '
                   f'font-weight="700" fill="{ink if has else text}">'
                   f'{e(title)}{" ✓" if has else ""}</text>')
        out.append(f'<text x="{cx}" y="98" text-anchor="middle" font-size="10.5" '
                   f'fill="{grey}">{e(how)}</text>')
    out.append("</svg>")
    return "".join(out)
