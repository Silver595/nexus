from collections import defaultdict
from io import BytesIO

from sqlalchemy import text

from app.people import store
from app.people.models import PersonInput
from app.spreadsheets.files import MAX_ROWS, SpreadsheetError, rows, spreadsheet
from app.spreadsheets.models import ImportRow
from app.spreadsheets.preview import RowError, convert, mark_conflicts, row_has_content


def validate_rows(connection, source, filename, definition):
    if "person_code" not in definition.mapping.values():
        raise SpreadsheetError("Map a person code column to match or create people.")
    parsed = []
    results = {}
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
            if number in definition.skip_rows:
                results[number] = ImportRow(
                    source_row=number,
                    category="skipped",
                    reason="Skipped during review.",
                )
                continue
            values = {}
            try:
                for position, field in definition.mapping.items():
                    if position > len(cells):
                        continue
                    conversion = "serial" if field == "person_code" else field
                    value = convert(
                        conversion, cells[position - 1], definition.nexus_csv
                    )
                    if value is not None:
                        values[field] = value
            except RowError as error:
                results[number] = ImportRow(
                    source_row=number,
                    category="invalid",
                    field=field,
                    asset_code=values.get("person_code", "")[:64] or None,
                    reason=str(error),
                )
            else:
                parsed.append((number, values))
        if not header_found:
            raise SpreadsheetError("Choose a non-empty header row.")

    refs = {}
    for field, table in store.REFERENCE_FIELDS.items():
        source_field = field.removesuffix("_id")
        cte, relation, _ = store.reference_query(table)
        label = "path.path" if table == "locations" else "r.name"
        present = {
            " ".join(values[source_field].split()).lower()
            for _, values in parsed
            if source_field in values
        }
        refs[source_field] = (
            {
                name: (reference_id, archived)
                for name, reference_id, archived in connection.execute(
                    text(f"""
                {cte} SELECT lower({label}), r.id, r.archived_at IS NOT NULL FROM {relation}
                WHERE lower({label}) = ANY(:names)
            """),
                    {"names": sorted(present)},
                ).tuples()
            }
            if present
            else {}
        )

    codes = {values.get("person_code", "").strip().lower() for _, values in parsed}
    previous = {
        row["person_code"].lower(): row
        for row in connection.execute(
            text("""
            SELECT * FROM people WHERE lower(person_code) = ANY(:codes)
        """),
            {"codes": list(codes)},
        ).mappings()
    }
    holders = {row["id"] for row in previous.values()}
    active = (
        set(
            connection.execute(
                text("""
        SELECT DISTINCT person_id FROM allocations WHERE returned_at IS NULL AND person_id = ANY(:ids)
    """),
                {"ids": list(holders)},
            ).scalars()
        )
        if holders
        else set()
    )
    duplicate = defaultdict(list)
    for number, values in parsed:
        code = values.get("person_code", "").strip()
        before = previous.get(code.lower())
        if code:
            duplicate[code.lower()].append(number)
        context = {
            "source_row": number,
            "asset_code": code[:64] or None,
            "asset_id": before["id"] if before else None,
            "version": before["version"] if before else None,
        }
        if before and (
            before["archived_at"]
            or before["id"] in active
            and values.get("status") == "inactive"
        ):
            results[number] = ImportRow(
                **context,
                category="conflict",
                field="person_code" if before["archived_at"] else "status",
                reason="Restore the matched person before editing."
                if before["archived_at"]
                else "Return or transfer outstanding assets before deactivating this person.",
            )
            continue
        incoming = {
            field: value for field, value in values.items() if field not in refs
        }
        missing = None
        for field, options in refs.items():
            if field not in values:
                continue
            foreign_key = field + "_id"
            reference = options.get(" ".join(values[field].split()).lower())
            if (
                not reference
                or reference[1]
                and (not before or before[foreign_key] != reference[0])
            ):
                missing = field
                break
            incoming[foreign_key] = reference[0]
        if missing:
            results[number] = ImportRow(
                **context,
                category="invalid",
                field=missing,
                reason=f"Enter an active {missing} name from People reference data. Use the full path for locations.",
            )
            continue
        if not code:
            results[number] = ImportRow(
                **context,
                category="invalid",
                field="person_code",
                reason="Enter a person code.",
            )
            continue
        if before:
            incoming["person_code"] = before["person_code"]
        base = (
            {field: before[field] for field in PersonInput.model_fields}
            if before
            else {}
        )
        try:
            payload = PersonInput.model_validate(base | incoming)
        except ValueError as error:
            failure = error.errors()[0]
            results[number] = ImportRow(
                **context,
                category="invalid",
                field=str(failure["loc"][0]) if failure["loc"] else None,
                reason=failure["msg"].removeprefix("Value error, "),
            )
            continue
        changes = payload.model_dump(mode="json")
        changed = [
            field for field in changes if getattr(payload, field) != base.get(field)
        ]
        previous_values = None
        if before and changed:
            previous_values = PersonInput.model_validate(base).model_dump(
                mode="json", include=set(changed)
            )
        results[number] = ImportRow(
            **context,
            category=("update" if changed else "unchanged") if before else "new",
            changes=changes if not before or changed else None,
            before=previous_values,
        )
    mark_conflicts(
        results,
        duplicate,
        "Several rows use the same person code. Correct or skip the duplicate rows.",
    )
    return [results[number] for number in sorted(results)]


def create_import_people(connection, payloads):
    values = [payload.model_dump() for payload in payloads]
    for field, table in store.REFERENCE_FIELDS.items():
        ids = {row[field] for row in values if row[field]}
        if ids:
            found = set(
                connection.execute(
                    text(f"""
                SELECT id FROM {table} WHERE id = ANY(:ids) AND archived_at IS NULL
                ORDER BY id FOR SHARE
            """),
                    {"ids": sorted(ids)},
                ).scalars()
            )
            if ids != found:
                raise store.problem(
                    422, "invalid_reference", f"Select an active {table[:-1]}."
                )
    fields = ", ".join(PersonInput.model_fields)
    binds = ", ".join(":" + name for name in PersonInput.model_fields)
    connection.execute(text(f"INSERT INTO people ({fields}) VALUES ({binds})"), values)


def label_preview_references(connection, rows):
    for field, table in store.REFERENCE_FIELDS.items():
        ids = {
            fields[field]
            for row in rows
            for fields in (row.before, row.changes)
            if fields and fields.get(field)
        }
        if not ids:
            continue
        cte, relation, _ = store.reference_query(table)
        label = "path.path" if table == "locations" else "r.name"
        labels = dict(
            connection.execute(
                text(f"""
            {cte} SELECT r.id::text, {label} FROM {relation}
            WHERE r.id = ANY(CAST(:ids AS uuid[]))
        """),
                {"ids": sorted(ids)},
            )
            .tuples()
            .all()
        )
        for row in rows:
            for fields in (row.before, row.changes):
                if fields and fields.get(field) in labels:
                    fields[field] = labels[fields[field]]
    return rows
