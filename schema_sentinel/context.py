"""DataHub context retrieval adapters for schema-change analysis.

The application intentionally consumes a small, normalized MCP contract.  The
recorded responses in ``fixtures/datahub_mcp`` contract-test that boundary;
production deployments can point the HTTP client at their DataHub MCP endpoint
and override tool names when their server exposes different names.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from os import environ
from typing import Mapping, Protocol, cast
from urllib.request import Request, urlopen

from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import (
    EvidenceCitation,
    FieldContext,
    MigrationProposal,
    NorthstarContext,
    Precedent,
)
from schema_sentinel.safety_case import canonical_json, sha256


class McpToolClient(Protocol):
    def call_tool(self, name: str, arguments: dict[str, object]) -> dict[str, object]: ...


class ContextProvider(Protocol):
    def get_context(self, proposal: MigrationProposal) -> NorthstarContext: ...


class McpConfigurationError(ValueError):
    """Raised when an explicit MCP transport is missing required configuration."""


class FixtureContextProvider:
    """Offline provider used by the reproducible synthetic Northstar run."""

    def get_context(self, proposal: MigrationProposal) -> NorthstarContext:
        return northstar_context()


class DataHubMcpContextProvider:
    """Assemble evidence from Schema Sentinel's normalized MCP gateway contract."""

    def __init__(self, client: McpToolClient, tool_names: Mapping[str, str] | None = None) -> None:
        self._client = client
        self._tool_names = {
            "schema": "get_dataset_schema",
            "lineage": "get_lineage",
            "owners": "get_owners",
            "glossary": "get_glossary_terms",
            "documents": "get_institutional_memory",
            **(tool_names or {}),
        }

    def get_context(self, proposal: MigrationProposal) -> NorthstarContext:
        arguments = {"dataset_urn": proposal.source_dataset_urn}
        schema = self._client.call_tool(self._tool_names["schema"], arguments)
        lineage = self._client.call_tool(self._tool_names["lineage"], arguments)
        owners = self._client.call_tool(self._tool_names["owners"], arguments)
        glossary = self._client.call_tool(self._tool_names["glossary"], arguments)
        documents = self._client.call_tool(self._tool_names["documents"], arguments)

        fields = {
            str(field["name"]): FieldContext(
                name=str(field["name"]),
                data_type=str(field["data_type"]),
                semantic_meaning=str(field["semantic_meaning"]),
            )
            for field in _mappings(schema.get("fields"), "schema fields")
        }
        terms = _strings(glossary.get("terms"), "glossary terms")
        runbooks = _strings(documents.get("documents"), "institutional-memory documents")
        context = NorthstarContext(
            dataset_urn=proposal.source_dataset_urn,
            fields=fields,
            downstream_assets=_strings(lineage.get("downstream_assets"), "downstream assets"),
            owner=str(owners["owner"]),
            glossary_term=terms[0],
            runbook_document=runbooks[0],
            field_lineage={
                str(name): [str(value) for value in values]
                for name, values in cast(Mapping[str, list[object]], lineage["field_lineage"]).items()
            },
            identity_bridge_dataset="postgres.customer_identity_map",
        )
        self.last_evidence_manifest = _evidence_manifest(
            context.dataset_urn,
            [
                ("evidence.schema", self._tool_names["schema"], arguments, schema),
                ("evidence.field_lineage", self._tool_names["lineage"], arguments, lineage),
                ("evidence.glossary", self._tool_names["owners"], arguments, owners),
                ("evidence.runbook", self._tool_names["documents"], arguments, documents),
            ],
        )
        self.last_precedents = _precedents_from_documents(documents)
        return context


class OfficialDataHubMcpContextProvider:
    """Normalize the public tools exposed by DataHub's official MCP server.

    DataHub publishes its schema, entity, lineage, and document capabilities as
    separate tools. Keeping that server-native surface here makes the app work
    with the official server without requiring a bespoke five-tool gateway.
    """

    def __init__(self, client: McpToolClient) -> None:
        self._client = client

    def get_context(self, proposal: MigrationProposal) -> NorthstarContext:
        schema_arguments = {
            "urn": proposal.source_dataset_urn,
            "keywords": [proposal.removed_field, proposal.replacement_field],
            "limit": 20,
        }
        lineage_arguments = {
            "urn": proposal.source_dataset_urn,
            "column": proposal.removed_field,
            "upstream": False,
            "max_hops": 3,
            "max_results": 50,
        }
        entity_arguments = {"urns": proposal.source_dataset_urn}
        document_arguments = {"query": "customer identity migration"}
        schema = self._client.call_tool(
            "list_schema_fields",
            schema_arguments,
        )
        lineage = self._client.call_tool(
            "get_lineage",
            lineage_arguments,
        )
        entity = self._client.call_tool("get_entities", entity_arguments)
        documents = self._client.call_tool("search_documents", document_arguments)

        context = self.from_official_responses(proposal, schema, lineage, entity, documents)
        self.last_evidence_manifest = _evidence_manifest(
            context.dataset_urn,
            [
                ("evidence.schema", "list_schema_fields", schema_arguments, schema),
                ("evidence.field_lineage", "get_lineage", lineage_arguments, lineage),
                ("evidence.glossary", "get_entities", entity_arguments, entity),
                ("evidence.runbook", "search_documents", document_arguments, documents),
            ],
        )
        self.last_precedents = _precedents_from_documents(documents)
        return context

    @staticmethod
    def from_official_responses(
        proposal: MigrationProposal,
        schema: Mapping[str, object],
        lineage: Mapping[str, object],
        entity: Mapping[str, object],
        documents: Mapping[str, object],
    ) -> NorthstarContext:

        raw_fields = _mappings(schema.get("fields"), "schema fields")
        fields = {
            _required_string(field, "fieldPath"): FieldContext(
                name=_required_string(field, "fieldPath"),
                data_type=_field_data_type(field),
                semantic_meaning=_field_meaning(field),
            )
            for field in raw_fields
        }
        if proposal.removed_field not in fields or proposal.replacement_field not in fields:
            raise ValueError("DataHub MCP schema response did not include the proposed fields")

        downstream_assets, direct_field_lineage = _official_lineage(
            lineage, proposal.removed_field
        )
        glossary_term = _field_glossary_term(
            next(field for field in raw_fields if field.get("fieldPath") == proposal.removed_field)
        ) or _entity_glossary_term(entity)
        glossary_term = glossary_term or ""

        return NorthstarContext(
            dataset_urn=proposal.source_dataset_urn,
            fields=fields,
            downstream_assets=downstream_assets,
            owner=_entity_owner(entity),
            glossary_term=glossary_term,
            runbook_document=_document_title(documents),
            field_lineage={proposal.removed_field: direct_field_lineage},
            identity_bridge_dataset="postgres.customer_identity_map",
        )


class StdioOfficialDataHubMcpContextProvider:
    """Calls DataHub's official MCP server over stdio in a fresh session per run."""

    def __init__(self, command: str, arguments: list[str], server_environment: Mapping[str, str]) -> None:
        self._command = command
        self._arguments = arguments
        self._server_environment = dict(server_environment)

    def get_context(self, proposal: MigrationProposal) -> NorthstarContext:
        schema, lineage, entity, documents = asyncio.run(self._fetch_official_responses(proposal))
        context = OfficialDataHubMcpContextProvider.from_official_responses(
            proposal, schema, lineage, entity, documents
        )
        self.last_evidence_manifest = _evidence_manifest(
            context.dataset_urn,
            [
                ("evidence.schema", "list_schema_fields", {
                    "urn": proposal.source_dataset_urn,
                    "keywords": [proposal.removed_field, proposal.replacement_field],
                    "limit": 20,
                }, schema),
                ("evidence.field_lineage", "get_lineage", {
                    "urn": proposal.source_dataset_urn,
                    "column": proposal.removed_field,
                    "upstream": False,
                    "max_hops": 3,
                    "max_results": 50,
                }, lineage),
                ("evidence.glossary", "get_entities", {"urns": proposal.source_dataset_urn}, entity),
                ("evidence.runbook", "search_documents", {"query": "customer identity migration"}, documents),
            ],
        )
        self.last_precedents = _precedents_from_documents(documents)
        return context

    async def _fetch_official_responses(
        self, proposal: MigrationProposal,
    ) -> tuple[dict[str, object], dict[str, object], dict[str, object], dict[str, object]]:
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError as error:
            raise RuntimeError(
                "stdio MCP requires the optional mcp dependency; install Schema Sentinel dependencies."
            ) from error
        parameters = StdioServerParameters(
            command=self._command,
            args=self._arguments,
            env=self._server_environment,
        )
        async with stdio_client(parameters) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                schema = await session.call_tool("list_schema_fields", {
                    "urn": proposal.source_dataset_urn,
                    "keywords": [proposal.removed_field, proposal.replacement_field],
                    "limit": 20,
                })
                lineage = await session.call_tool("get_lineage", {
                    "urn": proposal.source_dataset_urn,
                    "column": proposal.removed_field,
                    "upstream": False,
                    "max_hops": 3,
                    "max_results": 50,
                })
                entity = await session.call_tool("get_entities", {"urns": proposal.source_dataset_urn})
                documents = await session.call_tool(
                    "search_documents", {"query": "customer identity migration"}
                )
        return (
            _mcp_result_payload(schema),
            _mcp_result_payload(lineage),
            _mcp_result_payload(entity),
            _mcp_result_payload(documents),
        )


class StreamableHttpMcpClient:
    """Minimal JSON-RPC MCP client for a Streamable HTTP DataHub MCP endpoint."""

    def __init__(self, url: str, token: str | None = None) -> None:
        self._url = url
        self._token = token
        self._request_id = 0
        self._initialized = False

    def call_tool(self, name: str, arguments: dict[str, object]) -> dict[str, object]:
        if not self._initialized:
            self._rpc("initialize", {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "schema-sentinel", "version": "0.1.0"},
            })
            self._initialized = True
        result = self._rpc("tools/call", {"name": name, "arguments": arguments})
        structured = result.get("structuredContent")
        if isinstance(structured, dict):
            return cast(dict[str, object], structured)
        for content in cast(list[object], result.get("content", [])):
            if isinstance(content, dict) and content.get("type") == "text":
                return cast(dict[str, object], json.loads(str(content["text"])))
        raise ValueError(f"MCP tool {name!r} did not return structured or JSON text content")

    def _rpc(self, method: str, params: dict[str, object]) -> dict[str, object]:
        self._request_id += 1
        payload = json.dumps({
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
            "params": params,
        }).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = Request(self._url, data=payload, headers=headers, method="POST")
        with urlopen(request, timeout=20) as response:
            raw = response.read().decode("utf-8")
        body = _read_mcp_response(raw)
        if "error" in body:
            raise RuntimeError(f"DataHub MCP {method} failed: {body['error']}")
        return cast(dict[str, object], body["result"])


def context_provider_from_environment(
    environment: Mapping[str, str] | None = None,
) -> ContextProvider:
    environment = environment if environment is not None else environ
    transport = environment.get("DATAHUB_MCP_TRANSPORT", "fixture")
    if transport == "fixture":
        return FixtureContextProvider()
    if transport == "stdio":
        command = environment.get("DATAHUB_MCP_COMMAND", "mcp-server-datahub")
        arguments = _stdio_arguments(environment.get("DATAHUB_MCP_ARGS", "[]"))
        server_environment = dict(environ)
        # The official server otherwise sends anonymous upstream telemetry from the
        # application process. Schema Sentinel only needs its local read tools.
        server_environment.setdefault("DATAHUB_TELEMETRY_ENABLED", "false")
        for key in ("DATAHUB_GMS_URL", "DATAHUB_GMS_TOKEN", "DATAHUB_ALLOW_ANONYMOUS"):
            value = environment.get(key)
            if value:
                server_environment[key] = value
        # Schema Sentinel uses DATAHUB_TOKEN for its write-back adapter. The
        # official MCP server's SDK reads the same secret as DATAHUB_GMS_TOKEN.
        if environment.get("DATAHUB_TOKEN") and not environment.get("DATAHUB_GMS_TOKEN"):
            server_environment["DATAHUB_GMS_TOKEN"] = environment["DATAHUB_TOKEN"]
        return StdioOfficialDataHubMcpContextProvider(command, arguments, server_environment)
    if transport != "http":
        raise McpConfigurationError("DATAHUB_MCP_TRANSPORT must be fixture, stdio, or http")
    url = environment.get("DATAHUB_MCP_URL")
    if not url:
        raise McpConfigurationError("DATAHUB_MCP_URL is required when DATAHUB_MCP_TRANSPORT=http")
    tool_names = {
        key: environment[value]
        for key, value in {
            "schema": "DATAHUB_MCP_SCHEMA_TOOL",
            "lineage": "DATAHUB_MCP_LINEAGE_TOOL",
            "owners": "DATAHUB_MCP_OWNERS_TOOL",
            "glossary": "DATAHUB_MCP_GLOSSARY_TOOL",
            "documents": "DATAHUB_MCP_DOCUMENTS_TOOL",
        }.items()
        if environment.get(value)
    }
    client = StreamableHttpMcpClient(url, environment.get("DATAHUB_TOKEN"))
    if tool_names:
        return DataHubMcpContextProvider(client, tool_names)
    return OfficialDataHubMcpContextProvider(client)


def _mappings(value: object, label: str) -> list[Mapping[str, object]]:
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        raise ValueError(f"DataHub MCP response contains invalid {label}")
    return cast(list[Mapping[str, object]], value)


def _strings(value: object, label: str) -> list[str]:
    if not isinstance(value, list) or not value or not all(isinstance(item, str) for item in value):
        raise ValueError(f"DataHub MCP response contains invalid {label}")
    return cast(list[str], value)


def _required_string(record: Mapping[str, object], key: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"DataHub MCP response is missing {key}")
    return value


def _field_data_type(field: Mapping[str, object]) -> str:
    for key in ("nativeDataType", "dataType", "type"):
        value = field.get(key)
        if isinstance(value, str) and value:
            return value
    raise ValueError("DataHub MCP schema field is missing its data type")


def _field_meaning(field: Mapping[str, object]) -> str:
    for key in ("description", "label"):
        value = field.get(key)
        if isinstance(value, str) and value:
            return value
    return "No documented semantic meaning"


def _field_glossary_term(field: Mapping[str, object]) -> str | None:
    glossary = field.get("glossaryTerms")
    # list_schema_fields deliberately reduces glossary associations to their
    # display names for the official MCP response.
    if isinstance(glossary, list):
        for term in glossary:
            if isinstance(term, str) and term:
                return term
        return None
    if not isinstance(glossary, Mapping):
        return None
    terms = glossary.get("terms")
    if not isinstance(terms, list):
        return None
    for term_reference in terms:
        if not isinstance(term_reference, Mapping):
            continue
        term = term_reference.get("term")
        if not isinstance(term, Mapping):
            continue
        properties = term.get("properties")
        if isinstance(properties, Mapping) and isinstance(properties.get("name"), str):
            return cast(str, properties["name"])
    return None


def _official_lineage(
    lineage: Mapping[str, object], removed_field: str
) -> tuple[list[str], list[str]]:
    downstream = lineage.get("downstreams")
    if not isinstance(downstream, Mapping):
        return [], []
    # The official MCP server removes empty arrays from GraphQL responses. An
    # indexed-but-empty lineage query is therefore represented without this
    # key, rather than with ``searchResults: []``.
    raw_results = downstream.get("searchResults")
    if raw_results is None:
        return [], []
    results = _mappings(raw_results, "downstream lineage results")
    downstream_assets: list[str] = []
    direct_field_lineage: list[str] = []
    for result in results:
        entity = result.get("entity")
        if not isinstance(entity, Mapping):
            continue
        asset = _entity_name(entity)
        if asset not in downstream_assets:
            downstream_assets.append(asset)
        columns = result.get("lineageColumns")
        if isinstance(columns, list) and removed_field in columns and asset not in direct_field_lineage:
            direct_field_lineage.append(asset)
    return downstream_assets, direct_field_lineage


def _entity_name(entity: Mapping[str, object]) -> str:
    for key in ("name", "displayName", "urn"):
        value = entity.get(key)
        if isinstance(value, str) and value:
            return value
    raise ValueError("DataHub MCP entity is missing a name")


def _entity_owner(entity: Mapping[str, object]) -> str:
    # The official get_entities tool exposes the Ownership aspect under its
    # aspect name; retain the legacy direct owners shape for HTTP compatibility.
    owners = entity.get("ownership")
    if not isinstance(owners, Mapping):
        owners = entity.get("owners")
    if isinstance(owners, Mapping):
        owners = owners.get("owners")
    if not isinstance(owners, list) or not owners:
        return ""
    first = owners[0]
    if not isinstance(first, Mapping):
        return ""
    owner = first.get("owner", first)
    if not isinstance(owner, Mapping):
        return ""
    properties = owner.get("properties")
    if isinstance(properties, Mapping):
        for key in ("displayName", "name"):
            value = properties.get(key)
            if isinstance(value, str) and value:
                return value
    return _entity_name(owner)


def _entity_glossary_term(entity: Mapping[str, object]) -> str | None:
    glossary = entity.get("glossaryTerms")
    if isinstance(glossary, Mapping):
        return _field_glossary_term({"glossaryTerms": glossary})
    return None


def _document_title(documents: Mapping[str, object]) -> str:
    candidates = documents.get("documents", documents.get("searchResults"))
    if not isinstance(candidates, list) or not candidates:
        return ""
    first = candidates[0]
    if not isinstance(first, Mapping):
        return ""
    for key in ("title", "name"):
        value = first.get(key)
        if isinstance(value, str) and value:
            return value
    entity = first.get("entity")
    if isinstance(entity, Mapping):
        return _entity_name(entity)
    return ""


def _read_mcp_response(raw: str) -> dict[str, object]:
    if raw.lstrip().startswith("data:"):
        events = [line.removeprefix("data:").strip() for line in raw.splitlines() if line.startswith("data:")]
        if not events:
            raise ValueError("DataHub MCP returned an empty server-sent event stream")
        raw = events[-1]
    return cast(dict[str, object], json.loads(raw))


def _stdio_arguments(raw: str) -> list[str]:
    try:
        arguments = json.loads(raw)
    except json.JSONDecodeError as error:
        raise McpConfigurationError("DATAHUB_MCP_ARGS must be a JSON array of strings") from error
    if not isinstance(arguments, list) or not all(isinstance(argument, str) for argument in arguments):
        raise McpConfigurationError("DATAHUB_MCP_ARGS must be a JSON array of strings")
    return cast(list[str], arguments)


def _mcp_result_payload(result: object) -> dict[str, object]:
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, Mapping):
        wrapped = structured.get("result")
        if set(structured) == {"result"} and isinstance(wrapped, Mapping):
            return dict(wrapped)
        return dict(structured)
    content = getattr(result, "content", [])
    if isinstance(content, list):
        for block in content:
            text = getattr(block, "text", None)
            if isinstance(text, str):
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return cast(dict[str, object], parsed)
    raise ValueError("DataHub stdio MCP tool did not return structured or JSON text content")


def _evidence_manifest(
    dataset_urn: str,
    records: list[tuple[str, str, dict[str, object], Mapping[str, object]]],
) -> list[EvidenceCitation]:
    """Retain provenance and fingerprints, never the raw MCP response itself."""
    retrieved_at = datetime.now(timezone.utc)
    return [
        EvidenceCitation(
            id=identifier,
            tool=tool,
            source_urns=[dataset_urn],
            retrieved_at=retrieved_at,
            query=arguments,
            payload_sha256=sha256(canonical_json(payload)),
        )
        for identifier, tool, arguments, payload in records
    ]


def _precedents_from_documents(documents: Mapping[str, object]) -> list[Precedent]:
    candidates = documents.get("documents", documents.get("searchResults"))
    if not isinstance(candidates, list):
        return []
    precedents: list[Precedent] = []
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            continue
        title = _document_candidate_title(candidate)
        if not title or "precedent" not in title.lower():
            continue
        source_urn = candidate.get("urn")
        entity = candidate.get("entity")
        if not isinstance(source_urn, str) and isinstance(entity, Mapping):
            entity_urn = entity.get("urn")
            source_urn = entity_urn if isinstance(entity_urn, str) else None
        precedents.append(Precedent(
            title=title,
            source_urn=source_urn if isinstance(source_urn, str) else None,
            relevance="Retrieved institutional context; it informs review but cannot override policy.",
        ))
    return precedents


def _document_candidate_title(candidate: Mapping[str, object]) -> str:
    for key in ("title", "name"):
        value = candidate.get(key)
        if isinstance(value, str) and value:
            return value
    entity = candidate.get("entity")
    if isinstance(entity, Mapping):
        try:
            return _entity_name(entity)
        except ValueError:
            return ""
    return ""
