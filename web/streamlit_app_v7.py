"""PM4Py-UCM web app **V7** — entry point (in development, issue #195).

    streamlit run web/streamlit_app_v7.py

A thin launcher: Streamlit re-executes the main script on every rerun, so
this file runs ``ucm_app/app.py`` as a script each time (``runpy``), while the
helper modules of the ``ucm_app`` package are imported once and cached like
any module. The second deployment, which follows the ``next`` branch, uses
this file as its main file.

Because those helpers stay cached, a ``git pull`` on Streamlit Cloud would
otherwise pair a fresh ``app.py`` with stale helpers (``ImportError: cannot
import name ...``) until the app is rebooted. So before each run the launcher
drops every cached ``ucm_app`` module when any of their source files changed
since it was imported (or was never stamped), and they import afresh.
"""
from pathlib import Path
import os
import runpy
import sys

_WEB = Path(__file__).resolve().parent
if str(_WEB) not in sys.path:
    sys.path.insert(0, str(_WEB))

_PKG = "ucm_app"
_STAMP = "_ucm_launcher_mtime"


def _pkg_modules():
    return [(name, mod) for name, mod in list(sys.modules.items())
            if mod is not None
            and (name == _PKG or name.startswith(_PKG + "."))]


def _mtime(mod):
    path = getattr(mod, "__file__", None)
    try:
        return os.stat(path).st_mtime if path else None
    except OSError:
        return None


def _purge_if_stale():
    mods = _pkg_modules()
    if any(getattr(mod, _STAMP, None) != _mtime(mod) for _, mod in mods):
        for name, _ in mods:
            sys.modules.pop(name, None)


def _stamp():
    for _, mod in _pkg_modules():
        if not hasattr(mod, _STAMP):
            try:
                setattr(mod, _STAMP, _mtime(mod))
            except (AttributeError, TypeError):
                pass


_purge_if_stale()
try:
    runpy.run_path(str(_WEB / "ucm_app" / "app.py"), run_name="__main__")
finally:
    _stamp()
