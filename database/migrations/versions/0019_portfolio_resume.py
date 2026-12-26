"""FR-23/FR-27, NFR-01/03/04/06/08: portfolio artifacts, share links and resume drafts."""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""
CREATE TABLE lockin.portfolio_artifacts (
 id uuid DEFAULT gen_random_uuid() NOT NULL,
 user_id uuid NOT NULL,
 title text NOT NULL,
 description text NOT NULL,
 evidence_id uuid,
 project_artifact_id uuid,
 project_enrollment_id uuid,
 pinned_content_version_id uuid,
 pinned_content_fingerprint text,
 provenance text NOT NULL,
 verification_basis text NOT NULL,
 visibility text DEFAULT 'private' NOT NULL,
 publication_intent text DEFAULT 'private' NOT NULL,
 state text DEFAULT 'active' NOT NULL,
 revision bigint DEFAULT 1 NOT NULL,
 command_id uuid NOT NULL,
 command_fingerprint text NOT NULL,
 created_at timestamptz DEFAULT clock_timestamp() NOT NULL,
 updated_at timestamptz DEFAULT clock_timestamp() NOT NULL,
 archived_at timestamptz,
 CONSTRAINT pk_portfolio_artifacts PRIMARY KEY (id),
 CONSTRAINT uq_portfolio_artifacts_id_user UNIQUE (id, user_id),
 CONSTRAINT uq_portfolio_artifacts_user_command UNIQUE (user_id, command_id),
 CONSTRAINT fk_portfolio_artifacts_user_id_app_users FOREIGN KEY (user_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION,
 CONSTRAINT fk_portfolio_artifacts_evidence_id_evidence_events FOREIGN KEY (evidence_id) REFERENCES lockin.evidence_events(id) ON DELETE NO ACTION,
 CONSTRAINT fk_portfolio_artifacts_project_artifact_id_project_artifacts FOREIGN KEY (project_artifact_id) REFERENCES lockin.project_artifacts(id) ON DELETE NO ACTION,
 CONSTRAINT fk_portfolio_artifacts_project_enrollment_id_project_enrollments FOREIGN KEY (project_enrollment_id) REFERENCES lockin.project_enrollments(id) ON DELETE NO ACTION,
 CONSTRAINT fk_portfolio_artifacts_pinned_content_version_id_content_versions FOREIGN KEY (pinned_content_version_id) REFERENCES lockin.content_versions(id) ON DELETE NO ACTION,
 CONSTRAINT ck_portfolio_artifacts_title_bounded CHECK (char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'),
 CONSTRAINT ck_portfolio_artifacts_description_bounded CHECK (char_length(description) BETWEEN 1 AND 2000 AND description ~ '[^[:space:]]'),
 CONSTRAINT ck_portfolio_artifacts_source_disjoint CHECK (NOT (evidence_id IS NOT NULL AND (project_artifact_id IS NOT NULL OR project_enrollment_id IS NOT NULL))),
 CONSTRAINT ck_portfolio_artifacts_provenance_allowed CHECK (provenance IN ('self_reported','reviewed','assessed')),
 CONSTRAINT ck_portfolio_artifacts_verification_allowed CHECK (verification_basis IN ('self_reported_only','project_enrollment_unverified','synthetic_rubric_approved','synthetic_rubric_pending_or_rejected','accepted_quiz_evidence')),
 CONSTRAINT ck_portfolio_artifacts_provenance_basis CHECK (
  (provenance = 'assessed' AND verification_basis = 'accepted_quiz_evidence' AND evidence_id IS NOT NULL)
  OR (provenance = 'reviewed' AND verification_basis = 'synthetic_rubric_approved' AND project_artifact_id IS NOT NULL AND evidence_id IS NULL)
  OR (provenance = 'self_reported' AND verification_basis IN ('self_reported_only','project_enrollment_unverified','synthetic_rubric_pending_or_rejected') AND evidence_id IS NULL)
 ),
 CONSTRAINT ck_portfolio_artifacts_visibility_allowed CHECK (visibility IN ('private','shared')),
 CONSTRAINT ck_portfolio_artifacts_intent_allowed CHECK (publication_intent IN ('private','share_requested')),
 CONSTRAINT ck_portfolio_artifacts_state_allowed CHECK (state IN ('active','archived')),
 CONSTRAINT ck_portfolio_artifacts_archived_time CHECK ((state = 'archived') = (archived_at IS NOT NULL)),
 CONSTRAINT ck_portfolio_artifacts_revision_positive CHECK (revision >= 1),
 CONSTRAINT ck_portfolio_artifacts_fingerprints_valid CHECK (
  command_fingerprint ~ '^[0-9a-f]{64}$'
  AND (pinned_content_fingerprint IS NULL OR pinned_content_fingerprint ~ '^[0-9a-f]{64}$')
 ),
 CONSTRAINT ck_portfolio_artifacts_pin_pair CHECK ((pinned_content_version_id IS NULL) = (pinned_content_fingerprint IS NULL)),
 CONSTRAINT ck_portfolio_artifacts_time_order CHECK (
  updated_at >= created_at
  AND (archived_at IS NULL OR archived_at >= created_at)
 )
);
CREATE INDEX ix_portfolio_artifacts_user_history ON lockin.portfolio_artifacts (user_id, created_at, id);
CREATE INDEX ix_portfolio_artifacts_evidence_id ON lockin.portfolio_artifacts (evidence_id);
CREATE INDEX ix_portfolio_artifacts_project_artifact_id ON lockin.portfolio_artifacts (project_artifact_id);
CREATE INDEX ix_portfolio_artifacts_project_enrollment_id ON lockin.portfolio_artifacts (project_enrollment_id);
CREATE INDEX ix_portfolio_artifacts_pinned_content_version_id ON lockin.portfolio_artifacts (pinned_content_version_id);

CREATE TABLE lockin.share_links (
 id uuid DEFAULT gen_random_uuid() NOT NULL,
 artifact_id uuid NOT NULL,
 user_id uuid NOT NULL,
 token_hash text NOT NULL,
 consent_event_id uuid NOT NULL,
 consent_revision bigint NOT NULL,
 consent_policy_version text COLLATE "C" NOT NULL,
 expires_at timestamptz NOT NULL,
 revoked_at timestamptz,
 created_at timestamptz DEFAULT clock_timestamp() NOT NULL,
 command_id uuid NOT NULL,
 command_fingerprint text NOT NULL,
 CONSTRAINT pk_share_links PRIMARY KEY (id),
 CONSTRAINT uq_share_links_token_hash UNIQUE (token_hash),
 CONSTRAINT uq_share_links_user_command UNIQUE (user_id, command_id),
 CONSTRAINT fk_share_links_artifact_owner FOREIGN KEY (artifact_id, user_id) REFERENCES lockin.portfolio_artifacts(id, user_id) ON DELETE NO ACTION,
 CONSTRAINT fk_share_links_artifact_id_portfolio_artifacts FOREIGN KEY (artifact_id) REFERENCES lockin.portfolio_artifacts(id) ON DELETE NO ACTION,
 CONSTRAINT fk_share_links_user_id_app_users FOREIGN KEY (user_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION,
 CONSTRAINT fk_share_links_consent_event_id_consents FOREIGN KEY (consent_event_id) REFERENCES lockin.consents(id) ON DELETE NO ACTION,
 CONSTRAINT ck_share_links_token_hash_valid CHECK (token_hash ~ '^[0-9a-f]{64}$'),
 CONSTRAINT ck_share_links_command_fingerprint_valid CHECK (command_fingerprint ~ '^[0-9a-f]{64}$'),
 CONSTRAINT ck_share_links_consent_revision_positive CHECK (consent_revision >= 1),
 CONSTRAINT ck_share_links_consent_policy_valid CHECK (char_length(consent_policy_version) BETWEEN 1 AND 64 AND consent_policy_version ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'),
 CONSTRAINT ck_share_links_time_order CHECK (expires_at > created_at AND (revoked_at IS NULL OR revoked_at >= created_at))
);
CREATE INDEX ix_share_links_artifact_history ON lockin.share_links (artifact_id, created_at, id);
CREATE INDEX ix_share_links_user_id ON lockin.share_links (user_id);
CREATE INDEX ix_share_links_consent_event_id ON lockin.share_links (consent_event_id);
CREATE INDEX ix_share_links_expires_at ON lockin.share_links (expires_at);

CREATE TABLE lockin.resume_drafts (
 id uuid DEFAULT gen_random_uuid() NOT NULL,
 user_id uuid NOT NULL,
 lineage_id uuid NOT NULL,
 version integer NOT NULL,
 state text DEFAULT 'draft' NOT NULL,
 title text NOT NULL,
 role_version_id uuid,
 graph_version_id uuid,
 model_id uuid,
 template_id text NOT NULL,
 algorithm_version text NOT NULL,
 body jsonb NOT NULL,
 body_fingerprint text NOT NULL,
 revision bigint DEFAULT 1 NOT NULL,
 command_id uuid NOT NULL,
 command_fingerprint text NOT NULL,
 created_at timestamptz DEFAULT clock_timestamp() NOT NULL,
 updated_at timestamptz DEFAULT clock_timestamp() NOT NULL,
 finalized_at timestamptz,
 CONSTRAINT pk_resume_drafts PRIMARY KEY (id),
 CONSTRAINT uq_resume_drafts_lineage_version UNIQUE (lineage_id, version),
 CONSTRAINT uq_resume_drafts_user_command UNIQUE (user_id, command_id),
 CONSTRAINT fk_resume_drafts_user_id_app_users FOREIGN KEY (user_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION,
 CONSTRAINT fk_resume_drafts_lineage_id_resume_drafts FOREIGN KEY (lineage_id) REFERENCES lockin.resume_drafts(id) ON DELETE NO ACTION,
 CONSTRAINT fk_resume_drafts_role_version_id_role_versions FOREIGN KEY (role_version_id) REFERENCES lockin.role_versions(id) ON DELETE NO ACTION,
 CONSTRAINT fk_resume_drafts_graph_version_id_graph_versions FOREIGN KEY (graph_version_id) REFERENCES lockin.graph_versions(id) ON DELETE NO ACTION,
 CONSTRAINT fk_resume_drafts_model_id_model_versions FOREIGN KEY (model_id) REFERENCES lockin.model_versions(id) ON DELETE NO ACTION,
 CONSTRAINT ck_resume_drafts_version_positive CHECK (version >= 1),
 CONSTRAINT ck_resume_drafts_root_identity CHECK ((version = 1) = (lineage_id = id)),
 CONSTRAINT ck_resume_drafts_state_allowed CHECK (state IN ('draft','finalized')),
 CONSTRAINT ck_resume_drafts_finalized_time CHECK ((state = 'finalized') = (finalized_at IS NOT NULL)),
 CONSTRAINT ck_resume_drafts_revision_positive CHECK (revision >= 1),
 CONSTRAINT ck_resume_drafts_title_bounded CHECK (char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'),
 CONSTRAINT ck_resume_drafts_template_allowed CHECK (template_id = 'structured-factual-v1'),
 CONSTRAINT ck_resume_drafts_algorithm_allowed CHECK (algorithm_version = 'resume-generate-factual-v1'),
 CONSTRAINT ck_resume_drafts_role_graph_pair CHECK ((role_version_id IS NULL) = (graph_version_id IS NULL)),
 CONSTRAINT ck_resume_drafts_fingerprints_valid CHECK (body_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$'),
 CONSTRAINT ck_resume_drafts_body_bounded CHECK (jsonb_typeof(body) = 'object' AND octet_length(lockin.mastery_canonical(body)) <= 131072),
 CONSTRAINT ck_resume_drafts_time_order CHECK (updated_at >= created_at AND (finalized_at IS NULL OR finalized_at >= created_at))
);
CREATE INDEX ix_resume_drafts_user_history ON lockin.resume_drafts (user_id, updated_at, id);
CREATE INDEX ix_resume_drafts_role_version_id ON lockin.resume_drafts (role_version_id);
CREATE INDEX ix_resume_drafts_graph_version_id ON lockin.resume_drafts (graph_version_id);
CREATE INDEX ix_resume_drafts_model_id ON lockin.resume_drafts (model_id);
"""

GUARDS_SQL = r"""
CREATE FUNCTION lockin.guard_portfolio_artifact() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE
 ev lockin.evidence_events;
 pa lockin.project_artifacts;
 pe lockin.project_enrollments;
 stamp timestamptz := clock_timestamp();
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN
  RAISE EXCEPTION 'portfolio artifact history immutable' USING ERRCODE='23514';
 END IF;
 IF TG_OP = 'INSERT' THEN
  IF NEW.state <> 'active' OR NEW.revision <> 1 OR NEW.archived_at IS NOT NULL THEN
   RAISE EXCEPTION 'portfolio artifact starts active at revision one' USING ERRCODE='23514';
  END IF;
  PERFORM 1 FROM lockin.app_users WHERE id = NEW.user_id FOR NO KEY UPDATE;
  IF NOT EXISTS (
   SELECT 1 FROM lockin.app_users u
   JOIN lockin.user_roles r ON r.user_id = u.id
   WHERE u.id = NEW.user_id AND u.status = 'active' AND r.role = 'student'
  ) THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514';
  END IF;
  IF NEW.evidence_id IS NOT NULL THEN
   SELECT * INTO ev FROM lockin.evidence_events WHERE id = NEW.evidence_id;
   IF ev.id IS NULL OR ev.user_id IS DISTINCT FROM NEW.user_id THEN
    RAISE EXCEPTION 'evidence source owner mismatch' USING ERRCODE='23514';
   END IF;
   IF NEW.pinned_content_version_id IS DISTINCT FROM ev.content_version_id
      OR NEW.pinned_content_fingerprint IS DISTINCT FROM (ev.provenance->>'content_fingerprint')
      OR NEW.provenance <> 'assessed'
      OR NEW.verification_basis <> 'accepted_quiz_evidence' THEN
    RAISE EXCEPTION 'portfolio provenance mismatch' USING ERRCODE='23514';
   END IF;
  ELSIF NEW.project_artifact_id IS NOT NULL THEN
   SELECT * INTO pa FROM lockin.project_artifacts WHERE id = NEW.project_artifact_id;
   IF pa.id IS NULL OR pa.user_id IS DISTINCT FROM NEW.user_id
      OR (NEW.project_enrollment_id IS NOT NULL AND NEW.project_enrollment_id IS DISTINCT FROM pa.enrollment_id) THEN
    RAISE EXCEPTION 'project artifact owner or enrollment mismatch' USING ERRCODE='23514';
   END IF;
   NEW.project_enrollment_id := pa.enrollment_id;
   IF NEW.pinned_content_version_id IS DISTINCT FROM pa.version_id
      OR NEW.pinned_content_fingerprint IS DISTINCT FROM pa.content_fingerprint THEN
    RAISE EXCEPTION 'project pin mismatch' USING ERRCODE='23514';
   END IF;
   IF pa.review_state = 'approved' THEN
    IF NEW.provenance <> 'reviewed' OR NEW.verification_basis <> 'synthetic_rubric_approved' THEN
     RAISE EXCEPTION 'portfolio provenance mismatch' USING ERRCODE='23514';
    END IF;
   ELSE
    IF NEW.provenance <> 'self_reported' OR NEW.verification_basis <> 'synthetic_rubric_pending_or_rejected' THEN
     RAISE EXCEPTION 'portfolio provenance mismatch' USING ERRCODE='23514';
    END IF;
   END IF;
  ELSIF NEW.project_enrollment_id IS NOT NULL THEN
   SELECT * INTO pe FROM lockin.project_enrollments WHERE id = NEW.project_enrollment_id;
   IF pe.id IS NULL OR pe.user_id IS DISTINCT FROM NEW.user_id THEN
    RAISE EXCEPTION 'project enrollment owner mismatch' USING ERRCODE='23514';
   END IF;
   IF NEW.pinned_content_version_id IS DISTINCT FROM pe.version_id
      OR NEW.pinned_content_fingerprint IS DISTINCT FROM pe.content_fingerprint
      OR NEW.provenance <> 'self_reported'
      OR NEW.verification_basis <> 'project_enrollment_unverified' THEN
    RAISE EXCEPTION 'portfolio provenance mismatch' USING ERRCODE='23514';
   END IF;
  ELSE
   IF NEW.pinned_content_version_id IS NOT NULL
      OR NEW.pinned_content_fingerprint IS NOT NULL
      OR NEW.provenance <> 'self_reported'
      OR NEW.verification_basis <> 'self_reported_only' THEN
    RAISE EXCEPTION 'portfolio provenance mismatch' USING ERRCODE='23514';
   END IF;
  END IF;
  NEW.created_at := stamp;
  NEW.updated_at := stamp;
  RETURN NEW;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id
    OR NEW.user_id IS DISTINCT FROM OLD.user_id
    OR NEW.evidence_id IS DISTINCT FROM OLD.evidence_id
    OR NEW.project_artifact_id IS DISTINCT FROM OLD.project_artifact_id
    OR NEW.project_enrollment_id IS DISTINCT FROM OLD.project_enrollment_id
    OR NEW.pinned_content_version_id IS DISTINCT FROM OLD.pinned_content_version_id
    OR NEW.pinned_content_fingerprint IS DISTINCT FROM OLD.pinned_content_fingerprint
    OR NEW.provenance IS DISTINCT FROM OLD.provenance
    OR NEW.verification_basis IS DISTINCT FROM OLD.verification_basis
    OR NEW.command_id IS DISTINCT FROM OLD.command_id
    OR NEW.command_fingerprint IS DISTINCT FROM OLD.command_fingerprint
    OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
  RAISE EXCEPTION 'portfolio artifact source and provenance immutable' USING ERRCODE='23514';
 END IF;
 IF OLD.state <> 'active' OR OLD.revision = 9223372036854775807 OR NEW.revision <> OLD.revision + 1 THEN
  RAISE EXCEPTION 'portfolio artifact transition invalid' USING ERRCODE='23514';
 END IF;
 NEW.updated_at := stamp;
 IF NEW.state = 'archived' THEN
  NEW.archived_at := stamp;
 ELSE
  NEW.archived_at := NULL;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER portfolio_artifact_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.portfolio_artifacts
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_portfolio_artifact();
CREATE TRIGGER portfolio_artifact_truncate BEFORE TRUNCATE ON lockin.portfolio_artifacts
 FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_portfolio_artifact();

CREATE FUNCTION lockin.guard_share_link() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE
 pa lockin.portfolio_artifacts;
 latest_consent lockin.consents;
 stamp timestamptz := statement_timestamp();
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN
  RAISE EXCEPTION 'share link history immutable' USING ERRCODE='23514';
 END IF;
 IF TG_OP = 'INSERT' THEN
  IF NEW.revoked_at IS NOT NULL THEN
   RAISE EXCEPTION 'share link starts active' USING ERRCODE='23514';
  END IF;
  PERFORM 1 FROM lockin.app_users WHERE id = NEW.user_id FOR NO KEY UPDATE;
  IF NOT EXISTS (
   SELECT 1 FROM lockin.app_users u
   JOIN lockin.user_roles r ON r.user_id = u.id
   WHERE u.id = NEW.user_id AND u.status = 'active' AND r.role = 'student'
  ) THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514';
  END IF;
  SELECT * INTO pa FROM lockin.portfolio_artifacts WHERE id = NEW.artifact_id FOR NO KEY UPDATE;
  IF pa.id IS NULL OR pa.user_id IS DISTINCT FROM NEW.user_id
     OR pa.state <> 'active' OR pa.visibility <> 'shared'
     OR pa.publication_intent <> 'share_requested' THEN
   RAISE EXCEPTION 'artifact not share eligible' USING ERRCODE='23514';
  END IF;
  SELECT * INTO latest_consent FROM lockin.consents
   WHERE user_id = NEW.user_id AND purpose = 'public_portfolio'
   ORDER BY revision DESC LIMIT 1;
  IF latest_consent.id IS NULL
     OR latest_consent.granted IS DISTINCT FROM true
     OR latest_consent.id IS DISTINCT FROM NEW.consent_event_id
     OR latest_consent.revision IS DISTINCT FROM NEW.consent_revision
     OR latest_consent.policy_version IS DISTINCT FROM NEW.consent_policy_version THEN
   RAISE EXCEPTION 'public portfolio consent binding invalid' USING ERRCODE='23514';
  END IF;
  IF NEW.expires_at < stamp + interval '60 seconds'
     OR NEW.expires_at > stamp + interval '30 days' THEN
   RAISE EXCEPTION 'share link ttl invalid' USING ERRCODE='23514';
  END IF;
  IF (
   SELECT count(*) FROM lockin.share_links s
   WHERE s.artifact_id = NEW.artifact_id
     AND s.revoked_at IS NULL
     AND s.expires_at > stamp
  ) >= 5 THEN
   RAISE EXCEPTION 'active share link limit' USING ERRCODE='23514';
  END IF;
  NEW.created_at := stamp;
  RETURN NEW;
 END IF;
 IF (to_jsonb(NEW) - 'revoked_at') IS DISTINCT FROM (to_jsonb(OLD) - 'revoked_at')
    OR OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL THEN
  RAISE EXCEPTION 'share link immutable' USING ERRCODE='23514';
 END IF;
 NEW.revoked_at := clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER share_link_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.share_links
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_share_link();
CREATE TRIGGER share_link_truncate BEFORE TRUNCATE ON lockin.share_links
 FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_share_link();

CREATE FUNCTION lockin.guard_resume_draft() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE
 root lockin.resume_drafts;
 rv_graph uuid;
 canon text;
 stamp timestamptz := clock_timestamp();
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN
  RAISE EXCEPTION 'resume history immutable' USING ERRCODE='23514';
 END IF;
 IF TG_OP = 'INSERT' THEN
  IF NEW.state <> 'draft' OR NEW.revision <> 1 OR NEW.finalized_at IS NOT NULL THEN
   RAISE EXCEPTION 'resume starts draft at revision one' USING ERRCODE='23514';
  END IF;
  IF NEW.version = 1 AND NEW.lineage_id IS NULL THEN
   NEW.lineage_id := NEW.id;
  END IF;
  PERFORM 1 FROM lockin.app_users WHERE id = NEW.user_id FOR NO KEY UPDATE;
  IF NOT EXISTS (
   SELECT 1 FROM lockin.app_users u
   JOIN lockin.user_roles r ON r.user_id = u.id
   WHERE u.id = NEW.user_id AND u.status = 'active' AND r.role = 'student'
  ) THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514';
  END IF;
  IF NEW.version > 1 THEN
   SELECT * INTO root FROM lockin.resume_drafts WHERE id = NEW.lineage_id AND version = 1;
   IF root.id IS NULL OR root.user_id IS DISTINCT FROM NEW.user_id THEN
    RAISE EXCEPTION 'resume lineage invalid' USING ERRCODE='23514';
   END IF;
   IF NEW.version IS DISTINCT FROM (
    SELECT max(version) FROM lockin.resume_drafts WHERE lineage_id = NEW.lineage_id
   ) + 1 THEN
    RAISE EXCEPTION 'resume version invalid' USING ERRCODE='23514';
   END IF;
  END IF;
  IF NEW.role_version_id IS NOT NULL THEN
   SELECT graph_id INTO rv_graph FROM lockin.role_versions WHERE id = NEW.role_version_id;
   IF rv_graph IS DISTINCT FROM NEW.graph_version_id THEN
    RAISE EXCEPTION 'resume role graph mismatch' USING ERRCODE='23514';
   END IF;
  END IF;
  canon := lockin.mastery_canonical(NEW.body);
  IF octet_length(canon) > 131072
     OR NEW.body->'schema_version' IS DISTINCT FROM '1'::jsonb
     OR NEW.body->>'template_id' IS DISTINCT FROM NEW.template_id
     OR NEW.body->>'algorithm_version' IS DISTINCT FROM NEW.algorithm_version
     OR NEW.body_fingerprint IS DISTINCT FROM encode(sha256(convert_to(canon, 'UTF8')), 'hex') THEN
   RAISE EXCEPTION 'resume body or fingerprint invalid' USING ERRCODE='23514';
  END IF;
  NEW.created_at := stamp;
  NEW.updated_at := stamp;
  RETURN NEW;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id
    OR NEW.user_id IS DISTINCT FROM OLD.user_id
    OR NEW.lineage_id IS DISTINCT FROM OLD.lineage_id
    OR NEW.version IS DISTINCT FROM OLD.version
    OR NEW.role_version_id IS DISTINCT FROM OLD.role_version_id
    OR NEW.graph_version_id IS DISTINCT FROM OLD.graph_version_id
    OR NEW.model_id IS DISTINCT FROM OLD.model_id
    OR NEW.template_id IS DISTINCT FROM OLD.template_id
    OR NEW.algorithm_version IS DISTINCT FROM OLD.algorithm_version
    OR NEW.command_id IS DISTINCT FROM OLD.command_id
    OR NEW.command_fingerprint IS DISTINCT FROM OLD.command_fingerprint
    OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
  RAISE EXCEPTION 'resume identity immutable' USING ERRCODE='23514';
 END IF;
 IF OLD.state <> 'draft' OR OLD.revision = 9223372036854775807 OR NEW.revision <> OLD.revision + 1 THEN
  RAISE EXCEPTION 'resume transition invalid' USING ERRCODE='23514';
 END IF;
 canon := lockin.mastery_canonical(NEW.body);
 IF octet_length(canon) > 131072
    OR NEW.body->'schema_version' IS DISTINCT FROM '1'::jsonb
    OR NEW.body->>'template_id' IS DISTINCT FROM NEW.template_id
    OR NEW.body->>'algorithm_version' IS DISTINCT FROM NEW.algorithm_version
    OR NEW.body_fingerprint IS DISTINCT FROM encode(sha256(convert_to(canon, 'UTF8')), 'hex') THEN
  RAISE EXCEPTION 'resume body or fingerprint invalid' USING ERRCODE='23514';
 END IF;
 NEW.updated_at := stamp;
 IF NEW.state = 'finalized' THEN
  IF NEW.body IS DISTINCT FROM OLD.body OR NEW.title IS DISTINCT FROM OLD.title THEN
   RAISE EXCEPTION 'resume finalize requires unchanged body' USING ERRCODE='23514';
  END IF;
  NEW.finalized_at := stamp;
 ELSE
  NEW.finalized_at := NULL;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER resume_draft_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.resume_drafts
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_resume_draft();
CREATE TRIGGER resume_draft_truncate BEFORE TRUNCATE ON lockin.resume_drafts
 FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_resume_draft();

ALTER TABLE lockin.portfolio_artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.share_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.resume_drafts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.portfolio_artifacts, lockin.share_links, lockin.resume_drafts FROM PUBLIC, lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_portfolio_artifact(), lockin.guard_share_link(), lockin.guard_resume_draft() FROM PUBLIC, lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    # Discards all portfolio artifacts, share links and resume drafts; disposable databases only.
    op.execute("""
DROP TABLE lockin.share_links;
DROP TABLE lockin.portfolio_artifacts;
DROP TABLE lockin.resume_drafts;
DROP FUNCTION lockin.guard_share_link();
DROP FUNCTION lockin.guard_portfolio_artifact();
DROP FUNCTION lockin.guard_resume_draft();
""")
