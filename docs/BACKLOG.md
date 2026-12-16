# Sprint 01 backlog

## Current sprint

Application foundation and Asset Management. The foundation, authentication, Asset Management backend, application interface, and delivery verification completed on 2026-12-15.

## Completed

- A. Initialized the repository and ran the existing foundation with both dependency lockfiles, real PostgreSQL 18.7, the production app image, and sandboxed Chromium.
- Resolved the npm audit's moderate minimatch advisories in the development lint dependency chain by updating typescript-eslint to 8.76.0. Moved the end-of-life ESLint 9 pin to 10.17.0. Both changes stay within the existing tooling.
- Replaced deprecated `httpx` in the development test group with the Starlette test client's supported `httpx2`. Normalized Python formatting with Ruff.
- Made the startup screen require the readiness response's `status: "ok"` before showing success. Added coverage for an unexpected successful HTTP response, plus browser checks for the local fonts, palette, console errors, and request set. The request check compares the expected resource set independently of content-hash sort order.

- Excluded generated Vite and Playwright output from Prettier so formatting checks pass after a build and browser run.

## Milestone A verification

| Check | Result | Evidence or reason |
| --- | --- | --- |
| System Docker socket | BLOCKED | The system service was active. `docker version --format '{{.Server.Version}}'` returned permission denied for `/var/run/docker.sock` (owned by `root:docker`, mode 0660, current account outside the group). The earlier sandbox restriction was gone after switching sessions. |
| Docker Compose 5.8.1 | PASS | Configuration validation, image builds, migration ordering, startup, health checks, stop, and recreation used a temporary rootless Podman 6.2.1 service via `DOCKER_HOST`. |
| npm, PyPI, Docker Hub, and GHCR | PASS | npm and PyPI returned HTTP 200. Both registry API roots returned HTTP 401 challenges, followed by successful anonymous image pulls for PostgreSQL, Node, Python, and uv. |
| JavaScript dependency lock and clean install | PASS | Generated `frontend/package-lock.json`. `npm ci` installed 226 packages including the declared jsdom 31.3.0. npm reported an esbuild install-script approval warning and all frontend checks succeeded using the resolved packages. |
| Python dependency lock and clean install | PASS | Generated `backend/uv.lock` and installed into a separate empty virtual environment with `uv sync --locked`. The subsequent `--check` reported no changes. The production image installed from the same lock without development dependencies. |
| Dependency vulnerability audits | PASS | Final `npm audit` reported zero vulnerabilities. `uv audit --locked` reported no known vulnerabilities or adverse project statuses across 33 packages. |
| Fresh PostgreSQL 18.7 and role initialization | PASS | A new named volume started without an Alembic revision table. Both login roles had no superuser, create-role, create-database, replication, or bypass-RLS privileges. The migration role owned the database. |
| Alembic migration 0001 | PASS | The Compose migration service exited successfully. The runtime role authenticated over TCP and read revision `0001`. |
| Least-privilege runtime grants | PASS | Verified database CONNECT, public schema USAGE, and SELECT on the revision table. Verified denial of database CREATE and TEMP, schema CREATE, revision INSERT, UPDATE and DELETE, and migration-role membership. |
| Backend startup, shutdown, configuration, and error handling | PASS | Uvicorn completed startup and shutdown locally and in the container. Missing password and non-local HTTP configuration failed startup without exposing the test secret. |
| Liveness and readiness | PASS | Live returned 200 throughout the test. Ready returned 200 with the migrated database, 503 with a generic body while the database was stopped, and 200 after recovery. |
| PostgreSQL persistence | PASS | Recreated the PostgreSQL container on the same named volume. The cluster identifier and migration row remained the same, and application readiness recovered. |
| Ruff and Pytest | PASS | Ruff lint and format checks passed. All 8 Pytest tests passed with real PostgreSQL coverage enabled. |
| Frontend checks | PASS | TypeScript, ESLint, Prettier, and both frontend unit tests passed using the lockfile install. |
| Production frontend and bundle | PASS | Vite 7.3.8 built the app. The container served the same JavaScript bytes as the local production build, 79,758 bytes when compressed with `gzip -n`. |
| Sandboxed Chromium startup | PASS | Playwright 1.65.0 ran 1 passing startup test on Chromium 158.0.8127.18 with the browser sandbox enabled. |
| Font, palette, and design | PASS | Both IBM Plex Mono WOFF2 weights loaded locally. The browser checked the rendered canvas and text colors. All nine CSS palette values matched the approved values, and the code and rendered startup screen followed the preserved AL_SLOP.md. |
| Browser errors and network requests | PASS | The startup page produced no console errors, page exceptions, failed requests, or HTTP error responses. It made exactly six same-origin requests for the document, script, CSS, two fonts, and readiness. |
| Final file review | PASS | Reviewed Git-visible source, configuration, licenses, lockfiles, and documentation, including new files. Verified that the original AL_SLOP.md was preserved byte for byte. |
| Runtime latency, scrolling, and representative asset workloads | NOT RUN | Scheduled for Milestone E. Milestone A has no asset dataset or navigation workload. |

To verify the system daemon directly in a normal terminal with an authorized administrator account, run `sudo docker version --format '{{.Server.Version}}'`. Rootless verification required no host permission changes.

## Milestone B verification

| Check | Result | Evidence or reason |
| --- | --- | --- |
| Foundation checkpoint and scope | PASS | The approved local commit `a7c43ed` was created and the working tree was clean before authentication work. Migration 0001 and AL_SLOP.md remain byte-for-byte identical. |
| Rootless Compose and PostgreSQL | PASS | Docker Compose 5.8.1 used the temporary rootless Podman service. Both production images built and the app ran against PostgreSQL 18.7. |
| Fresh and existing database migrations | PASS | The verification database was migrated to revision 0001, then upgraded to 0002. A separate fresh production Compose database applied both revisions and reached 0002. |
| Database roles and grants | PASS | Runtime access allowed session operations and password updates. It denied administrator creation, active-state updates, and authentication-event updates or deletes. |
| Interactive bootstrap and recovery | PASS | Real Compose CLI runs checked hidden password and confirmation prompts, duplicate bootstrap failure, successful recovery, and revocation of the earlier session. |
| Backend tests and security checks | PASS | 18 tests passed against PostgreSQL, including the eight foundation tests. Covered invalid credentials and requests, inactive users, rate limiting across app instances and automatic reset, expiry, revocation, CSRF and origin rejection, password changes, replay, event history, concurrent bootstrap/logout/password changes, and a generic database outage response. |
| Session persistence and health | PASS | The authenticated session survived PostgreSQL container recreation on its named volume and an application restart. During the outage, liveness returned 200 and readiness and authenticated session validation returned 503. |
| Frontend checks | PASS | TypeScript, ESLint, Prettier, and six frontend unit tests passed. Covered native input validation, protected navigation, login errors, confirmed login, session expiry, and logout. |
| Sandbox browser workflow | PASS | Two Playwright tests passed against the production Compose stack. Covered invalid and valid login, refresh persistence, password change, replay rejection, logout, and denied protected navigation. Inspected host-only cookie attributes and confirmed the cookie was unavailable to JavaScript. Production Secure cookie behavior also passed an HTTPS-origin backend test. |
| Presentation and requests | PASS | Preserved the palette and local IBM Plex Mono. The authenticated startup regression checked both font weights, rendered colors, same-origin resources, and absence of unexpected console or HTTP errors. Visually reviewed the flat sign-in form against AL_SLOP.md. |
| Reproducible installs and dependency audits | PASS | Clean `npm ci` and `uv sync --locked` installations passed. npm audit reported zero vulnerabilities and uv audit reported no known vulnerabilities or adverse statuses across 37 packages. |
| Ruff, static review, and logging | PASS | Ruff lint/format checks, diff review, and secret scan passed. Disabled default Uvicorn access logging after confirming it printed raw query strings. A synthetic probe verified the production fix. |
| Production bundle and authentication latency | PASS | Production JavaScript measured 94,939 gzip bytes. Measured successful login p95 at 147.49 ms and authenticated GET /me p95 at 1.41 ms on the loopback verification stack. |
| External HTTPS reverse proxy and concurrent workload benchmarks | NOT RUN | Production-stack browser verification used loopback HTTP. The HTTPS cookie flag was checked in a backend test. External ingress and representative concurrent workloads were outside this local verification. |

Administrator creation is available through the local interactive CLI. Session expiry is absolute. The rate limit is shared across clients to protect the single administrator deployment from expensive password verification. Rejected rate-limited requests do not generate persistent events. These choices and trade-offs are recorded in [Security](SECURITY.md).

### Guidance applied in Milestone B

Ponytail and Karpathy guided the limited dependency additions, front-to-back verification, and focused fixes. ECC PostgreSQL guidance informed row locking, uniqueness constraints, indexed session lookups, and limited grants. ECC security and verification guidance informed credential handling, race/replay checks, and production-stack tests. Agent Skills performance guidance informed measuring the served bundle and separating login hashing from session-read timings. Anthropic Frontend Design and the installed Impeccable scan informed the flat, accessible form review.

## Milestone C verification

| Check | Result | Evidence or reason |
| --- | --- | --- |
| Authentication checkpoint | PASS | Created approved local commit `12da0e4` and confirmed a clean working tree before Milestone C. |
| Fresh installation and upgrade | PASS | Production Compose created a fresh PostgreSQL 18.7 database through revision 0003. An isolated database at 0002 retained its administrator, active session, and authentication history after upgrading to 0003. |
| Categories, assets, and attributes | PASS | PostgreSQL integration tests exercised normalized category and asset-code uniqueness, field and profile validation, category edits, registration, edits, retrieval, and archive and restore. Strict attribute input prevents booleans from becoming numeric specifications. |
| Relational identifiers | PASS | Covered mixed identifiers, dual IMEIs, leading zeros, check digits, scoped serial and service-tag uniqueness, reserved archived identifiers, scope changes, and retention of unchanged identifier rows during edits. |
| Queries and concurrency | PASS | Covered case-insensitive name and identifier search, literal wildcard handling, combined filters, stable ordering, pagination and counts, concurrent duplicate writes, and stale-version rejection. |
| Transactions and database grants | PASS | Forced a database activity insert failure and confirmed both asset and identifier rollback. Runtime grants allow activity inserts and deny activity edits or deletion, asset or category deletion, and changes to a category's attribute profile. |
| Authorization and reliability | PASS | Reused session and CSRF checks. Tested missing, expired and revoked sessions, bad origin or CSRF, bounded requests, sanitized outage responses, and production database recreation with persistent assets, identifiers, activity, and administrator session. |
| Complete backend regression | PASS | 28 tests passed against PostgreSQL, including all 18 foundation and authentication tests. Ruff lint and formatting passed. |
| Frontend and browser regression | PASS | TypeScript, ESLint, Prettier, and all six frontend tests passed. Both sandboxed Playwright tests passed against production Compose. The frontend source, verified authentication UI, design system, AL_SLOP.md, and prior migration files stayed intact. |
| Lockfiles, vulnerability audits, and builds | PASS | Clean npm and uv lockfile installs and production Compose builds succeeded. npm audit reported zero vulnerabilities. uv audit reported no known vulnerabilities or adverse project statuses across 37 packages. |
| Authenticated backend performance | PASS | Measured 100, 1,000, and 10,000 synthetic assets with four concurrent clients and 48 requests per query and size. All measured p95 values were below 150 ms, with no errors or timeouts. See [Performance](PERFORMANCE.md). |
| Frontend Asset Management and comprehensive performance checks | NOT RUN | Asset screens are Milestone D. Full application and backup verification is scheduled for Milestone E. |

### Guidance applied in Milestone C

Karpathy and Ponytail guided the use of existing authentication, explicit SQL constraints, and focused changes. ECC PostgreSQL, security review, and verification guidance informed scope changes, transactional audit, runtime grants, tests, and the review. Agent Skills API design and performance guidance informed the bounded REST contract and the measured search-plan improvement. Anthropic Frontend Design and AL_SLOP.md guided preserving the existing browser surface for this backend milestone.

## Pending

Screen-reader testing and measurements on lower-powered devices remain open. The Chromium verification covers keyboard navigation and automated accessibility checks.

## Future features

Credential management, People and Allocation, import/export, infrastructure, and automation are outside Sprint 01.

## Guidance applied

Karpathy Guidelines and Ponytail kept changes limited to demonstrated foundation issues. ECC PostgreSQL and security guidance informed the fresh-database, privilege, persistence, and configuration checks. ECC verification guided the install, lint, test, build, audit, and review sequence. Agent Skills performance guidance informed measuring the JavaScript served by the production container. Anthropic Frontend Design informed the startup screen review against AL_SLOP.md and the approved palette.

## Asset workspace delivery verification

| Check | Result | Evidence |
| --- | --- | --- |
| Production feature journey | PASS | Sandboxed Chromium exercised sign-in, category creation and editing, asset registration and editing, identifiers and specifications, search and filters, refresh, archive and restore, activity, application and database restart, and sign-out. The authentication regression also exercised password change and revocation. |
| PostgreSQL data integrity and migrations | PASS | 29 backend tests ran against PostgreSQL 18.7. Coverage includes concurrent writes, duplicate constraints, rollback on activity failure, version conflicts, authorization, CSRF, scoped identifiers, and multiple serials. Both a clean migration and the 0003-to-0004 upgrade ran successfully. |
| Launcher and health | PASS | The default stack upgraded and started at port 8080. A first-run stack generated a private environment file and accepted interactive administrator setup. On the test stack, liveness stayed available during a database stop, readiness returned 503, and readiness recovered after PostgreSQL restarted. |
| Backup and recovery | PASS | A custom-format dump was restored into an isolated PostgreSQL database. Revision 0004 and counts of categories, assets, identifiers, activity events, and administrators matched. |
| Production build and regressions | PASS | TypeScript, ESLint, Prettier, Ruff, the production build, six frontend unit tests, and three Playwright tests passed. A clean npm and uv installation used the existing lockfiles. Both dependency audits reported zero known vulnerabilities. |
| Browser accessibility and design | PASS | The keyboard skip link worked. Axe found zero violations on sign-in, inventory list, asset detail, and editing screens. A 390 px viewport fit the editor without horizontal page overflow. Startup verified local IBM Plex Mono and same-origin resources. Rendered screenshots were reviewed against AL_SLOP.md. |
| Performance | PASS | 720 authenticated API samples covered 100, 1,000, and 10,000 assets. Browser startup, navigation, input feedback, scroll cadence, and bundle size met the local budgets. See [Performance](PERFORMANCE.md#asset-workspace-delivery). |

Ponytail and Karpathy Guidelines kept the work on the existing feature and stack. Anthropic Frontend Design informed the native forms and compact table. ECC verification and Agent Skills browser guidance informed the production journey, responsive inspection, and accessibility checks.


## V0.2 spreadsheet transfers

| Check | Result | Evidence |
| --- | --- | --- |
| Import and export workflow | PASS | Sandboxed Chromium downloaded templates, selected a worksheet and header, mapped columns, skipped a conflicting source row, applied a new asset, approved a CSV update, reopened the filtered XLSX export, downloaded the error report, and checked history and assets after restart. |
| PostgreSQL and migration | PASS | 39 backend tests passed on a fresh PostgreSQL 18.7 database. Revision 0005 also upgraded the existing installation. Account, asset and identifier counts matched before and after. An isolated backup restore matched revision, inventory, activity, import and row counts. |
| Integrity and recovery | PASS | Coverage includes normalized duplicate matching, stale and repeated confirmation, audit rollback, source expiry and cleanup, preserved existing values, XLSX and CSV round trips, and bounded malformed-file fixtures. A disconnected upload created no draft. A disconnected execution committed 1,000 rows once. An isolated PostgreSQL stop returned 503, and the accepted preview was still available for the confirmed retry. |
| Security and accessibility | PASS | Verified session, origin and CSRF enforcement, safe XLSX cell types and CSV escaping, sanitized PostgreSQL logging, and runtime grants. Both dependency audits reported zero known vulnerabilities. Axe found zero violations on the tested inventory and transfer screens. Keyboard navigation and 390 px transfer layout were checked. |
| Builds and regression tests | PASS | Clean npm and uv lockfile installs, Ruff, TypeScript, ESLint, Prettier, production builds, six frontend tests and four Playwright tests passed. |
| Spreadsheet capacity | PASS | A 10,000-row, 48-column workbook completed. A separate 10,000-row update run completed. The browser's 10,000-row CSV validation gave initial feedback in 66.1 ms. |
| Standard-size application budgets | PASS | All common read and browser budgets met in the documented local tests. |
| Larger-inventory read latency | FAIL | Read p95 reached 154.94 ms during one concurrent import run on more than 40,000 assets. Substring search exceeded the budget at 54,305 active assets without spreadsheet work. See [Performance](PERFORMANCE.md#v02-spreadsheet-transfers). |
| Manual screen-reader and spreadsheet application checks | NOT RUN | This verification used axe, Chromium keyboard interaction, and OpenPyXL reopening. Manual acceptance will use the user's spreadsheet applications. |

Ponytail and Karpathy Guidelines guided reuse of inventory models and transactions. ECC and Agent Skills informed PostgreSQL checks, secure upload limits, fault injection, and browser verification. The spreadsheet skill informed the OpenPyXL file handling. Anthropic Frontend Design informed the flat worksheet, mapping and review UI.

## V0.3 credentials

| Check | Result | Evidence |
| --- | --- | --- |
| Credential workflow | PASS | Sandboxed Chromium exercised a linked synthetic credential, password confirmation, masked reveal, clipboard retrieval, versioned replacement, history, archive and restore, vault seal and application restart, and sign-out. |
| Authorization and persistence | PASS | 44 backend tests passed against fresh PostgreSQL and TLS OpenBao. Coverage included CSRF, origin, revoked or expired sessions, confirmation and access rate limits, policy denials, invalid fields, repeated and concurrent writes, recovery after failure between commits, and fail-closed auditing. Existing installations migrated through 0007. |
| Failure and recovery | PASS | The application kept inventory accessible during a vault stop. Database outage denied secret access. Token renewal and reauthentication after server-side expiry passed. A paired Raft and PostgreSQL restore in a separate project rejected the wrong share and recovered inventory, links, metadata, history, authorized values, and a pending operation. |
| Security and accessibility | PASS | Plaintext canaries were absent from PostgreSQL, the vault audit file, application and database logs, and ordinary responses and asset exports. Axe reported zero violations on the credential list, form, and detail screens. Local CLI setup and private TLS were exercised. |
| Launcher isolation | PASS | Normal startup with deliberately inherited test variables remained at port 8080 on the fixed `nexus` project. The explicit synthetic test project used its separate environment, ports and volumes. |
| Regression and builds | PASS | Six frontend tests, five Playwright tests, Ruff, ESLint, TypeScript, Prettier, production builds and both dependency audits passed. |
| Performance | PASS | Credential metadata p95 was at most 29.05 ms with 10,000 synthetic rows. Large-inventory substring search measured 20.77 ms p95. The concurrent import repeat measured 146.78 ms read p95. Index size and write overhead are in [Performance](PERFORMANCE.md#v03-credential-and-inventory-checks). |
| Manual acceptance | NOT RUN | Verification used synthetic secrets and local browser tests. A real deployment requires independent operator custody and HTTPS at the user-facing origin. |

Karpathy and Ponytail informed the small adapter, session reuse and durable operation design. ECC and Agent Skills informed authorization, audit tests, deployment isolation, query measurement and verification. Anthropic Frontend Design guided the existing table and form treatment.

## V0.4 people and asset allocation

| Check | Result | Evidence |
| --- | --- | --- |
| Directory, reference data and custody | PASS | People, department, designation and location management, single and bulk allocation, transfer, return, archival guards, history, templates, spreadsheets and reports use the existing application and PostgreSQL. |
| PostgreSQL migration and integrity | PASS | Revision 0008 applied to fresh PostgreSQL and upgraded the existing 0007 database. Tested one active holder under concurrent assignment, stale versions, cycle prevention, runtime grants, asset imports blocked by custody, and transfer rollback when activity failed. |
| Recovery | PASS | The isolated database outage returned a generic 503 while liveness remained 200. Restart recovered readiness and all 105,050 allocations. A PostgreSQL dump restored into a separate cluster with matching counts for people, assets, current and closed allocations, activity, batch outcomes and imports. |
| Backend regression | PASS | 50 tests passed using PostgreSQL 18.7 and TLS OpenBao. Six targeted People tests were also run after the archived-reference round-trip fix. |
| Frontend, browser and accessibility | PASS | Six unit tests and seven sandboxed Chromium journeys passed. The new journeys covered reference data, both sides of custody, a rejected duplicate, transfer, return, bulk actions, CSV import, reports and restart. Axe reported zero violations on five People screens. |
| Builds and dependencies | PASS | Ruff, TypeScript, ESLint, Prettier, production builds and clean lockfile installations passed. npm and uv audits reported no known vulnerabilities. |
| Performance | PASS | All measured read and browser budgets passed under the recorded local conditions. Unfiltered allocation history fell from 103.67 ms to 42.69 ms p95. See [Performance](PERFORMANCE.md#v04-people-and-allocation-checks). |
| Manual acceptance | NOT RUN | Browser and recovery checks use synthetic data. |

Karpathy and Ponytail informed the bounded workflows and reuse of inventory and spreadsheet code. ECC PostgreSQL, security and verification skills informed lock ordering, constraints and failure tests. Agent Skills informed query measurement and accessibility checks. Anthropic Frontend Design guided the compact forms and existing table styling.

The wrap-up rerun on a fresh PostgreSQL database passed 46 backend tests and both People browser journeys, including an application and database restart. The four OpenBao tests used the configured TLS vault in the original full regression run. The wrap-up stack skipped them. The regular application restarted successfully and returned ready on port 8080.
