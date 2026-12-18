from collections import defaultdict
from io import BytesIO

from psycopg.types.json import Jsonb
from pydantic import ValidationError
from sqlalchemy import text

from app.assets.store import problem
from app.licenses.models import EntitlementInput, Terms, sensitive
from app.spreadsheets.files import MAX_ROWS, SpreadsheetError, rows, spreadsheet
from app.spreadsheets.models import ImportRow, token
from app.spreadsheets.preview import RowError, convert, row_has_content

PRODUCT_COLUMNS = ("publisher", "name", "edition", "product_version")
RESTRICTED = {
    "licensekey",
    "serialkey",
    "productkey",
    "activationkey",
    "activationsecret",
    "activationcode",
    "password",
    "secret",
    "token",
    "apikey",
    "privatekey",
}


def check_source(value):
    if isinstance(value, str) and (token(value) in RESTRICTED or sensitive(value)):
        raise SpreadsheetError(
            "Upload a metadata-only file. Keep license keys and activation secrets in Credentials."
        )


def verify_source(file, filename):
    check_source(filename.rsplit(".", 1)[0])
    with spreadsheet(file, filename) as sheets:
        for name, sheet in sheets.items():
            check_source(name)
            for _, cells in rows(sheet):
                for cell in cells:
                    check_source(cell.value)


def validate_rows(connection, source, filename, definition):
    if "reference" not in definition.mapping.values():
        raise SpreadsheetError(
            "Map an entitlement reference to match or create licenses."
        )
    results = {}
    entries = {}
    references = defaultdict(list)
    with spreadsheet(BytesIO(source), filename) as sheets:
        if definition.worksheet not in sheets:
            raise SpreadsheetError("Choose a worksheet from this upload.")
        header_found = False
        for number, cells in rows(sheets[definition.worksheet]):
            if number == definition.header_row:
                header_found = row_has_content(cells)
            if number <= definition.header_row or not row_has_content(cells):
                continue
            if len(entries) + len(results) >= MAX_ROWS:
                raise SpreadsheetError(
                    f"An import can contain at most {MAX_ROWS:,} rows."
                )
            if number in definition.skip_rows:
                results[number] = ImportRow(
                    source_row=number,
                    category="skipped",
                    reason="Skipped during review.",
                )
                continue
            values = {}
            try:
                for position, field in definition.mapping.items():
                    if position > len(cells):
                        continue
                    cell = cells[position - 1]
                    value = convert(
                        "asset_code" if field == "reference" else field,
                        cell,
                        definition.nexus_csv,
                    )
                    if value is not None:
                        values[field] = value
                reference = values.get("reference", "").strip()
                if not reference:
                    raise RowError("reference", "Enter an entitlement reference.")
                values["reference"] = reference
            except RowError as error:
                results[number] = ImportRow(
                    source_row=number,
                    category="invalid",
                    field=error.field,
                    reason=str(error),
                )
            else:
                entries[number] = values
                references[reference.lower()].append(number)
    if not header_found:
        raise SpreadsheetError("Choose a non-empty header row.")

    existing = {
        row["reference"].lower(): row
        for row in connection.execute(
            text(
                "SELECT * FROM license_entitlements WHERE lower(reference)=ANY(:references)"
            ),
            {"references": list(references)},
        ).mappings()
    }
    publishers = sorted(
        {
            item["publisher"].lower()
            for item in entries.values()
            if item.get("publisher")
        }
    )
    catalog = {
        tuple(row[field].lower() for field in PRODUCT_COLUMNS): row
        for row in connection.execute(
            text(
                "SELECT * FROM software_products WHERE lower(publisher)=ANY(:publishers)"
            ),
            {"publishers": publishers},
        ).mappings()
    }
    previous_products = {
        row["id"]: row
        for row in connection.execute(
            text("SELECT * FROM software_products WHERE id=ANY(:ids)"),
            {"ids": list({row["product_id"] for row in existing.values()})},
        ).mappings()
    }
    used_models = set(
        connection.execute(
            text(
                "SELECT DISTINCT entitlement_id FROM license_allocations WHERE entitlement_id=ANY(:ids)"
            ),
            {"ids": [row["id"] for row in existing.values()]},
        ).scalars()
    )

    for number, values in entries.items():
        reference = values["reference"]
        before = existing.get(reference.lower())
        current = (
            {field: before[field] for field in EntitlementInput.model_fields}
            if before
            else {}
        )
        old_values = EntitlementInput.model_validate(current) if before else None
        catalog_values = tuple(values.pop(field, "") for field in PRODUCT_COLUMNS)
        product = None
        context = {
            "source_row": number,
            "asset_id": before["id"] if before else None,
            "version": before["version"] if before else None,
        }
        try:
            if len(references[reference.lower()]) > 1:
                results[number] = ImportRow(
                    **context,
                    category="conflict",
                    field="reference",
                    reason="The reference appears more than once. Keep the current row and skip the other snapshots.",
                )
                continue
            if any(catalog_values):
                product = catalog.get(tuple(value.lower() for value in catalog_values))
                if not product or product["archived_at"]:
                    raise RowError(
                        "name",
                        "Match an active catalog product by publisher, name, edition and version.",
                    )
                values["product_id"] = product["id"]
            if before:
                values["reference"] = before["reference"]
                if before["archived_at"]:
                    raise RowError(
                        "reference",
                        "Restore this entitlement before importing changes.",
                    )
                if (
                    "effective_on" in values
                    and before["effective_on"]
                    and values["effective_on"] < before["effective_on"].isoformat()
                ):
                    raise RowError(
                        "effective_on",
                        "This row predates the current entitlement period. Exclude historical snapshots.",
                    )
            validated = EntitlementInput.model_validate(current | values)
            if (
                before
                and validated.quantity is not None
                and validated.quantity < before["allocated"]
            ):
                raise RowError(
                    "quantity",
                    "Purchased capacity is below the current assigned count.",
                )
            if (
                before
                and validated.allocation_model != before["allocation_model"]
                and before["id"] in used_models
            ):
                raise RowError(
                    "allocation_model",
                    "The allocation model is fixed once assignment history exists.",
                )
        except RowError as error:
            results[number] = ImportRow(
                **context, category="invalid", field=error.field, reason=str(error)
            )
        except ValidationError as error:
            errors = error.errors(
                include_input=False, include_context=False, include_url=False
            )
            field = next(iter(errors[0]["loc"]), "reference")
            results[number] = ImportRow(
                **context,
                category="invalid",
                field=field,
                reason="Enter valid license metadata. New entitlements require a catalog product, license type and allocation model.",
            )
        else:
            changes = validated.model_dump(mode="json", exclude={"credential_id"})
            previous = (
                old_values.model_dump(mode="json", exclude={"credential_id"})
                if old_values
                else None
            )
            selected_product = product or previous_products[validated.product_id]
            product_label = " / ".join(
                selected_product[key]
                for key in PRODUCT_COLUMNS
                if selected_product[key]
            )
            if previous is not None:
                previous_product = previous_products[before["product_id"]]
                previous["product"] = " / ".join(
                    previous_product[key]
                    for key in PRODUCT_COLUMNS
                    if previous_product[key]
                )
            results[number] = ImportRow(
                **context,
                asset_code=validated.reference,
                category="new"
                if not before
                else "unchanged"
                if old_values == validated
                else "update",
                changes=changes
                | {
                    "product_revision": selected_product["version"],
                    "product": product_label,
                },
                before=previous,
            )
    return [results[number] for number in sorted(results)]


def apply_batch(connection, batch, actor, import_id, *, update=False):
    expected = {
        (row["changes"]["product_id"], row["changes"]["product_revision"])
        for row in batch
    }
    found = connection.execute(
        text("""SELECT id::text, version FROM software_products
            WHERE id=ANY(CAST(:ids AS uuid[])) AND archived_at IS NULL ORDER BY id FOR SHARE"""),
        {"ids": sorted({id for id, _ in expected})},
    ).tuples()
    if set(found) != expected:
        raise problem(
            409,
            "stale_product",
            "A mapped software product changed. Validate the import again.",
        )

    fields = [
        field for field in EntitlementInput.model_fields if field != "credential_id"
    ]
    records = []
    for row in batch:
        changes = row["changes"]
        metadata = {field: changes[field] for field in fields}
        details = {"import_id": str(import_id)}
        if update:
            metadata["id"] = str(row["asset_id"])
            previous = {field: row["before"][field] for field in Terms.model_fields}
            current = {field: changes[field] for field in Terms.model_fields}
            if previous != current:
                details.update(previous=previous, current=current)
        records.append({"metadata": metadata, "details": details})

    if update:
        assignments = ", ".join(
            f"{field}=i.{field}" for field in fields if field != "reference"
        )
        save = f"""UPDATE license_entitlements e SET {assignments}, version=e.version+1
            FROM incoming i WHERE e.id=i.id RETURNING e.id, e.reference"""
    else:
        save = f"""INSERT INTO license_entitlements ({", ".join(fields)})
            SELECT {", ".join(fields)} FROM incoming RETURNING id, reference"""
    connection.execute(
        text(f"""
            WITH incoming AS (
                SELECT e.*, r.details FROM jsonb_to_recordset(:records) AS r(metadata jsonb, details jsonb)
                CROSS JOIN LATERAL jsonb_populate_record(NULL::license_entitlements, r.metadata) e
            ), saved AS ({save})
            INSERT INTO license_events (entitlement_id, actor_id, action, details)
            SELECT s.id, :actor, 'imported', i.details
            FROM saved s JOIN incoming i USING (reference)
        """),
        {"records": Jsonb(records), "actor": actor},
    )
