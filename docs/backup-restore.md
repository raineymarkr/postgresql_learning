# PostgreSQL backup and restore

The database contains private location and recipient records, password hashes, invitation and recovery digests, private messages, reports, and profile pictures. A tracking CSV is not a restorable backup. The custom-format PostgreSQL archive **is not encrypted**.

## Rehearse without pilot data

From the repository root, with Python requirements and PostgreSQL/PostGIS tools installed:

~~~powershell
python database/tests/run_isolated.py --production-sql-rehearsal --backup-rehearsal
~~~

The production rehearsal runs the real provisioning and installation SQL in a new temporary PostgreSQL cluster, authenticates as separate owner and runtime logins, checks effective grants and the ledger, dumps as the owner, and restores into another database. The development rehearsal exercises its separate backup flow. Both compare records, views and sequences; neither touches the running PostgreSQL service. Production rehearsal archives contain synthetic data only.

## Back up an authorized production database

Use a client compatible with the source server and confirm host, port and database explicitly. Use a protected destination on an encrypted Windows volume (for example, BitLocker) or an approved encrypted backup destination. Keep an additional encrypted copy off-host, and protect encryption recovery keys separately. Encrypt before moving data off the protected volume; remember that decrypted staging files, archive lists and snapshots can also expose data. A directory ACL does not replace encryption.

~~~powershell
$dump = 'E:\DeowningProduction\backups\seedbank_prod-YYYY-MM-DD.dump'
if (Test-Path -LiteralPath $dump) { throw 'Choose a new backup path.' }
pg_dump -h localhost -p 5432 -U seedbank_prod_owner -d seedbank_prod -Fc -f $dump
if ($LASTEXITCODE -ne 0) { throw 'Dump failed; do not treat the output as a backup.' }
pg_restore --list $dump
if ($LASTEXITCODE -ne 0) { throw 'Invalid or unreadable dump.' }
~~~

Use an NTFS ACL on `config`, `backups` and decrypted staging areas. Disable inheritance where it includes broad principals, remove broad explicit entries, and verify with `icacls`. Limit backups to authorized backup operators and administrators; the DeOwning service needs read access to its config, not to backups. Restrict database passwords, the production dotenv file, signing keys, and any PostgreSQL password file separately. Do not put secrets in arguments, transcripts, Git, or shared log directories. Prefer psql prompts or a private password file and never leave a global password set across different DB roles.

Record the release commit/migration level, server and PostGIS versions, archive integrity and retention. PostgreSQL roles and memberships are **cluster-wide** and not recreated by a per-database dump: securely document only the required role definitions, not plaintext passwords. Do not blindly replay cluster globals onto a shared instance. Store app configuration and signing keys separately from the database archive; use a distinct signing key on recovery rehearsal sites. If the production signing key is compromised, rotate it, which invalidates signed sessions. Rotate compromised DB credentials independently.

## Restore to a separate environment

Restore only a trusted, reviewed archive on a compatible PostgreSQL/PostGIS instance. Do not use `pg_restore --clean` or `--create`, and do not restore over the running database. Do not run the schema installer over a restore target.

1. Provision a fresh, non-serving database owned by the intended restore owner and a distinct unprivileged runtime login with no memberships. Use dedicated roles on a separate instance or verify any pre-existing roles without changing unrelated memberships or databases.
2. Install matching PostGIS into the empty target as a privileged extension administrator. On the rehearsed PostgreSQL/PostGIS installation, a non-superuser database owner could **not** install PostGIS. Keep the extension owned by the administrator, not by the runtime role. Record `SELECT postgis_full_version();` on source and target. See [PostgreSQL extension privileges](https://www.postgresql.org/docs/current/sql-createextension.html).
3. The current production database stores application objects under `sandbox`, and the PostGIS extension manages `public`. Restore the application schema/data as the **non-superuser database owner**; restore the archive entry for PostGIS custom SRIDs as the **extension administrator**. The standard PostGIS definitions and CRS rows already exist after extension installation. Do not restore public definitions over them. First inspect the archive list: this procedure covers the repository's `sandbox` schema and PostGIS `public.spatial_ref_sys` configuration rows. Extra schemas, large objects, other extensions or additional extension configuration tables require a separate restore plan before cutover. The schema filter restores the contents, not the schema declaration; create the empty schema as the restore owner.

   ~~~powershell
   $recovery = 'seedbank_prod_recovery'
   $list = 'E:\DeowningProduction\backups\postgis-data.list'
   $toc = pg_restore --list $dump
   if ($LASTEXITCODE -ne 0) { throw 'Cannot read archive catalog.' }
   $srids = @($toc | Where-Object { $_ -match '^\d+;.*\bTABLE DATA public spatial_ref_sys\b' })
   if ($srids.Count -ne 1) { throw 'Review PostGIS archive entries before restoring.' }
   $srids | Set-Content -Encoding ascii -LiteralPath $list

   psql -X -v ON_ERROR_STOP=1 -h RECOVERY_HOST -p RECOVERY_PORT -U RESTORE_OWNER -d $recovery -c "CREATE SCHEMA sandbox"
   if ($LASTEXITCODE -ne 0) { throw 'Could not create the empty application schema.' }

   pg_restore -h RECOVERY_HOST -p RECOVERY_PORT -U EXTENSION_ADMIN --exit-on-error --single-transaction --no-owner --no-acl --use-list $list -d $recovery $dump
   if ($LASTEXITCODE -ne 0) { throw 'PostGIS data restore failed.' }
   pg_restore -h RECOVERY_HOST -p RECOVERY_PORT -U RESTORE_OWNER --exit-on-error --single-transaction --no-owner --no-acl --schema=sandbox -d $recovery $dump
   if ($LASTEXITCODE -ne 0) { throw 'Application restore failed.' }
   ~~~

4. Reapply the release's [production grants](../database/permissions/production.sql) as the restore owner, then run the [effective privilege audit](../database/permissions/audit_runtime.sql) as the actual runtime login. Keep the recovery database off the public application until verification. Example:

   ~~~powershell
   psql -X -v ON_ERROR_STOP=1 -v app_role=seedbank_prod_app -h RECOVERY_HOST -p RECOVERY_PORT -U RESTORE_OWNER -d $recovery -f database/permissions/production.sql
   if ($LASTEXITCODE -ne 0) { throw 'Production grants failed.' }
   psql -X -h RECOVERY_HOST -p RECOVERY_PORT -U seedbank_prod_app -d $recovery -f database/permissions/audit_runtime.sql
   if ($LASTEXITCODE -ne 0) { throw 'Effective privileges failed.' }
   ~~~

5. Compare counts, balances, sample histories, identity sequence state, schema ownership, and custom SRIDs to source or the backup manifest. Confirm the app works under the runtime login and ledger modifications are denied. Use synthetic/approved records for writes. The script's production login only accepts the dedicated production database name, so test app startup for a renamed restore using a separate rehearsal instance/configuration, not by pointing the live service there. Record the time and unresolved checks before authorizing any cutover.

The extension configuration restore, application restore, and production ACL transaction are separate stages. If a stage fails, stop and record which stages committed; do not replay the entire run over committed objects. For a fresh retry use a different empty recovery database or have the administrator assess the partial restore and resume only a verified missing stage. Do not automate drops. See [pg_restore transaction and filtering options](https://www.postgresql.org/docs/current/app-pgrestore.html).
