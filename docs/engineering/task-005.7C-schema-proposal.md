# Task 005.7C curriculum integration approval checkpoint

Status: **APPROVED with conditions and IMPLEMENTED.** 26 December 2026. The text below is
the checkpoint as reviewed, before implementation. The
[architecture](../architecture/curriculum-integration.md) is the final contract and the
[report](task-005.7C-report.md) records verification.

Conditions added by the approval:

- C1: no reliance on the stored count alone; sealed sets refuse every later change,
  including a replacement that keeps the count. No publication state.
- C2: synthetic preparation for P2, not completion of it. No authority from a global role.
- C3: reject duplicate selections and two versions of the same subject. Persisted
  selection is deferred.
- C5: the 256 limit counts stable subjects, not versions, and must hold under concurrency.

Implementation clarification: the owner row lock serializes both the subject limit and the
version sequence, so no separate lock on the lineage's first row is taken.

Requirements: FR-25 (P0 manual mapping, P2 institutional configuration) and FR-04
(subject-to-skill alignment), with NFR-01/03/04. FR-03, FR-13, FR-16 and FR-26 are
consumed through their existing contracts.

## 1. Why implementation stopped

The [source schema](../specifications/original/schema.sql) (lines 404-420) defines two
tables, both owned by Campus and assigned to 0017:

| Table | Source columns |
| --- | --- |
| `curriculum_subjects` | `id` PK, `institution_id`, `user_id`, `title` NOT NULL, `term` 1-8, `version` int DEFAULT 1, exactly one of institution or user |
| `subject_skills` | `subject_id`, `skill_id`, composite PK |

**The blocking gap.** FR-25 says "preserve versions", and its proposed acceptance
criterion says "retain prior mapping versions". The source cannot do this:

- `id` alone is the primary key, so one subject cannot hold versions 1 and 2 under the
  same identity. Each version must be a separate row.
- No column links those rows. If a student has two subjects titled "Mathematics", both
  at version 1, a version 2 row cannot be attributed to either one.
- Matching by title is prohibited by the task. Updating the row in place destroys the
  earlier version.

The [ownership registry](../../database/schemas/domain-ownership.md) already records
this: "stable subject identity/version uniqueness and institution membership/import
lifecycle incomplete". The [migration plan](domain-migration-plan.md) holds "institution
imports and version contracts" as P2 gates. No later decision resolves either point.
Task 005.7C sections 3 and 5 require a proposal when this happens.

## 2. Decisions requested

### C1. Subject version identity (blocking)

Add three columns to `curriculum_subjects`:

| Column | Contract |
| --- | --- |
| `lineage_id` uuid NOT NULL | Stable subject identity. Self-FK to the `id` of version 1 |
| `skill_count` smallint NOT NULL | Seals the mapping set, as `plan_versions.task_count` seals tasks |
| `created_at` timestamptz NOT NULL | Database-assigned time of the version |

- `UNIQUE (lineage_id, version)` and `CHECK ((version = 1) = (lineage_id = id))`.
- An insert guard requires the same owner as the lineage and version = previous + 1.
- Both tables are append-only. A deferred guard checks `skill_count` at commit, so a
  mapping cannot be added to an existing version later.
- The current version is the highest version in the lineage. No lifecycle state is added.
- Revising needs the expected current version and fails with `stale_version` otherwise.

Alternatives: update in place (loses history), or a separate `curricula` or
`curriculum_versions` table (adds a third table and an academic program concept that the
source does not define). **Recommendation: approve the three columns.**

### C2. Institution-owned subjects

The source allows institution ownership, but FR-25 places institutions at P2 and its
criterion defers institutional imports until a separate contract is approved. FR-04 says
an admin maps subjects, while the OpenAPI operation is student-only.

- **(a) Recommended.** Implement both owners as internal synthetic services. Students
  manage their own subjects and need no membership. A coordinator with an effective
  membership manages subjects of that institution only. Effective student members can
  read them. No import, term template or publication workflow.
- (b) Implement student-owned subjects only. This leaves institution management and the
  institution isolation journey for later.

### C3. Associating a student with an institution's curriculum

The source has no table for this association.

- **(a) Recommended.** Persist nothing. An alignment request names the exact subject
  version IDs to compare, and each must be owned by the student or readable through an
  effective membership. Those versions are immutable, so a university update cannot
  change what an earlier ID means. The system will not remember a student's selection,
  and access ends when the membership does.
- (b) Add a third table for persisted associations. This needs its own lifecycle and
  retention decisions.

### C4. Corrections to source constraints

These follow the precedents set in 0006 and 0011-0016:

- Foreign keys use NO ACTION instead of CASCADE, pending the DEC-003 retention decision.
- `term` becomes NOT NULL, because OpenAPI requires it in both input and output.
- `title` is limited to 1-200 characters and must not be blank.
- Row-level security is enabled with no policies, and `lockin_app` and PUBLIC get no
  privileges.
- An empty mapping is valid, because OpenAPI sets no minimum for `skill_ids`.
- There is no delete or withdrawal operation, because the source defines none. A subject
  entered by mistake can be left out of an alignment request.

### C5. Resource limits

The source gives no limits. These are proposed values, not measurements:

| Limit | Proposed |
| --- | ---: |
| Skills mapped to one subject version | 64 |
| Subject lineages per owner | 256 |
| Subject versions in one alignment request | 128 |

Existing limits stay unchanged: 256 role requirements, mastery read batches of 100, page
size of 100, 1-second lock timeout and 3-second statement timeout.

## 3. Capabilities the source does not define

These appear in the task "where supported". No source contract supports them, so approving
C1-C5 does not include them:

| Capability | Treatment |
| --- | --- |
| Subject code, credits, learning outcomes, subject prerequisites | Not stored |
| Academic program and curriculum container | Not stored. A curriculum is the explicit set of subject version IDs in a request |
| Publication, retirement and replacement states | Not added. A revision creates the next version |
| Mapping weight, coverage level or confidence | Not added. Results report explicit mappings only |
| Academic progress and subject completion | Not implemented. No table, state or endpoint exists |
| Curriculum-driven scheduling | No Planning change. Classes and exams already use `commitments` |

Storing any of these requires a further decision.

## 4. Implementation after approval

**Alignment.** A new application workflow, `curriculum_alignment`, composes Campus,
Catalog and Intelligence. Campus keeps its approved dependencies on Identity and Catalog.
The request names exact subject versions, a role version, a graph version, selected
optional skills and a mastery model. The existing roadmap engine supplies the requirements,
prerequisite closure, effort and content diagnostics.

**Results.** Each career skill appears once, with every subject that maps to it.

| Mapped to curriculum | Mastery | Classification |
| --- | --- | --- |
| Yes or no | Observed, at or above target | Meets target |
| Yes or no | Observed, below target | Further learning |
| Yes or no | Unknown or excluded evidence only | Assessment |
| Yes or no | Pending reconstruction | Reconstruction |

Mapping and mastery stay separate fields. Curriculum skills outside the role are listed
separately. Mandatory and optional coverage are reported as counts. There is no readiness
score, partial percentage or effort reduction.

**History.** Mapping results can be reproduced from the retained subject, role and graph
version IDs. Mastery and content eligibility are read live, so a full past report cannot
be reproduced. No report is stored.

**Transactions.** Lock order is `app_users`, `institutions`, `memberships`, Operations
key, then the lineage root. The caller commits. Create and revise use the existing 24-hour
idempotency window. A create retried after that window makes a second subject. No outbox
event is proposed, because nothing consumes one.

**Career switching.** No change. Curriculum rows do not reference a career or enrollment,
so a switch cannot alter them.

**Expected inventory.** 43 models, 44 tables including Alembic, 17 revisions, head 0017.
New integration tests go into an existing batch, chosen from measured duration.

**Acceptance.** The 14 journeys in task section 19 are covered, with these limits: journey
9 tests revision through C1, journey 11 needs C2(a), and journey 14 shows that existing
class commitments and plan confirmation are unaffected.

## 5. Baseline evidence

| Check | Result |
| --- | --- |
| Branch | `develop` at 685e7c4e. `feature/curriculum-integration` does not exist locally or on the remote |
| Task 005.7B | ce478a84 is an ancestor of HEAD |
| Models and tables | 41 models, 42 tables including Alembic |
| Migrations | 16 revisions, single head 0016, no differences from HEAD |
| Unit and engineering tests | 1,083 passed (790 and 293), zero failures or skips |
| Integration tests | 321 collected. Not executed |
| Specifications | 17 originals verified, 116 traceability rows (30 FR, 9 NFR, 77 supplemental) |
| Ruff lint and mypy | Passed |

Not run at this checkpoint: integration execution, frontend checks, dependency audits,
workflow validation and Compose validation. No code changed.
