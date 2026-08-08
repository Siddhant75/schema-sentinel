import { type KeyboardEvent, useMemo, useState } from "react";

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

export type EvidenceSource = "OFFLINE FIXTURE" | "OFFICIAL DATAHUB MCP" | "SOURCE UNKNOWN";

const officialDataHubMcpTools = new Set([
  "list_schema_fields",
  "get_lineage",
  "get_entities",
  "search_documents"
]);

export function classifyEvidenceSource(evidence: Array<{ tool: string }>): EvidenceSource {
  if (evidence.length === 0) return "SOURCE UNKNOWN";
  if (evidence.every(({ tool }) => tool.startsWith("fixture."))) return "OFFLINE FIXTURE";
  if (evidence.every(({ tool }) => officialDataHubMcpTools.has(tool))) return "OFFICIAL DATAHUB MCP";
  return "SOURCE UNKNOWN";
}

const sourceDetails: Record<EvidenceSource, { title: string; detail: string }> = {
  "OFFLINE FIXTURE": { title: "Northstar Commerce", detail: "Synthetic graph · No production data" },
  "OFFICIAL DATAHUB MCP": { title: "Northstar Commerce", detail: "Official read-tool provenance" },
  "SOURCE UNKNOWN": { title: "Evidence not loaded", detail: "Analyze a scenario to classify provenance" }
};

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
  const evidenceSource = classifyEvidenceSource(run?.evidence_manifest ?? []);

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
        <div className={`source-badge source-${evidenceSource.toLowerCase().replace(/ /g, "-")}`}><span>{evidenceSource}</span><strong>{sourceDetails[evidenceSource].title}</strong><small>{sourceDetails[evidenceSource].detail}</small></div>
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
  const published = run.publication !== null;
  const blocked = run.status === "REVIEW_REQUIRED";
  const evidenceSource = classifyEvidenceSource(run.evidence_manifest);

  function handleArtifactKeyDown(event: KeyboardEvent<HTMLButtonElement>, key: ArtifactKey) {
    const currentIndex = artifactTabs.findIndex(([artifactKey]) => artifactKey === key);
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % artifactTabs.length;
    if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + artifactTabs.length) % artifactTabs.length;
    if (event.key === "Home") nextIndex = 0;
    if (event.key === "End") nextIndex = artifactTabs.length - 1;
    if (nextIndex === null) return;
    event.preventDefault();
    const nextKey = artifactTabs[nextIndex][0];
    event.currentTarget.parentElement?.querySelector<HTMLButtonElement>(`#artifact-tab-${nextKey}`)?.focus();
    onSelectArtifact(nextKey);
  }

  return <section className="review-grid" aria-live="polite">
    <nav className="lifecycle-ribbon" aria-label="Safety lifecycle">
      {[
        ["evidence", "01", "Evidence"],
        ["policy", "02", "Policy"],
        ["simulation", "03", "Simulation"],
        ["migration", "04", "Migration"],
        ["safety-case", "05", "Safety Case"],
        ["delivery", "06", "Delivery"]
      ].map(([target, step, label]) => <a key={target} href={`#${target}`}><span>{step}</span>{label}</a>)}
    </nav>

    <aside className="evidence-card" id="evidence">
      <div className="section-heading"><div><p className="eyebrow">PROVENANCE-CITED CONTEXT</p><h2>DataHub evidence</h2></div><span className={`provenance-state provenance-${evidenceSource === "OFFICIAL DATAHUB MCP" ? "official" : evidenceSource === "OFFLINE FIXTURE" ? "fixture" : "unknown"}`}>{evidenceSource === "OFFICIAL DATAHUB MCP" ? "Official read tools" : evidenceSource === "OFFLINE FIXTURE" ? "Fixture provenance" : "Unverified source"}</span></div>
      <dl><div><dt>Fine-grained lineage</dt><dd>{run.proposal.removed_field} → {directFieldLineage.length} direct field{directFieldLineage.length === 1 ? "" : "s"}</dd></div><div><dt>Owner</dt><dd>{owner}</dd></div><div><dt>Glossary</dt><dd>{run.context.glossary_term || "Missing — fail closed"}</dd></div><div><dt>Runbook</dt><dd>{run.context.runbook_document || "Missing — fail closed"}</dd></div></dl>
      <div className="impact-chips" aria-label="Impacted assets">{run.risk.impacted_assets.map((asset) => <span key={asset}>{asset}</span>)}</div>
      <div className="evidence-manifest" aria-label="Evidence citations">{run.evidence_manifest.map((evidence) => <article key={evidence.id}><div><strong>{evidence.id}</strong><span>{evidence.tool}</span></div><small>{evidence.retrieved_at}</small><code>{JSON.stringify(evidence.query)}</code><code title={evidence.payload_sha256}>{evidence.payload_sha256}</code></article>)}</div>
    </aside>

    <div className="risk-card" id="policy">
      <div className="risk-header"><div><p className="eyebrow">DETERMINISTIC DECISION</p><h2><span className="risk-label">{risk} risk</span></h2></div><span className="risk-score">Policy {run.decision.policy_version}</span></div>
      <p className="risk-summary">{run.decision.outcome === "REVIEW_REQUIRED" ? "Publication is blocked until required evidence is restored." : "The migration is reviewable only with the deterministic safety controls shown below."}</p>
      <div className="reason-list">{run.risk.reasons.map((reason) => <p key={reason}><span>!</span>{reason}</p>)}</div>
    </div>

    <section className="policy-card">
      <p className="eyebrow">VERSIONED CONTROLS</p><h2>Policy findings</h2>
      {run.decision.findings.map((finding) => <article key={finding.rule_id} className="policy-finding"><strong>{finding.rule_id}</strong><p>{finding.explanation}</p><small>{finding.remediation}</small></article>)}
    </section>

    <section className="simulation-card" id="simulation">
      <p className="eyebrow">SYNTHETIC DUCKDB COUNTERFACTUAL</p><h2>Counterfactual impact proof</h2>
      {run.simulation ? <>
        <div className="counterfactual-callouts">
          <Counterfactual label="CRM coverage" unsafe={`${run.simulation.unsafe.metrics.crm_identity_coverage} / ${run.simulation.unsafe.metrics.row_count}`} safe={`${run.simulation.baseline.metrics.crm_identity_coverage} / ${run.simulation.baseline.metrics.row_count}`} />
          <Counterfactual label="Customer count" unsafe={`${run.simulation.unsafe.metrics.distinct_customers}`} safe={`${run.simulation.baseline.metrics.distinct_customers}`} />
          <Counterfactual label="Average LTV" unsafe={`$${run.simulation.unsafe.metrics.average_customer_ltv}`} safe={`$${run.simulation.baseline.metrics.average_customer_ltv}`} />
          <Counterfactual label="Revenue unchanged" unsafe={`$${run.simulation.unsafe.metrics.gross_revenue}`} safe={`$${run.simulation.baseline.metrics.gross_revenue}`} neutral />
        </div>
        <div className="metric-grid"><Metric label="Baseline" metrics={run.simulation.baseline.metrics} pass /><Metric label="Generated bridge" metrics={run.simulation.generated.metrics} pass={run.simulation.generated.passes_identity_invariants} /><Metric label="Unsafe substitution" metrics={run.simulation.unsafe.metrics} pass={false} /></div>
      </> : <p className="blocked-copy">No numeric claim is generated when required evidence is missing.</p>}
    </section>

    <section className="case-card" id="safety-case">
      <div className="section-heading"><div><p className="eyebrow">IMMUTABLE PROVENANCE</p><h2>Safety-case hash</h2></div><span className="generated-badge">SHA-256 bound</span></div>
      <code className="case-hash">{run.safety_case?.case_hash ?? "Case unavailable"}</code>
      {run.safety_case?.artifact_hashes.length ? <div className="artifact-hashes" aria-label="Generated artifact hashes">{run.safety_case.artifact_hashes.map((artifact) => <div key={artifact.name}><strong>{artifact.name}</strong><code>{artifact.sha256}</code></div>)}</div> : <p className="muted-copy">Artifact hashes are unavailable for this case.</p>}
      <div className="precedent"><p>{run.precedents[0]?.title ?? "No precedent is required for this decision."}</p>{run.precedents[0] && <small>{run.precedents[0].relevance}</small>}</div>
    </section>

    <section className="artifact-card" id="migration" aria-labelledby="artifacts-title">
      <div className="artifact-heading"><div><p className="eyebrow">GENERATED, REVIEWABLE ARTIFACTS</p><h2 id="artifacts-title">Migration package</h2></div><span className="generated-badge">Deterministic</span></div>
      <div className="tabs" role="tablist" aria-label="Migration artifacts">{artifactTabs.map(([key, label]) => <button key={key} id={`artifact-tab-${key}`} className={activeArtifact === key ? "tab active" : "tab"} role="tab" aria-selected={activeArtifact === key} aria-controls={`artifact-panel-${key}`} tabIndex={activeArtifact === key ? 0 : -1} onClick={() => onSelectArtifact(key)} onKeyDown={(event) => handleArtifactKeyDown(event, key)}>{label}</button>)}</div>
      {artifactTabs.map(([key, label]) => <pre key={key} id={`artifact-panel-${key}`} className="artifact-code" role="tabpanel" aria-labelledby={`artifact-tab-${key}`} tabIndex={0} hidden={activeArtifact !== key}><code data-language={key === "compatibility_sql" ? "sql" : key === "dbt_test" ? "yaml" : "md"}>{run.artifacts[key]}</code><span className="sr-only">{label}</span></pre>)}
    </section>

    <ApprovalPanel run={run} blocked={blocked} published={published} acknowledged={acknowledged} onAcknowledged={onAcknowledged} isApproving={isApproving} onApprove={onApprove} isVerifying={isVerifying} onVerify={onVerify} />
  </section>;
}

function Counterfactual({ label, unsafe, safe, neutral = false }: { label: string; unsafe: string; safe: string; neutral?: boolean }) {
  return <div className={neutral ? "counterfactual neutral" : "counterfactual"}><span>{label}</span><strong>{unsafe}</strong><small>{neutral ? `preserved at ${safe}` : `safe baseline ${safe}`}</small></div>;
}

function Metric({ label, metrics, pass }: { label: string; metrics: { row_count: number; crm_identity_coverage: number; distinct_customers: number; gross_revenue: string; average_customer_ltv: string }; pass: boolean }) {
  return <div className={pass ? "metric-card pass" : "metric-card fail"}><strong>{label}</strong><span>{metrics.crm_identity_coverage} / {metrics.row_count} CRM identities matched</span><small>{metrics.distinct_customers} customers · ${metrics.average_customer_ltv} avg LTV · ${metrics.gross_revenue} revenue</small></div>;
}

function ApprovalPanel({ run, blocked, published, acknowledged, onAcknowledged, isApproving, onApprove, isVerifying, onVerify }: { run: AnalysisRun; blocked: boolean; published: boolean; acknowledged: boolean; onAcknowledged: (value: boolean) => void; isApproving: boolean; onApprove: () => void; isVerifying: boolean; onVerify: () => void }) {
  const latestReceipt = run.verification_receipts[run.verification_receipts.length - 1];
  const writebackFailed = published && run.publication?.datahub_written !== true;
  const verificationFailed = run.status === "VERIFICATION_FAILED" || latestReceipt?.status === "VERIFICATION_FAILED";
  const deliveryStateClass = writebackFailed ? " writeback-failed" : verificationFailed ? " verification-failed" : "";
  if (blocked) return <section className="approval-card blocked" id="delivery"><div><p className="eyebrow">PUBLICATION BLOCKED</p><h2>Human evidence review required</h2><p>Schema Sentinel will not create a PR or write to DataHub until governance evidence is complete.</p></div></section>;
  if (published) return <section className={`approval-card approved${deliveryStateClass}`} id="delivery">
    <div className="delivery-heading"><div><p className="eyebrow">{writebackFailed ? "PARTIAL DELIVERY — RECOVERY REQUIRED" : verificationFailed ? "VERIFICATION FAILURE — INVESTIGATE" : "CONTROLLED PUBLICATION PROOF"}</p><h2>{writebackFailed ? "Draft PR created — DataHub write-back failed" : verificationFailed ? "Post-merge verification failed" : run.status === "VERIFIED" ? "Post-merge verification passed" : "Published — draft PR created"}</h2><p>{writebackFailed ? "GitHub publication succeeded, but controlled delivery is incomplete until DataHub write-back is retried." : verificationFailed ? "Publication completed, but the approved migration did not preserve every post-merge invariant." : "Case hash and generated files are bound to the controlled publication record."}</p></div>{run.publication && <a className="draft-link" href={run.publication.pr_url} target="_blank" rel="noreferrer" aria-label="Open draft PR">Open draft PR ↗</a>}</div>
    {run.publication && <dl className="delivery-proof"><div><dt>Branch</dt><dd>{run.publication.branch}</dd></div><div><dt>Commit</dt><dd><code>{run.publication.commit_sha}</code></dd></div><div><dt>DataHub</dt><dd><span className={run.publication.datahub_written ? "proof-pass" : "proof-fail"}>{run.publication.datahub_written ? "WRITE-BACK RECORDED" : "WRITE-BACK FAILED"}</span></dd></div></dl>}
    {latestReceipt && <article className={`verification-receipt${latestReceipt.status === "VERIFIED" ? "" : " receipt-failed"}`}><div><p className="eyebrow">LATEST VERIFICATION RECEIPT</p><strong>{latestReceipt.status}</strong></div><p>{latestReceipt.summary}</p><dl><div><dt>Recorded</dt><dd>{latestReceipt.recorded_at}</dd></div><div><dt>Case hash</dt><dd><code>{latestReceipt.case_hash}</code></dd></div></dl></article>}
    {run.status === "PUBLISHED" && <button className="primary-action" onClick={onVerify} disabled={isVerifying}>{isVerifying ? "Verifying migration…" : "Verify published migration"}</button>}
  </section>;
  return <section className="approval-card" id="delivery"><div><p className="eyebrow">EXPLICIT APPROVAL REQUIRED</p><h2>Ready for controlled delivery</h2><p>Create the generated-file draft PR first, then write its non-sensitive safety-case reference to DataHub.</p></div><label className="approval-check"><input type="checkbox" checked={acknowledged} onChange={(event) => onAcknowledged(event.target.checked)} /> I acknowledge this exact immutable safety case.</label><button className="primary-action" onClick={onApprove} disabled={!acknowledged || isApproving}>{isApproving ? "Creating draft PR…" : "Approve & create draft PR"}</button></section>;
}
