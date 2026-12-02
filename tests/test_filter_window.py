"""The *Filter the log…* window (#190): its pure helpers, the five
time-window modes, and the order the filters apply in."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

from ucm_app import filterwin as fw  # noqa: E402  (no streamlit)
from pm4py_ucm.util.timing import TIME_MODES, filter_time_window  # noqa: E402


def _log(rows):
    """rows: (case, activity, timestamp) — a minimal pm4py DataFrame."""
    df = pd.DataFrame(rows, columns=["case:concept:name", "concept:name",
                                     "time:timestamp"])
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


# Window: January. Case a ends inside, b is inside, c starts inside,
# d is outside, e spans the whole window.
LOG = _log([
    ("a", "X", "2023-12-20"), ("a", "Y", "2024-01-10"),
    ("b", "X", "2024-01-05"), ("b", "Y", "2024-01-20"),
    ("c", "X", "2024-01-25"), ("c", "Y", "2024-02-10"),
    ("d", "X", "2024-03-01"), ("d", "Y", "2024-03-05"),
    ("e", "X", "2023-12-01"), ("e", "Y", "2024-02-20"),
])
LO, HI = "2024-01-01 00:00:00", "2024-01-31 23:59:59"


def _cases(df):
    return sorted(df["case:concept:name"].unique())


@pytest.mark.parametrize("mode,expected", [
    ("traces_contained", ["b"]),
    ("traces_intersecting", ["a", "b", "c", "e"]),
    ("case_started", ["b", "c"]),
    ("case_completed", ["a", "b"]),
])
def test_time_modes_select_the_right_cases(mode, expected):
    assert _cases(filter_time_window(LOG, LO, HI, mode)) == expected


def test_trim_keeps_only_the_events_inside():
    out = filter_time_window(LOG, LO, HI, "events")
    assert sorted(out["time:timestamp"].dt.strftime("%m-%d")) == [
        "01-05", "01-10", "01-20", "01-25"]


def test_started_uses_the_earliest_start_on_an_interval_log():
    df = LOG.copy()
    # Case c's first activity started in December: it did not start in
    # January, although its first completion is in January.
    df["start_timestamp"] = df["time:timestamp"]
    df.loc[(df["case:concept:name"] == "c") & (df["concept:name"] == "X"),
           "start_timestamp"] = pd.Timestamp("2023-12-28", tz="UTC")
    assert _cases(filter_time_window(df, LO, HI, "case_started")) == ["b"]


def test_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        filter_time_window(LOG, LO, HI, "around")


def test_the_window_knows_every_library_mode():
    assert set(fw.TIME_MODES) == set(TIME_MODES)
    for mode in TIME_MODES:
        svg = fw.time_mode_svg(mode)
        assert svg.startswith("<svg") and svg.endswith("</svg>")


def _pipelines():
    """The app's ``_apply_log_filters`` and the exporter's emitted
    ``apply_log_filters``, both exec'd from source: ``ucm_app.logdata``
    imports Streamlit, which CI does not install."""
    import typing
    import pm4py
    from sessions import codegen
    src = (Path(__file__).resolve().parent.parent / "web" / "ucm_app"
           / "logdata.py").read_text(encoding="utf-8")
    app_ns = {"pd": pd, "pm4py": pm4py, **vars(typing)}
    exec(compile(src[src.index("def _apply_rename("):
                     src.index("def _filter_summary(")],
                 "<logdata slice>", "exec"), app_ns)
    h = codegen._HELPERS
    gen_ns = {"pd": pd, "pm4py": pm4py}
    exec(compile(h[h.index("def apply_rename("):h.index("def resource_params(")],
                 "<codegen._HELPERS>", "exec"), gen_ns)
    return app_ns["_apply_log_filters"], gen_ns["apply_log_filters"]


@pytest.mark.parametrize("which", [0, 1], ids=["app", "export"])
def test_time_window_applies_before_the_variant_ranks(which):
    """Variant ranks are counted on the cases in the window, as the window's
    Variants tab shows them (before #190 the window came last) — in the app
    and in the exported script alike."""
    _apply_log_filters = _pipelines()[which]
    rows = []
    # Outside the window: 5 cases of X,Y. Inside: 1 of X,Z and 2 of X,W.
    for i in range(5):
        rows += [(f"o{i}", "X", "2023-06-01"), (f"o{i}", "Y", "2023-06-02")]
    rows += [("i0", "X", "2024-01-03"), ("i0", "Z", "2024-01-04")]
    for i in (1, 2):
        rows += [(f"i{i}", "X", "2024-01-05"), (f"i{i}", "W", "2024-01-06")]
    spec = tuple(sorted({
        "time_from": LO, "time_to": HI, "time_mode": "traces_contained",
        "variant_ranks": (1, 1)}.items()))
    # The top variant in January is X,W: both its cases are kept.
    assert _cases(_apply_log_filters(_log(rows), spec)) == ["i1", "i2"]


def test_coerce_reads_a_json_round_tripped_spec():
    got = fw.coerce({"activity_ranks": [1, 50], "exclude_activities": ["B", "A"],
                     "attr_expr": "  x  ", "time_from": "2024-01-01 00:00:00",
                     "time_to": "2024-01-31 23:59:59", "time_mode": "bogus",
                     "rename_map": [["a", "b"]], "variant_cap": [1, 2, []]})
    assert got == {"activity_ranks": (1, 50),
                   "exclude_activities": ("A", "B"), "attr_expr": "x",
                   "time_from": "2024-01-01 00:00:00",
                   "time_to": "2024-01-31 23:59:59",
                   "time_mode": fw.DEFAULT_TIME_MODE}


def test_an_old_project_keeps_its_time_mode():
    for mode in ("traces_contained", "traces_intersecting"):
        assert fw.coerce({"time_from": LO, "time_to": HI,
                          "time_mode": mode})["time_mode"] == mode


def test_build_spec_matches_the_pre_190_spec_shape():
    spec = fw.build_spec({"b": "B", "a": "A"}, ("X",),
                         (1, 20, [["activity_ranks", [1, 5]]]),
                         {"duration_pct": (0, 90)})
    assert spec == (
        ("activity_cap", ("X",)),
        ("duration_pct", (0, 90)),
        ("rename_map", (("a", "A"), ("b", "B"))),
        ("variant_cap", (1, 20, (("activity_ranks", (1, 5)),))),
    )
    hash(spec)
    assert fw.build_spec(None, None, None, None) == ()


def test_badges_and_populations():
    spec = fw.build_spec({"a": "A"}, None, (1, 5, ()), {
        "activity_ranks": (1, 9), "exclude_activities": ("Q",),
        "time_from": LO, "time_to": HI, "time_mode": "events",
        "variant_ranks": (1, 3)})
    assert fw.badges(spec) == {"activities": 2, "cases": 0, "time": 1,
                               "cycle": 0, "variants": 2}
    assert fw.n_filters(spec) == 5
    # The Activities tab ranks the log after the rename and the variant cap.
    assert [k for k, _ in fw.before(spec, 2)] == ["rename_map", "variant_cap"]
    # The Variants tab ranks everything but its own ranks.
    assert "variant_ranks" not in dict(fw.before(spec, 6))
    assert "time_mode" in dict(fw.before(spec, 6))


def test_small_helpers():
    assert fw.clamp_range((1, 500), 40) is None          # covers everything
    assert fw.clamp_range((5, 500), 40) == (5, 40)
    assert fw.clamp_range(None, 10) is None
    assert fw.matches(["Check data", "Pay", "check fee"], "CHECK") == (
        "Check data", "check fee")
    assert fw.matches(["a"], "  ") == ()
    spec = {"activity_ranks": (2, 3), "exclude_activities": ("C",)}
    assert [fw.why_out(r, a, spec) for r, a in
            ((1, "A"), (2, "B"), (3, "C"), (4, "D"))] == [
        "rank < 2", "", "excluded", "rank > 3"]
    assert fw.cumulative_share([3, 1]) == (75.0, 100.0)
    assert fw.human_duration(30) == "30 s"
    assert fw.human_duration(3 * 86400) == "3.0 d"
