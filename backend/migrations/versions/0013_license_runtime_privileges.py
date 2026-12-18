"""Limit runtime writes to license metadata and valid lifecycle transitions."""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        REVOKE INSERT ON license_entitlements, license_allocations FROM nexus_app;
        REVOKE UPDATE (reference) ON license_entitlements FROM nexus_app;
        GRANT INSERT (product_id, reference, license_type, allocation_model, quantity, vendor,
            invoice_reference, purchased_on, effective_on, expires_on, renewal_on, billing_frequency,
            amount, currency, credential_id) ON license_entitlements TO nexus_app;
        GRANT INSERT (entitlement_id, allocation_model, person_id, asset_id, assigned_by)
            ON license_allocations TO nexus_app;

        DROP TRIGGER license_allocation_capacity ON license_allocations;
        CREATE TRIGGER license_allocation_capacity AFTER INSERT OR UPDATE OF revoked_at, revoked_by
            ON license_allocations FOR EACH ROW EXECUTE FUNCTION public.update_license_capacity();
    """)


def downgrade():
    op.execute("""
        DROP TRIGGER license_allocation_capacity ON license_allocations;
        CREATE TRIGGER license_allocation_capacity AFTER INSERT OR UPDATE OF revoked_at
            ON license_allocations FOR EACH ROW EXECUTE FUNCTION public.update_license_capacity();
        GRANT INSERT ON license_entitlements, license_allocations TO nexus_app;
        GRANT UPDATE (reference) ON license_entitlements TO nexus_app;
    """)
