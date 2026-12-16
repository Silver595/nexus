import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.assets.models import Input, PageQuery
from app.people.models import PEOPLE_FIELDS
from app.spreadsheets.files import MAX_COLUMNS, MAX_HEADER, MAX_ROWS

FIELDS = {
    "asset_code": "Asset code",
    "name": "Asset name",
    "category_id": "Category",
    "manufacturer": "Manufacturer",
    "model": "Model",
    "status": "Status",
    "condition": "Condition",
    "purchase_date": "Purchase date",
    "purchase_cost": "Purchase cost",
    "currency": "Currency",
    "warranty_expiry": "Warranty expiry",
    "description": "Description",
}
ATTRIBUTES = {
    "processor": "Processor",
    "ram_gb": "RAM (GB)",
    "storage_gb": "Storage (GB)",
    "storage_type": "Storage type",
    "operating_system": "Operating system",
    "color": "Color",
    "screen_size_inches": "Screen size (inches)",
    "resolution": "Resolution",
    "port_count": "Port count",
    "management_ip": "Management IP",
    "firmware_version": "Firmware version",
}
IDENTIFIERS = {
    "serial": ("Serial number", 8),
    "imei": ("IMEI", 2),
    "service_tag": ("Service tag", 1),
    "barcode": ("Barcode", 8),
}
OPTIONS = (
    FIELDS
    | {f"spec.{key}": f"Spec: {label}" for key, label in ATTRIBUTES.items()}
    | {key: label for key, (label, _) in IDENTIFIERS.items()}
    | {"clear_fields": "Clear fields"}
)


def token(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


ALIASES = (
    {token(label): field for field, label in OPTIONS.items()}
    | {token(field): field for field in OPTIONS}
    | {token(label): f"spec.{field}" for field, label in ATTRIBUTES.items()}
    | {
        "code": "asset_code",
        "assetid": "asset_code",
        "inventoryid": "asset_code",
        "categoryname": "category_id",
        "brand": "manufacturer",
        "product": "model",
        "cost": "purchase_cost",
        "price": "purchase_cost",
        "warrantyend": "warranty_expiry",
        "sn": "serial",
        "serialno": "serial",
        "serial": "serial",
        "itembarcode": "barcode",
        "os": "spec.operating_system",
        "ramgb": "spec.ram_gb",
        "storagegb": "spec.storage_gb",
    }
)
for kind, (title, limit) in IDENTIFIERS.items():
    for n in range(1, limit + 1):
        ALIASES[token(title + str(n))] = kind
        ALIASES[kind + str(n)] = kind


ImportTarget = Literal["assets", "people"]
PEOPLE_OPTIONS = dict(PEOPLE_FIELDS)
PEOPLE_ALIASES = {token(label): field for field, label in PEOPLE_FIELDS} | {
    "name": "full_name",
    "employeeid": "person_code",
    "personid": "person_code",
    "code": "person_code",
}


class ImportQuery(PageQuery):
    target: ImportTarget = "assets"


class Selection(Input):
    worksheet: str = Field(min_length=1, max_length=31)
    header_row: int = Field(default=1, ge=1, le=MAX_HEADER)


class Preview(Selection):
    target: ImportTarget = "assets"
    mapping: dict[int, str] = Field(default_factory=dict, max_length=MAX_COLUMNS)
    default_category: UUID | None = None
    category_aliases: dict[str, UUID] = Field(default_factory=dict, max_length=100)
    skip_rows: set[int] = Field(default_factory=set, max_length=MAX_ROWS)
    match_codes: dict[int, str] = Field(default_factory=dict, max_length=250)
    nexus_csv: bool = False

    @model_validator(mode="after")
    def valid_definition(self):
        if self.target == "people" and (
            self.default_category or self.category_aliases or self.match_codes
        ):
            raise ValueError("People imports match only by person code.")
        options = PEOPLE_OPTIONS if self.target == "people" else OPTIONS
        counts: dict[str, int] = {}
        for position, field in self.mapping.items():
            if not 1 <= position <= MAX_COLUMNS or field not in options:
                raise ValueError("Invalid mapped column.")
            counts[field] = counts.get(field, 0) + 1
            if counts[field] > (IDENTIFIERS[field][1] if field in IDENTIFIERS else 1):
                raise ValueError("Too many columns map to the same field.")
        if any(
            not 1 <= row <= MAX_ROWS + MAX_HEADER
            for row in self.skip_rows | self.match_codes.keys()
        ):
            raise ValueError("Invalid source row.")
        if any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", code)
            for code in self.match_codes.values()
        ):
            raise ValueError("Invalid manual asset code.")
        if any(
            not 1 <= len(name.strip()) <= 80 or "\x00" in name
            for name in self.category_aliases
        ):
            raise ValueError("Invalid category alias.")
        return self


class Confirm(Input):
    preview_token: UUID
    mode: Literal["strict", "valid"]
    approve_updates: bool = False


class SheetColumn(Input):
    position: int
    label: str
    suggestion: str | None = None
    duplicate: bool = False


class Worksheet(Input):
    name: str
    header_row: int


class Sheet(Input):
    columns: list[SheetColumn]
    sample: list[list[str | int | float | bool | None]]


class StoredPreview(Preview):
    execution: Literal["strict", "valid"] | None = None
    approve_updates: bool | None = None


class ImportJob(Input):
    target: ImportTarget = "assets"
    id: UUID
    filename: str
    checksum: str
    sheets: list[Worksheet]
    configuration: StoredPreview | None
    preview_token: UUID | None
    status: Literal["draft", "ready", "complete", "expired"]
    counts: dict[str, int]
    created_at: datetime
    completed_at: datetime | None
    expires_at: datetime


class ImportRow(Input):
    source_row: int
    category: Literal["new", "update", "unchanged", "conflict", "invalid", "skipped"]
    asset_code: str | None = None
    asset_id: UUID | None = None
    version: int | None = None
    changes: dict | None = None
    before: dict | None = None
    field: str | None = None
    reason: str | None = None


class Export(Input):
    format: Literal["csv", "xlsx"]
    scope: Literal["active", "filtered", "selected", "archived"]
    filters: dict[str, str] = Field(default_factory=dict, max_length=8)
    asset_ids: list[UUID] = Field(default_factory=list, max_length=1000)

    @field_validator("filters")
    @classmethod
    def limit_filters(cls, filters):
        if any(len(value) > 128 for value in filters.values()):
            raise ValueError("Invalid export filters.")
        return filters
