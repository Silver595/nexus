"""Allow multiple serials per asset while preserving scoped uniqueness."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SERVICE_AND_OTHER_SLOTS = """
    (identifier_type = 'service_tag' AND slot = 1)
    OR (identifier_type = 'imei' AND slot IN (1, 2) AND normalized_value ~ '^[0-9]{15}$')
    OR (identifier_type = 'barcode' AND slot BETWEEN 1 AND 8)
"""


def upgrade() -> None:
    op.execute("ALTER TABLE asset_identifiers DROP CONSTRAINT identifier_type_slot")
    op.execute(f"""
        ALTER TABLE asset_identifiers ADD CONSTRAINT identifier_type_slot CHECK (
            (identifier_type = 'serial' AND slot BETWEEN 1 AND 8)
            OR {SERVICE_AND_OTHER_SLOTS}
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX asset_serial_per_asset_key
            ON asset_identifiers (asset_id, normalized_value) WHERE identifier_type = 'serial'
    """)


def downgrade() -> None:
    # Refuse the downgrade if data uses the new slots. Preserve those identifiers.
    op.execute("ALTER TABLE asset_identifiers DROP CONSTRAINT identifier_type_slot")
    op.execute(f"""
        ALTER TABLE asset_identifiers ADD CONSTRAINT identifier_type_slot CHECK (
            (identifier_type = 'serial' AND slot = 1)
            OR {SERVICE_AND_OTHER_SLOTS}
        )
    """)
    op.execute("DROP INDEX asset_serial_per_asset_key")
