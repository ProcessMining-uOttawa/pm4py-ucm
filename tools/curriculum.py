#!/usr/bin/env python
"""Read and check ``curriculum/topics.toml`` (#307).

The catalogue links the in-app missions and the notebook exercises that
teach one topic. This tool reads it and says what is wrong with it, one
line per problem, each line saying what to fix::

    python tools/curriculum.py            # list the topics
    python tools/curriculum.py --check    # exit 1 on any problem

:func:`problems` is what the test suite calls. Nothing here is used by the
app or by the library.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = ROOT / "curriculum" / "topics.toml"

#: How a notebook exercise relates to a topic's missions. Only
#: ``equivalent`` promises the same task, inputs, settings and result.
RELATIONSHIPS = ("equivalent", "complementary", "extension",
                 "environment-specific")
TOPIC_KEYS = {"id", "title", "objectives", "prerequisites", "missions",
              "notebook"}
LINK_KEYS = {"path", "cell", "relationship", "note"}
_ID = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")


def load(path: Path = CATALOGUE) -> Dict[str, Any]:
    """The catalogue as a dict. ``tomllib`` from Python 3.11, the ``tomli``
    package before it (a test dependency there)."""
    try:
        import tomllib
    except ImportError:                     # Python 3.10
        import tomli as tomllib
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def mission_ids() -> List[str]:
    """The ids of the in-app missions and case files."""
    web = str(ROOT / "web")
    if web not in sys.path:
        sys.path.insert(0, web)
    from ucm_app import tutorial
    return [m.id for m in tutorial.ALL]


def _cells(notebook: Path) -> List[Dict[str, Any]]:
    """The cells of a notebook; ``ValueError`` when it has none to read."""
    nb = json.loads(notebook.read_text(encoding="utf-8"))
    cells = nb.get("cells") if isinstance(nb, dict) else None
    if not isinstance(cells, list) or not all(
            isinstance(c, dict) for c in cells):
        raise ValueError("it has no list of cells")
    return cells


def _is_question(cell: Dict[str, Any]) -> bool:
    """An exercise's question: a Markdown cell whose id is ``ex-…-q``, the
    naming the notebooks' exercises follow (#267)."""
    cid = cell.get("id")
    return (isinstance(cid, str) and cid.startswith("ex-")
            and cid.endswith("-q") and cell.get("cell_type") == "markdown")


def _strings(table: Dict[str, Any], key: str, where: str, out: List[str]
             ) -> List[str]:
    """``table[key]`` as a list of strings; a problem and nothing when it
    is anything else (a lone string, a number, a nested list)."""
    value = table.get(key, [])
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    out.append(f"{where}: {key} is a list of ids in quotes, for example "
               f"{key} = [\"an-id\"] (found {value!r}).")
    return []


def _cycle(graph: Dict[str, List[str]]) -> Optional[List[str]]:
    """A cycle among the prerequisites, as the list of ids along it."""
    done, path = set(), []

    def visit(node):
        if node in path:
            return path[path.index(node):] + [node]
        if node in done or node not in graph:
            return None
        path.append(node)
        for nxt in graph[node]:
            found = visit(nxt)
            if found:
                return found
        path.pop()
        done.add(node)
        return None

    for node in graph:
        found = visit(node)
        if found:
            return found
    return None


def problems(data: Dict[str, Any], root: Path = ROOT,
             missions: Optional[Iterable[str]] = None) -> List[str]:
    """What is wrong with the catalogue ``data``: one sentence per problem,
    naming the topic and what to change; empty when it is sound. It never
    raises on what a TOML file can hold: a wrong shape is a problem too.
    ``root`` is where notebook paths start; ``missions`` the mission ids
    that exist (read from the app's catalogue when not given)."""
    known = set(mission_ids() if missions is None else missions)
    out: List[str] = []
    topics = data.get("topic") if isinstance(data, dict) else None
    if not isinstance(topics, list) or not topics:
        return ["The catalogue has no topic: add a [[topic]] entry (two "
                "pairs of brackets)."]
    extra = sorted(set(data) - {"topic"})
    if extra:
        out.append(f"Unknown top-level key {extra[0]!r}: topics are "
                   "[[topic]] entries.")
    seen: Dict[str, int] = {}
    graph: Dict[str, List[str]] = {}
    for n, topic in enumerate(topics, 1):
        if not isinstance(topic, dict):
            out.append(f"Topic number {n}: write it as a [[topic]] entry "
                       f"with its keys below (found {topic!r}).")
            continue
        tid = topic.get("id")
        where = (f"Topic {tid!r}" if isinstance(tid, str) and tid
                 else f"Topic number {n}")
        if not isinstance(tid, str) or not _ID.fullmatch(tid):
            out.append(f"{where}: give it an id in lower case, words "
                       "joined by hyphens (for example \"hand-over\").")
            tid = None
        elif tid in seen:
            out.append(f"{where}: the id is already used by topic number "
                       f"{seen[tid]}; ids are unique and never reused.")
        else:
            seen[tid] = n
        for key in sorted(set(topic) - TOPIC_KEYS):
            out.append(f"{where}: unknown key {key!r} (known: "
                       f"{', '.join(sorted(TOPIC_KEYS))}).")
        title = topic.get("title")
        if not isinstance(title, str) or not title.strip():
            out.append(f"{where}: give it a title, a few words in quotes.")
        objectives = topic.get("objectives")
        if (not isinstance(objectives, list) or not objectives
                or not all(isinstance(o, str) and o.strip()
                           for o in objectives)):
            out.append(f"{where}: give it at least one objective, a "
                       "sentence saying what a learner can do afterwards.")
        wanted = _strings(topic, "prerequisites", where, out)
        if tid:
            graph[tid] = wanted
        named = _strings(topic, "missions", where, out)
        for mission in named:
            if mission not in known:
                out.append(
                    f"{where}: there is no mission {mission!r} in the "
                    "tutorial's catalogue (web/ucm_app/"
                    "tutorial_catalogue.py). Correct the id, or remove it "
                    "if the mission is gone.")
        links = topic.get("notebook", [])
        if not isinstance(links, list) or not all(
                isinstance(link, dict) for link in links):
            out.append(f"{where}: write each notebook link as a "
                       "[[topic.notebook]] entry, with two pairs of "
                       "brackets (one pair makes a single table, not a "
                       "list of links).")
            links = []
        if not (named or links):
            out.append(f"{where}: it names no mission and no notebook "
                       "exercise; a topic teaches somewhere.")
        linked = set()
        for link in links:
            out.extend(_link_problems(where, link, root))
            path, cell = link.get("path"), link.get("cell")
            if link.get("relationship") == "equivalent" and not named:
                out.append(f"{where}: an equivalent exercise is equivalent "
                           "to a mission, and the topic names none. Name "
                           "the mission, or choose another relationship.")
            if isinstance(path, str) and isinstance(cell, str):
                target = (Path(path).as_posix(), cell)
                if target in linked:
                    out.append(f"{where}: {path} {cell!r} is linked twice. "
                               "An exercise has one relationship in a "
                               "topic: keep one link.")
                linked.add(target)
    for tid, wanted in graph.items():
        for p in wanted:
            if p not in graph:
                out.append(f"Topic {tid!r}: its prerequisite {p!r} is not "
                           "the id of a topic.")
    cycle = _cycle(graph)
    if cycle:
        out.append("The prerequisites go in a circle: "
                   + " needs ".join(repr(t) for t in cycle)
                   + ". Remove one of these links.")
    return out


def _link_problems(where: str, link: Dict[str, Any], root: Path
                   ) -> List[str]:
    out: List[str] = []
    for key in sorted(set(link) - LINK_KEYS):
        out.append(f"{where}: unknown key {key!r} in a notebook link "
                   f"(known: {', '.join(sorted(LINK_KEYS))}).")
    rel = link.get("relationship")
    if not isinstance(rel, str) or rel not in RELATIONSHIPS:
        out.append(f"{where}: a notebook link needs a relationship, one of "
                   f"{', '.join(RELATIONSHIPS)} (found {rel!r}).")
    path, cell = link.get("path"), link.get("cell")
    if not all(isinstance(v, str) and v.strip() for v in (path, cell)):
        out.append(f"{where}: a notebook link needs a path and a cell, "
                   "each in quotes.")
        return out
    # The link travels with the repository: a path from its root, to a
    # file inside it.
    try:
        notebook = (root / path).resolve()
        inside = (not Path(path).is_absolute()
                  and notebook.is_relative_to(root.resolve()))
    except (OSError, RuntimeError, ValueError):
        inside = False
    if not inside:
        out.append(f"{where}: give the notebook by its path from the "
                   f"repository's root, to a file inside it (found "
                   f"{path!r}).")
        return out
    if not notebook.is_file():
        out.append(f"{where}: there is no notebook {path}. Correct the "
                   "path (from the repository's root), or remove the link.")
        return out
    try:
        cells = _cells(notebook)
    except (ValueError, OSError) as exc:
        out.append(f"{where}: {path} cannot be read as a notebook ({exc}).")
        return out
    found = [c for c in cells if c.get("id") == cell]
    if not found:
        near = sorted(c["id"] for c in cells if _is_question(c))
        out.append(
            f"{where}: {path} has no cell with the id {cell!r}. If the "
            "exercise was removed, remove this link; if it was replaced, "
            "name the new question cell (the notebook's question cells: "
            f"{', '.join(near) or 'none'}).")
    elif len(found) > 1:
        out.append(f"{where}: {path} has {len(found)} cells with the id "
                   f"{cell!r}. Give each cell its own id in the notebook; "
                   "the link must lead to one.")
    elif not _is_question(found[0]):
        out.append(f"{where}: {cell!r} in {path} is not an exercise's "
                   "question. Link the exercise by its question: a "
                   "Markdown cell whose id starts with \"ex-\" and ends "
                   "with \"-q\".")
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="exit 1 when the catalogue has a problem")
    args = ap.parse_args(argv)
    try:
        data = load()
    except (OSError, ValueError) as exc:    # unreadable, or not TOML
        print(f"PROBLEM: {CATALOGUE.name} cannot be read: {exc}")
        return 1
    found = problems(data)
    for line in found:
        print("PROBLEM:", line)
    if found:                               # no listing of a broken file
        return 1 if args.check else 0
    for topic in data.get("topic", []):
        links = topic.get("notebook") or []
        print(f"{topic.get('id')}: {topic.get('title')}; "
              f"{len(topic.get('missions') or [])} mission(s), "
              f"{len(links)} notebook exercise(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
