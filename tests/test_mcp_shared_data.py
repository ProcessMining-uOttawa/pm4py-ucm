"""What a shared project gives away, and what an export leaves on disk (#381).
From the third review of that issue, with additions; the data are synthetic."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

pytest.importorskip("pm4py")
pytest.importorskip("mcp")

from pm4py_ucm.algo.cost_model import CostModel, apply_cost_model
from pm4py_ucm.mcp import exports as E
from pm4py_ucm.mcp import policy as P
from pm4py_ucm.mcp import settings as S
from pm4py_ucm.project import compute, privacy, tables
from pm4py_ucm.project.io import load
from pm4py_ucm.project.schema import LogRef, ProjectDoc
from pm4py_ucm.util.privacy import pseudonymise


def log(handler=42):
    t = pd.Timestamp("2026-01-05 09:00", tz="UTC")
    return pd.DataFrame({"case:concept:name": ["C"], "concept:name": ["A"],
                         "start_timestamp": [t], "time:timestamp": [t + pd.Timedelta("2h")],
                         "org:resource": ["Alice"], "handler": [handler]})


def config(who="42", drop="handler"):
    c = S.start_config()
    model = CostModel.from_dict({"resource_column": "handler", "rows": [
        ["resource", who, 10], ["default", "", 2]]}).to_dict()
    c.update(cost_model=model, cost_columns=[], filter_spec=step(drop))
    return c


def step(drop):
    return S._store_filters(S.Filters(pseudonymise=S.Privacy(
        attributes={drop: "drop"} if drop else {})), [])


def doc(c):
    return ProjectDoc(LogRef("upload", "sample.csv", "csv", ""), c)


def read(data):
    project, (_, raw) = load(data)
    case, act, _, role, resource = project.log.csv_columns[:5]
    frame = tables.read_table_bytes(raw, "csv", text_cols=(case,),
                                    label_cols=(act, role, resource))
    for col in ("start_timestamp", "time:timestamp"):
        frame[col] = pd.to_datetime(frame[col])
    return project.config, frame


def web(c, original):
    opts = dict(privacy.privacy_of(c["filter_spec"]))
    opts["attributes"] = dict(opts["attributes"])
    frame, mapping = pseudonymise(original, **opts)
    return read(privacy.pseudonymised_bundle(doc(c), frame, mapping,
                                             "sample.csv", original_log=original))


def cost(c, frame):
    m = CostModel.from_dict(c["cost_model"])
    return apply_cost_model(frame, m)["cost:model"].iloc[0]


def test_frozen_price_control():
    c, frame = web(config(), log())
    assert c["cost_model"]["priced_in_log"] and cost(c, frame) == 20


def test_explicit_drop_on_second_share():
    c, frame = web(config(), log())
    c["filter_spec"] = step("cost:model")
    assert "cost:model" not in compute.analysed_log(frame, c).log
    _, second = web(c, frame)
    assert "cost:model" not in second


def test_inactive_model_should_not_add_prices():
    c = config()
    del c["cost_model"]["source"]
    assert not S.checked_stored(c)
    assert not compute.analysed_log(log(), c).cost_columns
    _, frame = web(c, log())
    assert "cost:model" not in frame


def test_numeric_looking_text_key_survives_csv():
    c, source = config("007", None), log("007")
    assert cost(c, source) == 20
    saved, frame = web(c, source)
    assert cost(saved, frame) == 20


def test_protected_mixed_cost():
    source = pd.concat([log()] * 10, ignore_index=True)
    source["TravelCost"] = ["3"] * 9 + ["Alice"]
    c = S.protect(compute.resolved({**S.start_config(), "cost_columns": None}, source), source)
    d = doc(c)
    _, frame = read(E.bundle(SimpleNamespace(doc=d, log=source), d, protected=True))
    assert "Alice" not in frame.to_csv(index=False)
    assert pd.to_numeric(frame["TravelCost"], errors="coerce").sum() == 27


def test_cost_selection_should_not_exempt_text():
    source = log().assign(assistant="Bob")
    c = S.changed(S.start_config(), S.Changes(cost_columns=["assistant"]))
    c = S.protect(c, source)
    if S.problems(c, source):
        return
    d = doc(c)
    _, frame = read(E.bundle(SimpleNamespace(doc=d, log=source), d, protected=True))
    assert "Bob" not in frame.to_csv(index=False)


def test_private_until_publication():
    if os.name != "posix":
        return
    with TemporaryDirectory() as td:
        root = Path(td).resolve()
        p = P.Policy.create(root, allow="export")
        real, observed = os.rename, []
        def observe(src, dst, **kw):
            observed.append((root / src).stat().st_mode & 0o777)
            return real(src, dst, **kw)
        with patch.object(os, "rename", observe):
            P.write_folder(p, "batch", {"report": b"ok"})
        assert observed == [0o700]


def test_verification_io_error_reports_published_path():
    if os.name != "posix":
        return
    with TemporaryDirectory() as td:
        root = Path(td).resolve()
        p = P.Policy.create(root, allow="export")
        actual = P.NewFolder._found
        def fail_after_rename(self):
            if self.published:
                raise OSError(5, "injected directory listing error")
            return actual(self)
        with patch.object(P.NewFolder, "_found", fail_after_rename):
            try:
                P.write_folder(p, "batch", {"report": b"ok"})
            except (P.PolicyError, OSError) as exc:
                assert (root / "batch/report").read_bytes() == b"ok"
                assert str(root / "batch") in str(exc)
            else:
                raise AssertionError("Unverified publication reported as successful")


# ---- Additions -------------------------------------------------------------

@pytest.mark.parametrize("how", ["drop", "bin", "pseudonymise"])
def test_hidden_prices_take_the_cost_model_with_them(how):
    """Whoever gets the project has neither the prices nor others."""
    c, frame = web(config(), log())
    c["filter_spec"] = S._store_filters(S.Filters(pseudonymise=S.Privacy(
        attributes={"cost:model": how})), [])
    assert privacy.prices_hidden(c)
    assert privacy.left_out(doc(c), None)["cost_model"]
    saved, second = web(c, frame)
    assert saved["cost_model"] is None
    assert "cost:model" not in second or 20 not in list(second["cost:model"])


def test_a_first_share_can_hide_prices_that_do_not_exist_yet():
    c = config(drop="cost:model")
    saved, frame = web(c, log())
    assert saved["cost_model"] is None and "cost:model" not in frame
    assert not privacy.prices_hidden(config())


def test_numbers_only():
    source = pd.concat([log()] * 3, ignore_index=True).assign(
        fee=["3", "Alice", None])
    out, mapping = pseudonymise(source, attributes={"fee": "numbers"})
    assert out["fee"].sum() == 3 and out["fee"].isna().sum() == 2
    assert "fee" not in set(mapping["column"])


def test_prices_of_an_active_model_are_not_put_in_ranges():
    """The log came with a column of prices, which the model computes again."""
    source = log().assign(**{"cost:model": 5.0})
    c = S.protect(config(drop=None), source)
    assert compute.analysed_log(source, c).log["cost:model"].tolist() == [20]


@pytest.mark.parametrize("people", [
    ["007", "012"], ["007", "7"], ["1e3", "x"], ["NA", "007"]])
def test_text_identifiers_keep_costs_and_shifts(people):
    from pm4py_ucm import BusinessCalendar
    from pm4py_ucm.util.timing import worked_seconds
    source = pd.concat([log(p) for p in people], ignore_index=True)
    c = config(people[0], None)
    c["business_calendar"] = {
        "week": {"0": [["09:00", "17:00"]]},
        "shifts": {"day": {"week": {"0": [["09:00", "10:00"]]}}},
        "assign": [["resource", people[0], "day"]],
        "resource_column": "handler"}
    saved, frame = web(c, source)

    def costs(cfg, data):
        return apply_cost_model(data, CostModel.from_dict(
            cfg["cost_model"]))["cost:model"].tolist()
    assert costs(c, source) == costs(saved, frame) == [20, 4]
    if people in (["007", "012"], ["1e3", "x"]):    # still told apart
        for cfg, data in ((c, source), (saved, frame)):
            assert list(worked_seconds(
                data["start_timestamp"], data["time:timestamp"],
                BusinessCalendar.from_dict(cfg["business_calendar"]),
                frame=data)) == [3600, 7200]


WHO = "Alice SECRET"
BROKEN = {
    "two rates": ({"cost_model": {"rows": [
        ["default", "", 1], ["resource", WHO, 1], ["resource", WHO, 2]]}},
        "cost_model: rows.3"),
    "a rate of no kind": ({"cost_model": {"rows": [[WHO, WHO, 1]]}},
                          "cost_model: rows.1"),
    "two calendars": ({"business_calendar": {
        "week": {"0": [["09:00", "17:00"]]},
        "shifts": {n: {"week": {"0": [["09:00", "10:00"]]}} for n in "ab"},
        "assign": [["resource", WHO, "a"], ["resource", WHO, "b"]]}},
        "business_calendar: assign.2"),
    "an unknown shift": ({"business_calendar": {
        "week": {"0": [["09:00", "17:00"]]},
        "assign": [["resource", WHO, WHO]]}}, "business_calendar: assign.1"),
    "a step twice": ({"dependencies": {"rows": [
        [WHO, [], None], [WHO, [], None]]}}, "dependencies: rows.2"),
    "an unknown field": ({"route_rules": {"rules": [{WHO: 1}]}},
                         "route_rules: rules.0"),
    "an unknown filter": ({"filter_spec": [[WHO, 1]]}, "filter_spec: (a"),
    "a privacy action": ({"filter_spec": [["pseudonymise", [
        ["attributes", [[WHO, WHO]]]]]]}, "filter_spec: pseudonymise"),
    "a word for a number": ({"noise_threshold": WHO}, "noise_threshold")}


@pytest.mark.parametrize("what", BROKEN)
def test_a_refused_project_is_not_quoted_when_protected(what):
    config_, where = BROKEN[what]
    c = {**S.start_config(), **config_}
    assert S.checked_stored(c)
    [said] = S.checked_stored(c, quote=False)
    assert "SECRET" not in said and said.startswith(where)


def test_the_answer_to_a_refused_project_names_nobody(tmp_path):
    import json

    from tests.test_mcp_server import session
    c = {**S.start_config(), **BROKEN["two rates"][0]}
    c["cost_model"]["source"] = "model"
    (tmp_path / "p.ucmproj.json").write_text(
        json.dumps(doc(c).to_dict()), "utf-8")
    log().to_csv(tmp_path / "sample.csv", index=False)

    async def steps(call, client):
        r = await client.call_tool("open_project", {
            "path": "p.ucmproj.json", "log_path": "sample.csv"})
        return r.is_error, r.model_dump_json()
    for protected in (True, False):
        wrong, everything = session(tmp_path, steps, policy={
            "allow": "analyse", "protected": protected})
        assert wrong and "cost_model" in everything
        assert ("SECRET" in everything) is not protected


def test_a_cost_without_amounts_is_refused():
    c = S.changed(S.start_config(), S.Changes(cost_columns=["org:resource"]))
    assert any("holds no amount" in p for p in S.problems(c, log()))


def test_files_are_not_read_again_for_each_name_taken(tmp_path, monkeypatch):
    policy = P.Policy.create(tmp_path, allow="export")
    for _ in range(5):
        P.write_folder(policy, "batch", {"a": b"1"})
    real, seen = P.NewFolder._holds, []
    monkeypatch.setattr(P.NewFolder, "_holds", lambda *a: (
        seen.append(1), real(*a))[1])
    folder, _files = P.write_folder(policy, "batch", {"a": b"1"})
    assert folder.name == "batch-6" and len(seen) == 1
