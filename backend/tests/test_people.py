# ruff: noqa: F811
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from test_assets import ORIGIN, PREFIX, category, register
from test_assets import client as client
from test_assets import owner as owner

from app.config import load_settings
from app.main import create_app

pytestmark = pytest.mark.postgresql
DAY = "2025-10-30"
API = PREFIX


def create(client, code="0007", **data):
    return client.post(
        f"{API}/people",
        json={"person_code": code, "full_name": "Synthetic Person", **data},
    )


def reference(client, kind, name, **data):
    response = client.post(
        f"{API}/people/references/{kind}", json={"name": name, **data}
    )
    assert response.status_code == 201, response.text
    return response.json()


def movement(asset, action="assign", *, person=None, before=None, **values):
    return {
        "asset_id": asset["id"],
        "version": asset["version"],
        "action": action,
        "date": DAY,
        "person_id": person["id"] if person else None,
        "allocation_version": before["version"] if before else None,
        **values,
    }


def test_directory_reference_validation_and_privacy(client):
    dept = reference(client, "departments", "  Operations  ")
    designation = reference(client, "designations", "Technician")
    location = reference(client, "locations", "Site")
    floor = reference(client, "locations", "Floor", parent_id=location["id"])
    room = reference(client, "locations", "Room", parent_id=floor["id"])
    assert room["path"] == "Site / Floor / Room"
    duplicate = client.post(
        f"{API}/people/references/departments", json={"name": "operations"}
    )
    assert duplicate.status_code == 409
    assert (
        client.post(
            f"{API}/people/references/locations", json={"name": "site"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{API}/people/references/locations", json={"name": "Floor"}
        ).status_code
        == 201
    )
    cycle = client.patch(
        f"{API}/people/references/locations/{location['id']}",
        json={
            "name": location["name"],
            "parent_id": room["id"],
            "version": location["version"],
        },
    )
    assert cycle.status_code == 409
    assert create(client, email="invalid").status_code == 422
    assert create(client, department_id=str(uuid4())).status_code == 422
    assert (
        create(client, joined_at="2025-03-01", left_at="2025-01-01").status_code == 422
    )
    added = create(
        client,
        code="000a",
        email="synthetic@example.test",
        phone="+91 (22) 12345 ext. 4",
        department_id=dept["id"],
        designation_id=designation["id"],
        location_id=room["id"],
    )
    assert added.status_code == 201, added.text
    record = added.json()
    assert create(client, code="000A").status_code == 409
    edited = client.patch(
        f"{API}/people/{record['id']}",
        json={
            "person_code": record["person_code"],
            "full_name": "Synthetic Person Updated",
            "version": record["version"],
            "department_id": dept["id"],
            "employment_type": "contractor",
        },
    )
    assert edited.status_code == 200, edited.text
    listed = client.get(
        f"{API}/people",
        params={
            "q": "person updated",
            "department_id": dept["id"],
            "employment_type": "contractor",
            "limit": 1,
            "sort_by": "person_code",
        },
    ).json()
    assert listed["total"] == 1 and listed["items"][0]["version"] == 2
    assert "email" not in listed["items"][0]
    assert client.get(f"{API}/people?sort_by=id;DROP").status_code == 422
    assert (
        client.patch(
            f"{API}/people/references/departments/{dept['id']}",
            json={
                "name": dept["name"],
                "archived": True,
                "version": 1,
            },
        ).status_code
        == 200
    )
    assert (
        client.get(f"{API}/people/{record['id']}").json()["department"] == "Operations"
    )
    assert create(client, code="other", department_id=dept["id"]).status_code == 422


def test_lifecycle_transfer_history_and_rollback(client, owner):
    holder = create(client).json()
    receiving = create(client, "next").json()
    inactive = create(client, "inactive", status="inactive").json()
    group = category(client)
    asset = register(client, group["id"], condition="good").json()
    move = f"{API}/allocations"
    assert client.post(move, json=movement(asset, person=inactive)).status_code == 409
    result = client.post(
        move, json=movement(asset, person=holder, expected_return_at="2025-12-01")
    )
    assert result.status_code == 200, result.text
    current = result.json()
    with owner.connect() as connection:
        grants = connection.execute(
            text("""
            SELECT has_table_privilege('nexus_app', 'allocations', 'DELETE'),
                has_column_privilege('nexus_app', 'allocations', 'person_id', 'UPDATE')
        """)
        ).one()
        assert grants == (False, False)
    for path, json, method in (
        (f"/assets/{asset['id']}/archive", {"version": 2}, "POST"),
        (f"/assets/{asset['id']}", {"status": "disposed", "version": 2}, "PATCH"),
        (f"/people/{holder['id']}/archive", {"version": 1}, "POST"),
        (
            f"/people/{holder['id']}",
            {
                "full_name": "No holder",
                "person_code": "0007",
                "version": 1,
                "status": "inactive",
            },
            "PATCH",
        ),
    ):
        response = client.request(method, f"{API}{path}", json=json)
        assert response.status_code == 409, response.text
    assert (
        client.post(move, json=movement(asset, person=receiving)).json()["detail"][
            "code"
        ]
        == "stale_version"
    )
    asset["version"] = 2
    assert (
        client.post(move, json=movement(asset, person=receiving)).json()["detail"][
            "code"
        ]
        == "already_allocated"
    )
    invalid = client.post(
        move, json=movement(asset, "transfer", person=inactive, before=current)
    )
    assert invalid.status_code == 409
    assert (
        client.get(move, params={"asset_id": asset["id"]}).json()["items"][0]["id"]
        == current["id"]
    )
    transfer = client.post(
        move, json=movement(asset, "transfer", person=receiving, before=current)
    )
    assert transfer.status_code == 200, transfer.text
    assert transfer.json()["person_id"] == receiving["id"]
    asset["version"] = 3
    returning = movement(
        asset,
        "return",
        before=transfer.json(),
        condition="damaged",
        resulting_status="available",
    )
    assert client.post(move, json=returning).status_code == 422
    returning["resulting_status"] = "maintenance"
    assert client.post(move, json=returning).status_code == 200
    assert client.post(move, json=returning).status_code == 409
    assert client.get(f"{API}/assets/{asset['id']}").json()["condition"] == "damaged"
    history = client.get(
        move, params={"asset_id": asset["id"], "view": "history"}
    ).json()
    assert {row["disposition"] for row in history["items"]} == {
        "returned",
        "transferred",
    }
    audit = client.get(f"{API}/assets/{asset['id']}/activity").json()
    assert {row["action"] for row in audit["items"]} == {
        "created",
        "assigned",
        "transferred",
        "returned",
    }
    archived = client.post(f"{API}/assets/{asset['id']}/archive", json={"version": 4})
    assert archived.status_code == 200
    assert (
        client.post(move, json=movement(archived.json(), person=holder)).status_code
        == 409
    )
    assert (
        client.post(
            f"{API}/people/{holder['id']}/archive", json={"version": 1}
        ).status_code
        == 200
    )
    report = client.get(f"{move}/report", params={"view": "returned", "format": "xlsx"})
    assert report.status_code == 200, (
        report.text[:200] if report.status_code != 200 else ""
    )
    sheet = load_workbook(BytesIO(report.content), read_only=True).active
    assert list(sheet.values)[1][0] == receiving["person_code"]


def test_concurrent_assignment_and_bulk_idempotency(client):
    holder = create(client).json()
    other = create(client, "NEXT").json()
    group = category(client)
    first = register(client, group["id"], code="A1").json()
    second = register(client, group["id"], code="A2").json()
    third = register(client, group["id"], code="A3").json()
    endpoint = f"{API}/allocations"
    with ThreadPoolExecutor(max_workers=2) as work:
        responses = list(
            work.map(
                lambda person: client.post(
                    endpoint, json=movement(first, person=person)
                ),
                [holder, other],
            )
        )
    assert sorted(response.status_code for response in responses) == [200, 409]
    batch = {
        "action": "assign",
        "person_id": holder["id"],
        "date": DAY,
        "assets": [
            {"asset_id": item["id"], "version": item["version"]}
            for item in (first, second, third)
        ],
    }
    preview = client.post(endpoint + "/preview", json=batch)
    assert preview.status_code == 200 and [row["status"] for row in preview.json()] == [
        "failed",
        "ready",
        "ready",
    ]
    execute = batch | {"request_id": str(uuid4()), "mode": "strict"}
    assert client.post(endpoint + "/execute", json=execute).status_code == 409
    assert client.get(endpoint, params={"asset_id": second["id"]}).json()["total"] == 0
    execute["mode"] = "valid"
    execute["skip_assets"] = [third["id"]]
    applied = client.post(endpoint + "/execute", json=execute)
    assert applied.status_code == 200, applied.text
    assert [row["status"] for row in applied.json()] == ["failed", "applied", "skipped"]
    assert client.post(endpoint + "/execute", json=execute).json() == applied.json()
    assert (
        client.post(
            endpoint + "/execute", json=execute | {"mode": "strict"}
        ).status_code
        == 409
    )
    allocation = client.get(endpoint, params={"asset_id": second["id"]}).json()[
        "items"
    ][0]
    returns = {
        "action": "return",
        "person_id": holder["id"],
        "date": DAY,
        "condition": "good",
        "resulting_status": "available",
        "request_id": str(uuid4()),
        "mode": "strict",
        "assets": [
            {
                "asset_id": second["id"],
                "version": allocation["asset_version"],
                "allocation_version": allocation["version"],
            }
        ],
    }
    assert (
        client.post(endpoint + "/execute", json=returns).json()[0]["status"]
        == "applied"
    )


def upload(client, name, data, target="people"):
    response = client.post(
        f"{API}/imports",
        params={"filename": name, "target": target},
        content=data,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 201, response.text
    return f"{API}/imports/{response.json()['id']}"


def test_people_and_asset_spreadsheets(client):
    department = reference(client, "departments", "Field work")
    location = reference(client, "locations", "Site")
    reference(client, "locations", "Room", parent_id=location["id"])
    job = upload(
        client,
        "people.csv",
        b"Person code,Full name,Department,Notes,Location\n0007,Synthetic,Field work,=2+2,Site / Room\n0010,Unknown,Typo,,\n",
    )
    sheet = client.post(job + "/sheet", json={"worksheet": "CSV", "header_row": 1})
    assert sheet.status_code == 200, sheet.text
    assert sheet.json()["columns"][0]["suggestion"] == "person_code"
    definition = {
        "target": "people",
        "worksheet": "CSV",
        "header_row": 1,
        "mapping": {
            "1": "person_code",
            "2": "full_name",
            "3": "department",
            "4": "notes",
            "5": "location",
        },
    }
    expected = client.post(job + "/preview", json=definition)
    assert expected.status_code == 200, expected.text
    assert (
        expected.json()["counts"]["invalid"] == 1
        and expected.json()["counts"]["new"] == 1
    )
    confirmation = {"preview_token": expected.json()["preview_token"], "mode": "valid"}
    result = client.post(job + "/execute", json=confirmation)
    assert result.status_code == 200, result.text
    assert result.json()["counts"]["created"] == 1
    assert client.post(job + "/execute", json=confirmation).json() == result.json()
    assert "Person code" in client.get(job + "/errors").text
    assert client.get(f"{API}/imports?target=people").json()["total"] == 1
    assert client.get(f"{API}/imports").json()["total"] == 0

    exported = client.get(f"{API}/people/export", params={"format": "csv"})
    assert exported.status_code == 200, exported.text
    assert (
        "0007" in exported.text
        and "'=2+2" in exported.text
        and "Site / Room" in exported.text
    )
    xlsx = client.get(f"{API}/people/export")
    sheet = load_workbook(BytesIO(xlsx.content), read_only=True).active
    assert list(sheet.rows)[1][-1].data_type == "s"
    assert (
        client.patch(
            f"{API}/people/references/departments/{department['id']}",
            json={"name": "Field work", "version": 1, "archived": True},
        ).status_code
        == 200
    )
    roundtrip = upload(client, "people.xlsx", xlsx.content)
    xlsx_preview = client.post(
        roundtrip + "/preview",
        json={
            **definition,
            "worksheet": "People",
            "mapping": {
                str(index): column
                for index, column in enumerate(
                    (
                        "person_code",
                        "full_name",
                        "email",
                        "phone",
                        "department",
                        "designation",
                        "location",
                        "employment_type",
                        "status",
                        "joined_at",
                        "left_at",
                        "notes",
                    ),
                    1,
                )
            },
        },
    )
    assert xlsx_preview.json()["counts"]["unchanged"] == 1
    preview_rows = client.get(job + "/rows?category=invalid").json()["items"]
    assert preview_rows[0]["field"] == "department"

    holder = client.get(f"{API}/people").json()["items"][0]
    asset = register(client, category(client)["id"], code="IN-CUSTODY").json()
    assert (
        client.post(
            f"{API}/allocations", json=movement(asset, person=holder)
        ).status_code
        == 200
    )
    asset_job = upload(
        client, "assets.csv", b"Asset code,Status\nIN-CUSTODY,disposed\n", "assets"
    )
    asset_preview = client.post(
        asset_job + "/preview",
        json={
            "worksheet": "CSV",
            "mapping": {"1": "asset_code", "2": "status"},
        },
    )
    assert (
        asset_preview.status_code == 200
        and asset_preview.json()["counts"]["conflict"] == 1
    )


def test_person_import_stale_preview_and_authorization(client):
    with TestClient(
        create_app(load_settings().model_copy(update={"origin": ORIGIN}))
    ) as outsider:
        assert outsider.get(f"{API}/people").status_code == 401
        assert outsider.get(f"{API}/allocations/report").status_code == 401
    assert (
        client.post(
            f"{API}/people",
            json={"person_code": "7", "full_name": "No CSRF"},
            headers={"X-CSRF-Token": "invalid"},
        ).status_code
        == 403
    )
    person = create(client, notes="Preserve this").json()
    job = upload(
        client, "update.csv", b"Person code,Full name,Notes\n0007,Imported name,\n"
    )
    definition = {
        "target": "people",
        "worksheet": "CSV",
        "mapping": {"1": "person_code", "2": "full_name", "3": "notes"},
    }
    assert (
        client.post(
            job + "/preview", json=definition | {"target": "assets"}
        ).status_code
        == 422
    )
    preview = client.post(job + "/preview", json=definition).json()
    assert preview["counts"]["update"] == 1
    assert (
        client.patch(
            f"{API}/people/{person['id']}",
            json={
                "version": 1,
                "person_code": "0007",
                "full_name": "Other name",
                "notes": "Preserve this",
            },
        ).status_code
        == 200
    )
    execute = {
        "preview_token": preview["preview_token"],
        "mode": "strict",
        "approve_updates": True,
    }
    assert client.post(job + "/execute", json=execute).status_code == 409
    preview = client.post(job + "/preview", json=definition).json()
    assert (
        client.post(
            job + "/execute", json=execute | {"preview_token": preview["preview_token"]}
        ).status_code
        == 200
    )
    changed = client.get(f"{API}/people/{person['id']}").json()
    assert (
        changed["notes"] == "Preserve this" and changed["full_name"] == "Imported name"
    )


def test_transfer_and_activity_failure_are_atomic(client, owner):
    holder = create(client).json()
    target = create(client, "NEXT").json()
    asset = register(client, category(client)["id"], code="TRANS").json()
    endpoint = f"{API}/allocations"
    first = client.post(endpoint, json=movement(asset, person=holder)).json()
    asset["version"] = first["asset_version"]
    with owner.begin() as connection:
        connection.execute(
            text("""
            CREATE FUNCTION test_transfer_failure() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.action = 'transferred' THEN
                    RAISE EXCEPTION 'test audit failure';
                END IF;
                RETURN NEW;
            END $$;
            CREATE TRIGGER test_transfer_failure BEFORE INSERT ON asset_activity
                FOR EACH ROW EXECUTE FUNCTION test_transfer_failure()
        """)
        )
    try:
        transfer = client.post(
            endpoint, json=movement(asset, "transfer", person=target, before=first)
        )
        assert transfer.status_code == 503
        assert "test audit failure" not in transfer.text
        page = client.get(
            endpoint, params={"asset_id": asset["id"], "view": "history"}
        ).json()
        assert page["items"] == [first]
        assert (
            client.get(f"{API}/assets/{asset['id']}").json()["version"]
            == asset["version"]
        )
    finally:
        with owner.begin() as connection:
            connection.execute(
                text(
                    "DROP TRIGGER test_transfer_failure ON asset_activity; DROP FUNCTION test_transfer_failure()"
                )
            )


def test_initial_allocation_unassigned_in_use_and_connected_views(client):
    site = reference(client, "locations", "Main Campus")
    room = reference(client, "locations", "Lab 1", parent_id=site["id"])
    holder = create(client, code="EMP-01").json()
    inactive = create(client, code="EMP-02", status="inactive").json()
    group = category(client, "Workstation")
    stock_group = category(client, "Cables", tracking_mode="quantity")

    # Reject invalid initial allocation atomically (no asset left behind)
    assert (
        register(
            client,
            group["id"],
            code="ATOM-FAIL-1",
            status="maintenance",
            initial_allocation={"person_id": holder["id"], "assigned_at": DAY},
        ).status_code
        == 422
    )
    assert (
        register(
            client,
            group["id"],
            code="ATOM-FAIL-2",
            initial_allocation={"person_id": inactive["id"], "assigned_at": DAY},
        ).status_code
        == 409
    )
    assert (
        register(
            client,
            stock_group["id"],
            code="ATOM-FAIL-3",
            stock_key="CABLE-1",
            stock_location_id=room["id"],
            initial_allocation={"person_id": holder["id"], "assigned_at": DAY},
        ).status_code
        == 422
    )
    assert client.get(f"{API}/assets?q=ATOM-FAIL").json()["total"] == 0

    # Atomic asset creation with physical location and initial employee allocation
    assigned = register(
        client,
        group["id"],
        code="REG-ALLOC-01",
        condition="good",
        inventory_location_id=room["id"],
        initial_allocation={
            "person_id": holder["id"],
            "assigned_at": DAY,
            "expected_return_at": "2026-01-15",
            "notes": "Issued on registration",
        },
    )
    assert assigned.status_code == 201, assigned.text
    created = assigned.json()
    assert created["status"] == "in_use"
    assert created["version"] == 2
    assert created["location_name"] == "Main Campus / Lab 1"
    assert created["holder_id"] == holder["id"]
    assert created["holder_name"] == holder["full_name"]
    assert created["allocation_id"] is not None
    events = client.get(f"{API}/assets/{created['id']}/activity").json()["items"]
    assert [event["action"] for event in events] == ["assigned", "created"]

    # Unassigned in_use asset (shared / UT-EL-CPU-001 scenario)
    shared = register(
        client,
        group["id"],
        code="UT-EL-CPU-001",
        status="in_use",
        condition="good",
        inventory_location_id=room["id"],
    )
    assert shared.status_code == 201, shared.text
    shared_item = shared.json()
    assert shared_item["status"] == "in_use"
    assert shared_item["holder_id"] is None

    # Asset search returns connected holder and location metadata
    listed = client.get(f"{API}/assets", params={"q": "UT-EL-CPU-001"}).json()
    assert listed["total"] == 1
    assert listed["items"][0]["status"] == "in_use"
    assert listed["items"][0]["holder_id"] is None
    assert listed["items"][0]["location_name"] == "Main Campus / Lab 1"

    # Assigning an unassigned in_use asset succeeds
    move = client.post(f"{API}/allocations", json=movement(shared_item, person=holder))
    assert move.status_code == 200, move.text
    after = client.get(f"{API}/assets/{shared_item['id']}").json()
    assert after["holder_id"] == holder["id"] and after["status"] == "in_use"

    # Ineligible status remains rejected
    disposed = register(client, group["id"], code="DISP-01", status="disposed").json()
    assert (
        client.post(
            f"{API}/allocations", json=movement(disposed, person=holder)
        ).status_code
        == 409
    )
