#!/usr/bin/env python
"""Read and check ``curriculum/topics.toml`` (#307).

The catalogue links the in-app missions and the notebook exercises that
teach one topic; ``curriculum/capabilities.toml`` says how each thing the
tool can do is taught (#310). This tool reads both and says what is wrong,
one line per problem, each line saying what to fix::

    python tools/curriculum.py            # list the topics
    python tools/curriculum.py --check    # exit 1 on any problem
    python tools/curriculum.py --docs     # write docs/curriculum_topics.md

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
CAPABILITIES = ROOT / "curriculum" / "capabilities.toml"
INDEX = ROOT / "docs" / "curriculum_topics.md"

#: How a notebook exercise relates to a topic's missions. Only
#: ``equivalent`` promises the same task, inputs, settings and result.
RELATIONSHIPS = ("equivalent", "complementary", "extension",
                 "environment-specific")
TOPIC_KEYS = {"id", "title", "objectives", "prerequisites", "missions",
              "notebook"}
LINK_KEYS = {"path", "cell", "relationship", "note", "equivalence"}
#: What an "equivalent" link records: the call both sides get their result
#: from, the inputs both use, and the result with its unit.
EQUIVALENCE_KEYS = ("call", "inputs", "result")
#: How a capability is taught; ``topics`` are wanted for the first three,
#: ``doc`` for the fourth, ``reason`` for the last two.
DISPOSITIONS = ("both", "web", "notebook", "documentation", "deferred",
                "none")
CAPABILITY_KEYS = {"id", "title", "sources", "disposition", "topics", "doc",
                   "reason"}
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
    same = link.get("equivalence")
    if rel == "equivalent":
        if not isinstance(same, dict) or not all(
                isinstance(same.get(k), str) and same[k].strip()
                for k in EQUIVALENCE_KEYS) or set(same) - set(
                    EQUIVALENCE_KEYS):
            out.append(
                f"{where}: an equivalent link says what makes it so, in a "
                "[topic.notebook.equivalence] table with "
                f"{', '.join(EQUIVALENCE_KEYS)}: the library call both "
                "sides use, their inputs and the expected result.")
    elif same is not None:
        out.append(f"{where}: only an equivalent link has an equivalence "
                   f"table (this one is {rel!r}).")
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


# ---- every mission and every exercise is in a topic (#310) --------------------

def exercises(root: Path = ROOT) -> List[tuple]:
    """Every notebook exercise there is, as ``(path, question cell id)``,
    read from the notebooks themselves (each read once): the Markdown
    cells ``ex-…-q`` of ``demo/*.ipynb``."""
    out = []
    for notebook in sorted((root / "demo").glob("*.ipynb")):
        try:
            cells = _cells(notebook)
        except (ValueError, OSError):
            continue
        rel = notebook.relative_to(root).as_posix()
        out += [(rel, c["id"]) for c in cells if _is_question(c)]
    return out


def coverage_problems(data: Dict[str, Any], root: Path = ROOT,
                      missions: Optional[Iterable[str]] = None) -> List[str]:
    """Missions and notebook exercises that no topic names: one sentence
    each. Run on a catalogue that :func:`problems` finds sound."""
    known = list(mission_ids() if missions is None else missions)
    named, linked = set(), set()
    for topic in data.get("topic", []):
        if not isinstance(topic, dict):
            continue
        named.update(m for m in topic.get("missions") or []
                     if isinstance(m, str))
        for link in topic.get("notebook") or []:
            if isinstance(link, dict) and isinstance(link.get("path"), str):
                linked.add((Path(link["path"]).as_posix(), link.get("cell")))
    out = [f"The mission {m!r} is in no topic. Name it in a topic of "
           "curriculum/topics.toml, or add a topic for what it teaches."
           for m in known if m not in named]
    out += [f"The exercise {cell!r} of {path} is in no topic. Link it from "
            "a topic of curriculum/topics.toml (as environment-specific if "
            "it only makes sense in a notebook)."
            for path, cell in exercises(root) if (path, cell) not in linked]
    return out


# ---- the capabilities and how each is taught (#310) ---------------------------

def sources() -> List[str]:
    """Where the app announces what it can do: ``rule:<id>`` for each card
    of Next steps, ``view:<View>/<id>`` for each line of a view's
    features."""
    web = str(ROOT / "web")
    if web not in sys.path:
        sys.path.insert(0, web)
    from ucm_app import guide
    out = [f"rule:{r.id}" for r in guide.RULES]
    for view, ids in guide.VIEW_FEATURE_IDS.items():
        out += [f"view:{view}/{i}" for i in ids]
    return out


def capability_problems(caps: Dict[str, Any], data: Dict[str, Any],
                        root: Path = ROOT,
                        known_sources: Optional[Iterable[str]] = None
                        ) -> List[str]:
    """What is wrong with the register of capabilities ``caps``, against
    the topics ``data``: one sentence per problem."""
    known = list(sources() if known_sources is None else known_sources)
    topics = {t.get("id"): t for t in data.get("topic", [])
              if isinstance(t, dict)}
    out: List[str] = []
    entries = caps.get("capability") if isinstance(caps, dict) else None
    if not isinstance(entries, list) or not entries:
        return ["The register has no capability: add a [[capability]] "
                "entry."]
    seen: Dict[str, int] = {}
    claimed = set()
    for n, cap in enumerate(entries, 1):
        if not isinstance(cap, dict):
            out.append(f"Capability number {n}: write it as a "
                       "[[capability]] entry with its keys below.")
            continue
        cid = cap.get("id")
        where = (f"Capability {cid!r}" if isinstance(cid, str) and cid
                 else f"Capability number {n}")
        if not isinstance(cid, str) or not re.fullmatch(
                r"[a-z][a-z0-9_]*(-[a-z0-9_]+)*", cid):
            out.append(f"{where}: give it an id in lower case (a Next "
                       "steps rule's id, or words joined by hyphens).")
        elif cid in seen:
            out.append(f"{where}: the id is already used by capability "
                       f"number {seen[cid]}.")
        else:
            seen[cid] = n
        for key in sorted(set(cap) - CAPABILITY_KEYS):
            out.append(f"{where}: unknown key {key!r} (known: "
                       f"{', '.join(sorted(CAPABILITY_KEYS))}).")
        if not isinstance(cap.get("title"), str) or not cap["title"].strip():
            out.append(f"{where}: give it a title, a few words in quotes.")
        for src in _strings(cap, "sources", where, out):
            if src not in known:
                out.append(f"{where}: its source {src!r} is not a card of "
                           "Next steps (rule:<id>) or a view's feature "
                           "(view:<View>/<id>). Correct it, or remove it "
                           "if the app no longer has it.")
            claimed.add(src)
        how = cap.get("disposition")
        named = _strings(cap, "topics", where, out)
        for t in named:
            if t not in topics:
                out.append(f"{where}: its topic {t!r} is not the id of a "
                           "topic in topics.toml.")
        mine = [topics[t] for t in named if t in topics]
        web = any(t.get("missions") for t in mine)
        book = any(t.get("notebook") for t in mine)
        if how not in DISPOSITIONS:
            out.append(f"{where}: say how it is taught, with disposition = "
                       f"one of {', '.join(DISPOSITIONS)} (found {how!r}).")
        elif how == "both" and not (web and book):
            out.append(f"{where}: 'both' wants a topic with a mission and "
                       "one with a notebook exercise among its topics.")
        elif how == "web" and not web:
            out.append(f"{where}: 'web' wants a topic with a mission among "
                       "its topics.")
        elif how == "notebook" and not book:
            out.append(f"{where}: 'notebook' wants a topic with a notebook "
                       "exercise among its topics.")
        elif how == "documentation":
            doc = cap.get("doc")
            if not isinstance(doc, str) or not (root / doc).is_file():
                out.append(f"{where}: 'documentation' wants doc = the "
                           f"document that explains it (found {doc!r}).")
        elif how in ("deferred", "none"):
            if not isinstance(cap.get("reason"), str) or not cap[
                    "reason"].strip():
                out.append(f"{where}: {how!r} wants a reason, one "
                           "sentence.")
            if named:
                out.append(f"{where}: {how!r} names no topic; if a topic "
                           "teaches it, say how (both, web or notebook).")
    for src in known:
        if src not in claimed:
            out.append(
                f"Nothing says how {src!r} is taught. Add it to the sources "
                "of a capability in curriculum/capabilities.toml, or add a "
                "capability for it with its disposition (deferred or none, "
                "with a reason, are answers).")
    return out


# ---- the index in the docs ----------------------------------------------------

def index_markdown(data: Dict[str, Any], caps: Dict[str, Any]) -> str:
    """``docs/curriculum_topics.md``: the topics with what teaches each,
    and the capabilities by disposition. Generated; a test holds the file
    to it."""
    web = str(ROOT / "web")
    if web not in sys.path:
        sys.path.insert(0, web)
    from ucm_app import tutorial
    titles = {m.id: m.title for m in tutorial.ALL}
    out = ["# The curriculum's topics", "",
           "<!-- Generated by `python tools/curriculum.py --docs` from "
           "curriculum/topics.toml and curriculum/capabilities.toml. Do "
           "not edit: change those files and run it again. -->", "",
           "What PM4Py-UCM teaches, where, and what is not taught yet. The "
           "catalogue and its rules are explained in "
           "[curriculum.md](curriculum.md).", "", "## Topics", ""]
    for topic in data["topic"]:
        out += [f"### {topic['title']}", "", f"`{topic['id']}`"
                + (" · after " + ", ".join(
                    f"`{p}`" for p in topic["prerequisites"])
                   if topic.get("prerequisites") else ""), ""]
        out += [f"- {o}" for o in topic["objectives"]] + [""]
        rows = [f"| In the app | {titles.get(m, m)} (`{m}`) | |"
                for m in topic.get("missions") or []]
        rows += [f"| Notebook | `{link['cell']}` in "
                 f"[{Path(link['path']).name}](../{link['path']}) | "
                 f"{link['relationship']} |"
                 for link in topic.get("notebook") or []]
        out += ["| Where | What | Relationship |", "| --- | --- | --- |"]
        out += rows + [""]
    out += ["## Capabilities, by how each is taught", ""]
    label = {"both": "In the app and in a notebook",
             "web": "In the app only", "notebook": "In a notebook only",
             "documentation": "Explained in a document, not exercised",
             "deferred": "Worth teaching, not taught yet",
             "none": "No educational impact"}
    for how in DISPOSITIONS:
        mine = [c for c in caps["capability"] if c["disposition"] == how]
        out += [f"### {label[how]} ({len(mine)})", ""]
        for c in mine:
            if how in ("deferred", "none"):
                tail = f": {c['reason']}"
            elif how == "documentation":
                tail = f": [{Path(c['doc']).name}](../{c['doc']})"
            else:
                tail = " (" + ", ".join(f"`{t}`" for t in c["topics"]) + ")"
            out.append(f"- **{c['title']}** `{c['id']}`{tail}")
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def all_problems(root: Path = ROOT) -> List[str]:
    """Everything: the topics, their coverage of missions and exercises,
    the capabilities, and the index in the docs."""
    data = load(root / "curriculum" / "topics.toml")
    found = problems(data, root=root)
    if found:
        return found
    found = coverage_problems(data, root=root)
    caps = load(root / "curriculum" / "capabilities.toml")
    found += capability_problems(caps, data, root=root)
    if not found:
        index = root / "docs" / "curriculum_topics.md"
        text = index.read_text(encoding="utf-8") if index.is_file() else ""
        if text.replace("\r\n", "\n") != index_markdown(data, caps):
            found.append("docs/curriculum_topics.md is not the index of the "
                         "curriculum as it is: run `python "
                         "tools/curriculum.py --docs`.")
    return found


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="exit 1 when the curriculum has a problem")
    ap.add_argument("--docs", action="store_true",
                    help="write docs/curriculum_topics.md")
    args = ap.parse_args(argv)
    try:
        data = load()
        caps = load(CAPABILITIES)
    except (OSError, ValueError) as exc:    # unreadable, or not TOML
        print(f"PROBLEM: the curriculum cannot be read: {exc}")
        return 1
    if args.docs:
        found = problems(data) or capability_problems(caps, data)
        if found:
            for line in found:
                print("PROBLEM:", line)
            return 1
        INDEX.write_text(index_markdown(data, caps), encoding="utf-8",
                         newline="\n")
        print(f"wrote {INDEX.relative_to(ROOT).as_posix()}")
        return 0
    found = all_problems()
    for line in found:
        print("PROBLEM:", line)
    if found:                               # no listing of a broken file
        return 1 if args.check else 0
    for topic in data.get("topic", []):
        links = topic.get("notebook") or []
        print(f"{topic.get('id')}: {topic.get('title')}; "
              f"{len(topic.get('missions') or [])} mission(s), "
              f"{len(links)} notebook exercise(s)")
    print(f"{len(caps['capability'])} capabilities")
    return 0


if __name__ == "__main__":
    sys.exit(main())
