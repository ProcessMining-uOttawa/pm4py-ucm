"""What the server may read and write, fixed when it starts.

These are options of the command, never arguments of a tool: neither the
assistant, nor a project, nor a text inside a log can widen them. The check is
made here, where files are created, so that no tool can go around it.
"""
from __future__ import annotations

import errno
import os
import re
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple, Union

from ..util.approved_names import NamesError, NamesFile, read_names

#: The most a log may take once decompressed, unless the command says
#: otherwise. In memory it takes several times that.
MAX_LOG_BYTES = 1024 ** 3


#: What may be written, from the least to the most: nothing; the files that
#: are asked for; also a file that contains the log.
ANALYSE, EXPORT, EXPORT_LOG = LEVELS = ("analyse", "export", "export-log")


class PolicyError(ValueError):
    """A path outside the allowed folders, an unusable folder, or a file that
    this server may not write."""


def _nobody(*said: Any) -> None:
    pass


#: Told of each private folder and file, before it is made and again with its
#: identity. The process that computes sets it (``worker.py``), so that the
#: server can remove them if that process is ended.
tell: Callable[..., None] = _nobody


def _identity(what: Any, within: Optional[int] = None) -> Tuple[int, int]:
    """What a path (not followed if it is a link), or an open file, is."""
    found = os.fstat(what) if isinstance(what, int) else os.stat(
        what, dir_fd=within, follow_symlinks=False)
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
    #: The names that may be shown (``--names``), and the file they came from,
    #: which no tool reads.
    names: Optional[NamesFile] = None
    names_file: Optional[Path] = None

    @classmethod
    def create(cls, workdir, read: Iterable = (),
               max_log_bytes: int = MAX_LOG_BYTES, *,
               protected: bool = False, allow: str = ANALYSE,
               write_to: Union[str, Path, None] = None,
               names: Union[str, Path, None] = None) -> "Policy":
        """The policy for these folders, resolved; they must exist."""
        if allow not in LEVELS:
            raise PolicyError(f"what to allow is one of {', '.join(LEVELS)}")
        work = _folder(workdir, "working folder")
        output = work if write_to is None else _folder(
            write_to, "folder to write to")
        table, file = None, None
        if names is not None:
            try:
                file = Path(names).expanduser().resolve(strict=True)
                table = read_names(file.read_bytes())
            except OSError:
                raise PolicyError("the names file cannot be read") from None
            except NamesError as exc:
                raise PolicyError(str(exc)) from None
        return cls(work, tuple(_folder(r, "folder to read") for r in read),
                   max_log_bytes, protected, allow, output, _identity(output),
                   table, file)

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

    def told(self, path: Union[str, Path]) -> str:
        """A path written to, as an answer gives it. A protected server names
        no folder of the machine, which can hold the name of its user."""
        if not self.protected:
            return str(path)
        return Path(path).relative_to(self.output).as_posix()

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
                if inside and resolved.is_file() and not (
                        self.names_file is not None
                        and resolved.samefile(self.names_file)):
                    return resolved
            except (OSError, ValueError):   # unreadable, or not a path
                continue
        raise PolicyError(
            "No such file in the folders this server may read. Give the name "
            "of a file in its working folder; the user can add a folder with "
            "--read when starting the server.")


MOVED = ("Nothing was written: the folder to write to is not the one this "
         "server started with. The user can check it, and restart the server.")
MOVED_LATE = ("The files were written, but the folder that holds them was moved "
              "or replaced meanwhile: this server cannot say where they are.")
UNSURE = ("Files were written to {path}, but the check that follows failed: they "
          "may be complete. The user can look at them before asking again.")
CHANGED = ("Files were written to {path}, but another program changed or "
           "removed some of them at the same time. The user can look at them.")
TOUCHED = ("Nothing was written: another program changed the files while they "
           "were being prepared. Try again.")


class _Folder:
    """A new folder, private until it is complete. Its files are written
    under a name that nobody knows, and the whole folder then takes its final
    name, unless something has that name.

    What is removed after a failure is only what is still private and still
    the very file written here. A program that runs with the same rights as
    the server can always move or change its files. The checks find what was
    changed before them, and no more."""

    def __init__(self, policy: Policy) -> None:
        self.policy = policy
        self.name = f".ucm-{secrets.token_hex(6)}"
        self.published = False
        self.ours: Dict[str, Tuple[int, int]] = {}
        self._data: Dict[str, bytes] = {}
        try:
            if _identity(policy.output) != policy.output_id:
                raise PolicyError(MOVED)
            tell("folder", self.name, None)
            self._make()
            tell("folder", self.name, self._itself())
            self._check(MOVED)
        except BaseException as exc:
            self.discard()
            # Gone, or a link: it can have the number of the folder that was
            # there, and is then found out only when it is opened.
            if isinstance(exc, OSError) and exc.errno in (
                    errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
                raise PolicyError(MOVED) from None
            raise

    @property
    def path(self) -> Path:
        return self.policy.output / self.name

    def write(self, name: str, data: bytes) -> None:
        if Path(name).name != name:
            raise ValueError("a file name, without a folder")
        self._check(MOVED)
        tell("file", name, None)
        with os.fdopen(self._create(name), "wb") as fh:
            self.ours[name] = _identity(fh.fileno())
            tell("file", name, self.ours[name])
            self._data[name] = data
            self._before(fh.fileno(), name)
            fh.write(data)

    def publish(self, stem: str, commit: Callable[[], None] = _nobody) -> None:
        """Give the folder its name: ``stem``, or the next one free.
        ``commit`` is called just before, and can still refuse."""
        for n in range(1, 1000):
            name = stem if n == 1 else f"{stem}-{n}"
            # Passed over without reading the files again; that a name is
            # free is only sure once it is taken.
            if os.path.lexists(self.policy.output / name):
                continue
            self._check(MOVED)
            if self._found() != self.ours or not all(
                    self._holds(f, data) for f, data in self._data.items()):
                raise PolicyError(TOUCHED)
            commit()
            if not self._rename(name):
                continue
            # The files are public from here on: nothing is taken back, and
            # what goes wrong is told with their place.
            self.name, self.published = name, True
            tell("published", name)
            try:
                self._share()
                self._check(MOVED_LATE)
                if self._found() != self.ours:
                    raise PolicyError(CHANGED.format(
                        path=self.policy.told(self.path)))
            except OSError as exc:
                raise PolicyError(UNSURE.format(
                    path=self.policy.told(self.path))) from exc
            return
        raise PolicyError(f"Nothing was written: there are too many folders "
                          f"named {stem} in the folder to write to.")

    def _holds(self, name: str, data: bytes) -> bool:
        """Whether a file still has the contents it was given."""
        with os.fdopen(self._open(name), "rb") as fh:
            at, size = 0, 1 << 20
            while at < len(data):
                if fh.read(size) != data[at:at + size]:
                    return False
                at += size
            return not fh.read(1)

    def discard(self) -> bool:
        """Remove what is still private, and say whether nothing is left."""
        if self.published:
            self.close()
            return True
        try:
            for name, which in self.ours.items():
                if self._found().get(name) == which:
                    self._unlink(name)
        except OSError:
            pass
        try:
            gone = self._remove()       # only an empty folder can be removed
            if gone:
                tell("gone", self.name)
            return gone
        except OSError:
            return False
        finally:
            self.close()

    # What the two kinds of systems do in their own way.
    def _make(self) -> None: raise NotImplementedError
    def _itself(self) -> Tuple[int, int]: raise NotImplementedError
    def _open_again(self) -> None: raise NotImplementedError
    def _check(self, message: str) -> None: raise NotImplementedError
    def _create(self, name: str) -> int: raise NotImplementedError
    def _open(self, name: str) -> int: raise NotImplementedError
    def _before(self, fd: int, name: str) -> None: pass
    def _found(self) -> Dict[str, Tuple[int, int]]: raise NotImplementedError
    def _rename(self, name: str) -> bool: raise NotImplementedError
    def _share(self) -> None: pass
    def _unlink(self, name: str) -> None: raise NotImplementedError
    def _remove(self) -> bool: raise NotImplementedError
    def close(self) -> None: raise NotImplementedError


_NEW = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)

if sys.platform == "win32":
    import ctypes
    import msvcrt
    import time
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateFileW.restype = wintypes.HANDLE
    _k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.GetFinalPathNameByHandleW.argtypes = [
        wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    _k32.SetFileInformationByHandle.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]

    class _Rename(ctypes.Structure):
        _fields_ = [("replace", wintypes.DWORD), ("root", wintypes.HANDLE),
                    ("length", wintypes.DWORD), ("name", wintypes.WCHAR * 1)]

    def _hold(folder: Path) -> Any:
        """Open ``folder`` itself, not what a link leads to, without sharing
        its deletion: neither it nor a folder above it can then be renamed or
        removed, except through this handle."""
        handle = _k32.CreateFileW(
            str(folder), 0x1 | 0x10000,     # to list it and to rename it
            0x1 | 0x2, None,                # share reading and writing
            3,                              # OPEN_EXISTING
            0x02000000 | 0x00200000, None)  # a folder; not through a link
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def _where(handle: Any) -> str:
        """The real path of what is open, links and junctions followed."""
        room = ctypes.create_unicode_buffer(32768)
        n = _k32.GetFinalPathNameByHandleW(handle, room, len(room), 0)
        if not n or n >= len(room):
            raise ctypes.WinError(ctypes.get_last_error())
        path = room.value
        if path.startswith("\\\\?\\UNC\\"):
            path = "\\\\" + path[8:]
        return os.path.normcase(path.removeprefix("\\\\?\\"))

    class NewFolder(_Folder):
        """On Windows, the folder is held open, and each file says where it
        really is before anything is written in it."""
        _handle: Any = None
        _made = False

        def _make(self) -> None:
            os.mkdir(self.path)
            self._made = True
            self._handle = _hold(self.path)

        def _itself(self) -> Tuple[int, int]:
            return _identity(self.path)     # it is held: nothing replaced it

        def _open_again(self) -> None:
            self._handle = _hold(self.path)
            self._made = True

        def _check(self, message: str) -> None:
            if (_where(self._handle) != os.path.normcase(self.path)
                    or _identity(self.policy.output)
                    != self.policy.output_id):
                raise PolicyError(message)

        def _create(self, name: str) -> int:
            return os.open(self.path / name, _NEW, 0o666)

        def _open(self, name: str) -> int:
            return os.open(self.path / name, os.O_RDONLY | os.O_BINARY)

        def _before(self, fd: int, name: str) -> None:
            if _where(msvcrt.get_osfhandle(fd)) != os.path.normcase(
                    self.path / name):
                raise PolicyError(MOVED)

        def _found(self) -> Dict[str, Tuple[int, int]]:
            return {n: _identity(self.path / n)
                    for n in os.listdir(self.path)} if self._made else {}

        def _rename(self, name: str) -> bool:
            target = str(self.policy.output / name)
            text = target.encode("utf-16-le")
            at = _Rename.name.offset
            info = ctypes.create_string_buffer(at + len(text) + 2)
            head = _Rename.from_buffer(info)
            head.replace, head.root, head.length = 0, None, len(text)
            ctypes.memmove(ctypes.addressof(info) + at, text, len(text))
            for attempt in range(30):
                if _k32.SetFileInformationByHandle(      # 3: FileRenameInfo
                        self._handle, 3, info, len(info)):
                    return True
                error = ctypes.get_last_error()
                if error in (80, 183) or os.path.lexists(target):
                    return False
                if error not in (5, 32):
                    break
                time.sleep(0.1)     # a virus scanner reads the files
            raise ctypes.WinError(error)

        def _unlink(self, name: str) -> None:
            os.unlink(self.path / name)

        def _remove(self) -> bool:
            self.close()
            if self._made:
                os.rmdir(self.path)
            return True

        def close(self) -> None:
            if self._handle is not None:
                _k32.CloseHandle(self._handle)
            self._handle = None
else:
    class NewFolder(_Folder):
        """Linux and macOS reach the files from the open folder, whatever its
        path leads to by then. Other users cannot enter it before the end."""
        _root: Optional[int] = None
        _fd: Optional[int] = None
        _made = False
        _mode = 0o700

        def _make(self) -> None:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            self._root = os.open(self.policy.output, flags)
            if _identity(self._root) != self.policy.output_id:
                raise PolicyError(MOVED)
            os.mkdir(self.name, 0o700, dir_fd=self._root)
            self._made = True
            self._fd = os.open(self.name, flags, dir_fd=self._root)

        def _itself(self) -> Tuple[int, int]:
            return _identity(self._fd)

        def _open_again(self) -> None:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            self._root = os.open(self.policy.output, flags)
            self._fd = os.open(self.name, flags, dir_fd=self._root)
            self._made = True

        def _check(self, message: str) -> None:
            try:
                here = (_identity(self.policy.output) == self.policy.output_id
                        and _identity(self.name, self._root)
                        == _identity(self._fd))
            except FileNotFoundError:
                here = False
            if not here:
                raise PolicyError(message)

        def _create(self, name: str) -> int:
            return os.open(name, _NEW, 0o666, dir_fd=self._fd)

        def _open(self, name: str) -> int:
            return os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=self._fd)

        def _found(self) -> Dict[str, Tuple[int, int]]:
            return {} if self._fd is None else {
                n: _identity(n, self._fd) for n in os.listdir(self._fd)}

        def _rename(self, name: str) -> bool:
            # A folder can take the place of an empty one only: this one is
            # made here, and whoever puts something in it keeps it.
            try:
                os.mkdir(name, dir_fd=self._root)
            except FileExistsError:
                return False
            try:
                self._mode = os.stat(name, dir_fd=self._root,
                                     follow_symlinks=False).st_mode & 0o777
                os.rename(self.name, name, src_dir_fd=self._root,
                          dst_dir_fd=self._root)
            except OSError as exc:
                if exc.errno in (errno.ENOTEMPTY, errno.EEXIST,
                                 errno.ENOTDIR):
                    return False
                try:
                    os.rmdir(name, dir_fd=self._root)
                except OSError:
                    pass
                raise
            return True

        def _share(self) -> None:
            """The rights of any new folder, once it is complete. If they are
            refused, it stays closed to other users."""
            assert self._fd is not None
            try:
                os.fchmod(self._fd, self._mode)
            except OSError:
                pass

        def _unlink(self, name: str) -> None:
            os.unlink(name, dir_fd=self._fd)

        def _remove(self) -> bool:
            if self._made:
                # If it was moved, what has its name now is not ours.
                if self._fd is not None and _identity(
                        self.name, self._root) != _identity(self._fd):
                    return False
                os.rmdir(self.name, dir_fd=self._root)
            return True

        def close(self) -> None:
            held, self._fd, self._root = (self._fd, self._root), None, None
            for fd in held:
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        # Nothing is written through these two: a failure
                        # says nothing about the files, already checked.
                        pass


def write_folder(policy: Policy, name: str, files: Dict[str, bytes],
                 *, holds_log: bool = False,
                 commit: Callable[[], None] = _nobody
                 ) -> Tuple[Path, List[Path]]:
    """Write ``files`` into a new folder: all of them, or nothing.
    ``holds_log``: one of them contains the log. ``commit``: called when they
    are ready, just before they are shown."""
    policy.check(EXPORT_LOG if holds_log else EXPORT)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-") or "result"
    folder = NewFolder(policy)
    try:
        for file, data in files.items():
            folder.write(file, data)
        folder.publish(stem, commit)
    except BaseException as exc:
        if not folder.discard() and isinstance(exc, (OSError, PolicyError)):
            raise PolicyError(
                f"The export failed, and an unfinished folder, {folder.name}, "
                f"could not be removed: another program moved it or put "
                f"something in it. The user can look at it and delete it."
                ) from exc
        raise
    folder.close()
    return folder.path, [folder.path / f for f in files]


#: What :func:`remove_private` found: it is gone; something is left; or it was
#: not there, so that it was never made, or has its final name.
REMOVED, LEFT, MISSING = "removed", "left", "missing"


def remove_private(policy: Policy, name: str, which: Optional[Tuple[int, int]],
                   files: Dict[str, Optional[Tuple[int, int]]]) -> str:
    """Remove the private folder of a process that was ended while it wrote,
    with ``files``: only if they are still the very ones that it made. One
    that was announced and not yet identified is removed if it is empty."""
    if not re.fullmatch(r"\.ucm-[0-9a-f]{12}", name):
        return LEFT
    folder = object.__new__(NewFolder)
    folder.policy, folder.name, folder.published = policy, name, False
    folder.ours, folder._data = {}, {}
    if not os.path.lexists(folder.path):
        return MISSING
    try:
        folder._open_again()
        if (which is not None and folder._itself() != which
                or _identity(policy.output) != policy.output_id):
            folder.close()
            return LEFT
        for file, there in folder._found().items():
            if file in files and (files[file] == there or (
                    files[file] is None
                    and os.stat(folder.path / file).st_size == 0)):
                folder.ours[file] = there
    except OSError:
        folder.close()
        return LEFT
    return REMOVED if folder.discard() else LEFT
