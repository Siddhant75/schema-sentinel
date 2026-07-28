"""Versioned, deterministic safety policy for schema changes."""

from __future__ import annotations

from schema_sentinel.models import (
    FindingSeverity,
    MigrationProposal,
    NorthstarContext,
    PolicyDecision,
    PolicyFinding,
    PolicyOutcome,
    RiskLevel,
)


POLICY_VERSION = "2026-07-28.1"


def evaluate_policy(proposal: MigrationProposal, context: NorthstarContext) -> PolicyDecision:
    """Evaluate a proposed change without any model inference or side effects."""
    missing = _missing_required_evidence(proposal, context)
    if missing:
        return PolicyDecision(
            outcome=PolicyOutcome.REVIEW_REQUIRED,
            risk_level=None,
            publication_allowed=False,
            policy_version=POLICY_VERSION,
            findings=[PolicyFinding(
                rule_id="MISSING_REQUIRED_EVIDENCE",
                severity=FindingSeverity.HIGH,
                explanation="Schema Sentinel cannot prove this migration safe because " + ", ".join(missing) + " is missing.",
                evidence_ids=["evidence.schema"],
                remediation="Restore the missing DataHub governance or lineage evidence and re-run the analysis.",
            )],
        )

    removed = context.fields[proposal.removed_field]
    replacement = context.fields[proposal.replacement_field]
    identifier = "identifier" in removed.semantic_meaning.lower() or "identifier" in context.glossary_term.lower()
    has_field_lineage = bool(context.field_lineage.get(proposal.removed_field))
    incompatible = (
        removed.data_type != replacement.data_type
        or removed.semantic_meaning != replacement.semantic_meaning
    )
    findings: list[PolicyFinding] = []
    if identifier:
        findings.append(_finding(
            "GOVERNED_IDENTIFIER_REMOVAL",
            FindingSeverity.HIGH,
            f"{proposal.removed_field} is governed as a customer identifier.",
            ["evidence.glossary", "evidence.schema"],
            "Retain the governed identifier until every dependent consumer has migrated.",
        ))
    if has_field_lineage:
        findings.append(_finding(
            "DOWNSTREAM_FIELD_LINEAGE",
            FindingSeverity.HIGH,
            f"{proposal.removed_field} has direct downstream field lineage.",
            ["evidence.field_lineage"],
            "Validate every direct downstream field before changing this contract.",
        ))
    if incompatible:
        findings.append(_finding(
            "SEMANTIC_OR_TYPE_INCOMPATIBILITY",
            FindingSeverity.HIGH,
            f"{proposal.replacement_field} changes the documented type or business meaning.",
            ["evidence.schema"],
            "Do not substitute the field directly; preserve a compatibility mapping.",
        ))
    if identifier and has_field_lineage and incompatible:
        findings.append(_finding(
            "COMPATIBILITY_BRIDGE_REQUIRED",
            FindingSeverity.HIGH,
            f"Use {context.identity_bridge_dataset} to preserve CRM identity during migration.",
            ["evidence.runbook", "evidence.field_lineage"],
            "Generate and test a compatibility model before downstream migration.",
        ))
        return PolicyDecision(
            outcome=PolicyOutcome.PROPOSE_MIGRATION,
            risk_level=RiskLevel.HIGH,
            publication_allowed=True,
            policy_version=POLICY_VERSION,
            findings=findings,
        )
    if not findings:
        findings.append(_finding(
            "SEMANTICALLY_COMPATIBLE_RENAME",
            FindingSeverity.INFO,
            "The replacement preserves the documented type and business meaning.",
            ["evidence.schema", "evidence.glossary"],
            "Retain the regression test and proceed through normal review.",
        ))
    return PolicyDecision(
        outcome=PolicyOutcome.PROPOSE_MIGRATION,
        risk_level=RiskLevel.LOW,
        publication_allowed=True,
        policy_version=POLICY_VERSION,
        findings=findings,
    )


def _missing_required_evidence(proposal: MigrationProposal, context: NorthstarContext) -> list[str]:
    missing: list[str] = []
    if proposal.removed_field not in context.fields or proposal.replacement_field not in context.fields:
        missing.append("the proposed schema fields")
    if not context.owner:
        missing.append("the dataset owner")
    if not context.glossary_term:
        missing.append("the glossary term")
    if not context.runbook_document:
        missing.append("the runbook document")
    if not context.field_lineage.get(proposal.removed_field):
        missing.append("fine-grained field lineage")
    return missing


def _finding(
    rule_id: str,
    severity: FindingSeverity,
    explanation: str,
    evidence_ids: list[str],
    remediation: str,
) -> PolicyFinding:
    return PolicyFinding(
        rule_id=rule_id,
        severity=severity,
        explanation=explanation,
        evidence_ids=evidence_ids,
        remediation=remediation,
    )
