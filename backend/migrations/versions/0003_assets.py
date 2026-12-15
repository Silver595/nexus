"""Add asset inventory, scoped identifiers and append-only activity."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION asset_valid_imei(value text) RETURNS boolean
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
        RETURN CASE WHEN value ~ '^[0-9]{15}$' AND value <> '000000000000000' THEN (
            SELECT sum(CASE WHEN position % 2 = 0 AND digit >= 5 THEN digit * 2 - 9
                            WHEN position % 2 = 0 THEN digit * 2 ELSE digit END) % 10 = 0
            FROM generate_series(1, 15) AS digits(position)
            CROSS JOIN LATERAL (SELECT substr(value, position, 1)::integer AS digit) AS parsed
        ) ELSE false END
    """)
    op.execute("REVOKE ALL ON FUNCTION asset_valid_imei(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION asset_valid_imei(text) TO nexus_app")
    op.execute("""
        CREATE TABLE asset_categories (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name text NOT NULL CHECK (
                length(name) BETWEEN 1 AND 80
                AND name = btrim(regexp_replace(name, '[[:space:]]+', ' ', 'g'))
            ),
            description text CHECK (length(description) <= 1000),
            attribute_profile text NOT NULL CHECK (
                attribute_profile IN ('general', 'computer', 'mobile', 'monitor', 'network')
            ),
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT statement_timestamp()
        )
    """)
    op.execute(
        "CREATE UNIQUE INDEX asset_category_name_key ON asset_categories (lower(name))"
    )
    op.execute("""
        CREATE TABLE assets (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            asset_code text NOT NULL CHECK (asset_code ~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$'),
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
            category_id uuid NOT NULL REFERENCES asset_categories (id),
            manufacturer text CHECK (length(btrim(manufacturer)) BETWEEN 1 AND 100),
            manufacturer_key text GENERATED ALWAYS AS (
                lower(btrim(regexp_replace(coalesce(manufacturer, ''), '[[:space:]]+', ' ', 'g')))
            ) STORED NOT NULL,
            model text CHECK (length(btrim(model)) BETWEEN 1 AND 100),
            status text NOT NULL CHECK (
                status IN ('available', 'in_use', 'maintenance', 'retired', 'missing', 'disposed')
            ),
            condition text NOT NULL CHECK (
                condition IN ('new', 'good', 'fair', 'damaged', 'non_functional', 'unknown')
            ),
            purchase_date date,
            purchase_cost numeric(14, 2),
            currency text,
            warranty_expiry date,
            description text CHECK (length(description) <= 2000),
            custom_attributes jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (
                jsonb_typeof(custom_attributes) = 'object' AND octet_length(custom_attributes::text) <= 4096
            ),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            archived_at timestamptz,
            CONSTRAINT asset_identifier_scope_key UNIQUE (id, category_id, manufacturer_key),
            CONSTRAINT asset_purchase_pair CHECK (
                (purchase_cost IS NULL AND currency IS NULL)
                OR (purchase_cost IS NOT NULL AND purchase_cost >= 0 AND purchase_cost <> 'NaN'
                    AND currency IS NOT NULL AND currency ~ '^[A-Z]{3}$')
            )
        )
    """)
    op.execute("CREATE UNIQUE INDEX asset_code_key ON assets (lower(asset_code))")
    op.execute("CREATE INDEX assets_by_category ON assets (category_id)")
    op.execute(
        "CREATE INDEX active_assets_by_updated_at ON assets (updated_at DESC, id DESC) WHERE archived_at IS NULL"
    )
    op.execute("""
        CREATE TABLE asset_identifiers (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            asset_id uuid NOT NULL,
            category_id uuid NOT NULL,
            manufacturer_key text NOT NULL,
            identifier_type text NOT NULL,
            identifier_value text NOT NULL CHECK (length(identifier_value) BETWEEN 1 AND 128),
            normalized_value text GENERATED ALWAYS AS (
                CASE WHEN identifier_type IN ('serial', 'service_tag')
                THEN lower(btrim(regexp_replace(identifier_value, '^[[:space:]]+|[[:space:]]+$', '', 'g')))
                ELSE regexp_replace(identifier_value, '^[[:space:]]+|[[:space:]]+$', '', 'g')
                END
            ) STORED NOT NULL CHECK (length(normalized_value) > 0),
            slot smallint NOT NULL,
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            CONSTRAINT identifier_asset_scope FOREIGN KEY (asset_id, category_id, manufacturer_key)
                REFERENCES assets (id, category_id, manufacturer_key) ON UPDATE CASCADE,
            CONSTRAINT identifier_slot_key UNIQUE (asset_id, identifier_type, slot),
            CONSTRAINT identifier_type_slot CHECK (
                (identifier_type IN ('serial', 'service_tag') AND slot = 1)
                OR (identifier_type = 'imei' AND slot IN (1, 2) AND normalized_value ~ '^[0-9]{15}$')
                OR (identifier_type = 'barcode' AND slot BETWEEN 1 AND 8)
            ),
            CONSTRAINT identifier_imei_checksum CHECK (
                identifier_type <> 'imei' OR asset_valid_imei(normalized_value)
            ),
            CONSTRAINT service_tag_needs_manufacturer CHECK (
                identifier_type <> 'service_tag' OR manufacturer_key <> ''
            )
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX asset_serial_scope_key
        ON asset_identifiers (category_id, manufacturer_key, normalized_value)
        WHERE identifier_type = 'serial' AND manufacturer_key <> ''
    """)
    op.execute("""
        CREATE UNIQUE INDEX asset_service_tag_scope_key
        ON asset_identifiers (manufacturer_key, normalized_value) WHERE identifier_type = 'service_tag'
    """)
    op.execute("""
        CREATE UNIQUE INDEX asset_global_identifier_key
        ON asset_identifiers (identifier_type, normalized_value) WHERE identifier_type IN ('imei', 'barcode')
    """)
    op.execute("""
        CREATE TABLE asset_activity (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            asset_id uuid NOT NULL REFERENCES assets (id),
            administrator_id uuid NOT NULL REFERENCES auth_users (id),
            action text NOT NULL CHECK (
                action IN ('created', 'updated', 'identifiers_changed', 'archived', 'restored')
            ),
            occurred_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            metadata jsonb NOT NULL CHECK (
                jsonb_typeof(metadata) = 'object' AND octet_length(metadata::text) <= 1024
            )
        )
    """)
    op.execute(
        "CREATE INDEX asset_activity_by_asset ON asset_activity (asset_id, id DESC)"
    )
    op.execute(
        "GRANT SELECT, INSERT ON asset_categories, assets, asset_identifiers, asset_activity TO nexus_app"
    )
    op.execute(
        "GRANT UPDATE (name, description, updated_at) ON asset_categories TO nexus_app"
    )
    op.execute("""
        GRANT UPDATE (asset_code, name, category_id, manufacturer, model, status, condition,
            purchase_date, purchase_cost, currency, warranty_expiry, description, custom_attributes,
            version, updated_at, archived_at) ON assets TO nexus_app
    """)
    op.execute("GRANT DELETE ON asset_identifiers TO nexus_app")


def downgrade() -> None:
    op.execute("DROP TABLE asset_activity, asset_identifiers, assets, asset_categories")
    op.execute("DROP FUNCTION asset_valid_imei(text)")
