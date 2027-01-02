"""What the server tells of its tools, kept short.

An assistant reads the list of the tools again at each of its steps, so that
each line of it is paid many times over. The arguments are checked against
the full models whatever is listed here.
"""
from __future__ import annotations

from copy import deepcopy
from inspect import cleandoc
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import Tool
from pydantic import ValidationError

from . import settings as S

#: Their values are data, and not schemas to go through.
_DATA = {"default", "enum", "const", "examples", "required"}
_NULL = {"type": "null"}


def shorter(schema: Any) -> Any:
    """``schema`` without what says nothing: the titles Pydantic makes from
    the names, and the null default of an argument that can be left out."""
    if isinstance(schema, list):
        return [shorter(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out: Dict[str, Any] = {}
    for key, value in schema.items():
        if key == "title" and isinstance(value, str):
            continue
        if key in ("properties", "$defs"):      # here a key is a name
            out[key] = {name: shorter(s) for name, s in value.items()}
        else:
            out[key] = value if key in _DATA else shorter(value)
    options = out.get("anyOf")
    if options and _NULL in options and out.get("default", 0) is None:
        rest = [o for o in options if o != _NULL]
        del out["default"]
        # Null is accepted: it is said in fewer words where that is possible.
        if len(rest) == 1 and isinstance(rest[0].get("type"), str):
            del out["anyOf"]
            out = {**rest[0], **out, "type": [rest[0]["type"], "null"]}
            if "enum" in out:
                out["enum"] = [*out["enum"], None]
    return out


def inlined(schema: Any, defs: Optional[Dict[str, Any]] = None) -> Any:
    """``schema`` with each definition written where it is used. LM Studio
    refuses every call that gives an argument described by a ``$ref``, with
    "Invalid URL" and before the server sees it. None of ours is recursive."""
    if isinstance(schema, list):
        return [inlined(s, defs) for s in schema]
    if not isinstance(schema, dict):
        return schema
    if defs is None:
        defs = schema.get("$defs") or {}
        schema = {k: v for k, v in schema.items() if k != "$defs"}
    if isinstance(schema.get("$ref"), str):
        found = defs[schema["$ref"].rsplit("/", 1)[-1]]
        schema = {**found, **{k: v for k, v in schema.items() if k != "$ref"}}
    return {key: value if key in _DATA
            else {name: inlined(s, defs) for name, s in value.items()}
            if key == "properties" else inlined(value, defs)
            for key, value in schema.items()}


def _fields(node: Any, found: Set[str]) -> Set[str]:
    """The names of all fields in a schema."""
    if isinstance(node, dict):
        found.update(node.get("properties") or {})
        for value in node.values():
            _fields(value, found)
    elif isinstance(node, list):
        for value in node:
            _fields(value, found)
    return found


def _invalid(exc: ValidationError, schema: Any) -> str:
    """What is wrong with the arguments, without what the caller wrote."""
    known = _fields(schema, set())
    said = [f"{'.'.join(str(p) if p in known or isinstance(p, int) else '(a field)' for p in e['loc'])}"
            f": {e['msg']}"
            for e in exc.errors(include_input=False, include_url=False,
                                include_context=False)]
    return "The arguments are not valid. " + "; ".join(said)


def _used(node: Any, found: Set[str]) -> Set[str]:
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str):
            found.add(node["$ref"].rsplit("/", 1)[-1])
        for value in node.values():
            _used(value, found)
    elif isinstance(node, list):
        for value in node:
            _used(value, found)
    return found


def pruned(schema: Dict[str, Any]) -> Dict[str, Any]:
    """``schema`` without the definitions nothing refers to."""
    defs = schema.get("$defs") or {}
    body = {k: v for k, v in schema.items() if k != "$defs"}
    kept: Set[str] = set()
    todo = _used(body, set())
    while todo:
        name = todo.pop()
        if name in defs and name not in kept:
            kept.add(name)
            todo |= _used(defs[name], set())
    if kept:
        body["$defs"] = {k: v for k, v in defs.items() if k in kept}
    return body


def format_of(setting: str) -> Dict[str, Any]:
    """The whole form of one setting, for ``get_settings``."""
    full = S.Changes.model_json_schema()
    return pruned(shorter({**full["properties"][setting],
                           "$defs": full.get("$defs") or {}}))


def _settings_in_brief(schema: Dict[str, Any]) -> Dict[str, Any]:
    """The structured settings by the names of their fields. Their forms are
    long and few sessions need them: ``get_settings`` gives them."""
    changes = schema["$defs"]["Changes"]["properties"]
    for name, model in S.STRUCTURED.items():
        fields: List[str] = list(getattr(
            model, "model_fields", S.Decomposition.model_fields))
        about = (changes[name].get("description") or "").strip()
        words = " \"auto\", \"off\" or an object." \
            if name == "decomposition" else ""
        kinds: Dict[str, Any] = {"type": ["object", "null"]}
        if name == "decomposition":
            kinds = {"anyOf": [{"enum": ["auto", "off", None]},
                               {"type": "object"}]}
        changes[name] = {"description": (
            f"{about}{words} Fields: {', '.join(fields)}. Form: "
            f"get_settings with formats [\"{name}\"]."), **kinds}
    return pruned(schema)


#: Arguments listed by a pointer to the tool that gives their form: the form
#: of a change is long, and was listed once for each tool that takes one.
#: These tools come after the one they point to.
_AS_ELSEWHERE = {
    ("export_change_picture", "changes"):
        "The changes, in the form of estimate_change's changes.",
    ("export_decision_record", "proposals"):
        "The changes to compare, in the form of compare_changes's "
        "proposals: a name and its changes.",
    ("export_decision_record", "group"):
        "Only these cases, in the form of compare_changes's group; all by "
        "default.",
}


def _by_pointer(name: str, schema: Dict[str, Any]) -> Dict[str, Any]:
    for (tool, argument), words in _AS_ELSEWHERE.items():
        if tool == name and argument in schema.get("properties", {}):
            full = schema["properties"][argument]
            listed = full.get("type") == "array"
            schema["properties"][argument] = {
                **({"type": "array", "items": {"type": "object"}} if listed
                   else {"type": ["object", "null"]}),
                **{k: full[k] for k in ("minItems", "maxItems") if k in full},
                "description": words}
    return schema


class LeanServer(MCPServer):
    """A server that lists its tools in few words."""

    #: Tools that the user did not allow.
    unlisted: Set[str] = set()
    #: On a protected server: an error without the names it quotes.
    without_names: Optional[Callable[[str], str]] = None
    #: The tools whose calls are done elsewhere, and what has them done.
    elsewhere: Set[str] = set()
    compute: Optional[Callable[[str, Dict[str, Any], Any],
                               Awaitable[Any]]] = None

    async def call_tool(self, name: str, arguments: Dict[str, Any],
                        context: Any = None) -> Any:
        if self.compute is not None and name in self.elsewhere:
            return await self.compute(name, arguments, context)
        try:
            return await super().call_tool(name, arguments, context)
        except ToolError as exc:
            if self.without_names is None:
                raise
            said = str(exc)
            tool = self._tool_manager.get_tool(name)
            if isinstance(exc.__cause__, ValidationError) and tool:
                said = _invalid(exc.__cause__, tool.parameters)
            raise ToolError(self.without_names(said)) from None

    async def list_tools(self) -> List[Tool]:
        listed = []
        for tool in await super().list_tools():
            if tool.name in self.unlisted:
                continue
            schema = tool.input_schema
            if tool.name == "update_settings":
                schema = _settings_in_brief(deepcopy(schema))
            schema = _by_pointer(tool.name, shorter(inlined(schema)))
            if tool.name == "open_log":
                # A client that checks the type refuses a list of names before
                # the server can answer it (``logs.object_of_columns``).
                schema["properties"]["columns"].pop("type", None)
            # The answers name their fields; their schemas were half of the
            # list. The structured content is sent all the same.
            # Before Python 3.13, a docstring keeps the indentation of the code.
            listed.append(tool.model_copy(update={
                "description": cleandoc(tool.description or ""),
                "input_schema": schema, "output_schema": None}))
        return listed
