"""The probe of the installed package (``tools/installed_probe.py``, #383)
and the count of the parity corpus (``tests/conftest.py``): what makes CI
fail when the package, or the corpus, is not whole."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("pm4py")

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("extra", ["none", "pm4py", "mcp"])
def test_the_probe_passes_on_the_checkout(extra):
    """Each check, with the packages that the extra leaves out made
    impossible to import."""
    if extra == "mcp":
        pytest.importorskip("mcp")
    done = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "installed_probe.py"),
         "--pretend", extra], cwd=ROOT, capture_output=True, text=True,
        timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip().splitlines()[-1].startswith("ok: ")


def test_the_probe_refuses_an_environment_that_has_more():
    """Without ``--pretend``, here, pandas can be imported: this is not
    the environment of a package without extras."""
    done = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "installed_probe.py"), "none"],
        cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert done.returncode != 0
    assert "can be imported" in done.stderr


def test_the_mcp_check_builds_the_server():
    """A wheel without ``pm4py_ucm.mcp.improve`` imports the server and
    cannot build it: the check has to build it."""
    pytest.importorskip("mcp")
    code = (
        "import sys\n"
        "class Gone:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name == 'pm4py_ucm.mcp.improve':\n"
        "            raise ModuleNotFoundError(name, name=name)\n"
        "sys.meta_path.insert(0, Gone())\n"
        f"sys.path.insert(0, {str(ROOT / 'tools')!r})\n"
        "import installed_probe\n"
        "sys.exit(installed_probe.main(['--pretend', 'mcp']))\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode != 0
    assert "improve" in done.stderr
    assert "ok: " not in done.stdout


def test_ci_runs_the_tests_that_need_both_interfaces():
    text = (ROOT / ".github" / "workflows" / "tests.yml").read_text("utf-8")
    assert "-k the_web_app_and_the_server" in text
    assert 'grep -q "2 passed"' in text
    names = (ROOT / "tests" / "test_case_attributes.py").read_text("utf-8")
    assert names.count("def test_the_web_app_and_the_server") == 2


def test_ci_checks_the_wheel_with_each_extra():
    text = (ROOT / ".github" / "workflows" / "tests.yml").read_text("utf-8")
    assert "for extra in none pm4py mcp; do" in text
    assert 'installed_probe.py "$extra"' in text
    assert "python -m build --wheel" in text


def test_a_parity_corpus_that_lost_tests_is_told():
    from tests.conftest import PARITY_SKIPS, parity_verdict
    from tests.parity.corpus import EXPECTED
    assert parity_verdict(*EXPECTED, EXPECTED) == ""
    for passed, skipped in ((0, 0), (EXPECTED[0] - 1, EXPECTED[1]),
                            (EXPECTED[0], EXPECTED[1] + 1)):
        said = parity_verdict(passed, skipped, EXPECTED)
        assert f"ran {passed} tests" in said and "EXPECTED" in said
    # The skips that are part of the corpus are those its tests give.
    source = (ROOT / "tests" / "test_parity.py").read_text("utf-8")
    for reason in PARITY_SKIPS:
        assert f'pytest.skip("{reason}")' in source


def test_the_parity_workflow_requires_the_corpus():
    text = (ROOT / ".github" / "workflows" / "parity.yml").read_text("utf-8")
    assert 'PM4PY_UCM_REQUIRE_PARITY: "1"' in text
    assert 'PM4PY_UCM_PARITY_TESTS: "1"' in text
