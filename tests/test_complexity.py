"""Tests for the discovery/replay cost screening in ``algo.complexity``.

The thresholds themselves are empirical (see ``docs/miner_performance.md``);
what is tested here is the contract around them -- that the profile counts
what it claims, that the screen fires on either trigger independently, and
that the replay probe either finishes the work or extrapolates it, never
silently doing neither.
"""
import pandas as pd
import pytest

from pm4py_ucm.algo import complexity as cx


def _log(sequences, case_offset=0):
    """Build a minimal XES-named DataFrame from ``{sequence: count}``."""
    rows = []
    cid = case_offset
    for seq, count in sequences.items():
        for _ in range(count):
            for i, act in enumerate(seq):
                rows.append({
                    cx.CASE_KEY: str(cid),
                    cx.ACTIVITY_KEY: act,
                    cx.TIMESTAMP_KEY: (pd.Timestamp("2026-01-01")
                                       + pd.Timedelta(minutes=i)),
                })
            cid += 1
    return pd.DataFrame(rows)


# --------------------------------------------------------------------- profile

def test_profile_counts_cases_activities_and_variants():
    log = _log({"abcd": 60, "abd": 20, "acbd": 40})
    p = cx.profile_log(log)
    assert p.cases == 120
    assert p.events == 60 * 4 + 20 * 3 + 40 * 4
    assert p.activities == 4          # a, b, c, d
    assert p.seq_variants == 3
    assert p.trace_len_median == 4.0
    assert p.trace_len_max == 4


def test_variant_ratio_flags_all_unique_logs():
    # Every case its own sequence: the shape that makes mining expensive.
    unique = {"a" * n: 1 for n in range(2, 12)}
    p = cx.profile_log(_log(unique))
    assert p.variant_ratio == 1.0

    p2 = cx.profile_log(_log({"abc": 50}))
    assert p2.variant_ratio == pytest.approx(1 / 50)


def test_profile_accepts_non_xes_column_names():
    log = _log({"abc": 5}).rename(columns={
        cx.CASE_KEY: "cid", cx.ACTIVITY_KEY: "act", cx.TIMESTAMP_KEY: "ts"})
    p = cx.profile_log(log, case_id_key="cid", activity_key="act",
                       timestamp_key="ts")
    assert p.cases == 5 and p.activities == 3


def test_profile_orders_events_by_timestamp():
    """Variants must not depend on row order in the source file."""
    log = _log({"abc": 4})
    p_ordered = cx.profile_log(log)
    p_shuffled = cx.profile_log(log.sample(frac=1.0, random_state=7))
    assert p_ordered.seq_variants == p_shuffled.seq_variants == 1


# ---------------------------------------------------------------------- screen

def test_screen_is_quiet_on_a_small_log():
    risk = cx.screen_mining(cx.profile_log(_log({"abcd": 10})))
    assert risk.high is False
    assert risk.triggers == []


def test_each_threshold_fires_independently():
    p = cx.profile_log(_log({"abcd": 10}))

    by_variants = cx.screen_mining(p, variant_limit=0, activity_limit=999)
    assert by_variants.high and len(by_variants.triggers) == 1
    assert "sequence" in by_variants.triggers[0]

    by_activities = cx.screen_mining(p, variant_limit=999, activity_limit=0)
    assert by_activities.high and len(by_activities.triggers) == 1
    assert "activities" in by_activities.triggers[0]

    both = cx.screen_mining(p, variant_limit=0, activity_limit=0)
    assert both.high and len(both.triggers) == 2


def test_screen_reason_never_promises_a_duration():
    """Mining time is not predictable from these statistics; the reason
    text must not imply otherwise."""
    p = cx.profile_log(_log({"abcd": 10}))
    for risk in (cx.screen_mining(p),
                 cx.screen_mining(p, variant_limit=0, activity_limit=0)):
        assert "second" not in risk.reason.lower()
        assert "minute" not in risk.reason.lower()


def test_screen_calls_out_all_unique_logs():
    unique = {"a" * n: 1 for n in range(2, 30)}
    risk = cx.screen_mining(cx.profile_log(_log(unique)),
                            variant_limit=0, activity_limit=999)
    assert "unique" in risk.reason


# ---------------------------------------------------------------------- replay

@pytest.fixture(scope="module")
def log_and_tree():
    pm4py = pytest.importorskip("pm4py")
    log = _log({"abcd": 60, "abd": 20, "acbd": 40, "axd": 5})
    return log, pm4py.discover_process_tree_inductive(log)


def test_cheap_replay_is_completed_not_estimated(log_and_tree):
    log, tree = log_and_tree
    est = cx.estimate_replay(log, tree, time_budget=60.0)
    assert est.complete is True
    assert est.sampled_cases == est.total_cases
    # A completed probe hands back the real clustering: nothing to redo.
    assert est.clustering is not None
    assert len(est.clustering.variants) > 0


def test_zero_budget_forces_an_extrapolation(log_and_tree):
    log, tree = log_and_tree
    est = cx.estimate_replay(log, tree, time_budget=0.0, probe_cases=10)
    assert est.complete is False
    assert est.sampled_cases == 10
    assert est.total_cases == 125
    assert est.estimated_total_s > 0
    # Nothing was fully computed, so no clustering may be claimed.
    assert est.clustering is None


def test_probe_larger_than_the_log_is_exact(log_and_tree):
    log, tree = log_and_tree
    est = cx.estimate_replay(log, tree, probe_cases=10_000, time_budget=0.0)
    assert est.complete is True
    assert est.sampled_cases == est.total_cases == 125
    assert est.estimated_total_s == est.elapsed_s


def test_empty_log_is_not_an_error():
    empty = pd.DataFrame({cx.CASE_KEY: [], cx.ACTIVITY_KEY: [],
                          cx.TIMESTAMP_KEY: []})
    est = cx.estimate_replay(empty, tree=None)
    assert est.total_cases == 0 and est.complete and est.estimated_total_s == 0


# ----------------------------------------------------- a split model (#167)

def _mixture(n_values=3, acts_per_value=4, cases=5, big=None):
    """A log of ``n_values`` unrelated processes, told apart by the case
    attribute ``service``: each has its own ``acts_per_value`` activities,
    in one sequence. ``big`` names a value that gets ``big[1]`` activities
    instead."""
    frames = []
    for v in range(n_values):
        name = f"S{v}"
        n_acts = big[1] if big and big[0] == name else acts_per_value
        seq = tuple(f"{name}_a{i}" for i in range(n_acts))
        df = _log({seq: cases}, case_offset=v * 1000)
        df["case:service"] = name
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def test_a_mixture_trips_the_whole_log_screen_but_not_the_split():
    """Twenty services of four activities each: 80 activities in the log,
    over the limit of 50, and four in each model that is mined."""
    log = _mixture(n_values=20)
    assert cx.screen_mining(cx.profile_log(log)).high
    split = cx.screen_split(log, "case:service")
    assert not split.risk.high and split.high_values == []
    assert len(split.profiles) == 20
    assert {p.activities for p in split.profiles.values()} == {4}
    assert split.largest.activities == 4
    assert split.risk.reason == (
        "Split by case:service: 20 values, none with more than 4 "
        "activities or 1 distinct sequences -- mining should be quick.")


def test_a_value_that_is_large_on_its_own_still_trips_the_split():
    log = _mixture(n_values=4, big=("S2", 60))
    split = cx.screen_split(log, "case:service")
    assert split.risk.high and split.high_values == ["S2"]
    assert split.profiles["S2"].activities == 60
    assert split.risk.triggers == ["S2: 60 distinct activities"]
    assert split.risk.reason.startswith(
        "Split by case:service, 1 of 4 values are still large "
        "(S2: 60 distinct activities). Mining that value may take")
    assert not split.risks["S0"].high


def test_the_split_screen_takes_the_same_limits():
    log = _mixture(n_values=3)
    split = cx.screen_split(log, "case:service", activity_limit=3)
    assert split.high_values == ["S0", "S1", "S2"]
    assert "3 of 3 values are still large" in split.risk.reason
    assert "Mining those values" in split.risk.reason


def test_the_split_screen_measures_the_cells_that_are_mined():
    """Same partition as ``discover_ucm_by_attribute``: the values and
    their case counts are the family's cells."""
    pm4py_ucm = pytest.importorskip("pm4py_ucm")
    pytest.importorskip("pm4py")
    log = _mixture(n_values=3, cases=4)
    _, family = pm4py_ucm.discover_ucm_by_attribute(
        log, "case:service", return_family=True)
    split = cx.screen_split(log, "case:service")
    assert {c.label: c.n_cases for c in family.cells} \
        == {v: p.cases for v, p in split.profiles.items()}


def test_the_split_replay_estimate_adds_the_values_up():
    pytest.importorskip("pm4py")
    log = _mixture(n_values=3, cases=6)
    est = cx.estimate_replay_split(log, "case:service", time_budget=30.0)
    assert (est.total_cases, est.sampled_cases) == (18, 18)
    assert est.complete and est.noise_rate == 0.0
    assert 0 < est.estimated_total_s <= est.elapsed_s
    assert est.clustering is None


def test_the_split_replay_estimate_extrapolates_per_value(monkeypatch):
    """Each value is probed on its own tree with its share of the budget;
    a value too big for its share is extrapolated and the total says so."""
    pytest.importorskip("pm4py")
    log = _mixture(n_values=2, cases=40)
    seen = []

    def fake(df, tree, *, time_budget, probe_cases, **kw):
        n = df[cx.CASE_KEY].nunique()
        seen.append((n, round(time_budget, 3),
                     sorted(df["case:service"].unique())))
        done = len(seen) == 1                 # the first value fits
        return cx.ReplayEstimate(n, n if done else 10, 1.0,
                                 1.0 if done else 8.0, done,
                                 0.0 if done else 0.5)

    monkeypatch.setattr(cx, "estimate_replay", fake)
    est = cx.estimate_replay_split(log, "case:service", time_budget=10.0)
    assert seen == [(40, 5.0, ["S0"]), (40, 5.0, ["S1"])]
    assert (est.total_cases, est.sampled_cases) == (80, 50)
    assert est.elapsed_s == 2.0 and est.estimated_total_s == 9.0
    assert not est.complete
    assert est.noise_rate == pytest.approx(0.5 * 10 / 50)


def test_the_app_drops_replay_metrics_from_a_split_when_replay_is_declined():
    """``_without_traversal`` (web/ucm_app/mining.py): the split miner
    replays whenever a replay-based metric is asked for, so declining the
    replay has to take them out of what is asked."""
    from pm4py_ucm.algo.performance import TRAVERSAL_METRICS
    pytest.importorskip("streamlit")
    import sys
    from pathlib import Path
    web = str(Path(__file__).resolve().parent.parent / "web")
    if web not in sys.path:
        sys.path.insert(0, web)
    from ucm_app.mining import _without_traversal

    replay = sorted(TRAVERSAL_METRICS)[0]
    nodes, edges = _without_traversal(
        ["frequency", replay], (replay, "sojourn_mean_time"))
    assert nodes == ("frequency",) and edges == ("sojourn_mean_time",)
    assert _without_traversal(None, []) == ((), ())
