from collections import Counter
from itertools import batched
from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from app.assets import store as assets
from app.assets.api import CONFLICTS
from app.assets.models import AssetCreate, AssetPatch, Page
from app.people import spreadsheets as people_import
from app.people import store as people
from app.people.models import PersonInput, PersonPatch
from app.spreadsheets.models import Confirm, ImportJob, ImportRow, Preview

JOB = "target, id, filename, checksum, sheets, configuration, preview_token, status, counts, created_at, completed_at, expires_at"
ROW = "source_row, category, asset_code, asset_id, version, changes, before, field, reason"
LOCK_UPLOAD = 348459101
LOCK_EXECUTE = 348459102


def expire(connection):
    connection.execute(
        text("""
        WITH expired AS (
            UPDATE asset_imports SET status = 'expired', source = NULL, preview_token = NULL
            WHERE id IN (
                SELECT id FROM asset_imports WHERE status IN ('draft', 'ready')
                  AND expires_at <= now() FOR UPDATE SKIP LOCKED
            ) RETURNING id
        )
        DELETE FROM asset_import_rows WHERE import_id IN (SELECT id FROM expired)
    """)
    )


def create_job(connection, actor, source, filename, checksum, sheets, target="assets"):
    connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK_UPLOAD})
    expire(connection)
    existing = (
        connection.execute(
            text(f"""
        SELECT {JOB} FROM asset_imports
        WHERE administrator_id=:actor AND checksum=:checksum AND filename=:filename AND target=:target
          AND status IN ('draft','ready')
        ORDER BY created_at DESC LIMIT 1
    """),
            {
                "actor": actor,
                "checksum": checksum,
                "filename": filename,
                "target": target,
            },
        )
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        return ImportJob.model_validate(existing)
    count = connection.execute(
        text("""
        SELECT count(*) FROM asset_imports WHERE administrator_id=:actor AND status IN ('draft','ready')
    """),
        {"actor": actor},
    ).scalar_one()
    if count >= 4:
        raise assets.problem(
            409,
            "too_many_imports",
            "Finish or discard an open import before uploading another.",
        )
    item = (
        connection.execute(
            text(f"""
        INSERT INTO asset_imports(administrator_id, filename, checksum, source, sheets, target)
        VALUES (:actor, :filename, :checksum, :source, :sheets, :target) RETURNING {JOB}
    """),
            {
                "actor": actor,
                "filename": filename,
                "checksum": checksum,
                "source": source,
                "sheets": Jsonb(sheets),
                "target": target,
            },
        )
        .mappings()
        .one()
    )
    return ImportJob.model_validate(item)


def job_row(connection, actor, id, *, source=False, lock=False):
    artifact = ", source" if source else ""
    locking = " FOR UPDATE" if lock else ""
    row = (
        connection.execute(
            text(f"""
        SELECT {JOB}{artifact}, expires_at <= now() AS past_expiry FROM asset_imports
        WHERE id=:id AND administrator_id=:actor{locking}
    """),
            {"id": id, "actor": actor},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise assets.problem(404, "import_not_found", "Import not found.")
    return row


def summary(row):
    values = {field: row[field] for field in ImportJob.model_fields}
    if row["past_expiry"] and row["status"] in {"draft", "ready"}:
        values.update(status="expired", preview_token=None)
    return ImportJob.model_validate(values)


def check_draft(row):
    if row["status"] not in {"draft", "ready"} or row["past_expiry"]:
        raise assets.problem(
            409,
            "import_closed",
            "This import is complete or its source has expired. Upload a new file.",
        )


def history(connection, actor, query):
    data = {"actor": actor, **query.model_dump()}
    total = connection.execute(
        text(
            "SELECT count(*) FROM asset_imports WHERE administrator_id=:actor AND target=:target"
        ),
        data,
    ).scalar_one()
    items = connection.execute(
        text(f"""
        SELECT {JOB}, expires_at <= now() AS past_expiry FROM asset_imports WHERE administrator_id=:actor AND target=:target
        ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset
    """),
        data,
    ).mappings()
    return Page[ImportJob](
        items=[summary(row) for row in items],
        total=total,
        limit=query.limit,
        offset=query.offset,
    )


def preview_rows(connection, job, query, category):
    if job.status == "expired":
        return Page[ImportRow](items=[], total=0, **query.model_dump())
    where = "import_id=:id" + (" AND category=:category" if category else "")
    data = {"id": job.id, "category": category, **query.model_dump()}
    total = connection.execute(
        text(f"SELECT count(*) FROM asset_import_rows WHERE {where}"), data
    ).scalar_one()
    items = connection.execute(
        text(f"""
        SELECT {ROW} FROM asset_import_rows WHERE {where}
        ORDER BY source_row LIMIT :limit OFFSET :offset
    """),
        data,
    ).mappings()
    rows = [ImportRow.model_validate(row) for row in items]
    if job.target == "people":
        people_import.label_preview_references(connection, rows)
    return Page[ImportRow](
        items=rows,
        total=total,
        **query.model_dump(),
    )


def update_preview(connection, id, definition: Preview, rows: list[ImportRow]):
    connection.execute(
        text("DELETE FROM asset_import_rows WHERE import_id=:id"), {"id": id}
    )
    for batch in batched(rows, 400):
        connection.execute(
            text(f"""
            INSERT INTO asset_import_rows (import_id, {ROW})
            SELECT :id, {ROW} FROM jsonb_to_recordset(:rows) AS r(
                source_row integer, category text, asset_code text, asset_id uuid, version integer,
                changes jsonb, before jsonb, field text, reason text
            )
        """),
            {"id": id, "rows": Jsonb([row.model_dump(mode="json") for row in batch])},
        )
    counts = dict(Counter(row.category for row in rows))
    counts["total"] = len(rows)
    job = (
        connection.execute(
            text(f"""
        UPDATE asset_imports SET configuration=:configuration, preview_token=:token, status='ready', counts=:counts
        WHERE id=:id RETURNING {JOB}
    """),
            {
                "configuration": Jsonb(definition.model_dump(mode="json")),
                "token": uuid4(),
                "counts": Jsonb(counts),
                "id": id,
            },
        )
        .mappings()
        .one()
    )
    return ImportJob.model_validate(job)


def discard(connection, row):
    check_draft(row)
    connection.execute(
        text("DELETE FROM asset_import_rows WHERE import_id=:id"), {"id": row["id"]}
    )
    return ImportJob.model_validate(
        connection.execute(
            text(f"""
        UPDATE asset_imports SET source=NULL, status='expired', preview_token=NULL
        WHERE id=:id RETURNING {JOB}
    """),
            {"id": row["id"]},
        )
        .mappings()
        .one()
    )


def verify_versions(connection, rows, approve_updates, target):
    table = "people" if target == "people" else "assets"
    expected = {
        row["asset_id"]: row["version"]
        for row in rows
        if row["category"] == "unchanged"
        or row["category"] == "update"
        and approve_updates
    }
    if not expected:
        return
    found = (
        connection.execute(
            text(f"""
        SELECT id, version FROM {table} WHERE id = ANY(:ids) AND archived_at IS NULL ORDER BY id FOR UPDATE
    """),
            {"ids": list(expected)},
        )
        .tuples()
        .all()
    )
    if dict(found) != expected:
        raise assets.problem(
            409,
            "stale_preview",
            "Inventory changed. Validate this import again before applying.",
        )


def conflict_message(error):
    if isinstance(error, IntegrityError):
        name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
        if name in CONFLICTS:
            return CONFLICTS[name][1]
        if name in {"assets_category_id_fkey", "identifier_imei_checksum"}:
            return (
                "The category or identifier no longer satisfies inventory validation."
            )
        raise error
    if isinstance(error, HTTPException) and error.status_code in {404, 409, 422}:
        return (
            error.detail["message"]
            if isinstance(error.detail, dict)
            else str(error.detail)
        )
    raise error


def execute(connection: Connection, actor: UUID, id: UUID, confirm: Confirm):
    locked = connection.execute(
        text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LOCK_EXECUTE}
    ).scalar_one()
    if not locked:
        raise assets.problem(
            409,
            "import_running",
            "An import is applying. Open its results before retrying.",
        )
    connection.execute(text("SET LOCAL transaction_timeout = '90s'"))
    connection.execute(text("SET LOCAL lock_timeout = '2s'"))
    connection.execute(text("SET LOCAL statement_timeout = '15s'"))
    job = job_row(connection, actor, id, lock=True)
    if job["preview_token"] != confirm.preview_token:
        raise assets.problem(
            409, "stale_preview", "Validate this import again before applying."
        )
    if job["status"] == "complete":
        return summary(job)
    check_draft(job)
    counts = job["counts"]
    if confirm.mode == "strict" and (
        counts.get("invalid")
        or counts.get("conflict")
        or counts.get("update")
        and not confirm.approve_updates
    ):
        raise assets.problem(
            409,
            "unresolved_rows",
            "Resolve or skip rejected rows and approve updates before applying a strict import.",
        )
    rows = (
        connection.execute(
            text(f"""
        SELECT {ROW} FROM asset_import_rows WHERE import_id=:id ORDER BY source_row
    """),
            {"id": id},
        )
        .mappings()
        .all()
    )
    verify_versions(connection, rows, confirm.approve_updates, job["target"])
    final = Counter(total=len(rows))
    failures = []

    def failed(row, error):
        message = conflict_message(error)
        if confirm.mode == "strict":
            raise assets.problem(
                409,
                "stale_preview",
                "Inventory changed or a row failed validation. No rows were applied. Validate again.",
            ) from None
        final["failed"] += 1
        failures.append(
            {
                "number": row["source_row"],
                "status": "conflict",
                "reason": message,
                "id": id,
            }
        )

    people_job = job["target"] == "people"
    schema = PersonInput if people_job else AssetCreate

    def create_batch(payloads):
        if people_job:
            people_import.create_import_people(connection, payloads)
        else:
            assets.create_import_assets(connection, payloads, actor, id)

    new = [row for row in rows if row["category"] == "new"]
    for batch in batched(new, 250):
        payloads = [schema.model_validate(row["changes"]) for row in batch]
        try:
            with connection.begin_nested():
                create_batch(payloads)
            final["created"] += len(batch)
        except (IntegrityError, HTTPException) as error:
            if confirm.mode == "strict":
                failed(batch[0], error)
            for row, payload in zip(batch, payloads, strict=True):
                try:
                    with connection.begin_nested():
                        create_batch([payload])
                    final["created"] += 1
                except (IntegrityError, HTTPException) as row_error:
                    failed(row, row_error)

    for row in rows:
        category = row["category"]
        if category == "update" and confirm.approve_updates:
            try:
                with connection.begin_nested():
                    changes = row["changes"] | {"version": row["version"]}
                    if people_job:
                        people.save_person(
                            connection,
                            PersonPatch.model_validate(changes),
                            row["asset_id"],
                            result=False,
                        )
                    else:
                        assets.edit_asset(
                            connection,
                            row["asset_id"],
                            AssetPatch.model_validate(changes),
                            actor,
                            import_id=id,
                        )
                final["updated"] += 1
            except (IntegrityError, HTTPException) as error:
                failed(row, error)
        elif category == "update":
            final["skipped"] += 1
            failures.append(
                {
                    "number": row["source_row"],
                    "status": "skipped",
                    "reason": "Existing record update was not approved.",
                    "id": id,
                }
            )
        elif category in {"invalid", "conflict"}:
            final["failed"] += 1
        elif category in {"unchanged", "skipped"}:
            final[category] += 1

    if failures:
        connection.execute(
            text("""
            UPDATE asset_import_rows SET category=:status, field=:field, reason=:reason
            WHERE import_id=:id AND source_row=:number
        """),
            [dict(row, field="person" if people_job else "asset") for row in failures],
        )
    connection.execute(
        text("""
        UPDATE asset_import_rows SET changes=NULL, before=NULL, version=NULL
        WHERE import_id=:id AND (changes IS NOT NULL OR before IS NOT NULL OR version IS NOT NULL)
    """),
        {"id": id},
    )
    configuration = job["configuration"] | {
        "execution": confirm.mode,
        "approve_updates": confirm.approve_updates,
    }
    # Only retain the effective mapping, settings and final row outcomes after applying.
    configuration.pop("match_codes", None)
    configuration.pop("skip_rows", None)
    result = (
        connection.execute(
            text(f"""
        UPDATE asset_imports SET source=NULL, status='complete', configuration=:configuration,
          completed_at=now(), counts=:counts WHERE id=:id RETURNING {JOB}
    """),
            {
                "id": id,
                "counts": Jsonb(dict(final)),
                "configuration": Jsonb(configuration),
            },
        )
        .mappings()
        .one()
    )
    return ImportJob.model_validate(result)
