import re
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from psycopg.types.json import Jsonb
from pydantic import (
    Field,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    field_validator,
)
from sqlalchemy import Connection, text

from app.assets import definitions
from app.assets.api import read, write
from app.assets.models import (
    CURRENCIES,
    Input,
    Name,
    Page,
    PageQuery,
    Profile,
    ShortText,
    TaxBasis,
    TrackingMode,
    Version,
    asset_attributes,
)
from app.assets.store import CATEGORY_PATHS, problem

Archive = Literal["active", "archived", "all"]
LongLabel = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]


def collapse(value):
    return " ".join(value.split()) if isinstance(value, str) else value


def strip_none(value):
    return (value.strip() or None) if isinstance(value, str) else value


def archive_filter(state: Archive, alias: str) -> str:
    return {
        "active": f"{alias}.archived_at IS NULL",
        "archived": f"{alias}.archived_at IS NOT NULL",
        "all": "true",
    }[state]


def search_pattern(value: str) -> str:
    return (
        "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    )


def paginate(
    connection: Connection,
    schema,
    query: PageQuery,
    select: str,
    count: str,
    params: dict,
):
    total = connection.execute(text(count), params).scalar_one()
    rows = connection.execute(text(select), params).mappings()
    return Page[schema](
        items=[schema.model_validate(row) for row in rows],
        total=total,
        limit=query.limit,
        offset=query.offset,
    )


def check_version(row, version: int, label: str) -> None:
    if row["version"] != version:
        raise problem(
            409,
            "stale_version",
            f"This {label} has changed. Reload it before retrying.",
            current_version=row["version"],
        )


# --- Asset models ---


class AssetModelInput(Input):
    category_id: UUID
    manufacturer: ShortText | None = None
    name: ShortText
    suggested_name: Name | None = None
    default_attributes: dict[str, StrictStr | StrictInt | StrictFloat] = Field(
        default_factory=dict, max_length=8
    )
    default_field_values: definitions.FieldValues = Field(default_factory=dict)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("manufacturer", "name", mode="before")
    @classmethod
    def normalize_names(cls, value):
        cleaned = collapse(value)
        return cleaned or None if isinstance(cleaned, str) else cleaned

    @field_validator("suggested_name", "notes", mode="before")
    @classmethod
    def clean_optional(cls, value):
        return strip_none(value)


class AssetModelPatch(AssetModelInput, Version):
    pass


class AssetModel(Version):
    id: UUID
    category_id: UUID
    category_name: str
    category_path: str
    attribute_profile: Profile
    tracking_mode: TrackingMode
    manufacturer: str | None
    name: str
    suggested_name: str | None
    default_attributes: dict[str, str | int | float]
    default_field_values: definitions.FieldValues
    notes: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class AssetModelQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=128)
    category_id: UUID | None = None
    tracking_mode: TrackingMode | None = None
    archived: Archive = "active"

    @field_validator("q", mode="before")
    @classmethod
    def clean_q(cls, value):
        return strip_none(value)


MODEL_SELECT = """
    SELECT m.id, m.category_id, c.name AS category_name, cp.path AS category_path,
        c.attribute_profile, c.tracking_mode, m.manufacturer, m.name, m.suggested_name,
        m.default_attributes, m.default_field_values, m.notes, m.version,
        m.created_at, m.updated_at, m.archived_at
    FROM asset_models m
    JOIN asset_categories c ON c.id = m.category_id
    JOIN category_paths cp ON cp.id = c.id
"""


def list_models(connection: Connection, query: AssetModelQuery) -> Page[AssetModel]:
    filters = [archive_filter(query.archived, "m")]
    params = query.model_dump()
    if query.category_id is not None:
        filters.append("""
            m.category_id IN (
                WITH RECURSIVE subtree AS (
                    SELECT id FROM asset_categories WHERE id = :category_id
                    UNION ALL
                    SELECT c.id FROM asset_categories c JOIN subtree s ON c.parent_id = s.id
                )
                SELECT id FROM subtree
            )
        """)
    if query.tracking_mode is not None:
        filters.append("c.tracking_mode = :tracking_mode")
    if query.q:
        params["pattern"] = search_pattern(query.q)
        filters.append(
            "(m.name ILIKE :pattern OR coalesce(m.manufacturer, '') ILIKE :pattern "
            "OR coalesce(m.suggested_name, '') ILIKE :pattern OR cp.path ILIKE :pattern)"
        )
    where = " AND ".join(filters)
    return paginate(
        connection,
        AssetModel,
        query,
        f"{CATEGORY_PATHS} {MODEL_SELECT} WHERE {where} "
        "ORDER BY lower(coalesce(m.manufacturer, '')), lower(m.name), m.id LIMIT :limit OFFSET :offset",
        f"{CATEGORY_PATHS} SELECT count(*) FROM asset_models m JOIN asset_categories c ON c.id = m.category_id JOIN category_paths cp ON cp.id = c.id WHERE {where}",
        params,
    )


def get_model(connection: Connection, model_id: UUID) -> AssetModel:
    row = (
        connection.execute(
            text(f"{CATEGORY_PATHS} {MODEL_SELECT} WHERE m.id = :id"),
            {"id": model_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "model_not_found", "Model not found.")
    return AssetModel.model_validate(row)


def save_model(
    connection: Connection, payload: AssetModelInput, model_id: UUID | None = None
) -> AssetModel:
    before = None
    if model_id is not None:
        before = (
            connection.execute(
                text("SELECT * FROM asset_models WHERE id = :id FOR UPDATE"),
                {"id": model_id},
            )
            .mappings()
            .one_or_none()
        )
        if before is None:
            raise problem(404, "model_not_found", "Model not found.")
        check_version(before, payload.version, "model")
        if before["archived_at"] is not None:
            raise problem(409, "model_archived", "Restore this model before editing.")
        if (
            payload.category_id != before["category_id"]
            and connection.execute(
                text("SELECT 1 FROM assets WHERE model_id = :id LIMIT 1"),
                {"id": model_id},
            ).scalar_one_or_none()
        ):
            raise problem(
                409,
                "model_in_use",
                "Create a new model instead of changing the category of a model referenced by assets.",
            )
    cat = definitions.lock_categories(connection, [payload.category_id]).get(
        payload.category_id
    )
    if cat is None:
        raise problem(422, "invalid_category", "Select an existing asset category.")
    try:
        attributes = asset_attributes(
            cat["attribute_profile"], payload.default_attributes
        )
    except ValueError:
        raise problem(
            422,
            "invalid_attributes",
            f"Model specification defaults must match the {cat['attribute_profile']} category profile.",
        ) from None
    field_defs = definitions.load_definitions(connection, [payload.category_id])[
        payload.category_id
    ]
    field_values = definitions.validate_defaults(
        field_defs, payload.default_field_values
    )
    params = {
        "category_id": payload.category_id,
        "manufacturer": payload.manufacturer,
        "name": payload.name,
        "suggested_name": payload.suggested_name,
        "default_attributes": Jsonb(attributes),
        "default_field_values": Jsonb(field_values),
        "notes": payload.notes,
    }
    if model_id is None:
        model_id = connection.execute(
            text("""
                INSERT INTO asset_models (
                    category_id, manufacturer, name, suggested_name,
                    default_attributes, default_field_values, notes
                )
                VALUES (
                    :category_id, :manufacturer, :name, :suggested_name,
                    :default_attributes, :default_field_values, :notes
                )
                RETURNING id
            """),
            params,
        ).scalar_one()
    else:
        connection.execute(
            text("""
                UPDATE asset_models SET
                    category_id = :category_id, manufacturer = :manufacturer, name = :name,
                    suggested_name = :suggested_name, default_attributes = :default_attributes,
                    default_field_values = :default_field_values, notes = :notes,
                    version = version + 1, updated_at = statement_timestamp()
                WHERE id = :id
            """),
            params | {"id": model_id},
        )
    return get_model(connection, model_id)


def model_state(
    connection: Connection, model_id: UUID, version: int, archive: bool
) -> AssetModel:
    row = (
        connection.execute(
            text(
                "SELECT id, version, archived_at FROM asset_models WHERE id = :id FOR UPDATE"
            ),
            {"id": model_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "model_not_found", "Model not found.")
    check_version(row, version, "model")
    if (row["archived_at"] is not None) == archive:
        raise problem(
            409, "archive_state", "The model is already in the requested archive state."
        )
    connection.execute(
        text("""
            UPDATE asset_models SET
                archived_at = CASE WHEN :archive THEN statement_timestamp() ELSE NULL END,
                version = version + 1, updated_at = statement_timestamp()
            WHERE id = :id
        """),
        {"id": model_id, "archive": archive},
    )
    return get_model(connection, model_id)


# --- Vendors ---


class VendorInput(Input):
    name: LongLabel
    contact_name: LongLabel | None = None
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=50)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("name", "contact_name", mode="before")
    @classmethod
    def clean_label(cls, value):
        cleaned = collapse(value)
        return cleaned or None if isinstance(cleaned, str) else cleaned

    @field_validator("email", "phone", "notes", mode="before")
    @classmethod
    def clean_opt(cls, value):
        return strip_none(value)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        if value and not re.fullmatch(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", value):
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value):
        if value and not any(ch.isdecimal() for ch in value):
            raise ValueError("A phone number must contain digits.")
        return value


class VendorPatch(VendorInput, Version):
    pass


class Vendor(VendorInput, Version):
    id: UUID
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class VendorQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=128)
    archived: Archive = "active"

    @field_validator("q", mode="before")
    @classmethod
    def clean_q(cls, value):
        return strip_none(value)


def list_vendors(connection: Connection, query: VendorQuery) -> Page[Vendor]:
    filters = [archive_filter(query.archived, "v")]
    params = query.model_dump()
    if query.q:
        params["pattern"] = search_pattern(query.q)
        filters.append(
            "(v.name ILIKE :pattern OR coalesce(v.contact_name, '') ILIKE :pattern)"
        )
    where = " AND ".join(filters)
    return paginate(
        connection,
        Vendor,
        query,
        f"SELECT * FROM vendors v WHERE {where} ORDER BY lower(v.name), v.id LIMIT :limit OFFSET :offset",
        f"SELECT count(*) FROM vendors v WHERE {where}",
        params,
    )


def get_vendor(connection: Connection, vendor_id: UUID) -> Vendor:
    row = (
        connection.execute(
            text("SELECT * FROM vendors WHERE id = :id"), {"id": vendor_id}
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "vendor_not_found", "Vendor not found.")
    return Vendor.model_validate(row)


def save_vendor(
    connection: Connection, payload: VendorInput, vendor_id: UUID | None = None
) -> Vendor:
    if vendor_id is not None:
        before = (
            connection.execute(
                text("SELECT * FROM vendors WHERE id = :id FOR UPDATE"),
                {"id": vendor_id},
            )
            .mappings()
            .one_or_none()
        )
        if before is None:
            raise problem(404, "vendor_not_found", "Vendor not found.")
        check_version(before, payload.version, "vendor")
        if before["archived_at"] is not None:
            raise problem(409, "vendor_archived", "Restore this vendor before editing.")
    values = payload.model_dump(exclude={"version"})
    if vendor_id is None:
        cols = ", ".join(values)
        binds = ", ".join(f":{col}" for col in values)
        vendor_id = connection.execute(
            text(f"INSERT INTO vendors ({cols}) VALUES ({binds}) RETURNING id"), values
        ).scalar_one()
    else:
        assign = ", ".join(f"{col} = :{col}" for col in values)
        connection.execute(
            text(
                f"UPDATE vendors SET {assign}, version = version + 1, updated_at = statement_timestamp() WHERE id = :id"
            ),
            values | {"id": vendor_id},
        )
    return get_vendor(connection, vendor_id)


def vendor_state(
    connection: Connection, vendor_id: UUID, version: int, archive: bool
) -> Vendor:
    row = (
        connection.execute(
            text(
                "SELECT id, version, archived_at FROM vendors WHERE id = :id FOR UPDATE"
            ),
            {"id": vendor_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "vendor_not_found", "Vendor not found.")
    check_version(row, version, "vendor")
    if (row["archived_at"] is not None) == archive:
        raise problem(
            409,
            "archive_state",
            "The vendor is already in the requested archive state.",
        )
    connection.execute(
        text("""
            UPDATE vendors SET
                archived_at = CASE WHEN :archive THEN statement_timestamp() ELSE NULL END,
                version = version + 1, updated_at = statement_timestamp()
            WHERE id = :id
        """),
        {"id": vendor_id, "archive": archive},
    )
    return get_vendor(connection, vendor_id)


# --- Procurements ---


class ProcurementInput(Input):
    vendor_id: UUID
    invoice_reference: LongLabel
    purchase_date: date | None = None
    currency: str | None = None
    tax_basis: TaxBasis | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("invoice_reference", mode="before")
    @classmethod
    def clean_invoice(cls, value):
        return collapse(value)

    @field_validator("currency")
    @classmethod
    def valid_currency(cls, value):
        if value is not None:
            value = value.strip().upper()
            if value not in CURRENCIES:
                raise ValueError("Use an ISO 4217 currency code.")
        return value

    @field_validator("notes", mode="before")
    @classmethod
    def clean_notes(cls, value):
        return strip_none(value)


class ProcurementPatch(ProcurementInput, Version):
    pass


class Procurement(ProcurementInput, Version):
    id: UUID
    vendor_name: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class ProcurementQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=128)
    vendor_id: UUID | None = None
    archived: Archive = "active"

    @field_validator("q", mode="before")
    @classmethod
    def clean_q(cls, value):
        return strip_none(value)


def list_procurements(
    connection: Connection, query: ProcurementQuery
) -> Page[Procurement]:
    filters = [archive_filter(query.archived, "p")]
    params = query.model_dump()
    if query.vendor_id is not None:
        filters.append("p.vendor_id = :vendor_id")
    if query.q:
        params["pattern"] = search_pattern(query.q)
        filters.append("(p.invoice_reference ILIKE :pattern OR v.name ILIKE :pattern)")
    where = " AND ".join(filters)
    return paginate(
        connection,
        Procurement,
        query,
        f"SELECT p.*, v.name AS vendor_name FROM procurements p JOIN vendors v ON v.id = p.vendor_id "
        f"WHERE {where} ORDER BY p.purchase_date DESC NULLS LAST, lower(v.name), lower(p.invoice_reference), p.id "
        "LIMIT :limit OFFSET :offset",
        f"SELECT count(*) FROM procurements p JOIN vendors v ON v.id = p.vendor_id WHERE {where}",
        params,
    )


def get_procurement(connection: Connection, procurement_id: UUID) -> Procurement:
    row = (
        connection.execute(
            text(
                "SELECT p.*, v.name AS vendor_name FROM procurements p JOIN vendors v ON v.id = p.vendor_id WHERE p.id = :id"
            ),
            {"id": procurement_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "procurement_not_found", "Procurement record not found.")
    return Procurement.model_validate(row)


def save_procurement(
    connection: Connection,
    payload: ProcurementInput,
    procurement_id: UUID | None = None,
) -> Procurement:
    before = None
    if procurement_id is not None:
        before = (
            connection.execute(
                text("SELECT * FROM procurements WHERE id = :id FOR UPDATE"),
                {"id": procurement_id},
            )
            .mappings()
            .one_or_none()
        )
        if before is None:
            raise problem(404, "procurement_not_found", "Procurement record not found.")
        check_version(before, payload.version, "procurement record")
        if before["archived_at"] is not None:
            raise problem(
                409,
                "procurement_archived",
                "Restore this procurement record before editing.",
            )
    if before is None or payload.vendor_id != before["vendor_id"]:
        if not connection.execute(
            text(
                "SELECT 1 FROM vendors WHERE id = :id AND archived_at IS NULL FOR SHARE"
            ),
            {"id": payload.vendor_id},
        ).scalar_one_or_none():
            raise problem(422, "invalid_vendor", "Select an active vendor.")
    values = payload.model_dump(exclude={"version"})
    if procurement_id is None:
        cols = ", ".join(values)
        binds = ", ".join(f":{col}" for col in values)
        procurement_id = connection.execute(
            text(f"INSERT INTO procurements ({cols}) VALUES ({binds}) RETURNING id"),
            values,
        ).scalar_one()
    else:
        assign = ", ".join(f"{col} = :{col}" for col in values)
        connection.execute(
            text(
                f"UPDATE procurements SET {assign}, version = version + 1, updated_at = statement_timestamp() WHERE id = :id"
            ),
            values | {"id": procurement_id},
        )
    return get_procurement(connection, procurement_id)


def procurement_state(
    connection: Connection, procurement_id: UUID, version: int, archive: bool
) -> Procurement:
    row = (
        connection.execute(
            text(
                "SELECT id, version, archived_at FROM procurements WHERE id = :id FOR UPDATE"
            ),
            {"id": procurement_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "procurement_not_found", "Procurement record not found.")
    check_version(row, version, "procurement record")
    if (row["archived_at"] is not None) == archive:
        raise problem(
            409,
            "archive_state",
            "The procurement record is already in the requested archive state.",
        )
    connection.execute(
        text("""
            UPDATE procurements SET
                archived_at = CASE WHEN :archive THEN statement_timestamp() ELSE NULL END,
                version = version + 1, updated_at = statement_timestamp()
            WHERE id = :id
        """),
        {"id": procurement_id, "archive": archive},
    )
    return get_procurement(connection, procurement_id)


# --- Routes ---

router = APIRouter(prefix="/api/v1", tags=["catalog and procurement"])


@router.get("/asset-models")
def asset_models(
    request: Request, query: Annotated[AssetModelQuery, Query()]
) -> Page[AssetModel]:
    with read(request) as connection:
        return list_models(connection, query)


@router.post("/asset-models", status_code=201)
def create_asset_model(request: Request, payload: AssetModelInput) -> AssetModel:
    with write(request) as (connection, _):
        return save_model(connection, payload)


@router.get("/asset-models/{id}")
def asset_model(request: Request, id: UUID) -> AssetModel:
    with read(request) as connection:
        return get_model(connection, id)


@router.patch("/asset-models/{id}")
def edit_asset_model(
    request: Request, id: UUID, payload: AssetModelPatch
) -> AssetModel:
    with write(request) as (connection, _):
        return save_model(connection, payload, id)


@router.post("/asset-models/{id}/{action}")
def asset_model_state(
    request: Request, id: UUID, action: Literal["archive", "restore"], payload: Version
) -> AssetModel:
    with write(request) as (connection, _):
        return model_state(connection, id, payload.version, action == "archive")


@router.get("/vendors")
def vendors(request: Request, query: Annotated[VendorQuery, Query()]) -> Page[Vendor]:
    with read(request) as connection:
        return list_vendors(connection, query)


@router.post("/vendors", status_code=201)
def create_vendor(request: Request, payload: VendorInput) -> Vendor:
    with write(request) as (connection, _):
        return save_vendor(connection, payload)


@router.get("/vendors/{id}")
def vendor(request: Request, id: UUID) -> Vendor:
    with read(request) as connection:
        return get_vendor(connection, id)


@router.patch("/vendors/{id}")
def edit_vendor(request: Request, id: UUID, payload: VendorPatch) -> Vendor:
    with write(request) as (connection, _):
        return save_vendor(connection, payload, id)


@router.post("/vendors/{id}/{action}")
def vendor_archive_state(
    request: Request, id: UUID, action: Literal["archive", "restore"], payload: Version
) -> Vendor:
    with write(request) as (connection, _):
        return vendor_state(connection, id, payload.version, action == "archive")


@router.get("/procurements")
def procurements(
    request: Request, query: Annotated[ProcurementQuery, Query()]
) -> Page[Procurement]:
    with read(request) as connection:
        return list_procurements(connection, query)


@router.post("/procurements", status_code=201)
def create_procurement(request: Request, payload: ProcurementInput) -> Procurement:
    with write(request) as (connection, _):
        return save_procurement(connection, payload)


@router.get("/procurements/{id}")
def procurement(request: Request, id: UUID) -> Procurement:
    with read(request) as connection:
        return get_procurement(connection, id)


@router.patch("/procurements/{id}")
def edit_procurement(
    request: Request, id: UUID, payload: ProcurementPatch
) -> Procurement:
    with write(request) as (connection, _):
        return save_procurement(connection, payload, id)


@router.post("/procurements/{id}/{action}")
def procurement_archive_state(
    request: Request, id: UUID, action: Literal["archive", "restore"], payload: Version
) -> Procurement:
    with write(request) as (connection, _):
        return procurement_state(connection, id, payload.version, action == "archive")
