"""The comparison of two scenarios as one page (``algo.
scenario_picture``): what is marked, where, and what the file may hold."""
from __future__ import annotations

import re
import shutil
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

import pm4py_ucm
from pm4py_ucm.algo.discovery.scenarios import synthesis
from pm4py_ucm.algo.discovery.variants import clustering, parses
from pm4py_ucm.algo.scenario_evidence import (
    CaseAssignment,
    DurationSummary,
    compare_scenarios,
    differences_by_map,
    is_loop_control,
)
from pm4py_ucm.algo import scenario_picture as picture
from pm4py_ucm.objects.ucm.conversion import from_process_tree
from pm4py_ucm.objects.ucm.obj import UCM

needs_dot = pytest.mark.skipif(shutil.which("dot") is None,
                               reason="needs Graphviz")
SVG = "{http://www.w3.org/2000/svg}"


class Node:
    """A process tree written by hand, so that no miner decides its shape."""

    def __init__(self, label=None, operator=None, children=()):
        self.label, self.operator, self.children = label, operator, children


def seq(*c):
    return Node(operator="->", children=c)


def xor(*c):
    return Node(operator="X", children=c)


def loop(*c):
    return Node(operator="*", children=c)


def L(name):
    return Node(name)


def compared(tree, first, second, maps=False, roles=None):
    """Two cases, one trace each, as ``comparison_svg`` wants them."""
    rows = [("1", first), ("2", second)]
    options = {"decomposition": {"min_leaves_to_decompose": 2}
               if maps else "off"}
    ucm = from_process_tree.apply(tree, options)
    parsed = parses.build(rows, tree)
    groups = clustering.cluster(rows, tree, parses=parsed)
    made = synthesis.synthesize_scenarios(ucm, tree, groups, parses=parsed,
                                          describe_case_ids=False)
    runs = {r.scenario: r for r in pm4py_ucm.traverse_all(ucm)}
    names = {v.case_ids[0]: s.name
             for s, v in zip(made.scenarios, groups.variants)}
    durations = {names["1"]: DurationSummary(20, 20, 1301707.0),
                 names["2"]: DurationSummary(30, 12, 1371331.0)}
    return ucm, runs[names["1"]], runs[names["2"]], durations


def draw(case, reverse=False, assignment=CaseAssignment(100, 80, 20, 5),
         **kwargs):
    ucm, a, b, durations = case
    if reverse:
        a, b = b, a
    return picture.comparison_svg(ucm, a, b, durations, assignment, **kwargs)


def words(svg):
    return " | ".join("".join(t.itertext()) for t in ET.fromstring(svg).iter(
        SVG + "text"))


def by_map(case):
    ucm, a, b, durations = case
    return differences_by_map(ucm, compare_scenarios(ucm, a, b, durations),
                              a, b)


#: Work once or three times, and a stock that is really counted.
STOCK = seq(L("Open"), loop(seq(L("Work"), L("decrement_stock")), Node()),
            L("End"))
ONCE = ["Open", "Work", "decrement_stock", "End"]
THRICE = ["Open"] + ["Work", "decrement_stock"] * 3 + ["End"]

#: The two differ in one sub-process only.
DEEP = seq(L("Open"), seq(L("Check"), xor(seq(L("Pay"), L("Send")),
                                          seq(L("Refuse"), L("Tell")))),
           L("End"))
PAID = ["Open", "Check", "Pay", "Send", "End"]
REFUSED = ["Open", "Check", "Refuse", "Tell", "End"]


# ---- What is marked --------------------------------------------------------

@needs_dot
@pytest.mark.parametrize("maps", [False, True], ids=["flat", "maps"])
def test_loop_controls_go_and_real_activities_stay(maps):
    case = compared(STOCK, ONCE, THRICE, maps)
    assert any(is_loop_control(n) for m in case[0].maps for n in m.nodes)
    said = words(draw(case, max_loop_iterations=2))
    assert "decrement_stock" in said and "decrement_Loop" not in said
    assert "LoopEntryGuard" not in said and "\u00d73" in said
    assert "Repeated differently" in said and "Only in" not in said
    assert "repeated at most 2 times" in said.replace(" | ", " ")


@needs_dot
def test_reversing_the_pair_swaps_the_marks_and_nothing_else():
    case = compared(DEEP, PAID, REFUSED, True)
    one, two = words(draw(case)), words(draw(case, reverse=True))
    assert "Only in A: Pay, Send." in one and "Only in B: Pay, Send." in two
    assert "Only in B: Refuse, Tell." in one
    assert one.count("only A") == two.count("only B")
    assert "B took longer: its median is 19.3 hours" in one
    assert "A took longer: its median is 19.3 hours" in two


@needs_dot
def test_a_difference_in_a_sub_process_is_announced_by_its_parent():
    case = compared(DEEP, PAID, REFUSED, True)
    found = by_map(case)
    assert len(found) > 1 and not found[0].steps
    assert found[0].inside == 4 == sum(m.steps for m in found)
    said = words(draw(case))
    assert "4 differences inside its sub-processes" in said
    assert "4 differences inside" in said and "[+] map" in said
    numbers = {int(n) for n in re.findall(r"\[\+\] maps? (\d+)", said)}
    titles = {int(n) for n in re.findall(r"Map (\d+)\. ", said)}
    assert numbers <= titles == set(range(1, len(found) + 1))


def test_flat_and_decomposed_models_have_the_same_differences():
    def steps(case):
        return sorted((s.activity, kind) for m in by_map(case)
                      for kind, items in (("a", m.a_only), ("b", m.b_only))
                      for s in items)
    assert steps(compared(DEEP, PAID, REFUSED)) == steps(
        compared(DEEP, PAID, REFUSED, True)) != []


@needs_dot
def test_a_shortcut_without_a_step_is_a_difference_of_path():
    tree = seq(L("Open"), xor(Node(), L("Ask")), L("End"))
    case = compared(tree, ["Open", "End"], ["Open", "Ask", "End"])
    (only,) = by_map(case)
    assert [s.activity for s in only.b_only] == ["Ask"]
    assert not only.routing_only
    ucm, a, _b, durations = case
    same = compare_scenarios(ucm, a, a, durations)
    (none,) = differences_by_map(ucm, same, a, a)
    assert not none.differs


@needs_dot
def test_more_than_forty_differences_are_all_marked():
    many = [f"Step {i}" for i in range(41)]
    tree = seq(L("Open"), xor(L("Skip"), seq(*map(L, many))), L("End"))
    case = compared(tree, ["Open", "Skip", "End"], ["Open", *many, "End"])
    assert len(by_map(case)[0].b_only) == 41
    svg = draw(case)
    # One in the legend's box is a letter alone, so only the steps count.
    assert len(re.findall(r">only B<", svg)) == 41
    assert "and 29 more" in words(svg)


@needs_dot
def test_the_same_name_in_two_places_is_marked_where_it_differs():
    tree = seq(L("Review"), xor(seq(L("Review"), L("Sign")), L("Skip")),
               L("End"))
    case = compared(tree, ["Review", "Review", "Sign", "End"],
                    ["Review", "Skip", "End"])
    (m,) = by_map(case)
    assert [s.activity for s in m.a_only] == ["Review", "Sign"]
    assert m.a_only[0].elsewhere_in_other
    for reverse, who, other in ((False, "A", "B"), (True, "B", "A")):
        svg = draw(case, reverse=reverse)
        qualified = f"Review (at this place; {other} performs it elsewhere)"
        assert f"Only in {who}: {qualified}, Sign." in words(svg)
        assert qualified in ET.fromstring(svg).findtext(SVG + "desc")
        assert len(re.findall(f">only {who}, at this place<", svg)) == 1
        assert len(re.findall(f">only {who}<", svg)) == 1


@needs_dot
def test_an_incomplete_run_makes_the_marks_uncertain():
    ucm, a, b, durations = compared(DEEP, PAID, REFUSED)
    from pm4py_ucm.algo.scenario_traversal import TraversalProblem
    b.problems.append(TraversalProblem("blocked", b.scenario))
    said = words(draw((ucm, a, b, durations)))
    assert "only A?" in said and "only B?" not in said
    assert "The run of scenario B on the model was incomplete" in said
    assert "Only in A (uncertain, see the warning)" in said


@needs_dot
def test_an_incomplete_run_gives_the_fewest_repetitions():
    from pm4py_ucm.algo.scenario_traversal import TraversalProblem
    ucm, a, b, durations = compared(STOCK, ONCE, THRICE)
    a.problems.append(TraversalProblem("blocked", a.scenario))
    svg = draw((ucm, a, b, durations))
    assert "A \u00d71 or more, B \u00d72" in words(svg).replace(
        " | ", " ")
    assert "A may repeat steps more than shown" in words(svg).replace(
        " | ", " ")


# ---- The figures -----------------------------------------------------------

@needs_dot
def test_the_figures_say_what_they_are_a_share_of():
    said = words(draw(compared(DEEP, PAID, REFUSED), reference="r-12ab"))
    for text in ("20 cases, 20.0 % of the log", "30 cases, 30.0 % of the log",
                 "Median duration: 15.1 days", "Median duration: 15.9 days",
                 "over 12 cases with times", "Result r-12ab",
                 "50 cases in the two scenarios compared (50.0 %)",
                 "30 cases in other scenarios (30.0 %)",
                 "20 cases in no scenario (20.0 %)",
                 "Of these, 5 could not be judged",
                 "not shown to be the reason"):
        assert text in said, text


@needs_dot
def test_missing_and_scarce_times_are_said():
    ucm, a, b, _d = compared(DEEP, PAID, REFUSED)
    said = words(draw((ucm, a, b, {
        a.scenario: DurationSummary(8, 8, 60.0),
        b.scenario: DurationSummary(5, 0, None)})))
    assert "over 8 cases with times (few cases: weak evidence)" in said
    assert "Median duration: not available" in said
    assert "cannot be compared" in said and " 0 seconds" not in said


@needs_dot
def test_a_median_over_a_minority_of_the_cases_is_weak():
    ucm, a, b, _d = compared(DEEP, PAID, REFUSED)
    case = (ucm, a, b, {a.scenario: DurationSummary(100, 12, 60.1),
                        b.scenario: DurationSummary(20, 20, 60.3)})
    for reverse, who in ((False, "A"), (True, "B")):
        svg = draw(case, reverse, CaseAssignment(120, 120, 0, 0))
        assert words(svg).count("under half of the cases: weak") == 1
        said = ET.fromstring(svg).findtext(SVG + "desc")
        assert (f"The median of {who} is weak evidence: under half of the "
                "cases (12 measured of 100)") in said
        # Medians that round to the same second: the gap is not "0 seconds".
        assert "median is 200 milliseconds above" in words(svg)


@pytest.mark.parametrize("measured, cases, weak", [
    (0, 5, True), (9, 9, True), (10, 10, False), (10, 20, False),
    (10, 21, True), (12, 100, True)])
def test_one_rule_says_what_weak_evidence_is(measured, cases, weak):
    assert bool(DurationSummary(cases, measured, 1.0).weakness) is weak


@needs_dot
def test_equal_medians_are_only_that():
    ucm, a, b, _d = compared(DEEP, PAID, REFUSED)
    same = DurationSummary(20, 20, 60.0)
    assert "The medians are equal." in words(draw(
        (ucm, a, b, {a.scenario: same, b.scenario: same})))


def test_a_scenario_is_not_compared_with_itself():
    ucm, a, _b, durations = compared(DEEP, PAID, REFUSED)
    with pytest.raises(ValueError, match="two different"):
        draw((ucm, a, a, durations))


@pytest.mark.parametrize("seconds, said", [
    (0.2, "200 milliseconds"), (0.0004, "less than 1 millisecond"),
    (None, "not available"), (0, "0 seconds"), (90, "90 seconds"),
    (240, "4.0 minutes"), (69624, "19.3 hours"), (1301707, "15.1 days")])
def test_durations_in_words(seconds, said):
    assert picture.format_duration(seconds) == said


# ---- The file --------------------------------------------------------------

@needs_dot
def test_labels_are_text_whatever_they_hold():
    """Markup, Graphviz escapes and control characters of a log do nothing."""
    odd = ["<b>bold</b>", "<script>alert(1)</script>", 'a & "b" \\N \\G',
           "bell\x07", "x" * 200, "<", "\u6ce8\u6587 \u00e9t\u00e9"]
    tree = seq(L("Open"), xor(seq(*map(L, odd)), L("Skip")), L("End"))
    case = compared(tree, ["Open", *odd, "End"], ["Open", "Skip", "End"])
    ucm = case[0]
    component = ucm.get_or_add_component("<i>Role</i> & co")
    node = next(n for n in ucm.maps[0].nodes if isinstance(n, UCM.RespRef))
    ref = UCM.ComponentRef(cont_def=component)
    ucm.maps[0].add_cont_ref(ref)
    node.cont_ref = ref
    svg = draw(case)
    said = words(svg)
    for text in ("<b>bold</b>", "<script>alert(1)</script>", "bell",
                 "\u6ce8\u6587", "<i>Role</i> & co", "are cut"):
        assert text in said, text
    assert "\\N" in said and "\\G" in said
    assert "x" * 81 not in svg


@needs_dot
def test_the_file_stands_alone_and_says_nothing_of_the_machine():
    svg = draw(compared(DEEP, PAID, REFUSED, True))
    root = ET.fromstring(svg)
    tags = {e.tag.replace(SVG, "") for e in root.iter()}
    assert tags <= {"svg", "g", "title", "desc", "rect", "text", "circle",
                    "ellipse", "path", "polygon", "polyline", "a", "style"}
    names = {a for e in root.iter() for a in e.attrib}
    assert not [a for a in names if a.lower().startswith("on")
                or a == "style"]
    links = {e.get("href") for e in root.iter(SVG + "a")}
    assert links and all(re.fullmatch(r"#map-\d+", x) for x in links)
    assert set(re.findall(r"https?://[^\"' <]+", svg)) == {
        "http://www.w3.org/2000/svg"}
    assert "<!--" not in svg and not re.search(r"\bn\d{9,}", svg)
    assert root.get("role") == "graphics-document document"
    ids = [e.get("id") for e in root.iter() if e.get("id")]
    assert len(ids) == len(set(ids))
    assert {"#" + i for i in ids} >= links
    assert {i for i in ids if not i.startswith("map-")} == {
        "pm-desc", "pm-title"}
    said = root.find(SVG + "desc").text
    assert "Only in A: Pay, Send." in said and "B took longer" in said


@needs_dot
def test_the_model_is_not_changed_and_the_drawing_repeats(tmp_path):
    case = compared(STOCK, ONCE, THRICE, True)
    before, after = tmp_path / "a.jucm", tmp_path / "b.jucm"
    pm4py_ucm.write_ucm(case[0], str(before))
    first = draw(case)
    assert draw(case) == first
    pm4py_ucm.write_ucm(case[0], str(after))

    def content(path):          # the export writes when it was made
        return re.sub(rb'(created|modified)="[^"]*"', b"", path.read_bytes())
    assert content(before) == content(after)


def test_without_graphviz_the_error_is_its_own(monkeypatch):
    import graphviz
    case = compared(DEEP, PAID, REFUSED)

    def missing(*_a, **_k):
        raise graphviz.ExecutableNotFound(["dot"])
    monkeypatch.setattr(picture._dot, "pipe", missing)
    with pytest.raises(graphviz.ExecutableNotFound):
        draw(case)


@needs_dot
def test_from_a_log_no_case_is_named_and_performers_are_those_chosen():
    pytest.importorskip("pm4py")
    from pm4py_ucm.algo.cost import scenario_cases
    from pm4py_ucm.algo.scenario_evidence import (
        case_assignment, scenario_durations)
    from pm4py_ucm.algo.scenario_figures import element_figures
    rows = []
    for case, acts in (("SECRET-1", ["Open", "Check", "End"]),
                       ("SECRET-2", ["Open", "Review", "End"])):
        for i, act in enumerate(acts):
            rows.append({"case:concept:name": case, "concept:name": act,
                         "org:role": "Clerk", "org:resource": "Ann",
                         "time:timestamp": pd.Timestamp("2026-01-01", tz="UTC")
                         + pd.Timedelta(hours=i)})
    log = pd.DataFrame(rows)
    ucm, groups = pm4py_ucm.discover_scenarios(
        log, parameters={"resource_attribute": "org:role"},
        describe_case_ids=False)
    runs = pm4py_ucm.traverse_all(ucm)
    cases = scenario_cases(ucm, groups)
    for column, performer in (("org:role", "Clerk"), ("org:resource", "Ann")):
        figures = {name: element_figures(
            ucm, log, ids, parameters={"resource_attribute": column})
            for name, ids in {**cases, "": None}.items()}
        svg = picture.comparison_svg(
            ucm, runs[0], runs[1], scenario_durations(cases, log),
            case_assignment(groups), figures=figures)
        assert f"performer: {performer} 100%" in svg and "SECRET" not in svg
        assert ("Ann" in svg) is (performer == "Ann")


# ---- What pointing and clicking give ---------------------------------------

def observed(tree, first, second, maps=False, extra=()):
    """``compared``, with a log of those two traces and more, an hour a
    step, and its figures."""
    from pm4py_ucm.algo.scenario_figures import element_figures
    case = compared(tree, first, second, maps)
    ucm, a, b, _d = case
    start = pd.Timestamp("2026-01-01", tz="UTC")
    log = pd.DataFrame([
        {"case:concept:name": str(n), "concept:name": act,
         "org:role": "Clerk", "time:timestamp": start + pd.Timedelta(hours=i)}
        for n, acts in enumerate((first, second, *extra), 1)
        for i, act in enumerate(acts)])
    figures = {name: element_figures(
        ucm, log, ids, tree=tree,
        parameters={"resource_attribute": "org:role"})
        for name, ids in ((a.scenario, ["1"]), (b.scenario, ["2"]),
                          ("", None))}
    return case, figures


def tips(svg, kind):
    """The hover texts of the nodes, edges or clusters."""
    return [g.findtext(SVG + "title") for g in ET.fromstring(svg).iter(SVG + "g")
            if g.get("class") == kind and g.find(SVG + "title") is not None]


@needs_dot
def test_pointing_at_a_step_tells_what_the_cases_did():
    """Observed, so all three rounds, where the run stops at two."""
    case, figures = observed(STOCK, ONCE, THRICE)
    svg = draw(case, figures=figures)
    (tip,) = [t for t in tips(svg, "node") if t.startswith("Work\n")]
    one, two, every = tip.split("\n\n")[1:]
    assert one.startswith("Scenario A (1 case, few: weak evidence)\n")
    assert "1 executions" in one and "repeats" not in one
    assert two.startswith("Scenario B (1 case")
    assert "3 executions \u00b7 2 repeats (rework) \u00b7 in 1 cases" in two
    assert "performer: Clerk 100%" in two
    assert every.startswith("All 2 cases of the log\n")
    assert "4 executions" in every and "decrement_Loop" not in svg
    assert "Point at a step" in words(svg)
    assert "Point at a step" not in words(draw(case))


@needs_dot
def test_the_loops_counters_do_not_hide_waiting_times():
    case, figures = observed(STOCK, ONCE, THRICE)
    ucm, _a, b, _d = case
    assert any(is_loop_control(n) for m in ucm.maps for n in m.nodes)
    texts = figures[b.scenario].text
    after_open = [texts[id(c)] for m in ucm.maps for c in m.connections
                  if isinstance(c.source, UCM.RespRef)
                  and c.source.resp_def.name == "Open"]
    assert after_open and all("waiting time: mean 1.0h" in t
                              for t in after_open)
    paths = tips(draw(case, figures=figures), "edge")
    assert any("3 traversals\n   waiting time: mean 1.0h" in t for t in paths)
    # Going back is more frequent than coming in: that is not a share.
    assert not re.search(r"\((?:1[0-9][1-9]|[2-9]\d\d)% of", " ".join(paths))


@needs_dot
def test_a_scenario_that_does_not_come_here_gets_no_figures_from_elsewhere():
    tree = seq(L("Review"), xor(seq(L("Review"), L("Sign")), L("Skip")),
               L("End"))
    case, figures = observed(tree, ["Review", "Review", "Sign", "End"],
                             ["Review", "Skip", "End"])
    found = [t for t in tips(draw(case, figures=figures), "node")
             if t.startswith("Review\n")]
    assert len(found) == 2
    inner = next(t for t in found if "not at this place" in t)
    a, b, every = inner.split("\n\n")[1:]
    assert "1 times at this place; at all its places:" in a
    assert b.splitlines()[1:] == ["   not at this place"]
    assert "1 times at this place" in every and "3 executions" in every


@needs_dot
def test_clicks_go_down_to_a_map_and_back_up():
    case, figures = observed(DEEP, PAID, REFUSED, True)
    svg = draw(case, figures=figures)
    root = ET.fromstring(svg)
    parents = {child: parent for parent in root.iter() for child in parent}
    count = len(case[0].maps)
    downs = {}
    for link in root.iter(SVG + "a"):
        node = parents[parents[link]]
        if node.get("class") == "node":
            tip = node.findtext(SVG + "title")
            back = "Click: back to map" in tip
            assert tip.endswith(f"to map {link.get('href')[5:]}")
            downs.setdefault(back, []).append(link.get("href"))
    assert sorted(downs[False]) == [f"#map-{i}" for i in range(2, count + 1)]
    # Every map but the root has an end point that leads out of it.
    assert len(downs[True]) == count - 1 and "#map-1" in downs[True]


def test_the_figures_leave_the_model_and_its_overlay_alone():
    from pm4py_ucm.algo.scenario_figures import element_figures
    ucm, *_rest = compared(STOCK, ONCE, THRICE)
    log = pd.DataFrame({"case:concept:name": ["1"], "concept:name": ["Work"],
                        "time:timestamp": [pd.Timestamp("2026-01-01")]})
    pm4py_ucm.annotate_performance(ucm, log)

    def overlay():
        return [(m.name, m.value) for u in ucm.maps
                for e in [*u.nodes, *u.connections] for m in e.metadata]
    before = overlay()
    assert before
    element_figures(ucm, log.assign(**{"concept:name": "End"}))
    assert overlay() == before
