-- Requires Divlab (018). Applied transactionally by migrate.sql.
ALTER TABLE sandbox.divlab_requests
    ADD COLUMN expires_at timestamptz,
    ADD COLUMN desired_at timestamptz,
    ADD COLUMN urgency text NOT NULL DEFAULT 'normal' CHECK (urgency IN ('normal', 'urgent')),
    ADD COLUMN participant_limit smallint CHECK (participant_limit BETWEEN 1 AND 100),
    ADD COLUMN exchange_details text CHECK (char_length(exchange_details) <= 300),
    ADD CONSTRAINT divlab_one_deadline CHECK (closes_on IS NULL OR expires_at IS NULL);

CREATE TABLE sandbox.divlab_categories (
    name text PRIMARY KEY CHECK (char_length(name) BETWEEN 1 AND 60 AND name = btrim(name))
);
CREATE UNIQUE INDEX divlab_category_casefold ON sandbox.divlab_categories (lower(name));

INSERT INTO sandbox.divlab_categories (name) VALUES
    ('Food distribution'), ('Gardening'), ('Ecological restoration'), ('Transportation'),
    ('Tool assistance'), ('Community maintenance'), ('Education'), ('General mutual aid');

CREATE TABLE sandbox.divlab_request_categories (
    request_id bigint REFERENCES sandbox.divlab_requests(id),
    category text REFERENCES sandbox.divlab_categories(name),
    PRIMARY KEY (request_id, category)
);
CREATE INDEX divlab_requests_by_category ON sandbox.divlab_request_categories (category, request_id);
