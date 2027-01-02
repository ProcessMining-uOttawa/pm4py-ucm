"""Suite-wide pytest hooks.

The JavaScript dashboard engine is held to the Python one by tests that run
``node``; without it they skip, so on a developer's machine the suite still
runs. In CI a skip there would silently remove the only net between the two
engines (the rc3 review found goal texts that had already drifted), so
under ``CI`` a test skipped for want of node fails instead.

The parity corpus (``tests/test_parity.py``) is off by default and skips
what a fixture does not have. Where it is meant to run
(``PM4PY_UCM_REQUIRE_PARITY=1``, which ``parity.yml`` sets), a corpus that
was skipped, or that lost tests, would pass all the same (#383): the run
fails there unless as many of its tests passed and were skipped as
``tests/parity/corpus.py`` records (``EXPECTED``), and any other skip of
one of its tests is a failure.
"""
import os

import pytest

#: Skips of the parity corpus that are part of it: a fixture without that
#: feature. Anything else (a missing package, the corpus switched off) is
#: not, where the corpus is required.
PARITY_SKIPS = ("no dashboard in this fixture",
                "nothing is pseudonymised in this fixture")
_parity = {"passed": 0, "skipped": 0}


def parity_required() -> bool:
    return os.environ.get("PM4PY_UCM_REQUIRE_PARITY") == "1"


def parity_verdict(passed: int, skipped: int, expected) -> str:
    """Why these counts are not those of the whole corpus; empty if they
    are."""
    if (passed, skipped) == tuple(expected):
        return ""
    return (f"The parity corpus is required here and ran {passed} tests "
            f"({skipped} skipped for a feature their fixture lacks); it has "
            f"{expected[0]} ({expected[1]} skipped). Was it switched off, "
            "or is a package missing? If tests were added or removed on "
            "purpose, record the new numbers in tests/parity/corpus.py "
            "(EXPECTED).")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if "test_parity.py" in item.nodeid:
        reason = str(report.longrepr[-1] if isinstance(
            report.longrepr, tuple) else report.longrepr)
        if report.skipped and parity_required() and not any(
                known in reason for known in PARITY_SKIPS):
            report.outcome = "failed"
            report.longrepr = (f"{reason}\nThe parity corpus is required "
                               "here: this test must run "
                               "(tests/conftest.py).")
        elif report.skipped:
            _parity["skipped"] += 1
        elif report.passed and report.when == "call":
            _parity["passed"] += 1
    if not (report.skipped and os.environ.get("CI")):
        return
    reason = str(report.longrepr[-1] if isinstance(report.longrepr, tuple)
                 else report.longrepr)
    if "node" in reason and "not available" in reason:
        report.outcome = "failed"
        report.longrepr = (f"{reason}\nIn CI the JavaScript engine tests "
                           "must run: install node (tests/conftest.py).")


def pytest_sessionfinish(session, exitstatus):
    if not parity_required():
        return
    from tests.parity.corpus import EXPECTED
    problem = parity_verdict(_parity["passed"], _parity["skipped"], EXPECTED)
    if problem:
        print("\n" + problem)
        session.exitstatus = 1


@pytest.fixture(scope="session")
def claims_xes(tmp_path_factory):
    """The bundled claims log (``demo/ClaimsPaymentLog.zip``), extracted
    once per run into a temporary directory: a test that needs it does
    not depend on another having unzipped it into ``demo/`` first."""
    import zipfile
    from pathlib import Path
    zf = Path(__file__).resolve().parent.parent / "demo" / "ClaimsPaymentLog.zip"
    if not zf.is_file():
        pytest.skip("demo/ClaimsPaymentLog.zip is not present")
    out = tmp_path_factory.mktemp("claims")
    with zipfile.ZipFile(zf) as z:
        z.extract("ClaimsPaymentLog.xes", out)
    return out / "ClaimsPaymentLog.xes"
