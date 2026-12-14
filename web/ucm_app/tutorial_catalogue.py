"""The tutorial's catalogue (#294, #298): the missions and case files as
data, with the questions and the state checks they are made of.

A mission's right answers are computed from the facts
(:mod:`ucm_app.tutorial_facts`), never typed in. Reached through
:mod:`ucm_app.tutorial`, which gathers the tutorial's modules.

Pure (no Streamlit).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import (Any, Callable, Dict, Iterable, List,
                    Mapping, Optional, Sequence, Tuple)

from ucm_app import guide as _guide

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
    #: What it taught and why the feature is worth knowing: shown when the
    #: mission completes.
    why: str = ""
    #: The "Did you know?" tips it lets a learner try (#297), each by its
    #: source in ``ucm_app.tips.sources`` (a guide card's id, or an extra
    #: tip's index). Several tips may lead to one mission.
    tips: Tuple[str, ...] = ()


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


#: A step over a weekend, and the calendar it is read on: the costs
#: notebook's Exercise 1 (``ex-cost-1-q``), which the curriculum links as
#: equivalent. Same timestamps, same week, same library call.
WEEKEND = ("2026-03-06 16:00", "2026-03-09 10:00")
WEEKEND_WEEK = "09:00-17:00"        # Monday to Friday


def _q_weekend(f):
    # Its numbers come from no log, but a question waits for one like any
    # other: on empty facts nothing is asked.
    if not f.get("has_log"):
        return None
    try:
        import pandas as pd
        from pm4py_ucm.util.timing import BusinessCalendar
        start, end = (pd.Timestamp(x) for x in WEEKEND)
        calendar = BusinessCalendar(
            week={day: WEEKEND_WEEK for day in range(5)})
        worked = calendar.worked_seconds(start, end) / 3600
        elapsed = (end - start) / pd.Timedelta(hours=1)
    except Exception:
        return None

    def hours(x):
        return f"{x:g} h"
    # Around the clock; the weekend taken out but not the nights; two
    # whole working days.
    return _distinct([hours(elapsed), hours(elapsed - 48), hours(16)],
                     hours(worked), 3)


def _slowest_on_both_clocks(f):
    """``(activity, median on the working clock, median around the
    clock)`` in seconds, once the working clock is on."""
    both = f.get("tut_slowest_clocks")
    return both if f.get("working_clock") and both else None


def _q_working_time(f):
    both = _slowest_on_both_clocks(f)
    if not both:
        return None
    _, working, wall = both
    # No change; weekends taken out only; a third of every day.
    return _distinct([_guide._dur(wall), _guide._dur(wall * 5 / 7),
                      _guide._dur(wall / 3)], _guide._dur(working), 3)


def _w_working_time(f):
    both = _slowest_on_both_clocks(f)
    if not both:
        return None
    name, _, wall = both
    return (f"{name} is the slowest activity: around the clock, its median "
            f"time is {_guide._dur(wall)}. What is it on the working clock?")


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


def _d_clock(f):
    return ("durations are counted on the working clock"
            if f.get("working_clock") else None)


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
                "cases, events and activities."),),
            why=("Cases, events and activities are the three numbers to read "
                 "first on any log: they say how much evidence the map will "
                 "rest on.")),
    Mission("columns", "open", "Check the log's columns",
            "Open **Log columns & costs…** and look at how the log's columns "
            "are read: who performs the work, and what it costs.", 2,
            action=A("Open Log columns & costs…", window="cols"),
            done=_d_open,
            questions=(Question(
                "Which attribute gives the performers drawn on the map?",
                _q_performer_attr,
                "The log card's second chip names it, with a tick."),),
            why=("The map is only as good as the reading of the columns: the "
                 "performer attribute decides the boxes drawn around the "
                 "tasks, and the cost columns what a step costs."),
            tips=("performers",)),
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
                "events on the log card."),),
            why=("Much process data sits in spreadsheets with one row per "
                 "case. Converting it gives an event log without writing a "
                 "line of code."),
            tips=("extra:0",)),
    # Prepare
    Mission("variants", "prepare", "Keep the main variants",
            "A variant is one order of activities that cases follow. In "
            "**Filter the log…**, tab *Variants*, keep the most frequent "
            "ones, from rank 1 down: for example, ask for the top variants "
            "covering **80** % of the cases. Then **Apply & re-mine**.", 3,
            action=A("Open the Variants filter", window="filter",
                     tab="variants"),
            done=_d_variants,
            why=("A few variants usually cover most cases. Keeping them gives "
                 "a map of the usual behaviour that is easy to read; the rare "
                 "variants can be studied apart."),
            tips=("main_variants",)),
    Mission("rename", "prepare", "Rename an activity",
            "With **Rename activities…**, give one activity a clearer name. "
            "The map and every table then use it.", 2,
            action=A("Open Rename activities…", window="rename"),
            done=_d_renamed,
            why=("Clear names make a map that others can read, and merging "
                 "two spellings of one activity removes a false choice."),
            tips=("rename",)),
    Mission("pseudonymise", "prepare", "Pseudonymise the performers",
            "In **Filter the log…**, tab *Privacy*, turn **Pseudonymise "
            "this log** on. It replaces case IDs and resources at first: "
            "also tick the box of the attribute the map's performers come "
            "from (**Roles**, on this log), then **Apply & re-mine**.", 3,
            action=A("Open the Privacy tab", window="filter", tab="privacy"),
            done=_d_privacy,
            why=("A log names people. Pseudonyms let you share the model, a "
                 "bundle or a dashboard without naming them. It is not "
                 "anonymisation: rare paths can still point to someone."),
            tips=("pseudonymise",)),
    # Mine
    Mission("read_map", "mine", "Read the map",
            "Look at the **Model** view. A task (a cross, in the UCM "
            "notation) is an activity, a box around tasks is a performer, a "
            "fork is a choice. The line above the map says how many cases "
            "follow it exactly.", 3,
            action=A("Open the Model view", view="Model"), done=_d_mined,
            questions=(Question(
                "How many cases fit the map exactly?", _q_fit,
                "The sentence above the map starts with this number."),),
            why=("The number of cases that fit says how far to trust the map: "
                 "it draws the frequent behaviour, not every case.")),
    Mission("noise", "mine", "Tune the noise threshold",
            "Move the **Noise threshold** in the rail until at least "
            f"{_pct(FIT_TARGET)} of the cases fit the map exactly. A lower "
            "threshold keeps rarer behaviour: the map fits more cases and "
            "grows.", 4,
            action=A("Open the Model view", view="Model"), done=_d_fit,
            why=("The noise threshold trades simplicity for fit. A lower "
                 "threshold draws rarer paths; a higher one draws the main "
                 "road.")),
    Mission("maps", "mine", "Count the maps",
            "A large model is cut into maps: a diamond-shaped **stub** on "
            "one map (or a green **call activity** on a BPMN diagram) opens "
            "another. Click a stub to visit its sub-map.", 3,
            action=A("Open the Model view", view="Model"), done=_d_mined,
            questions=(Question(
                "How many maps is the model drawn on?", _q_maps,
                "Scroll the Model view: each map has its title above it. "
                "The view's first line counts them too."),),
            why=("Sub-maps keep a large model readable: each map fits a "
                 "screen, and a stub or call activity is the door to the next "
                 "one."),
            tips=("decompose",)),
    # Explain
    Mission("slowest", "explain", "Find the slowest activity",
            "Open **Performance overlay…** and colour the activities by a "
            "time metric: the heat-map makes the slowest one the darkest.", 4,
            action=A("Open Performance overlay…", window="overlay"),
            done=_d_overlay,
            questions=(Question(
                "Which activity has the longest median time?", _q_slowest,
                "Hover an activity for its numbers, or open the model as a "
                "table and sort it by median time."),),
            why=("A heat-map shows where the time goes at a glance, before "
                 "any table is read: the darkest step is where to look "
                 "first."),
            tips=("heat_map",)),
    Mission("price", "explain", "Price the process",
            "In **Log columns & costs…**, choose the cost columns. Each "
            "event then has a cost, and the map can show it.", 4,
            action=A("Open Log columns & costs…", window="cols"),
            done=_d_costs,
            questions=(Question(
                "Which activity accounts for most of the cost?", _q_costliest,
                "Put *cost* on the activities in Performance overlay…, or "
                "read *Costs by performer* under the map."),),
            why=("Once events have a cost, every view can answer in money as "
                 "well as in time."),
            tips=("map_costs", "cost_hotspot")),
    Mission("performers", "explain", "Meet the performers",
            "The **Organisation** view shows who hands work to whom, and "
            "each performer's profile.", 3,
            action=A("Open the Organisation view", view="Organisation"),
            done=_d_view("Organisation", "the Organisation view was opened"),
            questions=(Question(
                "Which performer handles the most events?", _q_busiest,
                "The Performers tab lists them with their events."),),
            why=("The work of a process is spread over performers: who "
                 "carries the load is the first question on capacity."),
            tips=("profile",)),
    # Compare
    Mission("split", "compare", "Split by a case attribute",
            "With **Split by attribute…**, mine one model per value of a "
            "case attribute, for example the channel a claim came through.", 4,
            action=A("Open Split by attribute…", window="split"),
            done=_d_split,
            why=("One log often holds several behaviours. Splitting by a case "
                 "attribute gives one model per group."),
            tips=("split_by",)),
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
                wording=_w_effect),),
            why=("Side by side, the members of a family show what a group "
                 "does differently, and what it costs in time."),
            tips=("effect", "family", "compare_pair")),
    Mission("scenarios", "compare", "Turn the map into scenarios",
            "The **Scenarios** view turns the map into scenarios: one per "
            "way through it, with the cases that take it. How many cases "
            "follow the map at all is said in the Model view, above the "
            "map.", 4,
            action=A("Open the Scenarios view", view="Scenarios"),
            done=_d_view("Scenarios", "the Scenarios view was opened"),
            why=("A scenario is one way through the map, with the cases that "
                 "take it: the main paths of the process, each one readable "
                 "and replayable on its own."),
            tips=("top_variant", "simulate")),
    # Share
    Mission("save", "share", "Save the project",
            "**Save…** keeps every setting of this session in a project "
            "file, or in a bundle with the log.", 2,
            action=A("Open Save…", window="save"), done=_d_saved,
            why=("A project file reopens the session as it was, and a bundle "
                 "carries the log with it: your analysis can be repeated and "
                 "shared."),
            tips=("save",)),
    Mission("ucm", "share", "See the map as a Use Case Map",
            "The Model view's toolbar switches between **BPMN** and **UCM**, "
            "the notation jUCMNav opens. The same toolbar exports the map to "
            "jUCMNav, BPMN, SVG or PNG.",
            2, action=A("Open the Model view", view="Model"), done=_d_ucm,
            why=("The same model reads as BPMN or as a Use Case Map, and "
                 "opens in jUCMNav for further modelling.")),
    Mission("dashboard", "share", "Start a dashboard",
            "In **Dashboards**, **✦ Suggest** proposes dashboards from this "
            "log. **Add** a new one, then **Check again** here: a dashboard lives "
            "in your browser, and the app looks when asked. It travels with "
            "the project.", 4,
            action=A("Open the Dashboards view", view="Dashboards"),
            done=_d_dashboard,
            why=("A dashboard keeps the numbers you care about in one place, "
                 "and travels with the project."),
            tips=("dashboard",)),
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
                         "overlay….")),
            why=("A slow step and rework are the two usual causes of long "
                 "cases, and the overlay finds both without a query."),
            tips=("rework",)),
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
                         "those that fit, out of all cases: subtract."),),
            why=("Knowing how many cases leave the map tells an auditor how "
                 "much of the reality the picture leaves out."),
            tips=("non_fitting",)),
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
                         "cost.")),
            why=("The same cost reads by step and by performer: where the "
                 "money goes, and who spends it."),
            tips=("costs",)),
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
                         "sort it, or colour the network by delay.")),
            why=("Waiting often hides between two people rather than in a "
                 "step. The hand-over network shows it."),
            tips=("handover", "handover_pair")),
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
                         "member's cycle time.", wording=_w_effect)),
            why=("The advisor ranks the attributes by how much they change "
                 "the behaviour, so a split rests on evidence rather than a "
                 "guess."),
            tips=("split_advisor",)),
    Mission("case_clock", CASE, "Working days or calendar days?",
            "Open **Business calendar…**, keep the preset of weekdays from "
            "09:00 to 17:00 (**Use it**, then **Apply**), and set "
            "**Durations** to **Working time** in the rail.", 6,
            action=A("Open Business calendar…", window="cal"),
            done=_d_clock,
            story="A claim that waits over a weekend looks slow. The manager "
                  "asks how long people actually work on each step.",
            features=("Business calendar", "Working time"),
            questions=(
                Question("A step starts on a Friday at 16:00 and ends on the "
                         "Monday at 10:00. On a calendar of weekdays from "
                         "09:00 to 17:00, how many working hours is that?",
                         _q_weekend,
                         "Count only the hours inside working time: the end "
                         "of Friday, and the start of Monday."),
                Question("What is the median time of the slowest activity "
                         "on the working clock?", _q_working_time,
                         "With **Durations** on **Working time**, hover the "
                         "activity on the map: its median time now counts "
                         "working hours only.",
                         wording=_w_working_time)),
            why=("The same two timestamps give very different durations on "
                 "the two clocks, and not by a fixed share. Say which clock "
                 "a duration is on whenever you report one.")),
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
                         "card counts them.")),
            why=("A wide table becomes one case per row and one activity per "
                 "milestone column: enough to mine a first map.")),
)


ALL: Tuple[Mission, ...] = MISSIONS + CASE_FILES


#: What each mission taught and why it matters, by mission id: read from
#: the missions (``Mission.why``), which is where to change it.
WHY: Dict[str, str] = {m.id: m.why for m in ALL}


def why(m: Mission) -> str:
    """What the mission taught and why it matters."""
    return m.why


def retry(choice: str, hint: str) -> str:
    """What a wrong answer gets: encouragement and a clue, never a flat
    no."""
    return (f"Good try, but it is not *{choice}*. Here is a clue: {hint} "
            "Have another go.")


#: The missions whose first step is opening a log: starting one does not
#: open the claims sample.
OPENS_ITS_LOG = ("open_sample", "wide_table", "case_wide")


_BY_ID = {m.id: m for m in ALL}


#: The mission that lets a learner try a "Did you know?" tip (#297), by
#: the tip's source: read from the missions (``Mission.tips``), which is
#: where to add a link. A tip no mission names has no link.
TIP_MISSIONS: Dict[str, str] = {
    tip: m.id for m in ALL for tip in m.tips}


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
