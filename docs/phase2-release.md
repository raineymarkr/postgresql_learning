# DeOwning Phase 2 release candidate

**Source baseline:** deployed commit `d3625ad`, untracked schema 023.
**Candidate:** `phase2-v1.0.0-rc1`, schema 034. This is an operator runbook, not
authorization for an automated deployment. Use an elevated PowerShell where
required, with PostgreSQL 19/PostGIS and psql tools on PATH. Do not paste or echo
database passwords or signing keys. The deployed root config, Windows service
identity, port 5090 and existing Nginx root proxy are retained unchanged.

## 1. Prepare immutable release and protected backup paths

Use a new release directory and restrict config/backup access with NTFS ACLs on
encrypted storage. Follow [backup protection](backup-restore.md). Do not put
backups or configuration in the release archive. Commands below assume the
administrator has first confirmed these paths, roles and ports on the server.

~~~powershell
$ErrorActionPreference = 'Stop'
function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed (exit $LASTEXITCODE)." }
}
$repo = 'E:\seedbank'
$base = 'E:\DeowningProduction'
$config = "$base\config\production-root.env"
$tag = 'phase2-v1.0.0-rc1'
$owner = 'seedbank_prod_owner'
$app = 'seedbank_prod_app'
$prod = 'seedbank_prod'
$stamp = Get-Date -Format yyyyMMdd-HHmmss
$backup = "$base\backups\phase2-$stamp"
$commit = Invoke-Checked git @('-C', $repo, 'rev-parse', '--verify', "$tag^{commit}")
$release = "$base\releases\$commit"
if (Test-Path -LiteralPath $release) { throw 'Release directory already exists.' }
if (Test-Path -LiteralPath $backup) { throw 'Backup directory already exists.' }
New-Item -ItemType Directory -Path $backup,$release | Out-Null
# Verify inherited ACLs and encrypted storage before continuing.
icacls $backup
Invoke-Checked git @('-C', $repo, 'archive', '--format=zip', "--output=$backup\release.zip", $commit)
Expand-Archive -LiteralPath "$backup\release.zip" -DestinationPath $release
Set-Location $release
.\scripts\install-production.ps1 -BuildOnly
~~~

Do not use the initial production installer or bootstrap a new steward.
`production-root.env` already supplies `DEOWNING_PUBLIC_HOST=deowning.org`
and an explicit empty `DEOWNING_URL_PREFIX=`. No new config keys or Nginx
includes are required. Keep the same signing key, roles, database and service
identity. Copy the config as a protected file, not into terminal output.

~~~powershell
Copy-Item -LiteralPath $config -Destination "$backup\production-root.env"
icacls "$backup\production-root.env"
$oldDirectory = Invoke-Checked nssm @('get', 'DeOwning', 'AppDirectory')
$oldParameters = Invoke-Checked nssm @('get', 'DeOwning', 'AppParameters')
@{directory = $oldDirectory; parameters = $oldParameters} | ConvertTo-Json |
    Set-Content -Encoding utf8 -LiteralPath "$backup\nssm-release.json"
$src = @('-h','localhost','-p','5432','-U',$owner,'-d',$prod)
Invoke-Checked pg_dump ($src + @('-Fc','-f',"$backup\rehearsal-source.dump"))
Invoke-Checked pg_restore @('--list',"$backup\rehearsal-source.dump")
Get-FileHash -Algorithm SHA256 "$backup\rehearsal-source.dump"
~~~

## 2. Rehearse the restored database and exact baseline

First run the synthetic release suite from the source checkout. This does not
use the production server or its credentials:

~~~powershell
Set-Location E:\seedbank
python -m unittest discover -s backend/tests
if ($LASTEXITCODE) { throw 'Unit tests failed.' }
python database/tests/run_isolated.py --production-sql-rehearsal --backup-rehearsal --browser-rehearsal msedge --nginx-bin E:/server/nginx/nginx.exe
if ($LASTEXITCODE) { throw 'Isolated rehearsal failed.' }
~~~

For the protected backup rehearsal, use an **independent instance** with
PostgreSQL 19 and compatible PostGIS, listening only on `127.0.0.1:55490`.
Have its administrator initialize it separately (distinct data directory and
passwords), with fresh logins named `seedbank_prod_owner` and
`seedbank_prod_app`, neither a superuser nor a member of another role. Do not
restore cluster-global roles. If that port is not your rehearsal cluster,
stop. The next commands are for the authenticated rehearsal cluster only.
Input its administrator login when prompted by the command sequence variables.

~~~powershell
$rehearsal = @('-h','127.0.0.1','-p','55490')
$admin = 'postgres' # Change if the rehearsal administrator uses another login.
$reviewDb = 'phase2_restore_check'
$baselineDb = 'phase2_exact_023'
# Confirm this matches the separate rehearsal data directory you provisioned.
Invoke-Checked psql (@('-X') + $rehearsal + @('-U',$admin,'-d','postgres','-c','SHOW data_directory;'))
foreach ($db in @($reviewDb,$baselineDb)) {
    Invoke-Checked createdb ($rehearsal + @('-U',$admin,'-O',$owner,'-T','template0',$db))
    Invoke-Checked psql (@('-X','-v','ON_ERROR_STOP=1') + $rehearsal + @('-U',$admin,'-d',$db,'-c','CREATE EXTENSION postgis'))
}
$legacy = "$backup\baseline-023"
New-Item -ItemType Directory -Path $legacy | Out-Null
Invoke-Checked git @('-C',$repo,'archive','--format=zip',"--output=$backup\baseline.zip",'d3625ad','database')
Expand-Archive -LiteralPath "$backup\baseline.zip" -DestinationPath $legacy
Invoke-Checked psql (@('-X','-v',"target_db=$baselineDb",'-v',"owner_role=$owner",'-v',"app_role=$app") +
    $rehearsal + @('-U',$owner,'-d',$baselineDb,'-f',"$legacy\database\install_production.sql"))
$dump = "$backup\rehearsal-source.dump"
$toc = Invoke-Checked pg_restore @('--list',$dump)
$srid = @($toc | Where-Object { $_ -match '^\d+;.*\bTABLE DATA public spatial_ref_sys\b' })
if ($srid.Count -ne 1) { throw 'Review the PostGIS archive catalog.' }
$srid | Set-Content -Encoding ascii -LiteralPath "$backup\postgis-data.list"
Invoke-Checked psql (@('-X','-v','ON_ERROR_STOP=1') + $rehearsal + @('-U',$owner,'-d',$reviewDb,'-c','CREATE SCHEMA sandbox'))
$flags = @('--exit-on-error','--single-transaction','--no-owner','--no-acl')
Invoke-Checked pg_restore ($rehearsal + @('-U',$admin,'-d',$reviewDb) + $flags + @('--use-list',"$backup\postgis-data.list",$dump))
Invoke-Checked pg_restore ($rehearsal + @('-U',$owner,'-d',$reviewDb) + $flags + @('--schema=sandbox',$dump))
$ddl = @('--schema-only','--schema=sandbox','--no-owner','--no-acl','--restrict-key=Phase2Compare')
foreach ($db in @($reviewDb,$baselineDb)) {
    Invoke-Checked pg_dump ($rehearsal + @('-U',$owner,'-d',$db) + $ddl + @('-f',"$backup\$db.sql"))
}
if ((Get-FileHash "$backup\$reviewDb.sql").Hash -ne (Get-FileHash "$backup\$baselineDb.sql").Hash) {
    throw 'Restored DDL does not match d3625ad. Reconcile differences before proceeding.'
}
Invoke-Checked psql (@('-X','-v',"app_role=$app") + $rehearsal + @('-U',$owner,'-d',$reviewDb,'-f',"$legacy\database\permissions\production.sql"))
Invoke-Checked psql (@('-X','-v',"target_db=$reviewDb",'-v','adopt_023=1') +
    $rehearsal + @('-U',$owner,'-d',$reviewDb,'-f',"$release\database\migrate.sql"))
Invoke-Checked psql (@('-X','-v',"app_role=$app") + $rehearsal + @('-U',$owner,'-d',$reviewDb,'-f',"$release\database\permissions\production.sql"))
Invoke-Checked psql (@('-X') + $rehearsal + @('-U',$app,'-d',$reviewDb,'-f',"$release\database\permissions\audit_runtime.sql"))
~~~

Compare ledger balances, counts and existing account IDs with the backup.
Stop if PostGIS versions, effective permissions, or the intended 023 baseline
disagree. This DDL diff covers application schema; ownership, grants, and any
additional archive objects must be reviewed separately. Never point the live
service at the rehearsal instance. Keep copies subject to backup retention.

## 3. Maintenance window and live activation (manual only)

Announce a write freeze. Stop **only** DeOwning, verify port 5090 is closed,
and ensure there are no other writers before taking the final backup. Repeat
the schema comparison using the final dump restored into a fresh rehearsal
database if the schema changed or the earlier backup is not representative.
Check a live schema-only dump against the verified baseline before adoption.
Do not run the script if this is not the untracked 023 database.

~~~powershell
Invoke-Checked nssm @('stop','DeOwning')
if (Get-NetTCPConnection -State Listen -LocalPort 5090 -ErrorAction SilentlyContinue) {
    throw 'DeOwning backend still listening; do not migrate.'
}
Invoke-Checked pg_dump ($src + @('-Fc','-f',"$backup\pre-migration.dump"))
Invoke-Checked pg_restore @('--list',"$backup\pre-migration.dump")
Get-FileHash -Algorithm SHA256 "$backup\pre-migration.dump"
Invoke-Checked pg_dump ($src + $ddl + @('-f',"$backup\live-023.sql"))
if ((Get-FileHash "$backup\live-023.sql").Hash -ne (Get-FileHash "$backup\$baselineDb.sql").Hash) {
    throw 'Live DDL no longer matches the verified 023 baseline.'
}
Invoke-Checked psql (@('-X','-v','ON_ERROR_STOP=1') + $src +
    @('-c',"SELECT current_database(), current_user, to_regclass('sandbox.schema_migrations');"))
# Verify seedbank_prod, seedbank_prod_owner, and an empty schema_migrations value.
Invoke-Checked psql (@('-X','-v','target_db=seedbank_prod','-v','adopt_023=1') + $src +
    @('-f',"$release\database\migrate.sql"))
Invoke-Checked psql (@('-X','-v','app_role=seedbank_prod_app') + $src +
    @('-f',"$release\database\permissions\production.sql"))
Invoke-Checked psql @('-X','-h','localhost','-p','5432','-U','seedbank_prod_app','-d','seedbank_prod',
    '-f',"$release\database\permissions\audit_runtime.sql")
Invoke-Checked psql (@('-X','-v','ON_ERROR_STOP=1') + $src +
    @('-c','SELECT max(version), count(*) FROM sandbox.schema_migrations;'))
# Expect 34 and 35 rows. Stop on discrepancies.
Invoke-Checked nssm @('set','DeOwning','AppDirectory',$release)
Invoke-Checked nssm @('set','DeOwning','AppParameters',
    "-NoLogo -NoProfile -NonInteractive -File $release\scripts\start-production.ps1 -ConfigFile $config")
Invoke-Checked nssm @('start','DeOwning')
~~~

**Starting NSSM reopens the existing public proxy.** Treat that instant as the
point after which writes may exist. Do not assume there were no writes just
because smoke tests have not yet finished.

## 4. Smoke and feature acceptance

~~~powershell
Invoke-Checked curl.exe @('-fsS','-D','-','-o','NUL','-H','Host: deowning.org','http://127.0.0.1:5090/login')
Invoke-Checked curl.exe @('-fsS','-D','-','-o','NUL','https://deowning.org/login')
Invoke-Checked curl.exe @('-fsS','-o','NUL','https://deowning.org/static/intake.js')
~~~

Expect root URLs and a host-only `deowning_session` with path `/`, Secure,
HttpOnly, SameSite=Lax. Check existing login, stock and sign-out. Use approved
pilot accounts/records for write checks: verify private profile visibility;
create a tagged Divlab request; accept invitations with two different
volunteers; check opt-in targeted alerts and reasons; link a follow-up; close
and add a participant-only Report Back; create a private project, verify an
outsider is denied, and test replies, resource links and alerts. Verify invite
registration accepts seven characters; recovery and password changes still
require twelve. Record test records and owner, and never use real private
content for smoke testing. Check that existing apps still answer normally.

## 5. Failure recovery and rollback limits

- **Before migration commit:** a failed migration transaction rolls back. Keep
  the service stopped, determine the actual schema level and grants, and fix
  the failure. A verified unchanged 023 schema with its original grants may
  restart the old release by restoring the recorded NSSM settings.
- **After schema commit but before public activation:** grants are a separate
  transaction. A grant/audit failure is not a reason to rerun the initial
  installer. Diagnose and reapply the grants as approved, or restore the
  final pre-migration backup to a separate database and verify it with the
  baseline application and grants before switchback.
- **After activation:** stop DeOwning if necessary, capture a protected dump of
  the current database, and preserve new writes. Prefer a compatible forward
  fix. Restoring the 023 snapshot would omit later writes; compare and
  reconcile them with the maintainers before any authorized database cutover.
  Never restore over the original or use automatic down migrations.
- **Do not point d3625ad at schema 034 for routine rollback.** It does not
  enforce precise deadlines (026), and 027 revokes the old
  `selected_offer_id` write while adding invitation, acceptance and
  completion states that the old app cannot interpret. New Divlab kinds
  from 028 and private project kinds from 032 are not understood by its
  inbox. An app-only switch cannot undo these changes or preserve their
  meaning. Do not re-grant the old selection write as a shortcut.

If a separately verified 023 restore is authorized as the live target,
the production config requires the database name `seedbank_prod`. A DBA
must stop writers, preserve the current database and cut over by explicitly
renaming verified databases while connected to the maintenance database.
Do not rename or drop anything by default. Only after that approved database
cutover, or after confirming the original never left 023, restore the saved
service release settings:

~~~powershell
$previous = Get-Content -Raw -LiteralPath "$backup\nssm-release.json" | ConvertFrom-Json
Invoke-Checked nssm @('set','DeOwning','AppDirectory',$previous.directory)
Invoke-Checked nssm @('set','DeOwning','AppParameters',$previous.parameters)
Invoke-Checked nssm @('start','DeOwning')
~~~

Re-run the public smoke checks and retain both backups until recovery and
data reconciliation are signed off.
