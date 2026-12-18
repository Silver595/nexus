import csv
import io
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import text
from test_assets import PREFIX, category
from test_assets import client as client
from test_assets import owner as owner

pytestmark = pytest.mark.postgresql


def upload(client, name, content):
    result = client.post(
        f"{PREFIX}/imports?filename={name}",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert result.status_code == 201, result.text
    return f"{PREFIX}/imports/{result.json()['id']}"


def preview(client, path, *mappings):
    response = client.post(
        path + "/workbook-preview", json={"worksheets": list(mappings)}
    )
    assert response.status_code == 200, response.text
    return response.json()


def apply(client, path, prepared, mode="strict"):
    return client.post(
        path + "/execute",
        json={
            "preview_token": prepared["preview_token"],
            "mode": mode,
            "approve_updates": True,
        },
    )


def test_strict_import_rolls_back_earlier_batches(client, owner):
    laptop = category(client)
    source = io.StringIO()
    writer = csv.writer(source)
    writer.writerow(["Asset code", "Asset name"])
    writer.writerows((f"BATCH-{number:04}", "Device") for number in range(1001))
    path = upload(client, "batch.csv", source.getvalue().encode())
    prepared = preview(
        client,
        path,
        {
            "worksheet": "CSV",
            "header_row": 1,
            "mapping": {1: "asset_code", 2: "name"},
            "default_category": laptop["id"],
        },
    )
    assert prepared["counts"]["new"] == 1001
    with owner.begin() as connection:
        connection.execute(
            text("""
            ALTER TABLE assets ADD CONSTRAINT synthetic_import_rejection
                CHECK (asset_code <> 'BATCH-1000') NOT VALID
            """)
        )
    try:
        assert apply(client, path, prepared).status_code == 503
        with owner.connect() as connection:
            assert (
                connection.execute(text("SELECT count(*) FROM assets")).scalar_one()
                == 0
            )
            assert (
                connection.execute(
                    text("SELECT count(*) FROM asset_activity")
                ).scalar_one()
                == 0
            )
        assert client.get(path).json()["status"] == "ready"
    finally:
        with owner.begin() as connection:
            connection.execute(
                text("ALTER TABLE assets DROP CONSTRAINT synthetic_import_rejection")
            )
    assert apply(client, path, prepared).json()["counts"]["created"] == 1001
    assert apply(client, path, prepared).json()["counts"]["created"] == 1001


def test_selected_sheets_duplicate_reconciliation_and_preset(client, owner):
    laptop = category(client)
    proposed = client.post(
        f"{PREFIX}/categories/{laptop['id']}/fields",
        json={
            "revision": 1,
            "key": "rated_power",
            "kind": "decimal",
            "label": "Rated Power",
            "required": True,
        },
    )
    assert proposed.status_code == 201, proposed.text
    book = Workbook()
    original = book.active
    original.title = "Register"
    original.append(["Equipment register for review"])
    header = [
        "Asset Code",
        "Asset Name",
        "Category",
        "Asset Seriel Number",
        "Rated Power",
    ]
    original.append(header)
    original.append(["0001", "First device", "Computer inventory", "0047", "12.345678"])
    original.append(header)
    copy = book.create_sheet("Copy")
    copy.append(header)
    copy.append(
        ["0001", "First device changed", "Computer inventory", "0047", "12.345678"]
    )
    copy.append(["0002", "Second device", "Computer inventory", "0048", "18.00"])
    historical = book.create_sheet("Depreciation")
    historical.append(header)
    historical.append(["HIST-001", "Exclude", "Computer inventory", "0009", "4.0"])
    book.create_sheet("Empty")
    source = io.BytesIO()
    book.save(source)
    path = upload(client, "synthetic-register.xlsx", source.getvalue())
    definition = {
        "worksheet": "Register",
        "header_row": 2,
        "mapping": dict(
            enumerate(
                ("asset_code", "name", "category_id", "serial", "field.rated_power"), 1
            )
        ),
        "category_aliases": {"Computer inventory": laptop["id"]},
    }
    discovered = client.post(
        path + "/sheet", json={"worksheet": "Register", "header_row": 2}
    ).json()
    assert [col["suggestion"] for col in discovered["columns"]][-2:] == [
        "serial",
        "field.rated_power",
    ]
    preset = client.post(
        path + "/presets", json={"name": "Equipment register", "definition": definition}
    )
    assert preset.status_code == 201, preset.text
    preset = preset.json()
    definition |= {"preset_id": preset["id"], "preset_revision": preset["revision"]}
    other = definition | {"worksheet": "Copy", "header_row": 1}
    prepared = preview(client, path, definition, other)
    assert prepared["counts"] == {"new": 1, "conflict": 2, "skipped": 1, "total": 4}
    assert apply(client, path, prepared).status_code == 409
    conflicts = client.get(path + "/rows?category=conflict&worksheet=Copy").json()[
        "items"
    ]
    assert conflicts[0]["before"]["name"] == "First device"
    report = client.get(path + "/errors").content.decode("utf-8-sig")
    assert (
        "Register,3" in report and "Copy,2" in report and "Depreciation" not in report
    )
    prepared = preview(client, path, definition, other | {"skip_rows": [2]})
    with owner.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE assets ADD CONSTRAINT synthetic_import_rejection CHECK (asset_code <> '0002') NOT VALID"
            )
        )
    try:
        assert apply(client, path, prepared).status_code == 503
        assert client.get(f"{PREFIX}/assets").json()["total"] == 0
    finally:
        with owner.begin() as connection:
            connection.execute(
                text("ALTER TABLE assets DROP CONSTRAINT synthetic_import_rejection")
            )
    completed = apply(client, path, prepared)
    assert completed.status_code == 200, completed.text
    assert completed.json()["counts"]["created"] == 2
    assert apply(client, path, prepared).json()["counts"] == completed.json()["counts"]
    assert client.get(f"{PREFIX}/assets?q=HIST-001").json()["total"] == 0
    detail = client.get(f"{PREFIX}/assets?q=0001").json()["items"][0]
    asset = client.get(f"{PREFIX}/assets/{detail['id']}").json()
    assert asset["field_values"]["rated_power"] == "12.345678"
    assert asset["identifiers"][0]["identifier_value"] == "0047"
    found = client.post(
        upload(client, "renamed.xlsx", source.getvalue()) + "/sheet",
        json={"worksheet": "Register", "header_row": 2},
    ).json()
    assert found["presets"][0]["matches"] is True


def test_cached_formula_values_require_approval(client):
    category(client, "Devices")
    book = Workbook()
    book.active.append(["Asset code", "Asset name", "Category"])
    book.active.append(["FORMULA-1", '=CONCAT("Cached", " name")', "Devices"])
    book.active.append(["FORMULA-2", '=CONCAT("Missing", " cache")', "Devices"])
    raw = io.BytesIO()
    book.save(raw)
    cached = io.BytesIO()
    with ZipFile(raw) as source, ZipFile(cached, "w") as result:
        for name in source.namelist():
            contents = source.read(name)
            if name == "xl/worksheets/sheet1.xml":
                sheet = ElementTree.fromstring(contents)
                ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
                cell = sheet.find(f".//{ns}c[@r='B2']")
                assert cell is not None
                cell.set("t", "str")
                value = cell.find(f"{ns}v")
                assert value is not None
                value.text = "Cached name"
                contents = ElementTree.tostring(sheet)
            result.writestr(name, contents)
    path = upload(client, "cached.xlsx", cached.getvalue())
    definition = {
        "worksheet": "Sheet",
        "mapping": {1: "asset_code", 2: "name", 3: "category_id"},
    }
    assert preview(client, path, definition)["counts"]["invalid"] == 2
    prepared = preview(client, path, definition | {"use_cached_values": True})
    assert prepared["counts"] == {"invalid": 1, "new": 1, "total": 2}, client.get(
        path + "/rows"
    ).json()
    assert apply(client, path, prepared, "valid").json()["counts"]["failed"] == 1
    assert (
        client.get(f"{PREFIX}/assets?q=FORMULA-1").json()["items"][0]["name"]
        == "Cached name"
    )


def test_stock_custody_and_roundtrip(client):
    stock = category(client, "Parts", tracking_mode="quantity")
    category(client, "Devices")
    place = client.post(
        f"{PREFIX}/people/references/locations", json={"name": "Receiving"}
    ).json()
    person = client.post(
        f"{PREFIX}/people",
        json={
            "person_code": "H-01",
            "full_name": "Synthetic Holder",
            "employment_type": "employee",
        },
    ).json()
    stock_mapping = {
        "worksheet": "CSV",
        "header_row": 1,
        "mapping": {
            1: "asset_code",
            2: "name",
            3: "stock_key",
            4: "stock_location",
            5: "stock_quantity",
            6: "stock_reference",
        },
        "default_category": stock["id"],
        "location_aliases": {"Receiving desk": place["id"]},
        "stock_mode": "initialize",
    }
    header = b"Asset code,Asset name,Stock item key,Location,Qty,Reference\n"
    path = upload(
        client, "initial.csv", header + b"BIN-01,Patch cables,CBL,Receiving desk,12,\n"
    )
    new = apply(client, path, preview(client, path, stock_mapping))
    assert new.status_code == 200, new.text
    record = client.get(f"{PREFIX}/assets?q=BIN-01").json()["items"][0]
    assert record["stock_quantity"] == 12
    addition = stock_mapping | {"stock_mode": "addition"}
    batch = header + b"BIN-01,Patch cables,CBL,Receiving desk,4,delivery-01\n"
    added = upload(client, "delivery.csv", batch)
    result = apply(client, added, preview(client, added, addition))
    assert result.status_code == 200, result.text
    repeated = upload(client, "delivery-copy.csv", batch)
    assert preview(client, repeated, addition)["counts"]["unchanged"] == 1
    assert client.get(f"{PREFIX}/assets/{record['id']}").json()["stock_quantity"] == 16

    holder = upload(
        client,
        "assigned.csv",
        b"Asset code,Asset name,Category,With Person,Assignment date,Location\nDEV-001,Loan laptop,Devices,Holder text,2026-12-01,Receiving\n",
    )
    settings = {
        "worksheet": "CSV",
        "mapping": {
            1: "asset_code",
            2: "name",
            3: "category_id",
            4: "employee",
            5: "assigned_at",
            6: "stock_location",
        },
        "employee_aliases": {"Holder text": person["id"]},
        "apply_assignments": True,
    }
    assigned = apply(client, holder, preview(client, holder, settings))
    assert assigned.status_code == 200, assigned.text
    assert (
        client.get(f"{PREFIX}/allocations").json()["items"][0]["person_id"]
        == person["id"]
    )
    device = client.get(f"{PREFIX}/assets?q=DEV-001").json()["items"][0]
    assert (
        client.get(f"{PREFIX}/assets/{device['id']}").json()["inventory_location_id"]
        == place["id"]
    )

    response = client.post(
        f"{PREFIX}/assets/export",
        json={"layout": "roundtrip", "format": "xlsx", "scope": "active"},
    )
    assert response.status_code == 200, response.text
    sheet = load_workbook(io.BytesIO(response.content), read_only=True).active
    assert sheet is not None
    exported = list(sheet.values)
    assert "Tracking mode" in exported[0] and "Assignment date" in exported[0]
    reimport = upload(client, "roundtrip.xlsx", response.content)
    sheet = client.post(reimport + "/sheet", json={"worksheet": "Assets"}).json()
    mapping = {
        column["position"]: column["suggestion"]
        for column in sheet["columns"]
        if column["suggestion"]
    }
    assert len(mapping) == len(sheet["columns"])
    roundtrip = preview(
        client,
        reimport,
        {"worksheet": "Assets", "mapping": mapping, "stock_mode": "balance"},
    )
    assert roundtrip["counts"] == {"unchanged": 2, "total": 2}
    report = client.post(
        f"{PREFIX}/assets/export",
        json={"layout": "inventory", "format": "csv", "scope": "active"},
    )
    assert (
        len(list(csv.DictReader(io.StringIO(report.content.decode("utf-8-sig"))))) == 2
    )
