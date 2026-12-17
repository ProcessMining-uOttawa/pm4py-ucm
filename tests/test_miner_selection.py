# SPDX-License-Identifier: GPL-3.0-or-later
"""The choice of inductive miner: stock by default, and how to choose.

These tests need PM4Py but none of its private classes, so they run on any
PM4Py release, including those the fast miner falls back on.
"""
import pytest

pm4py = pytest.importorskip("pm4py")

from pm4py_ucm.algo.discovery import miner  # noqa: E402
from pm4py_ucm.algo.discovery.inductive_fast import (  # noqa: E402
    TESTED_PM4PY_VERSIONS,
)


@pytest.fixture
def clean_choice(monkeypatch):
    monkeypatch.delenv(miner.MINER_ENV_VAR, raising=False)
    miner.set_tree_miner(None)
    yield monkeypatch
    miner.set_tree_miner(None)


def test_stock_is_the_default(clean_choice):
    assert miner.get_tree_miner() == "stock"
    assert not miner.fast_miner_active()


def test_environment_variable_chooses(clean_choice):
    clean_choice.setenv(miner.MINER_ENV_VAR, " Fast ")
    assert miner.get_tree_miner() == "fast"
    assert miner.fast_miner_active() == (
        pm4py.__version__ in TESTED_PM4PY_VERSIONS)


def test_unknown_environment_value_warns_and_uses_stock(clean_choice):
    clean_choice.setenv(miner.MINER_ENV_VAR, "quick")
    with pytest.warns(UserWarning, match="Unknown inductive miner"):
        assert miner.get_tree_miner() == "stock"


def test_set_tree_miner_wins_over_environment(clean_choice):
    clean_choice.setenv(miner.MINER_ENV_VAR, "fast")
    miner.set_tree_miner("stock")
    assert miner.get_tree_miner() == "stock"
    with pytest.raises(ValueError):
        miner.set_tree_miner("quick")


def test_stock_choice_calls_pm4py(clean_choice):
    calls = []

    def fake(log, **kwargs):
        calls.append(kwargs)
        return "tree"

    clean_choice.setattr(pm4py, "discover_process_tree_inductive", fake)
    assert miner.discover_process_tree("log", noise_threshold=0.3) == "tree"
    assert calls == [{"noise_threshold": 0.3}]
