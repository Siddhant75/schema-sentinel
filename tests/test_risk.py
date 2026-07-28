from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import FieldContext, MigrationProposal, RiskLevel
from schema_sentinel.workflow import assess_risk


def test_customer_identifier_replacement_with_downstream_lineage_is_high_risk() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="acme/analytics",
    )

    assessment = assess_risk(proposal, northstar_context())

    assert assessment.level is RiskLevel.HIGH
    assert assessment.reasons == [
        "customer_id is a governed customer identifier with downstream field lineage.",
        "shopper_id changes both the identifier type and documented meaning.",
    ]
    assert assessment.impacted_assets == [
        "dbt.stg_orders",
        "dbt.fct_orders",
        "dbt.customer_ltv",
        "looker.executive_revenue_dashboard",
    ]


def test_identifier_change_without_field_lineage_is_not_high_risk() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="acme/analytics",
    )
    context = northstar_context().model_copy(update={"field_lineage": {"customer_id": []}})

    assert assess_risk(proposal, context).level is not RiskLevel.HIGH


def test_identifier_change_with_matching_replacement_type_is_not_high_risk() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="acme/analytics",
    )
    context = northstar_context()
    fields = dict(context.fields)
    fields["shopper_id"] = FieldContext(
        name="shopper_id",
        data_type="uuid",
        semantic_meaning="Commerce platform numeric shopper identifier",
    )

    assert assess_risk(proposal, context.model_copy(update={"fields": fields})).level is not RiskLevel.HIGH
