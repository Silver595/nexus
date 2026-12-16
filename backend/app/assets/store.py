from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import ValidationError
from sqlalchemy import Connection, RowMapping, text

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

CATEGORY_COLUMNS = "id, name, description, attribute_profile, created_at, updated_at"
SUMMARY_COLUMNS = (
    "id, asset_code, name, category_id, manufacturer, model, status, condition, version, "
    "created_at, updated_at, archived_at"
)
ASSET_COLUMNS = (
    SUMMARY_COLUMNS
    + ", purchase_date, purchase_cost, currency, warranty_expiry, description, custom_attributes"
)
IDENTIFIER_COLUMNS = "id, identifier_type, identifier_value, slot, created_at"
ACTIVITY_COLUMNS = "id, asset_id, administrator_id, action, occurred_at, metadata"
EDITABLE = (
    "asset_code",
    "name",
    "category_id",
    "manufacturer",
    "model",
    "status",
    "condition",
    "purchase_date",
    "purchase_cost",
    "currency",
    "warranty_expiry",
    "description",
    "custom_attributes",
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
            text(f"SELECT {CATEGORY_COLUMNS} FROM asset_categories WHERE id = :id"),
            {"id": category_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "category_not_found", "Category not found.")
    return Category.model_validate(row)


def categories(connection: Connection, query: PageQuery) -> Page[Category]:
    total = connection.execute(
        text("SELECT count(*) FROM asset_categories")
    ).scalar_one()
    rows = connection.execute(
        text(f"""
            SELECT {CATEGORY_COLUMNS} FROM asset_categories
            ORDER BY lower(name), id LIMIT :limit OFFSET :offset
        """),
        query.model_dump(),
    ).mappings()
    return Page[Category](
        items=[Category.model_validate(row) for row in rows],
        total=total,
        **query.model_dump(),
    )


def create_category(connection: Connection, payload: CategoryCreate) -> Category:
    values = payload.model_dump()
    values["attribute_profile"] = payload.attribute_profile or CATEGORY_PROFILES.get(
        payload.name.lower(), "general"
    )
    row = (
        connection.execute(
            text(f"""
            INSERT INTO asset_categories (name, description, attribute_profile)
            VALUES (:name, :description, :attribute_profile) RETURNING {CATEGORY_COLUMNS}
        """),
            values,
        )
        .mappings()
        .one()
    )
    return Category.model_validate(row)


def edit_category(
    connection: Connection, category_id: UUID, payload: CategoryPatch
) -> Category:
    values = payload.model_dump(exclude_unset=True)
    if not values:
        raise problem(422, "empty_patch", "Supply a category name or description.")
    assignments = ", ".join(
        f"{field} = :{field}" for field in ("name", "description") if field in values
    )
    row = (
        connection.execute(
            text(f"""
            UPDATE asset_categories SET {assignments}, updated_at = statement_timestamp()
            WHERE id = :id RETURNING {CATEGORY_COLUMNS}
        """),
            {"id": category_id, **values},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "category_not_found", "Category not found.")
    return Category.model_validate(row)


def _asset_row(
    connection: Connection, asset_id: UUID, *, lock: bool = False
) -> RowMapping:
    locking = " FOR UPDATE" if lock else ""
    row = (
        connection.execute(
            text(f"SELECT {ASSET_COLUMNS} FROM assets WHERE id = :id{locking}"),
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
    row = _asset_row(connection, asset_id)
    return Asset.model_validate(
        {**row, "identifiers": _identifiers(connection, asset_id)}
    )


def _profile(connection: Connection, category_id: UUID) -> str:
    profile = connection.execute(
        text("SELECT attribute_profile FROM asset_categories WHERE id = :id"),
        {"id": category_id},
    ).scalar_one_or_none()
    if profile is None:
        raise problem(422, "invalid_category", "Select an existing asset category.")
    return profile


def _validated_attributes(connection: Connection, payload: AssetCreate) -> dict:
    profile = _profile(connection, payload.category_id)
    try:
        return asset_attributes(profile, payload.custom_attributes)
    except ValidationError, ValueError:
        raise problem(
            422,
            "invalid_attributes",
            f"Attributes must match the {profile} category profile.",
        ) from None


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
    connection: Connection, payloads: list[AssetCreate], actor: UUID, import_id: UUID
) -> None:
    profiles = dict(
        connection.execute(
            text(
                "SELECT id, attribute_profile FROM asset_categories WHERE id = ANY(:ids)"
            ),
            {"ids": list({payload.category_id for payload in payloads})},
        )
        .tuples()
        .all()
    )
    assets, identifiers, ids = [], [], []
    for payload in payloads:
        asset_id = uuid4()
        if payload.category_id not in profiles:
            raise problem(422, "invalid_category", "Select an existing asset category.")
        attributes = asset_attributes(
            profiles[payload.category_id], payload.custom_attributes
        )
        assets.append(
            payload.model_copy(update={"custom_attributes": attributes}).model_dump(
                mode="json", exclude={"identifiers"}
            )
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
            status text, condition text, purchase_date date, purchase_cost numeric, currency text,
            warranty_expiry date, description text, custom_attributes jsonb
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


def create_asset(connection: Connection, payload: AssetCreate, actor: UUID) -> Asset:
    values = payload.model_dump(exclude={"identifiers"}) | {
        "custom_attributes": Jsonb(_validated_attributes(connection, payload))
    }
    row = (
        connection.execute(
            text(
                f"INSERT INTO assets ({ASSET_FIELDS}) VALUES ({ASSET_BINDS}) RETURNING {ASSET_COLUMNS}"
            ),
            values,
        )
        .mappings()
        .one()
    )
    _insert_identifiers(connection, row["id"], payload.identifiers)
    _record(connection, row["id"], actor, "created", row["version"])
    return Asset.model_validate(
        {**row, "identifiers": _identifiers(connection, row["id"])}
    )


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
        | {"identifiers": current_identifiers}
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
    attributes = _validated_attributes(connection, payload)
    values = payload.model_dump(exclude={"identifiers"}) | {
        "custom_attributes": attributes
    }

    requested = {
        (item.identifier_type, item.slot): item for item in payload.identifiers
    }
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
    return Asset.model_validate({**row, "identifiers": identifiers})


def set_archived(
    connection: Connection, asset_id: UUID, version: int, actor: UUID, archive: bool
) -> Asset:
    previous = _asset_row(connection, asset_id, lock=True)
    _require_version(previous, version)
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
    return Asset.model_validate(
        {**row, "identifiers": _identifiers(connection, asset_id)}
    )


def inventory_filter(query: AssetQuery):
    params = query.model_dump()
    filters = []
    if query.archived != "all":
        filters.append(
            "a.archived_at IS NULL"
            if query.archived == "active"
            else "a.archived_at IS NOT NULL"
        )
    for field in ("category_id", "status", "condition"):
        if params[field] is not None:
            filters.append(f"a.{field} = :{field}")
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
    return where, f"{order} {direction} NULLS LAST, a.id {direction}", params


def list_assets(connection: Connection, query: AssetQuery) -> Page[AssetListItem]:
    where, order, params = inventory_filter(query)
    total = connection.execute(
        text(f"SELECT count(*) FROM assets a WHERE {where}"), params
    ).scalar_one()
    rows = connection.execute(
        text(f"""
            SELECT {SUMMARY_COLUMNS}, (
                SELECT i.identifier_value FROM asset_identifiers i
                WHERE i.asset_id = a.id AND i.identifier_type = 'serial'
                ORDER BY i.slot LIMIT 1
            ) AS serial_number
            FROM assets a WHERE {where}
            ORDER BY {order}
            LIMIT :limit OFFSET :offset
        """),
        params,
    ).mappings()
    return Page[AssetListItem](
        items=[AssetListItem.model_validate(row) for row in rows],
        total=total,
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
