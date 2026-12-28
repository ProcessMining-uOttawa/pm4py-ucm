"""The ƒ custom-metric grammar — a small, closed expression language.

A custom metric is a per-case expression, optionally narrowed by a
``where`` clause, which :mod:`~pm4py_ucm.algo.dashboards.engine` then
aggregates like any catalog metric. It exists so a user can measure
something the catalog does not name — "share of high-value claims that
were appealed", "days from registration to payment over €500" — without
anyone shipping code.

Closed, and no ``eval``
-----------------------
The grammar is deliberately tiny and is parsed to an explicit AST, never
handed to a language ``eval``. Nothing a user types can reach the host:
the only operations are the ones enumerated here, over the only data the
fact table exposes. This is the same reason the rest of the dashboard
computes client-side over a snapshot rather than shipping a query to a
server.

One value type
--------------
Every expression evaluates, per case, to a **number or null** — there are
no strings at runtime. Strings appear as the *names* inside a call
(``contains("Payment")``), and in one other place: as the right- (or
left-) hand operand of a categorical **equality**, ``attr("Channel") ==
"Web"``. That form is still resolved to a per-case ``1``/``0``/null — the
string is matched against the attribute's value dictionary, never carried
as a runtime value — so the grammar stays single-typed and keeps agreeing
between the Python evaluator here and the JS one in ``dash-engine.js``: a
bare string used anywhere else (arithmetic, an inequality) is an error.
A comparison yields ``1``/``0``; ``null`` (a missing time, an absent
attribute) propagates through arithmetic and comparison and is dropped by
aggregation, exactly as everywhere else in the engine.

Grammar
-------
::

    formula     := orExpr [ "where" orExpr ]
    orExpr      := andExpr ( "or" andExpr )*
    andExpr     := notExpr ( "and" notExpr )*
    notExpr     := "not" notExpr | comparison
    comparison  := additive ( ("=="|"!="|">"|">="|"<"|"<=") additive )?
    additive    := term ( ("+"|"-") term )*
    term        := unary ( ("*"|"/") unary )*
    unary       := "-" unary | primary
    primary     := number | string | call | "(" orExpr ")"
    call        := IDENT "(" [ arg ( "," arg )* ] ")"

A ``string`` primary is only valid as one side of an ``==``/``!=`` whose
other side is an ``attr("…")`` (a categorical equality); anywhere else it
is a parse-time-legal but evaluate-time error.

Functions (all per case):

======================  ===========================================
``duration()``          case length, days
``contains(act)``       1 if the case has ``act``, else 0
``count(act)``          occurrences of ``act`` in the case
``time_between(a, b)``  days, first ``a`` to the first ``b`` after it;
                        null when that never happens
``timestamp(act)``      epoch seconds of the first ``act``, else null
``starts_with(a, …)``   1 if the case starts with any of the activities
                        (the one(s) at its earliest start; all of them on
                        a tie), else 0
``ends_with(a, …)``     1 if the case ends with any of the activities
                        (the one(s) at its latest completion), else 0
``attr(name)``          a **numeric** case attribute (null if absent or
                        non-numeric) for use in arithmetic / inequalities;
                        for a categorical attribute use the equality form
                        ``attr(name) == "value"`` (or ``!=``) instead,
                        which matches the value against the attribute's
                        dictionary and yields ``1``/``0``/null.
``has_value(name)``     1 if the case has a value of the attribute, else 0:
                        ``not has_value(name)`` is the cases without one,
                        which no comparison matches
======================  ===========================================

Result type
-----------
Inferred from the AST and used exactly as a catalog metric's is — to pick
the unit and the aggregations offered. A formula whose top operation is a
comparison or a logical is a 0/1 indicator → ``percent`` (aggregate with
``share``). One that mentions any time function → ``time``. Otherwise →
``count``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

#: Function name → exact argument count. Arity is checked at parse time;
#: whether a named activity/attribute exists is a soft check against the
#: log (see :func:`unknown_names`), not a parse error.
FUNCTIONS: Dict[str, int] = {
    "duration": 0,
    "contains": 1,
    "count": 1,
    "time_between": 2,
    "timestamp": 1,
    "attr": 1,
    "has_value": 1,
    # -1 = one or more arguments (any of these activities).
    "starts_with": -1,
    "ends_with": -1,
}

#: The language at a glance, for an in-app reference: ``(section,
#: ((syntax, what it gives), …))``. Every function of :data:`FUNCTIONS`
#: appears (a test holds them together), in the words a user needs.
REFERENCE = (
    ("Case functions (one value per case)", (
        ("duration()", "case length, in days (earliest start to latest "
                       "completion)"),
        ('contains("A")', "1 if the case has activity A, else 0"),
        ('count("A")', "how many times A occurs in the case"),
        ('starts_with("A", "B", …)', "1 if the case starts with any of the "
                                    "activities, else 0"),
        ('ends_with("Y", "Z", …)', "1 if the case ends with any of the "
                                  "activities, else 0"),
        ('time_between("A", "B")', "days from the first A to the first B "
                                  "after it; empty if never"),
        ('timestamp("A")', "when the first A happened (epoch seconds)"),
        ('attr("Name")', "a numeric case attribute, e.g. "
                         'attr("Claim_Value") > 500'),
        ('attr("Name") == "value"', "a categorical case attribute (or !=)"),
        ('has_value("Name")', "1 if the case has a value of the attribute, "
                              "else 0"),
    )),
    ("Operators", (
        ("+  -  *  /", "arithmetic"),
        ("==  !=  >  >=  <  <=", "comparisons: 1 (true) or 0 (false)"),
        ("and  or  not", "combine conditions"),
        ("( … )", "grouping"),
        ("… where <condition>", "dashboards: measure only the cases where "
                               "the condition holds"),
    )),
    ("Examples", (
        ('attr("Channel") == "Online" and duration() > 10',
         "online cases that took more than 10 days"),
        ('starts_with("Register") and not ends_with("Close")',
         "registered cases that never closed"),
        ('count("Review") >= 2', "cases reviewed more than once"),
        ('time_between("Submit", "Pay") > 30',
         "paid more than 30 days after submission"),
    )),
)

#: Functions that make the whole formula time-valued.
_TIME_FUNCS = {"duration", "time_between", "timestamp"}

_KEYWORDS = {"where", "and", "or", "not"}
_COMPARISONS = {"==", "!=", ">", ">=", "<", "<="}


def _attr_name(node: Dict[str, Any]) -> Optional[str]:
    """The attribute name if ``node`` is an ``attr("…")`` call, else None."""
    if (node.get("t") == "call" and node.get("fn") == "attr"
            and node.get("args") and node["args"][0]["t"] == "str"):
        return node["args"][0]["v"]
    return None


def _categorical_operands(l: Dict[str, Any], r: Dict[str, Any]):
    """``(attr_name, string_value)`` when one side is ``attr("…")`` and the
    other a quoted string — the shape of a categorical equality — else None."""
    name = _attr_name(l)
    if name is not None and r.get("t") == "str":
        return name, r["v"]
    name = _attr_name(r)
    if name is not None and l.get("t") == "str":
        return name, l["v"]
    return None


class FormulaError(ValueError):
    """A formula that does not parse. The message is written for the
    editor to show verbatim, so it names the problem, not the internals."""


# ---------------------------------------------------------------------------
# Tokeniser
# ---------------------------------------------------------------------------

@dataclass
class _Tok:
    kind: str            # num str ident op lparen rparen comma kw
    value: Any
    pos: int


def _tokenize(text: str) -> List[_Tok]:
    toks: List[_Tok] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c in "()":
            toks.append(_Tok("lparen" if c == "(" else "rparen", c, i))
            i += 1
            continue
        if c == ",":
            toks.append(_Tok("comma", c, i))
            i += 1
            continue
        if c in "\"'":
            j = i + 1
            while j < n and text[j] != c:
                j += 1
            if j >= n:
                raise FormulaError(f"Unclosed string starting at position {i}.")
            toks.append(_Tok("str", text[i + 1:j], i))
            i = j + 1
            continue
        if c.isdigit() or (c == "." and i + 1 < n and text[i + 1].isdigit()):
            j = i
            while j < n and (text[j].isdigit() or text[j] == "."):
                j += 1
            try:
                toks.append(_Tok("num", float(text[i:j]), i))
            except ValueError:
                raise FormulaError(f"Bad number {text[i:j]!r}.")
            i = j
            continue
        if c.isalpha() or c == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            word = text[i:j]
            toks.append(_Tok("kw" if word in _KEYWORDS else "ident", word, i))
            i = j
            continue
        # operators, longest first so >= is not read as > then =
        two = text[i:i + 2]
        if two in ("==", "!=", ">=", "<="):
            toks.append(_Tok("op", two, i))
            i += 2
            continue
        if c in "+-*/><":
            toks.append(_Tok("op", c, i))
            i += 1
            continue
        if c == "=":
            raise FormulaError(
                f"Use == for comparison, not = (position {i}).")
        raise FormulaError(f"Unexpected character {c!r} at position {i}.")
    toks.append(_Tok("end", None, len(text)))
    return toks


# ---------------------------------------------------------------------------
# Parser (recursive descent)
# ---------------------------------------------------------------------------

class _Parser:
    def __init__(self, toks: List[_Tok]):
        self.toks = toks
        self.i = 0

    def _peek(self) -> _Tok:
        return self.toks[self.i]

    def _next(self) -> _Tok:
        t = self.toks[self.i]
        self.i += 1
        return t

    def _expect(self, kind: str, what: str) -> _Tok:
        t = self._peek()
        if t.kind != kind:
            raise FormulaError(
                f"Expected {what} but found "
                f"{t.value if t.value is not None else 'end of formula'}.")
        return self._next()

    def parse(self) -> Dict[str, Any]:
        node = self._or()
        if self._peek().kind == "kw" and self._peek().value == "where":
            self._next()
            cond = self._or()
            node = {"t": "where", "e": node, "cond": cond}
        if self._peek().kind != "end":
            t = self._peek()
            raise FormulaError(f"Unexpected {t.value!r} after the formula.")
        return node

    def _or(self):
        node = self._and()
        while self._peek().kind == "kw" and self._peek().value == "or":
            self._next()
            node = {"t": "logic", "op": "or", "l": node, "r": self._and()}
        return node

    def _and(self):
        node = self._not()
        while self._peek().kind == "kw" and self._peek().value == "and":
            self._next()
            node = {"t": "logic", "op": "and", "l": node, "r": self._not()}
        return node

    def _not(self):
        if self._peek().kind == "kw" and self._peek().value == "not":
            self._next()
            return {"t": "not", "e": self._not()}
        return self._comparison()

    def _comparison(self):
        node = self._additive()
        t = self._peek()
        if t.kind == "op" and t.value in _COMPARISONS:
            self._next()
            return {"t": "cmp", "op": t.value, "l": node,
                    "r": self._additive()}
        return node

    def _additive(self):
        node = self._term()
        while self._peek().kind == "op" and self._peek().value in ("+", "-"):
            op = self._next().value
            node = {"t": "bin", "op": op, "l": node, "r": self._term()}
        return node

    def _term(self):
        node = self._unary()
        while self._peek().kind == "op" and self._peek().value in ("*", "/"):
            op = self._next().value
            node = {"t": "bin", "op": op, "l": node, "r": self._unary()}
        return node

    def _unary(self):
        if self._peek().kind == "op" and self._peek().value == "-":
            self._next()
            return {"t": "neg", "e": self._unary()}
        return self._primary()

    def _primary(self):
        t = self._peek()
        if t.kind == "num":
            self._next()
            return {"t": "num", "v": t.value}
        if t.kind == "lparen":
            self._next()
            node = self._or()
            self._expect("rparen", "a closing )")
            return node
        if t.kind == "ident":
            return self._call()
        if t.kind == "str":
            # A quoted value is only meaningful as the operand of a
            # categorical == / != against an attr(...); the evaluator
            # enforces that. Parsing it as an atom (rather than erroring
            # here) is what lets ``attr("Channel") == "Web"`` parse.
            self._next()
            return {"t": "str", "v": t.value}
        raise FormulaError(
            f"Expected a number or a function, found "
            f"{t.value if t.value is not None else 'end of formula'}.")

    def _call(self):
        name = self._next().value
        if name not in FUNCTIONS:
            raise FormulaError(
                f"Unknown function {name!r}. Available: "
                f"{', '.join(sorted(FUNCTIONS))}.")
        self._expect("lparen", f"( after {name}")
        args: List[Dict[str, Any]] = []
        if self._peek().kind != "rparen":
            args.append(self._arg())
            while self._peek().kind == "comma":
                self._next()
                args.append(self._arg())
        self._expect("rparen", f"a closing ) for {name}(")
        want = FUNCTIONS[name]
        if want < 0:
            if not args:
                raise FormulaError(
                    f"{name}() takes at least one activity, got none.")
        elif len(args) != want:
            raise FormulaError(
                f"{name}() takes {want} argument"
                f"{'' if want == 1 else 's'}, got {len(args)}.")
        return {"t": "call", "fn": name, "args": args}

    def _arg(self):
        t = self._peek()
        if t.kind == "str":
            self._next()
            return {"t": "str", "v": t.value}
        raise FormulaError(
            "A function argument must be a quoted name like \"Payment\".")


def _validate(node: Dict[str, Any]) -> None:
    """Reject a quoted string used anywhere but as the operand of a
    categorical ``==``/``!=``. Strings that are *function arguments* live in
    ``node["args"]`` (a list, not a dict child) and are legitimate — they are
    never visited here."""
    t = node.get("t")
    if t == "cmp" and _categorical_operands(node["l"], node["r"]) is not None:
        if node["op"] not in ("==", "!="):
            raise FormulaError(
                "A quoted value can only be compared with == or !=, "
                f"not {node['op']}.")
        for child in (node["l"], node["r"]):
            if child.get("t") != "str":   # the attr(...) side, not the value
                _validate(child)
        return
    if t == "str":
        raise FormulaError(
            f'A quoted value like "{node["v"]}" is only a value when compared '
            'to a categorical attribute with == or !=, '
            'e.g. attr("Channel") == "Web".')
    for v in node.values():
        if isinstance(v, dict):
            _validate(v)


def parse(text: str) -> Dict[str, Any]:
    """Parse a formula to its AST, or raise :class:`FormulaError`."""
    if not text or not text.strip():
        raise FormulaError("The formula is empty.")
    ast = _Parser(_tokenize(text)).parse()
    _validate(ast)
    return ast


# ---------------------------------------------------------------------------
# Static analysis
# ---------------------------------------------------------------------------

def result_type(ast: Dict[str, Any]) -> str:
    """``"time"`` / ``"percent"`` / ``"count"`` — see the module docstring."""
    top = ast["e"] if ast["t"] == "where" else ast
    # A 0/1 indicator aggregates into a percentage: a comparison, a
    # logical, or a bare contains() (which is itself 0/1).
    if top["t"] in ("cmp", "logic", "not"):
        return "percent"
    if top["t"] == "call" and top["fn"] in ("contains", "starts_with",
                                            "ends_with", "has_value"):
        return "percent"
    if _references_time(ast):
        return "time"
    return "count"


def _references_time(node: Dict[str, Any]) -> bool:
    if node["t"] == "call":
        return node["fn"] in _TIME_FUNCS
    return any(_references_time(v) for k, v in node.items()
              if isinstance(v, dict)) or any(
        _references_time(a) for a in node.get("args", []))


def _string_args(node: Dict[str, Any], fn: str) -> List[str]:
    out: List[str] = []
    if node.get("t") == "call" and node["fn"] == fn:
        out += [a["v"] for a in node["args"] if a["t"] == "str"]
    for k, v in node.items():
        if isinstance(v, dict):
            out += _string_args(v, fn)
    for a in node.get("args", []):
        out += _string_args(a, fn)
    return out


def referenced_activities(ast: Dict[str, Any]) -> List[str]:
    names: set = set()
    for fn in ("contains", "count", "timestamp", "starts_with", "ends_with"):
        names.update(_string_args(ast, fn))
    for a, b in _pairs(ast):
        names.update((a, b))
    return sorted(names)


def _pairs(node: Dict[str, Any]) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    if node.get("t") == "call" and node["fn"] == "time_between":
        a, b = node["args"]
        if a["t"] == "str" and b["t"] == "str":
            out.append((a["v"], b["v"]))
    for k, v in node.items():
        if isinstance(v, dict):
            out += _pairs(v)
    for a in node.get("args", []):
        out += _pairs(a)
    return out


def _calls(node: Dict[str, Any], fn: str) -> List[Dict[str, Any]]:
    """Every call of ``fn`` in the AST."""
    out: List[Dict[str, Any]] = []
    if node.get("t") == "call" and node.get("fn") == fn:
        out.append(node)
    for k, v in node.items():
        if isinstance(v, dict):
            out += _calls(v, fn)
    for a in node.get("args", []):
        if isinstance(a, dict):
            out += _calls(a, fn)
    return out


def referenced_attributes(ast: Dict[str, Any]) -> List[str]:
    return sorted(set(_string_args(ast, "attr")
                      + _string_args(ast, "has_value")))


def unknown_names(ast: Dict[str, Any], activities, attributes) -> List[str]:
    """Names referenced by the formula that the log does not have.

    A soft check for the editor — a likely typo, surfaced as a warning
    rather than a parse error, because the evaluator handles an unknown
    activity gracefully (its count is 0) and a formula may legitimately
    be written before its target exists.
    """
    acts = set(activities)
    attrs = set(attributes)
    missing = [a for a in referenced_activities(ast) if a not in acts]
    missing += [f"attr:{a}" for a in referenced_attributes(ast)
                if a not in attrs]
    return missing


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

def evaluate(ast: Dict[str, Any], base: Dict[str, Any], n_cases: int):
    """``[n_cases]`` float array of the formula's per-case value.

    ``base`` maps each function name to a callable returning a per-case
    array — supplied by the engine, so this module needs no knowledge of
    the fact table and cannot drift from the catalog metrics that share
    those primitives. ``NaN`` is null; it propagates and is dropped by
    aggregation.
    """
    import numpy as np

    def ev(node):
        t = node["t"]
        if t == "num":
            return np.full(n_cases, node["v"], dtype=np.float64)
        if t == "str":
            raise FormulaError(
                f'A quoted value like "{node["v"]}" is only a value when '
                'compared to a categorical attribute with == or !=, '
                'e.g. attr("Channel") == "Web".')
        if t == "call":
            fn = base[node["fn"]]
            args = [a["v"] for a in node["args"]]
            return np.asarray(fn(*args), dtype=np.float64)
        if t == "neg":
            return -ev(node["e"])
        if t == "bin":
            l, r = ev(node["l"]), ev(node["r"])
            if node["op"] == "+":
                return l + r
            if node["op"] == "-":
                return l - r
            if node["op"] == "*":
                return l * r
            # divide, with /0 → null rather than inf poisoning the mean
            with np.errstate(divide="ignore", invalid="ignore"):
                out = l / r
            out[~np.isfinite(out)] = np.nan
            # but keep a genuine nan-from-input as nan (already is)
            return out
        if t == "cmp":
            op = node["op"]
            # Categorical equality: attr("X") == "value" (either order).
            # Resolved through the base's attr_eq primitive (which knows the
            # attribute's value dictionary) rather than numerically, so a
            # string operand never needs a numeric value.
            cat = _categorical_operands(node["l"], node["r"])
            if cat is not None:
                if op not in ("==", "!="):
                    raise FormulaError(
                        "A quoted value can only be compared with == or !=, "
                        f"not {op}.")
                name, value = cat
                eq = np.asarray(base["attr_eq"](name, value),
                                dtype=np.float64)
                if op == "!=":
                    out = 1.0 - eq
                    out[np.isnan(eq)] = np.nan
                    return out
                return eq
            l, r = ev(node["l"]), ev(node["r"])
            if op == "==":
                res = (l == r)
            elif op == "!=":
                res = (l != r)
            elif op == ">":
                res = (l > r)
            elif op == ">=":
                res = (l >= r)
            elif op == "<":
                res = (l < r)
            else:
                res = (l <= r)
            out = res.astype(np.float64)
            out[np.isnan(l) | np.isnan(r)] = np.nan
            return out
        if t == "logic":
            l, r = ev(node["l"]), ev(node["r"])
            lb, rb = (l != 0), (r != 0)
            if node["op"] == "and":
                out = (lb & rb).astype(np.float64)
            else:
                out = (lb | rb).astype(np.float64)
            out[np.isnan(l) | np.isnan(r)] = np.nan
            return out
        if t == "not":
            e = ev(node["e"])
            out = (e == 0).astype(np.float64)
            out[np.isnan(e)] = np.nan
            return out
        if t == "where":
            val = ev(node["e"])
            cond = ev(node["cond"])
            keep = np.isfinite(cond) & (cond != 0)
            return np.where(keep, val, np.nan)
        raise FormulaError(f"Cannot evaluate node {t!r}.")

    return ev(ast)


def predicate_problems(ast: Dict[str, Any], *, activities=(),
                       attributes: Optional[Dict[str, Tuple[str, Any]]] = None,
                       starts=None, ends=None) -> List[str]:
    """Why a predicate cannot select what it says, on a given log.

    :func:`unknown_names` is a soft warning for a dashboard widget, where an
    unknown name only blanks one number. A **log filter** built from the
    same predicate keeps no case at all when it names something the log
    lacks, so this is the strict check the filter uses before applying it:

    * an activity or a case attribute the log does not have;
    * a categorical attribute compared with a number
      (``attr("Channel") > 5``), which matches nothing;
    * ``attr("X") == "v"`` / ``!=`` with a value ``X`` never takes, or a
      non-numeric value against a numeric attribute.

    ``attributes`` maps each case attribute (its name with or without the
    ``case:`` prefix) to ``(type, values)``: ``type`` is ``"integer"`` for a
    numeric attribute, anything else for a categorical one, and ``values``
    the categorical values (ignored for a numeric one). ``starts`` /
    ``ends``, when given, are the activities cases start / end with: a
    ``starts_with`` / ``ends_with`` naming none of them selects nothing.
    Returns one sentence per problem; empty when the predicate is sound.
    """
    attrs: Dict[str, Tuple[str, Any]] = {}
    for name, info in (attributes or {}).items():
        attrs[str(name)] = info
        if str(name).startswith("case:"):
            attrs.setdefault(str(name)[len("case:"):], info)
    names = sorted(n for n in attrs if not n.startswith("case:"))
    shown = ", ".join(f'"{n}"' for n in names[:12]) + (" …" if len(names) > 12 else "")
    out: List[str] = []
    acts = set(activities)
    for a in referenced_activities(ast):
        if a not in acts:
            out.append(f'No activity "{a}" in this log.')
    for a in referenced_attributes(ast):
        if a not in attrs:
            out.append(f'No case attribute "{a}" in this log'
                       + (f" (it has {shown})." if names else
                          " (it has no case attributes)."))

    for fn, known, verb in (("starts_with", starts, "start"),
                            ("ends_with", ends, "end")):
        if known is None:
            continue
        known = list(known)
        for node in _calls(ast, fn):
            named = [a["v"] for a in node["args"] if a.get("t") == "str"]
            if named and all(a in acts for a in named)                     and not set(named) & set(known):
                some = ", ".join(f'"{x}"' for x in known[:8])
                out.append(
                    f'No case {verb}s with {", ".join(chr(34) + a + chr(34) for a in named)}. '
                    f'Cases {verb} with {some}'
                    + (" …" if len(known) > 8 else "") + ".")

    def attr_of(node):
        if (node.get("t") == "call" and node.get("fn") == "attr"
                and node["args"] and node["args"][0].get("t") == "str"):
            return node["args"][0]["v"]
        return None

    def walk(node):
        if node.get("t") == "cmp":
            for side, other in ((node["l"], node["r"]),
                                (node["r"], node["l"])):
                name = attr_of(side)
                if name is None or name not in attrs:
                    continue
                kind, values = attrs[name]
                numeric = kind == "integer"
                if other.get("t") == "str":
                    v = other["v"]
                    if numeric:
                        try:
                            float(v)
                        except ValueError:
                            out.append(f'"{name}" is numeric: compare it '
                                       f'with a number, not "{v}".')
                    elif node["op"] in ("==", "!=") and values is not None                             and v not in {str(x) for x in values}:
                        some = ", ".join(f'"{x}"' for x in list(values)[:8])
                        out.append(f'No case has "{name}" = "{v}". Its '
                                   f'values are {some}'
                                   + (" …" if len(values) > 8 else "") + ".")
                elif not numeric and node["op"] not in ("==", "!="):
                    out.append(f'"{name}" is categorical: use '
                               f'attr("{name}") == "value" (or !=), not '
                               f'"{node["op"]}".')
                elif not numeric and other.get("t") == "num":
                    out.append(f'"{name}" is categorical: compare it with a '
                               'quoted value, attr("' + name + '") == "value".')
        for key in ("l", "r", "e"):
            if isinstance(node.get(key), dict):
                walk(node[key])
        for a in node.get("args", []):
            if isinstance(a, dict):
                walk(a)

    walk(ast)
    return out


# ---------------------------------------------------------------------------
# One-call compile, for the editor and the widget
# ---------------------------------------------------------------------------

def compile_formula(text: str, *, activities=(), attributes=()) -> Dict[str, Any]:
    """Parse and analyse a formula, catching the error for display.

    Returns ``{"ok", "ast", "resultType", "error", "unknown"}``. ``ok`` is
    False with ``error`` set on a parse failure; ``unknown`` lists names
    not in the log (a warning, not a failure).
    """
    try:
        ast = parse(text)
    except FormulaError as exc:
        return {"ok": False, "ast": None, "resultType": None,
                "error": str(exc), "unknown": []}
    return {
        "ok": True,
        "ast": ast,
        "resultType": result_type(ast),
        "error": None,
        "unknown": unknown_names(ast, activities, attributes),
    }
