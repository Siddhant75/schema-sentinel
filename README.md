# Schema Sentinel

> A DataHub-grounded change-control agent that turns a risky schema change into an executable migration and an immutable safety case.

Schema Sentinel is a self-hosted submission for the **Build with DataHub: The Agent Hackathon** in **Metadata-Aware Code Generation & Development**. It does not train a model, require a cloud account, or rely on paid infrastructure.

It is a standalone agent workflow that uses DataHub's official MCP server
directly. DataHub Skills are reusable workflow instructions layered over MCP
tools; Schema Sentinel does not claim to be an installed DataHub Skill. A Skill
package is an optional upstream contribution after the submission evidence loop
is complete.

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

Prerequisites: **Python 3.11**, **Node.js 22**, and Git. Docker is needed only
for the optional live DataHub OSS path, not for this fixture demonstration.

```shell
python -m pip install -e ".[dev]"
cd web
npm ci
npm run build
cd ..
python -m uvicorn schema_sentinel.api:app --port 8000
```

Open [http://localhost:8000](http://localhost:8000), select **Identity break — high risk**, and click **Analyze migration**. Fixture mode is the default and uses only synthetic Northstar Commerce metadata and data.

On Windows PowerShell systems that block `npm.ps1`, use `npm.cmd` for the two
Node.js commands above.

Run checks:

```shell
python -m pytest -q -p no:cacheprovider
cd web
npm test
npm run build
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
SCHEMA_SENTINEL_SIMULATION_MODE=northstar
```

`SCHEMA_SENTINEL_SIMULATION_MODE=northstar` is valid only for the synthetic graph seeded by this repository. It lets the live MCP evidence path use the bundled DuckDB counterfactual and reach exact-hash approval. Leave it as `none` for every other live catalog; Schema Sentinel will show the metadata risk but fail closed as `REVIEW_REQUIRED` without inventing data-level metrics.

`fixture` is the default transport. `http` is an explicit compatibility mode for a Streamable HTTP MCP bridge and additionally requires `DATAHUB_MCP_URL`. See [the MCP contract](docs/mcp-tool-contract.md).

## Containerized self-hosting

Copy `.env.example` to `.env`, then run:

```powershell
docker compose -f docker-compose.selfhost.yml up --build
```

The app image includes Schema Sentinel and the official MCP client/server dependencies, but never packages DataHub. A named `/data/safety-cases` volume preserves immutable cases. GitHub Actions builds the Linux image and publishes Docker Hub release/SHA tags; Docker Hub is a convenience, not a requirement.

For the unauthenticated local Quickstart, `DATAHUB_ALLOW_ANONYMOUS=true` also enables the approved DataHub write-back after GitHub publication. Connected or production DataHub deployments should leave anonymous access disabled and provide `DATAHUB_TOKEN` instead.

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

The reusable watch command verifies the case hash, builds the generated
`customer_identity_compat` model, runs its committed dbt tests against the
synthetic DuckDB fixture, and confirms that the unsafe control still fails:

```powershell
python -m schema_sentinel.watch --case .schema-sentinel/cases/<case-id>.json --receipt verification-receipt.json
```

Pass `--write-datahub` only in an environment with configured DataHub credentials; the receipt always reports whether that optional write occurred. [The workflow template](.github/workflows/safety-case-watch.yml) is designed for the disposable GitHub demo repository and uploads the receipt as an artifact.

In that demo repository, set the repository variable `SCHEMA_SENTINEL_IMAGE_REF` to the full immutable Docker Hub digest (for example, `docker.io/owner/schema-sentinel@sha256:...`). Do not derive the image from the demo repository's commit SHA. Leave DataHub credentials unset in GitHub Actions when the local OSS instance is not reachable from the hosted runner; the receipt then accurately records fixture-only verification.

## Judge evidence

| Evidence | Verified record | Judge handoff |
| --- | --- | --- |
| Release CI | [GitHub Actions run 31264017282](https://github.com/Siddhant75/schema-sentinel/actions/runs/31264017282) | Backend, frontend, and Linux container gates on the v0.1.3 main commit |
| Live DataHub OSS and MCP integration | [GitHub Actions run 31357165817](https://github.com/Siddhant75/schema-sentinel/actions/runs/31357165817) | Latest successful official stack plus stdio MCP contract exercise on `main` |
| Controlled migration evidence | [GitHub Actions run 31158215141](https://github.com/Siddhant75/schema-sentinel-demo/actions/runs/31158215141) | Deterministic fixture evidence; not a claim of live DataHub metrics |
| Generated migration PR | [schema-sentinel-demo PR #4](https://github.com/Siddhant75/schema-sentinel-demo/pull/4) | Human-approved generated-file delivery |
| Post-merge verification | [Verified receipt run 31264321869](https://github.com/Siddhant75/schema-sentinel-demo/actions/runs/31264321869) | v0.1.3 immutable-image case receipt and counterfactual dbt proof |
| Container image | [Docker Hub: sid7899999/schema-sentinel](https://hub.docker.com/r/sid7899999/schema-sentinel) | `docker.io/sid7899999/schema-sentinel@sha256:c9b7e2e73d795517d1f90fd7db9cef7269c92ff8d2e42ebc5643ee0b2bbaa6fd` |
| Sanitized screenshots | [Judge gallery](#judge-gallery) | Evidence, simulation, generated PR, and verification workflow |

## Judge gallery

The application captures below use the explicit offline fixture replay. The
GitHub captures are the separate public proof of controlled delivery and
post-merge verification.

| Fixture evidence and deterministic `HIGH` verdict | Counterfactual metrics and immutable hashes |
| --- | --- |
| ![Fixture DataHub evidence and deterministic high-risk policy findings](docs/assets/judge/01-evidence-high-verdict.png) | ![Unsafe counterfactual metrics and immutable safety-case hashes](docs/assets/judge/02-counterfactual-metrics.png) |
| Real generated migration pull request | v0.1.3 post-merge verification workflow |
| ![Public generated migration pull request with four committed artifacts](docs/assets/judge/03-real-pr-generated-files.png) | ![Successful post-merge verification workflow for the immutable release image](docs/assets/judge/04-v0.1.3-verification-workflow.png) |

- [Completed identity-break safety case](examples/completed-run.md)
- [Static walkthrough](docs/walkthrough.md)
- [MCP and evidence contract](docs/mcp-tool-contract.md)

The project is [Apache-2.0](LICENSE). Gemini, if configured, is restricted to non-canonical UI prose; it cannot change policy, simulations, generated files, PR content, or safety-case hashes.
