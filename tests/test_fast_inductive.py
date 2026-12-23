# SPDX-License-Identifier: GPL-3.0-or-later
"""The fast inductive miner returns PM4Py's process trees, and is optional.

``pm4py_ucm.algo.discovery.inductive_fast`` replaces PM4Py's cuts and
fall-throughs with faster ones that must give the *same* result. These tests
compare them with PM4Py's own classes at every level:

* the directly-follows graph (counts and insertion order);
* the groups of the sequence and concurrency cuts on random graphs (order
  included: it decides the order of the sub-logs; PM4Py's own XOR tie test
  is ported in ``test_fast_inductive_pm4py_ports.py``);
* the graph a candidate of the activity-concurrent fall-through is tested
  on, against the graph of the projected log;
* whole ordered process trees, on random weighted logs (with empty traces
  and repeated activities) for IM and IMf and PM4Py's two switches, and on
  the bundled sample logs;
* the ``.jucm`` written from a UCM mined with each miner, byte for byte.

They also pin the fallback to PM4Py's miner on an unchecked PM4Py release
and ``discovery_parameters={"miner": ...}``; the rest of the selection is in
``test_miner_selection.py``, which needs no private PM4Py class.

``tools/fast_miner_check.py`` runs the same comparison on larger logs (PM4Py's
own test logs, the BPI Challenges) outside the suite.
"""
import os
import random
import sys
import warnings
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

pm4py = pytest.importorskip("pm4py")

from pm4py_ucm.algo.discovery import miner  # noqa: E402
from pm4py_ucm.algo.discovery.inductive_fast import (  # noqa: E402
    TESTED_PM4PY_VERSIONS,
)

# The fast miner extends PM4Py's private classes, and these tests import
# them. On a PM4Py release the miner was not checked on, those imports may
# fail, so the module is skipped before it makes any (the selection tests in
# test_miner_selection.py still run there). The CI job pinned to a checked
# release sets PM4PY_UCM_REQUIRE_FAST_MINER=1, which turns the skip into a
# failure: a PM4Py update must not quietly turn the parity checks into skips.
if pm4py.__version__ not in TESTED_PM4PY_VERSIONS:
    if os.environ.get("PM4PY_UCM_REQUIRE_FAST_MINER"):
        raise RuntimeError(
            f"PM4Py {pm4py.__version__} is not a release the fast miner was "
            f"checked on ({', '.join(TESTED_PM4PY_VERSIONS)}), and "
            "PM4PY_UCM_REQUIRE_FAST_MINER asks for the parity tests to run.")
    pytest.skip(f"fast miner not checked on PM4Py {pm4py.__version__}",
                allow_module_level=True)

from pm4py.algo.discovery.inductive.cuts.concurrency import (  # noqa: E402
    ConcurrencyCutUVCL as StockConcurrency,
)
from pm4py.algo.discovery.inductive.cuts.sequence import (  # noqa: E402
    SequenceCutUVCL as StockSequence,
    StrictSequenceCutUVCL as StockStrictSequence,
)
from pm4py.algo.discovery.inductive.dtypes.im_ds import (  # noqa: E402
    IMDataStructureUVCL,
)
from pm4py.algo.discovery.inductive.variants.im import IMUVCL  # noqa: E402
from pm4py.algo.discovery.inductive.variants.imf import IMFUVCL  # noqa: E402
from pm4py.objects.dfg.obj import DFG  # noqa: E402
from pm4py.objects.process_tree.utils import generic as pt_util  # noqa: E402

from pm4py_ucm.algo.discovery.inductive_fast import (  # noqa: E402
    algorithm as fast,
    cuts as fast_cuts,
    dfg as fast_dfg,
    fall_through as fast_ft,
)

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "web" / "samples"

needs_checked_pm4py = pytest.mark.skipif(
    not fast.is_supported(),
    reason=f"fast miner not checked on PM4Py {fast.pm4py_version()}")


def signature(tree):
    """A process tree as nested tuples: operator, label, ordered children."""
    return (str(tree.operator), tree.label,
            tuple(signature(c) for c in tree.children))


def stock_tree(log, parameters, imf):
    """PM4Py's own IM / IMf on a variant-compressed log, folded and sorted
    as ``pm4py.discover_process_tree_inductive`` returns it."""
    miner_cls = IMFUVCL if imf else IMUVCL
    tree = miner_cls(parameters).apply(IMDataStructureUVCL(Counter(log)),
                                       parameters)
    tree = pt_util.fold(tree)
    pt_util.tree_sort(tree)
    return tree


def random_log(rng, alphabet_size=16, max_variants=30, max_length=15):
    alphabet = list("abcdefghijklmnopqrstuvwxyz")[:rng.randint(1, alphabet_size)]
    log = Counter()
    for _ in range(rng.randint(1, max_variants)):
        trace = tuple(rng.choices(alphabet, k=rng.randint(0, max_length)))
        log[trace] += rng.randint(1, 10)
    return log


def random_dfg(rng, size):
    nodes = [f"a{i}" for i in range(size)]
    density = rng.random() ** 2
    dfg = DFG()
    for a in nodes:
        for b in nodes:
            if rng.random() < density:
                dfg.graph[(a, b)] = rng.randint(1, 5)
    for a in nodes:
        if rng.random() < 0.4:
            dfg.start_activities[a] = 1
        if rng.random() < 0.4:
            dfg.end_activities[a] = 1
    return dfg


# --- the directly-follows graph ------------------------------------------

def test_dfg_equals_pm4py_with_insertion_order():
    from pm4py.util.compression import util as comut
    rng = random.Random(1)
    for _ in range(300):
        log = random_log(rng)
        ours, theirs = fast_dfg.discover_dfg_uvcl(log), comut.discover_dfg_uvcl(log)
        for field in ("graph", "start_activities", "end_activities"):
            assert list(getattr(ours, field).items()) == \
                list(getattr(theirs, field).items())


# --- cut predicates on random graphs -------------------------------------

@pytest.mark.parametrize("seed", range(4))
def test_sequence_groups_equal_pm4py(seed):
    rng = random.Random(100 + seed)
    for _ in range(250):
        dfg = random_dfg(rng, rng.randint(1, 30))
        obj = IMDataStructureUVCL(Counter(), dfg)
        assert fast_cuts.SequenceCutUVCL.holds(obj) == StockSequence.holds(obj)
        assert (fast_cuts.StrictSequenceCutUVCL.holds(obj)
                == StockStrictSequence.holds(obj))


@needs_checked_pm4py
@pytest.mark.parametrize("seed", range(2))
def test_exclusive_choice_groups_equal_pm4py(seed):
    from pm4py.algo.discovery.inductive.cuts.xor import (
        ExclusiveChoiceCutUVCL as StockXor,
    )
    rng = random.Random(300 + seed)
    for _ in range(300):
        dfg = random_dfg(rng, rng.randint(0, 30))
        # sparse graphs, so that several components exist
        for edge in list(dfg.graph):
            if rng.random() < 0.9:
                del dfg.graph[edge]
        obj = IMDataStructureUVCL(Counter(), dfg)
        assert fast_cuts.ExclusiveChoiceCutUVCL.holds(obj) == StockXor.holds(obj)


@pytest.mark.parametrize("seed", range(4))
def test_concurrency_groups_equal_pm4py(seed):
    rng = random.Random(200 + seed)
    for _ in range(250):
        dfg = random_dfg(rng, rng.randint(1, 25))
        # dense graphs, so that concurrency cuts exist
        for (a, b) in list(dfg.graph):
            if rng.random() < 0.8:
                dfg.graph[(b, a)] = 1
        obj = IMDataStructureUVCL(Counter(), dfg)
        assert (fast_cuts.ConcurrencyCutUVCL.holds(obj)
                == StockConcurrency.holds(obj))


def test_candidate_graph_equals_projected_graph():
    rng = random.Random(3)
    checked = 0
    for _ in range(300):
        log = random_log(rng, alphabet_size=8)
        dfg = fast_dfg.discover_dfg_uvcl(log)
        bridges = fast_ft.ActivityConcurrentUVCL._bridges(log)
        for a, pairs in bridges.items():
            projected = Counter()
            for t, n in log.items():
                projected[tuple(e for e in t if e != a)] += n
            want = fast_dfg.discover_dfg_uvcl(projected)
            got = fast_ft.ActivityConcurrentUVCL._graph_without(dfg, a, pairs)
            for field in ("graph", "start_activities", "end_activities"):
                assert set(getattr(got, field)) == set(getattr(want, field))
            checked += 1
    assert checked > 1000


# --- whole trees ----------------------------------------------------------

@needs_checked_pm4py
@pytest.mark.parametrize("imf", [False, True], ids=["IM", "IMf"])
@pytest.mark.parametrize("switch", [
    {}, {"disable_fallthroughs": True}, {"disable_strict_sequence_cut": True},
], ids=["default", "no-fallthroughs", "plain-sequence"])
def test_random_logs_give_pm4py_trees(imf, switch):
    rng = random.Random(4)
    for i in range(150):
        log = random_log(rng)
        params = {"noise_threshold": rng.choice([0.1, 0.2, 0.5]) if imf else 0.0,
                  "multiprocessing": False, **switch}
        variant = fast.Variants.IMf if imf else fast.Variants.IM
        want = stock_tree(log, params, imf)
        got = fast.apply(Counter(log), params, variant)
        assert signature(got) == signature(want), (i, log)


def _sample(name):
    path = SAMPLES / name
    if not path.is_file():
        pytest.skip(f"{name} is not bundled")
    df = pd.read_csv(path)
    columns = {"Case ID": "case:concept:name", "Activity": "concept:name",
               "Complete Timestamp": "time:timestamp",
               "Timestamp": "time:timestamp"}
    if "case:concept:name" not in df.columns:
        df = df.rename(columns=columns)
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True,
                                          format="mixed")
    for column in ("case:concept:name", "concept:name"):
        df[column] = df[column].astype(str)
    return df[["case:concept:name", "concept:name", "time:timestamp"]]


SAMPLE_LOGS = ["RefundProcess.csv", "Procure-to-Pay.csv", "devlog.csv"]


@needs_checked_pm4py
@pytest.mark.parametrize("name", SAMPLE_LOGS)
@pytest.mark.parametrize("noise", [0.0, 0.2])
def test_sample_logs_give_pm4py_trees(name, noise):
    df = _sample(name)
    want = pm4py.discover_process_tree_inductive(df, noise_threshold=noise)
    got = fast.discover_process_tree_inductive(df, noise_threshold=noise)
    assert signature(got) == signature(want)
    assert str(got) == str(want)


@needs_checked_pm4py
@pytest.mark.parametrize("name", ["RefundProcess.csv", "devlog.csv"])
def test_jucm_is_byte_identical(name, tmp_path):
    import pm4py_ucm
    df = _sample(name)
    paths = {}
    for which in miner.MINERS:
        ucm = pm4py_ucm.discover_ucm_inductive(
            df, {"discovery_parameters": {"noise_threshold": 0.2,
                                          "miner": which}})
        paths[which] = tmp_path / f"{which}.jucm"
        pm4py_ucm.write_ucm(ucm, str(paths[which]))
    import re

    def without_clock(path):
        # the exporter stamps ``created`` and ``modified`` with the time of
        # writing; everything else must match byte for byte
        return re.sub(rb'(created|modified)="[^"]*"', rb'\1=""',
                      path.read_bytes())

    assert without_clock(paths["fast"]) == without_clock(paths["stock"])


# --- the choice of miner --------------------------------------------------

@pytest.fixture
def clean_choice(monkeypatch):
    monkeypatch.delenv(miner.MINER_ENV_VAR, raising=False)
    miner.set_tree_miner(None)
    yield monkeypatch
    miner.set_tree_miner(None)


def test_unchecked_pm4py_falls_back_with_warning(clean_choice):
    clean_choice.setattr(fast, "TESTED_PM4PY_VERSIONS", ("0.0",))
    df = _sample("Procure-to-Pay.csv")
    with pytest.warns(UserWarning, match="not checked on PM4Py"):
        got = miner.discover_process_tree(df, miner="fast")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        want = pm4py.discover_process_tree_inductive(df)
    assert signature(got) == signature(want)
    assert not miner.fast_miner_active("fast")


def test_the_miner_modules_import_without_side_effects():
    # PM4Py's classes are extended, never patched
    import pm4py.algo.discovery.inductive.cuts.sequence as seq
    assert seq.SequenceCut.holds.__func__.__module__ == seq.__name__
    import pm4py.util.compression.util as comut
    assert comut.discover_dfg_uvcl.__module__ == comut.__name__
    assert "pm4py_ucm" not in sys.modules["pm4py"].__dict__.get("__file__", "")


@needs_checked_pm4py
@pytest.mark.parametrize("missing", [float("nan"), None, pd.NA, pd.NaT])
def test_missing_activity_fails_before_cut_search(missing):
    with pytest.raises(ValueError, match="Missing activity"):
        fast.apply(Counter({(missing, missing): 1}))


def test_unchecked_counter_preserves_counts_and_stock_variant(monkeypatch):
    from pm4py.algo.discovery.inductive import algorithm as stock
    log = Counter({("A", "B"): 9, (): 1})
    params = {"noise_threshold": 0.2, "multiprocessing": False}
    want = stock_tree(log, params, True)
    assert signature(want) != signature(stock_tree(log, params, False))
    monkeypatch.setattr(fast, "TESTED_PM4PY_VERSIONS", ())
    with pytest.warns(UserWarning, match="not checked"):
        got = fast.apply(log, params, stock.Variants.IMf)
    assert signature(got) == signature(want)


@needs_checked_pm4py
def test_native_imf_enum_and_unknown_variant():
    from pm4py.algo.discovery.inductive import algorithm as stock
    log = Counter({("A", "B"): 9, (): 1})
    params = {"noise_threshold": 0.2}
    got = fast.apply(log, params, stock.Variants.IMf)
    assert signature(got) == signature(stock_tree(log, params, True))
    with pytest.raises(ValueError):
        fast.apply(log, params, "typo")


@needs_checked_pm4py
def test_legacy_log_warning_and_custom_activity(monkeypatch):
    from pm4py.objects.log.obj import Event, EventLog, Trace
    from pm4py.util import constants
    monkeypatch.setattr(constants, "SHOW_EVENT_LOG_DEPRECATION", True)
    monkeypatch.setattr(constants, "SHOW_INTERNAL_WARNINGS", True)
    log = EventLog([Trace([Event({"step": x}) for x in "ABC"])])
    with pytest.warns(UserWarning, match="deprecated"):
        got = miner.discover_process_tree(log, miner="fast", activity_key="step")
    assert log.deprecation_warning_shown
    assert signature(got) == signature(pm4py.discover_process_tree_inductive(
        log, activity_key="step"))


@needs_checked_pm4py
def test_polars_lazyframe_tied_timestamps():
    from datetime import datetime
    pl = pytest.importorskip("polars")
    df = pl.DataFrame({"id": ["a", "a", "b", "b"], "step": list("ABAC"),
                       "at": [datetime(2026, 1, 1)] * 4}).lazy()
    args = dict(activity_key="step", case_id_key="id", timestamp_key="at")
    assert signature(miner.discover_process_tree(df, miner="fast", **args)) == \
        signature(pm4py.discover_process_tree_inductive(df, **args))


@needs_checked_pm4py
def test_filtered_out_xor_trace_goes_to_last_group():
    from pm4py.algo.discovery.inductive.cuts.xor import ExclusiveChoiceCutUVCL
    obj = IMDataStructureUVCL(Counter({("missing",): 5, ("A", "B"): 1}))
    groups = [{"A"}, {"B"}, {"C"}]
    got = fast_cuts.ExclusiveChoiceCutUVCL.project(obj, groups)
    want = ExclusiveChoiceCutUVCL.project(obj, groups)
    assert [x.data_structure for x in got] == [x.data_structure for x in want]


@needs_checked_pm4py
def test_dfg_and_pool_forward_to_stock(monkeypatch):
    calls = []

    def record(log, **kwargs):
        calls.append((log, kwargs))
        return "stock"

    monkeypatch.setattr(pm4py, "discover_process_tree_inductive", record)
    graph = DFG()
    assert miner.discover_process_tree(graph, miner="fast") == "stock"
    assert miner.discover_process_tree("x", miner="fast", multi_processing=True) == "stock"
    assert calls[0][0] is graph and calls[1][1]["multi_processing"]


def test_checker_rejects_empty_and_fallback_runs(monkeypatch, tmp_path):
    from tools import fast_miner_check as check
    with pytest.raises(SystemExit) as result:
        check.main([str(tmp_path / "missing.xes")])
    assert result.value.code != 0
    with monkeypatch.context() as m:
        m.setattr(fast, "TESTED_PM4PY_VERSIONS", ())
        assert not check.compare([SAMPLES / "devlog.csv"], [])
    assert not check.compare([], [])


def test_loop_boundaries_match_stock():
    from pm4py.algo.discovery.inductive.cuts.loop import LoopCutUVCL

    rng = random.Random(190)
    for _ in range(300):
        obj = IMDataStructureUVCL(Counter(), random_dfg(rng, rng.randint(1, 15)))
        assert fast_cuts.LoopCutUVCL.holds(obj) == LoopCutUVCL.holds(obj)


def test_full_graph_reused_without_empty_trace():
    obj = fast_dfg.im_data_structure(Counter({(): 4, ("A", "B"): 3}))
    assert type(obj) is IMDataStructureUVCL and type(obj.dfg) is DFG
    _, children = fast_ft.EmptyTracesUVCL.apply(obj)
    assert children[1].dfg is obj.dfg
    assert fast_dfg.has_full_graph(children[1])
    assert children[1].data_structure == Counter({("A", "B"): 3})
    assert obj.data_structure[()] == 4


def test_ordered_and_filtered_sequence_projections():
    groups = [{"A"}, {"B"}, {"C"}]
    log = Counter({("A", "C"): 2, ("A", "A", "B", "C"): 7, ("B",): 1})
    full = fast_dfg.im_data_structure(log)
    noisy = log.copy()
    noisy[("B", "A", "C")] = 8
    backwards = fast_dfg.im_data_structure(noisy.copy())
    noisy[("Z", "A", "C")] = 5
    filtered = IMDataStructureUVCL(noisy, full.dfg)
    assert not fast_dfg.has_full_graph(filtered)
    for obj in (full, filtered, backwards):
        actual = fast_cuts.SequenceCutUVCL.project(obj, groups)
        expected = StockSequence.project(obj, groups)
        assert [list(c.data_structure.items()) for c in actual] == [
            list(c.data_structure.items()) for c in expected
        ]
