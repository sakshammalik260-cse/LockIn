-- LockIn proposed baseline schema (PostgreSQL + pgvector). Review before migration.

-- No direct browser DB access. Separate API, scorer, worker, migration roles; grant explicitly.

BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS lockin;

REVOKE ALL ON SCHEMA lockin FROM PUBLIC;

SET LOCAL search_path = lockin, public;

-- identity: Map verified external auth subject; never store passwords.

CREATE TABLE app_users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  auth_subject text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);

-- identity: Pilot limited to confirmed adults; preferences are private.

CREATE TABLE profiles (
  user_id uuid PRIMARY KEY REFERENCES app_users(id) ON DELETE CASCADE,
  display_name text NOT NULL,
  timezone text NOT NULL DEFAULT 'Asia/Kolkata',
  locale text NOT NULL DEFAULT 'en',
  education_year smallint CHECK (education_year BETWEEN 1 AND 4),
  adult_confirmed boolean NOT NULL DEFAULT false,
  preferences jsonb NOT NULL DEFAULT '{}',
  availability_revision int NOT NULL DEFAULT 0
);

-- identity: 

CREATE TABLE user_roles (
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  role text CHECK (role IN ('student','author','reviewer','admin','campus')),
  PRIMARY KEY(user_id,role)
);

-- identity: Append-only grant/revocation history; latest event controls use.

CREATE TABLE consents (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  purpose text NOT NULL,
  policy_version text NOT NULL,
  granted boolean NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now()
);

-- campus: 

CREATE TABLE institutions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL,
  slug text UNIQUE NOT NULL
);

-- campus: 

CREATE TABLE memberships (
  institution_id uuid REFERENCES institutions(id),
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  cohort text NOT NULL,
  membership_role text NOT NULL CHECK(membership_role IN ('student','coordinator')),
  PRIMARY KEY(institution_id,user_id)
);

-- catalog: 

CREATE TABLE skills (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug text UNIQUE NOT NULL,
  title text NOT NULL,
  description text NOT NULL DEFAULT ''
);

-- catalog: 

CREATE TABLE graph_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version int UNIQUE NOT NULL,
  state text NOT NULL CHECK(state IN ('draft','published','retired')),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- catalog: Validate DAG transactionally before publish.

CREATE TABLE skill_edges (
  graph_id uuid REFERENCES graph_versions(id),
  prerequisite_id uuid REFERENCES skills(id),
  skill_id uuid REFERENCES skills(id),
  PRIMARY KEY(graph_id,prerequisite_id,skill_id),
  CHECK(prerequisite_id<>skill_id)
);

-- catalog: 

CREATE TABLE career_roles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug text UNIQUE NOT NULL,
  title text NOT NULL,
  description text NOT NULL
);

-- catalog: 

CREATE TABLE role_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  role_id uuid NOT NULL REFERENCES career_roles(id),
  graph_id uuid NOT NULL REFERENCES graph_versions(id),
  version int NOT NULL,
  state text NOT NULL CHECK(state IN ('draft','published','retired')),
  UNIQUE(role_id,version)
);

-- catalog: 

CREATE TABLE role_requirements (
  role_version_id uuid REFERENCES role_versions(id),
  skill_id uuid REFERENCES skills(id),
  weight numeric NOT NULL CHECK(weight>0),
  target numeric NOT NULL CHECK(target>0 AND target<=1),
  semester smallint NOT NULL CHECK(semester BETWEEN 1 AND 8),
  effort_minutes int NOT NULL CHECK(effort_minutes>0),
  PRIMARY KEY(role_version_id,skill_id)
);

-- learning: 

CREATE TABLE enrollments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  role_version_id uuid NOT NULL REFERENCES role_versions(id),
  active boolean NOT NULL DEFAULT true,
  started_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX one_active_enrollment ON enrollments(user_id) WHERE active;

-- learning: 

CREATE TABLE career_explorations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  answers jsonb NOT NULL,
  recommendations jsonb NOT NULL,
  algorithm_version text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- catalog: 

CREATE TABLE content_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind text NOT NULL CHECK(kind IN ('lesson','video','visualizer','quiz','problem','paper','project','interview')),
  slug text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- catalog: Published payload immutable; retire and publish a new version atomically.

CREATE TABLE content_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id uuid NOT NULL REFERENCES content_items(id),
  version int NOT NULL,
  title text NOT NULL,
  body jsonb NOT NULL,
  source_url text,
  license text NOT NULL,
  state text NOT NULL CHECK(state IN ('draft','review','approved','published','retired')),
  author_id uuid REFERENCES app_users(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(item_id,version)
);

CREATE UNIQUE INDEX one_published_content ON content_versions(item_id) WHERE state='published';

-- catalog: 

CREATE TABLE content_skills (
  content_version_id uuid REFERENCES content_versions(id),
  skill_id uuid REFERENCES skills(id),
  weight numeric NOT NULL DEFAULT 1 CHECK(weight>0),
  PRIMARY KEY(content_version_id,skill_id)
);

-- catalog: 

CREATE TABLE content_reviews (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version_id uuid NOT NULL REFERENCES content_versions(id),
  reviewer_id uuid REFERENCES app_users(id) ON DELETE SET NULL,
  decision text NOT NULL CHECK(decision IN ('approve','reject')),
  notes text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- catalog: 

CREATE TABLE assets (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version_id uuid NOT NULL REFERENCES content_versions(id),
  kind text NOT NULL,
  object_key text NOT NULL UNIQUE,
  mime_type text NOT NULL,
  sha256 text NOT NULL,
  license text NOT NULL
);

-- private: Only scorer/content reviewers; never catalog API.

CREATE TABLE question_keys (
  version_id uuid PRIMARY KEY REFERENCES content_versions(id),
  scoring_spec jsonb NOT NULL
);

-- private: 

CREATE TABLE judge_cases (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version_id uuid NOT NULL REFERENCES content_versions(id),
  ordinal int NOT NULL,
  is_public boolean NOT NULL DEFAULT false,
  input text NOT NULL,
  expected_output text NOT NULL,
  UNIQUE(version_id,ordinal)
);

-- learning: 

CREATE TABLE lesson_progress (
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  version_id uuid REFERENCES content_versions(id),
  status text NOT NULL CHECK(status IN ('started','completed')),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(user_id,version_id)
);

-- learning: 

CREATE TABLE attempts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  version_id uuid NOT NULL REFERENCES content_versions(id),
  mode text NOT NULL CHECK(mode IN ('practice','diagnostic','independent','revision')),
  answer jsonb NOT NULL,
  hints_used int NOT NULL DEFAULT 0 CHECK(hints_used>=0),
  independent boolean NOT NULL DEFAULT false,
  state text NOT NULL CHECK(state IN ('queued','graded','failed')),
  score numeric CHECK(score BETWEEN 0 AND 1),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- learning: 

CREATE TABLE code_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  version_id uuid NOT NULL REFERENCES content_versions(id),
  attempt_id uuid UNIQUE REFERENCES attempts(id) ON DELETE CASCADE,
  mode text NOT NULL CHECK(mode IN ('custom','sample','submit')),
  language text NOT NULL,
  source_key text NOT NULL,
  state text NOT NULL CHECK(state IN ('queued','running','succeeded','failed','cancelled')),
  verdict text,
  public_result jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- learning: Server-authoritative evidence only; no client/LLM writes.

CREATE TABLE evidence_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  skill_id uuid NOT NULL REFERENCES skills(id),
  attempt_id uuid REFERENCES attempts(id) ON DELETE CASCADE,
  source_type text NOT NULL CHECK(source_type IN ('assessment','judge','project_review')),
  source_id uuid NOT NULL,
  item_id uuid REFERENCES content_items(id),
  correct boolean NOT NULL,
  independent boolean NOT NULL,
  occurred_at timestamptz NOT NULL,
  event_seq bigint GENERATED ALWAYS AS IDENTITY,
  UNIQUE(user_id,skill_id,source_type,source_id)
);

-- intelligence: 

CREATE TABLE model_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  family text NOT NULL,
  version text NOT NULL,
  config jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(family,version)
);

-- intelligence: 

CREATE TABLE skill_estimates (
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  skill_id uuid REFERENCES skills(id),
  model_id uuid REFERENCES model_versions(id),
  probability numeric CHECK(probability BETWEEN 0 AND 1),
  evidence_count int NOT NULL CHECK(evidence_count>=0),
  distinct_items int NOT NULL CHECK(distinct_items>=0),
  last_event_seq bigint NOT NULL DEFAULT 0,
  last_evidence_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(user_id,skill_id,model_id)
);

-- intelligence: 

CREATE TABLE revision_states (
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  skill_id uuid REFERENCES skills(id),
  due_at timestamptz NOT NULL,
  interval_days int NOT NULL CHECK(interval_days>=1),
  last_event_id uuid REFERENCES evidence_events(id) ON DELETE SET NULL,
  algorithm_version text NOT NULL,
  PRIMARY KEY(user_id,skill_id)
);

-- planning: 

CREATE TABLE availability (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  weekday smallint NOT NULL CHECK(weekday BETWEEN 0 AND 6),
  start_local time NOT NULL,
  end_local time NOT NULL,
  CHECK(start_local<end_local)
);

-- planning: 

CREATE TABLE commitments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  kind text NOT NULL CHECK(kind IN ('class','exam','rest','personal','deadline')),
  title text NOT NULL,
  starts_at timestamptz NOT NULL,
  ends_at timestamptz NOT NULL,
  CHECK(starts_at<ends_at)
);

-- planning: 

CREATE TABLE plan_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  enrollment_id uuid NOT NULL REFERENCES enrollments(id) ON DELETE CASCADE,
  graph_id uuid NOT NULL REFERENCES graph_versions(id),
  model_id uuid REFERENCES model_versions(id),
  version int NOT NULL,
  state text NOT NULL CHECK(state IN ('draft','active','superseded')),
  reason text NOT NULL,
  input_hash text NOT NULL,
  unscheduled_skill_ids uuid[] NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(user_id,version)
);

CREATE UNIQUE INDEX one_active_plan ON plan_versions(user_id) WHERE state='active';

-- planning: 

CREATE TABLE plan_tasks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  plan_id uuid NOT NULL REFERENCES plan_versions(id) ON DELETE CASCADE,
  skill_id uuid REFERENCES skills(id),
  version_id uuid REFERENCES content_versions(id),
  kind text NOT NULL,
  starts_at timestamptz NOT NULL,
  ends_at timestamptz NOT NULL,
  state text NOT NULL CHECK(state IN ('pending','done','skipped')),
  reason text NOT NULL,
  CHECK(starts_at<ends_at)
);

-- intelligence: 

CREATE TABLE weekly_reports (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  week_start date NOT NULL,
  model_id uuid REFERENCES model_versions(id),
  revision int NOT NULL DEFAULT 1,
  breakdown jsonb NOT NULL,
  score numeric CHECK(score BETWEEN 0 AND 100),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(user_id,week_start,revision)
);

-- campus: 

CREATE TABLE curriculum_subjects (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  institution_id uuid REFERENCES institutions(id),
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  title text NOT NULL,
  term smallint CHECK(term BETWEEN 1 AND 8),
  version int NOT NULL DEFAULT 1,
  CHECK((institution_id IS NULL)<>(user_id IS NULL))
);

-- campus: 

CREATE TABLE subject_skills (
  subject_id uuid REFERENCES curriculum_subjects(id) ON DELETE CASCADE,
  skill_id uuid REFERENCES skills(id),
  PRIMARY KEY(subject_id,skill_id)
);

-- mentor: 

CREATE TABLE conversations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  mode text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- mentor: 

CREATE TABLE messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  speaker text NOT NULL CHECK(speaker IN ('user','assistant')),
  body text NOT NULL,
  client_message_id uuid,
  citations jsonb NOT NULL DEFAULT '[]',
  model_id uuid REFERENCES model_versions(id),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- career: 

CREATE TABLE switch_previews (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  role_version_id uuid NOT NULL REFERENCES role_versions(id),
  input_hash text NOT NULL,
  result jsonb NOT NULL,
  expires_at timestamptz NOT NULL,
  confirmed_at timestamptz
);

-- mentor: 768 dimensions proposed; select compatible embedding configuration before migration.

CREATE TABLE document_chunks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version_id uuid NOT NULL REFERENCES content_versions(id),
  ordinal int NOT NULL,
  section_label text NOT NULL,
  body text NOT NULL,
  embedding_model text NOT NULL,
  embedding vector(768),
  UNIQUE(version_id,ordinal,embedding_model)
);

-- career: 

CREATE TABLE project_enrollments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  version_id uuid NOT NULL REFERENCES content_versions(id),
  state text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- career: 

CREATE TABLE project_artifacts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  enrollment_id uuid NOT NULL REFERENCES project_enrollments(id) ON DELETE CASCADE,
  milestone_key text NOT NULL,
  object_key text,
  external_url text,
  submitted_at timestamptz NOT NULL DEFAULT now(),
  review jsonb,
  reviewer_id uuid REFERENCES app_users(id) ON DELETE SET NULL
);

-- career: 

CREATE TABLE integrations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  provider text NOT NULL,
  encrypted_token_ref text NOT NULL,
  scopes text[] NOT NULL,
  revoked_at timestamptz,
  UNIQUE(user_id,provider)
);

-- career: 

CREATE TABLE repository_links (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  integration_id uuid NOT NULL REFERENCES integrations(id) ON DELETE CASCADE,
  provider_repo_id text NOT NULL,
  metadata jsonb NOT NULL,
  synced_at timestamptz,
  UNIQUE(integration_id,provider_repo_id)
);

-- career: 

CREATE TABLE interview_sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  role_version_id uuid REFERENCES role_versions(id),
  kind text NOT NULL CHECK(kind IN ('technical','hr')),
  state text NOT NULL,
  feedback jsonb,
  transcript_key text,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- career: 

CREATE TABLE opportunities (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  title text NOT NULL,
  kind text NOT NULL,
  source_url text NOT NULL UNIQUE,
  eligibility jsonb NOT NULL,
  closes_at timestamptz,
  checked_at timestamptz NOT NULL,
  state text NOT NULL CHECK(state IN ('draft','published','expired'))
);

-- career: 

CREATE TABLE saved_opportunities (
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  opportunity_id uuid REFERENCES opportunities(id),
  PRIMARY KEY(user_id,opportunity_id)
);

-- career: 

CREATE TABLE portfolio_artifacts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  title text NOT NULL,
  evidence_id uuid REFERENCES evidence_events(id) ON DELETE SET NULL,
  project_artifact_id uuid REFERENCES project_artifacts(id) ON DELETE SET NULL,
  description text NOT NULL,
  visibility text NOT NULL DEFAULT 'private' CHECK(visibility IN ('private','shared')),
  provenance text NOT NULL CHECK(provenance IN ('self_reported','reviewed','assessed'))
);

-- career: 

CREATE TABLE share_links (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  artifact_id uuid NOT NULL REFERENCES portfolio_artifacts(id) ON DELETE CASCADE,
  token_hash text UNIQUE NOT NULL,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz
);

-- career: 

CREATE TABLE resume_drafts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  body jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- community: 

CREATE TABLE peer_profiles (
  user_id uuid PRIMARY KEY REFERENCES app_users(id) ON DELETE CASCADE,
  opted_in boolean NOT NULL DEFAULT false,
  interests text[] NOT NULL DEFAULT '{}',
  availability jsonb NOT NULL DEFAULT '{}'
);

-- community: 

CREATE TABLE peer_requests (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  sender_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  recipient_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  state text NOT NULL CHECK(state IN ('pending','accepted','declined','cancelled')),
  CHECK(sender_id<>recipient_id),
  UNIQUE(sender_id,recipient_id)
);

-- community: 

CREATE TABLE peer_blocks (
  blocker_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  blocked_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  PRIMARY KEY(blocker_id,blocked_id),
  CHECK(blocker_id<>blocked_id)
);

-- community: 

CREATE TABLE peer_reports (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  reporter_id uuid REFERENCES app_users(id) ON DELETE SET NULL,
  reported_id uuid REFERENCES app_users(id) ON DELETE SET NULL,
  reason text NOT NULL,
  state text NOT NULL DEFAULT 'open',
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ops: 

CREATE TABLE notifications (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  kind text NOT NULL,
  payload jsonb NOT NULL,
  due_at timestamptz NOT NULL,
  read_at timestamptz,
  state text NOT NULL DEFAULT 'pending'
);

-- ops: 

CREATE TABLE subscriptions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  provider_ref text UNIQUE NOT NULL,
  state text NOT NULL,
  plan_code text NOT NULL,
  period_end timestamptz
);

-- ops: 

CREATE TABLE jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  kind text NOT NULL,
  payload jsonb NOT NULL,
  state text NOT NULL CHECK(state IN ('queued','running','succeeded','failed','cancelled')),
  attempts int NOT NULL DEFAULT 0,
  run_after timestamptz NOT NULL DEFAULT now(),
  lease_until timestamptz,
  result_ref jsonb,
  error_code text,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ops: 

CREATE TABLE outbox (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  event_type text NOT NULL,
  aggregate_id uuid NOT NULL,
  payload jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  delivered_at timestamptz
);

-- ops: 

CREATE TABLE idempotency_keys (
  user_id uuid REFERENCES app_users(id) ON DELETE CASCADE,
  route text NOT NULL,
  key text NOT NULL,
  request_hash text NOT NULL,
  response_status int,
  response_body jsonb,
  expires_at timestamptz NOT NULL,
  PRIMARY KEY(user_id,route,key)
);

-- ops: 

CREATE TABLE audit_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_id uuid REFERENCES app_users(id) ON DELETE SET NULL,
  action text NOT NULL,
  target_type text NOT NULL,
  target_id uuid,
  metadata jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ops: 

CREATE TABLE provider_events (
  provider text NOT NULL,
  event_id text NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(provider,event_id)
);

-- ops: 

CREATE TABLE usage_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid REFERENCES app_users(id) ON DELETE SET NULL,
  provider text NOT NULL,
  request_key text NOT NULL UNIQUE,
  input_tokens int NOT NULL DEFAULT 0,
  output_tokens int NOT NULL DEFAULT 0,
  estimated_cost_inr numeric NOT NULL CHECK(estimated_cost_inr>=0),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX one_independent_item ON evidence_events(user_id,skill_id,item_id) WHERE independent AND item_id IS NOT NULL;

CREATE UNIQUE INDEX mentor_client_message ON messages(conversation_id,client_message_id) WHERE client_message_id IS NOT NULL;

CREATE INDEX evidence_replay ON evidence_events(user_id,skill_id,occurred_at,event_seq);

CREATE INDEX attempts_user_time ON attempts(user_id,created_at DESC);

CREATE INDEX jobs_claim ON jobs(state,run_after,lease_until);

CREATE INDEX outbox_pending ON outbox(created_at) WHERE delivered_at IS NULL;

CREATE INDEX revision_due ON revision_states(user_id,due_at);

CREATE INDEX content_lookup ON content_versions(item_id,state);

CREATE INDEX messages_thread ON messages(conversation_id,created_at);

CREATE INDEX plans_tasks_time ON plan_tasks(plan_id,starts_at);

REVOKE ALL ON ALL TABLES IN SCHEMA lockin FROM PUBLIC;

REVOKE ALL ON ALL SEQUENCES IN SCHEMA lockin FROM PUBLIC;

COMMIT;
