import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from app.admin import bootstrap
from app.config import load_settings
from app.main import create_app

pytestmark = pytest.mark.postgresql
ORIGIN = "http://127.0.0.1:5173"
ACCOUNT = {"username": "inventory-test", "password": "synthetic inventory password"}
PREFIX = "/api/v1"
TABLES = (
    "license_events",
    "license_allocations",
    "license_entitlements",
    "software_products",
    "asset_import_presets",
    "asset_stock_movements",
    "asset_category_fields",
    "allocation_batches",
    "allocations",
    "people",
    "locations",
    "designations",
    "departments",
    "credential_activity",
    "credential_operations",
    "credential_assets",
    "credentials",
    "asset_import_rows",
    "asset_imports",
    "asset_activity",
    "asset_identifiers",
    "assets",
    "procurements",
    "vendors",
    "asset_models",
    "asset_categories",
    "auth_events",
    "auth_sessions",
    "auth_users",
    "auth_rate_limits",
)


@pytest.fixture(scope="module")
def owner():
    if os.getenv("NEXUS_TEST_POSTGRES") != "1":
        pytest.skip("Run against an isolated migrated PostgreSQL database")
    password = os.environ["NEXUS_DB_MIGRATOR_PASSWORD"]
    settings = load_settings().model_copy(
        update={"db_user": "nexus_migrator", "db_password": SecretStr(password)}
    )
    engine = create_engine(settings.database_url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            for table in TABLES:
                assert not connection.execute(
                    text(f"SELECT EXISTS (SELECT FROM {table})")
                ).scalar_one(), "Use an empty isolated database"
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def client(owner):
    bootstrap(owner, **ACCOUNT)
    try:
        with TestClient(
            create_app(load_settings().model_copy(update={"origin": ORIGIN}))
        ) as browser:
            login = browser.post(
                f"{PREFIX}/auth/login", json=ACCOUNT, headers={"Origin": ORIGIN}
            )
            assert login.status_code == 200
            browser.headers.update(
                {"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}
            )
            yield browser
    finally:
        with owner.begin() as connection:
            connection.execute(text("TRUNCATE " + ", ".join(TABLES)))


def category(browser, name="Laptop", **fields):
    response = browser.post(f"{PREFIX}/categories", json={"name": name, **fields})
    assert response.status_code == 201, response.text
    return response.json()


def register(browser, category_id, code="A-001", **fields):
    return browser.post(
        f"{PREFIX}/assets",
        json={
            "category_id": category_id,
            "asset_code": code,
            "name": "Synthetic workstation",
            **fields,
        },
    )


def identifier(kind, value, slot=1):
    return {"identifier_type": kind, "identifier_value": value, "slot": slot}


def test_category_validation_and_relationships(client):
    laptop = category(client, "  Laptop \t Pro  ", attribute_profile="computer")
    assert laptop["name"] == "Laptop Pro"
    assert (
        client.post(f"{PREFIX}/categories", json={"name": "LAPTOP   pro"}).status_code
        == 409
    )
    assert client.post(f"{PREFIX}/categories", json={"name": " \t "}).status_code == 422
    assert client.get(f"{PREFIX}/categories/{uuid4()}").status_code == 404
    assert register(client, str(uuid4())).status_code == 422
    item = register(client, laptop["id"], custom_attributes={"ram_gb": 16}).json()
    updated = client.patch(
        f"{PREFIX}/categories/{laptop['id']}", json={"name": "Portable computers"}
    )
    assert updated.status_code == 200
    assert updated.json()["attribute_profile"] == "computer"
    assert (
        client.get(f"{PREFIX}/categories/{laptop['id']}").json()["name"]
        == "Portable computers"
    )
    assert client.get(f"{PREFIX}/categories").json()["total"] == 1
    assert client.delete(f"{PREFIX}/categories/{laptop['id']}").status_code == 405
    assert (
        client.get(f"{PREFIX}/assets/{item['id']}").json()["category_id"]
        == laptop["id"]
    )
    assert (
        client.patch(
            f"{PREFIX}/categories/{laptop['id']}", json={"attribute_profile": "mobile"}
        ).status_code
        == 422
    )


def test_asset_validation_registration_and_activity(client):
    laptop = category(client)
    edge = category(client, "Router")
    assert (
        client.post(
            f"{PREFIX}/assets", json={"name": "Missing required fields"}
        ).status_code
        == 422
    )
    for fields in (
        {"status": "broken"},
        {"condition": "in_use"},
        {"purchase_cost": "-0.01", "currency": "USD"},
        {"purchase_cost": "1.001", "currency": "USD"},
        {"purchase_cost": "1.00", "currency": "ABC"},
        {"purchase_cost": "1.00"},
        {"currency": "USD"},
        {"custom_attributes": {"ram_gb": "16"}},
        {"custom_attributes": {"ram_gb": True}},
        {"custom_attributes": {"ram_gb": {"nested": 16}}},
        {"custom_attributes": {"password": "synthetic-sensitive-marker"}},
        {"custom_attributes": {"operating_system": "password=synthetic"}},
        {"identifiers": [identifier("imei", "490154203237519")]},
        {"identifiers": [identifier("service_tag", "T-1")]},
        {"description": "invalid\x00text"},
    ):
        response = register(client, laptop["id"], **fields)
        assert response.status_code == 422, (
            fields,
            response.status_code,
            response.text,
        )
        assert "synthetic-sensitive-marker" not in response.text

    response = register(
        client,
        laptop["id"],
        " A-001 ",
        status="in_use",
        condition="fair",
        purchase_cost="1299.10",
        currency="usd",
        manufacturer="  Sample   Maker  ",
        description="Synthetic description kept out of activity",
        custom_attributes={"ram_gb": 16, "storage_gb": 512, "storage_type": "ssd"},
        identifiers=[identifier("serial", " 00Ab-1 "), identifier("barcode", "000145")],
    )
    assert response.status_code == 201, response.text
    item = response.json()
    assert item["version"] == 1 and item["purchase_cost"] == "1299.10"
    assert item["currency"] == "USD" and item["asset_code"] == "A-001"
    assert item["manufacturer"] == "Sample   Maker"
    assert [x["identifier_value"] for x in item["identifiers"]] == [
        "000145",
        " 00Ab-1 ",
    ]
    assert client.get(f"{PREFIX}/assets/{item['id']}").json() == item
    for code in ("A-001", "a-001"):
        assert (
            register(client, laptop["id"], code).json()["detail"]["code"]
            == "duplicate_asset_code"
        )

    path = f"{PREFIX}/assets/{item['id']}"
    assert (
        client.patch(path, json={"version": 1, "category_id": edge["id"]}).status_code
        == 422
    )
    assert client.get(path).json() == item
    edited = client.patch(
        path,
        json={
            "version": 1,
            "category_id": edge["id"],
            "name": "Lab router",
            "custom_attributes": {"port_count": 24, "management_ip": "2001:db8::1"},
            "identifiers": [identifier("barcode", "000146")],
        },
    )
    assert edited.status_code == 200, edited.text
    assert (
        edited.json()["version"] == 2
        and edited.json()["custom_attributes"]["management_ip"] == "2001:db8::1"
    )
    stale = client.patch(path, json={"version": 1, "name": "Stale"})
    assert stale.status_code == 409
    assert stale.json()["detail"]["current_version"] == 2
    history = client.get(f"{path}/activity").json()
    assert {event["action"] for event in history["items"]} == {
        "created",
        "updated",
        "identifiers_changed",
    }
    assert history["total"] == client.get(f"{PREFIX}/activity").json()["total"] == 3
    assert all(event["administrator_id"] for event in history["items"])
    assert all(
        value not in str(history)
        for value in ("Synthetic description", "000145", "000146", "2001:db8")
    )


def test_scoped_identifiers_and_two_imeis(client):
    mobile = category(client, "Mobile")
    laptop = category(client)
    imei = "490154203237518"
    secondary = "490154203237526"
    first = register(
        client,
        mobile["id"],
        "M-01",
        manufacturer="Sample Maker",
        identifiers=[
            identifier("serial", "000-S"),
            identifier("imei", imei),
            identifier("imei", secondary, 2),
        ],
    )
    assert first.status_code == 201, first.text
    assert len(first.json()["identifiers"]) == 3
    assert (
        register(
            client,
            laptop["id"],
            "L-01",
            manufacturer="Sample Maker",
            identifiers=[identifier("imei", imei, 2)],
        ).status_code
        == 409
    )
    assert (
        register(
            client,
            mobile["id"],
            "M-02",
            manufacturer="sample   MAKER",
            identifiers=[identifier("serial", " 000-s ")],
        ).status_code
        == 409
    )
    other = register(
        client,
        laptop["id"],
        "L-03",
        manufacturer="Sample Maker",
        identifiers=[identifier("serial", "000-s")],
    ).json()
    other_path = f"{PREFIX}/assets/{other['id']}"
    assert (
        client.patch(
            other_path, json={"version": 1, "category_id": mobile["id"]}
        ).status_code
        == 409
    )
    assert client.get(other_path).json() == other
    assert (
        register(
            client,
            mobile["id"],
            "M-03",
            manufacturer="Another maker",
            identifiers=[identifier("serial", "000-s")],
        ).status_code
        == 201
    )
    assert (
        client.patch(
            other_path,
            json={
                "version": 1,
                "category_id": mobile["id"],
                "manufacturer": "Another maker",
            },
        ).status_code
        == 409
    )
    moved = client.patch(
        other_path,
        json={
            "version": 1,
            "category_id": mobile["id"],
            "manufacturer": "Another maker",
            "identifiers": [identifier("serial", "000-other")],
        },
    )
    assert moved.status_code == 200, moved.text
    for code in ("L-04", "L-05"):
        assert (
            register(
                client,
                laptop["id"],
                code,
                identifiers=[identifier("serial", "000-unknown")],
            ).status_code
            == 201
        )
    assert (
        register(
            client,
            mobile["id"],
            "M-04",
            manufacturer="Sample Maker",
            identifiers=[identifier("service_tag", " Tag-A ")],
        ).status_code
        == 201
    )
    assert (
        register(
            client,
            laptop["id"],
            "L-06",
            manufacturer="sample maker",
            identifiers=[identifier("service_tag", "tag-a")],
        ).status_code
        == 409
    )


def test_archive_restore_and_all_listing(client):
    cat = category(client)
    item = register(
        client,
        cat["id"],
        status="in_use",
        identifiers=[identifier("barcode", "001-archived")],
    ).json()
    path = f"{PREFIX}/assets/{item['id']}"
    archived = client.post(f"{path}/archive", json={"version": 1})
    assert archived.status_code == 200
    assert archived.json()["version"] == 2 and archived.json()["archived_at"]
    assert archived.json()["status"] == "in_use"
    assert client.get(f"{PREFIX}/assets").json()["total"] == 0
    assert client.get(f"{PREFIX}/assets?archived=archived").json()["total"] == 1
    assert client.get(f"{PREFIX}/assets?archived=all").json()["total"] == 1
    assert client.get(path).status_code == 200
    assert register(client, cat["id"], code="a-001").status_code == 409
    assert (
        register(
            client,
            cat["id"],
            code="a-002",
            identifiers=[identifier("barcode", "001-archived")],
        ).status_code
        == 409
    )
    assert client.post(f"{path}/restore", json={"version": 1}).status_code == 409
    restored = client.post(f"{path}/restore", json={"version": 2})
    assert restored.status_code == 200
    assert restored.json()["version"] == 3 and restored.json()["archived_at"] is None
    assert (
        restored.json()["status"] == "in_use"
        and restored.json()["identifiers"] == item["identifiers"]
    )
    assert client.post(f"{path}/restore", json={"version": 3}).status_code == 409
    assert client.get(f"{path}/activity").json()["total"] == 3


def test_changed_scope_and_partial_identifier_replacement_keep_unchanged_identifier(
    client,
):
    source = category(client, "Source")
    target = category(client, "Target")
    before = register(
        client,
        source["id"],
        manufacturer="Sample",
        identifiers=[
            identifier("serial", "KEEP-0001"),
            identifier("barcode", "OLD-0001"),
        ],
    ).json()
    original_serial = next(
        row for row in before["identifiers"] if row["identifier_type"] == "serial"
    )
    edited = client.patch(
        f"{PREFIX}/assets/{before['id']}",
        json={
            "version": 1,
            "category_id": target["id"],
            "manufacturer": "Different",
            "identifiers": [
                identifier("serial", "KEEP-0001"),
                identifier("barcode", "NEW-0001"),
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    assert original_serial in edited.json()["identifiers"]
    assert (
        register(
            client,
            target["id"],
            "A-002",
            manufacturer="different",
            identifiers=[identifier("serial", "keep-0001")],
        ).status_code
        == 409
    )
    assert (
        register(
            client,
            source["id"],
            "A-003",
            manufacturer="Sample",
            identifiers=[
                identifier("serial", "KEEP-0001"),
                identifier("barcode", "OLD-0001"),
            ],
        ).status_code
        == 201
    )


def test_search_filter_and_stable_pagination(client):
    laptop = category(client)
    mobile = category(client, "Mobile")
    for idx in range(4):
        response = register(
            client,
            laptop["id"] if idx < 3 else mobile["id"],
            f"CODE-{idx:02}",
            name="Match Lab",
            status="available" if idx != 2 else "maintenance",
            condition="good" if idx != 1 else "damaged",
            manufacturer="Lab % Maker",
            model="SampleModel",
            identifiers=[
                identifier("barcode", f"match-{idx}"),
                identifier("serial", f"also-match-{idx}"),
            ],
        )
        assert response.status_code == 201, response.text
    params = {"q": "match-", "limit": 2, "sort_by": "name", "sort_dir": "asc"}
    first = client.get(f"{PREFIX}/assets", params=params).json()
    second = client.get(f"{PREFIX}/assets", params={**params, "offset": 2}).json()
    end = client.get(f"{PREFIX}/assets", params={**params, "offset": 4}).json()
    ids = [row["id"] for row in first["items"] + second["items"]]
    assert ids == sorted(set(ids)) and len(ids) == 4
    assert end["total"] == first["total"] == second["total"] == 4 and end["items"] == []
    for q in ("match lab", "code-", "samplemodel", "lab % maker", "%"):
        assert client.get(f"{PREFIX}/assets", params={"q": q}).json()["total"] == 4
    assert (
        client.get(f"{PREFIX}/assets", params={"q": "%' OR '1'='1"}).json()["total"]
        == 0
    )
    assert (
        client.get(f"{PREFIX}/assets", params={"category_id": laptop["id"]}).json()[
            "total"
        ]
        == 3
    )
    combined = {
        "category_id": laptop["id"],
        "status": "available",
        "condition": "good",
        "q": "match",
    }
    assert client.get(f"{PREFIX}/assets", params=combined).json()["total"] == 1
    for key, value in (
        ("sort_by", "name; DELETE"),
        ("sort_dir", "sideways"),
        ("limit", 201),
        ("offset", -1),
        ("status", "unavailable"),
        ("archived", "true"),
        ("extra", "no"),
    ):
        assert client.get(f"{PREFIX}/assets", params={key: value}).status_code == 422

    for code, manufacturer in (
        ("ORDER-1", None),
        ("ORDER-2", "Zulu"),
        ("ORDER-3", "Alpha"),
    ):
        assert (
            register(client, laptop["id"], code, manufacturer=manufacturer).status_code
            == 201
        )
    for direction, expected in (
        ("asc", ["ORDER-3", "ORDER-2"]),
        ("desc", ["ORDER-2", "ORDER-3"]),
    ):
        params = {
            "q": "ORDER-",
            "sort_by": "manufacturer",
            "sort_dir": direction,
            "limit": 2,
        }
        first = client.get(f"{PREFIX}/assets", params=params).json()
        second = client.get(f"{PREFIX}/assets", params={**params, "offset": 2}).json()
        assert first["total"] == second["total"] == 3
        assert [row["asset_code"] for row in first["items"]] == expected
        assert [row["asset_code"] for row in second["items"]] == ["ORDER-1"]


def test_duplicate_and_stale_writes_under_concurrency(client):
    cat = category(client)
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(
                lambda i: register(
                    client,
                    cat["id"],
                    f"DUP-{i}",
                    identifiers=[identifier("imei", "490154203237518")],
                ),
                range(2),
            )
        )
    assert sorted(response.status_code for response in responses) == [201, 409]
    assert client.get(f"{PREFIX}/assets").json()["total"] == 1
    item = next(r.json() for r in responses if r.status_code == 201)
    path = f"{PREFIX}/assets/{item['id']}"
    with ThreadPoolExecutor(2) as pool:
        edits = list(
            pool.map(
                lambda i: client.patch(path, json={"name": f"Edit {i}", "version": 1}),
                range(2),
            )
        )
    assert sorted(response.status_code for response in edits) == [200, 409]
    assert client.get(path).json()["version"] == 2
    assert client.get(f"{path}/activity").json()["total"] == 2


def test_activity_failure_rolls_back_the_asset_and_identifiers(client, owner):
    cat = category(client)
    original = register(
        client, cat["id"], identifiers=[identifier("barcode", "100-1")]
    ).json()
    path = f"{PREFIX}/assets/{original['id']}"
    with owner.begin() as connection:
        connection.execute(
            text("""
            CREATE FUNCTION test_fail_asset_activity() RETURNS trigger LANGUAGE plpgsql AS
            $$ BEGIN RAISE EXCEPTION 'synthetic internal audit failure'; END $$
        """)
        )
        connection.execute(
            text("""
            CREATE TRIGGER test_fail_asset_activity BEFORE INSERT ON asset_activity
            FOR EACH ROW EXECUTE FUNCTION test_fail_asset_activity()
        """)
        )
    try:
        failed = client.patch(
            path,
            json={
                "version": 1,
                "name": "Changed",
                "identifiers": [
                    identifier("barcode", "100-2"),
                ],
            },
        )
        assert failed.status_code == 503 and "synthetic" not in failed.text
        assert client.get(path).json() == original
        failed_new = register(
            client, cat["id"], "A-002", identifiers=[identifier("barcode", "100-2")]
        )
        assert failed_new.status_code == 503
        assert client.get(f"{PREFIX}/assets").json()["total"] == 1
        assert client.get(f"{path}/activity").json()["total"] == 1
    finally:
        with owner.begin() as connection:
            connection.execute(
                text("DROP TRIGGER test_fail_asset_activity ON asset_activity")
            )
            connection.execute(text("DROP FUNCTION test_fail_asset_activity()"))


def test_authorization_origin_csrf_and_payload_bounds(client, owner):
    cat = category(client)
    item = register(client, cat["id"]).json()
    path = f"{PREFIX}/assets/{item['id']}"
    settings = load_settings().model_copy(update={"origin": ORIGIN})
    with TestClient(create_app(settings)) as unauthenticated:
        for uri in (
            "/categories",
            "/assets",
            "/activity",
            f"/assets/{item['id']}/activity",
        ):
            assert unauthenticated.get(PREFIX + uri).status_code == 401
        assert (
            unauthenticated.patch(
                path, json={"version": 1, "name": "Blocked"}
            ).status_code
            == 401
        )
    assert (
        client.patch(
            path,
            headers={"Origin": "https://untrusted.test"},
            json={"version": 1, "name": "Blocked"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            path,
            headers={"X-CSRF-Token": "invalid"},
            json={"version": 1, "name": "Blocked"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            path, headers={"Content-Type": "application/json"}, content=b"x" * 33000
        ).status_code
        == 413
    )
    assert client.patch(path, data={"name": "Blocked"}).status_code == 415
    with owner.begin() as connection:
        connection.execute(
            text("""
            UPDATE auth_sessions SET created_at = now() - interval '2 hours',
                expires_at = now() - interval '1 hour'
        """)
        )
    assert client.patch(path, json={"version": 1, "name": "Blocked"}).status_code == 401
    login = client.post(f"{PREFIX}/auth/login", json=ACCOUNT)
    assert login.status_code == 200
    client.headers.update({"X-CSRF-Token": login.json()["csrf_token"]})
    with owner.begin() as connection:
        connection.execute(text("UPDATE auth_sessions SET revoked_at = now()"))
    assert client.post(f"{path}/archive", json={"version": 1}).status_code == 401

    offline = settings.model_copy(update={"db_port": 1})
    with TestClient(create_app(offline)) as unavailable:
        unavailable.cookies.set("nexus_session", "a" * 43)
        response = unavailable.get(f"{PREFIX}/assets")
        assert response.status_code == 503
        assert response.json() == {"detail": "Service unavailable."}
        assert unavailable.get("/health/ready").status_code == 503
        assert unavailable.get("/health/live").status_code == 200


def test_database_invariants_and_runtime_grants(client):
    settings = load_settings()
    db = create_engine(settings.database_url)
    try:
        with db.connect() as connection:
            perms = connection.execute(
                text("""
                SELECT has_table_privilege('asset_activity', 'INSERT'),
                    has_table_privilege('asset_activity', 'UPDATE'),
                    has_table_privilege('asset_activity', 'DELETE'),
                    has_table_privilege('assets', 'DELETE'),
                    has_table_privilege('asset_categories', 'DELETE'),
                    has_column_privilege('asset_categories', 'attribute_profile', 'UPDATE')
            """)
            ).one()
            assert tuple(perms) == (True, False, False, False, False, False)
    finally:
        db.dispose()
    schema = client.get(f"{PREFIX}/openapi.json").json()
    assert schema["paths"][f"{PREFIX}/assets"]["post"]["responses"]["201"]
    assert schema["paths"][f"{PREFIX}/assets/{{id}}"]["patch"]["responses"]["409"]


def test_multiple_serials_are_preserved_and_case_insensitively_unique(client):
    laptop = category(client)
    serials = [identifier("serial", "000012"), identifier("serial", "a-002", 2)]
    response = register(client, laptop["id"], identifiers=serials)
    assert response.status_code == 201
    asset = client.get(f"{PREFIX}/assets/{response.json()['id']}").json()
    assert [
        (item["slot"], item["identifier_value"]) for item in asset["identifiers"]
    ] == [
        (1, "000012"),
        (2, "a-002"),
    ]
    assert (
        client.get(f"{PREFIX}/assets").json()["items"][0]["serial_number"] == "000012"
    )
    duplicate = register(
        client,
        laptop["id"],
        "A-002",
        identifiers=[identifier("serial", "A-002"), identifier("serial", "a-002", 2)],
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "duplicate_identifier"
