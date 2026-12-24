"""The ``pm4py-ucm-mcp`` command.

Checks what the server needs *before* importing it, so that a missing extra
or an old Python gives a sentence and not a traceback in the assistant's
log. Imports nothing of the MCP SDK itself.
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from typing import List, Optional

from .policy import Policy, PolicyError

#: The oldest Python the MCP SDK supports (the package itself runs on 3.10).
MIN_PYTHON = (3, 11)

NOTICE = (
    "pm4py-ucm-mcp: logs are read and computed on this machine, but what the "
    "tools answer goes to your assistant's model provider. So can any file "
    "exported to the working folder, if your assistant is allowed to read "
    "files.")


def missing_requirement() -> Optional[str]:
    """What stops the server from running here, in one sentence, or None."""
    if sys.version_info < MIN_PYTHON:
        return (f"the MCP server needs Python {MIN_PYTHON[0]}."
                f"{MIN_PYTHON[1]} or later (this is {sys.version_info[0]}."
                f"{sys.version_info[1]}); the rest of pm4py-ucm works here.")
    absent = [m for m in ("mcp", "pm4py")
              if importlib.util.find_spec(m) is None]
    if absent:
        return (f"missing package{'s' if len(absent) > 1 else ''}: "
                f"{', '.join(absent)}. Install them with: "
                f'pip install "pm4py-ucm[mcp]"')
    return None


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pm4py-ucm-mcp",
        description="Serve PM4Py-UCM to an AI assistant over standard input "
                    "and output (Model Context Protocol). " + NOTICE)
    p.add_argument(
        "--workdir", required=True,
        help="the only folder written to; logs are read from it too. It must "
             "exist.")
    p.add_argument(
        "--read", action="append", default=[], metavar="FOLDER",
        help="another folder logs may be read from (repeatable)")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = parser().parse_args(argv)
    problem = missing_requirement()
    if problem:
        print(f"pm4py-ucm-mcp: {problem}", file=sys.stderr)
        return 2
    try:
        policy = Policy.create(args.workdir, args.read)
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

    print(NOTICE, file=sys.stderr)
    build_server(policy).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
