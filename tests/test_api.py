from fastapi.testclient import TestClient

from schema_sentinel.api import create_app
from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import PublicationReceipt
from schema_sentinel.safety_case import SafetyCaseStore


def test_create_run_returns_high_risk_evidence_and_artifacts() -> None:
    client = TestClient(create_app())

    response = client.post(
        "/api/runs",
        json={
            "source_dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
            "removed_field": "customer_id",
            "replacement_field": "shopper_id",
            "repository": "acme/analytics",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["risk"]["level"] == "HIGH"
    assert body["risk"]["impacted_assets"][-1] == "looker.executive_revenue_dashboard"
    assert body["context"]["owner"] == "urn:li:corpuser:maya-data-platform"
    assert body["context"]["glossary_term"] == "Customer Identifier"
    assert "customer_identity_map" in body["artifacts"]["compatibility_sql"]
    assert body["status"] == "READY_FOR_APPROVAL"


def test_create_run_accepts_a_schema_valid_non_fixed_field_pair() -> None:
    client = TestClient(create_app())

    response = client.post(
        "/api/runs",
        json={
            "source_dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
            "removed_field": "shopper_id",
            "replacement_field": "customer_id",
            "repository": "acme/analytics",
        },
    )

    assert response.status_code == 201
    assert response.json()["proposal"]["removed_field"] == "shopper_id"


def test_create_run_rejects_unknown_field_with_validation_error() -> None:
    client = TestClient(create_app(), raise_server_exceptions=False)

    response = client.post(
        "/api/runs",
        json={
            "source_dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
            "removed_field": "customer_id",
            "replacement_field": "unknown_id",
            "repository": "acme/analytics",
        },
    )

    assert response.status_code == 422


def test_create_run_rejects_an_unbounded_scenario() -> None:
    client = TestClient(create_app())

    response = client.post(
        "/api/runs",
        json={
            "scenario_id": "invented-scenario",
            "proposal": {
                "source_dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
                "removed_field": "customer_id",
                "replacement_field": "shopper_id",
                "repository": "acme/analytics",
            },
        },
    )

    assert response.status_code == 422


def test_api_allows_the_vite_review_console_origin() -> None:
    app = create_app()
    client = TestClient(app)

    response = client.options(
        "/api/runs",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_api_serves_the_compiled_review_console() -> None:
    client = TestClient(create_app())

    response = client.get("/")

    assert response.status_code == 200
    assert "<div id=\"root\"></div>" in response.text


def test_identity_break_creates_an_immutable_hashed_safety_case(tmp_path) -> None:
    client = TestClient(create_app(safety_case_store=SafetyCaseStore(tmp_path)))

    response = client.post(
        "/api/runs",
        json={
            "scenario_id": "identity-break",
            "proposal": {
                "source_dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
                "removed_field": "customer_id",
                "replacement_field": "shopper_id",
                "repository": "acme/analytics",
            },
        },
    )

    assert response.status_code == 201
    run = response.json()
    assert run["status"] == "READY_FOR_APPROVAL"
    assert run["decision"]["risk_level"] == "HIGH"
    assert run["simulation"]["generated"]["passes_identity_invariants"] is True
    assert run["simulation"]["unsafe"]["metrics"]["crm_identity_coverage"] == 0
    assert len(run["safety_case"]["case_hash"]) == 64

    case_response = client.get(f"/api/runs/{run['id']}/safety-case")
    assert case_response.status_code == 200
    assert case_response.json()["case_hash"] == run["safety_case"]["case_hash"]


def test_insufficient_context_fails_closed_without_a_simulation(tmp_path) -> None:
    client = TestClient(create_app(safety_case_store=SafetyCaseStore(tmp_path)))

    response = client.post(
        "/api/runs",
        json={
            "scenario_id": "insufficient-context",
            "proposal": {
                "source_dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
                "removed_field": "customer_id",
                "replacement_field": "shopper_id",
                "repository": "acme/analytics",
            },
        },
    )

    assert response.status_code == 201
    assert response.json()["status"] == "REVIEW_REQUIRED"
    assert response.json()["risk"]["level"] is None
    assert response.json()["simulation"] is None


class _LiveNorthstarContextProvider:
    """A live-shaped provider whose context came from outside fixture mode."""

    last_precedents = []

    def get_context(self, proposal):
        return northstar_context()


def test_seeded_live_northstar_requires_explicit_simulation_opt_in(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.delenv("SCHEMA_SENTINEL_SIMULATION_MODE", raising=False)
    client = TestClient(create_app(
        context_provider=_LiveNorthstarContextProvider(),
        safety_case_store=SafetyCaseStore(tmp_path),
    ))

    response = client.post(
        "/api/runs",
        json={
            "scenario_id": "identity-break",
            "proposal": {
                "source_dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
                "removed_field": "customer_id",
                "replacement_field": "shopper_id",
                "repository": "acme/analytics",
            },
        },
    )

    run = response.json()
    assert response.status_code == 201
    assert run["simulation"] is None
    assert run["status"] == "REVIEW_REQUIRED"
    assert run["decision"]["outcome"] == "REVIEW_REQUIRED"
    assert run["decision"]["publication_allowed"] is False
    assert run["decision"]["findings"][-1]["rule_id"] == "LIVE_SIMULATION_UNAVAILABLE"


def test_explicit_seeded_northstar_mode_completes_the_live_evidence_loop(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("SCHEMA_SENTINEL_SIMULATION_MODE", "northstar")
    client = TestClient(create_app(
        context_provider=_LiveNorthstarContextProvider(),
        safety_case_store=SafetyCaseStore(tmp_path),
    ))

    response = client.post(
        "/api/runs",
        json={
            "scenario_id": "identity-break",
            "proposal": {
                "source_dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
                "removed_field": "customer_id",
                "replacement_field": "shopper_id",
                "repository": "acme/analytics",
            },
        },
    )

    run = response.json()
    assert response.status_code == 201
    assert run["status"] == "READY_FOR_APPROVAL"
    assert run["decision"]["outcome"] == "PROPOSE_MIGRATION"
    assert run["simulation"]["generated"]["passes_identity_invariants"] is True
    assert run["simulation"]["unsafe"]["metrics"]["crm_identity_coverage"] == 0


class _GithubPublisher:
    def publish_case(self, safety_case):
        return PublicationReceipt(
            pr_url="https://github.com/acme/analytics/pull/1",
            branch=f"schema-sentinel/{safety_case.id}",
            commit_sha="commit-1",
        )


class _DataHubWriter:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def write_safety_case(self, safety_case, publication) -> None:
        self.calls.append(publication.pr_url)


def test_approval_requires_the_current_hash_then_allows_verification(tmp_path) -> None:
    writer = _DataHubWriter()
    client = TestClient(create_app(
        github=_GithubPublisher(),
        datahub=writer,
        safety_case_store=SafetyCaseStore(tmp_path),
    ))
    run = client.post(
        "/api/runs",
        json={
            "scenario_id": "identity-break",
            "proposal": {
                "source_dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
                "removed_field": "customer_id",
                "replacement_field": "shopper_id",
                "repository": "acme/analytics",
            },
        },
    ).json()

    stale = client.post(f"/api/runs/{run['id']}/approve", json={"acknowledged_case_hash": "0" * 64})
    assert stale.status_code == 409
    assert writer.calls == []

    approved = client.post(
        f"/api/runs/{run['id']}/approve",
        json={"acknowledged_case_hash": run["safety_case"]["case_hash"]},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "PUBLISHED"
    assert writer.calls == ["https://github.com/acme/analytics/pull/1"]

    verified = client.post(f"/api/runs/{run['id']}/verify")
    assert verified.status_code == 200
    assert verified.json()["status"] == "VERIFIED"
    assert verified.json()["verification_receipts"][-1]["case_hash"] == run["safety_case"]["case_hash"]
