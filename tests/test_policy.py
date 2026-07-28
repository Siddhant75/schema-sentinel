from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import MigrationProposal, PolicyOutcome, RiskLevel
from schema_sentinel.policy import evaluate_policy


def _proposal(removed_field: str, replacement_field: str) -> MigrationProposal:
    return MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field=removed_field,
        replacement_field=replacement_field,
        repository="northstar/analytics",
    )


def test_identifier_break_emits_explainable_high_risk_findings() -> None:
    decision = evaluate_policy(_proposal("customer_id", "shopper_id"), northstar_context())

    assert decision.outcome is PolicyOutcome.PROPOSE_MIGRATION
    assert decision.risk_level is RiskLevel.HIGH
    assert {finding.rule_id for finding in decision.findings} == {
        "GOVERNED_IDENTIFIER_REMOVAL",
        "DOWNSTREAM_FIELD_LINEAGE",
        "SEMANTIC_OR_TYPE_INCOMPATIBILITY",
        "COMPATIBILITY_BRIDGE_REQUIRED",
    }
    assert all(finding.evidence_ids for finding in decision.findings)


def test_missing_governance_evidence_fails_closed_without_publication() -> None:
    context = northstar_context().model_copy(update={"glossary_term": ""})

    decision = evaluate_policy(_proposal("customer_id", "shopper_id"), context)

    assert decision.outcome is PolicyOutcome.REVIEW_REQUIRED
    assert decision.risk_level is None
    assert decision.publication_allowed is False
    assert [finding.rule_id for finding in decision.findings] == ["MISSING_REQUIRED_EVIDENCE"]
