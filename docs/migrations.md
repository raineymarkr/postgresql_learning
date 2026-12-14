# Upgrading a deployed database after 023

Never rerun the initial installer over a deployed database. The maintainer must separately authorize and perform an upgrade. For development, use the isolated runner or the guarded development upgrade.

## Preflight and first adoption

1. Record the currently serving application release and take and verify an encrypted backup following [backup and restore](backup-restore.md). Rehearse on a disposable clone first. Keep the new application stopped until the schema and permissions are ready.
2. Verify the database name, that the login owns the sandbox schema, and that PostGIS is present. For an untracked database, compare its schema-only dump with the exact deployed release's 000–023 schema under the same PostgreSQL version (ignore ownership and ACLs in the comparison, then check them separately). Resolve discrepancies before proceeding. The runner's catalog checks are landmarks, not a schema checksum.
3. On a genuinely untracked 023 baseline, run the following as the maintainer, after review. Replace host and DB/owner with the intended target. This example uses a disposable target and omits production credentials:

   ~~~powershell
   psql -X -h 127.0.0.1 -p REHEARSAL_PORT -U REHEARSAL_OWNER -d REHEARSAL_DB -v target_db=REHEARSAL_DB -v adopt_023=1 -f database/migrate.sql
   ~~~

4. The runner serializes changes under the existing migration advisory lock. It records 000–023 as adopted (not re-executed), records the new migrations, checks continuity, and prints the resulting version. For subsequent runs omit the adoption variable; rerunning a currently supported version skips applied changes. On any error the current transaction rolls back. Stop and diagnose rather than manually editing the journal.
5. Reapply the environment's matching grant script as owner. For production, use [production.sql](../database/permissions/production.sql) with the explicit runtime role and then [audit_runtime.sql](../database/permissions/audit_runtime.sql) as the actual runtime login. The runtime role does not get access to the journal. Grant application is a separate transaction; if it fails, repair grants before starting the new application, not by resetting data.

| Version | Dependency and compatibility |
| --- | --- |
| 024 | Reviewed 000–023 baseline. Adds owner-only tracking; does not change application data. |
| 025 | 024 and existing accounts from 020. Adds optional profiles linked by username; no backfill or changes to existing accounts. The previous release does not use this table. |

Application rollback is not database rollback. An older build that ignores these additive changes may run against the newer schema, after rehearsal; restoring an earlier database snapshot is a separate operation that can lose later writes. Never use a destructive down migration for routine rollback.
