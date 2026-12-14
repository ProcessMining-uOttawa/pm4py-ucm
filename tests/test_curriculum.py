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
from ucm_app import tutorial as t  # noqa: E402  (no streamlit)

NOTEBOOK = "demo/pm4py_ucm_tutorial.ipynb"


@pytest.fixture(scope="module")
def data():
    return curriculum.load()


def _topic(data, tid="handover"):
    return next(x for x in data["topic"] if x["id"] == tid)


# ---- the catalogue as it is ---------------------------------------------------

def test_the_catalogue_is_sound(data):
    assert curriculum.problems(data) == []


def test_the_pilot_topic_links_the_case_file_and_the_exercise(data):
    topic = _topic(data)
    assert topic["missions"] == ["case_handover"]
    assert t.by_id("case_handover") is not None
    (link,) = topic["notebook"]
    assert (link["path"], link["cell"]) == (NOTEBOOK, "ex-main-6-q")
    # Not "equivalent": the exercise explains the counting on a few cases,
    # the case file reads the claims log. Nothing forces the same numbers.
    assert link["relationship"] == "complementary"
    assert len(topic["objectives"]) >= 2


def test_the_tool_lists_and_checks(capsys):
    assert curriculum.main(["--check"]) == 0
    assert "handover: Hand-over of work" in capsys.readouterr().out


# ---- what the checker says when a link breaks ---------------------------------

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
    (tmp_path / "demo").mkdir()
    target = tmp_path / NOTEBOOK
    shutil.copy(ROOT / NOTEBOOK, target)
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
    assert "not a question cell" in line


def test_the_file_reads_on_every_python_the_project_supports():
    """``tomllib`` from 3.11; on 3.10 the ``tomli`` package, which the
    ``dev`` extra installs there."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "tomli>=" in text and "python_version < '3.11'" in text
