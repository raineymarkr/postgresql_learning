\set ON_ERROR_STOP on

BEGIN;

CREATE TABLE sandbox.tracking_gardens (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (name ~ '[^[:space:]]' AND char_length(name) <= 200),
    sheet_notes TEXT CHECK (char_length(sheet_notes) <= 2000)
);

ALTER TABLE sandbox.seed_lots
    ADD COLUMN tracking_garden_id BIGINT REFERENCES sandbox.tracking_gardens (id),
    ADD COLUMN reported_ecotype TEXT CHECK (char_length(reported_ecotype) <= 200),
    ADD COLUMN tracking_notes TEXT CHECK (char_length(tracking_notes) <= 1000);

COMMIT;
