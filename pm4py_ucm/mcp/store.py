"""Open projects, and the results computed from them.

MCP has no session, so a tool returns a handle and later calls pass it back.
A **project** says how to compute (a log and its settings,
:class:`pm4py_ucm.project.schema.ProjectDoc`) and changes; each change is a
new revision. A **result** says what was computed, from which revision, and
never changes: an export made from it holds what the assistant described,
whatever happened to the project since.
"""
from __future__ import annotations

import hashlib
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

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
    log: Any                    # the event log, a DataFrame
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
                 max_results: int = MAX_RESULTS) -> None:
        self._projects: "OrderedDict[str, Project]" = OrderedDict()
        self._results: "OrderedDict[str, Result]" = OrderedDict()
        self._lock = threading.RLock()
        self._max_projects, self._max_results = max_projects, max_results
        #: Held by a tool while it computes: one computation at a time.
        self.computing = threading.Lock()

    # -- projects ---------------------------------------------------------
    def find_log(self, sha256: str, source_key: str = "") -> Optional[Project]:
        """The open project on this file, if its contents have not changed."""
        with self._lock:
            for p in self._projects.values():
                if (p.file_sha256 or p.sha256) == sha256 \
                        and p.source_key == source_key:
                    self._projects.move_to_end(p.id)
                    return p
        return None

    def add_project(self, name: str, kind: str, sha256: str, log, profile,
                    source_key: str = "", *, config: Mapping[str, Any],
                    doc: Optional[ProjectDoc] = None,
                    csv_columns: Optional[List[Any]] = None, file: Any = None,
                    file_sha256: str = "", table: Any = None,
                    shown: Any = None, columns: Tuple[str, ...] = ()
                    ) -> "tuple[Project, List[str]]":
        """The new project, and the handles closed to make room for it."""
        # The first 16 digits, as the web app writes and compares them.
        ref = LogRef(source="upload", name=name, kind=kind,
                     sha256=sha256[:16], csv_columns=csv_columns)
        if doc is None:
            doc = ProjectDoc(log=ref)
        doc.log, doc.config = ref, dict(config)
        with self._lock:
            # Opaque: a closed project is named in later answers.
            pid = f"p-{uuid.uuid4().hex[:8]}"
            project = Project(pid, doc, log, profile, sha256, source_key,
                              file, file_sha256, table, shown, columns)
            self._projects[pid] = project
            closed = []
            while len(self._projects) > self._max_projects:
                closed.append(self._projects.popitem(last=False)[0])
            return project, closed

    def project(self, project_id: str) -> Project:
        with self._lock:
            try:
                self._projects.move_to_end(project_id)
                return self._projects[project_id]
            except KeyError:
                raise NotFound(
                    f"No open project {project_id[:80]!r}. Open its log "
                    f"with open_log and use the handle it returns.") from None

    # -- results ----------------------------------------------------------
    def add_result(self, **values) -> Result:
        with self._lock:
            result = Result(id=f"r-{uuid.uuid4().hex[:8]}", **values)
            self._results[result.id] = result
            while len(self._results) > self._max_results:
                self._results.popitem(last=False)
            return result

    def vocabularies(self) -> List[Any]:
        """What was done to the names of each open log."""
        with self._lock:
            return [p.shown for p in self._projects.values() if p.shown]

    def result(self, result_id: str) -> Result:
        with self._lock:
            try:
                self._results.move_to_end(result_id)
                return self._results[result_id]
            except KeyError:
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
