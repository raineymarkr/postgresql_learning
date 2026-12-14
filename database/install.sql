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
\ir migrations/011_correction_metadata.sql
\ir migrations/012_propagation_batches.sql
\ir migrations/013_distributions.sql
\ir migrations/014_planting_monitoring.sql
\ir migrations/015_tracking_sheet.sql
\ir migrations/016_tool_lending.sql
\ir migrations/017_damaged_tool_returns.sql
\ir migrations/018_divlab.sql
\ir migrations/019_skill_share.sql
\ir migrations/020_accounts.sql
\ir migrations/021_member_communications.sql
\ir migrations/022_account_header.sql
\ir migrations/023_conversation_controls.sql
SELECT current_database() AS target_db \gset
\set adopt_023 1
\ir migrate.sql
\unset adopt_023

\echo Database installation completed successfully.
