"""FR-20/23/27, NFR-01/03/06/08. Synthetic integration, receipts and private snapshots."""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""
CREATE TABLE lockin.integrations (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	provider TEXT COLLATE "C" DEFAULT 'github' NOT NULL,
	source TEXT COLLATE "C" DEFAULT 'synthetic_fixture_v1' NOT NULL,
	provider_account_id TEXT COLLATE "C" NOT NULL,
	login TEXT NOT NULL,
	observed_at TIMESTAMP WITH TIME ZONE NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	revoked_at TIMESTAMP WITH TIME ZONE,
	revision BIGINT DEFAULT 1 NOT NULL,
	selection_revision BIGINT DEFAULT 0 NOT NULL,
	checkpoint TEXT COLLATE "C",
	encrypted_token_ref TEXT,
	scopes TEXT[] DEFAULT '{}'::text[] NOT NULL,
	consent_event_id UUID NOT NULL,
	consent_revision BIGINT NOT NULL,
	consent_policy_version TEXT COLLATE "C" NOT NULL,
	CONSTRAINT pk_integrations PRIMARY KEY (id),
	CONSTRAINT uq_integrations_user_id UNIQUE (user_id, provider),
	CONSTRAINT uq_integrations_provider_subject UNIQUE (provider, provider_account_id),
	CONSTRAINT uq_integrations_id UNIQUE (id, user_id),
	CONSTRAINT ck_integrations_fixture CHECK (provider='github' AND source='synthetic_fixture_v1' AND encrypted_token_ref IS NULL AND cardinality(scopes)=0),
	CONSTRAINT ck_integrations_provider_account_id_bounded CHECK (octet_length(provider_account_id) BETWEEN 1 AND 128 AND provider_account_id ~ '^[!-~]+$'),
	CONSTRAINT ck_integrations_login_bounded CHECK (char_length(login) BETWEEN 1 AND 100 AND login ~ '[^[:space:]]'),
	CONSTRAINT ck_integrations_revisions CHECK (revision>0 AND selection_revision>=0 AND consent_revision>0),
	CONSTRAINT ck_integrations_times CHECK (updated_at>=created_at AND (revoked_at IS NULL OR revoked_at=updated_at)),
	CONSTRAINT ck_integrations_checkpoint_bounded CHECK (octet_length(checkpoint) BETWEEN 1 AND 512 AND checkpoint ~ '^[!-~]+$'),
	CONSTRAINT fk_integrations_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT fk_integrations_consent_event_id_consents FOREIGN KEY(consent_event_id) REFERENCES lockin.consents (id) ON DELETE NO ACTION
);
CREATE TABLE lockin.repository_links (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	integration_id UUID NOT NULL,
	provider_repo_id TEXT COLLATE "C" NOT NULL,
	selected BOOLEAN NOT NULL,
	private_opt_in BOOLEAN NOT NULL,
	accessible BOOLEAN DEFAULT false NOT NULL,
	metadata JSONB DEFAULT '{}'::jsonb NOT NULL,
	observed_at TIMESTAMP WITH TIME ZONE,
	synced_at TIMESTAMP WITH TIME ZONE,
	source_fingerprint TEXT,
	revision BIGINT DEFAULT 1 NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	CONSTRAINT pk_repository_links PRIMARY KEY (id),
	CONSTRAINT uq_repository_links_integration_id UNIQUE (integration_id, provider_repo_id),
	CONSTRAINT ck_repository_links_provider_repo_id_bounded CHECK (octet_length(provider_repo_id) BETWEEN 1 AND 128 AND provider_repo_id ~ '^[!-~]+$'),
	CONSTRAINT ck_repository_links_eligibility CHECK (revision>0 AND (NOT accessible OR (selected AND observed_at IS NOT NULL))),
	CONSTRAINT ck_repository_links_metadata_bounded CHECK (jsonb_typeof(metadata)='object' AND octet_length(lockin.mastery_canonical(metadata))<=16384),
	CONSTRAINT ck_repository_links_observation CHECK ((observed_at IS NULL AND synced_at IS NULL AND source_fingerprint IS NULL AND metadata='{}'::jsonb)
        OR (observed_at IS NOT NULL AND synced_at IS NOT NULL AND source_fingerprint IS NOT NULL AND source_fingerprint ~ '^[0-9a-f]{64}$' AND metadata->>'provider_repo_id' IS NOT DISTINCT FROM provider_repo_id)),
	CONSTRAINT fk_repository_links_integration_id_integrations FOREIGN KEY(integration_id) REFERENCES lockin.integrations (id) ON DELETE NO ACTION
);
CREATE INDEX ix_repository_links_history ON lockin.repository_links (integration_id, created_at, id);
CREATE TABLE lockin.github_commands (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	user_id UUID NOT NULL,
	command_id UUID NOT NULL,
	integration_id UUID NOT NULL,
	action TEXT NOT NULL,
	request_fingerprint TEXT NOT NULL,
	expected_revision BIGINT NOT NULL,
	auth_epoch BIGINT NOT NULL,
	result_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	outcome TEXT,
	job_id UUID,
	selection_revision BIGINT,
	start_checkpoint TEXT COLLATE "C",
	end_checkpoint TEXT COLLATE "C",
	attempts JSONB DEFAULT '[]'::jsonb NOT NULL,
	consent_event_id UUID NOT NULL,
	consent_revision BIGINT NOT NULL,
	consent_policy_version TEXT COLLATE "C" NOT NULL,
	CONSTRAINT pk_github_commands PRIMARY KEY (id),
	CONSTRAINT uq_github_commands_user_id UNIQUE (user_id, command_id),
	CONSTRAINT uq_github_commands_job_id UNIQUE (job_id),
	CONSTRAINT fk_github_commands_integration_id_integrations FOREIGN KEY(integration_id, user_id) REFERENCES lockin.integrations (id, user_id) ON DELETE NO ACTION,
	CONSTRAINT ck_github_commands_action CHECK (action IN ('connect','reauthorize','selection','disconnect','sync')),
	CONSTRAINT ck_github_commands_identity CHECK (request_fingerprint ~ '^[0-9a-f]{64}$' AND expected_revision>=0 AND auth_epoch>=0 AND consent_revision>0),
	CONSTRAINT ck_github_commands_terminal CHECK ((completed_at IS NULL)=(outcome IS NULL) AND outcome IN ('succeeded','failed','cancelled') AND completed_at>=created_at),
	CONSTRAINT ck_github_commands_scope CHECK ((action='sync' AND job_id IS NOT NULL AND result_id=job_id AND selection_revision>0 AND ((outcome IS NOT DISTINCT FROM 'succeeded')=(end_checkpoint IS NOT NULL)))
        OR (action<>'sync' AND job_id IS NULL AND selection_revision IS NULL AND start_checkpoint IS NULL AND end_checkpoint IS NULL AND outcome IS NOT DISTINCT FROM 'succeeded' AND result_id=integration_id AND attempts='[]'::jsonb)),
	CONSTRAINT ck_github_commands_attempts_bounded CHECK (jsonb_typeof(attempts)='array' AND jsonb_array_length(attempts)<=10 AND octet_length(attempts::text)<=8192),
	CONSTRAINT ck_github_commands_start_checkpoint_bounded CHECK (octet_length(start_checkpoint) BETWEEN 1 AND 512 AND start_checkpoint ~ '^[!-~]+$'),
	CONSTRAINT ck_github_commands_end_checkpoint_bounded CHECK (octet_length(end_checkpoint) BETWEEN 1 AND 512 AND end_checkpoint ~ '^[!-~]+$'),
	CONSTRAINT fk_github_commands_job_id_jobs FOREIGN KEY(job_id) REFERENCES lockin.jobs (id) ON DELETE NO ACTION,
	CONSTRAINT fk_github_commands_consent_event_id_consents FOREIGN KEY(consent_event_id) REFERENCES lockin.consents (id) ON DELETE NO ACTION
);
CREATE UNIQUE INDEX uq_github_commands_live ON lockin.github_commands (integration_id) WHERE completed_at IS NULL;
CREATE TABLE lockin.github_activities (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	repository_link_id UUID NOT NULL,
	kind TEXT NOT NULL,
	provider_activity_id TEXT COLLATE "C" NOT NULL,
	author_account_id TEXT COLLATE "C",
	committer_account_id TEXT COLLATE "C",
	submitter_account_id TEXT COLLATE "C",
	state TEXT,
	merged_at TIMESTAMP WITH TIME ZONE,
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
	observed_at TIMESTAMP WITH TIME ZONE NOT NULL,
	source_fingerprint TEXT NOT NULL,
	revision BIGINT DEFAULT 1 NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	CONSTRAINT pk_github_activities PRIMARY KEY (id),
	CONSTRAINT uq_github_activities_repository_link_id UNIQUE (repository_link_id, kind, provider_activity_id),
	CONSTRAINT ck_github_activities_provider_activity_id_bounded CHECK (octet_length(provider_activity_id) BETWEEN 1 AND 128 AND provider_activity_id ~ '^[!-~]+$'),
	CONSTRAINT ck_github_activities_author_account_id_bounded CHECK (octet_length(author_account_id) BETWEEN 1 AND 128 AND author_account_id ~ '^[!-~]+$'),
	CONSTRAINT ck_github_activities_committer_account_id_bounded CHECK (octet_length(committer_account_id) BETWEEN 1 AND 128 AND committer_account_id ~ '^[!-~]+$'),
	CONSTRAINT ck_github_activities_submitter_account_id_bounded CHECK (octet_length(submitter_account_id) BETWEEN 1 AND 128 AND submitter_account_id ~ '^[!-~]+$'),
	CONSTRAINT ck_github_activities_observation CHECK (revision>0 AND source_fingerprint ~ '^[0-9a-f]{64}$' AND occurred_at<=observed_at),
	CONSTRAINT ck_github_activities_attribution CHECK ((kind='commit' AND (author_account_id IS NOT NULL OR committer_account_id IS NOT NULL) AND submitter_account_id IS NULL AND state IS NULL AND merged_at IS NULL)
        OR (kind='pull_request' AND author_account_id IS NULL AND committer_account_id IS NULL AND submitter_account_id IS NOT NULL AND state IS NOT NULL AND state IN ('open','closed_unmerged','merged') AND (state='merged')=(merged_at IS NOT NULL) AND (merged_at IS NULL OR merged_at BETWEEN occurred_at AND observed_at))),
	CONSTRAINT fk_github_activities_repository_link_id_repository_links FOREIGN KEY(repository_link_id) REFERENCES lockin.repository_links (id) ON DELETE NO ACTION
);
CREATE INDEX ix_github_activities_history ON lockin.github_activities (repository_link_id, created_at, id);
"""

# The 0010 guard with one scoped retry ceiling. Preserve the other queue rules.
WORK_GUARD = r"""
CREATE OR REPLACE FUNCTION lockin.guard_durable_work() RETURNS trigger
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
        OR NEW.run_after>stamp+(CASE WHEN TG_TABLE_NAME='jobs' AND to_jsonb(NEW)->>'kind'='github.sync' THEN interval '24 hours' ELSE interval '300 seconds' END) THEN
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
"""

GUARDS_SQL = r"""
CREATE FUNCTION lockin.guard_github() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE
 parent lockin.integrations;
 repo lockin.repository_links;
 work lockin.jobs;
 stamp timestamptz := clock_timestamp();
 item jsonb;
 n integer := 0;
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN
  RAISE EXCEPTION 'github history immutable' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' THEN
  NEW.created_at := stamp;
 ELSIF NEW.id IS DISTINCT FROM OLD.id OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
  RAISE EXCEPTION 'github identity immutable' USING ERRCODE='23514';
 END IF;
 IF TG_TABLE_NAME='integrations' THEN
  PERFORM 1 FROM lockin.app_users WHERE id=NEW.user_id FOR NO KEY UPDATE;
  IF TG_OP='INSERT' THEN
   IF NEW.revoked_at IS NOT NULL OR NEW.revision<>1 OR NEW.selection_revision<>0 OR NEW.checkpoint IS NOT NULL THEN
    RAISE EXCEPTION 'invalid initial integration' USING ERRCODE='23514';
   END IF;
  ELSE
   IF OLD.revoked_at IS NOT NULL OR NEW.revision<>OLD.revision+1
    OR NEW.user_id<>OLD.user_id OR NEW.provider_account_id<>OLD.provider_account_id
    OR NEW.observed_at<OLD.observed_at OR (NEW.observed_at=OLD.observed_at AND NEW.login<>OLD.login)
    OR NEW.selection_revision NOT BETWEEN OLD.selection_revision AND OLD.selection_revision+1
    OR (NEW.selection_revision<>OLD.selection_revision AND NEW.checkpoint IS NOT NULL)
    OR (NEW.consent_event_id<>OLD.consent_event_id AND
        (NEW.consent_revision<=OLD.consent_revision OR NEW.selection_revision=OLD.selection_revision))
    OR (NEW.consent_event_id=OLD.consent_event_id AND
        (NEW.consent_revision<>OLD.consent_revision OR NEW.consent_policy_version<>OLD.consent_policy_version))
   THEN RAISE EXCEPTION 'invalid integration transition' USING ERRCODE='23514'; END IF;
   IF NEW.revoked_at IS NOT NULL THEN
    IF (to_jsonb(OLD)-ARRAY['revoked_at','revision','updated_at','checkpoint'])
       IS DISTINCT FROM (to_jsonb(NEW)-ARRAY['revoked_at','revision','updated_at','checkpoint'])
       OR NEW.checkpoint IS NOT NULL THEN
     RAISE EXCEPTION 'invalid disconnection' USING ERRCODE='23514';
    END IF;
    NEW.updated_at:=stamp;
    NEW.revoked_at:=stamp;
    RETURN NEW;
   END IF;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id
   JOIN lockin.consents c ON c.user_id=u.id WHERE u.id=NEW.user_id AND u.status='active'
   AND r.role='student' AND c.id=NEW.consent_event_id AND c.granted AND c.purpose='github_integration'
   AND c.revision=NEW.consent_revision AND c.policy_version=NEW.consent_policy_version
   AND c.revision=(SELECT max(revision) FROM lockin.consents WHERE user_id=u.id AND purpose=c.purpose)) THEN
   RAISE EXCEPTION 'invalid github consent' USING ERRCODE='23514';
  END IF;
  NEW.updated_at:=stamp;
  RETURN NEW;
 END IF;
 IF TG_TABLE_NAME='github_activities' THEN
  SELECT * INTO repo FROM lockin.repository_links WHERE id=NEW.repository_link_id;
  SELECT * INTO parent FROM lockin.integrations WHERE id=repo.integration_id;
 ELSE
  SELECT * INTO parent FROM lockin.integrations WHERE id=NEW.integration_id;
 END IF;
 IF parent.id IS NULL THEN RAISE EXCEPTION 'github owner missing' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='github_commands' THEN
  IF NEW.user_id<>parent.user_id OR (TG_OP='INSERT' AND
     (NEW.consent_event_id<>parent.consent_event_id OR NEW.consent_revision<>parent.consent_revision
      OR NEW.consent_policy_version<>parent.consent_policy_version)) THEN
   RAISE EXCEPTION 'github command binding' USING ERRCODE='23514';
  END IF;
  IF TG_OP='UPDATE' AND (OLD.completed_at IS NOT NULL OR
      (to_jsonb(OLD)-ARRAY['completed_at','outcome','attempts','end_checkpoint'])
       IS DISTINCT FROM (to_jsonb(NEW)-ARRAY['completed_at','outcome','attempts','end_checkpoint'])
      OR jsonb_array_length(NEW.attempts)<jsonb_array_length(OLD.attempts)
      OR EXISTS (SELECT 1 FROM jsonb_array_elements(OLD.attempts) WITH ORDINALITY a(val,pos)
                 WHERE NEW.attempts->(pos::int-1) IS DISTINCT FROM val)) THEN
   RAISE EXCEPTION 'github receipt immutable' USING ERRCODE='23514';
  END IF;
  IF NEW.action='sync' THEN
   SELECT * INTO work FROM lockin.jobs WHERE id=NEW.job_id;
   IF work.kind IS DISTINCT FROM 'github.sync' OR work.user_id IS DISTINCT FROM NEW.user_id
     OR work.payload->>'operation_id' IS DISTINCT FROM NEW.id::text OR work.max_attempts<>3
     OR (TG_OP='INSERT' AND (work.state<>'pending' OR NEW.outcome IS NOT NULL
      OR NEW.selection_revision<>parent.selection_revision OR NEW.expected_revision<>parent.revision
      OR NEW.start_checkpoint IS DISTINCT FROM parent.checkpoint))
     OR (NEW.outcome IS NOT NULL AND work.state<>NEW.outcome)
     OR (NEW.outcome='succeeded' AND (parent.revoked_at IS NOT NULL OR parent.checkpoint IS DISTINCT FROM NEW.end_checkpoint)) THEN
    RAISE EXCEPTION 'github receipt job mismatch' USING ERRCODE='23514';
   END IF;
   FOR item IN SELECT value FROM jsonb_array_elements(NEW.attempts) LOOP
    n:=n+1;
    IF n>work.attempts OR jsonb_typeof(item)<>'object' OR item-ARRAY['generation','at','outcome']<>'{}'::jsonb
      OR item->'generation' IS DISTINCT FROM to_jsonb(n)
      OR coalesce(item->>'outcome','') NOT IN ('transient','rate_limited','permanent','manual_retry','lease_expired','cancelled','succeeded')
      OR coalesce(item->>'at','') !~ '^[0-9T:.-]{26}Z$' THEN
     RAISE EXCEPTION 'github attempt invalid' USING ERRCODE='23514';
    END IF;
   END LOOP;
  END IF;
  IF NEW.outcome IS NOT NULL THEN NEW.completed_at:=stamp; END IF;
  RETURN NEW;
 END IF;
 IF parent.revoked_at IS NOT NULL THEN RAISE EXCEPTION 'github disconnected' USING ERRCODE='23514'; END IF;
 IF TG_OP='INSERT' AND NEW.revision<>1 OR TG_OP='UPDATE' AND NEW.revision<>OLD.revision+1 THEN
  RAISE EXCEPTION 'github revision invalid' USING ERRCODE='23514';
 END IF;
 IF TG_TABLE_NAME='repository_links' THEN
  IF TG_OP='UPDATE' AND (NEW.integration_id<>OLD.integration_id OR NEW.provider_repo_id<>OLD.provider_repo_id
   OR NEW.observed_at<OLD.observed_at OR (OLD.observed_at IS NOT NULL AND NEW.observed_at IS NULL)
   OR (NEW.observed_at=OLD.observed_at AND NEW.metadata<>OLD.metadata)) THEN
   RAISE EXCEPTION 'invalid repository observation' USING ERRCODE='23514';
  END IF;
  IF NEW.accessible AND (coalesce(NEW.metadata->>'visibility','') NOT IN ('public','private')
   OR (NEW.metadata->>'visibility'='private' AND NOT NEW.private_opt_in)) THEN
   RAISE EXCEPTION 'github access denied' USING ERRCODE='23514';
  END IF;
  IF NEW.observed_at IS NOT NULL AND NEW.source_fingerprint IS DISTINCT FROM
      encode(sha256(convert_to(lockin.mastery_canonical(NEW.metadata),'UTF8')),'hex') THEN
   RAISE EXCEPTION 'github metadata fingerprint' USING ERRCODE='23514';
  END IF;
  IF NEW.accessible THEN NEW.synced_at:=stamp; END IF;
 ELSE
  IF NOT repo.accessible OR NOT (parent.provider_account_id IS NOT DISTINCT FROM NEW.author_account_id
     OR parent.provider_account_id IS NOT DISTINCT FROM NEW.committer_account_id
     OR parent.provider_account_id IS NOT DISTINCT FROM NEW.submitter_account_id) THEN
   RAISE EXCEPTION 'github activity attribution' USING ERRCODE='23514';
  END IF;
  IF TG_OP='UPDATE' AND (NEW.observed_at<=OLD.observed_at OR
   (to_jsonb(NEW)-ARRAY['observed_at','revision','state','merged_at','source_fingerprint'])
   IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['observed_at','revision','state','merged_at','source_fingerprint'])
   OR (OLD.state='merged' AND (NEW.state<>'merged' OR NEW.merged_at<>OLD.merged_at))) THEN
   RAISE EXCEPTION 'github activity immutable' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION lockin.guard_github() FROM PUBLIC, lockin_app;
"""

TABLES = ("integrations", "repository_links", "github_commands", "github_activities")
PORTFOLIO_CHECKS = {
    "provenance_allowed": "provenance IN ('self_reported','reviewed','assessed')",
    "verification_allowed": "verification_basis IN ('self_reported_only','project_enrollment_unverified','synthetic_rubric_approved','synthetic_rubric_pending_or_rejected','accepted_quiz_evidence')",
    "provenance_basis": """(provenance = 'assessed' AND verification_basis = 'accepted_quiz_evidence' AND evidence_id IS NOT NULL)
  OR (provenance = 'reviewed' AND verification_basis = 'synthetic_rubric_approved' AND project_artifact_id IS NOT NULL AND evidence_id IS NULL)
  OR (provenance = 'self_reported' AND verification_basis IN ('self_reported_only','project_enrollment_unverified','synthetic_rubric_pending_or_rejected') AND evidence_id IS NULL)""",
}
PORTFOLIO_GUARD = r"""
CREATE FUNCTION lockin.guard_github_portfolio() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE
 parent lockin.integrations;
 repo lockin.repository_links;
 act lockin.github_activities;
 snap jsonb:=NEW.github_snapshot;
 expected jsonb;
 stamp timestamptz:=clock_timestamp();
BEGIN
 IF TG_OP='UPDATE' THEN
  IF NEW.github_snapshot IS DISTINCT FROM OLD.github_snapshot THEN
   RAISE EXCEPTION 'github snapshot immutable' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
 END IF;
 PERFORM 1 FROM lockin.app_users WHERE id=NEW.user_id FOR NO KEY UPDATE;
 SELECT * INTO parent FROM lockin.integrations WHERE id=(snap->>'integration_id')::uuid AND user_id=NEW.user_id;
 SELECT * INTO repo FROM lockin.repository_links WHERE integration_id=parent.id AND id=(snap->>'repository_link_id')::uuid;
 IF NEW.state<>'active' OR NEW.revision<>1 OR parent.id IS NULL OR parent.revoked_at IS NOT NULL
  OR repo.id IS NULL OR NOT repo.accessible OR NOT EXISTS (
   SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id
   JOIN lockin.consents c ON c.user_id=u.id WHERE u.id=NEW.user_id AND u.status='active'
   AND r.role='student' AND c.id=parent.consent_event_id AND c.granted AND c.purpose='github_integration'
   AND c.revision=(SELECT max(revision) FROM lockin.consents WHERE user_id=u.id AND purpose=c.purpose))
 THEN RAISE EXCEPTION 'github source unavailable' USING ERRCODE='23514'; END IF;
 expected:=jsonb_build_object('source',parent.source,'integration_id',parent.id,
   'provider_account_id',parent.provider_account_id,'repository_link_id',repo.id,
   'repository',repo.metadata,'repository_revision',repo.revision,
   'repository_fingerprint',repo.source_fingerprint,
   'observed_at',to_char(repo.observed_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
   'activity',NULL);
 IF snap->'activity'<>'null'::jsonb THEN
  SELECT * INTO act FROM lockin.github_activities WHERE repository_link_id=repo.id AND id=(snap->'activity'->>'id')::uuid;
  IF act.id IS NULL THEN RAISE EXCEPTION 'github activity unavailable' USING ERRCODE='23514'; END IF;
  expected:=jsonb_set(expected,'{activity}',jsonb_build_object('id',act.id,'kind',act.kind,
    'provider_activity_id',act.provider_activity_id,'revision',act.revision,'source_fingerprint',act.source_fingerprint,
    'observed_at',to_char(act.observed_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
    'author_account_id',act.author_account_id,'committer_account_id',act.committer_account_id,
    'submitter_account_id',act.submitter_account_id,'state',act.state,
    'merged_at',to_char(act.merged_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
    'occurred_at',to_char(act.occurred_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"')));
 END IF;
 IF snap IS DISTINCT FROM expected THEN RAISE EXCEPTION 'github snapshot mismatch' USING ERRCODE='23514'; END IF;
 NEW.created_at:=stamp;
 NEW.updated_at:=stamp;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION lockin.guard_github_portfolio() FROM PUBLIC, lockin_app;
DROP TRIGGER portfolio_artifact_guard ON lockin.portfolio_artifacts;
CREATE TRIGGER portfolio_artifact_guard BEFORE INSERT ON lockin.portfolio_artifacts
 FOR EACH ROW WHEN (NEW.github_snapshot IS NULL) EXECUTE FUNCTION lockin.guard_portfolio_artifact();
CREATE TRIGGER portfolio_artifact_history BEFORE UPDATE OR DELETE ON lockin.portfolio_artifacts
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_portfolio_artifact();
CREATE TRIGGER github_portfolio_insert BEFORE INSERT ON lockin.portfolio_artifacts
 FOR EACH ROW WHEN (NEW.github_snapshot IS NOT NULL) EXECUTE FUNCTION lockin.guard_github_portfolio();
CREATE TRIGGER github_portfolio_update BEFORE UPDATE ON lockin.portfolio_artifacts
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_github_portfolio();
"""


def _portfolio_checks(up: bool) -> None:
    for key, expression in PORTFOLIO_CHECKS.items():
        name = "ck_portfolio_artifacts_" + key
        if up:
            expression = f"(github_snapshot IS NULL AND ({expression})) OR github_snapshot IS NOT NULL"
        op.execute(
            f"ALTER TABLE lockin.portfolio_artifacts DROP CONSTRAINT {name}, ADD CONSTRAINT {name} CHECK ({expression})"
        )


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(WORK_GUARD)
    op.execute(GUARDS_SQL)
    for table in TABLES:
        op.execute(f"""
        CREATE TRIGGER github_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.{table}
         FOR EACH ROW EXECUTE FUNCTION lockin.guard_github();
        CREATE TRIGGER github_truncate BEFORE TRUNCATE ON lockin.{table}
         FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_github();
        ALTER TABLE lockin.{table} ENABLE ROW LEVEL SECURITY;
        REVOKE ALL ON lockin.{table} FROM PUBLIC, lockin_app;
        """)
    op.execute(
        "ALTER TABLE lockin.portfolio_artifacts ADD COLUMN github_snapshot jsonb"
    )
    _portfolio_checks(True)
    op.execute("""ALTER TABLE lockin.portfolio_artifacts ADD CONSTRAINT ck_portfolio_artifacts_github_private CHECK (
        github_snapshot IS NULL OR (jsonb_typeof(github_snapshot)='object'
        AND octet_length(lockin.mastery_canonical(github_snapshot))<=16384
        AND evidence_id IS NULL AND project_artifact_id IS NULL AND project_enrollment_id IS NULL
        AND pinned_content_version_id IS NULL AND pinned_content_fingerprint IS NULL
        AND provenance='external_metadata' AND verification_basis='synthetic_github_observation'
        AND visibility='private' AND publication_intent='private'))""")
    op.execute(PORTFOLIO_GUARD)


def downgrade() -> None:
    # Disposable fixtures only. Refuse to discard historical portfolio snapshots.
    op.execute("""
    DROP TRIGGER github_portfolio_insert ON lockin.portfolio_artifacts;
    DROP TRIGGER github_portfolio_update ON lockin.portfolio_artifacts;
    DROP TRIGGER portfolio_artifact_guard ON lockin.portfolio_artifacts;
    DROP TRIGGER portfolio_artifact_history ON lockin.portfolio_artifacts;
    DROP FUNCTION lockin.guard_github_portfolio();
    CREATE TRIGGER portfolio_artifact_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.portfolio_artifacts
     FOR EACH ROW EXECUTE FUNCTION lockin.guard_portfolio_artifact();
    """)
    _portfolio_checks(False)
    op.execute("ALTER TABLE lockin.portfolio_artifacts DROP COLUMN github_snapshot")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE lockin.{table}")
    op.execute("DROP FUNCTION lockin.guard_github()")
    op.execute(
        WORK_GUARD.replace(
            "CASE WHEN TG_TABLE_NAME='jobs' AND to_jsonb(NEW)->>'kind'='github.sync' THEN interval '24 hours' ELSE interval '300 seconds' END",
            "interval '300 seconds'",
        )
    )
