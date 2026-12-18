from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.assets.api import read, write
from app.assets.models import Page, PageQuery, Version
from app.licenses import store
from app.licenses.models import (
    Allocation,
    Assignment,
    Entitlement,
    EntitlementEdit,
    EntitlementInput,
    Event,
    LicenseSearch,
    Product,
    ProductEdit,
    ProductInput,
    ProductQuery,
    RelatedAllocation,
    RelatedAllocationQuery,
    Renewal,
)

router = APIRouter(prefix="/api/v1/licenses", tags=["licenses"])


@router.get("/products")
def products(
    request: Request, query: Annotated[ProductQuery, Query()]
) -> Page[Product]:
    with read(request) as connection:
        return store.products(connection, query)


@router.post("/products", status_code=201)
def create_product(request: Request, payload: ProductInput) -> Product:
    with write(request) as (connection, session):
        return store.save_product(connection, session["user_id"], payload)


@router.get("/products/{id}")
def product(request: Request, id: UUID) -> Product:
    with read(request) as connection:
        return Product.model_validate(
            store.get_row(connection, "software_products", id)
        )


@router.patch("/products/{id}")
def edit_product(request: Request, id: UUID, payload: ProductEdit) -> Product:
    with write(request) as (connection, session):
        return store.save_product(connection, session["user_id"], payload, id)


@router.post("/products/{id}/{action}")
def product_state(
    request: Request, id: UUID, action: Literal["archive", "restore"], payload: Version
) -> Product:
    with write(request) as (connection, session):
        return store.product_state(
            connection, session["user_id"], id, payload.version, action == "archive"
        )


@router.get("/entitlements")
def entitlements(
    request: Request, query: Annotated[LicenseSearch, Query()]
) -> Page[Entitlement]:
    with read(request) as connection:
        return store.entitlements(connection, query)


@router.post("/entitlements", status_code=201)
def create_entitlement(request: Request, payload: EntitlementInput) -> Entitlement:
    with write(request) as (connection, session):
        id = store.save_entitlement(connection, session["user_id"], payload)
        return store.entitlement(connection, id)


@router.get("/entitlements/{id}")
def entitlement(request: Request, id: UUID) -> Entitlement:
    with read(request) as connection:
        return store.entitlement(connection, id)


@router.patch("/entitlements/{id}")
def edit_entitlement(
    request: Request, id: UUID, payload: EntitlementEdit
) -> Entitlement:
    with write(request) as (connection, session):
        store.save_entitlement(connection, session["user_id"], payload, id)
        return store.entitlement(connection, id)


@router.get("/allocations")
def related_allocations(
    request: Request, query: Annotated[RelatedAllocationQuery, Query()]
) -> Page[RelatedAllocation]:
    with read(request) as connection:
        return store.related_allocations(connection, query)


@router.get("/entitlements/{id}/allocations")
def allocations(
    request: Request, id: UUID, query: Annotated[PageQuery, Query()]
) -> Page[Allocation]:
    with read(request) as connection:
        return store.allocations(connection, id, query)


@router.post("/entitlements/{id}/allocations", status_code=201)
def assign(request: Request, id: UUID, payload: Assignment) -> Entitlement:
    with write(request) as (connection, session):
        store.change_assignment(
            connection, session["user_id"], id, payload, assignee=payload.assignee_id
        )
        return store.entitlement(connection, id)


@router.post("/entitlements/{id}/allocations/{allocation_id}/revoke")
def revoke(
    request: Request, id: UUID, allocation_id: UUID, payload: Version
) -> Entitlement:
    with write(request) as (connection, session):
        store.change_assignment(
            connection, session["user_id"], id, payload, revoke=allocation_id
        )
        return store.entitlement(connection, id)


@router.post("/entitlements/{id}/allocations/{allocation_id}/reassign")
def reassign(
    request: Request, id: UUID, allocation_id: UUID, payload: Assignment
) -> Entitlement:
    with write(request) as (connection, session):
        store.change_assignment(
            connection,
            session["user_id"],
            id,
            payload,
            revoke=allocation_id,
            assignee=payload.assignee_id,
        )
        return store.entitlement(connection, id)


@router.get("/entitlements/{id}/history")
def history(
    request: Request, id: UUID, query: Annotated[PageQuery, Query()]
) -> Page[Event]:
    with read(request) as connection:
        return store.history(connection, id, query)


@router.post("/entitlements/{id}/renew")
def renew(request: Request, id: UUID, payload: Renewal) -> Entitlement:
    with write(request) as (connection, session):
        store.save_entitlement(
            connection, session["user_id"], payload, id, renewal=True
        )
        return store.entitlement(connection, id)


@router.post("/entitlements/{id}/{action}")
def entitlement_state(
    request: Request, id: UUID, action: Literal["archive", "restore"], payload: Version
) -> Entitlement:
    with write(request) as (connection, session):
        store.entitlement_state(
            connection, session["user_id"], id, payload.version, action == "archive"
        )
        return store.entitlement(connection, id)
