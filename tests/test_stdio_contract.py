"""Contract check for the official DataHub stdio MCP distribution."""

from __future__ import annotations

import asyncio
import os
import shutil
import time

import pytest


def test_official_datahub_stdio_server_exposes_required_read_tools() -> None:
    """Schema Sentinel only depends on these documented, read-only tools."""
    if os.environ.get("RUN_OFFICIAL_STDIO_CONTRACT") != "1":
        pytest.skip("run only in the disposable DataHub OSS integration workflow")
    command = shutil.which("mcp-server-datahub")
    if command is None:
        pytest.skip("mcp-server-datahub is not installed")

    async def list_tool_names() -> set[str]:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        environment = {
            **os.environ,
            "DATAHUB_TELEMETRY_ENABLED": "false",
            # Document tool visibility depends on the seeded catalog, so use
            # the actual OSS endpoint configured by the integration workflow.
            "DATAHUB_GMS_URL": os.environ.get("DATAHUB_GMS_URL", "http://127.0.0.1:8080"),
        }
        parameters = StdioServerParameters(command=command, args=[], env=environment)
        async with stdio_client(parameters) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                return {tool.name for tool in tools.tools}

    required_tools = {"list_schema_fields", "get_lineage", "get_entities", "search_documents"}
    deadline = time.monotonic() + 90
    missing_tools = required_tools
    while time.monotonic() < deadline:
        names = asyncio.run(list_tool_names())
        missing_tools = required_tools - names
        if not missing_tools:
            break
        # DataHub search indexing is asynchronous. Start a fresh MCP process
        # after a short wait because the server caches document availability.
        time.sleep(5)

    assert not missing_tools, f"DataHub did not expose required MCP tools: {sorted(missing_tools)}"
