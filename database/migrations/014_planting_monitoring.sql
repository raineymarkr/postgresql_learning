\set ON_ERROR_STOP on

BEGIN;

-- Plantings and distributions compete for the same source material.
ALTER TABLE sandbox.distributions
    ADD COLUMN kind TEXT NOT NULL DEFAULT 'distribution',
    ADD COLUMN planting_location TEXT,
    ADD CONSTRAINT allocation_kind CHECK (
        (kind = 'distribution' AND planting_location IS NULL)
        OR (kind = 'planting' AND planting_location IS NOT NULL
            AND planting_location ~ '[^[:space:]]' AND char_length(planting_location) <= 200
            AND recipient IS NULL AND destination IS NULL AND purpose IS NULL)
    ),
    ADD CONSTRAINT allocation_id_kind_key UNIQUE (id, kind);

CREATE TABLE sandbox.planting_observations (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    planting_id BIGINT NOT NULL,
    kind TEXT GENERATED ALWAYS AS ('planting'::TEXT) STORED,
    request_id UUID NOT NULL,
    observed_on DATE NOT NULL,
    surviving INTEGER CHECK (surviving >= 0),
    established INTEGER CHECK (established >= 0),
    notes TEXT CHECK (char_length(notes) <= 1000),
    actor TEXT NOT NULL CHECK (actor ~ '[^[:space:]]' AND char_length(actor) <= 200),
    CHECK (established <= surviving),
    CHECK (surviving IS NOT NULL OR established IS NOT NULL OR notes ~ '[^[:space:]]' AND notes IS NOT NULL),
    UNIQUE (planting_id, request_id),
    FOREIGN KEY (planting_id, kind) REFERENCES sandbox.distributions (id, kind)
);

CREATE OR REPLACE VIEW sandbox.distribution_history AS
SELECT d.id, d.request_id, e.lot_id, d.batch_id, d.distributed_on,
       COALESCE(d.seedling_count, -e.quantity_change::BIGINT) AS quantity,
       d.recipient, d.destination, d.purpose, d.notes, d.actor, d.kind, d.planting_location
FROM sandbox.distributions d
LEFT JOIN sandbox.propagation_batches b ON b.id = d.batch_id
JOIN sandbox.inventory_events e ON e.id = COALESCE(d.withdrawal_id, b.withdrawal_id);

COMMIT;
