"""Rates and shifts keep their person when a shared project is reopened, and
refusals quote no value of the log (#381). From the fourth review of that issue,
with additions; the data are synthetic."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

pytest.importorskip("pm4py")
pytest.importorskip("mcp")

from pm4py_ucm.algo.cost_model import CostModel
from pm4py_ucm.mcp import exports as E
from pm4py_ucm.mcp import logs
from pm4py_ucm.mcp import policy as P
from pm4py_ucm.mcp import settings as S
from pm4py_ucm.project import privacy
from pm4py_ucm.util.privacy import export_check, pseudonymise
from pm4py_ucm.util.timing import BusinessCalendar, worked_seconds
from tests.test_mcp_shared_data import config, cost, doc, log, read, web


def calendar(who):
    return {"week": {"0": [["09:00", "17:00"]]},
            "shifts": {"short": {"week": {"0": [["09:00", "10:00"]]}}},
            "assign": [["resource", who, "short"]], "resource_column": "handler"}


def hours(c, frame):
    return list(worked_seconds(frame["start_timestamp"], frame["time:timestamp"],
                               BusinessCalendar.from_dict(c["business_calendar"]),
                               frame=frame) / 3600)


def check_people(people, who):
    c = config(who, None)
    c["business_calendar"] = calendar(who)
    source = pd.concat([log(person) for person in people], ignore_index=True)
    saved, frame = web(c, source)
    def outcomes(cfg, data):
        return (hours(cfg, data), CostModel.from_dict(cfg["cost_model"]).rates(data).tolist())
    assert outcomes(saved, frame) == outcomes(c, source)


def test_distinct_control():
    check_people(["007", "012"], "007")


def test_shift_cannot_spread():
    """The file would make them one person: it is not written."""
    with pytest.raises(privacy.NamesLost, match="'handler'.*pseudonymise"):
        check_people(["007", "7"], "7")


def test_absent_worker_cannot_take_over():
    check_people(["007"], "7")


def test_spare_rate():
    c = config("007", None)
    c["cost_model"]["rows"].append(["resource", "7", 5, None, None, None])
    assert not S.checked_stored(c)
    saved, frame = web(c, log("007"))
    assert not S.checked_stored(saved) and cost(saved, frame) == 20


def test_spare_assignment():
    c = config("007", None)
    cal = c["business_calendar"] = calendar("007")
    cal["shifts"]["long"] = {"week": {"0": [["09:00", "11:00"]]}}
    cal["assign"].append(["resource", "7", "long"])
    assert not S.checked_stored(c)
    saved, frame = web(c, log("007"))
    assert not S.checked_stored(saved, quote=False)
    assert hours(saved, frame) == [1]


def test_text_preserving_column():
    c = config("007", None)
    c["cost_model"]["resource_column"] = "case:concept:name"
    c["filter_spec"] = S._store_filters(S.Filters(pseudonymise=S.Privacy(cases=False)), [])
    source = log().assign(**{"case:concept:name": "007"})
    assert not S.checked_stored(c) and not S.problems(c, source)
    saved, frame = web(c, source)
    assert cost(saved, frame) == cost(c, source) == 20


def reshare(how, protected):
    c, frame = web(config(), log())
    c["filter_spec"] = S._store_filters(S.Filters(pseudonymise=S.Privacy(
        attributes={"cost:model": how})), [])
    if not protected:
        return web(c, frame)
    c = S.protect(c, frame)
    d = doc(c)
    return read(E.bundle(SimpleNamespace(log=frame, doc=d), d, protected=True))


def check_hidden(how, protected=True):
    c, frame = reshare(how, protected)
    assert c["cost_model"] is None
    assert "cost:model" not in frame or 20 not in frame["cost:model"].tolist()


def test_web_bin_control():
    check_hidden("bin", False)


def test_protected_drop_control():
    check_hidden("drop")


def test_protected_bin():
    check_hidden("bin")


def test_protected_pseudonymise():
    check_hidden("pseudonymise")


def test_export_check_treatment():
    _, frame = reshare("bin", False)
    report = export_check(frame, {"attributes": {"cost:model": "bin"}})
    assert report.columns.set_index("column").loc["cost:model", "treatment"] == "binned"


def test_bad_time_mapping_quotes_no_values():
    data = b"case,activity,end,who\n1,A,2026-01-01,Pat (RN)\n2,A,2026-01-02,Alice SECRET\n"
    try:
        logs.read("events.csv", data, 10000,
                  csv_columns=["case", "activity", "end", "", "", False, "who"])
    except logs.ReadError as exc:
        assert "SECRET" not in str(exc) and "Pat" not in str(exc)
    else:
        raise AssertionError("A column of names is not a timestamp")


def test_close_error_after_successful_rename():
    if os.name != "posix":
        return
    with TemporaryDirectory() as td:
        root = Path(td).resolve()
        p = P.Policy.create(root, allow="export")
        real_close, closed = os.close, []
        def close(fd):
            real_close(fd)
            closed.append(fd)
            if len(closed) == 1:
                raise OSError(5, "simulated error closing directory")
        with patch.object(os, "close", close):
            try:
                P.write_folder(p, "batch", {"report": b"complete"})
            except (OSError, P.PolicyError) as exc:
                assert (root / "batch/report").read_bytes() == b"complete"
                assert str(root / "batch") in str(exc)
        assert len(closed) == 2


# ---- Additions -------------------------------------------------------------

NAMES = ["007", "7", "NA", "x", "TRUE", "2026-01-05"]


def measured(c, frame):
    return (hours(c, frame),
            CostModel.from_dict(c["cost_model"]).rates(frame).tolist())


def reopened(data):
    from pm4py_ucm.project.io import load
    from pm4py_ucm.project.tables import read_event_log
    project, (_, raw) = load(data)
    return project.config, read_event_log(raw, "csv", project.log.csv_columns)


@pytest.mark.parametrize("column", ["handler", "org:resource"])
def test_every_name_keeps_its_rate_and_shift_or_nothing_is_written(column):
    """Two people of the log and a third in the tables only, all of them names
    that a CSV reader can change, with the reader that opens the project."""
    from itertools import combinations
    refused = kept = 0
    for people in combinations(NAMES, 2):
        for spare in (None, "7"):
            source = pd.concat([log(p) for p in people], ignore_index=True)
            source["case:concept:name"] = ["C1", "C2"]
            source["org:resource"] = source["handler"]
            c = config(people[0], None)
            c["filter_spec"] = S._store_filters(S.Filters(
                pseudonymise=S.Privacy(resources=False)), [])
            c["business_calendar"] = calendar(people[0])
            for table in (c["cost_model"], c["business_calendar"]):
                table["resource_column"] = column
            if spare not in (None, *people):
                c["cost_model"]["rows"].append(
                    ["resource", spare, 5, None, None, None])
            opts = dict(privacy.privacy_of(c["filter_spec"]))
            opts["attributes"] = {}
            frame, mapping = pseudonymise(source, **opts)
            try:
                data = privacy.pseudonymised_bundle(
                    doc(c), frame, mapping, "s.csv", original_log=source)
            except privacy.NamesLost:
                refused += 1
                continue
            saved, back = reopened(data)
            assert not S.checked_stored(saved)
            assert measured(saved, back) == measured(c, source), (
                people, spare)
            kept += 1
    assert kept > refused > 0


def test_pseudonyms_are_the_way_out():
    c = config("7", None)
    c["business_calendar"] = calendar("7")
    c["filter_spec"] = S._store_filters(S.Filters(pseudonymise=S.Privacy(
        attributes={"handler": "pseudonymise"})), [])
    source = pd.concat([log("007"), log("7")], ignore_index=True)
    assert measured(*web(c, source)) == measured(c, source)


@pytest.mark.parametrize("how", ["bin", "pseudonymise", "drop"])
def test_hiding_prices_is_kept_before_there_are_any(how):
    """Asked before the first prices, and again after other changes."""
    c = {**config(drop=None), "filter_spec": S._store_filters(S.Filters(
        pseudonymise=S.Privacy(attributes={"cost:model": how})), [])}
    for frame in (log(), log().assign(**{"cost:model": 20.0})):
        again = S.protect(S.protect(c, frame), frame)
        assert privacy.prices_hidden(again)


def test_protection_alone_never_hides_prices():
    """Also when the model is first off and then used."""
    frame = log().assign(**{"cost:model": 20.0})
    c = S.protect(S.start_config(), frame)
    c["cost_model"] = config()["cost_model"]
    assert not privacy.prices_hidden(S.protect(c, frame))


def test_the_check_tells_numbers_only_from_kept():
    frame = log().assign(fee=3.0, **{"cost:model": 20.0})
    seen = export_check(frame, {"attributes": {"fee": "numbers"}})
    treated = seen.columns.set_index("column")["treatment"]
    assert treated["fee"] == "numbers only"
    assert treated["cost:model"] == "kept (cost)"


TABLE = ("case,activity,end,who\n1,A,2026-01-01,Pat (RN)\n"
         "2,A,2026-01-02,Alice SECRET\n")


def test_no_client_reads_a_value_in_a_refusal(tmp_path):
    """A mapping given by mistake, and one that a project keeps."""
    import json

    from pm4py_ucm.project.schema import LogRef, ProjectDoc
    from tests.test_mcp_server import session
    (tmp_path / "events.csv").write_text(TABLE, "utf-8")
    for name, start in (("dates", "who"), ("gone", "Bob SECRET")):
        (tmp_path / f"{name}.ucmproj.json").write_text(json.dumps(ProjectDoc(
            LogRef("upload", "events.csv", "csv", "", csv_columns=[
                "case", "activity", "end", "", "", False, start]),
            S.start_config()).to_dict()), "utf-8")

    async def steps(call, client):
        said = [await client.call_tool("open_log", {
            "path": "events.csv", "columns": {
                "case": "case", "activity": "activity", "timestamp": "end",
                "start": "who"}})]
        for name in ("dates", "gone"):
            said.append(await client.call_tool("open_project", {
                "path": f"{name}.ucmproj.json", "log_path": "events.csv",
                "accept_other_log": True}))
        return [(r.is_error, r.model_dump_json()) for r in said]
    for protected in (True, False):
        for wrong, text in session(tmp_path, steps, policy={
                "allow": "analyse", "protected": protected}):
            assert wrong and "start" in text
            assert "SECRET" not in text and "Pat" not in text


def test_a_refused_bundle_writes_nothing(tmp_path):
    from tests.test_mcp_server import session
    pd.concat([log("007"), log("7")], ignore_index=True).assign(
        **{"case:concept:name": ["C1", "C2"]}).to_parquet(
            tmp_path / "sample.parquet")
    out = tmp_path / "out"
    out.mkdir()

    async def steps(call, client):
        _, opened, _ = await call("open_log", path="sample.parquet")
        wrong, _, text = await call(
            "update_settings", project=opened["project"],
            changes={
                "cost_model": {"resource_column": "handler", "rows": [
                    {"kind": "resource", "name": "7", "rate_per_hour": 10}]},
                "filter_spec": {"pseudonymise": {}}})
        assert not wrong, text
        r = await client.call_tool("save_project", {
            "project": opened["project"], "include_log": True})
        return r.is_error, r.model_dump_json()
    wrong, text = session(tmp_path, steps, policy={
        "allow": "export-log", "write_to": out})
    assert wrong and "Nothing was saved" in text and "pseudonymise" in text
    assert not list(out.iterdir())
