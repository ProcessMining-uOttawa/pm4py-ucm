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
from typing import List, Optional

from .policy import (
    ANALYSE, EXPORT, EXPORT_LOG, LEVELS, MAX_LOG_BYTES, Policy, PolicyError)

NOTICE = (
    "pm4py-ucm-mcp: logs are read and computed on this machine, but what the "
    "tools answer goes to your assistant's model provider. So can any file "
    "that it may write, if your assistant is allowed to read files. Case ids "
    "are left out of the answers. The names of performers, roles, attributes "
    "of the cases, activity labels and file names are not, and can name "
    "someone: --protected replaces the first three by pseudonyms.")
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
        "--show-performers", action="store_true",
        help="no longer needed: performers are named, unless --protected is "
             "given.")
    p.add_argument(
        "--protected", action="store_true",
        help="replace case ids, performers, roles and the attributes of "
             "every log by pseudonyms before anything is computed. The "
             "assistant cannot turn it off. Activity labels and file names "
             "stay.")
    return p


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
                               write_to=args.write_to)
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
    build_server(policy).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
