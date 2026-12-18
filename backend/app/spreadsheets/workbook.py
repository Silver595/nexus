import hashlib
import json
import re
from collections import defaultdict
from contextlib import ExitStack
from io import BytesIO

from psycopg.types.json import Jsonb
from sqlalchemy import text

from app.assets.store import problem
from app.spreadsheets import preview
from app.spreadsheets.files import MAX_ROWS, SpreadsheetError, spreadsheet
from app.spreadsheets.models import ALIASES, Preset, token


def suggestions(connection):
    aliases = defaultdict(set)
    for key, label in connection.execute(
        text(
            "SELECT DISTINCT key, label FROM asset_category_fields WHERE retired_at IS NULL"
        )
    ):
        for name in (key, label, f"Custom: {key}"):
            aliases[token(name)].add(f"field.{key}")
    return {
        key: next(iter(fields)) for key, fields in aliases.items() if len(fields) == 1
    } | ALIASES


def signature(sheet):
    labels = [
        token(column.label) or column.label.casefold() for column in sheet.columns
    ]
    return hashlib.sha256(json.dumps(labels, ensure_ascii=False).encode()).hexdigest()


def available_presets(connection, actor, sheet):
    key = signature(sheet)
    return [
        Preset.model_validate(row)
        for row in connection.execute(
            text("""
        SELECT id, name, revision, configuration AS definition, (signature=:key) AS matches
        FROM asset_import_presets WHERE administrator_id=:actor
        ORDER BY (signature=:key) DESC, lower(name), id LIMIT 100
    """),
            {"actor": actor, "key": key},
        ).mappings()
    ]


def save_preset(connection, actor, sheet, payload, preset_id):
    clean = payload.definition.model_dump(
        mode="json",
        exclude={"skip_rows", "match_codes", "preset_id", "preset_revision"},
    )
    name = " ".join(payload.name.split())
    if not name or "\x00" in name:
        raise problem(422, "invalid_preset", "Enter a preset name.")
    check_columns(payload.definition, sheet)
    if connection.execute(
        text("""
        SELECT EXISTS (SELECT 1 FROM asset_import_presets WHERE administrator_id=:actor AND lower(name)=lower(:name)
          AND (CAST(:id AS uuid) IS NULL OR id <> :id))
    """),
        {"actor": actor, "id": preset_id, "name": name},
    ).scalar_one():
        raise problem(409, "preset_name", "A mapping preset already uses this name.")
    params = {
        "actor": actor,
        "name": name,
        "key": signature(sheet),
        "config": Jsonb(clean),
        "id": preset_id,
        "revision": payload.revision,
    }
    if preset_id:
        sql = """UPDATE asset_import_presets SET name=:name, signature=:key, configuration=:config,
          revision=revision+1, updated_at=statement_timestamp() WHERE id=:id AND administrator_id=:actor AND revision=:revision"""
    else:
        sql = """INSERT INTO asset_import_presets (administrator_id, name, signature, configuration)
          SELECT :actor,:name,:key,:config WHERE (SELECT count(*) FROM asset_import_presets WHERE administrator_id=:actor)<100"""
    saved = (
        connection.execute(
            text(
                sql
                + " RETURNING id, name, revision, configuration AS definition, true AS matches"
            ),
            params,
        )
        .mappings()
        .one_or_none()
    )
    if not saved:
        raise problem(
            409,
            "preset_revision",
            "Reload the preset before saving, or use one of the existing presets.",
        )
    return Preset.model_validate(saved)


def check_columns(definition, sheet):
    actual = {col.position for col in sheet.columns}
    selected = definition.mapping.keys() | definition.exclude_columns
    if selected != actual:
        raise SpreadsheetError(
            "Map or explicitly exclude every displayed worksheet column."
        )
    if any(
        col.position in definition.mapping
        and re.search(
            r"password|secret|token|privatekey|licensekey|apikey", token(col.label)
        )
        for col in sheet.columns
    ):
        raise SpreadsheetError(
            "Exclude columns containing credentials or license keys."
        )


def check_preset(connection, actor, definition, sheet):
    if not definition.preset_id:
        return
    revision = connection.execute(
        text("""
        SELECT revision FROM asset_import_presets WHERE id=:id AND administrator_id=:actor AND signature=:signature
    """),
        {"id": definition.preset_id, "actor": actor, "signature": signature(sheet)},
    ).scalar_one_or_none()
    if revision is None or revision != definition.preset_revision:
        raise SpreadsheetError(
            "This preset or worksheet structure changed. Read the columns and review the mapping again."
        )


def reconcile(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.category in {"new", "update", "unchanged"}:
            for key in row.identity:
                groups[key].append(row)
    for group in groups.values():
        if len(group) < 2:
            continue
        comparisons = set()
        for row in group:
            changes = dict(row.changes or {})
            if changes.get("stock_movement"):
                changes["stock_movement"] = {
                    key: value
                    for key, value in changes["stock_movement"].items()
                    if key != "operation_id"
                }
            comparisons.add(json.dumps(changes, sort_keys=True))
        exact = len(comparisons) == 1
        for index, row in enumerate(group):
            if row.category == "conflict":
                continue
            other = group[(index + 1) % len(group)]
            row.category = "conflict"
            row.field = "asset_code"
            row.reason = (
                ("Exact repeated record" if exact else "Conflicting record")
                + f" in worksheet {other.worksheet}, row {other.source_row}. Keep an approved row and skip or correct the others."
            )
            if not exact and row.changes and other.changes:
                row.before = {
                    key: value
                    for key, value in other.changes.items()
                    if row.changes.get(key) != value
                }


def validate(connection, actor, job, definitions):
    result = []
    revisions = {}
    versions = {"models": {}, "procurements": {}}
    aliases = suggestions(connection)
    with ExitStack() as stack:
        opened = stack.enter_context(
            spreadsheet(BytesIO(job["source"]), job["filename"])
        )
        cached = None
        if any(definition.use_cached_values for definition in definitions):
            if not job["filename"].lower().endswith(".xlsx"):
                raise SpreadsheetError(
                    "Saved formula values are only available in XLSX workbooks."
                )
            cached = stack.enter_context(
                spreadsheet(BytesIO(job["source"]), job["filename"], cached=True)
            )
        for definition in definitions:
            sheet = preview.inspect(
                job["source"],
                job["filename"],
                definition.worksheet,
                definition.header_row,
                aliases,
                opened=opened,
            )
            check_columns(definition, sheet)
            check_preset(connection, actor, definition, sheet)
            if not sheet.sample:
                raise SpreadsheetError(
                    "Exclude empty worksheets or choose the correct header row."
                )
            if definition.nexus_csv and not job["filename"].lower().endswith(".csv"):
                raise SpreadsheetError("CSV escaping applies only to CSV files.")
            selected = preview.validate_rows(
                connection,
                job["source"],
                job["filename"],
                definition,
                revisions,
                sheets=opened,
                max_rows=MAX_ROWS - len(result),
                workbook=True,
                checksum=job["checksum"],
                cached=cached[definition.worksheet]
                if cached is not None and definition.use_cached_values
                else None,
                versions=versions,
            )
            for row in selected:
                row.worksheet = definition.worksheet
            result.extend(selected)
    reconcile(result)
    check_procurement_conflicts(result)
    check_stock_targets(connection, result)
    annotate_prior_source(connection, actor, job["checksum"], result)
    return result, revisions, versions


def check_procurement_conflicts(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.category in {"new", "update", "unchanged"} and row.changes:
            created = row.changes.get("procurement_create")
            if created:
                groups[
                    (created["vendor_id"], created["invoice_reference"].lower())
                ].append((row, created))
    for group in groups.values():
        headers = {
            (
                item["purchase_date"],
                item["currency"],
                item["tax_basis"],
            )
            for _, item in group
        }
        if len(headers) > 1:
            for row, _ in group:
                row.category = "conflict"
                row.field = "invoice_reference"
                row.reason = "Conflicting procurement date, currency or tax basis for the same vendor and invoice reference."


def annotate_prior_source(connection, actor, checksum, rows):
    if not any(
        row.asset_id and row.category in {"update", "unchanged"} for row in rows
    ):
        return
    prior = set(
        connection.execute(
            text("""
        SELECT DISTINCT r.worksheet, r.source_row, r.asset_id
        FROM asset_imports j JOIN asset_import_rows r ON r.import_id=j.id
        WHERE j.administrator_id=:actor AND j.checksum=:checksum AND j.target='assets'
          AND j.status='complete' AND r.category IN ('new','update','unchanged') AND r.asset_id IS NOT NULL
    """),
            {"actor": actor, "checksum": checksum},
        ).tuples()
    )
    for row in rows:
        if (
            row.category in {"update", "unchanged"}
            and (row.worksheet, row.source_row, row.asset_id) in prior
        ):
            row.reason = "This source row was reviewed in a previous import. Compare it with the current inventory before applying updates."


def check_stock_targets(connection, rows):
    scopes = {}
    for row in rows:
        if row.category == "new":
            for identity in row.identity:
                if identity.startswith("stock:"):
                    _, category, location, key = identity.split(":", 3)
                    scopes[(category, location, key)] = row
    if not scopes:
        return
    keys = [
        dict(category=category, location=location, key=key)
        for category, location, key in scopes
    ]
    for category, location, key in connection.execute(
        text("""
        SELECT target.category::text, target.location::text, target.key
        FROM jsonb_to_recordset(:keys) AS target(category uuid, location uuid, key text)
        JOIN assets a ON a.category_id=target.category AND a.stock_location_id=target.location
          AND lower(a.stock_key)=target.key AND a.tracking_mode='quantity'
    """),
        {"keys": Jsonb(keys)},
    ):
        row = scopes[(category, location, key)]
        row.category, row.field = "conflict", "stock_key"
        row.reason = "A stock record already uses this item key at that location. Match its asset code or exclude the row."
