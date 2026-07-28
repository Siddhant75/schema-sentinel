import { useMemo, useState } from "react";

import { apiClient, type AnalysisRequest, type AnalysisRun, type MigrationProposal, type SchemaSentinelClient } from "./api";

export type { SchemaSentinelClient } from "./api";

const scenarios: Record<string, { label: string; description: string; proposal: MigrationProposal }> = {
  "identity-break": {
    label: "Identity break — high risk",
    description: "Replacing the CRM customer identifier with a product shopper identifier.",
    proposal: {
      source_dataset_urn: "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
      removed_field: "customer_id",
      replacement_field: "shopper_id",
      repository: "northstar/analytics"
    }
  },
  "safe-rename": {
    label: "Safe CRM rename",
    description: "A UUID customer identifier is renamed without changing its meaning.",
    proposal: {
      source_dataset_urn: "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
      removed_field: "customer_id",
      replacement_field: "crm_customer_id",
      repository: "northstar/analytics"
    }
  },
  "insufficient-context": {
    label: "Insufficient context — blocked",
    description: "Required governance evidence is absent, so publication is blocked.",
    proposal: {
      source_dataset_urn: "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
      removed_field: "customer_id",
      replacement_field: "shopper_id",
      repository: "northstar/analytics"
    }
  }
};

const artifactTabs = [
  ["compatibility_sql", "Compatibility model"],
  ["dbt_test", "dbt regression test"],
  ["migration_plan", "Migration plan"],
  ["rollback_plan", "Rollback plan"],
  ["impact_report", "Impact report"],
  ["pr_body", "Draft PR body"]
] as const;
type ArtifactKey = (typeof artifactTabs)[number][0];

export function App({ client = apiClient }: { client?: SchemaSentinelClient }) {
  const [scenarioId, setScenarioId] = useState("identity-break");
  const [run, setRun] = useState<AnalysisRun | null>(null);
  const [activeArtifact, setActiveArtifact] = useState<ArtifactKey>("compatibility_sql");
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [approvalAcknowledged, setApprovalAcknowledged] = useState(false);
  const [isApproving, setIsApproving] = useState(false);
  const [isVerifying, setIsVerifying] = useState(false);
  const scenario = useMemo(() => scenarios[scenarioId], [scenarioId]);

  async function analyze() {
    setIsAnalyzing(true);
    setAnalysisError(null);
    setApprovalAcknowledged(false);
    try {
      setRun(await client.createRun({ scenario_id: scenarioId, proposal: scenario.proposal } satisfies AnalysisRequest));
    } catch (error) {
      setAnalysisError(error instanceof Error ? error.message : "Unable to analyze the schema change.");
    } finally {
      setIsAnalyzing(false);
    }
  }

  async function approve() {
    if (!run?.safety_case || !approvalAcknowledged) return;
    setIsApproving(true);
    setAnalysisError(null);
    try {
      setRun(await client.approveRun(run.id, run.safety_case.case_hash));
    } catch (error) {
      setAnalysisError(error instanceof Error ? error.message : "Unable to create the draft PR.");
    } finally {
      setIsApproving(false);
    }
  }

  async function verify() {
    if (!run) return;
    setIsVerifying(true);
    setAnalysisError(null);
    try {
      setRun(await client.verifyRun(run.id));
    } catch (error) {
      setAnalysisError(error instanceof Error ? error.message : "Unable to verify the published migration.");
    } finally {
      setIsVerifying(false);
    }
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#top" aria-label="Schema Sentinel home"><span className="brand-mark" aria-hidden="true">S</span><span>Schema Sentinel</span></a>
        <div className="topbar-status"><span className="status-dot" /> Deterministic safety-case mode</div>
      </header>

      <section className="hero" id="top">
        <div><p className="eyebrow">DATAHUB-GROUNDED CHANGE CONTROL</p><h1>Prove the migration before you merge it.</h1><p className="lede">DataHub evidence, deterministic policy, executable impact proof, and an immutable case for every controlled schema change.</p></div>
        <div className="fixture-badge"><span>SELF-HOSTED FIXTURE</span><strong>Northstar Commerce</strong><small>Synthetic graph · No production data</small></div>
      </section>

      <section className="change-card" aria-labelledby="change-title">
        <div className="card-heading"><div><p className="eyebrow">BOUNDED DEMO SCENARIO</p><h2 id="change-title">Schema change</h2></div><span className="dataset-pill">raw_orders · PROD</span></div>
        <label className="scenario-picker">Demo scenario<select aria-label="Demo scenario" value={scenarioId} onChange={(event) => { setScenarioId(event.target.value); setRun(null); setApprovalAcknowledged(false); }}>
          {Object.entries(scenarios).map(([id, item]) => <option key={id} value={id}>{item.label}</option>)}
        </select></label>
        <p className="scenario-description">{scenario.description}</p>
        <div className="change-grid">
          <div className="field-change removed"><span>REMOVED</span><strong>{scenario.proposal.removed_field}</strong><small>Governed source field</small></div>
          <div className="arrow" aria-hidden="true">→</div>
          <div className="field-change replacement"><span>REPLACEMENT</span><strong>{scenario.proposal.replacement_field}</strong><small>Proposed replacement</small></div>
          <div className="repository"><span>REPOSITORY TARGET</span><strong>{scenario.proposal.repository}</strong></div>
        </div>
        <button className="primary-action" onClick={analyze} disabled={isAnalyzing}>{isAnalyzing ? "Retrieving DataHub evidence…" : run ? "Re-analyze migration" : "Analyze migration"}</button>
      </section>

      {analysisError && <p className="error-banner" role="alert">{analysisError}</p>}
      {!run && <section className="empty-state" aria-live="polite"><span className="empty-icon">✦</span><h2>Ready for a grounded decision</h2><p>Select a scenario to inspect the evidence, policy, counterfactual proof, and generated safety case.</p></section>}
      {run && <Review run={run} activeArtifact={activeArtifact} onSelectArtifact={setActiveArtifact} acknowledged={approvalAcknowledged} onAcknowledged={setApprovalAcknowledged} isApproving={isApproving} onApprove={approve} isVerifying={isVerifying} onVerify={verify} />}
    </main>
  );
}

function Review({ run, activeArtifact, onSelectArtifact, acknowledged, onAcknowledged, isApproving, onApprove, isVerifying, onVerify }: { run: AnalysisRun; activeArtifact: ArtifactKey; onSelectArtifact: (key: ArtifactKey) => void; acknowledged: boolean; onAcknowledged: (value: boolean) => void; isApproving: boolean; onApprove: () => void; isVerifying: boolean; onVerify: () => void }) {
  const risk = run.decision.risk_level ?? "REVIEW REQUIRED";
  const directFieldLineage = run.context.field_lineage[run.proposal.removed_field] ?? [];
  const ownerParts = run.context.owner.split(":");
  const owner = ownerParts[ownerParts.length - 1] ?? run.context.owner;
  const published = run.status === "PUBLISHED" || run.status === "VERIFIED";
  const blocked = run.status === "REVIEW_REQUIRED";
  return <section className="review-grid" aria-live="polite">
    <div className="risk-card"><div className="risk-header"><div><p className="eyebrow">DETERMINISTIC DECISION</p><h2><span className="risk-label">{risk} risk</span></h2></div><span className="risk-score">Policy {run.decision.policy_version}</span></div><p className="risk-summary">{run.decision.outcome === "REVIEW_REQUIRED" ? "Publication is blocked until required evidence is restored." : "The migration is reviewable only with the deterministic safety controls shown below."}</p><div className="reason-list">{run.risk.reasons.map((reason) => <p key={reason}><span>!</span>{reason}</p>)}</div></div>
    <aside className="evidence-card"><p className="eyebrow">RETRIEVED THROUGH DATAHUB MCP</p><h2>DataHub evidence</h2><dl><div><dt>Fine-grained lineage</dt><dd>{run.proposal.removed_field} → {directFieldLineage.length} direct field{directFieldLineage.length === 1 ? "" : "s"}</dd></div><div><dt>Owner</dt><dd>{owner}</dd></div><div><dt>Glossary</dt><dd>{run.context.glossary_term || "Missing — fail closed"}</dd></div><div><dt>Runbook</dt><dd>{run.context.runbook_document || "Missing — fail closed"}</dd></div></dl><div className="impact-chips" aria-label="Impacted assets">{run.risk.impacted_assets.map((asset) => <span key={asset}>{asset}</span>)}</div><p className="evidence-fingerprint">{run.evidence_manifest.map((evidence) => `${evidence.tool} · ${evidence.payload_sha256.slice(0, 10)}`).join("\n")}</p></aside>
    <section className="policy-card"><p className="eyebrow">VERSIONED CONTROLS</p><h2>Policy findings</h2>{run.decision.findings.map((finding) => <article key={finding.rule_id} className="policy-finding"><strong>{finding.rule_id}</strong><p>{finding.explanation}</p><small>{finding.remediation}</small></article>)}</section>
    <section className="simulation-card"><p className="eyebrow">SYNTHETIC DUCKDB COUNTERFACTUAL</p><h2>Counterfactual impact proof</h2>{run.simulation ? <div className="metric-grid"><Metric label="Baseline" metrics={run.simulation.baseline.metrics} pass /><Metric label="Generated bridge" metrics={run.simulation.generated.metrics} pass={run.simulation.generated.passes_identity_invariants} /><Metric label="Unsafe substitution" metrics={run.simulation.unsafe.metrics} pass={false} /></div> : <p className="blocked-copy">No numeric claim is generated when required evidence is missing.</p>}</section>
    <section className="case-card"><p className="eyebrow">IMMUTABLE PROVENANCE</p><h2>Safety-case hash</h2><code>{run.safety_case?.case_hash ?? "Case unavailable"}</code><p>{run.precedents[0]?.title ?? "No precedent is required for this decision."}</p>{run.precedents[0] && <small>{run.precedents[0].relevance}</small>}</section>
    <section className="artifact-card" aria-labelledby="artifacts-title"><div className="artifact-heading"><div><p className="eyebrow">GENERATED, REVIEWABLE ARTIFACTS</p><h2 id="artifacts-title">Migration package</h2></div><span className="generated-badge">Deterministic</span></div><div className="tabs" role="tablist" aria-label="Migration artifacts">{artifactTabs.map(([key, label]) => <button key={key} className={activeArtifact === key ? "tab active" : "tab"} role="tab" aria-selected={activeArtifact === key} onClick={() => onSelectArtifact(key)}>{label}</button>)}</div><pre className="artifact-code"><code data-language={activeArtifact === "compatibility_sql" ? "sql" : activeArtifact === "dbt_test" ? "yaml" : "md"}>{run.artifacts[activeArtifact]}</code></pre></section>
    <ApprovalPanel run={run} blocked={blocked} published={published} acknowledged={acknowledged} onAcknowledged={onAcknowledged} isApproving={isApproving} onApprove={onApprove} isVerifying={isVerifying} onVerify={onVerify} />
  </section>;
}

function Metric({ label, metrics, pass }: { label: string; metrics: { row_count: number; crm_identity_coverage: number; distinct_customers: number; gross_revenue: string; average_customer_ltv: string }; pass: boolean }) {
  return <div className={pass ? "metric-card pass" : "metric-card fail"}><strong>{label}</strong><span>{metrics.crm_identity_coverage} / {metrics.row_count} CRM identities matched</span><small>{metrics.distinct_customers} customers · ${metrics.average_customer_ltv} avg LTV · ${metrics.gross_revenue} revenue</small></div>;
}

function ApprovalPanel({ run, blocked, published, acknowledged, onAcknowledged, isApproving, onApprove, isVerifying, onVerify }: { run: AnalysisRun; blocked: boolean; published: boolean; acknowledged: boolean; onAcknowledged: (value: boolean) => void; isApproving: boolean; onApprove: () => void; isVerifying: boolean; onVerify: () => void }) {
  if (blocked) return <section className="approval-card blocked"><p className="eyebrow">PUBLICATION BLOCKED</p><h2>Human evidence review required</h2><p>Schema Sentinel will not create a PR or write to DataHub until governance evidence is complete.</p></section>;
  if (published) return <section className="approval-card approved"><p className="eyebrow">CONTROLLED PUBLICATION COMPLETE</p><h2>{run.status === "VERIFIED" ? "Post-merge verification passed" : "Published — draft PR created"}</h2><p>Case hash and generated files are bound to the controlled publication record.</p>{run.publication && <a className="draft-link" href={run.publication.pr_url} target="_blank" rel="noreferrer" aria-label="Open draft PR">Open draft PR ↗</a>}{run.status === "PUBLISHED" && <button className="primary-action" onClick={onVerify} disabled={isVerifying}>{isVerifying ? "Verifying migration…" : "Verify published migration"}</button>}</section>;
  return <section className="approval-card"><div><p className="eyebrow">EXPLICIT APPROVAL REQUIRED</p><h2>Ready for controlled delivery</h2><p>Create the generated-file draft PR first, then write its non-sensitive safety-case reference to DataHub.</p></div><label className="approval-check"><input type="checkbox" checked={acknowledged} onChange={(event) => onAcknowledged(event.target.checked)} /> I acknowledge this exact immutable safety case.</label><button className="primary-action" onClick={onApprove} disabled={!acknowledged || isApproving}>{isApproving ? "Creating draft PR…" : "Approve & create draft PR"}</button></section>;
}
