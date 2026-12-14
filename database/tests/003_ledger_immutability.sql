DO $$
DECLARE
    test_species_id BIGINT;
    test_lot_id BIGINT;
    test_event_id BIGINT;
    balance BIGINT;
BEGIN
    INSERT INTO sandbox.species (scientific_name)
    VALUES ('TEST_IMMUTABILITY')
    RETURNING id INTO test_species_id;

    INSERT INTO sandbox.seed_lots (species_id)
    VALUES (test_species_id)
    RETURNING id INTO test_lot_id;

    INSERT INTO sandbox.inventory_events
        (lot_id, quantity_change, reason)
    VALUES (test_lot_id, 100, 'COLLECTION')
    RETURNING id INTO test_event_id;


    -- TEST 1: Prohibit UPDATE

    BEGIN
        UPDATE sandbox.inventory_events
        SET quantity_change = 500
        WHERE id = test_event_id;

        RAISE EXCEPTION
            'FAIL: Ledger update permitted';

    EXCEPTION
        WHEN raise_exception THEN
            IF SQLERRM IS DISTINCT FROM
                'Operation UPDATE prohibited: inventory ledger is append-only'
            THEN
                RAISE;
            END IF;

            RAISE NOTICE 'PASS: Ledger update rejected';
    END;


    -- TEST 2: Prohibit DELETE
    BEGIN
        DELETE FROM sandbox.inventory_events
        WHERE id = test_event_id;

        RAISE EXCEPTION
            'FAIL: Ledger Deletion permitted';

    EXCEPTION
        WHEN raise_exception THEN
            IF SQLERRM IS DISTINCT FROM
                'Operation DELETE prohibited: inventory ledger is append-only'
            THEN
                RAISE;
            END IF;

            RAISE NOTICE 'PASS: Ledger delete rejected';
    END;


    -- TEST 3: Prohibit TRUNCATE
    BEGIN
        -- Include the referencing table so this exercises the ledger trigger,
        -- not PostgreSQL's separate foreign-key protection.
        TRUNCATE sandbox.inventory_events, sandbox.propagation_batches, sandbox.distributions,
                 sandbox.planting_observations;
        
        RAISE EXCEPTION
            'FAIL: Ledger truncate permitted';

    EXCEPTION
        WHEN raise_exception THEN
            IF SQLERRM IS DISTINCT FROM
                'Operation TRUNCATE prohibited: inventory ledger is append-only'
            THEN
                RAISE;
            END IF;

            RAISE NOTICE 'PASS: Ledger truncate rejected';
    END;


    -- TEST 4: Verify balance remains unchanged

    balance := sandbox.get_lot_balance(test_lot_id);

    IF balance IS DISTINCT FROM 100 THEN
        RAISE EXCEPTION
            'FAIL: Expected balance 100, received %',
            balance;
    END IF;

    RAISE NOTICE 'PASS: Ledger integrity preserved';

END;
$$;
