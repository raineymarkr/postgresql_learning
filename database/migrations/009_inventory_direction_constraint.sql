\set ON_ERROR_STOP on

ALTER TABLE sandbox.inventory_events
ADD CONSTRAINT valid_event_direction
CHECK (
    CASE reason
        WHEN 'OPENING_BALANCE' THEN quantity_change > 0
        WHEN 'COLLECTION'      THEN quantity_change > 0
        WHEN 'DONATION'        THEN quantity_change > 0
        WHEN 'WITHDRAWAL'      THEN quantity_change < 0
        WHEN 'DAMAGED'         THEN quantity_change < 0
        WHEN 'CORRECTION'      THEN quantity_change <> 0
        ELSE FALSE
    END
);


\echo Inventory Validation Implemented