# ruff: noqa: F811 - fixtures of the other file
"""``estimate_change`` through the SDK's client: the worked case of
``docs/mcp_server.md`` §5, and what a project keeps of it."""
import json

import pandas as pd
import pytest

pytest.importorskip("pm4py")

from tests.test_mcp_first_release import ok  # noqa: E402
from tests.test_mcp_server import (  # noqa: E402,F401
    needs_sdk, session, stock_miner, workdir)

pytestmark = needs_sdk
DAY = 86400.0
NEEDS = {"confirmed_by": "process owner", "steps": [
    {"activity": "Fund", "waits_for": ["Verify", "Authorize"]},
    {"activity": "Authorize", "waits_for": ["File"]},
    {"activity": "Verify", "waits_for": ["File"]}]}
FASTER = [{"faster": {"activity": "Verify", "hours_less": 48}}]


@pytest.fixture
def hundred(tmp_path):
    rows = []
    for i, a in enumerate([4] * 40 + [8] * 35 + [5] * 25):
        t0 = pd.Timestamp("2026-01-05", tz="UTC") + pd.Timedelta(hours=i)
        for act, s, e in (("File", 0, 0), ("Verify", 0, 6),
                          ("Authorize", 0, a), ("Fund", max(6, a), max(6, a))):
            rows.append({"Case": f"SECRET-{i}", "Activity": act,
                         "Start": t0 + pd.Timedelta(days=s),
                         "End": t0 + pd.Timedelta(days=e)})
    pd.DataFrame(rows).to_csv(tmp_path / "log.csv", index=False)
    return tmp_path


def test_bounds_then_the_table_once_confirmed(hundred):
    async def steps(call, _client):
        p = ok(await call("open_log", path="log.csv"))["project"]
        ok(await call("update_settings", project=p, changes={
            "target": {"hours": 120, "final_activities": ["Fund"]}}))
        r = ok(await call("synthesize_scenarios", project=p))["result"]
        loose = ok(await call("estimate_change", source=r, changes=FASTER))
        ok(await call("update_settings", project=p,
                      changes={"dependencies": {**NEEDS,
                                                "confirmed_by": ""}}))
        proposed = ok(await call("estimate_change", source=r, changes=FASTER))
        kept = ok(await call("update_settings", project=p,
                             changes={"dependencies": NEEDS}))
        # The earlier result is used with what was confirmed since.
        firm = ok(await call("estimate_change", source=r, changes=FASTER))
        both = ok(await call("estimate_change", source=p, changes=FASTER + [
            {"faster": {"activity": "Authorize", "hours_less": 48}}]))
        out = ok(await call("save_project", project=p, include_log=True))
        again = ok(await call("open_project", path=out["files"][0]))
        # Another clock or filter: the result keeps its own statements.
        ok(await call("update_settings", project=p, changes={
            "filter_spec": {"length_range": [1, 50]}}))
        old = ok(await call("estimate_change", source=r, changes=FASTER))
        return loose, proposed, kept, firm, both, again, old
    loose, proposed, kept, firm, both, again, old = session(hundred, steps)
    for bounds in (loose, proposed, old):
        assert bounds["kind"] == "bounds"
        assert bounds["saved_at_the_end_seconds"] == {
            "least": 0, "most": 105 * DAY}
        assert bounds["late_to_on_time"] == {"least": 0, "most": 65}
    ask = {t["activity"]: set(t["proposed"]) for t in loose["to_confirm"]}
    assert ask["Fund"] == {"Verify", "Authorize"}
    assert "to_confirm" in loose["reading"]
    assert kept["settings"]["dependencies"] == NEEDS
    assert again["settings"]["dependencies"] == NEEDS
    assert firm["kind"] == "estimate" and not firm["to_confirm"]
    assert firm["saved_at_the_steps_seconds"] == 200 * DAY
    assert firm["saved_at_the_end_seconds"] == {"least": 105 * DAY,
                                                "most": 105 * DAY}
    assert firm["late_to_on_time"] == {"least": 65, "most": 65}
    assert firm["outcomes"] == {"becomes_on_time": 65, "no_gain": 35}
    assert firm["example_that_gains"]["cases_so"] > 0
    lost = firm["example_that_does_not"]
    assert (lost["step"], lost["waits_for"]) == ("Fund", "Authorize")
    assert lost["median_saved_at_the_end_seconds"] == 0
    assert both["saved_at_the_end_seconds"]["least"] == 200 * DAY
    assert both["outcomes"] == {"becomes_on_time": 65, "gains_still_late": 35}
    assert "SECRET" not in json.dumps([loose, firm, both])


def test_no_case_evaluated_and_no_price_are_not_zeros(hundred):
    log = pd.read_csv(hundred / "log.csv")
    log["Cost"] = 5.0
    log.loc[log["Activity"].eq("Verify") & log["Case"].eq("SECRET-3"),
            "Cost"] = None
    log.to_csv(hundred / "log.csv", index=False)

    async def steps(call, _client):
        p = ok(await call("open_log", path="log.csv"))["project"]
        ok(await call("update_settings", project=p, changes={
            "cost_columns": ["Cost"], "dependencies": NEEDS}))
        drop = [{"limit": {"activities": ["Verify"], "at_most_times": 0}}]
        cost = ok(await call("estimate_change", source=p, changes=drop))
        ok(await call("update_settings", project=p, changes={
            "target": {"hours": 120, "final_activities": ["Fund"]}}))
        none = [ok(await call("estimate_change", source=p, changes=[
            {"limit": {"activities": ["Fund"], "at_most_times": 0}}]))]
        ok(await call("update_settings", project=p, changes={
            "target": {"hours": 120, "final_activities": ["File"]}}))
        none.append(ok(await call("estimate_change", source=p,
                                  changes=FASTER)))
        return cost, none
    cost, (removed, open_) = session(hundred, steps)
    assert (cost["executions_removed"], cost["cost_saved"]) == (100, None)
    assert "1 of the 100" in cost["reading"] and "495" in cost["reading"]
    assert removed["cases_not_evaluated"] == {"endpoint_removed": 100}
    assert "what would then end" in removed["reading"]
    assert open_["cases_not_evaluated"] == {"unfinished": 100}
    for got in (removed, open_):
        assert got["kind"] == "not_evaluated" and got["cost_saved"] is None
        for key in ("late_before", "late_to_on_time",
                    "saved_at_the_steps_seconds", "saved_at_the_end_seconds"):
            assert got[key] is None, key
        assert "says nothing" in got["reading"]


def test_an_unknown_start_a_circle_and_a_cap_passed_are_told(tmp_path):
    """Three logs of one kind of case each, ten times."""
    def write(name, events):
        t0 = pd.Timestamp("2026-01-05", tz="UTC")
        pd.DataFrame([
            {"Case": i, "Activity": a, "End": t0 + pd.Timedelta(days=i + e),
             "Start": None if s is None else t0 + pd.Timedelta(days=i + s)}
            for i in range(10) for a, s, e in events]).to_csv(
                tmp_path / name, index=False)
    write("start.csv", [("A", None, 2), ("B", 2, 6), ("F", 6, 7)])
    write("tie.csv", [("A", 0, 4), ("X", 4, 4), ("Y", 4, 4)])
    write("cap.csv", [("A", 0, 4), ("B", 6, 7)])

    def needs(**of):
        return {"confirmed_by": "owner", "steps": [
            {"activity": a, "waits_for": list(b)} for a, b in of.items()]}

    def faster(a):
        return {"faster": {"activity": a, "hours_less": 48}}

    async def steps(call, _client):
        async def ask(log, target, deps, *changes):
            p = ok(await call("open_log", path=log))["project"]
            ok(await call("update_settings", project=p, changes={
                "target": target, "dependencies": deps}))
            return ok(await call("estimate_change", source=p,
                                 changes=list(changes)))
        said = {"hours": 96}
        chain = needs(B="A", F="B")
        return [await ask("start.csv", said, chain, faster("B")),
                await ask("start.csv", {**said, "starts_when_recorded": True},
                          chain, faster("B")),
                await ask("tie.csv", said, needs(X="AY", Y="X"), faster("A")),
                await ask("cap.csv", said, needs(A="", B=""), faster("A"),
                          {"wait": {"from_activity": "A", "to_activity": "B",
                                    "at_most_hours": 48}})]
    lost, recorded, tie, cap = session(tmp_path, steps)
    assert lost["kind"] == "bounds" and lost["cases_without_a_start"] == 10
    assert lost["late_to_on_time"] == {"least": 0, "most": 10}
    assert lost["saved_at_the_end_seconds"] == {"least": 20 * DAY,
                                                "most": 20 * DAY}
    assert "starts_when_recorded" in lost["reading"]
    assert "to_confirm" not in lost["reading"]
    assert recorded["kind"] == "estimate"
    assert recorded["late_to_on_time"] == {"least": 10, "most": 10}
    assert tie["kind"] == "not_evaluated"
    assert tie["cases_not_evaluated"] == {"circular": 10}
    assert "X, Y" in tie["reading"] and "comes first" in tie["reading"]
    assert cap["cases_over_a_cap"] == 10 and "longer than" in cap["reading"]


def test_what_is_wrong_is_said(hundred):
    async def steps(call, _client):
        p = ok(await call("open_log", path="log.csv"))["project"]
        bad = [await call("estimate_change", source=p, changes=c) for c in (
            [{"faster": {"activity": "Nope", "hours_less": 1}}],
            [{"faster": {"activity": "Fund"}}], [{}], [])]
        bad += [await call("update_settings", project=p, changes=c) for c in (
            {"target": {}},
            {"dependencies": {"steps": [{"activity": "Nope",
                                         "waits_for": []}]}},
            {"dependencies": {"steps": [{"activity": "Fund",
                                         "waits_for": []}] * 2}})]
        none = ok(await call("estimate_change", source=p, changes=[
            {"wait": {"from_activity": "Verify", "to_activity": "Fund",
                      "at_most_hours": 500}}]))
        return bad, none
    bad, none = session(hundred, steps)
    assert all(b[0] for b in bad)
    assert "Nope" in bad[0][2] and "twice" in bad[-1][2]
    # Nothing to find, nothing found.
    assert none["cases_the_change_does_not_touch"] == 100
    assert none["saved_at_the_end_seconds"] == {"least": 0, "most": 0}
    assert none["kind"] == "estimate" and none["outcomes"] == {"no_gain": 100}


def test_a_shared_bundle_does_not_say_who_confirmed():
    from pm4py_ucm.project import privacy
    from pm4py_ucm.project.bundle import read_bundle
    from pm4py_ucm.project.io import loads
    from pm4py_ucm.project.schema import LogRef, ProjectDoc
    from pm4py_ucm.util.privacy import pseudonymise
    log = pd.DataFrame({
        "case:concept:name": ["1", "1"], "concept:name": ["A", "B"],
        "time:timestamp": pd.to_datetime(["2026-01-01", "2026-01-02"],
                                         utc=True), "org:resource": "ann"})
    protected, mapping = pseudonymise(log, cases=True, resources=True)
    doc = ProjectDoc(LogRef("upload", "l.xes", "xes", "h"), {
        "dependencies": {"confirmed_by": "Ann Smith",
                         "rows": [["B", ["A"], None]]},
        "route_rules": {"rules": [
            {"name": "order", "status": "required", "activities": ["A", "B"],
             "reason": "Ann Smith asked", "decided_by": "Ann Smith"},
            {"name": "idea", "status": "forbidden", "activities": ["B"]}]},
        "filter_spec": [["pseudonymise", [["cases", True],
                                          ["resources", True]]]]})
    project = loads(read_bundle(privacy.pseudonymised_bundle(
        doc, protected, mapping, "l.xes"))[0])
    kept = project.config["dependencies"]
    assert kept["rows"] == [["B", ["A"], None]]
    assert kept["confirmed_by"] and "Ann" not in kept["confirmed_by"]
    order, idea = project.config["route_rules"]["rules"]
    assert order["activities"] == ["A", "B"] and order["decided_by"]
    assert "Ann" not in str(order) and not idea["decided_by"]
