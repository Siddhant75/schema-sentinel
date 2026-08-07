import json
from pathlib import Path

from mcp.types import CallToolResult, TextContent

from schema_sentinel.context import (
    DataHubMcpContextProvider,
    McpToolClient,
    OfficialDataHubMcpContextProvider,
    StdioOfficialDataHubMcpContextProvider,
    _mcp_result_payload,
    context_provider_from_environment,
)
from schema_sentinel.models import MigrationProposal, RiskLevel
from schema_sentinel.models import PolicyOutcome
from schema_sentinel.policy import evaluate_policy
from schema_sentinel.workflow import assess_risk


class RecordedMcpClient(McpToolClient):
    def __init__(self, responses: dict[str, object]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict[str, object]]] = []

    def call_tool(self, name: str, arguments: dict[str, object]) -> dict[str, object]:
        self.calls.append((name, arguments))
        return self.responses[name]  # type: ignore[return-value]


def test_stdio_payload_unwraps_fastmcp_result_envelope() -> None:
    entity = {
        "ownership": {
            "owners": [
                {"owner": {"properties": {"displayName": "Maya, Data Platform"}}}
            ]
        }
    }
    result = CallToolResult(
        content=[TextContent(type="text", text=json.dumps(entity))],
        structuredContent={"result": entity},
    )

    assert _mcp_result_payload(result) == entity


def test_mcp_context_provider_retrieves_all_required_datahub_evidence() -> None:
    fixture_path = Path("fixtures/datahub_mcp/northstar_responses.json")
    client = RecordedMcpClient(json.loads(fixture_path.read_text()))
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="northstar/analytics",
    )

    context = DataHubMcpContextProvider(client).get_context(proposal)

    assert [call[0] for call in client.calls] == [
        "get_dataset_schema",
        "get_lineage",
        "get_owners",
        "get_glossary_terms",
        "get_institutional_memory",
    ]
    assert all(call[1]["dataset_urn"] == proposal.source_dataset_urn for call in client.calls)
    assert context.glossary_term == "Customer Identifier"
    assert context.runbook_document == "Northstar customer identity migration runbook"
    assert assess_risk(proposal, context).level == RiskLevel.HIGH


def test_official_datahub_mcp_tools_are_normalized_into_schema_change_evidence() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="northstar/analytics",
    )
    client = RecordedMcpClient(
        {
            "list_schema_fields": {
                "fields": [
                    {
                        "fieldPath": "customer_id",
                        "nativeDataType": "uuid",
                        "description": "Customer Identifier: CRM UUID",
                        "glossaryTerms": ["Customer Identifier"],
                    },
                    {
                        "fieldPath": "shopper_id",
                        "nativeDataType": "bigint",
                        "description": "Commerce platform numeric shopper identifier",
                    },
                ]
            },
            "get_lineage": {
                "downstreams": {
                    "searchResults": [
                        {
                            "entity": {"urn": "urn:li:dataset:(...,stg_orders,PROD)", "name": "stg_orders"},
                            "lineageColumns": ["customer_id"],
                        },
                        {
                            "entity": {"urn": "urn:li:dashboard:(...,revenue,PROD)", "name": "Executive Revenue Dashboard"},
                            "lineageColumns": ["customer_id"],
                        },
                    ]
                }
            },
            "get_entities": {
                "ownership": {
                    "owners": [
                        {"owner": {"properties": {"displayName": "Maya, Data Platform"}}}
                    ]
                }
            },
            "search_documents": {
                "documents": [
                    {"title": "Northstar customer identity migration runbook"},
                    {
                        "title": "Northstar CRM identity compatibility migration precedent",
                        "urn": "urn:li:document:northstar-crm-identity-precedent",
                    },
                ]
            },
        }
    )

    provider = OfficialDataHubMcpContextProvider(client)
    context = provider.get_context(proposal)

    assert [call[0] for call in client.calls] == [
        "list_schema_fields",
        "get_lineage",
        "get_entities",
        "search_documents",
    ]
    assert client.calls[0][1] == {
        "urn": proposal.source_dataset_urn,
        "keywords": ["customer_id", "shopper_id"],
        "limit": 20,
    }
    assert client.calls[1][1] == {
        "urn": proposal.source_dataset_urn,
        "column": "customer_id",
        "upstream": False,
        "max_hops": 3,
        "max_results": 50,
    }
    assert context.owner == "Maya, Data Platform"
    assert context.glossary_term == "Customer Identifier"
    assert context.runbook_document == "Northstar customer identity migration runbook"
    assert context.field_lineage["customer_id"] == [
        "stg_orders",
        "Executive Revenue Dashboard",
    ]
    assert [citation.tool for citation in provider.last_evidence_manifest] == [
        "list_schema_fields",
        "get_lineage",
        "get_entities",
        "search_documents",
    ]
    assert provider.last_evidence_manifest[0].query["keywords"] == [
        "customer_id",
        "shopper_id",
    ]
    assert provider.last_precedents[0].source_urn == "urn:li:document:northstar-crm-identity-precedent"
    assert assess_risk(proposal, context).level == RiskLevel.HIGH


def test_environment_defaults_to_fixture_and_requires_explicit_mcp_transport() -> None:
    fixture = context_provider_from_environment({"DATAHUB_MCP_URL": "http://mcp.test"})
    official = context_provider_from_environment({
        "DATAHUB_MCP_TRANSPORT": "http",
        "DATAHUB_MCP_URL": "http://mcp.test",
    })
    normalized = context_provider_from_environment(
        {
            "DATAHUB_MCP_TRANSPORT": "http",
            "DATAHUB_MCP_URL": "http://mcp.test",
            "DATAHUB_MCP_SCHEMA_TOOL": "get_dataset_schema",
        }
    )
    stdio = context_provider_from_environment({
        "DATAHUB_MCP_TRANSPORT": "stdio",
        "DATAHUB_MCP_COMMAND": "mcp-server-datahub",
        "DATAHUB_GMS_URL": "http://datahub.test",
        "DATAHUB_TOKEN": "fixture-token",
    })

    assert fixture.__class__.__name__ == "FixtureContextProvider"
    assert isinstance(official, OfficialDataHubMcpContextProvider)
    assert isinstance(normalized, DataHubMcpContextProvider)
    assert isinstance(stdio, StdioOfficialDataHubMcpContextProvider)
    assert stdio._server_environment["DATAHUB_GMS_TOKEN"] == "fixture-token"
    assert stdio._server_environment["DATAHUB_TELEMETRY_ENABLED"] == "false"


def test_missing_official_governance_evidence_is_normalized_to_review_required() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="northstar/analytics",
    )
    client = RecordedMcpClient(
        {
            "list_schema_fields": {
                "fields": [
                    {"fieldPath": "customer_id", "nativeDataType": "uuid"},
                    {"fieldPath": "shopper_id", "nativeDataType": "bigint"},
                ]
            },
            "get_lineage": {},
            "get_entities": {},
            "search_documents": {},
        }
    )

    context = OfficialDataHubMcpContextProvider(client).get_context(proposal)

    assert context.owner == ""
    assert context.glossary_term == ""
    assert context.runbook_document == ""
    assert evaluate_policy(proposal, context).outcome is PolicyOutcome.REVIEW_REQUIRED


def test_official_empty_downstream_search_results_are_normalized_to_no_lineage() -> None:
    """The official MCP cleaner omits an empty searchResults list."""
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="northstar/analytics",
    )
    client = RecordedMcpClient(
        {
            "list_schema_fields": {
                "fields": [
                    {"fieldPath": "customer_id", "nativeDataType": "uuid"},
                    {"fieldPath": "shopper_id", "nativeDataType": "bigint"},
                ]
            },
            "get_lineage": {"downstreams": {"total": 0}},
            "get_entities": {},
            "search_documents": {},
        }
    )

    context = OfficialDataHubMcpContextProvider(client).get_context(proposal)

    assert context.downstream_assets == []
    assert context.field_lineage["customer_id"] == []
