"""Grant the runtime role read access to the schema revision."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT USAGE ON SCHEMA public TO nexus_app")
    op.execute("GRANT SELECT ON TABLE alembic_version TO nexus_app")


def downgrade() -> None:
    op.execute("REVOKE SELECT ON TABLE alembic_version FROM nexus_app")
    op.execute("REVOKE USAGE ON SCHEMA public FROM nexus_app")
