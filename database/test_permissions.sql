\set ON_ERROR_STOP on

BEGIN;

\ir tests/require_test_database.sql

SET LOCAL ROLE seedbank_test_app;

\echo Running permission tests...

\ir tests/004_permissions.sql

ROLLBACK;

\echo All permission tests passed.
