"""FR-14/15: approved revision history and factual reports; no runtime activation."""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""
CREATE TABLE lockin.revision_states (
	user_id UUID NOT NULL,
	skill_id UUID NOT NULL,
	due_at TIMESTAMP WITH TIME ZONE NOT NULL,
	interval_days INTEGER NOT NULL,
	last_event_id UUID NOT NULL,
	algorithm_version TEXT NOT NULL,
	configuration_schema_version SMALLINT NOT NULL,
	configuration JSONB NOT NULL,
	configuration_fingerprint TEXT NOT NULL,
	revision BIGINT NOT NULL,
	initialized_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	last_review_at TIMESTAMP WITH TIME ZONE,
	review_count BIGINT NOT NULL,
	successful_reviews BIGINT NOT NULL,
	unsuccessful_reviews BIGINT NOT NULL,
	CONSTRAINT pk_revision_states PRIMARY KEY (user_id, skill_id),
	CONSTRAINT ck_revision_states_interval_bounded CHECK (interval_days BETWEEN 1 AND 30),
	CONSTRAINT ck_revision_states_revision_bounded CHECK (revision BETWEEN 1 AND 1000),
	CONSTRAINT ck_revision_states_counts_consistent CHECK (review_count>=0 AND successful_reviews>=0 AND unsuccessful_reviews>=0 AND review_count=successful_reviews+unsuccessful_reviews AND (last_review_at IS NULL)=(review_count=0)),
	CONSTRAINT ck_revision_states_algorithm_allowed CHECK (configuration_schema_version=1 AND algorithm_version='revision-doubling-v1'),
	CONSTRAINT ck_revision_states_config_bounded CHECK (jsonb_typeof(configuration)='object' AND octet_length(configuration::text)<=8192 AND configuration_fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT fk_revision_states_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_revision_states_skill_id_skills FOREIGN KEY(skill_id) REFERENCES lockin.skills (id) ON DELETE NO ACTION,
	CONSTRAINT fk_revision_states_last_event_id_evidence_events FOREIGN KEY(last_event_id) REFERENCES lockin.evidence_events (id) ON DELETE NO ACTION
);

CREATE INDEX ix_revision_states_last_event_id ON lockin.revision_states (last_event_id);

CREATE INDEX ix_revision_states_skill_id ON lockin.revision_states (skill_id);

CREATE INDEX revision_due ON lockin.revision_states (user_id, due_at, skill_id);

CREATE TABLE lockin.revision_history (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	skill_id UUID NOT NULL,
	revision BIGINT NOT NULL,
	command_id UUID NOT NULL,
	command_fingerprint TEXT NOT NULL,
	kind TEXT NOT NULL,
	evidence_event_id UUID,
	correct BOOLEAN,
	effective_at TIMESTAMP WITH TIME ZONE NOT NULL,
	recorded_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	algorithm_version TEXT NOT NULL,
	configuration_schema_version SMALLINT NOT NULL,
	configuration JSONB NOT NULL,
	configuration_fingerprint TEXT NOT NULL,
	previous_state JSONB,
	resulting_state JSONB NOT NULL,
	CONSTRAINT pk_revision_history PRIMARY KEY (id),
	CONSTRAINT fk_revision_history_user_id_revision_states FOREIGN KEY(user_id, skill_id) REFERENCES lockin.revision_states (user_id, skill_id) ON DELETE NO ACTION,
	CONSTRAINT uq_revision_history_schedule_revision UNIQUE (user_id, skill_id, revision),
	CONSTRAINT uq_revision_history_command UNIQUE (user_id, command_id),
	CONSTRAINT ck_revision_history_revision_bounded CHECK (revision BETWEEN 1 AND 1000),
	CONSTRAINT ck_revision_history_kind_valid CHECK (kind IN ('initialize','review','reschedule') AND (kind='review')=(correct IS NOT NULL) AND (kind='reschedule')=(evidence_event_id IS NULL) AND (kind='initialize')=(previous_state IS NULL)),
	CONSTRAINT ck_revision_history_algorithm_allowed CHECK (algorithm_version='revision-doubling-v1' AND configuration_schema_version=1),
	CONSTRAINT ck_revision_history_config_bounded CHECK (jsonb_typeof(configuration)='object' AND octet_length(configuration::text)<=8192 AND configuration_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_revision_history_snapshots_bounded CHECK (jsonb_typeof(resulting_state)='object' AND octet_length(resulting_state::text)<=8192 AND (previous_state IS NULL OR (jsonb_typeof(previous_state)='object' AND octet_length(previous_state::text)<=8192))),
	CONSTRAINT fk_revision_history_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_revision_history_skill_id_skills FOREIGN KEY(skill_id) REFERENCES lockin.skills (id) ON DELETE NO ACTION,
	CONSTRAINT fk_revision_history_evidence_event_id_evidence_events FOREIGN KEY(evidence_event_id) REFERENCES lockin.evidence_events (id) ON DELETE NO ACTION
);

CREATE INDEX ix_revision_history_skill_id ON lockin.revision_history (skill_id);

CREATE UNIQUE INDEX revision_consumed_evidence ON lockin.revision_history (evidence_event_id) WHERE evidence_event_id IS NOT NULL;

CREATE INDEX revision_history_time ON lockin.revision_history (user_id, effective_at, id);

CREATE TABLE lockin.weekly_reports (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	week_start DATE NOT NULL,
	model_id UUID,
	revision BIGINT NOT NULL,
	breakdown JSONB NOT NULL,
	score NUMERIC,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	timezone TEXT NOT NULL,
	window_start TIMESTAMP WITH TIME ZONE NOT NULL,
	window_end TIMESTAMP WITH TIME ZONE NOT NULL,
	as_of TIMESTAMP WITH TIME ZONE NOT NULL,
	report_algorithm_version TEXT NOT NULL,
	configuration JSONB NOT NULL,
	configuration_fingerprint TEXT NOT NULL,
	command_id UUID NOT NULL,
	command_fingerprint TEXT NOT NULL,
	CONSTRAINT pk_weekly_reports PRIMARY KEY (id),
	CONSTRAINT uq_weekly_reports_week_revision UNIQUE (user_id, week_start, revision),
	CONSTRAINT uq_weekly_reports_command UNIQUE (user_id, command_id),
	CONSTRAINT ck_weekly_reports_revision_week_valid CHECK (revision>=1 AND extract(isodow FROM week_start)=1),
	CONSTRAINT ck_weekly_reports_facts_only CHECK (score IS NULL AND model_id IS NULL),
	CONSTRAINT ck_weekly_reports_window_valid CHECK (window_start<window_end AND as_of<=created_at AND report_algorithm_version='revision-weekly-facts-v1'),
	CONSTRAINT ck_weekly_reports_timezone_bounded CHECK (char_length(timezone) BETWEEN 1 AND 100),
	CONSTRAINT ck_weekly_reports_config_bounded CHECK (jsonb_typeof(configuration)='object' AND octet_length(configuration::text)<=8192 AND configuration_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_weekly_reports_breakdown_bounded CHECK (jsonb_typeof(breakdown)='object' AND octet_length(breakdown::text)<=1048576),
	CONSTRAINT fk_weekly_reports_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_weekly_reports_model_id_model_versions FOREIGN KEY(model_id) REFERENCES lockin.model_versions (id) ON DELETE NO ACTION
);

CREATE INDEX ix_weekly_reports_model_id ON lockin.weekly_reports (model_id);
"""

GUARDS_SQL = r"""
CREATE FUNCTION lockin.revision_stamp(t timestamptz) RETURNS text
LANGUAGE sql IMMUTABLE STRICT SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT to_char(t AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US')||'+00:00'
$$;
CREATE FUNCTION lockin.revision_configuration() RETURNS jsonb
LANGUAGE sql IMMUTABLE SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT '{"schema_version": 1,"algorithm": "revision-doubling-v1","initial_days": 1,"minimum_days": 1,"maximum_days": 30,"success_multiplier": 2,"eligibility": "accepted-independent-fresh-main-v1","time_policy": "utc-elapsed-reject-early-historical-v1","lifecycle": "synthetic-uncalibrated"}'::jsonb
$$;
CREATE FUNCTION lockin.revision_snapshot(s lockin.revision_states) RETURNS jsonb
LANGUAGE sql STABLE STRICT SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT jsonb_build_object('schema_version',1,'interval_days',s.interval_days,'due_at',lockin.revision_stamp(s.due_at),
 'last_event_id',s.last_event_id::text,'initialized_at',lockin.revision_stamp(s.initialized_at),
 'last_review_at',lockin.revision_stamp(s.last_review_at),'review_count',s.review_count,
 'successful_reviews',s.successful_reviews,'unsuccessful_reviews',s.unsuccessful_reviews,'revision',s.revision)
$$;
CREATE FUNCTION lockin.revision_student(u uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 PERFORM 1 FROM lockin.app_users WHERE id=u FOR NO KEY UPDATE;
 IF NOT EXISTS(SELECT 1 FROM lockin.app_users a JOIN lockin.user_roles r ON r.user_id=a.id WHERE a.id=u AND a.status='active' AND r.role='student') THEN
  RAISE EXCEPTION 'revision student ineligible' USING ERRCODE='23514';
 END IF;
END $$;
CREATE FUNCTION lockin.guard_revision_state() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE src lockin.evidence_events;
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN RAISE EXCEPTION 'revision deletion unavailable' USING ERRCODE='23514'; END IF;
 PERFORM lockin.revision_student(NEW.user_id);
 IF lockin.mastery_canonical(NEW.configuration) IS DISTINCT FROM lockin.mastery_canonical(lockin.revision_configuration()) OR NEW.configuration_fingerprint IS DISTINCT FROM
  encode(sha256(convert_to(lockin.mastery_canonical(NEW.configuration),'UTF8')),'hex')
  OR NOT isfinite(NEW.due_at) OR NOT isfinite(NEW.initialized_at) OR (NEW.last_review_at IS NOT NULL AND NOT isfinite(NEW.last_review_at)) THEN
  RAISE EXCEPTION 'revision configuration invalid' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' AND NEW.revision<>1 THEN RAISE EXCEPTION 'revision initial state invalid' USING ERRCODE='23514'; END IF;
 IF TG_OP='UPDATE' AND ((NEW.user_id,NEW.skill_id,NEW.initialized_at,NEW.algorithm_version,NEW.configuration,NEW.configuration_fingerprint)
  IS DISTINCT FROM (OLD.user_id,OLD.skill_id,OLD.initialized_at,OLD.algorithm_version,OLD.configuration,OLD.configuration_fingerprint) OR NEW.revision<>OLD.revision+1) THEN
  RAISE EXCEPTION 'revision CAS invalid' USING ERRCODE='23514';
 END IF;
 -- Primary-key point lookup, then field checks: plan-stable under stale statistics.
 SELECT * INTO src FROM lockin.evidence_events WHERE id=NEW.last_event_id;
 IF (src.user_id=NEW.user_id AND src.skill_id=NEW.skill_id AND src.independent) IS NOT TRUE THEN
  RAISE EXCEPTION 'revision source invalid' USING ERRCODE='23514';
 END IF;
 NEW.updated_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE TRIGGER revision_state_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.revision_states FOR EACH ROW EXECUTE FUNCTION lockin.guard_revision_state();
CREATE TRIGGER revision_state_truncate BEFORE TRUNCATE ON lockin.revision_states FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_revision_state();

CREATE FUNCTION lockin.guard_revision_history() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE prior lockin.revision_history; e lockin.evidence_events; a lockin.attempts; item uuid; expected jsonb; days integer; request jsonb; t timestamptz;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'revision history immutable' USING ERRCODE='23514'; END IF;
 PERFORM lockin.revision_student(NEW.user_id);
 t:=clock_timestamp(); NEW.recorded_at:=t;
 IF lockin.mastery_canonical(NEW.configuration) IS DISTINCT FROM lockin.mastery_canonical(lockin.revision_configuration()) OR NEW.configuration_fingerprint IS DISTINCT FROM
  encode(sha256(convert_to(lockin.mastery_canonical(NEW.configuration),'UTF8')),'hex') THEN
  RAISE EXCEPTION 'revision configuration invalid' USING ERRCODE='23514';
 END IF;
 SELECT * INTO prior FROM lockin.revision_history WHERE user_id=NEW.user_id AND skill_id=NEW.skill_id ORDER BY revision DESC LIMIT 1;
 IF NEW.revision<>coalesce(prior.revision,0)+1 OR NEW.previous_state IS DISTINCT FROM prior.resulting_state THEN
  RAISE EXCEPTION 'revision predecessor invalid' USING ERRCODE='23514';
 END IF;
 IF NEW.kind IN ('initialize','review') THEN
  -- Three primary-key point lookups, then the exact eligibility predicates. A join
  -- here was planned from the student's attempts under stale statistics, scanning
  -- every attempt per transition; IS NOT TRUE keeps NULLs rejecting.
  SELECT * INTO e FROM lockin.evidence_events WHERE id=NEW.evidence_event_id;
  SELECT * INTO a FROM lockin.attempts WHERE id=e.attempt_id;
  SELECT item_id INTO item FROM lockin.content_versions WHERE id=e.content_version_id;
  IF e.id IS NULL OR a.id IS NULL OR (
   e.user_id=NEW.user_id AND e.skill_id=NEW.skill_id
   AND e.independent AND e.question_id='main' AND e.source_type='assessment' AND e.source_id=a.id
   AND a.user_id=e.user_id AND a.version_id=e.content_version_id AND item=e.item_id
   AND a.status='graded' AND a.independent AND a.mode='independent' AND a.hints_used=0
   AND e.provenance->>'assessment_mode'='independent' AND e.provenance->>'hints_used'='0'
   AND a.graded_at=e.occurred_at AND a.scoring_algorithm_version=e.provenance->>'scoring_algorithm_version'
   AND a.content_fingerprint=e.provenance->>'content_fingerprint'
   AND e.provenance->>'grading_provenance'=a.scoring_algorithm_version||':'||a.content_fingerprint
   AND jsonb_array_length(a.grading_result->'question_outcomes')=1
   AND a.grading_result->'question_outcomes'->0->>'question_id'='main'
   AND a.grading_result->'question_outcomes'->0->'is_correct'=to_jsonb(e.correct)) IS NOT TRUE
   OR NEW.effective_at IS DISTINCT FROM e.occurred_at OR e.occurred_at>t THEN
   RAISE EXCEPTION 'revision evidence ineligible' USING ERRCODE='23514';
  END IF;
 ELSE
  NEW.effective_at:=t;
 END IF;
 IF NOT isfinite(NEW.effective_at) OR (prior.id IS NOT NULL AND NEW.effective_at<prior.effective_at) THEN
  RAISE EXCEPTION 'historical revision transition' USING ERRCODE='23514';
 END IF;
 IF NEW.kind='initialize' THEN
  IF prior.id IS NOT NULL OR NEW.revision<>1 THEN RAISE EXCEPTION 'already initialized' USING ERRCODE='23514'; END IF;
  expected:=jsonb_build_object('schema_version',1,'interval_days',1,'due_at',lockin.revision_stamp(e.occurred_at+interval '24 hours'),
   'last_event_id',e.id::text,'initialized_at',lockin.revision_stamp(e.occurred_at),'last_review_at',NULL,
   'review_count',0,'successful_reviews',0,'unsuccessful_reviews',0,'revision',1);
 ELSIF NEW.kind='review' THEN
  IF prior.id IS NULL OR NEW.correct IS DISTINCT FROM e.correct OR e.occurred_at<(prior.resulting_state->>'due_at')::timestamptz THEN
   RAISE EXCEPTION 'early or invalid review' USING ERRCODE='23514';
  END IF;
  days:=CASE WHEN e.correct THEN least((prior.resulting_state->>'interval_days')::int*2,30) ELSE 1 END;
  expected:=prior.resulting_state||jsonb_build_object('interval_days',days,'due_at',lockin.revision_stamp(e.occurred_at+days*interval '24 hours'),
   'last_event_id',e.id::text,'last_review_at',lockin.revision_stamp(e.occurred_at),
   'review_count',(prior.resulting_state->>'review_count')::bigint+1,
   'successful_reviews',(prior.resulting_state->>'successful_reviews')::bigint+CASE WHEN e.correct THEN 1 ELSE 0 END,
   'unsuccessful_reviews',(prior.resulting_state->>'unsuccessful_reviews')::bigint+CASE WHEN e.correct THEN 0 ELSE 1 END,'revision',NEW.revision);
 ELSE
  IF prior.id IS NULL OR (NEW.resulting_state->>'due_at')::timestamptz<=t OR NEW.resulting_state->'due_at'=prior.resulting_state->'due_at' THEN
   RAISE EXCEPTION 'reschedule due invalid' USING ERRCODE='23514';
  END IF;
  expected:=prior.resulting_state||jsonb_build_object('due_at',NEW.resulting_state->'due_at','revision',NEW.revision);
 END IF;
 IF lockin.mastery_canonical(NEW.resulting_state) IS DISTINCT FROM lockin.mastery_canonical(expected) OR NEW.resulting_state IS DISTINCT FROM
  (SELECT lockin.revision_snapshot(s) FROM lockin.revision_states s WHERE s.user_id=NEW.user_id AND s.skill_id=NEW.skill_id) THEN
  RAISE EXCEPTION 'revision result invalid' USING ERRCODE='23514';
 END IF;
 request:=jsonb_build_object('namespace','revision.schedule.v1','user_id',NEW.user_id::text,'skill_id',NEW.skill_id::text,
  'command_id',NEW.command_id::text,'action',NEW.kind,'expected_revision',NEW.revision-1,
  'evidence_id',NEW.evidence_event_id::text,'new_due_at',CASE WHEN NEW.kind='reschedule' THEN NEW.resulting_state->'due_at' ELSE 'null'::jsonb END,
  'configuration_fingerprint',NEW.configuration_fingerprint);
 IF NEW.command_fingerprint IS DISTINCT FROM encode(sha256(convert_to(lockin.mastery_canonical(request),'UTF8')),'hex') THEN
  RAISE EXCEPTION 'revision command fingerprint invalid' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER revision_history_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.revision_history FOR EACH ROW EXECUTE FUNCTION lockin.guard_revision_history();
CREATE TRIGGER revision_history_truncate BEFORE TRUNCATE ON lockin.revision_history FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_revision_history();

CREATE FUNCTION lockin.check_revision_projection() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE s lockin.revision_states; h lockin.revision_history;
BEGIN
 SELECT * INTO s FROM lockin.revision_states WHERE user_id=NEW.user_id AND skill_id=NEW.skill_id;
 SELECT * INTO h FROM lockin.revision_history WHERE user_id=NEW.user_id AND skill_id=NEW.skill_id ORDER BY revision DESC LIMIT 1;
 IF s.user_id IS NULL OR h.id IS NULL OR s.revision<>h.revision OR lockin.revision_snapshot(s) IS DISTINCT FROM h.resulting_state THEN
  RAISE EXCEPTION 'revision projection/history inconsistent' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER revision_projection_complete AFTER INSERT OR UPDATE ON lockin.revision_states
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION lockin.check_revision_projection();
CREATE CONSTRAINT TRIGGER revision_history_complete AFTER INSERT ON lockin.revision_history
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION lockin.check_revision_projection();

CREATE FUNCTION lockin.revision_history_token(h lockin.revision_history) RETURNS jsonb
LANGUAGE sql STABLE STRICT SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT jsonb_build_object('id',h.id::text,'skill_id',h.skill_id::text,'kind',h.kind,'revision',h.revision,
 'effective_at',lockin.revision_stamp(h.effective_at),'recorded_at',lockin.revision_stamp(h.recorded_at),
 'correct',h.correct,'algorithm_version',h.algorithm_version,'configuration_fingerprint',h.configuration_fingerprint)
$$;
CREATE FUNCTION lockin.revision_report_sources(u uuid, a timestamptz, ws timestamptz, we timestamptz) RETURNS jsonb
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT jsonb_build_object('history',coalesce((SELECT jsonb_agg(lockin.revision_history_token(h) ORDER BY h.effective_at,h.id) FROM
  (SELECT * FROM lockin.revision_history WHERE user_id=u AND effective_at>=ws AND effective_at<we AND effective_at<=a ORDER BY effective_at,id LIMIT 1001) h),'[]'::jsonb),
 'schedules',coalesce((SELECT jsonb_agg(jsonb_build_object('skill_id',h.skill_id::text,'state',h.resulting_state,'history_id',h.id::text,
   'algorithm_version',h.algorithm_version,'configuration_fingerprint',h.configuration_fingerprint) ORDER BY h.skill_id) FROM
  (SELECT DISTINCT ON (skill_id) * FROM lockin.revision_history WHERE user_id=u AND effective_at<=a ORDER BY skill_id,revision DESC LIMIT 1001) h),'[]'::jsonb))
$$;
CREATE FUNCTION lockin.revision_report_counts(inputs jsonb) RETURNS jsonb
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT jsonb_build_object(
 'completed_reviews',(SELECT count(*) FROM jsonb_array_elements(inputs->'history') h WHERE h->>'kind'='review'),
 'successful_reviews',(SELECT count(*) FROM jsonb_array_elements(inputs->'history') h WHERE h->>'kind'='review' AND h->>'correct'='true'),
 'unsuccessful_reviews',(SELECT count(*) FROM jsonb_array_elements(inputs->'history') h WHERE h->>'kind'='review' AND h->>'correct'='false'),
 'initializations',(SELECT count(*) FROM jsonb_array_elements(inputs->'history') h WHERE h->>'kind'='initialize'),
 'manual_reschedules',(SELECT count(*) FROM jsonb_array_elements(inputs->'history') h WHERE h->>'kind'='reschedule'),
 'scheduled',jsonb_array_length(inputs->'schedules'),
 'overdue',(SELECT count(*) FROM jsonb_array_elements(inputs->'schedules') s WHERE (s->'state'->>'due_at')::timestamptz<(inputs->>'as_of')::timestamptz),
 'due_now',(SELECT count(*) FROM jsonb_array_elements(inputs->'schedules') s WHERE (s->'state'->>'due_at')::timestamptz=(inputs->>'as_of')::timestamptz),
 'upcoming',(SELECT count(*) FROM jsonb_array_elements(inputs->'schedules') s WHERE (s->'state'->>'due_at')::timestamptz>(inputs->>'as_of')::timestamptz),
 'missing_resources',jsonb_array_length(inputs->'missing_resource_skills'))
$$;
CREATE FUNCTION lockin.revision_midnight(d date, z text) RETURNS timestamptz
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 WITH base AS (SELECT d::timestamp AT TIME ZONE 'UTC' AS t), offsets AS (
 SELECT DISTINCT ((t+g*interval '1 hour') AT TIME ZONE z) - ((t+g*interval '1 hour') AT TIME ZONE 'UTC') AS delta
 FROM base,generate_series(-48,48) g)
 SELECT min(t-delta) FROM base,offsets WHERE (t-delta) AT TIME ZONE z=d::timestamp
$$;
CREATE FUNCTION lockin.guard_revision_report() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE inputs jsonb; sources jsonb; expected_config jsonb; request jsonb; last_revision bigint;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'weekly report immutable' USING ERRCODE='23514'; END IF;
 PERFORM lockin.revision_student(NEW.user_id); NEW.created_at:=clock_timestamp();
 expected_config:='{"schema_version": 1,"algorithm": "revision-weekly-facts-v1","activity_axis": "effective_at","state_axis": "effective_at-recorded-by-capture","week": "local-monday-half-open","midnight": "earliest-valid-or-reject-gap","as_of": "exact-semantic-instant","unavailable_activity": "outside-scope"}'::jsonb;
 IF lockin.mastery_canonical(NEW.configuration) IS DISTINCT FROM lockin.mastery_canonical(expected_config) OR NEW.configuration_fingerprint IS DISTINCT FROM
  encode(sha256(convert_to(lockin.mastery_canonical(expected_config),'UTF8')),'hex') OR NOT isfinite(NEW.as_of) OR NEW.as_of>NEW.created_at
  OR NEW.timezone IS DISTINCT FROM (SELECT timezone FROM lockin.profiles WHERE user_id=NEW.user_id)
  OR NOT EXISTS(SELECT 1 FROM pg_timezone_names WHERE name=NEW.timezone)
  OR (NEW.window_start AT TIME ZONE NEW.timezone) IS DISTINCT FROM NEW.week_start::timestamp
  OR (NEW.window_end AT TIME ZONE NEW.timezone) IS DISTINCT FROM (NEW.week_start+7)::timestamp
  OR NEW.window_start IS DISTINCT FROM lockin.revision_midnight(NEW.week_start,NEW.timezone)
  OR NEW.window_end IS DISTINCT FROM lockin.revision_midnight(NEW.week_start+7,NEW.timezone) THEN
  RAISE EXCEPTION 'weekly report configuration/window invalid' USING ERRCODE='23514';
 END IF;
 inputs:=NEW.breakdown->'inputs'; sources:=lockin.revision_report_sources(NEW.user_id,NEW.as_of,NEW.window_start,NEW.window_end);
 IF jsonb_array_length(sources->'history')>1000 OR jsonb_array_length(sources->'schedules')>1000 THEN
  RAISE EXCEPTION 'weekly report resource bound' USING ERRCODE='23514';
 END IF;
 IF inputs IS NULL OR jsonb_typeof(inputs->'missing_resource_skills') IS DISTINCT FROM 'array'
  OR jsonb_array_length(inputs->'missing_resource_skills')>1000
  OR inputs->'missing_resource_skills' IS DISTINCT FROM
     (SELECT coalesce(jsonb_agg(id ORDER BY id),'[]'::jsonb) FROM
       (SELECT DISTINCT jsonb_array_elements_text(inputs->'missing_resource_skills') id) unique_missing)
  OR EXISTS(SELECT 1 FROM jsonb_array_elements_text(inputs->'missing_resource_skills') m(id)
     WHERE NOT EXISTS(SELECT 1 FROM jsonb_array_elements(sources->'schedules') s WHERE s->>'skill_id'=m.id))
  OR inputs IS DISTINCT FROM (sources||jsonb_build_object('timezone',NEW.timezone,'window_start',lockin.revision_stamp(NEW.window_start),
    'window_end',lockin.revision_stamp(NEW.window_end),'as_of',lockin.revision_stamp(NEW.as_of),'algorithm',NEW.report_algorithm_version,
    'configuration_fingerprint',NEW.configuration_fingerprint,'missing_resource_skills',inputs->'missing_resource_skills'))
  OR NEW.breakdown IS DISTINCT FROM jsonb_build_object('schema_version',1,'inputs',inputs,
    'source_fingerprint',encode(sha256(convert_to(lockin.mastery_canonical(inputs),'UTF8')),'hex'),
    'counts',lockin.revision_report_counts(inputs),'excluded_activity','outside-captured-revision-scope') THEN
  RAISE EXCEPTION 'weekly report source snapshot invalid' USING ERRCODE='23514';
 END IF;
 SELECT max(revision) INTO last_revision FROM lockin.weekly_reports WHERE user_id=NEW.user_id AND week_start=NEW.week_start;
 IF NEW.revision<>coalesce(last_revision,0)+1 THEN RAISE EXCEPTION 'weekly report revision invalid' USING ERRCODE='23514'; END IF;
 IF EXISTS(SELECT 1 FROM lockin.weekly_reports WHERE user_id=NEW.user_id AND week_start=NEW.week_start AND breakdown->>'source_fingerprint'=NEW.breakdown->>'source_fingerprint') THEN
  RAISE EXCEPTION 'unchanged report' USING ERRCODE='23514';
 END IF;
 request:=jsonb_build_object('namespace','revision.report.v1','user_id',NEW.user_id::text,'command_id',NEW.command_id::text,
  'week_start',NEW.week_start::text,'as_of',lockin.revision_stamp(NEW.as_of));
 IF NEW.command_fingerprint IS DISTINCT FROM encode(sha256(convert_to(lockin.mastery_canonical(request),'UTF8')),'hex') THEN
  RAISE EXCEPTION 'report command fingerprint invalid' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER revision_report_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.weekly_reports FOR EACH ROW EXECUTE FUNCTION lockin.guard_revision_report();
CREATE TRIGGER revision_report_truncate BEFORE TRUNCATE ON lockin.weekly_reports FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_revision_report();

ALTER TABLE lockin.revision_states ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.revision_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.weekly_reports ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.revision_states,lockin.revision_history,lockin.weekly_reports FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.revision_stamp(timestamptz),lockin.revision_configuration(),lockin.revision_snapshot(lockin.revision_states),
 lockin.revision_student(uuid),lockin.guard_revision_state(),lockin.guard_revision_history(),lockin.check_revision_projection(),
 lockin.revision_history_token(lockin.revision_history),lockin.revision_report_sources(uuid,timestamptz,timestamptz,timestamptz),
 lockin.revision_report_counts(jsonb),lockin.revision_midnight(date,text),lockin.guard_revision_report() FROM PUBLIC,lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    op.execute("""
DROP TABLE lockin.weekly_reports;
DROP FUNCTION lockin.guard_revision_report();
DROP FUNCTION lockin.revision_midnight(date,text);
DROP FUNCTION lockin.revision_report_counts(jsonb);
DROP FUNCTION lockin.revision_report_sources(uuid,timestamptz,timestamptz,timestamptz);
DROP FUNCTION lockin.revision_history_token(lockin.revision_history);
DROP TRIGGER revision_projection_complete ON lockin.revision_states;
DROP TRIGGER revision_history_complete ON lockin.revision_history;
DROP FUNCTION lockin.check_revision_projection();
DROP TABLE lockin.revision_history;
DROP FUNCTION lockin.guard_revision_history();
DROP FUNCTION lockin.revision_snapshot(lockin.revision_states);
DROP TABLE lockin.revision_states;
DROP FUNCTION lockin.guard_revision_state();
DROP FUNCTION lockin.revision_student(uuid);
DROP FUNCTION lockin.revision_configuration();
DROP FUNCTION lockin.revision_stamp(timestamptz);
""")
