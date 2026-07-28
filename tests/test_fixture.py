from schema_sentinel.fixture import northstar_context


def test_northstar_fixture_contains_governance_and_lineage_evidence() -> None:
    context = northstar_context()

    assert context.owner == "urn:li:corpuser:maya-data-platform"
    assert context.glossary_term == "Customer Identifier"
    assert context.runbook_document == "Northstar customer identity migration runbook"
    assert context.field_lineage["customer_id"] == ["dbt.stg_orders.customer_id"]
    assert context.identity_bridge_dataset == "postgres.customer_identity_map"
