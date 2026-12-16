import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from test_assets import ACCOUNT, category, register
from test_assets import client as client
from test_assets import owner as owner

from app.credentials import store

pytestmark = [
    pytest.mark.postgresql,
    pytest.mark.skipif(
        os.getenv("NEXUS_TEST_VAULT") != "1", reason="Requires isolated TLS OpenBao"
    ),
]
PATH = "/api/v1/credentials"
CANARY = "synthetic-only-v03-canary-+484df"


def create(client, values=None, **extras):
    payload = {
        "operation_id": str(uuid4()),
        "name": "Synthetic SSH access",
        "credential_type": "ssh",
        "values": values
        or {"password": CANARY, "passphrase": "synthetic-different-field"},
    } | extras
    result = client.post(PATH, json=payload)
    assert result.status_code == 201, result.text
    return result.json(), payload


def authenticate(client, password=ACCOUNT["password"]):
    return client.post(f"{PATH}/reauthenticate", json={"password": password})


def field(client, id, name="password", purpose="reveal", **kwargs):
    return client.post(
        f"{PATH}/{id}/access", json={"field": name, "purpose": purpose}, **kwargs
    )


def change(client, first, value, operation=None):
    return client.post(
        f"{PATH}/{first['id']}/replace",
        json={
            "version": first["version"],
            "values": {"password": value},
            "operation_id": operation or str(uuid4()),
        },
    )


def test_credential_security_lifecycle_and_redacted_exports(client, owner):
    category_id = category(client)["id"]
    asset = register(client, category_id).json()
    credential, original = create(client, asset_id=asset["id"])
    id = credential["id"]

    assert client.post(PATH, json=original).json()["secret_version"] == 1
    assert field(client, id).json()["detail"]["code"] == "reauth_required"
    assert field(client, id, headers={"X-CSRF-Token": ""}).status_code == 403
    assert (
        field(client, id, headers={"Origin": "https://elsewhere.example"}).status_code
        == 403
    )
    assert authenticate(client, "synthetic incorrect password").status_code == 403
    assert authenticate(client).status_code == 204

    exposed = field(client, id)
    assert exposed.json() == {"value": CANARY}
    assert exposed.headers["Cache-Control"] == "no-store"
    assert "synthetic-different-field" not in exposed.text
    assert field(client, id, "token").status_code == 404
    assert field(client, id, purpose="copy").json() == {"value": CANARY}
    for route in (
        PATH,
        f"{PATH}/{id}",
        f"{PATH}/{id}/activity",
        f"{PATH}?asset_id={asset['id']}",
    ):
        result = client.get(route)
        assert result.status_code == 200
        assert (
            CANARY not in result.text and "synthetic-different-field" not in result.text
        )
    assert client.get(f"{PATH}/{id}/assets").json()["items"][0]["id"] == asset["id"]
    assert (
        client.get(f"{PATH}?q=synthetic&credential_type=ssh&sort=name").json()["total"]
        == 1
    )
    assert (
        client.post(
            "/api/v1/assets/export", json={"format": "csv", "scope": "active"}
        ).content.find(CANARY.encode())
        == -1
    )

    op = str(uuid4())
    assert (
        change(client, credential, "replacement-v03", op).json()["secret_version"] == 2
    )
    latest = change(client, credential, "replacement-v03", op).json()
    assert latest["secret_version"] == 2
    assert field(client, id).json() == {"value": "replacement-v03"}
    assert field(client, id, "passphrase").json() == {
        "value": "synthetic-different-field"
    }
    edited = client.patch(
        f"{PATH}/{id}",
        json={
            "version": latest["version"],
            "name": "Renamed",
            "expires_at": "2030-02-01",
        },
    ).json()
    assert edited["name"] == "Renamed"
    detached = client.post(
        f"{PATH}/{id}/assets/{asset['id']}",
        json={"version": edited["version"], "linked": False},
    ).json()
    linked = client.post(
        f"{PATH}/{id}/assets/{asset['id']}",
        json={"version": detached["version"], "linked": True},
    ).json()
    assert (
        client.post(
            "/api/v1/assets/" + asset["id"] + "/archive",
            json={"version": asset["version"]},
        ).status_code
        == 200
    )
    archived = client.post(
        f"{PATH}/{id}/archive", json={"version": linked["version"]}
    ).json()
    assert client.get(f"{PATH}?state=archived").json()["total"] == 1
    assert field(client, id).status_code == 409
    restored = client.post(
        f"{PATH}/{id}/restore", json={"version": archived["version"]}
    ).json()
    assert restored["secret_version"] == 2
    assert len(client.get(f"{PATH}/{id}/assets").json()["items"]) == 1
    history = client.get(f"{PATH}/{id}/activity").json()["items"]
    assert {
        "reveal",
        "clipboard_access",
        "created",
        "replaced",
        "edited",
        "linked",
        "unlinked",
        "archived",
        "restored",
    } <= {item["event_type"] for item in history}
    with owner.begin() as db:
        for table in ("credentials", "credential_activity", "credential_operations"):
            assert not db.execute(
                text(
                    f"SELECT EXISTS (SELECT FROM {table} t WHERE to_json(t)::text LIKE :value)"
                ),
                {"value": "%replacement-v03%"},
            ).scalar_one()
        db.execute(
            text(
                "UPDATE auth_sessions SET credential_access_until=now()-interval '10 seconds'"
            )
        )
    assert field(client, id).json()["detail"]["code"] == "reauth_required"
    with owner.begin() as db:
        db.execute(text("UPDATE auth_sessions SET revoked_at=now()"))
    assert field(client, id).status_code == 401


def test_cross_system_recovery_and_concurrent_updates(client, monkeypatch):
    original_event = store.event

    def interrupted(*args, **kwargs):
        if args[3] == "created":
            raise SQLAlchemyError("synthetic interruption after vault CAS")
        return original_event(*args, **kwargs)

    op = str(uuid4())
    with monkeypatch.context() as fix:
        fix.setattr(store, "event", interrupted)
        outcome = client.post(
            PATH,
            json={
                "operation_id": op,
                "name": "Crash-safe",
                "credential_type": "custom",
                "values": {"secret_1": CANARY},
            },
        )
        assert outcome.status_code == 503 and CANARY not in outcome.text
    pending = client.get(f"{PATH}/{op}").json()
    assert pending["secret_version"] == 0 and pending["pending_operation"] == op
    item = client.post(f"{PATH}/{op}/reconcile").json()
    assert item["secret_version"] == 1 and item["pending_operation"] is None

    assert authenticate(client).status_code == 204

    def unavailable_audit(*args, **kwargs):
        if args[3] == "reveal":
            raise SQLAlchemyError("synthetic credential audit outage")
        return original_event(*args, **kwargs)

    with monkeypatch.context() as fix:
        fix.setattr(store, "event", unavailable_audit)
        result = field(client, op, "secret_1")
        assert result.status_code == 503 and CANARY not in result.text
    with ThreadPoolExecutor(2) as executor:

        def replace(index):
            return client.post(
                f"{PATH}/{op}/replace",
                json={
                    "version": item["version"],
                    "operation_id": str(uuid4()),
                    "values": {"secret_1": f"synthetic-update-{index}"},
                },
            ).status_code

        assert sorted(executor.map(replace, range(2))) == [200, 409]
    assert client.get(f"{PATH}/{op}").json()["secret_version"] == 2


def test_authorization_rate_limits_and_vault_policy(client, owner):
    from app.credentials.vault import VaultError

    credential, _ = create(client)
    id = credential["id"]
    for _ in range(5):
        assert authenticate(client, "synthetic wrong").status_code == 403
    assert authenticate(client).status_code == 429
    assert field(client, id).status_code == 403
    with owner.begin() as db:
        db.execute(
            text("DELETE FROM auth_rate_limits WHERE action='credential_reauth'")
        )
    assert authenticate(client).status_code == 204
    for _ in range(19):
        assert field(client, id).status_code == 200
    assert field(client, id).status_code == 429
    assert not client.get(f"{PATH}?q=synthetic-only-v03-canary").json()["items"]
    vault = client.app.state.vault
    for method, path in (
        ("GET", "secret/data/unrelated"),
        ("DELETE", f"nexus/metadata/credentials/{id}"),
        ("POST", "sys/seal"),
    ):
        with pytest.raises(VaultError) as failure:
            vault.request(method, path)
        assert failure.value.status == 403
    with owner.begin() as db:
        db.execute(
            text(
                "UPDATE auth_sessions SET created_at=now()-interval '2 minutes', expires_at=now()-interval '1 minute'"
            )
        )
    assert field(client, id).status_code == 401
    client.cookies.clear()
    assert client.get(PATH).status_code == 401
    assert field(client, id).status_code == 401


def test_malicious_input_and_orphan_diagnostic(client):
    base = {
        "operation_id": str(uuid4()),
        "name": "Synthetic",
        "credential_type": "api",
        "values": {"token": CANARY},
    }
    for part in (
        {"service": "https://someone:password@example.test/"},
        {"service": "https://example.test/?token=secret"},
        {"values": {"password": "wrong kind"}},
        {"values": {"token": "x" * 4097}},
        {"values": {"../": "invalid"}},
    ):
        assert client.post(PATH, json=base | part).status_code == 422
    id = uuid4()
    vault = client.app.state.vault
    vault.put(id, 0, uuid4(), {"token": CANARY})
    report = client.post(f"{PATH}/vault/check").json()
    assert report["orphaned"] >= 1
    assert CANARY not in repr(report)
