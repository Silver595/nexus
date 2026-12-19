"""Support historical custody allocations with unknown assignment dates."""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE allocations
            ALTER COLUMN assigned_at DROP NOT NULL,
            ADD COLUMN assigned_at_precision text NOT NULL DEFAULT 'exact'
                CHECK (assigned_at_precision IN ('exact', 'unknown')),
            ADD COLUMN observed_at date,
            ADD COLUMN source_provenance text CHECK (length(source_provenance) <= 240);

        ALTER TABLE allocations
            ADD CONSTRAINT allocations_assigned_date_state CHECK (
                (assigned_at_precision = 'exact' AND assigned_at IS NOT NULL)
                OR (assigned_at_precision = 'unknown' AND assigned_at IS NULL)
            );

        ALTER TABLE allocations DROP CONSTRAINT allocations_check;
        ALTER TABLE allocations ADD CONSTRAINT allocations_check
            CHECK (expected_return_at IS NULL OR assigned_at IS NULL OR expected_return_at >= assigned_at);

        ALTER TABLE allocations DROP CONSTRAINT allocations_check1;
        ALTER TABLE allocations ADD CONSTRAINT allocations_check1
            CHECK (returned_at IS NULL OR assigned_at IS NULL OR returned_at >= assigned_at);

        DROP INDEX allocations_by_holder;
        CREATE INDEX allocations_by_holder
            ON allocations (person_id, assigned_at DESC NULLS LAST, id DESC);
    """)


def downgrade():
    op.execute("""
        DROP INDEX allocations_by_holder;
        CREATE INDEX allocations_by_holder
            ON allocations (person_id, assigned_at DESC, id DESC);

        ALTER TABLE allocations DROP CONSTRAINT allocations_check1;
        ALTER TABLE allocations ADD CONSTRAINT allocations_check1
            CHECK (returned_at >= assigned_at);

        ALTER TABLE allocations DROP CONSTRAINT allocations_check;
        ALTER TABLE allocations ADD CONSTRAINT allocations_check
            CHECK (expected_return_at >= assigned_at);

        ALTER TABLE allocations
            DROP CONSTRAINT allocations_assigned_date_state,
            DROP COLUMN source_provenance,
            DROP COLUMN observed_at,
            DROP COLUMN assigned_at_precision,
            ALTER COLUMN assigned_at SET NOT NULL;
    """)
