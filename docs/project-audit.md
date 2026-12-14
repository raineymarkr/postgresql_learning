# DeOwning project audit

**Historical baseline, not a current setup guide.** This records the initial repository and database audit before implementation. For the current application and migration status, see the [roadmap](roadmap.md); for commands, see [local development](development.md).

For a current comparison with the organizer proposal, see the [Phase 2 traceability matrix](requirements-traceability.md). Do not use the historical catalog findings below to infer current production state.

Audit date: 2026-12-13. Scope: the repository, local stakeholder references, and read-only metadata from the PostgreSQL connection configured for the backend. No application writes, deployment changes, or database migrations were performed during the audit.

## Repository and stakeholder context

- Git was on `main`, tracking the locally recorded `origin/main`, at `71f59f4` (*More learning*), after `346ac0c` (*First Commit*). Existing untracked project instructions, extension script, and stakeholder references were left untouched.
- [database/](../database/) contains ordered PostgreSQL SQL migrations, separate development/test grants, fixtures, and SQL test runners. This is the most developed layer.
- [backend/](../backend/) is a Python proof of concept using psycopg and python-dotenv. [db.py](../backend/db.py) loads a sibling environment file and reads `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, and `DB_PASSWORD`. The actual environment file is ignored; no values are recorded here. [requirements.txt](../backend/requirements.txt) is empty despite the imports.
- [main.py](../backend/main.py) has parameterized inventory reads and single-event inserts, but it is not an API. Importing it reads inventory and runs example writes against a hard-coded lot ID. There is no frontend, authentication, CI, container/service configuration, or deployment runbook in the repository. A running local PostgreSQL Windows service was observed, not administered.
- The [stakeholder vision](reference/vision.md) emphasizes reducing dependence on individual organizers, keeping records approachable, and keeping the system maintainable by volunteers. The [actual paper form](reference/data%20form.png) is the basis for the field comparison below. Tool libraries, land agreements, education, Divlab, and communications are longer-term goals, not initial build scope.

## PostgreSQL: verified implementation

Read-only catalog queries confirmed PostgreSQL 19.0, PostGIS 3.7.0, and a default isolation level of Read Committed on the configured connection. PostGIS is installed there, but the seed-bank tables have no spatial columns. The separate [extension script](../database/extensions.sql) is not invoked by [install.sql](../database/install.sql).

| Object | Behavior |
| --- | --- |
| `sandbox.species` | Identity primary key; required unique scientific name; optional common name, family, notes; creation timestamp. |
| `sandbox.seed_lots` | Identity primary key; required species foreign key; optional collection date and free-text location; creation timestamp. Multiple lots can share a species. |
| `sandbox.inventory_events` | Identity primary key; required lot foreign key; signed, nonzero integer delta, enum reason, and timestamp. Collection, donation and opening balance add stock; withdrawal and damage subtract; correction permits either sign. No actor, explanation, correction reference or explicit unit. |
| `sandbox.inventory` | Left joins species, lots and events; derives a species-wide total and lot count, including species with no stock. Lot count is not a count of lots with positive stock. |
| `get_lot_balance` and `check_inventory_balance` | Calculates the lot sum; a before-insert trigger locks the parent lot row and rejects a negative resulting balance. Unknown lot IDs are ultimately rejected by the foreign key if not rejected earlier by the trigger. |
| `immutable_inventory_ledger` | Enabled statement trigger rejects updates, deletes and truncation; ordinary role grants also restrict ledger writes. This is not protection against a privileged database owner changing the schema. |
| Indexes and privileges | Both foreign-key lookup indexes are present. Development/test grant scripts separate application access from installation and restrict ledger inserts to three columns; they assume roles already exist. The configured login's visible direct grants agree with these read/write rules. No row-level security was enabled on the three tables; inherited privileges and other environments were not exhaustively audited. |

The checked-in [install runner](../database/install.sql) applies migrations 000–010 in order but has no version tracking or enclosing transaction. The seed runner is separate, is not a repeatable upgrade mechanism, and does not uniquely identify fixture lots if species and location repeat. The test runners cover ledger balance, constraint failures, append-only behavior and a limited database-role boundary. They do not prove safe concurrent writes, transactional workflows, migration upgrades, or end-user authorization.

## Paper workflow gap analysis

| Paper field | Current support | Pilot behavior |
| --- | --- | --- |
| Garden name (sheet header) | None; collection location is not necessarily the garden | Reusable garden/grouping record, separate from source and destination. |
| Plant name | Scientific and optional common name, with required species link | Show both when available; agree how to retain unresolved paper identifications without inventing a species. |
| Date seeds were collected | Optional lot date | Preserve blanks; distinguish collection from later acquisition. |
| Ecotype | None | Preserve the supplied label as reported; do not infer ecotype from collection geography or lineage. |
| Date seeds started | None | Record on a propagation batch linked to its source lot; allow several batches per lot. |
| Survived to planting (yes/no) | None | Distinguish yes, no, and not yet known; do not convert blank historical entries to no. |
| Where seedlings were planted / who received them | None; generic seed withdrawal is not a destination or recipient record | Separate planting and distribution records linked to the batch; allow optional recipient and destination; preserve the original distinction where known. |
| Row notes | Species notes only; wrong scope for tracking rows | Keep workflow notes with the appropriate record. |
| Sheet-level notes | None | Keep separate tracking-sheet or garden-session notes instead of copying them to every row. |

## Risks and priorities

1. **Accidental writes and unreproducible setup.** Importing the demo can commit writes; the SQL test scripts have rollback transactions but no explicit test-target guard, and identity sequences can advance despite rollback. Establish separate local test setup and documented prerequisites before adding write entry points. Verify fresh install and upgrade against disposable data, not the configured database.
2. **Concurrency and atomicity.** The lock-and-sum design is intended to serialize withdrawals at Read Committed. A lock on an unchanged parent row is not by itself proof at Repeatable Read, where a waiting transaction can retain an earlier ledger snapshot. Define supported isolation, test with independent sessions and the restricted role, and validate rollback, retry behavior, and lock order before enabling multi-lot actions. Lot creation plus initial stock, and propagation/distribution plus inventory consumption, must each commit together.
3. **History and units.** Integer deltas are currently interpreted as seed counts by the view, but the historical meaning is not enforced. Keep a count-only pilot unless another unit is required; confirm existing data before assigning a unit to legacy rows. If adding units, enforce one compatible unit per lot and aggregate only within a unit. Record the actor and effective date separately from insertion time, and record corrections as new events with explanation and a reference where applicable.
4. **Privacy and permissions.** Free-text collection locations can already be read by the app login; there is no end-user authorization or redaction. Start with authenticated, group-scoped access and enforce it consistently in queries, exports, print and search. Keep sensitive locations private by default, including revealing labels and notes. Decide separately who can view precise collection sites, export records, and see recipient information. Do not expose maps or public endpoints before those decisions are enforced and tested.
5. **Provenance and lifecycle.** Collection locations are mutable free text, lots do not model source confidence or lineage, and no propagation, distribution, planting or monitoring records exist. Retain historical source labels, use explicit unknowns, and link each lifecycle record to its source without treating plant stock as seed stock.

## MVP and decisions needed

Recommend an authenticated, single-group pilot: record and find species and lots, receive and correct count-based stock, start batches, track survival, distribute seeds or seedlings, record plantings and repeated observations, and show the paper-equivalent tracking table with authorized CSV and print views. Use coarse provenance and private garden/destination labels by default. Defer public maps, exact coordinates unless necessary, multi-parent lineage, stock transfers between sites, and other commons domains. The [roadmap](roadmap.md) defines the build order and release checks.

Confirm with stewards before locking the data model or exposing pilot data:

- Which gardens and roles share records? Who appoints backup stewards and approves exports or corrections?
- What does “ecotype” mean on existing forms, how are unidentified plants entered, and which historical labels and sheet notes must be retained verbatim?
- Are counts sufficient, or do grams, packets, or estimates need first-class support? Who can confirm the meaning of existing ledger quantities?
- Is survival reported per batch, planting, or both? How should split batches and multiple destinations appear in the tracking table?
- Which location and recipient details may be retained, who can see them, and what should be excluded from exports and print?
- Who maintains hosting, restores backups and handles access changes? What project license should be used? No license was added.

## Verification and next task

Git history/status, source and stakeholder review, and live schema metadata inspection succeeded. No inventory rows were queried. The SQL test suites were reviewed but not executed: this audit did not provision a separate database or run even rollback-based write tests against the configured connection. No migrations were created. Other deployments and historic data quality remain unverified.

**First engineering task:** create a reproducible local/test bootstrap and remove database I/O from imports. Run both existing SQL suites on the isolated target and add a two-connection withdrawal test. This is the smallest milestone that makes everyday development safer and gives later lifecycle features a trustworthy inventory foundation.
