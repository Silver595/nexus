import json
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    StringConstraints,
    model_validator,
)
from sqlalchemy import Connection, text

TrackingMode = Literal["individual", "quantity"]
FieldKind = Literal["text", "integer", "decimal", "boolean", "date", "enum"]
FieldKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
FieldScalar = (
    Annotated[StrictStr, StringConstraints(max_length=500)] | StrictInt | StrictBool
)
FieldValues = Annotated[dict[FieldKey, FieldScalar], Field(max_length=24)]
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
Revision = Annotated[int, Field(strict=True, ge=1, le=2147483647)]
MAX_FIELDS = 24
FIELD_COLUMNS = (
    "id, category_id, key, kind, label, display_order, required, rules, retired_at"
)
SENSITIVE_TEXT = re.compile(
    r"[\x00-\x1f\x7f]|-----BEGIN|(?:password|api[_ -]?key|private[_ -]?key|access[_ -]?token)\s*[:=]|://[^/\s]+@",
    re.IGNORECASE,
)


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_length: Annotated[int, Field(strict=True, ge=1, le=500)] | None = None
    minimum: Annotated[str, StringConstraints(max_length=24)] | None = None
    maximum: Annotated[str, StringConstraints(max_length=24)] | None = None
    options: list[Label] = Field(default_factory=list, max_length=30)


class FieldEditor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Revision
    label: Label
    display_order: Annotated[int, Field(strict=True, ge=0, le=999)] = 0
    required: StrictBool = False
    rules: Rules = Field(default_factory=Rules)
    retired: StrictBool = False

    @model_validator(mode="after")
    def check_text(self):
        if any(
            SENSITIVE_TEXT.search(item) for item in [self.label, *self.rules.options]
        ):
            raise ValueError("Use plain, non-sensitive field labels and options.")
        return self


class NewField(FieldEditor):
    key: FieldKey
    kind: FieldKind


class Definition(BaseModel):
    id: UUID
    category_id: UUID
    key: FieldKey
    kind: FieldKind
    label: str
    display_order: int
    required: bool
    rules: Rules
    retired_at: datetime | None


def issue(code, message, status=422, **context):
    return HTTPException(status, {"code": code, "message": message, **context})


def comparable(kind, value):
    if kind == "integer":
        if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]{1,10}", value):
            raise ValueError
        number = int(value)
        if not -2147483648 <= number <= 2147483647:
            raise ValueError
        return number
    if kind == "decimal":
        if not isinstance(value, str) or not re.fullmatch(
            r"-?[0-9]{1,12}(\.[0-9]{1,6})?", value
        ):
            raise ValueError
        return Decimal(value)
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value
    ):
        raise ValueError
    return date.fromisoformat(value)


def check_rules(kind, rules):
    try:
        if kind != "text" and rules.max_length is not None:
            raise ValueError
        if kind == "enum":
            if not rules.options or len(rules.options) != len(set(rules.options)):
                raise ValueError
        elif rules.options:
            raise ValueError
        if rules.minimum is not None or rules.maximum is not None:
            if kind not in {"integer", "decimal", "date"}:
                raise ValueError
            minimum = (
                comparable(kind, rules.minimum) if rules.minimum is not None else None
            )
            maximum = (
                comparable(kind, rules.maximum) if rules.maximum is not None else None
            )
            if minimum is not None and maximum is not None and minimum > maximum:
                raise ValueError
    except ValueError:
        raise issue(
            "field_rules",
            "The validation limits or choices are invalid for this field type.",
        ) from None


def valid_value(kind, rules, value):
    if kind == "boolean":
        return type(value) is bool
    if kind == "text":
        return (
            isinstance(value, str)
            and 0 < len(value.strip()) <= len(value) <= (rules.max_length or 500)
            and not SENSITIVE_TEXT.search(value)
        )
    if kind == "enum":
        return isinstance(value, str) and value in rules.options
    if kind == "integer" and type(value) is not int:
        return False
    try:
        point = comparable(kind, str(value) if kind == "integer" else value)
        return (rules.minimum is None or point >= comparable(kind, rules.minimum)) and (
            rules.maximum is None or point <= comparable(kind, rules.maximum)
        )
    except ValueError:
        return False


def load_definitions(
    connection: Connection, ids: list[UUID]
) -> dict[UUID, list[Definition]]:
    definitions = {category_id: [] for category_id in ids}
    if ids:
        for row in connection.execute(
            text(
                f"SELECT {FIELD_COLUMNS} FROM asset_category_fields WHERE category_id = ANY(:ids) ORDER BY display_order, key"
            ),
            {"ids": ids},
        ).mappings():
            definitions[row["category_id"]].append(Definition.model_validate(row))
    return definitions


def lock_categories(connection: Connection, ids: list[UUID]):
    return {
        row["id"]: row
        for row in connection.execute(
            text("""
                SELECT id, attribute_profile, tracking_mode, definition_revision FROM asset_categories
                WHERE id = ANY(:ids) ORDER BY id FOR SHARE
            """),
            {"ids": ids},
        ).mappings()
    }


def validate_values(definitions, values, previous=None):
    previous = previous or {}
    fields = {field.key: field for field in definitions}
    for key, value in values.items():
        field = fields.get(key)
        if field is None or (field.retired_at and previous.get(key) != value):
            raise issue("unknown_asset_field", "An asset field is unknown or retired.")
    result = dict(values)
    for field in definitions:
        if field.retired_at:
            if field.key in previous:
                result[field.key] = previous[field.key]
            continue
        if field.key not in result:
            if field.required:
                raise issue(
                    "required_asset_field", f"Complete the {field.label} field."
                )
        elif not valid_value(field.kind, field.rules, result[field.key]):
            raise issue("invalid_asset_field", f"Check the value for {field.label}.")
    if len(json.dumps(result, ensure_ascii=False).encode()) > 20000:
        raise issue(
            "asset_fields_size", "The combined asset specifications are too large."
        )
    return result


def validate_defaults(definitions, values):
    fields = {field.key: field for field in definitions}
    for key, value in values.items():
        field = fields.get(key)
        if field is None or field.retired_at:
            raise issue("unknown_asset_field", "An asset field is unknown or retired.")
        if not valid_value(field.kind, field.rules, value):
            raise issue("invalid_asset_field", f"Check the value for {field.label}.")
    if len(json.dumps(values, ensure_ascii=False).encode()) > 20000:
        raise issue(
            "asset_fields_size", "The combined asset specifications are too large."
        )
    return dict(values)


def save_definition(connection, category_id, payload, field_id=None):
    revision = connection.execute(
        text(
            "SELECT definition_revision FROM asset_categories WHERE id = :id FOR UPDATE"
        ),
        {"id": category_id},
    ).scalar_one_or_none()
    if revision is None:
        raise issue("category_not_found", "Category not found.", 404)
    if revision != payload.revision:
        raise issue(
            "stale_category_definition",
            "Reload the category before editing its fields.",
            409,
            current_version=revision,
        )
    definitions = load_definitions(connection, [category_id])[category_id]
    old = next((item for item in definitions if item.id == field_id), None)
    if field_id and old is None:
        raise issue("field_not_found", "Field not found.", 404)
    if old is None and (len(definitions) >= MAX_FIELDS or payload.retired):
        raise issue(
            "field_limit", "Create up to 24 active or retired definitions per category."
        )
    if old is not None and old.retired_at and not payload.retired:
        raise issue("field_retired", "A retired field cannot be reactivated.")
    key, kind = (old.key, old.kind) if old else (payload.key, payload.kind)
    check_rules(kind, payload.rules)
    if old is None and payload.required:
        populated = connection.execute(
            text("SELECT 1 FROM assets WHERE category_id = :id LIMIT 1"),
            {"id": category_id},
        ).scalar_one_or_none()
        if populated:
            raise issue(
                "field_existing_values",
                "Add the field as optional and fill existing records before requiring it.",
                409,
            )
    if (
        not payload.retired
        and old is not None
        and (old.rules != payload.rules or old.required != payload.required)
    ):
        rows = connection.execute(
            text(
                "SELECT field_values -> :key AS value, jsonb_exists(field_values, :key) AS present FROM assets WHERE category_id = :id"
            ),
            {"key": key, "id": category_id},
        ).mappings()
        if any(
            (
                payload.required
                if not row["present"]
                else not valid_value(kind, payload.rules, row["value"])
            )
            for row in rows
        ):
            raise issue(
                "field_existing_values",
                "This change conflicts with existing asset values.",
                409,
            )
    values = payload.model_dump(exclude={"rules"}) | {
        "category_id": category_id,
        "rules": Jsonb(payload.rules.model_dump()),
        "id": field_id,
    }
    if old is None:
        connection.execute(
            text("""
            INSERT INTO asset_category_fields (category_id, key, kind, label, display_order, required, rules)
            VALUES (:category_id, :key, :kind, :label, :display_order, :required, :rules)
        """),
            values,
        )
    else:
        connection.execute(
            text("""
            UPDATE asset_category_fields SET label = :label, display_order = :display_order,
              required = :required, rules = :rules,
              retired_at = CASE WHEN :retired THEN coalesce(retired_at, statement_timestamp()) ELSE NULL END
            WHERE id = :id
        """),
            values,
        )
    connection.execute(
        text("""
        UPDATE asset_categories SET definition_revision = definition_revision + 1, updated_at = statement_timestamp()
        WHERE id = :id
    """),
        {"id": category_id},
    )
