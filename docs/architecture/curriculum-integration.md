# Curriculum integration

**Implemented under Task 005.7C, C1-C5.** FR-25 (manual mapping) and the subject-mapping
part of FR-04, using FR-03, FR-13, FR-16 and FR-26 through their existing contracts;
NFR-01/03/04/06. This is a synthetic internal workflow with no public endpoint. The
[report](../engineering/task-005.7C-report.md) records test evidence.

## What it does

- A student records university subjects and links each one to existing LockIn skills.
- An institution coordinator can do the same for subjects owned by their institution.
- A student compares chosen subject versions with one career role version and sees which
  career skills are mapped, which are not, and what their observed mastery is.

**Not yet available:** LockIn does not persist a student's selected curriculum or subject
collection. The caller must supply the exact subject versions for each comparison. This is
backend groundwork, not a finished curriculum management experience.

## Ownership

| Part | Location | Responsibility |
| --- | --- | --- |
| Tables, visibility, versioning | `campus/curriculum.py` | Campus owns both tables and reads Catalog skills |
| Subject commands and reads | `application/workflows/curriculum_subjects.py` | Actor checks, idempotency |
| Comparison | `application/workflows/curriculum_alignment.py` | Combines Campus, Catalog and Intelligence; writes nothing |

No other domain depends on Campus. An engineering test enforces this.

## Persistence (0017)

`curriculum_subjects` holds one row per subject **version**:

| Column | Contract |
| --- | --- |
| `id` | Identity of this exact version |
| `lineage_id` | Stable subject identity: the `id` of version 1 |
| `institution_id`, `user_id` | Exactly one owner, the same for every version |
| `title` | 1-200 characters, not blank. Never used as identity |
| `term` | Required, 1-8, as in the source |
| `version` | Sequential within the lineage |
| `skill_count` | Exact number of mappings, 0-64 |
| `created_at` | Assigned by the database |

`subject_skills` holds `(subject_id, skill_id)` pairs. All foreign keys use NO ACTION.

`term` is the university's term number. The source does not relate it to the eight career
roadmap semesters, so the comparison reports both and never equates them.

A subject with no mappings is valid, because the source API sets no minimum. It is
reported with a mapped skill count of zero.

### How history is preserved

- Neither table accepts UPDATE, DELETE or TRUNCATE.
- A mapping insert is refused once the set has `skill_count` rows. Rows can never be
  removed, so a complete set stays complete and a same-count replacement is impossible.
- A deferred check at commit requires exactly `skill_count` rows. An incomplete version
  cannot be committed.
- Readers also compare the count and fail with `mapping_incomplete` on a mismatch.
- A new version must have the same owner and the next version number.

These guards bind every ordinary writer. A database owner who disables triggers can bypass
them, as with the other guarded tables.

## Access

| Actor | Own subjects | Institution subjects |
| --- | --- | --- |
| Active student | Create, revise, read | Read with an active membership |
| Active coordinator of that institution | As any student | Create, revise, read |
| Anyone else, including global `campus` or `admin` roles | None | None |

- The institution must be active. Suspending or retiring it, or ending a membership,
  removes access immediately. Rows are kept.
- A membership never exposes a student's own subjects to a coordinator, and never implies
  that the student follows the institution's curriculum.
- Unknown and inaccessible subject IDs both return `subject_unavailable`.
- Authority is checked again before a completed command is replayed.

Institution ownership prepares for the original P2 scope. Imports, term templates and
administration screens are not implemented.

## Comparison (`curriculum-alignment-v1`)

The request names 1-128 subject version IDs, a role version, a graph version, selected
optional skills and a mastery model. It is rejected for duplicates, two versions of the
same subject, an inaccessible subject, or a role, graph or selection that differs from the
captured catalog. A newer subject version is never substituted.

1. The existing roadmap engine resolves mandatory skills, selected optional skills,
   prerequisites, eight semesters, declared effort and eligible content.
2. Intelligence supplies the student's estimates for those skills.
3. Each career skill is listed once, with every selected subject that maps to it.

| Result | Meaning |
| --- | --- |
| `mapped` | At least one selected subject names this skill |
| `additional_prerequisite` | A career prerequisite that no selected subject maps |
| `outcome` | `meets_target`, `below_target`, `unknown`, `excluded_only` or `pending_reconstruction` |
| `next_action` | `none`, `learn`, `assess` or `reconstruct` |
| `has_eligible_content` | Whether governed LockIn content exists for the skill |
| `outside_requirements` | Mapped skills not in the selected requirements; optional skills the student did not select are flagged |
| `coverage` | Counts of mapped mandatory and optional skills |

Outcomes, gaps and next actions come from the comparison approved in
[career switching](career-switching.md), so both features classify mastery identically.

**Mapping is not mastery.** A mapping never raises an estimate, completes a lesson, removes
a requirement or reduces declared effort. Unknown mastery stays unknown, with no
probability or gap. There is no readiness score, percentage, depth or confidence value.

### What can be reproduced later

| Input | Retained | Reproducible |
| --- | --- | --- |
| Subject versions and mappings | Yes, immutable | Yes; `mapping_fingerprint` depends only on these |
| Role and graph versions | Yes | Yes, for requirements and prerequisites |
| Mastery estimates, content eligibility | Read live | Not from this feature |

No comparison is stored. `input_fingerprint` detects whether inputs changed between two
results, but it cannot rebuild an old result.

## Transactions and concurrency

- The caller owns the transaction and commits. Each command uses a savepoint, so a failure
  removes the version, its mappings and its idempotency record together.
- Lock order is `app_users`, `institutions`, `memberships`, then the Operations key.
- The owner row lock (student or institution) serializes the subject limit and version
  numbers. The database guard takes the same lock, so direct writers are covered too.
- Revisions require the expected current version. A losing concurrent revision gets
  `stale_version`.
- Retries with the same key return the same exact version for 24 hours. After that, a
  repeated create makes a second subject; a repeated revision fails as stale.
- A comparison holds the student and catalog locks, so mastery and the target cannot change
  while it runs. Institution access is evaluated once, when the subjects are read, so a
  membership ending just afterwards does not cancel that result.

Commands require READ COMMITTED isolation. No outbox event is registered, because nothing
consumes one.

## Limits (C5)

| Limit | Value |
| --- | ---: |
| Skills per subject version | 64 |
| Stable subjects per owner | 256, versions not counted |
| Subject versions per comparison | 128 |

These are synthetic engineering limits, not validated capacity. The existing ceilings
(256 role requirements, 512 content versions, page size 100, 1-second lock and 3-second
statement timeouts) are unchanged and did not conflict. Results are never truncated.
The number of versions per subject is not limited.

## Planning and career switching

Neither domain changed. University classes and exams use existing
[commitments](planning-engine.md). A comparison never changes an enrollment, plan, estimate
or revision schedule. Subjects have no link to a career, so they survive a career switch
and can be compared with any role version.

## Not supported

The source defines no contract for these, and none is implemented: subject codes, credits,
learning outcomes, subject prerequisites, academic programs, publication states, mapping
weights, academic progress or grades. Finishing a university subject has no effect in
LockIn. Curriculum-driven scheduling and a delete or withdraw operation are also absent.

Before production use, the feature still needs authentication, runtime grants and policies,
a retention and erasure decision (DEC-003), public endpoints and a persisted curriculum
selection.
