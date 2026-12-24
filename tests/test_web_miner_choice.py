# SPDX-License-Identifier: GPL-3.0-or-later
"""How the web app chooses its inductive miner (``ucm_app/miner_choice.py``).

The environment variable wins; then the app's Streamlit secrets; then the
staging default (Streamlit Community Cloud, a branch other than ``main``:
the fast miner); then PM4Py's miner. The main app, which follows ``main``,
must keep PM4Py's miner whatever happens to the staging app.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from pm4py_ucm.algo.discovery import miner  # noqa: E402
from ucm_app import miner_choice as mc  # noqa: E402

ENV = miner.MINER_ENV_VAR


class RaisingSecrets:
    """Streamlit's ``st.secrets`` without a secrets file: any access raises."""
    def get(self, key, default=None):
        raise FileNotFoundError("No secrets found")


@pytest.mark.parametrize("environ, secrets, hosted, branch, want", [
    # the environment variable wins, even "stock" on the staging app
    ({ENV: "stock"}, {ENV: "fast"}, True, "feat/x", (None, "environment")),
    ({ENV: "fast"}, {}, False, None, (None, "environment")),
    # then the app's secrets
    ({}, {ENV: "fast"}, False, None, ("fast", "secret")),
    ({}, {ENV: " Stock "}, True, "feat/x", ("stock", "secret")),
    # then the staging default: hosted, not main
    ({}, {}, True, "feat/fast-miner", ("fast", "staging default")),
    ({}, RaisingSecrets(), True, "feat/fast-miner", ("fast", "staging default")),
    # the main app keeps PM4Py's miner
    ({}, {}, True, "main", (None, "default")),
    ({}, {}, True, None, (None, "default")),
    # a laptop on a feature branch too
    ({}, {}, False, "feat/fast-miner", (None, "default")),
    ({}, None, False, None, (None, "default")),
])
def test_precedence(environ, secrets, hosted, branch, want):
    assert mc.web_miner_choice(environ, secrets, hosted, branch) == want


@pytest.fixture
def clean_choice(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    miner.set_tree_miner(None)
    yield monkeypatch
    miner.set_tree_miner(None)


def test_apply_sets_the_process_choice(clean_choice):
    assert mc.apply({}, {}, True, "feat/x") == "staging default"
    assert miner.get_tree_miner() == "fast"


def test_apply_leaves_the_main_app_on_stock(clean_choice):
    assert mc.apply({}, {}, True, "main") == "default"
    assert miner.get_tree_miner() == "stock"


def test_unknown_secret_is_reported_and_ignored(clean_choice):
    with pytest.warns(UserWarning, match="Unknown inductive miner"):
        assert mc.apply({}, {ENV: "quick"}, True, "feat/x") == "default"
    assert miner.get_tree_miner() == "stock"


def test_a_later_choice_replaces_an_earlier_one(clean_choice):
    """The process kept what an earlier run had set, so the environment's
    "stock" still mined with the fast miner."""
    mc.apply({}, {}, True, "feat/x")
    clean_choice.setenv(ENV, "stock")
    assert mc.apply({ENV: "stock"}, {}, True, "feat/x") == "environment"
    assert miner.get_tree_miner() == "stock"
    clean_choice.delenv(ENV)
    mc.apply({}, {}, True, "feat/x")
    assert mc.apply({}, {}, True, "main") == "default"
    assert miner.get_tree_miner() == "stock"
    mc.apply({}, {ENV: "fast"}, True, "main")
    with pytest.warns(UserWarning, match="Unknown inductive miner"):
        mc.apply({}, {ENV: "quick"}, True, "main")
    assert miner.get_tree_miner() == "stock"


needs_git = pytest.mark.skipif(shutil.which("git") is None,
                               reason="git is not installed")


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def clone(tmp_path):
    """A deployment's clone: an ``origin`` with ``main`` and a feature branch."""
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    git(origin, "config", "user.email", "test@example.org")
    git(origin, "config", "user.name", "test")
    (origin / "a.txt").write_text("1\n")
    git(origin, "add", "-A")
    git(origin, "commit", "-q", "-m", "main")
    git(origin, "checkout", "-q", "-b", "feat/fast-miner")
    (origin / "a.txt").write_text("2\n")
    git(origin, "commit", "-q", "-am", "feature")
    git(origin, "checkout", "-q", "main")
    deployed = tmp_path / "deployed"
    git(tmp_path, "clone", "-q", str(origin), str(deployed))
    return deployed


@needs_git
def test_branch_of_a_checked_out_branch(clone):
    assert mc.deployed_branch(clone) == "main"
    git(clone, "checkout", "-q", "feat/fast-miner")
    assert mc.deployed_branch(clone) == "feat/fast-miner"


@needs_git
def test_branch_of_a_detached_checkout(clone):
    git(clone, "checkout", "-q", "--detach", "origin/feat/fast-miner")
    assert mc.deployed_branch(clone) == "feat/fast-miner"
    git(clone, "checkout", "-q", "--detach", "origin/main")
    assert mc.deployed_branch(clone) == "main"


@needs_git
def test_no_git_gives_no_branch(tmp_path):
    assert mc.deployed_branch(tmp_path) is None
