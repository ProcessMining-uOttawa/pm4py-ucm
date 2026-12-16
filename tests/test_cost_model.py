"""The cost model — stage 1 of cost analysis (issue #175).

Hand-computed expectations on a four-event log:

====  ========  =====  =======  ===============================  ========
case  activity  who    role     start → end                      hours
====  ========  =====  =======  ===============================  ========
1     A         Ann    Clerk    Mon 2024-01-01 09:00 → 11:00     2 (2)
1     B         Bob    Clerk    Fri 2024-01-05 16:00 → Mon 10:00 66 (2)
2     A         Cy     Manager  Thu 2024-02-01 10:00 → 10:30     0.5
2     C         Ann    Clerk    (no start) → Fri 2024-02-02 12:00 —
====  ========  =====  =======  ===============================  ========

(working hours Mon–Fri 09:00–17:00 in brackets). The model: default
10/h; Clerk 20/h, and 25/h from 2024-02-01; Manager 40/h; Bob 30/h (his
own rate wins over Clerk's); A costs 5 fixed; C costs 2 fixed and takes
0.25 h of work whatever its timestamps say.

* 24/7: 5 + 20×2 = 45 · 30×66 = 1980 · 5 + 40×0.5 = 25 · 2 + 25×0.25 = 8.25
* working hours: 45 · 30×2 = 60 · 25 · 8.25
"""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from pm4py_ucm.algo.cost_model import (
    MODEL_COST_COLUMN, CostModel, CostRow, apply_cost_model,
    check_cost_model, effective_cost_columns, rate_table, suggest_rates)
from pm4py_ucm.util.timing import WorkingHours, worked_seconds

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

T = pd.Timestamp


def _log():
    return pd.DataFrame({
        "case:concept:name": ["1", "1", "2", "2"],
        "concept:name": ["A", "B", "A", "C"],
        "org:resource": ["Ann", "Bob", "Cy", "Ann"],
        "org:role": ["Clerk", "Clerk", "Manager", "Clerk"],
        "start_timestamp": [T("2024-01-01 09:00"), T("2024-01-05 16:00"),
                            T("2024-02-01 10:00"), pd.NaT],
        "time:timestamp": [T("2024-01-01 11:00"), T("2024-01-08 10:00"),
                           T("2024-02-01 10:30"), T("2024-02-02 12:00")],
    })


ROWS = [
    ["default", "", 10, None, None, None],
    ["role", "Clerk", 20, None, None, None],
    ["role", "Clerk", 25, None, None, "2024-02-01"],
    ["role", "Manager", 40, None, None, None],
    ["resource", "Bob", 30, None, None, None],
    ["activity", "A", None, 5, None, None],
    ["activity", "C", None, 2, 0.25, None],
]


def _model(**kw):
    return CostModel(rows=ROWS, **kw)


def test_event_costs_at_24_7():
    assert list(_model().event_costs(_log())) == [45, 1980, 25, 8.25]


def test_event_costs_in_working_hours():
    got = _model(working_hours=WorkingHours()).event_costs(_log())
    assert list(got) == [45, 60, 25, 8.25]


def test_the_default_rate_covers_unknown_performers():
    log = _log().assign(**{"org:resource": "Zed", "org:role": "Intern"})
    # A: 5 + 10×2; B: 10×66; A: 5 + 10×0.5; C: 2 + 10×0.25
    assert list(_model().event_costs(log)) == [25, 660, 10, 4.5]


def test_without_a_default_unknown_performers_cost_their_fixed_part():
    model = CostModel(rows=[r for r in ROWS if r[0] != "default"])
    log = _log().assign(**{"org:role": "Intern", "org:resource": "Zed"})
    assert list(model.event_costs(log)) == [5, 0, 5, 2]


def test_no_start_and_no_working_time_is_the_fixed_part_only():
    log = _log().drop(columns=["start_timestamp"])
    # A: 5 (no time); B: 0; A: 5; C: 2 + 25×0.25 (its working time)
    assert list(_model().event_costs(log)) == [5, 0, 5, 8.25]


def test_activity_rows_follow_the_rename():
    got = _model().event_costs(_log(), rename_map={"A": "Alpha"})
    assert list(got) == [40, 1980, 20, 8.25]            # A's 5 gone
    renamed = CostModel(rows=[["activity", "Alpha", None, 5, None, None]])
    assert list(renamed.event_costs(_log(), rename_map={"A": "Alpha"})) \
        == [5, 0, 5, 0]


def test_apply_and_effective_columns():
    out = apply_cost_model(_log(), _model())
    assert list(out[MODEL_COST_COLUMN]) == [45, 1980, 25, 8.25]
    assert MODEL_COST_COLUMN not in _log().columns
    m = _model()
    assert effective_cost_columns(["X"], None) == ["X"]
    assert effective_cost_columns(["X"], m) == [MODEL_COST_COLUMN]
    m.source = "both"
    assert effective_cost_columns(["X"], m) == ["X", MODEL_COST_COLUMN]
    m.source = "log"
    assert effective_cost_columns(["X"], m) == ["X"]


def test_the_model_column_is_never_proposed_as_a_log_cost():
    from pm4py_ucm.algo.cost import detect_cost_columns
    out = apply_cost_model(_log().assign(ResourceCost=1.0), _model())
    assert detect_cost_columns(out) == ["ResourceCost"]


def test_overlay_reads_the_model_column():
    """Stage 0's consumers price with the model through its column."""
    from pm4py_ucm.algo.cost import cost_by
    out = apply_cost_model(_log(), _model())
    by_role = cost_by(out, [MODEL_COST_COLUMN], "org:role")
    assert by_role["Clerk"]["total"] == 45 + 1980 + 8.25
    assert by_role["Manager"]["total"] == 25


# ---- working hours ---------------------------------------------------------

@pytest.mark.parametrize("a, b, hours", [
    ("2024-01-05 16:00", "2024-01-08 10:00", 2),     # over a weekend
    ("2024-01-01 08:00", "2024-01-01 18:00", 8),     # before and after
    ("2024-01-06 10:00", "2024-01-07 15:00", 0),     # Saturday to Sunday
    ("2024-01-01 00:00", "2024-01-15 00:00", 80),    # two whole weeks
    ("2024-01-01 12:00", "2024-01-01 11:00", 0),     # backwards
])
def test_worked_hours(a, b, hours):
    assert WorkingHours().worked_seconds(T(a), T(b)) / 3600 == hours


def test_worked_seconds_is_24_7_without_working_hours():
    got = worked_seconds(pd.Series([T("2024-01-05 16:00")]),
                         pd.Series([T("2024-01-08 10:00")]))
    assert list(got / 3600) == [66]


def test_working_hours_read_a_time_zone():
    # 22:00 UTC on Sunday is 09:00 Monday in Sydney (UTC+11 in January).
    wh = WorkingHours(timezone="Australia/Sydney")
    a = pd.Series([T("2024-01-07 22:00", tz="UTC")])
    b = pd.Series([T("2024-01-08 00:00", tz="UTC")])
    assert list(wh.worked_seconds(a, b) / 3600) == [2]
    assert list(WorkingHours().worked_seconds(a, b) / 3600) == [0]


def test_working_hours_refuse_nonsense():
    with pytest.raises(ValueError):
        WorkingHours(start="17:00", end="09:00")
    with pytest.raises(ValueError):
        WorkingHours(days=())
    with pytest.raises(ValueError):
        WorkingHours(start="25:00")
    assert WorkingHours().describe() == "Mon–Fri 09:00–17:00"
    assert WorkingHours((0, 2, 4)).describe() == "Mon, Wed, Fri 09:00–17:00"


# ---- the model as data and as CSV ------------------------------------------

def test_dict_round_trip():
    m = _model(working_hours=WorkingHours(timezone="Europe/Paris"),
               currency="CAD", source="both")
    again = CostModel.from_dict(json.loads(json.dumps(m.to_dict())))
    assert again.to_dict() == m.to_dict()
    assert list(again.event_costs(_log())) == list(m.event_costs(_log()))


def test_csv_round_trip():
    text = _model().to_csv()
    assert text.splitlines()[0] == ("kind,name,rate_per_hour,fixed_cost,"
                                    "working_hours,valid_from")
    assert "role,Clerk,25,,,2024-02-01" in text
    assert "activity,C,,2,0.25," in text
    back = CostModel.from_csv(text)
    assert sorted(r.as_list() for r in back.rows) == \
        sorted(r.as_list() for r in _model().rows)


def test_csv_accepts_friendly_headers_and_bytes(tmp_path):
    text = ("﻿Kind,Name,Rate,Fixed,Hours,From\n"
            "role,Clerk,20,,,\n\n"
            "activity,A,,5,,\n")
    rows = CostModel.rows_from_csv(text.encode("utf-8"))
    assert [r.as_list() for r in rows] == [
        ["role", "Clerk", 20.0, None, None, None],
        ["activity", "A", None, 5.0, None, None]]
    path = tmp_path / "rates.csv"
    _model().to_csv(path)
    assert len(CostModel.from_csv(str(path)).rows) == len(ROWS)


@pytest.mark.parametrize("text, words", [
    ("name,rate\nClerk,20\n", "'kind'"),
    ("kind,name,rate\nboss,Al,20\n", "line 2"),
    ("kind,name,rate\nrole,Clerk,-1\n", "zero or more"),
    ("kind,name,rate\nrole,Clerk,abc\n", "not a number"),
    ("kind,name,rate\nrole,,20\n", "needs a name"),
    ("kind,name,rate,from\nrole,Clerk,20,someday\n", "not a date"),
    ("kind,name,fixed\nrole,Clerk,20\n", "only activities"),
    ("kind,name,rate\nactivity,A,20\n", "not a rate"),
])
def test_csv_errors_name_the_problem(text, words):
    with pytest.raises(ValueError, match=words):
        CostModel.rows_from_csv(text)


def test_duplicates_are_refused():
    with pytest.raises(ValueError, match="twice"):
        CostModel(rows=[["role", "Clerk", 1, None, None, None],
                        ["role", "Clerk", 2, None, None, None]])
    CostModel(rows=[["role", "Clerk", 1, None, None, None],
                    ["role", "Clerk", 2, None, None, "2024-01-01"]])


# ---- reading rates back, and the check -------------------------------------

def _priced(working_hours=None):
    """The log with a ResourceCost column the model's rates produced."""
    m = CostModel(rows=[r for r in ROWS if r[0] in ("role", "resource")
                        and not r[5]], working_hours=working_hours)
    return _log().assign(ResourceCost=m.event_costs(_log()).to_numpy())


def test_suggest_rates_reads_the_rates_back():
    rows = suggest_rates(_priced(), ["ResourceCost"])
    got = {(r.kind, r.name): r.rate_per_hour for r in rows}
    # Clerk: Ann (20/h, 2 events) beats Bob (30/h, 1 event); Bob differs.
    assert got == {("role", "Clerk"): 20.0, ("role", "Manager"): 40.0,
                   ("resource", "Bob"): 30.0}
    # Counted at 24/7, a log priced in working hours gives Bob a wrong rate.
    wh = WorkingHours()
    assert {(r.kind, r.name): r.rate_per_hour
            for r in suggest_rates(_priced(wh), ["ResourceCost"])}[
        ("resource", "Bob")] == round(60 / 66, 2)
    assert {(r.kind, r.name): r.rate_per_hour
            for r in suggest_rates(_priced(wh), ["ResourceCost"],
                                   working_hours=wh)}[("resource", "Bob")] \
        == 30.0
    assert suggest_rates(_priced().drop(columns=["start_timestamp"]),
                         ["ResourceCost"]) == []


def test_check_against_the_log():
    log = _priced(WorkingHours())
    m = CostModel(rows=suggest_rates(log, ["ResourceCost"],
                                     working_hours=WorkingHours()),
                  working_hours=WorkingHours())
    c = check_cost_model(log, m, ["ResourceCost"])
    assert (c["events"], c["agree"]) == (4, 4)
    assert c["model_total"] == pytest.approx(c["log_total"])
    m.working_hours = None                      # Bob's weekend now counts
    c = check_cost_model(log, m, ["ResourceCost"])
    assert c["agree"] == 3 and c["model_total"] > c["log_total"]
    assert check_cost_model(_log(), m, []) is None


def test_rate_table_lists_every_role_and_resource():
    rows = rate_table(_log(), _model())
    assert [(r["kind"], r["name"], r["events"], r["rate"]) for r in rows] == [
        ("role", "Clerk", 3, 20.0), ("role", "Manager", 1, 40.0),
        ("resource", "Ann", 2, None), ("resource", "Bob", 1, 30.0),
        ("resource", "Cy", 1, None)]
    assert rows[2]["role"] == "Clerk"


# ---- the app's pipeline, the project and the exported script ---------------

def _spec(model, **extra):
    from ucm_app.costwin import in_spec
    base = tuple(sorted(extra.items()))
    return in_spec(base, model.to_dict())


@pytest.mark.parametrize("which", [0, 1], ids=["app", "export"])
def test_the_app_prices_before_the_privacy_step(which):
    """Rates name the real performers; pseudonymisation comes after. The
    app's pipeline and the exported one (both exec'd from source: CI has no
    Streamlit) read the model from the spec alike."""
    from tests.test_filter_window import _pipelines
    _apply_log_filters = _pipelines()[which]
    spec = _spec(_model(), pseudonymise=(("cases", True), ("resources", True),
                                         ("roles", True)))
    out = _apply_log_filters(_log(), spec)
    assert list(out[MODEL_COST_COLUMN]) == [45, 1980, 25, 8.25]
    assert "Bob" not in set(out["org:resource"])


@pytest.mark.parametrize("which", [0, 1], ids=["app", "export"])
def test_a_merged_repeat_costs_what_its_parts_cost(which):
    from tests.test_filter_window import _pipelines
    _apply_log_filters = _pipelines()[which]
    log = _log()
    log.loc[1, "concept:name"] = "A"                 # A, A in case 1
    spec = _spec(CostModel(rows=[["activity", "A", None, 5, None, None]]),
                 collapse_repeats=(None, None, "merge", ()))
    out = _apply_log_filters(log, spec)
    assert list(out[MODEL_COST_COLUMN]) == [10, 5, 0]


def test_costwin_helpers():
    from ucm_app import costwin
    d = _model(source="both").to_dict()
    assert costwin.active({costwin.KEY: d}) == d
    assert costwin.active({costwin.KEY: dict(d, source="log")}) is None
    assert costwin.effective_columns(("X",), d) == ("X", MODEL_COST_COLUMN)
    spec = costwin.in_spec((("rename_map", (("A", "B"),)),), d)
    assert dict(spec)["cost_model"] == json.dumps(d, sort_keys=True)
    hash(spec)
    assert costwin.describe(d) == ("default 10/h · 3 role rates · "
                                   "1 resource rate · 2 activity entries · "
                                   "24/7")


def test_window_tables_round_trip_the_rows():
    from ucm_app import costwin
    inv = rate_table(_log())
    roles = costwin.performer_frame("role", inv, ROWS)
    res = costwin.performer_frame("resource", inv, ROWS)
    act_inv = costwin.activity_inventory(_log())
    assert [a["name"] for a in act_inv] == ["A", "B", "C"]
    assert act_inv[0]["hours"] == 1.25                   # median of 2, 0.5
    afr = costwin.activity_frame(act_inv, ROWS)
    assert list(roles["Name"]) == ["Clerk", "Manager", "Clerk"]   # + dated
    back = costwin.rows_from_frames(10, roles, res, afr)
    assert sorted(map(str, back)) == sorted(
        map(str, (CostRow(*r).as_list() for r in ROWS)))


def test_the_project_carries_the_model_and_privacy_translates_it():
    import pandas as pd
    from sessions import registry
    from sessions.privacy import _translate_cost_model
    p = next(p for p in registry.REGISTRY if p.id == "cost_model")
    assert p.widget == "cfg_cost_model"
    mapping = pd.DataFrame({"column": ["org:resource", "org:role"],
                            "original": ["Bob", "Clerk"],
                            "pseudonym": ["Resource 2", "Role 1"]})
    out = _translate_cost_model(_model().to_dict(), mapping)
    names = {(r[0], r[1]) for r in out["rows"]}
    assert ("resource", "Resource 2") in names and ("role", "Role 1") in names
    assert ("activity", "A") in names


def test_the_exported_script_prices_with_the_model(tmp_path):
    """The generated helpers apply COST_MODEL before the filters and hand
    the overlay its column."""
    from sessions.codegen import generate_script
    from sessions.schema import LogRef, ProjectDoc
    from sessions import registry

    cfg = {p.id: p.default for p in registry.REGISTRY}
    cfg.update(cost_model=_model().to_dict(), cost_columns=["ResourceCost"])
    doc = ProjectDoc(log=LogRef(source="upload", name="t.csv", kind="csv",
                                sha256="0" * 16), config=cfg)
    src = generate_script(doc)
    assert "COST_MODEL = {" in src and "'rows': [" in src
    head = src.split("\ndef run(")[0]
    ns = {"__name__": "generated"}
    exec(compile(head, "generated.py", "exec"), ns)
    out = ns["apply_log_filters"](_log(), ns["FILTER_SPEC"])
    assert list(out[MODEL_COST_COLUMN]) == [45, 1980, 25, 8.25]
    assert ns["cost_params"]() == {"cost_columns": [MODEL_COST_COLUMN]}
    ns["COST_MODEL"]["source"] = "both"
    assert ns["cost_params"]() == {"cost_columns": ["ResourceCost",
                                                    MODEL_COST_COLUMN]}
    ns["COST_MODEL"]["source"] = "log"
    assert MODEL_COST_COLUMN not in ns["apply_log_filters"](
        _log(), ns["FILTER_SPEC"]).columns


def test_rows_from_csv_reads_a_pathlib_path(tmp_path):
    """to_csv() writes to a Path; rows_from_csv() reads it back from one."""
    from pm4py_ucm.algo.cost_model import CostModel, CostRow
    m = CostModel(rows=[CostRow("role", "Clerk", 30.0)])
    m.to_csv(tmp_path / "rates.csv")
    assert CostModel.rows_from_csv(tmp_path / "rates.csv") == m.rows


# ---------------------------------------------------------------------------
# rc3 review (Codex): suggested rates must price their own log back.
# One-hour events from Monday 2024-03-04 09:00, 24/7.
# ---------------------------------------------------------------------------

def _hourly(people, roles=None, seconds=3600, cost=None):
    n = len(people)
    start = T("2024-03-04 09:00")
    df = pd.DataFrame({
        "case:concept:name": [f"c{i}" for i in range(n)],
        "concept:name": "A",
        "org:resource": pd.Series(people, dtype=object),
        "start_timestamp": [start] * n,
        "time:timestamp": [start + pd.Timedelta(seconds=seconds)] * n,
    })
    if roles is not None:
        df["org:role"] = roles
    if cost is not None:
        df["Cost"] = cost
    return df


@pytest.mark.parametrize("seconds,rates", [(59, []), (60, [60.0]),
                                           (61, [60.0])])
def test_suggest_rates_counts_an_event_of_exactly_one_minute(seconds, rates):
    """metrics §11.4: events that took "at least a minute". At 60/h a
    minute costs 1. The bound used to be strict, so 60 s was ignored."""
    df = _hourly(["x"], seconds=seconds, cost=seconds / 60)
    assert [r.rate_per_hour for r in suggest_rates(df, ["Cost"])] == rates


def test_suggest_rates_reprices_a_resource_working_in_two_roles():
    """x costs 10/h in three R1 and two R2 events; y 30/h in one R2 event.
    Total 80. The role vote used x's usual role only (R1), so R2 went to
    y's 30 and x's two R2 hours were charged 30 each: 120."""
    df = _hourly(["x"] * 5 + ["y"], roles=["R1"] * 3 + ["R2"] * 3,
                 cost=[10] * 5 + [30])
    rows = suggest_rates(df, ["Cost"])
    assert {(r.kind, r.name, r.rate_per_hour) for r in rows} == {
        ("role", "R1", 10), ("role", "R2", 10), ("resource", "y", 30)}
    assert list(CostModel(rows=rows).event_costs(df)) == [10] * 5 + [30]


def test_a_resource_row_is_kept_when_one_of_its_roles_disagrees():
    """z is the only R2 worker at 20/h, and also works in R1 (10/h, two
    others). R2's rate is z's, but R1's is not: z needs its own row, or
    its R1 hour would cost 10."""
    df = _hourly(["a", "b", "z", "z"], roles=["R1", "R1", "R1", "R2"],
                 cost=[10, 10, 20, 20])
    rows = suggest_rates(df, ["Cost"])
    assert ("resource", "z", 20) in {(r.kind, r.name, r.rate_per_hour)
                                     for r in rows}
    assert list(CostModel(rows=rows).event_costs(df)) == [10, 10, 20, 20]


@pytest.mark.parametrize("people", [[42], [42.0, None], ["42"]],
                         ids=["int", "float-with-gap", "text"])
def test_a_numeric_performer_finds_its_suggested_rate(people):
    """The row is written "42"; the lookup compared it with the integer 42
    (or 42.0, a numeric column with a gap) and charged 0."""
    df = _hourly(people, cost=[30] * len(people))
    rows = suggest_rates(df, ["Cost"])
    assert [(r.kind, r.name) for r in rows] == [("resource", "42")]
    assert CostModel(rows=rows).event_costs(df).iloc[0] == 30
    table = rate_table(df, CostModel(rows=rows))
    assert [(r["name"], r["rate"]) for r in table] == [("42", 30.0)]


def test_text_identifiers_that_look_alike_stay_apart():
    """"001" and "1" are two people, whatever the numeric rule does."""
    df = _hourly(["001", "1"], cost=[7, 11])
    rows = suggest_rates(df, ["Cost"])
    assert {(r.name, r.rate_per_hour) for r in rows} == {("001", 7),
                                                         ("1", 11)}
    assert list(CostModel(rows=rows).event_costs(df)) == [7, 11]


# ---------------------------------------------------------------------------
# Second review (PR #251 follow-up)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value", [12345.67, 0.1, 1 / 3, 1e-7, 123456789.123,
                                   20.0, 0.0])
def test_the_rates_csv_writes_every_number_back_exactly(value, tmp_path):
    """Six significant digits turned a fixed cost of 12345.67 into
    12345.70: three cents per execution."""
    model = CostModel(rows=[CostRow("activity", "A", fixed_cost=value),
                            CostRow("role", "R", rate_per_hour=value)])
    path = tmp_path / "rates.csv"
    model.to_csv(path)
    back = CostModel.from_csv(path)
    assert sorted(back.rows, key=lambda r: r.kind) == sorted(
        model.rows, key=lambda r: r.kind)
    assert "20.0" not in CostModel(rows=[CostRow("role", "R", 20)]).to_csv()


def test_a_model_priced_in_the_log_keeps_the_logs_prices():
    """A shared bundle whose dates were shifted carries its prices; the
    model must not price the shifted events again."""
    df = _hourly(["x"])
    df[MODEL_COST_COLUMN] = ["35"]                 # read back from a CSV
    model = CostModel(rows=[CostRow("default", "", 10)], priced_in_log=True)
    assert apply_cost_model(df, model)[MODEL_COST_COLUMN].tolist() == [35]
    fresh = CostModel(rows=[CostRow("default", "", 10)])
    assert apply_cost_model(df, fresh)[MODEL_COST_COLUMN].tolist() == [10]
    assert CostModel.from_dict(model.to_dict()).priced_in_log
    assert "priced_in_log" not in fresh.to_dict()


def test_the_rate_window_keeps_dated_default_rates():
    """The window edits one undated default; dated defaults (from a CSV)
    are carried through, so opening it and pressing Apply keeps them."""
    from ucm_app import costwin
    rows = [["default", "", 10.0, None, None, None],
            ["default", "", 50.0, None, None, "2026-01-01"]]
    kept = costwin.rows_from_frames(10.0, None, None, None,
                                    keep=costwin.dated_defaults(rows))
    assert kept == rows
    assert costwin.dated_defaults_text(rows) == (
        "Also 50/h from 2026-01-01 (from a rates CSV; edit them there).")
    df = _hourly(["x"], seconds=7200)
    df["start_timestamp"] = T("2026-03-02 09:00")
    df["time:timestamp"] = T("2026-03-02 11:00")
    assert CostModel(rows=kept).event_costs(df).tolist() == [100]


def test_without_replay_leaves_no_replay_metric():
    """The opt-out falls back to event counts and drops the branch costs,
    which have no event-based counterpart (they need the replay)."""
    from pm4py_ucm.algo.performance import TRAVERSAL_METRICS, without_replay
    got = without_replay(["traversal_frequency", "frequency",
                          "cost_branch_total", "traversal_percentage",
                          "median_time"])
    assert got == ["frequency", "percentage", "median_time"]
    assert not set(got) & TRAVERSAL_METRICS
