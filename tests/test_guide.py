"""🧭 Next steps (#194): the rule table, the ordering, and the rules on the
bundled samples (ClaimsPaymentLog, CitizenJourneys, Procure-to-Pay)."""
import os
import sys
import tempfile
import zipfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "web"))

from ucm_app import filterwin as fw  # noqa: E402  (no streamlit)
from ucm_app import guide as g  # noqa: E402
from ucm_app import views  # noqa: E402

SAMPLES = ROOT / "web" / "samples"
WINDOWS = {"open", "save", "cols", "cm", "filter", "rename", "overlay", "split",
           "decomp"}


# ---- the table is consistent ---------------------------------------------------

def test_every_rule_is_well_formed():
    ids = [r.id for r in g.RULES]
    assert len(ids) == len(set(ids)) and len(ids) >= 10
    view_names = {v.name for v in views.VIEWS}
    for r in g.RULES:
        assert r.stage in g.STAGE_IDS, r.id
        assert r.title and r.why and r.condition, r.id
        a = r.action
        assert a.label and (a.view or a.window), r.id
        assert a.view is None or a.view in view_names, r.id
        assert a.window is None or a.window in WINDOWS, r.id
        assert a.tab is None or (a.window == "filter"
                                 and a.tab in fw.TAB_IDS), r.id
    # Every stage has at least one card, in the journey's order.
    stages = [r.stage for r in g.RULES]
    assert set(stages) == set(g.STAGE_IDS)
    assert [g.STAGE_IDS.index(s) for s in stages] == sorted(
        g.STAGE_IDS.index(s) for s in stages), "rows out of stage order"


def test_no_rule_breaks_on_missing_facts():
    for r in g.RULES:
        ev = r.when({})
        assert ev is None or r.id == "open_log", r.id
    assert [c.id for c in g.suggest({})] == ["open_log"]
    assert g.journey({})[0] == ("open", "Open", "current")


def _full_facts(**over):
    """A session where every rule's condition holds."""
    f = dict(has_log=True, n_cases=1000, n_events=9000, n_activities=45,
             n_variants=400, top_start="A", top_end="Z",
             rare_endpoint_cases=50, repeat_events=30, repeat_cases=12,
             repeat_top="Save", near_duplicates=[("Save", "save")],
             interval=True, n_resources=12, repeat_exact=8,
             overlap_pairs=40,
             case_attributes=[("Channel", 3)], table_pending=True,
             mined=False, fit_ratio=0.7, n_unfit=300, n_maps=1, n_nodes=120,
             cost_columns=("cost",), views_seen=("Model", "Scenarios"),
             span_days=900, first_day="2021-01-04", last_day="2023-06-30",
             cycle_median=86400.0, cycle_p95=864000.0,
             slowest_activity=("Assess", 7200.0), rework_share=0.2,
             rework_top="Assess", cost_hotspot=("Assess", 0.4),
             top_variant_share=0.3, variants_80=12,
             handover_top=("Ann", "Bob", 0.41), busiest_performer=("Bob", 900),
             top_activity="Assess",
             attribute_effect=("Channel", "Email", "Web", 864000.0, 2.3,
                               375000.0),
             segment_example=("Channel", "Email"),
             cost_candidates=("cost",))
    f.update(over)
    return f


def test_every_rule_can_fire():
    fired = set()
    for f in (dict(has_log=False), _full_facts(),
              _full_facts(table_pending=False),
              _full_facts(table_pending=False, mined=True,
                          views_seen=("Model",)),
              _full_facts(table_pending=False, mined=True,
                          split_verdict=("Channel", "split")),
              _full_facts(table_pending=False, mined=True, ever_saved=True,
                          saved=False),
              _full_facts(table_pending=False, mined=True, cost_columns=(),
                          views_seen=("Model", "Family")),
              _full_facts(table_pending=False, mined=True, cost_columns=(),
                          performer_attr="org:role"),
              _full_facts(table_pending=False, mined=True, notation="BPMN",
                          dashboards=1, views_seen=("Dashboards",))):
        fired |= {r.id for r in g.RULES if r.when(f)}
    assert fired == {r.id for r in g.RULES}


# ---- ordering --------------------------------------------------------------------

def test_cards_follow_stage_then_table_order():
    f = _full_facts(table_pending=False, mined=True, views_seen=("Model",))
    cards = g.suggest(f, limit=50)
    assert {c.id for c in cards} == {r.id for r in g.RULES if r.when(f)}
    # Prepare is not done (no filter): its cards come first.
    assert cards[0].rule.stage == "prepare"
    four = g.suggest(f)
    assert len(four) == 4
    # Variety: four different destinations.
    dests = {(c.rule.action.view, c.rule.action.window, c.rule.action.tab)
             for c in four}
    assert len(dests) == 4
    # Once filtered, prepare is done: its cards fall behind the others.
    f2 = dict(f, filters_on=1)
    assert g.suggest(f2)[0].rule.stage != "prepare"


def test_every_context_is_a_real_view_or_window():
    view_names = {v.name for v in views.VIEWS}
    for r in g.RULES:
        for c in g.contexts(r):
            assert c in view_names or c in g.WINDOWS or c in g.PANELS, (
                r.id, c)
    # Every view and every complex window has cards of its own.
    for ctx in sorted(view_names) + ["filter", "overlay", "split", "decomp",
                                      "cols", "save", *g.PANELS]:
        assert any(ctx in g.contexts(r) for r in g.RULES), ctx


def test_context_cards_put_the_suggested_first():
    f = _full_facts(table_pending=False, mined=True, views_seen=("Model",),
                    renamed=True)
    rows = g.context_cards(f, "Model")
    ranks = [{"now": 0, "later": 1, "done": 2}[s] for _r, s, _t in rows]
    assert ranks == sorted(ranks)
    assert {r.id for r, _s, _t in rows} == {
        r.id for r in g.RULES if "Model" in g.contexts(r)}


def test_contextual_evidence_quotes_the_numbers():
    f = _full_facts(table_pending=False, mined=True)
    ev = {r.id: r.when(f) for r in g.RULES}
    assert ev["heat_map"] == ("*Assess* takes the longest: median 2.0 h of "
                              "service.")
    assert "41%" in ev["handover_pair"] and "*Ann*" in ev["handover_pair"]
    assert "2.3× longer" in ev["effect"] and "*Email*" in ev["effect"]
    assert "10×" in ev["cycle_outliers"] and "2.5 years" in ev["time_window"]
    assert '`attr("Channel") == "Email"`' in ev["segment"]
    assert "40%" in ev["cost_hotspot"]


def test_journey_states():
    f = _full_facts(table_pending=False, mined=True, filters_on=1,
                    views_seen=("Model", "Scenarios"))
    states = {sid: st for sid, _l, st in g.journey(f)}
    assert states["open"] == states["prepare"] == states["mine"] == "done"
    assert states["explain"] == "done"           # Scenarios visited
    assert states["compare"] == "current" and states["share"] == "todo"


def test_a_stage_with_nothing_to_do_is_not_next():
    f = _full_facts(table_pending=False, mined=True, rare_endpoint_cases=0,
                    repeat_events=0, near_duplicates=[], n_activities=10,
                    n_variants=40, span_days=100, cycle_p95=None,
                    segment_example=None)
    assert g.stage_done(f, "prepare")


def test_save_evidence():
    base = _full_facts(table_pending=False, mined=True)
    assert "not saved" in g.rule_by_id("save").when(dict(base, filters_on=2))
    assert g.rule_by_id("save").when(
        dict(base, filters_on=1, renamed=True)).startswith(
            "Filters and a rename are")
    assert g.rule_by_id("save").when(dict(base, saved=True)) is None
    assert g.rule_by_id("save").when(base).startswith("Nothing is saved")


def test_family_card_sets_the_attribute():
    f = _full_facts(table_pending=False, mined=True,
                    split_verdict=("Channel", "split or family"))
    card = next(c for c in g.suggest(f, 50) if c.id == "family")
    assert "one process with variations" in card.evidence
    assert card.rule.action.set(f) == {"cfg_family_attrs": ["Channel"]}


def test_near_duplicates():
    assert g.near_duplicates(["Send invoice", "send-invoice", "Pay",
                              "PAY ", "Ship"]) == [("Send invoice",
                                                    "send-invoice"),
                                                   ("Pay", "PAY ")]


# ---- the bundled samples ---------------------------------------------------------

def _xes(name):
    import pm4py
    path = SAMPLES / name
    if name.endswith(".zip"):
        with zipfile.ZipFile(path) as zf:
            member = next(n for n in zf.namelist() if n.endswith(".xes"))
            td = tempfile.mkdtemp()
            target = os.path.join(td, "log.xes")
            Path(target).write_bytes(zf.read(member))
            path = target
    return pm4py.convert_to_dataframe(pm4py.read_xes(str(path)))


def _p2p():
    df = pd.read_csv(SAMPLES / "Procure-to-Pay.csv").rename(columns={
        "Case ID": "case:concept:name", "Activity": "concept:name",
        "Complete Timestamp": "time:timestamp",
        "Start Timestamp": "start_timestamp", "Resource": "org:resource",
        "Role": "org:role"})
    for c in ("time:timestamp", "start_timestamp"):
        df[c] = pd.to_datetime(df[c], format="mixed")
    return df


def _mined(f, fit=0.9, **over):
    return dict(f, table_pending=False, mined=True, fit_ratio=fit,
                n_unfit=int((1 - fit) * f["n_cases"]), n_maps=2, n_nodes=50,
                views_seen=("Model",), **over)


@pytest.mark.skipif(not (SAMPLES / "ClaimsPaymentLog.zip").exists(),
                    reason="sample not present")
def test_claims():
    f = g.log_facts(_xes("ClaimsPaymentLog.zip"), [("Channel", 3)],
                    ["FixedCost", "ResourceCost"])
    assert f["n_cases"] == 5600 and f["interval"] and f["n_resources"] == 58
    assert f["repeat_events"] == 0 and f["rare_endpoint_cases"] == 0
    s = _mined(f, fit=0.89, cost_columns=("FixedCost", "ResourceCost"))
    ids = [c.id for c in g.suggest(s, 50)]
    # Nothing to clean: the guide goes straight to explaining the model.
    assert not {"complete_cases", "collapse_repeats", "simplify",
                "rename", "segment"} & set(ids)
    # The non-fitting card opens the Model view now, so the Scenarios
    # view's own card (the main paths) has its place among the four.
    assert [c.id for c in g.suggest(s)] == ["non_fitting", "heat_map",
                                            "costs", "top_variant"]
    # At 95 % or more it is done, and says so.
    assert "non_fitting" not in [c.id for c in g.suggest(
        _mined(f, fit=0.96), 50)]
    assert f["slowest_activity"][0] == "Inform Customer"
    assert f["handover_top"][:2] == ("Claims Manager-000011", "System-000001")
    assert 11 <= f["variants_80"] <= 13
    assert "split_advisor" in ids and "family" in ids
    assert g.journey(s)[3] == ("explain", "Explain", "current")


@pytest.mark.skipif(not (SAMPLES / "CitizenJourneys.xes.gz").exists(),
                    reason="sample not present")
def test_citizen_journeys():
    f = g.log_facts(_xes("CitizenJourneys.xes.gz"), [("Channel", 3)])
    assert f["n_activities"] == 437 and f["n_resources"] == 0
    ids = [c.id for c in g.suggest(_mined(f), 50)]
    assert ids[0] == "simplify"           # 437 activities first
    # Many legitimate starts and ends (55 services): not cut cases.
    assert "complete_cases" not in ids
    assert "handover" not in ids and "pseudonymise" not in ids


@pytest.mark.skipif(not (SAMPLES / "Procure-to-Pay.csv").exists(),
                    reason="sample not present")
def test_procure_to_pay():
    f = g.log_facts(_p2p())
    assert f["interval"] and f["n_resources"] > 1
    s = _mined(f, fit=0.75)
    ids = [c.id for c in g.suggest(s, 50)]
    assert "non_fitting" in ids and "handover" in ids
    # Low fit after looking at the scenarios: refine the filters.
    s2 = dict(s, views_seen=("Model", "Scenarios"))
    assert "refine" in [c.id for c in g.suggest(s2, 50)]


def test_the_journey_model_follows_the_table():
    sys.path.insert(0, str(ROOT / "tools"))
    from guide_journey_ucm import tree_text
    text = tree_text(g.STAGES, g.RULES)
    for r in g.RULES:
        assert r.title.replace("'", "") in text
    assert text.index("Open a log") < text.index("Keep complete") < text.index(
        "Save your work")


def test_the_docs_list_every_rule():
    text = (ROOT / "docs" / "next_steps.md").read_text(encoding="utf-8")
    missing = [r.title for r in g.RULES if f"| {r.title} |" not in text]
    assert not missing, f"docs/next_steps.md lacks: {missing}"


def test_every_stage_page_lists_all_its_steps():
    """Clicking a stage shows every card of it: suggested now, done (what
    was done) or not needed yet (when it would be) — so the first stages
    can always be entered again, and every feature found."""
    f = dict(has_log=True, log_name="claims.zip", mined=True, renamed=True,
             n_maps=3, fit_ratio=0.97, views_seen=("Model", "Scenarios"))
    for sid in g.STAGE_IDS:
        page = g.stage_cards(f, sid)
        assert [r.id for r, _s, _t in page] == [r.id for r in g.RULES
                                                if r.stage == sid]
        assert all(s in ("now", "done", "later") and t for _r, s, t in page)
    status = {r.id: s for sid in g.STAGE_IDS
              for r, s, _t in g.stage_cards(f, sid)}
    assert status["open_log"] == status["mine"] == status["rename"] == "done"
    assert status["decompose"] == "done" and status["non_fitting"] == "done"
    assert status["collapse_repeats"] == "later"
    later = dict(((r.id, t) for r, s, t in g.stage_cards(f, "prepare")
                  if s == "later"))
    assert later["collapse_repeats"].startswith("Suggested when:")


def test_the_docs_table_is_the_generated_one():
    sys.path.insert(0, str(ROOT / "tools"))
    from guide_journey_ucm import docs_table
    text = (ROOT / "docs" / "next_steps.md").read_text(encoding="utf-8")
    assert docs_table() in text.replace("\r\n", "\n"), (
        "regenerate with: python tools/guide_journey_ucm.py --docs")



def test_the_other_notation_is_offered_never_the_one_shown():
    for shown, offered, quiet in (("UCM", "bpmn", "ucm_notation"),
                                  ("BPMN", "ucm_notation", "bpmn")):
        f = _full_facts(table_pending=False, mined=True, notation=shown)
        assert g.rule_by_id(offered).when(f)
        assert g.rule_by_id(quiet).when(f) is None


def test_the_dashboards_panel_starts_with_how_to_build_one():
    f = _full_facts(table_pending=False, mined=True, dashboards=0,
                    views_seen=("Model", "Dashboards"))
    rows = g.context_cards(f, "Dashboards")
    first = [r.id for r, s, _t in rows[:2]]
    assert first == ["dashboard", "add_widget"]
    assert "Suggest" in rows[0][2] and "Add widget" in rows[1][2]
    # No card for a feature the app does not have (the LLM brief, #163).
    assert not any("LLM" in r.title for r in g.RULES)


def test_a_one_map_per_level_preview_is_centred_on_a_full_canvas():
    import re
    from ucm_app import decomp
    chain = [{"name": f"M{i}", "depth": i, "parent": i - 1 if i else None,
              "activities": 5, "stubs": 1} for i in range(8)]
    svg = decomp.outline_svg(chain)
    assert decomp.svg_width(svg) == 640          # the canvas, not the tree
    xs = [float(x) for x in re.findall(r'<rect x="([\d.]+)" y="[\d.]+" '
                                       r'width="132"', svg)]
    assert all(abs(x + 66 - 320) < 1 for x in xs)  # every box centred
    wide = ([{"name": "R", "depth": 0, "parent": None, "activities": 3,
              "stubs": 6}]
            + [{"name": f"C{i}", "depth": 1, "parent": 0, "activities": 4,
                "stubs": 0} for i in range(6)])
    assert decomp.svg_width(decomp.outline_svg(wide)) > 640


# ---- what a log's data does to the figures (a user's report, 2026-12-15) ---------

def _log(rows):
    import pandas as pd
    return pd.DataFrame(rows, columns=[
        "case:concept:name", "concept:name", "start_timestamp",
        "time:timestamp"]).assign(**{
            "start_timestamp": lambda d: pd.to_datetime(d["start_timestamp"]),
            "time:timestamp": lambda d: pd.to_datetime(d["time:timestamp"])})


def test_a_repeat_at_the_same_time_is_said_to_be_a_copy():
    """The same activity twice in a row is drawn as a loop. When the two
    rows carry the same time they are a row written twice, or a start row
    and an end row: the card that offers to collapse them says so."""
    f = g.log_facts(_log([
        ("c1", "A", "2026-03-02 09:00", "2026-03-02 10:00"),
        ("c1", "A", "2026-03-02 09:00", "2026-03-02 10:00"),   # a copy
        ("c1", "B", "2026-03-02 10:30", "2026-03-02 11:00"),
        ("c2", "A", "2026-03-02 09:00", "2026-03-02 10:00"),
        ("c2", "A", "2026-03-02 12:00", "2026-03-02 13:00"),   # done again
    ]))
    assert (f["repeat_events"], f["repeat_exact"]) == (2, 1)
    text = g._collapse_repeats(f)
    assert "2 back-to-back repeats" in text
    assert "1 of them carry the same time" in text
    assert "possibly duplicate rows" in text and "before collapsing" in text
    assert g._collapse_repeats(dict(f, repeat_exact=0)).count("same time") == 0
    rule = g.rule_by_id("collapse_repeats")
    assert "Model" in rule.where and rule.action.tab == "cleaning"


def test_overlapping_activities_are_counted_and_explained():
    """B starts before A ends in one case of two. The card says how many
    successions overlap and what that does: no wait, and order by end."""
    f = g.log_facts(_log([
        ("c1", "A", "2026-03-02 09:00", "2026-03-02 11:00"),
        ("c1", "B", "2026-03-02 10:00", "2026-03-02 12:00"),   # overlaps A
        ("c2", "A", "2026-03-02 09:00", "2026-03-02 10:00"),
        ("c2", "B", "2026-03-02 10:30", "2026-03-02 11:00"),
    ]))
    assert f["overlap_pairs"] == 1
    text = g._overlaps(f)
    assert "In 1 successions" in text and "counts as 0" in text
    assert g._overlaps(dict(f, overlap_pairs=0)) is None
    # Without start timestamps there is nothing to overlap.
    plain = g.log_facts(_log([
        ("c1", "A", None, "2026-03-02 11:00"),
        ("c1", "B", None, "2026-03-02 12:00")]))
    assert not plain.get("overlap_pairs")

