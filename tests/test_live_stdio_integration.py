"""Disposable Linux DataHub OSS integration for the official stdio adapter."""

from __future__ import annotations

import os
import time

import pytest

from schema_sentinel.context import context_provider_from_environment
from schema_sentinel.models import MigrationProposal, PolicyOutcome, RiskLevel
from schema_sentinel.policy import evaluate_policy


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

    # GMS search indexing is asynchronous after the seed. Retrying here keeps
    # the workflow focused on the real stdio contract rather than timing.
    error: Exception | None = None
    for attempt in range(5):
        try:
            context = provider.get_context(proposal)
            break
        except (RuntimeError, ValueError) as caught:
            error = caught
            if attempt == 4:
                raise
            time.sleep(3)
    else:  # pragma: no cover - the loop either breaks or raises
        raise AssertionError("DataHub stdio analysis did not return a context") from error

    decision = evaluate_policy(proposal, context)
    assert context.glossary_term == "Customer Identifier"
    assert context.runbook_document
    assert context.field_lineage["customer_id"]
    assert decision.outcome is PolicyOutcome.PROPOSE_MIGRATION
    assert decision.risk_level is RiskLevel.HIGH
