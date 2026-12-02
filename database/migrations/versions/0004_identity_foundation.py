"""FR-01/NFR-01/03: approved private identity persistence; no authentication.

Revision 0004 adds auth_identities separately from the immutable 61-table source.
RLS enabled with zero policies: runtime has no grants; trusted owners bypass RLS.
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE lockin.app_users (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	status TEXT DEFAULT 'pending' NOT NULL, 
	auth_epoch BIGINT DEFAULT 0 NOT NULL, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	CONSTRAINT pk_app_users PRIMARY KEY (id), 
	CONSTRAINT ck_app_users_status_allowed CHECK (status IN ('pending','active','suspended','deletion_pending','deleted')), 
	CONSTRAINT ck_app_users_epoch_nonnegative CHECK (auth_epoch >= 0), 
	CONSTRAINT ck_app_users_deleted_timestamp CHECK ((status = 'deleted') = (deleted_at IS NOT NULL)), 
	CONSTRAINT ck_app_users_deleted_after_created CHECK (deleted_at IS NULL OR deleted_at >= created_at)
)
""")
    op.execute("""
CREATE TABLE lockin.auth_identities (
	issuer TEXT COLLATE "C" NOT NULL, 
	subject TEXT COLLATE "C" NOT NULL, 
	user_id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_auth_identities PRIMARY KEY (issuer, subject), 
	CONSTRAINT ck_auth_identities_issuer_bounded CHECK (char_length(issuer) BETWEEN 1 AND 512 AND octet_length(issuer) <= 1024 AND issuer ~ '[^[:space:]]'), 
	CONSTRAINT ck_auth_identities_subject_bounded CHECK (char_length(subject) BETWEEN 1 AND 255 AND octet_length(subject) <= 512 AND subject ~ '[^[:space:]]'), 
	CONSTRAINT fk_auth_identities_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id)
)
""")
    op.execute("""
CREATE INDEX ix_auth_identities_user_id ON lockin.auth_identities (user_id)
""")
    op.execute("""
CREATE TABLE lockin.profiles (
	user_id UUID NOT NULL, 
	display_name TEXT NOT NULL, 
	timezone TEXT DEFAULT 'Asia/Kolkata' NOT NULL, 
	locale TEXT DEFAULT 'en' NOT NULL, 
	education_year SMALLINT, 
	adult_confirmed BOOLEAN DEFAULT false NOT NULL, 
	preferences JSONB DEFAULT '{}'::jsonb NOT NULL, 
	availability_revision INTEGER DEFAULT 0 NOT NULL, 
	CONSTRAINT pk_profiles PRIMARY KEY (user_id), 
	CONSTRAINT ck_profiles_display_name_bounded CHECK (char_length(display_name) BETWEEN 1 AND 100 AND display_name ~ '[^[:space:]]'), 
	CONSTRAINT ck_profiles_timezone_bounded CHECK (char_length(timezone) BETWEEN 1 AND 100 AND timezone ~ '[^[:space:]]'), 
	CONSTRAINT ck_profiles_locale_bounded CHECK (char_length(locale) BETWEEN 2 AND 35 AND locale ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'), 
	CONSTRAINT ck_profiles_education_year_range CHECK (education_year BETWEEN 1 AND 4), 
	CONSTRAINT ck_profiles_preferences_empty CHECK (preferences = '{}'::jsonb), 
	CONSTRAINT ck_profiles_availability_revision_nonnegative CHECK (availability_revision >= 0), 
	CONSTRAINT fk_profiles_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE TABLE lockin.user_roles (
	user_id UUID NOT NULL, 
	role TEXT NOT NULL, 
	CONSTRAINT pk_user_roles PRIMARY KEY (user_id, role), 
	CONSTRAINT ck_user_roles_role_allowed CHECK (role IN ('student','author','reviewer','admin','campus')), 
	CONSTRAINT fk_user_roles_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users (id) ON DELETE CASCADE
)
""")
    op.execute("""
CREATE FUNCTION lockin.guard_account() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF TG_OP='DELETE' THEN
  RAISE EXCEPTION 'account purge requires a separately reviewed workflow' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status <> 'pending' OR NEW.auth_epoch <> 0 OR NEW.deleted_at IS NOT NULL THEN
   RAISE EXCEPTION 'account must start pending at epoch zero' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id OR NEW.created_at IS DISTINCT FROM OLD.created_at
 OR NEW.deleted_at IS DISTINCT FROM OLD.deleted_at OR OLD.status='deleted' THEN
  RAISE EXCEPTION 'immutable account identity or deletion timestamp' USING ERRCODE='23514';
 END IF;
 IF NEW.status IS DISTINCT FROM OLD.status THEN
  IF NOT ((OLD.status='pending' AND NEW.status IN ('active','deletion_pending'))
    OR (OLD.status='active' AND NEW.status IN ('suspended','deletion_pending'))
    OR (OLD.status='suspended' AND NEW.status IN ('active','deletion_pending'))
    OR (OLD.status='deletion_pending' AND NEW.status='deleted')) THEN
   RAISE EXCEPTION 'invalid account transition' USING ERRCODE='23514';
  END IF;
  IF NEW.auth_epoch <> OLD.auth_epoch+1 THEN
   RAISE EXCEPTION 'transition requires next authentication epoch' USING ERRCODE='23514';
  END IF;
  IF NEW.status='deleted' THEN NEW.deleted_at=clock_timestamp(); END IF;
 ELSIF NEW.auth_epoch IS DISTINCT FROM OLD.auth_epoch THEN
  IF OLD.status NOT IN ('pending','active','suspended') OR NEW.auth_epoch <> OLD.auth_epoch+1 THEN
   RAISE EXCEPTION 'invalid authentication epoch' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER account_lifecycle BEFORE INSERT OR UPDATE OR DELETE ON lockin.app_users
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_account();

CREATE FUNCTION lockin.guard_auth_identity() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 RAISE EXCEPTION 'external identity mappings are immutable' USING ERRCODE='23514';
END $$;
CREATE TRIGGER auth_identity_immutable BEFORE UPDATE OR DELETE ON lockin.auth_identities
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_auth_identity();

CREATE FUNCTION lockin.guard_profile_owner() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 IF NEW.user_id IS DISTINCT FROM OLD.user_id THEN
  RAISE EXCEPTION 'profile owner is immutable' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER profile_owner_immutable BEFORE UPDATE ON lockin.profiles
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_profile_owner();

CREATE FUNCTION lockin.guard_role_assignment() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 RAISE EXCEPTION 'role mutation requires a separately reviewed workflow' USING ERRCODE='23514';
END $$;
CREATE TRIGGER role_assignment_immutable BEFORE UPDATE OR DELETE ON lockin.user_roles
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_role_assignment();

ALTER TABLE lockin.app_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.auth_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE lockin.user_roles ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.app_users,lockin.auth_identities,lockin.profiles,lockin.user_roles FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_account(),lockin.guard_auth_identity(),lockin.guard_profile_owner(),lockin.guard_role_assignment() FROM PUBLIC,lockin_app;
""")


def downgrade() -> None:
    op.execute("DROP TABLE lockin.auth_identities")
    op.execute("DROP TABLE lockin.profiles")
    op.execute("DROP TABLE lockin.user_roles")
    op.execute("DROP TABLE lockin.app_users")
    op.execute("DROP FUNCTION lockin.guard_account()")
    op.execute("DROP FUNCTION lockin.guard_auth_identity()")
    op.execute("DROP FUNCTION lockin.guard_profile_owner()")
    op.execute("DROP FUNCTION lockin.guard_role_assignment()")
