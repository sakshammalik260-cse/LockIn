# Proposed database entity registry and migration review

Task 005.8C implements [0020_github_integration](../../docs/architecture/github-integration.md)
after 0019. The source labels the original pair Career. The
[ownership registry](domain-ownership.md) assigns both to Integrations.
The [approved extensions](approved-extensions.json) record github_commands and
github_activities separately. Projects owns the private snapshot column.
See the [DDL decisions](../../docs/engineering/task-005.8C-proposal.md)
and [report](../../docs/engineering/task-005.8C-report.md).

Task 005.8B adds `portfolio_artifacts` and `share_links` (`projects`-owned) plus
`resume_drafts` (`career`-owned) in approved `0019_portfolio_resume`: **48 domain
models**, **49 tables including migration history**, single head `0019`. See the
[proposal](../../docs/engineering/task-005.8B-proposal.md),
[architecture](../../docs/architecture/portfolio-resume.md) and
[report](../../docs/engineering/task-005.8B-report.md). Runtime access remains denied.

Task 005.8A adds `project_enrollments` and `project_artifacts` (`projects`-owned) in
approved `0018_projects`: **45 domain models**, **46 tables including migration
history**, single head `0018`. See the [proposal](../../docs/engineering/task-005.8A-proposal.md),
[architecture](../../docs/architecture/project-recommendation.md) and
[report](../../docs/engineering/task-005.8A-report.md). Runtime access remains denied.

Task 005.5D adds exactly model_versions, evidence_events and skill_estimates, all
intelligence-owned, in approved `0013_evidence_mastery`: **33 domain models**,
**34 tables including migration history**. Source definitions below remain preserved
evidence; the [approved contract](../../docs/engineering/task-005.5D-schema-proposal.md),
[architecture](../../docs/architecture/evidence-mastery.md) and
[report](../../docs/engineering/task-005.5D-report.md) describe implemented deviations.
Runtime access remains denied; no extra table, provider or public API.

Task 005.5C adds `attempts` (learning) and `code_runs` (coding) in `0012`:
30 registered domain models, 31 tables including migration history. See the
[Task 005.5C report](../../docs/engineering/task-005.5C-report.md).

Task 005.5B adds exactly enrollments, career_explorations and lesson_progress in 0011:
28 registered domain models, 29 tables including migration history. See the
[approved schema](../../docs/engineering/task-005.5B-schema-proposal.md) and
[report](../../docs/engineering/task-005.5B-report.md).

Task 005.5A added five operations tables in 0010. Original 61-table source definitions remain unchanged. See
[reconciliation](../../docs/engineering/durable-operations-source-deviations.md) and
[report](../../docs/engineering/task-005.5A-report.md); runtime activation remains denied.

Task 005.1 follow-up: [complete domain ownership proposal](domain-ownership.md), [machine JSON](domain-ownership.json) and [CSV](domain-ownership.csv) add per-table keys/cardinality/access/retention/requirements/API mappings and migration dependencies. Source definitions below remain unchanged evidence; proposed ownership/corrections require developer approval. See the [incremental plan](../../docs/engineering/domain-migration-plan.md) before any future model or revision.

61 CREATE TABLE statements parsed from immutable schema.sql; zero domain migrations are created. [Machine registry](entity-registry.json) retains full definitions (all columns, PK/FK/check/unique constraints), explicit indexes, ownership/isolation/lifecycle fields and parent dependencies. The source SQL is never executed. DATABASE.md lists the same table names; ERs are partial projections, not authoritative full schema.

| Table | Domain | Purpose | PK/FK and constraints | Indexes | Parents |
|---|---|---|---|---|---|
| app_users | identity | Map verified external auth subject; never store passwords. | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); auth_subject text NOT NULL UNIQUE | PK/UNIQUE only; query indexes TBD | none |
| profiles | identity | Pilot limited to confirmed adults; preferences are private. | user_id uuid PRIMARY KEY REFERENCES app_users(id) ON DELETE CASCADE; education_year smallint CHECK (education_year BETWEEN 1 AND 4) | PK/UNIQUE only; query indexes TBD | app_users |
| user_roles | identity | user roles records (name-derived; detailed semantics unresolved) | user_id uuid REFERENCES app_users(id) ON DELETE CASCADE; role text CHECK (role IN ('student','author','reviewer','admin','campus')); PRIMARY KEY(user_id,role) | PK/UNIQUE only; query indexes TBD | app_users |
| consents | identity | Append-only grant/revocation history; latest event controls use. | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE | PK/UNIQUE only; query indexes TBD | app_users |
| institutions | campus | institutions records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); slug text UNIQUE NOT NULL | PK/UNIQUE only; query indexes TBD | none |
| memberships | campus | memberships records (name-derived; detailed semantics unresolved) | institution_id uuid REFERENCES institutions(id); user_id uuid REFERENCES app_users(id) ON DELETE CASCADE; membership_role text NOT NULL CHECK(membership_role IN ('student','coordinator')); PRIMARY KEY(institution_id,user_id) | PK/UNIQUE only; query indexes TBD | app_users, institutions |
| skills | catalog | skills records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); slug text UNIQUE NOT NULL | PK/UNIQUE only; query indexes TBD | none |
| graph_versions | catalog | graph versions records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); version int UNIQUE NOT NULL; state text NOT NULL CHECK(state IN ('draft','published','retired')) | PK/UNIQUE only; query indexes TBD | none |
| skill_edges | catalog | Validate DAG transactionally before publish. | graph_id uuid REFERENCES graph_versions(id); prerequisite_id uuid REFERENCES skills(id); skill_id uuid REFERENCES skills(id); PRIMARY KEY(graph_id,prerequisite_id,skill_id); CHECK(prerequisite_id<>skill_id) | PK/UNIQUE only; query indexes TBD | graph_versions, skills |
| career_roles | catalog | career roles records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); slug text UNIQUE NOT NULL | PK/UNIQUE only; query indexes TBD | none |
| role_versions | catalog | role versions records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); role_id uuid NOT NULL REFERENCES career_roles(id); graph_id uuid NOT NULL REFERENCES graph_versions(id); state text NOT NULL CHECK(state IN ('draft','published','retired')); UNIQUE(role_id,version) | PK/UNIQUE only; query indexes TBD | career_roles, graph_versions |
| role_requirements | catalog | role requirements records (name-derived; detailed semantics unresolved) | role_version_id uuid REFERENCES role_versions(id); skill_id uuid REFERENCES skills(id); weight numeric NOT NULL CHECK(weight>0); target numeric NOT NULL CHECK(target>0 AND target<=1); semester smallint NOT NULL CHECK(semester BETWEEN 1 AND 8); effort_minutes int NOT NULL CHECK(effort_minutes>0); PRIMARY KEY(role_version_id,skill_id) | PK/UNIQUE only; query indexes TBD | role_versions, skills |
| enrollments | learning | enrollments records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; role_version_id uuid NOT NULL REFERENCES role_versions(id) | CREATE UNIQUE INDEX one_active_enrollment ON enrollments(user_id) WHERE active; | app_users, role_versions |
| career_explorations | learning | career explorations records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE | PK/UNIQUE only; query indexes TBD | app_users |
| content_items | catalog | content items records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); kind text NOT NULL CHECK(kind IN ('lesson','video','visualizer','quiz','problem','paper','project','interview')); slug text NOT NULL UNIQUE | PK/UNIQUE only; query indexes TBD | none |
| content_versions | catalog | Published payload immutable; retire and publish a new version atomically. | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); item_id uuid NOT NULL REFERENCES content_items(id); state text NOT NULL CHECK(state IN ('draft','review','approved','published','retired')); author_id uuid REFERENCES app_users(id) ON DELETE SET NULL; UNIQUE(item_id,version) | CREATE UNIQUE INDEX one_published_content ON content_versions(item_id) WHERE state='published'; ; CREATE INDEX content_lookup ON content_versions(item_id,state); | app_users, content_items |
| content_skills | catalog | content skills records (name-derived; detailed semantics unresolved) | content_version_id uuid REFERENCES content_versions(id); skill_id uuid REFERENCES skills(id); weight numeric NOT NULL DEFAULT 1 CHECK(weight>0); PRIMARY KEY(content_version_id,skill_id) | PK/UNIQUE only; query indexes TBD | content_versions, skills |
| content_reviews | catalog | content reviews records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); version_id uuid NOT NULL REFERENCES content_versions(id); reviewer_id uuid REFERENCES app_users(id) ON DELETE SET NULL; decision text NOT NULL CHECK(decision IN ('approve','reject')) | PK/UNIQUE only; query indexes TBD | app_users, content_versions |
| assets | catalog | assets records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); version_id uuid NOT NULL REFERENCES content_versions(id); object_key text NOT NULL UNIQUE | PK/UNIQUE only; query indexes TBD | content_versions |
| question_keys | private | Only scorer/content reviewers; never catalog API. | version_id uuid PRIMARY KEY REFERENCES content_versions(id) | PK/UNIQUE only; query indexes TBD | content_versions |
| judge_cases | private | judge cases records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); version_id uuid NOT NULL REFERENCES content_versions(id); UNIQUE(version_id,ordinal) | PK/UNIQUE only; query indexes TBD | content_versions |
| lesson_progress | learning | lesson progress records (name-derived; detailed semantics unresolved) | user_id uuid REFERENCES app_users(id) ON DELETE CASCADE; version_id uuid REFERENCES content_versions(id); status text NOT NULL CHECK(status IN ('started','completed')); PRIMARY KEY(user_id,version_id) | PK/UNIQUE only; query indexes TBD | app_users, content_versions |
| attempts | learning | attempts records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; version_id uuid NOT NULL REFERENCES content_versions(id); mode text NOT NULL CHECK(mode IN ('practice','diagnostic','independent','revision')); hints_used int NOT NULL DEFAULT 0 CHECK(hints_used>=0); state text NOT NULL CHECK(state IN ('queued','graded','failed')); score numeric CHECK(score BETWEEN 0 AND 1) | CREATE INDEX attempts_user_time ON attempts(user_id,created_at DESC); | app_users, content_versions |
| code_runs | learning | code runs records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; version_id uuid NOT NULL REFERENCES content_versions(id); attempt_id uuid UNIQUE REFERENCES attempts(id) ON DELETE CASCADE; mode text NOT NULL CHECK(mode IN ('custom','sample','submit')); state text NOT NULL CHECK(state IN ('queued','running','succeeded','failed','cancelled')) | PK/UNIQUE only; query indexes TBD | app_users, attempts, content_versions |
| evidence_events | learning | Server-authoritative evidence only; no client/LLM writes. | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; skill_id uuid NOT NULL REFERENCES skills(id); attempt_id uuid REFERENCES attempts(id) ON DELETE CASCADE; source_type text NOT NULL CHECK(source_type IN ('assessment','judge','project_review')); item_id uuid REFERENCES content_items(id); UNIQUE(user_id,skill_id,source_type,source_id) | CREATE UNIQUE INDEX one_independent_item ON evidence_events(user_id,skill_id,item_id) WHERE independent AND item_id IS NOT NULL; ; CREATE INDEX evidence_replay ON evidence_events(user_id,skill_id,occurred_at,event_seq); | app_users, attempts, content_items, skills |
| model_versions | intelligence | model versions records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); UNIQUE(family,version) | PK/UNIQUE only; query indexes TBD | none |
| skill_estimates | intelligence | skill estimates records (name-derived; detailed semantics unresolved) | user_id uuid REFERENCES app_users(id) ON DELETE CASCADE; skill_id uuid REFERENCES skills(id); model_id uuid REFERENCES model_versions(id); probability numeric CHECK(probability BETWEEN 0 AND 1); evidence_count int NOT NULL CHECK(evidence_count>=0); distinct_items int NOT NULL CHECK(distinct_items>=0); PRIMARY KEY(user_id,skill_id,model_id) | PK/UNIQUE only; query indexes TBD | app_users, model_versions, skills |
| revision_states | intelligence | revision states records (name-derived; detailed semantics unresolved) | user_id uuid REFERENCES app_users(id) ON DELETE CASCADE; skill_id uuid REFERENCES skills(id); interval_days int NOT NULL CHECK(interval_days>=1); last_event_id uuid REFERENCES evidence_events(id) ON DELETE SET NULL; PRIMARY KEY(user_id,skill_id) | CREATE INDEX revision_due ON revision_states(user_id,due_at); | app_users, evidence_events, skills |
| availability | planning | availability records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; weekday smallint NOT NULL CHECK(weekday BETWEEN 0 AND 6); CHECK(start_local<end_local) | PK/UNIQUE only; query indexes TBD | app_users |
| commitments | planning | commitments records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; kind text NOT NULL CHECK(kind IN ('class','exam','rest','personal','deadline')); CHECK(starts_at<ends_at) | PK/UNIQUE only; query indexes TBD | app_users |
| plan_versions | planning | plan versions records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; enrollment_id uuid NOT NULL REFERENCES enrollments(id) ON DELETE CASCADE; graph_id uuid NOT NULL REFERENCES graph_versions(id); model_id uuid REFERENCES model_versions(id); state text NOT NULL CHECK(state IN ('draft','active','superseded')); UNIQUE(user_id,version) | CREATE UNIQUE INDEX one_active_plan ON plan_versions(user_id) WHERE state='active'; | app_users, enrollments, graph_versions, model_versions |
| plan_tasks | planning | plan tasks records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); plan_id uuid NOT NULL REFERENCES plan_versions(id) ON DELETE CASCADE; skill_id uuid REFERENCES skills(id); version_id uuid REFERENCES content_versions(id); state text NOT NULL CHECK(state IN ('pending','done','skipped')); CHECK(starts_at<ends_at) | CREATE INDEX plans_tasks_time ON plan_tasks(plan_id,starts_at); | content_versions, plan_versions, skills |
| weekly_reports | intelligence | weekly reports records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; model_id uuid REFERENCES model_versions(id); score numeric CHECK(score BETWEEN 0 AND 100); UNIQUE(user_id,week_start,revision) | PK/UNIQUE only; query indexes TBD | app_users, model_versions |
| curriculum_subjects | campus | curriculum subjects records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); institution_id uuid REFERENCES institutions(id); user_id uuid REFERENCES app_users(id) ON DELETE CASCADE; term smallint CHECK(term BETWEEN 1 AND 8); CHECK((institution_id IS NULL)<>(user_id IS NULL)) | PK/UNIQUE only; query indexes TBD | app_users, institutions |
| subject_skills | campus | subject skills records (name-derived; detailed semantics unresolved) | subject_id uuid REFERENCES curriculum_subjects(id) ON DELETE CASCADE; skill_id uuid REFERENCES skills(id); PRIMARY KEY(subject_id,skill_id) | PK/UNIQUE only; query indexes TBD | curriculum_subjects, skills |
| conversations | mentor | conversations records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE | PK/UNIQUE only; query indexes TBD | app_users |
| messages | mentor | messages records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE; speaker text NOT NULL CHECK(speaker IN ('user','assistant')); model_id uuid REFERENCES model_versions(id) | CREATE UNIQUE INDEX mentor_client_message ON messages(conversation_id,client_message_id) WHERE client_message_id IS NOT NULL; ; CREATE INDEX messages_thread ON messages(conversation_id,created_at); | conversations, model_versions |
| switch_previews | career | switch previews records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; role_version_id uuid NOT NULL REFERENCES role_versions(id) | PK/UNIQUE only; query indexes TBD | app_users, role_versions |
| document_chunks | mentor | 768 dimensions proposed; select compatible embedding configuration before migration. | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); version_id uuid NOT NULL REFERENCES content_versions(id); UNIQUE(version_id,ordinal,embedding_model) | PK/UNIQUE only; query indexes TBD | content_versions |
| project_enrollments | career | project enrollments records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; version_id uuid NOT NULL REFERENCES content_versions(id) | PK/UNIQUE only; query indexes TBD | app_users, content_versions |
| project_artifacts | career | project artifacts records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); enrollment_id uuid NOT NULL REFERENCES project_enrollments(id) ON DELETE CASCADE; reviewer_id uuid REFERENCES app_users(id) ON DELETE SET NULL | PK/UNIQUE only; query indexes TBD | app_users, project_enrollments |
| integrations | career | integrations records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; UNIQUE(user_id,provider) | PK/UNIQUE only; query indexes TBD | app_users |
| repository_links | career | repository links records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); integration_id uuid NOT NULL REFERENCES integrations(id) ON DELETE CASCADE; UNIQUE(integration_id,provider_repo_id) | PK/UNIQUE only; query indexes TBD | integrations |
| interview_sessions | career | interview sessions records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; role_version_id uuid REFERENCES role_versions(id); kind text NOT NULL CHECK(kind IN ('technical','hr')) | PK/UNIQUE only; query indexes TBD | app_users, role_versions |
| opportunities | career | opportunities records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); source_url text NOT NULL UNIQUE; state text NOT NULL CHECK(state IN ('draft','published','expired')) | PK/UNIQUE only; query indexes TBD | none |
| saved_opportunities | career | saved opportunities records (name-derived; detailed semantics unresolved) | user_id uuid REFERENCES app_users(id) ON DELETE CASCADE; opportunity_id uuid REFERENCES opportunities(id); PRIMARY KEY(user_id,opportunity_id) | PK/UNIQUE only; query indexes TBD | app_users, opportunities |
| portfolio_artifacts | career | portfolio artifacts records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; evidence_id uuid REFERENCES evidence_events(id) ON DELETE SET NULL; project_artifact_id uuid REFERENCES project_artifacts(id) ON DELETE SET NULL; visibility text NOT NULL DEFAULT 'private' CHECK(visibility IN ('private','shared')); provenance text NOT NULL CHECK(provenance IN ('self_reported','reviewed','assessed')) | PK/UNIQUE only; query indexes TBD | app_users, evidence_events, project_artifacts |
| share_links | career | share links records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); artifact_id uuid NOT NULL REFERENCES portfolio_artifacts(id) ON DELETE CASCADE; token_hash text UNIQUE NOT NULL | PK/UNIQUE only; query indexes TBD | portfolio_artifacts |
| resume_drafts | career | resume drafts records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE | PK/UNIQUE only; query indexes TBD | app_users |
| peer_profiles | community | peer profiles records (name-derived; detailed semantics unresolved) | user_id uuid PRIMARY KEY REFERENCES app_users(id) ON DELETE CASCADE | PK/UNIQUE only; query indexes TBD | app_users |
| peer_requests | community | peer requests records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); sender_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; recipient_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; state text NOT NULL CHECK(state IN ('pending','accepted','declined','cancelled')); CHECK(sender_id<>recipient_id); UNIQUE(sender_id,recipient_id) | PK/UNIQUE only; query indexes TBD | app_users |
| peer_blocks | community | peer blocks records (name-derived; detailed semantics unresolved) | blocker_id uuid REFERENCES app_users(id) ON DELETE CASCADE; blocked_id uuid REFERENCES app_users(id) ON DELETE CASCADE; PRIMARY KEY(blocker_id,blocked_id); CHECK(blocker_id<>blocked_id) | PK/UNIQUE only; query indexes TBD | app_users |
| peer_reports | community | peer reports records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); reporter_id uuid REFERENCES app_users(id) ON DELETE SET NULL; reported_id uuid REFERENCES app_users(id) ON DELETE SET NULL | PK/UNIQUE only; query indexes TBD | app_users |
| notifications | ops | notifications records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE | PK/UNIQUE only; query indexes TBD | app_users |
| subscriptions | ops | subscriptions records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE; provider_ref text UNIQUE NOT NULL | PK/UNIQUE only; query indexes TBD | app_users |
| jobs | ops | jobs records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid REFERENCES app_users(id) ON DELETE CASCADE; state text NOT NULL CHECK(state IN ('queued','running','succeeded','failed','cancelled')) | CREATE INDEX jobs_claim ON jobs(state,run_after,lease_until); | app_users |
| outbox | ops | outbox records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid REFERENCES app_users(id) ON DELETE CASCADE | CREATE INDEX outbox_pending ON outbox(created_at) WHERE delivered_at IS NULL; | app_users |
| idempotency_keys | ops | idempotency keys records (name-derived; detailed semantics unresolved) | user_id uuid REFERENCES app_users(id) ON DELETE CASCADE; PRIMARY KEY(user_id,route,key) | PK/UNIQUE only; query indexes TBD | app_users |
| audit_events | ops | audit events records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); actor_id uuid REFERENCES app_users(id) ON DELETE SET NULL | PK/UNIQUE only; query indexes TBD | app_users |
| provider_events | ops | provider events records (name-derived; detailed semantics unresolved) | PRIMARY KEY(provider,event_id) | PK/UNIQUE only; query indexes TBD | none |
| usage_events | ops | usage events records (name-derived; detailed semantics unresolved) | id uuid PRIMARY KEY DEFAULT gen_random_uuid(); user_id uuid REFERENCES app_users(id) ON DELETE SET NULL; request_key text NOT NULL UNIQUE; estimated_cost_inr numeric NOT NULL CHECK(estimated_cost_inr>=0) | PK/UNIQUE only; query indexes TBD | app_users |

## Ownership, isolation, retention and vector review

Migration owner: lockin_migrator, explicit named lockin metadata, one linear Alembic chain after existing 0001. Domain service ownership follows SDD, except evidence ownership needs DEC-004. Student rows with user_id need actor equality; child rows require a join to owner; sender/recipient and campus membership need role-specific checks; global catalog data needs published projections excluding private keys. Operational rows with optional user IDs require privileged scope, not wildcard student access. Each JSON entity includes these unresolved policy markers; table-level policies are not approved.

Data deletion follows FK actions in each exact definition, plus vendor/object cleanup; CASCADE alone does not remove external blobs. Nullable SET NULL references in audit/content/reviews and usage may retain identifiers in JSON; redact these. Explicit per-table retention and deletion SLAs remain unresolved for every table, including lawful audit/billing retention and consent history. document_chunks alone declares vector(768); compatible embedding configuration/version must be approved before migration. No ANN index until query/corpus evidence justifies it.

## Concrete findings and proposed corrections

- plan_versions.user_id and enrollment_id can reference different students; portfolio_artifacts.evidence_id/project_artifact_id can cross owners; code_runs.attempt_id and revision_states.last_event_id need matching user/skill validation. Propose composite ownership constraints plus service checks; unresolved.
- evidence_events.source_id is polymorphic with no FK; item_id is nullable, allowing the partial one_independent_item index to be bypassed for null items. Define accepted source validation, immutable content/model provenance and stable-item eligibility before scorer work.
- Publication, independent reviewer, graph acyclicity and evidence immutability are service/transaction rules; SQL CHECKs do not enforce them. Role publish has no independent review relation specified.
- Plan task times have ordering checks but no overlap/availability/prerequisite constraint; scheduling must validate all hard constraints transactionally.
- Several open text state/kind fields and JSON blobs lack enumerations/per-kind constraints; jobs attempts and token counters lack nonnegative checks. Add checks only after approved lifecycle/DTO review.
- Indexes cover evidence replay, jobs claim, outbox, due revision, messages, attempts and plan tasks, but not every FK/query. Review FK child-side indexes from representative queries; do not add blanket indexes.
- Current provisioner grants broad future DML to lockin_app. Private question_keys/judge_cases and server-authoritative evidence need narrower grants before domain migrations. Source only revokes PUBLIC, not runtime access.
- SQL uses unnamed inline constraints; future Alembic revisions must use shared metadata names and explicit CHECK names. BEGIN/CREATE EXTENSION/search_path from reference must not be pasted into migration startup. Vector remains administrator-provisioned and survives downgrade.

## Proposed ordered migration strategy (approval required)

1. Freeze identities, ownership, role matrix, deletion behavior, JSON schemas and UUID/auth mapping; test compatibility with PostgreSQL and synchronous SQLAlchemy.
2. Identity + catalog roots (users, profiles, consent, institutions, skills, graph versions, role versions and content versions); resolve cyclic author/reviewer governance without bypassing constraints.
3. Enrollment/learning/private scoring and operational roots (jobs/outbox/idempotency/audit); explicitly restrict runtime/private writes.
4. Evidence + model registry, skill estimates and revision; enforce duplicate provenance and replay ordering.
5. Availability/commitments, plan versions/tasks, reports and curriculum mapping; add stale-plan and owner checks.
6. Mentor/messages/chunks after embedding/privacy selection; then career/project/share/integration/community/campus/notification/billing slices by approved phase.
7. For each small linear revision: reviewed DDL/lock budget, named constraints, synthetic fixtures, owner/permission tests, upgrade/downgrade/re-upgrade in fresh isolated storage, autogeneration check, restore proof and rollback plan. No applied revision rewriting.

This strategy is a proposal, not generated revisions or permission to modify a database.

## Task 005.2B implemented slice

Only skills, graph_versions and skill_edges are implemented in 0003 after the 0002
permission fence. Source constraints above remain historical evidence; approved additions
include bounded canonical slugs/text, positive versions and lifecycle/immutability guards.
Graphs persist edge endpoints, with no isolated-vertex membership, historical label editing
or global active pointer. See [report](../../docs/engineering/task-005.2-report.md).

## Task 005.3B private identity implementation

app_users, profiles and user_roles now have implemented persistence evidence; their
source definitions remain unchanged historical entries. auth_identities is an approved
addition tracked separately in [approved extensions](approved-extensions.json), outside
the original 61-table inventory. There is no competing app_users.auth_subject column.
All four private tables have zero runtime grants and default-deny RLS with no policies.
At Task 005.3B, consents and institutions were not implemented; the consent and
institution updates below supersede those statuses. See [source deviations](../../docs/engineering/identity-source-deviations.md)
and [implementation report](../../docs/engineering/task-005.3B-report.md).

## Task 005.3C.2 implemented consent subset

consents is implemented in 0005, bringing mapped domain tables to eight (plus Alembic
metadata in PostgreSQL). The 61 source entries retain their original definitions;
implementation evidence/deviations separately record NO ACTION, revisions, request
keys, constraints and guards. All five private identity/consent tables retain zero
runtime grants and no-policy RLS. No operational authorization exists.
See [consent deviations](../../docs/engineering/consent-source-deviations.md) and
[report](../../docs/engineering/task-005.3C.2-report.md).

## Task 005.3D.2 implemented institution and membership subset

institutions and memberships are implemented in 0006_institution_membership, bringing
mapped domain tables to ten (11 PostgreSQL tables including alembic_version). The 61
source entries retain their original definitions; [institution deviations](../../docs/engineering/institution-source-deviations.md)
and [report](../../docs/engineering/task-005.3D.2-report.md) record surrogate
membership UUIDs, partial non-terminal uniqueness, NO ACTION FKs, canonical slug/cohort
bounds, lifecycle/version guards, zero runtime/PUBLIC grants and no-policy RLS.

## Task 005.4.2 implemented role templates

Revision 0007 adds exactly career_roles, role_versions and role_requirements; shared metadata registers 13 domain models. C1-C6 approve bounds, mandatory/optional mapping, independent semantic version/revision counters and lifecycle guards. All three tables retain zero runtime/PUBLIC privileges and no-policy RLS. Original 61-table definitions above remain unchanged reference evidence. See [deviations](../../docs/engineering/role-source-deviations.md) and [report](../../docs/engineering/task-005.4.2-report.md).

## Task 005.4.3 implemented draft content

Revision 0008_learning_content adds exactly content_items, content_versions and content_skills; shared metadata now registers 16 domain models. Bodies use strict versioned educational payloads with version-local objectives and pinned graph IDs. All content remains draft-only, with zero runtime/PUBLIC privileges and no-policy RLS. Source definitions above remain immutable evidence; [implementation decisions and source deviations](../../docs/engineering/task-005.4.3-report.md) describe the actual bounded schema.

## Task 005.4.4 implemented internal governance

0009 adds exactly content_reviews/assets (catalog), question_keys (learning), judge_cases (coding) and extends ContentVersion lifecycle/binding through the new migration. Metadata registers 20 domain models; the database has 21 tables including history. Previous revisions are unchanged. Private material remains runtime/PUBLIC denied with no-policy RLS. See [actual schema, deviations and tests](../../docs/engineering/task-005.4.4-report.md); original source definitions above remain evidence.
