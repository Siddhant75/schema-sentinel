from schema_sentinel.models import MigrationProposal
from schema_sentinel.workflow import diff_proposal_against_context
from schema_sentinel.fixture import northstar_context


def test_diff_marks_removed_customer_identifier_and_replacement_type() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="acme/analytics",
    )

    diff = diff_proposal_against_context(proposal, northstar_context())

    assert diff.removed_field_type == "uuid"
    assert diff.replacement_field_type == "bigint"
    assert diff.is_identifier_replacement is True
    assert diff.meaning_changed is True
