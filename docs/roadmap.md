# DeOwning seed-bank roadmap

The first release should let a garden steward trace seeds from collection through propagation to planting or distribution without asking the person who originally recorded them. The [original audit](project-audit.md) records the starting point and the stakeholder decisions it identified. This roadmap is the current status.

## Where we are

| Milestone | Status |
| --- | --- |
| Safe development | Local setup, isolated PostgreSQL tests, role checks, and concurrency checks are in place. A guarded [development upgrade](development.md#existing-databases-and-migration-tracking) applies missing migrations through 023 and reapplies runtime grants. It is not a general migration framework. |
| Intake and inventory | CLI and local browser intake, lot balances, ledger history, and attributed corrections are implemented. The browser supports one pilot group per database. Structured provenance and multi-group permissions are not implemented. |
| Paper-to-planting workflow | The browser supports propagation, distributions, planting, repeat observations, a member tracking view with private fields removed, and a full steward tracking sheet with CSV and print views. |
| Tool lending | [Local workflow](development.md#try-tool-lending): register and find tools, check them out, and return them. Damaged returns block checkout until a steward records an inspection. Reservations, scheduled maintenance, and separate library permissions remain open. |
| Divlab and Skill Share | [Local workflows](development.md#try-divlab-and-skill-share): post and offer help, invite volunteers to confirm, close with a Report Back, and search opt-in skills. Divlab invitations can generate in-app alerts; automated matching, routing, and certifications are not implemented. |
| Pilot and handoff | The maintainer reports the initial Windows release is live; this branch does not alter it. A [sample browser preview](development.md#try-browser-intake-locally), synthetic browser rehearsal, and [PostgreSQL backup/restore](backup-restore.md) rehearsal are available. Steward review, hosting and sharing decisions, and recovery on the intended pilot infrastructure are pending. |

**Phase 2:** [Increment plan](phase-2.md), [requirements matrix](requirements-traceability.md), and [versioned migration procedure](migrations.md). Development includes member profiles, schema tracking, Divlab categories and timing, multi-volunteer participation, opt-in alerts, linked requests, collaborative Report Backs, and private project workspaces with opt-in alerts and links to Divlab requests, seed lots, and tools. Explicit skill and broad service-area subscriptions complete the Phase 2 development scope. Organizer review and any production rollout remain separate.

**Pilot exercise:** rehearse one request with two or three people using fictional data. Check whether volunteers can discover the request, understand who was selected, and know how to coordinate the handoff without a dispatcher. Separately, test the checkout-and-return and [seed-bank handoff](pilot-rehearsal.md) workflows.

## 1. Make development safe and repeatable

- Document supported PostgreSQL/Python versions, dependency installation, role setup, configuration keys, and the order for extensions, schema, grants and fixtures. Capture installation prerequisites without credentials.
- Ensure imports do not open connections or perform demo writes. Keep any fixture/demo command explicit and restricted to its intended environment.
- Document an explicit isolated test target and make write-test runners reject other targets. Exercise fresh install, both existing SQL suites and a two-session competing withdrawal under the intended runtime role and isolation level. If only one withdrawal fits, the final balance must agree with exactly one committed withdrawal.
- The development upgrade skips recognized migrations, serializes concurrent runs, and refuses other database names. Isolated tests cover fresh installation, a staged upgrade, retry, and preservation of historical records.

**Contributor check:** a new volunteer should be able to follow the setup, safely run the tests, and import backend modules without contacting the database.

## 2. Ship authenticated intake and stock tracking

The [local operator CLI](development.md#register-a-species-and-lot) uses individual PostgreSQL logins and existing application grants. The [persistent browser setup](development.md#connect-the-browser-to-a-persistent-development-database) uses separate application accounts with server-side member and steward permissions for one dedicated group database. Both entry points register species and lots and commit any positive opening count with the lot. The browser shows lot balances and ledger history and allows stewards to append attributed corrections.

- The app uses Flask and psycopg with PostgreSQL/PostGIS and ordered SQL migrations. Browser handlers call domain modules, and the app connects with a non-owner database role.
- Stewards issue one-use invites and manage access in the browser; members can change their passwords. Stewards can issue one-time recovery codes. Before pilot use, agree on how stewards verify people offline and who should hold steward access. Multi-group isolation is not implemented.
- Garden assignment and a reported ecotype label are supported. Structured provenance, identification confidence, acquisition dates, storage, and seed condition remain open. Stock is counted in individual seeds; weights and packets are not supported.

**Milestone complete when:** a permitted steward can create a lot, see its balance, correct it without erasing history, and find it again; an unauthorized user cannot write or retrieve restricted details.

## 3. Close the paper-to-planting loop

- The browser records propagation amount, start date, method, growing location, notes, germination, seedling counts, and whether seedlings survived to planting. Starting a batch consumes seeds atomically. Outcomes are current snapshots, not a time series or a living-plant inventory.
- The browser records seed and seedling distributions and plantings without allocating the same material twice. Planting supports dated survival and establishment observations and maintenance notes, with private locations and notes limited to stewards.
- The steward tracking table includes the paper fields, distinct row and sheet notes, search/filter/sort, CSV and a printable view. It shows multiple outcomes on their source row rather than multiplying inventory figures. The synthetic preflight checks the mobile viewport and browser PDF output; steward feedback and a physical print check are still pending.

**Milestone complete when:** a volunteer can enter a realistic paper sheet and trace a split batch through distribution and planting, with restricted details absent from views and exports for users who cannot access them.

## 4. Pilot, hand off, and decide what to add next

- Have stewards rehearse real workflows with synthetic or approved pilot records; document how to correct mistakes, manage access, export authorized data, and back up and restore into a separate environment.
- Verify restore and upgrades before production rollout. Document architecture, database changes, development, deployment and security as those workflows become real; keep contributor setup approachable. Deploy only on separate authorization.
- Revisit explicit mass/packet units, transfers, lineage, PostGIS-backed locations and maps, and additional groups based on actual pilot needs. Enforce location policy before adding spatial search or public map results. Tool lending, Divlab and Skill Share have separate local workflows; land agreements and formal education remain outside the seed-bank MVP. The homepage, private direct messaging, and in-app notification preferences are in place; group/project feeds, push, matching, and retention policy are future work.

**Pilot release gate:** ledger, lifecycle, migration, permissions, export and end-to-end workflow tests pass against an isolated target; stewards agree on data-sharing defaults and at least two maintainers can follow the handoff procedures.
