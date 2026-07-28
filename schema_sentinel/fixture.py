from schema_sentinel.models import FieldContext, NorthstarContext


RAW_ORDERS_URN = "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)"


def northstar_context() -> NorthstarContext:
    return NorthstarContext(
        dataset_urn=RAW_ORDERS_URN,
        fields={
            "customer_id": FieldContext(
                name="customer_id",
                data_type="uuid",
                semantic_meaning="Customer Identifier: CRM UUID",
            ),
            "shopper_id": FieldContext(
                name="shopper_id",
                data_type="bigint",
                semantic_meaning="Commerce platform numeric shopper identifier",
            ),
        },
        downstream_assets=[
            "dbt.stg_orders",
            "dbt.fct_orders",
            "dbt.customer_ltv",
            "looker.executive_revenue_dashboard",
        ],
        owner="urn:li:corpuser:maya-data-platform",
        glossary_term="Customer Identifier",
        runbook_document="Northstar customer identity migration runbook",
        field_lineage={"customer_id": ["dbt.stg_orders.customer_id"]},
        identity_bridge_dataset="postgres.customer_identity_map",
    )
