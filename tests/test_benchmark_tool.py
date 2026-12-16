"""tools/benchmark.py (#266): its synthetic logs have the shapes they
claim, its comparison with a baseline reads right, and one tiny run goes
from the log to the bundle.

The figures themselves are not tested: they belong to a machine.
"""
import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import benchmark  # noqa: E402


def _variants(path):
    cases = {}
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        cases.setdefault(r["case"], []).append(r["activity"])
    return rows, {tuple(v) for v in cases.values()}, len(cases)


def test_the_logs_have_the_shapes_they_claim(tmp_path):
    few, many, wide = (tmp_path / n for n in ("few.csv", "many.csv",
                                              "wide.csv"))
    benchmark.make_log(few, 400, "few", 2)
    benchmark.make_log(many, 400, "many", 2)
    benchmark.make_log(wide, 400, "few", 40)
    rows_few, v_few, n_few = _variants(few)
    _rows, v_many, n_many = _variants(many)
    rows_wide, v_wide, _n = _variants(wide)
    assert n_few == n_many == 400
    assert len(v_few) <= 8 and len(v_many) >= 20 * len(v_few)
    assert len(rows_wide[0]) - len(rows_few[0]) == 38
    # The wide log is the narrow one with more columns: the same paths.
    assert v_wide == v_few


def test_a_log_is_the_same_every_time(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    benchmark.make_log(a, 50, "many", 3)
    benchmark.make_log(b, 50, "many", 3)
    assert a.read_bytes() == b.read_bytes()


def _row(shape, stage, wall, cpu=1.0, rss=100.0, state="warm", **extra):
    return {"shape": shape, "state": state, "stage": stage,
            "wall_s": str(wall), "cpu_s": str(cpu), "peak_rss_mb": str(rss),
            "platform": "X", "python": "3", "pm4py": "2", "pandas": "3",
            "cpus": "8", **extra}


def test_the_comparison_gives_ratios_and_flags_the_slow_stage():
    base = [_row("wide", "open", 1.0), _row("wide", "model", 2.0),
            _row("wide", "check", 0.01), _row("wide", "import", 5.0,
                                              state="cold")]
    now = [_row("wide", "open", 1.1), _row("wide", "model", 5.0, rss=150.0),
           _row("wide", "check", 0.04), _row("wide", "import", 20.0,
                                             state="cold"),
           _row("new", "open", 1.0)]
    text, worst = benchmark.compare(now, base, max_ratio=1.5)
    lines = text.splitlines()
    model = next(ln for ln in lines if " model " in ln)
    assert "2.50" in model and "1.50" in model and "<-- slower" in model
    assert "<-- slower" not in next(ln for ln in lines if " open " in ln)
    # Too short to compare, and a shape the baseline lacks: left out.
    assert not [ln for ln in lines if " check " in ln or "new " in ln]
    # Importing Python packages is not the code under test: shown, not
    # counted in the worst ratio.
    assert worst == pytest.approx(2.5)
    assert "Not the same environment" not in text


def test_the_comparison_says_when_the_machine_differs():
    text, _worst = benchmark.compare(
        [_row("wide", "open", 1.0, pandas="4")],
        [_row("wide", "open", 1.0)])
    assert "Not the same environment" in text and "pandas: 3 -> 4" in text


def test_the_peak_memory_of_this_process_is_read():
    assert benchmark.peak_rss_mb() > 10


def test_one_tiny_run_goes_from_the_log_to_the_bundle(tmp_path, capsys):
    """Thirty cases through every stage, in a fresh process: the stages
    are the exported pipeline's functions, so a rename there breaks the
    tool, and this says so."""
    pytest.importorskip("pm4py")
    out = tmp_path / "rows.csv"
    code = benchmark.main(["--shapes", "tiny", "--scale", "0.1",
                           "--repeat", "1", "--out", str(out),
                           "--keep", str(tmp_path / "kept")])
    assert code == 0
    rows = benchmark.read_csv(out)
    assert tuple(rows[0]) == benchmark.FIELDS
    assert [(r["state"], r["stage"]) for r in rows] == (
        [("cold", s) for s in benchmark.STAGES]
        + [("warm", s) for s in benchmark.STAGES if s != "import"])
    assert {r["cases"] for r in rows} == {"30"}
    assert all(float(r["wall_s"]) >= 0 and float(r["peak_rss_mb"]) > 10
               for r in rows)
    total = next(r for r in rows if (r["state"], r["stage"])
                 == ("warm", "total"))
    parts = sum(float(r["wall_s"]) for r in rows if r["state"] == "warm"
                and r["stage"] != "total")
    assert float(total["wall_s"]) == pytest.approx(parts, abs=0.2)
    assert (tmp_path / "kept" / "tiny" / "out" / "model.jucm").is_file()
    assert "tiny" in capsys.readouterr().out


def test_a_different_workload_is_not_a_slowdown():
    """The same shape at another scale: twice the cases and twice the time
    is not a regression, and must not trip --max-ratio."""
    size = dict(events="2105", cases="300", variants="3", activities="8",
                attributes="5", clock="wall")
    base = [_row("tiny", "model", 1.0, **size)]
    now = [_row("tiny", "model", 2.0, **{**size, "events": "4210",
                                         "cases": "600"})]
    text, worst = benchmark.compare(now, base, max_ratio=1.5)
    assert worst == 0.0 and "<-- slower" not in text
    assert "different workload" in text
    assert "cases 300 -> 600" in text and "events 2105 -> 4210" in text
    # The same job, twice as slow, still is one.
    text, worst = benchmark.compare([_row("tiny", "model", 2.0, **size)],
                                    base, max_ratio=1.5)
    assert worst == 2.0 and "<-- slower" in text
