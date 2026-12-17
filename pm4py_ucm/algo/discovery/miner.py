# SPDX-License-Identifier: GPL-3.0-or-later
"""Choice of the inductive miner that discovers pm4py-ucm's process trees.

Two miners coexist and return the same process trees:

``"stock"`` (the default)
    PM4Py's own :func:`pm4py.discover_process_tree_inductive`.
``"fast"``
    :mod:`pm4py_ucm.algo.discovery.inductive_fast`, which extends PM4Py's
    classes with faster cuts and fall-throughs. It is checked on the PM4Py
    releases in ``TESTED_PM4PY_VERSIONS`` and falls back to the stock miner,
    with a warning, on any other.

The choice, from the most to the least specific:

1. ``miner=`` given to :func:`discover_process_tree`, or ``"miner"`` in the
   ``discovery_parameters`` of :func:`pm4py_ucm.discover_ucm_inductive` and
   :func:`pm4py_ucm.discover_scenarios`;
2. :func:`set_tree_miner`, for the rest of the Python process;
3. the environment variable ``PM4PY_UCM_MINER`` (``stock`` or ``fast``), which
   is how a deployment such as the staging web app chooses it;
4. ``"stock"``.

Only the calls that pm4py-ucm makes are affected: PM4Py itself is not
modified, and a direct call to ``pm4py.discover_process_tree_inductive``
always runs PM4Py's miner.
"""
from __future__ import annotations

import os
import warnings
from typing import Any, Optional

#: The environment variable that chooses the miner of a deployment.
MINER_ENV_VAR = "PM4PY_UCM_MINER"
STOCK = "stock"
FAST = "fast"
MINERS = (STOCK, FAST)

_selected: Optional[str] = None


def _check(name: str, source: str) -> str:
    value = str(name).strip().lower()
    if value not in MINERS:
        raise ValueError(
            f"Unknown inductive miner {name!r} ({source}); "
            f"choose one of {', '.join(MINERS)}."
        )
    return value


def set_tree_miner(name: Optional[str]) -> None:
    """Choose the inductive miner for the rest of the process.

    ``None`` clears the choice (the environment variable, or ``"stock"``,
    applies again).
    """
    global _selected
    _selected = None if name is None else _check(name, "set_tree_miner")


def get_tree_miner() -> str:
    """The miner that :func:`discover_process_tree` uses when it is not
    given one: :func:`set_tree_miner`'s choice, else ``PM4PY_UCM_MINER``,
    else ``"stock"``. An unknown value of the environment variable is
    reported with a warning and ignored."""
    if _selected is not None:
        return _selected
    env = os.environ.get(MINER_ENV_VAR, "").strip()
    if not env:
        return STOCK
    try:
        return _check(env, MINER_ENV_VAR)
    except ValueError as exc:
        warnings.warn(f"{exc} Using {STOCK!r}.", stacklevel=2)
        return STOCK


def fast_miner_active(miner: Optional[str] = None) -> bool:
    """Whether :func:`discover_process_tree` would run the fast miner:
    it is chosen and the installed PM4Py is a checked release."""
    name = get_tree_miner() if miner is None else _check(miner, "miner")
    if name != FAST:
        return False
    import pm4py
    from .inductive_fast import TESTED_PM4PY_VERSIONS
    if getattr(pm4py, "__version__", None) not in TESTED_PM4PY_VERSIONS:
        return False
    from .inductive_fast import algorithm as fast
    return fast.is_supported()


def discover_process_tree(log: Any, miner: Optional[str] = None,
                          **kwargs: Any) -> Any:
    """Discover a process tree with the chosen inductive miner.

    ``kwargs`` are those of :func:`pm4py.discover_process_tree_inductive`
    (``noise_threshold``, the column keys, ``disable_fallthroughs``…);
    both miners take the same and return the same tree.
    """
    name = get_tree_miner() if miner is None else _check(miner, "miner")
    import pm4py
    if name == FAST:
        # On other releases even importing the implementation can fail.
        # Forward only the caller's kwargs to the installed PM4Py facade.
        if fast_miner_active(name):
            from .inductive_fast import algorithm as fast
            return fast.discover_process_tree_inductive(log, **kwargs)
        warnings.warn(
            f"The fast inductive miner was not checked on PM4Py "
            f"{getattr(pm4py, '__version__', 'unknown')}. Using stock PM4Py.",
            stacklevel=2,
        )
    return pm4py.discover_process_tree_inductive(log, **kwargs)
