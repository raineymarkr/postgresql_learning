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
     AND to_regclass('sandbox.divlab_categories') IS NULL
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

SELECT min(version) = 0 AND max(version) BETWEEN 24 AND 34
   AND count(*) = max(version) + 1 AND bool_and(adopted = (version <= 23))
   AND ((max(version) >= 25) = (to_regclass('sandbox.member_profiles') IS NOT NULL))
   AND ((max(version) >= 26) = (to_regclass('sandbox.divlab_categories') IS NOT NULL))
   AND ((max(version) >= 27) = EXISTS (
       SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('sandbox.divlab_offers')
           AND attname = 'participation' AND NOT attisdropped
   ))
   AND ((max(version) >= 28) = (to_regclass('sandbox.divlab_category_subscriptions') IS NOT NULL))
   AND ((max(version) >= 29) = (to_regclass('sandbox.divlab_followups_by_parent') IS NOT NULL))
   AND ((max(version) >= 30) = (to_regclass('sandbox.divlab_report_contributions') IS NOT NULL))
   AND ((max(version) >= 31) = (to_regclass('sandbox.projects') IS NOT NULL))
   AND ((max(version) >= 32) = (to_regclass('sandbox.project_notification_once') IS NOT NULL))
   AND ((max(version) >= 33) = (to_regclass('sandbox.project_seed_lots') IS NOT NULL
                              AND to_regclass('sandbox.project_tools') IS NOT NULL))
   AND ((max(version) >= 34) = (to_regclass('sandbox.divlab_topics') IS NOT NULL)) AS valid_history,
   max(version) = 24 AS needs_profiles,
   max(version) < 26 AS needs_divlab_details,
   max(version) < 27 AS needs_participation,
   max(version) < 28 AS needs_subscriptions,
   max(version) < 29 AS needs_followups,
   max(version) < 30 AS needs_reports,
   max(version) < 31 AS needs_projects,
   max(version) < 32 AS needs_project_notifications,
   max(version) < 33 AS needs_project_inventory,
   max(version) < 34 AS needs_divlab_targeting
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
\if :needs_divlab_details
\ir migrations/026_divlab_request_details.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (26);
\endif
\if :needs_participation
\ir migrations/027_divlab_participation.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (27);
\endif
\if :needs_subscriptions
\ir migrations/028_divlab_subscriptions.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (28);
\endif
\if :needs_followups
\ir migrations/029_divlab_followups.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (29);
\endif
\if :needs_reports
\ir migrations/030_divlab_reports.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (30);
\endif
\if :needs_projects
\ir migrations/031_projects.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (31);
\endif
\if :needs_project_notifications
\ir migrations/032_project_notifications.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (32);
\endif
\if :needs_project_inventory
\ir migrations/033_project_inventory_links.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (33);
\endif
\if :needs_divlab_targeting
\ir migrations/034_divlab_targeting.sql
INSERT INTO sandbox.schema_migrations (version) VALUES (34);
\endif
COMMIT;
SELECT max(version) AS schema_version FROM sandbox.schema_migrations;
