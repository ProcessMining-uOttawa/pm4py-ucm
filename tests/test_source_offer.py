# SPDX-License-Identifier: GPL-3.0-or-later
"""The web app's offer of its corresponding source, in every state.

``web/ucm_app/source_offer.py`` decides where the footer's **Source code
and licences** link points (AGPL section 13, for the code adapted from
PM4Py) and whether it may look clean. These tests build real, throw-away git
repositories, one per state: a published clean commit, an untracked source
file, a tracked edit, an unpublished commit, no git at all, an app below the
checkout's root, and a deployment that supplies its own source URL. A link
that looks verified must never hide one of the others.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from ucm_app import source_offer as so  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("git") is None,
                                reason="git is not installed")

NO_ENV: dict = {}


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def published(tmp_path):
    """A checkout whose commit is on a remote branch, with nothing changed."""
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    repo = tmp_path / "app"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.org")
    git(repo, "config", "user.name", "test")
    (repo / "pm4py_ucm").mkdir()
    (repo / "pm4py_ucm" / "__init__.py").write_text("x = 1\n")
    (repo / "notes.txt").write_text("not source\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "first")
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
    git(repo, "fetch", "-q", "origin")
    return repo


def test_published_clean_commit(published):
    offer = so.find(published, NO_ENV, "9.9")
    assert offer.state == "published" and offer.note == ""
    assert offer.url == f"{so.REPO_URL}/tree/{offer.revision}"
    assert offer.licence_url == f"{so.REPO_URL}/blob/{offer.revision}/LICENSE"
    assert len(offer.revision) == 40


def test_untracked_source_file_is_a_local_change(published):
    (published / "pm4py_ucm" / "extra.py").write_text("y = 2\n")
    offer = so.find(published, NO_ENV, "9.9")
    assert offer.state == "local-changes" and offer.note


def test_untracked_file_outside_the_source_is_not(published):
    (published / "scratch.txt").write_text("a note\n")
    assert so.find(published, NO_ENV, "9.9").state == "published"


def test_tracked_edit_is_a_local_change(published):
    (published / "pm4py_ucm" / "__init__.py").write_text("x = 3\n")
    assert so.find(published, NO_ENV, "9.9").state == "local-changes"


def test_unpushed_commit_is_unpublished(published):
    (published / "pm4py_ucm" / "__init__.py").write_text("x = 4\n")
    git(published, "commit", "-q", "-am", "second")
    offer = so.find(published, NO_ENV, "9.9")
    assert offer.state == "unpublished" and offer.note


def test_no_git_is_unknown_with_the_release_tag(tmp_path):
    offer = so.find(tmp_path, NO_ENV, "9.9")
    assert offer.state == "unknown" and offer.note
    assert offer.url == f"{so.REPO_URL}/tree/v9.9"
    assert offer.revision == ""


def test_app_below_the_checkout_root_is_unknown(published):
    sub = published / "pm4py_ucm"
    assert so.find(sub, NO_ENV, "9.9").state == "unknown"


def test_deployment_url_wins_when_valid(published):
    env = {so.SOURCE_URL_ENV: "https://example.org/src/app-1.2.tar.gz"}
    offer = so.find(published, env, "9.9")
    assert offer.state == "deployment" and offer.note == ""
    assert offer.url == "https://example.org/src/app-1.2.tar.gz"


@pytest.mark.parametrize("bad", [
    "http://example.org/src",            # not https
    "javascript:alert(1)",
    'https://example.org/a"onclick="x',  # breaks out of the attribute
    "https://example.org/a b",
    "https://",
])
def test_invalid_deployment_url_is_ignored(published, bad):
    offer = so.find(published, {so.SOURCE_URL_ENV: bad}, "9.9")
    assert offer.state == "published" and offer.url != bad


def test_footer_escapes_and_states_the_caveat():
    pytest.importorskip("streamlit")
    from ucm_app import rail_ui
    offer = so.SourceOffer("https://example.org/a&b", "", "https://example.org/l",
                           "unknown")
    html = rail_ui._footer_html(offer)
    assert 'href="https://example.org/a&amp;b"' in html
    assert "Source code and licences</a> (the deployed revision" in html
    clean = so.SourceOffer("https://example.org/s", "", "https://example.org/l",
                           "published")
    assert rail_ui._footer_html(clean).endswith("Source code and licences</a></div>")
