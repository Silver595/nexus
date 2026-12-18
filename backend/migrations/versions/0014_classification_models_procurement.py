"""Add hierarchical categories, reusable asset models, vendors and procurement."""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE asset_categories
            ADD COLUMN parent_id uuid REFERENCES asset_categories(id) CHECK (parent_id <> id);
        DROP INDEX asset_category_name_key;
        CREATE UNIQUE INDEX asset_category_name_key
            ON asset_categories (lower(name), parent_id) NULLS NOT DISTINCT;
        CREATE INDEX asset_categories_parent ON asset_categories (parent_id)
            WHERE parent_id IS NOT NULL;
        GRANT UPDATE (parent_id) ON asset_categories TO nexus_app;

        CREATE TABLE asset_models (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            category_id uuid NOT NULL REFERENCES asset_categories(id),
            manufacturer text CHECK (length(btrim(manufacturer)) BETWEEN 1 AND 100),
            manufacturer_key text GENERATED ALWAYS AS (
                lower(btrim(regexp_replace(coalesce(manufacturer, ''), '[[:space:]]+', ' ', 'g')))
            ) STORED NOT NULL,
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
            name_key text GENERATED ALWAYS AS (
                lower(btrim(regexp_replace(name, '[[:space:]]+', ' ', 'g')))
            ) STORED NOT NULL,
            suggested_name text CHECK (length(btrim(suggested_name)) BETWEEN 1 AND 120),
            default_attributes jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (
                jsonb_typeof(default_attributes) = 'object' AND octet_length(default_attributes::text) <= 4096
            ),
            default_field_values jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (
                jsonb_typeof(default_field_values) = 'object' AND octet_length(default_field_values::text) <= 24576
            ),
            notes text CHECK (length(notes) <= 2000),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            archived_at timestamptz
        );
        CREATE UNIQUE INDEX asset_model_identity
            ON asset_models (category_id, manufacturer_key, name_key);
        CREATE INDEX asset_models_by_category ON asset_models (category_id);

        CREATE TABLE vendors (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
            contact_name text CHECK (length(btrim(contact_name)) BETWEEN 1 AND 120),
            email text CHECK (length(email) <= 254),
            phone text CHECK (length(phone) <= 50),
            notes text CHECK (length(notes) <= 1000),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            archived_at timestamptz
        );
        CREATE UNIQUE INDEX vendor_name_key
            ON vendors (lower(btrim(regexp_replace(name, '[[:space:]]+', ' ', 'g'))));

        CREATE TABLE procurements (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            vendor_id uuid NOT NULL REFERENCES vendors(id),
            invoice_reference text NOT NULL CHECK (length(btrim(invoice_reference)) BETWEEN 1 AND 120),
            purchase_date date,
            currency text CHECK (currency ~ '^[A-Z]{3}$'),
            tax_basis text CHECK (tax_basis IN ('excl_gst', 'incl_gst', 'exempt', 'unknown')),
            notes text CHECK (length(notes) <= 1000),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            archived_at timestamptz
        );
        CREATE UNIQUE INDEX procurement_vendor_invoice_key
            ON procurements (vendor_id, lower(btrim(regexp_replace(invoice_reference, '[[:space:]]+', ' ', 'g'))));
        CREATE INDEX procurements_vendor ON procurements (vendor_id);

        ALTER TABLE assets
            ADD COLUMN model_id uuid REFERENCES asset_models(id),
            ADD COLUMN procurement_id uuid REFERENCES procurements(id),
            ADD COLUMN ownership text CHECK (length(btrim(ownership)) BETWEEN 1 AND 120),
            ADD COLUMN tax_basis text CHECK (tax_basis IN ('excl_gst', 'incl_gst', 'exempt', 'unknown'));
        CREATE INDEX assets_by_model ON assets (model_id) WHERE model_id IS NOT NULL;
        CREATE INDEX assets_by_procurement ON assets (procurement_id) WHERE procurement_id IS NOT NULL;

        GRANT SELECT, INSERT ON asset_models, vendors, procurements TO nexus_app;
        GRANT UPDATE (category_id, manufacturer, name, suggested_name, default_attributes,
            default_field_values, notes, version, updated_at, archived_at)
            ON asset_models TO nexus_app;
        GRANT UPDATE (name, contact_name, email, phone, notes, version, updated_at, archived_at)
            ON vendors TO nexus_app;
        GRANT UPDATE (vendor_id, invoice_reference, purchase_date, currency, tax_basis,
            notes, version, updated_at, archived_at)
            ON procurements TO nexus_app;
        GRANT UPDATE (model_id, procurement_id, ownership, tax_basis) ON assets TO nexus_app;
    """)


def downgrade():
    raise RuntimeError(
        "Restore a pre-0014 checkpoint to remove classification hierarchy, models and procurement."
    )
