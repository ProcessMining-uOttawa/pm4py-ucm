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
from typing import (Any, Callable, Dict, Iterable, List, Mapping, Optional,
                    Tuple)

__all__ = ["STAGES", "STAGE_DONE", "RULES", "Rule", "Action", "Card",
           "suggest", "stage_cards", "journey", "stage_done", "log_facts", "VIEW_FEATURES", "LEARN",
           "rule_by_id"]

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
    ``open``, ``save``, ``cols``, ``filter``, ``rename``, ``overlay``,
    ``split``, ``decomp``), on filter-window ``tab``, after setting the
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


def _seen(f: Facts, view: str) -> bool:
    return view in set(f.get("views_seen") or ())


# ---- the rules ---------------------------------------------------------------
# Thresholds are named so they can be tuned in one place.

MANY_ACTIVITIES = 30          # more than this: suggest simplifying
VARIANT_RATIO = 0.2           # variants > this share of cases: spaghetti
MIN_VARIANTS = 20             # ...and at least this many variants
RARE_ENDPOINT_SHARE = 0.05    # a start/end activity this rare looks cut
MIN_CUT_SHARE = 0.01          # cases with a rare endpoint: at least this share
MAX_CUT_SHARE = 0.3           # ...and at most this (more: many legitimate
                              # starts/ends, not cut cases)
BUSY_NODES = 80               # a map this big: drop infrequent paths
BIG_SINGLE_MAP = 60           # one map this big: decompose
LOW_FIT = 0.8                 # below this: refine the filters
ATTR_VALUES = (2, 12)         # a case attribute worth comparing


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
        return (f"{_n(ev)} back-to-back repeats in {_n(f.get('repeat_cases'))} "
                f"cases, most of *{f.get('repeat_top')}*.")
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
    if f.get("mined") and fit is not None and fit < 1 and not _seen(
            f, "Scenarios"):
        return (f"{_n(f.get('n_unfit'))} cases ({_pct(1 - fit)}) do not fit "
                "the model exactly.")
    return None


def _heat_map(f):
    if f.get("mined") and not f.get("overlay_heat"):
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
    if f.get("mined") and not int(f.get("dashboards") or 0) and not _seen(
            f, "Dashboards"):
        return "No dashboard yet: suggested ones are built from this log."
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


def _first_attr(f):
    attrs = _attrs(f)
    v = f.get("split_verdict")
    return v[0] if v else (attrs[0][0] if attrs else None)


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
         done=lambda f: "Only complete cases are kept." if f.get("endpoints_on") else None),
    Rule("collapse_repeats", "prepare", "Collapse repeated events",
         "The same activity several times in a row shows as a self-loop "
         "and inflates frequencies and rework.",
         _collapse_repeats, Action("Cleaning…", window="filter",
                                   tab="cleaning"),
         condition='an activity repeats in a row',
         done=lambda f: "Repeated events are collapsed." if f.get("repeats_on") else None),
    Rule("rename", "prepare", "Merge near-duplicate activities",
         "Two names for one step split its counts and its paths.",
         _rename, Action("Rename…", window="rename"),
         condition='near-duplicate activity names',
         done=lambda f: "Activities are renamed." if f.get("renamed") else None),
    Rule("simplify", "prepare", "Focus on the main activities",
         "Keep the most frequent activities; the process flows around the "
         "others.",
         _simplify, Action("Activities…", window="filter", tab="activities"),
         condition='more than 30 activities',
         done=lambda f: "An activity filter is on." if f.get("activity_filter") else None),
    Rule("main_variants", "prepare", "Keep the main variants",
         "The few frequent paths usually tell the story; the rare ones are "
         "noise or exceptions.",
         _main_variants, Action("Variants…", window="filter",
                                tab="variants"),
         condition='variants > 20% of cases',
         done=lambda f: "A variant filter is on." if f.get("variant_filter") else None),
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
         done=lambda f: "Infrequent paths are dropped." if f.get("prune_on") else None),
    Rule("decompose", "mine", "Split the map into sub-maps",
         "A custom decomposition gives each phase its own map behind a stub.",
         _decompose, Action("Decomposition…", window="decomp"),
         condition='one map > 60 elements',
         done=lambda f: f"The model has {f.get('n_maps')} maps." if int(f.get("n_maps") or 0) > 1 else None),
    # ---- Explain
    Rule("non_fitting", "explain", "Look at the cases that do not fit",
         "They are exceptions, errors or a part of the process the map "
         "leaves out.",
         _non_fitting, Action("Scenarios view", view="Scenarios"),
         condition='fitness < 100%',
         done=lambda f: "Scenarios view visited." if _seen(f, "Scenarios") else None),
    Rule("heat_map", "explain", "See where time goes",
         "A heat-map colours each activity by its time.",
         _heat_map, Action("Performance overlay…", window="overlay"),
         condition='heat-map off',
         done=lambda f: "The heat-map is on." if f.get("overlay_heat") else None),
    Rule("costs", "explain", "Price the process",
         "Costs per activity on the map, and per performer.",
         _costs, Action("Organisation view", view="Organisation"),
         condition='cost columns mapped',
         done=lambda f: "Organisation view visited." if f.get("cost_columns") and _seen(f, "Organisation") else None),
    Rule("handover", "explain", "Who hands work to whom",
         "The hand-over network and each performer's profile.",
         _handover, Action("Organisation view", view="Organisation"),
         condition='several performers',
         done=lambda f: "Organisation view visited." if _seen(f, "Organisation") else None),
    Rule("dashboard", "explain", "Build a dashboard",
         "Charts of cases, activities and times, suggested from this log.",
         _dashboard, Action("Dashboards view", view="Dashboards"),
         condition='no dashboard yet',
         done=lambda f: "A dashboard exists." if int(f.get("dashboards") or 0) else ("Dashboards view visited." if _seen(f, "Dashboards") else None)),
    Rule("refine", "explain", "Refine the filters",
         "What the map leaves out often points back to the data.",
         _refine, Action("Filter the log…", window="filter",
                         tab="variants"),
         condition='fitness < 80%, no filter',
         done=lambda f: "Filters are on." if f.get("filters_on") else None),
    # ---- Compare
    Rule("split_advisor", "compare", "Ask the split advisor",
         "It tells whether an attribute separates processes or only varies "
         "one.",
         _split_advisor, Action("Split by attribute…", window="split"),
         condition='a case attribute with 2-12 values',
         done=lambda f: f"The advisor ran: *{f['split_verdict'][0]}*, {f['split_verdict'][1]}." if f.get("split_verdict") else None),
    Rule("split_by", "compare", "Split by attribute",
         "One model per value, for a log that mixes processes.",
         _split_by, Action("Split by attribute…", window="split"),
         condition='advisor: split',
         done=lambda f: f"Split by *{f.get('split_attr')}*." if f.get("split_attr") else None),
    Rule("family", "compare", "Compare a family of models",
         "One model per value, side by side, with what differs.",
         _family, Action("Family view", view="Family",
                         set=lambda f: ({"cfg_family_attrs": [_first_attr(f)]}
                                        if _first_attr(f) else {})),
         condition='advisor: one process, variations',
         done=lambda f: "Family view visited." if _seen(f, "Family") else None),
    # ---- Share
    Rule("pseudonymise", "share", "Pseudonymise before sharing",
         "Numbered names instead of case IDs and people; the mapping stays "
         "with you.",
         _pseudonymise, Action("Privacy…", window="filter", tab="privacy"),
         condition='people named, privacy off',
         done=lambda f: "The log is pseudonymised." if f.get("privacy_on") else None),
    Rule("save", "share", "Save your work",
         "A project reopens with every setting; a bundle carries the log.",
         _save, Action("Save…", window="save"),
         condition='unsaved changes',
         done=lambda f: "Saved, with no change since." if f.get("saved") else None),
    Rule("export", "share", "Export the model",
         "A .jucm for jUCMNav, BPMN, or a Python pipeline that redoes it all.",
         _export, Action("Save or export…", window="save"),
         condition='saved'),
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
    return [c for *_k, c in cards[:limit]]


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


def log_facts(df, case_attributes: Iterable[Tuple[str, int]] = ()) -> Dict[str, Any]:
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
    f["near_duplicates"] = near_duplicates(
        d[act].value_counts().index.astype(str))
    f["interval"] = ("start_timestamp" in d.columns
                     and bool(pd.notna(d["start_timestamp"]).any()))
    f["n_resources"] = (int(d["org:resource"].nunique())
                        if "org:resource" in d.columns else 0)
    f["case_attributes"] = [(str(a), int(n)) for a, n in case_attributes]
    return f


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
    ),
    "Dashboards": (
        "Suggested dashboards from this log, or your own charts.",
        "Custom metrics with the ƒ language.",
        "Export a brief for an external LLM.",
    ),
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
