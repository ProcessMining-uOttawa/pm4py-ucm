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
import tempfile
import threading
import time
import traceback
from typing import Any, Callable, Optional, Set, Tuple

from . import jobs as J


#: How long the work may take to end by itself once the server is gone.
LEAVE_S = 1.0

#: Where this module says what went wrong; None is the standard error.
_says: Any = None


class Work:
    """The call being done, as ``jobs.step`` and ``jobs.commit`` find it."""

    def __init__(self, job: str, send: Callable[[Any], None],
                 need: Callable[[Set[str]], None] = lambda handles: None
                 ) -> None:
        self.job, self._send, self._need = job, send, need
        self.stop = threading.Event()
        self.ended = threading.Event()
        #: Whether it may record, and the handles that must not be let go.
        self.granted: "queue.Queue[Tuple[bool, Set[str]]]" = queue.Queue()
        self.committed = False
        self._said = ("", 0.0)

    def report(self, message: str, done: int = 0, total: int = 0) -> None:
        if self.stop.is_set() and not self.committed:
            raise J.Cancelled
        now = time.monotonic()
        # The library counts in thousands of small steps.
        if message != self._said[0] or now - self._said[1] > 0.2:
            self._said = (message, now)
            self._send(("step", message, int(done), int(total)))

    def commit(self) -> None:
        if self.committed:
            return
        if self.stop.is_set():
            raise J.Cancelled
        self._send(("commit",))
        granted, needed = self.granted.get()
        if not granted:
            raise J.Cancelled
        self._need(needed)
        self.committed = True


def _because_of(exc: Optional[BaseException], kind: type) -> bool:
    """Whether ``exc`` is, or was raised from, one of ``kind``."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, kind):
            return True
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return False


def _said(exc: Exception, protected: bool, work: Work, tool: str) -> None:
    """Tell whoever runs the server about an error that nobody expected. The
    program that started it may keep that, so a protected server gives its
    kind only: its text, and the lines around it, can quote the log."""
    out = _says or sys.stderr
    if not protected:
        return traceback.print_exception(exc, file=out)
    first: BaseException = exc
    seen = {id(first)}
    while (before := first.__cause__ or first.__context__) is not None \
            and id(before) not in seen:
        first = before
        seen.add(id(first))
    print(f"pm4py-ucm-mcp: {type(first).__name__} in {tool}, job {work.job}. "
          f"The rest is not shown, since it can quote the log.", file=out,
          flush=True)


def serve(receive: Callable[[], Any], send: Callable[[Any], None], app: Any,
          srv: Any, *, stopped: Callable[[], None] = lambda: None,
          left: Callable[[Optional[Work]], None] = lambda work: None
          ) -> None:
    """Do the calls that ``receive`` gives, until it gives None. ``stopped``
    is called, in another thread, when the present call has to stop, and
    ``left``, with that call, when the server is no longer there."""
    calls: "queue.Queue[Any]" = queue.Queue()
    now: "list[Optional[Work]]" = [None]

    def listen() -> None:
        while True:
            message = receive()
            work = now[0]
            if message is None:
                if work:
                    work.stop.set()
                    work.granted.put((False, set()))
                    stopped()
                    # It then removes what it was writing.
                    work.ended.wait(LEAVE_S)
                # First: a process ends as soon as its calls do.
                left(work)
                return calls.put(None)
            if message[0] == "stop":
                if work and work.job == message[1]:
                    work.stop.set()
                    stopped()
            elif message[0] == "grant":
                if work:
                    work.granted.put(message[1:])
            else:
                if message[0] == "call":
                    # Known before it begins, so that a stop finds it.
                    now[0] = Work(message[1], send, need)
                calls.put((message, now[0]))
    store = srv.store

    def need(handles: Set[str]) -> None:
        store.needed = set(handles)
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
            work.ended.set()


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
            # A protected server has made it an ordinary one by now.
            if not isinstance(exc, ToolError) or _because_of(
                    exc, UnexpectedToolError):
                _said(exc, srv.policy.protected, work, tool)
    finally:
        J._current.reset(token)
    return ("answer", how, said, srv.store.state())


def _own_temp() -> Optional[Callable[[], None]]:
    """Have temporary files made in the folder that the server made for this
    process, and nowhere else. Gives what removes that folder; None when it is
    not there, is another, or cannot be used."""
    from .engine import OWN, remove_own
    from .policy import _identity
    try:
        device, number, folder = os.environ.pop(OWN, "").split(":", 2)
        which = int(device), int(number)
        if _identity(folder) != which:
            return None
        with tempfile.TemporaryFile(dir=folder):
            pass
    except (OSError, ValueError):
        return None
    # Python would otherwise look for another when this one is not usable.
    tempfile.tempdir = folder

    def remove() -> None:
        remove_own(folder, which)
    return remove


def main() -> None:
    import pickle
    import signal
    import subprocess

    from . import policy as P
    from .engine import Files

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

    def rebind(*fds: int) -> None:
        if sys.platform == "win32":     # libraries and children use these
            from mcp.os.win32.utilities import rebind_std_handle_to_fd
            for fd in fds:
                try:
                    rebind_std_handle_to_fd(fd)
                except OSError:
                    pass
    rebind(0, 1)
    remove_temp = _own_temp()
    if remove_temp is None:
        os.write(2, b"pm4py-ucm-mcp: the folder for temporary files cannot "
                    b"be used.\n")
        return
    writing = threading.Lock()

    def send(message: Any) -> None:
        data = pickle.dumps(message)
        try:
            with writing:
                target.write(data)
                target.flush()
        except OSError:
            pass                        # the server is gone: receive says so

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

    # Re-entrant: removing the folder is told too.
    files, noting = Files(), threading.RLock()

    def tell(*said: Any) -> None:
        with noting:
            files.note(*said)
        send(("file", *said))

    def left(work: Optional[Work]) -> None:
        """The server is gone: so is this process, whatever it was doing."""
        stopped()
        # Never given back: the other thread writes no more file.
        noting.acquire()
        # Once it may record, its files can get their name at any moment.
        if files.folder and not (work and work.committed):
            try:
                P.remove_private(policy, files.folder, files.which,
                                 files.names)
            except Exception:  # noqa: BLE001 - as far as possible
                pass
        remove_temp()
        if sys.platform != "win32":
            os.killpg(0, signal.SIGKILL)
        os._exit(0)

    # Loaded before the first call, which is what takes long.
    import pandas  # noqa: F401
    import pm4py  # noqa: F401

    from ..project import compute  # noqa: F401
    from . import analysis, exports  # noqa: F401
    from .server import tools_of
    from .store import Store
    P.tell = tell
    if policy.protected:
        # No log was read so far. From here on, what a library or Graphviz
        # prints can quote one, and the program that started the server may
        # keep it: only this module still speaks (``_said``).
        global _says
        _says = os.fdopen(os.dup(2), "w", encoding="utf-8")
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, 1)
        os.dup2(null, 2)
        os.close(null)
        rebind(1, 2)
    serve(receive, send, *tools_of(policy, Store(
        limits.projects, limits.results, limits.keep_bytes)),
        stopped=stopped, left=left)


if __name__ == "__main__":
    main()
