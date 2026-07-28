"""Contract check for the official DataHub stdio MCP distribution."""

from __future__ import annotations

import asyncio
import os
import shutil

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
            # Tool registration is local; no endpoint connection is made until a
            # tool is invoked. The official server still requires an explicit
            # endpoint to construct its SDK client.
            "DATAHUB_GMS_URL": "http://127.0.0.1:8080",
        }
        parameters = StdioServerParameters(command=command, args=[], env=environment)
        async with stdio_client(parameters) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                return {tool.name for tool in tools.tools}

    names = asyncio.run(list_tool_names())
    assert {"list_schema_fields", "get_lineage", "get_entities", "search_documents"} <= names
