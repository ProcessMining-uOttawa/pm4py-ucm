"""The side that computes: it does one call at a time, and tells ``jobs.py``
what it is doing. As a program, it is the process of ``engine.ProcessEngine``,
and speaks with the server over its standard input and output.

Before anything that others see is changed, it asks. The server answers yes
only if the job was not stopped, and from then on it no longer can be.
"""
from __future__ import annotations

import functools
import os
import queue
import sys
import threading
import time
import traceback
from typing import Any, Callable, Optional

from . import jobs as J


class Work:
    """The call being done, as ``jobs.step`` and ``jobs.commit`` find it."""

    def __init__(self, job: str, send: Callable[[Any], None]) -> None:
        self.job, self._send = job, send
        self.stop = threading.Event()
        self.granted: "queue.Queue[bool]" = queue.Queue()
        self._committed = False
        self._said = ("", 0.0)

    def report(self, message: str, done: int = 0, total: int = 0) -> None:
        if self.stop.is_set() and not self._committed:
            raise J.Cancelled
        now = time.monotonic()
        # The library counts in thousands of small steps.
        if message != self._said[0] or now - self._said[1] > 0.2:
            self._said = (message, now)
            self._send(("step", message, int(done), int(total)))

    def commit(self) -> None:
        if self._committed:
            return
        if self.stop.is_set():
            raise J.Cancelled
        self._send(("commit",))
        if not self.granted.get():
            raise J.Cancelled
        self._committed = True


def _because_of(exc: Optional[BaseException], kind: type) -> bool:
    """Whether ``exc`` is, or was raised from, one of ``kind``."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, kind):
            return True
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return False


def serve(receive: Callable[[], Any], send: Callable[[Any], None], app: Any,
          srv: Any, *, stopped: Callable[[], None] = lambda: None,
          left: Callable[[], None] = lambda: None) -> None:
    """Do the calls that ``receive`` gives, until it gives None. ``stopped``
    is called, in another thread, when the present call has to stop, and
    ``left`` when the server is no longer there."""
    calls: "queue.Queue[Any]" = queue.Queue()
    now: "list[Optional[Work]]" = [None]

    def listen() -> None:
        while True:
            message = receive()
            work = now[0]
            if message is None:
                if work:
                    work.stop.set()
                    work.granted.put(False)
                calls.put(None)
                return left()
            if message[0] == "stop":
                if work and work.job == message[1]:
                    work.stop.set()
                    stopped()
            elif message[0] == "grant":
                if work:
                    work.granted.put(message[1])
            else:
                if message[0] == "call":
                    # Known before it begins, so that a stop finds it.
                    now[0] = Work(message[1], send)
                calls.put((message, now[0]))
    store = srv.store
    threading.Thread(target=listen, name="pm4py-ucm listen",
                     daemon=True).start()
    send(("hello", os.getpid()))
    while (got := calls.get()) is not None:
        message, work = got
        if message[0] == "go":
            store.restore(*message[1])
        elif message[0] == "trim":
            store.make_room(message[1])
            send(("state", store.state()))
        elif message[0] == "call":
            send(_done(app, srv, work, *message[2:]))


def _done(app: Any, srv: Any, work: Work, tool: str, arguments: Any,
          shows: bool, needed: Any) -> Any:
    """The answer to one call."""
    import anyio
    from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
    srv.store.needed = set(needed)
    srv.client_shows = shows
    token = J._current.set(work)
    how, said = "ok", None
    try:
        said = anyio.run(functools.partial(app.call_tool, tool, arguments))
    except Exception as exc:  # noqa: BLE001 - given to the caller
        if _because_of(exc, J.Cancelled):
            how = "stopped"
        elif _because_of(exc, MemoryError):
            how = "memory"
        else:
            how, said = "failed", type(exc)(str(exc)) if isinstance(
                exc, ToolError) else UnexpectedToolError(
                f"Error executing tool {tool}")
            if not isinstance(exc, ToolError) or isinstance(
                    exc, UnexpectedToolError):
                traceback.print_exception(exc, file=sys.stderr)
    finally:
        J._current.reset(token)
    return ("answer", how, said, srv.store.state())


def main() -> None:
    import pickle
    import shutil
    import signal
    import subprocess
    import tempfile

    # The two pipes are for the server alone. What a library prints goes to
    # standard error, and what is started here reads nothing.
    source = os.fdopen(os.dup(0), "rb")
    target = os.fdopen(os.dup(1), "wb")
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.dup2(2, 1)
    os.close(null)
    if hasattr(sys.stdout, "reconfigure"):     # shown as it is printed
        sys.stdout.reconfigure(line_buffering=True)
    if sys.platform == "win32":
        from mcp.os.win32.utilities import rebind_std_handle_to_fd
        for fd in (0, 1):
            try:
                rebind_std_handle_to_fd(fd)
            except OSError:
                pass
    writing = threading.Lock()

    def send(message: Any) -> None:
        data = pickle.dumps(message)
        with writing:
            target.write(data)
            target.flush()

    def receive() -> Any:
        try:
            return pickle.load(source)  # nosec B301 - from the server
        except Exception:  # noqa: BLE001 - the server is gone
            return None

    policy, limits = pickle.load(source)  # nosec B301 - likewise

    # What this process starts, to end it when its job is stopped.
    started: "list[subprocess.Popen]" = []

    class Popen(subprocess.Popen):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            work = J._current.get()
            if work is not None and work.stop.is_set():
                raise J.Cancelled
            super().__init__(*args, **kwargs)
            started[:] = [p for p in started if p.poll() is None] + [self]
            if work is not None and work.stop.is_set():
                self.kill()
    subprocess.Popen = Popen  # type: ignore[misc]

    def stopped() -> None:
        for process in list(started):
            try:
                process.kill()
            except OSError:
                pass

    def left() -> None:
        """The server is gone: so is this process, whatever it was doing."""
        stopped()
        shutil.rmtree(tempfile.gettempdir(), ignore_errors=True)
        if sys.platform != "win32":
            os.killpg(0, signal.SIGKILL)
        os._exit(0)

    # Loaded before the first call, which is what takes long.
    import pandas  # noqa: F401
    import pm4py  # noqa: F401

    from ..project import compute  # noqa: F401
    from . import analysis, exports  # noqa: F401
    from . import policy as P
    from .server import tools_of
    from .store import Store
    P.tell = lambda *said: send(("file", *said))
    serve(receive, send, *tools_of(policy, Store(
        limits.projects, limits.results, limits.keep_bytes)),
        stopped=stopped, left=left)


if __name__ == "__main__":
    main()
