# NEXUS

NEXUS is a self-hosted engineering workspace. Sprint 01 begins with the application foundation, then adds single-administrator authentication and Asset Management. See [the sprint backlog](docs/BACKLOG.md) for the current verification status.

## Prerequisites

Use Node.js 26 LTS with npm, CPython 3.14 with uv, and Docker with Compose. Local integration tests require PostgreSQL 18. The browser startup test uses Playwright Chromium.

Use the repository dependency lockfiles for local installs and container builds.

```sh
npm --prefix frontend ci
(cd backend && uv sync --locked)
```

## Run with Docker Compose

Copy `.env.example` to `.env`. Generate three different passwords using `openssl rand -hex 32` and set the three password entries. Keep the file private. The database initialization script reads these values when the named volume is first initialized. Editing the file later does not rotate existing database roles.

```sh
cp .env.example .env
chmod 600 .env
# Edit .env and set the three passwords before continuing.
docker compose config --quiet
docker compose up --build -d
docker compose ps -a
curl --fail http://127.0.0.1:8080/health/ready
```

Open `http://127.0.0.1:8080`. Compose uses a PostgreSQL volume, waits for the database, runs Alembic with the migration role, and starts the non-root application with the runtime role. The app port binds to loopback. Configure a TLS reverse proxy before serving a non-local origin, and set `NEXUS_ORIGIN` to that HTTPS origin.

Use `docker compose logs migrate app` to diagnose startup. `GET /health/live` checks the app process. `GET /health/ready` checks database access and the expected migration revision. The OpenAPI schema is at `/api/v1/openapi.json`.

## Administrator setup and recovery

After the migrations finish, run the administrator CLI from an interactive terminal.

```sh
docker compose run --rm --no-deps migrate python -m app.admin bootstrap
```

Enter the username and a password of 15–128 characters. The CLI hides both password entries and accepts only one administrator. To reset the password locally, use the same migration-role service and enter the existing username.

```sh
docker compose run --rm --no-deps migrate python -m app.admin recover
```

The workspace provides a **Change password** action. Both password change and local recovery revoke every existing session. Sign in with the new password to continue. The authenticated `GET /api/v1/auth/events` endpoint returns the 50 latest authentication events.

## Local development and tests

Start PostgreSQL with the development override to expose its port on loopback. Run these commands with the values from your local `.env`. The default development database port is 55432.

```sh
docker compose -f compose.yaml -f compose.dev.yaml up -d --wait db
set -a
. ./.env
set +a
export NEXUS_DB_PORT="${NEXUS_DEV_DB_PORT:-55432}"

(cd backend && uv sync --locked)
(cd backend && NEXUS_DB_USER=nexus_migrator \
  NEXUS_DB_PASSWORD="$NEXUS_DB_MIGRATOR_PASSWORD" uv run --locked alembic upgrade head)
(cd backend && NEXUS_DB_PASSWORD="$NEXUS_DB_RUNTIME_PASSWORD" \
  NEXUS_ORIGIN=http://127.0.0.1:5173 uv run --locked uvicorn app.main:create_app --factory --no-proxy-headers --no-access-log)
```

In another terminal, run `npm --prefix frontend ci` and `npm --prefix frontend run dev`. Vite serves the app on `http://127.0.0.1:5173` and proxies API and health requests to the backend.

Run the backend checks from the terminal that loaded the database settings. Use a separate, empty, migrated PostgreSQL database for the authentication tests. The tests create and clear synthetic authentication rows, and refuse to start on populated authentication tables. Run the administrator bootstrap for the browser tests after the backend tests finish, or use a separate Compose project.

```sh
(cd backend && uv run --locked ruff check . && uv run --locked ruff format --check .)
(cd backend && NEXUS_TEST_POSTGRES=1 NEXUS_DB_PASSWORD="$NEXUS_DB_RUNTIME_PASSWORD" \
  uv run --locked pytest)
npm --prefix frontend run lint
npm --prefix frontend run format:check
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
```

To run the browser tests, install Chromium with `(cd frontend && npx --no-install playwright install chromium)`. Start the Compose app at the default port 8080 and bootstrap a synthetic administrator in its disposable database. Use a fixture password of at most 120 characters so the test can append its temporary replacement suffix.

```bash
read -r -p 'Synthetic administrator username: ' NEXUS_E2E_USERNAME
read -r -s -p 'Synthetic administrator password: ' NEXUS_E2E_PASSWORD
printf '\n'
export NEXUS_E2E_USERNAME NEXUS_E2E_PASSWORD
npm --prefix frontend run e2e
unset NEXUS_E2E_USERNAME NEXUS_E2E_PASSWORD
```

The suite keeps Chromium's sandbox enabled. It checks login, refresh, password change, revoked session replay, logout, protected navigation, and the existing readiness, font, and same-origin resource checks. It restores the synthetic password on success. If a failed run interrupts the password change, reset it with the recovery CLI before retrying. The login limiter may require waiting out the current minute before re-running.

Run dependency audits with `npm --prefix frontend audit` and `(cd backend && uv audit --locked)`.
