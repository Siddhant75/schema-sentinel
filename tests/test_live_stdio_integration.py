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

    # GMS search indexing is asynchronous after the seed. Require the exact
    # evidence that proves this fixture rather than treating an empty-but-valid
    # MCP response as malformed or accepting it as a completed analysis.
    deadline = time.monotonic() + 90
    missing_evidence: list[str] = []
    while time.monotonic() < deadline:
        try:
            candidate = provider.get_context(proposal)
        except (RuntimeError, ValueError):
            missing_evidence = ["MCP response"]
        else:
            missing_evidence = [
                label
                for label, present in (
                    ("dataset owner", bool(candidate.owner)),
                    ("Customer Identifier glossary", candidate.glossary_term == "Customer Identifier"),
                    ("runbook document", bool(candidate.runbook_document)),
                    ("customer_id field lineage", bool(candidate.field_lineage["customer_id"])),
                )
                if not present
            ]
            if not missing_evidence:
                context = candidate
                break
        time.sleep(5)
    else:
        pytest.fail(
            "DataHub search indexing did not expose the required seeded evidence: "
            + ", ".join(missing_evidence)
        )

    decision = evaluate_policy(proposal, context)
    assert context.glossary_term == "Customer Identifier"
    assert context.runbook_document
    assert context.field_lineage["customer_id"]
    assert decision.outcome is PolicyOutcome.PROPOSE_MIGRATION, decision.findings[0].explanation
    assert decision.risk_level is RiskLevel.HIGH
