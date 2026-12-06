\set ON_ERROR_STOP on

CREATE FUNCTION sandbox.get_lot_balance(p_lot_id BIGINT)
RETURNS BIGINT
LANGUAGE plpgsql
AS $$
DECLARE
    balance BIGINT;
BEGIN
    SELECT COALESCE(SUM(quantity_change), 0)
    INTO balance
    FROM sandbox.inventory_events
    WHERE lot_id = p_lot_id;

    RETURN balance;
END;
$$;

\echo Function get_lot_balance Created