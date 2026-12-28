# Domain foundation review package

Task 005.1, 1 December 2026. **Every design below is proposed and requires developer approval.** Nothing here creates a model, table, revision, authentication system or product endpoint. All 30 FRs and the full long-term vision remain in scope; source P0/P1/P2 labels and thresholds retain their original draft status.

| Deliverable | Canonical document |
|---|---|
| Modular monolith and 21 requested domain evaluations | [Domain architecture](domain-architecture.md) |
| GitHub integration review | [Source boundaries and proposed workflow](../github-integration.md) |
| Acyclic service dependencies and workflow interfaces | [Dependency graph](dependency-graph.md), [machine graph](domain-map.json) |
| All 61 tables: ownership, constraints, cardinality, access, lifecycle, APIs and requirements | [Ownership registry](../../../database/schemas/domain-ownership.md), [JSON](../../../database/schemas/domain-ownership.json), [CSV](../../../database/schemas/domain-ownership.csv) |
| Existing ORM architecture and future conventions | [SQLAlchemy conventions](sqlalchemy-conventions.md) |
| Actor, tenant, consent, RLS and database grants | [Identity/privacy proposal](identity-privacy.md) |
| Trusted grading, evidence, projections and provenance | [Evidence integrity](evidence-integrity.md) |
| Alternatives, trade-offs and approval requests | [Decision proposals](decision-proposals.md) |
| All-table incremental migration sequence | [Migration plan](../../engineering/domain-migration-plan.md), [machine plan](../../engineering/domain-migration-plan.json) |
| Future PostgreSQL acceptance tests | [Database testing strategy](../../engineering/database-testing-strategy.md) |
| Exact Task 005.2 recommendation and later slices | [Task breakdown](../../engineering/task-005-breakdown.md) |
| Inspection findings, actual validation and limitations | [Task 005.1 report](../../engineering/task-005.1-report.md) |

Precedence: original contracts/SQL and Task 004 source registries remain immutable evidence; this package refines **proposed** ownership and corrections, not approved schema. Existing [decision register](../../decisions/decision-register.md) stays pending. Implementation starts only after the relevant recommendations and corrections receive explicit signoff. No private-data slice may proceed on the basis of this import alone.

## Task 005.2B approved subset

The three-table catalog foundation, shared metadata registration, internal bounded
graph service and permission fence are implemented under explicit developer approval.
All other proposals remain pending. See [implementation report](../../engineering/task-005.2-report.md).
