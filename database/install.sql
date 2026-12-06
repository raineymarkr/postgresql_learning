\set ON_ERROR_STOP on

\ir migrations/000_create_schema.sql
\ir migrations/001_create_species.sql
\ir migrations/002_create_seed_lots.sql
\ir migrations/003_create_inventory_ledger.sql
\ir migrations/004_create_inventory_view.sql
\ir migrations/005_lot_balance_function.sql
\ir migrations/006_inventory_locking.sql
\ir migrations/007_immutable_ledger.sql
\ir migrations/008_inventory_reason_type.sql
\ir migrations/009_inventory_direction_constraint.sql
\ir migrations/010_create_indexes.sql

\echo Database installation completed successfully.