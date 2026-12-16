# Architecture

NEXUS uses one FastAPI process, a React build, and PostgreSQL 18. In the Compose build, FastAPI serves the Vite output and the API on the same origin. For source development, Vite proxies API and health requests. Compose uses an initialization-only database administrator, a database-owning migration role, and a restricted runtime role. The first migration grants the runtime role read access to the Alembic revision table so readiness can catch a database with the wrong schema.

## Authentication

Migration 0002 adds a single administrator, sessions, authentication events, and bounded rate-limit counters. PostgreSQL enforces a unique normalized username and one administrator even when bootstrap attempts race. Session lookups use the unique token digest, and revocation by user uses a partial index. Successful password mutations update the hash, revoke sessions, and record their event in one transaction. Login verifies Argon2 outside its transaction, then rechecks the user's hash and active status while holding a row lock before issuing a session.

React Router protects the existing workspace and password-change form. TanStack Query shares the initial session request and keeps the session response in memory. FastAPI independently requires a valid session for protected endpoints. The production HTML shell carries no user data and serves only the implemented browser routes.

## Asset inventory

Migration 0003 adds categories, assets, identifiers, and asset activity. Migration 0004 extends serial-number identifiers to eight slots and enforces per-asset normalized uniqueness even when the manufacturer is unknown. Assets have UUIDs, a category foreign key, and an independent human-readable asset code. Category names trim and collapse whitespace and are unique under PostgreSQL lowercase comparison. Category edits can change the name and description. The attribute profile is set when the category is created, so renaming it keeps existing equipment specifications valid.

| Identifier | Normalization and uniqueness |
| --- | --- |
| Asset code | Trim surrounding whitespace and compare case-insensitively. Codes contain 1–64 ASCII letters, digits, periods, hyphens or underscores and begin with a letter or digit. Codes remain reserved after archival. |
| Serial number (`serial`) | Trim whitespace and compare case-insensitively within the normalized manufacturer and category. Preserve punctuation and leading zeros. Serials must be unique within each asset. Without a manufacturer, no cross-asset uniqueness applies. Slots 1–8. |
| IMEI (`imei`) | Trim surrounding whitespace. Require exactly 15 ASCII digits and a valid Luhn check digit. PostgreSQL enforces one global uniqueness rule across slots 1 and 2. |
| Service tag (`service_tag`) | Trim whitespace and compare case-insensitively within the normalized manufacturer. A manufacturer is required. Slot 1. |
| Inventory barcode (`barcode`) | Trim surrounding whitespace and compare case-sensitively. Uniqueness applies to inventory-issued item labels. Shared product barcodes, such as UPCs, are outside this field. Slots 1–8. |

The identifier record preserves its original string and a generated normalized value. Scoped identifiers reference the asset's UUID, category, and generated manufacturer key in a composite foreign key. Manufacturer normalization trims and collapses whitespace and lowercases the result in PostgreSQL. The foreign key cascades scope changes, so unique indexes revalidate them inside the asset transaction. Archived assets retain their identifiers. An identifier edit supplies the complete desired array. Unchanged type, slot, and value combinations retain their ID and creation timestamp. Changed combinations are replaced.

Every asset begins at version 1. Edit, archive and restore require the current version. The backend locks the asset row, compares the version, and includes the version in its update predicate. Every successful mutation increments it. Archival changes only the archive timestamp and the edit bookkeeping. Restoring leaves status, condition, and identifiers intact. A category move validates the existing or replacement attributes against the destination profile. Incompatible data returns 422 and the previous asset is preserved.

Create, edit, archive and restore commit with their activity events. Identifier changes can create a separate event in the same transaction. Activity links to the asset and acting administrator and records the operation, timestamp, version, and selected field names. Descriptions, identifier values, and attribute values are omitted.

### Attribute profiles

Specify `attribute_profile` on category creation to choose a profile. When omitted, familiar names such as Laptop, Desktop, Mobile, Monitor, Router, and Switch select their corresponding profile. Other names use `general`. Attribute values are scalars and all listed keys are optional.

| Profile | Accepted keys |
| --- | --- |
| `general` | Empty object |
| `computer` | `processor`, `ram_gb`, `storage_gb`, `storage_type` (`ssd`, `hdd`, `hybrid`, `emmc`, `other`), `operating_system` |
| `mobile` | `ram_gb`, `storage_gb`, `operating_system`, `color` |
| `monitor` | `screen_size_inches`, `resolution` in WIDTHxHEIGHT form |
| `network` | `port_count`, `management_ip` (IPv4 or IPv6), `firmware_version` |

The API validates ranges, lengths, and types. RAM, storage, and port count are integers. Purchase cost is fixed-precision `numeric(14,2)`, non-negative, and paired with a recognized ISO 4217 code from the iso-codes 4.20.1 list. The API serializes the amount as a decimal string. Enter equipment specifications in attributes and keep credentials out of the inventory.

### REST contract

Load `/api/v1/openapi.json` for input, detail, list, pagination, and error schemas. All inventory endpoints require the existing session cookie. Mutations require the configured same-origin `Origin` and the session's `X-CSRF-Token`.

| Method and path | Behavior |
| --- | --- |
| `GET /api/v1/categories` | Paginate categories ordered by lowercase name and UUID |
| `POST /api/v1/categories` | Create a category and return 201 |
| `GET /api/v1/categories/{id}` | Read a category by UUID |
| `PATCH /api/v1/categories/{id}` | Edit the name or description |
| `GET /api/v1/assets` | Return compact asset summaries with the first serial number by slot |
| `POST /api/v1/assets` | Create an asset and its identifiers, returning detail and 201 |
| `GET /api/v1/assets/{id}` | Return full detail with identifiers, including archived assets |
| `PATCH /api/v1/assets/{id}` | Apply supplied fields and return the updated asset |
| `POST /api/v1/assets/{id}/archive` and `/restore` | Change archival state with a JSON body containing `version` |
| `GET /api/v1/assets/{id}/activity` and `GET /api/v1/activity` | Paginate activity in descending activity ID order |

Lists return `items`, `total`, `limit`, and `offset`. The default limit is 50, the maximum 200, and the maximum offset 100,000. The count and page share one read snapshot. Asset filters are `category_id`, `status`, `condition`, and `archived=active|archived|all`. Active is the default. Statuses are `available`, `in_use`, `maintenance`, `retired`, `missing`, and `disposed`. Conditions are `new`, `good`, `fair`, `damaged`, `non_functional`, and `unknown`. Archival is separate from both.

Use `q` for a bounded, case-insensitive literal substring of the name, code, manufacturer, model, or identifier. Identifier matches use a membership test, so multiple matches still produce one asset. `sort_by` allows `asset_code`, `name`, `manufacturer`, `model`, `status`, `condition`, `created_at`, and `updated_at`. Set `sort_dir=asc|desc`. The default is descending update time. Nulls sort last and UUID breaks ties.

Omitted PATCH fields retain their values. For nullable fields, explicit null clears the value. A cost and currency are supplied or cleared together. Supplying attributes or identifiers replaces that collection, including clearing it with `{}` or `[]`. A stale-version 409 includes `detail.code=stale_version` and `detail.current_version`. Duplicate codes, category names, and identifiers return 409. Validation failures return 422 without echoing request fields or database errors.

## Spreadsheet transfers

Revision 0005 adds `asset_imports` for administrator-owned drafts and job outcomes and `asset_import_rows` for paginated review and error reports. A draft stores one source, its SHA-256 checksum and worksheet metadata. Uploading the same named file with the same checksum reopens the current draft. Completed jobs retain the configuration, row outcomes and counts. Activity records carry the import UUID alongside the established action and version.

The binary `POST /api/v1/imports?filename=…` opens a draft. `POST /api/v1/imports/{id}/sheet` takes a worksheet and one-based header row. `POST /preview` takes those fields plus a position-to-field mapping, default category, explicit category aliases, row skips, and optional manual asset codes. Read the job and its paginated `/rows`, then `POST /execute` with its current preview token, mode and update approval. `GET /errors` downloads a CSV report. `POST /discard` closes an unfinished upload. `GET /api/v1/imports` lists the administrator's recent jobs. Request and response schemas are exposed by the existing OpenAPI endpoint.

Imports use the existing inventory field keys, with `category_id` mapped from a category name or explicit alias. Repeated `serial`, `imei`, `service_tag`, and `barcode` mappings use left-to-right slots on new assets. A `spec.` prefix selects an existing profile key. `clear_fields` supports optional asset field keys, individual `spec.` keys, `custom_attributes`, and `identifiers`. Clearing cost or currency clears the pair. On updates, supplied identifiers add new values unless the row explicitly clears `identifiers`. Existing identifiers and omitted attributes remain in place, and incompatible category moves must be corrected before applying.

A normalized code, a validated scoped identifier or an explicit asset code can identify a record. The proposed operation is a conflict if these keys identify different targets, multiple rows target the same asset, or the target is archived. Preview resolves lookups in batches using PostgreSQL's normalization and records affected asset versions. A rotated confirmation token identifies the exact source, worksheet, mappings, review choices and versions. Execution locks affected versions and checks PostgreSQL uniqueness again. The database serializes import execution with an advisory lock. Creates use set-based inserts in groups of 250. Updates reuse the existing edit service. Both modes commit all accepted rows, identifiers, events and the job status together. In valid-row mode, savepoints isolate known row failures inside that transaction. A disconnected client can check or replay the same confirmation token to get the committed result. A stopped process or unexpected database failure rolls back the transaction.

`POST /api/v1/assets/export` accepts XLSX or CSV and the active, filtered, selected, or archived scope. It reuses inventory filter and sort rules and exports all matching pages. Select up to 1,000 individual records per selection. `GET /api/v1/assets/import-template` downloads a header-only template in either format. Export and template use the same deterministically ordered identifier columns. The exported archive and timestamp columns are informational.

## Credentials

Migration 0006 stores metadata, session-bound password confirmation, many-to-many asset links, append-only activity, and durable operation intents. Secrets live in OpenBao KV v2 under opaque credential UUIDs. Creation and replacement reserve an operation under a PostgreSQL lock, then use KV check-and-set and verify the version and operation marker before committing the result. Pending operations can be reconciled without supplying secret values when the vault already committed. When it did not, the operator may resume the same operation by re-entering the intended fields. No plaintext payload is persisted in the operation record. A mismatch remains locked for recovery review.

Revision 0007 adds two trigram indexes for inventory substring queries. The combined text index prefilters candidates, then an exact field-level predicate preserves the previous search semantics. Identifiers use their own index, and a union deduplicates matching assets. Existing filters and asset versioning apply to the resulting rows.

## People and asset allocation

Revision 0008 adds the directory, departments, designations, locations, allocations, and bulk request outcomes. People are asset holders and have independent UUIDs and case-insensitive person codes. An optional department or designation has a globally unique normalized name. Locations have unique sibling names, including root locations. Location changes serialize ancestor checks so concurrent moves cannot create cycles. Archived reference records remain attached to existing people. A location's spreadsheet label is its full path, such as `Office / Floor / Room`.

An active allocation has no return date. PostgreSQL enforces one active allocation per asset with a partial unique index. Single and bulk writes lock the asset before the holder and check current versions. Assignment puts an available asset in use. Transfers close the prior allocation and open its replacement in one transaction. Returns set the supplied condition and move the asset to available or maintenance. Damaged and non-functional assets must return to maintenance. PostgreSQL blocks incompatible status and archive changes even when they arrive through the inventory spreadsheet pipeline. Allocation writes and asset activity commit together.

Strict bulk execution rolls back on any unresolved conflict. Valid-only mode handles expected per-asset conflicts using savepoints and records outcomes and the idempotency key in the same transaction. Unexpected persistence errors roll back the batch. People and allocation listings are paginated, including selectors. Reports can filter by person or department and use the person's current department, including for historical rows. Allocation history retains person and asset links, condition, dates and responsible administrators.

The API exposes `/api/v1/people`, `/api/v1/people/references/{kind}` and `/api/v1/allocations`. Allocation preview, execution and report endpoints are under `/api/v1/allocations/{preview,execute,report}`. People templates and exports are under `/api/v1/people`. Uploads use `/api/v1/imports?target=people` and share the spreadsheet parser, draft lifecycle and execution controls. The stored draft carries its target and matches people by normalized person code. Blank updates preserve existing values and unsupported reference names require correction. A round trip preserves any archived reference already attached to the person. Finished imports retain row outcomes and release the source and before/after changes.
