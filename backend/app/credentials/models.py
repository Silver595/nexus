from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, SecretStr, StringConstraints, field_validator

from app.assets.models import Input, PageQuery, Version

Kind = Literal[
    "account",
    "ssh",
    "network",
    "application",
    "database",
    "api",
    "wifi",
    "vpn",
    "license",
    "custom",
]
FIELDS = {
    "account": ("password",),
    "ssh": ("password", "private_key", "passphrase"),
    "network": ("password",),
    "application": ("password", "token"),
    "database": ("password",),
    "api": ("token",),
    "wifi": ("password",),
    "vpn": ("password", "private_key", "passphrase"),
    "license": ("license_key",),
    "custom": ("secret_1", "secret_2", "secret_3", "secret_4"),
}
FieldName = Literal[
    "password",
    "private_key",
    "passphrase",
    "token",
    "license_key",
    "secret_1",
    "secret_2",
    "secret_3",
    "secret_4",
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Username = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Service = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)
]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
]


class Metadata(Input):
    name: Name
    username: Username | None = None
    service: Service | None = None
    description: Description | None = None
    expires_at: date | None = None

    @field_validator("name", "username", "service", "description")
    @classmethod
    def plain_metadata(cls, value):
        if value is not None and any(
            ord(char) < 32 or ord(char) == 127 for char in value
        ):
            raise ValueError("Metadata must be plain single-line text.")
        return value

    @field_validator("service")
    @classmethod
    def service_location(cls, value):
        if value:
            parsed = urlsplit(value if "://" in value else f"//{value}")
            if (
                not parsed.hostname
                or parsed.username
                or parsed.password
                or "@" in value
                or chr(92) in value
                or parsed.query
                or parsed.fragment
                or "?" in value
                or "#" in value
                or any(char.isspace() for char in value)
                or parsed.scheme
                not in {"", "https", "http", "ssh", "postgresql", "mysql", "rdp"}
            ):
                raise ValueError(
                    "Use a host or service URL without credentials, a query, or a fragment."
                )
        return value


class Secrets(Input):
    operation_id: UUID
    values: dict[FieldName, SecretStr] = Field(min_length=1, max_length=4)

    @field_validator("values")
    @classmethod
    def bound_secrets(cls, values):
        for field, secret in values.items():
            value = secret.get_secret_value()
            limit = (
                12_288
                if field == "private_key"
                else 2_048
                if field in {"password", "passphrase"}
                else 4_096
            )
            if (
                not value.strip()
                or "\x00" in value
                or len(value.encode("utf-8")) > limit
            ):
                raise ValueError("A secret is empty or exceeds its field size limit.")
        return values


class Create(Metadata, Secrets):
    credential_type: Kind
    asset_id: UUID | None = None


class Edit(Metadata, Version):
    pass


class Replace(Secrets, Version):
    pass


class LinkVersion(Version):
    linked: bool


class Access(Input):
    field: FieldName
    purpose: Literal["reveal", "copy"]


class Credential(Metadata):
    id: UUID
    credential_type: Kind
    fields: list[FieldName]
    version: int
    secret_version: int
    pending_operation: UUID | None
    pending_fields: list[FieldName] | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class AssetLink(Input):
    id: UUID
    asset_code: str
    name: str


class Event(Input):
    id: int
    actor_id: UUID
    event_type: str
    outcome: str
    field: str | None
    asset_id: UUID | None
    created_at: datetime


class Query(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=100)
    credential_type: Kind | None = None
    asset_id: UUID | None = None
    state: Literal["active", "archived", "all"] = "active"
    sort: Literal["updated", "name", "expiry"] = "updated"
