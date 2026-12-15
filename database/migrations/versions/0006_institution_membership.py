"""FR-25/28/NFR-01/03: institution and membership persistence foundation.

Linear revision 0006 from 0005. Implements only lockin.institutions and
lockin.memberships with invoker lifecycle guards, zero runtime/PUBLIC grants,
and RLS enabled with zero policies and no FORCE.
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE lockin.institutions (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	name TEXT NOT NULL,
	slug TEXT COLLATE "C" NOT NULL,
	status TEXT DEFAULT 'active' NOT NULL,
	version BIGINT DEFAULT 1 NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	retired_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_institutions PRIMARY KEY (id),
	CONSTRAINT uq_institutions_slug UNIQUE (slug),
	CONSTRAINT ck_institutions_name_bounded CHECK (char_length(name) BETWEEN 1 AND 200 AND name ~ '[^[:space:]]'),
	CONSTRAINT ck_institutions_slug_canonical CHECK (char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
	CONSTRAINT ck_institutions_status_allowed CHECK (status IN ('active','suspended','retired')),
	CONSTRAINT ck_institutions_version_positive CHECK (version >= 1),
	CONSTRAINT ck_institutions_retired_timestamp CHECK ((status = 'retired') = (retired_at IS NOT NULL)),
	CONSTRAINT ck_institutions_retired_after_created CHECK (retired_at IS NULL OR retired_at >= created_at)
)
""")
    op.execute("""
CREATE TABLE lockin.memberships (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	institution_id UUID NOT NULL,
	user_id UUID NOT NULL,
	cohort TEXT COLLATE "C" NOT NULL,
	membership_role TEXT NOT NULL,
	status TEXT DEFAULT 'pending' NOT NULL,
	version BIGINT DEFAULT 1 NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	activated_at TIMESTAMP WITH TIME ZONE,
	revoked_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_memberships PRIMARY KEY (id),
	CONSTRAINT fk_memberships_institution_id_institutions FOREIGN KEY(institution_id) REFERENCES lockin.institutions (id) ON DELETE NO ACTION,
	CONSTRAINT fk_memberships_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE NO ACTION,
	CONSTRAINT ck_memberships_cohort_bounded CHECK (char_length(cohort) BETWEEN 1 AND 64 AND cohort ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'),
	CONSTRAINT ck_memberships_role_allowed CHECK (membership_role IN ('student','coordinator')),
	CONSTRAINT ck_memberships_status_allowed CHECK (status IN ('pending','active','suspended','revoked')),
	CONSTRAINT ck_memberships_version_positive CHECK (version >= 1),
	CONSTRAINT ck_memberships_revoked_timestamp CHECK ((status = 'revoked') = (revoked_at IS NOT NULL)),
	CONSTRAINT ck_memberships_revoked_after_created CHECK (revoked_at IS NULL OR revoked_at >= created_at),
	CONSTRAINT ck_memberships_activated_after_created CHECK (activated_at IS NULL OR activated_at >= created_at),
	CONSTRAINT ck_memberships_active_has_activated_at CHECK (status <> 'active' OR activated_at IS NOT NULL)
)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_memberships_nonterminal_pair ON lockin.memberships (institution_id, user_id) WHERE status IN ('pending','active','suspended')
""")
    op.execute("""
CREATE INDEX ix_memberships_user_id ON lockin.memberships (user_id, status)
""")
    op.execute("""
CREATE INDEX ix_memberships_institution_cohort ON lockin.memberships (institution_id, cohort, status)
""")
    op.execute("""
CREATE FUNCTION lockin.guard_institution() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF TG_OP='DELETE' THEN
  RAISE EXCEPTION 'institution records cannot be deleted; retire instead' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status <> 'active' OR NEW.version <> 1 OR NEW.retired_at IS NOT NULL THEN
   RAISE EXCEPTION 'institution must start active at version one' USING ERRCODE='23514';
  END IF;
  NEW.created_at := clock_timestamp();
  NEW.updated_at := NEW.created_at;
  RETURN NEW;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id OR NEW.slug IS DISTINCT FROM OLD.slug
 OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.retired_at IS DISTINCT FROM OLD.retired_at
 OR OLD.status='retired' THEN
  RAISE EXCEPTION 'immutable institution identity or retired record' USING ERRCODE='23514';
 END IF;
 IF NEW.status IS DISTINCT FROM OLD.status THEN
  IF NOT ((OLD.status='active' AND NEW.status IN ('suspended','retired'))
    OR (OLD.status='suspended' AND NEW.status IN ('active','retired'))) THEN
   RAISE EXCEPTION 'invalid institution transition' USING ERRCODE='23514';
  END IF;
 END IF;
 IF OLD.version = 9223372036854775807 THEN
  RAISE EXCEPTION 'institution version exhausted' USING ERRCODE='23514';
 END IF;
 IF NEW.version <> OLD.version + 1 THEN
  RAISE EXCEPTION 'institution update requires next version' USING ERRCODE='23514';
 END IF;
 NEW.updated_at := clock_timestamp();
 IF NEW.status='retired' THEN
  NEW.retired_at := NEW.updated_at;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER institution_lifecycle BEFORE INSERT OR UPDATE OR DELETE ON lockin.institutions
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_institution();

CREATE FUNCTION lockin.guard_membership() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE account_state text; inst_state text;
BEGIN
 IF TG_OP='DELETE' THEN
  RAISE EXCEPTION 'membership records cannot be deleted; revoke instead' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status <> 'pending' OR NEW.version <> 1 OR NEW.activated_at IS NOT NULL OR NEW.revoked_at IS NOT NULL THEN
   RAISE EXCEPTION 'membership must start pending at version one' USING ERRCODE='23514';
  END IF;
  SELECT status INTO account_state FROM lockin.app_users WHERE id=NEW.user_id FOR NO KEY UPDATE;
  IF account_state IS DISTINCT FROM 'active' THEN
   RAISE EXCEPTION 'membership user unavailable' USING ERRCODE='23514';
  END IF;
  SELECT status INTO inst_state FROM lockin.institutions WHERE id=NEW.institution_id FOR NO KEY UPDATE;
  IF inst_state IS DISTINCT FROM 'active' THEN
   RAISE EXCEPTION 'membership institution unavailable' USING ERRCODE='23514';
  END IF;
  NEW.created_at := clock_timestamp();
  NEW.updated_at := NEW.created_at;
  RETURN NEW;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id OR NEW.institution_id IS DISTINCT FROM OLD.institution_id
 OR NEW.user_id IS DISTINCT FROM OLD.user_id OR NEW.created_at IS DISTINCT FROM OLD.created_at
 OR NEW.activated_at IS DISTINCT FROM OLD.activated_at OR NEW.revoked_at IS DISTINCT FROM OLD.revoked_at
 OR OLD.status='revoked' THEN
  RAISE EXCEPTION 'immutable membership identity or terminal record' USING ERRCODE='23514';
 END IF;
 IF NEW.status IS DISTINCT FROM OLD.status THEN
  IF NOT ((OLD.status='pending' AND NEW.status IN ('active','revoked'))
    OR (OLD.status='active' AND NEW.status IN ('suspended','revoked'))
    OR (OLD.status='suspended' AND NEW.status IN ('active','revoked'))) THEN
   RAISE EXCEPTION 'invalid membership transition' USING ERRCODE='23514';
  END IF;
  IF NEW.status='active' THEN
   SELECT status INTO account_state FROM lockin.app_users WHERE id=NEW.user_id FOR NO KEY UPDATE;
   IF account_state IS DISTINCT FROM 'active' THEN
    RAISE EXCEPTION 'membership user unavailable' USING ERRCODE='23514';
   END IF;
   SELECT status INTO inst_state FROM lockin.institutions WHERE id=NEW.institution_id FOR NO KEY UPDATE;
   IF inst_state IS DISTINCT FROM 'active' THEN
    RAISE EXCEPTION 'membership institution unavailable' USING ERRCODE='23514';
   END IF;
  END IF;
 END IF;
 IF OLD.version = 9223372036854775807 THEN
  RAISE EXCEPTION 'membership version exhausted' USING ERRCODE='23514';
 END IF;
 IF NEW.version <> OLD.version + 1 THEN
  RAISE EXCEPTION 'membership update requires next version' USING ERRCODE='23514';
 END IF;
 NEW.updated_at := clock_timestamp();
 IF NEW.status='active' AND OLD.activated_at IS NULL THEN
  NEW.activated_at := NEW.updated_at;
 END IF;
 IF NEW.status='revoked' THEN
  NEW.revoked_at := NEW.updated_at;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER membership_lifecycle BEFORE INSERT OR UPDATE OR DELETE ON lockin.memberships
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_membership();

ALTER TABLE lockin.institutions ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.memberships ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.institutions,lockin.memberships FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_institution(),lockin.guard_membership() FROM PUBLIC,lockin_app;
""")


def downgrade() -> None:
    # Destructive history loss: disposable synthetic fixtures only without approval.
    op.execute("DROP TABLE lockin.memberships")
    op.execute("DROP TABLE lockin.institutions")
    op.execute("DROP FUNCTION lockin.guard_membership()")
    op.execute("DROP FUNCTION lockin.guard_institution()")
