import csv
import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine, text
from test_assets import PREFIX, category, identifier, register
from test_assets import client as client
from test_assets import owner as owner

from app.config import load_settings

pytestmark = pytest.mark.postgresql


def person(client, suffix="001"):
    code = f"EMP-{suffix}"
    response = client.post(
        f"{PREFIX}/people",
        json={"person_code": code, "full_name": f"Employee {suffix}"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def location(client, name="HQ Floor 1"):
    response = client.post(
        f"{PREFIX}/people/references/locations",
        json={"name": name},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_category_hierarchy_duplicates_cycles_and_subtree_filter(client):
    devices = client.post(
        f"{PREFIX}/categories",
        json={"name": "Electronic Devices", "attribute_profile": "general"},
    )
    assert devices.status_code == 201, devices.text
    devices = devices.json()
    furniture = client.post(
        f"{PREFIX}/categories",
        json={"name": "Furniture", "attribute_profile": "general"},
    ).json()

    workstations = client.post(
        f"{PREFIX}/categories",
        json={
            "name": "CPU",
            "parent_id": devices["id"],
            "attribute_profile": "computer",
        },
    )
    assert workstations.status_code == 201, workstations.text
    workstations = workstations.json()
    assert workstations["parent_name"] == "Electronic Devices"
    assert workstations["path"] == "Electronic Devices / CPU"

    same_name_other_parent = client.post(
        f"{PREFIX}/categories",
        json={
            "name": "Stands",
            "parent_id": devices["id"],
            "attribute_profile": "general",
        },
    )
    assert same_name_other_parent.status_code == 201
    assert (
        client.post(
            f"{PREFIX}/categories",
            json={
                "name": "Stands",
                "parent_id": furniture["id"],
                "attribute_profile": "general",
            },
        ).status_code
        == 201
    )

    dup_sibling = client.post(
        f"{PREFIX}/categories",
        json={"name": "cpu", "parent_id": devices["id"]},
    )
    assert dup_sibling.status_code == 409

    # Cycle prevention: self-parent and ancestor->descendant
    self_cycle = client.patch(
        f"{PREFIX}/categories/{devices['id']}",
        json={
            "definition_revision": devices["definition_revision"],
            "parent_id": devices["id"],
        },
    )
    assert self_cycle.status_code in (409, 422)

    descendant_cycle = client.patch(
        f"{PREFIX}/categories/{devices['id']}",
        json={
            "definition_revision": devices["definition_revision"],
            "parent_id": workstations["id"],
        },
    )
    assert descendant_cycle.status_code in (409, 422)

    # Filtering by broad parent includes assets in child category
    created = register(client, workstations["id"], asset_code="CPU-HIER-001")
    assert created.status_code == 201, created.text
    assert created.json()["category_path"] == "Electronic Devices / CPU"

    parent_filtered = client.get(
        f"{PREFIX}/assets", params={"category_id": devices["id"]}
    )
    assert parent_filtered.status_code == 200
    assert [row["asset_code"] for row in parent_filtered.json()["items"]] == [
        "CPU-HIER-001"
    ]


def test_models_overrides_non_retroactivity_and_archive_restore(client):
    desktop = category(client, name="Desktops", attribute_profile="computer")
    created_model = client.post(
        f"{PREFIX}/asset-models",
        json={
            "category_id": desktop["id"],
            "manufacturer": "Dell",
            "name": "OptiPlex 3060",
            "suggested_name": "Workstation OptiPlex 3060",
            "default_attributes": {
                "processor": "i5-8500",
                "ram_gb": 8,
                "storage_gb": 256,
            },
            "notes": "Standard office build",
        },
    )
    assert created_model.status_code == 201, created_model.text
    model = created_model.json()

    # Duplicate prevention normalized on (category_id, manufacturer, name)
    dup_model = client.post(
        f"{PREFIX}/asset-models",
        json={
            "category_id": desktop["id"],
            "manufacturer": "  dell ",
            "name": "optiplex 3060",
        },
    )
    assert dup_model.status_code == 409

    # Register two assets referencing the same model with per-unit overrides
    unit1 = register(
        client,
        desktop["id"],
        asset_code="CPU-MOD-001",
        model_id=model["id"],
        manufacturer="Dell",
        model="OptiPlex 3060",
        custom_attributes={"processor": "i5-8500", "ram_gb": 8, "storage_gb": 256},
        identifiers=[identifier("serial", "SER-MOD-001")],
    )
    assert unit1.status_code == 201, unit1.text
    unit2 = register(
        client,
        desktop["id"],
        asset_code="CPU-MOD-002",
        model_id=model["id"],
        manufacturer="Dell",
        model="OptiPlex 3060",
        custom_attributes={"processor": "i7-8700", "ram_gb": 16, "storage_gb": 512},
        identifiers=[identifier("serial", "SER-MOD-002")],
    )
    assert unit2.status_code == 201, unit2.text

    # Editing model defaults does NOT retroactively alter existing asset specs
    edited_model = client.patch(
        f"{PREFIX}/asset-models/{model['id']}",
        json={
            "version": model["version"],
            "category_id": desktop["id"],
            "manufacturer": "Dell",
            "name": "OptiPlex 3060",
            "suggested_name": "Updated Model Title",
            "default_attributes": {"processor": "i9", "ram_gb": 32, "storage_gb": 1024},
        },
    )
    assert edited_model.status_code == 200, edited_model.text
    model = edited_model.json()

    a1 = client.get(f"{PREFIX}/assets/{unit1.json()['id']}").json()
    a2 = client.get(f"{PREFIX}/assets/{unit2.json()['id']}").json()
    assert a1["custom_attributes"]["ram_gb"] == 8
    assert a2["custom_attributes"]["ram_gb"] == 16
    assert a1["model_catalog_name"] == "Dell OptiPlex 3060"

    # Cannot change category of a model already referenced by assets
    other_cat = category(client, name="Servers", attribute_profile="computer")
    reparent_in_use = client.patch(
        f"{PREFIX}/asset-models/{model['id']}",
        json={
            "version": model["version"],
            "category_id": other_cat["id"],
            "name": "OptiPlex 3060",
        },
    )
    assert reparent_in_use.status_code == 409

    # Archive & restore
    archived = client.post(
        f"{PREFIX}/asset-models/{model['id']}/archive",
        json={"version": model["version"]},
    )
    assert archived.status_code == 200
    assert archived.json()["archived_at"] is not None
    # Cannot register new asset directly referencing archived model
    rejected_new = register(
        client,
        desktop["id"],
        asset_code="CPU-MOD-003",
        model_id=model["id"],
    )
    assert rejected_new.status_code == 422
    restored = client.post(
        f"{PREFIX}/asset-models/{model['id']}/restore",
        json={"version": archived.json()["version"]},
    )
    assert restored.status_code == 200
    assert restored.json()["archived_at"] is None

    # Model-free asset remains valid
    legacy_asset = register(client, desktop["id"], asset_code="CPU-NO-MOD-001")
    assert legacy_asset.status_code == 201
    assert legacy_asset.json()["model_id"] is None


def test_vendors_procurements_shared_invoice_and_atomic_allocation(client):
    vendor1 = client.post(
        f"{PREFIX}/vendors",
        json={"name": "Acme Computers", "email": "sales@acme.invalid"},
    )
    assert vendor1.status_code == 201, vendor1.text
    vendor1 = vendor1.json()
    vendor2 = client.post(f"{PREFIX}/vendors", json={"name": "Beacon Supplies"}).json()

    # Duplicate invoice allowed for distinct vendors, rejected for same vendor
    proc1 = client.post(
        f"{PREFIX}/procurements",
        json={
            "vendor_id": vendor1["id"],
            "invoice_reference": "INV-2026-01",
            "purchase_date": "2026-03-01",
            "currency": "inr",
            "tax_basis": "excl_gst",
        },
    )
    assert proc1.status_code == 201, proc1.text
    proc1 = proc1.json()
    assert proc1["currency"] == "INR"

    dup_same_vendor = client.post(
        f"{PREFIX}/procurements",
        json={"vendor_id": vendor1["id"], "invoice_reference": "  inv-2026-01 "},
    )
    assert dup_same_vendor.status_code == 409

    same_invoice_other_vendor = client.post(
        f"{PREFIX}/procurements",
        json={"vendor_id": vendor2["id"], "invoice_reference": "INV-2026-01"},
    )
    assert same_invoice_other_vendor.status_code == 201

    laptops = category(client, name="Laptops", attribute_profile="computer")
    loc = location(client)
    emp = person(client, "007")

    # Shared procurement across two assets with distinct cost/warranty & atomic initial allocation
    a1 = register(
        client,
        laptops["id"],
        asset_code="LAP-PROC-001",
        ownership="UpThink",
        procurement_id=proc1["id"],
        purchase_date="2026-03-01",
        purchase_cost="45000.00",
        currency="INR",
        tax_basis="excl_gst",
        warranty_expiry="2029-03-01",
        inventory_location_id=loc["id"],
        initial_allocation={"person_id": emp["id"], "assigned_at": "2026-03-05"},
    )
    assert a1.status_code == 201, a1.text
    a1 = a1.json()
    assert a1["status"] == "in_use"
    assert a1["holder_id"] == emp["id"]
    assert a1["vendor_id"] == vendor1["id"]
    assert a1["invoice_reference"] == "INV-2026-01"
    assert a1["ownership"] == "UpThink"

    a2 = register(
        client,
        laptops["id"],
        asset_code="LAP-PROC-002",
        ownership="UpThink",
        procurement_id=proc1["id"],
        purchase_date="2026-03-01",
        purchase_cost="62000.00",
        currency="INR",
        tax_basis="excl_gst",
        warranty_expiry="2030-03-01",
    )
    assert a2.status_code == 201, a2.text
    a2 = a2.json()
    assert a2["purchase_cost"] == "62000.00"
    assert a2["warranty_expiry"] == "2030-03-01"

    filtered = client.get(
        f"{PREFIX}/assets", params={"vendor_id": vendor1["id"]}
    ).json()
    assert {item["asset_code"] for item in filtered["items"]} == {
        "LAP-PROC-001",
        "LAP-PROC-002",
    }


def test_spreadsheet_roundtrip_legacy_procurement_approval_and_stale_preview(client):
    broad = client.post(
        f"{PREFIX}/categories",
        json={"name": "IT Hardware", "attribute_profile": "general"},
    ).json()
    subcat = client.post(
        f"{PREFIX}/categories",
        json={
            "name": "Displays",
            "parent_id": broad["id"],
            "attribute_profile": "monitor",
        },
    ).json()
    model = client.post(
        f"{PREFIX}/asset-models",
        json={
            "category_id": subcat["id"],
            "manufacturer": "Dell",
            "name": "P2422H",
            "suggested_name": "Dell 24in Monitor",
            "default_attributes": {"screen_size_inches": 24, "resolution": "1920x1080"},
        },
    ).json()

    rows = [
        [
            "Asset code",
            "Asset name",
            "Broad category",
            "Category",
            "Catalog model",
            "Ownership",
            "Vendor",
            "Invoice reference",
            "Purchase date",
            "Purchase cost",
            "Currency",
            "Tax basis",
            "Warranty expiry",
        ],
        [
            "MON-IMP-001",
            "",
            "IT Hardware",
            "Displays",
            "Dell P2422H",
            "UpThink",
            "Horizon Displays Ltd",
            "HD-INV-100",
            "2026-04-01",
            "15000.00",
            "INR",
            "Excl. GST",
            "2029-04-01",
        ],
    ]
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)

    upload = client.post(
        f"{PREFIX}/imports",
        params={"filename": "monitors.csv"},
        content=buf.getvalue().encode("utf-8"),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    job = upload.json()

    # Missing vendor must be explicitly created or mapped first
    missing_vendor = client.post(
        f"{PREFIX}/imports/{job['id']}/preview",
        json={
            "target": "assets",
            "worksheet": "CSV",
            "header_row": 1,
            "mapping": {
                1: "asset_code",
                2: "name",
                3: "broad_category",
                4: "category_id",
                5: "model_id",
                6: "ownership",
                7: "vendor",
                8: "invoice_reference",
                9: "purchase_date",
                10: "purchase_cost",
                11: "currency",
                12: "tax_basis",
                13: "warranty_expiry",
            },
            "approve_new_procurements": True,
        },
    )
    assert missing_vendor.status_code == 200, missing_vendor.text
    assert missing_vendor.json()["counts"]["invalid"] == 1

    # Explicitly create the vendor, then test procurement approval
    assert (
        client.post(
            f"{PREFIX}/vendors", json={"name": "Horizon Displays Ltd"}
        ).status_code
        == 201
    )

    # Without approve_new_procurements, missing invoice/procurement is rejected
    unapproved = client.post(
        f"{PREFIX}/imports/{job['id']}/preview",
        json={
            "target": "assets",
            "worksheet": "CSV",
            "header_row": 1,
            "mapping": {
                1: "asset_code",
                2: "name",
                3: "broad_category",
                4: "category_id",
                5: "model_id",
                6: "ownership",
                7: "vendor",
                8: "invoice_reference",
                9: "purchase_date",
                10: "purchase_cost",
                11: "currency",
                12: "tax_basis",
                13: "warranty_expiry",
            },
            "approve_new_procurements": False,
        },
    )
    assert unapproved.status_code == 200, unapproved.text
    assert unapproved.json()["counts"]["invalid"] == 1

    # With approve_new_procurements=True, preview succeeds and populates model defaults
    approved = client.post(
        f"{PREFIX}/imports/{job['id']}/preview",
        json={
            "target": "assets",
            "worksheet": "CSV",
            "header_row": 1,
            "mapping": {
                1: "asset_code",
                2: "name",
                3: "broad_category",
                4: "category_id",
                5: "model_id",
                6: "ownership",
                7: "vendor",
                8: "invoice_reference",
                9: "purchase_date",
                10: "purchase_cost",
                11: "currency",
                12: "tax_basis",
                13: "warranty_expiry",
            },
            "approve_new_procurements": True,
        },
    )
    assert approved.status_code == 200, approved.text
    preview_job = approved.json()
    assert preview_job["counts"]["new"] == 1

    # Editing referenced model makes preview stale!
    bumped = client.patch(
        f"{PREFIX}/asset-models/{model['id']}",
        json={
            "version": model["version"],
            "category_id": subcat["id"],
            "manufacturer": "Dell",
            "name": "P2422H",
            "suggested_name": "Dell 24in Monitor",
            "default_attributes": {"screen_size_inches": 24, "resolution": "1920x1080"},
            "notes": "Updated after preview",
        },
    )
    assert bumped.status_code == 200
    stale_exec = client.post(
        f"{PREFIX}/imports/{job['id']}/execute",
        json={"preview_token": preview_job["preview_token"], "mode": "strict"},
    )
    assert stale_exec.status_code == 409

    # Revalidate preview and apply
    repreview = client.post(
        f"{PREFIX}/imports/{job['id']}/preview",
        json={
            "target": "assets",
            "worksheet": "CSV",
            "header_row": 1,
            "mapping": {
                1: "asset_code",
                2: "name",
                3: "broad_category",
                4: "category_id",
                5: "model_id",
                6: "ownership",
                7: "vendor",
                8: "invoice_reference",
                9: "purchase_date",
                10: "purchase_cost",
                11: "currency",
                12: "tax_basis",
                13: "warranty_expiry",
            },
            "approve_new_procurements": True,
        },
    ).json()
    applied = client.post(
        f"{PREFIX}/imports/{job['id']}/execute",
        json={"preview_token": repreview["preview_token"], "mode": "strict"},
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["counts"]["created"] == 1

    imported_asset = client.get(f"{PREFIX}/assets", params={"q": "MON-IMP-001"}).json()[
        "items"
    ][0]
    detail = client.get(f"{PREFIX}/assets/{imported_asset['id']}").json()
    assert detail["name"] == "Dell 24in Monitor"
    assert detail["custom_attributes"] == {
        "screen_size_inches": 24,
        "resolution": "1920x1080",
    }
    assert detail["vendor_name"] == "Horizon Displays Ltd"
    assert detail["invoice_reference"] == "HD-INV-100"
    assert detail["tax_basis"] == "excl_gst"

    # Compare roundtrip vs legacy XLSX export layouts
    rt_export = client.post(
        f"{PREFIX}/assets/export",
        json={"format": "xlsx", "scope": "active", "layout": "roundtrip"},
    )
    assert rt_export.status_code == 200
    rt_headers = list(load_workbook(io.BytesIO(rt_export.content)).active.values)[0]
    for col in (
        "Broad category",
        "Catalog model",
        "Ownership",
        "Vendor",
        "Invoice reference",
        "Tax basis",
    ):
        assert col in rt_headers

    leg_export = client.post(
        f"{PREFIX}/assets/export",
        json={"format": "xlsx", "scope": "active", "layout": "legacy"},
    )
    assert leg_export.status_code == 200
    leg_headers = list(load_workbook(io.BytesIO(leg_export.content)).active.values)[0]
    assert "Asset code" in leg_headers
    assert "Catalog model" not in leg_headers


def test_concurrent_catalog_operations_and_runtime_grants(client):
    parent = category(client, name="Network Equipment")

    def create_child(idx: int):
        return client.post(
            f"{PREFIX}/categories",
            json={"name": f"Switch Tier {idx % 2}", "parent_id": parent["id"]},
        ).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(create_child, range(4)))
    assert results.count(201) == 2
    assert results.count(409) == 2

    settings = load_settings()
    db = create_engine(settings.database_url)
    try:
        with db.connect() as connection:
            perms = connection.execute(
                text("""
                SELECT has_table_privilege('asset_models', 'INSERT'),
                    has_table_privilege('asset_models', 'DELETE'),
                    has_table_privilege('vendors', 'DELETE'),
                    has_table_privilege('procurements', 'DELETE')
            """)
            ).one()
            assert tuple(perms) == (True, False, False, False)
    finally:
        db.dispose()


def test_historical_custody_unknown_dates_and_lifecycle(client):
    laptops = category(client, name="Historical Laptops", attribute_profile="computer")
    e1 = person(client, "101")
    e2 = person(client, "102")
    plain_asset = register(client, laptops["id"], asset_code="HIST-PLAIN-1").json()

    # Ordinary allocation API continues to enforce explicit assignment date
    assert (
        client.post(
            f"{PREFIX}/allocations",
            json={
                "action": "assign",
                "asset_id": plain_asset["id"],
                "version": plain_asset["version"],
                "person_id": e1["id"],
                "date": None,
                "date_precision": "unknown",
                "source_provenance": "manual",
            },
        ).status_code
        == 422
    )
    assert (
        register(
            client,
            laptops["id"],
            asset_code="HIST-PLAIN-2",
            initial_allocation={"person_id": e1["id"], "assigned_at": None},
        ).status_code
        == 422
    )

    # Historical import without allow_unknown_assignment_dates rejects blank date
    buf = io.StringIO()
    csv.writer(buf).writerows(
        [
            [
                "Asset code",
                "Asset name",
                "Category",
                "Employee reference",
                "Assignment date",
            ],
            [
                "HIST-IMP-1",
                "Historical Latitude",
                laptops["name"],
                e1["person_code"],
                "",
            ],
        ]
    )
    job = client.post(
        f"{PREFIX}/imports",
        params={"filename": "hist.csv"},
        content=buf.getvalue().encode("utf-8"),
        headers={"Content-Type": "application/octet-stream"},
    ).json()

    rejected = client.post(
        f"{PREFIX}/imports/{job['id']}/preview",
        json={
            "target": "assets",
            "worksheet": "CSV",
            "header_row": 1,
            "mapping": {
                1: "asset_code",
                2: "name",
                3: "category_id",
                4: "employee",
                5: "assigned_at",
            },
            "apply_assignments": True,
            "allow_unknown_assignment_dates": False,
        },
    ).json()
    assert rejected["counts"]["invalid"] == 1

    # Opting into allow_unknown_assignment_dates succeeds with provenance and observed_at
    approved = client.post(
        f"{PREFIX}/imports/{job['id']}/preview",
        json={
            "target": "assets",
            "worksheet": "CSV",
            "header_row": 1,
            "mapping": {
                1: "asset_code",
                2: "name",
                3: "category_id",
                4: "employee",
                5: "assigned_at",
            },
            "apply_assignments": True,
            "allow_unknown_assignment_dates": True,
            "evidence_observed_at": "2026-11-13",
        },
    ).json()
    assert approved["counts"]["new"] == 1
    applied = client.post(
        f"{PREFIX}/imports/{job['id']}/execute",
        json={"preview_token": approved["preview_token"], "mode": "strict"},
    )
    assert applied.status_code == 200, applied.text

    asset = client.get(f"{PREFIX}/assets", params={"q": "HIST-IMP-1"}).json()["items"][
        0
    ]
    assert asset["status"] == "in_use"
    assert asset["holder_id"] == e1["id"]
    assert asset["holder_assigned_at"] is None
    assert asset["holder_assigned_at_precision"] == "unknown"

    allocs = client.get(
        f"{PREFIX}/allocations", params={"asset_id": asset["id"], "view": "history"}
    ).json()["items"]
    assert len(allocs) == 1
    assert allocs[0]["assigned_at"] is None
    assert allocs[0]["assigned_at_precision"] == "unknown"
    assert allocs[0]["observed_at"] == "2026-11-13"
    assert allocs[0]["source_provenance"] == "CSV row 2"

    # Concurrent duplicate assign & archive of held asset both rejected 409
    assert (
        client.post(
            f"{PREFIX}/assets/{asset['id']}/archive", json={"version": asset["version"]}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{PREFIX}/allocations",
            json={
                "action": "assign",
                "asset_id": asset["id"],
                "version": asset["version"],
                "person_id": e2["id"],
                "date": "2026-12-18",
            },
        ).status_code
        == 409
    )

    # Transfer and return undated allocation with real dates cleanly
    xfer = client.post(
        f"{PREFIX}/allocations",
        json={
            "action": "transfer",
            "asset_id": asset["id"],
            "version": asset["version"],
            "allocation_version": asset["allocation_version"],
            "person_id": e2["id"],
            "date": "2026-12-18",
            "condition": "good",
        },
    )
    assert xfer.status_code == 200, xfer.text
    xfer_row = xfer.json()
    assert xfer_row["assigned_at"] == "2026-12-18"
    assert xfer_row["assigned_at_precision"] == "exact"

    ret = client.post(
        f"{PREFIX}/allocations",
        json={
            "action": "return",
            "asset_id": asset["id"],
            "version": xfer_row["asset_version"],
            "allocation_version": xfer_row["version"],
            "person_id": e2["id"],
            "date": "2026-12-19",
            "condition": "good",
            "resulting_status": "available",
        },
    )
    assert ret.status_code == 200, ret.text
    hist = client.get(
        f"{PREFIX}/allocations", params={"asset_id": asset["id"], "view": "history"}
    ).json()["items"]
    assert len(hist) == 2
    assert hist[0]["assigned_at"] == "2026-12-18"
    assert hist[1]["assigned_at"] is None
    assert hist[1]["returned_at"] == "2026-12-18"
    assert hist[1]["disposition"] == "transferred"

    # Export XLSX handles undated active allocation cleanly
    re_asset = register(client, laptops["id"], asset_code="HIST-EXP-1").json()
    rt = client.post(
        f"{PREFIX}/assets/export",
        json={"format": "xlsx", "scope": "active", "layout": "roundtrip"},
    )
    assert rt.status_code == 200
    assert re_asset["asset_code"] == "HIST-EXP-1"
