\set ON_ERROR_STOP on

BEGIN;

\echo Running database tests...

\ir tests/001_inventory_balance.sql
\ir tests/002_inventory_constraints.sql
\ir tests/003_ledger_immutability.sql

ROLLBACK;

\echo All database tests passed.