from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field, SecretStr
from sqlalchemy import text

from app.assets.api import read, write
from app.assets.models import Input, Page, PageQuery, Version
from app.assets.store import problem
from app.auth.api import lock_user, throttle
from app.auth.passwords import PASSWORD_MAX, password_matches
from app.credentials import store
from app.credentials.models import (
    Access,
    AssetLink,
    Create,
    Credential,
    Edit,
    Event,
    LinkVersion,
    Replace,
)
from app.credentials.models import Query as CredentialQuery
from app.credentials.vault import VaultError

router = APIRouter(prefix="/api/v1/credentials", tags=["credentials"])


class Reauthenticate(Input):
    password: SecretStr = Field(min_length=1, max_length=PASSWORD_MAX)


@router.get("/vault")
def vault_status(request: Request):
    with read(request):
        pass
    vault = request.app.state.vault
    return {"status": vault.status(), "mode": vault.settings.vault_mode}


@router.post("/vault/check")
def vault_check(request: Request):
    with write(request) as (db, _):
        registered = {
            str(row[0]): row[1]
            for row in db.execute(text("SELECT id, secret_version FROM credentials"))
        }
        pending = db.execute(
            text(
                "SELECT count(*) FROM credential_operations WHERE completed_at IS NULL"
            )
        ).scalar_one()
        try:
            found = request.app.state.vault.references()
        except VaultError:
            raise problem(
                503, "vault_unavailable", "The credential vault is unavailable."
            ) from None
    return {
        "orphaned": len(found - registered.keys()),
        "missing": sum(
            version > 0 and id not in found for id, version in registered.items()
        ),
        "pending": pending,
    }


@router.post("/reauthenticate", status_code=204)
def reauthenticate(request: Request, payload: Reauthenticate):
    with write(request) as (db, session):
        previous = db.execute(
            text("SELECT password_hash FROM auth_users WHERE id=:id"),
            {"id": session["user_id"]},
        ).scalar_one()
    throttle(request, "credential_reauth", 5)
    verified = password_matches(previous, payload.password.get_secret_value())
    with write(request) as (db, session):
        current = lock_user(db, session["user_id"])
        verified = (
            verified and previous == current["password_hash"] and current["is_active"]
        )
        result = db.execute(
            text("""
            UPDATE auth_sessions SET credential_access_until=CASE WHEN :verified
                 THEN least(expires_at, statement_timestamp() + interval '2 minutes') ELSE NULL END
            WHERE id=:id AND revoked_at IS NULL AND expires_at > statement_timestamp()
        """),
            {"id": session["id"], "verified": verified},
        )
        if not result.rowcount:
            raise problem(401, "signed_out", "Sign in again.")
    if not verified:
        raise problem(403, "reauth_failed", "The current password is incorrect.")


@router.get("")
def list_credentials(
    request: Request, query: Annotated[CredentialQuery, Query()]
) -> Page[Credential]:
    with read(request) as db:
        total, items = store.listing(db, query)
        return Page[Credential](
            items=items, total=total, limit=query.limit, offset=query.offset
        )


@router.post("", status_code=201)
def create(request: Request, payload: Create) -> Credential:
    with write(request) as (db, session):
        if not request.app.state.vault.enabled:
            raise problem(
                503,
                "vault_disabled",
                "Enable the credential vault before storing secrets.",
            )
        store.start_create(db, session["user_id"], payload)
    return complete(request, payload.operation_id, payload.operation_id, payload.values)


@router.get("/{id}")
def details(request: Request, id: UUID) -> Credential:
    with read(request) as db:
        return store.credential(db, id)


@router.patch("/{id}")
def edit(request: Request, id: UUID, payload: Edit) -> Credential:
    with write(request) as (db, session):
        return store.edit(db, id, session["user_id"], payload)


def complete(request, id, operation, values=None):
    with write(request) as (db, _):
        return store.finish(db, request.app.state.vault, id, operation, values)


@router.post("/{id}/replace")
def replace(request: Request, id: UUID, payload: Replace) -> Credential:
    with write(request) as (db, session):
        if not request.app.state.vault.enabled:
            raise problem(
                503,
                "vault_disabled",
                "Enable the credential vault before storing secrets.",
            )
        store.start_replace(db, id, session["user_id"], payload)
    return complete(request, id, payload.operation_id, payload.values)


@router.post("/{id}/reconcile")
def reconcile(request: Request, id: UUID) -> Credential:
    with write(request) as (db, _):
        current = store.credential(db, id, lock=True)
        vault = request.app.state.vault
        if current.pending_operation:
            return store.finish(db, vault, id, current.pending_operation)
        try:
            if vault.version(id) != current.secret_version:
                raise problem(
                    409,
                    "vault_mismatch",
                    "The vault and inventory versions differ. Check the recovery checkpoint.",
                )
        except VaultError:
            raise problem(
                503, "vault_unavailable", "The credential vault is unavailable."
            ) from None
        return current


@router.post("/{id}/access")
def access(request: Request, id: UUID, payload: Access):
    with write(request):
        pass
    try:
        throttle(request, "credential_access", 20)
    except HTTPException as error:
        if error.status_code != 429:
            raise
        with write(request) as (db, session):
            store.credential(db, id)
            store.event(
                db,
                id,
                session["user_id"],
                "reveal" if payload.purpose == "reveal" else "clipboard_access",
                "denied",
                field=payload.field,
            )
        raise
    issue = None
    value = None
    with write(request) as (db, session):
        current = store.credential(db, id, lock=True)
        fresh = db.execute(
            text("""
            SELECT coalesce(credential_access_until > statement_timestamp(), false)
            FROM auth_sessions WHERE id=:id AND revoked_at IS NULL AND expires_at > statement_timestamp()
            FOR SHARE
        """),
            {"id": session["id"]},
        ).scalar_one_or_none()
        outcome = "denied"
        if fresh is None:
            issue = problem(401, "signed_out", "Sign in again.")
        elif not fresh:
            issue = problem(
                403,
                "reauth_required",
                "Confirm your password before accessing a secret field.",
            )
        elif (
            current.pending_operation
            or current.archived_at
            or not current.secret_version
        ):
            issue = problem(
                409,
                "credential_locked",
                "This credential is locked. Restore or reconcile it first.",
            )
        elif payload.field not in current.fields:
            issue = problem(404, "field_missing", "Secret field not found.")
        else:
            vault = request.app.state.vault
            try:
                if vault.version(id) != current.secret_version:
                    outcome = "inconsistent"
                    issue = problem(
                        409,
                        "vault_mismatch",
                        "The vault and inventory versions differ. Check the recovery checkpoint.",
                    )
                else:
                    value = vault.read(id, current.secret_version)["values"].get(
                        payload.field
                    )
                    if not isinstance(value, str):
                        outcome = "inconsistent"
                        issue = problem(
                            409,
                            "vault_mismatch",
                            "The stored field differs from the credential metadata.",
                        )
                    else:
                        outcome = "success"
            except VaultError:
                outcome = "unavailable"
                issue = problem(
                    503, "vault_unavailable", "The credential vault is unavailable."
                )
        store.event(
            db,
            id,
            session["user_id"],
            "reveal" if payload.purpose == "reveal" else "clipboard_access",
            outcome,
            field=payload.field,
        )
    if issue:
        raise issue
    return {"value": value}


@router.post("/{id}/archive")
def archive(request: Request, id: UUID, payload: Version) -> Credential:
    with write(request) as (db, session):
        return store.archive(db, id, session["user_id"], payload.version, True)


@router.post("/{id}/restore")
def restore(request: Request, id: UUID, payload: Version) -> Credential:
    with write(request) as (db, session):
        return store.archive(db, id, session["user_id"], payload.version, False)


@router.post("/{id}/assets/{asset}")
def link(request: Request, id: UUID, asset: UUID, payload: LinkVersion) -> Credential:
    with write(request) as (db, session):
        current = store.credential(db, id, lock=True)
        store.mutable(current, payload.version)
        store.active(current)
        if store.attach(db, id, asset, session["user_id"], payload.linked):
            db.execute(
                text(
                    "UPDATE credentials SET version=version+1, updated_at=now() WHERE id=:id"
                ),
                {"id": id},
            )
        return store.credential(db, id)


@router.get("/{id}/assets")
def links(
    request: Request, id: UUID, query: Annotated[PageQuery, Query()]
) -> Page[AssetLink]:
    with read(request) as db:
        store.credential(db, id)
        variables = query.model_dump() | {"id": id}
        total = db.execute(
            text("SELECT count(*) FROM credential_assets WHERE credential_id=:id"),
            variables,
        ).scalar_one()
        rows = db.execute(
            text("""
            SELECT a.id, a.asset_code, a.name FROM credential_assets l
            JOIN assets a ON a.id=l.asset_id WHERE l.credential_id=:id
            ORDER BY lower(a.asset_code), a.id LIMIT :limit OFFSET :offset
        """),
            variables,
        ).mappings()
        return Page[AssetLink](
            items=[AssetLink.model_validate(row) for row in rows],
            total=total,
            **query.model_dump(),
        )


@router.get("/{id}/activity")
def history(
    request: Request, id: UUID, query: Annotated[PageQuery, Query()]
) -> Page[Event]:
    with read(request) as db:
        store.credential(db, id)
        variables = query.model_dump() | {"id": id}
        total = db.execute(
            text("SELECT count(*) FROM credential_activity WHERE credential_id=:id"),
            variables,
        ).scalar_one()
        rows = db.execute(
            text("""
            SELECT id, actor_id, event_type, outcome, field, asset_id, created_at FROM credential_activity
            WHERE credential_id=:id ORDER BY id DESC LIMIT :limit OFFSET :offset
        """),
            variables,
        ).mappings()
        return Page[Event](
            items=[Event.model_validate(row) for row in rows],
            total=total,
            **query.model_dump(),
        )
