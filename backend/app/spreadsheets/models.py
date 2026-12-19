import re
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.assets.models import Input, PageQuery
from app.people.models import PEOPLE_FIELDS
from app.spreadsheets.files import MAX_COLUMNS, MAX_HEADER, MAX_ROWS, MAX_SHEETS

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
    | {
        "stock_quantity": "Quantity",
        "stock_key": "Stock item key",
        "stock_location": "Stock location",
        "employee": "Employee reference",
        "assigned_at": "Assignment date",
        "tracking_mode": "Tracking mode",
        "stock_reference": "Stock movement reference",
        "broad_category": "Broad category",
        "model_id": "Catalog model",
        "ownership": "Ownership",
        "vendor": "Vendor",
        "invoice_reference": "Invoice reference",
        "tax_basis": "Tax basis",
    }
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
        "assetserielnumber": "serial",
        "assetserialnumber": "serial",
        "assetcurretstatus": "status",
        "assetcurrentstatus": "status",
        "qty": "stock_quantity",
        "withperson": "employee",
        "purchasecostexclgst": "purchase_cost",
        "warrantyexpirydate": "warranty_expiry",
        "location": "stock_location",
        "broadcategory": "broad_category",
        "parentcategory": "broad_category",
        "assetcategory": "category_id",
        "assettype": "category_id",
        "catalogmodel": "model_id",
        "modelreference": "model_id",
        "modelcatalog": "model_id",
        "owner": "ownership",
        "sourceownership": "ownership",
        "supplier": "vendor",
        "purchasevendor": "vendor",
        "invoiceno": "invoice_reference",
        "invoicenumber": "invoice_reference",
        "invoice": "invoice_reference",
        "gstbasis": "tax_basis",
    }
)
for kind, (title, limit) in IDENTIFIERS.items():
    for n in range(1, limit + 1):
        ALIASES[token(title + str(n))] = kind
        ALIASES[kind + str(n)] = kind


ImportTarget = Literal["assets", "people", "licenses"]
PEOPLE_OPTIONS = dict(PEOPLE_FIELDS)
PEOPLE_ALIASES = {token(label): field for field, label in PEOPLE_FIELDS} | {
    "name": "full_name",
    "employeeid": "person_code",
    "personid": "person_code",
    "code": "person_code",
}
LICENSE_FIELDS = {
    "reference": "Entitlement reference",
    "publisher": "Publisher",
    "name": "Product name",
    "edition": "Edition or plan",
    "product_version": "Product version",
    "license_type": "License type",
    "allocation_model": "Allocation model",
    "quantity": "Purchased quantity",
    "vendor": "Vendor",
    "invoice_reference": "Invoice reference",
    "purchased_on": "Purchase date",
    "effective_on": "Effective date",
    "expires_on": "Expiry date",
    "renewal_on": "Renewal date",
    "billing_frequency": "Billing frequency",
    "amount": "Amount",
    "currency": "Currency",
}
LICENSE_ALIASES = {token(label): field for field, label in LICENSE_FIELDS.items()}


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
    use_cached_values: bool = False
    exclude_columns: set[int] = Field(default_factory=set, max_length=MAX_COLUMNS)
    location_aliases: dict[str, UUID] = Field(default_factory=dict, max_length=100)
    employee_aliases: dict[str, UUID] = Field(default_factory=dict, max_length=100)
    model_aliases: dict[str, UUID] = Field(default_factory=dict, max_length=100)
    vendor_aliases: dict[str, UUID] = Field(default_factory=dict, max_length=100)
    approve_new_procurements: bool = False
    allow_unknown_assignment_dates: bool = False
    evidence_observed_at: date | None = None
    stock_mode: Literal["initialize", "balance", "addition"] | None = None
    apply_assignments: bool = False
    preset_id: UUID | None = None
    preset_revision: int | None = None

    @model_validator(mode="after")
    def valid_definition(self):
        if self.target != "assets" and (
            self.default_category
            or self.category_aliases
            or self.match_codes
            or self.location_aliases
            or self.employee_aliases
            or self.model_aliases
            or self.vendor_aliases
            or self.approve_new_procurements
            or self.allow_unknown_assignment_dates
            or self.evidence_observed_at
            or self.stock_mode
            or self.apply_assignments
            or self.use_cached_values
            or self.preset_id
            or self.preset_revision
        ):
            raise ValueError("These mapping options apply to asset imports only.")
        options = {
            "people": PEOPLE_OPTIONS,
            "licenses": LICENSE_FIELDS,
            "assets": OPTIONS,
        }[self.target]
        counts: dict[str, int] = {}
        for position, field in self.mapping.items():
            if not 1 <= position <= MAX_COLUMNS or (
                field not in options
                and not (
                    self.target == "assets"
                    and re.fullmatch(r"field\.[a-z][a-z0-9_]{0,39}", field)
                )
            ):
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
            for name in self.category_aliases.keys()
            | self.location_aliases.keys()
            | self.employee_aliases.keys()
            | self.model_aliases.keys()
            | self.vendor_aliases.keys()
        ):
            raise ValueError("Invalid category alias.")
        if self.exclude_columns & self.mapping.keys() or any(
            not 1 <= position <= MAX_COLUMNS for position in self.exclude_columns
        ):
            raise ValueError("Map or exclude each column once.")
        return self


class WorkbookPreview(Input):
    worksheets: list[Preview] = Field(min_length=1, max_length=MAX_SHEETS)

    @model_validator(mode="after")
    def selected_sheets(self):
        if len({sheet.worksheet for sheet in self.worksheets}) != len(
            self.worksheets
        ) or any(sheet.target != "assets" for sheet in self.worksheets):
            raise ValueError("Select each asset worksheet once.")
        return self


class PresetInput(Input):
    name: str = Field(min_length=1, max_length=80)
    revision: int | None = Field(default=None, gt=0)
    definition: Preview


class Preset(Input):
    id: UUID
    name: str
    revision: int
    matches: bool
    definition: Preview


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
    empty: bool = Field(default=False, exclude_if=lambda empty: not empty)


class Sheet(Input):
    columns: list[SheetColumn]
    sample: list[list[str | int | float | bool | None]]
    presets: list[Preset] = Field(default_factory=list)


class StoredPreview(Preview):
    execution: Literal["strict", "valid"] | None = None
    approve_updates: bool | None = None
    category_revisions: dict[str, int] | None = None
    model_versions: dict[str, int] | None = None
    procurement_versions: dict[str, int] | None = None
    worksheets: list[Preview] | None = None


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
    worksheet: str = ""
    category: Literal["new", "update", "unchanged", "conflict", "invalid", "skipped"]
    asset_code: str | None = None
    asset_id: UUID | None = None
    version: int | None = None
    changes: dict | None = None
    before: dict | None = None
    field: str | None = None
    reason: str | None = None
    identity: list[str] = Field(default_factory=list, exclude=True)


class Export(Input):
    format: Literal["csv", "xlsx"]
    scope: Literal["active", "filtered", "selected", "archived"]
    filters: dict[str, str] = Field(default_factory=dict, max_length=8)
    asset_ids: list[UUID] = Field(default_factory=list, max_length=1000)
    layout: Literal["legacy", "inventory", "roundtrip"] = "legacy"

    @field_validator("filters")
    @classmethod
    def limit_filters(cls, filters):
        if any(len(value) > 128 for value in filters.values()):
            raise ValueError("Invalid export filters.")
        return filters
