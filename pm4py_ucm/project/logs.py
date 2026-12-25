"""Reading an event log from the bytes of a file, whatever wrapper it came in.

XES here; tables (CSV, Excel, Parquet) are read by :mod:`~pm4py_ucm.project.
tables`. Shared by the web app (``web/ucm_app/logio.py``) and the MCP server.
"""
from __future__ import annotations

import gzip
import io
import tempfile
import zipfile
from pathlib import Path
from typing import Optional


class AmbiguousLog(ValueError):
    """A zip holding several logs, for a caller that wants no guess."""


class LogTooLarge(ValueError):
    """The log would inflate past the size the caller allows."""


def _too_large(max_bytes: int) -> LogTooLarge:
    return LogTooLarge(
        f"The log is larger than {max_bytes / 1024 ** 2:,.0f} MB once "
        f"decompressed.")


def extract_xes_from_zip(zip_bytes: bytes,
                         max_bytes: Optional[int] = None, *,
                         require_single: bool = False) -> bytes:
    """Pick a single .xes / .xes.gz entry, guarding against zip-slip.

    The first one, or with ``require_single`` the only one:
    :class:`AmbiguousLog` if there are several."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        chosen = None
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            parts = Path(name).parts
            if name.startswith("/") or ".." in parts:
                continue
            # Finder's zips carry a resource-fork twin of every file under
            # __MACOSX/._name — listed FIRST, and not XML. Skip them, or a
            # perfectly good Mac archive fails to parse.
            if "__MACOSX" in parts or Path(name).name.startswith("._"):
                continue
            low = name.lower()
            if low.endswith(".xes") or low.endswith(".xes.gz"):
                if chosen is not None:
                    raise AmbiguousLog(
                        "This zip holds several XES logs. Extract the one to "
                        "analyse and open it, or zip it alone.")
                chosen = info
                if not require_single:
                    break
        if chosen is not None:
            if max_bytes is not None and chosen.file_size > max_bytes:
                raise _too_large(max_bytes)
            return zf.read(chosen)
    raise ValueError(
        "No .xes / .xes.gz entry found in the uploaded zip archive."
    )


def plain_xes_bytes(log_bytes: bytes, log_kind: str = "",
                    max_bytes: Optional[int] = None, *,
                    require_single: bool = False) -> bytes:
    """The log as uncompressed XES XML, whatever wrapper it came in.

    A ``.zip`` is opened for its single XES entry; a gzip stream (a
    ``.xes.gz`` upload, or a ``.xes.gz`` entry inside the zip) is inflated.
    Detection is by magic bytes, not by name: :func:`read_xes` writes the
    result to a temp file called ``log.xes`` for pm4py, and pm4py picks its
    reader by that extension — so gzip bytes behind a ``.xes`` name reached
    the XML parser and died with a bare ``NoTopLevelLog``.

    With ``max_bytes``, a log that inflates past it raises
    :class:`LogTooLarge` without being inflated whole.
    """
    raw = log_bytes
    if log_kind == "zip" or (len(raw) >= 2 and raw[:2] == b"PK"):
        raw = extract_xes_from_zip(raw, max_bytes, require_single=require_single)
    if len(raw) >= 2 and raw[:2] == b"\x1f\x8b":
        if max_bytes is None:
            raw = gzip.decompress(raw)
        else:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
                raw = gz.read(max_bytes + 1)
    if max_bytes is not None and len(raw) > max_bytes:
        raise _too_large(max_bytes)
    return raw


def read_xes(log_bytes: bytes, log_kind: str = "",
             max_bytes: Optional[int] = None, *, require_single: bool = False):
    """The XES log in ``log_bytes`` (plain, gzip or zip) as pm4py reads it."""
    import pm4py

    xes_bytes = plain_xes_bytes(log_bytes, log_kind, max_bytes,
                                require_single=require_single)
    with tempfile.TemporaryDirectory() as td:
        xes_path = Path(td) / "log.xes"
        xes_path.write_bytes(xes_bytes)
        return pm4py.read_xes(str(xes_path))
