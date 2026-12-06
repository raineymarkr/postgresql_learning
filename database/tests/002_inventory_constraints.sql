DO $$
DECLARE
    test_species_id BIGINT;
    test_lot_id BIGINT;
    balance BIGINT;
BEGIN
    -- Establish test data

    INSERT INTO sandbox.species (scientific_name)
    VALUES ('TEST_CONSTRAINTS')
    RETURNING id INTO test_species_id;

    INSERT INTO sandbox.seed_lots (species_id)
    VALUES (test_species_id)
    RETURNING id INTO test_lot_id;

    INSERT INTO sandbox.inventory_events
        (lot_id, quantity_change, reason)
    VALUES (test_lot_id, 100, 'COLLECTION');


    -- TEST 1: Insufficient inventory

    BEGIN
        INSERT INTO sandbox.inventory_events
            (lot_id, quantity_change, reason)
        VALUES (test_lot_id, -150, 'WITHDRAWAL');

        RAISE EXCEPTION
            'FAIL: Excessive withdrawal was permitted';

    EXCEPTION
        WHEN raise_exception THEN
            IF SQLERRM NOT LIKE 'Insufficient inventory in lot %' THEN
                RAISE;
            END IF;

            RAISE NOTICE 'PASS: Insufficient inventory rejected';
    END;


    -- TEST 2: Invalid event direction

    BEGIN
        INSERT INTO sandbox.inventory_events
            (lot_id, quantity_change, reason)
        VALUES (test_lot_id, 50, 'WITHDRAWAL');

        RAISE EXCEPTION
            'FAIL: Positive withdrawal was permitted';

    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE 'PASS: Invalid event direction rejected';
    END;


    -- TEST 3: Verify inventory remains unchanged

    balance := sandbox.get_lot_balance(test_lot_id);

    IF balance IS DISTINCT FROM 100 THEN
        RAISE EXCEPTION
            'FAIL: Expected balance 100, received %',
            balance;
    END IF;

    -- TEST 4: 0 Donation

    BEGIN
        INSERT INTO sandbox.inventory_events
            (lot_id, quantity_change, reason)
        VALUES (test_lot_id, 0, 'DONATION');

        RAISE EXCEPTION
            'FAIL: Donation amount of 0 was permitted';

    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE 'PASS: Donation amount of 0 rejected';
    END;

    -- TEST 5: Invalid Reason

    BEGIN
        INSERT INTO sandbox.inventory_events
            (lot_id, quantity_change, reason)
        VALUES (test_lot_id, 10, 'BANANA');

        RAISE EXCEPTION
            'FAIL: Invalid reason was permitted';

    EXCEPTION
        WHEN invalid_text_representation THEN
            RAISE NOTICE 'PASS: Invalid reason rejected';
    END;

    -- TEST 6: Duplicate species

    BEGIN
        INSERT INTO sandbox.species (scientific_name)
        VALUES ('TEST_CONSTRAINTS')
        RETURNING id INTO test_species_id;

        RAISE EXCEPTION
            'FAIL: Duplicate Species Allowed';
    EXCEPTION
        WHEN unique_violation THEN
        RAISE NOTICE 'PASS: Duplicate species rejected';
    END;

    -- TEST 7: Invalid lot

    BEGIN
        INSERT INTO sandbox.inventory_events
            (lot_id, quantity_change, reason)
        VALUES (-1, 10, 'DONATION');

        RAISE EXCEPTION
            'FAIL: Invalid lot number was permitted';

    EXCEPTION
        WHEN 	foreign_key_violation THEN
            RAISE NOTICE 'PASS: Invalid lot number rejected';
    END;

        
    RAISE NOTICE 'PASS: Inventory integrity preserved';

END;
$$;