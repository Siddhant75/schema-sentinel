import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { App, type SchemaSentinelClient } from "./App";

const completedRun = {
  id: "run-123",
  scenario_id: "identity-break",
  proposal: {
    source_dataset_urn: "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
    removed_field: "customer_id",
    replacement_field: "shopper_id",
    repository: "northstar/analytics"
  },
  risk: {
    level: "HIGH",
    reasons: ["customer_id is governed as a customer identifier."],
    impacted_assets: ["fct_orders", "customer_ltv", "Executive Revenue Dashboard"]
  },
  decision: {
    outcome: "PROPOSE_MIGRATION",
    risk_level: "HIGH",
    publication_allowed: true,
    policy_version: "2026-07-28.1",
    findings: [{
      rule_id: "COMPATIBILITY_BRIDGE_REQUIRED",
      severity: "HIGH",
      explanation: "Use postgres.customer_identity_map to preserve CRM identity during migration.",
      evidence_ids: ["evidence.runbook"],
      remediation: "Generate and test a compatibility model before downstream migration."
    }]
  },
  context: {
    dataset_urn: "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
    fields: {
      customer_id: { name: "customer_id", data_type: "uuid", semantic_meaning: "Customer Identifier: CRM UUID" },
      shopper_id: { name: "shopper_id", data_type: "bigint", semantic_meaning: "Commerce platform numeric shopper identifier" }
    },
    downstream_assets: ["stg_orders", "fct_orders", "customer_ltv"],
    owner: "urn:li:corpuser:maya-data-platform",
    glossary_term: "Customer Identifier",
    runbook_document: "Northstar customer identity migration runbook",
    field_lineage: { customer_id: ["stg_orders.customer_id"] },
    identity_bridge_dataset: "postgres.customer_identity_map"
  },
  evidence_manifest: [{
    id: "evidence.field_lineage",
    tool: "fixture.get_lineage",
    source_urns: ["urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)"],
    retrieved_at: "2026-07-28T00:00:00Z",
    query: { field: "customer_id" },
    payload_sha256: "a".repeat(64)
  }],
  precedents: [{
    title: "Northstar CRM identity compatibility migration",
    source_urn: "urn:li:document:northstar-crm-identity-precedent",
    relevance: "A prior migration preserved CRM identity."
  }],
  simulation: {
    baseline: { name: "Baseline CRM identity", passes_identity_invariants: true, explanation: "baseline", metrics: { row_count: 3, crm_identity_coverage: 3, distinct_customers: 2, gross_revenue: "194.49", average_customer_ltv: "97.25" } },
    generated: { name: "Generated compatibility bridge", passes_identity_invariants: true, explanation: "safe", metrics: { row_count: 3, crm_identity_coverage: 3, distinct_customers: 2, gross_revenue: "194.49", average_customer_ltv: "97.25" } },
    unsafe: { name: "Unsafe direct substitution", passes_identity_invariants: false, explanation: "unsafe", metrics: { row_count: 3, crm_identity_coverage: 0, distinct_customers: 3, gross_revenue: "194.49", average_customer_ltv: "64.83" } }
  },
  artifacts: {
    compatibility_sql: "select map.customer_id from customer_identity_map as map",
    dbt_test: "version: 2\nmodels: []",
    migration_plan: "Deploy the compatibility view first.",
    rollback_plan: "Restore customer_id from customer_identity_map.",
    impact_report: "Three downstream assets require safe migration.",
    pr_body: "## Schema Sentinel migration"
  },
  safety_case: { case_hash: "b".repeat(64) },
  publication: null,
  verification_receipts: [],
  status: "READY_FOR_APPROVAL"
};

function client(): SchemaSentinelClient {
  return {
    createRun: vi.fn().mockResolvedValue(completedRun),
    approveRun: vi.fn().mockResolvedValue({
      ...completedRun,
      status: "PUBLISHED",
      publication: { pr_url: "https://github.com/northstar/analytics/pull/42", branch: "schema-sentinel/run-123", commit_sha: "abc123", datahub_written: true }
    }),
    verifyRun: vi.fn()
  };
}

describe("Schema Sentinel review console", () => {
  it("turns a selected scenario into a policy-backed safety case", async () => {
    const user = userEvent.setup();
    render(<App client={client()} />);

    expect(screen.getByRole("link", { name: "Schema Sentinel home" })).toBeVisible();
    expect(screen.getByLabelText("Demo scenario")).toHaveValue("identity-break");
    await user.click(screen.getByRole("button", { name: "Analyze migration" }));

    expect(await screen.findByText("HIGH risk")).toBeVisible();
    expect(screen.getByText("Policy findings")).toBeVisible();
    expect(screen.getByText("COMPATIBILITY_BRIDGE_REQUIRED")).toBeVisible();
    expect(screen.getByText("Counterfactual impact proof")).toBeVisible();
    expect(screen.getByText("0 / 3 CRM identities matched")).toBeVisible();
    expect(screen.getByText("Safety-case hash")).toBeVisible();
    expect(screen.getByText("Northstar CRM identity compatibility migration")).toBeVisible();
  });

  it("binds approval to the rendered immutable safety-case hash", async () => {
    const user = userEvent.setup();
    const api = client();
    render(<App client={api} />);

    await user.click(screen.getByRole("button", { name: "Analyze migration" }));
    await screen.findByText("HIGH risk");
    const approve = screen.getByRole("button", { name: "Approve & create draft PR" });
    expect(approve).toBeDisabled();

    await user.click(screen.getByLabelText(/I acknowledge this exact immutable safety case/i));
    await user.click(approve);

    expect(await screen.findByText("Published — draft PR created")).toBeVisible();
    expect(screen.getByRole("link", { name: "Open draft PR" })).toHaveAttribute(
      "href",
      "https://github.com/northstar/analytics/pull/42"
    );
    expect(api.approveRun).toHaveBeenCalledWith("run-123", "b".repeat(64));
  });
});
