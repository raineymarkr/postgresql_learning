CREATE TABLE sandbox.divlab_report_contributions (
    request_id bigint REFERENCES sandbox.divlab_requests(id),
    author text REFERENCES sandbox.web_accounts(username),
    audience text NOT NULL CHECK (audience IN ('participants', 'members')),
    body text NOT NULL CHECK (char_length(body) <= 2000),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    redacted_at timestamptz,
    PRIMARY KEY (request_id, author),
    CHECK ((redacted_at IS NULL AND char_length(btrim(body)) > 0)
        OR (redacted_at IS NOT NULL AND body = ''))
);
