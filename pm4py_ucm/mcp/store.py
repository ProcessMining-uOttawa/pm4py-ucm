"""Open projects, and the results computed from them.

MCP has no session, so a tool returns a handle and later calls pass it back.
A **project** says how to compute (a log and its settings,
:class:`pm4py_ucm.project.schema.ProjectDoc`) and changes; each change is a
new revision. A **result** says what was computed, from which revision, and
never changes: an export made from it holds what the assistant described,
whatever happened to the project since.
"""
from __future__ import annotations

import copy
import hashlib
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import (
    Any, Callable, Dict, List, Mapping, Optional, Set, Tuple)

from ..project.schema import LogRef, ProjectDoc

#: Results kept in memory; the least recently used go first.
MAX_RESULTS = 20
#: Logs kept in memory, likewise.
MAX_PROJECTS = 5


class NotFound(KeyError):
    """A handle that names nothing here; the message says what to do."""

    def __str__(self) -> str:
        return str(self.args[0])


@dataclass
class Project:
    id: str
    doc: ProjectDoc
    #: The event log, a DataFrame; None while it sleeps (``Store.wake``).
    log: Any
    profile: Any                # complexity.LogProfile
    sha256: str                 # of the log, whole (LogRef keeps a prefix)
    #: Which file it was opened from (a digest of its path). A copy of the
    #: same log under another name is another project, so that no answer
    #: about one names the other.
    source_key: str = ""
    #: The file itself, to put it in a bundle.
    file: Any = None
    #: Digest of the file on disk: another than ``sha256`` when the log is a
    #: table inside a zip.
    file_sha256: str = ""
    #: What the raw table looked like (``data_quality.TableProfile``).
    table: Any = None
    #: How the log got its approved names (``approved_names.ShownNames``);
    #: None when it has those of the file.
    shown: Any = None
    #: The columns of the table by their own names, never to be shown.
    columns: Tuple[str, ...] = ()
    #: The file to read the log from again, and whether that is a project
    #: which holds it.
    origin: Optional[Tuple[Any, bool]] = None
    revision: int = 1

    def use(self, config: Mapping[str, Any]) -> bool:
        """Compute with ``config`` from now on; a new revision if it
        differs."""
        if dict(config) == self.doc.config:
            return False
        self.doc.config = dict(config)
        self.revision += 1
        return True


@dataclass(frozen=True)
class ModelData:
    """What one mining produced, shared by the results built on it (a
    comparison keeps it alive after the synthesis is evicted).

    A model without scenarios has no ``clustering``, ``traversals`` nor
    ``durations``."""

    ucm: Any
    clustering: Any
    traversals: Mapping[str, Any]
    durations: Mapping[str, Any]
    #: The ``.jucm``, written when the model was mined.
    jucm: bytes
    #: ``asked``, ``used`` and, when they differ, ``reason``.
    miner: Mapping[str, str]
    #: The log, the costs and the clock it was mined from, and the tree
    #: (``compute.AnalysedLog``, ``compute.MinedTree``).
    analysed: Any = None
    mined: Any = None
    #: The replay of the whole log on the tree, once something needed it.
    replay: Dict[str, Any] = field(default_factory=dict)
    #: That text once computed, by scenario; ``""`` is the whole log.
    figures: Dict[str, Any] = field(default_factory=dict)
    #: ``compute.SplitModel`` of a model with one part per value.
    split: Any = None


@dataclass(frozen=True)
class Result:
    id: str
    kind: str                      # "model" | "scenarios" | "comparison"
    project_id: str
    revision: int
    log: LogRef
    log_sha256: str
    settings: Mapping[str, Any]
    versions: Mapping[str, str]
    model: ModelData
    #: What was asked, beyond the settings (the pair compared).
    arguments: Mapping[str, Any] = field(default_factory=dict)
    #: The comparison as answered, shortened where it was long.
    summary: Optional[Mapping[str, Any]] = None
    #: The same comparison, whole (``ScenarioComparison``).
    comparison: Any = None
    #: ``Project.shown``, and the columns of the table by their numbers.
    #: Without a default: a result that forgot them would write the names.
    shown: Any = field(kw_only=True)
    column_numbers: Any = field(kw_only=True)
    #: Whether a file of names was given, which a program needs too.
    names_given: bool = field(kw_only=True)


class Store:
    """Thread-safe: the SDK runs each tool in a worker thread."""

    def __init__(self, max_projects: int = MAX_PROJECTS,
                 max_results: int = MAX_RESULTS,
                 keep_bytes: Optional[int] = None) -> None:
        self._projects: "OrderedDict[str, Project]" = OrderedDict()
        self._results: "OrderedDict[str, Result]" = OrderedDict()
        self._lock = threading.RLock()
        self._max_projects, self._max_results = max_projects, max_results
        #: Above this, ``make_room`` lets go of what is not needed.
        self._keep_bytes = keep_bytes
        #: Handles of the present job and of those that wait: never let go.
        self.needed: Set[str] = set()
        #: Those that came when nothing else could go, until they are used:
        #: whoever asked for them has just been given them.
        self._spared: Set[str] = set()
        #: Why a handle no longer names anything, the oldest first.
        self.gone: Dict[str, str] = {}
        #: Reads the log of a project again; raises NotFound if it changed.
        self.wake: Callable[[Project], None] = lambda project: None

    def _oldest(self, kept: "OrderedDict[str, Any]",
                all_of_them: bool = False) -> Optional[str]:
        """The least recently used, but not one that is needed, nor the last
        one, which is the one just added, unless ``all_of_them``."""
        needed = self._needed()
        free = [k for k in (list(kept) if all_of_them else list(kept)[:-1])
                if k not in needed]
        return next((k for k in free if k not in self._spared),
                    free[0] if free else None)

    def _close_some(self, all_of_them: bool = False) -> List[str]:
        """Close the oldest projects above the limit, but none that is needed:
        there can be more of them until then."""
        closed: List[str] = []
        while len(self._projects) > self._max_projects and (
                old := self._oldest(self._projects, all_of_them)):
            del self._projects[old]
            closed.append(old)
            self._gone(old, "it was closed to open others")
        return closed

    def _drop_some(self, all_of_them: bool = False) -> None:
        """Likewise for the results."""
        while len(self._results) > self._max_results and (
                old := self._oldest(self._results, all_of_them)):
            self._drop(old, "newer results replaced it")

    def _needed(self) -> Set[str]:
        """The handles of ``needed``, and the projects of its results."""
        return self.needed | {r.project_id for k, r in self._results.items()
                              if k in self.needed}

    def _drop(self, result_id: str, why: str) -> None:
        del self._results[result_id]
        self._gone(result_id, why)

    def _gone(self, handle: str, why: str) -> None:
        self._spared.discard(handle)
        self.gone[handle] = why
        while len(self.gone) > 200:
            del self.gone[next(iter(self.gone))]

    # -- between two processes --------------------------------------------
    def state(self) -> Tuple[Any, Any, Any]:
        """What another process needs to go on: the projects without their
        logs, the handles of the results, and those that are gone."""
        with self._lock:
            return (tuple(self._asleep(p) for p in self._projects.values()),
                    tuple(self._results), dict(self.gone))

    @staticmethod
    def _asleep(project: Project) -> Project:
        out = copy.copy(project)
        out.log = out.file = None
        return out

    def restore(self, projects: Any, results: Any, gone: Dict[str, str]
                ) -> None:
        """Take over from a process that ended. Its results went with it."""
        with self._lock:
            for p in projects:
                self._projects.setdefault(p.id, p)
            self.gone.update(gone)

    def make_room(self, needed: Set[str]) -> None:
        """Let go of what was kept above the limits for a job that waited.
        Then of the least recently used results, and of the logs, which are
        read again when needed, until this process takes less."""
        from .memory import freed
        with self._lock:
            self.needed = set(needed)
            self._drop_some(True)
            self._close_some(True)
            needed = self._needed()
            while self._keep_bytes and freed() > self._keep_bytes:
                old = self._oldest(self._results)
                if old is not None:
                    self._drop(old, "it was let go to free memory")
                    continue
                awake = [p for p in list(self._projects.values())[:-1]
                         if p.log is not None and p.id not in needed]
                if not awake:
                    return
                self._projects[awake[0].id] = self._asleep(awake[0])

    # -- projects ---------------------------------------------------------
    def find_log(self, sha256: str, source_key: str = "") -> Optional[Project]:
        """The open project on this file, if its contents have not changed."""
        with self._lock:
            for p in self._projects.values():
                if (p.file_sha256 or p.sha256) == sha256 \
                        and p.source_key == source_key:
                    return self.project(p.id)
        return None

    def add_project(self, name: str, kind: str, sha256: str, log, profile,
                    source_key: str = "", *, config: Mapping[str, Any],
                    doc: Optional[ProjectDoc] = None,
                    csv_columns: Optional[List[Any]] = None, file: Any = None,
                    file_sha256: str = "", table: Any = None,
                    shown: Any = None, columns: Tuple[str, ...] = (),
                    origin: Optional[Tuple[Any, bool]] = None
                    ) -> "tuple[Project, List[str]]":
        """The new project, and the handles closed to make room for it."""
        project = self.new_project(
            name, kind, sha256, log, profile, source_key, config=config,
            doc=doc, csv_columns=csv_columns, file=file,
            file_sha256=file_sha256, table=table, shown=shown,
            columns=columns, origin=origin)
        return project, self.keep(project)

    @staticmethod
    def new_project(name: str, kind: str, sha256: str, log, profile,
                    source_key: str = "", *, config: Mapping[str, Any],
                    doc: Optional[ProjectDoc] = None,
                    csv_columns: Optional[List[Any]] = None, file: Any = None,
                    file_sha256: str = "", table: Any = None,
                    shown: Any = None, columns: Tuple[str, ...] = (),
                    origin: Optional[Tuple[Any, bool]] = None) -> Project:
        """A project that is not open yet (``keep``), so that what is said of
        it can be computed first."""
        # The first 16 digits, as the web app writes and compares them.
        ref = LogRef(source="upload", name=name, kind=kind,
                     sha256=sha256[:16], csv_columns=csv_columns)
        if doc is None:
            doc = ProjectDoc(log=ref)
        doc.log, doc.config = ref, dict(config)
        # Opaque: a closed project is named in later answers.
        return Project(f"p-{uuid.uuid4().hex[:8]}", doc, log, profile, sha256,
                       source_key, file, file_sha256, table, shown, columns,
                       origin)

    def keep(self, project: Project) -> List[str]:
        """Open it. Gives the handles closed to make room for it."""
        with self._lock:
            self._projects[project.id] = project
            closed = self._close_some()
            if len(self._projects) > self._max_projects:
                self._spared.add(project.id)
            return closed

    def project(self, project_id: str) -> Project:
        with self._lock:
            try:
                self._projects.move_to_end(project_id)
                self._spared.discard(project_id)
                project = self._projects[project_id]
            except KeyError:
                raise NotFound(
                    f"No open project {project_id[:80]!r}"
                    f"{self._why(project_id)}. Open its log "
                    f"with open_log and use the handle it returns.") from None
        if project.log is None:
            try:
                self.wake(project)
            except NotFound:
                with self._lock:
                    del self._projects[project_id]
                    self._gone(project_id, "its log is not the same any more")
                raise
        return project

    def _why(self, handle: str) -> str:
        return f": {self.gone[handle]}" if handle in self.gone else ""

    # -- results ----------------------------------------------------------
    def add_result(self, **values) -> Result:
        with self._lock:
            result = Result(id=f"r-{uuid.uuid4().hex[:8]}", **values)
            self._results[result.id] = result
            self._drop_some()
            if len(self._results) > self._max_results:
                self._spared.add(result.id)
            return result

    def vocabularies(self) -> List[Any]:
        """What was done to the names of each open log."""
        with self._lock:
            return [p.shown for p in self._projects.values() if p.shown]

    def result(self, result_id: str) -> Result:
        with self._lock:
            try:
                self._results.move_to_end(result_id)
                self._spared.discard(result_id)
                return self._results[result_id]
            except KeyError:
                if result_id in self.gone:
                    raise NotFound(
                        f"No result {result_id[:80]!r} any more"
                        f"{self._why(result_id)}. Compute it again on its "
                        f"project, with the same settings.") from None
                raise NotFound(
                    f"No result {result_id[:80]!r}: it never existed, the "
                    f"server restarted, or newer results replaced it. "
                    f"Compute it again on its project.") from None

    def revision_now(self, project_id: str) -> Optional[int]:
        """The project's present revision; None once it is closed."""
        with self._lock:
            p = self._projects.get(project_id)
            return p.revision if p else None


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
