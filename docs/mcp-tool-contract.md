# DataHub MCP and evidence contract

`DATAHUB_MCP_TRANSPORT=fixture` is the default. It provides a fully reproducible synthetic Northstar graph with no account, key, server, or model.

## Official stdio transport

Set `DATAHUB_MCP_TRANSPORT=stdio` to launch DataHub's official `mcp-server-datahub` through the MCP Python SDK. Schema Sentinel opens one initialized stdio session per analysis and calls:

| Tool | Safety-case use |
| --- | --- |
| `list_schema_fields` | Removed/replacement types, descriptions, glossary annotations |
| `get_lineage` | Downstream column-level impact |
| `get_entities` | Owner and dataset governance metadata |
| `search_documents` | Migration runbook and institutional precedent |

The adapter normalizes those responses into the same typed context used by fixture mode. Each retrieval creates an evidence citation with tool name, redacted query, source URNs, UTC retrieval time, and payload SHA-256. Raw connected DataHub responses are not committed into generated PRs.

Live catalog metadata does not authorize synthetic numeric claims. Set `SCHEMA_SENTINEL_SIMULATION_MODE=northstar` only when this repository's Northstar fixture was seeded into the connected DataHub instance. That exact dataset/field/scenario tuple may use the bundled DuckDB counterfactual; all other live proposals remain `REVIEW_REQUIRED` until a supported execution source exists.

## HTTP compatibility transport

Set `DATAHUB_MCP_TRANSPORT=http` and `DATAHUB_MCP_URL` only when using a Streamable HTTP MCP endpoint. With no `DATAHUB_MCP_*_TOOL` overrides it uses the official tool names above. Overrides opt into this normalized gateway contract:

| Tool | Required result |
| --- | --- |
| `get_dataset_schema` | `fields[]: { name, data_type, semantic_meaning }` |
| `get_lineage` | `downstream_assets[]`, `field_lineage` |
| `get_owners` | `owner` |
| `get_glossary_terms` | `terms[]` |
| `get_institutional_memory` | `documents[]` |

[`fixtures/datahub_mcp/northstar_responses.json`](../fixtures/datahub_mcp/northstar_responses.json) contract-tests the normalized fallback. Missing field, owner, glossary, runbook, or field-lineage evidence yields `REVIEW_REQUIRED` rather than a lower risk.
