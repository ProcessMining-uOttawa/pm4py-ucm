"""A local MCP server: an AI assistant asks, the library computes (#164).

``pm4py-ucm-mcp --workdir FOLDER`` serves the tools over standard input and
output (``docs/mcp_server.md``). Needs the extra ``pm4py-ucm[mcp]`` and
Python 3.11 or later; nothing else in the package imports this subpackage.

* :mod:`.cli` — the command and its checks;
* :mod:`.policy` — the folders it may read and write;
* :mod:`.store` — open projects and the results computed from them;
* :mod:`.answers` — what each tool returns;
* :mod:`.server` — the tools.
"""
