"""What the review of the approved names found (#382), and stays fixed."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pandas as pd
import pytest

pytest.importorskip("pm4py")
pytest.importorskip("mcp")

from pm4py_ucm.algo.dashboards import formula  # noqa: E402
from pm4py_ucm.mcp import analysis, exports, settings as S  # noqa: E402
from pm4py_ucm.mcp.approved import approved_settings  # noqa: E402
from pm4py_ucm.project import compute  # noqa: E402
from pm4py_ucm.project.io import load  # noqa: E402
from pm4py_ucm.project.schema import LogRef, ProjectDoc  # noqa: E402
from pm4py_ucm.util.approved_names import NamesError, approved_log, read_names  # noqa: E402


def source():
    return pd.DataFrame({
        "case:concept:name": [str(i) for i in range(20)],
        "concept:name": ["A"] * 20,
        "time:timestamp": pd.date_range("2026-01-01", periods=20, tz="UTC"),
        "lifecycle:transition": ["Checked by Dr Rowan"] * 10 + ["complete"] * 10,
    })


def describe(log, config):
    project = SimpleNamespace(id="p-12345678", revision=1, log=log)
    return analysis.describe(project, config, lambda v, *args: str(v))


def protected():
    log, shown = approved_log(source(), read_names(b"name,new_name\nA,Intake\n"))
    config = S.protect(compute.resolved(S.start_config(), log), log)
    return log, shown, config


def test_transition_answer():
    log, _, config = protected()
    assert "Rowan" not in describe(log, config).model_dump_json()


def test_transition_bundle():
    log, _, config = protected()
    doc = ProjectDoc(LogRef("upload", "log-123456.csv", "csv", ""), config)
    data = exports.bundle(SimpleNamespace(log=log, doc=doc), doc, protected=True)
    _, (_, csv) = load(data)
    assert b"Rowan" not in csv


def test_nested_currency_in_opened_project():
    log, shown, _ = protected()
    change = S.Changes.model_validate({"cost_model": {
        "currency": "Dr Rowan", "rows": [{"kind": "default", "rate_per_hour": 2}]}})
    cfg = S.changed(S.start_config(), change)
    if S.checked_stored(cfg, quote=False):
        return  # Refusing the project is also safe.
    cfg, _ = approved_settings(cfg, shown, translate=True)
    cfg = S.protect(compute.resolved(cfg, log), log)
    assert "Rowan" not in json.dumps(S.shown(cfg, protected=True))


def test_existing_activity_did_not_consent():
    names = read_names(b"name,new_name,merge\nA,Review,yes\nB,Review,yes\n")
    try:
        out, _ = approved_log(pd.DataFrame({"concept:name": ["A", "B", "Review"]}), names)
    except NamesError:
        return
    a, b, other = out["concept:name"]
    assert a == b == "Review" and other != a


def test_reapplying_names_preserves_bundle_labels():
    try:
        names = read_names(b"name,new_name\nA,B\nB,C\n")
        first, _ = approved_log(pd.DataFrame({"concept:name": ["A", "B"]}), names)
    except NamesError:
        return  # Rejecting ambiguous names up front is fine.
    again, _ = approved_log(first, names)
    assert list(again["concept:name"]) == list(first["concept:name"]) == ["B", "C"]


def test_event_measurement_does_not_authorise_case_column():
    log = source().assign(**{"case:reading": range(900, 920), "reading": 5})
    cfg = S.start_config()
    cfg["measurements"] = {"columns": [
        {"column": "reading", "unit": "mg", "counts_once_per": "event"}]}
    if any("measurements" in p for p in S.problems(cfg, log)):
        return  # An explicit refusal of ambiguity is fine.
    answer = describe(log, cfg)
    for row in [*answer.attributes, *answer.other_columns]:
        if getattr(row, "attribute", getattr(row, "column", "")) == "case:reading":
            assert row.unit is None and row.median is None


# -- the second review --------------------------------------------------

def events(*activities):
    return pd.DataFrame({
        "case:concept:name": [str(i) for i in range(len(activities))],
        "concept:name": activities,
        "time:timestamp": pd.date_range("2026-01-01", periods=len(activities), tz="UTC"),
    })


def test_generated_label_cannot_be_an_instruction_on_reopening():
    names = read_names(b"name,new_name\nActivity 1,Review\n")
    first, _ = approved_log(events("Activity 1", "Other", "Other"), names)
    again, _ = approved_log(first, names)
    assert first["concept:name"].tolist() == again["concept:name"].tolist()


def test_ambiguous_formula_does_not_select_the_other_case():
    log, shown = approved_log(events("A", "B"), read_names(b"name,new_name\nA,B\n"))
    cfg = S.start_config()
    cfg["filter_spec"] = [["attr_expr", 'count("B") > 0']]
    assert not S.checked_stored(cfg, quote=False)
    out, lost = approved_settings(cfg, shown, translate=True)
    expr = dict(out["filter_spec"]).get("attr_expr")
    if not expr:
        assert lost
        return
    mask = formula.evaluate(formula.parse(expr), {
        "count": lambda name: (log["concept:name"] == name).astype(float).to_numpy()
    }, len(log))
    assert list(mask) == [0, 1]


def test_names_only_preserves_custom_transition():
    raw = events("A").assign(**{"lifecycle:transition": "triaged"})
    log, shown = approved_log(raw, read_names(b"name,new_name\nA,Review\n"), strict=False)
    doc = ProjectDoc(LogRef("upload", "log.csv", "csv", ""), S.start_config())
    project = SimpleNamespace(log=log, shown=shown, doc=doc)
    _, (_, csv) = load(exports.bundle(project, doc, protected=False))
    assert b"Review" in csv and b"triaged" in csv


def test_non_string_model_currency_is_refused_or_removed():
    log, shown = approved_log(events("A"))
    cfg = S.start_config()
    cfg["cost_model"] = {"currency": ["Dr Rowan"], "source": "model",
                         "rows": [["default", "", 2, None, None, None]]}
    if S.checked_stored(cfg, quote=False):
        return
    out, _ = approved_settings(cfg, shown, translate=True)
    out = S.protect(out, log)
    doc = ProjectDoc(LogRef("upload", "log.csv", "csv", ""), out)
    project = SimpleNamespace(log=log, shown=shown, doc=doc)
    saved, _ = load(exports.bundle(project, doc, protected=True))
    assert "Rowan" not in json.dumps([S.shown(out, protected=True), saved.config])
