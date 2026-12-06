\set ON_ERROR_STOP on

CREATE TYPE sandbox.inventory_reason AS ENUM (
    'OPENING_BALANCE',
    'COLLECTION',
    'DONATION',
    'WITHDRAWAL',
    'DAMAGED',
    'CORRECTION'
);

ALTER TABLE sandbox.inventory_events
ALTER COLUMN reason TYPE sandbox.inventory_reason
USING (
    CASE reason
        WHEN 'Opening balance' THEN 'OPENING_BALANCE'
        WHEN 'WITHDRAW' THEN 'WITHDRAWAL'
        ELSE reason
    END
)::sandbox.inventory_reason;