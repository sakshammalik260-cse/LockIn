# Local infrastructure

## Scope and architecture

The root `compose.yaml` runs only PostgreSQL with pgvector and Valkey. Next.js and
FastAPI continue to run natively using the root README commands. Task 002 added
only infrastructure. Task 003 now adds role provisioning, client wiring and an
infrastructure migration baseline; see the backend configuration, database access
and migration guides. No product domain schema or AI features are implemented.
The existing `/health` endpoint remains a process health check.

```text
Native Next.js :3000       Native FastAPI :8000
                                  | future application connections
                     127.0.0.1:5432 / 127.0.0.1:6379
                                  |
                  Docker project: lockin-local
                  bridge: lockin-local_application
                    postgres:5432    valkey:6379
                         |                |
                  postgres_data      valkey_data
```

Compose service names resolve inside the dedicated bridge network. Published
ports bind only to IPv4 loopback. The bridge is not an `internal: true` network:
containers retain ordinary Docker bridge egress, and other containers deliberately
attached to this network can access the services. No application container is added.

## Selected versions

| Service | Upstream image tag | Version verified from registry metadata |
| --- | --- | --- |
| PostgreSQL + pgvector | `pgvector/pgvector:0.8.7-pg17-trixie` | PostgreSQL 17.12, pgvector 0.8.7, Debian Trixie |
| Valkey | `valkey/valkey:9.0.8-alpine3.24` | Valkey 9.0.8, Alpine 3.24 |

`compose.yaml` also pins each multi-platform manifest digest, so rebuilding a tag
upstream cannot silently change local binaries. Both images advertise Linux amd64
and arm64 support. PostgreSQL 17 is supported through November 2029. Valkey 9.0.8
is an upstream-listed stable release; this setup does not require the newest minor
series. Review release/security notices and deliberately update tag and digest
together when maintenance is authorized. Never change PostgreSQL major versions
against an existing data volume without an upgrade/backup plan.

Sources verified for this task:

- [pgvector upstream](https://github.com/pgvector/pgvector)
- [pgvector image tags](https://hub.docker.com/r/pgvector/pgvector/tags)
- [PostgreSQL support policy](https://www.postgresql.org/support/versioning/)
- [PostgreSQL image behavior](https://hub.docker.com/_/postgres)
- [Valkey upstream images](https://hub.docker.com/r/valkey/valkey)
- [Docker loopback publishing](https://docs.docker.com/engine/network/port-publishing/)

## Prerequisites and Windows

Use an existing Docker Engine/Desktop installation with the daemon running in
Linux container mode and Docker Compose with `up --wait` support. Task 002 detected
Engine 29.8.2, Compose 5.6.0, context `desktop-linux` and daemon OS `linux`.
No installation, PATH, permissions or system configuration changes are needed.
The setup uses local compute/storage and pulls public images; it provisions no
paid infrastructure. Docker Desktop licensing remains subject to its own terms.

Commands below run from the repository root in Git Bash. PowerShell may have a
different inherited PATH than Git Bash. The existing CLI on the verification
machine is located at:

```text
%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe
```

In PowerShell, invoke it explicitly if needed:

```powershell
& "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe" compose config --quiet
```

Do not edit global PATH or execution policy. In Git Bash, Docker `exec` command
arguments containing Linux paths may be rewritten by MSYS; use
`MSYS_NO_PATHCONV=1 docker ...` for those commands. The commands below avoid Linux
path arguments where possible. SQL input uses a quoted heredoc to avoid shell
expansion. Docker Compose resolves the relative initialization bind mount from
the Compose file, and mounts the SQL file read-only.

Check the current context rather than changing it automatically:

```bash
docker --version
docker compose version
docker context show
docker info --format '{{.OSType}} {{.ServerVersion}}'
```

## Environment configuration

Compose reads the ignored root `.env`. Task 002 created one only because none
existed, using a random local-only PostgreSQL password. No password is documented
or printed. Preserve this file; do not overwrite existing credentials.

For a fresh checkout, copy the template only when no `.env` exists:

```bash
if [ ! -e .env ]; then
  cp .env.example .env
fi
```

Edit `.env` privately and set a unique `POSTGRES_PASSWORD` before starting.
The example intentionally leaves it empty; Compose rejects missing/empty passwords.
Do not paste the file or full rendered Compose configuration into reports.
Use `docker compose config --quiet`, which validates without printing credentials.

| Variable | Default/example | Purpose |
| --- | --- | --- |
| `POSTGRES_DB` | `lockin` | Initial local database |
| `POSTGRES_USER` | `lockin` | Initial local bootstrap role |
| `POSTGRES_PASSWORD` | Empty in template; required | Local-only database password |
| `POSTGRES_PORT` | `5432` | Host loopback port; container port stays 5432 |
| `DATABASE_URL` | Legacy Task 002 reference | Bootstrap/admin reference; API deliberately ignores it |
| `APPLICATION_DATABASE_URL` | Generated by explicit role provisioning | Native API runtime connection as `lockin_app` |
| `MIGRATION_DATABASE_URL` | Generated separately | Alembic connection as `lockin_migrator` |
| `VALKEY_PORT` | `6379` | Host loopback port; container port stays 6379 |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | Future native cache connection, using the Redis-compatible URI scheme |

Connection URL examples (replace placeholders, URL-encode user/password):

```text
# Applications running natively on the host:
postgresql+psycopg://<USER>:<URL_ENCODED_PASSWORD>@127.0.0.1:<POSTGRES_PORT>/<DB>
redis://127.0.0.1:<VALKEY_PORT>/0

# Future application containers on the same Compose network:
postgresql+psycopg://<USER>:<URL_ENCODED_PASSWORD>@postgres:5432/<DB>
redis://valkey:6379/0
```

Task 003 adds `APPLICATION_DATABASE_URL` and `MIGRATION_DATABASE_URL` for runtime
and migration roles, preserving the old `DATABASE_URL` solely as an administrator
reference. The API now loads validated settings and connects to both services.
Provision roles explicitly as documented in database-access.md. Compose only passes
the explicit PostgreSQL variables to PostgreSQL, not the entire environment file.
Changing a host port or database credentials does not rebuild `DATABASE_URL` or
`REDIS_URL`: keep them synchronized manually. Shell environment variables can
override `.env` interpolation; check them privately if behavior is unexpected.
Never put server credentials in frontend files or `NEXT_PUBLIC_*` variables.

## Isolated integration and CI

Task 003.2 adds `compose.ci.yaml` and `pnpm run test:integration` for generated
credentials, random loopback ports and fresh tmpfs storage in a UUID-named project.
This does not reuse the developer services or named volumes described here. Only
that new project's containers/network/state are cleaned up after tests. See ci-cd.md
for the no-skip gate, cleanup ownership safeguards and GitHub Actions lifecycle.

## Start and stop

Inspect existing resources first; do not replace another project's containers or
volumes. The project name defaults to `lockin-local`; its resource names must be
kept stable to reuse the same data. If they already exist, inspect ownership before
running `up`. Do not pass a different project name accidentally.

```bash
docker ps -a
docker volume ls
docker compose config --quiet
docker compose pull
docker compose up -d --wait --wait-timeout 120
docker compose ps
```

Both services use `restart: unless-stopped`. Stop them while retaining containers
and volumes:

```bash
docker compose stop
```

Resume with `docker compose up -d --wait`. PostgreSQL gets 30 seconds for a clean
SIGINT shutdown; Valkey gets 20 seconds for shutdown persistence. Never remove
volumes, prune Docker resources or reset the database as a troubleshooting shortcut.

## PostgreSQL and pgvector verification

This connects inside the container over TCP using its existing environment,
without placing the password in command arguments or terminal output:

```bash
docker compose exec -T postgres sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -h 127.0.0.1 -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT version();
SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';
SELECT '[1,2,3]'::vector <-> '[4,5,6]'::vector AS l2_distance;
SELECT 1 - ('[1,0,0]'::vector <=> '[1,1,0]'::vector) AS cosine_similarity;
SQL
```

Expect PostgreSQL 17.12, extension `vector` 0.8.7, L2 distance approximately 5.19615,
and cosine similarity approximately 0.707107. No table or student data is created.

For an interactive session, omit `-T`, the heredoc and `-v` arguments. If a native
`psql` client is installed, connect from the host with a password prompt (substitute
your configured port, username and database):

```bash
psql --host=127.0.0.1 --port=5432 --username=lockin --dbname=lockin --password
```

### Initialization and existing volumes

`infrastructure/docker/postgres/init/001-enable-vector.sql` executes
`CREATE EXTENSION IF NOT EXISTS vector;` in `POSTGRES_DB`. It is idempotent, and
creates no application schema. The upstream entrypoint runs initialization files
only when the PostgreSQL data directory is empty. On an existing initialized volume,
changing this script, password, username or database variables does not rerun
initialization or alter existing roles/databases. A failed first initialization may
also leave a populated volume; investigate logs without deleting it.

If an existing compatible database needs the extension, run the following explicitly
against that database using its existing authorized credentials:

```bash
docker compose exec -T postgres sh -c 'exec psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "CREATE EXTENSION IF NOT EXISTS vector;"'
```

Extensions are per database. Password rotation and database creation on existing
volumes require deliberate SQL/admin operations, not environment edits or resets.

## Valkey verification and assumptions

Valkey is deliberately unauthenticated for a trusted local development machine.
It listens on container interfaces to support Docker networking; protected mode
is explicitly disabled so host-forwarded connections work. The published host
port remains `127.0.0.1` only. Anyone on the host or deliberately attached to this
Docker network can access it. This is not a production security configuration.

Persistence uses append-only files with `appendfsync everysec` plus an RDB snapshot
after 60 seconds with at least one change. A sudden failure may lose roughly the
last second of AOF writes. Neither AOF nor a named volume is a backup.

```bash
docker compose exec -T valkey valkey-server --version
docker compose exec -T valkey valkey-cli PING
docker compose exec -T valkey valkey-cli CONFIG GET appendonly appendfsync save
```

Use a unique temporary key, short expiry and explicit cleanup. Do not use `FLUSHDB`
or `FLUSHALL`:

```bash
infra_key="lockin:infra-check:$(date +%s)-$$"
docker compose exec -T valkey valkey-cli SET "$infra_key" healthy EX 60 NX
docker compose exec -T valkey valkey-cli GET "$infra_key"
docker compose exec -T valkey valkey-cli DEL "$infra_key"
docker compose exec -T valkey valkey-cli EXISTS "$infra_key"
```

Expect `PONG`, `OK`, `healthy`, `1`, then `0`. Native clients connect using the
documented `REDIS_URL`; no Redis service or additional client dependency is added.

## Storage, health, ports and logs

Named volumes are project-scoped:

- `lockin-local_postgres_data` mounts at `/var/lib/postgresql/data` for PostgreSQL 17.
- `lockin-local_valkey_data` mounts at `/data`.

They survive `docker compose stop`, container restarts and recreation. Unrelated
volumes are not used. Keep data in Docker-managed volumes, not the repository.

```bash
docker compose ps
docker volume inspect lockin-local_postgres_data lockin-local_valkey_data
docker inspect --format '{{json .Mounts}}' "$(docker compose ps -q postgres)"
docker inspect --format '{{json .Mounts}}' "$(docker compose ps -q valkey)"
docker inspect --format '{{json .NetworkSettings.Ports}}' "$(docker compose ps -q postgres)"
docker inspect --format '{{json .NetworkSettings.Ports}}' "$(docker compose ps -q valkey)"
docker compose logs --no-color --tail 100 postgres valkey
```

PostgreSQL readiness uses `pg_isready` over container TCP. Valkey readiness uses
`valkey-cli ping`. Neither health check substitutes for application-level connection
and authorization tests. Published mappings should show only `127.0.0.1`, with no
`0.0.0.0` or `::` host binding. Use targeted `docker inspect --format` fields;
unfiltered inspection includes the PostgreSQL password in the container environment.

## Troubleshooting

- **CLI missing:** use the existing Git Bash login environment or the explicit
  PowerShell executable above. Do not reinstall Docker or change system PATH.
- **Daemon unreachable/wrong OS:** inspect context and Docker Desktop state; the
  developer must make Docker's Linux daemon available. Do not silently switch context.
- **Password interpolation error:** privately set `POSTGRES_PASSWORD` in root `.env`.
  Avoid full rendered config output, which contains secrets.
- **Port already allocated:** identify the owner; do not kill it. Select a free
  `POSTGRES_PORT`/`VALKEY_PORT` in `.env` and update host connection URLs accordingly.
- **Unhealthy:** inspect `docker compose ps` and bounded service logs. On the first
  PostgreSQL start, temporary initialization shutdown/start messages are expected.
- **Authentication failed after editing `.env`:** the old password persists in the
  existing database. Restore matching local configuration or plan authorized rotation.
- **Extension missing:** inspect the initialization log and database name. Existing
  volumes skip initialization; use the idempotent extension command above if needed.
- **Bind source missing:** ensure the SQL file exists and run from the repository.
  Compose intentionally refuses to create a directory for a missing SQL file.
- **Image pull blocked:** check Docker registry/network availability; keep selected
  tags and digests intact. Do not substitute an unverified image.
- **Valkey persistence error:** inspect `/data` mount and logs without changing host
  permissions or deleting persisted data.

## Security boundaries and future production work

This configuration is for local development only. PostgreSQL retains a bootstrap
superuser for explicit provisioning; Task 003 uses separate runtime and migration
roles. Host connections use SCRAM without TLS. Its local Unix
socket authentication follows the upstream image initialization defaults. Valkey
has no authentication or TLS. Docker access itself is privileged; loopback binding
does not protect services from other local users/processes. No student information,
production passwords or provider credentials belong in these volumes.

Before production: create least-privilege application roles, validated server-side
settings, secret management, private network policies, database/Valkey authentication
and TLS, backup and restore verification, resource limits, observability and an
explicit image patch/upgrade process. Decide whether future Valkey data is disposable
cache or durable state. Evaluate hosting and licensing against the INR 5,000 budget
before any expense; no cloud provisioning is authorized by this task.

Task 003 implements backend configuration, database session lifecycle,
least-privilege access and migration conventions in the linked backend guides. Full schema design, migrations and
AI/ML work remain outside Task 002.

## Task 002 verification record (2026-11-28)

All required runtime checks succeeded using the existing Docker installation
outside the execution sandbox. Both services were left running and healthy.

- Compose configuration and semantic checks passed, including required-password
  rejection, port/database/user overrides, image digests and read-only initialization.
- Both upstream images were pulled successfully; no custom image was built.
- PostgreSQL reported 17.12 and pgvector 0.8.7. Container TCP and authenticated host
  TCP connections succeeded. All host authentication rules use SCRAM-SHA-256.
- L2 distance returned `5.196152422706632`; cosine similarity returned
  `0.7071067811865475`. Repeating extension initialization succeeded. No application
  tables were created.
- Valkey reported 9.0.8. Container and host PING returned PONG; unique temporary
  keys passed SET/GET/DEL and were removed. Runtime persistence settings matched
  AOF enabled, fsync every second and `save 60 1`.
- Clean stop/start preserved the PostgreSQL extension and a temporary Valkey value.
  The persistence-check key was deleted afterward. PostgreSQL explicitly logged
  that an existing database directory skips initialization.
- Actual container bindings were only `127.0.0.1:5432` and `127.0.0.1:6379`.
  Both project volumes and the dedicated network were attached correctly. Existing
  unrelated volumes `cgp_pgdata` and `rebootx_postgres_data` remained untouched.
- Logs showed clean startup/shutdown and successful AOF loading. PostgreSQL emitted
  its upstream local-socket trust warning; fast shutdown also logs the logical
  replication worker exiting with code 1 as part of termination. No unexpected
  service failure was observed. No host permissions or kernel settings were changed.
- Frontend ESLint, route type generation/TypeScript and production build passed.
  Backend pytest passed all four tests in 1.10 seconds with warnings treated as
  errors; Ruff lint/format and mypy passed. uv lock, locked sync/environment checks
  and 79-package compatibility checks passed. npm audit reported zero advisories
  across 443 dependencies. Both dependency lockfile SHA-256 hashes stayed unchanged.
- `git diff --check` passed; Git retains its existing README LF-to-CRLF warning.
  The root `.env` is ignored and its generated password is absent from versionable
  files. Ten documented Git Bash command blocks passed syntax validation.

The initial Docker lookup inside the sandbox failed, and the first Git Bash probe
had a PowerShell quoting error; an stdin-based probe outside the sandbox succeeded.
No Docker reinstall, context switch, global PATH change, destructive cleanup,
dependency upgrade, commit or paid provisioning was performed. There are no pending
Task 002 runtime checks; application integration and production hardening are future
work, not completed functionality.
