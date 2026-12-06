DO $$
DECLARE
    test_species_id BIGINT;
    test_lot_id BIGINT;
    balance BIGINT;
BEGIN
    INSERT INTO sandbox.species (scientific_name)
    VALUES ('TEST_SPECIES')
    RETURNING id INTO test_species_id;

    INSERT INTO sandbox.seed_lots (species_id)
    VALUES (test_species_id)
    RETURNING id INTO test_lot_id;

    INSERT INTO sandbox.inventory_events
        (lot_id, quantity_change, reason)
    VALUES
        (test_lot_id, 200, 'COLLECTION'),
        (test_lot_id, -50, 'WITHDRAWAL'),
        (test_lot_id, 25, 'DONATION');

    balance := sandbox.get_lot_balance(test_lot_id);

    IF balance IS DISTINCT FROM 175 THEN
        RAISE EXCEPTION
            'FAIL: Expected balance 175, received %',
            balance;
    END IF;

    RAISE NOTICE 'PASS: Inventory balance calculation';
END;
$$;