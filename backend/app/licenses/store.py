from psycopg.types.json import Jsonb
from sqlalchemy import text

from app.assets.models import Page
from app.assets.store import problem
from app.licenses.models import (
    Allocation,
    Entitlement,
    Event,
    Product,
    RelatedAllocation,
    Terms,
)
from app.people.store import paginate, search_pattern

PRODUCT_LABEL = "concat_ws(' / ', p.publisher, p.name, nullif(p.edition, ''), nullif(p.product_version, ''))"
STATUS = """CASE
    WHEN e.archived_at IS NOT NULL THEN 'archived'
    WHEN e.expires_on < current_date THEN 'expired'
    WHEN e.effective_on > current_date THEN 'upcoming'
    WHEN least(e.renewal_on, e.expires_on) <= current_date + 30 THEN 'due_soon'
    ELSE 'active' END"""
FIELDS = f"e.*, {PRODUCT_LABEL} AS product, e.quantity - e.allocated AS available, {STATUS} AS status"
JOIN = "FROM license_entitlements e JOIN software_products p ON p.id=e.product_id"
ORDER = {
    "reference": "lower(e.reference)",
    "product": "lower(p.publisher), lower(p.name), lower(p.edition), lower(p.product_version)",
    "expiry": "e.expires_on NULLS LAST",
    "renewal": "e.renewal_on NULLS LAST",
}


def record(connection, actor, action, id, details=None, *, product=False):
    column = "product_id" if product else "entitlement_id"
    connection.execute(
        text(f"""
            INSERT INTO license_events ({column}, actor_id, action, details)
            VALUES (:id, :actor, :action, :details)
        """),
        {"id": id, "actor": actor, "action": action, "details": Jsonb(details or {})},
    )


def get_row(connection, table, id, *, lock=False):
    row = (
        connection.execute(
            text(
                f"SELECT * FROM {table} WHERE id=:id" + (" FOR UPDATE" if lock else "")
            ),
            {"id": id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(
            404,
            "license_not_found",
            "The software product or entitlement was not found.",
        )
    return row


def check_version(row, version):
    if row["version"] != version:
        raise problem(
            409,
            "stale_version",
            "This record changed. Reload it before saving.",
            current_version=row["version"],
        )


def products(connection, query):
    where = {
        "all": "true",
        "active": "p.archived_at IS NULL",
        "archived": "p.archived_at IS NOT NULL",
    }[query.status]
    values = {
        "limit": query.limit,
        "offset": query.offset,
        "pattern": search_pattern(query.q.strip()),
    }
    if query.q.strip():
        where += f" AND {PRODUCT_LABEL} ILIKE :pattern"
    source = f"FROM software_products p WHERE {where}"
    return paginate(
        connection,
        Product,
        query,
        f"""SELECT p.* {source}
            ORDER BY lower(p.publisher), lower(p.name), lower(p.edition), lower(p.product_version), p.id
            LIMIT :limit OFFSET :offset""",
        f"SELECT count(*) {source}",
        values,
    )


def save_product(connection, actor, payload, id=None):
    values = payload.model_dump(exclude={"version"})
    if id is not None:
        product = get_row(connection, "software_products", id, lock=True)
        check_version(product, payload.version)
        require_active(product)
        values["id"] = id
        fields = ", ".join(f"{field}=:{field}" for field in values if field != "id")
        statement = f"UPDATE software_products SET {fields}, version=version+1 WHERE id=:id RETURNING *"
    else:
        columns = ", ".join(values)
        slots = ", ".join(f":{field}" for field in values)
        statement = (
            f"INSERT INTO software_products ({columns}) VALUES ({slots}) RETURNING *"
        )
    result = Product.model_validate(
        connection.execute(text(statement), values).mappings().one()
    )
    record(connection, actor, "edited" if id else "created", result.id, product=True)
    return result


def require_active(row):
    if row["archived_at"] is not None:
        raise problem(
            409, "license_archived", "Restore this record before making changes."
        )


def product_state(connection, actor, id, version, archive):
    product = get_row(connection, "software_products", id, lock=True)
    check_version(product, version)
    if archive == (product["archived_at"] is not None):
        raise problem(
            409, "license_archive_state", "The product already has this archive state."
        )
    if (
        archive
        and connection.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM license_entitlements WHERE product_id=:id AND archived_at IS NULL)"
            ),
            {"id": id},
        ).scalar_one()
    ):
        raise problem(
            409, "product_in_use", "Archive this product's active entitlements first."
        )
    result = (
        connection.execute(
            text("""UPDATE software_products SET version=version+1,
            archived_at=CASE WHEN :archive THEN statement_timestamp() ELSE NULL END
            WHERE id=:id RETURNING *"""),
            {"id": id, "archive": archive},
        )
        .mappings()
        .one()
    )
    record(connection, actor, "archived" if archive else "restored", id, product=True)
    return Product.model_validate(result)


def listing(query):
    predicates = []
    values = {}
    if query.status != "archived":
        predicates.append("e.archived_at IS NULL")
    if query.status != "all":
        predicates.append(f"{STATUS}=:status")
        values["status"] = query.status
    if query.q.strip():
        predicates.append(
            f"""(e.reference ILIKE :pattern OR e.vendor ILIKE :pattern OR e.product_id IN (
                SELECT p.id FROM software_products p WHERE {PRODUCT_LABEL} ILIKE :pattern
            ))"""
        )
        values["pattern"] = search_pattern(query.q.strip())
    for field in ("license_type", "allocation_model"):
        if value := getattr(query, field):
            predicates.append(f"e.{field}=:{field}")
            values[field] = value
    return (
        f"{JOIN} WHERE " + " AND ".join(predicates),
        f"{ORDER[query.sort]}, e.id",
        values,
    )


def entitlements(connection, query):
    source, order, values = listing(query)
    values |= {"limit": query.limit, "offset": query.offset}
    if query.q.strip():
        rows = (
            connection.execute(
                text(f"""SELECT {FIELDS}, count(*) OVER () AS total {source}
                ORDER BY {order} LIMIT :limit OFFSET :offset"""),
                values,
            )
            .mappings()
            .all()
        )
        total = rows[0]["total"] if rows else 0
        if not rows and query.offset:
            total = connection.execute(
                text(f"SELECT count(*) {source}"), values
            ).scalar_one()
        return Page[Entitlement](
            items=[
                Entitlement.model_validate(
                    {k: v for k, v in row.items() if k != "total"}
                )
                for row in rows
            ],
            total=total,
            limit=query.limit,
            offset=query.offset,
        )
    return paginate(
        connection,
        Entitlement,
        query,
        f"SELECT {FIELDS} {source} ORDER BY {order} LIMIT :limit OFFSET :offset",
        f"SELECT count(*) {source}",
        values,
    )


def entitlement(connection, id):
    row = (
        connection.execute(text(f"SELECT {FIELDS} {JOIN} WHERE e.id=:id"), {"id": id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "license_not_found", "Entitlement not found.")
    return Entitlement.model_validate(row)


def save_entitlement(
    connection,
    actor,
    payload,
    id=None,
    *,
    renewal=False,
):
    values = payload.model_dump(exclude={"version"})
    details = {}
    if id is not None:
        row = get_row(connection, "license_entitlements", id, lock=True)
        check_version(row, payload.version)
        require_active(row)
        if (
            "reference" in values
            and values.pop("reference").lower() != row["reference"].lower()
        ):
            raise problem(
                422,
                "fixed_license_reference",
                "The entitlement reference is reserved after creation.",
            )
        if (
            values.get("allocation_model", row["allocation_model"])
            != row["allocation_model"]
        ):
            if connection.execute(
                text(
                    "SELECT EXISTS (SELECT 1 FROM license_allocations WHERE entitlement_id=:id)"
                ),
                {"id": id},
            ).scalar_one():
                raise problem(
                    409,
                    "license_model_in_use",
                    "The assignment model is fixed once allocation history exists.",
                )
        previous = Terms.model_validate(
            {name: row[name] for name in Terms.model_fields}
        )
        current = Terms.model_validate(
            {name: values[name] for name in Terms.model_fields}
        )
        if previous != current:
            details.update(
                previous=previous.model_dump(mode="json"),
                current=current.model_dump(mode="json"),
            )
        elif renewal:
            raise problem(
                422, "unchanged_renewal", "Change the renewal terms before saving."
            )
    if "product_id" in values:
        product = get_row(
            connection, "software_products", values["product_id"], lock=True
        )
        require_active(product)
    if values.get("credential_id") and (
        id is None or values["credential_id"] != row["credential_id"]
    ):
        credential = connection.execute(
            text(
                "SELECT credential_type FROM credentials WHERE id=:id AND archived_at IS NULL FOR SHARE"
            ),
            {"id": values["credential_id"]},
        ).scalar_one_or_none()
        if credential != "license":
            raise problem(
                422,
                "invalid_license_credential",
                "Select an active software-license credential.",
            )
    if id is None:
        columns = ", ".join(values)
        slots = ", ".join(f":{field}" for field in values)
        id = connection.execute(
            text(
                f"INSERT INTO license_entitlements ({columns}) VALUES ({slots}) RETURNING id"
            ),
            values,
        ).scalar_one()
        action = "created"
    else:
        fields = ", ".join(f"{field}=:{field}" for field in values)
        connection.execute(
            text(
                f"UPDATE license_entitlements SET {fields}, version=version+1 WHERE id=:id"
            ),
            values | {"id": id},
        )
        action = "renewed" if renewal else "edited"
    record(connection, actor, action, id, details)
    return id


def entitlement_state(connection, actor, id, version, archive):
    row = get_row(connection, "license_entitlements", id, lock=True)
    check_version(row, version)
    if archive == (row["archived_at"] is not None):
        raise problem(
            409,
            "license_archive_state",
            "The entitlement already has this archive state.",
        )
    if archive and row["allocated"]:
        raise problem(
            409,
            "license_has_allocations",
            "Revoke active assignments before archiving.",
        )
    if not archive:
        require_active(
            get_row(connection, "software_products", row["product_id"], lock=True)
        )
    connection.execute(
        text("""UPDATE license_entitlements SET version=version+1,
            archived_at=CASE WHEN :archive THEN statement_timestamp() ELSE NULL END WHERE id=:id"""),
        {"id": id, "archive": archive},
    )
    record(connection, actor, "archived" if archive else "restored", id)


def change_assignment(connection, actor, id, payload, *, revoke=None, assignee=None):
    row = get_row(connection, "license_entitlements", id, lock=True)
    check_version(row, payload.version)
    require_active(row)
    details = {}
    previous = None
    if revoke:
        previous = (
            connection.execute(
                text("""UPDATE license_allocations SET revoked_at=statement_timestamp(), revoked_by=:actor
                WHERE id=:revoke AND entitlement_id=:id AND revoked_at IS NULL RETURNING person_id, asset_id"""),
                {"id": id, "revoke": revoke, "actor": actor},
            )
            .mappings()
            .one_or_none()
        )
        if previous is None:
            raise problem(404, "assignment_not_found", "Active assignment not found.")
        details["revoked_allocation_id"] = str(revoke)
    if assignee:
        status = connection.execute(
            text(f"SELECT {STATUS} FROM license_entitlements e WHERE id=:id"),
            {"id": id},
        ).scalar_one()
        if status in {"expired", "upcoming"}:
            raise problem(
                409,
                "license_unavailable",
                "Assignments require a currently effective entitlement.",
            )
        user = row["allocation_model"] == "user"
        target = "person_id" if user else "asset_id"
        if previous and assignee == previous[target]:
            raise problem(422, "same_assignee", "Choose a different assignee.")
        table, eligibility = (
            ("people", "status='active'")
            if user
            else ("assets", "tracking_mode='individual'")
        )
        available = connection.execute(
            text(
                f"SELECT id FROM {table} WHERE id=:id AND archived_at IS NULL AND {eligibility} FOR SHARE"
            ),
            {"id": assignee},
        ).scalar_one_or_none()
        if available is None:
            raise problem(
                422,
                "invalid_assignee",
                "Choose an active person or an active individual asset matching the allocation model.",
            )
        assignment = connection.execute(
            text(f"""INSERT INTO license_allocations (entitlement_id, allocation_model, {target}, assigned_by)
                VALUES (:id, :model, :assignee, :actor) RETURNING id"""),
            {
                "id": id,
                "model": row["allocation_model"],
                "assignee": assignee,
                "actor": actor,
            },
        ).scalar_one()
        details["allocation_id"] = str(assignment)
    connection.execute(
        text("UPDATE license_entitlements SET version=version+1 WHERE id=:id"),
        {"id": id},
    )
    record(
        connection,
        actor,
        "reassigned" if revoke and assignee else "revoked" if revoke else "assigned",
        id,
        details,
    )


def allocations(connection, id, query):
    entitlement(connection, id)
    source = """FROM license_allocations al LEFT JOIN people p ON p.id=al.person_id
        LEFT JOIN assets a ON a.id=al.asset_id WHERE al.entitlement_id=:id"""
    return paginate(
        connection,
        Allocation,
        query,
        f"""SELECT al.id, al.person_id, al.asset_id, al.assigned_at, al.revoked_at,
            CASE WHEN al.person_id IS NULL THEN a.asset_code || ' / ' || a.name
            ELSE p.person_code || ' / ' || p.full_name END AS assignee
            {source} ORDER BY al.revoked_at IS NOT NULL, al.assigned_at DESC, al.id DESC
            LIMIT :limit OFFSET :offset""",
        "SELECT count(*) FROM license_allocations WHERE entitlement_id=:id",
        {"id": id, "limit": query.limit, "offset": query.offset},
    )


def related_allocations(connection, query):
    predicates = [
        "al.person_id = :target" if query.person_id else "al.asset_id = :target"
    ]
    if query.status == "active":
        predicates.append("al.revoked_at IS NULL")
    where = " AND ".join(predicates)
    values = {
        "target": query.person_id or query.asset_id,
        "limit": query.limit,
        "offset": query.offset,
    }
    source = f"""FROM license_allocations al
        JOIN license_entitlements e ON e.id = al.entitlement_id
        JOIN software_products p ON p.id = e.product_id
        WHERE {where}"""
    return paginate(
        connection,
        RelatedAllocation,
        query,
        f"""SELECT al.id, al.entitlement_id, e.reference, e.product_id, {PRODUCT_LABEL} AS product,
            e.license_type, e.allocation_model, {STATUS} AS status, al.assigned_at, al.revoked_at,
            (e.credential_id IS NOT NULL) AS has_credential
            {source}
            ORDER BY al.revoked_at IS NOT NULL, al.assigned_at DESC, al.id DESC
            LIMIT :limit OFFSET :offset""",
        f"SELECT count(*) FROM license_allocations al WHERE {where}",
        values,
    )


def history(connection, id, query):
    entitlement(connection, id)
    return paginate(
        connection,
        Event,
        query,
        """SELECT e.id, u.username AS actor, e.action, e.details, e.occurred_at
            FROM license_events e JOIN auth_users u ON u.id=e.actor_id
            WHERE e.entitlement_id=:id ORDER BY e.id DESC LIMIT :limit OFFSET :offset""",
        "SELECT count(*) FROM license_events WHERE entitlement_id=:id",
        {"id": id, "limit": query.limit, "offset": query.offset},
    )
