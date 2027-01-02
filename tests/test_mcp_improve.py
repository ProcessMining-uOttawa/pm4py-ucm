# ruff: noqa: F811 - fixtures of the other file
"""The tools about improving a process through the SDK's client: choosing a
change, before and after a date, automation, workload and a redesign."""
import json
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("pm4py")

import pm4py_ucm  # noqa: E402
from tests.test_mcp_first_release import ok  # noqa: E402
from tests.test_mcp_server import (  # noqa: E402,F401
    needs_sdk, session, stock_miner, workdir)

pytestmark = needs_sdk
DAY = 86400.0
NEEDS = {"confirmed_by": "process owner", "steps": [
    {"activity": "Fund", "waits_for": ["Verify", "Authorize"]},
    {"activity": "Authorize", "waits_for": ["File"]},
    {"activity": "Verify", "waits_for": ["File"]}]}
TARGET = {"hours": 24 * 5.5, "final_activities": ["Fund"]}
VERIFY = {"faster": {"activity": "Verify", "hours_less": 48}}
AUTHORIZE = {"faster": {"activity": "Authorize", "hours_less": 48}}


@pytest.fixture
def folder(tmp_path):
    """A hundred requests, one a day: File, then Verify (6 days; 3 from the
    51st on) and Authorize in parallel, then Fund."""
    rows, t0 = [], pd.Timestamp("2026-01-05")
    for i in range(100):
        verify, authorize = 6 if i < 50 else 3, (4, 8, 5)[i % 3]
        end = max(verify, authorize)
        for act, s, e, who in (
                ("File", 0, .1, "Alice Martin"), ("Verify", .1, verify, "Bo"),
                ("Authorize", .2, authorize, "Cy"),
                ("Fund", end, end + .1, "Alice Martin")):
            at = t0 + pd.Timedelta(days=i)
            rows.append({"case": f"request-{i:03}", "activity": act,
                         "start": at + pd.Timedelta(days=s),
                         "end": at + pd.Timedelta(days=e), "resource": who})
    pd.DataFrame(rows).to_csv(tmp_path / "log.csv", index=False)
    return tmp_path


async def opened(call, **settings):
    p = ok(await call("open_log", path="log.csv"))["project"]
    if settings:
        ok(await call("update_settings", project=p, changes=settings))
    return p


def test_the_choice_is_open_until_what_decides_is_confirmed(folder):
    proposals = [{"name": "Verify faster", "changes": [VERIFY]},
                 {"name": "Authorize faster", "changes": [AUTHORIZE]}]

    async def steps(call, _client):
        p = await opened(call, target=TARGET)
        r = ok(await call("synthesize_scenarios", project=p))["result"]
        loose = ok(await call("compare_changes", source=r,
                              proposals=proposals))
        ok(await call("update_settings", project=p,
                      changes={"dependencies": NEEDS}))
        firm = ok(await call("compare_changes", source=r,
                             proposals=proposals))
        late = ok(await call("compare_changes", source=p, proposals=proposals,
                             group={"started_from": "2026-02-24"}))
        one = ok(await call("estimate_change", source=p, changes=[VERIFY],
                            group={"started_from": "2026-02-24"}))
        hot = ok(await call("find_hotspots", source=p))
        return loose, firm, late, one, hot
    loose, firm, late, one, hot = session(folder, steps)
    assert not loose["ahead"] and "do not name a best one" in loose["reading"]
    assert loose["if_the_model_is_right"] and loose["to_confirm"]
    assert [o["proposal"] for o in firm["outcomes"]] == [
        "Verify faster", "Authorize faster", "all together"]
    assert firm["cases_compared"] == 100 and firm["compared_on"] == "on_time"
    assert not firm["if_the_model_is_right"] and firm["ahead"]
    for o in firm["outcomes"]:
        assert o["late_to_on_time"]["least"] == o["late_to_on_time"]["most"]
    # From the 51st request on, Verify never holds the end.
    assert late["cases"] == 50 and late["cases_considered"].startswith("start")
    assert late["outcomes"][0]["saved_at_the_end_seconds"]["most"] == 0
    assert one["cases_evaluated"] == 50 and one["outcomes"] == {"no_gain": 50}
    assert hot["late"]["late"] == firm["late_before"]
    assert sum(p["cases"] for p in hot["late"]["places"]) == \
        hot["late"]["late"]


def test_the_picture_needs_confirmed_statements(folder):
    async def steps(call, _client):
        p = await opened(call)
        early = await call("export_change_picture", source=p,
                           changes=[VERIFY])
        ok(await call("update_settings", project=p,
                      changes={"dependencies": NEEDS}))
        return early, ok(await call("export_change_picture", source=p,
                                    changes=[VERIFY]))
    early, got = session(folder, steps)
    assert early[0] and "Confirm" in early[2]
    svg = Path(got["files"][0]).read_text(encoding="utf-8")
    assert got["case_that_gains"]["after_seconds"] < \
        got["case_that_gains"]["before_seconds"]
    assert got["case_that_does_not"]["waits_for"] == "Authorize"
    for name in ("request-", "Alice", "2026"):
        assert name not in svg + json.dumps(got)


def test_before_and_after_a_date(folder):
    async def steps(call, _client):
        p = await opened(call, target=TARGET)
        got = ok(await call("compare_periods", source=p,
                            change_date="2026-02-24"))
        wrong = await call("compare_periods", source=p, change_date="soon")
        none = await call("compare_periods", source=p,
                          change_date="2020-01-01")
        return got, wrong, none
    got, wrong, none = session(folder, steps)
    assert got["before"]["cases"] == got["after"]["cases"] == 50
    assert [(s["what"], s["place"], s["verdict"]) for s in
            got["what_changed"]][0] == ("work", "Verify", "shorter")
    # Two halves of 25 cases say nothing.
    assert got["before_the_date"] == "cannot_be_judged"
    assert "not the effect" in got["reading"]
    assert wrong[0] and "not a date" in wrong[2]
    assert none[0] and "no case" in none[2]


def test_automation_and_workload_give_no_score(folder):
    async def steps(call, _client):
        p = await opened(call)
        return (ok(await call("screen_automation", source=p)),
                ok(await call("analyse_workload", source=p)),
                ok(await call("analyse_workload", source=p, by="activity",
                              every="month")),
                await call("analyse_workload", source=p,
                           by="case:concept:name"))
    auto, work, steps_, ids = session(folder, steps)
    assert auto["activities"][0]["activity"] in ("Verify", "Authorize")
    assert auto["to_ask"] and "score" not in json.dumps(auto)
    assert {r["name"] for r in work["rows"]} == {
        "Alice Martin", "Bo", "Cy"}
    for r in work["rows"]:
        assert len(r["arrived"]) == len(work["periods"])
        assert sum(r["arrived"]) == sum(r["ended"]) == r["pieces_of_work"]
    assert steps_["every"] == "month" and len(steps_["periods"]) == 4
    assert ids[0]
    said = json.dumps([auto, work, steps_])
    assert "request-" not in said


def test_work_without_a_start_is_said_to_be_unknown(folder):
    """One Verify loses its start: its work is in no total, and it counts
    as waiting until its end."""
    log = pd.read_csv(folder / "log.csv")
    lost = log.index[log["activity"] == "Verify"][0]
    log.loc[lost, "start"] = None
    log.to_csv(folder / "log.csv", index=False)

    async def steps(call, _client):
        p = await opened(call)
        return (ok(await call("screen_automation", source=p)),
                ok(await call("analyse_workload", source=p, by="activity",
                              every="day")))
    auto, work = session(folder, steps)
    verify, = [r for r in auto["activities"] if r["activity"] == "Verify"]
    assert auto["executions_without_start"] == 1
    assert (verify["executions"], verify["timed_executions"]) == (100, 99)
    # The 99 timed ones: 49 of 5.9 days and 50 of 2.9.
    assert verify["work_seconds"] == pytest.approx(
        (49 * 5.9 + 50 * 2.9) * DAY)
    assert "no start time" in auto["reading"]
    assert "recorded work" in auto["reading"]
    by = {r["activity"]: r for r in auto["activities"]}
    # Verify's own missing work can only raise its share, which speaks for
    # already. It could lower that of Authorize (55 %) or of File (1 %)
    # below their limit: not judged.
    assert "effort" in by["Verify"]["speaks_for"]
    assert "effort" in by["Authorize"]["cannot_be_judged"]
    assert "effort" in by["File"]["cannot_be_judged"]
    row, = [r for r in work["rows"] if r["name"] == "Verify"]
    assert row["start_unknown"] == 1
    assert max(row["waiting_with_start_unknown"]) == 1
    assert "start_unknown" in work["reading"]
    others = [r for r in work["rows"] if r["name"] != "Verify"]
    assert all(r["start_unknown"] == 0
               and r["waiting_with_start_unknown"] is None for r in others)


def test_a_peak_says_how_much_of_it_has_no_start():
    """132 days, of which the last 120 are listed. The three peaks are the
    first three days, each with two pieces of work waiting, one of them
    without a start: the listed periods cannot say so, the peaks do."""
    from pm4py_ucm.mcp.improve import _workload
    from tests.test_improvement_api_more import log_of
    rows = []
    for d in range(132):
        rows += [(f"c{d}", "A", d * DAY, d * DAY + 60),
                 (f"c{d}", "X", d * DAY + 120, d * DAY + 180)]
    for d in range(3):
        half = (d + 0.5) * DAY
        rows += [(f"u{d}", "A", half, half + 60),
                 (f"u{d}", "X", None, half + DAY),
                 (f"w{d}", "A", half, half + 60),
                 (f"w{d}", "X", half + DAY - 60, half + DAY)]
    got = pm4py_ucm.analyse_workload(log_of(rows), by=None, every="day")
    answer = _workload("log", got, 5, "UTC",
                       {"clock": "wall", "business_calendar": None})
    row, = [r for r in answer.rows if r.name == "X"]
    assert answer.earlier_periods_not_shown >= 12
    assert [p.begins for p in row.most_waiting] == [
        "2026-01-05", "2026-01-06", "2026-01-07"]
    assert [(p.waiting, p.waiting_with_start_unknown)
            for p in row.most_waiting] == [(2, 1)] * 3
    assert sum(row.waiting_with_start_unknown) == 0
    other, = [r for r in answer.rows if r.name == "A"]
    assert all(p.waiting_with_start_unknown is None
               for p in other.most_waiting)
    assert "most_waiting" in answer.reading


RULES = {"rules": [
    {"name": "both checks", "status": "forbidden", "activities": ["Fund"],
     "without_before": ["Verify"], "decided_by": "Ann, auditor",
     "reason": "Ann saw fraud"},
    {"name": "today's route", "status": "required", "others": False,
     "activities": ["File", "Authorize", "Verify", "Fund"]}]}


def test_a_redesign_is_checked_against_the_rules_of_the_project(folder):
    from pm4py.objects.process_tree.utils.generic import parse

    def save(tree, name):
        pm4py_ucm.write_ucm(pm4py_ucm.convert_to_ucm(parse(tree)),
                            str(folder / name))
    save("->('File', 'Authorize', X('Verify', tau), 'Fund')", "bad.jucm")
    save("->('File', +('Authorize', 'Check'), 'Fund')", "new.jucm")
    (folder / "broken.jucm").write_text("<no", encoding="utf-8")

    async def steps(call, _client):
        p = await opened(call)
        r = ok(await call("synthesize_scenarios", project=p))["result"]
        none = await call("check_redesign", source=r, path="bad.jucm")
        ok(await call("update_settings", project=p,
                      changes={"route_rules": RULES}))
        listed = ok(await call("list_scenarios", result=r, with_routes=True))
        out = ok(await call("export_files", result=r, files=["jucm"]))
        same = ok(await call("check_redesign", source=r,
                             path=next(f for f in out["files"]
                                       if f.endswith(".jucm"))))
        bad = ok(await call("check_redesign", source=r, path="bad.jucm"))
        new = ok(await call("check_redesign", source=r, path="new.jucm",
                            renamed={"Verify": "Check"}))
        broken = await call("check_redesign", source=r, path="broken.jucm")
        kept = ok(await call("save_project", project=p, include_log=True))
        again = ok(await call("open_project", path=kept["files"][0]))
        return none, listed, same, bad, new, broken, again
    none, listed, same, bad, new, broken, again = session(folder, steps)
    assert none[0] and "no rule" in none[2]
    for row in listed["scenarios"]:
        assert sorted(row["route"]) == ["Authorize", "File", "Fund", "Verify"]

    def verdicts(got):
        return [r["verdict"] for r in got["rules"]]
    assert verdicts(same) == ["passes", "passes"]
    assert same["scenarios_run"] and not same["scenarios_that_no_longer_run"]
    assert verdicts(bad) == ["fails", "passes"]
    assert bad["rules"][0]["in_the_changed_model"]["example"] == [
        "File", "Authorize", "Fund"]
    assert bad["rules"][0]["today"]["route"] == "impossible"
    assert "nobody has" in bad["reading"]
    assert verdicts(new) == ["passes", "passes"]
    assert broken[0] and "jUCMNav" in broken[2]
    rules = again["settings"]["route_rules"]["rules"]
    assert [r["name"] for r in rules] == ["both checks", "today's route"]


@pytest.mark.parametrize("group", [
    {"started_from": "2026-02-24", "performs": "File"}, {}])
def test_a_group_is_one_thing(folder, group):
    async def steps(call, _client):
        p = await opened(call)
        return await call("estimate_change", source=p, changes=[VERIFY],
                          group=group)
    got = session(folder, steps)
    assert got[0] and "a period" in got[2]


# ---- the decision record (#387) ---------------------------------------------

RECORD_PROPOSALS = [{"name": "Bo's quicker check", "changes": [VERIFY]},
                    {"name": "Authorize faster", "changes": [AUTHORIZE]}]


def _python_record(folder, **more):
    """The record that plain Python makes of the log in ``folder``."""
    from pm4py_ucm.algo import estimate as E
    from pm4py_ucm.algo.proposals import Proposal
    raw = pd.read_csv(folder / "log.csv")
    log = pd.DataFrame({
        "case:concept:name": raw["case"], "concept:name": raw["activity"],
        "start_timestamp": pd.to_datetime(raw["start"], utc=True),
        "time:timestamp": pd.to_datetime(raw["end"], utc=True)})
    return pm4py_ucm.make_decision_record(
        log, [Proposal("Bo's quicker check",
                       (E.Faster("Verify", 2 * DAY),)),
              Proposal("Authorize faster",
                       (E.Faster("Authorize", 2 * DAY),))],
        dependencies=E.Dependencies.from_dict({
            "confirmed_by": "process owner", "rows": [
                ["Fund", ["Verify", "Authorize"], None],
                ["Authorize", ["File"], None], ["Verify", ["File"], None]]}),
        target_s=5.5 * DAY, final_activities=["Fund"], **more)


def test_the_server_writes_the_record_that_python_makes(folder):
    async def steps(call, _client):
        p = await opened(call, target=TARGET, dependencies=NEEDS)
        plain = ok(await call("export_decision_record", source=p,
                              proposals=RECORD_PROPOSALS))
        told = ok(await call(
            "export_decision_record", source=p, proposals=RECORD_PROPOSALS,
            include_text=True, next_action="Try it in March"))
        return plain, told
    plain, told = session(folder, steps)
    assert [Path(f).name for f in plain["files"]] == [
        "decision-record.json", "decision-record.html"]
    written = Path(plain["files"][0]).read_text(encoding="utf-8")
    page = Path(plain["files"][1]).read_text(encoding="utf-8")
    mine = _python_record(folder)
    theirs = pm4py_ucm.read_decision_record(written)
    # The same, at most but for when it was made, and so its own digest.
    differ = {k for k in mine.data if mine.data[k] != theirs.data[k]}
    assert differ <= {"created_utc", "content_sha256"}, differ
    assert set(mine.data) == set(theirs.data)
    assert theirs.data["log"]["fingerprint"] == mine.data["log"][
        "fingerprint"]
    assert plain["conclusion"] == theirs.conclusion
    assert (plain["cases"], plain["cases_evaluated_in_every_change"],
            plain["check_made"], plain["holds_text_typed_by_people"]) == (
                100, 100, True, False)
    # No case id, no performer, no name typed by a person, no file name.
    for text in (written, page):
        for secret in ("request-0", "Alice", "Martin", "Bo's", "log.csv",
                       "process owner"):
            assert secret not in text, secret
    # With the user's word, the names and the next action are kept.
    kept = pm4py_ucm.read_decision_record(
        Path(told["files"][0]).read_text(encoding="utf-8"))
    assert told["holds_text_typed_by_people"]
    assert kept.data == {**_python_record(
        folder, with_text=True, next_action="Try it in March").data,
        "created_utc": kept.data["created_utc"],
        "content_sha256": kept.data["content_sha256"]}
    assert [c["name"] for c in kept.data["changes"]] == [
        "Bo's quicker check", "Authorize faster"]
    # Under other names, the same changes: the record is not outdated.
    from pm4py_ucm.algo import estimate as E
    stated = dict(dependencies=E.Dependencies.from_dict({
        "confirmed_by": "process owner", "rows": [
            ["Fund", ["Verify", "Authorize"], None],
            ["Authorize", ["File"], None], ["Verify", ["File"], None]]}),
        final_activities=["Fund"])
    log, proposals = _record_inputs(folder)
    assert pm4py_ucm.decision_record_changes(
        kept, log, proposals, target_s=5.5 * DAY, **stated) == []
    assert pm4py_ucm.decision_record_changes(
        kept, log, proposals, target_s=6 * DAY, **stated) == ["the target"]


def _record_inputs(folder):
    from pm4py_ucm.algo import estimate as E
    from pm4py_ucm.algo.proposals import Proposal
    raw = pd.read_csv(folder / "log.csv")
    log = pd.DataFrame({
        "case:concept:name": raw["case"], "concept:name": raw["activity"],
        "start_timestamp": pd.to_datetime(raw["start"], utc=True),
        "time:timestamp": pd.to_datetime(raw["end"], utc=True)})
    return log, [Proposal("a", (E.Faster("Verify", 2 * DAY),)),
                 Proposal("b", (E.Faster("Authorize", 2 * DAY),))]


def test_a_protected_server_keeps_no_typed_text_in_the_record(folder):
    async def steps(call, _client):
        p = await opened(call, target=TARGET, dependencies=NEEDS)
        return ok(await call(
            "export_decision_record", source=p, proposals=RECORD_PROPOSALS,
            include_text=True, next_action="Ask Alice Martin"))
    names = folder.parent / f"{folder.name}-names.csv"
    names.write_text("name,new_name\n" + "".join(
        f"{a},{a}\n" for a in ("File", "Verify", "Authorize", "Fund")),
        "utf-8")
    got = session(folder, steps, policy={"protected": True, "names": names})
    assert not got["holds_text_typed_by_people"]
    assert "protects names" in got["note"]
