# Proposed incremental migration sequence

**Task 005.1 planning only; every slice requires explicit approval.** IDs 0002–0025 are illustrative, not reserved/generated revisions. The only actual revision remains 0001. All 61 source tables appear exactly once in 23 table slices, preceded by one zero-table privilege fence. Physical FK parent order is statically validated. No source SQL, migration command or model autogeneration was executed.

Use one linear Alembic chain with named shared metadata; every slice also follows its listed linear predecessor. Logical independence permits implementation preparation in parallel, not multiple heads: reorder uncreated slices after review, then assign definitive IDs before authoring. Do not rewrite applied revisions. Schema creation never means the associated feature is enabled.

## Logical dependency and independent work

- Global skill/graph roots do not depend on identity. Identity/profiles/consent can be designed independently, but private tables require the identity/privacy decisions.
- Role templates depend on graph roots; content/version work depends on skills and author identity; these are independent preparation lanes once roots are approved.
- Assessments and runs require approved content/scoring and job contracts. Evidence needs persisted trusted sources and model versions; scheduling needs enrollment/graph/model.
- Projects, integrations, community and career extensions can be prepared independently after identity/content/role parents. Portfolio requires project/evidence parents. Conversation schema and retrieval can be separate slices; vector approval need not block non-vector preparation.
- The full plan is not a commitment to implement P1/P2 in Task 005. Only an approved next slice proceeds. Provider/usage/budget/consent and sandbox gates must pass before any feature activation, irrespective of when its tables exist.

## Common upgrade and rollback policy

Create only the reviewed tables and approved named constraints/indexes/grants for a slice; no production student or fake evidence seeds. New-table creation and permission/RLS setup belong to the same bounded migration transaction before runtime use. New DB roles require explicit administrator tooling because lockin_migrator cannot create roles. Use the existing lockin schema and pre-enabled public vector extension; no startup migrations or create_all.

Downgrade/destructive rollback is tested in fresh disposable PostgreSQL only. Reverse child constraints/tables first, preserve vector and migration metadata controls, and never silently restore broad grants. Populated domain downgrades destroy student/evidence/version history; application rollback/forward-compatible expansion is preferred, with separately approved backup/restore and data-loss assessment. Adding large indexes/backfills later requires its own lock/transaction plan, not an unreviewed concurrent operation inside ordinary transactional DDL.

The permission fence additionally needs a provisioner change: existing provision_database regrants current/future DML. Approve a per-table/column policy and idempotent rerun tests alongside the fence. The original default-grant integration test must be deliberately strengthened to prove unlisted-table denial and explicit allowed-table DML; do not skip/delete it or manufacture a pass. No such code/test change occurs here.

| Proposed ID | Slice | Tables | Physical parents | Linear predecessor |
|---|---|---|---|---|
| 0002 | permission_fence | none; privilege policy only | 0001 infrastructure | 0001 |
| 0003 | skill_graph | skills, graph_versions, skill_edges | 0001 infrastructure | 0002 |
| 0004 | identity | app_users, profiles, user_roles, consents | 0001 infrastructure | 0003 |
| 0005 | institutions | institutions, memberships | 0004 | 0004 |
| 0006 | role_templates | career_roles, role_versions, role_requirements | 0003 | 0005 |
| 0007 | content_versions | content_items, content_versions, content_skills | 0003, 0004 | 0006 |
| 0008 | content_governance_scoring | content_reviews, assets, question_keys, judge_cases | 0004, 0007 | 0007 |
| 0009 | operations_core | jobs, outbox, idempotency_keys, audit_events, usage_events | 0004 | 0008 |
| 0010 | enrollment_progress | enrollments, career_explorations, lesson_progress | 0004, 0006, 0007 | 0009 |
| 0011 | assessment_runs | attempts, code_runs | 0004, 0007 | 0010 |
| 0012 | evidence_projections | model_versions, evidence_events, skill_estimates | 0003, 0004, 0007, 0011 | 0011 |
| 0013 | revision_reports | revision_states, weekly_reports | 0003, 0004, 0012 | 0012 |
| 0014 | planning | availability, commitments, plan_versions, plan_tasks | 0003, 0004, 0007, 0010, 0012 | 0013 |
| 0015 | curriculum | curriculum_subjects, subject_skills | 0003, 0004, 0005 | 0014 |
| 0016 | career_switch | switch_previews | 0004, 0006 | 0015 |
| 0017 | projects | project_enrollments, project_artifacts | 0004, 0007 | 0016 |
| 0018 | portfolio_resume | portfolio_artifacts, share_links, resume_drafts | 0004, 0012, 0017 | 0017 |
| 0019 | external_integrations | integrations, repository_links | 0004 | 0018 |
| 0020 | career_extensions | interview_sessions, opportunities, saved_opportunities | 0004, 0006 | 0019 |
| 0021 | community | peer_profiles, peer_requests, peer_blocks, peer_reports | 0004 | 0020 |
| 0022 | mentor | conversations, messages | 0004, 0012 | 0021 |
| 0023 | retrieval | document_chunks | 0007 | 0022 |
| 0024 | notifications | notifications | 0004 | 0023 |
| 0025 | billing | subscriptions, provider_events | 0004 | 0024 |

## Slice review cards

### 0002: permission_fence

- Tables/create order: none.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0001; physical parents infrastructure only. Additional activation/approval: DEC-003/004: replace broad future DML with explicit table grants; separately authorize scorer/worker roles. No domain table in this slice.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fence migration-owned default/current grants without touching user rows; keep operational readiness and migration-history restrictions; admin-provision any approved additional roles separately.
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0003: skill_graph

- Tables/create order: skills, graph_versions, skill_edges.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0002; physical parents infrastructure only. Additional activation/approval: DEC-001/004: approve stable IDs, named graph constraints, draft-only management and cycle serialization tests.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0004: identity

- Tables/create order: app_users, profiles, user_roles, consents.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0003; physical parents infrastructure only. Additional activation/approval: DEC-003: issuer/subject uniqueness, immutable actor mapping, consent event ordering, private access/RLS and erasure policy.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0005: institutions

- Tables/create order: institutions, memberships.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0004; physical parents 0004. Additional activation/approval: DEC-003/004: membership does not grant private access; approve membership lifecycle and tenant boundaries.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0006: role_templates

- Tables/create order: career_roles, role_versions, role_requirements.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0005; physical parents 0003. Additional activation/approval: DEC-001/004: immutable role/graph versions and reviewed publish governance.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0007: content_versions

- Tables/create order: content_items, content_versions, content_skills.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0006; physical parents 0003, 0004. Additional activation/approval: DEC-004/005: typed per-kind bodies, kind-specific lifecycle and published projection; no student secrets in JSON.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0008: content_governance_scoring

- Tables/create order: content_reviews, assets, question_keys, judge_cases.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0007; physical parents 0004, 0007. Additional activation/approval: DEC-003/004/007: independent reviewers, private scorer grants, safe assets and no public judge activation.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0009: operations_core

- Tables/create order: jobs, outbox, idempotency_keys, audit_events, usage_events.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0008; physical parents 0004. Additional activation/approval: DEC-003/005/006: typed minimal payloads, idempotency method scope, quotas/reservations and scrubbed audit retention.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0010: enrollment_progress

- Tables/create order: enrollments, career_explorations, lesson_progress.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0009; physical parents 0004, 0006, 0007. Additional activation/approval: DEC-001/004: active enrollment uniqueness, version preservation, progress has no mastery authority.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0011: assessment_runs

- Tables/create order: attempts, code_runs.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0010; physical parents 0004, 0007. Additional activation/approval: DEC-004/005/007: freeze start/hint/submit/terminal states, ownership composites, job binding and private case access.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0012: evidence_projections

- Tables/create order: model_versions, evidence_events, skill_estimates.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0011; physical parents 0003, 0004, 0007, 0011. Additional activation/approval: DEC-004/006: approve source provenance, stable-item admission, replay locking, numeric precision and model versions.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0013: revision_reports

- Tables/create order: revision_states, weekly_reports.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0012; physical parents 0003, 0004, 0012. Additional activation/approval: DEC-001/004/006: evidence/skill owner binding, local week, sparse-score policy and immutable report revisions.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0014: planning

- Tables/create order: availability, commitments, plan_versions, plan_tasks.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0013; physical parents 0003, 0004, 0007, 0010, 0012. Additional activation/approval: DEC-004/005: compare-and-swap, enrollment owner, nonoverlap, timezone/DST, array-reference policy and availability revision ownership.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0015: curriculum

- Tables/create order: curriculum_subjects, subject_skills.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0014; physical parents 0003, 0004, 0005. Additional activation/approval: DEC-003/004/005: exactly one student/institution owner; institution imports and version contracts remain P2 gates.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0016: career_switch

- Tables/create order: switch_previews.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0015; physical parents 0004, 0006. Additional activation/approval: DEC-004/005: owner, expiry/input-hash, enrollment/plan atomic workflow and preserved skill evidence.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0017: projects

- Tables/create order: project_enrollments, project_artifacts.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0016; physical parents 0004, 0007. Additional activation/approval: DEC-001/004/005: P0/P1 conflict, milestone persistence, immutable reviewed submissions and reviewed-at/rubric provenance.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0018: portfolio_resume

- Tables/create order: portfolio_artifacts, share_links, resume_drafts.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0017; physical parents 0004, 0012, 0017. Additional activation/approval: DEC-003/004/005: same-owner evidence/artifacts, fact approval, private exports and hashed expiring share capabilities.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0019: external_integrations

- Tables/create order: integrations, repository_links.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0018; physical parents 0004. Additional activation/approval: DEC-003/005: provider scopes, state/PKCE, selected repositories, encrypted secret references and revoke/delete.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0020: career_extensions

- Tables/create order: interview_sessions, opportunities, saved_opportunities.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0019; physical parents 0004, 0006. Additional activation/approval: DEC-003/005/006: rubric/consent and transcript lifecycle, licensed opportunity freshness and owned bookmarks.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0021: community

- Tables/create order: peer_profiles, peer_requests, peer_blocks, peer_reports.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0020; physical parents 0004. Additional activation/approval: DEC-003/005: opt-in skill-sharing contract, two-party state machine, symmetric request/block semantics and moderation scope.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0022: mentor

- Tables/create order: conversations, messages.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0021; physical parents 0004, 0012. Additional activation/approval: DEC-003/005/006: private history, message idempotency/speaker limits, model provenance and cancellation.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0023: retrieval

- Tables/create order: document_chunks.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0022; physical parents 0007. Additional activation/approval: DEC-003/006: approve embedding model/dimension/client adapter; licensed published corpus only, activation/versioning and no private-upload mixing.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0024: notifications

- Tables/create order: notifications.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0023; physical parents 0004. Additional activation/approval: DEC-003/005: quiet-hour/preferences persistence, opt-in/out and safe delivery payloads.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0025: billing

- Tables/create order: subscriptions, provider_events.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry. Exact per-table source constraints and proposed changes are in the [ownership registry](../../database/schemas/domain-ownership.md).
- Dependencies: linear predecessor 0024; physical parents 0004. Additional activation/approval: DEC-003/005/009: provider choice, verified signatures, deduplication/entitlement and legal retention; P2, no paid service now.
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade/limitations: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Verification: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss/operational risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

## Approval and contract gaps

No plan authorizes a 62nd entity or silently resolves the source corrections. Typed review provenance, durable erasure/delivery state, skill sharing, notification preferences and quota reservations may require additional columns or explicitly approved entities. Resolve these before the affected slice. Imported OpenAPI remains unchanged; list/read/state/queued-response/owner DTO gaps must be corrected through a separately reviewed contract patch before endpoint implementation.

## Task 005.2B implementation status

Developer authorized only 0002 permission_fence and 0003 skill_graph. These revisions and
three models/internal graph primitives are now implemented; all subsequent slices remain
proposals. See [implementation report](task-005.2-report.md). No developer database was migrated.
