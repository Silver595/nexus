"""Add the people directory and preserve asset custody history."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = depends_on = None

REFERENCES = ("departments", "designations", "locations")
OLD_ACTIONS = "'created', 'updated', 'identifiers_changed', 'archived', 'restored'"
NEW_ACTIONS = "'assigned', 'returned', 'transferred'"


def upgrade():
    for table in REFERENCES:
        parent = (
            ", parent_id uuid REFERENCES locations (id) CHECK (parent_id <> id)"
            if table == "locations"
            else ""
        )
        op.execute(f"""
            CREATE TABLE {table} (
                id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
                name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
                description text CHECK (length(description) <= 1000),
                version integer NOT NULL DEFAULT 1 CHECK (version > 0),
                archived_at timestamptz
                {parent}
            )
        """)
        scope = ", parent_id) NULLS NOT DISTINCT" if table == "locations" else ")"
        op.execute(
            f"CREATE UNIQUE INDEX {table}_name_key ON {table} (lower(name){scope}"
        )
    op.execute("""
        CREATE TABLE people (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            person_code text NOT NULL CHECK (person_code ~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$'),
            full_name text NOT NULL CHECK (length(full_name) BETWEEN 1 AND 120),
            email text CHECK (length(email) <= 254),
            phone text CHECK (length(phone) <= 50),
            department_id uuid REFERENCES departments (id),
            designation_id uuid REFERENCES designations (id),
            location_id uuid REFERENCES locations (id),
            employment_type text NOT NULL CHECK (employment_type IN ('employee', 'contractor', 'other')),
            status text NOT NULL CHECK (status IN ('active', 'inactive')),
            joined_at date,
            left_at date,
            notes text CHECK (length(notes) <= 2000),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            archived_at timestamptz,
            CHECK (left_at >= joined_at)
        )
    """)
    for statement in (
        "CREATE UNIQUE INDEX people_code_key ON people (lower(person_code))",
        "CREATE INDEX people_department ON people (department_id)",
        "CREATE INDEX people_search ON people USING gin ((full_name || chr(31) || person_code || chr(31) || coalesce(email, '')) gin_trgm_ops)",
    ):
        op.execute(statement)
    conditions = "'new', 'good', 'fair', 'damaged', 'non_functional', 'unknown'"
    op.execute(f"""
        CREATE TABLE allocations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            asset_id uuid NOT NULL REFERENCES assets (id),
            person_id uuid NOT NULL REFERENCES people (id),
            assigned_at date NOT NULL,
            expected_return_at date CHECK (expected_return_at >= assigned_at),
            returned_at date CHECK (returned_at >= assigned_at),
            assignment_condition text NOT NULL CHECK (assignment_condition IN ({conditions})),
            return_condition text CHECK (return_condition IN ({conditions})),
            assigned_by uuid NOT NULL REFERENCES auth_users (id),
            returned_by uuid REFERENCES auth_users (id),
            assignment_notes text CHECK (length(assignment_notes) <= 1000),
            return_notes text CHECK (length(return_notes) <= 1000),
            disposition text CHECK (disposition IN ('returned', 'transferred')),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CHECK (num_nonnulls(returned_at, returned_by, return_condition, disposition) IN (0, 4))
        )
    """)
    for statement in (
        "CREATE UNIQUE INDEX allocations_current ON allocations (asset_id) WHERE returned_at IS NULL",
        "CREATE INDEX allocations_by_holder ON allocations (person_id, assigned_at DESC, id DESC)",
        "CREATE INDEX allocations_by_asset ON allocations (asset_id, assigned_at DESC, id DESC)",
        "CREATE INDEX allocations_open_holder ON allocations (person_id) WHERE returned_at IS NULL",
        "CREATE INDEX allocations_due ON allocations (expected_return_at) WHERE returned_at IS NULL",
    ):
        op.execute(statement)
    op.execute("""
        CREATE TABLE allocation_batches (
            id uuid PRIMARY KEY,
            actor_id uuid NOT NULL REFERENCES auth_users (id),
            fingerprint text NOT NULL,
            result jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE FUNCTION check_allocated_holder_state() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
            IF TG_TABLE_NAME = 'assets' THEN
                IF (NEW.archived_at IS NOT NULL OR NEW.status <> 'in_use')
                   AND EXISTS (SELECT 1 FROM allocations WHERE asset_id = NEW.id AND returned_at IS NULL) THEN
                    RAISE check_violation USING CONSTRAINT = 'allocated_asset_state',
                        MESSAGE = 'Resolve the active allocation first';
                END IF;
            ELSE
                IF (NEW.archived_at IS NOT NULL OR NEW.status <> 'active')
                   AND EXISTS (SELECT 1 FROM allocations WHERE person_id = NEW.id AND returned_at IS NULL) THEN
                    RAISE check_violation USING CONSTRAINT = 'allocated_person_state',
                        MESSAGE = 'Resolve outstanding allocations first';
                END IF;
            END IF;
            RETURN NEW;
        END
        $$
    """)
    for table in ("assets", "people"):
        op.execute(f"""
            CREATE TRIGGER {table}_allocation_guard BEFORE UPDATE OF status, archived_at
            ON {table} FOR EACH ROW EXECUTE FUNCTION check_allocated_holder_state()
        """)
    op.execute("""
        CREATE FUNCTION check_new_allocation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
            PERFORM 1 FROM assets WHERE id = NEW.asset_id AND status = 'in_use'
                AND archived_at IS NULL FOR UPDATE;
            IF NOT FOUND THEN
                RAISE check_violation USING CONSTRAINT = 'allocated_asset_state',
                    MESSAGE = 'Asset is ineligible';
            END IF;
            PERFORM 1 FROM people WHERE id = NEW.person_id AND status = 'active'
                AND archived_at IS NULL FOR UPDATE;
            IF NOT FOUND THEN
                RAISE check_violation USING CONSTRAINT = 'allocated_person_state',
                    MESSAGE = 'Person is ineligible';
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER allocation_eligibility BEFORE INSERT ON allocations
        FOR EACH ROW EXECUTE FUNCTION check_new_allocation()
    """)
    op.execute(f"""
        ALTER TABLE asset_activity DROP CONSTRAINT asset_activity_action_check,
        ADD CONSTRAINT asset_activity_action_check CHECK (action IN ({OLD_ACTIONS}, {NEW_ACTIONS}))
    """)
    op.execute("""
        ALTER TABLE asset_imports ADD COLUMN target text NOT NULL DEFAULT 'assets'
            CHECK (target IN ('assets', 'people'))
    """)
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON people, departments, designations, locations TO nexus_app"
    )
    op.execute("GRANT SELECT, INSERT ON allocations, allocation_batches TO nexus_app")
    op.execute("""
        GRANT UPDATE (returned_at, returned_by, return_condition, return_notes, disposition, version, updated_at)
        ON allocations TO nexus_app
    """)


def downgrade():
    op.execute(
        "DELETE FROM asset_import_rows WHERE import_id IN (SELECT id FROM asset_imports WHERE target = 'people')"
    )
    op.execute("DELETE FROM asset_imports WHERE target = 'people'")
    op.execute("ALTER TABLE asset_imports DROP COLUMN target")
    op.execute(f"DELETE FROM asset_activity WHERE action IN ({NEW_ACTIONS})")
    op.execute(f"""
        ALTER TABLE asset_activity DROP CONSTRAINT asset_activity_action_check,
        ADD CONSTRAINT asset_activity_action_check CHECK (action IN ({OLD_ACTIONS}))
    """)
    op.execute("DROP TRIGGER assets_allocation_guard ON assets")
    op.execute("DROP TRIGGER people_allocation_guard ON people")
    op.execute(
        "DROP TABLE allocation_batches, allocations, people, locations, designations, departments"
    )
    op.execute("DROP FUNCTION check_allocated_holder_state(), check_new_allocation()")
