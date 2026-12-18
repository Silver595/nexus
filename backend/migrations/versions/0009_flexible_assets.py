"""Add category field definitions and location-scoped stock."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE asset_categories
          ADD tracking_mode text NOT NULL DEFAULT 'individual' CHECK (tracking_mode IN ('individual', 'quantity')),
          ADD definition_revision integer NOT NULL DEFAULT 1 CHECK (definition_revision > 0),
          ADD UNIQUE (id, tracking_mode);
        CREATE TABLE asset_category_fields (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          category_id uuid NOT NULL REFERENCES asset_categories(id),
          key text NOT NULL CHECK (key ~ '^[a-z][a-z0-9_]{0,39}$'),
          label text NOT NULL CHECK (length(btrim(label)) BETWEEN 1 AND 80),
          kind text NOT NULL CHECK (kind IN ('text', 'integer', 'decimal', 'boolean', 'date', 'enum')),
          display_order smallint NOT NULL CHECK (display_order BETWEEN 0 AND 999),
          required boolean NOT NULL,
          rules jsonb NOT NULL CHECK (jsonb_typeof(rules) = 'object' AND octet_length(rules::text) <= 8192),
          retired_at timestamptz,
          CONSTRAINT asset_category_field_key UNIQUE (category_id, key)
        );
        ALTER TABLE assets
          ADD tracking_mode text NOT NULL DEFAULT 'individual',
          ADD field_values jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(field_values) = 'object' AND octet_length(field_values::text) <= 24576),
          ADD stock_key text CHECK (stock_key ~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$'),
          ADD stock_location_id uuid REFERENCES locations(id),
          ADD stock_quantity integer,
          ADD FOREIGN KEY (category_id, tracking_mode) REFERENCES asset_categories(id, tracking_mode),
          ADD CONSTRAINT asset_stock_shape CHECK (
            (tracking_mode = 'individual' AND stock_key IS NULL AND stock_location_id IS NULL AND stock_quantity IS NULL)
            OR (tracking_mode = 'quantity' AND stock_key IS NOT NULL AND stock_location_id IS NOT NULL
                AND stock_quantity IS NOT NULL AND stock_quantity >= 0 AND (archived_at IS NULL OR stock_quantity = 0))
          );
        CREATE UNIQUE INDEX asset_stock_location_key ON assets (category_id, lower(stock_key), stock_location_id)
          WHERE tracking_mode = 'quantity';
        CREATE TABLE asset_stock_movements (
          id uuid PRIMARY KEY,
          actor_id uuid NOT NULL REFERENCES auth_users(id),
          asset_id uuid NOT NULL REFERENCES assets(id),
          location_id uuid NOT NULL REFERENCES locations(id),
          destination_id uuid REFERENCES assets(id),
          destination_location_id uuid REFERENCES locations(id),
          kind text NOT NULL CHECK (kind IN ('addition', 'withdrawal', 'adjustment', 'transfer')),
          delta integer NOT NULL CHECK (delta BETWEEN -1000000000 AND 1000000000 AND delta <> 0),
          balance integer NOT NULL CHECK (balance >= 0),
          destination_balance integer CHECK (destination_balance >= 0),
          reason text NOT NULL CHECK (length(btrim(reason)) BETWEEN 1 AND 200),
          fingerprint text NOT NULL CHECK (length(fingerprint) = 64),
          occurred_at timestamptz NOT NULL DEFAULT statement_timestamp(),
          CHECK ((kind = 'addition' AND delta > 0) OR (kind IN ('withdrawal', 'transfer') AND delta < 0) OR kind = 'adjustment'),
          CHECK ((kind = 'transfer' AND destination_id IS NOT NULL AND destination_id <> asset_id
                  AND destination_location_id IS NOT NULL AND destination_location_id <> location_id
                  AND destination_balance IS NOT NULL)
                 OR (kind <> 'transfer' AND destination_id IS NULL AND destination_location_id IS NULL AND destination_balance IS NULL))
        );
        CREATE INDEX asset_stock_history ON asset_stock_movements (asset_id, occurred_at DESC, id DESC);
        CREATE INDEX asset_stock_received ON asset_stock_movements (destination_id, occurred_at DESC, id DESC)
          WHERE destination_id IS NOT NULL;
        CREATE FUNCTION require_individual_asset() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF EXISTS (SELECT 1 FROM assets WHERE id = NEW.asset_id AND tracking_mode = 'quantity') THEN
            RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'individual_asset_required',
              MESSAGE = 'This operation requires an individual asset';
          END IF;
          RETURN NEW;
        END;
        $$;
        CREATE TRIGGER stock_identifier_guard BEFORE INSERT OR UPDATE OF asset_id ON asset_identifiers
          FOR EACH ROW EXECUTE FUNCTION require_individual_asset();
        CREATE TRIGGER stock_allocation_guard BEFORE INSERT OR UPDATE OF asset_id ON allocations
          FOR EACH ROW EXECUTE FUNCTION require_individual_asset();
        GRANT UPDATE (definition_revision) ON asset_categories TO nexus_app;
        GRANT SELECT, INSERT ON asset_category_fields, asset_stock_movements TO nexus_app;
        GRANT UPDATE (label, display_order, required, rules, retired_at) ON asset_category_fields TO nexus_app;
        GRANT UPDATE (field_values, stock_quantity) ON assets TO nexus_app;
    """)


def downgrade():
    raise RuntimeError("Restore a pre-0009 backup to remove the flexible asset schema.")
