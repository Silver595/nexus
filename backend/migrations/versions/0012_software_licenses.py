"""Add software catalog, entitlements and license history."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE software_products (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            publisher text NOT NULL CHECK (length(btrim(publisher)) BETWEEN 1 AND 120),
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
            edition text NOT NULL DEFAULT '',
            product_version text NOT NULL DEFAULT '',
            description text,
            version integer NOT NULL DEFAULT 1,
            archived_at timestamptz
        );
        CREATE UNIQUE INDEX software_product_identity ON software_products
            (lower(publisher), lower(name), lower(edition), lower(product_version));

        CREATE TABLE license_entitlements (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            product_id uuid NOT NULL REFERENCES software_products(id),
            reference text NOT NULL CHECK (length(btrim(reference)) BETWEEN 1 AND 64),
            license_type text NOT NULL CHECK (license_type IN ('subscription', 'perpetual')),
            allocation_model text NOT NULL CHECK (allocation_model IN ('user', 'device')),
            quantity integer CHECK (quantity BETWEEN 1 AND 1000000000),
            allocated integer NOT NULL DEFAULT 0 CHECK (allocated >= 0),
            vendor text,
            invoice_reference text,
            purchased_on date,
            effective_on date,
            expires_on date,
            renewal_on date,
            billing_frequency text CHECK (billing_frequency IN ('monthly', 'quarterly', 'annual', 'one_time', 'other')),
            amount numeric(18, 6) CHECK (amount >= 0),
            currency text CHECK (currency ~ '^[A-Z]{3}$'),
            credential_id uuid REFERENCES credentials(id),
            version integer NOT NULL DEFAULT 1,
            archived_at timestamptz,
            UNIQUE (id, allocation_model),
            CONSTRAINT license_capacity CHECK (quantity IS NULL OR allocated <= quantity),
            CHECK (archived_at IS NULL OR allocated = 0),
            CHECK ((amount IS NULL) = (currency IS NULL)),
            CHECK (expires_on IS NULL OR effective_on IS NULL OR expires_on >= effective_on),
            CHECK (renewal_on IS NULL OR effective_on IS NULL OR renewal_on >= effective_on)
        );
        CREATE UNIQUE INDEX license_reference_identity ON license_entitlements (lower(reference));
        CREATE INDEX license_product ON license_entitlements (product_id);
        CREATE INDEX license_expiry ON license_entitlements (expires_on) WHERE archived_at IS NULL;
        CREATE INDEX license_renewal ON license_entitlements (renewal_on) WHERE archived_at IS NULL;

        CREATE TABLE license_allocations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            entitlement_id uuid NOT NULL,
            allocation_model text NOT NULL,
            person_id uuid REFERENCES people(id),
            asset_id uuid REFERENCES assets(id),
            assigned_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            assigned_by uuid NOT NULL REFERENCES auth_users(id),
            revoked_at timestamptz,
            revoked_by uuid REFERENCES auth_users(id),
            FOREIGN KEY (entitlement_id, allocation_model) REFERENCES license_entitlements(id, allocation_model),
            CHECK ((allocation_model = 'user' AND person_id IS NOT NULL AND asset_id IS NULL)
                OR (allocation_model = 'device' AND asset_id IS NOT NULL AND person_id IS NULL)),
            CHECK ((revoked_at IS NULL) = (revoked_by IS NULL))
        );
        CREATE UNIQUE INDEX license_active_person ON license_allocations (entitlement_id, person_id)
            WHERE person_id IS NOT NULL AND revoked_at IS NULL;
        CREATE UNIQUE INDEX license_active_asset ON license_allocations (entitlement_id, asset_id)
            WHERE asset_id IS NOT NULL AND revoked_at IS NULL;
        CREATE INDEX license_allocation_history ON license_allocations (entitlement_id, assigned_at DESC, id DESC);

        CREATE TABLE license_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            product_id uuid REFERENCES software_products(id),
            entitlement_id uuid REFERENCES license_entitlements(id),
            actor_id uuid NOT NULL REFERENCES auth_users(id),
            action text NOT NULL CHECK (action IN
                ('created', 'edited', 'archived', 'restored', 'assigned', 'revoked', 'reassigned', 'renewed', 'imported')),
            details jsonb NOT NULL DEFAULT '{}',
            occurred_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            CHECK ((product_id IS NULL) <> (entitlement_id IS NULL))
        );
        CREATE INDEX license_event_history ON license_events (entitlement_id, id DESC);
        CREATE INDEX software_event_history ON license_events (product_id, id DESC);

        CREATE FUNCTION public.update_license_capacity() RETURNS trigger
            LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                UPDATE public.license_entitlements SET allocated = allocated + 1
                WHERE id = NEW.entitlement_id AND archived_at IS NULL;
                IF NOT FOUND THEN
                    RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'license_capacity',
                        MESSAGE = 'Entitlement must be active';
                END IF;
            ELSIF OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL THEN
                UPDATE public.license_entitlements SET allocated = allocated - 1 WHERE id = NEW.entitlement_id;
            ELSE
                RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'license_revocation',
                    MESSAGE = 'An allocation can only be revoked once';
            END IF;
            RETURN NEW;
        END;
        $$;
        REVOKE ALL ON FUNCTION public.update_license_capacity() FROM PUBLIC;
        CREATE TRIGGER license_allocation_capacity AFTER INSERT OR UPDATE OF revoked_at ON license_allocations
            FOR EACH ROW EXECUTE FUNCTION public.update_license_capacity();

        GRANT SELECT, INSERT ON software_products, license_entitlements, license_allocations, license_events TO nexus_app;
        GRANT UPDATE (publisher, name, edition, product_version, description, version, archived_at)
            ON software_products TO nexus_app;
        GRANT UPDATE (product_id, reference, license_type, allocation_model, quantity, vendor, invoice_reference,
            purchased_on, effective_on, expires_on, renewal_on, billing_frequency, amount, currency,
            credential_id, version, archived_at) ON license_entitlements TO nexus_app;
        GRANT UPDATE (revoked_at, revoked_by) ON license_allocations TO nexus_app;

        ALTER TABLE asset_imports DROP CONSTRAINT asset_imports_target_check;
        ALTER TABLE asset_imports ADD CONSTRAINT asset_imports_target_check
            CHECK (target IN ('assets', 'people', 'licenses'));
    """)


def downgrade():
    raise RuntimeError("Restore a pre-0012 backup to remove software license records.")
