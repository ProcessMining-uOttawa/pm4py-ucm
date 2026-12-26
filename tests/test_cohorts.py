"""Two groups of cases within each kind of case, and what they really
repeated (``algo.cohorts``), on logs whose answer is built in."""
from __future__ import annotations

import pytest

pytest.importorskip("pm4py")
import pandas as pd  # noqa: E402

from pm4py_ucm.algo.cohorts import (  # noqa: E402
    cases_with, compare_cohorts, observed_repetitions)

H = 3600.0
T0 = pd.Timestamp("2026-01-05", tz="UTC")


def log_of(cases):
    """``cases``: (id, activities, hours start to end, extra columns)."""
    return pd.DataFrame([
        {"case:concept:name": cid, "concept:name": act, **extra,
         "time:timestamp": T0 + pd.Timedelta(
             hours=hours * i / (len(acts) - 1))}
        for cid, acts, hours, extra in cases for i, act in enumerate(acts)])


def two_kinds(hours):
    """``hours[(looped, kind)]``: (cases, duration)."""
    out = []
    for (loop, kind), (n, h) in hours.items():
        for i in range(n):
            acts = ["Start", "Fix", "Fix", "End"] if loop else [
                "Start", "End"]
            out.append((f"{loop}-{kind}-{i}", acts, h + i % 3 - 1,
                        {"case:kind": kind, "cost": 10 if loop else 4}))
    return log_of(out)


def groups(log):
    loop = cases_with(log, "Fix", times=2)
    rest = set(log["case:concept:name"]) - set(loop)
    return rest, loop


def test_a_gap_that_only_the_mix_of_cases_makes_disappears():
    """Looping cases look slower: most of them are of the slow kind."""
    log = two_kinds({(True, "slow"): (40, 100), (True, "fast"): (12, 20),
                     (False, "slow"): (12, 100), (False, "fast"): (40, 20)})
    got = compare_cohorts(log, *groups(log), by="kind")
    assert got.overall.b_minus_a_s > 75 * H
    assert got.overall.direction == 1 and got.verdict == "disappears"
    assert {g.value: g.b_minus_a_s for g in got.within} == {
        "slow": 0.0, "fast": 0.0}


def test_a_gap_in_every_kind_persists_and_the_sign_follows_the_order():
    log = two_kinds({(True, "slow"): (20, 140), (True, "fast"): (20, 40),
                     (False, "slow"): (20, 100), (False, "fast"): (20, 20)})
    a, b = groups(log)
    got = compare_cohorts(log, a, b, by="case:kind", cost_columns=["cost"])
    assert got.verdict == "persists"
    assert [g.b_minus_a_s for g in got.within] == [20 * H, 40 * H]
    assert got.overall.a.cost_per_case == 8      # 2 events at 4
    assert got.overall.b_minus_a_cost == 32      # 4 events at 10, less 8
    turned = compare_cohorts(log, b, a, by="kind")
    assert turned.verdict == "persists"
    assert turned.overall.b_minus_a_s == -got.overall.b_minus_a_s


def test_small_groups_and_mixed_signs_are_not_a_finding():
    log = two_kinds({(True, "slow"): (20, 140), (True, "fast"): (20, 10),
                     (False, "slow"): (20, 100), (False, "fast"): (20, 20)})
    got = compare_cohorts(log, *groups(log), by="kind")
    assert got.verdict == "varies"
    few = two_kinds({(True, "slow"): (20, 140), (True, "fast"): (3, 40),
                     (False, "slow"): (20, 100), (False, "fast"): (20, 20)})
    got = compare_cohorts(few, *groups(few), by="kind")
    assert got.verdict == "cannot_be_judged"
    assert [g.comparable for g in got.within] == [True, False]


def test_bad_requests_say_what_is_wrong():
    log = two_kinds({(True, "slow"): (12, 9), (False, "fast"): (12, 5)})
    a, b = groups(log)
    with pytest.raises(ValueError, match="share 1 case"):
        compare_cohorts(log, [*a, next(iter(b))], b)
    with pytest.raises(ValueError, match="Detected attributes"):
        compare_cohorts(log, a, b, by="colour")


def test_repetitions_are_counted_in_the_log():
    log = log_of([("1", ["S", "F", "F", "F", "E"], 4, {}),
                  ("2", ["S", "F", "E"], 4, {}), ("3", ["S", "E"], 4, {}),
                  ("4", ["S", "E"], 4, {})])
    got = observed_repetitions({"x": ["1", "2", "3", "4"], "y": ["3"]}, log)
    fix = got["x"]["F"]
    assert (fix.per_case, fix.repeating, fix.most) == (1.0, 0.25, 3)
    assert "F" not in got["y"] and got["y"]["S"].per_case == 1
