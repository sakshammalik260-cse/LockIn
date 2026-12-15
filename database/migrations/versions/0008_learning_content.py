"""FR-05/06/17/NFR-01/06/09: draft-only learning content; no review or activation."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE lockin.content_items (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	kind TEXT NOT NULL,
	slug TEXT COLLATE "C" NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_content_items PRIMARY KEY (id),
	CONSTRAINT ck_content_items_kind_allowed CHECK (kind IN ('lesson','video','visualizer','quiz','problem','paper','project','interview')),
	CONSTRAINT ck_content_items_slug_canonical CHECK (char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
	CONSTRAINT uq_content_items_slug UNIQUE (slug)
);

CREATE TABLE lockin.content_versions (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	item_id UUID NOT NULL,
	version INTEGER NOT NULL,
	revision BIGINT DEFAULT 1 NOT NULL,
	title TEXT NOT NULL,
	body JSONB NOT NULL,
	source_url TEXT,
	license TEXT NOT NULL,
	state TEXT DEFAULT 'draft' NOT NULL,
	author_id UUID,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_content_versions PRIMARY KEY (id),
	CONSTRAINT uq_content_versions_item_id UNIQUE (item_id, version),
	CONSTRAINT ck_content_versions_version_positive CHECK (version > 0),
	CONSTRAINT ck_content_versions_revision_positive CHECK (revision >= 1),
	CONSTRAINT ck_content_versions_draft_only CHECK (state = 'draft'),
	CONSTRAINT ck_content_versions_title_bounded CHECK (char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'),
	CONSTRAINT ck_content_versions_license_bounded CHECK (char_length(license) BETWEEN 1 AND 200 AND license ~ '[^[:space:]]'),
	CONSTRAINT ck_content_versions_source_url_bounded CHECK (source_url IS NULL OR (char_length(source_url) BETWEEN 1 AND 2048 AND source_url ~ '^https://[^[:space:]]+$')),
	CONSTRAINT ck_content_versions_body_object CHECK (jsonb_typeof(body) = 'object'),
	CONSTRAINT fk_content_versions_item_id_content_items FOREIGN KEY(item_id) REFERENCES lockin.content_items (id) ON DELETE NO ACTION,
	CONSTRAINT fk_content_versions_author_id_app_users FOREIGN KEY(author_id) REFERENCES lockin.app_users (id) ON DELETE SET NULL
);

CREATE INDEX content_lookup ON lockin.content_versions (item_id, state);

CREATE INDEX ix_content_versions_author_id ON lockin.content_versions (author_id);

CREATE UNIQUE INDEX one_published_content ON lockin.content_versions (item_id) WHERE state='published';

CREATE TABLE lockin.content_skills (
	content_version_id UUID NOT NULL,
	skill_id UUID NOT NULL,
	weight NUMERIC(12, 6) DEFAULT 1 NOT NULL,
	CONSTRAINT pk_content_skills PRIMARY KEY (content_version_id, skill_id),
	CONSTRAINT ck_content_skills_weight_bounded CHECK (weight BETWEEN 0.000001 AND 999999.999999),
	CONSTRAINT fk_content_skills_content_version_id_content_versions FOREIGN KEY(content_version_id) REFERENCES lockin.content_versions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_content_skills_skill_id_skills FOREIGN KEY(skill_id) REFERENCES lockin.skills (id) ON DELETE NO ACTION
);

CREATE INDEX ix_content_skills_skill_id ON lockin.content_skills (skill_id);
""")
    op.execute("""
CREATE FUNCTION lockin.guard_content_item() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'content identity is immutable' USING ERRCODE='23514';
 END IF;
 NEW.created_at := clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER content_item_immutable BEFORE INSERT OR UPDATE OR DELETE ON lockin.content_items
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_content_item();

CREATE FUNCTION lockin.guard_content_version() RETURNS trigger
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
CREATE TRIGGER content_version_draft_only BEFORE INSERT OR UPDATE OR DELETE ON lockin.content_versions
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_content_version();

CREATE FUNCTION lockin.guard_content_skill() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE parent_id uuid; parent_state text;
BEGIN
 IF TG_OP='UPDATE' AND (NEW.content_version_id IS DISTINCT FROM OLD.content_version_id
 OR NEW.skill_id IS DISTINCT FROM OLD.skill_id) THEN
  RAISE EXCEPTION 'immutable content skill identity' USING ERRCODE='23514';
 END IF;
 IF TG_OP='DELETE' THEN parent_id := OLD.content_version_id; ELSE parent_id := NEW.content_version_id; END IF;
 SELECT state INTO parent_state FROM lockin.content_versions WHERE id=parent_id FOR NO KEY UPDATE;
 IF parent_state IS DISTINCT FROM 'draft' THEN
  RAISE EXCEPTION 'content mapping requires draft' USING ERRCODE='23514';
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER content_skill_draft_only BEFORE INSERT OR UPDATE OR DELETE ON lockin.content_skills
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_content_skill();

ALTER TABLE lockin.content_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.content_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.content_skills ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.content_items,lockin.content_versions,lockin.content_skills FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_content_item(),lockin.guard_content_version(),lockin.guard_content_skill() FROM PUBLIC,lockin_app;
""")


def downgrade() -> None:
    # Destructive draft loss is exercised only in owned synthetic tmpfs databases.
    op.execute("DROP TABLE lockin.content_skills")
    op.execute("DROP TABLE lockin.content_versions")
    op.execute("DROP TABLE lockin.content_items")
    op.execute("DROP FUNCTION lockin.guard_content_skill()")
    op.execute("DROP FUNCTION lockin.guard_content_version()")
    op.execute("DROP FUNCTION lockin.guard_content_item()")
