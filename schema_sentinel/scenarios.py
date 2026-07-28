"""Bounded synthetic scenarios used by the self-hosted demonstration."""

from __future__ import annotations

from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import FieldContext, NorthstarContext, Precedent


SCENARIO_IDS = ("identity-break", "safe-rename", "insufficient-context")


def fixture_context_for_scenario(scenario_id: str) -> NorthstarContext:
    context = northstar_context()
    if scenario_id == "identity-break":
        return context
    if scenario_id == "safe-rename":
        fields = dict(context.fields)
        fields["crm_customer_id"] = FieldContext(
            name="crm_customer_id",
            data_type="uuid",
            semantic_meaning="Customer Identifier: CRM UUID",
        )
        return context.model_copy(update={"fields": fields})
    if scenario_id == "insufficient-context":
        return context.model_copy(update={"glossary_term": "", "field_lineage": {"customer_id": []}})
    raise ValueError(f"Unsupported fixture scenario {scenario_id!r}")


def fixture_precedents(scenario_id: str) -> list[Precedent]:
    if scenario_id == "identity-break":
        return [Precedent(
            title="Northstar CRM identity compatibility migration",
            source_urn="urn:li:document:northstar-crm-identity-precedent",
            relevance="A prior approved migration preserved CRM identity through customer_identity_map.",
        )]
    return []
