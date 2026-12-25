"""FR-26 / NFR-01/03/06: Career-owned, single-use synthetic switch previews."""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

SCHEMA_SQL = """
CREATE TABLE lockin.switch_previews (
 id uuid DEFAULT gen_random_uuid() NOT NULL,
 user_id uuid NOT NULL,
 role_version_id uuid NOT NULL,
 input_hash text NOT NULL,
 result jsonb NOT NULL,
 expires_at timestamptz NOT NULL,
 confirmed_at timestamptz,
 CONSTRAINT pk_switch_previews PRIMARY KEY (id),
 CONSTRAINT fk_switch_previews_user_id_app_users FOREIGN KEY (user_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION,
 CONSTRAINT fk_switch_previews_role_version_id_role_versions FOREIGN KEY (role_version_id) REFERENCES lockin.role_versions(id) ON DELETE NO ACTION,
 CONSTRAINT ck_switch_previews_hash_valid CHECK (input_hash ~ '^[0-9a-f]{64}$'),
 CONSTRAINT ck_switch_previews_result_bounded CHECK (
  coalesce(jsonb_typeof(result)='object' AND result->'schema_version'='1'::jsonb
    AND jsonb_typeof(result->'inputs')='string' AND jsonb_typeof(result->'analysis')='object'
    AND result-ARRAY['schema_version','inputs','analysis']='{}'::jsonb
    AND octet_length(result::text)<=33554432
    AND input_hash=encode(sha256(convert_to(result->>'inputs','UTF8')),'hex'),false)),
 CONSTRAINT ck_switch_previews_confirmation_time CHECK (confirmed_at IS NULL OR
   (confirmed_at >= expires_at - interval '15 minutes' AND confirmed_at < expires_at))
);
CREATE INDEX ix_switch_previews_owner_expiry ON lockin.switch_previews(user_id,expires_at,id);
CREATE INDEX ix_switch_previews_role_version_id ON lockin.switch_previews(role_version_id);
"""

GUARDS_SQL = """
CREATE FUNCTION lockin.guard_switch_preview() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE stamp timestamptz := clock_timestamp();
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN
  RAISE EXCEPTION 'switch preview immutable' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.confirmed_at IS NOT NULL THEN
   RAISE EXCEPTION 'switch preview already confirmed' USING ERRCODE='23514';
  END IF;
  NEW.expires_at := stamp + interval '15 minutes';
  RETURN NEW;
 END IF;
 IF OLD.confirmed_at IS NOT NULL OR NEW.confirmed_at IS NULL OR
    (to_jsonb(NEW)-'confirmed_at') IS DISTINCT FROM (to_jsonb(OLD)-'confirmed_at') THEN
  RAISE EXCEPTION 'switch preview immutable' USING ERRCODE='23514';
 END IF;
 IF stamp >= OLD.expires_at THEN
  RAISE EXCEPTION 'switch preview expired' USING ERRCODE='23514';
 END IF;
 NEW.confirmed_at := stamp;
 RETURN NEW;
END $$;
CREATE TRIGGER switch_preview_guard BEFORE INSERT OR UPDATE OR DELETE ON lockin.switch_previews
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_switch_preview();
CREATE TRIGGER switch_preview_truncate BEFORE TRUNCATE ON lockin.switch_previews
 FOR EACH STATEMENT EXECUTE FUNCTION lockin.guard_switch_preview();
ALTER TABLE lockin.switch_previews ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.switch_previews FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_switch_preview() FROM PUBLIC,lockin_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA_SQL)
    op.execute(GUARDS_SQL)


def downgrade() -> None:
    op.execute("DROP TABLE lockin.switch_previews")
    op.execute("DROP FUNCTION lockin.guard_switch_preview()")
