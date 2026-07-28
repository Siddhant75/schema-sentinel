"""Disposable Linux DataHub OSS integration for the official stdio adapter."""

from __future__ import annotations

import os
import time

import pytest

from schema_sentinel.context import context_provider_from_environment
from schema_sentinel.datahub_seed import OWNER, dataset_urn
from schema_sentinel.models import MigrationProposal, PolicyOutcome, RiskLevel
from schema_sentinel.policy import evaluate_policy


def test_seeded_datahub_oss_persists_and_resolves_owner_before_stdio() -> None:
    """Isolate GMS ownership storage and graph resolution before starting MCP."""
    if os.environ.get("RUN_OFFICIAL_STDIO_CONTRACT") != "1":
        pytest.skip("run only in the disposable DataHub OSS integration workflow")

    from datahub.ingestion.graph.client import DataHubGraph
    from datahub.ingestion.graph.config import DatahubClientConfig
    from datahub.metadata.schema_classes import CorpUserInfoClass

    source_urn = "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)"
    graph = DataHubGraph(DatahubClientConfig(server=os.environ["DATAHUB_GMS_URL"]))
    ownership = graph.get_ownership(source_urn)

    assert ownership is not None, "GMS did not persist raw_orders' ownership aspect"
    assert OWNER in [owner.owner for owner in ownership.owners], (
        "GMS persisted raw_orders' ownership aspect without the seeded owner"
    )

    owner_info = graph.get_aspect(OWNER, CorpUserInfoClass)
    assert owner_info is not None, "GMS did not persist the seeded CorpUser"
    assert owner_info.displayName == "Maya, Data Platform"

    result = graph.execute_graphql(
        """
        query NorthstarOwner($urn: String!) {
          entity(urn: $urn) {
            ... on Dataset {
              ownership {
                owners {
                  owner {
                    ... on CorpUser { urn }
                  }
                }
              }
            }
          }
        }
        """,
        variables={"urn": source_urn},
    )
    owners = ((result.get("entity") or {}).get("ownership") or {}).get("owners") or []
    graph_owner_urns = [
        owner.get("owner", {}).get("urn")
        for owner in owners
        if isinstance(owner, dict) and isinstance(owner.get("owner"), dict)
    ]
    assert OWNER in graph_owner_urns, (
        "GMS persisted ownership but did not materialize its OwnedBy relationship"
    )


def test_seeded_datahub_oss_materializes_customer_field_lineage_before_stdio() -> None:
    """Wait at GMS's searchable lineage boundary, never by restarting MCP."""
    if os.environ.get("RUN_OFFICIAL_STDIO_CONTRACT") != "1":
        pytest.skip("run only in the disposable DataHub OSS integration workflow")

    from datahub.emitter.mce_builder import make_schema_field_urn
    from datahub.ingestion.graph.client import DataHubGraph
    from datahub.ingestion.graph.config import DatahubClientConfig
    from datahub.metadata.schema_classes import UpstreamLineageClass
    from mcp_server_datahub.tools.lineage import (
        AssetLineageAPI,
        AssetLineageDirective,
        _extract_lineage_columns_from_paths,
    )

    source_dataset = "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)"
    source_field = make_schema_field_urn(source_dataset, "customer_id")
    stg_orders = dataset_urn("stg_orders")
    graph = DataHubGraph(DatahubClientConfig(server=os.environ["DATAHUB_GMS_URL"]))

    stored_lineage = graph.get_aspect(stg_orders, UpstreamLineageClass)
    assert stored_lineage is not None, "GMS did not persist stg_orders' upstreamLineage aspect"
    assert any(
        source_field in (lineage.upstreams or [])
        for lineage in (stored_lineage.fineGrainedLineages or [])
    ), "GMS persisted upstreamLineage without the seeded raw_orders.customer_id field edge"

    directive = AssetLineageDirective(
        urn=source_field,
        upstream=False,
        downstream=True,
        max_hops=3,
        extra_filters=None,
        max_results=50,
    )
    deadline = time.monotonic() + 90
    searchable_results: list[dict[str, object]] = []
    while time.monotonic() < deadline:
        lineage = AssetLineageAPI(graph).get_lineage(directive)
        raw_results = lineage.get("downstreams", {}).get("searchResults", [])
        if isinstance(raw_results, list):
            searchable_results = _extract_lineage_columns_from_paths(raw_results)
            if any(
                "customer_id" in result.get("lineageColumns", [])
                for result in searchable_results
                if isinstance(result, dict)
            ):
                return
        time.sleep(3)

    pytest.fail(
        "GMS persisted the fine-grained edge but did not materialize searchable "
        f"downstream column lineage for {source_field}; last result: {searchable_results!r}"
    )


def test_seeded_datahub_oss_is_analyzed_through_the_official_stdio_server() -> None:
    if os.environ.get("RUN_OFFICIAL_STDIO_CONTRACT") != "1":
        pytest.skip("run only in the disposable DataHub OSS integration workflow")

    provider = context_provider_from_environment(
        {**os.environ, "DATAHUB_MCP_TRANSPORT": "stdio"}
    )
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="northstar/analytics",
    )

    # The preceding GMS probe proves ownership storage and graph resolution.
    # Invoke the expensive stdio server once: a missing owner here is an MCP
    # normalization problem, not an indexing condition to retry.
    context = provider.get_context(proposal)

    decision = evaluate_policy(proposal, context)
    assert context.glossary_term == "Customer Identifier"
    assert context.runbook_document
    assert context.field_lineage["customer_id"]
    assert context.owner
    assert decision.outcome is PolicyOutcome.PROPOSE_MIGRATION, decision.findings[0].explanation
    assert decision.risk_level is RiskLevel.HIGH
