from uuid import UUID

from sqlalchemy import Connection, text

from app.assets.store import problem
from app.credentials.models import FIELDS, Credential, Metadata, Query
from app.credentials.vault import Vault, VaultError

COLUMNS = """
c.id, c.name, c.credential_type, c.username, c.service, c.description,
c.fields, c.secret_version, c.expires_at, c.version, c.created_at, c.updated_at, c.archived_at,
(SELECT id FROM credential_operations WHERE credential_id=c.id AND completed_at IS NULL) AS pending_operation,
(SELECT fields FROM credential_operations WHERE credential_id=c.id AND completed_at IS NULL) AS pending_fields
"""
ORDER = {
    "updated": "c.updated_at DESC",
    "name": "lower(c.name)",
    "expiry": "c.expires_at NULLS LAST",
}


def credential(db, id, *, lock=False):
    query = f"SELECT {COLUMNS} FROM credentials c WHERE c.id=:id" + (
        " FOR UPDATE OF c" if lock else ""
    )
    row = db.execute(text(query), {"id": id}).mappings().one_or_none()
    if row is None:
        raise problem(404, "credential_missing", "Credential not found.")
    return Credential.model_validate(row)


def listing(db, query: Query):
    filters = []
    values = query.model_dump()
    if query.state != "all":
        filters.append(
            "c.archived_at IS NULL"
            if query.state == "active"
            else "c.archived_at IS NOT NULL"
        )
    if query.credential_type:
        filters.append("c.credential_type = :credential_type")
    if query.asset_id:
        filters.append(
            "EXISTS (SELECT FROM credential_assets l WHERE l.credential_id=c.id AND l.asset_id=:asset_id)"
        )
    if query.q:
        values["pattern"] = (
            "%"
            + query.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            + "%"
        )
        filters.append(
            "(c.name ILIKE :pattern OR c.username ILIKE :pattern OR c.service ILIKE :pattern)"
        )
    where = " AND ".join(filters) or "true"
    total = db.execute(
        text(f"SELECT count(*) FROM credentials c WHERE {where}"), values
    ).scalar_one()
    result = db.execute(
        text(f"""
        SELECT {COLUMNS} FROM credentials c WHERE {where}
        ORDER BY {ORDER[query.sort]}, c.id LIMIT :limit OFFSET :offset
    """),
        values,
    ).mappings()
    return total, [Credential.model_validate(item) for item in result]


def mutable(current, version):
    if current.version != version:
        raise problem(
            409, "stale_version", "This credential changed. Reload and try again."
        )
    if current.pending_operation:
        raise problem(
            409,
            "pending_secret",
            "Reconcile or resume the pending secret operation first.",
        )


def active(current):
    if current.archived_at is not None:
        raise problem(
            409,
            "archived_credential",
            "Restore this credential before changing or accessing it.",
        )


def event(
    db, id, actor, action, outcome="success", *, operation=None, asset=None, field=None
):
    db.execute(
        text("""
        INSERT INTO credential_activity (credential_id, actor_id, event_type, outcome, operation_id, asset_id, field)
        VALUES (:id, :actor, :action, :outcome, :operation, :asset, :field)
    """),
        dict(
            id=id,
            actor=actor,
            action=action,
            outcome=outcome,
            operation=operation,
            asset=asset,
            field=field,
        ),
    )


def check_fields(kind, fields):
    if not set(fields).issubset(FIELDS[kind]):
        raise problem(
            422,
            "invalid_fields",
            "Secret fields must match the selected credential type.",
        )


def edit(db, id, actor, update):
    current = credential(db, id, lock=True)
    mutable(current, update.version)
    active(current)
    db.execute(
        text("""
        UPDATE credentials SET name=:name, username=:username, service=:service, description=:description,
            expires_at=:expires_at, version=version+1, updated_at=now() WHERE id=:id
    """),
        Metadata.model_validate(update.model_dump(exclude={"version"})).model_dump()
        | {"id": id},
    )
    event(db, id, actor, "edited")
    return credential(db, id)


def archive(db, id, actor, version, archived):
    current = credential(db, id, lock=True)
    mutable(current, version)
    if bool(current.archived_at) != archived:
        value = "now()" if archived else "NULL"
        db.execute(
            text(f"""
            UPDATE credentials SET archived_at={value}, version=version+1, updated_at=now() WHERE id=:id
        """),
            {"id": id},
        )
        event(db, id, actor, "archived" if archived else "restored")
    return credential(db, id)


def attach(db, id, asset, actor, linked):
    values = {"id": id, "asset": asset}
    if linked:
        if not db.execute(
            text("SELECT EXISTS (SELECT FROM assets WHERE id=:asset)"), values
        ).scalar_one():
            raise problem(404, "asset_missing", "Asset not found.")
        result = db.execute(
            text("""
            INSERT INTO credential_assets (credential_id, asset_id) VALUES (:id, :asset)
            ON CONFLICT DO NOTHING
        """),
            values,
        )
    else:
        result = db.execute(
            text(
                "DELETE FROM credential_assets WHERE credential_id=:id AND asset_id=:asset"
            ),
            values,
        )
    if result.rowcount:
        event(db, id, actor, "linked" if linked else "unlinked", asset=asset)
    return bool(result.rowcount)


def operation(db, id, operation_id):
    result = (
        db.execute(
            text("SELECT * FROM credential_operations WHERE id=:operation"),
            {"operation": operation_id},
        )
        .mappings()
        .one_or_none()
    )
    if result is not None and result["credential_id"] != id:
        raise problem(
            409,
            "invalid_operation",
            "This operation belongs to a different credential.",
        )
    return result


def start_create(db, actor, payload):
    id = payload.operation_id
    check_fields(payload.credential_type, payload.values)
    existing = db.execute(
        text("SELECT id FROM credentials WHERE id=:id"), {"id": id}
    ).scalar_one_or_none()
    if existing:
        current = credential(db, id, lock=True)
        old = operation(db, id, id)
        if old is None or current.credential_type != payload.credential_type:
            raise problem(
                409, "invalid_operation", "This operation has already been used."
            )
        return
    # Use the opaque operation UUID as the new credential's vault reference.
    db.execute(
        text("""
        INSERT INTO credentials(id, name, credential_type, username, service, description, fields, expires_at)
        VALUES (:id, :name, :credential_type, :username, :service, :description, :fields, :expires_at)
        ON CONFLICT (id) DO NOTHING
    """),
        payload.model_dump(exclude={"asset_id", "values", "operation_id"})
        | {"id": id, "fields": sorted(payload.values)},
    )
    current = credential(db, id, lock=True)
    if current.credential_type != payload.credential_type:
        raise problem(409, "invalid_operation", "This operation has already been used.")
    if operation(db, id, id) is None:
        stage(db, current, actor, id, payload.values)
        if payload.asset_id:
            attach(db, id, payload.asset_id, actor, True)


def stage(db, current, actor, operation_id, values):
    check_fields(current.credential_type, values)
    db.execute(
        text("""
        INSERT INTO credential_operations(id, credential_id, actor_id, expected_version, fields)
        VALUES (:operation, :id, :actor, :expected, :fields)
    """),
        {
            "operation": operation_id,
            "id": current.id,
            "actor": actor,
            "expected": current.secret_version,
            "fields": sorted(values),
        },
    )


def start_replace(db, id, actor, payload):
    current = credential(db, id, lock=True)
    existing = operation(db, id, payload.operation_id)
    if existing is None:
        mutable(current, payload.version)
        active(current)
        stage(db, current, actor, payload.operation_id, payload.values)


def finish(db: Connection, vault: Vault, id: UUID, operation_id: UUID, values=None):
    current = credential(db, id, lock=True)
    job = operation(db, id, operation_id)
    if job is None:
        raise problem(404, "operation_missing", "Pending operation not found.")
    if job["completed_at"] is not None:
        return current
    active(current)
    expected = job["expected_version"]
    fields = sorted(set(current.fields) | set(job["fields"]))
    try:
        latest = vault.version(id)
        if latest == expected and values is not None:
            if sorted(values) != job["fields"]:
                raise problem(
                    422,
                    "different_fields",
                    "Re-enter the original set of pending secret fields.",
                )
            previous = vault.read(id, expected)["values"] if expected else {}
            combined = previous | {
                key: value.get_secret_value() for key, value in values.items()
            }
            if sum(len(value.encode("utf-8")) for value in combined.values()) > 16_384:
                raise problem(
                    422, "secret_size", "Stored secret fields may total at most 16 KiB."
                )
            vault.put(id, expected, operation_id, combined)
            latest = vault.version(id)
        if latest == expected:
            raise problem(
                409,
                "pending_input",
                "No vault write is visible. Re-enter the pending secret values to resume.",
            )
        if latest != expected + 1:
            raise problem(
                409,
                "vault_mismatch",
                "The vault version differs from this operation. Check the recovery checkpoint.",
            )
        verified = vault.read(id, latest)
        if (
            verified.get("operation") != str(operation_id)
            or sorted(verified["values"]) != fields
        ):
            raise problem(
                409,
                "vault_mismatch",
                "The vault record differs from this operation. Check the recovery checkpoint.",
            )
    except VaultError:
        raise problem(
            503,
            "pending_write",
            "The secret operation is pending. Reconcile it before retrying with the same form.",
        ) from None
    db.execute(
        text("""
        UPDATE credentials SET fields=:fields, secret_version=:secret_version,
            version=version + CASE WHEN secret_version=0 THEN 0 ELSE 1 END, updated_at=now()
        WHERE id=:id
    """),
        {"id": id, "fields": fields, "secret_version": latest},
    )
    db.execute(
        text("UPDATE credential_operations SET completed_at=now() WHERE id=:id"),
        {"id": operation_id},
    )
    event(
        db,
        id,
        job["actor_id"],
        "replaced" if expected else "created",
        operation=operation_id,
    )
    if values is None:
        event(db, id, job["actor_id"], "reconciled", operation=operation_id)
    return credential(db, id)
