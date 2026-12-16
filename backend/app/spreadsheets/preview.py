import re
from collections import Counter, defaultdict
from datetime import datetime
from io import BytesIO
from itertools import batched

from psycopg.types.json import Jsonb
from pydantic import ValidationError
from sqlalchemy import Connection, text

from app.assets.models import AssetCreate, IdentifierInput, asset_attributes
from app.assets.store import ASSET_COLUMNS, EDITABLE
from app.spreadsheets.files import MAX_ROWS, Cell, SpreadsheetError, rows, spreadsheet
from app.spreadsheets.models import (
    ALIASES,
    ATTRIBUTES,
    IDENTIFIERS,
    ImportRow,
    Preview,
    Sheet,
    SheetColumn,
    token,
)


def row_has_content(cells):
    return any(
        cell.unsupported or (cell.value is not None and str(cell.value).strip())
        for cell in cells
    )


def scan(file, filename, aliases=ALIASES):
    with spreadsheet(file, filename, verify=True) as sheets:
        result = []
        for name, sheet in sheets.items():
            sample = []
            for number, cells in rows(sheet):
                if number <= 100 and row_has_content(cells):
                    sample.append(
                        (
                            number,
                            sum(
                                token(str(cell.value or "")) in aliases
                                for cell in cells
                            ),
                        )
                    )
                if filename.lower().endswith(".xlsx") and number >= 100:
                    break
            candidate = max(sample, key=lambda entry: entry[1])[0] if sample else 1
            result.append({"name": name, "header_row": candidate})
        return result


def inspect(source, filename, worksheet, header, aliases=ALIASES):
    with spreadsheet(BytesIO(source), filename) as sheets:
        if worksheet not in sheets:
            raise SpreadsheetError("Choose a worksheet from this upload.")
        values = []
        for number, cells in rows(sheets[worksheet]):
            if number == header or (number > header and row_has_content(cells)):
                values.append((number, cells))
            if len(values) == 12:
                break
    if not values or values[0][0] != header or not row_has_content(values[0][1]):
        raise SpreadsheetError(
            "That header row is empty. Choose the row containing column labels."
        )
    width = max(len(cells) for _, cells in values)
    labels = [
        str(cell.display() if cell.display() is not None else "").strip()[:120]
        for cell in values[0][1]
    ]
    labels.extend([""] * (width - len(labels)))
    counts = Counter(label.casefold() for label in labels if label)
    suggestions = Counter(aliases.get(token(label)) for label in labels)
    return Sheet(
        columns=[
            SheetColumn(
                position=index,
                label=label,
                suggestion=field
                if field and (suggestions[field] == 1 or field in IDENTIFIERS)
                else None,
                duplicate=counts[label.casefold()] > 1,
            )
            for index, label in enumerate(labels, 1)
            for field in [aliases.get(token(label))]
        ],
        sample=[
            [
                str(value)[:120] if value is not None else None
                for value in (cell.display() for cell in cells)
            ]
            for _, cells in values[1:]
        ],
    )


class RowError(ValueError):
    def __init__(self, field, message):
        self.field = field
        super().__init__(message)


def convert(field: str, cell: Cell, nexus_csv: bool):
    if cell.unsupported:
        raise RowError(
            field, "Replace formulas and spreadsheet errors with literal values."
        )
    value = cell.value
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str) and nexus_csv and value.startswith("'"):
        value = value[1:]
    if field in IDENTIFIERS:
        if isinstance(value, str):
            return value
        if (
            type(value) in (int, float)
            and 0 <= value < 10**15
            and int(value) == value
            and re.fullmatch(r"0{2,128}", cell.number_format or "")
        ):
            return str(int(value)).zfill(len(cell.number_format))
        raise RowError(
            field,
            "Excel stored this identifier as a number. Leading zeros or precision may be lost. Recover the original value and enter it as text.",
        )
    if isinstance(value, datetime):
        value = value.date()
    value = str(value)
    if "\x00" in value:
        raise RowError(field, "Remove NUL characters.")
    if field == "description":
        return value
    value = value.strip()
    if field in {"status", "condition", "spec.storage_type"}:
        return re.sub(r"[\s-]+", "_", value.lower())
    if field in {
        "spec.ram_gb",
        "spec.storage_gb",
        "spec.port_count",
        "spec.screen_size_inches",
    }:
        try:
            return float(value) if field == "spec.screen_size_inches" else int(value)
        except ValueError:
            raise RowError(field, "Enter a valid number in the stated units.") from None
    return value


def unpack(definition, number, cells):
    values = {}
    attributes = {}
    identifiers = []
    slots = Counter()
    clear = set()
    for column, field in sorted(definition.mapping.items()):
        if field in IDENTIFIERS:
            slots[field] += 1
        if column > len(cells):
            continue
        value = convert(field, cells[column - 1], definition.nexus_csv)
        if value is None:
            continue
        if field in IDENTIFIERS:
            identifiers.append(
                {
                    "identifier_type": field,
                    "identifier_value": value,
                    "slot": slots[field],
                }
            )
        elif field.startswith("spec."):
            attributes[field[5:]] = value
        elif field == "clear_fields":
            clear.update(item.strip() for item in value.split(",") if item.strip())
        else:
            values[field] = value
    permitted = set(EDITABLE) - {
        "asset_code",
        "name",
        "category_id",
        "status",
        "condition",
    }
    if clear - (permitted | {"identifiers"} | {f"spec.{key}" for key in ATTRIBUTES}):
        raise RowError(
            "clear_fields", "Use supported optional field keys in Clear fields."
        )
    if {"purchase_cost", "currency"} & clear:
        clear |= {"purchase_cost", "currency"}
    if any(values.get(key) is not None for key in clear):
        raise RowError(
            "clear_fields", "A field cannot be supplied and cleared in the same row."
        )
    if (
        attributes.keys() & {key[5:] for key in clear if key.startswith("spec.")}
        or "custom_attributes" in clear
        and attributes
    ):
        raise RowError(
            "clear_fields",
            "A specification cannot be supplied and cleared in the same row.",
        )
    return number, values, attributes, identifiers, clear


def normalize(connection, pairs, known=None):
    values = {} if known is None else known
    pending = set(pairs) - values.keys()
    if not pending:
        return values
    records = [{"kind": kind, "value": value} for kind, value in pending]
    for kind, value, result in connection.execute(
        text("""
        SELECT kind, value, CASE
            WHEN kind IN ('category', 'manufacturer') THEN lower(btrim(regexp_replace(value, '[[:space:]]+', ' ', 'g')))
            WHEN kind IN ('serial', 'service_tag') THEN lower(regexp_replace(value, '^[[:space:]]+|[[:space:]]+$', '', 'g'))
            ELSE regexp_replace(value, '^[[:space:]]+|[[:space:]]+$', '', 'g')
        END
        FROM jsonb_to_recordset(:entries) AS entries(kind text, value text)
    """),
        {"entries": Jsonb(records)},
    ):
        values[kind, value] = result
    return values


def identifier_pair(item):
    return item["identifier_type"], item["identifier_value"]


def key(identifier, category, manufacturer, normalized):
    kind, raw = identifier_pair(identifier)
    value = normalized[kind, raw]
    if kind == "serial":
        return (
            (kind, value, category, manufacturer) if category and manufacturer else None
        )
    if kind == "service_tag":
        return (kind, value, None, manufacturer) if manufacturer else None
    return (kind, value, None, None)


def lookup_identifiers(connection, keys):
    groups = defaultdict(list)
    for kind, value, category, maker in keys:
        scope = kind if kind in {"serial", "service_tag"} else "global"
        groups[scope].append(
            {
                "kind": kind,
                "value": value,
                "category": str(category) if category else None,
                "manufacturer": maker,
            }
        )
    filters = {
        "serial": "i.identifier_type = 'serial' AND i.manufacturer_key <> '' AND i.category_id = k.category AND i.manufacturer_key = k.manufacturer",
        "service_tag": "i.identifier_type = 'service_tag' AND i.manufacturer_key = k.manufacturer",
        "global": "i.identifier_type IN ('imei', 'barcode') AND i.identifier_type = k.kind",
    }
    result = {}
    for scope, records in groups.items():
        statement = text(f"""
            SELECT k.kind, k.value, k.category, k.manufacturer, match.asset_id
            FROM jsonb_to_recordset(:keys) k(kind text, value text, category uuid, manufacturer text)
            CROSS JOIN LATERAL (
                SELECT i.asset_id FROM asset_identifiers i
                WHERE i.normalized_value = k.value AND {filters[scope]}
                LIMIT 1
            ) AS match
        """)
        # Each uniqueness scope has its own partial index and at most one matching row.
        for batch in batched(records, 4000):
            for kind, value, category, maker, asset_id in connection.execute(
                statement, {"keys": Jsonb(batch)}
            ):
                result[kind, value, category, maker] = asset_id
    return result


def lookup_assets(connection, codes, ids=()):
    if not codes and not ids:
        return []
    return (
        connection.execute(
            text(f"""
            SELECT {ASSET_COLUMNS}, manufacturer_key FROM assets
            WHERE lower(asset_code) = ANY(:codes) OR id = ANY(CAST(:ids AS uuid[]))
        """),
            {"codes": list(codes), "ids": list(ids)},
        )
        .mappings()
        .all()
    )


def assets_identifiers(connection, ids):
    result = defaultdict(list)
    if ids:
        for record in connection.execute(
            text("""
            SELECT asset_id, identifier_type, identifier_value, slot FROM asset_identifiers
            WHERE asset_id = ANY(:ids) ORDER BY identifier_type, slot
        """),
            {"ids": list(ids)},
        ).mappings():
            item = dict(record)
            result[item.pop("asset_id")].append(item)
    return result


def merge_identifiers(before, incoming, replace, normalized):
    if replace or not before:
        return incoming
    result = list(before)
    for item in incoming:
        kind = item["identifier_type"]
        if any(
            old["identifier_type"] == kind
            and normalized[identifier_pair(old)] == normalized[identifier_pair(item)]
            for old in result
        ):
            continue
        used = {old["slot"] for old in result if old["identifier_type"] == kind}
        slot = next(
            (n for n in range(1, IDENTIFIERS[kind][1] + 1) if n not in used), None
        )
        if slot is None:
            raise RowError(
                kind,
                "All slots are in use. Explicitly clear identifiers to replace the collection.",
            )
        result.append(item | {"slot": slot})
    return result


def validation_error(error):
    issue = error.errors(include_input=False, include_context=False, include_url=False)[
        0
    ]
    field = ".".join(str(part) for part in issue["loc"]) or "asset"
    return RowError(field, issue["msg"])


def mark_conflicts(results, duplicates, message):
    for numbers in duplicates.values():
        unique = set(numbers)
        if len(unique) > 1:
            for number in unique:
                results[number].category = "conflict"
                results[number].field = (
                    "asset_code" if "code" in message else "identifiers"
                )
                results[number].reason = message


def validate_rows(
    connection: Connection, source: bytes, filename: str, definition: Preview
):
    parsed = []
    results = {}
    categories = {
        row.id: row
        for row in connection.execute(
            text(
                "SELECT id, lower(name) AS name_key, attribute_profile FROM asset_categories"
            )
        )
    }
    names = {row.name_key: row.id for row in categories.values()}
    if (
        set(definition.category_aliases.values())
        | ({definition.default_category} if definition.default_category else set())
    ) - categories.keys():
        raise SpreadsheetError("A mapped category is unavailable.")
    if not definition.mapping:
        raise SpreadsheetError("Map at least one source column.")
    with spreadsheet(BytesIO(source), filename) as sheets:
        if definition.worksheet not in sheets:
            raise SpreadsheetError("Choose a worksheet from this upload.")
        header_found = False
        for number, cells in rows(sheets[definition.worksheet]):
            if number == definition.header_row:
                header_found = row_has_content(cells)
            if number <= definition.header_row or not row_has_content(cells):
                continue
            if len(parsed) + len(results) >= MAX_ROWS:
                raise SpreadsheetError(
                    f"An import can contain at most {MAX_ROWS:,} rows."
                )
            raw_code = next(
                (
                    cells[position - 1].value
                    for position, field in definition.mapping.items()
                    if field == "asset_code" and position <= len(cells)
                ),
                None,
            )
            if isinstance(raw_code, str):
                raw_code = raw_code.strip()[:64]
                raw_code = raw_code.replace("\x00", "") or None
            else:
                raw_code = None
            if number in definition.skip_rows:
                results[number] = ImportRow(
                    source_row=number,
                    category="skipped",
                    asset_code=raw_code,
                    reason="Skipped during review.",
                )
                continue
            try:
                number, values, attrs, identifiers, clear = unpack(
                    definition, number, cells
                )
                parsed.append((number, values, attrs, identifiers, clear))
            except RowError as error:
                results[number] = ImportRow(
                    source_row=number,
                    category="invalid",
                    asset_code=raw_code,
                    field=error.field,
                    reason=str(error),
                )
        if not header_found:
            raise SpreadsheetError("Choose a non-empty header row.")

    normal_inputs = {("category", name) for name in definition.category_aliases}
    for _, values, _, identifiers, _ in parsed:
        for field, kind in (
            ("category_id", "category"),
            ("manufacturer", "manufacturer"),
        ):
            if field in values:
                normal_inputs.add((kind, values[field]))
        normal_inputs.update(identifier_pair(item) for item in identifiers)
    normalized = normalize(connection, normal_inputs)
    aliases = {}
    for name, category in definition.category_aliases.items():
        key_name = normalized["category", name]
        if key_name in aliases and aliases[key_name] != category:
            raise SpreadsheetError(
                "The same source category is mapped to more than one category."
            )
        aliases[key_name] = category
    checked = []
    for entry in parsed:
        number, values, _, identifiers, _ = entry
        category = values.get("category_id")
        if category:
            name_key = normalized["category", category]
            category_id = aliases.get(name_key, names.get(name_key))
            if not category_id:
                results[number] = ImportRow(
                    source_row=number,
                    category="invalid",
                    asset_code=values.get("asset_code"),
                    field="category_id",
                    reason="Map this category to an existing category or correct its name.",
                )
                continue
            values["category_id"] = category_id
        identifiers_keys = [
            (kind, normalized[kind, raw])
            for kind, raw in map(identifier_pair, identifiers)
        ]
        if len(identifiers_keys) != len(set(identifiers_keys)):
            results[number] = ImportRow(
                source_row=number,
                category="invalid",
                asset_code=values.get("asset_code"),
                field="identifiers",
                reason="This row repeats an identifier.",
            )
            continue
        checked.append(entry)
    parsed = checked

    codes = {
        values["asset_code"].lower()
        for _, values, _, _, _ in parsed
        if values.get("asset_code")
    } | {code.lower() for code in definition.match_codes.values()}
    by_code = {
        row["asset_code"].lower(): row for row in lookup_assets(connection, codes)
    }
    first_keys = set()
    for number, values, _, identifiers, _ in parsed:
        matched = by_code.get(values.get("asset_code", "").lower()) or by_code.get(
            definition.match_codes.get(number, "").lower()
        )
        category = values.get("category_id") or (
            matched["category_id"] if matched else definition.default_category
        )
        manufacturer = (
            normalized["manufacturer", values["manufacturer"]]
            if "manufacturer" in values
            else matched["manufacturer_key"]
            if matched
            else ""
        )
        first_keys.update(
            filter(
                None,
                (key(item, category, manufacturer, normalized) for item in identifiers),
            )
        )
    first_matches = lookup_identifiers(connection, first_keys)
    by_id = {row["id"]: row for row in by_code.values()}
    by_id.update(
        {
            row["id"]: row
            for row in lookup_assets(
                connection, (), set(first_matches.values()) - by_id.keys()
            )
        }
    )
    allocated = set()
    if by_id:
        allocated.update(
            connection.execute(
                text("""
            SELECT asset_id FROM allocations WHERE returned_at IS NULL AND asset_id = ANY(:ids)
        """),
                {"ids": list(by_id)},
            ).scalars()
        )
    previous_ids = assets_identifiers(connection, by_id.keys())
    normalize(
        connection,
        (identifier_pair(item) for group in previous_ids.values() for item in group),
        normalized,
    )
    candidate_keys = defaultdict(list)
    candidate_codes = defaultdict(list)
    candidate_targets = defaultdict(list)
    for number, values, attrs, identifiers, clear in parsed:
        code = values.get("asset_code")
        matched = by_code.get(code.lower()) if code else None
        manual = definition.match_codes.get(number)
        explicit = by_code.get(manual.lower()) if manual else None
        category = values.get("category_id") or (
            (matched or explicit)["category_id"]
            if (matched or explicit)
            else definition.default_category
        )
        fallback = matched or explicit
        maker = (
            normalized["manufacturer", values["manufacturer"]]
            if "manufacturer" in values
            else fallback["manufacturer_key"]
            if fallback
            else ""
        )
        targets = {
            first_matches[scope]
            for item in identifiers
            if (scope := key(item, category, maker, normalized)) in first_matches
        }
        targets.update(row["id"] for row in (matched, explicit) if row)
        try:
            if manual and not explicit:
                raise RowError(
                    "asset_code", "The manually selected asset code does not exist."
                )
            if len(targets) > 1:
                results[number] = ImportRow(
                    source_row=number,
                    category="conflict",
                    asset_code=code,
                    field="identifiers",
                    reason="The code or identifiers point to different assets. Correct the source or skip this row.",
                )
                continue
            asset_id = next(iter(targets), None)
            previous = by_id.get(asset_id)
            if previous and previous["archived_at"]:
                results[number] = ImportRow(
                    source_row=number,
                    category="conflict",
                    asset_code=code or previous["asset_code"],
                    field="asset_code",
                    reason="The matched asset is archived. Restore it separately or skip this row.",
                )
                continue
            if asset_id in allocated and values.get("status", "in_use") != "in_use":
                results[number] = ImportRow(
                    source_row=number,
                    category="conflict",
                    asset_code=code or previous["asset_code"],
                    field="status",
                    reason="Return or transfer this asset before changing its allocation status.",
                )
                continue
            before = {k: previous[k] for k in EDITABLE} if previous else {}
            if previous:
                before["identifiers"] = previous_ids[asset_id]
            combined = before | values
            if not combined.get("category_id") and definition.default_category:
                combined["category_id"] = definition.default_category
            specifications = dict(before.get("custom_attributes", {}))
            if "custom_attributes" in clear:
                specifications.clear()
            for field in clear:
                if field.startswith("spec."):
                    specifications.pop(field[5:], None)
                elif field not in {"custom_attributes", "identifiers"}:
                    combined[field] = None
            combined["custom_attributes"] = specifications | attrs
            # Validate source identifiers before merging so a duplicate or invalid IMEI cannot be hidden.
            for item in identifiers:
                try:
                    IdentifierInput.model_validate(item).validate_checksum()
                except ValueError as error:
                    if isinstance(error, ValidationError):
                        raise
                    raise RowError(item["identifier_type"], str(error)) from None
            combined["identifiers"] = merge_identifiers(
                before.get("identifiers", []),
                identifiers,
                "identifiers" in clear,
                normalized,
            )
            payload = AssetCreate.model_validate(combined)
            profile = categories[payload.category_id].attribute_profile
            attrs = asset_attributes(profile, payload.custom_attributes)
            proposed = payload.model_copy(
                update={"custom_attributes": attrs}
            ).model_dump(mode="json")
            result_code = proposed["asset_code"]
            candidate_codes[result_code.lower()].append(number)
            if previous:
                candidate_targets[asset_id].append(number)
            proposed_maker = (
                normalized["manufacturer", values["manufacturer"]]
                if "manufacturer" in values
                else previous["manufacturer_key"]
                if previous and payload.manufacturer
                else ""
            )
            for item in proposed["identifiers"]:
                lookup = key(item, payload.category_id, proposed_maker, normalized)
                if lookup is not None:
                    candidate_keys[lookup].append(number)
            if previous:
                old = AssetCreate.model_validate(before).model_dump(mode="json")
                changes = {
                    field: value
                    for field, value in proposed.items()
                    if old[field] != value
                }
                old = {field: old[field] for field in changes}
            else:
                changes, old = proposed, None
            results[number] = ImportRow(
                source_row=number,
                category=("update" if changes else "unchanged") if previous else "new",
                asset_code=result_code,
                asset_id=asset_id,
                version=previous["version"] if previous else None,
                changes=changes or None,
                before=old or None,
            )
        except ValidationError as error:
            issue = validation_error(error)
            results[number] = ImportRow(
                source_row=number,
                category="invalid",
                asset_code=code,
                field=issue.field,
                reason=str(issue),
            )
        except ValueError as error:
            results[number] = ImportRow(
                source_row=number,
                category="invalid",
                asset_code=code,
                field=getattr(error, "field", "specifications"),
                reason=str(error),
            )

    current_matches = first_matches | lookup_identifiers(
        connection, candidate_keys.keys() - first_keys
    )
    for scope in candidate_keys.keys() & current_matches.keys():
        owner = current_matches[scope]
        for number in candidate_keys[scope]:
            result = results[number]
            if result.asset_id != owner:
                result.category, result.field, result.reason = (
                    "conflict",
                    "identifiers",
                    "An identifier belongs to a different asset.",
                )
    mark_conflicts(
        results,
        candidate_codes,
        "Multiple rows use this asset code. Skip duplicates or correct the source.",
    )
    mark_conflicts(
        results,
        candidate_targets,
        "Multiple rows target the same asset code. Skip duplicates or correct the source.",
    )
    mark_conflicts(
        results,
        candidate_keys,
        "Multiple rows use the same unique identifier. Skip duplicates or correct the source.",
    )
    return [results[number] for number in sorted(results)]
