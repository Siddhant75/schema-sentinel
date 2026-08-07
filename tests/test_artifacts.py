from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import MigrationProposal
from schema_sentinel.scenarios import fixture_context_for_scenario
from schema_sentinel.workflow import generate_artifacts


def test_generator_creates_stable_compatibility_migration_bundle() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="acme/analytics",
    )

    artifacts = generate_artifacts(proposal, northstar_context())

    assert artifacts.compatibility_sql == (
        "select\n"
        "  orders.order_id,\n"
        "  identity_map.customer_id,\n"
        "  orders.order_total\n"
        "from {{ source('postgres', 'raw_orders') }} as orders\n"
        "join {{ source('postgres', 'customer_identity_map') }} as identity_map\n"
        "  on orders.shopper_id = identity_map.shopper_id\n"
    )
    assert artifacts.dbt_test == (
        "version: 2\n"
        "models:\n"
        "  - name: customer_identity_compat\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        tests:\n"
        "          - not_null\n"
        "          - relationships:\n"
        "              arguments:\n"
        "                to: ref('customer_identity_map')\n"
        "                field: customer_id\n"
    )
    assert artifacts.migration_plan.startswith("1. Create a compatibility model")
    assert "Rollback: restore the previous raw_orders contract" in artifacts.rollback_plan
    assert "HIGH-RISK schema migration" in artifacts.pr_body


def test_generated_dbt_test_is_valid_yaml() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="acme/analytics",
    )

    parsed = yaml.safe_load(generate_artifacts(proposal, northstar_context()).dbt_test)

    assert parsed["models"][0]["name"] == "customer_identity_compat"
    assert parsed["models"][0]["columns"][0]["tests"] == [
        "not_null",
        {
            "relationships": {
                "arguments": {
                    "to": "ref('customer_identity_map')",
                    "field": "customer_id",
                }
            }
        },
    ]


def test_semantically_equivalent_rename_does_not_claim_a_high_risk_bridge() -> None:
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="crm_customer_id",
        repository="acme/analytics",
    )

    artifacts = generate_artifacts(proposal, fixture_context_for_scenario("safe-rename"))

    assert "orders.customer_id as crm_customer_id" in artifacts.compatibility_sql
    assert "customer_identity_map" not in artifacts.compatibility_sql
    assert artifacts.dbt_test.endswith("          - not_null\n")
    assert "semantic rename" in artifacts.migration_plan.lower()
    assert "HIGH-RISK" not in artifacts.pr_body
import yaml
