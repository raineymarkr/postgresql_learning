\set ON_ERROR_STOP on

CREATE TABLE sandbox.inventory_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lot_id BIGINT NOT NULL REFERENCES sandbox.seed_lots(id),
    quantity_change INTEGER NOT NULL CHECK (quantity_change <> 0),
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


\echo Table inventory_events Created