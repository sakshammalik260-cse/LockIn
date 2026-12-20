# LockIn

AI-powered Student Operating System for INCEPTRIX 2027. This repository currently
contains an engineering foundation: a Next.js starter frontend and a FastAPI API
with root, health and OpenAPI endpoints, plus local PostgreSQL/pgvector and Valkey
through Docker Compose. The backend now has validated settings, least-privilege database access, pooled
Valkey connectivity, readiness checks and an Alembic infrastructure baseline.
Internal synthetic domain foundations are implemented incrementally; public product APIs
remain unimplemented. The latest [evidence/mastery slice](docs/engineering/task-005.5D-report.md)
adds authoritative assessment evidence and immutable synthetic BKT estimates with closed
runtime permission fences. These parameters are uncalibrated; no production AI provider
or student readiness score is activated.

## Specifications

The [canonical documentation index](docs/README.md) links the complete product,
architecture, data/API, intelligence, design and research specifications. Start with
the [source inventory](docs/specifications/SOURCE_INVENTORY.md),
[requirements traceability](docs/specifications/TRACEABILITY.csv),
[open decisions](docs/decisions/decision-register.md) and
[Task 004 engineering report](docs/engineering/task-004-report.md).
Imported proposals preserve the complete vision; they do not establish implemented
features or approve domain migrations. See the
[90-day roadmap](docs/engineering/implementation-roadmap.md) for dependency gates.

## Stack and prerequisites

- Node.js **26.13.0** (`.node-version`), pnpm **10.34.9** (`packageManager`).
- Python **3.12.16** (`.python-version`), uv **0.13.6** (enforced by `tool.uv.required-version`).
- Next.js **16.4.6**, React **19.3.0**, TypeScript, Tailwind CSS.
- FastAPI, SQLAlchemy and Alembic in a uv workspace using the root `.venv`.
- Optional local infrastructure: Docker with Linux containers and Docker Compose
  (`up --wait` support); verified with Engine **29.8.2** and Compose **5.6.0**.
- PostgreSQL **17.12** with pgvector **0.8.7**, and Valkey **9.0.8**, using pinned
  upstream images. The frontend runs independently; API configuration requires the
  role/cache URLs, and readiness requires both services.

Use the pinned runtimes; plain `python` on your machine may resolve to another
version. Use `uv run` for backend commands. On Windows, if PowerShell blocks
`pnpm.ps1`, substitute `pnpm.cmd` for `pnpm` without changing execution policy.

## Local development

Run from the repository root:

```text
pnpm run setup:dev
```

The root pnpm workspace owns `apps/web` and future `packages/*` packages. The root
uv workspace owns `apps/api`. Do not run separate package initialization in apps.
Dependency install scripts follow the root workspace policy; `sharp` and
`unrs-resolver` retain the original explicit ignored-build policy.

In one terminal, start the frontend:

```text
pnpm run dev:web
```

Open <http://localhost:3000>. In a second terminal, start the API:

```text
pnpm run dev:api
```

API endpoints: <http://localhost:8000/>, <http://localhost:8000/health>, interactive
documentation at <http://localhost:8000/docs>, readiness at
<http://localhost:8000/health/ready>, liveness at <http://localhost:8000/health/live>, and schema at
<http://localhost:8000/openapi.json>. `/health` is a process-level response; it
does not verify external dependencies. For a local frontend production run, use
`pnpm --filter web build`, then `pnpm --filter web start`.

### Environment configuration

API lifespan loads validated configuration from the ignored root `.env`, independent
of the working directory; real environment variables override local values. The API
requires `APPLICATION_DATABASE_URL` for `lockin_app` and `REDIS_URL` for Valkey.
`MIGRATION_DATABASE_URL` is separate and used only by Alembic. Task 002's existing
bootstrap `DATABASE_URL` remains preserved and is deliberately ignored by the API.
Provision the local roles after starting infrastructure (instructions below).
No Gemini or other provider keys are required. The frontend does not yet call the API.

When a future integration needs frontend configuration, put public values such as
`NEXT_PUBLIC_API_URL=http://localhost:8000` in `apps/web/.env.local`. Next.js reads
environment files from the app directory. Never copy backend secrets into that file
or expose them through `NEXT_PUBLIC_*`. Keep any local root/backend `.env` private;
environment files are ignored and example files are allowed. Do not overwrite an
existing local environment file when copying a template.

### Local PostgreSQL and Valkey

See [the local infrastructure guide](docs/engineering/local-infrastructure.md) for
connection URLs, verification queries, persistence, Windows/Git Bash commands and
security limitations. Keep Next.js and FastAPI running natively.

For a fresh checkout, copy `.env.example` to `.env` only if `.env` does not already
exist. Privately set a unique local-only `POSTGRES_PASSWORD`; the example leaves it
empty and Compose refuses to start without it. Task 002 created an ignored local
file with a generated password on the verification machine. Never overwrite it or
publish its contents. Host connection URLs use `127.0.0.1`; future containers on
the same network use `postgres` and `valkey` service names.

From the repository root with Docker's Linux daemon running:

```text
docker compose config --quiet
docker compose pull
docker compose up -d --wait --wait-timeout 120
docker compose ps
```

PostgreSQL publishes `127.0.0.1:5432` and Valkey `127.0.0.1:6379` by default.
Configure host ports with `POSTGRES_PORT`/`VALKEY_PORT`. Named volumes retain data.
The PostgreSQL initialization script enables `vector` only on a new empty volume;
existing volumes retain their databases and credentials. Valkey has local AOF/RDB
persistence and no authentication; this is trusted local development configuration.

Provision local roles and apply the infrastructure-only migration baseline:

```text
uv run --locked --package lockin-api python -m lockin_api.db.provision
uv run --locked --package lockin-api alembic -c database/alembic.ini upgrade head
```

Provisioning appends missing generated runtime/migration URLs without replacing
existing `.env` values. It is explicit and repeatable, including on existing volumes.
It creates no domain tables. Read the role and security boundaries in the guides:

- [Backend configuration and tests](docs/engineering/backend-configuration.md)
- [Database access and provisioning](docs/engineering/database-access.md)
- [Migration conventions](docs/engineering/database-migrations.md)

Stop safely without deleting data:

```text
docker compose stop
```

If PowerShell cannot find Docker, use Git Bash or the existing executable at
`$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe`. Do not change
global PATH. Use `config --quiet`: full rendered configuration includes credentials.

## Verification and CI

Four SHA-pinned GitHub Actions workflows cover frontend, backend unit checks,
isolated infrastructure integration and security. They target pull requests and
pushes to `main`/`develop`, merge queues and manual dispatch; security also runs
weekly. No deployment or remote protection setting is configured automatically.
See [CI/CD and quality gates](docs/engineering/ci-cd.md) for security controls,
required checks, reports, failure troubleshooting and recommended protections.

Portable commands from the repository root:

```text
pnpm run check:web
pnpm run check:api
pnpm run test:integration
pnpm run check:workflows
pnpm run check:secrets
pnpm run check
```

`check:api` runs Ruff, mypy, unit/contract/CI-helper tests with warnings as errors,
locked consistency and the Python advisory audit. `test:integration` creates fresh
UUID-named PostgreSQL/Valkey containers with generated credentials and tmpfs storage,
checks migrations and readiness, runs all real tests and cleans up only its own
resources. It does not require or modify developer `.env`, databases or volumes.
Zero tests or skipped integration fixtures fail the gate. The original 56 backend
checks remain intact; CI-helper regressions add coverage for the new safeguards.

Reports are written to ignored `reports/`. Security tools are checksum-verified and
kept in ignored `.ci-tools/`. Network is needed for initial dependencies, advisory
queries and checker downloads. Production builds use versioned local Geist fonts,
with license/provenance under `apps/web/src/app/fonts`; Google font downloads are
no longer required. `.gitattributes` keeps repository text LF and binary assets intact.

Use `pnpm.cmd run ...` when PowerShell blocks `pnpm.ps1`; do not change execution
policy. If uv's default cache is inaccessible, use a writable `UV_CACHE_DIR` or
`uv --cache-dir <directory> ...` for that command. The Python gates use fresh pytest
temporary directories and do not change filesystem permissions.

## Repository structure

```text
LockIn/
  AGENTS.md                 Engineering and coding-agent rules
  .gitattributes            Portable line endings and binary preservation
  compose.yaml              Local PostgreSQL/pgvector and Valkey
  compose.ci.yaml           Isolated test tmpfs storage override
  apps/
    api/
      src/lockin_api/        core, db, cache, api/v1 and application lifespan
      tests/                Original contracts, unit and real integration tests
      pyproject.toml        API dependencies and test/lint configuration
    web/
      src/app/              Next.js App Router starter
      public/               Starter assets
      AGENTS.md             Next.js-specific agent instructions
  packages/                 Reserved: api-client, design-tokens, shared-types, ui
  .github/workflows/        Frontend, backend, integration and security CI
  .github/ci-tools.json      Verified checker versions/checksums
  assets/branding/          Reserved brand assets
  content/                  Reserved learning and career content directories
  contracts/                Reserved cross-module contracts
  database/alembic.ini       Migration configuration without credentials
  database/migrations/       Alembic environment and infrastructure baseline
  database/                 Also reserved: diagrams, schemas, seeds
  docs/                     Architecture, decisions, design, engineering, product,
                            research and foundation migration records
  infrastructure/docker/    PostgreSQL initialization SQL
  infrastructure/           Also reserved: environments, monitoring, terraform
  intelligence/             Reserved intelligence components
  scripts/                  Portable quality, advisory, tooling and CI lifecycle commands
  tests/engineering/        CI gate and safe-cleanup regressions
  tests/                    Also reserved: e2e, integration, performance, security
  workers/                  Reserved background workers
  pnpm-workspace.yaml       JavaScript workspace and dependency build policy
  pnpm-lock.yaml            Authoritative JavaScript dependency resolutions
  pyproject.toml            Non-package uv workspace root
  uv.lock                   Authoritative Python dependency resolutions
```

Directories marked reserved are currently empty and Git will not preserve them in a
fresh checkout. Nested frontend pnpm files were consolidated into the root while
retaining their exact originals under `docs/foundation/original-web-pnpm/` with
`.original` extensions; these records are not active configuration.

## Current limitations and follow-up

- The frontend retains create-next-app content and metadata. There is no frontend/API
  integration, authentication, authorization, domain persistence, rate limiting,
  observability wiring or deployment configuration. Settings, explicit CORS and
  dependency connectivity are now implemented.
- The `lockin-api` launcher now starts the real API and honors validated host/port/log
  settings. Migrations and privileged provisioning remain separate operator commands.
- Docker/Compose is available through the existing per-user Docker Desktop install.
  Local services are defined in `compose.yaml`; database/cache connectivity is wired,
  while domain features and AI/ML remain unimplemented. Local infrastructure is not production security or a backup plan.
- `fastapi[standard]` includes cloud deployment tooling and transitive packages such
  as `fastapi-cloud-cli`, `agent-detector` and `sentry-sdk`. They are unused by the
  current API. Consider the documented `standard-no-fastapi-cloud-cli` extra or an
  explicit minimal runtime dependency set in a separately reviewed change.
- HTTPX is currently used through TestClient; it may belong in development
  dependencies unless production integrations need it. SQLAlchemy, Alembic, Psycopg
  and pydantic-settings now power the backend foundation; Valkey 6.2.0 is the one
  newly added runtime client. Structlog and tenacity remain unused; existing package
  versions were preserved.
- Node 26 is the existing pin, while `@types/node` targets 20. Review runtime support
  and type-version alignment before deployment rather than silently changing them.
- CI workflows are implemented; actual GitHub-hosted execution and manual branch
  protections must be confirmed after commit/push and PR creation. Next product work
  still requires the original detailed schema and domain/security review.

Verification on 2026-11-28 found no npm audit advisories and no OSV matches for the
80 Python registry packages in `uv.lock`. Advisory coverage is not a security
guarantee. The local `apps/api/.pytest_cache` could not initially be read in the
sandbox, so tests were run with cache writing disabled. A subsequent read-only
inspection outside the sandbox covered all directories and found no nested Git
repositories. See the Task 001 engineering report for execution details.
