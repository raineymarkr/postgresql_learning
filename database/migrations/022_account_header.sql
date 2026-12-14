BEGIN;

ALTER TABLE sandbox.web_accounts ADD COLUMN avatar_png bytea
    CHECK (octet_length(avatar_png) BETWEEN 1 AND 196608);
ALTER TABLE sandbox.direct_messages ADD COLUMN read_at timestamptz;
CREATE INDEX direct_messages_unread ON sandbox.direct_messages(recipient, sender) WHERE read_at IS NULL;

COMMIT;
