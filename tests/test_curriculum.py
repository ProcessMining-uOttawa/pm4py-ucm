"""The curriculum catalogue (#307): ``curriculum/topics.toml`` links the
in-app missions and the notebook exercises that teach one topic.

The catalogue itself must be sound, and the checker must say what to fix
when it is not: a link that no longer points at anything is the reason
the catalogue exists.
"""
import copy
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "web"))

import curriculum  # noqa: E402
from ucm_app import guide as g  # noqa: E402  (no streamlit)
from ucm_app import tutorial as t  # noqa: E402
from ucm_app import tutorial_catalogue as catalogue  # noqa: E402

NOTEBOOK = "demo/pm4py_ucm_tutorial.ipynb"


@pytest.fixture(scope="module")
def data():
    return curriculum.load()


def _topic(data, tid="handover"):
    return next(x for x in data["topic"] if x["id"] == tid)


# ---- the catalogue as it is ---------------------------------------------------

def test_the_catalogue_is_sound(data):
    assert curriculum.problems(data) == []


def test_the_hand_over_topic_links_the_case_file_and_the_exercise(data):
    topic = _topic(data)
    assert topic["missions"] == ["case_handover"]
    assert t.by_id("case_handover") is not None
    link = next(x for x in topic["notebook"]
                if (x["path"], x["cell"]) == (NOTEBOOK, "ex-main-6-q"))
    # Not "equivalent": the exercise explains the counting on a few cases,
    # the case file reads the claims log. Nothing forces the same numbers.
    assert link["relationship"] == "complementary"
    assert len(topic["objectives"]) >= 2


def test_the_tool_lists_and_checks(capsys):
    assert curriculum.main(["--check"]) == 0
    assert "handover: Hand-over of work" in capsys.readouterr().out


# ---- an "equivalent" link is held to its promise -----------------------------

def test_the_working_time_link_is_equivalent_in_fact(data):
    """Same task, inputs and result on both sides: the case file's first
    question and the second part of the costs notebook's Exercise 1 use
    the same two timestamps and the same week, and get their 2 hours from
    the same library call."""
    topic = _topic(data, "working-time")
    link = next(x for x in topic["notebook"] if x["cell"] == "ex-cost-1-q")
    assert link["relationship"] == "equivalent"
    assert topic["missions"] == ["case_clock"]
    nb = json.loads((ROOT / link["path"]).read_text(encoding="utf-8"))
    cells = {c.get("id"): "".join(c["source"]) for c in nb["cells"]}
    setup, answer = cells["ex-cost-1-setup"], cells["ex-cost-1-answer"]
    # The notebook's inputs are the case file's.
    start, end = catalogue.WEEKEND
    assert f'pd.Timestamp("{start}")' in setup
    assert f'pd.Timestamp("{end}")' in setup
    assert f'{{day: "{catalogue.WEEKEND_WEEK}" for day in range(5)}}' in setup
    # Its expected result is the case file's right answer.
    assert "plain.worked_seconds(friday, monday) / 3600 == 2" in answer
    assert t.ask(t.by_id("case_clock"), {"has_log": True}, 0)[1] == "2 h"


# ---- what the checker says when a link breaks ---------------------------------

def _pilot(data):
    """The catalogue with the pilot topic alone: what a test says of one
    topic's link must not depend on the topics beside it."""
    alone = copy.deepcopy(_topic(data))
    alone.pop("prerequisites", None)
    return {"topic": [alone]}


def _broken(data, change):
    """The problems of the catalogue after ``change`` edited a copy."""
    d = copy.deepcopy(data)
    change(d)
    return curriculum.problems(d)


def test_a_mission_that_is_gone_is_named(data):
    found = _broken(data, lambda d: _topic(d)["missions"].append("gone"))
    assert len(found) == 1
    assert "'handover'" in found[0] and "no mission 'gone'" in found[0]
    assert "tutorial_catalogue.py" in found[0]


def test_a_notebook_that_is_gone_is_named(data):
    def change(d):
        _topic(d)["notebook"][0]["path"] = "demo/gone.ipynb"
    (line,) = _broken(data, change)
    assert "no notebook demo/gone.ipynb" in line and "'handover'" in line


def test_a_relationship_must_be_one_of_the_four(data):
    def change(d):
        _topic(d)["notebook"][0]["relationship"] = "same"
    (line,) = _broken(data, change)
    assert "equivalent, complementary, extension" in line
    assert "'same'" in line


def test_ids_are_unique_and_well_formed(data):
    (line,) = _broken(data, lambda d: d["topic"].append(
        copy.deepcopy(_topic(d))))
    assert "already used" in line and "'handover'" in line
    (line,) = _broken(data, lambda d: _topic(d).update(id="Hand over"))
    assert "lower case" in line


def test_prerequisites_resolve_and_do_not_go_in_a_circle(data):
    (line,) = _broken(data, lambda d: _topic(d).update(
        prerequisites=["mining"]))
    assert "prerequisite 'mining' is not the id of a topic" in line

    def circle(d):
        base = _topic(d)
        base["prerequisites"] = ["b"]
        d["topic"].append(dict(copy.deepcopy(base), id="b",
                               prerequisites=["c"]))
        d["topic"].append(dict(copy.deepcopy(base), id="c",
                               prerequisites=["handover"]))
    (line,) = _broken(data, circle)
    assert "go in a circle" in line
    assert "'handover' needs 'b' needs 'c' needs 'handover'" in line


def test_a_typing_slip_in_a_key_is_caught(data):
    (line,) = _broken(data, lambda d: _topic(d).update(mission=["x"]))
    assert "unknown key 'mission'" in line
    (line,) = _broken(data, lambda d: _topic(d)["notebook"][0].update(
        cel="ex-main-6-q"))
    assert "unknown key 'cel'" in line


def test_a_topic_teaches_somewhere_and_says_what(data):
    def empty(d):
        _topic(d).pop("missions")
        _topic(d).pop("notebook")
    (line,) = _broken(data, empty)
    assert "names no mission and no notebook exercise" in line
    (line,) = _broken(data, lambda d: _topic(d).update(objectives=[]))
    assert "at least one objective" in line


def test_an_empty_catalogue_says_so():
    (line,) = curriculum.problems({})
    assert "no topic" in line


# ---- a notebook that changes --------------------------------------------------

def _copy_of_the_notebook(tmp_path, edit):
    """A repository root holding the notebook after ``edit`` changed it."""
    # Every notebook: the whole catalogue is checked against this root,
    # whatever topics and prerequisites it comes to hold.
    (tmp_path / "demo").mkdir()
    for path in (ROOT / "demo").glob("*.ipynb"):
        shutil.copy(path, tmp_path / "demo" / path.name)
    target = tmp_path / NOTEBOOK
    nb = json.loads(target.read_text(encoding="utf-8"))
    edit(nb)
    target.write_text(json.dumps(nb), encoding="utf-8")
    return tmp_path


def test_rewording_an_exercise_s_heading_keeps_the_link(data, tmp_path):
    def reword(nb):
        cell = next(c for c in nb["cells"] if c.get("id") == "ex-main-6-q")
        cell["source"] = ["#### Exercise 6: who hands work to whom\n",
                          "\n", "A new wording.\n"]
    root = _copy_of_the_notebook(tmp_path, reword)
    assert curriculum.problems(data, root=root) == []


def test_removing_an_exercise_says_which_link_to_fix(data, tmp_path):
    def remove(nb):
        nb["cells"] = [c for c in nb["cells"]
                       if not str(c.get("id")).startswith("ex-main-6")]
    root = _copy_of_the_notebook(tmp_path, remove)
    (line,) = curriculum.problems(data, root=root)
    assert "'handover'" in line and NOTEBOOK in line
    assert "no cell with the id 'ex-main-6-q'" in line
    # What to do, and what is there to link instead.
    assert "remove this link" in line and "ex-main-5-q" in line
    assert "ex-main-6-q," not in line.split("question cells:")[1]


def test_an_exercise_is_linked_by_its_question(data):
    def change(d):
        _topic(d)["notebook"][0]["cell"] = "ex-main-6-answer"
    (line,) = _broken(data, change)
    assert "not an exercise's question" in line and '"-q"' in line


def test_the_fixture_holds_for_a_catalogue_with_more_topics(data, tmp_path):
    """A second notebook and a prerequisite, as #310 will add: the root
    the two tests above build still checks clean."""
    d = copy.deepcopy(data)
    _topic(d)["prerequisites"] = ["cost"]
    d["topic"].append(dict(
        id="cost", title="Cost", objectives=["Work out a cost."],
        notebook=[dict(path="demo/costs_tutorial.ipynb", cell="ex-cost-1-q",
                       relationship="environment-specific")]))
    assert curriculum.problems(d) == []
    root = _copy_of_the_notebook(tmp_path, lambda nb: None)
    assert curriculum.problems(d, root=root) == []


# ---- a link leads to one question, inside the repository ----------------------

def _one_notebook(tmp_path, cells):
    """A root whose main notebook is ``cells`` (any JSON value)."""
    target = tmp_path / NOTEBOOK
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps({"cells": cells}), encoding="utf-8")
    return tmp_path


QUESTION = {"id": "ex-main-6-q", "cell_type": "markdown", "source": ["?"]}


@pytest.mark.parametrize("cells, cell, says", [
    # The id kept on a cell that is no longer the question.
    ([dict(QUESTION, cell_type="code")], "ex-main-6-q",
     "not an exercise's question"),
    # The id on two cells: the link would lead to either.
    ([QUESTION, QUESTION], "ex-main-6-q", "has 2 cells with the id"),
    # A Markdown cell that merely ends in -q.
    ([{"id": "aside-q", "cell_type": "markdown", "source": ["An aside"]}],
     "aside-q", "not an exercise's question"),
    # Not a notebook's cells at all.
    ([None], "ex-main-6-q", "cannot be read as a notebook"),
    (None, "ex-main-6-q", "cannot be read as a notebook"),
])
def test_a_link_leads_to_one_markdown_question(data, tmp_path, cells, cell,
                                                says):
    d = _pilot(data)
    _topic(d)["notebook"][0]["cell"] = cell
    (line,) = curriculum.problems(d, root=_one_notebook(tmp_path, cells))
    assert says in line and "'handover'" in line


def test_the_cells_offered_in_place_are_questions_only(data, tmp_path):
    root = _one_notebook(tmp_path, [
        dict(QUESTION, id="ex-main-5-q"), dict(QUESTION, id="ex-main-5-setup"),
        {"id": "aside-q", "cell_type": "markdown", "source": ["An aside"]},
        dict(QUESTION, id="ex-main-7-q", cell_type="code")])
    (line,) = curriculum.problems(_pilot(data), root=root)
    assert line.split("question cells: ")[1] == "ex-main-5-q)."


@pytest.mark.parametrize("kind", ["absolute", "parent"])
def test_a_link_stays_inside_the_repository(data, tmp_path, kind):
    """A notebook that exists, but not in the checkout: the link would
    work on one machine only."""
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "private.ipynb"
    shutil.copy(ROOT / NOTEBOOK, outside)
    d = _pilot(data)
    _topic(d)["notebook"][0]["path"] = (
        str(outside) if kind == "absolute" else "../private.ipynb")
    (line,) = curriculum.problems(d, root=root)
    assert "from the repository's root, to a file inside it" in line


def test_an_exercise_has_one_relationship_in_a_topic(data):
    def twice(d):
        link = _topic(d)["notebook"][0]
        _topic(d)["notebook"].append(dict(link, relationship="extension"))
    (line,) = _broken(data, twice)
    assert "linked twice" in line and "keep one link" in line
    # Under two topics it is fine: links are many to many.
    assert _broken(data, lambda d: d["topic"].append(
        dict(copy.deepcopy(_topic(d)), id="other"))) == []


def test_equivalent_is_equivalent_to_a_mission(data):
    def notebook_only(d, relationship):
        _topic(d).pop("missions")
        link = _topic(d)["notebook"][0]
        link["relationship"] = relationship
        if relationship == "equivalent":
            link["equivalence"] = dict(call="f", inputs="x", result="1 h")
    (line,) = _broken(data, lambda d: notebook_only(d, "equivalent"))
    assert "equivalent to a mission" in line
    # A topic taught in a notebook only is a topic.
    assert _broken(
        data, lambda d: notebook_only(d, "environment-specific")) == []


# ---- a slip while editing is a message, never a traceback ----------------------

@pytest.mark.parametrize("key, value, says", [
    ("missions", True, "missions is a list of ids in quotes"),
    ("missions", "case_handover", "missions is a list of ids in quotes"),
    ("missions", [["case_handover"]], "missions is a list of ids in quotes"),
    ("prerequisites", 2, "prerequisites is a list of ids in quotes"),
    ("prerequisites", False, "prerequisites is a list of ids in quotes"),
    ("prerequisites", [3], "prerequisites is a list of ids in quotes"),
    # [topic.notebook] for [[topic.notebook]]: legal TOML, one table.
    ("notebook", {"path": NOTEBOOK, "cell": "ex-main-6-q",
                  "relationship": "complementary"}, "two pairs of brackets"),
    ("notebook", [1], "two pairs of brackets"),
    ("title", 123, "give it a title"),
    ("id", "handover\n", "id in lower case"),
    ("id", 7, "id in lower case"),
])
def test_a_wrong_shape_says_what_to_write(data, key, value, says):
    found = _broken(data, lambda d: _topic(d).update({key: value}))
    assert found and all(isinstance(line, str) for line in found)
    assert any(says in line for line in found), found


def test_a_link_s_fields_are_text(data):
    for key in ("path", "cell"):
        (line,) = _broken(data, lambda d: _topic(d)["notebook"][0].update(
            {key: 6}))
        assert "needs a path and a cell" in line
    (line,) = _broken(data, lambda d: _topic(d)["notebook"][0].update(
        relationship=["complementary"]))
    assert "needs a relationship" in line


def test_a_topic_that_is_not_a_table_says_so():
    (line,) = curriculum.problems({"topic": ["handover"]})
    assert "Topic number 1" in line and "[[topic]]" in line


def test_a_file_that_is_not_toml_is_a_message_and_a_failure(
        tmp_path, monkeypatch, capsys):
    bad = tmp_path / "topics.toml"
    bad.write_text("[[topic]\nid = 'x'\n", encoding="utf-8")
    read = curriculum.load
    monkeypatch.setattr(curriculum, "load", lambda path=None: read(bad))
    assert curriculum.main(["--check"]) == 1
    assert curriculum.main([]) == 1
    assert curriculum.main(["--docs"]) == 1
    out = capsys.readouterr().out
    assert out.count("PROBLEM: the curriculum cannot be read") == 3


def test_a_broken_catalogue_is_not_listed(monkeypatch, capsys):
    monkeypatch.setattr(curriculum, "all_problems", lambda: [
        "Topic 'x': it names no mission and no notebook exercise."])
    assert curriculum.main(["--check"]) == 1
    out = capsys.readouterr().out
    assert "PROBLEM: Topic 'x'" in out and "x: X" not in out


# ---- the Python versions the project supports ---------------------------------

def test_the_file_reads_on_every_python_the_project_supports(data):
    """``tomllib`` from 3.11; on 3.10 the ``tomli`` package, asked for by
    the ``dev`` extra there. On each version this module's own fixture has
    read the catalogue with whichever applies; here, the requirement that
    makes it possible on 3.10."""
    assert data["topic"]
    dev = curriculum.load(ROOT / "pyproject.toml")["project"][
        "optional-dependencies"]["dev"]
    tomli = [r for r in dev if r.replace(" ", "").startswith("tomli>=")]
    assert len(tomli) == 1, dev
    assert "python_version" in tomli[0] and "3.11" in tomli[0]


# ---- an equivalent link says what makes it so (#310) --------------------------

def test_an_equivalent_link_records_its_call_inputs_and_result(data):
    link = _topic(data, "working-time")["notebook"][0]
    assert set(link["equivalence"]) == set(curriculum.EQUIVALENCE_KEYS)

    def drop(d):
        _topic(d, "working-time")["notebook"][0].pop("equivalence")
    (line,) = _broken(data, drop)
    assert "[topic.notebook.equivalence]" in line and "'working-time'" in line

    def partial(d):
        _topic(d, "working-time")["notebook"][0]["equivalence"].pop("result")
    (line,) = _broken(data, partial)
    assert "call, inputs, result" in line

    def misplaced(d):
        _topic(d)["notebook"][0]["equivalence"] = dict(
            call="f", inputs="x", result="1 h")
    (line,) = _broken(data, misplaced)
    assert "only an equivalent link" in line and "'handover'" in line


#: The test that holds each equivalent link to its promise, by topic and
#: cell. A link declared equivalent without one fails below: equivalence is
#: checked, not asserted.
EQUIVALENT_CHECKS = {
    ("working-time", "ex-cost-1-q"):
        test_the_working_time_link_is_equivalent_in_fact,
}


def test_every_equivalent_link_has_its_check(data):
    declared = {(topic["id"], link["cell"]) for topic in data["topic"]
                for link in topic.get("notebook", [])
                if link["relationship"] == "equivalent"}
    assert declared == set(EQUIVALENT_CHECKS)


# ---- every mission and every exercise is in a topic (#310) --------------------

def test_every_mission_and_every_exercise_is_in_a_topic(data):
    assert curriculum.coverage_problems(data) == []
    assert curriculum.all_problems() == []


def test_the_exercises_are_read_from_the_notebooks_themselves():
    found = curriculum.exercises()
    assert len(found) == len(set(found)) == 19
    assert ("demo/pm4py_ucm_tutorial.ipynb", "ex-main-6-q") in found
    assert {path for path, _ in found} == {
        p.relative_to(ROOT).as_posix() for p in (ROOT / "demo").glob(
            "*.ipynb")}


def test_a_mission_no_topic_names_is_reported(data):
    d = copy.deepcopy(data)
    _topic(d, "naming")["missions"].remove("rename")
    (line,) = curriculum.coverage_problems(d)
    assert "The mission 'rename' is in no topic" in line
    # A mission added to the app with no topic: the same message.
    (line,) = curriculum.coverage_problems(
        data, missions=[m.id for m in t.ALL] + ["brand_new"])
    assert "'brand_new'" in line


def test_an_exercise_no_topic_links_is_reported(data, tmp_path):
    d = copy.deepcopy(data)
    _topic(d, "decomposition")["notebook"].clear()
    (line,) = curriculum.coverage_problems(d)
    assert "'ex-main-7-q' of demo/pm4py_ucm_tutorial.ipynb" in line
    assert "environment-specific" in line

    # An exercise added to a notebook: reported until a topic links it.
    def add(nb):
        nb["cells"].append({"id": "ex-main-99-q", "cell_type": "markdown",
                            "metadata": {}, "source": ["#### Exercise 99"]})
    root = _copy_of_the_notebook(tmp_path, add)
    (line,) = curriculum.coverage_problems(data, root=root)
    assert "'ex-main-99-q'" in line


# ---- the capabilities, and how each is taught (#310) --------------------------

@pytest.fixture(scope="module")
def caps():
    return curriculum.load(curriculum.CAPABILITIES)


def _cap(caps, cid):
    return next(c for c in caps["capability"] if c["id"] == cid)


def _bad(caps, data, change):
    c = copy.deepcopy(caps)
    change(c)
    return curriculum.capability_problems(c, data)


def test_every_capability_says_how_it_is_taught(caps, data):
    assert curriculum.capability_problems(caps, data) == []
    seen = {c["disposition"] for c in caps["capability"]}
    assert seen == set(curriculum.DISPOSITIONS)


def test_every_card_and_every_view_feature_is_accounted_for(caps, data):
    """A card added to Next steps, or a line added to a view's features,
    fails until someone decides how it is taught."""
    known = curriculum.sources()
    assert len(known) == len(set(known)) == len(g.RULES) + sum(
        len(v) for v in g.VIEW_FEATURES.values())
    found = curriculum.capability_problems(
        caps, data, known_sources=known + ["rule:brand_new"])
    (line,) = found
    assert "Nothing says how 'rule:brand_new' is taught" in line
    assert "deferred or none" in line


def test_a_view_s_features_each_have_an_id():
    assert set(g.VIEW_FEATURE_IDS) == set(g.VIEW_FEATURES)
    for view, lines in g.VIEW_FEATURES.items():
        ids = g.VIEW_FEATURE_IDS[view]
        assert len(ids) == len(set(ids)) == len(lines), view


@pytest.mark.parametrize("cid, change, says", [
    ("mine", dict(disposition="sometimes"), "say how it is taught"),
    # Web and notebook promises are held to the topics.
    ("heat_map", dict(disposition="both"), "'both' wants a topic"),
    ("heat_map", dict(disposition="notebook"), "'notebook' wants a topic"),
    ("price_work", dict(topics=["nowhere"]), "is not the id of a topic"),
    ("heat_map", dict(topics=[]), "'web' wants a topic with a mission"),
    # A document that exists; a reason that is given.
    ("pipeline", dict(doc="docs/gone.md"), "'documentation' wants doc"),
    ("pin", dict(reason=""), "'deferred' wants a reason"),
    ("refine", dict(reason=None), "'none' wants a reason"),
    ("pin", dict(topics=["dashboards"]), "names no topic"),
    ("mine", dict(sources=["rule:gone"]), "is not a card of Next steps"),
    ("mine", dict(sources="rule:mine"), "sources is a list of ids"),
    ("mine", dict(title=3), "give it a title"),
    ("mine", dict(colour="red"), "unknown key 'colour'"),
    ("mine", dict(id="Mine it"), "id in lower case"),
])
def test_what_the_register_says_of_a_slip(caps, data, cid, change, says):
    def apply(c):
        entry = _cap(c, cid)
        for key, value in change.items():
            if value is None:
                entry.pop(key, None)
            else:
                entry[key] = value
    found = _bad(caps, data, apply)
    assert any(says in line for line in found), found
    assert all(isinstance(line, str) for line in found)


def test_capability_ids_are_unique(caps, data):
    found = _bad(caps, data, lambda c: c["capability"].append(
        copy.deepcopy(_cap(c, "mine"))))
    assert any("already used" in line for line in found)
    assert curriculum.capability_problems({}, data) == [
        "The register has no capability: add a [[capability]] entry."]


# ---- the index in the docs, and the question on a pull request ----------------

def test_the_docs_index_is_the_generated_one(data, caps):
    text = curriculum.INDEX.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text == curriculum.index_markdown(data, caps), (
        "run: python tools/curriculum.py --docs")
    for topic in data["topic"]:
        assert f"### {topic['title']}" in text
    assert "Worth teaching, not taught yet" in text


def test_a_stale_index_is_a_problem(data, caps, tmp_path):
    root = tmp_path
    for folder in ("curriculum", "demo", "docs"):
        shutil.copytree(ROOT / folder, root / folder,
                        ignore=shutil.ignore_patterns("api", "*.png"))
    assert curriculum.all_problems(root) == []
    index = root / "docs" / "curriculum_topics.md"
    index.write_text(index.read_text(encoding="utf-8") + "\nedited\n",
                     encoding="utf-8")
    (line,) = curriculum.all_problems(root)
    assert "tools/curriculum.py --docs" in line


def test_a_pull_request_is_asked_what_it_changes_for_a_learner():
    text = (ROOT / ".github" / "pull_request_template.md").read_text(
        encoding="utf-8")
    for word in ("learning objectives", "missions", "notebooks",
                 "Next steps", "sample logs"):
        assert word in text, word
    assert "None" in text and "curriculum/capabilities.toml" in text
