# Schema Sentinel

> A DataHub-grounded change-control agent that turns a risky schema change into an executable migration and an immutable safety case.

Schema Sentinel is a self-hosted submission for the **Build with DataHub: The Agent Hackathon** in **Metadata-Aware Code Generation & Development**. It does not train a model, require a cloud account, or rely on paid infrastructure.

## The differentiator

Most migration agents generate code. Schema Sentinel produces the proof that the code is safe:

```mermaid
flowchart LR
  A[DataHub evidence] --> B[Versioned deterministic policy]
  B --> C[Counterfactual DuckDB proof]
  C --> D[dbt migration + tests]
  D --> E[Immutable safety case]
  E --> F{Exact-hash approval}
  F --> G[Generated-file draft PR]
  G --> H[DataHub case record]
  H --> I[Post-merge verification receipt]
```

The polished `identity-break` scenario proves that directly replacing a CRM UUID with a product shopper ID produces zero CRM coverage and incorrect customer-level LTV; the generated compatibility bridge preserves the baseline. `safe-rename` demonstrates calibrated low-risk judgment. `insufficient-context` fails closed and cannot publish.

## Fast judge path — no credentials or Docker

```powershell
pip install -e ".[dev]"
cd web; npm ci; npm run build; cd ..
python -m uvicorn schema_sentinel.api:app --port 8000
```

Open [http://localhost:8000](http://localhost:8000), select **Identity break — high risk**, and click **Analyze migration**. Fixture mode is the default and uses only synthetic Northstar Commerce metadata and data.

Run checks:

```powershell
python -m pytest -q --basetemp C:\tmp\schema-sentinel-pytest
cd web; npm test -- --run; npm run build
```

## What the app does

1. Retrieves schema, fine-grained lineage, owner, glossary, runbook, and precedent context through DataHub MCP, or replays the equivalent fixture evidence offline.
2. Applies versioned deterministic rules for governed identifier removal, lineage, semantic/type incompatibility, compatibility bridges, and missing evidence.
3. Runs baseline, generated, and unsafe migrations in DuckDB. It never claims live-data metrics when only catalog metadata is available.
4. Generates a compatibility dbt model, dbt regression test, migration/rollback plan, impact report, and PR body.
5. Hashes a canonical JSON/Markdown safety case containing evidence fingerprints, findings, simulations, artifact hashes, and precedents. Cases are immutable; approval and verification are append-only receipts.
6. After an exact-hash acknowledgement, optionally creates a unique GitHub branch, commits generated files, opens a draft PR, then writes the non-sensitive case reference to DataHub. A GitHub failure prevents all DataHub writes. A DataHub failure preserves the PR and exposes retryable state.

## Connect DataHub OSS

DataHub itself is intentionally outside the app image. Start the official stack, then seed the synthetic Northstar graph:

```powershell
datahub docker quickstart
$env:DATAHUB_GMS_URL = "http://localhost:8080"
$env:DATAHUB_ALLOW_ANONYMOUS = "true"
python -m schema_sentinel.datahub_seed
```

For the official self-hosted MCP server set:

```dotenv
DATAHUB_MCP_TRANSPORT=stdio
DATAHUB_MCP_COMMAND=mcp-server-datahub
DATAHUB_GMS_URL=http://host.docker.internal:8080
DATAHUB_ALLOW_ANONYMOUS=true
```

`fixture` is the default transport. `http` is an explicit compatibility mode for a Streamable HTTP MCP bridge and additionally requires `DATAHUB_MCP_URL`. See [the MCP contract](docs/mcp-tool-contract.md).

## Containerized self-hosting

Copy `.env.example` to `.env`, then run:

```powershell
docker compose -f docker-compose.selfhost.yml up --build
```

The app image includes Schema Sentinel and the official MCP client/server dependencies, but never packages DataHub. A named `/data/safety-cases` volume preserves immutable cases. GitHub Actions builds the Linux image and publishes Docker Hub release/SHA tags; Docker Hub is a convenience, not a requirement.

## Guarded external writes

Nothing writes externally by default. The approved demo-repository path requires all of:

```dotenv
GITHUB_WRITE_ENABLED=true
GITHUB_TOKEN=<scoped token>
GITHUB_REPOSITORY_ALLOWLIST=owner/disposable-schema-sentinel-demo
GITHUB_BASE=main
```

The publisher uses GitHub's Git Data API to create blobs, a tree, a commit, `schema-sentinel/<case-id>`, and only then a draft PR. It commits dbt SQL, dbt YAML, case Markdown, and canonical case JSON. Do not allowlist a production repository for the hackathon demo.

## Post-merge verification

The reusable watch command verifies case integrity and fixture invariants:

```powershell
python -m schema_sentinel.watch --case .schema-sentinel/cases/<case-id>.json --receipt verification-receipt.json
```

Pass `--write-datahub` only in an environment with configured DataHub credentials; the receipt always reports whether that optional write occurred. [The workflow template](.github/workflows/safety-case-watch.yml) is designed for the disposable GitHub demo repository and uploads the receipt as an artifact.

In that demo repository, set the repository variable `SCHEMA_SENTINEL_IMAGE_REF` to the full immutable Docker Hub digest (for example, `docker.io/owner/schema-sentinel@sha256:...`). Do not derive the image from the demo repository's commit SHA. Leave DataHub credentials unset in GitHub Actions when the local OSS instance is not reachable from the hosted runner; the receipt then accurately records fixture-only verification.

## Judge evidence

- [Completed identity-break safety case](examples/completed-run.md)
- [Static walkthrough](docs/walkthrough.md)
- [MCP and evidence contract](docs/mcp-tool-contract.md)

The project is [Apache-2.0](LICENSE). Gemini, if configured, is restricted to non-canonical UI prose; it cannot change policy, simulations, generated files, PR content, or safety-case hashes.
