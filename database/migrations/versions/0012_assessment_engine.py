"""FR-08/09/13/14: deterministic assessment attempts and deferred code run boundary."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""
CREATE TABLE lockin.attempts (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	version_id UUID NOT NULL,
	mode TEXT NOT NULL,
	status TEXT DEFAULT 'in_progress' NOT NULL,
	revision BIGINT DEFAULT 1 NOT NULL,
	content_fingerprint TEXT NOT NULL,
	content_review_revision BIGINT NOT NULL,
	answer JSONB NOT NULL,
	hints_used INTEGER DEFAULT 0 NOT NULL,
	independent BOOLEAN DEFAULT false NOT NULL,
	earned_points NUMERIC(12, 6),
	max_points NUMERIC(12, 6),
	score NUMERIC(12, 6),
	scoring_algorithm_version TEXT,
	grading_result JSONB,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	submitted_at TIMESTAMP WITH TIME ZONE,
	graded_at TIMESTAMP WITH TIME ZONE,
	cancelled_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_attempts PRIMARY KEY (id),
	CONSTRAINT uq_attempts_id_user_version UNIQUE (id, user_id, version_id),
	CONSTRAINT ck_attempts_mode_allowed CHECK (mode IN ('practice','diagnostic','independent','revision')),
	CONSTRAINT ck_attempts_status_allowed CHECK (status IN ('in_progress','submitted','graded','failed','cancelled')),
	CONSTRAINT ck_attempts_revision_positive CHECK (revision >= 1),
	CONSTRAINT ck_attempts_hints_nonnegative CHECK (hints_used >= 0),
	CONSTRAINT ck_attempts_review_revision_positive CHECK (content_review_revision >= 1),
	CONSTRAINT ck_attempts_fingerprint_valid CHECK (content_fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_attempts_answer_bounded CHECK (jsonb_typeof(answer)='object' AND octet_length(answer::text)<=65536 AND coalesce(answer->'schema_version'='1'::jsonb,false)),
	CONSTRAINT ck_attempts_independent_mode CHECK (NOT independent OR (mode='independent' AND hints_used=0)),
	CONSTRAINT ck_attempts_points_bounded CHECK ((earned_points IS NULL OR (earned_points >= 0 AND earned_points <= 999999.999999)) AND (max_points IS NULL OR (max_points >= 0 AND max_points <= 999999.999999)) AND (earned_points IS NULL OR max_points IS NULL OR earned_points <= max_points)),
	CONSTRAINT ck_attempts_score_bounded CHECK (score IS NULL OR (score >= 0 AND score <= 1)),
	CONSTRAINT ck_attempts_algorithm_bounded CHECK (scoring_algorithm_version IS NULL OR (char_length(scoring_algorithm_version) BETWEEN 1 AND 64 AND scoring_algorithm_version !~ '[[:space:]]')),
	CONSTRAINT ck_attempts_result_bounded CHECK (grading_result IS NULL OR (jsonb_typeof(grading_result)='object' AND octet_length(grading_result::text)<=65536 AND coalesce(grading_result->'schema_version'='1'::jsonb,false))),
	CONSTRAINT ck_attempts_graded_consistency CHECK ((status='graded') = (graded_at IS NOT NULL AND earned_points IS NOT NULL AND max_points IS NOT NULL AND scoring_algorithm_version IS NOT NULL AND grading_result IS NOT NULL) AND ((status='graded' AND coalesce(max_points > 0, false)) = (score IS NOT NULL))),
	CONSTRAINT ck_attempts_submitted_time CHECK ((status IN ('submitted','graded','failed')) = (submitted_at IS NOT NULL)),
	CONSTRAINT ck_attempts_cancelled_time CHECK ((status='cancelled') = (cancelled_at IS NOT NULL)),
	CONSTRAINT ck_attempts_time_order CHECK (updated_at>=created_at AND (submitted_at IS NULL OR submitted_at>=created_at) AND (graded_at IS NULL OR graded_at>=submitted_at) AND (cancelled_at IS NULL OR cancelled_at>=created_at)),
	CONSTRAINT fk_attempts_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_attempts_version_id_content_versions FOREIGN KEY(version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION
);

CREATE INDEX ix_attempts_user_time ON lockin.attempts (user_id, created_at, id);

CREATE INDEX ix_attempts_version_id ON lockin.attempts (version_id);

CREATE UNIQUE INDEX uq_attempts_user_version_in_progress ON lockin.attempts (user_id, version_id) WHERE status='in_progress';

CREATE TABLE lockin.code_runs (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	version_id UUID NOT NULL,
	attempt_id UUID,
	job_id UUID,
	mode TEXT NOT NULL,
	language TEXT NOT NULL,
	source_key TEXT NOT NULL,
	source_sha256 TEXT NOT NULL,
	source_bytes INTEGER NOT NULL,
	content_fingerprint TEXT NOT NULL,
	state TEXT DEFAULT 'queued' NOT NULL,
	revision BIGINT DEFAULT 1 NOT NULL,
	verdict TEXT,
	public_result JSONB,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_code_runs PRIMARY KEY (id),
	CONSTRAINT uq_code_runs_attempt_id UNIQUE (attempt_id),
	CONSTRAINT uq_code_runs_job_id UNIQUE (job_id),
	CONSTRAINT ck_code_runs_mode_allowed CHECK (mode IN ('custom','sample','submit')),
	CONSTRAINT ck_code_runs_language_allowed CHECK (language IN ('python','java','cpp','javascript')),
	CONSTRAINT ck_code_runs_source_key_bounded CHECK (char_length(source_key) BETWEEN 1 AND 512 AND source_key !~ '[[:space:]]'),
	CONSTRAINT ck_code_runs_source_sha256_valid CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_code_runs_source_bytes_bounded CHECK (source_bytes BETWEEN 1 AND 65536),
	CONSTRAINT ck_code_runs_fingerprint_valid CHECK (content_fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_code_runs_state_allowed CHECK (state IN ('queued','running','succeeded','failed','cancelled')),
	CONSTRAINT ck_code_runs_revision_positive CHECK (revision >= 1),
	CONSTRAINT ck_code_runs_verdict_bounded CHECK (verdict IS NULL OR (char_length(verdict) BETWEEN 1 AND 64 AND verdict !~ '[[:space:]]')),
	CONSTRAINT ck_code_runs_result_bounded CHECK (public_result IS NULL OR (jsonb_typeof(public_result)='object' AND octet_length(public_result::text)<=65536 AND coalesce(public_result->'schema_version'='1'::jsonb,false))),
	CONSTRAINT ck_code_runs_submit_requires_attempt CHECK ((mode='submit') = (attempt_id IS NOT NULL)),
	CONSTRAINT ck_code_runs_terminal_state CHECK ((state IN ('succeeded','failed','cancelled')) = (completed_at IS NOT NULL AND verdict IS NOT NULL)),
	CONSTRAINT ck_code_runs_time_order CHECK (updated_at>=created_at AND (completed_at IS NULL OR completed_at>=created_at)),
	CONSTRAINT fk_code_runs_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_code_runs_version_id_content_versions FOREIGN KEY(version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_code_runs_attempt_id_attempts FOREIGN KEY(attempt_id) REFERENCES lockin.attempts (id) ON DELETE NO ACTION,
	CONSTRAINT fk_code_runs_job_id_jobs FOREIGN KEY(job_id) REFERENCES lockin.jobs (id) ON DELETE NO ACTION,
	CONSTRAINT fk_code_runs_attempt_owner FOREIGN KEY(attempt_id, user_id, version_id) REFERENCES lockin.attempts (id, user_id, version_id) ON DELETE NO ACTION
);

CREATE INDEX ix_code_runs_user_time ON lockin.code_runs (user_id, created_at, id);

CREATE INDEX ix_code_runs_version_id ON lockin.code_runs (version_id);
"""

GUARDS_SQL = r"""
CREATE FUNCTION lockin.guard_attempt() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE stamp timestamptz:=clock_timestamp(); content_kind text; cur_rev bigint; cur_fp text;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'attempt history is immutable' USING ERRCODE='23514'; END IF;
 IF NOT EXISTS(SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id WHERE u.id=NEW.user_id AND u.status='active' AND r.role='student') THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' THEN
   IF NEW.revision<>1 OR NEW.status<>'in_progress' OR NEW.hints_used<>0
     OR NEW.independent IS DISTINCT FROM (NEW.mode='independent')
     OR NEW.earned_points IS NOT NULL OR NEW.max_points IS NOT NULL OR NEW.score IS NOT NULL
     OR NEW.scoring_algorithm_version IS NOT NULL OR NEW.grading_result IS NOT NULL
     OR NEW.submitted_at IS NOT NULL OR NEW.graded_at IS NOT NULL OR NEW.cancelled_at IS NOT NULL THEN
     RAISE EXCEPTION 'invalid initial attempt' USING ERRCODE='23514';
   END IF;
   SELECT i.kind,v.review_revision,v.review_fingerprint INTO content_kind,cur_rev,cur_fp
   FROM lockin.content_versions v JOIN lockin.content_items i ON i.id=v.item_id
   WHERE v.id=NEW.version_id;
   IF content_kind IS NULL OR content_kind NOT IN ('quiz','problem')
     OR NOT coalesce(lockin.learning_content_eligible(NEW.version_id),false)
     OR cur_rev IS DISTINCT FROM NEW.content_review_revision
     OR cur_fp IS DISTINCT FROM NEW.content_fingerprint
     OR lockin.content_fingerprint(NEW.version_id) IS DISTINCT FROM NEW.content_fingerprint THEN
     RAISE EXCEPTION 'assessment content ineligible' USING ERRCODE='23514';
   END IF;
   IF content_kind='quiz' AND NOT EXISTS(SELECT 1 FROM lockin.question_keys k WHERE k.version_id=NEW.version_id AND k.scoring_spec->>'kind'='answers') THEN
     RAISE EXCEPTION 'quiz key missing' USING ERRCODE='23514';
   END IF;
   IF content_kind='problem' AND NOT EXISTS(SELECT 1 FROM lockin.judge_cases j WHERE j.version_id=NEW.version_id) THEN
     RAISE EXCEPTION 'problem cases missing' USING ERRCODE='23514';
   END IF;
   NEW.created_at:=stamp; NEW.updated_at:=stamp; RETURN NEW;
 END IF;
 IF OLD.status IN ('graded','failed','cancelled') THEN
   RAISE EXCEPTION 'terminal attempt is immutable' USING ERRCODE='23514';
 END IF;
 IF (NEW.id,NEW.user_id,NEW.version_id,NEW.mode,NEW.content_fingerprint,NEW.content_review_revision,NEW.created_at) IS DISTINCT FROM
    (OLD.id,OLD.user_id,OLD.version_id,OLD.mode,OLD.content_fingerprint,OLD.content_review_revision,OLD.created_at) THEN
   RAISE EXCEPTION 'attempt identity is immutable' USING ERRCODE='23514';
 END IF;
 IF OLD.revision=9223372036854775807 OR NEW.revision<>OLD.revision+1
   OR NEW.hints_used<OLD.hints_used
   OR NEW.independent IS DISTINCT FROM (OLD.mode='independent' AND NEW.hints_used=0) THEN
   RAISE EXCEPTION 'invalid attempt update' USING ERRCODE='23514';
 END IF;
 IF OLD.status='in_progress' AND NEW.status IN ('in_progress','submitted') THEN
   IF NOT coalesce(lockin.learning_content_eligible(NEW.version_id),false)
     OR lockin.content_fingerprint(NEW.version_id) IS DISTINCT FROM OLD.content_fingerprint THEN
     RAISE EXCEPTION 'assessment content changed or ineligible' USING ERRCODE='23514';
   END IF;
   IF NEW.earned_points IS NOT NULL OR NEW.max_points IS NOT NULL OR NEW.score IS NOT NULL
     OR NEW.scoring_algorithm_version IS NOT NULL OR NEW.grading_result IS NOT NULL
     OR NEW.graded_at IS NOT NULL OR NEW.cancelled_at IS NOT NULL THEN
     RAISE EXCEPTION 'ungraded attempt cannot hold results' USING ERRCODE='23514';
   END IF;
   NEW.submitted_at:=CASE WHEN NEW.status='submitted' THEN stamp ELSE NULL END;
 ELSIF OLD.status='in_progress' AND NEW.status='cancelled' THEN
   IF NEW.answer IS DISTINCT FROM OLD.answer OR NEW.hints_used<>OLD.hints_used
     OR NEW.submitted_at IS NOT NULL OR NEW.graded_at IS NOT NULL THEN
     RAISE EXCEPTION 'invalid attempt cancellation' USING ERRCODE='23514';
   END IF;
   NEW.cancelled_at:=stamp;
 ELSIF OLD.status='submitted' AND NEW.status='graded' THEN
   IF NEW.answer IS DISTINCT FROM OLD.answer OR NEW.hints_used<>OLD.hints_used
     OR NEW.submitted_at IS DISTINCT FROM OLD.submitted_at
     OR NEW.cancelled_at IS NOT NULL
     OR lockin.content_fingerprint(NEW.version_id) IS DISTINCT FROM OLD.content_fingerprint THEN
     RAISE EXCEPTION 'submitted attempt mismatch' USING ERRCODE='23514';
   END IF;
   NEW.graded_at:=stamp;
 ELSIF OLD.status='submitted' AND NEW.status='failed' THEN
   IF NEW.answer IS DISTINCT FROM OLD.answer OR NEW.hints_used<>OLD.hints_used
     OR NEW.submitted_at IS DISTINCT FROM OLD.submitted_at
     OR NEW.graded_at IS NOT NULL OR NEW.cancelled_at IS NOT NULL THEN
     RAISE EXCEPTION 'invalid attempt failure' USING ERRCODE='23514';
   END IF;
 ELSE
   RAISE EXCEPTION 'invalid attempt transition' USING ERRCODE='23514';
 END IF;
 NEW.updated_at:=stamp; RETURN NEW;
END $$;
CREATE TRIGGER attempt_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.attempts FOR EACH ROW EXECUTE FUNCTION lockin.guard_attempt();

CREATE FUNCTION lockin.guard_code_run() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE stamp timestamptz:=clock_timestamp(); content_kind text; cur_fp text; att_status text;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'code run history is immutable' USING ERRCODE='23514'; END IF;
 IF NOT EXISTS(SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id WHERE u.id=NEW.user_id AND u.status='active' AND r.role='student') THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' THEN
   IF NEW.revision<>1 OR NEW.state<>'queued' OR NEW.verdict IS NOT NULL
     OR NEW.public_result IS NOT NULL OR NEW.completed_at IS NOT NULL THEN
     RAISE EXCEPTION 'invalid initial code run' USING ERRCODE='23514';
   END IF;
   SELECT i.kind,v.review_fingerprint INTO content_kind,cur_fp
   FROM lockin.content_versions v JOIN lockin.content_items i ON i.id=v.item_id
   WHERE v.id=NEW.version_id;
   IF content_kind IS DISTINCT FROM 'problem' OR NOT coalesce(lockin.learning_content_eligible(NEW.version_id),false)
     OR cur_fp IS DISTINCT FROM NEW.content_fingerprint
     OR lockin.content_fingerprint(NEW.version_id) IS DISTINCT FROM NEW.content_fingerprint THEN
     RAISE EXCEPTION 'problem content ineligible' USING ERRCODE='23514';
   END IF;
   IF NEW.attempt_id IS NOT NULL THEN
     SELECT a.status INTO att_status FROM lockin.attempts a WHERE a.id=NEW.attempt_id AND a.user_id=NEW.user_id AND a.version_id=NEW.version_id;
     IF att_status IS NULL OR att_status NOT IN ('in_progress','submitted') THEN
       RAISE EXCEPTION 'attempt unavailable for run' USING ERRCODE='23514';
     END IF;
   END IF;
   NEW.created_at:=stamp; NEW.updated_at:=stamp; RETURN NEW;
 END IF;
 IF OLD.state IN ('succeeded','failed','cancelled') THEN
   RAISE EXCEPTION 'terminal code run is immutable' USING ERRCODE='23514';
 END IF;
 IF (NEW.id,NEW.user_id,NEW.version_id,NEW.attempt_id,NEW.mode,NEW.language,NEW.source_key,NEW.source_sha256,NEW.source_bytes,NEW.content_fingerprint,NEW.created_at) IS DISTINCT FROM
    (OLD.id,OLD.user_id,OLD.version_id,OLD.attempt_id,OLD.mode,OLD.language,OLD.source_key,OLD.source_sha256,OLD.source_bytes,OLD.content_fingerprint,OLD.created_at)
   OR (OLD.job_id IS NOT NULL AND NEW.job_id IS DISTINCT FROM OLD.job_id) THEN
   RAISE EXCEPTION 'code run identity is immutable' USING ERRCODE='23514';
 END IF;
 IF OLD.revision=9223372036854775807 OR NEW.revision<>OLD.revision+1 OR NOT (
    (OLD.state='queued' AND NEW.state IN ('running','failed','cancelled')) OR
    (OLD.state='running' AND NEW.state IN ('succeeded','failed','cancelled'))) THEN
   RAISE EXCEPTION 'invalid code run transition' USING ERRCODE='23514';
 END IF;
 IF NEW.state IN ('succeeded','failed','cancelled') THEN NEW.completed_at:=stamp; ELSE NEW.completed_at:=NULL; END IF;
 NEW.updated_at:=stamp; RETURN NEW;
END $$;
CREATE TRIGGER code_run_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.code_runs FOR EACH ROW EXECUTE FUNCTION lockin.guard_code_run();

ALTER TABLE lockin.attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.code_runs ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.attempts,lockin.code_runs FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_attempt(),lockin.guard_code_run() FROM PUBLIC,lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    op.execute("""
DROP TABLE lockin.code_runs;
DROP TABLE lockin.attempts;
DROP FUNCTION lockin.guard_code_run();
DROP FUNCTION lockin.guard_attempt();
""")
