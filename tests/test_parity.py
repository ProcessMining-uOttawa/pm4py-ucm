"""The parity corpus (#265): each tiny project computed in several ways — the
V7 app, the bundle it saves reopened in a fresh app, the Python pipeline it
exports and the MCP server (#164) — must give the same filtered log, the same model and
the same dashboard figures.

Four external reviews of 0.10 found defects where these three drift apart
(case ids read differently, frozen prices, a setting lost on re-save). A
unit suite per implementation cannot hold them to one another; this does.
The fixtures and what is *meant* to differ are in ``tests/parity/corpus.py``.

Off by default (it starts the app twice per fixture, about three minutes
in all): set ``PM4PY_UCM_PARITY_TESTS=1``. CI runs it before a release
(``parity.yml``: by hand, on a pull request labelled ``parity``, and when
a release is published), as it does the Safari journeys. Needs Streamlit
and the app's requirements.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os

import pandas as pd
import pytest

pytest.importorskip("streamlit")
pytest.importorskip("pm4py")

pytestmark = pytest.mark.skipif(
    os.environ.get("PM4PY_UCM_PARITY_TESTS") != "1",
    reason="the parity corpus is off: set PM4PY_UCM_PARITY_TESTS=1")

from tests.parity import run  # noqa: E402
from tests.parity.corpus import FIXTURES  # noqa: E402


def _built():
    for make in FIXTURES:
        yield pytest.param(make, id=make.__name__.replace("_", "-"))


@pytest.fixture(scope="module", params=list(_built()))
def three(request, tmp_path_factory):
    """One fixture, computed the three ways (cached for the module)."""
    try:
        fx = request.param()
    except ImportError as exc:                      # an optional reader
        pytest.skip(f"needs {exc.name}")
    for package in fx.needs:
        if importlib.util.find_spec(package) is None:
            pytest.skip(f"needs {package}")
    from sessions import LogRef, ProjectDoc
    doc = ProjectDoc(LogRef("upload", fx.log_name, fx.log_kind, "",
                            list(fx.columns)), dict(fx.config))
    app = run.run_app(doc, fx.log_name, fx.log_bytes,
                      dashboards=fx.dashboards)
    resumed = run.resume(app.bundle, dashboards=fx.dashboards)
    script = run.run_script(
        app.config, app.extra["log_ref"], fx.log_bytes,
        tmp_path_factory.mktemp(fx.id), dashboards=fx.dashboards)
    return fx, app, resumed, script


def _values(df):
    """A log's values, without three differences that carry none: the
    resolution a timestamp column is stored at (seconds or microseconds,
    as its reader inferred), whether a text column is pandas' string type
    or plain objects, and the order of the CASES (a bundle's log is read
    back sorted by its pseudonyms). The order of the events inside a case
    is kept: that one is the process."""
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            zone = out[col].dt.tz is not None
            out[col] = out[col].astype(
                "datetime64[ns, UTC]" if zone else "datetime64[ns]")
        elif (pd.api.types.is_string_dtype(out[col])
              and not pd.api.types.is_object_dtype(out[col])):
            out[col] = out[col].astype(object)
    out = out.drop(columns=[c for c in ("@@index", "@@case_index")
                            if c in out.columns])
    return out.sort_values("case:concept:name", kind="stable").reset_index(
        drop=True)


def _same_log(a, b, what):
    pd.testing.assert_frame_equal(_values(a), _values(b), obj=what)


def _facts(payload):
    """A fact table's payload without what ``corpus.KNOWN`` lists."""
    from pm4py_ucm.algo.dashboards import BEHAVIOUR_ATTRIBUTE
    out = dict(payload)
    out["buffers"] = {k: v for k, v in payload["buffers"].items()
                      if k != "behaviour"}
    out["attributes"] = [a for a in payload["attributes"]
                         if a.get("name") != BEHAVIOUR_ATTRIBUTE]
    return out


# ---- the app against the exported pipeline ----------------------------------

def test_the_script_filters_the_log_as_the_app_does(three):
    _fx, app, _resumed, script = three
    _same_log(app.log, script.log, "app vs script")


def test_the_script_mines_the_model_the_app_shows(three):
    _fx, app, _resumed, script = three
    assert script.jucm == app.jucm


def test_the_script_fills_the_dashboards_as_the_app_does(three):
    fx, app, _resumed, script = three
    if not fx.dashboards:
        pytest.skip("no dashboard in this fixture")
    assert script.targets == app.targets
    assert app.targets, "the fixture's target was not checked"
    assert _facts(script.facts) == _facts(app.facts)
    assert app.facts["log"]["name"] == fx.log_name.rsplit(".", 1)[0]
    # The difference KNOWN names is still there: when it is aligned, its
    # entry goes.
    assert "behaviour" in app.facts["buffers"]
    assert "behaviour" not in script.facts["buffers"]


# ---- the app against the MCP server ------------------------------------------

@pytest.fixture(scope="module")
def server(three, tmp_path_factory):
    pytest.importorskip("mcp")
    fx, app, _resumed, _script = three
    return run.run_server(app.config, app.extra["log_ref"], fx.log_bytes,
                          tmp_path_factory.mktemp(f"{fx.id}-server"))


def test_the_server_filters_the_log_as_the_app_does(three, server):
    _same_log(three[1].log, server.log, "app vs server")
    assert not server.extra["opened"]["warnings"]


def test_the_server_mines_the_model_the_app_shows(three, server):
    assert run.strip_overlay(three[1].jucm) == run.strip_overlay(server.jucm)


# ---- the app against its own saved bundle, reopened --------------------------

def test_a_resumed_bundle_shows_the_same_log(three):
    _fx, app, resumed, _script = three
    _same_log(app.log, resumed.log, "app vs resumed")


def test_a_resumed_bundle_shows_the_same_model(three):
    _fx, app, resumed, _script = three
    assert resumed.jucm == app.jucm


def test_a_resumed_bundle_holds_the_same_settings(three):
    """An immediate re-save: every setting comes back, except those the
    fixture says are meant to differ (each with its reason)."""
    fx, app, resumed, _script = three
    different = sorted(k for k in set(app.config) | set(resumed.config)
                       if app.config.get(k) != resumed.config.get(k))
    assert different == sorted(fx.differs), {
        k: (app.config.get(k), resumed.config.get(k)) for k in different
        if k not in fx.differs}
    # Meant to differ is not free to be anything: each has the value the
    # bundle is meant to hold.
    for key in different:
        _meant_value(key, app.config.get(key), resumed.config.get(key), fx)


_CANON = ["case:concept:name", "concept:name", "time:timestamp"]


def _meant_value(key, before, after, fx):
    """What a setting that is meant to differ in a pseudonymised bundle
    must be there. A setting with no rule here fails: write its rule."""
    if key == "filter_spec":
        # Only the privacy step goes; every other filter is kept as it was.
        assert after == [p for p in before if p[0] != "pseudonymise"], after
    elif key == "csv_columns":
        # The bundle's log is in the standard column names.
        assert list(after[:3]) == _CANON, after
        assert after[3] == ("org:role" if before[3] else ""), after
        assert after[4] == ("org:resource" if before[4] else ""), after
        had_start = len(before) > 6 and before[6]
        assert (len(after) > 6 and after[6] == "start_timestamp") == bool(
            had_start), after
    elif key == "cost_model":
        # The same rates, on pseudonyms, with the prices frozen in the log.
        assert after["priced_in_log"] is True, after
        assert [r[2:] for r in after["rows"]] == [
            r[2:] for r in before["rows"]], after["rows"]
        text = json.dumps(after)
        assert not [s for s in fx.secrets if s in text], after["rows"]
    else:
        raise AssertionError(
            f"{key} is meant to differ in {fx.id} but has no rule saying "
            "what it must be: add one to _meant_value")


def test_the_dashboards_survive_the_bundle(three):
    fx, app, resumed, _script = three
    if not fx.dashboards:
        pytest.skip("no dashboard in this fixture")
    assert resumed.targets == app.targets
    assert _facts(resumed.facts) == _facts(app.facts)


# ---- what leaves -------------------------------------------------------------

def test_the_bundle_holds_no_original_value(three):
    """With the privacy step on, nothing the fixture calls a secret is in
    the bundle: not in its log, not in its project."""
    fx, app, resumed, _script = three
    if not fx.secrets:
        pytest.skip("nothing is pseudonymised in this fixture")
    import zipfile
    with zipfile.ZipFile(io.BytesIO(app.bundle)) as zf:
        text = "\n".join(zf.read(n).decode("utf-8", "replace")
                         for n in zf.namelist())
    found = [s for s in fx.secrets if s in text]
    assert not found, found
    assert resumed.extra["bundle_log_name"].endswith("-pseudonymised.csv")


def test_the_filtered_log_holds_no_original_value(three):
    """What the XES and CSV export are written from, in the app and in the
    exported script: no value the fixture calls a secret, in any column
    (a case id once left under its source column's name)."""
    fx, app, _resumed, script = three
    if not fx.secrets:
        pytest.skip("nothing is pseudonymised in this fixture")
    for name, log in (("app", app.log), ("script", script.log)):
        text = log.to_csv(index=False)
        found = [s for s in fx.secrets if s in text]
        assert not found, (name, found, list(log.columns))


def test_a_setting_meant_to_differ_must_still_hold_its_value():
    """The rule behind ``differs``: naming a setting there does not let it
    be anything (a variant filter that came back as another range passed
    before)."""
    from types import SimpleNamespace
    fx = SimpleNamespace(id="probe", secrets=())
    before = [["pseudonymise", [["cases", True]]], ["variant_ranks", [1, 1]]]
    _meant_value("filter_spec", before, [["variant_ranks", [1, 1]]], fx)
    with pytest.raises(AssertionError):
        _meant_value("filter_spec", before, [["variant_ranks", [24, 25]]], fx)
    with pytest.raises(AssertionError, match="no rule"):
        _meant_value("currency", "CAD", "EUR", fx)


def test_the_script_holds_only_what_it_is_meant_to(three):
    """The exported pipeline is for whoever holds the original log. It
    names a person only where the fixture says why."""
    fx, _app, _resumed, script = three
    people = [s for s in fx.secrets if s in ("River", "Sam")]
    for name in people:
        if name in fx.script_holds:
            assert name in script.source, name
        else:
            assert name not in script.source, name


# ---- a comparison made by the MCP server, reopened in the app ----------------

def test_a_comparison_of_the_server_reopens_in_the_app(tmp_path):
    """The pair, its cases and its costs are what the assistant was told."""
    pytest.importorskip("mcp")
    from sessions.io import load

    from tests.test_mcp_first_release import _claims, ok, session
    pd.DataFrame(_claims()).to_csv(tmp_path / "claims.csv", index=False)

    async def steps(call, _client):
        p = ok(await call("open_log", path="claims.csv"))["project"]
        scn = ok(await call("synthesize_scenarios", project=p))
        cmp = ok(await call("compare_scenarios", result=scn["result"],
                            scenario_a="v2", scenario_b="v1"))
        return cmp, ok(await call("save_project", result=cmp["result"],
                                  include_log=True))
    cmp, saved = session(tmp_path, steps)
    from pathlib import Path
    doc, (name, data) = load(Path(saved["files"][0]).read_bytes())
    out = run.run_app(doc, name, data, save=False, click="run_synth",
                      state={"_view_tab::Scenarios": "Simulation"})
    for side in "ab":
        assert out.extra[f"sim_{side}"] == cmp[side]["name"]
        shown = out.extra["metrics"][
            f"{side.upper()} · {cmp[side]['cases']:,} cases"]
        assert float(shown.strip("$ ").replace(",", "")) == pytest.approx(
            cmp[side]["cost_per_case"], abs=1)


# ---- what is stated about the process, across the two interfaces -------------

def test_what_the_server_was_told_survives_the_app_and_back(tmp_path):
    """#383: a project saved by the MCP server keeps its target, its
    dependencies and its route rules when the web app opens it and saves it
    again, and the server reads them back from the app's file."""
    pytest.importorskip("mcp")
    from sessions.io import load

    from tests.test_mcp_first_release import ok, session
    from tests.test_mcp_improve import NEEDS, RULES, TARGET
    rows, t0 = [], pd.Timestamp("2026-01-05")
    for i in range(40):
        for act, s, e in (("File", 0, .1), ("Verify", .1, 3 + i % 3),
                          ("Authorize", .2, 4), ("Fund", 6, 6.1)):
            at = t0 + pd.Timedelta(days=i)
            rows.append({"case": f"request-{i:03}", "activity": act,
                         "start": at + pd.Timedelta(days=s),
                         "end": at + pd.Timedelta(days=e)})
    pd.DataFrame(rows).to_csv(tmp_path / "log.csv", index=False)
    stated = {"target": TARGET, "dependencies": NEEDS, "route_rules": RULES}

    async def steps(call, _client):
        p = ok(await call("open_log", path="log.csv"))["project"]
        ok(await call("update_settings", project=p, changes=stated))
        told = ok(await call("get_settings", project=p))["settings"]
        return told, ok(await call("save_project", project=p,
                                   include_log=True))
    told, saved = session(tmp_path, steps)
    from pathlib import Path
    doc, (name, data) = load(Path(saved["files"][0]).read_bytes())
    stored = {k: doc.config[k] for k in stated}
    assert all(stored.values()), stored
    # The app opens it, mines the model and saves it again.
    app = run.run_app(doc, name, data)
    assert {k: app.config[k] for k in stated} == stored
    again, _log = load(app.bundle)
    assert {k: again.config[k] for k in stated} == stored
    reopened = "from-app" + "".join(Path(saved["files"][0]).suffixes)
    (tmp_path / reopened).write_bytes(app.bundle)

    async def back(call, _client):
        p = ok(await call("open_project", path=reopened))
        return ok(await call("get_settings", project=p["project"]))["settings"]
    read = session(tmp_path, back)
    assert {k: read[k] for k in stated} == {k: told[k] for k in stated}
    assert all(read[k] for k in stated)
