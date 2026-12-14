import os

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine, text

from app.config import Settings, load_settings
from app.main import create_app


def test_liveness_does_not_depend_on_db() -> None:
    with TestClient(
        create_app(Settings(db_password=SecretStr("synthetic"), db_port=1))
    ) as client:
        live = client.get("/health/live")
        ready = client.get("/health/ready")

    assert live.status_code == 200
    assert live.json() == {"status": "ok"}
    assert ready.status_code == 503
    assert ready.headers["Cache-Control"] == "no-store"
    assert ready.json() == {"status": "unavailable"}


@pytest.mark.parametrize(
    "origin",
    [
        "http://example.test",
        "https://example.test/",
        "https://someone@example.test",
        "https://example.test?x=1",
        "https://example.test:invalid",
    ],
)
def test_invalid_origin(origin: str) -> None:
    with pytest.raises(ValidationError):
        Settings(db_password=SecretStr("synthetic"), origin=origin)


def test_redacts_database_password() -> None:
    password = "synthetic?@+password"
    settings = Settings(
        db_password=SecretStr(password), origin="https://nexus.example.test"
    )
    assert settings.database_url.password == password
    assert password not in str(settings.database_url)
    assert password not in repr(settings)


@pytest.mark.postgresql
def test_ready_with_current_schema_and_restricted_runtime() -> None:
    if os.environ.get("NEXUS_TEST_POSTGRES") != "1":
        pytest.skip(
            "Set NEXUS_TEST_POSTGRES=1 with a migrated PostgreSQL test database"
        )

    settings = load_settings()
    assert settings.db_user == "nexus_app"
    with TestClient(create_app(settings)) as client:
        ready = client.get("/health/ready")

    assert ready.status_code == 200
    assert ready.json() == {"status": "ok"}
    db = create_engine(settings.database_url, hide_parameters=True)
    try:
        with db.connect() as connection:
            permissions = connection.execute(
                text(
                    """
                    SELECT
                        has_schema_privilege(current_user, 'public', 'CREATE'),
                        has_table_privilege(current_user, 'alembic_version', 'UPDATE'),
                        has_database_privilege(current_user, current_database(), 'TEMP')
                    """
                )
            ).one()
            assert tuple(permissions) == (False, False, False)
            assert (
                connection.execute(text("SHOW server_version_num"))
                .scalar_one()
                .startswith("18")
            )
    finally:
        db.dispose()
