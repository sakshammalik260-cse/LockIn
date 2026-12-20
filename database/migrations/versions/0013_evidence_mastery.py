"""FR-09/13/19: approved authoritative evidence and synthetic mastery."""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""
CREATE TABLE lockin.model_versions (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	family TEXT NOT NULL,
	version TEXT NOT NULL,
	config JSONB NOT NULL,
	config_fingerprint TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	CONSTRAINT pk_model_versions PRIMARY KEY (id),
	CONSTRAINT uq_model_versions_family UNIQUE (family, version),
	CONSTRAINT ck_model_versions_family_allowed CHECK (family='bkt'),
	CONSTRAINT ck_model_versions_version_bounded CHECK (version ~ '^[a-z0-9][a-z0-9._-]{0,99}$'),
	CONSTRAINT ck_model_versions_fingerprint_valid CHECK (config_fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_model_versions_config_bounded CHECK (jsonb_typeof(config)='object' AND octet_length(config::text)<=8192)
);


CREATE TABLE lockin.evidence_events (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	skill_id UUID NOT NULL,
	attempt_id UUID NOT NULL,
	source_type TEXT DEFAULT 'assessment' NOT NULL,
	source_id UUID NOT NULL,
	item_id UUID NOT NULL,
	content_version_id UUID NOT NULL,
	question_id TEXT DEFAULT 'main' NOT NULL,
	correct BOOLEAN NOT NULL,
	independent BOOLEAN NOT NULL,
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
	recorded_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	event_seq BIGINT GENERATED ALWAYS AS IDENTITY,
	evidence_schema_version SMALLINT DEFAULT 1 NOT NULL,
	provenance JSONB NOT NULL,
	CONSTRAINT pk_evidence_events PRIMARY KEY (id),
	CONSTRAINT fk_evidence_events_attempt_owner FOREIGN KEY(attempt_id, user_id, content_version_id) REFERENCES lockin.attempts (id, user_id, version_id) ON DELETE NO ACTION,
	CONSTRAINT uq_evidence_events_user_id UNIQUE (user_id, skill_id, source_type, source_id),
	CONSTRAINT uq_evidence_events_event_seq UNIQUE (event_seq),
	CONSTRAINT ck_evidence_events_assessment_source CHECK (source_type='assessment' AND source_id=attempt_id),
	CONSTRAINT ck_evidence_events_schema_version CHECK (question_id='main' AND evidence_schema_version=1),
	CONSTRAINT ck_evidence_events_sequence_positive CHECK (event_seq>0),
	CONSTRAINT ck_evidence_events_provenance_bounded CHECK (jsonb_typeof(provenance)='object' AND octet_length(provenance::text)<=16384),
	CONSTRAINT fk_evidence_events_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_evidence_events_skill_id_skills FOREIGN KEY(skill_id) REFERENCES lockin.skills (id) ON DELETE NO ACTION,
	CONSTRAINT fk_evidence_events_attempt_id_attempts FOREIGN KEY(attempt_id) REFERENCES lockin.attempts (id) ON DELETE NO ACTION,
	CONSTRAINT fk_evidence_events_item_id_content_items FOREIGN KEY(item_id) REFERENCES lockin.content_items (id) ON DELETE NO ACTION,
	CONSTRAINT fk_evidence_events_content_version_id_content_versions FOREIGN KEY(content_version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION
);
CREATE INDEX evidence_replay ON lockin.evidence_events (user_id, skill_id, occurred_at, event_seq);
CREATE INDEX ix_evidence_events_attempt_id ON lockin.evidence_events (attempt_id);
CREATE INDEX ix_evidence_events_content_version_id ON lockin.evidence_events (content_version_id);
CREATE INDEX ix_evidence_events_item_id ON lockin.evidence_events (item_id);
CREATE INDEX ix_evidence_events_skill_id ON lockin.evidence_events (skill_id);
CREATE UNIQUE INDEX one_independent_item ON lockin.evidence_events (user_id, skill_id, item_id) WHERE independent;

CREATE TABLE lockin.skill_estimates (
	user_id UUID NOT NULL,
	skill_id UUID NOT NULL,
	model_id UUID NOT NULL,
	probability NUMERIC(19, 18),
	evidence_count INTEGER DEFAULT 0 NOT NULL,
	distinct_items INTEGER DEFAULT 0 NOT NULL,
	last_event_seq BIGINT DEFAULT 0 NOT NULL,
	last_evidence_id UUID,
	last_evidence_at TIMESTAMP WITH TIME ZONE,
	evidence_fingerprint TEXT NOT NULL,
	revision BIGINT DEFAULT 1 NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	CONSTRAINT pk_skill_estimates PRIMARY KEY (user_id, skill_id, model_id),
	CONSTRAINT ck_skill_estimates_probability_bounded CHECK (probability IS NULL OR (probability>=0 AND probability<=1)),
	CONSTRAINT ck_skill_estimates_counts_bounded CHECK (evidence_count>=0 AND distinct_items>=0 AND distinct_items<=evidence_count),
	CONSTRAINT ck_skill_estimates_revision_positive CHECK (revision>=1 AND last_event_seq>=0),
	CONSTRAINT ck_skill_estimates_fingerprint_valid CHECK (evidence_fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_skill_estimates_checkpoint_consistent CHECK ((evidence_count=0 AND probability IS NULL AND distinct_items=0 AND last_event_seq=0 AND last_evidence_id IS NULL AND last_evidence_at IS NULL) OR (evidence_count>0 AND probability IS NOT NULL AND last_event_seq>0 AND last_evidence_id IS NOT NULL AND last_evidence_at IS NOT NULL)),
	CONSTRAINT fk_skill_estimates_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_skill_estimates_skill_id_skills FOREIGN KEY(skill_id) REFERENCES lockin.skills (id) ON DELETE NO ACTION,
	CONSTRAINT fk_skill_estimates_model_id_model_versions FOREIGN KEY(model_id) REFERENCES lockin.model_versions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_skill_estimates_last_evidence_id_evidence_events FOREIGN KEY(last_evidence_id) REFERENCES lockin.evidence_events (id) ON DELETE NO ACTION
);
CREATE INDEX ix_skill_estimates_model_id ON lockin.skill_estimates (model_id);
CREATE INDEX ix_skill_estimates_skill_id ON lockin.skill_estimates (skill_id);
"""

GUARDS_SQL = r"""
-- Config/token alphabets are ASCII. Numeric JSON metadata is normalized to integers.
CREATE FUNCTION lockin.mastery_canonical(j jsonb) RETURNS text
LANGUAGE plpgsql IMMUTABLE STRICT SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE answer text;
BEGIN
 CASE jsonb_typeof(j)
 WHEN 'object' THEN
   SELECT '{'||coalesce(string_agg(to_jsonb(key)::text||':'||lockin.mastery_canonical(value),',' ORDER BY key COLLATE "C"),'')||'}' INTO answer FROM jsonb_each(j);
 WHEN 'array' THEN
   SELECT '['||coalesce(string_agg(lockin.mastery_canonical(value),',' ORDER BY ord),'')||']' INTO answer FROM jsonb_array_elements(j) WITH ORDINALITY a(value,ord);
 WHEN 'number' THEN answer:=trim_scale((j#>>'{}')::numeric)::text;
 ELSE answer:=j::text;
 END CASE;
 RETURN answer;
END $$;

CREATE FUNCTION lockin.guard_mastery_model() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE p jsonb; v text; expected jsonb;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'model history immutable' USING ERRCODE='23514'; END IF;
 p:=NEW.config->'parameters';
 IF jsonb_typeof(p) IS DISTINCT FROM 'object' OR (SELECT count(*) FROM jsonb_object_keys(p))<>4 THEN
   RAISE EXCEPTION 'model parameters invalid' USING ERRCODE='23514';
 END IF;
 FOREACH v IN ARRAY ARRAY['initial_mastery','transition','guess','slip'] LOOP
   IF jsonb_typeof(p->v) IS DISTINCT FROM 'string' OR (p->>v) !~ '^(0|1|0\.[0-9]{0,17}[1-9])$' THEN
     RAISE EXCEPTION 'model probability invalid' USING ERRCODE='23514';
   END IF;
 END LOOP;
 expected:=jsonb_build_object('algorithm_id','bkt','implementation_version','bkt-decimal-v1','parameter_schema_version',1,
   'parameters',p,'numeric_policy',jsonb_build_object('precision',50,'rounding','ROUND_HALF_EVEN','probability_scale',18),
   'attribution_policy_version','single-skill-main-v1','eligibility_policy_version','independent-stable-item-v1',
   'lifecycle_state','synthetic','provenance','explicit-synthetic-configuration');
 IF NEW.config IS DISTINCT FROM expected OR NEW.config_fingerprint IS DISTINCT FROM
   encode(sha256(convert_to(lockin.mastery_canonical(expected),'UTF8')),'hex') THEN
   RAISE EXCEPTION 'model configuration invalid' USING ERRCODE='23514';
 END IF;
 NEW.config:=expected; NEW.created_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE TRIGGER mastery_model_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.model_versions FOR EACH ROW EXECUTE FUNCTION lockin.guard_mastery_model();
CREATE TRIGGER mastery_model_truncate BEFORE TRUNCATE ON lockin.model_versions FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_mastery_model();

CREATE FUNCTION lockin.guard_mastery_evidence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE a lockin.attempts; v lockin.content_versions; q jsonb; objectives jsonb; mapped uuid[]; observed uuid[]; expected jsonb;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'evidence history immutable' USING ERRCODE='23514'; END IF;
 PERFORM 1 FROM lockin.app_users WHERE id=NEW.user_id FOR NO KEY UPDATE;
 IF NOT EXISTS(SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id WHERE u.id=NEW.user_id AND u.status='active' AND r.role='student') THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514';
 END IF;
 SELECT * INTO a FROM lockin.attempts WHERE id=NEW.attempt_id AND user_id=NEW.user_id AND version_id=NEW.content_version_id FOR UPDATE;
 SELECT * INTO v FROM lockin.content_versions WHERE id=NEW.content_version_id;
 IF a.id IS NULL OR a.status<>'graded' OR a.scoring_algorithm_version<>'deterministic-v1' OR a.max_points<=0
   OR v.item_id IS DISTINCT FROM NEW.item_id OR NOT coalesce(lockin.learning_content_eligible(v.id),false)
   OR (SELECT kind FROM lockin.content_items WHERE id=v.item_id) IS DISTINCT FROM 'quiz'
   OR a.content_fingerprint IS DISTINCT FROM lockin.content_fingerprint(v.id)
   OR a.content_review_revision IS DISTINCT FROM v.review_revision
   OR NEW.occurred_at IS DISTINCT FROM a.graded_at OR NEW.independent IS DISTINCT FROM a.independent THEN
   RAISE EXCEPTION 'assessment source invalid' USING ERRCODE='23514';
 END IF;
 q:=a.grading_result->'question_outcomes'->0;
 SELECT array_agg(skill_id ORDER BY skill_id) INTO mapped FROM lockin.content_skills WHERE content_version_id=v.id;
 SELECT array_agg(DISTINCT sid::uuid ORDER BY sid::uuid) INTO observed FROM jsonb_array_elements(v.body->'objectives') o,
   jsonb_array_elements_text(o->'skill_ids') x(sid);
 SELECT jsonb_agg(code ORDER BY code COLLATE "C") INTO objectives FROM
   (SELECT o->>'code' code FROM jsonb_array_elements(v.body->'objectives') o) z;
 IF jsonb_array_length(a.grading_result->'question_outcomes')<>1 OR q->>'question_id'<>'main'
   OR q->'is_correct' IS DISTINCT FROM to_jsonb(NEW.correct)
   OR mapped IS DISTINCT FROM ARRAY[NEW.skill_id] OR observed IS DISTINCT FROM mapped OR objectives IS NULL
   OR a.grading_result->'skill_ids' IS DISTINCT FROM to_jsonb(ARRAY[NEW.skill_id::text])
   OR (SELECT jsonb_agg(code ORDER BY code COLLATE "C") FROM jsonb_array_elements_text(a.grading_result->'objective_codes') x(code)) IS DISTINCT FROM objectives
   OR (q->>'earned_points')::numeric IS DISTINCT FROM a.earned_points OR (q->>'max_points')::numeric IS DISTINCT FROM a.max_points THEN
   RAISE EXCEPTION 'assessment attribution invalid' USING ERRCODE='23514';
 END IF;
 expected:=jsonb_build_object('schema_version',1,'content_fingerprint',a.content_fingerprint,'content_review_revision',a.content_review_revision,
   'objective_codes',objectives,'scoring_algorithm_version',a.scoring_algorithm_version,
   'grading_provenance',a.scoring_algorithm_version||':'||a.content_fingerprint,
   'earned_points',to_char(a.earned_points,'FM999999990.000000'),'max_points',to_char(a.max_points,'FM999999990.000000'),
   'assessment_mode',a.mode,'hints_used',a.hints_used,'attribution_policy_version','single-skill-main-v1',
   'eligibility_policy_version','independent-stable-item-v1');
 IF NEW.provenance IS DISTINCT FROM expected THEN RAISE EXCEPTION 'assessment provenance invalid' USING ERRCODE='23514'; END IF;
 IF (SELECT count(*) FROM (SELECT 1 FROM lockin.evidence_events WHERE user_id=NEW.user_id AND skill_id=NEW.skill_id LIMIT 1001) bounded)>=1000 THEN
   RAISE EXCEPTION 'evidence resource bound' USING ERRCODE='23514';
 END IF;
 NEW.recorded_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE TRIGGER mastery_evidence_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.evidence_events FOR EACH ROW EXECUTE FUNCTION lockin.guard_mastery_evidence();
CREATE TRIGGER mastery_evidence_truncate BEFORE TRUNCATE ON lockin.evidence_events FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_mastery_evidence();

CREATE FUNCTION lockin.mastery_evidence_token(e lockin.evidence_events) RETURNS jsonb
LANGUAGE sql STABLE STRICT SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT jsonb_build_object('id',(e).id::text,'correct',(e).correct,'event_seq',(e).event_seq,
 'occurred_at',to_char((e).occurred_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US')||'+00:00','provenance',(e).provenance)
$$;
CREATE FUNCTION lockin.guard_skill_estimate() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE n integer; d integer; total integer; tail lockin.evidence_events; tokens jsonb; fp text;
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN RAISE EXCEPTION 'estimate deletion unavailable' USING ERRCODE='23514'; END IF;
 PERFORM 1 FROM lockin.app_users WHERE id=NEW.user_id FOR NO KEY UPDATE;
 IF NOT EXISTS(SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id WHERE u.id=NEW.user_id AND u.status='active' AND r.role='student') THEN
   RAISE EXCEPTION 'student ineligible' USING ERRCODE='23514';
 END IF;
 IF TG_OP='UPDATE' AND ((NEW.user_id,NEW.skill_id,NEW.model_id) IS DISTINCT FROM (OLD.user_id,OLD.skill_id,OLD.model_id)
   OR OLD.revision=9223372036854775807 OR NEW.revision<>OLD.revision+1
   OR NEW.evidence_fingerprint=OLD.evidence_fingerprint) THEN
   RAISE EXCEPTION 'estimate revision invalid' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' AND NEW.revision<>1 THEN RAISE EXCEPTION 'estimate revision invalid' USING ERRCODE='23514'; END IF;
 SELECT count(*) INTO total FROM (SELECT 1 FROM lockin.evidence_events WHERE user_id=NEW.user_id AND skill_id=NEW.skill_id LIMIT 1001) bounded;
 IF total>1000 THEN RAISE EXCEPTION 'replay resource bound' USING ERRCODE='23514'; END IF;
 SELECT count(*),count(DISTINCT item_id),coalesce(jsonb_agg(lockin.mastery_evidence_token(e) ORDER BY occurred_at,event_seq),'[]'::jsonb)
 INTO n,d,tokens FROM lockin.evidence_events e WHERE user_id=NEW.user_id AND skill_id=NEW.skill_id AND independent;
 SELECT * INTO tail FROM lockin.evidence_events WHERE user_id=NEW.user_id AND skill_id=NEW.skill_id AND independent ORDER BY occurred_at DESC,event_seq DESC LIMIT 1;
 fp:=encode(sha256(convert_to(lockin.mastery_canonical(tokens),'UTF8')),'hex');
 IF NEW.evidence_count<>n OR NEW.distinct_items<>d OR NEW.evidence_fingerprint<>fp
   OR NEW.last_evidence_id IS DISTINCT FROM tail.id OR NEW.last_evidence_at IS DISTINCT FROM tail.occurred_at
   OR NEW.last_event_seq<>coalesce(tail.event_seq,0) THEN
   RAISE EXCEPTION 'estimate checkpoint invalid' USING ERRCODE='23514';
 END IF;
 NEW.updated_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE TRIGGER skill_estimate_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.skill_estimates FOR EACH ROW EXECUTE FUNCTION lockin.guard_skill_estimate();
CREATE TRIGGER skill_estimate_truncate BEFORE TRUNCATE ON lockin.skill_estimates FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_skill_estimate();

ALTER TABLE lockin.model_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.evidence_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.skill_estimates ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.model_versions,lockin.evidence_events,lockin.skill_estimates FROM PUBLIC,lockin_app;
REVOKE ALL ON SEQUENCE lockin.evidence_events_event_seq_seq FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.mastery_canonical(jsonb),lockin.guard_mastery_model(),lockin.guard_mastery_evidence(),
 lockin.mastery_evidence_token(lockin.evidence_events),lockin.guard_skill_estimate() FROM PUBLIC,lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    op.execute("""
DROP TABLE lockin.skill_estimates;
DROP FUNCTION lockin.guard_skill_estimate();
DROP FUNCTION lockin.mastery_evidence_token(lockin.evidence_events);
DROP TABLE lockin.evidence_events;
DROP TABLE lockin.model_versions;
DROP FUNCTION lockin.guard_mastery_evidence();
DROP FUNCTION lockin.guard_mastery_model();
DROP FUNCTION lockin.mastery_canonical(jsonb);
""")
