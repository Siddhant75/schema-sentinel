import json
from datetime import datetime, timezone

from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import MigrationProposal
from schema_sentinel.policy import evaluate_policy
from schema_sentinel.safety_case import SafetyCaseStore, build_safety_case
from schema_sentinel.validation import simulate_northstar_migrations
from schema_sentinel.watch import main
from schema_sentinel.workflow import generate_artifacts


def test_watch_verifies_the_case_hash_and_writes_a_receipt(tmp_path) -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="acme/analytics",
    )
    context = northstar_context()
    safety_case = build_safety_case(
        case_id="watch-case",
        scenario_id="identity-break",
        proposal=proposal,
        context=context,
        decision=evaluate_policy(proposal, context),
        simulation=simulate_northstar_migrations(),
        artifacts=generate_artifacts(proposal, context),
        created_at=datetime(2026, 7, 28, tzinfo=timezone.utc),
    )
    case_path = SafetyCaseStore(tmp_path / "cases").write_case(safety_case).json_path
    receipt_path = tmp_path / "receipt.json"

    result = main(["--case", str(case_path), "--receipt", str(receipt_path)])

    assert result == 0
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["status"] == "VERIFIED"
    assert receipt["case_hash"] == safety_case.case_hash
    assert receipt["dbt_validation"] == {
        "model": "customer_identity_compat",
        "seed_status": "PASSED",
        "build_status": "PASSED",
    }


def test_watch_rejects_a_tampered_case(tmp_path) -> None:
    case_path = tmp_path / "case.json"
    case_path.write_text('{"case_hash":"not-a-real-hash"}', encoding="utf-8")

    result = main(["--case", str(case_path), "--receipt", str(tmp_path / "receipt.json")])

    assert result == 2


def test_watch_never_overwrites_an_existing_receipt(tmp_path) -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="acme/analytics",
    )
    context = northstar_context()
    safety_case = build_safety_case(
        case_id="append-only-watch-case",
        scenario_id="identity-break",
        proposal=proposal,
        context=context,
        decision=evaluate_policy(proposal, context),
        simulation=simulate_northstar_migrations(),
        artifacts=generate_artifacts(proposal, context),
        created_at=datetime(2026, 7, 28, tzinfo=timezone.utc),
    )
    case_path = SafetyCaseStore(tmp_path / "cases").write_case(safety_case).json_path
    receipt_path = tmp_path / "receipt.json"

    assert main(["--case", str(case_path), "--receipt", str(receipt_path)]) == 0
    original = receipt_path.read_bytes()
    assert main(["--case", str(case_path), "--receipt", str(receipt_path)]) == 2
    assert receipt_path.read_bytes() == original
