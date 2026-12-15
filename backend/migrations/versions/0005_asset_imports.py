"""Persist spreadsheet import drafts and execution outcomes."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE asset_imports (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            administrator_id uuid NOT NULL REFERENCES auth_users (id),
            filename text NOT NULL CHECK (length(filename) BETWEEN 1 AND 255),
            checksum text NOT NULL CHECK (checksum ~ '^[a-f0-9]{64}$'),
            source bytea,
            sheets jsonb NOT NULL,
            configuration jsonb,
            preview_token uuid,
            status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'ready', 'complete', 'expired')),
            counts jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            completed_at timestamptz,
            expires_at timestamptz NOT NULL DEFAULT now() + interval '24 hours',
            CONSTRAINT import_source_lifetime CHECK ((status IN ('draft', 'ready')) = (source IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE INDEX asset_import_history ON asset_imports (administrator_id, created_at DESC, id DESC)
    """)
    op.execute("""
        CREATE INDEX asset_import_expiry ON asset_imports (expires_at) WHERE status IN ('draft', 'ready')
    """)
    op.execute("""
        CREATE TABLE asset_import_rows (
            import_id uuid NOT NULL REFERENCES asset_imports (id) ON DELETE CASCADE,
            source_row integer NOT NULL CHECK (source_row > 0),
            category text NOT NULL CHECK (category IN ('new', 'update', 'unchanged', 'conflict', 'invalid', 'skipped')),
            asset_code text,
            asset_id uuid,
            version integer,
            changes jsonb,
            before jsonb,
            field text,
            reason text,
            PRIMARY KEY (import_id, source_row)
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON asset_imports TO nexus_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON asset_import_rows TO nexus_app")


def downgrade() -> None:
    op.execute("DROP TABLE asset_import_rows, asset_imports")
