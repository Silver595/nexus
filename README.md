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

## Synthetic development on Windows

From the checkout, run the launcher in an interactive PowerShell terminal. Docker Desktop must be installed with the Linux engine selected. The launcher starts Docker Desktop if needed. Git for Windows supplies OpenSSL for first-run certificate creation.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\nexus-dev.ps1
```

Open `http://127.0.0.1:8081`. The command starts the existing isolated `nexus-dev-win` project, runs migrations, and checks the app and vault. It prompts for administrator and vault setup on first use. Save the vault's recovery shares and operator token in protected custody when displayed. After a vault restart, the same command prompts for the existing unseal shares. Ordinary restarts reuse the administrator and named volumes.

Use `-CheckConfig` to inspect mounts and the port. Use `-Port` if another application binds 8081, and `-Project` to select another isolated development project. Automation can use `-SkipAdmin` to start the containers without the interactive administrator and vault steps.

## Flexible categories and stock

Choose individual or quantity tracking when creating a category. Use **Edit** on a category to configure optional or required fields, their display order and validation limits. A retired field stays visible on records that already hold its value. Existing specification profiles and individually tracked custody continue to work.

For stock, create a location in **People → Reference data**, then create a stock record with an item key and that location. Create one record per category, item key and location. A new record starts at zero. Use **Record movement** on the detail page to post additions, withdrawals, signed adjustments or transfers. Transfers require the same category, item key and condition at a different location. Record corrections as new adjustments. Empty the balance before archiving a stock record.

The V0.6 workbook workflow maps typed category fields, locations, custody and stock without rebuilding the source into a NEXUS template. See the [synthetic workbook walkthrough](docs/WORKBOOK_IMPORT.md) for the controls, reconciliation steps and export limits.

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

From **Assets**, choose **Import** to upload XLSX or CSV, download a legacy template or open a previous import. Select the worksheets that contain operational inventory, read their headers and review every mapping. Validate the selected worksheets together. Correct category aliases, choose an existing asset code when needed, or skip individual rows. Review before-and-after changes and explicitly approve updates before applying.

Asset codes and identifier scopes match the inventory rules. Format codes and identifiers as text, especially serial numbers with leading zeros and IMEIs. NEXUS accepts Excel integer identifiers only when an explicit zero-padding format preserves the displayed digits and the number fits Excel's precision. Enter dates as XLSX date cells or `YYYY-MM-DD` text. Formula expressions are never evaluated. On an XLSX worksheet, you can explicitly opt in to saved formula values. Formulas without a usable saved result and spreadsheet errors are rejected.

On an existing asset, blank mapped cells preserve saved values. Import adds identifiers to the existing collection. Use a `Clear fields` column with comma-separated field keys for intentional clearing. Examples include `manufacturer`, `description`, and `spec.ram_gb`. Use `identifiers` to replace the entire identifier collection with the values in that row, or remove it when the row contains no identifiers. Category specification columns use `Spec: <label>` in the template. Supported field keys and profile rules are in the [API contract](docs/ARCHITECTURE.md#spreadsheet-transfers).

**Strict import** applies the batch only after unresolved rows are corrected or explicitly skipped. **Import valid rows** can apply the eligible rows and report the others. If the browser disconnects while applying, reopen the import history to check the saved result. Both modes record changes in Asset Activity. Error reports use the original worksheet and row numbers.

From **Assets → Export**, choose all active assets, current filters, selected records, or archived assets. Choose an inventory report, an import-compatible workbook or the legacy template layout. XLSX preserves identifiers as text and includes date and currency formatting. CSV writes Unicode text with a BOM and apostrophe-escapes spreadsheet-sensitive text. Enable **Restore escaped text in a CSV exported from NEXUS** when re-importing that CSV. Use XLSX when editing identifiers in Excel.

The default upload limit is 12 MiB. Set `NEXUS_IMPORT_UPLOAD_MIB` to 1–25 in the private `.env` to change it. The worksheet limits are 10,000 imported rows, 48 columns, 12 worksheets, 500,000 workbook cells, and 64 MiB expanded. Open upload drafts expire after 24 hours.

## Credential vault

Start with `./nexus`. OpenBao runs in server mode on a private Compose network. Its sealed, uninitialized, and unavailable states leave sign-in, inventory, and spreadsheet transfers usable. The local HTTP workspace is for synthetic credentials. Use an HTTPS reverse proxy, an HTTPS `NEXUS_ORIGIN`, and `NEXUS_VAULT_MODE=production` for real credentials.

Use an interactive terminal for first-time setup. Run initialization once. Place the displayed unseal shares and initial operator token into independently protected custody before continuing.

```sh
./nexus vault-status
./nexus vault-init
./nexus vault-unlock
./nexus vault-configure
```

Repeat `vault-unlock` for the configured threshold of independent shares, including after a vault restart. `vault-configure` prompts for an operator token and provisions policy, KV versioning and the application identity. Repeat it before the 30-day AppRole SecretID expires to rotate the application identity. Manage the initial root token under your operator recovery procedure. Application startup never initializes or unseals the vault.

**Credentials** supports metadata search, password confirmation for two-minute access, individual reveal and clipboard retrieval, versioned replacement, asset links, archival, and history. A pending vault write can be checked on its detail page. If no write is visible, re-enter the pending fields to resume. A version mismatch requires examining the paired recovery checkpoint. The **Check vault references** action reports missing and unlinked records for operator review.

The launcher reads `.env` and uses the fixed `nexus` project. It removes inherited `NEXUS_*` and `COMPOSE_*` overrides before invoking Compose. To use a disposable PostgreSQL database, vault and loopback ports, explicitly choose a separate environment file and project.

```sh
./nexus --test nexus-test-local /secure/path/test.env start
```

Set different `NEXUS_PORT` and `NEXUS_DEV_DB_PORT` values in the test file. Its vault configuration permits synthetic credentials only.

### Paired backup and restoration

Use a protected destination and prevent application writes throughout the checkpoint. Stop the app service with `docker compose stop app` while PostgreSQL and the unlocked vault are running. Take the PostgreSQL custom-format dump described above. Take an [OpenBao Raft snapshot](https://openbao.org/docs/commands/operator/raft/#snapshot-save) with an authorized operator token supplied in an interactive vault shell. Copy the snapshot out with `docker compose cp` and remove the temporary copy from the container. Record the timestamp and checksums for both artifacts. Restart the app after the checkpoint. Archive the separately protected, HMAC-redacted audit file at `/bao/file/audit.jsonl` under your audit-retention policy. The Raft snapshot preserves secrets and audit configuration. The file audit log has its own lifecycle.

For the default Compose project, this saves the Raft snapshot without passing the token on a command line. Run it from the repository in an interactive Bash shell and move the resulting file to the protected checkpoint location.

```bash
(
  set -euC -o pipefail
  umask 077
  read -r -s -p 'OpenBao operator token: ' operator_token
  printf '\n'
  printf '%s\n' "$operator_token" | docker compose exec -T vault sh -c \
    'IFS= read -r BAO_TOKEN; export BAO_TOKEN; exec bao operator raft snapshot save /tmp/nexus-checkpoint.snap'
  docker compose exec -T vault cat /tmp/nexus-checkpoint.snap > nexus-vault.snap
  docker compose exec -T vault rm /tmp/nexus-checkpoint.snap
)
```

Restore the paired dump and snapshot to an isolated Compose project. The [Raft restore command](https://openbao.org/docs/commands/operator/raft/#snapshot-restore) supports restoring into a newly initialized replacement vault with `-force` when its current seal keys differ. Stream the snapshot into the replacement vault with `docker compose exec -T vault sh -c 'umask 077; cat > /tmp/restore.snap' < nexus-vault.snap` so the container can read the private file. Obtain the original checkpoint's unseal shares from independent custody. Unseal the restored vault with those shares, reissue the AppRole identity, revoke restored NEXUS sessions, and check the credential links, history, and vault references before enabling access. A metadata-only pending operation can be reconciled or resumed. Keep unseal and operator recovery material separate from both backup artifacts.

## People and allocation

Open **People** to manage the directory and **Reference data** to maintain departments, designations, and location hierarchies. Add assignments from a person or an asset. Asset details show the holder and dates and let you return or transfer the asset. Return damaged assets to maintenance. From a person, use **Bulk assign** or **Bulk return** to review up to 50 assets before choosing strict or valid-only execution.

Use **Import people** for XLSX and UTF-8 CSV templates, worksheet and header selection, review, results and error reports. Keep person codes formatted as text and identify existing people by code. Use active reference names and full location paths such as `Office / Floor / Room`. Blank cells preserve existing values on an update. The directory exports its filtered results, and **Allocation reports** downloads current, historical, returned, department, expected or overdue records as XLSX or CSV. Use a person's report link to export their handover and returns.

## Software licenses

Open **Licenses → Software catalog** to add a publisher and product, with an optional edition or plan and product version. Add an entitlement with an internal reference, license type, allocation model and purchased capacity. Leave purchased quantity blank for an unmetered entitlement. Enter costs as exact decimals with a three-letter currency code.

Assign a user-based entitlement to an active person or a device-based entitlement to an active individual asset. Use **Reassign** to transfer an assignment in one operation and **Revoke** to release capacity. Use **Record renewal** to save new terms and retain the previous terms. The expiry and renewal filters use a 30-day window. Revoke active assignments before archiving an entitlement. Archive a product after its active entitlements have been archived.

To link a key, first create a **Software license** credential under **Credentials**. Select that credential when editing the entitlement. Use the linked credential's password-confirmed reveal and copy controls for the key.

**Import** reviews one current worksheet or CSV at a time. Download a template, create the referenced catalog products, and map the entitlement reference, publisher, product name, edition, and product version. Use a consistent internal reference across renewals. Blank mapped cells preserve saved values. Resolve duplicate references during preview and approve updates before applying. Remove historical worksheets and all keys and activation secrets from the file before uploading. Use the XLSX or CSV export buttons to download the current filter results as metadata. When re-importing a NEXUS CSV export, enable the option to restore escaped text.
