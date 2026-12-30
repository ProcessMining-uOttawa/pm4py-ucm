"""The two ways of having work done (``jobs.py``): a process that can be ended,
which the command uses, and a thread, for a server inside a program or a test.
"""
from __future__ import annotations

import os
import pickle
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from mcp.server.mcpserver.exceptions import ToolError

from .limits import Limits
from .policy import _identity


class Stopped(ToolError):
    """Work that this server ended."""


#: Tells the process that computes which folder is its own for temporary files:
#: its device, its number and its path.
OWN = "PM4PY_UCM_MCP_OWN"


def remove_own(folder: str, which: Tuple[int, int]) -> bool:
    """Remove a folder of temporary files if it is still the very one that was
    made here; False when something of it is left."""
    try:
        if _identity(folder) != which:
            return True                 # another's
    except OSError:
        return not os.path.lexists(folder)
    shutil.rmtree(folder, ignore_errors=True)
    return not os.path.lexists(folder)


class Files:
    """What an engine says it does to files in one job, as it does it."""

    def __init__(self) -> None:
        self.forget()

    def forget(self) -> None:
        self.folder = ""                        # still private
        self.which: Optional[Tuple[int, int]] = None
        self.names: Dict[str, Optional[Tuple[int, int]]] = {}
        self.published = ""             # the name it got

    def note(self, what: str, name: str, which: Any = None) -> None:
        if what == "folder":
            if name != self.folder:
                self.names, self.published = {}, ""
            self.folder, self.which = name, which
        elif what == "file":
            self.names[name] = which
        elif what == "published":
            self.folder, self.which, self.names = "", None, {}
            self.published = name
        elif what == "gone":
            self.folder, self.which, self.names = "", None, {}


class ThreadEngine:
    """Work done in a thread of this process. It cannot be ended: a job that
    is asked to stop does so where it next reports progress."""

    can_end = False
    ready = False
    peak = 0

    def __init__(self, serve: Callable[[Callable[[], Any],
                                        Callable[[Any], None]], None]) -> None:
        self.files = Files()
        self._in: "queue.Queue[Any]" = queue.Queue()
        self._out: "queue.Queue[Any]" = queue.Queue()
        threading.Thread(target=serve, args=(self._in.get, self._out.put),
                         name="pm4py-ucm work", daemon=True).start()

    def receive(self, seconds: float) -> Any:
        try:
            return self._out.get(timeout=seconds) if seconds \
                else self._out.get_nowait()
        except queue.Empty:
            return None

    def send(self, message: Any) -> None:
        self._in.put(message)

    def loaded(self, _pid: int) -> None:
        self.ready = True

    def memory(self) -> int:
        return 0

    def hit_the_limit(self, _limit: int) -> bool:
        return False

    def kill(self) -> bool:
        self._in.put(None)
        return False

    def close(self) -> None:
        pass


class ProcessEngine:
    """Work done in a process of its own, kept from one job to the next. What
    it starts, such as Graphviz, ends with it."""

    can_end = True

    def __init__(self, policy: Any, limits: Limits) -> None:
        self.files, self.ready, self.peak = Files(), False, 0
        self._tree: Any = None
        self._ended = False
        self._lock = threading.Lock()
        self._in: "queue.Queue[Any]" = queue.Queue()
        #: Its temporary files, which it cannot remove once it is ended.
        self._tmp = tempfile.mkdtemp(prefix="pm4py-ucm-mcp-")
        self._which = _identity(self._tmp)
        here = str(Path(__file__).resolve().parents[2])
        # OpenBLAS (numpy) reserves memory for each processor as it loads:
        # 3 GB for 16 of them on Windows, which counts what is reserved. The
        # work here hardly uses it. Who sets the variable keeps their value.
        env = {"OPENBLAS_NUM_THREADS": "1",
               **os.environ, "TMP": self._tmp, "TEMP": self._tmp,
               "TMPDIR": self._tmp,
               OWN: "{}:{}:{}".format(*self._which, self._tmp),
               "PYTHONPATH": os.pathsep.join(
                   p for p in (here, os.environ.get("PYTHONPATH")) if p)}
        more: Dict[str, Any] = (
            {"creationflags": subprocess.CREATE_NO_WINDOW
             | subprocess.CREATE_NEW_PROCESS_GROUP}
            if sys.platform == "win32" else {"start_new_session": True})
        self._proc = subprocess.Popen(
            # -P: no module is taken from the present folder.
            [sys.executable, "-P", "-m", "pm4py_ucm.mcp.worker"], env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, **more)
        self.limit = limits.worker_bytes
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self.send((policy, limits))

    def _read(self) -> None:
        try:
            while True:
                # Private pipes, between this program and itself.
                self._in.put(pickle.load(  # nosec B301
                    self._proc.stdout))  # type: ignore[arg-type]
        except Exception:  # noqa: BLE001 - it ended, maybe in mid-sentence
            self._in.put(("lost",))

    def receive(self, seconds: float) -> Any:
        try:
            return self._in.get(timeout=seconds) if seconds \
                else self._in.get_nowait()
        except queue.Empty:
            return None

    def send(self, message: Any) -> None:
        pipe = self._proc.stdin
        assert pipe is not None
        try:
            pipe.write(pickle.dumps(message))
            pipe.flush()
        except (OSError, ValueError):
            pass                        # it ended: the reader says so

    def loaded(self, pid: int) -> None:
        """It is ready, as process ``pid``: in a virtual environment on
        Windows, that is a child of the one started here."""
        self._tree = _Tree(pid, self.limit)
        self.ready = True

    def memory(self) -> int:
        took = self._tree.memory() if self._tree and not self._ended else 0
        self.peak = max(self.peak, took)
        return took

    def hit_the_limit(self, limit: int) -> bool:
        """Whether the system refused it memory, or nearly."""
        if self._tree is not None:
            self.peak = max(self.peak, self._tree.peak())
        return self.peak > limit * 0.97

    def kill(self) -> bool:
        """End it and what it started; True once they are gone."""
        with self._lock:
            if self._ended:
                return True
            if self._tree is not None:
                self.peak = max(self.peak, self._tree.peak())
                self._tree.kill()
            elif sys.platform != "win32":
                _signal_group(self._proc.pid)
            self._proc.kill()
            try:
                self._proc.wait(10)
            except subprocess.TimeoutExpired:
                return False
            self._ended = True
        self._reader.join(5)            # what it had already said is read
        return True

    def close(self) -> None:
        if self._tree is not None:
            self._tree.close()
        for pipe in (self._proc.stdin, self._proc.stdout):
            try:
                pipe.close()  # type: ignore[union-attr]
            except OSError:
                pass
        for _ in range(30):             # a virus scanner reads the files
            if remove_own(self._tmp, self._which):
                break
            time.sleep(0.1)


def _signal_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGKILL)  # type: ignore[attr-defined]
    except (ProcessLookupError, PermissionError):
        pass


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL,
                                 wintypes.DWORD]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE] * 2
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    _k32.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
        wintypes.LPVOID]

    class _Limits(ctypes.Structure):    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [
            ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
            ("flags", wintypes.DWORD), ("least", ctypes.c_size_t),
            ("most", ctypes.c_size_t), ("active", wintypes.DWORD),
            ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD),
            ("scheduling", wintypes.DWORD), ("io", ctypes.c_uint64 * 6),
            ("process_memory", ctypes.c_size_t),
            ("job_memory", ctypes.c_size_t),
            ("peak_process", ctypes.c_size_t),
            ("peak_job", ctypes.c_size_t)]

    class _Counts(ctypes.Structure):    # ..._BASIC_ACCOUNTING_INFORMATION
        _fields_ = [("times", ctypes.c_int64 * 4), ("faults", wintypes.DWORD),
                    ("total", wintypes.DWORD), ("active", wintypes.DWORD),
                    ("terminated", wintypes.DWORD)]

    class _Usage(ctypes.Structure):     # JOBOBJECT_MEMORY_USAGE_INFORMATION
        _fields_ = [("now", ctypes.c_uint64), ("peak", ctypes.c_uint64)]

    class _Tree:
        """A process and what it starts, as a job object. Windows itself
        refuses memory above the limit, and ends them all when this handle
        closes, so also when the server is ended by force."""

        def __init__(self, pid: int, limit: int) -> None:
            self._job = _k32.CreateJobObjectW(None, None)
            info = _Limits(flags=0x2000 | 0x200, job_memory=limit)
            process = _k32.OpenProcess(0x0100 | 0x0001, False, pid)
            try:
                if not (self._job and process and
                        _k32.SetInformationJobObject(
                            self._job, 9, ctypes.byref(info),
                            ctypes.sizeof(info))
                        and _k32.AssignProcessToJobObject(
                            self._job, process)):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                if process:
                    _k32.CloseHandle(process)

        def _ask(self, which: int, into: Any) -> Any:
            if self._job:
                _k32.QueryInformationJobObject(
                    self._job, which, ctypes.byref(into),
                    ctypes.sizeof(into), None)
            return into

        def memory(self) -> int:
            return int(self._ask(28, _Usage()).now)

        def peak(self) -> int:
            return int(self._ask(9, _Limits()).peak_job)

        def kill(self) -> None:
            _k32.TerminateJobObject(self._job, 1)
            for _ in range(500):
                if not self._ask(1, _Counts()).active:
                    return
                time.sleep(0.01)

        def close(self) -> None:
            if self._job:
                _k32.CloseHandle(self._job)
            self._job = None
else:
    class _Tree:
        """A process and what it starts, as a process group. Its memory is
        measured, and it is ended when that is too much: it can take more for
        a moment."""

        def __init__(self, pid: int, limit: int) -> None:
            self._group, self._peak = pid, 0

        def memory(self) -> int:
            took = (_linux_memory(self._group) if sys.platform == "linux"
                    else _ps_memory(self._group))
            self._peak = max(self._peak, took)
            return took

        def peak(self) -> int:
            return self._peak

        def kill(self) -> None:
            _signal_group(self._group)

        def close(self) -> None:
            pass

    def _linux_memory(group: int) -> int:
        pages = 0
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                with open(f"/proc/{entry}/stat", "rb") as fh:
                    # The name, in brackets, can hold spaces.
                    fields = fh.read().rpartition(b")")[2].split()
            except OSError:
                continue
            if int(fields[2]) == group:
                pages += int(fields[21])
        return pages * os.sysconf("SC_PAGE_SIZE")

    def _ps_memory(group: int) -> int:
        try:
            out = subprocess.run(["ps", "-axo", "pgid=,rss="], timeout=1,
                                 capture_output=True, text=True).stdout
        except (OSError, subprocess.SubprocessError):
            return 0
        rows: List[List[str]] = [r.split() for r in out.splitlines()]
        return 1024 * sum(int(r[1]) for r in rows
                          if len(r) == 2 and r[0] == str(group))
