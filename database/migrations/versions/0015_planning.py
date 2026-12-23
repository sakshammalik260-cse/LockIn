"""FR-16 / FR-10 corrective: approved four-table planning slice; no runtime activation."""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""
CREATE TABLE lockin.availability (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	weekday SMALLINT NOT NULL,
	start_minute SMALLINT NOT NULL,
	end_minute SMALLINT NOT NULL,
	revision BIGINT NOT NULL,
	CONSTRAINT pk_availability PRIMARY KEY (id),
	CONSTRAINT ck_availability_weekday_valid CHECK (weekday BETWEEN 0 AND 6),
	CONSTRAINT ck_availability_minutes_valid CHECK (mod(start_minute,15)=0 AND mod(end_minute,15)=0 AND start_minute >= 0 AND start_minute < end_minute AND end_minute <= 1440),
	CONSTRAINT ck_availability_revision_positive CHECK (revision >= 1),
	CONSTRAINT fk_availability_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION
);

CREATE INDEX ix_availability_user_weekday ON lockin.availability (user_id, weekday, start_minute);

CREATE TABLE lockin.commitments (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	kind TEXT NOT NULL,
	title TEXT NOT NULL,
	starts_at TIMESTAMP WITH TIME ZONE NOT NULL,
	ends_at TIMESTAMP WITH TIME ZONE NOT NULL,
	is_fixed BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	CONSTRAINT pk_commitments PRIMARY KEY (id),
	CONSTRAINT ck_commitments_kind_valid CHECK (kind IN ('class','exam','rest','personal','deadline')),
	CONSTRAINT ck_commitments_span_valid CHECK ((kind NOT IN ('class','exam','rest') OR is_fixed) AND (kind<>'deadline' OR (NOT is_fixed AND starts_at=ends_at)) AND (kind='deadline' OR (starts_at<ends_at AND ends_at-starts_at<=interval '14 days'))),
	CONSTRAINT ck_commitments_values_bounded CHECK (isfinite(starts_at) AND isfinite(ends_at) AND char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'),
	CONSTRAINT fk_commitments_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION
);

CREATE INDEX ix_commitments_user_starts ON lockin.commitments (user_id, starts_at);

CREATE TABLE lockin.plan_versions (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	enrollment_id UUID NOT NULL,
	graph_id UUID NOT NULL,
	model_id UUID,
	prior_plan_id UUID,
	version INTEGER NOT NULL,
	state TEXT NOT NULL,
	reason TEXT NOT NULL,
	input_hash TEXT NOT NULL,
	unscheduled_skill_ids UUID[] DEFAULT '{}' NOT NULL,
	backlog_reasons JSONB NOT NULL,
	horizon_start TIMESTAMP WITH TIME ZONE NOT NULL,
	horizon_end TIMESTAMP WITH TIME ZONE NOT NULL,
	timezone TEXT NOT NULL,
	scheduler_config JSONB NOT NULL,
	scheduler_config_fingerprint TEXT NOT NULL,
	inputs JSONB NOT NULL,
	task_count INTEGER NOT NULL,
	command_id UUID NOT NULL,
	command_fingerprint TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	activated_at TIMESTAMP WITH TIME ZONE,
	superseded_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_plan_versions PRIMARY KEY (id),
	CONSTRAINT uq_plan_versions_user_version UNIQUE (user_id, version),
	CONSTRAINT uq_plan_versions_command UNIQUE (user_id, command_id),
	CONSTRAINT ck_plan_versions_state_valid CHECK (state IN ('draft','active','superseded')),
	CONSTRAINT ck_plan_versions_version_positive CHECK (version >= 1),
	CONSTRAINT ck_plan_versions_lifecycle_times CHECK ((state='draft' AND activated_at IS NULL AND superseded_at IS NULL) OR (state='active' AND activated_at IS NOT NULL AND superseded_at IS NULL) OR (state='superseded' AND activated_at IS NOT NULL AND superseded_at>=activated_at)),
	CONSTRAINT ck_plan_versions_hashes_valid CHECK (input_hash ~ '^[0-9a-f]{64}$' AND scheduler_config_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_plan_versions_documents_bounded CHECK (jsonb_typeof(inputs)='object' AND octet_length(inputs::text)<=1048576 AND jsonb_typeof(scheduler_config)='object' AND octet_length(scheduler_config::text)<=8192 AND jsonb_typeof(backlog_reasons)='object' AND octet_length(backlog_reasons::text)<=262144),
	CONSTRAINT ck_plan_versions_counts_bounded CHECK (task_count BETWEEN 0 AND 896 AND cardinality(unscheduled_skill_ids)<=512 AND array_position(unscheduled_skill_ids,NULL) IS NULL),
	CONSTRAINT ck_plan_versions_horizon_valid CHECK (horizon_end>horizon_start AND horizon_end-horizon_start BETWEEN interval '7 days' AND interval '28 days' AND mod(extract(epoch FROM horizon_start),900)=0),
	CONSTRAINT ck_plan_versions_text_bounded CHECK (char_length(reason) BETWEEN 1 AND 200 AND char_length(timezone) BETWEEN 1 AND 100),
	CONSTRAINT fk_plan_versions_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_plan_versions_enrollment_id_enrollments FOREIGN KEY(enrollment_id) REFERENCES lockin.enrollments (id) ON DELETE NO ACTION,
	CONSTRAINT fk_plan_versions_graph_id_graph_versions FOREIGN KEY(graph_id) REFERENCES lockin.graph_versions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_plan_versions_model_id_model_versions FOREIGN KEY(model_id) REFERENCES lockin.model_versions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_plan_versions_prior_plan_id_plan_versions FOREIGN KEY(prior_plan_id) REFERENCES lockin.plan_versions (id) ON DELETE NO ACTION
);

CREATE INDEX ix_plan_versions_enrollment_id ON lockin.plan_versions (enrollment_id);

CREATE INDEX ix_plan_versions_graph_id ON lockin.plan_versions (graph_id);

CREATE INDEX ix_plan_versions_model_id ON lockin.plan_versions (model_id);

CREATE INDEX ix_plan_versions_prior_plan_id ON lockin.plan_versions (prior_plan_id);

CREATE UNIQUE INDEX one_active_plan ON lockin.plan_versions (user_id) WHERE state='active';

CREATE TABLE lockin.plan_tasks (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	plan_id UUID NOT NULL,
	user_id UUID NOT NULL,
	skill_id UUID NOT NULL,
	version_id UUID,
	ordinal INTEGER NOT NULL,
	kind TEXT NOT NULL,
	starts_at TIMESTAMP WITH TIME ZONE NOT NULL,
	ends_at TIMESTAMP WITH TIME ZONE NOT NULL,
	duration_minutes SMALLINT NOT NULL,
	state TEXT DEFAULT 'pending' NOT NULL,
	priority NUMERIC(7, 6) NOT NULL,
	reason TEXT NOT NULL,
	provenance JSONB NOT NULL,
	state_changed_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_plan_tasks PRIMARY KEY (id),
	CONSTRAINT uq_plan_tasks_plan_ordinal UNIQUE (plan_id, ordinal),
	CONSTRAINT ck_plan_tasks_kind_valid CHECK (kind IN ('revision','diagnostic','lesson','assessment')),
	CONSTRAINT ck_plan_tasks_state_valid CHECK (state IN ('pending','done','skipped')),
	CONSTRAINT ck_plan_tasks_interval_aligned CHECK (starts_at<ends_at AND mod(extract(epoch FROM starts_at),900)=0 AND mod(extract(epoch FROM ends_at),900)=0),
	CONSTRAINT ck_plan_tasks_duration_valid CHECK (duration_minutes BETWEEN 15 AND 45 AND mod(duration_minutes,15)=0 AND ends_at-starts_at=make_interval(mins=>duration_minutes)),
	CONSTRAINT ck_plan_tasks_content_binding CHECK ((kind='revision')=(version_id IS NULL)),
	CONSTRAINT ck_plan_tasks_values_bounded CHECK (ordinal BETWEEN 1 AND 896 AND priority BETWEEN 0 AND 1),
	CONSTRAINT ck_plan_tasks_state_time CHECK ((state='pending')=(state_changed_at IS NULL)),
	CONSTRAINT ck_plan_tasks_text_bounded CHECK (char_length(reason) BETWEEN 1 AND 100 AND jsonb_typeof(provenance)='object' AND octet_length(provenance::text)<=8192),
	CONSTRAINT fk_plan_tasks_plan_id_plan_versions FOREIGN KEY(plan_id) REFERENCES lockin.plan_versions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_plan_tasks_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_plan_tasks_skill_id_skills FOREIGN KEY(skill_id) REFERENCES lockin.skills (id) ON DELETE NO ACTION,
	CONSTRAINT fk_plan_tasks_version_id_content_versions FOREIGN KEY(version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION
);

CREATE INDEX ix_plan_tasks_plan_starts ON lockin.plan_tasks (plan_id, starts_at);

CREATE INDEX ix_plan_tasks_skill_id ON lockin.plan_tasks (skill_id);

CREATE INDEX ix_plan_tasks_user_pending ON lockin.plan_tasks (user_id, starts_at) WHERE state='pending';

CREATE INDEX ix_plan_tasks_version_id ON lockin.plan_tasks (version_id);
"""

GUARDS_SQL = r"""
CREATE FUNCTION lockin.planning_hash(j jsonb) RETURNS text
LANGUAGE sql IMMUTABLE STRICT SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT encode(sha256(convert_to(lockin.mastery_canonical(j),'UTF8')),'hex')
$$;

CREATE FUNCTION lockin.guard_availability() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF TG_OP='UPDATE' THEN
  RAISE EXCEPTION 'availability immutable' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER availability_guard BEFORE UPDATE ON lockin.availability FOR EACH ROW EXECUTE FUNCTION lockin.guard_availability();

-- Structural consistency at COMMIT. Completeness of the intended set is a service check:
-- matching revisions cannot prove that every intended window was inserted.
CREATE FUNCTION lockin.check_availability() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE u uuid:=coalesce(NEW.user_id,OLD.user_id);
BEGIN
 IF EXISTS(SELECT 1 FROM (SELECT weekday,start_minute,lag(end_minute) OVER (PARTITION BY weekday ORDER BY start_minute,end_minute) prev_end
     FROM lockin.availability WHERE user_id=u) w WHERE w.prev_end>w.start_minute) THEN
  RAISE EXCEPTION 'availability overlap' USING ERRCODE='23514';
 END IF;
 IF EXISTS(SELECT 1 FROM lockin.availability a WHERE a.user_id=u AND a.revision IS DISTINCT FROM
     (SELECT p.availability_revision FROM lockin.profiles p WHERE p.user_id=u)) THEN
  RAISE EXCEPTION 'availability set incomplete' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER availability_consistent AFTER INSERT OR DELETE ON lockin.availability
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION lockin.check_availability();

CREATE FUNCTION lockin.guard_commitment() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 RAISE EXCEPTION 'commitment immutable' USING ERRCODE='23514';
END $$;
CREATE TRIGGER commitment_guard BEFORE UPDATE ON lockin.commitments FOR EACH ROW EXECUTE FUNCTION lockin.guard_commitment();

CREATE FUNCTION lockin.guard_plan_version() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE e lockin.enrollments; n int;
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN
  RAISE EXCEPTION 'plan immutable' USING ERRCODE='23514';
 END IF;
 IF TG_OP='UPDATE' THEN
  IF (to_jsonb(NEW)-ARRAY['state','activated_at','superseded_at']) IS DISTINCT FROM
     (to_jsonb(OLD)-ARRAY['state','activated_at','superseded_at']) THEN
   RAISE EXCEPTION 'plan immutable' USING ERRCODE='23514';
  END IF;
  IF NOT ((OLD.state='draft' AND NEW.state='active' AND NEW.superseded_at IS NULL)
       OR (OLD.state='active' AND NEW.state='superseded' AND NEW.activated_at=OLD.activated_at)) THEN
   RAISE EXCEPTION 'plan transition invalid' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
 END IF;
 SELECT * INTO e FROM lockin.enrollments WHERE id=NEW.enrollment_id;
 IF (e.user_id=NEW.user_id AND e.graph_version_id=NEW.graph_id) IS NOT TRUE
   OR (NEW.prior_plan_id IS NOT NULL AND NOT EXISTS(
       SELECT 1 FROM lockin.plan_versions p WHERE p.id=NEW.prior_plan_id AND p.user_id=NEW.user_id)) THEN
  RAISE EXCEPTION 'plan ownership invalid' USING ERRCODE='23514';
 END IF;
 IF NEW.version IS DISTINCT FROM coalesce((SELECT max(version) FROM lockin.plan_versions WHERE user_id=NEW.user_id),0)+1 THEN
  RAISE EXCEPTION 'plan version invalid' USING ERRCODE='23514';
 END IF;
 n:=cardinality(NEW.unscheduled_skill_ids);
 IF (SELECT count(DISTINCT x) FROM unnest(NEW.unscheduled_skill_ids) x)<>n
   OR EXISTS(SELECT 1 FROM unnest(NEW.unscheduled_skill_ids) x WHERE NOT EXISTS(SELECT 1 FROM lockin.skills s WHERE s.id=x)
       OR NOT (EXISTS(SELECT 1 FROM lockin.role_requirements r WHERE r.role_version_id=e.role_version_id AND r.skill_id=x)
            OR EXISTS(SELECT 1 FROM lockin.skill_edges g WHERE g.graph_id=NEW.graph_id AND (g.skill_id=x OR g.prerequisite_id=x))))
   OR coalesce((SELECT array_agg(k ORDER BY k) FROM jsonb_object_keys(NEW.backlog_reasons) k),'{}')
      IS DISTINCT FROM coalesce((SELECT array_agg(x::text ORDER BY x::text) FROM unnest(NEW.unscheduled_skill_ids) x),'{}')
   OR EXISTS(SELECT 1 FROM jsonb_each(NEW.backlog_reasons) b WHERE jsonb_typeof(b.value)<>'object'
       OR b.value->>'reason' NOT IN ('prerequisite_unmet','no_published_content','capacity_exhausted','horizon_exhausted')
       OR jsonb_typeof(b.value->'remaining') IS DISTINCT FROM 'array'
       OR jsonb_typeof(b.value->'scheduled') IS DISTINCT FROM 'array'
       OR (SELECT count(*) FROM jsonb_object_keys(b.value))<>3
       OR jsonb_array_length(CASE WHEN jsonb_typeof(b.value->'remaining')='array' THEN b.value->'remaining' ELSE '[]' END)=0
       OR EXISTS(SELECT 1 FROM jsonb_array_elements(
            CASE WHEN jsonb_typeof(b.value->'remaining')='array' AND jsonb_typeof(b.value->'scheduled')='array'
                 THEN (b.value->'remaining')||(b.value->'scheduled') ELSE '[]' END) w
          WHERE jsonb_typeof(w) IS DISTINCT FROM 'string'
             OR w#>>'{}' NOT IN ('revision','diagnostic','lesson','assessment'))) THEN
  RAISE EXCEPTION 'plan backlog invalid' USING ERRCODE='23514';
 END IF;
 IF NEW.input_hash IS DISTINCT FROM lockin.planning_hash(NEW.inputs)
   OR NEW.scheduler_config_fingerprint IS DISTINCT FROM lockin.planning_hash(NEW.scheduler_config)
   OR NEW.inputs->'scheduler' IS DISTINCT FROM to_jsonb(NEW.scheduler_config_fingerprint)
   OR NEW.inputs->'horizon' IS DISTINCT FROM jsonb_build_array(lockin.revision_stamp(NEW.horizon_start),lockin.revision_stamp(NEW.horizon_end))
   OR NEW.inputs->>'timezone' IS DISTINCT FROM NEW.timezone THEN
  RAISE EXCEPTION 'plan input hash invalid' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER plan_version_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.plan_versions FOR EACH ROW EXECUTE FUNCTION lockin.guard_plan_version();
CREATE TRIGGER plan_version_truncate BEFORE TRUNCATE ON lockin.plan_versions FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_plan_version();

CREATE FUNCTION lockin.guard_plan_task() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE p lockin.plan_versions; item text; vstate text;
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN
  RAISE EXCEPTION 'plan task immutable' USING ERRCODE='23514';
 END IF;
 SELECT * INTO p FROM lockin.plan_versions WHERE id=NEW.plan_id;
 IF TG_OP='UPDATE' THEN
  IF (to_jsonb(NEW)-ARRAY['state','state_changed_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','state_changed_at']) THEN
   RAISE EXCEPTION 'plan task immutable' USING ERRCODE='23514';
  END IF;
  IF NOT (OLD.state='pending' AND NEW.state IN ('done','skipped') AND p.state='active') THEN
   RAISE EXCEPTION 'plan task transition invalid' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
 END IF;
 -- Unique (plan_id, ordinal) with ordinal <= task_count: a sealed plan has no free ordinal.
 IF p.id IS NULL OR p.state<>'draft' OR NEW.user_id IS DISTINCT FROM p.user_id OR NEW.ordinal>p.task_count
   OR NEW.state<>'pending' OR NEW.starts_at<p.horizon_start OR NEW.ends_at>p.horizon_end
   OR NEW.provenance->>'graph_id' IS DISTINCT FROM p.graph_id::text THEN
  RAISE EXCEPTION 'plan task invalid' USING ERRCODE='23514';
 END IF;
 IF NEW.kind<>'revision' THEN
  SELECT i.kind,v.state INTO item,vstate FROM lockin.content_versions v JOIN lockin.content_items i ON i.id=v.item_id WHERE v.id=NEW.version_id;
  IF vstate IS DISTINCT FROM 'published' OR item IS DISTINCT FROM (CASE WHEN NEW.kind='lesson' THEN 'lesson' ELSE 'quiz' END)
    OR NOT EXISTS(SELECT 1 FROM lockin.content_skills cs WHERE cs.content_version_id=NEW.version_id AND cs.skill_id=NEW.skill_id) THEN
   RAISE EXCEPTION 'plan task invalid' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER plan_task_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.plan_tasks FOR EACH ROW EXECUTE FUNCTION lockin.guard_plan_task();
CREATE TRIGGER plan_task_truncate BEFORE TRUNCATE ON lockin.plan_tasks FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_plan_task();

-- Structural plan invariants once per new plan, at COMMIT.
CREATE FUNCTION lockin.check_plan() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF (SELECT count(*) FROM lockin.plan_tasks t WHERE t.plan_id=NEW.id)<>NEW.task_count THEN
  RAISE EXCEPTION 'plan tasks incomplete' USING ERRCODE='23514';
 END IF;
 IF EXISTS(SELECT 1 FROM (SELECT starts_at,lag(ends_at) OVER (ORDER BY starts_at,ordinal) prev_end
     FROM lockin.plan_tasks WHERE plan_id=NEW.id) t WHERE t.prev_end>t.starts_at) THEN
  RAISE EXCEPTION 'plan task overlap' USING ERRCODE='23514';
 END IF;
 IF EXISTS(SELECT 1 FROM lockin.plan_tasks t, jsonb_array_elements(NEW.inputs->'commitments') c
     WHERE t.plan_id=NEW.id AND (c->>'kind' IN ('class','exam','rest') OR (c->>'kind'='personal' AND (c->>'is_fixed')::boolean))
       AND t.starts_at<(c->>'ends_at')::timestamptz AND (c->>'starts_at')::timestamptz<t.ends_at) THEN
  RAISE EXCEPTION 'plan task blocked' USING ERRCODE='23514';
 END IF;
 IF EXISTS(SELECT 1 FROM lockin.plan_tasks a JOIN lockin.plan_tasks l ON l.plan_id=a.plan_id AND l.skill_id=a.skill_id AND l.kind='lesson'
     WHERE a.plan_id=NEW.id AND a.kind='assessment' AND l.ends_at>a.starts_at)
   OR EXISTS(SELECT 1 FROM lockin.plan_tasks a WHERE a.plan_id=NEW.id AND a.kind='assessment'
     AND NOT EXISTS(SELECT 1 FROM lockin.plan_tasks l WHERE l.plan_id=a.plan_id AND l.skill_id=a.skill_id AND l.kind='lesson'))
   OR EXISTS(SELECT 1 FROM lockin.skill_edges g
     JOIN lockin.plan_tasks c ON c.plan_id=NEW.id AND c.skill_id=g.skill_id AND c.kind IN ('lesson','assessment')
     JOIN lockin.plan_tasks p ON p.plan_id=NEW.id AND p.skill_id=g.prerequisite_id AND p.kind IN ('lesson','assessment')
     WHERE g.graph_id=NEW.graph_id AND p.ends_at>c.starts_at) THEN
  RAISE EXCEPTION 'plan prerequisite order invalid' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER plan_complete AFTER INSERT ON lockin.plan_versions
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION lockin.check_plan();

ALTER TABLE lockin.availability ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.commitments ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.plan_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.plan_tasks ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.availability,lockin.commitments,lockin.plan_versions,lockin.plan_tasks FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.planning_hash(jsonb),lockin.guard_availability(),lockin.check_availability(),lockin.guard_commitment(),
 lockin.guard_plan_version(),lockin.guard_plan_task(),lockin.check_plan() FROM PUBLIC,lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    # Never drops the shared vector extension; drops only this slice's objects.
    op.execute("""
DROP TRIGGER plan_complete ON lockin.plan_versions;
DROP TABLE lockin.plan_tasks;
DROP TABLE lockin.plan_versions;
DROP TABLE lockin.commitments;
DROP TABLE lockin.availability;
DROP FUNCTION lockin.check_plan();
DROP FUNCTION lockin.guard_plan_task();
DROP FUNCTION lockin.guard_plan_version();
DROP FUNCTION lockin.guard_commitment();
DROP FUNCTION lockin.check_availability();
DROP FUNCTION lockin.guard_availability();
DROP FUNCTION lockin.planning_hash(jsonb);
""")
