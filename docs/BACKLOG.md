# Sprint 01 backlog

## Current sprint

Application foundation and Asset Management. Milestone A and Milestone B verification completed on 2026-12-15. Work stops at the end of Milestone B.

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

## Pending
- C. Asset, category, identifier, concurrency, and audit operations with PostgreSQL integration tests.
- D. Asset interface and full workflow tests.
- E. Security and dependency review, keyboard/accessibility verification, backup and restore, and production benchmarks across the three dataset sizes.

## Future features

Credential management, People and Allocation, import/export, infrastructure, and automation are outside Sprint 01.

## Guidance applied

Karpathy Guidelines and Ponytail kept changes limited to demonstrated foundation issues. ECC PostgreSQL and security guidance informed the fresh-database, privilege, persistence, and configuration checks. ECC verification guided the install, lint, test, build, audit, and review sequence. Agent Skills performance guidance informed measuring the JavaScript served by the production container. Anthropic Frontend Design informed the startup screen review against AL_SLOP.md and the approved palette.
