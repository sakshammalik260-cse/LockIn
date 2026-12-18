"""FR-02/03/05/06/09: approved private enrollment and activity progress."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""
CREATE TABLE lockin.enrollments (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	role_version_id UUID NOT NULL,
	graph_version_id UUID NOT NULL,
	status TEXT DEFAULT 'active' NOT NULL,
	revision BIGINT DEFAULT 1 NOT NULL,
	selected_optional_skill_ids JSONB NOT NULL,
	algorithm_version TEXT NOT NULL,
	ranking_version TEXT NOT NULL,
	input_fingerprint TEXT NOT NULL,
	snapshot_schema_version SMALLINT DEFAULT 1 NOT NULL,
	roadmap_inputs JSONB NOT NULL,
	started_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	discontinued_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_enrollments PRIMARY KEY (id),
	CONSTRAINT ck_enrollments_status_allowed CHECK (status IN ('active','paused','completed','discontinued')),
	CONSTRAINT ck_enrollments_revision_positive CHECK (revision>=1),
	CONSTRAINT ck_enrollments_versions_bounded CHECK (snapshot_schema_version=1 AND char_length(algorithm_version) BETWEEN 1 AND 100 AND char_length(ranking_version) BETWEEN 1 AND 100),
	CONSTRAINT ck_enrollments_fingerprint_valid CHECK (input_fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_enrollments_optionals_bounded CHECK (jsonb_typeof(selected_optional_skill_ids)='array' AND jsonb_array_length(selected_optional_skill_ids)<=256),
	CONSTRAINT ck_enrollments_snapshot_bound CHECK (coalesce(jsonb_typeof(roadmap_inputs)='object' AND roadmap_inputs->'schema_version'='1'::jsonb AND jsonb_typeof(roadmap_inputs->'inputs')='string' AND roadmap_inputs-ARRAY['schema_version','inputs']='{}'::jsonb AND octet_length(roadmap_inputs::text)<=33554432 AND input_fingerprint=encode(sha256(convert_to(roadmap_inputs->>'inputs','UTF8')),'hex'),false)),
	CONSTRAINT ck_enrollments_terminal_times CHECK ((status='completed')=(completed_at IS NOT NULL) AND (status='discontinued')=(discontinued_at IS NOT NULL)),
	CONSTRAINT ck_enrollments_time_order CHECK (updated_at>=started_at AND (completed_at IS NULL OR completed_at>=started_at) AND (discontinued_at IS NULL OR discontinued_at>=started_at)),
	CONSTRAINT fk_enrollments_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_enrollments_role_version_id_role_versions FOREIGN KEY(role_version_id) REFERENCES lockin.role_versions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_enrollments_graph_version_id_graph_versions FOREIGN KEY(graph_version_id) REFERENCES lockin.graph_versions (id) ON DELETE NO ACTION
);

CREATE INDEX ix_enrollments_graph_version_id ON lockin.enrollments (graph_version_id);

CREATE INDEX ix_enrollments_role_version_id ON lockin.enrollments (role_version_id);

CREATE INDEX ix_enrollments_user_history ON lockin.enrollments (user_id, started_at, id);

CREATE UNIQUE INDEX one_open_enrollment ON lockin.enrollments (user_id) WHERE status IN ('active','paused');

CREATE TABLE lockin.career_explorations (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	answers JSONB NOT NULL,
	recommendations JSONB NOT NULL,
	algorithm_version TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	CONSTRAINT pk_career_explorations PRIMARY KEY (id),
	CONSTRAINT ck_career_explorations_answers_bounded CHECK (jsonb_typeof(answers)='object' AND octet_length(answers::text)<=8192 AND coalesce(answers->'schema_version'='1'::jsonb,false)),
	CONSTRAINT ck_career_explorations_recommendations_bounded CHECK (jsonb_typeof(recommendations)='object' AND octet_length(recommendations::text)<=33554432 AND coalesce(recommendations->'schema_version'='1'::jsonb,false)),
	CONSTRAINT ck_career_explorations_algorithm_bounded CHECK (char_length(algorithm_version) BETWEEN 1 AND 100),
	CONSTRAINT fk_career_explorations_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION
);

CREATE INDEX ix_career_explorations_user_history ON lockin.career_explorations (user_id, created_at, id);

CREATE TABLE lockin.lesson_progress (
	user_id UUID NOT NULL,
	version_id UUID NOT NULL,
	status TEXT DEFAULT 'started' NOT NULL,
	revision BIGINT DEFAULT 1 NOT NULL,
	progress_state JSONB NOT NULL,
	first_activity_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	activity_count BIGINT DEFAULT 1 NOT NULL,
	CONSTRAINT pk_lesson_progress PRIMARY KEY (user_id, version_id),
	CONSTRAINT ck_lesson_progress_status_allowed CHECK (status IN ('started','completed')),
	CONSTRAINT ck_lesson_progress_counters_positive CHECK (revision>=1 AND activity_count>=1),
	CONSTRAINT ck_lesson_progress_completion_time CHECK ((status='completed')=(completed_at IS NOT NULL)),
	CONSTRAINT ck_lesson_progress_time_order CHECK (updated_at>=first_activity_at AND (completed_at IS NULL OR completed_at>=first_activity_at)),
	CONSTRAINT ck_lesson_progress_state_bounded CHECK (jsonb_typeof(progress_state)='object' AND octet_length(progress_state::text)<=65536 AND coalesce(progress_state->'schema_version'='1'::jsonb,false)),
	CONSTRAINT fk_lesson_progress_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_lesson_progress_version_id_content_versions FOREIGN KEY(version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION
);

CREATE INDEX ix_lesson_progress_resume ON lockin.lesson_progress (user_id, updated_at, version_id);

CREATE INDEX ix_lesson_progress_version_id ON lockin.lesson_progress (version_id);
"""

GUARDS_SQL = r"""
CREATE FUNCTION lockin.learning_content_eligible(content_id uuid) RETURNS boolean
LANGUAGE sql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT coalesce(v.state='published' AND g.state='published' AND v.author_id IS NOT NULL
   AND r.reviewer_id<>v.author_id AND u.status='active' AND r.decision='approve'
   AND r.fingerprint=v.review_fingerprint AND r.fingerprint=lockin.content_fingerprint(v.id)
   AND EXISTS(SELECT 1 FROM lockin.user_roles ur WHERE ur.user_id=r.reviewer_id AND ur.role IN ('reviewer','admin'))
   AND v.license IN ('CC0-1.0','CC-BY-4.0','CC-BY-SA-4.0','LicenseRef-LockIn-Original')
   AND NOT EXISTS(SELECT 1 FROM lockin.assets a WHERE a.version_id=v.id AND a.license NOT IN ('CC0-1.0','CC-BY-4.0','CC-BY-SA-4.0','LicenseRef-LockIn-Original')),false)
 FROM lockin.content_versions v JOIN lockin.graph_versions g ON g.id=CAST(v.body->>'graph_id' AS uuid)
 LEFT JOIN lockin.content_reviews r ON r.version_id=v.id AND r.content_revision=v.review_revision
 LEFT JOIN lockin.app_users u ON u.id=r.reviewer_id WHERE v.id=content_id
$$;

CREATE FUNCTION lockin.valid_learning_state(p jsonb,kind text,body jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE pair jsonb; start_ms bigint; end_ms bigint; previous_end bigint:=-1; duration bigint; marker_limit bigint;
BEGIN
 IF jsonb_typeof(p)<>'object' OR p->'schema_version' IS DISTINCT FROM '1'::jsonb OR p->>'kind' IS DISTINCT FROM kind
   OR octet_length(p::text)>65536 THEN RETURN false; END IF;
 IF kind='video' THEN
   IF p-ARRAY['schema_version','kind','duration_ms','playback_position_ms','watched_intervals']<>'{}'::jsonb
     OR NOT coalesce(p->>'duration_ms' ~ '^[0-9]+$' AND p->>'playback_position_ms' ~ '^[0-9]+$'
       AND jsonb_typeof(p->'duration_ms')='number' AND jsonb_typeof(p->'playback_position_ms')='number'
       AND jsonb_typeof(p->'watched_intervals')='array',false) THEN RETURN false; END IF;
   duration:=(body->>'duration_seconds')::bigint*1000;
   IF (p->>'duration_ms')::bigint<>duration OR (p->>'playback_position_ms')::bigint>duration
      OR jsonb_array_length(p->'watched_intervals')>1024 THEN RETURN false; END IF;
   FOR pair IN SELECT value FROM jsonb_array_elements(p->'watched_intervals') LOOP
     IF jsonb_typeof(pair)<>'array' OR jsonb_array_length(pair)<>2 OR jsonb_typeof(pair->0)<>'number'
       OR jsonb_typeof(pair->1)<>'number' OR NOT coalesce(pair->>0 ~ '^[0-9]+$' AND pair->>1 ~ '^[0-9]+$',false) THEN RETURN false; END IF;
     start_ms:=(pair->>0)::bigint; end_ms:=(pair->>1)::bigint;
     IF start_ms<=previous_end OR start_ms>=end_ms OR end_ms>duration THEN RETURN false; END IF;
     previous_end:=end_ms;
   END LOOP;
 ELSE
   IF p-ARRAY['schema_version','kind','resume_marker']<>'{}'::jsonb OR NOT coalesce(jsonb_typeof(p->'resume_marker')='number' AND p->>'resume_marker' ~ '^[0-9]+$',false) THEN RETURN false; END IF;
   marker_limit:=CASE kind
     WHEN 'lesson' THEN jsonb_array_length(body->'worked_examples')
     WHEN 'quiz' THEN jsonb_array_length(body->'examples')
     WHEN 'problem' THEN jsonb_array_length(body->'examples')
     WHEN 'visualizer' THEN jsonb_array_length(body->'configuration'->'values')
     WHEN 'paper' THEN jsonb_array_length(body->'sections')
     WHEN 'project' THEN jsonb_array_length(body->'milestones')
     WHEN 'interview' THEN jsonb_array_length(body->'question_refs') ELSE -1 END;
   IF (p->>'resume_marker')::bigint>marker_limit THEN RETURN false; END IF;
 END IF;
 RETURN true;
END $$;

CREATE FUNCTION lockin.guard_enrollment() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE stamp timestamptz:=clock_timestamp(); p jsonb; role_graph uuid; role_parent uuid; role_state text; graph_state text;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'historical enrollment retained' USING ERRCODE='23514'; END IF;
 IF NOT EXISTS(SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id WHERE u.id=NEW.user_id AND u.status='active' AND r.role='student') THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514'; END IF;
 IF TG_OP='INSERT' THEN
   IF NEW.status<>'active' OR NEW.revision<>1 THEN RAISE EXCEPTION 'invalid initial enrollment' USING ERRCODE='23514'; END IF;
   SELECT v.graph_id,v.role_id,v.state,g.state INTO role_graph,role_parent,role_state,graph_state
     FROM lockin.role_versions v JOIN lockin.graph_versions g ON g.id=v.graph_id WHERE v.id=NEW.role_version_id;
   p:=(NEW.roadmap_inputs->>'inputs')::jsonb;
   IF role_graph IS DISTINCT FROM NEW.graph_version_id OR role_state IS DISTINCT FROM 'published' OR graph_state IS DISTINCT FROM 'published'
     OR p->>'role_id' IS DISTINCT FROM role_parent::text OR p->>'role_version_id' IS DISTINCT FROM NEW.role_version_id::text
     OR p->>'graph_id' IS DISTINCT FROM NEW.graph_version_id::text OR p->>'role_state' IS DISTINCT FROM 'published'
     OR p->>'graph_state' IS DISTINCT FROM 'published' OR p->>'mode' IS DISTINCT FROM 'current'
     OR p->>'algorithm_version' IS DISTINCT FROM NEW.algorithm_version OR p->>'ranking_version' IS DISTINCT FROM NEW.ranking_version
     OR p->'selected_optional_skill_ids' IS DISTINCT FROM NEW.selected_optional_skill_ids THEN
     RAISE EXCEPTION 'inconsistent enrollment pins' USING ERRCODE='23514'; END IF;
   IF EXISTS(SELECT 1 FROM jsonb_array_elements_text(NEW.selected_optional_skill_ids) s(id)
       WHERE NOT EXISTS(SELECT 1 FROM lockin.role_requirements r WHERE r.role_version_id=NEW.role_version_id AND r.skill_id=CAST(s.id AS uuid) AND NOT r.is_required))
     OR (SELECT count(DISTINCT value) FROM jsonb_array_elements_text(NEW.selected_optional_skill_ids))<>jsonb_array_length(NEW.selected_optional_skill_ids) THEN
     RAISE EXCEPTION 'invalid elective selection' USING ERRCODE='23514'; END IF;
   NEW.started_at:=stamp; NEW.updated_at:=stamp; RETURN NEW;
 END IF;
 IF OLD.status IN ('completed','discontinued') THEN RAISE EXCEPTION 'terminal enrollment immutable' USING ERRCODE='23514'; END IF;
 IF (to_jsonb(NEW)-ARRAY['status','revision','updated_at','completed_at','discontinued_at']) IS DISTINCT FROM
    (to_jsonb(OLD)-ARRAY['status','revision','updated_at','completed_at','discontinued_at']) THEN
   RAISE EXCEPTION 'immutable enrollment snapshot' USING ERRCODE='23514'; END IF;
 IF OLD.revision=9223372036854775807 OR NEW.revision<>OLD.revision+1 OR NOT (
    (OLD.status='active' AND NEW.status IN ('paused','completed','discontinued')) OR
    (OLD.status='paused' AND NEW.status IN ('active','discontinued'))) THEN
   RAISE EXCEPTION 'invalid enrollment transition' USING ERRCODE='23514'; END IF;
 NEW.updated_at:=stamp;
 IF NEW.status='completed' THEN NEW.completed_at:=stamp; ELSE NEW.completed_at:=NULL; END IF;
 IF NEW.status='discontinued' THEN NEW.discontinued_at:=stamp; ELSE NEW.discontinued_at:=NULL; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER enrollment_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.enrollments FOR EACH ROW EXECUTE FUNCTION lockin.guard_enrollment();

CREATE FUNCTION lockin.guard_career_exploration() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE p jsonb;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'exploration is append only' USING ERRCODE='23514'; END IF;
 IF NOT EXISTS(SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id WHERE u.id=NEW.user_id AND u.status='active' AND r.role='student') THEN RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514'; END IF;
 IF NEW.answers-ARRAY['schema_version','role_version_id','selected_optional_skill_ids','baseline_enrollment_id']<>'{}'::jsonb
   OR NEW.recommendations-ARRAY['schema_version','snapshot','input_fingerprint','baseline_enrollment_id','comparison']<>'{}'::jsonb THEN
   RAISE EXCEPTION 'unknown exploration data' USING ERRCODE='23514'; END IF;
 p:=(NEW.recommendations->'snapshot'->>'inputs')::jsonb;
 IF p->>'algorithm_version' IS DISTINCT FROM NEW.algorithm_version OR p->>'role_version_id' IS DISTINCT FROM NEW.answers->>'role_version_id'
   OR p->'selected_optional_skill_ids' IS DISTINCT FROM NEW.answers->'selected_optional_skill_ids'
   OR NEW.recommendations->>'input_fingerprint' IS DISTINCT FROM encode(sha256(convert_to(NEW.recommendations->'snapshot'->>'inputs','UTF8')),'hex')
   OR NOT EXISTS(SELECT 1 FROM lockin.role_versions v JOIN lockin.graph_versions g ON g.id=v.graph_id
     WHERE v.id=CAST(p->>'role_version_id' AS uuid) AND v.graph_id=CAST(p->>'graph_id' AS uuid) AND v.state='published' AND g.state='published') THEN
   RAISE EXCEPTION 'invalid exploration snapshot' USING ERRCODE='23514'; END IF;
 IF NEW.answers->>'baseline_enrollment_id' IS NOT NULL AND NOT EXISTS(SELECT 1 FROM lockin.enrollments e
    WHERE e.id=CAST(NEW.answers->>'baseline_enrollment_id' AS uuid) AND e.user_id=NEW.user_id) THEN
   RAISE EXCEPTION 'baseline owner mismatch' USING ERRCODE='23514'; END IF;
 NEW.created_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE TRIGGER exploration_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.career_explorations FOR EACH ROW EXECUTE FUNCTION lockin.guard_career_exploration();

CREATE FUNCTION lockin.guard_lesson_progress() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE stamp timestamptz:=clock_timestamp(); content_kind text; body jsonb; watched bigint;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'progress reset is deferred' USING ERRCODE='23514'; END IF;
 IF NOT EXISTS(SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id WHERE u.id=NEW.user_id AND u.status='active' AND r.role='student')
   OR NOT coalesce(lockin.learning_content_eligible(NEW.version_id),false) THEN
   RAISE EXCEPTION 'learning ineligible' USING ERRCODE='23514'; END IF;
 SELECT i.kind,v.body INTO content_kind,body FROM lockin.content_versions v JOIN lockin.content_items i ON i.id=v.item_id WHERE v.id=NEW.version_id;
 IF NOT lockin.valid_learning_state(NEW.progress_state,content_kind,body) THEN RAISE EXCEPTION 'invalid progress state' USING ERRCODE='23514'; END IF;
 IF content_kind='video' AND NEW.status='completed' THEN
   SELECT coalesce(sum((value->>1)::bigint-(value->>0)::bigint),0) INTO watched FROM jsonb_array_elements(NEW.progress_state->'watched_intervals');
   IF watched<>(body->>'duration_seconds')::bigint*1000 THEN RAISE EXCEPTION 'incomplete video coverage' USING ERRCODE='23514'; END IF;
 END IF;
 IF TG_OP='INSERT' THEN
   IF NEW.revision<>1 OR NEW.activity_count<>1 THEN RAISE EXCEPTION 'invalid initial progress' USING ERRCODE='23514'; END IF;
   NEW.first_activity_at:=stamp;
 ELSE
   IF (NEW.user_id,NEW.version_id,NEW.first_activity_at) IS DISTINCT FROM (OLD.user_id,OLD.version_id,OLD.first_activity_at)
     OR OLD.revision=9223372036854775807 OR NEW.revision<>OLD.revision+1
     OR OLD.activity_count=9223372036854775807 OR NEW.activity_count<>OLD.activity_count+1 THEN
     RAISE EXCEPTION 'invalid progress revision' USING ERRCODE='23514'; END IF;
   IF OLD.status='completed' AND (NEW.status<>'completed' OR NEW.completed_at IS DISTINCT FROM OLD.completed_at) THEN
     RAISE EXCEPTION 'completion is monotone' USING ERRCODE='23514'; END IF;
   IF content_kind='video' AND EXISTS(SELECT 1 FROM jsonb_array_elements(OLD.progress_state->'watched_intervals') old_range
      WHERE NOT EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.progress_state->'watched_intervals') new_range
        WHERE (new_range->>0)::bigint<=(old_range->>0)::bigint AND (new_range->>1)::bigint>=(old_range->>1)::bigint)) THEN
     RAISE EXCEPTION 'coverage is monotone' USING ERRCODE='23514'; END IF;
 END IF;
 NEW.updated_at:=stamp;
 IF NEW.status='completed' THEN
   IF TG_OP='INSERT' OR OLD.status<>'completed' THEN NEW.completed_at:=stamp; ELSE NEW.completed_at:=OLD.completed_at; END IF;
 ELSE NEW.completed_at:=NULL; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER lesson_progress_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.lesson_progress FOR EACH ROW EXECUTE FUNCTION lockin.guard_lesson_progress();
ALTER TABLE lockin.enrollments ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.career_explorations ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.lesson_progress ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.enrollments,lockin.career_explorations,lockin.lesson_progress FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.learning_content_eligible(uuid),lockin.valid_learning_state(jsonb,text,jsonb),lockin.guard_enrollment(),lockin.guard_career_exploration(),lockin.guard_lesson_progress() FROM PUBLIC,lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    op.execute("""
DROP TABLE lockin.lesson_progress;
DROP TABLE lockin.career_explorations;
DROP TABLE lockin.enrollments;
DROP FUNCTION lockin.guard_lesson_progress();
DROP FUNCTION lockin.guard_career_exploration();
DROP FUNCTION lockin.guard_enrollment();
DROP FUNCTION lockin.valid_learning_state(jsonb,text,jsonb);
DROP FUNCTION lockin.learning_content_eligible(uuid);
""")
