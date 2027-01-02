"""The demo notebooks keep up with the public API.

Every name ``pm4py_ucm`` exports must appear in a code cell of at least one
notebook in ``demo/``, or be listed below with the reason it is not. A new
public function therefore fails CI until a notebook shows it, or someone
writes down why not. The list may only shrink: a name that a notebook now
shows must leave it.

This checks presence, not that the notebooks still run: the release skill
(``.claude/skills/release/SKILL.md``) executes them all with
``tools/run_notebooks.py`` before every release and pre-release.
"""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"

#: Result types: a reader meets them as what a demonstrated call returns,
#: so a notebook need not name them.
RESULT_TYPES = {
    "HandoverNetwork": "returned by discover_handover (main, dashboards)",
    "HandoverEdge": "an edge of a HandoverNetwork",
    "PerformerStats": "a performer of a HandoverNetwork",
    "ScenarioTraversalResult": "returned by traverse_all (scenarios)",
    "TraversalProblem": "listed in a ScenarioTraversalResult",
    "StructuralProblem": "listed by validate_ucm / check_ucm",
    "Comparison": "returned by compare (scenarios)",
    "NoScenariosError": "raised by traverse_all on a model without scenarios",
    "AuthorisationResult": "returned by check_authorisation (main)",
    "Hotspots": "returned by find_hotspots (improvement)",
    "LatePlaces": "returned by find_late_places (improvement)",
    "WaitingExplanation": "returned by explain_waiting (improvement)",
    "Estimate": "returned by estimate_change (improvement)",
    "ChangeComparison": "returned by compare_changes (improvement)",
    "HotspotRanking": "a measure of a Hotspots",
    "HotspotPlace": "a place of a HotspotRanking",
    "WaitingReason": "a reason of a WaitingExplanation",
    "ProposalChoice": "the choice of a ChangeComparison",
    "ProposalOutcome": "a proposal of a ProposalChoice",
    "CohortComparison": "returned by compare_cohorts (improvement)",
    "CohortGap": "the two groups of a CohortComparison, for one value",
    "CohortSide": "a group of a CohortGap",
    "PeriodComparison": "returned by compare_periods (improvement)",
    "PeriodSummary": "a period of a PeriodComparison",
    "PeriodStepChange": "a step of a PeriodComparison",
    "PeriodMixChange": "an attribute of a PeriodComparison",
    "Workload": "returned by analyse_workload (improvement)",
    "WorkloadSeries": "a role or an activity of a Workload",
    "WorkloadPeriod": "a period of a WorkloadSeries",
    "AutomationScreening": "returned by screen_automation (improvement)",
    "AutomationCandidate": "an activity of an AutomationScreening",
    "AutomationTrait": "a trait of an AutomationCandidate",
    "RedesignCheck": "returned by check_redesign (improvement)",
    "RouteRuleResult": "a rule of a RedesignCheck",
    "RouteFound": "returned by find_route (improvement)",
    "ChangePicture": "returned by draw_change_picture (improvement)",
    "ChangePictureCase": "a case of a ChangePicture",
    "DecisionRecord": "returned by make_decision_record (improvement)",
}

#: Public functions no notebook shows yet. Shrink this list; do not grow it
#: without a reason a reviewer would accept.
NOT_YET_DEMONSTRATED = {
    "view_ucm": "opens the system image viewer: nothing a committed "
                "notebook can show (save_vis_ucm is shown instead)",
    "view_ucm_family": "opens the system image viewer (save_vis_ucm_family "
                       "is shown instead)",
    "view_handover": "opens the system image viewer (save_vis_handover is "
                     "shown instead)",
}


def _public_names():
    src = (ROOT / "pm4py_ucm" / "__init__.py").read_text(encoding="utf-8")
    block = src[src.index("__all__ = ["):]
    block = block[:block.index("]")]
    return re.findall(r'"(\w+)"', block)


def _notebook_code():
    out = {}
    for path in sorted(DEMO.glob("*.ipynb")):
        nb = json.loads(path.read_text(encoding="utf-8"))
        out[path.name] = "\n".join(
            "".join(c["source"]) for c in nb["cells"]
            if c["cell_type"] == "code")
    return out


def _shown(name, code):
    return any(re.search(rf"\b{re.escape(name)}\b", c) for c in code.values())


def test_every_public_name_is_shown_or_excused():
    code = _notebook_code()
    excused = set(RESULT_TYPES) | set(NOT_YET_DEMONSTRATED)
    missing = [n for n in _public_names()
               if n not in excused and not _shown(n, code)]
    assert not missing, (
        f"public names no demo notebook shows: {missing}. Show them in a "
        f"notebook (demo/), or list them in this test with a reason.")


def test_the_excuse_lists_only_shrink():
    code = _notebook_code()
    public = set(_public_names())
    stale = [n for n in NOT_YET_DEMONSTRATED if _shown(n, code)]
    assert not stale, (f"now shown in a notebook, so remove from "
                       f"NOT_YET_DEMONSTRATED: {stale}")
    gone = [n for n in list(NOT_YET_DEMONSTRATED) + list(RESULT_TYPES)
            if n not in public]
    assert not gone, f"no longer public, so remove from this test: {gone}"


@pytest.mark.parametrize("readme", ["demo/README.md", "README.md"])
def test_every_notebook_is_listed(readme):
    text = (ROOT / readme).read_text(encoding="utf-8")
    unlisted = [p.name for p in DEMO.glob("*.ipynb") if p.name not in text]
    assert not unlisted, f"{readme} does not list {unlisted}"


def test_notebooks_are_committed_with_their_outputs():
    """The README promises notebooks readable on GitHub without running:
    every code cell that ran has an execution count."""
    for name, path in ((p.name, p) for p in DEMO.glob("*.ipynb")):
        nb = json.loads(path.read_text(encoding="utf-8"))
        unrun = [i for i, c in enumerate(nb["cells"])
                 if c["cell_type"] == "code" and "".join(c["source"]).strip()
                 and c.get("execution_count") is None]
        assert not unrun, f"{name}: code cells never run: {unrun}"


def test_outputs_carry_no_local_paths():
    """Committed outputs are published: no user folder or home directory
    in a warning or traceback (``tools/run_notebooks.py`` scrubs them)."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    from run_notebooks import LOCAL_PATH
    for path in DEMO.glob("*.ipynb"):
        nb = json.loads(path.read_text(encoding="utf-8"))
        outs = json.dumps([c.get("outputs", []) for c in nb["cells"]])
        found = LOCAL_PATH.findall(outs)
        assert not found, f"{path.name}: local paths in outputs: {found[:3]}"


def test_a_cell_id_names_one_cell_in_its_notebook():
    """The exercises' cells are found by id, here and by the curriculum
    (``curriculum/topics.toml``): an id on two cells would lead to either,
    and a dict keyed by id hides the second."""
    for path in sorted(DEMO.glob("*.ipynb")):
        ids = [c["id"] for c in json.loads(
            path.read_text(encoding="utf-8"))["cells"] if c.get("id")]
        twice = sorted({i for i in ids if ids.count(i) > 1})
        assert not twice, (path.name, twice)


def test_every_notebook_has_its_exercises():
    """#267. Each notebook has at least two exercises (the main tutorial
    seven), and each exercise is three cells: the question with its answer
    folded, the tiny log, and a collapsed cell that asserts the answer and
    was run (so a change that alters an answer fails the notebook run)."""
    for path in sorted(DEMO.glob("*.ipynb")):
        cells = {c.get("id"): c for c in json.loads(
            path.read_text(encoding="utf-8"))["cells"]}
        stems = sorted(i[:-2] for i in cells if str(i).startswith("ex-")
                       and str(i).endswith("-q"))
        wanted = 7 if path.name == "pm4py_ucm_tutorial.ipynb" else 2
        assert len(stems) >= wanted, (path.name, stems)
        for stem in stems:
            question = "".join(cells[stem + "-q"]["source"])
            assert "<details>" in question and "</details>" in question, stem
            assert cells[stem + "-setup"]["cell_type"] == "code", stem
            answer = cells[stem + "-answer"]
            assert answer["metadata"]["jupyter"]["source_hidden"] is True, stem
            assert "assert " in "".join(answer["source"]), stem
            assert answer["outputs"], f"{path.name} {stem}: not run"
