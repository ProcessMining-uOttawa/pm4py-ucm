"""Codex, round 4 (a13e5ff): a blank or space-only performer is missing in
discovery, hand-over and the data-quality report too, and pd.NA in a list of
traces does not raise."""
import pandas as pd
import pm4py_ucm as u


def log():
    return pd.DataFrame(
        {
            "case:concept:name": ["1", "1"],
            "concept:name": ["A", "B"],
            "org:resource": ["   ", "Lake"],
            "org:role": ["Clerk", "Manager"],
            "time:timestamp": pd.date_range("2026-01-05", periods=2, tz="UTC"),
        }
    )


def test_whitespace_quality():
    notes = u.data_quality_report(log(), performer="org:resource")
    assert [(n.code, n.count) for n in notes] == [("no_performer", 1)]


def test_whitespace_handover():
    edges = u.discover_handover(log(), "org:resource,org:role", mode="trace").edges
    assert list(edges) == [("Clerk", "Lake")]


def test_whitespace_map():
    model = u.discover_ucm_inductive(
        log(), parameters={"resource_attribute": ["org:resource", "org:role"]}
    )
    assert {c.name for c in model.components} == {"Clerk", "Lake"}


def test_whitespace_trace_input():
    from pm4py_ucm.algo.discovery.resources.variants.activity_attribute import apply

    assert apply(
        [log().to_dict("records")], {"attribute_priority": ["org:resource", "org:role"]}
    ) == {"A": "Clerk", "B": "Lake"}


def test_internal_spaces_are_preserved():
    f = log()
    f["org:resource"] = ["Ann Lee", "Lake"]
    assert list(
        u.discover_handover(f, "org:resource,org:role", mode="trace").edges
    ) == [("Ann Lee", "Lake")]
    assert not u.data_quality_report(f, performer="org:resource")


def test_fallback_present():
    assert not u.data_quality_report(log(), performer="org:resource,org:role")


def test_nullable_trace():
    from pm4py_ucm.algo.discovery.resources.variants.activity_attribute import apply

    f = log()
    events = f.to_dict("records")
    events[0]["org:resource"] = pd.NA
    assert apply([events], {"attribute_priority": ["org:resource", "org:role"]}) == {
        "A": "Clerk",
        "B": "Lake",
    }
