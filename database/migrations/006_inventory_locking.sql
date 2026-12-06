\set ON_ERROR_STOP on

CREATE OR REPLACE FUNCTION sandbox.validate_inventory_event()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    balance BIGINT;
BEGIN
    PERFORM id
    FROM sandbox.seed_lots
    WHERE id = NEW.lot_id
    FOR UPDATE;

    balance := sandbox.get_lot_balance(NEW.lot_id);

    IF balance + NEW.quantity_change < 0 THEN
        RAISE EXCEPTION
            'Insufficient inventory in lot %. Available: %, requested change: %',
            NEW.lot_id, balance, NEW.quantity_change;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER check_inventory_balance
BEFORE INSERT ON sandbox.inventory_events
FOR EACH ROW
EXECUTE FUNCTION sandbox.validate_inventory_event();


\echo Inventory Validation Implemented