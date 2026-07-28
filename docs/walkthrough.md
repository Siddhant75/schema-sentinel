# Static walkthrough — the Schema Sentinel safety case

1. **Choose a bounded scenario.** `identity-break` is a governed CRM UUID replaced by a product shopper ID. `safe-rename` is semantically compatible. `insufficient-context` intentionally lacks governance evidence.
2. **Read the evidence before the advice.** DataHub MCP contributes schema, field lineage, ownership, glossary/runbook context, and a synthetic precedent. The case stores references, retrieval timestamps, redacted queries, and SHA-256 fingerprints—not raw live catalog payloads in a PR.
3. **See deterministic controls.** The versioned policy emits cited findings for identifier removal, downstream field lineage, semantic/type incompatibility, compatibility mapping, and missing evidence. Missing evidence returns `REVIEW_REQUIRED`, not a reassuring number.
4. **Inspect the counterfactual.** Northstar’s fixture maps two shopper IDs to one CRM customer. The generated bridge preserves CRM coverage, two customers, $194.49 revenue, and $97.25 average customer LTV. Direct substitution has zero CRM coverage, three apparent customers, and $64.83 average LTV.
5. **Review generated work.** SQL, dbt regression YAML, migration/rollback plan, impact report, PR body, artifact hashes, and Markdown/JSON case are visible and deterministic.
6. **Publish only with exact-hash approval.** The API rejects a stale hash. With guarded allowlisted credentials it creates Git blobs/tree/commit/branch/draft PR, then writes the DataHub reference. A write-back failure is visible as `WRITEBACK_FAILED` and never hides the PR.
7. **Verify after merge.** `python -m schema_sentinel.watch` validates the canonical hash and append-only receipt. The GitHub Actions template uploads that receipt and can update DataHub only when credentials are intentionally configured.

For an artifact-only review, see [the completed run](../examples/completed-run.md).
