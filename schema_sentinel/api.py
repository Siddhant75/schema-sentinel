from __future__ import annotations

from datetime import datetime, timezone
from os import environ
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from schema_sentinel.context import (
    ContextProvider,
    FixtureContextProvider,
    context_provider_from_environment,
)
from schema_sentinel.enhancement import NarrativeEnhancer, enhancer_from_environment
from schema_sentinel.fixture import RAW_ORDERS_URN
from schema_sentinel.live_adapters import configured_datahub_writer, configured_github_publisher
from schema_sentinel.models import (
    AnalysisRequest,
    AnalysisRun,
    ApprovalRequest,
    CounterfactualSimulation,
    FindingSeverity,
    MigrationProposal,
    PolicyDecision,
    PolicyFinding,
    PolicyOutcome,
    PublicationReceipt,
    RiskAssessment,
    RiskLevel,
    RunStatus,
    SafetyCase,
    VerificationReceipt,
)
from schema_sentinel.policy import evaluate_policy
from schema_sentinel.safety_case import SafetyCaseStore, build_safety_case
from schema_sentinel.scenarios import SCENARIO_IDS, fixture_context_for_scenario, fixture_precedents
from schema_sentinel.service import (
    ApprovalFailed,
    ApprovalService,
    DataHubWritebackFailed,
    DataHubWriter,
    GitHubPublisher,
)
from schema_sentinel.validation import simulate_northstar_migrations
from schema_sentinel.workflow import generate_artifacts


class UnconfiguredGitHubPublisher:
    def publish_case(self, safety_case: SafetyCase) -> PublicationReceipt:
        raise RuntimeError("GitHub publisher is not configured")


class UnconfiguredDataHubWriter:
    def write_safety_case(self, safety_case: SafetyCase, publication: PublicationReceipt) -> None:
        raise RuntimeError("DataHub writer is not configured")


def create_app(
    github: GitHubPublisher | None = None,
    datahub: DataHubWriter | None = None,
    context_provider: ContextProvider | None = None,
    enhancer: NarrativeEnhancer | None = None,
    safety_case_store: SafetyCaseStore | None = None,
) -> FastAPI:
    app = FastAPI(title="Schema Sentinel")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["POST"],
        allow_headers=["*"],
    )
    runs: dict[str, AnalysisRun] = {}
    approval_service = ApprovalService(
        github=github or configured_github_publisher() or UnconfiguredGitHubPublisher(),
        datahub=datahub or configured_datahub_writer() or UnconfiguredDataHubWriter(),
    )
    resolved_context_provider = context_provider or context_provider_from_environment()
    # Narrative enhancement remains intentionally outside canonical artifacts.
    _ = enhancer or enhancer_from_environment()
    case_store = safety_case_store or SafetyCaseStore(
        environ.get("SAFETY_CASE_DIR", "data/safety-cases")
    )

    @app.post("/api/runs", response_model=AnalysisRun, status_code=status.HTTP_201_CREATED)
    def create_run(request: AnalysisRequest | MigrationProposal) -> AnalysisRun:
        analysis_request = (
            request
            if isinstance(request, AnalysisRequest)
            else AnalysisRequest(scenario_id="identity-break", proposal=request)
        )
        if analysis_request.scenario_id not in SCENARIO_IDS:
            raise HTTPException(status_code=422, detail="Unsupported bounded demo scenario")
        proposal = analysis_request.proposal
        try:
            context = (
                fixture_context_for_scenario(analysis_request.scenario_id)
                if isinstance(resolved_context_provider, FixtureContextProvider)
                else resolved_context_provider.get_context(proposal)
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        if proposal.source_dataset_urn != context.dataset_urn:
            raise HTTPException(status_code=404, detail="Dataset context is not available")
        if proposal.removed_field not in context.fields or proposal.replacement_field not in context.fields:
            raise HTTPException(status_code=422, detail="The proposed fields are not present in the retrieved schema")
        decision = evaluate_policy(proposal, context)
        live_evidence = getattr(resolved_context_provider, "last_evidence_manifest", None)
        simulation = _simulation_for_run(
            resolved_context_provider,
            analysis_request.scenario_id,
            proposal,
        )
        if simulation is None:
            decision = _require_review_without_simulation(decision)
        artifacts = generate_artifacts(proposal, context)
        case = build_safety_case(
            case_id=str(uuid4()),
            scenario_id=analysis_request.scenario_id,
            proposal=proposal,
            context=context,
            decision=decision,
            simulation=simulation,
            artifacts=artifacts,
            created_at=datetime.now(timezone.utc),
            evidence_manifest=live_evidence,
            precedents=fixture_precedents(analysis_request.scenario_id)
            if isinstance(resolved_context_provider, FixtureContextProvider)
            else getattr(resolved_context_provider, "last_precedents", []),
        )
        case_store.write_case(case)
        run = AnalysisRun(
            id=case.id,
            scenario_id=analysis_request.scenario_id,
            proposal=proposal,
            context=context,
            risk=_risk_assessment(decision, context),
            decision=decision,
            artifacts=artifacts,
            evidence_manifest=case.evidence_manifest,
            precedents=case.precedents,
            simulation=simulation,
            safety_case=case,
            status=(
                RunStatus.READY_FOR_APPROVAL
                if decision.outcome is PolicyOutcome.PROPOSE_MIGRATION
                and simulation is not None
                else RunStatus.REVIEW_REQUIRED
            ),
        )
        runs[run.id] = run
        return run

    @app.get("/api/runs/{run_id}/safety-case", response_model=SafetyCase)
    def get_safety_case(run_id: str) -> SafetyCase:
        run = runs.get(run_id)
        if run is None or run.safety_case is None:
            raise HTTPException(status_code=404, detail="Safety case was not found")
        return run.safety_case

    @app.post("/api/runs/{run_id}/approve", response_model=AnalysisRun)
    def approve_run(run_id: str, approval: ApprovalRequest) -> AnalysisRun:
        run = runs.get(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Analysis run was not found")
        if run.status is RunStatus.PUBLISHED:
            return run
        if run.status is not RunStatus.READY_FOR_APPROVAL or run.safety_case is None:
            raise HTTPException(status_code=409, detail="This run is not eligible for publication")
        if approval.acknowledged_case_hash != run.safety_case.case_hash:
            raise HTTPException(status_code=409, detail="Approval must acknowledge the current safety-case hash")
        runs[run_id] = run.model_copy(update={"status": RunStatus.PUBLISHING})
        try:
            publication = approval_service.approve(run.safety_case)
        except DataHubWritebackFailed as error:
            incomplete = run.model_copy(update={
                "status": RunStatus.WRITEBACK_FAILED,
                "publication": error.publication,
            })
            case_store.append_receipt(
                run.id,
                run.safety_case.case_hash,
                "WRITEBACK_FAILED",
                "Draft PR exists but DataHub write-back failed",
            )
            runs[run_id] = incomplete
            return incomplete
        except ApprovalFailed as error:
            runs[run_id] = run
            raise HTTPException(status_code=502, detail=str(error)) from error
        approved = run.model_copy(update={
            "status": RunStatus.PUBLISHED,
            "publication": publication,
        })
        case_store.append_receipt(
            run.id,
            run.safety_case.case_hash,
            "PUBLISHED",
            f"Draft PR created: {publication.pr_url}",
        )
        runs[run_id] = approved
        return approved

    @app.post("/api/runs/{run_id}/retry-writeback", response_model=AnalysisRun)
    def retry_writeback(run_id: str) -> AnalysisRun:
        run = runs.get(run_id)
        if (
            run is None
            or run.safety_case is None
            or run.publication is None
            or run.status is not RunStatus.WRITEBACK_FAILED
        ):
            raise HTTPException(status_code=409, detail="This run has no retryable DataHub write-back")
        try:
            publication = approval_service.retry_writeback(run.safety_case, run.publication)
        except DataHubWritebackFailed as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        recovered = run.model_copy(update={
            "status": RunStatus.PUBLISHED,
            "publication": publication,
        })
        case_store.append_receipt(
            run.id,
            run.safety_case.case_hash,
            "WRITEBACK_RECOVERED",
            "DataHub write-back completed after retry",
        )
        runs[run_id] = recovered
        return recovered

    @app.post("/api/runs/{run_id}/verify", response_model=AnalysisRun)
    def verify_run(run_id: str) -> AnalysisRun:
        run = runs.get(run_id)
        if run is None or run.safety_case is None:
            raise HTTPException(status_code=404, detail="Analysis run was not found")
        if run.status is not RunStatus.PUBLISHED:
            raise HTTPException(status_code=409, detail="Only published safety cases can be verified")
        passed = bool(run.simulation and run.simulation.generated.passes_identity_invariants)
        receipt = VerificationReceipt(
            recorded_at=datetime.now(timezone.utc),
            case_hash=run.safety_case.case_hash,
            status="VERIFIED" if passed else "VERIFICATION_FAILED",
            summary="DuckDB identity invariants passed" if passed else "DuckDB identity invariants failed",
        )
        case_store.append_receipt(run.id, receipt.case_hash, receipt.status, receipt.summary)
        verified = run.model_copy(update={
            "status": RunStatus.VERIFIED if passed else RunStatus.VERIFICATION_FAILED,
            "verification_receipts": [*run.verification_receipts, receipt],
        })
        runs[run_id] = verified
        return verified

    frontend = Path(__file__).resolve().parent.parent / "web" / "dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="review-console")

    return app


app = create_app()


def _risk_assessment(decision: PolicyDecision, context: object) -> RiskAssessment:
    context_assets = getattr(context, "downstream_assets", [])
    return RiskAssessment(
        level=decision.risk_level,
        reasons=[finding.explanation for finding in decision.findings],
        impacted_assets=context_assets if decision.risk_level is not RiskLevel.LOW else [],
    )


def _simulation_for_run(
    context_provider: ContextProvider,
    scenario_id: str,
    proposal: MigrationProposal,
) -> CounterfactualSimulation | None:
    if scenario_id == "insufficient-context":
        return None
    if isinstance(context_provider, FixtureContextProvider):
        return simulate_northstar_migrations()
    is_explicit_northstar_fixture = (
        environ.get("SCHEMA_SENTINEL_SIMULATION_MODE") == "northstar"
        and scenario_id == "identity-break"
        and proposal.source_dataset_urn == RAW_ORDERS_URN
        and proposal.removed_field == "customer_id"
        and proposal.replacement_field == "shopper_id"
    )
    return simulate_northstar_migrations() if is_explicit_northstar_fixture else None


def _require_review_without_simulation(decision: PolicyDecision) -> PolicyDecision:
    if decision.outcome is PolicyOutcome.REVIEW_REQUIRED:
        return decision
    finding = PolicyFinding(
        rule_id="LIVE_SIMULATION_UNAVAILABLE",
        severity=FindingSeverity.HIGH,
        explanation=(
            "Live catalog metadata identifies the impact, but no supported data-level "
            "simulation was authorized for this proposal."
        ),
        evidence_ids=[],
        remediation=(
            "Validate against a supported execution fixture before approving publication."
        ),
    )
    return decision.model_copy(update={
        "outcome": PolicyOutcome.REVIEW_REQUIRED,
        "publication_allowed": False,
        "findings": [*decision.findings, finding],
    })
