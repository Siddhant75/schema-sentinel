export type RiskLevel = "LOW" | "MEDIUM" | "HIGH";
export type RunStatus = "READY_FOR_APPROVAL" | "REVIEW_REQUIRED" | "PUBLISHING" | "PUBLISHED" | "WRITEBACK_FAILED" | "VERIFIED" | "VERIFICATION_FAILED";

export interface MigrationProposal {
  source_dataset_urn: string;
  removed_field: string;
  replacement_field: string;
  repository: string;
}

export interface AnalysisRequest {
  scenario_id: string;
  proposal: MigrationProposal;
}

export interface MetricSnapshot {
  row_count: number;
  crm_identity_coverage: number;
  distinct_customers: number;
  gross_revenue: string;
  average_customer_ltv: string;
}

export interface GeneratedArtifactHash {
  name: string;
  sha256: string;
}

export interface AnalysisRun {
  id: string;
  scenario_id: string;
  proposal: MigrationProposal;
  context: {
    dataset_urn: string;
    fields: Record<string, { name: string; data_type: string; semantic_meaning: string }>;
    downstream_assets: string[];
    owner: string;
    glossary_term: string;
    runbook_document: string;
    field_lineage: Record<string, string[]>;
    identity_bridge_dataset: string;
  };
  risk: { level: RiskLevel | null; reasons: string[]; impacted_assets: string[] };
  decision: {
    outcome: "PROPOSE_MIGRATION" | "REVIEW_REQUIRED";
    risk_level: RiskLevel | null;
    publication_allowed: boolean;
    policy_version: string;
    findings: Array<{ rule_id: string; severity: string; explanation: string; evidence_ids: string[]; remediation: string }>;
  };
  evidence_manifest: Array<{ id: string; tool: string; source_urns: string[]; retrieved_at: string; query: Record<string, unknown>; payload_sha256: string }>;
  precedents: Array<{ title: string; source_urn: string | null; relevance: string }>;
  simulation: {
    baseline: { name: string; metrics: MetricSnapshot; passes_identity_invariants: boolean; explanation: string };
    generated: { name: string; metrics: MetricSnapshot; passes_identity_invariants: boolean; explanation: string };
    unsafe: { name: string; metrics: MetricSnapshot; passes_identity_invariants: boolean; explanation: string };
  } | null;
  artifacts: {
    compatibility_sql: string;
    dbt_test: string;
    migration_plan: string;
    rollback_plan: string;
    impact_report: string;
    pr_body: string;
  };
  safety_case: { case_hash: string; artifact_hashes: GeneratedArtifactHash[] } | null;
  publication: { pr_url: string; branch: string; commit_sha: string; datahub_written: boolean } | null;
  verification_receipts: Array<{ recorded_at: string; case_hash: string; status: string; summary: string }>;
  status: RunStatus;
}

export interface SchemaSentinelClient {
  createRun(request: AnalysisRequest): Promise<AnalysisRun>;
  approveRun(runId: string, acknowledgedCaseHash: string): Promise<AnalysisRun>;
  verifyRun(runId: string): Promise<AnalysisRun>;
}

async function readResponse(response: Response): Promise<AnalysisRun> {
  if (response.ok) return response.json() as Promise<AnalysisRun>;
  const body = (await response.json().catch(() => ({}))) as { detail?: string };
  throw new Error(body.detail ?? `Request failed with status ${response.status}`);
}

export const apiClient: SchemaSentinelClient = {
  async createRun(request) {
    return readResponse(await fetch("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }));
  },
  async approveRun(runId, acknowledgedCaseHash) {
    return readResponse(await fetch(`/api/runs/${runId}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ acknowledged_case_hash: acknowledgedCaseHash })
    }));
  },
  async verifyRun(runId) {
    return readResponse(await fetch(`/api/runs/${runId}/verify`, { method: "POST" }));
  }
};
