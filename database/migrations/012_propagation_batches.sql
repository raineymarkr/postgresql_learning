\set ON_ERROR_STOP on

BEGIN;

-- The composite key lets PostgreSQL enforce that a batch points to a
-- withdrawal, rather than merely to an arbitrary inventory event.
ALTER TABLE sandbox.inventory_events
    ADD CONSTRAINT inventory_events_id_reason_key UNIQUE (id, reason);

CREATE TABLE sandbox.propagation_batches (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    withdrawal_id BIGINT NOT NULL UNIQUE,
    event_reason sandbox.inventory_reason
        GENERATED ALWAYS AS ('WITHDRAWAL'::sandbox.inventory_reason) STORED,
    started_on DATE NOT NULL,
    method TEXT CHECK (char_length(method) <= 200),
    growing_location TEXT CHECK (char_length(growing_location) <= 200),
    notes TEXT CHECK (char_length(notes) <= 1000),
    seedlings_produced INTEGER CHECK (seedlings_produced >= 0),
    seedlings_surviving INTEGER CHECK (seedlings_surviving >= 0),
    survived_to_planting BOOLEAN,
    germination_notes TEXT CHECK (char_length(germination_notes) <= 1000),
    CONSTRAINT propagation_withdrawal_fkey FOREIGN KEY (withdrawal_id, event_reason)
        REFERENCES sandbox.inventory_events (id, reason),
    CONSTRAINT propagation_survival_counts CHECK (seedlings_surviving <= seedlings_produced)
);

COMMIT;
