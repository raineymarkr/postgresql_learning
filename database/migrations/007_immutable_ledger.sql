\set ON_ERROR_STOP on

CREATE FUNCTION sandbox.prevent_ledger_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'Operation % prohibited: inventory ledger is append-only',
        TG_OP;
END;
$$;

CREATE TRIGGER immutable_inventory_ledger
BEFORE UPDATE OR DELETE OR TRUNCATE
ON sandbox.inventory_events
FOR EACH STATEMENT
EXECUTE FUNCTION sandbox.prevent_ledger_mutation();