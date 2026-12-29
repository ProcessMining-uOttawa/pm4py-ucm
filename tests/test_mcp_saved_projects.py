"""What a project saved by the MCP server costs once it is reopened, whom it
names, and what is said of it (#381). From the second review of that issue, with
additions; the data are synthetic."""
import io
from types import SimpleNamespace

import pandas as pd
import pytest

pytest.importorskip("pm4py")
pytest.importorskip("mcp")

from pm4py_ucm.algo.cost_model import MODEL_COST_COLUMN, CostModel, apply_cost_model
from pm4py_ucm.mcp import exports as E
from pm4py_ucm.mcp import settings as S
from pm4py_ucm.project.costing import priced
from pm4py_ucm.project.io import load, save_settings
from pm4py_ucm.project.schema import LogRef, ProjectDoc


def sample():
    start = pd.Timestamp("2026-01-05 09:00", tz="UTC")
    return pd.DataFrame({
        "case:concept:name": ["C"], "concept:name": ["A"],
        "start_timestamp": [start], "time:timestamp": [start + pd.Timedelta("2h")],
        "org:resource": ["Alice"], "handler": [42], "assistant": ["Bob"],
        "dept": ["Manager"]})


def config(**kw):
    return {**S.start_config(), "cost_columns": [], **kw}


def project(c, **extra):
    assert not S.checked_stored(c)
    d = ProjectDoc(LogRef("upload", "test.csv", "csv", ""), c, extra=extra)
    return load(save_settings(d))[0]


def bundle(d, protected=True):
    data = E.bundle(SimpleNamespace(log=sample(), doc=d), d, protected=protected)
    doc, (_, raw) = load(data)
    return doc, pd.read_csv(io.BytesIO(raw), parse_dates=["time:timestamp", "start_timestamp"])


def calendar(column, who, kind="resource"):
    return {"week": {"0": [["09:00", "17:00"]]},
            "shifts": {"day": {"week": {"0": [["09:00", "10:00"]]}}},
            "assign": [[kind, who, "day"]], "resource_column": column}


def amount(c, log):
    model = CostModel.from_dict(priced(c["cost_model"], c["business_calendar"]))
    return apply_cost_model(log, model)[MODEL_COST_COLUMN].iloc[0]


def check_cost(column, who, shift=False, step=None):
    model = CostModel.from_dict({"resource_column": column, "rows": [
        ["resource", who, 10], ["default", "", 2]]}).to_dict()
    c = config(cost_model=model, resource_attribute=column)
    if shift:
        model["hours"] = "calendar"
        c["business_calendar"] = calendar(column, who)
    if step:
        c["filter_spec"] = S._store_filters(S.Filters(pseudonymise=S.Privacy(**step)), [])
    c = S.protect(c, sample())
    assert amount(c, sample()) == (10 if shift else 20)
    reopened, csv = bundle(project(c))
    assert amount(reopened.config, csv) == amount(c, sample())


def test_standard_shift_control():
    check_cost("org:resource", "Alice", True)


def test_custom_text_shift_control():
    check_cost("assistant", "Bob", True)


def test_numeric_rate():
    check_cost("handler", "42")


def test_numeric_shift():
    check_cost("handler", "42", True)


def test_dropped_rate_column():
    check_cost("handler", "42", step={"attributes": {"handler": "drop"}})


def test_shifted_date_control():
    check_cost("handler", "42", step={"time_shift": True})


def test_protected_metadata():
    d = project(S.protect(config(), sample()), reviewer="PRIVATE_AUTHOR")
    saved = E.without_people(d)[0]
    reopened, _ = bundle(d)
    assert [b"PRIVATE_AUTHOR" in save_settings(x) for x in (saved, reopened)] == [False, False]


def test_normalized_calendar_kind():
    c = config(business_calendar=calendar("assistant", "Bob", "resource "))
    d = project(S.protect(c, sample()))
    saved = E.without_people(d)[0]
    reopened, _ = bundle(d)
    assert [b'"Bob"' in save_settings(x) for x in (saved, reopened)] == [False, False]


def test_default_rate_name():
    c = S.changed(config(), S.Changes.model_validate({"cost_model": {"rows": [
        {"kind": "default", "name": "Alice", "rate_per_hour": 8}]}}))
    c = S.protect(c, sample())
    assert "Alice" not in str(S.shown(c, protected=True)["cost_model"])


def test_core_column_override():
    c = config()
    c["filter_spec"] = S._store_filters(S.Filters(pseudonymise=S.Privacy(
        resources=False, attributes={"org:resource": "pseudonymise"})), [])
    _, csv = bundle(project(c), False)
    if csv["org:resource"].iloc[0] == "Alice":
        assert E.named(c, sample().columns)["performers"] != "pseudonyms"


def test_calendar_and_role_columns():
    c = config(resource_attribute="org:resource",
               business_calendar=calendar("assistant", "Bob"),
               cost_model={"role_column": "dept", "rows": [["resource", "Alice", 10]]})
    c["filter_spec"] = S._store_filters(S.Filters(pseudonymise=S.Privacy(
        resources=True, roles=True)), [])
    _, csv = bundle(project(c), False)
    who = E.named(c, sample().columns)
    assert csv["assistant"].iloc[0] == "Bob" and csv["dept"].iloc[0] == "Manager"
    assert (who["performers"], who["roles"]) == (E.PARTLY, E.AS_IS)


def test_manifest_describes_its_own_settings():
    import json
    c = config(cost_model={"rows": [["resource", "Alice", 10]]})
    c["filter_spec"] = S._store_filters(S.Filters(pseudonymise=S.Privacy(
        resources=True)), [])
    _, csv = bundle(project(c), False)
    result = SimpleNamespace(
        model=SimpleNamespace(mined=SimpleNamespace(log=csv), miner={}, split=None,
                              clustering=None),
        settings=c, kind="model", id="r", project_id="p", revision=1,
        log=project(c).log, log_sha256="test", arguments={}, versions={},
        shown=None)
    data = E.manifest(result, {"model.jucm": b""}, protected=False)
    info = json.loads(data)
    if b'"Alice"' in data:
        assert info["performers"] != "pseudonyms" or info.get("settings_may_name_people")


def test_mode_failure_reports_the_actual_folder():
    import os
    import tempfile
    from pathlib import Path
    from unittest.mock import patch
    from pm4py_ucm.mcp import policy as P
    if os.name != "posix":
        return
    with tempfile.TemporaryDirectory() as d:
        root = Path(d).resolve()
        policy = P.Policy.create(root, allow="export")
        with patch.object(os, "fchmod", side_effect=PermissionError("mode")):
            try:
                published, files = P.write_folder(policy, "batch", {"a": b"ok"})
            except (OSError, P.PolicyError) as exc:
                remaining = list(root.iterdir())
                assert not remaining or all(p.name in str(exc) for p in remaining)
            else:
                assert published.parent == root and files[0].read_bytes() == b"ok"


# ---- Additions -------------------------------------------------------------

@pytest.mark.parametrize("how", ["numeric", "dropped", "ranges", "moved"])
def test_a_protected_project_costs_the_same_when_reopened_protected(how):
    """The whole way: what a protected server saves, one opens again."""
    from pm4py_ucm.project import compute
    step = {"numeric": {}, "moved": {"time_shift": True},
            "dropped": {"attributes": {"handler": "drop"}},
            "ranges": {"attributes": {"handler": "bin"}}}[how]
    model = CostModel.from_dict({"resource_column": "handler", "rows": [
        ["resource", "42", 10], ["default", "", 2]]}).to_dict()
    c = config(cost_model={**model, "hours": "calendar"},
               resource_attribute="handler",
               business_calendar=calendar("handler", "42"))
    c["filter_spec"] = S._store_filters(S.Filters(
        pseudonymise=S.Privacy(**step)), [])
    if how != "ranges":         # which a protected server never makes of them
        c = S.protect(c, sample())

    def cost(cfg, log):
        ready = compute.analysed_log(log, cfg)
        return ready.log[list(ready.cost_columns)].sum().sum()
    assert cost(c, sample()) == 10
    reopened, csv = bundle(project(c), how != "ranges")
    again = S.protect(compute.complete(reopened.config), csv)
    assert cost(reopened.config, csv) == cost(again, csv) == 10


def test_numbers_that_name_people_get_one_pseudonym_each():
    """Ranges would mix people up, and their shifts would find nobody."""
    c = S.protect(config(resource_attribute="handler"), sample())
    how = dict(S.as_dict(dict(c["filter_spec"])["pseudonymise"])["attributes"])
    assert how["handler"] == "pseudonymise"
    how = dict(S.as_dict(dict(S.protect(config(), sample())["filter_spec"])[
        "pseudonymise"])["attributes"])
    assert how["handler"] == "bin"


def test_what_is_said_of_a_column_is_what_is_done_to_it():
    from pm4py_ucm.util.privacy import column_action, pseudonymise
    log = sample().assign(**{"org:role": "Clerk"})
    columns = ["case:concept:name", "concept:name", "org:resource",
               "org:role", "handler", "assistant"]
    for step in ({}, {"cases": False}, {"resources": False}, {"roles": True},
                 {"attributes": {c: "drop" for c in columns}},
                 {"attributes": {"handler": "bin", "assistant": "keep",
                                 "org:role": "pseudonymise"}},
                 {"attributes": {"assistant": "pseudonymise"}}):
        full = {"cases": True, **step}
        out, _mapping = pseudonymise(log, **full)
        for c in columns:
            done = ("drop" if c not in out else
                    "keep" if out[c].iloc[0] == log[c].iloc[0] else "changed")
            said = column_action(c, full)
            assert done == (said if said in ("drop", "keep") else "changed")


@pytest.mark.parametrize("how, said", [
    ("drop", "left out"), ("bin", "ranges"), ("pseudonymise", "pseudonyms")])
def test_left_out_and_ranges_are_not_called_pseudonyms(how, said):
    c = config(resource_attribute="handler")
    c["filter_spec"] = S._store_filters(S.Filters(pseudonymise=S.Privacy(
        attributes={"handler": how})), [])
    log = sample().drop(columns="org:resource")
    assert E.named(c, log.columns)["performers"] == said


def test_the_default_rates_of_several_dates_stay_apart():
    c = config(cost_model={"rows": [
        ["default", "Alice", 5], ["default", "Bob", 7, None, None,
                                  "2026-01-01"]]})
    c = S.protect(c, sample())
    reopened, csv = bundle(project(c))
    assert amount(reopened.config, csv) == amount(c, sample()) == 14
    assert "Alice" not in str(reopened.config)
    assert not S.checked_stored(reopened.config)


def test_the_settings_say_when_they_can_name_someone():
    rates = {"rows": [["resource", "Alice", 10]]}
    assert E.settings_may_name_people(config(cost_model=rates), False)
    assert not E.settings_may_name_people(config(cost_model=rates), True)
    assert not E.settings_may_name_people(config(), False)
    typed = config(filter_spec=[["attr_expr", 'attr("x") == "Alice"']])
    assert E.settings_may_name_people(typed, True)


@pytest.mark.parametrize("source", ["model", None])
@pytest.mark.parametrize("protected", [False, True])
@pytest.mark.parametrize("step", [
    {}, {"cases": False}, {"resources": False}, {"roles": True},
    {"time_shift": True}, {"case_jitter": 3},
    *({"attributes": {"handler": how}}
      for how in ("drop", "pseudonymise", "bin"))], ids=str)
def test_a_reopened_project_measures_the_same(step, protected, source):
    """Costs, durations and working times, for each privacy option."""
    import numpy as np

    from pm4py_ucm.project import compute
    from pm4py_ucm.util.timing import case_durations, worked_seconds
    one, logs = sample(), []
    for k in range(12):
        later = pd.Timedelta(days=k, hours=k % 5)
        logs.append(one.assign(**{
            "case:concept:name": f"C{k}", "handler": 40 + k % 3,
            "start_timestamp": one["start_timestamp"] + later,
            "time:timestamp": one["time:timestamp"] + later * 1.1}))
    log = pd.concat(logs, ignore_index=True)
    c = config(clock="working", resource_attribute="handler",
               business_calendar=calendar("handler", "41"),
               cost_model={**({"source": source} if source else {}),
                           "hours": "calendar", "resource_column": "handler",
                           "rows": [["resource", "41", 10],
                                    ["default", "", 2]]})
    c["filter_spec"] = S._store_filters(S.Filters(
        pseudonymise=S.Privacy(**step)), [])
    if protected:
        c = S.protect(c, log)

    def figures(cfg, data):
        got = compute.analysed_log(data, cfg)
        return [np.sort(np.asarray(v, float)) for v in (
            got.log[list(got.cost_columns)].sum(axis=1),
            case_durations(got.log, calendar=got.calendar),
            worked_seconds(got.log["start_timestamp"],
                           got.log["time:timestamp"], got.calendar,
                           frame=got.log))]
    # A model that does not say it is used is not.
    assert bool(figures(c, log)[0].sum()) is bool(source)
    doc = project(c)
    data = E.bundle(SimpleNamespace(log=log, doc=doc), doc,
                    protected=protected)
    reopened, (_, raw) = load(data)
    csv = pd.read_csv(io.BytesIO(raw), parse_dates=[
        "time:timestamp", "start_timestamp"])
    cfg = compute.complete(reopened.config)
    for before, after in zip(figures(c, log), figures(
            S.protect(cfg, csv) if protected else cfg, csv)):
        assert np.allclose(before, after, equal_nan=True)
