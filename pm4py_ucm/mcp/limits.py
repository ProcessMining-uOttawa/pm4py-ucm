"""How long the server may compute, how much it may hold, and how much may
wait (``docs/mcp_server.md`` §8). Fixed when it starts, as the policy is."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Mapping, Optional

MB = 1024 ** 2

#: Seconds that a job may spend on each kind of work, all its steps of that
#: kind together; 0 is no limit. The time in the queue does not count.
SECONDS: Dict[str, float] = {
    "read": 600,        # opening and decompressing a log or a project
    "mine": 1800,
    "replay": 1800,     # replaying the cases, running the scenarios
    "draw": 300,        # Graphviz included
    "write": 120,
    "analyse": 900,     # everything else
}

#: The kind of work, by the first word of what a job says it does.
_KIND = {"reading": "read", "mining": "mine", "replaying": "replay",
         "running": "replay", "drawing": "draw", "writing": "write",
         "saving": "write"}

#: What the server itself takes, and a loaded process that waits.
SERVER_MB, SPARE_MB = 100, 250
#: Less than this does not even load the libraries and a small log.
LEAST_MB = 1024


def kind_of(message: str) -> str:
    return _KIND.get(message.split(" ", 1)[0], "analyse")


def physical_memory() -> Optional[int]:
    """The memory of this machine, in bytes; None if it does not say."""
    if sys.platform == "win32":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)
                        ] + [(n, ctypes.c_ulonglong) for n in (
                            "total", "free", "page", "page_free", "virtual",
                            "virtual_free", "extended")]
        status = Status(size=ctypes.sizeof(Status))
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.total)
        return None
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (OSError, ValueError):
        return None


def _half() -> int:
    total = physical_memory()
    return max(LEAST_MB, (total or 8192 * MB) // 2 // MB)


@dataclass(frozen=True)
class Limits:
    seconds: Mapping[str, float] = field(default_factory=lambda: dict(SECONDS))
    #: For the server, the process that computes and what that one starts.
    memory_mb: int = field(default_factory=_half)
    #: Jobs that may wait for their turn.
    waiting: int = 8
    #: Logs and results kept.
    projects: int = 5
    results: int = 20
    #: Whether a second process is loaded while a job is long, to take over
    #: at once if the first is ended.
    spare: bool = True

    @property
    def worker_bytes(self) -> int:
        """What the process that computes may take, with what it starts."""
        return (self.memory_mb - SERVER_MB
                - (SPARE_MB if self.spare else 0)) * MB

    @property
    def keep_bytes(self) -> int:
        """Above this, results are let go between two jobs, so that the next
        one has room."""
        return self.worker_bytes * 6 // 10

    def with_(self, **given: Any) -> "Limits":
        """These limits, but for what is given (None is not)."""
        given = {k: v for k, v in given.items() if v is not None}
        if "seconds" in given:
            given["seconds"] = {**self.seconds, **given["seconds"]}
        return replace(self, **given)


#: Named sets of limits, for ``--preset``.
PRESETS: Dict[str, Dict[str, Any]] = {
    # Beside a language model that runs on the same machine.
    "16gb": {"memory_mb": 4096, "waiting": 4, "projects": 2, "results": 8,
             "spare": False},
}
