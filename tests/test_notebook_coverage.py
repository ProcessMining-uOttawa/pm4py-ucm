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
}

#: Public functions no notebook shows yet. Shrink this list; do not grow it
#: without a reason a reviewer would accept.
NOT_YET_DEMONSTRATED = {
    "convert_to_bpmn_xml": "write_bpmn is shown; this is its in-memory twin",
    "view_ucm": "opens a viewer window, which a committed notebook cannot show",
    "view_ucm_family": "opens a viewer window",
    "view_handover": "opens a viewer window",
    "write_bpmn_family": "write_ucm_family is shown; BPMN twin",
    "filter_log_by_variants": "not yet demonstrated",
    "filter_endpoints": "not yet demonstrated",
    "filter_trace_length": "not yet demonstrated",
    "filter_cases_with": "not yet demonstrated",
    "filter_cases_without": "not yet demonstrated",
    "wide_to_long": "not yet demonstrated (wide logs, docs/wide_logs.md)",
    "wide_layout": "not yet demonstrated (wide logs)",
    "wide_layout_from_dict": "not yet demonstrated (wide logs)",
    "resolve_variant_names": "not yet demonstrated",
    "prune_infrequent_paths": "not yet demonstrated",
    "performer_profile": "not yet demonstrated",
    "traverse_scenario": "traverse_all is shown; one-scenario form",
    "check_traversal": "not yet demonstrated",
    "required_max_hit_count": "not yet demonstrated",
    "validate_ucm": "not yet demonstrated",
    "check_ucm": "not yet demonstrated",
    "suggest_decomposition": "not yet demonstrated",
    "rank_partition_attributes": "suggest_splits is shown; the older ranker",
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
