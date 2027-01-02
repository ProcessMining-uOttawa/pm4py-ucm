"""Work that can outlast a call (``docs/mcp_server.md`` §8).

A tool that computes runs as a job. The call waits for it a bounded time,
shorter than the clients' own time-outs; most jobs are done by then, and the
tool answers as if nothing had happened. Otherwise the caller gets the job's
handle, and ``get_result`` waits again.

The work is done elsewhere, by an engine (``engine.py``): a process that can
be ended. This module has the queue, the clock and the last word. One moment
decides: before a job changes anything that others see, it asks here, and a
job that was stopped by then changes nothing.
"""
from __future__ import annotations

import contextvars
import json
import re
import threading
import time
import uuid
from collections import OrderedDict
from typing import Any, Callable, Dict, List, Optional, Set

from .limits import Limits, kind_of
from .policy import LEFT, MISSING
from .store import NotFound

#: How long a call waits for its job, in seconds. The SDK for TypeScript,
#: which many clients use, gives a call 60 by default.
WAIT_S = 40.0
#: Finished jobs whose answer can still be collected, and their size.
MAX_JOBS = 20
MAX_ANSWER_BYTES = 64 * 1024 ** 2
#: How long a job that is asked to stop may take, before its process is ended.
GRACE_S = 1.0
#: How long a process may take to load the libraries.
START_S = 180.0
#: A job longer than this gets a second process ready.
SPARE_AFTER_S = 10.0
#: What a stopping server leaves to a job that is recording its result.
LAST_S = 5.0

QUEUED, RUNNING, CANCELLING = "queued", "running", "cancelling"
DONE, FAILED, CANCELLED = "done", "failed", "cancelled"
TIMED_OUT = "timed_out"

#: What a job answers when its answer is larger than all that is kept.
TOO_LARGE = ("The answer is too large to be handed over ({:,} MB). Ask for "
             "less, such as with a filter, or for a file.")

#: Asked twice, these write twice.
_OWN = {"export_files", "export_change_picture", "export_decision_record",
        "save_project"}
_HANDLE = re.compile(r"\b[pr]-[0-9a-f]{8}\b")


class Cancelled(Exception):
    """Raised inside a job that was stopped, where it reports progress."""


class Busy(Exception):
    """The queue is full; the message says what to do."""


# -- inside a job -----------------------------------------------------------

#: The work being done, which has ``report`` and ``commit`` (``worker.Work``).
_current: "contextvars.ContextVar[Any]" = contextvars.ContextVar(
    "pm4py_ucm_mcp_work", default=None)


def step(message: str, done: int = 0, total: int = 0) -> None:
    """Say what the running job does now; stops it if it was cancelled. The
    first word says which time limit applies (``limits.kind_of``)."""
    work = _current.get()
    if work is not None:
        work.report(message, done, total)


def commit() -> None:
    """To be called just before files are published or a project changed: the
    job stops here if it was cancelled, and can no longer be after it."""
    work = _current.get()
    if work is not None:
        work.commit()


# -- the queue --------------------------------------------------------------

class Job:
    """One computation, from its place in the queue to its answer."""

    def __init__(self, tool: str, key: str, call: Any) -> None:
        self.id = f"j-{uuid.uuid4().hex[:8]}"
        self.tool, self.key, self.call = tool, key, call
        self.answer: Any = None
        #: About what the answer takes (``_size``).
        self.size = 0
        self.error: Optional[Exception] = None
        #: What the caller has to know besides the answer.
        self.note = ""
        self.message = "waiting for its turn"
        self.done, self.total = 0, 0
        self.asked = time.monotonic()
        self.began: Optional[float] = None
        self.ended: Optional[float] = None
        #: What it ends as, once it was asked to stop, and the reason.
        self.stopping: Optional[str] = None
        self.why = ""
        self.committed = False
        self._status = QUEUED
        self._lock = threading.Lock()

    @property
    def status(self) -> str:
        return (CANCELLING if self.stopping and self._status == RUNNING
                else self._status)

    @property
    def finished(self) -> bool:
        return self.ended is not None

    @property
    def waited(self) -> float:
        """Seconds in the queue."""
        return (self.began or self.ended or time.monotonic()) - self.asked

    @property
    def ran(self) -> float:
        return (self.ended or time.monotonic()) - self.began \
            if self.began else 0.0

    def begin(self) -> bool:
        with self._lock:
            if self.finished:
                return False
            self.began, self._status = time.monotonic(), RUNNING
            self.message = "starting"
            return True

    def stop(self, ends_as: str, why: str = "") -> bool:
        """Ask it to stop; False when it is too late for that."""
        with self._lock:
            if self.finished or self.committed:
                return False
            if not self.stopping:
                self.stopping, self.why = ends_as, why
            return True

    def commit(self) -> bool:
        """Whether it may change what others see; from then on it cannot be
        cancelled."""
        with self._lock:
            if self.stopping:
                return False
            self.committed = True
            return True

    def finish(self, status: str, *, answer: Any = None,
               error: Optional[Exception] = None) -> None:
        """Record how it ended. An answer that arrives after a cancel is not
        given."""
        with self._lock:
            if self.finished:
                return
            if self.stopping and not self.committed:
                status, answer = self.stopping, None
                error = error if status == TIMED_OUT else None
            self._status, self.answer, self.error = status, answer, error
            self.message = {DONE: "done", CANCELLED: "stopped"}.get(
                status, self.message)
            self.ended = time.monotonic()


def _needs(jobs: List[Job]) -> Set[str]:
    """The handles that these jobs name."""
    return {h for j in jobs for h in _HANDLE.findall(j.key)}


def _changes(job: Job, handles: Set[str]) -> bool:
    """Whether a job can change the settings that a question about ``handles``
    is answered with. A result says nothing of its project here, so it can be
    that of any."""
    tool, arguments, _shows = job.call
    if tool != "update_settings" and not (
            # It leaves the project with the settings it was given.
            tool == "synthesize_scenarios" and any(
                arguments.get(k) is not None
                for k in ("noise_threshold", "max_loop_iterations"))):
        return False
    ours = _needs([job])
    return bool(ours & handles) or any(
        h.startswith("r-") for h in ours | handles)


class Jobs:
    """The queue, and the thread that has its jobs done one at a time.

    ``start()`` starts an engine; ``clean(files)`` removes the private folder
    that an ended one was writing, and gives :data:`REMOVED`, :data:`LEFT` or
    :data:`MISSING`."""

    def __init__(self, start: Callable[[], Any], limits: Limits,
                 wait_s: float = WAIT_S,
                 clean: Callable[[Any], str] = lambda files: "") -> None:
        self.limits, self.wait_s = limits, wait_s
        self._start, self._clean = start, clean
        self._jobs: "OrderedDict[str, Job]" = OrderedDict()
        self._queue: List[Job] = []
        self._now: Optional[Job] = None
        self._change = threading.Condition()
        self._thread: Optional[threading.Thread] = None
        self._closing = False
        self._engine: Any = None
        self._spare: Any = None
        #: What the engine held after its last job: ``(projects, results,
        #: gone)``, from ``Store.state``. Another starts from it.
        self._state: Any = ((), (), {})
        #: The most that an engine took, in bytes.
        self.peak = 0

    # -- asking -----------------------------------------------------------
    def submit(self, tool: str, arguments: Dict[str, Any], shows: bool) -> Job:
        """The new job, or the one already doing the same."""
        key = tool + json.dumps([arguments, shows], sort_keys=True,
                                default=repr)
        handles = set(_HANDLE.findall(key))
        with self._change:
            live = ([self._now] if self._now else []) + self._queue
            for job in reversed(live):
                if job.key == key and not job.stopping and not job.finished \
                        and tool not in _OWN:
                    return job
                if _changes(job, handles):
                    break           # the same question on other settings
            running = self._now is not None and not self._now.finished
            if len(self._queue) + running > self.limits.waiting:
                raise Busy(
                    f"Not started: another job runs and {len(self._queue)} "
                    f"already wait, which is the most this server takes. Call "
                    f"get_result or cancel_job with "
                    f"{', '.join(j.id for j in live[:5])}, then ask again.")
            job = Job(tool, key, (tool, arguments, shows))
            self._jobs[job.id] = job
            self._queue.append(job)
            self._forget()
            self._closing = False
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._run, name="pm4py-ucm jobs", daemon=True)
                self._thread.start()
            self._change.notify_all()
            return job

    def _forget(self) -> None:
        """Keep a bounded number of answers, of a bounded size."""
        ended = [j for j in self._jobs.values() if j.finished]
        size = 0
        for n, job in enumerate(reversed(ended), 1):
            size += job.size
            if n > MAX_JOBS or size > MAX_ANSWER_BYTES:
                del self._jobs[job.id]

    def get(self, job_id: str) -> Job:
        with self._change:
            try:
                return self._jobs[job_id]
            except KeyError:
                raise NotFound(
                    f"No job {job_id[:80]!r}: it never existed, its answer "
                    f"was collected long ago, or the server restarted. Call "
                    f"the tool again.") from None

    def ahead(self, job: Job) -> int:
        """How many jobs come before this one."""
        with self._change:
            return (self._queue.index(job) + (self._now is not None)
                    if job in self._queue else 0)

    def cancel(self, job: Job) -> bool:
        """Ask it to stop; False when it is too late. A job that waits ends
        here; one that runs ends when its engine did."""
        with self._change:
            if not job.stop(CANCELLED):
                return False
            if job in self._queue:
                self._queue.remove(job)
                job.finish(CANCELLED)
            return True

    def close(self) -> None:
        """Stop everything: the client left, or the server stops. A job that
        is recording its result may end."""
        with self._change:
            self._closing = True
            for job in self._queue:
                job.stop(CANCELLED)
                job.finish(CANCELLED)
            self._queue.clear()
            now, thread = self._now, self._thread
            self._change.notify_all()
        if now is not None and not now.stop(CANCELLED):
            until = time.monotonic() + LAST_S
            while not now.finished and time.monotonic() < until:
                time.sleep(0.02)
        for engine in (self._engine, self._spare):
            if engine is not None:
                engine.kill()
        if thread is not None and thread is not threading.current_thread():
            thread.join(LAST_S)
        for engine in (self._engine, self._spare):
            if engine is not None:
                engine.kill()           # it can have come meanwhile
                engine.close()
        self._engine = self._spare = None

    # -- doing ------------------------------------------------------------
    def _another(self) -> None:
        """Have a second engine load, unless all is being closed."""
        engine = self._start()
        with self._change:
            if not self._closing:
                self._spare = engine
                return
        engine.kill()
        engine.close()

    def _run(self) -> None:
        while True:
            with self._change:
                self._now = None
                while not self._queue and not self._closing:
                    self._change.wait()
                if self._closing:
                    return
                job = self._now = self._queue.pop(0)
            if not job.begin():
                continue
            try:
                self._do(job)
            except Exception as exc:  # noqa: BLE001 - the queue must go on
                self._ended(job, f"({type(exc).__name__})")
            if not self._closing:
                self._make_room()

    def _receive(self, seconds: float) -> Any:
        """What the engine says next, or None. What it does to files is
        noted on the way."""
        message = self._engine.receive(seconds)
        if message and message[0] == "file":
            self._engine.files.note(*message[1:])
        return message

    def _ready(self, job: Job) -> bool:
        """Have an engine that is loaded; False if the job was stopped
        meanwhile, which does not stop the loading."""
        if self._engine is None:
            self._engine, self._spare = self._spare or self._start(), None
        if self._engine.ready:
            return True
        job.message = "starting the process that computes"
        until = time.monotonic() + START_S
        while not (job.stopping or self._closing):
            message = self._receive(0.1)
            if message and message[0] == "hello":
                self._engine.loaded(message[1])
                self._engine.send(("go", self._state))
                return True
            if message and message[0] == "lost" \
                    or time.monotonic() > until:
                break
        if job.stopping or self._closing:
            job.finish(job.stopping or CANCELLED)
        else:
            self._ended(job, "It could not be started.")
        return False

    def _do(self, job: Job) -> None:
        if not self._ready(job):
            return
        engine = self._engine
        engine.files.forget()           # those of the job before
        with self._change:
            needed = _needs([job, *self._queue])
        engine.send(("call", job.id, *job.call, needed))
        kind, since = "analyse", time.monotonic()
        spent: Dict[str, float] = {}
        asked: Optional[float] = None
        looked = 0.0

        def in_time(at: float) -> bool:
            """Whether the step had time left; if not, the job is stopped,
            unless it was before, or may already record."""
            most = self.limits.seconds.get(kind, 0)
            if not most or spent.get(kind, 0.0) + at - since <= most \
                    or asked is not None or job.stopping:
                return True
            why = (f"{job.message} took longer than the {most:g} seconds "
                   f"that this server gives to it")
            if not job.stop(TIMED_OUT, why):
                job.why = why
            return False
        while True:
            most = self.limits.seconds.get(kind, 0)
            left = most - spent.get(kind, 0.0) - (time.monotonic() - since)
            message = self._receive(
                left if most and 0 < left < 0.1 else 0.1)
            now = time.monotonic()
            what = message[0] if message else ""
            # The time first: what arrives too late changes nothing.
            if not in_time(now) and job.committed and what != "answer" \
                    and engine.can_end and engine.kill():
                # It was recording: only its end is certain.
                return self._ended(job, late=True)
            if what == "step":
                spent[kind] = spent.get(kind, 0.0) + now - since
                kind, since = kind_of(message[1]), now
                if not job.stopping:
                    job.message, job.done, job.total = message[1:]
            elif what == "commit":
                # Those that wait now: what is asked later comes after this
                # change, and is told if it closed what it names.
                with self._change:
                    # Again: having the queue to itself can have taken long.
                    in_time(time.monotonic())
                    granted = job.commit()
                    needed = _needs([job, *self._queue])
                engine.send(("grant", granted, needed))
            elif what == "answer":
                self._tidy(job)
                return self._answered(job, *message[1:])
            elif what == "lost":
                return self._ended(job)
            if self._closing and not job.committed and not engine.can_end:
                return job.finish(CANCELLED)
            if now - looked > 0.5:
                looked, took = now, engine.memory()
                self.peak = max(self.peak, took)
                if took > self.limits.worker_bytes and engine.can_end:
                    engine.kill()
                    return self._ended(job, memory=True)
                if self.limits.spare and self._spare is None \
                        and engine.can_end and job.ran > SPARE_AFTER_S:
                    self._another()
            if job.stopping and asked is None:
                asked = now
                engine.send(("stop", job.id))
            elif asked is not None and now - asked > GRACE_S \
                    and not job.committed and engine.can_end \
                    and engine.kill():
                return self._ended(job)

    def _tidy(self, job: Job) -> None:
        """Remove the private folder that a job could not remove itself."""
        files = self._engine.files
        if files.folder:
            if self._clean(files) == LEFT:
                job.note = _left(files)
            files.forget()

    def _answered(self, job: Job, how: str, said: Any, state: Any) -> None:
        self._state = state
        if how == "memory":
            self._engine.kill()
            return self._ended(job, memory=True)
        size = _size(said) if how == "ok" else 0
        if job.stopping == TIMED_OUT:
            job.finish(TIMED_OUT, error=self._too_long(job, job.note))
        elif size > MAX_ANSWER_BYTES:
            from .engine import Stopped
            job.finish(FAILED, error=Stopped(TOO_LARGE.format(
                size // 1024 ** 2)))
        elif how == "ok":
            job.size = size
            job.finish(DONE, answer=said)
        elif how == "stopped":          # it gave up by itself
            job.finish(CANCELLED)
        else:
            job.finish(FAILED, error=type(said)(f"{said} {job.note}")
                       if job.note else said)
        with self._change:
            self._forget()

    def _too_long(self, job: Job, lost: str) -> Exception:
        from .engine import Stopped
        what = kind_of(job.message)
        return Stopped(
            f"Stopped: {job.why}. This is not a result, and nothing was kept "
            f"of it. Ask for less, such as with a filter; or the user can "
            f"allow more with --time-limit {what}=SECONDS, in the command "
            f"that starts the server. {lost}".strip())

    def _ended(self, job: Optional[Job], why: str = "", *,
               memory: bool = False, late: bool = False) -> None:
        """The engine was ended, or ended by itself: remove what it was
        writing, say what is lost, and get another."""
        from .engine import Stopped
        engine, self._engine = self._engine, None
        files = None
        found = ""
        if engine is not None:
            memory = memory or engine.hit_the_limit(self.limits.worker_bytes)
            self.peak = max(self.peak, engine.peak)
            engine.kill()
            while (message := engine.receive(0)) and message[0] != "lost":
                if message[0] == "file":
                    engine.files.note(*message[1:])
            files = engine.files
            found = self._clean(files) if files.folder else ""
            engine.close()
        projects, results, gone = self._state
        because = "the process that computed it was ended"
        self._state = (projects, (), {**gone, **{r: because for r in results}})
        lost = ""
        if results:
            lost = (f"The process that computes was ended, and these results "
                    f"with it: {', '.join(results)}. Compute them again if "
                    f"they are needed.")
            if projects:
                lost += (" Projects keep their handles and their settings, "
                         "and files already written stay.")
        if files is not None and found == LEFT:
            lost += " " + _left(files)
        if job is None:
            return
        job.note = lost.strip()
        place = ""
        if late or job.committed:
            place = "Nothing was recorded."
            if files is not None and files.published:
                place = (f"The files were written, in the folder "
                         f"{files.published}: the user can look at them.")
            elif found == MISSING:
                place = ("Files may have been written, in a new folder: the "
                         "user can look, before asking again.")
        error: Exception
        if memory:
            error = Stopped(
                f"Stopped: this needs more than the "
                f"{self.limits.memory_mb:,} MB of memory that this server "
                f"may use. Ask for less, such as with a filter; or the user "
                f"can allow more with --max-memory-mb. {place} {lost}"
                .replace("  ", " ").strip())
        elif place:
            error = Stopped(
                f"The process that computes ended while it recorded the "
                f"result{': ' + job.why if job.why else ''}. {place} {lost}"
                .strip())
        elif job.stopping == TIMED_OUT:
            error = self._too_long(job, lost)
        else:
            error = Stopped(
                f"The process that computes ended unexpectedly. {why} Nothing "
                f"was kept of this work: try again, and if it happens again, "
                f"with a smaller log. {lost}".replace("  ", " ").strip())
        job.finish(FAILED, error=error)
        if self._closing or engine is None or not engine.can_end:
            return
        if self._spare is None and engine.ready:
            self._another()             # loads while nobody waits for it

    def _make_room(self) -> None:
        """Between two jobs: let go of what the engine holds above its limits,
        in number or in memory, but of nothing that a waiting job needs."""
        engine = self._engine
        if engine is None:
            return
        self.peak = max(self.peak, engine.peak)
        projects, results, _gone = self._state
        if engine.memory() <= self.limits.keep_bytes \
                and len(projects) <= self.limits.projects \
                and len(results) <= self.limits.results:
            return
        with self._change:
            needed = _needs(self._queue)
        engine.send(("trim", needed))
        until = time.monotonic() + 60
        while time.monotonic() < until and not self._closing:
            message = self._receive(0.1)
            if message and message[0] == "state":
                self._state = message[1]
                return
            if message and message[0] == "lost":
                break
        self._ended(None)


def _left(files: Any) -> str:
    return (f"An unfinished folder, {files.folder}, could not be removed: the "
            f"user can look at it and delete it.")


def _size(answer: Any) -> int:
    """About what an answer takes: the characters of all its texts, its
    picture included, and 8 for each other value."""
    def of(what: Any) -> int:
        if isinstance(what, (str, bytes)):
            return len(what)
        if isinstance(what, dict):
            return sum(of(k) + of(v) for k, v in what.items())
        if isinstance(what, (list, tuple)):
            return sum(map(of, what))
        return 0 if what is None else 8
    if answer is None:
        return 0
    return of([getattr(c, "text", "") for c in getattr(
        answer, "content", ())]) + of(
        [getattr(answer, "meta", None),
         getattr(answer, "structured_content", None)])
