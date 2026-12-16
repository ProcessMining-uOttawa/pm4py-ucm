"""Ordinary inputs that gave silently wrong results (external review of
0.10.0a3).

Each test is the smallest input that showed the defect:

* a CSV whose case ids are ``001`` and ``1`` was read as the integers 1 and
  1, so two cases were mined as one;
* a wide table with a column named ``case:concept:name`` replaced the chosen
  case id with it;
* a wide milestone column mixing UTC offsets did not parse, and a typed
  column kept its wall time where the same text was converted to UTC;
* the wide log's CSV wrote whole seconds, so two milestones under a second
  apart became a tie;
* performer statistics on a log whose index labels repeat matched every
  event with the others of the same label;
* ``build_fact_table`` crashed in numpy on an event with no case id.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pandas as pd
import pytest

pm4py = pytest.importorskip("pm4py")

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "web"))

from pm4py_ucm import wide_to_long  # noqa: E402
from pm4py_ucm.algo.dashboards.contract import build_fact_table  # noqa: E402
from pm4py_ucm.algo.performance import compute_performance_stats  # noqa: E402
from sessions.codegen import generate_script  # noqa: E402
from sessions.schema import LogRef, ProjectDoc  # noqa: E402
from tests.app_source import APP as _APP  # noqa: E402
from ucm_app import wide as W  # noqa: E402

from .test_upload_edge_cases import _ns  # noqa: E402

_CASE, _ACT, _TS = "case:concept:name", "concept:name", "time:timestamp"

#: Two cases, told apart only by the leading zeros of their id.
_ZERO_PADDED = (
    b"case,act,ts\n"
    b"001,A,2024-01-01 10:00:00\n"
    b"001,B,2024-01-01 11:00:00\n"
    b"1,A,2024-01-02 10:00:00\n"
    b"1,C,2024-01-02 11:00:00\n"
)
_MAPPING = ("case", "act", "ts", "", "")


def _traces(log):
    return log.groupby(_CASE)[_ACT].apply(list).to_dict()


# ---------------------------------------------------------------------------
# Case ids are text
# ---------------------------------------------------------------------------

def _app_reader():
    """The app's readers plus ``_read_log_for_scenarios``, the loader that
    reads a table with its mapping and formats it (no mining)."""
    ns = _ns()
    src = _APP.read_text(encoding="utf-8")
    start = src.index("def _read_log_for_scenarios(")
    ns.setdefault("_TABLE_KINDS", ("csv", "xlsx", "parquet"))
    body = src[start:src.index("def _load_log_df(")]
    body = body[:body.rindex("@st.cache_data")]     # that function's decorator
    ns.setdefault("_CACHE_TTL", None)   # the caches' shared expiry
    exec(compile(body, "<app slice>", "exec"), ns)
    return ns


def test_csv_case_ids_differing_by_leading_zeros_stay_two_cases():
    ns = _app_reader()
    log = ns["_read_log_for_scenarios"](_ZERO_PADDED, "csv", _MAPPING)
    assert _traces(log) == {"001": ["A", "B"], "1": ["A", "C"]}


def test_the_mapping_check_reads_case_ids_the_same_way():
    """The reader keeps a named column as written, and only that one."""
    ns = _ns()
    df = ns["_read_table_bytes"](_ZERO_PADDED + b"002,A,2024-01-03 10:00:00\n",
                                 "csv", text_cols=("case",))
    assert df["case"].tolist() == ["001", "001", "1", "1", "002"]
    assert pd.api.types.is_string_dtype(df["case"])
    # A column that is not in the file is not an error (the mapping panel
    # reads before the mapping is known to fit).
    assert len(ns["_read_table_bytes"](_ZERO_PADDED, "csv",
                                       text_cols=("absent", ""))) == 4


def test_the_exported_script_reads_case_ids_as_text(tmp_path):
    doc = ProjectDoc(log=LogRef(source="sample", name="Sample.zip",
                                kind="zip", sha256=""), config={})
    ns = {"__name__": "codegen_test"}
    exec(compile(generate_script(doc), "gen.py", "exec"), ns)  # noqa: S102
    path = tmp_path / "log.csv"
    path.write_bytes(_ZERO_PADDED)
    log = ns["read_log"](str(path), kind="csv",
                         csv_columns=("case", "act", "ts", None, None))
    assert _traces(log) == {"001": ["A", "B"], "1": ["A", "C"]}


# ---------------------------------------------------------------------------
# Wide tables
# ---------------------------------------------------------------------------

def test_a_wide_column_named_like_a_log_column_is_refused():
    """It used to replace the chosen case id and activity: the cases came
    out as X and Y, the activities as foo and bar."""
    wide = pd.DataFrame({
        "ticket": ["T1", "T2"], "received": ["2024-01-01", "2024-01-02"],
        _CASE: ["X", "Y"], _ACT: ["foo", "bar"]})
    with pytest.raises(ValueError) as exc:
        wide_to_long(wide, "ticket", ["received"])
    assert "'case:concept:name', 'concept:name'" in str(exc.value)
    assert "rename" in str(exc.value)


def test_a_wide_resource_attribute_is_refused_only_when_it_would_be_replaced():
    wide = pd.DataFrame({
        "ticket": ["T1"], "received": ["2024-01-01"], "by": ["Pat"],
        "org:resource": ["Team A"]})
    # No milestone names a resource: the column is an ordinary attribute.
    log = wide_to_long(wide, "ticket", ["received"])
    assert log["org:resource"].tolist() == ["Team A"]
    assert log[_CASE].tolist() == ["T1"]
    # One does: the milestone's performer and the column cannot both be
    # ``org:resource``.
    with pytest.raises(ValueError, match="org:resource"):
        wide_to_long(wide, "ticket",
                     [{"column": "received", "resource": "by"}])


@pytest.mark.parametrize("cells, expected", [
    # Two offsets in one column: both to UTC.
    (["2024-01-01T10:00:00+01:00", "2024-01-01T10:00:00+02:00"],
     ["2024-01-01 09:00:00", "2024-01-01 08:00:00"]),
    # No offset beside UTC: the first as written, the second already UTC.
    (["2024-01-01T10:00:00", "2024-01-01T12:00:00Z"],
     ["2024-01-01 10:00:00", "2024-01-01 12:00:00"]),
])
def test_wide_timestamps_with_mixed_offsets_parse(cells, expected):
    wide = pd.DataFrame({"id": ["a", "b"], "done": cells})
    log, report = wide_to_long(wide, "id", ["done"], return_report=True)
    assert log[_TS].tolist() == [pd.Timestamp(e) for e in expected]
    assert log[_TS].dt.tz is None
    assert report["unparsed"] == {}


def test_a_typed_wide_timestamp_is_converted_like_its_text():
    """10:00 at +02:00 is 08:00 UTC, whether the cell is text or a datetime
    (an Excel or Parquet column): it used to stay 10:00 when typed."""
    text = ["2024-01-01T10:00:00+02:00"]
    as_text = wide_to_long(pd.DataFrame({"id": ["a"], "done": text}),
                           "id", ["done"])
    typed = wide_to_long(
        pd.DataFrame({"id": ["a"], "done": pd.to_datetime(text)}),
        "id", ["done"])
    assert typed[_TS].tolist() == as_text[_TS].tolist() \
        == [pd.Timestamp("2024-01-01 08:00:00")]


def test_the_wide_csv_keeps_fractions_of_a_second():
    wide = pd.DataFrame({"id": ["a"], "m1": ["2024-01-01 10:00:00.100"],
                         "m2": ["2024-01-01 10:00:00.900"]})
    log = wide_to_long(wide, "id", ["m1", "m2"])
    back = pd.read_csv(io.BytesIO(W.to_csv_bytes(log)))
    stamps = pd.to_datetime(back[_TS])
    assert stamps.tolist() == log[_TS].tolist()
    assert (stamps.iloc[1] - stamps.iloc[0]) == pd.Timedelta(milliseconds=800)


def test_the_wide_csv_of_whole_seconds_is_written_as_before():
    wide = pd.DataFrame({"id": ["a"], "m1": ["2024-01-01 10:00:00"]})
    text = W.to_csv_bytes(wide_to_long(wide, "id", ["m1"])).decode("utf-8")
    assert text.splitlines()[1] == "a,m1,2024-01-01 10:00:00"


# ---------------------------------------------------------------------------
# Performer statistics, dashboard fact table
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("index", [[0, 0], [0, 1]])
def test_performer_statistics_do_not_depend_on_index_labels(index):
    """Two logs put together with ``pd.concat`` repeat their labels. Each
    performer then got both cases and the summed cost of both events (30)."""
    log = pd.DataFrame({
        _CASE: ["c1", "c2"], _ACT: ["A", "A"],
        _TS: pd.to_datetime(["2024-01-01", "2024-01-02"]),
        "org:resource": ["Pat", "Lee"], "cost": [5.0, 10.0]}, index=index)
    stats = compute_performance_stats(log, cost_columns=["cost"])
    assert stats.performers == {
        "Pat": {"events": 1, "cases": 1, "activities": ["A"], "cost": 5.0},
        "Lee": {"events": 1, "cases": 1, "activities": ["A"], "cost": 10.0},
    }
    assert stats.activity["A"]["cost_total"] == 15.0


def test_the_fact_table_drops_and_counts_an_event_without_a_case_id():
    """It used to raise numpy's "'list' argument must have no negative
    elements"."""
    log = pd.DataFrame({
        _CASE: ["c", None, "c"], _ACT: ["A", "B", "C"],
        _TS: pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"])})
    table = build_fact_table(log)
    assert (table.n_cases, table.n_events, table.dropped_events) == (1, 2, 1)
