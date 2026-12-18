import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.assets.definitions import SENSITIVE_TEXT
from app.assets.models import Input, PageQuery, Version

LicenseType = Literal["subscription", "perpetual"]
AllocationModel = Literal["user", "device"]
BillingFrequency = Literal["monthly", "quarterly", "annual", "one_time", "other"]
LicenseStatus = Literal["all", "active", "upcoming", "due_soon", "expired", "archived"]
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
KEY_PATTERN = re.compile(
    r"\b(?:[A-Z0-9]{5}-){4}[A-Z0-9]{5}\b|(?:license|product|activation)[_ -]?(?:key|secret|code)\s*[:=]",
    re.IGNORECASE,
)


def sensitive(value: str) -> bool:
    single_line = value.replace("\n", "").replace("\r", "").replace("\t", "")
    return bool(SENSITIVE_TEXT.search(single_line) or KEY_PATTERN.search(single_line))


class Metadata(Input):
    @field_validator("*", mode="before")
    @classmethod
    def text_metadata(cls, value):
        if isinstance(value, str) and sensitive(value):
            raise ValueError("Enter metadata only. Store keys in Credentials.")
        return value


class ProductInput(Metadata):
    publisher: Label
    name: Label
    edition: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=120)
    ] = ""
    product_version: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=80)
    ] = ""
    description: str | None = Field(default=None, max_length=1000)


class ProductEdit(ProductInput, Version):
    pass


class Product(ProductInput, Version):
    id: UUID
    archived_at: datetime | None


class Terms(Metadata):
    license_type: LicenseType
    quantity: int | None = Field(default=None, ge=1, le=1_000_000_000)
    vendor: Label | None = None
    invoice_reference: Label | None = None
    purchased_on: date | None = None
    effective_on: date | None = None
    expires_on: date | None = None
    renewal_on: date | None = None
    billing_frequency: BillingFrequency | None = None
    amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")

    @field_validator("amount", mode="before")
    @classmethod
    def exact_amount(cls, value):
        if isinstance(value, float):
            raise ValueError("Send an exact decimal as text.")
        return value

    @field_validator("quantity", mode="before")
    @classmethod
    def whole_quantity(cls, value):
        if isinstance(value, (bool, float)):
            raise ValueError("Enter a whole purchased quantity.")
        return value

    @field_validator(
        "purchased_on", "effective_on", "expires_on", "renewal_on", mode="before"
    )
    @classmethod
    def calendar_dates(cls, value):
        if value is not None and not (
            type(value) is date
            or isinstance(value, str)
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)
        ):
            raise ValueError("Use a calendar date in YYYY-MM-DD format.")
        return value

    @model_validator(mode="after")
    def valid_terms(self):
        if (self.amount is None) != (self.currency is None):
            raise ValueError("Amount and currency must be supplied together.")
        if self.effective_on and any(
            end and end < self.effective_on
            for end in (self.expires_on, self.renewal_on)
        ):
            raise ValueError(
                "Expiry and renewal must be on or after the effective date."
            )
        return self


class EntitlementInput(Terms):
    product_id: UUID
    reference: str = Field(
        min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_. /-]*$"
    )
    allocation_model: AllocationModel
    credential_id: UUID | None = None


class EntitlementEdit(EntitlementInput, Version):
    pass


class Renewal(Terms, Version):
    pass


class Entitlement(EntitlementInput, Version):
    id: UUID
    product: str
    allocated: int
    available: int | None
    status: LicenseStatus
    archived_at: datetime | None


class LicenseQuery(PageQuery):
    status: LicenseStatus = "all"
    license_type: LicenseType | None = None
    allocation_model: AllocationModel | None = None
    sort: Literal["reference", "product", "expiry", "renewal"] = "reference"


class ProductQuery(PageQuery):
    status: Literal["all", "active", "archived"] = "active"
    q: str = Field(default="", max_length=128)


class LicenseSearch(LicenseQuery):
    q: str = Field(default="", max_length=128)


class LicenseExport(LicenseSearch):
    format: Literal["xlsx", "csv"] = "xlsx"


class Assignment(Version):
    assignee_id: UUID


class Allocation(Input):
    id: UUID
    person_id: UUID | None
    asset_id: UUID | None
    assignee: str
    assigned_at: datetime
    revoked_at: datetime | None


class RelatedAllocationQuery(PageQuery):
    person_id: UUID | None = None
    asset_id: UUID | None = None
    status: Literal["active", "all"] = "active"

    @model_validator(mode="after")
    def require_target(self):
        if (self.person_id is None) == (self.asset_id is None):
            raise ValueError("Supply either a person or an asset.")
        return self


class RelatedAllocation(Input):
    id: UUID
    entitlement_id: UUID
    reference: str
    product_id: UUID
    product: str
    license_type: LicenseType
    allocation_model: AllocationModel
    status: LicenseStatus
    assigned_at: datetime
    revoked_at: datetime | None
    has_credential: bool


class Event(Input):
    id: int
    actor: str
    action: str
    details: dict
    occurred_at: datetime
