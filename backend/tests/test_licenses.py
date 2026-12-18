import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from test_assets import ACCOUNT, category, register
from test_assets import client as client
from test_assets import owner as owner

from app.config import load_settings
from app.credentials.vault import VaultError

pytestmark = pytest.mark.postgresql
PATH = "/api/v1/licenses"
ORIGIN = "http://127.0.0.1:5173"


def create_product(client):
    response = client.post(
        f"{PATH}/products", json={"publisher": "Synthetic", "name": "Drawing"}
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_license(client, product, **fields):
    response = client.post(
        f"{PATH}/entitlements",
        json={
            "product_id": product["id"],
            "reference": "DRAW-001",
            "license_type": "subscription",
            "allocation_model": "user",
            "quantity": 1,
            "amount": "123.456789",
            "currency": "USD",
        }
        | fields,
    )
    assert response.status_code == 201, response.text
    return response.json()


def person(client, code):
    response = client.post(
        "/api/v1/people", json={"person_code": code, "full_name": f"Test {code}"}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def assign(client, path, version, assignee):
    return client.post(
        f"{path}/allocations", json={"assignee_id": assignee, "version": version}
    )


def test_license_lifecycle_and_history(client, owner):
    product = create_product(client)
    assert (
        client.post(
            f"{PATH}/products", json={"publisher": "SYNTHETIC", "name": "drawing"}
        ).status_code
        == 409
    )
    wrong_credential, credential = uuid4(), uuid4()
    with owner.begin() as connection:
        connection.execute(
            text("""
            INSERT INTO credentials (id, name, credential_type, fields)
            VALUES (:wrong, 'Synthetic account', 'account', ARRAY['password']),
                   (:right, 'Synthetic license', 'license', ARRAY['license_key'])
        """),
            {"wrong": wrong_credential, "right": credential},
        )
    item = create_license(
        client, product, credential_id=str(credential), vendor="Catalog supplier"
    )
    path = f"{PATH}/entitlements/{item['id']}"
    assert item["amount"] == "123.456789"
    assert item["available"] == 1
    assert client.get(path).json()["credential_id"] == str(credential)
    assert client.get(f"{PATH}/entitlements?q=DRAW-001").json()["total"] == 1
    assert client.get(f"{PATH}/entitlements?q=synthetic").json()["total"] == 1
    outside_page = client.get(f"{PATH}/entitlements?q=catalog+supplier&offset=1").json()
    assert outside_page["total"] == 1 and outside_page["items"] == []
    assert (
        client.post(
            path + "/archive",
            json={"version": item["version"]},
            headers={"Origin": "https://invalid.example"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            path + "/archive",
            json={"version": item["version"]},
            headers={"X-CSRF-Token": "wrong"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            path,
            json={
                "product_id": product["id"],
                "reference": item["reference"],
                "license_type": "subscription",
                "allocation_model": "user",
                "version": item["version"],
                "credential_id": str(wrong_credential),
            },
        ).status_code
        == 422
    )
    rejected_secret = "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"
    rejected = client.post(
        f"{PATH}/entitlements",
        json={
            "product_id": product["id"],
            "reference": "SECRET-CHECK",
            "license_type": "perpetual",
            "allocation_model": "device",
            "license_key": rejected_secret,
        },
    )
    assert rejected.status_code == 422 and rejected_secret not in rejected.text

    first, second, third = (person(client, code) for code in ("ONE", "TWO", "THREE"))
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(
                lambda who: assign(client, path, item["version"], who), [first, second]
            )
        )
    assert sorted(response.status_code for response in results) == [201, 409]
    current = next(
        response.json() for response in results if response.status_code == 201
    )
    assert current["available"] == 0
    allocation = client.get(path + "/allocations").json()["items"][0]
    assert (
        assign(client, path, current["version"], third).json()["detail"]["code"]
        == "license_capacity"
    )
    assert (
        client.post(path + "/archive", json={"version": current["version"]}).status_code
        == 409
    )
    assert (
        client.post(
            f"{PATH}/products/{product['id']}/archive",
            json={"version": product["version"]},
        ).status_code
        == 409
    )
    change = f"{path}/allocations/{allocation['id']}/reassign"
    assert (
        client.post(
            change, json={"version": current["version"], "assignee_id": str(uuid4())}
        ).status_code
        == 422
    )
    assert client.get(path + "/allocations").json()["items"][0]["revoked_at"] is None
    reassigned = client.post(
        change, json={"version": current["version"], "assignee_id": third}
    )
    assert reassigned.status_code == 200, reassigned.text
    entries = client.get(path + "/allocations").json()["items"]
    assert entries[0]["person_id"] == third and entries[1]["revoked_at"]
    allocation_page = client.get(path + "/allocations?limit=1&offset=1").json()
    assert allocation_page["total"] == 2 and allocation_page["items"] == entries[1:]
    current = reassigned.json()
    expires = str(date.today() + timedelta(days=10))
    renewal = client.post(
        path + "/renew",
        json={
            "version": current["version"],
            "license_type": "subscription",
            "quantity": 2,
            "amount": "250.010001",
            "currency": "USD",
            "expires_on": expires,
        },
    )
    assert renewal.status_code == 200, renewal.text
    current = renewal.json()
    assert current["available"] == 1 and current["status"] == "due_soon"
    assert client.get(f"{PATH}/entitlements?status=due_soon").json()["total"] == 1
    events = client.get(path + "/history").json()["items"]
    history_page = client.get(path + "/history?limit=1&offset=1").json()
    assert history_page["total"] == len(events) and history_page["items"] == events[1:2]
    assert events[0]["action"] == "renewed"
    assert events[0]["details"]["previous"]["amount"] == "123.456789"
    assert events[0]["details"]["current"]["expires_on"] == expires
    assert "license_key" not in str(events)
    revoke = client.post(
        f"{path}/allocations/{entries[0]['id']}/revoke",
        json={"version": current["version"]},
    )
    assert revoke.status_code == 200, revoke.text
    archived = client.post(
        path + "/archive", json={"version": revoke.json()["version"]}
    )
    assert archived.status_code == 200, archived.text
    product_archived = client.post(
        f"{PATH}/products/{product['id']}/archive", json={"version": product["version"]}
    )
    assert product_archived.status_code == 200, product_archived.text
    assert (
        client.post(
            path + "/restore", json={"version": archived.json()["version"]}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{PATH}/products/{product['id']}/restore",
            json={"version": product_archived.json()["version"]},
        ).status_code
        == 200
    )
    assert (
        client.post(
            path + "/restore", json={"version": archived.json()["version"]}
        ).status_code
        == 200
    )
    second_product = client.post(
        f"{PATH}/products", json={"publisher": "Synthetic", "name": "Sketch"}
    ).json()
    alternate = create_license(client, second_product, reference="DRAW-002")
    product_page = client.get(f"{PATH}/products?limit=1&offset=1").json()
    assert product_page["total"] == 2 and [
        entry["id"] for entry in product_page["items"]
    ] == [second_product["id"]]
    license_page = client.get(f"{PATH}/entitlements?limit=1&offset=1").json()
    assert license_page["total"] == 2 and [
        entry["id"] for entry in license_page["items"]
    ] == [alternate["id"]]
    client.cookies.clear()
    assert client.get(path).status_code == 401


def test_database_capacity_and_individual_device_assignment(client, owner):
    product = create_product(client)
    item = create_license(client, product, quantity=1, allocation_model="device")
    path = f"{PATH}/entitlements/{item['id']}"
    employee = person(client, "NOT-A-DEVICE")
    assert assign(client, path, item["version"], employee).status_code == 422
    category_id = category(client)["id"]
    devices = [
        register(client, category_id, f"D-{index}").json()["id"] for index in range(2)
    ]
    with owner.connect() as connection:
        actor = connection.execute(text("SELECT id FROM auth_users")).scalar_one()
    runtime = create_engine(load_settings().database_url, hide_parameters=True)

    def insert(device):
        try:
            with runtime.begin() as connection:
                connection.execute(
                    text("""
                    INSERT INTO license_allocations (entitlement_id, allocation_model, asset_id, assigned_by)
                    VALUES (:id, 'device', :device, :actor)
                """),
                    {"id": item["id"], "device": device, "actor": actor},
                )
        except IntegrityError as error:
            return error.orig.diag.constraint_name
        return "assigned"

    try:
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(insert, devices)) == ["assigned", "license_capacity"]
    finally:
        runtime.dispose()
    assert client.get(path).json()["allocated"] == 1


def upload(client, content, filename="licenses.csv"):
    return client.post(
        f"/api/v1/imports?filename={filename}&target=licenses",
        content=content.encode(),
        headers={"Content-Type": "application/octet-stream"},
    )


def test_license_spreadsheet_preview_replay_and_export(client):
    product = create_product(client)
    upload_result = upload(
        client,
        "Entitlement reference,License key\nDRAW-SECRET,AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
    )
    assert upload_result.status_code == 422 and "AAAAA" not in upload_result.text
    assert client.get("/api/v1/imports?target=licenses").json()["total"] == 0
    header = "Entitlement reference,Publisher,Product name,License type,Allocation model,Purchased quantity,Amount,Currency,Effective date\n"
    record = (
        "DRAW-IMPORT,Synthetic,Drawing,subscription,user,2,1.123456,USD,2026-01-01\n"
    )
    result = upload(client, header + record + record)
    assert result.status_code == 201, result.text
    job = result.json()
    path = f"/api/v1/imports/{job['id']}"
    sheet = client.post(
        path + "/sheet", json={"worksheet": job["sheets"][0]["name"], "header_row": 1}
    ).json()
    config = {
        "worksheet": job["sheets"][0]["name"],
        "header_row": 1,
        "target": "licenses",
        "mapping": {
            column["position"]: column["suggestion"] for column in sheet["columns"]
        },
    }
    first = client.post(path + "/preview", json=config)
    assert first.status_code == 200, first.text
    assert first.json()["counts"]["conflict"] == 2
    ready = client.post(path + "/preview", json=config | {"skip_rows": [3]})
    assert ready.status_code == 200, ready.text
    confirm = {
        "preview_token": ready.json()["preview_token"],
        "mode": "strict",
        "approve_updates": True,
    }
    finished = client.post(path + "/execute", json=confirm)
    assert finished.status_code == 200, finished.text
    assert finished.json()["counts"]["created"] == 1
    assert client.post(path + "/execute", json=confirm).json() == finished.json()
    current = client.get(f"{PATH}/entitlements").json()["items"][0]
    assert current["product_id"] == product["id"] and current["amount"] == "1.123456"
    assert client.get(f"{PATH}/export?format=csv").status_code == 200
    export = client.get(f"{PATH}/export?format=csv").content.decode("utf-8-sig")
    assert "DRAW-IMPORT,Synthetic,Drawing" in export and "1.123456" in export
    assert "Credential" not in export and "License key" not in export
    xlsx = client.get(f"{PATH}/export?format=xlsx")
    assert xlsx.status_code == 200, xlsx.text
    book = load_workbook(BytesIO(xlsx.content), read_only=True)
    try:
        headings, values = list(book["Licenses"].values)
        assert values[headings.index("Amount")] == "1.123456"
        assert values[headings.index("Entitlement reference")] == "DRAW-IMPORT"
    finally:
        book.close()
    reupload = client.post(
        "/api/v1/imports?filename=roundtrip.xlsx&target=licenses",
        content=xlsx.content,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert reupload.status_code == 201, reupload.text
    roundtrip_path = f"/api/v1/imports/{reupload.json()['id']}"
    selection = {"worksheet": "Licenses", "header_row": 1}
    columns = client.post(roundtrip_path + "/sheet", json=selection).json()["columns"]
    roundtrip = client.post(
        roundtrip_path + "/preview",
        json=selection
        | {
            "target": "licenses",
            "mapping": {column["position"]: column["suggestion"] for column in columns},
        },
    )
    assert (
        roundtrip.status_code == 200 and roundtrip.json()["counts"]["unchanged"] == 1
    ), roundtrip.text
    update_file = upload(client, header + record.replace("1.123456", "2.654321")).json()
    update_path = f"/api/v1/imports/{update_file['id']}"
    updates = client.post(update_path + "/preview", json=config).json()
    assert updates["counts"]["update"] == 1
    catalog_edit = client.patch(
        f"{PATH}/products/{product['id']}",
        json={
            "publisher": product["publisher"],
            "name": product["name"],
            "description": "Revision after preview",
            "version": product["version"],
        },
    )
    assert catalog_edit.status_code == 200, catalog_edit.text
    assert (
        client.post(
            update_path + "/execute",
            json=confirm | {"preview_token": updates["preview_token"]},
        ).status_code
        == 409
    )
    checked = client.post(update_path + "/preview", json=config).json()
    updated = client.post(
        update_path + "/execute",
        json=confirm | {"preview_token": checked["preview_token"]},
    )
    assert updated.status_code == 200 and updated.json()["counts"]["updated"] == 1, (
        updated.text
    )
    events = client.get(f"{PATH}/entitlements/{current['id']}/history").json()["items"]
    assert (
        events[0]["action"] == "imported"
        and events[0]["details"]["current"]["amount"] == "2.654321"
    )
    earlier = upload(client, header + record.replace("2026-01-01", "2025-01-01"))
    preview_path = f"/api/v1/imports/{earlier.json()['id']}/preview"
    assert client.post(preview_path, json=config).json()["counts"]["invalid"] == 1
    assert client.get(f"{PATH}/entitlements").json()["total"] == 1


@pytest.mark.skipif(
    os.getenv("NEXUS_TEST_VAULT") != "1", reason="Requires isolated TLS OpenBao"
)
def test_vault_key_link_and_metadata_during_outage(client, monkeypatch):
    key = "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"
    credential = client.post(
        "/api/v1/credentials",
        json={
            "operation_id": str(uuid4()),
            "credential_type": "license",
            "name": "Synthetic activation",
            "values": {"license_key": key},
        },
    )
    assert credential.status_code == 201, credential.text
    credential_id = credential.json()["id"]
    item = create_license(client, create_product(client), credential_id=credential_id)
    path = f"{PATH}/entitlements/{item['id']}"
    assert key not in client.get(path).text
    assert (
        client.post(
            "/api/v1/credentials/reauthenticate", json={"password": ACCOUNT["password"]}
        ).status_code
        == 204
    )
    endpoint = f"/api/v1/credentials/{credential_id}/access"
    revealed = client.post(endpoint, json={"field": "license_key", "purpose": "reveal"})
    assert revealed.status_code == 200 and revealed.json()["value"] == key

    def unavailable(*args, **kwargs):
        raise VaultError()

    monkeypatch.setattr(client.app.state.vault, "send", unavailable)
    assert (
        client.post(
            endpoint, json={"field": "license_key", "purpose": "reveal"}
        ).status_code
        == 503
    )
    assert client.get(path).json()["credential_id"] == credential_id
    assert key not in client.get(path + "/history").text
    assert key not in client.get(f"{PATH}/export?format=csv").text


def test_related_license_allocations_by_person_and_asset(client):
    product = create_product(client)
    user_license = create_license(
        client, product, reference="USR-LIC-1", allocation_model="user", quantity=2
    )
    device_license = create_license(
        client, product, reference="DEV-LIC-1", allocation_model="device", quantity=2
    )
    person_id = person(client, "LIC-EMP-1")
    group = category(client, "License devices")
    device_id = register(client, group["id"], code="LIC-DEV-1").json()["id"]

    assert (
        assign(
            client, f"{PATH}/entitlements/{user_license['id']}", 1, person_id
        ).status_code
        == 201
    )
    assert (
        assign(
            client, f"{PATH}/entitlements/{device_license['id']}", 1, device_id
        ).status_code
        == 201
    )

    assert client.get(f"{PATH}/allocations").status_code == 422
    assert (
        client.get(
            f"{PATH}/allocations",
            params={"person_id": person_id, "asset_id": device_id},
        ).status_code
        == 422
    )
    by_person = client.get(f"{PATH}/allocations", params={"person_id": person_id})
    assert by_person.status_code == 200, by_person.text
    assert by_person.json()["total"] == 1
    assert by_person.json()["items"][0]["reference"] == "USR-LIC-1"

    by_asset = client.get(f"{PATH}/allocations", params={"asset_id": device_id})
    assert by_asset.status_code == 200, by_asset.text
    assert by_asset.json()["total"] == 1
    assert by_asset.json()["items"][0]["reference"] == "DEV-LIC-1"
    assert by_asset.json()["items"][0]["has_credential"] is False

    allocation_id = by_person.json()["items"][0]["id"]
    revoked = client.post(
        f"{PATH}/entitlements/{user_license['id']}/allocations/{allocation_id}/revoke",
        json={"version": 2},
    )
    assert revoked.status_code == 200
    assert (
        client.get(f"{PATH}/allocations", params={"person_id": person_id}).json()[
            "total"
        ]
        == 0
    )
    assert (
        client.get(
            f"{PATH}/allocations", params={"person_id": person_id, "status": "all"}
        ).json()["total"]
        == 1
    )
