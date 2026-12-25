"""The folders the server may read and write, fixed when it starts.

With what it may say of the people in a log. They are options of the command, never arguments of a tool: neither the
assistant nor a text inside a log can widen them.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple, Union

#: The most a log may take once decompressed, unless the command says
#: otherwise. In memory it takes several times that.
MAX_LOG_BYTES = 1024 ** 3


class PolicyError(ValueError):
    """A path outside the allowed folders, or an unusable folder."""


def _folder(path: Union[str, Path], what: str) -> Path:
    try:
        resolved = Path(path).expanduser().resolve(strict=True)
    except OSError:
        raise PolicyError(f"the {what} does not exist: {path}") from None
    if not resolved.is_dir():
        raise PolicyError(f"the {what} is not a folder: {path}")
    return resolved


@dataclass(frozen=True)
class Policy:
    workdir: Path
    read: Tuple[Path, ...] = ()
    max_log_bytes: int = MAX_LOG_BYTES
    #: Answers may name individual performers (``--show-performers``).
    show_performers: bool = False
    #: The privacy step is on for every log and cannot be turned off
    #: (``--protected``).
    protected: bool = False

    @classmethod
    def create(cls, workdir, read: Iterable = (),
               max_log_bytes: int = MAX_LOG_BYTES, *,
               show_performers: bool = False,
               protected: bool = False) -> "Policy":
        """The policy for these folders, resolved; they must exist."""
        return cls(_folder(workdir, "working folder"),
                   tuple(_folder(r, "folder to read") for r in read),
                   max_log_bytes, show_performers, protected)

    @property
    def roots(self) -> Tuple[Path, ...]:
        return (self.workdir,) + self.read

    def input_file(self, path: str) -> Path:
        """The existing file ``path`` names, if it is in an allowed folder.

        A relative path is looked up in the working folder, then in the
        others. Links and junctions are followed *before* the check, and a
        file outside gives the same message whether it exists or not. The
        message names no folder: a path can hold a person's name.
        """
        given = Path(path).expanduser()
        candidates = ([given] if given.is_absolute()
                      else [root / given for root in self.roots])
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
                inside = any(resolved.is_relative_to(r) for r in self.roots)
                if inside and resolved.is_file():
                    return resolved
            except (OSError, ValueError):   # unreadable, or not a path
                continue
        raise PolicyError(
            "No such file in the folders this server may read. Give the name "
            "of a file in its working folder; the user can add a folder with "
            "--read when starting the server.")

    def new_folder(self, name: str) -> Path:
        """A folder of the working folder that did not exist before."""
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-") or "result"
        for n in range(1, 1000):
            folder = self.workdir / (stem if n == 1 else f"{stem}-{n}")
            try:
                os.mkdir(folder)
            except FileExistsError:
                continue
            return folder
        raise PolicyError(f"Too many folders named {stem} in the working "
                          f"folder.")


def write_folder(policy: Policy, name: str,
                 files: Dict[str, bytes]) -> Tuple[Path, List[Path]]:
    """Write ``files`` into a new folder: all of them, or nothing."""
    folder = policy.new_folder(name)
    written: List[Path] = []
    try:
        for file, data in files.items():
            written.append(write_new(folder, file, data))
    except BaseException:
        for path in written:
            path.unlink(missing_ok=True)
        try:
            folder.rmdir()      # only if empty: nobody else's file is lost
        except OSError:
            pass
        raise
    return folder, written


def write_new(folder: Path, name: str, data: bytes) -> Path:
    """Write ``folder/name``, complete or not at all; never over a file.

    For a folder nobody else writes to, as :func:`write_folder` makes: on
    some systems a file created by another program between the check and the
    renaming would be replaced."""
    target = folder / name
    part = folder / f"{name}.part"
    # If exclusive creation fails, the existing part belongs to someone else.
    fh = open(part, "xb")
    try:
        with fh:
            fh.write(data)
        if target.exists():
            raise FileExistsError(str(target))
        os.rename(part, target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return target
