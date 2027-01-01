"""The parity corpus (#265): tiny synthetic projects, one per boundary
where the app, a resumed project and the exported Python have drifted
apart before.

A fixture is a log (bytes, built here: nothing is read from disk), how its
columns map, the project's settings, and what is **meant** to differ
between the three ways (``differs``), each with its reason. Everything
else must agree; ``tests/test_parity.py`` holds that.

To add a fixture: write a function returning a :class:`Fixture`, decorate
it with ``@fixture``. Keep the log to a dozen cases: the app is started
twice for each fixture. See ``tests/README.md``.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

FIXTURES: List[Callable[[], "Fixture"]] = []

#: How many tests of ``tests/test_parity.py`` pass, and how many are skipped
#: for a feature that their fixture lacks, when the whole corpus runs. Where
#: the corpus is required (``parity.yml``), other numbers fail the run
#: (``tests/conftest.py``): record them here when tests are added or removed
#: on purpose.
EXPECTED = (125, 46)

#: Differences between the three ways that are known and written down,
#: for every fixture. The test leaves them out of its comparisons AND
#: checks they are still there, so an entry cannot outlive its cause.
KNOWN = {
    "fact table: behavioural variants": (
        "the app always builds the behavioural-variant attribute; the "
        "pipeline only when a dashboard reads it (it costs a clustering)."),
    "log: representation": (
        "timestamp resolution (as each reader inferred it), pandas string "
        "type against plain objects, pm4py's @@index columns, and the "
        "order of the cases in a bundle's log (sorted by pseudonym) carry "
        "no value and are not compared; the order of events in a case is."),
}


@dataclass
class Fixture:
    #: Short id (the test's parameter id) and what boundary it holds.
    id: str
    about: str
    #: The log file: its name, kind (``csv`` / ``xlsx`` / ``parquet``),
    #: bytes, and the column mapping the Open window would have saved.
    log_name: str
    log_kind: str
    log_bytes: bytes
    columns: Sequence[Any]
    #: Project settings (parameter id -> value); the rest take defaults.
    config: Dict[str, Any] = field(default_factory=dict)
    #: Dashboard definitions (the project then opens on Dashboards).
    dashboards: Optional[List[Dict[str, Any]]] = None
    #: Settings a resumed bundle is MEANT to hold differently from the
    #: project it was saved from: parameter id -> why.
    differs: Dict[str, str] = field(default_factory=dict)
    #: Original values that must not appear in the shared bundle.
    secrets: Tuple[str, ...] = ()
    #: Original values the exported script is MEANT to contain, and why
    #: (it is for whoever holds the original log).
    script_holds: Dict[str, str] = field(default_factory=dict)
    #: Python packages the log's format needs.
    needs: Tuple[str, ...] = ()


def fixture(fn):
    FIXTURES.append(fn)
    return fn


# ---- the logs ---------------------------------------------------------------

def _rows(case_ids, *, zone: str = "", start: bool = True):
    """One row per event: cases A→B→C, every third A→C; two performers,
    two regions, an amount. ``zone`` is appended to the timestamps."""
    rows = []
    for i, cid in enumerate(case_ids):
        acts = ("A", "C") if i % 3 == 0 else ("A", "B", "C")
        for j, act in enumerate(acts):
            day = 2 + i % 5                       # 2 to 6 March 2026
            row = {"case": cid, "step": act,
                   "end": f"2026-03-{day:02d} {10 + 2 * j}:30{zone}",
                   "worker": "River" if j else "Sam",
                   "team": "Desk" if j else "Intake",
                   "region": "North" if i % 2 else "South",
                   "amount": 100 + 25 * i}
            if start:
                row["start"] = f"2026-03-{day:02d} {9 + 2 * j}:00{zone}"
            rows.append(row)
    return rows


def _csv(rows) -> bytes:
    import pandas as pd
    return pd.DataFrame(rows).to_csv(index=False).encode("utf-8")


#: The mapping of the logs above: case, activity, timestamp, role,
#: resource, day-first, start.
_COLS = ["case", "step", "end", "team", "worker", False, "start"]
_TEXT_IDS = [f"CLM-{1000 + i}" for i in range(9)]


# ---- mapped case ids --------------------------------------------------------

@fixture
def csv_text_ids():
    return Fixture(
        "csv-text-ids", "A CSV with text case ids: the baseline, and the "
        "immediate re-save.",
        "cases.csv", "csv", _csv(_rows(_TEXT_IDS)), _COLS,
        {"overlay_nodes": ["frequency", "sojourn_mean_time"],
         "overlay_edges": ["frequency"]})


@fixture
def csv_numeric_ids():
    ids = ["001", "002", "010", "2024", "2025", "007", "1e3", "0x1F", "42"]
    return Fixture(
        "csv-numeric-ids", "Case ids that look like numbers, years, a "
        "float and a hex literal stay the text the file holds (leading "
        "zeros kept, no date made of 2024).",
        "tickets.csv", "csv", _csv(_rows(ids)), _COLS)


@fixture
def xlsx_numeric_ids():
    import pandas as pd
    rows = _rows(list(range(804201, 804210)))
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xl:
        pd.DataFrame([{"note": "not the log"}]).to_excel(
            xl, sheet_name="Read me", index=False)
        pd.DataFrame(rows).to_excel(xl, sheet_name="Events", index=False)
    return Fixture(
        "xlsx-numeric-ids", "An Excel workbook whose case ids are numbers, "
        "on its second sheet.",
        "tickets.xlsx", "xlsx", buf.getvalue(), _COLS + ["Events"],
        needs=("openpyxl",))


@fixture
def parquet_numeric_ids():
    import pandas as pd
    df = pd.DataFrame(_rows(list(range(804201, 804210))))
    df["end"] = pd.to_datetime(df["end"])
    df["start"] = pd.to_datetime(df["start"])
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    return Fixture(
        "parquet-numeric-ids", "A Parquet file with integer case ids and "
        "typed timestamps.",
        "tickets.parquet", "parquet", buf.getvalue(), _COLS,
        needs=("pyarrow",))


# ---- dates ------------------------------------------------------------------

@fixture
def dates_with_offsets():
    return Fixture(
        "dates-offsets", "Timestamps written with a UTC offset, and time "
        "metrics on the model.",
        "offsets.csv", "csv", _csv(_rows(_TEXT_IDS, zone="+02:00")), _COLS,
        {"overlay_nodes": ["sojourn_mean_time"],
         "overlay_edges": ["mean_time"]})


@fixture
def dates_day_first():
    import pandas as pd
    rows = _rows(_TEXT_IDS)
    for r in rows:
        for k in ("end", "start"):
            r[k] = pd.Timestamp(r[k]).strftime("%d/%m/%Y %H:%M")
    cols = list(_COLS)
    cols[5] = True
    return Fixture(
        "dates-day-first", "Day-first dates (03/02/2026 is 3 February "
        "elsewhere): the mapping's switch is honoured by every reader.",
        "dayfirst.csv", "csv", _csv(rows), cols,
        {"overlay_nodes": ["sojourn_mean_time"]})


# ---- privacy ----------------------------------------------------------------

def _privacy(attributes=(), time_shift=False, jitter=0, seed=0):
    return ["pseudonymise", [
        ["attributes", [list(a) for a in attributes]],
        ["case_jitter", jitter], ["cases", True], ["resources", True],
        ["roles", False], ["seed", seed], ["time_shift", time_shift]]]


_PEOPLE = ("River", "Sam")

#: What a pseudonymised bundle is meant to hold differently.
_SHARED = {
    "filter_spec": "the bundle's log is already pseudonymised, so its "
                   "project no longer holds the privacy step",
    "csv_columns": "the bundle's log is a CSV in the standard column "
                   "names, not the original file with its own",
}


@fixture
def privacy_with_date_shift():
    return Fixture(
        "privacy-date-shift", "Pseudonymised cases, people and an "
        "attribute, an amount binned, dates shifted, and a variant filter "
        "on top.",
        "claims.csv", "csv", _csv(_rows(_TEXT_IDS)), _COLS,
        {"filter_spec": [
            _privacy([("amount", "bin"), ("region", "pseudonymise")],
                     time_shift=True),
            ["variant_ranks", [1, 1]]],
         "overlay_nodes": ["frequency"]},
        differs=dict(_SHARED),
        secrets=tuple(_TEXT_IDS) + _PEOPLE + ("North", "South"),
        script_holds={})


@fixture
def privacy_per_case_shift():
    return Fixture(
        "privacy-per-case-shift", "Each case moved by its own weeks "
        "(seeded): the same shifts in the app, the bundle and the script.",
        "claims.csv", "csv", _csv(_rows(_TEXT_IDS)), _COLS,
        {"filter_spec": [_privacy(time_shift=True, jitter=3, seed=20261209)],
         "overlay_nodes": ["sojourn_mean_time"]},
        differs=dict(_SHARED),
        secrets=tuple(_TEXT_IDS) + _PEOPLE)


@fixture
def case_id_under_another_columns_name():
    rows = [{("org:resource" if k == "case" else k): v
             for k, v in r.items() if k not in ("worker", "team")}
            for r in _rows(_TEXT_IDS)]
    return Fixture(
        "case-id-named-org-resource", "The case id sits in a column whose "
        "header reads org:resource, and no resource is mapped: the source "
        "column is a copy of the case id and must not travel beside its "
        "pseudonyms (review of 65b4089).",
        "tickets.csv", "csv", _csv(rows),
        ["org:resource", "step", "end", "", "", False, "start"],
        {"filter_spec": [_privacy()]},
        differs=dict(_SHARED), secrets=tuple(_TEXT_IDS))


# ---- costs and calendars ----------------------------------------------------

def _cost_model():
    from pm4py_ucm.algo.cost_model import CostModel
    model = CostModel.from_csv(
        "kind,name,rate_per_hour,valid_from\n"
        "default,,10,\n"
        "resource,River,40,\n"
        "resource,Sam,20,\n"
        "resource,Sam,30,2026-03-04\n").to_dict()
    model["source"] = "model"
    return model


def _calendar():
    from pm4py_ucm.util.timing import BusinessCalendar
    return BusinessCalendar(
        week={d: "09:00-12:00,13:00-17:00" for d in range(5)},
        holidays=[("2026-03-04", "2026-03-04", "Closed")],
        timezone="Europe/Paris").to_dict()


@fixture
def cost_model_dated_rates():
    return Fixture(
        "cost-dated-rates", "A cost model with a rate that changes on a "
        "date: every way prices the same events the same.",
        "work.csv", "csv", _csv(_rows(_TEXT_IDS)), _COLS,
        {"cost_model": _cost_model(), "currency": "CAD",
         "resource_attribute": "org:resource",
         "overlay_nodes": ["frequency", "sojourn_mean_time"]},
        script_holds=dict.fromkeys(
            _PEOPLE, "the rates name the people, and the script prices "
                     "the original log"))


@fixture
def cost_frozen_behind_a_date_shift():
    return Fixture(
        "cost-frozen-prices", "A dated rate and a date shift: the bundle "
        "ships the prices computed on the original dates, and reopening "
        "it costs the same.",
        "work.csv", "csv", _csv(_rows(_TEXT_IDS)), _COLS,
        {"cost_model": _cost_model(), "currency": "CAD",
         "resource_attribute": "org:resource",
         "filter_spec": [_privacy(time_shift=True)]},
        differs={
            **_SHARED,
            "cost_model": "the bundle's rates name the pseudonyms, and its "
                          "prices are frozen in the log (priced_in_log)"},
        secrets=tuple(_TEXT_IDS) + _PEOPLE,
        script_holds=dict.fromkeys(
            _PEOPLE, "the rates name the people, and the script prices "
                     "the original log"))


@fixture
def business_calendar_working_clock():
    return Fixture(
        "calendar-working-clock", "A business calendar with a holiday, "
        "durations on the working clock.",
        "work.csv", "csv", _csv(_rows(_TEXT_IDS)), _COLS,
        {"business_calendar": _calendar(), "clock": "working",
         "overlay_nodes": ["sojourn_mean_time", "mean_time"],
         "overlay_edges": ["mean_time"]})


# ---- dashboards and families ------------------------------------------------

@fixture
def dashboard_with_targets():
    board = {"id": "d1", "name": "Service", "filters": [], "specs": [
        {"id": "w1", "title": "Mean duration", "metric": "duration",
         "agg": "avg", "viz": "kpi",
         "target": {"on": True, "dir": "<=", "value": 4, "unit": "h"}},
        {"id": "w2", "title": "Cases by region", "metric": "cases",
         "agg": "count", "viz": "bar",
         "segment": {"rows": "attr:region"}}]}
    return Fixture(
        "dashboard-targets", "A dashboard with a target: the fact table "
        "and the target's verdict agree between the app and the script.",
        "service.csv", "csv", _csv(_rows(_TEXT_IDS)), _COLS,
        {"active_view": "Dashboards"}, dashboards=[board])


@fixture
def family_value_selection():
    return Fixture(
        "family-selection", "A family restricted to one value, saved "
        "before the Family view was ever opened.",
        "regions.csv", "csv", _csv(_rows(_TEXT_IDS)), _COLS,
        {"family_attrs": ["region"],
         "family_include_values": [["region", ["North"]]]})
