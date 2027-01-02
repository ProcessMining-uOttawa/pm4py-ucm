"""The decision record (#387, milestone A): what a comparison of changes
rests on, as JSON and as a page, on the worked case of the design."""
import json
import re

import pandas as pd
import pytest

import pm4py_ucm
from pm4py_ucm.algo import estimate as E
from pm4py_ucm.algo.proposals import TOGETHER, Proposal
from pm4py_ucm.project import decision_record as D
from tests.test_estimate import DAY, claims, deps, log_of

V = Proposal("Anna's faster check", (E.Faster("Verify", 2 * DAY),))
A = Proposal("Quicker sign-off", (E.Faster("Authorize", 2 * DAY),))
STATED = deps([("Fund", ["Verify", "Authorize"], None)], by="Maria Keller")
RULES = {"rules": [{
    "name": "Refusal by Mr Olsen", "status": "required",
    "activities": ["Verify", "Fund"], "others": True, "without_before": [],
    "reason": "The law asks for it, says Mr Olsen.",
    "decided_by": "Dana Petit", "date": "2026-11-03"}]}
AT = "2027-01-02T00:00:00Z"


def record(log=None, proposals=(V, A), **more):
    kw = dict(dependencies=STATED, target_s=5 * DAY, created_utc=AT)
    kw.update(more)
    return pm4py_ucm.make_decision_record(
        claims() if log is None else log, list(proposals), **kw)


def each(rec):
    return {r["name"]: r for r in rec.data["results"]["each"]}


# ---- the worked case --------------------------------------------------------

def test_the_record_of_the_worked_case():
    """The target, the 105 case-days, the 65 cases on time, the cases that
    gain nothing, and the assumption it all rests on."""
    rec = record()
    d = rec.data
    assert (d["format"], d["version"]) == (D.FORMAT, 1)
    assert d["target"]["seconds"] == 5 * DAY
    assert d["cases"] == {
        "in_log": 100, "selection": "", "selected": False,
        "evaluated_in_every_change": 100, "left_out": 0,
        "first_event_without_start": 0}
    assert d["results"]["before"]["late"] == 100
    v, a, both = (each(rec)[n] for n in ("Change 1", "Change 2", TOGETHER))
    assert [x["saved_at_steps_s"] / DAY for x in (v, a, both)] == \
        pytest.approx([200, 200, 400])
    assert [x["gain_at_end_s"]["least"] / DAY for x in (v, a, both)] == \
        pytest.approx([105, 70, 200])
    assert [x["becomes_on_time"] for x in (v, a, both)] == [
        {"least": 65, "most": 65}, {"least": 0, "most": 0},
        {"least": 65, "most": 65}]
    assert [x["cases"]["not_helped"] for x in (v, a, both)] == [35, 65, 0]
    # The same 200 case-days at a step: 65 on time, or 35 that stay late.
    assert a["cases"]["gains_still_late"] == 35
    # Fund still waits for the approval in the 35 cases that gain nothing
    # and in the 25 that gain one day of the two.
    assert v["held"][0] == {"step": "Fund", "waits_for": "Authorize",
                            "cases": 60}
    assert d["results"]["ahead"] == "Change 1"
    assert d["conclusion"]["status"] == D.ASSUMED
    assert "if what was confirmed about the steps holds" in rec.conclusion
    assert d["check"]["made"] is True
    assert d["dependencies"]["steps"] == [{
        "activity": "Fund", "waits_for": ["Verify", "Authorize"],
        "not_before_s": None}]
    page = rec.to_html()
    for said in ("105 case-days", "70 case-days", "200 case-days",
                 "Fund still waits for Authorize (60 cases)"):
        assert said in page, said


def test_what_is_not_confirmed_is_a_range_and_never_a_zero():
    rec = record(dependencies=None,
                 proposed={"Fund": ("Verify", "Authorize")})
    d, v = rec.data, each(rec)["Change 1"]
    assert v["gain_at_end_s"] == {"least": 0.0, "most": 105 * DAY}
    assert v["becomes_on_time"] == {"least": 0, "most": 65}
    assert v["cases"]["range_only"] == 65
    assert d["results"]["ahead"] == "" and not d["results"]["tied"]
    assert d["conclusion"]["status"] == D.UNKNOWN
    assert rec.conclusion == ("The order of the changes is not known until "
                              "what Fund waits for is confirmed.")
    assert d["check"] == {
        "made": False, "activities": ["Fund"], "decides_the_order": True,
        "what": "Confirm, with the people who do the work, what Fund waits "
                "for. That alone can change which change is ahead."}
    supposed = d["results"]["if_the_proposed_dependencies_held"]
    assert supposed["ahead"] == "Change 1" and "Not a finding" in \
        supposed["note"]
    statuses = {s["status"] for s in d["statements"]}
    assert D.UNKNOWN in statuses and D.OBSERVED in statuses
    assert all(s["status"] in D.STATUSES for s in d["statements"])
    page = rec.to_html()
    assert "0 to 105 case-days" in page and "0 to 65" in page
    # Only what is sure is drawn: here, a case that gains nothing.
    first = d["examples"][0]
    assert first["gains"] is None and first["does_not_gain"][
        "cases_like_it"] == 35
    assert "No case that finishes earlier can be shown." in page


def test_without_an_exact_estimate_the_page_says_why_there_is_no_picture():
    log = log_of([[("Verify", 0, 6), ("Authorize", 0, 4), ("Fund", 6, 6)]] * 5)
    rec = record(log, proposals=[V], dependencies=None)
    first = rec.data["examples"][0]
    assert not first["picture_svg"] and first["gains"] is None
    assert "Confirm what the steps wait for first" in first["why_none"]
    page = rec.to_html()
    assert "<svg" not in page
    assert "No picture: No case has an exact estimate" in page


def test_an_unknown_figure_is_written_as_unknown():
    assert D._ranged(None, D._count) == "unknown"
    assert D._ranged({"least": None, "most": None}, D._case_time) == \
        "unknown"
    assert D._case_time(None) == "unknown"
    assert D._ranged({"least": 0, "most": 0}, D._count) == "0"


def test_one_change_alone_and_no_target():
    rec = record(proposals=[V], target_s=None)
    d = rec.data
    assert d["target"] is None and d["question"] == D.QUESTION_NO_TARGET
    assert [r["name"] for r in d["results"]["each"]] == ["Change 1"]
    only = d["results"]["each"][0]
    assert only["becomes_on_time"] is None
    assert only["gain_at_end_s"]["least"] / DAY == pytest.approx(105)
    assert only["cases"]["helped"] == 65
    assert "nothing to compare it with" in rec.conclusion
    assert "Cases brought on time" not in rec.to_html()
    with pytest.raises(ValueError, match="at least one"):
        record(proposals=[])


def test_the_examples_are_two_cases_and_a_picture_with_its_text():
    rec = record()
    first = rec.data["examples"][0]
    assert first["gains"]["cases_like_it"] == 65
    assert first["gains"]["after_s"] < first["gains"]["before_s"]
    assert first["does_not_gain"]["before_s"] == \
        first["does_not_gain"]["after_s"]
    assert first["does_not_gain"]["waits_for"] == "Authorize"
    page = rec.to_html()
    assert page.count("<svg") == 2
    assert "A case that lasted 6.0 days would last 4.0 days" in page
    assert "while Fund still waits for Authorize" in page


# ---- what it may hold -------------------------------------------------------

def named_log():
    log = claims()
    log["case:concept:name"] = "PATIENT-" + log["case:concept:name"]
    log["org:resource"] = "Nurse Ingrid"
    return log


def test_without_permission_no_case_id_no_name_and_no_text():
    rec = record(named_log(), route_rules=RULES, selection="ward = Nord",
                 next_action="Ask Piet on Monday", log_name="st-mary-2026.xes")
    for text in (rec.to_json(), rec.to_html()):
        for secret in ("PATIENT-", "Ingrid", "Anna", "sign-off", "Maria",
                       "Keller", "Olsen", "Dana", "Petit", "Nord", "Piet",
                       "st-mary", ".xes"):
            assert secret not in text, secret
    d = rec.data
    assert [c["name"] for c in d["changes"]] == ["Change 1", "Change 2"]
    assert d["dependencies"]["confirmed_by"] == D.SOMEONE
    assert d["route_rules"] == [{
        "name": "Rule 1", "status": "required",
        "activities": ["Verify", "Fund"], "others": True,
        "without_before": [], "reason": "", "decided_by": D.SOMEONE,
        "date": "2026-11-03"}]
    assert d["cases"]["selected"] and not d["cases"]["selection"]
    assert d["log"]["name"] == "" and d["next_action"] == ""
    # Of dates, only the last day of the log: none of a case.
    assert d["log"]["cut_off_date"] == "2026-01-13"
    assert set(re.findall(r"20\d\d-\d\d-\d\d", rec.to_json())) == {
        "2026-01-13", "2026-11-03", "2027-01-02"}
    assert "a selection that is not named here" in rec.to_html()


def test_a_date_that_is_text_is_left_out():
    rules = {"rules": [{**RULES["rules"][0], "date": "when Olsen is back"}]}
    assert record(route_rules=rules).data["route_rules"][0]["date"] == ""


def test_with_permission_the_text_is_kept():
    rec = record(route_rules=RULES, selection="ward = Nord",
                 next_action="Ask Piet on Monday", log_name="st-mary.xes",
                 with_text=True)
    page = rec.to_html()
    for kept in ("Anna&#x27;s faster check", "Maria Keller", "Dana Petit",
                 "ward = Nord", "Ask Piet on Monday", "st-mary.xes",
                 "The law asks for it"):
        assert kept in page, kept
    assert rec.data["results"]["ahead"] == "Anna's faster check"


def test_the_page_needs_nothing_else_and_runs_nothing():
    page = record(route_rules=RULES).to_html()
    assert page.startswith("<!DOCTYPE html>") and 'lang="en"' in page
    assert not re.search(r"<script|<link|<iframe|<img|@import|url\(|"
                         r"\son\w+=|javascript:", page, re.IGNORECASE)
    # Nothing is fetched: the only address is the namespace of a picture.
    assert set(re.findall(r"https?://[^\"'\s<]+", page)) == {
        "http://www.w3.org/2000/svg"}
    # Each picture has its text, and each mark its word.
    assert page.count("<b>Gains.</b>") == page.count("<svg") == 2
    for word in ("Observed", "Computed from an assumption", "Approved"):
        assert f'<span class="tag">{word}</span>' in page


def test_names_from_the_log_are_text_in_the_page():
    bad = "<script>alert(1)</script>"
    log = claims()
    log["concept:name"] = log["concept:name"].replace("Verify", bad)
    rec = record(log, proposals=[
        Proposal("x", (E.Faster(bad, 2 * DAY),)), A],
        dependencies=deps([("Fund", [bad, "Authorize"], None)]))
    page = rec.to_html()
    assert "<script" not in page and "&lt;script&gt;alert(1)" in page


@pytest.mark.parametrize("svg", [
    '<svg><script>x()</script></svg>', '<svg onload="x()"></svg>',
    '<svg><a href="https://example.org">x</a></svg>',
    '<svg><image href="x.png"/></svg>', '<svg><foreignObject/></svg>',
    '<svg style="background:url(x)"></svg>', "<p>no picture</p>", ""])
def test_a_picture_with_anything_active_is_not_put_in_the_page(svg):
    assert D._safe_svg(svg) == ""


# ---- a record does not change, and says when it is outdated ----------------

def test_the_record_says_what_has_changed_since():
    rec = record(route_rules=RULES)
    text = rec.to_json()
    same = dict(dependencies=STATED, target_s=5 * DAY, route_rules=RULES)

    def changed(log=None, proposals=(V, A), **other):
        return pm4py_ucm.decision_record_changes(
            rec, claims() if log is None else log, list(proposals),
            **{**same, **other})
    assert changed() == []
    # A proposal under another name is the same change.
    assert changed(proposals=[Proposal("other", V.changes), A]) == []
    assert changed(target_s=6 * DAY) == ["the target"]
    assert changed(claims().iloc[:-3]) == ["the log or the chosen cases"]
    assert changed(proposals=[A, V]) == ["the changes compared"]
    assert changed(dependencies=deps([("Fund", ["Verify"], None)])) == [
        "what the steps wait for"]
    assert changed(route_rules=None) == ["the rules on routes"]
    assert changed(calendar=pm4py_ucm.WorkingHours()) == [
        "the clock (calendar)"]
    assert changed(claims().iloc[:-3], target_s=None, route_rules={}) == [
        "the log or the chosen cases", "the target", "the rules on routes"]
    # The record itself says what was known then.
    assert rec.to_json() == text
    later = record(target_s=6 * DAY, route_rules=RULES)
    assert rec.changed_parts(later) == ["target"]


def test_the_fingerprint_is_of_the_events_whatever_their_order():
    log = claims()
    mixed = log.sample(frac=1, random_state=3).reset_index(drop=True)
    print_ = pm4py_ucm.log_fingerprint(log)
    assert re.fullmatch(r"[0-9a-f]{64}", print_)
    assert pm4py_ucm.log_fingerprint(mixed) == print_
    assert record(mixed).data["log"]["fingerprint"] == print_
    moved = log.copy()
    moved.loc[0, "time:timestamp"] += pd.Timedelta(seconds=1)
    assert pm4py_ucm.log_fingerprint(moved) != print_
    # A log without start times has one too, and another.
    assert pm4py_ucm.log_fingerprint(
        log.drop(columns="start_timestamp")) != print_
    # Microseconds or nanoseconds: the same instants, the same print.
    coarse = log.copy()
    for column in ("time:timestamp", "start_timestamp"):
        coarse[column] = coarse[column].dt.as_unit("us")
    assert pm4py_ucm.log_fingerprint(coarse) == print_


def test_a_record_reads_back_as_it_was_written():
    rec = record(route_rules=RULES)
    again = pm4py_ucm.read_decision_record(rec.to_json())
    assert isinstance(again, pm4py_ucm.DecisionRecord)
    assert again.data == json.loads(rec.to_json())
    assert again.to_json() == rec.to_json()
    assert again.to_html() == rec.to_html()
    assert pm4py_ucm.read_decision_record(
        rec.to_json().encode("utf-8")).conclusion == rec.conclusion


def test_a_damaged_file_or_one_of_a_later_version_is_refused():
    text = record().to_json()
    data = json.loads(text)
    read = pm4py_ucm.read_decision_record

    def with_(**changes):
        return json.dumps({**data, **changes})
    for wrong, said in (
            (text[:len(text) // 2], "cannot be read as JSON"),
            (b"\xff\xfe", "cannot be read as JSON"),
            ("[1, 2]", "not a decision record"),
            (with_(format="something else"), "not a decision record"),
            (with_(version=2), "version 2, made by a later"),
            (with_(version="1"), "gives no version"),
            (with_(version=True), "gives no version"),
            (json.dumps({k: v for k, v in data.items() if k != "results"}),
             "lacks results"),
            # One figure altered: 65 cases on time become 95.
            (text.replace('"most": 65', '"most": 95', 1), "was altered"),
            (with_(conclusion={"status": "observed", "text": "B is best"}),
             "was altered")):
        with pytest.raises(D.DecisionRecordError, match=said):
            read(wrong)
    # It is a ValueError, for a caller who knows no other name.
    assert issubclass(D.DecisionRecordError, ValueError)


def test_the_same_inputs_give_the_same_record():
    a, b = record(route_rules=RULES), record(route_rules=RULES)
    assert a.to_json() == b.to_json() and a.to_html() == b.to_html()
    # Made at another time, it differs by that and by its own digest only.
    later = record(route_rules=RULES, created_utc="2027-02-01T00:00:00Z")
    differ = {k for k in a.data if a.data[k] != later.data[k]}
    assert differ == {"created_utc", "content_sha256"}
    assert not record(created_utc=None).data["created_utc"].startswith(
        "2027-01-02T00:00:00")


def test_cases_that_cannot_be_evaluated_are_counted_apart():
    log = log_of([[("Verify", 0, 6), ("Authorize", 0, 4), ("Fund", 6, 6)]] * 8
                 + [[("Verify", 0, 6), ("Authorize", 0, 4)]] * 2)
    rec = record(log, final_activities=["Fund"])
    d = rec.data
    assert (d["cases"]["in_log"], d["cases"]["evaluated_in_every_change"],
            d["cases"]["left_out"]) == (10, 8, 2)
    assert each(rec)["Change 1"]["not_evaluated_on_its_own"] == {
        "unfinished": 2}
    assert any("2 of 10 cases are in no figure" in x for x in d["limits"])
    assert any(s["status"] == D.UNKNOWN and "2 cases" in s["text"]
               for s in d["statements"])


def test_one_case_is_one_case():
    assert [D._cases(n, "gain") for n in (0, 1, 2)] == [
        "0 cases gain", "1 case gains", "2 cases gain"]
    log = log_of([[("Verify", 0, 6), ("Authorize", 0, 8), ("Fund", 8, 8)]])
    said = [s["text"] for s in record(log).data["statements"]]
    assert any("1 case gains nothing" in s for s in said), said
    assert not any("1 cases" in s for s in said)
