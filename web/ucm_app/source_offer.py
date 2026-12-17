"""Where the web app offers its corresponding source.

The app includes code adapted from PM4Py, which stays under the AGPL
(THIRD_PARTY_NOTICES.md). AGPL section 13 asks a network service built on
modified AGPL code to offer its users the corresponding source of the
version they use. The footer's **Source code and licences** link is that
offer; this module decides where it points and how sure it is.

From the most to the least trusted:

1. ``PM4PY_UCM_SOURCE_URL``, set by the deployment (a fork or an export
   that publishes its source elsewhere): used as given once it is a plain
   ``https`` URL. The deployment vouches for it.
2. The git checkout the app runs from, when it is the repository's root:
   the commit's tree on GitHub. The state says whether that tree is the
   whole story: ``published`` (a remote branch contains the commit and no
   source file differs), ``local-changes`` (a tracked or untracked source
   file differs from the commit) or ``unpublished`` (no remote branch
   contains it, so the link may not resolve).
3. Nothing to go on (no git, or the app is not at the checkout's root): the
   release tag of the running version, as ``unknown``. A tag is the nearest
   published source, not proof that it is the deployed code.

``tools/check_source_offer.py`` checks the offer of a deployment before it
is published: the state, that the link opens without signing in, and
optionally that the files behind it are the files deployed.
"""
from __future__ import annotations

import os
import re
import subprocess  # nosec B404 - fixed git arguments, no shell
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Sequence
from urllib.parse import urlparse

REPO_URL = "https://github.com/ProcessMining-uOttawa/pm4py-ucm"

#: The deployment's own source URL, if it publishes its source elsewhere.
SOURCE_URL_ENV = "PM4PY_UCM_SOURCE_URL"

#: What the corresponding source covers: a difference in any of these, tracked
#: or untracked, means the commit alone is not the deployed code.
SOURCE_PATHS = ("pm4py_ucm", "web", "tools", "pyproject.toml", "setup.py",
                "MANIFEST.in", "LICENSE", "LICENSES", "THIRD_PARTY_NOTICES.md")

#: What the footer adds after the link, by state.
NOTES = {
    "deployment": "",
    "published": "",
    "local-changes": "this deployment has changes that are not in that source",
    "unpublished": "this deployment's commit is not published",
    "unknown": "the deployed revision could not be verified",
}

_SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class SourceOffer:
    """Where the source is (``url``), the commit if known (``revision``),
    the licence text of that revision (``licence_url``) and how sure the
    offer is (``state``, a key of :data:`NOTES`)."""
    url: str
    revision: str
    licence_url: str
    state: str

    @property
    def note(self) -> str:
        return NOTES[self.state]


def _git(root: Path, *args: str) -> Optional[str]:
    """Output of a git command in ``root``, or ``None`` when git is missing,
    fails, or takes more than five seconds."""
    try:
        proc = subprocess.run(  # nosec B603 B607 - fixed arguments, no shell
            ["git", *args], cwd=root, capture_output=True, text=True,
            timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def valid_source_url(url: str) -> bool:
    """A plain absolute ``https`` URL: no spaces, quotes or angle brackets
    (it ends up in an HTML attribute, escaped as well)."""
    if not url or any(c in url for c in ' "\'<>\\\t\r\n'):
        return False
    parts = urlparse(url)
    return parts.scheme == "https" and bool(parts.netloc)


def find(root: Optional[Path] = None,
         env: Optional[Mapping[str, str]] = None,
         version: Optional[str] = None,
         paths: Sequence[str] = SOURCE_PATHS) -> SourceOffer:
    """The source offer of the app installed at ``root`` (default: this
    checkout). ``env`` and ``version`` default to the process's
    environment and to ``pm4py_ucm.__version__``."""
    if root is None:
        root = Path(__file__).resolve().parents[2]
    if env is None:
        env = os.environ
    if version is None:
        import pm4py_ucm
        version = str(pm4py_ucm.__version__)

    given = env.get(SOURCE_URL_ENV, "").strip()
    if given and valid_source_url(given):
        return SourceOffer(given, "", given, "deployment")

    top = _git(root, "rev-parse", "--show-toplevel")
    sha = (_git(root, "rev-parse", "HEAD") or "").strip()
    at_root = (top is not None
               and Path(top.strip()).resolve() == Path(root).resolve())
    if at_root and _SHA.fullmatch(sha):
        url = f"{REPO_URL}/tree/{sha}"
        licence = f"{REPO_URL}/blob/{sha}/LICENSE"
        changed = _git(root, "status", "--porcelain", "--untracked-files=all",
                       "--", *paths)
        if changed is None or changed.strip():
            return SourceOffer(url, sha, licence, "local-changes")
        remotes = _git(root, "for-each-ref", "--contains", sha,
                       "--format=%(refname)", "refs/remotes")
        if not (remotes or "").strip():
            return SourceOffer(url, sha, licence, "unpublished")
        return SourceOffer(url, sha, licence, "published")

    tag = f"v{version}"
    return SourceOffer(f"{REPO_URL}/tree/{tag}", "",
                       f"{REPO_URL}/blob/{tag}/LICENSE", "unknown")
