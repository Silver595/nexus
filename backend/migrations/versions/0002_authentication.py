"""Add the administrator and server-side authentication tables."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE auth_users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            username text NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9][a-z0-9_.-]{2,63}$'),
            password_hash text NOT NULL CHECK (left(password_hash, 10) = '$argon2id$'),
            is_active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            password_changed_at timestamptz NOT NULL DEFAULT statement_timestamp()
        )
    """)
    op.execute("CREATE UNIQUE INDEX auth_single_administrator ON auth_users ((true))")
    op.execute("""
        CREATE TABLE auth_sessions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES auth_users (id),
            token_hash bytea NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),
            csrf_token text NOT NULL CHECK (length(csrf_token) = 43),
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
            revoked_at timestamptz
        )
    """)
    op.execute(
        "CREATE INDEX auth_active_sessions_by_user ON auth_sessions (user_id) WHERE revoked_at IS NULL"
    )
    op.execute("""
        CREATE TABLE auth_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            user_id uuid REFERENCES auth_users (id),
            event_type text NOT NULL CHECK (
                event_type IN ('bootstrap', 'login', 'logout', 'password_change', 'password_recovery')
            ),
            occurred_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            outcome text NOT NULL CHECK (outcome IN ('success', 'failure'))
        )
    """)
    op.execute("""
        CREATE TABLE auth_rate_limits (
            action text PRIMARY KEY CHECK (action IN ('login', 'password_change')),
            window_start timestamptz NOT NULL,
            attempts integer NOT NULL CHECK (attempts > 0)
        )
    """)
    op.execute("GRANT SELECT ON auth_users TO nexus_app")
    op.execute(
        "GRANT UPDATE (password_hash, updated_at, password_changed_at) ON auth_users TO nexus_app"
    )
    op.execute("GRANT SELECT, INSERT ON auth_sessions TO nexus_app")
    op.execute("GRANT UPDATE (revoked_at) ON auth_sessions TO nexus_app")
    op.execute("GRANT SELECT, INSERT ON auth_events TO nexus_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON auth_rate_limits TO nexus_app")


def downgrade() -> None:
    op.execute("DROP TABLE auth_rate_limits, auth_events, auth_sessions, auth_users")
