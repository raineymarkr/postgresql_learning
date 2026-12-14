\set ON_ERROR_STOP on

SELECT :'target_db' NOT IN ('postgres', 'template0', 'template1', 'seedbank_dev', 'seedbank_test')
       AND NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'target_db')
       AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN (:'owner_role', :'app_role'))
       AND :'owner_role' <> :'app_role' AS can_provision
\gset
\if :can_provision
\else
DO $$ BEGIN RAISE EXCEPTION 'Database or role already exists; use a new target or install without provisioning'; END $$;
\endif

BEGIN;
CREATE ROLE :"owner_role" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE :"app_role" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\if :{?use_scram_verifiers}
\getenv owner_verifier DEOWNING_OWNER_SCRAM
\getenv app_verifier DEOWNING_APP_SCRAM
SELECT :'owner_verifier' ~ '^SCRAM-SHA-256\$[0-9]+:[A-Za-z0-9+/]+=*\$[A-Za-z0-9+/]+=*:[A-Za-z0-9+/]+=*$'
   AND :'app_verifier' ~ '^SCRAM-SHA-256\$[0-9]+:[A-Za-z0-9+/]+=*\$[A-Za-z0-9+/]+=*:[A-Za-z0-9+/]+=*$' AS valid_verifiers
\gset
\if :valid_verifiers
ALTER ROLE :"owner_role" PASSWORD :'owner_verifier';
ALTER ROLE :"app_role" PASSWORD :'app_verifier';
\else
DO $$ BEGIN RAISE EXCEPTION 'Provisioning requires two valid SCRAM verifiers'; END $$;
\endif
\else
\echo Set the database owner login password:
\password :owner_role
\echo Set the database runtime login password:
\password :app_role
\endif
COMMIT;
CREATE DATABASE :"target_db" OWNER :"owner_role" TEMPLATE template0 ALLOW_CONNECTIONS false;
BEGIN;
REVOKE CONNECT, TEMPORARY ON DATABASE :"target_db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"target_db" TO :"app_role";
ALTER DATABASE :"target_db" ALLOW_CONNECTIONS true;
COMMIT;
