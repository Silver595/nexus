from datetime import datetime
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

from sqlalchemy import Connection, Engine, RowMapping, text

SESSION_SECONDS = 8 * 60 * 60
TOKEN_LENGTH = 43


def reserve_attempt(db: Engine, action: str, limit: int) -> bool:
    # Charge an attempt before running Argon2. One row per action bounds storage.
    with db.begin() as connection:
        return (
            connection.execute(
                text("""
                INSERT INTO auth_rate_limits (action, window_start, attempts)
                VALUES (:action, date_trunc('minute', statement_timestamp()), 1)
                ON CONFLICT (action) DO UPDATE SET
                    window_start = greatest(auth_rate_limits.window_start, excluded.window_start),
                    attempts = CASE
                        WHEN auth_rate_limits.window_start < excluded.window_start THEN 1
                        ELSE auth_rate_limits.attempts + 1
                    END
                WHERE auth_rate_limits.window_start < excluded.window_start
                    OR auth_rate_limits.attempts < :limit
                RETURNING attempts
            """),
                {"action": action, "limit": limit},
            ).scalar_one_or_none()
            is not None
        )


def token_digest(token: str | None) -> bytes | None:
    if token is None or len(token) != TOKEN_LENGTH or not token.isascii():
        return None
    return sha256(token.encode("ascii")).digest()


def find_session(connection: Connection, token: str | None) -> RowMapping | None:
    digest = token_digest(token)
    if digest is None:
        return None
    return (
        connection.execute(
            text("""
            SELECT s.id, s.user_id, s.csrf_token, s.expires_at, u.username
            FROM auth_sessions s
            JOIN auth_users u ON u.id = s.user_id
            WHERE s.token_hash = :digest AND s.revoked_at IS NULL
                AND s.expires_at > statement_timestamp() AND u.is_active
        """),
            {"digest": digest},
        )
        .mappings()
        .one_or_none()
    )


def create_session(connection: Connection, user_id: UUID) -> tuple[str, str, datetime]:
    token, csrf = token_urlsafe(32), token_urlsafe(32)
    expires_at = connection.execute(
        text("""
            INSERT INTO auth_sessions (user_id, token_hash, csrf_token, expires_at)
            VALUES (:user_id, :digest, :csrf,
                    statement_timestamp() + make_interval(secs => :seconds))
            RETURNING expires_at
        """),
        {
            "user_id": user_id,
            "digest": token_digest(token),
            "csrf": csrf,
            "seconds": SESSION_SECONDS,
        },
    ).scalar_one()
    return token, csrf, expires_at


def revoke_all(connection: Connection, user_id: UUID) -> None:
    connection.execute(
        text("""
            UPDATE auth_sessions SET revoked_at = statement_timestamp()
            WHERE user_id = :user_id AND revoked_at IS NULL
        """),
        {"user_id": user_id},
    )


def update_password(connection: Connection, user_id: UUID, password_hash: str) -> None:
    connection.execute(
        text("""
            UPDATE auth_users SET password_hash = :password_hash,
                updated_at = statement_timestamp(), password_changed_at = statement_timestamp()
            WHERE id = :user_id
        """),
        {"user_id": user_id, "password_hash": password_hash},
    )
    revoke_all(connection, user_id)


def record(
    connection: Connection, event: str, outcome: str, user_id: UUID | None
) -> None:
    connection.execute(
        text("""
            INSERT INTO auth_events (user_id, event_type, outcome)
            VALUES (:user_id, :event, :outcome)
        """),
        {"user_id": user_id, "event": event, "outcome": outcome},
    )
