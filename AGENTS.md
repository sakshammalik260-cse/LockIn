# LockIn engineering instructions

## Architecture and scope

- LockIn is an AI-powered Student Operating System. The repository is a monorepo;
  the backend follows a modular monolith direction, not separate microservices.
- `apps/web`: Next.js App Router, React, strict TypeScript, Tailwind CSS.
- `apps/api`: Python 3.12.16, FastAPI, source package `src/lockin_api`, tests in `tests`.
  `core/`, `db/`, `cache/` and `api/v1/` implement configuration, data resources and
  operational endpoints. Domain models require the original approved schema review.
- The root `compose.yaml` provides local PostgreSQL with pgvector and Valkey.
  Apps run natively; FastAPI connects with least-privilege roles and a pooled Valkey
  client. AI/ML remains planned.
  Empty directories do not imply implemented services or product functionality.
- `packages/*` is reserved for shared frontend packages. Other reserved directories
  and current limitations are described in the root README.

## Development conventions

- Before coding, read the relevant domain documents in [the canonical index](docs/README.md),
  the [requirement matrix](docs/specifications/TRACEABILITY.csv) and open
  [decisions](docs/decisions/decision-register.md). Cite FR/NFR IDs in changes/tests,
  update implementation and test evidence in traceability, and report deviations.
- Follow approved architecture, reviewed database/API contracts and the approved
  [design system](docs/design/design-system.md). Imported drafts are not approval
  for domain migrations, providers or dependencies. Preserve original sources;
  never execute reference SQL/Python/HTML/SVG as application code. Protect student
  ownership/consent, add meaningful acceptance/security tests, and never present
  sample functionality, proposed thresholds or fabricated metrics as real results.

- Use Node from `.node-version`, pnpm 10.34.9, Python from `.python-version`, and uv.
  Run workspace commands from the repository root. On Windows use `pnpm.cmd` if
  PowerShell blocks `pnpm.ps1`; do not change global execution policy.
- The root `pnpm-workspace.yaml` and `pnpm-lock.yaml` own JavaScript dependencies.
  The root uv workspace and `uv.lock` own Python dependencies and the root `.venv`.
  Do not initialize nested workspaces, lockfiles, virtual environments or Git repos.
- Keep manifests and lockfiles consistent; use frozen/locked installs. Explain
  dependency additions, removals and upgrades, and avoid unrelated version churn.
- Local infrastructure uses the `lockin-local` Compose project, dedicated bridge,
  localhost-only published ports and named volumes. Pin upstream image tags and
  manifest digests; explain version changes. Follow `docs/engineering/local-infrastructure.md`.
- Compose credentials belong in the ignored root `.env`; preserve existing files.
  Validate with `docker compose config --quiet`. Never print full interpolated
  Compose configuration or unfiltered container inspection, which can expose secrets.
- Preserve existing containers and persistent volumes. Never run volume deletion,
  destructive pruning or database resets without explicit approval. PostgreSQL init
  scripts run only on empty volumes; keep them idempotent and distinct from migrations.
- Normal API code uses `APPLICATION_DATABASE_URL` as `lockin_app`; Alembic uses
  `MIGRATION_DATABASE_URL` as `lockin_migrator`. Never use bootstrap `DATABASE_URL`
  or POSTGRES administrator credentials in application code. Provision roles only
  through explicit local administrator tooling; preserve existing environment values.
- Use synchronous database/cache operations in synchronous routes or worker threads.
  Sessions are request/unit-of-work scoped, transactions explicit, and cleanup belongs
  to lifespan. Never run migrations or `metadata.create_all()` at application startup.
- Migrations live in `database/migrations`, use shared named metadata and a linear
  revision chain. Review the original detailed product schema before domain revisions.
  Never drop the shared vector extension on downgrade or grant runtime migration DML.
- Preserve working behavior and configuration. Prefer small, typed, explicit changes.
  Keep backend domain boundaries clear as modules are introduced; avoid premature
  services or abstractions. Use Ruff for Python formatting and import ordering.
- Read `apps/web/AGENTS.md` and relevant installed Next.js documentation before
  frontend code changes. Do not edit generated Next.js types or build output.

## Required verification

From the root, run checks appropriate to the change; before handing off foundation
or dependency changes, run the full set below:

```text
pnpm run setup:dev
pnpm run check:web
pnpm run check:api
pnpm run test:integration
pnpm run check:workflows
pnpm run check:secrets
git diff --check
```

`pnpm run check` combines all quality gates. Backend unit checks include
`tests/engineering`, warnings-as-errors, JUnit validation and dependency inspection.
The integration command uses only fresh `lockin-ci-<uuid>` projects, generated
credentials, random loopback ports and tmpfs storage from `compose.ci.yaml`.
It must remove its owned containers/network/state on success or failure, never
attach/delete developer named volumes, and reject missing or skipped real tests.
The Task 003 direct local pytest mode still retains databases and must not be used
as the CI execution path. Follow `docs/engineering/ci-cd.md` and the data guides.

For infrastructure changes, also validate Compose without printing secrets and
verify role permissions, vector, cache, migrations, readiness and cleanup. Preserve
base image versions/digests unless a change is explicitly authorized. Check Docker's
Linux daemon before execution; never claim checks passed without executing them.

All GitHub Actions must use reviewed immutable SHAs, minimal permissions, bounded
job runtimes and safe PR triggers. Never run untrusted PR code through
`pull_request_target`, privileged follow-on workflows or self-hosted runners. Do
not expose repository/production secrets to PR jobs, interpolate event text into
shell scripts, upload credential/state directories or weaken gates to obtain a pass.
Keep secret-scanner exceptions narrowly justified and review changes to CI/security
configuration. Reports are allowlisted; local credentials and binaries remain ignored.

Toolchain pins live in `.node-version`, packageManager, `.python-version` and root
`tool.uv.required-version`; keep workflow setup inputs consistent. `.gitattributes`
defines line endings. Self-hosted font files require their upstream license/provenance;
do not change product typography/design while maintaining build reproducibility.
Do not change remote repository protection/billing settings or claim remote workflow
success without actual execution. No staging, commits, pushes or branch changes are
authorized by routine local verification.

Use meaningful regression tests for behavior changes. Do not suppress failing checks,
skip tests to manufacture a pass, or report unexecuted checks as successful. Record
warnings, network restrictions and tooling failures. Dependency audits are advisory
database checks, not a guarantee that dependencies are safe.

## Security and agent boundaries

- Never print, expose or commit credentials, real `.env` files, service account keys,
  private keys, tokens or personal student data. Use placeholder-only examples.
- `NEXT_PUBLIC_*` values are public. Keep provider keys and privileged service calls
  on the backend. Validate configuration and inputs at trust boundaries as features
  are implemented; protect student data and enforce authorization for user resources.
- Keep environments, dependency directories, caches, generated output and credentials
  ignored. Do not change ignore rules to make secrets or generated artifacts trackable.
- Do not introduce mock behavior as production functionality or claim an unconnected
  health endpoint checks a database/cache. Explain operational limitations.
- Do not change the approved stack, implement unrelated features, change global system
  configuration, provision paid infrastructure, delete user files or perform destructive
  operations without explicit authorization. Obtain approval for destructive operations.
- Do not commit, push, merge, change branches, deploy, or message external parties
  unless explicitly instructed. Stop at the authorized task boundary; local infrastructure
  work does not authorize domain schema/features, authentication or AI/ML implementation.
  The data foundation includes only infrastructure migration 0001; domain changes
  require the original detailed schema and explicit authorization.
