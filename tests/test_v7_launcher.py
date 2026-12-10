"""The V7 launcher's module refresh (web/streamlit_app_v7.py): a source
change drops the cached helpers, but never while another session's run is
importing or using them (the ``KeyError: 'ucm_app'`` race)."""
import os
import sys
import threading
import time
import types
from pathlib import Path

import pytest

LAUNCHER = (Path(__file__).resolve().parent.parent / "web"
            / "streamlit_app_v7.py")
PKG = "fake_ucm_pkg_for_launcher_tests"
LIB = "fake_library_for_launcher_tests"
STATE = "_fake_launcher_state_for_tests"


@pytest.fixture
def launcher(tmp_path):
    """The launcher's functions, bound to a fake package and state name
    (the real ucm_app modules, which other tests hold, are left alone)."""
    src = LAUNCHER.read_text(encoding="utf-8")
    assert src.rstrip().endswith("main()")
    ns = {"__file__": str(LAUNCHER), "__name__": "launcher_under_test"}
    exec(compile(src.rstrip()[: -len("main()")], str(LAUNCHER), "exec"), ns)
    ns["_PKGS"], ns["_STATE_NAME"] = (PKG, LIB), STATE
    ns["_PURGE_WAIT_S"] = 2.0
    files = {}
    for name in (PKG, f"{PKG}.helpers", LIB, f"{LIB}.algo"):
        f = tmp_path / f"{name}.py"
        f.write_text("x = 1\n", encoding="utf-8")
        mod = types.ModuleType(name)
        mod.__file__ = str(f)
        sys.modules[name] = mod
        files[name] = f
    yield types.SimpleNamespace(ns=ns, files=files)
    for name in list(sys.modules):
        if name.split(".")[0] in (PKG, LIB) or name == STATE:
            sys.modules.pop(name, None)


def _touch(path: Path):
    t = os.stat(path).st_mtime + 5
    os.utime(path, (t, t))


def test_modules_being_imported_are_not_stale(launcher):
    """Two sessions starting together: the first has imported but not yet
    stamped — the second must not drop those modules."""
    ns = launcher.ns
    st = ns["_state"]()
    assert not ns["_stale"](st)
    st.active = 1                              # the first run, mid-import
    ns["_enter"](st)
    assert PKG in sys.modules and f"{PKG}.helpers" in sys.modules
    ns["_leave"](st)


def test_a_changed_source_is_purged_when_idle(launcher):
    ns = launcher.ns
    st = ns["_state"]()
    ns["_enter"](st)
    ns["_leave"](st)                           # stamped now
    assert not ns["_stale"](st)
    _touch(launcher.files[f"{PKG}.helpers"])
    assert ns["_stale"](st)
    ns["_enter"](st)                           # nobody else running
    assert f"{PKG}.helpers" not in sys.modules and PKG not in sys.modules
    assert st.stamps == {}
    ns["_leave"](st)


def test_a_purge_waits_for_the_other_runs(launcher):
    ns = launcher.ns
    st = ns["_state"]()
    ns["_enter"](st)
    ns["_leave"](st)
    ns["_enter"](st)                           # session A, still running
    _touch(launcher.files[PKG])
    seen = {}

    def session_b():
        ns["_enter"](st)
        seen["purged"] = PKG not in sys.modules
        ns["_leave"](st)

    t = threading.Thread(target=session_b)
    t.start()
    time.sleep(0.3)
    # B is waiting: A's modules are still there while A runs.
    assert t.is_alive() and PKG in sys.modules
    ns["_leave"](st)                           # A finishes
    t.join(timeout=5)
    assert seen == {"purged": True}


def test_a_busy_server_does_not_block_a_run_for_ever(launcher):
    ns = launcher.ns
    st = ns["_state"]()
    ns["_enter"](st)
    ns["_leave"](st)
    ns["_enter"](st)                           # a run that never ends
    _touch(launcher.files[PKG])
    t0 = time.monotonic()
    ns["_enter"](st)                           # gives up after the wait
    assert 1.5 < time.monotonic() - t0 < 5
    assert PKG in sys.modules                  # nothing dropped under A
    assert st.active == 2


def test_the_state_survives_reruns(launcher):
    ns = launcher.ns
    a = ns["_state"]()
    b = ns["_state"]()
    assert a is b and sys.modules[STATE] is a


def test_a_changed_library_source_is_purged_with_the_app(launcher):
    """The deployment imports the library from the checkout: after a pull
    it must not keep the previous one (the rail said 0.10.0a2 after 0.10.0a3
    was deployed). Everything goes together, since the app's modules hold
    the library's classes."""
    ns = launcher.ns
    st = ns["_state"]()
    ns["_enter"](st)
    ns["_leave"](st)
    assert set(st.stamps) == {PKG, f"{PKG}.helpers", LIB, f"{LIB}.algo"}
    _touch(launcher.files[f"{LIB}.algo"])
    assert ns["_stale"](st)
    ns["_enter"](st)
    assert not any(n.split(".")[0] in (PKG, LIB) for n in sys.modules)
    ns["_leave"](st)


def test_a_server_started_by_an_older_launcher_is_purged_once(launcher):
    """Its state has stamps for the app's modules only; the library was
    imported before the pull and nothing says how old it is."""
    ns = launcher.ns
    old = types.ModuleType(STATE)
    old.cond, old.active = threading.Condition(), 0
    old.stamps = {n: os.stat(launcher.files[n]).st_mtime
                  for n in (PKG, f"{PKG}.helpers")}
    sys.modules[STATE] = old                   # no ``roots``: the old shape
    st = ns["_state"]()
    assert st is old and ns["_stale"](st)
    ns["_enter"](st)
    assert LIB not in sys.modules and PKG not in sys.modules
    ns["_leave"](st)
    # Once: with the modules back and stamped, nothing is stale.
    for name, f in launcher.files.items():
        mod = types.ModuleType(name)
        mod.__file__ = str(f)
        sys.modules[name] = mod
    ns["_enter"](st)
    ns["_leave"](st)
    assert not ns["_stale"](st) and LIB in sys.modules


def test_every_package_of_the_app_is_watched():
    """A package under web/ that the launcher does not watch stays cached
    across a pull: the new app then calls the previous code (0.10.0rc6 on
    the deployment: ``TypeError`` from the recent-projects bridge, which
    had gained an argument)."""
    src = LAUNCHER.read_text(encoding="utf-8")
    ns = {"__file__": str(LAUNCHER), "__name__": "launcher_under_test"}
    exec(compile(src.rstrip()[: -len("main()")], str(LAUNCHER), "exec"), ns)
    own = sorted(p.parent.name for p in LAUNCHER.parent.glob("*/__init__.py"))
    assert own, "no package found under web/"
    missing = [name for name in own if name not in ns["_PKGS"]]
    assert not missing, missing
    assert "pm4py_ucm" in ns["_PKGS"]
