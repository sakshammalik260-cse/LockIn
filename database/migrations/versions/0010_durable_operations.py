"""FR-29/NFR-01/03/06/08: five-table internal durable operations foundation."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""
CREATE TABLE lockin.jobs (
	kind TEXT NOT NULL,
	result_ref UUID,
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID,
	payload JSONB NOT NULL,
	state TEXT DEFAULT 'pending' NOT NULL,
	attempts INTEGER DEFAULT 0 NOT NULL,
	max_attempts INTEGER DEFAULT 3 NOT NULL,
	run_after TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	lease_owner UUID,
	lease_until TIMESTAMP WITH TIME ZONE,
	error_code TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_jobs PRIMARY KEY (id),
	CONSTRAINT ck_jobs_state_allowed CHECK (state IN ('pending','running','succeeded','failed','cancelled')),
	CONSTRAINT ck_jobs_attempt_bounds CHECK (attempts BETWEEN 0 AND max_attempts AND max_attempts BETWEEN 1 AND 10),
	CONSTRAINT ck_jobs_lease_state CHECK ((state='running' AND lease_owner IS NOT NULL AND lease_until IS NOT NULL AND attempts>0) OR (state<>'running' AND lease_owner IS NULL AND lease_until IS NULL)),
	CONSTRAINT ck_jobs_completion_state CHECK ((state IN ('succeeded','failed','cancelled')) = (completed_at IS NOT NULL)),
	CONSTRAINT ck_jobs_payload_bounded CHECK (coalesce(jsonb_typeof(payload)='object' AND octet_length(payload::text)<=8192 AND jsonb_typeof(payload->'schema_version')='number' AND payload->>'schema_version'='1' AND payload->>'operation_id' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' AND (payload - ARRAY['schema_version','operation_id'])='{}'::jsonb,false)),
	CONSTRAINT ck_jobs_error_bounded CHECK (error_code IS NULL OR error_code IN ('transient','permanent','lease_expired')),
	CONSTRAINT ck_jobs_failure_error CHECK (state<>'failed' OR error_code IS NOT NULL),
	CONSTRAINT ck_jobs_pending_attempts CHECK (state<>'pending' OR attempts<max_attempts),
	CONSTRAINT ck_jobs_time_order CHECK (updated_at>=created_at AND (completed_at IS NULL OR completed_at>=created_at)),
	CONSTRAINT ck_jobs_kind_bounded CHECK (kind ~ '^[a-z][a-z0-9._-]{0,99}$'),
	CONSTRAINT ck_jobs_result_state CHECK (result_ref IS NULL OR state='succeeded'),
	CONSTRAINT fk_jobs_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION
);

CREATE INDEX ix_jobs_user_id ON lockin.jobs (user_id);

CREATE INDEX jobs_claim ON lockin.jobs (state, run_after, lease_until, created_at, id);

CREATE TABLE lockin.outbox (
	event_type TEXT NOT NULL,
	aggregate_id UUID,
	delivered_at TIMESTAMP WITH TIME ZONE,
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID,
	payload JSONB NOT NULL,
	state TEXT DEFAULT 'pending' NOT NULL,
	attempts INTEGER DEFAULT 0 NOT NULL,
	max_attempts INTEGER DEFAULT 3 NOT NULL,
	run_after TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	lease_owner UUID,
	lease_until TIMESTAMP WITH TIME ZONE,
	error_code TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_outbox PRIMARY KEY (id),
	CONSTRAINT ck_outbox_state_allowed CHECK (state IN ('pending','running','delivered','failed')),
	CONSTRAINT ck_outbox_attempt_bounds CHECK (attempts BETWEEN 0 AND max_attempts AND max_attempts BETWEEN 1 AND 10),
	CONSTRAINT ck_outbox_lease_state CHECK ((state='running' AND lease_owner IS NOT NULL AND lease_until IS NOT NULL AND attempts>0) OR (state<>'running' AND lease_owner IS NULL AND lease_until IS NULL)),
	CONSTRAINT ck_outbox_completion_state CHECK ((state IN ('delivered','failed')) = (completed_at IS NOT NULL)),
	CONSTRAINT ck_outbox_payload_bounded CHECK (coalesce(jsonb_typeof(payload)='object' AND octet_length(payload::text)<=8192 AND jsonb_typeof(payload->'schema_version')='number' AND payload->>'schema_version'='1' AND payload->>'operation_id' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' AND (payload - ARRAY['schema_version','operation_id','outcome'])='{}'::jsonb AND payload->>'outcome' IN ('succeeded','failed','cancelled'),false)),
	CONSTRAINT ck_outbox_error_bounded CHECK (error_code IS NULL OR error_code IN ('transient','permanent','lease_expired')),
	CONSTRAINT ck_outbox_failure_error CHECK (state<>'failed' OR error_code IS NOT NULL),
	CONSTRAINT ck_outbox_pending_attempts CHECK (state<>'pending' OR attempts<max_attempts),
	CONSTRAINT ck_outbox_time_order CHECK (updated_at>=created_at AND (completed_at IS NULL OR completed_at>=created_at)),
	CONSTRAINT ck_outbox_type_bounded CHECK (event_type ~ '^[a-z][a-z0-9._-]{0,99}$'),
	CONSTRAINT ck_outbox_delivered_state CHECK ((state='delivered' AND delivered_at IS NOT NULL AND delivered_at=completed_at) OR (state<>'delivered' AND delivered_at IS NULL)),
	CONSTRAINT fk_outbox_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION
);

CREATE INDEX ix_outbox_recovery ON lockin.outbox (lease_until, id) WHERE state='running';

CREATE INDEX ix_outbox_user_id ON lockin.outbox (user_id);

CREATE INDEX outbox_pending ON lockin.outbox (run_after, created_at, id) WHERE state='pending';

CREATE TABLE lockin.idempotency_keys (
	caller_id UUID NOT NULL,
	operation TEXT COLLATE "C" NOT NULL,
	key TEXT COLLATE "C" NOT NULL,
	user_id UUID,
	request_hash TEXT NOT NULL,
	operation_token UUID DEFAULT gen_random_uuid() NOT NULL,
	state TEXT DEFAULT 'running' NOT NULL,
	result_ref UUID,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_idempotency_keys PRIMARY KEY (caller_id, operation, key),
	CONSTRAINT ck_idempotency_keys_scope_bounded CHECK (operation ~ '^[a-z][a-z0-9._-]{0,99}$' AND key ~ '^[a-z0-9][a-z0-9._-]{0,127}$'),
	CONSTRAINT ck_idempotency_keys_caller_binding CHECK (user_id IS NULL OR user_id=caller_id),
	CONSTRAINT ck_idempotency_keys_hash_bounded CHECK (request_hash ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_idempotency_keys_state_allowed CHECK (state IN ('running','completed')),
	CONSTRAINT ck_idempotency_keys_result_state CHECK ((state='completed' AND completed_at IS NOT NULL AND result_ref IS NOT NULL) OR (state='running' AND completed_at IS NULL AND result_ref IS NULL)),
	CONSTRAINT ck_idempotency_keys_time_order CHECK (expires_at>created_at AND (completed_at IS NULL OR completed_at>=created_at)),
	CONSTRAINT fk_idempotency_keys_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION
);

CREATE INDEX ix_idempotency_keys_user_id ON lockin.idempotency_keys (user_id);

CREATE TABLE lockin.audit_events (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	actor_id UUID,
	category TEXT NOT NULL,
	action TEXT NOT NULL,
	target_type TEXT NOT NULL,
	target_id UUID NOT NULL,
	correlation_id UUID NOT NULL,
	metadata JSONB NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	CONSTRAINT pk_audit_events PRIMARY KEY (id),
	CONSTRAINT ck_audit_events_registered_action CHECK (category='operations' AND action='synthetic.recorded' AND target_type='synthetic'),
	CONSTRAINT ck_audit_events_metadata_bounded CHECK (coalesce(jsonb_typeof(metadata)='object' AND octet_length(metadata::text)<=8192 AND metadata - ARRAY['schema_version','operation_id','outcome','count']='{}'::jsonb AND jsonb_typeof(metadata->'schema_version')='number' AND metadata->>'schema_version'='1' AND metadata->>'operation_id' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' AND metadata->>'outcome' IN ('succeeded','failed','cancelled') AND jsonb_typeof(metadata->'count')='number' AND (metadata->>'count')::numeric BETWEEN 0 AND 1000000 AND (metadata->>'count')::numeric=trunc((metadata->>'count')::numeric),false)),
	CONSTRAINT fk_audit_events_actor_id_app_users FOREIGN KEY(actor_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION
);

CREATE INDEX ix_audit_events_actor_id ON lockin.audit_events (actor_id);

CREATE TABLE lockin.usage_events (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID,
	operation_id UUID NOT NULL,
	provider TEXT DEFAULT 'synthetic' NOT NULL,
	category TEXT NOT NULL,
	unit TEXT NOT NULL,
	quantity NUMERIC(20, 6) NOT NULL,
	estimated_cost_inr NUMERIC(18, 6),
	actual_cost_inr NUMERIC(18, 6),
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	CONSTRAINT pk_usage_events PRIMARY KEY (id),
	CONSTRAINT uq_usage_events_operation_id UNIQUE (operation_id, category),
	CONSTRAINT ck_usage_events_provider_synthetic CHECK (provider='synthetic'),
	CONSTRAINT ck_usage_events_category_unit CHECK ((category='ai_request' AND unit='request') OR (category IN ('input_tokens','output_tokens') AND unit='token') OR (category='embedding' AND unit='operation') OR (category='code_execution' AND unit='run') OR (category='background_processing' AND unit='millisecond')),
	CONSTRAINT ck_usage_events_quantity_bounded CHECK (quantity BETWEEN 0 AND 99999999999999.999999 AND (unit='millisecond' OR quantity=trunc(quantity))),
	CONSTRAINT ck_usage_events_cost_bounded CHECK ((estimated_cost_inr IS NULL OR estimated_cost_inr BETWEEN 0 AND 999999999999.999999) AND (actual_cost_inr IS NULL OR actual_cost_inr BETWEEN 0 AND 999999999999.999999)),
	CONSTRAINT ck_usage_events_cost_category CHECK (category='ai_request' OR (estimated_cost_inr IS NULL AND actual_cost_inr IS NULL)),
	CONSTRAINT fk_usage_events_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION
);

CREATE INDEX ix_usage_events_user_id ON lockin.usage_events (user_id);
"""

GUARDS_SQL = r"""
CREATE FUNCTION lockin.guard_durable_work() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE stamp timestamptz:=clock_timestamp(); terminal text;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'durable history cannot be deleted' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='outbox' THEN terminal:='delivered'; ELSE terminal:='succeeded'; END IF;
 IF TG_OP='INSERT' THEN
   IF NEW.state<>'pending' OR NEW.attempts<>0 OR NEW.completed_at IS NOT NULL
      OR NEW.lease_owner IS NOT NULL OR NEW.lease_until IS NOT NULL OR NEW.error_code IS NOT NULL THEN
     RAISE EXCEPTION 'work must begin pending' USING ERRCODE='23514';
   END IF;
   NEW.created_at:=stamp; NEW.updated_at:=stamp; RETURN NEW;
 END IF;
 IF OLD.state IN ('succeeded','delivered','failed','cancelled') THEN
   RAISE EXCEPTION 'terminal work is immutable' USING ERRCODE='23514';
 END IF;
 IF (to_jsonb(NEW)-ARRAY['state','attempts','run_after','lease_owner','lease_until','error_code','completed_at','updated_at','result_ref','delivered_at'])
    IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','attempts','run_after','lease_owner','lease_until','error_code','completed_at','updated_at','result_ref','delivered_at']) THEN
   RAISE EXCEPTION 'immutable work contract' USING ERRCODE='23514';
 END IF;
 IF OLD.state='pending' AND NEW.state='running' THEN
   IF NEW.attempts<>OLD.attempts+1 OR OLD.attempts>=OLD.max_attempts OR OLD.run_after>stamp
      OR NEW.run_after IS DISTINCT FROM OLD.run_after OR NEW.error_code IS NOT NULL
      OR NEW.lease_owner IS NULL OR NEW.lease_until<=stamp OR NEW.lease_until>stamp+interval '300 seconds' THEN
      RAISE EXCEPTION 'invalid work claim' USING ERRCODE='23514';
   END IF;
 ELSIF OLD.state='running' AND NEW.state='running' THEN
   IF OLD.lease_until<=stamp OR NEW.attempts<>OLD.attempts OR NEW.lease_owner IS DISTINCT FROM OLD.lease_owner
      OR NEW.lease_until<OLD.lease_until OR NEW.lease_until>stamp+interval '300 seconds'
      OR NEW.run_after IS DISTINCT FROM OLD.run_after OR NEW.error_code IS DISTINCT FROM OLD.error_code
      OR NEW.completed_at IS DISTINCT FROM OLD.completed_at THEN
      RAISE EXCEPTION 'invalid lease renewal' USING ERRCODE='23514';
   END IF;
 ELSIF OLD.state='running' AND NEW.state IN ('pending','failed',terminal) THEN
   IF NEW.attempts<>OLD.attempts OR NEW.lease_owner IS NOT NULL OR NEW.lease_until IS NOT NULL THEN
     RAISE EXCEPTION 'invalid fenced transition' USING ERRCODE='23514';
   END IF;
   IF NEW.state=terminal AND OLD.lease_until<=stamp THEN
     RAISE EXCEPTION 'lease expired' USING ERRCODE='23514';
   END IF;
   IF NEW.state='failed' AND OLD.lease_until<=stamp AND NEW.error_code IS DISTINCT FROM 'lease_expired' THEN
     RAISE EXCEPTION 'expired lease requires recovery' USING ERRCODE='23514';
   END IF;
   IF NEW.state='pending' THEN
     IF NEW.attempts>=NEW.max_attempts OR NEW.run_after<=stamp OR NEW.error_code IS NULL
        OR NEW.run_after>stamp+interval '300 seconds' THEN
       RAISE EXCEPTION 'invalid retry' USING ERRCODE='23514';
     END IF;
   ELSIF NEW.run_after IS DISTINCT FROM OLD.run_after THEN
     RAISE EXCEPTION 'terminal schedule immutable' USING ERRCODE='23514';
   END IF;
 ELSIF TG_TABLE_NAME='jobs' AND NEW.state='cancelled' AND OLD.state IN ('pending','running') THEN
   IF NEW.attempts<>OLD.attempts OR NEW.run_after IS DISTINCT FROM OLD.run_after THEN
     RAISE EXCEPTION 'invalid cancellation' USING ERRCODE='23514';
   END IF;
 ELSE RAISE EXCEPTION 'invalid work transition' USING ERRCODE='23514';
 END IF;
 IF NEW.state IN ('succeeded','delivered','failed','cancelled') THEN NEW.completed_at:=stamp;
 ELSE NEW.completed_at:=NULL; END IF;
 IF TG_TABLE_NAME='outbox' THEN
   IF NEW.state='delivered' THEN NEW.delivered_at:=NEW.completed_at; ELSE NEW.delivered_at:=NULL; END IF;
 END IF;
 NEW.updated_at:=stamp; RETURN NEW;
END $$;
CREATE TRIGGER durable_work_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.jobs FOR EACH ROW EXECUTE FUNCTION lockin.guard_durable_work();
CREATE TRIGGER durable_work_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.outbox FOR EACH ROW EXECUTE FUNCTION lockin.guard_durable_work();

CREATE FUNCTION lockin.guard_idempotency() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE stamp timestamptz:=clock_timestamp();
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'no idempotency deletion port' USING ERRCODE='23514'; END IF;
 IF TG_OP='INSERT' THEN
   IF NEW.state<>'running' THEN RAISE EXCEPTION 'reservation must begin running' USING ERRCODE='23514'; END IF;
   NEW.operation_token:=gen_random_uuid(); NEW.created_at:=stamp; NEW.expires_at:=stamp+interval '24 hours';
   RETURN NEW;
 END IF;
 IF (NEW.caller_id,NEW.operation,NEW.key,NEW.user_id) IS DISTINCT FROM (OLD.caller_id,OLD.operation,OLD.key,OLD.user_id) THEN
   RAISE EXCEPTION 'immutable idempotency scope' USING ERRCODE='23514';
 END IF;
 IF OLD.state='running' AND NEW.state='completed' THEN
   IF (NEW.request_hash,NEW.operation_token,NEW.created_at,NEW.expires_at) IS DISTINCT FROM
      (OLD.request_hash,OLD.operation_token,OLD.created_at,OLD.expires_at) THEN
     RAISE EXCEPTION 'immutable reservation binding' USING ERRCODE='23514';
   END IF;
   NEW.completed_at:=stamp;
 ELSIF OLD.state='completed' AND NEW.state='running' AND OLD.expires_at<=stamp THEN
   NEW.operation_token:=gen_random_uuid(); NEW.created_at:=stamp; NEW.expires_at:=stamp+interval '24 hours';
 ELSE RAISE EXCEPTION 'invalid idempotency transition' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER idempotency_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.idempotency_keys FOR EACH ROW EXECUTE FUNCTION lockin.guard_idempotency();

CREATE FUNCTION lockin.require_completed_idempotency() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM lockin.idempotency_keys WHERE caller_id=NEW.caller_id
     AND operation=NEW.operation AND key=NEW.key AND state<>'completed') THEN
   RAISE EXCEPTION 'protected operation must complete in its transaction' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER idempotency_must_complete AFTER INSERT OR UPDATE ON lockin.idempotency_keys
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION lockin.require_completed_idempotency();

CREATE FUNCTION lockin.guard_operations_ledger() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'append-only operations ledger' USING ERRCODE='23514'; END IF;
 NEW.created_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE TRIGGER operations_ledger_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.audit_events FOR EACH ROW EXECUTE FUNCTION lockin.guard_operations_ledger();
CREATE TRIGGER operations_ledger_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.usage_events FOR EACH ROW EXECUTE FUNCTION lockin.guard_operations_ledger();
ALTER TABLE lockin.jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.idempotency_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.usage_events ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.jobs,lockin.outbox,lockin.idempotency_keys,lockin.audit_events,lockin.usage_events FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_durable_work(),lockin.guard_idempotency(),lockin.require_completed_idempotency(),lockin.guard_operations_ledger() FROM PUBLIC,lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    # Executed only in owned disposable tests; no vector/fence/previous DDL changes.
    op.execute("""
DROP TABLE lockin.usage_events;
DROP TABLE lockin.audit_events;
DROP TABLE lockin.idempotency_keys;
DROP TABLE lockin.outbox;
DROP TABLE lockin.jobs;
DROP FUNCTION lockin.guard_operations_ledger();
DROP FUNCTION lockin.require_completed_idempotency();
DROP FUNCTION lockin.guard_idempotency();
DROP FUNCTION lockin.guard_durable_work();
""")
