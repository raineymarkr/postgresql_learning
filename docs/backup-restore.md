# PostgreSQL backup and restore

The seed bank database contains the append-only seed ledger, propagation and planting records, and potentially private locations and recipient details. A tracking CSV is not a restorable backup.

## Rehearse without pilot data

From the repository root, with the local backend Python environment and PostgreSQL tools on PATH:

~~~powershell
backend/.venv/Scripts/python.exe database/tests/run_isolated.py --backup-rehearsal
~~~

This command creates an isolated PostgreSQL instance, populates synthetic records, and uses `pg_dump` and `pg_restore` to restore a custom-format archive into a new database in that instance. It compares all seed-bank tables, views and identity sequence state, checks that PostGIS works, and tests the restored access and ledger balance as a non-owner login. It does not connect to the configured pilot database. The synthetic archive is in the temporary cluster directory reported by the runner.

This rehearsal covers logical database recovery. It does not prove recovery on another host, recovery of separately managed browser accounts, or recovery after an actual outage.

## Back up an authorized database

Use a PostgreSQL client that supports the source server version. Supply the authorized host, port, login and database explicitly, and choose a new filename in approved private storage:

~~~powershell
pg_dump -h SOURCE_HOST -p SOURCE_PORT -U BACKUP_LOGIN -Fc --file seedbank-YYYY-MM-DD.dump SOURCE_DB
pg_restore --list seedbank-YYYY-MM-DD.dump
~~~

Back up the full database, not just the ledger or selected tables. The custom archive contains schema, data, and identity sequences. Restrict access to the archive as you would to the database; keep a protected copy separate from the running server. Let PostgreSQL prompt for credentials or use an approved local password mechanism; do not put passwords in this guide, the repository, or command history.

Record the server and PostGIS versions, migration level, backup date, who can recover the backup, and the retention decision. PostgreSQL cluster-level roles and Flask application configuration are managed separately. Keep a protected copy of the account mapping and deployment configuration outside Git; do not reuse signing keys unnecessarily when restoring into a rehearsal environment.

## Restore to a separate environment

1. Select a separate recovery instance with compatible PostgreSQL and PostGIS installed. Confirm the destination host and database. Create an empty database under the intended restore owner and provision a separate non-owner app login. Do not restore over the running database.
2. Restore without replaying source ownership or grants. Use a trusted archive and stop on errors:

   ~~~powershell
   pg_restore -h RECOVERY_HOST -p RECOVERY_PORT -U RESTORE_OWNER --exit-on-error --single-transaction --no-owner --no-acl -d EMPTY_RECOVERY_DB seedbank-YYYY-MM-DD.dump
   ~~~

3. Reapply privileges for the actual recovery app role using grants that match the restored schema version. For a database through migration 023 with the standard `seedbank_dev_app` role provisioned, run [the development grant script](../database/permissions/dev.sql) as the owner:

   ~~~powershell
   psql -X -v ON_ERROR_STOP=1 -h RECOVERY_HOST -p RECOVERY_PORT -U RESTORE_OWNER -d EMPTY_RECOVERY_DB -f database/permissions/dev.sql
   ~~~

4. Compare records and balances with the source or its backup manifest. Trace a sample lot from intake through propagation, distributions, plantings and observations. Confirm the app can connect as the non-owner login, a valid write works, and ledger mutations and unauthorized browsing remain denied. Use synthetic or approved test records for any write checks.
5. Record the recovery duration and problems found. Keep the running system unchanged until a steward and maintainer have reviewed the recovery result and authorized a cutover.

Backups after migration 020 contain browser password hashes and invitation digests. Keep backups private. The session signing key is separate from the database; rotate it after a compromise.

From migration 021, backups also contain private message bodies, notifications, and recovery code digests. Restrict access to backup operators; the archive itself does not encrypt message content.

From migration 022, backups also contain normalized profile pictures and message read state.

From migration 023, backups also contain private conversation controls, report reasons, and steward resolution records. Reapply [shared grants](../database/permissions/app.sql) with `-v app_role=seedbank_prod_app` (or the actual production role) when restoring production.
