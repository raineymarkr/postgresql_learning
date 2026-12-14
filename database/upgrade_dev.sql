\set ON_ERROR_STOP on

-- Intended only for the existing local development database, never a fresh install.
DO $$
BEGIN
    IF current_database() <> 'seedbank_dev' THEN
        RAISE EXCEPTION 'Development upgrade requires database seedbank_dev';
    END IF;
    IF NOT EXISTS (
        SELECT FROM pg_namespace WHERE nspname = 'sandbox'
          AND pg_get_userbyid(nspowner) = current_user
    ) THEN
        RAISE EXCEPTION 'Connect as the sandbox schema owner before upgrading';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'seedbank_dev_app')
       OR NOT EXISTS (SELECT FROM pg_extension WHERE extname = 'postgis')
       OR to_regclass('sandbox.inventory') IS NULL
       OR to_regclass('sandbox.idx_seed_lots_species_id') IS NULL
       OR to_regclass('sandbox.idx_inventory_events_lot_id') IS NULL THEN
        RAISE EXCEPTION 'Expected the development role, PostGIS, and a verified migration 010 baseline';
    END IF;
END;
$$;

-- Hold across the individual migration commits; a failed psql session releases it.
SELECT pg_advisory_lock(601597404240015);

SELECT EXISTS (
           SELECT FROM pg_constraint WHERE conrelid = 'sandbox.inventory_events'::regclass
             AND conname = 'correction_requires_metadata'
       ) AS has_011,
       to_regclass('sandbox.propagation_batches') IS NOT NULL AS has_012,
       to_regclass('sandbox.distributions') IS NOT NULL AS has_013,
       to_regclass('sandbox.planting_observations') IS NOT NULL AS has_014,
       to_regclass('sandbox.tracking_gardens') IS NOT NULL AS has_015,
       to_regclass('sandbox.tool_loans') IS NOT NULL AS has_016,
       to_regclass('sandbox.tool_loans_one_blocking_per_tool') IS NOT NULL AS has_017,
       to_regclass('sandbox.divlab_requests') IS NOT NULL AS has_018,
       to_regclass('sandbox.skill_share_entries') IS NOT NULL AS has_019,
       to_regclass('sandbox.web_accounts') IS NOT NULL
           AND to_regclass('sandbox.registration_invites') IS NOT NULL AS has_020,
       to_regclass('sandbox.password_recovery') IS NOT NULL
           AND to_regclass('sandbox.direct_messages') IS NOT NULL
           AND to_regclass('sandbox.notification_preferences') IS NOT NULL
           AND to_regclass('sandbox.member_notifications') IS NOT NULL AS has_021,
       to_regclass('sandbox.direct_messages_unread') IS NOT NULL AS has_022,
       to_regclass('sandbox.message_reports') IS NOT NULL AS has_023
\gset

SELECT (NOT :'has_012'::boolean OR :'has_011'::boolean)
   AND (NOT :'has_013'::boolean OR :'has_012'::boolean)
   AND (NOT :'has_014'::boolean OR :'has_013'::boolean)
   AND (NOT :'has_015'::boolean OR :'has_014'::boolean)
   AND (NOT :'has_016'::boolean OR :'has_015'::boolean)
   AND (NOT :'has_017'::boolean OR :'has_016'::boolean)
   AND (NOT :'has_018'::boolean OR :'has_017'::boolean)
   AND (NOT :'has_019'::boolean OR :'has_018'::boolean)
   AND (NOT :'has_020'::boolean OR :'has_019'::boolean)
   AND (NOT :'has_021'::boolean OR :'has_020'::boolean)
   AND (NOT :'has_022'::boolean OR :'has_021'::boolean)
   AND (NOT :'has_023'::boolean OR :'has_022'::boolean) AS ordered_history
\gset
\if :ordered_history
\else
DO $$ BEGIN RAISE EXCEPTION 'Migration markers are out of order; inspect the schema before upgrading'; END $$;
\endif

\if :has_011
\else
\ir migrations/011_correction_metadata.sql
\endif
\if :has_012
\else
\ir migrations/012_propagation_batches.sql
\endif
\if :has_013
\else
\ir migrations/013_distributions.sql
\endif
\if :has_014
\else
\ir migrations/014_planting_monitoring.sql
\endif
\if :has_015
\else
\ir migrations/015_tracking_sheet.sql
\endif
\if :has_016
\else
\ir migrations/016_tool_lending.sql
\endif
\if :has_017
\else
\ir migrations/017_damaged_tool_returns.sql
\endif
\if :has_018
\else
\ir migrations/018_divlab.sql
\endif
\if :has_019
\else
\ir migrations/019_skill_share.sql
\endif
\if :has_020
\else
\ir migrations/020_accounts.sql
\endif
\if :has_021
\else
\ir migrations/021_member_communications.sql
\endif
\if :has_022
\else
\ir migrations/022_account_header.sql
\endif

\if :has_023
\else
\ir migrations/023_conversation_controls.sql
\endif

SELECT pg_advisory_unlock(601597404240015);
\set target_db seedbank_dev
\set adopt_023 1
\ir migrate.sql
\unset adopt_023
\ir permissions/dev.sql
\echo Development upgrade through migration 025 completed successfully.
