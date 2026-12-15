"""Spreadsheet verification against the runtime role and PostgreSQL."""

import csv
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO, StringIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from test_assets import PREFIX, category, identifier, register
from test_assets import client as client
from test_assets import owner as owner

from app.spreadsheets.files import SpreadsheetError, spreadsheet

pytestmark = pytest.mark.postgresql


def upload(browser, data, filename="assets.csv", expected=201):
    response = browser.post(
        f"{PREFIX}/imports",
        params={"filename": filename},
        content=data,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == expected, response.text
    return response.json()


def workbook(*sheets):
    book = Workbook()
    book.remove(book.active)
    for name, values in sheets:
        sheet = book.create_sheet(name)
        for row in values:
            sheet.append(row)
    file = BytesIO()
    book.save(file)
    return file.getvalue()


def inspection(browser, job, worksheet="CSV", header=1):
    return browser.post(
        f"{PREFIX}/imports/{job['id']}/sheet",
        json={"worksheet": worksheet, "header_row": header},
    )


def prepare(browser, job, mapping, worksheet="CSV", header=1, **options):
    response = browser.post(
        f"{PREFIX}/imports/{job['id']}/preview",
        json={
            "worksheet": worksheet,
            "header_row": header,
            "mapping": mapping,
            **options,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm(browser, job, mode="strict", approve=False):
    return browser.post(
        f"{PREFIX}/imports/{job['id']}/execute",
        json={
            "preview_token": job["preview_token"],
            "mode": mode,
            "approve_updates": approve,
        },
    )


def results(browser, job):
    return browser.get(f"{PREFIX}/imports/{job['id']}/rows").json()["items"]


def inventory(browser, **params):
    return browser.get(f"{PREFIX}/assets", params=params).json()["items"]


MAP = {1: "asset_code", 2: "name", 3: "category_id", 4: "serial"}
MOBILE = "490154203237518"
MOBILE_2 = "490154203237526"


def test_excel_multisheet_preview_dual_imei_and_history(client):
    laptop = category(client, "Portable", attribute_profile="computer")
    data = workbook(
        ("Cover", [["Introduction"], ["Choose Equipment"]]),
        (
            "Equipment",
            [
                ["Asset list"],
                [],
                [
                    "Asset ID",
                    "Name",
                    "Serial number",
                    "Serial number",
                    "IMEI 1",
                    "IMEI 2",
                    "RAM (GB)",
                ],
                ["X-1", "Équipement 東京", "00012", "S-2", MOBILE, MOBILE_2, 16],
                [],
                ["X-2", "Second", "00013"],
            ],
        ),
    )
    job = upload(client, data, "inventory.xlsx")
    assert job["sheets"] == [
        {"name": "Cover", "header_row": 1},
        {"name": "Equipment", "header_row": 3},
    ]
    assert inspection(client, job, "Equipment", 2).status_code == 422
    sheet = inspection(client, job, "Equipment", 3).json()
    assert sheet["columns"][0]["suggestion"] == "asset_code"
    assert sheet["columns"][2]["duplicate"] and sheet["columns"][3]["position"] == 4
    assert sheet["sample"][0][2] == "00012"
    job = prepare(
        client,
        job,
        {
            1: "asset_code",
            2: "name",
            3: "serial",
            4: "serial",
            5: "imei",
            6: "imei",
            7: "spec.ram_gb",
        },
        "Equipment",
        3,
        default_category=laptop["id"],
    )
    assert job["counts"] == {"total": 2, "new": 2}
    assert [row["source_row"] for row in results(client, job)] == [4, 6]
    assert inventory(client) == []
    assert confirm(client, job).json()["counts"] == {"total": 2, "created": 2}
    assert confirm(client, job).json()["counts"] == {"total": 2, "created": 2}
    asset = inventory(client, q="00012")[0]
    details = client.get(f"{PREFIX}/assets/{asset['id']}").json()
    assert details["custom_attributes"] == {"ram_gb": 16}
    assert {item["identifier_value"] for item in details["identifiers"]} == {
        "00012",
        "S-2",
        MOBILE,
        MOBILE_2,
    }
    events = client.get(f"{PREFIX}/assets/{asset['id']}/activity").json()["items"]
    assert events[0]["metadata"]["import_id"] == job["id"]
    assert client.get(f"{PREFIX}/imports").json()["items"][0]["status"] == "complete"
    assert results(client, job)[0]["changes"] is None


def test_csv_bom_alias_blanks_and_explicit_clearing(client):
    laptop = category(client, "Portable")
    asset = register(
        client,
        laptop["id"],
        "CSV-1",
        manufacturer="Keep",
        model="Clear",
        description="Previous",
        identifiers=[identifier("serial", "00001")],
    ).json()
    data = "Introductory title\r\n\r\nAsset code;Name;Category;Serial;Manufacturer;Clear fields\r\nCSV-1;Náme;Laptop alias;;;model\r\n"
    job = upload(client, data.encode("utf-8-sig"))
    mapping = MAP | {5: "manufacturer", 6: "clear_fields"}
    first = prepare(client, job, mapping, header=3)
    assert first["counts"]["invalid"] == 1
    job = prepare(
        client, job, mapping, header=3, category_aliases={"Laptop alias": laptop["id"]}
    )
    row = results(client, job)[0]
    assert row["changes"] == {"name": "Náme", "model": None}
    assert row["before"] == {"name": "Synthetic workstation", "model": "Clear"}
    assert confirm(client, job).status_code == 409
    assert confirm(client, job, approve=True).json()["counts"]["updated"] == 1
    asset = client.get(f"{PREFIX}/assets/{asset['id']}").json()
    assert asset["manufacturer"] == "Keep" and asset["description"] == "Previous"
    assert (
        asset["model"] is None
        and asset["identifiers"][0]["identifier_value"] == "00001"
    )


def test_rejections_conflicts_skip_and_error_report(client):
    cat = category(client, "General")
    register(client, cat["id"], "MATCH-A", identifiers=[identifier("barcode", "BAR-A")])
    register(client, cat["id"], "MATCH-B", identifiers=[identifier("barcode", "BAR-B")])
    data = b"Code,Name,Category,Barcode,IMEI,Date,Cost,Currency\nMATCH-A,Conflict,General,BAR-B,,,,\nNEW-A,Good,General,BAR-NEW,,,,\nNEW-B,Bad,General,,490154203237517,2030-06-05,2.20,USD\nNEW-C,Date,General,,,no-date,2.20,USD\nDUPE,First,General,SAME,,,,\nDUPE,Second,General,SAME,,,,\nNO-NAME,,General,,,,,\nNEW-D,Cost,General,,,2030-06-05,-2,USD\n"
    job = upload(client, data)
    mapping = {
        1: "asset_code",
        2: "name",
        3: "category_id",
        4: "barcode",
        5: "imei",
        6: "purchase_date",
        7: "purchase_cost",
        8: "currency",
    }
    job = prepare(client, job, mapping)
    assert job["counts"] == {"total": 8, "new": 1, "invalid": 4, "conflict": 3}
    assert confirm(client, job).status_code == 409
    job = prepare(client, job, mapping, skip_rows=[2])
    assert confirm(client, job, mode="valid").json()["counts"] == {
        "total": 8,
        "failed": 6,
        "created": 1,
        "skipped": 1,
    }
    report = client.get(f"{PREFIX}/imports/{job['id']}/errors")
    parsed = list(csv.DictReader(StringIO(report.content.decode("utf-8-sig"))))
    assert [row["Source row"] for row in parsed] == ["2", "4", "5", "6", "7", "8", "9"]
    assert "check digit" in parsed[1]["Reason"]
    assert [item["asset_code"] for item in inventory(client, q="New-A")] == ["NEW-A"]


def test_stale_versions_concurrent_execute_and_strict_rollback(client):
    cat = category(client, "General")
    existing = register(client, cat["id"], "EXISTING").json()
    job = prepare(
        client,
        upload(client, b"Code,Name,Category\nEXISTING,Changed,General\n"),
        {1: "asset_code", 2: "name", 3: "category_id"},
    )
    assert (
        client.patch(
            f"{PREFIX}/assets/{existing['id']}",
            json={"name": "Other edit", "version": 1},
        ).status_code
        == 200
    )
    assert (
        confirm(client, job, approve=True).json()["detail"]["code"] == "stale_preview"
    )

    job = prepare(
        client,
        upload(
            client,
            b"Code,Name,Category\nNEW-X,Untouched,General\nNEW-Y,Conflict,General\n",
        ),
        {1: "asset_code", 2: "name", 3: "category_id"},
    )
    assert register(client, cat["id"], "NEW-Y").status_code == 201
    assert confirm(client, job).status_code == 409
    assert inventory(client, q="NEW-X") == []
    assert confirm(client, job, mode="valid").json()["counts"] == {
        "total": 2,
        "created": 1,
        "failed": 1,
    }

    job = prepare(
        client,
        upload(client, b"Code,Name,Category\nNEW-Z,Concurrent,General\n"),
        {1: "asset_code", 2: "name", 3: "category_id"},
    )
    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(lambda _: confirm(client, job).status_code, range(2)))
    assert set(statuses) <= {200, 409} and 200 in statuses
    assert confirm(client, job).json()["counts"]["created"] == 1
    assert len(inventory(client, q="NEW-Z")) == 1


def test_manual_matching_and_preserved_identifiers(client):
    cat = category(client, "General")
    asset = register(
        client,
        cat["id"],
        "MANUAL",
        identifiers=[identifier("barcode", "FIRST"), identifier("serial", "0009")],
    ).json()
    job = upload(client, b"Name,Barcode\nRenamed,SECOND\n")
    job = prepare(client, job, {1: "name", 2: "barcode"}, match_codes={2: "MANUAL"})
    row = results(client, job)[0]
    assert [item["identifier_value"] for item in row["changes"]["identifiers"]] == [
        "FIRST",
        "0009",
        "SECOND",
    ]
    assert confirm(client, job, approve=True).json()["counts"]["updated"] == 1
    details = client.get(f"{PREFIX}/assets/{asset['id']}").json()
    assert details["name"] == "Renamed"
    assert len(details["identifiers"]) == 3


def test_export_templates_formula_safety_and_csv_roundtrip(client):
    cat = category(client, "General")
    asset = register(
        client,
        cat["id"],
        "EXP",
        description="  =1+1\n",
        purchase_date="2024-01-02",
        purchase_cost="2.50",
        currency="INR",
        identifiers=[identifier("serial", "000012"), identifier("serial", "000013", 2)],
    ).json()
    archived = register(client, cat["id"], "EX-ARCH").json()
    assert (
        client.post(
            f"{PREFIX}/assets/{archived['id']}/archive", json={"version": 1}
        ).status_code
        == 200
    )
    for mode, filters, ids in (
        ("filtered", {"q": "EXP"}, []),
        ("selected", {}, [asset["id"]]),
        ("active", {}, []),
    ):
        response = client.post(
            f"{PREFIX}/assets/export",
            json={
                "format": "xlsx",
                "scope": mode,
                "filters": filters,
                "asset_ids": ids,
            },
        )
        assert response.status_code == 200, response.text
        sheet = load_workbook(BytesIO(response.content)).active
        cells = {c.value: sheet.cell(2, c.column) for c in sheet[1]}
        assert (
            sheet.max_row == 2 and sheet.freeze_panes == "A2" and sheet.auto_filter.ref
        )
        assert (
            cells["Description"].value == "  =1+1\n"
            and cells["Description"].data_type == "s"
        )
        assert cells["Purchase cost"].value == 2.5 and cells["Purchase date"].is_date
        assert (
            cells["Serial number 1"].value == "000012"
            and cells["Serial number 2"].value == "000013"
        )
    archived_csv = client.post(
        f"{PREFIX}/assets/export", json={"format": "csv", "scope": "archived"}
    )
    assert "EX-ARCH" in archived_csv.text and ",EXP," not in archived_csv.text
    exported = client.post(
        f"{PREFIX}/assets/export", json={"format": "csv", "scope": "active"}
    )
    assert "'  =1+1" in exported.content.decode("utf-8-sig")
    job = upload(client, exported.content)
    columns = inspection(client, job).json()["columns"]
    job = prepare(
        client,
        job,
        {
            column["position"]: column["suggestion"]
            for column in columns
            if column["suggestion"]
        },
        nexus_csv=True,
    )
    assert job["counts"] == {"total": 1, "unchanged": 1}
    for fmt in ("xlsx", "csv"):
        template = client.get(
            f"{PREFIX}/assets/import-template", params={"format": fmt}
        )
        job = upload(client, template.content, f"template.{fmt}")
        title = "Assets" if fmt == "xlsx" else "CSV"
        assert inspection(client, job, title).status_code == 200
        assert prepare(
            client, job, {1: "asset_code", 2: "name", 3: "category_id"}, title
        )["counts"] == {"total": 0}


def test_parser_limits_formulas_numeric_identifier_and_auth(client):
    base = f"{PREFIX}/imports"
    before = dict(client.cookies)
    client.cookies.clear()
    assert client.get(base).status_code == 401
    assert (
        client.post(
            base,
            params={"filename": "x.csv"},
            content=b"header",
            headers={"Content-Type": "application/octet-stream"},
        ).status_code
        == 401
    )
    client.cookies.update(before)
    assert (
        client.post(
            base,
            params={"filename": "x.csv"},
            content=b"header",
            headers={"Content-Type": "application/octet-stream", "X-CSRF-Token": "bad"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            base,
            params={"filename": "x.csv"},
            content=b"header",
            headers={
                "Content-Type": "application/octet-stream",
                "Origin": "https://different.example",
            },
        ).status_code
        == 403
    )
    upload(client, b"header", "macro.xlsm", 422)
    upload(client, b"broken", "x.xlsx", 422)
    upload(client, b"\xff\x80", "x.csv", 422)
    oversized = client.post(
        base,
        params={"filename": "x.csv"},
        content=b"x",
        headers={
            "Content-Type": "application/octet-stream",
            "Content-Length": str(26 * 1024**2),
        },
    )
    assert oversized.status_code == 413
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as zipped:
        zipped.writestr("[Content_Types].xml", "<Types/>")
        zipped.writestr("_rels/.rels", "<Relationships/>")
        with zipped.open("xl/worksheets/sheet1.xml", "w") as xml:
            xml.write(b"<worksheet>")
            chunk = b" " * 1024**2
            for _ in range(65):
                xml.write(chunk)
            xml.write(b"</worksheet>")
    with pytest.raises(SpreadsheetError, match="expanded"):
        with spreadsheet(BytesIO(archive.getvalue()), "x.xlsx", verify=True):
            pass
    cat = category(client, "General")
    data = workbook(
        (
            "Equipment",
            [
                ["Code", "Name", "Serial"],
                ["X-1", "=1+1", "0001"],
                ["X-2", "Numeric", 1234567890123450],
            ],
        )
    )
    job = prepare(
        client,
        upload(client, data, "x.xlsx"),
        {1: "asset_code", 2: "name", 3: "serial"},
        "Equipment",
        default_category=cat["id"],
    )
    assert job["counts"]["invalid"] == 2
    reasons = [row["reason"] for row in results(client, job)]
    assert "formulas" in reasons[0] and "precision" in reasons[1]


def test_import_reuses_upload_invalidates_confirmation_and_expires(client, owner):
    from sqlalchemy import text

    category(client, "General")
    source = b"Code,Name,Category\nRETRY,First,General\n"
    job = upload(client, source)
    assert upload(client, source)["id"] == job["id"]
    mapping = {1: "asset_code", 2: "name", 3: "category_id"}
    first = prepare(client, job, mapping)
    second = prepare(client, job, mapping, skip_rows=[2])
    assert second["preview_token"] != first["preview_token"]
    assert confirm(client, first).json()["detail"]["code"] == "stale_preview"
    with owner.begin() as connection:
        connection.execute(
            text("UPDATE asset_imports SET expires_at=now()-interval '1 second'")
        )
    assert client.get(f"{PREFIX}/imports/{job['id']}").json()["status"] == "expired"
    assert results(client, job) == []
    assert confirm(client, second).status_code == 409
    assert upload(client, source)["id"] != job["id"]
    with owner.connect() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT count(*) FROM asset_imports WHERE source IS NULL AND status='expired'"
                )
            ).scalar_one()
            == 1
        )
        assert not connection.execute(
            text("SELECT has_table_privilege('nexus_app','asset_imports','DELETE')")
        ).scalar_one()


def test_asset_audit_failure_rolls_back_import_batch(client, owner):
    from sqlalchemy import text

    category(client, "General")
    job = prepare(
        client,
        upload(
            client, b"Code,Name,Category\nFAIL-1,First,General\nFAIL-2,Second,General\n"
        ),
        {1: "asset_code", 2: "name", 3: "category_id"},
    )
    with owner.begin() as connection:
        connection.execute(
            text("""
            CREATE FUNCTION synthetic_reject_import_audit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.metadata ? 'import_id' THEN RAISE EXCEPTION 'synthetic audit outage'; END IF;
                RETURN NEW;
            END $$;
            CREATE TRIGGER synthetic_import_audit_failure BEFORE INSERT ON asset_activity
            FOR EACH ROW EXECUTE FUNCTION synthetic_reject_import_audit()
        """)
        )
    try:
        response = confirm(client, job)
        assert response.status_code == 503 and "synthetic" not in response.text
        assert inventory(client) == []
        assert client.get(f"{PREFIX}/imports/{job['id']}").json()["status"] == "ready"
    finally:
        with owner.begin() as connection:
            connection.execute(
                text("""
                DROP TRIGGER synthetic_import_audit_failure ON asset_activity;
                DROP FUNCTION synthetic_reject_import_audit()
            """)
            )
    assert confirm(client, job).json()["counts"]["created"] == 2


def test_database_normalization_and_formatted_xlsx_identifier(client, owner):
    from datetime import date

    from sqlalchemy import text

    general = category(client, "Équipement")
    with owner.connect() as connection:
        serial_lower = connection.execute(text("SELECT lower('İSN')")).scalar_one()
    known = register(
        client,
        general["id"],
        "KNOWN",
        manufacturer="MÄKER",
        identifiers=[identifier("serial", "İSN")],
    ).json()
    source = f"Name,Category,Manufacturer,Serial\nNew title,équipement,mäker,{serial_lower}\n"
    job = prepare(
        client,
        upload(client, source.encode()),
        {1: "name", 2: "category_id", 3: "manufacturer", 4: "serial"},
    )
    assert results(client, job)[0]["asset_id"] == known["id"]
    book = Workbook()
    book.active.append(["Code", "Asset name", "Serial", "Purchase date"])
    book.active.append(["X-FORMAT", "Text representation", 23, date(2020, 2, 29)])
    book.active["C2"].number_format = "000000"
    encoded = BytesIO()
    book.save(encoded)
    job = prepare(
        client,
        upload(client, encoded.getvalue(), "formatted.xlsx"),
        {1: "asset_code", 2: "name", 3: "serial", 4: "purchase_date"},
        "Sheet",
        default_category=general["id"],
    )
    assert confirm(client, job).status_code == 200
    asset = inventory(client, q="000023")[0]
    assert (
        client.get(f"{PREFIX}/assets/{asset['id']}").json()["purchase_date"]
        == "2020-02-29"
    )
