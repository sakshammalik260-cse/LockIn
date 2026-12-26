"""FR-25/FR-04, NFR-01/03: immutable curriculum subject versions and skill mappings."""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

SCHEMA_SQL = """
CREATE TABLE lockin.curriculum_subjects (
 id uuid DEFAULT gen_random_uuid() NOT NULL,
 lineage_id uuid NOT NULL,
 institution_id uuid,
 user_id uuid,
 title text NOT NULL,
 term smallint NOT NULL,
 version integer DEFAULT 1 NOT NULL,
 skill_count smallint NOT NULL,
 created_at timestamptz DEFAULT clock_timestamp() NOT NULL,
 CONSTRAINT pk_curriculum_subjects PRIMARY KEY (id),
 CONSTRAINT uq_curriculum_subjects_lineage_version UNIQUE (lineage_id,version),
 CONSTRAINT fk_curriculum_subjects_lineage_id_curriculum_subjects FOREIGN KEY (lineage_id) REFERENCES lockin.curriculum_subjects(id) ON DELETE NO ACTION,
 CONSTRAINT fk_curriculum_subjects_institution_id_institutions FOREIGN KEY (institution_id) REFERENCES lockin.institutions(id) ON DELETE NO ACTION,
 CONSTRAINT fk_curriculum_subjects_user_id_app_users FOREIGN KEY (user_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION,
 CONSTRAINT ck_curriculum_subjects_one_owner CHECK ((institution_id IS NULL)<>(user_id IS NULL)),
 CONSTRAINT ck_curriculum_subjects_title_bounded CHECK (char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'),
 CONSTRAINT ck_curriculum_subjects_term_bounded CHECK (term BETWEEN 1 AND 8),
 CONSTRAINT ck_curriculum_subjects_version_positive CHECK (version >= 1),
 CONSTRAINT ck_curriculum_subjects_skill_count_bounded CHECK (skill_count BETWEEN 0 AND 64),
 CONSTRAINT ck_curriculum_subjects_root_identity CHECK ((version = 1) = (lineage_id = id))
);
CREATE INDEX ix_curriculum_subjects_institution_lineage ON lockin.curriculum_subjects(institution_id,lineage_id);
CREATE INDEX ix_curriculum_subjects_user_lineage ON lockin.curriculum_subjects(user_id,lineage_id);
CREATE TABLE lockin.subject_skills (
 subject_id uuid NOT NULL,
 skill_id uuid NOT NULL,
 CONSTRAINT pk_subject_skills PRIMARY KEY (subject_id,skill_id),
 CONSTRAINT fk_subject_skills_subject_id_curriculum_subjects FOREIGN KEY (subject_id) REFERENCES lockin.curriculum_subjects(id) ON DELETE NO ACTION,
 CONSTRAINT fk_subject_skills_skill_id_skills FOREIGN KEY (skill_id) REFERENCES lockin.skills(id) ON DELETE NO ACTION
);
CREATE INDEX ix_subject_skills_skill_id ON lockin.subject_skills(skill_id);
"""

GUARDS_SQL = """
CREATE FUNCTION lockin.guard_curriculum_subject() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE owner_status text; root lockin.curriculum_subjects;
BEGIN
 IF TG_OP<>'INSERT' THEN
  RAISE EXCEPTION 'curriculum subject immutable' USING ERRCODE='23514';
 END IF;
 NEW.created_at := clock_timestamp();
 IF NEW.version=1 AND NEW.lineage_id IS NULL THEN NEW.lineage_id := NEW.id; END IF;
 -- The owner row serializes the subject limit and version sequence for every writer.
 IF NEW.user_id IS NOT NULL THEN
  SELECT status INTO owner_status FROM lockin.app_users WHERE id=NEW.user_id FOR NO KEY UPDATE;
 ELSE
  SELECT status INTO owner_status FROM lockin.institutions WHERE id=NEW.institution_id FOR NO KEY UPDATE;
 END IF;
 IF owner_status IS DISTINCT FROM 'active' THEN
  RAISE EXCEPTION 'curriculum owner unavailable' USING ERRCODE='23514';
 END IF;
 IF NEW.version=1 THEN
  IF (SELECT count(*) FROM lockin.curriculum_subjects s WHERE s.version=1 AND
      ((NEW.user_id IS NOT NULL AND s.user_id=NEW.user_id) OR
       (NEW.institution_id IS NOT NULL AND s.institution_id=NEW.institution_id)))>=256 THEN
   RAISE EXCEPTION 'curriculum subject limit' USING ERRCODE='23514';
  END IF;
 ELSE
  SELECT * INTO root FROM lockin.curriculum_subjects WHERE id=NEW.lineage_id AND version=1;
  IF root.id IS NULL OR root.user_id IS DISTINCT FROM NEW.user_id
    OR root.institution_id IS DISTINCT FROM NEW.institution_id THEN
   RAISE EXCEPTION 'curriculum lineage invalid' USING ERRCODE='23514';
  END IF;
  IF NEW.version IS DISTINCT FROM (SELECT max(version) FROM lockin.curriculum_subjects WHERE lineage_id=NEW.lineage_id)+1 THEN
   RAISE EXCEPTION 'curriculum version invalid' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER curriculum_subject_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.curriculum_subjects
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_curriculum_subject();
CREATE TRIGGER curriculum_subject_truncate BEFORE TRUNCATE ON lockin.curriculum_subjects
 FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_curriculum_subject();

-- Rows are never removed and a full set refuses inserts, so a committed set is sealed.
CREATE FUNCTION lockin.guard_subject_skill() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE expected smallint;
BEGIN
 IF TG_OP<>'INSERT' THEN
  RAISE EXCEPTION 'subject mapping immutable' USING ERRCODE='23514';
 END IF;
 SELECT skill_count INTO expected FROM lockin.curriculum_subjects WHERE id=NEW.subject_id;
 IF expected IS NOT NULL AND (SELECT count(*) FROM lockin.subject_skills WHERE subject_id=NEW.subject_id)>=expected THEN
  RAISE EXCEPTION 'subject mapping sealed' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER subject_skill_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.subject_skills
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_subject_skill();
CREATE TRIGGER subject_skill_truncate BEFORE TRUNCATE ON lockin.subject_skills
 FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_subject_skill();

CREATE FUNCTION lockin.check_curriculum_subject() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF (SELECT count(*) FROM lockin.subject_skills WHERE subject_id=NEW.id)<>NEW.skill_count THEN
  RAISE EXCEPTION 'subject mapping incomplete' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER curriculum_subject_complete AFTER INSERT ON lockin.curriculum_subjects
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION lockin.check_curriculum_subject();

ALTER TABLE lockin.curriculum_subjects ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.subject_skills ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.curriculum_subjects,lockin.subject_skills FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_curriculum_subject(),lockin.guard_subject_skill(),
 lockin.check_curriculum_subject() FROM PUBLIC,lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    # Discards all curriculum history; disposable databases only.
    op.execute("""
DROP TABLE lockin.subject_skills;
DROP TABLE lockin.curriculum_subjects;
DROP FUNCTION lockin.check_curriculum_subject();
DROP FUNCTION lockin.guard_subject_skill();
DROP FUNCTION lockin.guard_curriculum_subject();
""")
