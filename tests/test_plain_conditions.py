"""The mined OR-fork conditions in plain language (issue #351)."""
import io

import pandas as pd
import pytest

from pm4py_ucm.algo.discovery.scenarios.decision_mining import AttributeSpec
from pm4py_ucm.algo.discovery.scenarios.plain_language import (
    describe_condition,
)

SPECS = {
    "Amount": AttributeSpec("case:Amount", "Amount", "integer",
                            scale_factor=100),
    "Channel": AttributeSpec("channel", "Channel", "enumeration",
                             enum_values=["Web", "Call_centre"],
                             enum_value_mapping={
                                 "Web": "Web", "Call_centre": "Call centre"}),
    "Urgent": AttributeSpec("urgent", "Urgent", "boolean"),
    "Age": AttributeSpec("age", "Age", "integer"),
}


@pytest.mark.parametrize("expr, words", [
    ("Amount > 500000 && Channel == Web",
     "when the Amount is above 5,000.00 and the channel is Web"),
    ("Channel != Call_centre", "when the channel is not Call centre"),
    ("Age > 17 && Age <= 65", "when the age is above 17 and at most 65"),
    ("Urgent == true", "when the urgent is true"),
    ("Channel == Web || Channel == Call_centre",
     "when the channel is Web or Call centre"),
    ("(Age <= 17 && Urgent == false) || Channel == Web",
     "when the age is at most 17 and the urgent is false; or the channel "
     "is Web"),
    ("Age <= 17 || Urgent == true",
     "when the age is at most 17, or the urgent is true"),
])
def test_a_condition_reads_as_a_sentence(expr, words):
    # The source name is used as the log has it, ``case:`` dropped.
    assert describe_condition(expr, SPECS) == words


def test_without_specs_the_expression_s_own_names_are_used():
    assert describe_condition("Amount > 500000") == \
        "when the Amount is above 500,000"


def test_lists_and_negations_of_values():
    assert describe_condition(
        "(Channel != Web && Channel != Call_centre)", SPECS) == \
        "when the channel is neither Call centre nor Web"


def test_true_false_and_unreadable():
    assert describe_condition("true").startswith("always")
    assert describe_condition("false").startswith("never")
    assert describe_condition("") is None
    assert describe_condition("f(x) + 1") is None


def test_a_variant_condition_is_said_not_to_be_a_rule():
    words = describe_condition("variant_id == v1 || variant_id == v3")
    assert words.startswith("not a rule about the case's data")
    assert "v1 or v3" in words


def test_the_report_carries_the_sentence_beside_the_formula():
    """Both in the exported table: the CSV's ``in_words`` column, from
    a real data-driven synthesis."""
    from pm4py_ucm.algo.discovery.scenarios import reports
    from pm4py_ucm.algo.discovery.scenarios.decision_mining import (
        OrForkMiningResult,
    )

    class Group:
        _mining_results = [
            OrForkMiningResult(1, 2, 0.9, 40, ["Amount"],
                               {0: "Amount <= 500000",
                                1: "Amount > 500000"}),
            OrForkMiningResult(2, 2, skipped_reason="inside_loop",
                               per_branch_expression={0: "true",
                                                      1: "false"}),
        ]
        _attribute_specs = SPECS

    buf = io.StringIO()
    reports.write_condition_mining_report(Group(), buf)
    df = pd.read_csv(io.StringIO(buf.getvalue()), keep_default_na=False)
    assert list(df["in_words"]) == [
        "when the Amount is at most 5,000.00",
        "when the Amount is above 5,000.00", "", ""]


def test_a_real_synthesis_says_its_conditions_in_the_log_s_words():
    pytest.importorskip("sklearn")
    import pm4py_ucm
    from pm4py.objects.process_tree.obj import Operator, ProcessTree as T
    from pm4py_ucm.algo.discovery.scenarios import reports
    from pm4py_ucm.algo.discovery.scenarios import synthesis
    from pm4py_ucm.algo.discovery.variants import clustering

    def leaf(a):
        return T(label=a)
    xor = T(operator=Operator.XOR, children=[leaf("A"), leaf("B")])
    tree = T(operator=Operator.SEQUENCE, children=[leaf("X"), xor, leaf("C")])
    for child in tree.children:
        child.parent = tree
    for child in xor.children:
        child.parent = xor
    rows = []
    for case, (cat, trace) in enumerate(
            [("low channel", "XAC")] * 20 + [("high", "XBC")] * 20):
        for j, act in enumerate(trace):
            rows.append({"case:concept:name": f"c{case}",
                         "concept:name": act,
                         "time:timestamp": pd.Timestamp("2026-01-01")
                         + pd.Timedelta(j, "s"),
                         "case:Category": cat})
    log = pd.DataFrame(rows)
    ucm = pm4py_ucm.convert_to_ucm(tree)
    group = synthesis.synthesize_scenarios(
        ucm, tree, clustering.cluster(log, tree),
        condition_strategy="data-driven", log=log, emit_conditions=True)
    assert group._loop_counters == []      # no loop: no counter
    buf = io.StringIO()
    reports.write_condition_mining_report(group, buf)
    words = set(pd.read_csv(io.StringIO(buf.getvalue()))["in_words"])
    # The value as the log wrote it, with its space; the name without
    # ``case:``.
    assert words & {"when the Category is high",
                    "when the Category is low channel",
                    "when the Category is not high",
                    "when the Category is not low channel"}, words


def test_a_loop_counter_is_known_by_the_synthesis_s_names_not_a_prefix():
    """Codex's review of dafd43e: ``Loop_AmendDoc`` is what the synthesis
    names a counter, and a real attribute ``loop_length`` is not one."""
    assert describe_condition("Loop_AmendDoc > 0").startswith(
        "not a rule about the case's data: a count")
    assert describe_condition("loop_counter_7 <= 0").startswith(
        "not a rule")
    spec = {"loop_length": AttributeSpec("loop_length", "loop_length",
                                         "integer")}
    assert describe_condition("loop_length > 3", spec) == \
        "when the loop_length is above 3"
    # The synthesis's own inventory wins over names when it is given.
    assert describe_condition("Loop_X > 0", counters=[]) == \
        "when the Loop_X is above 0"
    assert describe_condition("Retries > 0", counters=["Retries"]).startswith(
        "not a rule")


@pytest.mark.parametrize("expr", ["Age > 5 + 3", "Age > f(x)",
                                  "Channel == 'Web'", "Age > 5 && 3 < Age"])
def test_only_supported_literals_are_said_in_words(expr):
    """Anything but a name compared with a number, an identifier or a
    boolean keeps its formula."""
    assert describe_condition(expr, SPECS) is None

