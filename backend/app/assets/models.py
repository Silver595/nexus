import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    IPvAnyAddress,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.assets.definitions import Definition, FieldValues, Revision, TrackingMode

Profile = Literal["general", "computer", "mobile", "monitor", "network"]
Status = Literal["available", "in_use", "maintenance", "retired", "missing", "disposed"]
Condition = Literal["new", "good", "fair", "damaged", "non_functional", "unknown"]
TaxBasis = Literal["excl_gst", "incl_gst", "exempt", "unknown"]
IdentifierType = Literal["serial", "imei", "service_tag", "barcode"]
Action = Literal[
    "created",
    "updated",
    "identifiers_changed",
    "archived",
    "restored",
    "assigned",
    "returned",
    "transferred",
]

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
ShortText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Code = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"
    ),
]
VersionNumber = Annotated[int, Field(strict=True, ge=1, le=2147483647)]
# Alphabetic ISO 4217 codes from iso-codes 4.20.1, excluding test/no-currency.
CURRENCIES = frozenset(
    """
AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BHD BIF BMD BND BOB BOV BRL BSD BTN BWP BYN BZD
CAD CDF CHE CHF CHW CLF CLP CNY COP COU CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP
GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR
KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN
MXV MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD
SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX
USD USN UYI UYU UYW UZS VED VES VND VUV WST XAD XAF XAG XAU XBA XBB XBC XBD XCD XCG XDR XOF XPD
XPF XPT XSU XUA YER ZAR ZMW ZWG
""".split()
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    @field_validator("*", mode="before")
    @classmethod
    def reject_nul(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("NUL characters are unsupported.")
        return value


class CategoryMetadata(Input):
    name: Annotated[str, StringConstraints(min_length=1, max_length=80)] | None = None
    description: str | None = Field(default=None, max_length=1000)
    parent_id: UUID | None = None

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return " ".join(value.split()) if isinstance(value, str) else value

    @model_validator(mode="after")
    def non_null_name(self):
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Category name cannot be null.")
        return self


class CategoryPatch(CategoryMetadata):
    revision: Revision | None = None


class CategoryCreate(CategoryMetadata):
    name: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    attribute_profile: Profile | None = None
    tracking_mode: TrackingMode = "individual"


class Category(BaseModel):
    id: UUID
    name: str
    description: str | None
    parent_id: UUID | None = None
    parent_name: str | None = None
    path: str = ""
    attribute_profile: Profile
    tracking_mode: TrackingMode = "individual"
    definition_revision: int = 1
    fields: list[Definition] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class IdentifierInput(Input):
    identifier_type: IdentifierType
    identifier_value: str = Field(min_length=1, max_length=128)
    slot: int = Field(default=1, strict=True, ge=1, le=8)

    @model_validator(mode="after")
    def check_identifier(self):
        value = self.identifier_value.strip()
        if not value or any(
            ord(char) < 32 or ord(char) == 127 for char in self.identifier_value
        ):
            raise ValueError(
                "Identifier must contain a non-blank value without control characters."
            )
        if self.identifier_type == "service_tag" and self.slot != 1:
            raise ValueError("Service tags use slot 1.")
        if self.identifier_type == "imei":
            if self.slot > 2 or not re.fullmatch(r"[0-9]{15}", value):
                raise ValueError("IMEI requires 15 digits and slot 1 or 2.")
        return self

    def validate_checksum(self):
        if self.identifier_type == "imei":
            value = self.identifier_value.strip()
            digits = (int(digit) * (1 + index % 2) for index, digit in enumerate(value))
            if (
                value == "0" * 15
                or sum(digit - 9 if digit > 9 else digit for digit in digits) % 10
            ):
                raise ValueError("Invalid IMEI check digit.")
        return self


class Identifier(IdentifierInput):
    id: UUID
    created_at: datetime


class AssetFields(Input):
    asset_code: Code | None = None
    name: Name | None = None
    category_id: UUID | None = None
    manufacturer: ShortText | None = None
    model: ShortText | None = None
    status: Status | None = None
    condition: Condition | None = None
    purchase_date: date | None = None
    purchase_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    currency: str | None = None
    warranty_expiry: date | None = None
    description: str | None = Field(default=None, max_length=2000)
    custom_attributes: dict[str, StrictStr | StrictInt | StrictFloat] = Field(
        default_factory=dict, max_length=8
    )
    identifiers: list[IdentifierInput] = Field(default_factory=list, max_length=12)
    field_values: FieldValues = Field(default_factory=dict)
    inventory_location_id: UUID | None = None
    model_id: UUID | None = None
    procurement_id: UUID | None = None
    ownership: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
        ]
        | None
    ) = None
    tax_basis: TaxBasis | None = None

    @field_validator("currency")
    @classmethod
    def currency_code(cls, value: str | None):
        if value is not None:
            value = value.strip().upper()
            if value not in CURRENCIES:
                raise ValueError("Use an ISO 4217 currency code.")
        return value

    @model_validator(mode="after")
    def non_null_fields(self):
        for key in ("asset_code", "name", "category_id", "status", "condition"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null.")
        return self


class InitialAllocation(Input):
    person_id: UUID
    assigned_at: date
    expected_return_at: date | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def valid_dates(self):
        if self.expected_return_at and self.expected_return_at < self.assigned_at:
            raise ValueError("Expected return cannot precede the assignment.")
        return self


class AssetCreate(AssetFields):
    asset_code: Code
    name: Name
    category_id: UUID
    status: Status = "available"
    condition: Condition = "unknown"
    stock_key: Code | None = None
    stock_location_id: UUID | None = None
    initial_allocation: InitialAllocation | None = None

    @model_validator(mode="after")
    def check_asset(self):
        if (self.purchase_cost is None) != (self.currency is None):
            raise ValueError("Purchase cost and currency must be supplied together.")
        if not self.manufacturer and any(
            x.identifier_type == "service_tag" for x in self.identifiers
        ):
            raise ValueError("A manufacturer is required for service tags.")
        slots = {(x.identifier_type, x.slot) for x in self.identifiers}
        if len(slots) != len(self.identifiers):
            raise ValueError("Each identifier type and slot can appear only once.")
        if self.initial_allocation is not None:
            if self.stock_key or self.stock_location_id:
                raise ValueError(
                    "Quantity records cannot have an initial employee assignment."
                )
            if self.status not in ("available", "in_use") or self.condition in (
                "damaged",
                "non_functional",
            ):
                raise ValueError(
                    "Initial assignment requires an available or in-use status and usable condition."
                )
        return self


class AssetPatch(AssetFields):
    version: VersionNumber


class Version(Input):
    version: VersionNumber


class AssetSummary(BaseModel):
    id: UUID
    asset_code: str
    name: str
    category_id: UUID
    category_name: str | None = None
    category_path: str | None = None
    manufacturer: str | None
    model: str | None
    model_id: UUID | None = None
    model_catalog_name: str | None = None
    procurement_id: UUID | None = None
    vendor_id: UUID | None = None
    vendor_name: str | None = None
    invoice_reference: str | None = None
    ownership: str | None = None
    tax_basis: TaxBasis | None = None
    status: Status
    condition: Condition
    version: int
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    tracking_mode: TrackingMode = "individual"
    stock_quantity: int | None = None
    location_name: str | None = None
    holder_id: UUID | None = None
    holder_code: str | None = None
    holder_name: str | None = None
    holder_assigned_at: date | None = None
    holder_assigned_at_precision: Literal["exact", "unknown"] | None = None
    allocation_id: UUID | None = None
    allocation_version: int | None = None


class AssetListItem(AssetSummary):
    serial_number: str | None


class Asset(AssetSummary):
    purchase_date: date | None
    purchase_cost: Decimal | None
    currency: str | None
    warranty_expiry: date | None
    description: str | None
    custom_attributes: dict[str, str | int | float]
    identifiers: list[Identifier]
    field_values: FieldValues = Field(default_factory=dict)
    stock_key: str | None = None
    stock_location_id: UUID | None = None
    stock_location_name: str | None = None
    inventory_location_id: UUID | None = None
    inventory_location_name: str | None = None


class ActivityMetadata(BaseModel):
    version: int
    import_id: UUID | None = None
    fields: list[str] | None = None


class Activity(BaseModel):
    id: int
    asset_id: UUID
    administrator_id: UUID
    action: Action
    occurred_at: datetime
    metadata: ActivityMetadata


class PageQuery(Input):
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0, le=100_000)


class AssetQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=128)
    category_id: UUID | None = None
    model_id: UUID | None = None
    procurement_id: UUID | None = None
    vendor_id: UUID | None = None
    status: Status | None = None
    condition: Condition | None = None
    tracking_mode: TrackingMode | None = None
    archived: Literal["active", "archived", "all"] = "active"
    sort_by: Literal[
        "asset_code",
        "name",
        "manufacturer",
        "model",
        "status",
        "condition",
        "created_at",
        "updated_at",
    ] = "updated_at"
    sort_dir: Literal["asc", "desc"] = "desc"

    @field_validator("q", mode="before")
    @classmethod
    def strip_search(cls, value):
        return value.strip() if isinstance(value, str) else value


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class GeneralAttributes(Input):
    pass


class DeviceAttributes(Input):
    ram_gb: int | None = Field(default=None, strict=True, ge=1, le=65536)
    storage_gb: int | None = Field(default=None, strict=True, ge=1, le=1048576)
    operating_system: ShortText | None = None


class ComputerAttributes(DeviceAttributes):
    processor: ShortText | None = None
    storage_type: Literal["ssd", "hdd", "hybrid", "emmc", "other"] | None = None


class MobileAttributes(DeviceAttributes):
    color: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)
        ]
        | None
    ) = None


class MonitorAttributes(Input):
    screen_size_inches: float | None = Field(
        default=None, strict=True, gt=0, le=300, allow_inf_nan=False
    )
    resolution: (
        Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{2,4}x[1-9][0-9]{2,4}$")]
        | None
    ) = None


class NetworkAttributes(Input):
    port_count: int | None = Field(default=None, strict=True, ge=1, le=1024)
    management_ip: IPvAnyAddress | None = None
    firmware_version: ShortText | None = None


PROFILES = {
    "general": GeneralAttributes,
    "computer": ComputerAttributes,
    "mobile": MobileAttributes,
    "monitor": MonitorAttributes,
    "network": NetworkAttributes,
}


def asset_attributes(profile: Profile, attributes: dict) -> dict:
    # Omitted attributes are fine. Explicit null or unsupported keys are rejected.
    if any(value is None for value in attributes.values()):
        raise ValueError("Omit unset attributes.")
    normalized = (
        PROFILES[profile]
        .model_validate(attributes)
        .model_dump(mode="json", exclude_unset=True)
    )
    for value in normalized.values():
        if isinstance(value, str) and re.search(
            r"[\x00-\x1f\x7f]|-----BEGIN|(?:password|api[_ -]?key|private[_ -]?key|access[_ -]?token)\s*[:=]|://[^/\s]+@",
            value,
            re.IGNORECASE,
        ):
            raise ValueError(
                "Attributes must be non-sensitive equipment specifications."
            )
    return normalized
