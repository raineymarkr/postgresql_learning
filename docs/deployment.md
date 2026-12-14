# DeOwning on the existing Windows server

The current production URL is **https://deowning.org/**. Use the root proxy in
[section 8](#8-dedicated-hostname-cutover-deowningorg) for that hostname.
The mounted example **https://www.markrainey.me/deowning/** is still supported:
Nginx strips its path prefix before forwarding. Both modes use Waitress on
**127.0.0.1:5090**. Port 8080 and other applications are unaffected.

## 1. Prepare an immutable release

From PowerShell, create the release tree and export a reviewed commit. New
uncommitted files are **not** included in the archive; make sure the selected
commit contains this deployment work. The archive excludes both demo
`users.json` files. Use an unused release ID; do not replace
files under a running release.

~~~powershell
$base = 'E:\DeowningProduction'
$commit = 'REPLACE_WITH_REVIEWED_COMMIT_SHA'
$releaseId = git -C E:\seedbank rev-parse --verify "$commit^{commit}"
if ($LASTEXITCODE -ne 0) { throw 'Review and select a valid release commit.' }
$release = Join-Path $base "releases\$releaseId"
if (Test-Path -LiteralPath $release) { throw 'Release already exists.' }
New-Item -ItemType Directory -Force -Path "$base\config","$base\logs","$base\backups",$release | Out-Null
$archive = Join-Path $base "$releaseId.zip"
git -C E:\seedbank archive --format=zip "--output=$archive" $releaseId
if ($LASTEXITCODE -ne 0) { throw 'Release archive failed.' }
Expand-Archive -LiteralPath $archive -DestinationPath $release
Set-Location $release
~~~

Restrict `config`, `logs`, and `backups` with NTFS permissions before putting
secrets or dumps there. Give administrators control and the dedicated NSSM
service account read access to the release and config and write access to
logs. The service account does not need access to backups or the development
checkout. Never put passwords in NSSM arguments, Git, transcript logs, or the
public Nginx tree.

## 2. Install the database once

Python, Node.js/npm and PostgreSQL client tools must be on PATH for the
administrator performing installation. The installer builds frontend assets in
the **release directory** and uses the existing PostgreSQL on localhost:5432.
Check that your administrative psql connection lands on that instance.

~~~powershell
Set-Location $release
.\scripts\install-production.ps1 -Provisioner postgres
~~~

Replace `postgres` with the PostgreSQL provisioning administrator if different.
The installer prompts for separate owner and application login passwords,
creates `seedbank_prod` with owner `seedbank_prod_owner`, enables PostGIS in
that database, and installs the schema and grants for `seedbank_prod_app`.
It does not seed sample data or use `seedbank_dev`. If the production database,
PostGIS and both roles already exist **and the application schema does not**,
omit `-Provisioner` to install just the application schema. Do not set one
global `PGPASSWORD` for different credentials; use prompts or a restricted
PostgreSQL password file.

For later releases, or for app-only rollback, use
`.\scripts\install-production.ps1 -BuildOnly` in the new release. That switch
does not contact PostgreSQL. The initial installer is **not** an upgrade agent.

### Transaction boundaries and partial failure recovery

The installer stops at the first SQL error. It deliberately does not reset or
clean up a half-installed database. Roles are **cluster-wide**, even when used
by only one database. Do not drop, rotate, revoke or re-grant unrelated roles;
inspect role memberships and database ownership before resuming.

| Last step reached | Safe operator action |
|---|---|
| Role creation | The two login creations and password changes commit together. If they exist and the database does not, verify their ownership/memberships and reuse only the intended roles. As DBA, manually create the dedicated database with the intended owner and apply its database ACLs as in the provisioning SQL; do not rerun provisioning over those roles. |
| Database creation | Creation is separate from role creation and database ACLs. A newly created database starts with connections disabled. From the maintenance database, verify its owner and intended target, then apply the provisioning ACL transaction (revoke PUBLIC CONNECT/TEMPORARY, grant runtime CONNECT, enable connections). Do not change an unrelated database. |
| PostGIS installation | Verify PostGIS is installed inside the dedicated database, not merely available on the server. If missing, an extension administrator installs it only there. If PostGIS is ready and no sandbox exists, rerun the installer **without** the provisioner flag. |
| Schema migration | The fresh install includes migrations 000?010 as autocommitted statements and 011?023 as individual explicit transactions. PL/pgSQL BEGIN/END blocks in the early migrations are not transaction boundaries. There is no outer all-or-nothing install or general production migration journal. Preserve logs, take a backup and compare the actual catalog to the release files before resuming; early migrations can fail mid-file. Do not blindly rerun; an existing sandbox is rejected. A DBA may complete only the verified missing statements, or rehearse recovery to a separate fresh database. |
| Runtime permission installation | The production ACL changes and grants are a separate transaction after schema DDL. Verify **all** migration objects through 023 exist and the intended owner owns them; once confirmed, rerun only production.sql in the permissions directory with the app_role variable set, then audit while logged in as the runtime role. Do not rerun the whole installer. |

The production entry point requires PostGIS before schema installation; the
migrations do not create extensions and use native PostgreSQL types, identities,
triggers and built-in UUID support. All migration files through 023 were
reviewed. No migration files were rewritten. Record which statements actually
committed before choosing a recovery path.

After a successful fresh install, or after a DBA verifies the completed schema
and repairs only the ACL phase, run the effective audit before startup:

~~~powershell
# Only for recovery from a confirmed ACL-phase failure:
psql -X -h localhost -p 5432 -U seedbank_prod_owner -d seedbank_prod -v app_role=seedbank_prod_app -f database/permissions/production.sql
# After either a clean installation or an ACL repair:
psql -X -h localhost -p 5432 -U seedbank_prod_app -d seedbank_prod -f database/permissions/audit_runtime.sql
~~~

Stop if either applicable command fails. The normal installer still prompts
for new role passwords. The disposable rehearsal drives the same SQL using
fresh SCRAM verifiers instead of automating an interactive password prompt.

Production grants remove PUBLIC database CONNECT/TEMPORARY, public schema
CREATE, and inherited PUBLIC access to application tables, sequences and
functions **in the target database only**. The app role keeps CONNECT, sandbox
USAGE, targeted DML, and the balance function. PostgreSQL catalog and PostGIS
public routines are not blanket-revoked. No direct application sequence
privileges are needed for identity inserts. Run the
[effective runtime audit](../database/permissions/audit_runtime.sql) as
seedbank_prod_app, not as the owner; it checks effective privileges, role
memberships, schema ownership, and ledger bypass settings. If a previously
provisioned role fails audit, inspect and correct only the dedicated role and
target database with DBA approval. On a shared instance, other databases may
still allow PUBLIC connections; deliberately scope the runtime with pg_hba if
needed rather than altering unrelated databases.

## 3. Configure production and bootstrap one steward

~~~powershell
Copy-Item .\deployment\production.env.example "$base\config\production.env"
.\.production-venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
notepad "$base\config\production.env"
.\.production-venv\Scripts\python.exe .\scripts\create-steward-bootstrap.py "$base\config\steward-bootstrap.json" first-steward
~~~

Place the generated signing key and the **runtime** DB password in the private
file. Dotenv interpolation is disabled. Use dotenv quoting for special
characters (for example, use double quotes if a value contains a single quote;
escape backslashes in double quotes). Uncomment
`SEEDBANK_ACCOUNTS_FILE=steward-bootstrap.json` for the first start. The generator
asks for the new steward's password without echo and writes only its scrypt
hash. Do not copy either repository `users.json` file. Production accepts only
its external config; it does not load the checkout's `backend/.env`, use a
development HTTP cookie, or reuse libpq environment settings. Keep the signing
key stable across releases to preserve sessions.

The bootstrap file is imported only into an empty accounts table. After a
successful HTTPS steward login, remove the bootstrap setting from
`production.env`, delete the bootstrap credential file, and restart **only
DeOwning** to verify it starts without that file.

## 4. Install the DeOwning NSSM service

Check port 5090 is unused. First run the launcher manually, verify the local
probe below, then stop it with Ctrl+C before starting NSSM. These commands
assume `nssm.exe` is on PATH and you are in an elevated PowerShell. For a
different installation, use the full NSSM executable path.

~~~powershell
Get-NetTCPConnection -State Listen -LocalPort 5090 -ErrorAction SilentlyContinue
& "$release\scripts\start-production.ps1" -ConfigFile "$base\config\production.env"
~~~

In a separate elevated shell after the manual process is stopped (reuse or
restore the same `$base` and `$release` values):

~~~powershell
$ps = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
nssm install DeOwning $ps
nssm set DeOwning AppDirectory $release
nssm set DeOwning AppParameters "-NoLogo -NoProfile -NonInteractive -File $release\scripts\start-production.ps1 -ConfigFile $base\config\production.env"
nssm set DeOwning AppStdout "$base\logs\stdout.log"
nssm set DeOwning AppStderr "$base\logs\stderr.log"
nssm set DeOwning AppRotateFiles 1
nssm set DeOwning AppRotateOnline 1
nssm set DeOwning AppRotateBytes 10485760
nssm set DeOwning Start SERVICE_AUTO_START
nssm edit DeOwning
~~~

In NSSM's **Log on** tab, select the dedicated restricted service account;
enter its credentials locally rather than on the command line. Verify logon
as a service rights and NTFS access. Ensure the script is allowed under your
PowerShell execution policy; the launcher does not bypass policy. Start only
`DeOwning` with `nssm start DeOwning`. Do not repoint the Nginx NSSM service.

## 5. Install and validate the Nginx includes

Back up the existing live configuration and inspect the existing locations
for collisions before making edits. These are three additive examples in the
same layout as EasyStreet. Copy them into `E:\server\nginx\conf`, refusing name
collisions rather than overwriting existing files:

~~~powershell
$nginx = 'E:\server\nginx'
'http', 'proxy', 'server' | ForEach-Object {
    $source = Get-Item -LiteralPath "$release\deployment\nginx\deowning-nginx-$_.conf"
    $destination = Join-Path "$nginx\conf" $source.Name
    if (Test-Path -LiteralPath $destination) { throw "Review existing include: $destination" }
    Copy-Item -LiteralPath $source.FullName -Destination $destination
}
~~~

Add `include deowning-nginx-http.conf;` once inside the existing `http {}`.
Add `include deowning-nginx-server.conf;` only inside the existing public
`server {}` that serves `www.markrainey.me`. It includes the proxy file itself.
Do not add another server block, change existing locations, modify global
security headers or change the existing trusted `real_ip` configuration.

The rate limit uses the address Nginx sees after any trusted `real_ip` processing and applies only to POSTs
on sign-in, registration, and recovery: 12 requests per minute per address
with a burst of 10 and HTTP 429 when exceeded. Normal navigation and form GETs
are exempt, and an empty key is not tracked. Shared IPs share the burst. The VPS uses Layer 4 TCP
forwarding **without PROXY protocol**, so the origin may see only the VPS
address and share a single quota across all visitors. Do not trust client-sent
forwarding headers to compensate. If this is a problem, coordinate a trusted
client-address transport change on both ends before enabling it.
Keep origin access constrained to the trusted VPS where appropriate. This
example assumes the existing VPS-facing public server is used for these
requests; verify that actual traffic reaches the selected block.

~~~powershell
& "$nginx\nginx.exe" -p "$nginx/" -c conf/nginx.conf -t
~~~

If syntax validation and the change review pass, use your existing Nginx
reload procedure in a maintenance window. For the documented prefix/config
above, the manual graceful command is
`& "$nginx\nginx.exe" -p "$nginx/" -c conf/nginx.conf -s reload`.
Retest existing applications afterward. No live configuration was edited or
reloaded during repository preparation.

## 6. Smoke tests and deployment design

~~~powershell
# Raw loopback proxy target: Nginx normally strips the prefix and sets Host.
curl.exe -fsS -D - -o NUL -H "Host: www.markrainey.me" http://127.0.0.1:5090/login
curl.exe -fsS -D - -o NUL https://www.markrainey.me/deowning
curl.exe -fsS -D - -o NUL https://www.markrainey.me/deowning/login
curl.exe -fsS -o NUL https://www.markrainey.me/deowning/static/intake.js
~~~

Expect a 308 slash redirect, a 200 login page, and `deowning_session` with
`Path=/deowning/`, Secure, HttpOnly, and SameSite=Lax. Use a browser over HTTPS
for sign-in (do not expect a secure cookie to round-trip over raw HTTP).
Check navigation, avatar upload/retrieval, invite and recovery links, sign-out
and a second existing application. Verify the rate limit using deliberate POSTs
only in an isolated test or approved maintenance window.

Waitress's configured `url_prefix` alone owns WSGI `SCRIPT_NAME`. It also sets
the scheme to HTTPS because this listener is solely an upstream for the HTTPS
origin. Nginx supplies a literal Host, strips `/deowning/` by using the trailing
slash in `proxy_pass`, overwrites the scheme header and discards other forwarded
headers. Waitress trusts **no** proxy headers and clears them; Flask validates
the allowed Host. There is no ProxyFix middleware. Flask's APPLICATION_ROOT
provides the matching context for URL generation outside a request and is not
another mount. DeOwning does not use WSGI client IP for rate limiting. No proxy
cache is enabled, Flask sends no-store, and the include does not add headers
that would replace inherited server security headers. The proxy suppresses
Flask's duplicate `X-Content-Type-Options` only in the mounted include because that public server
already sets the identical `nosniff` header with `always`. Verify that remains
true when installing the include; Flask's CSP and cache directives pass through.

To validate the checked-in config without touching live processes or running
production SQL:

~~~powershell
python database/tests/run_isolated.py --nginx-bin E:\server\nginx\nginx.exe --browser-rehearsal msedge --backup-rehearsal
~~~

This starts Nginx using a new temporary prefix, PID file, and loopback port and
uses a disposable PostgreSQL cluster. To also rehearse the production SQL and
owner/runtime restore path in that disposable cluster, add
`--production-sql-rehearsal`.

## 7. Back up and switch or roll back releases

Take a private PostgreSQL dump before a deployment or migration. Verify a
restore to a **different** database with PostGIS and the matching grants; see
[backup and restore](backup-restore.md). Back up the protected app config
separately, with access controls comparable to the running service.

~~~powershell
$dump = Join-Path "$base\backups" ("seedbank_prod-{0}.dump" -f (Get-Date -Format yyyyMMdd-HHmmss))
pg_dump -h localhost -p 5432 -U seedbank_prod_owner -d seedbank_prod -Fc -f $dump
if ($LASTEXITCODE -ne 0) { throw 'Back up failed; do not continue.' }
pg_restore -l $dump
~~~

Build each candidate release with `-BuildOnly`. Record the old release path
and current schema version; stop only DeOwning, then update both its
`AppDirectory` and `AppParameters` to the new release and start it. Keep the
same external config, port and prefix. Repeat the smoke tests. The same NSSM
steps can point back to the old release **only if it is compatible with the
current schema**. Application rollback does not roll back migrations. If the
database needs to roll back, stop writes, preserve a copy of the current
database and plan a separately verified restore and data reconciliation. A
restore to an older snapshot may omit writes made since that backup.

## 8. Dedicated hostname cutover: deowning.org

The hostname hotfix itself was an application and proxy change only. Do not
change the database, roles, schema, or signing key merely to switch hosts.
For a Phase 2 application upgrade, follow the separate [migration runbook](migrations.md);
do not treat these hostname steps as a schema upgrade. The existing DNS, TLS,
HTTPS redirect and VPS forwarding stay in place. Schedule a short maintenance
window because the two modes cannot share the same Waitress listener.

### Prepare without changing running traffic

1. Stage the reviewed hotfix in a separate release directory under the
   existing production release layout. In that directory run
   `.\scripts\install-production.ps1 -BuildOnly`; check that it succeeds.
   Keep the deployed release and its installed dependencies for rollback.
2. Follow section 7 for the backup. Record the current NSSM
   `AppDirectory` and `AppParameters` with `nssm get DeOwning AppDirectory`
   and `nssm get DeOwning AppParameters`. Back up the live Nginx config and
   affected includes. Leave the old environment file untouched. Make a
   protected copy alongside it named `production-root.env`, retaining its
   ACL restrictions, with these two settings changed:

   ~~~dotenv
   DEOWNING_PUBLIC_HOST=deowning.org
   DEOWNING_URL_PREFIX=
   ~~~

   The assignment must be present; a missing key, a bare key, and `/` are
   not root settings. Keep the bootstrap setting absent on an existing install.
3. Stage the hotfix versions of all five `deowning-nginx-*.conf` includes
   together; the proxy include now leaves the upstream Host to each
   location. Include `deowning-nginx-http.conf` once at HTTP scope. In the
   existing `deowning.org` HTTPS server, replace its current catch-all proxy
   location with `include deowning-nginx-root.conf;`, keeping the listener,
   certificate and server-level security headers. The root proxy passes the
   URI unchanged to `127.0.0.1:5090`, sends a fixed Host, and limits POSTs
   to `/login`, `/register`, and `/recover` using the same policy as above.
   In the existing HTTPS block(s) for `markrainey.me` and
   `www.markrainey.me`, replace the DeOwning mounted locations with
   `include deowning-nginx-redirect.conf;`. Do not modify unrelated
   locations. Validate the complete candidate with the existing Nginx
   `-t` command in section 5; do not reload yet.

### Switch and verify

In elevated PowerShell, set `$release` to the staged hotfix release and
`$base` to the production base used above. Check each NSSM command succeeds
before continuing; if anything fails, use the rollback below.

~~~powershell
$rootConfig = Join-Path "$base\config" 'production-root.env'
nssm stop DeOwning
nssm set DeOwning AppDirectory $release
nssm set DeOwning AppParameters "-NoLogo -NoProfile -NonInteractive -File `"$release\scripts\start-production.ps1`" -ConfigFile `"$rootConfig`""
nssm start DeOwning
curl.exe -fsS -D - -o NUL -H "Host: deowning.org" http://127.0.0.1:5090/login
~~~

Expect 200 and a host-only `deowning_session` cookie with `Path=/`, Secure,
HttpOnly and SameSite=Lax. Reload Nginx gracefully using section 5. Verify:

~~~powershell
curl.exe -fsS -D - -o NUL https://deowning.org/login
curl.exe -fsS -o NUL https://deowning.org/static/intake.js
curl.exe -fsS -D - -o NUL "https://www.markrainey.me/deowning/register?source=old"
~~~

Expect a 302 to `https://deowning.org/register?source=old`; check the legacy
bare prefix, a deeper link, and an unrelated site location as well. Check
HTTPS sign-in, navigation, and sign-out with an authorized test account.
Waitress uses an empty `SCRIPT_NAME` at root (Flask `APPLICATION_ROOT=/`);
mounted mode still uses `/deowning` and a cookie path of `/deowning/`.

Legacy GET and HEAD requests preserve the remainder of the path and the
query string. The redirect is temporary so browsers do not pin it through a
rollback. Legacy POSTs return 405 rather than forwarding credentials or
stale CSRF tokens to a different origin. Reopen old forms from the new
domain before submitting. Old host-only sessions do not migrate; users
sign in again with their existing credentials.

Existing invites remain usable until used or expired (seven days from issue).
The old registration page link redirects to the new one; paste the same
separately shared code into the new form. Recovery works similarly while the
code is still valid (up to one hour). The codes are stored and validated
independently of the hostname. New links generated by the application use
the new HTTPS hostname; do not put codes in URLs.

### Roll back the hostname and application

1. Restore the backed-up Nginx vhosts and includes (including the mounted
   proxy settings together). Verify them with `nginx -t`; do not reload yet.
2. Run `nssm stop DeOwning`. Restore the exact saved
   `nssm set DeOwning AppDirectory <old-release-directory>` and
   `nssm set DeOwning AppParameters <old-parameters>` values from preparation;
   these point to the previous launcher and untouched mounted environment.
   Run `nssm start DeOwning`. Run the raw mounted loopback probe from
   section 6 and expect `Path=/deowning/`.
3. Reload the restored Nginx config using section 5. Repeat the mounted
   public smoke tests from section 6 and check unrelated locations. Do not
   revert the schema or restore the backup: writes made during the new
   hostname's operation are valid in both deployments. If users need the
   reverted address, direct them to the old site; root-host sessions do not
   transfer back.
