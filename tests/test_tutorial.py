"""The in-app tutorial (#293): the catalogue of missions (#294, #298), the
learner's state and events (#301), the progress file (#300) and the journey
pictures (#299), on the bundled claims sample."""
import datetime as dt
import os
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "web"))

from ucm_app import filterwin as fw  # noqa: E402  (no streamlit)
from ucm_app import guide as g  # noqa: E402
from ucm_app import tutorial as t  # noqa: E402
from ucm_app import views  # noqa: E402

SAMPLES = ROOT / "web" / "samples"
WINDOWS = {"open", "save", "cols", "cm", "cal", "filter", "rename",
           "overlay", "split", "decomp"}
COSTS = ("FixedCost", "ResourceCost")


# ---- the catalogue is consistent ----------------------------------------------

def test_every_mission_is_well_formed():
    ids = [m.id for m in t.ALL]
    assert len(ids) == len(set(ids))
    view_names = {v.name for v in views.VIEWS}
    for m in t.ALL:
        assert m.stage in g.STAGE_IDS + (t.CASE,), m.id
        assert m.title and m.goal and m.minutes > 0, m.id
        assert m.log in (t.SAMPLE, t.WIDE), m.id
        assert m.done is not None or m.questions, f"{m.id}: nothing to check"
        a = m.action
        if a is not None:
            assert a.label and (a.view or a.window), m.id
            assert a.view is None or a.view in view_names, m.id
            assert a.window is None or a.window in WINDOWS, m.id
            assert a.tab is None or (a.window == "filter"
                                     and a.tab in fw.TAB_IDS), m.id
        for q in m.questions:
            assert q.text.endswith("?") and q.hint, m.id


def test_three_missions_per_stage_in_the_journeys_order():
    stages = [m.stage for m in t.MISSIONS]
    assert stages == [s for s in g.STAGE_IDS for _ in range(3)]
    assert all(m.stage == t.CASE and m.story and m.features
               for m in t.CASE_FILES)


def test_the_samples_are_bundled():
    names = {p.name.split(".")[0] for p in SAMPLES.iterdir()}
    assert {t.SAMPLE, t.WIDE} <= names


def test_no_check_breaks_on_missing_facts():
    for m in t.ALL:
        assert t.detected(m, {}) in (None, ""), m.id
        for i in range(len(m.questions)):
            assert t.ask(m, {}, i) is None, m.id


# ---- on the claims sample -----------------------------------------------------

def _claims():
    import pm4py
    with zipfile.ZipFile(SAMPLES / "ClaimsPaymentLog.zip") as zf:
        member = next(n for n in zf.namelist() if n.endswith(".xes"))
        target = os.path.join(tempfile.mkdtemp(), "log.xes")
        Path(target).write_bytes(zf.read(member))
    return pm4py.convert_to_dataframe(pm4py.read_xes(target))


@pytest.fixture(scope="module")
def claims_facts():
    if not (SAMPLES / "ClaimsPaymentLog.zip").exists():
        pytest.skip("sample not present")
    df = _claims()
    f = g.log_facts(df, [("Channel", 3)], COSTS)
    f.update(t.log_facts(df, COSTS, "org:role"))
    import pm4py
    import pm4py_ucm
    tree = pm4py.discover_process_tree_inductive(df, noise_threshold=0.2)
    f["_net"] = pm4py_ucm.discover_handover(df, "org:role", tree=tree)
    # The slowest activity on both clocks, as with the working clock on.
    from pm4py_ucm.util.timing import BusinessCalendar
    week = BusinessCalendar.preset("Mon\u2013Fri 09:00\u201317:00").to_dict()
    f["tut_slowest_clocks"] = t.log_facts(
        df, COSTS, "org:role", week)["tut_slowest_clocks"]
    f.update(t.handover_facts(f["_net"]))
    f["split_verdict"] = ("Channel", "split or family")
    f["case_attributes"] = (("Channel", 3), ("Region", 4), ("Product", 5))
    # A session that has done everything, on this log.
    f.update(log_name="ClaimsPaymentLog.zip", sample=t.SAMPLE,
             table_pending=False, mined=True,
             fit_ratio=0.96, n_unfit=224, fit_total=5600, fit_cases=5376,
             n_maps=6, n_nodes=107,
             performer_attr="org:role", variant_filter=True,
             working_clock=True,
             variant_top=True, dashboards_before=0, renamed=True,
             privacy_on=True, privacy_performers=True, overlay_heat=True,
             cost_columns=COSTS,
             split_attr="Channel", ever_saved=True, notation="UCM",
             dashboards=1,
             views_seen=("Model", "Scenarios", "Family", "Organisation",
                         "Dashboards"))
    return f


def test_every_state_can_be_reached_and_every_question_asked(claims_facts):
    for m in t.ALL:
        if m.log != t.SAMPLE:
            continue
        assert t.detected(m, claims_facts) is not None, m.id
        for i in range(len(m.questions)):
            got = t.ask(m, claims_facts, i)
            assert got is not None, f"{m.id} q{i + 1} cannot be asked"
            options, right = got
            assert 2 <= len(options) <= 4, m.id
            assert len(set(options)) == len(options), m.id
            assert options.count(right) == 1, m.id


def test_the_answers_are_the_overlays_own_numbers(claims_facts):
    """The slowest and the costliest activity are read from
    compute_performance_stats, which the Performance overlay draws."""
    from pm4py_ucm.algo.performance import compute_performance_stats
    stats = compute_performance_stats(_claims(), cost_columns=list(COSTS))
    slow = max(stats.activity, key=lambda a: stats.activity[a].get(
        "median_time") or 0)
    cost = max(stats.activity, key=lambda a: stats.activity[a].get(
        "cost_total") or 0)
    assert t.ask(t.by_id("slowest"), claims_facts, 0)[1] == slow
    assert t.ask(t.by_id("price"), claims_facts, 0)[1] == cost
    # The wrong answers are the next ones of the same ranking.
    options, right = t.ask(t.by_id("slowest"), claims_facts, 0)
    ranked = [a for a, _ in claims_facts["tut_slowest"]]
    assert set(options) == set(ranked) and right == ranked[0]


def test_the_hand_over_answers_are_the_networks_own(claims_facts):
    """#298: the most frequent hand-over is the network's first edge, and
    the slowest is the longest median delay among the options offered."""
    net = claims_facts["_net"]
    m = t.by_id("case_handover")
    edges = {f"{e.source} \u2192 {e.target}": e for e in net.top_edges()}
    options, right = t.ask(m, claims_facts, 0)
    assert right == next(iter(edges))
    assert all(edges[o].count < edges[right].count
               for o in options if o != right)
    options, right = t.ask(m, claims_facts, 1)
    assert all(edges[o].median_delay < edges[right].median_delay
               for o in options if o != right)
    assert t.handover_facts(None) == {}


def test_the_advisor_question_names_its_first_attribute(claims_facts):
    options, right = t.ask(t.by_id("case_split"), claims_facts, 0)
    assert right == "Channel" and "Channel" not in [
        o for o in options if o != right]
    f = dict(claims_facts, split_verdict=("case:Channel", "split"),
             case_attributes=(("Channel", 3), ("Region", 4)))
    assert t.ask(t.by_id("case_split"), f, 0)[1] == "case:Channel"
    assert sorted(t.ask(t.by_id("case_split"), f, 0)[0]) == [
        "Region", "case:Channel"]


def test_the_wide_case_file_reads_the_converted_log():
    f = {"has_log": True, "sample": t.WIDE, "n_cases": 5600,
         "n_events": 40000, "n_activities": 9, "table_pending": False}
    m = t.by_id("case_wide")
    assert m.id in t.OPENS_ITS_LOG and t.detected(m, f)
    assert t.ask(m, f, 0)[1] == "5,600" and t.ask(m, f, 1)[1] == "9"
    assert t.detected(m, dict(f, table_pending=True)) is None


def test_the_order_of_the_options_is_stable(claims_facts):
    m = t.by_id("slowest")
    assert t.ask(m, claims_facts, 0) == t.ask(m, dict(claims_facts), 0)


def test_the_wide_mission_wants_the_wide_sample(claims_facts):
    m = t.by_id("wide_table")
    assert t.detected(m, claims_facts) is None
    f = dict(claims_facts, sample=t.WIDE, n_cases=400,
             n_events=2000, n_activities=6)
    assert t.detected(m, f)
    assert t.ask(m, f, 0)[1] == "2,000"


# ---- the learner's state ------------------------------------------------------

def _at(minute):
    return dt.datetime(2026, 12, 9, 14, minute, tzinfo=dt.timezone.utc)


def test_a_mission_completes_on_its_state_and_its_right_answers(claims_facts):
    s = t.new_state()
    t.start(s, "slowest", now=_at(0))
    off = dict(claims_facts, overlay_heat=False)
    assert t.refresh(s, off, now=_at(1)) is None
    assert t.refresh(s, claims_facts, now=_at(2)) is None   # not answered
    options, right = t.ask(t.by_id("slowest"), claims_facts, 0)
    wrong = next(o for o in options if o != right)
    assert t.answer(s, claims_facts, 0, wrong, now=_at(3)) is False
    assert t.refresh(s, claims_facts, now=_at(3)) is None
    assert t.answer(s, claims_facts, 0, right, now=_at(4)) is True
    assert t.refresh(s, claims_facts, now=_at(5)) == "slowest"
    assert t.is_done(s, "slowest") and t.counts(s) == (1, len(t.ALL))
    assert [e["event"] for e in s["events"]] == [
        "opened", "detected", "answered", "answered", "completed"]
    (row,) = t.mission_rows(s)
    assert (row["answers"], row["wrong"]) == (2, 1)
    assert row["start"] < row["end"]


def test_skip_and_leave_are_events(claims_facts):
    s = t.new_state()
    t.start(s, "rename", now=_at(0))
    assert t.skip(s, now=_at(1)) == "pseudonymise"
    t.start(s, "pseudonymise", now=_at(2))
    t.leave(s, now=_at(3))
    assert s["active"] is None
    assert [e["event"] for e in s["events"]] == ["opened", "skipped",
                                                 "opened", "left"]


def test_a_state_only_mission_completes_by_itself(claims_facts):
    s = t.new_state()
    t.start(s, "save", now=_at(0))
    assert t.refresh(s, dict(claims_facts, ever_saved=False)) is None
    assert t.refresh(s, claims_facts, now=_at(1)) == "save"


# ---- the progress file --------------------------------------------------------

def _some_progress(claims_facts):
    s = t.new_state()
    for i, mid in enumerate(("save", "rename")):
        t.start(s, mid, now=_at(2 * i))
        t.refresh(s, claims_facts, now=_at(2 * i + 1))
    return s


def test_the_progress_file_round_trips(claims_facts):
    s = _some_progress(claims_facts)
    data = t.dump(s)
    assert b"rename" not in data and b"learner" not in data   # scrambled
    back = t.load(data)
    assert back["done"] == s["done"] and back["events"] == s["events"]
    assert back["learner"] == s["learner"]


def test_loading_adds_and_loading_twice_changes_nothing(claims_facts):
    other = t.load(t.dump(_some_progress(claims_facts)))
    mine = t.new_state()
    t.start(mine, "ucm", now=_at(30))
    t.refresh(mine, claims_facts, now=_at(31))
    assert t.merge(mine, other) == 2
    assert set(mine["done"]) == {"save", "rename", "ucm"}
    before = (dict(mine["done"]), list(mine["events"]))
    assert t.merge(mine, other) == 0
    assert (mine["done"], mine["events"]) == before
    assert [e["t"] for e in mine["events"]] == sorted(
        e["t"] for e in mine["events"])


@pytest.mark.parametrize("data, message", [
    (b"hello", "not a tutorial progress file"),
    (b"\xff\xfe", "not a tutorial progress file"),
    (b"PM4Py-UCM tutorial progress 1\nnot base64!\n", "damaged"),
    (b"PM4Py-UCM tutorial progress 9\nAAAA\n", "newer version"),
])
def test_a_file_that_cannot_be_read_says_why(data, message):
    with pytest.raises(ValueError, match=message):
        t.load(data)


# ---- the activity log, the summary, the pictures ------------------------------

def test_the_activity_log_is_one_row_per_event(claims_facts):
    import csv
    import io
    s = _some_progress(claims_facts)
    rows = list(csv.DictReader(io.StringIO(t.events_csv(s))))
    assert len(rows) == len(s["events"])
    assert set(rows[0]) == set(t.CSV_COLUMNS)
    assert {r["learner"] for r in rows} == {s["learner"]}
    assert rows[0]["mission"] == "Save the project"
    assert {r["event"] for r in rows} <= set(t.EVENTS)


def test_the_summary_lists_what_was_done(claims_facts):
    s = _some_progress(claims_facts)
    s["name"] = "<Ada>"
    page = t.summary_html(s, issued="2026-12-11T08:00:00+00:00")
    assert "2 of 21 completed" in page or f"2 of {len(t.ALL)} completed" in page
    assert "Save the project" in page and "2026-12-09 14:01:00" in page
    assert "&lt;Ada&gt;" in page and "<Ada>" not in page


def test_badges_follow_the_stages(claims_facts):
    s = t.new_state()
    assert t.earned(s) == []
    for m in t.stage_missions("share"):
        s["done"][m.id] = "2026-12-09T14:00:00+00:00"
    assert t.earned(s) == ["storyteller"]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_pictures_are_svg_and_name_every_stage(theme, claims_facts):
    import xml.etree.ElementTree as ET
    s = _some_progress(claims_facts)
    journey = t.journey_svg(s, theme)
    ET.fromstring(journey)
    for _sid, label in g.STAGES:
        assert label in journey
    badges = t.badges_svg(s, theme)
    ET.fromstring(badges)
    assert all(b[1] in badges for b in t.BADGES)


# ---- progress kept in the browser and in the project (#299) -------------------

def _done_state(claims_facts, mission="rename", minute=1):
    s = t.new_state()
    t.start(s, mission, now=_at(minute))
    assert t.refresh(s, claims_facts, now=_at(minute + 1)) == mission
    return s


def test_a_project_s_progress_is_taken_only_by_its_learner(claims_facts):
    """A project may be someone else's: its progress goes to a session
    with none of its own, or to the learner who saved it."""
    saved = t.load(t.dump(_done_state(claims_facts)))
    fresh = t.new_state()
    assert t.adopt(fresh, saved) == 1 and t.is_done(fresh, "rename")
    assert fresh["learner"] == saved["learner"]
    other = _done_state(claims_facts, "save", 5)
    assert t.adopt(other, saved) is None and not t.is_done(other, "rename")
    assert t.adopt(dict(fresh), saved) == 0          # the same learner
    assert t.adopt(t.new_state(), t.new_state()) is None    # nothing in it
    # This browser's own copy is always merged.
    assert t.adopt(other, saved, own=True) == 1 and t.is_done(other, "save")


def test_progress_round_trips_through_a_project_document(claims_facts):
    sys.path.insert(0, str(ROOT / "web"))
    import sessions
    s = _done_state(claims_facts)
    doc = sessions.ProjectDoc(
        log=sessions.LogRef(source="sample", name="ClaimsPaymentLog.zip",
                            kind="zip", sha256="0" * 16),
        extra={"tutorial": t.dump(s).decode("ascii")})
    back = sessions.ProjectDoc.from_dict(doc.to_dict())
    got = t.load(back.extra["tutorial"].encode("ascii"))
    assert got["done"] == s["done"] and got["learner"] == s["learner"]


def test_the_browser_bridge_keeps_text_only():
    import tutorial_bridge as tb
    assert tb.text({"text": "abc"}) == "abc"
    assert tb.text(None) == "" and tb.text({"text": 3}) == ""
    assert tb.text({"text": "x" * (tb.MAX_CHARS + 1)}) == ""
    page = (ROOT / "web" / "tutorial_bridge" / "frontend"
            / "index.html").read_text(encoding="utf-8")
    # One answer at most, and none for a write (#282).
    assert page.count("setValue({ text:") == 1 and "if (!answered)" in page
    # A render older than the last one acted on is ignored: an instance
    # left behind cannot write back what another has reset.
    assert "if (stale(a))" in page and page.index("if (stale(a))") < (
        page.index("write(KEY, a.save)"))
    # The last render acted on is this tab's own: kept for the whole
    # browser, another tab's render replaced it and let an older one of
    # this tab write back what was reset.
    assert "revSet(a.session" in page and "write(REV, a.session" not in page
    assert "sessionStorage.getItem(REV)" in page
    # A reset made in another tab is reported, and nothing written.
    assert page.index("setValue({ reset:") < page.index("write(KEY, a.save)")
    assert tb.reset_token({"reset": "abc"}) == "abc"
    assert tb.reset_token({"text": "abc"}) == "" and tb.reset_token(None) == ""


# ---- tips link to missions (#297) ---------------------------------------------

def _tip_missions():
    """The tips' links, as the missions name them (``Mission.tips``)."""
    return {tip: m.id for m in t.ALL for tip in m.tips}


def test_tips_link_only_to_missions_that_exist():
    from ucm_app import tips
    src = tips.sources()
    assert set(src) == set(tips.all_tips())
    known = set(src.values())
    for source, mission in _tip_missions().items():
        assert source in known, f"{source}: no tip comes from it"
        assert t.by_id(mission) is not None, mission
    linked = [tip for tip in tips.all_tips() if t.mission_for_tip(tip)]
    assert len(linked) >= 20
    wide = next(tip for tip in tips.all_tips() if "wide table" in tip)
    assert t.mission_for_tip(wide).id == "wide_table"
    assert t.mission_for_tip("not a tip") is None


# ---- what the 0.10 release review found (2026-12-12) --------------------------

def test_the_fit_counts_are_the_replays_own_after_cases_are_dropped(
        claims_facts):
    """With *Drop the cases on removed paths*, the map is mined and
    replayed on fewer cases than the log holds: 5,600 in the log, 5,496
    replayed, 598 of them not fitting. The answer is 4,898, not 5,002."""
    f = dict(claims_facts, n_cases=5600, fit_total=5496, fit_cases=4898,
             n_unfit=598, fit_ratio=4898 / 5496)
    options, right = t.ask(t.by_id("read_map"), f, 0)
    assert right == "4,898" and "5,002" not in options
    assert set(options) == {"4,898", "598", "5,496", "5,600"}
    options, right = t.ask(t.by_id("case_unfit"), f, 0)
    assert right == "598" and set(options) == {"598", "4,898", "5,496"}
    # Nothing dropped: the two totals are one.
    f = dict(claims_facts, n_cases=5600, fit_total=5600, fit_cases=4990,
             n_unfit=610)
    assert t.ask(t.by_id("read_map"), f, 0)[1] == "4,990"


def test_another_log_with_the_samples_name_earns_nothing(claims_facts):
    """The open log must BE the sample (the app compares the bytes): a
    file that shares its name, or any other log, completes no mission."""
    other = dict(claims_facts, sample="", log_name="ClaimsPaymentLog_2026.csv")
    assert not t.on_log(other, t.SAMPLE) and t.on_log(claims_facts, t.SAMPLE)
    for mid in ("rename", "save", "open_sample"):
        s = t.new_state()
        t.start(s, mid, now=_at(0))
        assert t.refresh(s, other, now=_at(1)) is None, mid
        assert not s["done"] and "detected" not in [
            e["event"] for e in s["events"]], mid
    s = t.new_state()
    t.start(s, "rename", now=_at(0))
    assert t.refresh(s, claims_facts, now=_at(1)) == "rename"


def test_an_answer_stands_only_while_it_is_still_right(claims_facts):
    """A right answer given before a filter changed the numbers does not
    complete the mission afterwards."""
    m = t.by_id("case_cost")
    before = dict(claims_facts, tut_costliest=(("A", 10.0), ("B", 5.0)),
                  tut_performer_cost=(("P", 9.0), ("Q", 4.0)))
    after = dict(before, tut_costliest=(("B", 9.0), ("A", 6.0)))
    s = t.new_state()
    t.start(s, m.id, now=_at(0))
    assert t.answer(s, before, 0, "A", now=_at(1)) is True
    assert t.solved(s, m, before, 0) and not t.solved(s, m, after, 0)
    assert t.answer(s, after, 1, "P", now=_at(2)) is True
    assert t.refresh(s, after, now=_at(3)) is None          # A no longer leads
    assert t.answer(s, after, 0, "B", now=_at(4)) is True
    assert t.refresh(s, after, now=_at(5)) == m.id


def test_two_identical_attempts_stay_two_through_a_merge(claims_facts):
    now = dt.datetime(2026, 12, 9, 14, 0, 0, 100000, tzinfo=dt.timezone.utc)
    s = t.new_state()
    t.start(s, "slowest", now=now)
    options, right = t.ask(t.by_id("slowest"), claims_facts, 0)
    wrong = next(o for o in options if o != right)
    t.answer(s, claims_facts, 0, wrong, now=now)
    t.answer(s, claims_facts, 0, wrong, now=now.replace(microsecond=850000))
    assert len(s["events"]) == 3
    assert len({e["id"] for e in s["events"]}) == 3
    saved = t.load(t.dump(s))
    mine = t.new_state()
    t.merge(mine, saved)
    assert len(mine["events"]) == 3
    t.merge(mine, saved)                                    # a second import
    assert len(mine["events"]) == 3
    # A file written before events had an id: the same holds.
    old = t.load(t.dump(s))
    for e in old["events"]:
        e.pop("id")
    mine = t.new_state()
    t.merge(mine, old)
    t.merge(mine, old)
    assert len(mine["events"]) == 3


@pytest.mark.parametrize("privacy, attr, hidden", [
    ({"cases": True, "resources": False, "roles": False}, "org:role", False),
    ({"cases": True, "resources": True, "roles": False}, "org:role", False),
    ({"cases": True, "resources": True, "roles": True}, "org:role", True),
    ({"cases": True, "resources": True}, "org:resource", True),
    ({"cases": True, "attributes": (("Team", "pseudonymise"),)}, "Team", True),
    ({"cases": True, "attributes": (("Team", "bin"),)}, "Team", False),
    ({"resources": True, "roles": False}, "org:resource, org:role", False),
    (None, "org:role", False), ({"roles": True}, "", False),
])
def test_the_privacy_mission_wants_the_performers_hidden(privacy, attr,
                                                         hidden):
    """Pseudonymising the case IDs alone leaves the performers' names."""
    spec = tuple(sorted(privacy.items())) if privacy else None
    assert t.performers_hidden(spec, attr) is hidden
    m = t.by_id("pseudonymise")
    f = {"has_log": True, "sample": t.SAMPLE, "privacy_on": bool(privacy),
         "privacy_performers": t.performers_hidden(spec, attr)}
    assert (t.detected(m, f) is not None) is hidden


def test_a_wrong_answer_gets_a_clue_and_a_mission_its_reason():
    text = t.retry("Close Claim", "Look at the darkest activity.")
    assert "Close Claim" in text and "Look at the darkest activity." in text
    assert text.startswith("Good try") and "another go" in text
    for m in t.ALL:
        assert len(t.why(m)) > 40, f"{m.id}: no reason given"
    assert set(t.BADGE_STAGE) == {b[0] for b in t.BADGES}
    s = t.new_state()
    assert t.praise(s).endswith("!")


def test_the_maps_mission_covers_both_notations():
    goal = t.by_id("maps").goal
    assert "stub" in goal and "call activity" in goal and "BPMN" in goal


# ---- the recheck of 2026-12-12 ------------------------------------------------

def test_a_wrong_choice_is_never_promoted_by_a_change_of_the_log():
    """24 answered for a log of 5,600 cases is wrong, and stays wrong when
    a filter later leaves 24 cases."""
    before = {"has_log": True, "sample": t.SAMPLE, "n_cases": 5600,
              "n_events": 78126, "n_activities": 25, "n_variants": 164}
    after = dict(before, n_cases=24, n_events=300, n_activities=25,
                 n_variants=9)
    m = t.by_id("open_sample")
    s = t.new_state()
    t.start(s, m.id, now=_at(0))
    assert t.answer(s, before, 0, "25", now=_at(1)) is False
    assert t.ask(m, dict(after, n_cases=25), 0)[1] == "25"
    assert not t.solved(s, m, dict(after, n_cases=25), 0)
    assert t.refresh(s, dict(after, n_cases=25), now=_at(2)) is None
    assert [e["event"] for e in s["events"]].count("completed") == 0


def test_the_variants_mission_wants_the_most_frequent_ones():
    m = t.by_id("variants")
    f = {"has_log": True, "sample": t.SAMPLE, "variant_filter": True}
    assert t.detected(m, dict(f, variant_top=False)) is None    # rank 2 only
    assert t.detected(m, dict(f, variant_top=True))


def test_the_dashboard_mission_wants_one_more_dashboard():
    m = t.by_id("dashboard")
    f = {"has_log": True, "sample": t.SAMPLE, "views_seen": ("Dashboards",)}
    assert t.detected(m, dict(f, dashboards=1)) is None         # no count yet
    assert t.detected(m, dict(f, dashboards=1, dashboards_before=1)) is None
    assert t.detected(m, dict(f, dashboards=2, dashboards_before=1))
    assert t.detected(m, dict(f, dashboards=1, dashboards_before=0))
    assert t.detected(m, dict(f, dashboards=2, dashboards_before=1,
                              views_seen=())) is None


def test_every_stage_and_the_case_files_have_a_badge():
    stages = set(g.STAGE_IDS) | {t.CASE}
    assert set(t.BADGE_STAGE.values()) == stages
    s = t.new_state()
    for m in t.stage_missions("compare"):
        s["done"][m.id] = "2026-12-09T14:00:00+00:00"
    assert t.earned(s) == ["comparer"]


def test_the_family_question_names_the_attribute(claims_facts):
    f = dict(claims_facts, attribute_effect=(
        "case:Product", "Home", "Travel", 9.0, 3.0, 3.0))
    for mid, i in (("family", 0), ("case_split", 1)):
        q = t.by_id(mid).questions[i]
        assert t.question_text(q, f).startswith(
            "Which product group's cases take longest")
        assert t.question_text(q, {}) == q.text
    q = t.by_id("slowest").questions[0]
    assert t.question_text(q, f) == q.text
    # The claims sample's own attribute: no "product_group group".
    q = t.by_id("family").questions[0]
    for attr in ("Product_Group", "case:Product_Group", "product group"):
        f = dict(claims_facts, attribute_effect=(attr, "Pet", "Property",
                                                 9.0, 3.0, 3.0))
        assert t.question_text(q, f).startswith(
            "Which product group's cases take longest"), attr


def test_a_mission_that_left_the_catalogue_is_dropped_on_loading(
        claims_facts):
    """*Keep the complete cases* was in previews only (never released): a
    progress file that has it loads without it, and without credit for
    the mission that took its place."""
    s = _some_progress(claims_facts)
    s["done"]["complete_cases"] = "2026-12-09T14:00:00+00:00"
    back = t.load(t.dump(s))
    assert "complete_cases" not in back["done"]
    assert not t.is_done(back, "variants")


# ---- one name to import, whatever the files behind it (#308) -----------------

NAMES = """ALL APP_URL BADGES BADGE_STAGE CARD_SIZE CASE CASE_FILES CSV_COLUMNS EVENTS
FIT_TARGET Facts MAGIC MISSIONS Mission OPENS_ITS_LOG PALETTE Question
REPO_URL SAMPLE WIDE adopt answer ask badges_svg by_id
completed completed_at completion_date counts dashboard_baseline
dashboards_count detected dump earned events_csv facts handover_facts
has_progress is_done journey_svg leave load log_facts merge mission_for_tip
mission_rows new_state next_mission on_log performers_hidden praise
question_text record refresh retry share_card_svg share_links share_png_island
share_text skip solved stage_counts stage_label stage_missions start
summary_html wants_lists why""".split()


def test_everything_is_still_reached_through_the_one_module():
    missing = [n for n in NAMES if not hasattr(t, n)]
    assert not missing, missing
    # The list it offers is that list, each name once, and nothing public
    # is left out of it: a name dropped from ``__all__`` by accident would
    # still be an attribute.
    assert sorted(t.__all__) == sorted(NAMES)
    assert len(set(t.__all__)) == len(t.__all__)
    public = {n for n in vars(t) if not n.startswith("_")}
    assert public - {"annotations"} == set(NAMES)


def test_the_tips_lead_to_the_missions_they_led_to():
    """The links as they were when they were one table (0.10.0rc7): a
    mission now names its tips, and the lookup by tip is derived."""
    assert _tip_missions() == {
        "main_variants": "variants", "rename": "rename",
        "pseudonymise": "pseudonymise", "performers": "columns",
        "map_costs": "price", "cost_hotspot": "price", "decompose": "maps",
        "heat_map": "slowest", "rework": "case_slow", "costs": "case_cost",
        "non_fitting": "case_unfit", "top_variant": "scenarios",
        "simulate": "scenarios", "handover": "case_handover",
        "handover_pair": "case_handover", "profile": "performers",
        "dashboard": "dashboard", "effect": "family", "family": "family",
        "compare_pair": "family", "split_advisor": "case_split",
        "split_by": "split", "save": "save", "extra:0": "wide_table"}
    # Several tips may lead to one mission.
    assert sum(1 for m in _tip_missions().values() if m == "family") == 3


def test_each_tip_is_named_by_one_mission_only():
    """Two missions naming one tip would not show in the lookup, which
    keeps the last: count the claims, not the result."""
    owners = {}
    for m in t.ALL:
        for tip in m.tips:
            assert tip not in owners, (tip, owners.get(tip), m.id)
            owners[tip] = m.id
    assert owners == _tip_missions()
    assert len(owners) == sum(len(m.tips) for m in t.ALL) == 24


#: A progress file as a preview of 0.10 wrote it: events without an id, a
#: mission that has left the catalogue (``complete``), an event kind that no
#: longer exists (``hinted``), and the same answer twice in one second.
OLD_FILE = b"""PM4Py-UCM tutorial progress 1
eNrNk8FKAzEQhl9lyUmxhUk0i829ZwW9iUjsjm0gm12T0ApL393MQmTDWlB66SVkJv/k+ydMBtZ0
DpmqBrbp2t5ipIAJEPWSiyWHZ1gpkArgBiCtbFGxrkf3FjSpf9FCoQ22O2CIc52Y6I5JiHt0MSTd
y8AajNpYqmH5hALiYkOp1oRgOpeT2Qzxot6Orh5SnhIz9L2SqwI95X1yVclFDVBdebPdxevCgHbh
gP58C+UrXZ6FgpjH4gKQPxM65T167LXHU0j5N+TOuDkvD+8Ut/7qrTYnO6zP6/D/xOIfvSaNRe0d
+nFY+LvY3DZ3KD9qKne6HW980i2F+7Tnx2/+Zhbo
"""


def test_a_progress_file_of_an_earlier_preview_still_loads():
    s = t.load(OLD_FILE)
    assert (s["learner"], s["name"]) == ("a1b2c3d4e5f6", "Sam")
    # The mission that left the catalogue is not counted as done ...
    assert s["done"] == {"open_sample": "2026-12-10T09:00:00+00:00",
                         "slowest": "2026-12-10T09:20:00+00:00"}
    assert t.counts(s) == (2, len(t.ALL))
    assert s["active"] is None and s["answers"] == {}
    # ... its events stay in the activity log, an unknown kind does not.
    assert [(e["mission"], e["event"]) for e in s["events"]] == [
        ("open_sample", "opened"), ("open_sample", "answered"),
        ("open_sample", "answered"), ("open_sample", "completed"),
        ("complete", "completed"), ("slowest", "completed")]
    assert not any("id" in e for e in s["events"])
    # Two identical attempts stay two, and loading twice adds nothing.
    mine = t.new_state()
    assert t.merge(mine, s) == 2 and len(mine["events"]) == 6
    assert t.merge(mine, t.load(OLD_FILE)) == 0 and len(mine["events"]) == 6
    assert mine["learner"] == "a1b2c3d4e5f6"
    assert "Sam" in t.summary_html(mine) and "complete" in t.events_csv(mine)
    assert t.load(t.dump(mine))["done"] == s["done"]


# ---- working time (the checkpoint's trial case file, #305) --------------------

def _two_clock_log():
    """Worked out by hand. Three cases, each *Assess* then *Pay*, with start
    and end times. *Assess* runs from Friday 6 March 2026 at 16:00 to
    Monday 9 March at 10:00: 66 hours around the clock, and on a calendar
    of weekdays from 09:00 to 17:00 the last hour of Friday and the first
    of Monday, 2 hours. *Pay* runs on the Monday from 11:00 to 12:00: one
    hour on either clock."""
    import pandas as pd
    rows = []
    for case in ("c1", "c2", "c3"):
        rows.append((case, "Assess", "2026-03-06 16:00", "2026-03-09 10:00"))
        rows.append((case, "Pay", "2026-03-09 11:00", "2026-03-09 12:00"))
    df = pd.DataFrame(rows, columns=["case:concept:name", "concept:name",
                                     "start_timestamp", "time:timestamp"])
    for col in ("start_timestamp", "time:timestamp"):
        df[col] = pd.to_datetime(df[col], utc=True)
    return df


def test_the_slowest_activity_on_both_clocks_by_hand():
    from pm4py_ucm.util.timing import BusinessCalendar
    week = BusinessCalendar(
        week={day: "09:00-17:00" for day in range(5)}).to_dict()
    df = _two_clock_log()
    # Around the clock: no comparison is computed.
    wall = t.log_facts(df)
    assert wall["tut_slowest"][0] == ("Assess", 66 * 3600.0)
    assert "tut_slowest_clocks" not in wall
    # On the working clock: the same activity, on both.
    working = t.log_facts(df, calendar=week)
    assert working["tut_slowest"][0] == ("Assess", 2 * 3600.0)
    assert working["tut_slowest_clocks"] == ("Assess", 7200.0, 237600.0)


def test_the_working_time_case_file_on_the_hand_made_log():
    m = t.by_id("case_clock")
    # The first question needs no log: 2 working hours, against 66 around
    # the clock, 18 with the weekend alone taken out, 16 for two full days.
    assert t.ask(m, {}, 0) is None
    options, right = t.ask(m, {"has_log": True}, 0)
    assert right == "2 h" and sorted(options) == ["16 h", "18 h", "2 h",
                                                  "66 h"]
    f = {"has_log": True, "sample": t.SAMPLE, "working_clock": True,
         "tut_slowest_clocks": ("Assess", 7200.0, 237600.0)}
    options, right = t.ask(m, f, 1)
    # 2 h; 66 h = 2.8 d unchanged; 5/7 of it = 2.0 d; a third of it = 22 h.
    assert right == "2.0 h"
    assert sorted(options) == ["2.0 d", "2.0 h", "2.8 d", "22 h"]
    assert t.question_text(m.questions[1], f) == (
        "Assess is the slowest activity: around the clock, its median time "
        "is 2.8 d. What is it on the working clock?")
    assert t.detected(m, f) == "durations are counted on the working clock"


def test_the_working_time_question_waits_for_the_working_clock():
    m = t.by_id("case_clock")
    both = {"tut_slowest_clocks": ("Assess", 7200.0, 237600.0)}
    assert t.detected(m, dict(both, working_clock=False)) is None
    assert t.ask(m, dict(both, working_clock=False), 1) is None
    assert t.ask(m, {"working_clock": True}, 1) is None
    # Until then it is asked without naming the activity.
    assert t.question_text(m.questions[1], {}) == m.questions[1].text


def test_on_the_claims_sample_working_time_is_no_fixed_share(claims_facts):
    name, working, wall = claims_facts["tut_slowest_clocks"]
    assert name == claims_facts["tut_slowest"][0][0]
    assert 0 < working < wall
    options, right = t.ask(t.by_id("case_clock"), claims_facts, 1)
    assert right == g._dur(working) and len(options) == 4


# ---- a mission played again (the release review of 15 December 2026) -------------

def test_a_mission_played_again_keeps_its_first_completion():
    """A mission is done on the day it was first done. Playing it again
    is recorded as events; it used to move the completion to the second
    day, and merging an older file then moved it back: the summary's
    dates changed with no new event. Merging takes the earliest, so the
    engine keeps the earliest too."""
    from datetime import datetime, timezone
    from ucm_app import tutorial as t
    from ucm_app.tutorial_present import mission_rows
    state = t.new_state()
    days = [datetime(2026, 12, d, tzinfo=timezone.utc) for d in (2, 3)]
    facts = {"has_log": True, "sample": t.SAMPLE, "renamed": True}
    earlier = None
    for day in days:
        t.start(state, "rename", now=day)
        assert t.refresh(state, facts, now=day) == "rename"
        state["active"] = None
        if earlier is None:
            earlier = t.load(t.dump(state))
    first = state["done"]["rename"]
    assert first == earlier["done"]["rename"]
    before = mission_rows(state)
    t.merge(state, earlier)
    assert mission_rows(state) == before
    assert state["done"]["rename"] == first
    # Both plays are in the history.
    completed = [e for e in state["events"]
                 if e.get("mission") == "rename" and e.get("event") == "completed"]
    assert len(completed) == 2


# ---- sharing a completed tutorial (#346) --------------------------------------

def _all_done(last="2026-12-15T03:30:00+00:00"):
    """Every mission done, the last one at ``last`` (UTC)."""
    s = t.new_state()
    for m in t.ALL:
        s["done"][m.id] = "2026-12-01T10:00:00+00:00"
    s["done"][t.ALL[-1].id] = last
    return s


def _grow_catalogue(monkeypatch):
    """The catalogue with one more case file, everywhere it is read."""
    import dataclasses
    from ucm_app import tutorial_catalogue, tutorial_engine
    extra = dataclasses.replace(t.ALL[-1], id="case_new",
                                title="A case file added later")
    grown = t.ALL + (extra,)
    for module in (tutorial_catalogue, tutorial_engine, t):
        monkeypatch.setattr(module, "ALL", grown)
    monkeypatch.setattr(tutorial_catalogue, "_BY_ID",
                        {m.id: m for m in grown})
    return grown


def test_completion_is_every_mission_of_the_catalogue_as_it_is(monkeypatch):
    """Nothing partial, and no fixed number: a mission added to the
    catalogue is not done until it is done too."""
    s = _all_done()
    assert t.completed(s) and t.completed_at(s) == "2026-12-15T03:30:00+00:00"
    almost = dict(s, done={k: v for k, v in s["done"].items()
                           if k != t.ALL[0].id})
    assert not t.completed(almost) and t.completed_at(almost) is None
    assert t.completion_date(almost) is None
    assert not t.completed(t.new_state())
    grown = _grow_catalogue(monkeypatch)
    assert t.counts(s) == (len(grown) - 1, len(grown))
    assert not t.completed(s) and t.completion_date(s) is None
    s["done"]["case_new"] = "2026-12-20T09:00:00+00:00"
    assert t.completed(s)
    assert t.completion_date(s) == "20 December 2026"
    assert f"all {len(grown)} missions" in t.share_text(s)


def test_the_date_is_the_learner_s_day_of_the_last_mission():
    from zoneinfo import ZoneInfo
    s = _all_done("2026-12-15T03:30:00+00:00")
    assert t.completion_date(s) == "15 December 2026"           # UTC
    assert t.completion_date(s, ZoneInfo("America/Toronto")) == \
        "14 December 2026"
    assert t.completion_date(s, dt.timezone(dt.timedelta(hours=9))) == \
        "15 December 2026"
    # The first completion of each mission counts: the last of them is
    # the day everything was done, whatever the order of the catalogue.
    s["done"][t.ALL[0].id] = "2026-12-31T12:00:00+00:00"
    assert t.completion_date(s) == "31 December 2026"


def test_the_card_says_what_was_completed():
    import xml.etree.ElementTree as ET
    s = _all_done()
    s["name"] = "Ada Lovelace"
    s["active"] = t.ALL[3].id
    svg = t.share_card_svg(s, "0.10.0rc8", "15 December 2026")
    root = ET.fromstring(svg)
    assert (root.get("width"), root.get("height")) == tuple(
        str(n) for n in t.CARD_SIZE) == ("1200", "630")
    assert "Tutorial completed" in svg
    assert "Version 0.10.0rc8" in svg and "15 December 2026" in svg
    assert f">{len(t.ALL)}</text>" in svg
    for _bid, title, *_rest in t.BADGES:
        assert f"{title} ✓" in svg, title            # every badge, earned
    assert svg.count("✓ ") == len(t.ALL)               # every mission ticked
    assert "pm4py-ucm.streamlit.app" in svg
    assert "github.com/ProcessMining-uOttawa/pm4py-ucm" in svg
    # No name, no learner id, nothing about being certified.
    assert "Ada" not in svg and s["learner"] not in svg
    assert "certif" not in svg.lower()
    # Light whatever the app's theme, and no mission highlighted.
    assert t.PALETTE["dark"][0] not in svg
    assert f'fill="{t.PALETTE["light"][1]}"' not in svg


def test_the_two_links_open_the_sites_own_pages_with_the_text():
    from urllib.parse import parse_qs, urlsplit
    s = _all_done()
    text = t.share_text(s)
    assert "completed the PM4Py-UCM tutorial" in text
    assert f"all {len(t.ALL)} missions" in text
    assert t.APP_URL in text and t.REPO_URL in text
    assert len(text) <= 300                           # Bluesky's limit
    assert "free, open-source process mining tool" in text
    assert "BPMN" in text and "Use Case Maps" in text
    # The text to copy says more, and keeps the addresses.
    full = t.share_text(s, long=True)
    assert full.startswith(text.split(" A free")[0]) and len(full) > 500
    for feature in ("BPMN 2.0", "scenarios", "families of models", "costs",
                    "hand-over", "offline", "Python script", "privacy"):
        assert feature in full, feature
    assert t.APP_URL in full and t.REPO_URL in full
    links = t.share_links(text)
    blue = urlsplit(links["bluesky"])
    assert (blue.scheme, blue.netloc, blue.path) == (
        "https", "bsky.app", "/intent/compose")
    assert parse_qs(blue.query) == {"text": [text]}
    # Every reserved character encoded: the addresses inside the text
    # cannot end the parameter.
    assert "%3A%2F%2Fpm4py-ucm.streamlit.app%2F" in blue.query
    assert " " not in links["bluesky"] and "\n" not in links["bluesky"]
    assert "%0A" in blue.query
    linked = urlsplit(links["linkedin"])
    assert (linked.scheme, linked.netloc, linked.path) == (
        "https", "www.linkedin.com", "/sharing/share-offsite/")
    assert parse_qs(linked.query) == {"url": [t.REPO_URL]}
    assert linked.query == ("url=https%3A%2F%2Fgithub.com%2F"
                            "ProcessMining-uOttawa%2Fpm4py-ucm")


def test_the_png_is_made_in_the_browser_from_the_card():
    import base64
    svg = t.share_card_svg(_all_done(), "0.10.0", "15 December 2026")
    page = t.share_png_island(svg)
    assert base64.b64encode(svg.encode("utf-8")).decode("ascii") in page
    assert "c.width = 1200; c.height = 630;" in page
    assert 'download="pm4py-ucm-tutorial-completed.png"' in page
    assert '"image/png"' in page
    # Nothing leaves the browser.
    assert "fetch(" not in page and "XMLHttpRequest" not in page


def test_the_badges_follow_the_stages_that_earn_them():
    """The badge row sits under the journey's stages, on the card and in
    My journey: each badge under its stage (Codex's review of dafd43e
    found Detective under Share and Storyteller under the case files)."""
    from ucm_app import guide as _guide
    from ucm_app import tutorial_present as tp
    stages = [sid for sid, _ in _guide.STAGES] + [tp.CASE]
    assert [tp.BADGE_STAGE[b[0]] for b in tp.BADGES] == stages


def test_on_the_card_each_badge_sits_under_its_stage():
    """The share card draws the journey and the badges on one grid and
    one scale: a badge's centre and its stage's cross are at the same x
    once both are placed."""
    import re as _re
    svg = t.share_card_svg(_all_done(), "0.10.0", "15 December 2026")
    nested = _re.findall(r'<svg x="([\d.]+)" y="[\d.]+" [^>]*?'
                         r'width="([\d.]+)"[^>]*viewBox="0 0 ([\d.]+) ', svg)
    (jx, jw, jv), (bx, bw, bv) = nested[:2]
    assert (jx, jw, jv) == (bx, bw, bv)


def test_the_card_carries_the_logo_beside_its_title():
    """The app's logo at the top left, downscaled and embedded (the card
    is one file); the title moves right to make room."""
    svg = t.share_card_svg(_all_done(), "0.10.0", "15 December 2026")
    import re
    logo = re.search(r'<image x="34" y="18" [^>]*href="data:image/png;'
                     r'base64,([^"]+)"', svg)
    assert logo and len(logo.group(1)) < 120_000
    assert '<text x="166" y="92"' in svg
