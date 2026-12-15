# NEXUS

NEXUS is a self-hosted engineering workspace. Sprint 01 begins with the application foundation, then adds single-administrator authentication and Asset Management. See [the sprint backlog](docs/BACKLOG.md) for the current verification status.

## Quick start on Linux

From the repository directory, run:

```sh
./nexus
```

The launcher uses Docker Compose. If the default Docker daemon is unavailable, it starts your local rootless Podman socket through the systemd user session. The first run generates a private `.env` for a new database, builds the containers, and prompts you to create an administrator. Open the URL it prints and sign in. Running `./nexus` again uses the existing account and database.

| Command | What it does |
| --- | --- |
| `./nexus` | Start NEXUS and wait for it to be ready |
| `./nexus stop` | Stop the containers and keep the database |
| `./nexus restart` | Restart the application and database, then wait for readiness |
| `./nexus status` | Show application and database container health |
| `./nexus logs` | Stream application logs. Press Ctrl+C to leave the stream. |
| `./nexus recover` | Reset the administrator password interactively while the database is running |
| `./nexus open` | Open the running application in your default browser with Linux's `xdg-open` |
| `./nexus help` | Show the command list |

After signing in, open **Categories** to create the first category and choose its specification profile. Return to **Assets** to register equipment. Search by name, code, model, manufacturer, or an identifier. Open an asset to edit it, check its activity, or archive it. Use the **Archive** filter to find and restore archived assets.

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
./nexus recover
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

Run the backend checks from the terminal that loaded the database settings. Use a separate, empty, migrated PostgreSQL database for authentication and inventory tests. The tests create and clear synthetic rows and refuse to start on populated tables. Run the administrator bootstrap for the browser tests after the backend tests finish, or use a separate Compose project.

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

The suite keeps Chromium's sandbox enabled. It checks sign-in, session persistence, password change, revoked session replay, and protected navigation. It also exercises category and asset creation, identifiers, specifications, search, filters, edits, archival, restoration, and activity. The startup check verifies readiness, local fonts, and same-origin resources. Set `NEXUS_E2E_URL` for a non-default port, `NEXUS_E2E_SCREENSHOTS` to save browser screenshots, and `NEXUS_E2E_RESTART` to the path of an executable that restarts only the disposable test stack and waits for readiness. It restores the synthetic password on success. If a failed run interrupts the password change, reset it with the recovery CLI before retrying. The login limiter may require waiting out the current minute before re-running. The spreadsheet journey uses the locked Python environment to generate the fixture workbook and reopen the export. Set `NEXUS_E2E_AXE` to an installed axe-core script to run browser accessibility assertions.

Run dependency audits with `npm --prefix frontend audit` and `(cd backend && uv audit --locked)`.

## Asset Management API

Use the [API contract](docs/ARCHITECTURE.md#rest-contract) and the OpenAPI schema at `/api/v1/openapi.json`. The endpoints use the existing administrator session and CSRF token. Asset writes return the current version for the next edit.


## Database backups

Run the following against the configured Compose project. On rootless Podman, use the same Docker endpoint as the launcher. The custom-format backup includes administrator records and password hashes. Keep it private.

```sh
umask 077
docker compose exec -T db pg_dump -U postgres -Fc nexus > nexus-backup.dump
pg_restore --list nexus-backup.dump
```

Prepare the standard database roles in an isolated PostgreSQL 18 instance and restore into an empty database. In the following example, `nexus-restore` is a separate Compose project with its own credentials and volume, and only its database service is running.

```sh
docker compose -p nexus-restore exec -T db pg_restore --exit-on-error -U postgres \
  -d nexus < nexus-backup.dump
docker compose -p nexus-restore exec -T db psql -U postgres -d nexus \
  -c 'SELECT version_num FROM alembic_version' \
  -c 'SELECT count(*) FROM assets' \
  -c 'SELECT count(*) FROM asset_activity'
```

Restore to an isolated instance before starting the application. Active sessions are part of the backup. Revoke restored sessions before putting a recovered instance into service.

## Import and export spreadsheets

From **Assets**, choose **Import** to download an XLSX or CSV template or open a previous import. Choose one worksheet and the row containing its column labels. Review the proposed mappings, then validate the preview. Correct category names through the category mapping controls, select an existing asset by code when needed, or skip individual rows. Review before-and-after changes and explicitly approve updates before applying. To process another worksheet, upload the workbook again and select that worksheet.

Asset codes and identifier scopes match the inventory rules. Format identifier cells as text, especially serial numbers with leading zeros and IMEIs. NEXUS accepts Excel integer identifiers only when an explicit zero-padding format preserves the displayed digits and the number fits Excel's precision. Enter dates as XLSX date cells or `YYYY-MM-DD` text. Mapped formula cells and spreadsheet errors must be replaced with literal values. The parser ignores formula caches.

On an existing asset, blank mapped cells preserve saved values. Import adds identifiers to the existing collection. Use a `Clear fields` column with comma-separated field keys for intentional clearing. Examples include `manufacturer`, `description`, and `spec.ram_gb`. Use `identifiers` to replace the entire identifier collection with the values in that row, or remove it when the row contains no identifiers. Category specification columns use `Spec: <label>` in the template. Supported field keys and profile rules are in the [API contract](docs/ARCHITECTURE.md#spreadsheet-transfers).

**Strict import** applies the batch only after unresolved rows are corrected or explicitly skipped. **Import valid rows** can apply the eligible rows and report the others. If the browser disconnects while applying, reopen the import history to check the saved result. Both modes record changes in Asset Activity. Error reports use the original worksheet and row numbers.

From **Assets → Export**, choose all active assets, the current filters, selected records, or archived assets. XLSX preserves identifiers as text and includes date and currency formatting. CSV writes Unicode text as UTF-8 with a BOM and prefixes spreadsheet-sensitive text with a single apostrophe. Enable **Restore escaped text in a CSV exported from NEXUS** when re-importing a NEXUS CSV. Spreadsheet editors may reinterpret identifier text if a CSV is opened directly. Use XLSX when editing identifiers in Excel.

The default upload limit is 12 MiB. Set `NEXUS_IMPORT_UPLOAD_MIB` to 1–25 in the private `.env` to change it. The worksheet limits are 10,000 imported rows, 48 columns, 12 worksheets, 500,000 workbook cells, and 64 MiB expanded. Open upload drafts expire after 24 hours.
