"""What ``open_log`` makes of the columns it is given, and of names that could
each be the case or the activity. From a review of the branch that lets a
small model send a list."""
import json
import os
import time

import jsonschema
import pandas as pd
import pytest

pytest.importorskip("pm4py")
pytest.importorskip("mcp")

from tests.test_mcp_review import _session  # noqa: E402


def mixed(folder):
    (folder / "mix.csv").write_text(
        "Case ID,Case,Activity name,Event,Time\n"
        "1,A,One,X,2026-01-01\n1,B,One,Y,2026-01-02\n"
        "1,B,One,Z,2026-01-03\n", encoding="utf-8")


@pytest.mark.parametrize("protected", [False, True])
def test_competing_aliases_need_a_choice(tmp_path, protected):
    mixed(tmp_path)

    async def steps(call, client):
        correct = await call("open_log", path="mix.csv", columns={
            "case": "Case", "activity": "Event", "timestamp": "Time"})
        assert (correct["cases"], correct["activities"]) == (2, 3)
        return await client.call_tool("open_log", {"path": "mix.csv"})

    reply = _session(tmp_path, steps, protected=protected)
    assert reply.is_error, reply.content[0].text


@pytest.mark.parametrize("protected", [False, True])
def test_damaged_mapping_must_not_change_worksheet(tmp_path, protected):
    pytest.importorskip("openpyxl")
    data = pd.DataFrame({"Case": ["A", "B"], "Activity": ["X", "Y"],
                         "Time": ["2026-01-01", "2026-01-02"]})
    with pd.ExcelWriter(tmp_path / "book.xlsx", engine="openpyxl") as out:
        data.iloc[:1].to_excel(out, sheet_name="Example", index=False)
        data.to_excel(out, sheet_name="Study", index=False)
    mapping = dict(case="Case", activity="Activity", timestamp="Time",
                   sheet="Study")

    async def steps(call, client):
        good = await call("open_log", path="book.xlsx", columns=mapping)
        assert good["events"] == 2
        return await client.call_tool("open_log", {
            "path": "book.xlsx", "columns": json.dumps(mapping)[:-1] + ",}"})

    reply = _session(tmp_path, steps, protected=protected)
    assert reply.is_error, reply.content[0].text


def test_protected_retry_example_is_usable(tmp_path):
    (tmp_path / "other.csv").write_text(
        "Patient,Doctor,Date\n1,B,2026-01-01\n", encoding="utf-8")

    async def steps(call, client):
        return await client.call_tool("open_log", {"path": "other.csv"})

    reply = _session(tmp_path, steps, protected=True)
    text = reply.content[0].text
    assert reply.is_error and "Patient" not in text and "Doctor" not in text
    assert all(k in text for k in ("case", "activity", "timestamp")), text


def test_protected_validation_does_not_echo_unknown_caller_key(tmp_path):
    mixed(tmp_path)
    mapping = {"case": "Case", "activity": "Event", "timestamp": "Time",
               "Alice Williams": "unused"}

    async def steps(call, client):
        return await client.call_tool("open_log", {
            "path": "mix.csv", "columns": json.dumps(mapping)})

    reply = _session(tmp_path, steps, protected=True)
    assert reply.is_error
    assert "Alice Williams" not in reply.content[0].text


def test_schema_and_call_characterization(tmp_path):
    mixed(tmp_path)

    async def steps(call, client):
        listed = {t.name: t.input_schema for t in (await client.list_tools()).tools}
        for schema in listed.values():
            jsonschema.Draft202012Validator.check_schema(schema)
            assert "$ref" not in json.dumps(schema)
        full = json.loads((await client.read_resource(
            "pm4py-ucm://tools")).contents[0].text)
        mixed_up = {"path": "mix.csv", "columns": "null"}
        assert (await client.call_tool("open_log", mixed_up)).is_error
        (tmp_path / "mix.csv").write_text(
            "Case,Event,Time\nA,X,2026-01-01\nB,Y,2026-01-02\n")
        args = {"path": "mix.csv", "columns": "{}"}
        jsonschema.validate(args, listed["open_log"])
        assert (await client.call_tool("open_log", args)).is_error
        args["columns"] = json.dumps(dict(case="Case", activity="Event", timestamp="Time"))
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(args, full["open_log"]["input"])
        assert (await call("open_log", **args))["cases"] == 2
        args["columns"] = "null"
        a = await call("open_log", **args)
        assert a["project"] == (await call("open_log", path="mix.csv"))["project"]
        assert not any("ignored" in n for n in a["quality_notes"])

    _session(tmp_path, steps)


@pytest.mark.parametrize("value", [None, "3"])
def test_real_worker_receives_thread_setting(tmp_path, monkeypatch, value):
    from pm4py_ucm.mcp.engine import ProcessEngine
    from pm4py_ucm.mcp.limits import Limits
    from pm4py_ucm.mcp.policy import Policy
    key = "OPENBLAS_NUM_THREADS"
    if value is None:
        monkeypatch.delenv(key, raising=False)
    else:
        monkeypatch.setenv(key, value)
    target = tmp_path / "seen.txt"
    (tmp_path / "sitecustomize.py").write_text(
        "import os, pathlib\n"
        f"pathlib.Path({str(target)!r}).write_text(str(os.getenv({key!r})))\n",
        encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(
        [str(tmp_path), os.environ.get("PYTHONPATH", "")]))
    engine = ProcessEngine(Policy.create(tmp_path), Limits(spare=False))
    try:
        end = time.monotonic() + 60
        while not target.exists() or not target.stat().st_size:
            assert time.monotonic() < end
            time.sleep(.05)
        assert target.read_text() == (value or "1")
        assert os.getenv(key) == value
    finally:
        engine.close()


def _refused(tmp_path, columns, path="log.csv", first=False, **policy):
    async def steps(call, client):
        if first:       # its project must not be given instead of an error
            await call("open_log", path=path)
        return await client.call_tool("open_log", {
            "path": path, "columns": columns})
    reply = _session(tmp_path, steps, **policy)
    assert reply.is_error, reply.content[0].text
    return reply.content[0].text


@pytest.mark.parametrize("given", [
    ["Case", "Event", "Time", "Other"], "Case, other, Time",
    '["Case", "Other"', [{"case": "Other"}], "{'case': 'Other'}",
    "case=Other", '{"case": "Other",}'])
def test_a_list_that_could_mean_other_columns_is_refused(tmp_path, given):
    (tmp_path / "log.csv").write_text(
        "Case,Event,Time,Other\nA,X,2026-01-01,1\nB,Y,2026-01-02,2\n")
    text = _refused(tmp_path, given, first=True)
    assert "fields case, activity and timestamp" in text


def test_a_hidden_name_is_not_confirmed(tmp_path):
    """Asking for a name does not tell whether the table has it."""
    (tmp_path / "log.csv").write_text(
        "Case,Event,Time,Dr Rowan\nA,X,2026-01-01,1\nB,Y,2026-01-02,2\n")

    async def steps(call, client):
        return [(await call("open_log", path="log.csv", columns=[name]))[
            "project"] for name in ("Dr Rowan", "Dr Nobody")]
    one, other = _session(tmp_path, steps, protected=True)
    assert one == other
    assert "Rowan" not in _refused(tmp_path, ["Column 1"], protected=True)


@pytest.mark.parametrize("protected", [False, True])
def test_a_list_does_not_choose_a_worksheet(tmp_path, protected):
    pytest.importorskip("openpyxl")
    data = pd.DataFrame({"Case": ["A"], "Activity": ["X"],
                         "Time": ["2026-01-01"]})
    with pd.ExcelWriter(tmp_path / "book.xlsx", engine="openpyxl") as out:
        for sheet in ("First", "Dr Rowan"):
            data.to_excel(out, sheet_name=sheet, index=False)
    text = _refused(tmp_path, ["activity"], "book.xlsx", protected=protected)
    assert "several worksheets" in text
    assert ("Rowan" in text) is not protected


def test_the_columns_chosen_before_stay_chosen():
    from pm4py_ucm.project import tables as T
    wanted = {key: names for key, names, _optional in T.COLUMN_CANDIDATES}

    def pick(key, *columns):
        return T.autopick_column(list(columns), wanted[key],
                                 include_none=True, fallback_index=0)
    assert pick("csv_case", "Case ID", "Case") == "Case"
    assert pick("csv_activity", "Activity name", "Event") == "Event"
    assert pick("csv_case", "x", "Case ID") == "Case ID"
    assert pick("csv_activity", "x", "Activity name") == "Activity name"
    asked = T.competing_columns
    assert asked(["Case ID", "Case", "Activity", "Event"]) == {
        "csv_case": ["Case ID", "Case"]}
    assert asked(["Task", "activity_name"]) == {
        "csv_activity": ["Task", "activity_name"]}
    assert asked(["case:concept:name", "Case ID", "Case"]) == {}
    assert asked(["Case ID", "Activity", "Event"]) == {}
