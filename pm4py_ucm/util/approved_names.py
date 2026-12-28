"""The names of activities and columns that may be shown (#382).

An activity label can name someone (*Review by Dr. X*), and so can the name of
a column. Whoever holds the log says in a **names file** which ones may be
shown, and under which name; :func:`approved_log` applies it as the log is
read, before anything is computed. The file links the old names to the new
ones: it stays with the log, and nothing here writes it anywhere else.

The file is a table (CSV, as Excel writes it) with these columns:

* ``name``: the name in the log, exactly;
* ``new_name``: the name to show. The same name again approves it as it is.
  Empty: not approved;
* ``what``: ``activity`` (the default) or ``column``;
* ``merge``: ``yes`` on each of the activities that become one. Without it,
  two names that are the same, or look the same, are an error.

Any other column is ignored, such as those of :func:`names_to_review`.
Errors give a row of the file and never quote it.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

__all__ = ["NamesError", "NamesFile", "ShownNames", "approved_log",
           "names_to_review", "read_names", "shown_columns", "template"]

#: Longest new name: longer ones are cut in answers and pictures, where two
#: could then look the same.
MAX_NAME = 120
#: An activity of fewer cases than this is rare: a reason to look at its name.
RARE = 5

#: Columns whose names are those of a standard, or of this package.
STANDARD = frozenset({
    "case:concept:name", "concept:name", "time:timestamp", "start_timestamp",
    "org:resource", "org:role", "org:group", "lifecycle:transition",
    "lifecycle:model", "lifecycle:state", "concept:instance", "cost:total",
    "cost:currency", "cost:model",
    # What PM4Py adds when it reads a log.
    "@@index", "@@case_index", "@@event_index"})
_NUMBERED = {"activity": re.compile(r"Activity [1-9]\d*"),
             "column": re.compile(r"(?:Column|Cost column) [1-9]\d*")}
#: Usual names of the columns that make a log, which name nobody.
_USUAL = frozenset({
    "case_id", "case", "caseid", "activity", "activityname", "event", "task",
    "timestamp", "time", "datetime", "date", "complete timestamp",
    "complete_timestamp", "end_timestamp", "end timestamp", "end_time", "end",
    "role", "resource", "user", "performer", "start timestamp", "start_time",
    "start time", "starttime", "start"})
_YES = {"yes", "y", "true", "1", "x", "oui", "o"}


class NamesError(ValueError):
    """A names file that cannot be used. The text quotes none of its names."""


@dataclass(frozen=True)
class NamesFile:
    """The names approved: old to new."""

    activities: Mapping[str, str] = field(default_factory=dict)
    columns: Mapping[str, str] = field(default_factory=dict)
    #: The new names that several activities were given on purpose.
    merged: FrozenSet[str] = frozenset()
    #: Rows without a new name: not approved.
    undecided: int = 0


@dataclass(frozen=True)
class ShownNames:
    """What :func:`approved_log` did. The two tables hold the names of the
    log: they are not to be shown nor written."""

    activities: Mapping[str, str]
    columns: Mapping[str, str]
    #: How many were not in the file, and have a number instead.
    activities_replaced: int = 0
    columns_replaced: int = 0
    #: How many rows of the file name nothing in this log.
    not_in_log: int = 0
    #: How many activities became one with another, as the file asks.
    merged: int = 0


def _alike(name: str) -> str:
    """What a reader sees of a name: capitals, accents written in two ways,
    wide letters and spaces make no difference."""
    text = unicodedata.normalize("NFKC", name).casefold()
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _decoded(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            encoding = "utf-16"
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise NamesError("The names file is not a text file. Save it as CSV "
                     "UTF-8.")


def read_names(data: bytes) -> NamesFile:
    """The names file in ``data``; :class:`NamesError` if it is not one, if a
    name is there twice, or if two would become one without ``merge``."""
    text = _decoded(data)
    first = text.lstrip("\r\n").splitlines()[:1] or [""]
    sep = max(",;\t", key=first[0].count)
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=sep,
                               strict=True))
    except csv.Error:
        raise NamesError("The names file cannot be read as a table: a "
                         "quotation mark may be missing.") from None
    numbered = [(n, r) for n, r in enumerate(rows, 1) if any(
        c.strip() for c in r)]
    if not numbered:
        raise NamesError("The names file is empty.")
    head = [c.strip().lower() for c in numbered[0][1]]
    for wanted in ("name", "new_name"):
        if head.count(wanted) != 1:
            raise NamesError(f"The names file needs one column called "
                             f"{wanted}, in its first row.")
    at = {c: head.index(c) for c in ("name", "new_name", "what", "merge")
          if c in head}

    old: Dict[str, Dict[str, int]] = {"activity": {}, "column": {}}
    new: Dict[str, Dict[str, List[Tuple[int, str, bool]]]] = {
        "activity": {}, "column": {}}
    given: Dict[str, Dict[str, str]] = {"activity": {}, "column": {}}
    undecided = 0
    for n, row in numbered[1:]:
        def cell(key: str) -> str:
            return row[at[key]] if key in at and at[key] < len(row) else ""
        name, to = cell("name"), cell("new_name")
        what = cell("what").strip().lower() or "activity"
        if what not in old:
            raise NamesError(f"Names file, row {n}: what must be activity or "
                             f"column.")
        if not name.strip():
            raise NamesError(f"Names file, row {n}: there is no name.")
        if what == "column":
            name = name.strip().removeprefix("case:")
            to = to.strip().removeprefix("case:")
        if name in old[what]:
            raise NamesError(f"Names file, row {n}: this name is already in "
                             f"row {old[what][name]}.")
        old[what][name] = n
        if not to.strip():
            undecided += 1
            continue
        # As it is, spaces included, or tidied.
        to = to if to == name and what == "activity" else to.strip()
        if len(to) > MAX_NAME:
            raise NamesError(f"Names file, row {n}: the new name has more "
                             f"than {MAX_NAME} characters.")
        if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp")
               for c in to):
            raise NamesError(f"Names file, row {n}: the new name holds a "
                             f"line break or an invisible character.")
        if what == "column" and ("," in to or to in STANDARD
                                 or f"case:{to}" in STANDARD
                                 or to.startswith("@@")):
            raise NamesError(f"Names file, row {n}: a column cannot have this "
                             f"new name.")
        merge = cell("merge").strip().lower() in _YES
        for m, other, also in new[what].get(_alike(to), ()):
            if what == "column":
                raise NamesError(f"Names file, rows {m} and {n}: two columns "
                                 f"cannot have the same new name.")
            if other != to:
                raise NamesError(f"Names file, rows {m} and {n}: the two new "
                                 f"names look the same and are not written "
                                 f"the same.")
            if not (merge and also):
                raise NamesError(
                    f"Names file, rows {m} and {n}: two activities have the "
                    f"same new name. To make them one, which changes the "
                    f"model, write yes under merge in both rows.")
        new[what].setdefault(_alike(to), []).append((n, to, merge))
        given[what][name] = to
    # A new name that is also an old one would mean two things: a project saved
    # under the new names could not be told from one saved under the old.
    for what, names in given.items():
        for name, to in names.items():
            if to != name and to in old[what] and names.get(to) != to:
                raise NamesError(
                    f"Names file, rows {old[what][name]} and "
                    f"{old[what][to]}: the new name of the first is the old "
                    f"name of the second, which does not keep it. Choose "
                    f"another new name.")
    return NamesFile(
        given["activity"], given["column"],
        frozenset(r[0][1] for r in new["activity"].values() if len(r) > 1),
        undecided)


def _table(here: Sequence[str], approved: Mapping[str, str], kind: str,
           strict: bool) -> Tuple[Dict[str, str], int]:
    """``(old to new, how many were numbered)`` for the names ``here``. One
    that has no row never joins those that were given its name: only names with
    a ``yes`` of their own are merged."""
    out = {name: approved[name] for name in here if name in approved}
    given = {_alike(v) for v in out.values()}
    taken = set(given)
    left = []
    for name in here:
        if name in out:
            continue
        # A new name is approved wherever it stands, and so is a number: a
        # log that was saved under its new names opens as it is.
        known = (name in approved.values()
                 or kind == "column" and name.lower() in _USUAL
                 or _NUMBERED[kind].fullmatch(name) is not None)
        if (known or not strict) and (
                _alike(name) not in (taken if strict else given)):
            out[name] = name
            taken.add(_alike(name))
        elif not strict:
            raise NamesError(
                "The names file gives one name of this log the new name that "
                "another one already has. Give that other one a row too.")
        else:
            left.append(name)
    # A number that the file speaks of is not free: a log saved under it would
    # be renamed once more when it is opened again.
    taken.update(map(_alike, (*approved, *approved.values())))
    n = 0
    for name in left:
        stem = ("Activity" if kind == "activity" else
                "Cost column" if "cost" in name.lower() else "Column")
        n += 1
        while _alike(f"{stem} {n}") in taken:
            n += 1
        out[name] = f"{stem} {n}"
        taken.add(_alike(out[name]))
    return out, len(left)


def shown_columns(columns: Sequence[str], names: Optional[NamesFile] = None,
                  *, strict: bool = True) -> Tuple[Dict[str, str], int]:
    """``(old to new, how many were numbered)`` for the columns of a file or
    a log, without ``case:``. A standard column is not in it, nor numbered."""
    bases = list(dict.fromkeys(
        str(c).removeprefix("case:") for c in columns if c not in STANDARD))
    return _table(bases, (names or NamesFile()).columns, "column", strict)


def approved_log(log: Any, names: Optional[NamesFile] = None, *,
                 strict: bool = True, among: Optional[Sequence[str]] = None
                 ) -> Tuple[Any, ShownNames]:
    """``log`` under its approved names, and what was done.

    ``strict``: an activity or a column that ``names`` does not approve gets a
    number instead, *Activity 1* for the most frequent one and *Column 1* for
    the first one, so that the same log always gives the same. Otherwise it
    keeps its name. The names of the standard columns stay. ``among``: all the
    columns of the table that the log was read from, so that their numbers are
    those given before it was read."""
    names = names or NamesFile()
    labels = log["concept:name"]
    text = labels.where(labels.isna(), labels.astype(str))
    # By frequency; as many times, the first one in the log goes first.
    order = {a: i for i, a in enumerate(text.dropna().unique())}
    count = text.value_counts()
    here = sorted(order, key=lambda a: (-int(count[a]), order[a]))
    acts, n_acts = _table(here, names.activities, "activity", strict)
    plain = [c for c in log.columns if c not in STANDARD]
    bases = list(dict.fromkeys(str(c).removeprefix("case:") for c in plain))
    every, _n = shown_columns([*(among or ()), *bases], names, strict=strict)
    cols = {b: every[b] for b in bases}
    n_cols = sum(b != cols[b] and b not in names.columns for b in bases)
    renamed = {}
    for c in plain:
        base = str(c).removeprefix("case:")
        renamed[c] = str(c)[:len(str(c)) - len(base)] + cols[base]
    out = log.rename(columns=renamed)
    if any(a != b for a, b in acts.items()):
        out = out.assign(**{"concept:name": text.map(acts)})
    absent = (set(names.activities) - set(here)) | (
        set(names.columns) - set(every))
    return out, ShownNames(
        acts, cols, n_acts, n_cols, len(absent),
        len(acts) - len(set(acts.values())))


# -- what to look at --------------------------------------------------------

def _words(text: Any) -> List[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", str(text))
                    if not unicodedata.combining(c))
    return re.findall(r"[^\W\d_]{3,}", plain.casefold())


def names_to_review(log: Any, performers: Sequence[str] = (),
                    rare: int = RARE) -> List[Dict[str, Any]]:
    """The names of a log, those to look at first: one row each, with the
    columns of a names file, ``cases`` (that perform the activity) and
    ``look_at`` (why).

    A name that shares a word with one of ``performers`` (columns, beside the
    standard ones) comes first, then the activities of fewer than ``rare``
    cases. Both are reasons to look, not proofs, and a name without either can
    still name someone."""
    people: set = set()
    for c in dict.fromkeys(("org:resource", "org:group", *performers)):
        if c in log.columns and c not in ("concept:name",
                                          "case:concept:name"):
            for v in log[c].dropna().astype(str).unique():
                people.update(_words(v))
    rows: List[Dict[str, Any]] = []
    known = log[log["concept:name"].notna()]
    cases = known.groupby(known["concept:name"].astype(str), sort=False)[
        "case:concept:name"].nunique()

    def add(what: str, name: str, n: Any) -> None:
        why = []
        if people & set(_words(name)):
            why.append("shares a word with the name of a performer")
        if what == "activity" and n < rare:
            why.append(f"rare: fewer than {rare} cases")
        rows.append({"what": what, "name": name, "new_name": "", "merge": "",
                     "cases": n, "look_at": "; ".join(why)})
    for name, n in cases.items():
        add("activity", str(name), int(n))
    for base in dict.fromkeys(
            str(c).removeprefix("case:") for c in log.columns
            if c not in STANDARD):
        add("column", base, "")
    rows.sort(key=lambda r: (
        "performer" not in r["look_at"], not r["look_at"],
        r["what"] == "column", r["cases"] if r["what"] == "activity" else 0,
        r["name"]))
    return rows


def template(rows: Sequence[Mapping[str, Any]]) -> bytes:
    """A names file to fill in, from :func:`names_to_review`. No name is
    approved in it: ``new_name`` is empty."""
    out = io.StringIO(newline="")
    table = csv.DictWriter(out, ("what", "name", "new_name", "merge", "cases",
                                 "look_at"))
    table.writeheader()
    table.writerows(rows)
    return out.getvalue().encode("utf-8-sig")
