"""Work that can outlast a call (``docs/mcp_server.md`` §8).

A tool that computes runs as a job in its own thread. The call waits for it a
bounded time, shorter than the clients' own time-outs; most jobs are done by
then, and the tool answers as if nothing had happened. Otherwise the caller
gets the job's handle, and ``get_result`` waits again.

A thread inside PM4Py cannot be stopped. Cancelling takes effect where the
work next reports progress, and until then the job keeps its turn.
"""
from __future__ import annotations

import contextvars
import threading
import uuid
from collections import OrderedDict
from typing import Any, Callable, Optional

from .store import NotFound

#: How long a call waits for its job, in seconds. The SDK for TypeScript,
#: which many clients use, gives a call 60 by default.
WAIT_S = 40.0
#: Finished jobs whose answer can still be collected.
MAX_JOBS = 20

RUNNING, DONE, FAILED, CANCELLED = "running", "done", "failed", "cancelled"


class Cancelled(Exception):
    """Raised inside a job that was cancelled, where it reports progress."""


class Job:
    """One computation, from its start to its answer."""

    def __init__(self, tool: str, key: str) -> None:
        self.id = f"j-{uuid.uuid4().hex[:8]}"
        self.tool, self.key = tool, key
        self.status = RUNNING
        self.answer: Any = None
        self.error: Optional[BaseException] = None
        self.message = "waiting for its turn"
        self.done, self.total = 0, 0
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._committed = False
        self._finished = threading.Event()

    def report(self, message: str, done: int = 0, total: int = 0) -> None:
        if self._cancel.is_set():
            raise Cancelled
        self.message, self.done, self.total = message, int(done), int(total)

    def cancel(self) -> bool:
        """Ask it to stop; False when it is too late for that."""
        with self._lock:
            if self._committed or self._finished.is_set():
                return False
            self._cancel.set()
            return True

    def commit(self) -> None:
        """From here on the job changes something that others see: stop
        now if it was cancelled, or not at all."""
        with self._lock:
            if self._cancel.is_set():
                raise Cancelled
            self._committed = True

    @property
    def cancelling(self) -> bool:
        return self._cancel.is_set() and self.status == RUNNING

    def wait(self, seconds: float) -> bool:
        return self._finished.wait(seconds)

    def finish(self, status: str) -> None:
        self.status = status
        self._finished.set()


_current: "contextvars.ContextVar[Optional[Job]]" = contextvars.ContextVar(
    "pm4py_ucm_mcp_job", default=None)


def step(message: str, done: int = 0, total: int = 0) -> None:
    """Say what the running job does now; stops it if it was cancelled."""
    job = _current.get()
    if job is not None:
        job.report(message, done, total)


def commit() -> None:
    """To be called before a file is written or a project changed."""
    job = _current.get()
    if job is not None:
        job.commit()


class Jobs:
    def __init__(self, turn: threading.Lock, wait_s: float = WAIT_S) -> None:
        self._jobs: "OrderedDict[str, Job]" = OrderedDict()
        self._lock = threading.Lock()
        #: Held while a job computes: one at a time.
        self._turn = turn
        self.wait_s = wait_s

    def start(self, tool: str, key: str, work: Callable[[], Any]) -> Job:
        """Start ``work``, or return the job already doing the same."""
        with self._lock:
            for job in self._jobs.values():
                if (job.key == key and job.status == RUNNING
                        and not job.cancelling):
                    return job
            job = Job(tool, key)
            self._jobs[job.id] = job
            for old in [j for j in self._jobs.values()
                        if j.status != RUNNING][:-MAX_JOBS]:
                del self._jobs[old.id]

        def run() -> None:
            _current.set(job)
            try:
                with self._turn:
                    job.report("starting")
                    job.answer = work()
                    # An answer that arrives after a cancel is not given.
                    job.commit()
                    job.message = "done"
            except Cancelled:
                job.answer = None
                job.finish(CANCELLED)
            except BaseException as exc:  # noqa: BLE001 - given to the caller
                job.error = exc
                job.finish(FAILED)
            else:
                job.finish(DONE)
        threading.Thread(target=run, name=job.id, daemon=True).start()
        return job

    def get(self, job_id: str) -> Job:
        with self._lock:
            try:
                return self._jobs[job_id]
            except KeyError:
                raise NotFound(
                    f"No job {job_id[:80]!r}: it never existed, its answer "
                    f"was collected long ago, or the server restarted. Call "
                    f"the tool again.") from None
