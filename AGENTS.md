# Repository Guidelines

## Project Structure & Module Organization

Backend code lives in `schema_sentinel/`: `api.py` exposes FastAPI routes, `context.py` handles fixture and MCP retrieval, `policy.py` evaluates deterministic rules, and `safety_case.py` creates immutable evidence. The React/TypeScript review UI is under `web/src/`. Python tests are in `tests/`; frontend tests use `*.test.tsx`. Synthetic DataHub MCP and dbt inputs live in `fixtures/`. Keep judge-facing outputs in `examples/` and public technical guidance in `docs/`. Delivery automation belongs in `.github/workflows/`.

## Build, Test, and Development Commands

- `pip install -e ".[dev]"` installs the Python application and test dependencies.
- `cd web; npm ci; npm run build; cd ..` installs and builds the production UI consumed by FastAPI.
- `python -m uvicorn schema_sentinel.api:app --reload --port 8000` runs the local application; fixture mode requires no credentials.
- `python -m pytest -q -p no:cacheprovider` runs backend, dbt, and contract tests.
- `cd web; npm test` runs Vitest; `npm run build` also performs TypeScript checking.
- `python -m schema_sentinel.datahub_seed` seeds Northstar only after the documented DataHub environment variables are configured.

## Coding Style & Naming Conventions

Use four-space indentation, type hints, `snake_case` functions, and `PascalCase` Python models/classes. TypeScript uses two spaces, `camelCase` values, and `PascalCase` React components. Prefer small deterministic functions and explicit protocols at external boundaries. Follow existing formatting; no repository-wide autoformatter is configured.

## Testing Guidelines

Use pytest files named `test_*.py` and descriptive `test_<behavior>` functions. Add regression tests for policy decisions, case hashes, MCP normalization, publication ordering, and fixture changes. Live OSS tests must remain opt-in through `RUN_OFFICIAL_STDIO_CONTRACT=1`. Never replace a live integration assertion with fixture evidence.

## Commit & Pull Request Guidelines

Write concise imperative subjects, for example `Harden DataHub OSS evidence loop`. Keep commits focused. Pull requests should explain behavior, risk, verification commands, and configuration changes; include screenshots for UI work and workflow links for delivery changes.

## Security & Agent Boundaries

Copy `.env.example`; never commit `.env`, tokens, raw catalog responses, or runtime safety cases. Preserve exact-hash approval, repository allowlisting, GitHub-before-DataHub ordering, additive DataHub patches, and fail-closed behavior. Avoid unrelated refactors, and never let optional model output alter canonical artifacts or decisions.
