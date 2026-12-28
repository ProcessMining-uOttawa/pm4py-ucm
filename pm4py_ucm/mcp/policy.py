"""What the server may read and write, fixed when it starts.

These are options of the command, never arguments of a tool: neither the
assistant, nor a project, nor a text inside a log can widen them. The check is
made here, where files are created, so that no tool can go around it.
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

#: The most a log may take once decompressed, unless the command says
#: otherwise. In memory it takes several times that.
MAX_LOG_BYTES = 1024 ** 3


#: What may be written, from the least to the most: nothing; the files that
#: are asked for; also a file that contains the log.
ANALYSE, EXPORT, EXPORT_LOG = LEVELS = ("analyse", "export", "export-log")


class PolicyError(ValueError):
    """A path outside the allowed folders, an unusable folder, or a file that
    this server may not write."""


def _identity(folder: Union[Path, int]) -> Tuple[int, int]:
    found = os.stat(folder)
    return found.st_dev, found.st_ino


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
    #: The privacy step is on for every log and cannot be turned off
    #: (``--protected``). Without it, performers have their names.
    protected: bool = False
    #: One of :data:`LEVELS` (``--allow``).
    allow: str = ANALYSE
    #: The only folder written to: the working folder, or ``--write-to``.
    output: Path = Path()
    #: Which folder that was when the server started.
    output_id: Tuple[int, int] = (0, 0)

    @classmethod
    def create(cls, workdir, read: Iterable = (),
               max_log_bytes: int = MAX_LOG_BYTES, *,
               protected: bool = False, allow: str = ANALYSE,
               write_to: Union[str, Path, None] = None) -> "Policy":
        """The policy for these folders, resolved; they must exist."""
        if allow not in LEVELS:
            raise PolicyError(f"what to allow is one of {', '.join(LEVELS)}")
        work = _folder(workdir, "working folder")
        output = work if write_to is None else _folder(
            write_to, "folder to write to")
        return cls(work, tuple(_folder(r, "folder to read") for r in read),
                   max_log_bytes, protected, allow, output, _identity(output))

    def allows(self, level: str) -> bool:
        return LEVELS.index(self.allow) >= LEVELS.index(level)

    def check(self, level: str) -> None:
        """Refuse what the user did not allow, and say how to allow it."""
        if self.allows(level):
            return
        if level == EXPORT_LOG and self.allows(EXPORT):
            raise PolicyError(
                "Nothing was written: this server may not write a file that "
                "contains the log. The user can allow it with --allow "
                "export-log, in the command that starts the server. A project "
                "can be saved without its log.")
        raise PolicyError(
            f"Nothing was written: this server may not write files. The user "
            f"can allow it with --allow {level}, in the command that starts "
            f"the server.")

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

    def new_folder(self, name: str) -> "NewFolder":
        """A folder of the output folder that did not exist before."""
        self.check(EXPORT)
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-") or "result"
        for n in range(1, 1000):
            try:
                return NewFolder(self, stem if n == 1 else f"{stem}-{n}")
            except FileExistsError:
                continue
        raise PolicyError(f"Too many folders named {stem} in the folder to "
                          f"write to.")


MOVED = ("Nothing was written: the folder to write to is not the one this "
         "server started with. The user can check it, and restart the server.")


class NewFolder:
    """A folder just made, held until it is closed, so that files go to this
    very folder even if another program puts a link in its place.

    Linux and macOS create the files relative to the open folder. Windows
    has no such call: there, an open folder can be neither renamed nor removed,
    and each file says where it really is before anything is written in it."""

    def __init__(self, policy: Policy, name: str) -> None:
        self.path = policy.output / name
        self._fd: Optional[int] = None
        self._handle: Any = None
        self._root: Optional[int] = None
        self._name = name
        try:
            if _identity(policy.output) != policy.output_id:
                raise PolicyError(MOVED)
            if sys.platform == "win32":
                os.mkdir(self.path)
                self._handle = _hold(self.path)
                return
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            self._root = os.open(policy.output, flags)
            if _identity(self._root) != policy.output_id:
                raise PolicyError(MOVED)
            os.mkdir(name, dir_fd=self._root)
            self._fd = os.open(name, flags, dir_fd=self._root)
        except FileExistsError:
            self.close()
            raise
        except FileNotFoundError:
            self.close()
            raise PolicyError(MOVED) from None
        except BaseException:
            self.close()
            raise

    def _at(self, name: str) -> Any:
        return self.path / name if self._fd is None else name

    def write(self, name: str, data: bytes) -> Path:
        """Write the file ``name``, complete or not at all, never over
        another, even one created at the last moment."""
        if Path(name).name != name:
            raise ValueError("a file name, without a folder")
        part = self._at(f"{name}.part")
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                     | getattr(os, "O_BINARY", 0), 0o666, dir_fd=self._fd)
        # From here, the part is ours to remove.
        try:
            with os.fdopen(fd, "wb") as fh:
                if self._fd is None and os.path.normcase(
                        _where(fh.fileno())) != os.path.normcase(part):
                    raise PolicyError(MOVED)
                fh.write(data)
            self._publish(part, self._at(name), data)
        except BaseException:
            self.remove(f"{name}.part")
            raise
        return self.path / name

    def _publish(self, part: Any, target: Any, data: bytes) -> None:
        """Give the finished file its name, unless the name is taken."""
        if self._fd is None:
            os.rename(part, target)     # Windows refuses a name that is taken
            return
        try:
            # Renaming would replace a file; a second name for it does not.
            os.link(part, target, src_dir_fd=self._fd, dst_dir_fd=self._fd,
                    follow_symlinks=False)
        except FileExistsError:
            raise
        except OSError:                 # a disk without such names
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666,
                         dir_fd=self._fd)
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
            except BaseException:
                os.unlink(target, dir_fd=self._fd)
                raise
        os.unlink(part, dir_fd=self._fd)

    def remove(self, name: str) -> None:
        try:
            os.unlink(self._at(name), dir_fd=self._fd)
        except OSError:
            pass

    def discard(self) -> None:
        """Remove the folder, only if it is empty: nobody else's file is
        lost."""
        root, self._root = self._root, None
        self.close()
        try:
            if root is None:
                os.rmdir(self.path)
            else:
                os.rmdir(self._name, dir_fd=root)
        except OSError:
            pass
        finally:
            if root is not None:
                os.close(root)

    def close(self) -> None:
        for fd in (self._fd, self._root):
            if fd is not None:
                os.close(fd)
        if self._handle is not None:
            _release(self._handle)
        self._fd = self._root = self._handle = None

    def __enter__(self) -> "NewFolder":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()


if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateFileW.restype = wintypes.HANDLE
    _k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.GetFinalPathNameByHandleW.argtypes = [
        wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]

    def _hold(folder: Path) -> Any:
        """Open ``folder`` itself, not what a link leads to, without sharing
        its deletion."""
        handle = _k32.CreateFileW(
            str(folder), 0x1,           # to list it: less would not hold it
            0x1 | 0x2, None,            # share reading and writing
            3,                          # OPEN_EXISTING
            0x02000000 | 0x00200000, None)  # a folder; not through a link
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def _release(handle: Any) -> None:
        _k32.CloseHandle(handle)

    def _where(fd: int) -> str:
        """The real path of an open file, links and junctions followed."""
        room = ctypes.create_unicode_buffer(32768)
        n = _k32.GetFinalPathNameByHandleW(
            msvcrt.get_osfhandle(fd), room, len(room), 0)
        if not n or n >= len(room):
            raise ctypes.WinError(ctypes.get_last_error())
        path = room.value
        if path.startswith("\\\\?\\UNC\\"):
            return "\\\\" + path[8:]
        return path.removeprefix("\\\\?\\")
else:
    def _hold(folder: Path) -> Any:
        raise NotImplementedError

    def _release(handle: Any) -> None:
        raise NotImplementedError

    def _where(fd: int) -> str:
        raise NotImplementedError


def write_folder(policy: Policy, name: str, files: Dict[str, bytes],
                 *, holds_log: bool = False) -> Tuple[Path, List[Path]]:
    """Write ``files`` into a new folder: all of them, or nothing.
    ``holds_log``: one of them contains the log."""
    policy.check(EXPORT_LOG if holds_log else EXPORT)
    with policy.new_folder(name) as folder:
        written: List[Path] = []
        try:
            for file, data in files.items():
                written.append(folder.write(file, data))
        except BaseException:
            for path in written:
                folder.remove(path.name)
            folder.discard()
            raise
        return folder.path, written
