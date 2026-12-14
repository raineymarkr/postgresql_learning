\set ON_ERROR_STOP on

SELECT pg_advisory_lock(601597404240015);

SELECT current_database() = :'target_db'
   AND current_database() NOT IN ('postgres', 'template0', 'template1', 'seedbank_dev', 'seedbank_test')
   AND current_user = :'owner_role' AND :'owner_role' <> :'app_role'
   AND EXISTS (SELECT 1 FROM pg_database WHERE datname = current_database()
               AND pg_get_userbyid(datdba) = current_user)
   AND to_regnamespace('sandbox') IS NULL
   AND EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'postgis')
   AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_role' AND rolcanlogin
               AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
               AND NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE member = pg_roles.oid)
               AND NOT has_database_privilege(oid, current_database(), 'CREATE')) AS valid_target
\gset
\if :valid_target
\else
DO $$ BEGIN RAISE EXCEPTION 'Expected a fresh dedicated database with PostGIS and separate owner and restricted runtime roles'; END $$;
\endif

\ir install.sql
\ir permissions/production.sql
SELECT pg_advisory_unlock(601597404240015);
