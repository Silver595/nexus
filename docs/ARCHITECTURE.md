# Architecture

NEXUS uses one FastAPI process, a React build, and PostgreSQL 18. In the Compose build, FastAPI serves the Vite output and the API on the same origin. For source development, Vite proxies API and health requests. Compose uses an initialization-only database administrator, a database-owning migration role, and a restricted runtime role. The first migration grants the runtime role read access to the Alembic revision table so readiness can catch a database with the wrong schema.

## Planned asset identifiers

Use a relational table for Sprint 01 identifiers. A single asset UUID can have multiple identifier rows and keep a distinct human-readable asset code. A row carries a type, slot, original value, normalized value, and the scope required for its uniqueness rule. This supports database uniqueness and editing individual identifiers. JSONB remains available for bounded, non-identifier attributes such as port count or RAM.

| Identifier | Normalization and proposed uniqueness |
| --- | --- |
| Asset code | Trim surrounding whitespace and compare case-insensitively. Unique across all assets, including archives. |
| Serial number | Preserve punctuation and leading zeros. Compare trimmed, case-insensitive values within a known manufacturer and category. With an unknown manufacturer, keep the original on the asset and skip cross-asset enforcement. |
| IMEI | Store as 15 digits, validate the check digit, and permit two named slots per asset. Both slots share one global unique index over the normalized value. |
| Service tag | Preserve punctuation and leading zeros. Compare trimmed, case-insensitive values within a known manufacturer. Require the manufacturer when entering a service tag. |
| Barcode | Treat this field as an individual item label issued to the inventory, with trimmed, case-sensitive, unique values. Shared product codes are outside this field. |

Preserve original identifiers as strings. Keep their uniqueness after archival. Enforce slot and scope validity in PostgreSQL. For manufacturer/category-scoped identifiers, verify copied scope against the asset through a foreign key that cascades scope changes. A collision during a scope change must roll back the edit and its activity event. Credentials are excluded from both identifiers and asset attributes.
