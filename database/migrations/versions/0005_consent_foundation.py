"""FR-01/NFR-01/03: synthetic private consent ledger; no runtime activation.

Source CASCADE becomes NO ACTION under explicit Task 005.3C.2 approval.
Policy contents/catalogue validation is a service boundary, not a SQL guarantee.
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE lockin.consents (
 id UUID DEFAULT gen_random_uuid() NOT NULL,
 user_id UUID NOT NULL,
 purpose TEXT COLLATE "C" NOT NULL,
 policy_version TEXT COLLATE "C" NOT NULL,
 granted BOOLEAN NOT NULL,
 revision BIGINT NOT NULL,
 recorded_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
 request_id UUID NOT NULL,
 expected_revision BIGINT,
 CONSTRAINT pk_consents PRIMARY KEY(id),
 CONSTRAINT fk_consents_user_id_app_users FOREIGN KEY(user_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION,
 CONSTRAINT uq_consents_user_purpose_revision UNIQUE(user_id,purpose,revision),
 CONSTRAINT uq_consents_user_request UNIQUE(user_id,request_id),
 CONSTRAINT ck_consents_revision_positive CHECK(revision > 0),
 CONSTRAINT ck_consents_expected_revision_valid CHECK(expected_revision >= 0),
 CONSTRAINT ck_consents_grant_precondition CHECK(NOT granted OR expected_revision IS NOT NULL),
 CONSTRAINT ck_consents_purpose_allowed CHECK(purpose IN ('ai_personalization','ai_learning_history','github_integration','voice_processing','peer_discovery','public_portfolio','institution_analytics','optional_communications')),
 CONSTRAINT ck_consents_policy_version_bounded CHECK(char_length(policy_version) BETWEEN 1 AND 64 AND policy_version ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
);
CREATE FUNCTION lockin.guard_consent_append() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
DECLARE account_state text; previous_revision bigint;
BEGIN
 IF current_setting('transaction_isolation') <> 'read committed' THEN
  RAISE EXCEPTION 'unsupported consent isolation' USING ERRCODE='23514';
 END IF;
 SELECT status INTO account_state FROM lockin.app_users WHERE id=NEW.user_id FOR NO KEY UPDATE;
 IF account_state IS DISTINCT FROM 'active' THEN
  RAISE EXCEPTION 'consent owner unavailable' USING ERRCODE='23514';
 END IF;
 SELECT revision INTO previous_revision FROM lockin.consents
  WHERE user_id=NEW.user_id AND purpose=NEW.purpose ORDER BY revision DESC LIMIT 1;
 previous_revision := COALESCE(previous_revision,0);
 IF NEW.granted AND NEW.expected_revision IS DISTINCT FROM previous_revision THEN
  RAISE EXCEPTION 'stale consent revision' USING ERRCODE='23514';
 END IF;
 IF previous_revision=9223372036854775807 THEN
  RAISE EXCEPTION 'consent revision exhausted' USING ERRCODE='23514';
 END IF;
 NEW.revision := previous_revision+1;
 NEW.recorded_at := clock_timestamp();
 RETURN NEW;
END $$;
CREATE FUNCTION lockin.guard_consent_immutable() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,lockin AS $$
BEGIN
 RAISE EXCEPTION 'consent events are immutable' USING ERRCODE='23514';
END $$;
CREATE TRIGGER consent_append BEFORE INSERT ON lockin.consents
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_consent_append();
CREATE TRIGGER consent_immutable BEFORE UPDATE OR DELETE ON lockin.consents
 FOR EACH ROW EXECUTE FUNCTION lockin.guard_consent_immutable();
ALTER TABLE lockin.consents ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON lockin.consents FROM PUBLIC,lockin_app;
REVOKE ALL ON FUNCTION lockin.guard_consent_append(),lockin.guard_consent_immutable() FROM PUBLIC,lockin_app;
""")


def downgrade() -> None:
    # Destructive history loss: disposable synthetic fixtures only without approval.
    op.execute("DROP TABLE lockin.consents")
    op.execute("DROP FUNCTION lockin.guard_consent_append()")
    op.execute("DROP FUNCTION lockin.guard_consent_immutable()")
