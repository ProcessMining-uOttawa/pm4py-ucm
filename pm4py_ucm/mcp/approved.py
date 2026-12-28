"""Settings and texts under the approved names, on a protected server (#382).

The log is given its approved names when it is opened
(:mod:`pm4py_ucm.util.approved_names`). What does not come from the log can
still hold a name: the settings of a project that someone saved, or a text
typed since. The rule here is a list of what may stay, and not of what must
go, so that a setting added later is covered too.
"""
from __future__ import annotations

import re
import unicodedata
from typing import (
    Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Tuple)

from ..project.registry import REGISTRY, as_dict
from ..util.approved_names import STANDARD, ShownNames

#: Numbers, dates, times and ranges.
_FIGURES = re.compile(r"[0-9TZ:/.,+\-– ]*")
#: Handles of this server.
_HANDLE = re.compile(r"[a-z]{1,4}-[0-9a-f]{4,16}")
#: What a cost model and a calendar hold.
_TABLE_KEYS = frozenset({
    "rows", "source", "hours", "currency", "working_hours", "priced_in_log",
    "role_column", "resource_column", "week", "holidays", "timezone",
    "shifts", "assign", "process_holidays",
    "days", "start", "end"})        # the first form of working hours
#: Of them, those with names or free texts: each has a rule of its own.
_WITH_NAMES = frozenset({
    "rows", "working_hours", "week", "holidays", "shifts", "assign"})
#: Codes and signs of currencies: any other three letters can be initials.
_MONEY = frozenset(
    "AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB "
    "BRL BSD BTN BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK "
    "DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL "
    "HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD "
    "KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR "
    "MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG "
    "QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC "
    "SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VED VES "
    "VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWG "
    "US$ CA$ C$ A$ AU$ NZ$ HK$ R$ S$ $US $CA kr zł Kč Ft".split())
#: Fixed words that a project stores: they come from this package.
_WORDS = frozenset({
    "", "all", "any", "auto", "off", "none", "first", "last", "merge", "events",
    "true", "false", "True", "False", "yes", "no", "Yes", "No", "Unknown", "Other",
    "local", "global", "standard", "cvd", "grey", "count", "wait", "coverage",
    "single", "all scenarios", "compare", "Model", "Scenarios", "Family", "Compare",
    "Organisation", "Dashboards",
    "MinedScenarios", "required", "permitted", "forbidden",
    "someone not named here"})


def _package_words() -> FrozenSet[str]:
    from ..algo.cost_model import SOURCES
    from ..algo.performance import EDGE_METRICS, NODE_METRICS
    from ..project.costing import HOURS
    from ..util.privacy import ATTRIBUTE_ACTIONS
    from ..util.timing import TIME_MODES
    from .settings import _known_words
    words = {*_WORDS, *ATTRIBUTE_ACTIONS, *NODE_METRICS, *EDGE_METRICS,
             *TIME_MODES, *SOURCES, *HOURS, *_known_words()}
    for s in REGISTRY:
        words.update(a for a in getattr(s.type, "__args__", ())
                     if isinstance(a, str))
        if isinstance(s.default, str):
            words.add(s.default)
    return frozenset(words)


class Vocabulary:
    """The words that may be shown for one log."""

    def __init__(self, shown: ShownNames) -> None:
        self.activities = frozenset(shown.activities.values())
        columns = frozenset(shown.columns.values()) | {
            c.removeprefix("case:") for c in STANDARD}
        self.columns = columns | {f"case:{c}" for c in columns} | STANDARD
        # Old to new, for a project whose settings were typed on the log as
        # it was. An old name that is also the new name of another one can mean
        # either: it has no translation, and the setting is left out.
        self._activity: Dict[str, Optional[str]] = {
            a: b if a == b or a not in self.activities else None
            for a, b in shown.activities.items()}
        self._column: Dict[str, Optional[str]] = {}
        for a, b in shown.columns.items():
            new = b if a == b or a not in self.columns else None
            self._column.update({
                a: new, f"case:{a}": new and f"case:{new}"})
        self._words = _package_words()
        stems = "|".join(re.escape(s) for s in sorted(
            {"Case", "Resource", "Role", "Shift", "Rule", "Proposal",
             *(c.removeprefix("case:") for c in self.columns)},
            key=len, reverse=True))
        self._pseudonym = re.compile(rf"(?:{stems}) [1-9]\d*")

    def has(self, text: str) -> bool:
        return (text in self.activities or text in self.columns
                or text in self._words or _HANDLE.fullmatch(text) is not None
                or _FIGURES.fullmatch(text) is not None
                or self._pseudonym.fullmatch(text) is not None)

    def activity(self, name: Any, translate: bool) -> Optional[str]:
        """The approved name of an activity, or None."""
        got: Optional[str] = str(name)
        if translate:
            got = self._activity.get(str(name), got)
        return got if got in self.activities else None

    def column(self, name: Any, translate: bool) -> Optional[str]:
        got: Optional[str] = str(name)
        if translate:
            got = self._column.get(str(name), got)
        return got if got in self.columns else None

    def quoted(self, message: str) -> str:
        """An error without the texts it quotes, unless they are approved."""
        def one(m: "re.Match[str]") -> str:
            text = m.group(2).replace("\\\\", "\\").replace("\\'", "'")
            return m.group(0) if self.has(text) else "(a name)"
        return re.sub(r"(?<!\w)(['\"`])(.+?)\1(?!\w)", one, message,
                      flags=re.S)


class _Refused(Exception):
    """A value that names what is not approved."""


def _formula(text: str, words: Vocabulary, translate: bool) -> str:
    """A condition on the cases with its names approved. What a function reads
    is an activity or a column, and nothing else will do; a text that is
    compared is a value of an attribute, and never becomes a new name."""
    from ..algo.dashboards.formula import (
        _KEYWORDS, FUNCTIONS, FormulaError, _tokenize)
    try:
        tokens = _tokenize(text)
    except FormulaError:
        raise _Refused from None
    out, at, before = [], 0, [""]
    for t in tokens:
        if t.kind == "ident" and t.value not in {*FUNCTIONS, *_KEYWORDS}:
            raise _Refused
        if t.kind == "str":
            new: Optional[str]
            if before[-1] in ("attr", "has_value"):
                new = words.column(t.value, translate)
            elif before[-1] in FUNCTIONS:
                new = words.activity(t.value, translate)
            else:
                new = t.value if words.has(t.value) else None
            if new is None or '"' in new:
                raise _Refused
            out += [text[at:t.pos], f'"{new}"']
            at = t.pos + len(t.value) + 2
        if t.kind == "ident":
            before.append(t.value)
        elif t.kind == "op":
            before.append("")
    return "".join(out) + text[at:]


def approved_settings(config: Mapping[str, Any], shown: ShownNames, *,
                      translate: bool) -> Tuple[Dict[str, Any], List[str]]:
    """``config`` with approved names only, and the settings (their ids) that
    lost something.

    ``translate``: names of the log as it was become the new ones; for a
    project file. Never for what an assistant types: the change would tell it
    which name stands for which. The people of rates, shifts and permissions
    are not looked at: :func:`pm4py_ucm.project.privacy.without_people` is
    their rule, and costs need them."""
    words = Vocabulary(shown)
    lost: List[str] = []

    def activity(name: Any) -> str:
        got = words.activity(name, translate)
        if got is None:
            raise _Refused
        return got

    def column(name: Any) -> str:
        got = words.column(name, translate)
        if got is None:
            raise _Refused
        return got

    def activities(value: Any) -> Any:
        return None if value is None else [activity(a) for a in value]

    def plain(value: Any) -> Any:
        """A value of a kind that names nothing, with all its keys."""
        if isinstance(value, str):
            if not words.has(value):
                raise _Refused
        elif isinstance(value, Mapping):
            for k, v in value.items():
                plain(k)
                plain(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                plain(v)
        return value

    def rows(value: Any, one: Callable[[Any], Any], what: str) -> List[Any]:
        out = []
        for row in value or ():
            try:
                out.append(one(row))
            except _Refused:
                lost.append(what)
        return out

    def filters(value: Any) -> List[Any]:
        def pair(p: Any) -> List[str]:
            old, new = p
            # Renamed to what another activity was called: to its new name.
            if translate and str(new) in words._activity:
                new = activity(new)
            if not words.has(str(new)):
                raise _Refused
            return [activity(old), str(new)]

        def privacy(v: Any) -> List[Any]:
            step = as_dict(v)
            chosen = rows(list(as_dict(step.pop("attributes", None)).items()),
                          lambda p: [column(p[0]), plain(p[1])],
                          "filter_spec.pseudonymise")
            plain(step)
            return [[k, step[k]] for k in sorted(step)] + [
                ["attributes", chosen]]

        def repeats(v: Any) -> List[Any]:
            v = list(v)
            return [activities(v[0]), *plain(v[1:3]),
                    *([[column(c) for c in v[3]]] if len(v) > 3 else [])]
        rules: Dict[str, Callable[[Any], Any]] = {
            "rename_map": lambda v: rows(
                as_dict(v).items(), pair, "filter_spec.rename_map"),
            "pseudonymise": privacy, "collapse_repeats": repeats,
            "attr_expr": lambda v: _formula(str(v), words, translate),
            "activity_cap": activities,
            "variant_cap": lambda v: [*plain(list(v)[:2]), filters(v[2])]}
        # Names approved after a rename are those of the rename.
        renamed = frozenset(str(b) for a, b in as_dict(
            as_dict(value).get("rename_map")).items() if words.has(str(b)))
        words.activities |= renamed
        out = []
        for key, v in as_dict(value).items():
            rule = rules.get(key, activities if key.endswith("_activities")
                             else plain)
            try:
                plain(key)
                made = rule(v)
            except (_Refused, TypeError, ValueError, IndexError):
                lost.append(f"filter_spec.{key}" if key in words._words
                            else "filter_spec")
                continue
            if made not in (None, [], ""):
                out.append([key, made])
        return out

    def tables(value: Mapping[str, Any], what: str) -> Dict[str, Any]:
        """The columns and activities of rates, shifts and permissions, and
        their other texts: a unit of money, or a word of this package."""
        out = dict(value)
        for key, v in value.items():
            if key in ("role_column", "resource_column", "timezone"):
                continue            # below
            try:
                if key not in _TABLE_KEYS:
                    raise _Refused
                if key == "currency":
                    out[key] = currency(v)
                elif key not in _WITH_NAMES:
                    plain(v)
            except _Refused:
                lost.append(f"{what}.{key}" if key in _TABLE_KEYS else what)
                del out[key]
        for key in ("role_column", "resource_column"):
            if out.get(key):
                try:
                    out[key] = column(out[key])
                except _Refused:
                    lost.append(what)
                    # Rows that name people in it find nobody.
                    out[key] = f"org:{key.split('_')[0]}"
        if what == "cost_model" and out.get("rows"):
            out["rows"] = rows(out["rows"], lambda r: (
                [r[0], activity(r[1]), *list(r)[2:]] if r[0] == "activity"
                else r), what)
        if out.get("working_hours"):
            out["working_hours"] = tables(out["working_hours"], what)
        if out.get("timezone"):
            from zoneinfo import available_timezones
            if str(out["timezone"]) not in available_timezones():
                lost.append(what)
                out["timezone"] = "UTC"
        return out

    def permissions(value: Any) -> Any:
        def row(r: Any) -> List[Any]:
            if r[1] not in ("role", "resource"):
                raise _Refused
            return [activity(r[0]), *list(r)[1:]]
        out = dict(value)
        out["rows"] = rows(out.get("rows"), row, "permissions")
        if out.get("checked"):
            out["checked"] = rows(out["checked"], activity, "permissions")
        return out

    def rules_(value: Any) -> Any:
        kept = rows(value.get("rules"), lambda r: {
            **r, "activities": activities(r["activities"]),
            "without_before": activities(r.get("without_before") or [])},
            "route_rules")
        for n, r in enumerate(kept, 1):
            if not words.has(str(r.get("name", ""))):
                r["name"] = f"Rule {n}"
        return {"rules": kept} if kept else None

    def names(value: Any) -> str:
        from ..util.names import attribute_names
        return ", ".join(column(c) for c in attribute_names(value))

    def currency(value: Any) -> str:
        if value is None:
            return ""
        if not isinstance(value, str) or value not in _MONEY and not (
                len(value) < 2 and all(unicodedata.category(c) == "Sc"
                                       for c in value)):
            raise _Refused
        return value

    def refused() -> Any:
        raise _Refused

    handled: Dict[str, Callable[[Any], Any]] = {
        "filter_spec": filters,
        "resource_attribute": names, "split_attribute": column,
        "cost_columns": lambda v: [column(c) for c in v],
        "family_attrs": lambda v: [column(c) for c in v],
        # The numbers of a protected log are put in ranges: none is measured.
        "measurements": lambda v: refused(),
        "currency": currency,
        "cost_model": lambda v: tables(v, "cost_model"),
        "business_calendar": lambda v: tables(v, "business_calendar"),
        "permissions": permissions,
        "target": lambda v: {**v, "final_activities": activities(
            v.get("final_activities"))},
        "dependencies": lambda v: {**v, "rows": [
            [activity(a), activities(needed), hours]
            for a, needed, hours in v.get("rows") or ()]},
        "route_rules": rules_,
        # Where the columns of the table are: not a setting of the analysis.
        "csv_columns": lambda v: None}
    out: Dict[str, Any] = {}
    known = {s.id: s for s in REGISTRY}
    # The filters first: what they rename is named so in the other settings.
    for key in sorted(config, key=lambda k: k != "filter_spec"):
        value = config[key]
        if key not in known:
            lost.append("a setting of a newer version")
            continue
        if value is None or value in ("", [], {}):
            out[key] = value
            continue
        try:
            out[key] = handled.get(key, plain)(value)
        except (_Refused, TypeError, ValueError, KeyError, AttributeError,
                IndexError):
            lost.append(key)
            out[key] = known[key].default
    return {k: out[k] for k in config if k in out}, list(dict.fromkeys(lost))
