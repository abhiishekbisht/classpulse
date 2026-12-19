# Backup and disaster recovery

1. Use the super-admin Storage panel to create a PostgreSQL archive after recent password and MFA verification. Record its SHA-256 and timestamp. Confirm archive readability and store the dump and metadata together in restricted, encrypted storage.
2. Take a coordinated copy of private outputs and evidence, recordings, policy revisions, and required deployment settings. Capture the release commit, migration version and registered model SHA-256 values. Configure recovery access to camera secrets using the institution’s approved secret store.
3. Provision a disposable database ending in `_test` on an authorized PostgreSQL host. Run the application’s `verify_backup_restore` helper with the archive from the same database host. It compares the checksum when a sidecar is present and wraps restore in a single transaction.
4. Compare source and target entity counts and representative timetable, presence, report, audit and backup metadata. Validate JSON, CSV, PDF and evidence against the restored session references. Exercise an authorized authentication flow and compare policy revisions before reopening access.
5. Preserve the original data and backups until the institution approves cutover and validates rollback. The routine retention preview is available separately and runs with deletion disabled by default.

The local suite executed `pg_dump`, archive inspection and `pg_restore` against `classpulse_test`, verified the restored administrative table, and checked storage retention. Institutional recovery timing, independent off-host copy verification, and the target recovery point remain pending.
