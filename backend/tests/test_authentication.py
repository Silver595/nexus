import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from app.admin import bootstrap, recover
from app.auth import store as auth_store
from app.config import Settings, load_settings
from app.main import create_app

ORIGIN = "http://127.0.0.1:5173"
AUTH = "/api/v1/auth"
USERNAME = "auth-test"
PASSWORD = "nexus synthetic password one"
REPLACEMENT = "nexus synthetic password two"
ORIGIN_HEADER = {"Origin": ORIGIN}
pytestmark = pytest.mark.postgresql


@pytest.fixture(scope="module")
def owner():
    if os.getenv("NEXUS_TEST_POSTGRES") != "1":
        pytest.skip("Run against an isolated migrated PostgreSQL database")
    owner_password = os.getenv("NEXUS_DB_MIGRATOR_PASSWORD")
    assert owner_password, "Set the disposable database migrator password"
    settings = load_settings().model_copy(
        update={"db_user": "nexus_migrator", "db_password": SecretStr(owner_password)}
    )
    engine = create_engine(settings.database_url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            for table in (
                "auth_users",
                "auth_sessions",
                "auth_events",
                "auth_rate_limits",
            ):
                assert not connection.execute(
                    text(f"SELECT EXISTS (SELECT 1 FROM {table})")
                ).scalar_one(), (
                    "Authentication checks require an empty isolated test database"
                )
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(autouse=True)
def reset_auth(owner):
    yield
    with owner.begin() as connection:
        connection.execute(
            text("TRUNCATE auth_events, auth_sessions, auth_rate_limits")
        )
        connection.execute(text("DELETE FROM auth_users"))


@pytest.fixture
def client(owner):
    bootstrap(owner, USERNAME, PASSWORD)
    with TestClient(
        create_app(load_settings().model_copy(update={"origin": ORIGIN}))
    ) as http:
        yield http


def login(client, username=USERNAME, password=PASSWORD):
    return client.post(
        f"{AUTH}/login",
        headers=ORIGIN_HEADER,
        json={"username": username, "password": password},
    )


def csrf(response):
    return {**ORIGIN_HEADER, "X-CSRF-Token": response.json()["csrf_token"]}


def test_concurrent_bootstrap(owner):
    def attempt():
        try:
            bootstrap(owner, f" {USERNAME.upper()} ", PASSWORD)
        except ValueError as error:
            return str(error)
        return "created"

    with ThreadPoolExecutor(2) as executor:
        assert sorted(executor.map(lambda _: attempt(), range(2))) == [
            "An administrator already exists.",
            "created",
        ]
    with owner.connect() as connection:
        row = connection.execute(
            text("SELECT username, password_hash FROM auth_users")
        ).one()
        assert row.username == USERNAME
        assert row.password_hash.startswith("$argon2id$v=19$m=65536,t=3,p=1$")
        assert PASSWORD not in row.password_hash


def test_login_protected_routes_and_rotation(client, owner):
    assert client.get(f"{AUTH}/me").status_code == 401
    assert client.get(f"{AUTH}/events").status_code == 401
    assert (
        client.get(
            f"{AUTH}/me", headers={"Cookie": "nexus_session=invalid"}
        ).status_code
        == 401
    )

    first = login(client, USERNAME.upper())
    assert first.status_code == 200
    assert first.headers["cache-control"] == "no-store"
    assert first.json().keys() == {"username", "csrf_token", "expires_at"}
    original_token = first.cookies["nexus_session"]
    cookie = first.headers["set-cookie"]
    assert all(
        attribute in cookie
        for attribute in ("HttpOnly", "SameSite=strict", "Path=/api/v1")
    )
    assert "Domain=" not in cookie and "Secure" not in cookie

    second = login(client)
    assert second.status_code == 200
    assert second.cookies["nexus_session"] != original_token
    assert client.get(f"{AUTH}/me").json() == second.json()
    assert client.get(f"{AUTH}/events").status_code == 200
    with TestClient(create_app(load_settings())) as observer:
        assert (
            observer.get(
                f"{AUTH}/me", headers={"Cookie": f"nexus_session={original_token}"}
            ).status_code
            == 401
        )
    with owner.connect() as connection:
        assert connection.execute(
            text("SELECT bool_and(octet_length(token_hash) = 32) FROM auth_sessions")
        ).scalar_one()


def test_generic_failures_and_payload_protection(client, owner):
    wrong = login(client, password="incorrect")
    unknown = login(client, username="unknown")
    with owner.begin() as connection:
        connection.execute(text("UPDATE auth_users SET is_active = false"))
    disabled = login(client)
    assert all(r.status_code == 401 for r in (wrong, unknown, disabled))
    assert wrong.json() == unknown.json() == disabled.json()
    body = {"username": USERNAME, "password": PASSWORD}
    invalid = client.post(
        f"{AUTH}/login", headers=ORIGIN_HEADER, json={**body, "unexpected": PASSWORD}
    )
    assert invalid.status_code == 422 and PASSWORD not in invalid.text
    assert (
        client.post(
            f"{AUTH}/login", headers=ORIGIN_HEADER, content='{"password":"' + "x" * 4100
        ).status_code
        == 413
    )
    assert (
        client.post(f"{AUTH}/login", headers=ORIGIN_HEADER, data=body).status_code
        == 415
    )
    assert client.post(f"{AUTH}/login", json=body).status_code == 403
    assert (
        client.post(
            f"{AUTH}/login", headers={"Origin": "https://other.test"}, json=body
        ).status_code
        == 403
    )


def test_persistent_rate_limit(client, monkeypatch):
    minute = 0

    def fixed_time(statement):
        if "INSERT INTO auth_rate_limits" not in statement:
            return text(statement)
        # Keep the real PostgreSQL counter and advance only its test clock.
        return text(
            statement.replace("statement_timestamp()", "CAST(:test_now AS timestamptz)")
        ).bindparams(test_now=f"2030-01-01 12:{minute:02d}:00+00")

    monkeypatch.setattr(auth_store, "text", fixed_time)
    for _ in range(12):
        assert login(client, password="incorrect").status_code == 401
    with TestClient(
        create_app(load_settings().model_copy(update={"origin": ORIGIN}))
    ) as restarted:
        limited = login(restarted)
        assert limited.status_code == 429
        assert limited.headers["retry-after"] == "60"
        minute += 1
        assert login(restarted).status_code == 200


def test_expiry_and_disabled_session(client, owner):
    assert login(client).status_code == 200
    with owner.begin() as connection:
        connection.execute(
            text("""
            UPDATE auth_sessions SET created_at = now() - interval '2 hours',
            expires_at = now() - interval '1 hour'
        """)
        )
    assert client.get(f"{AUTH}/me").status_code == 401
    assert login(client).status_code == 200
    with owner.begin() as connection:
        connection.execute(text("UPDATE auth_users SET is_active = false"))
    assert client.get(f"{AUTH}/me").status_code == 401


def test_csrf_and_concurrent_logout(client, owner):
    signed_in = login(client)
    assert client.post(f"{AUTH}/logout", headers=ORIGIN_HEADER).status_code == 403
    assert (
        client.post(
            f"{AUTH}/logout", headers={**ORIGIN_HEADER, "X-CSRF-Token": "x" * 43}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{AUTH}/logout",
            headers={**csrf(signed_in), "Origin": "https://other.test"},
        ).status_code
        == 403
    )
    headers = {
        **csrf(signed_in),
        "Cookie": f"nexus_session={signed_in.cookies['nexus_session']}",
    }
    with ThreadPoolExecutor(2) as executor:
        statuses = executor.map(
            lambda _: client.post(f"{AUTH}/logout", headers=headers).status_code,
            range(2),
        )
        assert sorted(statuses) == [204, 401]
    assert client.get(f"{AUTH}/me", headers=headers).status_code == 401
    with owner.connect() as connection:
        assert (
            connection.execute(
                text("SELECT count(*) FROM auth_events WHERE event_type = 'logout'")
            ).scalar_one()
            == 1
        )


def test_change_password_recovery_and_events(client, owner):
    with TestClient(
        create_app(load_settings().model_copy(update={"origin": ORIGIN}))
    ) as other:
        assert login(other).status_code == 200
        signed_in = login(client)
        result = client.post(
            f"{AUTH}/change-password",
            headers=csrf(signed_in),
            json={"current_password": "incorrect", "new_password": REPLACEMENT},
        )
        assert result.status_code == 400
        result = client.post(
            f"{AUTH}/change-password",
            headers=csrf(signed_in),
            json={"current_password": PASSWORD, "new_password": REPLACEMENT},
        )
        assert result.status_code == 204 and "Max-Age=0" in result.headers["set-cookie"]
        assert other.get(f"{AUTH}/me").status_code == 401
        assert login(other).status_code == 401
        assert login(other, password=REPLACEMENT).status_code == 200
        recover(owner, USERNAME.upper(), PASSWORD)
        assert other.get(f"{AUTH}/me").status_code == 401
        assert login(client, password=REPLACEMENT).status_code == 401
        assert login(client).status_code == 200
    events = client.get(f"{AUTH}/events").json()
    assert ("password_recovery", "success") in {
        (e["event_type"], e["outcome"]) for e in events
    }
    assert ("password_change", "failure") in {
        (e["event_type"], e["outcome"]) for e in events
    }
    assert all(e.keys() == {"event_type", "outcome", "occurred_at"} for e in events)


def test_https_cookie(client):
    settings = load_settings().model_copy(update={"origin": "https://example.test"})
    with TestClient(create_app(settings), base_url=settings.origin) as https:
        response = https.post(
            f"{AUTH}/login",
            headers={"Origin": settings.origin},
            json={"username": USERNAME, "password": PASSWORD},
        )
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Secure-nexus_session=") and "; Secure" in cookie


def test_concurrent_password_change_cannot_keep_an_old_session(client):
    with TestClient(
        create_app(load_settings().model_copy(update={"origin": ORIGIN}))
    ) as other:
        sessions = [(client, login(client)), (other, login(other))]

        def change(pair):
            browser, signed_in = pair
            return browser.post(
                f"{AUTH}/change-password",
                headers=csrf(signed_in),
                json={"current_password": PASSWORD, "new_password": REPLACEMENT},
            ).status_code

        with ThreadPoolExecutor(2) as executor:
            assert sorted(executor.map(change, sessions)) == [204, 401]
        assert other.get(f"{AUTH}/me").status_code == 401
        assert login(other, password=REPLACEMENT).status_code == 200


def test_unavailable_database_does_not_expose_input():
    settings = Settings(origin=ORIGIN, db_password=SecretStr("fixture"), db_port=1)
    with TestClient(create_app(settings)) as offline:
        response = login(offline)
        assert response.status_code == 503
        assert response.json() == {"detail": "Service unavailable."}
        assert response.headers["cache-control"] == "no-store"
        assert offline.get("/health/live").status_code == 200
