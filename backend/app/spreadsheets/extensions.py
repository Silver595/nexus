"""Plan typed inventory changes and apply them through the existing services."""

import re
from collections import defaultdict
from datetime import date
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import text

from app.assets import stock, store
from app.assets.definitions import valid_value
from app.assets.models import AssetCreate, AssetPatch
from app.people import allocations
from app.people.models import AssetSelection, Movement
from app.people.store import LOCATION_PATHS


class RowError(ValueError):
    def __init__(self, field, message):
        self.field = field
        super().__init__(message)


SOURCE_FIELDS = (
    "stock_quantity",
    "stock_location",
    "employee",
    "assigned_at",
    "tracking_mode",
    "stock_reference",
    "broad_category",
    "model_id",
    "vendor",
    "invoice_reference",
)


def read_references(connection, parsed, definition):
    indexes = {
        "employee_labels": {},
        "models_by_id": {},
        "models_by_key": defaultdict(set),
        "vendors": defaultdict(set),
        "procurements": {},
    }
    for field, aliases, query in (
        (
            "stock_location",
            definition.location_aliases,
            LOCATION_PATHS
            + """
            SELECT l.id, lower(l.name), lower(p.path) FROM locations l JOIN location_paths p ON p.id=l.id
            WHERE l.archived_at IS NULL AND (l.id=ANY(:ids) OR lower(l.name)=ANY(:labels) OR lower(p.path)=ANY(:labels))
        """,
        ),
        (
            "employee",
            definition.employee_aliases,
            """
            SELECT id, lower(person_code), lower(full_name) FROM people WHERE status='active' AND archived_at IS NULL
            AND (id=ANY(:ids) OR lower(person_code)=ANY(:labels) OR lower(full_name)=ANY(:labels))
        """,
        ),
    ):
        labels = {values[field].lower() for _, values, *_ in parsed if field in values}
        found, available = defaultdict(set), set()
        if labels:
            for id, short, full in connection.execute(
                text(query), {"ids": list(aliases.values()), "labels": list(labels)}
            ):
                available.add(id)
                if field == "employee":
                    indexes["employee_labels"][id] = short
                for label in (short, full, str(id)):
                    found[label].add(id)
            for label, id in aliases.items():
                found[label.strip().lower()] = {id} if id in available else set()
        indexes[field] = found
    if (
        any("model_id" in values for _, values, *_ in parsed)
        or definition.model_aliases
    ):
        for row in connection.execute(
            text("""
                SELECT id, category_id, manufacturer, manufacturer_key, name, name_key,
                    suggested_name, default_attributes, default_field_values, version
                FROM asset_models WHERE archived_at IS NULL
            """)
        ).mappings():
            indexes["models_by_id"][row["id"]] = row
            cat = row["category_id"]
            indexes["models_by_key"][(cat, row["name_key"])].add(row["id"])
            if row["manufacturer_key"]:
                indexes["models_by_key"][
                    (cat, f"{row['manufacturer_key']} {row['name_key']}")
                ].add(row["id"])
                indexes["models_by_key"][
                    (cat, row["manufacturer_key"], row["name_key"])
                ].add(row["id"])
        for label, model_id in definition.model_aliases.items():
            key_label = " ".join(label.lower().split())
            if model_id in indexes["models_by_id"]:
                indexes["models_by_key"][("alias", key_label)] = {model_id}
            else:
                indexes["models_by_key"][("alias", key_label)] = set()
    if (
        any(
            "vendor" in values or "invoice_reference" in values
            for _, values, *_ in parsed
        )
        or definition.vendor_aliases
    ):
        vendor_map = indexes["vendors"]
        available_vendors = set()
        for row in connection.execute(
            text(
                "SELECT id, lower(btrim(regexp_replace(name, '[[:space:]]+', ' ', 'g'))) AS name_key FROM vendors WHERE archived_at IS NULL"
            )
        ).mappings():
            available_vendors.add(row["id"])
            vendor_map[row["name_key"]].add(row["id"])
        for label, vendor_id in definition.vendor_aliases.items():
            key_label = " ".join(label.lower().split())
            vendor_map[key_label] = (
                {vendor_id} if vendor_id in available_vendors else set()
            )
        for row in connection.execute(
            text("""
                SELECT id, vendor_id,
                    lower(btrim(regexp_replace(invoice_reference, '[[:space:]]+', ' ', 'g'))) AS invoice_key,
                    invoice_reference, purchase_date, currency, tax_basis, version
                FROM procurements WHERE archived_at IS NULL
            """)
        ).mappings():
            indexes["procurements"][(row["vendor_id"], row["invoice_key"])] = row
    return indexes


def model_plan(data, combined, previous, references, categories, versions):
    raw = data.get("model_id")
    if not raw:
        return
    category_id = combined.get("category_id")
    if not category_id:
        raise RowError(
            "model_id", "Select a category before resolving a catalog model."
        )
    norm = " ".join(raw.lower().split())
    matches = references["models_by_key"].get(("alias", norm))
    if matches is None:
        maker = " ".join((combined.get("manufacturer") or "").lower().split())
        matches = (
            references["models_by_key"].get((category_id, maker, norm))
            if maker
            else None
        ) or references["models_by_key"].get((category_id, norm), set())
    if len(matches) > 1:
        raise RowError(
            "model_id",
            "Multiple catalog models match. Map this value to a specific model.",
        )
    if len(matches) != 1:
        raise RowError("model_id", "Create or map this catalog model before importing.")
    model_id = next(iter(matches))
    model = references["models_by_id"][model_id]
    if model["category_id"] != category_id:
        raise RowError(
            "model_id", "The mapped catalog model belongs to a different category."
        )
    combined["model_id"] = model_id
    versions["models"][str(model_id)] = model["version"]
    if not previous:
        if not combined.get("manufacturer") and model["manufacturer"]:
            combined["manufacturer"] = model["manufacturer"]
        if not combined.get("model"):
            combined["model"] = model["name"]
        if not combined.get("name") and model["suggested_name"]:
            combined["name"] = model["suggested_name"]
        if model["default_attributes"]:
            combined["custom_attributes"] = model["default_attributes"] | combined.get(
                "custom_attributes", {}
            )
        if model["default_field_values"]:
            combined["field_values"] = model["default_field_values"] | combined.get(
                "field_values", {}
            )


def procurement_plan(definition, data, combined, references, versions):
    vendor_raw = data.get("vendor")
    invoice_raw = data.get("invoice_reference")
    if not vendor_raw and not invoice_raw:
        return None
    if invoice_raw and not vendor_raw:
        raise RowError("vendor", "Supply a vendor alongside an invoice reference.")
    if vendor_raw and not invoice_raw:
        raise RowError(
            "invoice_reference",
            "Supply an invoice reference to link a procurement record, or exclude the vendor column.",
        )
    vendor_norm = " ".join(vendor_raw.lower().split())
    vendor_matches = references["vendors"].get(vendor_norm, set())
    if len(vendor_matches) != 1:
        raise RowError(
            "vendor", "Create or map this vendor to one active record before importing."
        )
    vendor_id = next(iter(vendor_matches))
    invoice_clean = " ".join(invoice_raw.split())
    invoice_norm = invoice_clean.lower()
    existing = references["procurements"].get((vendor_id, invoice_norm))
    if existing is not None:
        combined["procurement_id"] = existing["id"]
        versions["procurements"][str(existing["id"])] = existing["version"]
        if not combined.get("purchase_date") and existing["purchase_date"]:
            combined["purchase_date"] = existing["purchase_date"]
        if not combined.get("currency") and existing["currency"]:
            combined["currency"] = existing["currency"]
        if not combined.get("tax_basis") and existing["tax_basis"]:
            combined["tax_basis"] = existing["tax_basis"]
        return None
    if not definition.approve_new_procurements:
        raise RowError(
            "invoice_reference",
            "Approve creating new procurement records or create this procurement record first.",
        )
    return {
        "vendor_id": str(vendor_id),
        "invoice_reference": invoice_clean,
        "purchase_date": combined.get("purchase_date").isoformat()
        if hasattr(combined.get("purchase_date"), "isoformat")
        else combined.get("purchase_date"),
        "currency": combined.get("currency"),
        "tax_basis": combined.get("tax_basis"),
    }


def resolve(indexes, field, source):
    matches = indexes[field].get(source.lower(), set())
    if len(matches) != 1:
        raise RowError(field, "Map this value to one active record or exclude the row.")
    return next(iter(matches))


def typed_values(columns, fields, existing, clear):
    values = dict(existing)
    by_key = {field.key: field for field in fields if not field.retired_at}
    for key in clear:
        if key.startswith("field."):
            name = key[6:]
            if name not in by_key:
                raise RowError(
                    key,
                    "This column does not match an active field in the selected category.",
                )
            values.pop(name, None)
    for key, raw in columns.items():
        field = by_key.get(key)
        if field is None:
            raise RowError(
                f"field.{key}",
                "This column does not match an active field in the selected category.",
            )
        if field.kind == "integer" and re.fullmatch(r"-?[0-9]{1,10}", raw):
            raw = int(raw)
        elif field.kind == "boolean":
            raw = {"yes": True, "true": True, "no": False, "false": False}.get(
                raw.lower(), raw
            )
        if not valid_value(field.kind, field.rules, raw):
            raise RowError(
                f"field.{key}",
                "Enter a value valid for this field's configured type and limits.",
            )
        values[key] = raw
    return values


def stock_plan(
    connection, definition, data, combined, previous, mode, references, checksum, number
):
    if data.get("tracking_mode", mode).lower() != mode:
        raise RowError(
            "tracking_mode",
            "Tracking mode must match the category and existing record.",
        )
    raw_location = data.get("stock_location")
    raw_quantity = data.get("stock_quantity")
    if mode != "quantity":
        if raw_quantity is not None or combined.get("stock_key"):
            raise RowError(
                "stock_quantity", "Only quantity-tracked records accept stock fields."
            )
        if raw_location:
            combined["inventory_location_id"] = resolve(
                references, "stock_location", raw_location
            )
        return None
    if data.get("employee") or data.get("assigned_at"):
        raise RowError(
            "employee",
            "Quantity records use stock movements and have no individual custody.",
        )
    if raw_location:
        location = resolve(references, "stock_location", raw_location)
        if previous and previous["stock_location_id"] != location:
            raise RowError(
                "stock_location",
                "Use a separate stock record at the receiving location.",
            )
        combined["stock_location_id"] = location
    if (
        previous
        and (combined.get("stock_key") or "").lower() != previous["stock_key"].lower()
    ):
        raise RowError(
            "stock_key", "The stock item key is fixed for an existing record."
        )
    if not previous and not definition.stock_mode:
        raise RowError(
            "stock_quantity", "Choose how this worksheet handles stock quantities."
        )
    if raw_quantity is None:
        return None
    if not definition.stock_mode or not re.fullmatch(r"[0-9]{1,10}", raw_quantity):
        raise RowError(
            "stock_quantity",
            "Choose a stock operation and enter a whole, nonnegative quantity.",
        )
    quantity = int(raw_quantity)
    balance = previous["stock_quantity"] if previous else 0
    if quantity > 2147483647:
        raise RowError(
            "stock_quantity", "Stock quantity is outside the supported range."
        )
    if definition.stock_mode == "initialize" and previous and quantity != balance:
        raise RowError(
            "stock_quantity",
            "Initial stock cannot change an existing balance. Choose an explicit balance adjustment.",
        )
    addition = definition.stock_mode == "addition"
    reference = data.get("stock_reference")
    if addition and (
        not reference or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", reference)
    ):
        raise RowError(
            "stock_reference",
            "Stock additions need a stable movement reference (letters, digits, dot, dash or underscore).",
        )
    code = str(combined.get("asset_code", "")).lower()
    identity = (
        f"addition:{previous['id'] if previous else code}:{reference}"
        if addition
        else f"{checksum}:{definition.worksheet}:{number}:{balance}:{quantity}"
    )
    if addition and not previous:
        raise RowError("stock_quantity", "Use initial stock for a new quantity record.")
    operation_id = uuid5(NAMESPACE_URL, "nexus:spreadsheet:" + identity)
    delta = quantity if addition else quantity - balance
    if addition and previous:
        saved = connection.execute(
            text("SELECT delta FROM asset_stock_movements WHERE id=:id"),
            {"id": operation_id},
        ).scalar_one_or_none()
        if saved is not None:
            if saved != delta:
                raise RowError(
                    "stock_reference",
                    "That movement reference was already applied with a different quantity.",
                )
            return None
    if not 0 <= balance + delta <= 2147483647 or abs(delta) > 1000000000:
        raise RowError(
            "stock_quantity",
            "The resulting balance or movement is outside the supported range.",
        )
    if not delta:
        return None
    return {
        "operation_id": str(operation_id),
        "delta": delta,
        "before": balance,
        "after": balance + delta,
        "kind": "addition" if addition or not previous else "adjustment",
    }


def assignment_plan(
    definition, data, combined, current, references, *, row_number: int | None = None
):
    employee = data.get("employee")
    if not employee:
        return None
    id = resolve(references, "employee", employee)
    if current and current["person_id"] == id:
        return None
    if not definition.apply_assignments:
        raise RowError(
            "employee", "Enable explicit assignment changes or exclude this column."
        )
    raw_date = (data.get("assigned_at") or "").strip()
    if raw_date:
        try:
            assigned = date.fromisoformat(raw_date)
        except ValueError:
            raise RowError(
                "assigned_at", "Supply an explicit assignment date in YYYY-MM-DD form."
            ) from None
        if (
            current
            and current["assigned_at"] is not None
            and assigned < current["assigned_at"]
        ):
            raise RowError(
                "assigned_at", "A transfer date cannot precede the current assignment."
            )
        date_val: str | None = assigned.isoformat()
        precision = "exact"
    elif (
        definition.allow_unknown_assignment_dates
        and current is None
        and row_number is not None
    ):
        date_val = None
        precision = "unknown"
    else:
        raise RowError(
            "assigned_at", "Supply an explicit assignment date in YYYY-MM-DD form."
        )
    if combined.get("status", "available") not in {
        "available",
        "in_use",
    } or combined.get("condition") in {"damaged", "non_functional"}:
        raise RowError(
            "employee",
            "Assignments require an available asset in usable condition, or a transfer from its current holder.",
        )
    combined["status"] = "in_use" if current else "available"
    plan = {
        "person_id": str(id),
        "employee_code": references["employee_labels"].get(id),
        "date": date_val,
        "date_precision": precision,
        "action": "transfer" if current else "assign",
        "allocation_version": current["version"] if current else None,
    }
    if precision == "unknown":
        plan["observed_at"] = (
            definition.evidence_observed_at.isoformat()
            if definition.evidence_observed_at
            else None
        )
        plan["source_provenance"] = f"{definition.worksheet} row {row_number}"
    return plan


def apply_with_operations(connection, row, actor, import_id):
    data = dict(row["changes"])
    movement = data.pop("stock_movement", None)
    assignment = data.pop("assignment", None)
    procurement = data.pop("procurement_create", None)
    stock_record = data.pop("quantity_record", False)
    if procurement:
        connection.execute(
            text("""
                INSERT INTO procurements (vendor_id, invoice_reference, purchase_date, currency, tax_basis)
                VALUES (:vendor_id, :invoice_reference, :purchase_date, :currency, :tax_basis)
                ON CONFLICT (vendor_id, lower(btrim(regexp_replace(invoice_reference, '[[:space:]]+', ' ', 'g'))))
                DO NOTHING
            """),
            procurement,
        )
        procurement_id = connection.execute(
            text("""
                SELECT id FROM procurements
                WHERE vendor_id = :vendor_id
                  AND lower(btrim(regexp_replace(invoice_reference, '[[:space:]]+', ' ', 'g')))
                      = lower(btrim(regexp_replace(:invoice_reference, '[[:space:]]+', ' ', 'g')))
            """),
            procurement,
        ).scalar_one()
        data["procurement_id"] = str(procurement_id)
    id, version = row["asset_id"], row["version"]
    if row["category"] == "new":
        asset = store.create_asset(
            connection, AssetCreate.model_validate(data), actor, import_id=import_id
        )
        id, version = asset.id, asset.version
    elif data:
        asset = store.edit_asset(
            connection,
            id,
            AssetPatch.model_validate(data | {"version": version}),
            actor,
            import_id=import_id,
            allow_stock=stock_record,
        )
        version = asset.version
    if movement:
        stock.record(
            connection,
            id,
            stock.MovementRequest(
                operation_id=UUID(movement["operation_id"]),
                version=version,
                kind=movement["kind"],
                amount=movement["delta"],
                reason="Spreadsheet import",
            ),
            actor,
            import_id=import_id,
        )
    if assignment:
        allocation_version = assignment.pop("allocation_version")
        assignment.pop("employee_code", None)
        allocations.move(
            connection,
            actor,
            Movement.model_validate(assignment),
            AssetSelection(
                asset_id=id, version=version, allocation_version=allocation_version
            ),
            result=False,
            import_id=import_id,
        )
