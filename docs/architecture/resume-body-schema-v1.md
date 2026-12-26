# Canonical `ResumeBody` Schema — Version 1 (Frozen)

Task `005.8B`, decision **`P7`**. Template ID: `structured-factual-v1`. Generation
algorithm version: `resume-generate-factual-v1`. Export format: `resume-export-json-v1`
(structured JSON projection only; PDF/DOCX rendering is unavailable).

## 1. Serialization, byte limit and fingerprint

- **Canonical serialization**: compact UTF-8 JSON with keys sorted lexicographically
  (`sort_keys=True, separators=(",", ":"), ensure_ascii=False`), matching PostgreSQL
  `lockin.mastery_canonical(jsonb)` verbatim (zero floats allowed; numeric `Decimal`
  values are serialized as exact strings when present).
- **Approved byte limit (`P10`)**: `len(canonical_bytes) <= 131072` (`128 KiB` UTF-8
  bytes, enforced identically in Python and PostgreSQL `0019_portfolio_resume`).
- **Fingerprint**: lowercase 64-hex SHA-256 of the exact canonical UTF-8 bytes.
- **Strict validation**: every object forbids unknown properties (`extra="forbid"`).
  Malformed UUIDs, NUL bytes, nonblank violations, invalid provenance values or forged
  server-derived factual fields are rejected.

## 2. Top-level fields

| Field | Owner / mutability | Type & contract |
| --- | --- | --- |
| `schema_version` | Fixed | Integer literal `1` |
| `template_id` | Fixed | Literal `"structured-factual-v1"` |
| `algorithm_version` | Fixed | Literal `"resume-generate-factual-v1"` |
| `header` | Server-populated profile + optional student-entered contact map | `{display_name: str (1..100), education_year: int(1..4) | null, contact_fields: dict[str, str]}` (no invented email, phone, school or GPA) |
| `target_context` | Server-pinned career context | `{career_enrollment_id, role_version_id, role_title, graph_version_id, model_id, model_version}` (all nullable except when a role is selected) |
| `education` | Student-entered (`self_reported`) | List of `{institution, degree, field_of_study, start_year, end_year, grade, provenance: "self_reported"}` (`grade` optional/nullable; never fabricated) |
| `experience` | Student-entered (`self_reported`) | List of `{organization, role_title, start_date, end_date, summary, provenance: "self_reported"}` |
| `certifications` | Student-entered (`self_reported`) | List of `{name, issuer, issued_date, credential_ref, provenance: "self_reported"}` |
| `awards` | Student-entered (`self_reported`) | List of `{title, issuer, awarded_date, summary, provenance: "self_reported"}` |
| `achievements` | Student-entered (`self_reported`) or linked portfolio artifact | List of `{title, description, portfolio_artifact_id | null, provenance}` (server overwrites `provenance` from linked portfolio artifact; standalone is `"self_reported"`) |
| `skills` | Server-generated factual projection (`<= 256` skills, reused limit) | List of `{skill_id, skill_name, is_required, role_weight, evidence_status, independent_evidence_count, source_ids}` (no proficiency tiers, no `P(L0)` prior, no missing role skills added as possessed) |
| `projects` | Server-generated from owned `project_enrollments` / `portfolio_artifacts` | List of `{enrollment_id, portfolio_artifact_id | null, content_version_id, title, project_state, milestone_counts, rubric_review_basis, associated_skill_ids, student_summary, external_url, external_url_status, object_key, object_key_status}` |
| `unavailable_capabilities` | Fixed | `["pdf_export","docx_export","github_integration","ats_score","employability_score","hiring_probability","proficiency_labels","public_portfolio_hosting"]` |

## 3. Allowed `skills[].evidence_status` values

- `observed_meets_target`: eligible observed BKT mastery `>= role_requirements.target`
- `observed_below_target`: eligible observed BKT mastery `< role_requirements.target`
- `pending_reconstruction`: eligible evidence exists pending reconstruction
- `unknown`: in role universe, zero accepted observations
- `excluded_only`: only assisted/non-independent observations exist
- `project_associated_only`: associated with a student project only (no mastery evidence)
- `learning_resource_only`: associated with completed `lesson_progress` only (no mastery evidence)

## 4. Schema bounds status (`P10` final approval)

All limits apply per individual `ResumeBody` snapshot (never as lifetime caps on
retained student portfolio artifacts, resumes, lineage versions, projects, learning
records or evidence):

- **Enforced canonical byte ceiling**: `131072` bytes (`128 KiB` UTF-8 canonical JSON,
  enforced identically in Python and PostgreSQL `0019_portfolio_resume`).
- **Enforced per-section maximum entry counts**:
  - `education`: `16`
  - `experience`: `32`
  - `certifications`: `32`
  - `awards`: `32`
  - `achievements`: `64`
  - `projects`: `64`
  - `skills`: `256` (reused bound)
  - `header.contact_fields`: `16` entries, maximum `200` Unicode characters per value
- **Reused field bounds**: `title <= 200`, `description`/`student_summary <= 2000`,
  `external_url <= 2048`, `object_key <= 512`.
- **No silent truncation**: oversized inputs fail explicitly with typed `ResumeError`
  codes (`resume_section_limit`, `contact_value_limit`, `project_section_limit`,
  `skill_section_limit`, `resume_body_limit`, `resume_body_invalid`). If automatic
  deterministic generation encounters more than `64` owned project enrollments without
  an explicit `project_enrollment_ids` selection, generation fails with
  `project_selection_required` rather than discarding eligible projects.
- **Draft finalization**: `finalize_resume` revalidates the stored draft body against
  these exact schema-1 constraints before transitioning `draft -> finalized`.

## 5. Schema evolution rules

Any incompatible field rename, removal, provenance widening or change to
`evidence_status` semantics requires incrementing `schema_version`, preserving
existing finalized `schema_version = 1` snapshots verbatim, and adding a new
validator version alongside v1. Never rewrite finalized historical snapshots.
