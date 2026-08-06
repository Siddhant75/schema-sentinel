from schema_sentinel.models import (
    MigrationProposal,
    NorthstarContext,
    ArtifactBundle,
    RiskAssessment,
    RiskLevel,
    SchemaDiff,
)


def diff_proposal_against_context(
    proposal: MigrationProposal, context: NorthstarContext
) -> SchemaDiff:
    removed = context.fields[proposal.removed_field]
    replacement = context.fields[proposal.replacement_field]
    return SchemaDiff(
        removed_field_type=removed.data_type,
        replacement_field_type=replacement.data_type,
        is_identifier_replacement="identifier" in removed.semantic_meaning.lower(),
        meaning_changed=removed.semantic_meaning != replacement.semantic_meaning,
    )


def assess_risk(
    proposal: MigrationProposal, context: NorthstarContext
) -> RiskAssessment:
    diff = diff_proposal_against_context(proposal, context)
    has_removed_field_lineage = bool(context.field_lineage.get(proposal.removed_field))
    type_changed = diff.removed_field_type != diff.replacement_field_type
    if (
        diff.is_identifier_replacement
        and has_removed_field_lineage
        and type_changed
        and diff.meaning_changed
        and context.downstream_assets
    ):
        return RiskAssessment(
            level=RiskLevel.HIGH,
            reasons=[
                f"{proposal.removed_field} is a governed customer identifier with downstream field lineage.",
                f"{proposal.replacement_field} changes both the identifier type and documented meaning.",
            ],
            impacted_assets=context.downstream_assets,
        )
    return RiskAssessment(level=RiskLevel.LOW, reasons=[], impacted_assets=[])


def generate_artifacts(
    proposal: MigrationProposal, context: NorthstarContext
) -> ArtifactBundle:
    assessment = assess_risk(proposal, context)
    diff = diff_proposal_against_context(proposal, context)
    is_semantic_rename = (
        not diff.meaning_changed
        and diff.removed_field_type == diff.replacement_field_type
    )
    if is_semantic_rename:
        compatibility_sql = (
            "select\n"
            "  orders.order_id,\n"
            f"  orders.{proposal.removed_field} as {proposal.replacement_field},\n"
            "  orders.order_total\n"
            "from {{ source('postgres', 'raw_orders') }} as orders\n"
        )
        dbt_test = (
            "version: 2\n"
            "models:\n"
            "  - name: customer_identity_compat\n"
            "    columns:\n"
            f"      - name: {proposal.replacement_field}\n"
            "        tests:\n"
            "          - not_null\n"
        )
        migration_plan = (
            f"1. Add {proposal.replacement_field} as a semantic rename of {proposal.removed_field}.\n"
            "2. Keep the compatibility alias while downstream consumers adopt the new name.\n"
            "3. Run the not-null regression test before removing the old alias."
        )
        rollback_plan = (
            f"Rollback: restore {proposal.removed_field} as the public compatibility alias "
            f"and keep {proposal.replacement_field} unchanged."
        )
        impact_report = (
            f"LOW risk: {proposal.removed_field} is a semantically equivalent rename to "
            f"{proposal.replacement_field}."
        )
        pr_body = (
            "## Controlled schema rename\n\n"
            f"{impact_report}\n\n"
            "The generated alias and not-null regression test preserve the contract during rollout."
        )
    else:
        compatibility_sql = (
            "select\n"
            "  orders.order_id,\n"
            f"  identity_map.{proposal.removed_field},\n"
            "  orders.order_total\n"
            "from {{ source('postgres', 'raw_orders') }} as orders\n"
            "join {{ source('postgres', 'customer_identity_map') }} as identity_map\n"
            f"  on orders.{proposal.replacement_field} = identity_map.{proposal.replacement_field}\n"
        )
        dbt_test = (
            "version: 2\n"
            "models:\n"
            "  - name: customer_identity_compat\n"
            "    columns:\n"
            f"      - name: {proposal.removed_field}\n"
            "        tests:\n"
            "          - not_null\n"
            "          - relationships:\n"
            "              arguments:\n"
            "                to: ref('customer_identity_map')\n"
            f"                field: {proposal.removed_field}\n"
        )
        migration_plan = (
            "1. Create a compatibility model that maps shopper_id through customer_identity_map.\n"
            "2. Validate customer_id coverage before updating downstream models.\n"
            "3. Migrate downstream consumers after the compatibility model is deployed."
        )
        rollback_plan = (
            "Rollback: restore the previous raw_orders contract and remove the compatibility model "
            "only after downstream consumers are restored."
        )
        impact_report = (
            f"{assessment.level.value} risk: {proposal.removed_field} affects "
            + ", ".join(assessment.impacted_assets)
            + "."
        )
        pr_body = (
            f"## HIGH-RISK schema migration\n\n{impact_report}\n\n"
            "This draft preserves the CRM customer identifier through the documented identity bridge."
        )
    return ArtifactBundle(
        compatibility_sql=compatibility_sql,
        dbt_test=dbt_test,
        migration_plan=migration_plan,
        rollback_plan=rollback_plan,
        impact_report=impact_report,
        pr_body=pr_body,
    )
