"""Record worksheet provenance and reusable mapping presets."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE asset_import_rows ADD worksheet text NOT NULL DEFAULT '' CHECK (length(worksheet) <= 31);
        UPDATE asset_import_rows r SET worksheet = coalesce(i.configuration->>'worksheet', '')
        FROM asset_imports i WHERE i.id = r.import_id;
        ALTER TABLE asset_import_rows DROP CONSTRAINT asset_import_rows_pkey;
        ALTER TABLE asset_import_rows ADD PRIMARY KEY (import_id, worksheet, source_row);
        CREATE TABLE asset_import_presets (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            administrator_id uuid NOT NULL REFERENCES auth_users(id),
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
            revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
            signature text NOT NULL CHECK (signature ~ '^[a-f0-9]{64}$'),
            configuration jsonb NOT NULL CHECK (jsonb_typeof(configuration) = 'object'),
            updated_at timestamptz NOT NULL DEFAULT statement_timestamp()
        );
        CREATE UNIQUE INDEX asset_import_preset_name ON asset_import_presets (administrator_id, lower(name));
        GRANT SELECT, INSERT ON asset_import_presets TO nexus_app;
        GRANT UPDATE (name, revision, signature, configuration, updated_at) ON asset_import_presets TO nexus_app;
    """)


def downgrade():
    raise RuntimeError(
        "Restore the pre-0010 checkpoint to remove worksheet provenance."
    )
