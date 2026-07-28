import json

from schema_sentinel.enhancement import (
    GeminiNarrativeEnhancer,
    NoopNarrativeEnhancer,
    enhancer_from_environment,
)
from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import MigrationProposal
from schema_sentinel.workflow import generate_artifacts


class RecordingGeminiTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []

    def post_json(self, url: str, payload: dict[str, object]) -> dict[str, object]:
        self.calls.append((url, payload))
        return {
            "candidates": [{
                "content": {"parts": [{"text": json.dumps({
                    "migration_plan": "A clearer migration plan.",
                    "rollback_plan": "A clearer rollback plan.",
                    "impact_report": "A clearer impact report.",
                    "pr_body": "A clearer pull request body."
                })}]}
            }]
        }


def test_missing_gemini_key_keeps_the_deterministic_artifacts() -> None:
    assert isinstance(enhancer_from_environment({}), NoopNarrativeEnhancer)


def test_gemini_can_only_rewrite_narrative_artifacts() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="northstar/analytics",
    )
    original = generate_artifacts(proposal, northstar_context())
    transport = RecordingGeminiTransport()

    enhanced = GeminiNarrativeEnhancer("test-key", transport).enhance(original)

    assert enhanced.compatibility_sql == original.compatibility_sql
    assert enhanced.dbt_test == original.dbt_test
    assert enhanced.impact_report == "A clearer impact report."
    assert transport.calls[0][0].endswith("?key=test-key")
