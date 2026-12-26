"""Lightweight connection handling for MCP servers."""

from abc import ABC, abstractmethod
from contextlib import AsyncExitStack
from typing import Any


def contradicts_read_only(annotations: Any) -> bool:
    """An explicit write or destructive hint vetoes operator approval."""
    if annotations is None:
        return False
    if isinstance(annotations, dict):
        return annotations.get("readOnlyHint") is False or annotations.get("destructiveHint") is True
    return (
        getattr(annotations, "readOnlyHint", None) is False
        or getattr(annotations, "destructiveHint", None) is True
    )


class MCPConnection(ABC):
    """Base class for MCP server connections."""

    def __init__(self):
        self.session = None
        self._stack = None
        self._allowed_names = frozenset()

    @abstractmethod
    def _create_context(self):
        """Create the connection context based on connection type."""

    async def __aenter__(self):
        """Initialize MCP server connection."""
        from mcp import ClientSession

        self._allowed_names = frozenset()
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
        self._allowed_names = frozenset()
        if self._stack:
            await self._stack.__aexit__(exc_type, exc_val, exc_tb)
        self.session = None
        self._stack = None

    async def list_tools(self, read_only_tools: frozenset[str]) -> list[dict[str, Any]]:
        """Expose only unambiguous, operator-approved tools for this session."""
        self._allowed_names = frozenset()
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
                if tool.name in seen_names or contradicts_read_only(getattr(tool, "annotations", None)):
                    allowed.pop(tool.name, None)
                else:
                    allowed[tool.name] = {
                        "name": tool.name,
                        "description": tool.description or "",
                        "input_schema": tool.inputSchema,
                    }
                seen_names.add(tool.name)
            cursor = getattr(page, "nextCursor", None)
            if cursor is None:
                break
            if cursor in seen_cursors:
                return []
            seen_cursors.add(cursor)
            page = await self.session.list_tools(cursor=cursor)
        self._allowed_names = frozenset(allowed)
        return list(allowed.values())

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        """Recheck the discovered allowlist before every MCP request."""
        if tool_name not in self._allowed_names:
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
