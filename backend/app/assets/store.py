from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import ValidationError
from sqlalchemy import Connection, RowMapping, text

from app.assets import definitions
from app.assets.models import (
    Activity,
    Asset,
    AssetCreate,
    AssetListItem,
    AssetPatch,
    AssetQuery,
    Category,
    CategoryCreate,
    CategoryPatch,
    IdentifierInput,
    Page,
    PageQuery,
    asset_attributes,
)

CATEGORY_COLUMNS = "id, name, description, parent_id, attribute_profile, created_at, updated_at, tracking_mode, definition_revision"
SUMMARY_COLUMNS = (
    "id, asset_code, name, category_id, manufacturer, model, model_id, procurement_id, "
    "ownership, tax_basis, status, condition, version, created_at, updated_at, archived_at, "
    "tracking_mode, stock_quantity"
)
PREFIXED_SUMMARY_COLUMNS = ", ".join(
    f"a.{col.strip()}" for col in SUMMARY_COLUMNS.split(",")
)
LOCATION_PATHS = """
    WITH RECURSIVE location_paths AS (
        SELECT id, name AS path FROM locations WHERE parent_id IS NULL
        UNION ALL
        SELECT l.id, p.path || ' / ' || l.name
        FROM locations l JOIN location_paths p ON p.id = l.parent_id
    )
"""
CATEGORY_PATHS = """
    WITH RECURSIVE category_paths AS (
        SELECT id, name AS path FROM asset_categories WHERE parent_id IS NULL
        UNION ALL
        SELECT c.id, p.path || ' / ' || c.name
        FROM asset_categories c JOIN category_paths p ON p.id = c.parent_id
    )
"""
ASSET_COLUMNS = (
    SUMMARY_COLUMNS
    + ", purchase_date, purchase_cost, currency, warranty_expiry, description, custom_attributes, field_values, stock_key, stock_location_id, inventory_location_id"
)
IDENTIFIER_COLUMNS = "id, identifier_type, identifier_value, slot, created_at"
ACTIVITY_COLUMNS = "id, asset_id, administrator_id, action, occurred_at, metadata"
EDITABLE = (
    "asset_code",
    "name",
    "category_id",
    "manufacturer",
    "model",
    "model_id",
    "procurement_id",
    "ownership",
    "tax_basis",
    "status",
    "condition",
    "purchase_date",
    "purchase_cost",
    "currency",
    "warranty_expiry",
    "description",
    "custom_attributes",
    "field_values",
    "inventory_location_id",
)
SORT_COLUMNS = {
    "asset_code": "lower(a.asset_code)",
    "name": "lower(a.name)",
    "manufacturer": "lower(a.manufacturer)",
    "model": "lower(a.model)",
    "status": "a.status",
    "condition": "a.condition",
    "created_at": "a.created_at",
    "updated_at": "a.updated_at",
}
CATEGORY_PROFILES = {
    "laptop": "computer",
    "desktop": "computer",
    "computer": "computer",
    "mobile": "mobile",
    "phone": "mobile",
    "smartphone": "mobile",
    "monitor": "monitor",
    "router": "network",
    "switch": "network",
    "networking": "network",
}


def problem(status: int, code: str, message: str, **context) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, **context})


def category(connection: Connection, category_id: UUID) -> Category:
    row = (
        connection.execute(
            text(
                CATEGORY_PATHS
                + """
                SELECT c.id, c.name, c.description, c.parent_id, parent.name AS parent_name,
                    cp.path, c.attribute_profile, c.created_at, c.updated_at,
                    c.tracking_mode, c.definition_revision
                FROM asset_categories c
                JOIN category_paths cp ON cp.id = c.id
                LEFT JOIN asset_categories parent ON parent.id = c.parent_id
                WHERE c.id = :id
            """
            ),
            {"id": category_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "category_not_found", "Category not found.")
    fields = definitions.load_definitions(connection, [category_id])
    return Category.model_validate(dict(row, fields=fields[category_id]))


def categories(connection: Connection, query: PageQuery) -> Page[Category]:
    total = connection.execute(
        text("SELECT count(*) FROM asset_categories")
    ).scalar_one()
    rows = (
        connection.execute(
            text(
                CATEGORY_PATHS
                + """
            SELECT c.id, c.name, c.description, c.parent_id, parent.name AS parent_name,
                cp.path, c.attribute_profile, c.created_at, c.updated_at,
                c.tracking_mode, c.definition_revision
            FROM asset_categories c
            JOIN category_paths cp ON cp.id = c.id
            LEFT JOIN asset_categories parent ON parent.id = c.parent_id
            ORDER BY lower(cp.path), c.id LIMIT :limit OFFSET :offset
        """
            ),
            query.model_dump(),
        )
        .mappings()
        .all()
    )
    fields = definitions.load_definitions(connection, [row["id"] for row in rows])
    return Page[Category](
        items=[
            Category.model_validate(dict(row, fields=fields[row["id"]])) for row in rows
        ],
        total=total,
        **query.model_dump(),
    )


def check_category_parent(
    connection: Connection, category_id: UUID | None, parent_id: UUID | None
) -> None:
    if parent_id is None:
        return
    connection.execute(text("SELECT pg_advisory_xact_lock(194052410, 2)"))
    if category_id is not None and parent_id == category_id:
        raise problem(409, "category_cycle", "A category cannot be its own ancestor.")
    row = (
        connection.execute(
            text("""
            WITH RECURSIVE ancestors AS (
                SELECT id, parent_id FROM asset_categories WHERE id = :parent
                UNION ALL
                SELECT c.id, c.parent_id FROM asset_categories c
                JOIN ancestors a ON a.parent_id = c.id
            )
            SELECT count(*) AS depth,
                coalesce(bool_or(id = CAST(:id AS uuid)), false) AS cycle
            FROM ancestors
        """),
            {"id": category_id, "parent": parent_id},
        )
        .mappings()
        .one()
    )
    if not row["depth"]:
        raise problem(
            422, "invalid_parent_category", "Select an existing parent category."
        )
    if row["cycle"]:
        raise problem(409, "category_cycle", "A category cannot be its own ancestor.")


def create_category(connection: Connection, payload: CategoryCreate) -> Category:
    check_category_parent(connection, None, payload.parent_id)
    values = payload.model_dump()
    values["attribute_profile"] = payload.attribute_profile or CATEGORY_PROFILES.get(
        payload.name.lower(), "general"
    )
    row = (
        connection.execute(
            text("""
            INSERT INTO asset_categories (name, description, parent_id, attribute_profile, tracking_mode)
            VALUES (:name, :description, :parent_id, :attribute_profile, :tracking_mode)
            RETURNING id
        """),
            values,
        )
        .mappings()
        .one()
    )
    return category(connection, row["id"])


def edit_category(
    connection: Connection, category_id: UUID, payload: CategoryPatch
) -> Category:
    values = payload.model_dump(exclude_unset=True, exclude={"revision"})
    if not values:
        raise problem(
            422, "empty_patch", "Supply a category name, parent or description."
        )
    before = (
        connection.execute(
            text(
                "SELECT parent_id, definition_revision FROM asset_categories WHERE id = :id FOR UPDATE"
            ),
            {"id": category_id},
        )
        .mappings()
        .one_or_none()
    )
    if before is None:
        raise problem(404, "category_not_found", "Category not found.")
    revision = before["definition_revision"]
    if payload.revision is not None and payload.revision != revision:
        raise problem(
            409,
            "stale_category_definition",
            "Reload the category before editing it.",
            current_version=revision,
        )
    if "parent_id" in values and values["parent_id"] != before["parent_id"]:
        check_category_parent(connection, category_id, values["parent_id"])
    assignments = ", ".join(
        f"{field} = :{field}"
        for field in ("name", "description", "parent_id")
        if field in values
    )
    connection.execute(
        text(f"""
            UPDATE asset_categories SET {assignments}, definition_revision = definition_revision + 1,
              updated_at = statement_timestamp() WHERE id = :id
        """),
        {"id": category_id, **values},
    )
    return category(connection, category_id)


def _asset_row(
    connection: Connection, asset_id: UUID, *, lock: bool = False
) -> RowMapping:
    locking = " FOR UPDATE" if lock else ""
    row = (
        connection.execute(
            text(f"""SELECT {ASSET_COLUMNS}, (SELECT name FROM locations WHERE id = stock_location_id) AS stock_location_name,
            (SELECT name FROM locations WHERE id = inventory_location_id) AS inventory_location_name
            FROM assets WHERE id = :id{locking}"""),
            {"id": asset_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "asset_not_found", "Asset not found.")
    return row


def _identifiers(connection: Connection, asset_id: UUID) -> list[dict]:
    rows = connection.execute(
        text(f"""
            SELECT {IDENTIFIER_COLUMNS} FROM asset_identifiers
            WHERE asset_id = :id ORDER BY identifier_type, slot
        """),
        {"id": asset_id},
    ).mappings()
    return [dict(row) for row in rows]


def asset(connection: Connection, asset_id: UUID) -> Asset:
    row = (
        connection.execute(
            text(
                """
                WITH RECURSIVE location_paths AS (
                    SELECT id, name AS path FROM locations WHERE parent_id IS NULL
                    UNION ALL
                    SELECT l.id, p.path || ' / ' || l.name
                    FROM locations l JOIN location_paths p ON p.id = l.parent_id
                ),
                category_paths AS (
                    SELECT id, name AS path FROM asset_categories WHERE parent_id IS NULL
                    UNION ALL
                    SELECT c.id, p.path || ' / ' || c.name
                    FROM asset_categories c JOIN category_paths p ON p.id = c.parent_id
                )
                """
                + f"""
                SELECT {", ".join(f"a.{col.strip()}" for col in ASSET_COLUMNS.split(","))},
                    c.name AS category_name,
                    cp.path AS category_path,
                    concat_ws(' ', m.manufacturer, m.name) AS model_catalog_name,
                    pr.vendor_id,
                    v.name AS vendor_name,
                    pr.invoice_reference,
                    slp.path AS stock_location_name,
                    ilp.path AS inventory_location_name,
                    coalesce(slp.path, ilp.path) AS location_name,
                    al.id AS allocation_id,
                    al.version AS allocation_version,
                    al.assigned_at AS holder_assigned_at,
                    al.assigned_at_precision AS holder_assigned_at_precision,
                    p.id AS holder_id,
                    p.person_code AS holder_code,
                    p.full_name AS holder_name
                FROM assets a
                JOIN asset_categories c ON c.id = a.category_id
                JOIN category_paths cp ON cp.id = a.category_id
                LEFT JOIN asset_models m ON m.id = a.model_id
                LEFT JOIN procurements pr ON pr.id = a.procurement_id
                LEFT JOIN vendors v ON v.id = pr.vendor_id
                LEFT JOIN location_paths slp ON slp.id = a.stock_location_id
                LEFT JOIN location_paths ilp ON ilp.id = a.inventory_location_id
                LEFT JOIN allocations al ON al.asset_id = a.id AND al.returned_at IS NULL
                LEFT JOIN people p ON p.id = al.person_id
                WHERE a.id = :id
            """
            ),
            {"id": asset_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "asset_not_found", "Asset not found.")
    return Asset.model_validate(
        {**row, "identifiers": _identifiers(connection, asset_id)}
    )


def validated_fields(payload, category_row, fields, previous=None, *, importing=False):
    if category_row is None:
        raise problem(422, "invalid_category", "Select an existing asset category.")
    profile = category_row["attribute_profile"]
    try:
        attributes = asset_attributes(profile, payload.custom_attributes)
    except ValidationError, ValueError:
        raise problem(
            422,
            "invalid_attributes",
            f"Attributes must match the {profile} category profile.",
        ) from None
    mode = category_row["tracking_mode"]
    if previous is not None:
        if previous["tracking_mode"] != mode or (
            previous["category_id"] != payload.category_id
            and (previous["field_values"] or mode == "quantity")
        ):
            raise problem(
                422,
                "category_change",
                "This category change would affect existing specifications or stock history.",
            )
    if mode == "quantity":
        if payload.inventory_location_id:
            raise problem(
                422, "invalid_location", "Use the stock location for quantity records."
            )
        if getattr(payload, "initial_allocation", None) is not None:
            raise problem(
                422,
                "stock_asset_fields",
                "Quantity records cannot have an initial employee assignment.",
            )
        if importing:
            raise problem(
                422, "stock_import", "Manage quantity records from the asset workspace."
            )
        if (
            not payload.stock_key
            or not payload.stock_location_id
            or payload.identifiers
        ):
            raise problem(
                422,
                "stock_asset_fields",
                "Stock records need an item key and location. Use identifiers on individual assets.",
            )
    elif payload.stock_key or payload.stock_location_id:
        raise problem(
            422,
            "stock_asset_fields",
            "Select a quantity category to set a stock item key and location.",
        )
    values = definitions.validate_values(
        fields, payload.field_values, previous["field_values"] if previous else None
    )
    return attributes, values


def asset_category_data(connection, category_id):
    row = definitions.lock_categories(connection, [category_id]).get(category_id)
    fields = definitions.load_definitions(connection, [category_id])[category_id]
    return row, fields


def check_inventory_locations(connection, selected):
    ids = {id for id in selected if id is not None}
    if ids and ids != set(
        connection.execute(
            text("""
        SELECT id FROM locations WHERE id=ANY(:ids) AND archived_at IS NULL ORDER BY id FOR SHARE
    """),
            {"ids": list(ids)},
        ).scalars()
    ):
        raise problem(422, "invalid_location", "Select an active inventory location.")


def check_model_and_procurement(
    connection: Connection,
    category_id: UUID,
    model_id: UUID | None,
    procurement_id: UUID | None,
    *,
    check_model: bool = True,
    check_procurement: bool = True,
) -> None:
    if check_model and model_id is not None:
        row = (
            connection.execute(
                text(
                    "SELECT category_id, archived_at FROM asset_models WHERE id = :id FOR SHARE"
                ),
                {"id": model_id},
            )
            .mappings()
            .one_or_none()
        )
        if (
            row is None
            or row["archived_at"] is not None
            or row["category_id"] != category_id
        ):
            raise problem(
                422,
                "invalid_model",
                "Select an active model belonging to the selected category.",
            )
    if check_procurement and procurement_id is not None:
        row = (
            connection.execute(
                text("SELECT archived_at FROM procurements WHERE id = :id FOR SHARE"),
                {"id": procurement_id},
            )
            .mappings()
            .one_or_none()
        )
        if row is None or row["archived_at"] is not None:
            raise problem(
                422,
                "invalid_procurement",
                "Select an active procurement record.",
            )


INSERT_IDENTIFIER = text("""
    INSERT INTO asset_identifiers
        (asset_id, category_id, manufacturer_key, identifier_type, identifier_value, slot)
    SELECT id, category_id, manufacturer_key, :identifier_type, :identifier_value, :slot
    FROM assets WHERE id = :id
""")
INSERT_ACTIVITY = text("""
    INSERT INTO asset_activity (asset_id, administrator_id, action, metadata)
    VALUES (:asset_id, :actor, :action, :metadata)
""")
ASSET_BINDS = ", ".join(f":{field}" for field in EDITABLE)
ASSET_FIELDS = ", ".join(EDITABLE)


def _insert_identifiers(
    connection: Connection, asset_id: UUID, identifiers: list[IdentifierInput]
) -> None:
    if identifiers:
        connection.execute(
            INSERT_IDENTIFIER,
            [{"id": asset_id, **identifier.model_dump()} for identifier in identifiers],
        )


def _record(
    connection: Connection,
    asset_id: UUID,
    actor: UUID,
    action: str,
    version: int,
    fields: list[str] | None = None,
    import_id: UUID | None = None,
) -> None:
    metadata = {"version": version}
    if fields:
        metadata["fields"] = fields
    if import_id:
        metadata["import_id"] = str(import_id)
    connection.execute(
        INSERT_ACTIVITY,
        {
            "asset_id": asset_id,
            "actor": actor,
            "action": action,
            "metadata": Jsonb(metadata),
        },
    )


def create_import_assets(
    connection: Connection,
    payloads: list[AssetCreate],
    actor: UUID,
    import_id: UUID,
    categories,
    fields,
) -> None:
    check_inventory_locations(
        connection, (payload.inventory_location_id for payload in payloads)
    )
    assets, identifiers, ids = [], [], []
    for payload in payloads:
        asset_id = uuid4()
        attributes, values = validated_fields(
            payload,
            categories.get(payload.category_id),
            fields.get(payload.category_id, []),
            importing=True,
        )
        assets.append(
            payload.model_copy(
                update={"custom_attributes": attributes, "field_values": values}
            ).model_dump(mode="json", include=set(EDITABLE))
            | {"id": str(asset_id)}
        )
        ids.append(asset_id)
        identifiers.extend(
            {"id": str(asset_id), **item.model_dump(mode="json")}
            for item in payload.identifiers
        )
    connection.execute(
        text(f"""
        INSERT INTO assets (id, {ASSET_FIELDS})
        SELECT id, {ASSET_FIELDS} FROM jsonb_to_recordset(:assets) AS input(
            id uuid, asset_code text, name text, category_id uuid, manufacturer text, model text,
            model_id uuid, procurement_id uuid, ownership text, tax_basis text,
            status text, condition text, purchase_date date, purchase_cost numeric, currency text,
            warranty_expiry date, description text, custom_attributes jsonb, field_values jsonb, inventory_location_id uuid
        )
    """),
        {"assets": Jsonb(assets)},
    )
    if identifiers:
        connection.execute(
            text("""
            INSERT INTO asset_identifiers (asset_id, category_id, manufacturer_key, identifier_type, identifier_value, slot)
            SELECT a.id, a.category_id, a.manufacturer_key, i.identifier_type, i.identifier_value, i.slot
            FROM jsonb_to_recordset(:identifiers) AS i(id uuid, identifier_type text, identifier_value text, slot smallint)
            JOIN assets a ON a.id = i.id
        """),
            {"identifiers": Jsonb(identifiers)},
        )
    connection.execute(
        text("""
        INSERT INTO asset_activity (asset_id, administrator_id, action, metadata)
        SELECT id, :actor, 'created', :metadata FROM unnest(CAST(:ids AS uuid[])) AS a(id)
    """),
        {
            "ids": ids,
            "actor": actor,
            "metadata": Jsonb({"version": 1, "import_id": str(import_id)}),
        },
    )


def create_asset(
    connection: Connection,
    payload: AssetCreate,
    actor: UUID,
    *,
    import_id: UUID | None = None,
) -> Asset:
    category_row, fields = asset_category_data(connection, payload.category_id)
    check_inventory_locations(connection, [payload.inventory_location_id])
    check_model_and_procurement(
        connection,
        payload.category_id,
        payload.model_id,
        payload.procurement_id,
    )
    attributes, field_values = validated_fields(payload, category_row, fields)
    mode = category_row["tracking_mode"]
    if (
        payload.stock_location_id
        and not connection.execute(
            text(
                "SELECT id FROM locations WHERE id = :id AND archived_at IS NULL FOR SHARE"
            ),
            {"id": payload.stock_location_id},
        ).scalar_one_or_none()
    ):
        raise problem(422, "stock_location", "Select an active stock location.")
    values = payload.model_dump(exclude={"identifiers", "initial_allocation"}) | {
        "custom_attributes": Jsonb(attributes),
        "field_values": Jsonb(field_values),
        "tracking_mode": mode,
        "stock_quantity": 0 if mode == "quantity" else None,
    }
    row = (
        connection.execute(
            text(
                f"""INSERT INTO assets ({ASSET_FIELDS}, tracking_mode, stock_key, stock_location_id, stock_quantity)
                VALUES ({ASSET_BINDS}, :tracking_mode, :stock_key, :stock_location_id, :stock_quantity) RETURNING {ASSET_COLUMNS}"""
            ),
            values,
        )
        .mappings()
        .one()
    )
    _insert_identifiers(connection, row["id"], payload.identifiers)
    _record(
        connection, row["id"], actor, "created", row["version"], import_id=import_id
    )
    if payload.initial_allocation is not None:
        from app.people import allocations
        from app.people.models import AssetSelection, Movement

        allocations.move(
            connection,
            actor,
            Movement(
                action="assign",
                person_id=payload.initial_allocation.person_id,
                date=payload.initial_allocation.assigned_at,
                expected_return_at=payload.initial_allocation.expected_return_at,
                notes=payload.initial_allocation.notes,
            ),
            AssetSelection(asset_id=row["id"], version=row["version"]),
            result=False,
            import_id=import_id,
        )
    return asset(connection, row["id"])


def _require_version(row: RowMapping, version: int) -> None:
    if row["version"] != version:
        raise problem(
            409,
            "stale_version",
            "This asset has changed. Reload it before retrying.",
            current_version=row["version"],
        )


def edit_asset(
    connection: Connection,
    asset_id: UUID,
    patch: AssetPatch,
    actor: UUID,
    *,
    import_id: UUID | None = None,
    allow_stock: bool = False,
) -> Asset:
    previous = _asset_row(connection, asset_id, lock=True)
    _require_version(previous, patch.version)
    changes = patch.model_dump(exclude_unset=True, exclude={"version"})
    if not changes:
        raise problem(422, "empty_patch", "Supply an asset field or identifiers.")
    identifiers = _identifiers(connection, asset_id)
    current_identifiers = [
        {key: entry[key] for key in ("identifier_type", "identifier_value", "slot")}
        for entry in identifiers
    ]
    merged = (
        {key: previous[key] for key in EDITABLE}
        | {
            "identifiers": current_identifiers,
            "stock_key": previous["stock_key"],
            "stock_location_id": previous["stock_location_id"],
        }
        | changes
    )
    try:
        payload = AssetCreate.model_validate(merged)
    except ValidationError:
        raise problem(
            422,
            "invalid_asset",
            "The combined asset fields or identifiers are invalid.",
        ) from None
    category_row, definition_fields = asset_category_data(
        connection, payload.category_id
    )
    attributes, field_values = validated_fields(
        payload,
        category_row,
        definition_fields,
        previous,
        importing=import_id is not None and not allow_stock,
    )
    values = payload.model_dump(exclude={"identifiers"}) | {
        "custom_attributes": attributes,
        "field_values": field_values,
    }

    requested = {
        (item.identifier_type, item.slot): item for item in payload.identifiers
    }
    if payload.inventory_location_id != previous["inventory_location_id"]:
        check_inventory_locations(connection, [payload.inventory_location_id])
    check_model_and_procurement(
        connection,
        payload.category_id,
        payload.model_id,
        payload.procurement_id,
        check_model=payload.model_id != previous["model_id"]
        or (
            payload.model_id is not None
            and payload.category_id != previous["category_id"]
        ),
        check_procurement=payload.procurement_id != previous["procurement_id"],
    )
    preserved = set()
    removed = []
    for entry in identifiers:
        key = (entry["identifier_type"], entry["slot"])
        match = requested.get(key)
        if match is not None and match.identifier_value == entry["identifier_value"]:
            preserved.add(key)
        else:
            removed.append(entry["id"])
    added = [item for key, item in requested.items() if key not in preserved]
    identifiers_changed = bool(removed or added)
    if removed:
        # Remove replaced values before a category/manufacturer cascade revalidates the scope.
        connection.execute(
            text(
                "DELETE FROM asset_identifiers WHERE asset_id = :id AND id = ANY(:removed)"
            ),
            {"id": asset_id, "removed": removed},
        )
    fields = sorted(key for key in EDITABLE if previous[key] != values[key])
    assignments = ", ".join(f"{field} = :{field}" for field in EDITABLE)
    row = (
        connection.execute(
            text(f"""
            UPDATE assets SET {assignments}, version = version + 1, updated_at = statement_timestamp()
            WHERE id = :id AND version = :version RETURNING {ASSET_COLUMNS}
        """),
            values
            | {
                "custom_attributes": Jsonb(attributes),
                "field_values": Jsonb(field_values),
                "id": asset_id,
                "version": patch.version,
            },
        )
        .mappings()
        .one()
    )
    if identifiers_changed:
        _insert_identifiers(connection, asset_id, added)
        identifiers = _identifiers(connection, asset_id)
        _record(
            connection,
            asset_id,
            actor,
            "identifiers_changed",
            row["version"],
            import_id=import_id,
        )
    if fields or not identifiers_changed:
        _record(
            connection, asset_id, actor, "updated", row["version"], fields, import_id
        )
    return asset(connection, asset_id)


def set_archived(
    connection: Connection, asset_id: UUID, version: int, actor: UUID, archive: bool
) -> Asset:
    previous = _asset_row(connection, asset_id, lock=True)
    _require_version(previous, version)
    if archive and previous["stock_quantity"]:
        raise problem(
            409, "stock_balance", "Bring the stock balance to zero before archiving."
        )
    if (previous["archived_at"] is not None) == archive:
        raise problem(
            409, "archive_state", "The asset is already in the requested archive state."
        )
    archived_at = "statement_timestamp()" if archive else "NULL"
    row = (
        connection.execute(
            text(f"""
            UPDATE assets SET archived_at = {archived_at}, updated_at = statement_timestamp(), version = version + 1
            WHERE id = :id AND version = :version RETURNING {ASSET_COLUMNS}
        """),
            {"id": asset_id, "version": version},
        )
        .mappings()
        .one()
    )
    _record(
        connection,
        asset_id,
        actor,
        "archived" if archive else "restored",
        row["version"],
    )
    return asset(connection, asset_id)


def inventory_filter(query: AssetQuery):
    params = query.model_dump()
    filters = []
    if query.archived != "all":
        filters.append(
            "a.archived_at IS NULL"
            if query.archived == "active"
            else "a.archived_at IS NOT NULL"
        )
    for field in ("status", "condition", "tracking_mode", "model_id", "procurement_id"):
        if params[field] is not None:
            filters.append(f"a.{field} = :{field}")
    if query.category_id is not None:
        filters.append("""
            a.category_id IN (
                WITH RECURSIVE subtree AS (
                    SELECT id FROM asset_categories WHERE id = :category_id
                    UNION ALL
                    SELECT c.id FROM asset_categories c JOIN subtree s ON c.parent_id = s.id
                )
                SELECT id FROM subtree
            )
        """)
    if query.vendor_id is not None:
        filters.append(
            "a.procurement_id IN (SELECT id FROM procurements WHERE vendor_id = :vendor_id)"
        )
    if query.q is not None:
        params["pattern"] = (
            "%"
            + query.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            + "%"
        )
        filters.append("""
            a.id IN (
                SELECT id FROM assets
                WHERE (name || chr(31) || asset_code || chr(31) || coalesce(manufacturer, '') ||
                    chr(31) || coalesce(model, '')) ILIKE :pattern
                    AND (name ILIKE :pattern OR asset_code ILIKE :pattern
                        OR manufacturer ILIKE :pattern OR model ILIKE :pattern)
                UNION
                SELECT asset_id FROM asset_identifiers WHERE normalized_value ILIKE :pattern
            )
        """)
    where = " AND ".join(filters) if filters else "true"
    direction = "ASC" if query.sort_dir == "asc" else "DESC"
    order = SORT_COLUMNS[query.sort_by]
    # Leave non-null columns in the index's native order.
    nulls = " NULLS LAST" if query.sort_by in {"manufacturer", "model"} else ""
    return where, f"{order} {direction}{nulls}, a.id {direction}", params


def list_assets(connection: Connection, query: AssetQuery) -> Page[AssetListItem]:
    where, order, params = inventory_filter(query)
    base_ctes = """
        WITH RECURSIVE location_paths AS (
            SELECT id, name AS path FROM locations WHERE parent_id IS NULL
            UNION ALL
            SELECT l.id, p.path || ' / ' || l.name
            FROM locations l JOIN location_paths p ON p.id = l.parent_id
        ),
        category_paths AS (
            SELECT id, name AS path FROM asset_categories WHERE parent_id IS NULL
            UNION ALL
            SELECT c.id, p.path || ' / ' || c.name
            FROM asset_categories c JOIN category_paths p ON p.id = c.parent_id
        )
    """
    if query.q is not None:
        cte = (
            base_ctes
            + f", filtered AS MATERIALIZED (SELECT a.id FROM assets a WHERE {where})"
        )
        count_source = "filtered"
        page_source = "filtered f JOIN assets a ON a.id = f.id"
        page_where = "true"
    else:
        cte = base_ctes
        count_source = f"assets a WHERE {where}"
        page_source = "assets a"
        page_where = where
    rows = (
        connection.execute(
            text(
                cte
                + f"""
            SELECT a.*, counts.total
            FROM (SELECT count(*) AS total FROM {count_source}) AS counts
            LEFT JOIN LATERAL (
                SELECT {PREFIXED_SUMMARY_COLUMNS},
                    c.name AS category_name,
                    cp.path AS category_path,
                    concat_ws(' ', m.manufacturer, m.name) AS model_catalog_name,
                    pr.vendor_id,
                    v.name AS vendor_name,
                    pr.invoice_reference,
                    lp.path AS location_name,
                    al.id AS allocation_id,
                    al.version AS allocation_version,
                    al.assigned_at AS holder_assigned_at,
                    al.assigned_at_precision AS holder_assigned_at_precision,
                    p.id AS holder_id,
                    p.person_code AS holder_code,
                    p.full_name AS holder_name,
                    (
                        SELECT i.identifier_value FROM asset_identifiers i
                        WHERE i.asset_id = a.id AND i.identifier_type = 'serial'
                        ORDER BY i.slot LIMIT 1
                    ) AS serial_number
                FROM {page_source}
                JOIN asset_categories c ON c.id = a.category_id
                JOIN category_paths cp ON cp.id = a.category_id
                LEFT JOIN asset_models m ON m.id = a.model_id
                LEFT JOIN procurements pr ON pr.id = a.procurement_id
                LEFT JOIN vendors v ON v.id = pr.vendor_id
                LEFT JOIN location_paths lp ON lp.id = coalesce(a.stock_location_id, a.inventory_location_id)
                LEFT JOIN allocations al ON al.asset_id = a.id AND al.returned_at IS NULL
                LEFT JOIN people p ON p.id = al.person_id
                WHERE {page_where}
                ORDER BY {order}
                LIMIT :limit OFFSET :offset
            ) AS a ON true
            ORDER BY {order}
        """
            ),
            params,
        )
        .mappings()
        .all()
    )
    return Page[AssetListItem](
        items=[
            AssetListItem.model_validate(row) for row in rows if row["id"] is not None
        ],
        total=rows[0]["total"],
        limit=query.limit,
        offset=query.offset,
    )


def activity(
    connection: Connection, query: PageQuery, asset_id: UUID | None = None
) -> Page[Activity]:
    if asset_id is not None:
        _asset_row(connection, asset_id)
    where = "asset_id = :asset_id" if asset_id is not None else "true"
    params = {"asset_id": asset_id, **query.model_dump()}
    total = connection.execute(
        text(f"SELECT count(*) FROM asset_activity WHERE {where}"), params
    ).scalar_one()
    rows = connection.execute(
        text(f"""
            SELECT {ACTIVITY_COLUMNS} FROM asset_activity WHERE {where}
            ORDER BY id DESC LIMIT :limit OFFSET :offset
        """),
        params,
    ).mappings()
    return Page[Activity](
        items=[Activity.model_validate(row) for row in rows],
        total=total,
        **query.model_dump(),
    )
