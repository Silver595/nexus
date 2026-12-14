#!/usr/bin/env bash
set -euo pipefail

psql --no-psqlrc --quiet --set ON_ERROR_STOP=1 --single-transaction \
    --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --file=- <<'SQL'
\getenv migrator_password NEXUS_DB_MIGRATOR_PASSWORD
\getenv runtime_password NEXUS_DB_RUNTIME_PASSWORD
SET LOCAL log_min_error_statement = 'panic';
SET LOCAL log_min_duration_statement = -1;
SET LOCAL log_statement = 'none';
CREATE ROLE nexus_migrator LOGIN PASSWORD :'migrator_password';
CREATE ROLE nexus_app LOGIN PASSWORD :'runtime_password';
ALTER DATABASE nexus OWNER TO nexus_migrator;
REVOKE ALL ON DATABASE nexus FROM PUBLIC;
GRANT CONNECT ON DATABASE nexus TO nexus_app;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SQL
