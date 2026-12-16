"""Store credential metadata, access auditing, and durable vault operation intents."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE auth_sessions ADD COLUMN credential_access_until timestamptz"
    )
    op.execute("GRANT UPDATE (credential_access_until) ON auth_sessions TO nexus_app")
    op.execute(
        "ALTER TABLE auth_rate_limits DROP CONSTRAINT auth_rate_limits_action_check"
    )
    op.execute("""
        ALTER TABLE auth_rate_limits ADD CHECK (
            action IN ('login', 'password_change', 'credential_reauth', 'credential_access')
        )
    """)
    op.execute("""
        CREATE TABLE credentials (
            id uuid PRIMARY KEY,
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
            credential_type text NOT NULL CHECK (credential_type IN (
                'account', 'ssh', 'network', 'application', 'database', 'api', 'wifi', 'vpn', 'license', 'custom'
            )),
            username text CHECK (length(username) <= 100),
            service text CHECK (length(service) <= 180),
            description text CHECK (length(description) <= 400),
            fields text[] NOT NULL CHECK (
                cardinality(fields) BETWEEN 1 AND 4 AND fields <@ ARRAY[
                    'password','private_key','passphrase','token','license_key','secret_1','secret_2','secret_3','secret_4'
                ]::text[]
            ),
            secret_version integer NOT NULL DEFAULT 0 CHECK (secret_version >= 0),
            expires_at date,
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            archived_at timestamptz
        )
    """)
    op.execute("""
        CREATE INDEX credential_active_updated ON credentials (updated_at DESC, id DESC) WHERE archived_at IS NULL;
        CREATE TABLE credential_assets (
            credential_id uuid NOT NULL REFERENCES credentials(id),
            asset_id uuid NOT NULL REFERENCES assets(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (credential_id, asset_id)
        );
        CREATE INDEX credentials_by_asset ON credential_assets (asset_id, credential_id);
        CREATE TABLE credential_operations (
            id uuid PRIMARY KEY,
            credential_id uuid NOT NULL REFERENCES credentials(id),
            actor_id uuid NOT NULL REFERENCES auth_users(id),
            expected_version integer NOT NULL CHECK (expected_version >= 0),
            fields text[] NOT NULL CHECK (cardinality(fields) BETWEEN 1 AND 4),
            created_at timestamptz NOT NULL DEFAULT now(),
            completed_at timestamptz
        );
        CREATE UNIQUE INDEX one_pending_credential_operation
            ON credential_operations (credential_id) WHERE completed_at IS NULL;
        CREATE TABLE credential_activity (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            credential_id uuid NOT NULL REFERENCES credentials(id),
            actor_id uuid NOT NULL REFERENCES auth_users(id),
            event_type text NOT NULL CHECK (event_type IN (
                'created', 'edited', 'replaced', 'reveal', 'clipboard_access', 'linked', 'unlinked',
                'archived', 'restored', 'reconciled'
            )),
            outcome text NOT NULL CHECK (outcome IN ('success','denied','unavailable','inconsistent')),
            operation_id uuid REFERENCES credential_operations(id),
            asset_id uuid REFERENCES assets(id),
            field text,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX credential_activity_latest ON credential_activity (credential_id, id DESC);
    """)
    op.execute("""
        GRANT SELECT, INSERT ON credentials, credential_operations, credential_activity TO nexus_app;
        GRANT UPDATE (name, username, service, description, fields, secret_version, expires_at,
                      version, updated_at, archived_at) ON credentials TO nexus_app;
        GRANT UPDATE (completed_at) ON credential_operations TO nexus_app;
        GRANT SELECT, INSERT, DELETE ON credential_assets TO nexus_app;
        GRANT USAGE ON SEQUENCE credential_activity_id_seq TO nexus_app;
    """)


def downgrade():
    op.execute(
        "DROP TABLE credential_activity, credential_operations, credential_assets, credentials"
    )
    op.execute("ALTER TABLE auth_sessions DROP COLUMN credential_access_until")
    op.execute(
        "DELETE FROM auth_rate_limits WHERE action IN ('credential_reauth', 'credential_access')"
    )
    op.execute(
        "ALTER TABLE auth_rate_limits DROP CONSTRAINT auth_rate_limits_action_check"
    )
    op.execute(
        "ALTER TABLE auth_rate_limits ADD CHECK (action IN ('login','password_change'))"
    )
