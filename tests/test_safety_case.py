from datetime import datetime, timezone
import hashlib
import json

import pytest

from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import MigrationProposal
from schema_sentinel.policy import evaluate_policy
from schema_sentinel.safety_case import (
    SafetyCaseStore,
    build_safety_case,
    render_safety_case_markdown,
)
from schema_sentinel.validation import simulate_northstar_migrations
from schema_sentinel.workflow import generate_artifacts


def _proposal() -> MigrationProposal:
    return MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="northstar/analytics",
    )


def test_safety_case_hash_is_deterministic_and_persists_immutable_files(tmp_path) -> None:
    proposal = _proposal()
    context = northstar_context()
    case = build_safety_case(
        case_id="case-001",
        scenario_id="identity-break",
        proposal=proposal,
        context=context,
        decision=evaluate_policy(proposal, context),
        simulation=simulate_northstar_migrations(),
        artifacts=generate_artifacts(proposal, context),
        created_at=datetime(2026, 7, 28, tzinfo=timezone.utc),
    )

    same_case = build_safety_case(
        case_id="case-001",
        scenario_id="identity-break",
        proposal=proposal,
        context=context,
        decision=evaluate_policy(proposal, context),
        simulation=simulate_northstar_migrations(),
        artifacts=generate_artifacts(proposal, context),
        created_at=datetime(2026, 7, 28, tzinfo=timezone.utc),
    )
    store = SafetyCaseStore(tmp_path)

    assert case.case_hash == same_case.case_hash
    written = store.write_case(case)
    stored = json.loads(written.json_path.read_text(encoding="utf-8"))
    assert stored["case_hash"] == case.case_hash
    serialized_payload = {
        key: value for key, value in stored.items() if key != "case_hash"
    }
    independently_recomputed_hash = hashlib.sha256(
        json.dumps(
            serialized_payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    assert stored["case_hash"] == independently_recomputed_hash
    assert stored["artifacts"]["compatibility_sql"] == case.artifacts.compatibility_sql
    assert written.markdown_path.is_file()
    with pytest.raises(FileExistsError):
        store.write_case(case)


def test_safety_case_receipts_append_without_rewriting_the_case(tmp_path) -> None:
    proposal = _proposal()
    context = northstar_context()
    case = build_safety_case(
        case_id="case-002",
        scenario_id="identity-break",
        proposal=proposal,
        context=context,
        decision=evaluate_policy(proposal, context),
        simulation=simulate_northstar_migrations(),
        artifacts=generate_artifacts(proposal, context),
        created_at=datetime(2026, 7, 28, tzinfo=timezone.utc),
    )
    store = SafetyCaseStore(tmp_path)
    written = store.write_case(case)
    original = written.json_path.read_bytes()

    receipt = store.append_receipt(case.id, case.case_hash, "VERIFIED", "DuckDB invariants passed")

    assert receipt.is_file()
    assert written.json_path.read_bytes() == original


def test_readable_safety_case_carries_the_full_judge_evidence_contract() -> None:
    proposal = _proposal()
    context = northstar_context()
    case = build_safety_case(
        case_id="case-judge-evidence",
        scenario_id="identity-break",
        proposal=proposal,
        context=context,
        decision=evaluate_policy(proposal, context),
        simulation=simulate_northstar_migrations(),
        artifacts=generate_artifacts(proposal, context),
        created_at=datetime(2026, 7, 28, tzinfo=timezone.utc),
    )

    markdown = render_safety_case_markdown(case)

    assert f"`{case.case_hash}`" in markdown
    assert "## Evidence provenance" in markdown
    assert "fixture.list_schema_fields" in markdown
    assert "## Counterfactual simulation" in markdown
    assert "0 / 3" in markdown
    assert "## Generated artifact hashes" in markdown
    assert "## Migration plan" in markdown
    assert case.artifacts.migration_plan in markdown
    assert "## Rollback plan" in markdown
    assert case.artifacts.rollback_plan in markdown
    assert "## Impact report" in markdown
    assert case.artifacts.impact_report in markdown
