"""The mined OR-fork conditions in plain language (issue #351).

A deterministic rendering, no language model: the conditions the
data-driven synthesis mines are a top-level OR of AND clauses of
comparisons on case attributes (:mod:`.expression_minimizer` parses
them), so each can be said as a sentence::

    Amount > 500000 && Channel == Web
    -> "when the Amount is above 5,000.00 and the Channel is Web"

With the attributes' specifications (the synthesis keeps them on the
scenario group) a sentence names an attribute as the log does, gives a
number at its own scale (an amount with two decimals is mined as an
integer a hundred times larger) and a value as it was written before
it was made a jUCMNav identifier. Without them it uses the names and
values of the expression.

A condition on the variant variable (``variant_id == v3``) is not a
rule about the business: it says which recorded variant takes the
branch, and the sentence says so rather than paraphrase it. The same
for a loop counter.

An expression outside this grammar is returned as ``None``: the caller
shows the formula.
"""
from __future__ import annotations

import math
import re
from typing import Dict, List, Mapping, Optional, Sequence

from .expression_minimizer import Literal, _parse_dnf

__all__ = ["describe_condition", "VARIANT_VARIABLE"]

#: The variable the variant-driven encoding writes its conditions on.
VARIANT_VARIABLE = "variant_id"

#: The names the synthesis gives its loop counters (``_loop_context_name``:
#: ``Loop_AmendDoc``, or ``loop_counter_<id>``), used only when the caller
#: does not say which variables are counters.
_COUNTER_NAME = re.compile(r"^(Loop_\w+|loop_counter_\d+)$")
#: What a paraphrase may stand on: a variable, and a value that is a
#: number, an identifier or a boolean. Anything else (``5 + 3``) keeps the
#: formula.
_NAME = re.compile(r"^[A-Za-z_]\w*$")
_LITERAL = re.compile(r"^(-?\d+(\.\d+)?|[A-Za-z_]\w*)$")

_BOUND_WORDS = {
    ">": "above", ">=": "at least", "<": "below", "<=": "at most",
}


def _spec(name: str, specs: Optional[Mapping]):
    return (specs or {}).get(name)


def _attribute(name: str, specs: Optional[Mapping]) -> str:
    """The attribute's name as the log has it, ``case:`` dropped."""
    spec = _spec(name, specs)
    shown = getattr(spec, "source_name", None) or name
    if shown.startswith("case:"):
        shown = shown[len("case:"):]
    return f"the {shown}"


def _number(raw: str, spec) -> str:
    """A bound at the attribute's own scale, with thousands separators."""
    try:
        value = float(raw)
    except ValueError:
        return raw
    scale = int(getattr(spec, "scale_factor", 1) or 1)
    if scale > 1:
        decimals = max(0, round(math.log10(scale)))
        return f"{value / scale:,.{decimals}f}"
    if value == int(value):
        return f"{int(value):,}"
    return f"{value:,}"


def _value(raw: str, spec) -> str:
    """An enumeration literal as the log wrote it."""
    mapping = getattr(spec, "enum_value_mapping", None) or {}
    return str(mapping.get(raw, raw))


def _or_list(items: Sequence[str], word: str = "or") -> str:
    items = list(items)
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f" {word} " + items[-1]


def _about(name: str, literals: List[Literal], specs) -> str:
    """Every comparison one clause makes on one attribute, as one phrase."""
    spec = _spec(name, specs)
    subject = _attribute(name, specs)
    equal = [v for _, op, v in literals if op == "=="]
    unequal = [v for _, op, v in literals if op == "!="]
    lower = [(op, v) for _, op, v in literals if op in (">", ">=")]
    upper = [(op, v) for _, op, v in literals if op in ("<", "<=")]
    parts: List[str] = []
    for v in equal:
        if v in ("true", "false"):
            parts.append(f"{subject} is {'true' if v == 'true' else 'false'}")
        else:
            parts.append(f"{subject} is {_value(v, spec)}")
    if unequal:
        shown = [_value(v, spec) for v in unequal]
        if len(shown) == 1:
            parts.append(f"{subject} is not {shown[0]}")
        else:
            parts.append(f"{subject} is neither "
                         + _or_list(shown, "nor"))
    if lower and upper:
        (lo_op, lo), (hi_op, hi) = lower[0], upper[0]
        parts.append(f"{subject} is {_BOUND_WORDS[lo_op]} "
                     f"{_number(lo, spec)} and {_BOUND_WORDS[hi_op]} "
                     f"{_number(hi, spec)}")
        lower, upper = lower[1:], upper[1:]
    for op, v in lower + upper:
        parts.append(f"{subject} is {_BOUND_WORDS[op]} {_number(v, spec)}")
    return " and ".join(parts)


def _clause(clause, specs) -> str:
    by_name: Dict[str, List[Literal]] = {}
    for lit in sorted(clause):
        by_name.setdefault(lit[0], []).append(lit)
    return " and ".join(_about(n, lits, specs) for n, lits in by_name.items())


def _is_counter(name: str, specs, counters) -> bool:
    if specs and name in specs:
        return False            # a real attribute, whatever its name
    if counters is not None:
        return name in counters
    return bool(_COUNTER_NAME.match(name))


def _not_a_rule(clauses, specs, counters) -> Optional[str]:
    """The sentence for a condition on the variant or a loop counter."""
    names = {lit[0] for c in clauses for lit in c}
    if VARIANT_VARIABLE in names and not (specs and VARIANT_VARIABLE in specs):
        variants = sorted({lit[2] for c in clauses for lit in c
                           if lit[0] == VARIANT_VARIABLE and lit[1] == "=="})
        which = _or_list(variants) if variants else "some variants"
        return ("not a rule about the case's data: taken by the recorded "
                f"variant{'s' if len(variants) > 1 else ''} {which}")
    if any(_is_counter(n, specs, counters) for n in names):
        return ("not a rule about the case's data: a count of the "
                "loop's remaining iterations")
    return None


def describe_condition(expression: str,
                       attribute_specs: Optional[Mapping] = None,
                       counters: Optional[Sequence[str]] = None,
                       ) -> Optional[str]:
    """The condition ``expression`` as a sentence, or ``None``.

    ``attribute_specs`` maps a jUCMNav variable name to its
    :class:`~.decision_mining.AttributeSpec`; without it the sentence
    uses the expression's own names and values. ``counters`` names the
    loop counters (the synthesis keeps them on the group); without it a
    variable named as the synthesis names its counters, and not an
    attribute of ``attribute_specs``, is taken for one. ``"true"`` and
    ``"false"`` have sentences of their own; an expression this module
    cannot read returns ``None``.
    """
    text = (expression or "").strip()
    if not text:
        return None
    if text == "true":
        return "always: every case takes this branch"
    if text == "false":
        return "never: no case is sent this way by the mined rule"
    clauses = _parse_dnf(text)
    if not clauses:
        return None
    if not all(_NAME.match(n) and _LITERAL.match(v)
               for c in clauses for n, _, v in c):
        return None
    counter_set = None if counters is None else set(counters)
    other = _not_a_rule(clauses, attribute_specs, counter_set)
    if other:
        return other
    # One attribute equal to one of several values: a list.
    if len(clauses) > 1 and all(len(c) == 1 for c in clauses):
        lits = [next(iter(c)) for c in clauses]
        if len({l[0] for l in lits}) == 1 and all(l[1] == "==" for l in lits) \
                and not {l[2] for l in lits} & {"true", "false"}:
            spec = _spec(lits[0][0], attribute_specs)
            return (f"when {_attribute(lits[0][0], attribute_specs)} is "
                    + _or_list([_value(l[2], spec) for l in lits]))
    phrases = [_clause(c, attribute_specs) for c in clauses]
    if len(phrases) == 1:
        return "when " + phrases[0]
    if any(" and " in p for p in phrases):
        return "when " + "; or ".join(phrases)
    return "when " + ", or ".join(phrases)
