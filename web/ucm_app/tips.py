"""💡 "Did you know?": one line on the start page, about one feature.

The tips are **not a list to maintain**: they are read from the catalogue
the Next-steps guide already keeps (:mod:`ucm_app.guide`), so a feature that
gets a card or a line there gets a tip too:

* every :data:`guide.RULES` card — its title, its *why*, and where it is
  (the view, or the button that opens its window);
* every :data:`guide.VIEW_FEATURES` line — what a view offers;
* :data:`EXTRA` — the few features no card or view line names (add one here
  only when a feature has no place in the guide).

Pure (no Streamlit).
"""
from __future__ import annotations

import random
from typing import Optional, Tuple

from ucm_app import guide as _guide

#: Cards that only state the obvious first steps: not worth a tip.
SKIP_RULES = frozenset({"open_log", "map_columns", "mine", "ucm_notation"})

#: Features the guide has no card or view line for.
EXTRA: Tuple[str, ...] = (
    "**A wide table** (one row per case, a column per milestone) becomes an "
    "event log: *Convert a wide table…* in the Open window.",
    "**Excel and Parquet** logs open like CSV: pick the sheet and map the "
    "columns.",
    "**A saved project** reopens with every setting, filters and dashboards "
    "included.",
)

#: A tip, as plain text, is at most this long (one line on a laptop).
MAX_CHARS = 160


def _where(rule: _guide.Rule) -> str:
    a = rule.action
    if a.window:
        return f"*{a.label}*"
    if a.view:
        return f"the {a.view} view"
    return ""


def _rule_tip(rule: _guide.Rule) -> str:
    why = rule.why.rstrip(".")
    where = _where(rule)
    tail = f" ({where})" if where else ""
    return f"**{rule.title}**: {why[0].lower()}{why[1:]}{tail}."


def _view_tip(view: str, line: str) -> str:
    return f"In **{view}**: {line[0].lower()}{line[1:]}"


def all_tips() -> Tuple[str, ...]:
    """Every tip, in a stable order (guide cards, view lines, extras)."""
    out = [_rule_tip(r) for r in _guide.RULES if r.id not in SKIP_RULES]
    out += [_view_tip(v, line) for v, lines in _guide.VIEW_FEATURES.items()
            for line in lines]
    out += list(EXTRA)
    seen, uniq = set(), []
    for t in out:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return tuple(uniq)


def sources() -> dict:
    """Where each tip comes from: a guide card's id, ``view:<name>`` or
    ``extra:<index>``. The tutorial links a tip to a mission by it."""
    out = {}
    for r in _guide.RULES:
        if r.id not in SKIP_RULES:
            out.setdefault(_rule_tip(r), r.id)
    for v, lines in _guide.VIEW_FEATURES.items():
        for line in lines:
            out.setdefault(_view_tip(v, line), f"view:{v}")
    for i, t in enumerate(EXTRA):
        out.setdefault(t, f"extra:{i}")
    return out


def plain(tip: str) -> str:
    """The tip without its Markdown emphasis (for length checks)."""
    return tip.replace("**", "").replace("*", "")


def pick(rng: Optional[random.Random] = None) -> str:
    """One tip at random."""
    return (rng or random).choice(all_tips())
