\set ON_ERROR_STOP on

SELECT NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'target_db')
       AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN (:'owner_role', :'app_role'))
       AND :'owner_role' <> :'app_role' AS can_provision
\gset
\if :can_provision
\else
DO $$ BEGIN RAISE EXCEPTION 'Database or role already exists; use a new target or install without provisioning'; END $$;
\endif

BEGIN;
CREATE ROLE :"owner_role" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\echo Set the database owner login password:
\password :owner_role
CREATE ROLE :"app_role" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\echo Set the database runtime login password:
\password :app_role
COMMIT;
CREATE DATABASE :"target_db" OWNER :"owner_role" TEMPLATE template0;
REVOKE CONNECT ON DATABASE :"target_db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"target_db" TO :"app_role";
