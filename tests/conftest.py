"""Suite-wide pytest hooks.

The JavaScript dashboard engine is held to the Python one by tests that run
``node``; without it they skip, so on a developer's machine the suite still
runs. In CI a skip there would silently remove the only net between the two
engines (the rc3 review found goal texts that had already drifted), so
under ``CI`` a test skipped for want of node fails instead.
"""
import os

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if not (report.skipped and os.environ.get("CI")):
        return
    reason = str(report.longrepr[-1] if isinstance(report.longrepr, tuple)
                 else report.longrepr)
    if "node" in reason and "not available" in reason:
        report.outcome = "failed"
        report.longrepr = (f"{reason}\nIn CI the JavaScript engine tests "
                           "must run: install node (tests/conftest.py).")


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
