import hashlib
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator
from sqlalchemy import text

from app.assets import store
from app.assets.definitions import SENSITIVE_TEXT
from app.assets.models import Input, Page, VersionNumber

MovementKind = Literal["addition", "withdrawal", "adjustment", "transfer"]
MOVEMENT_COLUMNS = "id, actor_id, asset_id, location_id, destination_id, destination_location_id, kind, delta, balance, destination_balance, reason, occurred_at"


class MovementRequest(Input):
    operation_id: UUID
    version: VersionNumber
    kind: MovementKind
    amount: Annotated[int, Field(strict=True, ge=-1000000000, le=1000000000)]
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    destination_id: UUID | None = None
    destination_version: VersionNumber | None = None

    @model_validator(mode="after")
    def validate_movement(self):
        if not self.amount or (self.kind != "adjustment" and self.amount < 0):
            raise ValueError(
                "Use a positive amount for additions, withdrawals and transfers."
            )
        if self.kind == "transfer":
            if self.destination_id is None or self.destination_version is None:
                raise ValueError(
                    "Select a destination stock record and its current version."
                )
        elif self.destination_id is not None or self.destination_version is not None:
            raise ValueError("Only transfers accept a destination.")
        if SENSITIVE_TEXT.search(self.reason):
            raise ValueError("Use a plain, non-sensitive reason.")
        return self


class Movement(Input):
    id: UUID
    actor_id: UUID
    asset_id: UUID
    location_id: UUID
    destination_id: UUID | None
    destination_location_id: UUID | None
    kind: MovementKind
    delta: int
    balance: int
    destination_balance: int | None
    reason: str
    occurred_at: datetime
    location_name: str | None = None
    destination_location_name: str | None = None


class Destination(Input):
    id: UUID
    asset_code: str
    version: int
    location_name: str


def destinations(connection, asset_id, query):
    asset = store._asset_row(connection, asset_id)
    if asset["tracking_mode"] != "quantity" or asset["archived_at"]:
        raise store.problem(404, "stock_record", "Select an active quantity record.")
    pattern = (
        "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    )
    return [
        Destination.model_validate(row)
        for row in connection.execute(
            text("""
        SELECT a.id, a.asset_code, a.version, l.name AS location_name
        FROM assets a JOIN locations l ON l.id = a.stock_location_id
        WHERE a.category_id = :category_id AND lower(a.stock_key) = lower(:stock_key)
          AND a.tracking_mode = 'quantity' AND a.condition = :condition AND a.archived_at IS NULL
          AND l.archived_at IS NULL AND a.id <> :id
          AND (l.name ILIKE :pattern OR a.asset_code ILIKE :pattern)
        ORDER BY l.name, a.id LIMIT 200
    """),
            dict(asset, pattern=pattern),
        ).mappings()
    ]


def record(connection, asset_id, payload, actor, *, import_id=None):
    fingerprint = hashlib.sha256(
        f"{asset_id}:{payload.model_dump_json()}".encode()
    ).hexdigest()
    params = {"id": payload.operation_id}
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(CAST(:id AS text), 9))"),
        params,
    )
    existing = (
        connection.execute(
            text(
                f"SELECT {MOVEMENT_COLUMNS}, fingerprint FROM asset_stock_movements WHERE id = :id"
            ),
            params,
        )
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["actor_id"] != actor or existing["fingerprint"] != fingerprint:
            raise store.problem(
                409,
                "stock_operation_conflict",
                "This movement reference was already used.",
            )
        return Movement.model_validate(
            {key: value for key, value in existing.items() if key != "fingerprint"}
        )
    if payload.destination_id == asset_id:
        raise store.problem(
            422, "stock_transfer", "Select another location's stock record."
        )
    ids = [asset_id]
    if payload.destination_id:
        ids.append(payload.destination_id)
    rows = {
        row["id"]: row
        for row in connection.execute(
            text("""
            SELECT id, category_id, stock_key, stock_location_id, stock_quantity,
              tracking_mode, archived_at, version, condition FROM assets
            WHERE id = ANY(:ids) ORDER BY id FOR UPDATE
        """),
            {"ids": ids},
        ).mappings()
    }
    if len(rows) != len(ids) or any(
        row["tracking_mode"] != "quantity" or row["archived_at"]
        for row in rows.values()
    ):
        raise store.problem(422, "stock_record", "Select active quantity records.")
    source = rows[asset_id]
    store._require_version(source, payload.version)
    target = rows.get(payload.destination_id)
    if target is not None:
        store._require_version(target, payload.destination_version)
        if (
            target["category_id"],
            target["stock_key"].lower(),
            target["condition"],
        ) != (
            source["category_id"],
            source["stock_key"].lower(),
            source["condition"],
        ) or target["stock_location_id"] == source["stock_location_id"]:
            raise store.problem(
                422,
                "stock_transfer",
                "Transfer between locations with the same stock item and condition.",
            )
    delta = (
        -payload.amount
        if payload.kind in {"withdrawal", "transfer"}
        else payload.amount
    )
    receiving_location = (
        target["stock_location_id"]
        if target
        else source["stock_location_id"]
        if delta > 0
        else None
    )
    if (
        receiving_location
        and not connection.execute(
            text("""
        SELECT id FROM locations WHERE id = :id AND archived_at IS NULL FOR SHARE
    """),
            {"id": receiving_location},
        ).scalar_one_or_none()
    ):
        raise store.problem(
            422, "stock_location", "Stock can be received only at an active location."
        )
    balances = {asset_id: source["stock_quantity"] + delta}
    if target is not None:
        balances[target["id"]] = target["stock_quantity"] - delta
    if any(not 0 <= balance <= 2147483647 for balance in balances.values()):
        raise store.problem(
            409,
            "stock_balance",
            "This movement would put a balance outside the supported range.",
        )
    for id, balance in balances.items():
        version = connection.execute(
            text("""
            UPDATE assets SET stock_quantity = :balance, version = version + 1,
              updated_at = statement_timestamp() WHERE id = :id AND version = :version
            RETURNING version
        """),
            {"id": id, "balance": balance, "version": rows[id]["version"]},
        ).scalar_one()
        store._record(
            connection, id, actor, "updated", version, ["stock_quantity"], import_id
        )
    row = (
        connection.execute(
            text(f"""
        INSERT INTO asset_stock_movements (id, actor_id, asset_id, location_id, destination_id,
          destination_location_id, kind, delta, balance, destination_balance, reason, fingerprint)
        VALUES (:id, :actor, :asset, :location, :destination, :destination_location,
          :kind, :delta, :balance, :destination_balance, :reason, :fingerprint)
        RETURNING {MOVEMENT_COLUMNS}
    """),
            params
            | {
                "actor": actor,
                "asset": asset_id,
                "location": source["stock_location_id"],
                "destination": payload.destination_id,
                "destination_location": target["stock_location_id"] if target else None,
                "kind": payload.kind,
                "delta": delta,
                "balance": balances[asset_id],
                "destination_balance": balances.get(payload.destination_id),
                "reason": payload.reason,
                "fingerprint": fingerprint,
            },
        )
        .mappings()
        .one()
    )
    return Movement.model_validate(row)


def history(connection, asset_id, query):
    if store._asset_row(connection, asset_id)["tracking_mode"] != "quantity":
        raise store.problem(
            404, "stock_record", "This asset has no stock movement history."
        )
    params = {"id": asset_id, **query.model_dump()}
    where = "asset_id = :id OR destination_id = :id"
    total = connection.execute(
        text(f"SELECT count(*) FROM asset_stock_movements WHERE {where}"), params
    ).scalar_one()
    rows = connection.execute(
        text(f"""
        SELECT {MOVEMENT_COLUMNS},
          (SELECT name FROM locations WHERE id = location_id) AS location_name,
          (SELECT name FROM locations WHERE id = destination_location_id) AS destination_location_name
        FROM asset_stock_movements WHERE {where}
        ORDER BY occurred_at DESC, id DESC LIMIT :limit OFFSET :offset
    """),
        params,
    ).mappings()
    return Page[Movement](
        items=[Movement.model_validate(row) for row in rows],
        total=total,
        **query.model_dump(),
    )
