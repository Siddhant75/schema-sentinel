# Completed safety case — Northstar identity break

**Proposal:** remove `customer_id` (CRM UUID) from `postgres.raw_orders / PROD`, use `shopper_id` (product bigint), and target `northstar/analytics`.

## Decision

`HIGH / PROPOSE_MIGRATION`

- `GOVERNED_IDENTIFIER_REMOVAL`
- `DOWNSTREAM_FIELD_LINEAGE`
- `SEMANTIC_OR_TYPE_INCOMPATIBILITY`
- `COMPATIBILITY_BRIDGE_REQUIRED`

The safety case cites the Customer Identifier glossary term, identity migration runbook, direct field lineage, owner, and Northstar’s earlier compatibility migration precedent.

## Counterfactual evidence

| Variant | CRM coverage | Customers | Revenue | Average customer LTV | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| Baseline CRM contract | 3 / 3 | 2 | $194.49 | $97.25 | Reference |
| Generated `customer_identity_map` bridge | 3 / 3 | 2 | $194.49 | $97.25 | Pass |
| Direct `shopper_id` substitution | 0 / 3 | 3 | $194.49 | $64.83 | Rejected |

This is synthetic data only. Schema Sentinel does not make numerical claims for a live catalog unless an explicitly supported simulation source exists.

## Controlled delivery record

The generated GitHub branch contains the compatibility SQL, dbt test, case Markdown, and canonical case JSON. Its SHA-256 case hash must be acknowledged by the reviewer. GitHub publication completes before the non-sensitive DataHub case reference. A later verification receipt records the post-merge DuckDB result without rewriting the original case.
