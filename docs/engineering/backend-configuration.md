# Backend configuration and lifecycle

## Architecture

The API is a modular monolith. `core/config.py` owns validated settings and safe
configuration errors; `db/` owns engines, sessions and explicit local provisioning;
`cache/client.py` owns Valkey transport and namespacing. `api/v1/router.py` currently
contains operational health routes mounted without a version prefix to preserve
contracts. Future domain packages belong under `modules/`; no empty domain scaffold
or invented product schema is included.

Settings and pooled clients initialize in FastAPI lifespan. Importing `main:app`
does not load credentials or connect to services. Initialization creates lazy pools,
not a database transaction. Shutdown closes the cache client/pool and disposes the
SQLAlchemy engine, including partial initialization and error paths. Migrations and
administrator provisioning never run automatically at startup.

The synchronous Psycopg/SQLAlchemy and Valkey strategy keeps transaction ownership
explicit and uses the existing driver. Synchronous FastAPI routes/dependencies run
in worker threads. Do not perform these blocking operations directly in `async def`
routes; use synchronous routes or deliberate thread offloading. An async conversion
would require reviewing the complete engine, session, driver and cache lifecycle.

## Environment loading and profiles

`Settings` reads the repository root `.env` using the source location, independent
of the command's working directory. Precedence is explicit constructor arguments,
real environment variables, root dotenv values, then defaults. Unknown root settings
(such as future Gemini credentials) are ignored. They are not required at startup.

`APP_ENV` accepts exactly `development`, `testing`, or `production`:

- Development uses bounded local defaults; runtime/migration URLs remain required.
- Testing requires a `lockin_test_` database and `lockin:test:` cache namespace. Unit
  tests disable dotenv loading and use synthetic credentials; real integration tests
  explicitly opt into administrator provisioning of a new test database.
- Production rejects debug/DEBUG logging, loopback service defaults, unverified
  PostgreSQL TLS, unauthenticated/non-TLS Valkey, the development namespace and empty
  or HTTP CORS origins. Passwords must be at least 24 characters. These checks are
  minimum safeguards, not proof that a deployment is secure.

Connection URLs are `SecretStr` fields excluded from repr and masked in JSON/model
serialization. Configuration failure messages expose field names, not input values.
Do not log `get_secret_value()`, raw dotenv dictionaries, full environment variables,
Pydantic errors with input values, or database/cache exception strings. The native
server launcher honors `API_HOST`, `API_PORT` and `LOG_LEVEL`.

The separate `MigrationSettings` requires only the migration URL and shared database
settings. Normal application settings do not retain the migration or bootstrap URL.
The legacy `DATABASE_URL` from Task 002 is preserved but deliberately ignored by API
and migration code. Use `APPLICATION_DATABASE_URL` and `MIGRATION_DATABASE_URL`.

## Configuration reference

Use `.env.example` for placeholders. Never overwrite an existing `.env`.

| Variable | Default / requirement |
| --- | --- |
| `APP_NAME`, `APP_VERSION` | `LockIn`, `0.1.0` |
| `APP_ENV` | `development` |
| `APP_DEBUG` | `false`; generic host `DEBUG` is ignored |
| `API_HOST`, `API_PORT` | `127.0.0.1`, `8000` |
| `LOG_LEVEL` | `INFO`; DEBUG/INFO/WARNING/ERROR/CRITICAL accepted |
| `APPLICATION_DATABASE_URL` | Required `postgresql+psycopg://lockin_app:<encoded-password>@<host>:<port>/<database>` |
| `MIGRATION_DATABASE_URL` | Required for migration tooling only; user must be `lockin_migrator` |
| `DATABASE_CONNECT_TIMEOUT` | 3 seconds, integer 1?30 |
| `DATABASE_STATEMENT_TIMEOUT` | Runtime default 3 seconds; migration settings default 30; maximum 300 |
| `DATABASE_POOL_SIZE` | 5, range 1?50, per API process |
| `DATABASE_MAX_OVERFLOW` | 5, range 0?50, per process |
| `DATABASE_POOL_TIMEOUT` | 3 seconds, maximum 30 |
| `REDIS_URL` | Required redis/rediss-compatible Valkey URL; no URL query overrides |
| `CACHE_CONNECT_TIMEOUT`, `CACHE_OPERATION_TIMEOUT` | 2 seconds each, maximum 30 |
| `CACHE_MAX_CONNECTIONS` | 10, range 1?100, per process |
| `CACHE_KEY_NAMESPACE` | `lockin:development`; production must use `lockin:production` |
| `CORS_ORIGINS` | JSON array of exact HTTP(S) origins, default `[]`; wildcards/paths rejected |

Database URLs reject multi-host and arbitrary query options; TLS options are allowed.
Production requires `sslmode=verify-full` and `sslrootcert`. Production cache requires
`rediss://` with a password and certificate verification from the client's default
TLS policy. Configure trust roots and secrets deliberately before deployment.

CORS credentials are disabled because authentication is not implemented. Configured
origins allow the listed REST methods and Content-Type/Authorization headers. Empty
origins deny cross-origin browser access while same-origin/native requests work.

## Native startup and operational contracts

After local role provisioning (see database-access.md):

```text
uv sync --locked --package lockin-api
uv run --locked --package lockin-api lockin-api
```

For reload during development, the existing explicit Uvicorn command still works:

```text
uv run --locked --package lockin-api uvicorn lockin_api.main:app --reload --host 127.0.0.1 --port 8000
```

Explicit Uvicorn flags control that command's bind settings; use the launcher to
honor validated `API_HOST`/`API_PORT` automatically. Do not enable debug in production.

Existing `/`, `/health`, `/openapi.json` and unknown-route contracts remain intact.
Additions:

- `GET /health/live`: same `{"status":"healthy","service":"lockin-api"}` liveness
  response as `/health`, without contacting dependencies.
- `GET /health/ready`: runs PostgreSQL `SELECT 1` and Valkey PING; returns 200 and
  `status: ready` only if both succeed, otherwise 503 and `status: not_ready`.
  `checks.database` and `checks.cache` contain only `available`/`unavailable`.
  The response is not cached and contains no URLs, exception messages or stack traces.

A dependency outage does not prevent liveness. Missing/invalid required configuration
fails lifespan clearly. Readiness checks use the same runtime role and pools as the
application. Pool, connect, SQL and socket timeouts bound individual operations;
checks execute sequentially, so budgets add up. This is not a single HTTP deadline.
Size probes and deployment timeouts accordingly. Readiness does not verify schema
revision currency or all domain permissions.

## Valkey library and scope

The new `valkey>=6.2.0,<7` dependency is the maintained Valkey community Python client,
licensed MIT and compatible with Python 3.12. Version 6.2.0 was tested against the
existing Valkey 9.0.8 service. No Redis server replaces Valkey. The client reuses
connections, disables automatic retries for bounded checks, and sets explicit connect
and operation timeouts. The wrapper prefixes every data key with its namespace,
requires explicit TTL on writes and sanitizes transport errors. This is connectivity,
not an application cache strategy, rate limiter or queue.

Sources: [client repository](https://github.com/valkey-io/valkey-py),
[MIT license](https://github.com/valkey-io/valkey-py/blob/main/LICENSE).

## CI and isolated regression commands

Task 003.2 adds `pnpm run check:api` for unit/contract/CI-helper gates and
`pnpm run test:integration` for isolated real infrastructure. These are the preferred
portable commands; see ci-cd.md. The isolated runner uses generated credentials and
fresh tmpfs containers and cleans them up, leaving developer data untouched. JUnit
validation fails if tests skip or no tests execute. The direct commands below remain
available for the original explicitly selected local mode and retain their databases.

## Tests and Windows

From the root, run unit/contract tests without service access:

```text
uv run --locked --package lockin-api pytest -c apps/api/pyproject.toml apps/api/tests -m "not integration" -W error
uv run --locked --package lockin-api ruff check apps/api database/migrations
uv run --locked --package lockin-api ruff format --check apps/api database/migrations
uv run --locked --package lockin-api mypy --config-file pyproject.toml apps/api/src apps/api/tests database/migrations
```

Real integration tests require the local services and provisioned role URLs:

```bash
LOCKIN_RUN_INTEGRATION=1 uv run --locked --package lockin-api pytest -c apps/api/pyproject.toml apps/api/tests -m integration -W error
```

PowerShell:

```powershell
$env:LOCKIN_RUN_INTEGRATION = '1'
uv run --locked --package lockin-api pytest -c apps/api/pyproject.toml apps/api/tests -W error
```

Without that flag the integration tests explicitly skip. The full flagged suite
runs both unit and real tests. Mocked readiness failures are labeled unit tests;
integration tests use real authenticated connections and closed loopback ports for
transport failures without stopping services.

Integration databases are newly named `lockin_test_<uuid>`, contain only migration
metadata and synthetic probe tables, and use unique cache namespaces. Temporary keys
and probe rows are removed. Databases are retained for inspection to honor the task's
no-database-deletion rule; names are recorded in the OS temporary directory's
`lockin-task003-integration-databases.txt`. Cleanup requires a separately reviewed
operation. Never point tests at existing application data or run them concurrently
with local role/password changes.

If the existing pytest cache is inaccessible, add `-p no:cacheprovider`. If pytest's
shared temporary directory has different access permissions between sandboxed and
normal execution, pass `--basetemp` with a **new unique nonexistent** path under the
OS temporary directory. Pytest can clear an existing base directory, so never pass
an existing user directory. Do not change ACLs. Use `pnpm.cmd` for frontend checks
when PowerShell blocks `pnpm.ps1`; Docker's existing per-user path is in the local
infrastructure guide. No global settings changes are needed.

## Task 003 verification record (2026-11-28)

- Final full suite: **56 passed in 8.87 seconds**, warnings treated as errors,
  no skips: 51 unit/original-contract tests and 5 real integration tests. The
  original four health tests are byte-for-byte unchanged. Unit transport failures
  are mocked; one in-memory SQLite unit harness checks SQLAlchemy transaction
  semantics. Real PostgreSQL tests independently verify the authoritative behavior.
- Real tests verified both role logins, restricted runtime flags and effective DDL
  denial, migration schema ownership, default table/sequence grants, commit/rollback,
  vector 0.8.7, cache operations/cleanup and 200/503 readiness using real transports.
- Alembic upgrade, downgrade, repeated upgrade and autogeneration check passed on
  isolated databases. Local application revision is `0001 (head)`; its only table
  is `lockin.alembic_version`. Provisioning was repeated successfully without data
  deletion or changes to existing environment values.
- A temporary native HTTP server started from the `apps/api` working directory:
  `/`, `/health`, `/health/live`, `/health/ready` and `/openapi.json` all returned
  200 with real dependencies. The server stopped gracefully and disposed resources.
- Ruff lint and formatting passed (25 files checked by the formatter); mypy passed
  across 24 source files, including tests and migration Python files. The root
  mypy configuration enables the installed Pydantic plugin, preserving root-command
  checking of environment-supplied required settings.
- Frontend ESLint, route type generation/TypeScript, production build and frozen
  lock validation passed. npm audit reported zero advisories for 443 dependencies.
- uv lock validation, locked sync/environment consistency and installed dependency
  compatibility passed (80 packages). OSV returned no matches for all 81 registry
  packages in the lock. Only Valkey 6.2.0 was added; existing package versions and
  the frontend lockfile were unchanged. Advisory coverage is not a safety guarantee.
- Baseline comparison found 26 new versionable files and 8 modified files. Frontend
  source, infrastructure images/Compose and original test contracts stayed unchanged.
  Existing `.env` values were preserved; two generated URLs were appended. All three
  local database passwords are distinct and absent from versionable source/config/docs.
- Initial verification found Ruff/type errors that were corrected. Two early unit
  runs had 10 failures from an unrelated host `DEBUG` variable; the application now
  uses `APP_DEBUG`. The initial real suite had 4 passes/1 failure because its CREATE
  DATABASE denial probe ran inside a transaction; autocommit corrected the probe.
  A combined run then had 50 passes/3 temporary-directory fixture errors from sandbox
  permission differences. A fresh unique temporary base directory resolved those
  errors without ACL changes. The subsequent full run passed all 53 tests; after
  adding cleanup/launcher regressions, the final full run passed all 56.
- Git diff/whitespace checks passed. Git still reports its existing README LF-to-CRLF
  warning. No test databases or persistent volumes were deleted. Existing services
  remain healthy. No staging, commits, pushes, branch changes, paid infrastructure,
  authentication, domain schema or AI/ML implementation was performed.

Future work still requires the original detailed schema, domain/security review,
production network/TLS/secret/backup decisions and CI. Integration databases remain
available for inspection and need separately authorized cleanup.
