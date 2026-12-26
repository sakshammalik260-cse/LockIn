"""FR-18/NFR-01/03/04/06/08: project enrollments and immutable deliverable artifacts."""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""
CREATE TABLE lockin.project_enrollments (
 id uuid DEFAULT gen_random_uuid() NOT NULL,
 user_id uuid NOT NULL,
 version_id uuid NOT NULL,
 content_item_id uuid NOT NULL,
 content_fingerprint text NOT NULL,
 content_review_revision bigint NOT NULL,
 career_enrollment_id uuid,
 role_version_id uuid,
 graph_version_id uuid NOT NULL,
 rubric_fingerprint text,
 state text DEFAULT 'active' NOT NULL,
 revision bigint DEFAULT 1 NOT NULL,
 command_id uuid NOT NULL,
 command_fingerprint text NOT NULL,
 created_at timestamptz DEFAULT clock_timestamp() NOT NULL,
 updated_at timestamptz DEFAULT clock_timestamp() NOT NULL,
 completed_at timestamptz,
 cancelled_at timestamptz,
 CONSTRAINT pk_project_enrollments PRIMARY KEY (id),
 CONSTRAINT uq_project_enrollments_id_user_version UNIQUE (id, user_id, version_id),
 CONSTRAINT uq_project_enrollments_user_command UNIQUE (user_id, command_id),
 CONSTRAINT fk_project_enrollments_user_id_app_users FOREIGN KEY (user_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION,
 CONSTRAINT fk_project_enrollments_version_id_content_versions FOREIGN KEY (version_id) REFERENCES lockin.content_versions(id) ON DELETE NO ACTION,
 CONSTRAINT fk_project_enrollments_content_item_id_content_items FOREIGN KEY (content_item_id) REFERENCES lockin.content_items(id) ON DELETE NO ACTION,
 CONSTRAINT fk_project_enrollments_career_enrollment_id_enrollments FOREIGN KEY (career_enrollment_id) REFERENCES lockin.enrollments(id) ON DELETE NO ACTION,
 CONSTRAINT fk_project_enrollments_role_version_id_role_versions FOREIGN KEY (role_version_id) REFERENCES lockin.role_versions(id) ON DELETE NO ACTION,
 CONSTRAINT fk_project_enrollments_graph_version_id_graph_versions FOREIGN KEY (graph_version_id) REFERENCES lockin.graph_versions(id) ON DELETE NO ACTION,
 CONSTRAINT ck_project_enrollments_state_allowed CHECK (state IN ('active','completed','cancelled')),
 CONSTRAINT ck_project_enrollments_revision_positive CHECK (revision >= 1 AND content_review_revision >= 1),
 CONSTRAINT ck_project_enrollments_fingerprints_valid CHECK (
  content_fingerprint ~ '^[0-9a-f]{64}$'
  AND command_fingerprint ~ '^[0-9a-f]{64}$'
  AND (rubric_fingerprint IS NULL OR rubric_fingerprint ~ '^[0-9a-f]{64}$')
 ),
 CONSTRAINT ck_project_enrollments_career_role_pair CHECK (career_enrollment_id IS NULL OR role_version_id IS NOT NULL),
 CONSTRAINT ck_project_enrollments_terminal_times CHECK (
  (state = 'completed') = (completed_at IS NOT NULL)
  AND (state = 'cancelled') = (cancelled_at IS NOT NULL)
 ),
 CONSTRAINT ck_project_enrollments_time_order CHECK (
  updated_at >= created_at
  AND (completed_at IS NULL OR completed_at >= created_at)
  AND (cancelled_at IS NULL OR cancelled_at >= created_at)
 )
);
CREATE UNIQUE INDEX uq_project_enrollments_active_item
 ON lockin.project_enrollments (user_id, content_item_id) WHERE state = 'active';
CREATE INDEX ix_project_enrollments_user_history
 ON lockin.project_enrollments (user_id, created_at, id);
CREATE INDEX ix_project_enrollments_version_id
 ON lockin.project_enrollments (version_id);
CREATE INDEX ix_project_enrollments_content_item_id
 ON lockin.project_enrollments (content_item_id);
CREATE INDEX ix_project_enrollments_career_enrollment_id
 ON lockin.project_enrollments (career_enrollment_id);
CREATE INDEX ix_project_enrollments_role_version_id
 ON lockin.project_enrollments (role_version_id);
CREATE INDEX ix_project_enrollments_graph_version_id
 ON lockin.project_enrollments (graph_version_id);

CREATE TABLE lockin.project_artifacts (
 id uuid DEFAULT gen_random_uuid() NOT NULL,
 enrollment_id uuid NOT NULL,
 user_id uuid NOT NULL,
 version_id uuid NOT NULL,
 milestone_key text NOT NULL,
 submission_ordinal integer NOT NULL,
 object_key text,
 external_url text,
 deliverable_summary text,
 content_fingerprint text NOT NULL,
 submitted_at timestamptz DEFAULT clock_timestamp() NOT NULL,
 review_state text DEFAULT 'pending' NOT NULL,
 revision bigint DEFAULT 1 NOT NULL,
 review jsonb,
 rubric_fingerprint text,
 reviewer_id uuid,
 reviewed_at timestamptz,
 command_id uuid NOT NULL,
 command_fingerprint text NOT NULL,
 CONSTRAINT pk_project_artifacts PRIMARY KEY (id),
 CONSTRAINT fk_project_artifacts_enrollment_owner FOREIGN KEY (enrollment_id, user_id, version_id)
  REFERENCES lockin.project_enrollments(id, user_id, version_id) ON DELETE NO ACTION,
 CONSTRAINT uq_project_artifacts_enrollment_milestone_ordinal
  UNIQUE (enrollment_id, milestone_key, submission_ordinal),
 CONSTRAINT uq_project_artifacts_user_command UNIQUE (user_id, command_id),
 CONSTRAINT fk_project_artifacts_enrollment_id_project_enrollments FOREIGN KEY (enrollment_id) REFERENCES lockin.project_enrollments(id) ON DELETE NO ACTION,
 CONSTRAINT fk_project_artifacts_user_id_app_users FOREIGN KEY (user_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION,
 CONSTRAINT fk_project_artifacts_version_id_content_versions FOREIGN KEY (version_id) REFERENCES lockin.content_versions(id) ON DELETE NO ACTION,
 CONSTRAINT fk_project_artifacts_reviewer_id_app_users FOREIGN KEY (reviewer_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION,
 CONSTRAINT ck_project_artifacts_milestone_key_valid CHECK (milestone_key ~ '^[a-z][a-z0-9_-]{0,63}$'),
 CONSTRAINT ck_project_artifacts_ordinal_positive CHECK (submission_ordinal >= 1),
 CONSTRAINT ck_project_artifacts_deliverable_present CHECK (
  object_key IS NOT NULL OR external_url IS NOT NULL OR deliverable_summary IS NOT NULL
 ),
 CONSTRAINT ck_project_artifacts_object_key_bounded CHECK (
  object_key IS NULL OR (
   char_length(object_key) BETWEEN 1 AND 512
   AND object_key ~ '^projects/[0-9a-f-]+/[0-9a-f-]+/[a-z][a-z0-9_-]{0,63}/[A-Za-z0-9._-]+$'
   AND object_key !~ '\.\.'
  )
 ),
 CONSTRAINT ck_project_artifacts_external_url_bounded CHECK (
  external_url IS NULL OR (
   char_length(external_url) BETWEEN 1 AND 2048
   AND external_url ~ '^https://[^[:space:]]+$'
   AND external_url !~ '^https://[^/]*@'
  )
 ),
 CONSTRAINT ck_project_artifacts_summary_bounded CHECK (
  deliverable_summary IS NULL OR (
   char_length(deliverable_summary) BETWEEN 1 AND 2000
   AND deliverable_summary ~ '[^[:space:]]'
  )
 ),
 CONSTRAINT ck_project_artifacts_fingerprints_valid CHECK (
  content_fingerprint ~ '^[0-9a-f]{64}$'
  AND command_fingerprint ~ '^[0-9a-f]{64}$'
  AND (rubric_fingerprint IS NULL OR rubric_fingerprint ~ '^[0-9a-f]{64}$')
 ),
 CONSTRAINT ck_project_artifacts_review_state_allowed CHECK (
  review_state IN ('pending','approved','rejected')
 ),
 CONSTRAINT ck_project_artifacts_review_consistency CHECK (
  (review_state = 'pending' AND revision = 1 AND review IS NULL AND reviewer_id IS NULL AND reviewed_at IS NULL AND rubric_fingerprint IS NULL)
  OR (review_state IN ('approved','rejected') AND revision = 2 AND review IS NOT NULL AND reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL AND rubric_fingerprint IS NOT NULL AND reviewed_at >= submitted_at AND reviewer_id <> user_id)
 ),
 CONSTRAINT ck_project_artifacts_review_bounded CHECK (
  review IS NULL OR (jsonb_typeof(review) = 'object' AND octet_length(review::text) <= 16384)
 )
);
CREATE INDEX ix_project_artifacts_enrollment_submitted
 ON lockin.project_artifacts (enrollment_id, submitted_at, id);
CREATE INDEX ix_project_artifacts_user_id ON lockin.project_artifacts (user_id);
CREATE INDEX ix_project_artifacts_version_id ON lockin.project_artifacts (version_id);
CREATE INDEX ix_project_artifacts_reviewer_id ON lockin.project_artifacts (reviewer_id);
"""

GUARDS_SQL = r"""
CREATE FUNCTION lockin.rubric_fingerprint(version_uuid uuid) RETURNS text
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT encode(sha256(convert_to(k.scoring_spec::text, 'UTF8')), 'hex')
 FROM lockin.question_keys k
 WHERE k.version_id = version_uuid
   AND k.scoring_spec->>'kind' = 'rubric'
$$;

CREATE FUNCTION lockin.guard_project_enrollment() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE
 v lockin.content_versions;
 item_kind text;
 ce lockin.enrollments;
 rv_graph uuid;
 stamp timestamptz := clock_timestamp();
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN
  RAISE EXCEPTION 'project enrollment history immutable' USING ERRCODE='23514';
 END IF;
 IF TG_OP = 'INSERT' THEN
  IF NEW.state <> 'active' OR NEW.revision <> 1
     OR NEW.completed_at IS NOT NULL OR NEW.cancelled_at IS NOT NULL THEN
   RAISE EXCEPTION 'project enrollment starts active at revision one' USING ERRCODE='23514';
  END IF;
  PERFORM 1 FROM lockin.app_users WHERE id = NEW.user_id FOR NO KEY UPDATE;
  IF NOT EXISTS (
   SELECT 1 FROM lockin.app_users u
   JOIN lockin.user_roles r ON r.user_id = u.id
   WHERE u.id = NEW.user_id AND u.status = 'active' AND r.role = 'student'
  ) THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514';
  END IF;
  SELECT * INTO v FROM lockin.content_versions WHERE id = NEW.version_id;
  SELECT kind INTO item_kind FROM lockin.content_items WHERE id = v.item_id;
  IF v.id IS NULL OR item_kind IS DISTINCT FROM 'project'
     OR v.item_id IS DISTINCT FROM NEW.content_item_id
     OR NOT coalesce(lockin.learning_content_eligible(v.id), false)
     OR NEW.content_fingerprint IS DISTINCT FROM v.review_fingerprint
     OR NEW.content_fingerprint IS DISTINCT FROM lockin.content_fingerprint(v.id)
     OR NEW.content_review_revision IS DISTINCT FROM v.review_revision
     OR NEW.graph_version_id IS DISTINCT FROM CAST(v.body->>'graph_id' AS uuid)
     OR NEW.rubric_fingerprint IS DISTINCT FROM lockin.rubric_fingerprint(v.id) THEN
   RAISE EXCEPTION 'project content ineligible or pin mismatch' USING ERRCODE='23514';
  END IF;
  IF NEW.career_enrollment_id IS NOT NULL THEN
   SELECT * INTO ce FROM lockin.enrollments WHERE id = NEW.career_enrollment_id;
   IF ce.id IS NULL OR ce.user_id IS DISTINCT FROM NEW.user_id
      OR ce.role_version_id IS DISTINCT FROM NEW.role_version_id
      OR ce.graph_version_id IS DISTINCT FROM NEW.graph_version_id THEN
    RAISE EXCEPTION 'career enrollment context mismatch' USING ERRCODE='23514';
   END IF;
  ELSIF NEW.role_version_id IS NOT NULL THEN
   SELECT graph_id INTO rv_graph FROM lockin.role_versions WHERE id = NEW.role_version_id;
   IF rv_graph IS DISTINCT FROM NEW.graph_version_id THEN
    RAISE EXCEPTION 'role graph context mismatch' USING ERRCODE='23514';
   END IF;
  END IF;
  NEW.created_at := stamp;
  NEW.updated_at := stamp;
  RETURN NEW;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id
    OR NEW.user_id IS DISTINCT FROM OLD.user_id
    OR NEW.version_id IS DISTINCT FROM OLD.version_id
    OR NEW.content_item_id IS DISTINCT FROM OLD.content_item_id
    OR NEW.content_fingerprint IS DISTINCT FROM OLD.content_fingerprint
    OR NEW.content_review_revision IS DISTINCT FROM OLD.content_review_revision
    OR NEW.career_enrollment_id IS DISTINCT FROM OLD.career_enrollment_id
    OR NEW.role_version_id IS DISTINCT FROM OLD.role_version_id
    OR NEW.graph_version_id IS DISTINCT FROM OLD.graph_version_id
    OR NEW.rubric_fingerprint IS DISTINCT FROM OLD.rubric_fingerprint
    OR NEW.command_id IS DISTINCT FROM OLD.command_id
    OR NEW.command_fingerprint IS DISTINCT FROM OLD.command_fingerprint
    OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
  RAISE EXCEPTION 'project enrollment identity immutable' USING ERRCODE='23514';
 END IF;
 IF OLD.state <> 'active' OR NEW.state NOT IN ('completed','cancelled')
    OR OLD.revision = 9223372036854775807 OR NEW.revision <> OLD.revision + 1 THEN
  RAISE EXCEPTION 'project enrollment transition invalid' USING ERRCODE='23514';
 END IF;
 IF NEW.state = 'completed' THEN
  SELECT * INTO v FROM lockin.content_versions WHERE id = NEW.version_id;
  IF EXISTS (
   SELECT 1
   FROM jsonb_array_elements(v.body->'milestones') m
   WHERE NOT EXISTS (
    SELECT 1 FROM lockin.project_artifacts a
    WHERE a.enrollment_id = NEW.id
      AND a.milestone_key = m->>'code'
      AND a.review_state = 'approved'
   )
  ) THEN
   RAISE EXCEPTION 'project milestones incomplete' USING ERRCODE='23514';
  END IF;
  NEW.updated_at := stamp;
  NEW.completed_at := stamp;
  NEW.cancelled_at := NULL;
 ELSE
  NEW.updated_at := stamp;
  NEW.completed_at := NULL;
  NEW.cancelled_at := stamp;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER project_enrollment_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.project_enrollments
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_project_enrollment();
CREATE TRIGGER project_enrollment_truncate BEFORE TRUNCATE ON lockin.project_enrollments
 FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_project_enrollment();

CREATE FUNCTION lockin.guard_project_artifact() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE
 parent lockin.project_enrollments;
 v lockin.content_versions;
 expected_prefix text;
 expected_rubric text;
 enrollment_count bigint;
 milestone_count bigint;
 last_ordinal integer;
 stamp timestamptz := clock_timestamp();
 first_user uuid;
 second_user uuid;
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN
  RAISE EXCEPTION 'project artifact history immutable' USING ERRCODE='23514';
 END IF;
 IF TG_OP = 'INSERT' THEN
  IF NEW.review_state <> 'pending' OR NEW.revision <> 1
     OR NEW.review IS NOT NULL OR NEW.rubric_fingerprint IS NOT NULL
     OR NEW.reviewer_id IS NOT NULL OR NEW.reviewed_at IS NOT NULL THEN
   RAISE EXCEPTION 'project artifact starts pending at revision one' USING ERRCODE='23514';
  END IF;
  PERFORM 1 FROM lockin.app_users WHERE id = NEW.user_id FOR NO KEY UPDATE;
  IF NOT EXISTS (
   SELECT 1 FROM lockin.app_users u
   JOIN lockin.user_roles r ON r.user_id = u.id
   WHERE u.id = NEW.user_id AND u.status = 'active' AND r.role = 'student'
  ) THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514';
  END IF;
  SELECT * INTO parent FROM lockin.project_enrollments
   WHERE id = NEW.enrollment_id FOR NO KEY UPDATE;
  IF parent.id IS NULL OR parent.user_id IS DISTINCT FROM NEW.user_id
     OR parent.version_id IS DISTINCT FROM NEW.version_id
     OR parent.content_fingerprint IS DISTINCT FROM NEW.content_fingerprint
     OR parent.state <> 'active' THEN
   RAISE EXCEPTION 'project enrollment unavailable or pin mismatch' USING ERRCODE='23514';
  END IF;
  SELECT * INTO v FROM lockin.content_versions WHERE id = NEW.version_id;
  IF NOT EXISTS (
   SELECT 1 FROM jsonb_array_elements(v.body->'milestones') m
   WHERE m->>'code' = NEW.milestone_key
  ) THEN
   RAISE EXCEPTION 'project milestone invalid' USING ERRCODE='23514';
  END IF;
  IF EXISTS (
   SELECT 1 FROM lockin.project_artifacts a
   WHERE a.enrollment_id = NEW.enrollment_id
     AND a.milestone_key = NEW.milestone_key
     AND a.review_state = 'approved'
  ) THEN
   RAISE EXCEPTION 'milestone already approved' USING ERRCODE='23514';
  END IF;
  -- FR-18: count all retained submissions after acquiring the parent lock.
  SELECT count(*), count(*) FILTER (WHERE milestone_key = NEW.milestone_key),
         max(submission_ordinal) FILTER (WHERE milestone_key = NEW.milestone_key)
   INTO enrollment_count, milestone_count, last_ordinal
   FROM lockin.project_artifacts WHERE enrollment_id = NEW.enrollment_id;
  IF milestone_count >= 10 THEN
   RAISE EXCEPTION 'milestone_submission_limit' USING ERRCODE='23514';
  END IF;
  IF enrollment_count >= 100 THEN
   RAISE EXCEPTION 'enrollment_submission_limit' USING ERRCODE='23514';
  END IF;
  IF NEW.submission_ordinal IS DISTINCT FROM coalesce(last_ordinal, 0) + 1 THEN
   RAISE EXCEPTION 'submission ordinal invalid' USING ERRCODE='23514';
  END IF;
  IF NEW.object_key IS NOT NULL THEN
   expected_prefix := 'projects/' || NEW.user_id::text || '/' || NEW.enrollment_id::text || '/' || NEW.milestone_key || '/';
   IF left(NEW.object_key, char_length(expected_prefix)) <> expected_prefix THEN
    RAISE EXCEPTION 'object key owner mismatch' USING ERRCODE='23514';
   END IF;
  END IF;
  NEW.submitted_at := stamp;
  RETURN NEW;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id
    OR NEW.enrollment_id IS DISTINCT FROM OLD.enrollment_id
    OR NEW.user_id IS DISTINCT FROM OLD.user_id
    OR NEW.version_id IS DISTINCT FROM OLD.version_id
    OR NEW.milestone_key IS DISTINCT FROM OLD.milestone_key
    OR NEW.submission_ordinal IS DISTINCT FROM OLD.submission_ordinal
    OR NEW.object_key IS DISTINCT FROM OLD.object_key
    OR NEW.external_url IS DISTINCT FROM OLD.external_url
    OR NEW.deliverable_summary IS DISTINCT FROM OLD.deliverable_summary
    OR NEW.content_fingerprint IS DISTINCT FROM OLD.content_fingerprint
    OR NEW.submitted_at IS DISTINCT FROM OLD.submitted_at
    OR NEW.command_id IS DISTINCT FROM OLD.command_id
    OR NEW.command_fingerprint IS DISTINCT FROM OLD.command_fingerprint THEN
  RAISE EXCEPTION 'project artifact submission immutable' USING ERRCODE='23514';
 END IF;
 IF OLD.review_state <> 'pending' OR OLD.revision <> 1
    OR NEW.review_state NOT IN ('approved','rejected') OR NEW.revision <> 2 THEN
  RAISE EXCEPTION 'project artifact review already recorded or invalid' USING ERRCODE='23514';
 END IF;
 IF NEW.reviewer_id IS NULL OR NEW.reviewer_id = NEW.user_id THEN
  RAISE EXCEPTION 'independent reviewer required' USING ERRCODE='23514';
 END IF;
 first_user := least(NEW.user_id, NEW.reviewer_id);
 second_user := greatest(NEW.user_id, NEW.reviewer_id);
 PERFORM 1 FROM lockin.app_users WHERE id = first_user FOR NO KEY UPDATE;
 PERFORM 1 FROM lockin.app_users WHERE id = second_user FOR NO KEY UPDATE;
 IF NOT EXISTS (
  SELECT 1 FROM lockin.app_users u
  JOIN lockin.user_roles r ON r.user_id = u.id
  WHERE u.id = NEW.reviewer_id AND u.status = 'active' AND r.role IN ('reviewer','admin')
 ) THEN
  RAISE EXCEPTION 'reviewer ineligible' USING ERRCODE='23514';
 END IF;
 SELECT * INTO parent FROM lockin.project_enrollments
  WHERE id = NEW.enrollment_id FOR NO KEY UPDATE;
 IF parent.id IS NULL OR parent.state <> 'active' THEN
  RAISE EXCEPTION 'project enrollment inactive' USING ERRCODE='23514';
 END IF;
 expected_rubric := lockin.rubric_fingerprint(NEW.version_id);
 IF expected_rubric IS NULL
    OR NEW.rubric_fingerprint IS DISTINCT FROM expected_rubric
    OR NEW.rubric_fingerprint IS DISTINCT FROM parent.rubric_fingerprint THEN
  RAISE EXCEPTION 'rubric fingerprint mismatch' USING ERRCODE='23514';
 END IF;
 IF NEW.review IS NULL
    OR NEW.review - ARRAY['schema_version','kind','target_id','met','notes','rubric_fingerprint','content_fingerprint','artifact_id','reviewer_id'] <> '{}'::jsonb
    OR NEW.review->'schema_version' IS DISTINCT FROM '1'::jsonb
    OR NEW.review->>'kind' IS DISTINCT FROM 'synthetic_rubric_review'
    OR NEW.review->>'target_id' IS DISTINCT FROM NEW.milestone_key
    OR jsonb_typeof(NEW.review->'met') IS DISTINCT FROM 'boolean'
    OR (NEW.review_state = 'approved') IS DISTINCT FROM (NEW.review->'met' = 'true'::jsonb)
    OR jsonb_typeof(NEW.review->'notes') IS DISTINCT FROM 'string'
    OR char_length(NEW.review->>'notes') NOT BETWEEN 1 AND 2000
    OR (NEW.review->>'notes') !~ '[^[:space:]]'
    OR NEW.review->>'rubric_fingerprint' IS DISTINCT FROM NEW.rubric_fingerprint
    OR NEW.review->>'content_fingerprint' IS DISTINCT FROM NEW.content_fingerprint
    OR NEW.review->>'artifact_id' IS DISTINCT FROM NEW.id::text
    OR NEW.review->>'reviewer_id' IS DISTINCT FROM NEW.reviewer_id::text THEN
  RAISE EXCEPTION 'project artifact review payload invalid' USING ERRCODE='23514';
 END IF;
 NEW.reviewed_at := stamp;
 RETURN NEW;
END $$;
CREATE TRIGGER project_artifact_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.project_artifacts
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_project_artifact();
CREATE TRIGGER project_artifact_truncate BEFORE TRUNCATE ON lockin.project_artifacts
 FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_project_artifact();

ALTER TABLE lockin.project_enrollments ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.project_artifacts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.project_enrollments, lockin.project_artifacts FROM PUBLIC, lockin_app;
REVOKE ALL ON FUNCTION lockin.rubric_fingerprint(uuid), lockin.guard_project_enrollment(), lockin.guard_project_artifact() FROM PUBLIC, lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    # Discards all project enrollment and artifact history; disposable databases only.
    op.execute("""
DROP TABLE lockin.project_artifacts;
DROP TABLE lockin.project_enrollments;
DROP FUNCTION lockin.guard_project_artifact();
DROP FUNCTION lockin.guard_project_enrollment();
DROP FUNCTION lockin.rubric_fingerprint(uuid);
""")
