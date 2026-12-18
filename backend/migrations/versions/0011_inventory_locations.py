"""Link individual inventory to an existing physical location."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
      ALTER TABLE assets ADD inventory_location_id uuid REFERENCES locations(id),
        ADD CONSTRAINT individual_inventory_location CHECK (tracking_mode='individual' OR inventory_location_id IS NULL);
      CREATE INDEX assets_inventory_location ON assets (inventory_location_id) WHERE inventory_location_id IS NOT NULL;
      GRANT UPDATE (inventory_location_id) ON assets TO nexus_app;
    """)


def downgrade():
    raise RuntimeError("Restore a checkpoint to remove imported inventory locations.")
