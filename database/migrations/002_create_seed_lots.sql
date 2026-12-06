\set ON_ERROR_STOP on


CREATE TABLE sandbox.seed_lots (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    species_id BIGINT NOT NULL REFERENCES sandbox.species(id),
    collection_date DATE,
    collection_location TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


\echo Table seed_lots Created