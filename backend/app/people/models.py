import datetime as dt
import re
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.assets.models import (
    Code,
    Condition,
    Input,
    Name,
    PageQuery,
    Version,
    VersionNumber,
)

ReferenceKind = Literal["departments", "designations", "locations"]
Employment = Literal["employee", "contractor", "other"]
PersonStatus = Literal["active", "inactive"]
Archive = Literal["active", "archived", "all"]
ReportKind = Literal[
    "current", "history", "returned", "department", "expected", "overdue"
]
Action = Literal["assign", "return", "transfer"]
DatePrecision = Literal["exact", "unknown"]

PEOPLE_FIELDS = (
    ("person_code", "Person code"),
    ("full_name", "Full name"),
    ("email", "Email"),
    ("phone", "Phone"),
    ("department", "Department"),
    ("designation", "Designation"),
    ("location", "Location"),
    ("employment_type", "Employment type"),
    ("status", "Status"),
    ("joined_at", "Joined at"),
    ("left_at", "Left at"),
    ("notes", "Notes"),
)


class ReferenceInput(Input):
    name: Name
    description: str | None = Field(default=None, max_length=1000)
    parent_id: UUID | None = None

    @field_validator("name", mode="before")
    @classmethod
    def normalize(cls, value):
        return " ".join(value.split()) if isinstance(value, str) else value


class ReferencePatch(ReferenceInput, Version):
    archived: bool = False


class Reference(ReferenceInput, Version):
    id: UUID
    archived_at: datetime | None
    path: str


class PersonInput(Input):
    person_code: Code
    full_name: Name
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=50)
    department_id: UUID | None = None
    designation_id: UUID | None = None
    location_id: UUID | None = None
    employment_type: Employment = "other"
    status: PersonStatus = "active"
    joined_at: date | None = None
    left_at: date | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("email", "phone", "notes", mode="before")
    @classmethod
    def strip_optional(cls, value):
        return (value.strip() or None) if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        if value and not re.fullmatch(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", value):
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value):
        if value and not any(character.isdecimal() for character in value):
            raise ValueError("A phone number must contain digits.")
        return value

    @model_validator(mode="after")
    def valid_dates(self):
        if self.joined_at and self.left_at and self.left_at < self.joined_at:
            raise ValueError("Leaving date must be on or after joining date.")
        return self


class PersonPatch(PersonInput, Version):
    pass


class PersonSummary(Version):
    id: UUID
    person_code: Code
    full_name: Name
    employment_type: Employment
    status: PersonStatus
    department_id: UUID | None
    designation_id: UUID | None
    location_id: UUID | None
    department: str | None
    designation: str | None
    location: str | None
    archived_at: datetime | None


class Person(PersonSummary, PersonInput):
    created_at: datetime
    updated_at: datetime


class DirectoryQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=128)
    archived: Archive = "active"
    status: PersonStatus | None = None
    employment_type: Employment | None = None
    department_id: UUID | None = None
    designation_id: UUID | None = None
    location_id: UUID | None = None
    sort_by: Literal["full_name", "person_code", "updated_at"] = "full_name"
    sort_dir: Literal["asc", "desc"] = "asc"


class ReferenceQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=128)
    archived: Archive = "active"


class AssetSelection(Version):
    asset_id: UUID
    allocation_version: VersionNumber | None = None


class Movement(Input):
    action: Action
    person_id: UUID | None = None
    date: dt.date | None = None
    date_precision: DatePrecision = "exact"
    observed_at: dt.date | None = None
    source_provenance: str | None = Field(default=None, max_length=240)
    expected_return_at: dt.date | None = None
    condition: Condition | None = None
    resulting_status: Literal["available", "maintenance"] | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("source_provenance", mode="before")
    @classmethod
    def clean_provenance(cls, value):
        return (" ".join(value.split()) or None) if isinstance(value, str) else value

    @model_validator(mode="after")
    def required_by_action(self):
        if self.date_precision == "exact" and self.date is None:
            raise ValueError("Enter an assignment, transfer or return date.")
        if self.date_precision == "unknown":
            if self.action != "assign":
                raise ValueError("Returns and transfers require an actual date.")
            if self.date is not None:
                raise ValueError(
                    "Unknown date precision cannot be combined with an explicit assignment date."
                )
            if not self.source_provenance:
                raise ValueError(
                    "Historical assignments without a date require source provenance."
                )
        if self.action in ("assign", "transfer") and not self.person_id:
            raise ValueError("Select a recipient.")
        if self.action == "return" and not (self.condition and self.resulting_status):
            raise ValueError("Select the return condition and resulting status.")
        if (
            self.expected_return_at
            and self.date
            and self.expected_return_at < self.date
        ):
            raise ValueError("Expected return cannot precede the assignment.")
        if self.action != "return" and self.resulting_status:
            raise ValueError("Resulting status is only valid when returning an asset.")
        if self.action == "return" and self.expected_return_at:
            raise ValueError("Expected return is only valid when assigning an asset.")
        return self


class MoveAsset(Movement, AssetSelection):
    pass


class BulkMovement(Movement):
    action: Literal["assign", "return"]
    assets: Annotated[list[AssetSelection], Field(min_length=1, max_length=50)]

    @model_validator(mode="after")
    def distinct_assets(self):
        if len({asset.asset_id for asset in self.assets}) != len(self.assets):
            raise ValueError("Select each asset only once.")
        if self.action == "return" and not self.person_id:
            raise ValueError("Select the current holder.")
        return self


class BulkExecute(BulkMovement):
    request_id: UUID
    mode: Literal["strict", "valid"]
    skip_assets: list[UUID] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def only_selected_skips(self):
        if not set(self.skip_assets) <= {asset.asset_id for asset in self.assets}:
            raise ValueError("Skipped assets must be selected.")
        return self


class BulkRow(Input):
    asset_id: UUID
    status: Literal["ready", "applied", "failed", "skipped"]
    code: str | None = None
    message: str | None = None


class AllocationQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=128)
    asset_id: UUID | None = None
    person_id: UUID | None = None
    department_id: UUID | None = None
    view: ReportKind = "current"


class Allocation(Version):
    id: UUID
    asset_id: UUID
    asset_code: str
    asset_name: str
    asset_version: int
    asset_condition: Condition | None = None
    person_id: UUID
    person_code: str
    person_name: str
    department: str | None
    assigned_at: date | None
    assigned_at_precision: DatePrecision = "exact"
    observed_at: date | None = None
    source_provenance: str | None = None
    expected_return_at: date | None
    returned_at: date | None
    assignment_condition: Condition
    return_condition: Condition | None
    assigned_by: UUID
    returned_by: UUID | None
    assignment_notes: str | None
    return_notes: str | None
    disposition: Literal["returned", "transferred"] | None


class DirectoryExport(DirectoryQuery):
    format: Literal["xlsx", "csv"] = "xlsx"


class AllocationExport(AllocationQuery):
    format: Literal["xlsx", "csv"] = "xlsx"
