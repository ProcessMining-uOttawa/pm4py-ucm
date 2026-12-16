"""PM4Py-UCM web app **V7** — entry point (the current app: the one
``streamlit_app.py`` serves since 0.10.0; issue #195).

    streamlit run web/streamlit_app_v7.py

A thin launcher: Streamlit re-executes the main script on every rerun, so
this file runs ``ucm_app/app.py`` as a script each time (``runpy``), while the
helper modules of the ``ucm_app`` package are imported once and cached like
any module. The second deployment, which follows the ``next`` branch, uses
this file as its main file; the primary one reaches it through the shim.

Because those helpers stay cached, a ``git pull`` on Streamlit Cloud would
otherwise pair a fresh ``app.py`` with stale helpers (``ImportError: cannot
import name ...``) until the app is rebooted. So before a run the launcher
drops every cached ``ucm_app`` module when one of their source files changed
since it was imported, and they import afresh.

The same holds for the library itself (``pm4py_ucm``, which the deployment
installs from the checkout with ``-e .``) and for ``sessions``: left cached,
a pull gave a new app over the *previous* library, with the previous version
number in the rail ("Running pm4py-ucm 0.10.0a2" after 0.10.0a3 was
deployed) and none of the library's fixes. And for the bridges
(``recent_bridge``, ``dashboards_bridge``, ``tutorial_bridge``): left cached, the pull that
gave them a ``have`` argument (0.10.0rc6) made the new app call the
previous functions, ``TypeError`` on every page. Every package under
``web/`` is watched, with the library, and all are dropped together, since
they hold each other's classes. A test holds the list to the folder.

A server that was started by a launcher watching fewer packages has those
packages cached from before the pull, with nothing recorded about them: the
first run of this launcher drops everything once (``state.roots``).

Every browser session runs this script in its own thread, sharing
``sys.modules``. Dropping modules while another session is importing or
using them broke that session (``KeyError: 'ucm_app'`` when two sessions
started together: the first had not stamped its fresh imports yet, so the
second took them for stale and dropped them mid-import). Hence:

* only a module with a recorded stamp can be stale — a module some run is
  importing right now has none yet, and is fresh by definition;
* a purge waits until no other run is in progress (new runs wait for it,
  briefly, so the quiet moment comes); if the others take too long, this
  run goes ahead on the cached modules and a later run purges.

The shared state lives in a module of its own in ``sys.modules``, since this
script's globals are rebuilt on every run.
"""
from pathlib import Path
import os
import runpy
import sys
import threading
import types

_WEB = Path(__file__).resolve().parent
if str(_WEB) not in sys.path:
    sys.path.insert(0, str(_WEB))

#: The packages whose cached modules follow their source files.
_PKGS = ("ucm_app", "pm4py_ucm", "sessions", "recent_bridge",
         "dashboards_bridge", "tutorial_bridge")
_STATE_NAME = "_ucm_launcher_state"
#: How long a run waits for the other runs to finish before a purge.
_PURGE_WAIT_S = 20.0


def _state():
    """The launcher's state, shared by every session and every rerun."""
    st = sys.modules.get(_STATE_NAME)
    if st is None:
        fresh = types.ModuleType(_STATE_NAME)
        fresh.cond = threading.Condition()
        fresh.active = 0            # runs in progress
        fresh.stamps = {}           # module name -> mtime when stamped
        fresh.roots = _PKGS         # the packages this state has watched
        # setdefault: two sessions racing here get the same object.
        st = sys.modules.setdefault(_STATE_NAME, fresh)
    return st


def _pkg_modules():
    return [(name, mod) for name, mod in list(sys.modules.items())
            if mod is not None
            and any(name == pkg or name.startswith(pkg + ".")
                    for pkg in _PKGS)]


def _mtime(mod):
    path = getattr(mod, "__file__", None)
    try:
        return os.stat(path).st_mtime if path else None
    except OSError:
        return None


def _stale(st) -> bool:
    """A stamped module whose source changed since it was stamped. A module
    without a stamp is being imported by a run right now: not stale.

    Also stale: a state left by a launcher that watched other packages
    (the server has been running since before a pull changed this file).
    What it cached of the packages it did not watch may be any age."""
    if getattr(st, "roots", None) != _PKGS:
        return True
    for name, mod in _pkg_modules():
        if name in st.stamps and st.stamps[name] != _mtime(mod):
            return True
    return False


def _purge(st) -> None:
    for name, _ in _pkg_modules():
        sys.modules.pop(name, None)
    st.stamps.clear()
    st.roots = _PKGS


def _stamp(st) -> None:
    for name, mod in _pkg_modules():
        st.stamps.setdefault(name, _mtime(mod))


def _enter(st) -> None:
    """Start a run: purge stale helpers first, but only when no other run
    is using them."""
    with st.cond:
        if _stale(st):
            if not st.cond.wait_for(lambda: st.active == 0,
                                    timeout=_PURGE_WAIT_S):
                st.active += 1      # others still busy: a later run purges
                return
            if _stale(st):          # still (another run may have purged)
                _purge(st)
        st.active += 1


def _leave(st) -> None:
    with st.cond:
        st.active -= 1
        _stamp(st)
        st.cond.notify_all()


def main() -> None:
    st = _state()
    _enter(st)
    try:
        runpy.run_path(str(_WEB / "ucm_app" / "app.py"), run_name="__main__")
    finally:
        _leave(st)


main()
