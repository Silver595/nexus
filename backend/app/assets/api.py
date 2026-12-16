from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import Connection, RowMapping
from sqlalchemy.exc import IntegrityError
from starlette.responses import JSONResponse

from app.assets import store
from app.assets.models import (
    Activity,
    Asset,
    AssetCreate,
    AssetListItem,
    AssetPatch,
    AssetQuery,
    Category,
    CategoryCreate,
    CategoryPatch,
    Page,
    PageQuery,
    Version,
)
from app.auth.api import require_session


class Problem(BaseModel):
    code: str
    message: str
    current_version: int | None = None


class ErrorResponse(BaseModel):
    detail: str | Problem


router = APIRouter(
    prefix="/api/v1",
    tags=["assets"],
    responses={
        401: {"model": ErrorResponse, "description": "Sign in required"},
        403: {"model": ErrorResponse, "description": "Origin or CSRF rejected"},
        404: {"model": ErrorResponse, "description": "Resource not found"},
        409: {
            "model": ErrorResponse,
            "description": "Duplicate, stale version, or archive state",
        },
        413: {"model": ErrorResponse, "description": "Request body exceeds 32 KiB"},
        415: {
            "model": ErrorResponse,
            "description": "Expected an application/json body",
        },
        422: {"model": ErrorResponse, "description": "Invalid input"},
        503: {"model": ErrorResponse, "description": "Persistence unavailable"},
    },
)

CONFLICTS = {
    "people_code_key": ("duplicate_person_code", "A person already uses this code."),
    "departments_name_key": (
        "duplicate_department",
        "A department already uses this name.",
    ),
    "designations_name_key": (
        "duplicate_designation",
        "A designation already uses this name.",
    ),
    "locations_name_key": (
        "duplicate_location",
        "This parent already has a location with that name.",
    ),
    "allocations_current": ("already_allocated", "This asset is already assigned."),
    "allocated_asset_state": (
        "allocated_asset_state",
        "Return or transfer this asset before changing its allocation status.",
    ),
    "allocated_person_state": (
        "allocated_person_state",
        "Return or transfer outstanding assets first.",
    ),
    "asset_category_name_key": (
        "duplicate_category",
        "A category already uses this name.",
    ),
    "asset_code_key": (
        "duplicate_asset_code",
        "An asset already uses this code, including archived assets.",
    ),
    "asset_serial_scope_key": (
        "duplicate_identifier",
        "Serial number already exists in this manufacturer and category.",
    ),
    "asset_serial_per_asset_key": (
        "duplicate_identifier",
        "This asset already has that serial number.",
    ),
    "asset_service_tag_scope_key": (
        "duplicate_identifier",
        "Service tag already exists for this manufacturer.",
    ),
    "asset_global_identifier_key": (
        "duplicate_identifier",
        "An inventory barcode or IMEI already exists.",
    ),
    "identifier_slot_key": (
        "duplicate_identifier",
        "This identifier slot is already in use.",
    ),
}


def integrity_response(error: IntegrityError) -> JSONResponse:
    # Match database constraint names, never expose driver error text or bound data.
    diagnostics = getattr(error.orig, "diag", None)
    name = getattr(diagnostics, "constraint_name", None)
    if name in CONFLICTS:
        code, message = CONFLICTS[name]
        return JSONResponse(
            {"detail": {"code": code, "message": message}}, status_code=409
        )
    if name == "assets_category_id_fkey":
        return JSONResponse(
            {
                "detail": {
                    "code": "invalid_category",
                    "message": "Select an existing asset category.",
                }
            },
            status_code=422,
        )
    if name == "identifier_imei_checksum":
        return JSONResponse(
            {
                "detail": {
                    "code": "invalid_imei",
                    "message": "Invalid IMEI check digit.",
                }
            },
            status_code=422,
        )
    return JSONResponse({"detail": "Service unavailable."}, status_code=503)


@contextmanager
def read_session(request: Request) -> Iterator[tuple[Connection, RowMapping]]:
    # Keep authorization, counts, and rows in one snapshot.
    with request.app.state.db.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as connection:
        yield connection, require_session(connection, request)


@contextmanager
def read(request: Request) -> Iterator[Connection]:
    with read_session(request) as (connection, _):
        yield connection


@contextmanager
def write(request: Request) -> Iterator[tuple[Connection, RowMapping]]:
    with request.app.state.db.begin() as connection:
        session = require_session(connection, request, csrf=True)
        if request.headers.getlist("origin") != [request.app.state.settings.origin]:
            raise HTTPException(403, "Invalid request origin.")
        yield connection, session


@router.get("/categories")
def list_categories(
    request: Request, query: Annotated[PageQuery, Query()]
) -> Page[Category]:
    with read(request) as connection:
        return store.categories(connection, query)


@router.post("/categories", status_code=201)
def register_category(request: Request, payload: CategoryCreate) -> Category:
    with write(request) as (connection, _):
        return store.create_category(connection, payload)


@router.get("/categories/{id}")
def get_category(request: Request, id: UUID) -> Category:
    with read(request) as connection:
        return store.category(connection, id)


@router.patch("/categories/{id}")
def update_category(request: Request, id: UUID, payload: CategoryPatch) -> Category:
    with write(request) as (connection, _):
        return store.edit_category(connection, id, payload)


@router.get("/assets")
def list_assets(
    request: Request, query: Annotated[AssetQuery, Query()]
) -> Page[AssetListItem]:
    with read(request) as connection:
        return store.list_assets(connection, query)


@router.post("/assets", status_code=201)
def register_asset(request: Request, payload: AssetCreate) -> Asset:
    with write(request) as (connection, session):
        return store.create_asset(connection, payload, session["user_id"])


@router.get("/assets/{id}")
def get_asset(request: Request, id: UUID) -> Asset:
    with read(request) as connection:
        return store.asset(connection, id)


@router.patch("/assets/{id}")
def update_asset(request: Request, id: UUID, payload: AssetPatch) -> Asset:
    with write(request) as (connection, session):
        return store.edit_asset(connection, id, payload, session["user_id"])


@router.post("/assets/{id}/archive")
def archive_asset(request: Request, id: UUID, payload: Version) -> Asset:
    with write(request) as (connection, session):
        return store.set_archived(
            connection, id, payload.version, session["user_id"], archive=True
        )


@router.post("/assets/{id}/restore")
def restore_asset(request: Request, id: UUID, payload: Version) -> Asset:
    with write(request) as (connection, session):
        return store.set_archived(
            connection, id, payload.version, session["user_id"], archive=False
        )


@router.get("/assets/{id}/activity")
def asset_activity(
    request: Request, id: UUID, query: Annotated[PageQuery, Query()]
) -> Page[Activity]:
    with read(request) as connection:
        return store.activity(connection, query, id)


@router.get("/activity")
def list_activity(
    request: Request, query: Annotated[PageQuery, Query()]
) -> Page[Activity]:
    with read(request) as connection:
        return store.activity(connection, query)
