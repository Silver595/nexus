# NEXUS engineering instructions

Read this file and AL_SLOP.md at the start of each milestone. Sprint 01 covers the application foundation and Asset Management. Follow the approved milestone order and record tests, regressions, and blockers in docs/BACKLOG.md before moving on. Leave changes for manual Git review.

## Architecture and engineering

Use a modular monolith. Use React, strict TypeScript, Vite, React Router and TanStack Query with native HTML and CSS. Use FastAPI, Pydantic v2, synchronous SQLAlchemy 2, Psycopg 3, Alembic and PostgreSQL 18. Maintain npm and uv lockfiles. Use Docker Compose for Linux development and serve the production frontend and API on one origin.

State assumptions, keep changes surgical, use the simplest complete solution, and define verifiable acceptance criteria. Consult relevant installed guidance such as Karpathy, Ponytail, ECC PostgreSQL, ECC security review and verification, Agent Skills performance, and Anthropic Frontend Design. Record actual usage. Keep global configuration and unrelated repositories untouched. Get approval before substantial scope changes. Preserve user work.

## Design

Follow AL_SLOP.md. The approved canvas is #F7F7F4. Use the established palette, self-hosted IBM Plex Mono, native accessible controls, visible keyboard focus, compact flat layouts, and text labels for statuses. The asset table is the working interface. Preserve filters, pagination, and scroll on return. Include navigation and controls only for implemented operations.

## Reliability and security

Validate inputs on the server. Enforce relational integrity, scoped uniqueness, and optimistic concurrency in PostgreSQL. Persist asset changes and activity in one transaction. Wait for confirmed persistence before reporting success. Preserve non-sensitive unsaved input on recoverable failures. Never automatically retry non-idempotent writes. Keep asset codes reserved after archival. Use synthetic development data.

Require one locally bootstrapped administrator, Argon2id, revocable server sessions, CSRF protection, login rate limiting, and server-side authorization. Require HTTPS outside local development. Limit runtime database privileges, redact error details and secrets, and keep credentials out of assets and identifier records. Verify a backup and restoration using isolated test data.

## Performance and verification

Measure production builds under documented local conditions. Targets are feedback at or below 100 ms, read API p95 at or below 150 ms, warm navigation at or below 200 ms, cold load at or below 1.5 s, initial JavaScript gzip at or below 200 KB, and smooth scrolling at 60 FPS. Use 100, 1,000, and 10,000 synthetic assets. Measure first, fix observed bottlenecks, and record results and budget misses.

Run lint, format checks, type checks, real PostgreSQL integration tests, browser journeys and production builds. Review each milestone diff and fix verified issues. Report checks that cannot run and keep their acceptance criteria pending.

Credential management, Excel workflows, employees, infrastructure, automation, AI, and dashboards are outside Sprint 01.
