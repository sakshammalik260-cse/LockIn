"""FR-04/NFR-01: approved three-table graph foundation and immutability guards.

Acyclicity is enforced by the supported writer service, not these triggers.
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE lockin.graph_versions (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	version INTEGER NOT NULL, 
	state TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_graph_versions PRIMARY KEY (id), 
	CONSTRAINT ck_graph_versions_version_positive CHECK (version > 0), 
	CONSTRAINT ck_graph_versions_state_allowed CHECK (state IN ('draft','published','retired')), 
	CONSTRAINT uq_graph_versions_version UNIQUE (version)
)
""")
    op.execute("""
CREATE TABLE lockin.skills (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	slug TEXT NOT NULL, 
	title TEXT NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	CONSTRAINT pk_skills PRIMARY KEY (id), 
	CONSTRAINT ck_skills_slug_canonical CHECK (char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'), 
	CONSTRAINT ck_skills_title_bounded CHECK (char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'), 
	CONSTRAINT ck_skills_description_bounded CHECK (char_length(description) <= 10000), 
	CONSTRAINT uq_skills_slug UNIQUE (slug)
)
""")
    op.execute("""
CREATE TABLE lockin.skill_edges (
	graph_id UUID NOT NULL, 
	prerequisite_id UUID NOT NULL, 
	skill_id UUID NOT NULL, 
	CONSTRAINT pk_skill_edges PRIMARY KEY (graph_id, prerequisite_id, skill_id), 
	CONSTRAINT ck_skill_edges_not_self CHECK (prerequisite_id <> skill_id), 
	CONSTRAINT fk_skill_edges_graph_id_graph_versions FOREIGN KEY(graph_id) REFERENCES lockin.graph_versions (id), 
	CONSTRAINT fk_skill_edges_prerequisite_id_skills FOREIGN KEY(prerequisite_id) REFERENCES lockin.skills (id), 
	CONSTRAINT fk_skill_edges_skill_id_skills FOREIGN KEY(skill_id) REFERENCES lockin.skills (id)
)
""")
    op.execute("""
CREATE INDEX ix_skill_edges_graph_target ON lockin.skill_edges (graph_id, skill_id, prerequisite_id)
""")
    op.execute("""
CREATE INDEX ix_skill_edges_prerequisite_id ON lockin.skill_edges (prerequisite_id)
""")
    op.execute("""
CREATE INDEX ix_skill_edges_skill_id ON lockin.skill_edges (skill_id)
""")
    op.execute("""
CREATE FUNCTION lockin.guard_skill() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN RAISE EXCEPTION 'skills are append-only' USING ERRCODE='23514'; END $$;
CREATE TRIGGER skills_append_only BEFORE UPDATE OR DELETE ON lockin.skills FOR EACH ROW EXECUTE FUNCTION lockin.guard_skill();
CREATE FUNCTION lockin.guard_graph() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF TG_OP='INSERT' THEN
  IF NEW.state <> 'draft' THEN RAISE EXCEPTION 'graph must start draft' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 IF TG_OP='DELETE' THEN
  IF OLD.state <> 'draft' THEN RAISE EXCEPTION 'historical graph cannot be deleted' USING ERRCODE='23514'; END IF;
  RETURN OLD;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id OR NEW.version IS DISTINCT FROM OLD.version OR NEW.created_at IS DISTINCT FROM OLD.created_at
 OR NOT ((OLD.state='draft' AND NEW.state='published') OR (OLD.state='published' AND NEW.state='retired')) THEN
  RAISE EXCEPTION 'invalid graph transition' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER graph_lifecycle BEFORE INSERT OR UPDATE OR DELETE ON lockin.graph_versions FOR EACH ROW EXECUTE FUNCTION lockin.guard_graph();
CREATE FUNCTION lockin.guard_edge() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE parent_state text; parent_id uuid;
BEGIN
 IF TG_OP='UPDATE' THEN RAISE EXCEPTION 'replace draft edges with delete and insert' USING ERRCODE='23514'; END IF;
 IF TG_OP='DELETE' THEN parent_id=OLD.graph_id; ELSE parent_id=NEW.graph_id; END IF;
 SELECT state INTO parent_state FROM lockin.graph_versions WHERE id=parent_id FOR NO KEY UPDATE;
 IF parent_state IS DISTINCT FROM 'draft' THEN RAISE EXCEPTION 'edge parent must be draft' USING ERRCODE='23514'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER edge_draft_only BEFORE INSERT OR UPDATE OR DELETE ON lockin.skill_edges FOR EACH ROW EXECUTE FUNCTION lockin.guard_edge();
REVOKE ALL ON FUNCTION lockin.guard_skill(),lockin.guard_graph(),lockin.guard_edge() FROM PUBLIC,lockin_app;
GRANT SELECT ON lockin.skills,lockin.graph_versions,lockin.skill_edges TO lockin_app;
""")


def downgrade() -> None:
    op.execute("DROP TABLE lockin.skill_edges")
    op.execute("DROP TABLE lockin.graph_versions")
    op.execute("DROP TABLE lockin.skills")
    op.execute("DROP FUNCTION lockin.guard_edge()")
    op.execute("DROP FUNCTION lockin.guard_graph()")
    op.execute("DROP FUNCTION lockin.guard_skill()")
