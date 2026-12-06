\set ON_ERROR_STOP on

BEGIN;

GRANT USAGE ON SCHEMA sandbox
TO seedbank_test_app;

GRANT SELECT ON
    sandbox.species,
    sandbox.seed_lots,
    sandbox.inventory_events,
    sandbox.inventory
TO seedbank_test_app;

GRANT INSERT ON
    sandbox.species,
    sandbox.seed_lots
TO seedbank_test_app;

GRANT INSERT (lot_id, quantity_change, reason)
ON sandbox.inventory_events
TO seedbank_test_app;

GRANT UPDATE (common_name, family, notes)
ON sandbox.species
TO seedbank_test_app;

GRANT UPDATE (collection_date, collection_location)
ON sandbox.seed_lots
TO seedbank_test_app;

GRANT EXECUTE ON FUNCTION
    sandbox.get_lot_balance(BIGINT)
TO seedbank_test_app;

COMMIT;

\echo Development permissions configured.