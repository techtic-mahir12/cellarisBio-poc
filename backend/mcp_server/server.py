"""Builds the MCP server (official Python SDK, `mcp` 2.x `MCPServer`) around the ten tools."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from mcp_server.tools import TOOLS


def build_server() -> MCPServer:
    server = MCPServer(
        "cellarisbio-poc",
        instructions=(
            "CellarisBio POC (SYNTHETIC data). Search contacts, read the pipeline, review and approve "
            "proposed actions, run workflows W1-W5, suppress contacts and check sender health. "
            "Every call is audit-logged as actor 'claude'; the safety guards G1-G5 apply as in the web app."
        ),
    )
    for name, fn in TOOLS.items():
        server.add_tool(fn, name=name, description=(fn.__doc__ or "").strip())
    return server
