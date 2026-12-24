# SPDX-License-Identifier: GPL-3.0-or-later
"""Which inductive miner the web app uses (stock PM4Py or the fast one).

The library decides with ``PM4PY_UCM_MINER`` (``pm4py_ucm.algo.discovery.miner``).
The web app adds two ways, for deployments where an environment variable is
awkward. From the most to the least specific:

1. ``PM4PY_UCM_MINER`` in the environment: the library reads it itself, and
   nothing here overrides it (``stock`` turns the fast miner off anywhere).
2. ``PM4PY_UCM_MINER`` in the app's Streamlit secrets (Streamlit Community
   Cloud's "Secrets" box), for when its secrets do not reach the environment.
3. **The staging default:** on Streamlit Community Cloud, a deployment of a
   branch other than ``main`` uses the fast miner. The staging app follows a
   feature branch; the main app follows ``main`` and keeps PM4Py's miner.
4. Otherwise PM4Py's miner, the library's default.

The app applies the choice at every run of its script, for the whole process,
so a change of the environment or of the secrets counts from the next run. It
owns that setting: a host that embeds the app chooses with the environment
variable. The app's caches are not keyed on it, since both miners return the
same tree. No Streamlit import:
``tests/test_web_miner_choice.py`` checks it headless.
"""
from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any, Mapping, Optional, Tuple

from pm4py_ucm.algo.discovery import miner as _miner


def deployed_branch(root: Optional[Path] = None) -> Optional[str]:
    """The branch the checkout at ``root`` was deployed from, or ``None``.

    A checked-out branch gives its name. A detached checkout (a deployment
    may clone a commit) is named after the remote branch at that commit,
    ``main`` first if several are. ``None`` when there is no git or nothing
    names the commit."""
    from ucm_app.source_offer import _git
    if root is None:
        root = Path(__file__).resolve().parents[2]
    name = (_git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    if name and name != "HEAD":
        return name
    refs = (_git(root, "for-each-ref", "--points-at", "HEAD",
                 "--format=%(refname:lstrip=3)", "refs/remotes") or "").split()
    refs = [r for r in refs if r != "HEAD"]
    if not refs:
        return None
    return "main" if "main" in refs else sorted(refs)[0]


def web_miner_choice(environ: Mapping[str, str], secrets: Any,
                     hosted: bool, branch: Optional[str]
                     ) -> Tuple[Optional[str], str]:
    """``(choice, why)``: the miner to set for the process, or ``None`` to
    leave the library's choice (the environment variable, else stock), and
    a word on where it came from."""
    if str(environ.get(_miner.MINER_ENV_VAR, "")).strip():
        return None, "environment"
    try:
        secret = secrets.get(_miner.MINER_ENV_VAR) if secrets is not None else None
    except Exception:  # no secrets file: Streamlit raises on any access
        secret = None
    if secret is not None and str(secret).strip():
        return str(secret).strip().lower(), "secret"
    if hosted and branch and branch != "main":
        return _miner.FAST, "staging default"
    return None, "default"


def apply(environ: Mapping[str, str], secrets: Any, hosted: bool,
          branch: Optional[str]) -> str:
    """Set the process's miner as :func:`web_miner_choice` says; returns
    where the choice came from. An unknown secret value is reported and
    ignored (PM4Py's miner then)."""
    choice, why = web_miner_choice(environ, secrets, hosted, branch)
    try:
        # None too: it clears what an earlier call set, or that would go on
        # overriding the environment.
        _miner.set_tree_miner(choice)
    except ValueError as exc:
        _miner.set_tree_miner(None)
        warnings.warn(f"{exc} Ignored; PM4Py's miner is used.",
                      stacklevel=2)
        return "default"
    return why
