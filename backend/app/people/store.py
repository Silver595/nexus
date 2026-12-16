from sqlalchemy import Connection, text

from app.assets.models import Page
from app.assets.store import problem
from app.people.models import DirectoryQuery, Person, PersonSummary, Reference

REFERENCE_FIELDS = {
    "department_id": "departments",
    "designation_id": "designations",
    "location_id": "locations",
}
PERSON_JOINS = """
    LEFT JOIN departments d ON d.id = p.department_id
    LEFT JOIN designations t ON t.id = p.designation_id
    LEFT JOIN locations l ON l.id = p.location_id
"""
PERSON_LABELS = "d.name AS department, t.name AS designation, l.name AS location"
PERSON_SUMMARY = (
    "p.id, p.person_code, p.full_name, p.employment_type, p.status, p.version, "
    "p.department_id, p.designation_id, p.location_id, p.archived_at"
)
LOCATION_PATHS = """
    WITH RECURSIVE location_paths AS (
        SELECT id, name AS path FROM locations WHERE parent_id IS NULL
        UNION ALL
        SELECT l.id, p.path || ' / ' || l.name
        FROM locations l JOIN location_paths p ON p.id = l.parent_id
    )
"""
DIRECTORY_SEARCH = (
    "p.full_name || chr(31) || p.person_code || chr(31) || coalesce(p.email, '')"
)


def search_pattern(value):
    return (
        "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    )


def archive_filter(state, alias):
    return {
        "active": f"{alias}.archived_at IS NULL",
        "archived": f"{alias}.archived_at IS NOT NULL",
        "all": "true",
    }[state]


def paginate(connection, schema, query, select, count, params):
    total = connection.execute(text(count), params).scalar_one()
    rows = connection.execute(text(select), params).mappings()
    return Page[schema](
        items=[schema.model_validate(row) for row in rows],
        total=total,
        limit=query.limit,
        offset=query.offset,
    )


def reference_query(kind):
    if kind == "locations":
        return (
            LOCATION_PATHS,
            "locations r JOIN location_paths path ON path.id = r.id",
            "path.path",
        )
    return "", f"{kind} r", "NULL::uuid AS parent_id, r.name AS path"


def references(connection, kind, query):
    cte, source, extra = reference_query(kind)
    where = archive_filter(query.archived, "r")
    params = query.model_dump()
    if query.q:
        match = "path.path" if kind == "locations" else "r.name"
        where += f" AND {match} ILIKE :pattern"
        params["pattern"] = search_pattern(query.q)
    order = "path.path" if kind == "locations" else "r.name"
    return paginate(
        connection,
        Reference,
        query,
        f"{cte} SELECT r.*, {extra} FROM {source} WHERE {where} ORDER BY lower({order}), r.id LIMIT :limit OFFSET :offset",
        f"{cte} SELECT count(*) FROM {source} WHERE {where}",
        params,
    )


def save_reference(connection, kind, payload, id=None):
    values = payload.model_dump(exclude={"archived", "version"})
    if kind == "locations":
        connection.execute(text("SELECT pg_advisory_xact_lock(194052410, 1)"))
        if "/" in payload.name:
            raise problem(422, "location_name", "Use a location name without slashes.")
    elif payload.parent_id:
        raise problem(422, "reference_parent", "Only locations can have a parent.")
    else:
        values.pop("parent_id")

    before = None
    if id is not None:
        before = (
            connection.execute(
                text(f"SELECT * FROM {kind} WHERE id = :id FOR UPDATE"), {"id": id}
            )
            .mappings()
            .one_or_none()
        )
        if before is None:
            raise problem(404, "reference_not_found", "Reference record not found.")
        check_version(before, payload.version, "reference record")
    if kind == "locations" and payload.parent_id:
        parent = (
            connection.execute(
                text("""
                WITH RECURSIVE ancestors AS (
                    SELECT id, parent_id, archived_at FROM locations WHERE id = :parent
                    UNION ALL
                    SELECT l.id, l.parent_id, l.archived_at FROM locations l
                    JOIN ancestors a ON a.parent_id = l.id
                )
                SELECT count(*) AS depth, coalesce(bool_or(id = CAST(:id AS uuid)), false) AS cycle,
                    count(*) FILTER (WHERE id = :parent AND archived_at IS NULL) AS active
                FROM ancestors
            """),
                {"id": id, "parent": payload.parent_id},
            )
            .mappings()
            .one()
        )
        changed_parent = before is None or before["parent_id"] != payload.parent_id
        if not parent["depth"] or (changed_parent and not parent["active"]):
            raise problem(422, "invalid_parent", "Select an active parent location.")
        if parent["cycle"] or payload.parent_id == id:
            raise problem(
                409, "location_cycle", "A location cannot be its own ancestor."
            )
    if before is None:
        fields = ", ".join(values)
        binds = ", ".join(":" + field for field in values)
        id = connection.execute(
            text(f"INSERT INTO {kind} ({fields}) VALUES ({binds}) RETURNING id"), values
        ).scalar_one()
    else:
        assignments = ", ".join(f"{field} = :{field}" for field in values)
        connection.execute(
            text(f"""
                UPDATE {kind} SET {assignments}, version = version + 1,
                    archived_at = CASE WHEN :archived THEN coalesce(archived_at, now()) ELSE NULL END
                WHERE id = :id
            """),
            {**values, "id": id, "archived": payload.archived},
        )
    cte, source, extra = reference_query(kind)
    projection = "r.*, path.path" if kind == "locations" else f"r.*, {extra}"
    row = (
        connection.execute(
            text(f"{cte} SELECT {projection} FROM {source} WHERE r.id = :id"),
            {"id": id},
        )
        .mappings()
        .one()
    )
    return Reference.model_validate(row)


def check_version(row, version, label):
    if row["version"] != version:
        raise problem(
            409,
            "stale_version",
            f"This {label} has changed. Reload it before retrying.",
            current_version=row["version"],
        )


def directory_filter(query: DirectoryQuery):
    params = query.model_dump()
    conditions = [archive_filter(query.archived, "p")]
    for field in ("status", "employment_type", *REFERENCE_FIELDS):
        if params[field] is not None:
            conditions.append(f"p.{field} = :{field}")
    if query.q:
        params["pattern"] = search_pattern(query.q.strip())
        conditions.append(
            f"({DIRECTORY_SEARCH}) ILIKE :pattern AND "
            "(p.full_name ILIKE :pattern OR p.person_code ILIKE :pattern OR p.email ILIKE :pattern)"
        )
    sort = {
        "full_name": "lower(p.full_name)",
        "person_code": "lower(p.person_code)",
        "updated_at": "p.updated_at",
    }[query.sort_by]
    direction = "ASC" if query.sort_dir == "asc" else "DESC"
    return " AND ".join(conditions), f"{sort} {direction}, p.id {direction}", params


def directory(connection, query):
    where, order, params = directory_filter(query)
    return paginate(
        connection,
        PersonSummary,
        query,
        f"SELECT {PERSON_SUMMARY}, {PERSON_LABELS} FROM people p {PERSON_JOINS} "
        f"WHERE {where} ORDER BY {order} LIMIT :limit OFFSET :offset",
        f"SELECT count(*) FROM people p WHERE {where}",
        params,
    )


def person_row(connection, id, *, lock=False):
    sql = "SELECT * FROM people WHERE id = :id" + (" FOR UPDATE" if lock else "")
    row = connection.execute(text(sql), {"id": id}).mappings().one_or_none()
    if row is None:
        raise problem(404, "person_not_found", "Person not found.")
    return row


def person(connection, id):
    row = (
        connection.execute(
            text(
                f"SELECT p.*, {PERSON_LABELS} FROM people p {PERSON_JOINS} WHERE p.id = :id"
            ),
            {"id": id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise problem(404, "person_not_found", "Person not found.")
    return Person.model_validate(row)


def active_holder_assets(connection, id):
    return (
        connection.execute(
            text("""
            SELECT a.asset_code FROM allocations al JOIN assets a ON a.id = al.asset_id
            WHERE al.person_id = :id AND al.returned_at IS NULL ORDER BY a.asset_code LIMIT 5
        """),
            {"id": id},
        )
        .scalars()
        .all()
    )


def require_no_assets(connection, id):
    codes = active_holder_assets(connection, id)
    if codes:
        raise problem(
            409,
            "allocated_person_state",
            "Return or transfer outstanding assets first, including "
            + ", ".join(codes)
            + ".",
        )


def save_person(connection: Connection, payload, id=None, *, result=True):
    values = payload.model_dump(exclude={"version"})
    before = None
    if id is not None:
        before = person_row(connection, id, lock=True)
        check_version(before, payload.version, "person")
        if before["archived_at"]:
            raise problem(409, "person_archived", "Restore this person before editing.")
        if payload.status == "inactive":
            require_no_assets(connection, id)
    for field, table in REFERENCE_FIELDS.items():
        if values[field] and (before is None or values[field] != before[field]):
            if not connection.execute(
                text(
                    f"SELECT 1 FROM {table} WHERE id = :id AND archived_at IS NULL FOR SHARE"
                ),
                {"id": values[field]},
            ).scalar_one_or_none():
                raise problem(
                    422, "invalid_reference", f"Select an active {table[:-1]}."
                )
    if before is None:
        fields = ", ".join(values)
        binds = ", ".join(":" + field for field in values)
        id = connection.execute(
            text(f"INSERT INTO people ({fields}) VALUES ({binds}) RETURNING id"), values
        ).scalar_one()
    else:
        assignments = ", ".join(f"{field} = :{field}" for field in values)
        connection.execute(
            text(
                f"UPDATE people SET {assignments}, version = version + 1, updated_at = now() WHERE id = :id"
            ),
            {**values, "id": id},
        )
    return person(connection, id) if result else id


def set_archived(connection, id, version, archive):
    row = person_row(connection, id, lock=True)
    check_version(row, version, "person")
    if archive == (row["archived_at"] is not None):
        raise problem(
            409, "person_archive_state", "Person archive state has already changed."
        )
    if archive:
        require_no_assets(connection, id)
    connection.execute(
        text("""
        UPDATE people SET archived_at = CASE WHEN :archive THEN now() ELSE NULL END,
            version = version + 1, updated_at = now() WHERE id = :id
    """),
        {"id": id, "archive": archive},
    )
    return person(connection, id)
