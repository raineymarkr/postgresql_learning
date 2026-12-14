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
| 026 | 025 and Divlab from 018. Adds optional request details and category relationships, seeds the initial category vocabulary, and keeps existing day-based deadlines intact. Reapply matching app grants before starting the new application. |
| 027 | 026 and Divlab offers from 018. Adds participation state and optional completion information. Existing selected offers become invitations, not confirmed participation. The original selection ID remains as historical evidence. Reapply the grants to enable new actions and remove runtime writes to the old selection column. |
| 028 | 026–027 plus the existing notification inbox. Adds category subscriptions, two opt-in preference flags defaulting to off, and distinct explained notification types. Existing notifications remain unchanged. |
| 029 | Divlab requests from 018. Adds a nullable parent foreign key and an index for follow-up lookups. Existing requests remain unlinked. A parent must have a lower ID than its child, preventing self-links and cycles. The runtime role may set the parent on insert, but cannot rewrite it. |
| 030 | Divlab requests and participation. Adds Report Back contributions with per-author visibility and redaction. Existing closing summaries are not copied or made more visible. |
| 031 | Accounts and Divlab. Adds private projects, membership, threads and request links. No data backfill. |
| 032 | 031 plus the existing inbox. Adds default-off project subscription flags and membership-scoped, deduplicated update/reply alerts. Older builds do not know the new alert kinds; use matching code and grants. |
| 033 | Projects, seed lots and tool catalog. Adds typed many-to-many resource links. Linking does not change inventory or visibility of the linked record. |
| 034 | Divlab categories, subscriptions and prior request metadata. Adds an explicit skill/service-area vocabulary, voluntary subscriptions and request tags. Seeds initial vocabulary only; no member is auto-subscribed, no profile is backfilled, and no alerts are replayed. |

Older application versions do not recognize the new alert kinds; use the new
application with 028 rather than rolling back a serving inbox that already
contains them. Do not delete alerts or alter subscriptions to force rollback.

Do not use an older application build to operate Divlab after posting requests
with precise deadlines: older code does not enforce those deadlines. Keep the
new build in service or suspend Divlab writes while rolling back. No data
translation or rollback is performed automatically.

After 027, do not roll back to a build that operates Divlab through the
single-selection column. Its view omits new participation states and, with
current grants, its selection writes are no longer authorized. Suspend
Divlab writes before any such app-only rollback.

Application rollback is not database rollback. An older build that ignores these additive changes may run against the newer schema, after rehearsal; restoring an earlier database snapshot is a separate operation that can lose later writes. Never use a destructive down migration for routine rollback.
