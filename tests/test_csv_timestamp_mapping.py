"""The CSV import must hand pm4py a real datetime timestamp column.

``pm4py.format_dataframe`` converts text columns with a silent
``try/except: pass`` and never touches numeric ones, so an ISO stamp its
default parser rejects, or an epoch column, reaches the first mine as
strings/ints and dies inside pm4py with "the dataframe should (at least)
contain a column of type date" — an opaque, redacted crash on Streamlit
Cloud (seen on the bundled devlog.csv). The app's ``_format_csv_df`` now
guarantees the datetime dtype itself, and names the offending column when
nothing in it parses.

The Streamlit script cannot be imported (its module body calls Streamlit),
so the two functions are sliced out of the source and executed headlessly,
the same way test_quick_reductions covers the resume path.
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest

pm4py = pytest.importorskip("pm4py")

_ROOT = Path(__file__).resolve().parents[1]
from tests.app_source import APP as _APP  # noqa: E402  (V7: the ucm_app package, #196)
_DEVLOG = _ROOT / "web" / "samples" / "devlog.csv"


def _sliced():
    src = _APP.read_text(encoding="utf-8")
    start = src.index("def _coerce_str_object(")
    end = src.index("def _read_log_for_scenarios(")
    import warnings
    ns = {"pd": pd, "pm4py": pm4py, "Dict": dict, "warnings": warnings}
    exec(compile(src[start:end], "<streamlit_app_v6 slice>", "exec"), ns)
    return ns


def _fmt(ns, df, ts="ts"):
    return ns["_format_csv_df"](df, "case", "act", ts, "", "")


def _events(stamps):
    return pd.DataFrame({
        "case": ["c1"] * len(stamps),
        "act": [f"a{i}" for i in range(len(stamps))],
        "ts": stamps,
    })


def test_iso8601_with_t_and_z_is_datetime():
    ns = _sliced()
    out = _fmt(ns, _events(["2026-07-17T20:27:06.425Z",
                            "2026-07-17T20:27:06.937Z"]))
    assert pd.api.types.is_datetime64_any_dtype(out["time:timestamp"])
    # And pm4py's own gate — the one the Cloud crash came from — passes.
    pm4py.discover_process_tree_inductive(out, noise_threshold=0.0)


def test_bundled_devlog_sample_mines():
    ns = _sliced()
    df = pd.read_csv(_DEVLOG, low_memory=False)
    out = ns["_format_csv_df"](
        df, "case:concept:name", "concept:name", "time:timestamp",
        "", "org:resource")
    assert pd.api.types.is_datetime64_any_dtype(out["time:timestamp"])
    assert len(out) == len(df)


def test_coerces_when_pm4py_leaves_strings(monkeypatch):
    """Simulate the deployed pm4py: format_dataframe returns the stamps
    untouched (its parse failed silently). We must still end up datetime."""
    ns = _sliced()
    real = pm4py.format_dataframe

    def leave_strings(df, case_id, activity_key, timestamp_key, **kw):
        out = real(df, case_id=case_id, activity_key=activity_key,
                   timestamp_key=timestamp_key, **kw)
        out["time:timestamp"] = df[timestamp_key].astype(str).values
        return out

    monkeypatch.setattr(ns["pm4py"], "format_dataframe", leave_strings)
    out = _fmt(ns, _events(["2026-07-17T20:27:06.425Z",
                            "2026-07-17 20:27:07"]))
    assert pd.api.types.is_datetime64_any_dtype(out["time:timestamp"])
    assert out["time:timestamp"].notna().all()


@pytest.mark.parametrize("stamps, unit", [
    ([1717372800, 1717406437], "s"),
    ([1717372800000, 1717406437327], "ms"),
])
def test_integer_epoch_column_becomes_datetime(stamps, unit):
    ns = _sliced()
    out = _fmt(ns, _events(stamps))
    ts = out["time:timestamp"]
    assert pd.api.types.is_datetime64_any_dtype(ts)
    assert ts.iloc[0] == pd.Timestamp("2024-06-03", tz="UTC")


def test_unreadable_timestamp_column_names_itself():
    ns = _sliced()
    df = _events(["EAIMEL", "TL32860", "ST32611"])
    with pytest.raises(ValueError, match=r"mapped as timestamp, `ts`"):
        _fmt(ns, df)


def test_mostly_text_column_is_rejected_not_thinned():
    """One stray date in a free-text column is a wrong mapping."""
    ns = _sliced()
    df = _events(["hello", "world", "2024-06-03 09:20:37", "x", "y"])
    with pytest.raises(ValueError):
        _fmt(ns, df)


def test_unparsable_rows_are_dropped_like_format_dataframe():
    ns = _sliced()
    real = pm4py.format_dataframe
    # pm4py drops NaT rows itself when its parse works; make it not work so
    # the fallback is the one dropping.
    import unittest.mock as um
    with um.patch.object(ns["pm4py"], "format_dataframe",
                         side_effect=lambda df, **kw: (
                             lambda o: (o.__setitem__(
                                 "time:timestamp",
                                 df[kw["timestamp_key"]].astype(str).values),
                                 o)[1])(real(df, **kw))):
        out = _fmt(ns, _events(["2026-07-17T20:27:06Z", "not a date",
                                "2026-07-17T20:27:08Z"]))
    assert len(out) == 2
    assert out["time:timestamp"].notna().all()


# ---------------------------------------------------------------------------
# One policy for both readers (Codex review of #348): the web app's reader
# and the exported pipeline's read every pair of these stamps, in three-row
# logs (first, second, first), day-first off and on, to the same events and
# the same notes, or both refuse the mapping. A compact form of the
# reviewer's 128-input probe, with Excel serials and missing values added.
# ---------------------------------------------------------------------------

_SAMPLES = ["03/06/2024", "13/06/2024", "2024-05-01T12:00:00Z",
            "2024-06-03", "bogus", "", "1735700000", "45000.5"]


def _readers(tmp_path, dayfirst):
    import sys
    sys.path.insert(0, str(_ROOT / "web"))
    pytest.importorskip("streamlit")
    from sessions import LogRef, ProjectDoc, generate_script
    from ucm_app.tables import _read_log_for_scenarios
    import pm4py_ucm
    cols = ["id", "act", "end", "", "", dayfirst, ""]
    ns = {"__name__": "reader_matrix"}
    exec(generate_script(ProjectDoc(LogRef("upload", "log.csv", "csv", "",  # noqa: S102
                                           cols), {})), ns)
    path = tmp_path / "log.csv"

    def outcome(fn):
        try:
            df, notes = fn()
        except ValueError as exc:
            return "refused", str(exc)
        # The performer note follows the project's performer setting,
        # which the app's call leaves out.
        return ([str(t) for t in df["time:timestamp"]],
                [(n.code, n.count) for n in notes if n.code != "no_performer"])

    def both(raw):
        path.write_bytes(raw)

        def app():
            prof = []
            df = _read_log_for_scenarios(raw, "csv", cols, prof)
            return df, pm4py_ucm.data_quality_report(df, prof[0])

        def gen():
            notes = []
            return ns["read_log"](str(path), report=notes), notes
        return outcome(app), outcome(gen)
    return both


@pytest.mark.parametrize("dayfirst", [False, True])
def test_app_and_pipeline_read_every_stamp_pair_alike(tmp_path, dayfirst):
    both = _readers(tmp_path, dayfirst)
    for a in _SAMPLES:
        for b in _SAMPLES:
            raw = f"id,act,end\n01,A,{a}\n02,B,{b}\n03,C,{a}\n".encode()
            app, gen = both(raw)
            assert app == gen, (a, b, app, gen)
            if app[0] == "refused":
                continue
            # What remains: at least half of the present stamps, never a
            # third of the events quietly.
            present = sum(1 for v in (a, b, a) if v)
            assert 2 * len(app[0]) >= present, (a, b, app)


@pytest.mark.parametrize("dayfirst", [False, True])
def test_what_each_reader_keeps(tmp_path, dayfirst):
    both = _readers(tmp_path, dayfirst)

    def stamps(a, b):
        raw = f"id,act,end\n01,A,{a}\n02,B,{b}\n03,C,{a}\n".encode()
        app, gen = both(raw)
        assert app == gen
        return app[0]

    epoch = "2025-01-01 02:53:20+00:00"
    # Epochs are numbers: day-first plays no part.
    assert stamps("1735700000", "1735700000") == [epoch] * 3
    # Missing values among numbers: the others are kept.
    assert stamps("1735700000", "") == [epoch] * 2
    # Excel serial days (45000.5 is noon on 15 March 2023), with a gap.
    assert stamps("45000.5", "") == ["2023-03-15 12:00:00+00:00"] * 2
    # A text column where one stamp in three reads is a wrong mapping.
    assert stamps("bogus", "2024-06-03") == "refused"
    assert stamps("", "bogus") == "refused"
    # Two in three read: kept, the unreadable row left out.
    assert stamps("2024-06-03", "bogus") == ["2024-06-03 00:00:00+00:00"] * 2
    # Day-first changes the ambiguous text date only, never ISO.
    day = "2024-06-03 00:00:00+00:00" if dayfirst else "2024-03-06 00:00:00+00:00"
    got = stamps("03/06/2024", "2024-06-03")
    assert sorted(got) == sorted([day, day, "2024-06-03 00:00:00+00:00"])


def test_the_pipeline_profiles_only_when_asked(tmp_path, monkeypatch):
    """The raw profile costs time on a big log: the exported reader takes it
    only when the caller passes ``report``."""
    import pm4py_ucm
    import sys
    sys.path.insert(0, str(_ROOT / "web"))
    from sessions import LogRef, ProjectDoc, generate_script
    cols = ["id", "act", "end", "", ""]
    ns = {"__name__": "profile_gate"}
    exec(generate_script(ProjectDoc(LogRef("upload", "log.csv", "csv", "",  # noqa: S102
                                           cols), {})), ns)
    path = tmp_path / "log.csv"
    path.write_bytes(b"id,act,end\n1,A,2024-06-03\n1,B,2024-06-04\n")
    calls = []
    real = pm4py_ucm.profile_table
    monkeypatch.setattr(pm4py_ucm, "profile_table",
                        lambda *a, **k: calls.append(1) or real(*a, **k))
    assert len(ns["read_log"](str(path))) == 2
    assert calls == []
    notes = []
    ns["read_log"](str(path), report=notes)
    assert calls == [1]
