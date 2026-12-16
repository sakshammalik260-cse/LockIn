"""FR-05/09/29/NFR-09: internal synthetic governance, never production activation."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE lockin.content_reviews (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	version_id UUID NOT NULL,
	reviewer_id UUID,
	content_revision BIGINT NOT NULL,
	fingerprint TEXT NOT NULL,
	decision TEXT NOT NULL,
	notes TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_content_reviews PRIMARY KEY (id),
	CONSTRAINT uq_content_reviews_version_id UNIQUE (version_id, content_revision),
	CONSTRAINT ck_content_reviews_revision_positive CHECK (content_revision > 0),
	CONSTRAINT ck_content_reviews_fingerprint_valid CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_content_reviews_decision_allowed CHECK (decision IN ('approve','reject')),
	CONSTRAINT ck_content_reviews_notes_bounded CHECK (char_length(notes) <= 10000),
	CONSTRAINT fk_content_reviews_version_id_content_versions FOREIGN KEY(version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_content_reviews_reviewer_id_app_users FOREIGN KEY(reviewer_id) REFERENCES lockin.app_users (id) ON DELETE SET NULL
);

CREATE INDEX ix_content_reviews_reviewer_id ON lockin.content_reviews (reviewer_id);

CREATE TABLE lockin.assets (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	version_id UUID NOT NULL,
	kind TEXT NOT NULL,
	object_key TEXT NOT NULL,
	mime_type TEXT NOT NULL,
	sha256 TEXT NOT NULL,
	license TEXT NOT NULL,
	source_url TEXT,
	source_identifier TEXT,
	CONSTRAINT pk_assets PRIMARY KEY (id),
	CONSTRAINT ck_assets_kind_allowed CHECK (kind IN ('image','diagram','document','video_reference','attachment')),
	CONSTRAINT ck_assets_object_key_bounded CHECK (char_length(object_key) BETWEEN 1 AND 512),
	CONSTRAINT ck_assets_mime_bounded CHECK (char_length(mime_type) BETWEEN 1 AND 100),
	CONSTRAINT ck_assets_checksum_valid CHECK (sha256 ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_assets_license_bounded CHECK (char_length(license) BETWEEN 1 AND 200 AND license ~ '[^[:space:]]'),
	CONSTRAINT ck_assets_source_identifier_bounded CHECK (source_identifier IS NULL OR char_length(source_identifier) BETWEEN 1 AND 200),
	CONSTRAINT ck_assets_source_url_bounded CHECK (source_url IS NULL OR (char_length(source_url) BETWEEN 1 AND 2048 AND source_url ~ '^https://[^[:space:]]+$')),
	CONSTRAINT fk_assets_version_id_content_versions FOREIGN KEY(version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION,
	CONSTRAINT uq_assets_object_key UNIQUE (object_key)
);

CREATE INDEX ix_assets_version_id ON lockin.assets (version_id);

CREATE TABLE lockin.question_keys (
	version_id UUID NOT NULL,
	scoring_spec JSONB NOT NULL,
	CONSTRAINT pk_question_keys PRIMARY KEY (version_id),
	CONSTRAINT ck_question_keys_spec_object CHECK (jsonb_typeof(scoring_spec)='object'),
	CONSTRAINT fk_question_keys_version_id_content_versions FOREIGN KEY(version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION
);

CREATE TABLE lockin.judge_cases (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	version_id UUID NOT NULL,
	ordinal INTEGER NOT NULL,
	is_public BOOLEAN DEFAULT false NOT NULL,
	input TEXT NOT NULL,
	expected_output TEXT NOT NULL,
	weight NUMERIC(12, 6) DEFAULT 1 NOT NULL,
	CONSTRAINT pk_judge_cases PRIMARY KEY (id),
	CONSTRAINT uq_judge_cases_version_id UNIQUE (version_id, ordinal),
	CONSTRAINT ck_judge_cases_ordinal_bounded CHECK (ordinal BETWEEN 0 AND 63),
	CONSTRAINT ck_judge_cases_payload_bounded CHECK (octet_length(input) <= 32768 AND octet_length(expected_output) <= 32768),
	CONSTRAINT ck_judge_cases_weight_bounded CHECK (weight BETWEEN 0.000001 AND 999999.999999),
	CONSTRAINT fk_judge_cases_version_id_content_versions FOREIGN KEY(version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION
);

ALTER TABLE lockin.content_versions ADD COLUMN review_revision BIGINT, ADD COLUMN review_fingerprint TEXT;

ALTER TABLE lockin.content_versions DROP CONSTRAINT ck_content_versions_draft_only;

ALTER TABLE lockin.content_versions ADD CONSTRAINT ck_content_versions_state_allowed CHECK(state IN ('draft','review','approved','published','retired'));

ALTER TABLE lockin.content_versions ADD CONSTRAINT ck_content_versions_review_binding CHECK ((state='draft' AND review_revision IS NULL AND review_fingerprint IS NULL) OR (state<>'draft' AND review_revision IS NOT NULL AND review_fingerprint IS NOT NULL AND review_revision BETWEEN 1 AND revision AND review_fingerprint ~ '^[0-9a-f]{64}$'));
""")
    op.execute("""
CREATE FUNCTION lockin.content_fingerprint(version_uuid uuid) RETURNS text
LANGUAGE SQL STABLE SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
 SELECT encode(sha256(convert_to(jsonb_build_object(
  'id',v.id,'item_id',v.item_id,'version',v.version,'kind',i.kind,'slug',i.slug,
  'author_id',v.author_id,'title',v.title,'body',v.body,'license',v.license,'source_url',v.source_url,
  'skills',coalesce((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.skill_id) FROM lockin.content_skills s WHERE s.content_version_id=v.id),'[]'::jsonb),
  'assets',coalesce((SELECT jsonb_agg(to_jsonb(a) ORDER BY a.object_key) FROM lockin.assets a WHERE a.version_id=v.id),'[]'::jsonb),
  'scoring_spec',(SELECT k.scoring_spec FROM lockin.question_keys k WHERE k.version_id=v.id),
  'judge_cases',coalesce((SELECT jsonb_agg(to_jsonb(j) ORDER BY j.ordinal) FROM lockin.judge_cases j WHERE j.version_id=v.id),'[]'::jsonb)
 )::text,'UTF8')),'hex')
 FROM lockin.content_versions v JOIN lockin.content_items i ON i.id=v.item_id WHERE v.id=version_uuid
$$;

CREATE OR REPLACE FUNCTION lockin.guard_content_version() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE unchanged boolean; approval boolean;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'content history cannot be deleted' USING ERRCODE='23514'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.state<>'draft' OR NEW.revision<>1 OR NEW.review_revision IS NOT NULL OR NEW.review_fingerprint IS NOT NULL THEN
   RAISE EXCEPTION 'content starts draft at revision one' USING ERRCODE='23514';
  END IF;
  NEW.created_at := clock_timestamp(); RETURN NEW;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id OR NEW.item_id IS DISTINCT FROM OLD.item_id
 OR NEW.version IS DISTINCT FROM OLD.version OR NEW.created_at IS DISTINCT FROM OLD.created_at
 OR NEW.body->'graph_id' IS DISTINCT FROM OLD.body->'graph_id'
 OR (NEW.author_id IS DISTINCT FROM OLD.author_id AND NEW.author_id IS NOT NULL)
 OR OLD.revision=9223372036854775807 OR NEW.revision<>OLD.revision+1 THEN
  RAISE EXCEPTION 'immutable identity or invalid revision' USING ERRCODE='23514';
 END IF;
 unchanged := ROW(NEW.title,NEW.body,NEW.source_url,NEW.license,NEW.author_id)
  IS NOT DISTINCT FROM ROW(OLD.title,OLD.body,OLD.source_url,OLD.license,OLD.author_id);
 IF OLD.state IN ('draft','review','approved') AND NEW.state='draft' THEN
  IF NEW.review_revision IS NOT NULL OR NEW.review_fingerprint IS NOT NULL THEN
   RAISE EXCEPTION 'draft must clear approval' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
 END IF;
 IF NOT unchanged THEN RAISE EXCEPTION 'reviewed material is immutable' USING ERRCODE='23514'; END IF;
 IF OLD.state='draft' AND NEW.state='review' THEN
  IF NEW.review_revision IS DISTINCT FROM NEW.revision OR NEW.review_fingerprint IS DISTINCT FROM lockin.content_fingerprint(OLD.id) THEN
   RAISE EXCEPTION 'submission binding required' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
 END IF;
 IF NEW.review_revision IS DISTINCT FROM OLD.review_revision OR NEW.review_fingerprint IS DISTINCT FROM OLD.review_fingerprint THEN
  RAISE EXCEPTION 'immutable submission binding' USING ERRCODE='23514';
 END IF;
 SELECT EXISTS(SELECT 1 FROM lockin.content_reviews r WHERE r.version_id=OLD.id
  AND r.content_revision=OLD.review_revision AND r.fingerprint=OLD.review_fingerprint AND r.decision='approve') INTO approval;
 IF ((OLD.state='review' AND NEW.state='approved') OR (OLD.state IN ('approved','retired') AND NEW.state='published'))
 AND approval AND OLD.review_fingerprint=lockin.content_fingerprint(OLD.id) THEN RETURN NEW; END IF;
 IF OLD.state='published' AND NEW.state='retired' THEN RETURN NEW; END IF;
 RAISE EXCEPTION 'invalid content transition or approval' USING ERRCODE='23514';
END $$;

CREATE FUNCTION lockin.guard_content_review() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE v record;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'review history is append only' USING ERRCODE='23514'; END IF;
 SELECT * INTO v FROM lockin.content_versions WHERE id=NEW.version_id FOR NO KEY UPDATE;
 IF v.state IS DISTINCT FROM 'review' OR v.author_id IS NULL OR NEW.reviewer_id IS NULL OR v.author_id=NEW.reviewer_id
 OR NEW.content_revision IS DISTINCT FROM v.review_revision OR v.revision IS DISTINCT FROM v.review_revision
 OR NEW.fingerprint IS DISTINCT FROM v.review_fingerprint OR NEW.fingerprint IS DISTINCT FROM lockin.content_fingerprint(v.id)
 OR NOT EXISTS(SELECT 1 FROM lockin.app_users u WHERE u.id=NEW.reviewer_id AND u.status='active')
 OR NOT EXISTS(SELECT 1 FROM lockin.user_roles r WHERE r.user_id=NEW.reviewer_id AND r.role IN ('reviewer','admin')) THEN
  RAISE EXCEPTION 'independent eligible reviewer and exact submission required' USING ERRCODE='23514';
 END IF;
 NEW.created_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE TRIGGER content_review_append_only BEFORE INSERT OR UPDATE OR DELETE ON lockin.content_reviews
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_content_review();

CREATE FUNCTION lockin.guard_governance_material() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE parent_id uuid; parent_state text; parent_kind text;
BEGIN
 IF TG_OP='UPDATE' THEN RAISE EXCEPTION 'replace draft material' USING ERRCODE='23514'; END IF;
 IF TG_OP='DELETE' THEN parent_id:=OLD.version_id; ELSE parent_id:=NEW.version_id; END IF;
 SELECT v.state,i.kind INTO parent_state,parent_kind FROM lockin.content_versions v
  JOIN lockin.content_items i ON i.id=v.item_id WHERE v.id=parent_id FOR NO KEY UPDATE OF v;
 IF parent_state IS DISTINCT FROM 'draft' THEN RAISE EXCEPTION 'material requires draft' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='question_keys' AND parent_kind NOT IN ('quiz','problem','project','interview') THEN
  RAISE EXCEPTION 'invalid assessment content kind' USING ERRCODE='23514';
 END IF;
 IF TG_TABLE_NAME='judge_cases' AND parent_kind<>'problem' THEN
  RAISE EXCEPTION 'judge cases require a problem' USING ERRCODE='23514';
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE TRIGGER asset_draft_only BEFORE INSERT OR UPDATE OR DELETE ON lockin.assets FOR EACH ROW EXECUTE FUNCTION lockin.guard_governance_material();
CREATE TRIGGER question_key_draft_only BEFORE INSERT OR UPDATE OR DELETE ON lockin.question_keys FOR EACH ROW EXECUTE FUNCTION lockin.guard_governance_material();
CREATE TRIGGER judge_case_draft_only BEFORE INSERT OR UPDATE OR DELETE ON lockin.judge_cases FOR EACH ROW EXECUTE FUNCTION lockin.guard_governance_material();
ALTER TABLE lockin.content_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.question_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.judge_cases ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.content_reviews,lockin.assets,lockin.question_keys,lockin.judge_cases FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.content_fingerprint(uuid),lockin.guard_content_review(),lockin.guard_governance_material(),lockin.guard_content_version() FROM PUBLIC,lockin_app;
""")


def downgrade() -> None:
    # Refuse implicit reclassification of reviewed/published history as a draft.
    op.execute("""
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM lockin.content_versions WHERE state<>'draft') THEN
  RAISE EXCEPTION '0009 downgrade requires draft-only content; preserve reviewed history';
 END IF;
END $$;
CREATE OR REPLACE FUNCTION lockin.guard_content_version() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF TG_OP='DELETE' THEN
  RAISE EXCEPTION 'content versions cannot be deleted' USING ERRCODE='23514';
 END IF;
 IF NEW.state <> 'draft' THEN
  RAISE EXCEPTION 'content is draft only' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.revision <> 1 THEN
   RAISE EXCEPTION 'draft must start at revision one' USING ERRCODE='23514';
  END IF;
  NEW.created_at := clock_timestamp();
  RETURN NEW;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id OR NEW.item_id IS DISTINCT FROM OLD.item_id
 OR NEW.version IS DISTINCT FROM OLD.version OR NEW.created_at IS DISTINCT FROM OLD.created_at
 OR NEW.body->'graph_id' IS DISTINCT FROM OLD.body->'graph_id'
 OR (NEW.author_id IS DISTINCT FROM OLD.author_id AND NEW.author_id IS NOT NULL) THEN
  RAISE EXCEPTION 'immutable content provenance or graph' USING ERRCODE='23514';
 END IF;
 IF OLD.revision=9223372036854775807 OR NEW.revision <> OLD.revision+1 THEN
  RAISE EXCEPTION 'draft requires next revision' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;

ALTER TABLE lockin.content_versions DROP CONSTRAINT ck_content_versions_review_binding;
ALTER TABLE lockin.content_versions DROP CONSTRAINT ck_content_versions_state_allowed;
ALTER TABLE lockin.content_versions DROP COLUMN review_revision, DROP COLUMN review_fingerprint;
ALTER TABLE lockin.content_versions ADD CONSTRAINT ck_content_versions_draft_only CHECK(state='draft');
DROP FUNCTION lockin.content_fingerprint(uuid);
DROP TABLE lockin.judge_cases;
DROP TABLE lockin.question_keys;
DROP TABLE lockin.assets;
DROP TABLE lockin.content_reviews;
DROP FUNCTION lockin.guard_governance_material();
DROP FUNCTION lockin.guard_content_review();
""")
