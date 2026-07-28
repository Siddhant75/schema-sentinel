from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class MigrationProposal(BaseModel):
    source_dataset_urn: str = Field(min_length=1)
    removed_field: str = Field(min_length=1)
    replacement_field: str = Field(min_length=1)
    repository: str = Field(min_length=1)


class AnalysisRequest(BaseModel):
    scenario_id: str = Field(min_length=1)
    proposal: MigrationProposal


class ApprovalRequest(BaseModel):
    acknowledged_case_hash: str = Field(min_length=64, max_length=64)


class FieldContext(BaseModel):
    name: str
    data_type: str
    semantic_meaning: str


class NorthstarContext(BaseModel):
    dataset_urn: str
    fields: dict[str, FieldContext]
    downstream_assets: list[str]
    owner: str
    glossary_term: str
    runbook_document: str
    field_lineage: dict[str, list[str]]
    identity_bridge_dataset: str


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class PolicyOutcome(str, Enum):
    PROPOSE_MIGRATION = "PROPOSE_MIGRATION"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class FindingSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    HIGH = "HIGH"


class PolicyFinding(BaseModel):
    rule_id: str
    severity: FindingSeverity
    explanation: str
    evidence_ids: list[str]
    remediation: str


class PolicyDecision(BaseModel):
    outcome: PolicyOutcome
    risk_level: RiskLevel | None
    findings: list[PolicyFinding]
    publication_allowed: bool
    policy_version: str


class SchemaDiff(BaseModel):
    removed_field_type: str
    replacement_field_type: str
    is_identifier_replacement: bool
    meaning_changed: bool


class RiskAssessment(BaseModel):
    level: RiskLevel | None
    reasons: list[str]
    impacted_assets: list[str]


class ArtifactBundle(BaseModel):
    compatibility_sql: str
    dbt_test: str
    migration_plan: str
    rollback_plan: str
    impact_report: str
    pr_body: str


class EvidenceCitation(BaseModel):
    id: str
    tool: str
    source_urns: list[str]
    retrieved_at: datetime
    query: dict[str, object]
    payload_sha256: str


class Precedent(BaseModel):
    title: str
    source_urn: str | None = None
    relevance: str


class MetricSnapshot(BaseModel):
    row_count: int
    crm_identity_coverage: int
    distinct_customers: int
    gross_revenue: str
    average_customer_ltv: str


class SimulationOutcome(BaseModel):
    name: str
    metrics: MetricSnapshot
    passes_identity_invariants: bool
    explanation: str


class CounterfactualSimulation(BaseModel):
    baseline: SimulationOutcome
    generated: SimulationOutcome
    unsafe: SimulationOutcome


class GeneratedArtifactHash(BaseModel):
    name: str
    sha256: str


class SafetyCase(BaseModel):
    id: str
    scenario_id: str
    created_at: datetime
    proposal: MigrationProposal
    context: NorthstarContext
    decision: PolicyDecision
    evidence_manifest: list[EvidenceCitation]
    precedents: list[Precedent]
    simulation: CounterfactualSimulation | None
    artifacts: ArtifactBundle
    artifact_hashes: list[GeneratedArtifactHash]
    case_hash: str


class PublicationReceipt(BaseModel):
    pr_url: str
    branch: str
    commit_sha: str
    datahub_written: bool = False


class VerificationReceipt(BaseModel):
    recorded_at: datetime
    case_hash: str
    status: str
    summary: str


class RunStatus(str, Enum):
    READY_FOR_APPROVAL = "READY_FOR_APPROVAL"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    WRITEBACK_FAILED = "WRITEBACK_FAILED"
    VERIFIED = "VERIFIED"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"


class AnalysisRun(BaseModel):
    id: str
    scenario_id: str
    proposal: MigrationProposal
    context: NorthstarContext
    risk: RiskAssessment
    decision: PolicyDecision
    artifacts: ArtifactBundle
    evidence_manifest: list[EvidenceCitation] = Field(default_factory=list)
    precedents: list[Precedent] = Field(default_factory=list)
    simulation: CounterfactualSimulation | None = None
    safety_case: SafetyCase | None = None
    publication: PublicationReceipt | None = None
    verification_receipts: list[VerificationReceipt] = Field(default_factory=list)
    status: RunStatus = RunStatus.READY_FOR_APPROVAL
