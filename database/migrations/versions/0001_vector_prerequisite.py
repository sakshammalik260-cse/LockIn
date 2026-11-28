"""Record the pre-provisioned vector prerequisite without creating domain tables.

Revision ID: 0001
Revises: None
"""

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
                RAISE EXCEPTION 'Administrator must enable the vector extension';
            END IF;
        END $$;
    """)
    # Default DML grants must never permit runtime mutation of migration history.
    op.execute("REVOKE ALL ON TABLE lockin.alembic_version FROM lockin_app")


def downgrade() -> None:
    # vector is shared infrastructure and is deliberately retained.
    pass
