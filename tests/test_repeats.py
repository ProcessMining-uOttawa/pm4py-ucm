"""Collapse repeated events (#184): the library function, its summary, the
filter-window spec, and the app / exported-script pipelines."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

from pm4py_ucm import collapse_repeats, repeat_summary  # noqa: E402
from ucm_app import filterwin as fw  # noqa: E402  (no streamlit)

T0 = pd.Timestamp("2024-01-01", tz="UTC")


def _t(minutes):
    return T0 + pd.Timedelta(minutes=minutes)


def _log(rows, start=False):
    """rows: (case, activity, minutes[, start_minutes], resource, cost)."""
    cols = ["case:concept:name", "concept:name", "time:timestamp"]
    if start:
        cols.append("start_timestamp")
    cols += ["org:resource", "cost"]
    df = pd.DataFrame(rows, columns=cols)
    df["time:timestamp"] = df["time:timestamp"].map(_t)
    if start:
        df["start_timestamp"] = df["start_timestamp"].map(_t)
    return df


#: a: A A A B A(later) — b: B B (same instant) — c: C (no repeat)
LOG = _log([
    ("a", "A", 0, "u1", 1.0), ("a", "A", 1, "u2", 2.0),
    ("a", "A", 2, "u3", 4.0), ("a", "B", 3, "u1", 8.0),
    ("a", "A", 200, "u4", 16.0),
    ("b", "B", 0, "u1", 1.0), ("b", "B", 0, "u2", 1.0),
    ("c", "C", 5, "u1", 3.0),
])


def _seq(df):
    return {c: list(g["concept:name"]) for c, g in df.groupby(
        "case:concept:name", sort=True)}


def test_first_last_and_merge():
    first = collapse_repeats(LOG, keep="first")
    assert _seq(first) == {"a": ["A", "B", "A"], "b": ["B"], "c": ["C"]}
    assert list(first.index) == [0, 3, 4, 5, 7]           # log order kept
    assert first.loc[0, "org:resource"] == "u1"
    last = collapse_repeats(LOG, keep="last")
    assert list(last.index) == [2, 3, 4, 6, 7]
    merged = collapse_repeats(LOG, keep="merge", agg={"cost": "sum"})
    assert _seq(merged) == _seq(first)
    row = merged.loc[0]
    assert row["org:resource"] == "u1"                     # first performer
    assert row["time:timestamp"] == _t(2)                  # last completion
    assert row["cost"] == 7.0
    assert merged["cost"].sum() == LOG["cost"].sum()       # costs preserved
    assert str(merged["time:timestamp"].dtype) == str(
        LOG["time:timestamp"].dtype)                       # tz kept
    # Unlisted columns keep the first event's value under merge.
    assert collapse_repeats(LOG, keep="merge").loc[0, "cost"] == 1.0


def test_the_threshold_keeps_rework_done_later():
    log = _log([("x", "A", 0, "u", 0.0), ("x", "A", 1, "u", 0.0),
                ("x", "A", 90, "u", 0.0)])
    assert _seq(collapse_repeats(log, within=60))["x"] == ["A", "A"]
    assert _seq(collapse_repeats(log, within=60 * 90))["x"] == ["A"]
    assert _seq(collapse_repeats(log))["x"] == ["A"]
    # Another activity in between always ends a run.
    assert _seq(collapse_repeats(LOG, within=10 ** 9))["a"] == ["A", "B",
                                                                "A"]


def test_activity_scope():
    only_b = collapse_repeats(LOG, activities=["B"])
    assert _seq(only_b)["a"] == ["A", "A", "A", "B", "A"]
    assert _seq(only_b)["b"] == ["B"]


def test_overlapping_events_are_concurrency_not_a_repeat():
    # (case, act, complete, start, resource, cost)
    log = _log([("x", "A", 10, 0, "u1", 1.0), ("x", "A", 12, 5, "u2", 1.0),
                ("y", "A", 10, 0, "u1", 1.0), ("y", "A", 20, 15, "u2", 2.0)],
               start=True)
    out = collapse_repeats(log, keep="merge", agg={"cost": "sum"})
    assert _seq(out) == {"x": ["A", "A"], "y": ["A"]}
    y = out[out["case:concept:name"] == "y"].iloc[0]
    assert y["start_timestamp"] == _t(0) and y["time:timestamp"] == _t(20)
    assert y["cost"] == 3.0
    # The threshold measures from completion to the next start.
    assert len(collapse_repeats(log, within=4 * 60)) == 4
    assert len(collapse_repeats(log, within=5 * 60)) == 3


def test_a_sum_of_missing_costs_stays_missing_and_text_costs_add_up():
    log = _log([("x", "A", 0, "u", None), ("x", "A", 1, "u", None)])
    assert pd.isna(collapse_repeats(log, keep="merge",
                                    agg={"cost": "sum"})["cost"].iloc[0])
    log = _log([("x", "A", 0, "u", "2.5"), ("x", "A", 1, "u", "1")])
    assert collapse_repeats(log, keep="merge",
                            agg={"cost": "sum"})["cost"].iloc[0] == 3.5


def test_nothing_to_collapse_and_bad_arguments():
    log = LOG[LOG["case:concept:name"] == "c"]
    assert collapse_repeats(log) is log
    assert collapse_repeats(LOG.iloc[:0]).empty
    with pytest.raises(ValueError):
        collapse_repeats(LOG, keep="middle")
    with pytest.raises(ValueError):
        collapse_repeats(LOG, keep="merge", agg={"cost": "median"})


def test_a_shuffled_log_collapses_the_same():
    shuffled = LOG.sample(frac=1.0, random_state=3)
    assert _seq(collapse_repeats(shuffled)) == _seq(collapse_repeats(LOG))


def test_the_summary_counts_what_collapse_removes():
    s = repeat_summary(LOG)
    assert s.to_dict("index") == {
        "A": {"runs": 1, "events_removed": 2, "cases": 1},
        "B": {"runs": 1, "events_removed": 1, "cases": 1}}
    assert s.attrs["cases"] == 2
    assert int(s["events_removed"].sum()) == len(LOG) - len(
        collapse_repeats(LOG))
    assert repeat_summary(LOG, activities=["C"]).empty
    assert repeat_summary(LOG.iloc[:0]).attrs["cases"] == 0


# ---- the filter window's spec -------------------------------------------------

def test_the_spec_round_trips_through_json():
    got = fw.coerce({"collapse_repeats": [["B", "A"], "30", "merge",
                                          ["cost"]]})
    assert got == {"collapse_repeats": (("A", "B"), 30.0, "merge",
                                        ("cost",))}
    assert fw.coerce({"collapse_repeats": [None, None, "first",
                                           ["cost"]]}) == {
        "collapse_repeats": (None, None, "first", ())}   # sums: merge only
    assert fw.coerce({"collapse_repeats": [None, None, "middle"]}) == {}
    assert fw.coerce({"collapse_repeats": None}) == {}
    spec = fw.build_spec(None, None, None, got)
    assert fw.badges(spec)["cleaning"] == 1
    assert fw.before(spec, fw.REPEATS_STAGE) == ()
    assert fw.before(spec, fw.stage("cleaning")) == spec


def _pipelines():
    from tests.test_filter_window import _pipelines as p
    return p()


@pytest.mark.parametrize("which", [0, 1], ids=["app", "export"])
def test_collapse_comes_right_after_the_rename(which):
    """Renamed alike → one run; collapsing before the activity filters keeps
    A A B A → A B A (excluding B first would join the runs into one A)."""
    apply = _pipelines()[which]
    log = _log([("x", "Save", 0, "u", 1.0), ("x", "Save draft", 1, "u", 2.0),
                ("x", "B", 2, "u", 0.0), ("x", "Save", 3, "u", 4.0)])
    spec = tuple(sorted({
        "rename_map": (("Save draft", "Save"),),
        "collapse_repeats": (None, None, "merge", ("cost",)),
        "exclude_activities": ("B",),
        "length_range": (2, 9)}.items()))
    out = apply(log, spec)
    assert list(out["concept:name"]) == ["Save", "Save"]
    assert list(out["cost"]) == [3.0, 4.0]


# ---- before / after on a real sample ------------------------------------------

_REFUND = (Path(__file__).resolve().parent.parent / "web" / "samples"
           / "RefundProcess.csv")


@pytest.mark.skipif(not _REFUND.exists(), reason="bundled sample not present")
def test_the_refund_sample_loses_its_self_loops_and_nothing_else():
    """The directly-follows graph after collapsing one activity is the one
    before, minus that activity's self-loop: no other edge, start or end
    changes."""
    import pm4py
    df = pd.read_csv(_REFUND).rename(columns={
        "Case ID": "case:concept:name", "Activity": "concept:name",
        "Timestamp": "time:timestamp"})
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"],
                                          format="mixed")
    act = "Missing documents requested"
    before, s1, e1 = pm4py.discover_dfg(df)
    after, s2, e2 = pm4py.discover_dfg(collapse_repeats(df,
                                                        activities=[act]))
    assert before[(act, act)] > 0 and (act, act) not in after
    assert {k: v for k, v in before.items() if k != (act, act)} == dict(after)
    assert (dict(s1), dict(e1)) == (dict(s2), dict(e2))
