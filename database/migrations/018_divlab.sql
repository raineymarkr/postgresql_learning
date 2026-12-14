\set ON_ERROR_STOP on

BEGIN;

CREATE TABLE sandbox.divlab_requests (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    requester TEXT NOT NULL CHECK (char_length(requester) BETWEEN 1 AND 200),
    title TEXT NOT NULL CHECK (title ~ '[^[:space:]]' AND char_length(title) <= 120),
    description TEXT NOT NULL CHECK (description ~ '[^[:space:]]' AND char_length(description) <= 2000),
    area TEXT CHECK (char_length(area) <= 120),
    closes_on DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    selected_offer_id BIGINT,
    closed_at TIMESTAMPTZ,
    report_back TEXT,
    CHECK (
        (closed_at IS NULL AND report_back IS NULL) OR
        (closed_at IS NOT NULL AND report_back IS NOT NULL AND report_back ~ '[^[:space:]]'
         AND char_length(report_back) <= 1000)
    )
);

CREATE TABLE sandbox.divlab_offers (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id BIGINT NOT NULL REFERENCES sandbox.divlab_requests (id),
    volunteer TEXT NOT NULL CHECK (char_length(volunteer) BETWEEN 1 AND 200),
    willingness TEXT NOT NULL CHECK (willingness IN ('eager', 'available', 'backup')),
    UNIQUE (request_id, volunteer),
    UNIQUE (request_id, id)
);

ALTER TABLE sandbox.divlab_requests ADD CONSTRAINT divlab_selected_offer_fkey
    FOREIGN KEY (id, selected_offer_id) REFERENCES sandbox.divlab_offers (request_id, id);

COMMIT;
