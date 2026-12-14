\set ON_ERROR_STOP on

BEGIN;

CREATE TABLE sandbox.distributions (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id UUID NOT NULL UNIQUE,
    distributed_on DATE NOT NULL,
    withdrawal_id BIGINT UNIQUE,
    event_reason sandbox.inventory_reason
        GENERATED ALWAYS AS ('WITHDRAWAL'::sandbox.inventory_reason) STORED,
    batch_id BIGINT REFERENCES sandbox.propagation_batches (id),
    seedling_count INTEGER CHECK (seedling_count > 0),
    recipient TEXT CHECK (char_length(recipient) <= 200),
    destination TEXT CHECK (char_length(destination) <= 200),
    purpose TEXT CHECK (char_length(purpose) <= 200),
    notes TEXT CHECK (char_length(notes) <= 1000),
    actor TEXT NOT NULL CHECK (actor ~ '[^[:space:]]' AND char_length(actor) <= 200),
    CONSTRAINT distribution_source CHECK (
        (withdrawal_id IS NOT NULL AND batch_id IS NULL AND seedling_count IS NULL)
        OR (withdrawal_id IS NULL AND batch_id IS NOT NULL AND seedling_count IS NOT NULL)
    ),
    FOREIGN KEY (withdrawal_id, event_reason) REFERENCES sandbox.inventory_events (id, reason)
);

CREATE INDEX distributions_batch_id_idx ON sandbox.distributions (batch_id);

CREATE VIEW sandbox.distribution_history AS
SELECT d.id, d.request_id, e.lot_id, d.batch_id, d.distributed_on,
       COALESCE(d.seedling_count, -e.quantity_change::BIGINT) AS quantity,
       d.recipient, d.destination, d.purpose, d.notes, d.actor
FROM sandbox.distributions d
LEFT JOIN sandbox.propagation_batches b ON b.id = d.batch_id
JOIN sandbox.inventory_events e ON e.id = COALESCE(d.withdrawal_id, b.withdrawal_id);

COMMIT;
