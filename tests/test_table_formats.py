"""Event logs as Excel workbooks and Parquet files (issue #162).

The web app reads a ``.xlsx`` (openpyxl) and a ``.parquet`` (pyarrow)
through the same column-mapping panel and the same ``_format_csv_df`` as a
CSV, so auto-pick, parsing, the day-first switch and the start timestamp
are shared. A zip around one table file is unwrapped on upload like a
``.csv.gz``. The worksheet of a multi-sheet workbook rides the mapping as
its optional eighth element.

The Streamlit script cannot be imported, so the helpers are sliced out of
the source the way ``test_upload_edge_cases`` does.
"""
from __future__ import annotations

import gzip
import io
from pathlib import Path

import pandas as pd
import pytest

pm4py = pytest.importorskip("pm4py")
pytest.importorskip("openpyxl")
pytest.importorskip("pyarrow")

from .test_upload_edge_cases import _XES, _ns, _zip_with  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
_SAMPLE = _ROOT / "web" / "samples" / "RefundProcess.csv"
_EXCEL_EPOCH = pd.Timestamp("1899-12-30")


def _frame(stamps=("2024-06-03 10:00", "2024-06-03 11:00", "2024-06-04 10:00")):
    return pd.DataFrame({
        "case": ["1", "1", "2"],
        "activity": ["A", "B", "A"],
        "timestamp": pd.to_datetime(list(stamps)),
    })


def _xlsx(**sheets: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
    return buf.getvalue()


def _parquet(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue()


def _serial(stamps) -> pd.Series:
    """Excel's serial day count for each stamp (fractional days)."""
    return (pd.to_datetime(list(stamps)) - _EXCEL_EPOCH) / pd.Timedelta(days=1)


def _accept(ns, name, payload):
    ns["st"].session_state.clear()
    ns["_accept_log_bytes"](name, payload)
    ss = ns["st"].session_state
    return ss["log_kind"], ss["log_name"], ss["log_bytes"]


def _fmt(ns, payload, kind, *mapping, sheet=""):
    df = ns["_read_table_bytes"](payload, kind, sheet)
    return ns["_format_csv_df"](df, *mapping)


# ---- kind detection on upload ---------------------------------------------

def test_workbook_and_parquet_names_set_their_kind():
    ns = _ns()
    for name, kind in (("log.xlsx", "xlsx"), ("LOG.XLSM", "xlsx"),
                       ("old.xls", "xlsx"), ("events.parquet", "parquet"),
                       ("events.pq", "parquet")):
        assert _accept(ns, name, b"x")[0] == kind, name
    ns["st"].session_state.clear()
    ns["_accept_log_bytes"]("log.xlsx", b"x")
    assert "csv_sheet" not in ns["st"].session_state


def test_zip_around_a_table_is_unwrapped_on_upload():
    ns = _ns()
    wb = _xlsx(Events=_frame())
    assert _accept(ns, "wb.zip", _zip_with(("exports/2026/wb.xlsx", wb))) == (
        "xlsx", "wb.xlsx", wb)
    pq = _parquet(_frame())
    assert _accept(ns, "pq.zip", _zip_with(("log.parquet", pq))) == (
        "parquet", "log.parquet", pq)
    csv = b"case,activity,timestamp\n1,A,2024-06-03 10:00:00\n"
    assert _accept(ns, "c.zip", _zip_with(("events.csv", csv))) == (
        "csv", "events.csv", csv)
    # A Finder twin is skipped; a zipped XES stays wrapped on the XES path.
    assert _accept(ns, "mac.zip", _zip_with(
        ("__MACOSX/._wb.xlsx", b"junk"), ("wb.xlsx", wb)))[:2] == ("xlsx", "wb.xlsx")
    z = _zip_with(("log.xes", _XES))
    assert _accept(ns, "x.zip", z) == ("zip", "x.zip", z)


def test_gzipped_workbook_keeps_its_kind():
    ns = _ns()
    wb = _xlsx(Events=_frame())
    assert _accept(ns, "wb.xlsx.gz", gzip.compress(wb)) == ("xlsx", "wb.xlsx", wb)


# ---- reading and formatting -------------------------------------------------

def test_excel_native_datetimes_bypass_text_parsing():
    ns = _ns()
    out = _fmt(ns, _xlsx(Events=_frame()), "xlsx",
               "case", "activity", "timestamp", "", "")
    assert pd.api.types.is_datetime64_any_dtype(out["time:timestamp"])
    assert list(out["concept:name"]) == ["A", "B", "A"]
    # pm4py's format_dataframe puts a naive datetime on the UTC clock.
    assert out["time:timestamp"].iloc[1] == pd.Timestamp("2024-06-03 11:00", tz="UTC")


def test_excel_serial_dates_are_converted():
    ns = _ns()
    stamps = ("2024-06-03 10:00", "2024-06-03 11:00", "2024-06-04 10:00")
    native = _fmt(ns, _xlsx(Events=_frame(stamps)), "xlsx",
                  "case", "activity", "timestamp", "", "")
    serial = _frame(stamps)
    serial["timestamp"] = _serial(stamps)
    assert pd.api.types.is_float_dtype(serial["timestamp"])
    out = _fmt(ns, _xlsx(Events=serial), "xlsx",
               "case", "activity", "timestamp", "", "")
    got = out["time:timestamp"].dt.tz_convert("UTC").dt.round("s")
    assert list(got) == list(native["time:timestamp"].dt.tz_convert("UTC").dt.round("s"))
    # And as a start timestamp, on the completions' clock.
    serial["done"] = _frame(stamps)["timestamp"] + pd.Timedelta(minutes=30)
    out = _fmt(ns, _xlsx(Events=serial), "xlsx",
               "case", "activity", "done", "", "", False, "timestamp")
    service = (out["time:timestamp"] - out["start_timestamp"]).dt.round("s")
    assert set(service) == {pd.Timedelta(minutes=30)}


def test_epochs_are_still_epochs():
    """A numeric column too large for a serial day count stays an epoch."""
    ns = _ns()
    df = _frame()
    df["timestamp"] = (df["timestamp"] - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)
    out = _fmt(ns, _parquet(df), "parquet", "case", "activity", "timestamp", "", "")
    assert out["time:timestamp"].iloc[0] == pd.Timestamp("2024-06-03 10:00", tz="UTC")


def test_worksheet_selection():
    ns = _ns()
    notes = pd.DataFrame({"note": ["not a log"]})
    wb = _xlsx(Notes=notes, Events=_frame())
    assert ns["_excel_sheets"](wb, "fh") == ["Notes", "Events"]
    assert ns["_table_columns"](wb, "xlsx", "", "fh") == ["note"]
    assert ns["_table_columns"](wb, "xlsx", "Events", "fh") == [
        "case", "activity", "timestamp"]
    mapping = ("case", "activity", "timestamp", "", "", False, "", "Events")
    assert ns["_csv_mapping_problem"](wb, "xlsx", mapping, "fh") is None
    assert ns["_csv_late_starts"](wb, "xlsx", mapping, "fh") == (0, 0)
    out = _fmt(ns, wb, "xlsx", *mapping[:7], sheet="Events")
    assert len(out) == 3
    assert ns["_csv_start_caption"](mapping) == " · sheet: `Events`"
    assert ns["_csv_start_caption"](
        ("c", "a", "t", "", "", False, "s", "Events")) == \
        " · start: `s` · sheet: `Events`"


def test_headers_are_strings_and_the_head_reads_are_bounded():
    ns = _ns()
    df = _frame()
    df.columns = [0, 1, 2]
    assert ns["_table_columns"](_xlsx(S=df), "xlsx", "", "fh") == ["0", "1", "2"]
    pq = _parquet(_frame())
    head = ns["_read_table_bytes"](pq, "parquet", nrows=2, usecols=["timestamp"])
    assert head.shape == (2, 1)
    head = ns["_read_table_bytes"](_xlsx(S=_frame()), "xlsx", nrows=1,
                                   usecols=["case", "timestamp"])
    assert head.shape == (1, 2)


def test_parquet_timezone_aware_stamps_survive():
    ns = _ns()
    df = _frame()
    df["timestamp"] = df["timestamp"].dt.tz_localize("UTC")
    out = _fmt(ns, _parquet(df), "parquet", "case", "activity", "timestamp", "", "")
    assert str(out["time:timestamp"].dt.tz) == "UTC"
    assert len(out) == 3


def test_dayfirst_check_skips_real_dates_and_numbers():
    ns = _ns()
    assert ns["_csv_dayfirst_ambiguous"](
        _xlsx(S=_frame()), "xlsx", "", "timestamp", "fh") is False
    serial = _frame()
    serial["timestamp"] = _serial(("03/06/2024", "04/06/2024", "05/06/2024"))
    assert ns["_csv_dayfirst_ambiguous"](
        _parquet(serial), "parquet", "", "timestamp", "fh") is False


def test_missing_engine_is_named(monkeypatch):
    ns = _ns()

    def _no_engine(*_a, **_k):
        raise ImportError("Missing optional dependency 'openpyxl'.")

    monkeypatch.setattr(pd, "read_excel", _no_engine)
    with pytest.raises(ImportError, match=r"openpyxl.*pm4py-ucm\[excel\]"):
        ns["_read_table_bytes"](b"PK", "xlsx")
    monkeypatch.setattr(pd, "ExcelFile", _no_engine)
    with pytest.raises(ImportError, match=r"openpyxl.*pm4py-ucm\[excel\]"):
        ns["_excel_sheets"](b"PK", "fh")
    monkeypatch.setattr(pd, "read_parquet", _no_engine)
    with pytest.raises(ImportError, match=r"pyarrow.*pm4py-ucm\[parquet\]"):
        ns["_read_table_bytes"](b"PAR1", "parquet")
    # The column reader lets the engine message through for these kinds.
    with pytest.raises(ImportError, match="pyarrow"):
        ns["_table_columns"](b"PAR1", "parquet", "", "fh")


# ---- the same model from every format ---------------------------------------

def test_bundled_sample_mines_to_the_same_model_in_every_format():
    """RefundProcess as CSV, as a workbook with native dates and as Parquet
    give the same formatted log and the same process tree."""
    ns = _ns()
    mapping = ("Case ID", "Activity", "Timestamp", "", "Resource")
    csv_bytes = _SAMPLE.read_bytes()
    from_csv = _fmt(ns, csv_bytes, "csv", *mapping)

    raw = pd.read_csv(io.BytesIO(csv_bytes))
    raw["Timestamp"] = pd.to_datetime(raw["Timestamp"])
    from_xlsx = _fmt(ns, _xlsx(Events=raw), "xlsx", *mapping)
    from_pq = _fmt(ns, _parquet(raw), "parquet", *mapping)

    def _key(df):
        ts = df["time:timestamp"]
        if getattr(ts.dt, "tz", None) is not None:
            ts = ts.dt.tz_localize(None)
        return list(zip(df["case:concept:name"].astype(str),
                        df["concept:name"], ts.dt.round("s"),
                        df["org:resource"]))

    assert _key(from_xlsx) == _key(from_csv)
    assert _key(from_pq) == _key(from_csv)
    trees = [str(pm4py.discover_process_tree_inductive(df, noise_threshold=0.2))
             for df in (from_csv, from_xlsx, from_pq)]
    assert trees[0] == trees[1] == trees[2]
