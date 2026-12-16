"""Index the inventory substring candidate searches."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("""
        CREATE INDEX asset_search_trgm ON assets USING gin (
           (name || chr(31) || asset_code || chr(31) || coalesce(manufacturer, '') ||
                chr(31) || coalesce(model, '')) gin_trgm_ops
        )
    """)
    op.execute(
        "CREATE INDEX asset_identifier_search_trgm ON asset_identifiers USING gin (normalized_value gin_trgm_ops)"
    )


def downgrade():
    op.execute("DROP INDEX asset_search_trgm, asset_identifier_search_trgm")
