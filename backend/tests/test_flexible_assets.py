from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import text
from test_assets import PREFIX, category, register
from test_assets import client as client
from test_assets import owner as owner

pytestmark = pytest.mark.postgresql


def add_field(client, category, key, kind, **extra):
    return client.post(
        f"{PREFIX}/categories/{category['id']}/fields",
        json={
            "revision": category["definition_revision"],
            "key": key,
            "label": key.title(),
            "kind": kind,
        }
        | extra,
    )


def test_typed_fields_and_safe_retirement(client):
    computer = category(client, attribute_profile="computer")
    cases = {
        "text": ("Office", "abcde"),
        "integer": (0, True),
        "decimal": ("0.123456", 0.123456),
        "boolean": (False, 0),
        "date": ("2028-02-29", "2027-02-29"),
        "enum": ("Blue", "Red"),
    }
    rules = {"enum": {"options": ["Blue", "Green"]}, "text": {"max_length": 6}}
    for key in cases:
        response = add_field(
            client, computer, key, key, required=True, rules=rules.get(key, {})
        )
        assert response.status_code == 201, response.text
        computer = response.json()
    assert register(client, computer["id"]).status_code == 422
    values = {key: entry[0] for key, entry in cases.items()}
    cases["text"] = ("Office", "too long")
    for key, (_, invalid) in cases.items():
        assert (
            register(
                client, computer["id"], field_values=values | {key: invalid}
            ).status_code
            == 422
        )
    asset = register(
        client, computer["id"], custom_attributes={"ram_gb": 16}, field_values=values
    )
    assert asset.status_code == 201, asset.text
    asset = asset.json()
    assert asset["field_values"] == values and asset["custom_attributes"] == {
        "ram_gb": 16
    }
    assert (
        add_field(client, computer, "extra", "text", required=True).status_code == 409
    )
    choice = next(field for field in computer["fields"] if field["key"] == "enum")
    path = f"{PREFIX}/categories/{computer['id']}/fields/{choice['id']}"
    change = {
        "revision": computer["definition_revision"],
        "label": "Colour",
        "rules": {"options": ["Green"]},
    }
    assert client.patch(path, json=change).status_code == 409
    change["rules"]["options"].append("Blue")
    assert client.patch(path, json=change | {"kind": "text"}).status_code == 422
    assert client.patch(path, json=change | {"retired": True}).status_code == 200
    assert client.patch(path, json=change).status_code == 409
    values.pop("enum")
    result = client.patch(
        f"{PREFIX}/assets/{asset['id']}",
        json={"version": asset["version"], "field_values": values},
    )
    assert result.json()["field_values"]["enum"] == "Blue"
    assert (
        client.post(
            f"{PREFIX}/assets/export", json={"format": "csv", "scope": "active"}
        ).status_code
        == 422
    )


def test_stale_import_and_required_fields(client):
    computer = category(client)
    source = b"Asset Code,Asset Name,Category\nWIN-101,Workstation,Laptop\n"
    uploaded = client.post(
        f"{PREFIX}/imports?filename=baseline.csv",
        content=source,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert uploaded.status_code == 201, uploaded.text
    path = f"{PREFIX}/imports/{uploaded.json()['id']}"
    preview = {
        "worksheet": uploaded.json()["sheets"][0]["name"],
        "header_row": 1,
        "mapping": {"1": "asset_code", "2": "name", "3": "category_id"},
    }
    prepared = client.post(path + "/preview", json=preview)
    assert prepared.json()["counts"]["new"] == 1
    assert (
        add_field(client, computer, "colour", "text", required=True).status_code == 201
    )
    executed = client.post(
        path + "/execute",
        json={"preview_token": prepared.json()["preview_token"], "mode": "strict"},
    )
    assert (
        executed.status_code == 409
        and executed.json()["detail"]["code"] == "stale_preview"
    )
    prepared = client.post(path + "/preview", json=preview)
    assert prepared.json()["counts"]["invalid"] == 1
    assert client.get(f"{PREFIX}/assets?q=WIN-101").json()["total"] == 0


def stock_pair(client):
    kind = category(client, "Synthetic stock", tracking_mode="quantity")
    records = []
    for index, label in enumerate(("Receiving", "Workshop")):
        response = client.post(
            f"{PREFIX}/people/references/locations", json={"name": label}
        )
        assert response.status_code == 201, response.text
        options = {"stock_key": "ITEM-0001", "stock_location_id": response.json()["id"]}
        assert (
            register(
                client,
                kind["id"],
                f"STOCK-{index}",
                identifiers=[
                    {"identifier_type": "barcode", "identifier_value": "00012"}
                ],
                **options,
            ).status_code
            == 422
        )
        created = register(client, kind["id"], f"STOCK-{index}", **options)
        assert created.status_code == 201, created.text
        records.append(created.json())
    return records


def test_stock_transfers_retries_and_rollback(client, owner):
    source, target = stock_pair(client)
    path = f"{PREFIX}/assets/{source['id']}"
    movements = path + "/movements"
    request = {
        "operation_id": str(uuid4()),
        "version": source["version"],
        "kind": "addition",
        "amount": 10,
        "reason": "Initial count",
    }
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: client.post(movements, json=request), range(2))
        )
    assert [response.status_code for response in results] == [201, 201]
    assert results[0].json() == results[1].json()
    assert client.post(movements, json=request | {"amount": 12}).status_code == 409
    record = client.get(path).json()
    transfer = {
        "operation_id": str(uuid4()),
        "version": record["version"],
        "kind": "transfer",
        "amount": 7,
        "reason": "Workshop refill",
        "destination_id": target["id"],
        "destination_version": target["version"],
    }
    assert client.post(movements, json=transfer | {"amount": 11}).status_code == 409
    assert (
        client.post(path + "/archive", json={"version": record["version"]}).status_code
        == 409
    )
    with owner.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE asset_activity ADD CONSTRAINT no_movement_activity CHECK (NOT (metadata->'fields' ? 'stock_quantity')) NOT VALID"
            )
        )
    try:
        assert client.post(movements, json=transfer).status_code == 503
        assert client.get(path).json()["stock_quantity"] == 10
        assert (
            client.get(f"{PREFIX}/assets/{target['id']}").json()["stock_quantity"] == 0
        )
    finally:
        with owner.begin() as connection:
            connection.execute(
                text("ALTER TABLE asset_activity DROP CONSTRAINT no_movement_activity")
            )
    moved = client.post(movements, json=transfer)
    assert moved.status_code == 201, moved.text
    assert moved.json()["balance"] == 3 and moved.json()["destination_balance"] == 7
    assert client.get(movements).json()["total"] == 2
    assert (
        client.get(f"{PREFIX}/assets/{target['id']}/movements").json()["items"][0]["id"]
        == moved.json()["id"]
    )
    with owner.connect() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT has_table_privilege('nexus_app', 'asset_stock_movements', 'UPDATE,DELETE')"
                )
            ).scalar_one()
            is False
        )
