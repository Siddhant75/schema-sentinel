"""Canonical, append-only safety-case artifacts."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from schema_sentinel.models import (
    ArtifactBundle,
    CounterfactualSimulation,
    EvidenceCitation,
    GeneratedArtifactHash,
    MigrationProposal,
    NorthstarContext,
    PolicyDecision,
    Precedent,
    SafetyCase,
)


def build_safety_case(
    *,
    case_id: str,
    scenario_id: str,
    proposal: MigrationProposal,
    context: NorthstarContext,
    decision: PolicyDecision,
    simulation: CounterfactualSimulation | None,
    artifacts: ArtifactBundle,
    created_at: datetime,
    evidence_manifest: list[EvidenceCitation] | None = None,
    precedents: list[Precedent] | None = None,
) -> SafetyCase:
    evidence = evidence_manifest or fixture_evidence(context, proposal, created_at)
    artifact_hashes = _artifact_hashes(artifacts)
    payload = {
        "id": case_id,
        "scenario_id": scenario_id,
        "created_at": created_at,
        "proposal": proposal,
        "context": context,
        "decision": decision,
        "evidence_manifest": evidence,
        "precedents": precedents or [],
        "simulation": simulation,
        "artifacts": artifacts,
        "artifact_hashes": artifact_hashes,
    }
    draft = SafetyCase(**payload, case_hash="")
    return draft.model_copy(update={"case_hash": case_hash_for(draft)})


def fixture_evidence(
    context: NorthstarContext,
    proposal: MigrationProposal,
    retrieved_at: datetime,
) -> list[EvidenceCitation]:
    return [
        _evidence("evidence.schema", "fixture.list_schema_fields", [context.dataset_urn], {"fields": [proposal.removed_field, proposal.replacement_field]}, context.fields, retrieved_at),
        _evidence("evidence.field_lineage", "fixture.get_lineage", [context.dataset_urn], {"field": proposal.removed_field}, context.field_lineage, retrieved_at),
        _evidence("evidence.glossary", "fixture.get_entities", [context.dataset_urn], {}, {"term": context.glossary_term, "owner": context.owner}, retrieved_at),
        _evidence("evidence.runbook", "fixture.search_documents", [context.dataset_urn], {"query": "customer identity migration"}, {"document": context.runbook_document}, retrieved_at),
    ]


def canonical_json(value: object) -> bytes:
    return json.dumps(
        _json_compatible(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def sha256(value: bytes | str) -> str:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(raw).hexdigest()


def case_hash_for(safety_case: SafetyCase) -> str:
    return case_hash_for_payload(
        safety_case.model_dump(mode="json", exclude={"case_hash"})
    )


def case_hash_for_payload(payload: Mapping[str, object] | dict[str, object]) -> str:
    return sha256(canonical_json(payload))


class WrittenSafetyCase:
    def __init__(self, json_path: Path, markdown_path: Path) -> None:
        self.json_path = json_path
        self.markdown_path = markdown_path


class SafetyCaseStore:
    def __init__(self, root: Path | str) -> None:
        self._root = Path(root)

    def write_case(self, safety_case: SafetyCase) -> WrittenSafetyCase:
        directory = self._root / safety_case.id
        directory.mkdir(parents=True, exist_ok=False)
        json_path = directory / "case.json"
        markdown_path = directory / "case.md"
        json_path.write_bytes(canonical_json(safety_case))
        markdown_path.write_text(render_safety_case_markdown(safety_case), encoding="utf-8")
        return WrittenSafetyCase(json_path, markdown_path)

    def append_receipt(self, case_id: str, case_hash: str, status: str, summary: str) -> Path:
        directory = self._root / case_id / "receipts"
        if not directory.parent.is_dir():
            raise FileNotFoundError(f"Safety case {case_id!r} does not exist")
        directory.mkdir(exist_ok=True)
        recorded_at = datetime.now(timezone.utc)
        payload = {
            "recorded_at": recorded_at,
            "case_hash": case_hash,
            "status": status,
            "summary": summary,
        }
        path = directory / f"{recorded_at.strftime('%Y%m%dT%H%M%S%fZ')}-{status.lower()}.json"
        path.write_bytes(canonical_json(payload))
        return path


def _artifact_hashes(artifacts: ArtifactBundle) -> list[GeneratedArtifactHash]:
    return [
        GeneratedArtifactHash(name=name, sha256=sha256(content))
        for name, content in artifacts.model_dump().items()
    ]


def _evidence(
    identifier: str,
    tool: str,
    source_urns: list[str],
    query: dict[str, object],
    payload: object,
    retrieved_at: datetime,
) -> EvidenceCitation:
    return EvidenceCitation(
        id=identifier,
        tool=tool,
        source_urns=source_urns,
        retrieved_at=retrieved_at,
        query=query,
        payload_sha256=sha256(canonical_json(payload)),
    )


def render_safety_case_markdown(safety_case: SafetyCase) -> str:
    risk = safety_case.decision.risk_level.value if safety_case.decision.risk_level else "REVIEW_REQUIRED"
    findings = "\n".join(
        f"- `{finding.rule_id}` - {finding.explanation} Remediation: {finding.remediation}"
        for finding in safety_case.decision.findings
    )
    evidence = "\n".join(
        (
            f"- `{item.id}` via `{item.tool}` at `{item.retrieved_at.isoformat()}`; "
            f"payload `{item.payload_sha256}`; query "
            f"`{json.dumps(item.query, sort_keys=True, separators=(',', ':'))}`"
        )
        for item in safety_case.evidence_manifest
    )
    precedents = "\n".join(
        f"- {item.title} (`{item.source_urn or 'no catalog URN'}`) - {item.relevance}"
        for item in safety_case.precedents
    ) or "- None retrieved."
    artifact_hashes = "\n".join(
        f"- `{item.name}`: `{item.sha256}`" for item in safety_case.artifact_hashes
    )
    simulation = _render_simulation_markdown(safety_case.simulation)
    impacted_assets = "\n".join(
        f"- `{asset}`" for asset in safety_case.context.downstream_assets
    ) or "- None identified."
    return (
        f"# Schema Sentinel Safety Case {safety_case.id}\n\n"
        f"- Case hash: `{safety_case.case_hash}`\n"
        f"- Decision: **{risk}** / `{safety_case.decision.outcome.value}`\n"
        f"- Policy: `{safety_case.decision.policy_version}`\n"
        f"- Scenario: `{safety_case.scenario_id}`\n"
        f"- Created: `{safety_case.created_at.isoformat()}`\n\n"
        "## Proposed change\n\n"
        f"- Dataset: `{safety_case.proposal.source_dataset_urn}`\n"
        f"- Remove: `{safety_case.proposal.removed_field}`\n"
        f"- Replace with: `{safety_case.proposal.replacement_field}`\n"
        f"- Repository: `{safety_case.proposal.repository}`\n"
        f"- Owner: {safety_case.context.owner}\n"
        f"- Glossary term: {safety_case.context.glossary_term}\n"
        f"- Runbook: {safety_case.context.runbook_document}\n\n"
        "## Policy findings\n\n"
        f"{findings}\n\n"
        "## Impacted assets\n\n"
        f"{impacted_assets}\n\n"
        "## Evidence provenance\n\n"
        f"{evidence}\n\n"
        "## Precedents\n\n"
        f"{precedents}\n\n"
        "## Counterfactual simulation\n\n"
        f"{simulation}\n\n"
        "## Generated artifact hashes\n\n"
        f"{artifact_hashes}\n\n"
        "## Migration plan\n\n"
        f"{safety_case.artifacts.migration_plan}\n\n"
        "## Rollback plan\n\n"
        f"{safety_case.artifacts.rollback_plan}\n\n"
        "## Impact report\n\n"
        f"{safety_case.artifacts.impact_report}\n"
    )


def _render_simulation_markdown(simulation: CounterfactualSimulation | None) -> str:
    if simulation is None:
        return "No synthetic data-level simulation was permitted for this case."
    rows = []
    for outcome in (simulation.baseline, simulation.generated, simulation.unsafe):
        metrics = outcome.metrics
        rows.append(
            "| "
            + " | ".join(
                [
                    outcome.name,
                    f"{metrics.crm_identity_coverage} / {metrics.row_count}",
                    str(metrics.distinct_customers),
                    metrics.gross_revenue,
                    metrics.average_customer_ltv,
                    "PASS" if outcome.passes_identity_invariants else "FAIL",
                ]
            )
            + " |"
        )
    return "\n".join(
        [
            "| Outcome | CRM coverage | Distinct customers | Gross revenue | Average LTV | Invariants |",
            "| --- | ---: | ---: | ---: | ---: | --- |",
            *rows,
        ]
    )


def _json_compatible(value: object) -> object:
    if hasattr(value, "model_dump"):
        return _json_compatible(value.model_dump(mode="json"))
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): _json_compatible(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_compatible(item) for item in value]
    return value
