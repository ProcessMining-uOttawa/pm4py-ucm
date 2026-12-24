"""A log exported as XES keeps its dates, whatever the unit of its timestamps
(pandas 3 parses them in microseconds, and PM4Py's fast writer reads
nanoseconds: the downloads had dates in January 1970)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")
pm4py = pytest.importorskip("pm4py")

from pm4py_ucm.util.xes_export import write_log_xes  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WHEN = ["2026-03-02 12:00:01", "2026-03-02 13:00:00", "2026-03-03 12:00:00"]
DATES = ("time:timestamp", "start_timestamp", "case:opened")


def _log(unit, tz=None, when=WHEN):
    t = pd.Series(pd.to_datetime(when).as_unit(unit))
    if tz:
        t = t.dt.tz_localize(tz)
    start = t.copy()
    start[1] = pd.NaT
    return pd.DataFrame({
        "case:concept:name": ["1", "1", "2"], "concept:name": ["A", "B", "A"],
        "time:timestamp": t, "start_timestamp": start,
        "case:opened": [t[0], t[0], t[2]]})


def _utc(series):
    return [None if pd.isna(v) else v.isoformat()
            for v in pd.to_datetime(series, utc=True)]


@pytest.mark.parametrize("tz", [None, "UTC", "America/Toronto"])
@pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
def test_every_date_survives_whatever_its_unit(tmp_path, unit, tz):
    log = _log(unit, tz)
    before = log.copy(deep=True)
    write_log_xes(log, tmp_path / "log.xes")
    back = pm4py.read_xes(str(tmp_path / "log.xes"))
    for col in DATES:
        assert _utc(back[col]) == _utc(log[col]), col
    pd.testing.assert_frame_equal(log, before)


def test_pm4py_is_handed_nanoseconds(tmp_path, monkeypatch):
    """What the fast writer needs, checked where it is not installed (CI)."""
    seen = {}
    monkeypatch.setattr(pm4py, "write_xes", lambda df, *a, **k: seen.update(
        {c: df[c].dt.unit for c in DATES}))
    write_log_xes(_log("us", "UTC"), tmp_path / "log.xes")
    assert seen == dict.fromkeys(DATES, "ns")


def test_a_date_nanoseconds_cannot_hold_is_still_written(tmp_path):
    log = _log("us")
    log["case:until"] = pd.Series(
        pd.to_datetime(["2026-03-02"] * 3).as_unit("us")).where(
            [False] * 3, pd.Timestamp("9999-12-31").as_unit("us"))
    write_log_xes(log, tmp_path / "log.xes")
    text = (tmp_path / "log.xes").read_text(encoding="utf-8")
    assert "9999-12-31" in text and "2026-03-02T13:00:00" in text
    assert "1970-" not in text


def test_every_xes_export_goes_through_it():
    """The app's downloads and the exported script: none calls PM4Py's
    writer directly."""
    direct = [str(p.relative_to(ROOT))
              for folder in ("pm4py_ucm", "web/ucm_app", "web/sessions")
              for p in (ROOT / folder).rglob("*.py")
              if "pm4py.write_xes(" in p.read_text(encoding="utf-8")]
    assert [Path(p).name for p in direct] == ["xes_export.py"]


def test_the_exported_script_keeps_the_dates(tmp_path):
    web = str(ROOT / "web")
    if web not in sys.path:
        sys.path.insert(0, web)
    from sessions.codegen import _SIMULATION_FN
    log = _log("us")

    class _Ucm:
        @staticmethod
        def filter_log_by_variants(df, _clustering, _names):
            return df

    ns = {"pm4py": pm4py, "pm4py_ucm": _Ucm, "OUT_DIR": tmp_path, "pd": pd}
    exec(compile(_SIMULATION_FN, "g.py", "exec"), ns)  # noqa: S102
    ns["_write_variant_log"](log, None, ["v1"])
    back = pm4py.read_xes(str(tmp_path / "simulation_log.xes"))
    assert _utc(back["time:timestamp"]) == _utc(log["time:timestamp"])
