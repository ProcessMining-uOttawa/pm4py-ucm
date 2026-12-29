"""The ``pm4py-ucm-mcp`` command.

Checks what the server needs *before* importing it, so that a missing extra
gives a sentence and not a traceback in the assistant's log. Imports nothing
of the MCP SDK itself.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import re
import sys
from typing import Callable, List, Optional

from .limits import LEAST_MB, PRESETS, SECONDS, Limits
from .policy import (
    ANALYSE, EXPORT, EXPORT_LOG, LEVELS, MAX_LOG_BYTES, Policy, PolicyError)

NOTICE = (
    "pm4py-ucm-mcp: logs are read and computed on this machine, but what the "
    "tools answer goes to your assistant's model provider. So can any file "
    "that it may write, if your assistant is allowed to read files. Case ids "
    "are left out of the answers. The names of performers, roles, attributes "
    "of the cases, activity labels and file names are not, and can name "
    "someone: --protected replaces them. That does not make a log anonymous.")
#: What is said at the start of what may be written.
WRITES = {
    ANALYSE: "It writes no file: --allow export lets it write those you ask "
             "for.",
    EXPORT: "It may write files, but none that contains the log.",
    EXPORT_LOG: "It may write files, and one of them can contain the log."}

#: The SDK versions the server runs on, as in the ``[mcp]`` extra.
SDK_MIN, SDK_BELOW = (2, 4), (3,)


def missing_requirement() -> Optional[str]:
    """What stops the server from running here, in one sentence, or None."""
    absent = [m for m in ("mcp", "pm4py")
              if importlib.util.find_spec(m) is None]
    if absent:
        return (f"missing package{'s' if len(absent) > 1 else ''}: "
                f"{', '.join(absent)}. Install them with: "
                f'pip install "pm4py-ucm[mcp]"')
    found = importlib.metadata.version("mcp")
    parts = tuple(int(n) for n in re.findall(r"\d+", found)[:2])
    if not SDK_MIN <= parts < SDK_BELOW:
        return (f"the MCP SDK installed is {found}, and this server needs "
                f"2.4 or later, below 3. Install it with: "
                f'pip install "mcp>=2.4,<3"')
    return None


def _seconds(text: str) -> "tuple[str, float]":
    what, _, seconds = text.partition("=")
    try:
        if what in SECONDS and 0 <= float(seconds) < float("inf"):
            return what, float(seconds)
    except ValueError:
        pass
    raise argparse.ArgumentTypeError(
        f"write WHAT=SECONDS, with WHAT one of {', '.join(SECONDS)}")


def _count(least: int) -> Callable[[str], int]:
    def number(text: str) -> int:
        if text.isdecimal() and int(text) >= least:
            return int(text)
        raise argparse.ArgumentTypeError(f"a number, {least} or more")
    return number


def limits_of(args: argparse.Namespace) -> Limits:
    """The limits asked for: each option goes before the preset."""
    return Limits().with_(**PRESETS.get(args.preset, {})).with_(
        seconds=dict(args.time_limit) or None, memory_mb=args.max_memory_mb,
        waiting=args.max_waiting)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pm4py-ucm-mcp",
        description="Serve PM4Py-UCM to an AI assistant over standard input "
                    "and output (Model Context Protocol). Experimental: the "
                    "tools may still change. " + NOTICE)
    p.add_argument(
        "--workdir", required=True,
        help="the folder logs are read from, and files written to if they "
             "are allowed. It must exist.")
    p.add_argument(
        "--allow", choices=LEVELS, default=ANALYSE,
        help="what may be written. analyse (the default): no file; pictures "
             "are shown in the chat. export: also the files you ask for, such "
             "as models, pictures, programs and settings. export-log: also a "
             "file that contains the log. The assistant cannot change it.")
    p.add_argument(
        "--write-to", metavar="FOLDER",
        help="write files here and not in the working folder. It must exist. "
             "It is not one more folder to read from: name it in --read too "
             "for that.")
    p.add_argument(
        "--read", action="append", default=[], metavar="FOLDER",
        help="another folder logs may be read from (repeatable)")
    p.add_argument(
        "--max-log-mb", type=int, default=MAX_LOG_BYTES // 1024 ** 2,
        metavar="MB",
        help="the largest log to open, once decompressed (default: "
             "%(default)s). It takes several times that in memory.")
    p.add_argument(
        "--max-memory-mb", type=_count(LEAST_MB), metavar="MB",
        help="the memory for the server and all it starts (default: half of "
             "this machine's). On Windows the system enforces it; elsewhere "
             "the server measures, and ends what takes more.")
    p.add_argument(
        "--time-limit", action="append", default=[], type=_seconds,
        metavar="WHAT=SECONDS",
        help="the longest that a job may spend on one kind of work "
             "(repeatable; 0 is no limit). The defaults: "
             + ", ".join(f"{k}={v:g}" for k, v in SECONDS.items()) + ".")
    p.add_argument(
        "--max-waiting", type=_count(0), metavar="N",
        help=f"jobs that may wait for their turn (default: "
             f"{Limits.waiting}). One more is refused.")
    p.add_argument(
        "--preset", choices=sorted(PRESETS),
        help="limits for a kind of machine. 16gb: a laptop with 16 GB of "
             "memory, also used by a local language model.")
    p.add_argument(
        "--show-performers", action="store_true",
        help="no longer needed: performers are named, unless --protected is "
             "given.")
    p.add_argument(
        "--protected", action="store_true",
        help="replace case ids, performers, roles and the attributes of "
             "every log by pseudonyms before anything is computed, and every "
             "activity and column that --names does not approve by a number. "
             "The assistant cannot turn it off.")
    p.add_argument(
        "--names", metavar="FILE",
        help="a table (CSV) of the names of activities and columns that may "
             "be shown, and under which name. Keep it out of the folders "
             "above. Make one to fill in with --list-names.")
    p.add_argument(
        "--list-names", nargs=2, metavar=("LOG", "FILE"),
        help="do not start the server: write to a new FILE the names of "
             "activities and columns of LOG, those to look at first, to be "
             "approved for --names.")
    return p


def list_names(policy: Policy, log: str, target: str) -> int:
    """Write the names of ``log`` to a new file, for its owner to approve."""
    from pathlib import Path

    from ..util.approved_names import names_to_review, template
    from . import logs
    try:
        file = policy.input_file(log)
        got = logs.read(file.name, file.read_bytes(), policy.max_log_bytes)
        rows = names_to_review(got.log)
        with open(Path(target).expanduser(), "xb") as out:
            out.write(template(rows))
    except (logs.ReadError, PolicyError) as exc:
        print(f"pm4py-ucm-mcp: {exc}", file=sys.stderr)
        return 2
    except FileExistsError:
        print("pm4py-ucm-mcp: the file to write already exists; nothing was "
              "changed.", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"pm4py-ucm-mcp: the file could not be written "
              f"({type(exc).__name__}).", file=sys.stderr)
        return 2
    look = sum(bool(r["look_at"]) for r in rows)
    print(f"{len(rows)} names to approve, {look} to look at first. Write in "
          f"new_name the name to show, or the same name to approve it as it "
          f"is. An empty new_name is not approved. Then start the server "
          f"with --names and this file.", file=sys.stderr)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = parser().parse_args(argv)
    problem = missing_requirement()
    if problem:
        print(f"pm4py-ucm-mcp: {problem}", file=sys.stderr)
        return 2
    try:
        policy = Policy.create(args.workdir, args.read,
                               args.max_log_mb * 1024 ** 2,
                               protected=args.protected, allow=args.allow,
                               write_to=args.write_to, names=args.names)
        if args.list_names:
            return list_names(policy, *args.list_names)
    except PolicyError as exc:
        print(f"pm4py-ucm-mcp: {exc}", file=sys.stderr)
        return 2
    # Standard output carries the protocol. The SDK points its descriptor at
    # standard error while it serves, but text a library printed can sit in
    # Python's buffer until the descriptor is given back, and then reach the
    # client as a broken message. Line by line, nothing is left to flush.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    from .server import build_server

    print(NOTICE, WRITES[policy.allow], file=sys.stderr)
    build_server(policy, limits=limits_of(args), separate=True).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
