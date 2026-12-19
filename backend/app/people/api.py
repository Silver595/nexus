from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from openpyxl.utils.exceptions import IllegalCharacterError
from sqlalchemy import text

from app.assets.api import read, read_session, write
from app.assets.models import Page, Version
from app.assets.store import problem
from app.people import allocations, store
from app.people.models import (
    PEOPLE_FIELDS,
    Allocation,
    AllocationExport,
    AllocationQuery,
    BulkExecute,
    BulkMovement,
    BulkRow,
    DirectoryExport,
    DirectoryQuery,
    MoveAsset,
    Movement,
    Person,
    PersonInput,
    PersonPatch,
    PersonSummary,
    Reference,
    ReferenceInput,
    ReferenceKind,
    ReferencePatch,
    ReferenceQuery,
)
from app.spreadsheets.api import attachment, processing
from app.spreadsheets.files import download_file

router = APIRouter(prefix="/api/v1", tags=["people and allocations"])
Format = Literal["csv", "xlsx"]
REPORT_FIELDS = (
    ("person_code", "Person code"),
    ("person_name", "Full name"),
    ("department", "Department"),
    ("asset_code", "Asset code"),
    ("asset_name", "Asset name"),
    ("identifiers", "Asset identifiers"),
    ("assigned_at", "Assigned at"),
    ("expected_return_at", "Expected return"),
    ("returned_at", "Returned at"),
    ("assignment_condition", "Assignment condition"),
    ("return_condition", "Return condition"),
    ("disposition", "Disposition"),
    ("assignment_notes", "Assignment notes"),
    ("return_notes", "Return notes"),
)


@router.get("/people/references/{kind}")
def references(
    request: Request, kind: ReferenceKind, query: Annotated[ReferenceQuery, Query()]
) -> Page[Reference]:
    with read(request) as connection:
        return store.references(connection, kind, query)


@router.post("/people/references/{kind}", status_code=201)
def create_reference(
    request: Request, kind: ReferenceKind, payload: ReferenceInput
) -> Reference:
    with write(request) as (connection, _):
        return store.save_reference(connection, kind, payload)


@router.patch("/people/references/{kind}/{id}")
def edit_reference(
    request: Request, kind: ReferenceKind, id: UUID, payload: ReferencePatch
) -> Reference:
    with write(request) as (connection, _):
        return store.save_reference(connection, kind, payload, id)


@router.get("/people")
def directory(
    request: Request, query: Annotated[DirectoryQuery, Query()]
) -> Page[PersonSummary]:
    with read(request) as connection:
        return store.directory(connection, query)


@router.post("/people", status_code=201)
def create_person(request: Request, payload: PersonInput) -> Person:
    with write(request) as (connection, _):
        return store.save_person(connection, payload)


@router.get("/people/import-template")
def people_template(request: Request, format: Format = "xlsx"):
    with read(request):
        pass
    return attachment(
        download_file(format, [label for _, label in PEOPLE_FIELDS], (), "People"),
        format,
        "nexus-people-template",
    )


def report_file(connection, sql, params, fields, format, title):
    rows = (
        connection.execution_options(stream_results=True)
        .execute(text(sql), params)
        .mappings()
        .yield_per(250)
    )
    try:
        return download_file(
            format,
            [label for _, label in fields],
            ([row[field] for field, _ in fields] for row in rows),
            title,
        )
    except IllegalCharacterError:
        raise problem(
            422,
            "export_characters",
            "A record contains characters unsupported by Excel. Export CSV or correct the record.",
        ) from None


@router.get("/people/export")
def export_people(request: Request, query: Annotated[DirectoryExport, Query()]):
    format = query.format
    where, order, params = store.directory_filter(query)
    with processing(), read_session(request) as (connection, _):
        file = report_file(
            connection,
            f"""
            {store.LOCATION_PATHS}
            SELECT p.person_code, p.full_name, p.email, p.phone, p.employment_type, p.status,
                p.joined_at, p.left_at, p.notes, d.name AS department,
                t.name AS designation, path.path AS location
            FROM people p {store.PERSON_JOINS}
            LEFT JOIN location_paths path ON path.id = p.location_id
            WHERE {where} ORDER BY {order}
        """,
            params,
            PEOPLE_FIELDS,
            format,
            "People",
        )
    return attachment(file, format, "nexus-people")


@router.get("/people/{id}")
def person(request: Request, id: UUID) -> Person:
    with read(request) as connection:
        return store.person(connection, id)


@router.patch("/people/{id}")
def edit_person(request: Request, id: UUID, payload: PersonPatch) -> Person:
    with write(request) as (connection, _):
        return store.save_person(connection, payload, id)


@router.post("/people/{id}/archive")
@router.post("/people/{id}/restore")
def person_archive(request: Request, id: UUID, payload: Version) -> Person:
    with write(request) as (connection, _):
        return store.set_archived(
            connection, id, payload.version, request.url.path.endswith("/archive")
        )


@router.get("/allocations")
def allocation_list(
    request: Request, query: Annotated[AllocationQuery, Query()]
) -> Page[Allocation]:
    with read(request) as connection:
        return allocations.list_allocations(connection, query)


def require_exact_date(payload: Movement) -> None:
    if payload.date_precision != "exact" or payload.date is None:
        raise problem(
            422,
            "invalid_allocation_date",
            "Ordinary allocations require an actual assignment date.",
        )


@router.post("/allocations")
def allocation_move(request: Request, payload: MoveAsset) -> Allocation:
    require_exact_date(payload)
    with write(request) as (connection, session):
        return allocations.move(connection, session["user_id"], payload, payload)


@router.post("/allocations/preview")
def allocation_preview(request: Request, payload: BulkMovement) -> list[BulkRow]:
    require_exact_date(payload)
    with write(request) as (connection, _):
        return allocations.preview(connection, payload)


@router.post("/allocations/execute")
def allocation_execute(request: Request, payload: BulkExecute) -> list[BulkRow]:
    require_exact_date(payload)
    with write(request) as (connection, session):
        return allocations.execute(connection, session["user_id"], payload)


@router.get("/allocations/report")
def allocation_report(request: Request, query: Annotated[AllocationExport, Query()]):
    format = query.format
    where, order, params = allocations.history_filter(query)
    with processing(), read_session(request) as (connection, _):
        file = report_file(
            connection,
            f"""
            SELECT {allocations.FIELDS}, identifiers.values AS identifiers {allocations.JOINS}
            LEFT JOIN LATERAL (
                SELECT string_agg(identifier_type || ': ' || identifier_value, '; '
                    ORDER BY identifier_type, slot) AS values
                FROM asset_identifiers WHERE asset_id = al.asset_id
            ) identifiers ON true
            WHERE {where} ORDER BY {order}
        """,
            params,
            REPORT_FIELDS,
            format,
            "Allocations",
        )
    return attachment(file, format, "nexus-allocations")
