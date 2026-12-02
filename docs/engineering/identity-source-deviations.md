# Task 005.3B approved source-schema deviations

Original schema.sql and all 17 original specifications remain byte-preserved. The source
entity/ownership registries still contain exactly 61 original entries. This document
records the developer-authorized implementation deltas, not silent source edits.

- app_users: omit source auth_subject. auth_identities is the sole authoritative
  external mapping. Add explicit status and bigint auth_epoch; retain UUID/creation/
  deletion timestamps. deleted_at is null until deleted, then assigned by a database
  guard. All status changes require epoch+1. No account ID/creation mutation or physical
  deletion is supported. Completion is trusted owner SQL only, not a service operation.
- auth_identities: one approved additional table, identity-owned, revision 0004;
  exact issuer/subject text COLLATE C composite PK; nonnullable user FK (NO ACTION),
  creation time and user lookup index. Bounds are 512/255 characters and 1024/512
  UTF-8 bytes respectively to keep composite index entries bounded. No URL/email
  normalization. UPDATE/DELETE fail; one-to-many storage is not an account-linking API.
- profiles: retain all original fields and one-to-one FK/PK. Display name 1..100
  nonblank, timezone 1..100 nonblank, locale 2..35 with bounded language-tag syntax,
  education year nullable or 1..4, nonnegative availability_revision. Preferences
  must equal '{}'::jsonb. The service checks IANA timezone availability; SQL checks
  bounds only. adult_confirmed defaults false and is not verified age.
- user_roles: unchanged five-role vocabulary and composite PK/FK. Role UPDATE/DELETE
  guards prevent accidental reassignment in this slice; only student is assigned by
  the synthetic primitive. Trusted owner SQL remains capable of inserting canonical
  roles. There is no administrator onboarding or privileged assignment interface.
- RLS: enabled on all four tables with zero policies and no FORCE. Ordinary runtime
  receives no privileges. Owners, including the migration owner, normally bypass RLS;
  owners can also alter guards. No authenticated actor context or per-student policy
  has been implemented. No SECURITY DEFINER functions or new database identities.

Service transitions: pending->active; active->suspended; suspended->active; and any
of pending/active/suspended->deletion_pending. No restoration or completion primitive.
A trusted SQL-only deletion_pending->deleted transition increments epoch and stamps
deleted_at. Deleted rows cannot be updated. Standalone epoch increments are exactly
one and allowed only in pending/active/suspended. Storage does not revoke any token.

Approval does not cover consents, providers, sessions, RLS actor policies, institutions,
privacy_requests, audit_events, retention or erasure execution.
