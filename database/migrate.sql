\set ON_ERROR_STOP on
\if :{?target_db}
\else
DO $$ BEGIN RAISE EXCEPTION 'Set target_db explicitly'; END $$;
\endif

BEGIN;
SELECT pg_advisory_xact_lock(601597404240015);

SELECT current_database() = :'target_db'
   AND current_database() NOT IN ('postgres', 'template0', 'template1')
   AND EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'sandbox' AND nspowner = current_user::regrole)
   AND EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'postgis') AS valid_target
\gset
\if :valid_target
\else
DO $$ BEGIN RAISE EXCEPTION 'Target, schema ownership or PostGIS preflight failed'; END $$;
\endif

SELECT to_regclass('sandbox.schema_migrations') IS NOT NULL AS tracked
\gset
\if :tracked
\else
  \if :{?adopt_023}
  \else
  DO $$ BEGIN RAISE EXCEPTION 'Verify the 000-023 baseline, then explicitly set adopt_023'; END $$;
  \endif
  SELECT to_regclass('sandbox.inventory') IS NOT NULL
     AND to_regclass('sandbox.propagation_batches') IS NOT NULL
     AND to_regclass('sandbox.distribution_history') IS NOT NULL
     AND to_regclass('sandbox.tracking_gardens') IS NOT NULL
     AND to_regclass('sandbox.tool_loans_one_blocking_per_tool') IS NOT NULL
     AND to_regclass('sandbox.divlab_requests') IS NOT NULL
     AND to_regclass('sandbox.skill_share_entries') IS NOT NULL
     AND to_regclass('sandbox.registration_invites') IS NOT NULL
     AND to_regclass('sandbox.password_recovery') IS NOT NULL
     AND to_regclass('sandbox.direct_messages_unread') IS NOT NULL
     AND to_regclass('sandbox.conversation_controls') IS NOT NULL
     AND to_regclass('sandbox.message_reports') IS NOT NULL
     AND to_regclass('sandbox.member_profiles') IS NULL
     AND EXISTS (SELECT FROM pg_trigger WHERE tgrelid = to_regclass('sandbox.inventory_events')
                 AND tgname = 'immutable_inventory_ledger' AND tgenabled IN ('O', 'A'))
     AS baseline_matches
  \gset
  \if :baseline_matches
  \else
  DO $$ BEGIN RAISE EXCEPTION 'Expected the reviewed 000-023 baseline with no Phase 2 objects'; END $$;
  \endif
  \ir migrations/024_schema_migrations.sql
  INSERT INTO sandbox.schema_migrations (version, adopted)
      SELECT version, true FROM generate_series(0, 23) AS version;
  INSERT INTO sandbox.schema_migrations (version) VALUES (24);
\endif

SELECT min(version) = 0 AND max(version) BETWEEN 24 AND 25
   AND count(*) = max(version) + 1 AND bool_and(adopted = (version <= 23))
   AND ((max(version) = 25) = (to_regclass('sandbox.member_profiles') IS NOT NULL)) AS valid_history,
   max(version) = 24 AS needs_profiles
FROM sandbox.schema_migrations
\gset
\if :valid_history
\else
DO $$ BEGIN RAISE EXCEPTION 'Migration history is inconsistent or newer than this runner'; END $$;
\endif
\if :needs_profiles
\ir migrations/025_member_profiles.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (25);
\endif
COMMIT;
SELECT max(version) AS schema_version FROM sandbox.schema_migrations;
