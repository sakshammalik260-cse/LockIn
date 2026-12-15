"""FR-03/04/19/NFR-01/06: synthetic career role templates; no runtime activation."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE lockin.career_roles (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	slug TEXT COLLATE "C" NOT NULL,
	title TEXT NOT NULL,
	description TEXT DEFAULT '' NOT NULL,
	CONSTRAINT pk_career_roles PRIMARY KEY (id),
	CONSTRAINT ck_career_roles_slug_canonical CHECK (char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
	CONSTRAINT ck_career_roles_title_bounded CHECK (char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'),
	CONSTRAINT ck_career_roles_description_bounded CHECK (char_length(description) <= 10000),
	CONSTRAINT uq_career_roles_slug UNIQUE (slug)
);

CREATE TABLE lockin.role_versions (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	role_id UUID NOT NULL,
	graph_id UUID NOT NULL,
	version INTEGER NOT NULL,
	state TEXT DEFAULT 'draft' NOT NULL,
	revision BIGINT DEFAULT 1 NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	published_at TIMESTAMP WITH TIME ZONE,
	retired_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_role_versions PRIMARY KEY (id),
	CONSTRAINT uq_role_versions_role_id UNIQUE (role_id, version),
	CONSTRAINT ck_role_versions_version_positive CHECK (version > 0),
	CONSTRAINT ck_role_versions_revision_positive CHECK (revision >= 1),
	CONSTRAINT ck_role_versions_state_allowed CHECK (state IN ('draft','published','retired')),
	CONSTRAINT ck_role_versions_lifecycle_timestamps CHECK ((state='draft' AND published_at IS NULL AND retired_at IS NULL) OR (state='published' AND published_at IS NOT NULL AND retired_at IS NULL) OR (state='retired' AND published_at IS NOT NULL AND retired_at IS NOT NULL)),
	CONSTRAINT ck_role_versions_published_after_created CHECK (published_at IS NULL OR published_at >= created_at),
	CONSTRAINT ck_role_versions_retired_after_published CHECK (retired_at IS NULL OR retired_at >= published_at),
	CONSTRAINT fk_role_versions_role_id_career_roles FOREIGN KEY(role_id) REFERENCES lockin.career_roles (id) ON DELETE NO ACTION,
	CONSTRAINT fk_role_versions_graph_id_graph_versions FOREIGN KEY(graph_id) REFERENCES lockin.graph_versions (id) ON DELETE NO ACTION
);

CREATE INDEX ix_role_versions_graph_id ON lockin.role_versions (graph_id);

CREATE UNIQUE INDEX uq_role_versions_published ON lockin.role_versions (role_id) WHERE state='published';

CREATE TABLE lockin.role_requirements (
	role_version_id UUID NOT NULL,
	skill_id UUID NOT NULL,
	weight NUMERIC(12, 6) NOT NULL,
	target NUMERIC(7, 6) NOT NULL,
	semester SMALLINT NOT NULL,
	effort_minutes INTEGER NOT NULL,
	is_required BOOLEAN DEFAULT true NOT NULL,
	CONSTRAINT pk_role_requirements PRIMARY KEY (role_version_id, skill_id),
	CONSTRAINT ck_role_requirements_weight_bounded CHECK (weight BETWEEN 0.000001 AND 999999.999999),
	CONSTRAINT ck_role_requirements_target_bounded CHECK (target BETWEEN 0.000001 AND 1),
	CONSTRAINT ck_role_requirements_semester_bounded CHECK (semester BETWEEN 1 AND 8),
	CONSTRAINT ck_role_requirements_effort_positive CHECK (effort_minutes > 0),
	CONSTRAINT fk_role_requirements_role_version_id_role_versions FOREIGN KEY(role_version_id) REFERENCES lockin.role_versions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_role_requirements_skill_id_skills FOREIGN KEY(skill_id) REFERENCES lockin.skills (id) ON DELETE NO ACTION
);

CREATE INDEX ix_role_requirements_skill_id ON lockin.role_requirements (skill_id);
""")
    op.execute("""
CREATE FUNCTION lockin.guard_career_role() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 RAISE EXCEPTION 'career role identity is immutable' USING ERRCODE='23514';
END $$;
CREATE TRIGGER career_role_immutable BEFORE UPDATE OR DELETE ON lockin.career_roles
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_career_role();

CREATE FUNCTION lockin.guard_role_version() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF TG_OP='INSERT' THEN
  IF NEW.state <> 'draft' OR NEW.revision <> 1 OR NEW.published_at IS NOT NULL OR NEW.retired_at IS NOT NULL THEN
   RAISE EXCEPTION 'role version must start draft' USING ERRCODE='23514';
  END IF;
  NEW.created_at := clock_timestamp();
  RETURN NEW;
 END IF;
 IF TG_OP='DELETE' THEN
  IF OLD.state <> 'draft' THEN
   RAISE EXCEPTION 'historical role cannot be deleted' USING ERRCODE='23514';
  END IF;
  RETURN OLD;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id OR NEW.role_id IS DISTINCT FROM OLD.role_id
 OR NEW.graph_id IS DISTINCT FROM OLD.graph_id OR NEW.version IS DISTINCT FROM OLD.version
 OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.published_at IS DISTINCT FROM OLD.published_at
 OR NEW.retired_at IS DISTINCT FROM OLD.retired_at OR OLD.state='retired' THEN
  RAISE EXCEPTION 'immutable role version' USING ERRCODE='23514';
 END IF;
 IF NOT ((OLD.state='draft' AND NEW.state IN ('draft','published'))
 OR (OLD.state='published' AND NEW.state='retired')) THEN
  RAISE EXCEPTION 'invalid role lifecycle' USING ERRCODE='23514';
 END IF;
 IF OLD.revision=9223372036854775807 OR NEW.revision <> OLD.revision+1 THEN
  RAISE EXCEPTION 'role requires next revision' USING ERRCODE='23514';
 END IF;
 IF NEW.state='published' THEN NEW.published_at := clock_timestamp(); END IF;
 IF NEW.state='retired' THEN NEW.retired_at := clock_timestamp(); END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER role_version_lifecycle BEFORE INSERT OR UPDATE OR DELETE ON lockin.role_versions
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_role_version();

CREATE FUNCTION lockin.guard_role_requirement() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE parent_id uuid; parent_state text;
BEGIN
 IF TG_OP='UPDATE' AND (NEW.role_version_id IS DISTINCT FROM OLD.role_version_id
 OR NEW.skill_id IS DISTINCT FROM OLD.skill_id) THEN
  RAISE EXCEPTION 'immutable requirement identity' USING ERRCODE='23514';
 END IF;
 IF TG_OP='DELETE' THEN parent_id := OLD.role_version_id; ELSE parent_id := NEW.role_version_id; END IF;
 SELECT state INTO parent_state FROM lockin.role_versions WHERE id=parent_id FOR NO KEY UPDATE;
 IF parent_state IS DISTINCT FROM 'draft' THEN
  RAISE EXCEPTION 'requirements require draft parent' USING ERRCODE='23514';
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER role_requirement_draft_only BEFORE INSERT OR UPDATE OR DELETE ON lockin.role_requirements
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_role_requirement();

ALTER TABLE lockin.career_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.role_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.role_requirements ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.career_roles,lockin.role_versions,lockin.role_requirements FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_career_role(),lockin.guard_role_version(),lockin.guard_role_requirement() FROM PUBLIC,lockin_app;
""")


def downgrade() -> None:
    # Destructive history loss: execute only in owned synthetic infrastructure here.
    op.execute("DROP TABLE lockin.role_requirements")
    op.execute("DROP TABLE lockin.role_versions")
    op.execute("DROP TABLE lockin.career_roles")
    op.execute("DROP FUNCTION lockin.guard_role_requirement()")
    op.execute("DROP FUNCTION lockin.guard_role_version()")
    op.execute("DROP FUNCTION lockin.guard_career_role()")
