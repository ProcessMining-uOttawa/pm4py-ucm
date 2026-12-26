"""Before and after a date (``pm4py_ucm.algo.periods``), on logs made with a
known change, and on logs without one."""
import random

import pandas as pd
import pytest

from pm4py_ucm.algo import periods as P

T0 = pd.Timestamp("2026-01-05", tz="UTC")
DAY = 86400.0
HALF = T0 + pd.Timedelta(days=100)


def made(seed=1, n=400, wait=lambda day: 10.0, pay=lambda day: 2.0,
         stop=None, kind=lambda day, rng: rng.choice("xy")):
    """Two cases a day for ``n / 2`` days: File, a wait, Check, a wait, Pay.
    With ``stop`` (a day), nothing is recorded after it."""
    rng, rows = random.Random(seed), []
    for i in range(n):
        day = i / 2
        t = day
        k = kind(day, rng)
        for act, mean in (("File", 0), ("Check", wait(day)),
                          ("Pay", pay(day))):
            begin = t + mean * rng.uniform(.5, 1.5)
            t = begin + .1 * rng.uniform(.5, 1.5)
            if stop is not None and t > stop:
                break
            rows.append({"case:concept:name": f"c{i}", "concept:name": act,
                         "start_timestamp": T0 + pd.Timedelta(days=begin),
                         "time:timestamp": T0 + pd.Timedelta(days=t),
                         "case:kind": k})
    return pd.DataFrame(rows)


def changed(got):
    return {(s.kind, s.name): s.verdict for s in got.steps
            if s.verdict not in (P.SAME, P.UNKNOWN)}


def test_a_wait_that_fell_is_found_and_nothing_else():
    log = made(wait=lambda d: 10.0 if d < 100 else 5.0)
    got = P.compare_periods(log, HALF, target_s=9 * DAY,
                            final_activities=["Pay"])
    assert got.verdict == P.SHORTER and got.already == P.SAME
    assert changed(got) == {("wait", ("File", "Check")): P.SHORTER}
    assert got.before.median_s / DAY == pytest.approx(12.3, abs=1)
    assert got.after.median_s / DAY == pytest.approx(7.3, abs=1)
    assert got.after.within_target > .7 > .3 > got.before.within_target
    assert got.before.per_week == pytest.approx(14, abs=.1)
    assert not got.mix and got.attributes == 1


def test_a_wait_that_moved_to_the_next_step_is_seen():
    log = made(wait=lambda d: 10.0 if d < 100 else 5.0,
               pay=lambda d: 2.0 if d < 100 else 7.0)
    got = P.compare_periods(log, HALF)
    assert got.verdict == P.SAME
    assert changed(got) == {("wait", ("File", "Check")): P.SHORTER,
                            ("wait", ("Check", "Pay")): P.LONGER}


@pytest.mark.parametrize("seed", range(6))
def test_without_a_change_nothing_is_found(seed):
    """Also when the log stops while many recent cases are open, where the
    finished ones alone are shorter."""
    for stop in (None, 112):
        log = made(seed, stop=stop, n=400 if stop is None else 222)
        got = P.compare_periods(log, HALF, final_activities=["Pay"])
        assert got.verdict in (P.SAME, P.UNKNOWN) and not changed(got)
        assert got.already == P.SAME
        if stop:
            assert got.after.open > 0


def test_open_cases_do_not_make_the_recent_period_look_faster():
    """Cases of 12 days on both sides, and a log that ends 13 days after the
    change: of the recent ones, only those that were quick are finished."""
    log = made(3, n=230, stop=115, wait=lambda d: 10.0)
    done = P.compare_periods(log, HALF, final_activities=["Pay"])
    ends = log[log["concept:name"] == "Pay"].set_index("case:concept:name")
    starts = log.groupby("case:concept:name")["start_timestamp"].min()
    naive = (ends["time:timestamp"] - starts.loc[ends.index]).dt.days
    recent = starts.loc[ends.index] >= HALF
    assert naive[recent].median() < naive[~recent].median() - 1
    assert done.after.median_s is None or done.after.median_s > 10.5 * DAY
    assert done.verdict in (P.SAME, P.UNKNOWN)


def test_a_drift_before_the_change_is_told():
    log = made(wait=lambda d: 14.0 - d / 12)
    got = P.compare_periods(log, HALF)
    assert got.verdict == got.already == P.SHORTER


def test_another_kind_of_case_is_told():
    log = made(kind=lambda d, r: r.choice("xy" if d < 100 else "xyyyyy"))
    got = P.compare_periods(log, HALF)
    assert [m.attribute for m in got.mix] == ["case:kind"]
    assert {v[0] for v in got.mix[0].values} == {"x", "y"}


def test_a_step_that_disappears_and_too_few_cases():
    log = made()
    late = log["case:concept:name"].str[1:].astype(int) >= 200
    log = log[~(late & (log["concept:name"] == "Check"))]
    got = P.compare_periods(log, HALF)
    assert changed(got)[("share", ("Check",))] == P.LESS
    few = P.compare_periods(made(n=210), HALF)
    assert few.verdict == P.UNKNOWN and not changed(few) and not few.mix
    with pytest.raises(ValueError, match="no case"):
        P.compare_periods(log, T0 - pd.Timedelta(days=1))


def test_the_estimate_with_open_cases_by_hand():
    """1, 2, 3+ (open), 4: after 3, one case is left, so half of what
    remained at 2 ends at 4."""
    times, still = P.kaplan_meier([1, 2, 3, 4], [True, True, False, True])
    assert times.tolist() == [1, 2, 4]
    assert still.tolist() == pytest.approx([.75, .5, 0])
    assert P._median(times, still) == 3
    assert P._median(*P.kaplan_meier([1, 5, 5], [True, False, False])) is None
    # Without open cases it is the usual median.
    for values in ([3, 1, 2], [4, 1, 2, 3], [2, 2, 2]):
        assert P._median(*P.kaplan_meier(values, [True] * len(values))) == \
            pd.Series(values).median()
