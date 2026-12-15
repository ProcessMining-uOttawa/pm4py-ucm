"""🧭 Next steps (#194): what to try next, from the log and the session.

Plain rules, no AI. Each rule reads **facts** — numbers the app already has
(the log's shape, the mined model's fit, what the session has used) — and,
when its condition holds, proposes one **card**: a title, a sentence, its
**evidence** (why it is shown, in the log's own numbers) and an **action**
(the view or window its button opens, and any setting it sets). Nothing
happens until the button is clicked.

Everything that decides *what* is suggested and *in which order* is data in
this module, so the guide is changed by editing tables, not code:

* :data:`STAGES` — the journey strip, in order. A stage is *done* when its
  :data:`STAGE_DONE` test holds.
* :data:`RULES` — one row per card. Its ``stage`` places it in the journey;
  its position in the table is its priority within the stage. Add a row to
  add a card; reorder rows to reorder; split or merge rows to change the
  granularity.
* :func:`suggest` — the cards whose condition holds, the earliest unfinished
  stage first (stage order, then table order), at most ``limit``.
* :data:`VIEW_FEATURES` and :data:`LEARN` — the window's other two lists.

The journey as a Use Case Map (``tools/guide_journey_ucm.py``) is generated
from these same tables, so the model and the app cannot drift apart.

Pure (no Streamlit): unit-tested on the bundled samples.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import (Any, Callable, Dict, Iterable, List, Mapping, NamedTuple,
                    Optional, Tuple)

from ucm_app.inputs import OpenLog

__all__ = ["STAGES", "STAGE_DONE", "RULES", "Rule", "Action", "Card",
           "suggest", "stage_cards", "contexts", "context_cards", "WINDOWS", "PANELS", "journey", "stage_done", "log_facts", "VIEW_FEATURES", "LEARN",
           "rule_by_id", "VIEW_FEATURE_IDS", "Run", "facts", "dashboards_in", "population",
           "verdict_for"]

Facts = Mapping[str, Any]

#: The journey, in order: (id, label).
STAGES: Tuple[Tuple[str, str], ...] = (
    ("open", "Open"),
    ("prepare", "Prepare"),
    ("mine", "Mine"),
    ("explain", "Explain"),
    ("compare", "Compare"),
    ("share", "Share"),
)
STAGE_IDS = tuple(s for s, _ in STAGES)

#: One line per stage, for the start page.
STAGE_BLURB: Dict[str, str] = {
    "open": "A sample, your own log, or a saved project.",
    "prepare": "Clean and focus the log: complete cases, repeats, "
               "activities, variants, privacy.",
    "mine": "A Use Case Map, decomposed into readable maps.",
    "explain": "Times, costs, non-fitting cases, hand-overs, dashboards.",
    "compare": "One model per attribute value, and what differs.",
    "share": "Save a project or a bundle; export to jUCMNav, BPMN, Python.",
}

#: When a stage counts as done (it lights up in the strip, and its cards
#: drop behind those of the first stage not done).
STAGE_DONE: Dict[str, Callable[[Facts], bool]] = {
    "open": lambda f: bool(f.get("has_log")) and not f.get("table_pending"),
    "prepare": lambda f: bool(f.get("filters_on") or f.get("renamed")),
    "mine": lambda f: bool(f.get("mined")),
    # Not the overlay: the app turns the heat-map on by itself for a log
    # with times, so it says nothing about what the user has explored.
    "explain": lambda f: bool(
        set(f.get("views_seen") or ()) & {"Scenarios", "Organisation",
                                           "Dashboards"}),
    "compare": lambda f: bool(f.get("split_attr")) or "Family" in set(
        f.get("views_seen") or ()),
    "share": lambda f: bool(f.get("ever_saved")),
}


@dataclass(frozen=True)
class Action:
    """What a card's button does: open ``view`` and/or ``window`` (one of
    ``open``, ``save``, ``cols``, ``cm``, ``filter``, ``rename``,
    ``overlay``, ``split``, ``decomp``), on filter-window ``tab``, after setting the
    session keys ``set`` returns for the facts."""

    label: str
    view: Optional[str] = None
    window: Optional[str] = None
    tab: Optional[str] = None
    set: Optional[Callable[[Facts], Dict[str, Any]]] = None


@dataclass(frozen=True)
class Rule:
    """One card: shown when ``when`` returns evidence (a non-empty
    string), hidden when it returns ``None``."""

    id: str
    stage: str
    title: str
    why: str
    when: Callable[[Facts], Optional[str]]
    action: Action
    #: The condition in a few words — the label on its branch in the
    #: journey model (tools/guide_journey_ucm.py) and in the docs.
    condition: str = ""
    #: What was done, when it was (a stage's page shows it ticked).
    done: Optional[Callable[[Facts], Optional[str]]] = None
    #: Where else the card belongs, besides the view or window its button
    #: opens: view names and window ids (see :func:`contexts`). Each view
    #: and window shows the cards of its own context.
    where: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Card:
    """A rule whose condition holds, with its evidence."""

    rule: Rule
    evidence: str
    stage_done: bool = field(default=False)

    @property
    def id(self) -> str:
        return self.rule.id


def _n(x: Any) -> str:
    return f"{int(x):,}"


def _pct(x: float) -> str:
    return f"{100.0 * x:.0f}%" if x >= 0.01 or x == 0 else f"{100.0 * x:.1f}%"


def _dur(seconds: float) -> str:
    """A duration in the unit that reads best: ``3.2 d``, ``5.1 h``."""
    x = float(seconds or 0)
    for unit, size in (("y", 365 * 86400), ("d", 86400), ("h", 3600),
                       ("min", 60)):
        if x >= size:
            v = x / size
            return f"{v:.1f} {unit}" if v < 10 else f"{v:.0f} {unit}"
    return f"{x:.0f} s"


def _seen(f: Facts, view: str) -> bool:
    return view in set(f.get("views_seen") or ())


# ---- the rules ---------------------------------------------------------------
# Thresholds are named so they can be tuned in one place.

MANY_ACTIVITIES = 30          # more than this: suggest simplifying
VARIANT_RATIO = 0.2           # variants > this share of cases: spaghetti
MIN_VARIANTS = 20             # ...and at least this many variants
FIT_TARGET = 0.95             # below this share of fitting cases: look
RARE_ENDPOINT_SHARE = 0.05    # a start/end activity this rare looks cut
MIN_CUT_SHARE = 0.01          # cases with a rare endpoint: at least this share
MAX_CUT_SHARE = 0.3           # ...and at most this (more: many legitimate
                              # starts/ends, not cut cases)
BUSY_NODES = 80               # a map this big: drop infrequent paths
BIG_SINGLE_MAP = 60           # one map this big: decompose
LOW_FIT = 0.8                 # below this: refine the filters
ATTR_VALUES = (2, 12)         # a case attribute worth comparing
LONG_SPAN_DAYS = 540          # a log longer than this: suggest a window
OUTLIER_RATIO = 5             # p95 cycle time over this × the median
REWORK_SHARE = 0.05           # cases repeating an activity (not in a row)
COST_HOTSPOT = 0.25           # one activity's share of the cost
EFFECT_RATIO = 1.5            # slowest / fastest value of an attribute
MIN_GROUP = 20                # cases a value needs to be compared


def _open_log(f):
    return None if f.get("has_log") else "No log is open."


def _map_columns(f):
    if f.get("has_log") and f.get("table_pending"):
        return "The table's columns are not mapped yet."
    return None


def _complete_cases(f):
    if f.get("endpoints_on"):
        return None
    cut, n = int(f.get("rare_endpoint_cases") or 0), int(f.get("n_cases") or 0)
    if n and max(1, MIN_CUT_SHARE * n) <= cut <= MAX_CUT_SHARE * n:
        return (f"{_n(cut)} cases ({_pct(cut / n)}) start or end with a rare "
                f"activity: most start with *{f.get('top_start')}* and end "
                f"with *{f.get('top_end')}*.")
    return None


def _collapse_repeats(f):
    ev = int(f.get("repeat_events") or 0)
    if ev and not f.get("repeats_on"):
        text = (f"{_n(ev)} back-to-back repeats in "
                f"{_n(f.get('repeat_cases'))} cases, most of "
                f"*{f.get('repeat_top')}*.")
        exact = int(f.get("repeat_exact") or 0)
        if exact:
            # Rows written twice, or a log that records an activity's
            # start and its end as two rows: neither is rework.
            text += (f" {_n(exact)} of them carry the same time as the "
                     "event before: possibly duplicate rows, not rework. "
                     "Check the lifecycle, the performer and any event id "
                     "before collapsing.")
        return text
    return None


def _overlaps(f):
    n = int(f.get("overlap_pairs") or 0)
    if n:
        return (f"In {_n(n)} successions the next activity started before "
                "the one before it ended. Such a wait counts as 0 (a mean "
                "wait is over every transition measured, these included), "
                "and of two overlapping activities the one that ends first "
                "comes first.")
    return None


def _simplify(f):
    n = int(f.get("n_activities") or 0)
    if n > MANY_ACTIVITIES and not f.get("activity_filter"):
        return f"{_n(n)} activities: a map that size is hard to read."
    return None


def _main_variants(f):
    v, n = int(f.get("n_variants") or 0), int(f.get("n_cases") or 0)
    if (n and v >= MIN_VARIANTS and v > VARIANT_RATIO * n
            and not f.get("variant_filter")):
        return (f"{_n(v)} variants for {_n(n)} cases: most variants occur "
                "once or twice.")
    return None


def _rename(f):
    pairs = list(f.get("near_duplicates") or ())
    if pairs and not f.get("renamed"):
        a, b = pairs[0]
        more = f" and {len(pairs) - 1} more" if len(pairs) > 1 else ""
        return f"*{a}* and *{b}* look like one activity{more}."
    return None


def _mine(f):
    if f.get("has_log") and not f.get("table_pending") and not f.get("mined"):
        return "The model has not been mined yet."
    return None


def _drop_infrequent(f):
    if (f.get("mined") and int(f.get("n_nodes") or 0) > BUSY_NODES
            and not f.get("prune_on")):
        return (f"The map has {_n(f.get('n_nodes'))} elements; rare paths "
                "make most of them.")
    return None


def _decompose(f):
    if (f.get("mined") and int(f.get("n_maps") or 0) == 1
            and int(f.get("n_nodes") or 0) > BIG_SINGLE_MAP):
        return (f"One map holds all {_n(f.get('n_nodes'))} elements: stubs "
                "and sub-maps would make it readable.")
    return None


def _non_fitting(f):
    fit = f.get("fit_ratio")
    if f.get("mined") and fit is not None and fit < FIT_TARGET:
        return (f"{_n(f.get('n_unfit'))} cases ({_pct(1 - fit)}) do not fit "
                "the model exactly: the line above the map counts those "
                "that do. Lower the noise threshold to draw rarer paths, "
                "and more cases fit.")
    return None


def _fits_enough(f):
    fit = f.get("fit_ratio")
    if f.get("mined") and fit is not None and fit >= FIT_TARGET:
        return f"{_pct(fit)} of the cases fit the model exactly."
    return None


def _heat_map(f):
    if not f.get("mined"):
        return None
    a = f.get("slowest_activity")
    if a:
        what = "of service" if f.get("interval") else "of waiting before it"
        return f"*{a[0]}* takes the longest: median {_dur(a[1])} {what}."
    if not f.get("overlay_heat"):
        return ("Start times are recorded: service times per activity."
                if f.get("interval") else
                "Timestamps give the waiting time before each activity.")
    return None


def _costs(f):
    cols = list(f.get("cost_columns") or ())
    if f.get("mined") and cols and not _seen(f, "Organisation"):
        return "Cost columns are mapped: " + ", ".join(
            f"`{c}`" for c in cols[:3]) + "."
    return None


def _handover(f):
    if (f.get("mined") and int(f.get("n_resources") or 0) > 1
            and not _seen(f, "Organisation")):
        return (f"{_n(f.get('n_resources'))} performers: who hands work to "
                "whom, with what delay.")
    return None


def _dashboard(f):
    if f.get("mined") and not int(f.get("dashboards") or 0):
        return ("No dashboard yet: **✦ Suggest** proposes some from this "
                "log — its bottlenecks, rework, decision points and the "
                "attributes that split its cases — each widget with its "
                "reason.")
    return None


def _add_widget(f):
    if f.get("mined") and (_seen(f, "Dashboards")
                           or int(f.get("dashboards") or 0)):
        return ("**+ Add widget** picks a chart and a metric; on a widget, "
                "**✎** edits it, its grip reorders it, its corner resizes "
                "it. **New dashboard** starts another.")
    return None


def _targets(f):
    if f.get("mined") and int(f.get("dashboards") or 0):
        return ("In a widget's editor, set a target: the dashboard then "
                "shows which numbers are on track.")
    return None


def _pin(f):
    if f.get("mined"):
        return ("**Pin ▦** in the Model or Organisation toolbar puts the "
                "map or the hand-over network on a dashboard.")
    return None


def _refine(f):
    fit = f.get("fit_ratio")
    if (f.get("mined") and fit is not None and fit < LOW_FIT
            and not f.get("filters_on") and _seen(f, "Scenarios")):
        return (f"Only {_pct(fit)} of cases fit: keeping the main variants or "
                "complete cases gives a model that explains more.")
    return None


def _attrs(f):
    lo, hi = ATTR_VALUES
    # Fewest values first: the easiest comparison to read.
    return sorted(((a, int(n)) for a, n in (f.get("case_attributes") or ())
                   if lo <= int(n) <= hi), key=lambda t: (t[1], t[0]))


def _split_advisor(f):
    attrs = _attrs(f)
    if attrs and not f.get("split_verdict") and not f.get("split_attr"):
        a, n = attrs[0]
        more = f" and {len(attrs) - 1} more" if len(attrs) > 1 else ""
        return (f"Case attribute *{a}* has {n} values{more}: does each value "
                "run a different process?")
    return None


def _split_by(f):
    v = f.get("split_verdict")
    if v and v[1] == "split" and not f.get("split_attr"):
        return (f"The split advisor finds separate processes per *{v[0]}*.")
    return None


def _family(f):
    attrs = _attrs(f)
    v = f.get("split_verdict")
    if not attrs or _seen(f, "Family") or f.get("split_attr"):
        return None
    if v and v[1] == "split":
        return None
    a, n = (v[0], None) if v else attrs[0]
    if v:
        return (f"The split advisor finds one process with variations along "
                f"*{a}*: compare its models side by side.")
    return f"*{a}* has {n} values: compare their models side by side."


def _pseudonymise(f):
    if (f.get("mined") and not f.get("privacy_on")
            and int(f.get("n_resources") or 0) > 1):
        return (f"Bundles and exports would name {_n(f.get('n_resources'))} "
                f"people and {_n(f.get('n_cases'))} case IDs.")
    return None


def _save(f):
    if not f.get("mined") or f.get("saved"):
        return None
    # What the user set (not the overlay: the app picks one by itself).
    what = [w for w, on in (("filters", f.get("filters_on")),
                            ("a rename", f.get("renamed")),
                            ("a split", f.get("split_attr"))) if on]
    if what:
        text = (what[0] if len(what) == 1
                else ", ".join(what[:-1]) + " and " + what[-1])
        verb = "is" if len(what) == 1 else "are"
        return f"{text[0].upper()}{text[1:]} {verb} not saved."
    return "Nothing is saved yet: a project keeps every setting."


def _export(f):
    if f.get("mined") and f.get("ever_saved"):
        return "The map opens in jUCMNav; BPMN in any modeller."
    return None


def _time_window(f):
    d = float(f.get("span_days") or 0)
    if d > LONG_SPAN_DAYS and not f.get("time_filter"):
        return (f"The log spans {d / 365:.1f} years ({f.get('first_day')} to "
                f"{f.get('last_day')}): the process may have changed in "
                "between.")
    return None


def _cycle_outliers(f):
    med, p95 = f.get("cycle_median"), f.get("cycle_p95")
    if med and p95 and p95 > OUTLIER_RATIO * med and not f.get(
            "cycle_filter"):
        return (f"The slowest 5% of cases take over {_dur(p95)}, "
                f"{p95 / med:.0f}× the median ({_dur(med)}).")
    return None


def _segment(f):
    ex = f.get("segment_example")
    e = f.get("attribute_effect")
    if ex and not f.get("attr_expr"):
        tail = (f" — the slowest group, {e[4]:.1f}× slower than *{e[2]}*."
                if e and e[1] == ex[1] else ".")
        return f"Keep `attr(\"{ex[0]}\") == \"{ex[1]}\"`" + tail
    return None


def _performers(f):
    if int(f.get("n_resources") or 0) > 1 and not f.get("performer_attr"):
        return (f"The log names {_n(f.get('n_resources'))} performers, but "
                "the map has no components.")
    return None


def _map_costs(f):
    cand = list(f.get("cost_candidates") or ())
    if cand and not f.get("cost_columns"):
        return ("Columns that look like costs are not used: "
                + ", ".join(f"`{c}`" for c in cand[:3]) + ".")
    return None


def _price_work(f):
    if (f.get("interval") and f.get("performer_attr")
            and int(f.get("n_resources") or 0) > 1
            and not f.get("cost_columns") and not f.get("cost_model")):
        return ("The log says who worked and for how long, but carries no "
                "cost: hourly rates per role or resource turn that time "
                "into money.")
    return None


def _bpmn(f):
    if f.get("mined") and f.get("notation") != "BPMN":
        return ("The same model in BPMN: the UCM / BPMN switch in the Model "
                "toolbar.")
    return None


def _ucm_notation(f):
    if f.get("mined") and f.get("notation") == "BPMN":
        return ("The same model as a Use Case Map: responsibilities in the "
                "lanes of their performers, stubs for the sub-maps.")
    return None


def _rework(f):
    share = float(f.get("rework_share") or 0)
    if f.get("mined") and share >= REWORK_SHARE:
        return (f"{_pct(share)} of cases redo an activity, most often "
                f"*{f.get('rework_top')}*.")
    return None


def _cost_hotspot(f):
    h = f.get("cost_hotspot")
    if f.get("mined") and h and h[1] >= COST_HOTSPOT:
        return f"*{h[0]}* accounts for {_pct(h[1])} of the cost."
    return None


def _top_variant(f):
    share, k = f.get("top_variant_share"), f.get("variants_80")
    if f.get("mined") and share:
        return (f"The most common path covers {_pct(share)} of cases; "
                f"{_n(k)} paths cover 80%.")
    return None


def _conditions(f):
    names = [a for a, _n2 in (f.get("case_attributes") or ())][:3]
    if f.get("mined") and names:
        return ("Case attributes (" + ", ".join(f"*{a}*" for a in names)
                + ") can explain which way a case goes at each fork.")
    return None


def _simulate(f):
    if f.get("mined"):
        return "Replay the log, or simulate new cases, through the model."
    return None


def _handover_pair(f):
    hp = f.get("handover_top")
    if f.get("mined") and hp:
        return (f"*{hp[0]}* hands {_pct(hp[2])} of its work to *{hp[1]}*.")
    return None


def _profile(f):
    top = f.get("busiest_performer")
    if f.get("mined") and top:
        return (f"Each performer's cases, activities, cost and times: "
                f"*{top[0]}* is the busiest ({_n(top[1])} events).")
    return None


def _custom_metric(f):
    if f.get("mined") and f.get("top_activity"):
        return (f"Your own measures with ƒ, e.g. the share of cases with "
                f"`contains(\"{f['top_activity']}\")`.")
    return None


def _effect(f):
    e = f.get("attribute_effect")
    if f.get("mined") and e and e[4] >= EFFECT_RATIO:
        a, slow, fast, med_slow, ratio, med_fast = e
        return (f"*{a}* = *{slow}* cases take {ratio:.1f}× longer than "
                f"*{fast}* (median {_dur(med_slow)} vs {_dur(med_fast)}).")
    return None


def _family_report(f):
    if f.get("mined") and _seen(f, "Family"):
        return "An interactive report of the family, to share."
    return None


def _compare_pair(f):
    if f.get("mined") and _seen(f, "Family"):
        return "Pick two members: what differs in activities, paths, times."
    return None


def _pipeline(f):
    if f.get("mined"):
        return ("A .py and a notebook that redo this analysis from the log, "
                "step by step.")
    return None


def _bundle(f):
    if f.get("mined") and not f.get("ever_saved"):
        return "Send the project with its log: anyone opens it with Open…."
    return None


def _first_attr(f):
    attrs = _attrs(f)
    v = f.get("split_verdict")
    e = f.get("attribute_effect")
    return v[0] if v else (e[0] if e else (attrs[0][0] if attrs else None))


#: One row per card. Within a stage, the order of the rows is the order of
#: the cards.
RULES: Tuple[Rule, ...] = (
    # ---- Open
    Rule("open_log", "open", "Open a log",
         "Start from a bundled sample or your own log (XES, CSV, Excel, "
         "Parquet), or a saved project.",
         _open_log, Action("Open…", window="open"),
         condition='no log open',
         done=lambda f: f"{f.get('log_name') or 'A log'} is open." if f.get("has_log") else None),
    Rule("map_columns", "open", "Map the table's columns",
         "Say which columns hold the case, the activity and the time.",
         _map_columns, Action("Map columns…", window="open"),
         condition='table log, columns not mapped',
         done=lambda f: "The columns are mapped." if f.get("has_log") and not f.get("table_pending") else None),
    # ---- Prepare
    Rule("complete_cases", "prepare", "Keep complete cases",
         "Cases cut by the extraction window add spurious starts and ends "
         "and shorten cycle times.",
         _complete_cases, Action("Cleaning…", window="filter",
                                 tab="cleaning"),
         condition='1-30% of cases start or end rarely',
         done=lambda f: "Only complete cases are kept." if f.get("endpoints_on") else None,
         where=('filter', 'quality')),
    Rule("collapse_repeats", "prepare", "Collapse repeated events",
         "The same activity several times in a row shows as a self-loop "
         "and inflates frequencies and rework.",
         _collapse_repeats, Action("Cleaning…", window="filter",
                                   tab="cleaning"),
         condition='an activity repeats in a row',
         done=lambda f: "Repeated events are collapsed." if f.get("repeats_on") else None,
         # Under the Model view too: that is where the self-loop is seen.
         where=('filter', 'Model', 'quality')),
    Rule("rename", "prepare", "Merge near-duplicate activities",
         "Two names for one step split its counts and its paths.",
         _rename, Action("Rename…", window="rename"),
         condition='near-duplicate activity names',
         done=lambda f: "Activities are renamed." if f.get("renamed") else None,
         where=('filter', 'quality')),
    Rule("simplify", "prepare", "Focus on the main activities",
         "Keep the most frequent activities; the process flows around the "
         "others.",
         _simplify, Action("Activities…", window="filter", tab="activities"),
         condition='more than 30 activities',
         done=lambda f: "An activity filter is on." if f.get("activity_filter") else None,
         where=('filter', 'Model')),
    Rule("main_variants", "prepare", "Keep the main variants",
         "The few frequent paths usually tell the story; the rare ones are "
         "noise or exceptions.",
         _main_variants, Action("Variants…", window="filter",
                                tab="variants"),
         condition='variants > 20% of cases',
         done=lambda f: "A variant filter is on." if f.get("variant_filter") else None,
         where=('filter', 'Scenarios')),
    Rule("time_window", "prepare", "Look at one period",
         "A time window keeps the cases of a period, so a change of process "
         "shows instead of blending in.",
         _time_window, Action("Time window…", window="filter", tab="time"),
         condition="the log spans more than 18 months",
         done=lambda f: "A time window is on." if f.get("time_filter") else None,
         where=("Dashboards",)),
    Rule("cycle_outliers", "prepare", "Set the extreme cases aside",
         "A few very long cases stretch every time scale; a cycle-time band "
         "keeps the typical ones.",
         _cycle_outliers, Action("Cycle time…", window="filter", tab="cycle"),
         condition="slowest 5% > 5× the median",
         done=lambda f: "A cycle-time band is on." if f.get("cycle_filter") else None,
         where=("Dashboards", "Model")),
    Rule("segment", "prepare", "Focus on one segment",
         "Keep the cases whose attributes match a condition, written in ƒ.",
         _segment, Action("Cases (ƒ)…", window="filter", tab="cases"),
         condition="case attributes, no ƒ condition",
         done=lambda f: "An ƒ condition is on." if f.get("attr_expr") else None,
         where=("Dashboards",)),
    # ---- Mine
    Rule("mine", "mine", "Mine the map",
         "The Model view mines a Use Case Map from the log.",
         _mine, Action("Model view", view="Model"),
         condition='not mined yet',
         done=lambda f: "The map is mined." if f.get("mined") else None),
    Rule("drop_infrequent", "mine", "Drop infrequent paths",
         "Rare paths crowd the map; dropping them keeps what most cases do.",
         _drop_infrequent, Action("Turn on", view="Model",
                                  set=lambda f: {"cfg_prune_on": True}),
         condition='map > 80 elements',
         done=lambda f: "Infrequent paths are dropped." if f.get("prune_on") else None,
         where=('Model', 'decomp')),
    Rule("decompose", "mine", "Split the map into sub-maps",
         "A custom decomposition gives each phase its own map behind a stub.",
         _decompose, Action("Decomposition…", window="decomp"),
         condition='one map > 60 elements',
         done=lambda f: f"The model has {f.get('n_maps')} maps." if int(f.get("n_maps") or 0) > 1 else None,
         where=('Model',)),
    Rule("performers", "mine", "Show who does what",
         "Performers become the map's components: each responsibility in "
         "the lane of whoever does it.",
         _performers, Action("Log columns & costs…", window="cols"),
         condition="performers in the log, none on the map",
         done=lambda f: "Performers are on the map." if f.get("performer_attr") else None,
         where=("Model", "Organisation")),
    Rule("map_costs", "mine", "Use the cost columns",
         "Costs summed per activity, per performer and per case.",
         _map_costs, Action("Log columns & costs…", window="cols"),
         condition="cost-like columns, none used",
         done=lambda f: "Cost columns are used." if f.get("cost_columns") else None,
         where=("Model", "Organisation", "Dashboards")),
    Rule("price_work", "mine", "Price the work with hourly rates",
         "Hourly rates per role or resource, fixed costs and working hours "
         "give every event a cost.",
         _price_work, Action("Cost model…", window="cm"),
         condition="performers and durations, no cost",
         done=lambda f: "A cost model prices the events." if f.get("cost_model") else None,
         where=("Model", "Organisation", "Dashboards")),
    Rule("bpmn", "mine", "See it in BPMN",
         "The same model, in the notation most modellers read.",
         _bpmn, Action("Show BPMN", view="Model",
                       set=lambda f: {"cfg_notation": "BPMN"}),
         condition="a model is mined",
         done=lambda f: "Shown in BPMN." if f.get("notation") == "BPMN" else None),
    Rule("ucm_notation", "mine", "See it as a Use Case Map",
         "Back to the UCM: the notation the tool mines into.",
         _ucm_notation, Action("Show the UCM", view="Model",
                               set=lambda f: {"cfg_notation": "UCM"}),
         condition="the model is shown in BPMN",
         done=lambda f: "Shown as a UCM." if f.get("mined") and f.get("notation") != "BPMN" else None),
    # ---- Explain
    Rule("non_fitting", "explain", "Look at the cases that do not fit",
         "They are exceptions or errors, or the map leaves them out. A "
         "lower noise threshold draws more of them.",
         _non_fitting, Action("Model view", view="Model"),
         condition=f'fewer than {FIT_TARGET:.0%} of the cases fit',
         done=_fits_enough),
    Rule("heat_map", "explain", "See where the time goes",
         "A heat-map colours each activity by its time.",
         _heat_map, Action("Performance overlay…", window="overlay"),
         condition='heat-map off',
         done=lambda f: "The heat-map is on." if f.get("overlay_heat") else None,
         where=('Model',)),
    Rule("costs", "explain", "Price the process",
         "Costs per activity on the map, and per performer.",
         _costs, Action("Organisation view", view="Organisation"),
         condition='cost columns mapped',
         done=lambda f: "Organisation view visited." if f.get("cost_columns") and _seen(f, "Organisation") else None,
         where=('Model', 'overlay', 'cols')),
    Rule("handover", "explain", "Who hands work to whom",
         "The hand-over network and each performer's profile.",
         _handover, Action("Organisation view", view="Organisation"),
         condition='several performers',
         done=lambda f: "Organisation view visited." if _seen(f, "Organisation") else None,
         where=('Model',)),
    Rule("overlaps", "explain", "Activities overlap in a case",
         "A wait runs from one activity's end to the next one's start: "
         "when the two overlap, there is no wait.",
         _overlaps, Action("Organisation view", view="Organisation"),
         condition='activities overlap on an interval log',
         # A note on how to read the waits, with nothing to do: in the
         # stage that visiting a view completes, so that it never holds
         # the journey back.
         done=lambda f: "Seen with the hand-over delays." if _seen(f, "Organisation") else None,
         where=('Model',)),
    Rule("rework", "explain", "Find the rework",
         "Activities done again in the same case: count them on the map.",
         _rework, Action("Performance overlay…", window="overlay"),
         condition="5% of cases redo an activity",
         where=("Model", "Dashboards")),
    Rule("top_variant", "explain", "Read the main paths",
         "The variants, most common first, as executable scenarios.",
         _top_variant, Action("Scenarios view", view="Scenarios"),
         condition="a model is mined"),
    Rule("dashboard", "explain", "Start from a suggested dashboard",
         "Charts of cases, activities and times, suggested from this log.",
         _dashboard, Action("Dashboards view", view="Dashboards"),
         condition='no dashboard yet',
         done=lambda f: "A dashboard exists." if int(f.get("dashboards") or 0) else None,
         where=('Model',)),
    Rule("add_widget", "explain", "Add and arrange widgets",
         "A dashboard is yours to edit: charts, metrics, layout.",
         _add_widget, Action("Dashboards view", view="Dashboards"),
         condition="a model is mined, Dashboards visited"),
    Rule("targets", "explain", "Set targets",
         "A goal per widget turns a chart into a check.",
         _targets, Action("Dashboards view", view="Dashboards"),
         condition="a dashboard exists"),
    Rule("pin", "explain", "Pin a view to a dashboard",
         "The map or the hand-over network, next to the charts.",
         _pin, Action("Model view", view="Model"),
         condition="a model is mined",
         where=("Dashboards", "Organisation")),
    Rule("conditions", "explain", "Explain the choices",
         "Mine the conditions on each fork from the case attributes.",
         _conditions, Action("Scenarios view", view="Scenarios"),
         condition="case attributes"),
    Rule("cost_hotspot", "explain", "Find the costly step",
         "Colour the map by cost per activity.",
         _cost_hotspot, Action("Performance overlay…", window="overlay"),
         condition="one activity > 25% of the cost",
         where=("Model", "Organisation")),
    Rule("handover_pair", "explain", "The strongest hand-off",
         "Click a performer in the network to see its in- and out-flow.",
         _handover_pair, Action("Organisation view", view="Organisation"),
         condition="hand-offs between performers"),
    Rule("profile", "explain", "Each performer's profile",
         "Cases, activities, cost, service time, and whom they hand work to.",
         _profile, Action("Organisation view", view="Organisation"),
         condition="several performers"),
    Rule("simulate", "explain", "Replay or simulate",
         "Walk cases through the model, and compare two variants.",
         _simulate, Action("Scenarios view", view="Scenarios"),
         condition="a model is mined"),
    Rule("custom_metric", "explain", "Measure what matters to you",
         "Custom metrics in the ƒ language, on any chart.",
         _custom_metric, Action("Dashboards view", view="Dashboards"),
         condition="a model is mined"),
    Rule("refine", "explain", "Refine the filters",
         "What the map leaves out often points back to the data.",
         _refine, Action("Filter the log…", window="filter",
                         tab="variants"),
         condition='fitness < 80%, no filter',
         done=lambda f: "Filters are on." if f.get("filters_on") else None,
         where=('Scenarios',)),
    # ---- Compare
    Rule("effect", "compare", "A value that changes everything",
         "One model per value shows where the slow group loses its time.",
         _effect, Action("Family view", view="Family",
                         set=lambda f: ({"cfg_family_attrs": [_first_attr(f)]}
                                        if _first_attr(f) else {})),
         condition="one value 1.5× slower than another",
         done=lambda f: "Family view visited." if _seen(f, "Family") else None,
         where=("Dashboards", "Model", "split")),
    Rule("split_advisor", "compare", "Ask the split advisor",
         "It tells whether an attribute separates processes or only varies "
         "one.",
         _split_advisor, Action("Split by attribute…", window="split"),
         condition='a case attribute with 2-12 values',
         done=lambda f: f"The advisor ran: *{f['split_verdict'][0]}*, {f['split_verdict'][1]}." if f.get("split_verdict") else None,
         where=('Model', 'Family')),
    Rule("split_by", "compare", "Split by attribute",
         "One model per value, for a log that mixes processes.",
         _split_by, Action("Split by attribute…", window="split"),
         condition='advisor: split',
         done=lambda f: f"Split by *{f.get('split_attr')}*." if f.get("split_attr") else None,
         where=('Model', 'Family')),
    Rule("family", "compare", "Compare a family of models",
         "One model per value, side by side, with what differs.",
         _family, Action("Family view", view="Family",
                         set=lambda f: ({"cfg_family_attrs": [_first_attr(f)]}
                                        if _first_attr(f) else {})),
         condition='advisor: one process, variations',
         done=lambda f: "Family view visited." if _seen(f, "Family") else None,
         where=('split', 'Model')),
    Rule("family_report", "compare", "Share the family as a report",
         "An interactive HTML report with every member and the differences.",
         _family_report, Action("Family view", view="Family"),
         condition="Family view visited"),
    Rule("compare_pair", "compare", "Compare two members",
         "What differs between two values: activities, paths, times.",
         _compare_pair, Action("Family view", view="Family"),
         condition="Family view visited"),
    # ---- Share
    Rule("pseudonymise", "share", "Pseudonymise before sharing",
         "Numbered names instead of case IDs and people; the mapping stays "
         "with you.",
         _pseudonymise, Action("Privacy…", window="filter", tab="privacy"),
         condition='people named, privacy off',
         done=lambda f: "The log is pseudonymised." if f.get("privacy_on") else None,
         where=('save',)),
    Rule("save", "share", "Save your work",
         "A project reopens with every setting; a bundle carries the log.",
         _save, Action("Save…", window="save"),
         condition='unsaved changes',
         done=lambda f: "Saved, with no change since." if f.get("saved") else None),
    Rule("export", "share", "Export the model",
         "A .jucm for jUCMNav, BPMN, or a Python pipeline that redoes it all.",
         _export, Action("Save or export…", window="save"),
         condition='saved',
         where=('Model',)),
    Rule("pipeline", "share", "Redo it in Python",
         "A script and a notebook that rebuild this analysis from the log.",
         _pipeline, Action("Save or export…", window="save"),
         condition="a model is mined"),
    Rule("bundle", "share", "Send it with its log",
         "A bundle opens anywhere with Open…, the log inside.",
         _bundle, Action("Save…", window="save"),
         condition="a model is mined, never saved"),
)


def rule_by_id(rule_id: str) -> Rule:
    return next(r for r in RULES if r.id == rule_id)


def _evidence(r: Rule, f: Facts) -> Optional[str]:
    try:
        return r.when(f) or None
    except Exception:              # a missing fact never breaks the window
        return None


def stage_done(f: Facts, sid: str) -> bool:
    """A stage is done when its test holds, or when none of its cards
    applies (an optional stage with nothing to suggest is not "next")."""
    if STAGE_DONE[sid](f):
        return True
    return not any(_evidence(r, f) for r in RULES if r.stage == sid)


def journey(f: Facts) -> List[Tuple[str, str, str]]:
    """``(stage, label, state)`` per stage, state ``done`` / ``current`` /
    ``todo``: the current stage is the first one not done."""
    out, current_set = [], False
    for sid, label in STAGES:
        done = stage_done(f, sid)
        if done:
            state = "done"
        elif not current_set:
            state, current_set = "current", True
        else:
            state = "todo"
        out.append((sid, label, state))
    return out


def stage_cards(f: Facts, sid: str) -> List[Tuple[Rule, str, str]]:
    """Every card of a stage, for its page: ``(rule, status, text)`` with
    status ``now`` (its condition holds; text = the evidence), ``done``
    (text = what was done) or ``later`` (text = when it appears) — so every
    feature can be found, even when it does not apply yet."""
    out = []
    for r in RULES:
        if r.stage != sid:
            continue
        ev = _evidence(r, f)
        if ev:
            out.append((r, "now", ev))
            continue
        try:
            did = r.done(f) if r.done else None
        except Exception:
            did = None
        if did:
            out.append((r, "done", did))
        else:
            out.append((r, "later", f"Suggested when: {r.condition}."))
    return out


#: Every context a card can belong to: the views, then the windows.
WINDOWS = ("open", "cols", "cm", "cal", "filter", "rename", "overlay",
           "split", "decomp", "save")
#: Contexts that are neither a view nor a window: the *Data quality*
#: expander under the log's card (#348), which shows the cards whose
#: remedy is a filter beside the notes of the reader.
PANELS = ("quality",)


def contexts(r: Rule) -> Tuple[str, ...]:
    """Where a card is shown: the view or window its button opens, and its
    ``where`` list."""
    out = []
    for c in ((r.action.view, r.action.window) + tuple(r.where)):
        if c and c not in out:
            out.append(c)
    return tuple(out)


def context_cards(f: Facts, where: str) -> List[Tuple[Rule, str, str]]:
    """The cards of one view or window (``stage_cards`` statuses): those
    suggested now first, then the others in table order, done last."""
    rank = {"now": 0, "later": 1, "done": 2}
    rows = []
    for pos, r in enumerate(RULES):
        if where not in contexts(r):
            continue
        status, text = next(((st, t) for rr, st, t in stage_cards(
            f, r.stage) if rr.id == r.id))
        # The place's own features (the card opens it) before the cards it
        # only shows: in Dashboards, how to build a dashboard comes first.
        own = 0 if where in (r.action.view, r.action.window) else 1
        rows.append((rank[status], own, pos, (r, status, text)))
    rows.sort(key=lambda t: t[:3])
    return [x for *_k, x in rows]


def suggest(f: Facts, limit: int = 4) -> List[Card]:
    """The cards to show: every rule whose condition holds, the stages not
    done first (in stage order), then table order; at most ``limit``."""
    cards = []
    for pos, r in enumerate(RULES):
        ev = _evidence(r, f)
        if ev:
            done = bool(STAGE_DONE[r.stage](f))
            cards.append((done, STAGE_IDS.index(r.stage), pos,
                          Card(r, ev, done)))
    cards.sort(key=lambda t: t[:3])
    ordered = [c for *_k, c in cards]
    # Variety first: one card per destination (view, window or filter
    # tab), then the rest in order — four cards all opening the same view
    # say less than four that open different ones.
    picked, seen = [], set()
    for c in ordered:
        a = c.rule.action
        dest = (a.view, a.window, a.tab)
        if dest not in seen:
            picked.append(c)
            seen.add(dest)
        if len(picked) == limit:
            return picked
    rest = [c for c in ordered if c not in picked]
    return (picked + rest)[:limit]


# ---- facts that come from the log -------------------------------------------

def _norm(name: str) -> str:
    return re.sub(r"[\W_]+", "", str(name).casefold())


def near_duplicates(activities: Iterable[str]) -> List[Tuple[str, str]]:
    """Activity names that differ only in case, spaces or punctuation
    (``"Send invoice"`` / ``"send-invoice"``)."""
    seen: Dict[str, str] = {}
    pairs = []
    for a in activities:
        k = _norm(a)
        if k and k in seen and seen[k] != a:
            pairs.append((seen[k], a))
        else:
            seen.setdefault(k, a)
    return pairs


def log_facts(df, case_attributes: Iterable[Tuple[str, int]] = (),
              cost_columns: Iterable[str] = ()) -> Dict[str, Any]:
    """The facts a log gives the rules — its size, variants, endpoints,
    repeats, near-duplicate names, interval timestamps and performers.
    Linear in the log (one sort and a few group-bys); the app caches it
    per filtered log. ``case_attributes`` = ``(name, distinct values)``
    pairs, as the app already detects them."""
    import pandas as pd

    f: Dict[str, Any] = {"has_log": df is not None and len(df) > 0}
    if not f["has_log"]:
        return f
    case, act = "case:concept:name", "concept:name"
    d = df.sort_values([case, "time:timestamp"], kind="stable")
    n_cases = int(d[case].nunique())
    f.update(n_cases=n_cases, n_events=int(len(d)),
             n_activities=int(d[act].nunique()))
    seqs = d.groupby(case, sort=False)[act].agg(tuple)
    f["n_variants"] = int(seqs.nunique())
    starts = seqs.map(lambda s: s[0])
    ends = seqs.map(lambda s: s[-1])
    s_share = starts.value_counts(normalize=True)
    e_share = ends.value_counts(normalize=True)
    f["top_start"] = str(s_share.index[0])
    f["top_end"] = str(e_share.index[0])
    rare = (starts.map(s_share) < RARE_ENDPOINT_SHARE) | (
        ends.map(e_share) < RARE_ENDPOINT_SHARE)
    f["rare_endpoint_cases"] = int(rare.sum())
    same = (d[act].to_numpy()[1:] == d[act].to_numpy()[:-1]) & (
        d[case].to_numpy()[1:] == d[case].to_numpy()[:-1])
    f["repeat_events"] = int(same.sum())
    if f["repeat_events"]:
        rep = d.iloc[1:][same]
        f["repeat_cases"] = int(rep[case].nunique())
        f["repeat_top"] = str(rep[act].value_counts().index[0])
        _ts = d["time:timestamp"].to_numpy()
        # A repeat at the very time of the event before it: a row written
        # twice, or a start row and an end row, rather than rework.
        f["repeat_exact"] = int((same & (_ts[1:] == _ts[:-1])).sum())
    f["near_duplicates"] = near_duplicates(
        d[act].value_counts().index.astype(str))
    f["interval"] = ("start_timestamp" in d.columns
                     and bool(pd.notna(d["start_timestamp"]).any()))
    if f["interval"]:
        # Successions within a case whose second event started before the
        # first one completed (the rule of the edge waits: a start after
        # its own completion is no start).
        # Counted as the data-quality report counts them (#348).
        from pm4py_ucm.util.data_quality import overlap_successions
        f["overlap_pairs"] = overlap_successions(d)
    f["n_resources"] = (int(d["org:resource"].nunique())
                        if "org:resource" in d.columns else 0)
    f["case_attributes"] = [(str(a), int(n)) for a, n in case_attributes]
    f.update(_context_facts(d, f, list(cost_columns)))
    return f


# What a run holds, as the facts the rules read (#317). Pure: the app script
# says what it holds at one point of a run (`Run`), adds what the session
# keeps, and `facts` returns the mapping. Nothing here reads the script.

class Run(NamedTuple):
    """What the app script holds at one point of a run, for the facts of
    Next steps and of the tutorial: the log, the filter in force, this
    run's model and the settings it was mined with. Built by the script,
    where each of these is a variable; a field is what the script holds
    *at that point* (before the view bar it has not gathered the
    dashboards yet: ``dash_snapshot`` is ``None`` there). The log and the
    filter are the record every view shares (``inputs.OpenLog``)."""
    log: OpenLog
    mined: Mapping[str, Any]            # this run's mining result
    noise_threshold: float
    prune_spec: Tuple
    resource_attribute: Any             # the performer attribute
    cost_columns: Tuple[str, ...]
    cost_candidates: Tuple[str, ...]    # columns that look like costs
    clock_calendar_json: str
    split_attribute: Optional[str]
    overlay_heatmap: bool
    notation: Any
    dash_snapshot: Optional[Mapping[str, Any]] = None

    @property
    def population(self) -> Tuple:
        """What the facts of this run are about (:func:`population`)."""
        log = self.log
        return population(log.filter_spec, log.log_hash, log.csv_columns)


def population(filter_spec: Any, log_hash: Any, csv_columns: Any) -> Tuple:
    """What a result computed on the log is about: the filter in force, the
    log and how its columns are read. Two results are comparable only when
    these are equal; the name of the log, or the filter alone, is not
    enough."""
    return (filter_spec, log_hash, csv_columns)


def verdict_for(split_verdict: Any, about: Any) -> Optional[Tuple]:
    """``(attribute, verdict)`` of the split advisor's suggestion when it
    ran on ``about`` (a :func:`population`), else ``None``.
    ``split_verdict`` is ``(attribute, verdict, what it ran on)`` or
    nothing."""
    if not split_verdict or split_verdict[2] != about:
        return None                # the advisor ran on another population
    return tuple(split_verdict[:2])


def dashboards_in(snapshot: Optional[Mapping[str, Any]]) -> int:
    """How many dashboards a snapshot of the browser's registry holds."""
    return len((((snapshot or {}).get("registry") or {}).get("dashboards"))
               or ())


def facts(log_facts: Mapping[str, Any], *, filter_spec: Any, mined: Any,
          dashboards: int, split_attr: Any, split_verdict: Any,
          population: Any,
          performer_attr: Any, overlay_heat: Any, cost_columns: Any,
          cost_candidates: Any, cost_model: Any, prune_on: Any,
          notation: Any, log_name: Any, views_seen: Iterable[str],
          ever_saved: Any, saved_fingerprint: Any,
          config_fingerprint: Any) -> Dict[str, Any]:
    """The facts the rules read, for an open log: the log's shape
    (``log_facts``, from :func:`log_facts`, copied) and what the run and
    the session say.

    - ``filter_spec``: the filter in force, as pairs. A rename and the
      privacy step are told apart from the filters.
    - ``mined``: this run's mining result, or nothing. A model without a
      replay, or a replay of no case, gives no ``fit_ratio``; a total
      without a fitting count reads as no case fitting.
    - ``dashboards``: how many the browser holds (:func:`dashboards_in`).
    - ``split_attr``: the attribute the model is split by.
      ``split_verdict``: ``(attribute, verdict, what it ran on)`` from
      the split advisor, said only while that is ``population``: the
      filter in force, the log and how its columns are read. A verdict
      on another log is not this log's, even for an attribute both
      have.
    - ``performer_attr``, ``overlay_heat``, ``cost_columns``,
      ``cost_candidates``, ``cost_model`` (the rates price the events),
      ``prune_on``, ``notation``, ``log_name``: the settings in force.
    - ``views_seen``: the views this session has shown, on any log.
    - ``ever_saved``: a project was saved or opened in this session;
      ``saved`` also wants the settings unchanged since
      (``saved_fingerprint`` against ``config_fingerprint``).
    """
    from ucm_app import filterwin as _fw

    f = dict(log_facts)
    spec = dict(filter_spec or ())
    m = mined or {}
    fit = m.get("fit") or {}
    total = int(fit.get("total_cases") or 0)
    fitting = int(fit.get("fitting_cases") or 0)
    verdict = verdict_for(split_verdict, population)
    f.update({
        "table_pending": False,
        "filters_on": _fw.n_filters(tuple(
            (k, v) for k, v in spec.items() if k != "pseudonymise")),
        "renamed": bool(spec.get("rename_map")),
        "endpoints_on": bool(spec.get("start_activities")
                             or spec.get("end_activities")),
        "repeats_on": bool(spec.get("collapse_repeats")),
        "activity_filter": bool(spec.get("activity_ranks")
                                or spec.get("exclude_activities")
                                or spec.get("activity_cap")),
        "variant_filter": bool(spec.get("variant_ranks")
                               or spec.get("variant_cap")),
        "privacy_on": bool(spec.get("pseudonymise")),
        "mined": bool(m.get("jucm")),
        "fit_ratio": (fitting / total) if total else None,
        "n_unfit": total - fitting,
        "n_maps": int(m.get("n_maps") or 0),
        "n_nodes": int(m.get("n_nodes") or 0),
        "prune_on": bool(prune_on),
        "overlay_heat": bool(overlay_heat),
        "cost_columns": tuple(cost_columns or ()),
        "cost_model": bool(cost_model),
        "views_seen": tuple(sorted(views_seen or ())),
        "dashboards": int(dashboards or 0),
        "split_attr": split_attr,
        "split_verdict": verdict,
        "time_filter": bool(spec.get("time_from") or spec.get("time_to")),
        "cycle_filter": bool(spec.get("duration_pct")),
        "attr_expr": spec.get("attr_expr"),
        "performer_attr": str(performer_attr or "").strip(),
        "cost_candidates": tuple(cost_candidates or ()),
        "notation": notation,
        "log_name": log_name,
        "ever_saved": bool(ever_saved),
        "saved": bool(ever_saved) and saved_fingerprint == config_fingerprint,
    })
    return f


def _context_facts(d, f, cost_columns) -> Dict[str, Any]:
    """The numbers the contextual cards quote: span, cycle times, the
    slowest activity, rework, the cost hot spot, the main variants, the
    strongest hand-off, the busiest performer, and the attribute value that
    changes the cycle time most. Each is optional: a failure leaves it out."""
    import numpy as np
    import pandas as pd

    case, act, ts = "case:concept:name", "concept:name", "time:timestamp"
    out: Dict[str, Any] = {}
    t = pd.to_datetime(d[ts], utc=True, errors="coerce")
    try:
        lo, hi = t.min(), t.max()
        out["span_days"] = float((hi - lo).total_seconds() / 86400)
        out["first_day"], out["last_day"] = (lo.date().isoformat(),
                                             hi.date().isoformat())
    except Exception:
        pass
    dur = None
    try:
        from pm4py_ucm.util.timing import case_durations
        dur = case_durations(d).dropna()
        if len(dur):
            out["cycle_median"] = float(dur.median())
            out["cycle_p95"] = float(dur.quantile(0.95))
    except Exception:
        pass
    try:                                  # the slowest activity
        if f.get("interval"):
            st_ = pd.to_datetime(d["start_timestamp"], utc=True,
                                 errors="coerce")
            per = (t - st_).dt.total_seconds()
        else:
            prev = t.groupby(d[case].to_numpy()).shift(1)
            per = (t - prev).dt.total_seconds()
        med = per.groupby(d[act].to_numpy()).median().dropna()
        med = med[med > 0]
        if len(med):
            out["slowest_activity"] = (str(med.idxmax()), float(med.max()))
    except Exception:
        pass
    try:                                  # rework: an activity done again
        cnt = d.groupby([case, act], sort=False).size()
        again = cnt[cnt > 1]
        n_cases = f.get("n_cases") or 1
        out["rework_share"] = float(
            again.index.get_level_values(0).nunique() / n_cases)
        if len(again):
            out["rework_top"] = str(again.groupby(level=1).size().idxmax())
    except Exception:
        pass
    try:                                  # the costly step
        cols = [c for c in cost_columns if c in d.columns]
        if cols:
            cost = sum(pd.to_numeric(d[c], errors="coerce").fillna(0)
                       for c in cols)
            by = cost.groupby(d[act].to_numpy()).sum()
            if by.sum() > 0:
                out["cost_hotspot"] = (str(by.idxmax()),
                                       float(by.max() / by.sum()))
    except Exception:
        pass
    try:                                  # the main paths
        seqs = d.groupby(case, sort=False)[act].agg(tuple)
        vc = seqs.value_counts()
        out["top_variant_share"] = float(vc.iloc[0] / vc.sum())
        out["variants_80"] = int(np.searchsorted(
            np.cumsum(vc.to_numpy()) / vc.sum(), 0.8) + 1)
        out["top_activity"] = str(d[act].value_counts().index[0])
    except Exception:
        pass
    try:                                  # hand-offs and the busiest
        if "org:resource" in d.columns:
            r = d["org:resource"].astype(object)
            busiest = r.value_counts()
            if len(busiest):
                out["busiest_performer"] = (str(busiest.index[0]),
                                            int(busiest.iloc[0]))
            same_case = d[case].to_numpy()[1:] == d[case].to_numpy()[:-1]
            a_, b_ = r.to_numpy()[:-1], r.to_numpy()[1:]
            hand = pd.DataFrame({"a": a_, "b": b_})[
                same_case & (a_ != b_) & pd.notna(a_) & pd.notna(b_)]
            if len(hand):
                pairs = hand.value_counts()
                total = hand["a"].value_counts()
                share = pairs / total.reindex(
                    pairs.index.get_level_values(0)).to_numpy()
                big = share[pairs >= 20]
                if len(big):
                    (src, dst), sh = big.idxmax(), float(big.max())
                    out["handover_top"] = (str(src), str(dst), sh)
    except Exception:
        pass
    try:                                  # the value that changes most
        lo_v, hi_v = ATTR_VALUES
        best = None
        if dur is not None and len(dur):
            for a, n in f.get("case_attributes") or ():
                if not lo_v <= int(n) <= hi_v:
                    continue
                col = a if a in d.columns else (
                    f"case:{a}" if f"case:{a}" in d.columns else None)
                if col is None:
                    continue
                val = d.groupby(case, sort=False)[col].first()
                grp = pd.DataFrame({"v": val.reindex(dur.index),
                                    "d": dur}).dropna()
                stats = grp.groupby("v")["d"].agg(["median", "size"])
                stats = stats[(stats["size"] >= MIN_GROUP)
                              & (stats["median"] > 0)]
                if len(stats) < 2:
                    continue
                slow, fast = stats["median"].idxmax(), stats["median"].idxmin()
                ratio = float(stats.loc[slow, "median"]
                              / stats.loc[fast, "median"])
                if best is None or ratio > best[4]:
                    best = (str(a), str(slow), str(fast),
                            float(stats.loc[slow, "median"]), ratio,
                            float(stats.loc[fast, "median"]))
        if best:
            out["attribute_effect"] = best
            if best[4] >= EFFECT_RATIO:   # a segment worth a look
                out["segment_example"] = (best[0], best[1])
    except Exception:
        pass
    return out


#: "In this view you can also": the open view's other features.
VIEW_FEATURES: Dict[str, Tuple[str, ...]] = {
    "Model": (
        "Switch between UCM and BPMN, and set the map's height.",
        "Export the map as SVG, PNG, .jucm or BPMN, or pin it to a "
        "dashboard.",
        "Hover an element for its numbers; a stub opens its sub-map.",
        "Performers and costs on the map: set them in Log columns & "
        "costs…",
    ),
    "Scenarios": (
        "Synthesize executable scenarios and export the .jucm with them.",
        "Conditions mined on the OR-forks, from the case attributes.",
        "Simulate cases through the model.",
        "Export the non-fitting cases as a log.",
    ),
    "Family": (
        "One model per attribute value, side by side, in Cells.",
        "Compare two members: what differs, in activities and times.",
        "An interactive report to share.",
    ),
    "Organisation": (
        "Colour hand-offs by count, delay or cost.",
        "Click a performer to highlight its in- and out-flow.",
        "Each performer's profile: cases, activities, cost, service time.",
        "Authorisation: who may do what, and the events that break it.",
    ),
    "Dashboards": (
        "✦ Suggest: dashboards proposed from this log, each widget with its "
        "reason.",
        "+ Add widget; ✎ edits a widget, its grip reorders it, its corner "
        "resizes it.",
        "Targets per widget, and custom metrics in the ƒ language.",
        "New dashboard, Load and Save: dashboards travel with the project.",
    ),
}

#: A stable id for each line of :data:`VIEW_FEATURES`, in the same order:
#: what the curriculum's register of capabilities refers to
#: (``view:<View>/<id>`` in curriculum/capabilities.toml), since neither a
#: line's text nor its position is a name. A line added above needs an id
#: here, and then a decision on how it is taught.
VIEW_FEATURE_IDS: Dict[str, Tuple[str, ...]] = {
    "Model": ("notation", "export", "hover", "performers-costs"),
    "Scenarios": ("synthesize", "conditions", "simulate",
                  "export-non-fitting"),
    "Family": ("cells", "compare", "report"),
    "Organisation": ("colour", "highlight", "profile", "authorisation"),
    "Dashboards": ("suggest", "widgets", "targets-metrics", "load-save"),
}

_DOCS = "https://github.com/ProcessMining-uOttawa/pm4py-ucm/blob/main"

#: "Learn": (label, url).
LEARN: Tuple[Tuple[str, str], ...] = (
    ("Walkthrough of the app", f"{_DOCS}/web/README.md"),
    ("What every number means", f"{_DOCS}/docs/metrics.md"),
    # On `next` until 0.10 is released.
    ("Sharing a log safely",
     "https://github.com/ProcessMining-uOttawa/pm4py-ucm/blob/next/docs/"
     "privacy.md"),
)
