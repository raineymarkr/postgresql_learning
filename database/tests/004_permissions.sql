DO $$
DECLARE
    test_species_id BIGINT;
    test_lot_id BIGINT;
    test_event_id BIGINT;
    balance BIGINT;
BEGIN
    -- Verify we are exercising the correct privileges

    IF current_user <> 'seedbank_test_app' THEN
        RAISE EXCEPTION
            'FAIL: Incorrect testing role: %',
            current_user;
    END IF;


    -- TEST 1: Authorized insertions

    INSERT INTO sandbox.species (scientific_name)
    VALUES ('TEST_PERMISSIONS')
    RETURNING id INTO test_species_id;

    INSERT INTO sandbox.seed_lots (species_id)
    VALUES (test_species_id)
    RETURNING id INTO test_lot_id;

    INSERT INTO sandbox.inventory_events
        (lot_id, quantity_change, reason)
    VALUES (test_lot_id, 100, 'COLLECTION')
    RETURNING id INTO test_event_id;

    RAISE NOTICE 'PASS: Authorized insertions permitted';


    -- TEST 2: Authorized reads

    balance := sandbox.get_lot_balance(test_lot_id);

    IF balance IS DISTINCT FROM 100 THEN
        RAISE EXCEPTION
            'FAIL: Expected balance 100, received %',
            balance;
    END IF;

    RAISE NOTICE 'PASS: Authorized reads permitted';


    -- TEST 3: Unauthorized ledger update

    BEGIN
        UPDATE sandbox.inventory_events
        SET quantity_change = 500
        WHERE id = test_event_id;

        RAISE EXCEPTION
            'FAIL: Unauthorized update permitted';

    EXCEPTION
        WHEN insufficient_privilege THEN
            RAISE NOTICE 'PASS: Unauthorized update rejected';
    END;


    -- TEST 4: Unauthorized deletion
    BEGIN
        DELETE FROM sandbox.inventory_events 
        WHERE id = test_event_id;

        RAISE EXCEPTION
            'FAIL: Unauthorized delete permitted';

    EXCEPTION
        WHEN insufficient_privilege THEN
            RAISE NOTICE 'PASS: Unauthorized delete rejected';
    END;


    -- TEST 5: Unauthorized trigger modification
    BEGIN
        ALTER TABLE sandbox.inventory_events 
        DISABLE TRIGGER ALL;

        RAISE EXCEPTION
            'FAIL: Unauthorized alter permitted';

    EXCEPTION
        WHEN insufficient_privilege THEN
            RAISE NOTICE 'PASS: Unauthorized alter rejected';
    END;



    -- TEST 6: Unauthorized table creation
    BEGIN
        CREATE TABLE sandbox.unauthorized (id INTEGER);

        RAISE EXCEPTION
            'FAIL: Unauthorized create permitted';

    EXCEPTION
        WHEN insufficient_privilege THEN
            RAISE NOTICE 'PASS: Unauthorized create rejected';
    END;

END;
$$;