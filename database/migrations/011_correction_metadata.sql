\set ON_ERROR_STOP on

BEGIN;

ALTER TABLE sandbox.inventory_events
    ADD COLUMN actor TEXT,
    ADD COLUMN explanation TEXT,
    ADD CONSTRAINT correction_requires_metadata CHECK (
        reason <> 'CORRECTION' OR (
            actor IS NOT NULL AND actor ~ '[^[:space:]]' AND char_length(actor) <= 200
            AND explanation IS NOT NULL AND explanation ~ '[^[:space:]]'
            AND char_length(explanation) <= 1000
        )
    ) NOT VALID;

-- NOT VALID preserves unattributed historical corrections. PostgreSQL still
-- enforces the constraint on every new row.
COMMIT;
