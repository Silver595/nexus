from hashlib import sha256

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from sqlalchemy import text

from app.assets import store as inventory
from app.people import store
from app.people.models import Allocation, BulkRow

JOINS = """
    FROM allocations al JOIN assets a ON a.id = al.asset_id
    JOIN people p ON p.id = al.person_id
    LEFT JOIN departments d ON d.id = p.department_id
"""
FIELDS = """
    al.id, al.asset_id, a.asset_code, a.name AS asset_name, a.version AS asset_version,
    a.condition AS asset_condition,
    al.person_id, p.person_code, p.full_name AS person_name, d.name AS department,
    al.assigned_at, al.assigned_at_precision, al.observed_at, al.source_provenance,
    al.expected_return_at, al.returned_at, al.assignment_condition,
    al.return_condition, al.assigned_by, al.returned_by, al.assignment_notes,
    al.return_notes, al.disposition, al.version
"""


def history_filter(query):
    predicates = [
        {
            "current": "al.returned_at IS NULL",
            "history": "true",
            "returned": "al.disposition = 'returned'",
            "department": "al.returned_at IS NULL",
            "expected": "al.returned_at IS NULL AND al.expected_return_at >= CURRENT_DATE",
            "overdue": "al.returned_at IS NULL AND al.expected_return_at < CURRENT_DATE",
        }[query.view]
    ]
    filters = {
        "asset_id": "al.asset_id",
        "person_id": "al.person_id",
        "department_id": "p.department_id",
    }
    params = query.model_dump()
    for field, column in filters.items():
        if params[field] is not None:
            predicates.append(f"{column} = :{field}")
    if query.q:
        params["pattern"] = store.search_pattern(query.q)
        predicates.append(
            "(a.asset_code ILIKE :pattern OR a.name ILIKE :pattern OR p.full_name ILIKE :pattern)"
        )
    order = {
        "department": "lower(d.name) NULLS LAST, lower(p.full_name), al.assigned_at DESC NULLS LAST, al.id DESC",
        "expected": "al.expected_return_at, al.id",
        "overdue": "al.expected_return_at, al.id",
    }.get(query.view, "al.assigned_at DESC NULLS LAST, al.id DESC")
    return " AND ".join(predicates), order, params


def list_allocations(connection, query):
    where, order, params = history_filter(query)
    allocation_table = "FROM allocations al"
    paging = "LIMIT :limit OFFSET :offset"
    if query.department_id or query.q or query.view == "department":
        select = f"SELECT {FIELDS} {JOINS} WHERE {where} ORDER BY {order} {paging}"
        count_from = JOINS
    else:
        # Bound the allocation page before joining display fields.
        joined_page = JOINS.replace(
            allocation_table,
            f"FROM (SELECT al.* {allocation_table} WHERE {where} ORDER BY {order} {paging}) al",
        )
        select = f"SELECT {FIELDS} {joined_page} ORDER BY {order}"
        count_from = allocation_table
    return store.paginate(
        connection,
        Allocation,
        query,
        select,
        f"SELECT count(*) {count_from} WHERE {where}",
        params,
    )


def eligibility(connection, payload, selection, *, lock):
    asset = inventory._asset_row(connection, selection.asset_id, lock=lock)
    inventory._require_version(asset, selection.version)
    if asset["tracking_mode"] == "quantity":
        raise inventory.problem(
            422,
            "individual_asset_required",
            "Use a stock movement for quantity records.",
        )
    if asset["archived_at"]:
        raise inventory.problem(
            409, "asset_archived", "Restore this asset before allocating it."
        )
    current = (
        connection.execute(
            text("""
        SELECT id, version, person_id, assigned_at FROM allocations
        WHERE asset_id = :id AND returned_at IS NULL
    """),
            {"id": selection.asset_id},
        )
        .mappings()
        .one_or_none()
    )

    if payload.action == "assign":
        if current:
            raise inventory.problem(
                409, "already_allocated", "This asset is already assigned."
            )
        if asset["status"] not in ("available", "in_use") or asset["condition"] in (
            "damaged",
            "non_functional",
        ):
            raise inventory.problem(
                409,
                "asset_ineligible",
                "Assign an available or unassigned in-use asset in usable condition.",
            )
    else:
        if not current:
            raise inventory.problem(
                409, "allocation_closed", "This asset has no active allocation."
            )
        store.check_version(current, selection.allocation_version, "allocation")
        if (
            current["assigned_at"] is not None
            and payload.date is not None
            and payload.date < current["assigned_at"]
        ):
            raise inventory.problem(
                422,
                "invalid_allocation_date",
                "The date cannot precede the assignment.",
            )
        if (
            payload.action == "return"
            and payload.person_id
            and payload.person_id != current["person_id"]
        ):
            raise inventory.problem(
                409, "holder_changed", "The asset is assigned to a different person."
            )
        if payload.action == "transfer" and current["person_id"] == payload.person_id:
            raise inventory.problem(409, "same_holder", "Select a different recipient.")

    condition = payload.condition or asset["condition"]
    if condition in ("damaged", "non_functional") and (
        payload.action != "return" or payload.resulting_status != "maintenance"
    ):
        raise inventory.problem(
            422,
            "return_condition",
            "Return damaged or non-functional assets to maintenance.",
        )
    if payload.action in ("assign", "transfer"):
        person = store.person_row(connection, payload.person_id, lock=lock)
        if person["status"] != "active" or person["archived_at"]:
            raise inventory.problem(
                409, "person_ineligible", "Select an active person."
            )
    return asset, current, condition


def move(connection, actor, payload, selection, *, result=True, import_id=None):
    asset, current, condition = eligibility(connection, payload, selection, lock=True)
    if current is not None:
        connection.execute(
            text("""
            UPDATE allocations SET returned_at = :date, return_condition = :condition,
                returned_by = :actor, return_notes = :notes, disposition = :disposition,
                version = version + 1, updated_at = now()
            WHERE id = :id
        """),
            {
                "id": current["id"],
                "date": payload.date,
                "condition": condition,
                "actor": actor,
                "notes": payload.notes,
                "disposition": "returned"
                if payload.action == "return"
                else "transferred",
            },
        )
    status = payload.resulting_status if payload.action == "return" else "in_use"
    connection.execute(
        text("""
        UPDATE assets SET status = :status, condition = :condition,
            version = version + 1, updated_at = now() WHERE id = :id
    """),
        {"id": asset["id"], "status": status, "condition": condition},
    )
    if payload.action == "return":
        allocation_id = current["id"]
    else:
        allocation_id = connection.execute(
            text("""
            INSERT INTO allocations (asset_id, person_id, assigned_at, assigned_at_precision,
                observed_at, source_provenance, expected_return_at,
                assignment_condition, assigned_by, assignment_notes)
            VALUES (:asset, :person, :date, :date_precision, :observed_at, :source_provenance,
                :expected, :condition, :actor, :notes)
            RETURNING id
        """),
            {
                "asset": asset["id"],
                "person": payload.person_id,
                "date": payload.date,
                "date_precision": payload.date_precision,
                "observed_at": payload.observed_at,
                "source_provenance": payload.source_provenance,
                "expected": payload.expected_return_at,
                "condition": condition,
                "actor": actor,
                "notes": payload.notes,
            },
        ).scalar_one()
    changed = ["allocation"]
    if asset["status"] != status:
        changed.append("status")
    if asset["condition"] != condition:
        changed.append("condition")
    action = {"assign": "assigned", "return": "returned", "transfer": "transferred"}[
        payload.action
    ]
    inventory._record(
        connection, asset["id"], actor, action, asset["version"] + 1, changed, import_id
    )
    if result:
        row = (
            connection.execute(
                text(f"SELECT {FIELDS} {JOINS} WHERE al.id = :id"),
                {"id": allocation_id},
            )
            .mappings()
            .one()
        )
        return Allocation.model_validate(row)
    return None


def bulk_failure(selection, error):
    return BulkRow(
        asset_id=selection.asset_id,
        status="failed",
        **{field: error.detail[field] for field in ("code", "message")},
    )


def preview(connection, payload):
    results = []
    for selection in payload.assets:
        try:
            eligibility(connection, payload, selection, lock=False)
        except HTTPException as error:
            results.append(bulk_failure(selection, error))
        else:
            results.append(BulkRow(asset_id=selection.asset_id, status="ready"))
    return results


def execute(connection, actor, payload):
    fingerprint = sha256(
        payload.model_dump_json(exclude={"request_id"}).encode()
    ).hexdigest()
    params = {"id": payload.request_id, "actor": actor, "fingerprint": fingerprint}
    connection.execute(
        text(
            "SELECT pg_advisory_xact_lock(hashtextextended(CAST(:id AS text), 41052))"
        ),
        params,
    )
    existing = (
        connection.execute(
            text(
                "SELECT actor_id, fingerprint, result FROM allocation_batches WHERE id = :id"
            ),
            params,
        )
        .mappings()
        .one_or_none()
    )
    if existing:
        if existing["actor_id"] != actor or existing["fingerprint"] != fingerprint:
            raise inventory.problem(
                409, "batch_reused", "Start a new preview before changing this request."
            )
        return [BulkRow.model_validate(row) for row in existing["result"]]

    selected = [
        item for item in payload.assets if item.asset_id not in payload.skip_assets
    ]
    # Pre-lock assets in a consistent order, before acquiring a holder lock.
    if selected:
        connection.execute(
            text("""
            SELECT id FROM assets WHERE id = ANY(:ids) ORDER BY id FOR UPDATE
        """),
            {"ids": [item.asset_id for item in selected]},
        ).all()
    outcomes = {}
    if payload.mode == "strict":
        for selection in selected:
            eligibility(connection, payload, selection, lock=True)
    for selection in payload.assets:
        if selection.asset_id in payload.skip_assets:
            row = BulkRow(asset_id=selection.asset_id, status="skipped")
        else:
            try:
                with connection.begin_nested():
                    move(connection, actor, payload, selection, result=False)
            except HTTPException as error:
                if payload.mode == "strict":
                    raise
                row = bulk_failure(selection, error)
            else:
                row = BulkRow(asset_id=selection.asset_id, status="applied")
        outcomes[selection.asset_id] = row
    result = list(outcomes.values())
    connection.execute(
        text("""
        INSERT INTO allocation_batches (id, actor_id, fingerprint, result)
        VALUES (:id, :actor, :fingerprint, :result)
    """),
        {**params, "result": Jsonb([row.model_dump(mode="json") for row in result])},
    )
    return result
