# Local development

The backend includes a local Flask browser interface. The local toolchain is Python 3.14 and PostgreSQL 19 with PostGIS 3.7. Install the matching PostGIS extension for your PostgreSQL installation and put its PostgreSQL tools (`initdb`, `postgres`, `pg_ctl`, and `psql`) on your PATH. Run PostgreSQL tools as a regular user.

- **Just try the browser:** [Start a sample preview](#try-browser-intake-locally). No existing database or owner password is needed.
- **Already have a local seed bank:** [Back up and upgrade it](#existing-databases-and-migration-tracking), then [start the browser against it](#connect-the-browser-to-a-persistent-development-database). Do not run the fresh install or sample-data scripts.
- **Starting from an empty database:** Follow [fresh database setup](#set-up-a-persistent-local-development-database).

## Python setup

From the repository root in PowerShell:

~~~powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-production.txt
backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests
~~~

On Unix, use `backend/.venv/bin/python` instead. Importing the backend does not load the environment file or connect. Connection settings are loaded when a database operation is explicitly called.

### Build the browser frontend

Install Node.js and npm, then run this from the repository root:

~~~powershell
npm ci
npm run build
~~~

The Node build copies the pinned Bootstrap CSS and JavaScript into the app's local static directory. Flask still serves the website and talks to PostgreSQL; no Node server or external CDN is needed at runtime. Build again after updating Bootstrap. Data-entry forms use Bootstrap dialogs when the assets and JavaScript are available and remain usable as expandable forms without them. Build the assets before running the real-browser rehearsal.

## Try browser intake locally

From the repository root, start the preview with **fictional records**:

~~~powershell
backend/.venv/Scripts/python.exe database/tests/run_isolated.py --preview
~~~

Wait for **Seed bank sample preview** in the terminal. Open the printed URL and use the printed **steward** or **member** credentials from that run. The port and passwords are generated each time; an earlier link or password will not work after a restart. Keep the terminal open while you explore, then press Ctrl+C to shut down the preview and its isolated PostgreSQL server. In **Tracking sheet**, a steward can filter to **Pilot garden**; a member can search for **Browser test species**. Open a lot link in the **Lot ID** column. On a narrow display, scroll the table horizontally to reach that column.

The preview does not use your normal PostgreSQL service, database, or browser accounts file. Do not enter real data: restarting creates a fresh set of fictional records, and preview edits are not copied to your existing database.

## Run database tests

~~~powershell
backend/.venv/Scripts/python.exe database/tests/run_isolated.py
~~~

The runner creates a new temporary PostgreSQL cluster on a loopback port. It does not use the backend's connection settings, existing cluster, or Windows service. It checks fresh installation, a development upgrade and retry, test-target guards, restricted roles, CLI intake, and the browser lifecycle. Its two-session withdrawal check uses the restricted application role at Read Committed; it does not establish safety at other isolation levels. For optional real-browser and backup checks, see the [pilot rehearsal](pilot-rehearsal.md) and [backup guide](backup-restore.md).

The runner stops the temporary server after the checks and prints its cluster directory for diagnostics. It does not delete the database files. Use `--cluster-parent` to choose an existing writable parent directory if your default temporary directory cannot be used. Its database names are local to that temporary cluster; do not mark any persistent development or production database as a test target.

On Windows, use a regular, non-elevated terminal and a private folder under your own profile for the cluster parent. The runner inherits permissions from that folder so PostgreSQL's restricted initialization process can read the temporary password file and create its data files. The runner removes the file after initialization, before opening the loopback listener. If an older run failed with “Permission denied,” rerun the updated script; it creates a new directory and does not reuse or change the failed one.

## Set up a persistent local development database

**Fresh databases only.** If `seedbank_dev` already has the `sandbox` schema, follow the [upgrade instructions](#existing-databases-and-migration-tracking). Otherwise, create an empty local `seedbank_dev` owned by your maintainer login (shown below as `seedbank_dev_owner`). Create a separate non-owner, non-superuser login named `seedbank_dev_app`. Run each command below from the repository root and stop if it fails. Use an extension administrator for the first command if the owner cannot install PostGIS.

~~~powershell
psql -X -h localhost -p 5432 -U seedbank_dev_owner -d seedbank_dev -c "CREATE EXTENSION IF NOT EXISTS postgis"
psql -X -h localhost -p 5432 -U seedbank_dev_owner -d seedbank_dev -f database/install.sql
psql -X -h localhost -p 5432 -U seedbank_dev_owner -d seedbank_dev -f database/permissions/dev.sql
# Optional sample data; run once in the empty development database.
psql -X -h localhost -p 5432 -U seedbank_dev_owner -d seedbank_dev -f database/seed.sql
~~~

Adjust the explicit host, port, and owner login as needed. Without `-U`, `psql` may prompt for a PostgreSQL role named after your Windows user; that prompt does not accept a Windows password. Copy [the example settings](../backend/.env.example) to the ignored `backend/.env` file and configure the **application** login, not the schema owner.

## Register a species and lot

Use the intake CLI from the repository root with your development database configured. Give operators individual PostgreSQL logins with the development application grants rather than distributing the database maintainer password. PostgreSQL authenticates the login and enforces the grants; the CLI is for trusted operators, not public or browser access.

~~~powershell
backend/.venv/Scripts/python.exe backend/intake_cli.py species "Asclepias tuberosa" --common-name "Butterfly weed"
# Replace 1 with the species ID printed by the first command.
backend/.venv/Scripts/python.exe backend/intake_cli.py lot 1 --collection-date 2026-10-15 --collection-location "Mobile County" --opening-seeds 120
~~~

Lot creation and its positive opening count commit in one transaction. Omit the count if unknown; zero and unknown both create no ledger event and are not separately stored yet. The CLI only accepts counts of individual seeds, not weights or packets. Record coarse source labels only: the current application grants allow operators to read the entire lot table, and CLI arguments may appear in shell history. Do not rerun after a lost connection without first checking whether the lot was committed.

The isolated test runner also exercises the CLI with real PostgreSQL logins, including bad credentials and rollback when a login can insert a lot but cannot append its opening event.

## Connect the browser to a persistent development database

Use a dedicated database containing only the pilot group's records since this version has no per-row group identifier. Verify the database is installed or upgraded through migration 034 and that the application grants are in place. Configure the non-owner PostgreSQL application login in `backend/.env` or the shell's `DB_*` variables. Shell values take precedence over the file. Browser operators use separate application accounts; neither the PostgreSQL owner password nor the PostgreSQL app password is a browser password.

On first launch after installing migration 020, use your existing private accounts file to preserve usernames and passwords. For a new group, generate a hash for at least the first steward (input is hidden) and a random signing key:

~~~powershell
backend/.venv/Scripts/python.exe -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass()))"
backend/.venv/Scripts/python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
~~~

Save the initial account mapping in a private file **outside the repository**. Replace each placeholder with its generated hash; the member entry is optional. The app imports this mapping only when the accounts table is empty. After import, PostgreSQL is authoritative; changing the file does not change existing accounts. You can unset the file variable after bootstrap.

~~~json
{
  "garden-steward": {"role": "steward", "password_hash": "REPLACE_WITH_STEWARD_HASH"},
  "garden-member": {"role": "member", "password_hash": "REPLACE_WITH_MEMBER_HASH"}
}
~~~

In PowerShell:

~~~powershell
$env:SEEDBANK_ACCOUNTS_FILE = 'C:\path\to\private\accounts.json'
$env:SEEDBANK_SESSION_KEY = 'REPLACE_WITH_GENERATED_KEY'
$env:SEEDBANK_LOCAL_HTTP = '1'
Push-Location backend
try {
    .venv/Scripts/python.exe -m flask --app web:create_app run --host 127.0.0.1
} finally {
    Pop-Location
}
~~~

Open [local intake](http://127.0.0.1:5000) once Flask reports that it is running. This is the persistent development app, not the random-port sample preview. Sign in with a username from the account mapping and the original password used to create its hash, not the hash itself. If port 5000 is in use, add `--port 5001` and open that address instead. The HTTP option is for loopback development only. Do not expose the app publicly: there is no deployment setup, login throttling, or multi-group isolation. Rotate the signing key to invalidate all browser sessions after a signing-key incident.

### Register and manage accounts

Invite-based registration requires at least seven characters. Password changes and recovery still require at least 12.

Open **Account ? Manage accounts and invites** as a steward. Create an invite, then send its code and the registration page link privately. The code is displayed once, works once, and expires after seven days. A new account always starts as a member; no email address is collected. Invite creation and the final enabled steward are protected server-side. A used invite cannot be replayed because registration and invite redemption commit together.

Members can change their own passwords under **Account**. Stewards can enable, disable, and change roles without deleting accounts or changing usernames used in activity history. Password and access changes invalidate existing sessions. There is no public registration or email recovery. After verifying a member through an existing trusted channel, a steward can issue a recovery code under **Account → Manage accounts and invites**. Give the member the code and reset-page link privately; the steward never sets the new password. The code is tied to one enabled account, expires after one hour, and is replaced when a new code is issued. A successful reset invalidates existing sessions.

### Use the homepage, messages, and notifications

The DeOwning wordmark opens the homepage. The signed-in workspace links to the seed bank, tracking sheet, tool library, Divlab, Skill Share, messages, and notifications. Inventory is now at `/inventory`.

**Messages** lists one-to-one conversations. Members can start a conversation with an enabled account; only the two participants can read its contents in the browser. Messages are stored in PostgreSQL, not end-to-end encrypted, and are accessible to trusted database operators. Attachments, group chats, and a retention workflow are not implemented.

**Notifications** shows the latest 50 in-app alerts. Notification settings are under **Account**. Direct messages and Divlab selections are enabled by default; members can opt out of each independently. Turning off an alert does not stop the underlying message or assignment. The chat icon indicates unread messages even when alerts are off; opening a conversation clears the indicator for the messages shown. The bell indicates unread alerts, which are marked read separately. The indicators update when you return to the tab and every 30 seconds while it is visible. Mark alerts as read individually or all at once. There is no outbound email, push, or background delivery.

Signed-in members can open a lot to see its current seed balance and ledger history. Stewards can append a signed seed adjustment and must explain why. The application records the signed-in account as the actor; attribution assumes trusted operators and database administrators with direct SQL access. Correction explanations and actor names appear only in the steward browser view. A negative adjustment cannot take the balance below zero. After an uncertain response, check history before retrying.

On a lot page, stewards can start one or more propagation batches. Starting a batch withdraws seeds from the lot in the same transaction. Updates to germination, seedling counts, and survival to planting do not change seed inventory. A blank outcome is unknown, not zero or no. Members see batches and outcomes but not growing locations or free-text notes. Batch outcome updates replace the current snapshot; planting records have a separate history of dated observations.

Use **Record a distribution** on the lot page to choose seeds from the lot or seedlings from a batch. Distributing seeds appends a ledger withdrawal in the same transaction as the distribution. Available seedlings are the recorded survivor count minus seedlings already planted or distributed; giving them away does not change seed stock. Resubmitting the same form does not create a second distribution. After an uncertain response, check history before opening a new form. Recipient, destination, purpose and notes are optional and visible only to stewards in the browser.

Use **Record a planting** on the lot page to log the date, quantity, source and location. Planting seeds deducts from the seed ledger; planting seedlings and distributing seedlings draw from the same batch count. Enter the batch's surviving count inclusive of seedlings already planted or distributed. Each planting supports repeated dated observations of survival, establishment, and field or maintenance notes. An observation cannot precede planting and never changes inventory. Members can see planting dates, source quantities, and observation counts; locations and notes are steward-only.

### Paper tracking sheet

Open **Tracking sheet** as a steward. Create a garden and its sheet notes there, then assign a lot to the garden and enter its reported ecotype or tracking notes under **Edit tracking details** on the lot page. Garden assignment is not a collection origin, and a reported ecotype is not a verified identification or lineage. Existing lots remain unassigned until an operator links them to a garden.

The sheet shows one row per propagation batch, plus a separate lot row for direct seed outcomes or lots with no batches. Split plantings or distributions are listed on their source row instead of repeating batch counts. Blank dates and unknown survival remain distinct from recorded values. Members can use **Tracking sheet** to search the shared activity, filter survival outcomes, and open source lots for balances and history. Their view does not include garden names, reported ecotypes, destinations, recipients, or private notes; those values cannot be searched in the member view. Garden editing and the full sheet's CSV and print views remain steward-only. Handle downloaded or printed copies accordingly.

Use the [pilot rehearsal](pilot-rehearsal.md) for the optional real-browser preflight and steward walkthrough.

## Try tool lending

Open **Tool library** in the browser. The sample preview includes a demo trowel at a fictional garden shed. Sign in as a member to read its instructions, check it out, and return it. Use separate browser profiles to try both account roles without replacing the session.

Stewards can register a physical tool using a unique tag and a shared pickup/return location. Use a shelf or library label, not a private address. Any signed-in user can check out an available tool for themselves. The borrower or a steward can mark it returned after it is physically back. Members can see that a tool is unavailable but not who borrowed it; stewards can see the current borrower. An old return form cannot close a later checkout.

This pilot records transactions; it does not reserve equipment, send reminders, track GPS, or enforce collection in person. Location is the tool's normal storage location, not its current whereabouts.

To report a problem, include a **Damage or safety concern** when returning the tool. The same return puts it in **Awaiting inspection** and blocks checkout. Only a steward can read the report and mark the tool ready to lend, with inspection notes. Members can see the hold but not the report. A plain return still makes the tool available immediately.

## Try Divlab and Skill Share

- **Divlab:** post a request with task details, an optional general area, and an optional last day to offer. Dates use the database's local calendar, and the final day is inclusive. Another member can offer help at one of three willingness levels and revise their offer until the requester selects a volunteer. Only the requester sees all offers and can select a volunteer or close the request with a report back. Other members see the request and its status, not other volunteers' replies. Coordinate details separately; there is no messaging or automatic assignment.
- **Skill Share:** list a skill you want to share under your existing username. Other signed-in members can search listed skills and their descriptions. You can edit, hide, or relist your own listings. A listing is self-described, not a certification, and isn't used to rank or notify volunteers.

Use fictional records in the sample preview. The preview includes a tool-labeling request and a hand-tool-care listing. For real use, keep shared descriptions free of precise private addresses and personal contact details.

## Existing databases and migration tracking

The install runner and sample data are for a fresh database only. For an existing local `seedbank_dev`, first [back it up](backup-restore.md) and verify its schema matches migration 010 or a later migration in this series. Run the development upgrade as its schema owner. In the existing local setup that role is `seedbank_dev_owner`, not the Windows username or the application login:

~~~powershell
psql -X -h localhost -p 5432 -U seedbank_dev_owner -d seedbank_dev -f database/upgrade_dev.sql
~~~

The script refuses other database names and non-owners. It checks migration markers in order, applies the remaining files, and reapplies the development grants. Each migration commits separately. If a run stops after a migration succeeds, check the error, resolve it, and rerun the script; completed migrations are skipped. The marker checks are not a complete test for arbitrary schema drift or a replacement for a general migration version table.

[Migration 011](../database/migrations/011_correction_metadata.sql) requires new corrections to include an actor and explanation. [Migrations 012](../database/migrations/012_propagation_batches.sql), [013](../database/migrations/013_distributions.sql), and [014](../database/migrations/014_planting_monitoring.sql) add propagation, distributions, plantings, and observations without modifying historical ledger events. Plantings and distributions share source constraints and stock accounting. Observation records are append-only for the application role. [Migration 015](../database/migrations/015_tracking_sheet.sql) adds optional tracking metadata without classifying existing lots.

[Migration 016](../database/migrations/016_tool_lending.sql) adds a separate tool catalog and loan history. The seed ledger is not reused for loans; a PostgreSQL index permits at most one open loan per tool even during concurrent checkout.

[Migration 017](../database/migrations/017_damaged_tool_returns.sql) includes unresolved damaged returns in that same checkout constraint. Older returns remain unchanged; a review adds the steward, time, and inspection notes to the closed loan without rewriting the original report.

[Migration 018](../database/migrations/018_divlab.sql) adds requests and offers, including a database check that a selected offer belongs to the request. [Migration 019](../database/migrations/019_skill_share.sql) adds independent, opt-in skill listings. [Migration 020](../database/migrations/020_accounts.sql) adds browser accounts and one-time invites without changing existing activity records.

[Migration 021](../database/migrations/021_member_communications.sql) adds recovery codes, direct messages, notification preferences, and notification records. A message or Divlab selection and its alert are saved in the same transaction.

[Migration 022](../database/migrations/022_account_header.sql) adds message read state and profile pictures. Upload, replace, or remove a picture under **Account**. The server crops the center, strips metadata, and stores a 128-pixel PNG in PostgreSQL. The header uses initials if no picture is set; pictures are served only to their signed-in owners. Existing messages start unread because earlier releases did not track message reads.

[Migration 023](../database/migrations/023_conversation_controls.sql) adds conversation mute, block, and message reports. For the separate Windows production installer and launch steps, see [deployment](deployment.md).

## Member profiles (Phase 2)

Open **Account → Edit your member profile**. All fields are optional; only individually checked fields are shown to signed-in members. You can uncheck a field or clear its value at any time. Use an approximate area, never a residential address. The weekday choices and current availability are descriptive only; they do not schedule or match requests. Mutual aid categories are self-described preferences in this increment; the Divlab category vocabulary is planned separately. Keep self-reported skills in **Skill Share**. Profiles do not certify competencies or authorize land use.

Acceptance: an account can edit only its own profile; a signed-out user cannot see it; a signed-in viewer sees only explicitly shared fields; an unchecked field is private again on the next read. There is no background location collection or public profile index. For database upgrades, see [versioned migrations](migrations.md).

## Divlab categories and timing

Choose up to five categories when posting, or leave the request unclassified. The board filters by one category at a time. Stewards can add categories; existing names are preserved as stable references for future subscriptions. Only enter a general area, not an address.

Offer deadlines and desired completion use Central time. Ambiguous or skipped times during daylight-saving changes are rejected; choose a nearby unambiguous time. Existing last-day deadlines still work. A precise deadline prevents new offers and volunteer selection once reached. The desired completion is informational. Requests distinguish Open, Expired, Assigned, and Closed based on existing request data.

Urgency, participation limits, and optional compensation or exchange details appear on the board. No payments are processed.

### Coordinate volunteers

Requesters can invite people who have offered to help, up to the request's
participation limit (one when unspecified). An invitation reserves a place
but does not confirm participation. Volunteers accept or decline their own
invitations. Declining or withdrawing frees a place; completed work counts
toward the original capacity. Requesters can open another place before the
offer deadline. After the deadline, no new offers or invitations are allowed,
but existing invitees can still respond until the request is closed.

An accepted volunteer can record completion and an optional note. Only that
volunteer and the requester see the individual note. The requester closes the
overall request with the existing Report Back. Closing ends the participation
workflow without changing individual outcomes. Existing legacy selections are
kept as historical evidence and are not treated as acceptance.

Acceptance: members cannot change another volunteer's state. Competing
invitations serialize on the request row and cannot oversubscribe it. After
closing, no member can change participation on that request.

### Follow Divlab requests

Open **Account → Notification settings**. You can follow up to 20 categories
and separately opt in to more-help updates or Report Backs on requests you
offered to help with. These new preferences default to off; invitations are
still a separate setting. A request matching several followed categories
sends one alert listing the matches. Repeated requests for more help send at
most one update per person per request. Declining or withdrawing stops new
participant updates and Report Back alerts for that request. Turning off a
setting affects future alerts, not inbox history.

Alerts link to the request and explain why they appeared. They do not use
private profile details, message contents, or locations to infer interests.
Members may also explicitly follow up to 20 skill and broad service-area topics. Post authors may tag a request with up to ten of those topics. Matching is exact against the selected vocabulary; it does not use profile text, Skill Share listings, addresses, travel radius or coordinates. Stewards maintain the topic vocabulary. A match across skills, areas and categories still produces one alert with all matching reasons.

### Post a Divlab follow-up

On any request card, choose **Post a follow-up**. The form identifies the
original request. Enter the new task's own details, categories, deadlines, and
capacity. The original card lists follow-ups, and each follow-up links back.
The links clear any category filter so the target card remains reachable.

Any signed-in member can start a follow-up, including to a closed request.
Follow-ups are visible on the same member board; they have their own offers,
participants, status, and Report Back. Changes and closure do not propagate.
This workflow does not reparent or link two already-posted requests, and a
link is not permission to manage the original request.

### Collaborative Report Backs

Open **Read or contribute to the Report Back** on a closed request. The
requester and volunteers who accepted or completed can each write or correct
one contribution. **Participants only** is the default; explicitly choose
**Signed-in members** to share more widely. The original closing summary
remains visible to signed-in members; the requester can redact it.

Redaction removes narrative from current records but preserves author,
timestamps, and participation history. The author can later publish new
text. Copies in prior exports or backups are not erased.

### Private projects

Open **Projects** to create a private workspace. The owner can grant or revoke
access by username and link an existing Divlab request by its number (visible
in the request link's `#request-N` fragment). A linked Divlab request keeps its
member-board visibility; project discussions stay private. Members can post
updates and reply directly to an update. The author or project owner can
redact a post; the thread and attribution remain. Archiving stops new
discussion and links, but still permits redaction and access revocation.

Project membership does not grant participation in a linked request.
**Project notification settings** lets each member opt into new updates,
replies to their own updates, or both. Both start off. Alerts link to the
post but do not copy its text or the project title into the inbox. Removing a
member clears prior project alerts from their inbox as well as access to the
project. Redacting a post clears its alerts. Unsubscribing only affects future
notifications.

Owners can also add or remove links under **Seed lots and tools** using the
lot number or the tool number shown in the catalog. Links do not transfer
inventory, check out tools, or grant additional permissions to see the
underlying records. Threads still support one level of replies.
