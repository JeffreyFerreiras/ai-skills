"""Lightweight connection handling for MCP servers."""

from abc import ABC, abstractmethod
from contextlib import AsyncExitStack
from copy import deepcopy
import math
from typing import Any


def contradicts_read_only(annotations: Any) -> bool:
    """Malformed hints and explicit conflicts veto operator approval."""
    if annotations is None:
        return False
    mapping = isinstance(annotations, dict)
    if not mapping and not hasattr(annotations, "__dict__") and not hasattr(annotations, "readOnlyHint"):
        return True
    supplied = annotations if mapping else getattr(annotations, "model_fields_set", getattr(annotations, "__dict__", {}))
    for key in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
        value = annotations.get(key) if mapping else getattr(annotations, key, None)
        if value is None and key not in supplied:
            continue
        if type(value) is not bool or (key == "readOnlyHint" and not value) or (key == "destructiveHint" and value):
            return True
    return False


SCALAR_TYPES = {
    "string": (str,), "boolean": (bool,), "integer": (int,), "number": (int, float), "null": (type(None),),
}
OPEN_DATA = {"anyOf": [
    {"type": "number"}, {"type": "boolean", "enum": [False]},
    {"type": "array", "items": {"type": "string"}},
    {"type": "array", "items": {"type": "number"}},
]}


def read_schema(schema: dict, *, root=False, optional=False) -> dict | None:
    """Omit selectors even when required inside an optional group."""
    if not isinstance(schema, dict) or root and schema.get("type") != "object":
        raise ValueError("Expected object schema")
    kind = schema.get("type")
    common = {"type", "title", "description", "default", "examples"}
    result = {key: schema[key] for key in ("type", "title", "description") if key in schema}
    if kind == "object" and schema.keys() <= common | {"properties", "required", "additionalProperties"}:
        fields = schema.get("properties", {})
        required = schema.get("required", [])
        if (not isinstance(fields, dict) or not isinstance(required, list)
                or not all(isinstance(key, str) and isinstance(value, dict) for key, value in fields.items())
                or not all(isinstance(key, str) and key in fields for key in required)
                or len(set(required)) != len(required) or type(schema.get("additionalProperties", True)) is not bool):
            raise ValueError("Invalid object schema")
        if not root and "properties" not in schema and schema.get("additionalProperties", True):
            result["additionalProperties"] = deepcopy(OPEN_DATA)
            return result
        projected = {}
        for key, child in fields.items():
            field = read_schema(child, optional=optional or key not in required)
            if field is not None:
                projected[key] = field
            elif key in required:
                return None
        result.update(properties=projected, required=required, additionalProperties=False)
    elif kind == "array" and schema.keys() <= common | {"items"}:
        result["items"] = read_schema(schema.get("items"))
        if optional and result["items"]["type"] not in ("string", "integer", "number"):
            return None
    elif isinstance(kind, str) and kind in SCALAR_TYPES and schema.keys() <= common | {"enum"}:
        if "enum" in schema:
            values = schema["enum"]
            if not isinstance(values, list) or not values or not all(matches_schema(v, result) for v in values):
                raise ValueError("Invalid scalar enum")
            result["enum"] = values
        if optional:
            if "enum" in result and len(result["enum"]) != 1:
                return None
            if kind in ("boolean", "null") or (kind == "string" and "enum" not in result):
                return None
    else:
        raise ValueError("Unsupported schema")
    return result


def matches_schema(value: Any, schema: dict) -> bool:
    if "anyOf" in schema:
        return any(matches_schema(value, alternative) for alternative in schema["anyOf"])
    kind = schema["type"]
    if kind == "object":
        if not isinstance(value, dict):
            return False
        if "properties" not in schema:
            return all(isinstance(key, str) and matches_schema(item, schema["additionalProperties"])
                       for key, item in value.items())
        fields = schema["properties"]
        return (value.keys() <= fields.keys() and value.keys() >= set(schema["required"])
                and all(matches_schema(item, fields[key]) for key, item in value.items()))
    if kind == "array":
        return isinstance(value, list) and all(matches_schema(item, schema["items"]) for item in value)
    return (type(value) in SCALAR_TYPES[kind] and (type(value) is not float or math.isfinite(value))
            and ("enum" not in schema or value in schema["enum"]))


class MCPConnection(ABC):
    """Base class for MCP server connections."""

    def __init__(self):
        self.session = None
        self._stack = None
        self._schemas = {}

    @abstractmethod
    def _create_context(self):
        """Create the connection context based on connection type."""

    async def __aenter__(self):
        """Initialize MCP server connection."""
        from mcp import ClientSession

        self._schemas = {}
        self._stack = AsyncExitStack()
        await self._stack.__aenter__()

        try:
            ctx = self._create_context()
            result = await self._stack.enter_async_context(ctx)

            if len(result) == 2:
                read, write = result
            elif len(result) == 3:
                read, write, _ = result
            else:
                raise ValueError(f"Unexpected context result: {result}")

            session_ctx = ClientSession(read, write)
            self.session = await self._stack.enter_async_context(session_ctx)
            await self.session.initialize()
            return self
        except BaseException:
            await self._stack.__aexit__(None, None, None)
            raise

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Clean up MCP server connection resources."""
        self._schemas = {}
        if self._stack:
            await self._stack.__aexit__(exc_type, exc_val, exc_tb)
        self.session = None
        self._stack = None

    async def list_tools(self, read_only_tools: frozenset[str]) -> list[dict[str, Any]]:
        """Expose only unambiguous, operator-approved tools for this session."""
        self._schemas = {}
        if not isinstance(read_only_tools, (set, frozenset)) or not read_only_tools:
            raise ValueError("Specify at least one trusted --read-only-tool")
        allowed = {}
        seen_names = set()
        seen_cursors = set()
        page = await self.session.list_tools()
        while True:
            for tool in page.tools:
                if tool.name not in read_only_tools:
                    continue
                duplicate = tool.name in seen_names
                seen_names.add(tool.name)
                if duplicate or contradicts_read_only(getattr(tool, "annotations", None)):
                    allowed.pop(tool.name, None)
                    continue
                try:
                    schema = read_schema(getattr(tool, "inputSchema", None), root=True)
                except ValueError:
                    continue
                allowed[tool.name] = {
                    "name": tool.name,
                    "description": tool.description or "",
                    "input_schema": schema,
                }
            cursor = getattr(page, "nextCursor", None)
            if cursor is None:
                break
            if cursor in seen_cursors:
                return []
            seen_cursors.add(cursor)
            page = await self.session.list_tools(cursor=cursor)
        self._schemas = {name: deepcopy(tool["input_schema"]) for name, tool in allowed.items()}
        return list(allowed.values())

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        """Recheck the discovered allowlist before every MCP request."""
        if tool_name not in self._schemas or not matches_schema(arguments, self._schemas[tool_name]):
            raise PermissionError("Tool is not approved for read-only evaluation")
        return await self.session.call_tool(tool_name, arguments=arguments)


class MCPConnectionStdio(MCPConnection):
    """MCP connection using standard input/output."""

    def __init__(self, command: str, args: list[str] = None, env: dict[str, str] = None):
        super().__init__()
        self.command = command
        self.args = args or []
        self.env = env

    def _create_context(self):
        from mcp import StdioServerParameters
        from mcp.client.stdio import stdio_client

        return stdio_client(
            StdioServerParameters(command=self.command, args=self.args, env=self.env)
        )


class MCPConnectionSSE(MCPConnection):
    """MCP connection using Server-Sent Events."""

    def __init__(self, url: str, headers: dict[str, str] = None):
        super().__init__()
        self.url = url
        self.headers = headers or {}

    def _create_context(self):
        from mcp.client.sse import sse_client

        return sse_client(url=self.url, headers=self.headers)


class MCPConnectionHTTP(MCPConnection):
    """MCP connection using Streamable HTTP."""

    def __init__(self, url: str, headers: dict[str, str] = None):
        super().__init__()
        self.url = url
        self.headers = headers or {}

    def _create_context(self):
        from mcp.client.streamable_http import streamablehttp_client

        return streamablehttp_client(url=self.url, headers=self.headers)


def create_connection(
    transport: str,
    command: str = None,
    args: list[str] = None,
    env: dict[str, str] = None,
    url: str = None,
    headers: dict[str, str] = None,
) -> MCPConnection:
    """Factory function to create the appropriate MCP connection.

    Args:
        transport: Connection type ("stdio", "sse", or "http")
        command: Command to run (stdio only)
        args: Command arguments (stdio only)
        env: Environment variables (stdio only)
        url: Server URL (sse and http only)
        headers: HTTP headers (sse and http only)

    Returns:
        MCPConnection instance
    """
    transport = transport.lower()

    if transport == "stdio":
        if not command:
            raise ValueError("Command is required for stdio transport")
        return MCPConnectionStdio(command=command, args=args, env=env)

    elif transport == "sse":
        if not url:
            raise ValueError("URL is required for sse transport")
        return MCPConnectionSSE(url=url, headers=headers)

    elif transport in ["http", "streamable_http", "streamable-http"]:
        if not url:
            raise ValueError("URL is required for http transport")
        return MCPConnectionHTTP(url=url, headers=headers)

    else:
        raise ValueError(f"Unsupported transport type: {transport}. Use 'stdio', 'sse', or 'http'")
