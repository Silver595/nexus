from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import PurePosixPath
from tempfile import TemporaryFile
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import UUID

from anyio import fail_after
from fastapi import APIRouter, Query, Request
from openpyxl.utils.exceptions import IllegalCharacterError
from pydantic import ValidationError
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import StreamingResponse

from app.assets import store as inventory
from app.assets.api import read, read_session, write
from app.assets.models import AssetQuery, Page, PageQuery
from app.licenses import spreadsheets as license_import
from app.licenses import store as licenses
from app.licenses.models import LicenseExport
from app.people import spreadsheets as people_import
from app.spreadsheets import inventory_export, preview, store, workbook
from app.spreadsheets.files import SpreadsheetError, download_file
from app.spreadsheets.models import (
    ALIASES,
    ATTRIBUTES,
    FIELDS,
    IDENTIFIERS,
    LICENSE_ALIASES,
    LICENSE_FIELDS,
    OPTIONS,
    PEOPLE_ALIASES,
    Confirm,
    Export,
    ImportJob,
    ImportQuery,
    ImportRow,
    ImportTarget,
    Preset,
    PresetInput,
    Preview,
    Selection,
    Sheet,
    WorkbookPreview,
)

router = APIRouter(prefix="/api/v1", tags=["spreadsheets"])
workbooks = BoundedSemaphore(2)
MIME = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
IDENTIFIER_COLUMNS = [
    (kind, slot, f"{label} {slot}" if limit > 1 else label)
    for kind, (label, limit) in IDENTIFIERS.items()
    for slot in range(1, limit + 1)
]
HEADERS = (
    list(FIELDS.values())
    + [header for _, _, header in IDENTIFIER_COLUMNS]
    + [OPTIONS[f"spec.{attribute}"] for attribute in ATTRIBUTES]
    + ["Clear fields", "Archived at", "Created at", "Updated at"]
)


@contextmanager
def processing():
    if not workbooks.acquire(blocking=False):
        raise inventory.problem(
            429,
            "spreadsheet_busy",
            "Spreadsheet processing is busy. Try again shortly.",
        )
    try:
        yield
    finally:
        workbooks.release()


def spreadsheet_problem(error):
    return inventory.problem(422, "invalid_spreadsheet", str(error))


def authenticate_upload(request):
    with write(request):
        pass


def finish_upload(request, file, name, checksum, target):
    try:
        sheets = preview.scan(
            file,
            name,
            {"people": PEOPLE_ALIASES, "licenses": LICENSE_ALIASES, "assets": ALIASES}[
                target
            ],
        )
        if target == "licenses":
            file.seek(0)
            license_import.verify_source(file, name)
    except SpreadsheetError as error:
        raise spreadsheet_problem(error) from None
    file.seek(0)
    source = file.read()
    with write(request) as (connection, session):
        return store.create_job(
            connection, session["user_id"], source, name, checksum, sheets, target
        )


@router.post(
    "/imports",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            },
        }
    },
)
async def upload(
    request: Request,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
    target: ImportTarget = "assets",
) -> ImportJob:
    if request.headers.get("content-type") != "application/octet-stream":
        raise inventory.problem(
            415, "upload_type", "Send the XLSX or CSV as a binary file."
        )
    await run_in_threadpool(authenticate_upload, request)
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    if not name or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise inventory.problem(
            422, "upload_filename", "Choose a file with a supported filename."
        )
    maximum = request.app.state.settings.import_upload_mib * 1024 * 1024
    declared = request.headers.get("content-length", "")
    if declared and (
        not declared.isascii() or not declared.isdecimal() or len(declared) > 12
    ):
        raise inventory.problem(400, "upload_length", "Invalid upload length.")
    if declared and int(declared) > maximum:
        raise inventory.problem(
            413, "upload_size", f"Upload exceeds {maximum // 1024**2} MiB."
        )
    with processing(), TemporaryFile() as file:
        digest = sha256()
        size = 0
        try:
            with fail_after(45):
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > maximum:
                        raise inventory.problem(
                            413,
                            "upload_size",
                            f"Upload exceeds {maximum // 1024**2} MiB.",
                        )
                    digest.update(chunk)
                    await run_in_threadpool(file.write, chunk)
        except ClientDisconnect, TimeoutError:
            raise inventory.problem(
                408,
                "upload_interrupted",
                "Upload was interrupted. Select the file and retry.",
            ) from None
        if not size or declared and size != int(declared):
            raise inventory.problem(
                422, "upload_empty", "Upload is empty or incomplete."
            )
        return await run_in_threadpool(
            finish_upload, request, file, name, digest.hexdigest(), target
        )


@router.get("/imports")
def history(
    request: Request, query: Annotated[ImportQuery, Query()]
) -> Page[ImportJob]:
    with read_session(request) as (connection, session):
        actor = session["user_id"]
        return store.history(connection, actor, query)


@router.get("/imports/{id}")
def get_job(request: Request, id: UUID) -> ImportJob:
    with read_session(request) as (connection, session):
        actor = session["user_id"]
        return store.summary(store.job_row(connection, actor, id))


@router.post("/imports/{id}/sheet")
def sheet(request: Request, id: UUID, selection: Selection) -> Sheet:
    with processing(), write(request) as (connection, session):
        job = store.job_row(connection, session["user_id"], id, source=True)
        store.check_draft(job)
        try:
            result = preview.inspect(
                job["source"],
                job["filename"],
                selection.worksheet,
                selection.header_row,
                {"people": PEOPLE_ALIASES, "licenses": LICENSE_ALIASES}.get(
                    job["target"]
                )
                if job["target"] != "assets"
                else workbook.suggestions(connection),
            )
            if job["target"] == "assets":
                result.presets = workbook.available_presets(
                    connection, session["user_id"], result
                )
            return result
        except SpreadsheetError as error:
            raise spreadsheet_problem(error) from None


@router.post("/imports/{id}/preview")
def validate(request: Request, id: UUID, definition: Preview) -> ImportJob:
    with processing(), write(request) as (connection, session):
        job = store.job_row(connection, session["user_id"], id, source=True, lock=True)
        store.check_draft(job)
        if definition.target != job["target"]:
            raise inventory.problem(
                422, "import_target", "Select a mapping for this import type."
            )
        if definition.nexus_csv and not job["filename"].lower().endswith(".csv"):
            raise inventory.problem(
                422,
                "invalid_definition",
                "CSV escaping is available for CSV files only.",
            )
        connection.execute(text("SET LOCAL statement_timeout = '15s'"))
        revisions = None
        versions = None
        try:
            if job["target"] == "people":
                data = people_import.validate_rows(
                    connection, job["source"], job["filename"], definition
                )
            elif job["target"] == "licenses":
                data = license_import.validate_rows(
                    connection, job["source"], job["filename"], definition
                )
            else:
                revisions = {}
                versions = {"models": {}, "procurements": {}}
                data = preview.validate_rows(
                    connection,
                    job["source"],
                    job["filename"],
                    definition,
                    revisions,
                    checksum=job["checksum"],
                    versions=versions,
                )
                workbook.check_procurement_conflicts(data)
        except SpreadsheetError as error:
            raise spreadsheet_problem(error) from None
        return store.update_preview(
            connection, id, definition, data, revisions, versions=versions
        )


@router.post("/imports/{id}/workbook-preview")
def validate_workbook(
    request: Request, id: UUID, configuration: WorkbookPreview
) -> ImportJob:
    with processing(), write(request, snapshot=True) as (connection, session):
        actor = session["user_id"]
        job = store.job_row(connection, actor, id, source=True, lock=True)
        store.check_draft(job)
        if job["target"] != "assets":
            raise inventory.problem(422, "import_target", "Select an asset workbook.")
        connection.execute(text("SET LOCAL statement_timeout = '15s'"))
        try:
            data, revisions, versions = workbook.validate(
                connection, actor, job, configuration.worksheets
            )
        except SpreadsheetError as error:
            raise spreadsheet_problem(error) from None
        return store.update_preview(
            connection,
            id,
            configuration.worksheets[0],
            data,
            revisions,
            configuration.worksheets,
            versions=versions,
        )


@router.post("/imports/{id}/presets", status_code=201)
@router.patch("/imports/{id}/presets/{preset_id}")
def mapping_preset(
    request: Request, id: UUID, payload: PresetInput, preset_id: UUID | None = None
) -> Preset:
    with processing(), write(request) as (connection, session):
        actor = session["user_id"]
        job = store.job_row(connection, actor, id, source=True, lock=True)
        store.check_draft(job)
        if job["target"] != "assets" or payload.definition.target != "assets":
            raise inventory.problem(
                422,
                "import_target",
                "Mapping presets are available for asset workbooks.",
            )
        selected = payload.definition
        try:
            sheet = preview.inspect(
                job["source"], job["filename"], selected.worksheet, selected.header_row
            )
            return workbook.save_preset(connection, actor, sheet, payload, preset_id)
        except SpreadsheetError as error:
            raise spreadsheet_problem(error) from None


@router.get("/imports/{id}/rows")
def results(
    request: Request,
    id: UUID,
    category: Literal["new", "update", "unchanged", "invalid", "conflict", "skipped"]
    | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    worksheet: Annotated[str | None, Query(max_length=31)] = None,
) -> Page[ImportRow]:
    with read_session(request) as (connection, session):
        actor = session["user_id"]
        job = store.summary(store.job_row(connection, actor, id))
        return store.preview_rows(
            connection, job, PageQuery(limit=limit, offset=offset), category, worksheet
        )


@router.post("/imports/{id}/execute")
def execute(request: Request, id: UUID, confirmation: Confirm) -> ImportJob:
    with write(request) as (connection, session):
        return store.execute(connection, session["user_id"], id, confirmation)


@router.post("/imports/{id}/discard")
def discard(request: Request, id: UUID) -> ImportJob:
    with write(request) as (connection, session):
        return store.discard(
            connection, store.job_row(connection, session["user_id"], id, lock=True)
        )


def attachment(file, format, basename):
    def content() -> Iterator[bytes]:
        with file:
            yield from iter(lambda: file.read(65536), b"")

    return StreamingResponse(
        content(),
        media_type=MIME[format],
        headers={
            "Content-Disposition": f'attachment; filename="{basename}.{format}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/imports/{id}/errors")
def errors(request: Request, id: UUID):
    with processing(), read_session(request) as (connection, session):
        actor = session["user_id"]
        job = store.summary(store.job_row(connection, actor, id))
        if job.status == "expired":
            raise inventory.problem(409, "import_closed", "This import has expired.")
        rows = connection.execute(
            text("""
            SELECT worksheet, source_row, asset_code, field, reason FROM asset_import_rows
            WHERE import_id=:id AND category IN ('conflict','invalid','skipped')
            ORDER BY worksheet, source_row
        """),
            {"id": id},
        ).yield_per(400)
        file = download_file(
            "csv",
            [
                "Worksheet",
                "Source row",
                {
                    "people": "Person code",
                    "licenses": "Entitlement reference",
                    "assets": "Asset code",
                }[job.target],
                "Field",
                "Reason",
                "Suggested action",
            ],
            (
                (
                    worksheet,
                    number,
                    code,
                    field,
                    reason,
                    "Correct the source and validate again."
                    if field
                    else "Review the row selection.",
                )
                for worksheet, number, code, field, reason in rows
            ),
            "Import errors",
        )
    return attachment(file, "csv", "nexus-import-errors")


@router.get("/assets/import-template")
def template(request: Request, format: Literal["csv", "xlsx"] = "xlsx"):
    with read(request):
        pass
    return attachment(
        download_file(format, HEADERS, (), "Assets"), format, "nexus-import-template"
    )


@router.get("/licenses/import-template")
def license_template(request: Request, format: Literal["csv", "xlsx"] = "xlsx"):
    with read(request):
        pass
    return attachment(
        download_file(format, LICENSE_FIELDS.values(), (), "Licenses"),
        format,
        "nexus-license-template",
    )


@router.get("/licenses/export")
def export_licenses(request: Request, query: Annotated[LicenseExport, Query()]):
    source, order, params = licenses.listing(query)
    columns = [
        f"p.{field}"
        if field in license_import.PRODUCT_COLUMNS
        else f"e.{field}::text"
        if field == "amount"
        else f"e.{field}"
        for field in LICENSE_FIELDS
    ]
    with processing(), read(request) as connection:
        records = connection.execute(
            text(f"SELECT {', '.join(columns)} {source} ORDER BY {order}"), params
        ).yield_per(400)
        file = download_file(query.format, LICENSE_FIELDS.values(), records, "Licenses")
    return attachment(file, query.format, "nexus-licenses")


@router.post("/assets/export")
def export(request: Request, definition: Export):
    with (
        processing(),
        write(request, snapshot=definition.layout != "legacy") as (connection, _),
    ):
        try:
            filters = AssetQuery.model_validate(
                definition.filters if definition.scope == "filtered" else {}
            )
        except ValidationError:
            raise inventory.problem(
                422, "export_filters", "Invalid inventory filters."
            ) from None
        if (
            definition.scope == "filtered"
            and {"limit", "offset"} & definition.filters.keys()
        ):
            raise inventory.problem(
                422,
                "export_filters",
                "Export uses inventory filters without pagination.",
            )
        if definition.scope in {"archived", "selected"}:
            filters.archived = "archived" if definition.scope == "archived" else "all"
        where, order, params = inventory.inventory_filter(filters)
        if definition.scope == "selected":
            if not definition.asset_ids:
                raise inventory.problem(
                    422, "export_selection", "Select at least one asset to export."
                )
            where += " AND a.id = ANY(:selection)"
            params["selection"] = definition.asset_ids
        if definition.layout != "legacy":
            try:
                file = inventory_export.generate(
                    connection, where, order, params, definition
                )
            except IllegalCharacterError:
                raise inventory.problem(
                    422,
                    "export_characters",
                    "An asset contains control characters unsupported by Excel. Export CSV or correct the asset.",
                ) from None
            return attachment(file, definition.format, "nexus-assets")
        projections = ", ".join(
            "c.name AS category_name" if field == "category_id" else f"a.{field}"
            for field in FIELDS
        )
        rows = (
            connection.execution_options(stream_results=True)
            .execute(
                text(f"""
                SELECT {projections}, a.custom_attributes, a.field_values, a.tracking_mode,
                  a.archived_at, a.created_at, a.updated_at, identifiers.values
                FROM assets a JOIN asset_categories c ON c.id = a.category_id
                LEFT JOIN LATERAL (
                    SELECT jsonb_object_agg(identifier_type || ':' || slot, identifier_value) AS values
                    FROM asset_identifiers WHERE asset_id = a.id
                ) identifiers ON true
                WHERE {where} ORDER BY {order}
            """),
                params,
            )
            .mappings()
            .yield_per(250)
        )
        try:
            file = download_file(
                definition.format, HEADERS, export_rows(rows), "Assets"
            )
        except IllegalCharacterError:
            raise inventory.problem(
                422,
                "export_characters",
                "An asset contains control characters unsupported by Excel. Export CSV or correct the asset.",
            ) from None
    return attachment(file, definition.format, "nexus-assets")


def export_rows(rows):
    for row in rows:
        if row["field_values"] or row["tracking_mode"] == "quantity":
            raise inventory.problem(
                422,
                "export_flexible_assets",
                "This selection contains stock records or custom field values the current spreadsheet format cannot preserve. Export individual assets without custom values.",
            )
        identifiers = row["values"] or {}
        yield (
            *(
                row["category_name"] if field == "category_id" else row[field]
                for field in FIELDS
            ),
            *(
                identifiers.get(f"{kind}:{slot}")
                for kind, slot, _ in IDENTIFIER_COLUMNS
            ),
            *(row["custom_attributes"].get(key) for key in ATTRIBUTES),
            None,
            *(
                row[key].isoformat() if row[key] else None
                for key in ("archived_at", "created_at", "updated_at")
            ),
        )
