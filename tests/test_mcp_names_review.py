"""What the review of the approved names found (#382), and stays fixed."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pandas as pd
import pytest

pytest.importorskip("pm4py")
pytest.importorskip("mcp")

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
