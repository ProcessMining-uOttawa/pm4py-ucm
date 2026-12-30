"""Opening a log file or a project file, without MCP.

What could not be read is said in a :class:`ReadError`, whose text is written
for the assistant and quotes nothing of the log but column names.
"""
from __future__ import annotations

import gzip
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field


class ReadError(ValueError):
    """A file that cannot be opened; the text may be shown."""


class Columns(BaseModel):
    """Which column of a table is what. Needed for CSV, Excel and Parquet
    when the names of the columns do not say it."""

    model_config = ConfigDict(extra="forbid")

    case: str = Field(description="Identifies the case.")
    activity: str
    timestamp: str = Field(description="When the event ended.")
    start: Optional[str] = Field(None, description="When it began.")
    role: Optional[str] = Field(None, description="The performer's role.")
    resource: Optional[str] = Field(
        None, description="The person or system that performed it.")
    day_first: bool = Field(
        False, description="Read 03/06/2024 as 3 June. Ask the user when the "
                           "dates can be read both ways.")
    sheet: str = Field("", description="Worksheet; the first by default.")


class NotAnObject(Columns):
    """What was given as ``columns`` when it is not an object."""

    words: List[str] = Field(default_factory=list)
    #: It looks like an object that cannot be read: it means something.
    damaged: bool = False


def object_of_columns(given: Any) -> Any:
    """What was given as ``columns``, or :class:`NotAnObject`. Small models
    send a list of names they made up, or the text of an object, and repeat
    it when it is refused: see :func:`may_ignore`."""
    damaged = False
    if isinstance(given, str):
        try:
            given = json.loads(given)
        except (ValueError, RecursionError):
            damaged = any(c in given for c in "{}:=")
            given = [w.strip(" \t\"'[]") for w in re.split(r"[,;\n]", given)]
    if given is None or isinstance(given, (dict, Columns)):
        return given
    items = given if isinstance(given, list) else [given]
    return NotAnObject.model_validate({
        "case": "", "activity": "", "timestamp": "",
        "words": [i for i in items if isinstance(i, str)],
        "damaged": damaged or any(
            isinstance(i, (dict, list)) for i in items)})


class FileRead(NamedTuple):
    log: Any
    name: str                 # of the log: inside a zip, that of the table
    kind: str
    data: bytes               # what a bundle carries and the hash is of
    csv_columns: Optional[List[Any]]
    table: Any                # data_quality.TableProfile, for a table
    #: ``approved_names.ShownNames`` once the log has its approved names.
    shown: Any = None
    #: The columns of the table, by their own names, when they are not shown.
    columns: Tuple[str, ...] = ()


def file_kind(name: str) -> str:
    """``"xes"``, ``"zip"`` or the kind of table; ReadError otherwise."""
    from ..project.tables import table_kind
    low = name.lower()
    if low.endswith((".xes", ".xes.gz")):
        return "xes"
    if low.endswith(".zip"):
        return "zip"
    kind = table_kind(low[:-3] if low.endswith(".gz") else low)
    if kind is None:
        raise ReadError(
            "Not a log this server reads: .xes, .csv, .xlsx or .parquet, as "
            "they are, in .gz (XES and CSV) or alone in a .zip.")
    return kind


def _too_large(limit: int) -> ReadError:
    return ReadError(f"The log is larger than {limit / 1024 ** 2:,.0f} MB "
                     f"once decompressed.")


def _unwrap(name: str, data: bytes, limit: int) -> Tuple[str, bytes, str]:
    """The table inside a ``.gz`` or ``.zip``, as the web app unwraps it;
    a XES log stays in its wrapper, which its reader opens."""
    kind = file_kind(name)
    if kind not in ("xes", "zip") and name.lower().endswith(".gz"):
        try:
            with gzip.open(io.BytesIO(data)) as fh:
                inside = fh.read(limit + 1)
        except (OSError, EOFError) as exc:
            raise ReadError("This .gz file is damaged.") from exc
        if len(inside) > limit:
            raise _too_large(limit)
        return name[:-3], inside, kind
    if kind == "zip":
        from ..project.tables import zip_table_member
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                real = [i for i in zf.infolist() if not i.is_dir()
                        and "__MACOSX" not in i.filename
                        and not i.filename.split("/")[-1].startswith("._")]
        except zipfile.BadZipFile as exc:
            raise ReadError("This .zip file is damaged.") from exc
        names = [i.filename.lower() for i in real]
        if not any(n.endswith((".xes", ".xes.gz")) for n in names):
            tables = [i for i in real if _is_table(i.filename)]
            if len(tables) > 1:
                raise ReadError("This .zip holds several tables. Extract the "
                                "one to analyse.")
            if tables:
                if tables[0].file_size > limit:
                    raise _too_large(limit)
                member = zip_table_member(data)
                if member is None:
                    raise ReadError("The table in this .zip cannot be read.")
                return member[0], member[1], file_kind(member[0])
    return name, data, kind


def _is_table(name: str) -> bool:
    from ..project.tables import table_kind
    return table_kind(name) is not None


# Nothing in quotes: a protected server takes that for a name of the log.
_HOW = ("Call open_log again with `columns`, an object with the fields case, "
        "activity and timestamp, each holding the name of a column as it is "
        "written here; ask the user if it is not clear.")


def _workbook_fits(data: bytes, limit: int) -> None:
    if zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if sum(i.file_size for i in zf.infolist()) > limit:
                raise _too_large(limit)


def may_ignore(given: NotAnObject, name: str, data: bytes, limit: int,
               shown: Optional[Callable[[List[str]], List[str]]]) -> None:
    """ReadError if ``given`` could mean something else than what the names
    in the table say, so that ignoring it would hide a mistake."""
    from ..project import tables as T
    name, data, kind = _unwrap(name, data, limit)
    if given.damaged:
        raise ReadError(
            "`columns` could not be read as an object, and no log was opened. "
            + ("Leave it out: a XES log names its own."
               if kind in ("xes", "zip") else _HOW + " Without it, open_log "
               "lists the columns if it cannot tell."))
    if kind in ("xes", "zip"):
        return
    try:
        if kind == "xlsx":
            import pandas as pd
            _workbook_fits(data, limit)
            with pd.ExcelFile(io.BytesIO(data)) as book:
                sheets = [str(s) for s in book.sheet_names]
            if len(sheets) > 1:
                raise ReadError(
                    "This workbook has several worksheets, and `columns` was "
                    "not an object that says which. " + _HOW + " Its field "
                    "sheet names the worksheet" + (
                        "." if shown else ": " + ", ".join(
                            s[:80] for s in sheets[:20]) + "."))
        names = [str(c) for c in T.read_table_bytes(data, kind, nrows=5)]
    except ReadError:
        raise
    except Exception:  # noqa: BLE001 - reading the log says what is wrong
        return
    chosen = set(_guess(data, kind, shown=shown or list))
    # Not the names that are hidden: the answer would tell that they exist.
    listed = shown(names) if shown else names
    said = {w.casefold() for w in given.words}
    if any(s.casefold() in said and c not in chosen
           for c, s in zip(names, listed)):
        raise ReadError(
            "`columns` was a list, which does not say which column is what, "
            "and it names others than those that would be used without it. "
            f"{_HOW} The columns are: "
            f"{', '.join(s[:80] for s in listed[:60])}.")


def _guess(data: bytes, kind: str, sheet: str = "",
           shown: Callable[[List[str]], List[str]] = list) -> List[Any]:
    """The columns by their usual names, or ReadError with what there is."""
    from ..project import tables as T
    names = [str(c) for c in
             T.read_table_bytes(data, kind, sheet, nrows=5).columns]
    found = {key: T.autopick_column(names, wanted, include_none=True,
                                    fallback_index=0, none="")
             for key, wanted, _optional in T.COLUMN_CANDIDATES}
    listed = ", ".join(n[:80] for n in shown(names)[:60])
    def shown_one(name: str) -> str:
        return dict(zip(names, shown(names)))[name]
    missing = [what for what, key in (
        ("case", "csv_case"), ("activity", "csv_activity"),
        ("timestamp", "csv_timestamp")) if not found[key]]
    if missing:
        raise ReadError(
            f"This table does not say by its column names which one is the "
            f"{' nor the '.join(missing)}. {_HOW} The columns are: {listed}.")
    competing = T.competing_columns(names)
    if competing:
        raise ReadError(
            "By their names, several columns could be " + ", and several ".join(
                f"the {what}: {' or '.join(shown_one(c)[:80] for c in competing[key])}"
                for what, key in (("case", "csv_case"),
                                  ("activity", "csv_activity"))
                if key in competing)
            + f". {_HOW} The columns are: {listed}.")
    if T.dayfirst_ambiguous(data, kind, sheet, found["csv_timestamp"]):
        raise ReadError(
            f"The dates of {shown_one(found['csv_timestamp'])!r} can be read day first "
            f"or month first. Ask the user which, then call open_log again "
            f"with `columns` and its day_first. The columns are: {listed}.")
    return T.mapping_tuple(
        found["csv_case"], found["csv_activity"], found["csv_timestamp"],
        found["csv_role"], found["csv_resource"],
        start_col=found["csv_start"])


def _given(columns: Columns) -> List[Any]:
    from ..project.tables import mapping_tuple
    return mapping_tuple(
        columns.case, columns.activity, columns.timestamp, columns.role or "",
        columns.resource or "", dayfirst=columns.day_first,
        start_col=columns.start or "", sheet=columns.sheet)


def read(name: str, data: bytes, limit: int, *,
         columns: Optional[Columns] = None,
         csv_columns: Optional[List[Any]] = None,
         shown: Optional[Callable[[List[str]], List[str]]] = None) -> FileRead:
    """The event log in ``data``, a file called ``name``. ``csv_columns`` is
    the mapping a project keeps. ``shown``: the names to give to the columns
    of a table, where they are listed and in ``columns``."""
    from ..project import tables as T
    from ..project.logs import AmbiguousLog, LogTooLarge, read_xes
    name, data, kind = _unwrap(name, data, limit)
    if kind in ("xes", "zip"):
        if columns is not None:
            raise ReadError("`columns` is for tables: a XES log names its "
                            "own.")
        try:
            log = read_xes(data, kind, limit, require_single=True)
            lacking = {"case:concept:name", "concept:name",
                      "time:timestamp"} - set(log.columns)
            if lacking:
                raise KeyError(*lacking)
            return FileRead(log, name, kind, data, None, None)
        except (AmbiguousLog, LogTooLarge) as exc:
            raise ReadError(str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - any parser error
            raise ReadError(
                f"This file could not be read as an XES log with case ids, "
                f"activities and timestamps ({type(exc).__name__}).") from exc
    if kind == "xlsx":
        _workbook_fits(data, limit)
    real: List[str] = []
    listed: List[str] = []
    try:
        if csv_columns is None:
            csv_columns = (_given(columns) if columns else
                           _guess(data, kind, shown=shown or list))
        real = [str(c) for c in T.read_table_bytes(
            data, kind, T.mapped_sheet(csv_columns), nrows=5).columns]
        listed = shown(real) if shown else real
        if shown and columns:       # given by the names that were shown
            back = dict(zip(listed, real))
            csv_columns = [back.get(c, c) if i in (0, 1, 2, 3, 4, 6) else c
                           for i, c in enumerate(csv_columns)]
        there = set(real)
        asked = zip(("case", "activity", "timestamp", "role", "resource",
                     "start"),
                    (*csv_columns[:5], T.mapped_start(csv_columns)))
        for what, c in asked:
            if c and c not in there:
                # The name a project keeps is not quoted: it can be anything.
                raise ReadError(
                    (f"There is no column {c!r}." if columns else
                     f"The column that the project reads as {what} is not in "
                     f"this table.") + " The columns are: "
                    f"{', '.join(sorted(listed)[:60])}.")
        profile: List[Any] = []
        log = T.read_event_log(data, kind, csv_columns, profile)
    except ReadError:
        raise
    except (ImportError, ValueError) as exc:
        # What a column holds is not quoted: it can name someone.
        said = getattr(exc, "unquoted", str(exc))
        if shown and _written_here(exc):    # it can name a column
            for old, new in sorted(zip(real, listed), key=lambda p: -len(p[0])):
                said = said.replace(repr(old), repr(new)).replace(
                    f"`{old}`", f"`{new}`")
        raise ReadError(said if _written_here(exc) else
                        f"This table could not be read "
                        f"({type(exc).__name__}).") from exc
    except Exception as exc:  # noqa: BLE001 - any parser error
        raise ReadError(f"This table could not be read "
                        f"({type(exc).__name__}).") from exc
    if not len(log):
        raise ReadError("No row of this table has a case, an activity and a "
                        "date. Check the columns.")
    return FileRead(log, name, kind, data, list(csv_columns), profile[0])


def _written_here(exc: BaseException) -> bool:
    """Whether the error was raised by this package's own code: another
    library's text could quote the log."""
    tb = exc.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    if tb is None:
        return False
    here = Path(__file__).resolve().parents[1]
    return Path(tb.tb_frame.f_code.co_filename).resolve().is_relative_to(here)


def columns_used(csv_columns: Optional[List[Any]]) -> Dict[str, str]:
    """The mapping of a table, readable."""
    if not csv_columns:
        return {}
    from ..project.tables import mapped_sheet, mapped_start
    names = dict(zip(("case", "activity", "timestamp", "role", "resource"),
                     csv_columns))
    names.update(start=mapped_start(csv_columns),
                 sheet=mapped_sheet(csv_columns),
                 day_first="yes" if len(csv_columns) > 5 and csv_columns[5]
                 else "")
    return {k: str(v) for k, v in names.items() if v}
