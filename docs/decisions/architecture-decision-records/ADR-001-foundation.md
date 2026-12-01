# ADR-001: Modular monolith and existing data foundation
Status: approved repository engineering direction; implemented **foundation only**.

Context: small team/budget, existing Next/FastAPI monorepo and native app development. Decision: retain one modular FastAPI backend, PostgreSQL/pgvector, Valkey, synchronous request-scoped SQLAlchemy units of work, separate migration role, no startup migrations; root workspaces own dependencies. Evidence: AGENTS.md, actual source core/db/cache/api/v1 and revision 0001, compose.yaml, locked manifests and four CI workflows.

Consequences: no domain feature is implied; runtime cannot use bootstrap administrator URLs. New tables need source schema/permissions review. Keep linear Alembic revisions and shared vector extension. Hosted CI/deployment success is not established by workflow existence.
