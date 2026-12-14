# Initial Windows production install

Run from `E:\seedbank`. The installer uses the existing PostgreSQL service and
defaults to a **new** `seedbank_prod` database on `localhost:5432`. It does not
install PostgreSQL, reset databases, load sample data, or migrate a development
database into production.

## Install

Install Python, Node.js with npm, and the PostgreSQL client tools. PostGIS must
already be installed on the PostgreSQL server. If you want the installer to
create the new database and both database logins, run:

~~~powershell
Set-Location E:\seedbank
.\scripts\install-production.ps1 -Provisioner postgres
~~~

Replace `postgres` if your PostgreSQL administrator uses another login. The
administrator authenticates through normal psql prompts or configured
credentials. When prompted, set separate passwords for the owner and runtime
logins. The runtime app uses only the latter. If the database and roles are
already provisioned with PostGIS enabled in that database, omit `-Provisioner`.
Use `-DatabaseHost`, `-DatabasePort`, `-Database`, `-OwnerRole`, and
`-AppRole` to override defaults. For a remote database, configure
`PGSSLMODE=verify-full` and the proper CA for psql before installing.

If the installer stops after creating any objects, inspect the error before
continuing: provisioning is not a reset, and the installer refuses to overwrite
an existing application schema. Back up before changes to a deployed database;
this script is for a first install, not future upgrades.

## Configure and launch

Provide the following to the production service environment. Do not put its
credentials in the repo or copy either demo account into production.

| Variable | Default install value or purpose |
|---|---|
| `DB_HOST` / `DB_PORT` | `localhost` / `5432` |
| `DB_NAME` | `seedbank_prod` |
| `DB_USER` / `DB_PASSWORD` | `seedbank_prod_app` and its database password |
| `DB_SSLMODE` | `verify-full` for a remote server; configure its CA for Psycopg |
| `SEEDBANK_SESSION_KEY` | A private random key, e.g. generated with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `SEEDBANK_ACCOUNTS_FILE` | Private JSON outside the checkout, only needed on first launch. Use the [steward bootstrap instructions](development.md#connect-the-browser-to-a-persistent-development-database). |

Run `.\scripts\start-production.ps1`. Waitress binds only to
`127.0.0.1:8080`; put a trusted HTTPS reverse proxy on the same machine in front
of it. Keep the app port and PostgreSQL off the public network. Apply rate
limits at the proxy for sign-in, invitation redemption, and recovery; the app
does not rate-limit them itself. Use your service manager to run the launcher
under a dedicated Windows account with the environment above and restart it
after reboot.

Before sharing the URL, sign in over HTTPS, verify the session cookie is Secure,
invite a pilot member, and check sign-in, messaging, reports, and sign-out. Run
and verify a [private backup and restore](backup-restore.md). Agree on who
handles member reports and recovery; report access is steward-only and the
database contains private messages. Invite-only access is intended for a
single-group pilot.

Members can mute or block a conversation from its header or report an individual
incoming message. Muting suppresses that thread's unread dot and new alerts, not
delivery. Blocking stops new messages in both directions without deleting
history. Stewards see the reported message (not the full thread) and can mark it
resolved under **Account → Review message reports**.
