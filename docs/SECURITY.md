# Security

Milestone A separates bootstrap, schema ownership, and application database access. The runtime role gets connection and schema access plus read access to the migration revision. Later migrations grant only the product table privileges needed for the new feature. Database traffic stays on the Compose network unless the local development override is enabled. Store database passwords in a private local .env or use the deployment's secret configuration. Readiness responses expose only availability.

Serve non-local instances behind a TLS reverse proxy, set the public HTTPS origin explicitly, and bind application and database ports to private interfaces. Authentication, sessions, CSRF protection, and login throttling enter in Milestone B. Export backups only to private storage and rehearse restoration into a fresh isolated PostgreSQL instance before keeping operational data.

The Milestone A test on PostgreSQL 18.7 verified the runtime role's CONNECT, schema USAGE, and revision-table SELECT grants. It also verified the absence of database CREATE and TEMP, schema CREATE, revision-table writes, and membership in the migration role. The application ran as UID 10001. The [verification record](BACKLOG.md#milestone-a-verification) includes the dependency audits and the startup error and redaction checks.
