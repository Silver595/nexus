from sqlalchemy import text

from app.assets.store import problem
from app.people.store import LOCATION_PATHS
from app.spreadsheets.files import MAX_CELLS, MAX_COLUMNS, MAX_ROWS, download_file
from app.spreadsheets.models import ATTRIBUTES, FIELDS, IDENTIFIERS


def generate(connection, filters, ordering, params, definition):
    source = f"SELECT a.* FROM assets a WHERE {filters}"
    (
        count,
        specs,
        custom,
        quantities,
        locations,
        holders,
        parents,
        models,
        ownerships,
        procurements,
        tax_bases,
    ) = connection.execute(
        text(f"""
        WITH selected AS ({source})
        SELECT (SELECT count(*) FROM selected),
          ARRAY(SELECT DISTINCT k FROM selected CROSS JOIN LATERAL jsonb_object_keys(custom_attributes) k ORDER BY k),
          ARRAY(SELECT DISTINCT k FROM selected CROSS JOIN LATERAL jsonb_object_keys(field_values) k ORDER BY k),
          EXISTS(SELECT 1 FROM selected WHERE tracking_mode='quantity'),
          EXISTS(SELECT 1 FROM selected WHERE inventory_location_id IS NOT NULL),
          EXISTS(SELECT 1 FROM selected s JOIN allocations al ON s.id=al.asset_id AND al.returned_at IS NULL),
          EXISTS(SELECT 1 FROM selected s JOIN asset_categories c ON c.id=s.category_id WHERE c.parent_id IS NOT NULL),
          EXISTS(SELECT 1 FROM selected WHERE model_id IS NOT NULL),
          EXISTS(SELECT 1 FROM selected WHERE ownership IS NOT NULL),
          EXISTS(SELECT 1 FROM selected WHERE procurement_id IS NOT NULL),
          EXISTS(SELECT 1 FROM selected WHERE tax_basis IS NOT NULL)
    """),
        params,
    ).one()
    kinds = dict(
        connection.execute(
            text(f"""
        SELECT i.identifier_type, max(i.slot) FROM ({source}) a JOIN asset_identifiers i ON i.asset_id=a.id
        GROUP BY i.identifier_type
    """),
            params,
        )
        .tuples()
        .all()
    )
    identifiers = [
        (kind, slot, f"{label} {slot}" if limit > 1 else label)
        for kind, (label, limit) in IDENTIFIERS.items()
        for slot in range(1, kinds.get(kind, 0) + 1)
    ]
    specs = [key for key in ATTRIBUTES if key in specs]
    common = list(FIELDS)
    extra = []
    if parents:
        extra.append("broad_category")
    if models:
        extra.append("model_id")
    if ownerships:
        extra.append("ownership")
    if procurements:
        extra += ["vendor", "invoice_reference"]
    if tax_bases:
        extra.append("tax_basis")
    if quantities:
        extra += ["tracking_mode", "stock_key", "stock_location", "stock_quantity"]
    if locations and not quantities:
        extra.append("stock_location")
    if holders:
        extra += ["employee", "assigned_at"]
    if definition.layout == "inventory":
        extra += ["archived_at"]
    labels = {
        "broad_category": "Broad category",
        "model_id": "Catalog model",
        "ownership": "Ownership",
        "vendor": "Vendor",
        "invoice_reference": "Invoice reference",
        "tax_basis": "Tax basis",
        "tracking_mode": "Tracking mode",
        "stock_key": "Stock item key",
        "stock_location": "Stock location",
        "stock_quantity": "Quantity",
        "employee": "Employee reference",
        "assigned_at": "Assignment date",
        "archived_at": "Archived at",
    }
    headers = (
        [FIELDS[key] for key in common]
        + [label for _, _, label in identifiers]
        + [f"Spec: {ATTRIBUTES[key]}" for key in specs]
        + [f"Custom: {key}" for key in custom]
        + [labels[key] for key in extra]
    )
    if definition.layout == "roundtrip" and (
        len(headers) > MAX_COLUMNS
        or count > MAX_ROWS
        or len(headers) * (count + 1) > MAX_CELLS
    ):
        raise problem(
            422,
            "roundtrip_dimensions",
            "Narrow the export selection to fit the import row and column limits, or use Inventory report.",
        )
    cursor = (
        connection.execution_options(stream_results=True)
        .execute(
            text(
                LOCATION_PATHS
                + f"""
        SELECT a.*, c.name AS category, parent.name AS broad_category,
          concat_ws(' ', m.manufacturer, m.name) AS model_id,
          v.name AS vendor, pr.invoice_reference,
          lp.path AS stock_location, p.person_code AS employee,
          al.assigned_at, identifiers.values AS identifiers
        FROM assets a JOIN asset_categories c ON c.id=a.category_id
        LEFT JOIN asset_categories parent ON parent.id=c.parent_id
        LEFT JOIN asset_models m ON m.id=a.model_id
        LEFT JOIN procurements pr ON pr.id=a.procurement_id
        LEFT JOIN vendors v ON v.id=pr.vendor_id
        LEFT JOIN location_paths lp ON lp.id=coalesce(a.stock_location_id, a.inventory_location_id)
        LEFT JOIN allocations al ON al.asset_id=a.id AND al.returned_at IS NULL
        LEFT JOIN people p ON p.id=al.person_id
        LEFT JOIN LATERAL (
          SELECT jsonb_object_agg(identifier_type || ':' || slot, identifier_value) AS values
          FROM asset_identifiers WHERE asset_id=a.id
        ) identifiers ON true
        WHERE {filters} ORDER BY {ordering}
    """
            ),
            params,
        )
        .mappings()
        .yield_per(250)
    )

    def values(row):
        yield from (
            row["category"] if key == "category_id" else row[key] for key in common
        )
        yield from (
            (row["identifiers"] or {}).get(f"{kind}:{slot}")
            for kind, slot, _ in identifiers
        )
        yield from (row["custom_attributes"].get(key) for key in specs)
        yield from (row["field_values"].get(key) for key in custom)
        yield from (
            row[key].isoformat() if key == "archived_at" and row[key] else row[key]
            for key in extra
        )

    try:
        return download_file(
            definition.format, headers, (tuple(values(row)) for row in cursor), "Assets"
        )
    finally:
        cursor.close()
