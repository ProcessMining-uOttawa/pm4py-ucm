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
WINDOWS = {"open", "save", "cols", "cm", "filter", "rename", "overlay",
           "split", "decomp"}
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
    f.update(t.handover_facts(f["_net"]))
    f["split_verdict"] = ("Channel", "split or family")
    f["case_attributes"] = (("Channel", 3), ("Region", 4), ("Product", 5))
    # A session that has done everything, on this log.
    f.update(log_name="ClaimsPaymentLog.zip", table_pending=False, mined=True,
             fit_ratio=0.96, n_unfit=224, n_maps=6, n_nodes=107,
             performer_attr="org:role", endpoints_on=True, renamed=True,
             privacy_on=True, overlay_heat=True, cost_columns=COSTS,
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
    assert t.ask(t.by_id("case_split"), f, 0) == (
        t.ask(t.by_id("case_split"), f, 0))
    assert sorted(t.ask(t.by_id("case_split"), f, 0)[0]) == [
        "Region", "case:Channel"]


def test_the_wide_case_file_reads_the_converted_log():
    f = {"has_log": True, "log_name": "ClaimsWide.csv", "n_cases": 5600,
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
    f = dict(claims_facts, log_name="ClaimsWide.csv", n_cases=400,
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
    assert page.count("setValue({") == 1 and "if (!answered)" in page


# ---- tips link to missions (#297) ---------------------------------------------

def test_tips_link_only_to_missions_that_exist():
    from ucm_app import tips
    src = tips.sources()
    assert set(src) == set(tips.all_tips())
    known = set(src.values())
    for source, mission in t.TIP_MISSIONS.items():
        assert source in known, f"{source}: no tip comes from it"
        assert t.by_id(mission) is not None, mission
    linked = [tip for tip in tips.all_tips() if t.mission_for_tip(tip)]
    assert len(linked) >= 20
    wide = next(tip for tip in tips.all_tips() if "wide table" in tip)
    assert t.mission_for_tip(wide).id == "wide_table"
    assert t.mission_for_tip("not a tip") is None
